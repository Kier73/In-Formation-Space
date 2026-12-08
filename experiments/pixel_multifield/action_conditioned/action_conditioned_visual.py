"""Action-conditioned visual sufficiency over a finite, headless-browser Ground.

This experiment reuses the repository's transition-congruence refiner. It does
not implement a second quotient algorithm. The browser fixture deliberately
contains hidden route state that is absent from the initial rendered pixels,
DOM, and accessibility tree; a two-action continuation eventually exposes it.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from typing import Any, Mapping
from io import BytesIO

from PIL import Image
from playwright.sync_api import sync_playwright

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
BRIDGE_PATH = REPOSITORY_ROOT / "bridges" / "observation-equivalence"
if str(BRIDGE_PATH) not in sys.path:
    sys.path.insert(0, str(BRIDGE_PATH))

from transition_congruence import (  # noqa: E402
    check_transition_congruence,
    refine_to_transition_congruence,
)
from structural_vision.contracts import (  # noqa: E402
    EpistemicStatus,
    GroundSpec,
    ObserverIntention,
    ObservationReceipt,
    RealizerSpec,
    RepresentationRef,
    ResourceVector,
    SourceRef,
    SourceScope,
)
from filevisor.journal import JournalReader, JournalWriter  # noqa: E402


HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Visual transition fixture</title>
<style>
  html, body { margin: 0; padding: 0; width: 160px; height: 80px; }
  body { box-sizing: border-box; padding: 12px; background: #ffffff;
         color: #111111; font: 14px Arial, sans-serif; }
  button { appearance: none; border: 1px solid #222222; border-radius: 2px;
           padding: 8px 12px; background: #eeeeee; color: #111111;
           font: 14px Arial, sans-serif; outline: none; }
  button:hover, button:active, button:focus {
      background: #eeeeee; color: #111111; outline: none;
  }
  #result { display: block; margin-top: 10px; height: 18px;
            font: bold 14px Arial, sans-serif; }
</style>
</head>
<body>
<button id="stage" type="button">Stage action</button>
<span id="result" aria-live="polite"></span>
<script>
(() => {
  // route, staged, and done live only in this closure. They are not reflected
  // in attributes, text, CSS, DOM structure, or accessibility until completion.
  let route = "red";
  let staged = false;
  let done = false;
  const result = document.getElementById("result");

  window.__configureFixture = (config) => {
    route = config.route;
    staged = Boolean(config.staged);
    done = Boolean(config.done);
    result.textContent = done ? route.toUpperCase() : "";
    document.getElementById("stage").blur();
  };

  document.getElementById("stage").addEventListener("click", (event) => {
    if (!done) staged = true;
    // Normalize the post-click focus state so the action changes only the
    // hidden staged flag, not a presentation/accessibility focus indicator.
    event.currentTarget.blur();
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "ArrowRight" && staged && !done) {
      event.preventDefault();
      done = true;
      result.textContent = route.toUpperCase();
    }
  });
})();
</script>
</body>
</html>
"""

ACTIONS = ("stage_click", "arrow_right")
STATES = (
    "initial-red",
    "initial-blue",
    "staged-red",
    "staged-blue",
    "result-red",
    "result-blue",
)

STATE_CONFIG: dict[str, dict[str, Any]] = {
    "initial-red": {"route": "red", "staged": False, "done": False},
    "initial-blue": {"route": "blue", "staged": False, "done": False},
    "staged-red": {"route": "red", "staged": True, "done": False},
    "staged-blue": {"route": "blue", "staged": True, "done": False},
    "result-red": {"route": "red", "staged": True, "done": True},
    "result-blue": {"route": "blue", "staged": True, "done": True},
}
OBSERVATION_TESTS = ("rgba", "dom", "accessibility")


def canonical_bytes(value: object) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"),
        ensure_ascii=False, allow_nan=False,
    ).encode("utf-8")


def digest(value: object) -> str:
    return sha256(canonical_bytes(value)).hexdigest()


@dataclass(frozen=True)
class VisualCapture:
    state_id: str
    png: bytes
    png_sha256: str
    rgba_sha256: str
    dom_sha256: str
    accessibility_sha256: str
    width: int
    height: int

    def observation(self, test: str) -> str:
        if test == "rgba":
            return self.rgba_sha256
        if test == "dom":
            return self.dom_sha256
        if test == "accessibility":
            return self.accessibility_sha256
        raise ValueError(f"unknown observation test: {test}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "state_id": self.state_id,
            "png_sha256": self.png_sha256,
            "rgba_sha256": self.rgba_sha256,
            "dom_sha256": self.dom_sha256,
            "accessibility_sha256": self.accessibility_sha256,
            "width": self.width,
            "height": self.height,
        }


def state_after_action(state_id: str, action: str) -> str:
    if state_id not in STATE_CONFIG:
        raise ValueError(f"unknown fixture state: {state_id}")
    if action not in ACTIONS:
        raise ValueError(f"unknown fixture action: {action}")
    config = dict(STATE_CONFIG[state_id])
    if action == "stage_click":
        if not config["done"]:
            config["staged"] = True
    elif action == "arrow_right":
        if config["staged"] and not config["done"]:
            config["done"] = True
    for candidate, candidate_config in STATE_CONFIG.items():
        if candidate_config == config:
            return candidate
    raise AssertionError(f"transition escaped finite state universe: {config!r}")


def _configure(page, state_id: str) -> None:
    page.set_content(HTML, wait_until="domcontentloaded")
    page.evaluate(
        "(config) => window.__configureFixture(config)",
        STATE_CONFIG[state_id],
    )


def _capture(page, state_id: str) -> VisualCapture:
    png = page.screenshot(full_page=False, animations="disabled")
    with Image.open(BytesIO(png)) as image:
        rgba_image = image.convert("RGBA")
        width, height = rgba_image.size
        rgba = rgba_image.tobytes()
    dom = page.locator("body").evaluate("(element) => element.outerHTML")
    accessibility = page.locator("body").aria_snapshot()
    return VisualCapture(
        state_id=state_id,
        png=png,
        png_sha256=sha256(png).hexdigest(),
        rgba_sha256=sha256(rgba).hexdigest(),
        dom_sha256=sha256(dom.encode("utf-8")).hexdigest(),
        accessibility_sha256=sha256(accessibility.encode("utf-8")).hexdigest(),
        width=width,
        height=height,
    )


def _perform_action(page, action: str) -> None:
    if action == "stage_click":
        page.locator("#stage").click()
    elif action == "arrow_right":
        page.keyboard.press("ArrowRight")
    else:
        raise ValueError(f"unknown action: {action}")


def capture_browser_ground(capture_dir: Path) -> tuple[dict[str, VisualCapture], list[dict[str, Any]], dict[str, Any]]:
    """Capture all six states and every state/action pair in one pinned context."""
    capture_dir.mkdir(parents=True, exist_ok=True)
    executable = os.environ.get("PIXEL_CHROMIUM_EXECUTABLE", "bundled")
    launch_args: dict[str, Any] = {"headless": True}
    if executable and executable != "bundled":
        launch_args["executable_path"] = executable

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(**launch_args)
        context = browser.new_context(
            viewport={"width": 160, "height": 80},
            device_scale_factor=1,
            color_scheme="light",
            locale="en-US",
            timezone_id="UTC",
            reduced_motion="reduce",
        )
        context.set_offline(True)
        page = context.new_page()

        canonical: dict[str, VisualCapture] = {}
        for state_id in STATES:
            _configure(page, state_id)
            captured = _capture(page, state_id)
            canonical[state_id] = captured
            (capture_dir / f"state-{state_id}.png").write_bytes(captured.png)

        action_records: list[dict[str, Any]] = []
        for state_id in STATES:
            for action in ACTIONS:
                _configure(page, state_id)
                before = _capture(page, state_id)
                expected_next = state_after_action(state_id, action)
                _perform_action(page, action)
                after = _capture(page, expected_next)

                if before.observation("rgba") != canonical[state_id].observation("rgba"):
                    raise AssertionError(f"before-frame mismatch for {state_id}/{action}")
                expected = canonical[expected_next]
                if (
                    after.observation("rgba") != expected.observation("rgba")
                    or after.observation("dom") != expected.observation("dom")
                    or after.observation("accessibility") != expected.observation("accessibility")
                ):
                    raise AssertionError(
                        f"Chromium action did not produce modeled successor: {state_id}/{action}"
                    )

                action_records.append({
                    "source_state": state_id,
                    "action": action,
                    "successor_state": expected_next,
                    "before": before.to_dict(),
                    "after": after.to_dict(),
                    "browser_observed_successor_matches_model": True,
                })
                (capture_dir / f"transition-{state_id}-{action}-after.png").write_bytes(after.png)

        profile = {
            "browser": "Chromium",
            "browser_version": browser.version,
            "viewport_css": [160, 80],
            "device_pixel_ratio": 1,
            "color_space": "sRGB",
            "color_scheme": "light",
            "locale": "en-US",
            "timezone": "UTC",
            "reduced_motion": True,
            "network": "offline; no external resources",
            "html_sha256": sha256(HTML.encode("utf-8")).hexdigest(),
            "capture_count": len(canonical) + len(action_records) * 2,
        }
        context.close()
        browser.close()
    return canonical, action_records, profile


def _partition_count(partition: tuple[tuple[str, ...], ...]) -> int:
    return len(partition)


def _stable_trace_signature(
    state: str,
    horizon: int,
    captures: Mapping[str, VisualCapture],
    transition_table: Mapping[tuple[str, str], str],
) -> str:
    """Finite-horizon action/observation signature for a single starting state."""
    observation = tuple(captures[state].observation(test) for test in OBSERVATION_TESTS)
    if horizon == 0:
        return digest({"observation": observation})
    continuation = [
        (
            action,
            _stable_trace_signature(
                transition_table[(state, action)],
                horizon - 1,
                captures,
                transition_table,
            ),
        )
        for action in ACTIONS
    ]
    return digest({"observation": observation, "continuation": continuation})


def _make_structural_receipts(
    captures: Mapping[str, VisualCapture],
    profile: Mapping[str, Any],
    *,
    html_sha256: str,
    current_partition_count: int,
    stable_partition_count: int,
) -> dict[str, Any]:
    ground = GroundSpec(
        ground_id="pixel-action-conditioned-visual-lts",
        revision="0.1.0",
        language="local-html-css-javascript-finite-transition-system",
        state_space={
            "states": list(STATES),
            "closed": True,
            "state_cardinality": len(STATES),
            "hidden_state_is_not_in_current_dom": True,
        },
        transitions=ACTIONS,
        invariants=(
            "initial red and blue route renderings are identical",
            "staged red and blue route renderings are identical",
            "the same action sequence is applied to both route states",
            "ArrowRight after staging reveals the hidden route",
            "all actions remain inside the supplied finite state universe",
        ),
        observers=("viewport-rgba", "dom-outer-html", "accessibility-snapshot"),
        cost_model={"action_cost": {"stage_click": 1, "arrow_right": 1}},
        evidence={
            "html_sha256": html_sha256,
            "browser_profile": dict(profile),
            "finite_fixture_only": True,
        },
    )
    realizer = RealizerSpec(
        realizer_id="playwright.chromium.viewport",
        revision=str(profile["browser_version"]),
        capabilities=(
            "exact-viewport-png-capture",
            "rgba-decode",
            "dom-outer-html-snapshot",
            "accessibility-snapshot",
            "local-action-replay",
        ),
        numerical_semantics="exact-captured-bytes-and-decoded-rgba",
        evidence_tier="local-headless-browser",
    )
    current_receipts: dict[str, Any] = {}
    navigation_receipts: dict[str, Any] = {}
    for state_id, captured in captures.items():
        source = SourceRef.from_bytes(
            captured.png,
            source_id="local-headless-visual-fixture",
            revision=html_sha256,
            scope=SourceScope.PARTIAL_CAPTURE,
            locator={"fixture_state": state_id, "capture_kind": "viewport-png"},
            provenance=dict(profile),
        )
        observation = {
            "png_sha256": captured.png_sha256,
            "rgba_sha256": captured.rgba_sha256,
            "dom_sha256": captured.dom_sha256,
            "accessibility_sha256": captured.accessibility_sha256,
            "viewport_css": [captured.width, captured.height],
        }
        representation = RepresentationRef.from_payload(
            "pixel-action-visual-observation",
            "1",
            observation,
        )
        output_digest = digest(observation)
        resources = ResourceVector(
            memory_bytes=captured.width * captured.height * 4,
            bytes_read=len(captured.png),
            verification_ops=1,
        )

        current_intention = ObserverIntention(
            ground=ground.ref,
            subject=source,
            task="current-visible-frame-equivalence",
            observation={"required_fields": list(OBSERVATION_TESTS)},
            coordinate_domain="browser-css-viewport-pixels",
            projection=OBSERVATION_TESTS,
            action_alphabet=(),
            horizon=0,
            budget=resources,
        )
        current_receipt = ObservationReceipt(
            source=source,
            representation=representation,
            ground=ground.ref,
            intention=current_intention,
            realizer=realizer,
            status=EpistemicStatus.BOUNDED,
            output_digest=output_digest,
            evidence_scope="exact-viewport-capture; not-complete-application-state",
            resources=resources,
            metadata={
                "fixture_state": state_id,
                "quotient_class_count": current_partition_count,
            },
        )
        if not current_receipt.verify():
            raise AssertionError("Structural-Vision current-view receipt failed verification")
        current_receipts[state_id] = current_receipt.to_dict()

        navigation_intention = ObserverIntention(
            ground=ground.ref,
            subject=source,
            task="action-conditioned-transition-sufficiency",
            observation={
                "required_fields": list(OBSERVATION_TESTS),
                "transition_congruence": True,
                "finite_action_horizon": 2,
            },
            coordinate_domain="browser-css-viewport-pixels-and-action-sequences",
            projection=OBSERVATION_TESTS,
            action_alphabet=ACTIONS,
            horizon=2,
            budget=ResourceVector(
                latency_ns=0,
                compute_ops=2,
                memory_bytes=resources.memory_bytes,
                bytes_read=resources.bytes_read,
                verification_ops=2,
            ),
        )
        navigation_receipt = ObservationReceipt(
            source=source,
            representation=representation,
            ground=ground.ref,
            intention=navigation_intention,
            realizer=realizer,
            status=EpistemicStatus.BOUNDED,
            output_digest=output_digest,
            evidence_scope="exact-current-viewport-plus-finite-action-contract",
            resources=ResourceVector(
                latency_ns=0,
                compute_ops=2,
                memory_bytes=resources.memory_bytes,
                bytes_read=resources.bytes_read,
                verification_ops=2,
            ),
            metadata={
                "fixture_state": state_id,
                "stable_quotient_class_count": stable_partition_count,
                "action_horizon": 2,
            },
        )
        if not navigation_receipt.verify():
            raise AssertionError("Structural-Vision navigation receipt failed verification")
        navigation_receipts[state_id] = navigation_receipt.to_dict()

    return {
        "ground": ground.to_dict(),
        "ground_digest": ground.digest,
        "current_view_receipts": current_receipts,
        "navigation_receipts": navigation_receipts,
    }


def _write_filevisor_journal(
    journal_dir: Path,
    action_records: list[dict[str, Any]],
    receipts: Mapping[str, Any],
) -> dict[str, Any]:
    journal_dir.mkdir(parents=True, exist_ok=True)
    data_path = journal_dir / "visual-actions.fvjr"
    index_path = journal_dir / "visual-actions.fvix"
    payloads = []
    for record in action_records:
        source = record["source_state"]
        target = record["successor_state"]
        payloads.append({
            "event_type": "visual.action.transition",
            "source_state": source,
            "action": record["action"],
            "successor_state": target,
            "before_raster_digest": record["before"]["rgba_sha256"],
            "after_raster_digest": record["after"]["rgba_sha256"],
            "before_observation_receipt": receipts["current_view_receipts"][source]["receipt_digest"],
            "after_observation_receipt": receipts["current_view_receipts"][target]["receipt_digest"],
            "successor_verified_by_browser": record["browser_observed_successor_matches_model"],
        })

    with JournalWriter(data_path, index_path, stride=1) as writer:
        frames = [writer.append(index + 1, payload) for index, payload in enumerate(payloads)]
        checkpoint = writer.checkpoint()

    with JournalReader(data_path, index_path) as reader:
        verified_count = reader.verify()
        replayed = []
        replay_count = reader.replay(replayed.append)

    if verified_count != len(payloads) or replay_count != len(payloads):
        raise AssertionError("FileVisor journal did not verify and replay every action event")
    if [frame.payload for frame in replayed] != payloads:
        raise AssertionError("FileVisor replay changed action-transition payloads")
    return {
        "event_count": len(payloads),
        "verified_count": verified_count,
        "replayed_count": replay_count,
        "journal_receipt_head": frames[-1].receipt.hex() if frames else None,
        "checkpoint": checkpoint.to_dict(),
        "data_bytes": data_path.stat().st_size,
        "index_bytes": index_path.stat().st_size,
        "payloads": payloads,
    }


def run_experiment(output_dir: Path) -> dict[str, Any]:
    output_dir = Path(output_dir)
    capture_dir = output_dir / "captures"
    journal_dir = output_dir / "journal"
    output_dir.mkdir(parents=True, exist_ok=True)

    captures, action_records, profile = capture_browser_ground(capture_dir)
    html_sha256 = profile["html_sha256"]
    transition_table = {
        (state, action): state_after_action(state, action)
        for state in STATES
        for action in ACTIONS
    }

    def observe(state: str, test: str) -> str:
        return captures[state].observation(test)

    no_action_quotient = refine_to_transition_congruence(
        states=STATES,
        actions=(),
        tests=OBSERVATION_TESTS,
        observation_fn=observe,
        transition_fn=lambda state, action: transition_table[(state, action)],
    )
    current_congruence_check = check_transition_congruence(
        states=STATES,
        actions=ACTIONS,
        tests=OBSERVATION_TESTS,
        observation_fn=observe,
        transition_fn=lambda state, action: transition_table[(state, action)],
    )
    stable_quotient = refine_to_transition_congruence(
        states=STATES,
        actions=ACTIONS,
        tests=OBSERVATION_TESTS,
        observation_fn=observe,
        transition_fn=lambda state, action: transition_table[(state, action)],
    )

    current_partition_count = _partition_count(no_action_quotient.stable_partition)
    if current_partition_count != 3:
        debug = {
            "observed_class_count": current_partition_count,
            "partition": [list(block) for block in no_action_quotient.stable_partition],
            "observations": {
                state: {
                    test: captures[state].observation(test)
                    for test in OBSERVATION_TESTS
                }
                for state in STATES
            },
        }
        raise AssertionError(
            "expected four current-view classes (initial pair, staged pair, "
            "two visible results): " + json.dumps(debug, sort_keys=True)
        )
    if stable_quotient.initial_block_count != 3:
        raise AssertionError("action refinement must begin from the current-view quotient")
    if stable_quotient.stable_block_count != 6 or stable_quotient.refinement_rounds != 2:
        raise AssertionError("two-step action distinctions did not propagate to a stable six-class quotient")

    same_initial = all(
        captures["initial-red"].observation(test) == captures["initial-blue"].observation(test)
        for test in OBSERVATION_TESTS
    )
    same_after_one = all(
        captures["staged-red"].observation(test) == captures["staged-blue"].observation(test)
        for test in OBSERVATION_TESTS
    )
    different_after_two = any(
        captures["result-red"].observation(test) != captures["result-blue"].observation(test)
        for test in OBSERVATION_TESTS
    )
    depth_one_same = (
        _stable_trace_signature("initial-red", 1, captures, transition_table)
        == _stable_trace_signature("initial-blue", 1, captures, transition_table)
    )
    depth_two_different = (
        _stable_trace_signature("initial-red", 2, captures, transition_table)
        != _stable_trace_signature("initial-blue", 2, captures, transition_table)
    )
    if not (same_initial and same_after_one and different_after_two and depth_one_same and depth_two_different):
        raise AssertionError("the intended two-step observational aliasing witness was not reproduced")

    action_witnesses = [
        {
            "left_state": str(item.left_state),
            "right_state": str(item.right_state),
            "action": str(item.action),
            "left_successor": str(item.left_successor),
            "right_successor": str(item.right_successor),
            "distinguishing_test": str(item.distinguishing_test),
        }
        for item in current_congruence_check.violations
    ]
    if not action_witnesses:
        raise AssertionError("current visual partition unexpectedly passed transition congruence")

    receipts = _make_structural_receipts(
        captures,
        profile,
        html_sha256=html_sha256,
        current_partition_count=no_action_quotient.stable_block_count,
        stable_partition_count=stable_quotient.stable_block_count,
    )
    journal = _write_filevisor_journal(journal_dir, action_records, receipts)

    result = {
        "experiment": "PIX-003",
        "title": "Action-conditioned visual sufficiency and finite transition congruence",
        "version": "0.1.0",
        "scope": "finite-local-synthetic-browser-fixture",
        "browser_profile": profile,
        "ground": {
            "html_sha256": html_sha256,
            "state_ids": list(STATES),
            "actions": list(ACTIONS),
            "state_count": len(STATES),
            "action_transition_count": len(action_records),
            "transition_table": {
                f"{state}|{action}": transition_table[(state, action)]
                for state in STATES for action in ACTIONS
            },
            "captures": {state: capture.to_dict() for state, capture in captures.items()},
        },
        "intention_relative_quotients": {
            "current_view_only": {
                "action_alphabet": [],
                "horizon": 0,
                "class_count": no_action_quotient.stable_block_count,
                "partition": [list(block) for block in no_action_quotient.stable_partition],
            },
            "action_conditioned_navigation": {
                "action_alphabet": list(ACTIONS),
                "horizon": 2,
                "initial_class_count": stable_quotient.initial_block_count,
                "stable_class_count": stable_quotient.stable_block_count,
                "refinement_rounds": stable_quotient.refinement_rounds,
                "partition": [list(block) for block in stable_quotient.stable_partition],
                "checked_transition_evaluations": stable_quotient.checked_transition_evaluations,
            },
        },
        "counterexample": {
            "state_pair": ["initial-red", "initial-blue"],
            "same_current_pixels_dom_accessibility": same_initial,
            "same_after_first_action": same_after_one,
            "different_after_second_action": different_after_two,
            "one_step_trace_signature_equal": depth_one_same,
            "two_step_trace_signature_different": depth_two_different,
            "distinguishing_action_sequence": ["stage_click", "arrow_right"],
            "final_red_rgba_sha256": captures["result-red"].rgba_sha256,
            "final_blue_rgba_sha256": captures["result-blue"].rgba_sha256,
        },
        "current_partition_transition_congruence": {
            "is_congruence": current_congruence_check.is_congruence,
            "checked_state_pairs": current_congruence_check.checked_state_pairs,
            "checked_transitions": current_congruence_check.checked_transitions,
            "violation_count": len(current_congruence_check.violations),
            "witnesses": action_witnesses,
            "scope": current_congruence_check.scope,
        },
        "action_records": action_records,
        "structural_vision": receipts,
        "filevisor_journal": {
            key: value for key, value in journal.items() if key != "payloads"
        },
        "interpretation": {
            "current_view_equivalence_is_task_sufficient_for_current_render": True,
            "current_view_equivalence_is_not_transition_congruent": True,
            "two_step_action_refinement_splits_previously_aliased_states": True,
            "stable_partition_is_exact_only_for_supplied_finite_fixture": True,
            "hidden_route_state_is_not_supplied_to_pixel_dom_or_accessibility_observers": True,
        },
        "limitations": [
            "The state universe contains six declared fixture states and two local actions.",
            "The result is an exact finite fixture witness, not a universal browser-navigation proof.",
            "No external websites, authenticated sessions, remote submissions, or user data are used.",
            "The DOM and accessibility sidecars are separate observers; neither is treated as the authoritative Ground.",
            "The two-step policy is explicitly supplied; no general-purpose action planner is claimed.",
        ],
    }
    output_path = output_dir / "pixel-action-conditioned-sufficiency.json"
    output_path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path("pixel-action-conditioned-run"))
    args = parser.parse_args()
    result = run_experiment(args.output_dir)
    print(json.dumps({
        "experiment": result["experiment"],
        "current_view_class_count": result["intention_relative_quotients"]["current_view_only"]["class_count"],
        "stable_action_class_count": result["intention_relative_quotients"]["action_conditioned_navigation"]["stable_class_count"],
        "refinement_rounds": result["intention_relative_quotients"]["action_conditioned_navigation"]["refinement_rounds"],
        "distinguishing_action_sequence": result["counterexample"]["distinguishing_action_sequence"],
        "journal_verified_events": result["filevisor_journal"]["verified_count"],
        "output": str(args.output_dir / "pixel-action-conditioned-sufficiency.json"),
    }, indent=2))


if __name__ == "__main__":
    main()
