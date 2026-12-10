"""
kenforma.ui.product_path_mate
=============================
Ctrl+K Path Mate… — source adapter. No Qt.

Pick-first, the SolidWorks / Fusion way. A viewport pick fills the
form: a vertex fills the point fields, a straight edge fills the two
path points. The X / Y / Z fields stay visible and editable as the
typed fallback, in mm at the display precision. A curved edge is
refused with a plain note and the fields are left as they were; it
is never approximated by a chord.

The write is the kernel API as it is today, unchanged::

    asm.mate_path(slider.vertex('path_point', point=(x, y, z)),
                  rail.path('path_rail', points=((x0, y0, z0),
                                                 (x1, y1, z1))),
                  name='path')

Coordinates are part-frame SI metres (``VertexRef.point_local`` /
``PathRef.points_local``). The pick is resolved on the unposed solid
(``world_to_local`` through ``instance_pick_transform``, the same
site the viewport's edge pick uses) and then carried through the
part pose ``P`` so ``inst.transform @ (P @ p)`` is the picked point.

Always appends after the last top-level statement. Preview never
mutates the live assembly; preflight is ``copy.deepcopy``. After the
write a cache-off verify re-run must settle the named path mate.
"""

from __future__ import annotations

import copy
import math
import os
from dataclasses import dataclass

from kenforma.ui._numeric_text import (
    decimal_comma_hint,
    normalize_numeric_text,
    other_unit_hint,
    unit_suffix_hint,
)
from kenforma.ui.hole_emit import replacement_span
from kenforma.ui.mate_emit import (
    _assembly_name,
    existing_mate_names,
    instance_variables,
)
from kenforma.ui.picking import Refusal
from kenforma.ui.product_extrude_conditions import (
    current_source,
    window_is_assembly,
)
from kenforma.ui.rebuild_after_edit import (
    ROLLBACK_EDIT_KEPT,
    run_after_edit,
    show_kept_edit,
    try_roll_back_edit,
)
from kenforma.ui.sketch_emit import SourceEdit, _parse
from kenforma.ui.source_undo import apply_replace_spans


KEY = 'path_mate'
KEY_PATH_MATE = KEY
TITLE = 'Path Mate…'
KEYWORDS = (
    'path mate', 'path', 'mate path', 'slide along', 'slider', 'rail',
    'follow edge', 'point on edge',
)
GROUP = 'Assembly'
CTX = 'assembly'
CHECKPOINT_ENV = 'KENFORMA_FEATURE_CHECKPOINTS'
NO_CACHE_ENV = 'KENFORMA_NO_CACHE'
OK_TOOLTIP = 'Add the path mate and re-solve.'
OBJECT_NAME = 'pathMateDialog'
HOST_FALLBACK = 'asm'
RESIDUAL_LIMIT = 1e-6
#: Display precision for picked coordinates: mm, six decimals, trailing
#: zeros stripped (the sketch dialogs' ``_MM_DECIMALS``).
MM_DECIMALS = 6
#: Below this a typed or picked path is a point (the kernel refuses it).
MIN_PATH_MM = 1e-6
_ZWSP = '\u200b'

AXES = ('X', 'Y', 'Z')
POINT_FIELDS = tuple(f'Point {axis}' for axis in AXES)
START_FIELDS = tuple(f'Path start {axis}' for axis in AXES)
END_FIELDS = tuple(f'Path end {axis}' for axis in AXES)

ASSEMBLY_ONLY = (
    'Path Mate works on an assembly. Open an assembly document first.'
)
NEED_TWO_PARTS = (
    'Path Mate needs two components that each have their own variable '
    'in the script: one that slides and one that holds the path. Insert '
    'another part with name= and its own variable, then open Path Mate '
    'again.'
)
SAME_PART = (
    'The point and the path must be on different components. Choose '
    'another Path component.'
)
FIELD_EMPTY = 'Enter {field} in mm.'
FIELD_NOT_NUMBER = '{field} must be a number in mm, not {text}.'
FIELD_NOT_FINITE = '{field} must be a finite number in mm.'
ZERO_PATH = (
    'The path start and end are the same point. Pick a straight edge or '
    'type two different points.'
)
# Pick refusals lead with the remedy: at 26 px / DPI 144 on a 533 px
# screen the note scroller shows only its first lines (#4232 UXC F1).
CURVED_EDGE = (
    'Pick a straight edge or type the path points. That edge on {inst} '
    'is curved, and Path Mate follows a straight edge only, so the '
    'fields were not changed.'
)
NOT_A_VERTEX_OR_EDGE = (
    'Pick a vertex for the point or a straight edge for the path. That '
    'click on {inst} is not on a vertex or an edge, so the fields were '
    'not changed.'
)
PICK_NO_VARIABLE = (
    'That pick is on {inst}, which has no variable in the script, so the '
    'fields were not changed.'
)
PICK_NO_EDGES = (
    'Type the coordinates instead. The edges of {inst} could not be '
    'read, so the fields were not changed.'
)
PICKED_POINT = 'Point set from the vertex picked on {inst}.'
PICKED_PATH = 'Path set from the straight edge picked on {inst}.'
NOT_SETTLED = (
    'The path mate from {point} to the path on {path} did not settle. '
    'The edit was rolled back. Choose a point and a path the solver can '
    'meet.'
)
UNCHANGED = (
    'The mate was not added: {error}. The edit was rolled back.'
)
NOT_WRITTEN = (
    'The mate was not added: {error}. Nothing was written.'
)
ADDED_LINE = 'Added {call} at line {lineno}.'
KERNEL_PREFIX = 'Assembly.mate_path:'
_KERNEL_WORDS = (
    ('instances', 'components'),
    ('instance', 'component'),
)


# ── geometry: picks (OpenCASCADE boundary in edge_segments only) ──────────────

@dataclass(frozen=True)
class EdgeSegment:
    """One named edge of the built solid, unposed part frame, mm."""
    identifier: str
    start_mm:   tuple
    end_mm:     tuple
    straight:   bool


@dataclass(frozen=True)
class PathPick:
    """What one viewport pick means for the form.

    ``kind`` is ``'vertex'`` (``point_mm`` set), ``'edge'``
    (``points_mm`` set) or ``'refuse'`` (``message`` set). Coordinates
    are part-frame mm (pose applied), ready for the fields.
    """
    kind:      str
    instance:  str = ''
    point_mm:  tuple = ()
    points_mm: tuple = ()
    message:   str = ''


def edge_segments(part) -> tuple:
    """``(segments, reason)`` for every named edge of ``part``.

    The one OpenCASCADE call site: ``NamedFace.edges`` ``_occ_edge``,
    its first/last vertex (orientation-aware) and whether the curve is
    a line (``GeomAbs_Line``). ``reason`` is non-empty when no edge
    could be read (no OCC, or no named edges). Nothing is guessed.
    """
    try:
        from OCC.Core.BRep import BRep_Tool
        from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
        from OCC.Core.GeomAbs import GeomAbs_Line
        from OCC.Core.TopExp import topexp
    except ImportError:
        return (), 'OpenCASCADE is not available'
    if part is None:
        return (), 'the component has no part'
    out = []
    seen = set()
    try:
        faces = list(part.named_faces())
    except Exception as exc:
        return (), format_exception(exc)
    for face in faces:
        try:
            edges = list(face.edges)
        except Exception:
            continue
        for edge in edges:
            occ = getattr(edge, '_occ_edge', None)
            ident = str(getattr(edge, 'identifier', '') or '')
            if occ is None or not ident or ident in seen:
                continue
            try:
                curve = BRepAdaptor_Curve(occ)
                straight = curve.GetType() == GeomAbs_Line
                p0 = BRep_Tool.Pnt(topexp.FirstVertex(occ, True))
                p1 = BRep_Tool.Pnt(topexp.LastVertex(occ, True))
            except Exception:
                continue
            seen.add(ident)
            out.append(EdgeSegment(
                identifier=ident,
                start_mm=(float(p0.X()), float(p0.Y()), float(p0.Z())),
                end_mm=(float(p1.X()), float(p1.Y()), float(p1.Z())),
                straight=bool(straight),
            ))
    if not out:
        return (), 'the part has no named edges on the built solid'
    return tuple(out), ''


def _distance(a, b) -> float:
    return math.sqrt(sum((float(x) - float(y)) ** 2 for x, y in zip(a, b)))


def _pick_tolerance_mm() -> float:
    from kenforma.gpu.face_pick import DEFAULT_TOLERANCE_M, MM_PER_M
    return float(DEFAULT_TOLERANCE_M) * float(MM_PER_M)


def resolve_local_pick(segments, local_mm, edge: str = '',
                       *, tolerance_mm: float | None = None) -> tuple:
    """``(kind, payload)`` for an unposed local point in mm.

    A B-rep vertex within the edge-pick tolerance wins (``'vertex'``,
    the exact vertex coordinates). Else the viewport's named ``edge``:
    straight gives ``'edge'`` with its two exact end points, curved
    gives ``'curved'``. Else ``'none'``. Never a chord or a projection.
    """
    tol = _pick_tolerance_mm() if tolerance_mm is None else float(tolerance_mm)
    best = None
    for seg in segments:
        for vertex in (seg.start_mm, seg.end_mm):
            d = _distance(vertex, local_mm)
            if d <= tol and (best is None or d < best[0]):
                best = (d, tuple(float(v) for v in vertex))
    if best is not None:
        return 'vertex', best[1]
    ident = str(edge or '').strip()
    if ident:
        for seg in segments:
            if seg.identifier != ident:
                continue
            if not seg.straight:
                return 'curved', ident
            return 'edge', (seg.start_mm, seg.end_mm)
    return 'none', None


def _pose_matrix(part):
    import numpy as np
    pose = getattr(part, '_pose', None) if part is not None else None
    if pose is None:
        return np.eye(4)
    return np.asarray(pose, dtype=float)


def _apply_pose(part, point_mm) -> tuple:
    import numpy as np
    P = _pose_matrix(part)
    p = np.array([float(point_mm[0]), float(point_mm[1]),
                  float(point_mm[2]), 1000.0]) / 1000.0
    out = (P @ p)[:3] * 1000.0
    return tuple(float(v) for v in out)


def _pick_site(inst):
    """4x4 local->world the viewport draws and picks with (one rule)."""
    from kenforma.ui.gl.viewport import instance_pick_transform
    return instance_pick_transform(inst)


def last_pick_result(window):
    """The viewport's last rich ``PickResult``, or ``None``.

    Same lookup order as the Mounting Boss seed: window, viewport,
    then the viewport's GL child.
    """
    if window is None:
        return None
    result = getattr(window, '_last_pick_result', None)
    if result is not None:
        return result
    viewport = getattr(window, '_viewport', None)
    if viewport is None:
        return None
    result = getattr(viewport, '_last_pick_result', None)
    if result is not None:
        return result
    gl = getattr(viewport, '_gl', None)
    return getattr(gl, '_last_pick_result', None) if gl is not None else None


def path_pick_from_result(window, result, *, segments_of=None):
    """Map one ``PickResult`` to a :class:`PathPick`, or ``None``.

    ``None`` when there is no hit with a world point (nothing to say).
    ``segments_of`` defaults to :func:`edge_segments`.
    """
    if result is None:
        return None
    point = getattr(result, 'point', None)
    inst_name = str(getattr(result, 'instance_name', '') or '').strip()
    if point is None or not inst_name:
        return None
    variables = instance_variable_map(current_source(window))
    if inst_name not in variables:
        return PathPick('refuse', inst_name,
                        message=PICK_NO_VARIABLE.format(inst=inst_name))
    assembly = current_assembly(window)
    inst = None
    getter = getattr(assembly, 'get_instance', None)
    if callable(getter):
        try:
            inst = getter(inst_name)
        except Exception:
            inst = None
    part = getattr(inst, 'part', None)
    if inst is None or part is None:
        return PathPick('refuse', inst_name,
                        message=PICK_NO_EDGES.format(inst=inst_name))
    segments, reason = (segments_of or edge_segments)(part)
    if reason or not segments:
        return PathPick('refuse', inst_name,
                        message=PICK_NO_EDGES.format(inst=inst_name))
    try:
        from kenforma.gpu.face_pick import MM_PER_M, world_to_local
        local = world_to_local(point, _pick_site(inst))
    except Exception:
        return PathPick('refuse', inst_name,
                        message=PICK_NO_EDGES.format(inst=inst_name))
    local_mm = tuple(float(v) * float(MM_PER_M) for v in local[:3])
    kind, payload = resolve_local_pick(
        segments, local_mm, getattr(result, 'edge', None) or '')
    if kind == 'vertex':
        return PathPick('vertex', inst_name,
                        point_mm=_apply_pose(part, payload))
    if kind == 'edge':
        start, end = payload
        return PathPick('edge', inst_name, points_mm=(
            _apply_pose(part, start), _apply_pose(part, end)))
    if kind == 'curved':
        return PathPick('refuse', inst_name,
                        message=CURVED_EDGE.format(inst=inst_name))
    return PathPick('refuse', inst_name,
                    message=NOT_A_VERTEX_OR_EDGE.format(inst=inst_name))


# ── text ──────────────────────────────────────────────────────────────────────

def format_mm(value) -> str:
    """Display precision: six decimals, trailing zeros stripped."""
    number = float(value)
    if not math.isfinite(number):
        return repr(number)
    text = f'{number:.{MM_DECIMALS}f}'.rstrip('0').rstrip('.')
    if text in ('-0', '', '+0'):
        text = '0'
    return text


def parse_mm(text, field: str) -> tuple:
    """``(value_mm, '')`` or ``(None, refusal)``. Plain, no kernel words."""
    raw = '' if text is None else str(text).strip()
    if not raw:
        return None, FIELD_EMPTY.format(field=field)
    hint = decimal_comma_hint(raw)
    if hint:
        return None, f'{field}: {hint}'
    hint = unit_suffix_hint(raw, 'mm', same_unit_only=True)
    if hint:
        return None, f'{field}: {hint}'
    hint = other_unit_hint(raw, field, 'mm')
    if hint:
        return None, hint
    folded = normalize_numeric_text(raw)
    try:
        value = float(folded)
    except (TypeError, ValueError):
        return None, FIELD_NOT_NUMBER.format(field=field, text=raw)
    if not math.isfinite(value):
        return None, FIELD_NOT_FINITE.format(field=field)
    return value, ''


def _metres_literal(value_mm: float) -> str:
    metres = round(float(value_mm) / 1000.0, 12)
    if metres == 0.0:
        metres = 0.0
    return repr(metres)


def _triple(values_mm) -> str:
    return '(' + ', '.join(_metres_literal(v) for v in values_mm) + ')'


def current_assembly(window):
    """Live assembly on ``window._mate_result``, or ``None``."""
    return getattr(getattr(window, '_mate_result', None), 'assembly', None)


def instance_variable_map(source: str) -> dict[str, str]:
    tree = _parse(source or '')
    if isinstance(tree, Refusal):
        return {}
    return instance_variables(tree)


def instance_rows(window) -> tuple[tuple[str, str], ...]:
    """``(label, instance_name)`` in insert order, only named variables."""
    variables = instance_variable_map(current_source(window))
    if not variables:
        return ()
    rows: list[tuple[str, str]] = []
    seen: set[str] = set()
    for inst in getattr(current_assembly(window), 'instances', ()) or ():
        name = str(getattr(inst, 'name', '') or '').strip()
        if name and name in variables and name not in seen:
            rows.append((name, name))
            seen.add(name)
    for name in variables:
        if name not in seen:
            rows.append((name, name))
            seen.add(name)
    return tuple(rows)


def seed_path_mate_from_selection(selection):
    """``(point_component, path_component)`` from the face preselection.

    Pick order, one entry per instance: the first instance is the
    point (slider), the second the path (rail). ``None`` when empty
    or unreadable; a missing role is ``''``.
    """
    if selection is None or isinstance(selection, (str, bytes)):
        return None
    try:
        items = list(selection)
    except TypeError:
        return None
    order: list[str] = []
    for item in items:
        if not isinstance(item, (tuple, list)) or len(item) < 1:
            continue
        inst = str(item[0] or '').strip()
        if inst and inst not in order:
            order.append(inst)
    if not order:
        return None
    return (order[0], order[1] if len(order) > 1 else '')


def path_mate_disabled_reason(window) -> str:
    if not window_is_assembly(window):
        return ASSEMBLY_ONLY
    if len(instance_variable_map(current_source(window))) < 2:
        return NEED_TWO_PARTS
    return ''


def path_mate_command_enabled(window) -> bool:
    return not path_mate_disabled_reason(window)


def next_path_name(source: str) -> str:
    existing = set(existing_mate_names(source or ''))
    if 'path' not in existing:
        return 'path'
    n = 2
    while f'path_{n}' in existing:
        n += 1
    return f'path_{n}'


def format_path_mate_call(
    var_point: str, point_mm, var_path: str, start_mm, end_mm, name: str,
    *, host: str = HOST_FALLBACK,
) -> str:
    """One ``host.mate_path`` call; mm fields written as SI metres."""
    return (
        f'{host}.mate_path('
        f'{var_point}.vertex({name + "_point"!r}, point={_triple(point_mm)}), '
        f'{var_path}.path({name + "_rail"!r}, points=('
        f'{_triple(start_mm)}, {_triple(end_mm)})), '
        f'name={name!r})'
    )


def added_status(call: str, lineno: int) -> str:
    return ADDED_LINE.format(call=call, lineno=lineno)


def not_settled_message(inst_point: str, inst_path: str) -> str:
    return NOT_SETTLED.format(
        point=inst_point or 'the point component',
        path=inst_path or 'the path component')


def user_facing_error(error: str) -> str:
    """Kernel prefix off, trailing period off, so the wrapper has one stop."""
    text = (error or '').strip() or 'rebuild failed'
    if text.startswith(KERNEL_PREFIX):
        text = text[len(KERNEL_PREFIX):].lstrip()
    for kernel, plain in _KERNEL_WORDS:
        text = text.replace(kernel, plain)
    return text.rstrip('.')


def unchanged_message(error: str) -> str:
    return UNCHANGED.format(error=user_facing_error(error))


def not_written_message(error: str) -> str:
    return NOT_WRITTEN.format(error=user_facing_error(error))


def strip_zwsp(text: str) -> str:
    return (text or '').replace(_ZWSP, '')


def wrap_note_breaks(text: str) -> str:
    """ZWSP so a long call echo can wrap."""
    clean = strip_zwsp(text or '')
    if 'mate_path(' in clean:
        return clean.replace('mate_path(', 'mate_path(' + _ZWSP)
    return clean


def format_exception(exc: BaseException) -> str:
    text = str(exc).strip()
    return text or exc.__class__.__name__


def parse_selection(selection) -> tuple:
    """``(inst_point, point, inst_path, start, end, '')`` or a refusal.

    ``selection`` is ``(inst_point, px, py, pz, inst_path, sx, sy, sz,
    ex, ey, ez)`` as typed. On refusal the last item is the sentence.
    """
    texts = _unwrap_selection(selection)
    inst_point, inst_path = texts[0], texts[4]
    values = []
    labels = POINT_FIELDS + START_FIELDS + END_FIELDS
    raw = texts[1:4] + texts[5:11]
    for label, text in zip(labels, raw):
        value, error = parse_mm(text, label)
        if error:
            return inst_point, (), inst_path, (), (), error
        values.append(value)
    return (inst_point, tuple(values[0:3]), inst_path,
            tuple(values[3:6]), tuple(values[6:9]), '')


def validate_path_mate(selection) -> str:
    """Live-dialog / Qt-free refusal, or ``''`` when OK may write."""
    inst_point, _point, inst_path, start, end, error = parse_selection(
        selection)
    if inst_point and inst_point == inst_path:
        return SAME_PART
    if error:
        return error
    if _distance(start, end) <= MIN_PATH_MM:
        return ZERO_PATH
    return ''


def preflight_path_mate(assembly, inst_point, point_mm, inst_path,
                        start_mm, end_mm, name: str) -> str:
    """Empty when deepcopy + ``mate_path`` + ``solve_assembly`` runs."""
    if assembly is None:
        return 'the assembly is missing'
    try:
        clone = copy.deepcopy(assembly)
        a = clone.get_instance(inst_point)
        b = clone.get_instance(inst_path)
        clone.mate_path(
            a.vertex(name + '_point',
                     point=tuple(float(v) / 1000.0 for v in point_mm)),
            b.path(name + '_rail', points=(
                tuple(float(v) / 1000.0 for v in start_mm),
                tuple(float(v) / 1000.0 for v in end_mm))),
            name=name)
        from kenforma.assembly.solver import solve_assembly
        solve_assembly(clone)
    except Exception as exc:
        return format_exception(exc)
    return ''


def plan_path_mate(source: str, inst_point: str, point_mm, inst_path: str,
                   start_mm, end_mm) -> 'SourceEdit | Refusal':
    """Append ``host.mate_path`` after the last top-level statement."""
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    variables = instance_variables(tree)
    var_point = variables.get(inst_point)
    var_path = variables.get(inst_path)
    if not var_point or not var_path:
        return _refuse(NEED_TWO_PARTS)
    host = _assembly_name(tree) or HOST_FALLBACK
    name = next_path_name(source)
    call = format_path_mate_call(
        var_point, point_mm, var_path, start_mm, end_mm, name, host=host)
    body = source if (not source or source.endswith('\n')) else source + '\n'
    call_line = body.count('\n') + 1
    return SourceEdit(
        text=body + call + '\n',
        call_line=call_line,
        summary=added_status(call, call_line),
        base=source,
    )


def _fail(window, message: str) -> Refusal:
    refused = _refuse(message)
    _show_window_error(window, refused)
    return refused


def apply_path_mate_to_window(window, selection) -> 'SourceEdit | Refusal':
    """One write, seam rebuild, then a cache-off verify re-run."""
    if not window_is_assembly(window):
        return _fail(window, ASSEMBLY_ONLY)
    note = validate_path_mate(selection)
    if note:
        return _fail(window, note)
    inst_point, point, inst_path, start, end, _err = parse_selection(
        selection)
    source = current_source(window)
    if len(instance_variable_map(source)) < 2:
        return _fail(window, NEED_TWO_PARTS)
    edit = plan_path_mate(source, inst_point, point, inst_path, start, end)
    if isinstance(edit, Refusal):
        _show_window_error(window, edit)
        return edit
    name = next_path_name(source)
    try:
        pre = preflight_path_mate(
            current_assembly(window), inst_point, point, inst_path,
            start, end, name)
    except Exception as exc:
        return _fail(window, not_written_message(format_exception(exc)))
    if pre:
        return _fail(window, not_written_message(pre))
    prior_dirty = bool(getattr(window, '_dirty', False))
    if not _write_edit(window, source, edit):
        return _fail(window, not_written_message('the editor rejected the write'))
    if hasattr(window, '_dirty'):
        window._dirty = True
    update = getattr(window, '_update_title', None)
    if callable(update):
        update()
    outcome = run_after_edit(window)
    if outcome.should_roll_back:
        return _roll_back(
            window, source, edit, prior_dirty,
            unchanged_message(outcome.message),
            kept_message=outcome.message)
    try:
        verified = _verify_edited_source(
            edit.text, file_path=_file_path_of(window), use_cache=False)
    except Exception as exc:
        return _roll_back(
            window, source, edit, prior_dirty,
            unchanged_message(format_exception(exc)))
    if verified is None or not getattr(verified, 'success', False):
        error = _first_error(verified) or 'rebuild failed'
        return _roll_back(
            window, source, edit, prior_dirty, unchanged_message(error))
    if path_did_not_settle(verified, name):
        return _roll_back(
            window, source, edit, prior_dirty,
            not_settled_message(inst_point, inst_path))
    go = getattr(getattr(window, '_editor', None), 'go_to_line', None)
    if callable(go) and edit.call_line:
        go(edit.call_line)
    _show_window_ok(window, edit.summary)
    return edit


def bind_path_mate(window):
    """Zero-arg palette trigger. Imports the dialog only when fired.

    Modeless, on the one pick session (``kenforma.ui.pick_session``,
    the Fillet / Shell pattern): while the form is open a viewport
    click fills it and writes nothing. OK is the only write.
    """

    def _run():
        from kenforma.ui.product_path_mate_dialog import open_path_mate

        return open_path_mate(window)

    return _run


def path_residual(result, name: str):
    """Named path residual on a verify ``RunResult``, or ``None``."""
    solve = getattr(result, 'assembly_solve_result', None)
    if solve is None:
        solve = getattr(getattr(result, 'assembly', None), '_last_solve', None)
    residuals = getattr(solve, 'residuals', None) or {}
    if name not in residuals:
        return None
    try:
        return float(residuals[name])
    except (TypeError, ValueError):
        return None


def path_did_not_settle(result, name: str) -> bool:
    """True when verify must refuse: not converged, or residual too large."""
    solve = getattr(result, 'assembly_solve_result', None)
    if solve is None:
        solve = getattr(getattr(result, 'assembly', None), '_last_solve', None)
    if solve is None or not getattr(solve, 'converged', False):
        return True
    residual = path_residual(result, name)
    if residual is None:
        return True
    return abs(residual) > RESIDUAL_LIMIT


def _unwrap_selection(selection) -> tuple:
    if isinstance(selection, (tuple, list)) and len(selection) >= 11:
        return tuple(str(selection[i] or '').strip() for i in range(11))
    return ('',) * 11


def _file_path_of(window) -> str:
    path = getattr(window, '_file_path', None)
    return '<unsaved>' if path is None else str(path)


def _write_edit(window, source: str, edit: SourceEdit) -> bool:
    replace_fn = getattr(window, '_replace_feature_source', None)
    if callable(replace_fn):
        return bool(replace_fn(edit.text, label=edit.summary))
    editor = getattr(window, '_editor', None)
    writer = getattr(editor, 'replace_spans', None)
    if callable(writer):
        span = replacement_span(source, edit.text)
        if span is None:
            return True
        stack = getattr(window, '_feature_source_undo', lambda: None)()
        apply_replace_spans(
            writer, [span], label=edit.summary, source_undo=stack)
        return True
    if editor is not None and hasattr(editor, 'setText'):
        editor.setText(edit.text)
        return True
    return False


def _verify_edited_source(text: str, *, file_path: str = '<unsaved>',
                          use_cache: bool = False):
    """Re-run the edited source with cache and checkpoints off. Restore env."""
    from kenforma.runner import KenformaRunner

    keys = (CHECKPOINT_ENV, NO_CACHE_ENV)
    present = {key: key in os.environ for key in keys}
    previous = {key: os.environ.get(key) for key in keys}
    try:
        if not use_cache:
            os.environ[CHECKPOINT_ENV] = '0'
            os.environ[NO_CACHE_ENV] = '1'
        runner = KenformaRunner()
        path = file_path or '<unsaved>'
        if path != '<unsaved>':
            return runner.run(path, source=text)
        return runner.run_source(text, path)
    finally:
        for key in keys:
            if present[key]:
                os.environ[key] = previous[key]
            else:
                os.environ.pop(key, None)


def _first_error(result) -> str:
    for item in list(getattr(result, 'errors', None) or ()):
        text = str(item).strip() if item is not None else ''
        if text:
            return text
    return ''


def _roll_back(window, source, edit, prior_dirty, message, *,
               kept_message=None):
    restored = try_roll_back_edit(
        window, source, edit.text, prior_dirty=prior_dirty, rebuild=True)
    if not restored:
        refused = Refusal(ROLLBACK_EDIT_KEPT, kept_message or message)
        show_kept_edit(window, refused)
        return refused
    refused = _refuse(message)
    _show_window_error(window, refused)
    return refused


def _refuse(message: str) -> Refusal:
    return Refusal((message or '').strip() or not_written_message(
        'rebuild failed'))


def _show_window_error(window, refused: Refusal) -> None:
    show = getattr(getattr(window, '_statusbar', None), 'show_error', None)
    if callable(show):
        show(str(refused))


def _show_window_ok(window, text: str) -> None:
    show = getattr(getattr(window, '_statusbar', None), 'show_message', None)
    if callable(show):
        show(text)


__all__ = (
    'ADDED_LINE', 'ASSEMBLY_ONLY', 'CHECKPOINT_ENV', 'CTX', 'CURVED_EDGE',
    'EdgeSegment', 'END_FIELDS', 'FIELD_EMPTY', 'FIELD_NOT_NUMBER', 'GROUP',
    'KEY', 'KEYWORDS', 'KEY_PATH_MATE', 'MM_DECIMALS', 'NEED_TWO_PARTS',
    'NOT_A_VERTEX_OR_EDGE', 'NOT_SETTLED', 'NOT_WRITTEN', 'NO_CACHE_ENV',
    'OBJECT_NAME', 'OK_TOOLTIP', 'PICKED_PATH', 'PICKED_POINT',
    'PICK_NO_EDGES', 'PICK_NO_VARIABLE', 'POINT_FIELDS', 'PathPick',
    'SAME_PART', 'START_FIELDS', 'TITLE', 'UNCHANGED', 'ZERO_PATH',
    'apply_path_mate_to_window', 'bind_path_mate', 'current_assembly',
    'edge_segments', 'format_mm', 'format_path_mate_call', 'instance_rows',
    'last_pick_result', 'next_path_name', 'not_settled_message',
    'not_written_message', 'parse_mm', 'parse_selection',
    'path_did_not_settle', 'path_mate_command_enabled',
    'path_mate_disabled_reason', 'path_pick_from_result',
    'plan_path_mate', 'preflight_path_mate', 'resolve_local_pick',
    'seed_path_mate_from_selection', 'strip_zwsp', 'unchanged_message',
    'validate_path_mate', 'wrap_note_breaks',
)
