import unittest
from aog002 import ACTIONS,ground,task,partition_by,projection_partition,task_sufficient,transition_congruent,transition_counterexample,refine_to_congruence,summarize

class AOG002Tests(unittest.TestCase):
    def test_ground_and_involutions(self):
        self.assertEqual(len(ground()),16)
        for a in ACTIONS:
            for s in ground(): self.assertEqual(s.flip(a).flip(a),s)
    def test_task_partition_sufficient(self):
        p=partition_by(ground(),task)
        self.assertEqual(len(p),2); self.assertTrue(task_sufficient(p))
    def test_task_sufficiency_not_transition_congruence(self):
        p=partition_by(ground(),task); self.assertFalse(transition_congruent(p))
        w=transition_counterexample(p); self.assertIsNotNone(w)
        self.assertEqual(task(w["left"]),task(w["right"]))
        self.assertNotEqual(w["left_target_block"],w["right_target_block"])
    def test_initial_projection_not_sufficient(self):
        self.assertFalse(task_sufficient(projection_partition(("x","p","mode"))))
    def test_full_projection_sufficient_and_congruent(self):
        p=projection_partition(("x","p","r","mode"))
        self.assertTrue(task_sufficient(p)); self.assertTrue(transition_congruent(p))
        self.assertEqual(len(p),16)
    def test_refinement_finds_eight_two_state_orbits(self):
        initial=partition_by(ground(),task); stable=refine_to_congruence(initial)
        self.assertTrue(transition_congruent(stable)); self.assertTrue(task_sufficient(stable))
        self.assertEqual(len(stable),8); self.assertTrue(all(len(b)==2 for b in stable))
        for b in stable:
            l,r=b
            self.assertEqual(l.mode,r.mode)
            self.assertEqual((l.x^r.x,l.p^r.p,l.r^r.r),(1,1,1))
            self.assertTrue(any(set(b)<=set(old) for old in initial))
    def test_summary(self):
        result=summarize()
        self.assertEqual(result["stable_refinement_blocks"],8)
        self.assertFalse(result["task_partition_is_transition_congruent"])
        self.assertTrue(result["stable_refinement_is_transition_congruent"])
        self.assertTrue(result["stable_refinement_is_two_state_orbits"])
    def test_invalid_fields(self):
        with self.assertRaises(ValueError): projection_partition(("x","x"))
        with self.assertRaises(ValueError): projection_partition(("bad",))

if __name__=="__main__": unittest.main()
