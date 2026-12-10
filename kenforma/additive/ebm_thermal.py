"""Electron Beam Melting (EBM) thermal window, smoke-event charge & melt-pool analysis."""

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
class EbmMaterialSpec:
    """Alloy thermophysical properties for vacuum EBM powder-bed fusion."""

    name: str
    melting_temp_c: float
    density_kg_m3: float
    specific_heat_j_kgk: float
    thermal_conductivity_w_mk: float
    latent_heat_j_kg: float
    preheat_min_c: float
    preheat_max_c: float
    electrical_conductivity_s_m: float
    powder_d50_um: float


@dataclass(frozen=True)
class EbmProcessSpec:
    """EBM beam, scan, preheat and layer specification."""

    accelerating_voltage_kv: float = 60.0
    beam_current_ma: float = 14.0
    beam_efficiency: float = 0.82
    scan_speed_mm_s: float = 3200.0
    hatch_spacing: Quantity = 0.12 * mm
    layer_thickness: Quantity = 0.05 * mm
    beam_spot_diameter: Quantity = 0.25 * mm
    preheat_temp_c: float = 730.0
    preheat_sinter_factor: float = 0.85  # 0..1 degree of light pre-sintering before melt
    material: EbmMaterialSpec = EbmMaterialSpec(
        name="Ti-6Al-4V",
        melting_temp_c=1650.0,
        density_kg_m3=4420.0,
        specific_heat_j_kgk=610.0,
        thermal_conductivity_w_mk=15.0,
        latent_heat_j_kg=290_000.0,
        preheat_min_c=650.0,
        preheat_max_c=820.0,
        electrical_conductivity_s_m=5.8e5,
        powder_d50_um=70.0,
    )

    def validate(self) -> dict[str, float]:
        hatch = _to_mm(self.hatch_spacing, "hatch_spacing")
        layer = _to_mm(self.layer_thickness, "layer_thickness")
        spot = _to_mm(self.beam_spot_diameter, "beam_spot_diameter")
        if min(hatch, layer, spot) <= 0.0:
            raise ValueError("hatch_spacing, layer_thickness, and beam_spot_diameter must be > 0")
        if self.accelerating_voltage_kv <= 0.0 or self.beam_current_ma <= 0.0:
            raise ValueError("accelerating_voltage_kv and beam_current_ma must be > 0")
        if not (0.1 <= self.beam_efficiency <= 1.0):
            raise ValueError("beam_efficiency must be in [0.1, 1.0]")
        if self.scan_speed_mm_s <= 0.0:
            raise ValueError("scan_speed_mm_s must be > 0")
        if not (0.0 <= self.preheat_sinter_factor <= 1.0):
            raise ValueError("preheat_sinter_factor must be in [0, 1]")
        if self.preheat_temp_c <= 20.0 or self.preheat_temp_c >= self.material.melting_temp_c:
            raise ValueError("preheat_temp_c must be between 20 C and melting_temp_c")
        return {"hatch": hatch, "layer": layer, "spot": spot}


@dataclass(frozen=True)
class EbmThermalResult:
    """EBM thermal window, energy density, smoke risk, melt pool & residual stress metrics."""

    material_name: str
    beam_power_w: float
    absorbed_power_w: float
    volumetric_energy_density_j_mm3: float
    preheat_temp_c: float
    preheat_in_window: bool
    preheat_status: str
    melt_pool_depth_um: float
    melt_pool_width_um: float
    dilution_ratio: float
    smoke_charge_index: float
    smoke_event_safe: bool
    residual_stress_factor: float
    build_rate_cm3_hr: float
    process_window_ok: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "material_name": self.material_name,
            "beam_power_w": float(self.beam_power_w),
            "absorbed_power_w": float(self.absorbed_power_w),
            "volumetric_energy_density_j_mm3": float(self.volumetric_energy_density_j_mm3),
            "preheat_temp_c": float(self.preheat_temp_c),
            "preheat_in_window": bool(self.preheat_in_window),
            "preheat_status": self.preheat_status,
            "melt_pool_depth_um": float(self.melt_pool_depth_um),
            "melt_pool_width_um": float(self.melt_pool_width_um),
            "dilution_ratio": float(self.dilution_ratio),
            "smoke_charge_index": float(self.smoke_charge_index),
            "smoke_event_safe": bool(self.smoke_event_safe),
            "residual_stress_factor": float(self.residual_stress_factor),
            "build_rate_cm3_hr": float(self.build_rate_cm3_hr),
            "process_window_ok": bool(self.process_window_ok),
        }


EBM_THERMAL_PRESETS: dict[str, EbmProcessSpec] = {
    "ti64_aerospace_bracket": EbmProcessSpec(
        accelerating_voltage_kv=60.0,
        beam_current_ma=14.0,
        beam_efficiency=0.82,
        scan_speed_mm_s=3200.0,
        hatch_spacing=0.12 * mm,
        layer_thickness=0.05 * mm,
        beam_spot_diameter=0.25 * mm,
        preheat_temp_c=730.0,
        preheat_sinter_factor=0.85,
    ),
    "ti64_orthopedic_lattice": EbmProcessSpec(
        accelerating_voltage_kv=60.0,
        beam_current_ma=9.5,
        beam_efficiency=0.82,
        scan_speed_mm_s=2400.0,
        hatch_spacing=0.10 * mm,
        layer_thickness=0.05 * mm,
        beam_spot_diameter=0.20 * mm,
        preheat_temp_c=700.0,
        preheat_sinter_factor=0.88,
    ),
    "in718_turbine_vane": EbmProcessSpec(
        accelerating_voltage_kv=60.0,
        beam_current_ma=16.0,
        beam_efficiency=0.80,
        scan_speed_mm_s=2600.0,
        hatch_spacing=0.12 * mm,
        layer_thickness=0.05 * mm,
        beam_spot_diameter=0.26 * mm,
        preheat_temp_c=980.0,
        preheat_sinter_factor=0.90,
        material=EbmMaterialSpec(
            name="Inconel-718",
            melting_temp_c=1336.0,
            density_kg_m3=8190.0,
            specific_heat_j_kgk=580.0,
            thermal_conductivity_w_mk=21.0,
            latent_heat_j_kg=270_000.0,
            preheat_min_c=920.0,
            preheat_max_c=1060.0,
            electrical_conductivity_s_m=8.0e5,
            powder_d50_um=65.0,
        ),
    ),
}


def analyze_ebm_thermal(spec: EbmProcessSpec) -> EbmThermalResult:
    """Analyze EBM preheat window, energy density, smoke-event risk & melt-pool depth."""
    d = spec.validate()
    hatch = d["hatch"]
    layer = d["layer"]
    spot = d["spot"]
    mat = spec.material

    # 1. Beam power & volumetric energy density (J/mm^3)
    beam_power_w = spec.accelerating_voltage_kv * spec.beam_current_ma  # kV * mA = W
    absorbed_w = beam_power_w * spec.beam_efficiency
    ved_j_mm3 = absorbed_w / (spec.scan_speed_mm_s * hatch * layer)

    # 2. Preheat window check
    if spec.preheat_temp_c < mat.preheat_min_c:
        preheat_in_window = False
        preheat_status = "under_preheated"
    elif spec.preheat_temp_c > mat.preheat_max_c:
        preheat_in_window = False
        preheat_status = "over_sintered"
    else:
        preheat_in_window = True
        preheat_status = "optimal"

    # 3. Rosenthal-based melt-pool depth & width estimation
    delta_t_melt = mat.melting_temp_c - spec.preheat_temp_c
    # Effective enthalpy per unit volume to melt from preheat temperature (J/m^3)
    h_melt_j_m3 = mat.density_kg_m3 * (mat.specific_heat_j_kgk * delta_t_melt + mat.latent_heat_j_kg)
    v_m_s = spec.scan_speed_mm_s * 1e-3
    # Conduction-mode semi-circular melt pool cross-section: pi/2 * d^2 * v * h_melt ~ eta_melt * P_abs
    # Account for conduction losses via thermal diffusivity Peclet correction
    alpha_th = mat.thermal_conductivity_w_mk / (mat.density_kg_m3 * mat.specific_heat_j_kgk)
    pe = max(0.2, v_m_s * (spot * 1e-3) / (4.0 * alpha_th))
    melting_eff = min(0.55, 0.25 + 0.15 * math.log1p(pe))
    area_melt_m2 = (melting_eff * absorbed_w) / max(1e-9, v_m_s * h_melt_j_m3)
    depth_m = math.sqrt((2.0 * area_melt_m2) / math.pi)
    depth_um = depth_m * 1e6
    width_um = max(spot * 1000.0 * 0.85, 2.0 * depth_um)
    dilution = depth_um / (layer * 1000.0)

    # 4. Electrostatic smoke-event charge index (< 1.0 is safe)
    # Smoke occurs when trapped negative charge repulsion exceeds gravity + sinter-neck cohesion.
    # Higher current density, finer powder, and weaker pre-sintering raise smoke risk.
    spot_area_mm2 = math.pi * ((0.5 * spot) ** 2)
    current_density_ma_mm2 = spec.beam_current_ma / max(1e-6, spot_area_mm2)
    sinter_stabilization = 0.20 + 0.80 * spec.preheat_sinter_factor
    particle_scale = (70.0 / max(15.0, mat.powder_d50_um)) ** 1.5
    cond_scale = (5.8e5 / max(1e4, mat.electrical_conductivity_s_m)) ** 0.3
    smoke_index = (current_density_ma_mm2 / 550.0) * particle_scale * cond_scale / sinter_stabilization
    smoke_safe = smoke_index < 1.0

    # 5. Residual stress factor relative to room-temp (25 C) LPBF (0 = stress-free, 1 = cold-bed LPBF)
    cold_delta_t = mat.melting_temp_c - 25.0
    residual_stress_factor = max(0.05, (delta_t_melt / cold_delta_t) ** 1.35)

    # 6. Volumetric build rate (cm^3/hr)
    build_rate_cm3_hr = (spec.scan_speed_mm_s * hatch * layer) * 3600.0 * 1e-3

    process_ok = (
        preheat_in_window
        and smoke_safe
        and 1.2 <= dilution <= 4.5
        and 15.0 <= ved_j_mm3 <= 120.0
    )

    return EbmThermalResult(
        material_name=mat.name,
        beam_power_w=float(beam_power_w),
        absorbed_power_w=float(absorbed_w),
        volumetric_energy_density_j_mm3=float(ved_j_mm3),
        preheat_temp_c=float(spec.preheat_temp_c),
        preheat_in_window=bool(preheat_in_window),
        preheat_status=preheat_status,
        melt_pool_depth_um=float(depth_um),
        melt_pool_width_um=float(width_um),
        dilution_ratio=float(dilution),
        smoke_charge_index=float(smoke_index),
        smoke_event_safe=bool(smoke_safe),
        residual_stress_factor=float(residual_stress_factor),
        build_rate_cm3_hr=float(build_rate_cm3_hr),
        process_window_ok=bool(process_ok),
    )
