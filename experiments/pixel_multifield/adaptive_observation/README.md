# PIX-009 — Adaptive Observation

**Status:** experimental architecture on branch pixel-009-adaptive-observation; integrated CI pending.  
**Purpose:** make structural ingestion scale by spending measurement effort where the active Intention needs distinctions, instead of dispatching every observer over every input unit.

PIX-008 made source ingestion a reversible stream. PIX-009 adds a task-relative measurement and execution architecture above that stream.

## 1. Architecture

~~~mermaid
flowchart TD
    A[FileVisor source + revision pin] --> B[PXRD radiance frames]
    B --> C[Modality adapters]
    C --> D[Source-linked ObservationUnits]
    D --> E[Adaptive tokenizer]
    E --> F[AdaptiveTokens + exact member evidence]
    F --> G[Structural-Vision predictive novelty]
    F --> H[SummerDelta associative hints]
    G --> I[Intention-aware scheduler]
    H --> I
    J[Ground + Intention contract] --> I
    I --> K1[Python reference lanes]
    I --> K2[Native CPU lanes]
    I --> K3[CUDA/GPU lanes]
    I --> K4[V.I.P model/hypothesis lanes]
    K1 --> L[Lane result admission]
    K2 --> L
    K3 --> L
    K4 --> L
    L --> M[Task sufficiency + disagreement]
    M --> N[PIX-007 StructuralMemory]
    N --> O[FileVisor checkpoint]
    I --> P[Explicit deferred-work queue]
    P --> I
~~~

The layers have distinct responsibilities:

| Layer | Owns | Does not own |
|---|---|---|
| FileVisor + PIX-008 | Source bytes, revision pin, range cursor, exact frame sequence | Semantic interpretation |
| Modality adapter | Source-linked features, positions, regions and relationships | Claim authority |
| Adaptive tokenizer | Coalescing, event boundaries, token resolution and parent lineage | Deleting source evidence |
| Structural-Vision | Predictive residual, novelty and inspection route | Declaring source facts |
| SummerDeltaAttention | Bounded associative similarity hints | Authoritative memory or evidence |
| Intention scheduler | Required predicates, lane choice, budgets and deferred work | Changing source or Ground identity |
| Observer lane | A declared measurement/proposal implementation | Replacing another lane's evidence |
| Sufficiency evaluator | Coverage, independent witnesses and conflicts | Majority vote or last-writer-wins |
| StructuralMemory/FileVisor | Accepted evidence graph and recoverable state | Reinterpreting unverified hypotheses as facts |

## 2. Source-linked units and adaptive tokens

RadianceObservationAdapter is the bridge from PIX-008 PXRD frames into this
unit stream. It verifies the current Ground/Intention and source revision,
then calls a modality extractor for one or more ObservationDescriptions.
Every resulting unit is pinned to the raw frame's source revision, sequence,
byte offset, payload digest, and radiance URI. The adapter's small state
snapshot retains its next unit sequence and last raw-frame identity so a
restarted reader can reproduce stable unit IDs after replaying from the last
FileVisor checkpoint.

RawByteWindowAdapter is the first executable extractor. It emits bounded
window statistics (byte entropy, transitions, printable/zero fractions and
related features) without retaining the source bytes. It is a deliberately
non-semantic baseline for binary streams, not a document or image parser.
Future image/video/document adapters can emit region-level features and
relationships into the same ObservationUnit contract.

A modality adapter emits an ObservationUnit for an inspectable patch, event, byte window, object, or relation. Each unit binds:
- source ID, numeric source revision, and exact revision digest;
- Ground and Intention ID/revision;
- monotonic observation-unit sequence and source frame index;
- modality and kind;
- source evidence reference and source-frame digest;
- numeric features, position, event flags, and approximate payload bytes.

The unit sequence is an interpreter-local monotonically increasing observation sequence. Several units may refer to the same radiance frame; that is expected for multi-patch observation. The source frame digest and evidence reference remain the source-level identity.

The tokenizer coalesces adjacent quiet units from the same source/Ground/Intention/frame. It splits on sequence gaps, context changes, spatial discontinuities, feature changes, event flags, or high local complexity. Event/complexity units can be emitted as singletons. Token records contain every member unit ID, evidence reference, and frame digest.

A token is a coarser *measurement request*, not an irreversible replacement for its source. Its aggregate features do not contain enough information to invert the aggregation. Refinement therefore requires reacquiring or supplying the exact member units and verifies their order, context, evidence references, and digests before producing child tokens. This is reversible by source reacquisition, not by pretending averages can reconstruct the original patches.

## 3. Intention defines sufficiency

IntentionSpec declares the predicates that matter for the current operation, optional critical predicates, predicate weights, minimum independent witnesses, minimum confidence, detail threshold, and maximum per-token latency.

The scheduler:
1. checks that every token carries the current source/Ground/Intention context;
2. identifies lanes that declare the required modality and predicate;
3. chooses the lowest estimated service-cost lanes, considering confidence hints and worker capacity;
4. requests additional independent witnesses for critical predicates and high-complexity, event, or novelty-routed tokens;
5. applies queue, assignment, service, memory, and latency budgets;
6. returns accepted assignments and explicit deferrals with reasons.

Declared service and memory costs are planning inputs until calibrated by native measurements. Worker count affects estimated aggregate capacity; it does not reduce the latency of one indivisible token. Per-token latency is therefore checked against the lane's service requirement, not divided by worker count.

Task sufficiency is not universal truth. It means the currently admitted observations cover the predicate set of the declared Intention. Two distinct lanes with sufficiently confident observations can witness one predicate. Contradictory values create CONFLICT. The evaluator does not average them or select a winner.

## 4. Epistemic states and cross-repository adapters

LaneObservation carries an explicit status:
- OBSERVED: a source-bound measurement returned by the lane;
- VERIFIED: a proposal accompanied by an explicit verifier result;
- HYPOTHESIS: a model output not yet independently verified;
- AMBIGUOUS or FAILED: not sufficient.

Only OBSERVED and VERIFIED results above the Intention confidence threshold contribute to sufficiency. The V.I.P-compatible ModelHypothesisLane defaults to HYPOTHESIS; an explicit verifier callback is needed to emit VERIFIED. Its model contract digest is included in the lane identity.

StructuralVisionNoveltyAdapter wraps Structural-Vision's OnlineObserver. It sends AdaptiveTokens as Structural-Vision ObservationUnits and maps predict-before-update residual routes into NoveltyReceipts. The receipt can trigger additional witnesses, but it is never a predicate observation.

SummerDeltaHintAdapter wraps SummerDeltaAttention. Its bounded archive can return an associative match and similarity score. That hint may influence scheduling priority. It is never placed in LaneObservation or counted as evidence. Its archive remains a hint cache; PIX-007 StructuralMemory remains the provenance-bearing store.

## 5. Lane identity and native ABI

A lane is not identified solely by its name and supported predicate list. Its contract digest must cover the implementation/configuration that generated the result:
- FeatureRuleLane includes feature mappings, thresholds and inversion rules;
- ModelHypothesisLane includes an explicit model contract digest and verifier presence;
- native plugins return a canonical descriptor with implementation identity and execution limits.

The C ABI v1 is in native/pixel_observer_lane_v1.h. It provides describe/open/submit/poll/cancel/export_state/import_state/close. It uses C-compatible structures and canonical UTF-8 JSON payloads; confidence is an integer in parts per million.

The host owns source identity, Ground/Intention, scheduling, evidence admission, memory, and checkpoints. Plugins own bounded execution contexts and private model state. A plugin must copy borrowed input bytes before asynchronous use; the host copies result bytes before the next poll. QUEUE_FULL means the request was not accepted. Cancellation is best effort, not a rollback guarantee.

The host checkpoint keeps three state families distinct:
1. FileVisor source cursor and revision pin;
2. PIX-007 StructuralMemory and admitted evidence;
3. lane-private execution state plus lane configuration digest.

A plugin-private state snapshot cannot replace either source recovery or structural-memory recovery.

## 6. Asynchronous host execution

The Python reference scheduler produces a digest-bound ScheduleDecision.
AsyncLaneHost turns its assignments into bounded LaneBatchRequests grouped by
lane and max_batch. Each request binds the schedule digest, lane implementation
digest, token IDs and full token digests, requested predicates, source/Ground/
Intention context, and a deadline.

A runtime implements submit/poll/cancel:
- ACCEPTED moves a request to SUBMITTED;
- QUEUE_FULL leaves the request QUEUED for an explicit retry;
- a partial completion admits only validated results and keeps the request open;
- a final completion closes the request, even when some requested predicates
  remain unobserved;
- a deadline expires the request before polling, so late results cannot become
  admissible retroactively;
- cancellation is best-effort, but any later result for a cancelled request is
  rejected;
- an Intention context change cancels outstanding old-context requests;
- wrong lane, token, source revision, Ground, Intention, evidence, or predicate
  bindings are rejected before sufficiency.

The host does not interpret a plugin's returned bytes as facts automatically.
Each LaneObservation is checked against its exact request and lane digest.
Only OBSERVED or VERIFIED results contribute to task sufficiency. HYPOTHESIS,
AMBIGUOUS, and FAILED records remain visible but do not satisfy the task.

AsyncLaneHost.state_manifest() creates a digest-bound checkpoint manifest of
pending/terminal request states, lane contract identities, accepted observer
result digests, and metrics. Plugin-private queues/model state is kept
separately through each runtime's ABI export_state/import_state. The source
cursor, StructuralMemory, host request manifest, and plugin-private state are
separate checkpoint components; none substitutes for another.

The native runtime conformance tests use deterministic fake lanes in Python.
They verify full/partial completion, queue-full retry, timeout, cancellation,
late/stale result rejection and state-manifest changes. These exercise the host
contract, not a compiled CUDA lane.

## 7. Virtual experiments

The deterministic reference suite currently includes:
- quiet visual fields, where adjacent patches should coalesce;
- sparse motion, where salient transitions should remain individually addressable;
- occlusion transitions, where boundary/entropy changes require finer measurement;
- deliberate observer disagreement, which must remain a conflict;
- burst input with sparse urgent motion events embedded in a high-rate source, where lane queues saturate and the scheduler must protect event work or explicitly defer it.

The discrete-event model uses declared service_ns_per_unit, worker_count, source arrival cadence, queue capacities and assignment budgets to estimate queue delay, response latency, worker utilization, and completion horizon. The asynchronous reference host separately exercises real request/partial-result/cancellation state transitions using fake runtimes. These are contract/virtual results, not measurements of the user's CPU/GPU or real network.

When the pinned packages are installed, the run also uses:
- Structural-Vision OnlineObserver for real predictive residual and novelty state evolution over the virtual tokens;
- SummerDeltaAttention's actual reference engine for causal query-before-write associative hints with a bounded reservoir;
- V.I.P's actual Allen-Cahn morphogen-weighted geodesic operator to propose nearest-token structural neighborhoods through ModelHypothesisLane.

All three are epistemically bounded. Structural-Vision and SummerDeltaAttention only affect advisory scheduling context. V.I.P emits HYPOTHESIS neighborhood relations bound to the pinned operator commit; no verifier is attached, so its results cannot satisfy an Intention predicate. The suite records whether each adapter ran and its output count/state. It never calls a novelty route, associative match, or morphogen neighborhood a source fact.

## 8. Reproduction

From the repository root with the pinned ecosystem packages installed:

~~~sh
python -m unittest discover \
  -s experiments/pixel_multifield/adaptive_observation \
  -p 'test_*.py' -v

python experiments/pixel_multifield/adaptive_observation/run_virtual_experiments.py \
  --output pixel-009-virtual-experiments.json

# Portable baseline without optional cross-repository packages:
python experiments/pixel_multifield/adaptive_observation/run_virtual_experiments.py \
  --reference-only \
  --output pixel-009-reference-only.json
~~~

The C ABI header tests compile as C11 and C++17 when local compilers are available. Native plugin load/queue/cancel/recovery parity and actual CUDA tests are deliberately left for a machine with native toolchains and the target device.

## 9. Next frontier and current limits

PIX-009 v0.1 is a reference architecture plus deterministic virtual workloads. It does not yet contain a production C plugin, CUDA kernels, real parallel Python workers, live browser/camera adapters, or trained visual specialists. It has not yet shown that its scheduler improves real-world accuracy or hardware throughput.

The next implementation boundary is the asynchronous host executor:
- bounded native batch queues and completion polling;
- result admission after asynchronous completion;
- late-result rejection after source/Ground/Intention revisions change;
- cancellation and explicit partial completion;
- atomic checkpoint of lane-private state alongside cursor and StructuralMemory;
- measured CPU/GPU throughput, latency distributions, and peak resident memory.

The most important research question is whether adaptive measurement can preserve all distinctions needed by the active Intention while reducing total observer work. The virtual fixtures make that question measurable; native experiments will determine how much of the modeled capacity can be realized.
