"""
kenforma.ui.sketch_emit
=======================
Turn a :class:`~kenforma.ui.sketch_draw.SketchStroke` into a diff in
the ``.kenforma`` file.

No Qt. This is the half of U1 item 4 that makes the gesture real: **the
viewport is an editor for the file, never a second model**, so a line
the user dragged in 3D ends as ``sk.line`` inside ``@part.sketch(...)``.
Nothing is held in memory for the file to catch up with.

Where the text goes
-------------------
A stroke on XY / XZ / YZ lands in ``@part.sketch(part.XY_plane)`` (or
XZ / YZ). An offset of those is written
``@part.sketch(part.offset_plane(part.XY_plane, offset=...))``. A
stroke on a named planar face lands in
``@part.sketch(part.plane_from_face('Boss.top'))`` — the handle, not
a guessed OCC id. The first stroke on a plane creates the decorator
and the function; the next one appends to that function, before
``return sk``.

Points are named ``A``, ``B``, … so the call reads the way the shipped
examples already do. The length unit is the one the file already
imports — ``inch`` in a part dimensioned in inches, ``mm`` otherwise —
and is added as an import when the file has neither. An arc or
ellipse also needs an angle unit (``degree``, imported when the
file has none) because ``sk.arc`` is centre-radius-sweep and
``sk.ellipse`` takes the major-axis rotation. A rectangle
or polygon is written as a closed ``sk.line`` loop — there is no
``sk.rectangle`` / ``sk.polygon`` call. A slot is two ``sk.line``
and two semicircle ``sk.arc`` calls — there is no ``sk.slot``.
A spline is ``sk.curve_points`` of the interpolation nodes
(``closed=True`` when the first was clicked again). An ellipse
is a real ``sk.ellipse`` — the kernel already has the SDF.

What it refuses
---------------
Text surgery on a file we do not understand is how an editor eats
someone's work, so this module refuses rather than guesses:

- source that does not parse;
- no ``Part`` in the file;
- a cylinder / non-planar face (kernel ``FeatureBuildError``);
- a plane this cannot name.

Every refusal names the fix, and nothing is written when one fires.
Esc never reaches here: the session drops the draft first.
"""

from __future__ import annotations

import ast
import math
from dataclasses import dataclass, replace
from typing import Optional

from kenforma.geometry.sketch_frame import SUPPORTED_SKETCH_PLANES
from kenforma.ui.dimension_drag import format_magnitude
from kenforma.ui.picking import Refusal
from kenforma.ui._source_rewrite import (
    detect_document_units,
    display_angle_unit,
    display_length_unit,
    ensure_unit_import,
    parse_source,
    python_magnitude_literal,
    quantity_text,
    resolve_bound_spelling,
    si_angle_text,
    si_length_text,
)
from kenforma.ui.sketch_draw import (
    MIN_LENGTH_M, MIN_SWEEP_RAD, SketchStroke, can_author,
    ellipse_is_writable, face_handle, plane_name, plane_offset_si,
    center_rectangle_corners, midpoint_line_ends, parallelogram_corners,
    polygon_is_writable, rectangle_corners, regular_polygon_vertices,
    slot_is_writable, slot_profile, spline_is_writable,
    three_point_center_corners, three_point_corner_corners,
)
from kenforma.ui.view_drag import _module_bindings

MSG_STROKE_KIND = (
    'That stroke is not a line, centerline, infinite line, point, '
    'circle, arc, '
    'rectangle, polygon, slot, spline, or ellipse.')
MSG_STROKE_KIND_HINT = (
    'Left-drag a line or a rectangle, click a point, click-radius '
    'a circle, click-drag a centre-radius-sweep arc, click a '
    'polygon closed on its first vertex, click-drag a slot '
    'centre-line then click the width, click a spline '
    'finished on its last vertex (or closed on its first), '
    'or click-drag a centre-major-minor ellipse.')
NOT_A_REF_PLANE = 'That plane is not a reference plane.'
NOT_A_REF_PLANE_FIX = f'Use one of: {", ".join(SUPPORTED_SKETCH_PLANES)}.'
UNBOUND_DATUM = '{name} is not a bound datum plane.'
UNBOUND_DATUM_FIX = (
    'Assign the plane in the file, or pick XY, XZ, YZ, an offset of '
    'those, or a named planar face.')

#: SI metres per named length unit. The number written is in the
#: author's unit; the stroke arrives in metres.
_M_PER_UNIT = {
    'm':    1.0,
    'meter': 1.0,
    'cm':   0.01,
    'mm':   0.001,
    'um':   1e-6,
    'inch': 0.0254,
    'in':   0.0254,
}

_LENGTH_UNITS = ('inch', 'mm', 'cm', 'm', 'in')

#: SI radians per named angle unit. Arcs are written in the file's
#: own unit so a part that already says ``degree`` keeps saying it.
_RAD_PER_UNIT = {
    'degree': math.pi / 180.0,
    'deg':    math.pi / 180.0,
    'radian': 1.0,
    'rad':    1.0,
}

_ANGLE_UNITS = ('degree', 'deg', 'radian', 'rad')


@dataclass(frozen=True)
class SourceEdit:
    """The file as it will be, and where the new lines landed.

    Line numbers are 1-based, so the editor can put the cursor on the
    ``sk.line`` / ``sk.circle`` / ``sk.arc`` it just wrote.
    """

    text:    str
    call_line: int
    summary: str = ''
    #: ``(start, end, expected, text)`` for ``KenformaEditor.replace_spans``.
    #: Empty when the caller only has the finished text.
    edits: tuple = ()
    #: The editor text this edit was built from. The window refuses
    #: when the buffer has moved on.
    base: Optional[str] = None
    #: Binding names this stroke minted (the dimension target first).
    created: tuple = ()
    #: Assignment lineno of the sketch this edit wrote, after inserts.
    sketch_lineno: int = 0
    #: Function name of that sketch, so an in-place rename re-stamps.
    sketch_function: str = ''
    #: Body fingerprint after this write, so a stroke after a rename
    #: re-stamps and does not false-refuse.
    sketch_body_key: tuple = ()


def apply_stroke(source: str, placed, stroke: SketchStroke) -> 'SourceEdit | Refusal':
    """Write ``stroke`` onto ``placed``, or say why it cannot be written."""
    if not can_author(placed):
        name = getattr(placed, 'identifier', 'that face') if placed else 'nothing'
        return Refusal(
            f'{name} is not a planar face or reference plane a sketch '
            f'can sit on.',
            'Sit the sketch on XY, XZ, YZ, an offset of those, or a '
            'named planar face (part.plane_from_face). A cylinder has '
            'an axis, not a plane.')
    if stroke is None or stroke.kind not in (
            'line', 'centerline', 'infinite_line', 'midpoint_line', 'point',
            'circle',
            'perimeter_circle', 'arc',
            'tangent_arc',
            'rectangle', 'center_rectangle', 'three_point_corner_rectangle',
            'three_point_center_rectangle', 'parallelogram',
            'polygon', 'regular_polygon', 'slot', 'spline', 'ellipse'):
        return Refusal(MSG_STROKE_KIND, MSG_STROKE_KIND_HINT)
    if stroke.kind in ('line', 'centerline', 'infinite_line', 'midpoint_line'):
        if stroke.kind == 'midpoint_line':
            ends = midpoint_line_ends(stroke.start, stroke.end)
            length = 0.0 if ends is None else _span(ends[0], ends[1])
        else:
            length = _span(stroke.start, stroke.end)
        if length < MIN_LENGTH_M:
            return Refusal(
                'That line has no length.',
                'Drag further before releasing.')
    elif stroke.kind in ('circle', 'perimeter_circle'):
        if stroke.radius < MIN_LENGTH_M:
            return Refusal(
                'That circle has no radius.',
                'Click again further from the centre.')
    elif stroke.kind in ('arc', 'tangent_arc'):
        if stroke.radius < MIN_LENGTH_M:
            return Refusal(
                'That arc has no radius.',
                'Drag from the centre to the start of the arc.')
        if abs(stroke.sweep_angle) < MIN_SWEEP_RAD:
            return Refusal(
                'That arc has no sweep.',
                'Click the end of the arc further around the centre.')
    elif stroke.kind in (
            'rectangle', 'center_rectangle', 'three_point_corner_rectangle',
            'three_point_center_rectangle', 'parallelogram'):
        if not _quad_writable(stroke):
            return Refusal(
                'That rectangle has no area.',
                _rect_refusal_fix(stroke.kind))
    elif stroke.kind == 'regular_polygon':
        pts = stroke.points or regular_polygon_vertices(
            stroke.start, stroke.end, stroke.n_sides, stroke.inscribed)
        if not polygon_is_writable(pts):
            return Refusal(
                'That regular polygon needs three or more sides and some area.',
                'Click the centre, then a vertex (inscribed) or a side '
                '(circumscribed). Type 3–32 for the side count.')
    elif stroke.kind == 'polygon':
        if not polygon_is_writable(stroke.points):
            return Refusal(
                'That polygon needs three or more sides and some area.',
                'Click at least three vertices, then click the first '
                'again to close.')
    elif stroke.kind == 'slot':
        if not slot_is_writable(stroke.start, stroke.end, stroke.radius):
            return Refusal(
                'That slot has no length or no width.',
                'Drag the two centres apart, then click off the '
                'centre-line for the half-width.')
    elif stroke.kind == 'ellipse':
        if not ellipse_is_writable(stroke.radius, stroke.semi_minor):
            return Refusal(
                'That ellipse has no area.',
                'Drag from the centre to the end of the major axis, '
                'then click off the axis for the half-width.')
    elif stroke.kind == 'point':
        pass
    else:
        if not spline_is_writable(stroke.points, stroke.closed):
            return Refusal(
                'That spline needs two or more interpolation points '
                '(three to close).',
                'Click the points the curve should pass through, then '
                'click the last again to finish or the first to close.')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree

    part = _part_name(tree)
    if part is None:
        return Refusal(
            'This file has no Part to add a sketch to.',
            'Sketches belong in the part file — the one with '
            'part = Part(...) — not in an assembly.')

    handle = face_handle(placed)
    plane = None
    offset = 0.0
    datum = ''
    if handle is None:
        plane = plane_name(placed)
        if plane in SUPPORTED_SKETCH_PLANES:
            offset = plane_offset_si(placed)
        elif can_author(placed):
            datum = str(getattr(placed, 'identifier', '') or '').strip()
            if not datum:
                return Refusal(NOT_A_REF_PLANE, NOT_A_REF_PLANE_FIX)
        else:
            return Refusal(
                f'{plane!r} is not a reference plane.',
                f'Use one of: {", ".join(SUPPORTED_SKETCH_PLANES)}.')

    source0 = source
    unit, source, tree = _ensure_length_unit(source, tree)
    angle_unit = unit
    if stroke.kind in ('arc', 'tangent_arc', 'slot', 'ellipse'):
        angle_unit, source, tree = _ensure_angle_unit(source, tree)

    slot = getattr(placed, 'context_slot', '') or ''
    pinned_line = int(getattr(placed, 'sketch_lineno', 0) or 0)
    if pinned_line:
        lookup = placed
        if source != source0:
            mapped = _map_lineno(source0, source, pinned_line)
            if mapped:
                try:
                    lookup = replace(placed, sketch_lineno=mapped)
                except TypeError:
                    lookup = placed
        target = _pinned_function(tree, part, lookup)
        if target is None:
            from kenforma.ui.sketch_dof import SITTING_GONE, SITTING_GONE_FIX
            return Refusal(SITTING_GONE, SITTING_GONE_FIX)
        if handle is not None:
            plane_expr = f'{part}.plane_from_face({handle!r})'
            where = handle
        elif datum:
            plane_expr = _datum_plane_expr(
                tree, part, datum,
                registered=bool(getattr(placed, 'datum_registered', False)))
            if isinstance(plane_expr, Refusal):
                return plane_expr
            where = datum
        else:
            plane_expr = _plane_expression(part, plane, offset, unit)
            where = plane
    elif handle is not None:
        plane_expr = f'{part}.plane_from_face({handle!r})'
        where = handle
        # Host face ids live on the parent. When a context slot is
        # set, reuse the child's context[slot] function only.
        target = (
            None if slot else
            _last_matching_face_sketch(tree, part, handle))
    elif datum:
        plane_expr = _datum_plane_expr(
            tree, part, datum,
            registered=bool(getattr(placed, 'datum_registered', False)))
        if isinstance(plane_expr, Refusal):
            return plane_expr
        where = datum
        target = _last_matching_datum_sketch(tree, part, datum)
    else:
        plane_expr = _plane_expression(part, plane, offset, unit)
        where = plane
        target = _last_matching_sketch(tree, part, plane, offset)
    context_expr = _context_plane_expr(part, placed)
    if context_expr:
        plane_expr = context_expr
        # In-context children write context['slot'], not the host face
        # id. Reuse that function; a second stroke must not mint
        # sketch_2. A pin wins over last-on-slot (#3373 B5).
        if not pinned_line:
            context_fn = _last_matching_context_sketch(tree, part, slot)
            if context_fn is not None:
                target = context_fn

    names = reserved_sketch_names(source, target) if target is not None else set()
    names |= _module_bindings(tree)
    if stroke.kind == 'tangent_arc':
        prepared = _prepare_tangent_arc(source, target, stroke, names)
        if isinstance(prepared[0], Refusal):
            return prepared[0]
        source, target, names, stroke = prepared[1:]
    block, created = _entity_lines(stroke, unit, names, angle_unit)
    if target is None:
        fn = _fresh_function_name(tree)
        text, call_line = _insert_new_sketch(
            source, tree, part, plane_expr, fn, block)
    else:
        text, call_line = _append_to_sketch(source, target, block)
    lineno = _assignment_lineno(target) if target is not None else 0
    fn_name = (
        str(getattr(target, 'name', '') or '') if target is not None else '')
    return SourceEdit(
        text=text,
        call_line=call_line,
        summary=_summary(stroke, where, offset),
        created=created,
        sketch_lineno=lineno,
        sketch_function=fn_name,
        sketch_body_key=_body_key_after_write(text, lineno),
    )


def apply_line(source: str, placed, start, end) -> 'SourceEdit | Refusal':
    """Convenience: a line from ``start`` to ``end`` (sketch UV, SI)."""
    return apply_stroke(source, placed, SketchStroke('line', start, end))


def apply_circle(source: str, placed, centre, radius: float
                 ) -> 'SourceEdit | Refusal':
    """Convenience: a circle at ``centre`` with SI ``radius``."""
    end = (centre[0] + float(radius), centre[1])
    return apply_stroke(
        source, placed, SketchStroke('circle', centre, end, float(radius)))


def apply_perimeter_circle(source: str, placed, stroke: SketchStroke, *,
                           link: bool = True, checker=None
                           ) -> 'SourceEdit | Refusal':
    """Write a perimeter circle; snap relations go through ``check_snap_link``.

    ``link=False`` or a failed DOF / over-define check drops the snap
    relations and writes the geometry only, the same gate snapped
    Line uses. An over-define sets ``SourceEdit.summary`` to
    ``SNAP_OVERDEFINE_STATUS`` so the window can show that status.
    """
    from kenforma.ui.sketch_snap import (
        SNAP_OVERDEFINE_STATUS, LinkCheck, check_snap_link,
    )

    names = tuple(getattr(stroke, 'snap_names', ()) or ())
    if not link or not any(names):
        if not link and any(names):
            stroke = replace(stroke, snap_kinds=(), snap_names=())
        return apply_stroke(source, placed, stroke)
    linked = apply_stroke(source, placed, stroke)
    if not isinstance(linked, SourceEdit):
        return linked
    try:
        verdict = (checker or check_snap_link)(linked.text, placed)
    except Exception:
        verdict = LinkCheck(linked=False, overdefined=True)
    if getattr(verdict, 'linked', False):
        return linked
    dropped = apply_stroke(
        source, placed, replace(stroke, snap_kinds=(), snap_names=()))
    if (isinstance(dropped, SourceEdit)
            and getattr(verdict, 'overdefined', False)):
        return replace(dropped, summary=SNAP_OVERDEFINE_STATUS)
    return dropped


def apply_arc(source: str, placed, centre, radius: float,
              start_angle: float, sweep_angle: float
              ) -> 'SourceEdit | Refusal':
    """Convenience: a centre-radius-sweep arc (angles in radians)."""
    end = (
        float(centre[0]) + float(radius) * math.cos(
            float(start_angle) + float(sweep_angle)),
        float(centre[1]) + float(radius) * math.sin(
            float(start_angle) + float(sweep_angle)),
    )
    return apply_stroke(
        source, placed,
        SketchStroke('arc', centre, end, float(radius),
                     float(start_angle), float(sweep_angle)))


def apply_rectangle(source: str, placed, start, end
                    ) -> 'SourceEdit | Refusal':
    """Convenience: opposite corners of an axis-aligned rectangle."""
    return apply_stroke(source, placed, SketchStroke('rectangle', start, end))


def apply_center_rectangle(source: str, placed, centre, corner
                           ) -> 'SourceEdit | Refusal':
    """Convenience: a centre rectangle from centre and a corner (SI)."""
    return apply_stroke(
        source, placed, SketchStroke('center_rectangle', centre, corner))


def apply_regular_polygon(source: str, placed, centre, pointer, n: int = 6,
                          inscribed: bool = True
                          ) -> 'SourceEdit | Refusal':
    """Convenience: a regular N-gon about ``centre`` (SI metres)."""
    pts = regular_polygon_vertices(centre, pointer, n, inscribed)
    radius = math.hypot(
        float(pointer[0]) - float(centre[0]),
        float(pointer[1]) - float(centre[1]))
    return apply_stroke(
        source, placed,
        SketchStroke(
            'regular_polygon', centre, pointer, radius, points=pts,
            n_sides=n, inscribed=inscribed))


def apply_polygon(source: str, placed, points) -> 'SourceEdit | Refusal':
    """Convenience: a closed N-gon from sketch-UV vertices (SI metres)."""
    pts = tuple((float(p[0]), float(p[1])) for p in points)
    start = pts[0] if pts else (0.0, 0.0)
    end = pts[-1] if pts else (0.0, 0.0)
    return apply_stroke(
        source, placed, SketchStroke('polygon', start, end, points=pts))


def apply_slot(source: str, placed, c1, c2, radius: float
               ) -> 'SourceEdit | Refusal':
    """Convenience: a slot from two centres and a half-width (SI metres)."""
    return apply_stroke(
        source, placed,
        SketchStroke('slot', c1, c2, float(radius)))


def apply_spline(source: str, placed, points, closed: bool = False
                 ) -> 'SourceEdit | Refusal':
    """Convenience: an interpolation spline from sketch-UV nodes (SI)."""
    pts = tuple((float(p[0]), float(p[1])) for p in points)
    start = pts[0] if pts else (0.0, 0.0)
    end = pts[-1] if pts else (0.0, 0.0)
    return apply_stroke(
        source, placed,
        SketchStroke('spline', start, end, points=pts, closed=bool(closed)))


def apply_ellipse(source: str, placed, centre, semi_major: float,
                  semi_minor: float, angle: float = 0.0
                  ) -> 'SourceEdit | Refusal':
    """Convenience: a centre / semi-axes ellipse (angle in radians)."""
    end = (
        float(centre[0]) + float(semi_major) * math.cos(float(angle)),
        float(centre[1]) + float(semi_major) * math.sin(float(angle)),
    )
    return apply_stroke(
        source, placed,
        SketchStroke('ellipse', centre, end, float(semi_major),
                     float(angle), semi_minor=float(semi_minor)))


DEFAULT_FONT = 'DejaVu Sans'
DEFAULT_TEXT_HEIGHT_M = 0.005
TEXT_FONTS = ('DejaVu Sans', 'DejaVu Sans Bold')
HINT_EMPTY_TEXT = 'Type the sketch text.'
HINT_TEXT_HEIGHT = 'Enter a height greater than zero.'
HINT_TEXT_ALONG = 'Pick a sketch line, arc, circle, or spline.'


def text_call_source(params) -> str:
    """Qt-free ``sk.text(...)`` line in the document's length unit."""
    unit = str(params.get('unit') or 'mm')
    if unit not in _M_PER_UNIT:
        unit = 'mm'
    content = params.get('text')
    if not isinstance(content, str):
        content = '' if content is None else str(content)
    at = params.get('at') or (0.0, 0.0)
    x = _length_text(float(at[0]), unit)
    y = _length_text(float(at[1]), unit)
    height = _length_text(float(params.get('height') or 0.0), unit)
    args = [repr(content), f'at=({x}, {y})', f'height={height}']
    font = params.get('font') or DEFAULT_FONT
    if font and font != DEFAULT_FONT:
        args.append(f'font={font!r}')
    angle = params.get('angle', 0)
    try:
        angle_deg = float(angle or 0.0)
    except (TypeError, ValueError):
        angle_deg = 0.0
    if abs(angle_deg) > 1e-12:
        args.append(f'angle={format_magnitude(angle_deg)}')
    along = params.get('along')
    if along not in (None, ''):
        args.append(f'along={_along_ref(along)}')
    if params.get('construction'):
        args.append('construction=True')
    name = params.get('name')
    if name:
        args.append(f'name={name!r}')
    return f'sk.text({", ".join(args)})'


def _along_ref(along) -> str:
    if isinstance(along, str) and along.isidentifier():
        return along
    return repr(along)


def refuse_text_params(params, sketch=None):
    """Pinned kernel refusals for empty text, height ≤ 0, and a non-curve along."""
    from kenforma.sketch._entities_text import MSG_ALONG, MSG_EMPTY, MSG_HEIGHT

    content = params.get('text') if params is not None else None
    if not isinstance(content, str) or content == '':
        return Refusal(MSG_EMPTY, HINT_EMPTY_TEXT)
    try:
        height = float(params.get('height') or 0.0)
    except (TypeError, ValueError):
        return Refusal(MSG_HEIGHT, HINT_TEXT_HEIGHT)
    if not math.isfinite(height) or height <= 0.0:
        return Refusal(MSG_HEIGHT, HINT_TEXT_HEIGHT)
    along = None if params is None else params.get('along')
    if along not in (None, ''):
        if sketch is not None:
            from kenforma.sketch._entities_text import resolve_along
            try:
                resolve_along(along, sketch)
            except ValueError as exc:
                return Refusal(str(exc), HINT_TEXT_ALONG)
        elif _along_looks_like_point(along):
            return Refusal(MSG_ALONG, HINT_TEXT_ALONG)
    return None


def _along_looks_like_point(along) -> bool:
    from kenforma.sketch._entities_geom import SketchPoint

    if isinstance(along, SketchPoint):
        return True
    kind = str(getattr(along, 'kind', '') or '').lower()
    type_name = type(along).__name__
    if type_name in ('OverlayPoint', 'SketchPoint') or kind == 'point':
        return True
    return False


def apply_text(source: str, placed, params) -> 'SourceEdit | Refusal':
    """Write one ``sk.text(...)`` into the sitting sketch."""
    original = source
    live = _live_sitting_sketch(source, placed)
    refused = refuse_text_params(params, sketch=live)
    if refused is not None:
        return refused
    prepared = _prepare_sketch_write(source, placed)
    if isinstance(prepared, Refusal):
        return prepared
    source, tree, part, unit, target, plane_expr, where, _offset = prepared
    if live is None and target is not None:
        live = _live_function_sketch(source, target)
        refused = refuse_text_params(params, sketch=live)
        if refused is not None:
            return refused
    payload = dict(params)
    payload['unit'] = unit
    block = [text_call_source(payload)]
    if target is None:
        fn = _fresh_function_name(tree)
        text, call_line = _insert_new_sketch(
            source, tree, part, plane_expr, fn, block)
        lineno = 0
        fn_name = fn
    else:
        text, call_line = _append_to_sketch(source, target, block)
        lineno = _assignment_lineno(target)
        fn_name = str(getattr(target, 'name', '') or '')
    shown = str(payload.get('text') or '')
    if len(shown) > 16:
        shown = shown[:13] + '...'
    summary = f'Drew text {shown!r} on {where}.'
    return SourceEdit(
        text=text,
        call_line=call_line,
        summary=summary,
        created=(),
        sketch_lineno=lineno,
        sketch_function=fn_name,
        sketch_body_key=_body_key_after_write(text, lineno),
        base=original,
    )


def apply_text_edit(source: str, placed, entity, params
                    ) -> 'SourceEdit | Refusal':
    """Replace one existing ``sk.text`` statement in place."""
    live = _live_sitting_sketch(source, placed)
    refused = refuse_text_params(params, sketch=live)
    if refused is not None:
        return refused
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    part = _part_name(tree)
    if part is None:
        return Refusal(
            'This file has no Part to edit a sketch in.',
            'Sketches belong in the part file — the one with '
            'part = Part(...) — not in an assembly.')
    from kenforma.ui.sketch_constraint import _sitting_function

    target = _sitting_function(tree, part, placed)
    if target is None:
        from kenforma.ui.sketch_dof import SITTING_GONE, SITTING_GONE_FIX
        return Refusal(SITTING_GONE, SITTING_GONE_FIX)
    stmt = _text_statement(target, entity)
    if stmt is None:
        return Refusal(
            'That sketch text is no longer in the file.',
            'Run again (F5) and double-click the text.')
    source0 = source
    unit, source, tree = _ensure_length_unit(source, tree)
    if source != source0:
        shift = source.count('\n') - source0.count('\n')
        # Imports were inserted above the sketch. Re-find the statement.
        target = _sitting_function(tree, part, placed)
        if target is None:
            from kenforma.ui.sketch_dof import SITTING_GONE, SITTING_GONE_FIX
            return Refusal(SITTING_GONE, SITTING_GONE_FIX)
        stmt = _text_statement(target, entity, lineno_shift=shift)
        if stmt is None:
            return Refusal(
                'That sketch text is no longer in the file.',
                'Run again (F5) and double-click the text.')
    payload = dict(params)
    payload['unit'] = unit
    bound, call = _text_bound_call(stmt)
    orig_name = ''
    for kw in getattr(call, 'keywords', ()) or ():
        if kw.arg == 'name':
            orig_name = _constant_str(kw.value) or ''
            break
    if bound:
        payload.pop('name', None)
    elif orig_name:
        payload['name'] = orig_name
    else:
        payload.pop('name', None)
    call_src = text_call_source(payload)
    line = f'{bound} = {call_src}' if bound else call_src
    indent = _body_indent(source, target)
    start = stmt.lineno - 1
    end = stmt.end_lineno or stmt.lineno
    lines = source.splitlines()
    new = lines[:start] + [indent + line] + lines[end:]
    text = _join(source, new)
    lineno = _assignment_lineno(target)
    return SourceEdit(
        text=text,
        call_line=start + 1,
        summary='Edited sketch text.',
        created=(),
        sketch_lineno=lineno,
        sketch_function=str(getattr(target, 'name', '') or ''),
        sketch_body_key=_body_key_after_write(text, lineno),
    )


def _text_bound_call(stmt):
    if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 \
            and isinstance(stmt.targets[0], ast.Name):
        return stmt.targets[0].id, stmt.value
    if isinstance(stmt, ast.Expr):
        return '', stmt.value
    return '', None


def _is_sk_text(node) -> bool:
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == 'sk'
        and node.func.attr == 'text'
    )


def _text_statement(func_node, entity, *, lineno_shift: int = 0):
    want_line = int(getattr(entity, 'lineno', 0) or 0) + int(lineno_shift)
    want_name = str(getattr(entity, 'name', '') or getattr(
        entity, 'write_name', '') or '')
    found = None
    for stmt in func_node.body:
        bound, call = _text_bound_call(stmt)
        if not _is_sk_text(call):
            continue
        name = bound
        for kw in call.keywords:
            if kw.arg == 'name' and isinstance(kw.value, ast.Constant) \
                    and isinstance(kw.value.value, str):
                name = kw.value.value
                break
        if want_line and int(getattr(call, 'lineno', 0) or 0) == want_line:
            return stmt
        if want_name and name == want_name:
            found = stmt
    return found


# ── Conic… / Parabola… (Ctrl+K form, l39_281) ─────────────────────────────────

#: Plain refusals shared by the Conic… / Parabola… form and the emitter.
CONIC_SAME_ENDS = 'Start and end must be different points.'
CONIC_COLLINEAR = (
    "The apex can't sit on the straight line through start and end.")
CONIC_RHO = 'Rho must be between 0.01 and 0.99.'
PARABOLA_SAME_FOCUS = 'Focus and vertex must be different points.'
PARABOLA_SAME_ENDS = 'Start and end distances must be different.'
#: Rho limits of the form's spin box (the kernel takes 0 < rho < 1).
CONIC_RHO_MIN = 0.01
CONIC_RHO_MAX = 0.99


def refuse_conic(start_uv, end_uv, apex_uv, rho) -> 'Refusal | None':
    """Why these SI points / rho can't make a conic, else ``None``."""
    from kenforma.sketch._conic import conic_is_collinear
    if _span(start_uv, end_uv) < MIN_LENGTH_M:
        return Refusal(CONIC_SAME_ENDS)
    if conic_is_collinear(start_uv, apex_uv, end_uv, tol=MIN_LENGTH_M):
        return Refusal(CONIC_COLLINEAR)
    value = float(rho)
    if not (math.isfinite(value)
            and CONIC_RHO_MIN - 1e-12 <= value <= CONIC_RHO_MAX + 1e-12):
        return Refusal(CONIC_RHO)
    return None


def refuse_parabola(focus_uv, vertex_uv, start_u, end_u) -> 'Refusal | None':
    """Why these SI inputs can't make a parabola, else ``None``."""
    if _span(focus_uv, vertex_uv) < MIN_LENGTH_M:
        return Refusal(PARABOLA_SAME_FOCUS)
    if abs(float(end_u) - float(start_u)) < MIN_LENGTH_M:
        return Refusal(PARABOLA_SAME_ENDS)
    return None


def parabola_end_points(focus_uv, vertex_uv, start_u, end_u) -> tuple:
    """SI ends at signed distances from the axis (+ left of vertex→focus)."""
    from kenforma.sketch._conic import parabola_eval
    return (parabola_eval(focus_uv, vertex_uv, float(start_u)),
            parabola_eval(focus_uv, vertex_uv, float(end_u)))


def _picked_point_binding(target, ref: str) -> str:
    """Source text for a picked point, or ``''`` to write a new point.

    ``'origin'`` is ``sk.origin``. Another name is used only when the
    sitting sketch function binds it as ``NAME = sk.point(...)``; a
    point minted by a fillet, a renamed point, or a point in a sketch
    that is not written yet seeds coordinates only.
    """
    ref = str(ref or '')
    if not ref:
        return ''
    if ref == 'origin':
        return 'sk.origin'
    if target is None:
        return ''
    for node in ast.walk(target):
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        name = node.targets[0]
        call = node.value
        if (isinstance(name, ast.Name) and name.id == ref
                and isinstance(call, ast.Call)
                and isinstance(call.func, ast.Attribute)
                and call.func.attr == 'point'):
            return ref
    return ''


def picked_point_reference(source: str, placed, ref: str) -> str:
    """Source text a picked point is written as, or ``''`` (coordinates)."""
    if str(ref or '') == 'origin':
        return 'sk.origin'
    prepared = _prepare_sketch_write(source, placed)
    if isinstance(prepared, Refusal):
        return ''
    return _picked_point_binding(prepared[4], ref)

def _shape_write(source: str, placed, points, call) -> 'SourceEdit | Refusal':
    """Shared Conic / Parabola write: points first, then ``call(refs)``.

    ``points`` is ``((ref, uv_si), ...)``. A ref that resolves through
    :func:`_picked_point_binding` is used as is; every other point is
    written as a new ``sk.point`` so the kernel gets SketchPoints.
    """
    original = source
    prepared = _prepare_sketch_write(source, placed)
    if isinstance(prepared, Refusal):
        return prepared
    source, tree, part, unit, target, plane_expr, where, _offset = prepared
    names = reserved_sketch_names(source, target) if target is not None else set()
    names |= _module_bindings(tree)
    block: list[str] = []
    refs: list[str] = []
    for ref, uv in points:
        text = _picked_point_binding(target, ref)
        if not text:
            text = _next_point_names(names, 1)[0]
            block.append(_point_text(text, uv, unit))
        refs.append(text)
    line, noun = call(refs, unit)
    block.append(line)
    if target is None:
        fn = _fresh_function_name(tree)
        text, call_line = _insert_new_sketch(
            source, tree, part, plane_expr, fn, block)
        lineno = 0
        fn_name = fn
    else:
        text, call_line = _append_to_sketch(source, target, block)
        lineno = _assignment_lineno(target)
        fn_name = str(getattr(target, 'name', '') or '')
    return SourceEdit(
        text=text,
        call_line=call_line,
        summary=f'Drew a {noun} on {where}.',
        created=(),
        sketch_lineno=lineno,
        sketch_function=fn_name,
        sketch_body_key=_body_key_after_write(text, lineno),
        base=original,
    )


def apply_conic(source: str, placed, start, end, apex, rho: float = 0.5
                ) -> 'SourceEdit | Refusal':
    """Write one ``sk.conic(start, end, apex, rho=...)``.

    ``start`` / ``end`` / ``apex`` are ``(ref, uv)`` with ``uv`` in SI
    sketch coordinates; ``ref`` is a picked point's name or ``''``.
    """
    refused = refuse_conic(start[1], end[1], apex[1], rho)
    if refused is not None:
        return refused

    def call(refs, _unit):
        return (f'sk.conic({refs[0]}, {refs[1]}, {refs[2]}, '
                f'rho={float(rho):.10g})', 'conic')

    return _shape_write(source, placed, (start, end, apex), call)


def apply_parabola(source: str, placed, focus, vertex, start_u: float,
                   end_u: float) -> 'SourceEdit | Refusal':
    """Write one ``sk.parabola(focus, vertex, start, end)``.

    ``focus`` / ``vertex`` are ``(ref, uv)`` in SI. The ends are new
    points on the curve at signed SI distances from the axis, so they
    sit on the parabola by construction.
    """
    refused = refuse_parabola(focus[1], vertex[1], start_u, end_u)
    if refused is not None:
        return refused
    p0, p1 = parabola_end_points(focus[1], vertex[1], start_u, end_u)

    def call(refs, _unit):
        return (f'sk.parabola({refs[0]}, {refs[1]}, {refs[2]}, {refs[3]})',
                'parabola')

    return _shape_write(
        source, placed, (focus, vertex, ('', p0), ('', p1)), call)


_LINKED_NOUNS = {
    'intersection_curve': 'intersection curve',
    'silhouette': 'silhouette',
    'face_curves': 'face curve',
}


def linked_curve_call(kind, ident, params=None) -> str:
    """One ``sk.<kind>('<ident>')`` line; Face Curves adds ``u=`` / ``v=``."""
    if kind == 'face_curves':
        counts = dict(params or {})
        u = int(counts.get('u', 1))
        v = int(counts.get('v', 1))
        return f'sk.{kind}({ident!r}, u={u}, v={v})'
    return f'sk.{kind}({ident!r})'


def apply_linked_curve(source: str, placed, kind, ident, params=None
                       ) -> 'SourceEdit | Refusal':
    """Write one linked intersection, silhouette or face-curves call.

    ``kind`` is ``intersection_curve``, ``silhouette`` or
    ``face_curves``. ``ident`` is the source body name (a named face for
    ``face_curves``, with ``params`` ``{'u': n, 'v': m}``). Points are
    empty: ``_shape_write`` only appends the call into the sitting
    sketch.
    """

    def call(_refs, _unit):
        return (linked_curve_call(kind, ident, params), _LINKED_NOUNS[kind])

    edit = _shape_write(source, placed, (), call)
    if isinstance(edit, SourceEdit) and kind == 'intersection_curve':
        edit = replace(
            edit,
            summary=edit.summary.replace(
                'Drew a intersection curve', 'Drew an intersection curve', 1),
        )
    return edit


def _prepare_sketch_write(source: str, placed):
    """Sitting-sketch target for a source write, or a Refusal."""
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
            'This file has no Part to add a sketch to.',
            'Sketches belong in the part file — the one with '
            'part = Part(...) — not in an assembly.')
    handle = face_handle(placed)
    plane = None
    offset = 0.0
    datum = ''
    if handle is None:
        plane = plane_name(placed)
        if plane in SUPPORTED_SKETCH_PLANES:
            offset = plane_offset_si(placed)
        elif can_author(placed):
            datum = str(getattr(placed, 'identifier', '') or '').strip()
            if not datum:
                return Refusal(NOT_A_REF_PLANE, NOT_A_REF_PLANE_FIX)
        else:
            return Refusal(
                f'{plane!r} is not a reference plane.',
                f'Use one of: {", ".join(SUPPORTED_SKETCH_PLANES)}.')
    source0 = source
    unit, source, tree = _ensure_length_unit(source, tree)
    slot = getattr(placed, 'context_slot', '') or ''
    pinned_line = int(getattr(placed, 'sketch_lineno', 0) or 0)
    if pinned_line:
        lookup = placed
        if source != source0:
            mapped = _map_lineno(source0, source, pinned_line)
            if mapped:
                try:
                    lookup = replace(placed, sketch_lineno=mapped)
                except TypeError:
                    lookup = placed
        target = _pinned_function(tree, part, lookup)
        if target is None:
            from kenforma.ui.sketch_dof import SITTING_GONE, SITTING_GONE_FIX
            return Refusal(SITTING_GONE, SITTING_GONE_FIX)
        if handle is not None:
            plane_expr = f'{part}.plane_from_face({handle!r})'
            where = handle
        elif datum:
            plane_expr = _datum_plane_expr(
                tree, part, datum,
                registered=bool(getattr(placed, 'datum_registered', False)))
            if isinstance(plane_expr, Refusal):
                return plane_expr
            where = datum
        else:
            plane_expr = _plane_expression(part, plane, offset, unit)
            where = plane
    elif handle is not None:
        plane_expr = f'{part}.plane_from_face({handle!r})'
        where = handle
        target = (
            None if slot else
            _last_matching_face_sketch(tree, part, handle))
    elif datum:
        plane_expr = _datum_plane_expr(
            tree, part, datum,
            registered=bool(getattr(placed, 'datum_registered', False)))
        if isinstance(plane_expr, Refusal):
            return plane_expr
        where = datum
        target = _last_matching_datum_sketch(tree, part, datum)
    else:
        plane_expr = _plane_expression(part, plane, offset, unit)
        where = plane
        target = _last_matching_sketch(tree, part, plane, offset)
    context_expr = _context_plane_expr(part, placed)
    if context_expr:
        plane_expr = context_expr
        if not pinned_line:
            context_fn = _last_matching_context_sketch(tree, part, slot)
            if context_fn is not None:
                target = context_fn
    return source, tree, part, unit, target, plane_expr, where, offset


def _live_sitting_sketch(source: str, placed):
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return None
    part = _part_name(tree)
    if part is None:
        return None
    from kenforma.ui.sketch_constraint import _sitting_function

    target = _sitting_function(tree, part, placed)
    return _live_function_sketch(source, target)


def _live_function_sketch(source: str, func_node):
    if func_node is None:
        return None
    try:
        from kenforma.units import execute_kenforma_source
        ns = execute_kenforma_source(source)
    except Exception:
        return None
    fn = ns.get(getattr(func_node, 'name', None))
    if not callable(fn):
        return None
    try:
        return fn()
    except Exception:
        return None


def open_sketch(source: str, placed) -> 'SourceEdit | Refusal':
    """Insert an empty sketch on ``placed``. No stroke.

    A reference plane becomes ``@part.sketch(part.XY_plane)`` (or XZ /
    YZ, or ``offset_plane`` of those). A named planar face becomes
    ``@part.sketch(part.plane_from_face('Box.top'))`` — the handle
    ``face_handle`` already carries, which is the occurrence-keyed
    public name when the caller resolved one. The function is empty
    apart from ``return sk``. ``@part.sketch`` evaluates its plane
    argument when the module runs, so a later rebuild resolves the
    same face again.
    """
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
            'This file has no Part to add a sketch to.',
            'Sketches belong in the part file — the one with '
            'part = Part(...) — not in an assembly.')

    handle = face_handle(placed)
    if handle is not None:
        plane_expr = f'{part}.plane_from_face({handle!r})'
        where = handle
    else:
        plane = plane_name(placed)
        if plane in SUPPORTED_SKETCH_PLANES:
            offset = plane_offset_si(placed)
            unit = 'mm'
            if abs(offset) >= 1e-12:
                unit, source, tree = _ensure_length_unit(source, tree)
            plane_expr = _plane_expression(part, plane, offset, unit)
            where = plane if abs(offset) < 1e-12 else f'offset {plane}'
        else:
            datum = str(getattr(placed, 'identifier', '') or '').strip()
            if not datum:
                return Refusal(
                    f'{plane!r} is not a reference plane.',
                    f'Use one of: {", ".join(SUPPORTED_SKETCH_PLANES)}.')
            plane_expr = _datum_plane_expr(
                tree, part, datum,
                registered=bool(getattr(placed, 'datum_registered', False)))
            if isinstance(plane_expr, Refusal):
                return plane_expr
            where = datum
    context_expr = _context_plane_expr(part, placed)
    if context_expr:
        plane_expr = context_expr

    fn = _fresh_function_name(tree)
    text, call_line = _insert_new_sketch(
        source, tree, part, plane_expr, fn, [])
    return SourceEdit(
        text=text,
        call_line=call_line,
        summary=f'Sketch on {where}.',
    )


# ── Reading the file ──────────────────────────────────────────────────────────

def _parse(source: str):
    try:
        return ast.parse(source)
    except SyntaxError as exc:
        return Refusal(
            f'{exc.msg} on line {exc.lineno} of this file.',
            'The sketch cannot be placed in source that does not parse. '
            'Fix the error and run again (F5).')


def _part_name(tree) -> Optional[str]:
    """The variable holding the ``Part``."""
    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target, value = node.targets[0], node.value
        if not (isinstance(target, ast.Name) and isinstance(value, ast.Call)):
            continue
        func = value.func
        if isinstance(func, ast.Name) and func.id == 'Part':
            return target.id
        if isinstance(func, ast.Attribute) and func.attr == 'Part':
            return target.id
    return None


def _imported_names(tree) -> set[str]:
    names: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                names.add(alias.asname or alias.name)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                names.add(alias.asname or alias.name.split('.')[0])
    return names


def _last_import_line(tree) -> int:
    line = 0
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            line = max(line, node.end_lineno or node.lineno)
    return line


def _units_import_line_takes_name(node, line: str) -> bool:
    """False when appending ``, degree`` would break this units import."""
    end = node.end_lineno or node.lineno
    if end != node.lineno:
        return False
    return not any(mark in line for mark in ('#', '(', ';'))


def _ensure_length_unit(source: str, tree) -> tuple:
    """``(unit, source, tree)``, adding ``mm`` when the file has none.

    Canonical ``kenforma.units`` bindings win. Mixed mm+inch documents
    still pick inch-first for labels, matching Place/Edit forms.
    Misleading aliases are left for the caller to refuse; this helper
    keeps the 3-tuple so unlisted sketch tools keep compiling.
    """
    detected = detect_document_units(source)
    if detected.parse_error is None and detected.length_spelling:
        if resolve_bound_spelling(source, detected.length_spelling):
            return detected.length_spelling, source, tree
    if detected.parse_error is None and detected.ambiguous:
        label = display_length_unit(source)
        from kenforma.ui._source_rewrite import inspect_unit_bindings
        state = inspect_unit_bindings(source, identity_only=False)
        if not isinstance(state, Refusal):
            spelling = state.kind_to_spelling.get(label)
            if spelling:
                return spelling, source, tree
        return label, source, tree
    imported = _imported_names(tree)
    for name in _LENGTH_UNITS:
        if name in imported:
            return name, source, tree
    prepared = ensure_unit_import(source, 'mm')
    if not isinstance(prepared, Refusal):
        text, spelling = prepared
        parsed = parse_source(text)
        if not isinstance(parsed, Refusal):
            return spelling, text, parsed
    after = _last_import_line(tree)
    lines = source.splitlines()
    block = 'from kenforma.units import mm'
    if after <= 0:
        new = [block, ''] + lines
    else:
        insert = [block]
        if after <= len(lines) and lines[after - 1].strip():
            insert = [''] + insert
        new = lines[:after] + insert + lines[after:]
    text = _join(source, new)
    parsed = ast.parse(text)
    return 'mm', text, parsed


def _ensure_angle_unit(source: str, tree) -> tuple:
    """``(unit, source, tree)``, adding ``degree`` when the file has none."""
    detected = detect_document_units(source)
    if detected.parse_error is None and detected.angle_spelling:
        if resolve_bound_spelling(source, detected.angle_spelling):
            return detected.angle_spelling, source, tree
    imported = _imported_names(tree)
    for name in _ANGLE_UNITS:
        if name in imported:
            return name, source, tree
    kind = display_angle_unit(source)
    prepared = ensure_unit_import(source, kind or 'degree')
    if not isinstance(prepared, Refusal):
        text, spelling = prepared
        parsed = parse_source(text)
        if not isinstance(parsed, Refusal):
            return spelling, text, parsed
    for node in tree.body:
        if not (isinstance(node, ast.ImportFrom)
                and node.module == 'kenforma.units'
                and (node.level or 0) == 0):
            continue
        lines = source.splitlines()
        line = lines[node.lineno - 1]
        if not _units_import_line_takes_name(node, line):
            continue
        if 'degree' in line:
            continue
        lines[node.lineno - 1] = line.rstrip() + ', degree'
        text = _join(source, lines)
        return 'degree', text, ast.parse(text)
    after = _last_import_line(tree)
    lines = source.splitlines()
    block = 'from kenforma.units import degree'
    if after <= 0:
        new = [block, ''] + lines
    else:
        insert = [block]
        if after <= len(lines) and lines[after - 1].strip():
            insert = [''] + insert
        new = lines[:after] + insert + lines[after:]
    text = _join(source, new)
    return 'degree', text, ast.parse(text)


def _plane_expression(part: str, plane: str, offset: float, unit: str) -> str:
    attr = f'{part}.{plane}_plane'
    if abs(offset) < 1e-12:
        return attr
    return f'{part}.offset_plane({attr}, offset={_length_text(offset, unit)})'


def _call_names_datum(node, name: str) -> bool:
    if not isinstance(node, ast.Call):
        return False
    for kw in node.keywords:
        if (kw.arg == 'name'
                and isinstance(kw.value, ast.Constant)
                and kw.value.value == name):
            return True
    return False


def _assigned_datum_name(tree, name: str) -> str:
    """Variable that holds the datum ``name``, or ``''``."""
    for node in getattr(tree, 'body', ()) or ():
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = node.targets[0]
        if not isinstance(target, ast.Name):
            continue
        if target.id == name or _call_names_datum(node.value, name):
            return target.id
    return ''


def _datum_plane_expr(tree, part: str, name: str, *,
                     registered: bool = False):
    """Source expression for an existing user datum plane, or a Refusal."""
    assigned = _assigned_datum_name(tree, name)
    if assigned:
        return assigned
    if registered:
        return f'next(p for p in {part}.datum_planes if p.name == {name!r})'
    return Refusal(UNBOUND_DATUM.format(name=name), UNBOUND_DATUM_FIX)


def _last_matching_datum_sketch(tree, part: str, name: str):
    """Last ``@part.sketch`` whose plane names this datum."""
    assigned = _assigned_datum_name(tree, name)
    found = None
    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for dec in node.decorator_list:
            if not isinstance(dec, ast.Call):
                continue
            func = dec.func
            if not (isinstance(func, ast.Attribute) and func.attr == 'sketch'):
                continue
            if not _name_is(func.value, part):
                continue
            if not dec.args:
                continue
            arg = dec.args[0]
            if assigned and isinstance(arg, ast.Name) and arg.id == assigned:
                found = node
                continue
            if _expr_names_datum(arg, part, name):
                found = node
    return found


def _expr_names_datum(node, part: str, name: str) -> bool:
    if isinstance(node, ast.Name) and node.id == name:
        return True
    text = ast.dump(node)
    return 'datum_planes' in text and repr(name) in text


def _plane_from_expr(node, part: str) -> Optional[tuple]:
    """``(plane_name, offset_is_nonzero_or_unknown)`` for a decorator arg.

    Offset is only matched approximately: a call to ``offset_plane``
    counts as offset; a bare ``part.XY_plane`` is zero. Two offset
    sketches on the same plane append to the last one — honest for
    this slice; picking among several offsets is a later problem.
    """
    if isinstance(node, ast.Attribute) and node.attr.endswith('_plane'):
        name = node.attr[:-6]
        if name in SUPPORTED_SKETCH_PLANES and _name_is(node.value, part):
            return name, False
    if isinstance(node, ast.Constant) and node.value in SUPPORTED_SKETCH_PLANES:
        return node.value, False
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
            and node.func.attr == 'offset_plane' and _name_is(node.func.value, part):
        if node.args:
            inner = _plane_from_expr(node.args[0], part)
            if inner is not None:
                return inner[0], True
        for kw in node.keywords:
            if kw.arg == 'from_plane':
                inner = _plane_from_expr(kw.value, part)
                if inner is not None:
                    return inner[0], True
    return None


def _constant_str(node) -> Optional[str]:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _face_handle_from_expr(node, part: str) -> Optional[str]:
    """The handle if ``node`` is ``part.plane_from_face('Boss.top')``."""
    if not (isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == 'plane_from_face'
            and _name_is(node.func.value, part)):
        return None
    if node.args:
        handle = _constant_str(node.args[0])
        if handle is not None:
            return handle
    for kw in node.keywords:
        if kw.arg in ('face', None):
            handle = _constant_str(kw.value)
            if handle is not None:
                return handle
    return None


def _context_slot_from_expr(node) -> Optional[str]:
    """``'sketch_plane'`` if *node* is ``context['sketch_plane']``."""
    if not isinstance(node, ast.Subscript) or not _name_is(node.value, 'context'):
        return None
    return _constant_str(node.slice)


def _name_is(node, name: str) -> bool:
    return isinstance(node, ast.Name) and node.id == name


def _assignment_lineno(node) -> int:
    """``co_firstlineno`` of ``node``: first decorator, else the ``def``."""
    for dec in getattr(node, 'decorator_list', ()) or ():
        line = int(getattr(dec, 'lineno', 0) or 0)
        if line:
            return line
    return int(getattr(node, 'lineno', 0) or 0)


def _body_key_after_write(text: str, lineno: int) -> tuple:
    """Body fingerprint of the written def, or empty when it cannot be read."""
    from kenforma.ui.sketch_on_plane import body_key_from_def

    parsed = _parse(text)
    if isinstance(parsed, Refusal):
        return ()
    node = _function_def_at(parsed, lineno)
    return body_key_from_def(node) if node is not None else ()


def _function_def_at(tree, lineno: int):
    """The unique module-level ``def`` whose assignment lineno is ``lineno``."""
    want = int(lineno or 0)
    if want < 1:
        return None
    found = None
    count = 0
    for node in getattr(tree, 'body', ()) or ():
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if _assignment_lineno(node) != want:
            continue
        found = node
        count += 1
    if count != 1:
        return None
    return found


def _pinned_function(tree, part: str, placed):
    """The unique pinned ``@part.sketch`` def, or None.

    Line drift with an unchanged plane-sketch count uses decorator +
    plane + ordinal. A miss, a plane mismatch, a changed count, or an
    ordinal rematch whose function name is not
    ``placed.sketch_function`` is None — never another sketch
    (#3373 B3 / B4 / B7). A unique same-line, same-plane def whose
    name changed is an in-place rename only when its body is the
    pinned body and not another live sketch's identity or body.
    """
    lineno = int(getattr(placed, 'sketch_lineno', 0) or 0) if placed else 0
    if not lineno:
        return None
    peers = _same_plane_sketch_defs(tree, part, placed)
    ordinal = int(getattr(placed, 'sketch_ordinal', -1))
    count = int(getattr(placed, 'sketch_plane_count', 0) or 0)
    want = str(getattr(placed, 'sketch_function', '') or '')
    node = _function_def_at(tree, lineno)
    if node is not None:
        if not _def_matches_placed(node, part, placed):
            return None
        if count and len(peers) != count:
            return None
        if ordinal >= 0 and (ordinal >= len(peers) or peers[ordinal] is not node):
            return None
        got = str(getattr(node, 'name', '') or '')
        if want and got != want:
            from kenforma.ui.sketch_on_plane import (
                body_key_from_def, rename_body_holds,
            )
            if any(
                    peer is not node
                    and str(getattr(peer, 'name', '') or '') == want
                    for peer in peers):
                return None
            if any(
                    peer is not node
                    and str(getattr(peer, 'name', '') or '') == got
                    for peer in peers):
                return None
            if not rename_body_holds(
                    body_key_from_def(node),
                    getattr(placed, 'sketch_body_key', ()),
                    (body_key_from_def(peer) for peer in peers
                     if peer is not node)):
                return None
        return node
    last = 0
    for item in getattr(tree, 'body', ()) or ():
        last = max(last, int(getattr(item, 'lineno', 0) or 0))
    if (
            count
            and len(peers) == count
            and 0 <= ordinal < len(peers)
            and 1 <= lineno <= last):
        candidate = peers[ordinal]
        if want and getattr(candidate, 'name', '') == want:
            return candidate
        return None
    return None


def _def_matches_placed(node, part: str, placed) -> bool:
    """True when ``node`` is ``@part.sketch`` on ``placed``'s plane."""
    if placed is None or node is None:
        return False
    slot = str(getattr(placed, 'context_slot', '') or '')
    handle = face_handle(placed)
    plane = plane_name(placed)
    offset = plane_offset_si(placed) if plane else 0.0
    want_offset = abs(offset) >= 1e-12
    for dec in getattr(node, 'decorator_list', ()) or ():
        if not isinstance(dec, ast.Call):
            continue
        func = dec.func
        if not (isinstance(func, ast.Attribute) and func.attr == 'sketch'):
            continue
        if not _name_is(func.value, part) or not dec.args:
            continue
        arg = dec.args[0]
        if slot and _context_slot_from_expr(arg) == slot:
            return True
        if handle is not None and _face_handle_from_expr(arg, part) == handle:
            return True
        if plane in SUPPORTED_SKETCH_PLANES:
            got = _plane_from_expr(arg, part)
            if got is not None and got[0] == plane and got[1] == want_offset:
                return True
    return False


def _same_plane_sketch_defs(tree, part: str, placed):
    """``@part.sketch`` defs on ``placed``'s plane, source order."""
    out = []
    for node in getattr(tree, 'body', ()) or ():
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if _def_matches_placed(node, part, placed):
            out.append(node)
    return out


def _map_lineno(old: str, new: str, lineno: int):
    """New 1-based line for ``lineno`` in ``old``, or None if it was cut."""
    import difflib

    if old == new:
        return lineno
    before, after = old.splitlines(), new.splitlines()
    idx = int(lineno) - 1
    if idx < 0:
        return None
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(
            a=before, b=after).get_opcodes():
        if not (i1 <= idx < i2):
            continue
        if tag == 'equal' or (
                tag == 'replace' and (i2 - i1) == (j2 - j1)):
            return j1 + (idx - i1) + 1
        return None
    return None


def _last_matching_sketch(tree, part: str, plane: str, offset: float):
    """The last ``@part.sketch(...)`` on this plane, or None."""
    want_offset = abs(offset) >= 1e-12
    found = None
    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for dec in node.decorator_list:
            if not isinstance(dec, ast.Call):
                continue
            func = dec.func
            if not (isinstance(func, ast.Attribute) and func.attr == 'sketch'):
                continue
            if not _name_is(func.value, part):
                continue
            if not dec.args:
                continue
            got = _plane_from_expr(dec.args[0], part)
            if got is None or got[0] != plane:
                continue
            if got[1] != want_offset:
                continue
            found = node
    return found


def _last_matching_face_sketch(tree, part: str, handle: str):
    """The last ``@part.sketch(part.plane_from_face(handle))``, or None."""
    found = None
    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for dec in node.decorator_list:
            if not isinstance(dec, ast.Call):
                continue
            func = dec.func
            if not (isinstance(func, ast.Attribute) and func.attr == 'sketch'):
                continue
            if not _name_is(func.value, part):
                continue
            if not dec.args:
                continue
            got = _face_handle_from_expr(dec.args[0], part)
            if got == handle:
                found = node
    return found


def _last_matching_context_sketch(tree, part: str, slot: str):
    """Last ``@part.sketch(part.plane_from_face(context[slot], ...))``.

    Last match wins when several sketches share a slot (one host
    per child). Gated on a non-empty *slot* so an ordinary face sit
    does not reuse a context-form sketch (the #2974 B2 stand-in gate).
    """
    if not slot:
        return None
    found = None
    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for dec in node.decorator_list:
            if not isinstance(dec, ast.Call):
                continue
            func = dec.func
            if not (isinstance(func, ast.Attribute) and func.attr == 'sketch'):
                continue
            if not _name_is(func.value, part):
                continue
            if not dec.args:
                continue
            arg = dec.args[0]
            if not (isinstance(arg, ast.Call)
                    and isinstance(arg.func, ast.Attribute)
                    and arg.func.attr == 'plane_from_face'
                    and _name_is(arg.func.value, part)
                    and arg.args
                    and _context_slot_from_expr(arg.args[0]) == slot):
                continue
            found = node
    return found


_SK_AUTO = dict(point='P', line='L', arc='A', circle='C',
                ellipse='E', polyline='PL', construction='CL', text='T')


def _geom_calls_in(func_node) -> list[tuple]:
    """``(kernel_name, call)`` in source order. Same naming as ``_auto_names_in``."""
    found: list[tuple] = []
    taken: dict[str, set] = {}
    count: dict[str, int] = {}
    if func_node is None:
        return found
    for call in sorted(
            (n for n in ast.walk(func_node) if isinstance(n, ast.Call)),
            key=lambda n: (n.lineno or 0, n.col_offset or 0)):
        fn = call.func
        if not (isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Name)
                and fn.value.id == 'sk'):
            continue
        prefix = 'E' if fn.attr.startswith('curve_') else _SK_AUTO.get(fn.attr)
        if not prefix:
            continue
        store = taken.setdefault(prefix, set())
        name = next((kw.value.value for kw in call.keywords
                     if kw.arg == 'name' and isinstance(kw.value, ast.Constant)
                     and isinstance(kw.value.value, str)), '')
        if not name:
            n = count.get(prefix, 0)
            while f'{prefix}{n}' in store:
                n += 1
            name, count[prefix] = f'{prefix}{n}', n + 1
        store.add(name)
        found.append((name, call))
    return found


def _auto_names_in(func_node) -> dict[int, str]:
    """lineno → kernel name; mirrors Sketch._auto_name same-store skip."""
    found = {}
    for name, call in _geom_calls_in(func_node):
        found[call.lineno] = name
    return found


def _used_names(func_node) -> set[str]:
    names: set[str] = set()
    if func_node is None:
        return names
    for arg in func_node.args.args:
        names.add(arg.arg)
    for node in ast.walk(func_node):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            names.add(node.id)
        if isinstance(node, ast.Call):
            for kw in node.keywords:
                if kw.arg == 'name' and isinstance(kw.value, ast.Constant) \
                        and isinstance(kw.value.value, str):
                    names.add(kw.value.value)
    names.update(_auto_names_in(func_node).values())
    return names


def _live_store_names(source: str, func_node) -> set[str]:
    """Kernel names in the live stores after executing ``source``."""
    names: set[str] = set()
    try:
        from kenforma.units import execute_kenforma_source
        ns = execute_kenforma_source(source)
    except Exception:
        return names
    call = ns.get(getattr(func_node, 'name', None))
    if not callable(call):
        return names
    try:
        sketch = call()
    except Exception:
        return names
    for attr in (
            '_points', '_lines', '_arcs', '_circles', '_ellipses',
            '_polylines', '_constructions', '_curves', '_texts'):
        store = getattr(sketch, attr, None)
        if isinstance(store, dict):
            names.update(store)
    return names


#: The sketch origin datum. A user point must never take this name.
RESERVED_SKETCH_DATUM_NAMES = frozenset({'origin', 'sk.origin'})


def reserved_sketch_names(source: str, func_node=None) -> set[str]:
    """Names taken in this sketch: live kernel plus AST auto-names.

    ``sk.fillet`` / ``sk.chamfer`` mint remnant lines, radials, and
    arcs that never appear as ``name=`` in the file; those live
    store names are included. Call once per write. #3141 DXF import
    will import this helper. The origin datum name is always
    reserved so a minted point is never written as ``sk.origin``.
    """
    names = _used_names(func_node)
    names |= _live_store_names(source, func_node)
    names |= RESERVED_SKETCH_DATUM_NAMES
    return names


def _fresh_function_name(tree) -> str:
    taken = _module_bindings(tree)
    if 'sketch' not in taken:
        return 'sketch'
    n = 2
    while f'sketch_{n}' in taken:
        n += 1
    return f'sketch_{n}'


def _next_names(used: set[str], prefix: str, count: int) -> list[str]:
    """``L1``, ``L2``, … skipping names already in ``used``."""
    out = []
    n = 1
    while len(out) < count:
        name = f'{prefix}{n}'
        if name not in used:
            out.append(name)
            used.add(name)
        n += 1
    return out


def _fresh_ident(used: set[str], base: str) -> str:
    """A Python identifier that does not shadow ``used``.

    Not a kernel ``name=``. UI writers bind by variable only.
    """
    if base not in used:
        used.add(base)
        return base
    n = 2
    while f'{base}_{n}' in used:
        n += 1
    name = f'{base}_{n}'
    used.add(name)
    return name


def _ident_bound_elsewhere(func_node, ident: str, lineno: int) -> bool:
    """True when ``ident`` is assigned on another line, or is an argument."""
    if func_node is None or not ident:
        return False
    args = getattr(getattr(func_node, 'args', None), 'args', ()) or ()
    if any(getattr(arg, 'arg', '') == ident for arg in args):
        return True
    want = int(lineno or 0)
    for node in ast.walk(func_node):
        if not (isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store)):
            continue
        if node.id != ident:
            continue
        if int(getattr(node, 'lineno', 0) or 0) != want:
            return True
    return False


def _variable_for_auto_name(func_node, lineno: int, used: set[str]) -> str:
    """Form A: bind by the kernel auto-name, or a fresh ident if taken.

    Empty when ``lineno`` has no ``sk.*`` auto-name. Does not invent a
    counter and does not write ``name=``.
    """
    auto = _auto_names_in(func_node).get(int(lineno or 0), '')
    if not auto:
        return ''
    if _ident_bound_elsewhere(func_node, auto, lineno):
        return _fresh_ident(used, auto)
    used.add(auto)
    return auto


def _next_point_names(used: set[str], count: int) -> list[str]:
    letters = [chr(ord('A') + i) for i in range(26)]
    out = []
    suffix = 0
    while len(out) < count:
        pool = letters if suffix == 0 else [f'{L}{suffix}' for L in letters]
        for name in pool:
            if name not in used and name not in RESERVED_SKETCH_DATUM_NAMES:
                out.append(name)
                used.add(name)
                if len(out) == count:
                    return out
        suffix += 1 if suffix else 2
    return out


# ── Writing the calls ─────────────────────────────────────────────────────────

def _length_text(si: float, unit: str, source: str | None = None) -> str:
    got = si_length_text(si, unit, source=source)
    if not isinstance(got, Refusal):
        return got
    scale = _M_PER_UNIT.get(unit, 0.001)
    magnitude = float(si) / scale
    fragment = quantity_text(magnitude, unit, source=source)
    if not isinstance(fragment, Refusal):
        return fragment
    return f'{python_magnitude_literal(magnitude)} * {unit}'


def _angle_text(rad: float, unit: str, source: str | None = None) -> str:
    got = si_angle_text(rad, unit, source=source)
    if not isinstance(got, Refusal):
        return got
    scale = _RAD_PER_UNIT.get(unit, math.pi / 180.0)
    magnitude = float(rad) / scale
    fragment = quantity_text(magnitude, unit, source=source)
    if not isinstance(fragment, Refusal):
        return fragment
    return f'{python_magnitude_literal(magnitude)} * {unit}'


_RECT_FIX = {
    'center_rectangle': 'Click the centre, then a corner.',
    'three_point_corner_rectangle': 'Click the first edge, then the width.',
    'three_point_center_rectangle':
        'Click the centre, the edge midpoint, then the width.',
    'parallelogram': 'Click the first edge, then the third corner.',
}


def _rect_refusal_fix(kind: str) -> str:
    return _RECT_FIX.get(kind, 'Drag to the opposite corner.')


def _quad_corners(stroke: SketchStroke):
    pts = getattr(stroke, 'points', ()) or ()
    if len(pts) == 4:
        return tuple(pts)
    fn = {
        'center_rectangle': lambda: center_rectangle_corners(
            stroke.start, stroke.end),
        'rectangle': lambda: rectangle_corners(stroke.start, stroke.end),
        'three_point_corner_rectangle': lambda: (
            three_point_corner_corners(stroke.start, stroke.end, stroke.mid)
            if stroke.mid is not None else None),
        'three_point_center_rectangle': lambda: (
            three_point_center_corners(stroke.start, stroke.end, stroke.mid)
            if stroke.mid is not None else None),
        'parallelogram': lambda: (
            parallelogram_corners(stroke.start, stroke.end, stroke.mid)
            if stroke.mid is not None else None),
    }.get(stroke.kind)
    return fn() if fn else None


def _quad_writable(stroke: SketchStroke) -> bool:
    corners = _quad_corners(stroke)
    if corners is None or len(corners) != 4:
        return False
    e1 = (float(corners[1][0]) - float(corners[0][0]),
          float(corners[1][1]) - float(corners[0][1]))
    e2 = (float(corners[3][0]) - float(corners[0][0]),
          float(corners[3][1]) - float(corners[0][1]))
    return abs(e1[0] * e2[1] - e1[1] * e2[0]) >= MIN_LENGTH_M ** 2


def _point_text(name: str, uv, unit: str) -> str:
    x = _length_text(float(uv[0]), unit)
    y = _length_text(float(uv[1]), unit)
    return f"{name} = sk.point({x}, {y}, name={name!r})"


def _perimeter_circle_lines(stroke: SketchStroke, unit: str, used: set[str]
                            ) -> tuple[list[str], tuple]:
    """Centre point, named ``sk.circle``, and on-curve pick points.

    A snapped click adds ``on_curve``, ``midpoint``, or ``coincident``
    to that target. Circumference points are construction-free. A typed
    radius writes only the two picks.
    """
    from kenforma.ui.sketch_snap import (
        KIND_CENTRE, KIND_ENDPOINT, KIND_MIDPOINT, KIND_ON_CURVE,
        KIND_ORIGIN, KIND_POINT,
    )

    centre = _next_point_names(used, 1)[0]
    circ = _next_names(used, 'C', 1)[0]
    lines = [
        _point_text(centre, stroke.start, unit),
        f'{circ} = sk.circle({centre}, {_length_text(stroke.radius, unit)})',
    ]
    pts = tuple(getattr(stroke, 'points', ()) or ())
    kinds = tuple(getattr(stroke, 'snap_kinds', ()) or ())
    names = tuple(getattr(stroke, 'snap_names', ()) or ())
    on_circle = []
    extra = []
    point_like = frozenset({KIND_POINT, KIND_ENDPOINT, KIND_CENTRE})
    for i, uv in enumerate(pts[:3]):
        kind = kinds[i] if i < len(kinds) else ''
        snap = names[i] if i < len(names) else ''
        if kind in point_like and snap:
            on_circle.append(f'sk.on_curve({snap}, {circ})')
            continue
        name = _next_point_names(used, 1)[0]
        lines.append(_point_text(name, uv, unit))
        on_circle.append(f'sk.on_curve({name}, {circ})')
        if kind == KIND_ORIGIN:
            extra.append(f'sk.constrain(sk.coincident({name}, sk.origin))')
        elif kind == KIND_MIDPOINT and snap:
            extra.append(f'sk.constrain(sk.midpoint({name}, {snap}))')
        elif kind == KIND_ON_CURVE and snap:
            extra.append(f'sk.constrain(sk.on_curve({name}, {snap}))')
    if on_circle:
        lines.append(f'sk.constrain({", ".join(on_circle)})')
    lines.extend(extra)
    return lines, (circ,)


def _entity_lines(stroke: SketchStroke, unit: str,
                  used: set[str],
                  angle_unit: str = 'degree') -> tuple[list[str], int]:
    if stroke.kind == 'point':
        name = _next_point_names(used, 1)[0]
        return [_point_text(name, stroke.start, unit)], ()
    if stroke.kind == 'infinite_line':
        a = _next_point_names(used, 1)[0]
        dx = float(stroke.end[0]) - float(stroke.start[0])
        dy = float(stroke.end[1]) - float(stroke.start[1])
        line = _fresh_ident(used, 'il')
        lines = [
            _point_text(a, stroke.start, unit),
            f'{line} = sk.infinite_line({a}, '
            f'({_length_text(dx, unit)}, {_length_text(dy, unit)}))',
        ]
        return lines, (line,)
    if stroke.kind in ('line', 'centerline'):
        a, b = _next_point_names(used, 2)
        lines = [
            _point_text(a, stroke.start, unit),
            _point_text(b, stroke.end, unit),
        ]
        if stroke.kind == 'centerline':
            line = _fresh_ident(used, 'line')
            cl = _fresh_ident(used, 'cl')
            lines.append(f'{line} = sk.line({a}, {b})')
            lines.append(f'{cl} = sk.construction({line})')
            return lines, (line,)
        lines.append(f'sk.line({a}, {b})')
        return lines, ()
    if stroke.kind == 'midpoint_line':
        ends = midpoint_line_ends(stroke.start, stroke.end)
        assert ends is not None
        o, a, b = _next_point_names(used, 3)
        l1 = _next_names(used, 'L', 1)[0]
        lines = [
            _point_text(o, stroke.start, unit),
            _point_text(a, ends[0], unit),
            _point_text(b, ends[1], unit),
            f'{l1} = sk.line({a}, {b})',
            f'sk.constrain(sk.midpoint({o}, {l1}))',
        ]
        return lines, (l1,)
    if stroke.kind == 'circle':
        c = _next_point_names(used, 1)[0]
        lines = [
            _point_text(c, stroke.start, unit),
            f'sk.circle({c}, {_length_text(stroke.radius, unit)})',
        ]
        return lines, ()
    if stroke.kind == 'perimeter_circle':
        return _perimeter_circle_lines(stroke, unit, used)
    if stroke.kind == 'arc':
        c = _next_point_names(used, 1)[0]
        lines = [
            _point_text(c, stroke.start, unit),
            f'sk.arc({c}, {_length_text(stroke.radius, unit)}, '
            f'{_angle_text(stroke.start_angle, angle_unit)}, '
            f'{_angle_text(stroke.sweep_angle, angle_unit)})',
        ]
        return lines, ()
    if stroke.kind == 'tangent_arc':
        c = _next_point_names(used, 1)[0]
        arc = _next_names(used, 'A', 1)[0]
        source = str(getattr(stroke, 'source_name', '') or '')
        point = str(getattr(stroke, 'point_name', '') or '')
        lines = [
            _point_text(c, stroke.start, unit),
            f'{arc} = sk.arc({c}, {_length_text(stroke.radius, unit)}, '
            f'{_angle_text(stroke.start_angle, angle_unit)}, '
            f'{_angle_text(stroke.sweep_angle, angle_unit)})',
            f'sk.constrain(sk.coincident({arc}.start, {point}), '
            f'sk.tangent({source}, {arc}))',
        ]
        if (getattr(stroke, 'transition', '') == 'normal'
                and getattr(stroke, 'source_kind', '') == 'line'):
            # Normal arc: the centre sits on the line, so the arc
            # leaves square to it (#3604 FU-1).
            lines[-1] = (
                f'sk.constrain(sk.coincident({arc}.start, {point}), '
                f'sk.on_curve({c}, {source}))')
        names = tuple(getattr(stroke, 'snap_names', ()) or ())
        if names and names[0]:
            # Released on an existing point: close the profile (#3590).
            lines.append(f'sk.constrain(sk.coincident({arc}.end, {names[0]}))')
        return lines, (arc,)
    if stroke.kind == 'polygon':
        pts = stroke.points
        names = _next_point_names(used, len(pts))
        lines = [_point_text(n, p, unit) for n, p in zip(names, pts)]
        n = len(names)
        for i in range(n):
            lines.append(f'sk.line({names[i]}, {names[(i + 1) % n]})')
        return lines, ()
    if stroke.kind == 'slot':
        geo = slot_profile(stroke.start, stroke.end, stroke.radius)
        assert geo is not None
        a, b, c, d, e, f = _next_point_names(used, 6)
        l1, l2 = _next_names(used, 'L', 2)
        a1, a2 = _next_names(used, 'AR', 2)
        lines = [
            _point_text(a, geo.c1, unit),
            _point_text(b, geo.c2, unit),
            _point_text(c, geo.plus_1, unit),
            _point_text(d, geo.plus_2, unit),
            _point_text(e, geo.minus_2, unit),
            _point_text(f, geo.minus_1, unit),
            f'{l1} = sk.line({f}, {e})',
            f'{a2} = sk.arc({b}, {_length_text(geo.radius, unit)}, '
            f'{_angle_text(geo.start_angle_2, angle_unit)}, '
            f'{_angle_text(geo.sweep, angle_unit)})',
            f'{l2} = sk.line({d}, {c})',
            f'{a1} = sk.arc({a}, {_length_text(geo.radius, unit)}, '
            f'{_angle_text(geo.start_angle_1, angle_unit)}, '
            f'{_angle_text(geo.sweep, angle_unit)})',
            f'sk.constrain(sk.parallel({l1}, {l2}))',
            f'sk.constrain(sk.tangent({l1}, {a1}))',
            f'sk.constrain(sk.tangent({l1}, {a2}))',
            f'sk.constrain(sk.tangent({l2}, {a1}))',
            f'sk.constrain(sk.equal({a1}, {a2}))',
        ]
        return lines, (a1,)
    if stroke.kind == 'regular_polygon':
        pts = stroke.points or regular_polygon_vertices(
            stroke.start, stroke.end, stroke.n_sides, stroke.inscribed)
        origin = _next_point_names(used, 1)[0]
        names = _next_point_names(used, len(pts))
        circ = _next_names(used, 'C', 1)[0]
        cl = _next_names(used, 'CL', 1)[0]
        line_names = _next_names(used, 'L', len(pts))
        radius = float(stroke.radius)
        if radius < MIN_LENGTH_M:
            radius = math.hypot(
                float(stroke.end[0]) - float(stroke.start[0]),
                float(stroke.end[1]) - float(stroke.start[1]))
        lines = [_point_text(origin, stroke.start, unit)]
        lines.append(
            f'{circ} = sk.circle({origin}, {_length_text(radius, unit)})')
        lines.append(f'{cl} = sk.construction({circ})')
        for n, p in zip(names, pts):
            lines.append(_point_text(n, p, unit))
        n = len(names)
        for i in range(n):
            lines.append(
                f'{line_names[i]} = sk.line({names[i]}, {names[(i + 1) % n]})')
        if n >= 2:
            equals = ', '.join(
                f'sk.equal({line_names[i]}, {line_names[i + 1]})'
                for i in range(n - 1))
            lines.append(f'sk.constrain({equals})')
        if stroke.inscribed:
            on_curve = ', '.join(
                f'sk.on_curve({name}, {circ})' for name in names)
            lines.append(f'sk.constrain({on_curve})')
        else:
            # All N tangents plus equal sides overconstrain n>3.
            sides = line_names[:-1] if len(line_names) > 1 else line_names
            tangents = ', '.join(
                f'sk.tangent({ln}, {circ})' for ln in sides)
            lines.append(f'sk.constrain({tangents})')
        return lines, (circ,)
    if stroke.kind == 'ellipse':
        c = _next_point_names(used, 1)[0]
        # Kernel Sketch.ellipse treats the angle magnitude as degrees.
        ell_unit = angle_unit if angle_unit in ('degree', 'deg') else 'degree'
        lines = [
            _point_text(c, stroke.start, unit),
            f'sk.ellipse({c}, {_length_text(stroke.radius, unit)}, '
            f'{_length_text(stroke.semi_minor, unit)}, '
            f'{_angle_text(stroke.start_angle, ell_unit)})',
        ]
        return lines, ()
    if stroke.kind == 'spline':
        lines = ['sk.curve_points([']
        for uv in stroke.points:
            lines.append(
                f'    ({_length_text(float(uv[0]), unit)}, '
                f'{_length_text(float(uv[1]), unit)}),')
        if stroke.closed:
            lines.append('], closed=True)')
        else:
            lines.append('])')
        return lines, ()
    if stroke.kind == 'center_rectangle':
        o, a, b, c, d = _next_point_names(used, 5)
        l1, l2, l3, l4 = _next_names(used, 'L', 4)
        d1, d2 = _next_names(used, 'D', 2)
        cl1, cl2 = _next_names(used, 'CL', 2)
        corners = center_rectangle_corners(stroke.start, stroke.end)
        lines = [
            _point_text(o, stroke.start, unit),
            _point_text(a, corners[0], unit),
            _point_text(b, corners[1], unit),
            _point_text(c, corners[2], unit),
            _point_text(d, corners[3], unit),
            f'{l1} = sk.line({a}, {b})',
            f'{l2} = sk.line({b}, {c})',
            f'{l3} = sk.line({c}, {d})',
            f'{l4} = sk.line({d}, {a})',
            f'{d1} = sk.line({a}, {c})',
            f'{d2} = sk.line({b}, {d})',
            f'{cl1} = sk.construction({d1})',
            f'{cl2} = sk.construction({d2})',
            f'sk.constrain(sk.horizontal({l1}), sk.horizontal({l3}), '
            f'sk.vertical({l2}), sk.vertical({l4}))',
            f'sk.constrain(sk.midpoint({o}, {cl1}))',
        ]
        return lines, (l1,)
    if stroke.kind in (
            'three_point_corner_rectangle', 'three_point_center_rectangle',
            'parallelogram', 'rectangle'):
        corners = _quad_corners(stroke)
        assert corners is not None
        if stroke.kind == 'three_point_center_rectangle':
            o, a, b, c, d = _next_point_names(used, 5)
            l1, l2, l3, l4 = _next_names(used, 'L', 4)
            d1, d2 = _next_names(used, 'D', 2)
            cl1, cl2 = _next_names(used, 'CL', 2)
            lines = [
                _point_text(o, stroke.start, unit),
                _point_text(a, corners[0], unit),
                _point_text(b, corners[1], unit),
                _point_text(c, corners[2], unit),
                _point_text(d, corners[3], unit),
                f'{l1} = sk.line({a}, {b})',
                f'{l2} = sk.line({b}, {c})',
                f'{l3} = sk.line({c}, {d})',
                f'{l4} = sk.line({d}, {a})',
                f'{d1} = sk.line({a}, {c})',
                f'{d2} = sk.line({b}, {d})',
                f'{cl1} = sk.construction({d1})',
                f'{cl2} = sk.construction({d2})',
                f'sk.constrain(sk.parallel({l1}, {l3}), '
                f'sk.parallel({l2}, {l4}))',
                f'sk.constrain(sk.perpendicular({l1}, {l2}))',
                f'sk.constrain(sk.midpoint({o}, {cl1}))',
            ]
            return lines, (l2,)
        a, b, c, d = _next_point_names(used, 4)
        l1, l2, l3, l4 = _next_names(used, 'L', 4)
        if stroke.kind == 'rectangle':
            return [
                _point_text(a, corners[0], unit),
                _point_text(b, corners[1], unit),
                _point_text(c, corners[2], unit),
                _point_text(d, corners[3], unit),
                f'{l1} = sk.line({a}, {b})',
                f'{l2} = sk.line({b}, {c})',
                f'{l3} = sk.line({c}, {d})',
                f'{l4} = sk.line({d}, {a})',
                f'sk.constrain(sk.horizontal({l1}), sk.horizontal({l3}), '
                f'sk.vertical({l2}), sk.vertical({l4}))',
            ], (l1,)
        lines = [
            _point_text(a, corners[0], unit),
            _point_text(b, corners[1], unit),
            _point_text(c, corners[2], unit),
            _point_text(d, corners[3], unit),
            f'{l1} = sk.line({a}, {b})',
            f'{l2} = sk.line({b}, {c})',
            f'{l3} = sk.line({c}, {d})',
            f'{l4} = sk.line({d}, {a})',
        ]
        lines.append(
            f'sk.constrain(sk.parallel({l1}, {l3}), '
            f'sk.parallel({l2}, {l4}))')
        if stroke.kind == 'three_point_corner_rectangle':
            lines.append(f'sk.constrain(sk.perpendicular({l1}, {l2}))')
        return lines, (l2,)
    return [], ()


def _summary(stroke: SketchStroke, plane: str, offset: float) -> str:
    where = plane if abs(offset) < 1e-12 else f'offset {plane}'
    if (stroke.kind == 'tangent_arc'
            and getattr(stroke, 'transition', '') == 'normal'):
        return f'Drew a normal arc on {where}.'
    labels = {
        'line':      'a line',
        'centerline': 'a centerline',
        'infinite_line': 'an infinite line',
        'midpoint_line': 'a midpoint line',
        'point':     'a point',
        'circle':    'a circle',
        'perimeter_circle': 'a circle',
        'arc':       'an arc',
        'tangent_arc': 'a tangent arc',
        'rectangle': 'a rectangle',
        'center_rectangle': 'a centre rectangle',
        'three_point_corner_rectangle': 'a 3 point corner rectangle',
        'three_point_center_rectangle': 'a 3 point center rectangle',
        'parallelogram': 'a parallelogram',
        'polygon':   'a polygon',
        'regular_polygon': 'a regular polygon',
        'slot':      'a slot',
        'spline':    'a spline',
        'ellipse':   'an ellipse',
    }
    return f'Drew {labels.get(stroke.kind, "a stroke")} on {where}.'


def _prepare_tangent_arc(source: str, target, stroke, used: set):
    """Bind the source entity and fill stroke names for a tangent arc."""
    from kenforma.ui.picking import Refusal
    from kenforma.ui.sketch_constraint import (
        OverlayCircle, OverlayLine, _bind_entity_name,
    )

    if target is None:
        return (Refusal(
            'Tangent Arc needs an existing line or arc on this sketch.',
            'Draw a line or arc first, then start Tangent Arc on '
            'one of its endpoints.',
            error_code='tangent_arc_no_source'),
                source, target, used, stroke)
    name = str(getattr(stroke, 'source_name', '') or '')
    point = str(getattr(stroke, 'point_name', '') or '')
    kind = str(getattr(stroke, 'source_kind', '') or '')
    lineno = int(getattr(stroke, 'source_lineno', 0) or 0)
    role = str(getattr(stroke, 'source_role', '') or '')
    if not name:
        if kind == 'arc':
            entity = OverlayCircle(
                name='', center_name='', kind='arc', lineno=lineno)
        else:
            entity = OverlayLine(
                name='', start_name='', end_name='', lineno=lineno)
        bound, source, _func, used = _bind_entity_name(
            source, target, entity, used)
        if isinstance(bound, Refusal):
            return bound, source, target, used, stroke
        name = bound
    if role in ('start', 'end') and not point and name:
        point = f'{name}.{role}'
    if name != getattr(stroke, 'source_name', '') or point != getattr(
            stroke, 'point_name', ''):
        stroke = replace(stroke, source_name=name, point_name=point)
    if not name or not point:
        return (Refusal(
            'Tangent Arc needs a named endpoint to leave from.',
            'Start on the endpoint of a named line or arc.',
            error_code='tangent_arc_unnamed_endpoint'),
                source, target, used, stroke)
    return None, source, target, used, stroke


def _span(a, b) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _body_indent(source: str, func_node) -> str:
    lines = source.splitlines()
    for stmt in func_node.body:
        line = lines[stmt.lineno - 1]
        stripped = line.lstrip()
        return line[:len(line) - len(stripped)]
    return '    '


def _insert_after_line(lines: list[str], after: int, block: list[str]
                       ) -> list[str]:
    return lines[:after] + block + lines[after:]


def _join(source: str, lines: list[str]) -> str:
    text = '\n'.join(lines)
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'
    return text


def _insert_new_sketch(source: str, tree, part: str, plane_expr: str,
                       fn: str, body: list[str]) -> tuple[str, int]:
    after = 0
    last = _last_matching_sketch(tree, part, plane_name_from_expr(plane_expr),
                                 1.0 if 'offset_plane' in plane_expr else 0.0)
    if last is not None:
        after = last.end_lineno or last.lineno
    else:
        for node in tree.body:
            after = node.end_lineno or node.lineno
    lines = source.splitlines()
    block = ['', f'@{part}.sketch({plane_expr})', f'def {fn}(sk):']
    for line in body:
        block.append(f'    {line}')
    block.append('    return sk')
    new = _insert_after_line(lines, after, block)
    # call_line is the sk.line / sk.circle (last body line)
    call_line = after + len(block) - 1
    return _join(source, new), call_line


def _context_plane_expr(part: str, placed) -> str:
    """In-context first sketch: ``context['sketch_plane']`` form."""
    slot = getattr(placed, 'context_slot', '') or ''
    if not slot:
        return ''
    from kenforma.ui.insert_part import HostSlot, first_sketch_plane_expr
    kind = getattr(placed, 'kind', 'plane') or 'plane'
    identifier = getattr(placed, 'identifier', 'XY') or 'XY'
    if kind == 'plane' and not str(identifier).endswith('_plane'):
        identifier = f'{identifier}_plane'
    host = HostSlot(
        instance=getattr(placed, 'instance_name', '') or '',
        stable_id=identifier,
        kind=kind,
        slot=slot,
    )
    return first_sketch_plane_expr(part, host if kind == 'face' else (
        host if kind == 'plane' else None))


def plane_name_from_expr(expr: str) -> str:
    if 'plane_from_face' in expr or 'datum_planes' in expr:
        return ''
    for name in SUPPORTED_SKETCH_PLANES:
        if f'.{name}_plane' in expr or f"'{name}'" in expr:
            return name
    return ''


def _append_to_sketch(source: str, func_node, body: list[str]
                      ) -> tuple[str, int]:
    indent = _body_indent(source, func_node)
    last = func_node.body[-1]
    insert_before = last.lineno - 1
    if isinstance(last, ast.Return):
        at = insert_before
    else:
        at = last.end_lineno or last.lineno
    lines = source.splitlines()
    block = [indent + line for line in body]
    new = lines[:at] + block + lines[at:]
    return _join(source, new), at + len(block)
