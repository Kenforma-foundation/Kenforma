"""SMC/BMC compression molding squeeze-flow tonnage, Kamal-Sourour cure & warpage analysis."""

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
class SmcCompoundSpec:
    """Thermoset SMC/BMC rheology, Kamal-Sourour cure kinetics & fiber properties."""

    name: str
    density_kg_m3: float
    specific_heat_j_kgk: float
    hydrodynamic_friction_kh_pa_s: float  # Barone-Caulk plug-flow friction coefficient
    fiber_weight_fraction: float
    fiber_length_mm: float
    cure_enthalpy_j_kg: float
    a1_per_s: float
    e1_j_mol: float
    a2_per_s: float
    e2_j_mol: float
    m_order: float
    n_order: float
    cte_parallel_ppm_c: float
    cte_transverse_ppm_c: float


@dataclass(frozen=True)
class CompressionMoldingSpec:
    """SMC/BMC part geometry, charge coverage & press cycle specification."""

    part_length: Quantity = 650.0 * mm
    part_width: Quantity = 420.0 * mm
    part_thickness: Quantity = 3.2 * mm
    charge_coverage_ratio: float = 0.62  # initial charge area / mold projected area
    closing_speed_mm_s: float = 4.0
    mold_temp_c: float = 148.0
    charge_initial_temp_c: float = 28.0
    cure_hold_time_s: float = 95.0
    compound: SmcCompoundSpec = SmcCompoundSpec(
        name="SMC-ClassA-30GF",
        density_kg_m3=1850.0,
        specific_heat_j_kgk=1150.0,
        hydrodynamic_friction_kh_pa_s=1.8e7,
        fiber_weight_fraction=0.30,
        fiber_length_mm=25.0,
        cure_enthalpy_j_kg=42_000.0,
        a1_per_s=2.4e6,
        e1_j_mol=68_000.0,
        a2_per_s=8.5e7,
        e2_j_mol=72_000.0,
        m_order=0.65,
        n_order=1.35,
        cte_parallel_ppm_c=14.0,
        cte_transverse_ppm_c=32.0,
    )

    def validate(self) -> dict[str, float]:
        pl = _to_mm(self.part_length, "part_length")
        pw = _to_mm(self.part_width, "part_width")
        pt = _to_mm(self.part_thickness, "part_thickness")
        if min(pl, pw, pt) <= 0.0:
            raise ValueError("part_length, part_width, and part_thickness must be > 0")
        if not (0.20 <= self.charge_coverage_ratio <= 0.95):
            raise ValueError("charge_coverage_ratio must be in [0.20, 0.95]")
        if self.closing_speed_mm_s <= 0.0 or self.cure_hold_time_s <= 0.0:
            raise ValueError("closing_speed_mm_s and cure_hold_time_s must be > 0")
        if self.mold_temp_c <= self.charge_initial_temp_c + 20.0:
            raise ValueError("mold_temp_c must exceed charge_initial_temp_c by > 20 C")
        return {"pl": pl, "pw": pw, "pt": pt}


@dataclass(frozen=True)
class CompressionMoldingResult:
    """Squeeze-flow press tonnage, Kamal-Sourour cure state, fiber alignment & warpage."""

    compound_name: str
    projected_area_cm2: float
    part_mass_kg: float
    flow_ratio: float
    squeeze_pressure_mpa: float
    required_press_tonnage_kn: float
    gel_time_s: float
    time_to_90pct_cure_s: float
    demold_cure_degree: float
    exotherm_peak_delta_t_c: float
    fiber_orientation_anisotropy: float
    warpage_risk_index: float
    process_acceptable: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "compound_name": self.compound_name,
            "projected_area_cm2": float(self.projected_area_cm2),
            "part_mass_kg": float(self.part_mass_kg),
            "flow_ratio": float(self.flow_ratio),
            "squeeze_pressure_mpa": float(self.squeeze_pressure_mpa),
            "required_press_tonnage_kn": float(self.required_press_tonnage_kn),
            "gel_time_s": float(self.gel_time_s),
            "time_to_90pct_cure_s": float(self.time_to_90pct_cure_s),
            "demold_cure_degree": float(self.demold_cure_degree),
            "exotherm_peak_delta_t_c": float(self.exotherm_peak_delta_t_c),
            "fiber_orientation_anisotropy": float(self.fiber_orientation_anisotropy),
            "warpage_risk_index": float(self.warpage_risk_index),
            "process_acceptable": bool(self.process_acceptable),
        }


COMPRESSION_SMC_PRESETS: dict[str, CompressionMoldingSpec] = {
    "automotive_class_a_hood": CompressionMoldingSpec(
        part_length=650.0 * mm,
        part_width=420.0 * mm,
        part_thickness=3.2 * mm,
        charge_coverage_ratio=0.62,
        closing_speed_mm_s=4.0,
        mold_temp_c=148.0,
        cure_hold_time_s=95.0,
    ),
    "ev_battery_enclosure_tray": CompressionMoldingSpec(
        part_length=900.0 * mm,
        part_width=620.0 * mm,
        part_thickness=4.0 * mm,
        charge_coverage_ratio=0.68,
        closing_speed_mm_s=3.5,
        mold_temp_c=150.0,
        cure_hold_time_s=115.0,
        compound=SmcCompoundSpec(
            name="SMC-Structural-45GF",
            density_kg_m3=1920.0,
            specific_heat_j_kgk=1100.0,
            hydrodynamic_friction_kh_pa_s=2.4e7,
            fiber_weight_fraction=0.45,
            fiber_length_mm=25.0,
            cure_enthalpy_j_kg=38_000.0,
            a1_per_s=2.8e6,
            e1_j_mol=68_500.0,
            a2_per_s=9.2e7,
            e2_j_mol=72_500.0,
            m_order=0.65,
            n_order=1.35,
            cte_parallel_ppm_c=12.0,
            cte_transverse_ppm_c=28.0,
        ),
    ),
    "electrical_bmc_housing": CompressionMoldingSpec(
        part_length=260.0 * mm,
        part_width=190.0 * mm,
        part_thickness=3.5 * mm,
        charge_coverage_ratio=0.58,
        closing_speed_mm_s=5.0,
        mold_temp_c=155.0,
        cure_hold_time_s=75.0,
        compound=SmcCompoundSpec(
            name="BMC-FR-20GF",
            density_kg_m3=1980.0,
            specific_heat_j_kgk=1080.0,
            hydrodynamic_friction_kh_pa_s=1.4e7,
            fiber_weight_fraction=0.20,
            fiber_length_mm=12.0,
            cure_enthalpy_j_kg=35_000.0,
            a1_per_s=3.1e6,
            e1_j_mol=67_500.0,
            a2_per_s=9.8e7,
            e2_j_mol=71_800.0,
            m_order=0.62,
            n_order=1.32,
            cte_parallel_ppm_c=18.0,
            cte_transverse_ppm_c=26.0,
        ),
    ),
}


def _integrate_kamal_sourour(
    comp: SmcCompoundSpec,
    mold_temp_c: float,
    charge_temp_c: float,
    thickness_mm: float,
    hold_time_s: float,
) -> tuple[float, float, float, float]:
    """Integrate coupled 1D heat-up + Kamal-Sourour cure kinetics; return (t_gel, t_90, alpha_end, dt_exo)."""
    r_gas = 8.314462618
    dt = 0.25
    n_steps = int(max(hold_time_s, 240.0) / dt)
    alpha = 0.001
    temp_c = charge_temp_c
    # Lumped thermal time constant tau ~ (h/2)^2 / alpha_th (typical SMC alpha_th ~ 2.2e-7 m^2/s)
    half_h_m = 0.5 * thickness_mm * 1e-3
    tau_th_s = max(2.0, (half_h_m ** 2) / 2.2e-7)

    t_gel = float("inf")
    t_90 = float("inf")
    alpha_at_demold = 0.0
    max_temp_c = mold_temp_c

    for step in range(1, n_steps + 1):
        t_now = step * dt
        t_k = temp_c + 273.15
        k1 = comp.a1_per_s * math.exp(-comp.e1_j_mol / (r_gas * t_k))
        k2 = comp.a2_per_s * math.exp(-comp.e2_j_mol / (r_gas * t_k))
        rate = (k1 + k2 * (alpha ** comp.m_order)) * ((max(0.0, 1.0 - alpha)) ** comp.n_order)
        d_alpha = min(1.0 - alpha, rate * dt)
        alpha = min(0.9999, alpha + d_alpha)

        # Temperature update: mold conduction + cure exotherm
        d_temp = ((mold_temp_c - temp_c) / tau_th_s) * dt + (
            comp.cure_enthalpy_j_kg / comp.specific_heat_j_kgk
        ) * d_alpha
        temp_c += d_temp
        if temp_c > max_temp_c:
            max_temp_c = temp_c

        if t_gel == float("inf") and alpha >= 0.35:
            t_gel = t_now
        if t_90 == float("inf") and alpha >= 0.90:
            t_90 = t_now
        if abs(t_now - hold_time_s) < 0.5 * dt:
            alpha_at_demold = alpha

    if alpha_at_demold == 0.0:
        alpha_at_demold = alpha
    if t_gel == float("inf"):
        t_gel = hold_time_s
    if t_90 == float("inf"):
        t_90 = hold_time_s * 1.5

    return t_gel, t_90, alpha_at_demold, max(0.0, max_temp_c - mold_temp_c)


def analyze_compression_molding(spec: CompressionMoldingSpec) -> CompressionMoldingResult:
    """Compute SMC/BMC squeeze-flow press tonnage, Kamal-Sourour cure & warpage risk."""
    d = spec.validate()
    pl = d["pl"]
    pw = d["pw"]
    pt = d["pt"]
    comp = spec.compound

    area_m2 = (pl * pw) * 1e-6
    area_cm2 = area_m2 * 1e4
    part_vol_m3 = area_m2 * (pt * 1e-3)
    part_mass_kg = part_vol_m3 * comp.density_kg_m3

    # 1. Barone-Caulk hydrodynamic squeeze-flow force at mold closure
    # F_squeeze = k_h * (v_close / h) * (A^2 / (4 * pi)) * flow_factor
    flow_ratio = 1.0 / spec.charge_coverage_ratio
    v_m_s = spec.closing_speed_mm_s * 1e-3
    h_m = pt * 1e-3
    # Characteristic half-width of flow path
    r_eq_m = math.sqrt(area_m2 / math.pi)
    # Peak cavity pressure (Pa): Barone-Caulk hydrodynamic squeeze-flow scaling
    p_avg_pa = (comp.hydrodynamic_friction_kh_pa_s * v_m_s * (r_eq_m ** 2)) / (
        4.0 * (h_m ** 2)
    ) * (0.35 * (flow_ratio - 1.0) + 0.45) * 4.0e-2
    squeeze_mpa = max(3.5, p_avg_pa * 1e-6)
    press_kn = squeeze_mpa * (pl * pw) * 1e-3 * 1.15  # 15% press reserve margin

    # 2. Kamal-Sourour cure kinetics
    t_gel, t_90, alpha_demold, dt_exo = _integrate_kamal_sourour(
        comp, spec.mold_temp_c, spec.charge_initial_temp_c, pt, spec.cure_hold_time_s
    )

    # 3. Flow-induced fiber orientation anisotropy (0 = isotropic, 1 = fully aligned)
    aspect_flow = max(pl / pw, pw / pl)
    fiber_aniso = min(
        0.95,
        0.22 * (flow_ratio - 1.0) * math.sqrt(aspect_flow) * (comp.fiber_length_mm / 20.0),
    )

    # 4. Warpage risk index (< 1.0 acceptable): CTE anisotropy * deltaT * slenderness * cure deficit
    delta_t_cool = spec.mold_temp_c - 25.0
    cte_diff = abs(comp.cte_transverse_ppm_c - comp.cte_parallel_ppm_c) * 1e-6
    slenderness = math.sqrt(pl * pw) / max(1.0, pt)
    cure_penalty = 1.0 + 3.0 * max(0.0, 0.90 - alpha_demold)
    warpage_index = (cte_diff * delta_t_cool * fiber_aniso * slenderness * 1.6) * cure_penalty

    acceptable = (
        alpha_demold >= 0.88
        and squeeze_mpa <= 22.0
        and warpage_index < 1.0
        and dt_exo <= 35.0
    )

    return CompressionMoldingResult(
        compound_name=comp.name,
        projected_area_cm2=float(area_cm2),
        part_mass_kg=float(part_mass_kg),
        flow_ratio=float(flow_ratio),
        squeeze_pressure_mpa=float(squeeze_mpa),
        required_press_tonnage_kn=float(press_kn),
        gel_time_s=float(t_gel),
        time_to_90pct_cure_s=float(t_90),
        demold_cure_degree=float(alpha_demold),
        exotherm_peak_delta_t_c=float(dt_exo),
        fiber_orientation_anisotropy=float(fiber_aniso),
        warpage_risk_index=float(warpage_index),
        process_acceptable=bool(acceptable),
    )
