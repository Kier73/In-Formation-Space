from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "bridges" / "hypothesis-revision"))

try:
    from hypothesis_revision import HypothesisDefinition, HypothesisRevisionLedger  # noqa: E402
    HYPOTHESIS_LEDGER_AVAILABLE = True
except ImportError:  # standalone package verification outside the IFS checkout
    HYPOTHESIS_LEDGER_AVAILABLE = False
from experiment import (  # noqa: E402
    EffectOwner,
    GroundPin,
    IdempotencyConflict,
    Intention,
    ObservationPath,
    build_report,
    evaluate_receipt,
    run_crash_recovery,
)


class InterventionAwareMeasurementTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.owner = EffectOwner(Path(self.temp.name) / "source.json")

    def intention(self, pin, *, revision=0, freshness="snapshot", query="read-value", expected=(0, 1, 2, 3)):
        return Intention(
            "task-1", revision, query, freshness, pin.ground_version, expected,
            pin if freshness == "snapshot" else None,
        )

    def observed_path(self, intention, request_id="attempt-1"):
        requested_pin, _ = self.owner.snapshot()
        path = ObservationPath(request_id, intention, requested_pin)
        path.dispatch_and_admit()
        receipt = path.capture(self.owner.snapshot())
        path.return_and_authorize()
        path.interpret()
        return path, receipt

    def test_historical_snapshot_remains_valid_after_source_advances(self):
        old_pin, _ = self.owner.snapshot()
        old_intention = self.intention(old_pin)
        path = ObservationPath("snapshot-in-flight", old_intention, old_pin)
        path.dispatch_and_admit()
        receipt = path.capture(self.owner.snapshot())
        self.owner.apply_delta("advance-1", 1)
        self.owner.publish("advance-1")
        current_pin, _ = self.owner.snapshot()
        path.return_and_authorize()
        path.interpret()
        result = path.resolve(old_intention, current_pin)
        self.assertEqual(result["status"], "query_determined")
        self.assertEqual(result["source_pin"]["state_revision"], 0)

    def test_current_state_intention_rejects_delayed_observation_from_old_revision(self):
        pin0, _ = self.owner.snapshot()
        current_intention = self.intention(pin0, freshness="current")
        path = ObservationPath("delayed", current_intention, pin0)
        path.dispatch_and_admit()
        receipt = path.capture(self.owner.snapshot())
        path.return_and_authorize()
        self.owner.apply_delta("advance-1", 1)
        self.owner.publish("advance-1")
        path.interpret()
        current_pin, _ = self.owner.snapshot()
        result = path.resolve(current_intention, current_pin)
        self.assertEqual(result["reason"], "source revision changed")
        self.assertEqual(path.status, "unresolved")
        self.assertTrue(receipt.verify())  # stale for this query, still valid historical evidence

    def test_same_query_can_be_retried_against_new_current_revision(self):
        self.owner.apply_delta("advance-1", 1)
        self.owner.publish("advance-1")
        pin, _ = self.owner.snapshot()
        intention = self.intention(pin, freshness="current")
        path, _ = self.observed_path(intention, "fresh-after-change")
        result = path.resolve(intention, self.owner.snapshot()[0])
        self.assertEqual(result["status"], "query_determined")
        self.assertEqual(result["value"], 1)

    def test_out_of_order_returns_cannot_override_source_revision_order(self):
        pin0, _ = self.owner.snapshot()
        intention = self.intention(pin0, freshness="current")
        older = ObservationPath("request-older", intention, pin0)
        older.dispatch_and_admit()
        older.capture(self.owner.snapshot())  # capture at r0; delay delivery

        self.owner.apply_delta("advance-1", 1)
        self.owner.publish("advance-1")
        pin1, _ = self.owner.snapshot()
        newer = ObservationPath("request-newer", intention, pin1)
        newer.dispatch_and_admit()
        newer.capture(self.owner.snapshot())

        # The newer result is delivered and resolved first.
        newer.return_and_authorize()
        newer.interpret()
        self.assertEqual(newer.resolve(intention, pin1)["status"], "query_determined")

        # The older result arrives later, but remains bound to r0.
        older.return_and_authorize()
        older.interpret()
        self.assertEqual(older.resolve(intention, pin1)["reason"], "source revision changed")

    def test_intention_revision_change_prevents_silent_reinterpretation(self):
        pin, _ = self.owner.snapshot()
        old_intention = self.intention(pin, freshness="current")
        _, receipt = self.observed_path(old_intention)
        revised = self.intention(pin, revision=1, freshness="current", query="read-parity")
        result = evaluate_receipt(receipt, revised, pin)
        self.assertEqual(result["reason"], "intention revision changed")

    def test_ground_version_change_invalidates_old_observation(self):
        pin, _ = self.owner.snapshot()
        intention = self.intention(pin, freshness="current")
        _, receipt = self.observed_path(intention)
        next_ground_pin = GroundPin(pin.source_id, "ground-v2", pin.state_revision, "f" * 64)
        next_intention = Intention("task-1", 0, "read-value", "current", "ground-v2", (0, 1, 2, 3))
        result = evaluate_receipt(receipt, next_intention, next_ground_pin)
        self.assertEqual(result["reason"], "Ground version changed")

    def test_event_order_and_receipt_chain_are_enforced(self):
        pin, _ = self.owner.snapshot()
        intention = self.intention(pin)
        path = ObservationPath("order", intention, pin)
        with self.assertRaises(ValueError):
            path.advance("returned")
        path.dispatch_and_admit()
        path.capture(self.owner.snapshot())
        path.return_and_authorize()
        path.interpret()
        path.resolve(intention, pin)
        self.assertTrue(path.verify_event_chain())
        path.events[1]["details"]["request_id"] = "tampered"
        self.assertFalse(path.verify_event_chain())

    def test_idempotent_effect_retry_does_not_repeat_source_transition(self):
        before, _ = self.owner.snapshot()
        first, created = self.owner.apply_delta("effect-1", 1)
        second, created_again = self.owner.apply_delta("effect-1", 1)
        after, value = self.owner.snapshot()
        self.assertTrue(created)
        self.assertFalse(created_again)
        self.assertEqual(before.state_revision + 1, after.state_revision)
        self.assertEqual(value, 1)
        self.assertEqual(first["after_pin"], second["after_pin"])

    def test_payload_tampering_is_not_interpreted_as_a_measurement(self):
        pin, _ = self.owner.snapshot()
        intention = self.intention(pin, freshness="current")
        _, receipt = self.observed_path(intention)
        tampered = replace(receipt, value=receipt.value + 1)
        self.assertFalse(tampered.verify())
        self.assertEqual(evaluate_receipt(tampered, intention, pin)["reason"], "receipt integrity failure")

    def test_rejected_and_unadmitted_returns_never_reach_interpretation(self):
        pin, _ = self.owner.snapshot()
        intention = self.intention(pin)
        rejected = ObservationPath("rejected", intention, pin)
        rejected.advance("dispatched")
        rejected.fail_after_dispatch("rejected", "receiver denied admission")
        self.assertEqual(rejected.status, "rejected")
        with self.assertRaises(ValueError):
            rejected.interpret()

        unadmitted = ObservationPath("unadmitted", intention, pin)
        unadmitted.advance("dispatched")
        unadmitted.fail_after_dispatch("returned_unadmitted", "missing receiver receipt")
        self.assertEqual(unadmitted.status, "returned_unadmitted")
        with self.assertRaises(ValueError):
            unadmitted.interpret()

    def test_idempotency_key_cannot_be_reused_for_different_effect(self):
        self.owner.apply_delta("effect-1", 1)
        with self.assertRaises(IdempotencyConflict):
            self.owner.apply_delta("effect-1", 2)

    def test_hard_kill_after_commit_replays_publication_without_reapplying(self):
        result = run_crash_recovery(Path(self.temp.name) / "hard-kill")
        self.assertEqual(result["worker_exit_code"], 73)
        self.assertEqual(result["source_revision_after_crash"], 1)
        self.assertEqual(result["source_revision_after_replay"], 1)
        self.assertFalse(result["retry_created_new_effect"])
        self.assertEqual(result["operation_count"], 1)
        self.assertEqual(result["publication_status_after_resume"], "published")

    def test_corrupt_owner_store_fails_closed(self):
        path = Path(self.temp.name) / "source.json"
        path.write_text('{"schema":"corrupt"}', encoding="utf-8")
        with self.assertRaises(ValueError):
            EffectOwner(path)


@unittest.skipUnless(HYPOTHESIS_LEDGER_AVAILABLE, "run from an In-Formation-Space checkout to exercise the existing hypothesis ledger")
class HypothesisRevisionIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.owner = EffectOwner(Path(self.temp.name) / "source.json")
        self.ledger = HypothesisRevisionLedger((
            HypothesisDefinition("H1", "Only values 0 and 1 are expected."),
            HypothesisDefinition("H2", "The observer is complete for this Ground."),
        ))

    def test_authorized_unpredicted_observation_proposes_but_does_not_activate(self):
        self.owner.apply_delta("advance-1", 1)
        self.owner.apply_delta("advance-2", 1)
        pin, _ = self.owner.snapshot()
        intention = Intention("task-2", 0, "binary-only-value", "current", pin.ground_version, (0, 1))
        path = ObservationPath("mismatch-1", intention, pin)
        path.dispatch_and_admit()
        path.capture(self.owner.snapshot())
        path.return_and_authorize()
        path.interpret()
        result = path.resolve(intention, self.owner.snapshot()[0])
        self.assertEqual(result["reason"], "interpreted observation value was not predicted by the policy")
        candidate = self.ledger.propose_from_unresolved_attempt(
            path.to_hypothesis_attempt(), "H3", "A new state class is needed.",
            proposal_method="dcp003-counterexample-handoff", proposer="experiment",
        )
        self.assertEqual(candidate.hypothesis_id, "H3")
        self.assertEqual(len(self.ledger.current_revision.hypotheses), 2)
        self.assertIsNone(candidate.validation_result)
        self.ledger.validate_candidate("H3", "supported", validation_ref="validation:H3", validator="independent-fixture-check")
        revised = self.ledger.activate_supported(revision_id="revision-0002", actor="receiver")
        self.assertEqual({h.hypothesis_id for h in revised.hypotheses}, {"H1", "H2", "H3"})
        self.assertEqual(len(self.ledger.revisions), 2)

    def test_stale_observation_cannot_be_mislabelled_as_model_mismatch(self):
        pin, _ = self.owner.snapshot()
        intention = Intention("task-2", 0, "read-value", "current", pin.ground_version, (0, 1, 2, 3))
        path = ObservationPath("stale-not-mismatch", intention, pin)
        path.dispatch_and_admit()
        path.capture(self.owner.snapshot())
        path.return_and_authorize()
        self.owner.apply_delta("advance", 1)
        path.interpret()
        path.resolve(intention, self.owner.snapshot()[0])
        with self.assertRaises(ValueError):
            self.ledger.propose_from_unresolved_attempt(
                path.to_hypothesis_attempt(), "H3", "not a model mismatch",
                proposal_method="invalid-handoff", proposer="experiment",
            )

    def test_no_result_timeout_cannot_create_hypothesis_candidate(self):
        pin, _ = self.owner.snapshot()
        intention = Intention("task-2", 0, "read-value", "current", pin.ground_version, (0, 1, 2, 3))
        path = ObservationPath("timeout", intention, pin)
        path.dispatch_and_admit()
        path.finish_no_result("provider timed out")
        self.assertEqual(path.status, "no_result")
        with self.assertRaises(ValueError):
            self.ledger.propose_from_unresolved_attempt(
                path.to_hypothesis_attempt(), "H3", "timeout must not alter model",
                proposal_method="invalid-handoff", proposer="experiment",
            )


class ReportTests(unittest.TestCase):
    def test_report_rebuild_is_deterministic_and_all_invariants_hold(self):
        first, second = build_report(), build_report()
        self.assertEqual(first["content_digest"], second["content_digest"])
        self.assertTrue(all(first["invariants"].values()))


if __name__ == "__main__":
    unittest.main(verbosity=2)
