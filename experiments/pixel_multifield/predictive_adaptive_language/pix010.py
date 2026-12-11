"""PIX-010: predictive, Intention-conditioned adaptive visual language.

The finite transition model is an oracle for action semantics only. Every
observation and every pixel token is derived from rendered RGB bytes. Hidden
state is never included in an ObservationUnit or observation signature.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import sys
from typing import Iterable, Sequence

from experiments.pixel_multifield.affordance_replay.contracts import digest
from experiments.pixel_multifield.adaptive_observation.contracts import (
    IntentionSpec,
    ObservationUnit,
)
from experiments.pixel_multifield.adaptive_observation.tokenizer import (
    AdaptiveTokenizer,
    TokenizerConfig,
)

_BRIDGE_PATH = Path(__file__).resolve().parents[3] / "bridges" / "observation-equivalence"
if str(_BRIDGE_PATH) not in sys.path:
    sys.path.insert(0, str(_BRIDGE_PATH))

from transition_congruence import refine_to_transition_congruence  # noqa: E402


GRID = 8
SOURCE_ID = "pix010-hidden-visual-field"
SOURCE_REVISION = 0
GROUND_VERSION = "pix010-rgba-ground-v1"
SOURCE_REVISION_ID = digest({
    "schema": "pix010.source-revision.v1",
    "source_id": SOURCE_ID,
    "revision": SOURCE_REVISION,
    "renderer": "pix010-rgb8-v1",
})


@dataclass(frozen=True, order=True)
class WorldState:
    """Latent controller state; this object is never passed to an observer."""

    direction: int
    present: bool
    x: int
    occluded: bool


@dataclass(frozen=True)
class IntentionProfile:
    name: str
    action_alphabet: tuple[str, ...]
    required_predicates: tuple[str, ...]
    interest_region: str
    split_threshold: float
    max_units_per_token: int


PROFILES = (
    IntentionProfile(
        name="current_view",
        action_alphabet=(),
        required_predicates=("appearance.visible",),
        interest_region="uniform",
        split_threshold=0.78,
        max_units_per_token=8,
    ),
    IntentionProfile(
        name="presence_inspection",
        action_alphabet=("reveal",),
        required_predicates=("target.presence",),
        interest_region="occlusion_window",
        split_threshold=0.70,
        max_units_per_token=8,
    ),
    IntentionProfile(
        name="trajectory_tracking",
        action_alphabet=("tick", "reveal"),
        required_predicates=("target.presence", "target.motion"),
        interest_region="motion_corridor",
        split_threshold=0.70,
        max_units_per_token=8,
    ),
)


def make_intention(profile: IntentionProfile) -> IntentionSpec:
    """Bind each token view to the declared task, without changing its source."""
    critical = (
        ("target.presence",)
        if profile.name == "presence_inspection"
        else ("target.presence", "target.motion")
        if profile.name == "trajectory_tracking"
        else ()
    )
    return IntentionSpec(
        intention_id="pix010-" + profile.name,
        revision=1,
        ground_version=GROUND_VERSION,
        required_predicates=profile.required_predicates,
        critical_predicates=critical,
        min_independent_witnesses=1,
        min_confidence_ppm=700_000,
        detail_threshold=profile.split_threshold,
        max_latency_ns=10_000_000,
    )


def make_state_universe() -> tuple[WorldState, ...]:
    return tuple(
        WorldState(direction, present, x, occluded)
        for direction in (-1, 1)
        for present in (False, True)
        for x in range(GRID)
        for occluded in (False, True)
    )


def initial_candidates() -> dict[str, WorldState]:
    """Four hidden alternatives with byte-identical initial visual fields."""
    return {
        "left_present": WorldState(-1, True, 4, True),
        "right_present": WorldState(1, True, 4, True),
        "absent_left": WorldState(-1, False, 4, True),
        "absent_right": WorldState(1, False, 4, True),
    }


def transition(state: WorldState, action: str) -> WorldState:
    if action == "tick":
        return WorldState(
            state.direction, state.present, (state.x + state.direction) % GRID,
            state.occluded,
        )
    if action == "reveal":
        return WorldState(state.direction, state.present, state.x, False)
    raise ValueError("unknown action: " + str(action))


def render_rgb(state: WorldState) -> bytes:
    """Render an 8x8 RGB field; only visible consequences enter the byte string."""
    pixels = bytearray()
    background = (18, 22, 28)
    occluder = (55, 65, 75)
    target = (245, 70, 50)
    for y in range(GRID):
        for x in range(GRID):
            if state.occluded and 1 <= x <= 6 and 2 <= y <= 5:
                rgb = occluder
            elif not state.occluded and state.present and x == state.x and y == 3:
                rgb = target
            else:
                rgb = background
            pixels.extend(rgb)
    return bytes(pixels)


def observation_signature(state: WorldState, test: str = "rgba") -> str:
    """Observe rendered bytes only; the test name cannot request hidden fields."""
    if test != "rgba":
        raise ValueError("PIX-010 exposes only the rendered RGBA/RGB byte observation")
    return sha256(render_rgb(state)).hexdigest()


def _apply_word(state: WorldState, word: Sequence[str]) -> WorldState:
    current = state
    for action in word:
        current = transition(current, action)
    return current


def shortest_distinguishing_word(
    left: WorldState,
    right: WorldState,
    actions: Sequence[str],
    *,
    max_depth: int = 6,
) -> tuple[str, ...] | None:
    """Breadth-first search for the shortest action word separating two states."""
    if observation_signature(left) != observation_signature(right):
        return ()
    queue = deque([(left, right, ())])
    seen = {(left, right)}
    while queue:
        left_state, right_state, word = queue.popleft()
        if len(word) >= max_depth:
            continue
        for action in actions:
            next_left = transition(left_state, action)
            next_right = transition(right_state, action)
            next_word = word + (action,)
            if observation_signature(next_left) != observation_signature(next_right):
                return next_word
            pair = (next_left, next_right)
            if pair not in seen:
                seen.add(pair)
                queue.append((next_left, next_right, next_word))
    return None


def quotient_summary(profile: IntentionProfile) -> dict:
    """Refine current visual equivalence until it is stable under this Intention."""
    states = make_state_universe()
    candidates = initial_candidates()
    actions = profile.action_alphabet
    refined = refine_to_transition_congruence(
        states=states,
        actions=actions,
        tests=("rgba",),
        observation_fn=observation_signature,
        transition_fn=transition,
    )
    block_of = {
        state: block_index
        for block_index, block in enumerate(refined.stable_partition)
        for state in block
    }
    initial_blocks = {
        name: block_of[state]
        for name, state in candidates.items()
    }
    current_signatures = {
        observation_signature(state)
        for state in candidates.values()
    }
    stable_initial_classes = len(set(initial_blocks.values()))
    pairs = (
        ("left_present", "right_present"),
        ("left_present", "absent_left"),
        ("absent_left", "absent_right"),
    )
    witnesses = []
    for left_name, right_name in pairs:
        word = shortest_distinguishing_word(
            candidates[left_name], candidates[right_name], actions
        )
        witnesses.append({
            "left": left_name,
            "right": right_name,
            "distinguishing_word": list(word) if word is not None else None,
            "stable_same_class": initial_blocks[left_name] == initial_blocks[right_name],
        })
    return {
        "action_alphabet": list(actions),
        "finite_state_count": len(states),
        "current_candidate_class_count": len(current_signatures),
        "stable_candidate_class_count": stable_initial_classes,
        "stable_full_universe_class_count": refined.stable_block_count,
        "refinement_rounds": refined.refinement_rounds,
        "checked_transition_evaluations": refined.checked_transition_evaluations,
        "initial_candidate_blocks": initial_blocks,
        "pair_witnesses": witnesses,
        "scope": refined.scope,
    }


def _rgb_at(frame: bytes, x: int, y: int) -> tuple[int, int, int]:
    offset = (y * GRID + x) * 3
    return frame[offset], frame[offset + 1], frame[offset + 2]


def _task_relevance(profile: IntentionProfile, x: int, y: int) -> float:
    if profile.interest_region == "uniform":
        return 0.10
    if profile.interest_region == "occlusion_window":
        return 0.88 if 1 <= x <= 6 and 2 <= y <= 5 else 0.12
    if profile.interest_region == "motion_corridor":
        return 0.88 if 1 <= x <= 6 and y == 3 else 0.12
    raise ValueError("unknown Intention interest region")


def observation_units(
    frame: bytes,
    previous_frame: bytes | None,
    profile: IntentionProfile,
    *,
    trace_id: str,
    frame_index: int,
    sequence_start: int,
) -> tuple[ObservationUnit, ...]:
    """Extract source-linked units from RGB bytes, never from WorldState."""
    expected_bytes = GRID * GRID * 3
    if len(frame) != expected_bytes:
        raise ValueError("frame has an unexpected RGB byte length")
    if previous_frame is not None and len(previous_frame) != expected_bytes:
        raise ValueError("previous frame has an unexpected RGB byte length")
    intention = make_intention(profile)
    frame_digest = sha256(frame).hexdigest()
    units = []
    for local_index in range(GRID * GRID):
        y, x = divmod(local_index, GRID)
        r, g, b = _rgb_at(frame, x, y)
        luma = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255.0
        neighbours = []
        if x > 0:
            neighbours.append(_rgb_at(frame, x - 1, y))
        if x + 1 < GRID:
            neighbours.append(_rgb_at(frame, x + 1, y))
        if y > 0:
            neighbours.append(_rgb_at(frame, x, y - 1))
        if y + 1 < GRID:
            neighbours.append(_rgb_at(frame, x, y + 1))
        edge = max(
            (max(abs(a - aa), abs(c - cc), abs(d - dd)) / 255.0
             for (a, c, d) in neighbours),
            default=0.0,
        )
        motion = 0.0
        if previous_frame is not None:
            old = _rgb_at(previous_frame, x, y)
            motion = max(abs(r - old[0]), abs(g - old[1]), abs(b - old[2])) / 255.0
        salience = (max(r, g, b) - min(r, g, b)) / 255.0
        flags = ("visible_pixel_change",) if motion >= 0.65 else ()
        features = {
            "luma_mean": luma,
            "edge_energy": edge,
            "motion_energy": motion,
            "semantic_salience": salience,
            "task_relevance": _task_relevance(profile, x, y),
            "novelty": motion,
        }
        units.append(ObservationUnit(
            unit_id="pix010:" + profile.name + ":" + trace_id + ":" + str(sequence_start + local_index),
            source_id=SOURCE_ID,
            source_revision=SOURCE_REVISION,
            source_revision_id=SOURCE_REVISION_ID,
            ground_version=GROUND_VERSION,
            intention_id=intention.intention_id,
            intention_revision=intention.revision,
            sequence=sequence_start + local_index,
            frame_index=frame_index,
            modality="image",
            kind="rgb-cell",
            evidence_ref=(
                "radiance://" + SOURCE_ID + "/revision/" + SOURCE_REVISION_ID
                + "/trace/" + trace_id + "/frame/" + str(frame_index)
                + "/cell/" + str(local_index)
            ),
            frame_digest=frame_digest,
            features=features,
            position={"grid_x": float(x), "grid_y": float(y)},
            event_flags=flags,
            estimated_payload_bytes=3,
        ))
    return tuple(units)


def _trace_records(
    state: WorldState,
    actions: Sequence[str],
    trace_id: str,
) -> list[tuple[str, bytes, bytes | None]]:
    records = []
    current = state
    previous = None
    records.append((trace_id, render_rgb(current), previous))
    previous = records[-1][1]
    for action in actions:
        current = transition(current, action)
        frame = render_rgb(current)
        records.append((trace_id, frame, previous))
        previous = frame
    return records


def traces_for(profile: IntentionProfile) -> tuple[tuple[str, WorldState, tuple[str, ...]], ...]:
    candidates = initial_candidates()
    if profile.name == "current_view":
        return (("snapshot", candidates["left_present"], ()),)
    if profile.name == "presence_inspection":
        return (
            ("present", candidates["left_present"], ("reveal",)),
            ("absent", candidates["absent_left"], ("reveal",)),
        )
    if profile.name == "trajectory_tracking":
        return (
            ("left", candidates["left_present"], ("tick", "reveal")),
            ("right", candidates["right_present"], ("tick", "reveal")),
            ("absent", candidates["absent_left"], ("tick", "reveal")),
        )
    raise ValueError("unknown profile")


def tokenize_records(
    records: Iterable[tuple[str, bytes, bytes | None]],
    profile: IntentionProfile,
) -> dict:
    tokenizer = AdaptiveTokenizer(TokenizerConfig(
        max_units_per_token=profile.max_units_per_token,
        split_complexity_threshold=profile.split_threshold,
        feature_change_threshold=0.42,
        event_singletons=True,
        require_contiguous_sequences=True,
    ))
    all_units = []
    all_tokens = []
    sequence = 0
    frame_index = 0
    trace_counts: dict[str, int] = {}
    for trace_id, frame, previous in records:
        units = observation_units(
            frame, previous, profile,
            trace_id=trace_id,
            frame_index=frame_index,
            sequence_start=sequence,
        )
        sequence += len(units)
        frame_index += 1
        all_units.extend(units)
        all_tokens.extend(tokenizer.push_many(units))
        trace_counts[trace_id] = trace_counts.get(trace_id, 0) + 1
    all_tokens.extend(tokenizer.flush())
    flattened = tuple(unit_id for token in all_tokens for unit_id in token.unit_ids)
    expected = tuple(unit.unit_id for unit in all_units)
    exact_coverage = flattened == expected
    if not exact_coverage or not all(token.verify() for token in all_tokens):
        raise AssertionError("adaptive tokenization failed exact source coverage")
    token_kinds: dict[str, int] = {}
    for token in all_tokens:
        token_kinds[token.token_kind] = token_kinds.get(token.token_kind, 0) + 1
    return {
        "frame_count": frame_index,
        "trace_frame_counts": trace_counts,
        "source_sample_count": len(all_units),
        "uniform_dense_dispatches": len(all_units),
        "adaptive_dispatches": len(all_tokens),
        "dispatch_reduction_fraction": (
            1.0 - len(all_tokens) / len(all_units) if all_units else 0.0
        ),
        "event_token_count": token_kinds.get("event", 0),
        "token_kind_counts": dict(sorted(token_kinds.items())),
        "mean_source_units_per_token": (
            len(all_units) / len(all_tokens) if all_tokens else 0.0
        ),
        "exact_source_unit_coverage": exact_coverage,
    }


def initial_field_token_count(profile: IntentionProfile) -> dict:
    candidates = initial_candidates()
    frame = render_rgb(candidates["left_present"])
    rows = tokenize_records((("initial", frame, None),), profile)
    return {
        "source_frame_sha256": sha256(frame).hexdigest(),
        "source_samples": rows["source_sample_count"],
        "adaptive_tokens": rows["adaptive_dispatches"],
        "uniform_dense_dispatches": rows["uniform_dense_dispatches"],
        "exact_source_unit_coverage": rows["exact_source_unit_coverage"],
    }


def run_experiment() -> dict:
    """Execute all three Intentions over the same finite visual source."""
    profiles = {}
    for profile in PROFILES:
        quotient = quotient_summary(profile)
        full_records = []
        for trace_id, start_state, actions in traces_for(profile):
            full_records.extend(_trace_records(start_state, actions, trace_id))
        tokenization = tokenize_records(full_records, profile)
        initial_tokens = initial_field_token_count(profile)
        profiles[profile.name] = {
            "intention_id": make_intention(profile).intention_id,
            "required_predicates": list(profile.required_predicates),
            "action_alphabet": list(profile.action_alphabet),
            "quotient": quotient,
            "initial_field_tokenization": initial_tokens,
            "trace_tokenization": tokenization,
        }

    same_initial_source = len({
        value["initial_field_tokenization"]["source_frame_sha256"]
        for value in profiles.values()
    }) == 1
    expected_classes = {
        "current_view": 1,
        "presence_inspection": 2,
        "trajectory_tracking": 3,
    }
    actual_classes = {
        name: value["quotient"]["stable_candidate_class_count"]
        for name, value in profiles.items()
    }
    if not same_initial_source:
        raise AssertionError("Intentions did not receive the same initial visual bytes")
    if actual_classes != expected_classes:
        raise AssertionError(
            "unexpected action-conditioned quotient classes: " + repr(actual_classes)
        )
    for value in profiles.values():
        if not value["trace_tokenization"]["exact_source_unit_coverage"]:
            raise AssertionError("a trace lost or reordered source units")
    body = {
        "schema": "ifs.pixel-predictive-adaptive-language.v0.1",
        "experiment": "PIX-010 — Predictive Adaptive Visual Language",
        "deterministic": True,
        "source": {
            "source_id": SOURCE_ID,
            "source_revision": SOURCE_REVISION,
            "source_revision_id": SOURCE_REVISION_ID,
            "ground_version": GROUND_VERSION,
            "initial_visual_bytes_shared_across_intentions": same_initial_source,
            "rgb_dimensions": [GRID, GRID],
            "candidate_hidden_states": 4,
            "finite_transition_states": len(make_state_universe()),
        },
        "profiles": profiles,
        "assertions": {
            "expected_stable_candidate_classes": expected_classes,
            "actual_stable_candidate_classes": actual_classes,
            "same_initial_visual_source": same_initial_source,
            "all_tokenizations_exactly_cover_source_units": all(
                value["trace_tokenization"]["exact_source_unit_coverage"]
                for value in profiles.values()
            ),
            "observation_basis": "rendered RGB bytes only",
            "hidden_state_role": "finite transition fixture/oracle only; never observer input",
        },
        "scope": (
            "Exact over the declared 64-state deterministic fixture, supplied action "
            "alphabets, RGB renderer, and finite transition-congruence implementation. "
            "Not a claim of general visual understanding or hardware performance."
        ),
    }
    body["result_digest"] = digest(body)
    return body
