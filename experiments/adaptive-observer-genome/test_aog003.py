import unittest
from run_aog003 import run

class AOG003Tests(unittest.TestCase):
    def test_independent_javascript_realizer_conforms_and_resumes(self):
        result = run()
        self.assertEqual(result["states_cross_checked"], 16)
        self.assertEqual(result["complete_outputs_matching"], 16)
        self.assertEqual(result["restricted_mode1_suspensions"], 8)
        self.assertEqual(result["cross_runtime_checkpoint_resume"], "PASS")
        self.assertTrue(result["python_javascript_semantic_matches"])

if __name__ == "__main__":
    unittest.main()
