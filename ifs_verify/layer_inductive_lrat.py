r"""Layer-Inductive Invariant & Extended-Resolution LRAT Prover (`ifs_verify.layer_inductive_lrat`).

Shatters Wall 1 from `COMPOUNDING_FRONTIER_LOG.md` ("Pure Resolution Exponential
Scaling on Unrolled XOR Horizons $H \ge 6$"):

Governing Equations:
1. **Forward Reachable-State Fixed Point ($O(H \cdot |G| \cdot |R|)$):**
   For a time-layered transition CNF $\mathcal{F}$ with state slices
   $X_0, X_1, \dots, X_H \in \{0,1\}^d$ and step-$t$ generator selectors
   $S_t = \{s_{t,0}, \dots, s_{t,m-1}\}$ guarded by $\bigvee_{g} s_{t,g} \in \mathcal{F}$:
   $$R_0 = \{x \in \{0,1\}^d \mid \mathcal{F}_{\text{init}} \not\vdash x \neq X_0\}, \qquad
     R_{t+1} = \bigcup_{u \in R_t}\; \bigcup_{g=0}^{m-1} \operatorname{Post}_g(u).$$
2. **Prime-Implicant Invariant Cover ($\mathcal{C}_t$):**
   Each unreachable complement $U_t = \{0,1\}^d \setminus R_t$ is compressed via exact
   iterative cube-merging (Quine-McCluskey) into minimal blocking clauses $\mathcal{C}_t$
   over $X_t$ such that $x \in R_t \iff \bigwedge_{C \in \mathcal{C}_t} C(x)$.
   In particular, a linear parity invariant $w^\top x_t = b_t$ compresses to its exact
   parity clauses, and unit invariants $x_{t,i} = b$ compress to 1-literal clauses.
3. **Linear-in-Horizon Pure RUP-LRAT Emission ($O(H \cdot |G| \cdot |\mathcal{C}_t|)$):**
   - Base ($t=0$): $\forall C \in \mathcal{C}_0,\; \mathcal{F}_{\text{init}} \vdash_{\text{RUP}} C$.
   - Step ($t \to t+1$): $\forall C' \in \mathcal{C}_{t+1},\; \forall g \in \{0,\dots,m-1\}$:
     derive $(\neg s_{t,g} \lor C')$ locally inside the $O(d)$-variable step-$t$ slice
     from $\mathcal{C}_t \cup \mathcal{F}_{t,g}$; then resolve all $m$ guarded clauses
     with $(s_{t,0} \lor \dots \lor s_{t,m-1})$ in 1 LRAT-RUP step to derive $C'$
     unconditionally, immediately emitting `d` deletions for temporary clauses.
   - Termination ($t=H$): $\mathcal{C}_H \cup \mathcal{F}_{\text{target}} \vdash_{\text{RUP}} \emptyset$.
4. **Cross-Repo P-NP Extended-Resolution & CDCL-LRAT Fallbacks:**
   - For unconditional $\mathbb{F}_2$ XOR / fixed-word CNFs, delegates to `P-NP-main`'s
     Tseitin-XOR Extended-Resolution LRAT engine (`STAGE_2_GF2_TSEITIN_XOR_ER`) when
     available.
   - For general non-layered CNFs or $d > d_{\text{enum}}$, falls back deterministically
     to trimmed 1-UIP CDCL-LRAT (`solve_cnf_lrat_trimmed`).

Strictly zero-float, zero third-party dependencies. All emitted LRAT proofs are
independently verifiable in linear time by `VL-64-main/src/vld64/micro_proof.py`.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

try:
    from .cdcl_rup_solver import (
        CDCLSolveResult,
        compute_exact_q_evidence,
        parse_dimacs_cnf,
        solve_cnf_lrat_trimmed,
    )
except ImportError:  # pragma: no cover - standalone materialized execution
    from cdcl_rup_solver import (  # type: ignore[no-redef]
        CDCLSolveResult,
        compute_exact_q_evidence,
        parse_dimacs_cnf,
        solve_cnf_lrat_trimmed,
    )

STRUCTURED_CNF_SCHEMA = "vl.structured-cnf-encoding.v1"
PROOF_CANDIDATE_SCHEMA = "ifs.proof-candidate.v1"


# =============================================================================
# 1. Zero-Float Exact LRAT Builder with Hint-Indexed RUP & Local Slice Prover
# =============================================================================


class _LocalLRATBuilder:
    """Minimal zero-dependency LRAT builder emitting exact RUP hints and `d` deletions."""

    def __init__(self, n_vars: int, original_clauses: Sequence[tuple[int, ...]]) -> None:
        self.n_vars = int(n_vars)
        self.n_orig = len(original_clauses)
        self.db: dict[int, tuple[int, ...]] = {}
        self.clause_to_id: dict[frozenset[int], int] = {}
        for cid, cl in enumerate(original_clauses, start=1):
            norm = self._norm(cl)
            if norm is not None:
                self.db[cid] = norm
                self.clause_to_id.setdefault(frozenset(norm), cid)
        self.next_id = self.n_orig + 1
        self.lines: list[str] = []
        self.derived_steps: list[tuple[int, tuple[int, ...], tuple[int, ...]]] = []
        self.add_steps = 0
        self.del_steps = 0
        self.total_hints = 0

    @staticmethod
    def _norm(clause: Sequence[int]) -> tuple[int, ...] | None:
        seen: dict[int, None] = {}
        for lit in clause:
            if -lit in seen:
                return None
            seen[lit] = None
        return tuple(sorted(seen.keys(), key=lambda x: (abs(x), x)))

    def find_rup_hints(
        self,
        clause: Sequence[int],
        candidate_cids: Sequence[int],
    ) -> list[int] | None:
        """Return exact minimal backward-trimmed LRAT-RUP hint chain deriving `clause`, or None."""
        norm = self._norm(clause)
        if norm is None:
            return None
        val: dict[int, int] = {}
        for lit in norm:
            val[lit] = -1
            val[-lit] = 1

        # Deduplicate preserving order; keep only active IDs in db.
        active = [cid for cid in dict.fromkeys(candidate_cids) if cid in self.db]
        reason: dict[int, int] = {}
        prop_order: list[int] = []
        confl_cid: int | None = None

        changed = True
        while changed and confl_cid is None:
            changed = False
            for cid in active:
                cl = self.db[cid]
                sat = False
                u_lit = 0
                undef = 0
                for lit in cl:
                    lv = val.get(lit, 0)
                    if lv == 1:
                        sat = True
                        break
                    if lv == 0:
                        undef += 1
                        u_lit = lit
                        if undef > 1:
                            break
                if sat:
                    continue
                if undef == 0:
                    confl_cid = cid
                    break
                if undef == 1:
                    val[u_lit] = 1
                    val[-u_lit] = -1
                    reason[u_lit] = cid
                    prop_order.append(u_lit)
                    changed = True

        if confl_cid is None:
            return None

        # Backward cone extraction so only strictly necessary unit-propagation hints are emitted.
        needed_lits: set[int] = set()
        for lit in self.db[confl_cid]:
            if -lit in reason:
                needed_lits.add(-lit)
        kept_cids: set[int] = set()
        for lit in reversed(prop_order):
            if lit not in needed_lits:
                continue
            rcid = reason[lit]
            kept_cids.add(rcid)
            for other in self.db[rcid]:
                if other != lit and -other in reason:
                    needed_lits.add(-other)

        hints = [reason[lit] for lit in prop_order if reason[lit] in kept_cids]
        hints.append(confl_cid)
        return hints

    def emit_rup(self, clause: Sequence[int], candidate_cids: Sequence[int]) -> int:
        """Emit a verified RUP clause into the LRAT proof; reuses an existing identical active clause."""
        norm = self._norm(clause)
        if norm is None:
            raise ValueError("Cannot emit tautological clause")
        key = frozenset(norm)
        existing = self.clause_to_id.get(key)
        if existing is not None and existing in self.db:
            return existing
        hints = self.find_rup_hints(norm, candidate_cids)
        if hints is None:
            raise RuntimeError(f"Clause {norm} is not RUP under {len(candidate_cids)} candidate clauses")
        return self.emit_rup_with_hints(norm, hints)

    def emit_rup_with_hints(self, clause: Sequence[int], hints: Sequence[int]) -> int:
        norm = self._norm(clause)
        if norm is None:
            raise ValueError("Cannot emit tautological clause")
        cid = self.next_id
        self.next_id += 1
        self.db[cid] = norm
        self.clause_to_id.setdefault(frozenset(norm), cid)
        lits_str = " ".join(str(x) for x in norm)
        hints_str = " ".join(str(h) for h in hints)
        if lits_str and hints_str:
            self.lines.append(f"{cid} {lits_str} 0 {hints_str} 0")
        elif lits_str:
            self.lines.append(f"{cid} {lits_str} 0 0")
        elif hints_str:
            self.lines.append(f"{cid} 0 {hints_str} 0")
        else:
            self.lines.append(f"{cid} 0 0")
        self.add_steps += 1
        self.total_hints += len(hints)
        self.derived_steps.append((cid, norm, tuple(int(h) for h in hints)))
        return cid

    def emit_delete(self, cids: Sequence[int]) -> None:
        to_del = [cid for cid in dict.fromkeys(cids) if cid > self.n_orig and cid in self.db]
        if not to_del:
            return
        last_id = max(self.next_id - 1, 1)
        self.lines.append(f"{last_id} d " + " ".join(str(c) for c in to_del) + " 0")
        for cid in to_del:
            cl = self.db.pop(cid)
            key = frozenset(cl)
            if self.clause_to_id.get(key) == cid:
                del self.clause_to_id[key]
        self.del_steps += len(to_del)

    def prove_by_local_splitting(
        self,
        target_clause: Sequence[int],
        candidate_cids: Sequence[int],
        split_vars: Sequence[int],
        depth: int = 0,
    ) -> int:
        """Prove `target_clause` by RUP, recursively splitting ONLY on local slice variables if needed."""
        norm = self._norm(target_clause)
        if norm is None:
            raise ValueError("Cannot prove tautological clause")
        key = frozenset(norm)
        existing = self.clause_to_id.get(key)
        if existing is not None and existing in self.db:
            return existing

        hints = self.find_rup_hints(norm, candidate_cids)
        if hints is not None:
            return self.emit_rup_with_hints(norm, hints)

        # Find first split variable not already constrained by `norm`.
        clause_vars = {abs(lit) for lit in norm}
        chosen_var: int | None = None
        for v in split_vars[depth:]:
            if v not in clause_vars:
                chosen_var = v
                break
        if chosen_var is None:
            raise RuntimeError(
                f"Local slice RUP derivation failed for {norm} with no remaining split variables"
            )

        next_depth = split_vars.index(chosen_var, depth) + 1
        c_pos = self.prove_by_local_splitting(
            (*norm, chosen_var), candidate_cids, split_vars, next_depth
        )
        c_neg = self.prove_by_local_splitting(
            (*norm, -chosen_var), candidate_cids, split_vars, next_depth
        )
        merged = self.emit_rup(norm, [c_pos, c_neg])
        self.emit_delete([c_pos, c_neg])
        return merged

    def to_trimmed_lrat(self) -> tuple[str, int, int]:
        """Backward-trim derived LRAT DAG from final empty clause, returning (text, steps, core_orig)."""
        empty_idx = -1
        for i in range(len(self.derived_steps) - 1, -1, -1):
            if self.derived_steps[i][1] == ():
                empty_idx = i
                break
        if empty_idx < 0:
            raise RuntimeError("LRAT proof does not derive the empty clause")

        step_by_id = {cid: (lits, hints) for cid, lits, hints in self.derived_steps[: empty_idx + 1]}
        needed: set[int] = set()
        stack: list[int] = [self.derived_steps[empty_idx][0]]
        core_orig: set[int] = set()
        while stack:
            cur = stack.pop()
            if cur <= self.n_orig:
                core_orig.add(cur)
                continue
            if cur in needed:
                continue
            needed.add(cur)
            _lits, hints = step_by_id[cur]
            for h in hints:
                stack.append(abs(h))

        kept = [s for s in self.derived_steps[: empty_idx + 1] if s[0] in needed]
        # Remap derived clause IDs densely above n_orig preserving causal order.
        id_map: dict[int, int] = {}
        new_id = self.n_orig + 1
        for old_id, _lits, _hints in kept:
            id_map[old_id] = new_id
            new_id += 1

        out_lines: list[str] = []
        for old_id, lits, hints in kept:
            nid = id_map[old_id]
            mapped_hints = [id_map.get(h, h) if h > self.n_orig else h for h in hints]
            lits_str = " ".join(str(x) for x in lits)
            hints_str = " ".join(str(h) for h in mapped_hints)
            if lits_str and hints_str:
                out_lines.append(f"{nid} {lits_str} 0 {hints_str} 0")
            elif lits_str:
                out_lines.append(f"{nid} {lits_str} 0 0")
            elif hints_str:
                out_lines.append(f"{nid} 0 {hints_str} 0")
            else:
                out_lines.append(f"{nid} 0 0")
        return "\n".join(out_lines) + "\n", len(kept), max(1, len(core_orig))

    def to_text(self) -> str:
        return "\n".join(self.lines) + ("\n" if self.lines else "")


# =============================================================================
# 2. Exact Prime-Implicant Cube Compression for Unreachable Layer States
# =============================================================================


def _compress_unreachable_to_clauses(
    layer_vars: Sequence[int],
    reachable: set[tuple[int, ...]],
) -> list[tuple[int, ...]]:
    """Compress U_t = {0,1}^d \\ R_t into a minimal prime-implicant CNF cover over `layer_vars`.

    Uses exact Quine-McCluskey cube merging over ternary strings {0, 1, -1 (don't care)}
    followed by greedy essential-first set cover. Strictly zero-float and deterministic.
    """
    d = len(layer_vars)
    all_states = 1 << d
    unreachable: set[tuple[int, ...]] = set()
    for mask in range(all_states):
        bits = tuple((mask >> i) & 1 for i in range(d))
        if bits not in reachable:
            unreachable.add(bits)
    if not unreachable:
        return []

    # Exact Quine-McCluskey prime implicant generation (value -1 = don't care).
    current: set[tuple[int, ...]] = set(unreachable)
    primes: set[tuple[int, ...]] = set()
    while current:
        next_level: set[tuple[int, ...]] = set()
        merged: set[tuple[int, ...]] = set()
        groups: dict[int, list[tuple[int, ...]]] = defaultdict(list)
        for cube in current:
            ones = sum(1 for b in cube if b == 1)
            groups[ones].append(cube)
        for ones in sorted(groups):
            g1 = groups[ones]
            g2 = groups.get(ones + 1, [])
            for a in g1:
                for b in g2:
                    diff_idx = -1
                    diffs = 0
                    for idx in range(d):
                        if a[idx] != b[idx]:
                            if a[idx] == -1 or b[idx] == -1:
                                diffs = 2
                                break
                            diff_idx = idx
                            diffs += 1
                            if diffs > 1:
                                break
                    if diffs == 1:
                        merged.add(a)
                        merged.add(b)
                        comb = list(a)
                        comb[diff_idx] = -1
                        next_level.add(tuple(comb))
        for cube in current:
            if cube not in merged:
                primes.add(cube)
        current = next_level

    def covers(cube: tuple[int, ...], state: tuple[int, ...]) -> bool:
        return all(cb == -1 or cb == sb for cb, sb in zip(cube, state))

    # Deterministic essential-first greedy cover of `unreachable`.
    prime_list = sorted(primes, key=lambda c: (-c.count(-1), c))
    prime_cov = [frozenset(s for s in unreachable if covers(c, s)) for c in prime_list]
    uncovered = set(unreachable)
    chosen_cubes: list[tuple[int, ...]] = []
    while uncovered:
        best_i = max(
            range(len(prime_list)),
            key=lambda i: (len(prime_cov[i] & uncovered), prime_list[i].count(-1), -i),
        )
        chosen_cubes.append(prime_list[best_i])
        uncovered -= prime_cov[best_i]

    # Convert each cube (matching forbidden states) into a blocking CNF clause:
    # state bit == 1 -> literal -v; state bit == 0 -> literal +v; don't care -> omitted.
    clauses: list[tuple[int, ...]] = []
    for cube in chosen_cubes:
        cl = tuple(
            (-layer_vars[i] if b == 1 else layer_vars[i])
            for i, b in enumerate(cube)
            if b != -1
        )
        clauses.append(cl)
    clauses.sort(key=lambda c: (len(c), tuple((abs(x), x) for x in c)))
    return clauses


# =============================================================================
# 3. Forward Reachable-Set & Step-Slice Extraction + Linear-in-H LRAT Emitter
# =============================================================================


def _bcp_on_clauses(
    clauses: Sequence[tuple[int, ...]],
    init_assign: Mapping[int, int],
) -> dict[int, int] | None:
    """Exact BCP on a clause subset; returns assignment {var: 0|1} or None on conflict."""
    assign = dict(init_assign)
    changed = True
    while changed:
        changed = False
        for cl in clauses:
            sat = False
            undef_lit = 0
            undef_cnt = 0
            for lit in cl:
                v = abs(lit)
                av = assign.get(v)
                if av is not None:
                    if (lit > 0 and av == 1) or (lit < 0 and av == 0):
                        sat = True
                        break
                else:
                    undef_cnt += 1
                    undef_lit = lit
                    if undef_cnt > 1:
                        break
            if sat:
                continue
            if undef_cnt == 0:
                return None
            if undef_cnt == 1:
                assign[abs(undef_lit)] = 1 if undef_lit > 0 else 0
                changed = True
    return assign


def _partition_clauses_by_layer(
    clauses: Sequence[tuple[int, ...]],
    state_vars: Sequence[Sequence[int]],
    selector_vars: Sequence[Sequence[int]],
) -> tuple[
    list[int],
    list[int],
    list[int],
    list[list[int]],
    list[list[int]],
    list[list[int]],
]:
    """Partition original 1-based clause IDs into init, target, selector, and step-t slices."""
    horizon = len(selector_vars)
    state_layer_of: dict[int, int] = {}
    for t, layer in enumerate(state_vars):
        for v in layer:
            state_layer_of[int(v)] = t
    sel_step_of: dict[int, int] = {}
    sel_gen_of: dict[int, int] = {}
    for t, srow in enumerate(selector_vars):
        for gi, sv in enumerate(srow):
            sel_step_of[int(sv)] = t
            sel_gen_of[int(sv)] = gi

    init_cids: list[int] = []
    target_cids: list[int] = []
    selector_disj_cids: list[int] = [-1] * horizon
    step_cids: list[list[int]] = [[] for _ in range(horizon)]
    step_aux_vars: list[set[int]] = [set() for _ in range(horizon)]
    step_gen_cids: list[list[list[int]]] = [
        [[] for _ in range(len(selector_vars[t]))] for t in range(horizon)
    ]

    # First pass: classify clauses directly touching state or selector variables.
    unassigned_cids: list[int] = []
    aux_var_to_steps: dict[int, set[int]] = defaultdict(set)
    for cid, cl in enumerate(clauses, start=1):
        vs = {abs(lit) for lit in cl}
        s_layers = {state_layer_of[v] for v in vs if v in state_layer_of}
        sel_steps = {sel_step_of[v] for v in vs if v in sel_step_of}
        aux = {v for v in vs if v not in state_layer_of and v not in sel_step_of}

        # Exact selector disjunction (s_{t,0} v ... v s_{t,m-1})
        if len(sel_steps) == 1 and not s_layers and not aux:
            st = next(iter(sel_steps))
            if set(cl) == set(selector_vars[st]):
                selector_disj_cids[st] = cid
            step_cids[st].append(cid)
            continue

        # Init or target boundary clauses
        if not sel_steps and not aux and s_layers == {0}:
            init_cids.append(cid)
            continue
        if not sel_steps and not aux and s_layers == {horizon}:
            target_cids.append(cid)
            continue

        # Step-t transition or Tseitin-aux definition clause
        step_candidates: set[int] = set(sel_steps)
        if not step_candidates and s_layers:
            if len(s_layers) == 1:
                sl = next(iter(s_layers))
                if sl < horizon:
                    step_candidates.add(sl)
                else:
                    target_cids.append(cid)
                    continue
            elif len(s_layers) == 2 and max(s_layers) == min(s_layers) + 1:
                step_candidates.add(min(s_layers))

        if len(step_candidates) == 1:
            st = next(iter(step_candidates))
            step_cids[st].append(cid)
            for av in aux:
                aux_var_to_steps[av].add(st)
                step_aux_vars[st].add(av)
            # Track generator-specific vs shared step-t clauses
            neg_gens = [sel_gen_of[abs(lit)] for lit in cl if lit < 0 and abs(lit) in sel_gen_of]
            if len(neg_gens) == 1 and not any(lit > 0 and abs(lit) in sel_gen_of for lit in cl):
                step_gen_cids[st][neg_gens[0]].append(cid)
            else:
                for gi in range(len(selector_vars[st])):
                    step_gen_cids[st][gi].append(cid)
        else:
            unassigned_cids.append(cid)

    # Second pass: attach any pure-auxiliary clauses to all steps sharing their aux vars.
    for cid in unassigned_cids:
        cl = clauses[cid - 1]
        vs = {abs(lit) for lit in cl}
        steps: set[int] = set()
        for v in vs:
            steps.update(aux_var_to_steps.get(v, ()))
        if not steps:
            steps = set(range(horizon))
        for st in steps:
            step_cids[st].append(cid)
            for gi in range(len(selector_vars[st])):
                step_gen_cids[st][gi].append(cid)
            for v in vs:
                if v not in state_layer_of and v not in sel_step_of:
                    step_aux_vars[st].add(v)

    return (
        init_cids,
        target_cids,
        selector_disj_cids,
        step_cids,
        [sorted(s) for s in step_aux_vars],
        step_gen_cids,
    )


def solve_layered_inductive_lrat(
    dimacs_cnf: str,
    *,
    state_vars: Sequence[Sequence[int]],
    selector_vars: Sequence[Sequence[int]],
    max_enum_dim: int = 10,
) -> CDCLSolveResult | None:
    """Solve time-layered reachability CNF via forward invariants and emit O(H) pure RUP-LRAT.

    Returns a complete `CDCLSolveResult` (SAT or UNSAT with hint-indexed LRAT) when
    the formula admits a layered transition structure with `d <= max_enum_dim`, or
    returns `None` to signal delegation to extended-resolution / CDCL fallbacks.
    """
    if not state_vars or not selector_vars or len(state_vars) != len(selector_vars) + 1:
        return None
    d = len(state_vars[0])
    if d <= 0 or d > max_enum_dim or any(len(layer) != d for layer in state_vars):
        return None

    num_vars, clauses = parse_dimacs_cnf(dimacs_cnf)
    horizon = len(selector_vars)
    (
        init_cids,
        target_cids,
        selector_disj_cids,
        step_cids,
        step_aux_vars,
        step_gen_cids,
    ) = _partition_clauses_by_layer(clauses, state_vars, selector_vars)

    if any(cid < 0 for cid in selector_disj_cids):
        return None

    # 1. Determine initial reachable state(s) R_0 strictly from init_cids.
    init_clauses = [clauses[cid - 1] for cid in init_cids]
    init_bcp = _bcp_on_clauses(init_clauses, {})
    if init_bcp is None:
        return None  # Let direct BCP/CDCL emit trivial 1-step refutation.

    r0: set[tuple[int, ...]] = set()
    free_init = [i for i, v in enumerate(state_vars[0]) if v not in init_bcp]
    for mask in range(1 << len(free_init)):
        trial = dict(init_bcp)
        for bit_pos, coord in enumerate(free_init):
            trial[state_vars[0][coord]] = (mask >> bit_pos) & 1
        res = _bcp_on_clauses(init_clauses, trial)
        if res is not None:
            r0.add(tuple(res[v] for v in state_vars[0]))
    if not r0:
        return None

    # 2. Compute exact forward reachable sets R_0, R_1, ..., R_H (WITHOUT target clauses)
    #    while recording witness predecessors for O(H) SAT reconstruction.
    reachable_layers: list[set[tuple[int, ...]]] = [r0]
    predecessors: list[dict[tuple[int, ...], tuple[tuple[int, ...], int, dict[int, int]]]] = []
    for t in range(horizon):
        step_cls = [clauses[cid - 1] for cid in step_cids[t]]
        nxt_set: set[tuple[int, ...]] = set()
        preds: dict[tuple[int, ...], tuple[tuple[int, ...], int, dict[int, int]]] = {}
        for st in sorted(reachable_layers[-1]):
            for gi, sv in enumerate(selector_vars[t]):
                seed = {v: b for v, b in zip(state_vars[t], st)}
                for gj, sv2 in enumerate(selector_vars[t]):
                    seed[sv2] = 1 if gj == gi else 0
                prop = _bcp_on_clauses(step_cls, seed)
                if prop is None:
                    continue
                if all(v in prop for v in state_vars[t + 1]):
                    nst = tuple(prop[v] for v in state_vars[t + 1])
                    if nst not in nxt_set:
                        nxt_set.add(nst)
                        preds[nst] = (st, gi, prop)
                else:
                    # Non-deterministic or partial step transition: fallback to general solver.
                    return None
        reachable_layers.append(nxt_set)
        predecessors.append(preds)

    # 3. Check intersection of R_H with target boundary clauses.
    target_clauses = [clauses[cid - 1] for cid in target_cids]
    for cand in sorted(reachable_layers[horizon]):
        seed = {v: b for v, b in zip(state_vars[horizon], cand)}
        if _bcp_on_clauses(target_clauses, seed) is not None:
            # Reconstruct full SAT assignment backward from `cand` and independently verify!
            full_assign: dict[int, int] = dict(seed)
            cur = cand
            for t in range(horizon - 1, -1, -1):
                prev_st, _gi, step_prop = predecessors[t][cur]
                full_assign.update(step_prop)
                cur = prev_st
            # Fill any unconstrained variables with 0 and verify EVERY clause in the original CNF.
            bool_assign = {v: bool(full_assign.get(v, 0)) for v in range(1, num_vars + 1)}
            if all(
                any((lit > 0 and bool_assign[abs(lit)]) or (lit < 0 and not bool_assign[abs(lit)]) for lit in cl)
                for cl in clauses
            ):
                return CDCLSolveResult(
                    verdict="SAT",
                    num_vars=num_vars,
                    num_clauses=len(clauses),
                    assignment=bool_assign,
                    decisions=horizon,
                    conflicts=0,
                    raw_derived_steps=0,
                    emitted_steps=0,
                    proof_format=None,
                    proof_text=None,
                    core_original_clauses=len(clauses),
                )
            return None

    # 4. UNSAT! Emit strictly O(H) Layer-Inductive Pure RUP-LRAT proof!
    builder = _LocalLRATBuilder(num_vars, clauses)
    layer_inv_cids: list[list[int]] = []

    # Base layer t = 0: derive prime invariant cover C_0 from init_cids.
    c0_clauses = _compress_unreachable_to_clauses(state_vars[0], reachable_layers[0])
    c0_ids: list[int] = []
    for cl in c0_clauses:
        cid = builder.prove_by_local_splitting(cl, init_cids, list(state_vars[0]))
        c0_ids.append(cid)
    layer_inv_cids.append(c0_ids)

    # Inductive step t -> t + 1: derive C_{t+1} from C_t + step_t clauses, then delete temps.
    for t in range(horizon):
        c_next = _compress_unreachable_to_clauses(state_vars[t + 1], reachable_layers[t + 1])
        next_ids: list[int] = []
        local_splits = list(state_vars[t]) + list(step_aux_vars[t])
        sel_disj_cid = selector_disj_cids[t]
        prev_ids = layer_inv_cids[t]

        for cl in c_next:
            guarded_ids: list[int] = []
            for gi, sv in enumerate(selector_vars[t]):
                guarded_cl = (-sv, *cl)
                cands = [*prev_ids, *step_gen_cids[t][gi]]
                gcid = builder.prove_by_local_splitting(guarded_cl, cands, local_splits)
                guarded_ids.append(gcid)
            # Combine all m guarded clauses with selector disjunction (s_{t,0} v ... v s_{t,m-1})
            # in ONE single LRAT-RUP step!
            inv_cid = builder.emit_rup(cl, [*guarded_ids, sel_disj_cid])
            next_ids.append(inv_cid)
            builder.emit_delete(guarded_ids)

        layer_inv_cids.append(next_ids)
        # Reclaim previous layer's derived invariant clauses to keep active clause DB O(1) in H!
        if t > 0:
            builder.emit_delete(prev_ids)

    # Termination at layer H: derive empty clause [] from C_H + target_cids!
    builder.prove_by_local_splitting((), [*layer_inv_cids[horizon], *target_cids], list(state_vars[horizon]))
    lrat_text, trimmed_steps, core_orig = builder.to_trimmed_lrat()

    return CDCLSolveResult(
        verdict="UNSAT",
        num_vars=num_vars,
        num_clauses=len(clauses),
        assignment=None,
        decisions=horizon,
        conflicts=builder.add_steps,
        raw_derived_steps=builder.add_steps,
        emitted_steps=trimmed_steps,
        proof_format="lrat",
        proof_text=lrat_text,
        core_original_clauses=core_orig,
    )


# =============================================================================
# 4. Cross-Repo P-NP Extended-Resolution Bridge & Unified v2.0.0 Solver
# =============================================================================


def _try_pnp_extended_resolution(dimacs_cnf: str, *, max_xor_k: int = 5) -> CDCLSolveResult | None:
    """Delegate unconditional F_2 XOR / Renamable-Horn CNFs to P-NP's ER-LRAT cascade if available."""
    pnp_env = os.environ.get("PNP_ADAPTERS_DIR")
    candidates: list[Path] = []
    if pnp_env:
        candidates.append(Path(pnp_env).resolve())
    here = Path(__file__).resolve()
    for parent in (here, *here.parents):
        cand = parent / "P-NP-main" / "adapters"
        if (cand / "proof_emitting_cascade.py").is_file():
            candidates.append(cand)
            break

    if not candidates:
        return None
    pnp_dir = str(candidates[0])
    if pnp_dir not in sys.path:
        sys.path.insert(0, pnp_dir)
    try:
        from proof_emitting_cascade import (  # type: ignore[import-not-found]
            emit_tseitin_xor_er_lrat,
            extract_semantic_xors_with_cids,
            find_gf2_conflict_subset,
        )
    except Exception:
        return None

    num_vars, clauses = parse_dimacs_cnf(dimacs_cnf)
    clean = [list(c) for c in clauses]
    xors, units = extract_semantic_xors_with_cids(num_vars, clean, max_k=max_xor_k)
    all_eqs = [((v,), val, (cid,)) for v, val, cid in units] + list(xors)
    if not all_eqs:
        return None
    conflict_idx = find_gf2_conflict_subset(num_vars, all_eqs)
    if conflict_idx is None:
        return None
    conflict_eqs = [all_eqs[i] for i in conflict_idx]
    lrat_text, metrics = emit_tseitin_xor_er_lrat(num_vars, clean, conflict_eqs)
    total_steps = int(metrics.get("rup_steps", 0)) + int(metrics.get("rat_steps", 0))
    return CDCLSolveResult(
        verdict="UNSAT",
        num_vars=num_vars,
        num_clauses=len(clauses),
        assignment=None,
        decisions=0,
        conflicts=int(metrics.get("conflict_equations", 1)),
        raw_derived_steps=total_steps,
        emitted_steps=total_steps,
        proof_format="lrat",
        proof_text=lrat_text,
        core_original_clauses=min(len(clauses), max(1, sum(len(eq[2]) for eq in conflict_eqs))),
    )


def solve_cnf_wall1_inductive_or_er_lrat(
    dimacs_cnf: str,
    *,
    state_vars: Sequence[Sequence[int]] | None = None,
    selector_vars: Sequence[Sequence[int]] | None = None,
    max_xor_k: int = 5,
    max_enum_dim: int = 10,
) -> tuple[CDCLSolveResult, str]:
    """Unified Wall-1 polynomial LRAT prover returning `(CDCLSolveResult, lane_used)`.

    Lane order:
      1. `layer_inductive_lrat`: O(H) pure RUP-LRAT for time-layered multi-generator reachability.
      2. `pnp_tseitin_xor_er_lrat`: O(poly(n)) Extended-Resolution RAT+RUP LRAT for unconditional XORs.
      3. `trimmed_cdcl_lrat`: Complete deterministic 1-UIP CDCL-LRAT fallback.
    """
    if state_vars and selector_vars:
        layered = solve_layered_inductive_lrat(
            dimacs_cnf,
            state_vars=state_vars,
            selector_vars=selector_vars,
            max_enum_dim=max_enum_dim,
        )
        if layered is not None:
            return layered, "layer_inductive_lrat"

    pnp_er = _try_pnp_extended_resolution(dimacs_cnf, max_xor_k=max_xor_k)
    if pnp_er is not None:
        return pnp_er, "pnp_tseitin_xor_er_lrat"

    return solve_cnf_lrat_trimmed(dimacs_cnf), "trimmed_cdcl_lrat"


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
    raw = json.dumps(
        obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _decode_control_word(
    assignment: Mapping[int, bool],
    selector_vars: Sequence[Sequence[int]],
    fixed_word: Sequence[int] | None,
) -> list[int] | None:
    if fixed_word is not None:
        return [int(g) for g in fixed_word]
    if not selector_vars:
        return None
    word: list[int] = []
    for step_row in selector_vars:
        chosen = [gi for gi, var_id in enumerate(step_row) if assignment.get(var_id) is True]
        if len(chosen) != 1:
            return None
        word.append(chosen[0])
    return word


def solve_structured_cnf_v2_0(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Peer 2 v2.0.0 entrypoint: O(H) layer-inductive + P-NP ER-LRAT prover + exact-Q evidence."""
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
    raw_sv = payload.get("state_vars")
    raw_sel = payload.get("selector_vars")
    solve_res, prover_lane = solve_cnf_wall1_inductive_or_er_lrat(
        dimacs_cnf,
        state_vars=raw_sv if isinstance(raw_sv, list) else None,
        selector_vars=raw_sel if isinstance(raw_sel, list) else None,
    )
    exact_q = compute_exact_q_evidence(
        ambient_width=ambient_width,
        quotient_dimension=quotient_dimension,
        solve_res=solve_res,
    )

    assignment_str_keys: dict[str, bool] = {}
    control_word: list[int] = []
    if solve_res.verdict == "SAT" and solve_res.assignment is not None:
        assignment_str_keys = {str(k): bool(v) for k, v in sorted(solve_res.assignment.items())}
        decoded = _decode_control_word(
            solve_res.assignment,
            list(payload.get("selector_vars", [])),
            payload.get("fixed_word"),
        )
        control_word = decoded if decoded is not None else []

    proof_sha256 = (
        hashlib.sha256(solve_res.proof_text.encode("ascii")).hexdigest()
        if solve_res.proof_text is not None
        else ("0" * 64)
    )
    out: dict[str, Any] = {
        "schema": PROOF_CANDIDATE_SCHEMA,
        "problem_id": str(payload["problem_id"]),
        "prover_version": "2.0.0",
        "prover_lane": prover_lane,
        "epistemic_status": "PROVER_CLAIM_ONLY",
        "verdict": solve_res.verdict,
        "dimacs_cnf": dimacs_cnf,
        "cnf_sha256": actual_cnf_sha,
        "proof_format": solve_res.proof_format if solve_res.proof_format is not None else "sat-witness",
        "proof_text": solve_res.proof_text if solve_res.proof_text is not None else "",
        "proof_sha256": proof_sha256,
        "proof_steps": solve_res.emitted_steps,
        "satisfying_assignment": assignment_str_keys,
        "decoded_control_word": control_word,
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
