import unittest

from ifs_verify.opportunity_proposals import INPUT_SCHEMA, SCHEMA, propose_opportunities


class OpportunityProposalTests(unittest.TestCase):
    def fixture(self):
        return {
            "schema": INPUT_SCHEMA,
            "audit_sha256": "a" * 64,
            "candidate_handoffs": [{
                "provider_identity": "provider.a",
                "provider_repository": "Kier73/A",
                "consumer_identity": "consumer.b",
                "consumer_repository": "Kier73/B",
                "schema": "vl.contract.v1",
                "status": "ARTIFACTS_BOUND_BUT_EXECUTION_UNVERIFIED",
                "execution_verified": False,
                "source_revision_matches_current_checkout": True,
                "provider_revision": "b" * 40,
                "provider_envelope_sha256": "c" * 64,
                "provider_manifest_path": "capabilities/provider.capability.json",
                "consumer_revision": "d" * 40,
                "consumer_envelope_sha256": "e" * 64,
                "consumer_manifest_path": "capabilities/consumer.capability.json",
                "matched_fields": ["payload"],
                "preserved_invariants": ["zero_float"],
                "provider_artifact_statuses": ["BOUND"],
                "consumer_artifact_statuses": ["BOUND_SUPPORT_ARTIFACT"],
            }],
            "isolated_manifest_identities": [{"repository": "Kier73/C", "identity": "isolated.c"}],
            "findings": [
                {"repository": "Kier73/A", "binding_status": "NO_EXACT_ARTIFACT_BINDING", "stage": "N1", "markers": ["future_work"], "item_id": "id-1"},
                {"repository": "Kier73/A", "binding_status": "NO_EXACT_ARTIFACT_BINDING", "stage": "N1", "markers": ["future_work"], "item_id": "id-2"},
                {"repository": "Kier73/B", "binding_status": "SOURCE_ARTIFACT_BOUND", "stage": "N3", "markers": ["integration_gap"], "item_id": "id-3"},
            ],
        }

    def test_emits_three_discovery_only_opportunity_classes(self):
        result = propose_opportunities(self.fixture())
        self.assertEqual(result["schema"], SCHEMA)
        self.assertEqual(result["proposal_count"], 3)
        self.assertEqual(result["kind_counts"], {
            "CONTRACT_HANDOFF_EVALUATION": 1,
            "ISOLATED_CAPABILITY_INTEGRATION_DISCOVERY": 1,
            "SOURCE_EVIDENCE_BINDING_BACKLOG": 1,
        })
        self.assertTrue(all(item["state"] == "CANDIDATE_ONLY" for item in result["proposals"]))
        handoff = next(item for item in result["proposals"] if item["kind"] == "CONTRACT_HANDOFF_EVALUATION")
        self.assertFalse(handoff["evidence"]["execution_verified"])
        self.assertEqual(handoff["evidence"]["provider_manifest_path"], "capabilities/provider.capability.json")
        self.assertEqual(handoff["priority"], "P1")

    def test_backlog_is_stratified_and_keeps_finding_provenance(self):
        audit = self.fixture()
        audit["findings"].append({
            "repository": "Kier73/A", "binding_status": "NO_EXACT_ARTIFACT_BINDING",
            "stage": "N3", "markers": ["integration_gap"], "item_id": "id-4",
        })
        result = propose_opportunities(audit)
        backlogs = [item for item in result["proposals"] if item["kind"] == "SOURCE_EVIDENCE_BINDING_BACKLOG"]
        self.assertEqual(len(backlogs), 2)
        n1 = next(item for item in backlogs if item["stage"] == "N1")
        self.assertEqual(n1["finding_count"], 2)
        self.assertEqual(n1["finding_item_ids"], ["id-1", "id-2"])

    def test_deterministic_digest_and_order(self):
        audit = self.fixture()
        self.assertEqual(propose_opportunities(audit), propose_opportunities(audit))

    def test_revision_drift_prevents_high_priority_handoff(self):
        audit = self.fixture()
        audit["candidate_handoffs"][0]["status"] = "ARTIFACTS_BOUND_SOURCE_REVISION_DRIFT"
        audit["candidate_handoffs"][0]["source_revision_matches_current_checkout"] = False
        result = propose_opportunities(audit)
        handoff = next(item for item in result["proposals"] if item["kind"] == "CONTRACT_HANDOFF_EVALUATION")
        self.assertEqual(handoff["priority"], "P2")
        self.assertFalse(handoff["evidence"]["source_revision_matches_current_checkout"])

    def test_rejects_unknown_input_schema(self):
        audit = self.fixture()
        audit["schema"] = "unknown"
        with self.assertRaises(ValueError):
            propose_opportunities(audit)

    def test_does_not_turn_bound_findings_into_backlog(self):
        audit = self.fixture()
        audit["findings"] = [{"repository": "Kier73/A", "binding_status": "SOURCE_ARTIFACT_BOUND"}]
        result = propose_opportunities(audit)
        self.assertFalse(any(item["kind"] == "SOURCE_EVIDENCE_BINDING_BACKLOG" for item in result["proposals"]))



    def test_execution_verified_handoff_is_not_reissued_as_candidate(self):
        audit = self.fixture()
        handoff = audit["candidate_handoffs"][0]
        handoff["edge_kind"] = "DECLARED_DEPENDENCY"
        handoff["status"] = "EXECUTION_VERIFIED_PINNED_ARTIFACTS"
        handoff["execution_verified"] = True
        handoff["execution_evidence"] = {
            "workflow_run_id": 12345,
            "workflow_run_url": "https://github.com/Kier73/B/actions/runs/12345",
            "test_suite": "tests/test_bridge.py",
            "test_case": "test_provider_to_consumer",
        }
        result = propose_opportunities(audit)
        proposal = next(item for item in result["proposals"] if item["kind"] == "CONTRACT_HANDOFF_EVALUATION")
        self.assertEqual(proposal["state"], "EXECUTION_VERIFIED")
        self.assertEqual(proposal["priority"], "P0")
        self.assertTrue(proposal["evidence"]["execution_verified"])
        self.assertEqual(proposal["evidence"]["edge_kind"], "DECLARED_DEPENDENCY")
        self.assertEqual(proposal["evidence"]["execution_evidence"]["workflow_run_id"], 12345)
        self.assertEqual(proposal["required_next_evidence"], [])

if __name__ == "__main__":
    unittest.main()
