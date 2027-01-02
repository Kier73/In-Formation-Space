"""Navigable-Compute native peer capabilities (`vl.capability-envelope.v1`).

Provides two genuine executable peer capabilities grounded in Navigable-Compute's
exact GF(2) dual Krylov symbolic quotient (NCR-006) and all-lane navigable proof
architecture (NCR-024):

  1. `nc.quotient-obstruction.cnf-encoder` (Peer 1 for Experiment C):
     Compresses an n-bit affine dynamical control system over F_2^n via exact
     dual Krylov closure (`construct_symbolic_quotient`, verified independently by
     `verify_symbolic_quotient`), emits a `vl.navigable-proof.v1` quotient proof,
     and compiles the T-step existential reachability query into a canonical
     Tseitin-XOR DIMACS CNF (`vl.structured-cnf-encoding.v1`).
     Crucially, this peer ONLY constructs the compressed structural encoding;
     it has no SAT solver and emits no UNSAT refutation proof or VL-64 receipt.

  2. `nc.all-lane.navigable-proof-emitter`:
     Invokes `realize_lane` on a symbolic-quotient orbit navigation request and
     emits a verified zero-float `vl.navigable-proof.v1` envelope.
"""
from __future__ import annotations

import hashlib
import subprocess
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from .architect import LaneRequest, realize_lane
from .capability_registry import (
    CAPABILITY_ENVELOPE_SCHEMA,
    canonical_sha256,
    format_artifact_descriptor,
    seal_capability_envelope,
    validate_capability_envelope,
    write_canonical_json_lf,
)
from .symbolic_quotient import (
    AffineMap,
    SymbolicSource,
    construct_symbolic_quotient,
)
from .symbolic_quotient_verify import verify_symbolic_quotient
from .vl_proof import build_vl_proof, contains_float, encode_vl_proof, verify_vl_proof

AFFINE_REACHABILITY_INPUT_SCHEMA = "nc.affine-reachability-problem.v1"
STRUCTURED_CNF_OUTPUT_SCHEMA = "vl.structured-cnf-encoding.v1"
ALL_LANE_INPUT_SCHEMA = "nc.symbolic-orbit-request.v1"
ALL_LANE_OUTPUT_SCHEMA = "nc.navigable-proof-package.v1"


class _CNFBuilder:
    """Deterministic zero-float Tseitin DIMACS CNF encoder."""

    def __init__(self) -> None:
        self._next_var = 1
        self.clauses: list[tuple[int, ...]] = []

    def new_var(self) -> int:
        var = self._next_var
        self._next_var += 1
        return var

    @property
    def num_vars(self) -> int:
        return self._next_var - 1

    def add_clause(self, *lits: int) -> None:
        self.clauses.append(tuple(lits))

    def add_xor2(self, out_var: int, left: int, right: int, *, bias: int = 0, guard: tuple[int, ...] = ()) -> None:
        """Encode `guard -> (out_var = left XOR right XOR bias)` exactly."""
        if bias == 0:
            self.add_clause(*guard, -out_var, left, right)
            self.add_clause(*guard, -out_var, -left, -right)
            self.add_clause(*guard, out_var, -left, right)
            self.add_clause(*guard, out_var, left, -right)
        else:
            self.add_clause(*guard, out_var, left, right)
            self.add_clause(*guard, out_var, -left, -right)
            self.add_clause(*guard, -out_var, -left, right)
            self.add_clause(*guard, -out_var, left, -right)

    def add_linear_eq(
        self,
        out_var: int,
        inputs: list[int],
        *,
        bias: int,
        guard: tuple[int, ...] = (),
    ) -> None:
        """Encode `guard -> (out_var = bias XOR XOR_{v in inputs} v)` via binary Tseitin chain."""
        b = bias & 1
        if not inputs:
            self.add_clause(*guard, out_var if b else -out_var)
            return
        if len(inputs) == 1:
            x = inputs[0]
            if b == 0:
                self.add_clause(*guard, -out_var, x)
                self.add_clause(*guard, out_var, -x)
            else:
                self.add_clause(*guard, -out_var, -x)
                self.add_clause(*guard, out_var, x)
            return
        acc = inputs[0]
        for nxt in inputs[1:-1]:
            aux = self.new_var()
            self.add_xor2(aux, acc, nxt, bias=0)
            acc = aux
        self.add_xor2(out_var, acc, inputs[-1], bias=b, guard=guard)

    def add_xor_const(self, inputs: list[int], target_bit: int) -> None:
        """Encode `XOR_{v in inputs} v = target_bit` unconditionally."""
        t = target_bit & 1
        if not inputs:
            if t == 1:
                # Contradictory constant constraint 0 = 1 without emitting empty original clause.
                v = self.new_var()
                self.add_clause(v)
                self.add_clause(-v)
            return
        if len(inputs) == 1:
            self.add_clause(inputs[0] if t else -inputs[0])
            return
        acc = inputs[0]
        for nxt in inputs[1:-1]:
            aux = self.new_var()
            self.add_xor2(aux, acc, nxt, bias=0)
            acc = aux
        last = inputs[-1]
        if t == 0:
            # acc = last
            self.add_clause(-acc, last)
            self.add_clause(acc, -last)
        else:
            # acc != last
            self.add_clause(acc, last)
            self.add_clause(-acc, -last)

    def to_dimacs(self) -> str:
        lines = [f"p cnf {self.num_vars} {len(self.clauses)}"]
        for clause in self.clauses:
            lines.append(" ".join(str(lit) for lit in clause) + " 0")
        return "\n".join(lines) + "\n"


def _parse_symbolic_source(payload: Mapping[str, Any]) -> SymbolicSource:
    width = payload.get("width")
    if type(width) is not int or width < 2:
        raise ValueError("width must be an integer >= 2")
    raw_gens = payload.get("generators")
    if not isinstance(raw_gens, list) or len(raw_gens) < 1:
        raise ValueError("generators must be a non-empty list of affine maps")
    generators: list[AffineMap] = []
    for idx, g in enumerate(raw_gens):
        if not isinstance(g, Mapping):
            raise TypeError(f"generators[{idx}] must be a dict")
        rows = g.get("rows")
        bias = g.get("bias")
        if not isinstance(rows, list) or len(rows) != width or any(type(r) is not int for r in rows):
            raise ValueError(f"generators[{idx}].rows must be a list of {width} ints")
        if type(bias) is not int:
            raise ValueError(f"generators[{idx}].bias must be an int")
        generators.append(AffineMap(tuple(rows), bias))
    raw_obs = payload.get("observer_rows")
    if not isinstance(raw_obs, list) or len(raw_obs) < 1 or any(type(r) is not int for r in raw_obs):
        raise ValueError("observer_rows must be a non-empty list of ints")
    origin = payload.get("origin", "nc-peer-affine-reachability")
    if not isinstance(origin, str) or not origin.isascii() or not origin:
        raise ValueError("origin must be a non-empty ASCII string")
    return SymbolicSource(
        width=width,
        generators=tuple(generators),
        observer_rows=tuple(raw_obs),
        origin=origin,
    )


def encode_affine_reachability_to_cnf(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Peer 1 capability entrypoint: Krylov quotient reduction + Tseitin CNF encoding.

    Reduces an ambient F_2^n affine control reachability query to its minimal
    observable dual Krylov quotient F_2^d (`d <= n`), verifies the quotient
    independently, and compiles T-step reachability to `target_observation` into
    an exact DIMACS CNF. Does NOT solve the CNF or emit an UNSAT refutation.
    """
    if not isinstance(payload, Mapping) or contains_float(payload):
        raise ValueError("payload must be a zero-float mapping")
    if payload.get("schema") != AFFINE_REACHABILITY_INPUT_SCHEMA:
        raise ValueError(f"expected schema {AFFINE_REACHABILITY_INPUT_SCHEMA!r}")

    source = _parse_symbolic_source(payload)
    initial_state = payload.get("initial_state")
    if type(initial_state) is not int or not (0 <= initial_state < (1 << source.width)):
        raise ValueError("initial_state outside [0, 2^width)")
    target_obs = payload.get("target_observation")
    num_obs = len(source.observer_rows)
    if type(target_obs) is not int or not (0 <= target_obs < (1 << num_obs)):
        raise ValueError("target_observation outside [0, 2^len(observer_rows))")
    horizon = payload.get("horizon")
    if type(horizon) is not int or horizon < 1:
        raise ValueError("horizon must be an int >= 1")
    max_qdim = payload.get("max_quotient_dimension", 16)
    if type(max_qdim) is not int or max_qdim < 1:
        raise ValueError("max_quotient_dimension must be an int >= 1")

    word = payload.get("word")
    fixed_word: list[int] | None = None
    if word is not None:
        if (
            not isinstance(word, list)
            or len(word) != horizon
            or any(type(g) is not int or not (0 <= g < len(source.generators)) for g in word)
        ):
            raise ValueError("word must be None or a list of `horizon` valid generator indices")
        fixed_word = list(word)

    quotient = construct_symbolic_quotient(source, max_dimension=max_qdim)
    if not verify_symbolic_quotient(source, quotient):
        raise AssertionError("independent symbolic quotient verifier failed")

    q0 = quotient.project(initial_state)
    dim = quotient.dimension
    k_gens = len(quotient.operators)

    cnf = _CNFBuilder()
    state_vars: list[list[int]] = [
        [cnf.new_var() for _ in range(dim)]
        for _ in range(horizon + 1)
    ]
    selector_vars: list[list[int]] = []
    if fixed_word is None:
        for _t in range(horizon):
            s_row = [cnf.new_var() for _ in range(k_gens)]
            selector_vars.append(s_row)
            # Exactly one generator chosen at step t.
            cnf.add_clause(*s_row)
            for a in range(k_gens):
                for b in range(a + 1, k_gens):
                    cnf.add_clause(-s_row[a], -s_row[b])

    # Pin initial quotient projection q_0 = B x_0.
    for bit_i in range(dim):
        bit_val = (q0 >> bit_i) & 1
        cnf.add_clause(state_vars[0][bit_i] if bit_val else -state_vars[0][bit_i])

    # Encode quotient transition dynamics q_{t+1} = M_{g_t} q_t XOR c_{g_t}.
    for t in range(horizon):
        if fixed_word is not None:
            active_gens = [(fixed_word[t], ())]
        else:
            active_gens = [(g, (-selector_vars[t][g],)) for g in range(k_gens)]
        for g_idx, guard in active_gens:
            op = quotient.operators[g_idx]
            for out_bit in range(dim):
                row_mask = op.rows[out_bit]
                in_vars = [state_vars[t][j] for j in range(dim) if (row_mask >> j) & 1]
                bias_bit = (op.bias >> out_bit) & 1
                cnf.add_linear_eq(state_vars[t + 1][out_bit], in_vars, bias=bias_bit, guard=guard)

    # Encode final observer target D q_T = y*.
    for obs_idx, dec_mask in enumerate(quotient.observer_decoder):
        in_vars = [state_vars[horizon][j] for j in range(dim) if (dec_mask >> j) & 1]
        target_bit = (target_obs >> obs_idx) & 1
        cnf.add_xor_const(in_vars, target_bit)

    dimacs_cnf = cnf.to_dimacs()
    cnf_sha256 = hashlib.sha256(dimacs_cnf.encode("ascii")).hexdigest()

    vl_proof_env = build_vl_proof(
        lane="symbolic-quotient",
        independent_checker=True,
        source_digest=source.digest,
        proof_digest=quotient.digest,
        coordinate=horizon,
        summary={
            "ambient_width": source.width,
            "quotient_dimension": dim,
            "closure_rounds": quotient.closure_rounds,
            "generator_count": k_gens,
            "horizon": horizon,
            "num_vars": cnf.num_vars,
            "num_clauses": len(cnf.clauses),
        },
        payload={
            "initial_projection": q0,
            "target_observation": target_obs,
            "cnf_sha256": cnf_sha256,
            "basis_rows": list(quotient.basis_rows),
        },
    )
    raw_vl_proof = encode_vl_proof(vl_proof_env)
    if not verify_vl_proof(raw_vl_proof):
        raise AssertionError("emitted vl.navigable-proof.v1 failed self-verification")

    result: dict[str, Any] = {
        "schema": STRUCTURED_CNF_OUTPUT_SCHEMA,
        "problem_id": str(payload.get("problem_id", f"affine-{source.digest[:12]}")),
        "ambient_width": source.width,
        "quotient_dimension": dim,
        "closure_rounds": quotient.closure_rounds,
        "generator_count": k_gens,
        "horizon": horizon,
        "initial_projection": q0,
        "target_observation": target_obs,
        "source_digest": source.digest,
        "quotient_digest": quotient.digest,
        "dimacs_cnf": dimacs_cnf,
        "num_vars": cnf.num_vars,
        "num_clauses": len(cnf.clauses),
        "cnf_sha256": cnf_sha256,
        "state_vars": state_vars,
        "selector_vars": selector_vars,
        "fixed_word": fixed_word,
        "navigable_proof": vl_proof_env.to_dict(),
        "problem_spec": {
            "width": source.width,
            "generators": [{"rows": list(g.rows), "bias": g.bias} for g in source.generators],
            "observer_rows": list(source.observer_rows),
            "initial_state": initial_state,
            "target_observation": target_obs,
            "horizon": horizon,
        },
    }
    result["encoding_digest"] = canonical_sha256(result)
    return result


def verify_ambient_control_witness(
    problem_spec: Mapping[str, Any],
    control_word: list[int],
) -> bool:
    """Independently simulate `control_word` on the full ambient F_2^n SymbolicSource."""
    source = _parse_symbolic_source(problem_spec)
    state = int(problem_spec["initial_state"])
    target = int(problem_spec["target_observation"])
    horizon = int(problem_spec["horizon"])
    if len(control_word) != horizon:
        return False
    for g_idx in control_word:
        if type(g_idx) is not int or not (0 <= g_idx < len(source.generators)):
            return False
        state = source.generators[g_idx].apply(state)
    return source.observe(state) == target


def emit_symbolic_orbit_proof(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Second native peer capability: run `realize_lane('symbolic-quotient')` & emit vl.navigable-proof.v1."""
    if not isinstance(payload, Mapping) or contains_float(payload):
        raise ValueError("payload must be a zero-float mapping")
    if payload.get("schema") != ALL_LANE_INPUT_SCHEMA:
        raise ValueError(f"expected schema {ALL_LANE_INPUT_SCHEMA!r}")
    source = _parse_symbolic_source(payload)
    initial = payload.get("initial_state")
    word = payload.get("word")
    repetitions = payload.get("repetitions")
    if type(initial) is not int or not (0 <= initial < (1 << source.width)):
        raise ValueError("initial_state out of range")
    if not isinstance(word, list) or not word or any(type(i) is not int for i in word):
        raise ValueError("word must be a non-empty list of generator indices")
    if type(repetitions) is not int or repetitions < 0:
        raise ValueError("repetitions must be a non-negative int")

    realization = realize_lane(
        LaneRequest(
            "symbolic-quotient",
            {
                "source": source,
                "initial": initial,
                "word": tuple(word),
                "repetitions": repetitions,
            },
        )
    )
    vl_proof = realization.to_vl_proof(coordinate=repetitions)
    if not verify_vl_proof(encode_vl_proof(vl_proof)):
        raise AssertionError("vl.navigable-proof.v1 verification failed")
    res_obj = realization.result
    out = {
        "schema": ALL_LANE_OUTPUT_SCHEMA,
        "lane": realization.lane,
        "independent_checker": realization.independent_checker,
        "observed_decimal": res_obj.observed_decimal,
        "final_projection_decimal": res_obj.final_projection_decimal,
        "source_digest": vl_proof.source_digest,
        "proof_digest": vl_proof.proof_digest,
        "navigable_proof": vl_proof.to_dict(),
    }
    if payload.get("emit_step_cnf") is True:
        step_cnf = encode_affine_reachability_to_cnf(
            {
                "schema": AFFINE_REACHABILITY_INPUT_SCHEMA,
                "problem_id": str(payload.get("problem_id", "nc-orbit-step-cnf")),
                "width": source.width,
                "generators": [
                    {"rows": list(g.rows), "bias": g.bias} for g in source.generators
                ],
                "observer_rows": list(source.observer_rows),
                "initial_state": initial,
                "target_observation": int(res_obj.observed_decimal),
                "horizon": len(word),
                "word": list(word),
            }
        )
        out["step_cnf_encoding"] = step_cnf
    out["package_digest"] = canonical_sha256(out)
    return out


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


def build_nc_peer_envelopes(
    repo_root: Path | None = None,
    *,
    source_revision: str | None = None,
) -> list[dict[str, Any]]:
    """Build and verify Navigable-Compute's canonical `vl.capability-envelope.v1` manifests."""
    root = (repo_root or Path(__file__).resolve().parent.parent).resolve()
    rev = source_revision or _git_head_revision(root)

    # Self-test vector 1: 8-bit coupled parity-preserving system -> 3D quotient -> CNF.
    sample_reach = {
        "schema": AFFINE_REACHABILITY_INPUT_SCHEMA,
        "problem_id": "nc-selftest-parity-8bit",
        "width": 8,
        "generators": [
            {
                "rows": [0b00000010, 0b00000100, 0b00000001, 0b00010000, 0b00100000, 0b01000000, 0b10000000, 0b00001000],
                "bias": 0b00000000,
            },
            {
                "rows": [0b00000100, 0b00000001, 0b00000010, 0b00001000, 0b00010000, 0b00100000, 0b01000000, 0b10000000],
                "bias": 0b00000110,
            },
        ],
        "observer_rows": [0b00000111],
        "initial_state": 0b00000001,
        "target_observation": 0,
        "horizon": 3,
    }
    enc_out = encode_affine_reachability_to_cnf(sample_reach)
    vec1_digest = canonical_sha256({"in": sample_reach, "encoding_digest": enc_out["encoding_digest"]})

    encoder_artifact = format_artifact_descriptor(
        artifact_id="nc-quotient-cnf-encoder-py",
        kind="python_callable",
        rel_path="navigable_compute/peer_capabilities.py",
        entrypoint="navigable_compute.peer_capabilities:encode_affine_reachability_to_cnf",
        root=root,
        pythonpath=["."],
    )
    encoder_envelope = seal_capability_envelope({
        "schema": CAPABILITY_ENVELOPE_SCHEMA,
        "identity": "nc.quotient-obstruction.cnf-encoder",
        "version": "1.0.0",
        "source_repository": "Kier73/Navigable-Compute",
        "source_revision": rev,
        "intention": "encode_affine_reachability_obstruction_to_cnf",
        "input_contract": {
            "schema": AFFINE_REACHABILITY_INPUT_SCHEMA,
            "media_type": "application/json",
            "required_fields": [
                "generators",
                "horizon",
                "initial_state",
                "observer_rows",
                "schema",
                "target_observation",
                "width",
            ],
            "field_types": {
                "generators": "list",
                "horizon": "int",
                "initial_state": "int",
                "observer_rows": "list",
                "schema": "str",
                "target_observation": "int",
                "width": "int",
            },
            "required_invariants": ["zero_float"],
        },
        "output_contract": {
            "schema": STRUCTURED_CNF_OUTPUT_SCHEMA,
            "media_type": "application/json",
            "provided_fields": [
                "ambient_width",
                "cnf_sha256",
                "dimacs_cnf",
                "encoding_digest",
                "generator_count",
                "horizon",
                "navigable_proof",
                "num_clauses",
                "num_vars",
                "problem_id",
                "problem_spec",
                "quotient_digest",
                "quotient_dimension",
                "schema",
                "selector_vars",
                "source_digest",
                "state_vars",
            ],
            "field_types": {
                "ambient_width": "int",
                "cnf_sha256": "str",
                "dimacs_cnf": "str",
                "encoding_digest": "str",
                "generator_count": "int",
                "horizon": "int",
                "navigable_proof": "dict",
                "num_clauses": "int",
                "num_vars": "int",
                "problem_id": "str",
                "problem_spec": "dict",
                "quotient_digest": "str",
                "quotient_dimension": "int",
                "schema": "str",
                "selector_vars": "list",
                "source_digest": "str",
                "state_vars": "list",
            },
            "guaranteed_invariants": [
                "content_addressed",
                "deterministic",
                "exact_gf2_krylov_quotient",
                "fail_closed",
                "zero_float",
            ],
        },
        "invariants": [
            "content_addressed",
            "deterministic",
            "exact_gf2_krylov_quotient",
            "fail_closed",
            "zero_float",
        ],
        "dependencies": [],
        "executable_artifacts": [encoder_artifact],
        "verification_evidence": {
            "status": "VERIFIED",
            "verifier": "navigable_compute.verify_symbolic_quotient+verify_vl_proof",
            "evidence_digest": vec1_digest,
            "checks_passed": 2,
            "test_vectors": [
                {
                    "name": "parity-preserving-8bit-to-3d-quotient",
                    "ambient_width": 8,
                    "quotient_dimension": enc_out["quotient_dimension"],
                    "num_vars": enc_out["num_vars"],
                    "num_clauses": enc_out["num_clauses"],
                    "cnf_sha256": enc_out["cnf_sha256"],
                }
            ],
        },
        "resource_requirements": {
            "max_memory_mb": 64,
            "max_time_ms": 2000,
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
            "producer": "Kier73/Navigable-Compute",
            "created_by": "navigable_compute.peer_capabilities",
            "parent_capabilities": [],
            "lineage_kind": "atomic_peer",
            "supersedes": None,
        },
    })
    validate_capability_envelope(encoder_envelope, artifact_root=root, require_verified_evidence=True)

    # Self-test vector 2: symbolic-quotient lane orbit jump proof emitter.
    sample_orbit = {
        "schema": ALL_LANE_INPUT_SCHEMA,
        "width": 4,
        "generators": [{"rows": [0b0010, 0b0100, 0b1000, 0b0001], "bias": 0}],
        "observer_rows": [0b1111],
        "initial_state": 0b0101,
        "word": [0],
        "repetitions": 1000000007,
    }
    orbit_out = emit_symbolic_orbit_proof(sample_orbit)
    vec2_digest = canonical_sha256({"in": sample_orbit, "package_digest": orbit_out["package_digest"]})

    orbit_artifact = format_artifact_descriptor(
        artifact_id="nc-all-lane-proof-emitter-py",
        kind="python_callable",
        rel_path="navigable_compute/peer_capabilities.py",
        entrypoint="navigable_compute.peer_capabilities:emit_symbolic_orbit_proof",
        root=root,
        pythonpath=["."],
    )
    orbit_envelope = seal_capability_envelope({
        "schema": CAPABILITY_ENVELOPE_SCHEMA,
        "identity": "nc.all-lane.navigable-proof-emitter",
        "version": "1.0.0",
        "source_repository": "Kier73/Navigable-Compute",
        "source_revision": rev,
        "intention": "emit_verified_symbolic_quotient_orbit_proof",
        "input_contract": {
            "schema": ALL_LANE_INPUT_SCHEMA,
            "media_type": "application/json",
            "required_fields": [
                "generators",
                "initial_state",
                "observer_rows",
                "repetitions",
                "schema",
                "width",
                "word",
            ],
            "field_types": {
                "generators": "list",
                "initial_state": "int",
                "observer_rows": "list",
                "repetitions": "int",
                "schema": "str",
                "width": "int",
                "word": "list",
            },
            "required_invariants": ["zero_float"],
        },
        "output_contract": {
            "schema": ALL_LANE_OUTPUT_SCHEMA,
            "media_type": "application/json",
            "provided_fields": [
                "final_projection_decimal",
                "independent_checker",
                "lane",
                "navigable_proof",
                "observed_decimal",
                "package_digest",
                "proof_digest",
                "schema",
                "source_digest",
            ],
            "field_types": {
                "final_projection_decimal": "str",
                "independent_checker": "bool",
                "lane": "str",
                "navigable_proof": "dict",
                "observed_decimal": "str",
                "package_digest": "str",
                "proof_digest": "str",
                "schema": "str",
                "source_digest": "str",
            },
            "guaranteed_invariants": [
                "content_addressed",
                "deterministic",
                "exact_gf2_krylov_quotient",
                "fail_closed",
                "zero_float",
            ],
        },
        "invariants": [
            "content_addressed",
            "deterministic",
            "exact_gf2_krylov_quotient",
            "fail_closed",
            "zero_float",
        ],
        "dependencies": [
            {
                "identity": "nc.quotient-obstruction.cnf-encoder",
                "version_constraint": ">=1.0.0,<2.0.0",
            }
        ],
        "executable_artifacts": [orbit_artifact],
        "verification_evidence": {
            "status": "VERIFIED",
            "verifier": "navigable_compute.realize_lane+verify_vl_proof",
            "evidence_digest": vec2_digest,
            "checks_passed": 2,
            "test_vectors": [
                {
                    "name": "4bit-cyclic-orbit-1e9+7",
                    "observed_decimal": orbit_out["observed_decimal"],
                    "proof_digest": orbit_out["proof_digest"],
                }
            ],
        },
        "resource_requirements": {
            "max_memory_mb": 64,
            "max_time_ms": 2000,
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
            "producer": "Kier73/Navigable-Compute",
            "created_by": "navigable_compute.peer_capabilities",
            "parent_capabilities": [],
            "lineage_kind": "atomic_peer",
            "supersedes": None,
        },
    })
    validate_capability_envelope(orbit_envelope, artifact_root=root, require_verified_evidence=True)
    return [encoder_envelope, orbit_envelope]


def export_nc_peer_capabilities(
    repo_root: Path | None = None,
    *,
    source_revision: str | None = None,
) -> list[Path]:
    """Write Navigable-Compute's verified peer capabilities to `capabilities/*.capability.json`."""
    root = (repo_root or Path(__file__).resolve().parent.parent).resolve()
    out_dir = root / "capabilities"
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for env in build_nc_peer_envelopes(root, source_revision=source_revision):
        out_path = out_dir / f"{env['identity']}.capability.json"
        write_canonical_json_lf(out_path, env)
        written.append(out_path)
    return written


__all__ = [
    "AFFINE_REACHABILITY_INPUT_SCHEMA",
    "ALL_LANE_INPUT_SCHEMA",
    "ALL_LANE_OUTPUT_SCHEMA",
    "STRUCTURED_CNF_OUTPUT_SCHEMA",
    "build_nc_peer_envelopes",
    "emit_symbolic_orbit_proof",
    "encode_affine_reachability_to_cnf",
    "export_nc_peer_capabilities",
    "verify_ambient_control_witness",
]
