# `ifs_verify` — Unified Verification Spine for In-Formation-Space

Zero-dependency Python standard-library package and CLI consolidating the strongest shared wire-format codecs and clean-room verifiers in `In-Formation-Space`:

$$\mathcal{V}_{\text{IFS}} = (\mathcal{C}_{\text{meta}}, \mathcal{T}_{\text{v2}}, \mathcal{E}_{\text{enc}}, \mathcal{Q}_{\text{vld}}, \mathcal{J}_{\text{aog}})$$

| Component | Source Module | Governing Contract |
|---|---|---|
| Canonical Metadata v1 | `formats/canonical_metadata_v1.py` | Safe integers ($\|n\| \le 2^{53}-1$), zero floats, ASCII keys, single trailing LF |
| Temporal Coordinate v2 | `formats/temporal_coordinate_v2.py` | Lossless arbitrary-width integers + IEEE-754 binary64 hex frames/spans |
| Encounter Envelope & Causal Graph | `formats/encounter-envelope/` | Observation/interpretation decoupling + causal DAG anachronism/cycle checks |
| VLD Independent Verifier (`VIV-001/002`) | `bridges/vld-independent-verifier/` | Zero-producer-import `ed25519-rfc8032` & `hmac-sha256` $2q > N$ quorum + continuity chains + SNC/precision verification (Python + Node.js) |
| Event-Chain & AOG-007 Auditor | `experiments/adaptive-observer-genome/audit_aog007.py` | Append-only SHA-256 hash chain ($h_0 = 0^{64}$) + revision-aware streaming recovery audit |

## CLI Usage

```bash
python -m ifs_verify selftest
python -m ifs_verify registry
python -m ifs_verify canonical-check path/to/doc.json
python -m ifs_verify envelope path/to/envelope.json
python -m ifs_verify vld-bundle path/to/bundle.json --node
python -m ifs_verify event-chain experiments/adaptive-observer-genome/results/aog007.json
```

## Tests

```bash
python -m unittest ifs_verify/test_ifs_verify.py -v
```
