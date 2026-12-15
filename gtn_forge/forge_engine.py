r"""GTN Forge Engine (`gtn_forge.forge_engine`) for In-Formation-Space.

Zero-dependency, strictly zero-float continuous build studio that combines:
  1. E-CPU-style DAG observation (Git blob SHA-1, SHA-256, topological gating)
  2. Structural-Vision-style zero-float byte-window observation & active attention
  3. Optional 3-model Master-Sealed GTN Pack routing (from Kier73/The-Virtual-Layer)
     with deterministic zero-float structural routing fallback when run standalone
  4. Fail-closed AST zero-float + safety audit BEFORE writing/executing forged code
  5. Real `unittest` execution with `-W error::SyntaxWarning`
  6. Canonical Metadata v1 + append-only SHA-256 event-chain ledger verifiable by `ifs_verify`
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from typing import Any, Sequence
import warnings

FORGE_ROOT = Path(__file__).resolve().parent
IFS_ROOT = FORGE_ROOT.parent
PROJECTS_DIR = FORGE_ROOT.joinpath("projects")
DEFAULT_LEDGER_PATH = FORGE_ROOT.joinpath("ledger.json")

ZERO_HASH = "0" * 64
Q16_ONE = 65536
_DELIM_BYTES = frozenset(b"{}[]():;=<>")
_SAFE_SLUG_RE = re.compile(r"^[a-z][a-z0-9_]{1,40}$")
VALID_TEMPLATES = frozenset({"byte_dag_observer", "crypto_chain_auditor", "q16_tensor_kernel"})


class ForgeSecurityError(ValueError):
    """Fail-closed security, AST, or ledger integrity error in GTN Forge."""


# ---------------------------------------------------------------------------
# Canonical Metadata v1 & Event-Chain Helpers (ifs_verify compatible)
# ---------------------------------------------------------------------------
def canonical_json_bytes(obj: Any) -> bytes:
    """Serialize to Canonical Metadata v1 UTF-8 bytes (ASCII, sorted keys, compact, zero floats)."""
    _assert_no_floats(obj)
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")


def _assert_no_floats(obj: Any) -> None:
    if isinstance(obj, float):
        raise ForgeSecurityError("floating-point value forbidden in Canonical Metadata v1")
    if isinstance(obj, dict):
        for k, v in obj.items():
            if not isinstance(k, str):
                raise ForgeSecurityError("non-string key in canonical JSON")
            _assert_no_floats(v)
    elif isinstance(obj, (list, tuple)):
        for item in obj:
            _assert_no_floats(item)


def write_canonical_json(path: Path, obj: Any) -> str:
    """Write Canonical Metadata v1 JSON with single trailing LF and return SHA-256 hex digest."""
    raw = canonical_json_bytes(obj)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw + b"\n")
    return hashlib.sha256(raw).hexdigest()


def git_blob_sha1(data: bytes) -> str:
    header = f"blob {len(data)}\0".encode("ascii")
    return hashlib.sha1(header + data).hexdigest()


def verify_event_history(events: Sequence[dict[str, Any]], expected_head: str | None = None) -> dict[str, Any]:
    prev = ZERO_HASH
    for idx, ev in enumerate(events, 1):
        body = {
            "seq": ev.get("seq"),
            "kind": ev.get("kind"),
            "payload": ev.get("payload"),
            "prev": ev.get("prev"),
        }
        if body["seq"] != idx or body["prev"] != prev:
            raise ForgeSecurityError(f"ledger discontinuity at seq={idx}")
        expected = hashlib.sha256(canonical_json_bytes(body)).hexdigest()
        if ev.get("digest") != expected:
            raise ForgeSecurityError(f"ledger digest mismatch at seq={idx}")
        prev = expected
    if expected_head is not None and prev != expected_head:
        raise ForgeSecurityError("ledger accounting.event_head mismatch")
    return {"ok": True, "event_count": len(events), "event_head": prev}


def append_ledger_event(ledger_path: Path, kind: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Load, verify, append one event, and atomically rewrite `ledger.json` in ifs_verify format."""
    _assert_no_floats(payload)
    if ledger_path.is_file():
        doc = json.loads(ledger_path.read_text(encoding="utf-8"))
        events = list(doc.get("event_history", []))
        expected_head = doc.get("accounting", {}).get("event_head")
        ver = verify_event_history(events, expected_head=expected_head)
        prev = ver["event_head"]
    else:
        events = []
        prev = ZERO_HASH

    body = {
        "seq": len(events) + 1,
        "kind": str(kind),
        "payload": payload,
        "prev": prev,
    }
    digest = hashlib.sha256(canonical_json_bytes(body)).hexdigest()
    events.append({**body, "digest": digest})
    doc_out = {
        "schema": "ifs.gtn-forge-ledger.v1",
        "accounting": {
            "event_count": len(events),
            "event_head": digest,
        },
        "event_history": events,
    }
    write_canonical_json(ledger_path, doc_out)
    return doc_out


# ---------------------------------------------------------------------------
# Pure-Integer Byte Vision & Active Attention (Zero Floats)
# ---------------------------------------------------------------------------
def _log2_q16_ratio(num: int, den: int) -> int:
    if num <= 0 or den <= 0 or num > den:
        raise ForgeSecurityError(f"invalid log2 ratio {num}/{den}")
    if num == den:
        return 0
    int_part = 0
    a, b = den, num
    while a >= (b << 1):
        b <<= 1
        int_part += 1
    frac = 0
    for _ in range(16):
        a = a * a
        b = b * b
        frac <<= 1
        if a >= (b << 1):
            b <<= 1
            frac |= 1
        if b.bit_length() > 64:
            shift = b.bit_length() - 64
            a >>= shift
            b >>= shift
            if b == 0:
                b = 1
    return -((int_part << 16) | frac)


def observe_bytes_zero_float(payload: bytes, window_size: int = 512) -> dict[str, Any]:
    """Structural-Vision-style zero-float windowed byte observation + relational residual attention."""
    if window_size < 1:
        raise ForgeSecurityError("window_size must be >= 1")
    chunks = [payload[i : i + window_size] for i in range(0, len(payload), window_size)] or [b""]
    feat_keys = (
        "entropy_milli_bits",
        "unique_ratio_q16",
        "printable_ratio_q16",
        "structural_delim_q16",
    )
    windows: list[dict[str, Any]] = []
    for idx, chunk in enumerate(chunks):
        n = len(chunk)
        if n == 0:
            feats = {k: 0 for k in feat_keys}
        else:
            counts = [0] * 256
            printable = 0
            delims = 0
            for b in chunk:
                counts[b] += 1
                if (32 <= b <= 126) or b in (9, 10, 13):
                    printable += 1
                if b in _DELIM_BYTES:
                    delims += 1
            ent_q16 = sum(c * (-_log2_q16_ratio(c, n)) for c in counts if c > 0)
            feats = {
                "entropy_milli_bits": (ent_q16 * 1000) // (n * Q16_ONE),
                "unique_ratio_q16": (sum(1 for c in counts if c > 0) * Q16_ONE) // 256,
                "printable_ratio_q16": (printable * Q16_ONE) // n,
                "structural_delim_q16": (delims * Q16_ONE) // n,
            }
        windows.append(
            {
                "window_id": f"window:{idx}",
                "index": idx,
                "offset": idx * window_size,
                "end": idx * window_size + n,
                "features": feats,
            }
        )

    num_w = len(windows)
    global_mean = {k: sum(w["features"][k] for w in windows) // num_w for k in feat_keys}
    ranking: list[dict[str, Any]] = []
    for idx, w in enumerate(windows):
        nbs = []
        if idx > 0:
            nbs.append(windows[idx - 1]["features"])
        if idx + 1 < num_w:
            nbs.append(windows[idx + 1]["features"])
        pred = {k: sum(nb[k] for nb in nbs) // len(nbs) for k in feat_keys} if nbs else global_mean
        res = sum(abs(w["features"][k] - pred[k]) for k in feat_keys)
        ranking.append(
            {
                "window_id": w["window_id"],
                "offset": w["offset"],
                "end": w["end"],
                "residual_l1": int(res),
                "entropy_milli_bits": int(w["features"]["entropy_milli_bits"]),
            }
        )
    ranking.sort(key=lambda r: (-r["residual_l1"], -r["entropy_milli_bits"], r["offset"]))
    return {
        "observed_bytes": len(payload),
        "window_count": num_w,
        "sha256": hashlib.sha256(payload).hexdigest(),
        "git_blob_sha1": git_blob_sha1(payload),
        "global_mean": global_mean,
        "top_attention": ranking[:3],
    }


# ---------------------------------------------------------------------------
# Fail-Closed AST Zero-Float & Safety Auditor
# ---------------------------------------------------------------------------
def audit_python_source_strict(src: str, filename: str) -> dict[str, Any]:
    violations: list[str] = []
    try:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", SyntaxWarning)
            tree = ast.parse(src, filename=filename)
    except SyntaxError as exc:
        return {"ok": False, "violations": [f"SYNTAX_ERROR:{filename}:{exc.lineno}"]}

    for w in caught:
        if issubclass(w.category, SyntaxWarning):
            violations.append(f"SYNTAX_WARNING:{filename}:{w.lineno}")

    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in ("eval", "exec", "__import__", "compile", "float", "complex"):
                violations.append(f"FORBIDDEN_CALL:{filename}:{node.func.id}:{node.lineno}")
        if isinstance(node, ast.Constant) and isinstance(node.value, (float, complex)):
            violations.append(f"FLOAT_LITERAL:{filename}:{node.lineno}")
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            violations.append(f"TRUE_DIV_FLOAT:{filename}:{node.lineno}")
        if isinstance(node, ast.AugAssign) and isinstance(node.op, ast.Div):
            violations.append(f"TRUE_DIV_FLOAT:{filename}:{node.lineno}")

    return {"ok": len(violations) == 0, "violations": violations}


# ---------------------------------------------------------------------------
# Routing (Optional Live 3-Model GTN Pack or Standalone Zero-Float Router)
# ---------------------------------------------------------------------------
def route_template(prompt: str, vl_root: Path | None = None) -> dict[str, Any]:
    """Route a project prompt to a forge template using either the live 3-model GTN pack
    (when `vl_root` is available) or a deterministic zero-float keyword router."""
    if vl_root is not None:
        vl_py = Path(vl_root).resolve().joinpath("python")
        pack_dir = Path(vl_root).resolve().joinpath("models", "gtn_repo_pack")
        if vl_py.is_dir() and pack_dir.is_dir():
            if str(vl_py) not in sys.path:
                sys.path.insert(0, str(vl_py))
            from vl.gtn_repo_pack import GTNRepoPackRuntime  # type: ignore[import-not-found]

            rt = GTNRepoPackRuntime(pack_dir)
            r = rt.route_domain(prompt)
            domain = str(r["best_domain"])
            domain_to_tpl = {
                "net_virtual": "byte_dag_observer",
                "crypto_audit": "crypto_chain_auditor",
                "math_lean": "q16_tensor_kernel",
                "code_synth": "byte_dag_observer",
            }
            return {
                "router_mode": "gtn_3model_pack",
                "routed_domain": domain,
                "template": domain_to_tpl.get(domain, "byte_dag_observer"),
                "embedding_digest": str(r["embedding_digest"]),
                "eg2_spine_sha256": str(rt.models["eg2_spine"]["container_sha256"]),
            }

    low = prompt.lower()
    if any(tok in low for tok in ("sha256", "chain", "audit", "seal", "ledger", "crypto")):
        tpl = "crypto_chain_auditor"
    elif any(tok in low for tok in ("fwht", "parseval", "q16", "tensor", "matrix", "lean")):
        tpl = "q16_tensor_kernel"
    else:
        tpl = "byte_dag_observer"

    return {
        "router_mode": "standalone_zero_float",
        "routed_domain": tpl,
        "template": tpl,
        "embedding_digest": hashlib.sha256(prompt.encode("utf-8")).hexdigest(),
        "eg2_spine_sha256": "",
    }


# ---------------------------------------------------------------------------
# Project Synthesizer (Zero-Float Module + Unittest Suite)
# ---------------------------------------------------------------------------
def _synthesize_project_files(slug: str, template: str, prompt: str, route_digest: str) -> tuple[str, str]:
    safe_prompt = re.sub(r"[^A-Za-z0-9 _.,:/-]", "", prompt)[:120]
    header = (
        f'"""GTN-Forged Zero-Float Project: `{slug}` (template: `{template}`).\n\n'
        f"Prompt: {safe_prompt}\n"
        f"Route digest: {route_digest}\n"
        '"""\n\n'
        "from __future__ import annotations\n\n"
        "import hashlib\n"
        "from typing import Sequence\n\n"
        f"FORGE_SLUG = {slug!r}\n"
        f"FORGE_TEMPLATE = {template!r}\n"
        f"FORGE_ROUTE_DIGEST = {route_digest!r}\n\n"
    )

    if template == "crypto_chain_auditor":
        mod_src = header + (
            'ZERO_HASH = "0" * 64\n'
            "POW5_13 = 1220703125\n\n"
            "def val5_guard(data: bytes) -> int:\n"
            '    """Pure-integer 5-adic polynomial guard modulo 5^13."""\n'
            "    acc = 1\n"
            "    for b in data:\n"
            "        acc = (acc * 257 + b + 1) % POW5_13\n"
            "    return acc\n\n"
            "def chain_step(prev_hex: str, payload: bytes) -> str:\n"
            '    """Compute next SHA-256 link in an append-only chain."""\n'
            '    return hashlib.sha256(prev_hex.encode("ascii") + b"|" + payload).hexdigest()\n\n'
            "def verify_chain(payloads: Sequence[bytes]) -> dict[str, int | str | bool]:\n"
            '    """Fold payloads through SHA-256 + 5-adic guard and verify determinism."""\n'
            "    head = ZERO_HASH\n"
            "    guard_acc = 1\n"
            "    for p in payloads:\n"
            "        head = chain_step(head, p)\n"
            "        guard_acc = (guard_acc + val5_guard(p)) % POW5_13\n"
            '    return {"count": len(payloads), "head": head, "guard": guard_acc, "ok": True}\n'
        )
        test_src = (
            "import unittest\n"
            "from observer_kernel import ZERO_HASH, chain_step, val5_guard, verify_chain\n\n"
            "class TestForgedCryptoChain(unittest.TestCase):\n"
            "    def test_chain_determinism_and_tamper(self) -> None:\n"
            '        r1 = verify_chain([b"a", b"b", b"c"])\n'
            '        r2 = verify_chain([b"a", b"b", b"d"])\n'
            '        self.assertNotEqual(r1["head"], r2["head"])\n'
            '        self.assertNotEqual(r1["guard"], r2["guard"])\n'
            '        self.assertEqual(val5_guard(b""), 1)\n'
            '        self.assertEqual(len(chain_step(ZERO_HASH, b"x")), 64)\n\n'
            'if __name__ == "__main__":\n'
            "    unittest.main()\n"
        )
    elif template == "q16_tensor_kernel":
        mod_src = header + (
            "def fwht8_int(vec: Sequence[int]) -> list[int]:\n"
            '    """Exact integer Sylvester FWHT_8 satisfying ||H_8 x||^2 = 8 ||x||^2."""\n'
            "    if len(vec) != 8:\n"
            '        raise ValueError("fwht8_int requires 8 integers")\n'
            "    out = [int(v) for v in vec]\n"
            "    h = 1\n"
            "    while h < 8:\n"
            "        step = h << 1\n"
            "        for i in range(0, 8, step):\n"
            "            for j in range(i, i + h):\n"
            "                a, b = out[j], out[j + h]\n"
            "                out[j] = a + b\n"
            "                out[j + h] = a - b\n"
            "        h = step\n"
            "    return out\n\n"
            "def q16_dot(a: Sequence[int], b: Sequence[int]) -> int:\n"
            '    """Zero-float Q16.16 dot product."""\n'
            "    if len(a) != len(b):\n"
            '        raise ValueError("length mismatch")\n'
            "    acc = 0\n"
            "    for x, y in zip(a, b):\n"
            "        acc += int(x) * int(y)\n"
            "    return acc >> 16\n"
        )
        test_src = (
            "import unittest\n"
            "from observer_kernel import fwht8_int, q16_dot\n\n"
            "class TestForgedQ16Kernel(unittest.TestCase):\n"
            "    def test_fwht8_parseval_and_q16_dot(self) -> None:\n"
            "        x = [5, -3, 2, 11, -7, 0, 4, -1]\n"
            "        y = fwht8_int(x)\n"
            "        z = fwht8_int(y)\n"
            "        self.assertEqual(sum(v * v for v in y), 8 * sum(v * v for v in x))\n"
            "        self.assertEqual(z, [8 * v for v in x])\n"
            "        self.assertEqual(q16_dot([65536, 32768], [65536, 65536]), 98304)\n\n"
            'if __name__ == "__main__":\n'
            "    unittest.main()\n"
        )
    else:  # byte_dag_observer
        mod_src = header + (
            "def git_blob_sha1(data: bytes) -> str:\n"
            '    """Compute exact Git blob SHA-1 content identity."""\n'
            '    hdr = f"blob {len(data)}\\0".encode("ascii")\n'
            "    return hashlib.sha1(hdr + data).hexdigest()\n\n"
            "def validate_strong_etag_range(etag: str, start: int, end: int, total: int) -> dict[str, int | bool]:\n"
            '    """Fail-closed E-CPU strong-ETag & inclusive HTTP 206 byte-range validator."""\n'
            "    strong = (\n"
            "        len(etag) >= 2\n"
            '        and not etag.startswith("W/")\n'
            '        and etag.startswith(\'"\')\n'
            '        and etag.endswith(\'"\')\n'
            "        and all(ord(c) == 0x21 or (0x23 <= ord(c) <= 0x7E) for c in etag[1:-1])\n"
            "    )\n"
            "    bounds_ok = 0 <= start <= end < total\n"
            "    return {\n"
            '        "admitted": strong and bounds_ok,\n'
            '        "strong_etag": strong,\n'
            '        "span_bytes": (end - start + 1) if bounds_ok else 0,\n'
            "    }\n\n"
            "def byte_window_anomaly_index(data: bytes, window_size: int = 32) -> dict[str, int | str]:\n"
            '    """Zero-float Structural-Vision byte-window residual attention selector."""\n'
            "    if window_size < 1:\n"
            '        raise ValueError("window_size must be >= 1")\n'
            "    chunks = [data[i : i + window_size] for i in range(0, len(data), window_size)] or [b\"\"]\n"
            "    sigs: list[tuple[int, int]] = []\n"
            "    for chunk in chunks:\n"
            "        uniq = len(set(chunk))\n"
            "        mean_scaled = (sum(chunk) * 256) // len(chunk) if chunk else 0\n"
            "        sigs.append((uniq, mean_scaled))\n"
            "    best_idx = 0\n"
            "    best_key = (-1, -1)\n"
            "    for i, (u, m) in enumerate(sigs):\n"
            "        nbs = []\n"
            "        if i > 0:\n"
            "            nbs.append(sigs[i - 1])\n"
            "        if i + 1 < len(sigs):\n"
            "            nbs.append(sigs[i + 1])\n"
            "        pu = sum(nb[0] for nb in nbs) // len(nbs) if nbs else u\n"
            "        pm = sum(nb[1] for nb in nbs) // len(nbs) if nbs else m\n"
            "        res = abs(u - pu) * 256 + abs(m - pm)\n"
            "        key = (res, u)\n"
            "        if key > best_key:\n"
            "            best_key = key\n"
            "            best_idx = i\n"
            "    return {\n"
            '        "window_count": len(chunks),\n'
            '        "top_window_index": best_idx,\n'
            '        "top_residual": best_key[0],\n'
            '        "git_blob_sha1": git_blob_sha1(data),\n'
            "    }\n"
        )
        test_src = (
            "import unittest\n"
            "from observer_kernel import byte_window_anomaly_index, git_blob_sha1, validate_strong_etag_range\n\n"
            "class TestForgedByteDagObserver(unittest.TestCase):\n"
            "    def test_etag_and_anomaly_attention(self) -> None:\n"
            '        ok = validate_strong_etag_range(\'"v1"\', 0, 127, 1024)\n'
            '        self.assertTrue(ok["admitted"])\n'
            '        self.assertEqual(ok["span_bytes"], 128)\n'
            '        weak = validate_strong_etag_range(\'W/"v1"\', 0, 127, 1024)\n'
            '        self.assertFalse(weak["admitted"])\n'
            '        payload = (b"A" * 32) + bytes(range(32, 64)) + (b"A" * 32)\n'
            "        res = byte_window_anomaly_index(payload, window_size=32)\n"
            '        self.assertEqual(res["top_window_index"], 1)\n'
            '        self.assertEqual(res["git_blob_sha1"], git_blob_sha1(payload))\n\n'
            'if __name__ == "__main__":\n'
            "    unittest.main()\n"
        )

    return mod_src, test_src


# ---------------------------------------------------------------------------
# Main Forge Cycle
# ---------------------------------------------------------------------------
def forge_project(
    *,
    slug: str,
    prompt: str,
    observe_paths: Sequence[Path] = (),
    projects_dir: Path = PROJECTS_DIR,
    ledger_path: Path = DEFAULT_LEDGER_PATH,
    allowlisted_root: Path = IFS_ROOT,
    vl_root: Path | None = None,
    template_override: str = "",
    allow_improve: bool = False,
) -> dict[str, Any]:
    """Run one complete fail-closed GTN Forge project build cycle inside In-Formation-Space."""
    if not _SAFE_SLUG_RE.match(slug):
        raise ForgeSecurityError(f"Unsafe project slug {slug!r}; must match {_SAFE_SLUG_RE.pattern}")

    root_resolved = Path(allowlisted_root).resolve()
    proj_root = Path(projects_dir).resolve()
    proj_dir = proj_root.joinpath(slug).resolve()
    if not proj_dir.is_relative_to(proj_root):
        raise ForgeSecurityError(f"Project directory escapes sandbox: {slug!r}")

    existing_manifest_path = proj_dir.joinpath("manifest.json")
    previous_manifest_sha256 = ""
    revision = 1
    if proj_dir.exists():
        if not allow_improve:
            raise ForgeSecurityError(
                f"Project {slug!r} already exists; pass allow_improve=True / --improve to record a new revision"
            )
        if existing_manifest_path.is_file():
            prev_raw = existing_manifest_path.read_bytes().rstrip(b"\n")
            previous_manifest_sha256 = hashlib.sha256(prev_raw).hexdigest()
            prev_doc = json.loads(prev_raw.decode("utf-8"))
            revision = int(prev_doc.get("revision", 1)) + 1

    # 1. E-CPU-style DAG observation over allowlisted files
    obs_files = list(observe_paths) if observe_paths else [IFS_ROOT.joinpath("README.md"), FORGE_ROOT.joinpath("forge_engine.py")]
    dag_observations: list[dict[str, Any]] = []
    combined = bytearray()
    for p in obs_files:
        rp = Path(p).resolve()
        if not rp.is_relative_to(root_resolved) or not rp.is_file():
            raise ForgeSecurityError(f"Observed file outside allowlisted root or missing: {p!r}")
        with rp.open("rb") as fh:
            raw = fh.read(16384)
        combined.extend(raw)
        dag_observations.append(
            {
                "file": rp.name,
                "bytes": len(raw),
                "sha256": hashlib.sha256(raw).hexdigest(),
                "git_blob_sha1": git_blob_sha1(raw),
            }
        )

    # 2. Structural-Vision zero-float Byte Vision & Active Attention
    vision = observe_bytes_zero_float(bytes(combined), window_size=512)

    # 3. Route via live 3-model GTN pack (if provided) or standalone zero-float router
    route = route_template(prompt, vl_root=vl_root)
    template = template_override.strip() or route["template"]
    if template not in VALID_TEMPLATES:
        raise ForgeSecurityError(f"Invalid template {template!r}; allowed={sorted(VALID_TEMPLATES)}")

    # 4. Synthesize + Fail-Closed AST Audit BEFORE touching disk
    mod_src, test_src = _synthesize_project_files(slug, template, prompt, route["embedding_digest"])
    ast_mod = audit_python_source_strict(mod_src, "observer_kernel.py")
    ast_test = audit_python_source_strict(test_src, "test_observer_kernel.py")
    if not (ast_mod["ok"] and ast_test["ok"]):
        raise ForgeSecurityError(f"AST zero-float audit failed: {ast_mod['violations'] + ast_test['violations']}")

    mod_bytes = mod_src.encode("utf-8")
    test_bytes = test_src.encode("utf-8")

    # 5. Stage in isolated temp dir & run real unittest with -W error::SyntaxWarning
    #    (prevents clobbering an existing working project if tests fail)
    with tempfile.TemporaryDirectory() as stage_tmp:
        stage_dir = Path(stage_tmp)
        stage_dir.joinpath("observer_kernel.py").write_bytes(mod_bytes)
        stage_dir.joinpath("test_observer_kernel.py").write_bytes(test_bytes)

        env = dict(os.environ)
        env["PYTHONPATH"] = str(stage_dir)
        proc = subprocess.run(
            [
                sys.executable,
                "-W",
                "error::SyntaxWarning",
                "-m",
                "unittest",
                "discover",
                "-s",
                str(stage_dir),
                "-p",
                "test_observer_kernel.py",
            ],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            raise ForgeSecurityError(f"Generated project tests failed (rc={proc.returncode}): {proc.stderr}")

    # Materialize verified LF-exact bytes into project directory
    proj_dir.mkdir(parents=True, exist_ok=True)
    proj_dir.joinpath("observer_kernel.py").write_bytes(mod_bytes)
    proj_dir.joinpath("test_observer_kernel.py").write_bytes(test_bytes)

    mod_sha = hashlib.sha256(mod_bytes).hexdigest()
    test_sha = hashlib.sha256(test_bytes).hexdigest()

    manifest = {
        "schema": "ifs.gtn-forge-project.v1",
        "slug": slug,
        "revision": revision,
        "previous_manifest_sha256": previous_manifest_sha256,
        "template": template,
        "router_mode": route["router_mode"],
        "routed_domain": route["routed_domain"],
        "embedding_digest": route["embedding_digest"],
        "eg2_spine_sha256": route["eg2_spine_sha256"],
        "observer_kernel_sha256": mod_sha,
        "test_observer_kernel_sha256": test_sha,
        "dag_observations": dag_observations,
        "byte_vision_summary": {
            "observed_bytes": vision["observed_bytes"],
            "window_count": vision["window_count"],
            "git_blob_sha1": vision["git_blob_sha1"],
            "top_attention": vision["top_attention"],
        },
        "ast_audit_passed": True,
        "unittest_passed": True,
    }
    manifest_sha = write_canonical_json(proj_dir.joinpath("manifest.json"), manifest)

    # 6. Append to ifs_verify-compatible append-only SHA-256 event-chain ledger
    event_kind = "PROJECT_IMPROVED_AND_VERIFIED" if previous_manifest_sha256 else "PROJECT_FORGED_AND_VERIFIED"
    ledger_doc = append_ledger_event(
        ledger_path,
        event_kind,
        {
            "slug": slug,
            "revision": revision,
            "previous_manifest_sha256": previous_manifest_sha256,
            "template": template,
            "router_mode": route["router_mode"],
            "manifest_sha256": manifest_sha,
            "observer_kernel_sha256": mod_sha,
            "observed_bytes": vision["observed_bytes"],
        },
    )

    receipt = {
        "schema": "ifs.gtn-forge-receipt.v1",
        "status": "COMMITTED",
        "slug": slug,
        "revision": revision,
        "previous_manifest_sha256": previous_manifest_sha256,
        "template": template,
        "manifest_sha256": manifest_sha,
        "ledger_event_count": ledger_doc["accounting"]["event_count"],
        "ledger_event_head": ledger_doc["accounting"]["event_head"],
        "ok": True,
    }
    write_canonical_json(proj_dir.joinpath("receipt.json"), receipt)
    return receipt


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="GTN Forge Engine inside In-Formation-Space.")
    parser.add_argument("--slug", required=True, help="Safe snake_case project slug")
    parser.add_argument("--prompt", required=True, help="Project or improvement prompt")
    parser.add_argument("--template", default="", help="Optional template override")
    parser.add_argument("--vl-root", default="", help="Optional path to The Virtual Layer repo for live 3-model GTN routing")
    parser.add_argument("--improve", action="store_true", help="Allow recording a new verified revision of an existing project")
    args = parser.parse_args(argv)

    vl_path = Path(args.vl_root) if args.vl_root else None
    receipt = forge_project(
        slug=args.slug,
        prompt=args.prompt,
        vl_root=vl_path,
        template_override=args.template,
        allow_improve=bool(args.improve),
    )
    print(json.dumps(receipt, indent=2, sort_keys=True))
    return 0 if receipt["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
