# PIX-008 — Structural Radiance

**Question:** Can source data arrive as a continuously interpretable stream of
reversible frames, with raw bytes, independent structural projections, and
recoverable memory moving together?

## The metaphor, made operational

A conventional upload treats a file as one opaque object: move it, wait for
completion, then interpret it. Structural Radiance instead exposes a source
as a multiplexed succession of information frames. The frames are not
necessarily pictures of the file. They are typed pieces of the file and
measurements derived from those pieces.

The source can emit:
- source.raw: contiguous byte ranges that reconstruct the original source
  exactly;
- observer.*: independent projections such as colour, structure, shape,
  metadata, topology, or task-specific measurements;
- additional domain channels: temporal, relational, symbolic, or other
  representations, each with its own offset and provenance;
- stream.control: a terminal manifest that certifies the stream reached
  its declared end and records the complete raw-source chain.

This is a data protocol with video-like timing and multiplexing, not a
replacement for H.264/AV1 or a conventional media container. The frames are
structured transport envelopes. A UI could render them as moving light,
colour, geometry, or waves, but that rendering is optional and not the
machine-readable representation.

## Wire frame

The v1 envelope is:

~~~text
+---------------------------+
| fixed 12-byte prefix      |
|  magic = PXRD             |
|  version / flags          |
|  header length            |
|  payload length           |
+---------------------------+
| canonical UTF-8 JSON      |
| frame identity            |
| stream/source revision    |
| Ground + Intention         |
| global sequence           |
| channel-local byte offset |
| origin frame reference    |
| payload SHA-256           |
+---------------------------+
| opaque payload bytes      |
+---------------------------+
~~~

The fixed prefix uses network byte order. Header JSON is canonical and has an
exact schema. The payload length is bounded before allocation. Each frame
carries its own SHA-256 payload digest.

There is one global sequence across all channels, plus an independent byte
offset for each channel. A receiver can therefore detect a lost/reordered
frame without confusing the progress of an observer channel with the raw
source offset.

Every derived observer frame identifies the raw source frame it describes by
global sequence, source offset, and payload digest. It cannot silently attach
to a visually similar but different source frame.

The raw channel is lossless. Concatenating its payloads in admitted sequence
order reproduces the exact original source bytes. The protocol does not
compress or reinterpret those bytes. Structural projections are additional
views, not replacements for the raw source.

## Progressive source emission

RadianceEmitter.iter_source reads a binary source in bounded chunks. For
each raw chunk it emits the source.raw frame, then asks each configured
observer for zero or more independent projections. The projections are
multiplexed into the same global frame sequence and refer to that exact raw
chunk.

A receiver incrementally decodes arbitrary transport packet boundaries,
checks sequence/source/Ground/Intention and per-channel offsets, writes raw
bytes to an external sink, and routes each projection to a specialist
handler. A channel handler can feed the same shared StructuralMemory
introduced in PIX-007.

The receiver accepts a small SourceSink contract rather than prescribing a
local file copy. MemorySourceSink is used by tests; FileSourceSink writes a
reconstructed copy; ReferenceOnlySourceSink advances only a source byte
cursor and retains no raw payload. The latter is the mode for interpreting a
FileVisor-backed object that already persists externally. For an upload to a
new destination, a storage-specific sink can implement the same write_at /
truncate_to contract while committing data to that external store.

### Direct FileVisor source

FileVisorRangeStream adapts the pinned FileVisor RemoteHTTPSource
to this bounded binary-read interface. On a fresh source it prefers
FileVisor's range-first discovery: the first verified 206 response establishes
the source identity and revision pin while also supplying the first bytes.
There is no separate metadata round trip before the first data range. For a
resumed source it calls describe(), compares the newly observed revision with
the saved pin, and only then reads from the checkpointed offset. No complete
local source copy is required before interpretation begins.

A typical use is:

~~~python
from filevisor import RemoteHTTPSource, ResourceBudget
from experiments.pixel_multifield.streaming_radiance.range_source import FileVisorRangeStream
from experiments.pixel_multifield.streaming_radiance.protocol import RadianceEmitter
from experiments.pixel_multifield.streaming_radiance.observers import default_observers
from experiments.pixel_multifield.streaming_radiance.receiver import (
    RadianceReceiver, ReferenceOnlySourceSink,
)

remote = RemoteHTTPSource(
    approved_https_url,
    allowed_hosts={"approved.example"},
    budget=ResourceBudget(max_bytes=64 * 1024, max_total_bytes=16 * 1024 * 1024),
)
source = FileVisorRangeStream(remote, chunk_size=64 * 1024)
receiver = RadianceReceiver(sink=ReferenceOnlySourceSink())
emitter = RadianceEmitter(
    stream_id="session-identifier",
    source_id=source.source_id,
    source_revision=source.source_revision,
    source_revision_id=source.source_revision_id,
    ground_version="your-ground-version",
    intention_id="your-active-intention",
    intention_revision=1,
)
for frame in emitter.iter_source(
    source, chunk_size=source.chunk_size,
    observers=default_observers(frame_index_stride=source.chunk_size),
):
    receiver.ingest(frame)
~~~

A resumed stream constructs a new FileVisorRangeStream with
start_offset=cursor.source_offset and
expected_revision_id=cursor.source_revision_id, then resumes the emitter with
RadianceEmitter.resume(cursor). The adapter rediscovers the current FileVisor
descriptor and compares its exact revision digest to the saved cursor before
reading further ranges. The digest is sufficient to re-establish the current
RevisionPin without storing HTTP-specific ETag fields in Pixel's cursor.

FileVisor's range implementation validates HTTPS host admission, public
address resolution, exact Content-Range, ETag or Last-Modified consistency,
identity content encoding, redirect refusal, and request/byte/memory budgets.
The adapter imposes an additional safety rule: if the source has no stable
revision validator, only a single bounded range that covers the entire object
is admitted. It will not stitch several independently unversioned ranges into
a purportedly coherent file. This is conservative by design.

The source does not need to finish loading before interpretation begins.
The source can keep producing frames while the receiver processes previous
ones. If the receiver falls behind, RadianceFrameBuffer signals
backpressure; frames are retained for retry rather than silently discarded.
An actual transport can pause the source, buffer on the sender, or apply an
explicit source-specific loss/reacquisition policy.

## Stream completion is a fact

The stream.control terminal frame records:
- stream identity;
- total raw source bytes;
- total raw source frames;
- a resumable hash chain over the raw frames.

The receiver validates those values against its own running state. A missing
terminal frame means **incomplete or paused**, not complete. A valid terminal
frame means the declared source sequence has ended. Frames after that marker
are rejected.

The source chain is formed from the prior chain digest, each raw frame's
offset, length, and payload digest. The separate full radiance chain binds
global sequence, channel, origin reference, payload digest, source revision,
Ground, and Intention. These are integrity checks, not signatures or source
authentication; a trusted transport/manifest must establish who is allowed to
speak for a source.

## Cursor plus structural memory

The RadianceCursor stores:
- stream/source identity, source revision, Ground, and Intention revision;
- next global sequence and per-channel offsets;
- raw-frame count and source-chain digest;
- full radiance-chain digest;
- a bounded set of recent raw-frame origin pins;
- whether the terminal marker has been accepted.

RadianceCheckpointStore commits that cursor and the current
StructuralMemory.model_view() together as one immutable FileVisor operation
artifact. The checkpoint identity is stable for one stream and next-sequence
cut. The FileVisor journal records the operation; the artifact store retains
the exact cursor and structural snapshot.

Recovery:
1. verifies/reconstructs the FileVisor OperationLedger from its journal;
2. finds the highest committed checkpoint for the stream;
3. independently validates the cursor and structural memory snapshot;
4. truncates any uncheckpointed tail in the external raw sink to the
   committed source offset;
5. seeks the external source to that offset;
6. resumes the emitter with the saved global sequence, per-channel offsets,
   origin pins, and source-chain digest.

The process does not reread or reclassify the already-checkpointed prefix.
Only the uncheckpointed tail is streamed again. This makes the external
source the persistence authority and the interpreter the active measurement
engine.

A projection handler may run again after a crash that occurs after it updates
memory but before the next checkpoint. Handlers should therefore be pure or
idempotent on (stream_id, sequence, payload_digest). The included structural
claim handler is idempotent through its shared evidence identity. FileVisor
does not make arbitrary remote observer side effects exactly-once.

## Reproduction

From the repository root with the pinned PIX dependencies installed:

~~~sh
python -m unittest discover \
  -s experiments/pixel_multifield/streaming_radiance \
  -p 'test_*.py' -v

python experiments/pixel_multifield/streaming_radiance/benchmark.py \
  --data-bytes 1048576 \
  --repetitions 3 \
  --chunk-sizes 256,1024,4096,16384 \
  --transport-chunk-bytes 2048 \
  --output pixel-008-radiance-benchmark.json
~~~

Tests cover:
- exact binary frame round trips and incremental decoding at arbitrary
  packet boundaries;
- canonical header and payload digest checks;
- global sequence and channel-offset enforcement;
- projections bound to their exact source frame;
- terminal manifest validation and incomplete-stream handling;
- bounded buffer/backpressure without silent loss;
- exact raw-source reconstruction through two independent observer channels;
- bounded FileVisor range reads, revision-pin resume, and refusal of unsafe
  multi-range streaming from unversioned sources;
- a reference-only receiver path that retains no second raw source copy;
- FileVisor cursor+memory checkpointing;
- a hard process death after an extra raw frame is written but before its
  cursor is committed, followed by tail truncation and exact resume.

The benchmark measures encode, incremental decode, raw sink reconstruction,
two projection channels, and shared structural-memory pooling for several
chunk sizes. It reports source bytes/s, radiance frames/s, wire expansion,
time-to-first-projection, and memory/evidence counts. The latest full pinned
run on the current code (1 MiB source, three repetitions) produced:

| Raw chunk size | Source throughput | Wire expansion | First projection | Total radiance frames/s | Structural snapshot |
|---:|---:|---:|---:|---:|---:|
| 256 B | 0.85 MB/s | 11.41x | 349 us | 9,952 | 2.31 MB |
| 1 KiB | 3.29 MB/s | 3.60x | 306 us | 9,652 | 578 KB |
| 4 KiB | 13.15 MB/s | 1.65x | 299 us | 9,642 | 146 KB |
| 16 KiB | 39.32 MB/s | 1.16x | 349 us | 7,236 | 37.8 KB |

Every case reconstructs the exact 1 MiB source and admits two observer claims
per raw chunk while sharing one source-frame evidence record. The first
projection is measured on an in-memory synthetic source and does not include
a real FileVisor/network round trip. Smaller chunks reduce the amount of source
data that must be read before the first projection can be emitted, while
larger chunks reduce metadata and observer overhead. In this local reference
path, first-projection CPU time is roughly 0.30–0.35 ms across these sizes;
the main observed difference is sustained throughput and wire expansion.

These are local Python reference measurements; they exclude disk/network
transport, GPU kernels, video decoding, and real parallel specialist
execution. The analytic 1080p/4K/8K pixel rates are reported separately as
workload requirements, never as achieved throughput. Verification: [GitHub
Actions #48200481954](https://github.com/Kier73/In-Formation-Space/actions/runs/48200481954).
The full workflow passed PIX-001–PIX-008, the 1,152-scene visual experiment,
and Chromium evidence retention.

## Composition with the Pixel line

- PIX-004: source/Ground/Intention-pinned action candidates and replay.
- PIX-005: distinct action dispatch, external effect, successor observation,
  result commit, and publication stages.
- PIX-006: compatible multi-observer joins and partial-join recovery.
- PIX-007: rolling sensory cache, many specialists, shared structural memory,
  evidence deduplication, and FileVisor structural checkpoints.
- FileVisor: external artifact persistence, journal verification, and
  checkpoint recovery.
- Structural-Vision: stream novelty/adaptation can become one observer
  channel; it is not the long-term structural fact store.
- SummerDeltaAttention: an optional associative retrieval channel/baseline;
  it is not a replacement for exact raw-source reconstruction or the
  structural evidence graph.

## Current boundaries

The included observers emit small deterministic fixture projections; they
are not trained classifiers. The test source is a binary stream, not a live
browser, camera, remote object store, or media decoder. The protocol has
content integrity but not cryptographic sender authentication, multi-host
quorum, or anti-rollback authority. Those remain explicit integration
requirements rather than hidden assumptions.

The next build should replace fixture observers with GPU/native batch
observers and measure how many source bytes and structural distinctions they
can absorb per second without losing transition-relevant information.
