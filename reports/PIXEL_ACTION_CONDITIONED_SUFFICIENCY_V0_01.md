# PIX-003 — Action-conditioned visual sufficiency

**Status:** Verified in the pinned cross-repository CI workflow (PIX-001: 5/5 tests; PIX-002: 18/18 tests; PIX-003: 9/9 tests; full 1,152-scene run and evidence artifact upload passed).  
**Date:** 8 December 2026.  
**Lineage:** PIX-001 exact pixel Grounds → PIX-002 multifield/temporal visual Grounds → IFS finite transition congruence.

## 1. Question

Can two states be safely merged because their present visual observations are identical, when the intended computation will continue through actions?

No. Present-frame equality can be sufficient for a current-view task and still be unsafe for a navigation task. PIX-003 instantiates this distinction in a real, local headless browser and feeds the measured observations and action transitions into the existing IFS transition-congruence machinery.

## 2. Minimal browser counterexample

A tiny offline page has a visible button labelled **Stage action** and a blank output region. A hidden route variable (`red` or `blue`) lives only in a JavaScript closure. It does not affect the page's initial pixels, DOM, or accessibility tree.

The six declared controller states are:

- `initial-red`, `initial-blue`, `staged-red`, and `staged-blue` are all visually and structurally identical
- `result-red` and `result-blue` are visibly distinct final states

The same action alphabet is applied to every state:

- `stage_click`: click the visible button; set the hidden staged flag.
- `arrow_right`: dispatch the browser's ArrowRight keyboard action; when staged, reveal the route.

Observed sequence:

| Stage | Red route | Blue route | Distinguishable? |
|---|---|---|---|
| Initial frame | blank output | blank output | No |
| After one action | blank output | blank output | No |
| After two actions | RED | BLUE | Yes |

The browser captures exact PNG bytes, decoded RGBA, DOM outerHTML and an accessibility snapshot. The experiment uses only those observations; the hidden route is known to the fixture controller for ground-truth transition labels but is never supplied to the observation function.

## 3. Existing quotient machinery, now connected to visual evidence

The experiment imports the existing `bridges/observation-equivalence/transition_congruence.py` implementation directly.

Initial current-view equivalence under all three measured observation channels gives three classes: one block containing all four initial/staged states, plus the two separately visible result states. The first action is completely invisible to the current observers.

The existing `check_transition_congruence` reports a violation: the staged-red and staged-blue states are currently indistinguishable, but the same `arrow_right` action sends them to different observable results.

The existing `refine_to_transition_congruence` then:
1. splits staged-red/staged-blue because their ArrowRight successors occupy different current-observation classes;
2. propagates that distinction backwards because stage_click from initial-red/initial-blue enters those newly separated staged classes;
3. reaches a fixed point with six classes after two refinement rounds.

A separately computed finite-horizon signature confirms that initial red/blue are equal through one action and different at depth two. The refined quotient is the coarsest transition-stable refinement of the initial partition for this exact supplied finite state set, action alphabet, and observation suite—not a general proof about arbitrary browser behaviour. The verified run used the pinned Structural-Vision, V.I.P, FileVisor, and VL-64 revisions documented in the PIX-002 workflow.

## 4. Structural-Vision receipts: one source, two Intentions

Each browser-captured state receives two distinct typed observations over the same Ground and same pinned source bytes:
- current-view Intention: no action alphabet, horizon zero;
- navigation Intention: `stage_click` and `arrow_right`, horizon two.

Both use the captured RGBA, DOM, and accessibility measurements, with SourceRef, RepresentationRef, GroundRef, RealizerSpec, resource vector, and digest-verified ObservationReceipt. This records why the same present evidence can support one task and be insufficient for another.

## 5. FileVisor replay evidence

Every one of the 12 state/action pairs creates a receipt-bearing transition event containing the before/after raster digests and the corresponding Structural-Vision observation receipt digests. The events are appended with the real FileVisor JournalWriter; JournalReader independently verifies the chain and replays all 12 events. FileVisor replay yields evidence only; it does not execute browser actions.

## 6. Interpretation

The important invariant is not merely that equal current observations map to equal current task outputs. For a navigation-safe quotient, equal states must remain equivalent after every admitted action, recursively over the continuation contract.

Equivalently: the representation selected for an Intention must preserve the transition distinctions that Intention is allowed to exercise. A visual quotient can therefore be:
- sufficient for a current-frame question;
- insufficient for a one-step action contract;
- insufficient only after a longer continuation;
- refined into a transition-stable quotient when sufficient action/observation evidence is available;
- refused when the finite universe, action closure, or evidence is incomplete.

This connects visual tokens to an action-conditioned affordance/transition field. A region is not just a patch with a visual embedding: for a navigation task, it participates in an action-labelled relation whose successor evidence may force distinctions not visible in the present frame.

## 7. Scope and limitations

- Exact only over six declared states, two local actions, and the supplied observation channels.
- One fixed Chromium build/profile; no cross-version renderer invariance claim.
- Local offline fixture; no public websites, authentication, remote submissions, or user data.
- The two-step policy is supplied; no general-purpose planner is claimed.
- DOM/accessibility are separate observation channels, not an authority that overrides pixels or the Ground.
- The existing transition-congruence code itself is reused, not re-proved here; its finite-state/action/test boundary remains in force.

Next: replace the hand-declared state fixture with a small browser app whose accessible controls and visual affordances generate candidate actions; test action preconditions and partial actions; then compare the finite action quotient to an observed-action journal with stale-frame and recovery cases.

## 8. Verification record

The pinned GitHub Actions run passed the merged PIX-001 baseline (5 tests), PIX-002 conformance suite (18 tests), PIX-003 action-conditioned suite (9 tests), full 1,152-scene PIX-002 experiment, and retained result/browser evidence artifact.

- Workflow: https://github.com/Kier73/In-Formation-Space/actions/runs/48127003882
- Combined evidence artifact: https://github.com/Kier73/In-Formation-Space/actions/runs/48127003882/artifacts/16198201526
