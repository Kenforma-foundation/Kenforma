"""Live OCC B-Rep spacecraft radiative thermal equilibrium & MLI leak engine.

Extracts exterior radiator surface area (+Z/space-facing) and MLI-blanketed
surface area from a live OCC B-Rep spacecraft/radiator solid and solves the
Stefan-Boltzmann radiative heat balance for equilibrium temperature, absorbed
solar/albedo flux, and multi-layer insulation (MLI) parasitic heat leak.
All OCC imports are strictly lazy.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

SIGMA_SB = 5.670374419e-8  # W / (m^2 * K^4)


@dataclass(frozen=True)
class SpaceThermalEnv:
    solar_flux_w_m2: float = 1361.0
    albedo_flux_w_m2: float = 200.0
    earth_ir_flux_w_m2: float = 237.0
    sink_temp_k: float = 3.0
    radiator_emissivity: float = 0.88
    radiator_absorptivity: float = 0.15  # White thermal paint / OSR
    radiator_view_factor: float = 0.90
    mli_eff_emissivity: float = 0.025


@dataclass(frozen=True)
class RadiationThermalResult:
    radiator_area_m2: float
    mli_area_m2: float
    internal_dissipation_w: float
    absorbed_env_heat_w: float
    mli_leak_w: float
    total_rejected_heat_w: float
    equilibrium_temp_k: float
    equilibrium_temp_c: float
    margin_to_max_c: float
    passed: bool


def solve_spacecraft_radiation_balance(
    radiator_area_m2: float,
    mli_area_m2: float,
    internal_dissipation_w: float,
    *,
    max_allowable_temp_c: float = 65.0,
    env: SpaceThermalEnv | None = None,
) -> RadiationThermalResult:
    """Solve Stefan-Boltzmann radiative equilibrium T_eq and MLI heat leak."""
    if radiator_area_m2 <= 0.0 or internal_dissipation_w < 0.0:
        raise ValueError("radiator_area_m2 must be positive and internal_dissipation_w non-negative")
    cfg = env or SpaceThermalEnv()

    # Absorbed external flux on radiator (solar + albedo + Earth IR)
    q_env_rad = radiator_area_m2 * (
        cfg.radiator_absorptivity * (cfg.solar_flux_w_m2 * 0.25 + cfg.albedo_flux_w_m2)
        + cfg.radiator_emissivity * cfg.earth_ir_flux_w_m2 * (1.0 - cfg.radiator_view_factor)
    )
    eff_area = (
        cfg.radiator_emissivity * cfg.radiator_view_factor * radiator_area_m2
        + cfg.mli_eff_emissivity * max(mli_area_m2, 0.0)
    )
    q_total = internal_dissipation_w + q_env_rad
    t_eq_4 = (q_total / (SIGMA_SB * max(eff_area, 1e-9))) + (cfg.sink_temp_k ** 4)
    t_eq_k = t_eq_4 ** 0.25
    t_eq_c = t_eq_k - 273.15

    mli_leak_w = (
        cfg.mli_eff_emissivity
        * max(mli_area_m2, 0.0)
        * SIGMA_SB
        * (t_eq_k ** 4 - cfg.sink_temp_k ** 4)
    )
    margin_c = max_allowable_temp_c - t_eq_c
    return RadiationThermalResult(
        radiator_area_m2=radiator_area_m2,
        mli_area_m2=mli_area_m2,
        internal_dissipation_w=internal_dissipation_w,
        absorbed_env_heat_w=q_env_rad,
        mli_leak_w=mli_leak_w,
        total_rejected_heat_w=q_total,
        equilibrium_temp_k=t_eq_k,
        equilibrium_temp_c=t_eq_c,
        margin_to_max_c=margin_c,
        passed=(t_eq_c <= max_allowable_temp_c and not math.isnan(t_eq_c)),
    )


def analyze_brep_spacecraft_radiation(
    shape: Any,
    internal_dissipation_w: float,
    *,
    max_allowable_temp_c: float = 65.0,
    env: SpaceThermalEnv | None = None,
) -> RadiationThermalResult:
    """Partition OCC exterior faces into +Z radiator faces & MLI faces -> Stefan-Boltzmann."""
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GeomAbs import GeomAbs_Plane
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_REVERSED
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    rad_mm2 = 0.0
    mli_mm2 = 0.0
    exp = TopExp_Explorer(shape, TopAbs_FACE)
    while exp.More():
        face = topods.Face(exp.Current())
        sp = GProp_GProps()
        brepgprop.SurfaceProperties(face, sp)
        area_mm2 = float(sp.Mass())

        surf = BRepAdaptor_Surface(face)
        is_rad = False
        if surf.GetType() == GeomAbs_Plane:
            nz = float(surf.Plane().Axis().Direction().Z())
            if face.Orientation() == TopAbs_REVERSED:
                nz = -nz
            if nz > 0.7:
                is_rad = True
        if is_rad:
            rad_mm2 += area_mm2
        else:
            mli_mm2 += area_mm2
        exp.Next()

    return solve_spacecraft_radiation_balance(
        radiator_area_m2=max(rad_mm2 * 1e-6, 1e-4),
        mli_area_m2=mli_mm2 * 1e-6,
        internal_dissipation_w=internal_dissipation_w,
        max_allowable_temp_c=max_allowable_temp_c,
        env=env,
    )
