"""Routing v10: High-Pressure Hydrogen Piping (ASME B31.12), Permeation & Relief-Vent.

Pure Python + NumPy high-pressure gaseous hydrogen (GH2) engineering engine:
- Real-gas Abel-Noble H2 equation of state Z = 1 + b*P/(R*T) & density up to 70+ MPa
- ASME B31.12 piping wall thickness with material performance factor H_f
- Arrhenius polymer-liner H2 permeation rate (Ncc/hr) for HDPE / PA6 / EVOH / PTFE
- Choked sonic blowdown relief-vent mass flow, jet heat release, flame length
  and NFPA 2 thermal-radiation safety clearance distance

Zero OCC, PyQt6, or OpenGL imports.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any

import numpy as np

from kenforma.units import meter, mm

_R_H2 = 4124.2          # J/(kg*K)
_B_H2 = 0.007691        # m^3/kg (Abel-Noble co-volume)
_GAMMA_H2 = 1.405
_LHV_H2_MJ_KG = 119.96  # MJ/kg
_R_UNIV = 8.3144626     # J/(mol*K)
_NCC_PER_MOL = 22414.0  # Ncc/mol at STP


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
class B3112PipeMaterial:
    """ASME B31.12 hydrogen piping material allowables & H_f performance factors."""

    name: str
    allowable_stress_mpa: float
    hf_low_pressure: float
    hf_high_pressure: float
    embrittlement_sensitive: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class PolymerLinerPreset:
    """Hydrogen permeation parameters for a polymer barrier liner."""

    name: str
    perm_20c_mol_m_s_pa: float
    activation_energy_j_mol: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


B3112_MATERIALS: dict[str, B3112PipeMaterial] = {
    'ss_316l': B3112PipeMaterial('316L Austenitic Stainless', 137.9, 1.00, 1.00, False),
    'al_6061_t6': B3112PipeMaterial('Al 6061-T6', 96.5, 1.00, 1.00, False),
    'a106_b': B3112PipeMaterial('Carbon Steel A106 Gr.B', 137.9, 1.00, 0.72, True),
    'api_5l_x52': B3112PipeMaterial('API 5L X52 Line Pipe', 165.0, 0.87, 0.65, True),
    'inconel_718': B3112PipeMaterial('Inconel 718', 275.0, 0.80, 0.55, True),
}

POLYMER_LINERS: dict[str, PolymerLinerPreset] = {
    'hdpe': PolymerLinerPreset('HDPE', 2.4e-15, 38000.0),
    'pa6_nylon': PolymerLinerPreset('PA6 Polyamide', 5.5e-16, 45000.0),
    'evoh_barrier': PolymerLinerPreset('EVOH Barrier', 4.0e-17, 52000.0),
    'ptfe': PolymerLinerPreset('PTFE', 4.5e-15, 32000.0),
}


@dataclass(frozen=True)
class H2GasState:
    """Real-gas Abel-Noble hydrogen state."""

    pressure_mpa: float
    temperature_k: float
    compressibility_z: float
    density_kg_m3: float
    ideal_density_kg_m3: float
    speed_of_sound_m_s: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class H2PipingResult:
    """ASME B31.12 hydrogen piping wall-thickness & permeation result."""

    material_name: str
    design_pressure_mpa: float
    temperature_c: float
    gas_state: H2GasState
    material_performance_hf: float
    outer_diameter_mm: float
    min_required_wall_mm: float
    actual_wall_mm: float
    wall_margin_mm: float
    is_wall_compliant: bool
    liner_name: str | None
    permeation_rate_ncc_hr: float | None
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['gas_state'] = self.gas_state.to_dict()
        data['warnings'] = list(self.warnings)
        return data


@dataclass(frozen=True)
class H2ReliefVentResult:
    """Choked sonic hydrogen blowdown relief-vent & flame-jet clearance result."""

    storage_pressure_mpa: float
    temperature_c: float
    orifice_diameter_mm: float
    is_choked: bool
    mass_flow_rate_kg_s: float
    heat_release_mw: float
    estimated_flame_length_m: float
    radiation_clearance_m: float
    recommended_safety_clearance_m: float
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['warnings'] = list(self.warnings)
        return data


def abel_noble_h2_state(pressure_mpa: float, temperature_c: float = 20.0) -> H2GasState:
    """Compute real-gas Abel-Noble H2 compressibility Z, density & sound speed."""
    p_mpa = float(pressure_mpa)
    t_k = float(temperature_c) + 273.15
    if not math.isfinite(p_mpa) or p_mpa <= 0.0:
        raise ValueError(f'pressure_mpa must be finite and > 0, got {p_mpa}.')
    if not math.isfinite(t_k) or t_k <= 20.0:
        raise ValueError(f'temperature_c must be > -253.15 C, got {temperature_c}.')

    p_pa = p_mpa * 1e6
    z = 1.0 + (_B_H2 * p_pa) / (_R_H2 * t_k)
    rho_ideal = p_pa / (_R_H2 * t_k)
    rho_real = rho_ideal / z
    a_sound = z * math.sqrt(_GAMMA_H2 * _R_H2 * t_k)
    return H2GasState(p_mpa, t_k, z, rho_real, rho_ideal, a_sound)


def analyze_hydrogen_piping(
    outer_diameter: Any,
    design_pressure_mpa: float,
    *,
    wall_thickness: Any = None,
    pipe_length: Any = 10.0 * meter,
    temperature_c: float = 20.0,
    material: B3112PipeMaterial | str = 'ss_316l',
    weld_joint_factor: float = 1.0,
    corrosion_allowance: Any = 0.0 * mm,
    liner_material: PolymerLinerPreset | str | None = None,
    liner_thickness: Any = None,
) -> H2PipingResult:
    """Compute ASME B31.12 hydrogen piping wall thickness & optional permeation."""
    if isinstance(material, B3112PipeMaterial):
        mat = material
    elif isinstance(material, str) and material.strip().lower() in B3112_MATERIALS:
        mat = B3112_MATERIALS[material.strip().lower()]
    else:
        raise ValueError(f'Unknown material {material!r}. Available: {sorted(B3112_MATERIALS)}.')

    d_o_m = _length_m(outer_diameter, 'outer_diameter')
    l_m = _length_m(pipe_length, 'pipe_length')
    c_corr_m = _length_m(corrosion_allowance, 'corrosion_allowance', allow_zero=True)
    e_j = float(weld_joint_factor)
    if not math.isfinite(e_j) or not (0.5 <= e_j <= 1.0):
        raise ValueError(f'weld_joint_factor must be in [0.5, 1.0], got {e_j}.')

    state = abel_noble_h2_state(design_pressure_mpa, temperature_c)
    # ASME B31.12 material performance factor H_f (high-pressure knockdown above 13.8 MPa)
    hf = mat.hf_high_pressure if state.pressure_mpa > 13.8 else mat.hf_low_pressure
    y_coeff = 0.4

    t_min_m = (state.pressure_mpa * d_o_m) / (2.0 * (mat.allowable_stress_mpa * e_j * hf + state.pressure_mpa * y_coeff)) + c_corr_m
    t_act_m = t_min_m if wall_thickness is None else _length_m(wall_thickness, 'wall_thickness')
    if 2.0 * t_act_m >= d_o_m:
        raise ValueError('wall_thickness must be < half outer_diameter.')

    margin_mm = (t_act_m - t_min_m) * 1000.0
    compliant = margin_mm >= -1e-9

    liner_name: str | None = None
    perm_ncc_hr: float | None = None
    warnings: list[str] = []

    if liner_material is not None:
        if liner_thickness is None:
            raise ValueError('liner_thickness is required when liner_material is specified.')
        if isinstance(liner_material, PolymerLinerPreset):
            liner = liner_material
        elif isinstance(liner_material, str) and liner_material.strip().lower() in POLYMER_LINERS:
            liner = POLYMER_LINERS[liner_material.strip().lower()]
        else:
            raise ValueError(f'Unknown liner_material {liner_material!r}. Available: {sorted(POLYMER_LINERS)}.')
        t_lin_m = _length_m(liner_thickness, 'liner_thickness')
        d_i_m = d_o_m - 2.0 * t_act_m
        area_m2 = math.pi * d_i_m * l_m
        # Arrhenius temperature scaling of permeability
        pm_t = liner.perm_20c_mol_m_s_pa * math.exp(
            -(liner.activation_energy_j_mol / _R_UNIV) * (1.0 / state.temperature_k - 1.0 / 293.15)
        )
        mol_per_s = pm_t * (state.pressure_mpa * 1e6 / t_lin_m) * area_m2
        perm_ncc_hr = mol_per_s * 3600.0 * _NCC_PER_MOL
        liner_name = liner.name
        if perm_ncc_hr > 500.0:
            warnings.append(
                f'Elevated H2 permeation ({perm_ncc_hr:.1f} Ncc/hr); consider PA6/EVOH barrier liner.'
            )

    if not compliant:
        warnings.append(
            f'Wall thickness ({t_act_m * 1000.0:.2f} mm) < ASME B31.12 minimum ({t_min_m * 1000.0:.2f} mm).'
        )
    if mat.embrittlement_sensitive and state.pressure_mpa >= 10.0:
        warnings.append(
            f'{mat.name} at {state.pressure_mpa:.1f} MPa GH2 requires H_f={hf:.2f} knockdown & '
            f'fracture-mechanics embrittlement check.'
        )

    return H2PipingResult(
        material_name=mat.name,
        design_pressure_mpa=state.pressure_mpa,
        temperature_c=float(temperature_c),
        gas_state=state,
        material_performance_hf=hf,
        outer_diameter_mm=d_o_m * 1000.0,
        min_required_wall_mm=t_min_m * 1000.0,
        actual_wall_mm=t_act_m * 1000.0,
        wall_margin_mm=margin_mm,
        is_wall_compliant=compliant,
        liner_name=liner_name,
        permeation_rate_ncc_hr=perm_ncc_hr,
        warnings=tuple(warnings),
    )


def size_hydrogen_relief_vent(
    storage_pressure_mpa: float,
    orifice_diameter: Any,
    *,
    temperature_c: float = 20.0,
    discharge_coeff: float = 0.85,
    back_pressure_mpa: float = 0.101325,
    radiant_fraction: float = 0.10,
    radiation_limit_kw_m2: float = 4.7,
) -> H2ReliefVentResult:
    """Compute choked sonic H2 blowdown mass flow & NFPA 2 flame-jet clearance."""
    d_o_m = _length_m(orifice_diameter, 'orifice_diameter')
    cd = float(discharge_coeff)
    p_back = float(back_pressure_mpa)
    chi_r = float(radiant_fraction)
    q_lim = float(radiation_limit_kw_m2)
    if not (0.1 <= cd <= 1.0):
        raise ValueError(f'discharge_coeff must be in [0.1, 1.0], got {cd}.')
    if not (math.isfinite(p_back) and p_back > 0.0):
        raise ValueError('back_pressure_mpa must be > 0.')
    if not (0.01 <= chi_r <= 0.5 and q_lim > 0.0):
        raise ValueError('radiant_fraction must be in [0.01, 0.5] and radiation_limit_kw_m2 > 0.')

    state = abel_noble_h2_state(storage_pressure_mpa, temperature_c)
    if state.pressure_mpa <= p_back:
        raise ValueError('storage_pressure_mpa must exceed back_pressure_mpa.')

    crit_ratio = (2.0 / (_GAMMA_H2 + 1.0)) ** (_GAMMA_H2 / (_GAMMA_H2 - 1.0))
    p_ratio = p_back / state.pressure_mpa
    is_choked = p_ratio <= crit_ratio

    area_m2 = 0.25 * math.pi * (d_o_m ** 2)
    p0_pa = state.pressure_mpa * 1e6
    if is_choked:
        choke_fac = (2.0 / (_GAMMA_H2 + 1.0)) ** ((_GAMMA_H2 + 1.0) / (_GAMMA_H2 - 1.0))
        mdot = cd * area_m2 * math.sqrt(_GAMMA_H2 * state.density_kg_m3 * p0_pa * choke_fac)
    else:
        term = (2.0 * _GAMMA_H2 / (_GAMMA_H2 - 1.0)) * (
            p_ratio ** (2.0 / _GAMMA_H2) - p_ratio ** ((_GAMMA_H2 + 1.0) / _GAMMA_H2)
        )
        mdot = cd * area_m2 * math.sqrt(state.density_kg_m3 * p0_pa * max(0.0, term))

    q_mw = mdot * _LHV_H2_MJ_KG
    q_kw = q_mw * 1000.0
    # Turbulent H2 jet flame length correlation (m) & point-source radiant clearance (m)
    l_flame = float(0.23 * np.power(max(q_kw, 1e-6), 0.4))
    r_rad = math.sqrt((chi_r * q_kw) / (4.0 * math.pi * q_lim))
    r_safe = max(1.5 * l_flame, r_rad)

    warnings: list[str] = []
    if not is_choked:
        warnings.append('Relief flow is subsonic (unchoked); verify vent-stack backpressure.')
    if l_flame > 10.0:
        warnings.append(f'Long H2 blowdown flame ({l_flame:.1f} m); elevate vent stack per NFPA 2.')

    return H2ReliefVentResult(
        storage_pressure_mpa=state.pressure_mpa,
        temperature_c=float(temperature_c),
        orifice_diameter_mm=d_o_m * 1000.0,
        is_choked=is_choked,
        mass_flow_rate_kg_s=mdot,
        heat_release_mw=q_mw,
        estimated_flame_length_m=l_flame,
        radiation_clearance_m=r_rad,
        recommended_safety_clearance_m=r_safe,
        warnings=tuple(warnings),
    )
