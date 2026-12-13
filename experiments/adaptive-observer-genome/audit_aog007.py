"""Independent AOG-007 auditor. It does not import the producer."""
import hashlib,json,sys
from pathlib import Path
ZERO="0"*64
def canon(x): return json.dumps(x,sort_keys=True,separators=(",",":"),ensure_ascii=False)
def sha(x): return hashlib.sha256(canon(x).encode()).hexdigest()
def expected_events():
 # Reconstruct the event prefix and suffix independently from the declared protocol.
 e=[]; head=ZERO
 def add(kind,payload):
  nonlocal head
  body={"seq":len(e)+1,"kind":kind,"payload":payload,"prev":head}
  head=sha(body); e.append({**body,"digest":head})
 add("SESSION_OPENED",{"session_id":"aog007-session-1","intention":"parity_abc","intention_revision":1})
 add("SOURCE_PINNED",{"source_id":"remote://aog-fixture/object-7","revision":"r1"})
 # Stream sequence is deterministic: a,b,c at r1; then d,a,b,c at r2.
 vals={"a":1,"b":0,"c":1,"d":0}
 receipts={}
 for i,f in enumerate(("a","b","c"),1):
  p={"source_id":"remote://aog-fixture/object-7","source_revision":"r1","field":f,"value":vals[f],"stream_seq":i}
  receipts[f]=sha(p); add("OBSERVATION_RECORDED",{"field":f,"source_revision":"r1","receipt_digest":receipts[f],"stream_seq":i})
 op1=sha({"session":"aog007-session-1","intention_revision":1,"intention":"parity_abc","source_revision":"r1","receipts":[receipts[f] for f in ("a","b","c")]})
 add("OPERATION_COMMITTED",{"operation_id":op1,"source_revision":"r1","value":0,"intention":"parity_abc"})
 add("SOURCE_REVISION_CHANGED",{"source_id":"remote://aog-fixture/object-7","previous_revision":"r1","current_revision":"r2"})
 add("OBSERVATIONS_INVALIDATED",{"source_revision":"r2","stale_fields":["a","b","c"]})
 add("OPERATION_REPLAYED",{"operation_id":op1,"source_revision":"r1"})
 add("RESULT_PUBLISHED",{"operation_id":op1,"source_revision":"r1","historical":True})
 add("INTENTION_CHANGED",{"intention":"bit_d","intention_revision":2})
 vals2={"a":0,"b":1,"c":1,"d":1}
 def read(f):
  i=len([x for x in e if x["kind"]=="OBSERVATION_RECORDED"])+1
  p={"source_id":"remote://aog-fixture/object-7","source_revision":"r2","field":f,"value":vals2[f],"stream_seq":i}
  rd=sha(p); add("OBSERVATION_RECORDED",{"field":f,"source_revision":"r2","receipt_digest":rd,"stream_seq":i}); return rd
 rd=read("d")
 op2=sha({"session":"aog007-session-1","intention_revision":2,"intention":"bit_d","source_revision":"r2","receipts":[rd]})
 add("OPERATION_COMMITTED",{"operation_id":op2,"source_revision":"r2","value":1,"intention":"bit_d"})
 add("RESULT_PUBLISHED",{"operation_id":op2,"source_revision":"r2","historical":False})
 add("INTENTION_CHANGED",{"intention":"parity_abcd","intention_revision":3})
 rs={f:read(f) for f in ("a","b","c")}
 op3=sha({"session":"aog007-session-1","intention_revision":3,"intention":"parity_abcd","source_revision":"r2","receipts":[rs[f] for f in ("a","b","c")]+[rd]})
 add("OPERATION_COMMITTED",{"operation_id":op3,"source_revision":"r2","value":1,"intention":"parity_abcd"})
 add("RESULT_PUBLISHED",{"operation_id":op3,"source_revision":"r2","historical":False})
 return e,head,op1,op2,op3
def audit(report):
 e,head,op1,op2,op3=expected_events()
 if report.get("event_history")!=e: raise ValueError("event history differs from independent reconstruction")
 previous=ZERO
 for index,event in enumerate(report["event_history"],1):
  body={"seq":event.get("seq"),"kind":event.get("kind"),"payload":event.get("payload"),"prev":event.get("prev")}
  if body["seq"]!=index or body["prev"]!=previous or event.get("digest")!=sha(body): raise ValueError("event history hash chain invalid")
  previous=event["digest"]
 if previous!=head: raise ValueError("event history head mismatch")
 if report["schema"]!="aog.streaming-observer-report.v1" or report["experiment"]!="AOG-007": raise ValueError("report identity mismatch")
 if report["initial"]["value"]!=0 or report["initial"]["fields_observed"]!=["a","b","c"]: raise ValueError("initial projection mismatch")
 if report["initial"]["checkpoint_phase"]!="committed_before_publication": raise ValueError("wrong checkpoint cut")
 if report["initial"]["operation_id"]!=op1: raise ValueError("initial operation identity mismatch")
 if report["recovery"]["revision_change"]!={"status":"REVISION_CHANGED","previous_revision":"r1","current_revision":"r2","invalidated_fields":["a","b","c"]}: raise ValueError("revision invalidation mismatch")
 if report["recovery"]["old_result_replay"]!="REPLAYED" or report["recovery"]["replay_backend_entries"]!=0: raise ValueError("committed result was not replayed")
 if not report["recovery"]["old_result_is_historical"] or not report["recovery"]["old_result_publication"]["historical"]: raise ValueError("old result not marked historical")
 if report["new_intentions"]["bit_d"]["observed_fields"]!=["d"] or report["new_intentions"]["bit_d"]["value"]!=1: raise ValueError("minimal witness acquisition mismatch")
 if report["new_intentions"]["parity_abcd"]["mixed_revision_attempt"]!="MIXED_SOURCE_REVISIONS": raise ValueError("mixed revisions were not refused")
 if report["new_intentions"]["parity_abcd"]["current_revision_fields"]!=["a","b","c","d"] or report["new_intentions"]["parity_abcd"]["value"]!=1: raise ValueError("current revision reconstruction mismatch")
 accounting=report["accounting"]
 if accounting!={"source_reads_by_revision":{"r1":3,"r2":4},"total_source_reads":7,"backend_commits":3,"event_count":len(e),"event_head":head}: raise ValueError("accounting or event head mismatch")
 if report["invariants"]!={"no_mixed_revision_derivation":True,"old_observations_retained_as_history":True,"stale_observations_not_reused":True,"committed_operation_not_reexecuted":True,"minimal_witness_only_read_for_bit_d":True}: raise ValueError("invariant projection mismatch")
 if not report["all_contracts_pass"]: raise ValueError("producer did not mark all contracts passed")
 return True
def main(path):
 r=json.loads(Path(path).read_text(encoding="utf-8")); audit(r); print("AOG-007 independent audit: PASS")
if __name__=="__main__":
 if len(sys.argv)!=2: raise SystemExit("usage: audit_aog007.py REPORT.json")
 main(sys.argv[1])
