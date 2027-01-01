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

## 2027-01-01T14:26:20.213994Z — Synaptic capability graph
- Trigger: push ()
- Capabilities: 27
- Directed edges: 25
- Unresolved dependency edges: 11
- Stale source revision bindings: 84
- Largest weakly-connected component: 8/27 (296296 ppm)
- Weakly-connected components: 8
- Quarantined: 20
- Unavailable repositories: 0
- Evidence-complete snapshot gate (strict discovery, dependency closure, complete peer and contract scans, 0 quarantined): FAIL
- Candidate regression refused: True
- New direct edges: 25
- New multi-hop pipelines: 18
- Contract-dialect manifests: 53/56 adapted; 3 refused
- Contract-compatible candidate edges (not execution verified): 12
- Contract artifact bindings: 76 bound; 3 digest mismatches
- Contract scan failures: 0
- Graph digest: f71a8c5eff66dd4b3a069d1ac4427ec186a47b02d5e6ff42e7554ab734064136
- Snapshot digest: c10f50c2c938b2b94765ee8574f8f503952e2cfd02c8b64559b1273aaaea8e4f
- Failure walls:
  - CAPABILITIES_QUARANTINED
  - STRICT_DISCOVERY_FAILED
  - UNRESOLVED_DEPENDENCIES
  - CapabilityProtocolError: failed to ingest /home/runner/work/_temp/vl-peer-repositories/The-Virtual-Layer/The Virtual Layer/capabilities/vl.compounding-meta-loop.capability.json: verification_evidence.verifier must be a non-empty string
Traceback (most recent call last):
  File "/home/runner/work/In-Formation-Space/In-Formation-Space/ifs_verify/capability_inheritance.py", line 1006, in ingest_envelope_file
    validated = validate_capability_envelope(
                ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/home/runner/work/In-Formation-Space/In-Formation-Space/ifs_verify/capability_inheritance.py", line 419, in validate_capability_envelope
    _require_nonempty_str(evidence.get("verifier"), "verification_evidence.verifier")
  File "/home/runner/work/In-Formation-Space/In-Formation-Space/ifs_verify/capability_inheritance.py", line 154, in _require_nonempty_str
    raise CapabilityProtocolError(f"{field} must be a non-empty string")
ifs_verify.capability_inheritance.CapabilityProtocolError: verification_evidence.verifier must be a non-empty string

The above exception was the direct cause of the following exception:

Traceback (most recent call last):
  File "/home/runner/work/In-Formation-Space/In-Formation-Space/ifs_verify/ecosystem_capability_graph.py", line 449, in main
    hub.discover_from_repositories(roots, strict=True)
  File "/home/runner/work/In-Formation-Space/In-Formation-Space/ifs_verify/capability_inheritance.py", line 1038, in discover_from_repositories
    rec = self.ingest_envelope_file(env_path, repo_root=resolved_root, strict=strict)
          ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  File "/home/runner/work/In-Formation-Space/In-Formation-Space/ifs_verify/capability_inheritance.py", line 1021, in ingest_envelope_file
    raise CapabilityProtocolError(f"failed to ingest {envelope_path}: {exc}") from exc
ifs_verify.capability_inheritance.CapabilityProtocolError: failed to ingest /home/runner/work/_temp/vl-peer-repositories/The-Virtual-Layer/The Virtual Layer/capabilities/vl.compounding-meta-loop.capability.json: verification_evidence.verifier must be a non-empty string

  - Unresolved dependency edges: 11
