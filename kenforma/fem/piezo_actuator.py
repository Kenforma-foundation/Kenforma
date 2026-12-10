"""FEM v25: Piezoelectric Stack Actuator & Cantilever Bimorph Energy Harvester.

Pure Python + NumPy electromechanical piezo design engine:
- Piezoelectric material presets (PZT-5H, PZT-5A, PZT-4, PVDF film)
- Multilayer piezo stack actuator: free stroke, blocked force, loaded stroke,
  axial stiffness, capacitance, dielectric self-heating AC dissipation,
  electric-field breakdown check & resonant frequency
- Cantilever bimorph (series/parallel): composite EI, actuator tip deflection,
  first resonant frequency, matched load resistance, and coupled Erturk-Inman
  harmonic base-excitation harvested electrical power

Zero OCC, PyQt6, or OpenGL imports.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any

import numpy as np

from kenforma.units import meter

_EPS0 = 8.8541878128e-12  # F/m
_G0 = 9.80665


def _length_m(value: Any, name: str, *, allow_zero: bool = False) -> float:
    """Validate a Pint length Quantity and return its magnitude in meters."""
    if isinstance(value, (bool, int, float)) or not hasattr(value, 'to'):
        raise TypeError(f'{name} requires a Pint length Quantity, got {type(value).__name__}.')
    try:
        val_m = float(value.to(meter).magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(val_m):
        raise ValueError(f'{name} must be finite, got {val_m}.')
    if allow_zero:
        if val_m < 0.0:
            raise ValueError(f'{name} must be >= 0 m, got {val_m}.')
    elif val_m <= 0.0:
        raise ValueError(f'{name} must be > 0 m, got {val_m}.')
    return val_m


@dataclass(frozen=True)
class PiezoMaterial:
    """Piezoelectric ceramic or polymer electromechanical properties."""

    name: str
    d33_pm_v: float
    d31_pm_v: float
    eps_r: float
    tan_delta: float
    youngs_modulus_gpa: float
    density_kg_m3: float
    max_field_kv_mm: float
    curie_temp_c: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


PIEZO_MATERIALS: dict[str, PiezoMaterial] = {
    'pzt_5h': PiezoMaterial('PZT-5H (Soft)', 593.0, -274.0, 3400.0, 0.020, 60.6, 7500.0, 2.0, 195.0),
    'pzt_5a': PiezoMaterial('PZT-5A (General)', 374.0, -171.0, 1700.0, 0.020, 61.0, 7750.0, 2.0, 365.0),
    'pzt_4': PiezoMaterial('PZT-4 (Hard)', 289.0, -123.0, 1300.0, 0.004, 78.0, 7500.0, 2.5, 328.0),
    'pvdf_film': PiezoMaterial('PVDF Polymer Film', -33.0, 23.0, 12.0, 0.018, 3.0, 1780.0, 30.0, 100.0),
}


def _resolve_material(material: PiezoMaterial | str) -> PiezoMaterial:
    if isinstance(material, PiezoMaterial):
        return material
    if isinstance(material, str):
        key = material.strip().lower()
        if key in PIEZO_MATERIALS:
            return PIEZO_MATERIALS[key]
        raise ValueError(f'Unknown material {material!r}. Available: {", ".join(sorted(PIEZO_MATERIALS))}.')
    raise TypeError(f'material must be PiezoMaterial or str, got {type(material).__name__}.')


@dataclass(frozen=True)
class PiezoStackSpec:
    """Multilayer piezoelectric stack actuator specification (Pint lengths)."""

    layer_thickness: Any
    cross_section_width: Any
    cross_section_depth: Any
    n_layers: int = 100
    drive_voltage_v: float = 100.0
    drive_freq_hz: float = 100.0
    external_load_stiffness_n_m: float = 0.0
    payload_mass_kg: float = 0.0
    material: PiezoMaterial | str = 'pzt_5h'


@dataclass(frozen=True)
class PiezoStackResult:
    """Multilayer piezo stack performance, electrical load & resonance result."""

    material_name: str
    n_layers: int
    total_length_mm: float
    electric_field_kv_mm: float
    free_stroke_um: float
    loaded_stroke_um: float
    blocked_force_n: float
    axial_stiffness_n_um: float
    max_work_mj: float
    capacitance_uf: float
    rms_current_a: float
    self_heating_power_w: float
    resonant_freq_hz: float
    is_field_safe: bool
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['warnings'] = list(self.warnings)
        return data


@dataclass(frozen=True)
class PiezoBimorphSpec:
    """Cantilever piezo bimorph actuator & base-excitation energy harvester."""

    length: Any
    width: Any
    piezo_layer_thickness: Any
    substrate_thickness: Any
    substrate_modulus_gpa: float = 105.0
    substrate_density_kg_m3: float = 8500.0
    tip_mass_kg: float = 0.005
    drive_voltage_v: float = 50.0
    base_accel_g: float = 1.0
    damping_ratio: float = 0.02
    load_resistance_ohm: float | None = None
    wiring: str = 'parallel'
    material: PiezoMaterial | str = 'pzt_5h'


@dataclass(frozen=True)
class PiezoBimorphResult:
    """Cantilever bimorph deflection, resonance & harmonic harvested power."""

    material_name: str
    wiring: str
    composite_ei_nm2: float
    tip_stiffness_n_m: float
    resonant_freq_hz: float
    actuator_tip_deflection_um: float
    capacitance_nf: float
    optimal_load_resistance_ohm: float
    used_load_resistance_ohm: float
    harvested_voltage_rms_v: float
    harvested_power_mw: float
    power_density_mw_cm3: float
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['warnings'] = list(self.warnings)
        return data


def analyze_piezo_stack(spec: PiezoStackSpec) -> PiezoStackResult:
    """Analyze a multilayer piezoelectric stack actuator."""
    if not isinstance(spec, PiezoStackSpec):
        raise TypeError(f'spec must be PiezoStackSpec, got {type(spec).__name__}.')

    mat = _resolve_material(spec.material)
    t_l = _length_m(spec.layer_thickness, 'layer_thickness')
    w_m = _length_m(spec.cross_section_width, 'cross_section_width')
    b_m = _length_m(spec.cross_section_depth, 'cross_section_depth')
    if not isinstance(spec.n_layers, int) or isinstance(spec.n_layers, bool) or spec.n_layers < 1:
        raise ValueError(f'n_layers must be an int >= 1, got {spec.n_layers!r}.')

    v_drv = float(spec.drive_voltage_v)
    freq = float(spec.drive_freq_hz)
    k_ext = float(spec.external_load_stiffness_n_m)
    m_pay = float(spec.payload_mass_kg)
    if not (math.isfinite(v_drv) and v_drv > 0.0):
        raise ValueError('drive_voltage_v must be finite and > 0.')
    if not (math.isfinite(freq) and freq >= 0.0):
        raise ValueError('drive_freq_hz must be finite and >= 0.')
    if not (math.isfinite(k_ext) and k_ext >= 0.0 and math.isfinite(m_pay) and m_pay >= 0.0):
        raise ValueError('external_load_stiffness_n_m and payload_mass_kg must be >= 0.')

    length_m = spec.n_layers * t_l
    area_m2 = w_m * b_m
    e_field_kv_mm = (v_drv / t_l) * 1e-6

    d33_m_v = abs(mat.d33_pm_v) * 1e-12
    stroke_free_m = spec.n_layers * d33_m_v * v_drv
    k_a = (mat.youngs_modulus_gpa * 1e9 * area_m2) / length_m
    f_blocked = k_a * stroke_free_m
    stroke_loaded_m = stroke_free_m * (k_a / (k_a + k_ext)) if (k_a + k_ext) > 0.0 else 0.0
    max_work_mj = 0.125 * f_blocked * stroke_free_m * 1000.0

    cap_f = spec.n_layers * _EPS0 * mat.eps_r * (area_m2 / t_l)
    i_rms = (math.pi / math.sqrt(2.0)) * freq * cap_f * v_drv
    p_heat = (math.pi / 4.0) * freq * cap_f * (v_drv ** 2) * mat.tan_delta

    stack_mass = mat.density_kg_m3 * area_m2 * length_m
    m_eff = (stack_mass / 3.0) + m_pay
    f_res = (1.0 / (2.0 * math.pi)) * math.sqrt(k_a / m_eff)

    field_safe = e_field_kv_mm <= mat.max_field_kv_mm
    warnings: list[str] = []
    if not field_safe:
        warnings.append(
            f'Electric field ({e_field_kv_mm:.2f} kV/mm) exceeds {mat.name} limit ({mat.max_field_kv_mm:.2f} kV/mm).'
        )
    if freq > 0.33 * f_res:
        warnings.append(
            f'Drive frequency ({freq:.1f} Hz) exceeds 1/3 of resonance ({f_res:.1f} Hz); dynamic amplification risk.'
        )
    if p_heat > 5.0:
        warnings.append(
            f'High dielectric self-heating ({p_heat:.2f} W); active cooling required to stay below Curie {mat.curie_temp_c:.0f} C.'
        )

    return PiezoStackResult(
        material_name=mat.name,
        n_layers=spec.n_layers,
        total_length_mm=length_m * 1000.0,
        electric_field_kv_mm=e_field_kv_mm,
        free_stroke_um=stroke_free_m * 1e6,
        loaded_stroke_um=stroke_loaded_m * 1e6,
        blocked_force_n=f_blocked,
        axial_stiffness_n_um=k_a * 1e-6,
        max_work_mj=max_work_mj,
        capacitance_uf=cap_f * 1e6,
        rms_current_a=i_rms,
        self_heating_power_w=p_heat,
        resonant_freq_hz=f_res,
        is_field_safe=field_safe,
        warnings=tuple(warnings),
    )


def analyze_piezo_bimorph(spec: PiezoBimorphSpec) -> PiezoBimorphResult:
    """Analyze cantilever piezo bimorph tip deflection & harmonic harvested power."""
    if not isinstance(spec, PiezoBimorphSpec):
        raise TypeError(f'spec must be PiezoBimorphSpec, got {type(spec).__name__}.')

    mat = _resolve_material(spec.material)
    l_m = _length_m(spec.length, 'length')
    w_m = _length_m(spec.width, 'width')
    t_p = _length_m(spec.piezo_layer_thickness, 'piezo_layer_thickness')
    t_s = _length_m(spec.substrate_thickness, 'substrate_thickness', allow_zero=True)

    wiring = spec.wiring.strip().lower()
    if wiring not in ('parallel', 'series'):
        raise ValueError(f"wiring must be 'parallel' or 'series', got {spec.wiring!r}.")

    e_s = float(spec.substrate_modulus_gpa) * 1e9
    rho_s = float(spec.substrate_density_kg_m3)
    m_tip = float(spec.tip_mass_kg)
    v_drv = float(spec.drive_voltage_v)
    a_g = float(spec.base_accel_g)
    zeta = float(spec.damping_ratio)
    if not (e_s > 0.0 and rho_s > 0.0 and m_tip >= 0.0 and v_drv >= 0.0 and a_g > 0.0):
        raise ValueError('Substrate properties, tip_mass_kg, drive_voltage_v, and base_accel_g must be valid positive values.')
    if not (0.0 < zeta < 1.0):
        raise ValueError(f'damping_ratio must be in (0, 1), got {zeta}.')

    e_p = mat.youngs_modulus_gpa * 1e9
    ei = (w_m / 12.0) * (e_s * (t_s ** 3) + 2.0 * e_p * ((t_p + 0.5 * t_s) ** 3 - (0.5 * t_s) ** 3))
    k_tip = (3.0 * ei) / (l_m ** 3)

    m_per_len = w_m * (rho_s * t_s + 2.0 * mat.density_kg_m3 * t_p)
    m_eff = m_tip + (33.0 / 140.0) * m_per_len * l_m
    omega_1 = math.sqrt(k_tip / m_eff)
    f_res = omega_1 / (2.0 * math.pi)

    d31_m_v = abs(mat.d31_pm_v) * 1e-12
    # Parallel wiring puts full V across each piezo layer; series splits V/2 per layer
    v_layer = v_drv if wiring == 'parallel' else (0.5 * v_drv)
    m_piezo = e_p * d31_m_v * w_m * (t_p + t_s) * v_layer
    tip_defl_m = (m_piezo * (l_m ** 2)) / (2.0 * ei)

    c_single = _EPS0 * mat.eps_r * (w_m * l_m / t_p)
    c_p = (2.0 * c_single) if wiring == 'parallel' else (0.5 * c_single)
    theta = (1.0 if wiring == 'parallel' else 0.5) * e_p * d31_m_v * w_m * (t_p + t_s) * (1.5 / l_m)

    r_opt = 1.0 / (omega_1 * c_p)
    r_load = r_opt if spec.load_resistance_ohm is None else float(spec.load_resistance_ohm)
    if not math.isfinite(r_load) or r_load <= 0.0:
        raise ValueError('load_resistance_ohm must be finite and > 0.')

    # Coupled Erturk-Inman resonant response under harmonic base acceleration
    f0 = m_eff * (a_g * _G0)
    c_mech = 2.0 * zeta * omega_1 * m_eff
    denom = complex(0.0, omega_1 * c_mech) * complex(1.0 / r_load, omega_1 * c_p) + complex(0.0, omega_1 * (theta ** 2))
    v_amp = abs(complex(0.0, omega_1 * theta * f0) / denom)
    v_rms = v_amp / math.sqrt(2.0)
    p_harv_w = (v_rms ** 2) / r_load

    vol_cm3 = (l_m * w_m * (2.0 * t_p + t_s)) * 1e6
    p_dens_mw_cm3 = (p_harv_w * 1000.0) / vol_cm3

    warnings: list[str] = []
    e_field_kv_mm = (v_layer / t_p) * 1e-6
    if e_field_kv_mm > mat.max_field_kv_mm:
        warnings.append(
            f'Bimorph drive field ({e_field_kv_mm:.2f} kV/mm) exceeds {mat.name} limit ({mat.max_field_kv_mm:.2f} kV/mm).'
        )
    if abs(np.log10(r_load / r_opt)) > 1.0:
        warnings.append(
            f'Load resistance ({r_load:.0f} ohm) is >10x off optimal match ({r_opt:.0f} ohm); reduced harvested power.'
        )

    return PiezoBimorphResult(
        material_name=mat.name,
        wiring=wiring,
        composite_ei_nm2=ei,
        tip_stiffness_n_m=k_tip,
        resonant_freq_hz=f_res,
        actuator_tip_deflection_um=tip_defl_m * 1e6,
        capacitance_nf=c_p * 1e9,
        optimal_load_resistance_ohm=r_opt,
        used_load_resistance_ohm=r_load,
        harvested_voltage_rms_v=v_rms,
        harvested_power_mw=p_harv_w * 1000.0,
        power_density_mw_cm3=p_dens_mw_cm3,
        warnings=tuple(warnings),
    )
