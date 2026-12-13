"""AOG-005: exact multi-representation transport and intention-directed selection.

One 4-bit source Ground is exposed through binary, nonlinear, character and
one-hot representations. Every representation is checked against the same
source actions and observers. Costs are declared symbolic operation counts,
not measured timings.
"""
from __future__ import annotations
import json
from pathlib import Path
from typing import Any

REPRESENTATIONS = ("binary", "nonlinear", "character", "one_hot")
ACTIONS = ("flip_a", "flip_b", "flip_c", "flip_d")
OBSERVERS = ("sheared_bit", "original_d", "parity")
MODULUS = 257

def states():
    return [(a, b, c, d) for a in (0, 1) for b in (0, 1)
            for c in (0, 1) for d in (0, 1)]

def state_index(x):
    a, b, c, d = x
    return (a << 3) | (b << 2) | (c << 1) | d

def validate_x(x):
    if (not isinstance(x, (tuple, list)) or len(x) != 4
            or any(type(v) is not int or v not in (0, 1) for v in x)):
        raise ValueError("source state must be four exact Boolean integers")
    return tuple(x)

def encode(rep, x):
    a, b, c, d = validate_x(x)
    if rep == "binary":
        return (a, b, c, d)
    if rep == "nonlinear":
        # Reversible cubic shear: e = d XOR (a AND b AND c).
        return (a, b, c, d ^ (a & b & c))
    if rep == "character":
        return tuple(1 if bit == 0 else MODULUS - 1 for bit in (a, b, c, d))
    if rep == "one_hot":
        out = [0] * 16
        out[state_index((a, b, c, d))] = 1
        return tuple(out)
    raise ValueError("unknown representation")

def decode(rep, value):
    if rep == "binary":
        return validate_x(value)
    if rep == "nonlinear":
        if not isinstance(value, (tuple, list)) or len(value) != 4:
            raise ValueError("nonlinear state must have four coordinates")
        a, b, c, e = validate_x(value)
        return (a, b, c, e ^ (a & b & c))
    if rep == "character":
        if not isinstance(value, (tuple, list)) or len(value) != 4:
            raise ValueError("character state must have four coordinates")
        bits = []
        for z in value:
            if type(z) is not int or z not in (1, MODULUS - 1):
                raise ValueError("character coordinate must be +1 or -1 mod 257")
            bits.append(0 if z == 1 else 1)
        return tuple(bits)
    if rep == "one_hot":
        if not isinstance(value, (tuple, list)) or len(value) != 16:
            raise ValueError("one-hot state must have 16 coordinates")
        if any(type(v) is not int or v not in (0, 1) for v in value):
            raise ValueError("one-hot coordinates must be exact bits")
        if sum(value) != 1:
            raise ValueError("one-hot state must contain exactly one active coordinate")
        return tuple((value.index(1) >> shift) & 1 for shift in (3, 2, 1, 0))
    raise ValueError("unknown representation")

def source_step(x, action):
    x = list(validate_x(x))
    if action not in ACTIONS:
        raise ValueError("unknown action")
    index = ACTIONS.index(action)
    x[index] ^= 1
    return tuple(x)

def step(rep, value, action):
    if action not in ACTIONS:
        raise ValueError("unknown action")
    if rep == "binary":
        return encode(rep, source_step(decode(rep, value), action))
    if rep == "nonlinear":
        a, b, c, e = validate_x(value)
        if action == "flip_a":
            return (a ^ 1, b, c, e ^ (b & c))
        if action == "flip_b":
            return (a, b ^ 1, c, e ^ (a & c))
        if action == "flip_c":
            return (a, b, c ^ 1, e ^ (a & b))
        return (a, b, c, e ^ 1)
    if rep == "character":
        z = list(value)
        if len(z) != 4 or any(type(v) is not int or v not in (1, MODULUS - 1) for v in z):
            raise ValueError("invalid character state")
        z[ACTIONS.index(action)] = (-z[ACTIONS.index(action)]) % MODULUS
        return tuple(z)
    if rep == "one_hot":
        x = decode(rep, value)
        return encode(rep, source_step(x, action))
    raise ValueError("unknown representation")

def transport(source_rep, target_rep, value):
    return encode(target_rep, decode(source_rep, value))

def observer_source(x, observer):
    a, b, c, d = validate_x(x)
    if observer == "sheared_bit":
        return d ^ (a & b & c)
    if observer == "original_d":
        return d
    if observer == "parity":
        return a ^ b ^ c ^ d
    raise ValueError("unknown observer")

def observe(rep, value, observer):
    if rep == "binary":
        a, b, c, d = validate_x(value)
        if observer == "sheared_bit":
            return d ^ (a & b & c)
        if observer == "original_d":
            return d
        if observer == "parity":
            return a ^ b ^ c ^ d
    elif rep == "nonlinear":
        a, b, c, e = validate_x(value)
        if observer == "sheared_bit":
            return e
        if observer == "original_d":
            return e ^ (a & b & c)
        if observer == "parity":
            return a ^ b ^ c ^ e ^ (a & b & c)
    elif rep == "character":
        if observer == "original_d":
            z = value[3]
            if z not in (1, MODULUS - 1):
                raise ValueError("invalid character coordinate")
            return 0 if z == 1 else 1
        return observer_source(decode(rep, value), observer)
    elif rep == "one_hot":
        if len(value) != 16 or any(type(v) is not int or v not in (0, 1) for v in value) or sum(value) != 1:
            raise ValueError("invalid one-hot state")
        return sum(value[i] * observer_source(
            tuple((i >> shift) & 1 for shift in (3, 2, 1, 0)), observer)
            for i in range(16))
    raise ValueError("unknown representation or observer")

def decode_cost(rep, observer):
    # Explicit symbolic primitive counts for these direct decoders.
    costs = {
        "binary": {"sheared_bit": 3, "original_d": 1, "parity": 3},
        "nonlinear": {"sheared_bit": 1, "original_d": 3, "parity": 5},
        "character": {"sheared_bit": 7, "original_d": 1, "parity": 7},
        "one_hot": {"sheared_bit": 31, "original_d": 31, "parity": 31},
    }
    return costs[rep][observer]

def transition_cost(rep, action):
    if rep == "binary":
        return 1
    if rep == "nonlinear":
        return 3 if action in ("flip_a", "flip_b", "flip_c") else 1
    if rep == "character":
        return 1
    if rep == "one_hot":
        return 16
    raise ValueError("unknown representation")

def conversion_cost(rep):
    return {"binary": 0, "nonlinear": 3, "character": 4, "one_hot": 16}[rep]

def choose_representation(observer, query_count=8, action_word=("flip_d",), budget=None):
    if observer not in OBSERVERS or type(query_count) is not int or query_count < 1:
        raise ValueError("invalid observer or query_count")
    action_word = tuple(action_word)
    if any(a not in ACTIONS for a in action_word):
        raise ValueError("invalid action word")
    rows = []
    for rep in REPRESENTATIONS:
        transition = sum(transition_cost(rep, a) for a in action_word)
        readout = query_count * decode_cost(rep, observer)
        conversion = conversion_cost(rep)
        # Fixed symbolic audit charge: all 16 states and 4 actions checked.
        verification = 64
        total = conversion + transition + readout + verification
        rows.append({"representation": rep, "conversion": conversion,
                     "transition": transition, "readout": readout,
                     "verification": verification, "total": total})
    feasible = [r for r in rows if budget is None or r["total"] <= budget]
    if not feasible:
        return {"status": "REFUSED_BUDGET", "observer": observer,
                "query_count": query_count, "action_word": list(action_word),
                "budget": budget, "candidates": rows, "selected": None}
    selected = min(feasible, key=lambda r: (r["total"], REPRESENTATIONS.index(r["representation"])))
    return {"status": "SELECTED", "observer": observer,
            "query_count": query_count, "action_word": list(action_word),
            "budget": budget, "candidates": rows,
            "selected": selected["representation"]}

def build_report():
    xs = states()
    # Every representation is an injective encoding of the same 16 source states.
    roundtrips = {rep: all(decode(rep, encode(rep, x)) == x for x in xs)
                  for rep in REPRESENTATIONS}
    transport_checks = 0
    for src in REPRESENTATIONS:
        for dst in REPRESENTATIONS:
            for x in xs:
                lhs = transport(src, dst, encode(src, x))
                rhs = encode(dst, x)
                if lhs != rhs:
                    raise AssertionError("transport failed source identity")
                transport_checks += 1

    commutation_checks = 0
    for rep in REPRESENTATIONS:
        for x in xs:
            for action in ACTIONS:
                left = step(rep, encode(rep, x), action)
                right = encode(rep, source_step(x, action))
                if left != right:
                    raise AssertionError(f"transition does not commute: {rep}/{action}/{x}")
                commutation_checks += 1

    observer_checks = 0
    for rep in REPRESENTATIONS:
        for x in xs:
            for observer in OBSERVERS:
                got = observe(rep, encode(rep, x), observer)
                expected = observer_source(x, observer)
                if got != expected:
                    raise AssertionError(f"observer mismatch: {rep}/{observer}/{x}")
                observer_checks += 1

    # Verify all direct A->C maps against every two-hop A->B->C route.
    path_checks = 0
    for src in REPRESENTATIONS:
        for mid in REPRESENTATIONS:
            for dst in REPRESENTATIONS:
                for x in xs:
                    start = encode(src, x)
                    direct = transport(src, dst, start)
                    via = transport(mid, dst, transport(src, mid, start))
                    if direct != via:
                        raise AssertionError("transport path dependence")
                    path_checks += 1

    selections = [
        choose_representation("sheared_bit", 8, ("flip_d",)),
        choose_representation("original_d", 8, ("flip_d",)),
        choose_representation("parity", 8, ("flip_a", "flip_b")),
    ]
    return {
        "schema": "aog.representation-atlas.v1",
        "experiment": "AOG-005",
        "ground": {"state_bits": 4, "states": 16, "actions": list(ACTIONS),
                   "observer_functions": list(OBSERVERS),
                   "nonlinear_chart": "e = d XOR (a AND b AND c)"},
        "representations": {
            "binary": {"dimension": 4, "kind": "source bits"},
            "nonlinear": {"dimension": 4, "kind": "reversible cubic shear"},
            "character": {"dimension": 4, "kind": "sign characters over F_257"},
            "one_hot": {"dimension": 16, "kind": "exact basis vectors"},
        },
        "checks": {
            "source_states": len(xs),
            "roundtrip_all_representations": roundtrips,
            "pairwise_transport_checks": transport_checks,
            "transition_commutation_checks": commutation_checks,
            "observer_naturality_checks": observer_checks,
            "two_hop_path_independence_checks": path_checks,
        },
        "selections": selections,
        "cost_semantics": "Declared symbolic operation counts; not wall time or hardware benchmark.",
        "all_exact_contracts_pass": all(roundtrips.values())
            and transport_checks == 4 * 4 * 16
            and commutation_checks == 4 * 16 * 4
            and observer_checks == 4 * 16 * 3
            and path_checks == 4 * 4 * 4 * 16,
    }

def main(output=None):
    report = build_report()
    payload = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if output:
        Path(output).write_text(payload, encoding="utf-8")
    else:
        print(payload, end="")
    return report

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--output")
    main(parser.parse_args().output)
