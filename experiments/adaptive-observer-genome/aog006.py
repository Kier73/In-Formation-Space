"""AOG-006: observer-relative partial charts and explicit information obstructions."""
from __future__ import annotations
import json
from pathlib import Path
ACTIONS=("flip_a","flip_b","flip_c","flip_d")
def states(): return [(a,b,c,d) for a in (0,1) for b in (0,1) for c in (0,1) for d in (0,1)]
def validate(x):
 if not isinstance(x,(tuple,list)) or len(x)!=4 or any(type(v) is not int or v not in (0,1) for v in x): raise ValueError("state must contain four exact Boolean integers")
 return tuple(x)
def coarse_encode(x):
 a,b,c,d=validate(x); return (a,b,c)
def coarse_fiber(q):
 if not isinstance(q,(tuple,list)) or len(q)!=3 or any(type(v) is not int or v not in (0,1) for v in q): raise ValueError("invalid coarse chart value")
 return (tuple(q)+(0,),tuple(q)+(1,))
def source_step(x,action):
 x=list(validate(x))
 if action not in ACTIONS: raise ValueError("unknown action")
 x[ACTIONS.index(action)]^=1
 return tuple(x)
def coarse_step(q,action):
 q=tuple(q)
 if action not in ACTIONS: raise ValueError("unknown action")
 if action=="flip_d": return q
 y=list(q); y[ACTIONS.index(action)]^=1; return tuple(y)
def observe(x,observer):
 a,b,c,d=validate(x)
 if observer=="parity_abc": return a^b^c
 if observer=="bit_d": return d
 raise ValueError("unknown observer")
def assess(q,observer,*,evidence_verified=True,budget=1):
 q=tuple(q); coarse_fiber(q)
 if not evidence_verified: return {"status":"INSUFFICIENT_EVIDENCE","observer":observer,"answer":None,"witness":None}
 if type(budget) is not int or budget<0: raise ValueError("budget must be a nonnegative integer")
 if budget<1: return {"status":"REFUSED_BUDGET","observer":observer,"answer":None,"witness":None}
 fiber=coarse_fiber(q); values=[observe(x,observer) for x in fiber]
 if values[0]==values[1]: return {"status":"ANSWERED","observer":observer,"answer":values[0],"witness":None}
 return {"status":"OBSTRUCTION_MISSING_WITNESS","observer":observer,"answer":None,
  "witness":{"missing_coordinate":"d","same_chart_value":list(q),"indistinguishable_states":[list(fiber[0]),list(fiber[1])],"different_outputs":values,"minimal_additional_bits":1}}
def upgrade(q,d):
 if type(d) is not int or d not in (0,1): raise ValueError("witness d must be an exact Boolean integer")
 return tuple(coarse_fiber(q)[0][:3])+(d,)
def transport_binary_to_coarse(x): return coarse_encode(x)
def transport_coarse_to_binary(q,d_witness=None):
 coarse_fiber(q)
 if d_witness is None: return {"status":"OBSTRUCTION_MISSING_WITNESS","value":None,"required_witness":"d"}
 return {"status":"TRANSPORTED","value":list(upgrade(q,d_witness))}
def build_report():
 xs=states(); oc=tc=wc=uc=0
 for x in xs:
  r=assess(coarse_encode(x),"parity_abc"); assert r["status"]=="ANSWERED" and r["answer"]==observe(x,"parity_abc"); oc+=1
  for action in ACTIONS:
   assert coarse_step(coarse_encode(x),action)==coarse_encode(source_step(x,action)); tc+=1
 for q in ((a,b,c) for a in (0,1) for b in (0,1) for c in (0,1)):
  r=assess(q,"bit_d"); assert r["status"]=="OBSTRUCTION_MISSING_WITNESS" and r["witness"]["different_outputs"]==[0,1] and r["witness"]["minimal_additional_bits"]==1; wc+=1
 for x in xs: assert upgrade(coarse_encode(x),x[3])==x; uc+=1
 refusal=assess((0,0,0),"parity_abc",budget=0)
 no_evidence=assess((0,0,0),"parity_abc",evidence_verified=False)
 no_witness=transport_coarse_to_binary((0,0,0))
 assert refusal["status"]=="REFUSED_BUDGET" and no_evidence["status"]=="INSUFFICIENT_EVIDENCE" and no_witness["status"]=="OBSTRUCTION_MISSING_WITNESS"
 return {"schema":"aog.partial-atlas.v1","experiment":"AOG-006","ground":{"bits":4,"states":16,"actions":list(ACTIONS)},
 "partial_chart":{"name":"coarse_abc","coordinates":["a","b","c"],"forgotten":["d"],"fiber_size":2,"validity":"exact only for observer/action laws that factor through (a,b,c)"},
 "observers":{"parity_abc":"supported","bit_d":"requires one additional witness bit: d"},
 "checks":{"observer_naturality":oc,"transition_commutation":tc,"observer_obstruction_witnesses":wc,"witness_upgrades":uc},
 "classification":{"semantic_obstruction":wc,"insufficient_evidence":"distinct status; no semantic conclusion","resource_refusal":"distinct status; no semantic conclusion","missing_transport_witness":"explicitly requested; never guessed"},
 "examples":{"budget_refusal":refusal,"evidence_refusal":no_evidence,"bit_d_obstruction":assess((1,0,1),"bit_d"),"coarse_to_binary_without_witness":no_witness},
 "all_contracts_pass":oc==16 and tc==64 and wc==8 and uc==16}
def main(output=None):
 report=build_report(); payload=json.dumps(report,indent=2,sort_keys=True)+"\n"
 if output: Path(output).write_text(payload,encoding="utf-8")
 else: print(payload,end="")
 return report
if __name__=="__main__":
 import argparse
 p=argparse.ArgumentParser(); p.add_argument("--output"); main(p.parse_args().output)
