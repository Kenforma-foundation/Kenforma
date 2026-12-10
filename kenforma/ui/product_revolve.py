"""
kenforma.ui.product_revolve
===========================
Ctrl+K Revolved Boss/Base and Revolved Cut — spec, validation, emit.

No Qt. The dialog collects a :class:`RevolveSpec`; this module
validates the supported axis, positive finite angles / thickness,
duplicate names, and open or axis-crossing profiles, then writes
one ``part.revolve`` / ``part.cut_revolve`` through the existing
editor undo path. The preview is a labelled schematic string, not
B-rep. An open or crossing profile is refused before the buffer
is written; a later rebuild error rolls the write back.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Optional

from kenforma.ui._numeric_text import decimal_comma_hint, normalize_numeric_text
from kenforma.ui.feature_edit import (
    REVOLVE_SWEEP_TOO_LARGE,
    RevolveEdit,
    revolve_edit_refusal,
)
from kenforma.ui.feature_name import feature_name_message, names_in_use
from kenforma.ui.hole_emit import _last_part_line
from kenforma.ui.picking import Refusal
from kenforma.ui.product_extrude_conditions import (
    _bind_unit_expr,
    _canonical_angle_name,
    _canonical_length_name,
    current_source,
    default_thickness,
    document_angle_unit,
    document_length_unit,
    list_sketches,
    parse_finite,
    window_is_assembly,
)
from kenforma.ui.rebuild_after_edit import (
    ROLLBACK_EDIT_KEPT,
    run_after_edit,
    show_kept_edit,
    try_roll_back_edit,
)
from kenforma.ui._source_rewrite import ensure_unit_import
from kenforma.ui.sketch_emit import SourceEdit, _parse, _part_name


KEY_REVOLVE_BOSS = 'revolve_boss'
KEY_REVOLVE_CUT = 'revolve_cut'
TITLE_REVOLVE_BOSS = 'Revolved Boss/Base…'
TITLE_REVOLVE_CUT = 'Revolved Cut…'
REVOLVE_BOSS_KEYWORDS = (
    'revolve', 'revolved', 'boss', 'base', 'thin', 'direction',
    'lathe', 'turned',
)
REVOLVE_CUT_KEYWORDS = (
    'revolve', 'revolved', 'cut', 'thin', 'direction',
    'lathe', 'turned',
)

KIND_BOSS = 'boss'
KIND_CUT = 'cut'

AXIS_Z = 'Z'
AXIS_X = 'X'
AXIS_Y = 'Y'
AXIS_OPTIONS = (
    (AXIS_Z, 'Z (default)'),
    (AXIS_X, 'X'),
    (AXIS_Y, 'Y'),
)
SUPPORTED_AXES = frozenset((AXIS_Z, AXIS_X, AXIS_Y))

ASSEMBLY_REFUSAL = (
    'Revolve works on a part. Open a part document first.'
)
NEED_SKETCH = (
    'Revolve needs a sketch. Add a sketch on the XZ plane first.'
)
ANGLE_SUM = 'Angle + Angle 2 must not exceed 360°.'
NO_PART = (
    'This file has no Part to add a revolve to. '
    'Revolves belong in the part file.'
)
UNCHANGED = 'The feature was not added. The feature tree is unchanged.'
REBUILD_ROLLED_BACK = (
    'The part did not rebuild, so the revolve was not added.'
)
OPEN_PROFILE = (
    'Revolve needs a closed profile. Close the polyline, then revolve.'
)
CROSSING_PROFILE = (
    'The profile crosses the rotation axis. '
    'Move it to one side, then revolve.'
)
_AXIS_POINT_DIR = {
    AXIS_X: ([0.0, 0.0, 0.0], [1.0, 0.0, 0.0]),
    AXIS_Y: ([0.0, 0.0, 0.0], [0.0, 1.0, 0.0]),
    AXIS_Z: ([0.0, 0.0, 0.0], [0.0, 0.0, 1.0]),
}
AXIS_TIP = (
    'Profile revolves around this world axis, right-hand rule: '
    'thumb along +axis.'
)
ANGLE2_TIP = (
    'Sweeps the opposite way. Angle + Angle 2 must not exceed 360°.'
)
THIN_TIP = 'Revolves a wall of this thickness instead of a solid.'

DEFAULT_ANGLE_DEG = 360.0
DEFAULT_ANGLE2_DEG = 30.0
DEFAULT_ANGLE_RAD = 2.0 * math.pi
DEFAULT_ANGLE2_RAD = math.radians(30.0)

FIELD_SKETCH = 'sketch'
FIELD_ANGLE = 'angle'
FIELD_ANGLE2 = 'angle2'
FIELD_THIN = 'thin'
FIELD_NAME = 'name'
FIELD_AXIS = 'axis'


@dataclass(frozen=True)
class RevolveSpec:
    """What Revolved Boss/Base or Revolved Cut will write."""

    kind: str
    sketch_token: str
    sketch_lineno: int
    axis: str = AXIS_Z
    angle: Optional[float] = None
    angle2: Optional[float] = None
    thin: Optional[float] = None
    direction2: bool = False
    thin_on: bool = False
    name: str = ''
    length_unit: str = 'mm'
    angle_unit: str = 'degree'
    sketch_name: str = ''


@dataclass(frozen=True)
class RevolveCheck:
    """A refusal plus the field the dialog should focus, if any."""

    refusal: Refusal
    field: str = ''


def _is_radian(unit: str) -> bool:
    return (unit or 'degree').strip().lower() in ('radian', 'rad')


def default_angle(angle_unit: str = 'degree') -> float:
    """360° / 2π rad."""
    return DEFAULT_ANGLE_RAD if _is_radian(angle_unit) else DEFAULT_ANGLE_DEG


def default_angle2(angle_unit: str = 'degree') -> float:
    """30° / π/6 rad."""
    return DEFAULT_ANGLE2_RAD if _is_radian(angle_unit) else DEFAULT_ANGLE2_DEG


def default_angle_text(angle_unit: str = 'degree') -> str:
    return _source_number(default_angle(angle_unit))


def default_angle2_text(angle_unit: str = 'degree') -> str:
    return _source_number(default_angle2(angle_unit))


def default_thickness_text(length_unit: str = 'mm') -> str:
    return _source_number(default_thickness(length_unit))


def angle_must_message(angle_unit: str) -> str:
    unit = angle_unit or 'degree'
    if _is_radian(unit):
        return (
            f'Revolve angle must be a number in {unit}, '
            f'greater than 0 and at most 2π (6.283185) {unit}.'
        )
    return (
        f'Revolve angle must be a number in {unit}, '
        f'greater than 0 and at most 360°.'
    )


def angle2_number_message(angle_unit: str) -> str:
    unit = angle_unit or 'degree'
    return f'Angle 2 must be a number in {unit}, greater than 0.'


def decimal_comma_message(text: str) -> Optional[str]:
    """#3891 sentence, or None when *text* is not a decimal comma."""
    return decimal_comma_hint(text)


def _parse_user_number(text, *, positive: bool = False) -> Optional[float]:
    """Finite float from a typed Revolve field. Strings go through the helper."""
    if text is None or isinstance(text, bool):
        return None
    if isinstance(text, (int, float)):
        value = float(text)
        if not math.isfinite(value):
            return None
        if positive and value <= 0.0:
            return None
        return value
    raw = normalize_numeric_text(text)
    if not raw:
        return None
    return parse_finite(raw, positive=positive)


def thin_must_message(length_unit: str) -> str:
    unit = length_unit or 'mm'
    return f'Thin thickness must be a positive number in {unit}.'


def angle_to_degrees(value, unit: str) -> Optional[float]:
    """``None`` when *value* is missing or not a finite number."""
    number = _parse_user_number(value)
    if number is None:
        return None
    if _is_radian(unit):
        return math.degrees(number)
    return number


def _source_number(magnitude) -> str:
    """Integer when the magnitude is integral; otherwise a round-trip ``repr``."""
    value = float(magnitude)
    if not math.isfinite(value):
        return repr(value)
    if value.is_integer() and abs(value) < 1e15:
        return str(int(value))
    return repr(value)


def _qty(magnitude, unit: str) -> str:
    return f'{_source_number(magnitude)} * {unit}'


def _fmt_caption_number(magnitude) -> str:
    return _source_number(magnitude)


def _fmt_caption_degrees(degrees: float) -> str:
    """Whole degrees when the converted value is a full-turn rounding error."""
    value = float(degrees)
    nearest = round(value)
    if abs(value - nearest) < 1e-4:
        return str(int(nearest))
    return _source_number(round(value, 5))


def revolve_disabled_reason(window) -> str:
    """Grey-row sentence. Empty when the command can run."""
    if window is None:
        return ''
    if window_is_assembly(window):
        return ASSEMBLY_REFUSAL
    return ''


def revolve_command_enabled(window) -> bool:
    return not revolve_disabled_reason(window)


def validate_spec(spec: RevolveSpec, *, part=None, source: str = None
                  ) -> Optional[Refusal]:
    """Refuse sketch / axis / angle / thickness / duplicate-name errors."""
    checked = validate_spec_with_field(spec, part=part, source=source)
    if checked is None:
        return None
    return checked.refusal


def validate_spec_with_field(spec: RevolveSpec, *, part=None, source: str = None
                             ) -> Optional[RevolveCheck]:
    """Like :func:`validate_spec`, with the field the dialog should focus."""
    if spec.kind not in (KIND_BOSS, KIND_CUT):
        return RevolveCheck(Refusal('Choose Boss or Cut.'), FIELD_SKETCH)
    if not spec.sketch_token or int(spec.sketch_lineno or 0) < 1:
        return RevolveCheck(Refusal(NEED_SKETCH), FIELD_SKETCH)
    axis = (spec.axis or AXIS_Z).strip() or AXIS_Z
    if axis not in SUPPORTED_AXES:
        return RevolveCheck(
            Refusal(
                'Revolve axis must be Z (default), X, or Y.',
            ),
            FIELD_AXIS,
        )

    angle_unit = spec.angle_unit or 'degree'
    length_unit = spec.length_unit or 'mm'
    angle_deg = angle_to_degrees(spec.angle, angle_unit)
    if angle_deg is None or angle_deg <= 0.0 or angle_deg > 360.0 + 1e-12:
        return RevolveCheck(
            Refusal(angle_must_message(angle_unit)), FIELD_ANGLE)

    if spec.direction2:
        extra = spec.angle2
        if extra is None:
            extra = 0.0
        else:
            extra = _parse_user_number(extra, positive=False)
            if extra is None:
                return RevolveCheck(
                    Refusal(angle2_number_message(angle_unit)), FIELD_ANGLE2)
        probe = RevolveEdit(
            name=(spec.name or '').strip() or 'Revolve',
            angle=spec.angle,
            angle_unit=angle_unit,
            angle2=extra,
        )
        dir2 = revolve_edit_refusal(probe)
        if dir2 == REVOLVE_SWEEP_TOO_LARGE:
            return RevolveCheck(Refusal(ANGLE_SUM), FIELD_ANGLE2)
        if dir2:
            return RevolveCheck(Refusal(dir2), FIELD_ANGLE2)

    if spec.thin_on:
        thickness = _parse_user_number(spec.thin, positive=True)
        if thickness is None:
            return RevolveCheck(
                Refusal(thin_must_message(length_unit)), FIELD_THIN)

    name = (spec.name or '').strip()
    if name:
        taken = names_in_use(part)
        clash = feature_name_message(taken, name, allow_blank=True)
        if clash:
            return RevolveCheck(Refusal(clash), FIELD_NAME)

    profile = _profile_refusal(spec, part, source=source)
    if profile is not None:
        return RevolveCheck(profile, FIELD_SKETCH)
    return None


def _live_sketch(part, token: str):
    """The Sketch object on *part* for function or feature name *token*."""
    if part is None or not token:
        return None
    for feature in getattr(part, 'features', ()) or ():
        if getattr(feature, 'kind', None) != 'sketch':
            continue
        params = getattr(feature, 'params', None) or {}
        if (params.get('function') == token
                or getattr(feature, 'name', None) == token):
            return params.get('sketch')
    return None


def _sketch_from_source(source: str, token: str):
    """Run *token* on a fresh execute so an unused sketch still has geometry."""
    if not source or not token:
        return None
    from kenforma.units import execute_kenforma_source

    try:
        namespace = execute_kenforma_source(source)
    except Exception:
        return None
    func = namespace.get(token)
    if not callable(func):
        return None
    try:
        sketch = func()
    except Exception:
        sketch = getattr(func, '_last_sketch', None)
    return sketch


def _construction_ids(sketch) -> set[int]:
    found: set[int] = set()
    for wrapper in (getattr(sketch, '_constructions', None) or {}).values():
        underlying = getattr(wrapper, 'underlying', None)
        if underlying is None:
            underlying = getattr(wrapper, '_entity', None)
        if underlying is not None:
            found.add(id(underlying))
    return found


def _profile_polylines(sketch) -> list:
    """Non-construction polylines — the geometry Part.revolve actually uses."""
    marked = _construction_ids(sketch)
    return [
        polyline
        for polyline in (getattr(sketch, '_polylines', None) or {}).values()
        if id(polyline) not in marked
    ]


def _profile_refusal(spec: RevolveSpec, part, *, source: str = None
                     ) -> Optional[Refusal]:
    """Refuse an open or axis-crossing *profile* before any source write."""
    sketch = _live_sketch(part, spec.sketch_token)
    if sketch is None:
        sketch = _sketch_from_source(source or '', spec.sketch_token)
    if sketch is None:
        return None
    profiles = _profile_polylines(sketch)
    closed = [
        polyline for polyline in profiles
        if getattr(polyline, 'closed', True) is not False
    ]
    if not closed:
        return Refusal(OPEN_PROFILE)
    if _closed_profile_crosses_axis(sketch, closed, spec):
        return Refusal(CROSSING_PROFILE)
    return None


def _closed_profile_crosses_axis(sketch, closed_polylines, spec: RevolveSpec
                                 ) -> bool:
    from kenforma.part import _project_axis_to_sketch_plane
    from kenforma.polygon_validation import polygon_crosses_axis

    axis = (spec.axis or AXIS_Z).strip() or AXIS_Z
    point, direction = _AXIS_POINT_DIR.get(axis, _AXIS_POINT_DIR[AXIS_Z])
    plane = getattr(sketch, 'plane', None)
    if plane is None:
        return False
    axis_2d = _project_axis_to_sketch_plane(plane, direction, point)
    if axis_2d is None:
        return False
    ax_pt_2d, ax_dir_2d = axis_2d
    for polyline in closed_polylines:
        points = getattr(polyline, 'points_si', None)
        if points is not None and polygon_crosses_axis(
                points, ax_pt_2d, ax_dir_2d):
            return True
    return False


def format_revolve_call(part: str, spec: RevolveSpec) -> str:
    """The ``part.revolve`` / ``part.cut_revolve`` text this command writes.

    Kwarg order is exactly: angle, axis, angle2, thin, name. ``axis`` is
    omitted for the Z default; ``angle`` is always written.
    """
    method = 'cut_revolve' if spec.kind == KIND_CUT else 'revolve'
    args = [spec.sketch_token]
    args.append(f'angle={_qty(spec.angle, spec.angle_unit)}')
    axis = (spec.axis or AXIS_Z).strip() or AXIS_Z
    if axis in (AXIS_X, AXIS_Y):
        args.append(f'axis={axis!r}')
    if spec.direction2:
        args.append(f'angle2={_qty(spec.angle2, spec.angle_unit)}')
    if spec.thin_on:
        args.append(f'thin={_qty(spec.thin, spec.length_unit)}')
    if spec.name.strip():
        args.append(f'name={spec.name.strip()!r}')
    return f'{part}.{method}({", ".join(args)})'


def schematic_caption(spec: RevolveSpec) -> str:
    """Isolated schematic label. Not B-rep. Never mutates geometry."""
    axis = (spec.axis or AXIS_Z).strip() or AXIS_Z
    if axis not in SUPPORTED_AXES:
        axis = AXIS_Z
    angle_deg = angle_to_degrees(spec.angle, spec.angle_unit)
    if angle_deg is None:
        angle_text = '?'
    else:
        angle_text = _fmt_caption_degrees(angle_deg)
    side = 'Cut' if spec.kind == KIND_CUT else 'Boss'
    text = f'Schematic only — {side}, {angle_text}° about {axis}'
    if spec.direction2:
        back = angle_to_degrees(spec.angle2, spec.angle_unit)
        back_text = '?' if back is None else _fmt_caption_degrees(back)
        text += f', {back_text}° back'
    if spec.thin_on:
        unit = spec.length_unit or 'mm'
        thick = _parse_user_number(spec.thin)
        if thick is None:
            thick_text = '?'
        else:
            thick_text = _fmt_caption_number(thick)
        text += f', thin {thick_text} {unit}'
    return text


def apply_revolve(source: str, spec: RevolveSpec, *, part=None
                  ) -> 'SourceEdit | Refusal':
    """Write one revolve call, or refuse without mutating ``source``."""
    original = source
    refused = validate_spec(spec, part=part, source=source)
    if refused is not None:
        return refused

    parsed_angle = _parse_user_number(spec.angle)
    parsed_angle2 = spec.angle2
    if spec.direction2:
        if spec.angle2 is None:
            parsed_angle2 = 0.0
        else:
            parsed_angle2 = _parse_user_number(spec.angle2, positive=False)
    parsed_thin = spec.thin
    if spec.thin_on:
        parsed_thin = _parse_user_number(spec.thin, positive=True)
    spec = replace(
        spec, angle=parsed_angle, angle2=parsed_angle2, thin=parsed_thin)

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    owner = _part_name(tree)
    if owner is None:
        return Refusal(NO_PART)

    from kenforma.ui.extrude_emit import sketch_defs

    defs = sketch_defs(tree, owner)
    matches = [
        node for node in defs
        if int(getattr(node, 'lineno', 0) or 0) == int(spec.sketch_lineno)
        and str(getattr(node, 'name', '') or '') == spec.sketch_token
    ]
    if len(matches) != 1:
        return Refusal(NEED_SKETCH)

    length_canon = _canonical_length_name(
        spec.length_unit or document_length_unit(original, part))
    bound_len = _bind_unit_expr(source, tree, length_canon)
    if isinstance(bound_len, Refusal):
        return bound_len
    source, tree, length_expr = bound_len
    angle_canon = _canonical_angle_name(
        spec.angle_unit or document_angle_unit(original, part))
    bound_ang = _bind_unit_expr(source, tree, angle_canon)
    if isinstance(bound_ang, Refusal):
        return bound_ang
    source, tree, angle_expr = bound_ang
    ensured_len = ensure_unit_import(source, length_canon)
    if isinstance(ensured_len, Refusal):
        return ensured_len
    source, length_expr = ensured_len
    ensured_ang = ensure_unit_import(source, angle_canon)
    if isinstance(ensured_ang, Refusal):
        return ensured_ang
    source, angle_expr = ensured_ang
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    spec = replace(spec, length_unit=length_expr, angle_unit=angle_expr)
    after = max(_last_part_line(tree, owner), int(spec.sketch_lineno))
    if after <= 0:
        return Refusal(NO_PART)

    block = format_revolve_call(owner, spec)
    lines = source.split('\n')
    new = block.split('\n')
    if after > 0 and after <= len(lines) and lines[after - 1].strip():
        new = [''] + new
    out = lines[:after] + new + lines[after:]
    call_line = after + 1 + (1 if new and new[0] == '' else 0)
    text = '\n'.join(out)
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'

    shown = spec.sketch_name or spec.sketch_token
    verb = 'Revolved cut' if spec.kind == KIND_CUT else 'Revolved'
    return SourceEdit(
        text=text,
        call_line=call_line,
        summary=f'{verb} {shown}',
        base=original,
    )


def apply_revolve_to_window(window, spec: RevolveSpec
                            ) -> 'SourceEdit | Refusal':
    """One ``_replace_feature_source`` write on the shared feature-undo stack."""
    if window_is_assembly(window):
        refused = Refusal(ASSEMBLY_REFUSAL)
        _show_window_error(window, refused)
        return refused
    source = current_source(window)
    part = getattr(window, '_last_part', None)
    dirty_before = bool(getattr(window, '_dirty', False))
    edit = apply_revolve(source, spec, part=part)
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
                prior_dirty=dirty_before, rebuild=True)
            if not restored:
                refused = Refusal(ROLLBACK_EDIT_KEPT, outcome.message)
                show_kept_edit(window, refused)
                return refused
        refused = Refusal(REBUILD_ROLLED_BACK, outcome.message)
        _show_window_error(window, refused)
        return refused
    go = getattr(getattr(window, '_editor', None), 'go_to_line', None)
    if callable(go) and edit.call_line:
        go(edit.call_line)
    return edit


def bind_revolve_boss(window):
    """Zero-arg palette trigger. Imports the dialog only when fired."""

    def _open():
        from kenforma.ui.product_revolve_dialog import open_revolve_dialog
        open_revolve_dialog(window, kind=KIND_BOSS)
    return _open


def bind_revolve_cut(window):
    """Zero-arg palette trigger for Revolved Cut. Dialog imports on fire."""

    def _open():
        from kenforma.ui.product_revolve_dialog import open_revolve_dialog
        open_revolve_dialog(window, kind=KIND_CUT)
    return _open


def _show_window_error(window, refused: Refusal) -> None:
    bar = getattr(window, '_statusbar', None)
    show = getattr(bar, 'show_error', None)
    if callable(show):
        show(str(refused))


__all__ = (
    'ANGLE2_TIP',
    'ANGLE_SUM',
    'ASSEMBLY_REFUSAL',
    'AXIS_OPTIONS',
    'AXIS_TIP',
    'AXIS_X',
    'AXIS_Y',
    'AXIS_Z',
    'FIELD_ANGLE',
    'FIELD_ANGLE2',
    'FIELD_NAME',
    'FIELD_SKETCH',
    'FIELD_THIN',
    'KEY_REVOLVE_BOSS',
    'KEY_REVOLVE_CUT',
    'KIND_BOSS',
    'KIND_CUT',
    'NEED_SKETCH',
    'REBUILD_ROLLED_BACK',
    'REVOLVE_BOSS_KEYWORDS',
    'REVOLVE_CUT_KEYWORDS',
    'RevolveCheck',
    'RevolveSpec',
    'THIN_TIP',
    'TITLE_REVOLVE_BOSS',
    'TITLE_REVOLVE_CUT',
    'UNCHANGED',
    'angle_must_message',
    'angle_to_degrees',
    'apply_revolve',
    'apply_revolve_to_window',
    'bind_revolve_boss',
    'bind_revolve_cut',
    'default_angle',
    'default_angle2',
    'default_angle_text',
    'default_angle2_text',
    'default_thickness_text',
    'format_revolve_call',
    'list_sketches',
    'revolve_command_enabled',
    'revolve_disabled_reason',
    'schematic_caption',
    'thin_must_message',
    'validate_spec',
    'validate_spec_with_field',
)
