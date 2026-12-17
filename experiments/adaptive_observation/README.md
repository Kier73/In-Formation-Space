# Adaptive byte observation — experiment 001

**Status:** bounded prototype; transport-neutral planner, not a network client.

## Question

Can an observer acquire a useful structural picture of a remote byte-addressed source without reading the entire object, then spend later read budgets where the current evidence suggests the greatest unresolved structural contrast?

This experiment combines three existing lines of work:

- [E-CPU](https://github.com/Kier73/E-CPU): INTERNET-native service state, conditional requests, revision-aware observation, and recoverable computation.
- [FileVisor](https://github.com/Kier73/FileVisor): remote-backed address spaces, explicit retention, source revalidation, and the distinction between committed work and published results.
- [Intelligent Emulation](https://github.com/Kier73/Intelligent-Emulation): range-first sensing, source-linked observations, Structural Vision interchange, and bounded model/evidence separation.
- [Structural Vision](https://github.com/Kier73/Structural-Vision): multi-resolution observation, structural residuals, uncertainty, and active attention.
- This repository's [continuous byte DAG observer](../../gtn_forge/projects/continuous_byte_dag_observer/observer_kernel.py): integer-only byte-window summaries and strong-ETag range admission.

The new code is deliberately small and independent. It does not import sibling repositories or silently claim their verification status.

## What it does

`adaptive_observer.py` provides:

1. A source session pinned to one strong ETag and exact source length.
2. Integer-only byte-window signatures: unique byte count, scaled mean, printable/zero/high-byte ratios, and transition ratio.
3. A stratified first-look plan when no windows have been observed.
4. A deterministic refinement plan that scores unobserved windows using the contrast between nearest observed neighbours and the distance between those neighbours.
5. Exact coalescing of adjacent selected windows into inclusive HTTP-style byte ranges.
6. A record operation that accepts only planned windows, exact returned lengths, and the original strong ETag.
7. A digest-bound receipt listing observed windows and total acquired bytes.

All plan budgets are per planning round. The receipt tracks cumulative observations for the session. The planner itself performs no network I/O and persists no source bytes.

## PIX-009 composition

`pixel009_bridge.py` converts only already-recorded windows into PIX-009
`ObservationUnit` values. It binds each unit to the caller's source revision,
Ground, Intention, exact range locator, and observed-window digest. The existing
PIX-009 `AdaptiveTokenizer` remains responsible for coalescing/refining units;
its scheduler and observer lanes remain responsible for task-relative
measurement. This planner owns only the earlier acquisition decision: which
remote byte windows to request under a pinned revision and byte budget.

Unobserved windows never become ObservationUnits. The bridge does not infer
missing features, semantic meaning, or completeness from the sampled windows.

## Structural-Vision-guided range attention

`structural_vision_bridge.py` converts already-admitted PIX-009
`NoveltyReceipt` values into a digest-bound `WindowPriorityHints` contract.
The projection checks that each receipt matches its exact token and that all
tokens/receipts share the same source revision, Ground, and Intention. It
derives byte-window indices only from the tokens' source-range evidence
references.

When supplied to the planner, a high-novelty observed window raises the
priority of nearby unobserved windows using inverse-distance decay. The hint
manifest digest is included in the range-plan digest. Hints must refer only to
windows already recorded by the observer; they cannot manufacture an
ObservationUnit or claim that an unobserved region contains a feature.

The optional FileVisor adapter additionally checks source ID, source revision,
revision digest, Ground, Intention, and window-size equality before admitting
the hints. This makes Structural Vision an attention controller over
FileVisor-backed acquisition, not a transport or evidence authority.

The policy is intentionally heuristic. Novelty is predictive and
observer-relative; it can guide where to look next but cannot satisfy a task
predicate. The acquisition planner still verifies the exact range bytes and
FileVisor source revision independently.

## FileVisor runtime composition

`filevisor_bridge.py` adds an optional adapter for FileVisor's
`VirtualResourceHandle`. It:

1. Revalidates and pins the FileVisor source before planning.
2. Uses FileVisor's own bounded `read(..., retain=False, use_retained=True)`
   path for each coalesced range.
3. Checks the returned source/revision identity, exact range coordinates,
   total length, byte count, and HTTP-range status.
4. Revalidates the source after every read and refuses revision drift.
5. Splits coalesced responses into the exact selected windows, records only
   their digests/features, and emits PIX-009 ObservationUnits.

FileVisor remains the transport, budget, revision, and retained-observation
authority. The planner does not open sockets or persist bytes. Receipts distinguish bytes
returned to the interpreter from backing-source byte/request counter deltas,
so a retained read is not misreported as a network transfer. Retained reads
may be reused by FileVisor only when its own source-revision checks admit them.
The bridge requires a strong FileVisor revision pin and a strong ETag.

This is an optional integration surface: the core planner still runs without
FileVisor installed. The test suite uses a contract-faithful fake handle so the
bridge's admission logic can be tested in the repository's normal zero-extra-
dependency CI; FileVisor's own runtime tests remain the authority for its
transport and recovery implementation.

## Run

From the repository root:

```bash
python -m unittest discover -s experiments/adaptive_observation -p 'test_*.py' -v
```

The module has no third-party dependencies.

## Example

```python
from adaptive_observer import AdaptiveByteObserver

observer = AdaptiveByteObserver(
    source_etag='"object-revision-17"',
    source_length=1_000_000,
    window_size=4096,
)

first_plan = observer.plan(budget_bytes=16_384)
assert first_plan.verify()

# A separately admitted transport fetches each selected range with If-Match
# and validates the HTTP 206 Content-Range and ETag before returning bytes.
# Split coalesced response bodies back into their exact selected windows.
for index, window_bytes in externally_fetched_windows:
    observer.record(
        plan=first_plan,
        index=index,
        data=window_bytes,
        response_etag='"object-revision-17"',
    )

next_plan = observer.plan(budget_bytes=16_384)
receipt = observer.receipt()
```

The sketch intentionally leaves `externally_fetched_windows` to the transport. The planner is not an HTTP client and does not establish that a remote server honored a range request. A production FileVisor adapter must independently validate status 206, exact Content-Range, total length, strong ETag equality, authorization, and source policy before passing bytes to `record`.

## Equal-budget synthetic benchmark

Run:

```bash
python -m experiments.adaptive_observation.benchmark_adaptive_observation
```

The benchmark compares four adaptive rounds against eight fixed, evenly spaced
windows, with exactly the same total byte budget. Four synthetic fixtures vary
the placement and width of region boundaries. It reports selected windows,
distinct regions observed, and boundary-adjacent-window recall.

This is deliberately a falsifiable, limited experiment: a fixture where the
adaptive policy loses to the fixed baseline is useful evidence about its
heuristic, not a reason to hide or tune away the result. Synthetic boundary
recall is not semantic accuracy and does not predict performance on arbitrary
files. Real-source evaluation must use revision-pinned fixtures with separately
declared structural ground truth.

### Recorded synthetic result (four rounds, 512 bytes per strategy)

The CI run on the edge-priority correction produced:

| Fixture | Adaptive boundary recall | Fixed uniform | Adaptive regions seen | Fixed regions seen |
|---|---:|---:|---:|---:|
| Three aligned boundaries | 66.7% | 0% | 3 | 4 |
| Three offset boundaries | 33.3% | 33.3% | 2 | 4 |
| Narrow middle region | 75.0% | 25.0% | 3 | 2 |
| Single late boundary | 50.0% | 50.0% | 2 | 2 |

The result is mixed by design. Adaptive refinement improves boundary recall
for the aligned and narrow fixtures, matches the fixed baseline on the offset
and late-boundary fixtures, and does not maximize broad region coverage in
every case. The offset fixture shows why one score cannot stand in for task
utility: equal boundary recall coexists with different region coverage.

The next policy should expose an Intention-specific objective rather than
treating boundary recall as universal. For a boundary-inspection task,
boundary-adjacent recall may dominate; for broad classification, distinct
region coverage may matter more. A future evaluator should report both, retain
the full evidence set, and never tune against hidden fixture labels at runtime.

## Claim boundaries

- The ETag pins a representation revision only under the source server's validator contract. It is not publisher authentication.
- The digest identifies the bytes supplied to the planner. It does not prove the server supplied the correct bytes.
- The signature is a compact structural descriptor, not a semantic embedding or content classifier.
- The refinement score is a heuristic acquisition priority. It is not a calibrated probability, prediction of unseen content, or proof that the selected windows are globally optimal.
- A successful plan verification checks its own canonical digest and bounded accounting. It does not verify a remote response.
- No source bytes are retained by the planner; the caller controls buffers, artifacts, and retention.
- A changed ETag causes refusal. Re-observation under a new revision should begin a new session rather than mixing revisions.

## Next experiments

1. Compare uniform sampling, stratified sampling, and residual/gap refinement on synthetic streams with known boundaries.
2. Measure byte budget, request count, coverage, boundary-detection recall, and time-to-first-useful-observation.
3. Compare the heuristic selector against the exact finite observer and cost-aware acquisition planners in Intelligent Emulation.
4. Add a FileVisor transport adapter only after its HTTP range and source-revalidation contracts are independently exercised.
5. Feed the resulting source-linked windows into Structural Vision and retain candidate interpretations separately from acquired observations.
6. Test restart/rejoin with an explicit checkpoint that references retained window observations rather than embedding a remote source copy.

## Provenance

This experiment is a new, standalone implementation inspired by the public source paths linked above. No sibling repository source code has been copied into this directory. Cross-project integration remains a planned adapter step, not an accomplished runtime connection.
