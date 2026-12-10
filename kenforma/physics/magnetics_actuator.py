"""Magnetics — Halbach Array, Solenoid Pull-Force & Voice-Coil Motor (VCM).

Pure-Python + NumPy electromechanical magnetics engine (zero OCC, PyQt6, or
OpenGL dependencies):
  1. Permanent-magnet grade presets (``ndfeb_n52``, ``ndfeb_n42sh``,
     ``smco_28``, ``ferrite_y30``).
  2. Linear and cylindrical Halbach array peak air-gap flux density ``B_peak``
     with finite-segment ``sin(pi/M)/(pi/M)`` factor and magnetic pressure.
  3. Maxwell-stress solenoid pull force vs air gap with core saturation cap.
  4. Lorentz Voice-Coil Motor (VCM) force constant ``K_f``, motor constant
     ``K_m = K_f / sqrt(R)``, current density, and ``I^2 R`` copper loss.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any

import numpy as np

__all__ = [
    'MAGNET_GRADE_PRESETS',
    'HalbachArrayResult',
    'HalbachArraySpec',
    'SolenoidResult',
    'SolenoidSpec',
    'VoiceCoilResult',
    'VoiceCoilSpec',
    'analyze_halbach_array',
    'analyze_solenoid_actuator',
    'analyze_voice_coil_motor',
]

_MU_0 = 4.0 * math.pi * 1e-7

MAGNET_GRADE_PRESETS: dict[str, dict[str, float]] = {
    'ndfeb_n52': {'br_t': 1.44, 'mu_r': 1.05, 't_max_c': 80.0},
    'ndfeb_n42sh': {'br_t': 1.30, 'mu_r': 1.05, 't_max_c': 150.0},
    'smco_28': {'br_t': 1.07, 'mu_r': 1.05, 't_max_c': 300.0},
    'ferrite_y30': {'br_t': 0.39, 'mu_r': 1.10, 't_max_c': 250.0},
}


def _req_len_mm(val: Any, name: str, *, allow_zero: bool = False) -> float:
    if isinstance(val, (int, float, bool)) or not hasattr(val, 'to'):
        raise TypeError(f'{name} requires a length Quantity (e.g. 10.0 * mm), got {type(val).__name__}.')
    try:
        mag = float(val.to('mm').magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(mag) or (mag < 0.0 if allow_zero else mag <= 0.0):
        bound = '>= 0' if allow_zero else '> 0'
        raise ValueError(f'{name} must be finite and {bound} mm, got {val!r}.')
    return mag


def _req_float(val: Any, name: str, *, min_val: float | None = None, strict_min: bool = False) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float, np.floating, np.integer)):
        raise TypeError(f'{name} must be a real number, got {type(val).__name__}.')
    f = float(val)
    if not math.isfinite(f):
        raise ValueError(f'{name} must be finite, got {val!r}.')
    if min_val is not None:
        if strict_min and f <= min_val:
            raise ValueError(f'{name} must be > {min_val}, got {f}.')
        if not strict_min and f < min_val:
            raise ValueError(f'{name} must be >= {min_val}, got {f}.')
    return f


def _req_int(val: Any, name: str, *, min_val: int) -> int:
    if isinstance(val, bool) or not isinstance(val, (int, np.integer)):
        raise TypeError(f'{name} must be an integer, got {type(val).__name__}.')
    iv = int(val)
    if iv < min_val:
        raise ValueError(f'{name} must be >= {min_val}, got {iv}.')
    return iv


@dataclass(frozen=True)
class HalbachArraySpec:
    """Linear or cylindrical Halbach permanent-magnet array specification."""

    geometry: str = 'linear'
    magnet_grade: str = 'ndfeb_n52'
    segments_m: int = 8
    wavelength: Any = None
    magnet_thickness: Any = None
    air_gap: Any = None
    inner_radius: Any = None
    outer_radius: Any = None
    pole_pairs: int = 1


@dataclass(frozen=True)
class HalbachArrayResult:
    """Halbach array peak flux density, finite-segment factor & magnetic pressure."""

    geometry: str
    magnet_grade: str
    remanence_br_t: float
    segments_m: int
    segment_factor: float
    surface_flux_b0_t: float
    peak_gap_flux_t: float
    magnetic_pressure_kpa: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class SolenoidSpec:
    """Linear plunger solenoid pull-force & saturation specification."""

    num_turns: int
    current_a: float
    coil_resistance_ohm: float
    plunger_diameter: Any
    air_gap: Any
    core_sat_flux_t: float = 1.8
    parasitic_gap: Any = None
    leakage_factor: float = 1.15


@dataclass(frozen=True)
class SolenoidResult:
    """Solenoid flux density, core saturation flag, Maxwell pull force & power."""

    ampere_turns: float
    air_gap_mm: float
    effective_gap_mm: float
    plunger_area_mm2: float
    unsaturated_flux_t: float
    air_gap_flux_t: float
    is_saturated: bool
    pull_force_n: float
    coil_power_w: float
    force_per_watt_n_w: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class VoiceCoilSpec:
    """Lorentz Voice-Coil Motor (VCM) electromechanical specification."""

    air_gap_flux_t: float
    coil_mean_diameter: Any
    num_turns_in_gap: int
    wire_diameter: Any
    current_a: float
    coil_temp_c: float = 20.0
    max_current_density_a_mm2: float = 10.0


@dataclass(frozen=True)
class VoiceCoilResult:
    """Voice-coil motor K_f, motor constant K_m, Lorentz force & copper loss."""

    active_wire_length_m: float
    wire_area_mm2: float
    coil_resistance_ohm: float
    force_constant_kf_n_per_a: float
    motor_constant_km_n_per_sqrt_w: float
    lorentz_force_n: float
    copper_loss_w: float
    current_density_a_mm2: float
    thermal_current_ok: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def analyze_halbach_array(spec: HalbachArraySpec) -> HalbachArrayResult:
    """Compute peak air-gap flux density for a linear or cylindrical Halbach array."""
    if spec.magnet_grade not in MAGNET_GRADE_PRESETS:
        raise ValueError(f'magnet_grade must be one of {sorted(MAGNET_GRADE_PRESETS)}, got {spec.magnet_grade!r}.')
    if spec.geometry not in ('linear', 'cylindrical'):
        raise ValueError(f"geometry must be 'linear' or 'cylindrical', got {spec.geometry!r}.")

    m_seg = _req_int(spec.segments_m, 'segments_m', min_val=4)
    br = MAGNET_GRADE_PRESETS[spec.magnet_grade]['br_t']
    k_seg = math.sin(math.pi / m_seg) / (math.pi / m_seg)

    if spec.geometry == 'linear':
        if spec.wavelength is None or spec.magnet_thickness is None:
            raise ValueError('Linear Halbach array requires wavelength and magnet_thickness.')
        lam_mm = _req_len_mm(spec.wavelength, 'wavelength')
        h_mm = _req_len_mm(spec.magnet_thickness, 'magnet_thickness')
        gap_mm = _req_len_mm(spec.air_gap, 'air_gap', allow_zero=True) if spec.air_gap is not None else 0.0
        k_wave = (2.0 * math.pi) / lam_mm
        b0 = br * (1.0 - math.exp(-k_wave * h_mm)) * k_seg
        b_peak = b0 * math.exp(-k_wave * gap_mm)
    else:
        if spec.inner_radius is None or spec.outer_radius is None:
            raise ValueError('Cylindrical Halbach array requires inner_radius and outer_radius.')
        r_in = _req_len_mm(spec.inner_radius, 'inner_radius')
        r_out = _req_len_mm(spec.outer_radius, 'outer_radius')
        if r_out <= r_in:
            raise ValueError(f'outer_radius ({r_out} mm) must be > inner_radius ({r_in} mm).')
        p_pairs = _req_int(spec.pole_pairs, 'pole_pairs', min_val=1)
        if p_pairs == 1:
            b_peak = br * math.log(r_out / r_in) * k_seg
        else:
            b_peak = br * (p_pairs / (p_pairs - 1.0)) * (1.0 - ((r_in / r_out) ** (p_pairs - 1))) * k_seg
        b0 = b_peak

    p_mag_kpa = (b_peak * b_peak) / (2.0 * _MU_0) * 1e-3
    return HalbachArrayResult(
        spec.geometry, spec.magnet_grade, float(br), m_seg,
        float(k_seg), float(b0), float(b_peak), float(p_mag_kpa),
    )


def analyze_solenoid_actuator(spec: SolenoidSpec) -> SolenoidResult:
    """Compute Maxwell-stress solenoid pull force vs air gap with core saturation."""
    n_turns = _req_int(spec.num_turns, 'num_turns', min_val=1)
    i_a = _req_float(spec.current_a, 'current_a', min_val=0.0, strict_min=True)
    r_ohm = _req_float(spec.coil_resistance_ohm, 'coil_resistance_ohm', min_val=0.0, strict_min=True)
    d_p_mm = _req_len_mm(spec.plunger_diameter, 'plunger_diameter')
    g_air_mm = _req_len_mm(spec.air_gap, 'air_gap', allow_zero=True)
    b_sat = _req_float(spec.core_sat_flux_t, 'core_sat_flux_t', min_val=0.1, strict_min=True)
    g_par_mm = _req_len_mm(spec.parasitic_gap, 'parasitic_gap', allow_zero=True) if spec.parasitic_gap is not None else 0.15
    k_leak = _req_float(spec.leakage_factor, 'leakage_factor', min_val=1.0)

    g_eff_mm = max(g_air_mm + g_par_mm, 1e-3)
    mmf = float(n_turns) * i_a
    b_unsat = (_MU_0 * mmf) / (k_leak * g_eff_mm * 1e-3)
    is_sat = bool(b_unsat >= b_sat)
    b_gap = min(b_unsat, b_sat)

    area_m2 = 0.25 * math.pi * ((d_p_mm * 1e-3) ** 2)
    f_pull = (b_gap * b_gap * area_m2) / (2.0 * _MU_0)
    p_coil = i_a * i_a * r_ohm
    f_per_w = f_pull / p_coil

    return SolenoidResult(
        float(mmf), float(g_air_mm), float(g_eff_mm), float(area_m2 * 1e6),
        float(b_unsat), float(b_gap), is_sat, float(f_pull), float(p_coil), float(f_per_w),
    )


def analyze_voice_coil_motor(spec: VoiceCoilSpec) -> VoiceCoilResult:
    """Compute Lorentz Voice-Coil Motor K_f, K_m, output force & I^2 R loss."""
    b_gap = _req_float(spec.air_gap_flux_t, 'air_gap_flux_t', min_val=0.0, strict_min=True)
    d_coil_mm = _req_len_mm(spec.coil_mean_diameter, 'coil_mean_diameter')
    n_turns = _req_int(spec.num_turns_in_gap, 'num_turns_in_gap', min_val=1)
    d_wire_mm = _req_len_mm(spec.wire_diameter, 'wire_diameter')
    i_a = _req_float(spec.current_a, 'current_a', min_val=0.0, strict_min=True)
    t_c = _req_float(spec.coil_temp_c, 'coil_temp_c', min_val=-50.0)
    j_max = _req_float(spec.max_current_density_a_mm2, 'max_current_density_a_mm2', min_val=0.0, strict_min=True)

    rho_cu = 1.724e-8 * (1.0 + 0.00393 * (t_c - 20.0))
    l_wire_m = n_turns * math.pi * (d_coil_mm * 1e-3)
    a_wire_m2 = 0.25 * math.pi * ((d_wire_mm * 1e-3) ** 2)
    r_ohm = rho_cu * l_wire_m / a_wire_m2

    kf = b_gap * l_wire_m
    km = kf / math.sqrt(r_ohm)
    force_n = kf * i_a
    p_cu = i_a * i_a * r_ohm
    j_mm2 = i_a / (a_wire_m2 * 1e6)

    return VoiceCoilResult(
        float(l_wire_m), float(a_wire_m2 * 1e6), float(r_ohm),
        float(kf), float(km), float(force_n), float(p_cu),
        float(j_mm2), bool(j_mm2 <= j_max),
    )
