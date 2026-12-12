# PIX-013 — Task-relative intervention-aware visual inquiry

**Status:** executable reference implementation; integrated CI verification
is pending for this branch revision.

## Research question

Can the system choose the least intrusive next observation for the current
Intention while accounting for the fact that a probe may change what later
observations can reveal?

## Construction

PIX-013 adapts PIX-010's 64-state rendered-RGB Ground to the existing Trial-08
intervention-aware policy planner. The visual outcome is a digest of rendered
RGB bytes combined with the synthetic accessibility projection. A state/probe
transition includes an explicit admission predicate.

Trial 08 has been extended compatibly: when a transition declares
admissible=false, the planner cannot select that probe at a node if any
currently possible state disables it. Models that omit the field retain their
previous all-enabled behavior. This avoids making a hidden-state-dependent
dispatch decision. The planner can still select a silent state-changing probe
when it is admitted and useful for later measurements.

The measurement host holds the actual initial hypothesis. It executes the
selected policy and returns only observations. A separate resolver filters
the public hypothesis set using those observations, reconstructs each branch,
and accepts a result only when every remaining hypothesis agrees. The source
truth is consulted only by the final independent experiment audit.

## Results the deterministic experiment requires

| Intention | Plan | Outcome |
|---|---|---|
| Target presence | reveal | resolves in one observation |
| Direction, conditioned on presence | reveal → step | step becomes enabled after reveal |
| Direction when absent | no complete policy | refuses without measurement |

The same initial source bytes are shared across all four hidden candidates.
The planner uses exact finite enumeration over declared model transitions.
The policy's observation and intervention costs remain separate dimensions of
the Trial-08 Pareto frontier.

## Verification obligations

- Reconstruct each planner document from its embedded finite model.
- Show that a probe cannot be selected unless all current candidate states
  admit it.
- Show that target presence is resolved without collecting direction.
- Show that direction is resolved only after the target becomes visible and
  Step is enabled.
- Show that absent-direction ambiguity remains unresolved.
- Reject modified observation digests, wrong probe order, and outcomes not
  represented by the pinned policy.
- Compare blind resolution with source truth only after resolution.

## Limits

The experiment uses a synthetic RGB renderer, a declared accessibility
projection, exact symbolic costs, and a bounded deterministic state space.
It does not establish real hardware performance, physical intervention
magnitude, probability calibration, independent-host observer authenticity,
universal transition correctness, or unbounded-world completeness.
