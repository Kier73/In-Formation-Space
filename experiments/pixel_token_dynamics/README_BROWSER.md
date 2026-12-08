# PIX-003 — Headless Chromium as a visual measurement provider

PIX-003 carries the PIX-002 synthetic visual Ground through a real headless Chromium renderer and returns exact browser captures to the existing observation stack.

## Composition

| System | Existing capability reused | PIX-003 responsibility |
|---|---|---|
| Playwright / Chromium | Local headless page, canvas rendering, click and screenshot | Pinned renderer profile, actual PNG capture, DOM and accessibility snapshots |
| FileVisor | \`observe_range\`, \`RangeObservation\`, immutable range receipts | Exact complete PNG byte observation from an in-memory local source adapter |
| VL-64 | Generic byte Ground and PNG header identification | Preserve source PNG byte identity and explicitly limit interpretation to PNG IHDR |
| Pillow | PNG decoder | Decode captured PNG into a distinct RGBA8 raster observation |
| Structural-Vision | Canonical source / representation / Ground / Intention / realizer / receipt contracts | Bind source PNG bytes to decoded raster and derived chromatic patch representation |
| In-Formation-Space | PIX-002 RGBA scene and exact future-frame witnesses | Generate identical-current / divergent-future pairs for two different Intentions |

No remote website is loaded. The fixture is local HTML with one canvas, one button and one live status output.

## Renderer profile

The workflow pins Python, NumPy, Pillow, Playwright and the Chromium browser installed by Playwright. Each capture record includes the actual Chromium and Playwright versions, headless mode, viewport, device-pixel ratio, locale, colour scheme, reduced-motion setting, renderer flag, and a digest over that profile.

The canvas uses an explicit 128×128 RGBA8 backing store, sRGB context, and CSS size 128×128. The page viewport is 320×240 at device scale factor 1. The screenshot is taken from the canvas element only; the DOM and accessibility snapshot are captured separately.

## Hidden-state isolation and interventions

The page source and DOM do not contain hidden velocity, object-presence labels, or future image bytes. Python host callbacks supply the current initial raster and, only after a local button click, the successor raster.

Two twin pairs are evaluated:

- **Velocity:** opposite hidden velocities render identical current pixels. The same \`tick\` action produces different successor pixels. DOM and accessibility remain identical.
- **Occlusion:** a hidden target and an absent target render identical current pixels behind an opaque surface. The same \`reveal\` action produces different successor pixels. DOM and accessibility remain identical.

This separates visual evidence from browser structure and from host-side latent state. It also ensures the act of measuring the page cannot retrieve the future frame before the intervention.

## Four distinct observation products

For each of eight screenshots:

1. **FileVisor** observes the complete PNG bytes through \`observe_range\` and emits a verified immutable receipt with exact byte, request, and resource counts.
2. **VL-64** identifies PNG signature/IHDR and records the source Ground and capture observation digests. Its \`header_only\` and \`PNG-IHDR-not-verified-image-decode\` fields are asserted; VL-64 is not asked to decode pixels.
3. **Canvas backing store:** Chromium `getImageData` returns the original RGBA8 samples exactly for all eight captures. Its digest and exactness check are separate from the screenshot.
4. **Pillow compositor decode:** Pillow decodes the PNG screenshot to RGBA8 and Structural-Vision binds that exact PNG-to-raster interpretation, chromatic feature representation, Intention, realizer and FileVisor witness into a verified receipt. The compositor screenshot differs from the backing-store samples in this pinned profile: max absolute channel error 142, mean absolute error 8.374954, up to 1,536 mismatched pixels and 4,608 mismatched channel values. This is retained as a renderer diagnostic rather than conflated with the exact canvas readback.

DOM structure/text and accessibility snapshots have independent digests and are never merged into the pixel feature vector.

## Verified run

[GitHub Actions run #48120500426](https://github.com/Kier73/In-Formation-Space/actions/runs/48120500426) passed all seven browser tests. Chromium 140.0.7339.16 and Playwright 1.55.0 were recorded. All eight FileVisor receipts, VL-64 header-only PNG observations, Structural-Vision receipts, exact canvas readbacks, and both action-conditioned visual distinctions verified. The result artifact \`pix-003-headless-browser-ground\` (ID \`16195556116\`) expires 7 January 2027.

## Reproduction

From the In-Formation-Space root:

\`\`\`sh
python experiments/pixel_token_dynamics/run_browser_experiment.py
python -m unittest discover -s experiments/pixel_token_dynamics -p 'test_browser_capture.py' -v
\`\`\`

The pinned GitHub Actions workflow installs Chromium, checks out the exact Structural-Vision, FileVisor and VL-64 commits, runs the experiment, and uploads \`browser_results.json\`.

This is a deterministic local browser fixture, not a claim about arbitrary websites. It does not include authentication, external network resources, downloads, form submissions, or non-idempotent actions.
