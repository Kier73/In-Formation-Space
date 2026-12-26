"""SNSI Core — Audited & Hardened Data-Free Structural Intelligence Operators (`In-Formation-Space`).

Implements four bijection-invariant, zero-English structural intelligence operators
(strictly passing the Cryptographic Alien-Cipher Equivalence Gate):

  1. ScaleInvariantRoleClassifier  (Law II: Deterministic 2D SemCoherence + Local Q75 + NormH_ctx)
  2. LogStabilizedDirectedGW       (Law III: 5-ch Partial Directed GW + Induced Subgraph + Matched Null Gate)
  3. PredicateAlgebraInducer       (Law V: Self-Loop-Aware Symmetry + Transitivity + Joint Co-Occurrence)
  4. H1ObstructionLifter           (Law IV: Bijection-Invariant H^1 != 0 Symmetric-Difference Regime Lifter)

Hardening improvements applied beyond the initial Agent Improv design:
  - Explicit single-topic degeneracy detection (`bg_std` check) in `ScaleInvariantRoleClassifier`
  - Fully deterministic, query-order-independent pairwise leave-one-out Jaccard sampling
  - Shared `INF = max(nA, nB) + 1`, zero-cost distractor slack, induced-subgraph scoring, symmetric `nA > nB`,
    log-domain Sinkhorn mass check (`|sum(T) - 1| < 1e-5`), matched-effort null gate (`dist < null_min and z < z_thresh`)
  - Complete Law IV `H1ObstructionLifter` distinguishing resolvable regime splits (`h1_after == 0`)
    from genuinely unresolvable contradictions (`h1_after > 0`)
  - Complete Law V self-loop isolation & `c_joint` disambiguation across 3-way conflict cliques,
    size-2 equivalence pairs, and transitive directed exclusion
"""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from typing import Any

import numpy as np
from scipy.optimize import linear_sum_assignment

# ==============================================================================
# 1. LAW II: DETERMINISTIC 2D OBJECT-MORPHISM ROLE CLASSIFIER (ZERO DICTIONARIES)
# ==============================================================================


class ScaleInvariantRoleClassifier:
    """Separates composable Objects (including cross-domain bridge entities) from
    Morphisms/Glue purely from corpus structure (zero English, 100% alien-cipher
    bijection invariant, deterministic & query-order independent).

    Operating envelope: requires a multi-topic corpus (`K >= 2` topics) so that
    document-level topical clustering carries non-zero background variance.
    """

    def __init__(self, doc_token_lists: list[list[str]], seed: int = 73) -> None:
        self.N = len(doc_token_lists)
        self.doc_sets = [set(toks) for toks in doc_token_lists]
        self.tok_to_docs: dict[str, list[int]] = defaultdict(list)
        self.left_n: dict[str, Counter[str]] = defaultdict(Counter)
        self.right_n: dict[str, Counter[str]] = defaultdict(Counter)
        self.freq: Counter[str] = Counter()

        for did, toks in enumerate(doc_token_lists):
            for t in self.doc_sets[did]:
                self.tok_to_docs[t].append(did)
            for i, w in enumerate(toks):
                self.freq[w] += 1
                self.left_n[w][toks[i - 1] if i > 0 else "<BOS>"] += 1
                self.right_n[w][toks[i + 1] if i + 1 < len(toks) else "<EOS>"] += 1

        # Deterministic background pairwise Jaccard distribution (depends ONLY on doc indices)
        rng = np.random.default_rng(seed)
        bg: list[float] = []
        if self.N >= 2:
            total_pairs = self.N * (self.N - 1) // 2
            if total_pairs <= 800:
                for i in range(self.N):
                    sa = self.doc_sets[i]
                    for j in range(i + 1, self.N):
                        sb = self.doc_sets[j]
                        bg.append(len(sa & sb) / max(1, len(sa | sb)))
            else:
                for _ in range(800):
                    i = int(rng.integers(0, self.N))
                    j = int(rng.integers(0, self.N))
                    if i != j:
                        sa, sb = self.doc_sets[i], self.doc_sets[j]
                        bg.append(len(sa & sb) / max(1, len(sa | sb)))
        self.bg_mean = max(float(np.mean(bg)) if bg else 0.01, 1e-6)
        self.bg_std = max(float(np.std(bg)) if bg else 0.01, 1e-6)
        self.bg_q75 = float(np.percentile(bg, 75)) if bg else self.bg_mean
        # Detect single-topic low-dispersion corpora honestly (bg_q75 close to bg_mean and high bg_mean)
        self.single_topic_warning = bool(self.N >= 4 and (self.bg_std / self.bg_mean) < 0.35 and self.bg_mean > 0.25)

    def _pairwise_jaccards(self, tok: str, max_pairs: int = 240) -> list[float]:
        """Deterministic, token-string-independent pairwise leave-one-out Jaccard similarities."""
        dids = self.tok_to_docs.get(tok, [])
        m = len(dids)
        if m < 2:
            return []
        tot_pairs = m * (m - 1) // 2
        step = max(1, tot_pairs // max_pairs)
        sims: list[float] = []
        idx = 0
        for a in range(m):
            sa = self.doc_sets[dids[a]] - {tok}
            for b in range(a + 1, m):
                if idx % step == 0:
                    sb = self.doc_sets[dids[b]] - {tok}
                    sims.append(len(sa & sb) / max(1, len(sa | sb)))
                idx += 1
        return sims

    def sem_coherence(self, tok: str, max_pairs: int = 240) -> float:
        """Deterministic ratio E[Jaccard(D1\\{w}, D2\\{w})] / bg_mean (0.0 if unseen)."""
        dids = self.tok_to_docs.get(tok, [])
        if len(dids) == 0:
            return 0.0
        if len(dids) == 1:
            return 1.0 / self.bg_mean
        sims = self._pairwise_jaccards(tok, max_pairs=max_pairs)
        return float(np.mean(sims)) / self.bg_mean

    def norm_ctx_entropy(self, tok: str) -> float:
        f = self.freq.get(tok, 0)
        if f <= 1:
            return 0.0

        def _entropy(c: Counter[str]) -> float:
            tot = sum(c.values())
            return -sum((v / tot) * math.log2(v / tot) for v in c.values())

        return 0.5 * (_entropy(self.left_n[tok]) + _entropy(self.right_n[tok])) / math.log2(f)

    def coherence_stats(self, tok: str, max_pairs: int = 240) -> dict[str, float]:
        """Full 2D role diagnostics: ratio, z_mean, z_q75 (bridge detector), norm_h, df."""
        dids = self.tok_to_docs.get(tok, [])
        df = len(dids)
        norm_h = self.norm_ctx_entropy(tok)
        if df == 0:
            return {"df": 0, "ratio": 0.0, "z_mean": 0.0, "z_q75": 0.0, "norm_h": 0.0}
        if df == 1:
            return {
                "df": 1,
                "ratio": 1.0 / self.bg_mean,
                "z_mean": (1.0 - self.bg_mean) / self.bg_std,
                "z_q75": (1.0 - self.bg_q75) / self.bg_std,
                "norm_h": norm_h,
            }
        sims = self._pairwise_jaccards(tok, max_pairs=max_pairs)
        mean_s = float(np.mean(sims))
        q75_s = float(np.percentile(sims, 75))
        return {
            "df": df,
            "ratio": mean_s / self.bg_mean,
            "z_mean": (mean_s - self.bg_mean) / self.bg_std,
            "z_q75": (q75_s - self.bg_q75) / self.bg_std,
            "norm_h": norm_h,
        }

    def classify(self, tok: str, coherence_thresh: float | None = None) -> str:
        """Classify token into OBJECT, MORPHISM, or UNKNOWN (unseen token)."""
        stats = self.coherence_stats(tok)
        if stats["df"] == 0:
            return "UNKNOWN"
        if stats["df"] == 1:
            return "OBJECT"
        if coherence_thresh is not None:
            return "OBJECT" if stats["ratio"] >= coherence_thresh else "MORPHISM"
        if stats["z_mean"] >= 0.55 or stats["z_q75"] >= 0.80:
            return "OBJECT"
        if (stats["z_mean"] >= 0.35 or stats["z_q75"] >= 0.45) and stats["norm_h"] < 0.45:
            return "OBJECT"
        return "MORPHISM"


# ==============================================================================
# 2. LAW III: LOG-STABILIZED PARTIAL DIRECTED CAUSAL GW + MATCHED NULL GATE
# ==============================================================================


class LogStabilizedDirectedGW:
    """Zero-vocabulary cross-domain relational analogy solver with strict falsifiability gate."""

    @staticmethod
    def build_directed_tensors(
        n: int, edges: list[tuple[int, int]], inf_scale: float | None = None
    ) -> list[np.ndarray]:
        inf_v = float(inf_scale if inf_scale is not None else (n + 1))
        A = np.zeros((n, n), dtype=np.float64)
        Df = np.full((n, n), inf_v, dtype=np.float64)
        Du = np.full((n, n), inf_v, dtype=np.float64)
        np.fill_diagonal(Df, 0.0)
        np.fill_diagonal(Du, 0.0)
        for u, v in edges:
            if not (0 <= u < n and 0 <= v < n):
                raise ValueError(f"Edge ({u}, {v}) out of bounds for graph size n={n}")
            A[u, v] = 1.0
            Df[u, v] = 1.0
            Du[u, v] = 1.0
            Du[v, u] = 1.0
        for k in range(n):
            Df = np.minimum(Df, Df[:, k : k + 1] + Df[k : k + 1, :])
            Du = np.minimum(Du, Du[:, k : k + 1] + Du[k : k + 1, :])
        return [A, A.T, Df / inf_v, Df.T / inf_v, Du / inf_v]

    @staticmethod
    def _log_sinkhorn(
        M: np.ndarray, log_p: np.ndarray, log_q: np.ndarray, eps: float, n_iters: int = 25
    ) -> np.ndarray:
        log_K = -M / max(eps, 1e-6)
        f = np.zeros_like(log_p)
        g = np.zeros_like(log_q)
        for _ in range(n_iters):
            A = log_K + g[None, :]
            m = A.max(axis=1)
            f = log_p - (m + np.log(np.exp(A - m[:, None]).sum(axis=1)))
            B = log_K + f[:, None]
            m2 = B.max(axis=0)
            g = log_q - (m2 + np.log(np.exp(B - m2[None, :]).sum(axis=0)))
        return np.exp(log_K + f[:, None] + g[None, :])

    @staticmethod
    def _node_features(A: np.ndarray) -> np.ndarray:
        A2 = A @ A
        F = np.stack([A.sum(0), A.sum(1), A2.sum(0), A2.sum(1)], axis=1)
        return F / np.maximum(F.max(axis=0, keepdims=True), 1.0)

    def align(
        self,
        nA: int,
        edgesA: list[tuple[int, int]],
        nB: int,
        edgesB: list[tuple[int, int]],
        alpha_feat: float = 0.08,
        eps: float = 0.015,
        outer_iters: int = 45,
        n_restarts: int = 10,
        seed: int = 73,
    ) -> tuple[np.ndarray, float]:
        if nA < 1 or nB < 1:
            raise ValueError("Both graphs must have >= 1 node.")

        swapped = False
        if nA > nB:
            swapped = True
            nA, edgesA, nB, edgesB = nB, edgesB, nA, edgesA

        inf_scale = float(max(nA, nB) + 1)
        C_A = self.build_directed_tensors(nA, edgesA, inf_scale=inf_scale)
        C_B = self.build_directed_tensors(nB, edgesB, inf_scale=inf_scale)
        pad = nB - nA
        nAp = nB

        C_Ap = []
        for CA in C_A:
            M = np.zeros((nAp, nAp), dtype=np.float64)
            M[:nA, :nA] = CA
            C_Ap.append(M)

        p = np.full(nAp, 1.0 / nAp)
        q = np.full(nB, 1.0 / nB)
        lp, lq = np.log(p), np.log(q)

        FA = np.zeros((nAp, 4), dtype=np.float64)
        FA[:nA] = self._node_features(C_A[0])
        FB = self._node_features(C_B[0])
        M_feat = np.sum((FA[:, None, :] - FB[None, :, :]) ** 2, axis=2)
        if pad > 0:
            M_feat[nA:, :] = 0.0

        p_real = np.zeros(nAp, dtype=np.float64)
        p_real[:nA] = 1.0 / nAp
        const_A = sum(((CA**2) @ p_real)[:, None] for CA in C_Ap)

        def induced_subgraph_dist(col_idx: np.ndarray) -> float:
            num, den = 0.0, 0.0
            for CA, CB in zip(C_A, C_B):
                CB_sub = CB[np.ix_(col_idx, col_idx)]
                num += float(np.sum((CA - CB_sub) ** 2))
                den += float(np.sum(CA**2) + np.sum(CB_sub**2))
            return num / max(den, 1e-12)

        best_P: np.ndarray | None = None
        best_d = float("inf")
        rng = np.random.default_rng(seed)
        for r in range(n_restarts):
            if r == 0:
                T = self._log_sinkhorn(M_feat, lp, lq, eps=0.15)
            elif r == 1:
                T = np.outer(p, q)
            else:
                T = rng.dirichlet(np.ones(nB), size=nAp) / nAp

            for it in range(outer_iters):
                ce = eps * (0.12 + 2.5 * ((1.0 - it / outer_iters) ** 2))
                q_real = T[:nA, :].sum(axis=0)
                M = const_A + alpha_feat * M_feat
                for CA, CB in zip(C_Ap, C_B):
                    cb_term = (CB**2) @ q_real
                    M[:nA, :] = M[:nA, :] + cb_term[None, :]
                    M = M - (CA @ T @ CB.T + CA.T @ T @ CB)
                if pad > 0:
                    M[nA:, :] = 0.0
                T = 0.5 * T + 0.5 * self._log_sinkhorn(M, lp, lq, ce)

            assert abs(float(T.sum()) - 1.0) < 1e-5, f"Sinkhorn mass drift: {T.sum()}"
            ri, ci = linear_sum_assignment(-T[:nA, :])
            P_sub = np.zeros((nA, nB), dtype=np.float64)
            P_sub[ri, ci] = 1.0 / nA
            d = induced_subgraph_dist(ci)
            if d < best_d:
                best_d, best_P = d, P_sub

        assert best_P is not None
        if swapped:
            best_P = best_P.T
        return best_P, best_d

    def align_with_null_gate(
        self,
        nA: int,
        edgesA: list[tuple[int, int]],
        nB: int,
        edgesB: list[tuple[int, int]],
        n_null: int = 10,
        n_restarts: int = 8,
        z_thresh: float = -2.0,
        seed: int = 2026,
    ) -> dict[str, Any]:
        """Matched-shape null-hypothesis gate with identical optimization effort for query and nulls."""
        if n_null < 1:
            raise ValueError(f"n_null must be >= 1, got {n_null}")
        P, dist = self.align(nA, edgesA, nB, edgesB, n_restarts=n_restarts, seed=seed)
        rng = np.random.default_rng(seed)
        null_dists: list[float] = []
        mB = min(len({(u, v) for u, v in edgesB if u != v}), nB * max(0, nB - 1))
        for k in range(n_null):
            ne: set[tuple[int, int]] = set()
            while len(ne) < mB:
                u, v = int(rng.integers(0, nB)), int(rng.integers(0, nB))
                if u != v:
                    ne.add((u, v))
            _, dn = self.align(nA, edgesA, nB, list(ne), n_restarts=n_restarts, seed=seed + 1 + k)
            null_dists.append(dn)
        mu = float(np.mean(null_dists))
        sd = max(float(np.std(null_dists)), 1e-9)
        z_score = (dist - mu) / sd
        return {
            "P": P,
            "dist": dist,
            "null_mean": mu,
            "null_std": sd,
            "null_min": min(null_dists),
            "z_score": z_score,
            "accepted": bool(dist < min(null_dists) and z_score < z_thresh),
        }


# ==============================================================================
# 3. LAW V: UNSUPERVISED ZERO-ENGLISH PREDICATE POLARITY INDUCTION
# ==============================================================================


class PredicateAlgebraInducer:
    """Induces IMPLICATION / DIRECTED_CONFLICT / CONFLICT / EQUIVALENCE / REFLEXIVE
    purely from graph symmetry, transitivity, reflexivity & optional joint co-occurrence.
    100% invariant under bijective cryptographic renaming of entities and predicates.
    """

    @staticmethod
    def induce(
        edge_dict: dict[str, list[tuple[str, str]]],
        joint_cooccur: dict[str, float] | None = None,
    ) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        for pred, elist in edge_dict.items():
            raw_set = set(elist)
            self_loops = sum(1 for (u, v) in raw_set if u == v)
            eset = {(u, v) for (u, v) in raw_set if u != v}
            R = self_loops / max(1, len(raw_set))
            c_joint = joint_cooccur.get(pred, None) if joint_cooccur else None

            if not eset:
                kind = "REFLEXIVE" if self_loops > 0 else "UNKNOWN"
                out[pred] = {
                    "kind": kind,
                    "symmetry": 0.0,
                    "transitivity": 0.0,
                    "reflexivity": round(R, 3),
                    "two_paths": 0,
                }
                continue

            S = sum(1 for (u, v) in eset if (v, u) in eset) / len(eset)
            two_p, trans = 0, 0
            for (u, v) in eset:
                for (v2, w) in eset:
                    if v == v2 and u != w:
                        two_p += 1
                        if (u, w) in eset:
                            trans += 1
            T = trans / max(1, two_p)

            if S < 0.25:
                if c_joint is not None and c_joint < 0.2:
                    kind = "DIRECTED_CONFLICT"
                elif T > 0.25 or (c_joint is not None and c_joint > 1.0):
                    kind = "IMPLICATION"
                else:
                    kind = "UNKNOWN"
            elif S > 0.70:
                if c_joint is not None and c_joint < 0.2:
                    kind = "CONFLICT"
                elif c_joint is not None and c_joint > 1.0:
                    kind = "EQUIVALENCE"
                elif T < 0.15:
                    kind = "CONFLICT"
                elif T > 0.50:
                    kind = "EQUIVALENCE"
                else:
                    kind = "UNKNOWN"
            else:
                kind = "UNKNOWN"

            out[pred] = {
                "kind": kind,
                "symmetry": round(S, 3),
                "transitivity": round(T, 3),
                "reflexivity": round(R, 3),
                "two_paths": two_p,
            }
        return out


# ==============================================================================
# 4. LAW IV: BIJECTION-INVARIANT H^1 != 0 SHEAF OBSTRUCTION LIFTER
# ==============================================================================


class H1ObstructionLifter:
    """Detects H^1 != 0 sheaf gluing obstructions—where the same (entity, slot) takes
    contradictory values across local patches—and resolves them via bijection-invariant
    symmetric-difference regime lifting, restoring a consistent fibered sheaf (H^1 = 0).

    Operates exclusively on opaque token sets (zero English, 100% alien-cipher invariant).
    """

    @staticmethod
    def detect_obstructions(
        claims: list[tuple[str, str, str, set[str] | frozenset[str]]],
    ) -> dict[tuple[str, str], dict[str, list[frozenset[str]]]]:
        grouped: dict[tuple[str, str], dict[str, list[frozenset[str]]]] = defaultdict(
            lambda: defaultdict(list)
        )
        for ent, slot, val, ctx in claims:
            grouped[(ent, slot)][val].append(frozenset(ctx))
        return {k: dict(vmap) for k, vmap in grouped.items() if len(vmap) > 1}

    @staticmethod
    def lift(
        claims: list[tuple[str, str, str, set[str] | frozenset[str]]],
    ) -> dict[str, Any]:
        grouped: dict[tuple[str, str], dict[str, list[frozenset[str]]]] = defaultdict(
            lambda: defaultdict(list)
        )
        for ent, slot, val, ctx in claims:
            grouped[(ent, slot)][val].append(frozenset(ctx))

        lifted_sheaf: dict[tuple[str, str, str | None], str] = {}
        resolutions: dict[tuple[str, str], dict[str, Any]] = {}
        h1_before = 0
        h1_after = 0

        for (ent, slot), vmap in grouped.items():
            if len(vmap) == 1:
                only_val = next(iter(vmap))
                lifted_sheaf[(ent, slot, None)] = only_val
                continue

            h1_before += 1
            val_cores = {v: set.intersection(*(set(c) for c in ctxs)) for v, ctxs in vmap.items()}
            val_unions = {v: set.union(*(set(c) for c in ctxs)) for v, ctxs in vmap.items()}

            separators: dict[str, frozenset[str]] = {}
            for v in vmap:
                other_union = set().union(*(val_unions[v2] for v2 in vmap if v2 != v))
                separators[v] = frozenset(val_cores[v] - other_union)

            non_empty_sep = [v for v, s in separators.items() if len(s) > 0]
            all_separated = len(non_empty_sep) == len(vmap)
            # General k-regime complement lift: if k - 1 regimes carry mutually exclusive
            # separator tokens, the remaining single unmarked regime is uniquely identified
            # by the absence of all k - 1 separator sets (generalizes binary complement).
            default_complement = len(non_empty_sep) == len(vmap) - 1 and len(vmap) >= 2

            if all_separated or default_complement:
                if all_separated:
                    for v, sep in separators.items():
                        for rtok in sorted(sep):
                            lifted_sheaf[(ent, slot, rtok)] = v
                else:
                    default_val = next(v for v, s in separators.items() if len(s) == 0)
                    for v in non_empty_sep:
                        for rtok in sorted(separators[v]):
                            lifted_sheaf[(ent, slot, rtok)] = v
                    lifted_sheaf[(ent, slot, None)] = default_val
                resolutions[(ent, slot)] = {"resolved": True, "separators": separators}
            else:
                h1_after += 1
                resolutions[(ent, slot)] = {"resolved": False, "separators": separators}

        return {
            "h1_before": h1_before,
            "h1_after": h1_after,
            "lifted_sheaf": lifted_sheaf,
            "resolutions": resolutions,
        }


__all__ = [
    "H1ObstructionLifter",
    "LogStabilizedDirectedGW",
    "PredicateAlgebraInducer",
    "ScaleInvariantRoleClassifier",
]
