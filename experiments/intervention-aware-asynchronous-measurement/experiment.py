"""DCP-003: intervention-aware asynchronous measurement and recovery boundary.

This is a bounded conformance fixture, not an implementation of the upstream
FileVisor/E-CPU transport or distributed authority systems. It tests their
composed contracts over one finite source and one atomic local effect owner.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from typing import Any, Mapping

FORMAT = "in-formation.dcp003.report/0.1"
OWNER_SCHEMA = "in-formation.dcp003.effect-owner/0.1"
CANONICALIZATION = "canonical-json-v1"
MODEL_MISMATCH_REASON = "interpreted observation value was not predicted by the policy"


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def digest(domain: str, value: Any) -> str:
    raw = domain.encode("utf-8") + b"\x00" + canonical(value).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def write_atomic_json(path: Path, document: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = (canonical(dict(document)) + "\n").encode("utf-8")
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("wb") as stream:
        stream.write(payload)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)
    if hasattr(os, "O_DIRECTORY"):
        descriptor = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)


@dataclass(frozen=True)
class GroundPin:
    source_id: str
    ground_version: str
    state_revision: int
    state_digest: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_id": self.source_id,
            "ground_version": self.ground_version,
            "state_revision": self.state_revision,
            "state_digest": self.state_digest,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "GroundPin":
        required = {"source_id", "ground_version", "state_revision", "state_digest"}
        if not isinstance(value, Mapping) or set(value) != required:
            raise ValueError("Ground pin schema mismatch")
        if not isinstance(value["source_id"], str) or not value["source_id"]:
            raise ValueError("invalid source identity")
        if not isinstance(value["ground_version"], str) or not value["ground_version"]:
            raise ValueError("invalid Ground version")
        if type(value["state_revision"]) is not int or value["state_revision"] < 0:
            raise ValueError("invalid state revision")
        if not isinstance(value["state_digest"], str) or len(value["state_digest"]) != 64:
            raise ValueError("invalid state digest")
        return cls(value["source_id"], value["ground_version"], value["state_revision"], value["state_digest"])


class IdempotencyConflict(ValueError):
    """One idempotency key was reused for a different semantic operation."""


class EffectOwner:
    """Single-writer local source/effect owner with atomic source+receipt commit.

    Source state and operation receipt are written in one atomic file replacement.
    This fixture therefore has a deliberately narrow transactional effect owner;
    it does not imply exactly-once behavior for arbitrary external side effects.
    """

    def __init__(self, path: str | Path, *, source_id: str = "source-A", ground_version: str = "ground-v1"):
        self.path = Path(path)
        if not self.path.exists():
            core = {
                "schema": OWNER_SCHEMA,
                "source": {"source_id": source_id, "ground_version": ground_version, "state_revision": 0, "value": 0},
                "operations": {},
            }
            self._write(core)
        self._read()  # fail closed on a corrupt/unrecognized store

    def _read(self) -> dict[str, Any]:
        document = json.loads(self.path.read_text(encoding="utf-8"))
        if not isinstance(document, dict) or document.get("schema") != OWNER_SCHEMA:
            raise ValueError("unsupported effect-owner store")
        core = {key: value for key, value in document.items() if key != "content_digest"}
        if document.get("content_digest") != digest("dcp003.effect-owner.v1", core):
            raise ValueError("effect-owner content digest mismatch")
        if set(core) != {"schema", "source", "operations"}:
            raise ValueError("effect-owner schema fields mismatch")
        source = core["source"]
        if set(source) != {"source_id", "ground_version", "state_revision", "value"}:
            raise ValueError("source state schema mismatch")
        if type(source["state_revision"]) is not int or source["state_revision"] < 0:
            raise ValueError("invalid persisted source revision")
        if type(source["value"]) is not int or not 0 <= source["value"] < 4:
            raise ValueError("invalid source value")
        if not isinstance(core["operations"], dict):
            raise ValueError("operation ledger must be an object")
        return core

    def _write(self, core: Mapping[str, Any]) -> None:
        body = dict(core)
        write_atomic_json(self.path, {**body, "content_digest": digest("dcp003.effect-owner.v1", body)})

    @staticmethod
    def _pin(source: Mapping[str, Any]) -> GroundPin:
        state = {
            "source_id": source["source_id"],
            "ground_version": source["ground_version"],
            "state_revision": source["state_revision"],
            "value": source["value"],
        }
        return GroundPin(source["source_id"], source["ground_version"], source["state_revision"], digest("dcp003.source-state.v1", state))

    def snapshot(self) -> tuple[GroundPin, int]:
        core = self._read()
        return self._pin(core["source"]), core["source"]["value"]

    def apply_delta(self, operation_id: str, delta: int) -> tuple[dict[str, Any], bool]:
        if not isinstance(operation_id, str) or not operation_id.strip():
            raise ValueError("operation_id must be non-empty")
        if type(delta) is not int:
            raise TypeError("delta must be an integer")
        core = self._read()
        descriptor = {"kind": "advance_mod4", "delta": delta}
        descriptor_digest = digest("dcp003.operation-descriptor.v1", descriptor)
        previous = core["operations"].get(operation_id)
        if previous is not None:
            if previous["descriptor_digest"] != descriptor_digest:
                raise IdempotencyConflict("operation identity reused with a different descriptor")
            return dict(previous), False

        before_pin = self._pin(core["source"])
        next_source = dict(core["source"])
        next_source["state_revision"] += 1
        next_source["value"] = (next_source["value"] + delta) % 4
        after_pin = self._pin(next_source)
        record = {
            "operation_id": operation_id,
            "descriptor": descriptor,
            "descriptor_digest": descriptor_digest,
            "status": "committed",
            "before_pin": before_pin.to_dict(),
            "after_pin": after_pin.to_dict(),
            "result_value": next_source["value"],
        }
        core["source"] = next_source
        core["operations"][operation_id] = record
        self._write(core)  # source transition and semantic commit are one durable cut
        return dict(record), True

    def publish(self, operation_id: str) -> dict[str, Any]:
        core = self._read()
        record = core["operations"].get(operation_id)
        if record is None:
            raise KeyError(operation_id)
        if record["status"] == "committed":
            record = dict(record)
            record["status"] = "published"
            core["operations"][operation_id] = record
            self._write(core)
        elif record["status"] != "published":
            raise ValueError("unknown operation state")
        return dict(record)

    def operation_count(self) -> int:
        return len(self._read()["operations"])


def _worker_crash_after_commit(store_path: Path, marker_path: Path) -> None:
    owner = EffectOwner(store_path)
    owner.apply_delta("effect-committed-once", 1)
    marker_path.write_text("committed", encoding="utf-8")
    # Deliberately die after the durable source/effect commit and before publication.
    os._exit(73)


def run_crash_recovery(root: str | Path) -> dict[str, Any]:
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    store_path, marker = root / "owner.json", root / "commit.marker"
    child = subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), "--crash-after-commit", str(store_path), str(marker)],
        capture_output=True, text=True, timeout=15,
    )
    if child.returncode != 73 or not marker.exists():
        raise RuntimeError(f"crash worker did not stop at the requested cut: {child.returncode} {child.stderr}")
    restored = EffectOwner(store_path)
    pin_after_crash, value_after_crash = restored.snapshot()
    replay_record, newly_committed = restored.apply_delta("effect-committed-once", 1)
    published = restored.publish("effect-committed-once")
    pin_after_replay, value_after_replay = restored.snapshot()
    if newly_committed or pin_after_replay != pin_after_crash or value_after_replay != value_after_crash:
        raise AssertionError("recovery repeated an already committed source effect")
    if replay_record["status"] != "committed" or published["status"] != "published":
        raise AssertionError("committed-but-unpublished result was not replayed and published")
    return {
        "worker_exit_code": child.returncode,
        "commit_marker_present": marker.exists(),
        "source_revision_after_crash": pin_after_crash.state_revision,
        "source_revision_after_replay": pin_after_replay.state_revision,
        "source_value_after_crash": value_after_crash,
        "source_value_after_replay": value_after_replay,
        "operation_count": restored.operation_count(),
        "retry_created_new_effect": newly_committed,
        "publication_status_after_resume": published["status"],
    }


@dataclass(frozen=True)
class Intention:
    intention_id: str
    revision: int
    query_id: str
    freshness: str
    ground_version: str
    expected_values: tuple[int, ...]
    target_pin: GroundPin | None = None

    def __post_init__(self) -> None:
        if not self.intention_id or self.revision < 0 or not self.query_id:
            raise ValueError("invalid intention identity")
        if self.freshness not in {"snapshot", "current"}:
            raise ValueError("freshness must be snapshot or current")
        if self.freshness == "snapshot" and self.target_pin is None:
            raise ValueError("snapshot intention requires an exact target pin")
        if self.freshness == "current" and self.target_pin is not None:
            raise ValueError("current intention must not freeze a target state pin")
        if not self.expected_values or any(type(v) is not int for v in self.expected_values):
            raise ValueError("expected_values must be a non-empty integer tuple")


@dataclass(frozen=True)
class ObservationReceipt:
    request_id: str
    intention_id: str
    intention_revision: int
    query_id: str
    source_pin: GroundPin
    value: int
    payload_digest: str
    receipt_digest: str

    @classmethod
    def create(cls, request_id: str, intention: Intention, snapshot: tuple[GroundPin, int]) -> "ObservationReceipt":
        pin, value = snapshot
        payload = {"source_pin": pin.to_dict(), "value": value}
        payload_digest = digest("dcp003.observation-payload.v1", payload)
        body = {
            "request_id": request_id,
            "intention_id": intention.intention_id,
            "intention_revision": intention.revision,
            "query_id": intention.query_id,
            "source_pin": pin.to_dict(),
            "value": value,
            "payload_digest": payload_digest,
        }
        return cls(request_id, intention.intention_id, intention.revision, intention.query_id,
                   pin, value, payload_digest, digest("dcp003.observation-receipt.v1", body))

    def verify(self) -> bool:
        payload = {"source_pin": self.source_pin.to_dict(), "value": self.value}
        body = {
            "request_id": self.request_id,
            "intention_id": self.intention_id,
            "intention_revision": self.intention_revision,
            "query_id": self.query_id,
            "source_pin": self.source_pin.to_dict(),
            "value": self.value,
            "payload_digest": self.payload_digest,
        }
        return self.payload_digest == digest("dcp003.observation-payload.v1", payload) and self.receipt_digest == digest("dcp003.observation-receipt.v1", body)

    def to_dict(self) -> dict[str, Any]:
        return {
            "request_id": self.request_id,
            "intention_id": self.intention_id,
            "intention_revision": self.intention_revision,
            "query_id": self.query_id,
            "source_pin": self.source_pin.to_dict(),
            "value": self.value,
            "payload_digest": self.payload_digest,
            "receipt_digest": self.receipt_digest,
        }


_ALLOWED_NEXT = {
    "planned": {"dispatched", "dispatch_failed"},
    "dispatched": {"admitted", "rejected", "returned_unadmitted"},
    "admitted": {"returned", "no_result"},
    "returned": {"evidence_authorized", "evidence_refused"},
    "evidence_authorized": {"interpreted"},
    "interpreted": {"query_determined", "unresolved"},
}


class ObservationPath:
    def __init__(self, request_id: str, intention: Intention, requested_pin: GroundPin):
        self.request_id = request_id
        self.intention = intention
        self.requested_pin = requested_pin
        self.receipt: ObservationReceipt | None = None
        self.events: list[dict[str, Any]] = []
        self.status = "planned"
        self._append("planned", {"requested_pin": requested_pin.to_dict(), "intention_revision": intention.revision})

    def _append(self, stage: str, details: Mapping[str, Any], evidence_ref: str | None = None) -> None:
        previous = self.events[-1]["event_digest"] if self.events else "0" * 64
        body = {"sequence": len(self.events), "stage": stage, "details": dict(details), "evidence_ref": evidence_ref, "previous_digest": previous}
        self.events.append({**body, "event_digest": digest("dcp003.observation-event.v1", body)})
        self.status = stage

    def advance(self, stage: str, details: Mapping[str, Any] | None = None, evidence_ref: str | None = None) -> None:
        if stage not in _ALLOWED_NEXT.get(self.status, set()):
            raise ValueError(f"invalid observation-path transition: {self.status} -> {stage}")
        self._append(stage, details or {}, evidence_ref)

    def dispatch_and_admit(self) -> None:
        self.advance("dispatched", {"request_id": self.request_id})
        self.advance("admitted", {"receiver": "receiver-A"})

    def capture(self, snapshot: tuple[GroundPin, int]) -> ObservationReceipt:
        if self.status != "admitted":
            raise ValueError("capture requires receiver-admitted path")
        self.receipt = ObservationReceipt.create(self.request_id, self.intention, snapshot)
        return self.receipt

    def return_and_authorize(self) -> None:
        if self.status != "admitted" or self.receipt is None:
            raise ValueError("return requires a captured admitted observation")
        self.advance("returned", {
            "encounter_id": self.request_id,
            "payload_digest": self.receipt.payload_digest,
            "canonicalization": CANONICALIZATION,
            "source_pin": self.receipt.source_pin.to_dict(),
        }, f"encounter:{self.request_id}")
        self.advance("evidence_authorized", {"authority": "fixture-source-owner", "receipt_digest": self.receipt.receipt_digest}, f"authorization:{self.request_id}")

    def interpret(self) -> None:
        if self.status != "evidence_authorized" or self.receipt is None or not self.receipt.verify():
            raise ValueError("interpretation requires an authorized, verified observation receipt")
        self.advance("interpreted", {"value": self.receipt.value, "receipt_digest": self.receipt.receipt_digest}, f"interpretation:{self.request_id}")

    def resolve(self, target_intention: Intention, current_pin: GroundPin) -> dict[str, Any]:
        if self.status != "interpreted" or self.receipt is None:
            raise ValueError("resolution requires an interpreted observation")
        outcome = evaluate_receipt(self.receipt, target_intention, current_pin)
        terminal = "query_determined" if outcome["status"] == "query_determined" else "unresolved"
        self.advance(terminal, outcome)
        return outcome

    def finish_no_result(self, reason: str) -> None:
        if self.status != "admitted":
            raise ValueError("no_result is only valid after admission")
        self.advance("no_result", {"reason": reason})

    def fail_after_dispatch(self, stage: str, reason: str) -> None:
        self.advance(stage, {"reason": reason})

    def verify_event_chain(self) -> bool:
        previous = "0" * 64
        for index, event in enumerate(self.events):
            body = {key: event[key] for key in ("sequence", "stage", "details", "evidence_ref", "previous_digest")}
            if event["sequence"] != index or event["previous_digest"] != previous:
                return False
            if event["event_digest"] != digest("dcp003.observation-event.v1", body):
                return False
            previous = event["event_digest"]
        return True

    def to_hypothesis_attempt(self) -> dict[str, Any]:
        return {"attempt_id": self.request_id, "status": self.status, "events": [dict(event) for event in self.events]}


def evaluate_receipt(receipt: ObservationReceipt, intention: Intention, current_pin: GroundPin) -> dict[str, Any]:
    if not receipt.verify():
        return {"status": "refused", "reason": "receipt integrity failure"}
    if receipt.intention_id != intention.intention_id or receipt.intention_revision != intention.revision or receipt.query_id != intention.query_id:
        return {"status": "unresolved", "reason": "intention revision changed"}
    if receipt.source_pin.source_id != current_pin.source_id:
        return {"status": "refused", "reason": "source identity changed"}
    if receipt.source_pin.ground_version != intention.ground_version or current_pin.ground_version != intention.ground_version:
        return {"status": "unresolved", "reason": "Ground version changed"}
    if intention.freshness == "snapshot":
        if receipt.source_pin != intention.target_pin:
            return {"status": "unresolved", "reason": "snapshot source pin mismatch"}
    elif receipt.source_pin != current_pin:
        return {"status": "unresolved", "reason": "source revision changed"}
    if receipt.value not in intention.expected_values:
        return {"status": "unresolved", "reason": MODEL_MISMATCH_REASON}
    return {
        "status": "query_determined",
        "value": receipt.value,
        "evidence_ref": f"encounter:{receipt.request_id}",
        "source_pin": receipt.source_pin.to_dict(),
        "intention_id": intention.intention_id,
        "intention_revision": intention.revision,
    }


def _make_path(owner: EffectOwner, request_id: str, intention: Intention) -> tuple[ObservationPath, ObservationReceipt]:
    requested_pin, _ = owner.snapshot()
    path = ObservationPath(request_id, intention, requested_pin)
    path.dispatch_and_admit()
    receipt = path.capture(owner.snapshot())
    path.return_and_authorize()
    path.interpret()
    return path, receipt


def _run_scenario(root: Path) -> dict[str, Any]:
    owner = EffectOwner(root / "scenario-owner.json")
    pin0, _ = owner.snapshot()
    snapshot_intention = Intention("task-7", 0, "read-value", "snapshot", "ground-v1", (0, 1, 2, 3), pin0)
    snapshot_path = ObservationPath("attempt-snapshot-r0", snapshot_intention, pin0)
    snapshot_path.dispatch_and_admit()
    snapshot_receipt = snapshot_path.capture(owner.snapshot())
    snapshot_path.return_and_authorize()
    snapshot_path.interpret()
    snapshot_result = snapshot_path.resolve(snapshot_intention, pin0)

    owner.apply_delta("advance-01", 1)
    owner.publish("advance-01")
    pin1, _ = owner.snapshot()
    current_intention = Intention("task-7", 1, "read-value", "current", "ground-v1", (0, 1, 2, 3))
    stale_intention_result = evaluate_receipt(snapshot_receipt, current_intention, pin1)

    delayed_path = ObservationPath("attempt-delayed-r1", current_intention, pin1)
    delayed_path.dispatch_and_admit()
    delayed_receipt = delayed_path.capture(owner.snapshot())
    owner.apply_delta("advance-02", 1)
    owner.publish("advance-02")
    pin2, _ = owner.snapshot()
    delayed_path.return_and_authorize()
    delayed_path.interpret()
    stale_source_result = delayed_path.resolve(current_intention, pin2)

    fresh_path = ObservationPath("attempt-fresh-r2", current_intention, pin2)
    fresh_path.dispatch_and_admit()
    fresh_receipt = fresh_path.capture(owner.snapshot())
    fresh_path.return_and_authorize()
    fresh_path.interpret()
    fresh_result = fresh_path.resolve(current_intention, pin2)

    changed_intention = Intention("task-7", 2, "read-parity", "current", "ground-v1", (0, 1))
    changed_intention_result = evaluate_receipt(fresh_receipt, changed_intention, pin2)

    mismatch_intention = Intention("task-7", 3, "binary-only-value", "current", "ground-v1", (0, 1))
    mismatch_path = ObservationPath("attempt-model-mismatch", mismatch_intention, pin2)
    mismatch_path.dispatch_and_admit()
    mismatch_receipt = mismatch_path.capture(owner.snapshot())
    mismatch_path.return_and_authorize()
    mismatch_path.interpret()
    mismatch_result = mismatch_path.resolve(mismatch_intention, pin2)

    return {
        "initial_pin": pin0.to_dict(),
        "snapshot_result_after_source_advanced": snapshot_result,
        "same_receipt_against_new_intention": stale_intention_result,
        "delayed_receipt_after_source_transition": stale_source_result,
        "fresh_receipt": fresh_result,
        "old_intention_receipt_against_revised_intention": changed_intention_result,
        "unpredicted_value": {"receipt_value": mismatch_receipt.value, "resolution": mismatch_result,
                              "path_status": mismatch_path.status,
                              "attempt": mismatch_path.to_hypothesis_attempt()},
        "path_event_chain_valid": all(path.verify_event_chain() for path in (snapshot_path, delayed_path, fresh_path, mismatch_path)),
        "source_final_pin": owner.snapshot()[0].to_dict(),
    }


def build_report() -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="dcp003-") as directory:
        root = Path(directory)
        scenario = _run_scenario(root)
        crash = run_crash_recovery(root / "crash")
    report = {
        "format": FORMAT,
        "scope": {
            "ground": "one finite source with Z/4Z value and deterministic increment intervention",
            "ground_version": "ground-v1",
            "state_revision": "monotone integer incremented by every committed intervention",
            "intention_revision": "separate monotone query-contract revision",
            "effect_owner": "single-writer atomic local JSON store",
        },
        "scenario": scenario,
        "crash_recovery": crash,
        "invariants": {
            "ground_version_separate_from_state_revision": scenario["initial_pin"]["ground_version"] == scenario["source_final_pin"]["ground_version"] and scenario["initial_pin"]["state_revision"] < scenario["source_final_pin"]["state_revision"],
            "historical_snapshot_survives_later_source_state": scenario["snapshot_result_after_source_advanced"]["status"] == "query_determined",
            "intent_revision_mismatch_refused": scenario["same_receipt_against_new_intention"]["reason"] == "intention revision changed",
            "stale_current_measurement_refused": scenario["delayed_receipt_after_source_transition"]["reason"] == "source revision changed",
            "fresh_measurement_admitted": scenario["fresh_receipt"]["status"] == "query_determined",
            "changed_query_contract_refused": scenario["old_intention_receipt_against_revised_intention"]["reason"] == "intention revision changed",
            "unpredicted_value_is_model_mismatch": scenario["unpredicted_value"]["resolution"]["reason"] == MODEL_MISMATCH_REASON,
            "crash_does_not_repeat_committed_effect": not crash["retry_created_new_effect"] and crash["source_revision_after_crash"] == crash["source_revision_after_replay"],
            "event_receipt_chains_verify": scenario["path_event_chain_valid"],
        },
        "interpretation_limits": [
            "The source, transition, observers, intentions, and predicted outcomes are supplied finite fixture values; no external law or physical sensor is inferred.",
            "Ground version, source state revision, and Intention revision are separate identity dimensions.",
            "A historical snapshot can remain valid after the live source advances; a current-state intention requires an exact current source pin.",
            "A timeout, dispatch failure, receiver rejection, missing return, or evidence refusal is not a negative measurement or model-mismatch candidate.",
            "A model-mismatch proposal remains proposed until explicit supported validation and activation in the existing hypothesis-revision bridge.",
            "Crash recovery covers one single-writer local effect owner that atomically persists source state and its idempotent operation receipt; it is not distributed consensus or arbitrary external-effect exactly-once execution.",
            "Content digests detect inconsistency against supplied bytes; they do not authenticate identity, authority, freshness, or anti-rollback.",
            "The experiment models delayed delivery and a hard process stop at committed-before-publication; it does not implement a network transport or real asynchronous worker service.",
        ],
    }
    report["content_digest"] = digest("dcp003.report.v1", report)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--crash-after-commit", nargs=2, metavar=("STORE", "MARKER"))
    args = parser.parse_args()
    if args.crash_after_commit:
        _worker_crash_after_commit(Path(args.crash_after_commit[0]), Path(args.crash_after_commit[1]))
        return
    report = build_report()
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"content_digest": report["content_digest"], "invariants": report["invariants"], "crash_recovery": report["crash_recovery"]}, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
