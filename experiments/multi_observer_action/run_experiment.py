"""Deterministic PIX-012 acceptance experiment; no browser or network access."""
import argparse, json
from pathlib import Path
from core import Stamp, ObserverEvidence, ActionModel, admit_action, Decision, wire_cost_bits

stamp=Stamp("fixture","source-r7","ground-v2","open-target","intent-v4","frame-001")
model=ActionModel("open-target","model-v3",(("enabled","true"),("target","target-panel")),(("panel","open"),))
def ev(modality,lineage,claims=None,s=stamp):
    return ObserverEvidence.make(modality,modality,lineage,s,claims if claims is not None else {"enabled":"true","target":"target-panel"})
scenarios={
 "three_distinct_observers":[ev("visual","png-capture"),ev("accessibility","ax-provider"),ev("verifier","independent-pixel-parser")],
 "shared_renderer_disguised_as_three_modalities":[ev("visual","renderer"),ev("accessibility","renderer"),ev("verifier","independent")],
 "stale_intention":[ev("visual","png"),ev("accessibility","ax",s=Stamp("fixture","source-r7","ground-v2","open-target","intent-v3","frame-001")),ev("verifier","independent")],
 "observer_disagreement":[ev("visual","png"),ev("accessibility","ax"),ev("verifier","independent",{"enabled":"true","target":"other-panel"})],
 "precondition_false_everywhere":[ev("visual","png",{"enabled":"false","target":"target-panel"}),ev("accessibility","ax",{"enabled":"false","target":"target-panel"}),ev("verifier","independent",{"enabled":"false","target":"target-panel"})],
 "missing_accessibility":[ev("visual","png"),ev("verifier","independent")]}
expected={"three_distinct_observers":Decision.ADMIT,"shared_renderer_disguised_as_three_modalities":Decision.REFUSE_LINEAGE,
 "stale_intention":Decision.REFUSE_STALE,"observer_disagreement":Decision.REFUSE_CONFLICT,
 "precondition_false_everywhere":Decision.REFUSE_MODEL,"missing_accessibility":Decision.REFUSE_MISSING}
results=[]
for name,observations in scenarios.items():
 r=admit_action(stamp,model,observations)
 results.append({"scenario":name,"expected":expected[name].value,"observed":r.decision.value,"pass":r.decision==expected[name],
 "operation_id":r.operation_id,"accepted_observers":list(r.accepted_observers),"reasons":list(r.reasons),"information_cost_bits":r.information_cost_bits})
report={"experiment":"PIX-012 multi-observer action admission","status":"deterministic synthetic fixture","scenarios":results,
 "passed":sum(x["pass"] for x in results),"total":len(results),
 "illustrative_wire_cost_bits":{"distance":2,"alphabet_size":8,"value":wire_cost_bits(2,8)},
 "limitations":["lineage IDs are supplied by the adapter and are not cryptographically authenticated",
 "in-memory ledger is not durable FileVisor integration","no browser action or external side effect is executed",
 "geometric wire cost is a declared model parameter, not measured transport cost"]}
text=json.dumps(report,indent=2,sort_keys=True)+"\n"
parser=argparse.ArgumentParser(); parser.add_argument("--output",default="-"); args=parser.parse_args()
if args.output=="-": print(text,end="")
else: Path(args.output).write_text(text)
if report["passed"]!=report["total"]: raise SystemExit(1)
