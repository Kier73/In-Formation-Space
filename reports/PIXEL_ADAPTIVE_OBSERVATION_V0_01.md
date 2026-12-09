# PIX-009 — Adaptive Observation Architecture

**Status:** implementation on branch pixel-009-adaptive-observation; integrated verification in progress.  
**Lineage:** PIX-004 source-bound actions → PIX-005 effect recovery → PIX-006 compatible observer joins → PIX-007 structural memory → PIX-008 reversible radiance → PIX-009 adaptive observation.

## 1. Purpose

PIX-008 makes information arrive progressively as reversible source frames. PIX-009 decides how much measurement to perform on each part of that stream, which observers should perform it, and when the resulting evidence is sufficient for the active Intention.

The research objective is not maximum raw token throughput. It is to preserve every distinction needed by the current task while reducing unnecessary observer work.

## 2. Execution architecture

The implementation is separated into seven layers:

1. **Source/radiance:** FileVisor is the source authority; PXRD carries raw bytes and projections with exact source revision/frame identity.
2. **Modality adapters:** Convert each raw source frame into one or more source-linked ObservationUnits. The first executable adapter emits bounded byte-window statistics; image/video/document adapters can use the same contract.
3. **Adaptive tokenizer:** Coalesces quiet adjacent patches and isolates high-complexity/event regions. Tokens retain every member unit ID, frame digest and evidence reference.
4. **Predictive and associative context:** Structural-Vision proposes novelty/inspection priority; SummerDeltaAttention proposes bounded similarity hints. Neither produces structural facts.
5. **Intention scheduler:** Selects lanes for required predicates, adds independent witnesses for critical/high-complexity measurements, and enforces assignment, service, memory, queue and per-token latency budgets.
6. **Observer execution:** Python reference lanes, V.I.P-compatible hypothesis/verifier lanes, and a versioned C ABI for native CPU/CUDA/remote plugins.
7. **Admission and memory:** Source/Ground/Intention-pinned LaneObservations enter task-sufficiency evaluation. Contradictions remain conflicts. Accepted evidence feeds PIX-007 StructuralMemory and FileVisor checkpoints.

## 3. Main invariants

- A token is a measurement request, not a replacement for its source. Refinement requires exact original units in exact member order.
- No token crosses source revision, Ground, or Intention revisions.
- A scheduled assignment binds the full token content digest and selected lane implementation digest. A new model/config/plugin cannot silently take over an old plan.
- Sufficiency is defined only against the active Intention's predicate set.
- Critical predicates and detail-triggering tokens require independent witnesses.
- Agreement can satisfy coverage; disagreement remains CONFLICT. There is no majority vote or last-writer-wins.
- A model proposal remains HYPOTHESIS unless an independently identified verifier promotes it.
- Async native plugins cannot self-assign VERIFIED. The host owns result admission.
- Queue-full work remains explicitly queued/deferred. Timeouts, cancellation and late-result rejection are visible states.
- Plugin-private execution state, async-host request manifest, StructuralMemory and PXRD/FileVisor source cursor are distinct checkpoint components.

## 4. Virtual experiment design

The deterministic image-like fixture uses 8×8 patches per frame and five regimes:

- **quiet:** stable low-complexity regions should coalesce;
- **sparse motion:** localized motion events should remain addressable at finer resolution;
- **occlusion:** boundary/entropy transitions should trigger fine measurements;
- **disagreement:** two motion lanes disagree only on event-bearing regions, and those tokens must remain conflicts;
- **burst:** an 8-frame high-rate source contains sparse urgent motion events and saturates lane queues/resource budgets; the scheduler must protect critical event work where possible and explicitly defer the rest rather than silently build an unbounded backlog.

The scheduler uses eight deterministic reference lanes: two independent lane implementations for each of appearance, edge, motion and occlusion predicates. The same workload can run with Structural-Vision/SummerDeltaAttention advisory input enabled or disabled. The ablation reports assignment count, event-token coverage and deferrals. V.I.P's actual Allen-Cahn operator is separately used to propose morphological neighborhoods as hypotheses. These experiments do not claim semantic accuracy.

The virtual service model estimates worker utilization, response latency and queue delay from declared service costs, worker counts, token arrival cadence and queue capacities. These are model outputs, not CPU/GPU benchmark measurements.

## 5. Native integration

The native boundary is experiments/pixel_multifield/adaptive_observation/native/pixel_observer_lane_v1.h. It defines a versioned C ABI with descriptor, open, bounded non-blocking submit, poll, cancel, state export/import and close operations.

The host owns source/Ground/Intention, tokenization, scheduling, evidence admission, sufficiency and checkpoints. A lane owns bounded execution and private model state. Cross-ABI confidence is integer parts-per-million; input/output buffers have explicit lifetimes. QUEUE_FULL means a request was not accepted.

The Python AsyncLaneHost implements the same lifecycle for reference testing:
- QUEUED → SUBMITTED → PARTIAL → COMPLETED;
- CANCEL_REQUESTED / CANCELLED;
- TIMED_OUT and FAILED;
- exact result admission by request, lane implementation, token digest, source revision, Ground, Intention, predicate and evidence references.

The host state manifest is digest-bound. Native plugin state is exported/imported separately. A real native plugin and CUDA kernel are not included yet; the C header is the stable handoff for local hardware work.

## 6. Cross-repository integration

- **Structural-Vision:** actual pinned OnlineObserver is used in virtual experiments for predict-before-update residual/novelty routes. These change inspection priority only.
- **SummerDeltaAttention:** actual pinned bounded associative engine is queried before write; similarity hints can affect scheduling priority but cannot satisfy a predicate.
- **V.I.P:** the virtual lab now invokes its pinned Allen-Cahn morphogen-weighted geodesic operator. It proposes nearest-token neighborhoods through ModelHypothesisLane. With no verifier attached, every result remains a hypothesis and none can satisfy task sufficiency. The broader ModelHypothesisLane also supports physical/topological/weak-form operators with separately pinned model and verifier digests.
- **FileVisor:** remains the durable source and cursor/recovery authority.
- **StructuralMemory:** remains the accepted evidence graph. Associative memory does not replace it.

## 7. Verification and measurements

Pinned integrated CI is pending for the final branch head. The workflow runs PIX-001 through PIX-008, the PIX-009 contract/tokenizer/scheduler/async-host/native-header tests, the cross-repository virtual experiment suite, the existing 1,152-scene visual experiment, and evidence retention.

The virtual experiment output is retained as pixel-009-virtual-experiments.json with the existing PIX artifact. Measured scenario values and the advisory ablation will be appended here after the current-head workflow finishes.

No native/GPU performance claim is made. The virtual worker model and reference Python lanes are not hardware timings or image classifier accuracy.

## 8. Reproduction

From the repository root:

~~~sh
python -m unittest discover \
  -s experiments/pixel_multifield/adaptive_observation \
  -p 'test_*.py' -v

python experiments/pixel_multifield/adaptive_observation/run_virtual_experiments.py \
  --output pixel-009-virtual-experiments.json

# Baseline without optional cross-repository adapters:
python experiments/pixel_multifield/adaptive_observation/run_virtual_experiments.py \
  --reference-only \
  --output pixel-009-reference-only.json
~~~

Native header checks compile as C11 and C++17 when toolchains are available. The user-side hardware handoff should add real CPU/CUDA plugin loading, numerical parity, measured latency/throughput distributions, memory high-water marks, queue pressure and fault-injected recovery.

## 9. Next frontier

Once the native ABI is exercised locally, replace the deterministic rule lanes with actual modality specialists and tune adaptive resolution against task sufficiency. The key experiment is whether the scheduler can spend fewer total observer operations while maintaining or improving coverage of the active Intention's required distinctions.
