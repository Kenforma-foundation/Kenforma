"""Real OCC B-Rep Sheet Metal Bent L-Bracket & K-Factor Flat-Pattern Blank Builder.

All OpenCASCADE (``OCC.Core.*``) imports are strictly lazy inside build
functions so importing this module pulls ZERO OCC, PyQt6, or OpenGL modules.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

from kenforma.sheet_metal.manufacturing import (
    SheetMetalMaterial,
    compute_bend_allowance,
    compute_flat_blank,
)

__all__ = [
    'BentFlangeBRepResult',
    'build_l_bracket_and_flat_blank',
]


def _req_pos_len_mm(val: Any, name: str) -> float:
    """Validate a strictly positive finite Pint length Quantity and return mm."""
    if isinstance(val, (int, float, bool)) or not hasattr(val, 'to'):
        raise TypeError(
            f'{name} requires a length Quantity (e.g. 2.0 * mm), got {type(val).__name__}.'
        )
    try:
        mag = float(val.to('mm').magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(mag) or mag <= 0.0:
        raise ValueError(f'{name} must be finite and > 0, got {val!r}.')
    return mag


@dataclass(frozen=True)
class BentFlangeBRepResult:
    """Result of building an OCC B-Rep bent L-bracket and its flat-pattern blank."""

    bent_shape: Any
    flat_blank_shape: Any
    material: str
    base_length_mm: float
    flange_height_mm: float
    width_mm: float
    thickness_mm: float
    inner_radius_mm: float
    bend_angle_deg: float
    k_factor: float
    bend_allowance_mm: float
    bend_deduction_mm: float
    flat_length_mm: float
    press_tonnage_kn: float
    bent_valid: bool
    flat_valid: bool
    bent_volume_mm3: float
    flat_volume_mm3: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'material': self.material,
            'base_length_mm': round(self.base_length_mm, 4),
            'flange_height_mm': round(self.flange_height_mm, 4),
            'width_mm': round(self.width_mm, 4),
            'thickness_mm': round(self.thickness_mm, 4),
            'inner_radius_mm': round(self.inner_radius_mm, 4),
            'bend_angle_deg': round(self.bend_angle_deg, 4),
            'k_factor': round(self.k_factor, 4),
            'bend_allowance_mm': round(self.bend_allowance_mm, 4),
            'bend_deduction_mm': round(self.bend_deduction_mm, 4),
            'flat_length_mm': round(self.flat_length_mm, 4),
            'press_tonnage_kn': round(self.press_tonnage_kn, 4),
            'bent_valid': self.bent_valid,
            'flat_valid': self.flat_valid,
            'bent_volume_mm3': round(self.bent_volume_mm3, 4),
            'flat_volume_mm3': round(self.flat_volume_mm3, 4),
        }


def _measure_solid(shape: Any) -> tuple[bool, float]:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    valid = bool(BRepCheck_Analyzer(shape).IsValid())
    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return valid, float(props.Mass())


def _build_bent_l_bracket_occ(
    s1: float,
    s2: float,
    width_mm: float,
    t_mm: float,
    r_in: float,
    alpha_rad: float,
) -> Any:
    """Build 2D XZ bent L-bracket profile with inner/outer arcs & extrude along +Y."""
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakeWire,
    )
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCC.Core.GC import GC_MakeArcOfCircle
    from OCC.Core.gp import gp_Pnt, gp_Vec

    r_out = r_in + t_mm
    cx, cz = s1, r_out

    def _xz(x: float, z: float) -> Any:
        return gp_Pnt(x, 0.0, z)

    def _arc_pt(radius: float, theta: float) -> Any:
        return _xz(cx + radius * math.sin(theta), cz - radius * math.cos(theta))

    p_b0 = _xz(0.0, 0.0)
    p_o1 = _arc_pt(r_out, 0.0)
    p_om = _arc_pt(r_out, 0.5 * alpha_rad)
    p_o2 = _arc_pt(r_out, alpha_rad)

    ut_x, ut_z = math.cos(alpha_rad), math.sin(alpha_rad)
    p_o3 = _xz(p_o2.X() + s2 * ut_x, p_o2.Z() + s2 * ut_z)

    p_i2 = _arc_pt(r_in, alpha_rad)
    p_im = _arc_pt(r_in, 0.5 * alpha_rad)
    p_i1 = _arc_pt(r_in, 0.0)
    p_i3 = _xz(p_i2.X() + s2 * ut_x, p_i2.Z() + s2 * ut_z)
    p_b1 = _xz(0.0, t_mm)

    outer_arc = GC_MakeArcOfCircle(p_o1, p_om, p_o2)
    inner_arc = GC_MakeArcOfCircle(p_i2, p_im, p_i1)
    if not outer_arc.IsDone() or not inner_arc.IsDone():
        raise RuntimeError('Failed to construct inner/outer bend arcs.')

    edges = [
        BRepBuilderAPI_MakeEdge(p_b0, p_o1).Edge(),
        BRepBuilderAPI_MakeEdge(outer_arc.Value()).Edge(),
        BRepBuilderAPI_MakeEdge(p_o2, p_o3).Edge(),
        BRepBuilderAPI_MakeEdge(p_o3, p_i3).Edge(),
        BRepBuilderAPI_MakeEdge(p_i3, p_i2).Edge(),
        BRepBuilderAPI_MakeEdge(inner_arc.Value()).Edge(),
        BRepBuilderAPI_MakeEdge(p_i1, p_b1).Edge(),
        BRepBuilderAPI_MakeEdge(p_b1, p_b0).Edge(),
    ]

    wire_builder = BRepBuilderAPI_MakeWire()
    for edge in edges:
        wire_builder.Add(edge)
    if not wire_builder.IsDone():
        raise RuntimeError('Failed to assemble closed L-bracket profile wire.')

    face_builder = BRepBuilderAPI_MakeFace(wire_builder.Wire(), True)
    if not face_builder.IsDone():
        raise RuntimeError('Failed to build planar L-bracket cross-section face.')

    prism = BRepPrimAPI_MakePrism(face_builder.Face(), gp_Vec(0.0, width_mm, 0.0))
    if not prism.IsDone():
        raise RuntimeError('Failed to extrude L-bracket solid along Y.')
    return prism.Shape()


def build_l_bracket_and_flat_blank(
    base_length: Any,
    flange_height: Any,
    width: Any,
    thickness: Any,
    inner_radius: Any,
    bend_angle_deg: float = 90.0,
    material: str | SheetMetalMaterial = 'steel_mild_1018',
    *,
    k_factor: float | None = None,
) -> BentFlangeBRepResult:
    """Build real OCC B-Rep solids for a bent L-bracket and its K-factor flat blank."""
    l1_mm = _req_pos_len_mm(base_length, 'base_length')
    l2_mm = _req_pos_len_mm(flange_height, 'flange_height')
    w_mm = _req_pos_len_mm(width, 'width')
    t_mm = _req_pos_len_mm(thickness, 'thickness')
    r_in_mm = _req_pos_len_mm(inner_radius, 'inner_radius')

    bend = compute_bend_allowance(
        thickness=thickness,
        inner_radius=inner_radius,
        bend_angle_deg=bend_angle_deg,
        k_factor=k_factor,
        material=material,
    )
    blank = compute_flat_blank(
        flange_lengths=[base_length, flange_height],
        bends=[bend],
        bend_width=width,
        thickness=thickness,
        material=material,
    )

    ossb = bend.outside_setback_mm
    s1 = l1_mm - ossb
    s2 = l2_mm - ossb
    if s1 <= 0.0:
        raise ValueError(
            f'base_length ({l1_mm:.3f} mm) must exceed outside setback ({ossb:.3f} mm).'
        )
    if s2 <= 0.0:
        raise ValueError(
            f'flange_height ({l2_mm:.3f} mm) must exceed outside setback ({ossb:.3f} mm).'
        )

    alpha_rad = math.radians(bend.bend_angle_deg)
    bent_shape = _build_bent_l_bracket_occ(s1, s2, w_mm, t_mm, r_in_mm, alpha_rad)

    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox

    flat_shape = BRepPrimAPI_MakeBox(blank.flat_blank_length_mm, w_mm, t_mm).Shape()

    bent_valid, bent_vol = _measure_solid(bent_shape)
    flat_valid, flat_vol = _measure_solid(flat_shape)

    return BentFlangeBRepResult(
        bent_shape=bent_shape,
        flat_blank_shape=flat_shape,
        material=bend.material,
        base_length_mm=l1_mm,
        flange_height_mm=l2_mm,
        width_mm=w_mm,
        thickness_mm=t_mm,
        inner_radius_mm=r_in_mm,
        bend_angle_deg=bend.bend_angle_deg,
        k_factor=bend.k_factor,
        bend_allowance_mm=bend.bend_allowance_mm,
        bend_deduction_mm=bend.bend_deduction_mm,
        flat_length_mm=blank.flat_blank_length_mm,
        press_tonnage_kn=blank.press_brake_force_kn,
        bent_valid=bent_valid,
        flat_valid=flat_valid,
        bent_volume_mm3=bent_vol,
        flat_volume_mm3=flat_vol,
    )
