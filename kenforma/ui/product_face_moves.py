"""
kenforma.ui.product_face_moves
==============================
Ctrl+K Move Face… / Rotate Face… — candidates, validation, source emit.

No Qt. The dialog collects a :class:`FaceMoveSpec`; this module lists
named planar faces, refuses illegal values with the product sentences,
preflights the public ``Part.move_face`` / ``Part.rotate_face`` call on
a deepcopy, and writes one statement after the last part line. Apply is
history-based: it does not edit earlier features.
"""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass
from typing import Optional

from kenforma.geometry.face_frame import named_face_frame
from kenforma.geometry.registry import FaceNotActiveError
from kenforma.ui._numeric_text import (
    decimal_comma_hint,
    normalize_numeric_text,
    other_unit_hint,
    unit_suffix_hint,
)
from kenforma.ui._source_rewrite import ensure_unit_import
from kenforma.ui.dimension_drag import _mm_per_unit
from kenforma.ui.feature_name import feature_name_message, names_in_use
from kenforma.ui.hole_emit import _last_part_line
from kenforma.ui.offset_face_emit import insertion_unit_conflict
from kenforma.ui.picking import Refusal
from kenforma.ui.product_extrude_conditions import (
    current_source,
    document_angle_unit,
    document_length_unit,
    list_named_faces,
    window_is_assembly,
    _bind_unit_expr,
    _canonical_angle_name,
    _canonical_length_name,
    _show_window_error,
)
from kenforma.ui.rebuild_after_edit import (
    ROLLBACK_EDIT_KEPT,
    run_after_edit,
    show_kept_edit,
    try_roll_back_edit,
)
from kenforma.ui.sketch_emit import (
    SourceEdit,
    _parse,
    _part_name,
)


KEY_MOVE_FACE = 'move_face'
KEY_ROTATE_FACE = 'rotate_face'
TITLE_MOVE_FACE = 'Move Face…'
TITLE_ROTATE_FACE = 'Rotate Face…'
MOVE_FACE_KEYWORDS = ('move', 'face', 'direct edit', 'push', 'pull')
ROTATE_FACE_KEYWORDS = ('rotate', 'tilt', 'face', 'direct edit')

MODE_MOVE = 'move'
MODE_ROTATE = 'rotate'
AXIS_EDGE = 'edge'
AXIS_WORLD = 'world'

ASSEMBLY_REFUSAL = (
    'Move and Rotate Face work on a part. Open a part document first.'
)
NEED_PLANAR = (
    'Move and Rotate Face need a named planar face. Run the part first.'
)
CHECK_A_FACE = 'Check at least one planar face.'
NOT_PLANAR_CHECKED = 'Checked faces must be named planar faces.'
MIXED_NORMALS = 'Checked faces must face the same way to move together.'
MIN_DISTANCE_MM = 0.001
MIN_DISTANCE = 'Distance must be at least 0.001 mm.'
INVALID_FEATURE_NAME = 'A feature name must be a Python identifier.'
COPY_FAILED = (
    'Could not copy the part to check this Move Face / Rotate Face.'
)
AXIS_NOT_IN_PLANE = (
    'The axis must lie in the face plane '
    '(origin on the face, direction perpendicular to the face normal).'
)
AXIS_CROSSES_FACE = (
    'The axis must lie on an edge of the face. '
    'An axis that crosses the face is not allowed.'
)
MOVE_FACE_COLLAPSE = (
    'This move would collapse the solid '
    '(adjacent faces would meet or pass through each other).'
)
REBUILD_FAILED = (
    'The part did not rebuild after this Move Face / Rotate Face.'
)
MOVE_VS_OFFSET = (
    'Along the shared normal, as a Move Face feature — Offset Face… '
    'still offsets each face by a distance, including opposite faces.'
)
HISTORY_CAPTION = (
    'History-based: adds a Move Face / Rotate Face feature after the '
    'current tree. Earlier features are not edited.'
)
NO_PART = 'This file has no Part to add a Move Face / Rotate Face call to.'
UNCHANGED = 'Nothing was written.'
WORLD_DIRECTIONS = {
    'X': (1, 0, 0),
    'Y': (0, 1, 0),
    'Z': (0, 0, 1),
}

_NORMAL_TOL = 1e-9
_SNAP_TOL = 1e-9
_NEAR_ZERO = 1e-9
_AXIS_IN_PLANE_DOT = 1e-6
_AXIS_IN_PLANE_OFFSET_MM = 1e-4


@dataclass(frozen=True)
class FaceMoveSpec:
    """Values the Move / Rotate Face form collects."""

    mode: str = MODE_MOVE
    faces: tuple[str, ...] = ()
    distance: str = ''
    angle: str = ''
    axis_kind: str = AXIS_WORLD
    edge: str = ''
    direction: str = 'X'
    origin_x: str = '0'
    origin_y: str = '0'
    origin_z: str = '0'
    name: str = ''
    length_unit: str = 'mm'
    angle_unit: str = 'degree'


@dataclass(frozen=True)
class FaceMoveIssue:
    """One validation refusal and the field to focus."""

    message: str
    field: str = ''


def _shown_length(unit: str) -> str:
    """``µm`` for a micrometre document; other units read as given."""
    return 'µm' if _canonical_length_name(unit) == 'um' else unit


def min_distance_message(unit: str) -> str:
    """The 0.001 mm floor; a micrometre document names it as 1 µm (#4406 UXC)."""
    if _canonical_length_name(unit) == 'um':
        return 'Distance must be at least 1 µm.'
    return MIN_DISTANCE


def distance_needed(unit: str) -> str:
    return f'Distance must be a non-zero number in {_shown_length(unit)}.'


def angle_needed(unit: str) -> str:
    if _canonical_angle_name(unit) == 'radian':
        return (
            f'Angle must be a non-zero number in {unit}, '
            f'inside ±π/2 {unit}.'
        )
    return (
        f'Angle must be a non-zero number in {unit}, inside ±90°.'
    )


def origin_needed(unit: str) -> str:
    return f'Origin must be a number in {_shown_length(unit)}.'


def bad_edge(text: str) -> str:
    return f'{text} is not a straight named edge on this part.'


def decimal_comma_message(text: str) -> str:
    hint = decimal_comma_hint(text)
    if hint is not None:
        return hint
    shown = normalize_numeric_text(text)
    return f'Use a point for decimals: {shown.replace(",", ".")}, not {text}.'


def face_moves_disabled_reason(window) -> str:
    """Grey-row sentence. Empty when Move / Rotate Face can run."""
    if window is None:
        return NEED_PLANAR
    if window_is_assembly(window):
        return ASSEMBLY_REFUSAL
    part = getattr(window, '_last_part', None)
    if part is None or not list_planar_named_faces(part):
        return NEED_PLANAR
    return ''


def face_moves_command_enabled(window) -> bool:
    return not face_moves_disabled_reason(window)


def list_planar_named_faces(part) -> tuple[str, ...]:
    """Named faces whose :func:`named_face_frame` is a plane."""
    names = []
    for ident in list_named_faces(part):
        frame = _plane_frame(part, ident)
        if frame is not None:
            names.append(ident)
    return tuple(names)


def face_normal(part, identifier: str):
    """Unit outward normal, or ``None`` when the face is not a plane."""
    frame = _plane_frame(part, identifier)
    if frame is None:
        return None
    normal = getattr(frame, 'normal', None)
    if normal is None:
        return None
    return tuple(_snap_component(float(c)) for c in normal)


def shared_move_normal(part, faces):
    """One shared outward normal, or ``None`` when faces disagree."""
    chosen = None
    for ident in faces:
        normal = face_normal(part, ident)
        if normal is None:
            return None
        if chosen is None:
            chosen = normal
            continue
        if not _normals_equal(chosen, normal):
            return None
    return chosen


def default_rotate_axis(part, faces, length_unit: str):
    """``((ox, oy, oz), letter)`` on a boundary edge of the first face."""
    unit = length_unit or 'mm'
    if not faces or part is None:
        return (0.0, 0.0, 0.0), 'X'
    origin_mm, letter = _boundary_edge_mm(part, faces[0])
    if origin_mm is None:
        frame = _plane_frame(part, faces[0])
        if frame is None:
            return (0.0, 0.0, 0.0), 'X'
        origin = _point_in_unit(getattr(frame, 'point', (0.0, 0.0, 0.0)), unit)
        letter = _in_plane_world_letter(
            getattr(frame, 'normal', (0.0, 0.0, 1.0)))
        return origin, letter
    return _mm_to_unit(origin_mm, unit), letter


def validate_face_move(spec: FaceMoveSpec, *, part=None
                       ) -> Optional[FaceMoveIssue]:
    """A :class:`FaceMoveIssue` to show and focus, or ``None`` when legal."""
    faces = tuple(f for f in (spec.faces or ()) if f)
    if not faces:
        return FaceMoveIssue(CHECK_A_FACE, 'faces')

    length_unit = spec.length_unit or 'mm'
    angle_unit = spec.angle_unit or 'degree'
    mode = spec.mode or MODE_MOVE

    named = _name_issue(spec, part)
    if named is not None:
        return named

    if part is not None:
        planar = _checked_faces_issue(part, faces, mode)
        if planar is not None:
            return planar

    if mode == MODE_MOVE:
        comma = _decimal_comma_refusal(spec.distance)
        if comma:
            return FaceMoveIssue(comma, 'distance')
        parsed = _parse_finite(spec.distance)
        refusal = _distance_refusal(length_unit)
        if parsed is None:
            suffix = _unit_hint(spec.distance, 'Distance', length_unit, refusal)
            if suffix is not None:
                return FaceMoveIssue(suffix, 'distance')
            return FaceMoveIssue(distance_needed(length_unit), 'distance')
        refused = refusal(parsed)
        if refused:
            return FaceMoveIssue(refused, 'distance')
        return None

    comma = _decimal_comma_refusal(spec.angle)
    if comma:
        return FaceMoveIssue(comma, 'angle')
    parsed_angle = _parse_finite(spec.angle)
    angle_refusal = _angle_refusal(angle_unit)
    if parsed_angle is None:
        suffix = _unit_hint(spec.angle, 'Angle', angle_unit, angle_refusal)
        if suffix is not None:
            return FaceMoveIssue(suffix, 'angle')
        return FaceMoveIssue(angle_needed(angle_unit), 'angle')
    refused = angle_refusal(parsed_angle)
    if refused:
        return FaceMoveIssue(refused, 'angle')

    if spec.axis_kind == AXIS_EDGE:
        text = spec.edge if spec.edge is not None else ''
        if part is not None:
            try:
                part.named_edge(text)
            except Exception:
                return FaceMoveIssue(bad_edge(text), 'edge')
        return None

    letter = (spec.direction or '').strip().upper()
    if letter not in WORLD_DIRECTIONS:
        return FaceMoveIssue(origin_needed(length_unit), 'origin_x')
    for attr, field in (
            ('origin_x', 'origin_x'),
            ('origin_y', 'origin_y'),
            ('origin_z', 'origin_z')):
        raw = getattr(spec, attr, '')
        comma = _decimal_comma_refusal(raw)
        if comma:
            return FaceMoveIssue(comma, field)
        if _parse_finite(raw) is None:
            suffix = _unit_hint(raw, 'Origin', length_unit)
            if suffix is not None:
                return FaceMoveIssue(suffix, field)
            return FaceMoveIssue(origin_needed(length_unit), field)
    if part is not None:
        crossed = _world_axis_refusal(part, faces, spec)
        if crossed:
            return FaceMoveIssue(crossed, 'origin_x')
    return None


def _unit_hint(text, field: str, unit: str, refusal=None) -> Optional[str]:
    """Drop-the-unit copy for the field's own unit, else the converted
    number for another unit of the same kind, else ``None``.

    Never offers a bare number of the wrong size ('10 in' in a mm file,
    '30 deg' in a radian file), and never offers a number the field then
    refuses: ``refusal`` wins (Sketch Pattern does the same).
    """
    suffix = unit_suffix_hint(
        text, unit, same_unit_only=True, refusal=refusal)
    if suffix is None:
        suffix = other_unit_hint(text, field, unit, refusal=refusal)
    return suffix


def _distance_refusal(length_unit: str):
    def refuse(value: float) -> str:
        if value == 0.0:
            return distance_needed(length_unit)
        mm_value = _to_mm(abs(value), length_unit)
        if mm_value is None or mm_value < MIN_DISTANCE_MM:
            return min_distance_message(length_unit)
        return ''
    return refuse


def _angle_refusal(angle_unit: str):
    def refuse(value: float) -> str:
        if (value == 0.0
                or abs(value) < _NEAR_ZERO
                or _format_number(value) in {'0', '-0'}):
            return angle_needed(angle_unit)
        degrees = _to_degrees(value, angle_unit)
        if degrees is None or abs(degrees) >= 90.0:
            return angle_needed(angle_unit)
        if _canonical_angle_name(angle_unit) == 'radian':
            if abs(value) >= (math.pi / 2.0):
                return angle_needed(angle_unit)
        return ''
    return refuse


def refusal_text(spec: FaceMoveSpec, *, part=None) -> str:
    """The spec-6 sentence for ``spec``, or empty when it is legal."""
    issue = validate_face_move(spec, part=part)
    return '' if issue is None else issue.message


def preflight_face_move(part, spec: FaceMoveSpec) -> Optional[str]:
    """Run the public API on a deepcopy and refuse closed on any failure.

    ``copy.deepcopy`` of the evaluated Part is required. A raise from
    deepcopy, a stale-face lookup, an axis that is not in the face
    plane, a collapsing move, or a clone that does not build all
    refuse with a sentence and write nothing.
    """
    if part is None:
        return COPY_FAILED
    faces = tuple(f for f in (spec.faces or ()) if f)
    geometric = _geometric_preflight(part, spec, faces)
    if geometric:
        return geometric
    try:
        clone = copy.deepcopy(part)
    except Exception:
        return COPY_FAILED
    try:
        _invoke_api(clone, spec)
    except KeyError as exc:
        key = exc.args[0] if exc.args else ''
        if key:
            return f'{key} is not a named planar face on this part.'
        return COPY_FAILED
    except (ValueError, TypeError, RuntimeError) as exc:
        return str(exc) or COPY_FAILED
    except Exception as exc:
        return str(exc) or COPY_FAILED
    built = _try_build(clone)
    if built:
        return built
    return None


def call_text(part_name: str, spec: FaceMoveSpec, *, part=None,
              length_unit: str | None = None,
              angle_unit: str | None = None) -> str:
    """One ``part.move_face`` / ``part.rotate_face`` statement."""
    owner = part_name or 'part'
    display_length = spec.length_unit or 'mm'
    display_angle = spec.angle_unit or 'degree'
    length = length_unit or display_length
    angle = angle_unit or display_angle
    faces = tuple(f for f in (spec.faces or ()) if f)
    face_arg = _face_arg(faces)
    name = (spec.name or '').strip()
    extra = f', name={name!r}' if name else ''
    if spec.mode == MODE_ROTATE:
        axis = _axis_text(spec, length, display_length=display_length)
        mag = _parse_finite(spec.angle)
        shown_val = 0.0 if mag is None else mag
        shown_val = _convert_angle(shown_val, display_angle, angle)
        shown = _format_number(shown_val, snap=False)
        return (
            f'{owner}.rotate_face({face_arg}, {axis}, '
            f'{shown} * {angle}{extra})'
        )
    translate = move_translate(part, faces, spec.distance)
    translate = tuple(
        _convert_length(c, display_length, length) for c in translate
    )
    xyz = ', '.join(
        f'{_format_number(c)} * {length}' for c in translate
    )
    return f'{owner}.move_face({face_arg}, ({xyz}){extra})'


def move_translate(part, faces, distance) -> tuple[float, float, float]:
    """Document-unit XYZ of ``distance`` along the shared outward normal."""
    mag = _parse_finite(distance)
    if mag is None:
        mag = 0.0
    normal = shared_move_normal(part, faces) if part is not None else (0.0, 0.0, 1.0)
    if normal is None:
        normal = (0.0, 0.0, 1.0)
    return tuple(_snap_component(mag * c) for c in normal)


def apply_face_move(source: str, spec: FaceMoveSpec, *, part=None
                    ) -> 'SourceEdit | Refusal':
    """Insert one Move / Rotate Face call, or refuse without writing."""
    original = source
    text = refusal_text(spec, part=part)
    if text:
        return Refusal(text, UNCHANGED)
    pre = preflight_face_move(part, spec)
    if pre:
        return Refusal(pre, UNCHANGED)

    conflict, original_tree, owner = insertion_unit_conflict(original)
    if isinstance(conflict, Refusal):
        return conflict
    if isinstance(original_tree, Refusal):
        return original_tree
    if owner is None:
        tree = _parse(original)
        if isinstance(tree, Refusal):
            return tree
        owner = _part_name(tree)
        original_tree = tree
    if owner is None:
        return Refusal(NO_PART, UNCHANGED)

    length_kind = _canonical_length_name(
        spec.length_unit or document_length_unit(original, part) or 'mm')
    bound = ensure_unit_import(original, length_kind)
    if isinstance(bound, Refusal):
        return bound
    source, _spelling = bound
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    source, tree, length_expr = _bind_unit_expr(source, tree, length_kind)

    angle_expr = spec.angle_unit or 'degree'
    if spec.mode == MODE_ROTATE:
        angle_kind = _canonical_angle_name(
            spec.angle_unit or document_angle_unit(source, part) or 'degree')
        bound_a = ensure_unit_import(source, angle_kind)
        if isinstance(bound_a, Refusal):
            return bound_a
        source, _aspelling = bound_a
        tree = _parse(source)
        if isinstance(tree, Refusal):
            return tree
        source, tree, angle_expr = _bind_unit_expr(source, tree, angle_kind)
    after = _last_part_line(tree, owner)
    if after <= 0:
        return Refusal(NO_PART, UNCHANGED)

    block = call_text(
        owner, spec, part=part, length_unit=length_expr, angle_unit=angle_expr)
    lines = source.split('\n')
    new = block.split('\n')
    if after > 0 and after <= len(lines) and lines[after - 1].strip():
        new = [''] + new
    out = lines[:after] + new + lines[after:]
    call_line = after + 1 + (1 if new and new[0] == '' else 0)
    text_out = '\n'.join(out)
    if source.endswith('\n') and not text_out.endswith('\n'):
        text_out += '\n'
    verb = 'Rotate Face' if spec.mode == MODE_ROTATE else 'Move Face'
    shown = ', '.join(spec.faces) if spec.faces else 'face'
    return SourceEdit(
        text=text_out,
        call_line=call_line,
        summary=f'{verb} {shown}',
        base=original,
    )


def apply_face_move_to_window(window, spec: FaceMoveSpec
                              ) -> 'SourceEdit | Refusal':
    """One ``_replace_feature_source`` write, then rerun."""
    if window_is_assembly(window):
        refused = Refusal(ASSEMBLY_REFUSAL, UNCHANGED)
        _show_window_error(window, refused)
        return refused
    source = current_source(window)
    prior_dirty = bool(getattr(window, '_dirty', False))
    part = getattr(window, '_last_part', None)
    edit = apply_face_move(source, spec, part=part)
    if isinstance(edit, Refusal):
        _show_window_error(window, edit)
        return edit
    replace_fn = getattr(window, '_replace_feature_source', None)
    wrote = False
    if callable(replace_fn):
        ok = replace_fn(edit.text, label=edit.summary)
        if not ok:
            refused = Refusal(UNCHANGED)
            _show_window_error(window, refused)
            return refused
        wrote = True
    else:
        editor = getattr(window, '_editor', None)
        writer = getattr(editor, 'replace_spans', None)
        if callable(writer):
            from kenforma.ui.hole_emit import replacement_span
            from kenforma.ui.source_undo import apply_replace_spans
            span = replacement_span(source, edit.text)
            if span is not None:
                stack = getattr(window, '_feature_source_undo', lambda: None)()
                apply_replace_spans(
                    writer, [span], label=edit.summary, source_undo=stack)
                wrote = True
        elif editor is not None and hasattr(editor, 'setText'):
            editor.setText(edit.text)
            wrote = True
    if hasattr(window, '_dirty'):
        window._dirty = True
    update = getattr(window, '_update_title', None)
    if callable(update):
        update()
    outcome = run_after_edit(window)
    if outcome.should_roll_back:
        if wrote:
            restored = try_roll_back_edit(
                window, source, edit.text,
                prior_dirty=prior_dirty, rebuild=True)
            if not restored:
                refused = Refusal(ROLLBACK_EDIT_KEPT, outcome.message)
                show_kept_edit(window, refused)
                return refused
        detail = outcome.message
        if detail:
            detail = _plain_build_message(detail)
        refused = Refusal(UNCHANGED, detail)
        _show_window_error(window, refused)
        return refused
    go = getattr(getattr(window, '_editor', None), 'go_to_line', None)
    if callable(go) and edit.call_line:
        go(edit.call_line)
    return edit


def schematic_line(spec: FaceMoveSpec, *, part=None) -> str:
    """One-line before/after caption, e.g. ``Boss.top moves +2 mm …``."""
    faces = tuple(f for f in (spec.faces or ()) if f)
    label = _face_label(faces)
    length = spec.length_unit or 'mm'
    if spec.mode == MODE_ROTATE:
        mag = _parse_finite(spec.angle)
        if mag is None:
            return ''
        degrees = _to_degrees(mag, spec.angle_unit or 'degree')
        if degrees is None:
            return ''
        shown = _format_number(degrees, snap=False)
        verb = 'tilts' if len(faces) <= 1 else 'tilt'
        if spec.axis_kind == AXIS_EDGE:
            edge = spec.edge or 'edge'
            return f'{label} {verb} {shown}° about {edge}'
        direction = (spec.direction or 'X').upper()
        ox = _format_number(_parse_finite(spec.origin_x) or 0.0)
        oy = _format_number(_parse_finite(spec.origin_y) or 0.0)
        oz = _format_number(_parse_finite(spec.origin_z) or 0.0)
        return (
            f'{label} {verb} {shown}° about {direction} '
            f'through ({ox}, {oy}, {oz}) {length}'
        )
    mag = _parse_finite(spec.distance)
    if mag is None:
        return ''
    sign = '+' if mag > 0 else ''
    verb = 'moves' if len(faces) <= 1 else 'move'
    return (
        f'{label} {verb} {sign}{_format_number(mag)} {length} along its normal'
    )


def caption_text(spec: FaceMoveSpec, *, part=None) -> str:
    """History sentence plus the one-line schematic."""
    line = schematic_line(spec, part=part)
    if line:
        return f'{HISTORY_CAPTION}\n{line}'
    return HISTORY_CAPTION


def units_for_window(window, source: str = '', part=None) -> tuple[str, str]:
    """``(length_unit, angle_unit)`` from the document / part."""
    if part is None and window is not None:
        part = getattr(window, '_last_part', None)
    if not source and window is not None:
        source = current_source(window)
    return (
        _canonical_length_name(document_length_unit(source, part) or 'mm'),
        _canonical_angle_name(document_angle_unit(source, part) or 'degree'),
    )


def bind_move_face(window):
    """Zero-arg palette trigger. Imports the dialog only when fired."""

    def _run():
        from kenforma.ui.product_face_moves_dialog import open_face_moves_dialog
        open_face_moves_dialog(window, mode=MODE_MOVE)
    return _run


def bind_rotate_face(window):
    """Zero-arg palette trigger. Imports the dialog only when fired."""

    def _run():
        from kenforma.ui.product_face_moves_dialog import open_face_moves_dialog
        open_face_moves_dialog(window, mode=MODE_ROTATE)
    return _run


def _name_issue(spec: FaceMoveSpec, part) -> Optional[FaceMoveIssue]:
    name = (spec.name or '').strip()
    if not name:
        return None
    taken = names_in_use(part) if part is not None else ()
    message = feature_name_message(taken, name, allow_blank=True)
    if message:
        return FaceMoveIssue(message, 'name')
    if not name.isidentifier():
        return FaceMoveIssue(INVALID_FEATURE_NAME, 'name')
    return None


def _checked_faces_issue(part, faces, mode) -> Optional[FaceMoveIssue]:
    normals = []
    for ident in faces:
        frame = _plane_frame(part, ident)
        if frame is None:
            return FaceMoveIssue(NOT_PLANAR_CHECKED, 'faces')
        normal = getattr(frame, 'normal', None)
        if normal is None:
            return FaceMoveIssue(NOT_PLANAR_CHECKED, 'faces')
        normals.append(tuple(float(c) for c in normal))
    if mode == MODE_MOVE and len(normals) > 1:
        first = normals[0]
        if any(not _normals_equal(first, n) for n in normals[1:]):
            return FaceMoveIssue(MIXED_NORMALS, 'faces')
    return None


def _geometric_preflight(part, spec: FaceMoveSpec, faces) -> Optional[str]:
    if spec.mode == MODE_MOVE:
        if _move_would_collapse(part, faces, spec.distance, spec.length_unit):
            return MOVE_FACE_COLLAPSE
        return None
    if spec.axis_kind == AXIS_EDGE:
        return None
    return _world_axis_refusal(part, faces, spec)


def _world_axis_refusal(part, faces, spec: FaceMoveSpec) -> Optional[str]:
    origin = (
        _parse_finite(spec.origin_x) or 0.0,
        _parse_finite(spec.origin_y) or 0.0,
        _parse_finite(spec.origin_z) or 0.0,
    )
    letter = (spec.direction or '').strip().upper()
    direction = WORLD_DIRECTIONS.get(letter)
    if direction is None:
        return AXIS_NOT_IN_PLANE
    length_unit = spec.length_unit or 'mm'
    if not _axis_lies_in_faces(part, faces, origin, direction, length_unit):
        return AXIS_NOT_IN_PLANE
    origin_mm = _point_to_mm(origin, length_unit)
    for ident in faces:
        loop = _face_loop_mm(part, ident)
        if len(loop) < 2:
            continue
        frame = _plane_frame(part, ident)
        if frame is None:
            continue
        if _axis_splits_loop(loop, origin_mm, direction, frame.normal):
            return AXIS_CROSSES_FACE
    return None


def _boundary_edge_mm(part, ident):
    loop = _face_loop_mm(part, ident)
    if len(loop) < 2:
        return None, 'X'
    start = loop[0]
    end = loop[1]
    vec = (end[0] - start[0], end[1] - start[1], end[2] - start[2])
    return start, _letter_from_vec(vec)


def _face_loop_mm(part, ident) -> tuple:
    from kenforma.drawing.binding import expected_attrs

    try:
        face = part.named_face(ident)
    except Exception:
        return ()
    try:
        attrs = expected_attrs(face, part) or {}
    except Exception:
        attrs = {}
    poly = attrs.get('region_polygon')
    if isinstance(poly, (tuple, list)) and len(poly) >= 2:
        return tuple(tuple(float(c) for c in point) for point in poly)
    frame = _plane_frame(part, ident)
    if frame is None:
        return ()
    nx, ny, nz = (float(c) for c in frame.normal)
    px, py, pz = (float(c) * 1000.0 for c in frame.point)
    collected = []
    for other in list_planar_named_faces(part):
        try:
            sibling = part.named_face(other)
            sattrs = expected_attrs(sibling, part) or {}
        except Exception:
            continue
        spoly = sattrs.get('region_polygon')
        if not isinstance(spoly, (tuple, list)):
            continue
        for point in spoly:
            x, y, z = (float(c) for c in point)
            offset = abs((x - px) * nx + (y - py) * ny + (z - pz) * nz)
            if offset <= _AXIS_IN_PLANE_OFFSET_MM:
                collected.append((x, y, z))
    unique = []
    for point in collected:
        if not any(
                all(abs(a - b) <= _AXIS_IN_PLANE_OFFSET_MM for a, b in zip(point, seen))
                for seen in unique):
            unique.append(point)
    return tuple(unique)


def _axis_splits_loop(loop, origin_mm, direction, normal) -> bool:
    positive = False
    negative = False
    for point in loop:
        distance = _signed_axis_distance_mm(point, origin_mm, direction, normal)
        if distance > _AXIS_IN_PLANE_OFFSET_MM:
            positive = True
        elif distance < -_AXIS_IN_PLANE_OFFSET_MM:
            negative = True
        if positive and negative:
            return True
    return False


def _signed_axis_distance_mm(point, origin, axis_dir, normal) -> float:
    px, py, pz = (float(c) for c in point)
    ox, oy, oz = (float(c) for c in origin)
    ux, uy, uz = (float(c) for c in axis_dir)
    nx, ny, nz = (float(c) for c in normal)
    bx = ny * uz - nz * uy
    by = nz * ux - nx * uz
    bz = nx * uy - ny * ux
    return (px - ox) * bx + (py - oy) * by + (pz - oz) * bz


def _letter_from_vec(vec) -> str:
    vx, vy, vz = (float(c) for c in vec)
    mag = math.sqrt(vx * vx + vy * vy + vz * vz)
    if mag < 1e-15:
        return 'X'
    vx, vy, vz = vx / mag, vy / mag, vz / mag
    best = 'X'
    best_dot = -1.0
    for letter, direction in WORLD_DIRECTIONS.items():
        dot = abs(vx * direction[0] + vy * direction[1] + vz * direction[2])
        if dot > best_dot:
            best = letter
            best_dot = dot
    return best


def _mm_to_unit(xyz_mm, unit: str) -> tuple[float, float, float]:
    per = _mm_per_unit(_canonical_length_name(unit) or 'mm')
    if per is None or float(per) == 0.0:
        per = 1.0
    return tuple(float(c) / float(per) for c in xyz_mm)


def _point_to_mm(xyz, unit: str) -> tuple[float, float, float]:
    mm_each = []
    for component in xyz:
        mm_value = _to_mm(float(component), unit)
        mm_each.append(0.0 if mm_value is None else mm_value)
    return tuple(mm_each)


def _plain_build_message(text: str) -> str:
    raw = text or ''
    low = raw.lower()
    if 'axis on the face boundary' in low or 'crosses the face' in low:
        return AXIS_CROSSES_FACE
    if 'lie in the face plane' in low:
        return AXIS_NOT_IN_PLANE
    if 'would collapse the solid' in low:
        return MOVE_FACE_COLLAPSE
    stripped = raw.lstrip()
    if stripped.startswith('rotate_face') or stripped.startswith('move_face'):
        return COPY_FAILED
    return raw or COPY_FAILED


def _axis_lies_in_faces(part, faces, origin_xyz, direction, length_unit) -> bool:
    ux, uy, uz = direction
    mag = math.sqrt(ux * ux + uy * uy + uz * uz)
    if mag < 1e-15:
        return False
    ux, uy, uz = ux / mag, uy / mag, uz / mag
    origin_m = _point_to_metres(origin_xyz, length_unit)
    for ident in faces:
        frame = _plane_frame(part, ident)
        if frame is None:
            return False
        nx, ny, nz = (float(c) for c in frame.normal)
        if abs(nx * ux + ny * uy + nz * uz) > _AXIS_IN_PLANE_DOT:
            return False
        px, py, pz = (float(c) for c in frame.point)
        ox, oy, oz = origin_m
        offset_mm = abs((ox - px) * nx + (oy - py) * ny + (oz - pz) * nz) * 1000.0
        if offset_mm > _AXIS_IN_PLANE_OFFSET_MM:
            return False
    return True


def _move_would_collapse(part, faces, distance, length_unit) -> bool:
    mag = _parse_finite(distance)
    if mag is None:
        return False
    mm_value = _to_mm(mag, length_unit or 'mm')
    if mm_value is None or mm_value >= 0.0:
        return False
    inward = -mm_value
    normal = shared_move_normal(part, faces)
    if normal is None:
        return False
    first = _plane_frame(part, faces[0])
    if first is None:
        return False
    opposite = tuple(-c for c in normal)
    thickness_mm = None
    for ident in list_planar_named_faces(part):
        if ident in faces:
            continue
        other = _plane_frame(part, ident)
        if other is None:
            continue
        other_n = tuple(_snap_component(float(c)) for c in other.normal)
        if not _normals_equal(other_n, opposite):
            continue
        gap_m = abs(sum(
            (float(a) - float(b)) * float(n)
            for a, b, n in zip(first.point, other.point, normal)
        ))
        thickness_mm = gap_m * 1000.0
        break
    if thickness_mm is None:
        return False
    return inward >= thickness_mm - _AXIS_IN_PLANE_DOT


def _try_build(clone) -> Optional[str]:
    try:
        from kenforma.export.step import ExportUnavailableError, FeatureEvaluator
    except Exception:
        return None
    try:
        FeatureEvaluator(clone).evaluate()
    except ExportUnavailableError:
        return None
    except Exception as exc:
        text = str(exc) or REBUILD_FAILED
        if 'pythonocc-core is required' in text:
            return None
        return _plain_build_message(text)
    return None


def _plane_frame(part, identifier: str):
    try:
        frame = named_face_frame(part, identifier)
    except (FaceNotActiveError, KeyError, TypeError, ValueError, RuntimeError):
        return None
    except Exception:
        return None
    if frame is None or not getattr(frame, 'is_plane', False):
        return None
    return frame


def _decimal_comma_refusal(text) -> Optional[str]:
    return decimal_comma_hint(text)


def _parse_finite(text) -> Optional[float]:
    raw = normalize_numeric_text(text)
    if not raw:
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(value):
        return None
    return value


def _to_mm(value: float, unit: str) -> Optional[float]:
    per = _mm_per_unit(_canonical_length_name(unit))
    if per is None:
        return None
    try:
        mm_value = float(value) * float(per)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(mm_value):
        return None
    return mm_value


def _to_degrees(value: float, unit: str) -> Optional[float]:
    try:
        if _canonical_angle_name(unit) == 'radian':
            degrees = math.degrees(float(value))
        else:
            degrees = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(degrees):
        return None
    return degrees


def _convert_length(value: float, from_unit: str, to_expr: str) -> float:
    from_kind = _canonical_length_name(from_unit)
    to_kind = _canonical_length_name(_expr_unit(to_expr))
    if from_kind == to_kind:
        return float(value)
    src = _to_mm(value, from_kind)
    per = _mm_per_unit(to_kind)
    if src is None or per is None or float(per) == 0.0:
        return float(value)
    return float(src) / float(per)


def _convert_angle(value: float, from_unit: str, to_expr: str) -> float:
    from_kind = _canonical_angle_name(from_unit)
    to_kind = _canonical_angle_name(_expr_unit(to_expr))
    if from_kind == to_kind:
        return float(value)
    degrees = _to_degrees(value, from_kind)
    if degrees is None:
        return float(value)
    if to_kind == 'radian':
        return math.radians(degrees)
    return float(degrees)


def _expr_unit(expr: str) -> str:
    token = (expr or '').strip()
    if '.' in token:
        token = token.rsplit('.', 1)[-1]
    return token or 'mm'


def _snap_component(value: float) -> float:
    if not math.isfinite(value) or abs(value) < _SNAP_TOL:
        return 0.0
    nearest = round(value)
    if abs(value - nearest) < _SNAP_TOL:
        return float(nearest)
    return float(value)


def _normals_equal(a, b) -> bool:
    return all(abs(x - y) <= _NORMAL_TOL for x, y in zip(a, b))


def _format_number(value: float, *, snap: bool = True) -> str:
    shown = float(value)
    if snap:
        shown = _snap_component(shown)
    if shown == int(shown) and abs(shown) < 1e12:
        return str(int(shown))
    return f'{shown:.12g}'


def _face_arg(faces: tuple[str, ...]) -> str:
    if len(faces) == 1:
        return repr(faces[0])
    inner = ', '.join(repr(name) for name in faces)
    return f'[{inner}]'


def _face_label(faces: tuple[str, ...]) -> str:
    if not faces:
        return 'face'
    return ', '.join(faces)


def _axis_text(spec: FaceMoveSpec, length_unit: str,
               display_length: str | None = None) -> str:
    if spec.axis_kind == AXIS_EDGE:
        return repr(spec.edge or '')
    letter = (spec.direction or '').strip().upper()
    direction = WORLD_DIRECTIONS[letter] if letter in WORLD_DIRECTIONS else (1, 0, 0)
    from_unit = display_length or spec.length_unit or length_unit
    ox = _format_number(_convert_length(
        _parse_finite(spec.origin_x) or 0.0, from_unit, length_unit))
    oy = _format_number(_convert_length(
        _parse_finite(spec.origin_y) or 0.0, from_unit, length_unit))
    oz = _format_number(_convert_length(
        _parse_finite(spec.origin_z) or 0.0, from_unit, length_unit))
    origin = (
        f'({ox} * {length_unit}, {oy} * {length_unit}, '
        f'{oz} * {length_unit})'
    )
    axis = f'({direction[0]}, {direction[1]}, {direction[2]})'
    return f'({origin}, {axis})'


def _point_in_unit(point_m, unit: str) -> tuple[float, float, float]:
    per = _mm_per_unit(_canonical_length_name(unit) or 'mm')
    if per is None or float(per) == 0.0:
        per = 1.0
    return tuple(float(c) * 1000.0 / float(per) for c in point_m)


def _point_to_metres(xyz, unit: str) -> tuple[float, float, float]:
    mm_each = []
    for component in xyz:
        mm_value = _to_mm(float(component), unit)
        mm_each.append(0.0 if mm_value is None else mm_value)
    return tuple(c / 1000.0 for c in mm_each)


def _in_plane_world_letter(normal) -> str:
    nx, ny, nz = (float(c) for c in normal)
    mag = math.sqrt(nx * nx + ny * ny + nz * nz)
    if mag > 0:
        nx, ny, nz = nx / mag, ny / mag, nz / mag
    for letter, vec in WORLD_DIRECTIONS.items():
        if abs(nx * vec[0] + ny * vec[1] + nz * vec[2]) <= _AXIS_IN_PLANE_DOT:
            return letter
    return 'X'


def _invoke_api(part, spec: FaceMoveSpec) -> None:
    import kenforma.units as units_mod

    faces = list(spec.faces)
    name = (spec.name or '').strip() or None
    length = getattr(units_mod, _canonical_length_name(spec.length_unit or 'mm'))
    if spec.mode == MODE_MOVE:
        translate = tuple(
            c * length for c in move_translate(part, spec.faces, spec.distance)
        )
        kwargs = {'name': name} if name else {}
        part.move_face(faces if len(faces) != 1 else faces[0], translate, **kwargs)
        return
    angle_unit = getattr(
        units_mod, _canonical_angle_name(spec.angle_unit or 'degree'))
    mag = _parse_finite(spec.angle) or 0.0
    kwargs = {'name': name} if name else {}
    if spec.axis_kind == AXIS_EDGE:
        part.rotate_face(
            faces if len(faces) != 1 else faces[0],
            spec.edge, mag * angle_unit, **kwargs)
        return
    origin = (
        (_parse_finite(spec.origin_x) or 0.0) * length,
        (_parse_finite(spec.origin_y) or 0.0) * length,
        (_parse_finite(spec.origin_z) or 0.0) * length,
    )
    letter = (spec.direction or '').strip().upper()
    direction = WORLD_DIRECTIONS[letter] if letter in WORLD_DIRECTIONS else (1, 0, 0)
    part.rotate_face(
        faces if len(faces) != 1 else faces[0],
        (origin, direction), mag * angle_unit, **kwargs)


__all__ = (
    'ASSEMBLY_REFUSAL',
    'AXIS_CROSSES_FACE',
    'AXIS_EDGE',
    'AXIS_NOT_IN_PLANE',
    'AXIS_WORLD',
    'CHECK_A_FACE',
    'COPY_FAILED',
    'FaceMoveIssue',
    'FaceMoveSpec',
    'HISTORY_CAPTION',
    'INVALID_FEATURE_NAME',
    'KEY_MOVE_FACE',
    'KEY_ROTATE_FACE',
    'MIN_DISTANCE',
    'MIXED_NORMALS',
    'MODE_MOVE',
    'MODE_ROTATE',
    'MOVE_FACE_COLLAPSE',
    'MOVE_FACE_KEYWORDS',
    'MOVE_VS_OFFSET',
    'NEED_PLANAR',
    'NOT_PLANAR_CHECKED',
    'ROTATE_FACE_KEYWORDS',
    'TITLE_MOVE_FACE',
    'TITLE_ROTATE_FACE',
    'WORLD_DIRECTIONS',
    'angle_needed',
    'apply_face_move',
    'apply_face_move_to_window',
    'bind_move_face',
    'bind_rotate_face',
    'call_text',
    'caption_text',
    'decimal_comma_message',
    'default_rotate_axis',
    'distance_needed',
    'face_moves_command_enabled',
    'face_moves_disabled_reason',
    'list_planar_named_faces',
    'preflight_face_move',
    'refusal_text',
    'schematic_line',
    'units_for_window',
    'validate_face_move',
)
