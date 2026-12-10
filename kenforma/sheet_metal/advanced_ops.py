"""Sheet-metal workbench completion (Sprint 8 Track 2).

Adds four SolidWorks/NX-parity sheet-metal operations with strict Pint
Quantity validation, exact K-factor flat-pattern math, and lazy-OCC
watertight 3D solid builders (zero OCC imports at module load):

- :func:`convert_to_sheet_metal`: solid box -> 4-flange sheet-metal enclosure
  with automatic corner rips, bend lines, and flat pattern.
- :func:`sketched_bend`: bends a flat plate along an interior sketch line
  (``bend_centerline`` | ``material_inside`` | ``material_outside``).
- :func:`sheet_metal_gusset`: stiffening gusset across a 90-degree bend.
- :func:`closed_corner`: ``butt`` / ``overlap`` / ``underlap`` corner closure
  between two meeting flanges with controlled weld gap.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

from kenforma.sheet_metal.sheet_metal import SheetMetalPart
from kenforma.sheet_metal.unfold import (
    BendLine,
    FlatPattern,
    compute_bend_allowance,
    compute_bend_deduction,
    compute_outside_setback,
)

VALID_BEND_POSITIONS = ('bend_centerline', 'material_inside', 'material_outside')
VALID_CORNER_TYPES = ('butt', 'overlap', 'underlap')


def _req_len_mm(val: Any, name: str) -> float:
    if isinstance(val, (int, float, bool)) or not hasattr(val, 'to'):
        raise TypeError(
            f'{name} requires a length Quantity (e.g. 10.0 * mm), '
            f'got {type(val).__name__}.'
        )
    try:
        out = float(val.to('mm').magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(out):
        raise ValueError(f'{name} must be finite.')
    return out


def _req_ang_deg(val: Any, name: str) -> float:
    if isinstance(val, (int, float, bool)) or not hasattr(val, 'to'):
        raise TypeError(
            f'{name} requires an angle Quantity (e.g. 90.0 * degree), '
            f'got {type(val).__name__}.'
        )
    try:
        out = float(val.to('degree').magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be an angle Quantity: {exc}') from exc
    if not math.isfinite(out):
        raise ValueError(f'{name} must be finite.')
    return out


# ---------------------------------------------------------------------------
# 1. convert_to_sheet_metal
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RipCorner:
    """One automatically generated corner rip on a converted enclosure."""

    edges: tuple[str, str]
    corner_xy_mm: tuple[float, float]
    rip_gap_mm: float


@dataclass(frozen=True)
class ConvertedSheetMetalResult:
    """Result of :func:`convert_to_sheet_metal`."""

    part: SheetMetalPart
    flat_pattern: FlatPattern
    width_mm: float
    depth_mm: float
    height_mm: float
    thickness_mm: float
    bend_radius_mm: float
    k_factor: float
    open_face: str
    rip_gap_mm: float
    rip_corners: tuple[RipCorner, ...]
    bend_allowance_mm: float
    bend_deduction_mm: float
    outside_setback_mm: float

    def build_shape(self) -> Any:
        """Build the 3D watertight 4-flange sheet-metal enclosure solid."""
        solid = self.part.build_solid()
        if self.rip_gap_mm <= 0.0:
            return solid
        from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCC.Core.gp import gp_Pnt

        g = self.rip_gap_mm
        t = self.thickness_mm
        cut_h = self.height_mm + 2.0 * self.outside_setback_mm + 2.0
        z0 = (t + 0.05) if self.open_face == 'top' else (-self.height_mm - 1.0)
        for rc in self.rip_corners:
            cx, cy = rc.corner_xy_mm
            cutter = BRepPrimAPI_MakeBox(gp_Pnt(cx - 0.5 * g, cy - 0.5 * g, z0), g, g, cut_h).Shape()
            op = BRepAlgoAPI_Cut(solid, cutter)
            if op.IsDone() and not op.Shape().IsNull():
                solid = op.Shape()
        return solid


def convert_to_sheet_metal(
    width: Any,
    depth: Any,
    height: Any,
    thickness: Any,
    *,
    bend_radius: Any,
    k_factor: float = 0.44,
    open_face: str = 'top',
    rip_gap: Any | None = None,
    name: str = 'converted_enclosure',
) -> ConvertedSheetMetalResult:
    """Convert a solid box ``(width x depth x height)`` into an unfoldable 4-flange enclosure."""
    w = _req_len_mm(width, 'width')
    d = _req_len_mm(depth, 'depth')
    h = _req_len_mm(height, 'height')
    t = _req_len_mm(thickness, 'thickness')
    r = _req_len_mm(bend_radius, 'bend_radius')
    gap = (0.5 * t) if rip_gap is None else _req_len_mm(rip_gap, 'rip_gap')

    face_l = str(open_face).lower()
    if face_l not in ('top', 'bottom'):
        raise ValueError(f"open_face must be 'top' or 'bottom', got {open_face!r}")
    if w <= 0.0 or d <= 0.0 or h <= 0.0 or t <= 0.0 or r < 0.0 or gap < 0.0:
        raise ValueError('width, depth, height, and thickness must be > 0; bend_radius and rip_gap >= 0.')

    ba = compute_bend_allowance(90.0, r, t, k_factor)
    ossb = compute_outside_setback(90.0, r, t)
    bd = compute_bend_deduction(90.0, r, t, k_factor)
    if h <= ossb:
        raise ValueError(f'height ({h:.3f} mm) must exceed outside setback ({ossb:.3f} mm).')
    if w <= 2.0 * ossb or d <= 2.0 * ossb:
        raise ValueError(f'width and depth must exceed 2*OSSB ({2.0 * ossb:.3f} mm).')

    direction = 'up' if face_l == 'top' else 'down'
    part = SheetMetalPart(thickness=t, bend_radius=r, k_factor=k_factor, name=name)
    part.base_flange(w, d)
    for edge in ('front', 'right', 'back', 'left'):
        part.edge_flange(edge=edge, length=h, angle_deg=90.0, direction=direction, bend_radius=r, k_factor=k_factor)

    flat = part.unfold()
    rips = (
        RipCorner(('left', 'front'), (0.0, 0.0), gap),
        RipCorner(('right', 'front'), (w, 0.0), gap),
        RipCorner(('right', 'back'), (w, d), gap),
        RipCorner(('left', 'back'), (0.0, d), gap),
    )
    return ConvertedSheetMetalResult(
        part=part, flat_pattern=flat, width_mm=w, depth_mm=d, height_mm=h,
        thickness_mm=t, bend_radius_mm=r, k_factor=float(k_factor),
        open_face=face_l, rip_gap_mm=gap, rip_corners=rips,
        bend_allowance_mm=ba, bend_deduction_mm=bd, outside_setback_mm=ossb,
    )


# ---------------------------------------------------------------------------
# 2. sketched_bend
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SketchedBendResult:
    """Result of :func:`sketched_bend`."""

    flat_pattern: FlatPattern
    base_width_mm: float
    base_length_mm: float
    thickness_mm: float
    bend_line_x_mm: float
    bend_angle_deg: float
    bend_radius_mm: float
    k_factor: float
    bend_position: str
    tangent_start_x_mm: float
    bent_leg_flat_mm: float
    bend_allowance_mm: float
    bend_deduction_mm: float
    outside_setback_mm: float

    def build_shape(self) -> Any:
        """Build the 3D watertight bent plate solid via XZ-plane prism."""
        from OCC.Core.BRepBuilderAPI import (
            BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeWire,
        )
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakePrism
        from OCC.Core.GC import GC_MakeArcOfCircle, GC_MakeSegment
        from OCC.Core.gp import gp_Pnt, gp_Vec

        t, r_in = self.thickness_mm, self.bend_radius_mm
        r_out = r_in + t
        th = math.radians(self.bend_angle_deg)
        c, s = math.cos(th), math.sin(th)
        cm, sm = math.cos(0.5 * th), math.sin(0.5 * th)

        x0 = self.tangent_start_x_mm
        cz = t + r_in
        b0, t0 = (x0, 0.0), (x0, t)
        bm, tm = (x0 + r_out * sm, cz - r_out * cm), (x0 + r_in * sm, cz - r_in * cm)
        b1, t1 = (x0 + r_out * s, cz - r_out * c), (x0 + r_in * s, cz - r_in * c)

        leg = self.bent_leg_flat_mm
        b2 = (b1[0] + leg * c, b1[1] + leg * s)
        t2 = (t1[0] + leg * c, t1[1] + leg * s)

        def p(xz: tuple[float, float]) -> gp_Pnt:
            return gp_Pnt(xz[0], 0.0, xz[1])

        wb = BRepBuilderAPI_MakeWire()
        wb.Add(BRepBuilderAPI_MakeEdge(GC_MakeSegment(p((0.0, 0.0)), p(b0)).Value()).Edge())
        wb.Add(BRepBuilderAPI_MakeEdge(GC_MakeArcOfCircle(p(b0), p(bm), p(b1)).Value()).Edge())
        wb.Add(BRepBuilderAPI_MakeEdge(GC_MakeSegment(p(b1), p(b2)).Value()).Edge())
        wb.Add(BRepBuilderAPI_MakeEdge(GC_MakeSegment(p(b2), p(t2)).Value()).Edge())
        wb.Add(BRepBuilderAPI_MakeEdge(GC_MakeSegment(p(t2), p(t1)).Value()).Edge())
        wb.Add(BRepBuilderAPI_MakeEdge(GC_MakeArcOfCircle(p(t1), p(tm), p(t0)).Value()).Edge())
        wb.Add(BRepBuilderAPI_MakeEdge(GC_MakeSegment(p(t0), p((0.0, t))).Value()).Edge())
        wb.Add(BRepBuilderAPI_MakeEdge(GC_MakeSegment(p((0.0, t)), p((0.0, 0.0))).Value()).Edge())

        face = BRepBuilderAPI_MakeFace(wb.Wire()).Face()
        return BRepPrimAPI_MakePrism(face, gp_Vec(0.0, self.base_length_mm, 0.0)).Shape()


def sketched_bend(
    base_width: Any,
    base_length: Any,
    thickness: Any,
    bend_line_x: Any,
    bend_angle: Any,
    *,
    bend_radius: Any,
    k_factor: float = 0.44,
    bend_position: str = 'bend_centerline',
) -> SketchedBendResult:
    """Bend a flat plate along an interior sketch line with exact K-factor flat length."""
    bw = _req_len_mm(base_width, 'base_width')
    bl = _req_len_mm(base_length, 'base_length')
    t = _req_len_mm(thickness, 'thickness')
    bx = _req_len_mm(bend_line_x, 'bend_line_x')
    ang = _req_ang_deg(bend_angle, 'bend_angle')
    r = _req_len_mm(bend_radius, 'bend_radius')

    if bw <= 0.0 or bl <= 0.0 or t <= 0.0 or r <= 0.0:
        raise ValueError('base_width, base_length, thickness, and bend_radius must be > 0.')
    if not (0.0 < ang <= 170.0):
        raise ValueError(f'bend_angle must be in (0, 170] degrees, got {ang}')
    pos_l = str(bend_position).lower()
    if pos_l not in VALID_BEND_POSITIONS:
        raise ValueError(f'bend_position must be one of {VALID_BEND_POSITIONS}, got {bend_position!r}')

    ba = compute_bend_allowance(ang, r, t, k_factor)
    ossb = compute_outside_setback(ang, r, t)
    bd = compute_bend_deduction(ang, r, t, k_factor)

    if pos_l == 'bend_centerline':
        x_tan = bx - 0.5 * ba
    elif pos_l == 'material_inside':
        x_tan = bx - ossb
    else:  # material_outside
        x_tan = bx - ossb + t

    leg_flat = bw - x_tan - ba
    if x_tan <= 1e-6 or leg_flat <= 1e-6:
        raise ValueError(
            f'bend_line_x ({bx:.3f} mm) does not leave positive flat legs '
            f'(x_tan={x_tan:.3f}, leg_flat={leg_flat:.3f}).'
        )

    bl_x = x_tan + 0.5 * ba
    flat = FlatPattern(
        outer_contour=[(0.0, 0.0), (bw, 0.0), (bw, bl), (0.0, bl)],
        bend_lines=[BendLine((bl_x, 0.0), (bl_x, bl), ang, 'up', r, k_factor, ba, bd, 'sketched_bend')],
        thickness=t, width=bw, height=bl, area=bw * bl,
    )
    return SketchedBendResult(
        flat_pattern=flat, base_width_mm=bw, base_length_mm=bl, thickness_mm=t,
        bend_line_x_mm=bx, bend_angle_deg=ang, bend_radius_mm=r, k_factor=float(k_factor),
        bend_position=pos_l, tangent_start_x_mm=x_tan, bent_leg_flat_mm=leg_flat,
        bend_allowance_mm=ba, bend_deduction_mm=bd, outside_setback_mm=ossb,
    )


# ---------------------------------------------------------------------------
# 3. sheet_metal_gusset
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SheetMetalGussetResult:
    """Stiffening gusset across a 90-degree sheet-metal bend."""

    bend_radius_mm: float
    thickness_mm: float
    indent_depth_mm: float
    gusset_width_mm: float
    fillet_radius_mm: float
    leg_span_mm: float
    rib_volume_mm3: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'bend_radius_mm': round(self.bend_radius_mm, 4),
            'thickness_mm': round(self.thickness_mm, 4),
            'indent_depth_mm': round(self.indent_depth_mm, 4),
            'gusset_width_mm': round(self.gusset_width_mm, 4),
            'fillet_radius_mm': round(self.fillet_radius_mm, 4),
            'leg_span_mm': round(self.leg_span_mm, 4),
            'rib_volume_mm3': round(self.rib_volume_mm3, 4),
        }

    def build_shape(self) -> Any:
        """Build a 3D watertight 90-degree bent bracket with the stiffening gusset."""
        from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Fuse
        from OCC.Core.BRepBuilderAPI import (
            BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeWire,
        )
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakePrism
        from OCC.Core.GC import GC_MakeSegment
        from OCC.Core.gp import gp_Pnt, gp_Vec

        r, t, gw = self.bend_radius_mm, self.thickness_mm, self.gusset_width_mm
        ossb = r + t
        leg = max(25.0, self.leg_span_mm + ossb + 10.0)
        plate_y = max(30.0, gw + 16.0)

        bracket = SheetMetalPart(thickness=t, bend_radius=r, k_factor=0.44)
        bracket.base_flange(leg, plate_y)
        bracket.edge_flange('right', length=leg, angle_deg=90.0, direction='up', bend_radius=r)
        solid = bracket.build_solid()

        # Triangular stiffening rib sitting across the inner 90-deg corner.
        x_in = leg - t
        z_in = t
        span = self.leg_span_mm
        y0 = 0.5 * (plate_y - gw)
        p0 = gp_Pnt(x_in + 0.1 * t, y0, z_in - 0.1 * t)
        p1 = gp_Pnt(x_in - span, y0, z_in - 0.1 * t)
        p2 = gp_Pnt(x_in + 0.1 * t, y0, z_in + span)
        wb = BRepBuilderAPI_MakeWire()
        wb.Add(BRepBuilderAPI_MakeEdge(GC_MakeSegment(p0, p1).Value()).Edge())
        wb.Add(BRepBuilderAPI_MakeEdge(GC_MakeSegment(p1, p2).Value()).Edge())
        wb.Add(BRepBuilderAPI_MakeEdge(GC_MakeSegment(p2, p0).Value()).Edge())
        rib = BRepPrimAPI_MakePrism(BRepBuilderAPI_MakeFace(wb.Wire()).Face(), gp_Vec(0.0, gw, 0.0)).Shape()
        return BRepAlgoAPI_Fuse(solid, rib).Shape()


def sheet_metal_gusset(
    bend_radius: Any,
    thickness: Any,
    *,
    indent_depth: Any,
    gusset_width: Any,
    fillet_radius: Any | None = None,
) -> SheetMetalGussetResult:
    """Create a stiffening gusset across a 90-degree sheet-metal bend."""
    r = _req_len_mm(bend_radius, 'bend_radius')
    t = _req_len_mm(thickness, 'thickness')
    d = _req_len_mm(indent_depth, 'indent_depth')
    gw = _req_len_mm(gusset_width, 'gusset_width')
    fr = (0.5 * t) if fillet_radius is None else _req_len_mm(fillet_radius, 'fillet_radius')

    if r < 0.0 or t <= 0.0 or d <= 0.0 or gw <= 0.0 or fr < 0.0:
        raise ValueError('thickness, indent_depth, and gusset_width must be > 0; radii >= 0.')

    leg_span = (r + d) * math.sqrt(2.0)
    rib_vol = 0.5 * leg_span * leg_span * gw
    return SheetMetalGussetResult(r, t, d, gw, fr, leg_span, rib_vol)


# ---------------------------------------------------------------------------
# 4. closed_corner
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ClosedCornerResult:
    """Closed-corner flange trim/extension specification + lazy-OCC 3D builder."""

    flange_height_mm: float
    thickness_mm: float
    gap_mm: float
    corner_type: str
    flange_a_extension_mm: float
    flange_b_extension_mm: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'flange_height_mm': round(self.flange_height_mm, 4),
            'thickness_mm': round(self.thickness_mm, 4),
            'gap_mm': round(self.gap_mm, 4),
            'corner_type': self.corner_type,
            'flange_a_extension_mm': round(self.flange_a_extension_mm, 4),
            'flange_b_extension_mm': round(self.flange_b_extension_mm, 4),
        }

    def build_shape(self) -> Any:
        """Build a 3D watertight L-corner with closed-corner flange extensions."""
        from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Fuse
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCC.Core.gp import gp_Pnt

        h, t, g = self.flange_height_mm, self.thickness_mm, self.gap_mm
        span = max(30.0, h + 15.0)
        base = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), span, span, t).Shape()

        if self.corner_type == 'butt':
            wa = span - 0.5 * g
            wb = span - 0.5 * g
            fa = BRepPrimAPI_MakeBox(gp_Pnt(span - t, 0.0, 0.0), t, wa, h).Shape()
            fb = BRepPrimAPI_MakeBox(gp_Pnt(0.0, span - t, 0.0), wb, t, h).Shape()
        elif self.corner_type == 'overlap':
            fa = BRepPrimAPI_MakeBox(gp_Pnt(span - t, 0.0, 0.0), t, span, h).Shape()
            fb = BRepPrimAPI_MakeBox(gp_Pnt(0.0, span - t, 0.0), span - t - g, t, h).Shape()
        else:  # underlap
            fa = BRepPrimAPI_MakeBox(gp_Pnt(span - t, 0.0, 0.0), t, span - t - g, h).Shape()
            fb = BRepPrimAPI_MakeBox(gp_Pnt(0.0, span - t, 0.0), span, t, h).Shape()

        return BRepAlgoAPI_Fuse(BRepAlgoAPI_Fuse(base, fa).Shape(), fb).Shape()


def closed_corner(
    flange_height: Any,
    thickness: Any,
    *,
    gap: Any,
    corner_type: str = 'butt',
) -> ClosedCornerResult:
    """Compute closed-corner extension geometry (``butt``, ``overlap``, or ``underlap``)."""
    h = _req_len_mm(flange_height, 'flange_height')
    t = _req_len_mm(thickness, 'thickness')
    g = _req_len_mm(gap, 'gap')
    ct = str(corner_type).lower()
    if ct not in VALID_CORNER_TYPES:
        raise ValueError(f'corner_type must be one of {VALID_CORNER_TYPES}, got {corner_type!r}')
    if h <= t or t <= 0.0 or g < 0.0:
        raise ValueError('flange_height must exceed thickness > 0, and gap must be >= 0.')

    if ct == 'butt':
        ext_a = ext_b = max(0.0, t - 0.5 * g)
    elif ct == 'overlap':
        ext_a, ext_b = t, 0.0
    else:  # underlap
        ext_a, ext_b = 0.0, t
    return ClosedCornerResult(h, t, g, ct, ext_a, ext_b)
