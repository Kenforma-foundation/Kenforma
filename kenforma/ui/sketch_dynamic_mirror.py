"""Dynamic Mirror sketch tool: armed axis, then each stroke is mirrored.

Qt-free. The session holds the axis. Emit writes existing ``sk.*``
calls only: the source entity, the mirrored entity, and
``sk.symmetric`` for each point pair (plus ``sk.equal`` for a circle
or arc), the same constraint shape ``mirror_entities`` uses.
"""

from __future__ import annotations

import ast
import math
import re
from dataclasses import dataclass, replace
from typing import Optional

from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_draw import (
    SketchDraft, SketchStroke, midpoint_line_ends,
)
from kenforma.ui.sketch_emit import (
    SourceEdit, apply_stroke, reserved_sketch_names,
    _angle_text, _append_to_sketch, _ensure_angle_unit,
    _ensure_length_unit, _length_text, _next_names, _parse, _point_text,
    _quad_corners,
)

MSG_NON_LINE = 'Dynamic Mirror: pick a line or centerline as the axis'
STATUS_PICK = (
    'Dynamic Mirror: pick a line or centerline as the axis. Esc ends.')
STATUS_ARMED = (
    'Dynamic Mirror: axis armed. Draw a line, arc, circle, or '
    'rectangle. Esc ends.')
STATUS_ENDED = 'Dynamic Mirror ended.'
STATUS_SKIPPED = 'Dynamic Mirror: on-axis stroke, no copy.'
ACTION_TEXT = '&Dynamic Mirror'
TOOL_TIP = (
    'Dynamic Mirror: pick a line or centerline as the axis; each '
    'entity drawn after that is mirrored live.')

#: Strokes the live mode mirrors. Other tools write as usual.
MIRROR_STROKE_KINDS = frozenset({
    'line', 'centerline', 'midpoint_line',
    'circle', 'perimeter_circle',
    'arc', 'tangent_arc', 'three_point_arc',
    'rectangle', 'center_rectangle',
    'three_point_corner_rectangle', 'three_point_center_rectangle',
    'parallelogram',
})

#: Solver / kernel on-axis band, metres. Same 1 nm as
#: ``kenforma.sketch.transform._ON_AXIS_M``. A live point is on-axis
#: only when a snap hit the axis, or it sits inside this band — never
#: a fixed millimetre hit derived from ``SNAP_HIT_PX``.
ON_AXIS_M = 1e-9
_DEGENERATE_M = 1e-15
_ANGLE_EPS = 1e-12

_POINT_ASSIGN = re.compile(r'^(\w+)\s*=\s*sk\.point\(')
_NAMED_GEOM = re.compile(
    r'^(\w+)\s*=\s*sk\.(circle|arc)\(')
_BARE_GEOM = re.compile(r'^sk\.(circle|arc)\(')


@dataclass(frozen=True)
class MirrorAxis:
    """A sketch line the live mode mirrors about, in UV metres."""

    name: str
    start: tuple
    end: tuple
    construction: bool = False


class DynamicMirrorSession:
    """Armed axis for Dynamic Mirror. No Qt."""

    def __init__(self):
        self._axis: Optional[MirrorAxis] = None

    @property
    def armed(self) -> bool:
        return self._axis is not None

    @property
    def axis(self) -> Optional[MirrorAxis]:
        return self._axis

    def arm(self, entity) -> 'MirrorAxis | Refusal':
        """Hold ``entity`` as the axis, or refuse a non-line."""
        axis = axis_from_entity(entity)
        if isinstance(axis, Refusal):
            return axis
        self._axis = axis
        return axis

    def disarm(self) -> bool:
        """End the mode. True when an axis was armed."""
        if self._axis is None:
            return False
        self._axis = None
        return True


def axis_from_entity(entity) -> 'MirrorAxis | Refusal':
    """A line or centerline becomes the axis. Anything else refuses."""
    from kenforma.ui.sketch_constraint import OverlayCircle, OverlayPoint

    if entity is None:
        return Refusal(MSG_NON_LINE)
    if isinstance(entity, (OverlayPoint, OverlayCircle)):
        return Refusal(MSG_NON_LINE)
    start = getattr(entity, 'start_uv', None)
    end = getattr(entity, 'end_uv', None)
    if start is None or end is None:
        return Refusal(MSG_NON_LINE)
    try:
        sx, sy = float(start[0]), float(start[1])
        ex, ey = float(end[0]), float(end[1])
    except (TypeError, ValueError, IndexError):
        return Refusal(MSG_NON_LINE)
    if not all(math.isfinite(v) for v in (sx, sy, ex, ey)):
        return Refusal(MSG_NON_LINE)
    if math.hypot(ex - sx, ey - sy) <= _DEGENERATE_M:
        return Refusal(MSG_NON_LINE)
    name = _axis_write_name(entity)
    if not name:
        return Refusal(MSG_NON_LINE)
    construction = bool(getattr(entity, 'construction_name', '') or '')
    return MirrorAxis(
        name=name, start=(sx, sy), end=(ex, ey),
        construction=construction)


def _axis_write_name(entity) -> str:
    """Underlying line name so ``about=`` is a ``SketchLine``."""
    name = str(getattr(entity, 'name', '') or '')
    if name:
        return name
    return str(getattr(entity, 'write_name', '') or '')


def axis_frame(axis: MirrorAxis) -> tuple:
    """``(origin_xy, unit_normal)`` — same sign convention as the kernel."""
    ax, ay = float(axis.start[0]), float(axis.start[1])
    bx, by = float(axis.end[0]), float(axis.end[1])
    dx, dy = bx - ax, by - ay
    length = math.hypot(dx, dy)
    if length <= _DEGENERATE_M:
        raise ValueError('The mirror axis has no length.')
    return (ax, ay), (-dy / length, dx / length)


def reflect_uv(uv, origin, normal) -> tuple:
    x, y = float(uv[0]), float(uv[1])
    ox, oy = origin
    nx, ny = normal
    dot = (x - ox) * nx + (y - oy) * ny
    return (x - 2.0 * dot * nx, y - 2.0 * dot * ny)


def reflect_angle(angle: float, normal) -> float:
    dx, dy = math.cos(float(angle)), math.sin(float(angle))
    nx, ny = normal
    dot = dx * nx + dy * ny
    return math.atan2(dy - 2.0 * dot * ny, dx - 2.0 * dot * nx)


def distance_to_axis(uv, origin, normal) -> float:
    return abs(
        (float(uv[0]) - origin[0]) * normal[0]
        + (float(uv[1]) - origin[1]) * normal[1])


def on_axis(uv, origin, normal, tol: float = ON_AXIS_M) -> bool:
    return distance_to_axis(uv, origin, normal) <= tol


def _snap_hits_axis(snap, axis: MirrorAxis) -> bool:
    """True when ``snap`` is a hit on ``axis`` (on-curve, end, mid)."""
    if snap is None:
        return False
    names = {
        str(getattr(snap, 'line_name', '') or ''),
        str(getattr(snap, 'entity_name', '') or ''),
        str(getattr(snap, 'other_name', '') or ''),
    }
    entity = getattr(snap, 'entity', None)
    if entity is not None:
        names.add(str(getattr(entity, 'name', '') or ''))
        names.add(str(getattr(entity, 'write_name', '') or ''))
    other = getattr(snap, 'other_entity', None)
    if other is not None:
        names.add(str(getattr(other, 'name', '') or ''))
        names.add(str(getattr(other, 'write_name', '') or ''))
    names.discard('')
    return axis.name in names


def _source_snap_names(stroke: SketchStroke) -> tuple:
    """``stroke.snap_names`` aligned index for index with
    :func:`stroke_source_uvs`.

    A tangent arc names its END point (#4625), but the mirror mints only
    its centre, so its names never line up with the minted points.
    """
    if getattr(stroke, 'kind', '') == 'tangent_arc':
        return ()
    return tuple(getattr(stroke, 'snap_names', ()) or ())


def _named_axis_snap(stroke: SketchStroke, index: int, axis: MirrorAxis
                     ) -> bool:
    names = _source_snap_names(stroke)
    return index < len(names) and names[index] == axis.name


def point_on_axis(uv, axis: MirrorAxis, snap=None, *,
                  origin=None, normal=None, stroke=None, index: int = 0
                  ) -> bool:
    """On-axis from a snap to ``axis``, else solver tolerance."""
    if _snap_hits_axis(snap, axis):
        return True
    if stroke is not None and _named_axis_snap(stroke, index, axis):
        return True
    if origin is None or normal is None:
        origin, normal = axis_frame(axis)
    return on_axis(uv, origin, normal)


def snaps_for_stroke(stroke: SketchStroke, start_target=None,
                     end_target=None) -> tuple:
    """Align press/release snaps with :func:`stroke_source_uvs`."""
    uvs = stroke_source_uvs(stroke)
    if not uvs:
        return ()
    kind = getattr(stroke, 'kind', '')
    if kind in ('line', 'centerline'):
        return (start_target, end_target)
    if kind in (
            'circle', 'arc', 'tangent_arc', 'three_point_arc'):
        return (start_target,)
    aligned = [None] * len(uvs)
    aligned[0] = start_target
    if len(uvs) > 1:
        aligned[-1] = end_target
    return tuple(aligned)


def _snaps_for_uvs(uvs, snaps) -> list:
    n = len(uvs)
    if n == 0:
        return []
    if not snaps:
        return [None] * n
    seq = list(snaps)
    if len(seq) == n:
        return seq
    aligned = [None] * n
    aligned[0] = seq[0] if seq else None
    if n > 1 and len(seq) > 1:
        aligned[-1] = seq[1] if len(seq) == 2 else seq[-1]
    return aligned


def stroke_source_uvs(stroke: SketchStroke) -> list:
    """UV points ``_entity_lines`` mints for ``stroke``, in that order."""
    kind = stroke.kind
    if kind in ('line', 'centerline'):
        return [stroke.start, stroke.end]
    if kind == 'circle':
        return [stroke.start]
    if kind in ('arc', 'tangent_arc', 'three_point_arc'):
        return [stroke.start]
    if kind == 'midpoint_line':
        ends = midpoint_line_ends(stroke.start, stroke.end)
        if ends is None:
            return [stroke.start]
        return [stroke.start, ends[0], ends[1]]
    if kind == 'center_rectangle':
        from kenforma.ui.sketch_draw import center_rectangle_corners
        return [stroke.start, *center_rectangle_corners(stroke.start, stroke.end)]
    if kind == 'three_point_center_rectangle':
        corners = _quad_corners(stroke)
        if corners is None:
            return [stroke.start]
        return [stroke.start, *corners]
    if kind in (
            'rectangle', 'three_point_corner_rectangle', 'parallelogram'):
        corners = _quad_corners(stroke)
        return list(corners) if corners is not None else []
    if kind == 'perimeter_circle':
        pts = list(stroke.points or ())
        return pts if pts else [stroke.start]
    return []


def _same_arc(start, sweep, new_start, new_sweep) -> bool:
    if _full_turn(sweep) and _full_turn(new_sweep):
        return True
    if _angle_close(start, new_start) and abs(sweep - new_sweep) <= _ANGLE_EPS:
        return True
    if (_angle_close(start, new_start + new_sweep)
            and abs(sweep + new_sweep) <= _ANGLE_EPS):
        return True
    return False


def _full_turn(sweep: float) -> bool:
    if abs(sweep) <= _ANGLE_EPS:
        return False
    turns = abs(sweep) / (2.0 * math.pi)
    nearest = round(turns)
    if nearest == 0:
        return False
    return abs(abs(sweep) - nearest * 2.0 * math.pi) <= _ANGLE_EPS


def _angle_close(a, b) -> bool:
    d = (a - b) % (2.0 * math.pi)
    if d > math.pi:
        d -= 2.0 * math.pi
    return abs(d) <= _ANGLE_EPS


def stroke_on_axis(stroke: SketchStroke, axis: MirrorAxis, snaps=None
                   ) -> bool:
    """True when ``mirror_entities`` would omit this entity."""
    origin, normal = axis_frame(axis)
    pts = stroke_source_uvs(stroke)
    aligned = _snaps_for_uvs(pts, snaps)

    def _hit(uv, i):
        snap = aligned[i] if i < len(aligned) else None
        return point_on_axis(
            uv, axis, snap, origin=origin, normal=normal,
            stroke=stroke, index=i)

    kind = stroke.kind
    if kind == 'circle':
        return _hit(stroke.start, 0)
    if kind in ('arc', 'tangent_arc', 'three_point_arc'):
        if not _hit(stroke.start, 0):
            return False
        new_start = reflect_angle(stroke.start_angle, normal)
        new_sweep = -float(stroke.sweep_angle)
        return _same_arc(
            float(stroke.start_angle), float(stroke.sweep_angle),
            new_start, new_sweep)
    if not pts:
        return False
    return all(_hit(p, i) for i, p in enumerate(pts))


def axis_hatch_marks(start, end, *, ticks: int = 9, tick_m: float = 0.0015
                     ) -> tuple:
    """Perpendicular tick segments along the axis, UV metres."""
    ax, ay = float(start[0]), float(start[1])
    bx, by = float(end[0]), float(end[1])
    dx, dy = bx - ax, by - ay
    length = math.hypot(dx, dy)
    if length <= _DEGENERATE_M or ticks < 2:
        return ()
    ux, uy = dx / length, dy / length
    nx, ny = -uy, ux
    pad = length * 0.15
    span = length + 2.0 * pad
    marks = []
    for i in range(ticks):
        t = -pad + span * i / (ticks - 1)
        cx = ax + ux * t
        cy = ay + uy * t
        marks.append((
            (cx - nx * tick_m, cy - ny * tick_m),
            (cx + nx * tick_m, cy + ny * tick_m),
        ))
    return tuple(marks)


def mirror_draft(draft: SketchDraft, axis: MirrorAxis) -> Optional[SketchDraft]:
    """Ghost of an in-progress stroke across ``axis``."""
    origin, normal = axis_frame(axis)
    if stroke_on_axis(_draft_as_stroke(draft), axis):
        return None

    def reflected(uv):
        if uv is None:
            return None
        return reflect_uv(uv, origin, normal)

    kind = draft.kind
    start_angle = float(draft.start_angle)
    sweep = float(draft.sweep_angle)
    if kind in ('arc', 'tangent_arc', 'three_point_arc'):
        start_angle = reflect_angle(start_angle, normal)
        sweep = -sweep
    return SketchDraft(
        kind, reflected(draft.start), reflected(draft.end),
        mid=reflected(draft.mid),
        start_angle=start_angle, sweep_angle=sweep,
        points=tuple(reflected(p) for p in (draft.points or ())),
        n_sides=draft.n_sides, inscribed=draft.inscribed)


def _draft_as_stroke(draft: SketchDraft) -> SketchStroke:
    return SketchStroke(
        draft.kind, draft.start, draft.end,
        radius=float(getattr(draft, 'radius', 0.0) or 0.0),
        start_angle=float(draft.start_angle),
        sweep_angle=float(draft.sweep_angle),
        points=tuple(draft.points or ()),
        mid=draft.mid)


def apply_dynamic_mirror_stroke(
    source: str, placed, stroke: SketchStroke, axis, snaps=None,
) -> 'SourceEdit | Refusal':
    """Write the source stroke, its mirror, and the symmetric pairs.

    One :class:`SourceEdit`. An on-axis stroke writes the source only
    and sets :data:`STATUS_SKIPPED`.
    """
    if not isinstance(axis, MirrorAxis):
        axis = axis_from_entity(axis)
        if isinstance(axis, Refusal):
            return axis
    if stroke is None or stroke.kind not in MIRROR_STROKE_KINDS:
        return apply_stroke(source, placed, stroke)
    source_edit = apply_stroke(source, placed, stroke)
    if isinstance(source_edit, Refusal):
        return source_edit
    if stroke_on_axis(stroke, axis, snaps):
        return replace(source_edit, summary=STATUS_SKIPPED)
    return append_mirrored_stroke(
        source_edit, source, placed, stroke, axis, snaps)


def append_mirrored_stroke(
    edit: SourceEdit, original: str, placed, stroke: SketchStroke,
    axis: MirrorAxis, snaps=None,
) -> 'SourceEdit | Refusal':
    """Append the mirror entity and constraints onto ``edit``."""
    if stroke_on_axis(stroke, axis, snaps):
        return replace(edit, summary=STATUS_SKIPPED)
    tree = _parse(edit.text)
    if isinstance(tree, Refusal):
        return tree
    target = _sketch_function(tree, edit.sketch_function, edit.sketch_lineno)
    if target is None:
        return Refusal(
            'Dynamic Mirror: the sitting sketch disappeared while '
            'the mirror was written.')
    used = reserved_sketch_names(edit.text, target)
    # Diff against the source with the unit imports the stroke writer
    # adds (``, degree`` for arcs), else the import edit makes the whole
    # file look inserted and every arc refuses.
    unit, base, base_tree = _ensure_length_unit(original, ast.parse(original))
    angle_unit = unit
    if stroke.kind in ('arc', 'tangent_arc', 'three_point_arc'):
        angle_unit, base, base_tree = _ensure_angle_unit(base, base_tree)
    inserted = _inserted_text(base, edit.text)
    src_names = _point_names_in(inserted)
    uvs = stroke_source_uvs(stroke)
    if len(src_names) != len(uvs):
        return Refusal(
            'Dynamic Mirror: the source stroke did not mint the '
            'expected points.')
    origin, normal = axis_frame(axis)
    aligned = _snaps_for_uvs(uvs, snaps)
    block = []
    pairs = []
    for i, (name, uv) in enumerate(zip(src_names, uvs)):
        snap = aligned[i] if i < len(aligned) else None
        if point_on_axis(
                uv, axis, snap, origin=origin, normal=normal,
                stroke=stroke, index=i):
            pairs.append((name, name, 'on_curve'))
            continue
        image_name = _next_point_letter(used)
        block.append(_point_text(image_name, reflect_uv(uv, origin, normal), unit))
        pairs.append((name, image_name, 'symmetric'))
    if all(role == 'on_curve' for _a, _b, role in pairs):
        return replace(edit, summary=STATUS_SKIPPED)
    text = edit.text
    src_geom = None
    if stroke.kind in (
            'circle', 'arc', 'tangent_arc', 'three_point_arc',
            'perimeter_circle'):
        bound = _bind_bare_geom(text, inserted, used, stroke.kind)
        if isinstance(bound, Refusal):
            return bound
        text, src_geom = bound
    geom = _mirror_geom_lines(
        stroke, pairs, unit, angle_unit, used, origin, normal)
    if isinstance(geom, Refusal):
        return geom
    geom_lines, _ignored_src, mir_geom = geom
    constraints = []
    for src, image, role in pairs:
        if role == 'on_curve':
            constraints.append(
                f'sk.constrain(sk.on_curve({src}, {axis.name}))')
        else:
            constraints.append(
                f'sk.constrain(sk.symmetric({src}, {image}, '
                f'about={axis.name}))')
    if src_geom and mir_geom:
        constraints.append(f'sk.constrain(sk.equal({src_geom}, {mir_geom}))')
    tree = _parse(text)
    if isinstance(tree, Refusal):
        return tree
    target = _sketch_function(tree, edit.sketch_function, edit.sketch_lineno)
    if target is None:
        return Refusal(
            'Dynamic Mirror: the sitting sketch disappeared while '
            'the mirror was written.')
    text, call_line = _append_to_sketch(
        text, target, block + geom_lines + constraints)
    summary = getattr(edit, 'summary', '') or 'Sketch'
    if 'mirror' not in summary.lower():
        summary = f'{summary} (mirrored)'
    return SourceEdit(
        text=text,
        call_line=call_line,
        summary=summary,
        created=getattr(edit, 'created', ()),
        sketch_lineno=edit.sketch_lineno,
        sketch_function=edit.sketch_function,
        sketch_body_key=edit.sketch_body_key,
        base=original,
    )


def _next_point_letter(used: set[str]) -> str:
    from kenforma.ui.sketch_emit import _next_point_names
    return _next_point_names(used, 1)[0]


def _inserted_text(before: str, after: str) -> str:
    from kenforma.ui.sketch_plane_command import text_change_span
    span = text_change_span(before, after)
    if span is None:
        return ''
    return span[3]


def _point_names_in(block: str) -> list[str]:
    names = []
    for line in block.splitlines():
        match = _POINT_ASSIGN.match(line.strip())
        if match:
            names.append(match.group(1))
    return names


def _bind_bare_geom(text: str, inserted: str, used: set[str], kind: str
                    ) -> tuple[str, Optional[str]]:
    """Give a bare ``sk.circle`` / ``sk.arc`` an assignment."""
    prefix = 'C' if 'circle' in kind else 'A'
    for line in inserted.splitlines():
        stripped = line.strip()
        named = _NAMED_GEOM.match(stripped)
        if named:
            used.add(named.group(1))
            return text, named.group(1)
        if _BARE_GEOM.match(stripped):
            name = _next_names(used, prefix, 1)[0]
            indent = line[:len(line) - len(line.lstrip())]
            old = line
            new = f'{indent}{name} = {stripped}'
            if old not in text:
                return Refusal(
                    'Dynamic Mirror: the source circle or arc could '
                    'not be named for sk.equal.')
            return text.replace(old, new, 1), name
    return text, None


def _mirror_geom_lines(
    stroke: SketchStroke, pairs, unit: str, angle_unit: str,
    used: set[str], origin, normal,
) -> 'tuple[list[str], Optional[str], Optional[str]] | Refusal':
    kind = stroke.kind
    refs = [image for _src, image, _role in pairs]
    if kind in ('line', 'centerline'):
        if len(refs) < 2:
            return Refusal('Dynamic Mirror: a line needs two points.')
        if kind == 'centerline':
            line = _next_names(used, 'L', 1)[0]
            cl = _next_names(used, 'CL', 1)[0]
            return (
                [f'{line} = sk.line({refs[0]}, {refs[1]})',
                 f'{cl} = sk.construction({line})'],
                None, None)
        return ([f'sk.line({refs[0]}, {refs[1]})'], None, None)
    if kind == 'midpoint_line':
        if len(refs) < 3:
            return Refusal('Dynamic Mirror: a midpoint line needs three points.')
        line = _next_names(used, 'L', 1)[0]
        return (
            [f'{line} = sk.line({refs[1]}, {refs[2]})',
             f'sk.constrain(sk.midpoint({refs[0]}, {line}))'],
            None, None)
    if kind == 'circle':
        if not refs:
            return Refusal('Dynamic Mirror: a circle needs a centre.')
        name = _next_names(used, 'C', 1)[0]
        return (
            [f'{name} = sk.circle({refs[0]}, '
             f'{_length_text(stroke.radius, unit)})'],
            None, name)
    if kind in ('arc', 'tangent_arc', 'three_point_arc'):
        if not refs:
            return Refusal('Dynamic Mirror: an arc needs a centre.')
        name = _next_names(used, 'A', 1)[0]
        start = reflect_angle(stroke.start_angle, normal)
        sweep = -float(stroke.sweep_angle)
        return (
            [f'{name} = sk.arc({refs[0]}, '
             f'{_length_text(stroke.radius, unit)}, '
             f'{_angle_text(start, angle_unit)}, '
             f'{_angle_text(sweep, angle_unit)})'],
            None, name)
    if kind in (
            'rectangle', 'center_rectangle',
            'three_point_corner_rectangle', 'three_point_center_rectangle',
            'parallelogram'):
        corners = refs[1:] if kind in (
            'center_rectangle', 'three_point_center_rectangle') else refs
        if len(corners) < 4:
            return Refusal('Dynamic Mirror: a rectangle needs four corners.')
        lines = []
        names = _next_names(used, 'L', 4)
        for i, line_name in enumerate(names):
            a = corners[i]
            b = corners[(i + 1) % 4]
            lines.append(f'{line_name} = sk.line({a}, {b})')
        return (lines, None, None)
    if kind == 'perimeter_circle':
        if not refs:
            return Refusal('Dynamic Mirror: a perimeter circle needs a centre.')
        name = _next_names(used, 'C', 1)[0]
        return (
            [f'{name} = sk.circle({refs[0]}, '
             f'{_length_text(stroke.radius, unit)})'],
            None, name)
    return Refusal(
        f'Dynamic Mirror: {kind} is not a line, arc, circle, or rectangle.')


def _sketch_function(tree, fn_name: str, lineno: int):
    named = []
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            named.append(node)
            if fn_name and node.name == fn_name:
                return node
    if lineno:
        for node in named:
            decos = getattr(node, 'decorator_list', ()) or ()
            if decos and int(getattr(decos[0], 'lineno', 0) or 0) == int(lineno):
                return node
            if int(getattr(node, 'lineno', 0) or 0) == int(lineno):
                return node
    return named[-1] if named else None
