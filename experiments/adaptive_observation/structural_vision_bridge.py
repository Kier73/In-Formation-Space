"""Advisory Structural-Vision novelty hints for adaptive byte acquisition.

Only already-observed PIX-009 tokens can produce hints. A hint is bound to
source revision, Ground, Intention, and the exact novelty receipts. It may
prioritize nearby future reads; it is never an Observation or verification.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from experiments.pixel_multifield.affordance_replay.contracts import digest
from experiments.pixel_multifield.adaptive_observation.contracts import (
    AdaptiveToken,
    NoveltyReceipt,
)


@dataclass(frozen=True, slots=True)
class WindowPriorityHints:
    source_id: str
    source_revision: int
    source_revision_id: str
    ground_version: str
    intention_id: str
    intention_revision: int
    window_size: int
    priorities: tuple[tuple[int, int], ...]
    receipt_digest: str
    hint_digest: str

    def body(self) -> dict[str, object]:
        return {
            "schema": "ifs.structural-vision-window-priority-hints.v1",
            "source_id": self.source_id,
            "source_revision": self.source_revision,
            "source_revision_id": self.source_revision_id,
            "ground_version": self.ground_version,
            "intention_id": self.intention_id,
            "intention_revision": self.intention_revision,
            "window_size": self.window_size,
            "priorities": [[index, value] for index, value in self.priorities],
            "receipt_digest": self.receipt_digest,
        }

    def verify(self) -> bool:
        return (
            bool(self.source_id)
            and type(self.source_revision) is int and self.source_revision >= 0
            and len(self.source_revision_id) == 64
            and all(char in "0123456789abcdef" for char in self.source_revision_id)
            and bool(self.ground_version)
            and bool(self.intention_id)
            and type(self.intention_revision) is int and self.intention_revision >= 0
            and type(self.window_size) is int and self.window_size > 0
            and bool(self.priorities)
            and tuple(sorted(dict(self.priorities).items())) == self.priorities
            and len({index for index, _ in self.priorities}) == len(self.priorities)
            and all(
                type(index) is int and index >= 0
                and type(priority) is int and 0 <= priority <= 1_000_000
                for index, priority in self.priorities
            )
            and len(self.receipt_digest) == 64
            and all(char in "0123456789abcdef" for char in self.receipt_digest)
            and len(self.hint_digest) == 64
            and self.hint_digest == digest(self.body())
        )

    def as_mapping(self) -> dict[int, int]:
        if not self.verify():
            raise ValueError("invalid Structural-Vision window priority hints")
        return dict(self.priorities)


def _window_index(evidence_ref: str, window_size: int, source_id: str) -> int:
    if type(source_id) is not str or not source_id.strip():
        raise ValueError("source_id must be non-empty text")
    expected_prefix = f"source-range://{source_id}/etag/"
    if not isinstance(evidence_ref, str) or not evidence_ref.startswith(expected_prefix):
        raise ValueError("token evidence reference belongs to another source or is not a source-range locator")
    try:
        _prefix, coordinates = evidence_ref.rsplit("/bytes/", 1)
        offset_text, length_text = coordinates.split("/", 1)
        offset, length = int(offset_text), int(length_text)
    except (ValueError, TypeError) as exc:
        raise ValueError("token evidence reference has invalid byte coordinates") from exc
    if offset < 0 or length <= 0 or length > window_size or offset % window_size:
        raise ValueError("token evidence reference is not aligned to the declared byte window")
    return offset // window_size


def build_window_priority_hints(
    tokens: Iterable[AdaptiveToken],
    receipts: Iterable[NoveltyReceipt],
    *,
    window_size: int,
) -> WindowPriorityHints:
    """Project source-bound novelty receipts onto their already-observed windows."""
    if type(window_size) is not int or window_size <= 0:
        raise ValueError("window_size must be positive")
    token_items = tuple(tokens)
    receipt_items = tuple(receipts)
    if not token_items or not receipt_items:
        raise ValueError("at least one token and novelty receipt are required")

    token_by_id = {}
    context = None
    priorities: dict[int, int] = {}
    for token in token_items:
        if not isinstance(token, AdaptiveToken) or not token.verify():
            raise ValueError("invalid adaptive token")
        if token.modality != "bytes":
            raise ValueError("Structural-Vision range hints require byte-modality tokens")
        token_context = (
            token.source_id, token.source_revision, token.source_revision_id,
            token.ground_version, token.intention_id, token.intention_revision,
        )
        if context is None:
            context = token_context
        elif token_context != context:
            raise ValueError("tokens cross source revision, Ground, or Intention")
        if token.token_id in token_by_id:
            raise ValueError("duplicate token identity")
        token_by_id[token.token_id] = token

    receipt_body = []
    seen_receipts = set()
    for receipt in receipt_items:
        if not isinstance(receipt, NoveltyReceipt):
            raise TypeError("receipts must be NoveltyReceipt values")
        if receipt.token_id in seen_receipts:
            raise ValueError("duplicate novelty receipt")
        seen_receipts.add(receipt.token_id)
        token = token_by_id.get(receipt.token_id)
        if token is None:
            raise ValueError("novelty receipt has no matching source-linked token")
        if (
            receipt.source_revision_id != token.source_revision_id
            or receipt.ground_version != token.ground_version
            or receipt.intention_id != token.intention_id
            or receipt.intention_revision != token.intention_revision
        ):
            raise ValueError("novelty receipt context differs from its token")
        for evidence_ref in token.evidence_refs:
            index = _window_index(evidence_ref, window_size, token.source_id)
            priorities[index] = max(priorities.get(index, 0), receipt.novelty_ppm)
        receipt_body.append({
            "token_id": receipt.token_id,
            "stream_id": receipt.stream_id,
            "sequence": receipt.sequence,
            "route": receipt.route,
            "residual": receipt.residual,
            "surprise_ratio": receipt.surprise_ratio,
            "novelty_ppm": receipt.novelty_ppm,
            "settled": receipt.settled,
            "source_revision_id": receipt.source_revision_id,
            "ground_version": receipt.ground_version,
            "intention_id": receipt.intention_id,
            "intention_revision": receipt.intention_revision,
        })

    if not priorities:
        raise ValueError("novelty receipts did not reference any observed byte windows")
    source_id, source_revision, revision_id, ground, intention, intention_revision = context
    receipt_digest = digest(sorted(receipt_body, key=lambda item: item["token_id"]))
    unsigned = {
        "schema": "ifs.structural-vision-window-priority-hints.v1",
        "source_id": source_id,
        "source_revision": source_revision,
        "source_revision_id": revision_id,
        "ground_version": ground,
        "intention_id": intention,
        "intention_revision": intention_revision,
        "window_size": window_size,
        "priorities": [[index, value] for index, value in sorted(priorities.items())],
        "receipt_digest": receipt_digest,
    }
    result = WindowPriorityHints(
        source_id=source_id,
        source_revision=source_revision,
        source_revision_id=revision_id,
        ground_version=ground,
        intention_id=intention,
        intention_revision=intention_revision,
        window_size=window_size,
        priorities=tuple(sorted(priorities.items())),
        receipt_digest=receipt_digest,
        hint_digest=digest(unsigned),
    )
    if not result.verify():
        raise AssertionError("constructed Structural-Vision hints failed verification")
    return result
