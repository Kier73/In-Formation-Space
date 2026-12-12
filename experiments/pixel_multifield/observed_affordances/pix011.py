"""PIX-011: observed affordances, predictive interaction and residual refinement.

This offline browser experiment composes PIX-004 affordance capture,
PIX-005 action lifecycle, and PIX-009 adaptive tokens. Candidate actions come
from visible browser controls plus independent pixel/DOM/accessibility capture.
Only allow-listed local actions may execute. Predictions are checked against
fresh successor evidence; a mismatch triggers source-pinned local refinement.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import json
import sys
import tempfile
from pathlib import Path
from typing import Any, Mapping, Sequence

from PIL import Image

from experiments.pixel_multifield.affordance_replay import contracts as affordance_contracts
from experiments.pixel_multifield.affordance_replay.contracts import (
    ActionCandidate,
    ActionAdmission,
    SnapshotStamp,
    admit_action,
    digest,
)

# PIX-004's browser adapter uses its original local-module import convention.
# Alias that exact module before importing it so ActionCandidate identity is shared.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "affordance_replay"))
_previous_contracts_module = sys.modules.get("contracts")
sys.modules["contracts"] = affordance_contracts
try:
    from browser_ground import FIXTURE_HTML, capture_affordances  # noqa: E402
finally:
    if _previous_contracts_module is None:
        sys.modules.pop("contracts", None)
    else:
        sys.modules["contracts"] = _previous_contracts_module

from experiments.pixel_multifield.action_lifecycle.lifecycle import (  # noqa: E402
    ActionLifecycle,
    EffectReceipt,
)
from experiments.pixel_multifield.adaptive_observation.contracts import (  # noqa: E402
    IntentionSpec,
    ObservationUnit,
)
from experiments.pixel_multifield.adaptive_observation.tokenizer import (  # noqa: E402
    AdaptiveTokenizer,
    TokenizerConfig,
)

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover - exercised only in minimal local installs
    sync_playwright = None


SOURCE_ID = "pix011-offline-observed-interface"
GROUND_VERSION = "pix011-interface-ground-v1"
INTENTION_ID = "pix011-track-visible-object"
GRID_WIDTH = 8
CELL_WIDTH = 32
CELL_GAP = 2
CELL_PITCH = CELL_WIDTH + CELL_GAP
CELL_PADDING = 2
MARKER_RGB_THRESHOLD = (200, 100, 120)


PIX011_HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>PIX-011 observed affordance fixture</title>
<style>
  html, body { margin:0; width:760px; min-height:220px; }
  body { box-sizing:border-box; padding:18px; background:#f4f1e8;
         color:#18212b; font:14px Arial,sans-serif; }
  #controls { display:flex; align-items:center; gap:8px; flex-wrap:nowrap; }
  button, [role=button] { box-sizing:border-box; min-height:34px;
      padding:7px 11px; border:1px solid #243447; border-radius:4px;
      background:#d9e7f3; color:#18212b; font:inherit; }
  button:disabled { opacity:.45; }
  #custom { display:inline-flex; align-items:center; }
  #status { min-height:18px; margin:14px 0 8px; font-weight:600; }
  #board { position:relative; display:grid;
      grid-template-columns:repeat(8,32px); gap:2px; width:max-content;
      padding:2px; border:1px solid #0f172a; background:#0f172a; }
  .cell { width:32px; height:32px; background:#334155; }
  .cell.marker { background:#ef233c; }
  #occluder { position:absolute; inset:3px; z-index:2;
      background:#718096; opacity:1; pointer-events:none; }
  #occluder[hidden] { display:none; }
  #hidden-decoy { display:none; }
</style>
</head>
<body>
<main>
  <div id="controls">
    <button id="reveal" data-action="reveal"
        aria-label="Reveal target">Reveal target</button>
    <button id="step" data-action="step"
        aria-label="Step target" disabled>Step target</button>
    <button id="locked" data-action="locked"
        aria-label="Locked operation" disabled>Locked operation</button>
    <button id="unmodelled" data-action="external_navigation"
        aria-label="Open external destination">Open external destination</button>
    <div id="custom" role="button" data-action="custom"
        aria-label="Custom control">Custom control</div>
    <button id="hidden-decoy" data-action="hidden_decoy">Hidden decoy</button>
  </div>
  <p id="status" aria-live="polite">Target occluded</p>
  <div id="board" aria-label="Eight-cell target field">
    <div class="cell"></div><div class="cell"></div><div class="cell"></div>
    <div class="cell"></div><div class="cell"></div><div class="cell"></div>
    <div class="cell"></div><div class="cell"></div>
    <div id="occluder"></div>
  </div>
</main>
<script>
(() => {
  let sourceRevision = 0;
  let markerColumn = 3;
  let revealed = false;
  let stepDelta = 1;

  const cells = Array.from(document.querySelectorAll(".cell"));
  const reveal = document.getElementById("reveal");
  const step = document.getElementById("step");
  const status = document.getElementById("status");
  const occluder = document.getElementById("occluder");

  function render() {
    cells.forEach((cell, index) => {
      cell.classList.toggle("marker", revealed && index === markerColumn);
    });
    occluder.hidden = revealed;
    reveal.disabled = revealed;
    step.disabled = !revealed;
    status.textContent = !revealed
      ? "Target occluded"
      : (markerColumn === 3 ? "Target revealed" : "Target at column " + markerColumn);
  }

  reveal.addEventListener("click", () => {
    if (!revealed) {
      revealed = true;
      sourceRevision += 1;
      render();
    }
  });

  step.addEventListener("click", () => {
    if (revealed) {
      markerColumn = (markerColumn + stepDelta) % 8;
      sourceRevision += 1;
      render();
    }
  });

  window.fixtureRevision = () => sourceRevision;
  window.bumpRevisionWithoutVisualChange = () => { sourceRevision += 1; };
  window.configureFixture = (options) => {
    stepDelta = options && options.drift ? 2 : 1;
  };
  render();
})();
</script>
</body>
</html>
"""


@dataclass(frozen=True)
class SpatialAffordance:
    candidate: ActionCandidate
    bounds: Mapping[str, float]
    relations: tuple[str, ...]
    spatial_evidence_digest: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "candidate": self.candidate.to_dict(),
            "candidate_id": self.candidate.candidate_id,
            "bounds": dict(self.bounds),
            "relations": list(self.relations),
            "spatial_evidence_digest": self.spatial_evidence_digest,
        }


@dataclass(frozen=True)
class InterfaceObservation:
    stamp: SnapshotStamp
    png_digest: str
    dom_digest: str
    accessibility_digest: str
    board_png: bytes
    board_digest: str
    marker_column: int | None
    status_text: str
    affordances: tuple[SpatialAffordance, ...]

    @property
    def marker_visible(self) -> bool:
        return self.marker_column is not None

    def summary(self) -> dict[str, Any]:
        return {
            "source_revision": self.stamp.source_revision,
            "frame_digest": self.stamp.frame_digest,
            "png_digest": self.png_digest,
            "dom_digest": self.dom_digest,
            "accessibility_digest": self.accessibility_digest,
            "board_digest": self.board_digest,
            "marker_visible": self.marker_visible,
            "marker_column": self.marker_column,
            "status_text": self.status_text,
        }

    def candidate(self, operation: str) -> SpatialAffordance:
        matches = [
            item for item in self.affordances
            if item.candidate.operation == operation
        ]
        if len(matches) != 1:
            raise ValueError(
                f"expected exactly one {operation!r} affordance, found {len(matches)}"
            )
        return matches[0]


@dataclass(frozen=True)
class ActionModel:
    operation: str
    precondition_name: str
    expected_status_kind: str
    position_delta: int | None
    model_digest: str

    @classmethod
    def create(
        cls,
        operation: str,
        precondition_name: str,
        expected_status_kind: str,
        position_delta: int | None,
    ) -> "ActionModel":
        body = {
            "schema": "pixel011.action-model.v1",
            "operation": operation,
            "precondition_name": precondition_name,
            "expected_status_kind": expected_status_kind,
            "position_delta": position_delta,
        }
        return cls(
            operation=operation,
            precondition_name=precondition_name,
            expected_status_kind=expected_status_kind,
            position_delta=position_delta,
            model_digest=digest(body),
        )


@dataclass(frozen=True)
class CandidateDecision:
    admitted: bool
    status: str
    reason: str
    candidate_id: str
    model_digest: str | None


@dataclass(frozen=True)
class ActionPrediction:
    operation: str
    expected_revision: int
    marker_visible: bool
    marker_column: int | None
    status_text: str
    model_digest: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "operation": self.operation,
            "expected_revision": self.expected_revision,
            "marker_visible": self.marker_visible,
            "marker_column": self.marker_column,
            "status_text": self.status_text,
            "model_digest": self.model_digest,
        }


ACTION_MODELS = {
    "reveal": ActionModel.create(
        "reveal", "target_not_visibly_present", "target_revealed", None
    ),
    "step": ActionModel.create(
        "step", "target_visibly_present", "target_at_predicted_column", 1
    ),
}


def make_intention() -> IntentionSpec:
    return IntentionSpec(
        intention_id=INTENTION_ID,
        revision=1,
        ground_version=GROUND_VERSION,
        required_predicates=("interface.marker_visible", "interface.marker_position"),
        critical_predicates=("interface.marker_position",),
        min_independent_witnesses=1,
        min_confidence_ppm=700_000,
        detail_threshold=0.9,
        max_latency_ns=10_000_000,
    )


def _relative_relations(
    current_id: str,
    current: Mapping[str, float],
    others: Sequence[tuple[str, Mapping[str, float]]],
) -> tuple[str, ...]:
    x, y, width, height = (
        current["x"], current["y"], current["width"], current["height"]
    )
    cx, cy = x + width / 2, y + height / 2
    result = []
    for other_id, other in others:
        if other_id == current_id:
            continue
        ox, oy, ow, oh = other["x"], other["y"], other["width"], other["height"]
        ocx, ocy = ox + ow / 2, oy + oh / 2
        if abs(cy - ocy) <= 4:
            result.append("same_row:" + other_id)
            if x + width <= ox + 1:
                result.append("left_of:" + other_id)
            elif ox + ow <= x + 1:
                result.append("right_of:" + other_id)
        if abs(cx - ocx) <= 4:
            result.append("same_column:" + other_id)
            if y + height <= oy + 1:
                result.append("above:" + other_id)
            elif oy + oh <= y + 1:
                result.append("below:" + other_id)
        if max(x, ox) < min(x + width, ox + ow) and max(y, oy) < min(y + height, oy + oh):
            result.append("overlaps:" + other_id)
    return tuple(sorted(result))


def _sample_marker_column(board_png: bytes) -> int | None:
    """Find the marker from board screenshot pixels, not DOM attributes or JS state."""
    image = Image.open(BytesIO(board_png)).convert("RGB")
    if image.width < 270 or image.height < 30:
        raise ValueError("board raster dimensions do not match the declared fixture")
    found = []
    y = CELL_PADDING + 1 + CELL_WIDTH // 2
    for column in range(GRID_WIDTH):
        x = CELL_PADDING + 1 + column * CELL_PITCH + CELL_WIDTH // 2
        red, green, blue = image.getpixel((x, y))
        if red >= MARKER_RGB_THRESHOLD[0] and green <= MARKER_RGB_THRESHOLD[1] and blue <= MARKER_RGB_THRESHOLD[2]:
            found.append(column)
    if len(found) > 1:
        raise ValueError("board raster contains more than one target marker")
    return found[0] if found else None


def _spatial_affordances(page: Any, candidates: Sequence[ActionCandidate]) -> tuple[SpatialAffordance, ...]:
    raw: list[tuple[ActionCandidate, dict[str, float]]] = []
    for candidate in candidates:
        box = page.locator("#" + candidate.control_id).bounding_box()
        if box is None:
            continue
        bounds = {
            "x": round(float(box["x"]), 3),
            "y": round(float(box["y"]), 3),
            "width": round(float(box["width"]), 3),
            "height": round(float(box["height"]), 3),
        }
        raw.append((candidate, bounds))
    relation_inputs = [
        (candidate.control_id, bounds) for candidate, bounds in raw
    ]
    result = []
    for candidate, bounds in raw:
        relations = _relative_relations(candidate.control_id, bounds, relation_inputs)
        spatial_digest = digest({
            "schema": "pixel011.spatial-affordance.v1",
            "candidate_id": candidate.candidate_id,
            "bounds": bounds,
            "relations": list(relations),
            "frame_digest": candidate.stamp.frame_digest,
        })
        result.append(SpatialAffordance(candidate, bounds, relations, spatial_digest))
    return tuple(result)


def observe_interface(page: Any) -> InterfaceObservation:
    """Join PIX-004's PNG/DOM/accessibility capture with a raster-only board read."""
    revision = page.evaluate("() => window.fixtureRevision()")
    ground = capture_affordances(
        page,
        source_id=SOURCE_ID,
        ground_version=GROUND_VERSION,
        source_revision=revision,
        intention_id=INTENTION_ID,
        intention_revision=1,
    )
    board_png = page.locator("#board").screenshot(animations="disabled")
    status_text = page.locator("#status").inner_text().strip()
    return InterfaceObservation(
        stamp=ground.stamp,
        png_digest=sha256(ground.png).hexdigest(),
        dom_digest=sha256(ground.dom.encode("utf-8")).hexdigest(),
        accessibility_digest=sha256(ground.accessibility.encode("utf-8")).hexdigest(),
        board_png=board_png,
        board_digest=sha256(board_png).hexdigest(),
        marker_column=_sample_marker_column(board_png),
        status_text=status_text,
        affordances=_spatial_affordances(page, ground.candidates),
    )


def assess_candidate(
    affordance: SpatialAffordance,
    current: InterfaceObservation,
) -> CandidateDecision:
    candidate = affordance.candidate
    admission: ActionAdmission = admit_action(candidate, current.stamp)
    if not admission.admitted:
        return CandidateDecision(
            False, admission.status, admission.reason, candidate.candidate_id, None
        )
    model = ACTION_MODELS.get(candidate.operation)
    if model is None:
        return CandidateDecision(
            False, "unsupported_operation",
            "operation has no locally admitted action model",
            candidate.candidate_id, None,
        )
    if candidate.enabled is not True:
        return CandidateDecision(
            False, "unknown_precondition",
            "control enabledness is not explicitly true",
            candidate.candidate_id, model.model_digest,
        )
    if affordance.spatial_evidence_digest == "":
        return CandidateDecision(
            False, "missing_spatial_evidence",
            "candidate has no spatial evidence receipt",
            candidate.candidate_id, model.model_digest,
        )
    if model.operation == "reveal":
        satisfied = (
            not current.marker_visible
            and current.status_text == "Target occluded"
        )
    elif model.operation == "step":
        satisfied = (
            current.marker_visible
            and (
                current.status_text == "Target revealed"
                or current.status_text.startswith("Target at column ")
            )
        )
    else:  # pragma: no cover - guarded by the allow-list
        satisfied = False
    if not satisfied:
        return CandidateDecision(
            False, "precondition_not_met",
            "observed interface does not satisfy the action model precondition",
            candidate.candidate_id, model.model_digest,
        )
    return CandidateDecision(
        True, "ready", "source, frame, enabledness, spatial evidence and model preconditions match",
        candidate.candidate_id, model.model_digest,
    )


def predict_successor(
    affordance: SpatialAffordance,
    current: InterfaceObservation,
) -> ActionPrediction:
    decision = assess_candidate(affordance, current)
    if not decision.admitted:
        raise ValueError("cannot predict an unadmitted action: " + decision.status)
    model = ACTION_MODELS[affordance.candidate.operation]
    if model.operation == "reveal":
        return ActionPrediction(
            operation="reveal",
            expected_revision=current.stamp.source_revision + 1,
            marker_visible=True,
            marker_column=None,  # position is deliberately unknown until revealed
            status_text="Target revealed",
            model_digest=model.model_digest,
        )
    expected_column = (current.marker_column + int(model.position_delta)) % GRID_WIDTH
    return ActionPrediction(
        operation="step",
        expected_revision=current.stamp.source_revision + 1,
        marker_visible=True,
        marker_column=expected_column,
        status_text=f"Target at column {expected_column}",
        model_digest=model.model_digest,
    )


def compare_successor(
    prediction: ActionPrediction,
    observed: InterfaceObservation,
) -> dict[str, Any]:
    mismatches = []
    if observed.stamp.source_revision != prediction.expected_revision:
        mismatches.append("source_revision")
    if observed.marker_visible != prediction.marker_visible:
        mismatches.append("marker_visibility")
    if prediction.marker_column is not None and observed.marker_column != prediction.marker_column:
        mismatches.append("marker_position")
    if observed.status_text != prediction.status_text:
        mismatches.append("status_text")
    return {
        "matches": not mismatches,
        "mismatches": mismatches,
        "predicted": prediction.to_dict(),
        "observed": observed.summary(),
    }


def _filevisor_runtime(root: Path):
    from filevisor import ArtifactStore, JournalWriter, OperationLedger

    journal = root / "events.fvjr"
    index = root / "events.fvji"
    writer = JournalWriter(journal, index, stride=1)
    artifacts = ArtifactStore(root / "artifacts")
    ledger = OperationLedger(writer, artifacts)
    return writer, ledger


def _perform_action(
    page: Any,
    affordance: SpatialAffordance,
    current: InterfaceObservation,
    *,
    writer: Any,
    ledger: Any,
    logical_time: int,
) -> tuple[InterfaceObservation, dict[str, Any]]:
    decision = assess_candidate(affordance, current)
    if not decision.admitted:
        raise ValueError("action refused before dispatch: " + decision.status)
    prediction = predict_successor(affordance, current)
    candidate = affordance.candidate
    lifecycle = ActionLifecycle(writer, ledger, candidate)
    lifecycle.admit(current.stamp, logical_time=logical_time)
    dispatch_id = "pix011-dispatch-" + candidate.candidate_id[:16]
    lifecycle.request_dispatch(dispatch_id, logical_time=logical_time + 1)
    lifecycle.accept_dispatch(
        dispatch_id,
        {
            "receiver": "offline-playwright-fixture",
            "candidate_id": candidate.candidate_id,
            "spatial_evidence_digest": affordance.spatial_evidence_digest,
            "action_model_digest": prediction.model_digest,
        },
        logical_time=logical_time + 2,
    )

    # The only dispatch path is a local, offline fixture control.
    page.locator("#" + candidate.control_id).click()
    successor = observe_interface(page)
    if successor.stamp.source_revision != current.stamp.source_revision + 1:
        raise AssertionError("fixture action did not advance the source revision exactly once")

    effect = EffectReceipt.create(
        operation_id=lifecycle.trace.operation_id,
        owner_id="pix011-offline-playwright-fixture",
        source_id=candidate.stamp.source_id,
        ground_version=candidate.stamp.ground_version,
        before_revision=candidate.stamp.source_revision,
        after_revision=successor.stamp.source_revision,
        outcome="committed",
        result_digest=digest({
            "candidate_id": candidate.candidate_id,
            "successor_frame_digest": successor.stamp.frame_digest,
            "successor_board_digest": successor.board_digest,
        }),
    )
    lifecycle.record_effect(effect, logical_time=logical_time + 3)
    lifecycle.observe_successor(successor.stamp, logical_time=logical_time + 4)
    lifecycle.commit_result(logical_time=logical_time + 5)
    lifecycle.publish(logical_time=logical_time + 8)

    comparison = compare_successor(prediction, successor)
    return successor, {
        "candidate_id": candidate.candidate_id,
        "operation": candidate.operation,
        "accessible_name": candidate.accessible_name,
        "spatial_evidence_digest": affordance.spatial_evidence_digest,
        "spatial_bounds": dict(affordance.bounds),
        "spatial_relations": list(affordance.relations),
        "model_digest": prediction.model_digest,
        "admission": {
            "status": decision.status,
            "reason": decision.reason,
        },
        "prediction": prediction.to_dict(),
        "successor": successor.summary(),
        "comparison": comparison,
        "effect_receipt": effect.to_dict(),
        "lifecycle_status": lifecycle.trace.status,
        "operation_id": lifecycle.trace.operation_id,
        "result_digest": lifecycle.trace.result_digest,
    }


def _board_units(observation: InterfaceObservation, scenario: str) -> tuple[ObservationUnit, ...]:
    intention = make_intention()
    revision_id = digest({
        "schema": "pixel011.source-revision.v1",
        "source_id": SOURCE_ID,
        "source_revision": observation.stamp.source_revision,
        "frame_digest": observation.board_digest,
    })
    units = []
    image = Image.open(BytesIO(observation.board_png)).convert("RGB")
    y = CELL_PADDING + 1 + CELL_WIDTH // 2
    for column in range(GRID_WIDTH):
        x = CELL_PADDING + 1 + column * CELL_PITCH + CELL_WIDTH // 2
        red, green, blue = image.getpixel((x, y))
        marker_strength = (
            0.8
            if red >= MARKER_RGB_THRESHOLD[0]
            and green <= MARKER_RGB_THRESHOLD[1]
            and blue <= MARKER_RGB_THRESHOLD[2]
            else 0.0
        )
        features = {"marker_strength": marker_strength}
        unit_id = digest({
            "schema": "pixel011.rgb-cell-unit.v1",
            "source_revision_id": revision_id,
            "board_digest": observation.board_digest,
            "cell": column,
            "extractor": "pix011.marker-sample.v1",
            "features": features,
        })
        units.append(ObservationUnit(
            unit_id=unit_id,
            source_id=SOURCE_ID,
            source_revision=observation.stamp.source_revision,
            source_revision_id=revision_id,
            ground_version=GROUND_VERSION,
            intention_id=intention.intention_id,
            intention_revision=intention.revision,
            sequence=column,
            frame_index=observation.stamp.source_revision,
            modality="image",
            kind="board-cell",
            evidence_ref=(
                "browser://" + SOURCE_ID + "/revision/" + str(observation.stamp.source_revision)
                + "/board/" + observation.board_digest + "/cell/" + str(column)
            ),
            frame_digest=observation.board_digest,
            features=features,
            position={"grid_x": float(column), "grid_y": 0.0},
            event_flags=(),
            estimated_payload_bytes=3,
        ))
    return tuple(units)


def refine_prediction_residual(
    observation: InterfaceObservation,
    *,
    predicted_column: int,
    observed_column: int,
    scenario: str,
) -> dict[str, Any]:
    """Refine only the coarse token containing the predicted and actual cells."""
    if predicted_column == observed_column:
        raise ValueError("residual refinement requires a localized mismatch")
    units = _board_units(observation, scenario)
    tokenizer = AdaptiveTokenizer(TokenizerConfig(
        max_units_per_token=4,
        split_complexity_threshold=1.0,
        feature_change_threshold=1.0,
        event_singletons=True,
        require_contiguous_sequences=True,
    ))
    tokens = list(tokenizer.push_many(units))
    tokens.extend(tokenizer.flush())
    unit_by_id = {unit.unit_id: unit for unit in units}
    target_cells = {predicted_column, observed_column}
    parent = next(
        token for token in tokens
        if target_cells.issubset({
            int(unit_by_id[unit_id].position["grid_x"])
            for unit_id in token.unit_ids
        })
    )
    members = tuple(unit_by_id[unit_id] for unit_id in parent.unit_ids)
    children = tokenizer.refine(parent, members, max_units_per_child=1)
    return {
        "requested": True,
        "reason": "predicted and observed marker locations differ",
        "predicted_cell": predicted_column,
        "observed_cell": observed_column,
        "parent_token": {
            "token_id": parent.token_id,
            "resolution_units": parent.resolution_units,
            "member_cells": [
                int(unit_by_id[item].position["grid_x"]) for item in parent.unit_ids
            ],
            "token_digest": parent.token_digest,
        },
        "refined_children": [
            {
                "token_id": child.token_id,
                "parent_token_id": child.parent_token_id,
                "cell": int(child.position["grid_x"]),
                "marker_strength": child.features["marker_strength"],
                "token_digest": child.token_digest,
                "verified": child.verify(),
            }
            for child in children
        ],
        "exact_member_coverage": (
            tuple(unit_id for child in children for unit_id in child.unit_ids)
            == parent.unit_ids
        ),
        "unrefined_parent_token_count": len(tokens) - 1,
    }


def _candidate_discovery_summary(observation: InterfaceObservation) -> dict[str, Any]:
    assessments = []
    for affordance in observation.affordances:
        decision = assess_candidate(affordance, observation)
        assessments.append({
            "control_id": affordance.candidate.control_id,
            "operation": affordance.candidate.operation,
            "accessible_name": affordance.candidate.accessible_name,
            "enabled": affordance.candidate.enabled,
            "decision": decision.status,
            "dispatchable": decision.admitted,
            "relations": list(affordance.relations),
            "bounds": dict(affordance.bounds),
        })
    return {
        "candidate_count": len(observation.affordances),
        "controls": assessments,
        "hidden_decoy_excluded": all(
            item.candidate.control_id != "hidden-decoy"
            for item in observation.affordances
        ),
    }


def stale_candidate_experiment(page: Any) -> dict[str, Any]:
    """Advance source identity without visual mutation and refuse the old candidate."""
    before = observe_interface(page)
    old = before.candidate("reveal").candidate
    page.evaluate("() => window.bumpRevisionWithoutVisualChange()")
    after = observe_interface(page)
    admission = admit_action(old, after.stamp)
    return {
        "visual_frame_unchanged": before.stamp.frame_digest == after.stamp.frame_digest,
        "png_unchanged": before.png_digest == after.png_digest,
        "dom_unchanged": before.dom_digest == after.dom_digest,
        "accessibility_unchanged": (
            before.accessibility_digest == after.accessibility_digest
        ),
        "source_revision_before": before.stamp.source_revision,
        "source_revision_after": after.stamp.source_revision,
        "old_candidate_admission": admission.status,
        "old_candidate_dispatched": False,
    }


def run_trial(*, drift: bool) -> dict[str, Any]:
    if sync_playwright is None:
        raise RuntimeError("PIX-011 requires Playwright; install the PIX multifield workflow dependencies")
    from filevisor import JournalWriter  # noqa: F401 - availability is checked with the lifecycle runtime

    with tempfile.TemporaryDirectory(prefix="pixel011-") as temporary:
        root = Path(temporary)
        writer, ledger = _filevisor_runtime(root)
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

                        initial = observe_interface(page)
                        discovery = _candidate_discovery_summary(initial)
                        unknown_operation = next(
                            item for item in initial.affordances
                            if item.candidate.operation == "external_navigation"
                        )
                        unknown_decision = assess_candidate(unknown_operation, initial)

                        reveal = initial.candidate("reveal")
                        after_reveal, reveal_record = _perform_action(
                            page, reveal, initial,
                            writer=writer, ledger=ledger, logical_time=1,
                        )
                        step = after_reveal.candidate("step")
                        after_step, step_record = _perform_action(
                            page, step, after_reveal,
                            writer=writer, ledger=ledger, logical_time=11,
                        )

                        residual = None
                        if not step_record["comparison"]["matches"]:
                            if after_step.marker_column is None or step_record["prediction"]["marker_column"] is None:
                                raise AssertionError("PIX-011 residual could not be localized from rendered pixels")
                            residual = refine_prediction_residual(
                                after_step,
                                predicted_column=step_record["prediction"]["marker_column"],
                                observed_column=after_step.marker_column,
                                scenario="drift" if drift else "baseline",
                            )

                        page_result = {
                            "scenario": "drift" if drift else "baseline",
                            "initial_observation": initial.summary(),
                            "candidate_discovery": discovery,
                            "unsupported_candidate": {
                                "operation": unknown_operation.candidate.operation,
                                "decision": unknown_decision.status,
                                "dispatched": False,
                            },
                            "actions": [reveal_record, step_record],
                            "prediction_residual": residual,
                            "final_observation": after_step.summary(),
                        }
                    finally:
                        context.close()
                finally:
                    browser.close()
        finally:
            writer.close()
    return page_result


def run_experiment() -> dict[str, Any]:
    """Execute baseline and fault-injected interactions, then verify the invariants."""
    if sync_playwright is None:
        raise RuntimeError("PIX-011 requires Playwright")
    trials = {
        "baseline": run_trial(drift=False),
        "drift": run_trial(drift=True),
    }

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        context = browser.new_context(
            viewport={"width": 760, "height": 240},
            device_scale_factor=1,
            color_scheme="light",
            locale="en-US",
            timezone_id="UTC",
            reduced_motion="reduce",
        )
        context.set_offline(True)
        page = context.new_page()
        page.set_content(PIX011_HTML, wait_until="domcontentloaded")
        stale = stale_candidate_experiment(page)
        context.close()
        browser.close()

    baseline_matches = all(
        action["comparison"]["matches"]
        for action in trials["baseline"]["actions"]
    )
    drift_step = trials["drift"]["actions"][1]
    drift_detected = (
        not drift_step["comparison"]["matches"]
        and "marker_position" in drift_step["comparison"]["mismatches"]
    )
    refinement = trials["drift"]["prediction_residual"]
    refinement_valid = bool(
        refinement
        and refinement["requested"]
        and refinement["exact_member_coverage"]
        and all(child["verified"] for child in refinement["refined_children"])
        and refinement["parent_token"]["resolution_units"] > 1
    )
    lifecycle_published = all(
        action["lifecycle_status"] == "published"
        for trial in trials.values()
        for action in trial["actions"]
    )
    unsupported_refused = (
        trials["baseline"]["unsupported_candidate"]["decision"] == "unsupported_operation"
        and not trials["baseline"]["unsupported_candidate"]["dispatched"]
    )
    if not all((
        baseline_matches,
        drift_detected,
        refinement_valid,
        lifecycle_published,
        unsupported_refused,
        stale["visual_frame_unchanged"],
        stale["old_candidate_admission"] == "stale_source_revision",
        stale["old_candidate_dispatched"] is False,
    )):
        raise AssertionError("PIX-011 acceptance invariant failed")

    body = {
        "schema": "ifs.pixel-observed-affordance-prediction.v0.1",
        "experiment": "PIX-011 — Observed Affordances and Predictive Interaction",
        "deterministic": True,
        "observation_channels": ["rendered PNG", "DOM", "accessibility", "board raster"],
        "reused_contracts": [
            "PIX-004 ActionCandidate and SnapshotStamp",
            "PIX-004 capture_affordances",
            "PIX-005 ActionLifecycle and EffectReceipt",
            "PIX-009 ObservationUnit and AdaptiveTokenizer",
        ],
        "trials": trials,
        "stale_candidate_experiment": stale,
        "acceptance": {
            "baseline_predictions_match": baseline_matches,
            "injected_successor_drift_detected": drift_detected,
            "localized_refinement_verified": refinement_valid,
            "all_effect_lifecycles_published": lifecycle_published,
            "unsupported_operation_refused": unsupported_refused,
            "stale_candidate_refused_without_visual_change": (
                stale["visual_frame_unchanged"]
                and stale["old_candidate_admission"] == "stale_source_revision"
            ),
        },
        "scope": (
            "Deterministic offline Playwright fixture. The action registry is a "
            "declared local model, not learned semantics. Predictions are checked "
            "against newly captured rendered/DOM/accessibility evidence. FileVisor "
            "lifecycle records a local fixture effect; this is not a remote action "
            "executor, general UI agent, authentication protocol, or natural-image "
            "accuracy claim. Raster refinement measures a single 8-cell board."
        ),
    }
    body["result_digest"] = digest(body)
    return body
