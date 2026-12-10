"""Rolling-Element Bearing Preload, Duplex Stiffness & ISO 281 Modified Life.

Pure-Python + NumPy engine for angular-contact DB/DF duplex preload stiffness,
contact-angle shift & unloading, ISO 281 modified life (kappa, e_c, a_ISO,
L10mh), and differential thermal growth / preload surge. Zero OCC/PyQt6/OpenGL.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np

VALID_ARRANGEMENTS = ('DB', 'DF')


def _pos(val: Any, name: str, *, allow_zero: bool = False) -> float:
    fval = float(val)
    if not math.isfinite(fval) or (fval < 0.0 if allow_zero else fval <= 0.0):
        bound = '>= 0' if allow_zero else '> 0'
        raise ValueError(f'{name} must be finite and {bound}, got {val!r}.')
    return fval


def _pos_int(val: Any, name: str, *, minimum: int = 1) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        raise TypeError(f'{name} must be an int, got {type(val).__name__}.')
    if val < minimum:
        raise ValueError(f'{name} must be >= {minimum}, got {val}.')
    return val


@dataclass(frozen=True)
class DuplexBearingSpec:
    """Angular-contact ball bearing duplex pair geometry and rating spec."""

    bore_mm: float
    outer_diameter_mm: float
    ball_diameter_mm: float
    num_balls: int
    contact_angle_deg: float
    arrangement: str = 'DB'
    bearing_spacing_mm: float = 40.0
    dynamic_capacity_c_kn: float = 48.0
    fatigue_limit_cu_kn: float = 2.0
    curvature_sum_b: float = 0.04
    preload_force_n: float = 1200.0
    steel_cte_per_c: float = 11.5e-6


@dataclass(frozen=True)
class DuplexPreloadResult:
    """Angular-contact DB/DF duplex axial preload, stiffness & unloading result."""

    arrangement: str
    pitch_diameter_mm: float
    axial_stiffness_factor_ka_n_mm1p5: float
    initial_preload_deflection_um: float
    axial_deflection_um: float
    loaded_bearing_force_n: float
    relieved_bearing_force_n: float
    unloading_threshold_n: float
    is_unloaded: bool
    axial_stiffness_n_per_um: float
    zero_load_stiffness_n_per_um: float
    operating_contact_angle_deg: float
    contact_angle_shift_deg: float
    effective_moment_span_mm: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'arrangement': self.arrangement, 'pitch_diameter_mm': round(self.pitch_diameter_mm, 3),
            'axial_stiffness_factor_ka_n_mm1p5': round(self.axial_stiffness_factor_ka_n_mm1p5, 2),
            'initial_preload_deflection_um': round(self.initial_preload_deflection_um, 4),
            'axial_deflection_um': round(self.axial_deflection_um, 4),
            'loaded_bearing_force_n': round(self.loaded_bearing_force_n, 2),
            'relieved_bearing_force_n': round(self.relieved_bearing_force_n, 2),
            'unloading_threshold_n': round(self.unloading_threshold_n, 2),
            'is_unloaded': self.is_unloaded,
            'axial_stiffness_n_per_um': round(self.axial_stiffness_n_per_um, 3),
            'zero_load_stiffness_n_per_um': round(self.zero_load_stiffness_n_per_um, 3),
            'operating_contact_angle_deg': round(self.operating_contact_angle_deg, 4),
            'contact_angle_shift_deg': round(self.contact_angle_shift_deg, 4),
            'effective_moment_span_mm': round(self.effective_moment_span_mm, 3),
        }


@dataclass(frozen=True)
class ISO281LifeResult:
    """ISO 281 basic and modified rating life summary."""

    speed_rpm: float
    equivalent_load_kn: float
    reference_viscosity_nu1_cst: float
    operating_viscosity_nu_cst: float
    viscosity_ratio_kappa: float
    contamination_factor_ec: float
    a_iso: float
    l10_mrev: float
    l10h_hours: float
    l10m_mrev: float
    l10mh_hours: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'speed_rpm': round(self.speed_rpm, 2), 'equivalent_load_kn': round(self.equivalent_load_kn, 4),
            'reference_viscosity_nu1_cst': round(self.reference_viscosity_nu1_cst, 3),
            'operating_viscosity_nu_cst': round(self.operating_viscosity_nu_cst, 3),
            'viscosity_ratio_kappa': round(self.viscosity_ratio_kappa, 4),
            'contamination_factor_ec': round(self.contamination_factor_ec, 4),
            'a_iso': round(self.a_iso, 4), 'l10_mrev': round(self.l10_mrev, 3),
            'l10h_hours': round(self.l10h_hours, 1), 'l10m_mrev': round(self.l10m_mrev, 3),
            'l10mh_hours': round(self.l10mh_hours, 1),
        }


@dataclass(frozen=True)
class ThermalClearanceResult:
    """Differential thermal growth, interference fit clearance loss & preload surge."""

    delta_t_inner_minus_outer_c: float
    fit_clearance_loss_um: float
    thermal_clearance_loss_um: float
    operating_radial_clearance_um: float
    thermal_axial_deflection_um: float
    thermal_preload_force_n: float
    preload_surge_ratio: float
    thermal_surge_warning: bool
    warning_reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            'delta_t_inner_minus_outer_c': round(self.delta_t_inner_minus_outer_c, 3),
            'fit_clearance_loss_um': round(self.fit_clearance_loss_um, 3),
            'thermal_clearance_loss_um': round(self.thermal_clearance_loss_um, 3),
            'operating_radial_clearance_um': round(self.operating_radial_clearance_um, 3),
            'thermal_axial_deflection_um': round(self.thermal_axial_deflection_um, 3),
            'thermal_preload_force_n': round(self.thermal_preload_force_n, 2),
            'preload_surge_ratio': round(self.preload_surge_ratio, 4),
            'thermal_surge_warning': self.thermal_surge_warning, 'warning_reason': self.warning_reason,
        }


@dataclass(frozen=True)
class BearingSystemResult:
    """Combined duplex preload, ISO 281 modified life & thermal clearance summary."""

    preload: DuplexPreloadResult
    life: ISO281LifeResult
    thermal: ThermalClearanceResult

    def to_dict(self) -> dict[str, Any]:
        return {
            'preload': self.preload.to_dict(),
            'life': self.life.to_dict(),
            'thermal': self.thermal.to_dict(),
        }


def _validate_spec(spec: DuplexBearingSpec) -> tuple[float, float, float, float, float]:
    bore = _pos(spec.bore_mm, 'bore_mm')
    od = _pos(spec.outer_diameter_mm, 'outer_diameter_mm')
    if od <= bore:
        raise ValueError(f'outer_diameter_mm ({od}) must exceed bore_mm ({bore}).')
    dw = _pos(spec.ball_diameter_mm, 'ball_diameter_mm')
    if dw >= 0.5 * (od - bore):
        raise ValueError(f'ball_diameter_mm ({dw}) must be < 0.5 * (outer_diameter - bore).')
    z = _pos_int(spec.num_balls, 'num_balls', minimum=3)
    alpha_deg = _pos(spec.contact_angle_deg, 'contact_angle_deg')
    if not (5.0 <= alpha_deg <= 55.0):
        raise ValueError(f'contact_angle_deg must be in [5, 55], got {alpha_deg}.')
    if spec.arrangement not in VALID_ARRANGEMENTS:
        raise ValueError(f'arrangement must be one of {VALID_ARRANGEMENTS}, got {spec.arrangement!r}.')
    _pos(spec.bearing_spacing_mm, 'bearing_spacing_mm', allow_zero=True)
    _pos(spec.dynamic_capacity_c_kn, 'dynamic_capacity_c_kn')
    _pos(spec.fatigue_limit_cu_kn, 'fatigue_limit_cu_kn')
    _pos(spec.curvature_sum_b, 'curvature_sum_b')
    fp0 = _pos(spec.preload_force_n, 'preload_force_n')
    _pos(spec.steel_cte_per_c, 'steel_cte_per_c')

    dm = 0.5 * (bore + od)
    alpha_rad = math.radians(alpha_deg)
    # Steel-on-steel Hertzian point-contact axial stiffness factor K_a [N / mm^(3/2)]
    k_n = 1.15e5 * math.sqrt(dw)
    ka = z * k_n * (math.sin(alpha_rad) ** 2.5)
    return dm, dw, alpha_rad, fp0, ka


def analyze_duplex_bearing_preload(
    spec: DuplexBearingSpec,
    *,
    external_axial_load_n: float = 0.0,
) -> DuplexPreloadResult:
    """Solve Hertzian axial load sharing, stiffness, contact angle shift & unloading."""
    dm, dw, alpha0, fp0, ka = _validate_spec(spec)
    fa = _pos(external_axial_load_n, 'external_axial_load_n', allow_zero=True)

    delta0 = (fp0 / ka) ** (2.0 / 3.0)
    fa_unload = 2.0 * math.sqrt(2.0) * fp0

    if fa == 0.0:
        da = 0.0
    elif fa >= fa_unload:
        # Relieved bearing fully unloaded: K_a * (delta0 + da)^(3/2) = fa
        da = (fa / ka) ** (2.0 / 3.0) - delta0
    else:
        # Solve K_a * ((delta0 + da)^1.5 - (delta0 - da)^1.5) = fa on [0, delta0]
        lo, hi = 0.0, delta0
        for _ in range(60):
            mid = 0.5 * (lo + hi)
            f_mid = ka * ((delta0 + mid) ** 1.5 - (delta0 - mid) ** 1.5)
            if f_mid < fa:
                lo = mid
            else:
                hi = mid
        da = 0.5 * (lo + hi)

    d1 = delta0 + da
    d2 = max(delta0 - da, 0.0)
    f1 = ka * (d1 ** 1.5)
    f2 = ka * (d2 ** 1.5)
    is_unloaded = fa >= fa_unload

    # Instantaneous axial stiffness dFa/d(da) in N/mm -> N/um (* 1e-3)
    k_a_n_mm = 1.5 * ka * (math.sqrt(d1) + (math.sqrt(d2) if d2 > 0.0 else 0.0))
    k_a0_n_mm = 3.0 * ka * math.sqrt(delta0)

    # Operating contact angle shift under axial deflection
    cos_op = math.cos(alpha0) / (1.0 + d1 / (spec.curvature_sum_b * dw))
    cos_op = float(np.clip(cos_op, math.cos(math.radians(60.0)), math.cos(alpha0)))
    alpha_op_deg = math.degrees(math.acos(cos_op))

    # Effective pressure-cone moment span: DB diverges (+2*a_c), DF converges (-2*a_c)
    a_c = 0.5 * dm * math.tan(alpha0)
    span = spec.bearing_spacing_mm + 2.0 * a_c if spec.arrangement == 'DB' else max(
        spec.bearing_spacing_mm - 2.0 * a_c, 0.0
    )

    return DuplexPreloadResult(
        arrangement=spec.arrangement, pitch_diameter_mm=dm, axial_stiffness_factor_ka_n_mm1p5=ka,
        initial_preload_deflection_um=delta0 * 1e3, axial_deflection_um=da * 1e3,
        loaded_bearing_force_n=f1, relieved_bearing_force_n=f2, unloading_threshold_n=fa_unload,
        is_unloaded=is_unloaded, axial_stiffness_n_per_um=k_a_n_mm * 1e-3,
        zero_load_stiffness_n_per_um=k_a0_n_mm * 1e-3, operating_contact_angle_deg=alpha_op_deg,
        contact_angle_shift_deg=alpha_op_deg - spec.contact_angle_deg, effective_moment_span_mm=span,
    )


def _iso281_a_iso_ball(kappa: float, ec_cu_over_p: float) -> float:
    """ISO 281 Table 4 / Eq. (32) life modification factor a_ISO for radial/angular ball bearings."""
    k = float(np.clip(kappa, 0.1, 4.0))
    if k < 0.4:
        c1, c2 = 1.1432, 0.8395
    elif k < 1.0:
        c1, c2 = 1.9687, 0.4150
    else:
        c1, c2 = 2.2385, 0.1720
    coeff = max(2.5671 - c1 / (k ** c2), 1e-6)
    bracket = 1.0 - (coeff ** 0.83) * (max(ec_cu_over_p, 0.0) ** (1.0 / 3.0))
    if bracket <= 0.0:
        return 50.0
    val = 0.1 * (bracket ** -9.3)
    return float(min(max(val, 0.1), 50.0))


def compute_iso281_modified_life(
    spec: DuplexBearingSpec,
    *,
    speed_rpm: float,
    radial_load_kn: float,
    axial_load_kn: float = 0.0,
    operating_viscosity_cst: float = 18.0,
    contamination_factor_ec: float = 0.6,
    radial_factor_x: float = 0.56,
    axial_factor_y: float = 1.45,
) -> ISO281LifeResult:
    """Compute ISO 281 basic (L10/L10h) and modified (L10m/L10mh) rating life."""
    dm, _, _, _, _ = _validate_spec(spec)
    n_rpm = _pos(speed_rpm, 'speed_rpm')
    fr = _pos(radial_load_kn, 'radial_load_kn', allow_zero=True)
    fa = _pos(axial_load_kn, 'axial_load_kn', allow_zero=True)
    if fr == 0.0 and fa == 0.0:
        raise ValueError('At least one of radial_load_kn or axial_load_kn must be > 0.')
    nu = _pos(operating_viscosity_cst, 'operating_viscosity_cst')
    ec = _pos(contamination_factor_ec, 'contamination_factor_ec', allow_zero=True)
    if ec > 1.0:
        raise ValueError(f'contamination_factor_ec must be in [0, 1], got {ec}.')
    x_fac = _pos(radial_factor_x, 'radial_factor_x')
    y_fac = _pos(axial_factor_y, 'axial_factor_y')

    p_eq = max(fr, x_fac * fr + y_fac * fa)
    l10 = (spec.dynamic_capacity_c_kn / p_eq) ** 3.0
    l10h = (1.0e6 / (60.0 * n_rpm)) * l10

    # ISO 281 Annex A reference kinematic viscosity nu_1 [mm^2/s = cSt]
    nu1 = (45000.0 * (n_rpm ** -0.83) * (dm ** -0.5)) if n_rpm < 1000.0 else (
        4500.0 * (n_rpm ** -0.5) * (dm ** -0.5)
    )
    kappa = nu / nu1
    a_iso = _iso281_a_iso_ball(kappa, ec * spec.fatigue_limit_cu_kn / p_eq)
    l10m = a_iso * l10
    l10mh = a_iso * l10h

    return ISO281LifeResult(
        speed_rpm=n_rpm, equivalent_load_kn=p_eq, reference_viscosity_nu1_cst=nu1,
        operating_viscosity_nu_cst=nu, viscosity_ratio_kappa=kappa, contamination_factor_ec=ec,
        a_iso=a_iso, l10_mrev=l10, l10h_hours=l10h, l10m_mrev=l10m, l10mh_hours=l10mh,
    )


def analyze_bearing_thermal_clearance(
    spec: DuplexBearingSpec,
    *,
    inner_ring_temp_c: float,
    outer_ring_temp_c: float,
    initial_radial_clearance_um: float = 15.0,
    shaft_interference_um: float = 8.0,
    housing_interference_um: float = 0.0,
    shaft_expansion_factor: float = 0.80,
    housing_contraction_factor: float = 0.70,
    surge_ratio_limit: float = 2.0,
) -> ThermalClearanceResult:
    """Compute radial clearance loss from interference fits + dT and thermal preload surge."""
    dm, _, alpha0, fp0, ka = _validate_spec(spec)
    t_in = float(inner_ring_temp_c)
    t_out = float(outer_ring_temp_c)
    if not (math.isfinite(t_in) and math.isfinite(t_out)):
        raise ValueError('Ring temperatures must be finite.')
    c0_um = _pos(initial_radial_clearance_um, 'initial_radial_clearance_um', allow_zero=True)
    d_sh = _pos(shaft_interference_um, 'shaft_interference_um', allow_zero=True)
    d_hs = _pos(housing_interference_um, 'housing_interference_um', allow_zero=True)
    f_sh = _pos(shaft_expansion_factor, 'shaft_expansion_factor', allow_zero=True)
    f_hs = _pos(housing_contraction_factor, 'housing_contraction_factor', allow_zero=True)
    surge_lim = _pos(surge_ratio_limit, 'surge_ratio_limit')

    dt = t_in - t_out
    fit_loss_um = f_sh * d_sh + f_hs * d_hs
    thermal_loss_um = spec.steel_cte_per_c * dt * dm * 1e3
    c_op_um = c0_um - fit_loss_um - thermal_loss_um

    # Positive inner-outer radial growth projects into axial preload increase on angular-contact pair
    delta0_mm = (fp0 / ka) ** (2.0 / 3.0)
    radial_growth_mm = max(thermal_loss_um, 0.0) * 1e-3
    d_axial_th_mm = radial_growth_mm / (2.0 * math.tan(alpha0))
    fp_thermal = ka * ((delta0_mm + d_axial_th_mm) ** 1.5)
    surge_ratio = fp_thermal / fp0

    reasons: list[str] = []
    if c_op_um < 0.0:
        reasons.append(f'negative operating radial clearance ({c_op_um:.2f} um)')
    if surge_ratio >= surge_lim:
        reasons.append(f'preload surge ratio {surge_ratio:.2f}x >= {surge_lim:.2f}x')
    warning = bool(reasons)

    return ThermalClearanceResult(
        delta_t_inner_minus_outer_c=dt, fit_clearance_loss_um=fit_loss_um,
        thermal_clearance_loss_um=thermal_loss_um, operating_radial_clearance_um=c_op_um,
        thermal_axial_deflection_um=d_axial_th_mm * 1e3, thermal_preload_force_n=fp_thermal,
        preload_surge_ratio=surge_ratio, thermal_surge_warning=warning,
        warning_reason='; '.join(reasons) if reasons else 'ok',
    )


def analyze_bearing_system(
    spec: DuplexBearingSpec, *, speed_rpm: float, radial_load_kn: float, axial_load_kn: float,
    operating_viscosity_cst: float = 18.0, contamination_factor_ec: float = 0.6,
    inner_ring_temp_c: float = 65.0, outer_ring_temp_c: float = 55.0,
    initial_radial_clearance_um: float = 15.0, shaft_interference_um: float = 8.0,
    housing_interference_um: float = 0.0,
) -> BearingSystemResult:
    """Run full duplex preload + ISO 281 modified life + thermal clearance analysis."""
    preload = analyze_duplex_bearing_preload(spec, external_axial_load_n=axial_load_kn * 1e3)
    life = compute_iso281_modified_life(
        spec, speed_rpm=speed_rpm, radial_load_kn=radial_load_kn, axial_load_kn=axial_load_kn,
        operating_viscosity_cst=operating_viscosity_cst, contamination_factor_ec=contamination_factor_ec,
    )
    thermal = analyze_bearing_thermal_clearance(
        spec, inner_ring_temp_c=inner_ring_temp_c, outer_ring_temp_c=outer_ring_temp_c,
        initial_radial_clearance_um=initial_radial_clearance_um,
        shaft_interference_um=shaft_interference_um, housing_interference_um=housing_interference_um,
    )
    return BearingSystemResult(preload=preload, life=life, thermal=thermal)


BEARING_PRELOAD_PRESETS: dict[str, DuplexBearingSpec] = {
    'spindle_7014_db_highspeed': DuplexBearingSpec(
        bore_mm=70.0, outer_diameter_mm=110.0, ball_diameter_mm=11.112, num_balls=22,
        contact_angle_deg=15.0, arrangement='DB', bearing_spacing_mm=40.0,
        dynamic_capacity_c_kn=47.5, fatigue_limit_cu_kn=1.93, preload_force_n=900.0,
    ),
    'robot_7210_df_heavy': DuplexBearingSpec(
        bore_mm=50.0, outer_diameter_mm=90.0, ball_diameter_mm=12.7, num_balls=16,
        contact_angle_deg=40.0, arrangement='DF', bearing_spacing_mm=40.0,
        dynamic_capacity_c_kn=37.7, fatigue_limit_cu_kn=1.18, preload_force_n=1800.0,
    ),
}


def get_bearing_preload_preset(name: str) -> DuplexBearingSpec:
    """Return a named duplex angular-contact bearing preset."""
    if name not in BEARING_PRELOAD_PRESETS:
        raise KeyError(f'Unknown preset {name!r}; expected one of {sorted(BEARING_PRELOAD_PRESETS)}.')
    return BEARING_PRELOAD_PRESETS[name]


__all__ = [
    'BEARING_PRELOAD_PRESETS', 'BearingSystemResult', 'DuplexBearingSpec',
    'DuplexPreloadResult', 'ISO281LifeResult', 'ThermalClearanceResult',
    'VALID_ARRANGEMENTS', 'analyze_bearing_system', 'analyze_bearing_thermal_clearance',
    'analyze_duplex_bearing_preload', 'compute_iso281_modified_life',
    'get_bearing_preload_preset',
]
