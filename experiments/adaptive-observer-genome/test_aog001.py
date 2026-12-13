import unittest
from dataclasses import replace

from aog001 import (
    CheckpointMismatch,
    EXPANDED_OVERLAY,
    GENOME,
    INITIAL_OVERLAY,
    NeedObservation,
    State,
    admit_overlay,
    all_states,
    execute_genome,
    genome_digest,
    overlay_digest,
    reference_result,
    verify_overlay_for_mode,
)


class AOG001Tests(unittest.TestCase):
    def test_immutable_genome_same_across_overlay_revision(self):
        before = genome_digest(GENOME)
        self.assertNotEqual(overlay_digest(INITIAL_OVERLAY), overlay_digest(EXPANDED_OVERLAY))
        self.assertEqual(before, genome_digest(GENOME))

    def test_mode_zero_executes_with_initial_overlay(self):
        for s in all_states():
            if s.mode == 0:
                receipt = execute_genome(s, INITIAL_OVERLAY, f"rev-{s.x}{s.p}{s.r}", "intention-v1")
                self.assertEqual(receipt.status, "COMPLETE")
                self.assertEqual(receipt.result, reference_result(s))
                self.assertEqual(receipt.fields_observed, ("mode", "p", "x"))
                self.assertEqual(receipt.field_reads, 3)

    def test_mode_one_suspends_instead_of_guessing(self):
        s = State(1, 0, 1, 1)
        with self.assertRaises(NeedObservation) as caught:
            execute_genome(s, INITIAL_OVERLAY, "rev-m1", "intention-v1")
        self.assertEqual(caught.exception.field, "r")
        self.assertEqual(caught.exception.receipt.status, "NEED_OBSERVATION")
        self.assertEqual(caught.exception.receipt.requested_field, "r")
        self.assertEqual(caught.exception.checkpoint.pc, 3)
        self.assertEqual(dict(caught.exception.checkpoint.observed), {"mode": 1, "x": 1})

    def test_verified_overlay_resumes_without_rereading_cached_fields(self):
        s = State(1, 0, 1, 1)
        with self.assertRaises(NeedObservation) as caught:
            execute_genome(s, INITIAL_OVERLAY, "rev-m1", "intention-v1")
        cert = verify_overlay_for_mode(EXPANDED_OVERLAY, 1)
        admit_overlay(cert, EXPANDED_OVERLAY, 1)
        receipt = execute_genome(s, EXPANDED_OVERLAY, "rev-m1", "intention-v1",
                                 checkpoint=caught.exception.checkpoint,
                                 activation_certificate=cert)
        self.assertEqual(receipt.result, reference_result(s))
        self.assertEqual(receipt.fields_observed, ("mode", "r", "x"))
        self.assertEqual(receipt.field_reads, 3)

    def test_overlay_change_requires_activation_certificate(self):
        s = State(1, 0, 1, 1)
        with self.assertRaises(NeedObservation) as caught:
            execute_genome(s, INITIAL_OVERLAY, "rev-1", "intention-v1")
        with self.assertRaises(PermissionError):
            execute_genome(s, EXPANDED_OVERLAY, "rev-1", "intention-v1",
                           checkpoint=caught.exception.checkpoint)

    def test_overlay_must_cover_all_states_in_mode_slice(self):
        cert = verify_overlay_for_mode(INITIAL_OVERLAY, 1)
        self.assertFalse(cert.all_match)
        with self.assertRaises(PermissionError):
            admit_overlay(cert, INITIAL_OVERLAY, 1)

    def test_expanded_overlay_is_exact_on_both_modes(self):
        for mode in (0, 1):
            cert = verify_overlay_for_mode(EXPANDED_OVERLAY, mode)
            self.assertEqual(cert.states_checked, 8)
            self.assertTrue(cert.all_match)
            admit_overlay(cert, EXPANDED_OVERLAY, mode)

    def test_resume_rejects_new_source_revision(self):
        s = State(1, 0, 1, 1)
        with self.assertRaises(NeedObservation) as caught:
            execute_genome(s, INITIAL_OVERLAY, "rev-1", "intention-v1")
        with self.assertRaises(CheckpointMismatch):
            execute_genome(s, EXPANDED_OVERLAY, "rev-2", "intention-v1",
                           checkpoint=caught.exception.checkpoint)

    def test_resume_rejects_changed_ground(self):
        s = State(1, 0, 1, 1)
        with self.assertRaises(NeedObservation) as caught:
            execute_genome(s, INITIAL_OVERLAY, "rev-1", "intention-v1")
        cert = verify_overlay_for_mode(EXPANDED_OVERLAY, 1)
        with self.assertRaises(CheckpointMismatch):
            execute_genome(s, EXPANDED_OVERLAY, "rev-1", "intention-v1",
                           checkpoint=caught.exception.checkpoint,
                           activation_certificate=cert, ground_version="aog-ground-v2")

    def test_resume_rejects_revised_intention(self):
        s = State(1, 0, 1, 1)
        with self.assertRaises(NeedObservation) as caught:
            execute_genome(s, INITIAL_OVERLAY, "rev-1", "intention-v1")
        with self.assertRaises(CheckpointMismatch):
            execute_genome(s, EXPANDED_OVERLAY, "rev-1", "intention-v2",
                           checkpoint=caught.exception.checkpoint)

    def test_receipt_changes_when_overlay_changes(self):
        s = State(1, 1, 0, 0)
        a = execute_genome(s, INITIAL_OVERLAY, "rev-1", "intention-v1")
        b = execute_genome(s, EXPANDED_OVERLAY, rev-1", "intention-v1")
        self.assertEqual(a.result, b.result)
        self.assertNotEqual(a.overlay_digest, b.overlay_digest)

    def test_all_states_match_reference_when_fully_admitted(self):
        for s in all_states():
            receipt = execute_genome(s, EXPANDED_OVERLAY, f"{s.x}{s.p}{s.r}{s.mode}", "intention-v1")
            self.assertEqual(receipt.result, reference_result(s))


if __name__ == "__main__":
    unittest.main()
