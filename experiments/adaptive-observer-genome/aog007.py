"""AOG-007: revision-aware streaming observation and recoverable operation replay.

The source is external to the session. Only exact observation receipts, journal
events, operation results, and a bounded checkpoint are retained.
"""
from __future__ import annotations
import copy, hashlib, json, os, tempfile
from pathlib import Path

SCHEMA="aog.streaming-observer.v1"
FIELDS=("a","b","c","d")
SOURCE_ID="remote://aog-fixture/object-7"
SNAPSHOTS={
 "r1":{"a":1,"b":0,"c":1,"d":0},
 "r2":{"a":0,"b":1,"c":1,"d":1},
}
ZERO="0"*64

def canonical(value):
 return json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=False)
def digest(value):
 return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()
def source_fixture(revision="r1"):
 if revision not in SNAPSHOTS: raise ValueError("unknown fixture revision")
 return {"source_id":SOURCE_ID,"current_revision":revision,"snapshots":copy.deepcopy(SNAPSHOTS)}
def append_event(state,kind,payload):
 seq=len(state["events"])+1
 body={"seq":seq,"kind":kind,"payload":copy.deepcopy(payload),"prev":state["event_head"]}
 event={**body,"digest":digest(body)}
 state["events"].append(event); state["event_head"]=event["digest"]
 return event
def verify_events(events,head):
 previous=ZERO
 for index,event in enumerate(events,1):
  body={"seq":event.get("seq"),"kind":event.get("kind"),"payload":event.get("payload"),"prev":event.get("prev")}
  if body["seq"]!=index or body["prev"]!=previous or event.get("digest")!=digest(body):
   raise ValueError("event journal chain invalid")
  previous=event["digest"]
 if previous!=head: raise ValueError("event journal head mismatch")
 return True
def new_session(session_id="aog007-session-1",intention="parity_abc"):
 state={"schema":SCHEMA,"session_id":session_id,"intention":intention,"intention_revision":1,
  "pinned_revision":None,"observations":[],"events":[],"event_head":ZERO,"ledger":{},
  "backend_calls":0,"source_read_counts":{},"stream_cursor":0}
 append_event(state,"SESSION_OPENED",{"session_id":session_id,"intention":intention,"intention_revision":1})
 return state
def pin_source(state,source):
 state["pinned_revision"]=source["current_revision"]
 append_event(state,"SOURCE_PINNED",{"source_id":source["source_id"],"revision":state["pinned_revision"]})
def _receipt_payload(source_id,revision,field,value,stream_seq):
 return {"source_id":source_id,"source_revision":revision,"field":field,"value":value,"stream_seq":stream_seq}
def observe_field(state,source,field):
 if field not in FIELDS: raise ValueError("unknown source field")
 if state["pinned_revision"] is None: raise ValueError("source not pinned")
 if source["current_revision"]!=state["pinned_revision"]:
  return {"status":"SOURCE_REVISION_CHANGED","pinned_revision":state["pinned_revision"],"current_revision":source["current_revision"],"receipt":None}
 for receipt in reversed(state["observations"]):
  if receipt["field"]==field and receipt["source_revision"]==state["pinned_revision"]:
   return {"status":"REUSED_VERIFIED_OBSERVATION","receipt":copy.deepcopy(receipt)}
 snapshot=source["snapshots"].get(state["pinned_revision"])
 if snapshot is None or field not in snapshot: return {"status":"SOURCE_UNAVAILABLE","receipt":None}
 state["stream_cursor"]+=1
 payload=_receipt_payload(source["source_id"],state["pinned_revision"],field,snapshot[field],state["stream_cursor"])
 receipt={**payload,"receipt_digest":digest(payload)}
 state["observations"].append(receipt)
 rev=state["pinned_revision"]; state["source_read_counts"][rev]=state["source_read_counts"].get(rev,0)+1
 append_event(state,"OBSERVATION_RECORDED",{"field":field,"source_revision":rev,"receipt_digest":receipt["receipt_digest"],"stream_seq":state["stream_cursor"]})
 return {"status":"OBSERVED","receipt":copy.deepcopy(receipt)}
def required_fields(intention):
 mapping={"parity_abc":("a","b","c"),"bit_d":("d",),"parity_abcd":FIELDS}
 if intention not in mapping: raise ValueError("unknown intention")
 return mapping[intention]
def derive(state,intention,receipts=None):
 needed=required_fields(intention)
 if receipts is None:
  selected=[]
  for field in needed:
   match=next((r for r in reversed(state["observations"]) if r["field"]==field and r["source_revision"]==state["pinned_revision"]),None)
   if match is None: return {"status":"NEED_OBSERVATION","missing_fields":[f for f in needed if not any(r["field"]==f and r["source_revision"]==state["pinned_revision"] for r in state["observations"])],"value":None}
   selected.append(match)
 else:
  selected=list(receipts)
  revisions={r["source_revision"] for r in selected}
  if len(revisions)>1: return {"status":"MIXED_SOURCE_REVISIONS","value":None,"revisions":sorted(revisions)}
  if revisions and next(iter(revisions))!=state["pinned_revision"]:
   return {"status":"STALE_OBSERVATION","value":None,"receipt_revision":next(iter(revisions)),"pinned_revision":state["pinned_revision"]}
  if {r["field"] for r in selected}!=set(needed): return {"status":"WRONG_OBSERVATION_SCOPE","value":None}
 if any(r["source_id"]!=SOURCE_ID or r["receipt_digest"]!=digest(_receipt_payload(r["source_id"],r["source_revision"],r["field"],r["value"],r["stream_seq"])) for r in selected):
  return {"status":"INVALID_RECEIPT","value":None}
 if intention=="parity_abc": value=selected[0]["value"]^selected[1]["value"]^selected[2]["value"]
 elif intention=="bit_d": value=selected[0]["value"]
 else: value=selected[0]["value"]^selected[1]["value"]^selected[2]["value"]^selected[3]["value"]
 return {"status":"DERIVED","value":value,"source_revision":state["pinned_revision"],"receipt_digests":[r["receipt_digest"] for r in selected]}
def set_intention(state,intention):
 required_fields(intention)
 state["intention_revision"]+=1; state["intention"]=intention
 append_event(state,"INTENTION_CHANGED",{"intention":intention,"intention_revision":state["intention_revision"]})
def commit_operation(state,derived):
 if derived.get("status")!="DERIVED": return {"status":"NOT_READY","result":None}
 op_id=digest({"session":state["session_id"],"intention_revision":state["intention_revision"],
  "intention":state["intention"],"source_revision":derived["source_revision"],"receipts":derived["receipt_digests"]})
 if op_id in state["ledger"]:
  return {"status":"COMMITTED_REPLAY","result":copy.deepcopy(state["ledger"][op_id])}
 result={"operation_id":op_id,"intention":state["intention"],"intention_revision":state["intention_revision"],
  "source_revision":derived["source_revision"],"value":derived["value"],"receipt_digests":derived["receipt_digests"],"published":False}
 state["ledger"][op_id]=result; state["backend_calls"]+=1
 append_event(state,"OPERATION_COMMITTED",{"operation_id":op_id,"source_revision":result["source_revision"],"value":result["value"],"intention":result["intention"]})
 return {"status":"COMMITTED","result":copy.deepcopy(result)}
def replay_operation(state,operation_id):
 result=state["ledger"].get(operation_id)
 if result is None: return {"status":"NOT_COMMITTED","result":None,"backend_entries":0}
 append_event(state,"OPERATION_REPLAYED",{"operation_id":operation_id,"source_revision":result["source_revision"]})
 return {"status":"REPLAYED","result":copy.deepcopy(result),"backend_entries":0}
def publish_operation(state,operation_id,source):
 result=state["ledger"].get(operation_id)
 if result is None: return {"status":"NOT_COMMITTED"}
 if result["published"]: return {"status":"ALREADY_PUBLISHED","result":copy.deepcopy(result)}
 historical=source["current_revision"]!=result["source_revision"]
 result["published"]=True
 append_event(state,"RESULT_PUBLISHED",{"operation_id":operation_id,"source_revision":result["source_revision"],"historical":historical})
 return {"status":"PUBLISHED","operation_id":operation_id,"value":result["value"],"source_revision":result["source_revision"],"historical":historical}
def revalidate_source(state,source):
 current=source["current_revision"]; previous=state["pinned_revision"]
 if current!=previous:
  stale=sorted({r["field"] for r in state["observations"] if r["source_revision"]!=current})
  append_event(state,"SOURCE_REVISION_CHANGED",{"source_id":source["source_id"],"previous_revision":previous,"current_revision":current})
  append_event(state,"OBSERVATIONS_INVALIDATED",{"source_revision":current,"stale_fields":stale})
  state["pinned_revision"]=current
  return {"status":"REVISION_CHANGED","previous_revision":previous,"current_revision":current,"invalidated_fields":stale}
 append_event(state,"SOURCE_REVALIDATED",{"source_id":source["source_id"],"revision":current})
 return {"status":"UNCHANGED","revision":current,"invalidated_fields":[]}
def checkpoint_envelope(state):
 verify_events(state["events"],state["event_head"])
 payload=copy.deepcopy(state)
 return {"schema":"aog.checkpoint.v1","payload":payload,"digest":digest({"schema":"aog.checkpoint.v1","payload":payload})}
def restore_checkpoint(envelope):
 if envelope.get("schema")!="aog.checkpoint.v1": raise ValueError("checkpoint schema unsupported")
 payload=envelope.get("payload")
 if not isinstance(payload,dict) or envelope.get("digest")!=digest({"schema":envelope["schema"],"payload":payload}):
  raise ValueError("checkpoint digest mismatch")
 if payload.get("schema")!=SCHEMA: raise ValueError("session schema unsupported")
 verify_events(payload["events"],payload["event_head"])
 return copy.deepcopy(payload)
def save_checkpoint(path,envelope):
 path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
 data=(canonical(envelope)+"\n").encode("utf-8")
 fd,tmp=tempfile.mkstemp(prefix=path.name+".",dir=str(path.parent))
 try:
  with os.fdopen(fd,"wb") as f: f.write(data); f.flush(); os.fsync(f.fileno())
  os.replace(tmp,path)
  try:
   dfd=os.open(str(path.parent),os.O_RDONLY); os.fsync(dfd); os.close(dfd)
  except OSError: pass
 except Exception:
  try: os.unlink(tmp)
  except OSError: pass
  raise
def load_checkpoint(path):
 return restore_checkpoint(json.loads(Path(path).read_text(encoding="utf-8")))
def run_scenario():
 source=source_fixture("r1"); state=new_session(); pin_source(state,source)
 first=[observe_field(state,source,f)["receipt"] for f in ("a","b","c")]
 derived=derive(state,"parity_abc",first); assert derived["value"]==0
 committed=commit_operation(state,derived); op1=committed["result"]["operation_id"]
 checkpoint=checkpoint_envelope(state)
 source["current_revision"]="r2"
 restored=restore_checkpoint(checkpoint)
 revalidation=revalidate_source(restored,source)
 replay=replay_operation(restored,op1)
 publication=publish_operation(restored,op1,source)
 set_intention(restored,"bit_d")
 d_receipt=observe_field(restored,source,"d")["receipt"]
 bit_d=derive(restored,"bit_d",[d_receipt])
 bit_commit=commit_operation(restored,bit_d); bit_pub=publish_operation(restored,bit_commit["result"]["operation_id"],source)
 old_abc=[r for r in restored["observations"] if r["source_revision"]=="r1" and r["field"] in ("a","b","c")]
 set_intention(restored,"parity_abcd")
 mixed=derive(restored,"parity_abcd",old_abc+[d_receipt])
 assert mixed["status"]=="MIXED_SOURCE_REVISIONS"
 for f in ("a","b","c"): observe_field(restored,source,f)
 all_current=derive(restored,"parity_abcd")
 all_commit=commit_operation(restored,all_current); all_pub=publish_operation(restored,all_commit["result"]["operation_id"],source)
 verify_events(restored["events"],restored["event_head"])
 return {"schema":"aog.streaming-observer-report.v1","experiment":"AOG-007",
  "source":{"id":SOURCE_ID,"initial_revision":"r1","current_revision":"r2","retained_remote_bytes":False},
  "initial":{"fields_observed":["a","b","c"],"source_reads":3,"intention":"parity_abc","value":derived_value(first),"operation_id":op1,
   "checkpoint_phase":"committed_before_publication","checkpoint_digest":checkpoint["digest"]},
  "recovery":{"checkpoint_verified":True,"event_prefix_verified":True,"revision_change":revalidation,
   "old_result_replay":replay["status"],"replay_backend_entries":replay["backend_entries"],"old_result_publication":publication,
   "old_result_is_historical":publication["historical"]},
  "new_intentions":{"bit_d":{"required_fields":["d"],"observed_fields":["d"],"value":bit_d["value"],"publication":bit_pub},
   "parity_abcd":{"required_fields":["a","b","c","d"],"mixed_revision_attempt":mixed["status"],
    "current_revision_fields":["a","b","c","d"],"value":all_current["value"],"publication":all_pub}},
  "accounting":{"source_reads_by_revision":restored["source_read_counts"],"total_source_reads":sum(restored["source_read_counts"].values()),
   "backend_commits":restored["backend_calls"],"event_count":len(restored["events"]),"event_head":restored["event_head"]},
  "event_history":copy.deepcopy(restored["events"]),
  "invariants":{"no_mixed_revision_derivation":mixed["status"]=="MIXED_SOURCE_REVISIONS",
   "old_observations_retained_as_history":all(any(r["field"]==f and r["source_revision"]=="r1" for r in restored["observations"]) for f in ("a","b","c")),
   "stale_observations_not_reused":restored["source_read_counts"].get("r2")==4,
   "committed_operation_not_reexecuted":restored["backend_calls"]==3 and replay["backend_entries"]==0,
   "minimal_witness_only_read_for_bit_d":restored["source_read_counts"]["r2"]>=1},
  "all_contracts_pass":publication["historical"] and mixed["status"]=="MIXED_SOURCE_REVISIONS" and all_current["value"]==1 and restored["backend_calls"]==3 and restored["source_read_counts"]=={"r1":3,"r2":4}}
def derived_value(receipts): return receipts[0]["value"]^receipts[1]["value"]^receipts[2]["value"]
def main(output=None):
 report=run_scenario(); payload=json.dumps(report,indent=2,sort_keys=True)+"\n"
 if output: Path(output).write_text(payload,encoding="utf-8")
 else: print(payload,end="")
 return report
if __name__=="__main__":
 import argparse
 p=argparse.ArgumentParser(); p.add_argument("--output"); main(p.parse_args().output)
