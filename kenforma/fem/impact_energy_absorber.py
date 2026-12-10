"""Impact / Drop-Test Energy Absorption, Crushable Foam & Honeycomb Attenuator.

Pure-Python + NumPy cellular-solid impact attenuation engine (zero OCC, PyQt6,
or OpenGL dependencies) following Gibson & Ashby *Cellular Solids* / MIL-HDBK-304:
  1. Crushable foam & honeycomb presets (``al_honeycomb_5052``, ``pu_foam_rigid``,
     ``epp_foam_60``, ``nomex_crush``).
  2. Drop-height kinetic energy, plateau-stress crush stroke vs densification
     strain ``eps_d``, peak deceleration ``G_peak``, bottoming-out G-spike,
     and stroke safety margin.
  3. Cushion-curve optimum pad area & minimum thickness sizing for a target
     G-limit and safety factor.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any

import numpy as np

__all__ = [
    'CRUSH_MATERIAL_PRESETS',
    'CushionOptimumResult',
    'ImpactAbsorberResult',
    'ImpactAbsorberSpec',
    'analyze_impact_absorber',
    'optimize_cushion_pad',
]

_G = 9.80665

CRUSH_MATERIAL_PRESETS: dict[str, dict[str, float]] = {
    'al_honeycomb_5052': {
        'crush_stress_mpa': 2.40,
        'densification_strain': 0.78,
        'density_kg_m3': 72.0,
        'efficiency_j': 0.85,
        'rebound_coeff': 0.08,
    },
    'pu_foam_rigid': {
        'crush_stress_mpa': 0.65,
        'densification_strain': 0.70,
        'density_kg_m3': 80.0,
        'efficiency_j': 0.75,
        'rebound_coeff': 0.15,
    },
    'epp_foam_60': {
        'crush_stress_mpa': 0.42,
        'densification_strain': 0.68,
        'density_kg_m3': 60.0,
        'efficiency_j': 0.70,
        'rebound_coeff': 0.35,
    },
    'nomex_crush': {
        'crush_stress_mpa': 1.65,
        'densification_strain': 0.75,
        'density_kg_m3': 48.0,
        'efficiency_j': 0.82,
        'rebound_coeff': 0.12,
    },
}


def _req_len_mm(val: Any, name: str, *, allow_zero: bool = False) -> float:
    if isinstance(val, (int, float, bool)) or not hasattr(val, 'to'):
        raise TypeError(f'{name} requires a length Quantity (e.g. 50.0 * mm), got {type(val).__name__}.')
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


def _get_material(name: str) -> dict[str, float]:
    if name not in CRUSH_MATERIAL_PRESETS:
        raise ValueError(f'material must be one of {sorted(CRUSH_MATERIAL_PRESETS)}, got {name!r}.')
    return CRUSH_MATERIAL_PRESETS[name]


@dataclass(frozen=True)
class ImpactAbsorberSpec:
    """Drop-test / impact energy absorber pad specification."""

    material: str
    payload_mass_kg: float
    drop_height: Any
    pad_length: Any
    pad_width: Any
    pad_thickness: Any
    max_allowed_g: float = 40.0
    extra_velocity_m_s: float = 0.0
    min_stroke_margin_pct: float = 15.0


@dataclass(frozen=True)
class ImpactAbsorberResult:
    """Impact energy absorption, crush stroke, peak G & densification audit."""

    material: str
    payload_mass_kg: float
    impact_velocity_m_s: float
    kinetic_energy_j: float
    pad_area_mm2: float
    pad_thickness_mm: float
    pad_mass_kg: float
    crush_plateau_force_n: float
    usable_stroke_limit_mm: float
    usable_energy_capacity_j: float
    crush_stroke_mm: float
    crush_strain: float
    densification_strain: float
    bottomed_out: bool
    peak_deceleration_g: float
    max_allowed_g: float
    stroke_safety_factor: float
    specific_energy_kj_per_kg: float
    passes_g_limit: bool
    passes_design: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class CushionOptimumResult:
    """Cushion-curve optimal pad footprint and minimum thickness sizing."""

    material: str
    kinetic_energy_j: float
    target_g_limit: float
    optimal_area_mm2: float
    min_thickness_mm: float
    predicted_g_peak: float
    predicted_strain: float
    pad_mass_kg: float
    specific_energy_kj_per_kg: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def analyze_impact_absorber(spec: ImpactAbsorberSpec) -> ImpactAbsorberResult:
    """Evaluate drop-test crush stroke, peak deceleration G & bottoming-out margin."""
    mat = _get_material(spec.material)
    mass_kg = _req_float(spec.payload_mass_kg, 'payload_mass_kg', min_val=0.0, strict_min=True)
    h_drop_mm = _req_len_mm(spec.drop_height, 'drop_height', allow_zero=True)
    l_mm = _req_len_mm(spec.pad_length, 'pad_length')
    w_mm = _req_len_mm(spec.pad_width, 'pad_width')
    t_mm = _req_len_mm(spec.pad_thickness, 'pad_thickness')
    max_g = _req_float(spec.max_allowed_g, 'max_allowed_g', min_val=1.0, strict_min=True)
    v_extra = _req_float(spec.extra_velocity_m_s, 'extra_velocity_m_s', min_val=0.0)
    margin_pct = _req_float(spec.min_stroke_margin_pct, 'min_stroke_margin_pct', min_val=0.0)

    v_imp = math.sqrt(2.0 * _G * (h_drop_mm * 1e-3) + v_extra * v_extra)
    if v_imp <= 0.0:
        raise ValueError('Either drop_height or extra_velocity_m_s must be > 0.')
    e_k = 0.5 * mass_kg * v_imp * v_imp

    area_mm2 = l_mm * w_mm
    vol_m3 = (area_mm2 * t_mm) * 1e-9
    pad_mass_kg = vol_m3 * mat['density_kg_m3']

    f_plateau = mat['crush_stress_mpa'] * area_mm2
    eps_d = mat['densification_strain']
    eff_j = mat['efficiency_j']
    s_limit_mm = eps_d * t_mm
    e_cap = eff_j * f_plateau * (s_limit_mm * 1e-3)

    g_plateau = f_plateau / (mass_kg * _G)
    if e_k <= e_cap:
        bottomed = False
        s_mm = (e_k / max(eff_j * f_plateau, 1e-12)) * 1000.0
        eps = s_mm / t_mm
        g_peak = g_plateau
    else:
        bottomed = True
        overload = e_k / max(e_cap, 1e-12)
        eps = min(0.95, eps_d + 0.15 * (overload - 1.0))
        s_mm = eps * t_mm
        g_peak = g_plateau * (1.0 + 8.0 * ((overload - 1.0) ** 1.5))

    stroke_sf = e_cap / max(e_k, 1e-12)
    sea_kj_kg = (e_cap / max(pad_mass_kg, 1e-12)) * 1e-3
    passes_g = bool(g_peak <= max_g)
    passes = bool((not bottomed) and passes_g and stroke_sf >= (1.0 + margin_pct / 100.0))

    return ImpactAbsorberResult(
        spec.material, float(mass_kg), float(v_imp), float(e_k),
        float(area_mm2), float(t_mm), float(pad_mass_kg),
        float(f_plateau), float(s_limit_mm), float(e_cap),
        float(s_mm), float(eps), float(eps_d), bottomed,
        float(g_peak), float(max_g), float(stroke_sf), float(sea_kj_kg),
        passes_g, passes,
    )


def optimize_cushion_pad(
    material: str,
    payload_mass_kg: float,
    drop_height: Any,
    *,
    max_allowed_g: float = 40.0,
    stroke_safety_factor: float = 1.25,
) -> CushionOptimumResult:
    """Size minimum-mass crushable cushion pad area & thickness for a G-limit."""
    mat = _get_material(material)
    mass_kg = _req_float(payload_mass_kg, 'payload_mass_kg', min_val=0.0, strict_min=True)
    h_drop_mm = _req_len_mm(drop_height, 'drop_height')
    max_g = _req_float(max_allowed_g, 'max_allowed_g', min_val=1.0, strict_min=True)
    sf = _req_float(stroke_safety_factor, 'stroke_safety_factor', min_val=1.0)

    e_k = mass_kg * _G * (h_drop_mm * 1e-3)
    target_g = 0.85 * max_g
    f_target = target_g * mass_kg * _G
    area_opt_mm2 = f_target / mat['crush_stress_mpa']
    s_req_mm = (e_k / (mat['efficiency_j'] * f_target)) * 1000.0
    t_min_mm = (s_req_mm * sf) / mat['densification_strain']
    pred_strain = s_req_mm / t_min_mm

    vol_m3 = (area_opt_mm2 * t_min_mm) * 1e-9
    pad_mass_kg = vol_m3 * mat['density_kg_m3']
    e_cap = mat['efficiency_j'] * f_target * (mat['densification_strain'] * t_min_mm * 1e-3)
    sea_kj_kg = (e_cap / max(pad_mass_kg, 1e-12)) * 1e-3

    return CushionOptimumResult(
        material, float(e_k), float(max_g), float(area_opt_mm2), float(t_min_mm),
        float(target_g), float(pred_strain), float(pad_mass_kg), float(sea_kj_kg),
    )
