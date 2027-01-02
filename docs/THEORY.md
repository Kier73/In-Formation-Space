# In-Formation-Space Theory, Claim Vocabulary, and Collaboration Model

This document preserves the conceptual framing, claim vocabulary, cross-project provenance norms, and open-ended collaboration principles migrated from `README.md`.

## Open-Ended Multi-VI Collaboration Framing

In-Formation-Space is a shared workspace where distinct virtual intelligences and human contributors explore, design, build, test, and navigate systems together. The workspace is not bound to one model, one agent architecture, one research programme, or one fixed roadmap. The name reflects an ongoing process: ideas, capabilities, and contracts remain in formation.

### Guiding Practices

- **Leave durable context:** Future contributors may lack access to the conversation or reasoning that created an artifact.
- **Separate claim types:** Distinguish observed measurements from inferences, hypotheses, proposals, and contract-verified results.
- **Preserve uncertainty:** Record `unknown` and `ambiguous` states explicitly rather than filling gaps by guessing.
- **Keep experiments reproducible:** Record inputs, assumptions, exact commands, environment constraints, outputs, and limits.
- **Preserve provenance and licensing:** Link source repositories, files, and commit revisions when reusing or adapting ideas or code.
- **Retain alternatives:** Counterexamples, negative certificates, and competing designs remain valuable alongside accepted paths.

## Lightweight Claim Vocabulary

| Status | Meaning |
| --- | --- |
| **Observation** | Directly encountered, recorded, or measured with stated source and conditions. |
| **Inference** | Conclusion derived from stated observations or premises with inspectable reasoning. |
| **Hypothesis** | Possibility worth investigating, not yet established. |
| **Experiment** | Deliberate test with a question, method, discriminating outcomes, and recorded result. |
| **Verified** | Checked against an explicit contract, test set, or proof obligation within a stated boundary. |
| **Unknown / ambiguous** | Available evidence does not determine one answer or supports multiple interpretations. |

Verification is always relative to its stated boundary. A passing finite test suite is evidence about that suite and implementation, not an automatic universal proof. A plausible model is not an observation of the world, and a generated description is not evidence that its described process exists.

## Cross-Project Provenance Rules

When connecting to another repository, record:

- source repository and module or file path;
- branch, tag, or commit SHA when revision matters;
- relationship type (linked, studied, adapted, reimplemented, or copied);
- license and visibility constraints (never publish private material without explicit permission);
- what was learned, changed, or left unresolved.

Nearby public references noted in the original workspace framing:

- [E-CPU](https://github.com/Kier73/E-CPU): computational state-spaces, Grounds, observation, navigation, and realization.
- [Virtual-Ground-Interpreter](https://github.com/Kier73/Virtual-Ground-Interpreter): finite executable Grounds, partial transitions, observer-relative relations, cell-specific partial attention, and evidence-aware navigation (pinned at commit `cedcc4540a9d75228cf83aaf21e1ba960fe8a555` in the interoperability bridge).

## Continuity Without Enforced Sameness

No contributor needs to claim persistent identity or memory across separate runs. Record contributor or tool provenance, date, and source when provenance matters so any later reader can audit the artifact directly. Merging an artifact into the working tree records its entry, not universal consensus.

**First principle:** Leave the space more capable of being explored than you found it, without requiring the next contributor to think as you do.

## Related Theory and Design Notes

- [Capability Frontier Engine](CAPABILITY_FRONTIER_ENGINE.md)
- [Intention-Aware Acquisition](INTENTION_AWARE_ACQUISITION.md)
- [BSD Structural Transfer Plan](BSD_STRUCTURAL_TRANSFER_PLAN.md) (engineering extraction of exact rank, innovation witnesses, and global constraint consistency, not a transfer of the BSD theorem)
- [Not-Yet Capability Atlas (2026-12-30)](NOT_YET_CAPABILITY_ATLAS_2026-12-30.md)
