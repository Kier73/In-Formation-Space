"""PIX-012: join multimodal observations before proposing an action.

The visual raster and accessibility tree are complementary projections of one
browser acquisition, not independent authenticated witnesses. PIX-006 owns
the source/Ground/Intention join; PIX-011 owns the browser observation and
successor semantics; PIX-005 owns dispatch/effect/recovery/publication.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import sys
import tempfile
from typing import Any, Mapping, Sequence

from experiments.pixel_multifield.affordance_replay.contracts import (
    ActionCandidate,
    SnapshotStamp,
    admit_action,
    digest,
)
from experiments.pixel_multifield.observer_join import join_contract as _join_contract
from experiments.pixel_multifield.observer_join.join_contract import (
    JoinIntention,
    JoinResult,
    ObserverReturn,
    SourcePin,
    join_observations,
)

# PIX-006's session module preserves its original flat-module import contract.
# Alias the package module rather than loading a second copy of its dataclasses.
sys.modules.setdefault("join_contract", _join_contract)
from experiments.pixel_multifield.observer_join.join_session import JoinSession  # noqa: E402

from experiments.pixel_multifield.observed_affordances.pix011 import (
    ACTION_MODELS,
    PIX011_HTML,
    _perform_action,
    observe_interface,
    predict_successor,
    refine_prediction_residual,
)

VISUAL_OBSERVER = "visual-raster"
ACCESSIBILITY_OBSERVER = "accessibility-tree"
REQUIRED_OBSERVERS = (VISUAL_OBSERVER, ACCESSIBILITY_OBSERVER)
VISUAL_CONTRACT = {
    "schema": "pixel012.visual-raster-observer.v1",
    "fields": ("frame_digest", "board_digest", "marker_visible", "marker_column"),
    "extractor": "PIX-011 board PNG decoded and sampled independently of DOM state",
}
ACCESSIBILITY_CONTRACT = {
    "schema": "pixel012.accessibility-observer.v1",
    "fields": ("accessibility_digest", "control_id", "operation", "role",
               "accessible_name", "enabled"),
    "extractor": "PIX-004 observed control/accessibility projection",
}
PROPOSAL_SCHEMA = "pixel012.action-proposal.v1"


@dataclass(frozen=True)
class ObserverBundle:
    intention: JoinIntention
    source_pin: SourcePin
    returns: tuple[ObserverReturn, ObserverReturn]

    def to_dict(self) -> dict[str, Any]:
        return {
            "intention": self.intention.to_dict(),
            "source_pin": self.source_pin.to_dict(),
            "observer_returns": [item.to_dict() for item in self.returns],
        }


@dataclass(frozen=True)
class ActionProposal:
    status: str
    reason: str
    candidate_id: str
    operation: str
    join_operation_id: str | None
    action_model_digest: str | None
    proposal_id: str | None
    prediction: Mapping[str, Any] | None

    @property
    def admitted(self) -> bool:
        return self.status == "admitted"

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": PROPOSAL_SCHEMA,
            "status": self.status,
            "reason": self.reason,
            "candidate_id": self.candidate_id,
            "operation": self.operation,
            "join_operation_id": self.join_operation_id,
            "action_model_digest": self.action_model_digest,
            "proposal_id": self.proposal_id,
            "prediction": dict(self.prediction) if self.prediction is not None else None,
        }


MODEL_PRECONDITIONS: Mapping[str, Mapping[str, Any]] = {
    "reveal": {
        "visual.marker_visible": False,
        "accessibility.enabled": True,
        "accessibility.role": "button",
        "accessibility.accessible_name": "Reveal target",
        "accessibility.operation": "reveal",
    },
    "step": {
        "visual.marker_visible": True,
        "accessibility.enabled": True,
        "accessibility.role": "button",
        "accessibility.accessible_name": "Step target",
        "accessibility.operation": "step",
    },
}


def source_pin_for(stamp: SnapshotStamp) -> SourcePin:
    """Bind the observer join to exact source, Ground, Intention and frame."""
    state = {
        "source_id": stamp.source_id,
        "source_revision": stamp.source_revision,
        "ground_version": stamp.ground_version,
        "intention_id": stamp.intention_id,
        "intention_revision": stamp.intention_revision,
        "frame_digest": stamp.frame_digest,
    }
    return SourcePin(
        source_id=stamp.source_id,
        revision=stamp.source_revision,
        state_digest=digest(state),
    )


def create_observer_bundle(observation: Any, affordance: Any) -> ObserverBundle:
    """Produce two typed projections pinned to the same exact PIX-011 frame."""
    stamp = observation.stamp
    candidate: ActionCandidate = affordance.candidate
    if candidate.stamp != stamp:
        raise ValueError("affordance candidate is not pinned to the supplied observation")
    pin = source_pin_for(stamp)
    intention = JoinIntention(
        intention_id=stamp.intention_id,
        revision=stamp.intention_revision,
        source_id=stamp.source_id,
        target_ground=stamp.ground_version,
        freshness="current",
    )
    sequence = max(1, stamp.source_revision + 1)
    visual = ObserverReturn.create(
        observer_id=VISUAL_OBSERVER,
        modality="visual-raster",
        observer_contract_digest=digest(VISUAL_CONTRACT),
        source_pin=pin,
        observation_ground=stamp.ground_version,
        intention_id=stamp.intention_id,
        intention_revision=stamp.intention_revision,
        observer_epoch="pix012-visual-raster-contract-v1",
        sequence=sequence,
        fields={
            "visual.frame_digest": stamp.frame_digest,
            "visual.board_digest": observation.board_digest,
            "visual.marker_visible": observation.marker_visible,
            "visual.marker_column": observation.marker_column,
        },
    )
    accessibility = ObserverReturn.create(
        observer_id=ACCESSIBILITY_OBSERVER,
        modality="accessibility-tree",
        observer_contract_digest=digest(ACCESSIBILITY_CONTRACT),
        source_pin=pin,
        observation_ground=stamp.ground_version,
        intention_id=stamp.intention_id,
        intention_revision=stamp.intention_revision,
        observer_epoch="pix012-accessibility-contract-v1",
        sequence=sequence,
        fields={
            "accessibility.accessibility_digest": observation.accessibility_digest,
            "accessibility.control_id": candidate.control_id,
            "accessibility.operation": candidate.operation,
            "accessibility.role": candidate.role,
            "accessibility.accessible_name": candidate.accessible_name,
            "accessibility.enabled": candidate.enabled,
        },
    )
    return ObserverBundle(intention, pin, (visual, accessibility))


def join_bundle(
    bundle: ObserverBundle,
    *,
    current_stamp: SnapshotStamp,
    returns: Sequence[ObserverReturn] | None = None,
) -> JoinResult:
    """Use PIX-006's fail-closed join; no majority or last-writer resolution."""
    current_pin = source_pin_for(current_stamp)
    return join_observations(
        bundle.intention,
        tuple(bundle.returns if returns is None else returns),
        required_observers=REQUIRED_OBSERVERS,
        current_pin=current_pin,
    )


def model_contract_digest(operation: str) -> str | None:
    model = ACTION_MODELS.get(operation)
    preconditions = MODEL_PRECONDITIONS.get(operation)
    if model is None or preconditions is None:
        return None
    return digest({
        "schema": "pixel012.verified-action-model.v1",
        "operation": operation,
        "pix011_model_digest": model.model_digest,
        "required_observers": list(REQUIRED_OBSERVERS),
        "preconditions": dict(preconditions),
        "successor_contract": {
            "expected_revision_delta": 1,
            "source": "PIX-011 ActionModel",
            "comparison": "fresh successor observation",
        },
        "verifier": "pixel012.joined-fields-verifier.v1",
    })


def admit_joined_proposal(
    observation: Any,
    affordance: Any,
    bundle: ObserverBundle,
    joined: JoinResult,
    *,
    join_operation_id: str | None = None,
) -> ActionProposal:
    """Verify provenance, modality coverage, model preconditions and prediction."""
    candidate: ActionCandidate = affordance.candidate

    def refuse(status: str, reason: str, model_digest: str | None = None) -> ActionProposal:
        return ActionProposal(
            status, reason, candidate.candidate_id, candidate.operation,
            join_operation_id, model_digest, None, None,
        )

    if not joined.joined:
        return refuse("observer_join_" + joined.status, joined.reason)
    if tuple(sorted(joined.contributors)) != tuple(sorted(REQUIRED_OBSERVERS)):
        return refuse("observer_coverage_mismatch", "required visual and accessibility contributors are not both present")
    if joined.intention != bundle.intention.to_dict():
        return refuse("intention_mismatch", "joined evidence names a different Intention")
    if joined.source_pin != bundle.source_pin.to_dict():
        return refuse("source_pin_mismatch", "joined evidence does not match the proposed source pin")
    if bundle.source_pin != source_pin_for(observation.stamp):
        return refuse("stale_source", "observer bundle is not pinned to the current observation")
    if candidate.stamp != observation.stamp:
        return refuse("stale_candidate", "candidate and observation stamps differ")

    action_admission = admit_action(candidate, observation.stamp)
    if not action_admission.admitted:
        return refuse(action_admission.status, action_admission.reason)

    fields = dict(joined.fields)
    required_fields = {
        "visual.frame_digest", "visual.board_digest", "visual.marker_visible",
        "visual.marker_column", "accessibility.accessibility_digest",
        "accessibility.control_id", "accessibility.operation",
        "accessibility.role", "accessibility.accessible_name",
        "accessibility.enabled",
    }
    if not required_fields.issubset(fields):
        return refuse("insufficient_observation", "joined evidence omits required modality fields")
    if (
        fields["visual.frame_digest"] != observation.stamp.frame_digest
        or fields["visual.board_digest"] != observation.board_digest
        or fields["visual.marker_visible"] != observation.marker_visible
        or fields["visual.marker_column"] != observation.marker_column
    ):
        return refuse("visual_evidence_mismatch", "joined raster evidence differs from the current observation")
    if (
        fields["accessibility.accessibility_digest"] != observation.accessibility_digest
        or fields["accessibility.control_id"] != candidate.control_id
        or fields["accessibility.operation"] != candidate.operation
        or fields["accessibility.role"] != candidate.role
        or fields["accessibility.accessible_name"] != candidate.accessible_name
        or fields["accessibility.enabled"] != candidate.enabled
    ):
        return refuse("accessibility_evidence_mismatch", "joined accessibility evidence differs from the candidate")

    model = ACTION_MODELS.get(candidate.operation)
    required_conditions = MODEL_PRECONDITIONS.get(candidate.operation)
    contract_digest = model_contract_digest(candidate.operation)
    if model is None or required_conditions is None or contract_digest is None:
        return refuse("unsupported_operation", "no versioned local action model admits this operation")
    for field_name, expected in required_conditions.items():
        if fields.get(field_name) != expected:
            return refuse(
                "model_precondition_not_met",
                "required precondition " + field_name + " was not supplied with its expected value",
                contract_digest,
            )
    if candidate.enabled is not True:
        return refuse("unknown_or_disabled", "accessibility enabledness is not explicitly true", contract_digest)
    if candidate.role != "button":
        return refuse("unsupported_role", "the model requires a button affordance", contract_digest)

    try:
        prediction = predict_successor(affordance, observation)
    except (ValueError, KeyError, TypeError) as exc:
        return refuse("prediction_refused", str(exc), contract_digest)
    proposal_id = digest({
        "schema": PROPOSAL_SCHEMA,
        "candidate_id": candidate.candidate_id,
        "source_pin": bundle.source_pin.to_dict(),
        "intention": bundle.intention.to_dict(),
        "join_operation_id": join_operation_id,
        "action_model_digest": contract_digest,
        "prediction": prediction.to_dict(),
    })
    return ActionProposal(
        "admitted",
        "visual and accessibility projections joined on one source pin; model preconditions satisfied",
        candidate.candidate_id,
        candidate.operation,
        join_operation_id,
        contract_digest,
        proposal_id,
        prediction.to_dict(),
    )


def persist_join(
    writer: Any,
    artifacts: Any,
    ledger: Any,
    bundle: ObserverBundle,
    *,
    join_id: str,
    logical_time: int,
) -> tuple[JoinSession, JoinResult]:
    """Retain observer receipts and publish their exact joined result in FileVisor."""
    session = JoinSession.begin(
        writer,
        artifacts,
        ledger,
        join_id=join_id,
        intention=bundle.intention,
        required_observers=REQUIRED_OBSERVERS,
        logical_time=logical_time,
    )
    session.record_return(bundle.returns[0], logical_time=logical_time + 1)
    session.record_return(bundle.returns[1], logical_time=logical_time + 2)
    result = session.compose(
        current_pin=bundle.source_pin,
        logical_time=logical_time + 3,
    )
    if result.joined:
        session.publish(logical_time=logical_time + 6)
    return session, result


def _run_trial(*, drift: bool) -> dict[str, Any]:
    from filevisor import ArtifactStore, JournalWriter, OperationLedger
    from playwright.sync_api import sync_playwright

    with tempfile.TemporaryDirectory(prefix="pixel012-") as temporary:
        root = Path(temporary)
        writer = JournalWriter(root / "events.fvjr", root / "events.fvji", stride=1)
        artifacts = ArtifactStore(root / "artifacts")
        ledger = OperationLedger(writer, artifacts)
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True)
                try:
                    context = browser.new_context(
                        viewport={"width": 760, "height": 240},
                        device_scale_factor=1,
                        color_scheme="light",
                        locale="en-US",
                        timezone_id="UTC",
                        reduced_motion="reduce",
                    )
                    try:
                        context.set_offline(True)
                        page = context.new_page()
                        page.set_content(PIX011_HTML, wait_until="domcontentloaded")
                        page.evaluate("(drift) => window.configureFixture({drift})", drift)
                        current = observe_interface(page)
                        actions = []
                        joins = []
                        for index, operation in enumerate(("reveal", "step")):
                            affordance = current.candidate(operation)
                            bundle = create_observer_bundle(current, affordance)
                            join_id = digest({
                                "schema": "pixel012.join-id.v1",
                                "candidate_id": affordance.candidate.candidate_id,
                                "source_pin": bundle.source_pin.to_dict(),
                                "intention": bundle.intention.to_dict(),
                            })
                            base_time = 10 + index * 30
                            session, joined = persist_join(
                                writer, artifacts, ledger, bundle,
                                join_id=join_id, logical_time=base_time,
                            )
                            proposal = admit_joined_proposal(
                                current, affordance, bundle, joined,
                                join_operation_id=session.result_operation_id,
                            )
                            if not proposal.admitted or session.status != "published":
                                raise AssertionError(
                                    "action proposal not admitted after published join: "
                                    + proposal.status + " / " + proposal.reason
                                )
                            successor, action_record = _perform_action(
                                page,
                                affordance,
                                current,
                                writer=writer,
                                ledger=ledger,
                                logical_time=base_time + 12,
                            )
                            if action_record["prediction"] != dict(proposal.prediction):
                                raise AssertionError("PIX-012 proposal diverged from PIX-011 prediction")
                            action_record["proposal"] = proposal.to_dict()
                            action_record["observer_join"] = {
                                "status": joined.status,
                                "contributors": list(joined.contributors),
                                "source_pin": dict(joined.source_pin or {}),
                                "operation_id": session.result_operation_id,
                                "result_digest": session.result_digest,
                                "published": session.published,
                                "observer_digests": {
                                    item.observer_id: item.payload_digest
                                    for item in bundle.returns
                                },
                            }
                            actions.append(action_record)
                            joins.append({
                                "join_id": join_id,
                                "status": session.status,
                                "operation_id": session.result_operation_id,
                                "result_digest": session.result_digest,
                            })
                            current = successor

                        residual = None
                        drift_action = actions[-1]
                        if not drift_action["comparison"]["matches"]:
                            predicted_column = drift_action["prediction"]["marker_column"]
                            observed_column = current.marker_column
                            if predicted_column is None or observed_column is None:
                                raise AssertionError("prediction residual could not be localized")
                            residual = refine_prediction_residual(
                                current,
                                predicted_column=predicted_column,
                                observed_column=observed_column,
                                scenario="drift" if drift else "baseline",
                            )
                        return {
                            "scenario": "drift" if drift else "baseline",
                            "actions": actions,
                            "joins": joins,
                            "final_observation": current.summary(),
                            "prediction_residual": residual,
                        }
                    finally:
                        context.close()
                finally:
                    browser.close()
        finally:
            writer.close()


def run_experiment() -> dict[str, Any]:
    """Execute source-pinned admission, FileVisor publication and successor tests."""
    baseline = _run_trial(drift=False)
    drift = _run_trial(drift=True)
    baseline_matches = all(item["comparison"]["matches"] for item in baseline["actions"])
    drift_step = drift["actions"][-1]
    drift_detected = (
        not drift_step["comparison"]["matches"]
        and "marker_position" in drift_step["comparison"]["mismatches"]
    )
    all_joins_published = all(
        join["status"] == "published" and join["operation_id"] and join["result_digest"]
        for trial in (baseline, drift) for join in trial["joins"]
    )
    all_effects_published = all(
        item["lifecycle_status"] == "published"
        for trial in (baseline, drift) for item in trial["actions"]
    )
    residual = drift["prediction_residual"]
    residual_verified = bool(
        residual
        and residual["exact_member_coverage"]
        and all(item["verified"] for item in residual["refined_children"])
    )
    acceptance = {
        "all_visual_accessibility_joins_published": all_joins_published,
        "all_action_models_admitted_only_after_join": all(
            item["proposal"]["status"] == "admitted"
            and item["observer_join"]["published"]
            for trial in (baseline, drift) for item in trial["actions"]
        ),
        "all_action_lifecycles_published": all_effects_published,
        "baseline_successors_match": baseline_matches,
        "fault_injected_successor_drift_detected": drift_detected,
        "residual_localized_and_refinement_verified": residual_verified,
    }
    if not all(acceptance.values()):
        raise AssertionError("PIX-012 acceptance conditions failed: " + repr(acceptance))
    body = {
        "schema": "ifs.pixel-multi-observer-action-admission.v0.1",
        "experiment": "PIX-012 — Source-pinned multi-observer action admission",
        "deterministic": True,
        "observer_contracts": {
            VISUAL_OBSERVER: VISUAL_CONTRACT,
            ACCESSIBILITY_OBSERVER: ACCESSIBILITY_CONTRACT,
        },
        "observer_relationship": (
            "Complementary modality projections from one offline Playwright acquisition. "
            "Distinct modalities are not represented as independent authenticated witnesses."
        ),
        "reused_contracts": [
            "PIX-004 ActionCandidate and SnapshotStamp",
            "PIX-005 ActionLifecycle and EffectReceipt",
            "PIX-006 ObserverReturn, JoinIntention, join_observations and JoinSession",
            "PIX-009 AdaptiveTokenizer residual refinement",
            "PIX-011 browser raster observation, action model and successor verification",
            "FileVisor ArtifactStore, JournalWriter and OperationLedger",
        ],
        "trials": {"baseline": baseline, "drift": drift},
        "acceptance": acceptance,
        "scope": (
            "Finite synthetic offline browser fixture. Action models are explicit and versioned, "
            "not learned. The observer join provides exact source/Ground/Intention consistency "
            "for these declared fields; it does not establish physical truth, authentication, "
            "independent-host quorum, universal transition congruence, or safe arbitrary remote "
            "effects. FileVisor records this local fixture's joins and action results."
        ),
    }
    body["result_digest"] = digest(body)
    return body
