"""Live OCC B-Rep Buckling Engine (Euler/Johnson Column & NASA SP-8007 Cylindrical/Plate Shell).

Extracts live slenderness ratio ``L/r_g``, wall thickness, and cylindrical
radius-to-thickness ratio ``R/t`` directly from an OCC ``TopoDS_Shape`` and solves:
  - Euler elastic column buckling vs J.B. Johnson inelastic transition
  - NASA SP-8007 knockdown factor ``gamma`` & critical axial cylindrical shell buckling
  - Simply-supported flat plate local buckling ``sigma_cr_plate``
  - Governing critical load & buckling safety factor
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class BucklingSpec:
    """Applied compressive load, end fixity & isotropic material properties."""

    applied_axial_load_n: float = 25_000.0
    e_mpa: float = 68_900.0
    nu: float = 0.33
    yield_mpa: float = 276.0
    end_fixity_k: float = 1.0
    min_buckling_sf: float = 1.5

    def __post_init__(self) -> None:
        if self.applied_axial_load_n <= 0.0:
            raise ValueError('applied_axial_load_n must be > 0.')
        if self.e_mpa <= 0.0 or not (0.0 < self.nu < 0.5) or self.yield_mpa <= 0.0:
            raise ValueError('Invalid elastic/yield material properties.')
        if self.end_fixity_k <= 0.0:
            raise ValueError('end_fixity_k must be > 0.')


@dataclass(frozen=True)
class ExtractedBucklingGeometry:
    """Column/shell slenderness metrics extracted from a live OCC solid."""

    geometry_kind: str
    length_mm: float
    outer_radius_mm: float
    wall_thickness_mm: float
    section_area_mm2: float
    i_min_mm4: float
    radius_of_gyration_mm: float


@dataclass(frozen=True)
class CoupledBucklingResult:
    """Euler/Johnson column + NASA SP-8007 shell/plate buckling report."""

    geometry: ExtractedBucklingGeometry
    slenderness_ratio: float
    column_regime: str
    euler_critical_load_n: float
    johnson_critical_load_n: float
    column_critical_load_n: float
    nasa_sp8007_gamma: float
    local_shell_critical_mpa: float
    local_critical_load_n: float
    governing_mode: str
    governing_critical_load_n: float
    buckling_sf: float
    passes_buckling_gate: bool

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['geometry'] = asdict(self.geometry)
        return data


def nasa_sp8007_knockdown(r_over_t: float) -> float:
    """NASA SP-8007 empirical axial-compression knockdown factor gamma(R/t)."""
    rt = max(r_over_t, 1.0)
    return 1.0 - 0.901 * (1.0 - math.exp(-math.sqrt(rt) / 16.0))


def extract_buckling_geometry_from_brep(shape: Any) -> ExtractedBucklingGeometry:
    """Extract length, radius, wall thickness, area & I_min from a live OCC solid."""
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GeomAbs import GeomAbs_Cylinder
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    vp = GProp_GProps()
    brepgprop.VolumeProperties(shape, vp)
    vol = float(vp.Mass())

    bbox = Bnd_Box()
    brepbndlib.AddOptimal(shape, bbox, True, False)
    xmin, ymin, zmin, xmax, ymax, zmax = bbox.Get()
    dims = sorted([max(xmax - xmin, 1e-3), max(ymax - ymin, 1e-3), max(zmax - zmin, 1e-3)])
    d_min, d_mid, length = dims[0], dims[1], dims[2]

    cyl_radii: list[float] = []
    exp = TopExp_Explorer(shape, TopAbs_FACE)
    while exp.More():
        face = topods.Face(exp.Current())
        surf = BRepAdaptor_Surface(face)
        if surf.GetType() == GeomAbs_Cylinder:
            cyl_radii.append(float(surf.Cylinder().Radius()))
        exp.Next()

    if len(set(round(r, 2) for r in cyl_radii)) >= 2:
        r_out = max(cyl_radii)
        r_in = min(cyl_radii)
        wall = max(r_out - r_in, 0.2)
        area = math.pi * (r_out ** 2 - r_in ** 2)
        i_min = 0.25 * math.pi * (r_out ** 4 - r_in ** 4)
        kind = 'cylindrical_shell'
    else:
        r_out = 0.5 * d_mid
        wall = d_min
        area = vol / max(length, 1e-3)
        fill = min(max(area / max(d_min * d_mid, 1e-6), 0.1), 1.0)
        i_min = fill * d_mid * (d_min ** 3) / 12.0
        kind = 'plate_column'

    r_g = math.sqrt(max(i_min / max(area, 1e-6), 1e-6))
    return ExtractedBucklingGeometry(
        geometry_kind=kind,
        length_mm=round(length, 4),
        outer_radius_mm=round(r_out, 4),
        wall_thickness_mm=round(wall, 4),
        section_area_mm2=round(area, 4),
        i_min_mm4=round(i_min, 4),
        radius_of_gyration_mm=round(r_g, 4),
    )


def solve_coupled_buckling(
    geometry: ExtractedBucklingGeometry,
    spec: BucklingSpec | None = None,
) -> CoupledBucklingResult:
    """Solve Euler/Johnson global buckling & NASA SP-8007 local shell/plate buckling."""
    cfg = spec or BucklingSpec()
    l_eff = cfg.end_fixity_k * geometry.length_mm
    sr = l_eff / max(geometry.radius_of_gyration_mm, 1e-6)
    sr_crit = math.sqrt(2.0 * (math.pi ** 2) * cfg.e_mpa / cfg.yield_mpa)

    p_euler = (math.pi ** 2) * cfg.e_mpa * geometry.i_min_mm4 / max(l_eff ** 2, 1e-6)
    sigma_johnson = cfg.yield_mpa * (1.0 - (cfg.yield_mpa * (sr ** 2)) / (4.0 * (math.pi ** 2) * cfg.e_mpa))
    p_johnson = max(sigma_johnson, 0.05 * cfg.yield_mpa) * geometry.section_area_mm2

    if sr >= sr_crit:
        col_regime = 'euler_elastic'
        p_col = p_euler
    else:
        col_regime = 'johnson_inelastic'
        p_col = p_johnson

    if geometry.geometry_kind == 'cylindrical_shell':
        r_mid = max(geometry.outer_radius_mm - 0.5 * geometry.wall_thickness_mm, 1.0)
        gamma = nasa_sp8007_knockdown(r_mid / max(geometry.wall_thickness_mm, 0.1))
        sigma_local = gamma * cfg.e_mpa / math.sqrt(3.0 * (1.0 - cfg.nu ** 2)) * (geometry.wall_thickness_mm / r_mid)
    else:
        gamma = 1.0
        b_width = max(2.0 * geometry.outer_radius_mm, 1.0)
        sigma_local = (4.0 * (math.pi ** 2) * cfg.e_mpa / (12.0 * (1.0 - cfg.nu ** 2))) * (
            (geometry.wall_thickness_mm / b_width) ** 2
        )

    p_local = min(sigma_local, cfg.yield_mpa) * geometry.section_area_mm2
    if p_local < p_col:
        gov_mode = 'local_shell_buckling'
        p_gov = p_local
    else:
        gov_mode = col_regime
        p_gov = p_col

    sf = p_gov / cfg.applied_axial_load_n
    return CoupledBucklingResult(
        geometry=geometry,
        slenderness_ratio=round(sr, 3),
        column_regime=col_regime,
        euler_critical_load_n=round(p_euler, 2),
        johnson_critical_load_n=round(p_johnson, 2),
        column_critical_load_n=round(p_col, 2),
        nasa_sp8007_gamma=round(gamma, 4),
        local_shell_critical_mpa=round(sigma_local, 3),
        local_critical_load_n=round(p_local, 2),
        governing_mode=gov_mode,
        governing_critical_load_n=round(p_gov, 2),
        buckling_sf=round(sf, 3),
        passes_buckling_gate=(sf >= cfg.min_buckling_sf),
    )


def analyze_brep_buckling(shape: Any, spec: BucklingSpec | None = None) -> CoupledBucklingResult:
    """Extract live OCC slenderness/shell geometry and solve buckling safety factor."""
    geom = extract_buckling_geometry_from_brep(shape)
    return solve_coupled_buckling(geom, spec)
