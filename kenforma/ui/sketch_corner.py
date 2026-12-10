"""Sketch Fillet / Sketch Chamfer at a corner. No Qt."""

from __future__ import annotations

import ast
import math
import re
from dataclasses import dataclass

from kenforma.sketch import Sketch
from kenforma.sketch._corner import SketchCornerError
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_constraint import OverlayLine, OverlayPoint, _sitting_function
from kenforma.ui.sketch_construction import _ensure_geom_name
from kenforma.ui.sketch_draw import arc_polyline, can_author
from kenforma.ui.sketch_emit import (
    SourceEdit, _append_to_sketch, _angle_text,
    _ensure_angle_unit, _ensure_length_unit, _length_text, _parse,
    _part_name, reserved_sketch_names)
from kenforma.units import UnitSystem, meter, radian

DEFAULT_FILLET_M = 0.005
DEFAULT_CHAMFER_M = 0.003
DEFAULT_ANGLE_RAD = math.pi / 4.0
# Smallest chamfer a user can mean. The dialog spin still clamps at 0.0001°.
MIN_USEFUL_ANGLE_RAD = math.radians(0.1)
_POINT_TOL = 1e-9
KINDS = ('fillet', 'chamfer')
_ANGLE_RANGE_HINT = 'Enter an angle in that open range.'
_ANGLE_FLIP_HINT = 'Change the angle or Flip.'
_KERNEL_SIZE_HINT = 'Change the size or pick another corner.'
_LONG_MM = re.compile(r'(\d+\.\d{2,})\s*mm')
@dataclass(frozen=True)
class CornerPlan:
    """Radius (fillet) or chamfer distances / angle, SI metres and radians."""

    kind: str
    distance_m: float
    distance2_m: float | None = None
    angle_rad: float | None = None
    flip: bool = False

def file_length_unit(source: str) -> str:
    tree = _parse(source)
    return 'mm' if isinstance(tree, Refusal) else _ensure_length_unit(source, tree)[0]

def file_angle_unit(source: str) -> str:
    tree = _parse(source)
    return 'degree' if isinstance(tree, Refusal) else _ensure_angle_unit(source, tree)[0]

def resolve_corner(selected, pool=None):
    """Two overlay lines that meet, from a corner point or a pair."""
    selected, pool = tuple(selected or ()), tuple(pool or selected or ())
    lines = [item for item in selected if isinstance(item, OverlayLine)]
    points = [item for item in selected if isinstance(item, OverlayPoint)]
    if len(lines) >= 2:
        a, b = lines[0], lines[1]
        if a is b or getattr(a, 'key', None) == getattr(b, 'key', None) \
                or not _lines_meet(a, b):
            return Refusal(
                'Those lines do not meet or share an endpoint.',
                'Select a corner point or two lines that meet.')
        return (a, b)
    if len(points) == 1:
        partners = [item for item in pool
                    if isinstance(item, OverlayLine) and _shares_end(item, points[0])]
        if len(partners) == 2:
            return (partners[0], partners[1])
        return Refusal(
            'That point is not a corner of two lines.' if len(partners) < 2
            else 'That vertex meets more than two lines.',
            'Select the two walls, then Sketch Fillet or Sketch Chamfer.'
            if len(partners) > 2 else 'Select the vertex where two lines meet.')
    if len(lines) == 1:
        line = lines[0]
        partners = [
            item for item in pool
            if isinstance(item, OverlayLine) and item is not line
            and getattr(item, 'key', None) != getattr(line, 'key', None)
            and _lines_meet(line, item)]
        if len(partners) == 1:
            return (line, partners[0])
        if partners:
            return Refusal(
                'That line meets more than one line.',
                'Select the corner point or both walls.')
    return Refusal(
        'Select a corner point or two lines that meet.',
        'Click the vertex, or both walls, then Sketch Fillet or Sketch Chamfer.')


def prompt_for(kind: str, picked: int = 0) -> str:
    """Status-bar text while Fillet / Chamfer waits for a corner click."""
    label = 'Sketch Fillet' if kind == 'fillet' else 'Sketch Chamfer'
    if picked == 1:
        return f'{label}: click the second line. Esc cancels.'
    return f'{label}: click a vertex, or two lines that meet. Esc cancels.'


class CornerSession:
    """Pick a vertex or two meeting lines, then the caller opens the size dialog.

    Off by itself — the window creates one when Sketch Fillet / Chamfer
    is chosen with nothing (or nothing valid) selected. A vertex
    resolves immediately. A line waits for a second line. Two lines
    that do not meet are a refusal; the first line stays. ``ready``
    is the signal to open the existing size dialog.
    """

    def __init__(self, kind: str):
        if kind not in KINDS:
            raise ValueError(f'{kind!r} is not a sketch corner tool.')
        self.kind = kind
        self._picks: list = []

    @property
    def picks(self) -> tuple:
        return tuple(self._picks)

    @property
    def ready(self) -> bool:
        if not self._picks:
            return False
        if len(self._picks) == 1 and isinstance(self._picks[0], OverlayPoint):
            return True
        return len(self._picks) >= 2

    def wanted_types(self) -> tuple:
        """Entity types this still needs, for hit-test preference."""
        if self._picks and isinstance(self._picks[0], OverlayLine):
            return (OverlayLine,)
        return (OverlayPoint, OverlayLine)

    def pick(self, entity, pool=None):
        """Take one overlay entity, or say why not. Does not add a refusal."""
        pool = tuple(pool or ())
        if isinstance(entity, OverlayPoint):
            pair = resolve_corner((entity,), pool)
            if isinstance(pair, Refusal):
                return pair
            self._picks = [entity]
            return entity
        if isinstance(entity, OverlayLine):
            if self._picks and isinstance(self._picks[0], OverlayLine):
                first = self._picks[0]
                if first is entity or getattr(first, 'key', None) == getattr(
                        entity, 'key', None):
                    return Refusal(
                        'That entity is already selected.',
                        'Click a different line, or a vertex.')
                pair = resolve_corner((first, entity), pool or (first, entity))
                if isinstance(pair, Refusal):
                    return pair
                self._picks.append(entity)
                return entity
            self._picks = [entity]
            return entity
        return Refusal(
            'Click a vertex or a sketch line.',
            'Sketch Fillet and Sketch Chamfer take a corner.')

    @property
    def pending(self) -> bool:
        """True when a line is waiting for its partner and Esc should drop it only."""
        return bool(self._picks) and not self.ready

    def cancel(self) -> bool:
        """Drop the picks so far. True when there were any."""
        if not self._picks:
            return False
        self._picks.clear()
        return True


def preview_polylines(line_a, line_b, plan: CornerPlan):
    """UV polylines of a live fillet or chamfer, or a :class:`Refusal`."""
    parts = preview_parts(line_a, line_b, plan)
    if isinstance(parts, Refusal):
        return parts
    return parts[0]


def preview_parts(line_a, line_b, plan: CornerPlan):
    """Kept UV chains, cut spans, D1 UV, and the second mark, or a Refusal."""
    sketch = _preview_sketch(line_a, line_b, plan)
    if isinstance(sketch, Refusal):
        return sketch
    hidden = {id(item.underlying) for item in sketch._constructions.values()}
    kept = _kept_chains(sketch, hidden)
    vertex = _shared_vertex_uv(line_a, line_b)
    cuts = ()
    if vertex is not None:
        cuts = tuple(
            span for span in (
                _cut_on_wall(line_a, vertex, sketch, hidden),
                _cut_on_wall(line_b, vertex, sketch, hidden),
            ) if span is not None)
    d1 = _anchor_from_cuts(line_a, line_b, plan, cuts, first=True)
    d2 = _anchor_from_cuts(line_a, line_b, plan, cuts, first=False)
    mark = _second_mark(plan)
    second = None if d2 is None or mark is None else (d2, mark)
    return kept, cuts, d1, second


def preview_d1_anchor(line_a, line_b, plan: CornerPlan):
    """UV midpoint of the D1 leg on the D1 wall, or None for fillet / Equal."""
    if not _shows_d1(plan):
        return None
    parts = preview_parts(line_a, line_b, plan)
    if isinstance(parts, Refusal):
        return None
    return parts[2]


def preview_d2_anchor(line_a, line_b, plan: CornerPlan):
    """UV midpoint of the second-leg mark, or None for fillet / Equal."""
    if not _shows_d1(plan):
        return None
    parts = preview_parts(line_a, line_b, plan)
    if isinstance(parts, Refusal):
        return None
    second = parts[3]
    return None if second is None else second[0]


def _shows_d1(plan: CornerPlan) -> bool:
    return (
        getattr(plan, 'kind', '') == 'chamfer'
        and (plan.distance2_m is not None or plan.angle_rad is not None))


def _second_mark(plan: CornerPlan):
    if getattr(plan, 'kind', '') != 'chamfer':
        return None
    if plan.distance2_m is not None:
        return 'D2'
    if plan.angle_rad is not None:
        return '∠'
    return None


def _preview_walls(line_a, line_b):
    if not isinstance(line_a, OverlayLine) or not isinstance(line_b, OverlayLine):
        return resolve_corner(())
    if None in (line_a.start_uv, line_a.end_uv, line_b.start_uv, line_b.end_uv):
        return Refusal(
            'Those lines have no position this can fillet yet.',
            'Run again (F5) so the overlay has live coordinates.')
    sketch = Sketch(name='corner_preview', units=UnitSystem('mm', 'degree'))
    used, handles = set(), []
    for entity in (line_a, line_b):
        start = sketch.point(
            float(entity.start_uv[0]) * meter, float(entity.start_uv[1]) * meter)
        end = sketch.point(
            float(entity.end_uv[0]) * meter, float(entity.end_uv[1]) * meter)
        handles.append(sketch.line(start, end, name=_wall_name(entity, used)))
    return sketch, handles


def _preview_sketch(line_a, line_b, plan: CornerPlan):
    checked = _check_plan(plan)
    if isinstance(checked, Refusal):
        return checked
    built = _preview_walls(line_a, line_b)
    if isinstance(built, Refusal):
        return built
    sketch, handles = built
    try:
        _apply(sketch, handles[0], handles[1], plan)
    except (SketchCornerError, TypeError, ValueError) as exc:
        if (isinstance(exc, SketchCornerError) and plan.angle_rad is not None
                and exc.code in ('misses', 'too_large')):
            mapped = _angle_mode_corner_refusal(line_a, line_b, plan)
            if mapped is not None:
                return mapped
        return Refusal(_kernel_size_message(exc, plan), _KERNEL_SIZE_HINT)
    return sketch


def _kept_chains(sketch, hidden):
    chains = [
        ((float(ln.start.x), float(ln.start.y)), (float(ln.end.x), float(ln.end.y)))
        for ln in sketch._lines.values() if id(ln) not in hidden]
    for arc in sketch._arcs.values():
        if id(arc) in hidden:
            continue
        samples = arc_polyline(
            (float(arc.center.x), float(arc.center.y)),
            float(arc.radius), float(arc.start_angle), float(arc.sweep_angle))
        if samples:
            chains.append(tuple(samples))
    return tuple(chains)


def _shared_vertex_uv(line_a, line_b):
    ends_a, ends_b = _ends(line_a), _ends(line_b)
    if not ends_a or not ends_b:
        return None
    for left in ends_a:
        for right in ends_b:
            if _near(left, right):
                return left
    return None


def _cut_on_wall(wall, vertex, sketch, hidden):
    """Shared vertex → kept-line endpoint on ``wall``, or None."""
    original = _ends(wall)
    if original is None:
        return None
    far = original[1] if _near(original[0], vertex) else original[0]
    if _near(far, vertex):
        return None
    for ln in sketch._lines.values():
        if id(ln) in hidden:
            continue
        start = (float(ln.start.x), float(ln.start.y))
        end = (float(ln.end.x), float(ln.end.y))
        if _near(start, far) and not _near(end, vertex):
            return (vertex, end)
        if _near(end, far) and not _near(start, vertex):
            return (vertex, start)
    return None


def _point_on_wall(point, start, end) -> bool:
    ax, ay = start
    bx, by = end
    px, py = point
    abx, aby = bx - ax, by - ay
    length = abx * abx + aby * aby
    if length <= 0.0:
        return _near(point, start)
    t = ((px - ax) * abx + (py - ay) * aby) / length
    if t < -_POINT_TOL or t > 1.0 + _POINT_TOL:
        return False
    return math.hypot(px - (ax + t * abx), py - (ay + t * aby)) <= _POINT_TOL


def _anchor_from_cuts(line_a, line_b, plan, cuts, *, first: bool):
    if not _shows_d1(plan) or not cuts:
        return None
    d1_wall = line_b if plan.flip else line_a
    wall = d1_wall if first else (line_a if d1_wall is line_b else line_b)
    vertex = _shared_vertex_uv(line_a, line_b)
    original = _ends(wall)
    if vertex is None or original is None:
        return None
    far = original[1] if _near(original[0], vertex) else original[0]
    for start, end in cuts:
        if _near(start, vertex) and _point_on_wall(end, vertex, far):
            return ((start[0] + end[0]) * 0.5, (start[1] + end[1]) * 0.5)
    return None

def commit_corner(source: str, placed, selected, plan: CornerPlan, pool=None):
    """Write ``sk.fillet`` / ``sk.chamfer`` into the sitting sketch."""
    pair = resolve_corner(selected, pool)
    if isinstance(pair, Refusal):
        return pair
    if not can_author(placed):
        name = getattr(placed, 'identifier', 'that face') if placed else 'nothing'
        return Refusal(
            f'{name} is not a planar face or reference plane a sketch can sit on.',
            'Sit the sketch on XY, XZ, YZ, an offset of those, or a '
            'named planar face, then fillet or chamfer.')
    preview = preview_polylines(pair[0], pair[1], plan)
    if isinstance(preview, Refusal):
        return preview
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    part = _part_name(tree)
    if part is None:
        return Refusal(
            'This file has no Part to fillet or chamfer in.',
            'Open the part file — the one with part = Part(...) — and fillet there.')
    target = _sitting_function(tree, part, placed)
    if target is None:
        return Refusal(
            'This plane has no sketch to fillet or chamfer in.', 'Draw on the overlay first.')
    text, used, names = source, reserved_sketch_names(source, target), []
    vanished = Refusal(
        'The sketch disappeared while the corner was written.',
        'Run again (F5) and fillet once more.')
    for entity in pair:
        lineno = int(getattr(entity, 'lineno', 0) or 0)
        name, text, target, used = _ensure_geom_name(text, target, entity, used)
        if isinstance(name, Refusal):
            return name
        if _stamp_name_is_free(text, target, name, entity):
            text = _explicit_name(text, lineno, name)
        names.append(name)
        tree = ast.parse(text)
        target = _sitting_function(tree, part, placed)
        if target is None:                                     # pragma: no cover
            return vanished
        used = reserved_sketch_names(text, target)
    _unit, text, tree = _ensure_length_unit(text, tree)
    if plan.kind == 'chamfer' and plan.angle_rad is not None:
        _angle, text, tree = _ensure_angle_unit(text, tree)
    target = _sitting_function(tree, part, placed)
    if target is None:                                         # pragma: no cover
        return vanished
    text, call_line = _append_to_sketch(
        text, target, [_call_text(names[0], names[1], plan, text)])
    return SourceEdit(
        text=text, call_line=call_line, summary=_summary(names, plan, text), base=source)

def _positive(value, noun, hint):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return Refusal(noun, hint)
    return number if math.isfinite(number) and number > 0.0 else Refusal(noun, hint)


def _format_user_angle_deg(deg: float) -> str:
    """Dialog-style angle: ``90°``, ``81.4°``, trimmed decimals."""
    text = f'{float(deg):.1f}'.rstrip('0').rstrip('.')
    if text in ('-0', ''):
        text = '0'
    return f'{text}°'


def _format_user_mm(metres: float) -> str:
    """Sensible millimetre text: ``25 mm``, ``20 mm``, one decimal at most."""
    mm = float(metres) * 1000.0
    text = f'{mm:.1f}'.rstrip('0').rstrip('.')
    if text in ('-0', ''):
        text = '0'
    return f'{text} mm'


_MM_EPS = 1e-6
_MM_DECIMALS = 6
_TINY_MAX_MM = 'less than 0.000001 mm'
_TOO_LARGE_SENTENCE = re.compile(
    r"^Line (?P<name>'[^']*'|\"[^\"]*\") cannot take a "
    r".+ (?P<noun>fillet|chamfer); the longest (?P=noun) on "
    r"(?P=name) is .+\.$"
)


def _strip_mm_number(text: str) -> str:
    text = text.rstrip('0').rstrip('.')
    if text in ('-0', ''):
        text = '0'
    return text


def _echo_mm(mm: float, decimals: int) -> str:
    return _strip_mm_number(f'{float(mm):.{decimals}f}')


def _snap_mm(mm: float) -> float:
    """Nearest 0..6-decimal value within ``_MM_EPS``, else ``mm``."""
    value = float(mm)
    for decimals in range(0, _MM_DECIMALS + 1):
        candidate = round(value, decimals)
        if abs(value - candidate) < _MM_EPS:
            return candidate
    return value


def _truncate_mm(mm: float, decimals: int) -> str:
    """Truncate toward zero after snapping float noise. Never a step high."""
    snapped = _snap_mm(mm)
    scale = 10.0 ** decimals
    truncated = math.floor(snapped * scale) / scale
    if truncated > snapped + 1e-15:
        truncated = math.floor(snapped * scale - 1e-9) / scale
    return _strip_mm_number(f'{truncated:.{decimals}f}')


def _echo_faithful(mm: float, decimals: int) -> bool:
    shown = float(f'{float(mm):.{decimals}f}')
    return abs(shown - float(mm)) < _MM_EPS


def _pair_user_mm(requested_m: float, max_m: float) -> tuple[str, str]:
    """Echo the request; truncate the snapped limit at the same precision.

    A request within ``_MM_EPS`` mm of the limit is the same pair.
    A positive max below ``_MM_EPS`` mm is ``less than 0.000001 mm``.
    """
    req_mm = float(requested_m) * 1000.0
    lim_mm = float(max_m) * 1000.0
    if 0.0 < lim_mm < _MM_EPS:
        lim_label = _TINY_MAX_MM
        for decimals in range(1, _MM_DECIMALS + 1):
            if _echo_faithful(req_mm, decimals):
                return f'{_echo_mm(req_mm, decimals)} mm', lim_label
        return f'{_echo_mm(req_mm, _MM_DECIMALS)} mm', lim_label
    if abs(req_mm - lim_mm) < _MM_EPS:
        shown = _echo_mm(_snap_mm(lim_mm), 1)
        if shown == '0' and lim_mm > 0.0:
            return _TINY_MAX_MM, _TINY_MAX_MM
        label = f'{shown} mm'
        return label, label
    chosen = None
    for decimals in range(1, _MM_DECIMALS + 1):
        if not _echo_faithful(req_mm, decimals):
            continue
        req = _echo_mm(req_mm, decimals)
        lim = _truncate_mm(lim_mm, decimals)
        if lim == '0' and lim_mm > 0.0:
            continue
        if req != lim:
            chosen = (req, lim)
            break
    if chosen is None:
        chosen = (
            _echo_mm(req_mm, _MM_DECIMALS),
            _truncate_mm(lim_mm, _MM_DECIMALS),
        )
        if chosen[0] == chosen[1]:
            shown = _echo_mm(_snap_mm(lim_mm), 1)
            label = f'{shown} mm'
            return label, label
    return f'{chosen[0]} mm', f'{chosen[1]} mm'


def _too_large_user_text(exc: SketchCornerError, typed_m=None) -> str:
    req, lim = _pair_user_mm(exc.requested_m, exc.max_m)
    match = _TOO_LARGE_SENTENCE.match(str(exc))
    if match is None:
        return _round_mm_in_text(str(exc))
    name, noun = match.group('name'), match.group('noun')
    derived = (
        typed_m is not None
        and abs(float(exc.requested_m) - float(typed_m)) >= _MM_EPS * 1e-3
    )
    if derived:
        return (
            f'Line {name} cannot take the {req} this {noun} needs; '
            f'the longest {noun} on {name} is {lim}.'
        )
    return (
        f'Line {name} cannot take a {req} {noun}; '
        f'the longest {noun} on {name} is {lim}.'
    )


def _kernel_size_message(exc, plan=None) -> str:
    if (isinstance(exc, SketchCornerError) and exc.code == 'too_large'
            and getattr(exc, 'requested_m', None) is not None
            and getattr(exc, 'max_m', None) is not None):
        typed = getattr(plan, 'distance_m', None)
        return _too_large_user_text(exc, typed)
    return _round_mm_in_text(str(exc))


def _round_mm_in_text(text: str) -> str:
    """Nearest 0.1 mm when ``too_large`` has no metres.

    Bare kernel figures can collapse to the same tenth (20.0001 and
    19.987654 both become ``20 mm``). Structured fields avoid that.
    """
    def _one(match):
        return _format_user_mm(float(match.group(1)) / 1000.0)
    return _LONG_MM.sub(_one, text)


def _floor_tenth_deg(deg: float) -> float:
    return math.floor(float(deg) * 10.0 + 1e-9) / 10.0


def _chamfer_angle_builds(line_a, line_b, distance_m, angle_rad, flip) -> bool:
    built = _preview_walls(line_a, line_b)
    if isinstance(built, Refusal):
        return False
    sketch, handles = built
    plan = CornerPlan(
        kind='chamfer', distance_m=float(distance_m),
        angle_rad=float(angle_rad), flip=bool(flip))
    try:
        _apply(sketch, handles[0], handles[1], plan)
    except (SketchCornerError, TypeError, ValueError):
        return False
    return True


def _usable_angle_span_deg(line_a, line_b, distance_m, flip):
    """Inclusive display span ``(lo, hi)`` in degrees, or None."""
    lo = math.degrees(MIN_USEFUL_ANGLE_RAD)
    if not _chamfer_angle_builds(line_a, line_b, distance_m, math.radians(lo), flip):
        return None
    low, high, best = lo, 180.0, lo
    for _ in range(48):
        mid = (low + high) * 0.5
        if _chamfer_angle_builds(
                line_a, line_b, distance_m, math.radians(mid), flip):
            best = mid
            low = mid
        else:
            high = mid
    hi = _floor_tenth_deg(best)
    while hi >= lo and not _chamfer_angle_builds(
            line_a, line_b, distance_m, math.radians(hi), flip):
        hi = _floor_tenth_deg(hi - 0.1)
    if hi < lo:
        return None
    return lo, hi


def _chamfer_angle_range_refusal():
    lo = _format_user_angle_deg(math.degrees(MIN_USEFUL_ANGLE_RAD))
    return Refusal(
        f'Chamfer angle must be at least {lo} and less than 180°.',
        _ANGLE_RANGE_HINT)


def _angle_mode_corner_refusal(line_a, line_b, plan: CornerPlan):
    span = _usable_angle_span_deg(
        line_a, line_b, plan.distance_m, plan.flip)
    if span is None:
        return None
    lo, hi = span
    message = (
        'At this corner the chamfer angle must be between '
        f'{_format_user_angle_deg(lo)} and {_format_user_angle_deg(hi)}.')
    flip_ok = _chamfer_angle_builds(
        line_a, line_b, plan.distance_m, plan.angle_rad, not plan.flip)
    return Refusal(message, _ANGLE_FLIP_HINT if flip_ok else '')


def _check_plan(plan: CornerPlan):
    if getattr(plan, 'kind', '') not in KINDS:
        return Refusal(
            'Sketch Fillet and Sketch Chamfer are the two corner tools.',
            'Use Sketch Fillet or Sketch Chamfer.')
    size = _positive(
        plan.distance_m,
        'Fillet radius and chamfer distance must be a positive finite length.',
        'Enter a size greater than zero.')
    if isinstance(size, Refusal):
        return size
    if plan.distance2_m is not None and plan.angle_rad is not None:
        return Refusal(
            'Sketch chamfer takes a second distance or an angle, not both.',
            'Pick one chamfer mode.')
    if plan.distance2_m is not None:
        return _positive(
            plan.distance2_m,
            'The second chamfer distance must be a positive finite length.',
            'Enter a size greater than zero.')
    if plan.angle_rad is not None:
        try:
            angle = float(plan.angle_rad)
        except (TypeError, ValueError):
            angle = float('nan')
        if (not math.isfinite(angle)
                or not (MIN_USEFUL_ANGLE_RAD <= angle < math.pi)):
            return _chamfer_angle_range_refusal()
    return None

def _same_live_wall(live_line, entity) -> bool:
    """True when the live line is the overlay wall, by ends or UV."""
    live_ends = {
        getattr(getattr(live_line, 'start', None), 'name', ''),
        getattr(getattr(live_line, 'end', None), 'name', ''),
    } - {'', None}
    file_ends = {
        getattr(entity, 'start_name', ''),
        getattr(entity, 'end_name', ''),
    } - {'', None}
    if live_ends and file_ends and live_ends == file_ends:
        return True
    live_uv = (
        _xy_of_point(getattr(live_line, 'start', None)),
        _xy_of_point(getattr(live_line, 'end', None)),
    )
    file_uv = _ends(entity)
    if None in live_uv or file_uv is None:
        return False
    return (
        {_near(live_uv[0], file_uv[0]), _near(live_uv[1], file_uv[1])} == {True}
        or {_near(live_uv[0], file_uv[1]), _near(live_uv[1], file_uv[0])} == {True}
    )


def _xy_of_point(point):
    if point is None:
        return None
    try:
        return (float(point.x), float(point.y))
    except (TypeError, ValueError, AttributeError):
        return None


def _stamp_name_is_free(source: str, func_node, name: str, entity) -> bool:
    """True when a dry-run ``name=`` stamp lands on this wall.

    Execute the stamped source and require ``sketch._lines[name]`` to
    be this overlay wall. A name another line owns, or a stamp that
    fails to parse, is not free. That is what makes a too-large
    fillet name the selected wall rather than a drifted kernel id.
    """
    if not name:
        return False
    lineno = int(getattr(entity, 'lineno', 0) or 0)
    preview = _explicit_name(source, lineno, name)
    try:
        from kenforma.units import execute_kenforma_source
        ns = execute_kenforma_source(preview)
        sketch = ns[getattr(func_node, 'name', '')]()
    except Exception:
        return False
    live = (getattr(sketch, '_lines', {}) or {}).get(name)
    return live is not None and _same_live_wall(live, entity)


def _explicit_name(source: str, lineno: int, name: str) -> str:
    lines = source.splitlines()
    if not (1 <= lineno <= len(lines)) or f'name={name!r}' in lines[lineno - 1]:
        return source
    original = lines[lineno - 1]
    idx = original.rfind(')')
    if idx < 0:
        return source
    inner = original[:idx].rstrip()
    sep = '' if inner.endswith('(') else ', '
    lines[lineno - 1] = f'{inner}{sep}name={name!r}){original[idx + 1:]}'
    return '\n'.join(lines) + ('\n' if source.endswith('\n') else '')

def _wall_name(entity, used) -> str:
    name = str(getattr(entity, 'name', '') or getattr(entity, 'write_name', '') or '')
    if not name:
        name = f'{getattr(entity, "start_name", "")}-{getattr(entity, "end_name", "")}'
    if not name or name == '-' or name in used:
        name = next(f'Wall{n}' for n in range(1, 99) if f'Wall{n}' not in used)
    used.add(name)
    return name

def _ends(line):
    if line.start_uv is None or line.end_uv is None:
        return None
    return ((float(line.start_uv[0]), float(line.start_uv[1])),
            (float(line.end_uv[0]), float(line.end_uv[1])))
def _near(a, b) -> bool:
    return math.hypot(a[0] - b[0], a[1] - b[1]) <= _POINT_TOL
def _lines_meet(first, second) -> bool:
    names_a = {first.start_name, first.end_name} - {'', None}
    names_b = {second.start_name, second.end_name} - {'', None}
    if names_a & names_b:
        return True
    ends_a, ends_b = _ends(first), _ends(second)
    return bool(ends_a and ends_b and any(
        _near(left, right) for left in ends_a for right in ends_b))

def _shares_end(line, point) -> bool:
    names = {line.start_name, line.end_name} - {'', None}
    if point.name in names or (getattr(point, 'write_name', '') or '') in names:
        return True
    ends, uv = _ends(line), point.uv
    if ends is None or uv is None:
        return False
    vertex = (float(uv[0]), float(uv[1]))
    return _near(ends[0], vertex) or _near(ends[1], vertex)

def _ordered_walls(first, second, plan: CornerPlan):
    if plan.flip:
        return second, first
    return first, second


def _apply(sketch, first, second, plan: CornerPlan):
    first, second = _ordered_walls(first, second, plan)
    size = float(plan.distance_m) * meter
    if plan.kind == 'fillet':
        return sketch.fillet(first, second, size)
    if plan.angle_rad is not None:
        return sketch.chamfer(first, second, size, angle=float(plan.angle_rad) * radian)
    if plan.distance2_m is not None:
        return sketch.chamfer(
            first, second, size, distance2=float(plan.distance2_m) * meter)
    return sketch.chamfer(first, second, size)

def _parts(plan: CornerPlan, source: str):
    unit = file_length_unit(source)
    size = _length_text(float(plan.distance_m), unit)
    if plan.angle_rad is not None:
        return size, f', angle={_angle_text(float(plan.angle_rad), file_angle_unit(source))}'
    if plan.distance2_m is not None:
        return size, f', distance2={_length_text(float(plan.distance2_m), unit)}'
    return size, ''

def _call_text(name_a, name_b, plan: CornerPlan, source: str) -> str:
    name_a, name_b = _ordered_walls(name_a, name_b, plan)
    size, extra = _parts(plan, source)
    verb = 'fillet' if plan.kind == 'fillet' else 'chamfer'
    return f'sk.{verb}({name_a}, {name_b}, {size}{extra})'
def _summary(names, plan: CornerPlan, source: str) -> str:
    size, extra = _parts(plan, source)
    pair = f'{names[0]} / {names[1]}'
    if plan.kind == 'fillet':
        return f'Fillet {pair} radius {size}.'
    if 'angle=' in extra:
        return f'Chamfer {pair} {size} at {extra.split("=", 1)[1]}.'
    if 'distance2=' in extra:
        return f'Chamfer {pair} {size} × {extra.split("=", 1)[1]}.'
    return f'Chamfer {pair} {size}.'
