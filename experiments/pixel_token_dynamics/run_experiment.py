#!/usr/bin/env python3
"""PIX-002: cross-repository chromatic, relational and temporal visual experiment.

Run from the In-Formation-Space repository root. The workflow supplies pinned
Structural-Vision, V.I.P and FileVisor source trees; GSM-004/005 are imported
from this repository's existing implementation.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import sys
from collections import deque
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
GSM_PATH = ROOT / "experiments" / "vl-machine" / "gsm" / "address_attention"
VL64_ROOT = Path(os.environ.get("VL64_ROOT", "/tmp/VL-64")).resolve()
if not (VL64_ROOT / "experiments" / "byte_fabric" / "ground.py").is_file():
    raise RuntimeError("Pinned VL-64 checkout is required; set VL64_ROOT to its repository root")
for _path in (GSM_PATH, VL64_ROOT / "src", VL64_ROOT / "experiments" / "byte_fabric"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import geometry as gsm_geometry
import interaction as gsm_interaction
import ground as vl64_byte_ground

from filevisor.contracts import (
    ObservationReceipt as FileVisorReceipt,
    RangeObservation as FileVisorRangeObservation,
    digest as filevisor_digest,
    source_identity,
)
from structural_vision.contracts import (
    EpistemicStatus,
    GroundSpec,
    ObserverIntention,
    ObservationReceipt,
    RealizerSpec,
    RepresentationRef,
    ResourceVector,
    SourceRef,
    SourceScope,
)
from structural_vision.models import Observation, ObservationUnit, Provenance, Relationship
from structural_vision.quotient import FiniteObservationSystem, minimize_future_observer
from vip_gpm.adapters.sv_bridge import BoundedSVStreamObserver, certify_finite_quotient
from vip_gpm.morphogenesis import (
    WeakFormLocalRGAtlas,
    allen_cahn_morphogen_weights,
    build_certified_synthetic_dataset,
    resolve_sheaf_h1_cleavage,
)
from vip_gpm.observed_reality import KuramotoPLAM, compile_physarum_backbone
from vip_gpm.schemas import ObservationReceipt as VIPObservationReceipt

from scene import (
    FRAME_COUNT,
    GRID,
    HEIGHT,
    WIDTH,
    SceneFrame,
    aggregate_coarse,
    extract_corner_descriptors,
    extract_pair_descriptors,
    extract_patch_features,
    extract_phase_map,
    generate_scene,
    global_state_series,
)


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _stable_json_digest(value: Any) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _build_finite_scene_quotient():
    """Certify a four-class visual regime quotient from a 16-state action system."""
    states = tuple((phase, occlusion, light)
                   for phase in range(4) for occlusion in range(2) for light in range(2))
    actions = ("tick", "toggle_occlusion", "toggle_illumination")
    transitions = {}
    observations = {}
    for phase, occlusion, light in states:
        state = (phase, occlusion, light)
        transitions[(state, "tick")] = ((phase + 1) % 4, occlusion, light)
        transitions[(state, "toggle_occlusion")] = (phase, 1 - occlusion, light)
        transitions[(state, "toggle_illumination")] = (phase, occlusion, 1 - light)
        occlusion_label = "opaque" if occlusion == 0 else "revealed"
        light_label = "base" if light == 0 else "shifted"
        observations[state] = f"occlusion:{occlusion_label}|illumination:{light_label}"
    system = FiniteObservationSystem(states, actions, transitions, observations)
    quotient = minimize_future_observer(system)
    if not quotient.verify(system):
        raise RuntimeError("Structural-Vision future quotient failed independent replay")
    return system, quotient


def _build_intervention_witnesses() -> dict[str, Any]:
    """Use exact future-observation quotients to expose hidden state via interventions."""
    # Same present raster and present answer, but opposite latent velocities.
    twin_states = ("at4_negative", "at4_positive", "at3_negative", "at5_positive")
    twin_actions = ("tick",)
    twin_transitions = {
        ("at4_negative", "tick"): "at3_negative",
        ("at4_positive", "tick"): "at5_positive",
        ("at3_negative", "tick"): "at3_negative",
        ("at5_positive", "tick"): "at5_positive",
    }
    twin_observations = {
        "at4_negative": "target-at-x4",
        "at4_positive": "target-at-x4",
        "at3_negative": "target-at-x3",
        "at5_positive": "target-at-x5",
    }
    current_only = FiniteObservationSystem(
        ("at4_negative", "at4_positive"), (), {},
        {"at4_negative": "same-raster", "at4_positive": "same-raster"},
    )
    current_q = minimize_future_observer(current_only)
    temporal = FiniteObservationSystem(
        twin_states, twin_actions, twin_transitions, twin_observations
    )
    temporal_q = minimize_future_observer(temporal)
    velocity_word = temporal_q.distinguishing_word(
        temporal, "at4_negative", "at4_positive"
    )

    # Same opaque pixels, but one hidden world contains an object. A reveal
    # intervention distinguishes it; a passive screenshot cannot.
    occlusion_states = ("absent", "hidden", "visible")
    occlusion_actions = ("hold", "reveal")
    occlusion_transitions = {
        ("absent", "hold"): "absent",
        ("absent", "reveal"): "absent",
        ("hidden", "hold"): "hidden",
        ("hidden", "reveal"): "visible",
        ("visible", "hold"): "visible",
        ("visible", "reveal"): "visible",
    }
    occlusion_observations = {
        "absent": "opaque-frame",
        "hidden": "opaque-frame",
        "visible": "target-visible",
    }
    passive = FiniteObservationSystem(
        ("absent", "hidden"), (), {},
        {"absent": "opaque-frame", "hidden": "opaque-frame"},
    )
    passive_q = minimize_future_observer(passive)
    intervention = FiniteObservationSystem(
        occlusion_states, occlusion_actions,
        occlusion_transitions, occlusion_observations,
    )
    intervention_q = minimize_future_observer(intervention)
    reveal_word = intervention_q.distinguishing_word(
        intervention, "absent", "hidden"
    )
    return {
        "velocity_twins": {
            "same_current_raster": True,
            "current_only_quotient_classes": current_q.state_count,
            "future_quotient_classes": temporal_q.state_count,
            "distinguishing_action_word": list(velocity_word or ()),
            "interpretation": "A still frame does not identify velocity; one ticked frame separates the two hidden states.",
        },
        "opaque_target_twins": {
            "same_current_raster": True,
            "passive_quotient_classes": passive_q.state_count,
            "intervention_quotient_classes": intervention_q.state_count,
            "distinguishing_action_word": list(reveal_word or ()),
            "interpretation": "A passive opaque frame cannot establish whether the target is absent or hidden; an admitted reveal observation can.",
        },
    }


def _build_sv_observation(frame: SceneFrame, source: SourceRef, frame_features: np.ndarray,
                          feature_names: tuple[str, ...]) -> Observation:
    units: list[ObservationUnit] = []
    relationships: list[Relationship] = []
    for gy in range(GRID):
        for gx in range(GRID):
            idx = gy * GRID + gx
            unit_id = f"f{frame.index}:fine:{gx}:{gy}"
            units.append(ObservationUnit(
                id=unit_id,
                modality="visual",
                kind="rgba_patch",
                features={name: float(value) for name, value in zip(feature_names, frame_features[idx])},
                position={
                    "x": gx / GRID, "y": gy / GRID,
                    "width": 1.0 / GRID, "height": 1.0 / GRID,
                },
                provenance=Provenance(
                    source=source.source_id,
                    locator=f"frame={frame.index};patch={gx},{gy};pixels={gx*8}:{gx*8+7},{gy*8}:{gy*8+7}",
                ),
                metadata={"scale": "fine", "patch_size": 8, "channels": "RGBA8"},
            ))
    coarse_features = aggregate_coarse(frame_features)
    for cy in range(8):
        for cx in range(8):
            idx = cy * 8 + cx
            unit_id = f"f{frame.index}:coarse:{cx}:{cy}"
            units.append(ObservationUnit(
                id=unit_id,
                modality="visual",
                kind="rgba_region",
                features={name: float(value) for name, value in zip(feature_names, coarse_features[idx])},
                position={
                    "x": cx / 8, "y": cy / 8,
                    "width": 1.0 / 8, "height": 1.0 / 8,
                },
                provenance=Provenance(
                    source=source.source_id,
                    locator=f"frame={frame.index};coarse-region={cx},{cy}",
                ),
                metadata={"scale": "coarse", "fine_children": 4},
            ))
            parent = unit_id
            for dy in range(2):
                for dx in range(2):
                    child = f"f{frame.index}:fine:{2*cx+dx}:{2*cy+dy}"
                    relationships.append(Relationship(parent, child, "refines"))
    for gy in range(GRID):
        for gx in range(GRID):
            here = f"f{frame.index}:fine:{gx}:{gy}"
            if gx + 1 < GRID:
                relationships.append(Relationship(here, f"f{frame.index}:fine:{gx+1}:{gy}", "spatial-adjacent"))
            if gy + 1 < GRID:
                relationships.append(Relationship(here, f"f{frame.index}:fine:{gx}:{gy+1}", "spatial-adjacent"))
    return Observation(
        source_id=source.source_id,
        modality="visual-rgba",
        units=tuple(units),
        relationships=tuple(relationships),
        metadata={
            "frame_index": frame.index,
            "frame_digest": source.content_digest,
            "width": WIDTH,
            "height": HEIGHT,
            "sample_format": "uint8-rgba",
            "grid": [GRID, GRID],
            "coarse_grid": [8, 8],
            "phase_pattern": frame.phase_pattern,
        },
    )


def _make_contracts(frame: SceneFrame, ground: GroundSpec, movie_digest: str,
                    fv_receipt: FileVisorReceipt, features: np.ndarray,
                    feature_names: tuple[str, ...]) -> tuple[SourceRef, RepresentationRef, ObservationReceipt]:
    frame_bytes = frame.rgba.tobytes(order="C")
    source = SourceRef.from_bytes(
        frame_bytes,
        source_id=f"pixel-dynamics.synthetic-frame-{frame.index:02d}",
        revision=movie_digest,
        scope=SourceScope.SYNTHETIC_FIXTURE,
        locator={
            "frame_index": frame.index, "width": WIDTH, "height": HEIGHT,
            "channels": "RGBA", "row_order": "top-to-bottom",
        },
        provenance={
            "generator": "PIX-002 layered chromatic scene",
            "filevisor_receipt": fv_receipt.receipt_digest,
            "synthetic_ground_digest": ground.digest,
        },
    )
    feature_payload = {
        "schema": "pixel-dynamics.patch-features.v1",
        "names": list(feature_names),
        "shape": list(features.shape),
        "feature_sha256": _sha256(np.asarray(features, dtype="<f8").tobytes()),
        "fine_patch_count": 256,
        "coarse_patch_count": 64,
        "relationship_kinds": ["spatial-adjacent", "refines"],
    }
    representation = RepresentationRef.from_payload(
        "pixel-dynamics.multiscale-chromatic-patches", "0.2.0", feature_payload
    )
    intention = ObserverIntention(
        ground=ground.ref,
        subject=source,
        task="observe chromatic, textural, spatial and temporal structure in one rendered frame",
        observation={
            "operation": "rgba8.capture-and-multiscale-observe",
            "frame_index": frame.index,
            "channel_projection": ["red", "green", "blue", "alpha"],
            "scales": [8, 16],
        },
        coordinate_domain="frame-pixel-x-y",
        projection=("exact-rgba-samples", "fine-patches", "coarse-regions", "spatial-relations"),
        action_alphabet=("tick", "reveal-occluder", "shift-illumination"),
        horizon=1,
        budget=ResourceVector(
            memory_bytes=len(frame_bytes),
            bytes_read=len(frame_bytes),
            compute_ops=int(features.size),
            verification_ops=2,
        ),
    )
    realizer = RealizerSpec(
        realizer_id="pixel-dynamics.synthetic-rgba-observer",
        revision="0.2.0",
        capabilities=("rgba8.capture", "multiscale.patch.observe", "spatial.relationships"),
        numerical_semantics="exact-source-plus-derived-float-features",
        evidence_tier="deterministic-synthetic-fixture",
    )
    receipt = ObservationReceipt(
        source=source,
        representation=representation,
        ground=ground.ref,
        intention=intention,
        realizer=realizer,
        status=EpistemicStatus.EXACT,
        output_digest=_sha256(frame_bytes),
        evidence_scope="complete-synthetic-frame",
        witnesses=(fv_receipt.receipt_digest,),
        resources=ResourceVector(
            memory_bytes=len(frame_bytes),
            bytes_read=len(frame_bytes),
            compute_ops=int(features.size),
            verification_ops=2,
        ),
        metadata={
            "frame_index": frame.index,
            "filevisor_receipt_digest": fv_receipt.receipt_digest,
            "feature_digest": feature_payload["feature_sha256"],
        },
    )
    if not receipt.verify():
        raise RuntimeError("Structural-Vision receipt failed verification")
    return source, representation, receipt


def _filevisor_observations(frames: list[SceneFrame]) -> tuple[list[FileVisorReceipt], list[VIPObservationReceipt], bytes, str, str]:
    chunks = [frame.rgba.tobytes(order="C") for frame in frames]
    movie_bytes = b"".join(chunks)
    movie_digest = _sha256(movie_bytes)
    synthetic_url = "https://synthetic.invalid/pixel-dynamics/frames.rgba"
    source_id = source_identity(synthetic_url)
    revision_id = filevisor_digest(
        "filevisor.revision.v1",
        {"movie_sha256": movie_digest, "renderer": "pixel-dynamics-v0.2", "frame_count": len(frames)},
    )
    fv_receipts: list[FileVisorReceipt] = []
    vip_receipts: list[VIPObservationReceipt] = []
    offset = 0
    for i, chunk in enumerate(chunks):
        end = offset + len(chunk) - 1
        observation = FileVisorRangeObservation(
            source_id=source_id,
            revision_id=revision_id,
            start=offset,
            end=end,
            total_length=len(movie_bytes),
            data=chunk,
            bytes_transferred=len(chunk),
            response_status=206,
            scope="verified-range",
        )
        receipt = FileVisorReceipt.create(
            source_id=source_id,
            revision_id=revision_id,
            locator={"frame_index": i, "start": offset, "end": end},
            result_digest=observation.content_digest,
            epistemic_status="exact",
            evidence_scope="verified-range",
            resources={"bytes_read": len(chunk), "requests": 1, "memory_peak_estimate": len(chunk)},
            revision_strength="strong",
        )
        if not receipt.verify():
            raise RuntimeError("FileVisor range receipt failed verification")
        fv_receipts.append(receipt)
        vip_receipts.append(VIPObservationReceipt(
            source_url=synthetic_url,
            http_status=206,
            strong_etag=f'"sha256-{movie_digest}"',
            byte_start=offset,
            byte_end=end,
            total_bytes=len(movie_bytes),
            payload_sha256=_sha256(chunk),
            latency_us=1,
            stratum_id=i,
            observed_at_utc="2026-12-08T16:00:00Z",
        ))
        offset += len(chunk)
    return fv_receipts, vip_receipts, movie_bytes, movie_digest, revision_id


def _vip_spatial_operators(frame: SceneFrame, features: np.ndarray) -> dict[str, Any]:
    """Compose actual V.I.P Allen-Cahn, sheaf-H1, and Physarum operators."""
    coarse = aggregate_coarse(features)
    mean = coarse.mean(axis=0)
    scale = coarse.std(axis=0) + 1e-6
    standardized = (coarse - mean) / scale
    phase = extract_phase_map(frame.rgba).reshape(-1)

    neighbors, warped_distances = allen_cahn_morphogen_weights(
        standardized, np.sin(phase), k=8, steps=25
    )
    adjacency = np.zeros((64, 64), dtype=np.float64)
    for i, row in enumerate(neighbors):
        for j in row:
            weight = math.exp(-float(warped_distances[i, j]) ** 2 / 0.5)
            adjacency[i, j] = max(adjacency[i, j], weight)
            adjacency[j, i] = max(adjacency[j, i], weight)
    sheaf_weights, sheaf_info = resolve_sheaf_h1_cleavage(
        adjacency, standardized, w_min=1e-3
    )
    edge_lengths = np.where(adjacency > 0, warped_distances + 0.02, 0.0)
    chroma = coarse[:, 10]
    edge_energy = coarse[:, 15]
    anchors = sorted(set((
        0, 7, 56, 63,
        int(np.argmax(chroma)),
        int(np.argmax(edge_energy)),
        int(np.argmin(chroma)),
    )))
    backbone, conductance = compile_physarum_backbone(
        edge_lengths,
        anchors=anchors,
        edge_budget_frac=0.30,
        mu=2.2,
        steps=12,
        seed=2026,
    )

    def component_labels(graph: np.ndarray) -> np.ndarray:
        labels = np.full(graph.shape[0], -1, dtype=np.int32)
        component = 0
        for root in range(graph.shape[0]):
            if labels[root] >= 0:
                continue
            labels[root] = component
            queue = deque([root])
            while queue:
                node = queue.popleft()
                for nxt in np.flatnonzero(graph[node] > 0):
                    if labels[nxt] < 0:
                        labels[nxt] = component
                        queue.append(int(nxt))
            component += 1
        return labels

    components = component_labels(backbone.astype(np.float64))
    anchor_components = {int(components[a]) for a in anchors}
    return {
        "nodes": 64,
        "morphogen_knn": int(neighbors.shape[1]),
        "morphogen_distance_digest": _sha256(np.asarray(warped_distances, dtype="<f8").tobytes()),
        "sheaf_original_edges": int(np.count_nonzero(np.triu(adjacency, 1))),
        "sheaf_reweighted_edges": int(np.count_nonzero(np.triu(sheaf_weights, 1))),
        "sheaf_min_positive_weight": float(np.min(sheaf_weights[adjacency > 0])),
        "sheaf_diagnostics": sheaf_info,
        "physarum_edges": int(np.count_nonzero(np.triu(backbone, 1))),
        "physarum_edge_budget_fraction": 0.30,
        "physarum_components": int(len(set(components.tolist()))),
        "physarum_anchor_connected": len(anchor_components) == 1,
        "physarum_anchor_indices": anchors,
        "physarum_conductance_digest": _sha256(np.asarray(conductance, dtype="<f8").tobytes()),
    }


def _kuramoto_phase_memory(frames: list[SceneFrame]) -> dict[str, Any]:
    """Use the V.I.P sparse phase-memory operator on phase extracted from visible pixels."""
    template_indices = (0, 6, 12, 18)
    templates = np.stack([extract_phase_map(frames[index].rgba).reshape(-1)
                          for index in template_indices])
    target_index = 14
    target = extract_phase_map(frames[target_index].rgba).reshape(-1)
    memory = KuramotoPLAM(n_nodes=64, avg_degree=16, seed=44)
    load = memory.compile_templates(templates, strict_load_guard=True)

    rng = np.random.default_rng(440)
    mask = rng.random(64) < 0.42
    observed = target.copy()
    corrupted = mask & (rng.random(64) < 0.15)
    observed[corrupted] = rng.uniform(-math.pi, math.pi, size=int(corrupted.sum()))
    reconstructed = memory.reconstruct_bulk(
        observed, mask, gamma=0.35, dt=0.25, steps=50
    )
    overlaps = [
        float(abs(np.mean(np.exp(1j * (reconstructed - template)))))
        for template in templates
    ]
    selected = int(np.argmax(overlaps))
    target_template = 2
    return {
        "node_count": 64,
        "template_count": len(templates),
        "observed_fraction": float(mask.mean()),
        "corrupted_observed_count": int(corrupted.sum()),
        "load_ratio": float(load),
        "overlaps": overlaps,
        "selected_template": selected,
        "target_template": target_template,
        "correct_template": selected == target_template,
        "best_overlap": overlaps[selected],
    }


def _dynamic_atlas_and_certification(global_series: np.ndarray,
                                     vip_receipts: list[VIPObservationReceipt]) -> dict[str, Any]:
    atlas = WeakFormLocalRGAtlas(n_charts=8, bandwidth=0.85, ridge=0.08)
    train = global_series[:18]
    residual = atlas.fit_weakform([train], dt=1.0, sub_len=9)
    forecast = atlas.rk4_step(global_series[17], dt=1.0)
    forecast_rmse = float(np.sqrt(np.mean((forecast - global_series[18]) ** 2)))

    states = tuple((phase, occlusion, light)
                   for phase in range(4) for occlusion in range(2) for light in range(2))
    actions = ("tick", "toggle_occlusion", "toggle_illumination")
    transitions = {}
    observations = {}
    for phase, occlusion, light in states:
        state = (phase, occlusion, light)
        transitions[(state, "tick")] = ((phase + 1) % 4, occlusion, light)
        transitions[(state, "toggle_occlusion")] = (phase, 1 - occlusion, light)
        transitions[(state, "toggle_illumination")] = (phase, occlusion, 1 - light)
        observations[state] = (
            f"occlusion:{'opaque' if occlusion == 0 else 'revealed'}|"
            f"illumination:{'base' if light == 0 else 'shifted'}"
        )
    source = FiniteObservationSystem(states, actions, transitions, observations)
    quotient_cert, labels = certify_finite_quotient("pixel-dynamics-16-state-ground", source)
    valid = set(labels)

    def classify(x: np.ndarray, rhs: np.ndarray) -> str:
        # Both labels are derived from measured pixel descriptors: violet
        # material evidence in the occluder ROI and colour-chip deviation.
        occ = "opaque" if x[0] >= 0.26 else "revealed"
        light = "shifted" if x[1] >= 0.10 else "base"
        return f"occlusion:{occ}|illumination:{light}"

    def target_fn(x: np.ndarray) -> np.ndarray:
        return np.asarray([x[2], x[3], x[4], x[5], x[6], x[7]], dtype=np.float64)

    records, envelope = build_certified_synthetic_dataset(
        batch_id="pix002-dynamic-scene",
        anchors_s0=global_series,
        atlas=atlas,
        quotient_cert=quotient_cert,
        valid_quotient_labels=tuple(valid),
        classify_fn=classify,
        target_fn=target_fn,
        receipts=vip_receipts,
        n_records=96,
        anchor_fraction=0.25,
        horizon_steps=3,
        generation_epoch=1,
        seed=20261208,
    )
    certificate = envelope.to_certified_dict()
    return {
        "weakform_atlas": {
            "charts": len(atlas.centers),
            "training_frames": len(train),
            "relative_residual": float(residual),
            "heldout_one_step_rmse": forecast_rmse,
            "atlas_digest": atlas.digest(),
        },
        "observer_quotient": {
            "raw_states": quotient_cert.raw_state_count,
            "quotient_states": quotient_cert.quotient_state_count,
            "refinement_rounds": quotient_cert.refinement_rounds,
            "verified": quotient_cert.verified,
            "valid_labels": sorted(valid),
            "quotient_digest": quotient_cert.digest(),
        },
        "vip_synthetic_dataset": {
            "record_count": len(records),
            "rejected_samples": envelope.gate4_rejected_samples,
            "certificate": certificate,
            "record_merkle_roots": sorted(set(r.parent_merkle_root for r in records)),
            "all_records_gate4_exact": all(r.quotient_violation_dQ == 0 for r in records),
        },
    }


def _gsm_observation_learning(frame: SceneFrame) -> dict[str, Any]:
    """Apply existing GSM-004 exact geometry and GSM-005 active interaction learning."""
    corner_data = extract_corner_descriptors(frame.rgba)
    rng = np.random.default_rng(502)
    order = rng.permutation(256)
    train, validation, heldout = order[:128], order[128:192], order[192:]
    prior = gsm_geometry.GEOMS[0]
    grouping, coefficients, validation_error, prior_error, _elapsed = gsm_geometry.select(
        corner_data, train, validation, integer=True, prior=prior
    )
    admission, reconstructed = gsm_geometry.qualify(corner_data, grouping, coefficients)
    exact = bool(np.array_equal(reconstructed, corner_data))
    if admission["mode"] == "ground":
        replay = gsm_geometry.reconstruct(admission, gsm_geometry.digest(corner_data))
        exact = exact and np.array_equal(replay, corner_data)

    pair_data = extract_pair_descriptors(frame.rgba)
    pair_order = np.random.default_rng(505).permutation(256)
    pool, held_pair = pair_order[:192], pair_order[192:]
    initial = pool[:16]
    interaction_rows = {}
    for mode in ("active", "rank", "random"):
        edges, coeff, trace = gsm_interaction.learn(
            lambda index: pair_data[int(index)].copy(),
            pool,
            initial,
            48,
            mode,
            700 + ("active", "rank", "random").index(mode),
        )
        prediction = gsm_interaction.DESIGNS[edges][held_pair] @ coeff
        heldout_delta = prediction - pair_data[held_pair]
        heldout_mse = float(np.mean(heldout_delta ** 2))
        heldout_max_abs_error = float(np.max(np.abs(heldout_delta)))
        interaction_rows[mode] = {
            "selected_pair_interactions": [list(edge) for edge in edges],
            "heldout_mse": heldout_mse,
            "heldout_max_abs_error": heldout_max_abs_error,
            "heldout_within_1e_10": heldout_max_abs_error <= 1e-10,
            "exact_heldout": bool(np.array_equal(prediction, pair_data[held_pair])),
            "patch_reads": len(trace["observations"]),
            "initial_reads": len(initial),
            "adaptive_reads": len(trace["trace"]),
            "remaining_candidate_models": int(trace["remaining_candidates"]),
            "fit_error_on_acquired": float(trace["fit_error"]),
        }
    return {
        "gsm004_geometry": {
            "candidate_geometries": len(gsm_geometry.GEOMS),
            "true_grouping": [list(pair) for pair in gsm_geometry.GEOMS[27]],
            "selected_grouping": [list(pair) for pair in grouping],
            "validation_mse": float(validation_error),
            "prior_validation_mse": None if prior_error is None else float(prior_error),
            "admission_mode": admission["mode"],
            "compact_bytes": int(admission["bytes"]),
            "dense_bytes": int(corner_data.nbytes),
            "exact_full_source_reconstruction": exact,
            "override_count": int(admission.get("exceptions", 0)),
            "source_digest": admission["source"],
        },
        "gsm005_active_interaction_learning": interaction_rows,
    }


def _stream_novelty(global_series: np.ndarray) -> dict[str, Any]:
    stream = BoundedSVStreamObserver(
        "pix002-scene-regime",
        dimension=32,
        expected_noise_std=0.06,
        state_dim=8,
        cusum_threshold=12.0,
    )
    differences = np.diff(global_series, axis=0, prepend=global_series[:1])
    routes = []
    confirmed = []
    for i, residual in enumerate(differences):
        signal = stream.observe_residual(f"frame-{i:02d}", residual)
        routes.append(signal.sv_route.value)
        if signal.confirmed_novel:
            confirmed.append(i)
    return {
        "observations": len(routes),
        "routes": routes,
        "confirmed_novel_frames": confirmed,
        "first_occlusion_intervention_frame": 8,
        "lighting_intervention_frame": 12,
        "second_occlusion_intervention_frame": 16,
    }


def run() -> dict[str, Any]:
    frames, oracle = generate_scene(gsm_geometry, gsm_interaction)
    fv_receipts, vip_receipts, movie_bytes, movie_digest, revision_id = _filevisor_observations(frames)
    vl64_ground = vl64_byte_ground.ground_for_capture({
        "data": movie_bytes,
        "complete": True,
        "source": {"id": "pixel-dynamics.synthetic-movie", "revision": revision_id},
        "transport": {"kind": "synthetic-bounded-frame-stream", "range_receipts": len(fv_receipts)},
    }, hint="frames.rgba")

    ground = GroundSpec(
        ground_id="pixel-dynamics-layered-scene",
        revision="0.2.0",
        language="finite-layered-rgba-transition-system",
        state_space={
            "width": WIDTH,
            "height": HEIGHT,
            "frame_count": FRAME_COUNT,
            "sample_format": "uint8-rgba",
            "fine_grid": [GRID, GRID],
            "coarse_grid": [8, 8],
            "hidden_state_variables": ["target_position", "target_velocity", "occluder_alpha", "illumination_shift", "spectral_phase_pattern"],
            "observer_available_channels": ["red", "green", "blue", "alpha", "x", "y", "frame"],
        },
        transitions=("tick", "reveal_occluder", "shift_illumination", "camera_translate"),
        invariants=(
            "source-frame-bytes-are-immutable-and-content-addressed",
            "source-revision-and-capture-state-are-distinct",
            "derived-regions-retain-source-coordinate-coverage",
            "unknown-hidden-state-is-not-inferred-from-occluded-pixels",
        ),
        observers=("rgba-samples", "chromatic-patches", "spatial-graph", "temporal-phase", "action-conditioned-observation"),
        cost_model={"frame_bytes": int(HEIGHT * WIDTH * 4), "range_count": FRAME_COUNT, "fine_patch_count": GRID * GRID},
        evidence={"movie_sha256": movie_digest, "filevisor_revision_id": revision_id, "generator": "PIX-002-v0.2"},
    )

    # A middle frame provides a rich visual observation for the structural graph.
    observed_frame = frames[14]
    features, feature_names = extract_patch_features(observed_frame.rgba)
    frame_bytes = observed_frame.rgba.tobytes(order="C")
    synthetic_url = "https://synthetic.invalid/pixel-dynamics/frames.rgba"
    source_id = source_identity(synthetic_url)
    start = observed_frame.index * len(frame_bytes)
    fv_receipt = fv_receipts[observed_frame.index]
    source_ref, representation_ref, receipt = _make_contracts(
        observed_frame, ground, movie_digest, fv_receipt, features, feature_names
    )
    observation = _build_sv_observation(observed_frame, source_ref, features, feature_names)

    state_series = global_state_series(frames)
    blinded_frames = [
        SceneFrame(
            index=frame.index,
            rgba=frame.rgba,
            truth={"deliberately": "unavailable-to-observer"},
            phase_pattern=frame.phase_pattern,
        )
        for frame in frames
    ]
    pixel_only_measurement_invariant = bool(np.array_equal(
        state_series, global_state_series(blinded_frames)
    ))
    graph = _vip_spatial_operators(observed_frame, features)
    phase_memory = _kuramoto_phase_memory(frames)
    atlas_report = _dynamic_atlas_and_certification(state_series, vip_receipts)
    gsm_report = _gsm_observation_learning(frames[0])
    novelty = _stream_novelty(state_series)
    intervention = _build_intervention_witnesses()

    hidden_state = oracle["hidden_target_state"]
    absent_state = oracle["absent_target_state"]
    negative, positive = oracle["velocity_twins"]
    negative_next, positive_next = oracle["velocity_future"]
    hidden_revealed, absent_revealed = oracle["reveal_future"]
    hidden_absence_equal = np.array_equal(hidden_state.rgba, absent_state.rgba)
    revealed_future_different = not np.array_equal(hidden_revealed.rgba, absent_revealed.rgba)
    velocity_twins_equal = np.array_equal(negative.rgba, positive.rgba)
    velocity_future_different = not np.array_equal(negative_next.rgba, positive_next.rgba)
    frame_channels = {
        "mean_rgb": [float(v) for v in observed_frame.rgba[..., :3].mean(axis=(0, 1))],
        "channel_std": [float(v) for v in observed_frame.rgba[..., :3].std(axis=(0, 1))],
        "alpha_unique_values": [int(v) for v in np.unique(observed_frame.rgba[..., 3])],
        "mean_chroma": float(np.mean(
            observed_frame.rgba[..., :3].max(axis=2).astype(float)
            - observed_frame.rgba[..., :3].min(axis=2).astype(float)
        )),
    }

    return {
        "schema": "ifs.pixel-token-dynamics.v0.2",
        "experiment": "PIX-002 — Chromatic, relational and intervention-aware visual Grounds",
        "deterministic": True,
        "pinned_repositories": {
            "In-Formation-Space": "b623215fab2bf624f6cfaf0cc1dc7ae0830de527",
            "Structural-Vision": "bbf236e870e2a857082f276fd79ff1966aa3c65a",
            "V.I.P": "797a56f83a38387efb5417b2e99b53aaf7554e5a",
            "FileVisor": "27064b36f96ab363adb40b50ba02d324a0febfb7",
            "VL-64": "e3242bcf5cb51bd54b3b195f4b2148128169380d",
        },
        "vl64_byte_ground": {
            "kind": vl64_ground["view"]["kind"],
            "view_scope": vl64_ground["view"]["view_scope"],
            "ground_digest": vl64_ground["ground_digest"],
            "observation_digest": vl64_ground["observation"]["observation_digest"],
            "captured_bytes": vl64_ground["observation"]["captured_bytes"],
            "digest_scope": vl64_ground["observation"]["digest_scope"],
        },
        "ground": {
            "digest": ground.digest,
            "revision": ground.revision,
            "movie_sha256": movie_digest,
            "total_bytes": len(movie_bytes),
            "frame_count": len(frames),
            "range_receipts": len(fv_receipts),
            "all_filevisor_receipts_verified": all(r.verify() for r in fv_receipts),
            "structural_vision_source_digest": source_ref.content_digest,
            "structural_vision_representation_digest": representation_ref.content_digest,
            "structural_vision_receipt_digest": receipt.receipt_digest,
            "structural_vision_receipt_verified": receipt.verify(),
            "observation_units": len(observation.units),
            "observation_relationships": len(observation.relationships),
            "frame_resources": receipt.resources.to_dict(),
        },
        "visual_world": {
            "width": WIDTH,
            "height": HEIGHT,
            "sample_format": "RGBA8",
            "fine_patch_grid": [GRID, GRID],
            "coarse_patch_grid": [8, 8],
            "phase_pattern_sequence": [frame.phase_pattern for frame in frames],
            "colour_evidence": frame_channels,
            "occlusion_interventions": [8, 16],
            "illumination_intervention": 12,
        },
        "gsm": gsm_report,
        "vip": {
            "spatial_operators": graph,
            "kuramoto_phase_memory": phase_memory,
            "temporal_atlas_and_certification": atlas_report,
            "online_stream_novelty": novelty,
        },
        "intention_sufficiency": {
            "temporal_state_uses_rgba_only": pixel_only_measurement_invariant,
            "same_raster_different_velocity": velocity_twins_equal,
            "tick_produces_different_future_rasters": velocity_future_different,
            "same_raster_hidden_target_vs_absent": hidden_absence_equal,
            "reveal_produces_different_future_rasters": revealed_future_different,
            "future_observation_witnesses": intervention,
        },
    }


def main() -> None:
    result = run()
    output = Path(__file__).with_name("results.json")
    output.write_text(json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
