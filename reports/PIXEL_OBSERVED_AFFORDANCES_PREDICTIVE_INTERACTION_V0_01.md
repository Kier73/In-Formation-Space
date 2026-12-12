# PIX-011 — Observed Affordances and Predictive Interaction

**Status:** merged into main via PR #431; all PIX-011 tests, the standalone
experiment, and the integrated PIX-001–PIX-011 workflow passed on
12 December 2026.
**Lineage:** PIX-004 observed affordance candidates → PIX-005 action/effect
lifecycle → PIX-009 source-bound adaptive observation → PIX-010
Intention-conditioned predictive distinctions → PIX-011 observed interaction.

## 1. Research question

Can a system derive candidate actions from a rendered interface, retain the
spatial and source evidence that made those actions available, predict their
successor observations under a declared action model, and use discrepancies
to request a narrowly scoped increase in visual resolution?

PIX-011 reuses the existing PIX-004 browser capture and candidate contract,
PIX-005's ActionLifecycle/EffectReceipt, and PIX-009's ObservationUnit and
AdaptiveTokenizer. It does not create a second action lifecycle or token
system.

## 2. Observed affordance formation

The offline Playwright fixture is captured through PIX-004's
\`capture_affordances\` adapter. It independently retains:

- full rendered PNG digest;
- DOM snapshot digest;
- accessibility snapshot digest;
- a board-only raster digest and marker measurement;
- visible button role, accessible name, enabledness, stable control ID and
  operation mapping.

Visible control bounding boxes are measured from the browser and converted
into pairwise relations such as \`left_of\`, \`right_of\`, \`same_row\`,
\`above\`, and \`overlaps\`. These relations have their own digest bound to
the candidate and frame.

The fixture contains:
- an enabled Reveal target button;
- a Step target button initially disabled and enabled only after reveal;
- an explicitly disabled button;
- an enabled but unmodelled external-navigation button;
- a custom role=button control with unknown enabledness;
- a hidden decoy control.

Only the first two have locally admitted action models. The presence of a
visible control or a data-action label does not grant execution authority.

## 3. Revision-bound action admission

PIX-004's ActionCandidate and SnapshotStamp are reused directly. Admission
requires exact source, Ground, Intention revision, source revision, and
frame digest equality, plus explicit enabledness.

A separate regression advances the fixture's private source revision without
changing rendered pixels, DOM, or accessibility. The old candidate is refused
as \`stale_source_revision\`. This demonstrates why visual equality alone
cannot authorize reuse of a previous action candidate.

The action model registry is an explicit local allow-list:

| Operation | Observed precondition | Predicted successor |
|---|---|---|
| reveal | Target is not visible; status is Target occluded | Target becomes visible; status becomes Target revealed |
| step | Target is visible and its current column is measurable | Target moves one column right; status names the predicted column |

The model digest is separate from the DOM's operation label. Unknown
operations are refused before dispatch, and controls with unknown enabledness
are not treated as enabled.

## 4. Predict, act, observe

Each admitted action follows the PIX-005 lifecycle:

1. admit the exact candidate;
2. record dispatch request and local receiver acceptance;
3. execute the matching control in the offline browser fixture;
4. read the new source revision and capture successor PNG, DOM,
   accessibility, and board-raster evidence;
5. record an EffectReceipt for the fixture's observed effect;
6. require the successor SnapshotStamp to match the committed source revision
   and original Intention;
7. commit and publish the result through FileVisor's existing OperationLedger
   and ArtifactStore.

The action effect and the model prediction are deliberately separate.
A browser action can have committed while its observed successor contradicts
the model's prediction. In that case the lifecycle records the committed
effect and publishes the residual as a result; it does not relabel the
prediction as correct.

## 5. Fault injection and selective refinement

The baseline fixture advances the target by one cell. A second fixture
injects successor drift: the same Step target affordance advances it by two
cells, while the declared action model predicts one.

The predictor expects column 4; raster observation finds column 5. The
disagreement is detected from rendered board pixels, not a hidden JavaScript
position variable.

The residual localizes two cells: the predicted cell and observed cell.
PIX-009's AdaptiveTokenizer first coalesces the eight board cells into coarse
source-linked tokens with a four-cell cap. Only the coarse token containing
both residual cells is refined to one-cell child tokens. Refinement must
reproduce the parent token's exact source-unit IDs, order, evidence references
and frame digests. Every child token verifies its digest.

The reference result records:
- predicted and observed cell;
- parent token ID and its member cells;
- refined child token IDs, cell positions and marker-strength measurements;
- exact member coverage and the number of unaffected parent tokens left coarse.

## 6. Acceptance conditions

The experiment fails unless:

1. rendered PNG, DOM and accessibility evidence are captured;
2. visible controls receive spatial relations;
3. hidden controls are excluded;
4. disabled and unknown-enabledness controls are refused;
5. unmodelled operations are not dispatched;
6. the stale candidate is refused even when all visual channels are unchanged;
7. baseline reveal and one-step predictions match observed successors;
8. injected two-step drift is detected from raster evidence;
9. only the residual-containing coarse token is refined;
10. all refined tokens verify and exactly partition the parent members;
11. both local action effect lifecycles reach FileVisor publication.

## 7. Scope and limitations

PIX-011 is a deterministic, offline Playwright fixture with an explicit
two-operation action model and an 8-cell visual board. It does not discover
general action semantics from arbitrary websites, infer a user's intent,
execute external browser actions, or establish authenticated authority for
remote effects.

The \`data-action\` attribute is only a candidate operation label. It is not
trusted as an executable command; the explicit model registry and exact
precondition checks gate all fixture dispatches.

Spatial relations are derived from measured browser bounding boxes. Marker
location is derived from the board screenshot's pixels. DOM and accessibility
snapshots provide separate evidence channels. These channels are not assumed
to be independent confirmations merely because they are represented
separately.

FileVisor persists the lifecycle for this local fixture. Its journal and
artifact ledger do not make arbitrary external effects transactional or
exactly-once. A production executor would additionally require receiver
authentication, source-authority policy, idempotency or effect-owner
reconciliation, and recovery tests against the real application boundary.

## 7.1 Verified run and measured result

The final branch-head integrated workflow passed on 12 December 2026:

- [GitHub Actions run #48910571809](https://github.com/Kier73/In-Formation-Space/actions/runs/48910571809):
  all 36 workflow steps completed successfully, including PIX-001 through
  PIX-011, the 1,152-scene Chromium regression, and evidence retention.
- The PIX-011 regression suite and standalone experiment both passed.
- Experiment result digest:
  `c30bf3bf7549b519a4b7a02c30f196d85fa06419cb566de2b1245f82cfa88f4b`.
- The drift trial predicted target column 4 and the fresh board-raster
  observation found column 5. The mismatch was detected and the parent token
  containing cells 4–7 was refined to verified single-cell children.
- All PIX-011 acceptance conditions were true: baseline predictions matched,
  injected drift was detected, localized refinement verified, action
  lifecycles published, unsupported action refused, and stale candidate
  refused despite unchanged visible channels.
- Combined evidence artifact:
  `pixel-multifield-ground-run`, 846,035 bytes,
  SHA-256
  `be6998918ec9bc113da14da3e92511caf54b403965cf24744a301968d90c1e19`.

The workflow is the verification record for this fixture and its integrated
regressions, not a general browser-agent accuracy or remote action guarantee.

## 8. Reproduction

From the repository root after installing the pinned dependencies used by the
PIX multifield workflow:

~~~sh
python -m unittest discover \\
  -s experiments/pixel_multifield/observed_affordances \\
  -p 'test_*.py' -v

python experiments/pixel_multifield/observed_affordances/run_experiment.py \\
  --output /tmp/pixel-011-observed-affordances.json
~~~

The integrated PIX multifield workflow runs both commands and retains the
PIX-011 JSON result alongside prior pixel and browser evidence.

## 9. Next frontier

Replace the fixture's explicit action semantics with a typed action-model
proposal process that consumes only admitted affordance evidence. A proposed
model must carry its own version digest, required preconditions, expected
successor predicates, and a verifier contract. The verifier should compare
the independent successor observation against those predicates and preserve
unresolved or contradictory results rather than promoting a plausible
prediction to fact.

The next experiment should also compose affordances across multiple observers:
a visual lane can propose spatial availability, an accessibility lane can
propose role/name/enabledness, and a verifier can require compatible
source/Ground/Intention lineage before any action becomes dispatchable.
