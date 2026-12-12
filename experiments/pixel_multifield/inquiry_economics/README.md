# PIX-014 — Empirical inquiry economics

PIX-014 adds measured acquisition economics to PIX-013 without allowing time
measurements to become evidence about the world or a proxy for intervention
risk.

## Composition

- PIX-010 supplies the 64-state rendered-RGB Ground and source lineage.
- PIX-013 supplies task-relative inquiry, state-dependent action admission,
  and blind resolution.
- Trial 08 supplies exact bounded policy search and a four-dimensional
  Pareto frontier.
- Observation Path supplies OperationSpanRecorder, validated operation
  spans, exact p90 cost profiles, and EmpiricalProbeCostModel.

Three method IDs are explicitly bound to three synchronous call boundaries:
reveal, step_full, and step_roi. Nine successful samples per method are
recorded in one clock actor/segment. Only the exact p90 nanosecond profiles
from those source spans can calibrate the corresponding probe costs.

## Full-frame versus region-of-interest capture

After reveal, the direction task can use either a full 8×8 RGB frame or a
task-relevant five-pixel segment of row 3 containing both possible one-step
target positions. Both are different observation methods over the same
transition. Their returned byte projections distinguish the same two
trajectory candidates. The planner uses the measured p90 acquisition cost to
select the cheaper admissible method in that run.

The ROI contract is explicit and finite: it covers the two positions in this
fixture. It is not a general object detector or a promise that arbitrary
regions preserve relevant information.

## Separation of dimensions

Measured nanoseconds replace only the Trial-08 observation_cost. The
transition's intervention cost remains a separately declared symbolic unit.
A longer call is not automatically a more dangerous action; a fast action is
not thereby safer. Runtime latency is also not proof that returned pixels are
truthful or that an operation is authorized.

No fallback is invented when measurement is missing, regressed, under-sampled,
or bound to another clock segment. The bridge requires at least five
successful samples, one clock actor/segment, an explicit method-to-operation
binding, and reconstructable source spans.

## Reproduce

~~~sh
python -m unittest discover \
  -s experiments/pixel_multifield/inquiry_economics \
  -p 'test_*.py' -v

python experiments/pixel_multifield/inquiry_economics/run_experiment.py \
  --samples 9 \
  --output /tmp/pixel-014-inquiry-economics.json
~~~
