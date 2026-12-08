# PIX-002 — Multifield, spatial, and temporal visual Grounds

PIX-002 composes colour, transparency, texture, shape, occlusion, motion, spatial relations, adaptive geometry, and temporal observation over an exact RGBA source sequence.

## Experiment contents

- **Visual Ground:** 1,152 full-factorial scenes (4 palettes × 4 textures × 3 silhouettes × 3 opacity levels × 4 motion directions × 2 occlusion orders), each with eight 48×48 RGBA frames.
- **Browser Ground:** a 15-scene one-factor sweep covering every declared value of all six fields, captured in one Chromium context (120 PNG frames). Encoded PNG identity and decoded-raster identity are separate.
- **Multifield observations:** chromatic, alpha, spatial-frequency, gradient-orientation, silhouette, temporal, and occlusion measurements.
- **Intention-relative acquisition:** greedy costed tree compared with a validation-qualified projection selector and untouched holdout.
- **Structural-Vision:** 2,688 RGBA multiscale patch units, 2,560 refinement edges, 2,352 temporal same-address edges, and 9,840 typed relations.
- **V.I.P:** Allen–Cahn morphogen-warped distances, sheaf H¹ edge reweighting with trophic floor, Physarum sparsification, WeakFormLocalRGAtlas, and KuramotoPLAM on image-derived phase traces.
- **FileVisor:** PNG bytes pass through the observe_range plan/evidence/result/receipt lifecycle with an append-only replay ledger.
- **VL-64:** exact encoded PNG bytes are observed as a generic byte Ground; its recognizer remains header-only. Pillow separately records decoded RGBA raster identity.
- **Headless Chromium:** explicit frame indices, no network resources, authentication, or wall-clock animation. DOM hit-testing is an evaluation-only sidecar.

## Reproduce

Python 3.11+, NumPy, Pillow, Playwright 1.57.0, and Chromium are required.

```sh
python -m pip install numpy Pillow playwright==1.57.0
python -m playwright install chromium
python experiments/pixel_multifield/unpack_sources.py
OPENBLAS_NUM_THREADS=1 python experiments/pixel_multifield/multifield_visual.py \
  --scenes 1152 --output pixel-multifield-results.json \
  --capture-dir pixel-multifield-browser-capture
OPENBLAS_NUM_THREADS=1 python -m unittest discover \
  -s experiments/pixel_multifield -p 'test_*.py' -v
```

The workflow checks out pinned upstream revisions, installs actual Structural-Vision, V.I.P, and FileVisor packages, imports pinned VL-64 modules directly, runs cross-repository conformance tests, executes the full experiment, and retains complete JSON results and PNG captures as a workflow artifact.

The unpacker applies one explicit, validated source correction to the bundled FileVisor test: the observer reports cumulative transferred bytes, so the assertion compares the sum of byte lengths rather than the number of frame requests.

## Pinned upstream revisions

| Repository | Revision | Reused capability |
|---|---|---|
| [Structural-Vision](https://github.com/Kier73/Structural-Vision/tree/bbf236e870e2a857082f276fd79ff1966aa3c65a) | `bbf236e870e2a857082f276fd79ff1966aa3c65a` | Modality-neutral Observation / Relationship and typed Ground, Intention, Receipt contracts |
| [V.I.P](https://github.com/Kier73/V.I.P/tree/797a56f83a38387efb5417b2e99b53aaf7554e5a) | `797a56f83a38387efb5417b2e99b53aaf7554e5a` | Morphogenesis, sheaf cleavage, temporal atlas, phase memory, Physarum |
| [FileVisor](https://github.com/Kier73/FileVisor/tree/27064b36f96ab363adb40b50ba02d324a0febfb7) | `27064b36f96ab363adb40b50ba02d324a0febfb7` | Bounded range and evidence/result/receipt lifecycle |
| [VL-64](https://github.com/Kier73/VL-64/tree/e3242bcf5cb51bd54b3b195f4b2148128169380d) | `e3242bcf5cb51bd54b3b195f4b2148128169380d` | Exact PNG byte Ground, header-only recognition, separate structural and observation digests |

## Interpretation boundary

The world is synthetic and engineered for six declared attributes, not general-purpose visual understanding. Chromium covers a 15-scene one-factor sweep, not all 1,152 interactions. V.I.P operators are measured candidates, not mandatory improvements; several lose to simpler baselines or disconnect the graph. No camera, public website, account, or authenticated remote browser session is involved.

See [the report](../../reports/PIXEL_MULTIFIELD_DYNAMIC_GROUNDS_V0_01.md) for full metrics and limitations.
