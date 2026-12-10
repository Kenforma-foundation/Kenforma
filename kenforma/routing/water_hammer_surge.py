"""Routing v7: Fluid Hammer (Joukowsky Water-Hammer) & Bladder Accumulator Sizing.

Pure Python + NumPy hydraulic transient analysis:
- Korteweg elastic-pipe pressure wave speed `c` with restraint factor `psi`
- Critical valve-closure time `T_c = 2L / c`
- Joukowsky surge pressure `dP = rho * c * dV` (rapid vs slow linear closure)
  and Barlow pipe pressure-rating margin check
- Polytropic nitrogen bladder accumulator sizing via kinetic-energy work balance

Zero OCC, PyQt6, or OpenGL imports.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any, Sequence

import numpy as np

from kenforma.units import meter

_ATM_PA = 101325.0
_BAR_PA = 1e5
_STD_ACCUM_L = (
    0.5, 1.0, 2.5, 4.0, 6.0, 10.0, 20.0, 32.0, 50.0, 75.0, 100.0, 150.0, 200.0, 300.0, 500.0, 1000.0,
)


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
class FluidProperties:
    """Liquid properties for water-hammer transient analysis."""

    name: str
    density_kg_m3: float
    bulk_modulus_gpa: float

    def __post_init__(self) -> None:
        if not math.isfinite(self.density_kg_m3) or self.density_kg_m3 <= 0.0:
            raise ValueError('density_kg_m3 must be finite and > 0.')
        if not math.isfinite(self.bulk_modulus_gpa) or self.bulk_modulus_gpa <= 0.0:
            raise ValueError('bulk_modulus_gpa must be finite and > 0.')

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class PipeMaterial:
    """Pipe wall elastic and allowable hoop stress properties."""

    name: str
    youngs_modulus_gpa: float
    poisson_ratio: float
    allowable_hoop_mpa: float

    def __post_init__(self) -> None:
        if not math.isfinite(self.youngs_modulus_gpa) or self.youngs_modulus_gpa <= 0.0:
            raise ValueError('youngs_modulus_gpa must be finite and > 0.')
        if not math.isfinite(self.poisson_ratio) or not (0.0 <= self.poisson_ratio < 0.5):
            raise ValueError('poisson_ratio must be in [0.0, 0.5).')
        if not math.isfinite(self.allowable_hoop_mpa) or self.allowable_hoop_mpa <= 0.0:
            raise ValueError('allowable_hoop_mpa must be finite and > 0.')

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


FLUID_PRESETS: dict[str, FluidProperties] = {
    'water': FluidProperties('Water (20 C)', 998.0, 2.15),
    'hydraulic_oil_iso46': FluidProperties('Hydraulic Oil ISO VG 46', 870.0, 1.50),
    'jet_a1': FluidProperties('Jet A-1 Fuel', 804.0, 1.32),
    'glycol_50_50': FluidProperties('50/50 Ethylene Glycol', 1070.0, 2.60),
    'sea_water': FluidProperties('Sea Water', 1025.0, 2.34),
}

PIPE_MATERIALS: dict[str, PipeMaterial] = {
    'carbon_steel': PipeMaterial('Carbon Steel (A106B)', 207.0, 0.29, 138.0),
    'stainless_316': PipeMaterial('Stainless Steel 316L', 193.0, 0.30, 138.0),
    'copper': PipeMaterial('Copper Type L', 117.0, 0.34, 41.0),
    'aluminum_6061': PipeMaterial('Aluminum 6061-T6', 68.9, 0.33, 95.0),
    'hdpe_pe100': PipeMaterial('HDPE PE100', 1.1, 0.45, 8.0),
    'pvc_sch80': PipeMaterial('PVC Schedule 80', 2.8, 0.38, 14.0),
}


@dataclass(frozen=True)
class PipeLineSpec:
    """Hydraulic pipe line geometry (Pint length Quantities)."""

    pipe_length: Any
    inner_diameter: Any
    wall_thickness: Any
    restraint: str = 'anchored_throughout'


@dataclass(frozen=True)
class WaterHammerResult:
    """Result of Joukowsky water-hammer surge evaluation."""

    fluid_name: str
    pipe_material_name: str
    restraint: str
    restraint_psi: float
    wave_speed_m_s: float
    critical_closure_time_s: float
    valve_closure_time_s: float
    closure_regime: str
    velocity_change_m_s: float
    joukowsky_surge_bar: float
    effective_surge_bar: float
    operating_pressure_bar: float
    peak_pressure_bar: float
    min_rarefaction_pressure_bar: float
    pipe_rating_bar: float
    pressure_margin_bar: float
    is_within_pipe_rating: bool
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['warnings'] = list(self.warnings)
        return data


@dataclass(frozen=True)
class AccumulatorSizingResult:
    """Result of polytropic nitrogen bladder accumulator surge-arrestor sizing."""

    fluid_kinetic_energy_j: float
    operating_pressure_bar: float
    target_max_pressure_bar: float
    precharge_pressure_bar: float
    polytropic_exponent: float
    required_gas_volume_operating_l: float
    displaced_fluid_volume_l: float
    required_nominal_volume_l: float
    recommended_standard_volume_l: float
    compression_ratio: float
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['warnings'] = list(self.warnings)
        return data


def _resolve_fluid(fluid: FluidProperties | str) -> FluidProperties:
    if isinstance(fluid, FluidProperties):
        return fluid
    if isinstance(fluid, str):
        key = fluid.strip().lower()
        if key in FLUID_PRESETS:
            return FLUID_PRESETS[key]
        raise ValueError(f'Unknown fluid {fluid!r}. Available: {", ".join(sorted(FLUID_PRESETS))}.')
    raise TypeError(f'fluid must be FluidProperties or preset str, got {type(fluid).__name__}.')


def _resolve_pipe_material(material: PipeMaterial | str) -> PipeMaterial:
    if isinstance(material, PipeMaterial):
        return material
    if isinstance(material, str):
        key = material.strip().lower()
        if key in PIPE_MATERIALS:
            return PIPE_MATERIALS[key]
        raise ValueError(
            f'Unknown pipe material {material!r}. Available: {", ".join(sorted(PIPE_MATERIALS))}.'
        )
    raise TypeError(
        f'pipe_material must be PipeMaterial or preset str, got {type(material).__name__}.'
    )


def _restraint_psi(restraint: str, nu: float) -> float:
    key = restraint.strip().lower()
    if key == 'anchored_throughout':
        return 1.0 - (nu ** 2)
    if key == 'anchored_upstream':
        return 1.0 - 0.5 * nu
    if key == 'expansion_joints':
        return 1.0
    raise ValueError(
        f'Unknown restraint {restraint!r}. Use anchored_throughout, anchored_upstream, or expansion_joints.'
    )


def analyze_water_hammer(
    line: PipeLineSpec,
    fluid: FluidProperties | str = 'water',
    pipe_material: PipeMaterial | str = 'carbon_steel',
    initial_velocity_m_s: float = 2.5,
    final_velocity_m_s: float = 0.0,
    valve_closure_time_s: float = 0.05,
    operating_pressure_bar: float = 5.0,
    pipe_pressure_rating_bar: float | None = None,
) -> WaterHammerResult:
    """Compute Korteweg wave speed, critical closure time, and Joukowsky surge."""
    if not isinstance(line, PipeLineSpec):
        raise TypeError(f'line must be PipeLineSpec, got {type(line).__name__}.')

    fl = _resolve_fluid(fluid)
    pm = _resolve_pipe_material(pipe_material)
    length_m = _length_m(line.pipe_length, 'pipe_length')
    d_in_m = _length_m(line.inner_diameter, 'inner_diameter')
    wall_m = _length_m(line.wall_thickness, 'wall_thickness')

    v0, v1 = float(initial_velocity_m_s), float(final_velocity_m_s)
    tc_valve, p0_bar = float(valve_closure_time_s), float(operating_pressure_bar)
    if not math.isfinite(v0) or v0 < 0.0 or not math.isfinite(v1) or v1 < 0.0:
        raise ValueError('initial_velocity_m_s and final_velocity_m_s must be finite and >= 0.')
    if v0 < v1:
        raise ValueError('initial_velocity_m_s must be >= final_velocity_m_s.')
    if not math.isfinite(tc_valve) or tc_valve <= 0.0:
        raise ValueError(f'valve_closure_time_s must be > 0, got {tc_valve}.')
    if not math.isfinite(p0_bar) or p0_bar < 0.0:
        raise ValueError(f'operating_pressure_bar must be >= 0, got {p0_bar}.')

    psi = _restraint_psi(line.restraint, pm.poisson_ratio)
    k_pa, e_pa = fl.bulk_modulus_gpa * 1e9, pm.youngs_modulus_gpa * 1e9
    wave_speed = math.sqrt(
        (k_pa / fl.density_kg_m3) / (1.0 + psi * (k_pa / e_pa) * (d_in_m / wall_m))
    )
    t_crit = (2.0 * length_m) / wave_speed

    dv = v0 - v1
    dp_jouk_bar = (fl.density_kg_m3 * wave_speed * dv) / _BAR_PA
    if tc_valve <= t_crit:
        closure_regime, dp_eff_bar = 'rapid', dp_jouk_bar
    else:
        closure_regime, dp_eff_bar = 'slow', dp_jouk_bar * (t_crit / tc_valve)

    peak_bar = p0_bar + dp_eff_bar
    min_raref_bar = p0_bar - dp_eff_bar

    if pipe_pressure_rating_bar is None:
        d_out_m = d_in_m + 2.0 * wall_m
        rating_bar = ((2.0 * (pm.allowable_hoop_mpa * 1e6) * wall_m) / d_out_m) / _BAR_PA
    else:
        rating_bar = float(pipe_pressure_rating_bar)
        if not math.isfinite(rating_bar) or rating_bar <= 0.0:
            raise ValueError('pipe_pressure_rating_bar must be finite and > 0.')

    margin_bar = rating_bar - peak_bar
    warnings: list[str] = []
    if margin_bar < 0.0:
        warnings.append(
            f'Peak surge ({peak_bar:.2f} bar) exceeds pipe rating ({rating_bar:.2f} bar).'
        )
    if min_raref_bar < 0.0:
        warnings.append(
            f'Reflected rarefaction ({min_raref_bar:.2f} bar) risks column separation / cavitation.'
        )
    if closure_regime == 'rapid' and dv > 0.0:
        warnings.append(
            f'Rapid closure (t_c={tc_valve:.3f}s <= T_c={t_crit:.3f}s) produces full Joukowsky spike.'
        )

    return WaterHammerResult(
        fluid_name=fl.name,
        pipe_material_name=pm.name,
        restraint=line.restraint.strip().lower(),
        restraint_psi=psi,
        wave_speed_m_s=wave_speed,
        critical_closure_time_s=t_crit,
        valve_closure_time_s=tc_valve,
        closure_regime=closure_regime,
        velocity_change_m_s=dv,
        joukowsky_surge_bar=dp_jouk_bar,
        effective_surge_bar=dp_eff_bar,
        operating_pressure_bar=p0_bar,
        peak_pressure_bar=peak_bar,
        min_rarefaction_pressure_bar=min_raref_bar,
        pipe_rating_bar=rating_bar,
        pressure_margin_bar=margin_bar,
        is_within_pipe_rating=margin_bar >= 0.0,
        warnings=tuple(warnings),
    )


def size_bladder_accumulator(
    line: PipeLineSpec,
    fluid: FluidProperties | str = 'water',
    velocity_change_m_s: float = 2.5,
    operating_pressure_bar: float = 5.0,
    target_max_pressure_bar: float = 10.0,
    precharge_pressure_bar: float | None = None,
    polytropic_exponent: float = 1.4,
    safety_margin: float = 1.15,
) -> AccumulatorSizingResult:
    """Size a nitrogen bladder accumulator to cap fluid-hammer peak pressure."""
    if not isinstance(line, PipeLineSpec):
        raise TypeError(f'line must be PipeLineSpec, got {type(line).__name__}.')

    fl = _resolve_fluid(fluid)
    length_m = _length_m(line.pipe_length, 'pipe_length')
    d_in_m = _length_m(line.inner_diameter, 'inner_diameter')
    _length_m(line.wall_thickness, 'wall_thickness')

    dv = float(velocity_change_m_s)
    p_op_g, p_max_g = float(operating_pressure_bar), float(target_max_pressure_bar)
    n_poly, margin = float(polytropic_exponent), float(safety_margin)
    if not math.isfinite(dv) or dv <= 0.0:
        raise ValueError(f'velocity_change_m_s must be > 0, got {dv}.')
    if not math.isfinite(p_op_g) or p_op_g < 0.0:
        raise ValueError('operating_pressure_bar must be >= 0.')
    if not math.isfinite(p_max_g) or p_max_g <= p_op_g:
        raise ValueError('target_max_pressure_bar must exceed operating_pressure_bar.')
    if not math.isfinite(n_poly) or not (1.0 <= n_poly <= 1.67):
        raise ValueError('polytropic_exponent must be in [1.0, 1.67].')
    if not math.isfinite(margin) or margin < 1.0:
        raise ValueError('safety_margin must be >= 1.0.')

    p_pre_g = 0.9 * p_op_g if precharge_pressure_bar is None else float(precharge_pressure_bar)
    if not math.isfinite(p_pre_g) or p_pre_g < 0.0 or p_pre_g > p_op_g:
        raise ValueError('precharge_pressure_bar must be within [0, operating_pressure_bar].')

    area_m2 = 0.25 * math.pi * (d_in_m ** 2)
    kinetic_j = 0.5 * (fl.density_kg_m3 * area_m2 * length_m) * (dv ** 2)

    p1_abs = p_op_g * _BAR_PA + _ATM_PA
    p2_abs = p_max_g * _BAR_PA + _ATM_PA
    p0_abs = p_pre_g * _BAR_PA + _ATM_PA
    ratio = p2_abs / p1_abs

    if abs(n_poly - 1.0) < 1e-9:
        work_factor = math.log(ratio) - (1.0 - 1.0 / ratio)
    else:
        work_factor = (
            (ratio ** ((n_poly - 1.0) / n_poly) - 1.0) / (n_poly - 1.0)
            - (1.0 - ratio ** (-1.0 / n_poly))
        )

    v1_m3 = kinetic_j / (p1_abs * work_factor)
    dv_fluid_l = v1_m3 * (1.0 - ratio ** (-1.0 / n_poly)) * 1000.0
    v1_l = v1_m3 * 1000.0
    v_nom_l = v1_l * (p1_abs / p0_abs) * margin
    rec_l = next(
        (sz for sz in _STD_ACCUM_L if sz >= v_nom_l),
        float(math.ceil(v_nom_l / 100.0) * 100.0),
    )

    warnings: list[str] = []
    if ratio > 4.0:
        warnings.append(f'High gas compression ratio ({ratio:.2f} > 4.0); check bladder fatigue.')
    if p_pre_g < 0.7 * p_op_g and p_op_g > 0.0:
        warnings.append(f'Low precharge ({p_pre_g:.2f} bar < 70% of P_op); accumulator oversized.')

    return AccumulatorSizingResult(
        fluid_kinetic_energy_j=kinetic_j,
        operating_pressure_bar=p_op_g,
        target_max_pressure_bar=p_max_g,
        precharge_pressure_bar=p_pre_g,
        polytropic_exponent=n_poly,
        required_gas_volume_operating_l=v1_l,
        displaced_fluid_volume_l=dv_fluid_l,
        required_nominal_volume_l=v_nom_l,
        recommended_standard_volume_l=rec_l,
        compression_ratio=ratio,
        warnings=tuple(warnings),
    )


def sweep_valve_closure_curve(
    line: PipeLineSpec,
    fluid: FluidProperties | str = 'water',
    pipe_material: PipeMaterial | str = 'carbon_steel',
    initial_velocity_m_s: float = 2.5,
    operating_pressure_bar: float = 5.0,
    multipliers: Sequence[float] = (0.25, 0.5, 1.0, 1.5, 2.0, 3.0, 5.0),
) -> list[dict[str, Any]]:
    """Sweep valve closure times as multiples of critical time T_c."""
    if not multipliers:
        raise ValueError('multipliers must be non-empty.')
    probe = analyze_water_hammer(
        line=line,
        fluid=fluid,
        pipe_material=pipe_material,
        initial_velocity_m_s=initial_velocity_m_s,
        valve_closure_time_s=1.0,
        operating_pressure_bar=operating_pressure_bar,
    )
    tc = probe.critical_closure_time_s
    mult_arr = np.asarray(multipliers, dtype=float)
    if np.any(mult_arr <= 0.0) or not np.all(np.isfinite(mult_arr)):
        raise ValueError('All multipliers must be finite and > 0.')

    curve: list[dict[str, Any]] = []
    for mult in mult_arr:
        res = analyze_water_hammer(
            line=line,
            fluid=fluid,
            pipe_material=pipe_material,
            initial_velocity_m_s=initial_velocity_m_s,
            valve_closure_time_s=float(mult * tc),
            operating_pressure_bar=operating_pressure_bar,
        )
        curve.append(
            {
                'closure_time_ratio': float(mult),
                'valve_closure_time_s': res.valve_closure_time_s,
                'closure_regime': res.closure_regime,
                'effective_surge_bar': res.effective_surge_bar,
                'peak_pressure_bar': res.peak_pressure_bar,
                'is_within_pipe_rating': res.is_within_pipe_rating,
            }
        )
    return curve
