"""Sheet-Metal v7: Stamping FLD, Springback Compensation & Hemming Feasibility.

Pure Python + NumPy sheet-metal formability & die-compensation analyzer:
- Keeler-Brazier FLD0 forming-limit curve across tension-compression,
  plane-strain, and biaxial tension with strain-point classification
  (SAFE / MARGINAL / SPLIT / WRINKLE)
- Gardiner plane-strain elastic-plastic springback factor K_s, overbend die
  angle compensation, and punch radius compensation
- Closed/flat, open, and teardrop hem minimum bend-radius & flange-length audit

Zero OCC, PyQt6, or OpenGL imports.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any, Sequence

import numpy as np

from kenforma.units import mm


def _length_mm(value: Any, name: str, *, allow_zero: bool = False) -> float:
    """Validate a Pint length Quantity and return its magnitude in mm."""
    if isinstance(value, (bool, int, float)) or not hasattr(value, 'to'):
        raise TypeError(f'{name} requires a Pint length Quantity, got {type(value).__name__}.')
    try:
        val_mm = float(value.to(mm).magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(val_mm):
        raise ValueError(f'{name} must be finite, got {val_mm}.')
    if allow_zero:
        if val_mm < 0.0:
            raise ValueError(f'{name} must be >= 0 mm, got {val_mm:.4f} mm.')
    elif val_mm <= 0.0:
        raise ValueError(f'{name} must be > 0 mm, got {val_mm:.4f} mm.')
    return val_mm


@dataclass(frozen=True)
class StampingMaterial:
    """Sheet-metal formability & elastic-plastic bending properties."""

    name: str
    youngs_modulus_gpa: float
    poisson_ratio: float
    yield_strength_mpa: float
    strain_hardening_n: float
    anisotropy_r: float
    min_bend_ratio_r_over_t: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


STAMPING_MATERIALS: dict[str, StampingMaterial] = {
    'dqsk_steel': StampingMaterial('DQSK Mild Steel', 207.0, 0.30, 180.0, 0.22, 1.60, 0.50),
    'hsla_340': StampingMaterial('HSLA 340', 207.0, 0.30, 340.0, 0.16, 1.10, 1.00),
    'dp600': StampingMaterial('Dual-Phase DP600 AHSS', 207.0, 0.30, 380.0, 0.14, 0.95, 1.50),
    'al_5052_h32': StampingMaterial('Al 5052-H32', 70.3, 0.33, 193.0, 0.13, 0.70, 1.00),
    'al_6061_t6': StampingMaterial('Al 6061-T6', 68.9, 0.33, 276.0, 0.08, 0.65, 2.00),
    'ss_304_annealed': StampingMaterial('304 Stainless Annealed', 193.0, 0.29, 215.0, 0.45, 1.00, 0.75),
}


def _resolve_material(material: StampingMaterial | str) -> StampingMaterial:
    if isinstance(material, StampingMaterial):
        return material
    if isinstance(material, str):
        key = material.strip().lower()
        if key in STAMPING_MATERIALS:
            return STAMPING_MATERIALS[key]
        raise ValueError(
            f'Unknown material {material!r}. Available: {", ".join(sorted(STAMPING_MATERIALS))}.'
        )
    raise TypeError(f'material must be StampingMaterial or str, got {type(material).__name__}.')


@dataclass(frozen=True)
class FLDStrainPointResult:
    """Classification of one (minor_strain, major_strain) stamping point."""

    point_index: int
    minor_strain: float
    major_strain: float
    flc_limit_major_strain: float
    margin: float
    status: str


@dataclass(frozen=True)
class FLDAnalysisResult:
    """Keeler-Brazier Forming Limit Diagram evaluation."""

    material_name: str
    thickness_mm: float
    fld0_eng_pct: float
    fld0_true: float
    marginal_band: float
    curve_minor_strains: tuple[float, ...]
    curve_major_limits: tuple[float, ...]
    points: tuple[FLDStrainPointResult, ...]
    counts_by_status: dict[str, int]
    min_margin: float
    is_formable: bool
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['curve_minor_strains'] = list(self.curve_minor_strains)
        data['curve_major_limits'] = list(self.curve_major_limits)
        data['points'] = [asdict(p) for p in self.points]
        data['warnings'] = list(self.warnings)
        return data


@dataclass(frozen=True)
class SpringbackResult:
    """Gardiner elastic-plastic springback overbend compensation."""

    material_name: str
    thickness_mm: float
    inside_bend_radius_mm: float
    r_over_t: float
    target_bend_angle_deg: float
    springback_factor_ks: float
    springback_angle_deg: float
    required_die_overbend_angle_deg: float
    compensated_die_radius_mm: float
    outer_fiber_strain: float
    is_within_bend_limit: bool
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['warnings'] = list(self.warnings)
        return data


@dataclass(frozen=True)
class HemFeasibilityResult:
    """Sheet-metal closed/open/teardrop hem feasibility evaluation."""

    material_name: str
    hem_type: str
    thickness_mm: float
    hem_length_mm: float
    opening_gap_mm: float
    effective_bend_radius_mm: float
    r_over_t: float
    min_required_r_over_t: float
    outer_fiber_strain: float
    total_hem_thickness_mm: float
    recommended_min_opening_mm: float
    is_feasible: bool
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['warnings'] = list(self.warnings)
        return data


def _flc_major_limit(minor_strain: float, fld0_true: float) -> float:
    """Keeler-Brazier piecewise true-strain FLC curve eps_1(eps_2)."""
    if minor_strain < 0.0:
        return fld0_true - 0.85 * minor_strain
    return fld0_true + 0.60 * minor_strain


def analyze_forming_limit_diagram(
    thickness: Any,
    strain_points: Sequence[tuple[float, float]],
    *,
    material: StampingMaterial | str = 'dqsk_steel',
    marginal_band: float = 0.04,
) -> FLDAnalysisResult:
    """Evaluate stamping strain points (eps_2, eps_1) against Keeler-Brazier FLD."""
    mat = _resolve_material(material)
    t_mm = _length_mm(thickness, 'thickness')
    if not strain_points:
        raise ValueError('strain_points must be a non-empty sequence of (minor, major) pairs.')
    band = float(marginal_band)
    if not math.isfinite(band) or band < 0.0:
        raise ValueError(f'marginal_band must be finite and >= 0, got {band}.')

    # Keeler-Brazier plane-strain intercept (clamped at t=3.0 mm empirical range)
    t_eff = min(t_mm, 3.0)
    fld0_eng_pct = (23.3 + 14.13 * t_eff) * (mat.strain_hardening_n / 0.21)
    fld0_true = math.log(1.0 + fld0_eng_pct / 100.0)

    eps2_grid = np.linspace(-0.30, 0.35, 14)
    eps1_grid = np.array([_flc_major_limit(float(e2), fld0_true) for e2 in eps2_grid], dtype=float)

    results: list[FLDStrainPointResult] = []
    counts = {'SAFE': 0, 'MARGINAL': 0, 'SPLIT': 0, 'WRINKLE': 0}
    for idx, pair in enumerate(strain_points):
        if len(pair) != 2:
            raise ValueError(f'strain_points[{idx}] must be a (minor_strain, major_strain) pair.')
        e2, e1 = float(pair[0]), float(pair[1])
        if not (math.isfinite(e2) and math.isfinite(e1)):
            raise ValueError(f'strain_points[{idx}] must contain finite values.')
        limit = _flc_major_limit(e2, fld0_true)
        margin = limit - e1
        if e1 >= limit:
            status = 'SPLIT'
        elif e1 >= limit - band:
            status = 'MARGINAL'
        elif e2 < -0.02 and e1 < -0.5 * e2:
            status = 'WRINKLE'
        else:
            status = 'SAFE'
        counts[status] += 1
        results.append(FLDStrainPointResult(idx, e2, e1, limit, margin, status))

    min_margin = min(r.margin for r in results)
    warnings: list[str] = []
    if counts['SPLIT'] > 0:
        warnings.append(f'{counts["SPLIT"]} strain point(s) exceed FLC (SPLIT risk).')
    if counts['MARGINAL'] > 0:
        warnings.append(f'{counts["MARGINAL"]} strain point(s) fall within {band:.2f} marginal band.')
    if counts['WRINKLE'] > 0:
        warnings.append(f'{counts["WRINKLE"]} strain point(s) lie in compressive WRINKLE zone.')

    return FLDAnalysisResult(
        material_name=mat.name,
        thickness_mm=t_mm,
        fld0_eng_pct=fld0_eng_pct,
        fld0_true=fld0_true,
        marginal_band=band,
        curve_minor_strains=tuple(float(v) for v in eps2_grid),
        curve_major_limits=tuple(float(v) for v in eps1_grid),
        points=tuple(results),
        counts_by_status=counts,
        min_margin=min_margin,
        is_formable=(counts['SPLIT'] == 0 and counts['WRINKLE'] == 0),
        warnings=tuple(warnings),
    )


def analyze_springback_compensation(
    thickness: Any,
    inside_bend_radius: Any,
    target_bend_angle_deg: float = 90.0,
    *,
    material: StampingMaterial | str = 'dqsk_steel',
) -> SpringbackResult:
    """Compute Gardiner plane-strain springback factor & die overbend angle."""
    mat = _resolve_material(material)
    t_mm = _length_mm(thickness, 'thickness')
    r_in = _length_mm(inside_bend_radius, 'inside_bend_radius')
    angle_deg = float(target_bend_angle_deg)
    if not math.isfinite(angle_deg) or not (0.0 < angle_deg <= 180.0):
        raise ValueError(f'target_bend_angle_deg must be in (0, 180], got {angle_deg}.')

    r_over_t = r_in / t_mm
    r_neutral = r_in + 0.5 * t_mm
    e_prime_mpa = (mat.youngs_modulus_gpa * 1000.0) / (1.0 - mat.poisson_ratio ** 2)
    x = (mat.yield_strength_mpa * r_neutral) / (e_prime_mpa * t_mm)
    # Gardiner springback factor K_s = R_i / R_f = 1 - 3x + 4x^3 (clamped for elastic limit)
    ks = max(0.15, min(1.0, 1.0 - 3.0 * x + 4.0 * (x ** 3)))

    die_angle_deg = angle_deg / ks
    sb_angle_deg = die_angle_deg - angle_deg
    die_radius_mm = r_in * ks
    outer_strain = t_mm / (2.0 * r_neutral)
    within_limit = r_over_t >= mat.min_bend_ratio_r_over_t

    warnings: list[str] = []
    if not within_limit:
        warnings.append(
            f'Bend ratio R/t={r_over_t:.2f} < material minimum {mat.min_bend_ratio_r_over_t:.2f}; '
            f'outer-fiber cracking risk.'
        )
    if sb_angle_deg > 10.0:
        warnings.append(
            f'Large springback ({sb_angle_deg:.2f} deg); use coining, bottoming, or adjustable die.'
        )

    return SpringbackResult(
        material_name=mat.name,
        thickness_mm=t_mm,
        inside_bend_radius_mm=r_in,
        r_over_t=r_over_t,
        target_bend_angle_deg=angle_deg,
        springback_factor_ks=ks,
        springback_angle_deg=sb_angle_deg,
        required_die_overbend_angle_deg=die_angle_deg,
        compensated_die_radius_mm=die_radius_mm,
        outer_fiber_strain=outer_strain,
        is_within_bend_limit=within_limit,
        warnings=tuple(warnings),
    )


def analyze_hem_feasibility(
    thickness: Any,
    hem_length: Any,
    *,
    hem_type: str = 'closed',
    opening_gap: Any = 0.0 * mm,
    material: StampingMaterial | str = 'dqsk_steel',
) -> HemFeasibilityResult:
    """Check sheet-metal closed, open, or teardrop hem bend-radius & length limits."""
    mat = _resolve_material(material)
    t_mm = _length_mm(thickness, 'thickness')
    l_hem = _length_mm(hem_length, 'hem_length')
    gap_mm = _length_mm(opening_gap, 'opening_gap', allow_zero=True)

    htype = hem_type.strip().lower()
    if htype not in ('closed', 'flat', 'open', 'teardrop'):
        raise ValueError(f"hem_type must be 'closed', 'flat', 'open', or 'teardrop', got {hem_type!r}.")
    if htype in ('open', 'teardrop') and gap_mm <= 0.0:
        raise ValueError(f'{htype} hem requires opening_gap > 0 mm.')
    if htype in ('closed', 'flat'):
        gap_mm = 0.0

    # Effective inside bend radius: 0.1*t micro-radius for closed/flat, gap/2 for open/teardrop
    r_eff = (0.1 * t_mm) if htype in ('closed', 'flat') else (0.5 * gap_mm)
    r_over_t = r_eff / t_mm
    outer_strain = 1.0 / (2.0 * r_over_t + 1.0)
    total_thick = 2.0 * t_mm + gap_mm
    rec_min_gap = 2.0 * mat.min_bend_ratio_r_over_t * t_mm

    warnings: list[str] = []
    bend_ok = True
    if htype in ('closed', 'flat') and mat.min_bend_ratio_r_over_t > 0.6:
        bend_ok = False
        warnings.append(
            f'{mat.name} (min R/t={mat.min_bend_ratio_r_over_t:.2f}) will crack in a {htype} hem; '
            f'use teardrop/open hem with gap >= {rec_min_gap:.2f} mm.'
        )
    elif htype in ('open', 'teardrop') and r_over_t < mat.min_bend_ratio_r_over_t:
        bend_ok = False
        warnings.append(
            f'Hem R/t={r_over_t:.2f} < min {mat.min_bend_ratio_r_over_t:.2f}; '
            f'increase opening_gap to >= {rec_min_gap:.2f} mm.'
        )

    length_ok = l_hem >= 4.0 * t_mm
    if not length_ok:
        warnings.append(
            f'Hem length ({l_hem:.2f} mm) < 4*t ({4.0 * t_mm:.2f} mm); insufficient die grip.'
        )

    return HemFeasibilityResult(
        material_name=mat.name,
        hem_type=htype,
        thickness_mm=t_mm,
        hem_length_mm=l_hem,
        opening_gap_mm=gap_mm,
        effective_bend_radius_mm=r_eff,
        r_over_t=r_over_t,
        min_required_r_over_t=mat.min_bend_ratio_r_over_t,
        outer_fiber_strain=outer_strain,
        total_hem_thickness_mm=total_thick,
        recommended_min_opening_mm=rec_min_gap,
        is_feasible=(bend_ok and length_ok),
        warnings=tuple(warnings),
    )
