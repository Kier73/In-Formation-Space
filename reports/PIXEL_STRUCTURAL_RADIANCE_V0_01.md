# PIX-008 — Structural Radiance

**Status:** implementation on branch pixel-008-structural-radiance; final integrated CI pending.  
**Date:** 9 December 2026.  
**Lineage:** PIX-004 source-bound actions → PIX-005 effect recovery → PIX-006 compatible observer joins → PIX-007 rolling/structural memory → PIX-008 reversible multiplexed source ingestion.

## 1. Research question

Can upload/loading become a continuous observation process? Can a source emit
its raw information alongside multiple independently-derived structural views,
so interpretation begins before the whole source has arrived?

The implementation treats a file or binary source as a sequence of reversible
data frames. They are video-like in their delivery and multiplexing, but they
are not a lossy video codec or a visual-only representation.

## 2. Protocol

A frame has a fixed binary preamble, canonical UTF-8 JSON metadata, and an
opaque payload. It is bounded, versioned, sequenced, and payload-digested.

- source.raw contains contiguous original bytes and is exactly reconstructible;
- observer channels carry projections, each pinned to its originating raw
  frame's global sequence, source offset, and payload digest;
- each channel has an independent byte offset, while one global sequence
  detects missing/reordered frames;
- every frame pins source revision, Ground, and Intention revision;
- stream.control carries a terminal manifest. No terminal frame means the
  source is incomplete or paused, not complete.

The receiver validates the terminal source byte count, raw frame count, and
resumable source hash chain. It also keeps a full radiance chain over all
channels and frame origins.

## 3. Progressive receiver

The receiver incrementally decodes arbitrary transport packet boundaries,
writes raw bytes to an external source sink, and routes each observer frame to
its own handler. A pair of fixture observers currently emits independent
chunk-length and first-byte-class projections. Both update the same
StructuralMemory. The memory retains two specialist claims but one shared
evidence record for each raw source frame.

The bounded frame buffer signals backpressure instead of dropping frames.
This preserves the source's ability to pause/resume or let a higher-level
adapter apply an explicit policy. A faster source is not allowed to silently
turn a bounded queue into data loss.

## 4. Recovery

RadianceCheckpointStore commits a cursor and structural-memory snapshot in
one FileVisor OperationLedger operation. The cursor stores:
- source/stream/Ground/Intention identity;
- next global frame sequence and every channel offset;
- raw source offset and raw-frame count;
- source-only and full-radiance chain digests;
- recent raw origin pins needed to validate arriving projections;
- whether the source terminal marker has been accepted.

On recovery, the latest committed artifact is independently validated.
The external raw sink is truncated to the committed offset, removing any
speculative bytes written after the last checkpoint. The source is sought to
that same offset, and the emitter resumes with the exact sequence, channel
offsets, origin pins, and source chain. The already-checkpointed prefix is
not read or classified again.

The crash fixture terminates after a raw frame reaches the external sink but
before its frame cursor is checkpointed. Recovery truncates that tail and
streams it again from the source. Projection handlers are required to be pure
or idempotent by stream/frame identity because a crash can occur after a
handler updates volatile memory but before its next checkpoint.

## 5. Throughput and overhead

The benchmark exercises encoding, incremental decoding, exact raw sink
reconstruction, two projection observers, and shared structural claim
pooling. It varies raw chunk size to make the responsiveness/metadata tradeoff
visible.

For chunk size C bytes, source size N, and K observer channels, the raw frame
count is approximately ceil(N/C), and total data/control frames are roughly
(K+1)ceil(N/C)+1. Larger chunks amortize frame metadata; smaller chunks make
the first interpretable portion available sooner but increase frame rate,
headers, and per-frame observer work.

The benchmark measures source bytes per second, radiance frames per second,
encoded wire bytes, wire expansion ratio, and evidence/claim counts. It
excludes disk/network transport, media decoding, GPU kernels, and truly
parallel native observers. No measured performance claim should be added
until the pinned workflow produces its benchmark artifact.

The full-pixel ceilings in PIX-007 remain workload arithmetic. PIX-008's
measured binary byte rate is not equivalent to a semantic visual-token rate,
and neither is a direct claim of 4K/8K visual understanding.

## 6. Security and integrity boundary

Frame payload digests and the chained cursor detect accidental corruption
and inconsistent replay relative to retained state. They do not authenticate
the sender or provide cryptographic anti-rollback across hosts. Observer
identity, source authority, and multi-host high-water protection remain
separate contracts from GCI and E-CPU.

The source remains the persistence authority. The receiver's sink is an
external copy/reconstruction target; the rolling interpreter state is not the
archive. FileVisor retains the compact structural checkpoint and operation
history, not all raw input frames.

The direct FileVisorRangeStream adapter wraps FileVisor's pinned
RemoteHTTPSource range API as a bounded binary read interface. It preserves
the source identity and revision digest through every radiance frame. New
streams prefer range-first discovery: the first verified 206 response supplies
both source revision metadata and initial bytes. Resumed streams rediscover
and compare the saved RevisionPin before fetching the next range. If a remote
source has no stable revision validator, the adapter admits only one
bounded range covering the complete object; it refuses to compose several
unversioned ranges into one supposed source revision.

## 7. Verification

Pinned CI is pending. The workflow runs the PIX-008 test suite and a 1 MiB
multi-chunk transfer benchmark, then retains the benchmark JSON alongside the
existing PIX-002 browser captures and PIX-007 memory benchmark.

## 8. Next frontier

1. Replace fixture observers with parallel native/GPU specialist adapters.
2. Extend the range adapter with remote source manifests and stricter source
   authority/transport receipts.
3. Compare chunk size against time-to-first-measurement, total wire expansion,
   and structural task sufficiency.
4. Add explicit per-channel priorities and backpressure policy while
   preserving sequence/provenance.
5. Connect the radiance receiver to PIX-006's observer join so projections
   from several channels can be joined only when their source/Ground/Intention
   lineage is compatible.
