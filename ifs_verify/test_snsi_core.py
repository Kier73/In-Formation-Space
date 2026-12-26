"""Comprehensive verification & adversarial red-team test suite for SNSI Core (Laws II–V)
and its live zero-English integration with HardenedUniversalQ16Transformer."""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import numpy as np

WS_ROOT = Path(__file__).resolve().parents[2]
for _p in (WS_ROOT / "In-Formation-Space-main", WS_ROOT / "temp-main"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from tempsynth.q16_neural_rup import HardenedUniversalQ16Transformer

from ifs_verify.snsi_core import (
    H1ObstructionLifter,
    LogStabilizedDirectedGW,
    PredicateAlgebraInducer,
    ScaleInvariantRoleClassifier,
)


def _cipher(tok: str) -> str:
    return "c_" + hashlib.sha256(f"alien_cipher_2026:{tok}".encode()).hexdigest()[:12]


def test_law2_scale_invariant_roles_bridge_objects_and_alien_cipher() -> None:
    rng = np.random.default_rng(2026)
    domains = {
        "thermo": ["water", "vapor", "pressure", "boiling", "altitude", "celsius", "steam", "liquid", "barometer", "everest"],
        "circuit": ["voltage", "current", "inductor", "capacitor", "resistor", "flipflop", "clock", "metastable", "latch", "silicon"],
        "systems": ["kernel", "driver", "scheduler", "interrupt", "memory", "mutex", "deadlock", "syscall", "buffer", "cache"],
        "astro": ["planet", "pulsar", "orbit", "spectrum", "nebula", "gravity", "redshift", "photon", "telescope", "quasar"],
        "bio": ["enzyme", "ribosome", "codon", "membrane", "protein", "plasmid", "promoter", "nucleus", "mitosis", "genome"],
        "finance": ["ledger", "bond", "yield", "liquidity", "auction", "collateral", "arbitrage", "reserve", "clearing", "equity"],
    }
    glue = ["the", "in", "of", "and", "that", "because", "when", "where", "however", "therefore"]
    preds = ["requires", "causes", "reduces", "increases", "governs", "blocks"]

    docs: list[list[str]] = []
    for dname, vocab in domains.items():
        for i in range(50):
            ch = [vocab[0]] + list(rng.choice(vocab[1:], size=6, replace=False))
            p1, p2 = rng.choice(preds, size=2, replace=False)
            g1, g2, g3 = rng.choice(glue, size=3, replace=True)
            row = ["the", ch[0], p1, ch[1], g1, ch[2], p2, ch[3], g2, ch[4], "of", ch[5], g3, ch[6]]
            # Inject genuine cross-domain bridge entity ("energy") across 2 domains
            if dname in ("thermo", "circuit") and i < 25:
                row.append("energy")
            docs.append(row)

    clf = ScaleInvariantRoleClassifier(docs)
    for obj in ("water", "voltage", "kernel", "planet", "enzyme", "ledger", "energy"):
        assert clf.classify(obj) == "OBJECT", f"Expected OBJECT for {obj}, stats={clf.coherence_stats(obj)}"
    for mor in ("because", "when", "that", "the", "requires", "causes"):
        assert clf.classify(mor) == "MORPHISM", f"Expected MORPHISM for {mor}, stats={clf.coherence_stats(mor)}"
    assert clf.classify("never_seen_token_xyz") == "UNKNOWN"

    # Determinism & Cryptographic Alien-Cipher Bijection Invariance (even in reversed query order!)
    cipher_docs = [[_cipher(t) for t in d] for d in docs]
    clf_c = ScaleInvariantRoleClassifier(cipher_docs)
    test_toks = ["water", "voltage", "energy", "because", "requires", "kernel"]
    for t in reversed(test_toks):
        assert clf.classify(t) == clf_c.classify(_cipher(t))
        assert abs(clf.sem_coherence(t) - clf_c.sem_coherence(_cipher(t))) < 1e-12


def test_law3_log_stabilized_partial_directed_gw_clean_noisy_and_symmetry() -> None:
    gw = LogStabilizedDirectedGW()
    e_edges = [(0, 1), (1, 2), (2, 4), (4, 0), (4, 1), (3, 6), (1, 6), (6, 1), (3, 1), (1, 5), (5, 7), (5, 1)]
    perm8 = np.array([3, 6, 0, 5, 1, 7, 2, 4])
    m_clean = [(int(perm8[u]), int(perm8[v])) for u, v in e_edges]
    res_clean = gw.align_with_null_gate(8, e_edges, 8, m_clean, n_null=8, n_restarts=8)
    hits_clean = sum(1 for i in range(8) if int(np.argmax(res_clean["P"][i])) == int(perm8[i]))
    assert hits_clean == 8 and res_clean["dist"] < 1e-9 and res_clean["accepted"]

    # Gate 3 noisy 8v10 with connected distractors (previously failed before partial-GW slack fix!)
    perm10 = np.array([4, 9, 2, 7, 0, 5, 1, 8, 3, 6])
    m_noisy_raw = [e for e in e_edges if e != (4, 0)] + [(3, 8), (7, 9), (5, 8)]
    m_noisy = [(int(perm10[u]), int(perm10[v])) for u, v in m_noisy_raw]
    res_noisy = gw.align_with_null_gate(8, e_edges, 10, m_noisy, n_null=8, n_restarts=8)
    hits_noisy = sum(1 for i in range(8) if int(np.argmax(res_noisy["P"][i])) == int(perm10[i]))
    assert hits_noisy >= 7 and res_noisy["accepted"] and res_noisy["z_score"] < -2.0

    # Symmetry check: nA > nB preserves total mass P.sum() == 1.0 and exact 0 distortion on isometric subgraph
    sub_edges = [(0, 1), (1, 2), (2, 3), (3, 0), (0, 2), (2, 4), (4, 5)]
    sup_edges_iso = sub_edges + [(5, 6), (6, 7)]
    P_ab, d_ab = gw.align(6, sub_edges, 8, sup_edges_iso, n_restarts=8)
    P_ba, d_ba = gw.align(8, sup_edges_iso, 6, sub_edges, n_restarts=8)
    assert abs(float(P_ab.sum()) - 1.0) < 1e-9
    assert abs(float(P_ba.sum()) - 1.0) < 1e-9
    assert d_ab < 1e-9 and d_ba < 1e-9
    # Non-isometric connected distractors (with bypass shortcut 1->6 & 3->7) still preserve P.sum()==1 and low dist
    sup_edges_bypass = sub_edges + [(5, 6), (6, 7), (3, 7), (1, 6)]
    P_ab2, d_ab2 = gw.align(6, sub_edges, 8, sup_edges_bypass, n_restarts=8)
    P_ba2, d_ba2 = gw.align(8, sup_edges_bypass, 6, sub_edges, n_restarts=8)
    assert abs(float(P_ab2.sum()) - 1.0) < 1e-9 and abs(float(P_ba2.sum()) - 1.0) < 1e-9
    assert d_ab2 < 1e-2 and abs(d_ab2 - d_ba2) < 1e-9

    # Duplicate edges and self-loops in edgesB MUST NOT inflate null-model edge density:
    # 6 copies of (0,1) have only 1 distinct edge, so every 1-edge null digraph on 3 nodes is
    # isomorphic to [(0,1)] (null_mean == 0.0, accepted == False — would falsely accept if mB=6!).
    res_dup = gw.align_with_null_gate(
        3,
        [(0, 1)],
        3,
        [(0, 1)] * 6,
        n_null=4,
        n_restarts=4,
    )
    assert res_dup["null_mean"] < 1e-9 and res_dup["accepted"] is False
    res_self = gw.align_with_null_gate(
        3,
        [(0, 1)],
        3,
        [(0, 1), (0, 0), (1, 1), (2, 2)],
        n_null=4,
        n_restarts=4,
    )
    assert res_self["null_mean"] < 1e-9 and res_self["accepted"] is False

    # Out-of-bounds edges and n_null < 1 MUST raise ValueError fail-closed
    try:
        gw.align(3, [(-1, 0)], 3, [(0, 1)])
        raise AssertionError("Expected ValueError for negative edge index")
    except ValueError:
        pass
    try:
        gw.align_with_null_gate(3, [(0, 1)], 3, [(0, 1)], n_null=0)
        raise AssertionError("Expected ValueError for n_null=0")
    except ValueError:
        pass


def test_law4_h1_obstruction_lifter_and_alien_cipher_invariance() -> None:
    claims = [
        ("water", "boils_at", "100C", {"sea_level", "1013mbar", "pressure"}),
        ("water", "boils_at", "70C", {"everest", "325mbar", "pressure"}),
        ("water", "boils_at", "83C", {"la_rinconada", "540mbar", "pressure"}),
        ("iron", "symbol", "Fe", {"periodic_table"}),
    ]
    res = H1ObstructionLifter.lift(claims)
    assert res["h1_before"] == 1 and res["h1_after"] == 0
    assert res["resolutions"][("water", "boils_at")]["resolved"] is True

    # Cryptographic Alien-Cipher Bijection Invariance
    c_claims = [(_cipher(e), _cipher(s), _cipher(v), {_cipher(t) for t in ctx}) for e, s, v, ctx in claims]
    res_c = H1ObstructionLifter.lift(c_claims)
    assert res_c["h1_before"] == 1 and res_c["h1_after"] == 0
    sep_orig = {
        _cipher(v): frozenset(_cipher(t) for t in s)
        for v, s in res["resolutions"][("water", "boils_at")]["separators"].items()
    }
    assert res_c["resolutions"][(_cipher("water"), _cipher("boils_at"))]["separators"] == sep_orig

    # 3-regime lift with 1 unmarked default regime resolves cleanly (h1_after == 0)
    tri_default = [
        ("water", "phase", "solid", {"subzero"}),
        ("water", "phase", "gas", {"superheated"}),
        ("water", "phase", "liquid", set()),
    ]
    tri_res = H1ObstructionLifter.lift(tri_default)
    assert tri_res["h1_before"] == 1 and tri_res["h1_after"] == 0
    assert tri_res["lifted_sheaf"][("water", "phase", "subzero")] == "solid"
    assert tri_res["lifted_sheaf"][("water", "phase", "superheated")] == "gas"
    assert tri_res["lifted_sheaf"][("water", "phase", None)] == "liquid"

    # Unresolvable genuine contradiction (identical contexts) MUST leave h1_after == 1
    bad_claims = [
        ("sys", "mode", "on", {"ctx_a"}),
        ("sys", "mode", "off", {"ctx_a"}),
    ]
    bad_res = H1ObstructionLifter.lift(bad_claims)
    assert bad_res["h1_before"] == 1 and bad_res["h1_after"] == 1


def test_law5_alien_cipher_polarity_induction_to_q16_transformer_and_edge_cases() -> None:
    cipher_edges = {
        "rel_x9k": [
            ("e00", "e01"), ("e01", "e02"), ("e02", "e03"), ("e00", "e02"), ("e01", "e03"),
            ("e04", "e05"), ("e05", "e06"), ("e04", "e06"), ("e07", "e08"), ("e08", "e09"), ("e07", "e09"),
        ],
        "rel_m4p": [("e03", "e06"), ("e06", "e03"), ("e02", "e11"), ("e11", "e02"), ("e01", "e13"), ("e13", "e01")],
        "rel_w2z": [("e14", "e15"), ("e15", "e14"), ("e15", "e16"), ("e16", "e15"), ("e14", "e16"), ("e16", "e14")],
    }
    induced = PredicateAlgebraInducer.induce(cipher_edges)
    assert induced["rel_x9k"]["kind"] == "IMPLICATION"
    assert induced["rel_m4p"]["kind"] == "CONFLICT"
    assert induced["rel_w2z"]["kind"] == "EQUIVALENCE"

    # Compile induced zero-English sheaf directly into HardenedUniversalQ16Transformer
    ent_ids: dict[str, int] = {}

    def eid(x: str) -> int:
        return ent_ids.setdefault(x, len(ent_ids) + 1)
    cnf: list[list[int]] = []
    for pred, elist in cipher_edges.items():
        k = induced[pred]["kind"]
        for u, v in elist:
            vu, vv = eid(u), eid(v)
            if k == "IMPLICATION":
                cnf.append([-vu, vv])
            elif k == "CONFLICT":
                cnf.append([-vu, -vv])
            elif k == "EQUIVALENCE":
                cnf.extend([[-vu, vv], [-vv, vu]])

    net = HardenedUniversalQ16Transformer(max_vars=len(ent_ids) + 1)
    mem_unsat = [net.encode_clause_token(c) for c in cnf + [[eid("e00")], [eid("e04")]]]
    mem_sat = [net.encode_clause_token(c) for c in cnf + [[eid("e00")], [eid("e07")]]]
    assert net.verify_rup_step(mem_unsat, []) is True
    assert net.verify_rup_step(mem_sat, []) is False

    # Audit edge cases: 3-way conflict clique, size-2 equivalence, self-loops, transitive directed conflict
    edge_cases = {
        "tri_conflict": [("R", "G"), ("G", "R"), ("G", "B"), ("B", "G"), ("R", "B"), ("B", "R")],
        "size2_equiv": [("a", "b"), ("b", "a"), ("c", "d"), ("d", "c")],
        "self_only": [("x", "x"), ("y", "y")],
        "trans_disables": [("p", "q"), ("q", "r"), ("p", "r")],
    }
    cooccur = {"tri_conflict": 0.0, "size2_equiv": 2.5, "trans_disables": 0.05}
    res_ec = PredicateAlgebraInducer.induce(edge_cases, joint_cooccur=cooccur)
    assert res_ec["tri_conflict"]["kind"] == "CONFLICT"
    assert res_ec["size2_equiv"]["kind"] == "EQUIVALENCE"
    assert res_ec["self_only"]["kind"] == "REFLEXIVE"
    assert res_ec["trans_disables"]["kind"] == "DIRECTED_CONFLICT"
