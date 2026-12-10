"""
kenforma.ui.sketch_constraint
=============================
Write sketch constraints from entities selected on the overlay.

No Qt. The viewport is an editor for the file, never a second model:
a click that names an overlay entity ends as ``sk.constrain(...)``
inside the sitting ``@part.sketch(...)``. Nothing is held in memory
for the file to catch up with. The kernel already has residuals
(#532 / #535 / #541 / #551 / #555) and already unwraps construction
through ``_geom`` — this module does not add a solver and does not
re-unwrap.

What a selection can write
--------------------------
One line → ``sk.horizontal`` / ``sk.vertical``. Two lines → those
plus ``sk.equal`` (equal-length), ``sk.parallel``,
``sk.perpendicular``, ``sk.collinear`` (call order is selection
order). Two lines or two circles/arcs write ``sk.equal``
(equal-length or equal-radius; never mixed). One or more
points → ``sk.fixed_point`` (Fix; one
statement per point, one write). A selected line writes Fix on
both named ends; a circle or arc writes Fix on the named
centre (reuse, never ``arc.center``). Two points → ``sk.coincident`` /
``sk.distance`` (the current span, written in the file's unit).
The sketch origin is a selectable point; coincident with it writes
``sk.coincident(<pt>, sk.origin)``. The origin cannot be Fixed.
A point and a line → ``sk.midpoint``. Two points and a line →
those plus ``sk.symmetric(..., about=line)``. Two circles or arcs
→ ``sk.equal`` (equal-radius) or ``sk.concentric``. One line
and one circle or arc →
``sk.tangent`` (either pick order; the write is line then
circle). Line–line tangent is not a residual and is refused.
Circle–circle tangent is refused in this slice (internal
tangency waits on a Kernel residual).

An overlay-authored ``sk.line(A, B)`` / ``sk.circle(C, r)`` /
``sk.arc(...)`` has no name in the file. The write binds one
(``L1 = sk.line(A, B)``, ``C1 = sk.circle(...)``) so the
constrain call can name it. A name the author already bound is
kept.

What it refuses
---------------
The same plane rules as :mod:`kenforma.ui.sketch_emit`: a cylinder
never sits, so it never constrains. Source that does not parse, a
file with no ``Part``, a sitting plane with no geometry, a kind
that the current selection cannot write — each names the fix, and
nothing is written when one fires.

Esc never reaches here: the session drops the picks first.
"""

from __future__ import annotations

import ast
import math
from dataclasses import dataclass, replace
from typing import Optional, Sequence

from kenforma.geometry.sketch_frame import SUPPORTED_SKETCH_PLANES
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_draw import (
    can_author, face_handle, plane_name, plane_offset_si,
)
from kenforma.ui.sketch_emit import (
    SourceEdit,
    _append_to_sketch,
    _auto_names_in,
    _ensure_length_unit,
    _last_matching_context_sketch,
    _last_matching_face_sketch,
    _last_matching_sketch,
    _join,
    _length_text,
    _next_point_names,
    _parse,
    _part_name,
    _variable_for_auto_name,
    reserved_sketch_names,
)

#: The kinds this slice writes. Keys a menu dispatches on.
KIND_HORIZONTAL = 'horizontal'
KIND_VERTICAL = 'vertical'
KIND_EQUAL = 'equal'
KIND_PARALLEL = 'parallel'
KIND_PERPENDICULAR = 'perpendicular'
KIND_MIDPOINT = 'midpoint'
KIND_COINCIDENT = 'coincident'
KIND_CONCENTRIC = 'concentric'
KIND_TANGENT = 'tangent'
KIND_SYMMETRIC = 'symmetric'
KIND_DISTANCE = 'distance'
KIND_COLLINEAR = 'collinear'
KIND_FIX = 'fix'

CONSTRAINT_KINDS = (
    KIND_HORIZONTAL, KIND_VERTICAL, KIND_EQUAL,
    KIND_PARALLEL, KIND_PERPENDICULAR,
    KIND_MIDPOINT, KIND_COINCIDENT, KIND_CONCENTRIC,
    KIND_TANGENT, KIND_SYMMETRIC, KIND_DISTANCE,
    KIND_COLLINEAR, KIND_FIX,
)

#: One selected line is enough.
ONE_LINE = frozenset({KIND_HORIZONTAL, KIND_VERTICAL})

#: Two selected lines. Call order is selection order.
TWO_LINES = frozenset({
    KIND_EQUAL, KIND_PARALLEL, KIND_PERPENDICULAR, KIND_COLLINEAR,
})

#: Two selected points.
TWO_POINTS = frozenset({KIND_COINCIDENT, KIND_DISTANCE})

#: Two selected circles or arcs.
TWO_CIRCLES = frozenset({KIND_CONCENTRIC})

#: Preselection of 2+ same-kind entities writes a star of relations
#: on the first pick. Click path stays pairwise (ready at 2).
_MULTI_STAR = frozenset({
    KIND_EQUAL, KIND_PARALLEL, KIND_COLLINEAR,
    KIND_COINCIDENT, KIND_CONCENTRIC,
})

#: How close a click must land to a line, in SI metres. Three
#: millimetres — tight enough that two nearby rectangle sides stay
#: distinct, loose enough that a click on the stroke hits.
HIT_M = 0.003

#: SI metres per named length unit. Overlay-authored points are
#: ``x * inch`` / ``x * mm``; a bare number is not a length.
_M_PER_UNIT = {
    'um':   1e-6,
    'm':    1.0,
    'meter': 1.0,
    'cm':   0.01,
    'mm':   0.001,
    'inch': 0.0254,
    'in':   0.0254,
}

#: SI radians per named angle unit. Overlay-authored arcs write
#: ``degree`` (or ``radian``); hit-test needs the sweep in radians.
_RAD_PER_UNIT = {
    'degree': math.pi / 180.0,
    'deg':    math.pi / 180.0,
    'radian': 1.0,
    'rad':    1.0,
}


@dataclass(frozen=True)
class OverlayLine:
    """A line the overlay can select, as the file names it.

    ``name`` is the assignment (``L1 = sk.line(...)``) or the
    ``name=`` keyword, or ``''`` when the call is bare. ``start_name``
    / ``end_name`` are the point arguments. ``start_uv`` / ``end_uv``
    are SI metres when the point literals parse; ``None`` when they
    are a named constant the file has not evaluated here.
    """

    name:       str
    start_name: str
    end_name:   str
    start_uv:   Optional[tuple] = None
    end_uv:     Optional[tuple] = None
    lineno:     int = 0
    construction_name: str = ''
    kernel_name: str = ''

    @property
    def write_name(self) -> str:
        """The name a constrain call should use.

        A construction wrapper is a line the kernel unwraps; if that
        is what was selected, write that name and let ``_geom`` work.
        The bound variable, never the kernel display name.
        """
        return self.construction_name or self.name

    @property
    def key(self) -> str:
        """Stable identity across a re-parse of the same call."""
        if self.write_name:
            return self.write_name
        if self.start_name and self.end_name:
            return f'{self.start_name}-{self.end_name}@{self.lineno}'
        return f'line@{self.lineno}'


@dataclass(frozen=True)
class OverlayPoint:
    """A point the overlay can select, as the file names it."""

    name: str
    uv: Optional[tuple] = None
    lineno: int = 0
    construction_name: str = ''
    kernel_name: str = ''

    @property
    def write_name(self) -> str:
        return self.construction_name or self.name

    @property
    def key(self) -> str:
        if self.write_name:
            return self.write_name
        return f'point@{self.lineno}'


def overlay_origin_point() -> OverlayPoint:
    """The sketch origin as a selectable overlay point."""
    return OverlayPoint(name='origin', uv=(0.0, 0.0), lineno=0)


#: Mixed Fix / Delete keeps the other entities and names this skip.
SKIPPED_ORIGIN = 'Skipped the origin.'


def is_overlay_origin(entity) -> bool:
    """True when ``entity`` is the sketch origin datum.

    The datum is minted at ``lineno=0``. A user ``sk.point(...,
    name='origin')`` (if one ever parsed) has a source lineno and
    is not this mark — it must never be written as ``sk.origin``.
    """
    if entity is None:
        return False
    if int(getattr(entity, 'lineno', 0) or 0) != 0:
        return False
    name = str(getattr(entity, 'name', '') or '')
    write = str(getattr(entity, 'write_name', '') or '')
    return name in ('origin', 'sk.origin') or write in ('origin', 'sk.origin')


def _is_origin_write(name: str) -> bool:
    text = str(name or '')
    return text in ('origin', 'sk.origin', "sk._points['origin']",
                    'sk._points["origin"]')


@dataclass(frozen=True)
class OverlayCircle:
    """A circle or arc the overlay can select, as the file names it.

    Concentric is the same residual for both (#555). ``kind`` is
    ``circle`` or ``arc`` so a bare overlay call binds the right
    prefix (``C1 = sk.circle(...)`` / ``A1 = sk.arc(...)``).
    """

    name: str
    center_name: str
    radius: Optional[float] = None
    center_uv: Optional[tuple] = None
    lineno: int = 0
    construction_name: str = ''
    kind: str = 'circle'
    start_angle: Optional[float] = None
    sweep_angle: Optional[float] = None
    kernel_name: str = ''

    @property
    def write_name(self) -> str:
        return self.construction_name or self.name

    @property
    def key(self) -> str:
        if self.write_name:
            return self.write_name
        if self.center_name:
            return f'{self.kind}:{self.center_name}@{self.lineno}'
        return f'{self.kind}@{self.lineno}'


@dataclass(frozen=True)
class OverlayText:
    """Sketch text the overlay can select and double-click to edit."""

    name: str
    lineno: int = 0
    content: str = ''
    at_uv: Optional[tuple] = None
    height: Optional[float] = None
    font: str = 'DejaVu Sans'
    angle: float = 0.0
    along: str = ''
    construction: bool = False
    loops: tuple = ()
    kernel_name: str = ''

    @property
    def write_name(self) -> str:
        return self.name

    @property
    def key(self) -> str:
        if self.write_name:
            return self.write_name
        return f'text@{self.lineno}'


def needed_count(kind: str) -> int:
    """How many overlay entities ``kind`` consumes."""
    if kind in ONE_LINE or kind == KIND_FIX:
        return 1
    if kind in TWO_LINES or kind in TWO_POINTS or kind in TWO_CIRCLES:
        return 2
    if kind == KIND_MIDPOINT or kind == KIND_TANGENT:
        return 2
    if kind == KIND_SYMMETRIC:
        return 3
    return 0


def offered_kinds(selected: Sequence) -> tuple:
    """Constraint kinds the current selection can write, in menu order."""
    points, lines, circles = _split_selection(selected)
    kinds = []
    if len(lines) >= 1:
        kinds.extend((KIND_HORIZONTAL, KIND_VERTICAL))
    if len(lines) >= 2:
        kinds.extend((
            KIND_EQUAL, KIND_PARALLEL, KIND_PERPENDICULAR, KIND_COLLINEAR,
        ))
    movable = [item for item in points if not is_overlay_origin(item)]
    if movable or lines or circles:
        kinds.append(KIND_FIX)
    if len(points) >= 1 and len(lines) >= 1:
        kinds.append(KIND_MIDPOINT)
    if len(points) >= 2:
        kinds.append(KIND_COINCIDENT)
    if len(circles) >= 2:
        kinds.append(KIND_CONCENTRIC)
        if KIND_EQUAL not in kinds:
            kinds.append(KIND_EQUAL)
    if len(lines) == 1 and len(circles) == 1:
        kinds.append(KIND_TANGENT)
    if len(points) >= 2 and len(lines) >= 1:
        kinds.append(KIND_SYMMETRIC)
    if len(points) >= 2:
        kinds.append(KIND_DISTANCE)
    return tuple(kinds)


def take_for(kind: str, selected: Sequence):
    """Entities from ``selected`` that can write ``kind``, or None.

    Order is the call order: midpoint is point then line; tangent
    is line then circle or arc; symmetric is the two points then
    the about-line. A short selection is None, not a partial list
    — the session still has clicks to do. Horizontal and vertical
    take every selected line. Equal, parallel, collinear,
    coincident and concentric keep every same-kind pick
    in selection order when there are two or more. Perpendicular
    and distance stay pairwise: more than two picks is a
    ``Refusal``. Equal still refuses a mix of lines and circles
    instead of dropping picks.
    """
    points, lines, circles = _split_selection(selected)
    if kind in ONE_LINE:
        return tuple(lines) if lines else None
    if kind == KIND_EQUAL:
        if lines and circles:
            return Refusal(
                'Equal pairs a line with a line, or a circle/arc '
                'with a circle/arc.',
                'Select two lines or two circles/arcs on the overlay, '
                'then apply it again.')
        if len(lines) >= 2:
            return tuple(lines)
        if len(circles) >= 2:
            return tuple(circles)
        return None
    if kind == KIND_PERPENDICULAR:
        if len(lines) > 2:
            return Refusal(
                'Perpendicular takes exactly two lines.',
                'Select two lines on the overlay, then apply it again.')
        return tuple(lines) if len(lines) >= 2 else None
    if kind == KIND_DISTANCE:
        if len(points) > 2:
            return Refusal(
                'Distance takes exactly two points.',
                'Select two points on the overlay, then apply it again.')
        return tuple(points) if len(points) >= 2 else None
    if kind in (KIND_PARALLEL, KIND_COLLINEAR):
        return tuple(lines) if len(lines) >= 2 else None
    if kind == KIND_COINCIDENT:
        return tuple(points) if len(points) >= 2 else None
    if kind == KIND_CONCENTRIC:
        return tuple(circles) if len(circles) >= 2 else None
    if kind in TWO_LINES:
        return tuple(lines[:2]) if len(lines) >= 2 else None
    if kind in TWO_POINTS:
        return tuple(points[:2]) if len(points) >= 2 else None
    if kind in TWO_CIRCLES:
        return tuple(circles[:2]) if len(circles) >= 2 else None
    if kind == KIND_FIX:
        movable = [item for item in points if not is_overlay_origin(item)]
        if movable:
            return tuple(movable)
        if lines:
            return tuple(lines)
        if circles:
            return tuple(circles)
        return None
    if kind == KIND_MIDPOINT:
        if points and lines:
            return (points[0], lines[0])
        return None
    if kind == KIND_TANGENT:
        if len(lines) == 1 and len(circles) == 1:
            return (lines[0], circles[0])
        return None
    if kind == KIND_SYMMETRIC:
        if len(points) >= 2 and lines:
            return (points[0], points[1], lines[0])
        return None
    return None


def prompt_for(kind: str, picked=0, first=None) -> str:
    """Status-bar text while a constraint kind is waiting for a click.

    ``picked`` is a count, or the picks so far. ``first`` is the
    first pick when the caller already has it. Equal narrows to
    that pick's type after it.
    """
    if isinstance(picked, (list, tuple)):
        if first is None and picked:
            first = picked[0]
        picked = len(picked)
    if kind == KIND_HORIZONTAL:
        return 'Horizontal: click a line on the overlay. Esc cancels.'
    if kind == KIND_VERTICAL:
        return 'Vertical: click a line on the overlay. Esc cancels.'
    if kind == KIND_EQUAL:
        if isinstance(first, OverlayLine):
            return 'Equal: click the second line. Esc cancels.'
        if isinstance(first, OverlayCircle):
            return 'Equal: click the second circle or arc. Esc cancels.'
        if picked == 1:
            return (
                'Equal: click the second line or circle/arc. Esc cancels.')
        return (
            'Equal: click two lines or two circles/arcs on the overlay. '
            'Esc cancels.')
    if kind == KIND_PARALLEL:
        if picked == 1:
            return 'Parallel: click the second line. Esc cancels.'
        return 'Parallel: click two lines on the overlay. Esc cancels.'
    if kind == KIND_PERPENDICULAR:
        if picked == 1:
            return 'Perpendicular: click the second line. Esc cancels.'
        return 'Perpendicular: click two lines on the overlay. Esc cancels.'
    if kind == KIND_MIDPOINT:
        if picked == 1:
            return 'Midpoint: click the point or the line still needed. Esc cancels.'
        return 'Midpoint: click a point and a line on the overlay. Esc cancels.'
    if kind == KIND_COINCIDENT:
        if picked == 1:
            return 'Coincident: click the second point. Esc cancels.'
        return 'Coincident: click two points on the overlay. Esc cancels.'
    if kind == KIND_CONCENTRIC:
        if picked == 1:
            return 'Concentric: click the second circle or arc. Esc cancels.'
        return 'Concentric: click two circles or arcs on the overlay. Esc cancels.'
    if kind == KIND_TANGENT:
        if picked == 1:
            return 'Tangent: click the line or the circle still needed. Esc cancels.'
        return 'Tangent: click a line and a circle or arc on the overlay. Esc cancels.'
    if kind == KIND_SYMMETRIC:
        if picked == 1:
            return 'Symmetric: click the second point or the about-line. Esc cancels.'
        if picked == 2:
            return 'Symmetric: click the remaining point or about-line. Esc cancels.'
        return 'Symmetric: click two points and the about-line. Esc cancels.'
    if kind == KIND_DISTANCE:
        if picked == 1:
            return 'Distance: click the second point. Esc cancels.'
        return 'Distance: click two points on the overlay. Esc cancels.'
    if kind == KIND_COLLINEAR:
        if picked == 1:
            return 'Collinear: click the second line. Esc cancels.'
        return 'Collinear: click two lines on the overlay. Esc cancels.'
    if kind == KIND_FIX:
        return (
            'Fix: click a sketch point, line, arc or circle on the '
            'overlay. Esc cancels.')
    return 'Click an entity on the overlay. Esc cancels.'


class ConstraintSession:
    """Pick overlay entities until ``kind`` has enough, then the caller writes.

    Off by itself — the window creates one when a constraint kind is
    chosen. A pick of the wrong kind is a refusal; a second click on
    the same entity is a refusal. ``ready`` is the signal to write.

    The click path is unchanged and ready at two picks. N-pick is
    preselection only. Viewport and mainwindow are untouched.
    """

    def __init__(self, kind: str):
        if kind not in CONSTRAINT_KINDS:
            raise ValueError(f'{kind!r} is not a sketch constraint this writes.')
        self.kind = kind
        self._picks: list = []

    @property
    def needed(self) -> int:
        return needed_count(self.kind)

    @property
    def picks(self) -> tuple:
        return tuple(self._picks)

    @property
    def ready(self) -> bool:
        return isinstance(take_for(self.kind, self._picks), tuple)

    def wanted_types(self) -> tuple:
        """Entity types this kind still needs, for hit-test preference."""
        points, lines, circles = _split_selection(self._picks)
        if self.kind == KIND_EQUAL:
            if not self._picks:
                return (OverlayLine, OverlayCircle)
            first = self._picks[0]
            if isinstance(first, OverlayLine):
                return (OverlayLine,)
            if isinstance(first, OverlayCircle):
                return (OverlayCircle,)
            return ()
        if self.kind in ONE_LINE or self.kind in TWO_LINES:
            return (OverlayLine,)
        if self.kind == KIND_FIX:
            return (OverlayPoint, OverlayLine, OverlayCircle)
        if self.kind in TWO_POINTS:
            return (OverlayPoint,)
        if self.kind in TWO_CIRCLES:
            return (OverlayCircle,)
        if self.kind == KIND_MIDPOINT:
            want = []
            if not points:
                want.append(OverlayPoint)
            if not lines:
                want.append(OverlayLine)
            return tuple(want)
        if self.kind == KIND_TANGENT:
            want = []
            if not lines:
                want.append(OverlayLine)
            if not circles:
                want.append(OverlayCircle)
            return tuple(want)
        if self.kind == KIND_SYMMETRIC:
            want = []
            if len(points) < 2:
                want.append(OverlayPoint)
            if not lines:
                want.append(OverlayLine)
            return tuple(want)
        return ()

    def pick(self, entity) -> 'object | Refusal':
        """Take one overlay entity, or say why not."""
        first = self._picks[0] if self._picks else None
        if not _is_overlay_entity(entity):
            return Refusal(
                'That is not a sketch entity a constraint can take.',
                _pick_hint(self.kind, first))
        for existing in self._picks:
            if existing.key == entity.key:
                return Refusal(
                    'That entity is already selected.',
                    'Click a different point, line, or circle.')
        if not self._accepts(entity):
            return Refusal(
                _wrong_kind_message(self.kind, entity),
                _pick_hint(self.kind, first))
        self._picks.append(entity)
        return entity

    def _accepts(self, entity) -> bool:
        want = self.wanted_types()
        return isinstance(entity, want) if want else False

    @property
    def pending(self) -> bool:
        """True when a pick is in progress and Esc should drop it only."""
        return bool(self._picks)

    def cancel(self) -> bool:
        """Drop the picks so far. True when there were any."""
        if not self._picks:
            return False
        self._picks.clear()
        return True


def hit_line(uv, lines: Sequence[OverlayLine],
             tolerance_m: float = HIT_M) -> Optional[OverlayLine]:
    """The nearest line to sketch-UV ``uv``, or None.

    Lines whose endpoints did not parse (a named constant the file
    has not evaluated) are not hit-tested — attach live geometry
    first, or select them by name.
    """
    got = hit_entity(uv, lines, prefer=(OverlayLine,),
                     tolerance_m=tolerance_m)
    return got if isinstance(got, OverlayLine) else None


def hit_entity(uv, entities: Sequence, *, prefer=None,
               tolerance_m: float = HIT_M):
    """The nearest overlay entity to sketch-UV ``uv``, or None.

    ``prefer`` is a type or types still needed by a constraint
    session. A click that lands on a line endpoint prefers the
    point when coincident is waiting, and the line when horizontal
    is waiting. Entities whose UV did not parse are skipped.
    """
    parsed = _uv(uv)
    if parsed is None:
        return None
    px, py = parsed
    preferred = prefer if isinstance(prefer, tuple) else (
        (prefer,) if prefer is not None else ())
    best = None
    best_d = float(tolerance_m)
    best_rank = 99
    for entity in entities:
        # Pictures are reference underlays. Skip only SketchPicture so
        # a click through the quad hits the line underneath. Other
        # REFERENCE types (none today) stay pickable.
        if getattr(type(entity), '__name__', '') == 'SketchPicture':
            continue
        if preferred and not isinstance(entity, preferred):
            continue
        dist = _entity_distance(px, py, entity)
        if dist is None or dist > float(tolerance_m):
            continue
        rank = _type_rank(entity)
        if dist < best_d - 1e-12 or (
                abs(dist - best_d) <= 1e-12 and rank < best_rank):
            best = entity
            best_d = dist
            best_rank = rank
    return best


def select_line(selected: Sequence, line,
                *, additive: bool = False) -> tuple:
    """Click-to-select. Additive is Shift: toggle, otherwise replace.

    Accepts any overlay entity (point / line / circle). The name is
    the #572 one; callers that already say ``select_line`` keep working.
    """
    if line is None:
        return () if not additive else tuple(selected)
    current = list(selected)
    keys = [item.key for item in current]
    if additive:
        if line.key in keys:
            return tuple(item for item in current if item.key != line.key)
        current.append(line)
        return tuple(current)
    return (line,)


# ── Reading the sitting sketch ────────────────────────────────────────────────

def overlay_lines(source: str, placed) -> 'list[OverlayLine] | Refusal':
    """``sk.line`` calls in the sitting sketch, or why there are none."""
    got = overlay_entities(source, placed)
    if isinstance(got, Refusal):
        return got
    return [item for item in got if isinstance(item, OverlayLine)]


def overlay_entities(source: str, placed) -> 'list | Refusal':
    """Points, lines, circles and arcs in the sitting sketch."""
    if not can_author(placed):
        name = getattr(placed, 'identifier', 'that face') if placed else 'nothing'
        return Refusal(
            f'{name} is not a planar face or reference plane a sketch '
            f'can sit on.',
            'Sit the sketch on XY, XZ, YZ, an offset of those, or a '
            'named planar face (part.plane_from_face). A cylinder has '
            'an axis, not a plane.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    part = _part_name(tree)
    if part is None:
        return Refusal(
            'This file has no Part to add a constraint to.',
            'Constraints belong in the part file — the one with '
            'part = Part(...) — not in an assembly.')

    target = _sitting_function(tree, part, placed)
    if target is None:
        if getattr(placed, 'sketch_lineno', 0) or getattr(
                placed, 'sketch_function', ''):
            from kenforma.ui.sketch_dof import SITTING_GONE, SITTING_GONE_FIX
            return Refusal(SITTING_GONE, SITTING_GONE_FIX)
        return Refusal(
            'This plane has no sketch with geometry on it yet.',
            'Draw on the overlay first, then constrain it.')

    points_uv = _point_uvs(target)
    points = _points_in(target, points_uv)
    lines = _lines_in(target, points_uv)
    circles = _circles_in(target, points_uv)
    texts = _texts_in(target)
    constructions = _construction_names(target)
    autos = _auto_names_in(target)
    wrap_kernel = _construction_kernel_names(target, autos)
    points = [_stamp_kernel(item, autos, constructions, wrap_kernel)
              for item in points]
    lines = [_stamp_kernel(item, autos, constructions, wrap_kernel)
             for item in lines]
    circles = [_stamp_kernel(item, autos, constructions, wrap_kernel)
               for item in circles]
    texts = [_stamp_kernel(item, autos, constructions, wrap_kernel)
             for item in texts]
    texts = [
        replace(item, name=item.name or item.kernel_name)
        if (not item.name and item.kernel_name) else item
        for item in texts
    ]
    found = (
        _with_construction_aliases(points, constructions, wrap_kernel)
        + _with_construction_aliases(lines, constructions, wrap_kernel)
        + _with_construction_aliases(circles, constructions, wrap_kernel)
        + texts
    )
    from kenforma.ui.sketch_mirror import append_mirrored_overlay
    found = append_mirrored_overlay(source, target, found)
    if isinstance(found, list) and not any(
            is_overlay_origin(item) for item in found):
        # Last so a named point at (0, 0) still wins hit-test ties.
        found.append(overlay_origin_point())
    return found


def attach_sketch_geometry(entities: Sequence, sketch) -> list:
    """Fill missing UV from a live ``Sketch`` after F5.

    Named lines match ``sketch._lines``. Unnamed source lines match
    by start/end point names, then by creation order. Points and
    circles match by name, then by creation order. Construction
    wrappers keep the name the file already has; the kernel unwraps.
    """
    if sketch is None:
        return list(entities)
    live_lines = list((getattr(sketch, '_lines', {}) or {}).values()) + list(
        (getattr(sketch, '_infinite_lines', {}) or {}).values())
    live_points = list((getattr(sketch, '_points', {}) or {}).values())
    live_circles = list((getattr(sketch, '_circles', {}) or {}).values())
    live_arcs = list((getattr(sketch, '_arcs', {}) or {}).values())
    constructions = getattr(sketch, '_constructions', {}) or {}
    unused_lines = list(live_lines)
    unused_points = [pt for pt in live_points
                     if getattr(pt, 'name', '') != 'origin']
    unused_circles = list(live_circles) + list(live_arcs)
    out = []
    for item in entities:
        if isinstance(item, OverlayLine):
            out.append(_attach_line(item, live_lines, unused_lines,
                                    constructions))
        elif isinstance(item, OverlayPoint):
            out.append(_attach_point(item, live_points, unused_points,
                                     constructions))
        elif isinstance(item, OverlayCircle):
            out.append(_attach_circle(item, live_circles + live_arcs,
                                      unused_circles, constructions))
        elif isinstance(item, OverlayText):
            out.append(_attach_text(item, sketch))
        else:
            out.append(item)
    return out


def apply_constraint(source: str, placed, kind: str,
                     selected: Sequence
                     ) -> 'SourceEdit | Refusal':
    """Write ``kind`` on ``selected``, or say why it cannot be written.

    Equal, parallel, collinear, coincident and concentric on three
    or more same-kind picks write a star of N-1 relations anchored
    on the first pick, ``kind(a0, ai)``, in one ``_append_to_sketch``
    (one ``SourceEdit``, one undo). Coincident still swaps the
    origin to the second argument per pair. A pair already present
    as an identical ``sk.constrain`` line (either argument order)
    is skipped. If every pair is already present, this is a
    ``Refusal``: ``Already related: nothing was changed.``
    Horizontal and vertical write one relation per selected line.
    Wrong-kind picks append ``Ignored N <kind>``.
    ``_equal_radius_conflict_warning`` runs on every Equal pair;
    the first warning is appended to the summary.
    """
    if kind not in CONSTRAINT_KINDS:
        return Refusal(
            f'{kind!r} is not a sketch constraint the overlay writes.',
            'Use horizontal, vertical, equal, parallel, perpendicular, '
            'midpoint, coincident, concentric, tangent, symmetric, '
            'distance, collinear, or fix.')
    if not can_author(placed):
        name = getattr(placed, 'identifier', 'that face') if placed else 'nothing'
        return Refusal(
            f'{name} is not a planar face or reference plane a sketch '
            f'can sit on.',
            'Sit the sketch on XY, XZ, YZ, an offset of those, or a '
            'named planar face (part.plane_from_face). A cylinder has '
            'an axis, not a plane.')

    if isinstance(selected, Refusal):
        return selected
    taken = take_for(kind, selected)
    if isinstance(taken, Refusal):
        return taken
    if taken is None:
        return _need_refusal(kind)

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    part = _part_name(tree)
    if part is None:
        return Refusal(
            'This file has no Part to add a constraint to.',
            'Constraints belong in the part file — the one with '
            'part = Part(...) — not in an assembly.')

    target = _sitting_function(tree, part, placed)
    if target is None:
        if getattr(placed, 'sketch_lineno', 0) or getattr(
                placed, 'sketch_function', ''):
            from kenforma.ui.sketch_dof import SITTING_GONE, SITTING_GONE_FIX
            return Refusal(SITTING_GONE, SITTING_GONE_FIX)
        return Refusal(
            'This plane has no sketch with geometry on it yet.',
            'Draw on the overlay first, then constrain it.')

    used = reserved_sketch_names(source, target)
    text = source
    written = []
    from kenforma.ui.sketch_mirror import constraint_write_ref
    if kind == KIND_FIX:
        written, text, target, used = _collect_fix_points(
            text, target, taken, used, part, placed)
        if isinstance(written, Refusal):
            return written
    else:
        for entity in taken:
            name = constraint_write_ref(entity, target)
            if not name:
                name, text, target, used = _bind_entity_name(
                    text, target, entity, used)
                if isinstance(name, Refusal):
                    return name
            written.append(name)

    skipped = 0
    ignored = _ignored_wrong_kind(kind, selected, taken)
    if kind == KIND_DISTANCE:
        value, text, tree = _distance_literal(text, taken[0], taken[1])
        if isinstance(value, Refusal):
            return value
        calls = [
            f'sk.constrain(sk.distance({written[0]}, {written[1]}) == {value})',
        ]
    elif kind == KIND_SYMMETRIC:
        calls = [
            (f'sk.constrain(sk.symmetric({written[0]}, {written[1]}, '
             f'about={written[2]}))'),
        ]
    elif kind == KIND_MIDPOINT:
        calls = [f'sk.constrain(sk.midpoint({written[0]}, {written[1]}))']
    elif kind in _MULTI_STAR and len(written) >= 2:
        calls, skipped = _star_constraint_calls(kind, written, text)
        if not calls:
            return Refusal(
                'Already related: nothing was changed.',
                'Those entities already have this relation.')
    elif kind == KIND_FIX:
        already = _already_fixed_names(target)
        calls = [
            f'sk.constrain(sk.fixed_point({name}))'
            for name in written
            if name not in already and not _is_origin_write(name)
        ]
        written = [
            name for name in written
            if name not in already and not _is_origin_write(name)
        ]
        if not calls:
            where = face_handle(placed) or plane_name(placed) or 'the plane'
            return SourceEdit(
                text=text,
                call_line=0,
                summary=_summary(kind, (), where),
            )
    elif kind in ONE_LINE:
        calls = [
            f'sk.constrain(sk.{kind}({name}))' for name in written
        ]
    else:
        calls = [
            f'sk.constrain(sk.{kind}({written[0]}, {written[1]}))',
        ]

    # Re-find the function if binding or a unit import rewrote the file.
    tree = ast.parse(text)
    target = _sitting_function(tree, part, placed)
    if target is None:                                         # pragma: no cover
        return Refusal(
            'The sketch disappeared while the constraint was written.',
            'Run again (F5) and apply the constraint once more.')
    if calls:
        text, call_line = _append_to_sketch(text, target, calls)
    else:
        call_line = 0
    where = face_handle(placed) or plane_name(placed) or 'the plane'
    summary = _summary(
        kind, written, where, taken=taken, skipped=skipped, ignored=ignored)
    if (kind == KIND_FIX
            and any(is_overlay_origin(item) for item in selected)
            and written):
        summary = f'{summary} {SKIPPED_ORIGIN}'
    if kind == KIND_EQUAL:
        warning = _first_equal_radius_warning(taken, target, written, text)
        if warning:
            summary = f'{summary} {warning}'
    return SourceEdit(
        text=text,
        call_line=call_line,
        summary=summary,
    )


# ── AST ───────────────────────────────────────────────────────────────────────

def _sitting_function(tree, part: str, placed):
    from kenforma.ui.sketch_emit import _pinned_function

    lineno = int(getattr(placed, 'sketch_lineno', 0) or 0)
    named = getattr(placed, 'sketch_function', '') or ''
    if lineno or named:
        # A pin is exclusive. Gone or mismatched → None (callers
        # refuse SITTING_GONE). Never last-on-plane (#3373 F5).
        return _pinned_function(tree, part, placed) if lineno else None
    slot = getattr(placed, 'context_slot', '') or ''
    kind = getattr(placed, 'kind', '') or ''
    # Host face ids are the parent's namespace. Do not look up
    # plane_from_face('Boss1.top') in the child.
    if slot:
        found = _last_matching_context_sketch(tree, part, slot)
        if found is not None:
            return found
        # A face-bound child never falls through to plane_name. A
        # leftover @part.sketch(part.XY_plane) must not be the
        # overlay while apply_stroke writes a new context sketch.
        # A datum bind (kind='plane') still needs that lookup.
        if kind == 'face':
            return None
    else:
        handle = face_handle(placed)
        if handle is not None:
            return _last_matching_face_sketch(tree, part, handle)
    plane = plane_name(placed)
    if plane not in SUPPORTED_SKETCH_PLANES:
        return None
    return _last_matching_sketch(tree, part, plane, plane_offset_si(placed))


def _sk_call(node, method: str) -> bool:
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and _name_is(node.func.value, 'sk')
        and node.func.attr == method
    )


def _name_is(node, name: str) -> bool:
    return isinstance(node, ast.Name) and node.id == name


def _constant_str(node) -> Optional[str]:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _arg_name(node) -> str:
    if isinstance(node, ast.Name):
        return node.id
    return ''


def _kw_name(call, key: str) -> str:
    if not isinstance(call, ast.Call):
        return ''
    for kw in call.keywords:
        if kw.arg == key:
            got = _constant_str(kw.value)
            if got:
                return got
    return ''


def _si_from_expr(node) -> Optional[float]:
    """A length expression as SI metres, or None if it is not a literal."""
    return _scaled_from_expr(node, _M_PER_UNIT)


def _rad_from_expr(node) -> Optional[float]:
    """An angle expression as SI radians, or None if it is not a literal."""
    return _scaled_from_expr(node, _RAD_PER_UNIT)


def _scaled_from_expr(node, table: dict) -> Optional[float]:
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult):
        number, unit = node.left, node.right
        if isinstance(unit, ast.Constant) and isinstance(number, ast.Name):
            number, unit = unit, number
        if isinstance(number, ast.UnaryOp) and isinstance(number.op, ast.USub):
            inner = _scaled_from_expr(
                ast.BinOp(number.operand, ast.Mult(), unit), table)
            return None if inner is None else -inner
        if isinstance(number, ast.Constant) and isinstance(unit, ast.Name):
            scale = table.get(unit.id)
            if scale is None:
                return None
            try:
                return float(number.value) * scale
            except (TypeError, ValueError):
                return None
    return None


def _bound_call(stmt):
    """``(bound_name, call)`` for an assignment or a bare expression.

    The second item may be any expression, not only an ``ast.Call``.
    """
    if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 \
            and isinstance(stmt.targets[0], ast.Name):
        return stmt.targets[0].id, stmt.value
    if isinstance(stmt, ast.Expr):
        return '', stmt.value
    return '', None


def _point_uvs(func_node) -> dict:
    """``{name: (x, y) | None}`` for ``sk.point`` assignments in ``func``."""
    found: dict = {}
    for stmt in func_node.body:
        target_name, call = _bound_call(stmt)
        if not _sk_call(call, 'point'):
            continue
        name = _kw_name(call, 'name') or target_name
        if not name:
            continue
        if len(call.args) < 2:
            found[name] = None
            continue
        x = _si_from_expr(call.args[0])
        y = _si_from_expr(call.args[1])
        found[name] = (x, y) if x is not None and y is not None else None
    return found


def _points_in(func_node, points: dict) -> list:
    found = []
    for stmt in func_node.body:
        bound, call = _bound_call(stmt)
        if not _sk_call(call, 'point'):
            continue
        name = bound or _kw_name(call, 'name')
        if not name:
            continue
        found.append(OverlayPoint(
            name=name,
            uv=points.get(name),
            lineno=call.lineno,
        ))
    return found


def _line_from_call(call, bound: str, points: dict) -> Optional[OverlayLine]:
    if _sk_call(call, 'infinite_line') and call.args:
        start_name = _arg_name(call.args[0])
        name = bound or _kw_name(call, 'name')
        start_uv = points.get(start_name)
        end_uv = _infinite_end_uv(call, start_uv)
        return OverlayLine(
            name=name,
            start_name=start_name,
            end_name='',
            start_uv=start_uv,
            end_uv=end_uv,
            lineno=call.lineno,
            construction_name=name,
        )
    if not _sk_call(call, 'line') or len(call.args) < 2:
        return None
    start_name = _arg_name(call.args[0])
    end_name = _arg_name(call.args[1])
    name = bound or _kw_name(call, 'name')
    start_uv = points.get(start_name)
    end_uv = points.get(end_name)
    return OverlayLine(
        name=name,
        start_name=start_name,
        end_name=end_name,
        start_uv=start_uv,
        end_uv=end_uv,
        lineno=call.lineno,
    )


def _infinite_end_uv(call, start_uv):
    if start_uv is None or len(call.args) < 2:
        return None
    pair = call.args[1]
    if not hasattr(pair, 'elts') or len(pair.elts) != 2:
        return None
    try:
        dx = _si_from_expr(pair.elts[0])
        dy = _si_from_expr(pair.elts[1])
    except Exception:
        return None
    if dx is None or dy is None:
        return None
    return (float(start_uv[0]) + float(dx), float(start_uv[1]) + float(dy))


def _lines_in(func_node, points: dict) -> list[OverlayLine]:
    lines = []
    for stmt in func_node.body:
        bound, call = _bound_call(stmt)
        line = _line_from_call(call, bound, points)
        if line is not None:
            lines.append(line)
    return lines


def _circles_in(func_node, points: dict) -> list:
    found = []
    for stmt in func_node.body:
        bound, call = _bound_call(stmt)
        circle = _circle_from_call(call, bound, points)
        if circle is not None:
            found.append(circle)
    return found


def _circle_from_call(call, bound: str, points: dict) -> Optional[OverlayCircle]:
    if _sk_call(call, 'circle'):
        kind = 'circle'
    elif _sk_call(call, 'arc'):
        kind = 'arc'
    else:
        return None
    if not call.args:
        return None
    center_name = _arg_name(call.args[0])
    radius = _si_from_expr(call.args[1]) if len(call.args) >= 2 else None
    start_angle = sweep_angle = None
    if kind == 'arc' and len(call.args) >= 4:
        start_angle = _rad_from_expr(call.args[2])
        sweep_angle = _rad_from_expr(call.args[3])
    name = bound or _kw_name(call, 'name')
    return OverlayCircle(
        name=name,
        center_name=center_name,
        radius=radius,
        center_uv=points.get(center_name),
        lineno=call.lineno,
        kind=kind,
        start_angle=start_angle,
        sweep_angle=sweep_angle,
    )


def _texts_in(func_node) -> list:
    found = []
    for stmt in func_node.body:
        bound, call = _bound_call(stmt)
        item = _text_from_call(call, bound)
        if item is not None:
            found.append(item)
    return found


def _text_from_call(call, bound: str) -> Optional[OverlayText]:
    if not _sk_call(call, 'text') or not call.args:
        return None
    content = _constant_str(call.args[0]) or ''
    at_uv = None
    height = None
    font = 'DejaVu Sans'
    angle = 0.0
    along = ''
    construction = False
    name = bound or _kw_name(call, 'name')
    for kw in call.keywords:
        if kw.arg == 'at':
            at_uv = _pair_si(kw.value)
        elif kw.arg == 'height':
            height = _si_from_expr(kw.value)
        elif kw.arg == 'font':
            font = _constant_str(kw.value) or font
        elif kw.arg == 'angle':
            angle = _angle_value(kw.value)
        elif kw.arg == 'along':
            along = _arg_name(kw.value) or (_constant_str(kw.value) or '')
        elif kw.arg == 'construction':
            construction = (
                isinstance(kw.value, ast.Constant)
                and kw.value.value is True)
        elif kw.arg == 'name':
            got = _constant_str(kw.value)
            if got:
                name = got
    return OverlayText(
        name=name or '',
        lineno=int(getattr(call, 'lineno', 0) or 0),
        content=content,
        at_uv=at_uv,
        height=height,
        font=font,
        angle=angle,
        along=along,
        construction=construction,
    )


def _pair_si(node) -> Optional[tuple]:
    if isinstance(node, (ast.Tuple, ast.List)) and len(node.elts) == 2:
        x = _si_from_expr(node.elts[0])
        y = _si_from_expr(node.elts[1])
        if x is not None and y is not None:
            return (x, y)
    return None


def _angle_value(node) -> float:
    rad = _rad_from_expr(node)
    if rad is not None:
        return rad * 180.0 / math.pi
    if isinstance(node, ast.Constant):
        try:
            return float(node.value)
        except (TypeError, ValueError):
            return 0.0
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return -_angle_value(node.operand)
    return 0.0


def _attach_text(item: OverlayText, sketch) -> OverlayText:
    live = (getattr(sketch, '_texts', None) or {})
    entity = None
    for key in (item.name, item.kernel_name):
        if entity is not None or not key:
            continue
        entity = live.get(key)
        if entity is None:
            getter = getattr(sketch, 'get_entity', None)
            if callable(getter):
                entity = getter(key)
    if entity is None:
        for candidate in live.values():
            if int(getattr(candidate, 'lineno', -1) or -1) == item.lineno:
                entity = candidate
                break
    if entity is None:
        return item
    loops = tuple(
        tuple((float(x), float(y)) for x, y in loop)
        for loop in (getattr(entity, 'profile_loops', None) or ())
    )
    at_si = getattr(entity, 'at_si', None)
    at_uv = item.at_uv
    if at_si is not None and len(at_si) == 2:
        at_uv = (float(at_si[0]), float(at_si[1]))
    angle = item.angle
    if getattr(entity, 'angle_rad', None) is not None:
        angle = float(entity.angle_rad) * 180.0 / math.pi
    return replace(
        item,
        name=str(getattr(entity, 'name', '') or item.name),
        content=str(getattr(entity, 'text', '') or item.content),
        at_uv=at_uv,
        height=float(getattr(entity, 'height_si', item.height) or 0.0)
        if getattr(entity, 'height_si', None) is not None else item.height,
        font=str(getattr(entity, 'font', '') or item.font),
        angle=angle,
        along=str(getattr(entity, 'along_name', '') or item.along or ''),
        construction=bool(getattr(entity, 'construction', item.construction)),
        loops=loops,
        kernel_name=str(getattr(entity, 'name', '') or item.kernel_name),
    )


def _construction_names(func_node) -> dict:
    """``{underlying_name: construction_name}`` for ``sk.construction``."""
    found = {}
    for stmt in func_node.body:
        bound, call = _bound_call(stmt)
        if not _sk_call(call, 'construction') or not call.args:
            continue
        underlying = _arg_name(call.args[0])
        name = _kw_name(call, 'name') or bound
        if underlying and name:
            found[underlying] = name
    return found


def _construction_kernel_names(func_node, autos: dict) -> dict:
    """``{wrapper_variable: kernel auto-name}`` for ``sk.construction``."""
    found = {}
    for stmt in func_node.body:
        bound, call = _bound_call(stmt)
        if not _sk_call(call, 'construction') or not call.args:
            continue
        wrapper = _kw_name(call, 'name') or bound
        if wrapper:
            found[wrapper] = autos.get(int(getattr(call, 'lineno', 0) or 0), '')
    return found


def _stamp_kernel(item, autos: dict, constructions: dict, wrap_kernel: dict):
    kn = autos.get(int(getattr(item, 'lineno', 0) or 0), '')
    wrapper = constructions.get(getattr(item, 'name', ''), '')
    if wrapper:
        kn = wrap_kernel.get(wrapper, kn)
    if kn == getattr(item, 'kernel_name', ''):
        return item
    return replace(item, kernel_name=kn)


def _with_construction_aliases(entities, constructions: dict,
                               wrap_kernel: dict | None = None) -> list:
    out = list(entities)
    for item in entities:
        wrapped = constructions.get(item.name, '')
        if not wrapped:
            continue
        kn = (wrap_kernel or {}).get(wrapped, '')
        out.append(_alias(item, wrapped, kernel_name=kn))
    return out


def _alias(item, wrapped: str, kernel_name: str = ''):
    if isinstance(item, OverlayLine):
        return OverlayLine(
            name=wrapped,
            start_name=item.start_name,
            end_name=item.end_name,
            start_uv=item.start_uv,
            end_uv=item.end_uv,
            lineno=item.lineno,
            construction_name=wrapped,
            kernel_name=kernel_name,
        )
    if isinstance(item, OverlayPoint):
        return OverlayPoint(
            name=wrapped,
            uv=item.uv,
            lineno=item.lineno,
            construction_name=wrapped,
            kernel_name=kernel_name,
        )
    if isinstance(item, OverlayCircle):
        return OverlayCircle(
            name=wrapped,
            center_name=item.center_name,
            radius=item.radius,
            center_uv=item.center_uv,
            lineno=item.lineno,
            construction_name=wrapped,
            kind=item.kind,
            start_angle=item.start_angle,
            sweep_angle=item.sweep_angle,
            kernel_name=kernel_name,
        )
    return item


def _xy_of(point) -> Optional[tuple]:
    if point is None:
        return None
    try:
        x, y = float(point.x), float(point.y)
    except (AttributeError, TypeError, ValueError):
        return None
    if not math.isfinite(x) or not math.isfinite(y):
        return None
    return (x, y)


def _already_fixed_names(func_node) -> set[str]:
    """Point names that already have ``sk.fixed_point(<name>)``."""
    found: set[str] = set()
    for node in ast.walk(func_node):
        if not _sk_call(node, 'fixed_point') or not node.args:
            continue
        name = _arg_name(node.args[0])
        if name:
            found.add(name)
    return found


def _plain_ident(name: str) -> bool:
    return bool(name) and str(name).isidentifier()


def _is_sk_origin(node) -> bool:
    return (
        isinstance(node, ast.Attribute)
        and node.attr == 'origin'
        and _name_is(node.value, 'sk')
    )


def _referenced_point_refusal(entity, role: str, arg=None) -> Refusal:
    """Refuse Fix when the end or centre is another entity's point."""
    attr = arg.attr if isinstance(arg, ast.Attribute) else ''
    if attr == 'center':
        what = 'centre'
    elif attr in ('start', 'end'):
        what = attr
    elif role == 'center':
        what = 'centre'
    else:
        what = role or 'end'
    if isinstance(entity, OverlayLine):
        label = 'line'
    elif getattr(entity, 'kind', '') == 'arc':
        label = 'arc'
    else:
        label = 'circle'
    return Refusal(
        f"That {label}'s {what} is another entity's point. "
        'Fix that point instead.',
        'Select that point and apply Fix again.',
    )


def _role_name_uv(entity, role: str) -> tuple[str, Optional[tuple]]:
    if role == 'start':
        return (str(getattr(entity, 'start_name', '') or ''),
                getattr(entity, 'start_uv', None))
    if role == 'end':
        return (str(getattr(entity, 'end_name', '') or ''),
                getattr(entity, 'end_uv', None))
    return (str(getattr(entity, 'center_name', '') or ''),
            getattr(entity, 'center_uv', None))


def _reparse_sitting(text: str, part: str, placed):
    tree = ast.parse(text)
    return tree, _sitting_function(tree, part, placed)


def _geom_call_at(func_node, entity, lineno: int):
    if func_node is None or lineno < 1:
        return None
    if isinstance(entity, OverlayLine):
        methods = ('line',)
    elif getattr(entity, 'kind', '') == 'arc':
        methods = ('arc',)
    else:
        methods = ('circle', 'arc')
    for node in ast.walk(func_node):
        if not isinstance(node, ast.Call):
            continue
        if int(getattr(node, 'lineno', 0) or 0) != lineno:
            continue
        if any(_sk_call(node, method) for method in methods):
            return node
    return None


def _role_arg(call, role: str):
    if call is None or not call.args:
        return None
    if role == 'end':
        return call.args[1] if len(call.args) >= 2 else None
    return call.args[0]


def _splice_node(source: str, node, replacement: str) -> str:
    sl = int(getattr(node, 'lineno', 0) or 0) - 1
    el = int(getattr(node, 'end_lineno', 0) or (sl + 1)) - 1
    sc = int(getattr(node, 'col_offset', 0) or 0)
    ec = int(getattr(node, 'end_col_offset', 0) or 0)
    if sl < 0 or el < sl:
        return source
    lines = source.splitlines()
    if sl >= len(lines) or el >= len(lines):
        return source
    if sl == el:
        line = lines[sl]
        lines[sl] = line[:sc] + replacement + line[ec:]
    else:
        lines[sl] = lines[sl][:sc] + replacement + lines[el][ec:]
        del lines[sl + 1:el + 1]
    return _join(source, lines)


def _insert_assignment_before(source: str, lineno: int, assignment: str) -> str:
    lines = source.splitlines()
    if lineno < 1 or lineno > len(lines) + 1:
        return source
    at = min(lineno - 1, len(lines))
    indent = ''
    if 0 <= at < len(lines):
        original = lines[at]
        indent = original[:len(original) - len(original.lstrip())]
    lines.insert(at, indent + assignment)
    return _join(source, lines)


def _unnamed_end_refusal(entity, role: str = '') -> Refusal:
    if isinstance(entity, OverlayLine):
        what = 'endpoint'
        label = 'line'
    elif getattr(entity, 'kind', '') == 'arc':
        what = 'centre'
        label = 'arc'
    else:
        what = 'centre'
        label = 'circle'
    return Refusal(
        f'That {label} has no named {what} in the file.',
        'Give the point a name and run again (F5).')


def _ensure_fix_point(source, func_node, entity, role, used, part, placed,
                      lineno: int):
    """Reuse a named end/centre, or mint an inline ``sk.point``.

    Never rewrites ``sk.origin`` or another entity's point
    (``L1.end``, ``C1.center``) into a free point.
    """
    current, _uv = _role_name_uv(entity, role)
    if _plain_ident(current):
        return current, source, func_node, used, lineno
    call = _geom_call_at(func_node, entity, lineno)
    arg = _role_arg(call, role)
    if arg is not None and _sk_call(arg, 'point'):
        segment = ast.get_source_segment(source, arg)
        if not segment:
            return _unnamed_end_refusal(entity, role), source, func_node, used, lineno
        name = _next_point_names(used, 1)[0]
        text = _splice_node(source, arg, name)
        text = _insert_assignment_before(
            text, lineno, f'{name} = {segment}')
        try:
            tree, target = _reparse_sitting(text, part, placed)
        except SyntaxError:
            return Refusal(
                'Naming that point would leave the file unparseable.',
                'Give the point a name by hand and run again (F5).'), \
                source, func_node, used, lineno
        if target is None:
            return Refusal(
                'The sketch disappeared while the point was named.',
                'Run again (F5) and apply Fix once more.'), \
                source, func_node, used, lineno
        return name, text, target, used, lineno + 1
    if _is_sk_origin(arg):
        return '', source, func_node, used, lineno
    if isinstance(arg, ast.Name) and _plain_ident(arg.id):
        return arg.id, source, func_node, used, lineno
    if arg is not None:
        return _referenced_point_refusal(entity, role, arg), source, \
            func_node, used, lineno
    return _unnamed_end_refusal(entity, role), source, func_node, used, lineno


def _collect_fix_points(source, func_node, taken, used, part, placed):
    """Point names Fix writes, minting line ends / a centre when needed.

    Entities are processed in descending ``lineno`` so a mint that
    inserts lines cannot shift a later lookup onto the wrong
    statement. Names are returned in selection order.
    """
    names_by_index: dict[int, list[str]] = {}
    text = source
    target = func_node
    from kenforma.ui.sketch_mirror import constraint_write_ref

    def _record(index: int, name: str) -> None:
        if not name:
            return
        bucket = names_by_index.setdefault(index, [])
        if name not in bucket:
            bucket.append(name)

    ordered = sorted(
        enumerate(taken),
        key=lambda item: (-int(getattr(item[1], 'lineno', 0) or 0), item[0]),
    )
    for index, entity in ordered:
        if isinstance(entity, OverlayPoint):
            name = constraint_write_ref(entity, target)
            if not name:
                name, text, target, used = _bind_entity_name(
                    text, target, entity, used)
                if isinstance(name, Refusal):
                    return name, text, target, used
                try:
                    _, target = _reparse_sitting(text, part, placed)
                except SyntaxError:
                    return Refusal(
                        'Naming that point would leave the file unparseable.',
                        'Give the point a name by hand and run again (F5).'), \
                        text, target, used
            _record(index, name)
            continue
        if isinstance(entity, OverlayLine):
            roles = ('start', 'end')
        elif isinstance(entity, OverlayCircle):
            roles = ('center',)
        else:
            continue
        lineno = int(getattr(entity, 'lineno', 0) or 0)
        for role in roles:
            name, text, target, used, lineno = _ensure_fix_point(
                text, target, entity, role, used, part, placed, lineno)
            if isinstance(name, Refusal):
                return name, text, target, used
            _record(index, name)
    names = []
    for index in range(len(taken)):
        for name in names_by_index.get(index, ()):
            if name not in names:
                names.append(name)
    return names, text, target, used


def _bind_entity_name(source: str, func_node, entity, used: set) -> tuple:
    """Rewrite a bare ``sk.line`` / ``sk.circle`` / ``sk.arc`` to a name."""
    if isinstance(entity, OverlayLine):
        starter, sample = 'sk.line(', 'L1 = sk.line(A, B)'
        label = 'line'
    elif isinstance(entity, OverlayCircle) and entity.kind == 'arc':
        starter, sample = 'sk.arc(', 'A1 = sk.arc(C, r, a, s)'
        label = 'arc'
    elif isinstance(entity, OverlayCircle):
        starter, sample = 'sk.circle(', 'C1 = sk.circle(O, r)'
        label = 'circle'
    elif isinstance(entity, OverlayPoint):
        starter, sample = 'sk.point(', "P1 = sk.point(x, y)"
        label = 'point'
    else:
        return Refusal(
            'That entity has no name in the file.',
            'Give it a name and run again (F5).'), source, func_node, used
    lineno = int(getattr(entity, 'lineno', 0) or 0)
    lines = source.splitlines()
    if lineno < 1 or lineno > len(lines):
        return Refusal(
            f'That {label} has no name in the file.',
            f'Give it a name — {sample} — and run again (F5).'), \
            source, func_node, used
    original = lines[lineno - 1]
    stripped = original.lstrip()
    indent = original[:len(original) - len(stripped)]
    if not stripped.startswith(starter):
        return Refusal(
            f'That {label} has no name in the file.',
            f'Give it a name — {sample} — and run again (F5).'), \
            source, func_node, used
    held = set(used)
    if func_node is not None:
        for node in ast.walk(func_node):
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
                held.add(node.id)
    name = _variable_for_auto_name(func_node, lineno, held)
    if not name:
        return Refusal(
            f'That {label} has no name in the file.',
            f'Give it a name — {sample} — and run again (F5).'), \
            source, func_node, used
    lines[lineno - 1] = f'{indent}{name} = {stripped}'
    text = '\n'.join(lines)
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'
    used = set(used)
    used.add(name)
    try:
        ast.parse(text)
    except SyntaxError:
        return Refusal(
            f'Naming that {label} would leave the file unparseable.',
            f'Give it a name by hand — {sample} — and run '
            'again (F5).'), source, func_node, used
    return name, text, func_node, used


def _distance_literal(source: str, a: OverlayPoint, b: OverlayPoint):
    """``1.0 * inch`` for the current span, plus any missing unit import."""
    ua, ub = a.uv, b.uv
    if ua is None or ub is None:
        return Refusal(
            'Those points have no position this can measure yet.',
            'Run again (F5) so the overlay has live coordinates, then '
            'apply the distance once more.'), source, None
    try:
        span = math.hypot(float(ua[0]) - float(ub[0]),
                          float(ua[1]) - float(ub[1]))
    except (TypeError, ValueError, IndexError):
        return Refusal(
            'Those points have no position this can measure yet.',
            'Run again (F5) so the overlay has live coordinates, then '
            'apply the distance once more.'), source, None
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree, source, None
    unit, text, tree = _ensure_length_unit(source, tree)
    return _length_text(span, unit), text, tree


def _sketch_length_unit(source: str) -> str:
    """The file's imported length unit, or ``mm`` when it has none."""
    tree = _parse(source) if source else None
    if tree is None or isinstance(tree, Refusal):
        return 'mm'
    unit, _, _ = _ensure_length_unit(source, tree)
    return unit


def _radius_unit_label(metres: float, unit: str) -> str:
    scale = _M_PER_UNIT.get(unit, 0.001)
    label = {'inch': 'in', 'in': 'in', 'um': '\u00b5m', 'meter': 'm'}.get(unit, unit)
    return f'R {float(metres) / scale:g} {label}'


def _dimensioned_radii(func_node) -> dict:
    """``{name: radius_m}`` from ``sk.radius(name) == <literal>``.

    Drawn ``OverlayCircle.radius`` is not a dimension. Reversed
    ``value == sk.radius(C)`` is ignored — the kernel cannot solve
    it. A computed or named value does not parse as a length literal,
    so that circle is treated as undimensioned.
    """
    found = {}
    for node in ast.walk(func_node):
        if not isinstance(node, ast.Compare):
            continue
        if len(node.ops) != 1 or not isinstance(node.ops[0], ast.Eq):
            continue
        call = node.left
        if not _sk_call(call, 'radius') or not call.args:
            continue
        name = _arg_name(call.args[0])
        metres = _si_from_expr(node.comparators[0])
        if not name or metres is None:
            continue
        found[name] = float(metres)
    return found


def _lookup_radius_dim(dims: dict, entity, bound: str = ''):
    """``(name, radius_m)`` for a dimension naming ``entity``."""
    for key in (
            bound,
            getattr(entity, 'write_name', ''),
            getattr(entity, 'name', ''),
            getattr(entity, 'construction_name', ''),
            getattr(entity, 'kernel_name', '')):
        if key and key in dims:
            return key, dims[key]
    return None


def _first_equal_radius_warning(taken: Sequence, func_node=None,
                                names: Sequence = (),
                                source: str = '') -> str:
    """First ``_equal_radius_conflict_warning`` on the star of pairs."""
    if func_node is None or len(taken) < 2:
        return ''
    for index in range(1, len(taken)):
        pair_names = ()
        if len(names) > index:
            pair_names = (names[0], names[index])
        warning = _equal_radius_conflict_warning(
            (taken[0], taken[index]), func_node, pair_names, source)
        if warning:
            more = len(taken) - 1 - index
            if more:
                warning = f'{warning} (and {more} more)'
            return warning
    return ''


def _equal_radius_conflict_warning(taken: Sequence, func_node=None,
                                   names: Sequence = (),
                                   source: str = '') -> str:
    """Warn when Equal pairs two *dimensioned* radii that disagree.

    Both circles need ``sk.radius(...) == <literal>`` in the sitting
    sketch. Drawn overlay radii do not count — that is the normal use
    of Equal. Radii are shown in the file's length unit. Line-length
    conflict is not pre-checked. Status colouring of the warning lives
    in ``mainwindow.py`` and is out of scope here.
    """
    if func_node is None or len(taken) != 2:
        return ''
    left, right = taken
    if not (isinstance(left, OverlayCircle)
            and isinstance(right, OverlayCircle)):
        return ''
    dims = _dimensioned_radii(func_node)
    bound_a = names[0] if len(names) > 0 else ''
    bound_b = names[1] if len(names) > 1 else ''
    found_a = _lookup_radius_dim(dims, left, bound_a)
    found_b = _lookup_radius_dim(dims, right, bound_b)
    if found_a is None or found_b is None:
        return ''
    name_a, ra = found_a
    name_b, rb = found_b
    if abs(ra - rb) <= 1e-9:
        return ''
    label_a = bound_a or name_a
    label_b = bound_b or name_b
    unit = _sketch_length_unit(source)
    return (
        f'Warning: radii differ ({_radius_unit_label(ra, unit)} vs '
        f'{_radius_unit_label(rb, unit)}). The solve may not converge; '
        f'delete the radius dimension on {label_b} (or {label_a}).')


def _star_pair_names(kind: str, first: str, other: str) -> tuple[str, str]:
    """Write order for one star pair. Coincident puts the origin second."""
    if kind == KIND_COINCIDENT and _is_origin_write(first) \
            and not _is_origin_write(other):
        return other, first
    return first, other


def _relation_already_present(source: str, kind: str, first: str,
                              other: str) -> bool:
    """True when an identical ``sk.constrain`` line exists, either order."""
    for left, right in ((first, other), (other, first)):
        if f'sk.constrain(sk.{kind}({left}, {right}))' in source:
            return True
    return False


def _star_constraint_calls(kind: str, names: Sequence[str],
                           source: str) -> tuple[list[str], int]:
    """N-1 ``kind(a0, ai)`` lines, skipping pairs already in ``source``."""
    calls = []
    skipped = 0
    anchor = names[0]
    for other in names[1:]:
        left, right = _star_pair_names(kind, anchor, other)
        if _relation_already_present(source, kind, left, right):
            skipped += 1
            continue
        calls.append(f'sk.constrain(sk.{kind}({left}, {right}))')
    return calls, skipped


def _entity_plural(taken: Sequence) -> str:
    if taken and all(isinstance(item, OverlayLine) for item in taken):
        return 'lines'
    if taken and all(isinstance(item, OverlayPoint) for item in taken):
        return 'points'
    if taken and all(isinstance(item, OverlayCircle) for item in taken):
        return 'circles'
    return 'entities'


def _ignored_wrong_kind(kind: str, selected: Sequence, taken) -> str:
    """``Ignored N <kind>`` for preselection picks this relation drops."""
    kept = set(id(item) for item in (taken or ()))
    leftover = [
        item for item in (selected or ())
        if id(item) not in kept and _is_overlay_entity(item)
        and not is_overlay_origin(item)
    ]
    counts = {'point': 0, 'line': 0, 'circle': 0}
    for item in leftover:
        if isinstance(item, OverlayPoint):
            counts['point'] += 1
        elif isinstance(item, OverlayLine):
            counts['line'] += 1
        elif isinstance(item, OverlayCircle):
            counts['circle'] += 1
    parts = []
    for key, one, many in (
            ('point', 'point', 'points'),
            ('line', 'line', 'lines'),
            ('circle', 'circle', 'circles')):
        n = counts[key]
        if n == 1:
            parts.append(f'Ignored 1 {one}')
        elif n > 1:
            parts.append(f'Ignored {n} {many}')
    return ' '.join(parts)


def _summary(kind: str, names: Sequence[str], where: str, *,
             taken: Sequence = (), skipped: int = 0,
             ignored: str = '') -> str:
    """Status text. Two names stay ``Marked A and B …``; three or more
    use ``Marked {n} {plural} {label} to {anchor} on {where}.``
    (Horizontal / vertical omit ``to {anchor}``.) Skipped pairs
    append `` Skipped {m} already related.`` Wrong-kind picks
    append `` Ignored N <kind>``.
    """
    labels = {
        KIND_HORIZONTAL: 'horizontal',
        KIND_VERTICAL: 'vertical',
        KIND_EQUAL: 'equal',
        KIND_PARALLEL: 'parallel',
        KIND_PERPENDICULAR: 'perpendicular',
        KIND_MIDPOINT: 'midpoint',
        KIND_COINCIDENT: 'coincident',
        KIND_CONCENTRIC: 'concentric',
        KIND_TANGENT: 'tangent',
        KIND_SYMMETRIC: 'symmetric',
        KIND_DISTANCE: 'distance',
        KIND_COLLINEAR: 'collinear',
        KIND_FIX: 'fixed',
    }
    if kind == KIND_FIX and not names:
        return f'Already fixed on {where}.'
    if kind == KIND_SYMMETRIC and len(names) >= 3:
        text = (f'Marked {names[0]} and {names[1]} symmetric about '
                f'{names[2]} on {where}.')
    elif kind == KIND_MIDPOINT and len(names) >= 2:
        text = f'Marked {names[0]} the midpoint of {names[1]} on {where}.'
    elif kind == KIND_DISTANCE and len(names) >= 2:
        text = (
            f'Marked the distance between {names[0]} and {names[1]} '
            f'on {where}.')
    elif len(names) >= 3:
        label = labels.get(kind, kind)
        if kind in ONE_LINE:
            text = (
                f'Marked {len(names)} {_entity_plural(taken)} '
                f'{label} on {where}.')
        else:
            text = (
                f'Marked {len(names)} {_entity_plural(taken)} '
                f'{label} to {names[0]} on {where}.')
    else:
        joined = ' and '.join(names)
        text = f'Marked {joined} {labels.get(kind, kind)} on {where}.'
    if skipped:
        text = f'{text} Skipped {skipped} already related.'
    if ignored:
        text = f'{text} {ignored}'
    return text


def _dist_to_segment(px: float, py: float, start, end) -> float:
    ax, ay = float(start[0]), float(start[1])
    bx, by = float(end[0]), float(end[1])
    dx, dy = bx - ax, by - ay
    span2 = dx * dx + dy * dy
    if span2 < 1e-24:
        return math.hypot(px - ax, py - ay)
    t = ((px - ax) * dx + (py - ay) * dy) / span2
    t = 0.0 if t < 0.0 else 1.0 if t > 1.0 else t
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def _uv(uv) -> Optional[tuple]:
    if uv is None:
        return None
    try:
        px, py = float(uv[0]), float(uv[1])
    except (TypeError, ValueError, IndexError):
        return None
    if not math.isfinite(px) or not math.isfinite(py):
        return None
    return (px, py)


def _type_rank(entity) -> int:
    if isinstance(entity, OverlayPoint):
        return 0
    if isinstance(entity, OverlayLine):
        return 1
    if isinstance(entity, OverlayCircle):
        return 2
    if isinstance(entity, OverlayText):
        return 3
    return 4


def _entity_distance(px: float, py: float, entity) -> Optional[float]:
    if isinstance(entity, OverlayPoint):
        parsed = _uv(entity.uv)
        if parsed is None:
            return None
        return math.hypot(px - parsed[0], py - parsed[1])
    if isinstance(entity, OverlayLine):
        if entity.start_uv is None or entity.end_uv is None:
            return None
        return _dist_to_segment(px, py, entity.start_uv, entity.end_uv)
    if isinstance(entity, OverlayCircle):
        return _dist_to_circle(px, py, entity)
    if isinstance(entity, OverlayText):
        return _dist_to_text(px, py, entity)
    if getattr(type(entity), '__name__', '') == 'SketchPicture':
        return _dist_to_picture_quad(px, py, entity)
    return None


def _dist_to_text(px: float, py: float, entity: OverlayText) -> Optional[float]:
    loops = tuple(getattr(entity, 'loops', ()) or ())
    best = None
    for loop in loops:
        pts = list(loop)
        if len(pts) < 2:
            continue
        if _point_in_quad(px, py, pts):
            return 0.0
        for i, start in enumerate(pts):
            end = pts[(i + 1) % len(pts)]
            dist = _dist_to_segment(px, py, start, end)
            if best is None or dist < best:
                best = dist
    if best is not None:
        return best
    at = _uv(getattr(entity, 'at_uv', None))
    if at is None:
        return None
    return math.hypot(px - at[0], py - at[1])


def _dist_to_picture_quad(px: float, py: float, picture) -> Optional[float]:
    """0.0 when ``(px, py)`` is inside the picture quad, else nearest edge.

    Without the skip in :func:`hit_entity` a click on the underlay
    would hit the picture (distance 0) instead of the line beneath.
    """
    corners = getattr(picture, 'corners_si', None)
    if not callable(corners):
        return None
    try:
        quad = corners()
    except (TypeError, ValueError):
        return None
    if quad is None or len(quad) < 4:
        return None
    try:
        pts = [(float(u), float(v)) for u, v in quad[:4]]
    except (TypeError, ValueError):
        return None
    if _point_in_quad(px, py, pts):
        return 0.0
    best = None
    for i in range(4):
        dist = _dist_to_segment(px, py, pts[i], pts[(i + 1) % 4])
        if dist is None:
            continue
        if best is None or dist < best:
            best = dist
    return best


def _point_in_quad(px: float, py: float, pts) -> bool:
    """Even-odd fill for a convex or simple quad."""
    inside = False
    j = len(pts) - 1
    for i, (xi, yi) in enumerate(pts):
        xj, yj = pts[j]
        if ((yi > py) != (yj > py)
                and px < (xj - xi) * (py - yi) / ((yj - yi) or 1e-30) + xi):
            inside = not inside
        j = i
    return inside


def _dist_to_circle(px: float, py: float, circle: OverlayCircle
                    ) -> Optional[float]:
    centre = _uv(circle.center_uv)
    if centre is None or circle.radius is None:
        return None
    try:
        radius = float(circle.radius)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(radius) or radius <= 0.0:
        return None
    cx, cy = centre
    radial = math.hypot(px - cx, py - cy)
    if circle.kind == 'arc':
        if circle.start_angle is None or circle.sweep_angle is None:
            return abs(radial - radius)
        if not _angle_on_arc(px, py, cx, cy,
                             circle.start_angle, circle.sweep_angle):
            return None
    return abs(radial - radius)


def _angle_on_arc(px, py, cx, cy, start: float, sweep: float) -> bool:
    ang = math.atan2(py - cy, px - cx)
    lo = start
    hi = start + sweep
    if hi < lo:
        lo, hi = hi, lo
    # Wrap into a 2π window around the span.
    while ang < lo:
        ang += 2.0 * math.pi
    while ang > hi + 1e-9 and ang - 2.0 * math.pi >= lo - 1e-9:
        ang -= 2.0 * math.pi
    return lo - 1e-9 <= ang <= hi + 1e-9


def _split_selection(selected: Sequence) -> tuple:
    points, lines, circles = [], [], []
    for item in selected or ():
        if isinstance(item, OverlayPoint):
            points.append(item)
        elif isinstance(item, OverlayLine):
            lines.append(item)
        elif isinstance(item, OverlayCircle):
            circles.append(item)
    return points, lines, circles


def _is_overlay_entity(item) -> bool:
    return isinstance(item, (OverlayPoint, OverlayLine, OverlayCircle))


def _pick_hint(kind: str, first=None) -> str:
    if isinstance(first, (list, tuple)):
        first = first[0] if first else None
    if kind == KIND_EQUAL:
        if isinstance(first, OverlayLine):
            return 'Click the second line.'
        if isinstance(first, OverlayCircle):
            return 'Click the second circle or arc.'
        return 'Click two lines or two circles/arcs on the overlay.'
    if kind in ONE_LINE or kind in TWO_LINES:
        return 'Click a line on the overlay.'
    if kind in TWO_POINTS:
        return 'Click a point on the overlay.'
    if kind == KIND_FIX:
        return 'Click a point, line, arc or circle on the overlay.'
    if kind in TWO_CIRCLES:
        return 'Click a circle or arc on the overlay.'
    if kind == KIND_MIDPOINT:
        return 'Click a point and a line on the overlay.'
    if kind == KIND_TANGENT:
        return 'Click a line and a circle or arc on the overlay.'
    if kind == KIND_SYMMETRIC:
        return 'Click two points and the about-line on the overlay.'
    return 'Click an entity on the overlay.'


def _wrong_kind_message(kind: str, entity) -> str:
    if kind == KIND_EQUAL:
        return (
            'Equal pairs a line with a line, or a circle/arc with a '
            'circle/arc.')
    if isinstance(entity, OverlayCircle):
        what = 'a circle'
    elif isinstance(entity, OverlayPoint):
        what = 'a point'
    elif isinstance(entity, OverlayLine):
        what = 'a line'
    else:
        what = 'that'
    return f'{kind} does not take {what}.'


def _need_refusal(kind: str) -> Refusal:
    if kind == KIND_EQUAL:
        return Refusal(
            'Equal needs two lines or two circles/arcs.',
            'Select two lines or two circles/arcs on the overlay, '
            'then apply it again.')
    if kind in TWO_LINES:
        return Refusal(
            f'{kind} needs two lines.',
            'Select two lines on the overlay, then apply it again.')
    if kind in ONE_LINE:
        return Refusal(
            f'{kind} needs a line.',
            'Select a line on the overlay, then apply it again.')
    if kind in TWO_POINTS:
        return Refusal(
            f'{kind} needs two points.',
            'Select two points on the overlay, then apply it again.')
    if kind in TWO_CIRCLES:
        return Refusal(
            f'{kind} needs two circles or arcs.',
            'Select two circles or arcs on the overlay, then apply it again.')
    if kind == KIND_MIDPOINT:
        return Refusal(
            'midpoint needs a point and a line.',
            'Select a point and a line on the overlay, then apply it again.')
    if kind == KIND_TANGENT:
        return Refusal(
            'tangent needs a line and a circle or arc.',
            'Select a line and a circle or arc on the overlay, then apply '
            'it again.')
    if kind == KIND_SYMMETRIC:
        return Refusal(
            'symmetric needs two points and a line.',
            'Select two points and the about-line, then apply it again.')
    if kind == KIND_FIX:
        return Refusal(
            'Fix: select a sketch point, line, arc or circle.',
            'Select it on the overlay, then apply Fix again.')
    return Refusal(
        f'{kind} needs a selection the overlay can write.',
        'Select the entities on the overlay, then apply it again.')


def _construction_of(name: str, constructions: dict) -> str:
    if not name:
        return ''
    for cl in constructions.values():
        underlying = getattr(cl, 'underlying', None)
        if getattr(underlying, 'name', None) == name:
            return getattr(cl, 'name', '') or ''
    return ''


def _construction_of_live(live_entity, constructions: dict) -> str:
    if live_entity is None:
        return ''
    for cl in constructions.values():
        if getattr(cl, 'underlying', None) is live_entity:
            return getattr(cl, 'name', '') or ''
    return ''


def _display_kernel(existing: str, live_entity, constructions: dict) -> str:
    live_cl = _construction_of_live(live_entity, constructions)
    if live_cl:
        return live_cl
    live = str(getattr(live_entity, 'name', '') or '')
    return live or existing


def _attach_line(line: OverlayLine, live, unused, constructions) -> OverlayLine:
    by_name = {getattr(ln, 'name', ''): ln for ln in live}
    by_ends = {}
    for ln in live:
        start = getattr(getattr(ln, 'start', None), 'name', '')
        end = getattr(getattr(ln, 'end', None), 'name', '')
        if start and end:
            by_ends[(start, end)] = ln
    live_ln = None
    if line.name and line.name in by_name:
        live_ln = by_name[line.name]
    elif (line.start_name, line.end_name) in by_ends:
        live_ln = by_ends[(line.start_name, line.end_name)]
    elif unused:
        live_ln = unused[0]
    if live_ln in unused:
        unused.remove(live_ln)
    start_uv = line.start_uv
    end_uv = line.end_uv
    if live_ln is not None:
        start_uv = start_uv or _xy_of(getattr(live_ln, 'start', None))
        end_uv = end_uv or _xy_of(getattr(live_ln, 'end', None))
    wrapped = line.construction_name or _construction_of(line.name, constructions)
    return OverlayLine(
        name=line.name,
        start_name=line.start_name,
        end_name=line.end_name,
        start_uv=start_uv,
        end_uv=end_uv,
        lineno=line.lineno,
        construction_name=wrapped,
        kernel_name=_display_kernel(line.kernel_name, live_ln, constructions),
    )


def _attach_point(point: OverlayPoint, live, unused, constructions
                  ) -> OverlayPoint:
    by_name = {getattr(pt, 'name', ''): pt for pt in live}
    live_pt = None
    if point.name and point.name in by_name:
        live_pt = by_name[point.name]
    elif unused:
        live_pt = unused[0]
    if live_pt in unused:
        unused.remove(live_pt)
    uv = point.uv or _xy_of(live_pt)
    wrapped = point.construction_name or _construction_of(point.name, constructions)
    return OverlayPoint(
        name=point.name,
        uv=uv,
        lineno=point.lineno,
        construction_name=wrapped,
        kernel_name=_display_kernel(point.kernel_name, live_pt, constructions),
    )


def _attach_circle(circle: OverlayCircle, live, unused, constructions
                   ) -> OverlayCircle:
    by_name = {getattr(item, 'name', ''): item for item in live}
    by_center = {}
    for item in live:
        centre = getattr(getattr(item, 'center', None), 'name', '')
        if centre:
            by_center[(centre, getattr(item, 'kind', circle.kind))] = item
            by_center.setdefault(centre, item)
    live_c = None
    if circle.name and circle.name in by_name:
        live_c = by_name[circle.name]
    elif circle.center_name and circle.center_name in by_center:
        live_c = by_center.get((circle.center_name, circle.kind)) \
            or by_center.get(circle.center_name)
    elif unused:
        live_c = unused[0]
    if live_c in unused:
        unused.remove(live_c)
    center_uv = circle.center_uv
    radius = circle.radius
    start_angle = circle.start_angle
    sweep_angle = circle.sweep_angle
    if live_c is not None:
        center_uv = center_uv or _xy_of(getattr(live_c, 'center', None))
        if radius is None:
            try:
                radius = float(getattr(live_c, 'radius'))
            except (TypeError, ValueError, AttributeError):
                radius = None
        if start_angle is None:
            try:
                start_angle = float(getattr(live_c, 'start_angle'))
            except (TypeError, ValueError, AttributeError):
                start_angle = None
        if sweep_angle is None:
            try:
                sweep_angle = float(getattr(live_c, 'sweep_angle'))
            except (TypeError, ValueError, AttributeError):
                sweep_angle = None
    wrapped = circle.construction_name or _construction_of(
        circle.name, constructions)
    return OverlayCircle(
        name=circle.name,
        center_name=circle.center_name,
        radius=radius,
        center_uv=center_uv,
        lineno=circle.lineno,
        construction_name=wrapped,
        kind=circle.kind,
        start_angle=start_angle,
        sweep_angle=sweep_angle,
        kernel_name=_display_kernel(circle.kernel_name, live_c, constructions),
    )


__all__ = [
    'CONSTRAINT_KINDS', 'HIT_M',
    'KIND_COINCIDENT', 'KIND_COLLINEAR', 'KIND_CONCENTRIC', 'KIND_DISTANCE',
    'KIND_EQUAL', 'KIND_FIX', 'KIND_HORIZONTAL', 'KIND_MIDPOINT',
    'KIND_PARALLEL', 'KIND_PERPENDICULAR', 'KIND_SYMMETRIC', 'KIND_TANGENT',
    'KIND_VERTICAL',
    'ONE_LINE', 'TWO_CIRCLES', 'TWO_LINES', 'TWO_POINTS',
    'ConstraintSession', 'OverlayCircle', 'OverlayLine', 'OverlayPoint',
    'OverlayText',
    'apply_constraint', 'attach_sketch_geometry', 'hit_entity', 'hit_line',
    'is_overlay_origin', 'needed_count', 'offered_kinds', 'overlay_entities',
    'overlay_lines', 'overlay_origin_point', 'prompt_for', 'select_line',
    'SKIPPED_ORIGIN', 'take_for',
]
