#!/usr/bin/env python3
"""Hourly, provenance-preserving exchange across the Kier73 research repositories.

The first adapter is deliberately read-only: it observes repository metadata,
recent commits and Actions run summaries, then publishes every directed peer
message. It does not clone, execute, modify, or merge peer code.
"""
from __future__ import annotations

import argparse
import base64
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlparse
import xml.etree.ElementTree as ET
from urllib.request import Request, urlopen

from contracts import MAX_SOURCE_BYTES, parse_source_artifact

SCHEMA = "kier73.repository-exchange/0.3"
API = "https://api.github.com"
USER_AGENT = "Kier73-Repository-Exchange/0.2"
ARXIV_API = "https://export.arxiv.org/api/query"
ARXIV_ENDPOINTS = (ARXIV_API, "https://arxiv.org/api/query")
ARXIV_QUERY = "cat:cs.AI OR cat:cs.CL OR cat:cs.LG OR cat:cs.SE OR cat:cs.DC OR cat:math.CO OR cat:math.CT OR cat:math.LO"
ARXIV_MAX_BYTES = 2_000_000
CAPABILITY_RELEASE_REPOSITORY = "Kier73/Intelligent-Emulation"
CAPABILITY_RELEASE_TAG_PREFIX = "temp-anf-capability-"
CAPABILITY_RECEIPT_SCHEMA = "kier73.cross-repo-capability-receipt.v1"
CAPABILITY_PUBLICATION_SCHEMA = "kier73.capability-publication.v1"
CAPABILITY_RECEIPT_MAX_BYTES = 128_000
CAPABILITY_ASSET_HOSTS = {"github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"}
STOPWORDS = set("""
a about above after again against all also an and any are around as at
because been before being below between both build builds by can code commit
commits could data did do does doing down during each every few for from
further had has have having he her here hers herself him himself his how i
if in into is it its itself just license licensed many may me more most my
myself neither new no nor not of off on once only or other our ours ourselves
out over own per project projects repository repositories same she should
since so some such than that the their theirs them themselves then there
these they this those through to too under until up upon us very via was we
were what when where which while who whom why will with within without would
you your yours yourself yourselves
actions actual all-to-all artifact artifacts build builds ci code codebase
commit commits documentation docs file files gcc github github.com https
implementation implementation-stage kier73 layer? linux macos markdown
readme source sources test tests text workflow workflows windows www
""".split())
STRUCTURAL_PARSER = "readme-typed-claims-v1"
SOURCE_TREE_MAX_BYTES = 4_000_000
SOURCE_FILES_PER_REPOSITORY = 18
SOURCE_TOTAL_BYTES_PER_REPOSITORY = 320_000
SOURCE_CATEGORY_LIMITS = {0: 8, 1: 3, 2: 4, 3: 3}
SOURCE_TEST_PATHS_PER_REPOSITORY = 256
SOURCE_ALLOWED_EXTENSIONS = {".py", ".json", ".yaml", ".yml"}
CONTRACT_MODULE_HINTS = (
    "adapter", "bridge", "contract", "epistemic", "external", "genome",
    "interface", "kernel", "manifest", "model", "protocol", "schema",
    "source", "synthesis", "writable", "writes",
)
PRIMARY_WORKFLOW_NAMES = (
    "tests.yml", "ci.yml", "organism_loop.yml", "repo-exchange-hourly.yml",
    "intelligent-emulation-tests.yml", "live-filevisor-source-probe.yml",
    "gtn-model-director.yml", "internet-006-native-dag.yml",
)
CLAIM_PATTERNS = {
    "operation": re.compile(r"\b(implements?|provides?|supports?|enables?|performs?|executes?|computes?|transforms?|parses?|observes?|routes?|generates?|interprets?|emulates?|constructs?|builds?|compares?|predicts?|encodes?|decodes?)\b", re.I),
    "invariant": re.compile(r"\b(invariant|preserves?|guarantees?|must|always|never|deterministic|reversible|idempotent|bounded|monotonic|consistent|constraint)\b", re.I),
    "interface": re.compile(r"\b(api|interface|protocol|input|output|schema|endpoint|cli|command|format|adapter|connector|message|exchange|transport|contract)\b", re.I),
    "evidence": re.compile(r"\b(test|tests|tested|proof|proved|verified|verification|validation|validated|benchmark|measured|experiment|evidence|assertion)\b", re.I),
}

def extract_structural_profile(readme_text: str, readme_sha256: str | None) -> dict[str, Any]:
    """Extract typed, explicitly unverified claims with README line provenance."""
    claims: dict[str, list[dict[str, Any]]] = {kind: [] for kind in CLAIM_PATTERNS}
    heading = ""
    for line_number, raw in enumerate(readme_text[:12000].splitlines(), start=1):
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            heading = line.lstrip("#").strip()[:160]
            continue
        if line.startswith("|") or line.startswith("```") or line.startswith("!["):
            continue
        clean = re.sub(r"^\s*(?:[-*+]\s+|\d+[.)]\s+)", "", line)
        clean = re.sub(r"\[([^]]+)\]\([^)]+\)", r"\1", clean)
        clean = re.sub(r"`([^`]*)`", r"\1", clean)
        clean = re.sub(r"https?://\S+", "", clean)
        clean = " ".join(clean.split())[:420]
        if len(clean) < 24:
            continue
        for kind, pattern in CLAIM_PATTERNS.items():
            if pattern.search(clean) and len(claims[kind]) < 12:
                terms = extract_terms(clean, limit=24)
                claim = {"kind": kind, "text": clean, "heading": heading,
                         "source": "README.md", "line": line_number,
                         "terms": [item["term"] for item in terms],
                         "interpretation_status": "textual_claim_unverified"}
                claim["claim_digest"] = digest(claim)
                claims[kind].append(claim)
    profile = {"parser": STRUCTURAL_PARSER, "source": "README.md",
               "source_sha256": readme_sha256, "claims": claims,
               "claim_counts": {kind: len(items) for kind, items in claims.items()},
               "interpretation_status": "textual_claims_unverified"}
    profile["profile_digest"] = digest(profile)
    return profile

def structural_relations(source: dict[str, Any], target: dict[str, Any], limit: int = 12) -> list[dict[str, Any]]:
    """Propose typed cross-repository relation candidates from sourced claims."""
    source_profile = source.get("structural_profile") or {}
    target_profile = target.get("structural_profile") or {}
    if source.get("status") != "observed" or target.get("status") != "observed":
        return []
    rules = [("interface_to_operation_candidate", "interface", "operation"),
             ("operation_to_invariant_candidate", "operation", "invariant"),
             ("evidence_for_operation_candidate", "evidence", "operation")]
    candidates = []
    for relation, source_kind, target_kind in rules:
        for left in source_profile.get("claims", {}).get(source_kind, []):
            left_terms = set(left.get("terms", []))
            for right in target_profile.get("claims", {}).get(target_kind, []):
                shared = sorted(left_terms & set(right.get("terms", [])))
                if len(shared) < 2:
                    continue
                union = left_terms | set(right.get("terms", []))
                candidates.append({"relation": relation, "source": source["repository"],
                    "target": target["repository"], "source_claim_digest": left["claim_digest"],
                    "target_claim_digest": right["claim_digest"], "shared_terms": shared[:12],
                    "overlap_count": len(shared),
                    "jaccard_similarity": round(len(shared) / len(union), 6) if union else 0.0,
                    "interpretation_status": "structural_lexical_candidate_only"})
    candidates.sort(key=lambda item: (-item["overlap_count"], item["relation"],
                                      item["source_claim_digest"], item["target_claim_digest"]))
    return candidates[:limit]
REPOSITORIES = [
    "Kier73/The-Virtual-Layer",
    "Kier73/E-CPU",
    "Kier73/R-CPU",
    "Kier73/VL-K",
    "Kier73/VL-I",
    "Kier73/VL-64",
    "Kier73/Virtual-Ground-Interpreter",
    "Kier73/vDNA-Lang",
    "Kier73/VLD-Genomic-Algebra",
    "Kier73/Virtual-Layer-Observer",
    "Kier73/V.I.P",
    "Kier73/FileVisor",
    "Kier73/Structural-Vision",
    "Kier73/Algosolve",
    "Kier73/I_Star",
    "Kier73/S.A.V.C.E",
    "Kier73/In-Formation-Space",
    "Kier73/Navigable-Compute",
    "Kier73/Virtual-Layer-Dynamics",
    "Kier73/P-NP",
    "Kier73/VL-Math",
    "Kier73/temp",
    "Kier73/Intelligent-Emulation",
    "Kier73/Agent-Improv",
    "Kier73/formal-papers",
    "Kier73/math",
    "Kier73/formal-math",
    "Kier73/rea",
]

# Roles describe resource types; they do not certify claims or capabilities.
REPOSITORY_ROLES = {
    "Kier73/math": "mathematical_research_corpus",
    "Kier73/formal-math": "formalized_mathematics",
    "Kier73/formal-papers": "formalized_papers_and_shared_library",
    "Kier73/rea": "software_reverse_engineering_capability",
}


class ExchangeError(RuntimeError):
    pass


def canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")


def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()


def api_get(path: str, token: str | None, *, attempts: int = 3, max_bytes: int = 4_000_000) -> Any:
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": USER_AGENT,
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    url = API + path
    for attempt in range(attempts):
        request = Request(url, headers=headers)
        try:
            with urlopen(request, timeout=25) as response:
                payload = response.read(max_bytes + 1)
                if len(payload) > max_bytes:
                    raise ExchangeError(f"GitHub API response exceeded {max_bytes} bytes for {path}")
                return json.loads(payload.decode("utf-8"))
        except HTTPError as error:
            if error.code in (403, 429) and attempt + 1 < attempts:
                retry = error.headers.get("Retry-After")
                delay = min(int(retry), 30) if retry and retry.isdigit() else 2 ** attempt
                time.sleep(delay)
                continue
            raise ExchangeError(f"GitHub API {error.code} for {path}") from error
        except (URLError, TimeoutError, json.JSONDecodeError) as error:
            if attempt + 1 < attempts:
                time.sleep(2 ** attempt)
                continue
            raise ExchangeError(f"GitHub API request failed for {path}: {type(error).__name__}") from error
    raise ExchangeError(f"GitHub API retries exhausted for {path}")


def tokenize(text: str) -> list[str]:
    # Strip presentation and transport boilerplate before extracting concepts.
    text = re.sub(r"```.*?```", " ", text, flags=re.DOTALL)
    text = re.sub(r"`[^`]*`", " ", text)
    text = re.sub(r"!\[[^\]]*\]\([^)]+\)", " ", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r" \1 ", text)
    text = re.sub(r"https?://\S+|www\.\S+", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\\[A-Za-z]+", " ", text)
    text = re.sub(r"^\s*\|.*$", " ", text, flags=re.MULTILINE)
    words = re.findall(r"[a-z][a-z0-9_+-]{2,}", text.lower())
    return [word for word in words if word not in STOPWORDS and not word.isdigit()]


def extract_terms(text: str, limit: int = 48) -> list[dict[str, Any]]:
    counts = Counter(tokenize(text))
    return [{"term": term, "count": count}
            for term, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:limit]]



def _source_path_priority(path: str, package_dirs: set[str] | None = None) -> int | None:
    lower = path.lower()
    parts = lower.split("/")
    filename = parts[-1]
    if any(part in {"node_modules", "vendor", "dist", "build", "coverage", "__pycache__",
                    "fixtures", "exchange-ledger", ".git", "target", "docs"} for part in parts):
        return None
    if any(token in lower for token in (".env", "secret", "credential", "private_key", "lock.")):
        return None
    suffix = "." + lower.rsplit(".", 1)[-1] if "." in lower else ""
    if suffix not in SOURCE_ALLOWED_EXTENSIONS or len(path) > 220:
        return None
    if lower.endswith((".min.js", ".min.css")):
        return None
    if any(part in {"schemas", "schema", "openapi", "api", "contracts"} for part in parts) or filename == "workspace_manifest.json":
        return 1
    if lower.startswith(".github/workflows/"):
        return 3
    if any(part in {"tests", "test", "spec", "specs"} for part in parts) or re.search(r"(^|/)test_[^/]+\.py$", lower):
        return 2
    if suffix == ".py":
        if filename in {"setup.py", "conftest.py"}:
            return None
        if any(part in {"examples", "scripts", "benchmarks"} for part in parts):
            return None
        parent = "/".join(parts[:-1])
        in_package = bool(package_dirs and any(
            parent == pkg or parent.startswith(pkg + "/") for pkg in package_dirs
        ))
        if in_package or any(part in {"src", "lib", "app", "core", "python", "adapters", "verifiers"} for part in parts):
            return 0
    return None


def _source_sort_key(priority: int, path: str) -> tuple[int, int, int, int, str]:
    lower = path.lower()
    parts = lower.split("/")
    filename = parts[-1]
    is_init = 1 if filename == "__init__.py" else 0
    if priority == 3:
        wf_rank = 0 if filename in PRIMARY_WORKFLOW_NAMES else 1
        return (priority, wf_rank, len(parts), 0, path)
    has_hint = 0 if any(hint in filename for hint in CONTRACT_MODULE_HINTS) else 1
    return (priority, is_init, len(parts), has_hint, path)


def fetch_source_artifacts(full_name: str, default_branch: str, token: str | None) -> dict[str, Any]:
    """Fetch a bounded allowlisted sample of public source files without execution."""
    encoded = quote(full_name, safe="/")
    result: dict[str, Any] = {
        "schema": "kier73.source-evidence/0.1", "repository": full_name,
        "status": "not_available", "tree_sha": None, "tree_truncated": False,
        "files": [], "test_paths": [], "parser": "static-source-contracts-v1",
    }
    try:
        tree = api_get(
            f"/repos/{encoded}/git/trees/{quote(default_branch, safe='')}?recursive=1",
            token, max_bytes=SOURCE_TREE_MAX_BYTES,
        )
        result["tree_sha"] = tree.get("sha")
        result["tree_truncated"] = bool(tree.get("truncated"))
        blobs = [item for item in tree.get("tree", []) if item.get("type") == "blob" and item.get("sha")]
        package_dirs = {
            "/".join(item.get("path", "").lower().split("/")[:-1])
            for item in blobs
            if item.get("path", "").lower().endswith("/__init__.py")
        }
        # Preserve bounded test-path evidence from the Git tree independently
        # of which test blobs fit the source-content sampling budget.
        result["test_paths"] = sorted({
            item.get("path", "")
            for item in blobs
            if _source_path_priority(item.get("path", ""), package_dirs=package_dirs) == 2
            and isinstance(item.get("path"), str)
        })[:SOURCE_TEST_PATHS_PER_REPOSITORY]
        entries = []
        for item in blobs:
            priority = _source_path_priority(item.get("path", ""), package_dirs=package_dirs)
            size = item.get("size")
            if priority is None or not isinstance(size, int) or size <= 0 or size > MAX_SOURCE_BYTES:
                continue
            entries.append((priority, item["path"], item["sha"], size))
        entries.sort(key=lambda item: _source_sort_key(item[0], item[1]))
        chosen = []
        category_counts = Counter()
        total_bytes = 0
        for priority, path, sha, size in entries:
            if len(chosen) >= SOURCE_FILES_PER_REPOSITORY or total_bytes + size > SOURCE_TOTAL_BYTES_PER_REPOSITORY:
                continue
            if category_counts[priority] >= SOURCE_CATEGORY_LIMITS.get(priority, 2):
                continue
            chosen.append((path, sha, size))
            category_counts[priority] += 1
            total_bytes += size
        for path, sha, size in chosen:
            try:
                blob = api_get(f"/repos/{encoded}/git/blobs/{sha}", token,
                               max_bytes=MAX_SOURCE_BYTES * 2)
                if blob.get("encoding") != "base64":
                    continue
                raw = base64.b64decode(blob.get("content", ""), validate=False)
                if len(raw) > MAX_SOURCE_BYTES or b"\x00" in raw:
                    continue
                result["files"].append(parse_source_artifact(path, raw.decode("utf-8", "replace")))
            except (ExchangeError, ValueError, KeyError):
                continue
        result["status"] = "observed"
    except ExchangeError as error:
        result["status"] = "unavailable"
        result["error_class"] = str(error).split(" for ")[0]
    result["file_count"] = len(result["files"])
    result["test_path_count"] = len(result.get("test_paths", []))
    result["operation_count"] = sum(len(item.get("operations", [])) for item in result["files"])
    result["interface_count"] = sum(len(item.get("interfaces", [])) for item in result["files"])
    result["test_evidence_count"] = sum(len(item.get("test_evidence", [])) for item in result["files"])
    result["invariant_count"] = sum(len(item.get("invariants", [])) for item in result["files"])
    result["schema_contract_count"] = len({s for item in result["files"] for s in item.get("schema_ids", [])})
    result["workflow_pin_count"] = sum(len(item.get("workflow_pins", [])) for item in result["files"])
    result["profile_digest"] = digest(result)
    return result


def contract_relations(source: dict[str, Any], target: dict[str, Any], limit: int = 12) -> list[dict[str, Any]]:
    """Match explicit interface fields to static callable parameters across peers."""
    if source.get("status") != "observed" or target.get("status") != "observed":
        return []
    source_profile = source.get("source_artifacts") or {}
    target_profile = target.get("source_artifacts") or {}
    interfaces = [item for artifact in source_profile.get("files", [])
                  for item in artifact.get("interfaces", [])]
    operations = [item for artifact in target_profile.get("files", [])
                  for item in artifact.get("operations", [])]
    tests = [item for artifact in target_profile.get("files", [])
             for item in artifact.get("test_evidence", [])]
    candidates = []
    for interface in interfaces:
        interface_names = set(interface.get("property_names", [])) | set(interface.get("parameter_names", []))
        operation_ids = {str(value).casefold() for value in
                         ([interface.get("operation_id")] if interface.get("operation_id") else []) +
                         interface.get("operation_ids", [])}
        for operation in operations:
            parameter_names = {item["name"] for item in operation.get("parameters", [])
                               if item.get("name") not in {"self", "cls"}}
            shared = sorted(interface_names & parameter_names)
            exact_name = operation.get("name", "").casefold() in operation_ids
            if len(shared) < 2 and not exact_name:
                continue
            related_tests = [item for item in tests
                             if item.get("test_name", "").casefold() in
                             {("test_" + operation.get("name", "")).casefold(),
                              operation.get("name", "").casefold()}]
            candidate = {
                "relation": "interface_to_callable_candidate",
                "source": source["repository"], "target": target["repository"],
                "interface_digest": interface["interface_digest"],
                "operation_digest": operation["operation_digest"],
                "interface_path": next((artifact["path"] for artifact in source_profile["files"]
                    if interface in artifact.get("interfaces", [])), None),
                "operation_path": next((artifact["path"] for artifact in target_profile["files"]
                    if operation in artifact.get("operations", [])), None),
                "operation_name": operation["name"],
                "matching_parameter_names": shared[:16],
                "exact_operation_id_match": exact_name,
                "related_test_names": [item["test_name"] for item in related_tests[:4]],
                "interpretation_status": "static_contract_candidate_unverified",
            }
            candidate["candidate_digest"] = digest(candidate)
            candidates.append(candidate)

    source_schemas: dict[str, list[str]] = {}
    for artifact in source_profile.get("files", []):
        for schema_id in artifact.get("schema_ids", []):
            source_schemas.setdefault(schema_id, []).append(artifact["path"])
    target_schemas: dict[str, list[str]] = {}
    for artifact in target_profile.get("files", []):
        for schema_id in artifact.get("schema_ids", []):
            target_schemas.setdefault(schema_id, []).append(artifact["path"])
    for shared_schema in sorted(set(source_schemas) & set(target_schemas)):
        candidate = {
            "relation": "schema_contract_match_candidate",
            "source": source["repository"], "target": target["repository"],
            "schema_id": shared_schema,
            "source_paths": sorted(set(source_schemas[shared_schema]))[:4],
            "target_paths": sorted(set(target_schemas[shared_schema]))[:4],
            "interpretation_status": "static_schema_contract_candidate_unverified",
        }
        candidate["candidate_digest"] = digest(candidate)
        candidates.append(candidate)

    # Resolve explicit immutable raw-GitHub schema references to observed peer artifacts.
    target_commits = {
        item.get("sha")
        for item in target.get("recent_commits", target.get("commits", []))
        if isinstance(item, dict) and isinstance(item.get("sha"), str)
    }
    target_paths = {
        artifact.get("path"): artifact
        for artifact in target_profile.get("files", [])
        if isinstance(artifact.get("path"), str)
    }
    for artifact in source_profile.get("files", []):
        for ref in artifact.get("schema_refs", []):
            if not isinstance(ref, dict):
                continue
            if ref.get("target_repository", "").casefold() != target["repository"].casefold():
                continue
            target_path = ref.get("target_path")
            target_artifact = target_paths.get(target_path)
            if target_artifact is None:
                continue
            pinned_ref = ref.get("target_revision")
            if target_commits and pinned_ref not in target_commits:
                continue
            candidate = {
                "relation": "schema_reference_candidate",
                "source": source["repository"],
                "target": target["repository"],
                "source_path": artifact.get("path"),
                "target_path": target_path,
                "target_schema_ids": target_artifact.get("schema_ids", [])[:8],
                "target_revision": pinned_ref,
                "target_revision_observed": pinned_ref in target_commits,
                "reference_uri": ref.get("uri"),
                "reference_fragment": ref.get("fragment", ""),
                "interpretation_status": "static_schema_reference_candidate_unverified",
            }
            candidate["candidate_digest"] = digest(candidate)
            candidates.append(candidate)

    target_repo_cf = target["repository"].casefold()
    seen_pins: set[tuple[str, str | None]] = set()
    for artifact in source_profile.get("files", []):
        for pin in artifact.get("workflow_pins", []):
            if pin.get("target_repository", "").casefold() != target_repo_cf:
                continue
            key = (pin.get("workflow_path", ""), pin.get("pinned_ref"))
            if key in seen_pins:
                continue
            seen_pins.add(key)
            candidate = {
                "relation": "workflow_dependency_pin_observed",
                "source": source["repository"], "target": target["repository"],
                "workflow_path": pin.get("workflow_path"),
                "pinned_ref": pin.get("pinned_ref"),
                "interpretation_status": pin.get("source_status", "static_workflow_pin_observed"),
            }
            candidate["candidate_digest"] = digest(candidate)
            candidates.append(candidate)

    candidates.sort(key=lambda item: (
        0 if item["relation"] == "schema_contract_match_candidate"
        else (1 if item["relation"] == "workflow_dependency_pin_observed" else 2),
        -int(item.get("exact_operation_id_match", False)),
        -len(item.get("matching_parameter_names", [])),
        item["candidate_digest"],
    ))
    return candidates[:limit]


def capability_receipt_relations(
    handoffs: list[dict[str, Any]],
    receipts: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Join static handoff candidates to verified historical receipts without erasing revision gaps.

    A receipt is linked only when producer/consumer repositories and schema match.
    Producer commit and consumer operation are compared separately; a historical
    receipt never silently upgrades a newer or different static candidate.
    """
    relations = []
    for handoff in handoffs:
        for receipt in receipts:
            producer = receipt.get("producer") or {}
            consumer = receipt.get("consumer") or {}
            if (
                producer.get("repository") != handoff.get("source")
                or consumer.get("repository") != handoff.get("target")
                or producer.get("schema") != handoff.get("schema_id")
            ):
                continue
            # Compare producer evidence only with the producer's observed
            # revision. pinned_ref is a workflow dependency pin to the
            # consumer repository and must never be compared to producer.commit.
            candidate_source_revision = handoff.get("source_revision")
            candidate_target_revision = handoff.get("target_revision", handoff.get("pinned_ref"))
            commit_matches = (
                isinstance(candidate_source_revision, str)
                and producer.get("commit") == candidate_source_revision
            )
            operation_matches = consumer.get("operation") == handoff.get("target_operation")
            relation = {
                "relation": "capability_receipt_context_candidate",
                "source": handoff["source"],
                "target": handoff["target"],
                "schema_id": handoff["schema_id"],
                "handoff_candidate_digest": handoff.get("candidate_digest"),
                "receipt_tag": receipt.get("tag"),
                "receipt_release_url": receipt.get("release_url"),
                "receipt_sha256": receipt.get("receipt_sha256"),
                "receipt_interpretation_status": receipt.get("interpretation_status"),
                "producer_commit": producer.get("commit"),
                "candidate_source_revision": candidate_source_revision,
                "candidate_target_revision": candidate_target_revision,
                "producer_commit_matches_candidate_source_revision": commit_matches,
                "receipt_consumer_operation": consumer.get("operation"),
                "candidate_target_operation": handoff.get("target_operation"),
                "consumer_operation_matches_candidate": operation_matches,
                "receipt_heldout_passed": (receipt.get("verification") or {}).get("heldout_passed") is True,
                "receipt_independent_execution": (
                    (receipt.get("verification") or {}).get("independent_genome_execution") is True
                ),
                "interpretation_status": (
                    "receipt_identity_matches_candidate_runner_unattested"
                    if commit_matches and operation_matches
                    else "historical_receipt_context_candidate_not_revision_or_operation_equivalent"
                ),
                "limitations": [
                    "Repository-pair and schema agreement establish context, not exact code equivalence.",
                    "The producer commit is compared only with the producer source revision; the workflow pin belongs to the consumer repository.",
                    "A historical producer receipt does not verify a different producer commit.",
                    "A different consumer operation is not covered by the receipt's execution evidence.",
                    "The published receipt does not attest GitHub runner honesty or arbitrary external source truth.",
                ],
            }
            relation["relation_digest"] = digest(relation)
            relations.append(relation)
    relations.sort(key=lambda item: (
        item["source"], item["target"], item["schema_id"],
        item.get("receipt_tag") or "", item.get("handoff_candidate_digest") or "",
    ))
    return relations


def observe_repository(full_name: str, token: str | None) -> dict[str, Any]:
    encoded = quote(full_name, safe="/")
    try:
        metadata = api_get(f"/repos/{encoded}", token)
    except ExchangeError as error:
        return {
            "repository": full_name,
            "repository_role": REPOSITORY_ROLES.get(full_name, "virtual_layer_project"),
            "status": "unavailable",
            "error_class": str(error).split(" for ")[0],
            "observed_at": datetime.now(timezone.utc).isoformat(),
        }

    visibility = metadata.get("visibility", "unknown")
    # Never copy private repository content, commit messages, workflow names,
    # descriptions, or topics into this public exchange ledger.
    if visibility != "public":
        return {
            "repository": full_name,
            "repository_role": REPOSITORY_ROLES.get(full_name, "virtual_layer_project"),
            "visibility": visibility,
            "status": "private_content_withheld" if visibility == "private" else "visibility_unknown_content_withheld",
            "observed_at": datetime.now(timezone.utc).isoformat(),
            "metadata_digest": digest({
                "id": metadata.get("id"),
                "visibility": visibility,
                "default_branch": metadata.get("default_branch"),
            }),
        }

    commits: list[dict[str, Any]] = []
    runs: list[dict[str, Any]] = []
    readme_text = ""
    try:
        raw_commits = api_get(f"/repos/{encoded}/commits?per_page=5", token)
        for item in raw_commits if isinstance(raw_commits, list) else []:
            commit = item.get("commit", {})
            message = (commit.get("message") or "").splitlines()[0][:240]
            commits.append({
                "sha": item.get("sha"),
                "message": message,
                "committed_at": (commit.get("committer") or {}).get("date"),
                "url": item.get("html_url"),
            })
    except ExchangeError as error:
        commits = [{"status": "unavailable", "error_class": str(error).split(" for ")[0]}]
    try:
        run_data = api_get(f"/repos/{encoded}/actions/runs?per_page=8", token)
        for run in run_data.get("workflow_runs", []):
            runs.append({
                "id": run.get("id"),
                "name": run.get("name"),
                "event": run.get("event"),
                "status": run.get("status"),
                "conclusion": run.get("conclusion"),
                "updated_at": run.get("updated_at"),
                "html_url": run.get("html_url"),
            })
    except ExchangeError as error:
        runs = [{"status": "unavailable", "error_class": str(error).split(" for ")[0]}]
    try:
        readme = api_get(f"/repos/{encoded}/readme", token)
        if readme.get("encoding") == "base64":
            readme_text = base64.b64decode(readme.get("content", "")).decode("utf-8", "replace")
    except ExchangeError:
        pass

    description = metadata.get("description") or ""
    topics = metadata.get("topics") or []
    material = "\n".join([
        metadata.get("name") or "",
        description,
        " ".join(topics),
        readme_text[:12000],
        " ".join(item.get("message", "") for item in commits),
    ])
    source_artifacts = fetch_source_artifacts(full_name, metadata.get("default_branch") or "main", token)
    core = {
        "repository": full_name,
        "repository_role": REPOSITORY_ROLES.get(full_name, "virtual_layer_project"),
        "upstream_repository": ((metadata.get("parent") or {}).get("full_name")
                               or (metadata.get("source") or {}).get("full_name")
                               or full_name),
        "is_fork": bool(metadata.get("fork")),
        "license_spdx_id": (metadata.get("license") or {}).get("spdx_id"),
        "visibility": "public",
        "status": "observed",
        "default_branch": metadata.get("default_branch"),
        "description": description[:500],
        "topics": topics[:30],
        "recent_commits": commits,
        "recent_workflow_runs": runs,
        "readme_sha256": hashlib.sha256(readme_text.encode("utf-8")).hexdigest() if readme_text else None,
        "readme_excerpt": readme_text[:1200],
        "terms": extract_terms(material),
        "structural_profile": extract_structural_profile(readme_text, hashlib.sha256(readme_text.encode("utf-8")).hexdigest() if readme_text else None),
        "source_artifacts": source_artifacts,
        "observed_at": datetime.now(timezone.utc).isoformat(),
    }
    core["observation_digest"] = digest(core)
    return core


def capability_handoff_candidates(
    source: dict[str, Any],
    target: dict[str, Any],
    relations: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Compose static schema, callable, and workflow-pin matches into task candidates."""
    source_name, target_name = source["repository"], target["repository"]
    schemas = [
        item for item in relations
        if item.get("relation") == "schema_contract_match_candidate"
        and item.get("source") == source_name
        and item.get("target") == target_name
    ]
    callables = [
        item for item in relations
        if item.get("relation") == "interface_to_callable_candidate"
        and item.get("source") == source_name
        and item.get("target") == target_name
        and len(item.get("matching_parameter_names", [])) >= 3
        # Private helpers are not stable capability entry points. A matching
        # parameter list is insufficient to promote them into handoff tasks.
        and isinstance(item.get("operation_name"), str)
        and not item["operation_name"].startswith("_")
    ]
    pins = [
        item for item in relations
        if item.get("relation") == "workflow_dependency_pin_observed"
        and item.get("source") == source_name
        and item.get("target") == target_name
        and item.get("pinned_ref")
    ]
    if not schemas or not callables or not pins:
        return []

    def test_paths(observation: dict[str, Any], *signals: str | None) -> list[str]:
        # Match test paths to the actual schema/interface/operation vocabulary,
        # rather than a fixed list of repository-specific words. These are
        # source-path references only; they do not imply that a test passed.
        ignored = {
            "test", "tests", "py", "source", "ground", "schema", "v1", "v2",
            "operation", "interface", "src", "intelligent", "emulation",
        }
        signal_tokens: set[str] = set()
        for signal in signals:
            if isinstance(signal, str):
                signal_tokens.update(
                    token for token in re.findall(r"[a-z0-9]+", signal.lower())
                    if token not in ignored and len(token) > 1
                )
        source_artifacts = observation.get("source_artifacts", {})
        files = source_artifacts.get("files", [])
        paths = set(source_artifacts.get("test_paths", []))
        # Older epochs may not have the tree-level test_paths field. Preserve
        # compatibility by also accepting test files that were actually parsed.
        paths.update(
            item.get("path", "") for item in files
            if isinstance(item.get("path"), str)
            and _source_path_priority(item.get("path", "")) == 2
        )
        ranked: list[tuple[int, str]] = []
        for path in paths:
            if not isinstance(path, str):
                continue
            path_tokens = set(re.findall(r"[a-z0-9]+", path.lower()))
            overlap = signal_tokens & path_tokens
            if overlap:
                ranked.append((-len(overlap), path))
        return [path for _, path in sorted(set(ranked))[:8]]

    candidates = []
    for schema in schemas:
        for interface in callables:
            for pin in pins:
                schema_id = schema["schema_id"]
                source_test_paths = test_paths(
                    source, schema_id, interface.get("interface_path"), source_name,
                )
                target_test_paths = test_paths(
                    target, schema_id, interface.get("operation_name"),
                    interface.get("operation_path"), source_name,
                )
                candidate = {
                    "relation": "capability_handoff_candidate",
                    "source": source_name,
                    "target": target_name,
                    "schema_id": schema_id,
                    "source_interface_path": interface.get("interface_path"),
                    "target_operation": interface.get("operation_name"),
                    "target_operation_path": interface.get("operation_path"),
                    "matching_parameter_names": sorted(
                        set(interface.get("matching_parameter_names", []))
                    ),
                    "workflow_path": pin.get("workflow_path"),
                    # The workflow pin names the target/consumer revision, not
                    # the producer revision. Keep both identities separate.
                    "source_revision": next((
                        item.get("sha") for item in source.get("recent_commits", [])
                        if isinstance(item, dict) and isinstance(item.get("sha"), str)
                    ), None),
                    "target_revision": pin.get("pinned_ref"),
                    "pinned_ref": pin.get("pinned_ref"),  # legacy alias: target_revision
                    "source_test_paths": source_test_paths,
                    "target_test_paths": target_test_paths,
                    "test_path_evidence_status": (
                        "matching_test_paths_observed_static_only"
                        if source_test_paths or target_test_paths
                        else "no_matching_test_paths_observed"
                    ),
                    "interpretation_status": "composed_static_handoff_candidate_unverified",
                    "proposed_validation": [
                        "Confirm the producer's selected payload or model is passed unchanged to the target operation.",
                        "Validate the emitted observation against the shared schema ID.",
                        "Independently recompute source and model fingerprints from pinned evidence.",
                        "Replay the receipt in a second consumer before admitting the capability.",
                    ],
                    "limitations": [
                        "Test path matches are static source references, not evidence that the tests ran or passed.",
                        "This candidate composes static schema, signature, and workflow-pin evidence only.",
                        "It does not prove semantic compatibility, execute peer code, or grant trust.",
                    ],
                }
                candidate["candidate_digest"] = digest(candidate)
                candidates.append(candidate)
    candidates.sort(key=lambda item: (
        item["schema_id"], item.get("source_interface_path") or "",
        item.get("target_operation_path") or "", item.get("pinned_ref") or "",
    ))
    return candidates[:16]


def directed_exchange(source: dict[str, Any], target: dict[str, Any]) -> dict[str, Any]:
    source_terms = {item["term"] for item in source.get("terms", [])}
    target_terms = {item["term"] for item in target.get("terms", [])}
    shared = sorted(source_terms & target_terms)
    union = source_terms | target_terms
    similarity = len(shared) / len(union) if union else 0.0
    if source.get("status") != "observed" or target.get("status") != "observed":
        signal = "insufficient_observation"
    elif len(shared) >= 3:
        signal = "shared_vocabulary_candidate"
    else:
        signal = "no_strong_lexical_signal"
    contracts = contract_relations(source, target)
    handoffs = capability_handoff_candidates(source, target, contracts)
    contracts.extend(handoffs)
    body = {
        "schema": SCHEMA,
        "kind": "directed_peer_exchange",
        "source": source["repository"],
        "recipient": target["repository"],
        "source_role": source.get("repository_role", "virtual_layer_project"),
        "recipient_role": target.get("repository_role", "virtual_layer_project"),
        "source_observation_digest": source.get("observation_digest"),
        "recipient_observation_digest": target.get("observation_digest"),
        "signal": signal,
        "structural_relations": structural_relations(source, target),
        "contract_relations": contracts,
        "capability_handoffs": handoffs,
        "shared_terms": shared[:24],
        "source_distinct_terms": sorted(source_terms - target_terms)[:12],
        "recipient_distinct_terms": sorted(target_terms - source_terms)[:12],
        "jaccard_similarity": round(similarity, 6),
        "interpretation_status": "lexical_candidate_only",
        "limitations": [
            "Lexical overlap is not semantic equivalence or evidence of causal influence.",
            "Distinct vocabulary is not proof of complementary capability.",
            "Private repository content is withheld from this public ledger.",
            "No peer code is executed or modified by this workflow.",
        ],
    }
    body["exchange_digest"] = digest(body)
    return body


def parse_arxiv_atom(payload: bytes, fetched_at: str, *, endpoint: str = ARXIV_API) -> dict[str, Any]:
    """Parse a bounded arXiv Atom response into provenance-carrying records."""
    if len(payload) > ARXIV_MAX_BYTES:
        raise ExchangeError("arXiv response exceeds the 2 MB safety limit")
    upper = payload[:4096].upper()
    if b"<!DOCTYPE" in upper or b"<!ENTITY" in upper:
        raise ExchangeError("arXiv response contains a prohibited XML declaration")
    try:
        root = ET.fromstring(payload)
    except ET.ParseError as error:
        raise ExchangeError("arXiv returned malformed Atom XML") from error
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    items = []
    for entry in root.findall("atom:entry", ns):
        def field(name: str) -> str:
            node = entry.find(f"atom:{name}", ns)
            return " ".join((node.text or "").split()) if node is not None else ""
        identifier, title, abstract = field("id"), field("title"), field("summary")
        if not identifier or not title:
            continue
        authors = [" ".join((node.findtext("atom:name", default="", namespaces=ns)).split())
                   for node in entry.findall("atom:author", ns)]
        links = [node.attrib.get("href") for node in entry.findall("atom:link", ns)
                 if node.attrib.get("rel") == "alternate" and node.attrib.get("href")]
        record = {
            "provider": "arxiv", "identifier": identifier, "title": title[:600],
            "abstract": abstract[:5000], "authors": authors[:12],
            "published": field("published"), "updated": field("updated"),
            "url": links[0] if links else identifier,
            "content_sha256": hashlib.sha256((title + chr(10) + abstract).encode("utf-8")).hexdigest(),
            "terms": extract_terms(title + chr(10) + abstract, limit=80),
        }
        record["source_digest"] = digest(record)
        items.append(record)
    return {"provider": "arxiv", "endpoint": endpoint, "query": ARXIV_QUERY,
            "fetched_at": fetched_at, "status": "observed", "item_count": len(items),
            "items": items, "parser": "atom-stdlib-v1",
            "response_sha256": hashlib.sha256(payload).hexdigest()}


def fetch_external_observations() -> dict[str, Any]:
    """Fetch the bounded arXiv feed, falling back between its two official hosts.

    Network and HTTP availability failures may try the second official endpoint.
    Redirect-policy, content-type, and XML/parser failures remain fail-closed and
    are not reinterpreted as reasons to trust another response.
    """
    params = urlencode({"search_query": ARXIV_QUERY, "start": 0, "max_results": 30,
                        "sortBy": "submittedDate", "sortOrder": "descending"})
    fetched_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    attempts: list[dict[str, Any]] = []
    for endpoint in ARXIV_ENDPOINTS:
        request = Request(endpoint + "?" + params, headers={
            "Accept": "application/atom+xml, application/xml;q=0.9", "User-Agent": USER_AGENT})
        try:
            with urlopen(request, timeout=20) as response:
                final_host = (urlparse(response.geturl()).hostname or "").lower()
                if final_host not in {"export.arxiv.org", "arxiv.org"}:
                    raise ExchangeError("arXiv redirect left the allowlisted host set")
                content_type = response.headers.get_content_type()
                if content_type not in {"application/atom+xml", "application/xml", "text/xml"}:
                    raise ExchangeError(f"arXiv returned unexpected content type {content_type}")
                payload = response.read(ARXIV_MAX_BYTES + 1)
            return parse_arxiv_atom(payload, fetched_at, endpoint=endpoint)
        except HTTPError as error:
            attempts.append({"endpoint": endpoint, "error_class": "HTTPError",
                             "http_status": error.code})
        except (URLError, TimeoutError, OSError) as error:
            attempts.append({"endpoint": endpoint, "error_class": type(error).__name__})
        except ExchangeError as error:
            return {"provider": "arxiv", "endpoint": endpoint, "query": ARXIV_QUERY,
                    "fetched_at": fetched_at, "status": "unavailable", "item_count": 0,
                    "items": [], "error_class": type(error).__name__,
                    "error": str(error), "attempts": attempts,
                    "parser": "atom-stdlib-v1"}
    last = attempts[-1] if attempts else {"error_class": "UnknownError"}
    result = {"provider": "arxiv", "endpoint": last.get("endpoint", ARXIV_API),
              "query": ARXIV_QUERY, "fetched_at": fetched_at, "status": "unavailable",
              "item_count": 0, "items": [], "error_class": last["error_class"],
              "attempts": attempts, "parser": "atom-stdlib-v1"}
    if "http_status" in last:
        result["http_status"] = last["http_status"]
    return result


def _download_capability_release_asset(url: str, tag: str, filename: str) -> bytes:
    """Download one narrowly allowlisted public GitHub release JSON asset."""
    parsed = urlparse(url)
    expected_path = f"/{CAPABILITY_RELEASE_REPOSITORY}/releases/download/{tag}/{filename}"
    if parsed.scheme != "https" or parsed.hostname != "github.com" or parsed.path != expected_path:
        raise ExchangeError("capability release asset URL is outside the allowlisted release path")
    request = Request(url, headers={
        "Accept": "application/octet-stream",
        "User-Agent": USER_AGENT,
    })
    try:
        with urlopen(request, timeout=20) as response:
            final = urlparse(response.geturl())
            if final.scheme != "https" or (final.hostname or "").lower() not in CAPABILITY_ASSET_HOSTS:
                raise ExchangeError("capability release asset redirect left the allowlisted host set")
            content_type = response.headers.get_content_type()
            if content_type not in {"application/octet-stream", "application/json", "text/plain"}:
                raise ExchangeError(f"capability release asset has unexpected content type {content_type}")
            length = response.headers.get("Content-Length")
            if length and length.isdigit() and int(length) > CAPABILITY_RECEIPT_MAX_BYTES:
                raise ExchangeError("capability release asset exceeds the size limit")
            payload = response.read(CAPABILITY_RECEIPT_MAX_BYTES + 1)
            if len(payload) > CAPABILITY_RECEIPT_MAX_BYTES:
                raise ExchangeError("capability release asset exceeds the size limit")
            return payload
    except (HTTPError, URLError, TimeoutError, OSError) as error:
        raise ExchangeError(f"capability release asset download failed: {type(error).__name__}") from error


def verify_capability_release(
    release: dict[str, Any],
    receipt_payload: bytes,
    manifest_payload: bytes,
) -> dict[str, Any]:
    """Verify release asset digests, canonical receipt identity and declared checks."""
    tag = release.get("tag_name")
    if not isinstance(tag, str) or re.fullmatch(
        re.escape(CAPABILITY_RELEASE_TAG_PREFIX) + r"[0-9a-f]{24}", tag
    ) is None:
        raise ExchangeError("capability release tag is not content-addressed")
    if release.get("draft") or release.get("prerelease"):
        raise ExchangeError("draft or prerelease capability releases are not admitted")

    assets = {item.get("name"): item for item in release.get("assets", []) if isinstance(item, dict)}
    receipt_asset = assets.get("capability-receipt.json")
    manifest_asset = assets.get("capability-manifest.json")
    if not isinstance(receipt_asset, dict) or not isinstance(manifest_asset, dict):
        raise ExchangeError("capability release is missing its receipt or manifest asset")

    def check_asset(asset: dict[str, Any], payload: bytes, label: str) -> str:
        expected = asset.get("digest")
        actual = hashlib.sha256(payload).hexdigest()
        if expected != f"sha256:{actual}":
            raise ExchangeError(f"{label} release asset digest mismatch")
        return actual

    receipt_asset_digest = check_asset(receipt_asset, receipt_payload, "receipt")
    manifest_asset_digest = check_asset(manifest_asset, manifest_payload, "manifest")
    try:
        receipt = json.loads(receipt_payload.decode("utf-8"))
        manifest = json.loads(manifest_payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ExchangeError("capability release contains malformed JSON") from error

    if manifest.get("schema") != CAPABILITY_PUBLICATION_SCHEMA or manifest.get("tag") != tag:
        raise ExchangeError("capability publication manifest identity mismatch")
    if manifest.get("receipt_file") != "capability-receipt.json":
        raise ExchangeError("capability publication manifest names an unexpected receipt asset")
    receipt_digest = hashlib.sha256(canonical(receipt)).hexdigest()
    if manifest.get("receipt_sha256") != receipt_digest:
        raise ExchangeError("canonical capability receipt digest mismatch")
    if not isinstance(release.get("html_url"), str) or not release["html_url"].startswith(
        f"https://github.com/{CAPABILITY_RELEASE_REPOSITORY}/releases/tag/{tag}"
    ):
        raise ExchangeError("capability release URL does not match its repository and tag")

    source = receipt.get("source")
    consumer = receipt.get("consumer")
    execution = receipt.get("execution")
    verification = receipt.get("verification")
    producer = manifest.get("producer")
    manifest_consumer = manifest.get("consumer")
    manifest_verification = manifest.get("verification")
    if not all(isinstance(item, dict) for item in (
        source, consumer, execution, verification, producer, manifest_consumer, manifest_verification
    )):
        raise ExchangeError("capability receipt or manifest sections are incomplete")

    if receipt.get("schema") != CAPABILITY_RECEIPT_SCHEMA:
        raise ExchangeError("unsupported capability receipt schema")
    if receipt.get("capability_id") != "tempsynth.boolean_anf_to_intelligent_emulation_genome":
        raise ExchangeError("unexpected capability identity")
    if source.get("repository") != "Kier73/temp" or consumer.get("repository") != CAPABILITY_RELEASE_REPOSITORY:
        raise ExchangeError("capability producer or consumer identity mismatch")
    if consumer.get("operation") != "boolean_evidence_to_genome":
        raise ExchangeError("unexpected capability consumer operation")
    if source.get("revision_strength") != "strong" or execution.get("if_match_on_every_range") is not True:
        raise ExchangeError("source revision precondition evidence is missing")
    if execution.get("committed") is not True or verification.get("heldout_passed") is not True:
        raise ExchangeError("capability execution or held-out verification did not pass")
    if verification.get("independent_genome_execution") is not True:
        raise ExchangeError("independent Genome execution is not recorded")
    if manifest.get("capability_id") != receipt.get("capability_id"):
        raise ExchangeError("manifest capability identity mismatch")
    if producer.get("repository") != source.get("repository") or producer.get("commit") != source.get("commit"):
        raise ExchangeError("manifest producer provenance mismatch")
    if not isinstance(source.get("commit"), str) or re.fullmatch(r"[0-9a-f]{40}", source["commit"]) is None:
        raise ExchangeError("producer commit is not a pinned Git revision")
    if producer.get("evidence_schema") != source.get("schema") or producer.get(
        "source_revision"
    ) != source.get("source_revision"):
        raise ExchangeError("manifest source schema or revision mismatch")
    for field in ("address_fingerprint", "model_fingerprint", "envelope_fingerprint", "payload_sha256"):
        value = source.get(field)
        if not isinstance(value, str) or re.fullmatch(r"[0-9a-f]{64}", value) is None:
            raise ExchangeError(f"source {field} is not a SHA-256 fingerprint")
    if any(producer.get(field) != source.get(field) for field in (
        "address_fingerprint", "model_fingerprint", "envelope_fingerprint"
    )):
        raise ExchangeError("manifest source fingerprint mismatch")
    if manifest_consumer.get("repository") != consumer.get("repository"):
        raise ExchangeError("manifest consumer provenance mismatch")
    if manifest_consumer.get("operation") != consumer.get("operation"):
        raise ExchangeError("manifest consumer operation mismatch")
    if manifest_consumer.get("dimension") != consumer.get("dimension") or manifest_consumer.get(
        "domain_size"
    ) != consumer.get("domain_size"):
        raise ExchangeError("manifest consumer dimensions mismatch")
    if type(consumer.get("dimension")) is not int or consumer["domain_size"] != 1 << consumer["dimension"]:
        raise ExchangeError("consumer domain does not match its bit dimension")
    if manifest_verification.get("heldout_passed") is not True or manifest_verification.get(
        "independent_genome_execution"
    ) is not True:
        raise ExchangeError("manifest verification claims are incomplete")
    if manifest_verification.get("heldout_count") != verification.get("heldout_count") or (
        manifest_verification.get("verified_samples") != execution.get("verified_samples")
    ):
        raise ExchangeError("manifest verification counts mismatch")
    if not isinstance(receipt.get("limitations"), list) or not receipt["limitations"]:
        raise ExchangeError("capability receipt limitations are missing")
    trust_boundary = manifest.get("trust_boundary", "")
    if "not a cryptographic attestation" not in trust_boundary:
        raise ExchangeError("capability publication trust boundary is missing")

    return {
        "provider": "github-release",
        "repository": CAPABILITY_RELEASE_REPOSITORY,
        "tag": tag,
        "release_url": release["html_url"],
        "published_at": release.get("published_at"),
        "capability_id": receipt["capability_id"],
        "receipt_sha256": receipt_digest,
        "receipt_asset_sha256": receipt_asset_digest,
        "manifest_asset_sha256": manifest_asset_digest,
        "producer": {
            "repository": source["repository"],
            "commit": source["commit"],
            "schema": source.get("schema"),
            "source_revision": source.get("source_revision"),
            "address_fingerprint": source.get("address_fingerprint"),
            "model_fingerprint": source.get("model_fingerprint"),
            "envelope_fingerprint": source.get("envelope_fingerprint"),
        },
        "consumer": {
            "repository": consumer["repository"],
            "operation": consumer["operation"],
            "dimension": consumer.get("dimension"),
            "domain_size": consumer.get("domain_size"),
            "genome_system_id": consumer.get("genome_system_id"),
        },
        "verification": {
            "heldout_passed": verification["heldout_passed"],
            "heldout_count": verification.get("heldout_count"),
            "verified_samples": execution.get("verified_samples"),
            "independent_genome_execution": verification["independent_genome_execution"],
        },
        "limitations": list(receipt.get("limitations", [])),
        "interpretation_status": "content_addressed_receipt_verified_runner_unattested",
    }


def fetch_capability_receipts(limit: int = 8) -> dict[str, Any]:
    """Discover and verify public TEMP→Intelligent-Emulation release receipts."""
    fetched_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    try:
        releases = api_get(
            f"/repos/{CAPABILITY_RELEASE_REPOSITORY}/releases?per_page=30",
            None,
            max_bytes=1_000_000,
        )
    except ExchangeError as error:
        return {
            "provider": "github-release",
            "repository": CAPABILITY_RELEASE_REPOSITORY,
            "fetched_at": fetched_at,
            "status": "unavailable",
            "items": [],
            "rejected_count": 0,
            "error_class": str(error).split(" for ")[0],
        }

    items = []
    rejected = []
    candidates = [
        release for release in releases
        if isinstance(release, dict)
        and isinstance(release.get("tag_name"), str)
        and release["tag_name"].startswith(CAPABILITY_RELEASE_TAG_PREFIX)
    ]
    candidates.sort(key=lambda item: item.get("published_at") or "", reverse=True)
    for release in candidates[:limit]:
        tag = release["tag_name"]
        assets = {item.get("name"): item for item in release.get("assets", []) if isinstance(item, dict)}
        try:
            receipt_asset = assets.get("capability-receipt.json")
            manifest_asset = assets.get("capability-manifest.json")
            if not isinstance(receipt_asset, dict) or not isinstance(manifest_asset, dict):
                raise ExchangeError("release is missing capability receipt assets")
            receipt_url = receipt_asset.get("browser_download_url")
            manifest_url = manifest_asset.get("browser_download_url")
            if not isinstance(receipt_url, str) or not isinstance(manifest_url, str):
                raise ExchangeError("release asset download URLs are missing")
            receipt_payload = _download_capability_release_asset(
                receipt_url, tag, "capability-receipt.json"
            )
            manifest_payload = _download_capability_release_asset(
                manifest_url, tag, "capability-manifest.json"
            )
            items.append(verify_capability_release(release, receipt_payload, manifest_payload))
        except (ExchangeError, KeyError, TypeError, ValueError) as error:
            rejected.append({"tag": tag, "error_class": type(error).__name__})
    return {
        "provider": "github-release",
        "repository": CAPABILITY_RELEASE_REPOSITORY,
        "fetched_at": fetched_at,
        "status": "observed" if items else ("rejected" if rejected else "no_verified_receipts"),
        "items": items,
        "item_count": len(items),
        "rejected_count": len(rejected),
        "rejected": rejected[:8],
        "interpretation_status": "content_addressed_receipts_only_runner_unattested",
    }


def rank_external_reading(repository: dict[str, Any], external: dict[str, Any],
                          limit: int = 8) -> list[dict[str, Any]]:
    """Return bounded research leads; overlap is retrieval, not validation."""
    if repository.get("status") != "observed" or external.get("status") != "observed":
        return []
    repo_terms = {item["term"] for item in repository.get("terms", [])}
    ranked = []
    for item in external.get("items", []):
        shared = sorted(repo_terms & {term["term"] for term in item.get("terms", [])})
        if len(shared) < 2:
            continue
        ranked.append({"provider": "arxiv", "identifier": item["identifier"],
            "title": item["title"], "url": item["url"], "published": item["published"],
            "matching_terms": shared[:16], "overlap_count": len(shared),
            "source_digest": item["source_digest"], "interpretation_status": "retrieval_lead_only"})
    ranked.sort(key=lambda item: (-item["overlap_count"], item["identifier"]))
    return ranked[:limit]

def build_exchange(observations: list[dict[str, Any]], generated_at: str,
                   external_sources: dict[str, Any] | None = None,
                   capability_receipts: dict[str, Any] | None = None) -> dict[str, Any]:
    by_name = {item["repository"]: item for item in observations}
    receipt_items = (capability_receipts or {}).get("items", [])
    exchanges = [
        directed_exchange(by_name[source], by_name[target])
        for source in sorted(by_name)
        for target in sorted(by_name)
        if source != target
    ]
    handoffs = [item for exchange in exchanges for item in exchange.get("capability_handoffs", [])]
    receipt_relations = capability_receipt_relations(handoffs, receipt_items)
    for exchange in exchanges:
        exchange["capability_receipt_relations"] = [
            relation for relation in receipt_relations
            if relation["source"] == exchange["source"]
            and relation["target"] == exchange["recipient"]
        ]
        exchange["exchange_digest"] = digest({
            key: value for key, value in exchange.items() if key != "exchange_digest"
        })
    inboxes = {
        target: {
            "schema": SCHEMA,
            "recipient": target,
            "generated_at": generated_at,
            "messages": [message for message in exchanges if message["recipient"] == target],
            "structural_relations": [relation for message in exchanges if message["recipient"] == target for relation in message.get("structural_relations", [])],
            "contract_relations": [relation for message in exchanges if message["recipient"] == target for relation in message.get("contract_relations", [])],
            "capability_handoffs": [relation for message in exchanges if message["recipient"] == target for relation in message.get("capability_handoffs", [])],
            "capability_receipt_relations": [relation for message in exchanges if message["recipient"] == target for relation in message.get("capability_receipt_relations", [])],
            "external_reading": rank_external_reading(by_name[target], external_sources or {}),
            "capability_receipts": receipt_items,
        }
        for target in sorted(by_name)
    }
    summary = {
        "schema": SCHEMA,
        "generated_at": generated_at,
        "peer_count": len(observations),
        "directed_exchange_count": len(exchanges),
        "observed_public_peers": sum(item.get("status") == "observed" for item in observations),
        "withheld_private_or_unknown_peers": sum(item.get("status", "").endswith("withheld") for item in observations),
        "unavailable_peers": sum(item.get("status") == "unavailable" for item in observations),
        "lexical_candidate_count": sum(item["signal"] == "shared_vocabulary_candidate" for item in exchanges),
        "structural_candidate_count": sum(len(item.get("structural_relations", [])) for item in exchanges),
        "typed_claim_count": sum(sum(item.get("structural_profile", {}).get("claim_counts", {}).values()) for item in observations),
        "source_artifact_count": sum(item.get("source_artifacts", {}).get("file_count", 0) for item in observations),
        "source_operation_count": sum(item.get("source_artifacts", {}).get("operation_count", 0) for item in observations),
        "source_interface_count": sum(item.get("source_artifacts", {}).get("interface_count", 0) for item in observations),
        "source_test_evidence_count": sum(item.get("source_artifacts", {}).get("test_evidence_count", 0) for item in observations),
        "source_test_path_count": sum(item.get("source_artifacts", {}).get("test_path_count", 0) for item in observations),
        "source_invariant_count": sum(item.get("source_artifacts", {}).get("invariant_count", 0) for item in observations),
        "source_schema_contract_count": sum(item.get("source_artifacts", {}).get("schema_contract_count", 0) for item in observations),
        "source_workflow_pin_count": sum(item.get("source_artifacts", {}).get("workflow_pin_count", 0) for item in observations),
        "contract_candidate_count": sum(len(item.get("contract_relations", [])) for item in exchanges),
        "schema_reference_candidate_count": sum(
            relation.get("relation") == "schema_reference_candidate"
            for item in exchanges
            for relation in item.get("contract_relations", [])
        ),
        "capability_handoff_candidate_count": sum(len(item.get("capability_handoffs", [])) for item in exchanges),
        "external_source_count": 1 if external_sources and external_sources.get("status") == "observed" else 0,
        "external_item_count": len((external_sources or {}).get("items", [])),
        "capability_receipt_count": len(receipt_items),
        "capability_receipt_relation_count": len(receipt_relations),
        "capability_receipt_relation_exact_match_count": sum(
            relation["interpretation_status"] == "receipt_identity_matches_candidate_runner_unattested"
            for relation in receipt_relations
        ),
        "capability_receipt_relation_historical_count": sum(
            relation["interpretation_status"] == "historical_receipt_context_candidate_not_revision_or_operation_equivalent"
            for relation in receipt_relations
        ),
        "capability_receipt_rejected_count": int((capability_receipts or {}).get("rejected_count", 0)),
        "capability_receipt_status": (capability_receipts or {}).get("status", "not_configured"),
        "external_reading_assignment_count": sum(len(box["external_reading"]) for box in inboxes.values()),
        "claim_boundary": "Typed README claims are textual and unverified; source signatures, schemas, assertions, test names, and pinned schema references are static observations only; contract matches, schema-reference links, and composed capability handoffs are unverified candidates; structural relations are lexical candidates; external paper matches are retrieval leads only. Content-addressed capability receipts verify published artifact digests and declared checks but do not attest runner honesty or external source truth.",
    }
    summary["summary_digest"] = digest(summary)
    return {"summary": summary, "observations": observations, "exchanges": exchanges,
            "inboxes": inboxes, "capability_handoffs": handoffs,
            "capability_receipt_relations": receipt_relations,
            "external_sources": external_sources or {"status": "not_configured", "items": [], "item_count": 0},
            "capability_receipts": capability_receipts or {
                "provider": "github-release", "status": "not_configured", "items": [],
                "item_count": 0, "rejected_count": 0,
            }}


def write_bundle(bundle: dict[str, Any], output: Path) -> None:
    output.mkdir(parents=True, exist_ok=True)
    for name in ("summary", "observations", "exchanges", "capability_handoffs", "capability_receipt_relations", "external_sources", "capability_receipts"):
        (output / f"{name}.json").write_bytes(canonical(bundle[name]) + b"\n")
    inbox_dir = output / "inboxes"
    inbox_dir.mkdir(exist_ok=True)
    for repository, inbox in bundle["inboxes"].items():
        safe_name = repository.replace("/", "__").replace(".", "_")
        (inbox_dir / f"{safe_name}.json").write_bytes(canonical(inbox) + b"\n")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--token-env", default="PEER_GITHUB_TOKEN")
    args = parser.parse_args()
    token = os.environ.get(args.token_env) or None
    generated_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    observations = [observe_repository(name, token) for name in REPOSITORIES]
    external_sources = fetch_external_observations()
    capability_receipts = fetch_capability_receipts()
    bundle = build_exchange(observations, generated_at, external_sources, capability_receipts)
    run_id = os.environ.get("GITHUB_RUN_ID")
    repository = os.environ.get("GITHUB_REPOSITORY")
    server = os.environ.get("GITHUB_SERVER_URL", "https://github.com").rstrip("/")
    bundle["summary"]["execution"] = {
        "provider": "github-actions",
        "repository": repository,
        "workflow": os.environ.get("GITHUB_WORKFLOW"),
        "workflow_ref": os.environ.get("GITHUB_WORKFLOW_REF"),
        "source_commit": os.environ.get("GITHUB_SHA"),
        "run_id": run_id,
        "run_attempt": os.environ.get("GITHUB_RUN_ATTEMPT"),
        "run_url": f"{server}/{repository}/actions/runs/{run_id}" if repository and run_id else None,
    }
    bundle["summary"].pop("summary_digest", None)
    bundle["summary"]["summary_digest"] = digest(bundle["summary"])
    write_bundle(bundle, args.output)
    print(json.dumps(bundle["summary"], sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
