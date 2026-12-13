import unittest,tempfile,json
from pathlib import Path
import aog006,audit_aog006
class AOG006Tests(unittest.TestCase):
 def test_fibres_have_two_states(self):
  for q in ((a,b,c) for a in (0,1) for b in (0,1) for c in (0,1)): self.assertEqual(len(aog006.coarse_fiber(q)),2)
 def test_supported_observer_is_constant_on_fibres(self):
  for q in ((a,b,c) for a in (0,1) for b in (0,1) for c in (0,1)): self.assertEqual(aog006.assess(q,"parity_abc")["status"],"ANSWERED")
 def test_forgotten_bit_has_constructive_obstruction(self):
  r=aog006.assess((1,0,1),"bit_d"); self.assertEqual(r["status"],"OBSTRUCTION_MISSING_WITNESS"); self.assertEqual(r["witness"]["different_outputs"],[0,1])
 def test_all_actions_commute_with_projection(self):
  for x in aog006.states():
   for action in aog006.ACTIONS: self.assertEqual(aog006.coarse_step(aog006.coarse_encode(x),action),aog006.coarse_encode(aog006.source_step(x,action)))
 def test_witness_upgrade_restores_source(self):
  for x in aog006.states(): self.assertEqual(aog006.upgrade(aog006.coarse_encode(x),x[3]),x)
 def test_no_witness_never_fabricates_state(self):
  self.assertEqual(aog006.transport_coarse_to_binary((0,1,0))["status"],"OBSTRUCTION_MISSING_WITNESS")
 def test_evidence_and_semantic_obstruction_are_distinct(self):
  self.assertEqual(aog006.assess((0,0,0),"bit_d")["status"],"OBSTRUCTION_MISSING_WITNESS")
  self.assertEqual(aog006.assess((0,0,0),"parity_abc",evidence_verified=False)["status"],"INSUFFICIENT_EVIDENCE")
 def test_budget_refusal_is_not_semantic_obstruction(self):
  self.assertEqual(aog006.assess((0,0,0),"parity_abc",budget=0)["status"],"REFUSED_BUDGET")
 def test_invalid_witness_rejected(self):
  with self.assertRaises(ValueError): aog006.upgrade((0,0,0),2)
 def test_report_and_independent_audit(self):
  r=aog006.build_report(); self.assertTrue(r["all_contracts_pass"])
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/"r.json"; p.write_text(json.dumps(r)); audit_aog006.main(str(p))
 def test_auditor_rejects_tampering(self):
  r=aog006.build_report(); r["checks"]["observer_obstruction_witnesses"]=7
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/"r.json"; p.write_text(json.dumps(r))
   with self.assertRaises(SystemExit): audit_aog006.main(str(p))
if __name__=="__main__": unittest.main()
