"""Bounded, non-executing source evidence extraction."""
from __future__ import annotations
import ast
import hashlib
import json
import re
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
    except Exception:
        return None

def _python_artifact(path: str, source: str) -> dict[str, Any]:
    result = {"operations": [], "interfaces": [], "test_evidence": [], "invariants": []}
    try:
        tree = ast.parse(source, filename=path)
    except (SyntaxError, ValueError, TypeError):
        result["parse_status"] = "syntax_error_or_unsupported"
        return result
    is_test_file = bool(re.search(r"(^|/)(tests?|specs?)(/|$)|(^|/)test_[^/]+\.py$|\.test\.py$", path, re.I))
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
        if is_test_file or node.name.startswith("test_"):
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
            if isinstance(properties, dict) or isinstance(parameters, list) or operation_id:
                item = {
                    "name": str(value.get("title") or operation_id or pointer)[:180],
                    "operation_id": str(operation_id)[:180] if operation_id else None,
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
    operation_ids = re.findall(r"^\s*operationId\s*:\s*['\"]?([A-Za-z0-9_.:-]+)", source, re.M)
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

def parse_source_artifact(path: str, source: str) -> dict[str, Any]:
    encoded = source.encode("utf-8")
    if len(encoded) > MAX_SOURCE_BYTES:
        raise ValueError("source artifact exceeds the 32 KiB parser limit")
    suffix = path.rsplit(".", 1)[-1].lower() if "." in path else ""
    result = {"path": path, "byte_size": len(encoded),
              "content_sha256": hashlib.sha256(encoded).hexdigest(),
              "parser": PARSER, "operations": [], "interfaces": [],
              "test_evidence": [], "invariants": []}
    if suffix == "py":
        result.update(_python_artifact(path, source))
        result["artifact_kind"] = "python_source"
    elif suffix == "json":
        result["interfaces"] = _json_interfaces(path, source)
        result["artifact_kind"] = "json_contract"
    elif suffix in {"yaml", "yml"}:
        result["interfaces"] = _yaml_interfaces(path, source)
        result["artifact_kind"] = "yaml_contract_shallow"
    else:
        result["artifact_kind"] = "other_static_source"
    result["counts"] = {key: len(result[key]) for key in
                        ("operations", "interfaces", "test_evidence", "invariants")}
    result["artifact_digest"] = _digest(result)
    return result
