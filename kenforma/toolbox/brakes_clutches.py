"""Mechanical Toolbox: Plate/Cone Clutches & Disc/Drum Brakes (Shigley Ch. 16).

Pure-Python engineering module (zero OCC, PyQt6, or OpenGL imports) providing:
1. :func:`analyze_plate_clutch` — single/multi-plate and cone friction clutches
   under uniform-wear and uniform-pressure models, with engagement energy and
   bulk/flash temperature rise.
2. :func:`analyze_disc_brake` — caliper annular-pad disc brakes (clamping force,
   braking torque, stopping time, kinetic energy, rotor bulk temperature rise).
3. :func:`analyze_drum_shoe_brake` — internal expanding-shoe drum brakes
   (self-energizing vs de-energizing shoe moments, self-locking check, total
   two-shoe braking torque).
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

from pint import Quantity

__all__ = [
    'PlateClutchSpec',
    'PlateClutchResult',
    'DiscBrakeSpec',
    'DiscBrakeResult',
    'DrumShoeBrakeSpec',
    'DrumShoeBrakeResult',
    'analyze_plate_clutch',
    'analyze_disc_brake',
    'analyze_drum_shoe_brake',
]

VALID_MODELS = ('uniform_wear', 'uniform_pressure')


def _req_len_mm(val: Any, name: str) -> float:
    if not isinstance(val, Quantity):
        raise TypeError(f'{name} must be a length Quantity (e.g. 80.0 * mm), got {type(val).__name__}.')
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
# 1. Axial Single/Multi-Plate & Cone Friction Clutch
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PlateClutchSpec:
    """Specification for an axial plate (cone_half_angle_deg=90) or cone clutch."""

    outer_radius: Any
    inner_radius: Any
    friction_coeff: float
    max_pressure_mpa: float
    num_friction_surfaces: int = 2
    cone_half_angle_deg: float = 90.0
    model: str = 'uniform_wear'

    def __post_init__(self) -> None:
        r_o = _req_len_mm(self.outer_radius, 'outer_radius')
        r_i = _req_len_mm(self.inner_radius, 'inner_radius')
        if r_i >= r_o:
            raise ValueError(f'inner_radius ({r_i} mm) must be < outer_radius ({r_o} mm).')
        _req_num(self.friction_coeff, 'friction_coeff')
        _req_num(self.max_pressure_mpa, 'max_pressure_mpa')
        _req_int(self.num_friction_surfaces, 'num_friction_surfaces', 1)
        alpha = _req_num(self.cone_half_angle_deg, 'cone_half_angle_deg')
        if not (5.0 <= alpha <= 90.0):
            raise ValueError(f'cone_half_angle_deg must be in [5, 90], got {alpha}.')
        if self.model not in VALID_MODELS:
            raise ValueError(f'model must be one of {VALID_MODELS}, got {self.model!r}.')


@dataclass(frozen=True)
class PlateClutchResult:
    """Actuation force, torque capacity, effective radius, and engagement thermal report."""

    model: str
    num_friction_surfaces: int
    cone_half_angle_deg: float
    effective_radius_mm: float
    actuation_force_n: float
    normal_force_n: float
    torque_capacity_nm: float
    max_contact_pressure_mpa: float
    friction_area_mm2: float
    engagement_energy_j: float
    engagement_time_s: float
    bulk_temp_rise_c: float
    flash_temp_rise_c: float

    def to_dict(self) -> dict[str, Any]:
        return _to_rounded_dict(self)


def analyze_plate_clutch(
    spec: PlateClutchSpec,
    *,
    inertia_kg_m2: float = 0.0,
    delta_omega_rad_s: float = 0.0,
    thermal_mass_kg: float = 2.0,
    specific_heat_j_kg_k: float = 460.0,
    thermal_effusivity_j_m2_k_s05: float = 12000.0,
) -> PlateClutchResult:
    """Compute plate/cone clutch force, torque capacity, and engagement heating."""
    if not isinstance(spec, PlateClutchSpec):
        raise TypeError(f'spec must be PlateClutchSpec, got {type(spec).__name__}.')
    j_rot = _req_num(inertia_kg_m2, 'inertia_kg_m2', allow_zero=True)
    d_omega = _req_num(delta_omega_rad_s, 'delta_omega_rad_s', allow_zero=True)
    m_th = _req_num(thermal_mass_kg, 'thermal_mass_kg')
    cp = _req_num(specific_heat_j_kg_k, 'specific_heat_j_kg_k')
    eff = _req_num(thermal_effusivity_j_m2_k_s05, 'thermal_effusivity_j_m2_k_s05')

    r_o = _req_len_mm(spec.outer_radius, 'outer_radius')
    r_i = _req_len_mm(spec.inner_radius, 'inner_radius')
    mu = float(spec.friction_coeff)
    p_a = float(spec.max_pressure_mpa)
    sin_a = math.sin(math.radians(spec.cone_half_angle_deg))

    if spec.model == 'uniform_wear':
        f_axial = 2.0 * math.pi * p_a * r_i * (r_o - r_i)
        r_eff = 0.5 * (r_o + r_i)
    else:
        f_axial = math.pi * p_a * (r_o * r_o - r_i * r_i)
        r_eff = (2.0 / 3.0) * (r_o ** 3 - r_i ** 3) / (r_o * r_o - r_i * r_i)

    f_normal = f_axial / sin_a
    torque_nm = (spec.num_friction_surfaces * mu * f_normal * r_eff) / 1000.0
    area_mm2 = spec.num_friction_surfaces * math.pi * (r_o * r_o - r_i * r_i) / sin_a

    energy_j = 0.5 * j_rot * d_omega * d_omega
    t_eng = (j_rot * d_omega / torque_nm) if (energy_j > 0.0 and torque_nm > 0.0) else 0.0
    bulk_dt = energy_j / (m_th * cp) if energy_j > 0.0 else 0.0
    # 1D semi-infinite interface flash temperature proxy: 2 * q * sqrt(t / pi) / effusivity
    if energy_j > 0.0 and t_eng > 0.0:
        q_flux = (energy_j / t_eng) / (area_mm2 * 1e-6)
        flash_dt = (2.0 * q_flux * math.sqrt(t_eng / math.pi)) / (2.0 * eff)
    else:
        flash_dt = 0.0

    return PlateClutchResult(
        model=spec.model, num_friction_surfaces=spec.num_friction_surfaces,
        cone_half_angle_deg=float(spec.cone_half_angle_deg), effective_radius_mm=r_eff,
        actuation_force_n=f_axial, normal_force_n=f_normal, torque_capacity_nm=torque_nm,
        max_contact_pressure_mpa=p_a, friction_area_mm2=area_mm2,
        engagement_energy_j=energy_j, engagement_time_s=t_eng,
        bulk_temp_rise_c=bulk_dt, flash_temp_rise_c=flash_dt,
    )


# ---------------------------------------------------------------------------
# 2. Caliper Annular-Pad Disc Brake
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DiscBrakeSpec:
    """Specification for an opposing-pad caliper disc brake."""

    outer_radius: Any
    inner_radius: Any
    pad_angle_deg: float
    friction_coeff: float
    max_pressure_mpa: float
    num_pad_pairs: int = 1
    model: str = 'uniform_wear'
    rotor_mass_kg: float = 5.0
    rotor_specific_heat_j_kg_k: float = 460.0

    def __post_init__(self) -> None:
        r_o = _req_len_mm(self.outer_radius, 'outer_radius')
        r_i = _req_len_mm(self.inner_radius, 'inner_radius')
        if r_i >= r_o:
            raise ValueError(f'inner_radius ({r_i} mm) must be < outer_radius ({r_o} mm).')
        theta = _req_num(self.pad_angle_deg, 'pad_angle_deg')
        if not (5.0 <= theta <= 180.0):
            raise ValueError(f'pad_angle_deg must be in [5, 180], got {theta}.')
        _req_num(self.friction_coeff, 'friction_coeff')
        _req_num(self.max_pressure_mpa, 'max_pressure_mpa')
        _req_int(self.num_pad_pairs, 'num_pad_pairs', 1)
        if self.model not in VALID_MODELS:
            raise ValueError(f'model must be one of {VALID_MODELS}, got {self.model!r}.')
        _req_num(self.rotor_mass_kg, 'rotor_mass_kg')
        _req_num(self.rotor_specific_heat_j_kg_k, 'rotor_specific_heat_j_kg_k')


@dataclass(frozen=True)
class DiscBrakeResult:
    """Caliper disc brake clamping force, torque, stopping time, and rotor heating."""

    model: str
    effective_radius_mm: float
    pad_clamping_force_n: float
    total_braking_torque_nm: float
    kinetic_energy_j: float
    stopping_time_s: float
    rotor_bulk_temp_rise_c: float

    def to_dict(self) -> dict[str, Any]:
        return _to_rounded_dict(self)


def analyze_disc_brake(
    spec: DiscBrakeSpec,
    *,
    inertia_kg_m2: float = 0.0,
    initial_rpm: float = 0.0,
) -> DiscBrakeResult:
    """Analyze opposing-pad caliper disc brake torque, stopping time, and rotor heating."""
    if not isinstance(spec, DiscBrakeSpec):
        raise TypeError(f'spec must be DiscBrakeSpec, got {type(spec).__name__}.')
    j_rot = _req_num(inertia_kg_m2, 'inertia_kg_m2', allow_zero=True)
    rpm = _req_num(initial_rpm, 'initial_rpm', allow_zero=True)

    r_o = _req_len_mm(spec.outer_radius, 'outer_radius')
    r_i = _req_len_mm(spec.inner_radius, 'inner_radius')
    theta_rad = math.radians(spec.pad_angle_deg)
    mu = float(spec.friction_coeff)
    p_a = float(spec.max_pressure_mpa)

    if spec.model == 'uniform_wear':
        f_pad = theta_rad * p_a * r_i * (r_o - r_i)
        r_eff = 0.5 * (r_o + r_i)
    else:
        f_pad = 0.5 * theta_rad * p_a * (r_o * r_o - r_i * r_i)
        r_eff = (2.0 / 3.0) * (r_o ** 3 - r_i ** 3) / (r_o * r_o - r_i * r_i)

    # Each pad pair has 2 opposing pads acting on the two rotor faces
    torque_nm = (2 * spec.num_pad_pairs * mu * f_pad * r_eff) / 1000.0
    omega_0 = (2.0 * math.pi * rpm) / 60.0
    ke_j = 0.5 * j_rot * omega_0 * omega_0
    t_stop = (j_rot * omega_0 / torque_nm) if (ke_j > 0.0 and torque_nm > 0.0) else 0.0
    dt_rotor = ke_j / (float(spec.rotor_mass_kg) * float(spec.rotor_specific_heat_j_kg_k))

    return DiscBrakeResult(
        model=spec.model, effective_radius_mm=r_eff, pad_clamping_force_n=f_pad,
        total_braking_torque_nm=torque_nm, kinetic_energy_j=ke_j,
        stopping_time_s=t_stop, rotor_bulk_temp_rise_c=dt_rotor,
    )


# ---------------------------------------------------------------------------
# 3. Internal Expanding-Shoe Drum Brake (Shigley Ch. 16)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DrumShoeBrakeSpec:
    """Specification for a symmetric two-shoe internal expanding drum brake."""

    drum_radius: Any
    pivot_radius: Any
    shoe_width: Any
    actuation_arm: Any
    theta_1_deg: float
    theta_2_deg: float
    friction_coeff: float
    max_pressure_mpa: float

    def __post_init__(self) -> None:
        r = _req_len_mm(self.drum_radius, 'drum_radius')
        a = _req_len_mm(self.pivot_radius, 'pivot_radius')
        _req_len_mm(self.shoe_width, 'shoe_width')
        _req_len_mm(self.actuation_arm, 'actuation_arm')
        if a >= r:
            raise ValueError(f'pivot_radius ({a} mm) must be < drum_radius ({r} mm).')
        t1 = _req_num(self.theta_1_deg, 'theta_1_deg', allow_zero=True)
        t2 = _req_num(self.theta_2_deg, 'theta_2_deg')
        if not (0.0 <= t1 < t2 <= 180.0):
            raise ValueError(f'Shoe angles must satisfy 0 <= theta_1 < theta_2 <= 180, got ({t1}, {t2}).')
        _req_num(self.friction_coeff, 'friction_coeff')
        _req_num(self.max_pressure_mpa, 'max_pressure_mpa')


@dataclass(frozen=True)
class DrumShoeBrakeResult:
    """Self-energizing vs de-energizing drum shoe moments, self-locking, and torque."""

    normal_moment_nmm: float
    friction_moment_nmm: float
    self_locking: bool
    actuation_force_n: float
    self_energizing_torque_nm: float
    de_energizing_torque_nm: float
    total_braking_torque_nm: float
    de_energizing_max_pressure_mpa: float

    def to_dict(self) -> dict[str, Any]:
        return _to_rounded_dict(self)


def analyze_drum_shoe_brake(spec: DrumShoeBrakeSpec) -> DrumShoeBrakeResult:
    """Evaluate internal expanding-shoe moments, self-locking, and two-shoe torque."""
    if not isinstance(spec, DrumShoeBrakeSpec):
        raise TypeError(f'spec must be DrumShoeBrakeSpec, got {type(spec).__name__}.')
    r = _req_len_mm(spec.drum_radius, 'drum_radius')
    a = _req_len_mm(spec.pivot_radius, 'pivot_radius')
    b = _req_len_mm(spec.shoe_width, 'shoe_width')
    c = _req_len_mm(spec.actuation_arm, 'actuation_arm')
    t1 = math.radians(spec.theta_1_deg)
    t2 = math.radians(spec.theta_2_deg)
    mu = float(spec.friction_coeff)
    p_a = float(spec.max_pressure_mpa)

    theta_a = 0.5 * math.pi if t2 >= 0.5 * math.pi else t2
    sin_ta = math.sin(theta_a)

    m_n = (p_a * b * r * a / sin_ta) * (
        0.5 * (t2 - t1) - 0.25 * (math.sin(2.0 * t2) - math.sin(2.0 * t1))
    )
    m_f = (mu * p_a * b * r / sin_ta) * (
        r * (math.cos(t1) - math.cos(t2))
        - 0.5 * a * (math.sin(t2) ** 2 - math.sin(t1) ** 2)
    )
    self_locking = m_n <= m_f
    f_act = max(0.0, (m_n - m_f) / c)
    t_self = (mu * p_a * b * r * r / sin_ta) * (math.cos(t1) - math.cos(t2)) / 1000.0

    if self_locking:
        p_de = 0.0
        t_de = 0.0
    else:
        ratio = (m_n - m_f) / (m_n + m_f)
        p_de = p_a * ratio
        t_de = t_self * ratio

    return DrumShoeBrakeResult(
        normal_moment_nmm=m_n, friction_moment_nmm=m_f, self_locking=self_locking,
        actuation_force_n=f_act, self_energizing_torque_nm=t_self,
        de_energizing_torque_nm=t_de, total_braking_torque_nm=t_self + t_de,
        de_energizing_max_pressure_mpa=p_de,
    )
