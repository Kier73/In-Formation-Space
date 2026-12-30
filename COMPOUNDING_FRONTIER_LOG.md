# Compounding Frontier Log

Append-only capability graph and build evidence.

## 2026-12-30 — Synaptic graph runner import-path failure

- Failure wall: the first main-branch synaptic graph run invoked the builder as a file path, while it imported the protocol module using the package-qualified name `ifs_verify.capability_inheritance`; Python placed the `ifs_verify/` directory, not the repository root, at `sys.path[0]`.
- Observed result: `ModuleNotFoundError: No module named 'ifs_verify'`; graph discovery did not start and no capability-count or WCC measurement was produced.
- Correction: the builder now uses a package-relative import when imported as a module and a same-directory fallback when invoked directly by the workflow.
- Gate correction: the final `CANDIDATE_REGRESSION_REFUSED` step now runs with `always()`, so a graph-builder exception cannot bypass fail-closed reporting.
- Integrity: no tests or strict validation rules were weakened. The graph run must be repeated before any graph snapshot can be promoted.
