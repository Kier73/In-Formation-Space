# Native observer lane ABI

PIX-009 defines a small C ABI so the scheduler can dispatch the same
source-bound adaptive tokens to Python, native CPU, CUDA, or remote lanes.
The authoritative contract is the file
[pixel_observer_lane_v1.h](pixel_observer_lane_v1.h).

## Execution boundary

The host owns:
- source identity and exact revision digest;
- Ground and Intention revisions;
- adaptive token formation and source evidence references;
- lane capability registration, priorities, deadlines, resource reservations;
- result admission, sufficiency, disagreement and conflict handling;
- StructuralMemory and FileVisor checkpoint/recovery.

A native lane owns only its execution context and model-private state. It may
compute claims, predictions, residuals, or proposals; it cannot promote a
hypothesis to a verified claim without a host-visible verifier receipt.

## ABI lifecycle

1. Load the plugin and call pixel_observer_lane_v1().
2. Check abi_version == PIXEL_OBSERVER_LANE_ABI_VERSION and struct_size
   before reading function pointers.
3. Call describe() and copy its canonical integer-only JSON descriptor.
   The descriptor must declare modalities, predicates, backend, worker
   count, maximum batch, queue capacity, memory profile and lane contract
   digest. The host turns this into a LaneSpec and admission-checks it.
4. Call open() with canonical configuration JSON.
5. Submit bounded batches. A submit returning PIXEL_LANE_QUEUE_FULL accepted
   nothing; the host retains the batch and retries after capacity is available.
6. Poll results. The host copies every result payload immediately, then checks
   token/source/Ground/Intention/lane digests, predicate scope, confidence,
   and evidence references before admitting it.
7. Call cancel() for work no longer relevant to the current Intention.
   Cancellation is best-effort and cannot roll back arbitrary external effects.
8. Checkpoint plugin-private state with export_state(). Store it beside (but
   distinctly from) the FileVisor source cursor and StructuralMemory snapshot.
   Restore only when the plugin configuration digest matches.
9. Call close().

## Host-side asynchronous executor

The Python AsyncLaneHost is the reference owner of the submit/poll/cancel
lifecycle. It turns the scheduler's digest-bound assignments into bounded
LaneBatchRequest records, groups by lane/max_batch, retries QUEUE_FULL
requests without dropping them, and validates each LaneCompletion against
the original request before admission.

The host models:
- submitted, queued, partial, completed, cancel-requested, cancelled,
  timed-out and failed states;
- task-specific deadlines and queue-full retries;
- exact lane, token, source revision, Ground, Intention and evidence pin checks;
- idempotent same-result replay and rejection of changed duplicate results;
- partial completion, where accepted observations can be retained while the
  lane continues the rest of its batch;
- explicit sufficiency after completion, including missing or contradictory
  predicates;
- cancellation on Intention replacement and rejection of late completion.

AsyncLaneHost.state_manifest() exports a digest-bound host record of request
bodies, lane contract identities, request states, accepted observation
identities/digests, terminal outcomes and scheduler counters. The lane's
private queue/model state is separately exported through the C ABI. On
checkpoint, keep the PXRD/FileVisor source cursor, StructuralMemory,
async-host manifest and lane-private state as separate objects with their own
digests.

## Memory and lifetime rules

canonical_token_record bytes are borrowed only for the duration of submit.
A plugin that continues asynchronously must copy what it needs before
returning. Result payload bytes are borrowed from the plugin only until the
next poll, cancel, or close; the host copies them immediately.

Every batch has a byte budget and deadline. A plugin must bound its internal
queue and return QUEUE_FULL rather than accepting more work than its
declared capacity. resident_bytes is returned per result as an observation
for resource accounting; the host also checks process-level memory where
available.

All cross-ABI confidence values are integer parts-per-million. Token and
claim payloads are canonical UTF-8 JSON; the canonical profile is responsible
for finite values and safe integer ranges. No pointer, C++ object, GPU handle,
allocator, stream, or framework tensor crosses from one plugin into another.

## GPU lane pattern

A CUDA lane should batch across tokens, not launch a kernel per tiny token.
A practical design is:
- CPU host performs cheap admission and groups tokens by model, modality and
  tensor layout;
- one pinned staging area packs several token payloads and a compact evidence
  index;
- a native lane submits one or more batches to a CUDA stream;
- the lane polls completed batches and returns small claim records, not copied
  input images;
- the host joins lane results by exact token digest and retains the original
  FileVisor source reference.

A GPU lane may return intermediate projections or uncertainty scores without
being required to finish every specialist in one kernel. Those scores can
trigger a second refinement pass.

## Native test plan

The local hardware test harness should eventually include:
- C and C++ header compilation with ABI/version/sizeof checks;
- mock plugin load/describe/open/submit/poll/cancel/close;
- queue-full, partial-result, deadline and cancellation behavior;
- stale token, source revision, Ground and Intention rejection;
- malformed claim bytes, wrong lane digest and missing evidence rejection;
- implementation-digest mismatch and verifier-digest mismatch rejection;
- export/import checkpoint parity and configuration mismatch refusal;
- CPU-vs-GPU numerical parity with declared tolerances;
- concurrent batch throughput and memory high-water measurements;
- fault injection while work is in-flight, then restore without replaying
  already committed StructuralMemory evidence.

No native implementation or GPU throughput claim is included in PIX-009 v0.1.
This header is the integration contract for your subsequent local hardware
tests, not evidence that a kernel has already been compiled or run.
