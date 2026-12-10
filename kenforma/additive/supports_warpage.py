"""Additive Manufacturing v5: Support Generation, Overhang Detection & Thermal Warpage Risk.

Pure Python + NumPy module (zero OCC, PyQt6, or OpenGL imports) providing:
1. :func:`classify_overhangs` — triangle-mesh downskin overhang classifier
   (elevation angle vs critical self-supporting angle, overhang area, support
   projection height to the build plate).
2. :func:`estimate_support_plan` — pin/tree support volume, contact-tip count,
   print-time penalty, and post-processing removal-cost estimator.
3. :func:`assess_thermal_warpage_risk` — cantilever thermal distortion &
   residual-stress warpage risk index (``LOW`` / ``MODERATE`` / ``HIGH``).
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

import numpy as np
from pint import Quantity

from kenforma.units import mm

__all__ = [
    'OverhangAnalysisResult',
    'SupportPlanResult',
    'ThermalWarpageSpec',
    'ThermalWarpageResult',
    'classify_overhangs',
    'estimate_support_plan',
    'warpage_material_preset',
    'assess_thermal_warpage_risk',
]

VALID_SUPPORT_STYLES = ('pin', 'tree')

# Built-in AM material presets: name -> (cte_ppm_per_k, yield_mpa, E_gpa, melt_c)
_MATERIAL_PRESETS: dict[str, tuple[float, float, float, float]] = {
    'Ti6Al4V': (8.6, 880.0, 114.0, 1660.0),
    'Inconel718': (13.0, 1035.0, 200.0, 1336.0),
    'AlSi10Mg': (20.5, 250.0, 70.0, 600.0),
    '316L': (16.0, 480.0, 193.0, 1400.0),
    'ABS': (90.0, 40.0, 2.2, 230.0),
    'PLA': (68.0, 55.0, 3.5, 190.0),
}


def _req_len_mm(val: Any, name: str, *, allow_zero: bool = False) -> float:
    if not isinstance(val, Quantity):
        raise TypeError(f'{name} must be a length Quantity (e.g. 2.0 * mm), got {type(val).__name__}.')
    if not val.check('[length]'):
        raise TypeError(f'{name} must have [length] dimensionality, got {val.dimensionality}.')
    out = float(val.to('mm').magnitude)
    if not math.isfinite(out) or (out < 0.0 if allow_zero else out <= 0.0):
        bound = '>= 0' if allow_zero else '> 0'
        raise ValueError(f'{name} must be finite and {bound}, got {out!r}.')
    return out


def _req_num(val: Any, name: str, *, allow_zero: bool = False, allow_neg: bool = False) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise TypeError(f'{name} must be a real number, got {type(val).__name__}.')
    out = float(val)
    if not math.isfinite(out):
        raise ValueError(f'{name} must be finite, got {val!r}.')
    if not allow_neg and (out < 0.0 if allow_zero else out <= 0.0):
        bound = '>= 0' if allow_zero else '> 0'
        raise ValueError(f'{name} must be {bound}, got {val!r}.')
    return out


def _to_rounded_dict(obj: Any, digits: int = 6) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in obj.__dict__.items():
        if isinstance(v, float):
            out[k] = round(v, digits)
        elif isinstance(v, tuple):
            out[k] = list(v)
        else:
            out[k] = v
    return out


# ---------------------------------------------------------------------------
# 1. Triangle-Mesh Overhang Classifier
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class OverhangAnalysisResult:
    """Downskin overhang classification and build-plate projection metrics."""

    critical_angle_deg: float
    build_plate_z_mm: float
    total_face_count: int
    overhang_face_count: int
    overhang_face_indices: tuple[int, ...]
    overhang_area_mm2: float
    projected_xy_area_mm2: float
    mean_support_height_mm: float
    max_support_height_mm: float
    min_overhang_angle_deg: float | None
    raw_column_volume_mm3: float

    def to_dict(self) -> dict[str, Any]:
        return _to_rounded_dict(self)


def classify_overhangs(
    vertices: Any,
    faces: Any,
    *,
    critical_angle_deg: float = 45.0,
    build_plate_z: Any = 0.0 * mm,
    bed_clearance: Any = 0.1 * mm,
) -> OverhangAnalysisResult:
    """Classify downskin triangle faces whose elevation angle is below ``critical_angle_deg``.

    Elevation angle is measured from the horizontal build plate: ``0 deg`` is a
    flat horizontal ceiling (maximum overhang) and ``90 deg`` is a vertical wall.
    """
    crit = _req_num(critical_angle_deg, 'critical_angle_deg')
    if not (0.0 < crit < 90.0):
        raise ValueError(f'critical_angle_deg must be in (0, 90), got {crit}.')
    z_bed = _req_len_mm(build_plate_z, 'build_plate_z', allow_zero=True)
    clearance = _req_len_mm(bed_clearance, 'bed_clearance', allow_zero=True)

    verts = np.asarray(vertices, dtype=float)
    tris = np.asarray(faces, dtype=int)
    if verts.ndim != 2 or verts.shape[1] != 3 or verts.shape[0] < 3:
        raise ValueError(f'vertices must have shape (N, 3) with N >= 3, got {verts.shape}.')
    if tris.ndim != 2 or tris.shape[1] != 3 or tris.shape[0] < 1:
        raise ValueError(f'faces must have shape (M, 3) with M >= 1, got {tris.shape}.')
    if int(tris.min()) < 0 or int(tris.max()) >= verts.shape[0]:
        raise ValueError('faces contains out-of-range vertex index.')

    v0 = verts[tris[:, 0]]
    v1 = verts[tris[:, 1]]
    v2 = verts[tris[:, 2]]
    cross = np.cross(v1 - v0, v2 - v0)
    norms = np.linalg.norm(cross, axis=1)
    areas = 0.5 * norms
    centroids_z = (v0[:, 2] + v1[:, 2] + v2[:, 2]) / 3.0

    valid_mask = norms > 1e-12
    nz = np.zeros_like(norms)
    nz[valid_mask] = cross[valid_mask, 2] / norms[valid_mask]

    # Elevation angle from horizontal plane: 0 deg = flat downskin, 90 deg = vertical
    elev_deg = np.degrees(np.arccos(np.clip(np.abs(nz), 0.0, 1.0)))
    heights = np.maximum(0.0, centroids_z - z_bed)
    overhang_mask = valid_mask & (nz < -1e-9) & (heights > clearance) & (elev_deg < crit)

    indices = tuple(int(i) for i in np.nonzero(overhang_mask)[0])
    if not indices:
        return OverhangAnalysisResult(
            critical_angle_deg=crit, build_plate_z_mm=z_bed, total_face_count=int(tris.shape[0]),
            overhang_face_count=0, overhang_face_indices=(), overhang_area_mm2=0.0,
            projected_xy_area_mm2=0.0, mean_support_height_mm=0.0, max_support_height_mm=0.0,
            min_overhang_angle_deg=None, raw_column_volume_mm3=0.0,
        )

    oh_areas = areas[overhang_mask]
    oh_proj = oh_areas * np.abs(nz[overhang_mask])
    oh_heights = heights[overhang_mask]
    oh_angles = elev_deg[overhang_mask]
    total_area = float(np.sum(oh_areas))
    total_proj = float(np.sum(oh_proj))
    raw_vol = float(np.sum(oh_proj * oh_heights))
    mean_h = float(np.sum(oh_heights * oh_areas) / total_area)
    return OverhangAnalysisResult(
        critical_angle_deg=crit, build_plate_z_mm=z_bed, total_face_count=int(tris.shape[0]),
        overhang_face_count=len(indices), overhang_face_indices=indices,
        overhang_area_mm2=total_area, projected_xy_area_mm2=total_proj,
        mean_support_height_mm=mean_h, max_support_height_mm=float(np.max(oh_heights)),
        min_overhang_angle_deg=float(np.min(oh_angles)), raw_column_volume_mm3=raw_vol,
    )


# ---------------------------------------------------------------------------
# 2. Pin / Tree Support Volume, Tip Count & Cost Estimator
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SupportPlanResult:
    """Estimated support volume, contact tips, print-time penalty, and removal cost."""

    style: str
    density_fraction: float
    contact_tip_count: int
    support_volume_mm3: float
    support_volume_cm3: float
    print_time_penalty_hr: float
    material_cost_usd: float
    removal_time_hr: float
    removal_cost_usd: float
    total_support_cost_usd: float

    def to_dict(self) -> dict[str, Any]:
        return _to_rounded_dict(self)


def estimate_support_plan(
    overhang: OverhangAnalysisResult,
    *,
    style: str = 'tree',
    tip_spacing: Any = 3.0 * mm,
    density_fraction: float | None = None,
    build_rate_mm3_per_hr: float = 15000.0,
    material_cost_per_cm3: float = 0.35,
    removal_rate_usd_per_hr: float = 65.0,
    removal_minutes_per_cm2: float = 1.2,
) -> SupportPlanResult:
    """Estimate pin or tree support volume, tips, print-time penalty, and removal cost."""
    if not isinstance(overhang, OverhangAnalysisResult):
        raise TypeError(f'overhang must be OverhangAnalysisResult, got {type(overhang).__name__}.')
    st = str(style).lower()
    if st not in VALID_SUPPORT_STYLES:
        raise ValueError(f'style must be one of {VALID_SUPPORT_STYLES}, got {style!r}.')
    spacing_mm = _req_len_mm(tip_spacing, 'tip_spacing')
    rate = _req_num(build_rate_mm3_per_hr, 'build_rate_mm3_per_hr')
    mat_cost_rate = _req_num(material_cost_per_cm3, 'material_cost_per_cm3', allow_zero=True)
    rem_rate = _req_num(removal_rate_usd_per_hr, 'removal_rate_usd_per_hr', allow_zero=True)
    rem_min_cm2 = _req_num(removal_minutes_per_cm2, 'removal_minutes_per_cm2', allow_zero=True)

    default_density = 0.18 if st == 'pin' else 0.10
    dens = default_density if density_fraction is None else _req_num(density_fraction, 'density_fraction')
    if not (0.0 < dens <= 1.0):
        raise ValueError(f'density_fraction must be in (0, 1], got {dens}.')

    if overhang.overhang_face_count == 0 or overhang.overhang_area_mm2 <= 0.0:
        return SupportPlanResult(
            style=st, density_fraction=dens, contact_tip_count=0,
            support_volume_mm3=0.0, support_volume_cm3=0.0, print_time_penalty_hr=0.0,
            material_cost_usd=0.0, removal_time_hr=0.0, removal_cost_usd=0.0,
            total_support_cost_usd=0.0,
        )

    tips = max(1, int(math.ceil(overhang.overhang_area_mm2 / (spacing_mm * spacing_mm))))
    vol_mm3 = overhang.raw_column_volume_mm3 * dens
    vol_cm3 = vol_mm3 / 1000.0
    print_hr = vol_mm3 / rate
    mat_usd = vol_cm3 * mat_cost_rate
    # Tree supports detach cleaner at smaller tips (~0.75x removal labor vs dense pin blocks)
    removal_factor = 0.75 if st == 'tree' else 1.0
    rem_hr = ((overhang.overhang_area_mm2 / 100.0) * rem_min_cm2 * removal_factor) / 60.0
    rem_usd = rem_hr * rem_rate
    return SupportPlanResult(
        style=st, density_fraction=dens, contact_tip_count=tips,
        support_volume_mm3=vol_mm3, support_volume_cm3=vol_cm3, print_time_penalty_hr=print_hr,
        material_cost_usd=mat_usd, removal_time_hr=rem_hr, removal_cost_usd=rem_usd,
        total_support_cost_usd=mat_usd + rem_usd,
    )


# ---------------------------------------------------------------------------
# 3. Cantilever Thermal Distortion / Residual-Stress Warpage Risk Index
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ThermalWarpageSpec:
    """Material and build parameters for cantilever thermal warpage risk assessment."""

    material_name: str
    cte_ppm_per_k: float
    yield_strength_mpa: float
    elastic_modulus_gpa: float
    melt_temp_c: float
    preheat_temp_c: float
    max_scan_length: Any
    layer_thickness: Any
    wall_thickness: Any

    def __post_init__(self) -> None:
        if not isinstance(self.material_name, str) or not self.material_name.strip():
            raise ValueError('material_name must be a non-empty string.')
        _req_num(self.cte_ppm_per_k, 'cte_ppm_per_k')
        _req_num(self.yield_strength_mpa, 'yield_strength_mpa')
        _req_num(self.elastic_modulus_gpa, 'elastic_modulus_gpa')
        t_m = _req_num(self.melt_temp_c, 'melt_temp_c')
        t_p = _req_num(self.preheat_temp_c, 'preheat_temp_c', allow_zero=True)
        if t_p >= t_m:
            raise ValueError(f'preheat_temp_c ({t_p} C) must be < melt_temp_c ({t_m} C).')
        _req_len_mm(self.max_scan_length, 'max_scan_length')
        _req_len_mm(self.layer_thickness, 'layer_thickness')
        _req_len_mm(self.wall_thickness, 'wall_thickness')


def warpage_material_preset(
    material_name: str,
    *,
    preheat_temp_c: float,
    max_scan_length: Any,
    layer_thickness: Any = 0.04 * mm,
    wall_thickness: Any = 3.0 * mm,
) -> ThermalWarpageSpec:
    """Build a :class:`ThermalWarpageSpec` from a standard AM alloy/polymer preset."""
    if material_name not in _MATERIAL_PRESETS:
        raise ValueError(f'Unknown preset {material_name!r}; available: {tuple(_MATERIAL_PRESETS.keys())}.')
    cte, sy, e_gpa, t_m = _MATERIAL_PRESETS[material_name]
    return ThermalWarpageSpec(
        material_name=material_name, cte_ppm_per_k=cte, yield_strength_mpa=sy,
        elastic_modulus_gpa=e_gpa, melt_temp_c=t_m, preheat_temp_c=preheat_temp_c,
        max_scan_length=max_scan_length, layer_thickness=layer_thickness,
        wall_thickness=wall_thickness,
    )


@dataclass(frozen=True)
class ThermalWarpageResult:
    """Residual-stress, cantilever curl proxy, and graded warpage risk report."""

    material_name: str
    delta_t_k: float
    thermal_strain: float
    residual_stress_mpa: float
    cantilever_deflection_mm: float
    warpage_risk_index: float
    risk_grade: str
    recommendations: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return _to_rounded_dict(self)


def assess_thermal_warpage_risk(
    spec: ThermalWarpageSpec,
    *,
    deflection_budget: Any = 0.5 * mm,
) -> ThermalWarpageResult:
    """Evaluate residual-stress thermal distortion and grade warpage risk."""
    if not isinstance(spec, ThermalWarpageSpec):
        raise TypeError(f'spec must be ThermalWarpageSpec, got {type(spec).__name__}.')
    budget_mm = _req_len_mm(deflection_budget, 'deflection_budget')
    l_scan = _req_len_mm(spec.max_scan_length, 'max_scan_length')
    layer_mm = _req_len_mm(spec.layer_thickness, 'layer_thickness')
    wall_mm = _req_len_mm(spec.wall_thickness, 'wall_thickness')

    delta_t = float(spec.melt_temp_c) - float(spec.preheat_temp_c)
    eps_th = (float(spec.cte_ppm_per_k) * 1e-6) * delta_t
    e_mpa = float(spec.elastic_modulus_gpa) * 1000.0
    sigma_res = min(e_mpa * eps_th, float(spec.yield_strength_mpa))

    # Stoney / Mercelis-Kruth cantilever curl scaling with scan-vector length & wall stiffness
    curvature_inv_mm = (sigma_res / e_mpa) * (1.0 / (wall_mm * 10.0)) * ((layer_mm / 0.05) ** 0.25)
    deflection_mm = 0.5 * curvature_inv_mm * (l_scan * l_scan)
    risk_index = 100.0 * (deflection_mm / budget_mm)

    if risk_index < 35.0:
        grade = 'LOW'
        recs = ('Proceed with standard island/stripe scan strategy.',)
    elif risk_index < 70.0:
        grade = 'MODERATE'
        recs = (
            'Partition long scan vectors into 5-10 mm chessboard islands.',
            'Increase base-plate preheat or add sacrificial tie-down anchors.',
        )
    else:
        grade = 'HIGH'
        recs = (
            'Increase base-plate preheat temperature to reduce thermal gradient.',
            'Shorten continuous scan length and add stiff anchor supports.',
            'Schedule in-situ stress-relief heat treatment before plate cut-off.',
        )

    return ThermalWarpageResult(
        material_name=spec.material_name, delta_t_k=delta_t, thermal_strain=eps_th,
        residual_stress_mpa=sigma_res, cantilever_deflection_mm=deflection_mm,
        warpage_risk_index=risk_index, risk_grade=grade, recommendations=recs,
    )
