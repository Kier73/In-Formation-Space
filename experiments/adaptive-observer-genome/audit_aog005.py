"""Independent AOG-005 audit. Does not import the report producer."""
from __future__ import annotations
import json
import sys
from pathlib import Path

REPS = ("binary", "nonlinear", "character", "one_hot")
ACTIONS = ("flip_a", "flip_b", "flip_c", "flip_d")
OBS = ("sheared_bit", "original_d", "parity")
P = 257

def all_states():
    return [(a,b,c,d) for a in (0,1) for b in (0,1) for c in (0,1) for d in (0,1)]

def idx(x):
    return (x[0]<<3)|(x[1]<<2)|(x[2]<<1)|x[3]

def enc(rep,x):
    a,b,c,d=x
    if rep=="binary": return x
    if rep=="nonlinear": return (a,b,c,d^(a&b&c))
    if rep=="character": return tuple(1 if v==0 else P-1 for v in x)
    if rep=="one_hot": return tuple(1 if i==idx(x) else 0 for i in range(16))
    raise ValueError("bad representation")

def dec(rep,v):
    if rep=="binary": return tuple(v)
    if rep=="nonlinear":
        a,b,c,e=v
        return (a,b,c,e^(a&b&c))
    if rep=="character":
        if any(type(z) is not int or z not in (1,P-1) for z in v): raise ValueError("bad character")
        return tuple(0 if z==1 else 1 for z in v)
    if rep=="one_hot":
        if len(v)!=16 or any(type(z) is not int or z not in (0,1) for z in v) or sum(v)!=1: raise ValueError("bad one-hot")
        i=v.index(1)
        return tuple((i>>s)&1 for s in (3,2,1,0))
    raise ValueError("bad representation")

def source_step(x,a):
    y=list(x); y[ACTIONS.index(a)]^=1; return tuple(y)

def step(rep,v,a):
    if rep=="binary": return enc(rep,source_step(dec(rep,v),a))
    if rep=="nonlinear":
        x=list(v); a0,b,c,e=x
        if a=="flip_a": return (a0^1,b,c,e^(b&c))
        if a=="flip_b": return (a0,b^1,c,e^(a0&c))
        if a=="flip_c": return (a0,b,c^1,e^(a0&b))
        return (a0,b,c,e^1)
    if rep=="character":
        z=list(v); k=ACTIONS.index(a); z[k]=(-z[k])%P; return tuple(z)
    if rep=="one_hot": return enc(rep,source_step(dec(rep,v),a))
    raise ValueError("bad representation")

def obs_source(x,o):
    a,b,c,d=x
    if o=="sheared_bit": return d^(a&b&c)
    if o=="original_d": return d
    if o=="parity": return a^b^c^d
    raise ValueError("bad observer")

def obs(rep,v,o):
    if rep=="binary":
        a,b,c,d=v
        if o=="sheared_bit": return d^(a&b&c)
        if o=="original_d": return d
        if o=="parity": return a^b^c^d
    if rep=="nonlinear":
        a,b,c,e=v
        if o=="sheared_bit": return e
        if o=="original_d": return e^(a&b&c)
        if o=="parity": return a^b^c^e^(a&b&c)
    if rep=="character":
        if o=="original_d":
            z=v[3]
            if type(z) is not int or z not in (1,P-1): raise ValueError("bad character")
            return 0 if z==1 else 1
        return obs_source(dec(rep,v),o)
    if rep=="one_hot":
        if len(v)!=16 or any(type(z) is not int or z not in (0,1) for z in v) or sum(v)!=1:
            raise ValueError("bad one-hot")
        return sum(v[i]*obs_source(tuple((i>>s)&1 for s in (3,2,1,0)),o) for i in range(16))
    raise ValueError("bad observation")

def c_decode(r,o):
    return {"binary":{"sheared_bit":3,"original_d":1,"parity":3},
            "nonlinear":{"sheared_bit":1,"original_d":3,"parity":5},
            "character":{"sheared_bit":7,"original_d":1,"parity":7},
            "one_hot":{"sheared_bit":31,"original_d":31,"parity":31}}[r][o]

def c_step(r,a):
    if r=="binary" or r=="character": return 1
    if r=="nonlinear": return 3 if a in ("flip_a","flip_b","flip_c") else 1
    return 16

def c_convert(r):
    return {"binary":0,"nonlinear":3,"character":4,"one_hot":16}[r]

def expected_report():
    xs=all_states()
    rt={r:all(dec(r,enc(r,x))==x for x in xs) for r in REPS}
    tc=cc=oc=pc=0
    for s in REPS:
        for t in REPS:
            for x in xs:
                assert enc(t,dec(s,enc(s,x)))==enc(t,x)
                tc+=1
    for r in REPS:
        for x in xs:
            for a in ACTIONS:
                assert step(r,enc(r,x),a)==enc(r,source_step(x,a))
                cc+=1
            for o in OBS:
                assert obs(r,enc(r,x),o)==obs_source(x,o)
                oc+=1
    for s in REPS:
        for m in REPS:
            for t in REPS:
                for x in xs:
                    start=enc(s,x)
                    assert enc(t,dec(m,enc(m,dec(s,start))))==enc(t,x)
                    pc+=1
    selections=[]
    for o,word in (("sheared_bit",("flip_d",)),("original_d",("flip_d",)),("parity",("flip_a","flip_b"))):
        rows=[]
        for r in REPS:
            conv=c_convert(r); trans=sum(c_step(r,a) for a in word)
            read=8*c_decode(r,o); verify=64
            rows.append({"representation":r,"conversion":conv,"transition":trans,
                         "readout":read,"verification":verify,"total":conv+trans+read+verify})
        best=min(rows,key=lambda row:(row["total"],REPS.index(row["representation"])))
        selections.append({"status":"SELECTED","observer":o,"query_count":8,
                           "action_word":list(word),"budget":None,"candidates":rows,
                           "selected":best["representation"]})
    return {
        "schema":"aog.representation-atlas.v1","experiment":"AOG-005",
        "ground":{"state_bits":4,"states":16,"actions":list(ACTIONS),
                 "observer_functions":list(OBS),
                 "nonlinear_chart":"e = d XOR (a AND b AND c)"},
        "representations":{"binary":{"dimension":4,"kind":"source bits"},
          "nonlinear":{"dimension":4,"kind":"reversible cubic shear"},
          "character":{"dimension":4,"kind":"sign characters over F_257"},
          "one_hot":{"dimension":16,"kind":"exact basis vectors"}},
        "checks":{"source_states":16,"roundtrip_all_representations":rt,
          "pairwise_transport_checks":tc,"transition_commutation_checks":cc,
          "observer_naturality_checks":oc,"two_hop_path_independence_checks":pc},
        "selections":selections,
        "cost_semantics":"Declared symbolic operation counts; not wall time or hardware benchmark.",
        "all_exact_contracts_pass":all(rt.values()) and tc==256 and cc==256 and oc==192 and pc==1024,
    }

def audit(report):
    return report == expected_report()

def main(path):
    report=json.loads(Path(path).read_text(encoding="utf-8"))
    if not audit(report):
        raise SystemExit("AOG-005 independent audit: FAIL")
    print("AOG-005 independent audit: PASS")
    return True

if __name__=="__main__":
    if len(sys.argv)!=2: raise SystemExit("usage: audit_aog005.py REPORT.json")
    main(sys.argv[1])
