"""Bounded, revision-pinned adaptive byte observation.

This experiment plans remote byte ranges; it does not perform network I/O.
A caller supplies bytes returned by an independently admitted transport, and
the session binds each observation to one strong ETag and exact byte range.

All scoring, feature extraction, and accounting use integer arithmetic.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Mapping, Sequence


SCHEMA = "ifs.adaptive-byte-observation.v1"
PLAN_SCHEMA = "ifs.adaptive-byte-range-plan.v1"
OBSERVATION_SCHEMA = "ifs.adaptive-byte-window-observation.v1"


class ObservationError(ValueError):
    """Invalid source identity, observation, budget, or range plan."""


def _canonical(value: object) -> bytes:
    try:
        return json.dumps(
            value, sort_keys=True, separators=(",", ":"),
            ensure_ascii=True, allow_nan=False,
        ).encode("ascii")
    except (TypeError, ValueError) as exc:
        raise ObservationError(f"non-canonical value: {exc}") from exc


def _digest(value: object) -> str:
    return hashlib.sha256(_canonical(value)).hexdigest()


def _strong_etag(value: str) -> bool:
    """Conservative ASCII strong entity-tag validation (RFC 9110 etagc)."""
    return (
        type(value) is str
        and len(value) >= 2
        and value.startswith('"')
        and value.endswith('"')
        and not value.startswith("W/")
        and all(ord(char) == 0x21 or 0x23 <= ord(char) <= 0x7E
                for char in value[1:-1])
    )


@dataclass(frozen=True, slots=True)
class ByteSignature:
    """Compact integer-only structural summary of one exact byte window."""

    unique_values: int
    mean_q8: int
    printable_ppm: int
    zero_ppm: int
    high_byte_ppm: int
    transition_ppm: int

    def to_list(self) -> list[int]:
        return [
            self.unique_values, self.mean_q8, self.printable_ppm,
            self.zero_ppm, self.high_byte_ppm, self.transition_ppm,
        ]


def describe_bytes(data: bytes) -> ByteSignature:
    """Return deterministic features; no floats or semantic labels are used."""
    if type(data) is not bytes or not data:
        raise ObservationError("window data must be non-empty immutable bytes")
    size = len(data)
    printable = sum(1 for byte in data if 32 <= byte <= 126)
    zeros = data.count(0)
    high = sum(1 for byte in data if byte >= 128)
    transitions = sum(1 for left, right in zip(data, data[1:]) if left != right)
    return ByteSignature(
        unique_values=len(set(data)),
        mean_q8=(sum(data) * 256) // size,
        printable_ppm=(printable * 1_000_000) // size,
        zero_ppm=(zeros * 1_000_000) // size,
        high_byte_ppm=(high * 1_000_000) // size,
        transition_ppm=(transitions * 1_000_000) // max(1, size - 1),
    )


def _distance(left: ByteSignature, right: ByteSignature) -> int:
    """Weighted L1 distance with explicit integer feature scales."""
    a, b = left.to_list(), right.to_list()
    weights = (256, 1, 1, 1, 1, 1)
    return sum(abs(x - y) * weight for x, y, weight in zip(a, b, weights))


@dataclass(frozen=True, slots=True)
class ByteRange:
    start: int
    end_inclusive: int

    @property
    def length(self) -> int:
        return self.end_inclusive - self.start + 1

    def to_dict(self) -> dict[str, int]:
        return {
            "start": self.start,
            "end_inclusive": self.end_inclusive,
            "length": self.length,
        }


@dataclass(frozen=True, slots=True)
class WindowObservation:
    index: int
    offset: int
    length: int
    source_etag: str
    sha256: str
    signature: ByteSignature

    def to_dict(self) -> dict[str, object]:
        return {
            "schema": OBSERVATION_SCHEMA,
            "index": self.index,
            "offset": self.offset,
            "length": self.length,
            "source_etag": self.source_etag,
            "sha256": self.sha256,
            "signature": self.signature.to_list(),
        }


@dataclass(frozen=True, slots=True)
class AdaptiveRangePlan:
    source_etag: str
    source_length: int
    window_size: int
    selected_windows: tuple[int, ...]
    ranges: tuple[ByteRange, ...]
    scores: tuple[tuple[int, int], ...]
    budget_bytes: int
    planned_bytes: int
    strategy: str
    plan_digest: str
    attention_hint_digest: str | None = None

    def unsigned_dict(self) -> dict[str, object]:
        return {
            "schema": PLAN_SCHEMA,
            "source_etag": self.source_etag,
            "source_length": self.source_length,
            "window_size": self.window_size,
            "selected_windows": list(self.selected_windows),
            "ranges": [item.to_dict() for item in self.ranges],
            "scores": [[index, score] for index, score in self.scores],
            "budget_bytes": self.budget_bytes,
            "planned_bytes": self.planned_bytes,
            "strategy": self.strategy,
            "attention_hint_digest": self.attention_hint_digest,
            "source_bytes_materialized": 0,
        }

    def verify(self) -> bool:
        if (
            not _strong_etag(self.source_etag)
            or type(self.source_length) is not int or self.source_length <= 0
            or type(self.window_size) is not int or self.window_size <= 0
            or type(self.budget_bytes) is not int or self.budget_bytes <= 0
            or type(self.planned_bytes) is not int or self.planned_bytes < 0
            or self.planned_bytes > self.budget_bytes
            or self.strategy not in {
                "complete", "budget-exhausted", "stratified-initial",
                "residual-and-gap-refinement",
            }
            or (
                self.attention_hint_digest is not None
                and (
                    type(self.attention_hint_digest) is not str
                    or len(self.attention_hint_digest) != 64
                    or any(char not in "0123456789abcdef"
                           for char in self.attention_hint_digest)
                )
            )
        ):
            return False
        window_count = (self.source_length + self.window_size - 1) // self.window_size
        if (
            tuple(sorted(set(self.selected_windows))) != self.selected_windows
            or any(type(index) is not int or not 0 <= index < window_count
                   for index in self.selected_windows)
        ):
            return False
        score_indices = [index for index, _score in self.scores]
        if (
            len(score_indices) != len(set(score_indices))
            or set(score_indices) != set(self.selected_windows)
            or any(type(score) is not int or score < 0 for _index, score in self.scores)
        ):
            return False

        expected_ranges: list[ByteRange] = []
        for index in self.selected_windows:
            start = index * self.window_size
            length = min(self.window_size, self.source_length - start)
            end = start + length - 1
            if expected_ranges and start == expected_ranges[-1].end_inclusive + 1:
                previous = expected_ranges.pop()
                expected_ranges.append(ByteRange(previous.start, end))
            else:
                expected_ranges.append(ByteRange(start, end))
        if tuple(expected_ranges) != self.ranges:
            return False
        if self.planned_bytes != sum(item.length for item in self.ranges):
            return False
        try:
            return self.plan_digest == _digest(self.unsigned_dict())
        except ObservationError:
            return False


class AdaptiveByteObserver:
    """Stateful planner for one immutable remote source revision."""

    def __init__(self, *, source_etag: str, source_length: int,
                 window_size: int = 512):
        if not _strong_etag(source_etag):
            raise ObservationError("a valid strong ETag is required")
        if type(source_length) is not int or source_length <= 0:
            raise ObservationError("source_length must be a positive integer")
        if type(window_size) is not int or window_size <= 0:
            raise ObservationError("window_size must be a positive integer")
        self.source_etag = source_etag
        self.source_length = source_length
        self.window_size = window_size
        self.window_count = (source_length + window_size - 1) // window_size
        self._observations: dict[int, WindowObservation] = {}

    @property
    def observations(self) -> tuple[WindowObservation, ...]:
        return tuple(self._observations[index]
                     for index in sorted(self._observations))

    def _window_bounds(self, index: int) -> tuple[int, int]:
        if type(index) is not int or not 0 <= index < self.window_count:
            raise ObservationError("window index is outside the source")
        start = index * self.window_size
        length = min(self.window_size, self.source_length - start)
        return start, length

    def plan(
        self,
        *,
        budget_bytes: int,
        max_windows: int | None = None,
        attention_hints: Mapping[int, int] | None = None,
        attention_hint_digest: str | None = None,
    ) -> AdaptiveRangePlan:
        if type(budget_bytes) is not int or budget_bytes <= 0:
            raise ObservationError("budget_bytes must be a positive integer")
        if max_windows is not None and (type(max_windows) is not int or max_windows <= 0):
            raise ObservationError("max_windows must be a positive integer")
        if attention_hints is None:
            if attention_hint_digest is not None:
                raise ObservationError("attention_hint_digest requires attention_hints")
            admitted_hints: dict[int, int] = {}
        else:
            if not isinstance(attention_hints, Mapping) or not attention_hints:
                raise ObservationError("attention_hints must be a non-empty mapping")
            if (
                type(attention_hint_digest) is not str
                or len(attention_hint_digest) != 64
                or any(char not in "0123456789abcdef" for char in attention_hint_digest)
            ):
                raise ObservationError("attention hints require a lowercase SHA-256 digest")
            admitted_hints = {}
            for index, priority in attention_hints.items():
                if (
                    type(index) is not int
                    or not 0 <= index < self.window_count
                    or type(priority) is not int
                    or not 0 <= priority <= 1_000_000
                ):
                    raise ObservationError("attention hint index or priority is invalid")
                admitted_hints[index] = priority
            if not self._observations or not set(admitted_hints).issubset(self._observations):
                raise ObservationError("attention hints must refer only to already observed windows")
        tail_length = self.source_length - (self.window_count - 1) * self.window_size
        full_window_count = self.window_count - 1
        full_capacity = min(full_window_count, budget_bytes // self.window_size)
        remaining_budget = budget_bytes - full_capacity * self.window_size
        capacity = full_capacity + (1 if tail_length <= remaining_budget else 0)
        if capacity == 0 and tail_length <= budget_bytes:
            capacity = 1
        if max_windows is not None:
            capacity = min(capacity, max_windows)

        known = sorted(self._observations)
        available = [
            index for index in range(self.window_count)
            if index not in self._observations
            and self._window_bounds(index)[1] <= budget_bytes
        ]
        count = min(capacity, len(available))
        if not count:
            selected: list[int] = []
            scores: list[tuple[int, int]] = []
            strategy = "complete" if not available else "budget-exhausted"
        elif not known:
            # Deterministic stratified first look over windows that individually fit.
            targets = [
                ((2 * slot + 1) * self.window_count) // (2 * count)
                for slot in range(count)
            ]
            ranked_initial = sorted(
                available,
                key=lambda index: (min(abs(index - target) for target in targets), index),
            )
            selected = ranked_initial[:count]
            scores = [(index, 0) for index in selected]
            strategy = "stratified-initial"
        else:
            ranked: list[tuple[int, int, int, int]] = []
            for index in available:
                left = max((item for item in known if item < index), default=None)
                right = min((item for item in known if item > index), default=None)
                if left is not None and right is not None:
                    left_sig = self._observations[left].signature
                    right_sig = self._observations[right].signature
                    contrast = _distance(left_sig, right_sig)
                    gap = right - left
                    nearest_distance = min(index - left, right - index)
                    score = contrast * gap + (gap * 1024)
                else:
                    nearest = left if left is not None else right
                    gap = abs(index - nearest) if nearest is not None else self.window_count
                    nearest_distance = gap
                    # Edge exploration remains eligible, but must not receive
                    # an unconditional million-point bonus. That bonus can
                    # starve a high-contrast interior gap even when its
                    # observed endpoints strongly disagree.
                    score = gap * 1024
                if admitted_hints:
                    # Predictive attention is advisory: a high-novelty observed
                    # window raises nearby acquisition priority with inverse-
                    # distance decay. It never creates an Observation.
                    attention_score = max(
                        (
                            priority * 1024 // (abs(index - observed_index) + 1)
                            for observed_index, priority in admitted_hints.items()
                        ),
                        default=0,
                    )
                    score += attention_score
                ranked.append((score, gap, nearest_distance, index))
            # For equally uncertain positions inside the same observed gap,
            # sample the midpoint first. This performs balanced refinement
            # rather than clustering several reads at one arbitrary edge.
            ranked.sort(key=lambda item: (-item[0], -item[1], -item[2], item[3]))
            selected = []
            scores = []
            remaining = budget_bytes
            for score, _gap, _nearest_distance, index in ranked:
                length = self._window_bounds(index)[1]
                if length <= remaining and len(selected) < count:
                    selected.append(index)
                    scores.append((index, score))
                    remaining -= length
            strategy = "residual-and-gap-refinement"

        selected = sorted(set(selected))
        ranges: list[ByteRange] = []
        for index in selected:
            start, length = self._window_bounds(index)
            end = start + length - 1
            if ranges and start == ranges[-1].end_inclusive + 1:
                previous = ranges.pop()
                ranges.append(ByteRange(previous.start, end))
            else:
                ranges.append(ByteRange(start, end))
        planned = sum(item.length for item in ranges)
        if planned > budget_bytes:
            # A short final window can fit a budget that the full-window estimate rejects.
            raise ObservationError("selected ranges exceed byte budget")
        unsigned = {
            "schema": PLAN_SCHEMA,
            "source_etag": self.source_etag,
            "source_length": self.source_length,
            "window_size": self.window_size,
            "selected_windows": selected,
            "ranges": [item.to_dict() for item in ranges],
            "scores": [[index, score] for index, score in scores],
            "budget_bytes": budget_bytes,
            "planned_bytes": planned,
            "strategy": strategy,
            "attention_hint_digest": attention_hint_digest,
            "source_bytes_materialized": 0,
        }
        return AdaptiveRangePlan(
            source_etag=self.source_etag,
            source_length=self.source_length,
            window_size=self.window_size,
            selected_windows=tuple(selected),
            ranges=tuple(ranges),
            scores=tuple(scores),
            budget_bytes=budget_bytes,
            planned_bytes=planned,
            strategy=strategy,
            plan_digest=_digest(unsigned),
            attention_hint_digest=attention_hint_digest,
        )

    def record(self, *, plan: AdaptiveRangePlan, index: int,
               data: bytes, response_etag: str) -> WindowObservation:
        if not plan.verify():
            raise ObservationError("range plan digest or accounting verification failed")
        if plan.source_etag != self.source_etag or plan.source_length != self.source_length:
            raise ObservationError("plan belongs to a different source revision")
        if index not in plan.selected_windows:
            raise ObservationError("window was not selected by this plan")
        if response_etag != self.source_etag or not _strong_etag(response_etag):
            raise ObservationError("response ETag changed or is not strong; discard response")
        offset, expected_length = self._window_bounds(index)
        if type(data) is not bytes or len(data) != expected_length:
            raise ObservationError("returned bytes do not exactly cover the requested window")
        observation = WindowObservation(
            index=index,
            offset=offset,
            length=len(data),
            source_etag=response_etag,
            sha256=hashlib.sha256(data).hexdigest(),
            signature=describe_bytes(data),
        )
        previous = self._observations.get(index)
        if previous is not None and previous != observation:
            raise ObservationError("conflicting observation for an already recorded window")
        self._observations[index] = observation
        return observation

    def receipt(self) -> dict[str, object]:
        body = {
            "schema": SCHEMA,
            "source_etag": self.source_etag,
            "source_length": self.source_length,
            "window_size": self.window_size,
            "window_count": self.window_count,
            "observations": [item.to_dict() for item in self.observations],
            "observed_bytes": sum(item.length for item in self.observations),
            "unobserved_windows": self.window_count - len(self._observations),
            "network_io_performed": False,
            "source_bytes_persisted_by_planner": False,
        }
        return {**body, "receipt_digest": _digest(body)}
