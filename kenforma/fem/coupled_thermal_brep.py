"""Live OCC B-Rep Thermal Resistance Network & Lumped-Capacitance Transient Solver.

Extracts live B-Rep volume, bounding conduction length, heat-source contact area,
and exposed convective surface area directly from an OCC ``TopoDS_Shape`` and solves:
  - Steady-state 1D/multi-path conduction + convection thermal network (`T_junction`, `T_case`)
  - Biot number check (`Bi = h * L_c / k`) for lumped-capacitance validity
  - Analytical transient thermal response `T(t)` & thermal time constant `tau = m * c_p / (h * A)`
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class ThermalMaterialProps:
    """Isotropic thermal material properties."""

    name: str
    k_w_mk: float
    density_kg_m3: float
    cp_j_kgk: float


THERMAL_MATERIALS: dict[str, ThermalMaterialProps] = {
    'aluminum_6061': ThermalMaterialProps('aluminum_6061', 167.0, 2700.0, 896.0),
    'copper_c110': ThermalMaterialProps('copper_c110', 385.0, 8940.0, 385.0),
    'steel_304': ThermalMaterialProps('steel_304', 16.2, 8000.0, 500.0),
    'titanium_ti64': ThermalMaterialProps('titanium_ti64', 6.7, 4430.0, 526.0),
}


@dataclass(frozen=True)
class ThermalBRepBoundarySpec:
    """Thermal boundary conditions applied to a live OCC B-Rep solid."""

    material: str = 'aluminum_6061'
    heat_load_w: float = 45.0
    ambient_temp_c: float = 25.0
    convection_h_w_m2k: float = 35.0
    max_allowable_temp_c: float = 105.0
    transient_duration_s: float = 300.0

    def __post_init__(self) -> None:
        if self.material not in THERMAL_MATERIALS:
            raise KeyError(f'Unknown material {self.material!r}; expected {sorted(THERMAL_MATERIALS)}.')
        if self.heat_load_w < 0.0:
            raise ValueError('heat_load_w must be >= 0.')
        if self.convection_h_w_m2k <= 0.0:
            raise ValueError('convection_h_w_m2k must be > 0.')
        if self.transient_duration_s <= 0.0:
            raise ValueError('transient_duration_s must be > 0.')


@dataclass(frozen=True)
class ExtractedThermalGeometry:
    """Live B-Rep geometric metrics feeding the thermal network solver."""

    volume_mm3: float
    total_surface_area_mm2: float
    source_contact_area_mm2: float
    convective_area_mm2: float
    conduction_length_mm: float
    characteristic_length_mm: float


@dataclass(frozen=True)
class CoupledThermalBRepResult:
    """Steady-state & transient thermal solution coupled to live B-Rep geometry."""

    material: str
    geometry: ExtractedThermalGeometry
    mass_kg: float
    thermal_capacitance_j_k: float
    r_conduction_k_w: float
    r_convection_k_w: float
    r_total_k_w: float
    steady_surface_temp_c: float
    steady_peak_temp_c: float
    biot_number: float
    lumped_valid: bool
    time_constant_s: float
    temp_at_duration_c: float
    thermal_margin_c: float
    passes_thermal_limit: bool

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['geometry'] = asdict(self.geometry)
        return data


def extract_thermal_geometry_from_brep(shape: Any) -> ExtractedThermalGeometry:
    """Extract live volume, total area, bottom contact area & conduction path from OCC."""
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GeomAbs import GeomAbs_Plane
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
    height_z = max(zmax - zmin, 1e-3)

    # Identify bottom-most planar face(s) at z == zmin as heat-source contact area
    contact_area = 0.0
    exp = TopExp_Explorer(shape, TopAbs_FACE)
    while exp.More():
        face = topods.Face(exp.Current())
        surf = BRepAdaptor_Surface(face)
        if surf.GetType() == GeomAbs_Plane:
            loc_z = float(surf.Plane().Location().Z())
            nz = abs(float(surf.Plane().Axis().Direction().Z()))
            if nz > 0.98 and abs(loc_z - zmin) < 1e-3:
                fp = GProp_GProps()
                brepgprop.SurfaceProperties(face, fp)
                contact_area += float(fp.Mass())
        exp.Next()

    if contact_area <= 0.0:
        contact_area = max((xmax - xmin) * (ymax - ymin), 1.0)
    conv_area = max(total_area - contact_area, 0.25 * total_area)
    lc = vol / max(conv_area, 1e-6)

    return ExtractedThermalGeometry(
        volume_mm3=vol,
        total_surface_area_mm2=total_area,
        source_contact_area_mm2=contact_area,
        convective_area_mm2=conv_area,
        conduction_length_mm=0.5 * height_z,
        characteristic_length_mm=lc,
    )


def solve_thermal_network(
    geometry: ExtractedThermalGeometry,
    spec: ThermalBRepBoundarySpec | None = None,
) -> CoupledThermalBRepResult:
    """Solve steady-state resistance network & lumped-capacitance transient response."""
    cfg = spec or ThermalBRepBoundarySpec()
    mat = THERMAL_MATERIALS[cfg.material]

    vol_m3 = geometry.volume_mm3 * 1e-9
    area_cond_m2 = max(geometry.source_contact_area_mm2 * 1e-6, 1e-9)
    area_conv_m2 = max(geometry.convective_area_mm2 * 1e-6, 1e-9)
    l_cond_m = max(geometry.conduction_length_mm * 1e-3, 1e-6)
    l_char_m = max(geometry.characteristic_length_mm * 1e-3, 1e-6)

    mass_kg = vol_m3 * mat.density_kg_m3
    cap_j_k = mass_kg * mat.cp_j_kgk

    r_cond = l_cond_m / (mat.k_w_mk * area_cond_m2)
    r_conv = 1.0 / (cfg.convection_h_w_m2k * area_conv_m2)
    r_tot = r_cond + r_conv

    t_surf = cfg.ambient_temp_c + cfg.heat_load_w * r_conv
    t_peak = cfg.ambient_temp_c + cfg.heat_load_w * r_tot
    biot = cfg.convection_h_w_m2k * l_char_m / mat.k_w_mk
    tau_s = cap_j_k * r_tot
    t_dur = cfg.ambient_temp_c + (t_peak - cfg.ambient_temp_c) * (1.0 - math.exp(-cfg.transient_duration_s / max(tau_s, 1e-9)))
    margin = cfg.max_allowable_temp_c - t_peak

    return CoupledThermalBRepResult(
        material=cfg.material,
        geometry=geometry,
        mass_kg=mass_kg,
        thermal_capacitance_j_k=cap_j_k,
        r_conduction_k_w=r_cond,
        r_convection_k_w=r_conv,
        r_total_k_w=r_tot,
        steady_surface_temp_c=t_surf,
        steady_peak_temp_c=t_peak,
        biot_number=biot,
        lumped_valid=(biot < 0.1),
        time_constant_s=tau_s,
        temp_at_duration_c=t_dur,
        thermal_margin_c=margin,
        passes_thermal_limit=(t_peak <= cfg.max_allowable_temp_c),
    )


def analyze_brep_thermal(
    shape: Any,
    spec: ThermalBRepBoundarySpec | None = None,
) -> CoupledThermalBRepResult:
    """Convenience entry point: extract live OCC B-Rep geometry and solve thermal network."""
    geom = extract_thermal_geometry_from_brep(shape)
    return solve_thermal_network(geom, spec)
