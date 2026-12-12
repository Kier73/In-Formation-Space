# PIX-013 — Task-relative intervention-aware visual inquiry

PIX-013 composes existing work rather than adding another optimizer:

- PIX-010 provides the finite 64-state rendered-RGB Ground and
  intention-specific distinguishing relations.
- Trial 08 provides an exact finite-horizon planner for probes that both emit
  observations and may change the world state. It retains a Pareto frontier
  over expected/worst observation cost and intervention cost.
- PIX-013 adds a visual/accessibility adapter, a source-owning measurement
  host, and a blind resolver that reconstructs the answer from returned
  observations and the surviving candidate set.

## State-dependent action admission

Trial 08 now accepts an optional admissible Boolean on each state/probe
transition row. Legacy models that omit it retain the old default of true.
At each policy node, a probe is available only when it is admitted for every
still-possible world state. This is conservative: the planner cannot rely on
a hidden state to choose an operation that might be disabled in reality.
An earlier observation can narrow the candidate set so that the probe becomes
admissible on a later branch.

The visual fixture has two controls:

- Reveal target is always enabled.
- Step target is enabled only when the target is present and visible.

The planner therefore does not recommend Step while the initial state is
occluded. For the direction intention it first reveals the target, then steps
it. The second rendered frame distinguishes leftward from rightward motion.

## Three intentions, one initial frame

1. **Presence:** a single reveal is enough. Direction is not collected because
   it does not alter the requested answer.
2. **Trajectory direction, conditioned on presence:** the policy is
   reveal followed by step. Both observations are needed to distinguish the
   two trajectories under the action-availability contract.
3. **Direction when the target is absent:** no permitted visual action
   distinguishes the candidates. The planner returns unresolved within its
   depth bound and does not execute a measurement or fabricate an answer.

All four initial hypotheses have byte-identical 8×8 RGB frames. The declared
finite model contains query values and all transition possibilities, while
the measurement host alone receives the actual initial hypothesis. Its return
contains only visual and accessibility observations. The blind resolver
filters candidates and proves the query is constant at the terminal node.
Only a separate audit compares the resolved value with the source state.

## Cost and evidence boundaries

Observation acquisition and intervention costs remain separate exact rational
dimensions. This experiment uses symbolic units and a uniform finite-fixture
prior; neither is a measurement of latency, energy, risk, or physical effect.

Each emitted Trial-08 plan is independently reconstructed from its embedded
model. The measurement host runs every ready intention once per candidate.
The resolver checks method order, observation digests, branch identity,
candidate-state reconstruction, and query constancy. Altered or inconsistent
returns are refused.

The experiment is exact only for the declared finite PIX-010 model, synthetic
visual/accessibility projections, and bounded Trial-08 solver. It does not
establish universal visual semantics, physical observability, live browser
control, or completeness over unbounded worlds.

## Reproduce

~~~sh
python -m unittest discover \
  -s experiments/pixel_multifield/task_relative_inquiry \
  -p 'test_*.py' -v

python experiments/pixel_multifield/task_relative_inquiry/run_experiment.py \
  --output /tmp/pixel-013-task-relative-inquiry.json
~~~
