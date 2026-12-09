"""PIX-009 contract, tokenizer, scheduler, adapter and virtual-load tests."""
from __future__ import annotations

import io
import shutil
import subprocess
from pathlib import Path
import unittest
from dataclasses import replace
from types import SimpleNamespace

from experiments.pixel_multifield.affordance_replay.contracts import digest
from experiments.pixel_multifield.adaptive_observation.contracts import (
    AdaptiveToken,
    IntentionSpec,
    LaneObservation,
    LaneSpec,
    SchedulerBudget,
    SufficiencyStatus,
)
from experiments.pixel_multifield.adaptive_observation.lanes import (
    AssociativeHint,
    FeatureRuleLane,
    ModelHypothesisLane,
    StructuralVisionNoveltyAdapter,
    SummerDeltaHintAdapter,
    evaluate_sufficiency,
)
from experiments.pixel_multifield.adaptive_observation.scheduler import AdaptiveObservationScheduler
from experiments.pixel_multifield.adaptive_observation.async_host import (
    AsyncLaneHost,
    LaneCompletion,
    LaneRequestStatus,
    LaneSubmitStatus,
)
from experiments.pixel_multifield.adaptive_observation.simulation import (
    make_intention,
    make_lanes,
    make_virtual_units,
    run_scenario,
    run_advisory_ablation,
    run_virtual_experiments,
    tokenize_scenario,
)
from experiments.pixel_multifield.adaptive_observation.tokenizer import (
    AdaptiveTokenizer,
    TokenizerConfig,
)
from experiments.pixel_multifield.adaptive_observation.radiance_adapter import (
    RadianceObservationAdapter,
    RawByteWindowAdapter,
)
from experiments.pixel_multifield.streaming_radiance.protocol import (
    RAW_CHANNEL,
    RadianceEmitter,
)


class AdaptiveTokenizerTests(unittest.TestCase):
    def test_quiet_source_coalesces_without_losing_any_source_witness(self):
        units, tokens, metrics = tokenize_scenario("quiet")
        self.assertLess(len(tokens), len(units))
        self.assertGreater(metrics["coalescing_ratio"], 1.0)
        self.assertTrue(all(token.verify() for token in tokens))
        flattened = [unit_id for token in tokens for unit_id in token.unit_ids]
        self.assertEqual(flattened, [unit.unit_id for unit in units])
        self.assertTrue(all(len(token.evidence_refs) == token.resolution_units for token in tokens))
        self.assertTrue(all(len(token.frame_digests) == token.resolution_units for token in tokens))
        self.assertTrue(all(token.token_kind == "aggregate" for token in tokens))

    def test_sparse_motion_becomes_an_individual_event_token(self):
        units, tokens, _metrics = tokenize_scenario("sparse_motion")
        target = next(
            unit for unit in units
            if "motion_onset" in unit.event_flags
        )
        event_tokens = [
            token for token in tokens
            if target.unit_id in token.unit_ids
        ]
        self.assertEqual(len(event_tokens), 1)
        self.assertEqual(event_tokens[0].token_kind, "event")
        self.assertEqual(event_tokens[0].resolution_units, 1)
        self.assertIn("motion_onset", event_tokens[0].event_flags)

    def test_occlusion_transition_is_preserved_at_fine_resolution(self):
        units, tokens, _metrics = tokenize_scenario("occlusion")
        target = next(
            unit for unit in units
            if "occlusion_transition" in unit.event_flags
        )
        token = next(token for token in tokens if target.unit_id in token.unit_ids)
        self.assertEqual(token.token_kind, "event")
        self.assertEqual(token.resolution_units, 1)
        self.assertGreaterEqual(token.complexity, 0.62)

    def test_refinement_is_exact_partition_and_rejects_missing_or_reordered_evidence(self):
        units, tokens, _metrics = tokenize_scenario("quiet")
        parent = next(token for token in tokens if token.resolution_units > 1)
        by_id = {unit.unit_id: unit for unit in units}
        members = tuple(by_id[unit_id] for unit_id in parent.unit_ids)
        tokenizer = AdaptiveTokenizer()
        children = tokenizer.refine(parent, members, max_units_per_child=1)
        self.assertEqual(tuple(unit for child in children for unit in child.unit_ids), parent.unit_ids)
        self.assertTrue(all(child.parent_token_id == parent.token_id for child in children))
        self.assertTrue(all(child.resolution_units == 1 for child in children))
        with self.assertRaises(ValueError):
            tokenizer.refine(parent, members[:-1], max_units_per_child=1)
        with self.assertRaises(ValueError):
            tokenizer.refine(parent, tuple(reversed(members)), max_units_per_child=1)

    def test_source_or_intention_revision_change_forces_token_boundary(self):
        units = make_virtual_units("quiet", frame_count=1)
        first = list(units[:3])
        changed = replace(
            units[3],
            intention_revision=2,
            intention_id="changed-intention",
        )
        tokenizer = AdaptiveTokenizer(TokenizerConfig(max_units_per_token=8))
        tokens = list(tokenizer.push_many(first))
        tokens.extend(tokenizer.push(changed))
        tokens.extend(tokenizer.flush())
        self.assertEqual(len(tokens), 2)
        self.assertEqual(tokens[0].intention_revision, 1)
        self.assertEqual(tokens[1].intention_revision, 2)

    def test_sequence_gap_causes_boundary_not_silent_coalescing(self):
        units = make_virtual_units("quiet", frame_count=1)
        tokenizer = AdaptiveTokenizer(TokenizerConfig(max_units_per_token=8))
        tokens = list(tokenizer.push(units[0]))
        tokens.extend(tokenizer.push(units[2]))
        tokens.extend(tokenizer.flush())
        self.assertEqual(len(tokens), 2)
        self.assertEqual(tokens[0].unit_ids, (units[0].unit_id,))
        self.assertEqual(tokens[1].unit_ids, (units[2].unit_id,))


class RadianceObservationAdapterTests(unittest.TestCase):
    def test_pxrd_raw_frames_become_source_pinned_units_and_adaptive_tokens(self):
        source_revision_id = digest({"source": "virtual-byte-file", "revision": 3})
        intention = IntentionSpec(
            intention_id="inspect-byte-stream",
            revision=2,
            ground_version="byte-ground-v1",
            required_predicates=("byte.entropy", "byte.boundaries"),
            critical_predicates=("byte.boundaries",),
            max_latency_ns=1_000_000,
        )
        emitter = RadianceEmitter(
            stream_id="pixel009-byte-stream",
            source_id="virtual-byte-file",
            source_revision=3,
            source_revision_id=source_revision_id,
            ground_version=intention.ground_version,
            intention_id=intention.intention_id,
            intention_revision=intention.revision,
        )
        payload = (
            b"AAAA" + b"BBBB" + b"ABCD" + b"\x00\x00\x00\x00"
            + b"xxxx" + b"yyyy" + b"wxyz" + b"\xff\x00\xff\x00"
        )
        frames = tuple(emitter.iter_source(
            io.BytesIO(payload),
            chunk_size=16,
            observers=(),
        ))
        adapter = RadianceObservationAdapter(
            modality="bytes",
            extractor_id="raw-byte-window-v1",
            extractor=RawByteWindowAdapter(window_bytes=4),
            intention=intention,
        )
        units = tuple(
            unit
            for frame in frames
            for unit in adapter.observe(frame)
        )
        self.assertEqual(len(units), 8)
        self.assertEqual([unit.sequence for unit in units], list(range(8)))
        self.assertTrue(all(unit.source_revision_id == source_revision_id for unit in units))
        self.assertTrue(all(unit.ground_version == intention.ground_version for unit in units))
        self.assertTrue(all(unit.intention_revision == intention.revision for unit in units))
        self.assertTrue(all(unit.modality == "bytes" for unit in units))
        self.assertTrue(all("radiance://" in unit.evidence_ref for unit in units))
        self.assertTrue(all(len(unit.frame_digest) == 64 for unit in units))
        self.assertTrue(all("byte_entropy" in unit.features for unit in units))

        state = adapter.state_dict()
        restored_adapter = RadianceObservationAdapter(
            modality="bytes",
            extractor_id="raw-byte-window-v1",
            extractor=RawByteWindowAdapter(window_bytes=4),
            intention=intention,
        )
        restored_adapter.load_state_dict(state)
        self.assertEqual(restored_adapter.state_dict(), state)
        with self.assertRaises(ValueError):
            RadianceObservationAdapter(
                modality="bytes",
                extractor_id="different-extractor",
                extractor=RawByteWindowAdapter(window_bytes=4),
                intention=intention,
            ).load_state_dict(state)
        with self.assertRaises(ValueError):
            RadianceObservationAdapter(
                modality="bytes",
                extractor_id="raw-byte-window-v1",
                extractor=RawByteWindowAdapter(window_bytes=8),
                intention=intention,
            ).load_state_dict(state)

    def test_byte_units_flow_through_tokenizer_and_task_scheduler(self):
        source_revision_id = digest({"source": "byte-stream-for-scheduling"})
        intention = IntentionSpec(
            intention_id="inspect-byte-stream",
            revision=1,
            ground_version="byte-ground-v1",
            required_predicates=("byte.entropy", "byte.boundaries"),
            critical_predicates=("byte.boundaries",),
            min_independent_witnesses=1,
            min_confidence_ppm=700_000,
        )
        emitter = RadianceEmitter(
            stream_id="pixel009-byte-scheduler",
            source_id="byte-source",
            source_revision=0,
            source_revision_id=source_revision_id,
            ground_version=intention.ground_version,
            intention_id=intention.intention_id,
            intention_revision=intention.revision,
        )
        stream_data = bytes((i * 41 + (i // 4)) % 256 for i in range(128))
        frames = tuple(emitter.iter_source(
            io.BytesIO(stream_data),
            chunk_size=32,
            observers=(),
        ))
        adapter = RadianceObservationAdapter(
            modality="bytes",
            extractor_id="raw-byte-window-v1",
            extractor=RawByteWindowAdapter(window_bytes=4),
            intention=intention,
        )
        units = tuple(
            unit
            for frame in frames
            for unit in adapter.observe(frame)
        )
        tokenizer = AdaptiveTokenizer(TokenizerConfig(max_units_per_token=8))
        tokens = list(tokenizer.push_many(units))
        tokens.extend(tokenizer.flush())
        self.assertEqual(
            [unit_id for token in tokens for unit_id in token.unit_ids],
            [unit.unit_id for unit in units],
        )

        entropy_spec = LaneSpec(
            lane_id="byte-entropy",
            backend="python",
            modalities=("bytes",),
            predicates=("byte.entropy",),
        )
        boundary_spec_a = LaneSpec(
            lane_id="byte-boundary-fast",
            backend="python",
            modalities=("bytes",),
            predicates=("byte.boundaries",),
            service_ns_per_unit=10_000,
            worker_count=2,
        )
        boundary_spec_b = LaneSpec(
            lane_id="byte-boundary-independent",
            backend="python",
            modalities=("bytes",),
            predicates=("byte.boundaries",),
            service_ns_per_unit=20_000,
        )
        lanes = (
            FeatureRuleLane(entropy_spec, {"byte.entropy": "byte_entropy"}),
            FeatureRuleLane(
                boundary_spec_a,
                {"byte.boundaries": "byte_transition_rate"},
                boolean_thresholds={"byte.boundaries": 0.5},
            ),
            FeatureRuleLane(
                boundary_spec_b,
                {"byte.boundaries": "byte_transition_rate"},
                boolean_thresholds={"byte.boundaries": 0.5},
            ),
        )
        scheduler = AdaptiveObservationScheduler()
        decision = scheduler.plan(tokens, intention, lanes)
        execution = scheduler.execute(decision, tokens, intention, lanes)
        self.assertTrue(execution.observations)
        self.assertTrue(all(
            result.status == SufficiencyStatus.SUFFICIENT
            for result in execution.sufficiency.values()
        ))


class ObserverLaneTests(unittest.TestCase):
    def test_lane_implementation_mapping_changes_contract_digest(self):
        spec = LaneSpec(
            lane_id="feature-lane",
            backend="python",
            modalities=("image",),
            predicates=("test.value",),
        )
        left = FeatureRuleLane(spec, {"test.value": "luma_mean"})
        right = FeatureRuleLane(spec, {"test.value": "edge_energy"})
        self.assertNotEqual(left.contract_digest, right.contract_digest)

    def test_reference_scheduler_satisfies_quiet_intention_with_independent_witnesses(self):
        _units, tokens, _metrics = tokenize_scenario("quiet")
        intention = make_intention()
        lanes = make_lanes()
        scheduler = AdaptiveObservationScheduler()
        decision = scheduler.plan(tokens, intention, lanes)
        self.assertTrue(decision.verify())
        execution = scheduler.execute(decision, tokens, intention, lanes)
        self.assertTrue(decision.assignments)
        self.assertTrue(all(
            receipt.status == SufficiencyStatus.SUFFICIENT
            and receipt.verify()
            for receipt in execution.sufficiency.values()
        ))
        first_assignment = decision.assignments[0]
        altered_assignment = replace(first_assignment, token_digest="f" * 64)
        altered_decision = replace(
            decision,
            assignments=(altered_assignment,) + decision.assignments[1:],
        )
        self.assertFalse(altered_decision.verify())
        with self.assertRaises(ValueError):
            scheduler.execute(altered_decision, tokens, intention, lanes)
        first_receipt = next(iter(execution.sufficiency.values()))
        altered_receipt = replace(first_receipt, source_revision_id="e" * 64)
        self.assertFalse(altered_receipt.verify())
        for predicate in ("motion.event", "occlusion.state"):
            self.assertTrue(all(
                len(receipt.witness_lanes[predicate]) >= 2
                for receipt in execution.sufficiency.values()
            ))

    def test_high_complexity_token_receives_more_observer_lanes(self):
        _quiet_units, quiet_tokens, _ = tokenize_scenario("quiet")
        _motion_units, motion_tokens, _ = tokenize_scenario("sparse_motion")
        intention = make_intention()
        lanes = make_lanes(scenario="sparse_motion")
        scheduler = AdaptiveObservationScheduler()
        quiet_plan = scheduler.plan((quiet_tokens[0],), intention, lanes)
        event_token = next(token for token in motion_tokens if token.event_flags)
        event_plan = scheduler.plan((event_token,), intention, lanes)
        self.assertGreater(
            len(event_plan.assignments),
            len(quiet_plan.assignments),
        )
        self.assertEqual(len(event_plan.assignments), 8)

    def test_contradictory_observers_remain_conflict_without_majority_vote(self):
        _units, tokens, _metrics = tokenize_scenario("disagreement")
        intention = make_intention()
        lanes = make_lanes(scenario="disagreement")
        token = next(token for token in tokens if token.event_flags)
        scheduler = AdaptiveObservationScheduler()
        decision = scheduler.plan((token,), intention, lanes)
        execution = scheduler.execute(decision, (token,), intention, lanes)
        receipt = execution.sufficiency[token.token_id]
        self.assertEqual(receipt.status, SufficiencyStatus.CONFLICT)
        self.assertIn("motion.event", receipt.conflicting_predicates)
        witnesses = receipt.witness_lanes["motion.event"]
        self.assertEqual(len(witnesses), 2)

    def test_uncertified_model_output_remains_hypothesis_not_sufficient(self):
        _units, tokens, _ = tokenize_scenario("quiet")
        token = tokens[0]
        intention = IntentionSpec(
            intention_id=token.intention_id,
            revision=token.intention_revision,
            ground_version=token.ground_version,
            required_predicates=("edge.structure",),
        )
        spec = LaneSpec(
            lane_id="vip-hypothesis",
            backend="python",
            modalities=("image",),
            predicates=("edge.structure",),
        )
        model_digest = digest({"operator": "weak-form-rg-atlas", "revision": 1})
        proposed = ModelHypothesisLane(
            spec,
            lambda _token, _predicate, _intention: {
                "value": "edge",
                "confidence_ppm": 950_000,
            },
            model_contract_digest=model_digest,
        )
        hypothesis = proposed.observe_batch(
            (token,), {token.token_id: ("edge.structure",)}, intention
        )[0]
        self.assertEqual(hypothesis.status, "hypothesis")
        self.assertNotEqual(hypothesis.lane_contract_digest, spec.contract_digest)
        self.assertEqual(
            evaluate_sufficiency(token, intention, (hypothesis,)).status,
            SufficiencyStatus.UNDER_OBSERVED,
        )

        certified = ModelHypothesisLane(
            spec,
            lambda _token, _predicate, _intention: {
                "value": "edge",
                "confidence_ppm": 950_000,
            },
            model_contract_digest=model_digest,
            verifier=lambda _token, _predicate, _proposal: True,
            verifier_contract_digest=digest({"verifier": "finite-audit-v1"}),
        )
        verified = certified.observe_batch(
            (token,), {token.token_id: ("edge.structure",)}, intention
        )[0]
        self.assertEqual(verified.status, "verified")
        self.assertEqual(
            evaluate_sufficiency(token, intention, (verified,)).status,
            SufficiencyStatus.SUFFICIENT,
        )

    def test_stale_lane_result_is_rejected_before_sufficiency(self):
        _units, tokens, _ = tokenize_scenario("quiet")
        token = tokens[0]
        intention = make_intention()
        lanes = make_lanes()
        lane = next(item for item in lanes if "appearance.energy" in item.spec.predicates)
        result = lane.observe_batch(
            (token,), {token.token_id: ("appearance.energy",)}, intention
        )[0]
        stale = replace(result, source_revision_id="f" * 64)
        with self.assertRaises(ValueError):
            evaluate_sufficiency(token, intention, (stale,))

    def test_structural_vision_adapter_uses_predictive_route_not_truth_claim(self):
        try:
            from structural_vision.models import ObservationUnit as SVUnit
        except ImportError:
            self.skipTest("Structural-Vision package is not installed")
        _units, tokens, _ = tokenize_scenario("sparse_motion")
        token = tokens[0]

        class FakeOnlineObserver:
            stream_id = "fake-sv-stream"

            def observe(self, unit):
                self.last_unit = unit
                return SimpleNamespace(
                    stream_id=self.stream_id,
                    sequence=1,
                    route=SimpleNamespace(value="INSPECT"),
                    residual=0.25,
                    surprise_ratio=3.0,
                    settled=False,
                )

            def state_dict(self):
                return {"sequence": 1}

            def load_state_dict(self, state):
                self.restored = dict(state)

        observer = FakeOnlineObserver()
        adapter = StructuralVisionNoveltyAdapter(observer=observer)
        receipt = adapter.observe(token)
        self.assertIsInstance(observer.last_unit, SVUnit)
        self.assertEqual(receipt.route, "INSPECT")
        self.assertGreater(receipt.novelty_ppm, 0)
        self.assertEqual(receipt.token_id, token.token_id)
        self.assertEqual(adapter.state_dict(), {"sequence": 1})

    def test_summer_delta_hint_is_advisory_and_does_not_create_lane_claims(self):
        _units, tokens, _ = tokenize_scenario("quiet")
        token = tokens[0]

        class FakeSDA:
            def __init__(self):
                self.writes = 0

            def read(self, key, *, details=False):
                info = {
                    "accepted": True,
                    "similarity": 0.91,
                    "archive_size": 4,
                }
                return (key.copy(), info) if details else key.copy()

            def write(self, key, value):
                self.writes += 1

        engine = FakeSDA()
        adapter = SummerDeltaHintAdapter(
            engine,
            key_encoder=lambda item: [float(item.features.get("luma_mean", 1.0)), 1.0],
            value_encoder=lambda item: [float(item.features.get("edge_energy", 0.1)), 1.0],
        )
        hint = adapter.query(token)
        self.assertIsInstance(hint, AssociativeHint)
        self.assertTrue(hint.accepted)
        self.assertEqual(hint.similarity_ppm, 910_000)
        adapter.write(token)
        self.assertEqual(engine.writes, 1)
        self.assertNotIsInstance(hint, LaneObservation)

    def test_native_lane_requires_stable_implementation_digest(self):
        with self.assertRaises(ValueError):
            LaneSpec(
                lane_id="native-without-identity",
                backend="native",
                modalities=("image",),
                predicates=("edge.structure",),
            )
        spec = LaneSpec(
            lane_id="native-with-identity",
            backend="native",
            modalities=("image",),
            predicates=("edge.structure",),
            implementation_digest=digest({"plugin": "edge-kernel", "version": 1}),
        )
        changed = replace(
            spec,
            implementation_digest=digest({"plugin": "edge-kernel", "version": 2}),
        )
        self.assertNotEqual(spec.contract_digest, changed.contract_digest)

    def test_model_verifier_requires_separate_implementation_digest(self):
        _units, tokens, _ = tokenize_scenario("quiet")
        spec = LaneSpec(
            lane_id="vip-verified",
            backend="python",
            modalities=("image",),
            predicates=("edge.structure",),
        )
        with self.assertRaises(ValueError):
            ModelHypothesisLane(
                spec,
                lambda _token, _predicate, _intention: {"value": "edge"},
                model_contract_digest=digest({"model": "rg-atlas-v1"}),
                verifier=lambda *_args: True,
            )

    def test_native_c_abi_header_compiles_as_c_and_cpp_when_compilers_exist(self):
        header_dir = Path(__file__).resolve().parent / "native"
        c_compiler = shutil.which("cc") or shutil.which("gcc")
        cpp_compiler = shutil.which("c++") or shutil.which("g++")
        source_c = (
            '#include "pixel_observer_lane_v1.h"\n'
            '_Static_assert(sizeof(PixelDigest256V1) == 32, "digest width");\n'
            '_Static_assert(PIXEL_OBSERVER_LANE_ABI_VERSION == 1u, "ABI version");\n'
            'int main(void) { return PIXEL_LANE_OK; }\n'
        )
        source_cpp = (
            '#include "pixel_observer_lane_v1.h"\n'
            'static_assert(sizeof(PixelDigest256V1) == 32, "digest width");\n'
            'static_assert(PIXEL_OBSERVER_LANE_ABI_VERSION == 1u, "ABI version");\n'
            'int main() { return PIXEL_LANE_OK; }\n'
        )
        if c_compiler:
            run = subprocess.run(
                [c_compiler, "-std=c11", "-Werror", "-fsyntax-only", "-I", str(header_dir), "-x", "c", "-"],
                input=source_c, text=True, capture_output=True, check=False,
            )
            self.assertEqual(run.returncode, 0, run.stderr)
        else:
            self.skipTest("C compiler is not installed")
        if cpp_compiler:
            run = subprocess.run(
                [cpp_compiler, "-std=c++17", "-Werror", "-fsyntax-only", "-I", str(header_dir), "-x", "c++", "-"],
                input=source_cpp, text=True, capture_output=True, check=False,
            )
            self.assertEqual(run.returncode, 0, run.stderr)


class VirtualExperimentTests(unittest.TestCase):
    def test_burst_pressure_is_explicitly_deferred_and_resource_bounded(self):
        result = run_scenario("burst", use_cross_repository_adapters=False)
        self.assertLessEqual(result["assignment_count"], 36)
        self.assertGreater(result["deferred_count"], 0)
        self.assertIn("lane_queue_full", result["deferred_reasons"])
        self.assertLessEqual(result["service"]["scheduled_tasks"], 36)
        self.assertGreater(result["event_measurement"]["event_token_count"], 0)
        self.assertGreater(
            result["event_measurement"]["deferred_event_token_count"]
            + result["event_measurement"]["assigned_event_token_count"],
            0,
        )
        self.assertFalse(result["service"]["is_hardware_measurement"])

    def test_strict_intention_latency_causes_defer_not_hidden_backlog(self):
        _units, tokens, _ = tokenize_scenario("quiet")
        intention = make_intention(max_latency_ns=1)
        lanes = make_lanes()
        scheduler = AdaptiveObservationScheduler()
        decision = scheduler.plan(
            (tokens[0],),
            intention,
            lanes,
            budget=SchedulerBudget(max_assignments=100),
        )
        self.assertEqual(decision.assignments, ())
        self.assertTrue(decision.deferred)
        self.assertTrue(all(item.reason == "latency_budget" for item in decision.deferred))

    def test_virtual_suite_distinguishes_quiet_sparse_occlusion_conflict_and_burst(self):
        report = run_virtual_experiments(use_cross_repository_adapters=False)
        self.assertEqual(report["scenario_count"], 5)
        rows = {item["scenario"]: item for item in report["scenario_results"]}
        self.assertGreater(
            rows["quiet"]["tokenizer"]["coalescing_ratio"],
            rows["sparse_motion"]["tokenizer"]["coalescing_ratio"],
        )
        self.assertGreater(rows["sparse_motion"]["token_count"], 0)
        self.assertGreater(rows["occlusion"]["token_count"], 0)
        self.assertGreater(rows["disagreement"]["conflicting_token_count"], 0)
        self.assertGreater(rows["burst"]["deferred_count"], 0)
        self.assertTrue(all(
            row["result_digest"] == digest({
                key: value for key, value in row.items()
                if key != "result_digest"
            })
            for row in rows.values()
        ))
        self.assertEqual(
            report["result_digest"],
            digest({
                key: value for key, value in report.items()
                if key != "result_digest"
            }),
        )
        self.assertFalse(any(
            row["service"]["is_hardware_measurement"]
            for row in rows.values()
        ))

    def test_virtual_suite_reports_event_coverage_and_advisory_ablation(self):
        report = run_virtual_experiments(
            scenarios=("quiet", "sparse_motion", "occlusion", "disagreement", "burst"),
            use_cross_repository_adapters=True,
            include_advisory_ablation=True,
        )
        rows = {item["scenario"]: item for item in report["scenario_results"]}
        self.assertEqual(rows["quiet"]["event_measurement"]["event_token_count"], 0)
        self.assertGreater(
            rows["sparse_motion"]["event_measurement"]["event_token_count"], 0
        )
        self.assertGreater(
            rows["occlusion"]["event_measurement"]["event_token_count"], 0
        )
        conflict_row = rows["disagreement"]
        self.assertGreater(conflict_row["conflicting_token_count"], 0)
        self.assertLess(
            conflict_row["conflicting_token_count"],
            conflict_row["token_count"],
            "deliberate disagreement should remain localized to event-bearing tokens",
        )
        ablation = report["advisory_ablation"]
        self.assertEqual(len(ablation["scenarios"]), 3)
        for comparison in ablation["scenarios"]:
            self.assertIn("event_coverage_ratio", comparison["delta"])
            self.assertGreaterEqual(
                comparison["advisory"]["event_measurement"]["event_token_coverage_ratio"],
                0.0,
            )
            self.assertLessEqual(
                comparison["advisory"]["event_measurement"]["event_token_coverage_ratio"],
                1.0,
            )
        self.assertIn("do not establish improved semantic accuracy", ablation["interpretation"])

    def test_virtual_suite_can_use_cross_repository_adapters_when_installed(self):
        report = run_virtual_experiments(use_cross_repository_adapters=True)
        self.assertEqual(report["scenario_count"], 5)
        for row in report["scenario_results"]:
            adapter_status = row["cross_repository_adapters"]
            self.assertIn("structural_vision", adapter_status)
            self.assertIn("summer_delta_attention", adapter_status)
            # Optional packages may be absent in a local test environment.
            # Their absence is explicit; they are never silently simulated.
            self.assertIn(
                adapter_status["structural_vision"]["enabled"],
                (True, False),
            )
            self.assertIn(
                adapter_status["summer_delta_attention"]["enabled"],
                (True, False),
            )
            self.assertIn("vip_morphogen", adapter_status)
            if adapter_status["vip_morphogen"]["enabled"]:
                vip = adapter_status["vip_morphogen"]
                self.assertEqual(vip["hypothesis_count"], row["token_count"])
                self.assertEqual(
                    vip["hypothesis_status_counts"]["hypothesis"],
                    vip["hypothesis_count"],
                )
                self.assertEqual(vip["hypothesis_status_counts"]["verified"], 0)


class FakeAsyncRuntime:
    def __init__(self, lane, intention, *, queue_full_count=0, mutate_result=None):
        self.lane = lane
        self.intention = intention
        self.lane_id = lane.spec.lane_id
        self.contract_digest = lane.contract_digest
        self.max_batch = lane.spec.max_batch
        self.queue_full_count = queue_full_count
        self.mutate_result = mutate_result
        self.pending = {}
        self.completions = []
        self.cancelled = []

    def submit(self, request):
        if self.queue_full_count:
            self.queue_full_count -= 1
            return LaneSubmitStatus.QUEUE_FULL
        self.pending[request.request_id] = request
        return LaneSubmitStatus.ACCEPTED

    def complete_request(self, request_id, *, partial=False, first_only=False):
        request = self.pending[request_id]
        observations = self.lane.observe_batch(
            request.tokens,
            request.predicates_by_token,
            self.intention,
        )
        if first_only:
            observations = observations[:1]
        if self.mutate_result and observations:
            observations = (self.mutate_result(observations[0]),) + observations[1:]
        self.completions.append(LaneCompletion(
            request_id=request_id,
            observations=tuple(observations),
            complete=not partial,
        ))
        if not partial:
            self.pending.pop(request_id, None)

    def poll(self, max_completions=16):
        result = self.completions[:max_completions]
        self.completions = self.completions[max_completions:]
        return tuple(result)

    def cancel(self, request_id):
        self.cancelled.append(request_id)
        return request_id in self.pending


class AsyncLaneHostTests(unittest.TestCase):
    def test_async_submit_poll_and_sufficiency_match_reference_execution(self):
        _units, tokens, _metrics = tokenize_scenario("quiet")
        intention = make_intention()
        lanes = make_lanes()
        scheduler = AdaptiveObservationScheduler()
        decision = scheduler.plan(tokens, intention, lanes)
        runtimes = tuple(FakeAsyncRuntime(lane, intention) for lane in lanes)
        host = AsyncLaneHost(runtimes, max_outstanding_batches=256)
        request_ids = host.dispatch(decision, tokens, intention, now_ns=100)
        self.assertTrue(request_ids)
        self.assertEqual(host.pending_count, len(request_ids))

        for runtime in runtimes:
            for request_id in tuple(runtime.pending):
                runtime.complete_request(request_id)
        report = host.poll(now_ns=200)
        self.assertEqual(len(report.completed_request_ids), len(request_ids))
        self.assertFalse(report.rejected_completions)
        receipts = host.sufficiency(tokens, intention)
        self.assertTrue(all(
            receipt.status == SufficiencyStatus.SUFFICIENT and receipt.verify()
            for receipt in receipts.values()
        ))
        self.assertEqual(host.pending_count, 0)
        self.assertEqual(host.metrics()["completed"], len(request_ids))

    def test_queue_full_submission_is_retained_and_retried_without_loss(self):
        _units, tokens, _metrics = tokenize_scenario("quiet")
        intention = make_intention()
        lane = make_lanes()[0]
        scheduler = AdaptiveObservationScheduler()
        decision = scheduler.plan((tokens[0],), intention, (lane,))
        runtime = FakeAsyncRuntime(lane, intention, queue_full_count=1)
        host = AsyncLaneHost((runtime,))
        request_ids = host.dispatch(decision, (tokens[0],), intention, now_ns=0)
        self.assertEqual(host.metrics()["queue_full"], 1)
        self.assertEqual(host.metrics()["pending"], 1)
        retried = host.retry_queued(now_ns=100)
        self.assertEqual(retried, request_ids)
        self.assertEqual(host.metrics()["submitted"], 1)
        runtime.complete_request(request_ids[0])
        host.poll(now_ns=200)
        self.assertEqual(host.pending_count, 0)

    def test_partial_completion_is_retained_until_final_batch_completion(self):
        _units, tokens, _ = tokenize_scenario("quiet")
        token = tokens[0]
        intention = IntentionSpec(
            intention_id=token.intention_id,
            revision=token.intention_revision,
            ground_version=token.ground_version,
            required_predicates=("appearance.energy", "edge.structure"),
        )
        spec = LaneSpec(
            lane_id="two-predicate-lane",
            backend="python",
            modalities=("image",),
            predicates=("appearance.energy", "edge.structure"),
        )
        lane = FeatureRuleLane(
            spec,
            {
                "appearance.energy": "luma_mean",
                "edge.structure": "edge_energy",
            },
        )
        scheduler = AdaptiveObservationScheduler()
        decision = scheduler.plan((token,), intention, (lane,))
        runtime = FakeAsyncRuntime(lane, intention)
        host = AsyncLaneHost((runtime,))
        request_id = host.dispatch(decision, (token,), intention, now_ns=0)[0]

        runtime.complete_request(request_id, partial=True, first_only=True)
        first = host.poll(now_ns=1)
        self.assertEqual(len(first.accepted_observations), 1)
        self.assertEqual(host.metrics()["partial_completions"], 1)
        self.assertEqual(host.pending_count, 1)
        self.assertEqual(
            host.sufficiency((token,), intention)[token.token_id].status,
            SufficiencyStatus.UNDER_OBSERVED,
        )

        runtime.complete_request(request_id, first_only=False)
        second = host.poll(now_ns=2)
        self.assertEqual(len(second.accepted_observations), 1)
        self.assertEqual(host.pending_count, 0)
        self.assertEqual(
            host.sufficiency((token,), intention)[token.token_id].status,
            SufficiencyStatus.SUFFICIENT,
        )

    def test_late_result_after_cancellation_is_rejected(self):
        _units, tokens, _ = tokenize_scenario("quiet")
        token = tokens[0]
        intention = IntentionSpec(
            intention_id=token.intention_id,
            revision=token.intention_revision,
            ground_version=token.ground_version,
            required_predicates=("appearance.energy",),
        )
        lane = FeatureRuleLane(
            LaneSpec(
                lane_id="cancel-lane",
                backend="python",
                modalities=("image",),
                predicates=("appearance.energy",),
            ),
            {"appearance.energy": "luma_mean"},
        )
        decision = AdaptiveObservationScheduler().plan((token,), intention, (lane,))
        runtime = FakeAsyncRuntime(lane, intention)
        host = AsyncLaneHost((runtime,))
        request_id = host.dispatch(decision, (token,), intention, now_ns=0)[0]
        self.assertEqual(host.cancel_all(reason="intention_superseded"), (request_id,))
        runtime.complete_request(request_id)
        report = host.poll(now_ns=1)
        self.assertFalse(report.accepted_observations)
        self.assertIn((request_id, "cancelled_request"), report.rejected_completions)
        self.assertEqual(host.sufficiency((token,), intention)[token.token_id].status,
                         SufficiencyStatus.UNDER_OBSERVED)

    def test_deadline_expires_request_before_late_completion_can_be_admitted(self):
        _units, tokens, _ = tokenize_scenario("quiet")
        token = tokens[0]
        intention = IntentionSpec(
            intention_id=token.intention_id,
            revision=token.intention_revision,
            ground_version=token.ground_version,
            required_predicates=("appearance.energy",),
            max_latency_ns=100,
        )
        lane = FeatureRuleLane(
            LaneSpec(
                lane_id="deadline-lane",
                backend="python",
                modalities=("image",),
                predicates=("appearance.energy",),
                service_ns_per_unit=1,
            ),
            {"appearance.energy": "luma_mean"},
        )
        decision = AdaptiveObservationScheduler().plan((token,), intention, (lane,))
        runtime = FakeAsyncRuntime(lane, intention)
        host = AsyncLaneHost((runtime,))
        request_id = host.dispatch(decision, (token,), intention, now_ns=10)[0]
        timeout = host.poll(now_ns=110)
        self.assertEqual(timeout.timed_out_request_ids, (request_id,))
        runtime.complete_request(request_id)
        late = host.poll(now_ns=111)
        self.assertFalse(late.accepted_observations)
        self.assertIn((request_id, "terminal_request"), late.rejected_completions)
        self.assertIn(request_id, runtime.cancelled)

    def test_async_plugin_cannot_self_certify_verified_result(self):
        _units, tokens, _ = tokenize_scenario("quiet")
        token = tokens[0]
        intention = IntentionSpec(
            intention_id=token.intention_id,
            revision=token.intention_revision,
            ground_version=token.ground_version,
            required_predicates=("appearance.energy",),
        )
        lane = FeatureRuleLane(
            LaneSpec(
                lane_id="self-certified-plugin",
                backend="python",
                modalities=("image",),
                predicates=("appearance.energy",),
            ),
            {"appearance.energy": "luma_mean"},
        )
        decision = AdaptiveObservationScheduler().plan((token,), intention, (lane,))
        runtime = FakeAsyncRuntime(
            lane,
            intention,
            mutate_result=lambda result: replace(result, status="verified"),
        )
        host = AsyncLaneHost((runtime,))
        request_id = host.dispatch(decision, (token,), intention, now_ns=0)[0]
        runtime.complete_request(request_id)
        report = host.poll(now_ns=1)
        self.assertFalse(report.accepted_observations)
        self.assertIn((request_id, "plugin_self_certified"), report.rejected_completions)
        self.assertEqual(
            host.sufficiency((token,), intention)[token.token_id].status,
            SufficiencyStatus.UNDER_OBSERVED,
        )

    def test_wrong_source_revision_result_is_rejected(self):
        _units, tokens, _ = tokenize_scenario("quiet")
        token = tokens[0]
        intention = IntentionSpec(
            intention_id=token.intention_id,
            revision=token.intention_revision,
            ground_version=token.ground_version,
            required_predicates=("appearance.energy",),
        )
        lane = FeatureRuleLane(
            LaneSpec(
                lane_id="stale-result-lane",
                backend="python",
                modalities=("image",),
                predicates=("appearance.energy",),
            ),
            {"appearance.energy": "luma_mean"},
        )
        decision = AdaptiveObservationScheduler().plan((token,), intention, (lane,))
        runtime = FakeAsyncRuntime(
            lane,
            intention,
            mutate_result=lambda result: replace(result, source_revision_id="f" * 64),
        )
        host = AsyncLaneHost((runtime,))
        request_id = host.dispatch(decision, (token,), intention, now_ns=0)[0]
        runtime.complete_request(request_id)
        report = host.poll(now_ns=1)
        self.assertFalse(report.accepted_observations)
        self.assertIn((request_id, "stale_source_or_intention"), report.rejected_completions)
        self.assertEqual(host.metrics()["rejected_results"], 1)

    def test_plan_cannot_be_replayed_against_replaced_lane_implementation(self):
        _units, tokens, _ = tokenize_scenario("quiet")
        token = tokens[0]
        intention = IntentionSpec(
            intention_id=token.intention_id,
            revision=token.intention_revision,
            ground_version=token.ground_version,
            required_predicates=("appearance.energy",),
        )
        spec = LaneSpec(
            lane_id="replaceable-lane",
            backend="python",
            modalities=("image",),
            predicates=("appearance.energy",),
        )
        original_lane = FeatureRuleLane(spec, {"appearance.energy": "luma_mean"})
        changed_lane = FeatureRuleLane(spec, {"appearance.energy": "edge_energy"})
        scheduler = AdaptiveObservationScheduler()
        decision = scheduler.plan((token,), intention, (original_lane,))
        self.assertNotEqual(original_lane.contract_digest, changed_lane.contract_digest)
        with self.assertRaises(ValueError):
            scheduler.execute(decision, (token,), intention, (changed_lane,))

        changed_runtime = FakeAsyncRuntime(changed_lane, intention)
        host = AsyncLaneHost((changed_runtime,))
        with self.assertRaises(ValueError):
            host.dispatch(decision, (token,), intention, now_ns=0)

    def test_async_host_state_manifest_binds_pending_and_accepted_results(self):
        _units, tokens, _ = tokenize_scenario("quiet")
        token = tokens[0]
        intention = IntentionSpec(
            intention_id=token.intention_id,
            revision=token.intention_revision,
            ground_version=token.ground_version,
            required_predicates=("appearance.energy",),
        )
        lane = FeatureRuleLane(
            LaneSpec(
                lane_id="manifest-lane",
                backend="python",
                modalities=("image",),
                predicates=("appearance.energy",),
            ),
            {"appearance.energy": "luma_mean"},
        )
        decision = AdaptiveObservationScheduler().plan((token,), intention, (lane,))
        runtime = FakeAsyncRuntime(lane, intention)
        host = AsyncLaneHost((runtime,))
        request_id = host.dispatch(decision, (token,), intention, now_ns=0)[0]
        before = host.state_manifest()
        self.assertEqual(before["schema"], "pixel.async-lane-host-state.v1")
        self.assertEqual(before["requests"][0]["request_id"], request_id)
        self.assertEqual(
            before["requests"][0]["status"],
            LaneRequestStatus.SUBMITTED.value,
        )
        before_body = {key: value for key, value in before.items() if key != "state_digest"}
        self.assertEqual(before["state_digest"], digest(before_body))

        runtime.complete_request(request_id)
        host.poll(now_ns=1)
        after = host.state_manifest()
        after_body = {key: value for key, value in after.items() if key != "state_digest"}
        self.assertEqual(after["state_digest"], digest(after_body))
        self.assertEqual(after["accepted_results"][0]["token_id"], token.token_id)
        self.assertEqual(after["requests"][0]["status"], LaneRequestStatus.COMPLETED.value)
        self.assertNotEqual(before["state_digest"], after["state_digest"])

    def test_invalid_or_duplicate_lane_runtime_identity_is_rejected(self):
        class BadRuntime:
            lane_id = "bad"
            contract_digest = "not-a-digest"
            max_batch = 0

        with self.assertRaises(TypeError):
            AsyncLaneHost((BadRuntime(),))


if __name__ == "__main__":
    unittest.main()
