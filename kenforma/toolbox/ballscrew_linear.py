"""Mechanical Toolbox: Ball-Screw, Lead-Screw & Linear-Guide Sizing (ISO 3408 / ISO 14728).

Pure-Python engineering module (zero OCC, PyQt6, or OpenGL imports) providing:
1. :func:`analyze_ball_screw` — ISO 3408 ball-screw & Acme lead-screw sizing:
   Euler column buckling load (fixed-free / supported / fixed-fixed end factors),
   Euler-Bernoulli critical whirling speed (``n_cr``), ``L10`` fatigue life
   (revolutions, hours, km), driving torque, back-driving efficiency, and
   self-locking check.
2. :func:`analyze_linear_guide` — ISO 14728 profiled linear-rail carriage
   equivalent load, ``L10`` travel distance (km & hours) for ball (``p=3``) and
   roller (``p=10/3``) carriages, and static safety factor.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

from pint import Quantity

__all__ = [
    'END_SUPPORT_FACTORS',
    'BallScrewSpec',
    'BallScrewResult',
    'LinearGuideSpec',
    'LinearGuideResult',
    'analyze_ball_screw',
    'analyze_linear_guide',
]

# end_support -> (euler_buckling_k, first_bending_eigenvalue_lambda1)
END_SUPPORT_FACTORS: dict[str, tuple[float, float]] = {
    'fixed_free': (0.25, 1.875104),
    'supported_supported': (1.0, math.pi),
    'fixed_supported': (2.0, 3.926602),
    'fixed_fixed': (4.0, 4.730041),
}

VALID_ROLLING_ELEMENTS = ('ball', 'roller')


def _req_len_mm(val: Any, name: str) -> float:
    if not isinstance(val, Quantity):
        raise TypeError(f'{name} must be a length Quantity (e.g. 20.0 * mm), got {type(val).__name__}.')
    if not val.check('[length]'):
        raise TypeError(f'{name} must have [length] dimensionality, got {val.dimensionality}.')
    out = float(val.to('mm').magnitude)
    if not math.isfinite(out) or out <= 0.0:
        raise ValueError(f'{name} must be finite and > 0, got {out!r}.')
    return out


def _req_num(val: Any, name: str, *, allow_zero: bool = False) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise TypeError(f'{name} must be a real number, got {type(val).__name__}.')
    out = float(val)
    if not math.isfinite(out) or (out < 0.0 if allow_zero else out <= 0.0):
        bound = '>= 0' if allow_zero else '> 0'
        raise ValueError(f'{name} must be finite and {bound}, got {val!r}.')
    return out


def _to_rounded_dict(obj: Any, digits: int = 6) -> dict[str, Any]:
    return {
        k: (round(v, digits) if isinstance(v, float) else v)
        for k, v in obj.__dict__.items()
    }


# ---------------------------------------------------------------------------
# 1. Ball-Screw & Lead-Screw Sizing (ISO 3408)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class BallScrewSpec:
    """Validated parametric specification for a ball-screw or lead-screw axis."""

    nominal_diameter: Any
    root_diameter: Any
    lead: Any
    unsupported_length: Any
    dynamic_load_rating_ca_n: float
    end_support: str = 'fixed_supported'
    efficiency: float = 0.90
    preload_torque_nm: float = 0.0
    elastic_modulus_gpa: float = 207.0
    density_kg_m3: float = 7850.0

    def __post_init__(self) -> None:
        d_nom = _req_len_mm(self.nominal_diameter, 'nominal_diameter')
        d_root = _req_len_mm(self.root_diameter, 'root_diameter')
        if d_root >= d_nom:
            raise ValueError(f'root_diameter ({d_root} mm) must be < nominal_diameter ({d_nom} mm).')
        _req_len_mm(self.lead, 'lead')
        _req_len_mm(self.unsupported_length, 'unsupported_length')
        _req_num(self.dynamic_load_rating_ca_n, 'dynamic_load_rating_ca_n')
        if self.end_support not in END_SUPPORT_FACTORS:
            raise ValueError(
                f'end_support must be one of {tuple(END_SUPPORT_FACTORS.keys())}, got {self.end_support!r}.'
            )
        eta = _req_num(self.efficiency, 'efficiency')
        if not (0.0 < eta <= 1.0):
            raise ValueError(f'efficiency must be in (0, 1], got {eta}.')
        _req_num(self.preload_torque_nm, 'preload_torque_nm', allow_zero=True)
        _req_num(self.elastic_modulus_gpa, 'elastic_modulus_gpa')
        _req_num(self.density_kg_m3, 'density_kg_m3')


@dataclass(frozen=True)
class BallScrewResult:
    """Buckling, critical speed, ISO 3408 L10 life, torque & back-driving report."""

    end_support: str
    lead_angle_deg: float
    euler_buckling_load_n: float
    allowable_buckling_load_n: float
    buckling_safety_factor: float
    critical_speed_rpm: float
    permissible_speed_rpm: float
    speed_margin_ratio: float
    l10_revolutions: float
    l10_hours: float
    l10_km: float
    driving_torque_nm: float
    forward_efficiency: float
    back_driving_efficiency: float
    self_locking: bool
    passes_buckling: bool
    passes_speed: bool
    passes_design: bool

    def to_dict(self) -> dict[str, Any]:
        return _to_rounded_dict(self)


def analyze_ball_screw(
    spec: BallScrewSpec,
    axial_load_n: float,
    operating_rpm: float,
    *,
    is_acme_lead_screw: bool = False,
    acme_friction_coeff: float = 0.15,
) -> BallScrewResult:
    """Analyze ISO 3408 ball-screw or Acme lead-screw buckling, speed, life & torque."""
    if not isinstance(spec, BallScrewSpec):
        raise TypeError(f'spec must be BallScrewSpec, got {type(spec).__name__}.')
    f_a = _req_num(axial_load_n, 'axial_load_n')
    rpm = _req_num(operating_rpm, 'operating_rpm')
    mu_acme = _req_num(acme_friction_coeff, 'acme_friction_coeff')

    d_nom_m = _req_len_mm(spec.nominal_diameter, 'nominal_diameter') * 1e-3
    d_root_m = _req_len_mm(spec.root_diameter, 'root_diameter') * 1e-3
    lead_mm = _req_len_mm(spec.lead, 'lead')
    lead_m = lead_mm * 1e-3
    l_m = _req_len_mm(spec.unsupported_length, 'unsupported_length') * 1e-3

    e_pa = float(spec.elastic_modulus_gpa) * 1e9
    rho = float(spec.density_kg_m3)
    area_m2 = 0.25 * math.pi * d_root_m * d_root_m
    i_m4 = (math.pi * (d_root_m ** 4)) / 64.0

    k_buck, lam1 = END_SUPPORT_FACTORS[spec.end_support]
    p_cr = k_buck * (math.pi * math.pi * e_pa * i_m4) / (l_m * l_m)
    p_allow = 0.5 * p_cr
    sf_buck = p_cr / f_a

    # First bending critical speed of uniform shaft of root diameter d_root
    omega_cr = ((lam1 / l_m) ** 2) * math.sqrt((e_pa * i_m4) / (rho * area_m2))
    n_cr_rpm = (omega_cr * 60.0) / (2.0 * math.pi)
    n_perm_rpm = 0.8 * n_cr_rpm
    spd_margin = n_cr_rpm / rpm

    # ISO 3408 L10 life
    l10_revs = ((float(spec.dynamic_load_rating_ca_n) / f_a) ** 3) * 1.0e6
    l10_hours = l10_revs / (60.0 * rpm)
    l10_km = (l10_revs * lead_mm) * 1.0e-6

    lead_angle = math.atan(lead_m / (math.pi * d_nom_m))
    if is_acme_lead_screw:
        # 29-deg Acme thread (half-angle 14.5 deg)
        sec_alpha = 1.0 / math.cos(math.radians(14.5))
        mu_eff = mu_acme * sec_alpha
        tan_lam = math.tan(lead_angle)
        eta_fwd = (tan_lam * (1.0 - mu_eff * tan_lam)) / (tan_lam + mu_eff)
        self_locking = tan_lam <= mu_eff
        eta_back = 0.0 if self_locking else (tan_lam - mu_eff) / (tan_lam * (1.0 + mu_eff * tan_lam))
    else:
        eta_fwd = float(spec.efficiency)
        eta_back = max(0.0, (2.0 * eta_fwd - 1.0) / eta_fwd)
        self_locking = eta_back <= 0.0

    t_drive = (f_a * lead_m) / (2.0 * math.pi * eta_fwd) + float(spec.preload_torque_nm)
    ok_buck = sf_buck >= 2.0
    ok_spd = rpm <= n_perm_rpm
    return BallScrewResult(
        end_support=spec.end_support,
        lead_angle_deg=math.degrees(lead_angle),
        euler_buckling_load_n=p_cr,
        allowable_buckling_load_n=p_allow,
        buckling_safety_factor=sf_buck,
        critical_speed_rpm=n_cr_rpm,
        permissible_speed_rpm=n_perm_rpm,
        speed_margin_ratio=spd_margin,
        l10_revolutions=l10_revs,
        l10_hours=l10_hours,
        l10_km=l10_km,
        driving_torque_nm=t_drive,
        forward_efficiency=eta_fwd,
        back_driving_efficiency=eta_back,
        self_locking=self_locking,
        passes_buckling=ok_buck,
        passes_speed=ok_spd,
        passes_design=bool(ok_buck and ok_spd),
    )


# ---------------------------------------------------------------------------
# 2. Profiled Linear-Rail Guideway Carriage Sizing (ISO 14728-1)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LinearGuideSpec:
    """Specification for a profiled ball or roller linear-rail carriage."""

    dynamic_load_rating_c_n: float
    static_load_rating_c0_n: float
    rolling_element: str = 'ball'
    reference_life_km: float = 50.0
    load_factor_fw: float = 1.2
    min_static_sf: float = 2.0

    def __post_init__(self) -> None:
        _req_num(self.dynamic_load_rating_c_n, 'dynamic_load_rating_c_n')
        _req_num(self.static_load_rating_c0_n, 'static_load_rating_c0_n')
        if self.rolling_element not in VALID_ROLLING_ELEMENTS:
            raise ValueError(
                f'rolling_element must be one of {VALID_ROLLING_ELEMENTS}, got {self.rolling_element!r}.'
            )
        _req_num(self.reference_life_km, 'reference_life_km')
        fw = _req_num(self.load_factor_fw, 'load_factor_fw')
        if fw < 1.0:
            raise ValueError(f'load_factor_fw must be >= 1.0, got {fw}.')
        _req_num(self.min_static_sf, 'min_static_sf')


@dataclass(frozen=True)
class LinearGuideResult:
    """Linear-rail carriage equivalent load, L10 travel distance (km & hr), and static SF."""

    rolling_element: str
    life_exponent_p: float
    equivalent_load_n: float
    l10_km: float
    l10_hours: float
    static_safety_factor: float
    passes_static: bool

    def to_dict(self) -> dict[str, Any]:
        return _to_rounded_dict(self)


def analyze_linear_guide(
    spec: LinearGuideSpec,
    radial_load_n: float,
    *,
    lateral_load_n: float = 0.0,
    moment_load_nm: float = 0.0,
    moment_arm: Any = None,
    travel_speed_m_s: float = 0.5,
) -> LinearGuideResult:
    """Compute ISO 14728 linear-rail carriage equivalent load, L10 km/hr, and static SF."""
    if not isinstance(spec, LinearGuideSpec):
        raise TypeError(f'spec must be LinearGuideSpec, got {type(spec).__name__}.')
    f_r = _req_num(radial_load_n, 'radial_load_n', allow_zero=True)
    f_l = _req_num(lateral_load_n, 'lateral_load_n', allow_zero=True)
    m_nm = _req_num(moment_load_nm, 'moment_load_nm', allow_zero=True)
    v_ms = _req_num(travel_speed_m_s, 'travel_speed_m_s')

    f_moment = 0.0
    if m_nm > 0.0:
        if moment_arm is None:
            raise ValueError('moment_arm length Quantity is required when moment_load_nm > 0.')
        arm_m = _req_len_mm(moment_arm, 'moment_arm') * 1e-3
        f_moment = m_nm / arm_m

    p_raw = f_r + f_l + f_moment
    if p_raw <= 0.0:
        raise ValueError('Total applied carriage load must be > 0.')
    p_eq = float(spec.load_factor_fw) * p_raw
    p_exp = 3.0 if spec.rolling_element == 'ball' else (10.0 / 3.0)

    l10_km = float(spec.reference_life_km) * ((float(spec.dynamic_load_rating_c_n) / p_eq) ** p_exp)
    l10_hr = (l10_km * 1000.0) / (3600.0 * v_ms)
    fs_static = float(spec.static_load_rating_c0_n) / p_eq

    return LinearGuideResult(
        rolling_element=spec.rolling_element,
        life_exponent_p=p_exp,
        equivalent_load_n=p_eq,
        l10_km=l10_km,
        l10_hours=l10_hr,
        static_safety_factor=fs_static,
        passes_static=bool(fs_static >= float(spec.min_static_sf)),
    )
