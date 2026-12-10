"""FEM v5: Pressure Vessel & Thin/Thick-Walled Shell Stress Engine.

Pure Python (zero OCC, PyQt6, OpenGL, or gmsh imports) providing:
1. :func:`analyze_thin_wall_vessel` — cylindrical & spherical thin-wall
   membrane stresses (hoop, axial, von Mises, Tresca), ASME BPVC Sec VIII
   Div 1 (UG-27) minimum wall thickness ``t_min``, MAWP, safety factor, and
   ``R/t >= 10`` thin-wall validity check.
2. :func:`analyze_thick_wall_lame` — exact Lamé thick-walled cylinder radial,
   hoop, axial, von Mises & Tresca stresses at inner/mid/outer radii plus
   radial wall displacements.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

VALID_VESSEL_TYPES = ('cylindrical', 'spherical')
VALID_END_CONDITIONS = ('closed', 'open')


def _req_len_mm(val: Any, name: str) -> float:
    if isinstance(val, (int, float, bool)) or not hasattr(val, 'to'):
        raise TypeError(f'{name} requires a length Quantity (e.g. 100.0 * mm), got {type(val).__name__}.')
    try:
        out = float(val.to('mm').magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(out) or out <= 0.0:
        raise ValueError(f'{name} must be finite and > 0, got {val!r}.')
    return out


# ---------------------------------------------------------------------------
# 1. Thin-Walled Pressure Vessel (ASME BPVC Sec VIII Div 1, UG-27)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ThinWallVesselResult:
    """Membrane stress & ASME BPVC Sec VIII Div 1 code check for a thin-wall vessel."""

    vessel_type: str
    inner_radius_mm: float
    wall_thickness_mm: float
    r_over_t: float
    thin_wall_valid: bool
    internal_pressure_mpa: float
    allowable_stress_mpa: float
    weld_efficiency: float
    hoop_stress_mpa: float
    axial_stress_mpa: float
    von_mises_stress_mpa: float
    tresca_stress_mpa: float
    asme_t_min_mm: float
    asme_mawp_mpa: float
    safety_factor: float
    passed: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            'vessel_type': self.vessel_type,
            'inner_radius_mm': round(self.inner_radius_mm, 4),
            'wall_thickness_mm': round(self.wall_thickness_mm, 4),
            'r_over_t': round(self.r_over_t, 4),
            'thin_wall_valid': self.thin_wall_valid,
            'internal_pressure_mpa': round(self.internal_pressure_mpa, 4),
            'hoop_stress_mpa': round(self.hoop_stress_mpa, 4),
            'axial_stress_mpa': round(self.axial_stress_mpa, 4),
            'von_mises_stress_mpa': round(self.von_mises_stress_mpa, 4),
            'tresca_stress_mpa': round(self.tresca_stress_mpa, 4),
            'asme_t_min_mm': round(self.asme_t_min_mm, 4),
            'asme_mawp_mpa': round(self.asme_mawp_mpa, 4),
            'safety_factor': round(self.safety_factor, 4) if math.isfinite(self.safety_factor) else None,
            'passed': self.passed,
        }


def analyze_thin_wall_vessel(
    inner_radius: Any,
    wall_thickness: Any,
    internal_pressure_mpa: float,
    *,
    vessel_type: str = 'cylindrical',
    allowable_stress_mpa: float = 138.0,
    weld_efficiency: float = 1.0,
) -> ThinWallVesselResult:
    """Analyze a thin-walled cylindrical or spherical pressure vessel per ASME BPVC UG-27."""
    r = _req_len_mm(inner_radius, 'inner_radius')
    t = _req_len_mm(wall_thickness, 'wall_thickness')
    vtype = str(vessel_type).lower()
    if vtype not in VALID_VESSEL_TYPES:
        raise ValueError(f'vessel_type must be one of {VALID_VESSEL_TYPES}, got {vessel_type!r}.')
    p = float(internal_pressure_mpa)
    s = float(allowable_stress_mpa)
    e = float(weld_efficiency)
    if not math.isfinite(p) or p < 0.0:
        raise ValueError('internal_pressure_mpa must be finite and >= 0.')
    if not math.isfinite(s) or s <= 0.0:
        raise ValueError('allowable_stress_mpa must be finite and > 0.')
    if not math.isfinite(e) or not (0.0 < e <= 1.0):
        raise ValueError('weld_efficiency must be in (0, 1].')

    r_over_t = r / t
    thin_ok = r_over_t >= 10.0

    if vtype == 'cylindrical':
        sigma_h = (p * r) / t
        sigma_a = (p * r) / (2.0 * t)
        denom = s * e - 0.6 * p
        if denom <= 0.0:
            raise ValueError('Internal pressure exceeds ASME BPVC Sec VIII Div 1 cylindrical limit (P >= S*E/0.6).')
        t_min = (p * r) / denom
        mawp = (s * e * t) / (r + 0.6 * t)
    else:  # spherical
        sigma_h = (p * r) / (2.0 * t)
        sigma_a = sigma_h
        denom = 2.0 * s * e - 0.2 * p
        if denom <= 0.0:
            raise ValueError('Internal pressure exceeds ASME BPVC Sec VIII Div 1 spherical limit (P >= 2*S*E/0.2).')
        t_min = (p * r) / denom
        mawp = (2.0 * s * e * t) / (r + 0.2 * t)

    vm = math.sqrt(sigma_h * sigma_h - sigma_h * sigma_a + sigma_a * sigma_a)
    tresca = max(abs(sigma_h - sigma_a), abs(sigma_h), abs(sigma_a))
    sf = (mawp / p) if p > 0.0 else math.inf

    return ThinWallVesselResult(
        vessel_type=vtype,
        inner_radius_mm=r,
        wall_thickness_mm=t,
        r_over_t=r_over_t,
        thin_wall_valid=thin_ok,
        internal_pressure_mpa=p,
        allowable_stress_mpa=s,
        weld_efficiency=e,
        hoop_stress_mpa=sigma_h,
        axial_stress_mpa=sigma_a,
        von_mises_stress_mpa=vm,
        tresca_stress_mpa=tresca,
        asme_t_min_mm=t_min,
        asme_mawp_mpa=mawp,
        safety_factor=sf,
        passed=(t >= t_min),
    )


# ---------------------------------------------------------------------------
# 2. Thick-Walled Cylinder — Exact Lamé Equations
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LameStressStation:
    """Exact Lamé stress & radial displacement at radius ``radius_mm``."""

    label: str
    radius_mm: float
    radial_stress_mpa: float
    hoop_stress_mpa: float
    axial_stress_mpa: float
    von_mises_stress_mpa: float
    tresca_stress_mpa: float
    radial_displacement_mm: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'label': self.label,
            'radius_mm': round(self.radius_mm, 4),
            'radial_stress_mpa': round(self.radial_stress_mpa, 4),
            'hoop_stress_mpa': round(self.hoop_stress_mpa, 4),
            'axial_stress_mpa': round(self.axial_stress_mpa, 4),
            'von_mises_stress_mpa': round(self.von_mises_stress_mpa, 4),
            'tresca_stress_mpa': round(self.tresca_stress_mpa, 4),
            'radial_displacement_mm': round(self.radial_displacement_mm, 6),
        }


@dataclass(frozen=True)
class ThickWallLameResult:
    """Exact Lamé thick-walled cylinder stress & displacement report."""

    inner_radius_mm: float
    outer_radius_mm: float
    wall_thickness_mm: float
    internal_pressure_mpa: float
    external_pressure_mpa: float
    end_condition: str
    inner: LameStressStation
    mid: LameStressStation
    outer: LameStressStation
    max_von_mises_mpa: float
    max_tresca_mpa: float
    radial_displacement_inner_mm: float
    radial_displacement_outer_mm: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'inner_radius_mm': round(self.inner_radius_mm, 4),
            'outer_radius_mm': round(self.outer_radius_mm, 4),
            'wall_thickness_mm': round(self.wall_thickness_mm, 4),
            'internal_pressure_mpa': round(self.internal_pressure_mpa, 4),
            'external_pressure_mpa': round(self.external_pressure_mpa, 4),
            'end_condition': self.end_condition,
            'max_von_mises_mpa': round(self.max_von_mises_mpa, 4),
            'max_tresca_mpa': round(self.max_tresca_mpa, 4),
            'radial_displacement_inner_mm': round(self.radial_displacement_inner_mm, 6),
            'radial_displacement_outer_mm': round(self.radial_displacement_outer_mm, 6),
            'stations': {
                'inner': self.inner.to_dict(),
                'mid': self.mid.to_dict(),
                'outer': self.outer.to_dict(),
            },
        }


def analyze_thick_wall_lame(
    inner_radius: Any,
    outer_radius: Any,
    internal_pressure_mpa: float,
    *,
    external_pressure_mpa: float = 0.0,
    elastic_modulus_gpa: float = 207.0,
    poisson_ratio: float = 0.3,
    end_condition: str = 'closed',
) -> ThickWallLameResult:
    """Compute exact Lamé stresses & radial displacements for a thick-walled cylinder."""
    ri = _req_len_mm(inner_radius, 'inner_radius')
    ro = _req_len_mm(outer_radius, 'outer_radius')
    if ro <= ri:
        raise ValueError(f'outer_radius ({ro} mm) must exceed inner_radius ({ri} mm).')
    pi = float(internal_pressure_mpa)
    po = float(external_pressure_mpa)
    e_gpa = float(elastic_modulus_gpa)
    nu = float(poisson_ratio)
    ec = str(end_condition).lower()
    if ec not in VALID_END_CONDITIONS:
        raise ValueError(f'end_condition must be one of {VALID_END_CONDITIONS}, got {end_condition!r}.')
    if not (math.isfinite(pi) and pi >= 0.0 and math.isfinite(po) and po >= 0.0):
        raise ValueError('Pressures must be finite and >= 0.')
    if not (math.isfinite(e_gpa) and e_gpa > 0.0 and 0.0 < nu < 0.5):
        raise ValueError('Invalid elastic_modulus_gpa or poisson_ratio.')

    ri2, ro2 = ri * ri, ro * ro
    denom = ro2 - ri2
    a_const = (pi * ri2 - po * ro2) / denom
    b_const = ((pi - po) * ri2 * ro2) / denom
    sigma_z = a_const if ec == 'closed' else 0.0
    e_mpa = e_gpa * 1000.0

    def _station(label: str, r: float) -> LameStressStation:
        r2 = r * r
        sr = a_const - b_const / r2
        st = a_const + b_const / r2
        sz = sigma_z
        vm = math.sqrt(0.5 * ((st - sr) ** 2 + (sr - sz) ** 2 + (sz - st) ** 2))
        tr = max(abs(st - sr), abs(sr - sz), abs(sz - st))
        ur = (r / e_mpa) * (st - nu * (sr + sz))
        return LameStressStation(label, r, sr, st, sz, vm, tr, ur)

    st_in = _station('inner', ri)
    st_mid = _station('mid', 0.5 * (ri + ro))
    st_out = _station('outer', ro)

    return ThickWallLameResult(
        inner_radius_mm=ri,
        outer_radius_mm=ro,
        wall_thickness_mm=ro - ri,
        internal_pressure_mpa=pi,
        external_pressure_mpa=po,
        end_condition=ec,
        inner=st_in,
        mid=st_mid,
        outer=st_out,
        max_von_mises_mpa=max(st_in.von_mises_stress_mpa, st_mid.von_mises_stress_mpa, st_out.von_mises_stress_mpa),
        max_tresca_mpa=max(st_in.tresca_stress_mpa, st_mid.tresca_stress_mpa, st_out.tresca_stress_mpa),
        radial_displacement_inner_mm=st_in.radial_displacement_mm,
        radial_displacement_outer_mm=st_out.radial_displacement_mm,
    )
