"""Independent AOG-006 checker; does not import the producer."""
import json,sys
from pathlib import Path
A=("flip_a","flip_b","flip_c","flip_d")
def states(): return [(a,b,c,d) for a in (0,1) for b in (0,1) for c in (0,1) for d in (0,1)]
def enc(x): return tuple(x[:3])
def step(x,a):
 y=list(x); y[A.index(a)]^=1; return tuple(y)
def expected():
 ss=states(); oc=tc=wc=0
 for x in ss:
  assert (x[0]^x[1]^x[2])==sum((x[i] for i in range(3)))%2; oc+=1
  for a in A:
   y=list(enc(x))
   if a!="flip_d": y[A.index(a)]^=1
   assert tuple(y)==enc(step(x,a)); tc+=1
 for a in (0,1):
  for b in (0,1):
   for c in (0,1):
    assert (a,b,c,0)[:3]==(a,b,c,1)[:3] and (a,b,c,0)[3]!=(a,b,c,1)[3]; wc+=1
 return {"schema":"aog.partial-atlas.v1","experiment":"AOG-006","ground":{"bits":4,"states":16,"actions":list(A)},
 "partial_chart":{"name":"coarse_abc","coordinates":["a","b","c"],"forgotten":["d"],"fiber_size":2,"validity":"exact only for observer/action laws that factor through (a,b,c)"},
 "observers":{"parity_abc":"supported","bit_d":"requires one additional witness bit: d"},
 "checks":{"observer_naturality":oc,"transition_commutation":tc,"observer_obstruction_witnesses":wc,"witness_upgrades":16},
 "classification":{"semantic_obstruction":8,"insufficient_evidence":"distinct status; no semantic conclusion","resource_refusal":"distinct status; no semantic conclusion","missing_transport_witness":"explicitly requested; never guessed"},
 "examples":{"budget_refusal":{"status":"REFUSED_BUDGET","observer":"parity_abc","answer":None,"witness":None},
 "evidence_refusal":{"status":"INSUFFICIENT_EVIDENCE","observer":"parity_abc","answer":None,"witness":None},
 "bit_d_obstruction":{"status":"OBSTRUCTION_MISSING_WITNESS","observer":"bit_d","answer":None,"witness":{"missing_coordinate":"d","same_chart_value":[1,0,1],"indistinguishable_states":[[1,0,1,0],[1,0,1,1]],"different_outputs":[0,1],"minimal_additional_bits":1}},
 "coarse_to_binary_without_witness":{"status":"OBSTRUCTION_MISSING_WITNESS","value":None,"required_witness":"d"}},
 "all_contracts_pass":oc==16 and tc==64 and wc==8}
def main(path):
 report=json.loads(Path(path).read_text())
 if report!=expected(): raise SystemExit("AOG-006 independent audit: FAIL")
 print("AOG-006 independent audit: PASS")
if __name__=="__main__":
 if len(sys.argv)!=2: raise SystemExit("usage: audit_aog006.py REPORT.json")
 main(sys.argv[1])
