"""SketchText — closed glyph-outline profiles for ``sk.text``."""

from __future__ import annotations

import math
from typing import Optional

import pint

from kenforma.color import ColorRegistry, EntityType
from kenforma.sketch._base import SketchEntity
from kenforma.sketch._font_outlines import (
    AmbiguousFontError,
    UnknownFontError,
    layout_text,
    resolve_font,
)
from kenforma.units import degree, meter, radian


MSG_EMPTY = 'sk.text() refuses empty text.'
MSG_CONTROL = 'sk.text() refuses control characters in text.'
MSG_HEIGHT = 'sk.text(height=...) requires height > 0.'
MSG_FONT = 'sk.text(font=...) unknown font {font!r}.'
MSG_AMBIGUOUS = 'sk.text(font=...) ambiguous font {font!r}.'
MSG_ALONG = 'sk.text(along=...) requires a sketch curve.'
#: End points closer than this make a path closed (text wraps around it).
_CLOSE_TOL_M = 1e-12
MSG_ALONG_KIND = 'sk.text(along=...) cannot place text along {kind}.'


class SketchText(SketchEntity):
    """Sketch text whose glyph outlines are closed extrude/cut profiles.

    Construction text registers the entity but contributes no profiles.
    ``along`` a sketch curve places the baseline on that path.
    When ``along`` is set, ``at`` is an offset from the curve start
    (x along the path, y perpendicular), not a silent no-op.
    """

    def __init__(
        self,
        text: str,
        at_si: tuple[float, float],
        height_si: float,
        font: str,
        angle_rad: float,
        name: str,
        registry: ColorRegistry,
        units,
        along_name: Optional[str] = None,
        along_path: Optional[list] = None,
        construction: bool = False,
        font_id=None,
    ):
        super().__init__(name, registry, units)
        self._text = text
        self._at_x, self._at_y = float(at_si[0]), float(at_si[1])
        self._height_si = float(height_si)
        self._font = font
        self._font_id = font_id if font_id is not None else resolve_font(font)
        self._angle_rad = float(angle_rad)
        self._along_name = along_name
        self._along_path = list(along_path) if along_path else None
        self._construction = bool(construction)
        self._loops_si: list[list[tuple[float, float]]] = []
        if not self._construction:
            self._loops_si = _place_glyphs(
                text, self._at_x, self._at_y, self._height_si,
                font, self._angle_rad, self._along_path,
            )

    @property
    def entity_type(self) -> EntityType:
        return EntityType.CURVE

    @property
    def text(self) -> str:
        return self._text

    @property
    def font(self) -> str:
        return self._font

    @property
    def font_id(self):
        return self._font_id

    @property
    def construction(self) -> bool:
        return self._construction

    @property
    def height_si(self) -> float:
        return self._height_si

    @property
    def angle_rad(self) -> float:
        return self._angle_rad

    @property
    def at_si(self) -> tuple[float, float]:
        return (self._at_x, self._at_y)

    @property
    def along_name(self) -> Optional[str]:
        return self._along_name

    @property
    def profile_loops(self) -> list[list[tuple[float, float]]]:
        """Closed glyph contours in SI metres. Empty when construction."""
        return [list(loop) for loop in self._loops_si]

    def to_dict(self) -> dict:
        return {
            'type': 'text',
            'name': self.name,
            'text': self._text,
            'at_si': [self._at_x, self._at_y],
            'height_si': self._height_si,
            'font': self._font,
            'font_family': getattr(self._font_id, 'family', ''),
            'font_style': getattr(self._font_id, 'style', ''),
            'font_file_hash': getattr(self._font_id, 'file_hash', ''),
            'angle_rad': self._angle_rad,
            'along': self._along_name,
            'construction': self._construction,
            'loops_si': [list(loop) for loop in self._loops_si],
        }

    def __repr__(self) -> str:
        shown = self._text if len(self._text) <= 16 else self._text[:13] + '...'
        return f"SketchText('{self.name}', {shown!r})"


def parse_text_args(text, at, height, font, angle, along, construction):
    """Validate ``sk.text`` arguments. Returns a params dict or raises."""
    if not isinstance(text, str) or text == '':
        raise ValueError(MSG_EMPTY)
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in text):
        raise ValueError(MSG_CONTROL)
    at_si = _at_si(at)
    height_si = _height_si(height)
    if height_si <= 0.0:
        raise ValueError(MSG_HEIGHT)
    if not isinstance(font, str) or not font.strip():
        raise ValueError(MSG_FONT.format(font=font))
    try:
        font_id = resolve_font(font)
    except AmbiguousFontError:
        raise ValueError(MSG_AMBIGUOUS.format(font=font)) from None
    except UnknownFontError:
        raise ValueError(MSG_FONT.format(font=font)) from None
    angle_rad = _angle_rad(angle)
    if not isinstance(construction, bool):
        raise TypeError(
            'sk.text(construction=...) requires a bool, '
            f'got {type(construction).__name__}.'
        )
    return {
        'text': text,
        'at_si': at_si,
        'height_si': height_si,
        'font': font,
        'font_id': font_id,
        'angle_rad': angle_rad,
        'construction': construction,
        'along': along,
    }


def resolve_along(along, sketch):
    """Return ``(name, path_si)`` or raise the along refusals."""
    if along is None:
        return None, None
    entity = along
    if isinstance(along, str):
        entity = sketch.get_entity(along)
        if entity is None:
            raise ValueError(MSG_ALONG)
    from kenforma.sketch._entities_curve import SketchConstruction
    if isinstance(entity, SketchConstruction):
        entity = entity.underlying
    if not _is_curve(entity):
        raise ValueError(MSG_ALONG)
    path = _curve_path_si(entity)
    if path is None:
        kind = type(entity).__name__
        raise ValueError(MSG_ALONG_KIND.format(kind=kind))
    return getattr(entity, 'name', None), path


def _at_si(at) -> tuple[float, float]:
    if not isinstance(at, (tuple, list)) or len(at) != 2:
        raise TypeError(
            'sk.text(at=...) requires a (x, y) pair of length Quantities '
            '(e.g. at=(0 * mm, 0 * mm)).'
        )
    return (_length_si(at[0], 'at x'), _length_si(at[1], 'at y'))


def _height_si(height) -> float:
    return _length_si(height, 'height')


def _length_si(val, name: str) -> float:
    if not isinstance(val, pint.Quantity):
        raise TypeError(
            f'sk.text({name}=...) requires a length Quantity '
            f'(e.g. 5 * mm), got {type(val).__name__}.'
        )
    try:
        ok = val.check('[length]')
    except (pint.DimensionalityError, ValueError):
        ok = False
    if not ok:
        raise TypeError(
            f'sk.text({name}=...) requires a length Quantity '
            f'(e.g. 5 * mm), got {val.dimensionality}.'
        )
    return float(val.to(meter).magnitude)


def _angle_rad(angle) -> float:
    if isinstance(angle, pint.Quantity):
        try:
            return float(angle.to(radian).magnitude)
        except (pint.DimensionalityError, ValueError):
            return float(angle.to(degree).magnitude) * math.pi / 180.0
    return float(angle) * math.pi / 180.0


def _is_curve(entity) -> bool:
    from kenforma.sketch._entities_curve import (
        SketchCircle, SketchCurve, SketchEllipse, SketchPolyline,
    )
    from kenforma.sketch._entities_geom import SketchArc, SketchLine
    return isinstance(entity, (
        SketchLine, SketchArc, SketchCircle, SketchEllipse,
        SketchPolyline, SketchCurve,
    ))


def _curve_path_si(entity):
    from kenforma.sketch._entities_curve import (
        SketchCircle, SketchCurve, SketchEllipse, SketchPolyline,
    )
    from kenforma.sketch._entities_geom import SketchArc, SketchLine

    if isinstance(entity, SketchLine):
        return [
            (float(entity.start.x), float(entity.start.y)),
            (float(entity.end.x), float(entity.end.y)),
        ]
    if isinstance(entity, SketchPolyline):
        pts = [(float(x), float(y)) for x, y in entity.points_si]
        if len(pts) < 2:
            return None
        if getattr(entity, 'closed', False):
            return _closed(pts)
        return pts
    if isinstance(entity, SketchArc):
        poly = entity.to_polyline(64)
        return [(float(x), float(y)) for x, y in poly]
    if isinstance(entity, SketchCircle):
        poly = entity.to_polyline(128)
        return _closed([(float(x), float(y)) for x, y in poly])
    if isinstance(entity, SketchEllipse):
        return _closed(_ellipse_path(entity))
    if isinstance(entity, SketchCurve):
        if getattr(entity, '_form', None) == 'implicit':
            return None
        try:
            poly = entity.evaluate()
        except Exception:
            return None
        if poly is None or len(poly) < 2:
            return None
        return [(float(x), float(y)) for x, y in poly]
    return None


def _closed(pts):
    """Repeat the first point so a full curve's length includes its last span."""
    if pts and pts[0] != pts[-1]:
        pts = pts + [pts[0]]
    return pts


def _is_closed_path(path) -> bool:
    if len(path) < 3:
        return False
    (x0, y0), (x1, y1) = path[0], path[-1]
    return math.hypot(x1 - x0, y1 - y0) <= _CLOSE_TOL_M


def _ellipse_path(entity, n: int = 128):
    cx, cy = float(entity.center.x), float(entity.center.y)
    a, b = float(entity.semi_major), float(entity.semi_minor)
    ang = float(entity.angle_rad)
    ca, sa = math.cos(ang), math.sin(ang)
    pts = []
    for i in range(n):
        t = 2.0 * math.pi * i / n
        x, y = a * math.cos(t), b * math.sin(t)
        pts.append((cx + x * ca - y * sa, cy + x * sa + y * ca))
    return pts


def _place_glyphs(text, at_x, at_y, height_si, font, angle_rad, along_path):
    raw, advances = layout_text(text, font, height_si)
    if along_path:
        return _place_along(raw, advances, along_path, angle_rad, at_x, at_y)
    return [_rotate_translate(loop, at_x, at_y, angle_rad) for loop in raw]


def _rotate_translate(loop, tx, ty, angle):
    ca, sa = math.cos(angle), math.sin(angle)
    out = []
    for x, y in loop:
        out.append((tx + x * ca - y * sa, ty + x * sa + y * ca))
    return out


def _place_along(raw_loops, advances, path, extra_angle, at_x, at_y):
    """Move each glyph onto ``path``; ``raw_loops`` are baseline-at-origin.

    ``at`` is an offset from the path start: ``at_x`` along the tangent,
    ``at_y`` along the left-hand normal ``(-sin θ, cos θ)``.
    """
    samples, total = _arc_length(path)
    closed = _is_closed_path(path)
    if total <= 0.0 or not samples:
        ox, oy = path[0]
        return [_rotate_translate(loop, ox + at_x, oy + at_y, extra_angle)
                for loop in raw_loops]
    # raw_loops are already offset by the running pen-x. Split by
    # glyph using the same advance list: a loop belongs to the glyph
    # whose [pen, pen+adv) interval contains its mean x.
    pens = []
    s = 0.0
    for adv in advances:
        pens.append(s)
        s += adv
    placed = []
    for loop in raw_loops:
        mx = sum(p[0] for p in loop) / len(loop)
        glyph_i = 0
        for i, pen in enumerate(pens):
            if mx + 1e-15 >= pen:
                glyph_i = i
        s0 = pens[glyph_i] if glyph_i < len(pens) else 0.0
        x, y, tang = _point_tangent(samples, total, s0 + at_x, closed)
        nx, ny = -math.sin(tang), math.cos(tang)
        x += at_y * nx
        y += at_y * ny
        local = [(px - s0, py) for px, py in loop]
        placed.append(_rotate_translate(local, x, y, tang + extra_angle))
    return placed


def _arc_length(path):
    samples = [(path[0][0], path[0][1], 0.0)]
    acc = 0.0
    for i in range(1, len(path)):
        x0, y0 = path[i - 1]
        x1, y1 = path[i]
        acc += math.hypot(x1 - x0, y1 - y0)
        samples.append((x1, y1, acc))
    return samples, acc


def _end_span_tangent(samples, at_start: bool) -> float:
    """Tangent of the first (or last) span whose length is not zero.

    A duplicate end vertex makes ``atan2(0, 0) = 0``, which would send
    overflow along +X instead of the incoming tangent.
    """
    n = len(samples)
    if n < 2:
        return 0.0
    order = range(1, n) if at_start else range(n - 1, 0, -1)
    for i in order:
        x0, y0, _ = samples[i - 1]
        x1, y1, _ = samples[i]
        if x1 != x0 or y1 != y0:
            return math.atan2(y1 - y0, x1 - x0)
    x0, y0, _ = samples[0]
    x1, y1, _ = samples[-1]
    return math.atan2(y1 - y0, x1 - x0)


def _point_tangent(samples, total, s, closed=False):
    """Point and tangent angle at arc length ``s``.

    Past either end of an open path the baseline runs on along the end
    tangent, so long text keeps its spacing instead of stacking every
    remaining glyph on the end point. A closed path wraps around.
    Zero-length spans at either end are skipped so the tangent is the
    incoming (or outgoing) non-zero span.
    """
    if closed and total > 0.0:
        s = math.fmod(s, total)
        if s < 0.0:
            s += total
    if s <= 0.0:
        x0, y0, _ = samples[0]
        tang = _end_span_tangent(samples, at_start=True)
        return x0 + s * math.cos(tang), y0 + s * math.sin(tang), tang
    if s >= total:
        x1, y1, _ = samples[-1]
        tang = _end_span_tangent(samples, at_start=False)
        over = s - total
        return x1 + over * math.cos(tang), y1 + over * math.sin(tang), tang
    for i in range(1, len(samples)):
        x1, y1, s1 = samples[i]
        x0, y0, s0 = samples[i - 1]
        if s <= s1:
            span = s1 - s0
            t = 0.0 if span <= 0.0 else (s - s0) / span
            return (
                x0 + t * (x1 - x0),
                y0 + t * (y1 - y0),
                math.atan2(y1 - y0, x1 - x0),
            )
    x1, y1, _ = samples[-1]
    x0, y0, _ = samples[-2] if len(samples) > 1 else samples[-1]
    return x1, y1, math.atan2(y1 - y0, x1 - x0)
