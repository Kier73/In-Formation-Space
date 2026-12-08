"""Chromatic, layered and dynamic synthetic visual Ground for PIX-002.

The rendered RGBA frames are the observation surface. The scene state, masks,
and latent operators are retained separately as a verification oracle.
"""
from __future__ import annotations

from dataclasses import dataclass
import math

import numpy as np

HEIGHT = 128
WIDTH = 128
PATCH = 8
GRID = 16
COARSE_GRID = 8
FRAME_COUNT = 24


@dataclass(frozen=True)
class SceneFrame:
    index: int
    rgba: np.ndarray
    truth: dict
    phase_pattern: int


def hsv_to_rgb(h: np.ndarray, s: np.ndarray, v: np.ndarray) -> np.ndarray:
    """Vectorized HSV to RGB; hue wraps around the unit circle."""
    h = np.mod(h, 1.0) * 6.0
    i = np.floor(h).astype(np.int32)
    f = h - np.floor(h)
    p, q, t = v * (1.0 - s), v * (1.0 - f * s), v * (1.0 - (1.0 - f) * s)
    i %= 6
    out = np.empty((*h.shape, 3), dtype=np.float64)
    choices = (
        (v, t, p), (q, v, p), (p, v, t),
        (p, q, v), (t, p, v), (v, p, q),
    )
    for k, values in enumerate(choices):
        mask = i == k
        for c in range(3):
            out[..., c][mask] = values[c][mask]
    return out


def rgb_to_hue(rgb: np.ndarray) -> np.ndarray:
    """Return hue radians for RGB values with arbitrary leading dimensions."""
    x = np.asarray(rgb, dtype=np.float64)[..., :3] / 255.0
    r, g, b = x[..., 0], x[..., 1], x[..., 2]
    hi, lo = np.max(x, axis=-1), np.min(x, axis=-1)
    delta = hi - lo
    hue = np.zeros_like(hi)
    red = (hi == r) & (delta > 1e-12)
    green = (hi == g) & (delta > 1e-12)
    blue = (hi == b) & (delta > 1e-12)
    hue[red] = np.mod((g[red] - b[red]) / delta[red], 6.0)
    hue[green] = (b[green] - r[green]) / delta[green] + 2.0
    hue[blue] = (r[blue] - g[blue]) / delta[blue] + 4.0
    return hue * (math.pi / 3.0)


def _phase_pattern(mode: int, x: np.ndarray, y: np.ndarray, offset: float = 0.0) -> np.ndarray:
    """Four visibly distinct phase geometries: horizontal, vertical, diagonal, spiral."""
    nx = (x + 0.5) / COARSE_GRID
    ny = (y + 0.5) / COARSE_GRID
    if mode == 0:
        phase = 2 * math.pi * (nx + 0.12 * np.sin(2 * math.pi * ny))
    elif mode == 1:
        phase = 2 * math.pi * (ny + 0.12 * np.sin(2 * math.pi * nx))
    elif mode == 2:
        phase = 2 * math.pi * (nx + ny + 0.12 * np.sin(2 * math.pi * nx * ny))
    elif mode == 3:
        phase = np.arctan2(ny - 0.5, nx - 0.5) + 0.45 * np.sin(3 * np.arctan2(ny - 0.5, nx - 0.5))
    else:
        raise ValueError("phase mode must be in [0, 3]")
    return np.angle(np.exp(1j * (phase + offset)))


def _blend(rgb: np.ndarray, mask: np.ndarray, color: tuple[float, float, float], alpha: float) -> None:
    """In-place alpha composition on an RGB float canvas."""
    if not 0.0 <= alpha <= 1.0:
        raise ValueError("alpha must be in [0, 1]")
    if not np.any(mask) or alpha == 0:
        return
    rgb[mask] = (1.0 - alpha) * rgb[mask] + alpha * np.asarray(color, dtype=np.float64)


def generate_scene(gsm_geometry, gsm_interaction) -> tuple[list[SceneFrame], dict]:
    """Generate 24 128×128 RGBA frames and their declared synthetic source Ground."""
    rng = np.random.default_rng(20261208)

    # GSM-004 address geometry: 256 visible patch-addressed RGBA corner samples.
    true_geometry = gsm_geometry.GEOMS[27]
    geom_design = gsm_geometry.DESIGNS[true_geometry]
    geom_coefficients = rng.integers(-4, 5, size=(geom_design.shape[1], 16))
    geom_values = 128 + geom_design @ geom_coefficients
    geom_values = np.clip(np.rint(geom_values), 24, 231).astype(np.uint8)

    # GSM-005 pair-interaction field: visible interior RGBA samples carry a
    # different, pairwise-factorized relation over the same 256 patch addresses.
    true_edge = ((0, 2),)
    pair_design = gsm_interaction.DESIGNS[true_edge]
    pair_coefficients = rng.integers(-3, 4, size=(pair_design.shape[1], 8))
    pair_values = 128 + pair_design @ pair_coefficients
    pair_values = np.clip(np.rint(pair_values), 24, 231).astype(np.uint8)

    yy, xx = np.mgrid[0:HEIGHT, 0:WIDTH]
    frames: list[SceneFrame] = []

    def render(
        index: int,
        *,
        phase_override: int | None = None,
        target_position: tuple[float, float] | None = None,
        target_velocity: tuple[float, float] = (1.0, 0.0),
        target_present: bool = True,
        full_occlusion: bool = False,
        reveal_occluder: bool = False,
    ) -> SceneFrame:
        phase_mode = ((index // 6) % 4) if phase_override is None else phase_override
        phase_offset = 2 * math.pi * ((index % 6) / 6.0)
        coarse_y = yy // 16
        coarse_x = xx // 16
        phase_grid = _phase_pattern(
            phase_mode, np.arange(COARSE_GRID)[None, :],
            np.arange(COARSE_GRID)[:, None], phase_offset,
        )
        phase_field = phase_grid[coarse_y, coarse_x]
        micro = 0.10 * np.sin(xx / 9.0 + yy / 17.0) + 0.06 * np.cos(yy / 6.0 - xx / 13.0)
        hue = np.mod((phase_field + micro) / (2.0 * math.pi), 1.0)
        saturation = np.clip(0.72 + 0.12 * np.sin(xx / 11.0), 0.0, 1.0)
        value = np.clip(0.34 + 0.13 * np.cos(yy / 14.0) + 0.05 * np.sin((xx + yy) / 7.0), 0.0, 1.0)
        rgb = hsv_to_rgb(hue, saturation, value) * 255.0

        # A structured chromatic background with crossing frequencies and an
        # irregular but deterministic stipple; this is not a monochrome scene.
        checker = ((xx // 5 + yy // 7) % 2).astype(np.float64)
        wave = np.sin((xx * 0.7 + yy * 0.3) / 3.4)
        rgb[..., 0] += 11.0 * (checker - 0.5) + 5.0 * wave
        rgb[..., 1] += 9.0 * (0.5 - checker) + 7.0 * np.cos(yy / 5.0)
        rgb[..., 2] += 10.0 * np.sin(xx / 4.0) + 6.0 * (checker - 0.5)

        # Coral rotating lozenge / object A.
        angle = 0.11 * index
        ax, ay = 29.0 + 3.0 * math.sin(index * 0.17), 34.0 + 2.0 * math.cos(index * 0.13)
        dx, dy = xx - ax, yy - ay
        u = dx * math.cos(angle) + dy * math.sin(angle)
        v = -dx * math.sin(angle) + dy * math.cos(angle)
        diamond = (np.abs(u) / 13.0 + np.abs(v) / 7.0) <= 1.0
        _blend(rgb, diamond, (245.0, 68.0, 54.0), 0.94)
        diamond_texture = diamond & (((xx + 2 * yy + index) % 5) == 0)
        _blend(rgb, diamond_texture, (255.0, 214.0, 74.0), 0.80)

        # Cyan moving orb / object B, rendered before the foreground occluder.
        if target_position is None:
            target_x = 67.0 + 25.0 * math.sin(index * 0.22)
            target_y = 63.0 + 19.0 * math.sin(index * 0.17 + 1.0)
        else:
            target_x, target_y = target_position
        distance = np.sqrt((xx - target_x) ** 2 + (yy - target_y) ** 2)
        orb = distance <= 8.0
        halo = (distance > 8.0) & (distance <= 12.0)
        if target_present:
            _blend(rgb, halo, (27.0, 217.0, 245.0), 0.28)
            _blend(rgb, orb, (27.0, 233.0, 220.0), 0.98)
            stripe = orb & (((np.floor((xx + yy) / 3.0).astype(int) + index) % 4) == 0)
            _blend(rgb, stripe, (247.0, 248.0, 116.0), 0.90)

        # Moving gold arc and green triangular landmark are independent cues.
        ring_x, ring_y = 98.0 + 5.0 * math.cos(index * 0.1), 30.0 + 4.0 * math.sin(index * 0.14)
        ring_dist = np.sqrt((xx - ring_x) ** 2 + (yy - ring_y) ** 2)
        ring = (np.abs(ring_dist - 11.0) <= 1.35)
        _blend(rgb, ring, (255.0, 193.0, 32.0), 0.90)
        tri = (xx > 91) & (xx < 113) & (yy > 88) & (yy < 112) & ((yy - 88) < 1.25 * (xx - 91))
        _blend(rgb, tri, (79.0, 222.0, 111.0), 0.86)

        # Foreground violet occluder with patterned, semi-transparent material.
        occ_alpha = 0.90 if index < 8 else (0.52 if index < 16 else 0.16)
        occ_mask = (xx >= 51) & (xx <= 84) & (yy >= 42) & (yy <= 88)
        if full_occlusion:
            occ_alpha = 1.0
            occ_mask = (np.abs(xx - target_x) <= 14) & (np.abs(yy - target_y) <= 14)
        if reveal_occluder:
            occ_alpha = 0.0
        occ_color = np.stack((
            79.0 + 18.0 * np.sin(yy / 4.0),
            42.0 + 9.0 * np.cos(xx / 5.0),
            174.0 + 30.0 * np.sin((xx + yy) / 8.0),
        ), axis=-1)
        if occ_alpha > 0:
            rgb[occ_mask] = (1.0 - occ_alpha) * rgb[occ_mask] + occ_alpha * occ_color[occ_mask]

        # An image-visible colour calibration chip is rendered as part of the
        # scene. The later global channel transform affects it too, so observers
        # can estimate illumination from pixels rather than renderer metadata.
        calibration_mask = (xx >= 112) & (xx < 127) & (yy >= 112) & (yy < 127)
        _blend(rgb, calibration_mask, (240.0, 70.0, 130.0), 0.94)

        # A lighting / colour-temperature intervention; geometry and texture stay.
        light_shift = 1.0 if index >= 12 else 0.0
        if light_shift:
            shifted = rgb[..., [1, 2, 0]] * 0.22 + rgb * 0.78
            rgb = shifted

        rgba = np.empty((HEIGHT, WIDTH, 4), dtype=np.uint8)
        rgba[..., :3] = np.clip(np.rint(rgb), 0, 255).astype(np.uint8)
        rgba[..., 3] = 255

        # Visible, addressed chromatic sample marks. Four corners form a 16-value
        # RGBA token for GSM-004; two interior marks form an 8-value GSM-005 token;
        # a separate hue sample records the temporal phase field.
        corner_offsets = ((0, 0), (0, 7), (7, 0), (7, 7))
        pair_offsets = ((3, 3), (4, 4))
        for gy in range(GRID):
            for gx in range(GRID):
                patch_id = gy * GRID + gx
                y0, x0 = gy * PATCH, gx * PATCH
                for sample, (dy0, dx0) in enumerate(corner_offsets):
                    rgba[y0 + dy0, x0 + dx0] = geom_values[patch_id, sample * 4:(sample + 1) * 4]
                for sample, (dy0, dx0) in enumerate(pair_offsets):
                    rgba[y0 + dy0, x0 + dx0] = pair_values[patch_id, sample * 4:(sample + 1) * 4]
                phase = phase_grid[gy // 2, gx // 2]
                rgba[y0 + 2, x0 + 5, :3] = np.clip(
                    np.rint(hsv_to_rgb(
                        np.asarray([[phase / (2.0 * math.pi) % 1.0]]),
                        np.asarray([[0.94]]), np.asarray([[0.98]])
                    )[0, 0] * 255.0), 0, 255
                ).astype(np.uint8)
                rgba[y0 + 2, x0 + 5, 3] = 255

        # The mask and depth information stay in the hidden source Ground; they
        # are verification witnesses, not observations supplied to the operators.
        target_mask = distance <= 8.0 if target_present else np.zeros_like(distance, dtype=bool)
        hidden_fraction = (
            float(np.sum(target_mask & occ_mask) / max(1, np.sum(target_mask)))
            if target_present else 0.0
        )
        visible_fraction = (
            float(np.sum(target_mask & ~occ_mask) / max(1, np.sum(target_mask)))
            * (1.0 - occ_alpha) if target_present else 0.0
        )
        truth = {
            "target_x": float(target_x),
            "target_y": float(target_y),
            "target_velocity_x": float(target_velocity[0]),
            "target_velocity_y": float(target_velocity[1]),
            "target_present": bool(target_present),
            "occluder_alpha": float(occ_alpha),
            "occluded_area_fraction": hidden_fraction,
            "visible_fraction_proxy": visible_fraction,
            "illumination_shift": light_shift,
            "phase_pattern": int(phase_mode),
            "phase_offset": float(phase_offset),
        }
        return SceneFrame(index=index, rgba=rgba, truth=truth, phase_pattern=phase_mode)

    for t in range(FRAME_COUNT):
        frames.append(render(t))

    hidden_index = 7
    hidden_state = render(
        hidden_index, target_present=True, full_occlusion=True,
        target_position=(66.0, 64.0),
    )
    absent_state = render(
        hidden_index, target_present=False, full_occlusion=True,
        target_position=(66.0, 64.0),
    )
    twin_position = (66.0, 64.0)
    twin_negative = render(
        10, target_position=twin_position, target_velocity=(-1.0, 0.0)
    )
    twin_positive = render(
        10, target_position=twin_position, target_velocity=(1.0, 0.0)
    )
    twin_negative_next = render(
        11, target_position=(65.0, 64.0), target_velocity=(-1.0, 0.0)
    )
    twin_positive_next = render(
        11, target_position=(67.0, 64.0), target_velocity=(1.0, 0.0)
    )
    hidden_revealed = render(
        hidden_index + 1, target_present=True, reveal_occluder=True,
        target_position=(66.0, 64.0),
    )
    absent_revealed = render(
        hidden_index + 1, target_present=False, reveal_occluder=True,
        target_position=(66.0, 64.0),
    )

    oracle = {
        "geometry": {
            "true_grouping": [list(pair) for pair in true_geometry],
            "feature_coefficients": geom_coefficients.tolist(),
            "values": geom_values,
        },
        "interaction": {
            "true_edges": [list(pair) for pair in true_edge],
            "feature_coefficients": pair_coefficients.tolist(),
            "values": pair_values,
        },
        "hidden_target_state": hidden_state,
        "absent_target_state": absent_state,
        "velocity_twins": (twin_negative, twin_positive),
        "velocity_future": (twin_negative_next, twin_positive_next),
        "reveal_future": (hidden_revealed, absent_revealed),
    }
    return frames, oracle


def extract_corner_descriptors(rgba: np.ndarray) -> np.ndarray:
    """Read the exact four-corner RGBA samples per 8×8 visual patch."""
    result = np.empty((GRID * GRID, 16), dtype=np.float64)
    offsets = ((0, 0), (0, 7), (7, 0), (7, 7))
    for gy in range(GRID):
        for gx in range(GRID):
            i = gy * GRID + gx
            y0, x0 = gy * PATCH, gx * PATCH
            result[i] = np.concatenate([rgba[y0 + dy, x0 + dx] for dy, dx in offsets])
    return result


def extract_pair_descriptors(rgba: np.ndarray) -> np.ndarray:
    """Read the two exact interior RGBA samples per patch."""
    result = np.empty((GRID * GRID, 8), dtype=np.float64)
    offsets = ((3, 3), (4, 4))
    for gy in range(GRID):
        for gx in range(GRID):
            i = gy * GRID + gx
            y0, x0 = gy * PATCH, gx * PATCH
            result[i] = np.concatenate([rgba[y0 + dy, x0 + dx] for dy, dx in offsets])
    return result


def extract_phase_map(rgba: np.ndarray) -> np.ndarray:
    """Recover the 8×8 phase field from visible hue samples in the RGBA frame."""
    fine = np.empty((GRID, GRID), dtype=np.float64)
    for gy in range(GRID):
        for gx in range(GRID):
            fine[gy, gx] = rgb_to_hue(rgba[gy * PATCH + 2, gx * PATCH + 5, :3])
    coarse = np.empty((COARSE_GRID, COARSE_GRID), dtype=np.float64)
    for cy in range(COARSE_GRID):
        for cx in range(COARSE_GRID):
            block = fine[cy * 2:cy * 2 + 2, cx * 2:cx * 2 + 2]
            coarse[cy, cx] = np.angle(np.mean(np.exp(1j * block)))
    return coarse


def extract_patch_features(rgba: np.ndarray) -> tuple[np.ndarray, tuple[str, ...]]:
    """Build a full-colour, texture, edge, alpha and phase descriptor per patch."""
    names = (
        "rgb_mean_r", "rgb_mean_g", "rgb_mean_b",
        "rgb_std_r", "rgb_std_g", "rgb_std_b",
        "rgb_cov_rg", "rgb_cov_rb", "rgb_cov_gb",
        "alpha_mean", "chroma_mean", "hue_sin", "hue_cos",
        "edge_x", "edge_y", "edge_energy", "edge_orientation_sin",
        "edge_orientation_cos", "colour_entropy", "texture_std",
        "phase_sin", "phase_cos", "alpha_std",
    )
    output = np.zeros((GRID * GRID, len(names)), dtype=np.float64)
    phase = extract_phase_map(rgba)
    for gy in range(GRID):
        for gx in range(GRID):
            i = gy * GRID + gx
            tile = rgba[gy * PATCH:(gy + 1) * PATCH, gx * PATCH:(gx + 1) * PATCH]
            rgb = tile[..., :3].astype(np.float64) / 255.0
            alpha = tile[..., 3].astype(np.float64) / 255.0
            flat = rgb.reshape(-1, 3)
            mean = flat.mean(axis=0)
            std = flat.std(axis=0)
            cov = np.cov(flat, rowvar=False, bias=True)
            chroma = flat.max(axis=1) - flat.min(axis=1)
            hue = rgb_to_hue(tile[..., :3]).reshape(-1)
            hue_sin = float(np.mean(np.sin(hue)))
            hue_cos = float(np.mean(np.cos(hue)))
            luminance = 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]
            gy_grad, gx_grad = np.gradient(luminance)
            edge_x = float(np.mean(np.abs(gx_grad)))
            edge_y = float(np.mean(np.abs(gy_grad)))
            edge_energy = math.sqrt(edge_x * edge_x + edge_y * edge_y)
            orientation = math.atan2(edge_y, edge_x)
            quantized = np.floor(flat * 4).astype(np.int32).clip(0, 3)
            codes = quantized[:, 0] * 16 + quantized[:, 1] * 4 + quantized[:, 2]
            counts = np.bincount(codes, minlength=64)
            probabilities = counts[counts > 0] / counts.sum()
            entropy = float(-np.sum(probabilities * np.log2(probabilities)))
            row = np.concatenate((
                mean, std,
                np.asarray([cov[0, 1], cov[0, 2], cov[1, 2]]),
                np.asarray([
                    float(alpha.mean()), float(chroma.mean()), hue_sin, hue_cos,
                    edge_x, edge_y, edge_energy, math.sin(2 * orientation),
                    math.cos(2 * orientation), entropy,
                    float(luminance.std()), math.sin(phase[gy // 2, gx // 2]),
                    math.cos(phase[gy // 2, gx // 2]), float(alpha.std()),
                ]),
            ))
            output[i] = row
    return output, names


def aggregate_coarse(features: np.ndarray) -> np.ndarray:
    """Aggregate 2×2 fine patches into a 8×8 relational-node field."""
    if features.shape[0] != GRID * GRID:
        raise ValueError("expected exactly 256 fine patch feature vectors")
    out = np.empty((COARSE_GRID * COARSE_GRID, features.shape[1]), dtype=np.float64)
    for y in range(COARSE_GRID):
        for x in range(COARSE_GRID):
            indices = (2*y)*GRID + 2*x, (2*y)*GRID + 2*x + 1, (2*y+1)*GRID + 2*x, (2*y+1)*GRID + 2*x + 1
            rows = features[list(indices)]
            out[y * COARSE_GRID + x] = rows.mean(axis=0)
    return out


def global_state_series(frames: list[SceneFrame]) -> np.ndarray:
    """Extract an 8D temporal descriptor from RGBA pixels only; never read hidden scene state."""
    rows = []
    for frame in frames:
        rgba = frame.rgba
        rgb = rgba[..., :3].astype(np.float64) / 255.0
        phase = extract_phase_map(rgba)
        mean_hue = np.angle(np.mean(np.exp(1j * phase)))

        # Estimate occluder strength from its visible image region. The purple
        # material has a blue-red excess; opacity scales that excess against
        # whatever scene content lies behind it.
        occ_roi = rgb[42:89, 51:85]
        occlusion_signal = float(np.median(
            np.clip(occ_roi[..., 2] - occ_roi[..., 0], 0.0, 1.0)
        ))

        # Estimate illumination from the rendered calibration chip. The chip
        # is itself part of the RGBA frame and is transformed by the lighting
        # intervention; no truth label or frame metadata is consulted.
        chip = rgba[112:127, 112:127, :3].astype(np.float64).reshape(-1, 3)
        chip_median = np.median(chip, axis=0)
        base_chip = np.asarray([235.0, 78.0, 134.0], dtype=np.float64)
        illumination_signal = float(np.linalg.norm(chip_median - base_chip) / 255.0)

        # Locate the cyan target only where its colour is actually visible.
        red, green, blue = rgb[..., 0], rgb[..., 1], rgb[..., 2]
        cyan = (green > 0.62) & (blue > 0.56) & (red < 0.34) & (np.abs(green - blue) < 0.24)
        target_count = int(np.count_nonzero(cyan))
        if target_count:
            target_y, target_x = np.nonzero(cyan)
            target_x_norm = float(np.mean(target_x) / max(1, WIDTH - 1))
            target_y_norm = float(np.mean(target_y) / max(1, HEIGHT - 1))
        else:
            # -1 is an explicit unobserved centroid sentinel, not a claim
            # that the hidden target is absent.
            target_x_norm = -1.0
            target_y_norm = -1.0
        visible_target_fraction = float(target_count / (HEIGHT * WIDTH))

        luminance = 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]
        edge_y, edge_x = np.gradient(luminance)
        edge_energy = float(np.mean(np.sqrt(edge_x**2 + edge_y**2)))
        rows.append([
            occlusion_signal,
            illumination_signal,
            target_x_norm,
            target_y_norm,
            visible_target_fraction,
            math.sin(mean_hue),
            math.cos(mean_hue),
            edge_energy,
        ])
    return np.asarray(rows, dtype=np.float64)
