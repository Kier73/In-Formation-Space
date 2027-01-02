"""Auto-synthesized emergent capability `ifs.emergent.certified-affine-reachability` v1.1.0.

Intention: certify_affine_reachability_obstruction
Generated deterministically by In-Formation-Space Capability Inheritance Protocol.
Every stage artifact SHA-256 and inter-stage contract is re-verified fail-closed
before execution.
"""
from __future__ import annotations

import hashlib
import importlib
import importlib.util
import json
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

CAPABILITY_IDENTITY = 'ifs.emergent.certified-affine-reachability'
CAPABILITY_VERSION = '1.1.0'
STAGES: list[dict[str, Any]] = json.loads('[\n  {\n    "artifact_sha256": "608125141e8260b900dfc032b59445fc67ac50a48ea48a116e6c35b57dc90d20",\n    "bundled_path": "artifacts/stages/stage_0_peer_capabilities.py",\n    "entrypoint": "navigable_compute.peer_capabilities:encode_affine_reachability_to_cnf",\n    "identity": "nc.quotient-obstruction.cnf-encoder",\n    "input_schema": "nc.affine-reachability-problem.v1",\n    "output_schema": "vl.structured-cnf-encoding.v1",\n    "source_repository": "Kier73/Navigable-Compute",\n    "source_revision": "f853b3bbea3d14b83fd8cbd73448e48a9b547098",\n    "stage_index": 0,\n    "support_files": [],\n    "version": "1.0.0"\n  },\n  {\n    "artifact_sha256": "1b655731433bef3e16d98046cfebf5e91879e8f1e92332db972f5c69b1a41e1a",\n    "bundled_path": "artifacts/stages/stage_1_peer_capabilities.py",\n    "entrypoint": "solve_structured_cnf_v1_1",\n    "identity": "ifs.rup-solver.exact-q-reducer",\n    "input_schema": "vl.structured-cnf-encoding.v1",\n    "output_schema": "ifs.proof-candidate.v1",\n    "source_repository": "Kier73/In-Formation-Space",\n    "source_revision": "dfc5ddffcaad52d2709b7d38b3e44cec801d6a62",\n    "stage_index": 1,\n    "support_files": [\n      {\n        "bundled_path": "artifacts/stages/cdcl_rup_solver.py",\n        "sha256": "e9279c8017fbc990e0990410f64dd3bd792754e11625fb84c2bb79e1dff11d5e",\n        "size_bytes": 21187\n      }\n    ],\n    "version": "1.1.0"\n  },\n  {\n    "artifact_sha256": "1b655731433bef3e16d98046cfebf5e91879e8f1e92332db972f5c69b1a41e1a",\n    "bundled_path": "artifacts/stages/stage_2_peer_capabilities.py",\n    "entrypoint": "verify_proof_candidate_via_vl64",\n    "identity": "vl64.unsat-proof.independent-verifier",\n    "input_schema": "ifs.proof-candidate.v1",\n    "output_schema": "vl.certified-reachability-verdict.v1",\n    "source_repository": "Kier73/VL-64",\n    "source_revision": "083fb608452c828aad0467874ec26c8413f02806",\n    "stage_index": 2,\n    "support_files": [\n      {\n        "bundled_path": "artifacts/stages/cdcl_rup_solver.py",\n        "sha256": "e9279c8017fbc990e0990410f64dd3bd792754e11625fb84c2bb79e1dff11d5e",\n        "size_bytes": 21187\n      }\n    ],\n    "version": "1.0.0"\n  }\n]')


def _has_float(value: Any) -> bool:
    if isinstance(value, float):
        return True
    if isinstance(value, Mapping):
        return any(_has_float(k) or _has_float(v) for k, v in value.items())
    if isinstance(value, (list, tuple)):
        return any(_has_float(x) for x in value)
    return False


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_stage_fn(stage: Mapping[str, Any], package_root: Path) -> Any:
    bundled = (package_root / stage['bundled_path']).resolve()
    if not bundled.is_file():
        raise FileNotFoundError(f"missing stage artifact: {stage['bundled_path']}")
    actual_sha = _sha256_file(bundled)
    if actual_sha != stage['artifact_sha256']:
        raise ValueError(
            f"stage {stage['identity']} artifact SHA-256 mismatch: "
            f"expected {stage['artifact_sha256']}, got {actual_sha}"
        )
    for aux in stage.get('support_files', []):
        aux_path = (package_root / aux['bundled_path']).resolve()
        if not aux_path.is_file() or _sha256_file(aux_path) != aux['sha256']:
            raise ValueError(f"support artifact tampered: {aux['bundled_path']}")
    ep = stage['entrypoint']
    if ':' in ep:
        mod_name, func_name = ep.split(':', 1)
        try:
            mod = importlib.import_module(mod_name)
        except ImportError:
            top_pkg = mod_name.split('.', 1)[0]
            for base in (package_root, Path.cwd().resolve()):
                for anc in (base, *base.parents):
                    if (anc / top_pkg / '__init__.py').is_file():
                        if str(anc) not in sys.path:
                            sys.path.insert(0, str(anc))
                        break
                    for sib in (
                        anc / 'Navigable-Compute-main',
                        anc / 'In-Formation-Space-main',
                        anc / 'The Virtual Layer' / 'python',
                        anc / 'The Virtual Layer',
                    ):
                        if (sib / top_pkg / '__init__.py').is_file():
                            if str(sib) not in sys.path:
                                sys.path.insert(0, str(sib))
                            break
            mod = importlib.import_module(mod_name)
        mod_file = getattr(mod, '__file__', None)
        if mod_file and Path(mod_file).is_file():
            live_sha = _sha256_file(Path(mod_file))
            if live_sha != stage['artifact_sha256']:
                raise ValueError(f"imported module SHA-256 drift for {mod_name}")
        return getattr(mod, func_name)
    mod_name = f"_vl_emergent_stage_{stage['stage_index']}_{actual_sha[:12]}"
    spec = importlib.util.spec_from_file_location(mod_name, str(bundled))
    if spec is None or spec.loader is None:
        raise ImportError(f"unable to load stage module: {bundled}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = mod
    spec.loader.exec_module(mod)
    return getattr(mod, ep)


def _canon_digest(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode('utf-8')
    return hashlib.sha256(raw).hexdigest()


def run_emergent_capability_with_trace(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Execute the verified multi-peer pipeline and return final output plus per-stage trace."""
    if not isinstance(payload, Mapping) or _has_float(payload):
        raise ValueError('input payload must be a zero-float mapping')
    package_root = Path(__file__).resolve().parent.parent
    current: dict[str, Any] = dict(payload)
    stage_traces: list[dict[str, Any]] = []
    for stage in STAGES:
        if current.get('schema') != stage['input_schema']:
            raise ValueError(
                f"stage {stage['identity']} expected input schema "
                f"{stage['input_schema']!r}, got {current.get('schema')!r}"
            )
        fn = _load_stage_fn(stage, package_root)
        nxt = fn(current)
        if not isinstance(nxt, Mapping) or _has_float(nxt):
            raise ValueError(f"stage {stage['identity']} emitted invalid or float output")
        if nxt.get('schema') != stage['output_schema']:
            raise ValueError(
                f"stage {stage['identity']} expected output schema "
                f"{stage['output_schema']!r}, got {nxt.get('schema')!r}"
            )
        nxt_dict = dict(nxt)
        trace_entry: dict[str, Any] = {
            'stage_index': stage['stage_index'],
            'identity': stage['identity'],
            'version': stage['version'],
            'input_schema': stage['input_schema'],
            'output_schema': stage['output_schema'],
            'output_digest': _canon_digest(nxt_dict),
        }
        if isinstance(nxt_dict.get('remote_observation'), Mapping):
            trace_entry['remote_observation'] = dict(nxt_dict['remote_observation'])
        if isinstance(nxt_dict.get('proof_format'), str):
            trace_entry['proof_format'] = nxt_dict['proof_format']
        if type(nxt_dict.get('proof_steps')) is int:
            trace_entry['proof_steps'] = nxt_dict['proof_steps']
        if isinstance(nxt_dict.get('verdict'), str):
            trace_entry['verdict'] = nxt_dict['verdict']
        stage_traces.append(trace_entry)
        current = nxt_dict
    return {'final_output': current, 'stage_traces': stage_traces}


def run_emergent_capability(payload: Mapping[str, Any]) -> dict[str, Any]:
    """Execute the verified multi-peer pipeline fail-closed with contract guards."""
    return run_emergent_capability_with_trace(payload)['final_output']


__all__ = [
    'CAPABILITY_IDENTITY',
    'CAPABILITY_VERSION',
    'STAGES',
    'run_emergent_capability',
    'run_emergent_capability_with_trace',
]
