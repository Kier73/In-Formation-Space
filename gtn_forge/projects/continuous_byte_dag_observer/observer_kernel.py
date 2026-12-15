"""GTN-Forged Zero-Float Project: `continuous_byte_dag_observer` (template: `byte_dag_observer`).

Prompt: stream http range etag byte vision dag observer rfc9110 lf-exact
Route digest: 73c7e0145945a133
"""

from __future__ import annotations

import hashlib
from typing import Sequence

FORGE_SLUG = 'continuous_byte_dag_observer'
FORGE_TEMPLATE = 'byte_dag_observer'
FORGE_ROUTE_DIGEST = '73c7e0145945a133'

def git_blob_sha1(data: bytes) -> str:
    """Compute exact Git blob SHA-1 content identity."""
    hdr = f"blob {len(data)}\0".encode("ascii")
    return hashlib.sha1(hdr + data).hexdigest()

def validate_strong_etag_range(etag: str, start: int, end: int, total: int) -> dict[str, int | bool]:
    """Fail-closed E-CPU strong-ETag & inclusive HTTP 206 byte-range validator."""
    strong = (
        len(etag) >= 2
        and not etag.startswith("W/")
        and etag.startswith('"')
        and etag.endswith('"')
        and all(ord(c) == 0x21 or (0x23 <= ord(c) <= 0x7E) for c in etag[1:-1])
    )
    bounds_ok = 0 <= start <= end < total
    return {
        "admitted": strong and bounds_ok,
        "strong_etag": strong,
        "span_bytes": (end - start + 1) if bounds_ok else 0,
    }

def byte_window_anomaly_index(data: bytes, window_size: int = 32) -> dict[str, int | str]:
    """Zero-float Structural-Vision byte-window residual attention selector."""
    if window_size < 1:
        raise ValueError("window_size must be >= 1")
    chunks = [data[i : i + window_size] for i in range(0, len(data), window_size)] or [b""]
    sigs: list[tuple[int, int]] = []
    for chunk in chunks:
        uniq = len(set(chunk))
        mean_scaled = (sum(chunk) * 256) // len(chunk) if chunk else 0
        sigs.append((uniq, mean_scaled))
    best_idx = 0
    best_key = (-1, -1)
    for i, (u, m) in enumerate(sigs):
        nbs = []
        if i > 0:
            nbs.append(sigs[i - 1])
        if i + 1 < len(sigs):
            nbs.append(sigs[i + 1])
        pu = sum(nb[0] for nb in nbs) // len(nbs) if nbs else u
        pm = sum(nb[1] for nb in nbs) // len(nbs) if nbs else m
        res = abs(u - pu) * 256 + abs(m - pm)
        key = (res, u)
        if key > best_key:
            best_key = key
            best_idx = i
    return {
        "window_count": len(chunks),
        "top_window_index": best_idx,
        "top_residual": best_key[0],
        "git_blob_sha1": git_blob_sha1(data),
    }
