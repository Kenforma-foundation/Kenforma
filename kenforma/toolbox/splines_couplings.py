"""Mechanical Toolbox: Involute Splines (ISO 4156 / DIN 5480) & Shaft Couplings.

Pure-Python engineering module (zero OCC, PyQt6, or OpenGL imports) providing:
1. Involute spline geometry & strength (:func:`analyze_involute_spline`) per
   ISO 4156 / DIN 5480 (30°, 37.5°, and 45° pressure angles).
2. Flanged rigid coupling sizing (:func:`analyze_flanged_coupling`) covering
   bolt shear, flange bearing, and hub keyway shear/bearing checks.
3. Flexible elastomeric / jaw coupling rating (:func:`analyze_flexible_coupling`)
   covering service factor, peak torque, speed, and angular/parallel misalignment.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

from pint import Quantity

__all__ = [
    'InvoluteSplineSpec', 'InvoluteSplineResult', 'FlangedCouplingSpec', 'FlangedCouplingResult',
    'FlexibleCouplingSpec', 'FlexibleCouplingResult',
    'analyze_involute_spline', 'analyze_flanged_coupling', 'analyze_flexible_coupling',
]

# Standard ISO 4156 / DIN 5480 involute spline tooth height factors:
# pressure_angle_deg -> (addendum_factor, dedendum_factor, active_height_factor)
_SPLINE_FACTORS: dict[float, tuple[float, float, float]] = {
    30.0: (0.50, 0.60, 0.90),
    37.5: (0.45, 0.55, 0.80),
    45.0: (0.40, 0.50, 0.70),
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


def _req_num(val: Any, name: str, *, allow_zero: bool = False) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise TypeError(f'{name} must be a real number, got {type(val).__name__}.')
    out = float(val)
    if not math.isfinite(out) or (out < 0.0 if allow_zero else out <= 0.0):
        bound = '>= 0' if allow_zero else '> 0'
        raise ValueError(f'{name} must be finite and {bound}, got {val!r}.')
    return out


def _req_int(val: Any, name: str, minimum: int) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        raise TypeError(f'{name} must be an integer, got {type(val).__name__}.')
    if val < minimum:
        raise ValueError(f'{name} must be >= {minimum}, got {val}.')
    return val


def _to_rounded_dict(obj: Any, digits: int = 6) -> dict[str, Any]:
    return {
        k: (round(v, digits) if isinstance(v, float) else v)
        for k, v in obj.__dict__.items()
    }


# ---------------------------------------------------------------------------
# 1. Involute Spline (ISO 4156 / DIN 5480)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class InvoluteSplineSpec:
    """Validated parametric specification for an ISO 4156 / DIN 5480 involute spline."""

    module: Any
    z_teeth: int
    engagement_length: Any
    pressure_angle_deg: float = 30.0
    load_distribution_factor: float = 1.3

    def __post_init__(self) -> None:
        _req_len_mm(self.module, 'module')
        _req_len_mm(self.engagement_length, 'engagement_length')
        _req_int(self.z_teeth, 'z_teeth', 6)
        alpha = _req_num(self.pressure_angle_deg, 'pressure_angle_deg')
        if alpha not in _SPLINE_FACTORS:
            raise ValueError(
                f'pressure_angle_deg must be one of {tuple(_SPLINE_FACTORS.keys())}, got {alpha}.'
            )
        km = _req_num(self.load_distribution_factor, 'load_distribution_factor')
        if km < 1.0:
            raise ValueError(f'load_distribution_factor must be >= 1.0, got {km}.')

    @property
    def module_mm(self) -> float:
        return _req_len_mm(self.module, 'module')

    @property
    def engagement_length_mm(self) -> float:
        return _req_len_mm(self.engagement_length, 'engagement_length')

    @property
    def pitch_diameter_mm(self) -> float:
        return self.module_mm * self.z_teeth

    @property
    def major_diameter_mm(self) -> float:
        ha_f, _, _ = _SPLINE_FACTORS[float(self.pressure_angle_deg)]
        return self.pitch_diameter_mm + 2.0 * ha_f * self.module_mm

    @property
    def minor_diameter_mm(self) -> float:
        _, hf_f, _ = _SPLINE_FACTORS[float(self.pressure_angle_deg)]
        return self.pitch_diameter_mm - 2.0 * hf_f * self.module_mm

    @property
    def active_tooth_height_mm(self) -> float:
        _, _, hw_f = _SPLINE_FACTORS[float(self.pressure_angle_deg)]
        return hw_f * self.module_mm


@dataclass(frozen=True)
class InvoluteSplineResult:
    """Geometry, pitch-circle shear, flank bearing stress, and wear safety report."""

    module_mm: float
    z_teeth: int
    pressure_angle_deg: float
    engagement_length_mm: float
    pitch_diameter_mm: float
    major_diameter_mm: float
    minor_diameter_mm: float
    active_tooth_height_mm: float
    load_distribution_factor: float
    torque_nm: float
    tangential_force_n: float
    tooth_shear_stress_mpa: float
    flank_bearing_stress_mpa: float
    shaft_root_torsional_stress_mpa: float
    shear_safety_factor: float
    wear_safety_factor: float
    passed: bool

    def to_dict(self) -> dict[str, Any]:
        return _to_rounded_dict(self)


def analyze_involute_spline(
    spec: InvoluteSplineSpec,
    torque_nm: float,
    *,
    allowable_shear_mpa: float = 120.0,
    allowable_bearing_mpa: float = 40.0,
) -> InvoluteSplineResult:
    """Compute ISO 4156 / DIN 5480 involute spline stresses and safety factors."""
    if not isinstance(spec, InvoluteSplineSpec):
        raise TypeError(f'spec must be InvoluteSplineSpec, got {type(spec).__name__}.')
    t_nm = _req_num(torque_nm, 'torque_nm')
    allow_shear = _req_num(allowable_shear_mpa, 'allowable_shear_mpa')
    allow_bear = _req_num(allowable_bearing_mpa, 'allowable_bearing_mpa')

    m = spec.module_mm
    z = spec.z_teeth
    length = spec.engagement_length_mm
    d_p = spec.pitch_diameter_mm
    d_i = spec.minor_diameter_mm
    h_w = spec.active_tooth_height_mm
    km = float(spec.load_distribution_factor)

    f_t = (2000.0 * t_nm) / d_p
    s_p = 0.5 * math.pi * m
    tau_tooth = km * f_t / (z * length * s_p)
    sigma_flank = km * f_t / (z * length * h_w)
    tau_root = (16.0 * (1000.0 * t_nm)) / (math.pi * (d_i ** 3))

    sf_shear = allow_shear / tau_tooth
    sf_wear = allow_bear / sigma_flank
    return InvoluteSplineResult(
        module_mm=m, z_teeth=z, pressure_angle_deg=float(spec.pressure_angle_deg),
        engagement_length_mm=length, pitch_diameter_mm=d_p, major_diameter_mm=spec.major_diameter_mm,
        minor_diameter_mm=d_i, active_tooth_height_mm=h_w, load_distribution_factor=km,
        torque_nm=t_nm, tangential_force_n=f_t, tooth_shear_stress_mpa=tau_tooth,
        flank_bearing_stress_mpa=sigma_flank, shaft_root_torsional_stress_mpa=tau_root,
        shear_safety_factor=sf_shear, wear_safety_factor=sf_wear,
        passed=bool(sf_shear >= 1.0 and sf_wear >= 1.0),
    )


# ---------------------------------------------------------------------------
# 2. Flanged Rigid Coupling
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FlangedCouplingSpec:
    """Validated parametric specification for a bolted flanged rigid shaft coupling."""

    shaft_diameter: Any
    bolt_circle_diameter: Any
    bolt_diameter: Any
    num_bolts: int
    flange_thickness: Any
    hub_length: Any
    key_width: Any
    key_height: Any

    def __post_init__(self) -> None:
        d_s = _req_len_mm(self.shaft_diameter, 'shaft_diameter')
        d_bc = _req_len_mm(self.bolt_circle_diameter, 'bolt_circle_diameter')
        d_b = _req_len_mm(self.bolt_diameter, 'bolt_diameter')
        n_b = _req_int(self.num_bolts, 'num_bolts', 3)
        _req_len_mm(self.flange_thickness, 'flange_thickness')
        _req_len_mm(self.hub_length, 'hub_length')
        k_w = _req_len_mm(self.key_width, 'key_width')
        k_h = _req_len_mm(self.key_height, 'key_height')
        if d_bc <= d_s + d_b:
            raise ValueError(
                f'bolt_circle_diameter ({d_bc:.2f} mm) must exceed shaft_diameter + bolt_diameter ({d_s + d_b:.2f} mm).'
            )
        if n_b * d_b >= math.pi * d_bc:
            raise ValueError('Bolts overlap around bolt circle circumference.')
        if k_w >= d_s or k_h >= d_s:
            raise ValueError('Key dimensions must be strictly less than shaft_diameter.')


@dataclass(frozen=True)
class FlangedCouplingResult:
    """Bolt shear, flange bearing, and hub keyway stress & safety-factor report."""

    torque_nm: float
    num_bolts: int
    bolt_force_n: float
    bolt_shear_stress_mpa: float
    flange_bearing_stress_mpa: float
    key_force_n: float
    key_shear_stress_mpa: float
    key_bearing_stress_mpa: float
    bolt_shear_sf: float
    flange_bearing_sf: float
    key_shear_sf: float
    key_bearing_sf: float
    min_safety_factor: float
    governing_mode: str
    passed: bool

    def to_dict(self) -> dict[str, Any]:
        return _to_rounded_dict(self)


def analyze_flanged_coupling(
    spec: FlangedCouplingSpec,
    torque_nm: float,
    *,
    bolt_allowable_shear_mpa: float = 150.0,
    flange_allowable_bearing_mpa: float = 120.0,
    key_allowable_shear_mpa: float = 100.0,
    key_allowable_bearing_mpa: float = 120.0,
) -> FlangedCouplingResult:
    """Evaluate bolt shear, flange bearing, and hub keyway checks for a rigid coupling."""
    if not isinstance(spec, FlangedCouplingSpec):
        raise TypeError(f'spec must be FlangedCouplingSpec, got {type(spec).__name__}.')
    t_nm = _req_num(torque_nm, 'torque_nm')
    allow_bs = _req_num(bolt_allowable_shear_mpa, 'bolt_allowable_shear_mpa')
    allow_fb = _req_num(flange_allowable_bearing_mpa, 'flange_allowable_bearing_mpa')
    allow_ks = _req_num(key_allowable_shear_mpa, 'key_allowable_shear_mpa')
    allow_kb = _req_num(key_allowable_bearing_mpa, 'key_allowable_bearing_mpa')

    d_s = _req_len_mm(spec.shaft_diameter, 'shaft_diameter')
    d_bc = _req_len_mm(spec.bolt_circle_diameter, 'bolt_circle_diameter')
    d_b = _req_len_mm(spec.bolt_diameter, 'bolt_diameter')
    t_f = _req_len_mm(spec.flange_thickness, 'flange_thickness')
    l_h = _req_len_mm(spec.hub_length, 'hub_length')
    k_w = _req_len_mm(spec.key_width, 'key_width')
    k_h = _req_len_mm(spec.key_height, 'key_height')

    f_bolt = (2000.0 * t_nm) / (spec.num_bolts * d_bc)
    tau_bolt = f_bolt / (0.25 * math.pi * d_b * d_b)
    sigma_flange = f_bolt / (d_b * t_f)

    f_key = (2000.0 * t_nm) / d_s
    tau_key = f_key / (k_w * l_h)
    sigma_key = f_key / (0.5 * k_h * l_h)

    sfs = {
        'bolt_shear': allow_bs / tau_bolt,
        'flange_bearing': allow_fb / sigma_flange,
        'key_shear': allow_ks / tau_key,
        'key_bearing': allow_kb / sigma_key,
    }
    gov_mode = min(sfs, key=sfs.__getitem__)
    min_sf = sfs[gov_mode]
    return FlangedCouplingResult(
        torque_nm=t_nm, num_bolts=spec.num_bolts, bolt_force_n=f_bolt,
        bolt_shear_stress_mpa=tau_bolt, flange_bearing_stress_mpa=sigma_flange,
        key_force_n=f_key, key_shear_stress_mpa=tau_key, key_bearing_stress_mpa=sigma_key,
        bolt_shear_sf=sfs['bolt_shear'], flange_bearing_sf=sfs['flange_bearing'],
        key_shear_sf=sfs['key_shear'], key_bearing_sf=sfs['key_bearing'],
        min_safety_factor=min_sf, governing_mode=gov_mode, passed=bool(min_sf >= 1.0),
    )


# ---------------------------------------------------------------------------
# 3. Flexible Elastomeric / Jaw Coupling
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FlexibleCouplingSpec:
    """Validated rating specification for an elastomeric or jaw flexible coupling."""

    nominal_torque_nm: float
    max_peak_torque_nm: float
    max_angular_misalignment_deg: float
    max_parallel_misalignment: Any
    max_rpm: float = 3600.0
    service_factor: float = 1.5

    def __post_init__(self) -> None:
        t_nom = _req_num(self.nominal_torque_nm, 'nominal_torque_nm')
        t_pk = _req_num(self.max_peak_torque_nm, 'max_peak_torque_nm')
        if t_pk < t_nom:
            raise ValueError(f'max_peak_torque_nm ({t_pk}) must be >= nominal_torque_nm ({t_nom}).')
        _req_num(self.max_angular_misalignment_deg, 'max_angular_misalignment_deg')
        _req_len_mm(self.max_parallel_misalignment, 'max_parallel_misalignment')
        _req_num(self.max_rpm, 'max_rpm')
        sf = _req_num(self.service_factor, 'service_factor')
        if sf < 1.0:
            raise ValueError(f'service_factor must be >= 1.0, got {sf}.')


@dataclass(frozen=True)
class FlexibleCouplingResult:
    """Service-factored torque, peak load, speed, and misalignment check report."""

    operating_torque_nm: float
    design_torque_nm: float
    peak_torque_nm: float
    nominal_torque_utilization: float
    peak_torque_utilization: float
    speed_utilization: float
    angular_misalignment_ratio: float
    parallel_misalignment_ratio: float
    combined_misalignment_ratio: float
    nominal_ok: bool
    peak_ok: bool
    speed_ok: bool
    misalignment_ok: bool
    passed: bool

    def to_dict(self) -> dict[str, Any]:
        return _to_rounded_dict(self)


def analyze_flexible_coupling(
    spec: FlexibleCouplingSpec,
    operating_torque_nm: float,
    *,
    operating_rpm: float = 1800.0,
    peak_torque_nm: float | None = None,
    angular_misalignment_deg: float = 0.0,
    parallel_misalignment: Any = None,
) -> FlexibleCouplingResult:
    """Check service-factored torque, peak torque, speed, and misalignment capacity."""
    if not isinstance(spec, FlexibleCouplingSpec):
        raise TypeError(f'spec must be FlexibleCouplingSpec, got {type(spec).__name__}.')
    t_op = _req_num(operating_torque_nm, 'operating_torque_nm')
    rpm = _req_num(operating_rpm, 'operating_rpm')
    t_pk = t_op if peak_torque_nm is None else _req_num(peak_torque_nm, 'peak_torque_nm')
    ang = _req_num(angular_misalignment_deg, 'angular_misalignment_deg', allow_zero=True)
    par_mm = 0.0 if parallel_misalignment is None else _req_len_mm(
        parallel_misalignment, 'parallel_misalignment', allow_zero=True
    )
    max_par_mm = _req_len_mm(spec.max_parallel_misalignment, 'max_parallel_misalignment')

    t_des = t_op * float(spec.service_factor)
    nom_util = t_des / float(spec.nominal_torque_nm)
    pk_util = t_pk / float(spec.max_peak_torque_nm)
    spd_util = rpm / float(spec.max_rpm)
    ang_ratio = ang / float(spec.max_angular_misalignment_deg)
    par_ratio = par_mm / max_par_mm
    comb_misalign = ang_ratio + par_ratio

    nom_ok = nom_util <= 1.0
    pk_ok = pk_util <= 1.0
    spd_ok = spd_util <= 1.0
    mis_ok = comb_misalign <= 1.0
    return FlexibleCouplingResult(
        operating_torque_nm=t_op, design_torque_nm=t_des, peak_torque_nm=t_pk,
        nominal_torque_utilization=nom_util, peak_torque_utilization=pk_util,
        speed_utilization=spd_util, angular_misalignment_ratio=ang_ratio,
        parallel_misalignment_ratio=par_ratio, combined_misalignment_ratio=comb_misalign,
        nominal_ok=nom_ok, peak_ok=pk_ok, speed_ok=spd_ok, misalignment_ok=mis_ok,
        passed=bool(nom_ok and pk_ok and spd_ok and mis_ok),
    )
