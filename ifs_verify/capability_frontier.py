"""Deterministic discovery of unrealized capability statements in repository trees."""
from __future__ import annotations
import argparse, ast, hashlib, json, os, re, subprocess
from pathlib import Path
from typing import Any

SCHEMA = "vl.capability-frontier-snapshot.v1"
RECORD_SCHEMA = "vl.capability-frontier-item.v1"
MAX_FILE_BYTES = 2_000_000
MAX_FILES_PER_REPOSITORY = 5_000
SKIP_PARTS = {".git", ".venv", "venv", "__pycache__", "node_modules", "dist", "build", "target", "vendor", ".cache", ".tox", ".ruff_cache", ".pytest_cache"}
TEXT_SUFFIXES = {".md", ".mdx", ".rst", ".txt", ".py", ".pyi", ".lean", ".toml", ".yml", ".yaml", ".rs", ".c", ".h", ".cc", ".cpp", ".hpp", ".js", ".jsx", ".ts", ".tsx", ".go", ".java", ".sh", ".bash", ".wgsl", ".v", ".sv", ".proto", ".json"}
MARKERS = (
    ("not_yet", re.compile(r"\bnot\s+yet\b|\bdoes\s+not\s+yet\b|\bdo\s+not\s+yet\b", re.I)),
    ("not_implemented", re.compile(r"\bnot\s+implemented\b|\bnot\s+yet\s+implemented\b|\bimplementation\s+(?:is\s+)?(?:missing|absent|pending)\b", re.I)),
    ("future_work", re.compile(r"\bfuture\s+work\b|\bplanned\s+(?:capability|support|work|adapter|phase)\b|\bnext\s+(?:milestone|experiment)\b", re.I)),
    ("unsupported", re.compile(r"\bnot\s+supported\b|\bunsupported\s+(?:by|in|on|under|for)\s+(?:the\s+)?(?:current|implemented|runtime|profile|envelope|host|backend|platform|scope)\b|\boutside\s+(?:the\s+)?(?:current|implemented)\s+scope\b|\bonly\s+supports\b|\blimited\s+to\b|\brestricted\s+to\b|\bcurrently\s+supports\b", re.I)),
    ("not_verified", re.compile(r"\bnot\s+independently\s+verified\b|\bnot\s+yet\s+verified\b|\bunverified\b", re.I)),
    ("dependency", re.compile(r"\b(?:missing|unresolved|unavailable)\s+dependenc(?:y|ies)\b|\bdependenc(?:y|ies)\s+(?:is|are)\s+(?:missing|unresolved|unavailable)\b|\bblocked\s+by\s+(?:(?:the|their|an?|a)\s+)?(?:unmerged|missing|unavailable|unimplemented|unbuilt|unresolved)\b|\bawaiting\s+(?:an?\s+)?(?:dependency|adapter|provider|implementation|external\s+service)\b|\bdepends\s+on\s+(?:an?\s+)?(?:external|missing|unavailable|unimplemented|unbuilt)\b|\brequires\s+(?:an?\s+)?(?:external|missing|unavailable|unimplemented|unbuilt|adapter|integration|implementation|provider)\b", re.I)),
    ("todo", re.compile(r"(?<![A-Za-z0-9_])(?:TODO|FIXME|XXX)(?![A-Za-z0-9_])")),
    ("placeholder", re.compile(r"\bplaceholder\b|\bstub(?:bed)?\b", re.I)),
    ("remaining", re.compile(r"\bremaining\s+(?:work|tasks?|gaps?|milestones?)\b|\bnext\s+(?:step|milestone|experiment)\b", re.I)),
)

def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

def canonical_digest(value: Any) -> str:
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8"))

def classify(text: str, suffix: str) -> tuple[str, list[str]]:
    low = text.lower()
    markers = [name for name, pattern in MARKERS if pattern.search(text)]
    if any(x in low for x in ("not yet implemented", "not implemented", "implementation is missing", "implementation missing")):
        stage = "N0"
    elif any(x in low for x in ("not yet connected", "not wired", "not integrated", "not connected")):
        stage = "N2"
    elif any(x in low for x in ("not independently verified", "not yet verified", "unverified", "verification remains")):
        stage = "N3"
    elif any(x in low for x in ("only supports", "limited to", "restricted to", "currently supports")):
        stage = "N4"
    elif "dependency" in markers:
        stage = "N5"
    elif any(x in low for x in ("planned", "future work", "next milestone", "next experiment")):
        stage = "N1"
    else:
        stage = "N0" if suffix in {".py", ".pyi", ".lean"} and "todo" in markers else "N1"
    return stage, markers

def _files(root: Path):
    count = 0
    root_resolved = root.resolve()
    for current, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(
            name for name in dirnames
            if name not in SKIP_PARTS and not (Path(current) / name).is_symlink()
        )
        for name in sorted(filenames):
            if count >= MAX_FILES_PER_REPOSITORY:
                return
            path = Path(current) / name
            if path.suffix.lower() not in TEXT_SUFFIXES or path.is_symlink():
                continue
            try:
                path.resolve().relative_to(root_resolved)
                if path.stat().st_size > MAX_FILE_BYTES:
                    continue
            except (OSError, ValueError):
                continue
            count += 1
            yield path

def _callables(source: str, suffix: str) -> list[str]:
    if suffix in {".py", ".pyi"}:
        try:
            tree = ast.parse(source)
        except SyntaxError:
            return []
        return sorted({n.name for n in ast.walk(tree)
                       if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                       and not n.name.startswith("_")})
    patterns = {
        ".rs": r"\bfn\s+([A-Za-z_]\w*)\s*\(",
        ".c": r"^\s*[\w:*&<>\[\]]+\s+([A-Za-z_]\w*)\s*\([^;{}]*\)\s*\{",
        ".h": r"^\s*[\w:*&<>\[\]]+\s+([A-Za-z_]\w*)\s*\([^;{}]*\)\s*;",
        ".cc": r"^\s*[\w:*&<>\[\]]+\s+([A-Za-z_]\w*)\s*\([^;{}]*\)\s*\{",
        ".cpp": r"^\s*[\w:*&<>\[\]]+\s+([A-Za-z_]\w*)\s*\([^;{}]*\)\s*\{",
        ".hpp": r"^\s*[\w:*&<>\[\]]+\s+([A-Za-z_]\w*)\s*\([^;{}]*\)\s*(?:;|\{)",
        ".js": r"\bfunction\s+([A-Za-z_$][\w$]*)\s*\(|\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?(?:\([^)]*\)|[A-Za-z_$]\w*)\s*=>",
        ".jsx": r"\bfunction\s+([A-Za-z_$][\w$]*)\s*\(|\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?(?:\([^)]*\)|[A-Za-z_$]\w*)\s*=>",
        ".ts": r"\bfunction\s+([A-Za-z_$][\w$]*)\s*\(|\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?(?:\([^)]*\)|[A-Za-z_$]\w*)\s*=>",
        ".tsx": r"\bfunction\s+([A-Za-z_$][\w$]*)\s*\(|\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?(?:\([^)]*\)|[A-Za-z_$]\w*)\s*=>",
        ".go": r"\bfunc\s+(?:\([^)]*\)\s*)?([A-Za-z_]\w*)\s*\(",
        ".java": r"^\s*(?:public|protected|private|static|final|synchronized|native|abstract|\w+)*\s+[\w<>\[\]]+\s+([A-Za-z_]\w*)\s*\(",
        ".sh": r"^\s*(?:function\s+)?([A-Za-z_]\w*)\s*\(\s*\)\s*\{",
        ".bash": r"^\s*(?:function\s+)?([A-Za-z_]\w*)\s*\(\s*\)\s*\{",
        ".wgsl": r"\bfn\s+([A-Za-z_]\w*)\s*\(",
        ".v": r"\bfunction\s+(?:\[[^]]+\]\s*)?([A-Za-z_]\w*)",
        ".sv": r"\bfunction\s+(?:\[[^]]+\]\s*)?([A-Za-z_]\w*)",
    }
    pattern = patterns.get(suffix)
    if not pattern:
        return []
    names = set()
    for match in re.finditer(pattern, source, re.MULTILINE):
        names.update(group for group in match.groups() if group)
    return sorted(name for name in names if not name.startswith("_"))

def _enclosing_callables(source: str, suffix: str) -> dict[int, list[str]]:
    """Map source lines to their lexical Python class/function scopes."""
    if suffix not in {".py", ".pyi"}:
        return {}
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return {}
    ranges: list[tuple[int, int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            start = min([node.lineno, *(d.lineno for d in node.decorator_list)])
            end = getattr(node, "end_lineno", node.lineno)
            ranges.append((start, end, node.name))
    result: dict[int, list[str]] = {}
    for line in range(1, len(source.splitlines()) + 1):
        result[line] = [name for start, end, name in sorted(ranges, key=lambda item: (item[0], -item[1], item[2]))
                        if start <= line <= end]
    return result


def _repository_revision(root: Path) -> str | None:
    try:
        result = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "HEAD"],
            check=True, capture_output=True, text=True, timeout=5,
        )
        value = result.stdout.strip()
        return value if re.fullmatch(r"[0-9a-f]{40,64}", value) else None
    except (OSError, subprocess.SubprocessError):
        return None

def scan_repository(repository: str, root: Path) -> list[dict[str, Any]]:
    if not root.is_dir():
        raise ValueError(f"repository root does not exist: {root}")
    findings = []
    repository_revision = _repository_revision(root)
    for path in _files(root):
        try:
            raw = path.read_bytes()
            source = raw.decode("utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if not any(pattern.search(source) for _, pattern in MARKERS):
            continue
        rel = path.resolve().relative_to(root.resolve()).as_posix()
        if repository == "Kier73/In-Formation-Space" and rel in {
            "ifs_verify/capability_frontier.py",
            "ifs_verify/test_capability_frontier.py",
            "ifs_verify/capability_contract_adapter.py",
            "ifs_verify/test_capability_contract_adapter.py",
        }:
            continue
        if repository == "Kier73/temp" and rel == "tests/test_capability_frontier.py":
            continue
        digest = sha256(raw)
        names = _callables(source, path.suffix.lower())
        line_scopes = _enclosing_callables(source, path.suffix.lower())
        per_file = 0
        for number, line in enumerate(source.splitlines(), 1):
            if not line.strip():
                continue
            stage, markers = classify(line, path.suffix.lower())
            if not markers:
                continue
            excerpt = line.strip()[:1200]
            enclosing = line_scopes.get(number, [])
            identity = {"repository": repository, "repository_revision": repository_revision, "path": rel,
                        "line": number, "source_sha256": digest, "excerpt": excerpt,
                        "enclosing_callables": enclosing}
            item = {"schema": RECORD_SCHEMA, **identity, "stage": stage, "markers": markers,
                    "file_callables": names[:80], "item_id": canonical_digest(identity)}
            findings.append(item)
            per_file += 1
            if per_file >= 200:
                break
    return findings

def build_snapshot(roots: list[tuple[str, Path]], source_revision: str | None = None) -> dict[str, Any]:
    findings, failures = [], []
    for repository, root in roots:
        try:
            findings.extend(scan_repository(repository, root))
        except (OSError, ValueError) as error:
            failures.append({"repository": repository, "reason": str(error)})
    findings.sort(key=lambda x: (x["repository"], x["path"], x["line"], x["item_id"]))
    counts = {stage: sum(1 for item in findings if item["stage"] == stage) for stage in ("N0","N1","N2","N3","N4","N5")}
    snapshot = {"schema": SCHEMA, "source_revision": source_revision, "repositories_requested": len(roots),
                "repositories_scanned": len(roots)-len(failures), "failures": failures,
                "item_count": len(findings), "stage_counts": counts, "items": findings}
    snapshot["snapshot_sha256"] = canonical_digest(snapshot)
    return snapshot

def render_markdown(snapshot: dict[str, Any]) -> str:
    lines = ["# Capability Frontier Snapshot", "", f"- Schema: {snapshot['schema']}",
             f"- Source revision: {snapshot.get('source_revision') or 'not supplied'}",
             f"- Repositories scanned: {snapshot['repositories_scanned']}/{snapshot['repositories_requested']}",
             f"- Findings: {snapshot['item_count']}", f"- Snapshot SHA-256: {snapshot['snapshot_sha256']}", "",
             "## Stage counts", "", "| Stage | Findings | Interpretation |", "|---|---:|---|",
             f"| N0 | {snapshot['stage_counts']['N0']} | Concept or explicit implementation gap |",
             f"| N1 | {snapshot['stage_counts']['N1']} | Contract or plan awaiting realization |",
             f"| N2 | {snapshot['stage_counts']['N2']} | Implementation not connected |",
             f"| N3 | {snapshot['stage_counts']['N3']} | Integration or independent qualification gap |",
             f"| N4 | {snapshot['stage_counts']['N4']} | Narrowly supported capability |",
             f"| N5 | {snapshot['stage_counts']['N5']} | Named dependency or blocker |", "", "## Findings", ""]
    for item in snapshot["items"]:
        lines.extend([f"### {item['item_id'][:16]} — {item['stage']} — {item['repository']}", "",
                      f"- Source: {item['path']}:{item['line']}",
                      f"- Source SHA-256: {item['source_sha256']}",
                      f"- Markers: {', '.join(item['markers'])}",
                      f"- Enclosing callables: {', '.join(item.get('enclosing_callables', [])) if item.get('enclosing_callables') else 'module/document scope'}",
                      f"- Nearby callables: {', '.join(item['file_callables']) if item['file_callables'] else 'none detected'}",
                      f"- Evidence: {item['excerpt']}", ""])
    if snapshot["failures"]:
        lines.extend(["## Scan failures", ""])
        lines.extend(f"- {x['repository']}: {x['reason']}" for x in snapshot["failures"])
    lines.extend(["", "## Promotion boundary", "",
                  "Discovery evidence only: this scan does not prove capability absence or implementation correctness.",
                  "Promotion requires source review, implementation binding, and independent tests.", ""])
    return "\n".join(lines)

def parse_root(value: str) -> tuple[str, Path]:
    if "=" not in value:
        raise argparse.ArgumentTypeError("repository root must be OWNER/REPO=PATH")
    repo, path = value.split("=", 1)
    if not repo.strip() or not path.strip():
        raise argparse.ArgumentTypeError("repository root must be OWNER/REPO=PATH")
    return repo.strip(), Path(path).expanduser()

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", action="append", type=parse_root, required=True)
    parser.add_argument("--source-revision", default=None)
    parser.add_argument("--json-output", type=Path, required=True)
    parser.add_argument("--markdown-output", type=Path, required=True)
    args = parser.parse_args(argv)
    snapshot = build_snapshot(args.repo_root, args.source_revision)
    args.json_output.parent.mkdir(parents=True, exist_ok=True)
    args.markdown_output.parent.mkdir(parents=True, exist_ok=True)
    args.json_output.write_text(json.dumps(snapshot, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    args.markdown_output.write_text(render_markdown(snapshot), encoding="utf-8")
    print(json.dumps({"schema": snapshot["schema"], "item_count": snapshot["item_count"],
                      "stage_counts": snapshot["stage_counts"], "failures": len(snapshot["failures"]),
                      "snapshot_sha256": snapshot["snapshot_sha256"]}, sort_keys=True))
    return 0 if not snapshot["failures"] else 2

if __name__ == "__main__":
    raise SystemExit(main())
