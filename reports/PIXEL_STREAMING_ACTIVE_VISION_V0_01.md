# PIX-007 — Streaming active vision with rolling and structural memory

**Status:** implementation and CI verification pending.  
**Date:** 8 December 2026.

## 1. Thesis

The sensory stream should not become long-term memory. A bounded rolling cache
carries the recent distinctions required to interpret the next token.
Specialist decision models inspect different properties of the same stream and
pool their measurements into one shared structural model. Long-term memory
retains entities, predicates, temporal episodes, supporting observers,
unresolved conflicts, and references to external evidence—not full pixel
payloads.

The external source is responsible for persistence and recoverability. The
interpreter is responsible for turning streamed bytes into useful typed
distinctions at a rate that keeps pace with incoming data.

## 2. Operational decomposition

~~~text
external persistent source / FileVisor stream
                 |
                 v
       rolling sensory cache
          (bounded FIFO)
                 |
        +--------+---------+---------+---------+
        |        |         |         |         |
      colour  geometry   motion   occlusion  identity
        |        |         |         |         |
        +--------+---------+---------+---------+
                          |
                          v
               shared structural memory
                  (temporal episodes)
                          |
              +-----------+-----------+
              |                       |
        active query              current model view
       specialist routing        facts + conflicts
              |
              v
          next measurement / action
~~~

The cache is bounded by both token count and a serialized byte budget. Each
claim retains the source revision, frame digest, Intention revision, external
evidence reference, specialist identity, and confidence. Repeated same-value
claims across contiguous frames merge into an interval with compact per-
specialist support ranges. Overlapping incompatible values remain separate
and create an unresolved conflict.

## 3. Quantitative throughput bounds

For one serial service lane at t nanoseconds/token:

\[
R=10^9/t \text{ tokens/s}.
\]

For P perfectly scaling parallel lanes:

\[
R=P10^9/t.
\]

At three bytes/token, 1 ns/token corresponds to 1 billion tokens/s and 3 GB/s.
Full-resolution pixel streams demand:
- 1080p30: 62.208 million pixel tokens/s (16.075 ns/token single-lane budget);
- 4K60: 497.664 million pixel tokens/s (2.009 ns/token budget);
- 8K60: 1.991 billion pixel tokens/s (0.502 ns/token budget).

These are arithmetic workload requirements. They do not claim an existing
classifier processes an RGB pixel in 1 ns. A token can represent a larger
patch, but its decode/classification cost and information content must be
measured rather than assumed.

For a stage with P workers, per-call service cost t, and c calls per input
token, its input-rate ceiling is P*10^9/(t*c) tokens/s. Pipeline throughput is
the minimum stage capacity. This exposes the central risk in a many-specialist
design: parallel classifiers can all run quickly while one shared memory
writer becomes the bottleneck. Batching specialist claims before committing a
structural memory update is a distinct optimization to measure, not a free
assumption.

A cache of C tokens holds C/R seconds at input rate R. With 4,096 entries,
this is roughly 65.8 microseconds at 1080p30, 8.23 microseconds at 4K60, and
2.06 microseconds at 8K60. The rolling cache bridges computation; the external
source carries long-term persistence.

## 4. Cross-repository roles

- Structural-Vision OnlineObserver supplies a bounded predict-before-update
  stream observer, useful for surprise and adaptation, not a replacement for
  a typed long-term event graph.
- SummerDeltaAttention supplies an associative-memory baseline. Its README
  explicitly identifies archive-size and exact-key limitations; it is not a
  constant-memory exact archive.
- RIV-001/002/004 cover task-relative distinctions, history retention, and
  exact sufficient statistics for compacting observations.
- FileVisor supplies streamed source reads, content-addressed evidence, and
  recoverable operation identity.
- PIX-006 ensures specialist outputs do not silently combine mixed source
  revisions or Intentions.

## 5. Evidence boundaries

The fixture implements five simple deterministic specialists. It does not
train classifiers or prove generalization. Its source references are synthetic
opaque identifiers, not real FileVisor remote ranges. The microbenchmark
excludes decode, capture, durable journal I/O, and network.

Memory accounting distinguishes canonical serialized structural bytes,
rolling token/feature bytes, a numeric lower bound for Structural-Vision
state, and NumPy payload bytes for SummerDeltaAttention. These are not
identical accounting units and must not be ranked without actual runtime
overhead.

No measured throughput is reported in this design note until the pinned CI
benchmark artifact is produced. Analytic ceilings remain separate from
observed timings.
