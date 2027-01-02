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
        max_orig_var = max((abs(lit) for cl in self.db.values() for lit in cl), default=0)
        self.next_var = max(self.n_vars, max_orig_var) + 1
        self.lines: list[str] = []
        self.derived_steps: list[tuple[int, tuple[int, ...], tuple[int, ...]]] = []
        self.add_steps = 0
        self.del_steps = 0
        self.total_hints = 0

    def new_var(self) -> int:
        v = self.next_var
        self.next_var += 1
        return v

    def emit_rat_clause(self, clause: Sequence[int]) -> int:
        """Emit a fresh-pivot blocked RAT clause preserving clause[0] as pivot with empty hints."""
        if not clause:
            raise ValueError("RAT clause must be non-empty")
        pivot = int(clause[0])
        rest_seen: dict[int, None] = {pivot: None}
        rest: list[int] = []
        for lit in clause[1:]:
            li = int(lit)
            if -li in rest_seen:
                raise ValueError("Cannot emit tautological RAT clause")
            if li not in rest_seen:
                rest_seen[li] = None
                rest.append(li)
        ordered = (pivot, *sorted(rest, key=lambda x: (abs(x), x)))
        cid = self.next_id
        self.next_id += 1
        self.db[cid] = ordered
        self.clause_to_id.setdefault(frozenset(ordered), cid)
        lits_str = " ".join(str(x) for x in ordered)
        self.lines.append(f"{cid} {lits_str} 0 0")
        self.add_steps += 1
        self.derived_steps.append((cid, ordered, ()))
        return cid

    def define_xor2_rat(self, a: int, b: int, *, bias: int = 0) -> tuple[int, tuple[int, int, int, int]]:
        """Introduce fresh Tseitin extension variable z <-> (a XOR b XOR bias) via 4 zero-hint RAT clauses."""
        z = self.new_var()
        if (bias & 1) == 0:
            c1 = self.emit_rat_clause((-z, a, b))
            c2 = self.emit_rat_clause((-z, -a, -b))
            c3 = self.emit_rat_clause((z, -a, b))
            c4 = self.emit_rat_clause((z, a, -b))
        else:
            c1 = self.emit_rat_clause((-z, -a, b))
            c2 = self.emit_rat_clause((-z, a, -b))
            c3 = self.emit_rat_clause((z, a, b))
            c4 = self.emit_rat_clause((z, -a, -b))
        return z, (c1, c2, c3, c4)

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
            orig_empty = self.clause_to_id.get(frozenset())
            if orig_empty is not None and orig_empty <= self.n_orig:
                self.emit_rup_with_hints((), [orig_empty])
                empty_idx = len(self.derived_steps) - 1
            else:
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
        # Remap derived clause IDs densely above n_orig preserving causal order,
        # and emit last-use `d` deletions so external LRAT checkers keep |db| O(1)!
        id_map: dict[int, int] = {}
        new_id = self.n_orig + 1
        for old_id, _lits, _hints in kept:
            id_map[old_id] = new_id
            new_id += 1

        mapped_steps: list[tuple[int, tuple[int, ...], list[int]]] = []
        last_use: dict[int, int] = {}
        for step_idx, (old_id, lits, hints) in enumerate(kept):
            nid = id_map[old_id]
            mh = [id_map.get(h, h) if h > self.n_orig else h for h in hints]
            mapped_steps.append((nid, lits, mh))
            for h in mh:
                ah = abs(h)
                if ah > self.n_orig:
                    last_use[ah] = step_idx

        expire_at: dict[int, list[int]] = defaultdict(list)
        for nid, use_idx in last_use.items():
            expire_at[use_idx].append(nid)

        out_lines: list[str] = []
        pending_dels: list[int] = []
        for step_idx, (nid, lits, mapped_hints) in enumerate(mapped_steps):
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
            if step_idx in expire_at:
                pending_dels.extend(expire_at[step_idx])
            if len(pending_dels) >= 32 and step_idx + 1 < len(mapped_steps):
                out_lines.append(f"{nid} d " + " ".join(str(c) for c in pending_dels) + " 0")
                pending_dels.clear()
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
    list[int],
    list[list[int]],
    list[list[int]],
    list[list[list[int]]],
]:
    """Partition original 1-based clause IDs into init, target (+target aux), selector, and step-t slices."""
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
    target_aux_vars: set[int] = set()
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
                    target_aux_vars.update(aux)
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

    # Second pass: attach any pure-auxiliary clauses to target or steps sharing their aux vars.
    # Iterate to fixed point in case pure-aux chains span multiple hops.
    remaining = list(unassigned_cids)
    changed = True
    while changed and remaining:
        changed = False
        nxt_rem: list[int] = []
        for cid in remaining:
            cl = clauses[cid - 1]
            vs = {abs(lit) for lit in cl}
            steps: set[int] = set()
            for v in vs:
                steps.update(aux_var_to_steps.get(v, ()))
            hits_target = bool(vs & target_aux_vars)
            if hits_target and not steps:
                target_cids.append(cid)
                for v in vs:
                    if v not in state_layer_of and v not in sel_step_of:
                        target_aux_vars.add(v)
                changed = True
            elif steps:
                for st in steps:
                    step_cids[st].append(cid)
                    for gi in range(len(selector_vars[st])):
                        step_gen_cids[st][gi].append(cid)
                    for v in vs:
                        if v not in state_layer_of and v not in sel_step_of:
                            aux_var_to_steps[v].add(st)
                            step_aux_vars[st].add(v)
                changed = True
            else:
                nxt_rem.append(cid)
        remaining = nxt_rem

    for cid in remaining:
        # Unattached global clauses (e.g. target constant 0=1 contradictions) attach to target_cids
        # and are NOT injected into step_cids so forward reachability remains faithful.
        cl = clauses[cid - 1]
        vs = {abs(lit) for lit in cl}
        target_cids.append(cid)
        for v in vs:
            if v not in state_layer_of and v not in sel_step_of:
                target_aux_vars.add(v)

    return (
        init_cids,
        target_cids,
        sorted(target_aux_vars),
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
        target_aux_vars,
        selector_disj_cids,
        step_cids,
        step_aux_vars,
        step_gen_cids,
    ) = _partition_clauses_by_layer(clauses, state_vars, selector_vars)

    if any(cid < 0 for cid in selector_disj_cids):
        return None

    # Refuse layered mode if any non-boundary clause spans non-adjacent state layers.
    state_layer_of = {int(v): t for t, layer in enumerate(state_vars) for v in layer}
    for cl in clauses:
        layers = {state_layer_of[abs(lit)] for lit in cl if abs(lit) in state_layer_of}
        if len(layers) > 2 or (len(layers) == 2 and max(layers) != min(layers) + 1):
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
        tprop = _bcp_on_clauses(target_clauses, seed)
        if tprop is not None:
            # Reconstruct full SAT assignment (including target Tseitin aux vars from `tprop`)
            # backward from `cand` and independently verify EVERY original clause!
            full_assign: dict[int, int] = dict(tprop)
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
    derived_empty_early = False
    for t in range(horizon):
        c_next = _compress_unreachable_to_clauses(state_vars[t + 1], reachable_layers[t + 1])
        next_ids: list[int] = []
        local_splits = list(state_vars[t]) + list(step_aux_vars[t]) + list(state_vars[t + 1])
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
            builder.emit_delete([g for g in guarded_ids if g != inv_cid])
            if cl == ():
                derived_empty_early = True
                break

        layer_inv_cids.append(next_ids)
        if derived_empty_early:
            break
        # Reclaim previous layer's derived invariant clauses not still held in next_ids.
        if t > 0:
            next_id_set = set(next_ids)
            builder.emit_delete([pid for pid in prev_ids if pid not in next_id_set])

    # Termination at layer H (unless empty clause already derived mid-horizon):
    if not derived_empty_early:
        term_splits = list(state_vars[horizon]) + list(target_aux_vars)
        builder.prove_by_local_splitting((), [*layer_inv_cids[horizon], *target_cids], term_splits)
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
    except ImportError:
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
        core_original_clauses=min(
            len(clauses),
            max(1, len({cid for eq in conflict_eqs for cid in eq[2]})),
        ),
    )


# =============================================================================
# 4B. Polynomial GF(2) Affine-Hull + Tseitin-XOR ER-LRAT Prover (Lifts d <= 10!)
# =============================================================================


def _gf2_rref_basis(vectors: Sequence[int]) -> list[tuple[int, int]]:
    """Return GF(2) RREF basis as sorted list of `(pivot_bit, vector_mask)` pairs."""
    basis: dict[int, int] = {}
    for raw in vectors:
        v = int(raw)
        while v:
            piv = v.bit_length() - 1
            if piv in basis:
                v ^= basis[piv]
            else:
                # Eliminate `piv` from all existing basis vectors for full RREF.
                for bp in list(basis.keys()):
                    if (basis[bp] >> piv) & 1:
                        basis[bp] ^= v
                basis[piv] = v
                break
    return sorted(basis.items())


def _gf2_mat_vec(cols: Sequence[int], x_mask: int) -> int:
    acc = 0
    m = x_mask
    while m:
        lsb = m & -m
        acc ^= cols[lsb.bit_length() - 1]
        m ^= lsb
    return acc


def _gf2_mat_t_vec(cols: Sequence[int], w_mask: int) -> int:
    """Compute M^T w where `cols[j]` is column j of M (so bit j of result is parity(cols[j] & w))."""
    out = 0
    for j, col in enumerate(cols):
        if (col & w_mask).bit_count() & 1:
            out |= 1 << j
    return out


def _extract_local_xor_eqs(
    cids: Sequence[int],
    db: Mapping[int, tuple[int, ...]],
    guard_lit: int | None = None,
) -> list[tuple[tuple[int, ...], int, tuple[int, ...]]]:
    """Extract exact semantic 1/2/3-var XOR equations (active under `guard_lit` if set)."""
    groups: dict[tuple[int, ...], list[tuple[int, tuple[int, ...]]]] = defaultdict(list)
    for cid in dict.fromkeys(cids):
        cl = db.get(cid)
        if cl is None:
            continue
        if guard_lit is not None:
            if -guard_lit in cl:
                continue
            rem = tuple(l for l in cl if l != guard_lit)
        else:
            rem = cl
        if not (1 <= len(rem) <= 3):
            continue
        vs = tuple(sorted(abs(l) for l in rem))
        if len(set(vs)) != len(vs):
            continue
        groups[vs].append((cid, rem))

    eqs: list[tuple[tuple[int, ...], int, tuple[int, ...]]] = []
    for vs, items in sorted(groups.items()):
        k = len(vs)
        need = 1 << (k - 1)
        by_par: dict[int, dict[tuple[int, ...], int]] = {0: {}, 1: {}}
        for cid, rem in items:
            # Clause forbids the assignment where every literal in `rem` is False:
            # positive lit -> bit=0, negative lit -> bit=1.
            forb = tuple(1 if l < 0 else 0 for l in sorted(rem, key=lambda x: abs(x)))
            par = sum(forb) & 1
            by_par[par].setdefault(forb, cid)
        for forb_par in (0, 1):
            if len(by_par[forb_par]) == need:
                # Forbidding all assignments of parity `forb_par` forces XOR(vs) == (1 - forb_par).
                eq_cids = tuple(by_par[forb_par][k_f] for k_f in sorted(by_par[forb_par]))
                eqs.append((vs, 1 - forb_par, eq_cids))
    return eqs


def _find_xor_combination(
    eqs: Sequence[tuple[tuple[int, ...], int, tuple[int, ...]]],
    target_vars: frozenset[int],
) -> tuple[list[int], int] | None:
    """Find a subset of `eqs` whose XOR sum over variables equals `target_vars`; returns (indices, rhs)."""
    all_vars = sorted({v for vs, _, _ in eqs for v in vs} | set(target_vars))
    v_idx = {v: i for i, v in enumerate(all_vars)}
    basis: dict[int, tuple[int, int, int]] = {}  # piv -> (var_mask, eq_sel_mask, rhs)
    for ei, (vs, rhs, _cids) in enumerate(eqs):
        vm = 0
        for v in vs:
            vm ^= 1 << v_idx[v]
        sm = 1 << ei
        r = rhs & 1
        while vm:
            piv = vm.bit_length() - 1
            if piv in basis:
                bvm, bsm, br = basis[piv]
                vm ^= bvm
                sm ^= bsm
                r ^= br
            else:
                basis[piv] = (vm, sm, r)
                break

    tvm = 0
    for v in target_vars:
        if v not in v_idx:
            return None
        tvm ^= 1 << v_idx[v]
    sel = 0
    rhs_acc = 0
    while tvm:
        piv = tvm.bit_length() - 1
        if piv not in basis:
            return None
        bvm, bsm, br = basis[piv]
        tvm ^= bvm
        sel ^= bsm
        rhs_acc ^= br
    idxs = [i for i in range(len(eqs)) if (sel >> i) & 1]
    return idxs, rhs_acc


def _emit_guarded_xor_clauses(
    builder: _LocalLRATBuilder,
    vars_tuple: tuple[int, ...],
    rhs: int,
    guard: tuple[int, ...],
    candidate_cids: Sequence[int],
    split_vars: Sequence[int],
) -> list[int]:
    """Emit all 2^(k-1) guarded clauses encoding `guard -> (XOR(vars_tuple) == rhs)` via local RUP."""
    k = len(vars_tuple)
    if k == 0:
        if (rhs & 1) == 1:
            cid = builder.prove_by_local_splitting(guard, candidate_cids, split_vars)
            return [cid]
        return []
    forb_par = 1 - (rhs & 1)
    out: list[int] = []
    for mask in range(1 << k):
        if mask.bit_count() & 1 != forb_par:
            continue
        lits = tuple(-vars_tuple[i] if ((mask >> i) & 1) else vars_tuple[i] for i in range(k))
        cid = builder.prove_by_local_splitting((*guard, *lits), candidate_cids, split_vars)
        out.append(cid)
    return out


def _derive_xor_target_via_er(
    builder: _LocalLRATBuilder,
    eqs: Sequence[tuple[tuple[int, ...], int, tuple[int, ...]]],
    subset_indices: Sequence[int],
    target_vars: tuple[int, ...],
    target_rhs: int,
    guard: tuple[int, ...],
) -> list[int]:
    """Prove `guard -> (XOR(target_vars) == target_rhs)` from `eqs[subset_indices]` via exact XorChain ER-LRAT.

    Maintains a linear Tseitin XOR chain over the exact running symmetric difference
    S_i = V_0 ^ V_1 ^ ... ^ V_i with a single proven guarded unit clause `guard -> (root_i == R_i)`.
    Because S_K is mathematically guaranteed to equal `target_vars` (width 0 or 1), this is
    100% complete over arbitrary F_2 linear systems with O(1) local splitting per step!
    """
    if len(target_vars) > 1:
        raise RuntimeError(f"XorChain ER target must have width <= 1, got {target_vars}")
    selected = [(tuple(eqs[i][0]), eqs[i][1] & 1, list(eqs[i][2])) for i in subset_indices]
    if not selected:
        return _emit_guarded_xor_clauses(builder, target_vars, target_rhs, guard, [], [])

    # Order equations greedily to minimize running symmetric-difference chain length |S_i|
    # (try starting from a target-touching equation vs a unit equation and keep the smaller frontier).
    def _build_order(start_idx: int) -> tuple[int, list[tuple[tuple[int, ...], int, list[int]]]]:
        rem = list(selected)
        first = rem.pop(start_idx)
        ord_eqs = [first]
        sim: set[int] = set(first[0])
        cost = len(sim)
        while rem:
            # Prefer equations sharing variables with `sim` (cancelling immediately) and minimizing |sim ^ eq|.
            best_i = min(
                range(len(rem)),
                key=lambda i: (
                    0 if (sim & set(rem[i][0])) else 1,
                    len(sim ^ set(rem[i][0])),
                    len(rem[i][0]),
                    i,
                ),
            )
            eq = rem.pop(best_i)
            ord_eqs.append(eq)
            sim ^= set(eq[0])
            cost += len(sim) * len(sim)
        return cost, ord_eqs

    seed_indices: list[int] = [0]
    tset = set(target_vars)
    for idx_s, (ev, _, _) in enumerate(selected):
        if (len(ev) == 1 or (tset and (tset & set(ev)))) and idx_s not in seed_indices:
            seed_indices.append(idx_s)
        if len(seed_indices) >= 4:
            break
    _, ordered_eqs = min((_build_order(si) for si in seed_indices), key=lambda pair: pair[0])

    # Chain entries: list of (state_var, prefix_var, prefix_def_cids)
    chain: list[tuple[int, int, list[int]]] = []
    cur_rhs = 0
    cur_unit_cid: int | None = None
    temp_cids: list[int] = []

    def _xor_var_into_chain(
        cur_chain: list[tuple[int, int, list[int]]],
        x: int,
    ) -> tuple[list[tuple[int, int, list[int]]], list[int]]:
        """Update chain S -> S ^ {x}; return `(new_chain, link_cids)` certifying `old_root ^ new_root = x`."""
        pos = next((i for i, item in enumerate(cur_chain) if item[0] == x), -1)
        if pos < 0:
            # Add x to chain
            if not cur_chain:
                return [(x, x, [])], []
            old_root = cur_chain[-1][1]
            z, z_cids = builder.define_xor2_rat(old_root, x, bias=0)
            zc = list(z_cids)
            return [*cur_chain, (x, z, zc)], zc

        # Remove x at index `pos`
        m = len(cur_chain)
        if m == 1:
            return [], []
        if pos == m - 1:
            # Removing last element: its own def_cids already encode old_root ^ new_root ^ x = 0!
            return cur_chain[:-1], list(cur_chain[-1][2])

        new_chain = list(cur_chain[:pos])
        if pos == 0:
            v1 = cur_chain[1][0]
            new_chain.append((v1, v1, []))
            link_cids = list(cur_chain[1][2])  # old_prefix[1] ^ x ^ v1 = 0
            start_j = 2
        else:
            link_cids = list(cur_chain[pos][2])  # old_prefix[pos] ^ new_prefix[pos-1] ^ x = 0
            start_j = pos + 1

        for j in range(start_j, m):
            sj, p_cur, p_cids = cur_chain[j]
            p_prev = cur_chain[j - 1][1]
            q_prev = new_chain[-1][1]
            q_cur, q_cids = builder.define_xor2_rat(q_prev, sj, bias=0)
            qc = list(q_cids)
            new_chain.append((sj, q_cur, qc))
            # Derive unguarded 3-XOR `q_cur ^ p_cur ^ x = 0` from:
            #   link_cids (`q_prev ^ p_prev ^ x = 0`), p_cids (`p_cur ^ p_prev ^ sj = 0`), qc (`q_cur ^ q_prev ^ sj = 0`)
            next_link = _emit_guarded_xor_clauses(
                builder,
                tuple(sorted((q_cur, p_cur, x))),
                0,
                (),
                link_cids + p_cids + qc,
                [sj, p_prev, q_prev],
            )
            temp_cids.extend(next_link)
            link_cids = next_link
        return new_chain, link_cids

    for eq_vars, eq_rhs, eq_cids in ordered_eqs:
        step_cands: list[int] = list(eq_cids)
        if cur_unit_cid is not None:
            step_cands.append(cur_unit_cid)
        step_splits: list[int] = []
        if chain:
            step_splits.append(chain[-1][1])
        for v in eq_vars:
            chain, lc = _xor_var_into_chain(chain, v)
            step_cands.extend(lc)
            if v not in step_splits:
                step_splits.append(v)
            if chain and chain[-1][1] not in step_splits:
                step_splits.append(chain[-1][1])

        new_rhs = cur_rhs ^ eq_rhs
        new_root = chain[-1][1] if chain else None
        if new_root is not None:
            lit = new_root if new_rhs else -new_root
            new_unit = builder.prove_by_local_splitting((*guard, lit), step_cands, step_splits)
            if cur_unit_cid is not None:
                temp_cids.append(cur_unit_cid)
            cur_unit_cid = new_unit
        else:
            if new_rhs == 1:
                new_unit = builder.prove_by_local_splitting(guard, step_cands, step_splits)
                if cur_unit_cid is not None:
                    temp_cids.append(cur_unit_cid)
                cur_unit_cid = new_unit
            else:
                if cur_unit_cid is not None:
                    temp_cids.append(cur_unit_cid)
                cur_unit_cid = None
        cur_rhs = new_rhs

    final_vars = tuple(item[0] for item in chain)
    if final_vars != target_vars or cur_rhs != (target_rhs & 1):
        raise RuntimeError(
            f"ER-XOR reduction mismatch: got {final_vars}={cur_rhs}, expected {target_vars}={target_rhs}"
        )
    if cur_unit_cid is None:
        return []
    builder.emit_delete([c for c in temp_cids if c != cur_unit_cid])
    return [cur_unit_cid]


def solve_affine_hull_lrat(
    dimacs_cnf: str,
    *,
    state_vars: Sequence[Sequence[int]],
    selector_vars: Sequence[Sequence[int]],
    max_pullback_invariants: int | None = None,
) -> CDCLSolveResult | None:
    """Polynomial O(H * m * d^3) GF(2) affine-hull + Tseitin-XOR ER-LRAT prover (works for d > 10!).

    Computes the exact forward affine hull Aff(R_t) = p_t + span(B_t) over F_2^d without
    enumerating 2^d states, finds a target-refuting annihilator w_H in Null(B_H), pulls back
    the GF(2)-basis-compressed invariant cone B*_t (|B*_t| <= d at every layer t, preventing
    O(m^H) pullback blowup), and emits a VL-64-verifiable RAT+RUP LRAT proof.
    """
    if max_pullback_invariants is not None and (
        type(max_pullback_invariants) is not int or max_pullback_invariants < 1
    ):
        raise ValueError("max_pullback_invariants must be a positive int or None")
    if not state_vars or not selector_vars or len(state_vars) != len(selector_vars) + 1:
        return None
    d = len(state_vars[0])
    if d <= 0 or any(len(layer) != d for layer in state_vars):
        return None

    num_vars, clauses = parse_dimacs_cnf(dimacs_cnf)
    horizon = len(selector_vars)
    (
        init_cids,
        target_cids,
        _target_aux_vars,
        selector_disj_cids,
        step_cids,
        _step_aux_vars,
        step_gen_cids,
    ) = _partition_clauses_by_layer(clauses, state_vars, selector_vars)

    if any(cid < 0 for cid in selector_disj_cids):
        return None
    state_layer_of = {int(v): t for t, layer in enumerate(state_vars) for v in layer}
    for cl in clauses:
        layers = {state_layer_of[abs(lit)] for lit in cl if abs(lit) in state_layer_of}
        if len(layers) > 2 or (len(layers) == 2 and max(layers) != min(layers) + 1):
            return None

    # 1. Initial affine subspace A_0 = p_0 + span(B_0) from init_cids.
    init_clauses = [clauses[cid - 1] for cid in init_cids]
    init_bcp = _bcp_on_clauses(init_clauses, {})
    if init_bcp is None:
        return None
    p0 = 0
    free_bits: list[int] = []
    for j, v in enumerate(state_vars[0]):
        if v in init_bcp:
            if init_bcp[v]:
                p0 |= 1 << j
        else:
            free_bits.append(j)
    # Require init_cids to be pure unit pins on pinned bits (no complex constraints on free bits).
    if free_bits and any(len(cl) > 1 for cl in init_clauses):
        return None
    b0 = _gf2_rref_basis([1 << j for j in free_bits])

    # 2. Extract exact affine maps (M_{t,g}, c_{t,g}) via d+1 BCP probes per generator.
    step_maps: list[list[tuple[list[int], int]]] = []
    for t in range(horizon):
        step_cls = [clauses[cid - 1] for cid in step_cids[t]]
        gen_maps: list[tuple[list[int], int]] = []
        for gi in range(len(selector_vars[t])):
            sel_seed = {sv: (1 if gj == gi else 0) for gj, sv in enumerate(selector_vars[t])}
            zero_seed = {**sel_seed, **{v: 0 for v in state_vars[t]}}
            prop0 = _bcp_on_clauses(step_cls, zero_seed)
            if prop0 is None or not all(v in prop0 for v in state_vars[t + 1]):
                return None
            c_mask = 0
            for j, v in enumerate(state_vars[t + 1]):
                if prop0[v]:
                    c_mask |= 1 << j
            cols: list[int] = []
            for j in range(d):
                ej_seed = dict(zero_seed)
                ej_seed[state_vars[t][j]] = 1
                propj = _bcp_on_clauses(step_cls, ej_seed)
                if propj is None or not all(v in propj for v in state_vars[t + 1]):
                    return None
                out_mask = 0
                for k, v in enumerate(state_vars[t + 1]):
                    if propj[v]:
                        out_mask |= 1 << k
                cols.append(out_mask ^ c_mask)
            # Quick deterministic linearity sanity check on e_0 ^ e_1.
            if d >= 2:
                e01_seed = dict(zero_seed)
                e01_seed[state_vars[t][0]] = 1
                e01_seed[state_vars[t][1]] = 1
                p01 = _bcp_on_clauses(step_cls, e01_seed)
                if p01 is None or not all(v in p01 for v in state_vars[t + 1]):
                    return None
                got01 = sum((1 << k) for k, v in enumerate(state_vars[t + 1]) if p01[v])
                if got01 != (cols[0] ^ cols[1] ^ c_mask):
                    return None
            gen_maps.append((cols, c_mask))
        step_maps.append(gen_maps)

    # 3. Exact forward affine hull A_t = p_t + span(B_t) for t = 0..H.
    anchors: list[int] = [p0]
    bases: list[list[tuple[int, int]]] = [b0]
    for t in range(horizon):
        pt = anchors[-1]
        bt_vecs = [vec for _piv, vec in bases[-1]]
        m0_cols, c0 = step_maps[t][0]
        p_next = _gf2_mat_vec(m0_cols, pt) ^ c0
        span_cands: list[int] = []
        for cols, c_mask in step_maps[t]:
            img_p = _gf2_mat_vec(cols, pt) ^ c_mask
            diff = img_p ^ p_next
            if diff:
                span_cands.append(diff)
            for bv in bt_vecs:
                mv = _gf2_mat_vec(cols, bv)
                if mv:
                    span_cands.append(mv)
        anchors.append(p_next)
        bases.append(_gf2_rref_basis(span_cands))

    # 4. Check if target linear equations over state_vars[H] contradict A_H!
    builder = _LocalLRATBuilder(num_vars, clauses)
    target_eqs = _extract_local_xor_eqs(target_cids, builder.db, guard_lit=None)
    if not target_eqs:
        return None
    # Eliminate target auxiliary variables to obtain exact linear constraints D x_H = y*.
    h_var_to_bit = {int(v): j for j, v in enumerate(state_vars[horizon])}
    # Build GF(2) elimination eliminating auxiliary variables first.
    all_t_vars = sorted({v for vs, _, _ in target_eqs for v in vs})
    # Order aux vars as highest bits so elimination cancels aux vars before state vars!
    ordered_t_vars = [v for v in all_t_vars if v in h_var_to_bit] + [v for v in all_t_vars if v not in h_var_to_bit]
    tv_idx = {v: i for i, v in enumerate(ordered_t_vars)}
    n_state_in_t = sum(1 for v in ordered_t_vars if v in h_var_to_bit)
    aux_basis: dict[int, tuple[int, int]] = {}  # piv -> (var_mask, rhs)
    pure_state_eqs: list[tuple[int, int]] = []  # (bitmask over 0..d-1, rhs)
    for vs, rhs, _cids in target_eqs:
        vm = 0
        for v in vs:
            vm ^= 1 << tv_idx[v]
        r = rhs & 1
        while vm >= (1 << n_state_in_t):
            piv = vm.bit_length() - 1
            if piv in aux_basis:
                bvm, br = aux_basis[piv]
                vm ^= bvm
                r ^= br
            else:
                aux_basis[piv] = (vm, r)
                vm = -1
                break
        if vm >= 0:
            # Pure equation over state_vars[horizon] (or 0 = 1 constant contradiction!).
            smask = 0
            for idx_i in range(n_state_in_t):
                if (vm >> idx_i) & 1:
                    smask |= 1 << h_var_to_bit[ordered_t_vars[idx_i]]
            pure_state_eqs.append((smask, r))

    if not pure_state_eqs:
        return None

    # Solve (D B_H) alpha = y* ^ D p_H over GF(2) to find a conflict annihilator w_H in Null(B_H)!
    pH = anchors[horizon]
    bH_vecs = [vec for _piv, vec in bases[horizon]]
    conflict_wH: int | None = None
    # Row = (alpha_mask over 0..len(bH_vecs)-1, state_w_mask over 0..d-1, residual_rhs_bit)
    sys_basis: dict[int, tuple[int, int, int]] = {}
    for d_mask, y_bit in pure_state_eqs:
        a_mask = 0
        for bi, bv in enumerate(bH_vecs):
            if (d_mask & bv).bit_count() & 1:
                a_mask |= 1 << bi
        rhs_res = (y_bit ^ ((d_mask & pH).bit_count() & 1)) & 1
        w_acc = d_mask
        while a_mask:
            piv = a_mask.bit_length() - 1
            if piv in sys_basis:
                ba, bw, br = sys_basis[piv]
                a_mask ^= ba
                w_acc ^= bw
                rhs_res ^= br
            else:
                sys_basis[piv] = (a_mask, w_acc, rhs_res)
                break
        else:
            if rhs_res == 1:
                conflict_wH = w_acc
                break

    if conflict_wH is None:
        return None  # Target intersects Aff(R_H); let exact solver decide SAT/UNSAT.

    # 5. Pull back GF(2)-basis-compressed invariant cone B*_H -> B*_{H-1} -> ... -> B*_0.
    # Because every layer stores an echelon basis of span(W_t), |B*_t| <= d strictly!
    cone_basis: list[dict[int, int]] = [{} for _ in range(horizon + 1)]

    def _insert_cone_basis(layer_t: int, vec: int) -> None:
        basis_t = cone_basis[layer_t]
        rem = vec
        while rem:
            piv = rem.bit_length() - 1
            if piv in basis_t:
                rem ^= basis_t[piv]
            else:
                basis_t[piv] = rem
                break

    def _decompose_in_basis(layer_t: int, vec: int) -> list[int]:
        basis_t = cone_basis[layer_t]
        rem = vec
        used: list[int] = []
        while rem:
            piv = rem.bit_length() - 1
            bvec = basis_t.get(piv)
            if bvec is None:
                raise RuntimeError("pullback vector outside invariant cone basis")
            rem ^= bvec
            used.append(bvec)
        return used

    if conflict_wH != 0:
        _insert_cone_basis(horizon, conflict_wH)
    for t in range(horizon - 1, -1, -1):
        for w in list(cone_basis[t + 1].values()):
            for cols, _c_mask in step_maps[t]:
                u = _gf2_mat_t_vec(cols, w)
                if u != 0:
                    _insert_cone_basis(t, u)
        if max_pullback_invariants is not None and len(cone_basis[t]) > max_pullback_invariants:
            return None

    # 6. Emit O(H * m * d^2) Tseitin-XOR RAT+RUP LRAT proof!
    # For each layer t and each w in B*_t, define Tseitin XOR chain variable z_{t,w} <-> w^T x_t
    # (or reuse x_{t,j} directly when wt(w) == 1) and prove unit clause (z_{t,w} == parity(w & p_t)).
    def _define_mask_var(layer_t: int, mask: int) -> tuple[int, list[int]]:
        bits = [state_vars[layer_t][j] for j in range(d) if (mask >> j) & 1]
        if len(bits) == 1:
            return bits[0], []
        acc = bits[0]
        def_cids: list[int] = []
        for nxt in bits[1:]:
            z, z_cids = builder.define_xor2_rat(acc, nxt, bias=0)
            def_cids.extend(z_cids)
            acc = z
        return acc, def_cids

    inv_info: list[dict[int, tuple[int, int, int, list[int]]]] = [{} for _ in range(horizon + 1)]
    # inv_info[t][w] = (z_var, expected_bit, unit_cid, def_cids)

    # Base layer t = 0
    for w in sorted(cone_basis[0].values()):
        z_var, def_cids = _define_mask_var(0, w)
        b_val = (w & anchors[0]).bit_count() & 1
        unit_lit = z_var if b_val else -z_var
        base_cids = [*init_cids, *def_cids]
        direct_base = builder.find_rup_hints((unit_lit,), base_cids)
        if direct_base is not None:
            unit_cid = builder.emit_rup_with_hints((unit_lit,), direct_base)
        else:
            base_eqs = _extract_local_xor_eqs(base_cids, builder.db, guard_lit=None)
            comb0 = _find_xor_combination(base_eqs, frozenset({z_var}))
            if comb0 is None or comb0[1] != b_val:
                return None
            derived0 = _derive_xor_target_via_er(
                builder, base_eqs, comb0[0], (z_var,), b_val, ()
            )
            if len(derived0) != 1:
                return None
            unit_cid = derived0[0]
        inv_info[0][w] = (z_var, b_val, unit_cid, def_cids)

    # Inductive step t -> t + 1
    for t in range(horizon):
        sel_disj_cid = selector_disj_cids[t]
        for w in sorted(cone_basis[t + 1].values()):
            z_next, def_next = _define_mask_var(t + 1, w)
            b_next = (w & anchors[t + 1]).bit_count() & 1
            unit_next_lit = z_next if b_next else -z_next
            guarded_cids: list[int] = []
            for gi, sv in enumerate(selector_vars[t]):
                cols, _c_mask = step_maps[t][gi]
                u = _gf2_mat_t_vec(cols, w)
                local_cids = list(step_gen_cids[t][gi]) + list(def_next)
                if u != 0:
                    for bu_vec in _decompose_in_basis(t, u):
                        _zu, _bu, u_unit_cid, u_def_cids = inv_info[t][bu_vec]
                        local_cids.extend(u_def_cids)
                        local_cids.append(u_unit_cid)
                # Fast path: check direct RUP before running ER-XOR elimination.
                direct_hints = builder.find_rup_hints((-sv, unit_next_lit), local_cids)
                if direct_hints is not None:
                    gcid = builder.emit_rup_with_hints((-sv, unit_next_lit), direct_hints)
                else:
                    local_eqs = _extract_local_xor_eqs(local_cids, builder.db, guard_lit=-sv)
                    comb = _find_xor_combination(local_eqs, frozenset({z_next}))
                    if comb is None or comb[1] != b_next:
                        return None
                    derived = _derive_xor_target_via_er(
                        builder, local_eqs, comb[0], (z_next,), b_next, (-sv,)
                    )
                    if len(derived) != 1:
                        return None
                    gcid = derived[0]
                guarded_cids.append(gcid)
            unit_cid = builder.emit_rup((unit_next_lit,), [*guarded_cids, sel_disj_cid])
            builder.emit_delete([g for g in guarded_cids if g != unit_cid])
            inv_info[t + 1][w] = (z_next, b_next, unit_cid, def_next)

    # Termination at layer H: derive empty clause () from inv_info[H][conflict_wH] + target_cids!
    term_cids = list(target_cids)
    if conflict_wH != 0:
        _zH, _bH, uH_cid, dH_cids = inv_info[horizon][conflict_wH]
        term_cids.extend(dH_cids)
        term_cids.append(uH_cid)
    direct_empty = builder.find_rup_hints((), term_cids)
    if direct_empty is not None:
        builder.emit_rup_with_hints((), direct_empty)
    else:
        term_eqs = _extract_local_xor_eqs(term_cids, builder.db, guard_lit=None)
        comb = _find_xor_combination(term_eqs, frozenset())
        if comb is None or comb[1] != 1:
            return None
        _derive_xor_target_via_er(builder, term_eqs, comb[0], (), 1, ())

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


def solve_cnf_wall1_inductive_or_er_lrat(
    dimacs_cnf: str,
    *,
    state_vars: Sequence[Sequence[int]] | None = None,
    selector_vars: Sequence[Sequence[int]] | None = None,
    max_xor_k: int = 5,
    max_enum_dim: int = 10,
    max_pullback_invariants: int | None = None,
) -> tuple[CDCLSolveResult, str]:
    """Unified Wall-1 polynomial LRAT prover returning `(CDCLSolveResult, lane_used)`.

    Lane order:
      1. `layer_inductive_lrat`: O(H) pure RUP-LRAT for time-layered reachability (d <= max_enum_dim).
      2. `affine_hull_er_lrat`: O(H * m * d^3) GF(2) affine-hull + Tseitin-XOR ER-LRAT (unbounded d!).
      3. `pnp_tseitin_xor_er_lrat`: O(poly(n)) Extended-Resolution RAT+RUP LRAT for unconditional XORs.
      4. `trimmed_cdcl_lrat`: Complete deterministic 1-UIP CDCL-LRAT fallback.
    """
    if state_vars and selector_vars:
        try:
            layered = solve_layered_inductive_lrat(
                dimacs_cnf,
                state_vars=state_vars,
                selector_vars=selector_vars,
                max_enum_dim=max_enum_dim,
            )
            if layered is not None:
                return layered, "layer_inductive_lrat"
        except RuntimeError:
            pass

        try:
            affine_er = solve_affine_hull_lrat(
                dimacs_cnf,
                state_vars=state_vars,
                selector_vars=selector_vars,
                max_pullback_invariants=max_pullback_invariants,
            )
            if affine_er is not None:
                return affine_er, "affine_hull_er_lrat"
        except RuntimeError:
            pass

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

    raw_aw = payload.get("ambient_width")
    raw_qd = payload.get("quotient_dimension")
    if type(raw_aw) is not int or raw_aw < 0:
        raise ValueError("ambient_width must be a non-negative int")
    if type(raw_qd) is not int or raw_qd < 0:
        raise ValueError("quotient_dimension must be a non-negative int")
    ambient_width = raw_aw
    quotient_dimension = raw_qd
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
