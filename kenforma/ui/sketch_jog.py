"""
kenforma.ui.sketch_jog
======================
Jog Line sketch tool. No Qt.

Pick a sketch line, click the jog start on it, then drag or type the
width and depth. The source ``sk.line`` is removed and five ``sk.line``
segments take its place — a rectangular jog — with coincident joins
(shared endpoints), ``sk.parallel`` / ``sk.perpendicular``, and
``sk.distance`` for width and depth. Downstream orientation relations (parallel, perpendicular,
horizontal, vertical, collinear) are retargeted with
``sk.replace_entity`` onto the first segment. Any other use of
the line name — whole-line relations, aliases, lists, helpers,
compare right-hand sides, ``for`` / ``with`` / ``if`` — refuses.
The dry run executes and solves a copy before the write is
returned. Width ≥ the line length is refused.

Nothing here is a new kernel call. The file stays ordinary ``sk.*``.
"""

from __future__ import annotations

import ast
import logging
import math
from dataclasses import dataclass
from typing import Optional, Sequence

from kenforma.sketch._replace import ReplaceError
from kenforma.solver.solver import ConstraintSolver
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_constraint import (
    HIT_M, OverlayLine, _sitting_function, hit_entity, overlay_entities,
    overlay_lines,
)
from kenforma.ui.sketch_delete import (
    _construction_of, _defines, _name_uses, _names, _sk_method,
    _statements_for, _stmt_span,
)
from kenforma.ui.sketch_draw import (
    MIN_LENGTH_M, SketchDraft, SketchStroke, can_author,
)
from kenforma.ui.sketch_emit import (
    SourceEdit, _append_to_sketch, _ensure_length_unit, _length_text,
    _next_names, _next_point_names, _parse, _part_name, _point_text,
    reserved_sketch_names,
)
from kenforma.ui.sketch_trim import _assignment_at, _ends, _param, _point_on
from kenforma.units import execute_kenforma_source
from kenforma.ui.view_drag import _module_bindings

KIND_JOG_LINE = 'jog_line'
LOG = logging.getLogger('kenforma.ui.sketch_jog')

MSG_NOT_LINE = 'Jog Line: pick a sketch line.'
HINT_NOT_LINE = 'Click a sketch line, then the jog start on it.'
MSG_START = 'Jog Line: click the jog start on the selected line.'
HINT_START = 'Click a point on the line, then drag the jog.'
MSG_WIDTH = 'Jog Line: width must be less than the line length.'
HINT_WIDTH = 'Type or drag a width shorter than the line.'
MSG_NO_ROOM = 'Jog Line: the jog does not fit on the line.'
HINT_NO_ROOM = 'Click closer to the middle, or use a smaller width.'
MSG_REPLACE = (
    'Jog Line: cannot retarget relations on that line to the first segment.')
HINT_REPLACE = (
    'Remove those relations, or pick a line replace_entity can retarget.')
MSG_NOT_READY = 'Jog Line: that line has no position this can jog yet.'
HINT_NOT_READY = 'Run again (F5) so the overlay has live coordinates, then jog.'
MSG_GONE = 'That line disappeared while the jog was written.'
HINT_GONE = 'Run again (F5) and jog once more.'
MSG_NO_PART = 'This file has no Part to edit a sketch on.'
HINT_NO_PART = (
    'Sketches belong in the part file — the one with part = Part(...) — '
    'not in an assembly.')
MSG_NO_SKETCH = 'This plane has no sketch with geometry on it yet.'
HINT_NO_SKETCH = 'Draw on the overlay first, then jog it.'
MSG_LENGTH = (
    'Jog Line: cannot retarget a length on that line to the first segment.')
MSG_EQUAL = (
    'Jog Line: cannot retarget an equal relation on that line '
    'to the first segment.')
MSG_RATIO = (
    'Jog Line: cannot retarget a length ratio on that line '
    'to the first segment.')
MSG_MIDPOINT = (
    'Jog Line: cannot retarget a midpoint on that line to the first segment.')
MSG_SYMMETRY = (
    'Jog Line: cannot retarget a symmetry axis on that line '
    'to the first segment.')
MSG_ON_CURVE = (
    'Jog Line: cannot retarget an on-curve relation on that line '
    'to the first segment.')
MSG_TANGENT = (
    'Jog Line: cannot retarget a tangent on that line to the first segment.')
MSG_POINT_LINE = (
    'Jog Line: cannot retarget a point-line distance on that line '
    'to the first segment.')
MSG_UNKNOWN = (
    'Jog Line: cannot retarget that relation on that line to the first segment.')
MSG_CONSTRUCTION = 'Jog Line: cannot jog a construction line.'
HINT_WHOLE = (
    'Remove that relation, or pick a line that only has orientation '
    'constraints.')
HINT_CONSTRUCTION = 'Remove sk.construction from that line, then jog.'
MSG_SOLVE = 'Jog Line: the jog did not solve.'
HINT_SOLVE = (
    'Change the jog width or depth, or remove a conflicting relation.')
MSG_RUN = 'Jog Line: that file could not be run after the jog.'
HINT_RUN = 'Fix the error in the file, then jog again.'
MSG_SLOT = 'Jog Line: that jog could not be written.'
HINT_SLOT = 'Check the file, then jog again.'
SUMMARY = 'Jogged a sketch line.'

HINTS = (
    'Jog Line: click a sketch line.',
    'Jog Line: click the jog start on the line.',
    'Jog Line: drag or type the width and depth.',
)

#: Whole-line kinds that must not move onto the first stub.
_ORIENTATION = frozenset({
    'parallel', 'perpendicular', 'horizontal', 'vertical', 'collinear',
})
_WHOLE = {
    'length': ('length', MSG_LENGTH),
    'equal': ('equal', MSG_EQUAL),
    'length_ratio': ('ratio', MSG_RATIO),
    'midpoint': ('midpoint', MSG_MIDPOINT),
    'symmetric': ('symmetry_axis', MSG_SYMMETRY),
    'on_curve': ('on_curve', MSG_ON_CURVE),
    'tangent': ('tangent', MSG_TANGENT),
    'equal_point_line_distance': ('point_line_distance', MSG_POINT_LINE),
    'distance': ('point_line_distance', MSG_POINT_LINE),
}


def jog_points(p0, p1, s: float, w: float, d: float):
    """Six corners of a rectangular jog, or a :class:`Refusal`.

    ``s`` is the pick parameter on ``p0→p1``. ``w`` is the along-line
    width (sign chooses the side of the pick). ``d`` is the
    perpendicular depth (sign chooses the left/right of ``p0→p1``).
    """
    try:
        a = (float(p0[0]), float(p0[1]))
        b = (float(p1[0]), float(p1[1]))
        s = float(s)
        w = float(w)
        d = float(d)
    except (TypeError, ValueError, IndexError):
        return Refusal(MSG_NOT_READY, HINT_NOT_READY, error_code='not_ready')
    if not all(math.isfinite(v) for v in (*a, *b, s, w, d)):
        return Refusal(MSG_NOT_READY, HINT_NOT_READY, error_code='not_ready')
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = math.hypot(dx, dy)
    if length < MIN_LENGTH_M:
        return Refusal(MSG_NOT_READY, HINT_NOT_READY, error_code='not_ready')
    width = abs(w)
    depth = abs(d)
    if width < MIN_LENGTH_M or depth < MIN_LENGTH_M:
        return Refusal(MSG_NO_ROOM, HINT_NO_ROOM, error_code='no_room')
    if width >= length:
        return Refusal(MSG_WIDTH, HINT_WIDTH, error_code='width_too_big')
    along0 = s * length
    along1 = along0 + w
    lo, hi = (along0, along1) if along1 >= along0 else (along1, along0)
    if lo <= MIN_LENGTH_M or hi >= length - MIN_LENGTH_M:
        return Refusal(MSG_NO_ROOM, HINT_NO_ROOM, error_code='no_room')
    ux, uy = dx / length, dy / length
    nx, ny = -uy, ux
    def at(along, off):
        return (a[0] + ux * along + nx * off,
                a[1] + uy * along + ny * off)
    pts = (
        a,
        at(lo, 0.0),
        at(lo, d),
        at(hi, d),
        at(hi, 0.0),
        b,
    )
    return pts


def jog_segments(points) -> tuple:
    """Five ``(start, end)`` pairs from the six jog corners."""
    pts = tuple(points)
    if len(pts) != 6:
        raise ValueError('jog_segments needs the six jog corners.')
    return tuple((pts[i], pts[i + 1]) for i in range(5))


def prompt_for_jog(stage: int = 0) -> str:
    """Status-bar text for the current pick / drag stage."""
    if 0 <= int(stage) < len(HINTS):
        return HINTS[int(stage)]
    return HINTS[0]


@dataclass(frozen=True)
class JogPlan:
    """A resolved rectangular jog, ready to write."""

    line: OverlayLine
    s: float
    w: float
    d: float
    points: tuple

    def to_stroke(self) -> SketchStroke:
        return SketchStroke(
            KIND_JOG_LINE,
            self.points[0],
            self.points[5],
            radius=abs(float(self.w)),
            start_angle=float(self.s),
            sweep_angle=float(self.d),
            semi_minor=float(self.w),
            points=self.points,
            source_name=self.line.write_name,
            source_lineno=int(self.line.lineno or 0),
        )


def resolve_jog(line: OverlayLine, s: float, w: float, d: float
                ) -> 'JogPlan | Refusal':
    """Six points and five segments, or why the jog cannot be built."""
    ends = _ends(line)
    if ends is None:
        return Refusal(MSG_NOT_READY, HINT_NOT_READY, error_code='not_ready')
    pts = jog_points(ends[0], ends[1], s, w, d)
    if isinstance(pts, Refusal):
        return pts
    return JogPlan(line=line, s=float(s), w=float(w), d=float(d), points=pts)


class JogSession:
    """Pick a line, pick the start, then drag or type width and depth.

    Qt-free. The draw session feeds UV and overlay entities.
    """

    def __init__(self):
        self.line: Optional[OverlayLine] = None
        self.s: Optional[float] = None
        self.w: Optional[float] = None
        self.d: Optional[float] = None
        self._typed_width: Optional[float] = None
        self.notice = None

    def reset(self) -> None:
        self.line = None
        self.s = None
        self.w = None
        self.d = None
        self._typed_width = None
        self.notice = None

    @property
    def pending(self) -> bool:
        return self.line is not None or self.notice is not None

    @property
    def stage(self) -> int:
        if self.line is None:
            return 0
        if self.s is None:
            return 1
        return 2

    @property
    def length_stage(self) -> bool:
        return self.line is not None and self.s is not None

    def cancel(self) -> bool:
        had = self.pending
        self.reset()
        return had

    def pick_line(self, entity) -> 'OverlayLine | Refusal':
        if not isinstance(entity, OverlayLine):
            self.notice = Refusal(
                MSG_NOT_LINE, HINT_NOT_LINE, error_code='not_a_line')
            return self.notice
        if _ends(entity) is None:
            self.notice = Refusal(
                MSG_NOT_READY, HINT_NOT_READY, error_code='not_ready')
            return self.notice
        self.line = entity
        self.s = None
        self.w = None
        self.d = None
        self._typed_width = None
        self.notice = None
        return entity

    def pick_start(self, uv) -> 'float | Refusal':
        if self.line is None:
            return self.pick_line(None)
        ends = _ends(self.line)
        parsed = _as_uv(uv)
        if ends is None or parsed is None:
            self.notice = Refusal(
                MSG_NOT_READY, HINT_NOT_READY, error_code='not_ready')
            return self.notice
        start, end = ends
        t = _param(parsed, start, end)
        if t is None:
            self.notice = Refusal(
                MSG_NOT_READY, HINT_NOT_READY, error_code='not_ready')
            return self.notice
        foot = _point_on(start, end, t)
        dist = math.hypot(parsed[0] - foot[0], parsed[1] - foot[1])
        if dist > HIT_M:
            self.notice = Refusal(
                MSG_START, HINT_START, error_code='not_on_line')
            return self.notice
        if t <= 0.0 or t >= 1.0:
            self.notice = Refusal(
                MSG_NO_ROOM, HINT_NO_ROOM, error_code='no_room')
            return self.notice
        self.s = float(t)
        self.w = None
        self.d = None
        self._typed_width = None
        self.notice = None
        return self.s

    def move_offset(self, uv) -> 'tuple | Refusal | None':
        if self.line is None or self.s is None:
            return None
        parsed = _as_uv(uv)
        ends = _ends(self.line)
        if parsed is None or ends is None:
            return None
        start, end = ends
        length = math.hypot(end[0] - start[0], end[1] - start[1])
        if length < MIN_LENGTH_M:
            return None
        ux = (end[0] - start[0]) / length
        uy = (end[1] - start[1]) / length
        nx, ny = -uy, ux
        origin = _point_on(start, end, self.s)
        relx = parsed[0] - origin[0]
        rely = parsed[1] - origin[1]
        self.w = relx * ux + rely * uy
        self.d = relx * nx + rely * ny
        planned = resolve_jog(self.line, self.s, self.w, self.d)
        if isinstance(planned, Refusal):
            self.notice = planned
            return planned
        self.notice = None
        return (self.w, self.d)

    def apply_number(self, value_m: float) -> 'JogPlan | Refusal | None':
        v = float(value_m)
        if not math.isfinite(v) or v < MIN_LENGTH_M:
            return Refusal(MSG_NO_ROOM, HINT_NO_ROOM, error_code='no_room')
        if self.line is None or self.s is None:
            return None
        preview = (
            self.w is not None and self.d is not None
            and abs(self.w) >= MIN_LENGTH_M
            and abs(self.d) >= MIN_LENGTH_M
        )
        if self._typed_width is None and preview:
            sign = 1.0 if self.d >= 0.0 else -1.0
            return self._commit(self.w, sign * v)
        if self._typed_width is None:
            self._typed_width = v
            self.w = v
            return None
        sign = 1.0 if (self.d or 1.0) >= 0.0 else -1.0
        return self._commit(self._typed_width, sign * v)

    def commit(self) -> 'JogPlan | Refusal':
        if self.line is None:
            return Refusal(MSG_NOT_LINE, HINT_NOT_LINE, error_code='not_a_line')
        if self.s is None:
            return Refusal(MSG_START, HINT_START, error_code='not_on_line')
        if self.w is None or self.d is None:
            return Refusal(MSG_NO_ROOM, HINT_NO_ROOM, error_code='no_room')
        return self._commit(self.w, self.d)

    def draft(self) -> Optional[SketchDraft]:
        if self.line is None:
            return None
        ends = _ends(self.line)
        if ends is None:
            return None
        if self.s is None:
            return SketchDraft('line', ends[0], ends[1])
        if self.w is None or self.d is None:
            foot = _point_on(ends[0], ends[1], self.s)
            return SketchDraft('line', ends[0], foot)
        planned = resolve_jog(self.line, self.s, self.w, self.d)
        if isinstance(planned, Refusal):
            return None
        pts = planned.points
        return SketchDraft('polygon', pts[0], pts[5], points=pts[:5])

    def _commit(self, w: float, d: float) -> 'JogPlan | Refusal':
        planned = resolve_jog(self.line, float(self.s), w, d)
        if isinstance(planned, Refusal):
            self.notice = planned
            return planned
        self.reset()
        return planned


def apply_jog(source: str, placed, line, s: float, w: float, d: float
              ) -> 'SourceEdit | Refusal':
    """Replace ``line`` with a five-segment jog. One undo step."""
    if not can_author(placed):
        name = getattr(placed, 'identifier', 'that face') if placed else 'nothing'
        return Refusal(
            f'{name} is not a planar face or reference plane a sketch '
            f'can sit on.',
            'Sit the sketch on XY, XZ, YZ, an offset of those, or a '
            'named planar face (part.plane_from_face). A cylinder has '
            'an axis, not a plane.')
    if not isinstance(line, OverlayLine):
        return Refusal(MSG_NOT_LINE, HINT_NOT_LINE, error_code='not_a_line')
    planned = resolve_jog(line, s, w, d)
    if isinstance(planned, Refusal):
        return planned
    return _write_jog(source, placed, planned)


def apply_jog_stroke(source: str, placed, stroke) -> 'SourceEdit | Refusal':
    """Write a finished :class:`SketchStroke` of kind ``jog_line``."""
    if getattr(stroke, 'kind', '') != KIND_JOG_LINE:
        return Refusal(MSG_NOT_LINE, HINT_NOT_LINE, error_code='not_a_line')
    entities = overlay_entities(source, placed)
    if isinstance(entities, Refusal):
        return entities
    line = _line_for_stroke(entities, stroke)
    if line is None:
        return Refusal(MSG_GONE, HINT_GONE, error_code='gone')
    try:
        s = float(stroke.start_angle)
        w = float(stroke.semi_minor)
        d = float(stroke.sweep_angle)
    except (TypeError, ValueError, AttributeError):
        return Refusal(MSG_NOT_READY, HINT_NOT_READY, error_code='not_ready')
    return apply_jog(source, placed, line, s, w, d)


def _write_jog(source: str, placed, planned: JogPlan) -> 'SourceEdit | Refusal':
    source0 = source
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    part = _part_name(tree)
    if part is None:
        return Refusal(MSG_NO_PART, HINT_NO_PART)
    unit, source, tree = _ensure_length_unit(source, tree)
    target = _sitting_function(tree, part, placed)
    if target is None:
        return Refusal(MSG_NO_SKETCH, HINT_NO_SKETCH)

    refreshed = overlay_lines(source, placed)
    if isinstance(refreshed, Refusal):
        return refreshed
    live = _match_line(refreshed, planned.line)
    if live is None:
        return Refusal(MSG_GONE, HINT_GONE, error_code='gone')
    if not live.start_name or not live.end_name:
        return Refusal(MSG_NOT_READY, HINT_NOT_READY, error_code='not_ready')
    planned = JogPlan(
        line=live, s=planned.s, w=planned.w, d=planned.d,
        points=planned.points,
    )

    used = reserved_sketch_names(source, target)
    used |= _module_bindings(tree)
    classified = _classify_line_relations(source, target, live)
    if isinstance(classified, Refusal):
        return classified
    refs = _line_refs(source, target, live)
    old_name = live.write_name or _assignment_at(
        source, live.lineno, 'sk.line(')
    if refs and not old_name:
        return Refusal(MSG_REPLACE, HINT_REPLACE, error_code='cannot_replace')

    wrap_first = bool(live.construction_name) and not refs
    wrap_rest = bool(live.construction_name)
    block, created, first_name = _jog_block(
        planned, unit, used, live,
        wrap_first=wrap_first, wrap_rest=wrap_rest,
    )
    fn_name = str(getattr(target, 'name', '') or '')
    if refs:
        text, call_line = _append_to_sketch(source, target, block)
        tree = ast.parse(text)
        target = _sitting_function(tree, part, placed)
        if target is None:
            return Refusal(MSG_GONE, HINT_GONE, error_code='gone')
        text, call_line = _append_to_sketch(
            text, target, [f'sk.replace_entity({old_name}, {first_name})'])
    else:
        removed = _remove_line_stmt(source, target, live)
        if isinstance(removed, Refusal):
            return removed
        tree = ast.parse(removed)
        target = _sitting_function(tree, part, placed)
        if target is None:
            return Refusal(MSG_GONE, HINT_GONE, error_code='gone')
        text, call_line = _append_to_sketch(removed, target, block)

    trial = _run_sketch(text, fn_name or str(getattr(target, 'name', '') or ''))
    if isinstance(trial, Refusal):
        return trial
    return SourceEdit(
        text=text,
        call_line=call_line,
        summary=SUMMARY,
        base=source0,
        created=created,
    )


def _jog_block(planned: JogPlan, unit: str, used: set, live: OverlayLine,
               *, wrap_first: bool, wrap_rest: bool
               ) -> tuple[list[str], tuple, str]:
    start_name = live.start_name
    end_name = live.end_name
    c, d, e, f = _next_point_names(used, 4)
    lines = [
        _point_text(c, planned.points[1], unit),
        _point_text(d, planned.points[2], unit),
        _point_text(e, planned.points[3], unit),
        _point_text(f, planned.points[4], unit),
    ]
    names = _next_names(used, 'L', 5)
    pairs = (
        (start_name, c),
        (c, d),
        (d, e),
        (e, f),
        (f, end_name),
    )
    for i, (name, (a, b)) in enumerate(zip(names, pairs)):
        lines.append(f'{name} = sk.line({a}, {b})')
        wrap = wrap_first if i == 0 else wrap_rest
        if wrap:
            cl = _next_names(used, 'CL', 1)[0]
            lines.append(f'{cl} = sk.construction({name})')
    l1, l2, l3, l4, l5 = names
    width = _length_text(abs(float(planned.w)), unit)
    depth = _length_text(abs(float(planned.d)), unit)
    stub = _length_text(_stub_length(planned), unit)
    # Shared endpoints are the coincident join; the named coincident
    # rows restate those joins so the file shows sk.coincident.
    lines.append(
        'sk.constrain('
        f'sk.coincident({l1}.end, {l2}.start), '
        f'sk.coincident({l2}.end, {l3}.start), '
        f'sk.coincident({l3}.end, {l4}.start), '
        f'sk.coincident({l4}.end, {l5}.start), '
        f'sk.parallel({l1}, {l3}), '
        f'sk.parallel({l2}, {l4}), '
        f'sk.perpendicular({l1}, {l2}), '
        f'sk.perpendicular({l3}, {l4}), '
        f'sk.collinear({l1}, {l5}), '
        f'sk.distance({start_name}, {c}) == {stub}, '
        f'sk.distance({c}, {f}) == {width}, '
        f'sk.distance({c}, {d}) == {depth})'
    )
    return lines, tuple(names), names[0]


def _stub_length(planned: JogPlan) -> float:
    p0, p_jog = planned.points[0], planned.points[1]
    return math.hypot(p_jog[0] - p0[0], p_jog[1] - p0[1])


def _classify_line_relations(source: str, func, line: OverlayLine
                             ) -> 'None | Refusal':
    """Refuse every use of the line that is not an orientation operand.

    Fail-closed: any ``ast.Name`` of the source line in the user file
    that is not the line's own definition and not a bare operand of
    ``parallel`` / ``perpendicular`` / ``horizontal`` / ``vertical`` /
    ``collinear`` refuses. Compare right-hand sides, aliases, lists,
    helper calls, and ``for`` / ``with`` / ``if`` bodies are included.
    A positively matched whole-line factory keeps its named code;
    every other site is ``unknown``.
    """
    names = _names(line)
    if not names:
        return None
    if getattr(line, 'construction_name', None):
        return Refusal(
            MSG_CONSTRUCTION, HINT_CONSTRUCTION, error_code='construction')
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return Refusal(MSG_UNKNOWN, HINT_WHOLE, error_code='unknown')
    sitting = _function_at(tree, func)
    defining = _statements_for(sitting, line, source) if sitting else []
    defined = set()
    for stmt in defining:
        if _construction_of(stmt, names):
            return Refusal(
                MSG_CONSTRUCTION, HINT_CONSTRUCTION,
                error_code='construction')
        for node in ast.walk(stmt):
            if isinstance(node, ast.Name) and node.id in names:
                defined.add(_name_loc(node))
    parents = {}
    for parent in ast.walk(tree):
        for child in ast.iter_child_nodes(parent):
            parents[id(child)] = parent
    for node in ast.walk(tree):
        if not isinstance(node, ast.Name) or node.id not in names:
            continue
        if _name_loc(node) in defined:
            continue
        kind = _operand_kind(node, parents)
        if kind in _ORIENTATION:
            continue
        mapped = _WHOLE.get(kind)
        if mapped is not None:
            code, message = mapped
            return Refusal(message, HINT_WHOLE, error_code=code)
        return Refusal(MSG_UNKNOWN, HINT_WHOLE, error_code='unknown')
    return None


def _function_at(tree, func):
    name = str(getattr(func, 'name', '') or '')
    lineno = int(getattr(func, 'lineno', 0) or 0)
    found = None
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if node.name != name:
            continue
        if lineno and int(node.lineno or 0) == lineno:
            return node
        found = node
    return found


def _name_loc(node):
    return (
        int(getattr(node, 'lineno', 0) or 0),
        int(getattr(node, 'col_offset', 0) or 0),
        int(getattr(node, 'end_lineno', 0) or 0),
        int(getattr(node, 'end_col_offset', 0) or 0),
        str(getattr(node, 'id', '') or ''),
    )


def _operand_kind(node, parents: dict) -> str:
    """``sk.<kind>(..., name, ...)`` when ``node`` is a bare operand."""
    parent = parents.get(id(node))
    if isinstance(parent, ast.keyword):
        parent = parents.get(id(parent))
    if not isinstance(parent, ast.Call):
        return ''
    if not any(arg is node for arg in parent.args) and not any(
            kw.value is node for kw in parent.keywords):
        return ''
    return _sk_method(parent)


def _line_refs(source: str, func, line: OverlayLine) -> bool:
    """True when another sitting-sketch statement names this line."""
    names = _names(line)
    if not names:
        return False
    defining = _statements_for(func, line, source)
    skip = {id(stmt) for stmt in defining}
    for stmt in func.body:
        if isinstance(stmt, ast.Return) or id(stmt) in skip:
            continue
        attributed, opaque = _name_uses(stmt)
        if (attributed | opaque | _defines(stmt)) & names:
            return True
    return False


def _remove_line_stmt(source: str, func, line: OverlayLine) -> 'str | Refusal':
    stmts = _statements_for(func, line, source)
    if not stmts:
        return Refusal(MSG_GONE, HINT_GONE, error_code='gone')
    edits = []
    seen = set()
    for stmt in stmts:
        span = _stmt_span(source, stmt)
        if span is None:
            return Refusal(MSG_GONE, HINT_GONE, error_code='gone')
        if span[0] in seen:
            continue
        seen.add(span[0])
        edits.append(span)
    text = source
    for start, end in sorted(edits, key=lambda item: item[0], reverse=True):
        text = text[:start] + text[end:]
    return text


def _run_sketch(source: str, func_name: str) -> 'None | Refusal':
    """Execute and solve a copy of the edited file. Never writes."""
    try:
        ns = execute_kenforma_source(source)
    except ReplaceError:
        return Refusal(MSG_REPLACE, HINT_REPLACE, error_code='cannot_replace')
    except Exception:
        LOG.exception('Jog Line dry-run execute failed')
        return Refusal(MSG_RUN, HINT_RUN, error_code='run_failed')
    sketch = _built_sketch(ns, func_name)
    if sketch is None:
        fn = ns.get(func_name)
        if not callable(fn):
            return Refusal(MSG_GONE, HINT_GONE, error_code='gone')
        try:
            sketch = fn()
        except ReplaceError:
            return Refusal(MSG_REPLACE, HINT_REPLACE, error_code='cannot_replace')
        except Exception:
            LOG.exception('Jog Line dry-run sketch failed')
            return Refusal(MSG_RUN, HINT_RUN, error_code='run_failed')
    try:
        result = ConstraintSolver().solve(sketch)
    except Exception:
        LOG.exception('Jog Line dry-run solve failed')
        return Refusal(MSG_SOLVE, HINT_SOLVE, error_code='did_not_solve')
    if not getattr(result, 'converged', False):
        return Refusal(MSG_SOLVE, HINT_SOLVE, error_code='did_not_solve')
    return None


def _built_sketch(ns: dict, func_name: str):
    """The sketch already registered on a Part in ``ns``, if any."""
    for obj in ns.values():
        features = getattr(obj, '_features', None)
        if not features:
            continue
        for node in features:
            params = getattr(node, 'params', None) or {}
            if getattr(node, 'kind', None) == 'sketch' \
                    and getattr(node, 'name', None) == func_name:
                return params.get('sketch')
            held = params.get('sketch')
            if held is not None and getattr(held, 'name', None) == func_name:
                return held
    return None


def jog_slot_refusal() -> Refusal:
    """Logged refusal when the Qt slot cannot write the jog."""
    return Refusal(MSG_SLOT, HINT_SLOT, error_code='slot_failed')


def _match_line(lines: Sequence, line: OverlayLine) -> Optional[OverlayLine]:
    key = getattr(line, 'key', None)
    lineno = int(getattr(line, 'lineno', 0) or 0)
    for item in lines:
        if not isinstance(item, OverlayLine):
            continue
        if key and getattr(item, 'key', None) == key:
            return item
        if lineno and int(getattr(item, 'lineno', 0) or 0) == lineno:
            return item
    return None


def _line_for_stroke(entities, stroke) -> Optional[OverlayLine]:
    lineno = int(getattr(stroke, 'source_lineno', 0) or 0)
    name = str(getattr(stroke, 'source_name', '') or '')
    for item in entities:
        if not isinstance(item, OverlayLine):
            continue
        if name and item.write_name == name:
            return item
        if lineno and int(item.lineno or 0) == lineno:
            return item
    return None


def _as_uv(uv):
    if uv is None:
        return None
    try:
        x, y = float(uv[0]), float(uv[1])
    except (TypeError, ValueError, IndexError):
        return None
    if not math.isfinite(x) or not math.isfinite(y):
        return None
    return (x, y)


def _offset_uv(line: OverlayLine, s: float, w: float, d: float):
    ends = _ends(line)
    if ends is None:
        return None
    pts = jog_points(ends[0], ends[1], s, w, d)
    if isinstance(pts, Refusal):
        return None
    return pts[2]


def hit_jog_line(uv, entities: Sequence):
    """The nearest sketch line to ``uv``, or ``None``."""
    lines = [item for item in entities if isinstance(item, OverlayLine)]
    return hit_entity(uv, lines, prefer=OverlayLine, tolerance_m=HIT_M)


__all__ = [
    'HINTS',
    'HINT_CONSTRUCTION',
    'HINT_GONE',
    'HINT_NOT_LINE',
    'HINT_NOT_READY',
    'HINT_NO_PART',
    'HINT_NO_ROOM',
    'HINT_NO_SKETCH',
    'HINT_REPLACE',
    'HINT_RUN',
    'HINT_SLOT',
    'HINT_SOLVE',
    'HINT_START',
    'HINT_WHOLE',
    'HINT_WIDTH',
    'JogPlan',
    'JogSession',
    'KIND_JOG_LINE',
    'MSG_CONSTRUCTION',
    'MSG_EQUAL',
    'MSG_GONE',
    'MSG_LENGTH',
    'MSG_MIDPOINT',
    'MSG_NOT_LINE',
    'MSG_NOT_READY',
    'MSG_NO_PART',
    'MSG_NO_ROOM',
    'MSG_NO_SKETCH',
    'MSG_ON_CURVE',
    'MSG_POINT_LINE',
    'MSG_RATIO',
    'MSG_REPLACE',
    'MSG_RUN',
    'MSG_SLOT',
    'MSG_SOLVE',
    'MSG_START',
    'MSG_SYMMETRY',
    'MSG_TANGENT',
    'MSG_UNKNOWN',
    'MSG_WIDTH',
    'SUMMARY',
    'apply_jog',
    'apply_jog_stroke',
    'hit_jog_line',
    'jog_points',
    'jog_segments',
    'jog_slot_refusal',
    'prompt_for_jog',
    'resolve_jog',
]
