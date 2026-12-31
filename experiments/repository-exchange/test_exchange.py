import unittest
from email.message import Message
from urllib.error import HTTPError
from unittest.mock import patch

import exchange

from exchange import (
    build_exchange,
    ExchangeError,
    capability_handoff_candidates,
    canonical,
    contract_relations,
    digest,
    directed_exchange,
    extract_structural_profile,
    extract_terms,
    parse_arxiv_atom,
    fetch_external_observations,
    rank_external_reading,
    structural_relations,
    verify_capability_release,
    capability_receipt_relations,
)


class ExchangeTests(unittest.TestCase):
    def observation(self, name, terms, status="observed"):
        from exchange import REPOSITORY_ROLES
        core = {"repository": name,
                "repository_role": REPOSITORY_ROLES.get(name, "virtual_layer_project"),
                "status": status,
                "terms": [{"term": term, "count": 1} for term in terms]}
        if status == "observed":
            core["observation_digest"] = digest(core)
        return core

    def test_canonical_digest_is_order_independent(self):
        self.assertEqual(canonical({"b": 2, "a": 1}), canonical({"a": 1, "b": 2}))
        self.assertEqual(digest({"b": 2, "a": 1}), digest({"a": 1, "b": 2}))

    def test_token_extraction_is_deterministic_and_filters_common_words(self):
        self.assertEqual(extract_terms("The structural observer observes structural data"),
                         [{"term": "structural", "count": 2},
                          {"term": "observer", "count": 1},
                          {"term": "observes", "count": 1}])

    def test_tokenizer_removes_urls_markup_code_and_boilerplate(self):
        source = (
            "Invariant observer relation [proof](https://github.com/Kier73/example)\\n"
            "```python\\n"
            "hiddenconcept = 1\\n"
            "```\\n"
            "| build | linux |"
        )
        self.assertEqual(extract_terms(source),
                         [{"term": "invariant", "count": 1},
                          {"term": "observer", "count": 1},
                          {"term": "proof", "count": 1},
                          {"term": "relation", "count": 1}])

    def test_exchange_is_directed_and_evidence_bound(self):
        left = self.observation("owner/left", ["invariant", "observer", "structure", "proof"])
        right = self.observation("owner/right", ["invariant", "observer", "structure", "compiler"])
        forward = directed_exchange(left, right)
        reverse = directed_exchange(right, left)
        self.assertEqual(forward["signal"], "shared_vocabulary_candidate")
        self.assertEqual(forward["source"], "owner/left")
        self.assertEqual(forward["recipient"], "owner/right")
        self.assertEqual(forward["source_role"], "virtual_layer_project")
        self.assertEqual(forward["recipient_role"], "virtual_layer_project")
        self.assertNotEqual(forward["exchange_digest"], reverse["exchange_digest"])
        self.assertEqual(forward["interpretation_status"], "lexical_candidate_only")

    def test_capability_handoff_composes_schema_callable_and_pinned_workflow(self):
        source = self.observation("Kier73/Agent-Improv", ["tensor", "genome"])
        target = self.observation("Kier73/VLD-Genomic-Algebra", ["tensor", "genome"])
        source["source_artifacts"] = {
            "files": [{"path": "tests/test_active_tensor_selection.py"}]
        }
        target["source_artifacts"] = {
            "files": [{"path": "tests/test_remote_safetensors.py"}]
        }
        relations = [
            {
                "relation": "schema_contract_match_candidate",
                "schema_id": "gtn.model-information/1",
                "source": source["repository"],
                "target": target["repository"],
            },
            {
                "relation": "interface_to_callable_candidate",
                "source": source["repository"],
                "target": target["repository"],
                "interface_path": "schemas/gtn_tensor_selection.v1.json",
                "operation_name": "compile_remote_safetensors_to_gtn",
                "operation_path": "src/vld_genomic_algebra/remote_safetensors.py",
                "matching_parameter_names": [
                    "output_path", "profile", "scope", "selected_tensor_names",
                    "source", "source_resolution",
                ],
            },
            {
                "relation": "workflow_dependency_pin_observed",
                "source": source["repository"],
                "target": target["repository"],
                "workflow_path": ".github/workflows/byte100-multimodal.yml",
                "pinned_ref": "a" * 40,
            },
        ]
        candidates = capability_handoff_candidates(source, target, relations)
        self.assertEqual(len(candidates), 1)
        candidate = candidates[0]
        self.assertEqual(candidate["relation"], "capability_handoff_candidate")
        self.assertEqual(candidate["schema_id"], "gtn.model-information/1")
        self.assertEqual(candidate["target_operation"], "compile_remote_safetensors_to_gtn")
        self.assertEqual(len(candidate["matching_parameter_names"]), 6)
        self.assertEqual(candidate["pinned_ref"], "a" * 40)
        self.assertEqual(candidate["source_test_paths"], ["tests/test_active_tensor_selection.py"])
        self.assertEqual(candidate["target_test_paths"], ["tests/test_remote_safetensors.py"])
        self.assertEqual(candidate["interpretation_status"],
                         "composed_static_handoff_candidate_unverified")
        self.assertEqual(len(candidate["candidate_digest"]), 64)

        without_pin = capability_handoff_candidates(source, target, relations[:2])
        self.assertEqual(without_pin, [])

    def test_capability_handoff_finds_schema_related_temp_and_consumer_tests(self):
        source = self.observation("Kier73/temp", [])
        target = self.observation("Kier73/Intelligent-Emulation", [])
        # Test paths come from the Git tree even when their blobs were not
        # selected for the bounded source-content sample.
        source["source_artifacts"] = {
            "files": [{"path": "intelligent_emulation/boolean_model_adapter.py"}],
            "test_paths": ["tests/test_anf_synthesis.py"],
        }
        target["source_artifacts"] = {
            "files": [{"path": "intelligent_emulation/boolean_model_adapter.py"}],
            "test_paths": [
                "tests/test_boolean_model_adapter.py",
                "tests/test_temp_live_bridge.py",
                "tests/test_unrelated_cpu.py",
                "General Bit Predict/test_structural_evidence_bridge.py",
            ],
        }
        relations = [
            {
                "relation": "schema_contract_match_candidate",
                "schema_id": "tempsynth.boolean-anf-source-ground.v2",
                "source": source["repository"],
                "target": target["repository"],
            },
            {
                "relation": "interface_to_callable_candidate",
                "source": source["repository"],
                "target": target["repository"],
                "interface_path": "tests/test_anf_synthesis.py",
                "operation_name": "source_ref_fingerprints",
                "operation_path": "intelligent_emulation/boolean_model_adapter.py",
                "matching_parameter_names": ["locator", "media_type", "revision_strength"],
            },
            {
                "relation": "workflow_dependency_pin_observed",
                "source": source["repository"],
                "target": target["repository"],
                "workflow_path": ".github/workflows/intelligent-emulation-tests.yml",
                "pinned_ref": "e" * 40,
            },
        ]
        # Public operation names may become handoff candidates; private helpers may not.
        private_relations = [dict(item, operation_name="_source_ref_fingerprints")
                             if item.get("relation") == "interface_to_callable_candidate" else item
                             for item in relations]
        self.assertEqual(capability_handoff_candidates(source, target, private_relations), [])
        candidate = capability_handoff_candidates(source, target, relations)[0]
        self.assertEqual(candidate["source_test_paths"], ["tests/test_anf_synthesis.py"])
        self.assertEqual(
            set(candidate["target_test_paths"]),
            {"tests/test_boolean_model_adapter.py", "tests/test_temp_live_bridge.py"},
        )
        self.assertNotIn("tests/test_unrelated_cpu.py", candidate["target_test_paths"])
        self.assertEqual(candidate["test_path_evidence_status"],
                         "matching_test_paths_observed_static_only")
        self.assertEqual(candidate["interpretation_status"],
                         "composed_static_handoff_candidate_unverified")

    def test_source_sampling_budget_preserves_more_integration_test_evidence(self):
        from exchange import SOURCE_CATEGORY_LIMITS, SOURCE_FILES_PER_REPOSITORY
        self.assertGreaterEqual(SOURCE_CATEGORY_LIMITS[2], 4)
        self.assertGreaterEqual(
            SOURCE_FILES_PER_REPOSITORY,
            sum(SOURCE_CATEGORY_LIMITS.values()),
        )

    def _capability_release_fixture(self):
        import hashlib
        import json
        from exchange import canonical

        tag = "temp-anf-capability-" + "1" * 24
        receipt = {
            "schema": "kier73.cross-repo-capability-receipt.v1",
            "capability_id": "tempsynth.boolean_anf_to_intelligent_emulation_genome",
            "source": {
                "repository": "Kier73/temp",
                "commit": "d5f97cfd093be33d2b3985b32045e01559f3c4fb",
                "schema": "tempsynth.boolean-anf-source-ground.v2",
                "source_revision": '"fixture-revision"',
                "revision_strength": "strong",
                "address_fingerprint": "a" * 64,
                "model_fingerprint": "b" * 64,
                "envelope_fingerprint": "c" * 64,
                "payload_sha256": "d" * 64,
                "payload_bytes": 8204,
            },
            "consumer": {
                "repository": "Kier73/Intelligent-Emulation",
                "operation": "boolean_evidence_to_genome",
                "dimension": 12,
                "domain_size": 4096,
                "genome_system_id": "temp-boolean:0123456789abcdef",
            },
            "execution": {
                "verified_samples": 4,
                "committed": True,
                "if_match_on_every_range": True,
            },
            "verification": {
                "heldout_passed": True,
                "heldout_count": 16,
                "independent_genome_execution": True,
            },
            "limitations": ["synthetic TBOOL2 fixture", "finite held-out checks"],
        }
        receipt_payload = json.dumps(receipt, sort_keys=True, indent=2).encode("utf-8") + b"\n"
        manifest = {
            "schema": "kier73.capability-publication.v1",
            "tag": tag,
            "capability_id": receipt["capability_id"],
            "receipt_sha256": hashlib.sha256(canonical(receipt)).hexdigest(),
            "receipt_file": "capability-receipt.json",
            "producer": {
                "repository": receipt["source"]["repository"],
                "commit": receipt["source"]["commit"],
                "evidence_schema": receipt["source"]["schema"],
                "source_revision": receipt["source"]["source_revision"],
                "address_fingerprint": receipt["source"]["address_fingerprint"],
                "model_fingerprint": receipt["source"]["model_fingerprint"],
                "envelope_fingerprint": receipt["source"]["envelope_fingerprint"],
            },
            "consumer": {
                "repository": receipt["consumer"]["repository"],
                "operation": receipt["consumer"]["operation"],
                "dimension": 12,
                "domain_size": 4096,
                "genome_system_id": receipt["consumer"]["genome_system_id"],
            },
            "verification": {
                "heldout_passed": True,
                "heldout_count": 16,
                "independent_genome_execution": True,
                "verified_samples": 4,
            },
            "trust_boundary": "not a cryptographic attestation of the GitHub runner",
        }
        manifest_payload = json.dumps(manifest, sort_keys=True, indent=2).encode("utf-8") + b"\n"
        release = {
            "tag_name": tag,
            "draft": False,
            "prerelease": False,
            "html_url": f"https://github.com/Kier73/Intelligent-Emulation/releases/tag/{tag}",
            "published_at": "2026-12-28T19:06:52Z",
            "assets": [
                {
                    "name": "capability-receipt.json",
                    "digest": "sha256:" + hashlib.sha256(receipt_payload).hexdigest(),
                },
                {
                    "name": "capability-manifest.json",
                    "digest": "sha256:" + hashlib.sha256(manifest_payload).hexdigest(),
                },
            ],
        }
        return release, receipt_payload, manifest_payload

    def test_content_addressed_capability_release_is_verified_and_indexed(self):
        release, receipt_payload, manifest_payload = self._capability_release_fixture()
        item = verify_capability_release(release, receipt_payload, manifest_payload)
        self.assertEqual(
            item["interpretation_status"],
            "content_addressed_receipt_verified_runner_unattested",
        )
        self.assertEqual(item["producer"]["repository"], "Kier73/temp")
        self.assertEqual(item["consumer"]["operation"], "boolean_evidence_to_genome")
        self.assertEqual(item["verification"]["heldout_count"], 16)

        repo = self.observation("owner/repo", ["invariant", "communication"])
        bundle = build_exchange(
            [repo],
            "2026-12-28T00:00:00+00:00",
            capability_receipts={"status": "observed", "items": [item], "rejected_count": 0},
        )
        self.assertEqual(bundle["summary"]["capability_receipt_count"], 1)
        self.assertEqual(
            bundle["inboxes"]["owner/repo"]["capability_receipts"][0]["tag"],
            release["tag_name"],
        )

    def test_capability_receipt_join_preserves_historical_revision_and_operation_gaps(self):
        release, receipt_payload, manifest_payload = self._capability_release_fixture()
        receipt = verify_capability_release(release, receipt_payload, manifest_payload)
        handoff = {
            "relation": "capability_handoff_candidate",
            "source": "Kier73/temp",
            "target": "Kier73/Intelligent-Emulation",
            "schema_id": "tempsynth.boolean-anf-source-ground.v2",
            "source_revision": "e55abd40691d3af93e9e69548377ede390a82d3f",
            "target_revision": "d5f97cfd093be33d2b3985b32045e01559f3c4fb",
            "target_operation": "_source_ref_fingerprints",
            "candidate_digest": "f" * 64,
        }

        joined = capability_receipt_relations([handoff], [receipt])
        self.assertEqual(len(joined), 1)
        relation = joined[0]
        self.assertFalse(relation["producer_commit_matches_candidate_source_revision"])
        self.assertFalse(relation["consumer_operation_matches_candidate"])
        self.assertEqual(
            relation["interpretation_status"],
            "historical_receipt_context_candidate_not_revision_or_operation_equivalent",
        )
        self.assertTrue(relation["receipt_heldout_passed"])
        self.assertTrue(relation["receipt_independent_execution"])
        self.assertEqual(len(relation["relation_digest"]), 64)

    def test_capability_receipt_join_marks_exact_identity_without_attesting_runner(self):
        release, receipt_payload, manifest_payload = self._capability_release_fixture()
        receipt = verify_capability_release(release, receipt_payload, manifest_payload)
        handoff = {
            "relation": "capability_handoff_candidate",
            "source": "Kier73/temp",
            "target": "Kier73/Intelligent-Emulation",
            "schema_id": "tempsynth.boolean-anf-source-ground.v2",
            "source_revision": "d5f97cfd093be33d2b3985b32045e01559f3c4fb",
            "target_revision": "e55abd40691d3af93e9e69548377ede390a82d3f",
            "target_operation": "boolean_evidence_to_genome",
            "candidate_digest": "e" * 64,
        }

        joined = capability_receipt_relations([handoff], [receipt])
        self.assertEqual(len(joined), 1)
        relation = joined[0]
        self.assertTrue(relation["producer_commit_matches_candidate_source_revision"])
        self.assertTrue(relation["consumer_operation_matches_candidate"])
        self.assertEqual(
            relation["interpretation_status"],
            "receipt_identity_matches_candidate_runner_unattested",
        )
        self.assertIn(
            "does not attest GitHub runner honesty or arbitrary external source truth",
            relation["limitations"][-1],
        )

    def test_capability_receipt_join_requires_repository_pair_and_schema_identity(self):
        release, receipt_payload, manifest_payload = self._capability_release_fixture()
        receipt = verify_capability_release(release, receipt_payload, manifest_payload)
        handoff = {
            "source": "Kier73/temp",
            "target": "Kier73/Intelligent-Emulation",
            "schema_id": "tempsynth.other-schema.v1",
            "pinned_ref": "d5f97cfd093be33d2b3985b32045e01559f3c4fb",
            "target_operation": "boolean_evidence_to_genome",
        }
        self.assertEqual(capability_receipt_relations([handoff], [receipt]), [])

    def test_content_addressed_capability_release_rejects_tampered_receipt(self):
        import hashlib
        import json

        release, receipt_payload, manifest_payload = self._capability_release_fixture()
        receipt = json.loads(receipt_payload)
        receipt["source"]["commit"] = "f" * 40
        tampered = json.dumps(receipt, sort_keys=True, indent=2).encode("utf-8") + b"\n"
        release["assets"][0]["digest"] = "sha256:" + hashlib.sha256(tampered).hexdigest()
        with self.assertRaisesRegex(ExchangeError, "canonical capability receipt digest"):
            verify_capability_release(release, tampered, manifest_payload)

    def test_all_ordered_pairs_are_present_and_inboxes_receive_all_peers(self):
        peers = [
            self.observation("owner/a", ["alpha", "invariant", "structure"]),
            self.observation("owner/b", ["beta", "invariant", "structure"]),
            self.observation("owner/c", ["gamma", "invariant", "structure"]),
        ]
        bundle = build_exchange(peers, "2026-12-23T00:00:00+00:00")
        self.assertEqual(bundle["summary"]["directed_exchange_count"], 6)
        self.assertEqual(len(bundle["inboxes"]["owner/a"]["messages"]), 2)
        self.assertEqual({m["source"] for m in bundle["inboxes"]["owner/a"]["messages"]},
                         {"owner/b", "owner/c"})

    def test_arxiv_atom_parser_preserves_source_provenance(self):
        xml = b'''<?xml version="1.0" encoding="UTF-8"?>
        <feed xmlns="http://www.w3.org/2005/Atom">
          <entry>
            <id>https://arxiv.org/abs/2612.12345</id>
            <title>Invariant communication as computation</title>
            <summary>We study structural memory and computational relations.</summary>
            <published>2026-12-22T00:00:00Z</published>
            <updated>2026-12-23T00:00:00Z</updated>
            <author><name>Example Author</name></author>
            <link rel="alternate" href="https://arxiv.org/abs/2612.12345"/>
          </entry>
        </feed>'''
        result = parse_arxiv_atom(xml, "2026-12-23T00:00:00+00:00")
        self.assertEqual(result["status"], "observed")
        self.assertEqual(result["item_count"], 1)
        item = result["items"][0]
        self.assertEqual(item["provider"], "arxiv")
        self.assertEqual(item["authors"], ["Example Author"])
        self.assertEqual(len(item["content_sha256"]), 64)
        self.assertEqual(len(item["source_digest"]), 64)

    def test_external_fetch_falls_back_between_official_arxiv_hosts(self):
        xml = b'''<?xml version="1.0" encoding="UTF-8"?>
        <feed xmlns="http://www.w3.org/2005/Atom">
          <entry>
            <id>https://arxiv.org/abs/2612.12345</id>
            <title>Fallback endpoint test</title>
            <summary>Bounded fallback preserves provenance.</summary>
          </entry>
        </feed>'''

        class Response:
            def __init__(self):
                self.headers = Message()
                self.headers["Content-Type"] = "application/atom+xml"

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def geturl(self):
                return "https://arxiv.org/api/query"

            def read(self, limit):
                return xml[:limit]

        failure = HTTPError(
            "https://export.arxiv.org/api/query", 503, "temporarily unavailable", None, None
        )
        with patch("exchange.urlopen", side_effect=[failure, Response()]) as mocked:
            result = fetch_external_observations()

        self.assertEqual(mocked.call_count, 2)
        self.assertEqual(result["status"], "observed")
        self.assertEqual(result["endpoint"], "https://arxiv.org/api/query")
        self.assertEqual(result["item_count"], 1)

    def test_external_reading_is_ranked_and_explicitly_unvalidated(self):
        repo = self.observation("owner/repo", ["invariant", "communication", "computation"])
        external = {"status": "observed", "items": [{
            "identifier": "arxiv:1", "title": "Communication computation",
            "url": "https://arxiv.org/abs/1", "published": "2026-12-22",
            "terms": [{"term": "communication"}, {"term": "computation"}],
            "source_digest": "abc",
        }]}
        ranked = rank_external_reading(repo, external)
        self.assertEqual(len(ranked), 1)
        self.assertEqual(ranked[0]["interpretation_status"], "retrieval_lead_only")
        bundle = build_exchange([repo], "2026-12-23T00:00:00+00:00", external)
        self.assertEqual(bundle["inboxes"]["owner/repo"]["external_reading"][0]["source_digest"], "abc")
    def test_structural_profile_extracts_typed_claims_with_line_provenance(self):
        readme = "# System\n\nThe interpreter executes reversible transformations.\n\nThe protocol defines a stable input and output schema.\n\nTests verify deterministic state preservation."
        profile = extract_structural_profile(readme, "a" * 64)
        self.assertEqual(profile["claim_counts"]["operation"], 1)
        self.assertEqual(profile["claim_counts"]["interface"], 1)
        self.assertEqual(profile["claim_counts"]["evidence"], 1)
        claim = profile["claims"]["operation"][0]
        self.assertEqual(claim["line"], 3)
        self.assertEqual(claim["interpretation_status"], "textual_claim_unverified")
        self.assertEqual(len(claim["claim_digest"]), 64)

    def test_structural_relation_requires_typed_claim_overlap_and_keeps_claim_refs(self):
        left = self.observation("owner/interface", ["interface", "protocol"])
        right = self.observation("owner/engine", ["execute", "state"])
        left["structural_profile"] = extract_structural_profile("# API\nThe protocol exposes deterministic state transition messages.", "a" * 64)
        right["structural_profile"] = extract_structural_profile("# Engine\nThe interpreter executes deterministic state transition operations.", "b" * 64)
        relations = structural_relations(left, right)
        self.assertTrue(any(item["relation"] == "interface_to_operation_candidate" for item in relations))
        self.assertEqual(relations[0]["interpretation_status"], "structural_lexical_candidate_only")
        self.assertEqual(len(relations[0]["source_claim_digest"]), 64)
        self.assertEqual(len(relations[0]["target_claim_digest"]), 64)

    def test_static_python_contract_parser_extracts_signatures_assertions_and_tests(self):
        from contracts import parse_source_artifact
        source = """
def transfer(source: bytes, destination: str) -> bool:
    assert source
    return True

def test_transfer():
    assert transfer(b'x', 'out')
"""
        result = parse_source_artifact("tests/test_transfer.py", source)
        self.assertEqual(result["artifact_kind"], "python_source")
        self.assertTrue(any(item["name"] == "transfer" for item in result["operations"]))
        self.assertEqual(result["invariants"][0]["kind"], "assertion_guard")
        self.assertEqual([item["test_name"] for item in result["test_evidence"]], ["test_transfer"])
        self.assertEqual(len(result["content_sha256"]), 64)

    def test_json_schema_interface_extraction_is_bounded_and_typed(self):
        from contracts import parse_source_artifact
        source = '{"title":"Transfer","type":"object","properties":{"source":{"type":"string"},"destination":{"type":"string"}},"required":["source"]}'
        result = parse_source_artifact("schemas/transfer.json", source)
        self.assertEqual(len(result["interfaces"]), 1)
        self.assertEqual(result["interfaces"][0]["property_names"], ["destination", "source"])
        self.assertEqual(result["interfaces"][0]["required"], ["source"])

    def test_external_github_schema_ref_links_consumer_to_observed_provider(self):
        import json
        from contracts import parse_source_artifact
        commit = "a" * 40
        source = self.observation("Kier73/Agent-Improv", [])
        target = self.observation("Kier73/VLD-Genomic-Algebra", [])
        ref = (
            "https://raw.githubusercontent.com/Kier73/VLD-Genomic-Algebra/"
            + commit
            + "/schemas/github_model_pointer_ingestion.v1.json#/$defs/model_pointer"
        )
        consumer = parse_source_artifact(
            "schemas/model_ingestion_request.v1.json",
            json.dumps({
                "title": "Agent Improv model ingestion request",
                "type": "object",
                "properties": {"model_source": {"$ref": ref}},
                "required": ["model_source"],
            }),
        )
        provider = parse_source_artifact(
            "schemas/github_model_pointer_ingestion.v1.json",
            json.dumps({
                "$id": "vld.github-model-pointer-ingestion.v1",
                "title": "GitHub model pointer",
                "type": "object",
                "properties": {"model": {"type": "object"}, "source": {"type": "object"}},
            }),
        )
        source["source_artifacts"] = {"status": "observed", "files": [consumer]}
        target["source_artifacts"] = {"status": "observed", "files": [provider]}
        target["recent_commits"] = [{"sha": commit}]
        relations = contract_relations(source, target)
        matches = [item for item in relations if item["relation"] == "schema_reference_candidate"]
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["target_path"], "schemas/github_model_pointer_ingestion.v1.json")
        self.assertEqual(matches[0]["target_schema_ids"], ["vld.github-model-pointer-ingestion.v1"])
        self.assertTrue(matches[0]["target_revision_observed"])
        self.assertEqual(matches[0]["interpretation_status"],
                         "static_schema_reference_candidate_unverified")
        bundle = build_exchange([source, target], "2026-12-28T00:00:00+00:00")
        self.assertEqual(bundle["summary"]["schema_reference_candidate_count"], 1)

    def test_contract_relation_requires_matching_interface_fields(self):
        from contracts import parse_source_artifact
        left = self.observation("owner/spec", [])
        right = self.observation("owner/impl", [])
        schema = parse_source_artifact("schemas/transfer.json",
            '{"operationId":"transfer","properties":{"source":{},"destination":{}}}')
        implementation = parse_source_artifact("src/transfer.py",
            "def transfer(source, destination):\n    return True\n")
        left["source_artifacts"] = {"status": "observed", "files": [schema]}
        right["source_artifacts"] = {"status": "observed", "files": [implementation]}
        relations = contract_relations(left, right)
        self.assertEqual(len(relations), 1)
        self.assertEqual(relations[0]["relation"], "interface_to_callable_candidate")
        self.assertEqual(relations[0]["matching_parameter_names"], ["destination", "source"])
        self.assertEqual(relations[0]["interpretation_status"], "static_contract_candidate_unverified")

    def test_source_parser_rejects_oversized_artifact(self):
        from contracts import MAX_SOURCE_BYTES, parse_source_artifact
        with self.assertRaises(ValueError):
            parse_source_artifact("src/large.py", "x" * (MAX_SOURCE_BYTES + 1))


    def test_python_typed_models_become_interface_contracts(self):
        from contracts import parse_source_artifact
        source = """
from dataclasses import dataclass
from typing import TypedDict

@dataclass
class TransferRequest:
    source: bytes
    destination: str
    mode: str = "copy"

class TransferResult(TypedDict):
    accepted: bool
    output_path: str
"""
        result = parse_source_artifact("src/models.py", source)
        interfaces = {item["name"]: item for item in result["interfaces"]}
        self.assertIn("TransferRequest", interfaces)
        self.assertIn("TransferResult", interfaces)
        self.assertEqual(interfaces["TransferRequest"]["property_names"],
                         ["destination", "mode", "source"])
        self.assertEqual(interfaces["TransferRequest"]["required"],
                         ["destination", "source"])
        self.assertEqual(interfaces["TransferResult"]["required"],
                         ["accepted", "output_path"])
        self.assertEqual(interfaces["TransferRequest"]["source_status"],
                         "python_typed_model_structure_observed")

    def test_python_model_interface_can_match_callable_parameters(self):
        from contracts import parse_source_artifact
        source = parse_source_artifact("src/models.py",
            "from typing import TypedDict\nclass TransferRequest(TypedDict):\n    source: bytes\n    destination: str\n")
        implementation = parse_source_artifact("src/transfer.py",
            "def transfer(source, destination):\n    return True\n")
        left = self.observation("owner/spec", [])
        right = self.observation("owner/impl", [])
        left["source_artifacts"] = {"status": "observed", "files": [source]}
        right["source_artifacts"] = {"status": "observed", "files": [implementation]}
        relations = contract_relations(left, right)
        self.assertEqual(len(relations), 1)
        self.assertEqual(relations[0]["matching_parameter_names"],
                         ["destination", "source"])

    def test_unavailable_peer_is_not_misrepresented_as_a_discovery(self):
        left = self.observation("owner/left", ["invariant", "observer", "structure"])
        right = self.observation("owner/right", [], status="unavailable")
        self.assertEqual(directed_exchange(left, right)["signal"], "insufficient_observation")

    def test_repository_roster_includes_ecosystem_and_external_research_peers(self):
        from exchange import REPOSITORIES, REPOSITORY_ROLES
        self.assertEqual(len(REPOSITORIES), 28)
        self.assertIn("Kier73/Intelligent-Emulation", REPOSITORIES)
        self.assertIn("Kier73/Agent-Improv", REPOSITORIES)
        self.assertIn("Kier73/math", REPOSITORIES)
        self.assertIn("Kier73/formal-math", REPOSITORIES)
        self.assertIn("Kier73/formal-papers", REPOSITORIES)
        self.assertIn("Kier73/rea", REPOSITORIES)
        self.assertEqual(len(set(REPOSITORIES)), 28)
        self.assertEqual(REPOSITORY_ROLES["Kier73/math"], "mathematical_research_corpus")
        self.assertEqual(REPOSITORY_ROLES["Kier73/formal-math"], "formalized_mathematics")
        self.assertEqual(REPOSITORY_ROLES["Kier73/formal-papers"],
                         "formalized_papers_and_shared_library")
        self.assertEqual(REPOSITORY_ROLES["Kier73/rea"],
                         "software_reverse_engineering_capability")

    def test_external_peer_roles_flow_into_directed_messages(self):
        from exchange import REPOSITORY_ROLES
        source = self.observation("Kier73/math", ["theorem", "proof"])
        target = self.observation("Kier73/rea", ["binary", "inspection"])
        message = directed_exchange(source, target)
        self.assertEqual(message["source_role"], REPOSITORY_ROLES["Kier73/math"])
        self.assertEqual(message["recipient_role"], REPOSITORY_ROLES["Kier73/rea"])

    def test_source_path_priority_discovers_package_modules_and_prefers_contract_files(self):
        from exchange import _source_path_priority, _source_sort_key
        pkgs = {"tempsynth", "intelligent_emulation"}
        self.assertEqual(_source_path_priority("tempsynth/boolean_source.py", package_dirs=pkgs), 0)
        self.assertEqual(_source_path_priority("intelligent_emulation/boolean_model_adapter.py", package_dirs=pkgs), 0)
        self.assertEqual(_source_path_priority("tests/test_boolean_source.py", package_dirs=pkgs), 2)
        self.assertEqual(_source_path_priority(".github/workflows/tests.yml", package_dirs=pkgs), 3)
        self.assertLess(
            _source_sort_key(0, "tempsynth/boolean_source.py"),
            _source_sort_key(0, "tempsynth/__init__.py"),
        )

    def test_schema_contract_and_workflow_pin_relations_are_extracted(self):
        from contracts import parse_source_artifact
        temp_mod = parse_source_artifact(
            "tempsynth/boolean_source.py",
            'SCHEMA = "tempsynth.boolean-source-ground.v1"\ndef emit_envelope(): return {"schema": SCHEMA}\n',
        )
        ie_mod = parse_source_artifact(
            "intelligent_emulation/boolean_model_adapter.py",
            'SCHEMA = "tempsynth.boolean-source-ground.v1"\ndef validate_boolean_evidence(envelope): pass\n',
        )
        wf = parse_source_artifact(
            ".github/workflows/tests.yml",
            "steps:\n  - uses: actions/checkout@v4\n    with:\n      repository: Kier73/FileVisor\n      ref: 080eb1fd1a0ef4359a8e4c94d68c5b474bbdc2c9\n",
        )
        left = self.observation("Kier73/temp", [])
        right = self.observation("Kier73/Intelligent-Emulation", [])
        fv = self.observation("Kier73/FileVisor", [])
        left["source_artifacts"] = {"status": "observed", "files": [temp_mod, wf]}
        right["source_artifacts"] = {"status": "observed", "files": [ie_mod]}
        fv["source_artifacts"] = {"status": "observed", "files": []}

        schema_rels = contract_relations(left, right)
        self.assertTrue(any(r["relation"] == "schema_contract_match_candidate"
                            and r["schema_id"] == "tempsynth.boolean-source-ground.v1"
                            for r in schema_rels))
        pin_rels = contract_relations(left, fv)
        self.assertTrue(any(r["relation"] == "workflow_dependency_pin_observed"
                            and r["pinned_ref"] == "080eb1fd1a0ef4359a8e4c94d68c5b474bbdc2c9"
                            for r in pin_rels))

    def test_json_schema_ids_are_extracted_and_match_between_repositories(self):
        import json
        from contracts import parse_source_artifact
        schema = {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "$id": "gtn.model-information.v1",
            "title": "GTN model information envelope",
            "type": "object",
            "operationId": "emit_model_information",
            "properties": {
                "source_revision": {"type": "string"},
                "selected_tensor_names": {"type": "array"},
            },
            "required": ["source_revision"],
        }
        source = parse_source_artifact(
            "schemas/model_information.v1.json",
            json.dumps(schema),
        )
        target = parse_source_artifact(
            "schemas/model_information.v1.json",
            json.dumps(schema),
        )
        self.assertEqual(source["schema_ids"], ["gtn.model-information.v1"])
        self.assertEqual(source["interfaces"][0]["schema_id"], "gtn.model-information.v1")
        left = self.observation("Kier73/VLD-Genomic-Algebra", [])
        right = self.observation("Kier73/Agent-Improv", [])
        left["source_artifacts"] = {"status": "observed", "files": [source]}
        right["source_artifacts"] = {"status": "observed", "files": [target]}
        relations = contract_relations(left, right)
        self.assertTrue(any(
            relation["relation"] == "schema_contract_match_candidate"
            and relation["schema_id"] == "gtn.model-information.v1"
            for relation in relations
        ))

    def test_workflow_git_fetch_pins_preserve_full_repository_name(self):
        from contracts import parse_source_artifact
        wf = parse_source_artifact(
            ".github/workflows/intelligent-emulation-tests.yml",
            (
                "steps:\n"
                "  - run: |\n"
                "      git init /tmp/filevisor\n"
                "      git -C /tmp/filevisor remote add origin https://github.com/Kier73/FileVisor.git\n"
                "      git -C /tmp/filevisor fetch --depth 1 origin 080eb1fd1a0ef4359a8e4c94d68c5b474bbdc2c9\n"
                "      git init /tmp/temp\n"
                "      git -C /tmp/temp remote add origin https://github.com/Kier73/temp.git\n"
                "      git -C /tmp/temp fetch --depth 1 origin e74fab7acf5a2b71cd8c3815d277ecfa28495784\n"
                "      pip install git+https://github.com/Kier73/S.A.V.C.E.git@c595fa70\n"
            ),
        )
        pins = {(p["target_repository"], p["pinned_ref"]) for p in wf["workflow_pins"]}
        self.assertEqual(
            pins,
            {
                ("Kier73/FileVisor", "080eb1fd1a0ef4359a8e4c94d68c5b474bbdc2c9"),
                ("Kier73/temp", "e74fab7acf5a2b71cd8c3815d277ecfa28495784"),
                ("Kier73/S.A.V.C.E", "c595fa70"),
            },
        )


if __name__ == "__main__":
    unittest.main()
