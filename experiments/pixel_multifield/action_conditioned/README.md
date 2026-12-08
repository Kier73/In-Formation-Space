# PIX-003 — Action-conditioned visual sufficiency

PIX-003 composes real headless-browser rendering with In-Formation-Space's existing finite transition-congruence checker and partition refiner. It does not create another congruence algorithm.

## The counterexample

The local HTML fixture has six finite controller states:

- `initial-red`, `initial-blue`, `staged-red`, and `staged-blue` all render identically. The visible frame cannot even tell whether the staging click has already occurred.
- `result-red` and `result-blue` finally render different visible outcomes.

The hidden route and staged flag are held in a JavaScript closure. Neither is reflected in pixels, DOM markup, or the accessibility tree until the second action. Both hidden route states receive the same action sequence:

1. Click **Stage action**. The hidden staged flag changes, but all three current observations remain identical.
2. Press **ArrowRight**. The hidden route is now rendered, separating red from blue.

Chromium captures all six states and all 12 state/action transitions in one offline, fixed-profile browser context. Every post-action screenshot, decoded RGBA digest, DOM snapshot, and accessibility snapshot is checked against the declared successor state.

## Existing IFS algorithm reused

The pipeline imports `bridges/observation-equivalence/transition_congruence.py`:

- Current-view equivalence induces three classes: one block containing all four initial/staged controller states, plus the two separately visible result states.
- The existing checker finds that this partition is not a transition congruence.
- The existing refiner first separates the staged red/blue states, then propagates that split backward to the initial red/blue states. It also recovers the fact that the staging action occurred, even though that event left no current-frame trace.
- The fixed-point quotient contains six classes after two refinement rounds.

The same starting state pair is equal under current observation and a one-action continuation, but unequal under two-action traces. This is the concrete visual example of why task sufficiency and transition congruence are different contracts.

## Cross-repository composition

- **Structural-Vision:** one GroundSpec, per-state SourceRef/RepresentationRef, and two ObserverIntentions with digest-bound ObservationReceipts. The first Intention requests current-view equivalence with no actions; the second requests navigation sufficiency for the declared two-action alphabet and horizon.
- **FileVisor:** action transitions are appended to its actual binary JournalWriter and then independently verified/replayed with JournalReader. The journal is observational; replay does not execute the action.
- **Chromium / Playwright:** supplies exact viewport PNG bytes, decoded RGBA, DOM outerHTML, and accessibility snapshots. The browser profile is pinned in the result.
- **In-Formation-Space:** the finite congruence checker/refiner is used directly, preserving its finite-state/action/test scope.

V.I.P's continuous geometry and phase-memory operators are not forced into this experiment: the question here is exact discrete action congruence over a closed finite controller, not approximate geometric prediction. PIX-002 already measured those operators as candidates and documented their tradeoffs.

## Reproduce

Python 3.11+, Pillow, Playwright 1.57.0, Chromium, Structural-Vision and FileVisor are required.

```sh
python -m pip install Pillow playwright==1.57.0
python -m playwright install chromium
python experiments/pixel_multifield/action_conditioned/action_conditioned_visual.py \
  --output-dir pixel-action-conditioned-run
python -m unittest discover \
  -s experiments/pixel_multifield/action_conditioned -p 'test_*.py' -v
```

The PIX-002 CI workflow installs the pinned upstream packages and runs this experiment as a new required gate. Its complete JSON, PNG captures, FileVisor journal and checkpoint are retained as the workflow artifact.

## Scope

This is an exact witness over six explicitly supplied states, two local actions, one browser profile, and a fixed two-step horizon. It is not a proof about arbitrary web applications, unlisted actions, remote sites, dynamic network responses, or all possible continuations. The browser capture is local and offline; no authentication, external submission, or user data is involved.
