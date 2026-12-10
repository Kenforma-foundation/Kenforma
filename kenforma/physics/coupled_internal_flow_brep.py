"""Live OCC B-Rep Internal Flow & Cavitation Engine (Darcy-Weisbach ΔP & Hydraulic Diameter).

Extracts live internal fluid cavity metrics directly from an OCC fluid-volume
``TopoDS_Shape`` (fluid volume, wetted surface area, equivalent hydraulic diameter
``D_h = 4 * V / A_wetted`` adjusted for end caps, flow path length & bend count)
and computes:
  - Mean velocity, Reynolds number & Churchill/Haaland friction factor ``f``
  - Major Darcy-Weisbach friction loss + minor bend/fitting losses (`Delta P`)
  - Thoma cavitation index ``sigma`` & cavitation safety margin
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class InternalFlowSpec:
    """Working fluid properties & operating flow boundary conditions."""

    fluid_name: str = 'water_25c'
    density_kg_m3: float = 997.0
    dynamic_viscosity_pa_s: float = 8.9e-4
    vapor_pressure_pa: float = 3170.0
    inlet_pressure_pa: float = 350_000.0
    volumetric_flow_lpm: float = 18.0
    surface_roughness_um: float = 3.2
    bend_loss_k: float = 0.35

    def __post_init__(self) -> None:
        if self.density_kg_m3 <= 0.0 or self.dynamic_viscosity_pa_s <= 0.0:
            raise ValueError('Fluid density and viscosity must be > 0.')
        if self.volumetric_flow_lpm <= 0.0:
            raise ValueError('volumetric_flow_lpm must be > 0.')
        if self.inlet_pressure_pa <= self.vapor_pressure_pa:
            raise ValueError('inlet_pressure_pa must exceed vapor_pressure_pa.')


@dataclass(frozen=True)
class ExtractedFluidPassage:
    """Hydraulic passage geometry extracted from a live OCC fluid-cavity solid."""

    fluid_volume_mm3: float
    total_surface_area_mm2: float
    flow_length_mm: float
    mean_cross_section_mm2: float
    hydraulic_diameter_mm: float
    estimated_bend_count: int


@dataclass(frozen=True)
class CoupledInternalFlowResult:
    """Darcy-Weisbach pressure drop, Reynolds number & cavitation margin report."""

    fluid_name: str
    passage: ExtractedFluidPassage
    mean_velocity_m_s: float
    reynolds_number: float
    flow_regime: str
    darcy_friction_factor: float
    major_dp_kpa: float
    minor_dp_kpa: float
    total_dp_kpa: float
    outlet_pressure_kpa: float
    cavitation_sigma: float
    cavitation_ok: bool
    pumping_power_w: float

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['passage'] = asdict(self.passage)
        return data


def _haaland_friction(re: float, rel_roughness: float) -> float:
    if re < 2300.0:
        return 64.0 / max(re, 1.0)
    term = (rel_roughness / 3.7) ** 1.11 + 6.9 / re
    inv_sqrt_f = -1.8 * math.log10(max(term, 1e-12))
    return 1.0 / (inv_sqrt_f * inv_sqrt_f)


def extract_fluid_passage_from_brep(shape: Any) -> ExtractedFluidPassage:
    """Extract volume, wetted area, hydraulic diameter & bend count from OCC fluid solid."""
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GeomAbs import GeomAbs_Torus
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    vp = GProp_GProps()
    brepgprop.VolumeProperties(shape, vp)
    sp = GProp_GProps()
    brepgprop.SurfaceProperties(shape, sp)
    vol = float(vp.Mass())
    total_area = float(sp.Mass())

    bbox = Bnd_Box()
    brepbndlib.AddOptimal(shape, bbox, True, False)
    xmin, ymin, zmin, xmax, ymax, zmax = bbox.Get()
    dims = sorted([max(xmax - xmin, 1e-3), max(ymax - ymin, 1e-3), max(zmax - zmin, 1e-3)])
    flow_len = dims[2]
    mean_area = vol / max(flow_len, 1e-3)
    # Wetted lateral area excludes 2 end-cap areas
    wetted_area = max(total_area - 2.0 * mean_area, 0.25 * total_area)
    wetted_perim = wetted_area / max(flow_len, 1e-3)
    d_h = 4.0 * mean_area / max(wetted_perim, 1e-6)

    torus_faces = 0
    exp = TopExp_Explorer(shape, TopAbs_FACE)
    while exp.More():
        face = topods.Face(exp.Current())
        if BRepAdaptor_Surface(face).GetType() == GeomAbs_Torus:
            torus_faces += 1
        exp.Next()

    return ExtractedFluidPassage(
        fluid_volume_mm3=round(vol, 4),
        total_surface_area_mm2=round(total_area, 4),
        flow_length_mm=round(flow_len, 4),
        mean_cross_section_mm2=round(mean_area, 4),
        hydraulic_diameter_mm=round(d_h, 4),
        estimated_bend_count=torus_faces,
    )


def solve_internal_flow(
    passage: ExtractedFluidPassage,
    spec: InternalFlowSpec | None = None,
) -> CoupledInternalFlowResult:
    """Solve Darcy-Weisbach pressure drop, flow regime & cavitation safety."""
    cfg = spec or InternalFlowSpec()
    q_m3_s = cfg.volumetric_flow_lpm / 60_000.0
    area_m2 = max(passage.mean_cross_section_mm2 * 1e-6, 1e-9)
    d_h_m = max(passage.hydraulic_diameter_mm * 1e-3, 1e-6)
    len_m = max(passage.flow_length_mm * 1e-3, 1e-6)

    vel = q_m3_s / area_m2
    re = cfg.density_kg_m3 * vel * d_h_m / cfg.dynamic_viscosity_pa_s
    regime = 'laminar' if re < 2300.0 else ('transitional' if re < 4000.0 else 'turbulent')
    rel_eps = (cfg.surface_roughness_um * 1e-6) / d_h_m
    f_darcy = _haaland_friction(re, rel_eps)

    q_dyn = 0.5 * cfg.density_kg_m3 * vel * vel
    dp_major_pa = f_darcy * (len_m / d_h_m) * q_dyn
    dp_minor_pa = (0.5 + passage.estimated_bend_count * cfg.bend_loss_k) * q_dyn
    dp_tot_pa = dp_major_pa + dp_minor_pa
    p_out_pa = cfg.inlet_pressure_pa - dp_tot_pa

    sigma = (p_out_pa - cfg.vapor_pressure_pa) / max(q_dyn, 1e-6)
    power_w = q_m3_s * dp_tot_pa

    return CoupledInternalFlowResult(
        fluid_name=cfg.fluid_name,
        passage=passage,
        mean_velocity_m_s=round(vel, 4),
        reynolds_number=round(re, 2),
        flow_regime=regime,
        darcy_friction_factor=round(f_darcy, 5),
        major_dp_kpa=round(dp_major_pa * 1e-3, 4),
        minor_dp_kpa=round(dp_minor_pa * 1e-3, 4),
        total_dp_kpa=round(dp_tot_pa * 1e-3, 4),
        outlet_pressure_kpa=round(p_out_pa * 1e-3, 4),
        cavitation_sigma=round(sigma, 3),
        cavitation_ok=(sigma > 1.5 and p_out_pa > cfg.vapor_pressure_pa),
        pumping_power_w=round(power_w, 4),
    )


def analyze_brep_internal_flow(
    fluid_cavity_shape: Any,
    spec: InternalFlowSpec | None = None,
) -> CoupledInternalFlowResult:
    """Extract live OCC hydraulic passage properties & solve internal flow ΔP."""
    passage = extract_fluid_passage_from_brep(fluid_cavity_shape)
    return solve_internal_flow(passage, spec)
