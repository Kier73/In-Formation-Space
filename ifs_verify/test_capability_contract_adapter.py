import copy
import hashlib
import json
import unittest

def digest(value):
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()

from ifs_verify.capability_contract_adapter import (
    SCHEMA, ContractAdaptationRefused, adapt_contract, adapt_envelope,
)

def envelope():
    data = {
        "schema": "vl.capability-envelope.v1",
        "identity": "demo.capability",
        "version": "1.0.0",
        "source_repository": "Kier73/demo",
        "source_revision": "a" * 40,
        "intention": {
            "domain": "demo",
            "description": "Perform a deterministic bounded operation.",
            "operations": ["execute"],
            "tags": ["demo"],
        },
        "input_contract": {
            "type": "object",
            "properties": {
                "count": {"type": "integer", "minimum": 1},
                "label": {"type": "string"},
            },
            "required": ["count"],
        },
        "output_contract": {
            "type": "object",
            "properties": {
                "result": {"type": "integer"},
                "status": {"type": "string"},
            },
            "required": ["result", "status"],
        },
        "invariants": ["deterministic", "zero_float", "fail_closed"],
        "dependencies": [],
        "executable_artifacts": [
            {"kind": "python_callable", "entrypoint": "demo:execute", "path": "demo.py", "sha256": "b" * 64},
            {"kind": "cli_command", "entrypoint": ["{python}", "-m", "demo"], "path": "demo.py", "sha256": "b" * 64},
            {"kind": "data_artifact", "path": "tables.json", "sha256": "c" * 64},
        ],
        "verification_evidence": {"status": "VERIFIED"},
        "resource_requirements": {},
        "compatibility": {},
        "provenance": {
            "created_by": "test",
            "lineage_kind": "atomic_peer",
            "parent_capabilities": [],
            "supersedes": None,
        },
    }
    data["provenance"]["envelope_sha256"] = digest(data)
    return data

class CapabilityContractAdapterTests(unittest.TestCase):
    def test_adapts_json_schema_contracts_without_mutating_source_envelope(self):
        source = envelope()
        before = copy.deepcopy(source)
        result = adapt_envelope(source)
        self.assertEqual(source, before)
        self.assertEqual(result["schema"], SCHEMA)
        self.assertEqual(result["intention"]["goal"], source["intention"]["description"])
        self.assertEqual(result["input_contract"]["schema"], "vl.json-object.v1")
        self.assertEqual(result["input_contract"]["required_fields"], ["count"])
        self.assertEqual(result["input_contract"]["field_types"]["count"], "int")
        self.assertEqual(result["input_contract"]["field_types"]["label"], "str")
        self.assertEqual(len(result["callable_artifacts"]), 1)
        self.assertEqual(len(result["cli_artifacts"]), 1)
        self.assertEqual(len(result["support_artifacts"]), 1)
        self.assertTrue(result["adapter_receipt"]["source_envelope_preserved"])

    def test_canonical_contract_schema_and_invariants_are_preserved(self):
        view = adapt_contract({
            "schema": "demo.input.v1",
            "media_type": "application/json",
            "required_fields": ["count"],
            "field_types": {"count": "int"},
            "required_invariants": ["zero_float"],
        }, role="input", envelope_invariants=["zero_float"])
        self.assertEqual(view["schema"], "demo.input.v1")
        self.assertEqual(view["required_invariants"], ["zero_float"])
        self.assertIn("canonical_contract_validated", view["adapter_notes"])

    def test_float_contract_is_refused_not_rounded_or_coerced(self):
        source = envelope()
        source["input_contract"]["properties"]["timeout"] = {
            "type": "number", "minimum": 0.05
        }
        with self.assertRaisesRegex(ContractAdaptationRefused, "zero-float"):
            adapt_envelope(source)

    def test_ambiguous_json_number_is_refused(self):
        with self.assertRaisesRegex(ContractAdaptationRefused, "floating-point"):
            adapt_contract({"type": "object", "properties": {"ratio": {"type": "number"}}},
                           role="input", envelope_invariants=[])

    def test_missing_intention_goal_and_description_is_refused(self):
        source = envelope()
        source["intention"] = {"domain": "demo", "operations": ["execute"], "tags": []}
        source["provenance"].pop("envelope_sha256")
        source["provenance"]["envelope_sha256"] = digest(source)
        with self.assertRaisesRegex(ContractAdaptationRefused, "neither a non-empty goal nor description"):
            adapt_envelope(source)

    def test_source_envelope_digest_tampering_is_refused(self):
        source = envelope()
        source["intention"]["description"] = "tampered after sealing"
        with self.assertRaisesRegex(ContractAdaptationRefused, "provenance digest mismatch"):
            adapt_envelope(source)

    def test_top_level_key_drift_is_refused(self):
        source = envelope()
        source["unexpected"] = True
        with self.assertRaisesRegex(ContractAdaptationRefused, "top-level key mismatch"):
            adapt_envelope(source)

if __name__ == "__main__":
    unittest.main()
