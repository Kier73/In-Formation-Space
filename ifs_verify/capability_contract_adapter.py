"""Lossless adapter from peer contract dialects to a conservative canonical view.

The source envelope and its 15-key wire shape are never rewritten. This module
produces a derived view with source digest and explicit adapter receipts. Ambiguous
numeric contracts and unrecognized types are refused rather than guessed.
"""
from __future__ import annotations

import argparse
import ast
import copy
import hashlib
import json
import re
import os
import re
import subprocess
from pathlib import Path
from typing import Any, Mapping

SCHEMA = "vl.capability-envelope-adapted-view.v1"
ENVELOPE_SCHEMA = "vl.capability-envelope.v1"
TOP_LEVEL_KEYS = {
    "schema", "identity", "version", "source_repository", "source_revision",
    "intention", "input_contract", "output_contract", "invariants",
    "dependencies", "executable_artifacts", "verification_evidence",
    "resource_requirements", "compatibility", "provenance",
}
MAX_ARTIFACT_BYTES = 100_000_000
TYPE_MAP = {
    "integer": "int", "string": "str", "boolean": "bool",
    "array": "list", "object": "dict",
}

class ContractAdaptationRefused(ValueError):
    """A source contract cannot be mapped without ambiguity."""

def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")

def _sha(value: Any) -> str:
    return hashlib.sha256(_canonical(value)).hexdigest()

def _no_floats(value: Any, path: str = "$") -> None:
    if isinstance(value, float):
        raise ContractAdaptationRefused(f"zero-float refusal at {path}")
    if isinstance(value, Mapping):
        for key, item in value.items():
            _no_floats(key, f"{path}.<key>")
            _no_floats(item, f"{path}.{key}")
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            _no_floats(item, f"{path}[{index}]")

def _normalize_invariants(value: Any) -> list[str]:
    if not isinstance(value, list):
        raise ContractAdaptationRefused("envelope invariants must be a list")
    identifiers = []
    for index, item in enumerate(value):
        if isinstance(item, str) and item:
            identifiers.append(item)
        elif isinstance(item, Mapping) and isinstance(item.get("id"), str) and item["id"]:
            identifiers.append(item["id"])
        else:
            raise ContractAdaptationRefused(f"envelope invariant {index} has no stable string identity")
    return sorted(set(identifiers))

def _adapt_intention(value: Any) -> tuple[dict[str, Any], list[str]]:
    if isinstance(value, str) and value.strip():
        return {"domain": "unspecified", "goal": value, "operations": [], "tags": []}, ["legacy_string_intention_wrapped"]
    if not isinstance(value, Mapping):
        raise ContractAdaptationRefused("intention must be a string or object")
    goal = value.get("goal") or value.get("description")
    domain = value.get("domain")
    if not isinstance(goal, str) or not goal.strip():
        raise ContractAdaptationRefused("structured intention has neither a non-empty goal nor description")
    if not isinstance(domain, str) or not domain.strip():
        raise ContractAdaptationRefused("structured intention domain is missing")
    operations = value.get("operations", [])
    tags = value.get("tags", [])
    if not isinstance(operations, list) or any(not isinstance(x, str) or not x for x in operations):
        raise ContractAdaptationRefused("intention.operations must be a list of strings")
    if not isinstance(tags, list) or any(not isinstance(x, str) or not x for x in tags):
        raise ContractAdaptationRefused("intention.tags must be a list of strings")
    notes = ["intention_description_mapped_to_goal"] if "goal" not in value else []
    return {"domain": domain, "goal": goal, "operations": list(operations), "tags": list(tags)}, notes

def _field_type(property_spec: Any, field: str) -> str:
    if not isinstance(property_spec, Mapping):
        raise ContractAdaptationRefused(f"property {field!r} must be an object")
    raw_type = property_spec.get("type")
    if raw_type == "number":
        raise ContractAdaptationRefused(f"property {field!r} permits floating-point numbers")
    if isinstance(raw_type, list):
        types = set(raw_type)
        if "number" in types:
            raise ContractAdaptationRefused(f"property {field!r} permits floating-point numbers")
        mapped = {TYPE_MAP.get(x, "any") for x in types}
        return mapped.pop() if len(mapped) == 1 else "any"
    return TYPE_MAP.get(raw_type, "any")

def adapt_contract(contract: Mapping[str, Any], *, role: str, envelope_invariants: list[str]) -> dict[str, Any]:
    if role not in {"input", "output"}:
        raise ValueError("role must be input or output")
    if not isinstance(contract, Mapping):
        raise ContractAdaptationRefused(f"{role} contract must be an object")
    _no_floats(contract, f"$.{role}_contract")
    source_digest = _sha(contract)
    props = contract.get("properties", {})
    if not isinstance(props, Mapping):
        raise ContractAdaptationRefused(f"{role} contract properties must be an object")
    declared_types = contract.get("field_types", {})
    if not isinstance(declared_types, Mapping):
        raise ContractAdaptationRefused(f"{role} contract field_types must be an object")
    inferred = {str(name): _field_type(spec, str(name)) for name, spec in props.items()}
    field_types = {**inferred, **dict(declared_types)}
    for name, value in field_types.items():
        if value not in {"int", "str", "bool", "list", "dict", "any"}:
            raise ContractAdaptationRefused(f"unsupported field type for {name!r}: {value!r}")
    if role == "input":
        fields = contract.get("required_fields", contract.get("required", []))
        field_key = "required_fields"
        invariant_key = "required_invariants"
    else:
        fields = contract.get("provided_fields")
        if fields is None:
            # Some legacy output contracts declare only a required list and
            # omit properties. Preserve those declared outputs rather than
            # silently adapting them into a void contract.
            fields = list(props) if props else contract.get("required", [])
        field_key = "provided_fields"
        invariant_key = "guaranteed_invariants"
    if not isinstance(fields, list) or any(not isinstance(x, str) or not x for x in fields):
        raise ContractAdaptationRefused(f"{role} contract {field_key} must be a list of strings")
    for name in fields:
        field_types.setdefault(name, "any")
    schema_id = contract.get("schema")
    if not isinstance(schema_id, str) or not schema_id:
        # A generic fallback would make unrelated JSON objects appear compatible.
        # Derive a private-to-this-contract identifier so only byte-equivalent
        # undeclared dialects can match until a producer supplies a real schema ID.
        schema_id = f"vl.derived-json-object.v1:{source_digest}"
    media_type = contract.get("media_type", "application/json")
    if not isinstance(media_type, str) or not media_type:
        raise ContractAdaptationRefused(f"{role} contract media_type is invalid")
    invariants = contract.get(invariant_key, [])
    if not isinstance(invariants, list) or any(not isinstance(x, str) or not x for x in invariants):
        raise ContractAdaptationRefused(f"{role} contract {invariant_key} must be a list of strings")
    if role == "output" and not invariants:
        invariants = []
    return {
        "schema": schema_id,
        "media_type": media_type,
        field_key: sorted(set(fields)),
        "field_types": {key: field_types[key] for key in sorted(field_types)},
        invariant_key: sorted(set(invariants)),
        "source_contract_sha256": source_digest,
        "source_contract": copy.deepcopy(dict(contract)),
        "adapter_notes": [
            "json_schema_contract_normalized" if "properties" in contract else "canonical_contract_validated",
            "schema_id_inferred_from_contract_digest" if "schema" not in contract else "schema_id_preserved",
            "media_type_defaulted" if "media_type" not in contract else "media_type_preserved",
        ],
    }

def adapt_envelope(envelope: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(envelope, Mapping):
        raise ContractAdaptationRefused("envelope must be an object")
    _no_floats(envelope)
    keys = set(envelope)
    if keys != TOP_LEVEL_KEYS:
        raise ContractAdaptationRefused(
            f"envelope top-level key mismatch: missing={sorted(TOP_LEVEL_KEYS-keys)}, extra={sorted(keys-TOP_LEVEL_KEYS)}"
        )
    if envelope.get("schema") != ENVELOPE_SCHEMA:
        raise ContractAdaptationRefused("unsupported capability envelope schema")
    provenance = envelope.get("provenance")
    if not isinstance(provenance, Mapping):
        raise ContractAdaptationRefused("provenance must be an object")
    claimed_envelope_digest = provenance.get("envelope_sha256")
    unsigned = copy.deepcopy(dict(envelope))
    unsigned["provenance"].pop("envelope_sha256", None)
    if not isinstance(claimed_envelope_digest, str) or _sha(unsigned) != claimed_envelope_digest:
        raise ContractAdaptationRefused("source envelope provenance digest mismatch")
    source_invariants = copy.deepcopy(envelope.get("invariants"))
    invariants = _normalize_invariants(source_invariants)
    intention, intention_notes = _adapt_intention(envelope["intention"])
    artifacts = envelope["executable_artifacts"]
    if not isinstance(artifacts, list) or not artifacts:
        raise ContractAdaptationRefused("executable_artifacts must be a non-empty list")
    callable_artifacts, support_artifacts, cli_artifacts = [], [], []
    for index, artifact in enumerate(artifacts):
        if not isinstance(artifact, Mapping):
            raise ContractAdaptationRefused(f"artifact {index} must be an object")
        kind = artifact.get("kind")
        entrypoint = artifact.get("entrypoint")
        if kind == "cli_command":
            if not isinstance(entrypoint, list) or not entrypoint or any(not isinstance(x, str) or not x for x in entrypoint):
                raise ContractAdaptationRefused(f"CLI artifact {index} must have a non-empty argv entrypoint")
            cli_artifacts.append(copy.deepcopy(dict(artifact)))
        elif kind == "data_artifact":
            support_artifacts.append(copy.deepcopy(dict(artifact)))
        elif kind in {"wasm_module", "lean_module"}:
            support_artifacts.append(copy.deepcopy(dict(artifact)))
        elif kind in {"python_callable", "python_module"}:
            if not isinstance(entrypoint, str) or not entrypoint:
                raise ContractAdaptationRefused(f"callable/module artifact {index} requires a string entrypoint")
            if kind == "python_callable" or ":" in entrypoint:
                callable_artifacts.append(copy.deepcopy(dict(artifact)))
            else:
                support_artifacts.append(copy.deepcopy(dict(artifact)))
        else:
            raise ContractAdaptationRefused(f"unsupported artifact kind {kind!r}")
    input_view = adapt_contract(envelope["input_contract"], role="input", envelope_invariants=invariants)
    output_view = adapt_contract(envelope["output_contract"], role="output", envelope_invariants=invariants)
    source_digest = _sha(envelope)
    return {
        "schema": SCHEMA,
        "source_envelope_sha256": source_digest,
        "identity": envelope["identity"],
        "version": envelope["version"],
        "source_repository": envelope["source_repository"],
        "source_revision": envelope["source_revision"],
        "intention": intention,
        "input_contract": input_view,
        "output_contract": output_view,
        "invariants": list(invariants),
        "source_invariants": source_invariants,
        "callable_artifacts": callable_artifacts,
        "cli_artifacts": cli_artifacts,
        "support_artifacts": support_artifacts,
        "dependencies": copy.deepcopy(envelope["dependencies"]),
        "verification_evidence": copy.deepcopy(envelope["verification_evidence"]),
        "adapter_receipt": {
            "intention_notes": intention_notes,
            "input_contract_sha256": input_view["source_contract_sha256"],
            "output_contract_sha256": output_view["source_contract_sha256"],
            "source_envelope_preserved": True,
            "zero_float_checked": True,
        },
    }

def build_contract_compatibility_graph(envelopes: list[Mapping[str, Any]]) -> dict[str, Any]:
    """Build candidate edges from normalized contracts; edges are not execution attestations."""
    adapted, refused = [], []
    for index, envelope in enumerate(envelopes):
        try:
            adapted.append(adapt_envelope(envelope))
        except ContractAdaptationRefused as error:
            identity = envelope.get("identity") if isinstance(envelope, Mapping) else None
            refused.append({"index": index, "identity": identity, "reason": str(error)})
    edges = []
    for provider in adapted:
        out = provider["output_contract"]
        guaranteed = set(out["guaranteed_invariants"])
        provided = set(out["provided_fields"])
        for consumer in adapted:
            if provider["source_envelope_sha256"] == consumer["source_envelope_sha256"]:
                continue
            inp = consumer["input_contract"]
            if out["schema"] != inp["schema"] or out["media_type"] != inp["media_type"]:
                continue
            required = set(inp["required_fields"])
            required_invariants = set(inp["required_invariants"])
            # Empty-subset compatibility is mathematically true but semantically
            # useless: a generic JSON contract with no required fields or
            # invariants must not connect every peer to every other peer.
            if not required and not required_invariants:
                continue
            if not provided or not required.issubset(provided):
                continue
            if not required_invariants.issubset(guaranteed):
                continue
            if any(
                inp["field_types"].get(name) not in {"any", out["field_types"].get(name)}
                for name in required
            ):
                continue
            match_basis = []
            if required:
                match_basis.append("required_fields")
            if required_invariants:
                match_basis.append("required_invariants")
            generic_schemas = {"vl.contract.v1", "json-schema", "application/json"}
            edge = {
                "provider_identity": provider["identity"],
                "provider_repository": provider["source_repository"],
                "provider_revision": provider["source_revision"],
                "provider_envelope_sha256": provider["source_envelope_sha256"],
                "consumer_identity": consumer["identity"],
                "consumer_repository": consumer["source_repository"],
                "consumer_revision": consumer["source_revision"],
                "consumer_envelope_sha256": consumer["source_envelope_sha256"],
                "schema": out["schema"],
                "schema_identity_quality": "GENERIC" if out["schema"] in generic_schemas else "EXPLICIT_OR_DERIVED",
                "match_basis": match_basis,
                "matched_fields": sorted(required),
                "preserved_invariants": sorted(required_invariants),
                "status": "CONTRACT_COMPATIBLE_ONLY",
                "execution_verified": False,
            }
            edges.append(edge)
    edges.sort(key=lambda x: (x["provider_identity"], x["consumer_identity"]))
    result = {
        "schema": "vl.capability-contract-compatibility-graph.v1",
        "adapted_count": len(adapted),
        "refused_count": len(refused),
        "candidate_edge_count": len(edges),
        "refused": refused,
        "edges": edges,
        "promotion_policy": "Contract-compatible edges are hypotheses only; execution and invariant preservation require independent tests.",
    }
    result["graph_sha256"] = _sha(result)
    return result



def _python_callable_names(source: str) -> set[str]:
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return set()
    return {
        node.name for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
    }

def _repository_key(value: str) -> str:
    """Normalize a repository label without conflating owner and repository names."""
    leaf = value.rsplit("/", 1)[-1]
    return re.sub(r"[^a-z0-9]", "", leaf.lower())


def _git_checkout_revision(root: Path) -> str | None:
    try:
        result = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "HEAD"],
            capture_output=True, text=True, check=True, timeout=5,
        )
        revision = result.stdout.strip()
        return revision if re.fullmatch(r"[0-9a-f]{40,64}", revision) else None
    except (OSError, subprocess.SubprocessError):
        return None


def _resolve_declared_peer_module(
    module_suffix: str,
    expected_sha256: str,
    function_name: str,
    envelope: Mapping[str, Any],
    peer_roots: list[tuple[str, Path]] | None,
) -> tuple[str, str] | None:
    """Resolve a module entrypoint through a declared dependency only when its bytes match."""
    dependencies = envelope.get("dependencies", [])
    allowed = {
        _repository_key(item.get("source_repository"))
        for item in dependencies
        if isinstance(item, Mapping) and isinstance(item.get("source_repository"), str)
    }
    for repository, candidate_root in peer_roots or []:
        if _repository_key(repository) not in allowed:
            continue
        root = candidate_root.resolve()
        candidate = (root / module_suffix).resolve()
        try:
            candidate.relative_to(root)
            if not candidate.is_file() or candidate.stat().st_size > MAX_ARTIFACT_BYTES:
                continue
            raw = candidate.read_bytes()
            if hashlib.sha256(raw).hexdigest() != expected_sha256:
                continue
            source = raw.decode("utf-8")
        except (OSError, UnicodeDecodeError, ValueError):
            continue
        if function_name not in _python_callable_names(source):
            continue
        return repository, candidate.relative_to(root).as_posix()
    return None


def audit_artifact_bindings(
    repository_root: Path,
    envelope: Mapping[str, Any],
    manifest_path: Path | None = None,
    *,
    manifest_repository: str | None = None,
    source_repository_checkout_revision: str | None = None,
    peer_roots: list[tuple[str, Path]] | None = None,
) -> list[dict[str, Any]]:
    """Check declared artifact paths, file digests, module paths, and Python callables."""
    results = []
    artifacts = envelope.get("executable_artifacts", [])
    if not isinstance(artifacts, list):
        return [{"identity": envelope.get("identity"), "status": "INVALID_ARTIFACT_LIST"}]
    root = repository_root.resolve()
    checkout_revision = _git_checkout_revision(root)
    for index, artifact in enumerate(artifacts):
        base = {
            "checkout_revision": checkout_revision,
            "identity": envelope.get("identity"),
            "repository": manifest_repository or envelope.get("source_repository"),
            "declared_source_repository": envelope.get("source_repository"),
            "source_revision": envelope.get("source_revision"),
            "source_repository_checkout_revision": source_repository_checkout_revision,
            "source_repository_checkout_resolved": source_repository_checkout_revision is not None,
            "artifact_index": index,
            "kind": artifact.get("kind") if isinstance(artifact, Mapping) else None,
            "path": artifact.get("path") if isinstance(artifact, Mapping) else None,
            "entrypoint": artifact.get("entrypoint") if isinstance(artifact, Mapping) else None,
            "expected_sha256": artifact.get("sha256") if isinstance(artifact, Mapping) else None,
        }
        if not isinstance(artifact, Mapping):
            results.append({**base, "status": "INVALID_ARTIFACT_RECORD"})
            continue
        raw_path = artifact.get("path")
        if not isinstance(raw_path, str) or not raw_path:
            results.append({**base, "status": "PATH_NOT_DECLARED"})
            continue
        path = None
        path_resolution_base = None
        if manifest_path is not None:
            candidate = manifest_path.parent / raw_path
            if candidate.exists():
                path = candidate
                path_resolution_base = "manifest_relative"
        if path is None:
            candidate = root / raw_path
            if candidate.exists():
                path = candidate
                path_resolution_base = "repository_root"
        if path is None:
            nested_matches = []
            try:
                for child in root.iterdir():
                    if child.is_dir() and not child.is_symlink():
                        candidate = child / raw_path
                        if candidate.exists():
                            nested_matches.append(candidate)
            except OSError:
                nested_matches = []
            if len(nested_matches) == 1:
                path = nested_matches[0]
                path_resolution_base = "nested_project_root"
            elif len(nested_matches) > 1:
                results.append({**base, "status": "AMBIGUOUS_NESTED_PATH", "details": [str(item.relative_to(root)) for item in nested_matches]})
                continue
        if path is None:
            results.append({**base, "status": "PATH_NOT_FOUND_OR_ESCAPE"})
            continue
        try:
            resolved = path.resolve(strict=True)
            resolved.relative_to(root)
        except (OSError, ValueError, RuntimeError):
            results.append({**base, "status": "PATH_NOT_FOUND_OR_ESCAPE"})
            continue
        if not resolved.is_file():
            results.append({**base, "status": "PATH_NOT_FILE"})
            continue
        try:
            if resolved.stat().st_size > MAX_ARTIFACT_BYTES:
                results.append({**base, "observed_sha256": None, "status": "ARTIFACT_TOO_LARGE_TO_HASH"})
                continue
            raw = resolved.read_bytes()
        except OSError as error:
            results.append({**base, "status": "ARTIFACT_READ_ERROR", "details": [str(error)]})
            continue
        observed = hashlib.sha256(raw).hexdigest()
        expected = artifact.get("sha256")
        if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{64}", expected):
            results.append({**base, "observed_sha256": observed, "status": "MISSING_OR_INVALID_DIGEST"})
            continue
        if observed != expected:
            results.append({**base, "observed_sha256": observed, "status": "DIGEST_MISMATCH"})
            continue
        kind = artifact.get("kind")
        entrypoint = artifact.get("entrypoint")
        status = "BOUND"
        details = []
        if kind == "python_callable":
            if not isinstance(entrypoint, str) or ":" not in entrypoint:
                status = "MISSING_CALLABLE_ENTRYPOINT"
            else:
                module, function = entrypoint.split(":", 1)
                module_suffix = module.replace(".", "/") + ".py"
                if not resolved.as_posix().endswith(module_suffix):
                    status = "MODULE_PATH_MISMATCH"
                    details.append(f"entrypoint module does not match artifact path suffix {module_suffix}")
                try:
                    source = raw.decode("utf-8")
                except UnicodeDecodeError:
                    status = "SOURCE_UNREADABLE"
                else:
                    if function not in _python_callable_names(source):
                        status = "CALLABLE_NOT_FOUND"
                        details.append(f"declared callable {function!r} not found in source")
        elif kind == "python_module":
            if not isinstance(entrypoint, str) or not entrypoint:
                status = "MISSING_MODULE_ENTRYPOINT"
            else:
                try:
                    source = raw.decode("utf-8")
                except UnicodeDecodeError:
                    status = "SOURCE_UNREADABLE"
                else:
                    callable_names = _python_callable_names(source)
                    if ":" in entrypoint:
                        module, function = entrypoint.split(":", 1)
                        module_suffix = module.replace(".", "/") + ".py"
                        if not resolved.as_posix().endswith(module_suffix):
                            peer_match = _resolve_declared_peer_module(
                                module_suffix, expected, function, envelope, peer_roots
                            )
                            if peer_match is not None and function in callable_names:
                                status = "BOUND_MODULE_CALLABLE"
                                details.append(
                                    "entrypoint resolves through declared dependency "
                                    f"{peer_match[0]}:{peer_match[1]}; local artifact is digest-identical"
                                )
                            else:
                                status = "MODULE_PATH_MISMATCH"
                                details.append(f"entrypoint module does not match artifact path suffix {module_suffix}")
                        elif function in callable_names:
                            status = "BOUND_MODULE_CALLABLE"
                        else:
                            status = "CALLABLE_NOT_FOUND"
                            details.append(f"declared module callable {function!r} not found in source")
                    elif entrypoint in callable_names:
                        status = "BOUND_MODULE_CALLABLE"
                    else:
                        module_suffix = entrypoint.replace(".", "/") + ".py"
                        if resolved.as_posix().endswith(module_suffix):
                            status = "BOUND_SUPPORT_ARTIFACT"
                        else:
                            status = "MODULE_PATH_MISMATCH"
                            details.append(f"entrypoint is neither a declared module path nor a callable in {raw_path}")
        elif kind in {"cli_command", "data_artifact", "wasm_module", "lean_module"}:
            status = "BOUND_SUPPORT_ARTIFACT"
        else:
            status = "UNSUPPORTED_ARTIFACT_KIND"
        results.append({
            **base, "observed_sha256": observed, "status": status,
            "resolved_path": resolved.relative_to(root).as_posix(),
            "path_resolution_base": path_resolution_base,
            "revision_matches_checkout": (
                checkout_revision is not None
                and envelope.get("source_revision") == checkout_revision
            ),
            "revision_matches_source_checkout": (
                source_repository_checkout_revision is not None
                and envelope.get("source_revision") == source_repository_checkout_revision
            ),
            "details": details,
        })
    return results

def scan_capability_manifest_roots(roots: list[tuple[str, Path]]) -> dict[str, Any]:
    """Scan peer capability manifests and attach exact manifest paths to graph evidence."""
    envelopes: list[Mapping[str, Any]] = []
    metadata: list[dict[str, Any]] = []
    all_bindings: list[dict[str, Any]] = []
    scan_failures: list[dict[str, str]] = []
    # A repository may contribute several capability roots from one checkout.
    # Treat those roots as one source when their Git revisions agree; only mark
    # the source ambiguous when distinct checkouts disagree or none can resolve.
    source_candidates: dict[str, list[tuple[str, Path, str | None]]] = {}
    for candidate_repository, candidate_root in roots:
        key = _repository_key(candidate_repository)
        source_candidates.setdefault(key, []).append((
            candidate_repository,
            candidate_root,
            _git_checkout_revision(candidate_root),
        ))
    source_roots: dict[str, tuple[str, Path, str] | None] = {}
    for key, candidates in source_candidates.items():
        revisions = {revision for _, _, revision in candidates if revision is not None}
        if len(revisions) == 1:
            revision = next(iter(revisions))
            repository, root, _ = next(item for item in candidates if item[2] == revision)
            source_roots[key] = (repository, root, revision)
        else:
            source_roots[key] = None
    for repository, root in roots:
        if not root.is_dir():
            scan_failures.append({"repository": repository, "reason": f"repository root missing: {root}"})
            continue
        for current, dirnames, filenames in os.walk(root, followlinks=False):
            dirnames[:] = sorted(
                name for name in dirnames
                if name not in {".git", ".venv", "venv", "__pycache__", "node_modules", "dist", "build", "target", "vendor"}
                and not (Path(current) / name).is_symlink()
            )
            for filename in sorted(filenames):
                if not filename.endswith(".capability.json"):
                    continue
                path = Path(current) / filename
                try:
                    path.resolve().relative_to(root.resolve())
                    if not path.is_file() or path.stat().st_size > 2_000_000:
                        raise ValueError("manifest missing or exceeds 2 MB scan limit")
                    raw = path.read_bytes()
                    envelope = json.loads(raw.decode("utf-8"))
                    if not isinstance(envelope, Mapping):
                        raise ValueError("manifest root must be a JSON object")
                except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as error:
                    scan_failures.append({"repository": repository, "reason": f"{path}: {error}"})
                    continue
                envelopes.append(envelope)
                declared_source = envelope.get("source_repository")
                source_entry = (
                    source_roots.get(_repository_key(declared_source))
                    if isinstance(declared_source, str) else None
                )
                source_checkout_revision = source_entry[2] if source_entry is not None else None
                dependency_keys = {
                    _repository_key(item.get("source_repository"))
                    for item in envelope.get("dependencies", [])
                    if isinstance(item, Mapping) and isinstance(item.get("source_repository"), str)
                }
                declared_peer_roots = [
                    (candidate_repository, candidate_root)
                    for candidate_repository, candidate_root in roots
                    if _repository_key(candidate_repository) in dependency_keys
                ]
                bindings = audit_artifact_bindings(
                    root, envelope, manifest_path=path,
                    manifest_repository=repository,
                    source_repository_checkout_revision=source_checkout_revision,
                    peer_roots=declared_peer_roots,
                )
                rel = path.resolve().relative_to(root.resolve()).as_posix()
                all_bindings.extend([{**item, "manifest_path": rel} for item in bindings])
                metadata.append({
                    "repository": repository,
                    "path": rel,
                    "manifest_sha256": hashlib.sha256(raw).hexdigest(),
                    "envelope_sha256": _sha(envelope),
                    "identity": envelope.get("identity"),
                    "version": envelope.get("version"),
                    "source_revision": envelope.get("source_revision"),
                    "dependencies": copy.deepcopy(envelope.get("dependencies", [])),
                    "verification_evidence": copy.deepcopy(envelope.get("verification_evidence", {})),
                    "artifact_bindings": bindings,
                })
    graph = build_contract_compatibility_graph(envelopes)
    refused_indexes = {
        item.get("index") for item in graph["refused"]
        if type(item.get("index")) is int
    }
    for index, item in enumerate(metadata):
        item["contract_admitted"] = index not in refused_indexes
    for refusal in graph["refused"]:
        index = refusal.get("index")
        if type(index) is int and 0 <= index < len(metadata):
            refusal["manifest"] = metadata[index]
    by_digest = {}
    for envelope, meta in zip(envelopes, metadata):
        try:
            by_digest[_sha(envelope)] = meta
        except (TypeError, ValueError):
            continue
    for edge in graph["edges"]:
        edge["provider_manifest"] = by_digest.get(edge["provider_envelope_sha256"])
        edge["consumer_manifest"] = by_digest.get(edge["consumer_envelope_sha256"])
    dependency_edges, unresolved_dependency_edges = build_declared_dependency_edges(metadata)
    graph["dependency_edges"] = dependency_edges
    graph["unresolved_dependency_edges"] = unresolved_dependency_edges
    graph["dependency_edge_count"] = len(dependency_edges)
    graph["scan_failures"] = scan_failures
    graph["manifests"] = metadata
    graph["artifact_bindings"] = all_bindings
    graph["artifact_binding_counts"] = {status: sum(1 for item in all_bindings if item["status"] == status) for status in sorted({item["status"] for item in all_bindings})}
    graph["manifest_count"] = len(envelopes)
    graph["scan_root_count"] = len(roots)
    graph["graph_sha256"] = _sha({key: value for key, value in graph.items() if key != "graph_sha256"})
    return graph

def _semver_tuple(value: Any) -> tuple[int, int, int] | None:
    if not isinstance(value, str):
        return None
    match = re.fullmatch(r"v?(\\d+)\\.(\\d+)\\.(\\d+)(?:[-+][0-9A-Za-z.-]+)?", value.strip())
    if match is None:
        return None
    return tuple(int(part) for part in match.groups())


def _version_satisfies(version: Any, constraint: Any) -> bool:
    if constraint is None or constraint == "":
        return _semver_tuple(version) is not None
    actual = _semver_tuple(version)
    if actual is None or not isinstance(constraint, str):
        return False
    terms = [term.strip() for term in constraint.split(",") if term.strip()]
    if not terms:
        return False
    for term in terms:
        match = re.fullmatch(r"(>=|<=|>|<|==|=)\\s*v?(\\d+)\\.(\\d+)\\.(\\d+)", term)
        if match is None:
            return False
        operator = match.group(1)
        required = tuple(int(part) for part in match.groups()[1:])
        if operator == ">=" and not actual >= required:
            return False
        if operator == ">" and not actual > required:
            return False
        if operator == "<=" and not actual <= required:
            return False
        if operator == "<" and not actual < required:
            return False
        if operator in ("=", "==") and not actual == required:
            return False
    return True


def build_declared_dependency_edges(manifests: list[Mapping[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Resolve explicit dependency declarations to the highest unique compatible provider."""
    by_identity: dict[str, list[Mapping[str, Any]]] = {}
    for manifest in manifests:
        identity = manifest.get("identity")
        if isinstance(identity, str) and identity:
            by_identity.setdefault(identity, []).append(manifest)

    edges: list[dict[str, Any]] = []
    unresolved: list[dict[str, Any]] = []
    for consumer in manifests:
        consumer_identity = consumer.get("identity")
        consumer_repository = consumer.get("repository")
        dependencies = consumer.get("dependencies", [])
        if not isinstance(dependencies, list):
            continue
        for dependency in dependencies:
            if not isinstance(dependency, Mapping):
                continue
            provider_identity = dependency.get("identity")
            if not isinstance(provider_identity, str) or not provider_identity:
                continue
            candidates = list(by_identity.get(provider_identity, []))
            source_repository = dependency.get("source_repository")
            if isinstance(source_repository, str) and source_repository:
                candidates = [
                    item for item in candidates
                    if _repository_key(str(item.get("repository") or "")) == _repository_key(source_repository)
                ]

            # Multiple scan roots can surface the same exact manifest. Collapse only
            # byte-identical versions; distinct versions remain candidates for semver selection.
            unique: dict[tuple[str, str, str, str], Mapping[str, Any]] = {}
            for item in candidates:
                key = (
                    str(item.get("repository") or ""),
                    str(item.get("identity") or ""),
                    str(item.get("version") or ""),
                    str(item.get("envelope_sha256") or item.get("manifest_sha256") or ""),
                )
                unique[key] = item
            candidates = list(unique.values())

            version_constraint = dependency.get("version_constraint")
            compatible = [
                item for item in candidates
                if _version_satisfies(item.get("version"), version_constraint)
            ]
            if not compatible:
                unresolved.append({
                    "consumer_identity": consumer_identity,
                    "consumer_repository": consumer_repository,
                    "provider_identity": provider_identity,
                    "source_repository": source_repository,
                    "version_constraint": version_constraint,
                    "reason": "provider_not_found" if not candidates else "no_version_satisfies_constraint",
                })
                continue

            ranked = [( _semver_tuple(item.get("version")), item) for item in compatible]
            highest = max(version for version, _ in ranked if version is not None)
            winners = [item for version, item in ranked if version == highest]
            winner_digests = {
                str(item.get("envelope_sha256") or item.get("manifest_sha256") or "")
                for item in winners
            }
            if len(winner_digests) != 1:
                unresolved.append({
                    "consumer_identity": consumer_identity,
                    "consumer_repository": consumer_repository,
                    "provider_identity": provider_identity,
                    "source_repository": source_repository,
                    "version_constraint": version_constraint,
                    "reason": "provider_identity_ambiguous",
                })
                continue
            provider = winners[0]
            edges.append({
                "edge_kind": "DECLARED_DEPENDENCY",
                "provider_identity": provider_identity,
                "provider_repository": provider.get("repository"),
                "provider_revision": provider.get("source_revision"),
                "provider_version": provider.get("version"),
                "provider_envelope_sha256": provider.get("envelope_sha256"),
                "provider_manifest_path": provider.get("path"),
                "provider_manifest": provider,
                "consumer_identity": consumer_identity,
                "consumer_repository": consumer_repository,
                "consumer_revision": consumer.get("source_revision"),
                "consumer_version": consumer.get("version"),
                "consumer_envelope_sha256": consumer.get("envelope_sha256"),
                "consumer_manifest_path": consumer.get("path"),
                "consumer_manifest": consumer,
                "schema": "vl.dependency.v1",
                "matched_fields": [],
                "preserved_invariants": [],
                "dependency_version_constraint": version_constraint,
                "dependency_optional": dependency.get("optional") is True,
                "dependency_source_repository": source_repository,
                "dependency_resolution": "highest_compatible_semver",
            })
    edges.sort(key=lambda item: (
        str(item.get("provider_repository") or ""),
        str(item.get("provider_identity") or ""),
        str(item.get("consumer_repository") or ""),
        str(item.get("consumer_identity") or ""),
    ))
    unresolved.sort(key=lambda item: (
        str(item.get("consumer_repository") or ""),
        str(item.get("consumer_identity") or ""),
        str(item.get("provider_identity") or ""),
    ))
    return edges, unresolved


def _parse_root(value: str) -> tuple[str, Path]:
    if "=" not in value:
        raise argparse.ArgumentTypeError("repository root must be OWNER/REPO=PATH")
    repository, raw_path = value.split("=", 1)
    if not repository or not raw_path:
        raise argparse.ArgumentTypeError("repository root must be OWNER/REPO=PATH")
    return repository, Path(raw_path)

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", action="append", type=_parse_root, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    result = scan_capability_manifest_roots(args.repo_root)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({
        "schema": result["schema"],
        "manifest_count": result["manifest_count"],
        "adapted_count": result["adapted_count"],
        "refused_count": result["refused_count"],
        "candidate_edge_count": result["candidate_edge_count"],
        "scan_failures": len(result["scan_failures"]),
        "graph_sha256": result["graph_sha256"],
    }, sort_keys=True))
    return 0 if not result["scan_failures"] else 2

if __name__ == "__main__":
    raise SystemExit(main())
