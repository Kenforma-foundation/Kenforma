"""Sheet-metal edge flange, miter flange, and flat-pattern DXF R12 export.

Builds on :mod:`kenforma.sheet_metal.sheet_metal` and
:mod:`kenforma.sheet_metal.unfold` without modifying them:

- :func:`edge_flange`: single edge flange with Pint Quantity enforcement,
  SolidWorks/NX flange-position offsets (``material_inside``,
  ``material_outside``, ``bend_outside``), K-factor bend allowance /
  deduction, 3D B-Rep builder, and 2D flat pattern.
- :func:`miter_flange`: chained multi-edge flanges around adjacent edges
  with automatic corner miter relief/trim geometry in both 2D and 3D.
- :func:`export_flat_pattern_dxf`: pure-Python deterministic DXF R12
  (``AC1009``) writer emitting ``OUTER_CONTOUR``, ``BEND_UP``, and
  ``BEND_DOWN`` layers with bend angle/direction annotations (zero
  external dependencies).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
import math
from pathlib import Path
from typing import Any

from kenforma.sheet_metal.sheet_metal import SheetMetalPart
from kenforma.sheet_metal.unfold import (
    BendLine,
    FlatPattern,
    compute_bend_allowance,
    compute_bend_deduction,
    compute_outside_setback,
)

VALID_EDGES = ('front', 'right', 'back', 'left')
VALID_FLANGE_POSITIONS = ('material_inside', 'material_outside', 'bend_outside')

# Adjacent edge pairs around a rectangle and the corner index they share.
_ADJACENT_CORNERS: dict[frozenset[str], tuple[str, str]] = {
    frozenset(('left', 'front')): ('left', 'front'),
    frozenset(('right', 'front')): ('right', 'front'),
    frozenset(('right', 'back')): ('right', 'back'),
    frozenset(('left', 'back')): ('left', 'back'),
}


def _require_length_mm(val: Any, name: str) -> float:
    """Require a Pint length Quantity and convert to mm."""
    if not hasattr(val, 'to'):
        raise TypeError(
            f'{name} requires a length Quantity (e.g. 10.0 * mm), '
            f'got {type(val).__name__}.'
        )
    try:
        return float(val.to('mm').magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc


def _require_angle_deg(val: Any, name: str) -> float:
    """Require a Pint angle Quantity and convert to degrees."""
    if not hasattr(val, 'to'):
        raise TypeError(
            f'{name} requires an angle Quantity (e.g. 90.0 * degree), '
            f'got {type(val).__name__}.'
        )
    try:
        return float(val.to('degree').magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be an angle Quantity: {exc}') from exc


def _flange_position_offset_mm(
    flange_position: str,
    thickness_mm: float,
    ossb_mm: float,
) -> float:
    """Outward base-edge shift (mm) for SolidWorks/NX flange position modes."""
    pos = str(flange_position).lower()
    if pos not in VALID_FLANGE_POSITIONS:
        raise ValueError(
            f'flange_position must be one of {VALID_FLANGE_POSITIONS}, '
            f'got {flange_position!r}'
        )
    if pos == 'material_inside':
        return 0.0
    if pos == 'material_outside':
        return thickness_mm
    return ossb_mm  # bend_outside


@dataclass(frozen=True)
class EdgeFlangeResult:
    """Result of :func:`edge_flange` (3D builder + 2D flat pattern + K-factor math)."""

    part: SheetMetalPart
    flat_pattern: FlatPattern
    edge: str
    flange_position: str
    position_offset_mm: float
    bend_angle_deg: float
    flange_length_mm: float
    bend_radius_mm: float
    k_factor: float
    bend_allowance_mm: float
    bend_deduction_mm: float
    outside_setback_mm: float

    def build_shape(self) -> Any:
        """Build the 3D watertight OpenCASCADE B-Rep solid (lazy OCC import)."""
        return self.part.build_solid()


@dataclass(frozen=True)
class MiterCorner:
    """Metadata for one automatically mitered corner between adjacent flanges."""

    edges: tuple[str, str]
    corner_xy_mm: tuple[float, float]
    miter_angle_deg: float
    gap_mm: float


@dataclass(frozen=True)
class MiterFlangeResult:
    """Result of :func:`miter_flange` (chained flanges + corner miter geometry)."""

    part: SheetMetalPart
    flat_pattern: FlatPattern
    edges: tuple[str, ...]
    flange_position: str
    position_offset_mm: float
    bend_angle_deg: float
    flange_length_mm: float
    bend_radius_mm: float
    k_factor: float
    bend_allowance_mm: float
    bend_deduction_mm: float
    outside_setback_mm: float
    miter_gap_mm: float
    miter_corners: tuple[MiterCorner, ...]

    def build_shape(self) -> Any:
        """Build the 3D watertight B-Rep solid with corner miter relief cuts."""
        solid = self.part.build_solid()
        if not self.miter_corners or self.miter_gap_mm <= 0.0:
            return solid

        from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCC.Core.gp import gp_Pnt

        w, l, (ox, oy, oz) = self.part._base
        t = self.part.thickness
        g = self.miter_gap_mm
        cut_h = max(self.flange_length_mm, t) + 2.0 * self.outside_setback_mm + 2.0
        z0 = oz - 1.0 if any(fl.direction == 'down' for fl in self.part._flanges) else oz + t + 0.05

        for corner in self.miter_corners:
            cx, cy = corner.corner_xy_mm
            # Trim a small corner relief pocket at the meeting flange tip zone.
            x0 = cx - 0.5 * g
            y0 = cy - 0.5 * g
            cutter = BRepPrimAPI_MakeBox(gp_Pnt(x0, y0, z0), g, g, cut_h).Shape()
            cut_op = BRepAlgoAPI_Cut(solid, cutter)
            if cut_op.IsDone() and not cut_op.Shape().IsNull():
                solid = cut_op.Shape()
        return solid


def edge_flange(
    base_width: Any,
    base_length: Any,
    thickness: Any,
    bend_radius: Any,
    edge: str,
    flange_length: Any,
    bend_angle: Any,
    *,
    direction: str = 'up',
    flange_position: str = 'material_inside',
    k_factor: float = 0.44,
    name: str = 'edge_flange_part',
) -> EdgeFlangeResult:
    """Create a sheet-metal edge flange with exact K-factor & flange-position math.

    Parameters
    ----------
    base_width, base_length, thickness, bend_radius, flange_length
        Pint length Quantities (e.g. ``100 * mm``).
    bend_angle
        Pint angle Quantity (e.g. ``90 * degree``).
    edge
        Target base edge: ``'front'``, ``'right'``, ``'back'``, or ``'left'``.
    direction
        Bend direction: ``'up'`` or ``'down'``.
    flange_position
        ``'material_inside'``, ``'material_outside'``, or ``'bend_outside'``.
    k_factor
        Neutral-axis K-factor in ``[0, 1]`` (default ``0.44``).
    """
    bw = _require_length_mm(base_width, 'base_width')
    bl = _require_length_mm(base_length, 'base_length')
    t = _require_length_mm(thickness, 'thickness')
    r = _require_length_mm(bend_radius, 'bend_radius')
    flen = _require_length_mm(flange_length, 'flange_length')
    ang = _require_angle_deg(bend_angle, 'bend_angle')

    edge_l = str(edge).lower()
    if edge_l not in VALID_EDGES:
        raise ValueError(f'edge must be one of {VALID_EDGES}, got {edge!r}')

    ba = compute_bend_allowance(ang, r, t, k_factor)
    ossb = compute_outside_setback(ang, r, t)
    bd = compute_bend_deduction(ang, r, t, k_factor)
    pos_l = str(flange_position).lower()
    offset = _flange_position_offset_mm(pos_l, t, ossb)

    eff_w = bw + (offset if edge_l in ('left', 'right') else 0.0)
    eff_l = bl + (offset if edge_l in ('front', 'back') else 0.0)
    ox = -offset if edge_l == 'left' else 0.0
    oy = -offset if edge_l == 'front' else 0.0

    part = SheetMetalPart(thickness=t, bend_radius=r, k_factor=k_factor, name=name)
    part.base_flange(eff_w, eff_l, origin=(ox, oy, 0.0))
    part.edge_flange(
        edge=edge_l,
        length=flen,
        angle_deg=ang,
        direction=direction,
        bend_radius=r,
        k_factor=k_factor,
    )
    flat = part.unfold()

    return EdgeFlangeResult(
        part=part,
        flat_pattern=flat,
        edge=edge_l,
        flange_position=pos_l,
        position_offset_mm=offset,
        bend_angle_deg=ang,
        flange_length_mm=flen,
        bend_radius_mm=r,
        k_factor=float(k_factor),
        bend_allowance_mm=ba,
        bend_deduction_mm=bd,
        outside_setback_mm=ossb,
    )


def _miter_corners_for_edges(
    edges: tuple[str, ...],
    ox: float,
    oy: float,
    eff_w: float,
    eff_l: float,
    gap_mm: float,
) -> tuple[MiterCorner, ...]:
    """Identify every shared adjacent corner between flanged edges."""
    edge_set = set(edges)
    corner_coords = {
        ('left', 'front'): (ox, oy),
        ('right', 'front'): (ox + eff_w, oy),
        ('right', 'back'): (ox + eff_w, oy + eff_l),
        ('left', 'back'): (ox, oy + eff_l),
    }
    found: list[MiterCorner] = []
    for pair in (
        ('left', 'front'),
        ('right', 'front'),
        ('right', 'back'),
        ('left', 'back'),
    ):
        if pair[0] in edge_set and pair[1] in edge_set:
            found.append(
                MiterCorner(
                    edges=pair,
                    corner_xy_mm=corner_coords[pair],
                    miter_angle_deg=45.0,
                    gap_mm=gap_mm,
                )
            )
    return tuple(found)


def _apply_flat_miter_notches(
    flat: FlatPattern,
    corners: tuple[MiterCorner, ...],
    gap_mm: float,
) -> FlatPattern:
    """Trim 45-degree corner miter relief bevels at inner re-entrant corners."""
    if not corners or gap_mm <= 0.0 or len(flat.outer_contour) < 4:
        return flat

    corner_pts = [c.corner_xy_mm for c in corners]
    pts = list(flat.outer_contour)
    n = len(pts)
    new_pts: list[tuple[float, float]] = []
    tol = 1e-4

    for i in range(n):
        p = pts[i]
        is_corner = any(math.hypot(p[0] - cx, p[1] - cy) <= tol for cx, cy in corner_pts)
        if not is_corner:
            new_pts.append(p)
            continue
        prev_p = pts[(i - 1) % n]
        next_p = pts[(i + 1) % n]
        d_prev = math.hypot(prev_p[0] - p[0], prev_p[1] - p[1])
        d_next = math.hypot(next_p[0] - p[0], next_p[1] - p[1])
        trim = min(0.5 * gap_mm, 0.25 * d_prev, 0.25 * d_next)
        if trim <= 1e-6:
            new_pts.append(p)
            continue
        p_in = (
            p[0] + (prev_p[0] - p[0]) * (trim / d_prev),
            p[1] + (prev_p[1] - p[1]) * (trim / d_prev),
        )
        p_out = (
            p[0] + (next_p[0] - p[0]) * (trim / d_next),
            p[1] + (next_p[1] - p[1]) * (trim / d_next),
        )
        new_pts.append(p_in)
        new_pts.append(p_out)

    # Recompute flat-pattern area & bounding box after miter bevels.
    area = 0.0
    for i in range(len(new_pts)):
        x1, y1 = new_pts[i]
        x2, y2 = new_pts[(i + 1) % len(new_pts)]
        area += x1 * y2 - x2 * y1
    xs = [pt[0] for pt in new_pts]
    ys = [pt[1] for pt in new_pts]
    return FlatPattern(
        outer_contour=new_pts,
        bend_lines=list(flat.bend_lines),
        thickness=flat.thickness,
        width=max(xs) - min(xs),
        height=max(ys) - min(ys),
        area=abs(0.5 * area),
    )


def miter_flange(
    base_width: Any,
    base_length: Any,
    thickness: Any,
    bend_radius: Any,
    edges: Sequence[str],
    flange_length: Any,
    bend_angle: Any,
    *,
    direction: str = 'up',
    flange_position: str = 'material_inside',
    k_factor: float = 0.44,
    miter_gap: Any | None = None,
    name: str = 'miter_flange_part',
) -> MiterFlangeResult:
    """Create chained multi-edge miter flanges with automatic corner relief."""
    bw = _require_length_mm(base_width, 'base_width')
    bl = _require_length_mm(base_length, 'base_length')
    t = _require_length_mm(thickness, 'thickness')
    r = _require_length_mm(bend_radius, 'bend_radius')
    flen = _require_length_mm(flange_length, 'flange_length')
    ang = _require_angle_deg(bend_angle, 'bend_angle')
    gap_mm = (0.5 * t) if miter_gap is None else _require_length_mm(miter_gap, 'miter_gap')
    if gap_mm < 0.0:
        raise ValueError(f'miter_gap must be >= 0, got {gap_mm}')

    norm_edges = tuple(str(e).lower() for e in edges)
    if len(norm_edges) < 2:
        raise ValueError('miter_flange requires at least 2 edges.')
    if len(set(norm_edges)) != len(norm_edges):
        raise ValueError(f'Duplicate edges in miter_flange: {norm_edges}')
    for e in norm_edges:
        if e not in VALID_EDGES:
            raise ValueError(f'edge must be one of {VALID_EDGES}, got {e!r}')

    # Verify chained edges form a connected adjacent sequence.
    for a, b in zip(norm_edges, norm_edges[1:]):
        if frozenset((a, b)) not in _ADJACENT_CORNERS:
            raise ValueError(
                f'miter_flange edges must be consecutive adjacent edges; '
                f'{a!r} and {b!r} are not adjacent.'
            )

    ba = compute_bend_allowance(ang, r, t, k_factor)
    ossb = compute_outside_setback(ang, r, t)
    bd = compute_bend_deduction(ang, r, t, k_factor)
    pos_l = str(flange_position).lower()
    offset = _flange_position_offset_mm(pos_l, t, ossb)

    edge_set = set(norm_edges)
    add_left = offset if 'left' in edge_set else 0.0
    add_right = offset if 'right' in edge_set else 0.0
    add_front = offset if 'front' in edge_set else 0.0
    add_back = offset if 'back' in edge_set else 0.0
    eff_w = bw + add_left + add_right
    eff_l = bl + add_front + add_back
    ox, oy = -add_left, -add_front

    part = SheetMetalPart(thickness=t, bend_radius=r, k_factor=k_factor, name=name)
    part.base_flange(eff_w, eff_l, origin=(ox, oy, 0.0))
    for e in norm_edges:
        part.edge_flange(
            edge=e,
            length=flen,
            angle_deg=ang,
            direction=direction,
            bend_radius=r,
            k_factor=k_factor,
        )

    corners = _miter_corners_for_edges(norm_edges, ox, oy, eff_w, eff_l, gap_mm)
    flat = _apply_flat_miter_notches(part.unfold(), corners, gap_mm)

    return MiterFlangeResult(
        part=part,
        flat_pattern=flat,
        edges=norm_edges,
        flange_position=pos_l,
        position_offset_mm=offset,
        bend_angle_deg=ang,
        flange_length_mm=flen,
        bend_radius_mm=r,
        k_factor=float(k_factor),
        bend_allowance_mm=ba,
        bend_deduction_mm=bd,
        outside_setback_mm=ossb,
        miter_gap_mm=gap_mm,
        miter_corners=corners,
    )


def _fmt(val: float) -> str:
    """Deterministic compact float formatting for DXF R12 coordinates."""
    return f'{0.0 if abs(val) < 1e-12 else val:.6f}'


def _dxf_layer(name: str, color: int, linetype: str) -> list[str]:
    return [
        '0', 'LAYER',
        '2', name,
        '70', '0',
        '62', str(color),
        '6', linetype,
    ]


def _bend_annotation_text(bl: BendLine) -> str:
    arrow = 'UP' if bl.direction.lower() == 'up' else 'DOWN'
    return f'{arrow} {bl.angle_deg:.1f} DEG R{bl.radius:.2f}'


def export_flat_pattern_dxf(
    flat_pattern: FlatPattern,
    path: str | Path | None = None,
    *,
    include_annotations: bool = True,
) -> str:
    """Export ``flat_pattern`` to a deterministic pure-Python DXF R12 string.

    Emits standard CNC/laser layers:
    - ``OUTER_CONTOUR`` (closed ``POLYLINE`` + ``VERTEX`` + ``SEQEND``)
    - ``BEND_UP`` (``LINE`` entities + optional ``TEXT`` annotations)
    - ``BEND_DOWN`` (``LINE`` entities + optional ``TEXT`` annotations)

    When ``path`` is given, writes the UTF-8 DXF file to disk and returns
    the DXF payload. Works with zero external dependencies (no ``ezdxf``).
    """
    if not flat_pattern.outer_contour or len(flat_pattern.outer_contour) < 3:
        raise ValueError('flat_pattern.outer_contour must contain at least 3 points.')

    out: list[str] = [
        '0', 'SECTION',
        '2', 'HEADER',
        '9', '$ACADVER',
        '1', 'AC1009',
        '9', '$INSUNITS',
        '70', '4',
        '0', 'ENDSEC',
        '0', 'SECTION',
        '2', 'TABLES',
        '0', 'TABLE',
        '2', 'LAYER',
        '70', '3',
        *_dxf_layer('OUTER_CONTOUR', 7, 'CONTINUOUS'),
        *_dxf_layer('BEND_UP', 3, 'DASHED'),
        *_dxf_layer('BEND_DOWN', 1, 'DASHDOT'),
        '0', 'ENDTAB',
        '0', 'ENDSEC',
        '0', 'SECTION',
        '2', 'ENTITIES',
    ]

    # Outer contour as a closed R12 2D POLYLINE.
    out.extend([
        '0', 'POLYLINE',
        '8', 'OUTER_CONTOUR',
        '66', '1',
        '70', '1',
    ])
    for x, y in flat_pattern.outer_contour:
        out.extend([
            '0', 'VERTEX',
            '8', 'OUTER_CONTOUR',
            '10', _fmt(x),
            '20', _fmt(y),
            '30', '0.000000',
        ])
    out.extend(['0', 'SEQEND', '8', 'OUTER_CONTOUR'])

    # Bend lines on BEND_UP / BEND_DOWN layers + optional annotations.
    text_height = max(2.0, min(5.0, 0.03 * max(flat_pattern.width, flat_pattern.height, 1.0)))
    for bl in flat_pattern.bend_lines:
        layer = 'BEND_UP' if bl.direction.lower() == 'up' else 'BEND_DOWN'
        x1, y1 = bl.start
        x2, y2 = bl.end
        out.extend([
            '0', 'LINE',
            '8', layer,
            '10', _fmt(x1),
            '20', _fmt(y1),
            '30', '0.000000',
            '11', _fmt(x2),
            '21', _fmt(y2),
            '31', '0.000000',
        ])
        if include_annotations:
            mx, my = 0.5 * (x1 + x2), 0.5 * (y1 + y2)
            out.extend([
                '0', 'TEXT',
                '8', layer,
                '10', _fmt(mx),
                '20', _fmt(my),
                '30', '0.000000',
                '40', _fmt(text_height),
                '1', _bend_annotation_text(bl),
            ])

    out.extend(['0', 'ENDSEC', '0', 'EOF'])
    payload = '\n'.join(out) + '\n'

    if path is not None:
        Path(path).write_text(payload, encoding='utf-8')
    return payload
