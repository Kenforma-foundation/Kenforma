"""OCC B-Rep axial-flow compressor rotor blisk builder & mean-line analyzer (Sprint 82 Track 1).

Builds a parametrically twisted, integrally bladed axial compressor rotor (blisk)
with hub bore and cambered airfoil blades lofted across spanwise sections, plus
mean-line aerodynamic and centrifugal root-stress sizing.

Zero OCC, PyQt6, or OpenGL imports at module load (all OCC imports are lazy).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pint import Quantity

from kenforma.units import mm


def _to_mm(val: Any, name: str) -> float:
    if isinstance(val, Quantity):
        return float(val.to(mm).magnitude)
    raise TypeError(f'{name} must be a length Quantity (e.g. 50 * mm), got {type(val).__name__}')


@dataclass(frozen=True)
class AxialCompressorSpec:
    """Parametric specification for an axial-flow compressor rotor blisk."""

    r_hub: Quantity = 45.0 * mm
    r_tip: Quantity = 95.0 * mm
    r_bore: Quantity = 18.0 * mm
    hub_length: Quantity = 36.0 * mm
    n_blades: int = 12
    root_chord: Quantity = 22.0 * mm
    tip_chord: Quantity = 26.0 * mm
    root_stagger_deg: float = 25.0
    tip_stagger_deg: float = 52.0
    thickness_ratio: float = 0.09
    camber_ratio: float = 0.06
    rpm: float = 14000.0
    inlet_temp_k: float = 288.15
    inlet_pressure_pa: float = 101325.0
    axial_velocity_m_s: float = 135.0
    polytropic_efficiency: float = 0.88
    density_kg_m3: float = 4430.0
    yield_strength_mpa: float = 880.0


@dataclass(frozen=True)
class AxialCompressorAnalysis:
    """Mean-line aerodynamic, structural, and inertial sizing metrics."""

    r_hub_mm: float
    r_tip_mm: float
    r_mean_mm: float
    blade_span_mm: float
    hub_tip_ratio: float
    tip_speed_m_s: float
    tip_mach_number: float
    mean_solidity: float
    stage_pressure_ratio: float
    stage_temp_rise_k: float
    blade_root_cf_stress_mpa: float
    root_stress_safety_factor: float
    estimated_mass_kg: float
    polar_inertia_kg_m2: float
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class AxialCompressorBRepResult:
    """OCC B-Rep build result for an axial compressor blisk."""

    shape: Any
    is_valid: bool
    n_solids: int
    n_blades: int
    volume_mm3: float
    surface_area_mm2: float
    bbox_mm: tuple[float, float, float, float, float, float]
    mass_kg: float
    analysis: AxialCompressorAnalysis


def analyze_axial_compressor(spec: AxialCompressorSpec) -> AxialCompressorAnalysis:
    """Pure-Python mean-line aerodynamic and centrifugal stress analysis."""
    r_hub = _to_mm(spec.r_hub, 'r_hub')
    r_tip = _to_mm(spec.r_tip, 'r_tip')
    r_bore = _to_mm(spec.r_bore, 'r_bore')
    hub_len = _to_mm(spec.hub_length, 'hub_length')
    c_root = _to_mm(spec.root_chord, 'root_chord')
    c_tip = _to_mm(spec.tip_chord, 'tip_chord')

    if r_bore <= 0.0 or r_bore >= r_hub:
        raise ValueError('Require 0 < r_bore < r_hub')
    if r_tip <= r_hub:
        raise ValueError('Require r_tip > r_hub')
    if hub_len <= 0.0 or spec.n_blades < 3:
        raise ValueError('Require hub_length > 0 and n_blades >= 3')
    if c_root <= 0.0 or c_tip <= 0.0:
        raise ValueError('Chords must be positive')
    if spec.rpm <= 0.0:
        raise ValueError('rpm must be positive')

    r_mean = 0.5 * (r_hub + r_tip)
    span = r_tip - r_hub
    hub_tip = r_hub / r_tip

    omega = 2.0 * math.pi * spec.rpm / 60.0
    u_tip = omega * (r_tip * 1e-3)
    u_mean = omega * (r_mean * 1e-3)

    gamma = 1.4
    r_gas = 287.05
    cp = gamma * r_gas / (gamma - 1.0)
    a0 = math.sqrt(gamma * r_gas * spec.inlet_temp_k)
    m_tip = u_tip / a0

    c_mean = 0.5 * (c_root + c_tip)
    pitch_mean = 2.0 * math.pi * r_mean / spec.n_blades
    solidity_mean = c_mean / pitch_mean

    # Mean-line turning estimate from camber & stagger
    stagger_mean_rad = math.radians(0.5 * (spec.root_stagger_deg + spec.tip_stagger_deg))
    theta_turn_rad = math.radians(min(32.0, 4.0 * math.degrees(math.atan(2.0 * spec.camber_ratio))))
    beta1 = min(math.radians(72.0), stagger_mean_rad + 0.5 * theta_turn_rad)
    beta2 = max(math.radians(5.0), stagger_mean_rad - 0.5 * theta_turn_rad)
    delta_v_theta = max(5.0, spec.axial_velocity_m_s * (math.tan(beta1) - math.tan(beta2)))
    delta_t0 = u_mean * delta_v_theta / cp
    pr = (1.0 + spec.polytropic_efficiency * delta_t0 / spec.inlet_temp_k) ** (gamma / (gamma - 1.0))

    # Tapered blade centrifugal root stress: sigma_cf = rho * w^2 * (rt^2 - rh^2)/2 * k_taper
    taper = c_tip / c_root
    k_taper = (1.0 + 0.5 * (taper - 1.0)) if taper >= 1.0 else 0.5 * (1.0 + taper)
    sigma_cf_pa = 0.5 * spec.density_kg_m3 * (omega ** 2) * ((r_tip * 1e-3) ** 2 - (r_hub * 1e-3) ** 2) * k_taper
    sigma_cf_mpa = sigma_cf_pa * 1e-6
    sf_root = spec.yield_strength_mpa / max(sigma_cf_mpa, 1e-9)

    # Mass & polar inertia estimates
    vol_hub_m3 = math.pi * ((r_hub * 1e-3) ** 2 - (r_bore * 1e-3) ** 2) * (hub_len * 1e-3)
    m_hub = spec.density_kg_m3 * vol_hub_m3
    i_hub = 0.5 * m_hub * ((r_hub * 1e-3) ** 2 + (r_bore * 1e-3) ** 2)

    blade_area_m2 = 0.68 * spec.thickness_ratio * (c_mean * 1e-3) ** 2
    m_blades = spec.n_blades * spec.density_kg_m3 * blade_area_m2 * (span * 1e-3)
    i_blades = m_blades * ((r_mean * 1e-3) ** 2 + ((span * 1e-3) ** 2) / 12.0)

    warnings: list[str] = []
    if m_tip > 1.15:
        warnings.append(f'Transonic/supersonic tip Mach {m_tip:.2f} > 1.15')
    if sf_root < 1.5:
        warnings.append(f'Low centrifugal root safety factor {sf_root:.2f} < 1.50')
    if solidity_mean < 0.6:
        warnings.append(f'Low mean solidity {solidity_mean:.2f} < 0.60')

    return AxialCompressorAnalysis(
        r_hub_mm=r_hub,
        r_tip_mm=r_tip,
        r_mean_mm=r_mean,
        blade_span_mm=span,
        hub_tip_ratio=hub_tip,
        tip_speed_m_s=u_tip,
        tip_mach_number=m_tip,
        mean_solidity=solidity_mean,
        stage_pressure_ratio=pr,
        stage_temp_rise_k=delta_t0,
        blade_root_cf_stress_mpa=sigma_cf_mpa,
        root_stress_safety_factor=sf_root,
        estimated_mass_kg=m_hub + m_blades,
        polar_inertia_kg_m2=i_hub + i_blades,
        warnings=tuple(warnings),
    )


def _airfoil_section_points(
    chord: float,
    thickness_ratio: float,
    camber_ratio: float,
    stagger_deg: float,
    radius_mm: float,
    z_center_mm: float,
    n_pts: int = 12,
) -> list[tuple[float, float, float]]:
    """Return closed-loop 3D points (x, y, z) for a twisted cambered airfoil at radius_mm."""
    stagger = math.radians(stagger_deg)
    cos_s = math.cos(stagger)
    sin_s = math.sin(stagger)

    upper: list[tuple[float, float]] = []
    lower: list[tuple[float, float]] = []
    for i in range(n_pts + 1):
        # Cosine spacing for smooth leading/trailing edges
        u = 0.5 * (1.0 - math.cos(math.pi * i / n_pts))
        xc = (u - 0.5) * chord
        yt = 5.0 * thickness_ratio * chord * (
            0.2969 * math.sqrt(max(u, 1e-9))
            - 0.1260 * u
            - 0.3516 * u ** 2
            + 0.2843 * u ** 3
            - 0.1036 * u ** 4
        )
        # Keep non-zero trailing edge thickness for robust OCC lofting
        yt = max(yt, 0.012 * thickness_ratio * chord)
        yc = 4.0 * camber_ratio * chord * u * (1.0 - u)
        upper.append((xc, yc + yt))
        lower.append((xc, yc - yt))

    # Trace upper LE->TE, then lower TE->LE (skip duplicate endpoints)
    profile_2d = upper + list(reversed(lower[1:-1]))
    pts_3d: list[tuple[float, float, float]] = []
    for s_ax, s_th in profile_2d:
        # Rotate by stagger angle in (axial z, tangential y) plane
        z_local = s_ax * cos_s - s_th * sin_s
        y_local = s_ax * sin_s + s_th * cos_s
        pts_3d.append((radius_mm, y_local, z_center_mm + z_local))
    return pts_3d


def build_axial_compressor_blisk_brep(
    spec: AxialCompressorSpec,
    *,
    fuse_blades: bool = True,
) -> AxialCompressorBRepResult:
    """Build a valid OCC B-Rep axial-flow compressor rotor blisk."""
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeWire,
        BRepBuilderAPI_Transform,
    )
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_ThruSections
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeCylinder
    from OCC.Core.GeomAPI import GeomAPI_PointsToBSpline
    from OCC.Core.gp import gp_Ax1, gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TColgp import TColgp_Array1OfPnt
    from OCC.Core.TopAbs import TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import TopoDS_Compound
    from OCC.Core.TopTools import TopTools_ListOfShape

    analysis = analyze_axial_compressor(spec)
    r_hub = analysis.r_hub_mm
    r_tip = analysis.r_tip_mm
    r_bore = _to_mm(spec.r_bore, 'r_bore')
    hub_len = _to_mm(spec.hub_length, 'hub_length')
    c_root = _to_mm(spec.root_chord, 'root_chord')
    c_tip = _to_mm(spec.tip_chord, 'tip_chord')

    # 1. Hub annulus centered on Z from 0 to hub_len
    ax_z = gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    hub_outer = BRepPrimAPI_MakeCylinder(ax_z, r_hub, hub_len).Shape()
    hub_bore = BRepPrimAPI_MakeCylinder(ax_z, r_bore, hub_len).Shape()
    hub_cut = BRepAlgoAPI_Cut(hub_outer, hub_bore)
    hub_cut.Build()
    hub_solid = hub_cut.Shape()

    # 2. Single twisted blade lofted from r_hub - embed to r_tip
    embed = min(2.0, 0.25 * (r_hub - r_bore))
    r_sections = [
        r_hub - embed,
        r_hub + 0.35 * (r_tip - r_hub),
        r_hub + 0.70 * (r_tip - r_hub),
        r_tip,
    ]
    z_mid = 0.5 * hub_len
    loft = BRepOffsetAPI_ThruSections(True, False, 1e-4)
    for idx, r_sec in enumerate(r_sections):
        frac = max(0.0, (r_sec - r_hub) / max(r_tip - r_hub, 1e-6))
        chord = c_root + frac * (c_tip - c_root)
        stagger = spec.root_stagger_deg + frac * (spec.tip_stagger_deg - spec.root_stagger_deg)
        pts = _airfoil_section_points(
            chord=chord,
            thickness_ratio=spec.thickness_ratio,
            camber_ratio=spec.camber_ratio,
            stagger_deg=stagger,
            radius_mm=r_sec,
            z_center_mm=z_mid,
            n_pts=10,
        )
        arr = TColgp_Array1OfPnt(1, len(pts) + 1)
        for j, (px, py, pz) in enumerate(pts, start=1):
            arr.SetValue(j, gp_Pnt(px, py, pz))
        arr.SetValue(len(pts) + 1, gp_Pnt(*pts[0]))
        curve = GeomAPI_PointsToBSpline(arr, 3, 3).Curve()
        edge = BRepBuilderAPI_MakeEdge(curve).Edge()
        wire = BRepBuilderAPI_MakeWire(edge).Wire()
        loft.AddWire(wire)
        _ = idx
    loft.Build()
    blade0 = loft.Shape()

    # 3. Circular array of blades around Z axis
    z_axis = gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    blades = []
    for k in range(spec.n_blades):
        angle = 2.0 * math.pi * k / spec.n_blades
        trsf = gp_Trsf()
        trsf.SetRotation(z_axis, angle)
        blades.append(BRepBuilderAPI_Transform(blade0, trsf, True).Shape())

    if fuse_blades:
        fuse = BRepAlgoAPI_Fuse()
        args_list = TopTools_ListOfShape()
        args_list.Append(hub_solid)
        tools_list = TopTools_ListOfShape()
        for b in blades:
            tools_list.Append(b)
        fuse.SetArguments(args_list)
        fuse.SetTools(tools_list)
        fuse.Build()
        shape = fuse.Shape()
    else:
        comp = TopoDS_Compound()
        builder = BRep_Builder()
        builder.MakeCompound(comp)
        builder.Add(comp, hub_solid)
        for b in blades:
            builder.Add(comp, b)
        shape = comp

    is_valid = bool(BRepCheck_Analyzer(shape).IsValid())
    exp = TopExp_Explorer(shape, TopAbs_SOLID)
    n_solids = 0
    while exp.More():
        n_solids += 1
        exp.Next()

    vprops = GProp_GProps()
    brepgprop.VolumeProperties(shape, vprops)
    vol_mm3 = float(vprops.Mass())

    sprops = GProp_GProps()
    brepgprop.SurfaceProperties(shape, sprops)
    area_mm2 = float(sprops.Mass())

    box = Bnd_Box()
    brepbndlib.Add(shape, box)
    xmin, ymin, zmin, xmax, ymax, zmax = box.Get()

    mass_kg = vol_mm3 * 1e-9 * spec.density_kg_m3
    return AxialCompressorBRepResult(
        shape=shape,
        is_valid=is_valid,
        n_solids=n_solids,
        n_blades=spec.n_blades,
        volume_mm3=vol_mm3,
        surface_area_mm2=area_mm2,
        bbox_mm=(xmin, ymin, zmin, xmax, ymax, zmax),
        mass_kg=mass_kg,
        analysis=analysis,
    )


def export_axial_compressor_step(result: AxialCompressorBRepResult, out_path: str | Path) -> Path:
    """Export an axial compressor blisk B-Rep to AP214 STEP."""
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer

    dest = Path(out_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    writer = STEPControl_Writer()
    writer.Transfer(result.shape, STEPControl_AsIs)
    status = writer.Write(str(dest))
    if status != IFSelect_RetDone:
        raise RuntimeError(f'STEP export failed with status {status}')
    return dest
