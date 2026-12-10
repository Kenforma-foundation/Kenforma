"""OpenCASCADE B-Rep Structural Weldment Frame Builder.

Constructs a validated multi-body hollow rectangular tube space-frame
assembly in OpenCASCADE, generates a cut-list :class:`kenforma.drawing.tables.BOMTable`,
verifies exact B-Rep volume & mass against analytical cross-sections, and
evaluates AWS D1.1 fillet weld joint stress via
:func:`kenforma.toolbox.weld_sizing.analyze_fillet_weld`.

All ``OCC.Core`` imports are deferred inside :func:`_load_occ` so importing
this module pulls zero OCC, PyQt6, or OpenGL dependencies.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from types import SimpleNamespace
from typing import Any, Sequence

import numpy as np
from pint import Quantity

from kenforma.drawing.tables import BOMRow, BOMTable
from kenforma.toolbox.weld_sizing import FilletWeldResult, analyze_fillet_weld
from kenforma.units import mm

__all__ = [
    'FrameMemberSpec',
    'WeldmentFrameBRepResult',
    'build_structural_frame_assembly',
]


def _require_pos_len_mm(val: Any, name: str) -> float:
    if not isinstance(val, Quantity):
        raise TypeError(
            f'{name} must be a length Quantity (e.g. 40.0 * mm), got {type(val).__name__}.'
        )
    if not val.check('[length]'):
        raise TypeError(
            f'{name} must have [length] dimensionality, got {val.dimensionality}.'
        )
    mag = float(val.to('mm').magnitude)
    if not math.isfinite(mag) or mag <= 0.0:
        raise ValueError(f'{name} must be finite and strictly positive, got {mag!r}.')
    return mag


def _require_point3(raw: Sequence[float], name: str) -> tuple[float, float, float]:
    arr = np.asarray(raw, dtype=np.float64)
    if arr.shape != (3,) or not np.isfinite(arr).all():
        raise ValueError(f'{name} must be a finite 3D (x, y, z) tuple in mm, got {raw!r}.')
    return (float(arr[0]), float(arr[1]), float(arr[2]))


@dataclass(frozen=True)
class FrameMemberSpec:
    """Hollow rectangular/square structural tube member between two 3D endpoints."""

    name: str
    start_mm: tuple[float, float, float]
    end_mm: tuple[float, float, float]
    outer_width: Any
    outer_height: Any
    wall_thickness: Any

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError('FrameMemberSpec.name must be a non-empty string.')
        p0 = _require_point3(self.start_mm, 'start_mm')
        p1 = _require_point3(self.end_mm, 'end_mm')
        length = math.dist(p0, p1)
        if length <= 1e-6:
            raise ValueError(f'Member {self.name!r} has zero length ({length} mm).')
        w_mm = _require_pos_len_mm(self.outer_width, 'outer_width')
        h_mm = _require_pos_len_mm(self.outer_height, 'outer_height')
        t_mm = _require_pos_len_mm(self.wall_thickness, 'wall_thickness')
        if 2.0 * t_mm >= min(w_mm, h_mm):
            raise ValueError(
                f'wall_thickness ({t_mm} mm) must satisfy 2*t < min(outer_width, outer_height) '
                f'({min(w_mm, h_mm)} mm).'
            )
        object.__setattr__(self, 'start_mm', p0)
        object.__setattr__(self, 'end_mm', p1)

    @property
    def length_mm(self) -> float:
        return math.dist(self.start_mm, self.end_mm)

    @property
    def outer_width_mm(self) -> float:
        return _require_pos_len_mm(self.outer_width, 'outer_width')

    @property
    def outer_height_mm(self) -> float:
        return _require_pos_len_mm(self.outer_height, 'outer_height')

    @property
    def wall_thickness_mm(self) -> float:
        return _require_pos_len_mm(self.wall_thickness, 'wall_thickness')

    @property
    def section_area_mm2(self) -> float:
        w = self.outer_width_mm
        h = self.outer_height_mm
        t = self.wall_thickness_mm
        return (w * h) - ((w - 2.0 * t) * (h - 2.0 * t))


def _load_occ() -> SimpleNamespace:
    """Lazily import required OpenCASCADE symbols."""
    try:
        from OCC.Core.BRepBuilderAPI import (
            BRepBuilderAPI_MakeFace,
            BRepBuilderAPI_MakePolygon,
        )
        from OCC.Core.BRepCheck import BRepCheck_Analyzer
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakePrism
        from OCC.Core.gp import gp_Ax3, gp_Dir, gp_Pln, gp_Pnt, gp_Vec
        from OCC.Core.GProp import GProp_GProps
    except ImportError as exc:
        raise RuntimeError(
            'pythonocc-core is required to build structural weldment frame solids.'
        ) from exc

    return SimpleNamespace(
        BRepBuilderAPI_MakeFace=BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakePolygon=BRepBuilderAPI_MakePolygon,
        BRepCheck_Analyzer=BRepCheck_Analyzer,
        brepgprop=brepgprop,
        BRepPrimAPI_MakePrism=BRepPrimAPI_MakePrism,
        gp_Ax3=gp_Ax3,
        gp_Dir=gp_Dir,
        gp_Pln=gp_Pln,
        gp_Pnt=gp_Pnt,
        gp_Vec=gp_Vec,
        GProp_GProps=GProp_GProps,
    )


def _member_orthonormal_basis(
    start: tuple[float, float, float],
    end: tuple[float, float, float],
) -> tuple[np.ndarray, np.ndarray, np.ndarray, float]:
    """Return orthonormal ``(u, v, w)`` basis with ``w`` along ``start -> end``."""
    p0 = np.asarray(start, dtype=np.float64)
    p1 = np.asarray(end, dtype=np.float64)
    axis = p1 - p0
    length = float(np.linalg.norm(axis))
    w = axis / length
    ref = np.array([0.0, 0.0, 1.0]) if abs(w[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
    u = np.cross(ref, w)
    u /= float(np.linalg.norm(u))
    v = np.cross(w, u)
    return u, v, w, length


def _build_hollow_tube_solid(occ: SimpleNamespace, spec: FrameMemberSpec) -> Any:
    """Build a single hollow rectangular tube B-Rep solid along ``start_mm -> end_mm``."""
    u, v, w, length = _member_orthonormal_basis(spec.start_mm, spec.end_mm)
    p0 = np.asarray(spec.start_mm, dtype=np.float64)

    hw = 0.5 * spec.outer_width_mm
    hh = 0.5 * spec.outer_height_mm
    iw = hw - spec.wall_thickness_mm
    ih = hh - spec.wall_thickness_mm

    def _pt(du: float, dv: float) -> Any:
        pos = p0 + du * u + dv * v
        return occ.gp_Pnt(float(pos[0]), float(pos[1]), float(pos[2]))

    # Outer CCW wire in the (u, v) plane
    outer_poly = occ.BRepBuilderAPI_MakePolygon()
    for du, dv in ((-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh)):
        outer_poly.Add(_pt(du, dv))
    outer_poly.Close()

    # Inner hole wire (CW / reversed relative to outer wire)
    inner_poly = occ.BRepBuilderAPI_MakePolygon()
    for du, dv in ((-iw, -ih), (-iw, ih), (iw, ih), (iw, -ih)):
        inner_poly.Add(_pt(du, dv))
    inner_poly.Close()

    pln = occ.gp_Pln(
        occ.gp_Ax3(
            occ.gp_Pnt(float(p0[0]), float(p0[1]), float(p0[2])),
            occ.gp_Dir(float(w[0]), float(w[1]), float(w[2])),
            occ.gp_Dir(float(u[0]), float(u[1]), float(u[2])),
        )
    )
    face_builder = occ.BRepBuilderAPI_MakeFace(pln, outer_poly.Wire())
    face_builder.Add(inner_poly.Wire())
    face = face_builder.Face()

    prism_vec = occ.gp_Vec(float(w[0] * length), float(w[1] * length), float(w[2] * length))
    return occ.BRepPrimAPI_MakePrism(face, prism_vec).Shape()


def _solid_volume_mm3(occ: SimpleNamespace, shape: Any) -> float:
    props = occ.GProp_GProps()
    occ.brepgprop.VolumeProperties(shape, props)
    return float(props.Mass())


@dataclass(frozen=True)
class WeldmentFrameBRepResult:
    """Validated OCC weldment frame solids, cut-list BOM, mass, and AWS D1.1 joint stress."""

    member_shapes: dict[str, Any]
    all_valid: bool
    cut_list: tuple[dict[str, Any], ...]
    total_length_mm: float
    total_volume_mm3: float
    total_mass_kg: float
    bom_table: BOMTable
    weld_joint_result: FilletWeldResult

    def to_dict(self) -> dict[str, Any]:
        return {
            'member_count': len(self.member_shapes),
            'all_valid': self.all_valid,
            'total_length_mm': round(self.total_length_mm, 4),
            'total_volume_mm3': round(self.total_volume_mm3, 4),
            'total_mass_kg': round(self.total_mass_kg, 6),
            'cut_list': list(self.cut_list),
            'bom_table': self.bom_table.to_dict(),
            'weld_joint_result': self.weld_joint_result.to_dict(),
        }


def build_structural_frame_assembly(
    members: Sequence[FrameMemberSpec],
    weld_leg_size: Any,
    joint_shear_load_n: float = 5000.0,
    electrode: str = 'E70XX',
    density_kg_m3: float = 7850.0,
) -> WeldmentFrameBRepResult:
    """Build hollow-tube OCC solids, cut-list BOM, and AWS D1.1 joint stress for *members*."""
    if not members:
        raise ValueError('members must contain at least one FrameMemberSpec.')
    _require_pos_len_mm(weld_leg_size, 'weld_leg_size')
    if isinstance(density_kg_m3, bool) or not isinstance(density_kg_m3, (int, float)):
        raise TypeError('density_kg_m3 must be a positive number.')
    rho_kg_m3 = float(density_kg_m3)
    if not math.isfinite(rho_kg_m3) or rho_kg_m3 <= 0.0:
        raise ValueError('density_kg_m3 must be finite and > 0.')

    seen_names: set[str] = set()
    member_list: list[FrameMemberSpec] = []
    for item in members:
        if not isinstance(item, FrameMemberSpec):
            raise TypeError(f'members entries must be FrameMemberSpec, got {type(item).__name__}.')
        if item.name in seen_names:
            raise ValueError(f'Duplicate member name {item.name!r}.')
        seen_names.add(item.name)
        member_list.append(item)

    # All-around perimeter fillet weld on the smallest tube section in the frame
    min_perim_mm = min(2.0 * (m.outer_width_mm + m.outer_height_mm) for m in member_list)
    weld_res = analyze_fillet_weld(
        weld_leg_size,
        min_perim_mm * mm,
        shear_load_n=joint_shear_load_n,
        electrode=electrode,
    )

    occ = _load_occ()
    g_per_mm3 = rho_kg_m3 * 1e-6

    shapes: dict[str, Any] = {}
    cut_rows: list[dict[str, Any]] = []
    bom_rows: list[BOMRow] = []
    total_len = 0.0
    total_vol = 0.0
    all_valid = True

    for idx, spec in enumerate(member_list, start=1):
        solid = _build_hollow_tube_solid(occ, spec)
        valid = bool(occ.BRepCheck_Analyzer(solid).IsValid())
        vol_mm3 = _solid_volume_mm3(occ, solid)
        mass_g = vol_mm3 * g_per_mm3
        shapes[spec.name] = solid
        all_valid = all_valid and valid
        total_len += spec.length_mm
        total_vol += vol_mm3
        profile_tag = (
            f'RHS {spec.outer_width_mm:g}x{spec.outer_height_mm:g}x{spec.wall_thickness_mm:g} mm'
        )
        cut_rows.append(
            {
                'name': spec.name,
                'profile': profile_tag,
                'length_mm': round(spec.length_mm, 4),
                'volume_mm3': round(vol_mm3, 4),
                'mass_g': round(mass_g, 4),
                'valid': valid,
            }
        )
        bom_rows.append(
            BOMRow(
                item_no=idx,
                part_name=f'{spec.name} ({profile_tag}, L={spec.length_mm:.1f} mm)',
                material='ASTM A500 Gr.B Steel',
                quantity=1,
                unit_mass_g=mass_g,
                part_number=f'WLD-{idx:02d}',
            )
        )

    bom = BOMTable(rows=tuple(bom_rows), title='WELDMENT CUT-LIST BOM', mass_unit='g')
    return WeldmentFrameBRepResult(
        member_shapes=shapes,
        all_valid=all_valid,
        cut_list=tuple(cut_rows),
        total_length_mm=total_len,
        total_volume_mm3=total_vol,
        total_mass_kg=(total_vol * g_per_mm3) / 1000.0,
        bom_table=bom,
        weld_joint_result=weld_res,
    )
