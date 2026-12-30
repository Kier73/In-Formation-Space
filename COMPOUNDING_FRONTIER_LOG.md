# Compounding Frontier Log

Append-only capability graph and build evidence.

## 2026-12-30 — Synaptic graph runner import-path failure

- Failure wall: the first main-branch synaptic graph run invoked the builder as a file path, while it imported the protocol module using the package-qualified name `ifs_verify.capability_inheritance`; Python placed the `ifs_verify/` directory, not the repository root, at `sys.path[0]`.
- Observed result: `ModuleNotFoundError: No module named 'ifs_verify'`; graph discovery did not start and no capability-count or WCC measurement was produced.
- Correction: the builder now uses a package-relative import when imported as a module and a same-directory fallback when invoked directly by the workflow.
- Gate correction: the final `CANDIDATE_REGRESSION_REFUSED` step now runs with `always()`, so a graph-builder exception cannot bypass fail-closed reporting.
- Integrity: no tests or strict validation rules were weakened. The graph run must be repeated before any graph snapshot can be promoted.

## 2026-12-30 — Repository-exchange test ordering failure

- Failure wall: the new `test_capability_graph` test reached the main-branch hourly exchange suite before its graph-builder module was merged, producing `ModuleNotFoundError: No module named 'ifs_verify.ecosystem_capability_graph'`.
- Scope: this was a sequencing/integration failure; the graph test was present while its implementation was still isolated on the feature branch. It did not indicate a failed capability proof or a measured graph regression.
- Correction: the graph-builder implementation and tests were merged together in the synaptic-bus infrastructure PR. The pull-request validation suite passed after the paired implementation landed.
- Integrity: the test was retained; no test was disabled or weakened.

## 2026-12-30 — Graph runner package-context failure

- Failure wall: the graph runner was invoked as a file path. Its package-relative import failed, and the fallback direct import then failed because `capability_inheritance.py` itself imports sibling modules relatively.
- Observed result: `ImportError: attempted relative import with no known parent package`; discovery did not begin and no graph metrics were measured.
- Correction: the workflow now invokes the builder as `python -m ifs_verify.ecosystem_capability_graph`, preserving package context for the protocol and its sibling modules.
- Additional correction: if the builder fails before producing a snapshot, the workflow now writes an explicit failure snapshot and appends the build outcome to this log. Unknown metrics remain null rather than being reported as zero.
- Integrity: strict discovery remains enabled; promotion is refused on this failure.
