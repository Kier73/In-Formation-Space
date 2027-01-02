r"""Capability Inheritance Protocol (`vl.capability-envelope.v1`) for In-Formation-Space.

Implements Milestone 5 — the complete developmental capability inheritance lifecycle
across peer repositories without opaque monolith dependence:

  (a) Discover & Ingest:
      Scan peer `capabilities/*.capability.json` manifests, verify exact 14-field
      `vl.capability-envelope.v1` schema, zero-float canonicalization, SHA-256
      envelope & artifact digests, independent verification evidence, and acyclic
      dependency DAGs (failing closed on any tamper or broken contract).
  (b) Contract-Guided Composition:
      Given a composite intention solvable by NO single peer alone, search the
      typed contract graph (`output_contract_i -> input_contract_{i+1}` with
      invariant preservation & dependency closure) and synthesize a new emergent
      capability with a deterministic executable artifact, combined dependencies,
      live verification evidence, and lineage provenance (`parent_capabilities`).
  (c) Cross-Repo Inheritance & Materialization:
      Install/export the synthesized capability, its composed & pinned stage
      artifacts, `inheritance-lock.json`, and an append-only hash-chained
      `provenance-ledger.jsonl` into a target repository (`Navigable-Compute-main`)
      where it is independently loadable and executable.
  (d) Challenge / Refinement Protocol:
      Accept peer improvement challenges or counterexamples, independently test
      and verify monotone invariant preservation + strict improvement, promoting
      verified upgrades (e.g. `1.0.0 -> 1.1.0`) while rejecting regressions or
      tampered candidates fail-closed.

Governing equations:
  envelope_sha256(E) = SHA256(canon(E without provenance.envelope_sha256))
  Compat(E_i, E_j) <=> C_out(E_i).schema = C_in(E_j).schema
                       /\ req(C_in(E_j)) <= prov(C_out(E_i))
                       /\ I_req(E_j) <= I_guar(E_1..E_i)
  AdmitUpgrade(E' | E) <=> Valid(E') /\ v(E') > v(E) /\ I(E) <= I(E')
                           /\ ZeroRegression(E', T_ref U T_cx)
                           /\ StrictImprovement(E' vs E)
"""
from __future__ import annotations

import hashlib
import importlib
import importlib.util
import json
import re
import subprocess
import sys
from collections import deque
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .peer_capabilities import (
    CERTIFIED_VERDICT_SCHEMA,
    PINNED_VL64_MICRO_PROOF_SHA256,
    PINNED_VL64_REVISION,
    PROOF_CANDIDATE_SCHEMA,
    STRUCTURED_CNF_SCHEMA,
    solve_structured_cnf_v1_0,
    solve_structured_cnf_v1_1,
    verify_proof_candidate_via_vl64,
)

CAPABILITY_ENVELOPE_SCHEMA = "vl.capability-envelope.v1"
INHERITANCE_LOCK_SCHEMA = "vl.inheritance-lock.v1"
PROVENANCE_LEDGER_SCHEMA = "vl.capability-provenance-entry.v1"
CHALLENGE_RECORD_SCHEMA = "vl.capability-challenge-outcome.v1"
ZERO_HASH = "0" * 64

REQUIRED_CAPABILITY_FIELDS: frozenset[str] = frozenset({
    "identity",
    "version",
    "source_repository",
    "source_revision",
    "intention",
    "input_contract",
    "output_contract",
    "invariants",
    "dependencies",
    "executable_artifacts",
    "verification_evidence",
    "resource_requirements",
    "compatibility",
    "provenance",
})
ALLOWED_TOP_LEVEL_KEYS: frozenset[str] = REQUIRED_CAPABILITY_FIELDS | {"schema"}

_IDENTITY_RE = re.compile(r"^[a-z][a-z0-9._-]{2,127}$")
_SEMVER_RE = re.compile(r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$")
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_CONSTRAINT_TOKEN_RE = re.compile(r"^(>=|<=|==|!=|>|<)(\d+\.\d+\.\d+)$")
_FIELD_TYPE_MAP: dict[str, tuple[type, ...]] = {
    "int": (int,),
    "str": (str,),
    "bool": (bool,),
    "list": (list,),
    "dict": (dict,),
    "any": (object,),
}
VALID_STRUCTURED_INVARIANT_OPS: frozenset[str] = frozenset({
    "eq",
    "ne",
    "lt",
    "le",
    "gt",
    "ge",
    "in",
    "contains",
    "non_empty",
    "type_is",
    "sha256_hex",
    "field_lt_field",
    "field_le_field",
    "field_eq_field",
    "field_gt_field",
    "field_ge_field",
})


def _strict_eq(a: Any, b: Any) -> bool:
    """Strict JSON value equality that never conflates bool with int (True != 1, False != 0)."""
    if type(a) is bool or type(b) is bool:
        return type(a) is type(b) and a == b
    if isinstance(a, Mapping) and isinstance(b, Mapping):
        if len(a) != len(b):
            return False
        return all(k in b and _strict_eq(v, b[k]) for k, v in a.items())
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_strict_eq(x, y) for x, y in zip(a, b))
    return type(a) is type(b) and a == b


def _extract_invariant_id(item: Any, index: int) -> str:
    """Validate a string or structured machine-checkable invariant and return its canonical ID."""
    if isinstance(item, str):
        if not item.strip():
            raise CapabilityProtocolError(f"invariants[{index}] must be a non-empty string")
        return item
    if isinstance(item, Mapping):
        if contains_float(item):
            raise CapabilityProtocolError(f"invariants[{index}] must not contain floats")
        inv_id: str | None = None
        for key in ("id", "name", "description", "expression"):
            val = item.get(key)
            if isinstance(val, str) and val.strip():
                inv_id = val.strip()
                break
        if inv_id is None:
            raise CapabilityProtocolError(
                f"invariants[{index}] object must include a non-empty 'id', 'name', 'description', or 'expression'"
            )
        if "op" in item:
            op = item["op"]
            if not isinstance(op, str) or op not in VALID_STRUCTURED_INVARIANT_OPS:
                raise CapabilityProtocolError(f"invariants[{index}].op {op!r} is unsupported")
            field = item.get("field")
            if not isinstance(field, str) or not field.strip():
                raise CapabilityProtocolError(f"invariants[{index}] with 'op' requires non-empty 'field'")
            if op.startswith("field_"):
                other_field = item.get("other_field")
                if not isinstance(other_field, str) or not other_field.strip():
                    raise CapabilityProtocolError(f"invariants[{index}] with {op!r} requires non-empty 'other_field'")
            elif op in ("eq", "ne", "contains"):
                if "value" not in item:
                    raise CapabilityProtocolError(f"invariants[{index}] with {op!r} requires 'value'")
            elif op in ("lt", "le", "gt", "ge"):
                if "value" not in item or type(item["value"]) is not int:
                    raise CapabilityProtocolError(f"invariants[{index}] with {op!r} requires integer 'value'")
            elif op == "in":
                if "value" not in item or not isinstance(item["value"], list) or not item["value"]:
                    raise CapabilityProtocolError(f"invariants[{index}] with 'in' requires non-empty list 'value'")
            elif op == "type_is":
                tname = item.get("value")
                if not isinstance(tname, str) or tname not in _FIELD_TYPE_MAP:
                    raise CapabilityProtocolError(
                        f"invariants[{index}] with 'type_is' requires 'value' in {sorted(_FIELD_TYPE_MAP)}"
                    )
        return inv_id
    raise CapabilityProtocolError(f"invariants[{index}] must be a non-empty string or structured invariant object")


def _invariant_names(invariants: Sequence[Any]) -> set[str]:
    """Return canonical string identifiers for string and structured invariant entries."""
    return {_extract_invariant_id(item, idx) for idx, item in enumerate(invariants)}


def _structured_invariant_map(invariants: Sequence[Any]) -> dict[str, dict[str, Any]]:
    """Map canonical invariant ID -> machine-checkable rule for structured invariants with 'op'."""
    out: dict[str, dict[str, Any]] = {}
    for idx, item in enumerate(invariants):
        if isinstance(item, Mapping) and "op" in item:
            iid = _extract_invariant_id(item, idx)
            out[iid] = {
                "op": item["op"],
                "field": item["field"],
                "other_field": item.get("other_field"),
                "has_value": "value" in item,
                "value": item.get("value"),
            }
    return out


def _matches_field_type(val: Any, type_name: str) -> bool:
    if type_name == "int":
        return type(val) is int
    if type_name == "bool":
        return type(val) is bool
    if type_name == "any":
        return True
    expected = _FIELD_TYPE_MAP.get(type_name)
    return expected is not None and isinstance(val, expected)


def _int_interval_of_rule(rule: Mapping[str, Any]) -> tuple[int | None, int | None] | None:
    """Return closed integer interval [lo, hi] (None = unbounded) for exact-int rules, else None."""
    op = rule.get("op")
    val = rule.get("value")
    if op == "eq" and type(val) is int:
        return (val, val)
    if op == "le" and type(val) is int:
        return (None, val)
    if op == "lt" and type(val) is int:
        return (None, val - 1)
    if op == "ge" and type(val) is int:
        return (val, None)
    if op == "gt" and type(val) is int:
        return (val + 1, None)
    return None


def _structured_invariant_entails(cand: Mapping[str, Any], base: Mapping[str, Any]) -> bool:
    """Return True iff every output satisfying `cand` is mathematically guaranteed to satisfy `base`.

    Fail-closed: returns False unless soundness is proven for the exact `(cand, base)` pair.
    Supports exact equality, closed integer-interval tightening (`lt`/`le`/`gt`/`ge`/`eq`),
    finite set-membership tightening (`in`/`eq`/`ne`), `sha256_hex` -> `non_empty`/`type_is(str)`,
    and strict integer field-comparison tightening (`field_lt_field` -> `field_le_field`, etc.).
    """
    if cand.get("field") != base.get("field"):
        return False
    if _strict_eq(cand, base):
        return True

    cop = cand.get("op")
    bop = base.get("op")
    cval = cand.get("value")
    bval = base.get("value")

    # 1. Exact integer interval inclusion: [Lc, Uc] <= [Lb, Ub] (and interval => ne / type_is(int|any))
    c_int = _int_interval_of_rule(cand)
    if c_int is not None:
        lc, uc = c_int
        b_int = _int_interval_of_rule(base)
        if b_int is not None:
            lb, ub = b_int
            lo_ok = lb is None or (lc is not None and lc >= lb)
            hi_ok = ub is None or (uc is not None and uc <= ub)
            return lo_ok and hi_ok
        if bop == "ne" and type(bval) is int:
            return (lc is not None and bval < lc) or (uc is not None and bval > uc)
        if bop == "type_is" and bval in ("int", "any"):
            return True

    # 2. Exact equality tightening
    if cop == "eq":
        if bop == "ne":
            return not _strict_eq(cval, bval)
        if bop == "in" and isinstance(bval, list):
            return any(_strict_eq(cval, opt) for opt in bval)
        if bop == "type_is" and isinstance(bval, str):
            return _matches_field_type(cval, bval)
        if bop == "non_empty":
            return bool(cval)
        if bop == "sha256_hex":
            return _is_hex64(cval)

    # 3. Finite membership set tightening
    if cop == "in" and isinstance(cval, list) and cval:
        if bop == "in" and isinstance(bval, list):
            return all(any(_strict_eq(item, opt) for opt in bval) for item in cval)
        if bop == "ne":
            return not any(_strict_eq(item, bval) for item in cval)
        if bop == "type_is" and isinstance(bval, str):
            return all(_matches_field_type(item, bval) for item in cval)
        if bop == "non_empty":
            return all(bool(item) for item in cval)
        if bop == "sha256_hex":
            return all(_is_hex64(item) for item in cval)
        b_int = _int_interval_of_rule(base)
        if b_int is not None and all(type(item) is int for item in cval):
            lb, ub = b_int
            return all(
                (lb is None or item >= lb) and (ub is None or item <= ub)
                for item in cval
            )

    # 4. Format / type tightening
    if cop == "sha256_hex" and bop in ("non_empty", "type_is"):
        return bop == "non_empty" or bval in ("str", "any")
    if cop == "type_is" and bop == "type_is" and bval == "any":
        return True

    # 5. Strict integer field-to-field comparison tightening
    return bool(
        cand.get("other_field") == base.get("other_field")
        and cand.get("other_field") is not None
        and (
            (cop == "field_lt_field" and bop == "field_le_field")
            or (cop == "field_gt_field" and bop == "field_ge_field")
        )
    )


class CapabilityProtocolError(ValueError):
    """Fail-closed validation, composition, or inheritance protocol error."""


def contains_float(value: Any) -> bool:
    """Return True iff any float appears anywhere inside a JSON-compatible tree."""
    if isinstance(value, float):
        return True
    if isinstance(value, Mapping):
        return any(contains_float(k) or contains_float(v) for k, v in value.items())
    if isinstance(value, (list, tuple)):
        return any(contains_float(item) for item in value)
    return False


def canonical_envelope_bytes(obj: Any) -> bytes:
    """Compact deterministic UTF-8 canonical JSON (matches cross-repo interop contract)."""
    if contains_float(obj):
        raise CapabilityProtocolError("floating-point values are forbidden in canonical capability envelopes")
    try:
        return json.dumps(
            obj,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise CapabilityProtocolError(f"object cannot be canonically serialized: {exc}") from exc


def canonical_sha256(obj: Any) -> str:
    """SHA-256 of canonical zero-float UTF-8 JSON bytes."""
    return hashlib.sha256(canonical_envelope_bytes(obj)).hexdigest()


def file_sha256(path: Path) -> tuple[str, int]:
    """Return (sha256_hex, size_bytes) with bounded-memory streaming."""
    digest = hashlib.sha256()
    size_bytes = 0
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
            size_bytes += len(chunk)
    return digest.hexdigest(), size_bytes


def _is_hex64(value: Any) -> bool:
    return isinstance(value, str) and _HEX64_RE.fullmatch(value) is not None


def _require_nonempty_str(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise CapabilityProtocolError(f"{field} must be a non-empty string")
    return value


def parse_semver(version: str) -> tuple[int, int, int]:
    """Parse strict `MAJOR.MINOR.PATCH` semantic version."""
    if not isinstance(version, str) or _SEMVER_RE.fullmatch(version) is None:
        raise CapabilityProtocolError(f"invalid semantic version: {version!r}")
    a, b, c = version.split(".")
    return int(a), int(b), int(c)


def satisfies_version_constraint(version: str, constraint: str) -> bool:
    """Evaluate a comma-separated semver constraint against `version`."""
    ver = parse_semver(version)
    if not isinstance(constraint, str) or not constraint.strip():
        raise CapabilityProtocolError(f"invalid version constraint: {constraint!r}")
    for raw_token in constraint.split(","):
        token = raw_token.strip()
        match = _CONSTRAINT_TOKEN_RE.fullmatch(token)
        if match is None:
            raise CapabilityProtocolError(f"unsupported constraint token: {token!r}")
        op, target_str = match.group(1), match.group(2)
        target = parse_semver(target_str)
        if op == ">=" and not (ver >= target):
            return False
        if op == "<=" and not (ver <= target):
            return False
        if op == "==" and ver != target:
            return False
        if op == "!=" and ver == target:
            return False
        if op == ">" and not (ver > target):
            return False
        if op == "<" and not (ver < target):
            return False
    return True


def _require_safe_relative_path(raw_path: Any, base_dir: Path, field: str) -> Path:
    text = _require_nonempty_str(raw_path, field)
    if "\\" in text or text.startswith("/") or ":" in text:
        raise CapabilityProtocolError(f"{field} must be a clean POSIX relative path: {text!r}")
    rel = Path(text)
    if rel.is_absolute() or ".." in rel.parts:
        raise CapabilityProtocolError(f"{field} must not escape root directory: {text!r}")
    resolved_base = base_dir.resolve()
    resolved_target = (resolved_base / rel).resolve()
    try:
        resolved_target.relative_to(resolved_base)
    except ValueError as exc:
        raise CapabilityProtocolError(f"{field} escapes root directory: {text!r}") from exc
    return resolved_target


def compute_envelope_sha256(envelope: Mapping[str, Any]) -> str:
    """Compute `provenance.envelope_sha256` excluding ONLY `provenance['envelope_sha256']`."""
    if not isinstance(envelope, Mapping):
        raise CapabilityProtocolError("envelope must be a JSON object")
    copied = dict(envelope)
    prov = copied.get("provenance")
    if isinstance(prov, Mapping):
        prov_copy = dict(prov)
        prov_copy.pop("envelope_sha256", None)
        copied["provenance"] = prov_copy
    return canonical_sha256(copied)


def seal_capability_envelope(envelope: Mapping[str, Any]) -> dict[str, Any]:
    """Return a deep-copied envelope with exact canonical `provenance.envelope_sha256`."""
    doc = json.loads(canonical_envelope_bytes(dict(envelope)).decode("utf-8"))
    if not isinstance(doc.get("provenance"), dict):
        raise CapabilityProtocolError("provenance must be an object before sealing")
    doc["provenance"].pop("envelope_sha256", None)
    doc["provenance"]["envelope_sha256"] = compute_envelope_sha256(doc)
    return doc


def write_canonical_json_lf(path: Path, doc: Mapping[str, Any]) -> None:
    """Write deterministic formatted JSON with strict LF line endings."""
    if contains_float(doc):
        raise CapabilityProtocolError("cannot write float values into canonical capability JSON")
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(doc, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n"
    path.write_bytes(text.encode("utf-8"))


def _validate_intention(value: Any) -> None:
    """Accept legacy text intentions and the structured intention object used by peer envelopes."""
    if isinstance(value, str):
        _require_nonempty_str(value, "intention")
        return
    if not isinstance(value, Mapping):
        raise CapabilityProtocolError("intention must be a non-empty string or structured object")
    _require_nonempty_str(value.get("domain"), "intention.domain")
    _require_nonempty_str(value.get("goal"), "intention.goal")
    for key in ("operations", "tags"):
        items = value.get(key)
        if not isinstance(items, list) or any(not isinstance(item, str) or not item for item in items):
            raise CapabilityProtocolError(f"intention.{key} must be a list of non-empty strings")


def _validate_artifact_entrypoint(artifact: Mapping[str, Any], index: int) -> None:
    """Validate string entrypoints and explicit argv-style CLI entrypoints."""
    entrypoint = artifact.get("entrypoint")
    kind = artifact.get("kind")
    if kind == "cli_command":
        if not isinstance(entrypoint, list) or not entrypoint or any(
            not isinstance(token, str) or not token for token in entrypoint
        ):
            raise CapabilityProtocolError(
                f"executable_artifacts[{index}].entrypoint must be a non-empty argv string list for cli_command"
            )
        return
    _require_nonempty_str(entrypoint, f"executable_artifacts[{index}].entrypoint")


def _reject_float_wire_types(value: Any, label: str, path: str = "$") -> None:
    """Reject JSON-Schema number/float declarations at the wire boundary."""
    if isinstance(value, Mapping):
        raw_type = value.get("type")
        if raw_type == "number" or (
            isinstance(raw_type, list) and "number" in raw_type
        ):
            raise CapabilityProtocolError(
                f"{label} declares floating-point wire type at {path}"
            )
        wire_format = value.get("format")
        if isinstance(wire_format, str) and wire_format in {"float", "double"}:
            raise CapabilityProtocolError(
                f"{label} declares floating-point wire format at {path}"
            )
        for key, child in value.items():
            _reject_float_wire_types(child, label, f"{path}.{key}")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            _reject_float_wire_types(child, label, f"{path}[{index}]")


def _validate_contract(contract: Any, *, field_key: str, label: str) -> None:
    _reject_float_wire_types(contract, label)
    if not isinstance(contract, Mapping):
        raise CapabilityProtocolError(f"{label} must be an object")
    _require_nonempty_str(contract.get("schema"), f"{label}.schema")
    _require_nonempty_str(contract.get("media_type"), f"{label}.media_type")
    fields = contract.get(field_key)
    if not isinstance(fields, list) or any(not isinstance(f, str) or not f for f in fields):
        raise CapabilityProtocolError(f"{label}.{field_key} must be a list of strings")
    field_types = contract.get("field_types")
    if not isinstance(field_types, Mapping):
        raise CapabilityProtocolError(f"{label}.field_types must be an object")
    for fname, ftype in field_types.items():
        if not isinstance(fname, str) or not fname:
            raise CapabilityProtocolError(f"{label}.field_types keys must be non-empty strings")
        if not isinstance(ftype, str) or ftype not in _FIELD_TYPE_MAP:
            raise CapabilityProtocolError(f"{label}.field_types[{fname!r}] has unsupported type {ftype!r}")
    for fname in fields:
        if fname not in field_types:
            raise CapabilityProtocolError(f"{label}.field_types[{fname!r}] is missing")
    inv_key = "required_invariants" if label == "input_contract" else "guaranteed_invariants"
    invs = contract.get(inv_key)
    if not isinstance(invs, list) or any(not isinstance(item, str) or not item for item in invs):
        raise CapabilityProtocolError(f"{label}.{inv_key} must be a list of strings")


def _validate_resource_requirements(resources: Mapping[str, Any]) -> None:
    """Validate either the IFS resource profile or the native Virtual Layer byte/time profile."""
    if "max_memory_mb" in resources or "max_time_ms" in resources:
        for int_field in ("max_memory_mb", "max_time_ms"):
            val = resources.get(int_field)
            if type(val) is not int or val <= 0:
                raise CapabilityProtocolError(f"resource_requirements.{int_field} must be a positive int")
        if type(resources.get("network_required")) is not bool:
            raise CapabilityProtocolError("resource_requirements.network_required must be bool")
        ext_pkgs = resources.get("external_packages")
        if not isinstance(ext_pkgs, list) or any(not isinstance(p, str) for p in ext_pkgs):
            raise CapabilityProtocolError("resource_requirements.external_packages must be a list of strings")
        exact_memory = resources.get("max_memory_bytes")
        if exact_memory is not None and (type(exact_memory) is not int or exact_memory <= 0):
            raise CapabilityProtocolError("resource_requirements.max_memory_bytes must be a positive int when supplied")
        transferred = resources.get("max_bytes_transferred")
        if transferred is not None and (type(transferred) is not int or transferred <= 0):
            raise CapabilityProtocolError("resource_requirements.max_bytes_transferred must be a positive int when supplied")
        return

    memory_bytes = resources.get("max_memory_bytes")
    wall_seconds = resources.get("max_wall_seconds")
    if type(memory_bytes) is not int or memory_bytes <= 0:
        raise CapabilityProtocolError("resource_requirements.max_memory_bytes must be a positive int")
    if type(wall_seconds) is not int or wall_seconds <= 0:
        raise CapabilityProtocolError("resource_requirements.max_wall_seconds must be a positive int")
    network_policy = resources.get("network_policy")
    if not isinstance(network_policy, str) or network_policy not in {"none", "loopback_only", "allowlisted_http_range", "allowlisted_https_range"}:
        raise CapabilityProtocolError("resource_requirements.network_policy is unsupported")
    transferred = resources.get("max_bytes_transferred")
    if transferred is not None and (type(transferred) is not int or transferred <= 0):
        raise CapabilityProtocolError("resource_requirements.max_bytes_transferred must be a positive int when supplied")
    for flag in ("deterministic", "requires_native_rust"):
        if flag in resources and type(resources[flag]) is not bool:
            raise CapabilityProtocolError(f"resource_requirements.{flag} must be bool")


def _normalized_resource_requirements(resources: Mapping[str, Any]) -> dict[str, Any]:
    """Return conservative common limits without weakening the source's declared bounds."""
    _validate_resource_requirements(resources)
    if "max_memory_mb" in resources:
        return {
            "max_memory_bytes": int(resources.get("max_memory_bytes", int(resources["max_memory_mb"]) * 1024 * 1024)),
            "max_time_ms": int(resources["max_time_ms"]),
            "network_required": bool(resources["network_required"]),
            "external_packages": list(resources["external_packages"]),
            "max_bytes_transferred": resources.get("max_bytes_transferred"),
        }
    return {
        "max_memory_bytes": int(resources["max_memory_bytes"]),
        "max_time_ms": int(resources["max_wall_seconds"]) * 1000,
        "network_required": resources["network_policy"] != "none",
        "external_packages": [],
        "max_bytes_transferred": resources.get("max_bytes_transferred"),
    }


def _envelope_lineage_kind(envelope: Mapping[str, Any]) -> str:
    """Read explicit IFS lineage or conservatively infer the native VL parent relation."""
    provenance = envelope["provenance"]
    explicit = provenance.get("lineage_kind")
    if isinstance(explicit, str) and explicit:
        return explicit
    return "composed_emergent" if provenance.get("parent_capabilities") else "atomic_peer"


def validate_capability_envelope(
    envelope: Mapping[str, Any],
    *,
    artifact_root: Path | None = None,
    require_verified_evidence: bool = True,
) -> dict[str, Any]:
    """Fail-closed validation of all 14 fields + `schema` of `vl.capability-envelope.v1`."""
    if not isinstance(envelope, Mapping):
        raise CapabilityProtocolError("capability envelope must be an object")
    if contains_float(envelope):
        raise CapabilityProtocolError("capability envelope must not contain floats")

    keys = set(envelope.keys())
    missing = ALLOWED_TOP_LEVEL_KEYS - keys
    extra = keys - ALLOWED_TOP_LEVEL_KEYS
    if missing:
        raise CapabilityProtocolError(f"missing required top-level fields: {sorted(missing)}")
    if extra:
        raise CapabilityProtocolError(f"unexpected top-level fields: {sorted(extra)}")
    if envelope["schema"] != CAPABILITY_ENVELOPE_SCHEMA:
        raise CapabilityProtocolError(f"unsupported schema: {envelope['schema']!r}")

    identity = _require_nonempty_str(envelope["identity"], "identity")
    if _IDENTITY_RE.fullmatch(identity) is None:
        raise CapabilityProtocolError(f"invalid capability identity: {identity!r}")
    parse_semver(envelope["version"])
    _require_nonempty_str(envelope["source_repository"], "source_repository")
    _require_nonempty_str(envelope["source_revision"], "source_revision")
    _validate_intention(envelope["intention"])

    _validate_contract(envelope["input_contract"], field_key="required_fields", label="input_contract")
    _validate_contract(envelope["output_contract"], field_key="provided_fields", label="output_contract")

    invariants = envelope["invariants"]
    if not isinstance(invariants, list) or not invariants:
        raise CapabilityProtocolError("invariants must be a non-empty list of strings or structured invariant objects")
    inv_ids = [_extract_invariant_id(item, idx) for idx, item in enumerate(invariants)]
    if len(set(inv_ids)) != len(inv_ids):
        raise CapabilityProtocolError("invariants must not contain duplicates")

    dependencies = envelope["dependencies"]
    if not isinstance(dependencies, list):
        raise CapabilityProtocolError("dependencies must be a list")
    for idx, dep in enumerate(dependencies):
        if not isinstance(dep, Mapping):
            raise CapabilityProtocolError(f"dependencies[{idx}] must be an object")
        dep_id = _require_nonempty_str(dep.get("identity"), f"dependencies[{idx}].identity")
        if _IDENTITY_RE.fullmatch(dep_id) is None:
            raise CapabilityProtocolError(f"invalid dependency identity: {dep_id!r}")
        satisfies_version_constraint("1.0.0", dep.get("version_constraint", ""))
        if "source_repository" in dep and dep["source_repository"] is not None:
            _require_nonempty_str(dep.get("source_repository"), f"dependencies[{idx}].source_repository")
        dep_sha = dep.get("envelope_sha256")
        if dep_sha is not None and not _is_hex64(dep_sha):
            raise CapabilityProtocolError(f"dependencies[{idx}].envelope_sha256 must be 64-char hex or null")

    artifacts = envelope["executable_artifacts"]
    if not isinstance(artifacts, list) or not artifacts:
        raise CapabilityProtocolError("executable_artifacts must be a non-empty list")
    seen_ids: set[str] = set()
    for idx, art in enumerate(artifacts):
        if not isinstance(art, Mapping):
            raise CapabilityProtocolError(f"executable_artifacts[{idx}] must be an object")
        if "artifact_id" in art:
            aid = _require_nonempty_str(art.get("artifact_id"), f"executable_artifacts[{idx}].artifact_id")
            if aid in seen_ids:
                raise CapabilityProtocolError(f"duplicate artifact_id: {aid!r}")
            seen_ids.add(aid)
        _require_nonempty_str(art.get("kind"), f"executable_artifacts[{idx}].kind")
        _validate_artifact_entrypoint(art, idx)
        expected_sha = art.get("sha256")
        if not _is_hex64(expected_sha):
            raise CapabilityProtocolError(f"executable_artifacts[{idx}].sha256 must be 64-char hex")
        size_bytes = art.get("size_bytes")
        if size_bytes is not None and (type(size_bytes) is not int or size_bytes <= 0):
            raise CapabilityProtocolError(f"executable_artifacts[{idx}].size_bytes must be a positive int")
        rel_path = _require_nonempty_str(art.get("path"), f"executable_artifacts[{idx}].path")
        if "\\" in rel_path or rel_path.startswith("/") or ".." in Path(rel_path).parts or ":" in rel_path:
            raise CapabilityProtocolError(f"unsafe artifact path: {rel_path!r}")
        if artifact_root is not None:
            resolved = _require_safe_relative_path(rel_path, artifact_root, f"executable_artifacts[{idx}].path")
            if not resolved.is_file():
                raise CapabilityProtocolError(f"artifact file missing: {rel_path}")
            actual_sha, actual_size = file_sha256(resolved)
            if (size_bytes is not None and actual_size != size_bytes) or actual_sha != expected_sha:
                raise CapabilityProtocolError(
                    f"artifact digest/size mismatch for {rel_path}: "
                    f"expected ({expected_sha}, {size_bytes}), got ({actual_sha}, {actual_size})"
                )

    evidence = envelope["verification_evidence"]
    if not isinstance(evidence, Mapping):
        raise CapabilityProtocolError("verification_evidence must be an object")
    status = _require_nonempty_str(evidence.get("status"), "verification_evidence.status")
    if "verifier" in evidence or "evidence_digest" in evidence or "passed" not in evidence:
        # Native IFS evidence dialect, including incomplete legacy IFS receipts.
        if require_verified_evidence and status.upper() != "VERIFIED":
            raise CapabilityProtocolError(f"verification_evidence.status must denote VERIFIED, got {status!r}")
        if require_verified_evidence:
            _require_nonempty_str(evidence.get("verifier"), "verification_evidence.verifier")
            if not _is_hex64(evidence.get("evidence_digest")):
                raise CapabilityProtocolError("verification_evidence.evidence_digest must be 64-char hex")
            checks_passed = evidence.get("checks_passed")
            if type(checks_passed) is not int or checks_passed < 1:
                raise CapabilityProtocolError("verification_evidence.checks_passed must be >= 1")
            vectors = evidence.get("test_vectors")
            if not isinstance(vectors, list) or not vectors:
                raise CapabilityProtocolError("verification_evidence.test_vectors must be a non-empty list")
        else:
            verifier = evidence.get("verifier")
            if verifier is not None and (not isinstance(verifier, str) or not verifier.strip()):
                raise CapabilityProtocolError("verification_evidence.verifier must be a non-empty string when supplied")
            evidence_digest = evidence.get("evidence_digest")
            if evidence_digest is not None and not _is_hex64(evidence_digest):
                raise CapabilityProtocolError("verification_evidence.evidence_digest must be 64-char hex when supplied")
            checks_passed = evidence.get("checks_passed")
            if checks_passed is not None and (type(checks_passed) is not int or checks_passed < 0):
                raise CapabilityProtocolError("verification_evidence.checks_passed must be a non-negative int when supplied")
            vectors = evidence.get("test_vectors")
            if vectors is not None and not isinstance(vectors, list):
                raise CapabilityProtocolError("verification_evidence.test_vectors must be a list when supplied")
    else:
        # Native Virtual Layer evidence is a CI suite result, not an IFS verifier
        # receipt. Validate its own claims without fabricating verifier fields.
        passed = evidence.get("passed")
        failed_count = evidence.get("failed_count")
        protocol = evidence.get("protocol")
        suite = evidence.get("suite")
        if require_verified_evidence:
            if status.lower() != "verified" or passed is not True:
                raise CapabilityProtocolError("native verification evidence must have status=verified and passed=true")
            if type(failed_count) is not int or failed_count != 0:
                raise CapabilityProtocolError("native verification evidence failed_count must be exactly zero")
            _require_nonempty_str(protocol, "verification_evidence.protocol")
            _require_nonempty_str(suite, "verification_evidence.suite")
        else:
            if passed is not None and type(passed) is not bool:
                raise CapabilityProtocolError("verification_evidence.passed must be bool when supplied")
            if failed_count is not None and (type(failed_count) is not int or failed_count < 0):
                raise CapabilityProtocolError("verification_evidence.failed_count must be a non-negative int when supplied")
            for key in ("protocol", "suite"):
                value = evidence.get(key)
                if value is not None and (not isinstance(value, str) or not value.strip()):
                    raise CapabilityProtocolError(f"verification_evidence.{key} must be non-empty when supplied")

    resources = envelope["resource_requirements"]
    if not isinstance(resources, Mapping):
        raise CapabilityProtocolError("resource_requirements must be an object")
    _validate_resource_requirements(resources)

    compat = envelope["compatibility"]
    if not isinstance(compat, Mapping):
        raise CapabilityProtocolError("compatibility must be an object")
    platforms = compat.get("platforms")
    if not isinstance(platforms, list) or not platforms or any(not isinstance(p, str) or not p for p in platforms):
        raise CapabilityProtocolError("compatibility.platforms must be a non-empty list of strings")
    if "python_min" in compat:
        _require_nonempty_str(compat.get("python_min"), "compatibility.python_min")
        if type(compat.get("zero_float_wire")) is not bool:
            raise CapabilityProtocolError("compatibility.zero_float_wire must be bool")
        if compat.get("protocol_version") != CAPABILITY_ENVELOPE_SCHEMA:
            raise CapabilityProtocolError("compatibility.protocol_version must match vl.capability-envelope.v1")
    else:
        _require_nonempty_str(compat.get("python"), "compatibility.python")
        if compat.get("envelope_schema") != CAPABILITY_ENVELOPE_SCHEMA:
            raise CapabilityProtocolError("compatibility.envelope_schema must match vl.capability-envelope.v1")
        # Zero-float is independently enforced above by contains_float and by
        # the input/output contract wire-type validators.

    prov = envelope["provenance"]
    if not isinstance(prov, Mapping):
        raise CapabilityProtocolError("provenance must be an object")
    if "created_by" in prov or "lineage_kind" in prov:
        _require_nonempty_str(prov.get("created_by"), "provenance.created_by")
        lineage_kind = _require_nonempty_str(prov.get("lineage_kind"), "provenance.lineage_kind")
        if lineage_kind not in {"atomic_peer", "composed_emergent", "refined_challenge_upgrade"}:
            raise CapabilityProtocolError(f"unsupported provenance.lineage_kind: {lineage_kind!r}")
        parents = prov.get("parent_capabilities")
        if not isinstance(parents, list):
            raise CapabilityProtocolError("provenance.parent_capabilities must be a list")
        for idx, parent in enumerate(parents):
            if not isinstance(parent, Mapping):
                raise CapabilityProtocolError(f"provenance.parent_capabilities[{idx}] must be an object")
            _require_nonempty_str(parent.get("identity"), f"parent_capabilities[{idx}].identity")
            parse_semver(parent.get("version", ""))
            _require_nonempty_str(parent.get("source_repository"), f"parent_capabilities[{idx}].source_repository")
            _require_nonempty_str(parent.get("source_revision"), f"parent_capabilities[{idx}].source_revision")
            if not _is_hex64(parent.get("envelope_sha256")):
                raise CapabilityProtocolError(f"parent_capabilities[{idx}].envelope_sha256 must be 64-char hex")
    else:
        _require_nonempty_str(prov.get("author"), "provenance.author")
        _require_nonempty_str(prov.get("producer"), "provenance.producer")
        created_at = _require_nonempty_str(prov.get("created_at"), "provenance.created_at")
        if not created_at.endswith("Z") or "T" not in created_at:
            raise CapabilityProtocolError("provenance.created_at must be an ISO-8601 UTC timestamp")
        if prov.get("digest_algorithm") != "sha256":
            raise CapabilityProtocolError("provenance.digest_algorithm must be sha256")
        parents = prov.get("parent_capabilities", [])
        if not isinstance(parents, list) or any(not isinstance(parent, str) or not parent.strip() for parent in parents):
            raise CapabilityProtocolError("native provenance.parent_capabilities must be a list of non-empty identities")
    supersedes = prov.get("supersedes")
    if supersedes is not None and not _is_hex64(supersedes):
        raise CapabilityProtocolError("provenance.supersedes must be null or 64-char hex")
    claimed_digest = prov.get("envelope_sha256")
    if not _is_hex64(claimed_digest):
        raise CapabilityProtocolError("provenance.envelope_sha256 must be 64-char hex")
    expected_digest = compute_envelope_sha256(envelope)
    if claimed_digest != expected_digest:
        raise CapabilityProtocolError(
            f"provenance.envelope_sha256 mismatch: expected {expected_digest}, got {claimed_digest}"
        )

    return dict(envelope)


def validate_dependency_dag(
    envelopes: Mapping[str, Mapping[str, Any]],
    *,
    allow_missing_dependencies: bool = False,
    unresolved_dependencies: list[dict[str, str]] | None = None,
) -> list[str]:
    """Topologically order capabilities; optionally retain unresolved edges for observation."""
    visiting: set[str] = set()
    visited: set[str] = set()
    order: list[str] = []

    def dfs(cid: str) -> None:
        if cid in visiting:
            raise CapabilityProtocolError(f"dependency cycle detected involving {cid!r}")
        if cid in visited:
            return
        visiting.add(cid)
        env = envelopes[cid]
        for dep in env["dependencies"]:
            dep_id = dep["identity"]
            if dep_id not in envelopes:
                if dep.get("optional", False):
                    continue
                if allow_missing_dependencies:
                    if unresolved_dependencies is not None:
                        unresolved_dependencies.append({"capability": cid, "dependency": dep_id})
                    continue
                raise CapabilityProtocolError(f"missing dependency {dep_id!r} required by {cid!r}")
            dep_env = envelopes[dep_id]
            if not satisfies_version_constraint(dep_env["version"], dep["version_constraint"]):
                raise CapabilityProtocolError(
                    f"dependency {dep_id!r} version {dep_env['version']} violates "
                    f"{dep['version_constraint']!r} required by {cid!r}"
                )
            dep_sha = dep.get("envelope_sha256")
            if dep_sha is not None and dep_env["provenance"]["envelope_sha256"] != dep_sha:
                raise CapabilityProtocolError(f"dependency {dep_id!r} digest pin mismatch in {cid!r}")
            dfs(dep_id)
        visiting.remove(cid)
        visited.add(cid)
        order.append(cid)

    for cid in sorted(envelopes):
        dfs(cid)
    return order


def verify_payload_against_contract(
    payload: Any,
    contract: Mapping[str, Any],
    *,
    is_output: bool,
    enforce_zero_float: bool = True,
) -> None:
    """Validate a payload dictionary against a capability input or output contract."""
    if not isinstance(payload, Mapping):
        raise CapabilityProtocolError("payload must be a JSON object")
    if enforce_zero_float and contains_float(payload):
        raise CapabilityProtocolError("payload violates zero_float invariant")
    expected_schema = contract["schema"]
    is_synthetic_schema = (
        expected_schema == "vl.contract.v1"
        or expected_schema.startswith("vl.derived-json-object.v1:")
    )
    if not is_synthetic_schema and payload.get("schema") != expected_schema:
        raise CapabilityProtocolError(
            f"payload schema mismatch: expected {expected_schema!r}, got {payload.get('schema')!r}"
        )
    field_key = "provided_fields" if is_output else "required_fields"
    field_types = contract["field_types"]
    for fname in contract[field_key]:
        if fname not in payload:
            raise CapabilityProtocolError(f"payload missing contract field {fname!r}")
        val = payload[fname]
        expected_type = field_types[fname]
        if expected_type == "int":
            if type(val) is not int:
                raise CapabilityProtocolError(f"field {fname!r} must be int, got {type(val).__name__}")
        elif expected_type == "bool":
            if type(val) is not bool:
                raise CapabilityProtocolError(f"field {fname!r} must be bool, got {type(val).__name__}")
        elif expected_type != "any" and not isinstance(val, _FIELD_TYPE_MAP[expected_type]):
            raise CapabilityProtocolError(
                f"field {fname!r} must be {expected_type}, got {type(val).__name__}"
            )


@dataclass(frozen=True)
class PeerCapabilityRecord:
    """Ingested and independently verified peer capability bound to its repository root."""

    envelope: dict[str, Any]
    envelope_path: Path
    repo_root: Path

    @property
    def identity(self) -> str:
        return self.envelope["identity"]

    @property
    def version(self) -> str:
        return self.envelope["version"]

    @property
    def envelope_sha256(self) -> str:
        return self.envelope["provenance"]["envelope_sha256"]


@dataclass(frozen=True)
class CompositionPlan:
    """Verified multi-peer contract-guided composition plan."""

    target_intention: str
    input_schema: str
    output_schema: str
    required_invariants: tuple[str, ...]
    single_peer_capable: bool
    stages: tuple[PeerCapabilityRecord, ...]
    preserved_invariants: tuple[str, ...]


@dataclass(frozen=True)
class MaterializedPackage:
    """Result of cross-repo materialization into a target repository."""

    identity: str
    version: str
    install_dir: Path
    envelope_path: Path
    lock_path: Path
    ledger_path: Path
    envelope_sha256: str
    lock_sha256: str
    ledger_head: str
    pinned_file_count: int


@dataclass(frozen=True)
class CapabilityChallenge:
    """Peer-submitted challenge or improvement candidate against an existing capability."""

    challenger_repository: str
    challenger_revision: str
    target_identity: str
    base_version: str
    proposed_envelope: dict[str, Any]
    proposed_artifact_root: Path
    counterexample_inputs: tuple[dict[str, Any], ...]
    claimed_improvements: tuple[str, ...]


@dataclass(frozen=True)
class ChallengeOutcome:
    """Fail-closed evaluation verdict for a peer capability challenge."""

    accepted: bool
    target_identity: str
    base_version: str
    proposed_version: str | None
    rejection_reason: str | None
    detail: str
    promoted_envelope: dict[str, Any] | None
    metrics: dict[str, Any]
    challenge_digest: str


def _contracts_compose(
    prev_out: Mapping[str, Any],
    next_in: Mapping[str, Any],
    guaranteed_invariants: set[str],
) -> tuple[bool, str]:
    """Check exact typed contract and invariant compatibility `prev_out -> next_in`."""
    if prev_out["schema"] != next_in["schema"]:
        return False, f"schema mismatch ({prev_out['schema']} != {next_in['schema']})"
    if prev_out["media_type"] != next_in["media_type"]:
        return False, f"media_type mismatch ({prev_out['media_type']} != {next_in['media_type']})"
    provided = set(prev_out["provided_fields"])
    required = set(next_in["required_fields"])
    missing = required - provided
    if missing:
        return False, f"missing required fields: {sorted(missing)}"
    prev_types = prev_out["field_types"]
    next_types = next_in["field_types"]
    for fname in sorted(required):
        t_out = prev_types.get(fname)
        t_in = next_types.get(fname)
        if t_in != "any" and t_out != t_in:
            return False, f"field {fname!r} type mismatch ({t_out} -> {t_in})"
    req_invs = set(next_in["required_invariants"])
    # A zero-input, zero-invariant contract is valid, but it does not establish
    # a provider/consumer relationship by itself. Avoid the empty-subset trap.
    if not required and not req_invs:
        return False, "no required fields or invariants establish a handoff"
    missing_invs = req_invs - guaranteed_invariants
    if missing_invs:
        return False, f"missing required invariants: {sorted(missing_invs)}"
    return True, "ok"


def _add_artifact_pythonpaths(primary: Mapping[str, Any], base_root: Path) -> None:
    """Safely register declared artifact pythonpaths (plus repo root / python / src) on sys.path."""
    candidates: list[Path] = []
    raw_pp = primary.get("pythonpath")
    if isinstance(raw_pp, list):
        for entry in raw_pp:
            if entry == ".":
                candidates.append(base_root.resolve())
            elif isinstance(entry, str) and entry.strip():
                candidates.append(_require_safe_relative_path(entry, base_root, "artifact.pythonpath"))
    for fallback in (base_root / "python", base_root / "src", base_root):
        if fallback.is_dir():
            candidates.append(fallback.resolve())
    for cand in candidates:
        s = str(cand)
        if s not in sys.path:
            sys.path.insert(0, s)


def _load_stage_callable(record: PeerCapabilityRecord) -> Callable[[dict[str, Any]], dict[str, Any]]:
    """Verify primary artifact SHA-256 on disk and return its executable Python callable."""
    primary = record.envelope["executable_artifacts"][0]
    art_path = _require_safe_relative_path(primary["path"], record.repo_root, "artifact.path")
    actual_sha, actual_size = file_sha256(art_path)
    if actual_sha != primary["sha256"]:
        raise CapabilityProtocolError(f"artifact SHA-256 mismatch before call: {art_path}")
    if primary.get("size_bytes") is not None and actual_size != primary["size_bytes"]:
        raise CapabilityProtocolError(f"artifact size mismatch before call: {art_path}")

    entrypoint = primary["entrypoint"]
    if ":" in entrypoint:
        module_name, func_name = entrypoint.split(":", 1)
        _add_artifact_pythonpaths(primary, record.repo_root)
        mod = importlib.import_module(module_name)
    else:
        func_name = entrypoint
        mod_name = f"_ifs_peer_stage_{actual_sha[:16]}"
        spec = importlib.util.spec_from_file_location(mod_name, str(art_path))
        if spec is None or spec.loader is None:
            raise CapabilityProtocolError(f"failed to load stage module: {art_path}")
        mod = importlib.util.module_from_spec(spec)
        sys.modules[mod_name] = mod
        spec.loader.exec_module(mod)
    fn = getattr(mod, func_name, None)
    if not callable(fn):
        raise CapabilityProtocolError(f"entrypoint {entrypoint!r} is not callable")
    return fn


def _execute_envelope_directly(
    envelope: Mapping[str, Any],
    artifact_root: Path,
    payload: Mapping[str, Any],
) -> dict[str, Any]:
    """Validate artifact SHA-256, invoke primary entrypoint, and check contracts/invariants."""
    zero_float = "zero_float" in _invariant_names(envelope["invariants"]) or bool(envelope["compatibility"].get("zero_float_wire"))
    verify_payload_against_contract(payload, envelope["input_contract"], is_output=False, enforce_zero_float=zero_float)
    primary = envelope["executable_artifacts"][0]
    art_path = _require_safe_relative_path(primary["path"], artifact_root, "artifact.path")
    actual_sha, actual_size = file_sha256(art_path)
    if actual_sha != primary["sha256"]:
        raise CapabilityProtocolError(f"artifact tampered before execution: {art_path}")
    if primary.get("size_bytes") is not None and actual_size != primary["size_bytes"]:
        raise CapabilityProtocolError(f"artifact size mismatch before execution: {art_path}")

    entrypoint = primary["entrypoint"]
    if ":" in entrypoint:
        mod_name, func_name = entrypoint.split(":", 1)
        _add_artifact_pythonpaths(primary, artifact_root)
        mod = importlib.import_module(mod_name)
    else:
        func_name = entrypoint
        mod_name = f"_ifs_exec_{actual_sha[:16]}"
        spec = importlib.util.spec_from_file_location(mod_name, str(art_path))
        if spec is None or spec.loader is None:
            raise CapabilityProtocolError(f"cannot load artifact {art_path}")
        mod = importlib.util.module_from_spec(spec)
        sys.modules[mod_name] = mod
        spec.loader.exec_module(mod)
    fn = getattr(mod, func_name, None)
    if not callable(fn):
        raise CapabilityProtocolError(f"entrypoint {entrypoint!r} not callable")
    out = fn(dict(payload))
    verify_payload_against_contract(out, envelope["output_contract"], is_output=True, enforce_zero_float=zero_float)
    _check_runtime_invariants(envelope, out)
    return dict(out)


def _resolve_dotted_field(payload: Mapping[str, Any], field_path: str) -> tuple[bool, Any]:
    cur: Any = payload
    for part in field_path.split("."):
        if isinstance(cur, Mapping) and part in cur:
            cur = cur[part]
        else:
            return False, None
    return True, cur


def _check_structured_invariant(inv: Mapping[str, Any], output: Mapping[str, Any]) -> None:
    op = inv.get("op")
    if op is None:
        return
    if not isinstance(op, str) or op not in VALID_STRUCTURED_INVARIANT_OPS:
        raise CapabilityProtocolError(f"runtime structured invariant has unsupported op {op!r}")
    field = inv.get("field")
    if not isinstance(field, str) or not field.strip():
        raise CapabilityProtocolError("runtime structured invariant missing 'field'")
    found, val = _resolve_dotted_field(output, field)
    if not found:
        raise CapabilityProtocolError(f"runtime structured invariant missing field {field!r}")
    if op == "eq":
        if "value" not in inv:
            raise CapabilityProtocolError(f"runtime structured invariant 'eq' on {field!r} missing 'value'")
        if not _strict_eq(val, inv["value"]):
            raise CapabilityProtocolError(f"runtime invariant violated: {field} == {inv['value']!r}")
    elif op == "ne":
        if "value" not in inv:
            raise CapabilityProtocolError(f"runtime structured invariant 'ne' on {field!r} missing 'value'")
        if _strict_eq(val, inv["value"]):
            raise CapabilityProtocolError(f"runtime invariant violated: {field} != {inv['value']!r}")
    elif op in ("lt", "le", "gt", "ge"):
        if "value" not in inv or type(inv["value"]) is not int:
            raise CapabilityProtocolError(f"runtime structured invariant {op!r} on {field!r} requires int 'value'")
        bound = inv["value"]
        ok = type(val) is int and (
            (op == "lt" and val < bound)
            or (op == "le" and val <= bound)
            or (op == "gt" and val > bound)
            or (op == "ge" and val >= bound)
        )
        if not ok:
            raise CapabilityProtocolError(f"runtime invariant violated: {field} {op} {bound!r}")
    elif op == "in":
        opts = inv.get("value")
        if not isinstance(opts, list) or not opts:
            raise CapabilityProtocolError(f"runtime structured invariant 'in' on {field!r} requires non-empty list 'value'")
        if not any(_strict_eq(val, opt) for opt in opts):
            raise CapabilityProtocolError(f"runtime invariant violated: {field} in {opts!r}")
    elif op == "contains":
        if "value" not in inv:
            raise CapabilityProtocolError(f"runtime structured invariant 'contains' on {field!r} missing 'value'")
        needle = inv["value"]
        if isinstance(val, list):
            if not any(_strict_eq(el, needle) for el in val):
                raise CapabilityProtocolError(f"runtime invariant violated: {field} contains {needle!r}")
        elif isinstance(val, Mapping):
            if needle not in val:
                raise CapabilityProtocolError(f"runtime invariant violated: {field} contains key {needle!r}")
        elif isinstance(val, str):
            if not isinstance(needle, str) or needle not in val:
                raise CapabilityProtocolError(f"runtime invariant violated: {field} contains substring {needle!r}")
        else:
            raise CapabilityProtocolError(
                f"runtime invariant violated: {field} is not a container for 'contains' ({type(val).__name__})"
            )
    elif op == "type_is":
        tname = inv.get("value")
        if not isinstance(tname, str) or tname not in _FIELD_TYPE_MAP:
            raise CapabilityProtocolError(f"runtime structured invariant 'type_is' invalid target type {tname!r}")
        if tname == "int":
            ok = type(val) is int
        elif tname == "bool":
            ok = type(val) is bool
        elif tname == "any":
            ok = True
        else:
            ok = isinstance(val, _FIELD_TYPE_MAP[tname])
        if not ok:
            raise CapabilityProtocolError(
                f"runtime invariant violated: {field} type_is {tname!r} (got {type(val).__name__})"
            )
    elif op == "sha256_hex":
        if not _is_hex64(val):
            raise CapabilityProtocolError(f"runtime invariant violated: {field} sha256_hex")
    elif op == "non_empty":
        if not val:
            raise CapabilityProtocolError(f"runtime invariant violated: {field} non_empty")
    elif op.startswith("field_"):
        other_name = inv.get("other_field")
        if not isinstance(other_name, str) or not other_name.strip():
            raise CapabilityProtocolError(f"runtime structured invariant {op!r} missing 'other_field'")
        other_found, other_val = _resolve_dotted_field(output, other_name)
        if not other_found:
            raise CapabilityProtocolError(f"runtime structured invariant missing field {other_name!r}")
        if op == "field_eq_field":
            if not _strict_eq(val, other_val):
                raise CapabilityProtocolError(f"runtime invariant violated: {field} == {other_name}")
        else:
            if type(val) is not int or type(other_val) is not int:
                raise CapabilityProtocolError(
                    f"runtime invariant violated: {field} {op} {other_name} requires exact int operands"
                )
            ok = (
                (op == "field_lt_field" and val < other_val)
                or (op == "field_le_field" and val <= other_val)
                or (op == "field_gt_field" and val > other_val)
                or (op == "field_ge_field" and val >= other_val)
            )
            if not ok:
                raise CapabilityProtocolError(f"runtime invariant violated: {field} {op} {other_name}")


def _check_runtime_invariants(envelope: Mapping[str, Any], output: Mapping[str, Any]) -> None:
    invariants = _invariant_names(envelope["invariants"]) | set(envelope["output_contract"]["guaranteed_invariants"])
    for item in envelope["invariants"]:
        if isinstance(item, Mapping):
            _check_structured_invariant(item, output)
    if "zero_float" in invariants and contains_float(output):
        raise CapabilityProtocolError("runtime invariant violated: zero_float")
    if "independent_vl64_verified" in invariants and (
        output.get("verified") is not True or not _is_hex64(output.get("vl64_micro_proof_sha256"))
    ):
        raise CapabilityProtocolError("runtime invariant violated: independent_vl64_verified")
    if "lrat_hint_indexed_proof" in invariants and output.get("verdict") == "UNSAT":
        if output.get("schema") == PROOF_CANDIDATE_SCHEMA:
            if output.get("proof_format") != "lrat" or not isinstance(output.get("proof_text"), str) or not output["proof_text"].strip():
                raise CapabilityProtocolError("runtime invariant violated: lrat_hint_indexed_proof")
        else:
            vl64 = output.get("vl64_receipt")
            if not isinstance(vl64, Mapping) or vl64.get("format") != "lrat" or vl64.get("verified") is not True:
                raise CapabilityProtocolError("runtime invariant violated: lrat_hint_indexed_proof")
    if "content_addressed" in invariants:
        has_digest = any(
            k.endswith(("_digest", "_sha256")) and _is_hex64(output.get(k))
            for k in output
        )
        if not has_digest:
            raise CapabilityProtocolError("runtime invariant violated: content_addressed")


def _render_composed_artifact(
    *,
    identity: str,
    version: str,
    intention: str,
    stages_meta: list[dict[str, Any]],
) -> str:
    """Render deterministic, self-verifying Python source for a composed emergent capability."""
    stages_json = json.dumps(stages_meta, indent=2, sort_keys=True, ensure_ascii=True)
    return (
        f'"""Auto-synthesized emergent capability `{identity}` v{version}.\n'
        f"\n"
        f"Intention: {intention}\n"
        f"Generated deterministically by In-Formation-Space Capability Inheritance Protocol.\n"
        f"Every stage artifact SHA-256 and inter-stage contract is re-verified fail-closed\n"
        f'before execution.\n'
        f'"""\n'
        f"from __future__ import annotations\n"
        f"\n"
        f"import hashlib\n"
        f"import importlib\n"
        f"import importlib.util\n"
        f"import json\n"
        f"import sys\n"
        f"from collections.abc import Mapping\n"
        f"from pathlib import Path\n"
        f"from typing import Any\n"
        f"\n"
        f"CAPABILITY_IDENTITY = {identity!r}\n"
        f"CAPABILITY_VERSION = {version!r}\n"
        f"STAGES: list[dict[str, Any]] = json.loads({stages_json!r})\n"
        f"\n"
        f"\n"
        f"def _has_float(value: Any) -> bool:\n"
        f"    if isinstance(value, float):\n"
        f"        return True\n"
        f"    if isinstance(value, Mapping):\n"
        f"        return any(_has_float(k) or _has_float(v) for k, v in value.items())\n"
        f"    if isinstance(value, (list, tuple)):\n"
        f"        return any(_has_float(x) for x in value)\n"
        f"    return False\n"
        f"\n"
        f"\n"
        f"def _sha256_file(path: Path) -> str:\n"
        f"    return hashlib.sha256(path.read_bytes()).hexdigest()\n"
        f"\n"
        f"\n"
        f"def _load_stage_fn(stage: Mapping[str, Any], package_root: Path) -> Any:\n"
        f"    bundled = (package_root / stage['bundled_path']).resolve()\n"
        f"    if not bundled.is_file():\n"
        f"        raise FileNotFoundError(f\"missing stage artifact: {{stage['bundled_path']}}\")\n"
        f"    actual_sha = _sha256_file(bundled)\n"
        f"    if actual_sha != stage['artifact_sha256']:\n"
        f"        raise ValueError(\n"
        f"            f\"stage {{stage['identity']}} artifact SHA-256 mismatch: \"\n"
        f"            f\"expected {{stage['artifact_sha256']}}, got {{actual_sha}}\"\n"
        f"        )\n"
        f"    for aux in stage.get('support_files', []):\n"
        f"        aux_path = (package_root / aux['bundled_path']).resolve()\n"
        f"        if not aux_path.is_file() or _sha256_file(aux_path) != aux['sha256']:\n"
        f"            raise ValueError(f\"support artifact tampered: {{aux['bundled_path']}}\")\n"
        f"    ep = stage['entrypoint']\n"
        f"    if ':' in ep:\n"
        f"        mod_name, func_name = ep.split(':', 1)\n"
        f"        try:\n"
        f"            mod = importlib.import_module(mod_name)\n"
        f"        except ImportError:\n"
        f"            top_pkg = mod_name.split('.', 1)[0]\n"
        f"            for base in (package_root, Path.cwd().resolve()):\n"
        f"                for anc in (base, *base.parents):\n"
        f"                    if (anc / top_pkg / '__init__.py').is_file():\n"
        f"                        if str(anc) not in sys.path:\n"
        f"                            sys.path.insert(0, str(anc))\n"
        f"                        break\n"
        f"                    for sib in (\n"
        f"                        anc / 'Navigable-Compute-main',\n"
        f"                        anc / 'In-Formation-Space-main',\n"
        f"                        anc / 'The Virtual Layer' / 'python',\n"
        f"                        anc / 'The Virtual Layer',\n"
        f"                    ):\n"
        f"                        if (sib / top_pkg / '__init__.py').is_file():\n"
        f"                            if str(sib) not in sys.path:\n"
        f"                                sys.path.insert(0, str(sib))\n"
        f"                            break\n"
        f"            mod = importlib.import_module(mod_name)\n"
        f"        mod_file = getattr(mod, '__file__', None)\n"
        f"        if mod_file and Path(mod_file).is_file():\n"
        f"            live_sha = _sha256_file(Path(mod_file))\n"
        f"            if live_sha != stage['artifact_sha256']:\n"
        f"                raise ValueError(f\"imported module SHA-256 drift for {{mod_name}}\")\n"
        f"        return getattr(mod, func_name)\n"
        f"    mod_name = f\"_vl_emergent_stage_{{stage['stage_index']}}_{{actual_sha[:12]}}\"\n"
        f"    spec = importlib.util.spec_from_file_location(mod_name, str(bundled))\n"
        f"    if spec is None or spec.loader is None:\n"
        f"        raise ImportError(f\"unable to load stage module: {{bundled}}\")\n"
        f"    mod = importlib.util.module_from_spec(spec)\n"
        f"    sys.modules[mod_name] = mod\n"
        f"    spec.loader.exec_module(mod)\n"
        f"    return getattr(mod, ep)\n"
        f"\n"
        f"\n"
        f"def _canon_digest(obj: Any) -> str:\n"
        f"    raw = json.dumps(obj, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode('utf-8')\n"
        f"    return hashlib.sha256(raw).hexdigest()\n"
        f"\n"
        f"\n"
        f"def run_emergent_capability_with_trace(payload: Mapping[str, Any]) -> dict[str, Any]:\n"
        f"    \"\"\"Execute the verified multi-peer pipeline and return final output plus per-stage trace.\"\"\"\n"
        f"    if not isinstance(payload, Mapping) or _has_float(payload):\n"
        f"        raise ValueError('input payload must be a zero-float mapping')\n"
        f"    package_root = Path(__file__).resolve().parent.parent\n"
        f"    current: dict[str, Any] = dict(payload)\n"
        f"    stage_traces: list[dict[str, Any]] = []\n"
        f"    for stage in STAGES:\n"
        f"        if current.get('schema') != stage['input_schema']:\n"
        f"            raise ValueError(\n"
        f"                f\"stage {{stage['identity']}} expected input schema \"\n"
        f"                f\"{{stage['input_schema']!r}}, got {{current.get('schema')!r}}\"\n"
        f"            )\n"
        f"        fn = _load_stage_fn(stage, package_root)\n"
        f"        nxt = fn(current)\n"
        f"        if not isinstance(nxt, Mapping) or _has_float(nxt):\n"
        f"            raise ValueError(f\"stage {{stage['identity']}} emitted invalid or float output\")\n"
        f"        if nxt.get('schema') != stage['output_schema']:\n"
        f"            raise ValueError(\n"
        f"                f\"stage {{stage['identity']}} expected output schema \"\n"
        f"                f\"{{stage['output_schema']!r}}, got {{nxt.get('schema')!r}}\"\n"
        f"            )\n"
        f"        nxt_dict = dict(nxt)\n"
        f"        trace_entry: dict[str, Any] = {{\n"
        f"            'stage_index': stage['stage_index'],\n"
        f"            'identity': stage['identity'],\n"
        f"            'version': stage['version'],\n"
        f"            'input_schema': stage['input_schema'],\n"
        f"            'output_schema': stage['output_schema'],\n"
        f"            'output_digest': _canon_digest(nxt_dict),\n"
        f"        }}\n"
        f"        if isinstance(nxt_dict.get('remote_observation'), Mapping):\n"
        f"            trace_entry['remote_observation'] = dict(nxt_dict['remote_observation'])\n"
        f"        if isinstance(nxt_dict.get('proof_format'), str):\n"
        f"            trace_entry['proof_format'] = nxt_dict['proof_format']\n"
        f"        if type(nxt_dict.get('proof_steps')) is int:\n"
        f"            trace_entry['proof_steps'] = nxt_dict['proof_steps']\n"
        f"        if isinstance(nxt_dict.get('verdict'), str):\n"
        f"            trace_entry['verdict'] = nxt_dict['verdict']\n"
        f"        stage_traces.append(trace_entry)\n"
        f"        current = nxt_dict\n"
        f"    return {{'final_output': current, 'stage_traces': stage_traces}}\n"
        f"\n"
        f"\n"
        f"def run_emergent_capability(payload: Mapping[str, Any]) -> dict[str, Any]:\n"
        f"    \"\"\"Execute the verified multi-peer pipeline fail-closed with contract guards.\"\"\"\n"
        f"    return run_emergent_capability_with_trace(payload)['final_output']\n"
        f"\n"
        f"\n"
        f"__all__ = [\n"
        f"    'CAPABILITY_IDENTITY',\n"
        f"    'CAPABILITY_VERSION',\n"
        f"    'STAGES',\n"
        f"    'run_emergent_capability',\n"
        f"    'run_emergent_capability_with_trace',\n"
        f"]\n"
    )


def _git_head_revision(repo_root: Path) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo_root), "rev-parse", "HEAD"],
        capture_output=True,
        text=True,
        check=False,
    )
    rev = proc.stdout.strip()
    if proc.returncode == 0 and len(rev) == 40:
        return rev
    return "0" * 40


class CapabilityExchangeHub:
    """Multi-peer discovery, composition, cross-repo materialization, and challenge hub."""

    def __init__(self) -> None:
        self._records: dict[tuple[str, str], PeerCapabilityRecord] = {}
        self.rejected: list[dict[str, str]] = []
        self.unresolved_dependencies: list[dict[str, str]] = []

    def ingest_envelope_file(
        self,
        envelope_path: Path,
        *,
        repo_root: Path,
        strict: bool = True,
    ) -> PeerCapabilityRecord | None:
        """Independently verify and ingest one `vl.capability-envelope.v1` JSON file."""
        try:
            doc = json.loads(envelope_path.read_text(encoding="utf-8"))
            validated = validate_capability_envelope(
                doc,
                artifact_root=repo_root.resolve(),
                require_verified_evidence=strict,
            )
            rec = PeerCapabilityRecord(
                envelope=validated,
                envelope_path=envelope_path.resolve(),
                repo_root=repo_root.resolve(),
            )
            self._records[(rec.identity, rec.version)] = rec
            return rec
        except (OSError, json.JSONDecodeError, CapabilityProtocolError) as exc:
            self.rejected.append({"path": str(envelope_path), "reason": str(exc)})
            if strict:
                raise CapabilityProtocolError(f"failed to ingest {envelope_path}: {exc}") from exc
            return None

    def discover_from_repositories(
        self,
        repo_roots: Sequence[Path],
        *,
        strict: bool = True,
    ) -> list[PeerCapabilityRecord]:
        """Discover and verify all `capabilities/*.capability.json` across peer repositories."""
        discovered: list[PeerCapabilityRecord] = []
        for root in repo_roots:
            resolved_root = Path(root).resolve()
            cap_dir = resolved_root / "capabilities"
            if not cap_dir.is_dir():
                continue
            for env_path in sorted(cap_dir.glob("*.capability.json")):
                rec = self.ingest_envelope_file(env_path, repo_root=resolved_root, strict=strict)
                if rec is not None:
                    discovered.append(rec)
        # Verify dependency DAG acyclicity across latest version of every ingested capability.
        latest_by_id = {rec.identity: rec.envelope for rec in self.latest_records()}
        self.unresolved_dependencies = []
        if latest_by_id:
            validate_dependency_dag(
                latest_by_id,
                allow_missing_dependencies=not strict,
                unresolved_dependencies=self.unresolved_dependencies,
            )
        return discovered

    def latest_records(self) -> list[PeerCapabilityRecord]:
        """Return the highest semver admitted record per capability identity."""
        best: dict[str, PeerCapabilityRecord] = {}
        for rec in self._records.values():
            prev = best.get(rec.identity)
            if prev is None or parse_semver(rec.version) > parse_semver(prev.version):
                best[rec.identity] = rec
        return [best[k] for k in sorted(best)]

    def all_records(self) -> list[PeerCapabilityRecord]:
        """Return all admitted capability records across all registered versions."""
        return sorted(
            self._records.values(),
            key=lambda r: (r.identity, parse_semver(r.version)),
        )

    def register_synthesized_capability(
        self,
        envelope: Mapping[str, Any],
        *,
        artifact_root: Path,
        envelope_path: Path | None = None,
    ) -> PeerCapabilityRecord:
        """Validate a synthesized emergent capability and feed it back into the live pool."""
        root = Path(artifact_root).resolve()
        validated = validate_capability_envelope(
            envelope,
            artifact_root=root,
            require_verified_evidence=True,
        )
        env_p = (
            Path(envelope_path).resolve()
            if envelope_path is not None
            else (root / f"{validated['identity']}.capability.json").resolve()
        )
        rec = PeerCapabilityRecord(
            envelope=validated,
            envelope_path=env_p,
            repo_root=root,
        )
        self._records[(rec.identity, rec.version)] = rec
        return rec

    def compute_capability_graph(self, *, include_all_versions: bool = False) -> dict[str, Any]:
        """Compute the typed contract-compatibility & dependency graph G = (V, E)."""
        pool = self.all_records() if include_all_versions else self.latest_records()
        nodes: list[dict[str, Any]] = []
        for rec in pool:
            env = rec.envelope
            nodes.append({
                "envelope_sha256": rec.envelope_sha256,
                "identity": rec.identity,
                "input_schema": env["input_contract"]["schema"],
                "invariants": list(env["invariants"]),
                "lineage_kind": _envelope_lineage_kind(env),
                "node_id": f"{rec.identity}@{rec.version}",
                "output_schema": env["output_contract"]["schema"],
                "source_repository": env["source_repository"],
                "version": rec.version,
            })

        edges: list[dict[str, Any]] = []
        for src in pool:
            src_invs = _invariant_names(src.envelope["invariants"]) | set(
                src.envelope["output_contract"]["guaranteed_invariants"]
            )
            for dst in pool:
                if src.identity == dst.identity:
                    continue
                ok, _why = _contracts_compose(
                    src.envelope["output_contract"],
                    dst.envelope["input_contract"],
                    src_invs,
                )
                if ok:
                    edges.append({
                        "dst": f"{dst.identity}@{dst.version}",
                        "edge_kind": "contract_compatible",
                        "schema": dst.envelope["input_contract"]["schema"],
                        "src": f"{src.identity}@{src.version}",
                    })
                for dep in dst.envelope["dependencies"]:
                    if dep["identity"] == src.identity and satisfies_version_constraint(
                        src.version, dep["version_constraint"]
                    ):
                        edges.append({
                            "dst": f"{dst.identity}@{dst.version}",
                            "edge_kind": "declared_dependency",
                            "schema": dep["version_constraint"],
                            "src": f"{src.identity}@{src.version}",
                        })

        edges.sort(key=lambda e: (e["src"], e["dst"], e["edge_kind"], e["schema"]))
        graph: dict[str, Any] = {
            "edge_count": len(edges),
            "edges": edges,
            "node_count": len(nodes),
            "nodes": nodes,
            "unresolved_dependencies": list(self.unresolved_dependencies),
            "unresolved_dependency_count": len(self.unresolved_dependencies),
            "schema": "ifs.capability-compatibility-graph.v1",
        }
        graph["graph_digest"] = canonical_sha256(graph)
        return graph

    def get(self, identity: str, *, version: str | None = None) -> PeerCapabilityRecord:
        matches = [rec for (cid, _ver), rec in self._records.items() if cid == identity]
        if not matches:
            raise CapabilityProtocolError(f"capability not found in hub: {identity!r}")
        if version is not None:
            for rec in matches:
                if rec.version == version:
                    return rec
            raise CapabilityProtocolError(f"capability {identity!r} version {version!r} not found")
        matches.sort(key=lambda r: parse_semver(r.version))
        return matches[-1]

    def can_single_peer_solve(
        self,
        *,
        input_schema: str,
        output_schema: str,
        required_invariants: Sequence[str],
        candidates: Sequence[PeerCapabilityRecord] | None = None,
    ) -> bool:
        """Return True iff ANY single peer capability alone satisfies the full problem contract."""
        req_inv_set = set(required_invariants)
        pool = list(candidates) if candidates is not None else self.latest_records()
        for rec in pool:
            env = rec.envelope
            if env["input_contract"]["schema"] != input_schema:
                continue
            if env["output_contract"]["schema"] != output_schema:
                continue
            guar = _invariant_names(env["invariants"]) | set(env["output_contract"]["guaranteed_invariants"])
            if req_inv_set <= guar:
                return True
        return False

    def plan_all_compositions(
        self,
        *,
        target_intention: str,
        input_schema: str,
        output_schema: str,
        required_invariants: Sequence[str] = ("zero_float", "deterministic", "fail_closed"),
        candidate_records: Sequence[PeerCapabilityRecord] | None = None,
        max_depth: int | None = 6,
        include_all_versions: bool = True,
        max_plans: int | None = 32,
    ) -> list[CompositionPlan]:
        """Enumerate ALL distinct acyclic contract-compatible pipelines up to `max_depth` (`None` = unbounded)."""
        if candidate_records is not None:
            pool = list(candidate_records)
        else:
            pool = self.all_records() if include_all_versions else self.latest_records()
        req_invs = tuple(sorted(set(required_invariants)))
        single_ok = self.can_single_peer_solve(
            input_schema=input_schema,
            output_schema=output_schema,
            required_invariants=req_invs,
            candidates=pool,
        )

        sorted_pool = sorted(pool, key=lambda r: (r.identity, parse_semver(r.version)))
        queue: deque[tuple[tuple[PeerCapabilityRecord, ...], frozenset[str]]] = deque()
        for rec in sorted_pool:
            if rec.envelope["input_contract"]["schema"] == input_schema:
                invs = frozenset(_invariant_names(rec.envelope["invariants"])) | frozenset(
                    rec.envelope["output_contract"]["guaranteed_invariants"]
                )
                queue.append(((rec,), invs))

        end_to_end_invs = frozenset({"content_addressed", "deterministic", "fail_closed", "zero_float"})
        plans: list[CompositionPlan] = []
        seen_signatures: set[tuple[tuple[str, str], ...]] = set()

        while queue and (max_plans is None or len(plans) < max_plans):
            chain, acc_invs = queue.popleft()
            last = chain[-1]
            if last.envelope["output_contract"]["schema"] == output_schema:
                global_kept = set(end_to_end_invs)
                domain_acc: set[str] = set()
                for st in chain:
                    st_all = _invariant_names(st.envelope["invariants"]) | set(
                        st.envelope["output_contract"]["guaranteed_invariants"]
                    )
                    global_kept &= st_all
                    domain_acc |= st_all - end_to_end_invs
                final_guar = global_kept | domain_acc
                if set(req_invs) <= final_guar:
                    sig = tuple((s.identity, s.version) for s in chain)
                    if sig not in seen_signatures:
                        seen_signatures.add(sig)
                        plans.append(
                            CompositionPlan(
                                target_intention=target_intention,
                                input_schema=input_schema,
                                output_schema=output_schema,
                                required_invariants=req_invs,
                                single_peer_capable=single_ok,
                                stages=chain,
                                preserved_invariants=tuple(sorted(final_guar)),
                            )
                        )
            if max_depth is not None and len(chain) >= max_depth:
                continue
            used_ids = {r.identity for r in chain}
            for nxt in sorted_pool:
                if nxt.identity in used_ids:
                    continue
                ok, _why = _contracts_compose(
                    last.envelope["output_contract"],
                    nxt.envelope["input_contract"],
                    set(acc_invs),
                )
                if not ok:
                    continue
                nxt_invs = acc_invs | frozenset(_invariant_names(nxt.envelope["invariants"])) | frozenset(
                    nxt.envelope["output_contract"]["guaranteed_invariants"]
                )
                queue.append(((*chain, nxt), nxt_invs))

        plans.sort(
            key=lambda p: (
                len(p.stages),
                tuple((s.identity, parse_semver(s.version)) for s in p.stages),
            )
        )
        return plans

    def can_solve_within_depth(
        self,
        *,
        input_schema: str,
        output_schema: str,
        required_invariants: Sequence[str] = ("zero_float", "deterministic", "fail_closed"),
        max_depth: int | None = 3,
        candidates: Sequence[PeerCapabilityRecord] | None = None,
        include_all_versions: bool = True,
    ) -> bool:
        """Return True iff a contract-compatible composition exists with <= `max_depth` hops."""
        plans = self.plan_all_compositions(
            target_intention="depth_probe",
            input_schema=input_schema,
            output_schema=output_schema,
            required_invariants=required_invariants,
            candidate_records=candidates,
            max_depth=max_depth,
            include_all_versions=include_all_versions,
            max_plans=1,
        )
        return bool(plans)

    def plan_composition(
        self,
        *,
        target_intention: str,
        input_schema: str,
        output_schema: str,
        required_invariants: Sequence[str] = ("zero_float", "deterministic", "fail_closed"),
        candidate_records: Sequence[PeerCapabilityRecord] | None = None,
        max_depth: int | None = 6,
    ) -> CompositionPlan:
        """Contract-guided shortest-path composition search over verified peer capabilities."""
        plans = self.plan_all_compositions(
            target_intention=target_intention,
            input_schema=input_schema,
            output_schema=output_schema,
            required_invariants=required_invariants,
            candidate_records=candidate_records,
            max_depth=max_depth,
            include_all_versions=False,
            max_plans=1,
        )
        if not plans:
            req_invs = sorted(set(required_invariants))
            raise CapabilityProtocolError(
                f"no contract-compatible composition found for {input_schema!r} -> {output_schema!r} "
                f"with required_invariants={req_invs}"
            )
        return plans[0]

    def execute_plan(
        self,
        plan: CompositionPlan,
        payload: Mapping[str, Any],
        *,
        return_trace: bool = False,
    ) -> dict[str, Any]:
        """Verify every stage SHA-256 on disk and execute a `CompositionPlan` fail-closed."""
        if not plan.stages:
            raise CapabilityProtocolError("cannot execute empty composition plan")
        current: dict[str, Any] = dict(payload)
        stage_traces: list[dict[str, Any]] = []
        observed_bytes_total = 0
        proof_bytes_total = 0
        for idx, rec in enumerate(plan.stages):
            env = rec.envelope
            zero_float = "zero_float" in _invariant_names(env["invariants"]) or bool(env["compatibility"].get("zero_float_wire"))
            verify_payload_against_contract(
                current,
                env["input_contract"],
                is_output=False,
                enforce_zero_float=zero_float,
            )
            fn = _load_stage_callable(rec)
            nxt = fn(current)
            verify_payload_against_contract(
                nxt,
                env["output_contract"],
                is_output=True,
                enforce_zero_float=zero_float,
            )
            _check_runtime_invariants(env, nxt)
            nxt_dict = dict(nxt)
            if isinstance(nxt_dict.get("remote_observation"), Mapping):
                bo = nxt_dict["remote_observation"].get("bytes_observed")
                if type(bo) is int and bo >= 0:
                    observed_bytes_total += bo
            if isinstance(nxt_dict.get("proof_text"), str) and nxt_dict["proof_text"]:
                proof_bytes_total += len(nxt_dict["proof_text"].encode("utf-8"))
            stage_traces.append({
                "identity": rec.identity,
                "input_schema": env["input_contract"]["schema"],
                "output_digest": canonical_sha256(nxt_dict),
                "output_schema": env["output_contract"]["schema"],
                "stage_index": idx,
                "version": rec.version,
            })
            current = nxt_dict
        if return_trace:
            return {
                "bytes_observed_total": observed_bytes_total,
                "final_output": current,
                "proof_bytes_total": proof_bytes_total,
                "stage_traces": stage_traces,
            }
        return current

    def select_pareto_composition(
        self,
        *,
        plans: Sequence[CompositionPlan],
        benchmark_inputs: Sequence[Mapping[str, Any]],
        strategy: str = "pareto-empirical-cost",
        objectives: Sequence[str] = (
            "proof_steps",
            "proof_bytes",
            "bytes_observed",
            "hop_count",
            "elapsed_us",
        ),
        verify_fn: Callable[[Mapping[str, Any], Mapping[str, Any]], bool] | None = None,
        router: Any = None,
        allow_anti_pareto_for_audit: bool = False,
    ) -> tuple[CompositionPlan, dict[str, Any]]:
        """Benchmark multiple valid plans empirically via Navigable-Compute's Pareto router."""
        if not plans:
            raise CapabilityProtocolError("select_pareto_composition requires at least one CompositionPlan")
        if not benchmark_inputs:
            raise CapabilityProtocolError("benchmark_inputs must be non-empty")

        # Locate sibling Navigable-Compute-main if not yet on sys.path.
        try:
            from navigable_compute.capability_router import (
                EmpiricalPipelineRouter,
                PipelineCandidate,
            )
        except ImportError:
            nc_dir = Path(__file__).resolve().parent.parent.parent / "Navigable-Compute-main"
            if (nc_dir / "navigable_compute" / "capability_router.py").is_file():
                if str(nc_dir) not in sys.path:
                    sys.path.insert(0, str(nc_dir))
                from navigable_compute.capability_router import (
                    EmpiricalPipelineRouter,
                    PipelineCandidate,
                )
            else:
                raise CapabilityProtocolError(
                    "unable to import navigable_compute.capability_router for empirical Pareto routing"
                ) from None

        active_router = router if router is not None else EmpiricalPipelineRouter()
        plans_by_id: dict[str, CompositionPlan] = {}
        candidates: list[Any] = []

        for idx, plan in enumerate(plans):
            sig = " -> ".join(f"{s.identity}@{s.version}" for s in plan.stages)
            pid = f"plan-{idx:02d}:{sig}"
            plans_by_id[pid] = plan

            def _make_exec(bound_plan: CompositionPlan) -> Callable[[Mapping[str, Any]], dict[str, Any]]:
                def _run(sample: Mapping[str, Any]) -> dict[str, Any]:
                    traced = self.execute_plan(bound_plan, sample, return_trace=True)
                    out = dict(traced["final_output"])
                    # Surface exact intermediate proof/observation byte costs for router accounting.
                    if traced["bytes_observed_total"] > 0 and "bytes_observed" not in out:
                        out["bytes_observed"] = traced["bytes_observed_total"]
                    if traced["proof_bytes_total"] > 0 and "proof_bytes" not in out:
                        out["proof_bytes"] = traced["proof_bytes_total"]
                    return out

                return _run

            candidates.append(
                PipelineCandidate(
                    pipeline_id=pid,
                    stage_identities=tuple(s.identity for s in plan.stages),
                    stage_versions=tuple(s.version for s in plan.stages),
                    invariants=plan.preserved_invariants,
                    executor=_make_exec(plan),
                )
            )

        selection = active_router.evaluate_candidates(
            intention=plans[0].target_intention,
            candidates=candidates,
            benchmark_inputs=benchmark_inputs,
            required_invariants=plans[0].required_invariants,
            strategy=strategy,
            objectives=objectives,
            verify_fn=verify_fn,
            allow_anti_pareto_for_audit=allow_anti_pareto_for_audit,
        )
        winner = plans_by_id[selection.selected_pipeline_id]
        return winner, selection.to_dict()

    def synthesize_emergent_capability(
        self,
        plan: CompositionPlan,
        *,
        emergent_identity: str,
        version: str,
        workspace_output_root: Path,
        verification_inputs: Sequence[Mapping[str, Any]],
        source_repository: str = "Kier73/In-Formation-Space",
        source_revision: str | None = None,
        supersedes: str | None = None,
        lineage_kind: str = "composed_emergent",
    ) -> tuple[dict[str, Any], Path]:
        """Synthesize an emergent capability envelope + deterministic artifact + live verification."""
        if not plan.stages:
            raise CapabilityProtocolError("cannot synthesize from empty composition plan")
        if not verification_inputs:
            raise CapabilityProtocolError("verification_inputs must be non-empty for live evidence")
        parse_semver(version)

        out_root = workspace_output_root.resolve()
        stages_dir = out_root / "artifacts" / "stages"
        stages_dir.mkdir(parents=True, exist_ok=True)

        stages_meta: list[dict[str, Any]] = []
        executable_artifacts: list[dict[str, Any]] = []
        copied_support_rel: set[str] = set()

        for idx, rec in enumerate(plan.stages):
            primary = rec.envelope["executable_artifacts"][0]
            src_file = _require_safe_relative_path(primary["path"], rec.repo_root, "stage.artifact")
            is_nested_emergent = (
                _envelope_lineage_kind(rec.envelope) in {"composed_emergent", "refined_challenge_upgrade"}
                and primary["path"].startswith("artifacts/")
                and len(rec.envelope["executable_artifacts"]) > 1
            )

            support_meta: list[dict[str, Any]] = []
            if is_nested_emergent:
                # Preserve exact internal sub-package directory tree so nested emergent stage
                # resolves its own `Path(__file__).resolve().parent.parent` cleanly!
                nested_prefix = f"artifacts/nested/stage_{idx}"
                bundled_rel = f"{nested_prefix}/{primary['path']}"
                dst_file = _require_safe_relative_path(bundled_rel, out_root, "nested.primary")
                dst_file.parent.mkdir(parents=True, exist_ok=True)
                dst_file.write_bytes(src_file.read_bytes())
                st_sha, st_size = file_sha256(dst_file)
                if st_sha != primary["sha256"]:
                    raise CapabilityProtocolError(f"nested stage copy SHA-256 mismatch for {rec.identity}")

                for extra_idx, extra_art in enumerate(rec.envelope["executable_artifacts"][1:]):
                    ex_src = _require_safe_relative_path(extra_art["path"], rec.repo_root, "nested.support")
                    ex_rel = f"{nested_prefix}/{extra_art['path']}"
                    ex_dst = _require_safe_relative_path(ex_rel, out_root, "nested.support.dst")
                    ex_dst.parent.mkdir(parents=True, exist_ok=True)
                    ex_dst.write_bytes(ex_src.read_bytes())
                    ex_sha, ex_size = file_sha256(ex_dst)
                    if ex_sha != extra_art["sha256"]:
                        raise CapabilityProtocolError(
                            f"nested support artifact SHA-256 mismatch: {extra_art['path']}"
                        )
                    support_meta.append({"bundled_path": ex_rel, "sha256": ex_sha, "size_bytes": ex_size})
                    if ex_rel not in copied_support_rel:
                        copied_support_rel.add(ex_rel)
                        sup_id = f"nested-s{idx}-a{extra_idx}-{ex_sha[:8]}"
                        executable_artifacts.append({
                            "id": sup_id,
                            "artifact_id": sup_id,
                            "kind": "python_module",
                            "path": ex_rel,
                            "entrypoint": extra_art["entrypoint"],
                            "sha256": ex_sha,
                            "size_bytes": ex_size,
                        })
            else:
                stage_fname = f"stage_{idx}_{src_file.name}"
                dst_file = stages_dir / stage_fname
                dst_file.write_bytes(src_file.read_bytes())
                st_sha, st_size = file_sha256(dst_file)
                if st_sha != primary["sha256"]:
                    raise CapabilityProtocolError(f"stage copy SHA-256 mismatch for {rec.identity}")

                # Copy any additional declared support artifacts (e.g. cdcl_rup_solver.py for Peer 2).
                for extra_art in rec.envelope["executable_artifacts"][1:]:
                    ex_src = _require_safe_relative_path(extra_art["path"], rec.repo_root, "stage.support")
                    ex_dst = stages_dir / ex_src.name
                    ex_dst.write_bytes(ex_src.read_bytes())
                    ex_sha, ex_size = file_sha256(ex_dst)
                    if ex_sha != extra_art["sha256"]:
                        raise CapabilityProtocolError(f"support artifact SHA-256 mismatch: {extra_art['path']}")
                    ex_rel = f"artifacts/stages/{ex_src.name}"
                    support_meta.append({"bundled_path": ex_rel, "sha256": ex_sha, "size_bytes": ex_size})
                    if ex_rel not in copied_support_rel:
                        copied_support_rel.add(ex_rel)
                        sup_id = f"support-{ex_src.stem}-{ex_sha[:8]}"
                        executable_artifacts.append({
                            "id": sup_id,
                            "artifact_id": sup_id,
                            "kind": "python_module",
                            "path": ex_rel,
                            "entrypoint": extra_art["entrypoint"],
                            "sha256": ex_sha,
                            "size_bytes": ex_size,
                        })

                bundled_rel = f"artifacts/stages/{stage_fname}"

            stages_meta.append({
                "stage_index": idx,
                "identity": rec.identity,
                "version": rec.version,
                "source_repository": rec.envelope["source_repository"],
                "source_revision": rec.envelope["source_revision"],
                "bundled_path": bundled_rel,
                "artifact_sha256": st_sha,
                "entrypoint": primary["entrypoint"],
                "input_schema": rec.envelope["input_contract"]["schema"],
                "output_schema": rec.envelope["output_contract"]["schema"],
                "support_files": support_meta,
            })
            st_art_id = f"stage-{idx}-{rec.identity}"
            executable_artifacts.append({
                "id": st_art_id,
                "artifact_id": st_art_id,
                "kind": "python_module",
                "path": bundled_rel,
                "entrypoint": primary["entrypoint"],
                "sha256": st_sha,
                "size_bytes": st_size,
            })

        # Render and write the primary composed orchestrator module.
        ver_tag = version.replace(".", "_")
        safe_id = re.sub(r"[^a-z0-9_]", "_", emergent_identity)
        composed_rel = f"artifacts/{safe_id}_v{ver_tag}.py"
        composed_path = out_root / composed_rel
        composed_path.parent.mkdir(parents=True, exist_ok=True)
        composed_src = _render_composed_artifact(
            identity=emergent_identity,
            version=version,
            intention=plan.target_intention,
            stages_meta=stages_meta,
        )
        composed_path.write_bytes(composed_src.encode("utf-8"))
        comp_sha, comp_size = file_sha256(composed_path)

        # Primary artifact goes FIRST in executable_artifacts.
        comp_art_id = f"{emergent_identity}-v{version}"
        all_artifacts = [
            {
                "id": comp_art_id,
                "artifact_id": comp_art_id,
                "kind": "python_module",
                "path": composed_rel,
                "entrypoint": "run_emergent_capability",
                "sha256": comp_sha,
                "size_bytes": comp_size,
            },
            *executable_artifacts,
        ]

        # Run live verification of the newly synthesized artifact on verification_inputs.
        spec = importlib.util.spec_from_file_location(f"_synth_verify_{comp_sha[:16]}", str(composed_path))
        if spec is None or spec.loader is None:
            raise CapabilityProtocolError("failed to import synthesized artifact for live verification")
        mod = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = mod
        spec.loader.exec_module(mod)
        runner = mod.run_emergent_capability

        vector_summaries: list[dict[str, Any]] = []
        for idx, vec_in in enumerate(verification_inputs):
            out = runner(dict(vec_in))
            is_verified = (
                out.get("verified") is True
                or str(out.get("status", "")).lower() in {"verified", "passed", "certified"}
            )
            if not is_verified:
                raise CapabilityProtocolError(f"synthesized capability failed live verification vector #{idx}")
            digest_val = (
                out.get("receipt_digest")
                or out.get("audit_digest")
                or out.get("result_sha256")
                or canonical_sha256(out)
            )
            vector_summaries.append({
                "problem_id": str(out.get("problem_id", f"vec-{idx}")),
                "verdict": str(out.get("verdict", out.get("status", "VERIFIED"))),
                "proof_format": str(out.get("proof_format", "certified")),
                "proof_steps": int(out.get("proof_steps", 0)),
                "receipt_digest": str(digest_val),
            })

        evidence_digest = canonical_sha256({
            "identity": emergent_identity,
            "version": version,
            "composed_artifact_sha256": comp_sha,
            "vectors": vector_summaries,
        })

        # Combine dependency graph + transitive dependencies.
        deps_by_id: dict[str, dict[str, Any]] = {}
        parent_lineage: list[dict[str, Any]] = []
        for rec in plan.stages:
            major = parse_semver(rec.version)[0]
            deps_by_id[rec.identity] = {
                "identity": rec.identity,
                "version_constraint": f">={rec.version},<{major + 1}.0.0",
                "source_repository": rec.envelope["source_repository"],
                "envelope_sha256": rec.envelope_sha256,
            }
            for sub_dep in rec.envelope["dependencies"]:
                deps_by_id.setdefault(sub_dep["identity"], dict(sub_dep))
            parent_lineage.append({
                "identity": rec.identity,
                "version": rec.version,
                "source_repository": rec.envelope["source_repository"],
                "source_revision": rec.envelope["source_revision"],
                "envelope_sha256": rec.envelope_sha256,
            })

        # Combine native IFS and Virtual Layer resource dialects in exact units.
        profiles = [_normalized_resource_requirements(r.envelope["resource_requirements"]) for r in plan.stages]
        total_memory_bytes = sum(profile["max_memory_bytes"] for profile in profiles)
        max_mem = (total_memory_bytes + (1024 * 1024 - 1)) // (1024 * 1024)
        max_ms = sum(profile["max_time_ms"] for profile in profiles)
        ext_pkgs = sorted({pkg for profile in profiles for pkg in profile["external_packages"]})
        network_required = any(profile["network_required"] for profile in profiles)
        transfer_caps = [profile["max_bytes_transferred"] for profile in profiles]
        max_bytes_transferred = (
            sum(int(value) for value in transfer_caps)
            if all(value is not None for value in transfer_caps)
            else None
        )
        combined_resources = {
            "max_memory_mb": max_mem,
            "max_memory_bytes": total_memory_bytes,
            "max_time_ms": max_ms,
            "network_required": network_required,
            "external_packages": ext_pkgs,
        }
        if max_bytes_transferred is not None:
            combined_resources["max_bytes_transferred"] = max_bytes_transferred

        # Compute invariants: preserved intersection + stage guaranteed invariants + monotone_lineage.
        final_stage = plan.stages[-1]
        invariants_set = set(plan.preserved_invariants) | {"monotone_lineage"}
        # Propagate stage-specific verified invariants (e.g. lrat_hint_indexed_proof from Peer 2 v1.1.0).
        for st in plan.stages:
            if "lrat_hint_indexed_proof" in _invariant_names(st.envelope["invariants"]):
                invariants_set.add("lrat_hint_indexed_proof")

        output_contract = json.loads(
            canonical_envelope_bytes(final_stage.envelope["output_contract"]).decode("utf-8")
        )
        output_contract["guaranteed_invariants"] = sorted(
            set(output_contract["guaranteed_invariants"]) | invariants_set
        )

        rev = source_revision or _git_head_revision(Path(__file__).resolve().parent.parent)
        envelope = seal_capability_envelope({
            "schema": CAPABILITY_ENVELOPE_SCHEMA,
            "identity": emergent_identity,
            "version": version,
            "source_repository": source_repository,
            "source_revision": rev,
            "intention": plan.target_intention,
            "input_contract": json.loads(
                canonical_envelope_bytes(plan.stages[0].envelope["input_contract"]).decode("utf-8")
            ),
            "output_contract": output_contract,
            "invariants": sorted(invariants_set),
            "dependencies": [deps_by_id[k] for k in sorted(deps_by_id)],
            "executable_artifacts": all_artifacts,
            "verification_evidence": {
                "status": "VERIFIED",
                "verifier": "ifs_verify.capability_inheritance+vld64.micro_proof",
                "evidence_digest": evidence_digest,
                "checks_passed": len(vector_summaries),
                "test_vectors": vector_summaries,
            },
            "resource_requirements": combined_resources,
            "compatibility": {
                "python_min": "3.10",
                "platforms": ["linux", "macos", "windows"],
                "zero_float_wire": True,
                "protocol_version": CAPABILITY_ENVELOPE_SCHEMA,
            },
            "provenance": {
                "producer": source_repository,
                "created_by": "ifs_verify.capability_inheritance.CapabilityExchangeHub",
                "parent_capabilities": parent_lineage,
                "lineage_kind": lineage_kind,
                "supersedes": supersedes,
            },
        })

        validate_capability_envelope(envelope, artifact_root=out_root, require_verified_evidence=True)
        env_path = out_root / f"{emergent_identity}.capability.json"
        write_canonical_json_lf(env_path, envelope)
        return envelope, env_path


def materialize_capability(
    *,
    envelope: Mapping[str, Any],
    source_artifact_root: Path,
    target_repo_root: Path,
    event_kind: str = "INHERITED_MATERIALIZED",
    event_metadata: Mapping[str, Any] | None = None,
) -> MaterializedPackage:
    """Materialize a verified capability + lockfile + append-only ledger into a target repo."""
    src_root = source_artifact_root.resolve()
    validated = validate_capability_envelope(envelope, artifact_root=src_root, require_verified_evidence=True)

    identity = validated["identity"]
    version = validated["version"]
    env_sha = validated["provenance"]["envelope_sha256"]

    install_dir = (target_repo_root.resolve() / "capabilities" / "inherited" / identity).resolve()
    install_dir.mkdir(parents=True, exist_ok=True)

    # Remove obsolete unpinned composed artifact scripts from prior versions during upgrades.
    active_rel_paths = {art["path"] for art in validated["executable_artifacts"]}
    artifacts_dir = install_dir / "artifacts"
    if artifacts_dir.is_dir():
        safe_id = re.sub(r"[^a-z0-9_]", "_", identity)
        for id_prefix in (f"{safe_id}_v", f"{identity.replace('.', '_')}_v"):
            for existing_py in artifacts_dir.glob(f"{id_prefix}*.py"):
                rel_existing = f"artifacts/{existing_py.name}"
                if rel_existing not in active_rel_paths:
                    existing_py.unlink()

    pinned_files: list[dict[str, Any]] = []
    for art in validated["executable_artifacts"]:
        rel = art["path"]
        src_file = _require_safe_relative_path(rel, src_root, "artifact.path")
        dst_file = _require_safe_relative_path(rel, install_dir, "install.artifact.path")
        dst_file.parent.mkdir(parents=True, exist_ok=True)
        dst_file.write_bytes(src_file.read_bytes())
        actual_sha, actual_size = file_sha256(dst_file)
        if actual_sha != art["sha256"]:
            raise CapabilityProtocolError(f"materialization digest mismatch for {rel}")
        pinned_files.append({
            "path": rel,
            "sha256": actual_sha,
            "size_bytes": actual_size,
            "role": "executable_artifact",
        })

    # Write canonical envelope file and pin it as well.
    env_rel = f"{identity}.capability.json"
    env_path = install_dir / env_rel
    write_canonical_json_lf(env_path, validated)
    env_file_sha, env_file_size = file_sha256(env_path)
    pinned_files.append({
        "path": env_rel,
        "sha256": env_file_sha,
        "size_bytes": env_file_size,
        "role": "capability_envelope",
    })
    pinned_files.sort(key=lambda item: item["path"])

    # Verify materialized envelope against install_dir before committing lock/ledger.
    validate_capability_envelope(validated, artifact_root=install_dir, require_verified_evidence=True)

    # Append hash-chained provenance ledger entry.
    ledger_path = install_dir / "provenance-ledger.jsonl"
    existing_lines: list[str] = []
    prev_digest = ZERO_HASH
    seq = 1
    if ledger_path.is_file():
        existing_lines = [ln for ln in ledger_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
        for idx, line in enumerate(existing_lines, start=1):
            parsed = json.loads(line)
            if parsed.get("seq") != idx or parsed.get("prev_digest") != prev_digest:
                raise CapabilityProtocolError(f"corrupted target provenance ledger at line {idx}")
            body = {k: v for k, v in parsed.items() if k != "entry_digest"}
            if parsed.get("entry_digest") != canonical_sha256(body):
                raise CapabilityProtocolError(f"tampered target provenance ledger at line {idx}")
            prev_digest = parsed["entry_digest"]
        seq = len(existing_lines) + 1

    entry_body: dict[str, Any] = {
        "schema": PROVENANCE_LEDGER_SCHEMA,
        "seq": seq,
        "prev_digest": prev_digest,
        "event_kind": event_kind,
        "capability_identity": identity,
        "capability_version": version,
        "envelope_sha256": env_sha,
        "supersedes": validated["provenance"]["supersedes"],
        "parent_capabilities": list(validated["provenance"]["parent_capabilities"]),
        "metadata": dict(event_metadata) if event_metadata is not None else {},
    }
    entry_digest = canonical_sha256(entry_body)
    entry_full = {**entry_body, "entry_digest": entry_digest}
    new_line = canonical_envelope_bytes(entry_full).decode("utf-8")
    all_lines = [*existing_lines, new_line]
    ledger_path.write_bytes(("\n".join(all_lines) + "\n").encode("utf-8"))

    # Write canonical inheritance-lock.json pinning every file and parent lineage.
    lock_body: dict[str, Any] = {
        "schema": INHERITANCE_LOCK_SCHEMA,
        "capability_identity": identity,
        "capability_version": version,
        "capability_envelope_path": env_rel,
        "envelope_sha256": env_sha,
        "source_repository": validated["source_repository"],
        "source_revision": validated["source_revision"],
        "parent_capabilities": list(validated["provenance"]["parent_capabilities"]),
        "pinned_files": pinned_files,
        "ledger_seq": seq,
        "ledger_head": entry_digest,
    }
    lock_sha = canonical_sha256(lock_body)
    lock_full = {**lock_body, "lock_sha256": lock_sha}
    lock_path = install_dir / "inheritance-lock.json"
    write_canonical_json_lf(lock_path, lock_full)

    return MaterializedPackage(
        identity=identity,
        version=version,
        install_dir=install_dir,
        envelope_path=env_path,
        lock_path=lock_path,
        ledger_path=ledger_path,
        envelope_sha256=env_sha,
        lock_sha256=lock_sha,
        ledger_head=entry_digest,
        pinned_file_count=len(pinned_files),
    )


def evaluate_challenge(
    *,
    base_envelope: Mapping[str, Any],
    base_artifact_root: Path,
    challenge: CapabilityChallenge,
    reference_inputs: Sequence[Mapping[str, Any]],
) -> ChallengeOutcome:
    """Independently verify a peer challenge/improvement proposal; promote or reject fail-closed."""
    base_id = base_envelope["identity"]
    base_ver = base_envelope["version"]
    base_sha = base_envelope["provenance"]["envelope_sha256"]

    def _reject(reason: str, detail: str, prop_ver: str | None = None) -> ChallengeOutcome:
        rec = {
            "schema": CHALLENGE_RECORD_SCHEMA,
            "accepted": False,
            "target_identity": base_id,
            "base_version": base_ver,
            "proposed_version": prop_ver,
            "rejection_reason": reason,
            "detail": detail,
            "challenger_repository": challenge.challenger_repository,
        }
        return ChallengeOutcome(
            accepted=False,
            target_identity=base_id,
            base_version=base_ver,
            proposed_version=prop_ver,
            rejection_reason=reason,
            detail=detail,
            promoted_envelope=None,
            metrics={},
            challenge_digest=canonical_sha256(rec),
        )

    # 1. Fail-closed envelope & artifact SHA-256 validation.
    try:
        prop_env = validate_capability_envelope(
            challenge.proposed_envelope,
            artifact_root=challenge.proposed_artifact_root.resolve(),
            require_verified_evidence=True,
        )
    except CapabilityProtocolError as exc:
        msg = str(exc)
        reason = "ARTIFACT_DIGEST_MISMATCH" if "artifact" in msg.lower() else "ENVELOPE_VALIDATION_FAILED"
        return _reject(reason, msg, challenge.proposed_envelope.get("version"))

    prop_ver = prop_env["version"]
    if prop_env["identity"] != base_id or challenge.target_identity != base_id:
        return _reject("IDENTITY_MISMATCH", f"proposed identity {prop_env['identity']!r} != {base_id!r}", prop_ver)
    if challenge.base_version != base_ver:
        return _reject("BASE_VERSION_MISMATCH", f"expected base {base_ver!r}, got {challenge.base_version!r}", prop_ver)
    if parse_semver(prop_ver) <= parse_semver(base_ver):
        return _reject(
            "INVALID_VERSION_PROGRESSION",
            f"proposed version {prop_ver} must be strictly greater than {base_ver}",
            prop_ver,
        )

    # 2. Monotone invariant preservation (inherited invariants can NEVER be dropped or weakened).
    base_invs = _invariant_names(base_envelope["invariants"])
    prop_invs = _invariant_names(prop_env["invariants"])
    dropped_invs = sorted(base_invs - prop_invs)
    if dropped_invs:
        return _reject(
            "INVARIANT_REGRESSION",
            f"candidate dropped inherited invariants: {dropped_invs}",
            prop_ver,
        )
    base_struct = _structured_invariant_map(base_envelope["invariants"])
    prop_struct = _structured_invariant_map(prop_env["invariants"])
    weakened_struct = [
        iid for iid, rule in sorted(base_struct.items())
        if iid not in prop_struct or not _structured_invariant_entails(prop_struct[iid], rule)
    ]
    if weakened_struct:
        return _reject(
            "INVARIANT_REGRESSION",
            f"candidate stripped or altered structured machine-checkable invariants: {weakened_struct}",
            prop_ver,
        )
    base_guar = set(base_envelope["output_contract"]["guaranteed_invariants"])
    prop_guar = set(prop_env["output_contract"]["guaranteed_invariants"])
    dropped_guar = sorted(base_guar - prop_guar)
    if dropped_guar:
        return _reject(
            "INVARIANT_REGRESSION",
            f"candidate dropped guaranteed output invariants: {dropped_guar}",
            prop_ver,
        )

    # 3. Backward-compatible contracts.
    if (
        prop_env["input_contract"]["schema"] != base_envelope["input_contract"]["schema"]
        or prop_env["output_contract"]["schema"] != base_envelope["output_contract"]["schema"]
    ):
        return _reject("CONTRACT_INCOMPATIBLE", "input or output schema broke backward compatibility", prop_ver)
    if not (set(prop_env["input_contract"]["required_fields"]) <= set(base_envelope["input_contract"]["required_fields"])):
        return _reject("CONTRACT_INCOMPATIBLE", "candidate added stricter required input fields", prop_ver)
    if not (set(base_envelope["output_contract"]["provided_fields"]) <= set(prop_env["output_contract"]["provided_fields"])):
        return _reject("CONTRACT_INCOMPATIBLE", "candidate removed guaranteed output fields", prop_ver)

    # 4. Independent execution across reference_inputs + counterexample_inputs.
    base_unsat_steps = 0
    prop_unsat_steps = 0
    base_core_clauses = 0
    prop_core_clauses = 0
    fixed_counterexamples = 0

    for idx, inp in enumerate(reference_inputs):
        base_out = _execute_envelope_directly(base_envelope, base_artifact_root.resolve(), inp)
        try:
            prop_out = _execute_envelope_directly(prop_env, challenge.proposed_artifact_root.resolve(), inp)
        except Exception as exc:  # noqa: BLE001
            return _reject("VERIFICATION_FAILED", f"candidate failed on reference input #{idx}: {exc}", prop_ver)

        if prop_out.get("verified") is not True:
            return _reject("VERIFICATION_FAILED", f"candidate unverified on reference input #{idx}", prop_ver)
        if prop_out.get("verdict") != base_out.get("verdict"):
            return _reject(
                "BEHAVIORAL_REGRESSION",
                f"verdict mismatch on reference #{idx}: base={base_out.get('verdict')} vs cand={prop_out.get('verdict')}",
                prop_ver,
            )
        if base_out.get("verdict") == "UNSAT":
            base_unsat_steps += int(base_out.get("proof_steps", 0))
            prop_unsat_steps += int(prop_out.get("proof_steps", 0))
            b_ev = base_out.get("exact_q_evidence", {}).get("core_clause_ratio", {})
            p_ev = prop_out.get("exact_q_evidence", {}).get("core_clause_ratio", {})
            if isinstance(b_ev, Mapping) and isinstance(p_ev, Mapping):
                # Compare core_clause_ratio numerator*other_den vs other_num*den.
                base_core_clauses += int(b_ev.get("num", 0)) * int(p_ev.get("den", 1))
                prop_core_clauses += int(p_ev.get("num", 0)) * int(b_ev.get("den", 1))

    for idx, cx_inp in enumerate(challenge.counterexample_inputs):
        base_failed = False
        try:
            base_cx = _execute_envelope_directly(base_envelope, base_artifact_root.resolve(), cx_inp)
            if base_cx.get("verified") is not True:
                base_failed = True
        except Exception:  # noqa: BLE001
            base_failed = True
            base_cx = None

        try:
            prop_cx = _execute_envelope_directly(prop_env, challenge.proposed_artifact_root.resolve(), cx_inp)
        except Exception as exc:  # noqa: BLE001
            return _reject("VERIFICATION_FAILED", f"candidate failed on counterexample #{idx}: {exc}", prop_ver)
        if prop_cx.get("verified") is not True:
            return _reject("VERIFICATION_FAILED", f"candidate unverified on counterexample #{idx}", prop_ver)
        if base_failed:
            fixed_counterexamples += 1
        elif base_cx is not None:
            if prop_cx.get("verdict") != base_cx.get("verdict"):
                return _reject("BEHAVIORAL_REGRESSION", f"counterexample #{idx} verdict conflict", prop_ver)
            if base_cx.get("verdict") == "UNSAT":
                base_unsat_steps += int(base_cx.get("proof_steps", 0))
                prop_unsat_steps += int(prop_cx.get("proof_steps", 0))

    # 5. Strict verified improvement gate.
    added_invariants = sorted(prop_invs - base_invs)
    step_reduction = base_unsat_steps - prop_unsat_steps
    core_reduced = prop_core_clauses < base_core_clauses
    strictly_improved = bool(added_invariants) or (step_reduction > 0) or core_reduced or (fixed_counterexamples > 0)
    if not strictly_improved:
        return _reject(
            "NO_VERIFIED_IMPROVEMENT",
            "candidate neither tightened invariants, reduced proof steps/core, nor fixed counterexamples",
            prop_ver,
        )

    # Seal promoted envelope with explicit supersedes link to base_sha.
    promoted = json.loads(canonical_envelope_bytes(prop_env).decode("utf-8"))
    promoted["provenance"]["supersedes"] = base_sha
    promoted["provenance"]["lineage_kind"] = "refined_challenge_upgrade"
    promoted = seal_capability_envelope(promoted)
    validate_capability_envelope(
        promoted,
        artifact_root=challenge.proposed_artifact_root.resolve(),
        require_verified_evidence=True,
    )

    metrics = {
        "added_invariants": added_invariants,
        "base_unsat_steps": base_unsat_steps,
        "proposed_unsat_steps": prop_unsat_steps,
        "step_reduction": step_reduction,
        "core_clause_ratio_improved": core_reduced,
        "fixed_counterexamples": fixed_counterexamples,
        "reference_inputs_verified": len(reference_inputs),
        "counterexample_inputs_verified": len(challenge.counterexample_inputs),
        "promoted_envelope_sha256": promoted["provenance"]["envelope_sha256"],
    }
    outcome_digest = canonical_sha256({
        "schema": CHALLENGE_RECORD_SCHEMA,
        "accepted": True,
        "target_identity": base_id,
        "base_version": base_ver,
        "proposed_version": prop_ver,
        "metrics": metrics,
        "challenger_repository": challenge.challenger_repository,
    })
    return ChallengeOutcome(
        accepted=True,
        target_identity=base_id,
        base_version=base_ver,
        proposed_version=prop_ver,
        rejection_reason=None,
        detail="challenge verified and promoted cleanly",
        promoted_envelope=promoted,
        metrics=metrics,
        challenge_digest=outcome_digest,
    )


def build_ifs_peer_envelopes(
    repo_root: Path | None = None,
    *,
    source_revision: str | None = None,
) -> dict[str, dict[str, Any]]:
    """Build and independently verify IFS Peer 2 (v1.0.0 & v1.1.0) and VL-64 Peer 3 envelopes."""
    root = (repo_root or Path(__file__).resolve().parent.parent).resolve()
    rev = source_revision or _git_head_revision(root)

    peer_art_path = root / "ifs_verify" / "peer_capabilities.py"
    cdcl_art_path = root / "ifs_verify" / "cdcl_rup_solver.py"
    peer_sha, peer_size = file_sha256(peer_art_path)
    cdcl_sha, cdcl_size = file_sha256(cdcl_art_path)

    # Real self-test CNF: minimal UNSAT XOR contradiction (3 vars, 4 clauses).
    sample_cnf = "p cnf 3 4\n1 2 0\n-1 2 0\n1 -2 0\n-1 -2 0\n"
    sample_cnf_sha = hashlib.sha256(sample_cnf.encode("ascii")).hexdigest()
    sample_encoding = {
        "schema": STRUCTURED_CNF_SCHEMA,
        "problem_id": "ifs-selftest-unsat-4c",
        "ambient_width": 8,
        "quotient_dimension": 2,
        "closure_rounds": 1,
        "generator_count": 2,
        "horizon": 2,
        "initial_projection": 0,
        "target_observation": 1,
        "source_digest": "1" * 64,
        "quotient_digest": "2" * 64,
        "dimacs_cnf": sample_cnf,
        "num_vars": 3,
        "num_clauses": 4,
        "cnf_sha256": sample_cnf_sha,
        "state_vars": [[1, 2]],
        "selector_vars": [[3]],
        "fixed_word": None,
        "navigable_proof": {"schema": "vl.navigable-proof.v1"},
        "problem_spec": {"width": 8, "generators": [], "observer_rows": [1], "initial_state": 0, "target_observation": 1, "horizon": 2},
        "encoding_digest": "3" * 64,
    }
    cand_v10 = solve_structured_cnf_v1_0(sample_encoding)
    cert_v10 = verify_proof_candidate_via_vl64(cand_v10)
    cand_v11 = solve_structured_cnf_v1_1(sample_encoding)
    cert_v11 = verify_proof_candidate_via_vl64(cand_v11)

    cnf_input_contract = {
        "schema": STRUCTURED_CNF_SCHEMA,
        "media_type": "application/json",
        "required_fields": [
            "ambient_width",
            "cnf_sha256",
            "dimacs_cnf",
            "encoding_digest",
            "problem_id",
            "problem_spec",
            "quotient_digest",
            "quotient_dimension",
            "schema",
            "source_digest",
        ],
        "field_types": {
            "ambient_width": "int",
            "cnf_sha256": "str",
            "dimacs_cnf": "str",
            "encoding_digest": "str",
            "problem_id": "str",
            "problem_spec": "dict",
            "quotient_digest": "str",
            "quotient_dimension": "int",
            "schema": "str",
            "source_digest": "str",
        },
        "required_invariants": ["content_addressed", "zero_float"],
    }
    cand_output_contract_base = {
        "schema": PROOF_CANDIDATE_SCHEMA,
        "media_type": "application/json",
        "provided_fields": [
            "ambient_width",
            "candidate_digest",
            "cnf_sha256",
            "decoded_control_word",
            "dimacs_cnf",
            "encoding_digest",
            "epistemic_status",
            "exact_q_evidence",
            "problem_id",
            "problem_spec",
            "proof_format",
            "proof_sha256",
            "proof_steps",
            "proof_text",
            "prover_version",
            "quotient_digest",
            "quotient_dimension",
            "satisfying_assignment",
            "schema",
            "source_digest",
            "verdict",
        ],
        "field_types": {
            "ambient_width": "int",
            "candidate_digest": "str",
            "cnf_sha256": "str",
            "decoded_control_word": "list",
            "dimacs_cnf": "str",
            "encoding_digest": "str",
            "epistemic_status": "str",
            "exact_q_evidence": "dict",
            "problem_id": "str",
            "problem_spec": "dict",
            "proof_format": "str",
            "proof_sha256": "str",
            "proof_steps": "int",
            "proof_text": "str",
            "prover_version": "str",
            "quotient_digest": "str",
            "quotient_dimension": "int",
            "satisfying_assignment": "dict",
            "schema": "str",
            "source_digest": "str",
            "verdict": "str",
        },
        "guaranteed_invariants": [
            "content_addressed",
            "deterministic",
            "exact_q_rational_evidence",
            "fail_closed",
            "zero_float",
        ],
    }

    peer2_v10 = seal_capability_envelope({
        "schema": CAPABILITY_ENVELOPE_SCHEMA,
        "identity": "ifs.rup-solver.exact-q-reducer",
        "version": "1.0.0",
        "source_repository": "Kier73/In-Formation-Space",
        "source_revision": rev,
        "intention": "solve_structured_cnf_with_rup_proof_and_exact_q_evidence",
        "input_contract": cnf_input_contract,
        "output_contract": cand_output_contract_base,
        "invariants": [
            "content_addressed",
            "deterministic",
            "exact_q_rational_evidence",
            "fail_closed",
            "zero_float",
        ],
        "dependencies": [],
        "executable_artifacts": [
            {
                "id": "ifs-peer2-rup-v1-0",
                "artifact_id": "ifs-peer2-rup-v1-0",
                "kind": "python_module",
                "path": "ifs_verify/peer_capabilities.py",
                "entrypoint": "solve_structured_cnf_v1_0",
                "sha256": peer_sha,
                "size_bytes": peer_size,
            },
            {
                "id": "ifs-cdcl-rup-solver-py",
                "artifact_id": "ifs-cdcl-rup-solver-py",
                "kind": "python_module",
                "path": "ifs_verify/cdcl_rup_solver.py",
                "entrypoint": "solve_cnf_rup",
                "sha256": cdcl_sha,
                "size_bytes": cdcl_size,
            },
        ],
        "verification_evidence": {
            "status": "VERIFIED",
            "verifier": "vld64.micro_proof.verify_unsat_proof",
            "evidence_digest": cert_v10["receipt_digest"],
            "checks_passed": 1,
            "test_vectors": [
                {
                    "name": "selftest-unsat-4c-rup",
                    "verdict": cert_v10["verdict"],
                    "proof_format": cert_v10["proof_format"],
                    "proof_steps": cert_v10["proof_steps"],
                    "vl64_receipt_digest": cert_v10["vl64_receipt"]["receipt_digest"],
                }
            ],
        },
        "resource_requirements": {
            "max_memory_mb": 64,
            "max_time_ms": 3000,
            "network_required": False,
            "external_packages": [],
        },
        "compatibility": {
            "python_min": "3.10",
            "platforms": ["linux", "macos", "windows"],
            "zero_float_wire": True,
            "protocol_version": CAPABILITY_ENVELOPE_SCHEMA,
        },
        "provenance": {
            "producer": "Kier73/In-Formation-Space",
            "created_by": "ifs_verify.capability_inheritance",
            "parent_capabilities": [],
            "lineage_kind": "atomic_peer",
            "supersedes": None,
        },
    })
    validate_capability_envelope(peer2_v10, artifact_root=root, require_verified_evidence=True)

    cand_output_contract_v11 = json.loads(canonical_envelope_bytes(cand_output_contract_base).decode("utf-8"))
    cand_output_contract_v11["guaranteed_invariants"] = sorted(
        {*cand_output_contract_v11["guaranteed_invariants"], "lrat_hint_indexed_proof"}
    )
    peer2_v11 = seal_capability_envelope({
        "schema": CAPABILITY_ENVELOPE_SCHEMA,
        "identity": "ifs.rup-solver.exact-q-reducer",
        "version": "1.1.0",
        "source_repository": "Kier73/In-Formation-Space",
        "source_revision": rev,
        "intention": "solve_structured_cnf_with_trimmed_lrat_proof_and_exact_q_evidence",
        "input_contract": cnf_input_contract,
        "output_contract": cand_output_contract_v11,
        "invariants": [
            "content_addressed",
            "deterministic",
            "exact_q_rational_evidence",
            "fail_closed",
            "lrat_hint_indexed_proof",
            "zero_float",
        ],
        "dependencies": [],
        "executable_artifacts": [
            {
                "id": "ifs-peer2-lrat-v1-1",
                "artifact_id": "ifs-peer2-lrat-v1-1",
                "kind": "python_module",
                "path": "ifs_verify/peer_capabilities.py",
                "entrypoint": "solve_structured_cnf_v1_1",
                "sha256": peer_sha,
                "size_bytes": peer_size,
            },
            {
                "id": "ifs-cdcl-lrat-solver-py",
                "artifact_id": "ifs-cdcl-lrat-solver-py",
                "kind": "python_module",
                "path": "ifs_verify/cdcl_rup_solver.py",
                "entrypoint": "solve_cnf_lrat_trimmed",
                "sha256": cdcl_sha,
                "size_bytes": cdcl_size,
            },
        ],
        "verification_evidence": {
            "status": "VERIFIED",
            "verifier": "vld64.micro_proof.verify_unsat_proof",
            "evidence_digest": cert_v11["receipt_digest"],
            "checks_passed": 1,
            "test_vectors": [
                {
                    "name": "selftest-unsat-4c-lrat",
                    "verdict": cert_v11["verdict"],
                    "proof_format": cert_v11["proof_format"],
                    "proof_steps": cert_v11["proof_steps"],
                    "vl64_receipt_digest": cert_v11["vl64_receipt"]["receipt_digest"],
                }
            ],
        },
        "resource_requirements": {
            "max_memory_mb": 64,
            "max_time_ms": 3000,
            "network_required": False,
            "external_packages": [],
        },
        "compatibility": {
            "python_min": "3.10",
            "platforms": ["linux", "macos", "windows"],
            "zero_float_wire": True,
            "protocol_version": CAPABILITY_ENVELOPE_SCHEMA,
        },
        "provenance": {
            "producer": "Kier73/In-Formation-Space",
            "created_by": "ifs_verify.capability_inheritance",
            "parent_capabilities": [],
            "lineage_kind": "refined_challenge_upgrade",
            "supersedes": peer2_v10["provenance"]["envelope_sha256"],
        },
    })
    validate_capability_envelope(peer2_v11, artifact_root=root, require_verified_evidence=True)

    # Peer 3: Independent VL-64 RUP/LRAT Verifier wrapper pinned to VL-64 commit 083fb60.
    peer3_v10 = seal_capability_envelope({
        "schema": CAPABILITY_ENVELOPE_SCHEMA,
        "identity": "vl64.unsat-proof.independent-verifier",
        "version": "1.0.0",
        "source_repository": "Kier73/VL-64",
        "source_revision": PINNED_VL64_REVISION,
        "intention": "independently_certify_unsat_or_sat_proof_via_vl64_micro_proof",
        "input_contract": {
            "schema": PROOF_CANDIDATE_SCHEMA,
            "media_type": "application/json",
            "required_fields": [
                "ambient_width",
                "candidate_digest",
                "cnf_sha256",
                "dimacs_cnf",
                "encoding_digest",
                "exact_q_evidence",
                "problem_id",
                "proof_format",
                "proof_sha256",
                "proof_text",
                "quotient_digest",
                "quotient_dimension",
                "satisfying_assignment",
                "schema",
                "source_digest",
                "verdict",
            ],
            "field_types": {
                "ambient_width": "int",
                "candidate_digest": "str",
                "cnf_sha256": "str",
                "dimacs_cnf": "str",
                "encoding_digest": "str",
                "exact_q_evidence": "dict",
                "problem_id": "str",
                "proof_format": "str",
                "proof_sha256": "str",
                "proof_text": "str",
                "quotient_digest": "str",
                "quotient_dimension": "int",
                "satisfying_assignment": "dict",
                "schema": "str",
                "source_digest": "str",
                "verdict": "str",
            },
            "required_invariants": ["content_addressed", "exact_q_rational_evidence", "zero_float"],
        },
        "output_contract": {
            "schema": CERTIFIED_VERDICT_SCHEMA,
            "media_type": "application/json",
            "provided_fields": [
                "ambient_width",
                "belnap_status",
                "candidate_digest",
                "cnf_sha256",
                "decoded_control_word",
                "encoding_digest",
                "epistemic_status",
                "exact_q_evidence",
                "problem_id",
                "proof_format",
                "proof_steps",
                "quotient_digest",
                "quotient_dimension",
                "receipt_digest",
                "schema",
                "source_digest",
                "verdict",
                "verified",
                "vl64_micro_proof_sha256",
                "vl64_receipt",
                "vl64_source_revision",
            ],
            "field_types": {
                "ambient_width": "int",
                "belnap_status": "str",
                "candidate_digest": "str",
                "cnf_sha256": "str",
                "decoded_control_word": "list",
                "encoding_digest": "str",
                "epistemic_status": "str",
                "exact_q_evidence": "dict",
                "problem_id": "str",
                "proof_format": "str",
                "proof_steps": "int",
                "quotient_digest": "str",
                "quotient_dimension": "int",
                "receipt_digest": "str",
                "schema": "str",
                "source_digest": "str",
                "verdict": "str",
                "verified": "bool",
                "vl64_micro_proof_sha256": "str",
                "vl64_receipt": "dict",
                "vl64_source_revision": "str",
            },
            "guaranteed_invariants": [
                "content_addressed",
                "deterministic",
                "exact_q_rational_evidence",
                "fail_closed",
                "independent_vl64_verified",
                "zero_float",
            ],
        },
        "invariants": [
            "content_addressed",
            "deterministic",
            "fail_closed",
            "independent_vl64_verified",
            "zero_float",
        ],
        "dependencies": [
            {
                "identity": "vl64.micro-proof-verifier",
                "optional": True,
                "version_constraint": ">=1.0.0,<2.0.0",
            }
        ],
        "executable_artifacts": [
            {
                "id": "vl64-independent-verifier-bridge",
                "artifact_id": "vl64-independent-verifier-bridge",
                "kind": "python_module",
                "path": "ifs_verify/peer_capabilities.py",
                "entrypoint": "verify_proof_candidate_via_vl64",
                "sha256": peer_sha,
                "size_bytes": peer_size,
            },
            {
                "id": "ifs-cdcl-support-module",
                "artifact_id": "ifs-cdcl-support-module",
                "kind": "python_module",
                "path": "ifs_verify/cdcl_rup_solver.py",
                "entrypoint": "parse_dimacs_cnf",
                "sha256": cdcl_sha,
                "size_bytes": cdcl_size,
            },
        ],
        "verification_evidence": {
            "status": "VERIFIED",
            "verifier": "vld64.micro_proof.verify_unsat_proof",
            "evidence_digest": canonical_sha256({
                "rup_receipt": cert_v10["receipt_digest"],
                "lrat_receipt": cert_v11["receipt_digest"],
                "vl64_micro_proof_sha256": PINNED_VL64_MICRO_PROOF_SHA256,
            }),
            "checks_passed": 2,
            "test_vectors": [
                {"name": "vl64-rup-selftest", "receipt_digest": cert_v10["vl64_receipt"]["receipt_digest"]},
                {"name": "vl64-lrat-selftest", "receipt_digest": cert_v11["vl64_receipt"]["receipt_digest"]},
            ],
        },
        "resource_requirements": {
            "max_memory_mb": 32,
            "max_time_ms": 1000,
            "network_required": False,
            "external_packages": [],
        },
        "compatibility": {
            "python_min": "3.10",
            "platforms": ["linux", "macos", "windows"],
            "zero_float_wire": True,
            "protocol_version": CAPABILITY_ENVELOPE_SCHEMA,
        },
        "provenance": {
            "producer": "Kier73/In-Formation-Space",
            "created_by": "ifs_verify.capability_inheritance",
            "parent_capabilities": [],
            "lineage_kind": "atomic_peer",
            "supersedes": None,
        },
    })
    validate_capability_envelope(peer3_v10, artifact_root=root, require_verified_evidence=True)

    return {
        "ifs.rup-solver.exact-q-reducer@1.0.0": peer2_v10,
        "ifs.rup-solver.exact-q-reducer@1.1.0": peer2_v11,
        "vl64.unsat-proof.independent-verifier@1.0.0": peer3_v10,
    }


def export_ifs_peer_capabilities(
    repo_root: Path | None = None,
    *,
    source_revision: str | None = None,
) -> dict[str, Path]:
    """Export IFS Peer 2 (v1.0.0 active + v1.1.0 upgrade candidate) and VL-64 Peer 3 manifests."""
    root = (repo_root or Path(__file__).resolve().parent.parent).resolve()
    cap_dir = root / "capabilities"
    cap_dir.mkdir(parents=True, exist_ok=True)
    # Keep challenge upgrade envelope in capabilities/proposals/ so baseline discovery sees v1.0.0 first.
    proposals_dir = cap_dir / "proposals"
    proposals_dir.mkdir(parents=True, exist_ok=True)

    envelopes = build_ifs_peer_envelopes(root, source_revision=source_revision)
    paths = {
        "peer2_v1_0": cap_dir / "ifs.rup-solver.exact-q-reducer.capability.json",
        "peer2_v1_1": proposals_dir / "ifs.rup-solver.exact-q-reducer.v1_1_0.capability.json",
        "peer3_v1_0": cap_dir / "vl64.unsat-proof.independent-verifier.capability.json",
    }
    write_canonical_json_lf(paths["peer2_v1_0"], envelopes["ifs.rup-solver.exact-q-reducer@1.0.0"])
    write_canonical_json_lf(paths["peer2_v1_1"], envelopes["ifs.rup-solver.exact-q-reducer@1.1.0"])
    write_canonical_json_lf(paths["peer3_v1_0"], envelopes["vl64.unsat-proof.independent-verifier@1.0.0"])
    return paths


__all__ = [
    "ALLOWED_TOP_LEVEL_KEYS",
    "CAPABILITY_ENVELOPE_SCHEMA",
    "CHALLENGE_RECORD_SCHEMA",
    "INHERITANCE_LOCK_SCHEMA",
    "PROVENANCE_LEDGER_SCHEMA",
    "REQUIRED_CAPABILITY_FIELDS",
    "ZERO_HASH",
    "CapabilityChallenge",
    "CapabilityExchangeHub",
    "CapabilityProtocolError",
    "ChallengeOutcome",
    "CompositionPlan",
    "MaterializedPackage",
    "PeerCapabilityRecord",
    "build_ifs_peer_envelopes",
    "canonical_envelope_bytes",
    "canonical_sha256",
    "compute_envelope_sha256",
    "contains_float",
    "evaluate_challenge",
    "export_ifs_peer_capabilities",
    "file_sha256",
    "materialize_capability",
    "parse_semver",
    "satisfies_version_constraint",
    "seal_capability_envelope",
    "validate_capability_envelope",
    "validate_dependency_dag",
    "verify_payload_against_contract",
    "write_canonical_json_lf",
]
