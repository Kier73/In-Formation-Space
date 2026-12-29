"""In-Formation-Space & VL-64 peer capability entrypoints for Experiment C.

Implements:
  - Peer 2 (`ifs.rup-solver.exact-q-reducer`, v1.0.0 RUP and v1.1.0 trimmed LRAT):
    Consumes `vl.structured-cnf-encoding.v1`, runs deterministic 1-UIP CDCL +
    exact-Q rational structural evidence reduction, and emits an UNVERIFIED
    prover claim (`ifs.proof-candidate.v1`). Cannot encode F_2^n dynamics and
    cannot independently certify its own proofs.

  - Peer 3 (`vl64.unsat-proof.independent-verifier`, v1.0.0):
    Consumes `ifs.proof-candidate.v1`, locates and SHA-256-verifies the real
    sibling `VL-64-main/src/vld64/micro_proof.py` zero-dependency verifier
    (`083fb608452c828aad0467874ec26c8413f02806`), independently checks every
    UNSAT RUP/LRAT proof via `vld64.micro_proof.verify_unsat_proof` (or checks
    every SAT assignment clause-by-clause via `vld64.micro_proof.parse_dimacs_cnf`),
    verifies exact-Q rational evidence well-formedness, and emits a
    WITNESS_GROUNDED cryptographic verdict (`vl.certified-reachability-verdict.v1`).
    Cannot encode dynamics and cannot search for proofs or assignments.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import sys
import types
from collections.abc import Mapping
from pathlib import Path
from typing import Any

# Support both package import (`ifs_verify.peer_capabilities`) and standalone
# materialized stage loading inside a target repository (`Navigable-Compute-main`).
try:
    from .cdcl_rup_solver import (
        compute_exact_q_evidence,
        solve_cnf_lrat_trimmed,
        solve_cnf_rup,
    )
except ImportError:  # pragma: no cover - exercised when materialized standalone
    _solver_path = Path(__file__).resolve().with_name("cdcl_rup_solver.py")
    _solver_spec = importlib.util.spec_from_file_location("_inherited_cdcl_rup_solver", str(_solver_path))
    if _solver_spec is None or _solver_spec.loader is None:
        raise ImportError(f"cannot locate sibling cdcl_rup_solver.py at {_solver_path}") from None
    _solver_mod = importlib.util.module_from_spec(_solver_spec)
    sys.modules[_solver_spec.name] = _solver_mod
    _solver_spec.loader.exec_module(_solver_mod)
    compute_exact_q_evidence = _solver_mod.compute_exact_q_evidence
    solve_cnf_lrat_trimmed = _solver_mod.solve_cnf_lrat_trimmed
    solve_cnf_rup = _solver_mod.solve_cnf_rup

STRUCTURED_CNF_SCHEMA = "vl.structured-cnf-encoding.v1"
PROOF_CANDIDATE_SCHEMA = "ifs.proof-candidate.v1"
CERTIFIED_VERDICT_SCHEMA = "vl.certified-reachability-verdict.v1"

PINNED_VL64_REVISION = "083fb608452c828aad0467874ec26c8413f02806"
PINNED_VL64_MICRO_PROOF_SHA256 = "c5c942802c9c196f00ce13e2d94806ae1802e011fc34ef2d3390510a74d3317a"


def _contains_float(value: Any) -> bool:
    if isinstance(value, float):
        return True
    if isinstance(value, Mapping):
        return any(_contains_float(k) or _contains_float(v) for k, v in value.items())
    if isinstance(value, (list, tuple)):
        return any(_contains_float(item) for item in value)
    return False


def _canon_sha256(obj: Any) -> str:
    if _contains_float(obj):
        raise ValueError("float values are forbidden on zero-float peer capability wire")
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _decode_control_word(
    assignment: Mapping[int, bool],
    selector_vars: list[list[int]],
    fixed_word: list[int] | None,
) -> list[int] | None:
    if fixed_word is not None:
        return [int(g) for g in fixed_word]
    if not selector_vars:
        return None
    word: list[int] = []
    for step_row in selector_vars:
        chosen = [g_idx for g_idx, var_id in enumerate(step_row) if assignment.get(var_id) is True]
        if len(chosen) != 1:
            return None
        word.append(chosen[0])
    return word


def _solve_structured_cnf(payload: Mapping[str, Any], *, trimmed_lrat: bool) -> dict[str, Any]:
    if not isinstance(payload, Mapping) or _contains_float(payload):
        raise ValueError("payload must be a zero-float mapping")
    if payload.get("schema") != STRUCTURED_CNF_SCHEMA:
        raise ValueError(f"expected schema {STRUCTURED_CNF_SCHEMA!r}")

    dimacs_cnf = payload.get("dimacs_cnf")
    if not isinstance(dimacs_cnf, str) or not dimacs_cnf.strip():
        raise ValueError("dimacs_cnf must be a non-empty string")
    expected_cnf_sha = payload.get("cnf_sha256")
    actual_cnf_sha = hashlib.sha256(dimacs_cnf.encode("ascii")).hexdigest()
    if expected_cnf_sha != actual_cnf_sha:
        raise ValueError("input dimacs_cnf SHA-256 mismatch")

    ambient_width = int(payload["ambient_width"])
    quotient_dimension = int(payload["quotient_dimension"])
    solve_res = solve_cnf_lrat_trimmed(dimacs_cnf) if trimmed_lrat else solve_cnf_rup(dimacs_cnf)
    exact_q = compute_exact_q_evidence(
        ambient_width=ambient_width,
        quotient_dimension=quotient_dimension,
        solve_res=solve_res,
    )

    assignment_str_keys: dict[str, bool] | None = None
    control_word: list[int] | None = None
    if solve_res.verdict == "SAT" and solve_res.assignment is not None:
        assignment_str_keys = {str(k): bool(v) for k, v in sorted(solve_res.assignment.items())}
        control_word = _decode_control_word(
            solve_res.assignment,
            list(payload.get("selector_vars", [])),
            payload.get("fixed_word"),
        )

    proof_sha256 = (
        hashlib.sha256(solve_res.proof_text.encode("ascii")).hexdigest()
        if solve_res.proof_text is not None
        else None
    )
    out: dict[str, Any] = {
        "schema": PROOF_CANDIDATE_SCHEMA,
        "problem_id": str(payload["problem_id"]),
        "prover_version": "1.1.0" if trimmed_lrat else "1.0.0",
        "epistemic_status": "PROVER_CLAIM_ONLY",
        "verdict": solve_res.verdict,
        "dimacs_cnf": dimacs_cnf,
        "cnf_sha256": actual_cnf_sha,
        "proof_format": solve_res.proof_format if solve_res.proof_format is not None else "sat-witness",
        "proof_text": solve_res.proof_text if solve_res.proof_text is not None else "",
        "proof_sha256": proof_sha256 if proof_sha256 is not None else ("0" * 64),
        "proof_steps": solve_res.emitted_steps,
        "satisfying_assignment": assignment_str_keys if assignment_str_keys is not None else {},
        "decoded_control_word": control_word if control_word is not None else [],
        "exact_q_evidence": exact_q,
        "encoding_digest": str(payload["encoding_digest"]),
        "source_digest": str(payload["source_digest"]),
        "quotient_digest": str(payload["quotient_digest"]),
        "ambient_width": ambient_width,
        "quotient_dimension": quotient_dimension,
        "problem_spec": dict(payload["problem_spec"]),
    }
    out["candidate_digest"] = _canon_sha256(out)
    return out


def solve_structured_cnf_v1_0(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Peer 2 v1.0.0 entrypoint: 1-UIP CDCL producing raw RUP proofs + exact-Q evidence."""
    return _solve_structured_cnf(payload, trimmed_lrat=False)


def solve_structured_cnf_v1_1(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Peer 2 v1.1.0 upgrade entrypoint: backward-trimmed core + hint-indexed LRAT + exact-Q evidence."""
    return _solve_structured_cnf(payload, trimmed_lrat=True)


def _locate_vl64_src_dir() -> Path:
    """Locate sibling `VL-64-main/src` directory containing `vld64/micro_proof.py`."""
    env_dir = os.environ.get("VL64_SRC_DIR")
    if env_dir:
        cand = Path(env_dir).resolve()
        if (cand / "vld64" / "micro_proof.py").is_file():
            return cand

    search_roots: list[Path] = [Path(__file__).resolve(), Path.cwd().resolve()]
    for entry in sys.path:
        if entry:
            try:
                search_roots.append(Path(entry).resolve())
            except OSError:
                continue

    seen: set[Path] = set()
    for base in search_roots:
        for parent in (base, *base.parents):
            if parent in seen:
                continue
            seen.add(parent)
            cand = parent / "VL-64-main" / "src"
            if (cand / "vld64" / "micro_proof.py").is_file():
                return cand
    raise FileNotFoundError(
        "unable to locate sibling VL-64-main/src/vld64/micro_proof.py (set VL64_SRC_DIR if relocated)"
    )


def _load_verified_vl64_micro_proof() -> tuple[Any, str]:
    """Load `vld64.micro_proof` from `VL-64-main` after verifying its exact pinned SHA-256."""
    src_dir = _locate_vl64_src_dir()
    pkg_dir = src_dir / "vld64"
    mp_path = pkg_dir / "micro_proof.py"
    mk_path = pkg_dir / "micro_kernel.py"
    mp_bytes = mp_path.read_bytes()
    actual_sha = hashlib.sha256(mp_bytes).hexdigest()
    if actual_sha != PINNED_VL64_MICRO_PROOF_SHA256:
        raise ValueError(
            f"VL-64 micro_proof.py SHA-256 mismatch: expected {PINNED_VL64_MICRO_PROOF_SHA256}, got {actual_sha}"
        )

    pkg_name = "_vl64_isolated_vld64"
    if pkg_name not in sys.modules:
        pkg = types.ModuleType(pkg_name)
        pkg.__path__ = [str(pkg_dir)]
        sys.modules[pkg_name] = pkg

    mk_mod_name = f"{pkg_name}.micro_kernel"
    if mk_mod_name not in sys.modules:
        mk_spec = importlib.util.spec_from_file_location(mk_mod_name, str(mk_path))
        if mk_spec is None or mk_spec.loader is None:
            raise ImportError(f"failed to load VL-64 micro_kernel from {mk_path}")
        mk_mod = importlib.util.module_from_spec(mk_spec)
        sys.modules[mk_mod_name] = mk_mod
        mk_spec.loader.exec_module(mk_mod)

    mp_mod_name = f"{pkg_name}.micro_proof"
    if mp_mod_name not in sys.modules:
        mp_spec = importlib.util.spec_from_file_location(mp_mod_name, str(mp_path))
        if mp_spec is None or mp_spec.loader is None:
            raise ImportError(f"failed to load VL-64 micro_proof from {mp_path}")
        mp_mod = importlib.util.module_from_spec(mp_spec)
        sys.modules[mp_mod_name] = mp_mod
        mp_spec.loader.exec_module(mp_mod)

    return sys.modules[mp_mod_name], actual_sha


def _validate_exact_q_evidence(ev: Any) -> None:
    if not isinstance(ev, Mapping) or _contains_float(ev):
        raise ValueError("exact_q_evidence must be a zero-float object")
    if ev.get("schema") != "ifs.exact-q-structural-evidence.v1":
        raise ValueError("unexpected exact_q_evidence schema")
    for ratio_key in (
        "quotient_compression_ratio",
        "clause_to_var_ratio",
        "core_clause_ratio",
        "proof_step_retention_ratio",
    ):
        r = ev.get(ratio_key)
        if not isinstance(r, Mapping) or type(r.get("num")) is not int or type(r.get("den")) is not int:
            raise ValueError(f"malformed rational entry exact_q_evidence.{ratio_key}")
        if r["den"] <= 0 or r["num"] < 0:
            raise ValueError(f"invalid rational bounds in exact_q_evidence.{ratio_key}")


def verify_proof_candidate_via_vl64(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Peer 3 entrypoint: zero-trust independent verification via VL-64 `vld64.micro_proof`.

    Independently certifies Peer 2's UNSAT RUP/LRAT proof via VL-64's <4KB
    fail-closed verifier (or checks every DIMACS clause for SAT witnesses),
    rejecting tampered, forged, or malformed proofs fail-closed.
    """
    if not isinstance(payload, Mapping) or _contains_float(payload):
        raise ValueError("payload must be a zero-float mapping")
    if payload.get("schema") != PROOF_CANDIDATE_SCHEMA:
        raise ValueError(f"expected schema {PROOF_CANDIDATE_SCHEMA!r}")

    dimacs_cnf = payload.get("dimacs_cnf")
    if not isinstance(dimacs_cnf, str) or not dimacs_cnf.strip():
        raise ValueError("dimacs_cnf must be non-empty")
    actual_cnf_sha = hashlib.sha256(dimacs_cnf.encode("ascii")).hexdigest()
    if payload.get("cnf_sha256") != actual_cnf_sha:
        raise ValueError("cnf_sha256 digest mismatch in proof candidate")

    _validate_exact_q_evidence(payload.get("exact_q_evidence"))
    verdict = payload.get("verdict")
    if verdict not in {"UNSAT", "SAT"}:
        raise ValueError(f"unsupported verdict: {verdict!r}")

    vl64_mp, mp_sha = _load_verified_vl64_micro_proof()
    vl64_receipt: dict[str, Any]

    if verdict == "UNSAT":
        proof_text = payload.get("proof_text")
        proof_format = payload.get("proof_format")
        if not isinstance(proof_text, str) or not proof_text.strip():
            raise ValueError("UNSAT candidate missing proof_text")
        if proof_format not in {"rup", "lrat"}:
            raise ValueError(f"UNSAT proof_format must be 'rup' or 'lrat', got {proof_format!r}")
        expected_proof_sha = hashlib.sha256(proof_text.encode("ascii")).hexdigest()
        if payload.get("proof_sha256") != expected_proof_sha:
            raise ValueError("proof_sha256 digest mismatch in UNSAT candidate")
        vl64_receipt = dict(vl64_mp.verify_unsat_proof(dimacs_cnf, proof_text, fmt=proof_format))
        if vl64_receipt.get("verified") is not True or vl64_receipt.get("status") != "VERIFIED":
            raise ValueError(
                f"VL-64 micro_proof REJECTED UNSAT proof ({proof_format}): {vl64_receipt.get('reason')}"
            )
    else:
        num_vars, clauses = vl64_mp.parse_dimacs_cnf(dimacs_cnf)
        raw_assign = payload.get("satisfying_assignment")
        if not isinstance(raw_assign, Mapping) or len(raw_assign) < num_vars:
            raise ValueError("SAT candidate missing complete satisfying_assignment")
        assign: dict[int, bool] = {}
        for var_id in range(1, num_vars + 1):
            val = raw_assign.get(str(var_id))
            if type(val) is not bool:
                raise ValueError(f"missing bool assignment for variable {var_id}")
            assign[var_id] = val
        for idx, clause in enumerate(clauses, start=1):
            sat_clause = any(
                (assign[abs(lit)] is True) if lit > 0 else (assign[abs(lit)] is False)
                for lit in clause
            )
            if not sat_clause:
                raise ValueError(f"SAT witness falsifies clause #{idx}")
        vl64_receipt = {
            "schema": "vl64.sat-witness-receipt.v1",
            "status": "VERIFIED",
            "verified": True,
            "format": "sat-witness",
            "num_vars": num_vars,
            "num_clauses": len(clauses),
            "steps": len(clauses),
            "cnf_digest": actual_cnf_sha,
            "assignment_digest": _canon_sha256(dict(raw_assign)),
        }
        vl64_receipt["receipt_digest"] = _canon_sha256(vl64_receipt)

    out: dict[str, Any] = {
        "schema": CERTIFIED_VERDICT_SCHEMA,
        "problem_id": str(payload["problem_id"]),
        "verdict": verdict,
        "verified": True,
        "epistemic_status": "WITNESS_GROUNDED",
        "belnap_status": "true",
        "proof_format": str(vl64_receipt["format"]),
        "proof_steps": int(vl64_receipt["steps"]),
        "cnf_sha256": actual_cnf_sha,
        "encoding_digest": str(payload["encoding_digest"]),
        "candidate_digest": str(payload["candidate_digest"]),
        "source_digest": str(payload["source_digest"]),
        "quotient_digest": str(payload["quotient_digest"]),
        "ambient_width": int(payload["ambient_width"]),
        "quotient_dimension": int(payload["quotient_dimension"]),
        "decoded_control_word": list(payload.get("decoded_control_word", [])),
        "exact_q_evidence": dict(payload["exact_q_evidence"]),
        "vl64_source_revision": PINNED_VL64_REVISION,
        "vl64_micro_proof_sha256": mp_sha,
        "vl64_receipt": vl64_receipt,
    }
    out["receipt_digest"] = _canon_sha256(out)
    return out


__all__ = [
    "CERTIFIED_VERDICT_SCHEMA",
    "PINNED_VL64_MICRO_PROOF_SHA256",
    "PINNED_VL64_REVISION",
    "PROOF_CANDIDATE_SCHEMA",
    "STRUCTURED_CNF_SCHEMA",
    "solve_structured_cnf_v1_0",
    "solve_structured_cnf_v1_1",
    "verify_proof_candidate_via_vl64",
]
