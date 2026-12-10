"""Multi-cavity hot-runner H-manifold rheology, thermal & expansion sizing."""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

from pint import Quantity

from kenforma.units import mm


def _to_mm(value: Any, name: str) -> float:
    if not isinstance(value, Quantity):
        raise TypeError(f"{name} must be a Pint length Quantity, got {type(value).__name__}")
    val = float(value.to(mm).magnitude)
    if not math.isfinite(val):
        raise ValueError(f"{name} must be finite")
    return val


@dataclass(frozen=True)
class PolymerMeltSpec:
    """Power-law polymer melt properties for hot-runner flow analysis."""

    name: str
    consistency_k_pa_sn: float
    power_law_n: float
    melt_density_kg_m3: float
    specific_heat_j_kgk: float
    melt_temp_c: float
    mold_temp_c: float
    max_residence_time_s: float
    max_shear_rate_1_s: float


@dataclass(frozen=True)
class HotRunnerManifoldSpec:
    """Balanced multi-cavity H-manifold geometry and injection cycle parameters."""

    n_cavities: int = 8
    sprue_diameter: Quantity = 10.0 * mm
    sprue_length: Quantity = 75.0 * mm
    runner_diameter: Quantity = 8.0 * mm
    main_runner_span: Quantity = 180.0 * mm
    branch_runner_span: Quantity = 110.0 * mm
    nozzle_orifice_diameter: Quantity = 2.4 * mm
    nozzle_length: Quantity = 65.0 * mm
    manifold_thickness: Quantity = 48.0 * mm
    shot_weight_per_cavity_g: float = 12.0
    fill_time_s: float = 0.8
    cycle_time_s: float = 18.0
    steel_cte_per_c: float = 11.5e-6
    polymer: PolymerMeltSpec = PolymerMeltSpec(
        name="PP-Homopolymer",
        consistency_k_pa_sn=4200.0,
        power_law_n=0.36,
        melt_density_kg_m3=780.0,
        specific_heat_j_kgk=2400.0,
        melt_temp_c=230.0,
        mold_temp_c=45.0,
        max_residence_time_s=240.0,
        max_shear_rate_1_s=40000.0,
    )

    def validate(self) -> dict[str, float]:
        d_sprue = _to_mm(self.sprue_diameter, "sprue_diameter")
        l_sprue = _to_mm(self.sprue_length, "sprue_length")
        d_run = _to_mm(self.runner_diameter, "runner_diameter")
        l_main = _to_mm(self.main_runner_span, "main_runner_span")
        l_branch = _to_mm(self.branch_runner_span, "branch_runner_span")
        d_noz = _to_mm(self.nozzle_orifice_diameter, "nozzle_orifice_diameter")
        l_noz = _to_mm(self.nozzle_length, "nozzle_length")
        t_man = _to_mm(self.manifold_thickness, "manifold_thickness")
        if self.n_cavities not in (2, 4, 8, 16):
            raise ValueError("n_cavities must be a balanced power of 2 in (2, 4, 8, 16)")
        if min(d_sprue, l_sprue, d_run, l_main, l_branch, d_noz, l_noz, t_man) <= 0.0:
            raise ValueError("All manifold dimensions must be > 0")
        if self.shot_weight_per_cavity_g <= 0.0 or self.fill_time_s <= 0.0 or self.cycle_time_s <= 0.0:
            raise ValueError("shot_weight_per_cavity_g, fill_time_s, and cycle_time_s must be > 0")
        if self.polymer.melt_temp_c <= self.polymer.mold_temp_c:
            raise ValueError("melt_temp_c must exceed mold_temp_c")
        return {
            "d_sprue": d_sprue,
            "l_sprue": l_sprue,
            "d_run": d_run,
            "l_main": l_main,
            "l_branch": l_branch,
            "d_noz": d_noz,
            "l_noz": l_noz,
            "t_man": t_man,
        }


@dataclass(frozen=True)
class HotRunnerManifoldResult:
    """Pressure drop, viscous shear heating, residence time, heater power & expansion gap."""

    polymer_name: str
    n_cavities: int
    total_shot_volume_cm3: float
    manifold_melt_volume_cm3: float
    total_pressure_drop_mpa: float
    nozzle_pressure_drop_mpa: float
    max_shear_rate_1_s: float
    viscous_shear_delta_t_c: float
    residence_time_s: float
    residence_time_margin: float
    heater_power_w: float
    manifold_expansion_x_mm: float
    manifold_expansion_z_mm: float
    recommended_preload_gap_mm: float
    design_acceptable: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "polymer_name": self.polymer_name,
            "n_cavities": int(self.n_cavities),
            "total_shot_volume_cm3": float(self.total_shot_volume_cm3),
            "manifold_melt_volume_cm3": float(self.manifold_melt_volume_cm3),
            "total_pressure_drop_mpa": float(self.total_pressure_drop_mpa),
            "nozzle_pressure_drop_mpa": float(self.nozzle_pressure_drop_mpa),
            "max_shear_rate_1_s": float(self.max_shear_rate_1_s),
            "viscous_shear_delta_t_c": float(self.viscous_shear_delta_t_c),
            "residence_time_s": float(self.residence_time_s),
            "residence_time_margin": float(self.residence_time_margin),
            "heater_power_w": float(self.heater_power_w),
            "manifold_expansion_x_mm": float(self.manifold_expansion_x_mm),
            "manifold_expansion_z_mm": float(self.manifold_expansion_z_mm),
            "recommended_preload_gap_mm": float(self.recommended_preload_gap_mm),
            "design_acceptable": bool(self.design_acceptable),
        }


HOT_RUNNER_PRESETS: dict[str, HotRunnerManifoldSpec] = {
    "medical_pp_8cav": HotRunnerManifoldSpec(
        n_cavities=8,
        sprue_diameter=10.0 * mm,
        runner_diameter=8.0 * mm,
        main_runner_span=180.0 * mm,
        branch_runner_span=110.0 * mm,
        nozzle_orifice_diameter=2.4 * mm,
        shot_weight_per_cavity_g=12.0,
        fill_time_s=0.8,
        cycle_time_s=18.0,
    ),
    "automotive_pa66_4cav": HotRunnerManifoldSpec(
        n_cavities=4,
        sprue_diameter=12.0 * mm,
        runner_diameter=9.0 * mm,
        main_runner_span=160.0 * mm,
        branch_runner_span=90.0 * mm,
        nozzle_orifice_diameter=3.0 * mm,
        shot_weight_per_cavity_g=28.0,
        fill_time_s=1.1,
        cycle_time_s=26.0,
        polymer=PolymerMeltSpec(
            name="PA66-GF30",
            consistency_k_pa_sn=7800.0,
            power_law_n=0.40,
            melt_density_kg_m3=1140.0,
            specific_heat_j_kgk=2150.0,
            melt_temp_c=290.0,
            mold_temp_c=85.0,
            max_residence_time_s=180.0,
            max_shear_rate_1_s=35000.0,
        ),
    ),
    "optical_pc_16cav": HotRunnerManifoldSpec(
        n_cavities=16,
        sprue_diameter=14.0 * mm,
        runner_diameter=10.0 * mm,
        main_runner_span=240.0 * mm,
        branch_runner_span=140.0 * mm,
        nozzle_orifice_diameter=3.8 * mm,
        shot_weight_per_cavity_g=6.5,
        fill_time_s=0.95,
        cycle_time_s=15.0,
        polymer=PolymerMeltSpec(
            name="PC-Optical",
            consistency_k_pa_sn=9500.0,
            power_law_n=0.44,
            melt_density_kg_m3=1050.0,
            specific_heat_j_kgk=1900.0,
            melt_temp_c=305.0,
            mold_temp_c=95.0,
            max_residence_time_s=210.0,
            max_shear_rate_1_s=30000.0,
        ),
    ),
}


def _tube_power_law_dp_pa(
    flow_m3_s: float,
    radius_m: float,
    length_m: float,
    k_pa_sn: float,
    n_law: float,
) -> tuple[float, float]:
    """Return (pressure_drop_Pa, wall_shear_rate_1_s) for power-law flow in a circular channel."""
    apparent_gamma = (4.0 * flow_m3_s) / (math.pi * (radius_m ** 3))
    rabinowitsch = (3.0 * n_law + 1.0) / (4.0 * n_law)
    wall_gamma = apparent_gamma * rabinowitsch
    tau_wall = k_pa_sn * (wall_gamma ** n_law)
    dp_pa = 2.0 * tau_wall * length_m / radius_m
    return dp_pa, wall_gamma


def analyze_hot_runner_manifold(spec: HotRunnerManifoldSpec) -> HotRunnerManifoldResult:
    """Evaluate H-manifold pressure drop, shear heating, residence time, heaters & expansion."""
    d = spec.validate()
    poly = spec.polymer

    # Volumetric flow rates (m^3/s)
    total_mass_kg = (spec.n_cavities * spec.shot_weight_per_cavity_g) * 1e-3
    total_shot_vol_m3 = total_mass_kg / poly.melt_density_kg_m3
    q_total = total_shot_vol_m3 / spec.fill_time_s
    q_half = 0.5 * q_total
    q_cav = q_total / float(spec.n_cavities)

    # Channel segments along one balanced flow path (sprue -> main half -> branch half -> nozzle)
    dp_sprue, g_sprue = _tube_power_law_dp_pa(
        q_total, 0.5 * d["d_sprue"] * 1e-3, d["l_sprue"] * 1e-3, poly.consistency_k_pa_sn, poly.power_law_n
    )
    dp_main, g_main = _tube_power_law_dp_pa(
        q_half, 0.5 * d["d_run"] * 1e-3, 0.5 * d["l_main"] * 1e-3, poly.consistency_k_pa_sn, poly.power_law_n
    )
    q_branch = q_half / max(1.0, spec.n_cavities / 4.0)
    dp_branch, g_branch = _tube_power_law_dp_pa(
        q_branch, 0.5 * d["d_run"] * 1e-3, 0.5 * d["l_branch"] * 1e-3, poly.consistency_k_pa_sn, poly.power_law_n
    )
    dp_noz, g_noz = _tube_power_law_dp_pa(
        q_cav, 0.5 * d["d_noz"] * 1e-3, d["l_noz"] * 1e-3, poly.consistency_k_pa_sn, poly.power_law_n
    )

    total_dp_pa = dp_sprue + dp_main + dp_branch + dp_noz
    total_dp_mpa = total_dp_pa * 1e-6
    nozzle_dp_mpa = dp_noz * 1e-6
    max_shear = max(g_sprue, g_main, g_branch, g_noz)

    # Adiabatic viscous shear heating: dT = dP / (rho * cp)
    delta_t_shear = total_dp_pa / (poly.melt_density_kg_m3 * poly.specific_heat_j_kgk)

    # Total melt volume inside manifold channels (cm^3)
    def _cyl_cm3(diam_mm: float, len_mm: float) -> float:
        return math.pi * ((0.5 * diam_mm) ** 2) * len_mm * 1e-3

    n_branches = max(1, spec.n_cavities // 2)
    vol_cm3 = (
        _cyl_cm3(d["d_sprue"], d["l_sprue"])
        + _cyl_cm3(d["d_run"], d["l_main"])
        + n_branches * _cyl_cm3(d["d_run"], d["l_branch"])
        + spec.n_cavities * _cyl_cm3(d["d_noz"], d["l_noz"])
    )
    total_shot_cm3 = total_shot_vol_m3 * 1e6
    residence_time_s = (vol_cm3 / max(1e-6, total_shot_cm3)) * spec.cycle_time_s
    residence_margin = poly.max_residence_time_s / max(1e-6, residence_time_s)

    # Heater wattage sizing: steady-state conduction/convection loss across air gap + 35% startup margin
    delta_t_mold = poly.melt_temp_c - poly.mold_temp_c
    block_l = d["l_main"] + 40.0
    block_w = d["l_branch"] + 40.0
    surface_m2 = 2.0 * (block_l * block_w + block_l * d["t_man"] + block_w * d["t_man"]) * 1e-6
    h_eff_w_m2k = 28.0  # effective heat transfer coefficient across insulated manifold air gap
    steady_loss_w = h_eff_w_m2k * surface_m2 * delta_t_mold
    nozzle_loss_w = spec.n_cavities * 65.0 * (delta_t_mold / 200.0)
    heater_power_w = 1.35 * (steady_loss_w + nozzle_loss_w)

    # Thermal expansion of H13 steel manifold block from ambient (22 C) to melt_temp_c
    delta_t_steel = poly.melt_temp_c - 22.0
    exp_x_mm = spec.steel_cte_per_c * (0.5 * d["l_main"]) * delta_t_steel
    exp_z_mm = spec.steel_cte_per_c * d["t_man"] * delta_t_steel
    preload_gap_mm = exp_z_mm * 1.15

    acceptable = (
        total_dp_mpa <= 85.0
        and max_shear <= poly.max_shear_rate_1_s
        and delta_t_shear <= 25.0
        and residence_margin >= 1.15
    )

    return HotRunnerManifoldResult(
        polymer_name=poly.name,
        n_cavities=spec.n_cavities,
        total_shot_volume_cm3=float(total_shot_cm3),
        manifold_melt_volume_cm3=float(vol_cm3),
        total_pressure_drop_mpa=float(total_dp_mpa),
        nozzle_pressure_drop_mpa=float(nozzle_dp_mpa),
        max_shear_rate_1_s=float(max_shear),
        viscous_shear_delta_t_c=float(delta_t_shear),
        residence_time_s=float(residence_time_s),
        residence_time_margin=float(residence_margin),
        heater_power_w=float(heater_power_w),
        manifold_expansion_x_mm=float(exp_x_mm),
        manifold_expansion_z_mm=float(exp_z_mm),
        recommended_preload_gap_mm=float(preload_gap_mm),
        design_acceptable=bool(acceptable),
    )
