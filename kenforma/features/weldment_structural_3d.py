"""3D Structural Weldment Frame (AISC/ISO profiles, miter/cope, gussets, end-caps, cut-list & OCC) (Sprint 113 Track 1).

Provides a parametric 3D structural weldment frame generator with:
- Standard AISC/ISO structural section catalog (HSS square/rect tubes, angles)
- Automatic miter/butt end-trim allowances, corner gussets, and tube end-caps
- Grouped cut-list BOM (profile, cut length, miter angles, qty, mass)
- Lazy-OCC multi-solid structural frame compound builder + AP214 STEP export.

Zero OCC, PyQt6, or OpenGL imports at module load (all OCC imports are lazy).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pint import Quantity

from kenforma.units import mm


def _to_mm(val: Any, name: str) -> float:
    if isinstance(val, Quantity):
        return float(val.to(mm).magnitude)
    raise TypeError(f'{name} must be a length Quantity (e.g. 500 * mm), got {type(val).__name__}')


@dataclass(frozen=True)
class StructuralProfile:
    """Standard AISC/ISO structural tube section."""

    name: str
    standard: str
    width_mm: float
    height_mm: float
    wall_mm: float
    density_kg_m3: float = 7850.0

    @property
    def area_mm2(self) -> float:
        inner_w = max(0.0, self.width_mm - 2.0 * self.wall_mm)
        inner_h = max(0.0, self.height_mm - 2.0 * self.wall_mm)
        return self.width_mm * self.height_mm - inner_w * inner_h

    @property
    def mass_per_m_kg(self) -> float:
        return self.area_mm2 * 1e-6 * self.density_kg_m3


STRUCTURAL_PROFILES: dict[str, StructuralProfile] = {
    'HSS_40x40x3': StructuralProfile('HSS_40x40x3', 'ISO 10799', 40.0, 40.0, 3.0),
    'HSS_50x50x4': StructuralProfile('HSS_50x50x4', 'ISO 10799', 50.0, 50.0, 4.0),
    'HSS_80x40x4': StructuralProfile('HSS_80x40x4', 'AISC', 80.0, 40.0, 4.0),
    'HSS_60x60x5': StructuralProfile('HSS_60x60x5', 'AISC', 60.0, 60.0, 5.0),
}


@dataclass(frozen=True)
class WeldmentFrameSpec:
    """Parametric 3D rectangular structural frame with gussets and end-caps."""

    frame_length: Quantity = 800.0 * mm
    frame_width: Quantity = 500.0 * mm
    frame_height: Quantity = 600.0 * mm
    profile_name: str = 'HSS_50x50x4'
    joint_treatment: str = 'miter_45'
    include_gussets: bool = True
    gusset_leg: Quantity = 75.0 * mm
    gusset_thickness: Quantity = 6.0 * mm
    include_end_caps: bool = True
    end_cap_thickness: Quantity = 5.0 * mm


@dataclass(frozen=True)
class WeldmentCutListRow:
    """Grouped cut-list BOM entry for structural members, gussets, or end-caps."""

    item_no: int
    description: str
    profile: str
    cut_length_mm: float
    miter_start_deg: float
    miter_end_deg: float
    quantity: int
    unit_mass_kg: float
    total_mass_kg: float


@dataclass(frozen=True)
class WeldmentCutListReport:
    """Complete 3D weldment frame cut-list and mass rollup."""

    profile_name: str
    joint_treatment: str
    n_structural_members: int
    n_gussets: int
    n_end_caps: int
    total_steel_length_m: float
    total_mass_kg: float
    cut_list: tuple[WeldmentCutListRow, ...]


@dataclass(frozen=True)
class WeldmentBRepResult:
    """OCC multi-solid compound result for the 3D weldment frame."""

    shape: Any
    is_valid: bool
    n_solids: int
    total_volume_mm3: float
    total_mass_kg: float
    bbox_mm: tuple[float, float, float, float, float, float]
    report: WeldmentCutListReport


def analyze_weldment_frame(spec: WeldmentFrameSpec) -> WeldmentCutListReport:
    """Compute member cut lengths, miter angles, gussets, end-caps & cut-list BOM."""
    if spec.profile_name not in STRUCTURAL_PROFILES:
        raise ValueError(f'Unknown profile {spec.profile_name!r}; available: {sorted(STRUCTURAL_PROFILES)}')
    if spec.joint_treatment not in ('miter_45', 'butt_cope'):
        raise ValueError(f'joint_treatment must be "miter_45" or "butt_cope", got {spec.joint_treatment!r}')

    prof = STRUCTURAL_PROFILES[spec.profile_name]
    lx = _to_mm(spec.frame_length, 'frame_length')
    ly = _to_mm(spec.frame_width, 'frame_width')
    lz = _to_mm(spec.frame_height, 'frame_height')
    g_leg = _to_mm(spec.gusset_leg, 'gusset_leg')
    g_t = _to_mm(spec.gusset_thickness, 'gusset_thickness')
    cap_t = _to_mm(spec.end_cap_thickness, 'end_cap_thickness')

    if lx <= 3.0 * prof.width_mm or ly <= 3.0 * prof.width_mm or lz <= 3.0 * prof.height_mm:
        raise ValueError('Frame dimensions too small relative to structural profile size')

    miter = 45.0 if spec.joint_treatment == 'miter_45' else 0.0
    # 4 vertical legs + 4 top rails (2 along X, 2 along Y) + 2 bottom X tie rails = 10 members
    x_len = lx if spec.joint_treatment == 'miter_45' else lx - 2.0 * prof.width_mm
    y_len = ly if spec.joint_treatment == 'miter_45' else ly - 2.0 * prof.width_mm
    z_len = lz - prof.height_mm

    rows: list[WeldmentCutListRow] = []
    idx = 1

    def _add_tube(desc: str, length_mm: float, qty: int, m0: float, m1: float) -> None:
        nonlocal idx
        u_mass = (length_mm * 1e-3) * prof.mass_per_m_kg
        rows.append(WeldmentCutListRow(idx, desc, prof.name, length_mm, m0, m1, qty, u_mass, u_mass * qty))
        idx += 1

    _add_tube('Vertical Corner Legs', z_len, 4, 0.0, 0.0)
    _add_tube('Longitudinal Rails (X)', x_len, 4, miter, miter)
    _add_tube('Cross Rails (Y)', y_len, 2, miter, miter)

    n_gussets = 4 if spec.include_gussets else 0
    if spec.include_gussets:
        g_mass = (0.5 * g_leg * g_leg * g_t) * 1e-9 * prof.density_kg_m3
        rows.append(WeldmentCutListRow(idx, 'Corner Triangular Gussets', f'PLATE_{g_t:.0f}mm', g_leg, 45.0, 45.0, n_gussets, g_mass, g_mass * n_gussets))
        idx += 1

    n_caps = 4 if spec.include_end_caps else 0
    if spec.include_end_caps:
        c_mass = (prof.width_mm * prof.height_mm * cap_t) * 1e-9 * prof.density_kg_m3
        rows.append(WeldmentCutListRow(idx, 'Leg Bottom End-Caps', f'CAP_{cap_t:.0f}mm', prof.width_mm, 0.0, 0.0, n_caps, c_mass, c_mass * n_caps))

    tot_len_m = (4.0 * z_len + 4.0 * x_len + 2.0 * y_len) * 1e-3
    tot_mass = sum(r.total_mass_kg for r in rows)

    return WeldmentCutListReport(
        profile_name=prof.name,
        joint_treatment=spec.joint_treatment,
        n_structural_members=10,
        n_gussets=n_gussets,
        n_end_caps=n_caps,
        total_steel_length_m=tot_len_m,
        total_mass_kg=tot_mass,
        cut_list=tuple(rows),
    )


def build_weldment_frame_brep(spec: WeldmentFrameSpec) -> WeldmentBRepResult:
    """Build valid multi-solid OCC B-Rep compound of the 3D structural weldment frame."""
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakePrism
    from OCC.Core.gp import gp_Pnt, gp_Vec
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import TopoDS_Compound

    report = analyze_weldment_frame(spec)
    prof = STRUCTURAL_PROFILES[spec.profile_name]
    lx = _to_mm(spec.frame_length, 'frame_length')
    ly = _to_mm(spec.frame_width, 'frame_width')
    lz = _to_mm(spec.frame_height, 'frame_height')
    pw, ph, t = prof.width_mm, prof.height_mm, prof.wall_mm
    g_leg = _to_mm(spec.gusset_leg, 'gusset_leg')
    g_t = _to_mm(spec.gusset_thickness, 'gusset_thickness')
    cap_t = _to_mm(spec.end_cap_thickness, 'end_cap_thickness')

    def _hollow_beam(x0: float, y0: float, z0: float, dx: float, dy: float, dz: float, axis: str) -> Any:
        outer = BRepPrimAPI_MakeBox(gp_Pnt(x0, y0, z0), dx, dy, dz).Shape()
        if axis == 'z':
            inner = BRepPrimAPI_MakeBox(gp_Pnt(x0 + t, y0 + t, z0 - 1.0), dx - 2.0 * t, dy - 2.0 * t, dz + 2.0).Shape()
        elif axis == 'x':
            inner = BRepPrimAPI_MakeBox(gp_Pnt(x0 - 1.0, y0 + t, z0 + t), dx + 2.0, dy - 2.0 * t, dz - 2.0 * t).Shape()
        else:
            inner = BRepPrimAPI_MakeBox(gp_Pnt(x0 + t, y0 - 1.0, z0 + t), dx - 2.0 * t, dy + 2.0, dz - 2.0 * t).Shape()
        cut = BRepAlgoAPI_Cut(outer, inner)
        cut.Build()
        return cut.Shape()

    solids: list[Any] = []
    # 4 vertical legs
    leg_h = lz - ph
    for cx in (0.0, lx - pw):
        for cy in (0.0, ly - pw):
            solids.append(_hollow_beam(cx, cy, 0.0, pw, pw, leg_h, 'z'))
            if spec.include_end_caps:
                solids.append(BRepPrimAPI_MakeBox(gp_Pnt(cx, cy, -cap_t), pw, pw, cap_t).Shape())

    # 2 top X rails + 2 bottom X rails
    for cy in (0.0, ly - pw):
        solids.append(_hollow_beam(0.0, cy, lz - ph, lx, pw, ph, 'x'))
        solids.append(_hollow_beam(pw, cy, 0.25 * leg_h, lx - 2.0 * pw, pw, ph, 'x'))

    # 2 top Y rails
    for cx in (0.0, lx - pw):
        solids.append(_hollow_beam(cx, pw, lz - ph, pw, ly - 2.0 * pw, ph, 'y'))

    # 4 triangular corner gussets under the top X rails
    if spec.include_gussets:
        for cx, sign_x in ((pw, 1.0), (lx - pw, -1.0)):
            for cy in (0.5 * (pw - g_t), ly - 0.5 * (pw + g_t)):
                poly = BRepBuilderAPI_MakePolygon(
                    gp_Pnt(cx, cy, lz - ph),
                    gp_Pnt(cx + sign_x * g_leg, cy, lz - ph),
                    gp_Pnt(cx, cy, lz - ph - g_leg),
                    True,
                )
                face = BRepBuilderAPI_MakeFace(poly.Wire(), True).Face()
                solids.append(BRepPrimAPI_MakePrism(face, gp_Vec(0.0, g_t, 0.0)).Shape())

    comp = TopoDS_Compound()
    builder = BRep_Builder()
    builder.MakeCompound(comp)
    for s in solids:
        builder.Add(comp, s)

    is_valid = all(bool(BRepCheck_Analyzer(s).IsValid()) for s in solids) and bool(BRepCheck_Analyzer(comp).IsValid())
    exp = TopExp_Explorer(comp, TopAbs_SOLID)
    n_solids = 0
    while exp.More():
        n_solids += 1
        exp.Next()

    vp = GProp_GProps()
    brepgprop.VolumeProperties(comp, vp)
    vol = float(vp.Mass())

    box = Bnd_Box()
    brepbndlib.Add(comp, box)
    return WeldmentBRepResult(
        shape=comp,
        is_valid=is_valid,
        n_solids=n_solids,
        total_volume_mm3=vol,
        total_mass_kg=vol * 1e-9 * prof.density_kg_m3,
        bbox_mm=box.Get(),
        report=report,
    )


def export_weldment_step(result: WeldmentBRepResult, out_path: str | Path) -> Path:
    """Export 3D structural weldment compound to AP214 STEP."""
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
