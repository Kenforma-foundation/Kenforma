"""Sheet-metal fabrication depth: tab_and_slot and lofted_bend.

Builds on :mod:`kenforma.sheet_metal.unfold` without modifying existing
sheet-metal modules:

- :func:`tab_and_slot`: self-fixturing laser-cut tab/slot pairs with
  clearance validation and lazy-OCC watertight tab-plate and
  slotted-plate solids.
- :func:`lofted_bend`: ruled square/rectangle-to-circle sheet-metal
  transition computing K-factor developed flat-pattern contour + bend
  lines and a lazy-OCC watertight hollow transition solid.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

from kenforma.sheet_metal.unfold import (
    BendLine,
    FlatPattern,
    compute_bend_allowance,
    compute_bend_deduction,
)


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


# ---------------------------------------------------------------------------
# tab_and_slot
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TabGeometry:
    """One protruding laser-cut tab along the mating edge."""

    index: int
    center_mm: float
    length_mm: float
    height_mm: float
    thickness_mm: float


@dataclass(frozen=True)
class SlotGeometry:
    """One mating slot cutout (tab dimensions + 2 * clearance)."""

    index: int
    center_mm: float
    length_mm: float
    width_mm: float
    clearance_mm: float


@dataclass(frozen=True)
class TabAndSlotResult:
    """Result of :func:`tab_and_slot` (tab/slot specs + lazy-OCC 3D builders)."""

    edge_length_mm: float
    thickness_mm: float
    count: int
    tab_length_mm: float
    tab_height_mm: float
    slot_clearance_mm: float
    plate_depth_mm: float
    tabs: tuple[TabGeometry, ...]
    slots: tuple[SlotGeometry, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            'edge_length_mm': round(self.edge_length_mm, 6),
            'thickness_mm': round(self.thickness_mm, 6),
            'count': self.count,
            'slot_clearance_mm': round(self.slot_clearance_mm, 6),
            'tabs': [
                {
                    'index': tb.index,
                    'center_mm': round(tb.center_mm, 6),
                    'length_mm': round(tb.length_mm, 6),
                    'height_mm': round(tb.height_mm, 6),
                }
                for tb in self.tabs
            ],
            'slots': [
                {
                    'index': sl.index,
                    'center_mm': round(sl.center_mm, 6),
                    'length_mm': round(sl.length_mm, 6),
                    'width_mm': round(sl.width_mm, 6),
                }
                for sl in self.slots
            ],
        }

    def build_tab_plate_shape(self) -> Any:
        """Build the watertight 3D tab plate (base + protruding tabs along +X)."""
        from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Fuse
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCC.Core.gp import gp_Pnt

        d, el, t = self.plate_depth_mm, self.edge_length_mm, self.thickness_mm
        solid = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), d, el, t).Shape()
        overlap = min(0.5, 0.25 * d)
        for tb in self.tabs:
            y0 = tb.center_mm - 0.5 * tb.length_mm
            tab_box = BRepPrimAPI_MakeBox(
                gp_Pnt(d - overlap, y0, 0.0),
                tb.height_mm + overlap,
                tb.length_mm,
                t,
            ).Shape()
            solid = BRepAlgoAPI_Fuse(solid, tab_box).Shape()
        return solid

    def build_slotted_plate_shape(self) -> Any:
        """Build the watertight 3D mating plate with clearance through-slots."""
        from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCC.Core.gp import gp_Pnt

        d, el, t = self.plate_depth_mm, self.edge_length_mm, self.thickness_mm
        solid = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), d, el, t).Shape()
        cx = 0.5 * d
        for sl in self.slots:
            x0 = cx - 0.5 * sl.width_mm
            y0 = sl.center_mm - 0.5 * sl.length_mm
            cutter = BRepPrimAPI_MakeBox(
                gp_Pnt(x0, y0, -1.0), sl.width_mm, sl.length_mm, t + 2.0
            ).Shape()
            solid = BRepAlgoAPI_Cut(solid, cutter).Shape()
        return solid


def tab_and_slot(
    edge_length: Any,
    thickness: Any,
    count: int,
    tab_length: Any,
    tab_height: Any,
    slot_clearance: Any,
    *,
    plate_depth: Any | None = None,
) -> TabAndSlotResult:
    """Create evenly spaced self-fixturing laser-cut tab and slot pairs."""
    el = _req_len_mm(edge_length, 'edge_length')
    t = _req_len_mm(thickness, 'thickness')
    tl = _req_len_mm(tab_length, 'tab_length')
    th = _req_len_mm(tab_height, 'tab_height')
    clr = _req_len_mm(slot_clearance, 'slot_clearance')
    if not isinstance(count, int) or isinstance(count, bool) or count < 1:
        raise ValueError(f'count must be a positive integer, got {count!r}')
    if el <= 0.0 or t <= 0.0 or tl <= 0.0 or th <= 0.0:
        raise ValueError('edge_length, thickness, tab_length, and tab_height must be > 0.')
    if clr < 0.0:
        raise ValueError(f'slot_clearance must be >= 0, got {clr}')

    slot_len = tl + 2.0 * clr
    slot_w = t + 2.0 * clr
    if count * slot_len >= el:
        raise ValueError(
            f'{count} slots of length {slot_len:.3f} mm exceed edge_length {el:.3f} mm.'
        )

    depth = (
        max(30.0, 2.0 * slot_w + 10.0)
        if plate_depth is None
        else _req_len_mm(plate_depth, 'plate_depth')
    )
    if depth <= slot_w + 2.0:
        raise ValueError(f'plate_depth ({depth:.3f} mm) must exceed slot width ({slot_w:.3f} mm) + 2 mm.')

    gap = (el - count * tl) / (count + 1)
    tabs: list[TabGeometry] = []
    slots: list[SlotGeometry] = []
    for i in range(count):
        center = gap * (i + 1) + tl * (i + 0.5)
        tabs.append(TabGeometry(i, center, tl, th, t))
        slots.append(SlotGeometry(i, center, slot_len, slot_w, clr))

    return TabAndSlotResult(
        edge_length_mm=el,
        thickness_mm=t,
        count=count,
        tab_length_mm=tl,
        tab_height_mm=th,
        slot_clearance_mm=clr,
        plate_depth_mm=depth,
        tabs=tuple(tabs),
        slots=tuple(slots),
    )


# ---------------------------------------------------------------------------
# lofted_bend (ruled rectangle-to-circle sheet-metal transition)
# ---------------------------------------------------------------------------


def _v3_sub(a: tuple[float, float, float], b: tuple[float, float, float]) -> tuple[float, float, float]:
    return a[0] - b[0], a[1] - b[1], a[2] - b[2]


def _v3_cross(a: tuple[float, float, float], b: tuple[float, float, float]) -> tuple[float, float, float]:
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _v3_dot(a: tuple[float, float, float], b: tuple[float, float, float]) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _v3_norm(a: tuple[float, float, float]) -> float:
    return math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])


def _place_third_2d(
    p0: tuple[float, float],
    p1: tuple[float, float],
    d02: float,
    d12: float,
    side: float = 1.0,
) -> tuple[float, float]:
    """Place triangle vertex P2 in 2D at distances (d02, d12) from (p0, p1)."""
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    d01 = math.hypot(dx, dy)
    if d01 <= 1e-12:
        return p0[0], p0[1] + d02
    ux, uy = dx / d01, dy / d01
    x = (d02 * d02 - d12 * d12 + d01 * d01) / (2.0 * d01)
    y = math.sqrt(max(0.0, d02 * d02 - x * x)) * side
    return p0[0] + x * ux - y * uy, p0[1] + x * uy + y * ux


@dataclass(frozen=True)
class LoftedBendResult:
    """Result of :func:`lofted_bend` (developed flat pattern + 3D builder)."""

    flat_pattern: FlatPattern
    width_mm: float
    depth_mm: float
    diameter_mm: float
    height_mm: float
    thickness_mm: float
    bend_radius_mm: float
    k_factor: float
    facet_count: int
    total_bend_lines: int

    def build_shape(self) -> Any:
        """Build the 3D watertight hollow square-to-round transition solid."""
        from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeWire
        from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_ThruSections
        from OCC.Core.GC import GC_MakeSegment
        from OCC.Core.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt

        w, d, dia, h, t = (
            self.width_mm, self.depth_mm, self.diameter_mm,
            self.height_mm, self.thickness_mm,
        )

        def _rect_wire(rw: float, rd: float, z: float):
            hw, hd = 0.5 * rw, 0.5 * rd
            pts = [
                gp_Pnt(-hw, -hd, z), gp_Pnt(hw, -hd, z),
                gp_Pnt(hw, hd, z), gp_Pnt(-hw, hd, z),
            ]
            wb = BRepBuilderAPI_MakeWire()
            for i in range(4):
                wb.Add(BRepBuilderAPI_MakeEdge(GC_MakeSegment(pts[i], pts[(i + 1) % 4]).Value()).Edge())
            return wb.Wire()

        def _circ_wire(radius: float, z: float):
            circ = gp_Circ(gp_Ax2(gp_Pnt(0.0, 0.0, z), gp_Dir(0.0, 0.0, 1.0)), radius)
            wb = BRepBuilderAPI_MakeWire()
            wb.Add(BRepBuilderAPI_MakeEdge(circ).Edge())
            return wb.Wire()

        outer_loft = BRepOffsetAPI_ThruSections(True, True)
        outer_loft.AddWire(_rect_wire(w, d, 0.0))
        outer_loft.AddWire(_circ_wire(0.5 * dia, h))
        outer_loft.Build()
        outer_solid = outer_loft.Shape()

        # Inner void slightly extended along Z so top/bottom faces open cleanly.
        eps = max(0.5, 0.25 * t)
        inner_loft = BRepOffsetAPI_ThruSections(True, True)
        inner_loft.AddWire(_rect_wire(w - 2.0 * t, d - 2.0 * t, -eps))
        inner_loft.AddWire(_circ_wire(0.5 * dia - t, h + eps))
        inner_loft.Build()
        return BRepAlgoAPI_Cut(outer_solid, inner_loft.Shape()).Shape()


def lofted_bend(
    width: Any,
    depth: Any,
    diameter: Any,
    height: Any,
    thickness: Any,
    *,
    bend_radius: Any | None = None,
    k_factor: float = 0.44,
    facet_count: int = 16,
) -> LoftedBendResult:
    """Create a ruled rectangle-to-circle sheet-metal lofted bend transition."""
    w = _req_len_mm(width, 'width')
    d = _req_len_mm(depth, 'depth')
    dia = _req_len_mm(diameter, 'diameter')
    h = _req_len_mm(height, 'height')
    t = _req_len_mm(thickness, 'thickness')
    r = t if bend_radius is None else _req_len_mm(bend_radius, 'bend_radius')

    if w <= 2.0 * t or d <= 2.0 * t or dia <= 2.0 * t or h <= 0.0 or t <= 0.0 or r < 0.0:
        raise ValueError('Lofted bend dimensions must be positive and exceed 2*thickness.')
    if not (0.0 <= k_factor <= 1.0):
        raise ValueError(f'k_factor must be in [0, 1], got {k_factor}')
    if not isinstance(facet_count, int) or facet_count < 8 or facet_count % 4 != 0:
        raise ValueError(f'facet_count must be an integer multiple of 4 >= 8, got {facet_count!r}')

    # Neutral-axis dimensions using K-factor shift from inner surface.
    shift = (1.0 - 2.0 * k_factor) * t
    hw, hd = 0.5 * (w - shift), 0.5 * (d - shift)
    rc = 0.5 * (dia - shift)
    n_quad = facet_count // 4

    # Develop one symmetric half-transition (seam along x=0, y=-hd to y=+hd)
    # as an exact strip of ruled triangles so the 2D flat pattern is non-overlapping.
    def _circ_pt(k_idx: int) -> tuple[float, float, float]:
        ang = -0.5 * math.pi + math.pi * (k_idx / (2 * n_quad))
        return rc * math.cos(ang), rc * math.sin(ang), h

    c_bot_r = (hw, -hd, 0.0)
    c_top_r = (hw, hd, 0.0)
    m_bot = (0.0, -hd, 0.0)
    m_top = (0.0, hd, 0.0)

    # Sequence of 3D triangles (a, b, c) sharing consecutive crease edges (b, c):
    # Start with base seam edge (m_bot -> circ[0]), fan around c_bot_r,
    # cross side face (c_bot_r -> c_top_r), fan around c_top_r, close to m_top.
    tris_3d: list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]] = []
    # 1. Half bottom planar triangle: (m_bot, circ[0], c_bot_r)
    tris_3d.append((m_bot, _circ_pt(0), c_bot_r))
    # 2. Corner 1 fan around c_bot_r: circ[0..n_quad]
    for k in range(n_quad):
        tris_3d.append((c_bot_r, _circ_pt(k), _circ_pt(k + 1)))
    # 3. Right side planar triangle: (c_bot_r, circ[n_quad], c_top_r)
    tris_3d.append((c_bot_r, _circ_pt(n_quad), c_top_r))
    # 4. Corner 2 fan around c_top_r: circ[n_quad..2*n_quad]
    for k in range(n_quad, 2 * n_quad):
        tris_3d.append((c_top_r, _circ_pt(k), _circ_pt(k + 1)))
    # 5. Half top planar triangle: (c_top_r, circ[2*n_quad], m_top)
    tris_3d.append((c_top_r, _circ_pt(2 * n_quad), m_top))

    # Unroll triangles sequentially into 2D!
    bot_chain: list[tuple[float, float]] = [(0.0, 0.0)]
    top_chain: list[tuple[float, float]] = [(0.0, _v3_norm(_v3_sub(_circ_pt(0), m_bot)))]
    bend_lines: list[BendLine] = []

    def _tri_normal(tri):
        n = _v3_cross(_v3_sub(tri[1], tri[0]), _v3_sub(tri[2], tri[0]))
        nm = _v3_norm(n)
        return (n[0] / nm, n[1] / nm, n[2] / nm) if nm > 1e-12 else (0.0, 0.0, 1.0)

    # Active crease in 2D: (p_bot, p_top) corresponds to (m_bot, circ[0])
    cur_bot_3d, cur_top_3d = m_bot, _circ_pt(0)
    cur_bot_2d, cur_top_2d = bot_chain[0], top_chain[0]
    prev_n = None

    for idx, tri in enumerate(tris_3d):
        cur_n = _tri_normal(tri)
        if prev_n is not None:
            dot = max(-1.0, min(1.0, _v3_dot(prev_n, cur_n)))
            ang_deg = math.degrees(math.acos(dot))
            if ang_deg > 0.5:
                ba = compute_bend_allowance(ang_deg, r, t, k_factor)
                bd = compute_bend_deduction(ang_deg, r, t, k_factor)
                bend_lines.append(BendLine(
                    cur_bot_2d, cur_top_2d, ang_deg, 'up', r, k_factor, ba, bd, f'loft_{idx}'
                ))
        prev_n = cur_n

        # Determine whether the new vertex advances the bottom chain or top chain.
        a3, b3, c3 = tri
        if a3 == cur_bot_3d and b3 == cur_top_3d:
            # Advances top chain (c3 is new top point) or bottom chain (c3 is new bot point)
            d_bc = _v3_norm(_v3_sub(c3, cur_bot_3d))
            d_tc = _v3_norm(_v3_sub(c3, cur_top_3d))
            new_2d = _place_third_2d(cur_bot_2d, cur_top_2d, d_bc, d_tc, side=-1.0)
            if abs(c3[2]) < 1e-6:
                bot_chain.append(new_2d)
                cur_bot_3d, cur_bot_2d = c3, new_2d
            else:
                top_chain.append(new_2d)
                cur_top_3d, cur_top_2d = c3, new_2d
        else:
            d_bc = _v3_norm(_v3_sub(c3, cur_bot_3d))
            d_tc = _v3_norm(_v3_sub(c3, cur_top_3d))
            new_2d = _place_third_2d(cur_bot_2d, cur_top_2d, d_bc, d_tc, side=-1.0)
            if abs(c3[2]) < 1e-6:
                bot_chain.append(new_2d)
                cur_bot_3d, cur_bot_2d = c3, new_2d
            else:
                top_chain.append(new_2d)
                cur_top_3d, cur_top_2d = c3, new_2d

    contour = bot_chain + list(reversed(top_chain))
    xs = [p[0] for p in contour]
    ys = [p[1] for p in contour]
    area = 0.0
    for i in range(len(contour)):
        x1, y1 = contour[i]
        x2, y2 = contour[(i + 1) % len(contour)]
        area += x1 * y2 - x2 * y1

    flat = FlatPattern(
        outer_contour=contour,
        bend_lines=bend_lines,
        thickness=t,
        width=max(xs) - min(xs),
        height=max(ys) - min(ys),
        area=abs(0.5 * area),
    )
    return LoftedBendResult(
        flat_pattern=flat,
        width_mm=w,
        depth_mm=d,
        diameter_mm=dia,
        height_mm=h,
        thickness_mm=t,
        bend_radius_mm=r,
        k_factor=float(k_factor),
        facet_count=facet_count,
        total_bend_lines=len(bend_lines),
    )
