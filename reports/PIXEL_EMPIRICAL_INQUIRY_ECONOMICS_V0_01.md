# PIX-014 — Empirical inquiry economics

**Status:** executable reference implementation; integrated CI verification
pending for this branch revision.

## Research question

Can the visual inquiry planner substitute empirical acquisition costs for
symbolic guesses without contaminating observation evidence, intervention
costs, or action admission?

## Construction

PIX-014 explicitly binds three methods to synchronous operation boundaries:
reveal followed by full RGB capture, one-step full-frame capture, and one-step
region-of-interest capture. Nine samples are measured for each under the same
monotonic clock actor and segment. The existing Observation Path bridge
validates every span, reconstructs the p90 distribution from those source
spans, enforces a minimum of five successful samples, and retains the source
span digests and binding/model digests.

Trial-08 receives the calibrated p90 integer nanoseconds as its
observation_cost dimension. Its intervention cost is unchanged and remains
an explicit symbolic transition field. The ROI observation captures only
row 3, columns 2–6, while full-frame capture hashes all RGB bytes. Both expose
the left/right one-step target distinction in this finite fixture.

## Required results

- The selected trajectory acquisition is the cheaper of full-frame and ROI
  capture according to measured p90 cost in that run.
- Presence still resolves with a reveal only.
- Direction resolves with reveal and the selected admissible capture.
- Direction in the absent-target case remains unresolved; no disabled probe
  is selected.
- The blind resolver accepts only source-reconstructable observation events
  whose digests, method order, and policy branches match.
- Intervention cost remains independent of measured duration.

## Limits

The measurement is a local synchronous Python callable boundary around a
synthetic renderer/transition adapter. It is not browser end-to-end latency,
hardware sensor latency, CPU-only time, energy, safety or physical risk.
Nine samples are a small descriptive profile, not a stable performance
benchmark. The policy is exact only over the finite declared PIX-010 model
and the bounded Trial-08 solver.
