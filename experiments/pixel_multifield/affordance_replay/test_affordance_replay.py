import dataclasses
import unittest
from contracts import ActionCandidate, SnapshotStamp, admit_action


def make_stamp(**changes):
    values={"source_id":"fixture-source","ground_version":"pixel-ground-v1",
            "source_revision":12,"intention_id":"navigate-workspace",
            "intention_revision":4,"frame_digest":"a"*64}
    values.update(changes)
    return SnapshotStamp(**values)


def make_candidate(*,enabled=True,**stamp_changes):
    return ActionCandidate(make_stamp(**stamp_changes),"advance","advance",
                           "button","Advance workspace",enabled)


class AffordanceContractTests(unittest.TestCase):
    def test_exact_capture_and_intention_are_required(self):
        item=make_candidate()
        self.assertEqual(admit_action(item,item.stamp).status,"ready")
        self.assertEqual(admit_action(item,dataclasses.replace(item.stamp,frame_digest="b"*64)).status,"stale_frame")
        self.assertEqual(admit_action(item,dataclasses.replace(item.stamp,intention_revision=5)).status,"intention_mismatch")
        self.assertEqual(admit_action(item,dataclasses.replace(item.stamp,ground_version="pixel-ground-v2")).status,"ground_mismatch")

    def test_same_pixels_do_not_override_a_new_source_revision(self):
        item=make_candidate()
        advanced=dataclasses.replace(item.stamp,source_revision=13)
        self.assertEqual(item.stamp.frame_digest,advanced.frame_digest)
        self.assertEqual(admit_action(item,advanced).status,"stale_source_revision")

    def test_disabled_and_unknown_are_not_executable(self):
        self.assertEqual(admit_action(make_candidate(enabled=False),make_stamp()).status,"disabled")
        self.assertEqual(admit_action(make_candidate(enabled=None),make_stamp()).status,"unknown_precondition")

    def test_source_identity_is_part_of_admission(self):
        item=make_candidate()
        self.assertEqual(admit_action(item,dataclasses.replace(item.stamp,source_id="other")).status,"source_mismatch")

    def test_candidate_identity_binds_revision_and_frame(self):
        item=make_candidate()
        self.assertNotEqual(item.candidate_id,make_candidate(source_revision=13).candidate_id)
        self.assertNotEqual(item.candidate_id,make_candidate(frame_digest="b"*64).candidate_id)

    def test_serialization_round_trip(self):
        item=make_candidate(enabled=None)
        self.assertEqual(ActionCandidate.from_dict(item.to_dict()),item)


if __name__=="__main__":
    unittest.main()
