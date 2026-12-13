import json
import tempfile
import unittest
from pathlib import Path
import aog005
import audit_aog005

class AOG005Tests(unittest.TestCase):
    def test_nonlinear_chart_is_a_bijection_and_involution(self):
        for x in aog005.states():
            y=aog005.encode("nonlinear",x)
            self.assertEqual(aog005.decode("nonlinear",y),x)
            self.assertEqual(aog005.encode("nonlinear",y),x)

    def test_all_four_representations_roundtrip(self):
        for rep in aog005.REPRESENTATIONS:
            for x in aog005.states():
                self.assertEqual(aog005.decode(rep,aog005.encode(rep,x)),x)

    def test_nonlinear_actions_are_conjugate_to_source_actions(self):
        for x in aog005.states():
            y=aog005.encode("nonlinear",x)
            for action in aog005.ACTIONS:
                self.assertEqual(aog005.step("nonlinear",y,action),
                                 aog005.encode("nonlinear",aog005.source_step(x,action)))

    def test_character_actions_are_diagonal_sign_flips(self):
        for x in aog005.states():
            z=aog005.encode("character",x)
            for action in aog005.ACTIONS:
                self.assertEqual(aog005.step("character",z,action),
                                 aog005.encode("character",aog005.source_step(x,action)))

    def test_one_hot_actions_are_permutations(self):
        for x in aog005.states():
            v=aog005.encode("one_hot",x)
            for action in aog005.ACTIONS:
                out=aog005.step("one_hot",v,action)
                self.assertEqual(sum(out),1)
                self.assertEqual(aog005.decode("one_hot",out),aog005.source_step(x,action))

    def test_all_observers_are_natural_across_representations(self):
        for rep in aog005.REPRESENTATIONS:
            for x in aog005.states():
                for observer in aog005.OBSERVERS:
                    self.assertEqual(aog005.observe(rep,aog005.encode(rep,x),observer),
                                     aog005.observer_source(x,observer))

    def test_every_pairwise_transport_is_exact(self):
        for source in aog005.REPRESENTATIONS:
            for target in aog005.REPRESENTATIONS:
                for x in aog005.states():
                    start=aog005.encode(source,x)
                    self.assertEqual(aog005.transport(source,target,start),
                                     aog005.encode(target,x))

    def test_transport_paths_are_independent(self):
        for source in aog005.REPRESENTATIONS:
            for middle in aog005.REPRESENTATIONS:
                for target in aog005.REPRESENTATIONS:
                    for x in aog005.states():
                        start=aog005.encode(source,x)
                        direct=aog005.transport(source,target,start)
                        via=aog005.transport(middle,target,
                            aog005.transport(source,middle,start))
                        self.assertEqual(direct,via)

    def test_intention_changes_preferred_representation(self):
        f=aog005.choose_representation("sheared_bit",8,("flip_d",))
        g=aog005.choose_representation("original_d",8,("flip_d",))
        self.assertEqual(f["selected"],"nonlinear")
        self.assertEqual(g["selected"],"binary")

    def test_conversion_and_verification_costs_are_charged(self):
        r=aog005.choose_representation("sheared_bit",8,())
        for candidate in r["candidates"]:
            self.assertGreaterEqual(candidate["total"],candidate["conversion"]+candidate["verification"])

    def test_budget_refusal_is_not_unreachable(self):
        r=aog005.choose_representation("sheared_bit",8,(),budget=1)
        self.assertEqual(r["status"],"REFUSED_BUDGET")
        self.assertIsNone(r["selected"])

    def test_report_passes_independent_audit(self):
        report=aog005.build_report()
        self.assertTrue(report["all_exact_contracts_pass"])
        self.assertTrue(audit_aog005.audit(report))

    def test_independent_audit_rejects_tampering(self):
        report=aog005.build_report()
        report["checks"]["pairwise_transport_checks"]-=1
        self.assertFalse(audit_aog005.audit(report))

    def test_invalid_character_and_one_hot_states_refused(self):
        with self.assertRaises(ValueError): aog005.decode("character",(1,1,1,0))
        with self.assertRaises(ValueError): aog005.decode("one_hot",(0,)*16)
        with self.assertRaises(ValueError): aog005.decode("one_hot",(1,1)+(0,)*14)

if __name__=="__main__":
    unittest.main()
