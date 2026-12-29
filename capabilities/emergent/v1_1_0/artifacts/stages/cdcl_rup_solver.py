"""Zero-dependency, zero-float 1-UIP CDCL solver with RUP and trimmed LRAT emission.

Implements Peer 2's exact proof-emitting CNF solver and exact-Q rational
structural evidence reducer for In-Formation-Space:
  - v1.0.0 (`solve_cnf_rup`): deterministic 1-UIP CDCL emitting standard RUP proofs
    verifiable independently by VL-64 (`vld64.micro_proof.verify_rup`).
  - v1.1.0 (`solve_cnf_lrat_trimmed`): deterministic 1-UIP CDCL with exact
    antecedent-filtered LRAT hint chains and backward core trimming, emitting
    compact hint-indexed LRAT proofs verifiable independently by VL-64
    (`vld64.micro_proof.verify_lrat`).

Governing equations:
  1. Unit propagation invariant: every non-decision literal l on trail T has a
     clause reason R(l) in DB where every x in R(l) \\ {l} is falsified before l.
  2. Exact LRAT hint chain H(C) for derived clause C:
     replaying unit propagation under partial assignment ~C over H(C) visits
     zero already-satisfied clauses, makes every h in H(C)[:-1] strictly unit,
     and falsifies H(C)[-1] at the exact final hint.
  3. Backward core closure:
     Core = lfp(S -> S U union_{c in S} Hints(c)) starting from {cid_empty}.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from fractions import Fraction
from typing import Any


class CNFParseError(ValueError):
    """Raised on malformed DIMACS CNF input."""


def exact_q_dict(numerator: int, denominator: int) -> dict[str, int]:
    """Represent an exact rational p/q as reduced zero-float `{num, den}`."""
    if type(numerator) is not int or type(denominator) is not int or denominator <= 0:
        raise ValueError("exact_q_dict requires integer numerator and positive integer denominator")
    frac = Fraction(numerator, denominator)
    return {"num": frac.numerator, "den": frac.denominator}


def parse_dimacs_cnf(cnf_text: str) -> tuple[int, list[tuple[int, ...]]]:
    """Strictly parse DIMACS CNF text into `(num_vars, clauses)`."""
    if not isinstance(cnf_text, str):
        raise CNFParseError("DIMACS CNF must be a string")
    num_vars = -1
    expected_clauses = -1
    clauses: list[tuple[int, ...]] = []
    cur: list[int] = []
    for raw_line in cnf_text.splitlines():
        parts = raw_line.split()
        if not parts or parts[0] == "c":
            continue
        if parts[0] == "p":
            if num_vars >= 0 or len(parts) != 4 or parts[1] != "cnf":
                raise CNFParseError("invalid or duplicate DIMACS header")
            num_vars = int(parts[2])
            expected_clauses = int(parts[3])
            if num_vars < 0 or expected_clauses < 0:
                raise CNFParseError("negative DIMACS header counts")
            continue
        if num_vars < 0:
            raise CNFParseError("clause appeared before DIMACS header")
        for tok in parts:
            lit = int(tok)
            if lit == 0:
                clauses.append(tuple(cur))
                cur = []
            else:
                if abs(lit) > num_vars:
                    raise CNFParseError(f"literal {lit} exceeds declared num_vars={num_vars}")
                cur.append(lit)
    if num_vars < 0 or cur or len(clauses) != expected_clauses:
        raise CNFParseError("incomplete DIMACS CNF or clause count mismatch")
    return num_vars, clauses


def _normalize_clause(lits: tuple[int, ...]) -> tuple[int, ...] | None:
    """Deduplicate literals preserving first appearance; return None for tautologies."""
    seen: dict[int, None] = {}
    for lit in lits:
        if -lit in seen:
            return None
        seen[lit] = None
    return tuple(seen.keys())


def _compute_minimal_lrat_hints(
    clause_db: dict[int, tuple[int, ...]],
    derived_clause: tuple[int, ...],
    candidate_ids: list[int],
) -> list[int]:
    """Compute a strictly valid, minimal LRAT hint chain for `derived_clause`.

    Replays unit propagation under the negation of `derived_clause` over
    `candidate_ids`, then walks backward from the triggered conflict clause to
    keep only hints strictly required to derive that conflict.
    """
    assumptions = {-lit for lit in derived_clause}
    assign: dict[int, bool] = {}
    for lit in assumptions:
        assign[lit] = True
        assign[-lit] = False

    # Deduplicate candidate_ids while preserving causal order.
    ordered_cands: list[int] = []
    seen_cids: set[int] = set()
    for cid in candidate_ids:
        if cid in clause_db and cid not in seen_cids:
            seen_cids.add(cid)
            ordered_cands.append(cid)

    prop_reason: dict[int, int] = {}
    prop_order: list[int] = []
    conflict_cid: int | None = None

    # Fixed-point unit propagation over candidate_ids.
    changed = True
    while changed and conflict_cid is None:
        changed = False
        for cid in ordered_cands:
            clause = clause_db[cid]
            satisfied = False
            unassigned: list[int] = []
            for lit in clause:
                val = assign.get(lit)
                if val is True:
                    satisfied = True
                    break
                if val is None:
                    unassigned.append(lit)
            if satisfied:
                continue
            if not unassigned:
                conflict_cid = cid
                break
            if len(unassigned) == 1:
                u = unassigned[0]
                assign[u] = True
                assign[-u] = False
                prop_reason[u] = cid
                prop_order.append(cid)
                changed = True

    if conflict_cid is None:
        raise RuntimeError("failed to construct LRAT hint chain for derived RUP clause")

    # Backward slice from conflict_cid to eliminate unused propagations.
    needed: set[int] = {conflict_cid}
    worklist = [conflict_cid]
    while worklist:
        cur_cid = worklist.pop()
        for lit in clause_db[cur_cid]:
            # lit is falsified in cur_cid, so -lit is True.
            neg = -lit
            if neg in assumptions:
                continue
            reason_cid = prop_reason.get(neg)
            if reason_cid is not None and reason_cid not in needed:
                needed.add(reason_cid)
                worklist.append(reason_cid)

    return [cid for cid in prop_order if cid in needed] + [conflict_cid]


@dataclass(frozen=True)
class CDCLSolveResult:
    """Deterministic result from the 1-UIP CDCL prover."""

    verdict: str
    num_vars: int
    num_clauses: int
    assignment: dict[int, bool] | None
    decisions: int
    conflicts: int
    raw_derived_steps: int
    emitted_steps: int
    proof_format: str | None
    proof_text: str | None
    core_original_clauses: int


class _CDCLProver:
    """Deterministic 1-UIP CDCL prover recording exact LRAT antecedent chains."""

    def __init__(self, num_vars: int, raw_clauses: list[tuple[int, ...]]) -> None:
        self.num_vars = num_vars
        self.num_orig = len(raw_clauses)
        self.clause_db: dict[int, tuple[int, ...]] = {}
        self.next_cid = self.num_orig + 1

        # Solver state
        self.assign: dict[int, bool] = {}  # var -> bool
        self.level: dict[int, int] = {}  # var -> decision level
        self.reason: dict[int, int | None] = {}  # var -> clause id or None (decision)
        self.trail: list[int] = []  # assigned literals in chronological order
        self.trail_lim: list[int] = []  # trail index where each decision level starts
        self.prop_head = 0

        self.decisions = 0
        self.conflicts = 0
        self.derived: list[tuple[int, tuple[int, ...], list[int]]] = []
        self.empty_cid: int | None = None

        # Variable occurrence counts for deterministic branching priority
        self.var_score: Counter[int] = Counter()
        self.initial_empty_cid: int | None = None

        for idx, raw in enumerate(raw_clauses, start=1):
            norm = _normalize_clause(raw)
            if norm is None:
                continue
            self.clause_db[idx] = norm
            if not norm and self.initial_empty_cid is None:
                self.initial_empty_cid = idx
            for lit in norm:
                self.var_score[abs(lit)] += 1

    def _lit_val(self, lit: int) -> bool | None:
        v = self.assign.get(abs(lit))
        if v is None:
            return None
        return v if lit > 0 else (not v)

    def _cur_level(self) -> int:
        return len(self.trail_lim)

    def _enqueue(self, lit: int, reason_cid: int | None) -> None:
        var = abs(lit)
        self.assign[var] = lit > 0
        self.level[var] = self._cur_level()
        self.reason[var] = reason_cid
        self.trail.append(lit)

    def _propagate(self) -> int | None:
        """Exhaustive deterministic unit propagation; returns conflicting clause ID or None."""
        while True:
            progressed = False
            for cid, clause in self.clause_db.items():
                satisfied = False
                unassigned: list[int] = []
                for lit in clause:
                    val = self._lit_val(lit)
                    if val is True:
                        satisfied = True
                        break
                    if val is None:
                        unassigned.append(lit)
                if satisfied:
                    continue
                if not unassigned:
                    return cid
                if len(unassigned) == 1:
                    self._enqueue(unassigned[0], cid)
                    progressed = True
            if not progressed:
                return None

    def _collect_level0_reasons(self, literals: set[int]) -> list[int]:
        """Collect causal level-0 reason clause IDs justifying falsified literals."""
        # Gather all level-0 trail reason clauses in trail order up to the last needed.
        level0_limit = self.trail_lim[0] if self.trail_lim else len(self.trail)
        cids: list[int] = []
        for lit in self.trail[:level0_limit]:
            rc = self.reason.get(abs(lit))
            if rc is not None:
                cids.append(rc)
        return cids

    def _analyze_1uip(self, conflict_cid: int) -> tuple[tuple[int, ...], int, list[int]]:
        """1-UIP conflict analysis returning `(learned_clause, backjump_level, hint_candidates)`."""
        cur_lvl = self._cur_level()
        seen_vars: set[int] = set()
        learned_lits: list[int] = []
        resolution_cids_rev: list[int] = [conflict_cid]
        counter = 0

        # Seed with conflict clause literals.
        for lit in self.clause_db[conflict_cid]:
            var = abs(lit)
            if var not in seen_vars:
                seen_vars.add(var)
                if self.level[var] == cur_lvl:
                    counter += 1
                elif self.level[var] > 0:
                    learned_lits.append(lit)

        idx = len(self.trail) - 1
        uip_lit = 0
        while counter > 0:
            while abs(self.trail[idx]) not in seen_vars:
                idx -= 1
            p_lit = self.trail[idx]
            p_var = abs(p_lit)
            idx -= 1
            counter -= 1
            if counter == 0:
                uip_lit = -p_lit
                break
            rc = self.reason[p_var]
            if rc is None:
                uip_lit = -p_lit
                break
            resolution_cids_rev.append(rc)
            for lit in self.clause_db[rc]:
                var = abs(lit)
                if var not in seen_vars:
                    seen_vars.add(var)
                    if self.level[var] == cur_lvl:
                        counter += 1
                    elif self.level[var] > 0:
                        learned_lits.append(lit)

        learned = (uip_lit, *learned_lits)
        back_lvl = max((self.level[abs(lit)] for lit in learned_lits), default=0)

        # Build causal candidate hint list: level-0 reasons in forward order + reversed resolution chain.
        cand_ids = self._collect_level0_reasons(set(learned)) + list(reversed(resolution_cids_rev))
        hints = _compute_minimal_lrat_hints(self.clause_db, learned, cand_ids)
        return learned, back_lvl, hints

    def _backjump(self, target_level: int) -> None:
        while len(self.trail_lim) > target_level:
            lim = self.trail_lim.pop()
            while len(self.trail) > lim:
                lit = self.trail.pop()
                var = abs(lit)
                self.assign.pop(var, None)
                self.level.pop(var, None)
                self.reason.pop(var, None)

    def _pick_decision_literal(self) -> int | None:
        """Deterministic decision heuristic: highest activity/occurrence unassigned variable."""
        best_var = 0
        best_score = -1
        for var in range(1, self.num_vars + 1):
            if var not in self.assign:
                score = self.var_score.get(var, 0)
                if score > best_score:
                    best_score = score
                    best_var = var
        if best_var == 0:
            return None
        return best_var

    def _record_derived(self, clause: tuple[int, ...], hints: list[int]) -> int:
        cid = self.next_cid
        self.next_cid += 1
        self.clause_db[cid] = clause
        self.derived.append((cid, clause, hints))
        for lit in clause:
            self.var_score[abs(lit)] += 2
        return cid

    def solve(self) -> str:
        """Run deterministic 1-UIP CDCL until SAT or UNSAT."""
        if self.initial_empty_cid is not None:
            cid = self._record_derived((), [self.initial_empty_cid])
            self.empty_cid = cid
            return "UNSAT"

        while True:
            conflict_cid = self._propagate()
            if conflict_cid is not None:
                self.conflicts += 1
                if self._cur_level() == 0:
                    cand_ids = self._collect_level0_reasons(set()) + [conflict_cid]
                    hints = _compute_minimal_lrat_hints(self.clause_db, (), cand_ids)
                    self.empty_cid = self._record_derived((), hints)
                    return "UNSAT"
                learned, back_lvl, hints = self._analyze_1uip(conflict_cid)
                learned_cid = self._record_derived(learned, hints)
                self._backjump(back_lvl)
                # Assert 1-UIP literal (learned[0]) at back_lvl.
                self._enqueue(learned[0], learned_cid)
            else:
                dec_lit = self._pick_decision_literal()
                if dec_lit is None:
                    return "SAT"
                self.decisions += 1
                self.trail_lim.append(len(self.trail))
                self._enqueue(dec_lit, None)

    def format_rup(self) -> tuple[str, int]:
        """Emit all derived clauses in standard RUP format (untrimmed)."""
        lines = []
        for _cid, clause, _hints in self.derived:
            if clause:
                lines.append(" ".join(str(lit) for lit in clause) + " 0")
            else:
                lines.append("0")
        return "\n".join(lines) + "\n", len(lines)

    def format_trimmed_lrat(self) -> tuple[str, int, int]:
        """Backward-trim derived clauses from empty_cid and emit compact monotonic LRAT."""
        if self.empty_cid is None:
            raise RuntimeError("cannot emit LRAT proof for non-UNSAT result")

        derived_map = {cid: (clause, hints) for cid, clause, hints in self.derived}
        needed: set[int] = {self.empty_cid}
        stack = [self.empty_cid]
        core_orig: set[int] = set()
        while stack:
            cur = stack.pop()
            if cur <= self.num_orig:
                core_orig.add(cur)
                continue
            _clause, hints = derived_map[cur]
            for h in hints:
                if h <= self.num_orig:
                    core_orig.add(h)
                elif h not in needed:
                    needed.add(h)
                    stack.append(h)

        # Renumber surviving derived clauses monotonically starting at num_orig + 1.
        remap: dict[int, int] = {}
        next_id = self.num_orig + 1
        lines: list[str] = []
        for cid, clause, hints in self.derived:
            if cid not in needed:
                continue
            new_id = next_id
            next_id += 1
            remap[cid] = new_id
            mapped_hints = [h if h <= self.num_orig else remap[h] for h in hints]
            lit_part = (" ".join(str(lit) for lit in clause) + " ") if clause else ""
            hint_part = " ".join(str(h) for h in mapped_hints)
            lines.append(f"{new_id} {lit_part}0 {hint_part} 0")

        return "\n".join(lines) + "\n", len(lines), len(core_orig)


def verify_sat_assignment(clauses: list[tuple[int, ...]], assignment: dict[int, bool]) -> bool:
    """Independently check every CNF clause against a Boolean assignment."""
    for clause in clauses:
        if not any(
            (assignment.get(abs(lit)) is True) if lit > 0 else (assignment.get(abs(lit)) is False)
            for lit in clause
        ):
            return False
    return True


def solve_cnf_rup(dimacs_cnf: str) -> CDCLSolveResult:
    """Solve DIMACS CNF with 1-UIP CDCL and emit raw untrimmed RUP proof on UNSAT (v1.0.0)."""
    num_vars, clauses = parse_dimacs_cnf(dimacs_cnf)
    prover = _CDCLProver(num_vars, clauses)
    verdict = prover.solve()
    if verdict == "SAT":
        assignment = {v: bool(prover.assign.get(v, False)) for v in range(1, num_vars + 1)}
        if not verify_sat_assignment(clauses, assignment):
            raise AssertionError("internal SAT assignment failed verification")
        return CDCLSolveResult(
            verdict="SAT",
            num_vars=num_vars,
            num_clauses=len(clauses),
            assignment=assignment,
            decisions=prover.decisions,
            conflicts=prover.conflicts,
            raw_derived_steps=len(prover.derived),
            emitted_steps=0,
            proof_format=None,
            proof_text=None,
            core_original_clauses=len(clauses),
        )
    proof_text, emitted = prover.format_rup()
    return CDCLSolveResult(
        verdict="UNSAT",
        num_vars=num_vars,
        num_clauses=len(clauses),
        assignment=None,
        decisions=prover.decisions,
        conflicts=prover.conflicts,
        raw_derived_steps=len(prover.derived),
        emitted_steps=emitted,
        proof_format="rup",
        proof_text=proof_text,
        core_original_clauses=len(clauses),
    )


def solve_cnf_lrat_trimmed(dimacs_cnf: str) -> CDCLSolveResult:
    """Solve DIMACS CNF with 1-UIP CDCL + backward core trimming & LRAT hints (v1.1.0)."""
    num_vars, clauses = parse_dimacs_cnf(dimacs_cnf)
    prover = _CDCLProver(num_vars, clauses)
    verdict = prover.solve()
    if verdict == "SAT":
        assignment = {v: bool(prover.assign.get(v, False)) for v in range(1, num_vars + 1)}
        if not verify_sat_assignment(clauses, assignment):
            raise AssertionError("internal SAT assignment failed verification")
        return CDCLSolveResult(
            verdict="SAT",
            num_vars=num_vars,
            num_clauses=len(clauses),
            assignment=assignment,
            decisions=prover.decisions,
            conflicts=prover.conflicts,
            raw_derived_steps=len(prover.derived),
            emitted_steps=0,
            proof_format=None,
            proof_text=None,
            core_original_clauses=len(clauses),
        )
    proof_text, emitted, core_orig = prover.format_trimmed_lrat()
    return CDCLSolveResult(
        verdict="UNSAT",
        num_vars=num_vars,
        num_clauses=len(clauses),
        assignment=None,
        decisions=prover.decisions,
        conflicts=prover.conflicts,
        raw_derived_steps=len(prover.derived),
        emitted_steps=emitted,
        proof_format="lrat",
        proof_text=proof_text,
        core_original_clauses=core_orig,
    )


def compute_exact_q_evidence(
    *,
    ambient_width: int,
    quotient_dimension: int,
    solve_res: CDCLSolveResult,
) -> dict[str, Any]:
    """Compute zero-float exact-Q rational structural evidence ratios."""
    return {
        "schema": "ifs.exact-q-structural-evidence.v1",
        "quotient_compression_ratio": exact_q_dict(quotient_dimension, max(1, ambient_width)),
        "clause_to_var_ratio": exact_q_dict(solve_res.num_clauses, max(1, solve_res.num_vars)),
        "core_clause_ratio": exact_q_dict(solve_res.core_original_clauses, max(1, solve_res.num_clauses)),
        "proof_step_retention_ratio": exact_q_dict(
            solve_res.emitted_steps if solve_res.verdict == "UNSAT" else 0,
            max(1, solve_res.raw_derived_steps),
        ),
        "decisions": solve_res.decisions,
        "conflicts": solve_res.conflicts,
        "raw_derived_steps": solve_res.raw_derived_steps,
        "emitted_steps": solve_res.emitted_steps,
    }


__all__ = [
    "CDCLSolveResult",
    "CNFParseError",
    "compute_exact_q_evidence",
    "exact_q_dict",
    "parse_dimacs_cnf",
    "solve_cnf_lrat_trimmed",
    "solve_cnf_rup",
    "verify_sat_assignment",
]
