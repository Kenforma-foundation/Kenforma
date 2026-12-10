"""Structural Weldment & AWS D1.1 Weld Joint Sizing Engine.

Pure-Python + NumPy (zero OCC/Qt imports) structural weld analysis:

- :class:`WeldElectrodeSpec` and :data:`ELECTRODE_PRESETS` (``E60XX``, ``E70XX``,
  ``E80XX``, ``E90XX``, ``ER4043_AL``, ``ER5356_AL`` with AWS D1.1 allowable
  throat shear ``0.30 * F_EXX``).
- :func:`analyze_fillet_weld`: effective throat ``t_e = leg * sqrt(2)/2``,
  single- or double-sided throat area, combined shear + axial + bending
  vector-resultant throat stress, AWS D1.1 safety factor, and minimum required
  leg size with strict Pint length validation.
- :func:`analyze_eccentric_weld_group`: Shigley/AWS elastic-vector method for
  arbitrary 2D weld groups under eccentric in-plane loads (centroid, unit-throat
  polar moment ``J_u``, primary + secondary torsional shear at every segment
  endpoint).
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Sequence

from pint import Quantity

__all__ = [
    'WeldElectrodeSpec',
    'ELECTRODE_PRESETS',
    'FilletWeldResult',
    'analyze_fillet_weld',
    'WeldSegment2D',
    'WeldGroupTorsionResult',
    'analyze_eccentric_weld_group',
]

_SQRT2_HALF = math.sqrt(2.0) * 0.5


def _require_pos_len_mm(val: Any, name: str) -> float:
    if not isinstance(val, Quantity):
        raise TypeError(
            f'{name} must be a length Quantity (e.g. 6.0 * mm), got {type(val).__name__}.'
        )
    if not val.check('[length]'):
        raise TypeError(
            f'{name} must have [length] dimensionality, got {val.dimensionality}.'
        )
    mag = float(val.to('mm').magnitude)
    if not math.isfinite(mag) or mag <= 0.0:
        raise ValueError(f'{name} must be finite and strictly positive, got {mag!r}.')
    return mag


def _require_finite(val: Any, name: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise TypeError(f'{name} must be a finite number, got {type(val).__name__}.')
    out = float(val)
    if not math.isfinite(out):
        raise ValueError(f'{name} must be finite, got {val!r}.')
    return out


@dataclass(frozen=True)
class WeldElectrodeSpec:
    """Filler metal strength & AWS D1.1 allowable throat shear specification."""

    name: str
    uts_mpa: float
    allowable_throat_shear_mpa: float
    base_metal: str = 'carbon_steel'

    def __post_init__(self) -> None:
        if not self.name or not self.name.strip():
            raise ValueError('WeldElectrodeSpec.name must be non-empty.')
        uts = _require_finite(self.uts_mpa, 'uts_mpa')
        allow = _require_finite(self.allowable_throat_shear_mpa, 'allowable_throat_shear_mpa')
        if uts <= 0.0 or allow <= 0.0:
            raise ValueError('Electrode UTS and allowable stress must be strictly positive.')


ELECTRODE_PRESETS: dict[str, WeldElectrodeSpec] = {
    'E60XX': WeldElectrodeSpec('E60XX', 414.0, 0.30 * 414.0, 'carbon_steel'),
    'E70XX': WeldElectrodeSpec('E70XX', 483.0, 0.30 * 483.0, 'carbon_steel'),
    'E80XX': WeldElectrodeSpec('E80XX', 552.0, 0.30 * 552.0, 'alloy_steel'),
    'E90XX': WeldElectrodeSpec('E90XX', 621.0, 0.30 * 621.0, 'alloy_steel'),
    'ER4043_AL': WeldElectrodeSpec('ER4043_AL', 186.0, 0.30 * 186.0, 'aluminum'),
    'ER5356_AL': WeldElectrodeSpec('ER5356_AL', 262.0, 0.30 * 262.0, 'aluminum'),
}


def _resolve_electrode(electrode: str | WeldElectrodeSpec) -> WeldElectrodeSpec:
    if isinstance(electrode, WeldElectrodeSpec):
        return electrode
    if not isinstance(electrode, str):
        raise TypeError(
            f'electrode must be a preset name or WeldElectrodeSpec, got {type(electrode).__name__}.'
        )
    key = electrode.strip().upper()
    if key not in ELECTRODE_PRESETS:
        raise ValueError(
            f'Unknown weld electrode {electrode!r}. Available: {sorted(ELECTRODE_PRESETS)}.'
        )
    return ELECTRODE_PRESETS[key]


@dataclass(frozen=True)
class FilletWeldResult:
    """AWS D1.1 linear fillet weld throat stress & leg-sizing result."""

    electrode: str
    leg_size_mm: float
    weld_length_mm: float
    double_sided: bool
    effective_throat_mm: float
    total_throat_area_mm2: float
    shear_stress_mpa: float
    axial_stress_mpa: float
    bending_stress_mpa: float
    resultant_throat_stress_mpa: float
    allowable_stress_mpa: float
    safety_factor: float
    passes: bool
    min_required_leg_mm: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'electrode': self.electrode,
            'leg_size_mm': round(self.leg_size_mm, 4),
            'weld_length_mm': round(self.weld_length_mm, 4),
            'double_sided': self.double_sided,
            'effective_throat_mm': round(self.effective_throat_mm, 4),
            'total_throat_area_mm2': round(self.total_throat_area_mm2, 4),
            'shear_stress_mpa': round(self.shear_stress_mpa, 4),
            'axial_stress_mpa': round(self.axial_stress_mpa, 4),
            'bending_stress_mpa': round(self.bending_stress_mpa, 4),
            'resultant_throat_stress_mpa': round(self.resultant_throat_stress_mpa, 4),
            'allowable_stress_mpa': round(self.allowable_stress_mpa, 4),
            'safety_factor': round(self.safety_factor, 4) if math.isfinite(self.safety_factor) else None,
            'passes': self.passes,
            'min_required_leg_mm': round(self.min_required_leg_mm, 4),
        }


def analyze_fillet_weld(
    leg_size: Any,
    weld_length: Any,
    shear_load_n: float,
    axial_load_n: float = 0.0,
    bending_moment_nm: float = 0.0,
    electrode: str | WeldElectrodeSpec = 'E70XX',
    double_sided: bool = False,
) -> FilletWeldResult:
    """Analyze a single- or double-sided linear fillet weld per AWS D1.1."""
    leg_mm = _require_pos_len_mm(leg_size, 'leg_size')
    length_mm = _require_pos_len_mm(weld_length, 'weld_length')
    f_shear = abs(_require_finite(shear_load_n, 'shear_load_n'))
    f_axial = abs(_require_finite(axial_load_n, 'axial_load_n'))
    m_nm = abs(_require_finite(bending_moment_nm, 'bending_moment_nm'))
    spec = _resolve_electrode(electrode)

    n_sides = 2.0 if double_sided else 1.0
    t_e = leg_mm * _SQRT2_HALF
    area_w = n_sides * t_e * length_mm

    tau_shear = f_shear / area_w
    tau_axial = f_axial / area_w
    # Unit-throat bending section modulus S_u = n_sides * L^2 / 6 -> S_w = t_e * S_u
    s_w = n_sides * t_e * (length_mm ** 2) / 6.0
    tau_bend = (m_nm * 1000.0) / s_w

    tau_res = math.hypot(tau_shear, tau_axial + tau_bend)
    tau_allow = spec.allowable_throat_shear_mpa
    sf = (tau_allow / tau_res) if tau_res > 0.0 else math.inf
    min_leg = leg_mm * (tau_res / tau_allow) if tau_allow > 0.0 else 0.0

    return FilletWeldResult(
        electrode=spec.name,
        leg_size_mm=leg_mm,
        weld_length_mm=length_mm,
        double_sided=bool(double_sided),
        effective_throat_mm=t_e,
        total_throat_area_mm2=area_w,
        shear_stress_mpa=tau_shear,
        axial_stress_mpa=tau_axial,
        bending_stress_mpa=tau_bend,
        resultant_throat_stress_mpa=tau_res,
        allowable_stress_mpa=tau_allow,
        safety_factor=sf,
        passes=tau_res <= tau_allow,
        min_required_leg_mm=min_leg,
    )


@dataclass(frozen=True)
class WeldSegment2D:
    """One straight 2D fillet weld bead segment in the weld-group plane (mm)."""

    x1_mm: float
    y1_mm: float
    x2_mm: float
    y2_mm: float

    def __post_init__(self) -> None:
        x1 = _require_finite(self.x1_mm, 'x1_mm')
        y1 = _require_finite(self.y1_mm, 'y1_mm')
        x2 = _require_finite(self.x2_mm, 'x2_mm')
        y2 = _require_finite(self.y2_mm, 'y2_mm')
        if math.hypot(x2 - x1, y2 - y1) <= 1e-9:
            raise ValueError('WeldSegment2D must have strictly positive length.')

    @property
    def length_mm(self) -> float:
        return math.hypot(self.x2_mm - self.x1_mm, self.y2_mm - self.y1_mm)

    @property
    def midpoint_mm(self) -> tuple[float, float]:
        return (0.5 * (self.x1_mm + self.x2_mm), 0.5 * (self.y1_mm + self.y2_mm))


@dataclass(frozen=True)
class WeldGroupTorsionResult:
    """Elastic-vector eccentric torsion analysis of an arbitrary 2D weld group."""

    electrode: str
    leg_size_mm: float
    effective_throat_mm: float
    total_weld_length_mm: float
    centroid_xy_mm: tuple[float, float]
    unit_polar_moment_ju_mm3: float
    eccentric_moment_nm: float
    primary_shear_mpa: float
    max_torsional_shear_mpa: float
    max_throat_stress_mpa: float
    critical_point_xy_mm: tuple[float, float]
    allowable_stress_mpa: float
    safety_factor: float
    passes: bool
    min_required_leg_mm: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'electrode': self.electrode,
            'leg_size_mm': round(self.leg_size_mm, 4),
            'effective_throat_mm': round(self.effective_throat_mm, 4),
            'total_weld_length_mm': round(self.total_weld_length_mm, 4),
            'centroid_xy_mm': [round(self.centroid_xy_mm[0], 4), round(self.centroid_xy_mm[1], 4)],
            'unit_polar_moment_ju_mm3': round(self.unit_polar_moment_ju_mm3, 4),
            'eccentric_moment_nm': round(self.eccentric_moment_nm, 4),
            'primary_shear_mpa': round(self.primary_shear_mpa, 4),
            'max_torsional_shear_mpa': round(self.max_torsional_shear_mpa, 4),
            'max_throat_stress_mpa': round(self.max_throat_stress_mpa, 4),
            'critical_point_xy_mm': [
                round(self.critical_point_xy_mm[0], 4),
                round(self.critical_point_xy_mm[1], 4),
            ],
            'allowable_stress_mpa': round(self.allowable_stress_mpa, 4),
            'safety_factor': round(self.safety_factor, 4) if math.isfinite(self.safety_factor) else None,
            'passes': self.passes,
            'min_required_leg_mm': round(self.min_required_leg_mm, 4),
        }


def analyze_eccentric_weld_group(
    segments: Sequence[WeldSegment2D],
    leg_size: Any,
    load_xy_n: tuple[float, float],
    load_point_xy_mm: tuple[float, float],
    electrode: str | WeldElectrodeSpec = 'E70XX',
) -> WeldGroupTorsionResult:
    """Analyze a 2D fillet weld group under an eccentric in-plane force vector."""
    if not segments:
        raise ValueError('segments must contain at least one WeldSegment2D.')
    leg_mm = _require_pos_len_mm(leg_size, 'leg_size')
    spec = _resolve_electrode(electrode)

    if len(load_xy_n) != 2 or len(load_point_xy_mm) != 2:
        raise ValueError('load_xy_n and load_point_xy_mm must each be 2-element (x, y) tuples.')
    fx = _require_finite(load_xy_n[0], 'load_xy_n[0]')
    fy = _require_finite(load_xy_n[1], 'load_xy_n[1]')
    px = _require_finite(load_point_xy_mm[0], 'load_point_xy_mm[0]')
    py = _require_finite(load_point_xy_mm[1], 'load_point_xy_mm[1]')

    total_len = 0.0
    sum_lx = 0.0
    sum_ly = 0.0
    for seg in segments:
        if not isinstance(seg, WeldSegment2D):
            raise TypeError(f'segments entries must be WeldSegment2D, got {type(seg).__name__}.')
        l_i = seg.length_mm
        xm, ym = seg.midpoint_mm
        total_len += l_i
        sum_lx += l_i * xm
        sum_ly += l_i * ym

    xc = sum_lx / total_len
    yc = sum_ly / total_len

    # Unit-throat polar moment of inertia J_u about weld group centroid (mm^3)
    j_u = 0.0
    for seg in segments:
        l_i = seg.length_mm
        xm, ym = seg.midpoint_mm
        j_u += l_i * ((l_i ** 2) / 12.0 + (xm - xc) ** 2 + (ym - yc) ** 2)

    t_e = leg_mm * _SQRT2_HALF
    area_w = t_e * total_len
    j_w = t_e * j_u

    # Eccentric moment M_z = (r_load x F)_z in N*mm
    m_z_nmm = (px - xc) * fy - (py - yc) * fx
    tau_px = fx / area_w
    tau_py = fy / area_w
    tau_prim_mag = math.hypot(tau_px, tau_py)

    max_stress = -1.0
    max_torsion = 0.0
    crit_pt = (xc, yc)
    for seg in segments:
        for ex, ey in ((seg.x1_mm, seg.y1_mm), (seg.x2_mm, seg.y2_mm)):
            rx = ex - xc
            ry = ey - yc
            tau_sx = (-m_z_nmm * ry) / j_w if j_w > 0.0 else 0.0
            tau_sy = (m_z_nmm * rx) / j_w if j_w > 0.0 else 0.0
            tors_mag = math.hypot(tau_sx, tau_sy)
            if tors_mag > max_torsion:
                max_torsion = tors_mag
            tot_mag = math.hypot(tau_px + tau_sx, tau_py + tau_sy)
            if tot_mag > max_stress:
                max_stress = tot_mag
                crit_pt = (ex, ey)

    tau_allow = spec.allowable_throat_shear_mpa
    sf = (tau_allow / max_stress) if max_stress > 0.0 else math.inf
    min_leg = leg_mm * (max_stress / tau_allow) if tau_allow > 0.0 else 0.0

    return WeldGroupTorsionResult(
        electrode=spec.name,
        leg_size_mm=leg_mm,
        effective_throat_mm=t_e,
        total_weld_length_mm=total_len,
        centroid_xy_mm=(xc, yc),
        unit_polar_moment_ju_mm3=j_u,
        eccentric_moment_nm=m_z_nmm / 1000.0,
        primary_shear_mpa=tau_prim_mag,
        max_torsional_shear_mpa=max_torsion,
        max_throat_stress_mpa=max_stress,
        critical_point_xy_mm=crit_pt,
        allowable_stress_mpa=tau_allow,
        safety_factor=sf,
        passes=max_stress <= tau_allow,
        min_required_leg_mm=min_leg,
    )
