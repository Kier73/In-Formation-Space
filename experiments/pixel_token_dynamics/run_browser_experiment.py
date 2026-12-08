#!/usr/bin/env python3
"""PIX-003: headless Chromium as a pinned visual measurement provider.

The page contains no hidden scene state. A host-side callback returns the next
frame only after an admitted local button action. The browser's canvas pixels,
DOM text/structure, and accessibility snapshot are captured as separate
observations. All pages and actions are local and side-effect-free.
"""
from __future__ import annotations

import base64
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import platform
import sys
from typing import Any, Callable

import numpy as np
from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
GSM_PATH = ROOT / "experiments" / "vl-machine" / "gsm" / "address_attention"
VL64_ROOT = Path(os.environ.get("VL64_ROOT", "/tmp/VL-64")).resolve()
for item in (
    GSM_PATH,
    VL64_ROOT / "src",
    VL64_ROOT / "experiments" / "byte_fabric",
):
    if str(item) not in sys.path:
        sys.path.insert(0, str(item))

import geometry as gsm_geometry
import interaction as gsm_interaction
import ground as vl64_byte_ground
from filevisor.contracts import (
    ObservationReceipt as FileVisorReceipt,
    RangeObservation,
    SourceDescriptor,
    digest as filevisor_digest,
    source_identity,
)
from filevisor.observer import observe_range
from structural_vision.contracts import (
    EpistemicStatus,
    GroundSpec,
    ObserverIntention,
    ObservationReceipt,
    RealizerSpec,
    RepresentationRef,
    ResourceVector,
    SourceRef,
    SourceScope,
)
from structural_vision.models import Observation, ObservationUnit, Provenance, Relationship
from scene import (
    HEIGHT,
    WIDTH,
    extract_patch_features,
    generate_scene,
)


HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Local visual observation fixture</title>
<style>
  html, body { margin: 0; padding: 0; width: 320px; height: 240px; overflow: hidden; background: #f4f4f4; }
  main { width: 320px; height: 240px; display: grid; grid-template-rows: 128px 32px 32px; justify-items: start; align-content: start; }
  canvas { display: block; width: 128px; height: 128px; margin: 0; padding: 0; border: 0; image-rendering: pixelated; }
  button { margin: 8px 0 0 0; width: 128px; height: 28px; }
  output { display: block; height: 20px; margin: 4px 0 0 0; color: #222; font: 12px sans-serif; }
</style>
</head>
<body>
<main>
  <canvas id="scene" width="128" height="128" role="img" aria-label="Rendered visual frame"></canvas>
  <button id="action" type="button">Apply observation action</button>
  <output id="status" aria-live="polite">Ready</output>
</main>
<script>
(() => {
  const canvas = document.getElementById("scene");
  const ctx = canvas.getContext("2d", { alpha: false, colorSpace: "srgb" });
  async function paint(encoded) {
    const binary = atob(encoded);
    const data = new Uint8ClampedArray(binary.length);
    for (let i = 0; i < binary.length; i++) data[i] = binary.charCodeAt(i);
    ctx.putImageData(new ImageData(data, 128, 128, { colorSpace: "srgb" }), 0, 0);
  }
  window.__ready = false;
  window.__updated = false;
  document.getElementById("action").addEventListener("click", async () => {
    await paint(await window.host_action());
    document.getElementById("status").textContent = "Updated";
    window.__updated = true;
  });
  window.addEventListener("DOMContentLoaded", async () => {
    await paint(await window.host_initial());
    window.__ready = true;
  });
})();
</script>
</body>
</html>"""


def _sha(data: bytes) -> str:
    return sha256(data).hexdigest()


def _canonical_digest(value: Any) -> str:
    raw = json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False
    ).encode("ascii")
    return _sha(raw)


def _b64_rgba(array: np.ndarray) -> str:
    return base64.b64encode(np.ascontiguousarray(array, dtype=np.uint8).tobytes()).decode("ascii")


class MemoryRangeSource:
    """A local immutable byte source implementing FileVisor's range contract."""

    def __init__(self, data: bytes, name: str, renderer_revision: str):
        self.data = data
        self.name = name
        self.bytes_transferred = 0
        self.request_count = 0
        self.sha256 = _sha(data)
        self.url = f"https://synthetic.invalid/pixel-browser/{name}.png"
        self.source_id = source_identity(self.url)
        self.revision_id = filevisor_digest(
            "filevisor.revision.v1",
            {
                "source_sha256": self.sha256,
                "renderer_revision": renderer_revision,
                "capture_name": name,
            },
        )
        self.descriptor = SourceDescriptor(
            source_id=self.source_id,
            locator=self.url,
            size=len(data),
            media_type="image/png",
            etag=f'"sha256-{self.sha256}"',
            last_modified=None,
            range_advertised=True,
            revision_id=self.revision_id,
            revision_strength="strong",
        )

    def describe(self) -> SourceDescriptor:
        return self.descriptor

    def read_range(self, start: int, length: int, pin=None) -> RangeObservation:
        if pin is not None and pin.revision_id != self.revision_id:
            raise ValueError("stale synthetic screenshot revision pin")
        if type(start) is not int or type(length) is not int or start < 0 or length < 1:
            raise ValueError("invalid in-memory byte range")
        end = min(len(self.data), start + length) - 1
        if end < start:
            raise ValueError("range begins beyond screenshot")
        payload = self.data[start:end + 1]
        self.bytes_transferred += len(payload)
        self.request_count += 1
        complete = start == 0 and end == len(self.data) - 1
        return RangeObservation(
            source_id=self.source_id,
            revision_id=self.revision_id,
            start=start,
            end=end,
            total_length=len(self.data),
            data=payload,
            bytes_transferred=len(payload),
            response_status=206,
            scope="complete-object" if complete else "verified-range",
        )


@dataclass
class CaptureBundle:
    name: str
    phase: str
    rgba: np.ndarray
    png: bytes
    dom_digest: str
    aria_digest: str
    filevisor_receipt: dict[str, Any]
    vl64_ground: dict[str, Any]
    structural_vision_receipt: dict[str, Any]
    metadata: dict[str, Any]


def _capture_png(page, name: str, phase: str, expected_rgba: np.ndarray,
                 browser_profile: dict[str, Any], html_digest: str) -> CaptureBundle:
    png = page.locator("#scene").screenshot(type="png", animations="disabled")
    with Image.open(BytesIO(png)) as opened:
        if opened.format != "PNG":
            raise AssertionError(f"{name}: renderer did not return PNG")
        rgba = np.asarray(opened.convert("RGBA"), dtype=np.uint8)
        dimensions = list(opened.size)
    if dimensions != [WIDTH, HEIGHT] or rgba.shape != (HEIGHT, WIDTH, 4):
        raise AssertionError(f"{name}: wrong capture dimensions {dimensions}")

    # Read the browser's canvas sample buffer separately from the compositor
    # screenshot. This distinguishes exact canvas sample access from any
    # colour conversion / compositor behaviour in the screenshot path.
    canvas_readback_b64 = page.locator("#scene").evaluate(
        """canvas => { const a = canvas.getContext('2d').getImageData(0,0,128,128).data;
            let s=''; for (let i=0;i<a.length;i++) s += String.fromCharCode(a[i]); return btoa(s); }"""
    )
    canvas_readback = np.frombuffer(base64.b64decode(canvas_readback_b64), dtype=np.uint8).reshape(HEIGHT, WIDTH, 4)
    canvas_readback_exact = bool(np.array_equal(canvas_readback, expected_rgba))
    pixel_exact = bool(np.array_equal(rgba, expected_rgba))
    screenshot_delta = np.abs(rgba.astype(np.int16) - expected_rgba.astype(np.int16))
    readback_delta = np.abs(canvas_readback.astype(np.int16) - expected_rgba.astype(np.int16))
    screenshot_mismatch = np.any(screenshot_delta != 0, axis=2)

    body_text = page.locator("body").inner_text()
    aria_snapshot = page.locator("body").aria_snapshot()
    dom_digest = _canonical_digest({
        "body_text": body_text,
        "tag_ids": page.locator("body *").evaluate_all(
            "(nodes) => nodes.map(n => [n.tagName, n.id, n.getAttribute('role'), n.getAttribute('aria-label')])"
        ),
    })
    aria_digest = _sha(aria_snapshot.encode("utf-8"))

    source = MemoryRangeSource(png, name, browser_profile["profile_digest"])
    events = list(observe_range(source, 0, len(png)))
    filevisor_payload = next(event.payload for event in events if event.kind == "receipt")
    filevisor_receipt = FileVisorReceipt(**filevisor_payload)
    if not filevisor_receipt.verify():
        raise AssertionError(f"{name}: FileVisor receipt failed verification")

    vl64 = vl64_byte_ground.ground_for_capture(
        {
            "data": png,
            "complete": True,
            "source": {"id": source.source_id, "revision": source.revision_id},
            "transport": {
                "kind": "headless-browser-element-screenshot",
                "browser_version": browser_profile["browser_version"],
                "capture_kind": "canvas-element-screenshot",
                "device_scale_factor": browser_profile["device_scale_factor"],
            },
        },
        hint="capture.png",
    )
    if vl64["view"]["kind"] != "png":
        raise AssertionError(f"{name}: VL-64 did not identify the PNG header")
    if vl64["view"]["structure"].get("header_only") is not True:
        raise AssertionError("VL-64 PNG recognition must remain explicitly header-only")

    features, names = extract_patch_features(rgba)
    png_source = SourceRef.from_bytes(
        png,
        source_id=f"pixel-browser:{name}",
        revision=source.revision_id,
        scope=SourceScope.COMPLETE_INLINE_BYTES,
        locator={
            "capture_name": name,
            "capture_kind": "canvas-element-screenshot",
            "width": WIDTH,
            "height": HEIGHT,
            "media_type": "image/png",
        },
        provenance={
            "browser_profile_digest": browser_profile["profile_digest"],
            "filevisor_receipt_digest": filevisor_receipt.receipt_digest,
            "html_sha256": html_digest,
        },
    )
    feature_payload = {
        "schema": "pixel-browser.chromatic-patches.v1",
        "width": WIDTH,
        "height": HEIGHT,
        "sample_format": "rgba8",
        "features": list(names),
        "feature_shape": list(features.shape),
        "feature_sha256": _sha(np.asarray(features, dtype="<f8").tobytes()),
        "decoded_rgba_sha256": _sha(rgba.tobytes(order="C")),
        "canvas_readback_sha256": _sha(canvas_readback.tobytes(order="C")),
        "canvas_readback_exact": canvas_readback_exact,
        "screenshot_pixel_exact": pixel_exact,
        "screenshot_max_abs_error": int(screenshot_delta.max()),
        "screenshot_mean_abs_error": float(screenshot_delta.mean()),
        "screenshot_mismatched_pixels": int(np.count_nonzero(screenshot_mismatch)),
        "screenshot_mismatched_channel_values": int(np.count_nonzero(screenshot_delta)),
        "screenshot_to_canvas_max_abs_error": int(np.abs(rgba.astype(np.int16)-canvas_readback.astype(np.int16)).max()),
        "decoder": f"Pillow-{Image.__version__ if hasattr(Image, '__version__') else 'installed'}",
    }
    representation = RepresentationRef.from_payload(
        "pixel-browser.rgba8-multiscale-features", "0.3.0", feature_payload
    )
    ground = GroundSpec(
        ground_id="pixel-browser-headless-visual-ground",
        revision="0.3.0",
        language="chromium-canvas-capture",
        state_space={
            "width": WIDTH,
            "height": HEIGHT,
            "sample_format": "rgba8",
            "renderer_profile_digest": browser_profile["profile_digest"],
            "browser_version": browser_profile["browser_version"],
        },
        transitions=("local-action-button",),
        invariants=(
            "screenshot-bytes-are-complete-and-content-addressed",
            "png-header-observation-is-not-pixel-decode",
            "decoded-raster-is-a-derived-observation",
            "dom-and-accessibility-are-separate-observers",
            "no-hidden-successor-state-is-embedded-in-page-dom-or-script",
        ),
        observers=("filevisor-png-bytes", "vl64-png-header", "pillow-rgba-decode",
                   "chromatic-patch-features", "dom-structure", "accessibility-snapshot"),
        cost_model={"png_bytes": len(png), "decoded_rgba_bytes": int(rgba.nbytes),
                    "patch_count": int(features.shape[0])},
        evidence={"png_sha256": _sha(png), "html_sha256": html_digest},
    )
    intention = ObserverIntention(
        ground=ground.ref,
        subject=png_source,
        task="observe local rendered visual frame with independent byte, raster, DOM and accessibility channels",
        observation={
            "capture_kind": "canvas-element-screenshot",
            "browser_profile_digest": browser_profile["profile_digest"],
            "viewport": browser_profile["viewport"],
            "device_scale_factor": browser_profile["device_scale_factor"],
            "frame_width": WIDTH,
            "frame_height": HEIGHT,
        },
        coordinate_domain="canvas-css-pixel-x-y",
        projection=("png-bytes", "rgba8-raster", "chromatic-patches",
                    "dom-structure", "accessibility-snapshot"),
        action_alphabet=("apply-local-observation-action",),
        horizon=1,
        budget=ResourceVector(
            memory_bytes=int(rgba.nbytes + len(png)),
            bytes_read=len(png),
            compute_ops=int(features.size),
            verification_ops=3,
        ),
    )
    realizer = RealizerSpec(
        realizer_id="pixel-browser.playwright-chromium-canvas",
        revision=f"playwright-{browser_profile['playwright_version']}/chromium-{browser_profile['browser_version']}",
        capabilities=("browser.canvas.screenshot", "browser.dom.snapshot",
                      "browser.accessibility.snapshot", "filevisor.memory-range",
                      "vl64.byte-ground", "pillow.rgba-decode"),
        numerical_semantics="exact-captured-png-and-decoded-rgba",
        evidence_tier="local-headless-browser",
    )
    sv_receipt = ObservationReceipt(
        source=png_source,
        representation=representation,
        ground=ground.ref,
        intention=intention,
        realizer=realizer,
        status=EpistemicStatus.EXACT if pixel_exact else EpistemicStatus.BOUNDED,
        output_digest=_sha(rgba.tobytes(order="C")),
        evidence_scope="complete-png-capture-and-decoded-canvas-raster",
        witnesses=(
            filevisor_receipt.receipt_digest,
            _sha(aria_snapshot.encode("utf-8")),
            _sha(body_text.encode("utf-8")),
        ),
        resources=ResourceVector(
            memory_bytes=int(rgba.nbytes + len(png)),
            bytes_read=len(png),
            compute_ops=int(features.size),
            verification_ops=3,
        ),
        metadata={
            "capture_name": name,
            "phase": phase,
            "png_sha256": _sha(png),
            "rgba_sha256": _sha(rgba.tobytes(order="C")),
            "pixel_exact_against_host_source": pixel_exact,
            "canvas_readback_exact": canvas_readback_exact,
            "screenshot_max_abs_error": int(screenshot_delta.max()),
            "screenshot_mean_abs_error": float(screenshot_delta.mean()),
            "screenshot_mismatched_pixels": int(np.count_nonzero(screenshot_mismatch)),
            "screenshot_mismatched_channel_values": int(np.count_nonzero(screenshot_delta)),
            "screenshot_to_canvas_max_abs_error": int(np.abs(rgba.astype(np.int16)-canvas_readback.astype(np.int16)).max()),
            "canvas_readback_sha256": _sha(canvas_readback.tobytes(order="C")),
            "dom_sha256": dom_digest,
            "aria_sha256": aria_digest,
            "filevisor_receipt_digest": filevisor_receipt.receipt_digest,
            "vl64_ground_digest": vl64["ground_digest"],
        },
    )
    if not sv_receipt.verify():
        raise AssertionError(f"{name}: Structural-Vision receipt failed verification")

    return CaptureBundle(
        name=name,
        phase=phase,
        rgba=rgba,
        png=png,
        dom_digest=dom_digest,
        aria_digest=aria_digest,
        filevisor_receipt=filevisor_receipt.to_dict(),
        vl64_ground={
            "kind": vl64["view"]["kind"],
            "width": vl64["view"]["structure"].get("width"),
            "height": vl64["view"]["structure"].get("height"),
            "header_only": vl64["view"]["structure"].get("header_only"),
            "decode_scope": vl64["view"]["structure"].get("decode_scope"),
            "ground_digest": vl64["ground_digest"],
            "observation_digest": vl64["observation"]["observation_digest"],
        },
        structural_vision_receipt=sv_receipt.to_dict(),
        metadata={
            "dimensions": dimensions,
            "pixel_exact_against_host_source": pixel_exact,
            "canvas_readback_exact": canvas_readback_exact,
            "screenshot_max_abs_error": int(screenshot_delta.max()),
            "screenshot_mean_abs_error": float(screenshot_delta.mean()),
            "screenshot_mismatched_pixels": int(np.count_nonzero(screenshot_mismatch)),
            "screenshot_mismatched_channel_values": int(np.count_nonzero(screenshot_delta)),
            "screenshot_to_canvas_max_abs_error": int(np.abs(rgba.astype(np.int16)-canvas_readback.astype(np.int16)).max()),
            "canvas_readback_sha256": _sha(canvas_readback.tobytes(order="C")),
            "png_bytes": len(png),
            "png_sha256": _sha(png),
            "rgba_sha256": _sha(rgba.tobytes(order="C")),
            "dom_digest": dom_digest,
            "aria_digest": aria_digest,
            "filevisor_scope": filevisor_receipt.evidence_scope,
            "filevisor_receipt_digest": filevisor_receipt.receipt_digest,
            "filevisor_receipt_verified": filevisor_receipt.verify(),
            "structural_vision_receipt_digest": sv_receipt.receipt_digest,
            "structural_vision_receipt_verified": sv_receipt.verify(),
            "html_sha256": html_digest,
            "vl64_kind": vl64["view"]["kind"],
            "vl64_header_only": vl64["view"]["structure"].get("header_only"),
            "vl64_ground_digest": vl64["ground_digest"],
            "structural_vision_receipt_digest": sv_receipt.receipt_digest,
            "structural_vision_receipt_verified": sv_receipt.verify(),
            "feature_count": int(features.shape[1]),
            "patch_count": int(features.shape[0]),
        },
    )


def _page(browser, initial: np.ndarray, successor: np.ndarray):
    page = browser.new_page(
        viewport={"width": 320, "height": 240},
        device_scale_factor=1,
        locale="en-US",
        color_scheme="light",
        reduced_motion="reduce",
    )
    page.expose_function("host_initial", lambda: _b64_rgba(initial))
    # The successor is held in this host-side closure. It is not included in
    # page source, DOM, data attributes, or an accessibility label.
    page.expose_function("host_action", lambda: _b64_rgba(successor))
    page.set_content(HTML, wait_until="load")
    page.wait_for_function("window.__ready === true")
    return page


def _run_pair(browser, name: str, left_initial: np.ndarray, right_initial: np.ndarray,
              left_future: np.ndarray, right_future: np.ndarray,
              action: str, profile: dict[str, Any], html_digest: str):
    left_page = _page(browser, left_initial, left_future)
    right_page = _page(browser, right_initial, right_future)
    bundles = []
    try:
        left_current = _capture_png(left_page, f"{name}-left-current", "current",
                                    left_initial, profile, html_digest)
        right_current = _capture_png(right_page, f"{name}-right-current", "current",
                                     right_initial, profile, html_digest)
        left_page.locator("#action").click()
        right_page.locator("#action").click()
        left_page.wait_for_function("window.__updated === true")
        right_page.wait_for_function("window.__updated === true")
        left_next = _capture_png(left_page, f"{name}-left-after-{action}", "after-action",
                                 left_future, profile, html_digest)
        right_next = _capture_png(right_page, f"{name}-right-after-{action}", "after-action",
                                  right_future, profile, html_digest)
        bundles.extend((left_current, right_current, left_next, right_next))
        pair = {
            "same_current_rgba": bool(np.array_equal(left_current.rgba, right_current.rgba)),
            "same_current_dom": left_current.dom_digest == right_current.dom_digest,
            "same_current_accessibility": left_current.aria_digest == right_current.aria_digest,
            "different_future_rgba": not np.array_equal(left_next.rgba, right_next.rgba),
            "same_future_dom": left_next.dom_digest == right_next.dom_digest,
            "same_future_accessibility": left_next.aria_digest == right_next.aria_digest,
            "left_initial_canvas_readback_exact": left_current.metadata["canvas_readback_exact"],
            "right_initial_canvas_readback_exact": right_current.metadata["canvas_readback_exact"],
            "left_future_canvas_readback_exact": left_next.metadata["canvas_readback_exact"],
            "right_future_canvas_readback_exact": right_next.metadata["canvas_readback_exact"],
            "left_initial_screenshot_max_abs_error": left_current.metadata["screenshot_max_abs_error"],
            "right_initial_screenshot_max_abs_error": right_current.metadata["screenshot_max_abs_error"],
            "left_future_screenshot_max_abs_error": left_next.metadata["screenshot_max_abs_error"],
            "right_future_screenshot_max_abs_error": right_next.metadata["screenshot_max_abs_error"],
            "action": action,
        }
        return pair, bundles
    finally:
        left_page.close()
        right_page.close()


def run_browser_experiment() -> dict[str, Any]:
    frames, oracle = generate_scene(gsm_geometry, gsm_interaction)
    velocity_negative, velocity_positive = oracle["velocity_twins"]
    velocity_negative_next, velocity_positive_next = oracle["velocity_future"]
    hidden_target, absent_target = oracle["hidden_target_state"], oracle["absent_target_state"]
    hidden_revealed, absent_revealed = oracle["reveal_future"]

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True, args=["--force-color-profile=srgb"])
        try:
            browser_profile = {
                "browser_name": "chromium",
                "browser_version": browser.version,
                "playwright_version": __import__("importlib.metadata", fromlist=["version"]).version("playwright"),
                "headless": True,
                "viewport": {"width": 320, "height": 240},
                "device_scale_factor": 1,
                "locale": "en-US",
                "color_scheme": "light",
                "reduced_motion": "reduce",
                "capture_kind": "canvas-element-screenshot",
                "renderer_flags": ["--force-color-profile=srgb"],
                "python": platform.python_version(),
                "platform": platform.platform(),
            }
            browser_profile["profile_digest"] = _canonical_digest(browser_profile)
            html_digest = _sha(HTML.encode("utf-8"))
            velocity, velocity_captures = _run_pair(
                browser, "velocity", velocity_negative.rgba, velocity_positive.rgba,
                velocity_negative_next.rgba, velocity_positive_next.rgba,
                "tick", browser_profile, html_digest,
            )
            occlusion, occlusion_captures = _run_pair(
                browser, "occlusion", hidden_target.rgba, absent_target.rgba,
                hidden_revealed.rgba, absent_revealed.rgba,
                "reveal", browser_profile, html_digest,
            )
        finally:
            browser.close()

    captures = velocity_captures + occlusion_captures
    return {
        "schema": "ifs.pixel-token-browser.v0.3",
        "experiment": "PIX-003 — Pinned headless Chromium capture as visual measurement",
        "deterministic_fixture": True,
        "browser_profile": browser_profile,
        "html_sha256": html_digest,
        "capture_count": len(captures),
        "all_filevisor_receipts_verified": all(c.metadata["filevisor_receipt_verified"] for c in captures),
        "all_structural_vision_receipts_verified": all(c.metadata["structural_vision_receipt_verified"] for c in captures),
        "all_png_headers_qualified_by_vl64": all(
            c.vl64_ground["kind"] == "png"
            and c.vl64_ground["header_only"] is True
            and c.vl64_ground["width"] == WIDTH
            and c.vl64_ground["height"] == HEIGHT
            for c in captures
        ),
        "all_canvas_readbacks_exact": all(
            c.metadata["canvas_readback_exact"] for c in captures
        ),
        "all_screenshot_pixel_exact": all(
            c.metadata["pixel_exact_against_host_source"] for c in captures
        ),
        "screenshot_error_summary": {
            "max_abs_error": max(c.metadata["screenshot_max_abs_error"] for c in captures),
            "mean_abs_error": float(np.mean([c.metadata["screenshot_mean_abs_error"] for c in captures])),
            "max_mismatched_pixels": max(c.metadata["screenshot_mismatched_pixels"] for c in captures),
            "max_mismatched_channel_values": max(c.metadata["screenshot_mismatched_channel_values"] for c in captures),
            "max_screenshot_to_canvas_error": max(c.metadata["screenshot_to_canvas_max_abs_error"] for c in captures),
        },
        "velocity_pair": velocity,
        "occlusion_pair": occlusion,
        "captures": [
            {
                "name": c.name,
                "phase": c.phase,
                "metadata": c.metadata,
                "filevisor_receipt": c.filevisor_receipt,
                "vl64_ground": c.vl64_ground,
                "structural_vision_receipt": c.structural_vision_receipt,
            }
            for c in captures
        ],
        "interpretation_boundary": (
            "Local synthetic HTML canvas only. PNG bytes are preserved and VL-64 reports only header structure; "
            "Pillow supplies the separately identified RGBA decoder. DOM and accessibility remain separate "
            "observers. The host-side successor callback is invoked only by an explicit local click; hidden "
            "successor pixels are not embedded in the page DOM or script."
        ),
    }


def main() -> None:
    result = run_browser_experiment()
    output = Path(__file__).with_name("browser_results.json")
    output.write_text(
        json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
