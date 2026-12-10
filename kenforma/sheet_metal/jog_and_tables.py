"""Phase 3 Sheet Metal: BendTable, sheet_jog, and forming_tool.

Standalone module building on :mod:`kenforma.sheet_metal.unfold`:
- :class:`BendTable`: bilinear/trilinear lookup over ``(thickness, radius, angle)``
  supporting ``k_factor``, ``bend_allowance``, and ``bend_deduction`` modes,
  standard material presets (6061-T6, mild steel, 304 stainless), and JSON/CSV IO.
- :func:`sheet_jog`: SolidWorks-style two-bend offset jog (``outside_offset`` /
  ``inside_offset`` / ``overall_dimension``, ``fix_projected_length``), 2-bend
  flat pattern, and lazy-OCC watertight 3D solid.
- :func:`forming_tool`: sheet-metal ``louver``, ``dimple``, and ``lance``
  features with flat-pattern punch annotations and lazy-OCC 3D geometry.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
import io
import json
import math
from pathlib import Path
from typing import Any

from kenforma.sheet_metal.unfold import (
    BendLine,
    FlatPattern,
    compute_bend_allowance,
    compute_bend_deduction,
    compute_outside_setback,
)

VALID_TABLE_MODES = ('k_factor', 'bend_allowance', 'bend_deduction')
VALID_JOG_POSITIONS = ('outside_offset', 'inside_offset', 'overall_dimension')
VALID_FORMING_KINDS = ('louver', 'dimple', 'lance')


def _req_len_mm(val: Any, name: str) -> float:
    if not hasattr(val, 'to'):
        raise TypeError(f'{name} requires a length Quantity (e.g. 10.0 * mm), got {type(val).__name__}.')
    try:
        return float(val.to('mm').magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc


def _req_ang_deg(val: Any, name: str) -> float:
    if not hasattr(val, 'to'):
        raise TypeError(f'{name} requires an angle Quantity (e.g. 90.0 * degree), got {type(val).__name__}.')
    try:
        return float(val.to('degree').magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be an angle Quantity: {exc}') from exc


def _bracket(axis: list[float], x: float) -> tuple[int, int, float]:
    """Return ``(i0, i1, frac)`` bracketing ``x`` in sorted ``axis`` (clamped)."""
    if len(axis) == 1 or x <= axis[0]:
        return 0, 0, 0.0
    if x >= axis[-1]:
        n = len(axis) - 1
        return n, n, 0.0
    for i in range(len(axis) - 1):
        a, b = axis[i], axis[i + 1]
        if a <= x <= b:
            return i, i + 1, (x - a) / (b - a) if b > a else 0.0
    n = len(axis) - 1
    return n, n, 0.0


class BendTable:
    """Bilinear/trilinear bend table over ``(thickness, bend_radius, bend_angle)``."""

    def __init__(
        self,
        mode: str,
        entries: list[tuple[float, float, float, float]],
        *,
        material: str = 'custom',
    ) -> None:
        mode_l = str(mode).lower()
        if mode_l not in VALID_TABLE_MODES:
            raise ValueError(f'mode must be one of {VALID_TABLE_MODES}, got {mode!r}')
        if not entries:
            raise ValueError('BendTable requires at least one entry.')
        self.mode = mode_l
        self.material = str(material)
        self._grid: dict[tuple[float, float, float], float] = {}
        ts, rs, angs = set(), set(), set()
        for t, r, a, v in entries:
            tf, rf, af, vf = float(t), float(r), float(a), float(v)
            if tf <= 0.0 or rf < 0.0 or af <= 0.0 or af > 180.0:
                raise ValueError(f'Invalid BendTable key: ({tf}, {rf}, {af})')
            self._grid[(tf, rf, af)] = vf
            ts.add(tf)
            rs.add(rf)
            angs.add(af)
        self._ts, self._rs, self._angs = sorted(ts), sorted(rs), sorted(angs)

    def _cell(self, ti: int, ri: int, ai: int) -> float:
        key = (self._ts[ti], self._rs[ri], self._angs[ai])
        if key in self._grid:
            return self._grid[key]
        best_k = min(
            self._grid,
            key=lambda k: (k[0] - key[0]) ** 2 + (k[1] - key[1]) ** 2 + (k[2] - key[2]) ** 2,
        )
        return self._grid[best_k]

    def lookup(self, thickness: Any, bend_radius: Any, bend_angle: Any) -> float:
        """Interpolate table value for Pint Quantities ``(thickness, radius, angle)``."""
        return self.lookup_mm_deg(
            _req_len_mm(thickness, 'thickness'),
            _req_len_mm(bend_radius, 'bend_radius'),
            _req_ang_deg(bend_angle, 'bend_angle'),
        )

    def lookup_mm_deg(self, t_mm: float, r_mm: float, a_deg: float) -> float:
        t0, t1, ft = _bracket(self._ts, t_mm)
        r0, r1, fr = _bracket(self._rs, r_mm)
        a0, a1, fa = _bracket(self._angs, a_deg)

        def _bi(ai: int) -> float:
            v00, v10 = self._cell(t0, r0, ai), self._cell(t1, r0, ai)
            v01, v11 = self._cell(t0, r1, ai), self._cell(t1, r1, ai)
            v0 = v00 + ft * (v10 - v00)
            v1 = v01 + ft * (v11 - v01)
            return v0 + fr * (v1 - v0)

        va0 = _bi(a0)
        return va0 if a0 == a1 else va0 + fa * (_bi(a1) - va0)

    def bend_allowance_mm(self, thickness: Any, bend_radius: Any, bend_angle: Any) -> float:
        t, r, a = _req_len_mm(thickness, 'thickness'), _req_len_mm(bend_radius, 'bend_radius'), _req_ang_deg(bend_angle, 'bend_angle')
        val = self.lookup_mm_deg(t, r, a)
        if self.mode == 'k_factor':
            return compute_bend_allowance(a, r, t, val)
        if self.mode == 'bend_allowance':
            return val
        return 2.0 * compute_outside_setback(a, r, t) - val

    def bend_deduction_mm(self, thickness: Any, bend_radius: Any, bend_angle: Any) -> float:
        t, r, a = _req_len_mm(thickness, 'thickness'), _req_len_mm(bend_radius, 'bend_radius'), _req_ang_deg(bend_angle, 'bend_angle')
        val = self.lookup_mm_deg(t, r, a)
        if self.mode == 'k_factor':
            return compute_bend_deduction(a, r, t, val)
        if self.mode == 'bend_deduction':
            return val
        return 2.0 * compute_outside_setback(a, r, t) - val

    def to_dict(self) -> dict[str, Any]:
        return {
            'mode': self.mode,
            'material': self.material,
            'entries': [
                {'thickness_mm': t, 'bend_radius_mm': r, 'bend_angle_deg': a, 'value': self._grid[(t, r, a)]}
                for (t, r, a) in sorted(self._grid)
            ],
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), indent=2, sort_keys=True)

    @classmethod
    def from_json(cls, source: str | Path) -> BendTable:
        if isinstance(source, Path):
            text = source.read_text(encoding='utf-8')
        elif '\n' not in source and not source.lstrip().startswith('{'):
            text = Path(source).read_text(encoding='utf-8')
        else:
            text = source
        data = json.loads(text)
        entries = [
            (float(e['thickness_mm']), float(e['bend_radius_mm']), float(e['bend_angle_deg']), float(e['value']))
            for e in data['entries']
        ]
        return cls(mode=data['mode'], entries=entries, material=data.get('material', 'custom'))

    @classmethod
    def from_csv(cls, source: str | Path, *, mode: str = 'k_factor', material: str = 'custom') -> BendTable:
        if isinstance(source, Path):
            text = source.read_text(encoding='utf-8')
        elif '\n' not in source and ',' not in source:
            text = Path(source).read_text(encoding='utf-8')
        else:
            text = source
        entries = [
            (float(row['thickness_mm']), float(row['bend_radius_mm']), float(row['bend_angle_deg']), float(row['value']))
            for row in csv.DictReader(io.StringIO(text))
        ]
        return cls(mode=mode, entries=entries, material=material)

    @classmethod
    def _preset_k_table(cls, material: str, k_by_ratio: dict[float, float]) -> BendTable:
        ratios = sorted(k_by_ratio)
        entries: list[tuple[float, float, float, float]] = []
        for t in (0.8, 1.5, 2.0, 3.0, 6.0):
            for r in (0.8, 1.5, 2.0, 3.0, 6.0, 12.0):
                i0, i1, frac = _bracket(ratios, r / t)
                k0, k1 = k_by_ratio[ratios[i0]], k_by_ratio[ratios[i1]]
                entries.append((t, r, 90.0, round(k0 + frac * (k1 - k0), 4)))
        return cls(mode='k_factor', entries=entries, material=material)

    @classmethod
    def aluminum_6061_t6(cls) -> BendTable:
        return cls._preset_k_table('Aluminum 6061-T6', {1.0: 0.38, 2.0: 0.42, 4.0: 0.46})

    @classmethod
    def mild_steel(cls) -> BendTable:
        return cls._preset_k_table('Mild Steel', {0.5: 0.33, 1.0: 0.38, 2.0: 0.44, 4.0: 0.48})

    @classmethod
    def stainless_304(cls) -> BendTable:
        return cls._preset_k_table('Stainless 304', {1.0: 0.40, 2.0: 0.45, 4.0: 0.49})


@dataclass(frozen=True)
class SheetJogResult:
    """Result of :func:`sheet_jog` (flat pattern + 2 bend lines + 3D builder)."""

    flat_pattern: FlatPattern
    base_width_mm: float
    base_length_mm: float
    thickness_mm: float
    jog_line_x_mm: float
    offset_height_mm: float
    step_rise_mm: float
    bend_radius_mm: float
    bend_angle_deg: float
    jog_position: str
    fix_projected_length: bool
    projected_width_mm: float
    flat_width_mm: float
    bend_allowance_mm: float
    web_length_mm: float

    def build_shape(self) -> Any:
        """Build the 3D watertight OpenCASCADE B-Rep solid via XZ prism."""
        from OCC.Core.BRepBuilderAPI import (
            BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeWire,
        )
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakePrism
        from OCC.Core.GC import GC_MakeArcOfCircle, GC_MakeSegment
        from OCC.Core.gp import gp_Pnt, gp_Vec

        t, r_in, r_out = self.thickness_mm, self.bend_radius_mm, self.bend_radius_mm + self.thickness_mm
        th = math.radians(self.bend_angle_deg)
        c, s, cm, sm = math.cos(th), math.sin(th), math.cos(0.5 * th), math.sin(0.5 * th)

        x1, c1z = self.jog_line_x_mm, t + r_in
        b1_0, t1_0 = (x1, 0.0), (x1, t)
        b1_m, t1_m = (x1 + r_out * sm, c1z - r_out * cm), (x1 + r_in * sm, c1z - r_in * cm)
        b1_1, t1_1 = (x1 + r_out * s, c1z - r_out * c), (x1 + r_in * s, c1z - r_in * c)

        wl = self.web_length_mm
        b2_0, t2_0 = (b1_1[0] + wl * c, b1_1[1] + wl * s), (t1_1[0] + wl * c, t1_1[1] + wl * s)
        c2x, c2z = b2_0[0] + r_in * s, b2_0[1] - r_in * c
        b2_m, t2_m = (c2x - r_in * sm, c2z + r_in * cm), (c2x - r_out * sm, c2z + r_out * cm)
        b2_1, t2_1 = (c2x, c2z + r_in), (c2x, c2z + r_out)
        b_end, t_end = (self.projected_width_mm, b2_1[1]), (self.projected_width_mm, t2_1[1])

        def p(xz: tuple[float, float]) -> gp_Pnt:
            return gp_Pnt(xz[0], 0.0, xz[1])

        wb = BRepBuilderAPI_MakeWire()
        wb.Add(BRepBuilderAPI_MakeEdge(GC_MakeSegment(p((0.0, 0.0)), p(b1_0)).Value()).Edge())
        wb.Add(BRepBuilderAPI_MakeEdge(GC_MakeArcOfCircle(p(b1_0), p(b1_m), p(b1_1)).Value()).Edge())
        if wl > 1e-6:
            wb.Add(BRepBuilderAPI_MakeEdge(GC_MakeSegment(p(b1_1), p(b2_0)).Value()).Edge())
        wb.Add(BRepBuilderAPI_MakeEdge(GC_MakeArcOfCircle(p(b2_0), p(b2_m), p(b2_1)).Value()).Edge())
        wb.Add(BRepBuilderAPI_MakeEdge(GC_MakeSegment(p(b2_1), p(b_end)).Value()).Edge())
        wb.Add(BRepBuilderAPI_MakeEdge(GC_MakeSegment(p(b_end), p(t_end)).Value()).Edge())
        wb.Add(BRepBuilderAPI_MakeEdge(GC_MakeSegment(p(t_end), p(t2_1)).Value()).Edge())
        wb.Add(BRepBuilderAPI_MakeEdge(GC_MakeArcOfCircle(p(t2_1), p(t2_m), p(t2_0)).Value()).Edge())
        if wl > 1e-6:
            wb.Add(BRepBuilderAPI_MakeEdge(GC_MakeSegment(p(t2_0), p(t1_1)).Value()).Edge())
        wb.Add(BRepBuilderAPI_MakeEdge(GC_MakeArcOfCircle(p(t1_1), p(t1_m), p(t1_0)).Value()).Edge())
        wb.Add(BRepBuilderAPI_MakeEdge(GC_MakeSegment(p(t1_0), p((0.0, t))).Value()).Edge())
        wb.Add(BRepBuilderAPI_MakeEdge(GC_MakeSegment(p((0.0, t)), p((0.0, 0.0))).Value()).Edge())

        face = BRepBuilderAPI_MakeFace(wb.Wire()).Face()
        return BRepPrimAPI_MakePrism(face, gp_Vec(0.0, self.base_length_mm, 0.0)).Shape()


def sheet_jog(
    base_width: Any,
    base_length: Any,
    thickness: Any,
    jog_line_x: Any,
    offset_height: Any,
    bend_radius: Any,
    bend_angle: Any,
    *,
    jog_position: str = 'outside_offset',
    fix_projected_length: bool = True,
    k_factor: float = 0.44,
    bend_table: BendTable | None = None,
) -> SheetJogResult:
    """Create a two-bend sheet-metal offset jog with exact flat-pattern math."""
    bw, bl = _req_len_mm(base_width, 'base_width'), _req_len_mm(base_length, 'base_length')
    t, jx = _req_len_mm(thickness, 'thickness'), _req_len_mm(jog_line_x, 'jog_line_x')
    oh, r = _req_len_mm(offset_height, 'offset_height'), _req_len_mm(bend_radius, 'bend_radius')
    ang = _req_ang_deg(bend_angle, 'bend_angle')

    if bw <= 0.0 or bl <= 0.0 or t <= 0.0 or r <= 0.0:
        raise ValueError('base_width, base_length, thickness, and bend_radius must be > 0.')
    if not (0.0 < ang <= 90.0):
        raise ValueError(f'bend_angle must be in (0, 90] degrees, got {ang}')
    pos_l = str(jog_position).lower()
    if pos_l not in VALID_JOG_POSITIONS:
        raise ValueError(f'jog_position must be one of {VALID_JOG_POSITIONS}, got {jog_position!r}')

    step_rise = (oh - t) if pos_l == 'outside_offset' else ((oh + t) if pos_l == 'inside_offset' else oh)
    th = math.radians(ang)
    r_mid = r + 0.5 * t
    min_rise = 2.0 * r_mid * (1.0 - math.cos(th))
    if step_rise + 1e-9 < min_rise:
        raise ValueError(f'Jog step rise ({step_rise:.3f} mm) must be >= {min_rise:.3f} mm.')

    web_len = max(0.0, (step_rise - min_rise) / math.sin(th))
    x_jog = 2.0 * r_mid * math.sin(th) + web_len * math.cos(th)
    if bend_table is not None:
        ba = bend_table.bend_allowance_mm(thickness, bend_radius, bend_angle)
        bd = bend_table.bend_deduction_mm(thickness, bend_radius, bend_angle)
    else:
        ba = compute_bend_allowance(ang, r, t, k_factor)
        bd = compute_bend_deduction(ang, r, t, k_factor)

    delta_jog = (2.0 * ba + web_len) - x_jog
    proj_w, flat_w = (bw, bw + delta_jog) if fix_projected_length else (bw - delta_jog, bw)
    if jx <= 0.0 or jx + x_jog >= proj_w:
        raise ValueError(f'jog_line_x ({jx:.3f}) + jog span ({x_jog:.3f}) must fit inside {proj_w:.3f} mm.')

    bl1_x, bl2_x = jx + 0.5 * ba, jx + ba + web_len + 0.5 * ba
    bend_lines = [
        BendLine((bl1_x, 0.0), (bl1_x, bl), ang, 'up', r, k_factor, ba, bd, 'jog_1'),
        BendLine((bl2_x, 0.0), (bl2_x, bl), ang, 'down', r, k_factor, ba, bd, 'jog_2'),
    ]
    flat = FlatPattern(
        outer_contour=[(0.0, 0.0), (flat_w, 0.0), (flat_w, bl), (0.0, bl)],
        bend_lines=bend_lines, thickness=t, width=flat_w, height=bl, area=flat_w * bl,
    )
    return SheetJogResult(
        flat_pattern=flat, base_width_mm=bw, base_length_mm=bl, thickness_mm=t,
        jog_line_x_mm=jx, offset_height_mm=oh, step_rise_mm=step_rise,
        bend_radius_mm=r, bend_angle_deg=ang, jog_position=pos_l,
        fix_projected_length=bool(fix_projected_length), projected_width_mm=proj_w,
        flat_width_mm=flat_w, bend_allowance_mm=ba, web_length_mm=web_len,
    )


@dataclass(frozen=True)
class FormingAnnotation:
    """2D flat-pattern punch-center and outline annotation for a forming tool."""

    tool_kind: str
    center_xy_mm: tuple[float, float]
    outline_xy_mm: tuple[tuple[float, float], ...]
    width_mm: float
    length_mm: float
    depth_mm: float
    die_radius_mm: float
    angle_deg: float


@dataclass(frozen=True)
class FormingToolResult:
    """Result of :func:`forming_tool` (flat pattern + punch annotation + 3D builder)."""

    flat_pattern: FlatPattern
    annotation: FormingAnnotation
    base_width_mm: float
    base_length_mm: float
    thickness_mm: float

    def build_shape(self) -> Any:
        """Build the 3D watertight OpenCASCADE B-Rep solid with forming feature."""
        from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
        from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

        bw, bl, t = self.base_width_mm, self.base_length_mm, self.thickness_mm
        ann = self.annotation
        cx, cy = ann.center_xy_mm
        w, ln, d = ann.width_mm, ann.length_mm, ann.depth_mm
        base = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), bw, bl, t).Shape()

        if ann.tool_kind == 'dimple':
            r_out, r_in = 0.5 * w, max(0.25 * w, 0.5 * w - t)
            boss = BRepPrimAPI_MakeCylinder(
                gp_Ax2(gp_Pnt(cx, cy, t - 0.1 * t), gp_Dir(0.0, 0.0, 1.0)), r_out, d + 0.1 * t,
            ).Shape()
            cavity = BRepPrimAPI_MakeCylinder(
                gp_Ax2(gp_Pnt(cx, cy, -0.5), gp_Dir(0.0, 0.0, 1.0)), r_in, d + 0.5,
            ).Shape()
            return BRepAlgoAPI_Cut(BRepAlgoAPI_Fuse(base, boss).Shape(), cavity).Shape()

        hood = BRepPrimAPI_MakeBox(gp_Pnt(cx - 0.5 * ln, cy - 0.5 * w, t - 0.1 * t), ln, w, d + 0.1 * t).Shape()
        pocket_w = max(0.3 * w, w - (t if ann.tool_kind == 'louver' else 1.5 * t))
        pocket_l = max(0.3 * ln, ln - 2.0 * t)
        cavity = BRepPrimAPI_MakeBox(
            gp_Pnt(cx - 0.5 * pocket_l, cy - 0.5 * pocket_w, -0.5), pocket_l, pocket_w, d + 0.5,
        ).Shape()
        return BRepAlgoAPI_Cut(BRepAlgoAPI_Fuse(base, hood).Shape(), cavity).Shape()


def _forming_outline(kind: str, cx: float, cy: float, w: float, ln: float, angle_deg: float) -> tuple[tuple[float, float], ...]:
    th = math.radians(angle_deg)
    c, s = math.cos(th), math.sin(th)
    if kind == 'dimple':
        r = 0.5 * w
        return tuple((cx + r * math.cos(2.0 * math.pi * i / 16.0), cy + r * math.sin(2.0 * math.pi * i / 16.0)) for i in range(16))
    hw, hl = 0.5 * w, 0.5 * ln
    return tuple((cx + c * x - s * y, cy + s * x + c * y) for x, y in ((-hl, -hw), (hl, -hw), (hl, hw), (-hl, hw)))


def forming_tool(
    base_width: Any,
    base_length: Any,
    thickness: Any,
    tool_kind: str,
    center: tuple[Any, Any],
    width: Any,
    depth: Any,
    die_radius: Any,
    *,
    length: Any | None = None,
    angle: Any | None = None,
) -> FormingToolResult:
    """Create a sheet-metal forming feature (``louver``, ``dimple``, or ``lance``)."""
    bw, bl = _req_len_mm(base_width, 'base_width'), _req_len_mm(base_length, 'base_length')
    t = _req_len_mm(thickness, 'thickness')
    kind_l = str(tool_kind).lower()
    if kind_l not in VALID_FORMING_KINDS:
        raise ValueError(f'tool_kind must be one of {VALID_FORMING_KINDS}, got {tool_kind!r}')
    cx, cy = _req_len_mm(center[0], 'center[0]'), _req_len_mm(center[1], 'center[1]')
    w, d, dr = _req_len_mm(width, 'width'), _req_len_mm(depth, 'depth'), _req_len_mm(die_radius, 'die_radius')
    ln = (w if kind_l == 'dimple' else 2.0 * w) if length is None else _req_len_mm(length, 'length')
    ang = 0.0 if angle is None else _req_ang_deg(angle, 'angle')

    if bw <= 0.0 or bl <= 0.0 or t <= 0.0 or w <= 0.0 or d <= 0.0 or dr < 0.0 or ln <= 0.0:
        raise ValueError('Forming tool dimensions must be positive (die_radius >= 0).')
    outline = _forming_outline(kind_l, cx, cy, w, ln, ang)
    xs, ys = [pt[0] for pt in outline], [pt[1] for pt in outline]
    if min(xs) <= 0.0 or max(xs) >= bw or min(ys) <= 0.0 or max(ys) >= bl:
        raise ValueError('Forming tool outline must lie strictly inside the base blank.')

    ann = FormingAnnotation(kind_l, (cx, cy), outline, w, ln, d, dr, ang)
    flat = FlatPattern(
        outer_contour=[(0.0, 0.0), (bw, 0.0), (bw, bl), (0.0, bl)],
        bend_lines=[], thickness=t, width=bw, height=bl, area=bw * bl,
    )
    return FormingToolResult(flat, ann, bw, bl, t)
