"""FileVisor-backed acquisition for the adaptive byte-range planner.

The adapter delegates transport, range semantics, source revalidation, budgets,
and retained-observation reuse to FileVisorRuntime. It retains no source bytes
itself and emits PIX-009 units only after FileVisor returns an exact, pinned
RangeObservation.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
from typing import Any

from .adaptive_observer import AdaptiveByteObserver, AdaptiveRangePlan, ObservationError
from .pixel009_bridge import to_pixel009_observation_units
from .structural_vision_bridge import WindowPriorityHints


class FileVisorBridgeError(ObservationError):
    """FileVisor handle, revision pin, or range receipt failed admission."""


@dataclass(frozen=True, slots=True)
class FileVisorRangeReceipt:
    start: int
    length: int
    content_sha256: str
    source_revision_id: str
    scope: str
    bytes_returned: int
    source_bytes_delta: int | None
    source_requests_delta: int | None
    response_status: int


@dataclass(frozen=True, slots=True)
class FileVisorAcquisition:
    plan: AdaptiveRangePlan
    range_receipts: tuple[FileVisorRangeReceipt, ...]
    pixel_units: tuple[Any, ...]
    session_receipt: dict[str, object]


class FileVisorAdaptiveSession:
    """Iterative range acquisition over a revision-pinned FileVisor handle.

    Required handle surface is intentionally narrow and matches
    VirtualResourceHandle: describe(), pin(), revalidate(), total_bytes, and
    read(offset, length, retain=False, use_retained=True).
    """

    def __init__(
        self,
        handle: Any,
        *,
        ground_version: str,
        intention_id: str,
        intention_revision: int,
        source_revision: int = 0,
        window_size: int = 512,
    ) -> None:
        for value, label in (
            (ground_version, "ground_version"),
            (intention_id, "intention_id"),
        ):
            if type(value) is not str or not value.strip():
                raise FileVisorBridgeError(f"{label} must be non-empty text")
        if type(intention_revision) is not int or intention_revision < 0:
            raise FileVisorBridgeError("intention_revision must be non-negative")
        if type(source_revision) is not int or source_revision < 0:
            raise FileVisorBridgeError("source_revision must be non-negative")
        for method in ("describe", "pin", "revalidate", "read"):
            if not callable(getattr(handle, method, None)):
                raise FileVisorBridgeError(f"FileVisor handle lacks {method}()")
        if type(getattr(handle, "total_bytes", None)) is not int:
            raise FileVisorBridgeError("FileVisor handle must expose total_bytes")

        self.handle = handle
        self.ground_version = ground_version
        self.intention_id = intention_id
        self.intention_revision = intention_revision
        self.source_revision = source_revision

        pinned = handle.pin()
        live = handle.revalidate()
        descriptor = handle.describe()
        if live != pinned:
            raise FileVisorBridgeError("FileVisor source changed before session admission")
        if getattr(pinned, "strength", None) != "strong":
            raise FileVisorBridgeError("FileVisor source pin must be strong")
        if (
            getattr(descriptor, "source_id", None) != getattr(pinned, "source_id", None)
            or getattr(descriptor, "revision_id", None) != getattr(pinned, "revision_id", None)
            or getattr(descriptor, "revision_strength", None) != "strong"
            or getattr(descriptor, "size", None) != handle.total_bytes
        ):
            raise FileVisorBridgeError("FileVisor descriptor disagrees with its revision pin")
        etag = getattr(descriptor, "etag", None)
        self.source_id = descriptor.source_id
        self.source_etag = etag
        self.source_revision_id = pinned.revision_id
        self.source_length = handle.total_bytes
        self._pinned = pinned
        try:
            self.observer = AdaptiveByteObserver(
                source_etag=etag,
                source_length=self.source_length,
                window_size=window_size,
            )
        except ObservationError as exc:
            raise FileVisorBridgeError(str(exc)) from exc

    def _assert_current(self) -> None:
        live = self.handle.revalidate()
        descriptor = self.handle.describe()
        if (
            live != self._pinned
            or getattr(descriptor, "source_id", None) != self.source_id
            or getattr(descriptor, "revision_id", None) != self.source_revision_id
            or getattr(descriptor, "etag", None) != self.source_etag
            or getattr(descriptor, "size", None) != self.source_length
        ):
            raise FileVisorBridgeError("FileVisor source revision drifted during acquisition")

    def acquire_round(
        self,
        *,
        budget_bytes: int,
        max_windows: int | None = None,
        attention_hints: WindowPriorityHints | None = None,
    ) -> FileVisorAcquisition:
        """Acquire one planned round, revalidating the source around every read.

        Optional Structural-Vision novelty hints may reprioritize windows near
        already-observed tokens. They must match this exact source/Ground/
        Intention context and never become observations themselves.
        """
        self._assert_current()
        hint_mapping = None
        hint_digest = None
        if attention_hints is not None:
            if (
                not isinstance(attention_hints, WindowPriorityHints)
                or not attention_hints.verify()
            ):
                raise FileVisorBridgeError("invalid Structural-Vision attention hints")
            if (
                attention_hints.source_id != self.source_id
                or attention_hints.source_revision != self.source_revision
                or attention_hints.source_revision_id != self.source_revision_id
                or attention_hints.ground_version != self.ground_version
                or attention_hints.intention_id != self.intention_id
                or attention_hints.intention_revision != self.intention_revision
                or attention_hints.window_size != self.observer.window_size
            ):
                raise FileVisorBridgeError(
                    "Structural-Vision attention hints belong to another source/Ground/Intention"
                )
            hint_mapping = attention_hints.as_mapping()
            hint_digest = attention_hints.hint_digest
        plan = self.observer.plan(
            budget_bytes=budget_bytes,
            max_windows=max_windows,
            attention_hints=hint_mapping,
            attention_hint_digest=hint_digest,
        )
        receipts: list[FileVisorRangeReceipt] = []
        for byte_range in plan.ranges:
            self._assert_current()
            source = getattr(self.handle, "source", None)
            bytes_before = getattr(source, "bytes_transferred", None)
            requests_before = getattr(source, "request_count", None)
            observation = self.handle.read(
                byte_range.start,
                byte_range.length,
                retain=False,
                use_retained=True,
            )
            bytes_after = getattr(source, "bytes_transferred", None)
            requests_after = getattr(source, "request_count", None)
            source_bytes_delta = (
                bytes_after - bytes_before
                if type(bytes_before) is int and type(bytes_after) is int
                and bytes_after >= bytes_before
                else None
            )
            source_requests_delta = (
                requests_after - requests_before
                if type(requests_before) is int and type(requests_after) is int
                and requests_after >= requests_before
                else None
            )
            data = getattr(observation, "data", None)
            expected_end = byte_range.end_inclusive
            if (
                type(data) is not bytes
                or len(data) != byte_range.length
                or getattr(observation, "source_id", None) != self.source_id
                or getattr(observation, "revision_id", None) != self.source_revision_id
                or getattr(observation, "start", None) != byte_range.start
                or getattr(observation, "end", None) != expected_end
                or getattr(observation, "total_length", None) != self.source_length
                or getattr(observation, "bytes_transferred", None) != len(data)
                or getattr(observation, "response_status", None) != 206
            ):
                raise FileVisorBridgeError(
                    "FileVisor returned a range observation outside the admitted plan"
                )
            self._assert_current()
            receipts.append(FileVisorRangeReceipt(
                start=byte_range.start,
                length=byte_range.length,
                content_sha256=hashlib.sha256(data).hexdigest(),
                source_revision_id=self.source_revision_id,
                scope=str(getattr(observation, "scope", "unknown")),
                bytes_returned=len(data),
                source_bytes_delta=source_bytes_delta,
                source_requests_delta=source_requests_delta,
                response_status=206,
            ))

            # A coalesced FileVisor read is split back into the exact planned
            # windows before it enters the observation ledger.
            for index in plan.selected_windows:
                window_start = index * self.observer.window_size
                window_length = min(
                    self.observer.window_size,
                    self.source_length - window_start,
                )
                window_end = window_start + window_length - 1
                if byte_range.start <= window_start and window_end <= byte_range.end_inclusive:
                    relative = window_start - byte_range.start
                    window_data = data[relative:relative + window_length]
                    if len(window_data) != window_length:
                        raise FileVisorBridgeError("coalesced range did not cover a complete planned window")
                    self.observer.record(
                        plan=plan,
                        index=index,
                        data=window_data,
                        response_etag=self.source_etag,
                    )

        recorded = {item.index for item in self.observer.observations}
        if not set(plan.selected_windows).issubset(recorded):
            raise FileVisorBridgeError("one or more planned windows were not recorded")
        self._assert_current()
        units = to_pixel009_observation_units(
            self.observer,
            source_id=self.source_id,
            source_revision=self.source_revision,
            source_revision_id=self.source_revision_id,
            ground_version=self.ground_version,
            intention_id=self.intention_id,
            intention_revision=self.intention_revision,
        )
        return FileVisorAcquisition(
            plan=plan,
            range_receipts=tuple(receipts),
            pixel_units=units,
            session_receipt=self.observer.receipt(),
        )
