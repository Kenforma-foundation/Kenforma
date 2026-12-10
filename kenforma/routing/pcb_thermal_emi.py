"""Electrical v4: PCB Trace Ampacity, Thermal Via Array & EMI Shielding Attenuation.

Pure Python (zero OCC, PyQt6, or OpenGL imports at module load time) providing:
- :class:`PCBTraceResult` & :func:`analyze_pcb_trace`:
  IPC-2221 external/internal copper trace ampacity, Joule temperature rise,
  temperature-compensated DC resistance, voltage drop, and power dissipation.
- :class:`ThermalViaArrayResult` & :func:`analyze_thermal_via_array`:
  parallel plated-copper thermal via barrel resistance + optional FR4 PCB
  conduction resistance and junction-to-case ``dT``.
- :class:`EMIShieldMaterial`, :data:`EMI_SHIELD_MATERIALS`,
  :class:`EMIShieldingResult`, & :func:`analyze_emi_shielding`:
  Schelkunoff plane-wave electromagnetic shielding effectiveness
  (``SE = R + A + B`` in dB) and enclosure slot/aperture waveguide cutoff
  attenuation.
"""

from __future__ import annotations

import cmath
from dataclasses import dataclass
import math
from typing import Any

from kenforma.units import mm

_MU_0 = 4.0 * math.pi * 1e-7          # H/m
_SIGMA_CU = 5.8e7                      # S/m (annealed copper reference)
_C_LIGHT = 299_792_458.0               # m/s
_RHO_CU_20C = 1.68e-8                  # Ohm*m at 20 C
_ALPHA_CU = 0.00393                    # 1/C copper tempco
_MM_PER_MIL = 0.0254

_IPC2221_K = {'external': 0.048, 'internal': 0.024}


def _require_length_mm(value: Any, name: str, *, allow_zero: bool = False) -> float:
    if isinstance(value, (bool, int, float)) or not hasattr(value, 'to'):
        raise TypeError(
            f'{name} must be a Pint length Quantity (e.g. 1.0 * mm), '
            f'got {type(value).__name__}.'
        )
    try:
        val_mm = float(value.to(mm).magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must have length dimensionality, got {value!r}.') from exc
    if not math.isfinite(val_mm):
        raise ValueError(f'{name} must be finite, got {val_mm!r}.')
    if allow_zero:
        if val_mm < 0.0:
            raise ValueError(f'{name} must be >= 0, got {val_mm} mm.')
    elif val_mm <= 0.0:
        raise ValueError(f'{name} must be > 0, got {val_mm} mm.')
    return val_mm


def _require_positive_float(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f'{name} must be a positive number, got {type(value).__name__}.')
    val = float(value)
    if not math.isfinite(val) or val <= 0.0:
        raise ValueError(f'{name} must be positive and finite, got {val!r}.')
    return val


@dataclass(frozen=True)
class PCBTraceResult:
    """IPC-2221 copper PCB trace ampacity, resistance, and Joule heating."""

    layer: str
    width_mm: float
    thickness_mm: float
    length_mm: float
    cross_section_mil2: float
    current_a: float
    ambient_temp_c: float
    temp_rise_c: float
    trace_temp_c: float
    resistance_ohm: float
    voltage_drop_v: float
    power_loss_w: float
    max_current_10c_a: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'layer': self.layer,
            'width_mm': self.width_mm,
            'thickness_mm': self.thickness_mm,
            'length_mm': self.length_mm,
            'cross_section_mil2': self.cross_section_mil2,
            'current_a': self.current_a,
            'ambient_temp_c': self.ambient_temp_c,
            'temp_rise_c': self.temp_rise_c,
            'trace_temp_c': self.trace_temp_c,
            'resistance_ohm': self.resistance_ohm,
            'voltage_drop_v': self.voltage_drop_v,
            'power_loss_w': self.power_loss_w,
            'max_current_10c_a': self.max_current_10c_a,
        }


def analyze_pcb_trace(
    width: Any,
    thickness: Any,
    length: Any,
    current_a: float,
    *,
    layer: str = 'external',
    ambient_temp_c: float = 25.0,
) -> PCBTraceResult:
    """Compute IPC-2221 copper trace temperature rise, resistance, and V-drop."""
    w_mm = _require_length_mm(width, 'width')
    t_mm = _require_length_mm(thickness, 'thickness')
    l_mm = _require_length_mm(length, 'length')
    i_a = _require_positive_float(current_a, 'current_a')
    if isinstance(ambient_temp_c, bool) or not isinstance(ambient_temp_c, (int, float)) or not math.isfinite(float(ambient_temp_c)):
        raise ValueError(f'ambient_temp_c must be finite, got {ambient_temp_c!r}.')
    t_amb = float(ambient_temp_c)

    layer_key = str(layer).strip().lower()
    if layer_key not in _IPC2221_K:
        raise ValueError(f"layer must be 'external' or 'internal', got {layer!r}.")
    k_ipc = _IPC2221_K[layer_key]

    area_mil2 = (w_mm / _MM_PER_MIL) * (t_mm / _MM_PER_MIL)
    # IPC-2221: I = k * dT^0.44 * A_mil2^0.725
    temp_rise = (i_a / (k_ipc * (area_mil2 ** 0.725))) ** (1.0 / 0.44)
    trace_temp = t_amb + temp_rise
    max_i_10c = k_ipc * (10.0 ** 0.44) * (area_mil2 ** 0.725)

    rho = _RHO_CU_20C * (1.0 + _ALPHA_CU * (trace_temp - 20.0))
    area_m2 = (w_mm * 1e-3) * (t_mm * 1e-3)
    res_ohm = rho * (l_mm * 1e-3) / area_m2
    v_drop = i_a * res_ohm
    p_loss = i_a * i_a * res_ohm

    return PCBTraceResult(
        layer=layer_key,
        width_mm=w_mm,
        thickness_mm=t_mm,
        length_mm=l_mm,
        cross_section_mil2=area_mil2,
        current_a=i_a,
        ambient_temp_c=t_amb,
        temp_rise_c=temp_rise,
        trace_temp_c=trace_temp,
        resistance_ohm=res_ohm,
        voltage_drop_v=v_drop,
        power_loss_w=p_loss,
        max_current_10c_a=max_i_10c,
    )


@dataclass(frozen=True)
class ThermalViaArrayResult:
    """Thermal resistance and junction-to-case dT of a PCB thermal via array."""

    n_vias: int
    drill_diameter_mm: float
    plating_thickness_mm: float
    board_thickness_mm: float
    single_via_r_th_c_per_w: float
    via_array_r_th_c_per_w: float
    fr4_r_th_c_per_w: float | None
    total_r_th_c_per_w: float
    power_w: float
    delta_t_c: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'n_vias': self.n_vias,
            'drill_diameter_mm': self.drill_diameter_mm,
            'plating_thickness_mm': self.plating_thickness_mm,
            'board_thickness_mm': self.board_thickness_mm,
            'single_via_r_th_c_per_w': self.single_via_r_th_c_per_w,
            'via_array_r_th_c_per_w': self.via_array_r_th_c_per_w,
            'fr4_r_th_c_per_w': self.fr4_r_th_c_per_w,
            'total_r_th_c_per_w': self.total_r_th_c_per_w,
            'power_w': self.power_w,
            'delta_t_c': self.delta_t_c,
        }


def analyze_thermal_via_array(
    n_vias: int,
    drill_diameter: Any,
    plating_thickness: Any,
    board_thickness: Any,
    power_w: float,
    *,
    pad_area_mm2: float | None = None,
    k_copper_w_mk: float = 398.0,
    k_fr4_w_mk: float = 0.30,
) -> ThermalViaArrayResult:
    """Compute parallel plated-copper thermal via resistance and dT."""
    if isinstance(n_vias, bool) or not isinstance(n_vias, int) or n_vias < 1:
        raise ValueError(f'n_vias must be an integer >= 1, got {n_vias!r}.')
    d_mm = _require_length_mm(drill_diameter, 'drill_diameter')
    p_mm = _require_length_mm(plating_thickness, 'plating_thickness')
    t_mm = _require_length_mm(board_thickness, 'board_thickness')
    pwr = _require_positive_float(power_w, 'power_w')
    k_cu = _require_positive_float(k_copper_w_mk, 'k_copper_w_mk')
    k_fr4 = _require_positive_float(k_fr4_w_mk, 'k_fr4_w_mk')

    d_inner_mm = d_mm - 2.0 * p_mm
    if d_inner_mm <= 0.0:
        raise ValueError(
            f'2 * plating_thickness ({2.0 * p_mm:.4f} mm) must be < drill_diameter ({d_mm:.4f} mm).'
        )

    barrel_area_m2 = 0.25 * math.pi * ((d_mm * 1e-3) ** 2 - (d_inner_mm * 1e-3) ** 2)
    t_m = t_mm * 1e-3
    r_single = t_m / (k_cu * barrel_area_m2)
    r_vias = r_single / n_vias

    r_fr4: float | None = None
    if pad_area_mm2 is not None:
        pad_a = _require_positive_float(pad_area_mm2, 'pad_area_mm2')
        drill_total_mm2 = n_vias * 0.25 * math.pi * d_mm * d_mm
        net_fr4_mm2 = pad_a - drill_total_mm2
        if net_fr4_mm2 > 0.0:
            r_fr4 = t_m / (k_fr4 * (net_fr4_mm2 * 1e-6))

    if r_fr4 is not None:
        r_total = 1.0 / ((1.0 / r_vias) + (1.0 / r_fr4))
    else:
        r_total = r_vias

    return ThermalViaArrayResult(
        n_vias=n_vias,
        drill_diameter_mm=d_mm,
        plating_thickness_mm=p_mm,
        board_thickness_mm=t_mm,
        single_via_r_th_c_per_w=r_single,
        via_array_r_th_c_per_w=r_vias,
        fr4_r_th_c_per_w=r_fr4,
        total_r_th_c_per_w=r_total,
        power_w=pwr,
        delta_t_c=pwr * r_total,
    )


@dataclass(frozen=True)
class EMIShieldMaterial:
    """Electromagnetic shielding material properties relative to copper."""

    name: str
    sigma_r: float  # Conductivity relative to copper (5.8e7 S/m)
    mu_r: float     # Relative magnetic permeability


EMI_SHIELD_MATERIALS: dict[str, EMIShieldMaterial] = {
    'copper': EMIShieldMaterial(name='copper', sigma_r=1.0, mu_r=1.0),
    'aluminum': EMIShieldMaterial(name='aluminum', sigma_r=0.61, mu_r=1.0),
    'steel_mild': EMIShieldMaterial(name='steel_mild', sigma_r=0.10, mu_r=200.0),
    'mu_metal': EMIShieldMaterial(name='mu_metal', sigma_r=0.03, mu_r=20000.0),
}


@dataclass(frozen=True)
class EMIShieldingResult:
    """Schelkunoff shielding effectiveness (R + A + B) and slot cutoff audit."""

    material: str
    thickness_mm: float
    frequency_hz: float
    skin_depth_mm: float
    reflection_loss_db: float
    absorption_loss_db: float
    multiple_reflection_db: float
    wall_se_db: float
    slot_cutoff_hz: float | None
    slot_se_db: float | None
    effective_se_db: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'material': self.material,
            'thickness_mm': self.thickness_mm,
            'frequency_hz': self.frequency_hz,
            'skin_depth_mm': self.skin_depth_mm,
            'reflection_loss_db': self.reflection_loss_db,
            'absorption_loss_db': self.absorption_loss_db,
            'multiple_reflection_db': self.multiple_reflection_db,
            'wall_se_db': self.wall_se_db,
            'slot_cutoff_hz': self.slot_cutoff_hz,
            'slot_se_db': self.slot_se_db,
            'effective_se_db': self.effective_se_db,
        }


def analyze_emi_shielding(
    thickness: Any,
    frequency_hz: float,
    *,
    material: str | EMIShieldMaterial = 'aluminum',
    slot_length: Any = None,
    slot_depth: Any = None,
) -> EMIShieldingResult:
    """Compute Schelkunoff plane-wave SE = R + A + B and slot attenuation."""
    t_mm = _require_length_mm(thickness, 'thickness')
    f_hz = _require_positive_float(frequency_hz, 'frequency_hz')

    if isinstance(material, EMIShieldMaterial):
        mat = material
    else:
        key = str(material).strip().lower()
        if key not in EMI_SHIELD_MATERIALS:
            known = ', '.join(sorted(EMI_SHIELD_MATERIALS))
            raise ValueError(f'Unknown EMI shield material {material!r}. Known: {known}.')
        mat = EMI_SHIELD_MATERIALS[key]

    sigma = mat.sigma_r * _SIGMA_CU
    delta_m = 1.0 / math.sqrt(math.pi * f_hz * _MU_0 * mat.mu_r * sigma)
    delta_mm = delta_m * 1000.0
    t_over_delta = (t_mm * 1e-3) / delta_m

    # Schelkunoff plane-wave reflection, absorption, and multiple-reflection terms
    r_db = 168.1 - 10.0 * math.log10((f_hz * mat.mu_r) / mat.sigma_r)
    a_db = 8.686 * t_over_delta
    if t_over_delta > 25.0:
        b_db = 0.0
    else:
        b_mag = abs(1.0 - cmath.exp(-2.0 * complex(1.0, 1.0) * t_over_delta))
        b_db = 20.0 * math.log10(max(b_mag, 1e-12))

    wall_se = r_db + a_db + b_db

    slot_cutoff: float | None = None
    slot_se: float | None = None
    if slot_length is not None:
        l_slot_mm = _require_length_mm(slot_length, 'slot_length')
        l_slot_m = l_slot_mm * 1e-3
        slot_cutoff = _C_LIGHT / (2.0 * l_slot_m)
        wavelength_m = _C_LIGHT / f_hz
        base_slot_se = max(0.0, 20.0 * math.log10(wavelength_m / (2.0 * l_slot_m)))
        depth_bonus = 0.0
        if slot_depth is not None:
            d_slot_mm = _require_length_mm(slot_depth, 'slot_depth', allow_zero=True)
            if f_hz < slot_cutoff:
                depth_bonus = 27.3 * (d_slot_mm / l_slot_mm)
        slot_se = base_slot_se + depth_bonus
        effective_se = min(wall_se, slot_se)
    else:
        effective_se = wall_se

    return EMIShieldingResult(
        material=mat.name,
        thickness_mm=t_mm,
        frequency_hz=f_hz,
        skin_depth_mm=delta_mm,
        reflection_loss_db=r_db,
        absorption_loss_db=a_db,
        multiple_reflection_db=b_db,
        wall_se_db=wall_se,
        slot_cutoff_hz=slot_cutoff,
        slot_se_db=slot_se,
        effective_se_db=effective_se,
    )
