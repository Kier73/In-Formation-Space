# PIX-011 — Observed affordances and predictive interaction

PIX-011 reuses PIX-004's observed browser affordance capture, PIX-005's
revision-bound action lifecycle, and PIX-009's adaptive tokenizer.

The experiment runs a local offline Playwright interface with visible, disabled,
unknown-enabledness, unmodelled, and hidden controls. Candidate actions retain
the exact PNG/DOM/accessibility frame stamp, accessible name, enabledness,
browser geometry, and pairwise spatial relations.

Only the explicit local \`reveal\` and \`step\` models can dispatch. Each model
declares its precondition and expected successor. A successful local action
records its PIX-005 effect receipt, captures the new browser state, verifies
the successor revision, and commits/publishes through FileVisor.

The fault-injected trial makes \`step\` move two cells although the model predicts
one. PIX-011 detects the discrepancy using board screenshot pixels, then
refines only the coarse PIX-009 token containing the predicted and observed
cells. Exact member coverage and child-token digests are checked.

## Reproduce

~~~sh
python -m unittest discover \\
  -s experiments/pixel_multifield/observed_affordances \\
  -p 'test_*.py' -v

python experiments/pixel_multifield/observed_affordances/run_experiment.py \\
  --output /tmp/pixel-011-observed-affordances.json
~~~

## Limits

This is an offline deterministic fixture, not a general-purpose UI agent or
remote action executor. The action model is explicit, not learned. FileVisor's
local journal records the fixture lifecycle but does not guarantee
exactly-once effects in arbitrary external systems.
