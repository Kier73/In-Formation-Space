import copy
import hashlib
import json
import unittest
from pathlib import Path
import tempfile
from unittest.mock import patch

def digest(value):
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()

from ifs_verify.capability_contract_adapter import (
    SCHEMA, ContractAdaptationRefused, adapt_contract, adapt_envelope, build_contract_compatibility_graph, scan_capability_manifest_roots, audit_artifact_bindings, build_declared_dependency_edges,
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
            {"kind": "data_artifact", "entrypoint": "tables.json", "path": "tables.json", "sha256": "c" * 64},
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

def reseal(source):
    source["provenance"].pop("envelope_sha256", None)
    source["provenance"]["envelope_sha256"] = digest(source)
    return source

class CapabilityContractAdapterTests(unittest.TestCase):
    def test_adapts_json_schema_contracts_without_mutating_source_envelope(self):
        source = envelope()
        before = copy.deepcopy(source)
        result = adapt_envelope(source)
        self.assertEqual(source, before)
        self.assertEqual(result["schema"], SCHEMA)
        self.assertEqual(result["intention"]["goal"], source["intention"]["description"])
        self.assertEqual(result["input_contract"]["schema"], "vl.derived-json-object.v1:" + digest(source["input_contract"]))
        self.assertEqual(result["input_contract"]["required_fields"], ["count"])
        self.assertEqual(result["input_contract"]["field_types"]["count"], "int")
        self.assertEqual(result["input_contract"]["field_types"]["label"], "str")
        self.assertEqual(len(result["callable_artifacts"]), 1)
        self.assertEqual(len(result["cli_artifacts"]), 1)
        self.assertEqual(len(result["support_artifacts"]), 1)
        self.assertTrue(result["adapter_receipt"]["source_envelope_preserved"])

    def test_output_contract_without_properties_preserves_declared_required_fields(self):
        data = envelope()
        data["output_contract"] = {
            "type": "object",
            "required": ["circuit_id", "certificate_digest"],
        }
        reseal(data)
        adapted = adapt_envelope(data)
        output = adapted["output_contract"]
        self.assertEqual(
            output["provided_fields"], ["certificate_digest", "circuit_id"]
        )
        self.assertEqual(output["field_types"], {
            "certificate_digest": "any",
            "circuit_id": "any",
        })

    def test_missing_schema_ids_do_not_collapse_unrelated_contracts(self):
        first = adapt_contract({
            "type": "object",
            "properties": {"value": {"type": "string"}},
            "required": ["value"],
        }, role="input", envelope_invariants=[])
        second = adapt_contract({
            "type": "object",
            "properties": {"value": {"type": "integer"}},
            "required": ["value"],
        }, role="input", envelope_invariants=[])
        self.assertNotEqual(first["schema"], second["schema"])
        self.assertIn("schema_id_inferred_from_contract_digest", first["adapter_notes"])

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

    def test_integer_millisecond_timeout_contract_is_admitted_exactly(self):
        source = envelope()
        exact_integer_properties = {
            "rpc_timeout_milliseconds": {
                "type": "integer", "minimum": 50, "maximum": 10_000, "unit": "milliseconds"
            },
            "acceptance_radius_ppm": {
                "type": "integer", "minimum": 1, "maximum": 1_000_000, "unit": "parts_per_million"
            },
            "density_ppm": {
                "type": "integer", "minimum": 1, "maximum": 1_000_000, "unit": "parts_per_million"
            },
            "beta_milli": {
                "type": "integer", "minimum": 0, "maximum": 100_000, "unit": "milli_parameter"
            },
            "kappa_milli": {
                "type": "integer", "minimum": 0, "maximum": 100_000, "unit": "milli_parameter"
            },
            "w_min_ppm": {
                "type": "integer", "minimum": 1, "maximum": 1_000_000, "unit": "parts_per_million"
            },
        }
        source["input_contract"]["properties"] = exact_integer_properties
        source["input_contract"]["required"] = list(exact_integer_properties)
        source["output_contract"]["properties"] = {
            "observation_ratio_ppm": {
                "type": "integer", "minimum": 0, "maximum": 1_000_000, "unit": "parts_per_million"
            }
        }
        source["output_contract"]["required"] = ["observation_ratio_ppm"]
        reseal(source)
        adapted = adapt_envelope(source)
        for field in exact_integer_properties:
            self.assertEqual(adapted["input_contract"]["field_types"][field], "int")
        self.assertEqual(adapted["output_contract"]["field_types"]["observation_ratio_ppm"], "int")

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



    def test_structured_invariant_records_are_preserved_without_promoting_guarantees(self):
        source = envelope()
        source["invariants"] = [{
            "id": "inv.exact-result",
            "description": "Result is exact.",
            "field": "exact",
            "op": "eq",
            "value": True,
        }]
        reseal(source)
        result = adapt_envelope(source)
        self.assertEqual(result["invariants"], ["inv.exact-result"])
        self.assertEqual(result["source_invariants"], source["invariants"])
        self.assertEqual(result["output_contract"]["guaranteed_invariants"], [])

    def test_module_only_capability_is_adapted_as_support_not_callable(self):
        source = envelope()
        source["executable_artifacts"] = [{
            "kind": "python_module",
            "entrypoint": "demo.module",
            "path": "demo/module.py",
            "sha256": "b" * 64,
        }]
        reseal(source)
        result = adapt_envelope(source)
        self.assertEqual(result["callable_artifacts"], [])
        self.assertEqual(len(result["support_artifacts"]), 1)


    def test_artifact_binding_checks_file_digest_and_callable_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source_path = root / "module.py"
            source = "def execute():" + chr(10) + "    return 7" + chr(10)
            source_path.write_text(source, encoding="utf-8")
            source_sha = hashlib.sha256(source.encode("utf-8")).hexdigest()
            sample = envelope()
            sample["executable_artifacts"] = [{
                "kind": "python_callable",
                "path": "module.py",
                "entrypoint": "module:execute",
                "sha256": source_sha,
            }]
            reseal(sample)
            result = audit_artifact_bindings(root, sample)
            self.assertEqual(result[0]["status"], "BOUND")
            source_path.write_text("def other():" + chr(10) + "    return 8" + chr(10), encoding="utf-8")
            mismatch = audit_artifact_bindings(root, sample)
            self.assertEqual(mismatch[0]["status"], "DIGEST_MISMATCH")



    def test_artifact_binding_uses_manifest_host_and_declared_source_revision_separately(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = "def execute():" + chr(10) + "    return 7" + chr(10)
            (root / "module.py").write_text(source, encoding="utf-8")
            sample = envelope()
            sample["source_repository"] = "Agent Improv"
            sample["source_revision"] = "a" * 40
            sample["executable_artifacts"] = [{
                "kind": "python_callable",
                "path": "module.py",
                "entrypoint": "module:execute",
                "sha256": hashlib.sha256(source.encode("utf-8")).hexdigest(),
            }]
            reseal(sample)
            result = audit_artifact_bindings(
                root, sample, manifest_repository="Kier73/In-Formation-Space",
                source_repository_checkout_revision="a" * 40,
            )
            self.assertEqual(result[0]["repository"], "Kier73/In-Formation-Space")
            self.assertEqual(result[0]["declared_source_repository"], "Agent Improv")
            self.assertTrue(result[0]["revision_matches_source_checkout"])

    def test_artifact_binding_prefers_manifest_relative_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest_dir = root / "capabilities" / "demo"
            artifacts_dir = manifest_dir / "artifacts"
            artifacts_dir.mkdir(parents=True)
            source = "def execute():" + chr(10) + "    return 7" + chr(10)
            (artifacts_dir / "module.py").write_text(source, encoding="utf-8")
            manifest_path = manifest_dir / "demo.capability.json"
            manifest_path.write_text("{}", encoding="utf-8")
            sample = envelope()
            sample["executable_artifacts"] = [{
                "kind": "python_callable",
                "path": "artifacts/module.py",
                "entrypoint": "module:execute",
                "sha256": hashlib.sha256(source.encode("utf-8")).hexdigest(),
            }]
            reseal(sample)
            result = audit_artifact_bindings(root, sample, manifest_path=manifest_path)
            self.assertEqual(result[0]["status"], "BOUND")
            self.assertEqual(result[0]["path_resolution_base"], "manifest_relative")

    def test_artifact_binding_resolves_single_nested_project_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            nested = root / "The Virtual Layer" / "python" / "vl"
            nested.mkdir(parents=True)
            source = "def execute():" + chr(10) + "    return 7" + chr(10)
            (nested / "module.py").write_text(source, encoding="utf-8")
            sample = envelope()
            sample["executable_artifacts"] = [{
                "kind": "python_callable",
                "path": "python/vl/module.py",
                "entrypoint": "vl.module:execute",
                "sha256": hashlib.sha256(source.encode("utf-8")).hexdigest(),
            }]
            reseal(sample)
            result = audit_artifact_bindings(root, sample)
            self.assertEqual(result[0]["status"], "BOUND")


    def test_python_module_entrypoint_can_name_an_exported_function(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = "def execute():" + chr(10) + "    return 7" + chr(10)
            (root / "module.py").write_text(source, encoding="utf-8")
            sample = envelope()
            sample["executable_artifacts"] = [{
                "kind": "python_module",
                "path": "module.py",
                "entrypoint": "execute",
                "sha256": hashlib.sha256(source.encode("utf-8")).hexdigest(),
            }]
            reseal(sample)
            result = audit_artifact_bindings(root, sample)
            self.assertEqual(result[0]["status"], "BOUND_MODULE_CALLABLE")


    def test_python_module_entrypoint_supports_module_colon_callable(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            nested = root / "pkg"
            nested.mkdir()
            source = "def execute():" + chr(10) + "    return 7" + chr(10)
            (nested / "module.py").write_text(source, encoding="utf-8")
            sample = envelope()
            sample["executable_artifacts"] = [{
                "kind": "python_module",
                "path": "pkg/module.py",
                "entrypoint": "pkg.module:execute",
                "sha256": hashlib.sha256(source.encode("utf-8")).hexdigest(),
            }]
            reseal(sample)
            result = audit_artifact_bindings(root, sample)
            self.assertEqual(result[0]["status"], "BOUND_MODULE_CALLABLE")

    def test_vendored_module_resolves_only_through_declared_digest_pinned_dependency(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            root = workspace / "consumer"
            peer = workspace / "peer"
            local = root / "artifacts" / "stages" / "stage_0_peer_capabilities.py"
            upstream = peer / "navigable_compute" / "peer_capabilities.py"
            local.parent.mkdir(parents=True)
            upstream.parent.mkdir(parents=True)
            source = "def execute():" + chr(10) + "    return 7" + chr(10)
            local.write_text(source, encoding="utf-8")
            upstream.write_text(source, encoding="utf-8")
            sample = envelope()
            sample["dependencies"] = [{
                "identity": "nc.quotient-obstruction.cnf-encoder",
                "version_constraint": ">=1.0.0,<2.0.0",
                "source_repository": "Kier73/Navigable-Compute",
            }]
            sample["executable_artifacts"] = [{
                "kind": "python_module",
                "path": "artifacts/stages/stage_0_peer_capabilities.py",
                "entrypoint": "navigable_compute.peer_capabilities:execute",
                "sha256": hashlib.sha256(source.encode("utf-8")).hexdigest(),
            }]
            result = audit_artifact_bindings(
                root, sample,
                peer_roots=[("Kier73/Navigable-Compute", peer)],
            )
            self.assertEqual(result[0]["status"], "BOUND_MODULE_CALLABLE")
            self.assertIn("digest-identical", result[0]["details"][0])

    def test_vendored_module_does_not_resolve_from_undeclared_peer(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            root = workspace / "consumer"
            peer = workspace / "peer"
            local = root / "artifacts" / "stages" / "stage_0_peer_capabilities.py"
            upstream = peer / "navigable_compute" / "peer_capabilities.py"
            local.parent.mkdir(parents=True)
            upstream.parent.mkdir(parents=True)
            source = "def execute():" + chr(10) + "    return 7" + chr(10)
            local.write_text(source, encoding="utf-8")
            upstream.write_text(source, encoding="utf-8")
            sample = envelope()
            sample["executable_artifacts"] = [{
                "kind": "python_module",
                "path": "artifacts/stages/stage_0_peer_capabilities.py",
                "entrypoint": "navigable_compute.peer_capabilities:execute",
                "sha256": hashlib.sha256(source.encode("utf-8")).hexdigest(),
            }]
            result = audit_artifact_bindings(
                root, sample,
                peer_roots=[("Kier73/Navigable-Compute", peer)],
            )
            self.assertEqual(result[0]["status"], "MODULE_PATH_MISMATCH")

    def test_artifact_binding_detects_missing_callable_with_matching_digest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = "def other():" + chr(10) + "    return 8" + chr(10)
            (root / "module.py").write_text(source, encoding="utf-8")
            sample = envelope()
            sample["executable_artifacts"] = [{
                "kind": "python_callable",
                "path": "module.py",
                "entrypoint": "module:execute",
                "sha256": hashlib.sha256(source.encode("utf-8")).hexdigest(),
            }]
            reseal(sample)
            result = audit_artifact_bindings(root, sample)
            self.assertEqual(result[0]["status"], "CALLABLE_NOT_FOUND")


    def test_wasm_and_lean_modules_are_support_artifacts_not_callables(self):
        source = envelope()
        source["executable_artifacts"] = [
            {"kind": "wasm_module", "path": "module.wasm", "entrypoint": "module.wasm", "sha256": "b" * 64},
            {"kind": "lean_module", "path": "Module.lean", "entrypoint": "Module", "sha256": "c" * 64},
        ]
        reseal(source)
        result = adapt_envelope(source)
        self.assertEqual(result["callable_artifacts"], [])
        self.assertEqual(len(result["support_artifacts"]), 2)

    def test_contract_graph_emits_hypotheses_not_verified_edges(self):
        provider = envelope()
        provider["identity"] = "demo.provider"
        provider["output_contract"]["schema"] = "demo.result.v1"
        provider["provenance"].pop("envelope_sha256")
        provider["provenance"]["envelope_sha256"] = digest(provider)
        consumer = envelope()
        consumer["identity"] = "demo.consumer"
        consumer["source_revision"] = "d" * 40
        consumer["input_contract"] = {
            "schema": "demo.result.v1",
            "type": "object",
            "properties": {"result": {"type": "integer"}},
            "required": ["result"],
        }
        consumer["provenance"].pop("envelope_sha256")
        consumer["provenance"]["envelope_sha256"] = digest(consumer)
        graph = build_contract_compatibility_graph([provider, consumer])
        self.assertEqual(graph["adapted_count"], 2)
        self.assertEqual(graph["candidate_edge_count"], 1)
        edge = graph["edges"][0]
        self.assertEqual(edge["provider_identity"], "demo.provider")
        self.assertEqual(edge["consumer_identity"], "demo.consumer")
        self.assertEqual(edge["status"], "CONTRACT_COMPATIBLE_ONLY")
        self.assertFalse(edge["execution_verified"])


    def test_contract_graph_rejects_empty_subset_edges_with_generic_schema(self):
        provider = envelope()
        provider["identity"] = "demo.provider"
        provider["output_contract"]["schema"] = "vl.contract.v1"
        provider["provenance"].pop("envelope_sha256")
        provider["provenance"]["envelope_sha256"] = digest(provider)
        consumer = envelope()
        consumer["identity"] = "demo.consumer"
        consumer["input_contract"] = {
            "schema": "vl.contract.v1",
            "type": "object",
            "properties": {"optional": {"type": "string"}},
            "required": [],
        }
        consumer["provenance"].pop("envelope_sha256")
        consumer["provenance"]["envelope_sha256"] = digest(consumer)
        graph = build_contract_compatibility_graph([provider, consumer])
        self.assertEqual(graph["candidate_edge_count"], 0)

    def test_contract_graph_can_match_explicit_invariants_without_required_fields(self):
        provider = envelope()
        provider["identity"] = "demo.provider"
        provider["output_contract"]["schema"] = "vl.contract.v1"
        provider["output_contract"]["guaranteed_invariants"] = ["exact_result"]
        provider["provenance"].pop("envelope_sha256")
        provider["provenance"]["envelope_sha256"] = digest(provider)
        consumer = envelope()
        consumer["identity"] = "demo.consumer"
        consumer["input_contract"] = {
            "schema": "vl.contract.v1",
            "type": "object",
            "properties": {"optional": {"type": "string"}},
            "required": [],
            "required_invariants": ["exact_result"],
        }
        consumer["provenance"].pop("envelope_sha256")
        consumer["provenance"]["envelope_sha256"] = digest(consumer)
        graph = build_contract_compatibility_graph([provider, consumer])
        self.assertEqual(graph["candidate_edge_count"], 1)
        edge = graph["edges"][0]
        self.assertEqual(edge["match_basis"], ["required_invariants"])
        self.assertEqual(edge["schema_identity_quality"], "GENERIC")
        self.assertEqual(edge["matched_fields"], [])
        self.assertFalse(edge["execution_verified"])

    def test_contract_graph_does_not_infer_output_guarantees_from_envelope_invariants(self):
        provider = envelope()
        provider["identity"] = "demo.provider"
        reseal(provider)
        consumer = envelope()
        consumer["identity"] = "demo.consumer"
        consumer["input_contract"] = {
            "type": "object",
            "properties": {"result": {"type": "integer"}},
            "required": ["result"],
            "required_invariants": ["provider_explicitly_guarantees_this"],
        }
        reseal(consumer)
        graph = build_contract_compatibility_graph([provider, consumer])
        self.assertEqual(graph["candidate_edge_count"], 0)

    def test_contract_graph_preserves_refusals_instead_of_dropping_them(self):
        provider = envelope()
        provider["input_contract"]["properties"]["ratio"] = {"type": "number"}
        reseal(provider)
        graph = build_contract_compatibility_graph([provider])
        self.assertEqual(graph["adapted_count"], 0)
        self.assertEqual(graph["refused_count"], 1)
        self.assertIn("floating-point", graph["refused"][0]["reason"])


    def test_manifest_scan_binds_compatible_edges_to_exact_source_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cap_dir = root / "capabilities"
            cap_dir.mkdir()
            provider = envelope()
            provider["identity"] = "demo.provider"
            provider["output_contract"]["schema"] = "demo.result.v1"
            reseal(provider)
            consumer = envelope()
            consumer["identity"] = "demo.consumer"
            consumer["source_revision"] = "d" * 40
            consumer["input_contract"] = {
                "schema": "demo.result.v1",
                "type": "object",
                "properties": {"result": {"type": "integer"}},
                "required": ["result"],
            }
            consumer["dependencies"] = [{
                "identity": "demo.provider",
                "version_constraint": ">=1.0.0,<2.0.0",
            }]
            reseal(consumer)
            (cap_dir / "provider.capability.json").write_text(json.dumps(provider), encoding="utf-8")
            (cap_dir / "consumer.capability.json").write_text(json.dumps(consumer), encoding="utf-8")
            (cap_dir / "broken.capability.json").write_text("{bad json", encoding="utf-8")
            graph = scan_capability_manifest_roots([("Kier73/demo", root)])
            self.assertEqual(graph["manifest_count"], 2)
            self.assertEqual(graph["adapted_count"], 2)
            self.assertEqual(graph["candidate_edge_count"], 1)
            self.assertEqual(graph["dependency_edge_count"], 1)
            self.assertEqual(graph["dependency_edges"][0]["provider_identity"], "demo.provider")
            self.assertEqual(graph["dependency_edges"][0]["consumer_identity"], "demo.consumer")
            self.assertEqual(graph["manifests"][0]["contract_admitted"], True)
            self.assertEqual(len(graph["scan_failures"]), 1)
            edge = graph["edges"][0]
            self.assertEqual(edge["provider_manifest"]["path"], "capabilities/provider.capability.json")
            self.assertEqual(len(edge["provider_manifest"]["manifest_sha256"]), 64)
            self.assertEqual(edge["consumer_manifest"]["path"], "capabilities/consumer.capability.json")

    def test_multiple_roots_from_same_checkout_resolve_source_revision(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            roots = [workspace / "capability-a", workspace / "capability-b"]
            source = "def execute():" + chr(10) + "    return 1" + chr(10)
            source_digest = hashlib.sha256(source.encode("utf-8")).hexdigest()
            for index, root in enumerate(roots):
                cap_dir = root / "capabilities"
                cap_dir.mkdir(parents=True)
                (cap_dir / "demo.py").write_text(source, encoding="utf-8")
                manifest = envelope()
                manifest["identity"] = f"demo.capability.{index}"
                manifest["source_revision"] = "f" * 40
                manifest["executable_artifacts"] = [{
                    "kind": "python_callable",
                    "entrypoint": "demo:execute",
                    "path": "capabilities/demo.py",
                    "sha256": source_digest,
                }]
                reseal(manifest)
                (cap_dir / f"demo-{index}.capability.json").write_text(
                    json.dumps(manifest), encoding="utf-8"
                )

            # Both capability roots represent the same checked-out repository
            # revision. Repeated roots must not make source provenance ambiguous.
            with patch(
                "ifs_verify.capability_contract_adapter._git_checkout_revision",
                return_value="f" * 40,
            ):
                graph = scan_capability_manifest_roots([
                    ("Kier73/demo", roots[0]),
                    ("Kier73/demo", roots[1]),
                ])

            self.assertEqual(graph["manifest_count"], 2)
            self.assertEqual(len(graph["artifact_bindings"]), 2)
            for binding in graph["artifact_bindings"]:
                self.assertTrue(binding["source_repository_checkout_resolved"])
                self.assertTrue(binding["revision_matches_source_checkout"])

    def test_top_level_key_drift_is_refused(self):
        source = envelope()
        source["unexpected"] = True
        with self.assertRaisesRegex(ContractAdaptationRefused, "top-level key mismatch"):
            adapt_envelope(source)


    def test_declared_dependency_edges_resolve_unique_peer_and_keep_artifact_provenance(self):
        provider_binding = {
            "status": "BOUND",
            "expected_sha256": "a" * 64,
            "observed_sha256": "a" * 64,
        }
        provider = {
            "repository": "Kier73/FileVisor",
            "identity": "filevisor.range-bus-session",
            "version": "1.0.0",
            "source_revision": "b" * 40,
            "envelope_sha256": "c" * 64,
            "path": "capabilities/filevisor.range-bus-session.capability.json",
            "artifact_bindings": [provider_binding],
            "dependencies": [],
            "verification_evidence": {},
        }
        consumer = {
            "repository": "Kier73/The-Virtual-Layer",
            "identity": "vl.intention-observer",
            "version": "1.0.0",
            "source_revision": "d" * 40,
            "envelope_sha256": "e" * 64,
            "path": "The Virtual Layer/capabilities/vl.intention-observer.capability.json",
            "artifact_bindings": [],
            "dependencies": [{
                "identity": "filevisor.range-bus-session",
                "version_constraint": ">=1.0.0,<2.0.0",
            }],
            "verification_evidence": {},
        }

        edges, unresolved = build_declared_dependency_edges([provider, consumer])

        self.assertEqual(unresolved, [])
        self.assertEqual(len(edges), 1)
        edge = edges[0]
        self.assertEqual(edge["edge_kind"], "DECLARED_DEPENDENCY")
        self.assertEqual(edge["provider_identity"], "filevisor.range-bus-session")
        self.assertEqual(edge["consumer_identity"], "vl.intention-observer")
        self.assertEqual(edge["dependency_version_constraint"], ">=1.0.0,<2.0.0")
        self.assertEqual(edge["provider_manifest"]["artifact_bindings"][0]["expected_sha256"], "a" * 64)

    def test_declared_dependency_edges_refuse_ambiguous_identity(self):
        provider_a = {"repository": "Kier73/A", "identity": "shared.capability", "version": "1.0.0"}
        provider_b = {"repository": "Kier73/B", "identity": "shared.capability", "version": "1.0.0"}
        consumer = {
            "repository": "Kier73/C",
            "identity": "consumer.capability",
            "dependencies": [{"identity": "shared.capability"}],
        }
        edges, unresolved = build_declared_dependency_edges([provider_a, provider_b, consumer])
        self.assertEqual(edges, [])
        self.assertEqual(unresolved[0]["reason"], "provider_identity_ambiguous")


    def test_declared_dependency_edges_select_highest_compatible_version(self):
        provider_v1 = {
            "repository": "Kier73/Provider",
            "identity": "provider.capability",
            "version": "1.0.0",
            "envelope_sha256": "a" * 64,
        }
        provider_v11 = {
            "repository": "Kier73/Provider",
            "identity": "provider.capability",
            "version": "1.1.0",
            "envelope_sha256": "b" * 64,
        }
        consumer = {
            "repository": "Kier73/Consumer",
            "identity": "consumer.capability",
            "dependencies": [{
                "identity": "provider.capability",
                "source_repository": "Kier73/Provider",
                "version_constraint": ">=1.0.0,<2.0.0",
            }],
        }
        edges, unresolved = build_declared_dependency_edges([provider_v1, provider_v11, consumer])
        self.assertEqual(unresolved, [])
        self.assertEqual(len(edges), 1)
        self.assertEqual(edges[0]["provider_version"], "1.1.0")
        self.assertEqual(edges[0]["dependency_resolution"], "highest_compatible_semver")

    def test_declared_dependency_edges_rejects_provider_outside_version_constraint(self):
        provider = {
            "repository": "Kier73/Provider",
            "identity": "provider.capability",
            "version": "2.0.0",
            "envelope_sha256": "a" * 64,
        }
        consumer = {
            "repository": "Kier73/Consumer",
            "identity": "consumer.capability",
            "dependencies": [{
                "identity": "provider.capability",
                "source_repository": "Kier73/Provider",
                "version_constraint": ">=1.0.0,<2.0.0",
            }],
        }
        edges, unresolved = build_declared_dependency_edges([provider, consumer])
        self.assertEqual(edges, [])
        self.assertEqual(unresolved[0]["reason"], "no_version_satisfies_constraint")

if __name__ == "__main__":
    unittest.main()
