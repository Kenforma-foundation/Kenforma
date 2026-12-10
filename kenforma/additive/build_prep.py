"""
kenforma.additive.build_prep
============================
Additive manufacturing (FDM / SLA / SLS / DMLS) build-prep engine:
overhang triangle & support volume analysis, exact Z-plane triangle
layer slicing, and build mass / time / cost estimation.

Pure Python + NumPy — zero OCC, PyQt6, or OpenGL imports.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Sequence

import numpy as np
import pint

from kenforma.units import mm


def _require_length_mm(val, name: str) -> float:
    if not isinstance(val, pint.Quantity):
        raise TypeError(
            f'{name} requires a Pint length Quantity (e.g. 0.2 * mm), '
            f'got {type(val).__name__}.'
        )
    try:
        mag = float(val.to(mm).magnitude)
    except pint.DimensionalityError as exc:
        raise TypeError(f'{name} requires a length Quantity, got {val.dimensionality}.') from exc
    if not math.isfinite(mag) or mag <= 0.0:
        raise ValueError(f'{name} must be finite and > 0, got {val!r}.')
    return mag


def _unit_dir3(vec: Sequence[float], name: str) -> np.ndarray:
    arr = np.asarray(vec, dtype=float)
    if arr.shape != (3,) or not np.all(np.isfinite(arr)):
        raise ValueError(f'{name} must be a finite 3-vector.')
    norm = float(np.linalg.norm(arr))
    if norm <= 1e-12:
        raise ValueError(f'{name} must be non-zero.')
    return arr / norm


def _validate_mesh(
    vertices: Sequence[Sequence[float]] | np.ndarray,
    triangles: Sequence[Sequence[int]] | np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    verts = np.asarray(vertices, dtype=float)
    tris = np.asarray(triangles, dtype=int)
    if verts.ndim != 2 or verts.shape[1] != 3 or verts.shape[0] < 3:
        raise ValueError('vertices must have shape (V, 3) with V >= 3.')
    if not np.all(np.isfinite(verts)):
        raise ValueError('vertices must contain finite coordinates.')
    if tris.ndim != 2 or tris.shape[1] != 3 or tris.shape[0] < 1:
        raise ValueError('triangles must have shape (F, 3) with F >= 1.')
    if int(tris.min()) < 0 or int(tris.max()) >= verts.shape[0]:
        raise ValueError('triangle indices out of range.')
    return verts, tris


def _build_frame(b: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    ref = np.array([1.0, 0.0, 0.0]) if abs(b[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
    u = np.cross(b, ref)
    u /= max(float(np.linalg.norm(u)), 1e-12)
    v = np.cross(b, u)
    v /= max(float(np.linalg.norm(v)), 1e-12)
    return u, v, b


@dataclass(frozen=True)
class AMProcessProfile:
    """Additive manufacturing process parameters."""

    name: str
    layer_height_mm: float
    max_overhang_deg: float
    volumetric_rate_cm3_hr: float
    density_g_cm3: float
    cost_usd_per_kg: float
    support_density_ratio: float
    requires_supports: bool = True

    def __post_init__(self) -> None:
        if self.layer_height_mm <= 0.0 or not math.isfinite(self.layer_height_mm):
            raise ValueError('layer_height_mm must be > 0.')
        if not (0.0 <= self.max_overhang_deg <= 90.0):
            raise ValueError('max_overhang_deg must be in [0, 90].')
        if self.volumetric_rate_cm3_hr <= 0.0 or self.density_g_cm3 <= 0.0:
            raise ValueError('volumetric_rate_cm3_hr and density_g_cm3 must be > 0.')
        if self.cost_usd_per_kg < 0.0 or not (0.0 <= self.support_density_ratio <= 1.0):
            raise ValueError('Invalid cost_usd_per_kg or support_density_ratio.')

    @classmethod
    def preset(cls, key: str) -> 'AMProcessProfile':
        k = str(key).lower().strip()
        if k not in AM_PROCESS_PRESETS:
            raise KeyError(
                f'Unknown AM process preset {key!r}; expected one of {sorted(AM_PROCESS_PRESETS)}.'
            )
        return AM_PROCESS_PRESETS[k]


AM_PROCESS_PRESETS: dict[str, AMProcessProfile] = {
    'fdm_pla': AMProcessProfile('fdm_pla', 0.20, 45.0, 25.0, 1.24, 25.0, 0.20, True),
    'sla_resin': AMProcessProfile('sla_resin', 0.05, 35.0, 18.0, 1.18, 95.0, 0.15, True),
    'sls_pa12': AMProcessProfile('sls_pa12', 0.10, 90.0, 40.0, 1.01, 110.0, 0.0, False),
    'dmls_ti64': AMProcessProfile('dmls_ti64', 0.03, 45.0, 12.0, 4.43, 450.0, 0.35, True),
}


@dataclass(frozen=True)
class OverhangAnalysisResult:
    """Overhang triangle classification and support column volume estimate."""

    overhang_triangle_indices: tuple[int, ...]
    total_triangles: int
    overhang_area_mm2: float
    support_volume_mm3: float
    max_overhang_deg: float
    build_direction: tuple[float, float, float]

    def to_dict(self) -> dict:
        return {
            'overhang_triangle_count': len(self.overhang_triangle_indices),
            'total_triangles': self.total_triangles,
            'overhang_area_mm2': self.overhang_area_mm2,
            'support_volume_mm3': self.support_volume_mm3,
            'max_overhang_deg': self.max_overhang_deg,
            'build_direction': list(self.build_direction),
        }


def analyze_overhangs(
    vertices: Sequence[Sequence[float]] | np.ndarray,
    triangles: Sequence[Sequence[int]] | np.ndarray,
    *,
    build_direction: Sequence[float] = (0.0, 0.0, 1.0),
    max_overhang_deg: float = 45.0,
    bed_tol_mm: float = 0.05,
) -> OverhangAnalysisResult:
    """Identify downward-facing overhang triangles exceeding ``max_overhang_deg``."""
    verts, tris = _validate_mesh(vertices, triangles)
    b = _unit_dir3(build_direction, 'build_direction')
    ang = float(max_overhang_deg)
    if not math.isfinite(ang) or ang < 0.0 or ang > 90.0:
        raise ValueError(f'max_overhang_deg must be in [0, 90], got {max_overhang_deg!r}.')

    z_all = verts @ b
    z_min = float(np.min(z_all))
    sin_thresh = math.sin(math.radians(ang))

    a = verts[tris[:, 0]]
    p1 = verts[tris[:, 1]]
    p2 = verts[tris[:, 2]]
    cross = np.cross(p1 - a, p2 - a)
    norms = np.linalg.norm(cross, axis=1)
    areas = 0.5 * norms
    valid = norms > 1e-12
    normals = np.zeros_like(cross)
    normals[valid] = cross[valid] / norms[valid, None]

    # Downward component along -build_direction
    down = -(normals @ b)
    centroids_h = ((a + p1 + p2) / 3.0) @ b - z_min

    ov_indices: list[int] = []
    ov_area = 0.0
    sup_vol = 0.0
    for idx in range(tris.shape[0]):
        if not valid[idx]:
            continue
        d = float(down[idx])
        h = float(centroids_h[idx])
        if d > 1e-6 and h > bed_tol_mm and d > sin_thresh + 1e-9:
            ov_indices.append(idx)
            area_i = float(areas[idx])
            ov_area += area_i
            sup_vol += (area_i * d) * h

    return OverhangAnalysisResult(
        overhang_triangle_indices=tuple(ov_indices),
        total_triangles=int(tris.shape[0]),
        overhang_area_mm2=ov_area,
        support_volume_mm3=sup_vol,
        max_overhang_deg=ang,
        build_direction=(float(b[0]), float(b[1]), float(b[2])),
    )


@dataclass(frozen=True)
class LayerSlice:
    """Single Z-plane slice of a triangle mesh in build-plane ``(u, v)`` mm."""

    layer_index: int
    z_mm: float
    segments: tuple[tuple[tuple[float, float], tuple[float, float]], ...]


@dataclass(frozen=True)
class SlicingResult:
    """Multi-layer Z-plane slicing output."""

    layer_height_mm: float
    total_height_mm: float
    layer_count: int
    total_segments: int
    layers: tuple[LayerSlice, ...]

    def to_dict(self) -> dict:
        return {
            'layer_height_mm': self.layer_height_mm,
            'total_height_mm': self.total_height_mm,
            'layer_count': self.layer_count,
            'total_segments': self.total_segments,
        }


def slice_mesh_layers(
    vertices: Sequence[Sequence[float]] | np.ndarray,
    triangles: Sequence[Sequence[int]] | np.ndarray,
    layer_height: pint.Quantity,
    *,
    build_direction: Sequence[float] = (0.0, 0.0, 1.0),
) -> SlicingResult:
    """Slice a triangle mesh with horizontal Z-planes spaced by ``layer_height``."""
    verts, tris = _validate_mesh(vertices, triangles)
    dz = _require_length_mm(layer_height, 'slice_mesh_layers.layer_height')
    b = _unit_dir3(build_direction, 'build_direction')
    u_ax, v_ax, _ = _build_frame(b)

    z_all = verts @ b
    z_min, z_max = float(np.min(z_all)), float(np.max(z_all))
    total_h = z_max - z_min
    if total_h <= 1e-9:
        raise ValueError('Mesh has zero height along build_direction.')

    u_all = verts @ u_ax
    v_all = verts @ v_ax
    rel_z = z_all - z_min

    n_layers = max(1, int(math.ceil(total_h / dz - 1e-9)))
    tri_z = rel_z[tris]
    tri_z_min = np.min(tri_z, axis=1)
    tri_z_max = np.max(tri_z, axis=1)

    layers: list[LayerSlice] = []
    total_segs = 0
    for k in range(n_layers):
        z_plane = min(total_h - 1e-7, (k + 0.5) * dz)
        active = np.nonzero((tri_z_min < z_plane) & (tri_z_max > z_plane))[0]
        segs: list[tuple[tuple[float, float], tuple[float, float]]] = []
        for tid in active:
            i0, i1, i2 = int(tris[tid, 0]), int(tris[tid, 1]), int(tris[tid, 2])
            pts_idx = (i0, i1, i2)
            hits: list[tuple[float, float]] = []
            for e0, e1 in ((pts_idx[0], pts_idx[1]), (pts_idx[1], pts_idx[2]), (pts_idx[2], pts_idx[0])):
                z0, z1 = float(rel_z[e0]), float(rel_z[e1])
                if (z0 < z_plane < z1) or (z1 < z_plane < z0):
                    t = (z_plane - z0) / (z1 - z0)
                    u = float(u_all[e0] + t * (u_all[e1] - u_all[e0]))
                    v = float(v_all[e0] + t * (v_all[e1] - v_all[e0]))
                    hits.append((u, v))
                elif abs(z0 - z_plane) <= 1e-12:
                    hits.append((float(u_all[e0]), float(v_all[e0])))
            if len(hits) >= 2:
                segs.append((hits[0], hits[1]))
        total_segs += len(segs)
        layers.append(LayerSlice(k, z_plane, tuple(segs)))

    return SlicingResult(dz, total_h, n_layers, total_segs, tuple(layers))


@dataclass(frozen=True)
class BuildEstimateResult:
    """Additive manufacturing mass, support, time, and material cost estimate."""

    process_name: str
    part_volume_mm3: float
    support_volume_mm3: float
    part_mass_g: float
    support_mass_g: float
    total_mass_g: float
    build_time_hr: float
    material_cost_usd: float
    layer_count: int
    overhang_area_mm2: float

    def to_dict(self) -> dict:
        return {
            'process_name': self.process_name,
            'part_volume_mm3': self.part_volume_mm3,
            'support_volume_mm3': self.support_volume_mm3,
            'part_mass_g': self.part_mass_g,
            'support_mass_g': self.support_mass_g,
            'total_mass_g': self.total_mass_g,
            'build_time_hr': self.build_time_hr,
            'material_cost_usd': self.material_cost_usd,
            'layer_count': self.layer_count,
            'overhang_area_mm2': self.overhang_area_mm2,
        }


def estimate_am_build(
    vertices: Sequence[Sequence[float]] | np.ndarray,
    triangles: Sequence[Sequence[int]] | np.ndarray,
    *,
    process: str | AMProcessProfile = 'fdm_pla',
    infill_ratio: float = 0.2,
    build_direction: Sequence[float] = (0.0, 0.0, 1.0),
) -> BuildEstimateResult:
    """Estimate AM part mass, support mass, build time, and material cost."""
    verts, tris = _validate_mesh(vertices, triangles)
    prof = AMProcessProfile.preset(process) if isinstance(process, str) else process
    if not isinstance(prof, AMProcessProfile):
        raise TypeError(f'process must be an AMProcessProfile or preset string, got {type(process).__name__}.')
    infill = float(infill_ratio)
    if not math.isfinite(infill) or infill <= 0.0 or infill > 1.0:
        raise ValueError(f'infill_ratio must be in (0, 1], got {infill_ratio!r}.')

    a, p1, p2 = verts[tris[:, 0]], verts[tris[:, 1]], verts[tris[:, 2]]
    vol_mm3 = float(np.sum(np.einsum('ij,ij->i', a, np.cross(p1, p2))) / 6.0)
    if vol_mm3 <= 1e-12:
        raise ValueError('Mesh has non-positive volume; check outward CCW winding.')

    ov = analyze_overhangs(
        verts, tris, build_direction=build_direction, max_overhang_deg=prof.max_overhang_deg
    )
    b = _unit_dir3(build_direction, 'build_direction')
    z_all = verts @ b
    total_h = float(np.max(z_all) - np.min(z_all))
    layer_count = max(1, int(math.ceil(total_h / prof.layer_height_mm - 1e-9)))

    eff_part_cm3 = (vol_mm3 * infill) * 1e-3
    sup_vol_mm3 = ov.support_volume_mm3 if prof.requires_supports else 0.0
    eff_sup_cm3 = (sup_vol_mm3 * prof.support_density_ratio) * 1e-3

    part_mass_g = eff_part_cm3 * prof.density_g_cm3
    sup_mass_g = eff_sup_cm3 * prof.density_g_cm3
    total_mass_g = part_mass_g + sup_mass_g
    build_time_hr = (eff_part_cm3 + eff_sup_cm3) / prof.volumetric_rate_cm3_hr
    cost_usd = (total_mass_g / 1000.0) * prof.cost_usd_per_kg

    return BuildEstimateResult(
        process_name=prof.name,
        part_volume_mm3=vol_mm3,
        support_volume_mm3=sup_vol_mm3,
        part_mass_g=part_mass_g,
        support_mass_g=sup_mass_g,
        total_mass_g=total_mass_g,
        build_time_hr=build_time_hr,
        material_cost_usd=cost_usd,
        layer_count=layer_count,
        overhang_area_mm2=ov.overhang_area_mm2,
    )
