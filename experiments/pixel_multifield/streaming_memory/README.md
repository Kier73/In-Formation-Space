# PIX-007 — Rolling sensory cache and pooled structural memory

**Question:** Can Pixel process a high-volume stream with a bounded working
window while retaining only the structural distinctions needed for future
measurement, action, and interpretation?

## Memory architecture

The experiment separates three responsibilities.

### 1. Rolling sensory cache

RollingSensoryCache is a bounded oldest-first working set of recent token
payloads and recent feature maps. New inputs replace old entries when the
capacity is reached. A byte budget is enforced over token payload plus the
canonical feature payload. A sequence gap is explicit and rejected rather
than disguised as continuous input.

The cache keeps source/evidence references but does not own the original
source bytes. Production integration should obtain those bytes through
FileVisor's streamed/range-read path and retain only the small working window
in the interpreter. External file/object persistence is the recovery root;
cache eviction is safe only because the exact source reference remains
available.

At an input rate R tokens/s, a cache of C tokens represents only C/R seconds
of recent working context. It is not a long-term archive.

### 2. Specialist decision models

Five deterministic fixtures attend separate properties:
- colour;
- geometry;
- motion;
- occlusion;
- object class/identity.

They can be activated by predicate (activate_for_predicates) rather than
running every specialist for every intention. Selected specialists receive
the same rolling context and emit typed claims into one shared StructuralMemory.
The rule fixtures are deliberately simple. Real classifiers can replace their
classify functions while preserving the claim contract.

Each claim binds entity, predicate, value, frame, exact source pin, Ground
version, external evidence reference, frame digest, Intention revision,
specialist identity, modality, and confidence. Consecutive equal claims can
therefore compact across source revisions while the evidence manifest keeps
the exact per-frame pins. The pool does not choose a winner by majority or
arrival order: conflicting values remain separately visible as unresolved
conflicts.

### 3. Structural long-term memory

Repeated identical claims for consecutive frames compact into temporal
episodes. An episode stores its value, time interval, source identity, Ground
version, Intention lineage, supporting specialists as compact frame ranges,
minimum confidence, and boundary references. A shared, deduplicated
evidence manifest stores each observed frame's exact source revision/state
digest, external evidence reference, Ground, and Intention once—even when
several specialists make claims about that same frame. Episodes resolve their
exact evidence from this shared index. This is important: adjacent frames from
one stream can support the same structural fact without pretending they are
the same source state, and specialist pooling does not multiply one frame's
evidence records. It does not retain original pixel payloads. A changed value
opens another episode; an overlapping contradictory value under the same
source, Ground, and Intention creates a conflict instead of overwriting the
earlier claim.

This is an interpretable structural memory, not an opaque embedding archive.
Its current model_view is a deterministically derived snapshot of
temporal episodes, a shared deduplicated evidence index, and unresolved
conflicts. Same-value episodes compact across source revisions when source
identity, Ground, and Intention remain fixed; the shared manifest preserves
each exact revision and external reference. Model snapshots are computed on
demand, not on every token; recomputing a full graph digest per input would
turn the hot path into avoidable O(history) work. Claims are indexed by
entity, predicate, value digest, source identity, Ground, and Intention
revision, so ordered inputs update only the relevant fact episodes. Delayed
evidence still searches its same-value lineage for overlap and adjacent
intervals; it is not discarded just because it arrived late.

The FileVisor-backed persistence adapter in persistence.py commits immutable
structural snapshots under a stable memory-id/revision operation identity.
On restart, restore_latest reconstructs the newest committed model snapshot
and verifies its episode schema, support ranges, evidence pins, conflict
projection, and model digest. A crash after commit does not require rerunning
classifiers for data already represented in that snapshot. Uncheckpointed
newer source data remains recoverable from the external source and can be
streamed again.

The representation connects to existing work:
- RIV-001: whether a distinction matters to a declared task;
- RIV-002: whether an earlier observation must be remembered after current
  observations become identical;
- RIV-004: when an exact statistic can replace a raw observation history;
- FileVisor ArtifactStore and OperationLedger:
  [pinned artifact implementation](https://github.com/Kier73/FileVisor/blob/27064b36f96ab363adb40b50ba02d324a0febfb7/src/filevisor/artifacts.py),
  immutable external evidence references, durable structural snapshots, and
  explicit retention;
- Structural-Vision OnlineObserver: predict-before-update stream novelty
  with bounded fast/slow traces;
- SummerDeltaAttention: a no-decay delta state and bounded reservoir of
  original key/value pairs, with exact archive search and a confidence gate.

Those structures do different jobs. Structural-Vision's OnlineObserver
scores sequential surprise; SummerDeltaAttention retrieves archived
associations; PIX-007's structural memory stores typed temporal facts and
their evidence links. Their measured timings and memory sizes are reported
separately. There is no common accuracy metric that would justify ranking one
as the universal winner.

## Speed and volume: the basic mathematics

Let R be incoming pixel-token rate (tokens/s), t be per-token service time
(ns/token) on one serial lane, P be the number of perfectly scaling independent
lanes, and b be bytes represented by one token.

For one lane:

\[
R_{\max} = \frac{10^9}{t}
\quad\text{tokens/s}
\]

and for P ideal parallel lanes:

\[
R_{\max} = \frac{P\,10^9}{t}.
\]

At b bytes/token, input bandwidth is:

\[
B = bR \quad\text{bytes/s}.
\]

For RGB triplets, b=3 is a useful raw-pixel baseline, not a claim that
three-byte RGB has semantic advantage. Semantic token sizes are configurable.

| Serial service time | Single-lane token ceiling | 3-byte token bandwidth |
|---:|---:|---:|
| 1 ns/token | 1,000,000,000 tokens/s | 3.0 GB/s |
| 2 ns/token | 500,000,000 tokens/s | 1.5 GB/s |
| 5 ns/token | 200,000,000 tokens/s | 600 MB/s |
| 10 ns/token | 100,000,000 tokens/s | 300 MB/s |
| 100 ns/token | 10,000,000 tokens/s | 30 MB/s |
| 1,000 ns/token | 1,000,000 tokens/s | 3 MB/s |

### Full-pixel-rate examples

Assume one token per pixel, no compression, no dropped pixels, and raw
three-byte RGB:

| Workload | Pixel tokens/s | Raw source bandwidth | Single-lane time budget |
|---|---:|---:|---:|
| 1080p at 30 fps | 62.208 M | 186.624 MB/s | 16.075 ns/token |
| 4K at 60 fps | 497.664 M | 1.493 GB/s | 2.009 ns/token |
| 8K at 60 fps | 1.991 B | 5.972 GB/s | 0.502 ns/token |

These are workload requirements, not achieved performance. They show why
parallelism and early selection matter: at 4K60, a single lane would need to
finish a per-pixel token in about 2 ns; at 8K60, one lane is not a credible
design assumption.

### Patch-sized semantic tokens

One token need not represent one source pixel. For a square patch, the
downstream token rate falls with patch area, while the raw source still has to
be read at the original byte rate. Assuming a compact three-byte semantic
token (not the raw patch bytes), 4K60 gives:

| Token footprint | Semantic tokens/s | Single-lane time budget | 3-byte token stream |
|---|---:|---:|---:|
| 1 x 1 pixel | 497.664 M | 2.009 ns | 1.493 GB/s |
| 4 x 4 pixels | 31.104 M | 32.15 ns | 93.312 MB/s |
| 8 x 8 pixels | 7.776 M | 128.6 ns | 23.328 MB/s |
| 16 x 16 pixels | 1.944 M | 514.4 ns | 5.832 MB/s |
| 32 x 32 pixels | 486,000 | 2.058 us | 1.458 MB/s |

Raw 4K60 RGB acquisition remains 1.493 GB/s in every row. Patch tokenization
reduces the interpreter's semantic-token rate; it does not remove source I/O.
Whether a 16 x 16 patch can be represented by three useful bytes is an
information-quality question, not an assumption. The benchmark therefore
reports patch rate, raw-source bandwidth, and semantic-token bandwidth
separately. The actual best patch/feature scale must be measured against
Intention-relative task sufficiency and transition-safe distinctions.

### Multiple specialist stages

For pipeline stages i with worker count P_i, service cost t_i ns per call,
and c_i calls per input token, the input capacity imposed by that stage is:

\[
R_i = \frac{P_i\,10^9}{t_i c_i}.
\]

Steady-state input rate is bounded by the slowest stage:

\[
R_{\text{pipeline}} = \min_i R_i.
\]

It is not the sum of parallel classifier speeds, and per-token latency is
not the same as throughput. A shared memory pool receiving K individual
specialist writes pays for K calls per token. If those claims can be validated
and merged as one bounded batch, its write capacity can improve substantially.
The benchmark emits both individual-write and batched-write analytical
scenarios to make that assumption visible.

A rolling cache remains pseudo-continuous only when downstream service keeps
up with arrivals (or an explicit backpressure/drop/reacquisition policy handles
the difference). When arrival exceeds any pipeline stage, backlog grows. A
bounded cache cannot solve that mismatch by itself. It can only bound the
working set while the external source retains recoverable evidence.

### A useful cache horizon

A cache of C tokens at input rate R holds:

\[
T_{\text{window}} = \frac{C}{R}\text{ seconds}.
\]

For 4,096 tokens at 1080p30 this is about 65.8 microseconds; at 4K60 about
8.23 microseconds; at 8K60 about 2.06 microseconds. At pixel rates, a rolling
cache is a transient computational window, not a human-scale history.

## Measurement protocol

Run from the repository root after installing the pinned dependencies:

~~~sh
python -m unittest discover \
  -s experiments/pixel_multifield/streaming_memory \
  -p 'test_*.py' -v

python experiments/pixel_multifield/streaming_memory/benchmark.py \
  --tokens 2048 --repetitions 7 --cache-tokens 32 \
  --output pixel-007-benchmark.json
~~~

The benchmark reports:
- measured Python ActiveVisionInterpreter.process nanoseconds/token,
  with five specialist outputs routed into shared structural memory;
- measured Structural-Vision OnlineObserver.observe latency and a numeric
  state-size lower bound;
- measured SummerDeltaAttention write/read rates and exact-key archive size;
- analytic one-lane, frame-rate, parallel-pipeline, and shared-pool bounds.

Input token objects are prepared before timing, so the active-vision result
excludes upstream decode and capture. The timing includes Python rule
execution, recent-cache updates, claim creation, and temporal-episode pooling.
It excludes remote FileVisor I/O, journal/fsync, browser capture, GPU kernels,
network, and OS scheduling outside the process. The reported p95 is
computed over the five per-batch mean service times, not a percentile over
individual token latency samples. These are local measurements, not universal
latency guarantees.

The three measured paths are different tasks:
- the active-vision path measures pooled classification-to-structure;
- Structural-Vision measures predict-before-update novelty;
- SummerDeltaAttention measures associative key/value update and retrieval.

Neither OnlineObserver nor SummerDeltaAttention is relabelled as the same
kind of long-term structural model. Their byte figures have different
accounting scopes: Structural-Vision is a numeric lower bound, SDA reports
NumPy array payload, and PIX structural memory reports canonical serialized
episode bytes. Python object/allocator overhead is excluded.

## Limits and next tests

The current specialists are deterministic fixture rules, not trained
classifiers. The benchmark's analytic service values are illustrative. Its
source references are synthetic opaque identifiers, not real FileVisor remote
ranges. The code does not yet stream real video from FileVisor or implement a
production remote decoder. Temporal episodes assume the caller supplies
correct frame indices, source pins, and evidence references. Confidence is
carried as metadata; this version does not calibrate confidence probabilistically.

Next experiments:
1. attach true FileVisor range reads and artifact-backed frame manifests;
2. add transition/holonomy checks for episode joins across multiple Grounds;
3. measure specialist activation policies using RIV task-relative relevance,
   not simply classifier count;
4. test memory compaction against a full event-history oracle on controlled
   repeated, interrupted, and conflicting sequences;
5. compare token patch size, token byte cost, and service work jointly;
6. measure the actual shared-memory batch writer and backpressure behavior.
