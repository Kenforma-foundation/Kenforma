"""Pure-Python piping & fluid control engine: ISO 5167 orifice meter & API 520/526 PRV sizing.

Zero OCC, PyQt6, OpenGL, SciPy, or NetworkX imports at module load time.

Provides:
- :class:`FluidSpec`, :data:`FLUID_PRESETS`, :func:`resolve_fluid`
- :class:`OrificeMeterResult`, :func:`analyze_orifice_meter` (ISO 5167)
- :data:`API_526_ORIFICES`, :class:`ReliefValveResult`, :func:`size_pressure_relief_valve`
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any


def _req_length_m(val: Any, name: str) -> float:
    if isinstance(val, (bool, int, float)) or not hasattr(val, 'to'):
        raise TypeError(
            f'{name} requires a length Quantity (e.g. 50.0 * mm or 2.0 * inch), '
            f'got {type(val).__name__}.'
        )
    try:
        mag = float(val.to('m').magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(mag) or mag <= 0.0:
        raise ValueError(f'{name} must be finite and > 0, got {val!r}.')
    return mag


def _req_pos_float(val: Any, name: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise TypeError(f'{name} must be a positive number, got {type(val).__name__}.')
    fval = float(val)
    if not math.isfinite(fval) or fval <= 0.0:
        raise ValueError(f'{name} must be finite and > 0, got {val!r}.')
    return fval


def _req_nonneg_float(val: Any, name: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise TypeError(f'{name} must be a non-negative number, got {type(val).__name__}.')
    fval = float(val)
    if not math.isfinite(fval) or fval < 0.0:
        raise ValueError(f'{name} must be finite and >= 0, got {val!r}.')
    return fval


@dataclass(frozen=True)
class FluidSpec:
    """Incompressible liquid density and dynamic viscosity."""

    key: str
    name: str
    density_kg_m3: float
    viscosity_pa_s: float

    def __post_init__(self) -> None:
        if self.density_kg_m3 <= 0.0:
            raise ValueError(f'{self.key}: density_kg_m3 must be > 0.')
        if self.viscosity_pa_s <= 0.0:
            raise ValueError(f'{self.key}: viscosity_pa_s must be > 0.')

    def to_dict(self) -> dict[str, Any]:
        return {
            'key': self.key,
            'name': self.name,
            'density_kg_m3': round(self.density_kg_m3, 4),
            'viscosity_pa_s': self.viscosity_pa_s,
        }


FLUID_PRESETS: dict[str, FluidSpec] = {
    'water_20c': FluidSpec('water_20c', 'Water (20 C)', 998.2, 1.002e-3),
    'water_80c': FluidSpec('water_80c', 'Water (80 C)', 971.8, 0.354e-3),
    'hydraulic_oil_iso46': FluidSpec('hydraulic_oil_iso46', 'Hydraulic Oil ISO VG 46', 870.0, 4.0e-2),
    'glycol_50_50': FluidSpec('glycol_50_50', '50/50 Ethylene Glycol-Water', 1072.0, 3.8e-3),
    'diesel': FluidSpec('diesel', 'Diesel Fuel (20 C)', 835.0, 2.5e-3),
}


def resolve_fluid(fluid: str | FluidSpec) -> FluidSpec:
    """Resolve a fluid preset name or :class:`FluidSpec`."""
    if isinstance(fluid, FluidSpec):
        return fluid
    if not isinstance(fluid, str):
        raise TypeError(
            f'fluid must be a preset name (str) or FluidSpec, got {type(fluid).__name__}.'
        )
    norm = fluid.strip().lower().replace('-', '_').replace(' ', '_')
    if norm not in FLUID_PRESETS:
        known = ', '.join(sorted(FLUID_PRESETS))
        raise KeyError(f'Unknown fluid {fluid!r}. Available: {known}.')
    return FLUID_PRESETS[norm]


# Standard API 526 effective discharge orifice areas (mm^2), letters D through T
API_526_ORIFICES: dict[str, float] = {
    'D': 71.0,
    'E': 126.5,
    'F': 198.1,
    'G': 324.5,
    'H': 506.5,
    'J': 830.3,
    'K': 1185.8,
    'L': 1840.6,
    'M': 2322.6,
    'N': 2800.0,
    'P': 4116.1,
    'Q': 7129.0,
    'R': 10322.6,
    'T': 16774.2,
}


@dataclass(frozen=True)
class OrificeMeterResult:
    """ISO 5167 sharp-edged orifice plate flow-meter sizing & loss report."""

    fluid_key: str
    pipe_diameter_mm: float
    orifice_diameter_mm: float
    beta_ratio: float
    velocity_of_approach_factor: float
    discharge_coeff: float
    pressure_drop_kpa: float
    permanent_pressure_loss_kpa: float
    volumetric_flow_m3_s: float
    volumetric_flow_lpm: float
    mass_flow_kg_s: float
    pipe_velocity_m_s: float
    pipe_reynolds: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'fluid_key': self.fluid_key,
            'pipe_diameter_mm': round(self.pipe_diameter_mm, 4),
            'orifice_diameter_mm': round(self.orifice_diameter_mm, 4),
            'beta_ratio': round(self.beta_ratio, 6),
            'velocity_of_approach_factor': round(self.velocity_of_approach_factor, 6),
            'discharge_coeff': round(self.discharge_coeff, 6),
            'pressure_drop_kpa': round(self.pressure_drop_kpa, 6),
            'permanent_pressure_loss_kpa': round(self.permanent_pressure_loss_kpa, 6),
            'volumetric_flow_m3_s': round(self.volumetric_flow_m3_s, 8),
            'volumetric_flow_lpm': round(self.volumetric_flow_lpm, 6),
            'mass_flow_kg_s': round(self.mass_flow_kg_s, 6),
            'pipe_velocity_m_s': round(self.pipe_velocity_m_s, 6),
            'pipe_reynolds': round(self.pipe_reynolds, 2),
        }


def analyze_orifice_meter(
    pipe_diameter: Any,
    orifice_diameter: Any,
    pressure_drop_kpa: float,
    fluid: str | FluidSpec = 'water_20c',
    discharge_coeff: float = 0.61,
) -> OrificeMeterResult:
    """Compute ISO 5167 orifice flow rate, Reynolds number, and permanent pressure loss."""
    d_pipe_m = _req_length_m(pipe_diameter, 'pipe_diameter')
    d_orif_m = _req_length_m(orifice_diameter, 'orifice_diameter')
    dp_kpa = _req_pos_float(pressure_drop_kpa, 'pressure_drop_kpa')
    cd = _req_pos_float(discharge_coeff, 'discharge_coeff')
    if cd > 1.0:
        raise ValueError(f'discharge_coeff must be in (0, 1], got {cd!r}.')
    spec = resolve_fluid(fluid)

    beta = d_orif_m / d_pipe_m
    if not (0.1 <= beta <= 0.75):
        raise ValueError(
            f'ISO 5167 beta ratio d/D must be in [0.1, 0.75], got {beta:.4f}.'
        )

    e_approach = 1.0 / math.sqrt(1.0 - beta ** 4)
    area_orif_m2 = 0.25 * math.pi * (d_orif_m ** 2)
    area_pipe_m2 = 0.25 * math.pi * (d_pipe_m ** 2)
    dp_pa = dp_kpa * 1000.0

    q_m3_s = cd * e_approach * area_orif_m2 * math.sqrt(2.0 * dp_pa / spec.density_kg_m3)
    q_lpm = q_m3_s * 60000.0
    m_dot = spec.density_kg_m3 * q_m3_s
    v_pipe = q_m3_s / area_pipe_m2
    re_pipe = (spec.density_kg_m3 * v_pipe * d_pipe_m) / spec.viscosity_pa_s
    perm_loss_kpa = (1.0 - (beta ** 1.9)) * dp_kpa

    return OrificeMeterResult(
        fluid_key=spec.key,
        pipe_diameter_mm=d_pipe_m * 1000.0,
        orifice_diameter_mm=d_orif_m * 1000.0,
        beta_ratio=beta,
        velocity_of_approach_factor=e_approach,
        discharge_coeff=cd,
        pressure_drop_kpa=dp_kpa,
        permanent_pressure_loss_kpa=perm_loss_kpa,
        volumetric_flow_m3_s=q_m3_s,
        volumetric_flow_lpm=q_lpm,
        mass_flow_kg_s=m_dot,
        pipe_velocity_m_s=v_pipe,
        pipe_reynolds=re_pipe,
    )


@dataclass(frozen=True)
class ReliefValveResult:
    """API 520/526 liquid pressure relief valve orifice selection & capacity report."""

    fluid_key: str
    set_pressure_kpa: float
    overpressure_pct: float
    relieving_pressure_kpa: float
    back_pressure_kpa: float
    differential_pressure_kpa: float
    kd: float
    required_flow_lpm: float
    required_area_mm2: float
    selected_orifice_letter: str
    selected_orifice_area_mm2: float
    actual_capacity_lpm: float
    capacity_margin_pct: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'fluid_key': self.fluid_key,
            'set_pressure_kpa': round(self.set_pressure_kpa, 4),
            'overpressure_pct': round(self.overpressure_pct, 4),
            'relieving_pressure_kpa': round(self.relieving_pressure_kpa, 4),
            'back_pressure_kpa': round(self.back_pressure_kpa, 4),
            'differential_pressure_kpa': round(self.differential_pressure_kpa, 4),
            'kd': round(self.kd, 4),
            'required_flow_lpm': round(self.required_flow_lpm, 4),
            'required_area_mm2': round(self.required_area_mm2, 4),
            'selected_orifice_letter': self.selected_orifice_letter,
            'selected_orifice_area_mm2': round(self.selected_orifice_area_mm2, 4),
            'actual_capacity_lpm': round(self.actual_capacity_lpm, 4),
            'capacity_margin_pct': round(self.capacity_margin_pct, 4),
        }


def size_pressure_relief_valve(
    set_pressure_kpa: float,
    back_pressure_kpa: float,
    required_flow_lpm: float,
    fluid: str | FluidSpec = 'water_20c',
    kd: float = 0.65,
    overpressure_pct: float = 10.0,
) -> ReliefValveResult:
    """Size a liquid pressure relief valve per API 520 and select an API 526 letter orifice."""
    p_set = _req_pos_float(set_pressure_kpa, 'set_pressure_kpa')
    p_back = _req_nonneg_float(back_pressure_kpa, 'back_pressure_kpa')
    q_req_lpm = _req_pos_float(required_flow_lpm, 'required_flow_lpm')
    kd_val = _req_pos_float(kd, 'kd')
    if kd_val > 1.0:
        raise ValueError(f'kd must be in (0, 1], got {kd_val!r}.')
    over_pct = _req_nonneg_float(overpressure_pct, 'overpressure_pct')
    spec = resolve_fluid(fluid)

    p1_kpa = p_set * (1.0 + over_pct / 100.0)
    if p_back >= p1_kpa:
        raise ValueError(
            f'back_pressure_kpa ({p_back:.3f}) must be < relieving_pressure_kpa ({p1_kpa:.3f}).'
        )
    dp_kpa = p1_kpa - p_back
    dp_pa = dp_kpa * 1000.0

    q_m3_s = q_req_lpm / 60000.0
    a_req_m2 = q_m3_s / (kd_val * math.sqrt(2.0 * dp_pa / spec.density_kg_m3))
    a_req_mm2 = a_req_m2 * 1e6

    selected_letter: str | None = None
    selected_area_mm2 = 0.0
    for letter, area_mm2 in API_526_ORIFICES.items():
        if area_mm2 >= a_req_mm2:
            selected_letter = letter
            selected_area_mm2 = area_mm2
            break

    if selected_letter is None:
        max_area = API_526_ORIFICES['T']
        raise ValueError(
            f'Required orifice area {a_req_mm2:.2f} mm^2 exceeds largest API 526 '
            f'orifice T ({max_area:.2f} mm^2); specify multiple relief valves.'
        )

    actual_cap_lpm = q_req_lpm * (selected_area_mm2 / a_req_mm2)
    margin_pct = ((selected_area_mm2 / a_req_mm2) - 1.0) * 100.0

    return ReliefValveResult(
        fluid_key=spec.key,
        set_pressure_kpa=p_set,
        overpressure_pct=over_pct,
        relieving_pressure_kpa=p1_kpa,
        back_pressure_kpa=p_back,
        differential_pressure_kpa=dp_kpa,
        kd=kd_val,
        required_flow_lpm=q_req_lpm,
        required_area_mm2=a_req_mm2,
        selected_orifice_letter=selected_letter,
        selected_orifice_area_mm2=selected_area_mm2,
        actual_capacity_lpm=actual_cap_lpm,
        capacity_margin_pct=margin_pct,
    )


__all__ = [
    'FluidSpec',
    'FLUID_PRESETS',
    'resolve_fluid',
    'API_526_ORIFICES',
    'OrificeMeterResult',
    'analyze_orifice_meter',
    'ReliefValveResult',
    'size_pressure_relief_valve',
]
