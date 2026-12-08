# PIX-003 — Headless Chromium as a Visual Measurement Provider

**Status:** Executed successfully on pinned dependencies. PIX-003 CI run #48120500426 passed all seven browser tests and uploaded eight capture records.  
**Date:** 8 December 2026.  
**Research sequence:** PIX-001 visual Ground proposal and token ablations; PIX-002 chromatic scene / cross-repository dynamics; PIX-003 real renderer observation.

## 1. Research question

Can a browser be treated as a visual measurement provider whose output is not merely a screenshot, but a bundle of independently scoped observations—source bytes, decoded raster, spatial patches, DOM structure, accessibility semantics and action-conditioned successor frames?

The target is a precise separation:

- the browser renderer produces a frame;
- FileVisor binds exact captured PNG bytes to a source revision and receipt;
- VL-64 preserves byte-ground identity and may recognize a format header without pretending to decode the image;
- Pillow decodes the PNG into an RGBA raster under a separately identified decoder;
- Structural-Vision binds the source, derived representation, Ground, Intention, realizer and receipt;
- DOM and accessibility snapshots remain independent observers;
- hidden host state is not included in the document or its present observations.

## 2. Local fixture and renderer profile

The fixture is a local HTML document with a 128×128 canvas, one generic action button and one live status output. It loads no remote resources. The canvas receives exact RGBA8 sample arrays using \`ImageData\`; it does not draw text, shapes or transformed image elements that could introduce antialiasing into the raster sample.

Playwright launches headless Chromium with an sRGB renderer flag. The context declares a 320×240 viewport, device-pixel ratio 1, locale \`en-US\`, light colour scheme and reduced motion. The script records the actual browser and Playwright versions plus the complete renderer profile digest. Captures are element screenshots of the canvas and are expected to be exactly 128×128.

This is a controlled browser-renderer experiment, not a live web browsing benchmark.

## 3. The page never receives the hidden future

The page source is identical across twin states. It has no hidden velocity, target-existence label, future PNG or future raster data. A Python host callback owns the successor state. The current page calls that callback only after the user-visible local action button is clicked.

Two pairs test this boundary:

### 3.1 Opposite velocity

Two worlds place the target at the same current coordinates but retain opposite hidden velocities. Their first canvas screenshots, DOM digests and accessibility digests must be identical. After the same \`tick\` click, the host returns successor rasters with the target shifted in opposite directions. The canvas pixels must differ while the DOM and accessibility outputs remain equal.

### 3.2 Hidden versus absent target

Two worlds show the same fully occluded current raster: one contains a target behind the opaque region, the other contains no target. Current screenshot, DOM and accessibility must agree. After the same \`reveal\` click, the host returns two successor frames: one exposes the target and the other does not. Again, pixels should differ while the page structure remains the same.

These examples formalize a subtle point: a browser page's DOM may be unchanged even when the visual scene changes, and a screenshot may be identical even when a future action reveals different hidden states. The browser observer is not entitled to infer what its current evidence cannot distinguish.

## 4. Exact evidence and interpretation

Each of the eight canvas captures has four separate observation products:

1. **PNG source bytes:** FileVisor's existing \`observe_range\` path accepts a complete in-memory range, reports actual byte/request counts, and emits a verifiable receipt. The source uses a synthetic URL only as a local identity label; no network request occurs.
2. **Byte Ground:** VL-64's existing \`ground_for_capture\` identifies the PNG signature and IHDR dimensions and produces source Ground / observation digests. \`header_only=true\` and \`decode_scope=PNG-IHDR-not-verified-image-decode\` are required. The PNG pixels are not claimed to be decoded by VL-64.
3. **Canvas backing-store readback:** Chromium's `getImageData` returns the exact RGBA8 samples originally supplied to `putImageData` for all eight captures. This path is separately digested and checked against the host fixture.
4. **Compositor screenshot raster:** Playwright's canvas-element screenshot is decoded by Pillow to RGBA8. The PNG bytes decode consistently, but the compositor screenshot does **not** equal the backing-store samples in this pinned renderer: maximum absolute channel difference 142, mean absolute error 8.374954, up to 1,536 differing pixels and 4,608 differing channel values per capture. The Structural-Vision receipt binds the exact PNG-to-RGBA decode and its derived chromatic patches; the compositor-to-backing-store difference is recorded separately as a renderer diagnostic, not silently treated as exact equality.

DOM structure/text and accessibility snapshots are separately digested. They are compared across twin pages without being smuggled into the pixel vector.

## 5. Pinned dependencies and tests

The new workflow checks out exact revisions of Structural-Vision, FileVisor and VL-64; installs pinned Python, NumPy, Pillow and Playwright dependencies; installs Chromium; runs the existing GSM geometry test used to generate the source scene; performs the browser captures; runs PIX-003 assertions; and uploads \`browser_results.json\`.

The tests require:

- pinned renderer profile fields and a recorded actual browser version;
- eight complete PNG captures;
- eight valid FileVisor receipts and eight VL-64 header-only PNG views;
- eight verified Structural-Vision receipts;
- exact 128×128 raster equality to the host fixture;
- same-current pixel, DOM and accessibility equivalence for both pairs;
- divergent future pixels with unchanged DOM/accessibility after the same \`tick\` or \`reveal\` action;
- an explicit assertion that future state is held by the host and is not embedded in page source or DOM.

## 6. Limitations and next step

- The fixture is local HTML and synthetic RGBA frames. It does not establish reliability on arbitrary websites.
- The FileVisor source adapter is an in-memory byte source exercising the real range observer and receipt path; no real HTTPS request is made.
- VL-64 remains a byte Ground provider and PNG-header observer, not a pixel decoder.
- Pillow is the declared raster decoder; its version is recorded.
- DOM and accessibility evidence here are structural snapshots, not a complete semantic or application-state model.
- The canvas backing store is exact, but the compositor screenshot differs from it under this pinned Chromium profile. The measured error is retained; its cause is not attributed to a single renderer stage in this experiment.
- Browser rendering is pinned and constrained, but this first experiment does not yet vary DPR, fonts, viewport, colour profile or animation to study renderer-induced observation equivalence.
- Actions are limited to local in-memory \`tick\` and \`reveal\` state changes. No external navigation, login, form submission or side-effecting action is performed.

The next extension should introduce controlled renderer perturbations—DPR, viewport, CSS scale, font availability and colour profile—and determine which transformations preserve each declared Intention. Only after this local qualification should FileVisor's headless runtime be extended to remote pages with explicit source allowlists and separate capture versus action authority.
