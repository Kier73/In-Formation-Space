"""Bounded, non-executing source evidence extraction."""
from __future__ import annotations

import ast
import hashlib
import json
import re
import warnings
from typing import Any

MAX_SOURCE_BYTES = 32768
PARSER = "static-source-contracts-v1"

def _digest(value: Any) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()

def _annotation(node: ast.AST | None) -> str | None:
    if node is None:
        return None
    try:
        return ast.unparse(node)[:160]
    except (TypeError, ValueError, AttributeError, RecursionError):
        return None

SCHEMA_URI_RE = re.compile(r"^[a-z][a-z0-9_.-]+\.[a-z0-9_.-]+\.v[0-9]+(?:\.[0-9]+)?$|^[a-z][a-z0-9_.-]+/[0-9]+(?:\.[0-9]+)?$")
WORKFLOW_REPO_RE = re.compile(r"Kier73/([A-Za-z0-9_.-]+?)(?:\.git)?(?=['\"\s/@,)\]]|$)")
WORKFLOW_PIN_RE = re.compile(
    r"repository\s*:\s*['\"]?(Kier73/[A-Za-z0-9_.-]+?)(?:\.git)?(?=['\"\s/]|$)[\s\S]{0,160}?ref\s*:\s*['\"]?([0-9a-fA-F]{7,40})['\"]?"
)
WORKFLOW_FETCH_PIN_RE = re.compile(
    r"https://github\.com/(Kier73/[A-Za-z0-9_.-]+?)(?:\.git)?(?=['\"\s/]|$)[\s\S]{0,200}?origin\s+([0-9a-fA-F]{7,40})\b"
)
WORKFLOW_GIT_AT_PIN_RE = re.compile(
    r"https://github\.com/(Kier73/[A-Za-z0-9_.-]+?)(?:\.git)?@([0-9a-fA-F]{7,40})\b"
)


def _python_artifact(path: str, source: str) -> dict[str, Any]:
    result = {"operations": [], "interfaces": [], "test_evidence": [], "invariants": [], "schema_ids": []}
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SyntaxWarning)
            tree = ast.parse(source, filename=path)
    except (SyntaxError, ValueError, TypeError):
        result["parse_status"] = "syntax_error_or_unsupported"
        return result
    seen_schemas: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if (
                    isinstance(target, ast.Name)
                    and "SCHEMA" in target.id.upper()
                    and isinstance(node.value, ast.Constant)
                    and isinstance(node.value.value, str)
                ):
                    val = node.value.value.strip()
                    if 4 <= len(val) <= 128 and SCHEMA_URI_RE.match(val):
                        seen_schemas.add(val)
        elif isinstance(node, ast.Dict):
            for key_node, val_node in zip(node.keys, node.values):
                if (isinstance(key_node, ast.Constant) and key_node.value == "schema"
                        and isinstance(val_node, ast.Constant) and isinstance(val_node.value, str)):
                    val = val_node.value.strip()
                    if 4 <= len(val) <= 128 and SCHEMA_URI_RE.match(val):
                        seen_schemas.add(val)
    result["schema_ids"] = sorted(seen_schemas)[:24]
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        args = list(node.args.posonlyargs) + list(node.args.args) + list(node.args.kwonlyargs)
        params = [{"name": arg.arg, "annotation": _annotation(arg.annotation)} for arg in args]
        assertions = [item for item in ast.walk(node) if isinstance(item, ast.Assert)]
        doc = ast.get_docstring(node) or ""
        operation = {
            "name": node.name, "line": node.lineno,
            "async": isinstance(node, ast.AsyncFunctionDef),
            "parameters": params, "return_annotation": _annotation(node.returns),
            "docstring_excerpt": " ".join(doc.split())[:360],
            "assertion_count": len(assertions),
            "source_status": "static_callable_signature_observed",
        }
        operation["operation_digest"] = _digest({"path": path, **operation})
        result["operations"].append(operation)
        if node.name.startswith("test_"):
            evidence = {"test_name": node.name, "line": node.lineno,
                        "assertion_count": len(assertions),
                        "source_status": "test_function_and_assertions_observed"}
            evidence["evidence_digest"] = _digest({"path": path, **evidence})
            result["test_evidence"].append(evidence)
        for assertion in assertions[:8]:
            invariant = {"kind": "assertion_guard", "line": assertion.lineno,
                         "expression": ast.unparse(assertion.test)[:240],
                         "source_status": "static_assertion_observed"}
            invariant["invariant_digest"] = _digest({"path": path, **invariant})
            result["invariants"].append(invariant)
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        bases = [_annotation(base) or "" for base in node.bases]
        decorators = [_annotation(item) or "" for item in node.decorator_list]
        base_names = {value.rsplit(".", 1)[-1].replace("[]", "") for value in bases}
        decorator_names = {value.rsplit(".", 1)[-1].split("(")[0] for value in decorators}
        recognized = bool(base_names & {"TypedDict", "Protocol", "BaseModel", "BaseSettings", "NamedTuple"})
        recognized = recognized or "dataclass" in decorator_names
        fields = []
        required = []
        for member in node.body:
            if isinstance(member, ast.AnnAssign) and isinstance(member.target, ast.Name):
                field_name = member.target.id
                fields.append({"name": field_name, "annotation": _annotation(member.annotation)})
                if member.value is None:
                    required.append(field_name)
        if recognized and fields:
            interface = {
                "name": node.name, "operation_id": None,
                "interface_kind": sorted(base_names | decorator_names),
                "property_names": sorted(field["name"] for field in fields)[:64],
                "field_types": sorted(fields, key=lambda item: item["name"])[:64],
                "parameter_names": [],
                "required": sorted(required)[:64],
                "line": node.lineno,
                "source_status": "python_typed_model_structure_observed",
            }
            interface["interface_digest"] = _digest({"path": path, **interface})
            result["interfaces"].append(interface)
    return result

def _json_interfaces(path: str, source: str) -> list[dict[str, Any]]:
    try:
        root = json.loads(source)
    except (json.JSONDecodeError, TypeError):
        return []
    found = []
    def visit(value: Any, pointer: str = "$") -> None:
        if isinstance(value, dict):
            properties = value.get("properties")
            parameters = value.get("parameters")
            operation_id = value.get("operationId")
            raw_schema_id = value.get("$id")
            schema_id = (
                raw_schema_id.strip()
                if isinstance(raw_schema_id, str)
                and 4 <= len(raw_schema_id.strip()) <= 128
                and SCHEMA_URI_RE.match(raw_schema_id.strip())
                else None
            )
            raw_ref = value.get("$ref")
            ref_match = (
                re.fullmatch(
                    r"https://raw\\.githubusercontent\\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)/([0-9a-f]{40})/([A-Za-z0-9_./-]+)(?:#([A-Za-z0-9_~./-]*))?",
                    raw_ref.strip(),
                )
                if isinstance(raw_ref, str) and len(raw_ref.strip()) <= 512
                else None
            )
            schema_ref = None
            if ref_match and ".." not in ref_match.group(4).split("/"):
                schema_ref = {
                    "uri": raw_ref.strip(),
                    "target_repository": f"{ref_match.group(1)}/{ref_match.group(2)}",
                    "target_revision": ref_match.group(3),
                    "target_path": ref_match.group(4),
                    "fragment": ref_match.group(5) or "",
                }
            if isinstance(properties, dict) or isinstance(parameters, list) or operation_id or schema_id or schema_ref:
                item = {
                    "name": str(value.get("title") or operation_id or schema_id or pointer)[:180],
                    "operation_id": str(operation_id)[:180] if operation_id else None,
                    "schema_id": schema_id,
                    "schema_ref": schema_ref,
                    "property_names": sorted(str(k) for k in properties)[:64] if isinstance(properties, dict) else [],
                    "parameter_names": sorted(str(p.get("name")) for p in (parameters or [])
                                               if isinstance(p, dict) and p.get("name"))[:32],
                    "required": sorted(str(x) for x in value.get("required", [])
                                       if isinstance(x, (str, int)))[:64],
                    "schema_type": value.get("type") if isinstance(value.get("type"), str) else None,
                    "pointer": pointer,
                    "source_status": "json_interface_structure_observed",
                }
                item["interface_digest"] = _digest({"path": path, **item})
                found.append(item)
            for key, child in value.items():
                visit(child, pointer + "/" + str(key).replace("~", "~0").replace("/", "~1"))
        elif isinstance(value, list):
            for index, child in enumerate(value[:200]):
                visit(child, pointer + "/" + str(index))
    visit(root)
    return found[:24]

def _yaml_interfaces(path: str, source: str) -> list[dict[str, Any]]:
    operation_ids = re.findall(r"^\s*operationId\s*:\s*['\"]?([A-Za-z0-9_.:-]+)", source, re.MULTILINE)
    properties = []
    in_properties = False
    for line in source.splitlines():
        if re.match(r"^\s*properties\s*:\s*$", line):
            in_properties = True
            continue
        if in_properties:
            if not line.strip():
                continue
            match = re.match(r"^\s+([A-Za-z_][A-Za-z0-9_-]*)\s*:", line)
            if match and len(properties) < 64:
                properties.append(match.group(1))
            elif not line[0].isspace():
                in_properties = False
    if not operation_ids and not properties:
        return []
    item = {"name": path, "operation_ids": sorted(set(operation_ids))[:24],
            "property_names": sorted(set(properties))[:64],
            "source_status": "shallow_yaml_interface_structure_observed"}
    item["interface_digest"] = _digest({"path": path, **item})
    return [item]

def _yaml_workflow_pins(path: str, source: str) -> list[dict[str, Any]]:
    if not path.lower().startswith(".github/workflows/"):
        return []
    pins: dict[tuple[str, str | None], dict[str, Any]] = {}
    for repo, sha in (
        WORKFLOW_PIN_RE.findall(source)
        + WORKFLOW_FETCH_PIN_RE.findall(source)
        + WORKFLOW_GIT_AT_PIN_RE.findall(source)
    ):
        clean_repo = repo.removesuffix(".git")
        key = (clean_repo, sha.lower())
        pins[key] = {
            "target_repository": clean_repo,
            "pinned_ref": sha.lower(),
            "workflow_path": path,
            "source_status": "static_workflow_pin_observed",
        }
    pinned_repos = {repo for repo, _ in pins}
    for repo_name in sorted(set(WORKFLOW_REPO_RE.findall(source))):
        full_repo = f"Kier73/{repo_name}"
        if full_repo not in pinned_repos:
            pins[(full_repo, None)] = {
                "target_repository": full_repo,
                "pinned_ref": None,
                "workflow_path": path,
                "source_status": "static_workflow_reference_observed",
            }
    return [pins[k] for k in sorted(pins, key=lambda item: (item[0], item[1] or ""))][:24]


def parse_source_artifact(path: str, source: str) -> dict[str, Any]:
    encoded = source.encode("utf-8")
    if len(encoded) > MAX_SOURCE_BYTES:
        raise ValueError("source artifact exceeds the 32 KiB parser limit")
    suffix = path.rsplit(".", 1)[-1].lower() if "." in path else ""
    result = {"path": path, "byte_size": len(encoded),
              "content_sha256": hashlib.sha256(encoded).hexdigest(),
              "parser": PARSER, "operations": [], "interfaces": [],
              "test_evidence": [], "invariants": [], "schema_ids": [],
              "workflow_pins": []}
    if suffix == "py":
        result.update(_python_artifact(path, source))
        result["artifact_kind"] = "python_source"
    elif suffix == "json":
        result["interfaces"] = _json_interfaces(path, source)
        result["schema_ids"] = sorted({
            item["schema_id"] for item in result["interfaces"]
            if isinstance(item.get("schema_id"), str)
        })[:24]
        result["schema_refs"] = sorted(
            {
                json.dumps(item["schema_ref"], sort_keys=True, separators=(",", ":"))
                for item in result["interfaces"]
                if isinstance(item.get("schema_ref"), dict)
            }
        )[:24]
        result["schema_refs"] = [json.loads(item) for item in result["schema_refs"]]
        result["artifact_kind"] = "json_contract"
    elif suffix in {"yaml", "yml"}:
        result["interfaces"] = _yaml_interfaces(path, source)
        result["workflow_pins"] = _yaml_workflow_pins(path, source)
        result["artifact_kind"] = "yaml_contract_shallow"
    else:
        result["artifact_kind"] = "other_static_source"
    result["counts"] = {key: len(result[key]) for key in
                        ("operations", "interfaces", "test_evidence", "invariants")}
    result["artifact_digest"] = _digest(result)
    return result
