"""Hero Assembly v6: OCC 6U CubeSat / SmallSat Spacecraft Bus & Solar-Array Package.

Pure-Python spacecraft systems sizing (zero OCC/PyQt6/OpenGL at import):
- 6U CDS envelope (100 x 226.3 x 366 mm) & mass budget (<= 12 kg) with 8-part BOM.
- LEO orbital period, eclipse fraction, orbit-average solar power vs battery DoD.
- Hot/cold radiative orbital equilibrium temperatures (Stefan-Boltzmann).
- Launch quasi-static + Miles 3-sigma random-vibration structural safety factor.
- Full Markdown engineering dossier and JSON `.to_dict()` export.

Lazy OCC B-Rep builder (`build_cubesat_6u_occ`):
- Parametric 5-solid compound: hollow 6U chassis frame, twin deployed solar-panel
  wings, star-tracker baffle cone, and S-band patch antenna (`BRepCheck_Analyzer`
  validity, per-part & total volumes, bounding box & optional STEP export).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from pathlib import Path
from typing import Any

from pint import Quantity

from kenforma.units import mm

EARTH_RADIUS_KM: float = 6371.0
EARTH_MU_KM3_S2: float = 398_600.4418
STEFAN_BOLTZMANN: float = 5.670374419e-8
GRAVITY_M_S2: float = 9.80665


def _length_mm(val: Any, name: str) -> float:
    if not isinstance(val, Quantity):
        raise TypeError(f"{name} must be a Pint length Quantity, got {type(val).__name__}")
    try:
        out = float(val.to(mm).magnitude)
    except Exception as exc:
        raise TypeError(f"{name} must have length dimensionality: {exc}") from exc
    if not math.isfinite(out) or out <= 0.0:
        raise ValueError(f"{name} must be finite and > 0 mm, got {out!r}")
    return out


def _positive(val: float, name: str) -> float:
    out = float(val)
    if not math.isfinite(out) or out <= 0.0:
        raise ValueError(f"{name} must be finite and > 0, got {val!r}")
    return out


@dataclass(frozen=True)
class CubeSat6USpec:
    """Parametric 6U CubeSat / SmallSat spacecraft bus & mission specification."""

    bus_x: Quantity = 100.0 * mm
    bus_y: Quantity = 226.3 * mm
    bus_z: Quantity = 366.0 * mm
    chassis_wall: Quantity = 3.0 * mm
    wing_span: Quantity = 340.0 * mm
    wing_width: Quantity = 210.0 * mm
    wing_thickness: Quantity = 4.0 * mm
    baffle_base_od: Quantity = 48.0 * mm
    baffle_tip_od: Quantity = 72.0 * mm
    baffle_length: Quantity = 65.0 * mm
    patch_size: Quantity = 64.0 * mm
    patch_thickness: Quantity = 6.0 * mm
    orbit_altitude_km: float = 550.0
    solar_flux_w_m2: float = 1361.0
    solar_cell_efficiency: float = 0.295
    solar_packing_factor: float = 0.85
    eps_efficiency: float = 0.88
    payload_avg_power_w: float = 12.0
    bus_avg_power_w: float = 8.0
    battery_capacity_wh: float = 90.0
    absorptivity_alpha: float = 0.35
    emissivity_epsilon: float = 0.82
    albedo_factor: float = 0.30
    earth_ir_w_m2: float = 237.0
    quasi_static_g: float = 12.0
    first_mode_hz: float = 110.0
    random_vib_asd_g2_hz: float = 0.08
    transmissibility_q: float = 12.0
    chassis_yield_mpa: float = 275.0
    max_cds_mass_kg: float = 12.0


@dataclass(frozen=True)
class CubeSatBomItem:
    """Single line item in the 8-part 6U CubeSat spacecraft BOM."""

    item_no: int
    part_number: str
    subsystem: str
    material: str
    qty: int
    unit_mass_kg: float
    extended_mass_kg: float
    unit_cost_usd: float
    extended_cost_usd: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class CubeSat6USizingResult:
    """6U CubeSat CDS envelope, power/battery, thermal, launch & 8-part BOM summary."""

    cds_envelope_ok: bool
    total_mass_kg: float
    mass_margin_kg: float
    mass_ok: bool
    orbit_period_min: float
    eclipse_fraction: float
    peak_solar_power_w: float
    orbit_avg_solar_power_w: float
    total_load_power_w: float
    power_margin_pct: float
    eclipse_energy_wh: float
    eclipse_dod_pct: float
    hot_equilibrium_temp_c: float
    cold_equilibrium_temp_c: float
    miles_3sigma_g: float
    combined_launch_g: float
    launch_axial_stress_mpa: float
    launch_structural_sf: float
    analytical_occ_volumes_mm3: dict[str, float]
    total_bom_cost_usd: float
    passes_design: bool
    bom: tuple[CubeSatBomItem, ...]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["analytical_occ_volumes_mm3"] = dict(self.analytical_occ_volumes_mm3)
        data["bom"] = [b.to_dict() for b in self.bom]
        return data

    def to_markdown(self) -> str:
        lines = [
            "### 6U CubeSat Spacecraft Bus Engineering Dossier",
            "",
            f"- **CDS Envelope / Mass:** OK={self.cds_envelope_ok} | {self.total_mass_kg:.2f} kg (Margin {self.mass_margin_kg:.2f} kg)",
            f"- **Orbit / Eclipse:** {self.orbit_period_min:.1f} min | Eclipse {self.eclipse_fraction * 100.0:.1f}%",
            f"- **Power Budget:** Peak {self.peak_solar_power_w:.1f} W | Orbit-Avg {self.orbit_avg_solar_power_w:.1f} W vs Load {self.total_load_power_w:.1f} W (Margin {self.power_margin_pct:.1f}%)",
            f"- **Battery Eclipse DoD:** {self.eclipse_dod_pct:.1f}% ({self.eclipse_energy_wh:.1f} Wh draw)",
            f"- **LEO Thermal Equilibrium:** Cold {self.cold_equilibrium_temp_c:.1f} C | Hot {self.hot_equilibrium_temp_c:.1f} C",
            f"- **Launch Loads (QS + Miles 3-sigma):** {self.combined_launch_g:.1f} g | Chassis SF {self.launch_structural_sf:.2f}x",
            f"- **Total Spacecraft BOM Cost:** ${self.total_bom_cost_usd:,.0f}",
            "",
            "| # | Part Number | Subsystem | Material | Qty | Ext Mass (kg) | Ext Cost ($) |",
            "|---:|---|---|---|---:|---:|---:|",
        ]
        for b in self.bom:
            lines.append(
                f"| {b.item_no} | {b.part_number} | {b.subsystem} | {b.material} | "
                f"{b.qty} | {b.extended_mass_kg:.3f} | {b.extended_cost_usd:,.0f} |"
            )
        return "\n".join(lines)


def _validate_cubesat(spec: CubeSat6USpec) -> dict[str, float]:
    keys = (
        ("bx", spec.bus_x, "bus_x"),
        ("by", spec.bus_y, "bus_y"),
        ("bz", spec.bus_z, "bus_z"),
        ("wall", spec.chassis_wall, "chassis_wall"),
        ("w_span", spec.wing_span, "wing_span"),
        ("w_wid", spec.wing_width, "wing_width"),
        ("w_thk", spec.wing_thickness, "wing_thickness"),
        ("baf_b", spec.baffle_base_od, "baffle_base_od"),
        ("baf_t", spec.baffle_tip_od, "baffle_tip_od"),
        ("baf_l", spec.baffle_length, "baffle_length"),
        ("p_sz", spec.patch_size, "patch_size"),
        ("p_thk", spec.patch_thickness, "patch_thickness"),
    )
    d = {k: _length_mm(v, label) for k, v, label in keys}
    if min(d["bx"], d["by"], d["bz"]) <= 2.0 * d["wall"]:
        raise ValueError("chassis_wall is too thick for bus dimensions")
    for val, name in (
        (spec.solar_cell_efficiency, "solar_cell_efficiency"),
        (spec.solar_packing_factor, "solar_packing_factor"),
        (spec.eps_efficiency, "eps_efficiency"),
        (spec.absorptivity_alpha, "absorptivity_alpha"),
        (spec.emissivity_epsilon, "emissivity_epsilon"),
    ):
        v = _positive(val, name)
        if v > 1.0:
            raise ValueError(f"{name} must be <= 1.0, got {v!r}")
    d["alt_km"] = _positive(spec.orbit_altitude_km, "orbit_altitude_km")
    d["s0"] = _positive(spec.solar_flux_w_m2, "solar_flux_w_m2")
    d["eta_c"] = float(spec.solar_cell_efficiency)
    d["pack"] = float(spec.solar_packing_factor)
    d["eta_eps"] = float(spec.eps_efficiency)
    d["p_load"] = _positive(spec.payload_avg_power_w + spec.bus_avg_power_w, "total_load_power_w")
    d["batt_wh"] = _positive(spec.battery_capacity_wh, "battery_capacity_wh")
    d["alpha"] = float(spec.absorptivity_alpha)
    d["eps"] = float(spec.emissivity_epsilon)
    d["albedo"] = max(0.0, float(spec.albedo_factor))
    d["q_ir"] = _positive(spec.earth_ir_w_m2, "earth_ir_w_m2")
    d["qs_g"] = _positive(spec.quasi_static_g, "quasi_static_g")
    d["fn"] = _positive(spec.first_mode_hz, "first_mode_hz")
    d["asd"] = _positive(spec.random_vib_asd_g2_hz, "random_vib_asd_g2_hz")
    d["q_fac"] = _positive(spec.transmissibility_q, "transmissibility_q")
    d["sy"] = _positive(spec.chassis_yield_mpa, "chassis_yield_mpa")
    d["max_m"] = _positive(spec.max_cds_mass_kg, "max_cds_mass_kg")
    return d


def analyze_cubesat_6u(spec: CubeSat6USpec) -> CubeSat6USizingResult:
    """Evaluate 6U CubeSat CDS compliance, power/battery, thermal, launch & 8-part BOM."""
    d = _validate_cubesat(spec)
    cds_ok = bool(d["bx"] <= 100.5 and d["by"] <= 226.8 and d["bz"] <= 366.5)

    # Analytical OCC solid volumes (mm^3)
    w = d["wall"]
    v_chassis = (d["bx"] * d["by"] * d["bz"]) - ((d["bx"] - 2.0 * w) * (d["by"] - 2.0 * w) * (d["bz"] - 2.0 * w))
    v_wing = d["w_span"] * d["w_wid"] * d["w_thk"]
    r_b, r_t = 0.5 * d["baf_b"], 0.5 * d["baf_t"]
    v_baffle = (math.pi * d["baf_l"] / 3.0) * (r_b * r_b + r_b * r_t + r_t * r_t)
    v_patch = d["p_sz"] * d["p_sz"] * d["p_thk"]
    occ_vols = {
        "chassis_6u_frame": v_chassis,
        "solar_wing_port": v_wing,
        "solar_wing_stbd": v_wing,
        "star_tracker_baffle": v_baffle,
        "sband_patch_antenna": v_patch,
    }

    m_chassis = (v_chassis * 1e-9) * 2700.0
    m_wing = (v_wing * 1e-9) * 1650.0
    bom_rows = (
        (1, "KF-6U-100", "6U Machined Spacecraft Chassis Frame", "Al 6061-T6", 1, m_chassis, 6500.0),
        (2, "KF-6U-200", "Triple-Junction GaAs Deployable Solar Wing", "CFRP / GaAs", 2, m_wing, 14500.0),
        (3, "KF-6U-300", "EPS Controller & 90 Wh Li-Ion Battery Pack", "Li-Ion / PCB", 1, 1.35, 11000.0),
        (4, "KF-6U-400", "3-Axis Reaction Wheel & Magnetorquer ADCS", "Al / Steel / Cu", 1, 1.15, 24000.0),
        (5, "KF-6U-500", "Star-Tracker Camera & Stray-Light Baffle", "Al 6061 / Glass", 1, 0.38, 18500.0),
        (6, "KF-6U-600", "S-Band Patch Antenna & SDR Transceiver", "Rogers / Al", 1, 0.42, 9500.0),
        (7, "KF-6U-700", "Radiation-Tolerant Flight Computer (OBC)", "PCB / Al", 1, 0.32, 8500.0),
        (8, "KF-6U-800", "Primary Optical/RF Mission Payload", "Al / Optics", 1, 2.80, 42000.0),
    )
    bom = tuple(
        CubeSatBomItem(idx, pn, sub, mat, qty, um, um * qty, uc, uc * qty)
        for idx, pn, sub, mat, qty, um, uc in bom_rows
    )
    tot_mass = sum(b.extended_mass_kg for b in bom)
    mass_margin = d["max_m"] - tot_mass
    mass_ok = bool(tot_mass <= d["max_m"])

    # LEO orbital period & eclipse geometry
    a_km = EARTH_RADIUS_KM + d["alt_km"]
    t_orbit_s = 2.0 * math.pi * math.sqrt((a_km ** 3) / EARTH_MU_KM3_S2)
    t_orbit_min = t_orbit_s / 60.0
    eclipse_frac = math.asin(EARTH_RADIUS_KM / a_km) / math.pi
    sunlit_frac = 1.0 - eclipse_frac

    # Solar power & eclipse battery DoD
    a_solar_m2 = 2.0 * (d["w_span"] * d["w_wid"] * 1e-6)
    p_peak = d["s0"] * a_solar_m2 * d["eta_c"] * d["pack"]
    p_avg_gen = p_peak * sunlit_frac * d["eta_eps"]
    p_margin_pct = ((p_avg_gen - d["p_load"]) / d["p_load"]) * 100.0
    e_eclipse_wh = d["p_load"] * ((t_orbit_s / 3600.0) * eclipse_frac) / d["eta_eps"]
    dod_pct = (e_eclipse_wh / d["batt_wh"]) * 100.0

    # Hot / Cold radiative orbital equilibrium temperatures
    a_bus_m2 = 2.0 * (d["bx"] * d["by"] + d["by"] * d["bz"] + d["bx"] * d["bz"]) * 1e-6
    a_proj_m2 = 0.25 * a_bus_m2
    q_hot = d["alpha"] * a_proj_m2 * d["s0"] * (1.0 + d["albedo"]) + d["eps"] * a_proj_m2 * d["q_ir"] + d["p_load"]
    q_cold = d["eps"] * a_proj_m2 * d["q_ir"] + 0.4 * d["p_load"]
    t_hot_c = ((q_hot / (d["eps"] * STEFAN_BOLTZMANN * a_bus_m2)) ** 0.25) - 273.15
    t_cold_c = ((q_cold / (d["eps"] * STEFAN_BOLTZMANN * a_bus_m2)) ** 0.25) - 273.15

    # Launch quasi-static + Miles 3-sigma random vibration
    g_rms = math.sqrt((math.pi / 2.0) * d["fn"] * d["q_fac"] * d["asd"])
    g_3sig = 3.0 * g_rms
    g_comb = d["qs_g"] + g_3sig
    a_wall_z_mm2 = (d["bx"] * d["by"]) - ((d["bx"] - 2.0 * w) * (d["by"] - 2.0 * w))
    sigma_launch = (tot_mass * GRAVITY_M_S2 * g_comb) / a_wall_z_mm2
    launch_sf = d["sy"] / sigma_launch

    passes = bool(cds_ok and mass_ok and p_margin_pct >= 15.0 and dod_pct <= 35.0 and launch_sf >= 2.0)

    return CubeSat6USizingResult(
        cds_envelope_ok=cds_ok,
        total_mass_kg=tot_mass,
        mass_margin_kg=mass_margin,
        mass_ok=mass_ok,
        orbit_period_min=t_orbit_min,
        eclipse_fraction=eclipse_frac,
        peak_solar_power_w=p_peak,
        orbit_avg_solar_power_w=p_avg_gen,
        total_load_power_w=d["p_load"],
        power_margin_pct=p_margin_pct,
        eclipse_energy_wh=e_eclipse_wh,
        eclipse_dod_pct=dod_pct,
        hot_equilibrium_temp_c=t_hot_c,
        cold_equilibrium_temp_c=t_cold_c,
        miles_3sigma_g=g_3sig,
        combined_launch_g=g_comb,
        launch_axial_stress_mpa=sigma_launch,
        launch_structural_sf=launch_sf,
        analytical_occ_volumes_mm3=occ_vols,
        total_bom_cost_usd=sum(b.extended_cost_usd for b in bom),
        passes_design=passes,
        bom=bom,
    )


@dataclass(frozen=True)
class OCCCubeSat6UResult:
    """Result of lazy OCC B-Rep 6U CubeSat compound construction."""

    shape: Any
    valid: bool
    solid_count: int
    part_volumes_mm3: dict[str, float]
    total_volume_mm3: float
    bbox_mm: tuple[float, float, float, float, float, float]
    sizing: CubeSat6USizingResult
    step_path: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "valid": self.valid,
            "solid_count": self.solid_count,
            "part_volumes_mm3": dict(self.part_volumes_mm3),
            "total_volume_mm3": self.total_volume_mm3,
            "bbox_mm": list(self.bbox_mm),
            "step_path": self.step_path,
            "sizing": self.sizing.to_dict(),
        }


def build_cubesat_6u_occ(
    spec: CubeSat6USpec,
    *,
    step_out: str | Path | None = None,
) -> OCCCubeSat6UResult:
    """Build 5-solid parametric OCC compound for the 6U CubeSat bus & solar wings."""
    sizing = analyze_cubesat_6u(spec)
    d = _validate_cubesat(spec)

    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCone
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer
    from OCC.Core.TopoDS import TopoDS_Compound

    bx, by, bz, w = d["bx"], d["by"], d["bz"], d["wall"]
    outer = BRepPrimAPI_MakeBox(gp_Pnt(-0.5 * bx, -0.5 * by, 0.0), bx, by, bz).Shape()
    inner = BRepPrimAPI_MakeBox(gp_Pnt(-0.5 * bx + w, -0.5 * by + w, w), bx - 2.0 * w, by - 2.0 * w, bz - 2.0 * w).Shape()
    chassis = BRepAlgoAPI_Cut(outer, inner).Shape()
    z_wing = 0.5 * (bz - d["w_wid"])
    wing_port = BRepPrimAPI_MakeBox(gp_Pnt(-0.5 * d["w_thk"], -0.5 * by - d["w_span"], z_wing), d["w_thk"], d["w_span"], d["w_wid"]).Shape()
    wing_stbd = BRepPrimAPI_MakeBox(gp_Pnt(-0.5 * d["w_thk"], 0.5 * by, z_wing), d["w_thk"], d["w_span"], d["w_wid"]).Shape()
    baffle = BRepPrimAPI_MakeCone(gp_Ax2(gp_Pnt(0.0, 0.0, bz), gp_Dir(0.0, 0.0, 1.0)), 0.5 * d["baf_b"], 0.5 * d["baf_t"], d["baf_l"]).Shape()
    patch = BRepPrimAPI_MakeBox(gp_Pnt(0.5 * bx, -0.5 * d["p_sz"], 0.5 * (bz - d["p_sz"])), d["p_thk"], d["p_sz"], d["p_sz"]).Shape()

    parts = {
        "chassis_6u_frame": chassis,
        "solar_wing_port": wing_port,
        "solar_wing_stbd": wing_stbd,
        "star_tracker_baffle": baffle,
        "sband_patch_antenna": patch,
    }
    compound = TopoDS_Compound()
    builder = BRep_Builder()
    builder.MakeCompound(compound)
    part_vols: dict[str, float] = {}
    all_valid = True
    for name, solid in parts.items():
        if not BRepCheck_Analyzer(solid).IsValid():
            all_valid = False
        props = GProp_GProps()
        brepgprop.VolumeProperties(solid, props)
        part_vols[name] = float(props.Mass())
        builder.Add(compound, solid)

    all_valid = all_valid and bool(BRepCheck_Analyzer(compound).IsValid())
    box = Bnd_Box()
    brepbndlib.Add(compound, box)
    bbox = tuple(float(v) for v in box.Get())

    written_step: str | None = None
    if step_out is not None:
        out_path = Path(step_out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        writer = STEPControl_Writer()
        writer.Transfer(compound, STEPControl_AsIs)
        status = writer.Write(str(out_path))
        if status != IFSelect_RetDone:
            raise RuntimeError(f"STEP export failed with status {status}")
        written_step = str(out_path)

    return OCCCubeSat6UResult(
        shape=compound,
        valid=all_valid,
        solid_count=len(parts),
        part_volumes_mm3=part_vols,
        total_volume_mm3=float(sum(part_vols.values())),
        bbox_mm=bbox,
        sizing=sizing,
        step_path=written_step,
    )
