"""Hero Assembly v3: OCC centrifugal compressor / turbocharger engineering package.

Pure-Python aerothermal & rotordynamic sizing:
- Centrifugal compressor Euler work, tip-speed Mach number, pressure ratio,
  and shaft power.
- Impeller blade centrifugal root stress (Ti-6Al-4V / Inconel 718 / Al 2618).
- Shaft bending critical speed (Rayleigh-Dunkerley) and bearing DN check.
- Structured multi-part BOM and Markdown engineering dossier.

OCC B-Rep builder (``build_turbocharger_rotor_occ``, lazy OCC imports only):
- Parametric rotor shaft + tapered compressor impeller hub + radial blades +
  turbine wheel compound with ``BRepCheck_Analyzer`` validity & volume checks.

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from pint import Quantity

from kenforma.units import mm

TURBO_ALLOY_PRESETS: dict[str, dict[str, float]] = {
    'ti6al4v': {'density_kg_m3': 4430.0, 'yield_mpa': 880.0, 'e_gpa': 114.0, 'max_temp_c': 400.0},
    'inconel_718': {'density_kg_m3': 8190.0, 'yield_mpa': 1035.0, 'e_gpa': 205.0, 'max_temp_c': 700.0},
    'al_2618': {'density_kg_m3': 2760.0, 'yield_mpa': 370.0, 'e_gpa': 74.5, 'max_temp_c': 220.0},
}


def _length_mm(val: Any, name: str) -> float:
    if not isinstance(val, Quantity):
        raise TypeError(f'{name} must be a Pint length Quantity (e.g. 60 * mm), got {type(val).__name__}.')
    if not val.check('[length]'):
        raise TypeError(f'{name} must have length dimensions, got {val.dimensionality}.')
    mag = float(val.to(mm).magnitude)
    if not math.isfinite(mag) or mag <= 0.0:
        raise ValueError(f'{name} must be finite and > 0, got {mag!r}.')
    return mag


def _pos_float(val: Any, name: str) -> float:
    fval = float(val)
    if not math.isfinite(fval) or fval <= 0.0:
        raise ValueError(f'{name} must be finite and > 0, got {val!r}.')
    return fval


@dataclass(frozen=True)
class TurbochargerSizingResult:
    """Aerothermal, structural, rotordynamic, and BOM summary for a turbocharger."""

    rpm: float
    mass_flow_kg_s: float
    tip_speed_m_s: float
    tip_mach: float
    euler_work_kj_kg: float
    pressure_ratio: float
    outlet_temp_k: float
    compressor_power_kw: float
    impeller_alloy: str
    blade_centrifugal_stress_mpa: float
    blade_safety_factor: float
    first_critical_speed_rpm: float
    critical_speed_margin_ratio: float
    bearing_dn_mm_rpm: float
    bearing_dn_ok: bool
    passes_design: bool
    bom: tuple[dict[str, Any], ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            'rpm': round(self.rpm, 2),
            'mass_flow_kg_s': round(self.mass_flow_kg_s, 4),
            'tip_speed_m_s': round(self.tip_speed_m_s, 4),
            'tip_mach': round(self.tip_mach, 4),
            'euler_work_kj_kg': round(self.euler_work_kj_kg, 4),
            'pressure_ratio': round(self.pressure_ratio, 4),
            'outlet_temp_k': round(self.outlet_temp_k, 2),
            'compressor_power_kw': round(self.compressor_power_kw, 4),
            'impeller_alloy': self.impeller_alloy,
            'blade_centrifugal_stress_mpa': round(self.blade_centrifugal_stress_mpa, 4),
            'blade_safety_factor': round(self.blade_safety_factor, 4),
            'first_critical_speed_rpm': round(self.first_critical_speed_rpm, 2),
            'critical_speed_margin_ratio': round(self.critical_speed_margin_ratio, 4),
            'bearing_dn_mm_rpm': round(self.bearing_dn_mm_rpm, 2),
            'bearing_dn_ok': self.bearing_dn_ok,
            'passes_design': self.passes_design,
            'bom': list(self.bom),
        }

    def to_markdown(self) -> str:
        status = 'PASS' if self.passes_design else 'REVIEW REQUIRED'
        lines = [
            f'# Turbocharger Engineering Dossier ({status})',
            '',
            f'- **Speed / Flow:** {self.rpm:.0f} RPM | {self.mass_flow_kg_s:.3f} kg/s',
            f'- **Pressure Ratio:** {self.pressure_ratio:.3f} (Power: {self.compressor_power_kw:.2f} kW)',
            f'- **Tip Speed / Mach:** {self.tip_speed_m_s:.1f} m/s (M = {self.tip_mach:.3f})',
            f'- **Impeller Stress ({self.impeller_alloy}):** {self.blade_centrifugal_stress_mpa:.1f} MPa (SF = {self.blade_safety_factor:.2f})',
            f'- **1st Critical Speed:** {self.first_critical_speed_rpm:.0f} RPM (margin ratio = {self.critical_speed_margin_ratio:.2f})',
            f'- **Bearing DN:** {self.bearing_dn_mm_rpm:.0f} mm*RPM (ok={self.bearing_dn_ok})',
            '',
            '## Rotor Assembly BOM',
            '',
            '| Part No | Description | Material | Qty | Mass (g) |',
            '|---|---|---|---:|---:|',
        ]
        for row in self.bom:
            lines.append(
                f"| {row['part_number']} | {row['name']} | {row['material']} | {row['qty']} | {row['mass_g']:.1f} |"
            )
        return '\n'.join(lines)


@dataclass(frozen=True)
class OCCTurbochargerResult:
    """OCC B-Rep turbocharger rotor compound coupled with engineering sizing."""

    compound: Any
    valid: bool
    part_count: int
    total_volume_mm3: float
    bbox_mm: tuple[float, float, float, float, float, float]
    sizing_result: TurbochargerSizingResult

    def to_dict(self) -> dict[str, Any]:
        return {
            'valid': self.valid,
            'part_count': self.part_count,
            'total_volume_mm3': round(self.total_volume_mm3, 4),
            'bbox_mm': [round(v, 4) for v in self.bbox_mm],
            'sizing_result': self.sizing_result.to_dict(),
        }


def size_turbocharger(
    impeller_tip_diameter: Any = 64.0 * mm,
    impeller_hub_diameter: Any = 20.0 * mm,
    turbine_diameter: Any = 58.0 * mm,
    shaft_diameter: Any = 10.0 * mm,
    bearing_span: Any = 55.0 * mm,
    rpm: float = 95000.0,
    mass_flow_kg_s: float = 0.22,
    inlet_temp_k: float = 293.15,
    slip_factor: float = 0.88,
    isentropic_eff: float = 0.78,
    n_blades: int = 12,
    impeller_alloy: str = 'ti6al4v',
    turbine_alloy: str = 'inconel_718',
    bearing_dn_limit: float = 1.5e6,
) -> TurbochargerSizingResult:
    """Perform aerothermal, centrifugal stress, critical-speed, and DN sizing."""
    d_tip_mm = _length_mm(impeller_tip_diameter, 'impeller_tip_diameter')
    d_hub_mm = _length_mm(impeller_hub_diameter, 'impeller_hub_diameter')
    d_turb_mm = _length_mm(turbine_diameter, 'turbine_diameter')
    d_shaft_mm = _length_mm(shaft_diameter, 'shaft_diameter')
    span_mm = _length_mm(bearing_span, 'bearing_span')
    if d_hub_mm >= d_tip_mm:
        raise ValueError('impeller_hub_diameter must be < impeller_tip_diameter.')
    if d_shaft_mm >= d_hub_mm:
        raise ValueError('shaft_diameter must be < impeller_hub_diameter.')

    n_rpm = _pos_float(rpm, 'rpm')
    mdot = _pos_float(mass_flow_kg_s, 'mass_flow_kg_s')
    t_in = _pos_float(inlet_temp_k, 'inlet_temp_k')
    slip = _pos_float(slip_factor, 'slip_factor')
    eta = _pos_float(isentropic_eff, 'isentropic_eff')
    if slip > 1.0 or eta > 1.0:
        raise ValueError('slip_factor and isentropic_eff must be in (0, 1].')
    nb = int(n_blades)
    if nb < 4:
        raise ValueError(f'n_blades must be >= 4, got {n_blades!r}.')

    imp_key = str(impeller_alloy).strip().lower()
    turb_key = str(turbine_alloy).strip().lower()
    if imp_key not in TURBO_ALLOY_PRESETS:
        raise ValueError(f'Unknown impeller_alloy {impeller_alloy!r}.')
    if turb_key not in TURBO_ALLOY_PRESETS:
        raise ValueError(f'Unknown turbine_alloy {turbine_alloy!r}.')
    imp_mat = TURBO_ALLOY_PRESETS[imp_key]
    turb_mat = TURBO_ALLOY_PRESETS[turb_key]

    # 1. Aerothermal centrifugal compressor performance (air: gamma=1.4, R=287.05, cp=1005)
    gamma, r_air, cp_air = 1.4, 287.05, 1005.0
    omega = 2.0 * math.pi * n_rpm / 60.0
    r_tip_m = 0.5 * d_tip_mm * 1e-3
    r_hub_m = 0.5 * d_hub_mm * 1e-3
    u2 = omega * r_tip_m
    tip_mach = u2 / math.sqrt(gamma * r_air * t_in)
    w_euler_j_kg = slip * (u2 ** 2)
    dt_k = w_euler_j_kg / cp_air
    pr = (1.0 + eta * dt_k / t_in) ** (gamma / (gamma - 1.0))
    power_kw = mdot * w_euler_j_kg / 1000.0

    # 2. Impeller blade centrifugal root stress
    sigma_blade_mpa = 0.5 * imp_mat['density_kg_m3'] * (omega ** 2) * (r_tip_m ** 2 - r_hub_m ** 2) * 1e-6
    blade_sf = imp_mat['yield_mpa'] / sigma_blade_mpa

    # 3. Shaft 1st bending critical speed (simply-supported beam with shaft stiffness)
    e_shaft_pa = 207.0e9
    rho_shaft = 7850.0
    d_s_m = d_shaft_mm * 1e-3
    l_m = span_mm * 1e-3
    i_s = math.pi * (d_s_m ** 4) / 64.0
    a_s = 0.25 * math.pi * (d_s_m ** 2)
    f_cr_hz = (math.pi / (2.0 * (l_m ** 2))) * math.sqrt(e_shaft_pa * i_s / (rho_shaft * a_s))
    crit_rpm = f_cr_hz * 60.0
    crit_margin = crit_rpm / n_rpm

    # 4. Bearing DN check
    dn_val = d_shaft_mm * n_rpm
    dn_ok = dn_val <= _pos_float(bearing_dn_limit, 'bearing_dn_limit')

    # 5. Structured multi-part rotor BOM (approximate component masses in grams)
    shaft_len_m = (span_mm + 45.0) * 1e-3
    m_shaft_g = rho_shaft * a_s * shaft_len_m * 1000.0
    m_imp_g = imp_mat['density_kg_m3'] * (math.pi * (r_tip_m ** 2) * 0.014 * 0.45) * 1000.0
    m_turb_g = turb_mat['density_kg_m3'] * (math.pi * ((0.5 * d_turb_mm * 1e-3) ** 2) * 0.015 * 0.50) * 1000.0
    bom = (
        {'part_number': 'TC-SHF-001', 'name': 'Rotor Shaft', 'material': '4340 Steel', 'qty': 1, 'mass_g': round(m_shaft_g, 2)},
        {'part_number': 'TC-IMP-002', 'name': f'Compressor Impeller ({nb} blades)', 'material': imp_key, 'qty': 1, 'mass_g': round(m_imp_g, 2)},
        {'part_number': 'TC-TRB-003', 'name': 'Radial Turbine Wheel', 'material': turb_key, 'qty': 1, 'mass_g': round(m_turb_g, 2)},
        {'part_number': 'TC-BRG-004', 'name': 'Ceramic Hybrid Angular-Contact Bearing', 'material': 'Si3N4/52100', 'qty': 2, 'mass_g': 38.0},
        {'part_number': 'TC-NUT-005', 'name': 'Balanced Shaft Lock Nut', 'material': 'Inconel 718', 'qty': 1, 'mass_g': 8.5},
    )
    passes = (blade_sf >= 1.5) and (tip_mach <= 1.25) and dn_ok and (crit_margin >= 1.2)
    return TurbochargerSizingResult(
        rpm=n_rpm,
        mass_flow_kg_s=mdot,
        tip_speed_m_s=u2,
        tip_mach=tip_mach,
        euler_work_kj_kg=w_euler_j_kg / 1000.0,
        pressure_ratio=pr,
        outlet_temp_k=t_in + dt_k,
        compressor_power_kw=power_kw,
        impeller_alloy=imp_key,
        blade_centrifugal_stress_mpa=sigma_blade_mpa,
        blade_safety_factor=blade_sf,
        first_critical_speed_rpm=crit_rpm,
        critical_speed_margin_ratio=crit_margin,
        bearing_dn_mm_rpm=dn_val,
        bearing_dn_ok=dn_ok,
        passes_design=passes,
        bom=bom,
    )


def build_turbocharger_rotor_occ(
    impeller_tip_diameter: Any = 64.0 * mm,
    impeller_hub_diameter: Any = 20.0 * mm,
    turbine_diameter: Any = 58.0 * mm,
    shaft_diameter: Any = 10.0 * mm,
    bearing_span: Any = 55.0 * mm,
    rpm: float = 95000.0,
    mass_flow_kg_s: float = 0.22,
    n_blades: int = 8,
    blade_thickness: Any = 1.6 * mm,
) -> OCCTurbochargerResult:
    """Build a valid OCC B-Rep compound of shaft, tapered impeller hub, radial blades, and turbine."""
    sizing = size_turbocharger(
        impeller_tip_diameter=impeller_tip_diameter,
        impeller_hub_diameter=impeller_hub_diameter,
        turbine_diameter=turbine_diameter,
        shaft_diameter=shaft_diameter,
        bearing_span=bearing_span,
        rpm=rpm,
        mass_flow_kg_s=mass_flow_kg_s,
        n_blades=n_blades,
    )
    d_tip = _length_mm(impeller_tip_diameter, 'impeller_tip_diameter')
    d_hub = _length_mm(impeller_hub_diameter, 'impeller_hub_diameter')
    d_turb = _length_mm(turbine_diameter, 'turbine_diameter')
    d_shaft = _length_mm(shaft_diameter, 'shaft_diameter')
    span = _length_mm(bearing_span, 'bearing_span')
    bt = _length_mm(blade_thickness, 'blade_thickness')

    # Lazy OCC imports — never imported at module load time.
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCone, BRepPrimAPI_MakeCylinder
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopoDS import TopoDS_Compound
    from OCC.Core.gp import gp_Ax1, gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf

    builder = BRep_Builder()
    compound = TopoDS_Compound()
    builder.MakeCompound(compound)

    # 1. Rotor shaft (z = 0..span + 40)
    shaft_len = span + 40.0
    shaft = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)), 0.5 * d_shaft, shaft_len).Shape()
    builder.Add(compound, shaft)

    # 2. Tapered compressor impeller hub at rear (z = 5..25)
    imp_z0, imp_h = 5.0, 20.0
    imp_hub = BRepPrimAPI_MakeCone(
        gp_Ax2(gp_Pnt(0.0, 0.0, imp_z0), gp_Dir(0.0, 0.0, 1.0)),
        0.5 * d_hub,
        0.5 * d_shaft + 1.5,
        imp_h,
    ).Shape()
    builder.Add(compound, imp_hub)

    # 3. Radial compressor blades positioned cleanly outside the hub radius
    r_blade_in = 0.5 * d_hub + 0.5
    blade_rad_len = 0.5 * d_tip - r_blade_in
    base_blade = BRepPrimAPI_MakeBox(
        gp_Pnt(r_blade_in, -0.5 * bt, imp_z0),
        gp_Pnt(r_blade_in + blade_rad_len, 0.5 * bt, imp_z0 + 12.0),
    ).Shape()
    z_axis = gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    for k in range(int(n_blades)):
        trsf = gp_Trsf()
        trsf.SetRotation(z_axis, 2.0 * math.pi * k / int(n_blades))
        blade = BRepBuilderAPI_Transform(base_blade, trsf, True).Shape()
        builder.Add(compound, blade)

    # 4. Radial turbine wheel cone at opposite end of shaft (z = shaft_len - 22..shaft_len - 4)
    turb_z0, turb_h = shaft_len - 22.0, 18.0
    turbine = BRepPrimAPI_MakeCone(
        gp_Ax2(gp_Pnt(0.0, 0.0, turb_z0), gp_Dir(0.0, 0.0, 1.0)),
        0.5 * d_turb,
        0.35 * d_turb,
        turb_h,
    ).Shape()
    builder.Add(compound, turbine)

    valid = bool(BRepCheck_Analyzer(compound).IsValid())
    props = GProp_GProps()
    brepgprop.VolumeProperties(compound, props)
    total_vol = float(props.Mass())

    box = Bnd_Box()
    brepbndlib.Add(compound, box)
    xmin, ymin, zmin, xmax, ymax, zmax = box.Get()

    return OCCTurbochargerResult(
        compound=compound,
        valid=valid,
        part_count=3 + int(n_blades),
        total_volume_mm3=total_vol,
        bbox_mm=(float(xmin), float(ymin), float(zmin), float(xmax), float(ymax), float(zmax)),
        sizing_result=sizing,
    )
