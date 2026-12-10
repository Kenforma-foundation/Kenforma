"""
kenforma.ui.sketch_convert
==========================
Convert model edges into the sitting sketch (SW 2026 28.15.5).

No Qt. The default path emits existing ``sk.line`` / ``sk.arc`` /
``sk.circle`` calls with ``sk.fixed_point`` at the projected
positions (``live=False``). A live link is
``sk.convert(part.edge(...), live=True)`` on the kernel sketch.

In an open sketch the user selects model edges, a face (its outer
loop) or loops. Each edge is projected onto the sketch plane. Lines
and circular arcs that project to lines, arcs or circles become
those entities. Anything else is refused with a message that names
the edge. Splines are a follow-up.

The result is one undoable :class:`~kenforma.ui.sketch_emit.SourceEdit`.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional

from kenforma.geometry.rounding_select import is_edge_identifier
from kenforma.geometry.sketch_frame import (
    SUPPORTED_SKETCH_PLANES, SketchPlaneFrame, placed_sketch_frame,
)
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_constraint import _sitting_function
from kenforma.ui.sketch_draw import (
    MIN_LENGTH_M, MIN_SWEEP_RAD, can_author, face_handle, plane_name,
    plane_offset_si,
)
from kenforma.ui.sketch_emit import (
    SourceEdit, _append_to_sketch, _assignment_lineno, _ensure_angle_unit,
    _ensure_length_unit, _fresh_function_name, _insert_new_sketch, _length_text,
    _next_point_names, _parse, _part_name, _plane_expression, _point_text,
    reserved_sketch_names,
)
from kenforma.ui.sketch_snap import snap_target_at
from kenforma.ui.view_drag import _module_bindings

ACTION_TEXT = '&Convert Entities'
WINDOW_TITLE = 'Convert Entities'
MSG_EMPTY_SELECTION = (
    'Select a model edge, a face (its outer loop), or a loop first.')
HINT_EMPTY_SELECTION = 'Click the edges or a face, then Convert Entities.'
MSG_NO_SKETCH_PLANE = (
    'Convert Entities needs an open sketch on a planar face or '
    'reference plane.')
HINT_NO_SKETCH_PLANE = (
    'Sit the sketch on XY, XZ, YZ, an offset of those, or a '
    'named planar face, then convert.')
HINT_REFUSED_EDGE = (
    'Select a line or a circular edge that projects to a line, '
    'an arc, or a circle. Splines are a follow-up.')
HINT_OCC = (
    'Convert Entities reads the built solid. The same part will '
    'name edges on a tier that has OpenCASCADE.')
HINT_SITTING_GONE = 'Run again (F5) and convert once more.'
MSG_NEEDS_PART = 'Convert Entities needs the built part.'
HINT_NEEDS_PART = (
    'Run again (F5) so the solid is in memory, then convert.')
MSG_NO_PART = 'This file has no Part to convert into.'
HINT_NO_PART = (
    'Open the part file — the one with part = Part(...) — '
    'and convert there.')
MSG_NO_OUTER_LOOP = "Cannot convert '{ident}': the outer loop is not available."
HINT_NO_OUTER_LOOP = (
    'Convert the outer edges one by one, or run on a tier '
    'that can name the face outer wire.')
STATUS_CONVERT = (
    'Convert Entities: select model edges or a face, then '
    'Enter. Esc leaves the tool.')
STATUS_CONVERTED = 'Converted entities.'

#: Max tilt from parallel or from edge-on. 1e-3 on |axis·n| accepted
#: ~2.6°, which is an ellipse. Kernel-scale 1e-6 rad refuses that.
_ALIGN_RAD = 1e-6
#: Join projected ends that OCC leaves a hair apart (up to 1.5e-4 mm).
_JOIN_M = 1e-6
_TWO_PI = 2.0 * math.pi


@dataclass(frozen=True)
class ModelCurve:
    """A model edge the converter can project, in SI metres.

    Tests construct these without OCC. The live path fills the same
    fields from a :class:`~kenforma.geometry.edge.NamedEdge`.
    """

    identifier: str
    kind: str
    start: tuple
    end: tuple
    midpoint: Optional[tuple] = None
    center: Optional[tuple] = None
    axis: Optional[tuple] = None
    radius: Optional[float] = None
    planar: bool = True
    closed: bool = False


@dataclass(frozen=True)
class ProjectedEntity:
    """One projected line, arc, or circle in sketch UV (SI metres)."""

    kind: str
    identifier: str
    points: tuple
    radius: float = 0.0
    start_angle: float = 0.0
    sweep_angle: float = 0.0


def pick_convert_at(uv, entities, **kwargs):
    """The snap mark under ``uv``, used to pick a convert source.

    Model edges arrive as identifiers (face / edge / loop). Overlay
    marks go through :func:`snap_target_at` so a click on an existing
    sketch entity is the same pick the other sketch tools use.
    """
    return snap_target_at(uv, entities, **kwargs)


def convert_selectors(selection) -> tuple:
    """Face, edge, or loop identifiers from a mixed selection."""
    found = []
    seen = set()
    for item in selection or ():
        ident = _selector_identifier(item)
        if not ident or ident in seen:
            continue
        seen.add(ident)
        found.append(ident)
    return tuple(found)


def window_convert_selectors(window) -> tuple:
    """Every selected model edge, or every selected face, on ``window``.

    A box of edges and Ctrl-clicked faces are the whole selection.
    Edges win when any are selected so a click that also names the
    parent face does not expand into that face's outer loop.
    """
    edges = []
    seen = set()

    def add(bucket, ident) -> None:
        text = str(ident or '').strip()
        if not text or text in seen:
            return
        seen.add(text)
        bucket.append(text)

    for ident in getattr(window, '_selected_edge_identifiers', ()) or ():
        add(edges, ident)
    add(edges, getattr(window, '_selected_edge_identifier', ''))
    if edges:
        return tuple(edges)
    faces = []
    selection = getattr(window, 'selection', None)
    if selection is not None:
        for item in selection:
            if isinstance(item, (tuple, list)) and len(item) >= 2:
                add(faces, item[1])
            else:
                add(faces, _selector_identifier(item))
    add(faces, getattr(window, '_selected_face_identifier', ''))
    return tuple(faces)


def project_curve(curve: ModelCurve, frame) -> 'ProjectedEntity | Refusal':
    """Project one model edge onto ``frame``, or refuse naming the edge."""
    if curve is None:
        return Refusal(MSG_EMPTY_SELECTION, HINT_EMPTY_SELECTION)
    ident = str(getattr(curve, 'identifier', '') or 'that edge')
    if not bool(getattr(curve, 'planar', True)):
        return _refuse_edge(ident, 'the edge is not planar')
    kind = str(getattr(curve, 'kind', '') or '')
    if kind not in ('line', 'circle', 'arc'):
        return _refuse_edge(ident, 'the edge is not a line or circular arc')
    sitting = _frame_of(frame)
    if sitting is None:
        return Refusal(MSG_NO_SKETCH_PLANE, HINT_NO_SKETCH_PLANE)
    if kind == 'line':
        return _project_line(curve, sitting, ident)
    return _project_circle(curve, sitting, ident)


def project_curves(curves, frame) -> 'tuple[ProjectedEntity, ...] | Refusal':
    """Project every curve. One refusal names the first bad edge."""
    out = []
    for curve in curves or ():
        got = project_curve(curve, frame)
        if isinstance(got, Refusal):
            return got
        out.append(got)
    if not out:
        return Refusal(MSG_EMPTY_SELECTION, HINT_EMPTY_SELECTION)
    return tuple(out)


def model_curves_from_part(part, selectors) -> 'tuple[ModelCurve, ...] | Refusal':
    """Resolve face / edge / loop identifiers on ``part`` to model curves."""
    idents = convert_selectors(selectors)
    if not idents:
        return Refusal(MSG_EMPTY_SELECTION, HINT_EMPTY_SELECTION)
    if part is None:
        return Refusal(MSG_NEEDS_PART, HINT_NEEDS_PART)
    curves = []
    seen = set()
    for ident in idents:
        if is_edge_identifier(ident):
            got = _curve_from_edge_id(part, ident)
            if isinstance(got, Refusal):
                return got
            if got.identifier not in seen:
                seen.add(got.identifier)
                curves.append(got)
            continue
        found = _curves_from_face_id(part, ident)
        if isinstance(found, Refusal):
            return found
        for curve in found:
            if curve.identifier in seen:
                continue
            seen.add(curve.identifier)
            curves.append(curve)
    if not curves:
        return Refusal(MSG_EMPTY_SELECTION, HINT_EMPTY_SELECTION)
    return tuple(curves)


def commit_convert(source: str, placed, selectors=(), *,
                   part=None, curves=None):
    """Write the projected entities into the sitting sketch. One SourceEdit."""
    if not can_author(placed):
        return Refusal(MSG_NO_SKETCH_PLANE, HINT_NO_SKETCH_PLANE)
    if curves is None:
        resolved = model_curves_from_part(part, selectors)
        if isinstance(resolved, Refusal):
            return resolved
        curves = resolved
    elif not curves:
        return Refusal(MSG_EMPTY_SELECTION, HINT_EMPTY_SELECTION)
    projected = project_curves(curves, placed)
    if isinstance(projected, Refusal):
        return projected

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    part_name = _part_name(tree)
    if part_name is None:
        return Refusal(MSG_NO_PART, HINT_NO_PART)

    source0 = source
    unit, source, tree = _ensure_length_unit(source, tree)
    needs_angle = any(item.kind == 'arc' for item in projected)
    angle_unit = unit
    if needs_angle:
        angle_unit, source, tree = _ensure_angle_unit(source, tree)

    handle = face_handle(placed)
    plane = plane_name(placed)
    offset = plane_offset_si(placed) if plane in SUPPORTED_SKETCH_PLANES else 0.0
    if handle is not None:
        plane_expr = f'{part_name}.plane_from_face({handle!r})'
        where = handle
    elif plane in SUPPORTED_SKETCH_PLANES:
        plane_expr = _plane_expression(part_name, plane, offset, unit)
        where = plane if abs(offset) < 1e-12 else f'offset {plane}'
    else:
        return Refusal(MSG_NO_SKETCH_PLANE, HINT_NO_SKETCH_PLANE)

    target = _sitting_function(tree, part_name, placed)
    if target is None and int(getattr(placed, 'sketch_lineno', 0) or 0):
        from kenforma.ui.sketch_dof import SITTING_GONE, SITTING_GONE_FIX
        return Refusal(SITTING_GONE, SITTING_GONE_FIX)

    used = reserved_sketch_names(source, target) if target is not None else set()
    used |= _module_bindings(tree)
    body, created = _entity_lines(projected, unit, used, angle_unit)
    if target is None:
        fn = _fresh_function_name(tree)
        text, call_line = _insert_new_sketch(
            source, tree, part_name, plane_expr, fn, body)
        lineno = 0
        fn_name = fn
    else:
        text, call_line = _append_to_sketch(source, target, body)
        lineno = _assignment_lineno(target)
        fn_name = str(getattr(target, 'name', '') or '')
    n = len(projected)
    label = projected[0].identifier if n == 1 else f'{n} edges'
    return SourceEdit(
        text=text,
        call_line=call_line,
        summary=f'Convert {label} on {where}.',
        base=source0,
        created=created,
        sketch_lineno=lineno,
        sketch_function=fn_name,
    )


def _selector_identifier(item) -> str:
    if item is None:
        return ''
    if isinstance(item, str):
        return item.strip()
    if isinstance(item, dict):
        for key in ('identifier', 'edge_identifier', 'face_identifier'):
            value = item.get(key)
            if value:
                return str(value)
        return ''
    for attr in ('identifier', 'edge_identifier', 'face_identifier'):
        value = getattr(item, attr, None)
        if value:
            return str(value)
    return ''


def _refuse_edge(ident: str, reason: str) -> Refusal:
    return Refusal(f"Cannot convert '{ident}': {reason}.", HINT_REFUSED_EDGE)


def _frame_of(placed) -> Optional[SketchPlaneFrame]:
    if isinstance(placed, SketchPlaneFrame):
        return placed
    frame = getattr(placed, 'frame', None)
    if isinstance(frame, SketchPlaneFrame):
        return frame
    return placed_sketch_frame(placed)


def _xyz(point) -> Optional[tuple]:
    if point is None:
        return None
    try:
        triple = (float(point[0]), float(point[1]), float(point[2]))
    except (TypeError, ValueError, IndexError):
        return None
    if not all(math.isfinite(v) for v in triple):
        return None
    return triple


def _dot(a, b) -> float:
    return float(a[0]) * float(b[0]) + float(a[1]) * float(b[1]) + float(
        a[2]) * float(b[2])


def _cross(a, b) -> tuple:
    return (
        float(a[1]) * float(b[2]) - float(a[2]) * float(b[1]),
        float(a[2]) * float(b[0]) - float(a[0]) * float(b[2]),
        float(a[0]) * float(b[1]) - float(a[1]) * float(b[0]),
    )


def _unit3(vec) -> Optional[tuple]:
    length = math.sqrt(float(vec[0]) ** 2 + float(vec[1]) ** 2 + float(vec[2]) ** 2)
    if length < MIN_LENGTH_M:
        return None
    return (float(vec[0]) / length, float(vec[1]) / length, float(vec[2]) / length)


def _world_to_uv(frame: SketchPlaneFrame, xyz) -> Optional[tuple]:
    point = _xyz(xyz)
    if point is None:
        return None
    rel = (
        point[0] - float(frame.origin[0]),
        point[1] - float(frame.origin[1]),
        point[2] - float(frame.origin[2]),
    )
    return (_dot(rel, frame.ax_x), _dot(rel, frame.ax_y))


def _near_uv(a, b, tol=_JOIN_M) -> bool:
    return _span(a, b) <= tol


def _arc_end_uv(item, which: str) -> tuple:
    cx, cy = item.points[0]
    angle = float(item.start_angle)
    if which == 'end':
        angle = angle + float(item.sweep_angle)
    radius = float(item.radius)
    return (cx + radius * math.cos(angle), cy + radius * math.sin(angle))


def _span(a, b) -> float:
    return math.hypot(float(a[0]) - float(b[0]), float(a[1]) - float(b[1]))


def _project_line(curve: ModelCurve, frame: SketchPlaneFrame, ident: str):
    start = _world_to_uv(frame, curve.start)
    end = _world_to_uv(frame, curve.end)
    if start is None or end is None:
        return _refuse_edge(ident, 'the edge has no position to project')
    if _span(start, end) < MIN_LENGTH_M:
        return _refuse_edge(ident, 'the edge projects to a point')
    return ProjectedEntity('line', ident, (start, end))


def _project_circle(curve: ModelCurve, frame: SketchPlaneFrame, ident: str):
    center = _xyz(curve.center)
    axis = _xyz(curve.axis)
    try:
        radius = float(curve.radius)
    except (TypeError, ValueError):
        radius = 0.0
    if center is None or axis is None or radius < MIN_LENGTH_M:
        return _refuse_edge(ident, 'the circular edge has no centre or radius')
    tilt = _axis_tilt_rad(axis, frame.normal)
    if tilt is None:
        return _refuse_edge(ident, 'the circular edge has no centre or radius')
    if abs(tilt - 0.5 * math.pi) <= _ALIGN_RAD:
        return _project_circle_as_line(curve, frame, ident)
    if tilt > _ALIGN_RAD:
        return _refuse_edge(
            ident, 'the circular edge projects to an ellipse, not a circle')
    cuv = _world_to_uv(frame, center)
    if cuv is None:
        return _refuse_edge(ident, 'the edge has no position to project')
    closed = bool(curve.closed)
    start = _xyz(curve.start)
    end = _xyz(curve.end)
    if start is not None and end is not None and not closed:
        if _span_3(start, end) < MIN_LENGTH_M:
            closed = True
    if closed:
        return ProjectedEntity('circle', ident, (cuv,), radius=radius)
    suv = _world_to_uv(frame, curve.start)
    euv = _world_to_uv(frame, curve.end)
    muv = _world_to_uv(frame, curve.midpoint) if curve.midpoint else None
    if suv is None or euv is None or muv is None:
        return _refuse_edge(ident, 'the arc has no position to project')
    start_angle = math.atan2(suv[1] - cuv[1], suv[0] - cuv[0])
    end_angle = math.atan2(euv[1] - cuv[1], euv[0] - cuv[0])
    sweep = _sweep_through(start_angle, end_angle, cuv, muv)
    if sweep is None or abs(sweep) < MIN_SWEEP_RAD:
        return _refuse_edge(ident, 'the arc projects to a point')
    if abs(abs(sweep) - _TWO_PI) < MIN_SWEEP_RAD:
        return ProjectedEntity('circle', ident, (cuv,), radius=radius)
    return ProjectedEntity(
        'arc', ident, (cuv,), radius=radius,
        start_angle=start_angle, sweep_angle=sweep)


def _project_circle_as_line(curve: ModelCurve, frame: SketchPlaneFrame,
                            ident: str):
    """Project an edge-on circle or arc to the true diameter span.

    Start / mid / end alone miss the extremes: those sit at in-plane
    angles 0 and π, where the arc is tangent to the projection
    direction. Include an extreme when the sweep covers it.
    """
    center = _xyz(curve.center)
    axis = _unit3(curve.axis) if curve.axis is not None else None
    try:
        radius = float(curve.radius)
    except (TypeError, ValueError):
        radius = 0.0
    if center is None or axis is None or radius < MIN_LENGTH_M:
        return _refuse_edge(ident, 'the circular edge has no centre or radius')
    along = _unit3(_cross(axis, frame.normal))
    if along is None:
        return _refuse_edge(ident, 'the edge projects to a point')
    up = _unit3(_cross(axis, along))
    if up is None:
        return _refuse_edge(ident, 'the edge projects to a point')

    params = []
    for point in (curve.start, curve.end, curve.midpoint):
        xyz = _xyz(point)
        if xyz is None:
            continue
        params.append(_dot(
            (xyz[0] - center[0], xyz[1] - center[1], xyz[2] - center[2]),
            along))
    if curve.closed:
        params.extend((-radius, radius))
    else:
        start_th = _circle_theta(curve.start, center, along, up)
        end_th = _circle_theta(curve.end, center, along, up)
        mid_th = _circle_theta(curve.midpoint, center, along, up)
        if start_th is None or end_th is None or mid_th is None:
            return _refuse_edge(ident, 'the arc has no position to project')
        sweep = _signed_sweep(start_th, end_th, mid_th)
        if sweep is None:
            return _refuse_edge(ident, 'the arc has no position to project')
        if _angle_in_sweep(0.0, start_th, sweep):
            params.append(radius)
        if _angle_in_sweep(math.pi, start_th, sweep):
            params.append(-radius)
    if len(params) < 2:
        return _refuse_edge(ident, 'the edge projects to a point')
    lo, hi = min(params), max(params)
    if hi - lo < MIN_LENGTH_M:
        return _refuse_edge(ident, 'the edge projects to a point')
    uv0 = _world_to_uv(frame, (
        center[0] + lo * along[0],
        center[1] + lo * along[1],
        center[2] + lo * along[2],
    ))
    uv1 = _world_to_uv(frame, (
        center[0] + hi * along[0],
        center[1] + hi * along[1],
        center[2] + hi * along[2],
    ))
    if uv0 is None or uv1 is None or _span(uv0, uv1) < MIN_LENGTH_M:
        return _refuse_edge(ident, 'the edge projects to a point')
    return ProjectedEntity('line', ident, (uv0, uv1))


def _axis_tilt_rad(axis, normal) -> Optional[float]:
    """Acute angle between ``axis`` and ``normal``, or None if degenerate."""
    a = _unit3(axis)
    n = _unit3(normal)
    if a is None or n is None:
        return None
    align = min(1.0, abs(_dot(a, n)))
    return math.acos(align)


def _circle_theta(point, center, along, up) -> Optional[float]:
    xyz = _xyz(point)
    if xyz is None:
        return None
    rel = (xyz[0] - center[0], xyz[1] - center[1], xyz[2] - center[2])
    return math.atan2(_dot(rel, up), _dot(rel, along))


def _signed_sweep(start: float, end: float, mid: Optional[float]) -> Optional[float]:
    ccw = end - start
    while ccw <= 0.0:
        ccw += _TWO_PI
    while ccw > _TWO_PI:
        ccw -= _TWO_PI
    cw = ccw - _TWO_PI
    if mid is None:
        return None
    delta = mid - start
    while delta < 0.0:
        delta += _TWO_PI
    while delta >= _TWO_PI:
        delta -= _TWO_PI
    return ccw if delta <= ccw + 1e-12 else cw


def _angle_in_sweep(theta: float, start: float, sweep: float) -> bool:
    delta = theta - start
    while delta < 0.0:
        delta += _TWO_PI
    while delta >= _TWO_PI:
        delta -= _TWO_PI
    if sweep >= 0.0:
        return delta <= sweep + 1e-9
    return delta >= (_TWO_PI + sweep) - 1e-9 or delta <= 1e-9


def _span_3(a, b) -> float:
    return math.sqrt(
        (float(a[0]) - float(b[0])) ** 2
        + (float(a[1]) - float(b[1])) ** 2
        + (float(a[2]) - float(b[2])) ** 2)


def _sweep_through(start: float, end: float, center, mid_uv) -> Optional[float]:
    """Sweep from ``start`` to ``end`` that passes through ``mid_uv``."""
    ccw = end - start
    while ccw <= 0.0:
        ccw += _TWO_PI
    while ccw > _TWO_PI:
        ccw -= _TWO_PI
    cw = ccw - _TWO_PI
    if mid_uv is None:
        return None
    mid = math.atan2(mid_uv[1] - center[1], mid_uv[0] - center[0])
    delta = mid - start
    while delta < 0.0:
        delta += _TWO_PI
    while delta >= _TWO_PI:
        delta -= _TWO_PI
    return ccw if delta <= ccw + 1e-12 else cw


def _curve_from_edge_id(part, ident: str):
    try:
        edge = part.named_edge(ident)
    except Exception as exc:
        return Refusal(str(exc), HINT_REFUSED_EDGE)
    return _curve_from_named_edge(edge)


def _curves_from_face_id(part, ident: str):
    try:
        face = part.named_face(ident)
    except Exception as exc:
        return Refusal(str(exc), HINT_REFUSED_EDGE)
    edges = _outer_named_edges(face)
    if isinstance(edges, Refusal):
        return edges
    curves = []
    for edge in edges:
        got = _curve_from_named_edge(edge)
        if isinstance(got, Refusal):
            return got
        curves.append(got)
    if not curves:
        reason = ''
        why = getattr(face, 'edges_unavailable_reason', None)
        if callable(why):
            reason = why() or ''
        if reason:
            return Refusal(
                f"Cannot convert '{ident}': {reason}.", HINT_OCC)
        return _refuse_edge(ident, 'the face has no outer loop to convert')
    return tuple(curves)


def _outer_named_edges(face):
    """Named edges of the face's outer wire, in wire order."""
    try:
        named = list(face.edges)
    except Exception as exc:
        ident = str(getattr(face, 'identifier', '') or 'that face')
        return Refusal(str(exc) or f"Cannot convert '{ident}'.", HINT_OCC)
    if not named:
        ident = str(getattr(face, 'identifier', '') or 'that face')
        why = getattr(face, 'edges_unavailable_reason', None)
        reason = why() if callable(why) else ''
        if reason:
            return Refusal(f"Cannot convert '{ident}': {reason}.", HINT_OCC)
        return Refusal(
            f"Cannot convert '{ident}': the face has no edges.",
            HINT_REFUSED_EDGE)
    occ_face = None
    getter = getattr(face, 'occ_face', None)
    if callable(getter):
        try:
            occ_face = getter()
        except Exception:
            occ_face = None
    ident = str(getattr(face, 'identifier', '') or 'that face')
    if occ_face is None:
        why = getattr(face, 'edges_unavailable_reason', None)
        reason = why() if callable(why) else ''
        if reason:
            return Refusal(f"Cannot convert '{ident}': {reason}.", HINT_OCC)
        return Refusal(
            MSG_NO_OUTER_LOOP.format(ident=ident), HINT_NO_OUTER_LOOP)
    outer = _outer_wire_edges(occ_face)
    if not outer:
        return Refusal(
            MSG_NO_OUTER_LOOP.format(ident=ident), HINT_NO_OUTER_LOOP)
    ordered = []
    used = set()
    for occ_edge in outer:
        for index, named_edge in enumerate(named):
            if index in used:
                continue
            bound = getattr(named_edge, 'occ_edge', None)
            try:
                got = bound() if callable(bound) else getattr(
                    named_edge, '_occ_edge', None)
            except Exception:
                got = None
            if got is None:
                continue
            try:
                same = bool(got.IsSame(occ_edge))
            except Exception:
                same = False
            if same:
                ordered.append(named_edge)
                used.add(index)
                break
    if not ordered:
        return Refusal(
            MSG_NO_OUTER_LOOP.format(ident=ident), HINT_NO_OUTER_LOOP)
    return tuple(ordered)


def _outer_wire_edges(occ_face) -> tuple:
    try:
        from OCC.Core.BRepTools import breptools
        from OCC.Core.TopAbs import TopAbs_EDGE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
    except ImportError:
        return ()
    try:
        wire = breptools.OuterWire(occ_face)
    except Exception:
        return ()
    if wire is None or wire.IsNull():
        return ()
    edges = []
    explorer = TopExp_Explorer(wire, TopAbs_EDGE)
    while explorer.More():
        edges.append(topods.Edge(explorer.Current()))
        explorer.Next()
    return tuple(edges)


def _curve_from_named_edge(edge) -> 'ModelCurve | Refusal':
    ident = str(getattr(edge, 'identifier', '') or 'that edge')
    frame = None
    getter = getattr(edge, 'frame', None)
    if callable(getter):
        try:
            frame = getter()
        except Exception:
            frame = None
    if frame is None:
        why = ''
        parent = getattr(edge, 'parent_face', None)
        reason_fn = getattr(parent, 'edges_unavailable_reason', None)
        if callable(reason_fn):
            why = reason_fn() or ''
        if why:
            return Refusal(f"Cannot convert '{ident}': {why}.", HINT_OCC)
        return _refuse_edge(ident, 'the edge is not a line or circular arc')
    kind = str(getattr(frame, 'kind', '') or '')
    if kind == 'line':
        try:
            start = _mm_to_m(edge.start)
            end = _mm_to_m(edge.end)
        except Exception as exc:
            return Refusal(str(exc), HINT_OCC)
        return ModelCurve(ident, 'line', start, end, planar=True)
    if kind == 'circle':
        try:
            start = _mm_to_m(edge.start)
            end = _mm_to_m(edge.end)
            mid = _mm_to_m(edge.midpoint)
        except Exception as exc:
            return Refusal(str(exc), HINT_OCC)
        center = _xyz(getattr(frame, 'point', None))
        axis = _xyz(getattr(frame, 'axis', None))
        radius = getattr(frame, 'radius', None)
        closed = start is not None and end is not None and _span_3(
            start, end) < MIN_LENGTH_M
        if not closed:
            closed = _occ_edge_is_closed(edge)
        return ModelCurve(
            ident, 'circle', start or center, end or center,
            midpoint=mid, center=center, axis=axis, radius=radius,
            planar=True, closed=closed)
    return _refuse_edge(ident, 'the edge is not a line or circular arc')


def _occ_edge_is_closed(edge) -> bool:
    occ = None
    getter = getattr(edge, 'occ_edge', None)
    if callable(getter):
        try:
            occ = getter()
        except Exception:
            occ = None
    if occ is None:
        return False
    try:
        from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
        curve = BRepAdaptor_Curve(occ)
        if bool(curve.IsClosed()):
            return True
        sweep = float(curve.LastParameter()) - float(curve.FirstParameter())
        return abs(abs(sweep) - _TWO_PI) < 1e-6
    except Exception:
        return False


def _mm_to_m(point) -> Optional[tuple]:
    triple = _xyz(point)
    if triple is None:
        return None
    return (triple[0] * 1e-3, triple[1] * 1e-3, triple[2] * 1e-3)


def _entity_lines(projected, unit: str, used: set, angle_unit: str):
    """``sk.point`` / ``sk.line`` / ``sk.arc`` / ``sk.circle`` + locks.

    Lines fix both ends. Circles lock the centre and the radius.
    Arcs lock the centre, the radius, the start angle and the
    sweep (5 residuals, none redundant). Standalone start/end
    points are not emitted — they would be untied from the arc.
    Nearby ends share a point or write ``A1.start`` / ``A1.end``.
    Two locked arc ends are not coincident — that over-defines.
    """
    from kenforma.ui.sketch_emit import _angle_text, _next_names

    minted = []
    point_lines = []
    entity_lines = []
    fixed = []
    radius_locks = []
    angle_locks = []
    arc_ends = []

    def point_name(uv):
        for existing, name in minted:
            if _near_uv(existing, uv):
                return name
        name = _next_point_names(used, 1)[0]
        minted.append((uv, name))
        point_lines.append(_point_text(name, uv, unit))
        fixed.append(name)
        return name

    def end_ref(uv):
        for expr, existing in arc_ends:
            if _near_uv(existing, uv):
                return expr
        return point_name(uv)

    planned = []
    for item in projected:
        if item.kind == 'line':
            name = _next_names(used, 'L', 1)[0]
            planned.append(('line', item, name))
            continue
        center = point_name(item.points[0])
        radius = _length_text(item.radius, unit)
        if item.kind == 'circle':
            name = _next_names(used, 'C', 1)[0]
            planned.append(('circle', item, name, center, radius))
            continue
        name = _next_names(used, 'A', 1)[0]
        start_uv = _arc_end_uv(item, 'start')
        end_uv = _arc_end_uv(item, 'end')
        start_txt = _angle_text(item.start_angle, angle_unit)
        sweep_txt = _angle_text(item.sweep_angle, angle_unit)
        planned.append((
            'arc', item, name, center, radius,
            start_txt, sweep_txt, start_uv, end_uv))
        arc_ends.append((f'{name}.start', start_uv))
        arc_ends.append((f'{name}.end', end_uv))

    def emit_row(row):
        kind = row[0]
        if kind == 'line':
            _item, name = row[1], row[2]
            a = end_ref(_item.points[0])
            b = end_ref(_item.points[1])
            entity_lines.append(f'{name} = sk.line({a}, {b})')
            return
        if kind == 'circle':
            _item, name, center, radius = row[1], row[2], row[3], row[4]
            entity_lines.append(f'{name} = sk.circle({center}, {radius})')
            radius_locks.append((name, radius))
            return
        (_item, name, center, radius,
         start_txt, sweep_txt, _suv, _euv) = row[1:]
        entity_lines.append(
            f'{name} = sk.arc({center}, {radius}, '
            f'{start_txt}, {sweep_txt})')
        radius_locks.append((name, radius))
        angle_locks.append((name, start_txt, sweep_txt))

    for row in planned:
        if row[0] != 'line':
            emit_row(row)
    for row in planned:
        if row[0] == 'line':
            emit_row(row)
    created = [row[2] for row in planned]
    locks = [f'sk.fixed_point({name})' for name in fixed]
    locks.extend(
        f'sk.radius({name}) == {radius}' for name, radius in radius_locks)
    for name, start_txt, sweep_txt in angle_locks:
        locks.append(f'sk.start_angle({name}) == {start_txt}')
        locks.append(f'sk.sweep_angle({name}) == {sweep_txt}')
    lines = list(point_lines)
    lines.extend(entity_lines)
    if locks:
        lines.append(f'sk.constrain({", ".join(locks)})')
    return lines, tuple(created)
