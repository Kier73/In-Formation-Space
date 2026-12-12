"""Evidence-bound multi-observer action admission (PIX-012 prototype).
Standard-library only; admits local modeled actions but executes no effects.
"""
from __future__ import annotations
from dataclasses import dataclass, asdict
from enum import Enum
import hashlib, json, math
from typing import Iterable

def digest(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

@dataclass(frozen=True)
class Stamp:
    source_id: str
    source_revision: str
    ground_revision: str
    intention_id: str
    intention_revision: str
    frame_digest: str

@dataclass(frozen=True)
class ObserverEvidence:
    observer_id: str
    modality: str
    lineage_id: str
    stamp: Stamp
    claims: tuple[tuple[str, str], ...]
    evidence_digest: str
    @classmethod
    def make(cls, observer_id, modality, lineage_id, stamp, claims):
        normalized = tuple(sorted(claims.items()))
        body = {"observer_id": observer_id, "modality": modality, "lineage_id": lineage_id,
                "stamp": asdict(stamp), "claims": normalized}
        return cls(observer_id, modality, lineage_id, stamp, normalized, digest(body))

@dataclass(frozen=True)
class ActionModel:
    operation: str
    model_revision: str
    required: tuple[tuple[str, str], ...]
    successor: tuple[tuple[str, str], ...]

class Decision(str, Enum):
    ADMIT = "admit"
    REFUSE_STALE = "refuse_stale_evidence"
    REFUSE_LINEAGE = "refuse_correlated_observers"
    REFUSE_CONFLICT = "refuse_observer_disagreement"
    REFUSE_MISSING = "refuse_insufficient_observation"
    REFUSE_MODEL = "refuse_model_precondition"

@dataclass(frozen=True)
class Admission:
    decision: Decision
    operation: str
    operation_id: str
    accepted_observers: tuple[str, ...]
    reasons: tuple[str, ...]
    predicted_successor: tuple[tuple[str, str], ...]
    information_cost_bits: float

def operation_identity(stamp: Stamp, model: ActionModel, evidence: Iterable[ObserverEvidence]) -> str:
    return digest({"stamp": asdict(stamp), "model": asdict(model),
                   "evidence": sorted(e.evidence_digest for e in evidence)})

def wire_cost_bits(distance: float, alphabet_size: int) -> float:
    """Shared-index geometric cost proxy: distance * log2(alphabet_size)."""
    if distance < 0 or alphabet_size < 1:
        raise ValueError("distance must be nonnegative and alphabet_size positive")
    return distance * math.log2(alphabet_size)

def admit_action(current: Stamp, model: ActionModel, observations: Iterable[ObserverEvidence], *,
                 required_modalities=("visual", "accessibility", "verifier"),
                 observer_separation: float = 1.0) -> Admission:
    obs = tuple(observations)
    opid = operation_identity(current, model, obs)
    def refuse(decision, reason):
        return Admission(decision, model.operation, opid, (), (reason,), model.successor, 0.0)
    if not obs:
        return refuse(Decision.REFUSE_MISSING, "no observer evidence")
    if any(o.stamp != current for o in obs):
        return refuse(Decision.REFUSE_STALE, "source/Ground/Intention/frame stamp mismatch")
    for o in obs:
        expected = ObserverEvidence.make(o.observer_id, o.modality, o.lineage_id, o.stamp, dict(o.claims))
        if expected.evidence_digest != o.evidence_digest:
            return refuse(Decision.REFUSE_CONFLICT, f"invalid evidence digest: {o.observer_id}")
    by_modality = {}
    for o in obs:
        by_modality.setdefault(o.modality, []).append(o)
    missing = [m for m in required_modalities if m not in by_modality]
    if missing:
        return refuse(Decision.REFUSE_MISSING, "missing modalities: " + ",".join(missing))
    required = [by_modality[m][0] for m in required_modalities]
    if len({o.lineage_id for o in required}) != len(required):
        return refuse(Decision.REFUSE_LINEAGE, "required observers share an acquisition lineage")
    claim_maps = [dict(o.claims) for o in required]
    keys = set.intersection(*(set(c) for c in claim_maps))
    disagreements = [k for k in sorted(keys) if len({c[k] for c in claim_maps}) > 1]
    if disagreements:
        return refuse(Decision.REFUSE_CONFLICT, "conflicting claims: " + ",".join(disagreements))
    merged = {}
    for c in claim_maps:
        for k, v in c.items():
            if k in merged and merged[k] != v:
                return refuse(Decision.REFUSE_CONFLICT, f"conflicting claim: {k}")
            merged[k] = v
    # Each required modality must independently witness every precondition.
    unmet = [f"{k}={v}" for k, v in model.required
             if any(dict(c).get(k) != v for c in claim_maps)]
    if unmet:
        return refuse(Decision.REFUSE_MODEL, "model preconditions not observed: " + ",".join(unmet))
    alphabet = max(2, len({v for c in claim_maps for v in c.values()}))
    cost = wire_cost_bits(observer_separation, alphabet) * (len(required) - 1)
    return Admission(Decision.ADMIT, model.operation, opid,
                     tuple(o.observer_id for o in required), (), model.successor, cost)

class EffectState(str, Enum):
    PREPARED = "prepared"
    DISPATCHED = "dispatched"
    COMMITTED = "committed"
    UNKNOWN = "unknown"
    RECONCILED = "reconciled"

class OperationLedger:
    """In-memory reference state machine; durable storage is an adapter concern."""
    def __init__(self):
        self._states = {}
    def prepare(self, operation_id):
        return self._states.setdefault(operation_id, EffectState.PREPARED)
    def transition(self, operation_id, state):
        if operation_id not in self._states:
            raise KeyError("operation must be prepared before transition")
        allowed = {
            EffectState.PREPARED: {EffectState.DISPATCHED, EffectState.UNKNOWN},
            EffectState.DISPATCHED: {EffectState.COMMITTED, EffectState.UNKNOWN},
            EffectState.UNKNOWN: {EffectState.RECONCILED, EffectState.COMMITTED},
            EffectState.COMMITTED: set(), EffectState.RECONCILED: set()}
        current = self._states[operation_id]
        if state not in allowed[current]:
            raise ValueError(f"illegal transition {current.value}->{state.value}")
        self._states[operation_id] = state
        return state
    def recover(self, operation_id):
        # Reports existing state; it never creates a new operation or retries.
        return self._states.get(operation_id, EffectState.UNKNOWN)
