"""OCC Multi-Flange Sheet-Metal Enclosure / U-Channel Builder & Flat-Pattern DXF.

All OpenCASCADE (``OCC.Core.*``) imports are strictly lazy inside OCC build
functions so importing this module requires ZERO OCC, PyQt6, or OpenGL.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from pathlib import Path
from typing import Any, Sequence

__all__ = [
    'BendLine2D',
    'EnclosureFlatPattern',
    'FlatPatternDxfResult',
    'MountingHoleSpec',
    'OccEnclosureResult',
    'SheetMetalEnclosureSpec',
    'build_occ_enclosure_solid',
    'compute_enclosure_flat_pattern',
    'export_flat_pattern_dxf',
]

_VALID_SIDES: tuple[str, ...] = ('left', 'right', 'front', 'back')


def _req_len_mm(val: Any, name: str, *, allow_zero: bool = False, allow_negative: bool = False) -> float:
    if isinstance(val, (int, float, bool)) or not hasattr(val, 'to'):
        raise TypeError(f'{name} requires a length Quantity (e.g. 2.0 * mm), got {type(val).__name__}.')
    try:
        mag = float(val.to('mm').magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(mag):
        raise ValueError(f'{name} must be finite, got {val!r}.')
    if not allow_negative:
        if allow_zero:
            if mag < 0.0:
                raise ValueError(f'{name} must be >= 0 mm, got {mag}.')
        elif mag <= 0.0:
            raise ValueError(f'{name} must be > 0 mm, got {mag}.')
    return mag


@dataclass(frozen=True)
class MountingHoleSpec:
    """Through-hole on the flat base web (coordinates relative to base center)."""

    x: Any
    y: Any
    diameter: Any


@dataclass(frozen=True)
class SheetMetalEnclosureSpec:
    """Parametric U-channel or multi-flange sheet-metal enclosure specification."""

    base_width: Any
    base_length: Any
    flange_height: Any
    thickness: Any
    bend_radius: Any
    flange_sides: tuple[str, ...] = ('left', 'right', 'front', 'back')
    bend_angle_deg: float = 90.0
    k_factor: float = 0.40
    corner_relief_radius: Any = None
    mounting_holes: tuple[MountingHoleSpec, ...] = ()


@dataclass(frozen=True)
class BendLine2D:
    """Single 2D bend-line segment on the flat pattern."""

    side: str
    start_xy_mm: tuple[float, float]
    end_xy_mm: tuple[float, float]
    angle_deg: float
    radius_mm: float
    direction: str = 'UP'


@dataclass(frozen=True)
class EnclosureFlatPattern:
    """Pure-Python 2D flat-pattern geometry with K-factor bend allowance."""

    base_width_mm: float
    base_length_mm: float
    flange_height_mm: float
    thickness_mm: float
    bend_radius_mm: float
    bend_angle_deg: float
    k_factor: float
    flange_sides: tuple[str, ...]
    bend_allowance_mm: float
    bend_deduction_mm: float
    outside_setback_mm: float
    flat_width_mm: float
    flat_length_mm: float
    blank_area_mm2: float
    outer_contour_mm: tuple[tuple[float, float], ...]
    bend_lines_mm: tuple[BendLine2D, ...]
    holes_mm: tuple[tuple[float, float, float], ...]
    corner_reliefs_mm: tuple[tuple[float, float, float], ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            'base_width_mm': round(self.base_width_mm, 4),
            'base_length_mm': round(self.base_length_mm, 4),
            'flange_height_mm': round(self.flange_height_mm, 4),
            'thickness_mm': round(self.thickness_mm, 4),
            'bend_radius_mm': round(self.bend_radius_mm, 4),
            'bend_angle_deg': round(self.bend_angle_deg, 4),
            'k_factor': round(self.k_factor, 4),
            'flange_sides': list(self.flange_sides),
            'bend_allowance_mm': round(self.bend_allowance_mm, 4),
            'bend_deduction_mm': round(self.bend_deduction_mm, 4),
            'outside_setback_mm': round(self.outside_setback_mm, 4),
            'flat_width_mm': round(self.flat_width_mm, 4),
            'flat_length_mm': round(self.flat_length_mm, 4),
            'blank_area_mm2': round(self.blank_area_mm2, 4),
            'n_contour_vertices': len(self.outer_contour_mm),
            'n_bend_lines': len(self.bend_lines_mm),
            'n_holes': len(self.holes_mm),
            'n_corner_reliefs': len(self.corner_reliefs_mm),
        }


@dataclass(frozen=True)
class FlatPatternDxfResult:
    """Result of writing an AutoCAD R12 DXF flat-pattern file."""

    path: str
    entity_count: int
    layers: tuple[str, ...]
    byte_length: int


@dataclass(frozen=True)
class OccEnclosureResult:
    """Result of building the 3D OCC B-Rep sheet-metal enclosure solid."""

    shape: Any
    flat_pattern: EnclosureFlatPattern
    is_valid: bool
    volume_mm3: float
    bbox_min_mm: tuple[float, float, float]
    bbox_max_mm: tuple[float, float, float]

    def to_dict(self) -> dict[str, Any]:
        return {
            'is_valid': self.is_valid,
            'volume_mm3': round(self.volume_mm3, 4),
            'bbox_min_mm': [round(v, 4) for v in self.bbox_min_mm],
            'bbox_max_mm': [round(v, 4) for v in self.bbox_max_mm],
            'flat_pattern': self.flat_pattern.to_dict(),
        }


def _validate_spec(spec: SheetMetalEnclosureSpec) -> tuple[
    float, float, float, float, float, float, float, tuple[str, ...], float, tuple[tuple[float, float, float], ...]
]:
    w = _req_len_mm(spec.base_width, 'base_width')
    length = _req_len_mm(spec.base_length, 'base_length')
    h = _req_len_mm(spec.flange_height, 'flange_height')
    t = _req_len_mm(spec.thickness, 'thickness')
    r = _req_len_mm(spec.bend_radius, 'bend_radius')
    angle, k = float(spec.bend_angle_deg), float(spec.k_factor)
    if not math.isfinite(angle) or not (10.0 <= angle <= 135.0):
        raise ValueError(f'bend_angle_deg must be in [10, 135], got {angle}.')
    if not math.isfinite(k) or not (0.0 < k < 1.0):
        raise ValueError(f'k_factor must be in (0, 1), got {k}.')
    sides = tuple(dict.fromkeys(str(s).lower() for s in spec.flange_sides))
    if not sides or any(s not in _VALID_SIDES for s in sides):
        raise ValueError(f'flange_sides must be non-empty subset of {_VALID_SIDES}, got {spec.flange_sides!r}.')

    ossb = (r + t) * math.tan(math.radians(angle) * 0.5)
    if h <= ossb + 1e-6:
        raise ValueError(f'flange_height ({h} mm) must exceed outside setback ({ossb:.3f} mm).')
    wx0 = -0.5 * w + (ossb if 'left' in sides else 0.0)
    wx1 = 0.5 * w - (ossb if 'right' in sides else 0.0)
    wy0 = -0.5 * length + (ossb if 'front' in sides else 0.0)
    wy1 = 0.5 * length - (ossb if 'back' in sides else 0.0)
    if (wx1 - wx0) <= 2.0 * t or (wy1 - wy0) <= 2.0 * t:
        raise ValueError('Base web too small for requested bend_radius, thickness, and flange_sides.')

    r_rel = 0.0 if spec.corner_relief_radius is None else _req_len_mm(
        spec.corner_relief_radius, 'corner_relief_radius', allow_zero=True
    )
    holes: list[tuple[float, float, float]] = []
    for idx, hole in enumerate(spec.mounting_holes):
        hx = _req_len_mm(hole.x, f'mounting_holes[{idx}].x', allow_zero=True, allow_negative=True)
        hy = _req_len_mm(hole.y, f'mounting_holes[{idx}].y', allow_zero=True, allow_negative=True)
        hd = _req_len_mm(hole.diameter, f'mounting_holes[{idx}].diameter')
        rad = 0.5 * hd
        if hx - rad <= wx0 or hx + rad >= wx1 or hy - rad <= wy0 or hy + rad >= wy1:
            raise ValueError(f'mounting_holes[{idx}] at ({hx}, {hy}) D={hd} lies outside flat base web.')
        holes.append((hx, hy, hd))
    return w, length, h, t, r, angle, k, sides, r_rel, tuple(holes)


def _simplify_closed_polygon(pts: Sequence[tuple[float, float]]) -> tuple[tuple[float, float], ...]:
    dedup: list[tuple[float, float]] = []
    for p in pts:
        if not dedup or math.hypot(p[0] - dedup[-1][0], p[1] - dedup[-1][1]) > 1e-9:
            dedup.append(p)
    if len(dedup) > 1 and math.hypot(dedup[0][0] - dedup[-1][0], dedup[0][1] - dedup[-1][1]) <= 1e-9:
        dedup.pop()
    out: list[tuple[float, float]] = []
    n = len(dedup)
    for i in range(n):
        p0, p1, p2 = dedup[(i - 1) % n], dedup[i], dedup[(i + 1) % n]
        cross = (p1[0] - p0[0]) * (p2[1] - p1[1]) - (p1[1] - p0[1]) * (p2[0] - p1[0])
        if abs(cross) > 1e-9:
            out.append(p1)
    return tuple(out)


def _polygon_area(pts: Sequence[tuple[float, float]]) -> float:
    n = len(pts)
    return 0.5 * abs(sum(pts[i][0] * pts[(i + 1) % n][1] - pts[(i + 1) % n][0] * pts[i][1] for i in range(n)))


def compute_enclosure_flat_pattern(spec: SheetMetalEnclosureSpec) -> EnclosureFlatPattern:
    """Compute exact K-factor flat-pattern contour, bend lines, holes, and reliefs."""
    w, length, h, t, r, angle, k, sides, r_rel, holes = _validate_spec(spec)
    ossb = (r + t) * math.tan(math.radians(angle) * 0.5)
    ba = math.radians(angle) * (r + k * t)
    bd = 2.0 * ossb - ba
    ext = ba + (h - ossb)

    has_l, has_r, has_f, has_b = 'left' in sides, 'right' in sides, 'front' in sides, 'back' in sides
    wx0, wx1 = -0.5 * w + (ossb if has_l else 0.0), 0.5 * w - (ossb if has_r else 0.0)
    wy0, wy1 = -0.5 * length + (ossb if has_f else 0.0), 0.5 * length - (ossb if has_b else 0.0)

    pts: list[tuple[float, float]] = []
    pts.extend([(wx0, wy0 - ext), (wx1, wy0 - ext), (wx1, wy0)] if has_f else [(wx0, wy0), (wx1, wy0)])
    pts.extend([(wx1 + ext, wy0), (wx1 + ext, wy1), (wx1, wy1)] if has_r else [(wx1, wy1)])
    pts.extend([(wx1, wy1 + ext), (wx0, wy1 + ext), (wx0, wy1)] if has_b else [(wx0, wy1)])
    if has_l:
        pts.extend([(wx0 - ext, wy1), (wx0 - ext, wy0), (wx0, wy0)])
    contour = _simplify_closed_polygon(pts)

    bend_lines: list[BendLine2D] = []
    if has_l:
        bend_lines.append(BendLine2D('left', (wx0 - 0.5 * ba, wy0), (wx0 - 0.5 * ba, wy1), angle, r))
    if has_r:
        bend_lines.append(BendLine2D('right', (wx1 + 0.5 * ba, wy0), (wx1 + 0.5 * ba, wy1), angle, r))
    if has_f:
        bend_lines.append(BendLine2D('front', (wx0, wy0 - 0.5 * ba), (wx1, wy0 - 0.5 * ba), angle, r))
    if has_b:
        bend_lines.append(BendLine2D('back', (wx0, wy1 + 0.5 * ba), (wx1, wy1 + 0.5 * ba), angle, r))

    reliefs = tuple(
        (cx, cy, r_rel)
        for cond, cx, cy in (
            (has_l and has_f, wx0, wy0), (has_r and has_f, wx1, wy0),
            (has_r and has_b, wx1, wy1), (has_l and has_b, wx0, wy1),
        )
        if r_rel > 0.0 and cond
    )
    flat_w = (wx1 - wx0) + ext * (int(has_l) + int(has_r))
    flat_l = (wy1 - wy0) + ext * (int(has_f) + int(has_b))
    blank_area = max(0.0, _polygon_area(contour) - sum(math.pi * (0.5 * hd) ** 2 for _, _, hd in holes))

    return EnclosureFlatPattern(
        base_width_mm=w, base_length_mm=length, flange_height_mm=h, thickness_mm=t,
        bend_radius_mm=r, bend_angle_deg=angle, k_factor=k, flange_sides=sides,
        bend_allowance_mm=ba, bend_deduction_mm=bd, outside_setback_mm=ossb,
        flat_width_mm=flat_w, flat_length_mm=flat_l, blank_area_mm2=blank_area,
        outer_contour_mm=contour, bend_lines_mm=tuple(bend_lines),
        holes_mm=holes, corner_reliefs_mm=reliefs,
    )


def export_flat_pattern_dxf(flat: EnclosureFlatPattern, out_path: str | Path) -> FlatPatternDxfResult:
    """Write a clean AutoCAD R12 DXF flat pattern with contour, bend, hole, and relief layers."""
    layers = ('OUTER_CONTOUR', 'BEND_LINES', 'HOLES', 'CORNER_RELIEF')
    colors = {'OUTER_CONTOUR': 7, 'BEND_LINES': 2, 'HOLES': 4, 'CORNER_RELIEF': 6}
    lines: list[str] = [
        '0', 'SECTION', '2', 'HEADER', '9', '$ACADVER', '1', 'AC1009', '0', 'ENDSEC',
        '0', 'SECTION', '2', 'TABLES', '0', 'TABLE', '2', 'LAYER', '70', str(len(layers)),
    ]
    for lay in layers:
        lines.extend(['0', 'LAYER', '2', lay, '70', '0', '62', str(colors[lay]), '6', 'CONTINUOUS'])
    lines.extend(['0', 'ENDTAB', '0', 'ENDSEC', '0', 'SECTION', '2', 'ENTITIES'])

    ent_count = 0
    n_pts = len(flat.outer_contour_mm)
    for i in range(n_pts):
        (x1, y1), (x2, y2) = flat.outer_contour_mm[i], flat.outer_contour_mm[(i + 1) % n_pts]
        lines.extend(['0', 'LINE', '8', 'OUTER_CONTOUR', '10', f'{x1:.6f}', '20', f'{y1:.6f}', '30', '0.0', '11', f'{x2:.6f}', '21', f'{y2:.6f}', '31', '0.0'])
        ent_count += 1
    for bl in flat.bend_lines_mm:
        lines.extend(['0', 'LINE', '8', 'BEND_LINES', '10', f'{bl.start_xy_mm[0]:.6f}', '20', f'{bl.start_xy_mm[1]:.6f}', '30', '0.0', '11', f'{bl.end_xy_mm[0]:.6f}', '21', f'{bl.end_xy_mm[1]:.6f}', '31', '0.0'])
        ent_count += 1
    for hx, hy, hd in flat.holes_mm:
        lines.extend(['0', 'CIRCLE', '8', 'HOLES', '10', f'{hx:.6f}', '20', f'{hy:.6f}', '30', '0.0', '40', f'{0.5 * hd:.6f}'])
        ent_count += 1
    for cx, cy, cr in flat.corner_reliefs_mm:
        lines.extend(['0', 'CIRCLE', '8', 'CORNER_RELIEF', '10', f'{cx:.6f}', '20', f'{cy:.6f}', '30', '0.0', '40', f'{cr:.6f}'])
        ent_count += 1

    lines.extend(['0', 'ENDSEC', '0', 'EOF'])
    content = '\n'.join(lines) + '\n'
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(content, encoding='ascii')
    return FlatPatternDxfResult(str(out), ent_count, layers, len(content.encode('ascii')))


def _make_flange_prism_occ(
    side: str, edge_coord: float, span_min: float, span_max: float,
    t: float, r_in: float, h: float, angle_rad: float,
) -> Any:
    """Build one bent flange solid prism (with small web overlap) in OCC."""
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeWire
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCC.Core.GC import GC_MakeArcOfCircle
    from OCC.Core.gp import gp_Pnt, gp_Vec

    r_out = r_in + t
    leg = h - r_out * math.tan(0.5 * angle_rad)
    overlap = min(0.5 * t, 0.5)
    sign = 1.0 if side in ('right', 'back') else -1.0

    def _pt(u: float, z: float) -> Any:
        c_val = edge_coord + sign * u
        return gp_Pnt(c_val, span_min, z) if side in ('left', 'right') else gp_Pnt(span_min, c_val, z)

    def _arc(rad: float, th: float) -> Any:
        return _pt(rad * math.sin(th), r_out - rad * math.cos(th))

    ut, uz = math.cos(angle_rad), math.sin(angle_rad)
    p_o0, p_o1 = _pt(-overlap, 0.0), _arc(r_out, 0.0)
    p_om, p_o2 = _arc(r_out, 0.5 * angle_rad), _arc(r_out, angle_rad)
    p_o3 = _pt(r_out * math.sin(angle_rad) + leg * ut, r_out - r_out * math.cos(angle_rad) + leg * uz)
    p_i3 = _pt(r_in * math.sin(angle_rad) + leg * ut, r_out - r_in * math.cos(angle_rad) + leg * uz)
    p_i2, p_im, p_i1, p_i0 = _arc(r_in, angle_rad), _arc(r_in, 0.5 * angle_rad), _arc(r_in, 0.0), _pt(-overlap, t)

    edges = (
        BRepBuilderAPI_MakeEdge(p_o0, p_o1).Edge(),
        BRepBuilderAPI_MakeEdge(GC_MakeArcOfCircle(p_o1, p_om, p_o2).Value()).Edge(),
        BRepBuilderAPI_MakeEdge(p_o2, p_o3).Edge(),
        BRepBuilderAPI_MakeEdge(p_o3, p_i3).Edge(),
        BRepBuilderAPI_MakeEdge(p_i3, p_i2).Edge(),
        BRepBuilderAPI_MakeEdge(GC_MakeArcOfCircle(p_i2, p_im, p_i1).Value()).Edge(),
        BRepBuilderAPI_MakeEdge(p_i1, p_i0).Edge(),
        BRepBuilderAPI_MakeEdge(p_i0, p_o0).Edge(),
    )
    wb = BRepBuilderAPI_MakeWire()
    for e in edges:
        wb.Add(e)
    face = BRepBuilderAPI_MakeFace(wb.Wire(), True).Face()
    span = span_max - span_min
    vec = gp_Vec(0.0, span, 0.0) if side in ('left', 'right') else gp_Vec(span, 0.0, 0.0)
    return BRepPrimAPI_MakePrism(face, vec).Shape()


def build_occ_enclosure_solid(spec: SheetMetalEnclosureSpec) -> OccEnclosureResult:
    """Build a valid 3D OCC B-Rep sheet-metal U-channel or 4-flange enclosure solid."""
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt
    from OCC.Core.GProp import GProp_GProps

    flat = compute_enclosure_flat_pattern(spec)
    w, length, h = flat.base_width_mm, flat.base_length_mm, flat.flange_height_mm
    t, r_in, ossb = flat.thickness_mm, flat.bend_radius_mm, flat.outside_setback_mm
    sides, angle_rad = flat.flange_sides, math.radians(flat.bend_angle_deg)

    wx0, wx1 = -0.5 * w + (ossb if 'left' in sides else 0.0), 0.5 * w - (ossb if 'right' in sides else 0.0)
    wy0, wy1 = -0.5 * length + (ossb if 'front' in sides else 0.0), 0.5 * length - (ossb if 'back' in sides else 0.0)

    solid = BRepPrimAPI_MakeBox(gp_Pnt(wx0, wy0, 0.0), gp_Pnt(wx1, wy1, t)).Shape()
    for side, edge_c, s_min, s_max in (
        ('left', wx0, wy0, wy1), ('right', wx1, wy0, wy1),
        ('front', wy0, wx0, wx1), ('back', wy1, wx0, wx1),
    ):
        if side in sides:
            solid = BRepAlgoAPI_Fuse(solid, _make_flange_prism_occ(side, edge_c, s_min, s_max, t, r_in, h, angle_rad)).Shape()

    for hx, hy, hd in flat.holes_mm:
        cyl = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(hx, hy, -t), gp_Dir(0.0, 0.0, 1.0)), 0.5 * hd, 3.0 * t).Shape()
        solid = BRepAlgoAPI_Cut(solid, cyl).Shape()
    for cx, cy, cr in flat.corner_reliefs_mm:
        cyl = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(cx, cy, -t), gp_Dir(0.0, 0.0, 1.0)), cr, 3.0 * t).Shape()
        solid = BRepAlgoAPI_Cut(solid, cyl).Shape()

    valid = bool(BRepCheck_Analyzer(solid).IsValid())
    props = GProp_GProps()
    brepgprop.VolumeProperties(solid, props)
    box = Bnd_Box()
    brepbndlib.AddOptimal(solid, box, True, False)
    xmin, ymin, zmin, xmax, ymax, zmax = box.Get()
    return OccEnclosureResult(
        shape=solid, flat_pattern=flat, is_valid=valid, volume_mm3=float(props.Mass()),
        bbox_min_mm=(float(xmin), float(ymin), float(zmin)),
        bbox_max_mm=(float(xmax), float(ymax), float(zmax)),
    )
