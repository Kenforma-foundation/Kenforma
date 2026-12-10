"""Live OCC B-Rep Casting & Mold Solidification Engine (Chvorinov Modulus, Draft & Riser Sizing).

Inspects a live OCC casting solid directly and computes:
  - Chvorinov casting modulus ``M_c = V / A`` (cm) & solidification time ``t_s = B * M_c^n``
  - Required cylindrical riser diameter (`M_riser = 1.2 * M_c`) & feeding yield %
  - Parting-plane draft angle audit & undercut face count along pull direction
  - Recommended sprue/gate area for turbulent-free mold filling
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class CastingAlloySpec:
    """Alloy solidification & shrinkage parameters."""

    name: str
    chvorinov_b_s_per_cm2: float
    density_kg_m3: float
    shrinkage_pct: float
    min_draft_deg: float


CASTING_ALLOYS: dict[str, CastingAlloySpec] = {
    'aluminum_a356': CastingAlloySpec('aluminum_a356', 180.0, 2685.0, 3.5, 1.5),
    'ductile_iron_65_45_12': CastingAlloySpec('ductile_iron_65_45_12', 240.0, 7100.0, 4.5, 2.0),
    'stainless_cf8m': CastingAlloySpec('stainless_cf8m', 265.0, 7900.0, 6.0, 2.0),
}


@dataclass(frozen=True)
class CastingDFMSpec:
    """Casting process & pull-direction parameters."""

    alloy: str = 'aluminum_a356'
    pull_direction: tuple[float, float, float] = (0.0, 0.0, 1.0)
    riser_modulus_factor: float = 1.2
    chvorinov_exponent_n: float = 2.0

    def __post_init__(self) -> None:
        if self.alloy not in CASTING_ALLOYS:
            raise KeyError(f'Unknown alloy {self.alloy!r}; expected {sorted(CASTING_ALLOYS)}.')
        if self.riser_modulus_factor <= 1.0:
            raise ValueError('riser_modulus_factor must be > 1.0.')
        px, py, pz = self.pull_direction
        if math.hypot(px, py, pz) < 1e-9:
            raise ValueError('pull_direction must be non-zero.')


@dataclass(frozen=True)
class ExtractedCastingGeometry:
    """Live B-Rep volume, surface area, draft & undercut counts for casting DFM."""

    volume_mm3: float
    surface_area_mm2: float
    bbox_mm: tuple[float, float, float]
    low_draft_faces: int
    undercut_faces: int


@dataclass(frozen=True)
class CoupledCastingDFMResult:
    """Chvorinov solidification, riser sizing, draft & yield report."""

    alloy: str
    geometry: ExtractedCastingGeometry
    casting_mass_kg: float
    casting_modulus_cm: float
    solidification_time_s: float
    riser_modulus_cm: float
    recommended_riser_dia_mm: float
    recommended_riser_height_mm: float
    riser_volume_mm3: float
    casting_yield_pct: float
    recommended_gate_area_mm2: float
    passes_draft_check: bool

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['geometry'] = asdict(self.geometry)
        return data


def extract_casting_geometry_from_brep(
    shape: Any,
    *,
    pull_direction: tuple[float, float, float] = (0.0, 0.0, 1.0),
    min_draft_deg: float = 1.5,
) -> ExtractedCastingGeometry:
    """Extract live volume, cooling area, low-draft walls & undercut count from OCC."""
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GeomAbs import GeomAbs_Plane
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_REVERSED
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    pn = math.hypot(pull_direction[0], pull_direction[1], pull_direction[2])
    ux, uy, uz = pull_direction[0] / pn, pull_direction[1] / pn, pull_direction[2] / pn

    vp = GProp_GProps()
    brepgprop.VolumeProperties(shape, vp)
    sp = GProp_GProps()
    brepgprop.SurfaceProperties(shape, sp)

    bbox = Bnd_Box()
    brepbndlib.AddOptimal(shape, bbox, True, False)
    xmin, ymin, zmin, xmax, ymax, zmax = bbox.Get()
    dims = (round(max(xmax - xmin, 1e-3), 3), round(max(ymax - ymin, 1e-3), 3), round(max(zmax - zmin, 1e-3), 3))

    low_draft = 0
    undercuts = 0
    exp = TopExp_Explorer(shape, TopAbs_FACE)
    while exp.More():
        face = topods.Face(exp.Current())
        surf = BRepAdaptor_Surface(face)
        if surf.GetType() == GeomAbs_Plane:
            d = surf.Plane().Axis().Direction()
            nx, ny, nz = float(d.X()), float(d.Y()), float(d.Z())
            if face.Orientation() == TopAbs_REVERSED:
                nx, ny, nz = -nx, -ny, -nz
            dot = nx * ux + ny * uy + nz * uz
            if abs(dot) < 0.98:
                draft_deg = math.degrees(math.asin(min(abs(dot), 1.0)))
                if draft_deg < min_draft_deg:
                    low_draft += 1
                if dot < -0.05:
                    undercuts += 1
        exp.Next()

    return ExtractedCastingGeometry(
        volume_mm3=round(float(vp.Mass()), 4),
        surface_area_mm2=round(float(sp.Mass()), 4),
        bbox_mm=dims,
        low_draft_faces=low_draft,
        undercut_faces=undercuts,
    )


def solve_casting_dfm(
    geometry: ExtractedCastingGeometry,
    spec: CastingDFMSpec | None = None,
) -> CoupledCastingDFMResult:
    """Compute Chvorinov solidification time, riser dimensions & casting yield."""
    cfg = spec or CastingDFMSpec()
    alloy = CASTING_ALLOYS[cfg.alloy]

    vol_cm3 = geometry.volume_mm3 * 1e-3
    area_cm2 = max(geometry.surface_area_mm2 * 1e-2, 1e-6)
    m_c = vol_cm3 / area_cm2
    t_solid = alloy.chvorinov_b_s_per_cm2 * (m_c ** cfg.chvorinov_exponent_n)

    # Optimal H=D cylindrical top riser has modulus M_r = D / 6 -> D = 6 * M_r
    m_r = cfg.riser_modulus_factor * m_c
    riser_d_cm = 6.0 * m_r
    riser_h_cm = riser_d_cm
    riser_vol_mm3 = 0.25 * math.pi * ((riser_d_cm * 10.0) ** 2) * (riser_h_cm * 10.0)

    mass_kg = geometry.volume_mm3 * 1e-9 * alloy.density_kg_m3
    yield_pct = 100.0 * geometry.volume_mm3 / max(geometry.volume_mm3 + riser_vol_mm3, 1e-6)
    # Gate area sized for gentle fill (~0.5 m/s) in ~6 seconds
    gate_area_mm2 = max((geometry.volume_mm3 / 6.0) / 500.0, 25.0)

    return CoupledCastingDFMResult(
        alloy=cfg.alloy,
        geometry=geometry,
        casting_mass_kg=round(mass_kg, 5),
        casting_modulus_cm=round(m_c, 4),
        solidification_time_s=round(t_solid, 2),
        riser_modulus_cm=round(m_r, 4),
        recommended_riser_dia_mm=round(riser_d_cm * 10.0, 2),
        recommended_riser_height_mm=round(riser_h_cm * 10.0, 2),
        riser_volume_mm3=round(riser_vol_mm3, 2),
        casting_yield_pct=round(yield_pct, 2),
        recommended_gate_area_mm2=round(gate_area_mm2, 2),
        passes_draft_check=(geometry.low_draft_faces == 0 and geometry.undercut_faces == 0),
    )


def analyze_brep_casting_dfm(
    shape: Any,
    spec: CastingDFMSpec | None = None,
) -> CoupledCastingDFMResult:
    """Extract live OCC casting geometry & run Chvorinov solidification + draft DFM."""
    cfg = spec or CastingDFMSpec()
    alloy = CASTING_ALLOYS[cfg.alloy]
    geom = extract_casting_geometry_from_brep(
        shape, pull_direction=cfg.pull_direction, min_draft_deg=alloy.min_draft_deg
    )
    return solve_casting_dfm(geom, cfg)
