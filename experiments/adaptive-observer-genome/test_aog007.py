import json,os,subprocess,sys,tempfile,time,unittest
from pathlib import Path
import aog007,audit_aog007
class AOG007Tests(unittest.TestCase):
 def test_full_scenario_and_independent_audit(self):
  r=aog007.run_scenario(); self.assertTrue(r["all_contracts_pass"])
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/"r.json"; p.write_text(json.dumps(r)); audit_aog007.main(str(p))
 def test_checkpoint_rejects_payload_tampering(self):
  s=aog007.new_session(); source=aog007.source_fixture(); aog007.pin_source(s,source)
  env=aog007.checkpoint_envelope(s); env["payload"]["pinned_revision"]="r2"
  with self.assertRaises(ValueError): aog007.restore_checkpoint(env)
 def test_checkpoint_rejects_event_chain_tampering(self):
  s=aog007.new_session(); env=aog007.checkpoint_envelope(s)
  env["payload"]["events"][0]["payload"]["intention"]="bit_d"
  env["digest"]=aog007.digest({"schema":env["schema"],"payload":env["payload"]})
  with self.assertRaises(ValueError): aog007.restore_checkpoint(env)
 def test_source_revision_change_blocks_read_until_revalidation(self):
  s=aog007.new_session(); src=aog007.source_fixture(); aog007.pin_source(s,src)
  aog007.observe_field(s,src,"a"); src["current_revision"]="r2"
  self.assertEqual(aog007.observe_field(s,src,"b")["status"],"SOURCE_REVISION_CHANGED")
  self.assertEqual(aog007.revalidate_source(s,src)["status"],"REVISION_CHANGED")
  self.assertEqual(aog007.observe_field(s,src,"b")["status"],"OBSERVED")
 def test_old_receipt_is_not_current_after_revalidation(self):
  s=aog007.new_session(); src=aog007.source_fixture(); aog007.pin_source(s,src)
  old=[aog007.observe_field(s,src,f)["receipt"] for f in ("a","b","c")]
  src["current_revision"]="r2"; aog007.revalidate_source(s,src)
  self.assertEqual(aog007.derive(s,"parity_abc",old)["status"],"STALE_OBSERVATION")
 def test_mixed_revision_join_refused(self):
  s=aog007.new_session(); src=aog007.source_fixture(); aog007.pin_source(s,src)
  old=[aog007.observe_field(s,src,f)["receipt"] for f in ("a","b","c")]
  src["current_revision"]="r2"; aog007.revalidate_source(s,src)
  new=aog007.observe_field(s,src,"d")["receipt"]
  self.assertEqual(aog007.derive(s,"parity_abcd",old+[new])["status"],"MIXED_SOURCE_REVISIONS")
 def test_same_revision_witness_extension_reads_only_missing_bit(self):
  s=aog007.new_session(); src=aog007.source_fixture(); aog007.pin_source(s,src)
  abc=[aog007.observe_field(s,src,f)["receipt"] for f in ("a","b","c")]
  aog007.set_intention(s,"bit_d")
  d=aog007.observe_field(s,src,"d")["receipt"]
  self.assertEqual(aog007.derive(s,"bit_d",[d])["value"],0)
  self.assertEqual(s["source_read_counts"],{"r1":4})
 def test_exact_operation_retry_never_reexecutes(self):
  s=aog007.new_session(); src=aog007.source_fixture(); aog007.pin_source(s,src)
  rr=[aog007.observe_field(s,src,f)["receipt"] for f in ("a","b","c")]
  d=aog007.derive(s,"parity_abc",rr); first=aog007.commit_operation(s,d)
  again=aog007.commit_operation(s,d)
  self.assertEqual(first["status"],"COMMITTED"); self.assertEqual(again["status"],"COMMITTED_REPLAY")
  self.assertEqual(s["backend_calls"],1)
 def test_publish_marks_old_revision_historical(self):
  s=aog007.new_session(); src=aog007.source_fixture(); aog007.pin_source(s,src)
  rr=[aog007.observe_field(s,src,f)["receipt"] for f in ("a","b","c")]
  op=aog007.commit_operation(s,aog007.derive(s,"parity_abc",rr))["result"]["operation_id"]
  src["current_revision"]="r2"
  self.assertTrue(aog007.publish_operation(s,op,src)["historical"])
 def test_journal_chain_rejects_tampering(self):
  s=aog007.new_session(); s["events"][0]["kind"]="FAKE"
  with self.assertRaises(ValueError): aog007.verify_events(s["events"],s["event_head"])
 def test_atomic_checkpoint_round_trip(self):
  s=aog007.new_session(); env=aog007.checkpoint_envelope(s)
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/"checkpoint.json"; aog007.save_checkpoint(p,env)
   self.assertEqual(aog007.load_checkpoint(p),s)
 def test_real_child_process_kill_and_restore(self):
  with tempfile.TemporaryDirectory() as d:
   cp=Path(d)/"session.json"; marker=Path(d)/"ready"
   worker=Path(__file__).with_name("aog007_crash_worker.py")
   proc=subprocess.Popen([sys.executable,str(worker),str(cp),str(marker)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
   try:
    deadline=time.time()+10
    while time.time()<deadline and not marker.exists() and proc.poll() is None: time.sleep(.02)
    self.assertTrue(marker.exists(),"worker did not reach committed/unpublished cut")
    info=json.loads(marker.read_text()); self.assertEqual(info["phase"],"committed_before_publication")
    proc.kill(); proc.wait(timeout=5)
    self.assertIsNotNone(aog007.load_checkpoint(cp))
    restored=aog007.load_checkpoint(cp)
    self.assertEqual(len(restored["ledger"]),1)
    self.assertFalse(next(iter(restored["ledger"].values()))["published"])
    self.assertEqual(restored["backend_calls"],1)
   finally:
    if proc.poll() is None: proc.kill(); proc.wait(timeout=5)
 def test_auditor_rejects_modified_report(self):
  r=aog007.run_scenario(); r["accounting"]["total_source_reads"]=99
  with self.assertRaises(ValueError): audit_aog007.audit(r)
if __name__=="__main__": unittest.main()
