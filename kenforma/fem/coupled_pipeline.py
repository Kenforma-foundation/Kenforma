"""Pure-Python + NumPy multi-physics coupled thermal-stress-fatigue pipeline.

Zero OpenCASCADE, PyQt6, OpenGL, or gmsh imports at import time.

Couples:
1. 1D composite-wall heat conduction (:func:`kenforma.physics.thermal_transfer.analyze_composite_wall`)
2. Constrained thermo-elastic mean stress ``sigma_th = R * E * alpha * delta_T``
3. Basquin S-N life + Goodman/Gerber/Soderberg mean-stress correction +
   Palmgren-Miner cumulative damage (:func:`kenforma.fem.fatigue_and_bolts.analyze_fatigue`)
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Sequence

import numpy as np

from kenforma.fem.fatigue_and_bolts import (
    SN_MATERIALS,
    FatigueResult,
    SNMaterialCurve,
    StressCycleBlock,
    analyze_fatigue,
)
from kenforma.physics.thermal_transfer import (
    ABS_ZERO_C,
    CompositeWallResult,
    ThermalLayer,
    analyze_composite_wall,
)


def _req_finite(val: Any, name: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float, np.floating, np.integer)):
        raise TypeError(f'{name} must be a number, got {type(val).__name__}.')
    fval = float(val)
    if not math.isfinite(fval):
        raise ValueError(f'{name} must be finite, got {val!r}.')
    return fval


def _req_pos(val: Any, name: str) -> float:
    fval = _req_finite(val, name)
    if fval <= 0.0:
        raise ValueError(f'{name} must be > 0, got {val!r}.')
    return fval


def _req_nonneg(val: Any, name: str) -> float:
    fval = _req_finite(val, name)
    if fval < 0.0:
        raise ValueError(f'{name} must be >= 0, got {val!r}.')
    return fval


def _resolve_fatigue_material(material: SNMaterialCurve | str) -> SNMaterialCurve:
    if isinstance(material, SNMaterialCurve):
        return material
    if not isinstance(material, str):
        raise TypeError(
            f'fatigue_material must be a preset name (str) or SNMaterialCurve, '
            f'got {type(material).__name__}.'
        )
    if material not in SN_MATERIALS:
        known = ', '.join(sorted(SN_MATERIALS))
        raise KeyError(f'Unknown fatigue_material {material!r}. Available: {known}.')
    return SN_MATERIALS[material]


@dataclass(frozen=True)
class CoupledThermoFatigueResult:
    """End-to-end thermal conduction -> thermal stress -> fatigue S-N life report."""

    thermal: CompositeWallResult
    fatigue: FatigueResult
    reference_temp_c: float
    avg_wall_temp_c: float
    delta_t_c: float
    restraint_factor: float
    elastic_modulus_gpa: float
    cte_per_c: float
    thermal_stress_mpa: float
    mechanical_amp_mpa: float
    mechanical_mean_mpa: float
    combined_mean_mpa: float
    sigma_max_mpa: float
    sigma_min_mpa: float
    applied_cycles: float
    cycles_to_failure: float
    miner_damage: float
    safety_factor: float
    regime: str

    def to_dict(self) -> dict[str, Any]:
        return {
            'reference_temp_c': round(self.reference_temp_c, 6),
            'avg_wall_temp_c': round(self.avg_wall_temp_c, 6),
            'delta_t_c': round(self.delta_t_c, 6),
            'restraint_factor': round(self.restraint_factor, 6),
            'elastic_modulus_gpa': round(self.elastic_modulus_gpa, 4),
            'cte_per_c': self.cte_per_c,
            'thermal_stress_mpa': round(self.thermal_stress_mpa, 6),
            'mechanical_amp_mpa': round(self.mechanical_amp_mpa, 6),
            'mechanical_mean_mpa': round(self.mechanical_mean_mpa, 6),
            'combined_mean_mpa': round(self.combined_mean_mpa, 6),
            'sigma_max_mpa': round(self.sigma_max_mpa, 6),
            'sigma_min_mpa': round(self.sigma_min_mpa, 6),
            'applied_cycles': self.applied_cycles,
            'cycles_to_failure': (
                round(self.cycles_to_failure, 2)
                if math.isfinite(self.cycles_to_failure)
                else None
            ),
            'miner_damage': (
                round(self.miner_damage, 8)
                if math.isfinite(self.miner_damage)
                else None
            ),
            'safety_factor': (
                round(self.safety_factor, 4)
                if math.isfinite(self.safety_factor)
                else None
            ),
            'regime': self.regime,
            'thermal': self.thermal.to_dict(),
            'fatigue': self.fatigue.to_dict(),
        }


def run_coupled_thermo_fatigue(
    layers: Sequence[ThermalLayer],
    area_mm2: float,
    t_hot_c: float,
    t_cold_c: float,
    reference_temp_c: float,
    elastic_modulus_gpa: float,
    cte_per_c: float,
    restraint_factor: float,
    mechanical_amp_mpa: float,
    mechanical_mean_mpa: float,
    cycles: float,
    fatigue_material: SNMaterialCurve | str,
    correction: str = 'goodman',
    h_hot_w_m2k: float | None = None,
    h_cold_w_m2k: float | None = None,
    structural_layer_index: int | None = None,
) -> CoupledThermoFatigueResult:
    """Run coupled 1D thermal conduction -> thermal mean stress -> Basquin/Miner fatigue."""
    ref_t = _req_finite(reference_temp_c, 'reference_temp_c')
    if ref_t <= ABS_ZERO_C:
        raise ValueError(f'reference_temp_c must be > {ABS_ZERO_C} °C, got {ref_t!r}.')
    e_gpa = _req_pos(elastic_modulus_gpa, 'elastic_modulus_gpa')
    cte = _req_nonneg(cte_per_c, 'cte_per_c')
    restraint = _req_finite(restraint_factor, 'restraint_factor')
    if not (0.0 <= restraint <= 1.0):
        raise ValueError(f'restraint_factor must be in [0, 1], got {restraint!r}.')
    mech_amp = _req_nonneg(mechanical_amp_mpa, 'mechanical_amp_mpa')
    mech_mean = _req_finite(mechanical_mean_mpa, 'mechanical_mean_mpa')
    n_cycles = _req_nonneg(cycles, 'cycles')
    mat = _resolve_fatigue_material(fatigue_material)

    thermal = analyze_composite_wall(
        layers=layers,
        area_mm2=area_mm2,
        t_hot_c=t_hot_c,
        t_cold_c=t_cold_c,
        h_hot_w_m2k=h_hot_w_m2k,
        h_cold_w_m2k=h_cold_w_m2k,
    )

    temps = thermal.interface_temps_c
    n_layers = len(layers)
    layer_mid_temps = np.array(
        [0.5 * (temps[i] + temps[i + 1]) for i in range(n_layers)],
        dtype=np.float64,
    )
    if structural_layer_index is not None:
        if isinstance(structural_layer_index, bool) or not isinstance(structural_layer_index, int):
            raise TypeError('structural_layer_index must be an int or None.')
        if not (-n_layers <= structural_layer_index < n_layers):
            raise IndexError(
                f'structural_layer_index {structural_layer_index} out of range for {n_layers} layer(s).'
            )
        avg_wall_t = float(layer_mid_temps[structural_layer_index])
    else:
        thicknesses = np.array([ly.thickness_mm for ly in layers], dtype=np.float64)
        avg_wall_t = float(np.sum(thicknesses * layer_mid_temps) / np.sum(thicknesses))

    delta_t = avg_wall_t - ref_t
    e_mpa = e_gpa * 1000.0
    sigma_th = restraint * e_mpa * cte * delta_t

    combined_mean = mech_mean + sigma_th
    sigma_max = combined_mean + mech_amp
    sigma_min = combined_mean - mech_amp
    block = StressCycleBlock(
        name='coupled_thermo_mechanical',
        sigma_max_mpa=sigma_max,
        sigma_min_mpa=sigma_min,
        applied_cycles=n_cycles,
    )
    fatigue = analyze_fatigue([block], mat, correction=correction)
    blk_res = fatigue.blocks[0]

    if fatigue.failed:
        regime = 'failed'
    elif fatigue.infinite_life:
        regime = 'infinite_life'
    else:
        regime = 'finite_life'

    return CoupledThermoFatigueResult(
        thermal=thermal,
        fatigue=fatigue,
        reference_temp_c=ref_t,
        avg_wall_temp_c=avg_wall_t,
        delta_t_c=delta_t,
        restraint_factor=restraint,
        elastic_modulus_gpa=e_gpa,
        cte_per_c=cte,
        thermal_stress_mpa=sigma_th,
        mechanical_amp_mpa=mech_amp,
        mechanical_mean_mpa=mech_mean,
        combined_mean_mpa=combined_mean,
        sigma_max_mpa=sigma_max,
        sigma_min_mpa=sigma_min,
        applied_cycles=n_cycles,
        cycles_to_failure=blk_res.cycles_to_failure,
        miner_damage=fatigue.total_damage,
        safety_factor=fatigue.safety_factor,
        regime=regime,
    )


__all__ = [
    'CoupledThermoFatigueResult',
    'run_coupled_thermo_fatigue',
]
