# Cell-0 interoperability bridge

This bridge makes the Intelligent Emulation Cell-0 public signaling surface discoverable by the wider Virtual Layer ecosystem without replacing Cell-0's native architecture or pretending that its public capability atlas is already a set of executable `vl.capability-envelope.v1` exports.

## Pinned source

- Repository: [Kier73/Intelligent-Emulation](https://github.com/Kier73/Intelligent-Emulation)
- Revision: `5c4c8414b03658db037cdfb16c78c81328cfaf3b`
- Public surface root: `A_Infra/distribution/cell_surface/public/`
- Agent card: `.well-known/agent.json`
- MCP card: `.well-known/mcp.json`
- Proof index: `proofs/index.json`
- Artifact index: `artifacts/index.json`
- Runtime capability atlas: `system/capability_atlas.json`
- Agent continuity architecture: `system/agent_continuity_architecture.json`
- Feed and cell graph: `feed.json`, `cells.json`
- Cross-descriptor summary: `cell_surface_summary.json`

The pinned surface reports 84 runtime capability rows and 801 indexed source surfaces. These are inventory counts, not counts of independently executable cross-repository operations.

## Adapter behavior

`ifs_verify/cell_surface_adapter.py` verifies the Cell-0 descriptor graph before projecting anything:

1. Verify the schema identity of all nine public descriptors.
2. Recompute the BLAKE2b-256 descriptor/index/architecture/feed/graph digests and the capability atlas's two-stage digest basis (runtime capability basis plus ordered source-file digests, scan summary, and subsystem projection) using Cell-0's exact canonical JSON rules.
3. Recompute the BLAKE2b-128 digest of every feed event.
4. Recompute the summary digest over the exact summary fields used by the Cell-0 producer.
5. Verify summary-to-descriptor and agent-card-to-index cross-references.
6. Verify the cells graph's architecture reference and the capability/artifact/proof row counts.
7. Project runtime capability rows and architecture edges into deterministic, source-pinned candidate records.

A mismatch refuses the entire projection. The adapter does not silently repair stale digests, infer a missing contract, or convert a public description into execution authority.

## Claim and authority boundaries

- A runtime atlas row is `SURFACE_DECLARED_CANDIDATE`, not a native capability-envelope export.
- An architecture edge retains Cell-0's original `claim_class`, governing mathematics, and proof gate. `planned_or_supported_transform` is not silently upgraded to `implemented_projection`.
- `implemented_projection` describes the producer's stated architecture classification; it is not an independent runtime receipt from this adapter.
- The original public artifact and proof rows are preserved with their claim classes and digests.
- The output explicitly states that typed contract compatibility, execution receipts, and native envelope export have not been established.

This preserves the exact 15-key `vl.capability-envelope.v1` discipline for any future exported capability. The adapter output has its own schema, `vl.cell-surface-interop-candidates.v1`, and is only an observation/candidate artifact.

## Validation and output

The Synaptic Bus workflow checks out the exact Cell-0 source revision, runs the adapter unit tests, validates the real published surface, and retains `CELL0_INTEROP_CANDIDATES.json` as a workflow artifact.

Local reproduction:

```bash
python -m unittest ifs_verify.test_cell_surface_adapter -v
python -m ifs_verify.cell_surface_adapter \
  --surface-root Intelligent-Emulation-main/A_Infra/distribution/cell_surface/public \
  --source-repository Kier73/Intelligent-Emulation \
  --source-revision 5c4c8414b03658db037cdfb16c78c81328cfaf3b \
  --output CELL0_INTEROP_CANDIDATES.json
```

The next stage is to join these candidates to the existing frontier-binding audit by exact source revision, artifact path, and callable identity, then identify typed contract adapters and independent execution tests. Candidate relations should become executable only through those existing evidence paths.
