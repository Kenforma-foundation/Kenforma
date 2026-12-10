"""Routing: HV EV/Grid Cu/Al Busbar Ampacity, AC Skin/Proximity, IEC 60865 & IEC 60664.

Pure Python + NumPy high-voltage busbar engineering analyzer:
- Copper (ETP C110 / OFHC) & Aluminum (6101-T6 / 1350-H19) presets
- AC skin depth, rectangular-bar skin & proximity resistance factor k_ac
- Coupled convection + radiation steady-state temperature rise & ampacity check
- IEC 60865 short-circuit peak electromagnetic force & span bending stress
- IEC 60664-1 clearance (with altitude derating) & CTI creepage verification

Zero OCC, PyQt6, or OpenGL imports.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any

import numpy as np

from kenforma.units import meter

_MU0 = 4.0e-7 * math.pi
_SIGMA_SB = 5.670374419e-8


def _length_m(value: Any, name: str) -> float:
    """Validate a Pint length Quantity and return its magnitude in meters."""
    if isinstance(value, (bool, int, float)) or not hasattr(value, 'to'):
        raise TypeError(f'{name} requires a Pint length Quantity, got {type(value).__name__}.')
    try:
        val_m = float(value.to(meter).magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(val_m) or val_m <= 0.0:
        raise ValueError(f'{name} must be finite and > 0 m, got {val_m}.')
    return val_m


@dataclass(frozen=True)
class BusbarMaterial:
    """Electrical, thermal, and mechanical properties of busbar conductor."""

    name: str
    resistivity_20c_ohm_m: float
    temp_coeff_per_c: float
    yield_strength_mpa: float
    density_kg_m3: float
    emissivity: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


BUSBAR_MATERIALS: dict[str, BusbarMaterial] = {
    'cu_etp_110': BusbarMaterial('Copper ETP C11000', 1.724e-8, 0.00393, 220.0, 8940.0, 0.35),
    'cu_ofhc': BusbarMaterial('Copper OFHC C10100', 1.707e-8, 0.00395, 200.0, 8940.0, 0.30),
    'al_6101_t6': BusbarMaterial('Aluminum 6101-T6', 2.98e-8, 0.00360, 172.0, 2700.0, 0.25),
    'al_1350_h19': BusbarMaterial('Aluminum 1350-H19', 2.826e-8, 0.00403, 145.0, 2705.0, 0.25),
}

# IEC 60664-1 CTI material-group creepage multiplier (PD2 base)
_CTI_GROUP_MULT = {'I': 1.0, 'II': 1.4, 'IIIa': 2.0, 'IIIb': 2.0}
_PD_CREEP_MULT = {1: 0.45, 2: 1.0, 3: 1.6}


def _resolve_material(material: BusbarMaterial | str) -> BusbarMaterial:
    if isinstance(material, BusbarMaterial):
        return material
    if isinstance(material, str):
        key = material.strip().lower()
        if key in BUSBAR_MATERIALS:
            return BUSBAR_MATERIALS[key]
        raise ValueError(f'Unknown material {material!r}. Available: {sorted(BUSBAR_MATERIALS)}.')
    raise TypeError(f'material must be BusbarMaterial or str, got {type(material).__name__}.')


@dataclass(frozen=True)
class HVBusbarSpec:
    """HV EV/grid rectangular busbar specification (Pint length Quantities)."""

    bar_width: Any
    bar_thickness: Any
    support_span: Any
    phase_center_spacing: Any
    rms_current_a: float
    frequency_hz: float = 0.0
    system_voltage_v: float = 800.0
    peak_short_circuit_ka: float = 25.0
    ambient_temp_c: float = 40.0
    max_temp_c: float = 105.0
    convection_h_w_m2k: float = 10.0
    altitude_m: float = 0.0
    pollution_degree: int = 2
    cti_group: str = 'II'
    material: BusbarMaterial | str = 'cu_etp_110'


@dataclass(frozen=True)
class HVBusbarResult:
    """HV busbar AC resistance, thermal rise, IEC 60865 & IEC 60664 audit."""

    material_name: str
    bar_width_mm: float
    bar_thickness_mm: float
    cross_section_mm2: float
    current_density_a_mm2: float
    frequency_hz: float
    skin_depth_mm: float | None
    ac_skin_factor: float
    ac_proximity_factor: float
    ac_resistance_uohm_m: float
    power_loss_w_m: float
    steady_temp_c: float
    temp_rise_c: float
    thermal_margin_c: float
    iec60865_peak_force_n: float
    iec60865_bending_stress_mpa: float
    short_circuit_safety_factor: float
    air_gap_mm: float
    iec60664_min_clearance_mm: float
    iec60664_min_creepage_mm: float
    is_thermal_ok: bool
    is_short_circuit_ok: bool
    is_insulation_ok: bool
    is_compliant: bool
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['warnings'] = list(self.warnings)
        return data


def _altitude_clearance_factor(altitude_m: float) -> float:
    """IEC 60664-1 Table A.2 altitude correction factor (1.0 up to 2000 m)."""
    if altitude_m <= 2000.0:
        return 1.0
    alt_pts = np.array([2000.0, 3000.0, 4000.0, 5000.0, 6000.0], dtype=float)
    fac_pts = np.array([1.00, 1.14, 1.29, 1.48, 1.70], dtype=float)
    return float(np.interp(altitude_m, alt_pts, fac_pts))


def analyze_hv_busbar(spec: HVBusbarSpec) -> HVBusbarResult:
    """Evaluate HV busbar AC skin/proximity loss, temp rise, IEC 60865 & IEC 60664."""
    if not isinstance(spec, HVBusbarSpec):
        raise TypeError(f'spec must be HVBusbarSpec, got {type(spec).__name__}.')

    mat = _resolve_material(spec.material)
    w_m = _length_m(spec.bar_width, 'bar_width')
    t_m = _length_m(spec.bar_thickness, 'bar_thickness')
    span_m = _length_m(spec.support_span, 'support_span')
    pitch_m = _length_m(spec.phase_center_spacing, 'phase_center_spacing')

    i_rms = float(spec.rms_current_a)
    freq = float(spec.frequency_hz)
    v_sys = float(spec.system_voltage_v)
    i_pk_ka = float(spec.peak_short_circuit_ka)
    t_amb, t_max = float(spec.ambient_temp_c), float(spec.max_temp_c)
    h_conv = float(spec.convection_h_w_m2k)
    alt_m = float(spec.altitude_m)

    if not (math.isfinite(i_rms) and i_rms > 0.0 and math.isfinite(freq) and freq >= 0.0):
        raise ValueError('rms_current_a must be > 0 and frequency_hz must be >= 0.')
    if not (math.isfinite(v_sys) and v_sys > 0.0 and math.isfinite(i_pk_ka) and i_pk_ka >= 0.0):
        raise ValueError('system_voltage_v must be > 0 and peak_short_circuit_ka >= 0.')
    if not (t_max > t_amb and h_conv > 0.0 and alt_m >= 0.0):
        raise ValueError('max_temp_c > ambient_temp_c, convection_h > 0, and altitude_m >= 0 required.')
    if spec.pollution_degree not in _PD_CREEP_MULT:
        raise ValueError(f'pollution_degree must be 1, 2, or 3, got {spec.pollution_degree!r}.')
    if spec.cti_group not in _CTI_GROUP_MULT:
        raise ValueError(f'cti_group must be one of {sorted(_CTI_GROUP_MULT)}, got {spec.cti_group!r}.')

    air_gap_m = pitch_m - t_m
    if air_gap_m <= 0.0:
        raise ValueError('phase_center_spacing must exceed bar_thickness (positive air gap required).')

    area_m2 = w_m * t_m
    perim_m = 2.0 * (w_m + t_m)
    area_mm2 = area_m2 * 1e6

    # Iterative thermal-electrical steady-state convergence
    t_bar = t_amb + 25.0
    skin_depth_m: float | None = None
    k_skin = 1.0
    k_prox = 1.0
    r_ac_per_m = 0.0
    p_loss_m = 0.0
    for _ in range(25):
        rho_t = mat.resistivity_20c_ohm_m * (1.0 + mat.temp_coeff_per_c * (t_bar - 20.0))
        r_dc = rho_t / area_m2
        if freq > 0.0:
            skin_depth_m = math.sqrt(rho_t / (math.pi * _MU0 * freq))
            xi = t_m / (2.0 * skin_depth_m)
            # Smooth rectangular bar skin & proximity resistance factors
            k_skin = 1.0 + (xi ** 4) / (3.0 + 0.5 * (xi ** 3)) if xi < 2.0 else xi + 0.25
            prox_arg = min(1.0, (t_m / pitch_m) ** 2)
            k_prox = 1.0 + 0.65 * prox_arg * (xi ** 2) / (1.0 + 0.35 * (xi ** 2))
        else:
            skin_depth_m, k_skin, k_prox = None, 1.0, 1.0
        r_ac_per_m = r_dc * k_skin * k_prox
        p_loss_m = (i_rms ** 2) * r_ac_per_m
        t_mean_k = 0.5 * (t_bar + t_amb) + 273.15
        h_rad = 4.0 * mat.emissivity * _SIGMA_SB * (t_mean_k ** 3)
        t_new = t_amb + p_loss_m / ((h_conv + h_rad) * perim_m)
        if abs(t_new - t_bar) < 1e-4:
            t_bar = t_new
            break
        t_bar = 0.6 * t_new + 0.4 * t_bar

    # IEC 60865 short-circuit peak electromagnetic force & simply-supported bending stress
    i_pk_a = i_pk_ka * 1000.0
    f_sc_n = (_MU0 / (2.0 * math.pi)) * ((i_pk_a ** 2) * span_m) / pitch_m
    # Bending about weak axis (thickness t_m)
    w_sec_m3 = (w_m * (t_m ** 2)) / 6.0
    sigma_b_mpa = ((f_sc_n * span_m) / (8.0 * w_sec_m3)) / 1e6
    sc_sf = (mat.yield_strength_mpa / sigma_b_mpa) if sigma_b_mpa > 0.0 else 999.0

    # IEC 60664-1 minimum clearance (altitude-corrected) & creepage (PD + CTI group)
    alt_fac = _altitude_clearance_factor(alt_m)
    base_clr_mm = max(0.8, 0.0055 * v_sys + 0.5)
    min_clr_mm = base_clr_mm * alt_fac
    base_creep_mm = max(1.2, 0.005 * v_sys * _CTI_GROUP_MULT[spec.cti_group] * _PD_CREEP_MULT[spec.pollution_degree])
    min_creep_mm = max(min_clr_mm, base_creep_mm)
    air_gap_mm = air_gap_m * 1000.0

    therm_ok = t_bar <= t_max
    sc_ok = sc_sf >= 1.25
    insul_ok = air_gap_mm >= min_clr_mm

    warnings: list[str] = []
    if not therm_ok:
        warnings.append(f'Steady busbar temperature ({t_bar:.1f} C) exceeds max_temp_c ({t_max:.1f} C).')
    if not sc_ok:
        warnings.append(
            f'IEC 60865 short-circuit bending stress ({sigma_b_mpa:.1f} MPa, SF={sc_sf:.2f} < 1.25); shorten span.'
        )
    if not insul_ok:
        warnings.append(
            f'Air gap ({air_gap_mm:.2f} mm) below IEC 60664-1 min clearance ({min_clr_mm:.2f} mm).'
        )

    return HVBusbarResult(
        material_name=mat.name,
        bar_width_mm=w_m * 1000.0,
        bar_thickness_mm=t_m * 1000.0,
        cross_section_mm2=area_mm2,
        current_density_a_mm2=i_rms / area_mm2,
        frequency_hz=freq,
        skin_depth_mm=None if skin_depth_m is None else skin_depth_m * 1000.0,
        ac_skin_factor=k_skin,
        ac_proximity_factor=k_prox,
        ac_resistance_uohm_m=r_ac_per_m * 1e6,
        power_loss_w_m=p_loss_m,
        steady_temp_c=t_bar,
        temp_rise_c=t_bar - t_amb,
        thermal_margin_c=t_max - t_bar,
        iec60865_peak_force_n=f_sc_n,
        iec60865_bending_stress_mpa=sigma_b_mpa,
        short_circuit_safety_factor=sc_sf,
        air_gap_mm=air_gap_mm,
        iec60664_min_clearance_mm=min_clr_mm,
        iec60664_min_creepage_mm=min_creep_mm,
        is_thermal_ok=therm_ok,
        is_short_circuit_ok=sc_ok,
        is_insulation_ok=insul_ok,
        is_compliant=(therm_ok and sc_ok and insul_ok),
        warnings=tuple(warnings),
    )
