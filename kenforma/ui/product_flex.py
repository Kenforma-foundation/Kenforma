"""
kenforma.ui.product_flex
========================
Ctrl+K Flex… — spec, validation, source emit, window apply. No Qt.

Authors one ``part.flex`` between two offset trim planes. Each mode
takes exactly one driving kwarg (angle / factor / distance). Preview
never mutates live geometry. Apply is one existing source-undo write
plus one no-save rebuild. A rebuild that raises or returns failure
rolls the write back.
"""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass
from typing import Optional

from kenforma.part.flex import ANGLE_MODES, DISTANCE_MODE, FACTOR_MODE
from kenforma.ui._numeric_text import decimal_comma_hint, normalize_numeric_text
from kenforma.ui._source_rewrite import ensure_unit_import
from kenforma.ui.feature_name import feature_name_message, names_in_use
from kenforma.ui.hole_emit import _last_part_line
from kenforma.ui.picking import Refusal
from kenforma.ui.product_extrude_conditions import (
    _bind_unit_expr,
    _canonical_angle_name,
    _canonical_length_name,
    current_source,
    document_angle_unit,
    document_length_unit,
    list_solid_bodies,
    window_is_assembly,
)
from kenforma.ui.rebuild_after_edit import (
    ROLLBACK_EDIT_KEPT,
    run_after_edit,
    show_kept_edit,
    try_roll_back_edit,
)
from kenforma.ui.sketch_emit import SourceEdit, _parse, _part_name


KEY_FLEX = 'flex'
TITLE_FLEX = 'Flex…'
FLEX_KEYWORDS = (
    'flex', 'bend', 'twist', 'taper', 'stretch', 'deform',
)

ASSEMBLY_REFUSAL = 'Flex works on a part. Open a part document first.'
NEED_BODY = 'Flex needs a solid body. Run the part first.'
UNCHANGED = 'The feature was not added. The feature tree is unchanged.'

MODES = ('bend', 'twist', 'taper', 'stretch')
MODE_LABELS = (
    ('bend', 'Bend'),
    ('twist', 'Twist'),
    ('taper', 'Taper'),
    ('stretch', 'Stretch'),
)
TRIM_REFS = ('XY', 'YZ', 'XZ')
AXIS_CHOICES = ('', 'X', 'Y', 'Z')
AXIS_LABELS = (
    ('', 'Default'),
    ('X', 'X'),
    ('Y', 'Y'),
    ('Z', 'Z'),
)
# Trim-plane normal is the axis that must not be offered as a bend axis.
_TRIM_NORMAL = {'XY': 'Z', 'YZ': 'X', 'XZ': 'Y'}

FIELD_OFFSET_1 = 'offset_1'
FIELD_OFFSET_2 = 'offset_2'
FIELD_ANGLE = 'angle'
FIELD_FACTOR = 'factor'
FIELD_DISTANCE = 'distance'
FIELD_DEFLECTION = 'deflection'
FIELD_NAME = 'name'

_DEFAULT_OFFSETS = {
    'mm': (10.0, 30.0),
    'cm': (1.0, 3.0),
    'meter': (0.01, 0.03),
    'inch': (0.4, 1.2),
}
_DEFAULT_DISTANCE = {
    'mm': 5.0,
    'cm': 0.5,
    'meter': 0.005,
    'inch': 0.2,
}
_DEFAULT_FACTOR = 0.8
_DEFAULT_ANGLE_DEGREE = 90.0


@dataclass(frozen=True)
class FlexSpec:
    """Values collected by Flex… . Numeric fields stay as typed text."""

    body: str
    mode: str
    trim_ref: str
    offset_1: str
    offset_2: str
    angle: str = ''
    factor: str = ''
    distance: str = ''
    axis: str = ''
    deflection: str = ''
    name: str = ''
    length_unit: str = 'mm'
    angle_unit: str = 'degree'


@dataclass(frozen=True)
class FlexCheck:
    """Validation or preflight result. ``field`` is the widget to focus."""

    refusal: Optional[Refusal] = None
    field: str = ''


def trim_offsets_message(length_unit: str) -> str:
    return f'Trim offsets must be numbers in {length_unit}.'


EQUAL_OFFSETS = 'Trim planes must be apart. Use two different offsets.'


def _angle_cap_copy(angle_unit: str) -> str:
    if _canonical_angle_name(angle_unit) == 'radian':
        return 'inside ±2π rad'
    return 'inside ±360°'


def angle_message(angle_unit: str) -> str:
    return (
        f'Angle must be a non-zero number in {angle_unit}, '
        f'{_angle_cap_copy(angle_unit)}.'
    )


FACTOR_MESSAGE = 'Factor must be a positive number, such as 0.8.'


def distance_message(length_unit: str) -> str:
    return f'Distance must be a non-zero number in {length_unit}.'


def deflection_message(length_unit: str) -> str:
    return (
        f'Deflection must be a positive number in {length_unit}, '
        'or empty for the default.'
    )


def parse_number(text) -> Optional[float]:
    """``None`` when empty, non-numeric, or non-finite."""
    raw = normalize_numeric_text(text)
    if not raw:
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(value):
        return None
    return value


def format_number(value: float) -> str:
    """Source / caption literal. Whole numbers stay integers."""
    number = float(value)
    if not math.isfinite(number):
        return str(number)
    if number == int(number) and abs(number) < 1e15:
        return str(int(number))
    return format(number, '.12g')


def default_offsets(length_unit: str) -> tuple[float, float]:
    key = _canonical_length_name(length_unit)
    return _DEFAULT_OFFSETS.get(key, (10.0, 30.0))


def default_distance(length_unit: str) -> float:
    key = _canonical_length_name(length_unit)
    return _DEFAULT_DISTANCE.get(key, 5.0)


def default_angle(angle_unit: str) -> float:
    if _canonical_angle_name(angle_unit) == 'radian':
        return math.pi / 2.0
    return _DEFAULT_ANGLE_DEGREE


def default_factor() -> float:
    return _DEFAULT_FACTOR


def axes_for_trim(trim_ref: str) -> tuple[tuple[str, str], ...]:
    """Axis choices that are not parallel to the trim-plane normal."""
    blocked = _TRIM_NORMAL.get((trim_ref or 'XY').strip().upper(), '')
    return tuple(row for row in AXIS_LABELS if row[0] != blocked)


def units_for_part(source: str = '', part=None) -> tuple[str, str]:
    length = _canonical_length_name(document_length_unit(source, part))
    angle = _canonical_angle_name(document_angle_unit(source, part))
    return length, angle


def flex_disabled_reason(window) -> str:
    """Grey-row sentence. Empty when the command can run."""
    if window is None:
        return NEED_BODY
    if window_is_assembly(window):
        return ASSEMBLY_REFUSAL
    part = getattr(window, '_last_part', None)
    if not list_solid_bodies(part):
        return NEED_BODY
    return ''


def flex_command_enabled(window) -> bool:
    return not flex_disabled_reason(window)


def bind_flex(window):
    """Zero-arg palette trigger. Imports the dialog only when fired."""

    def _run():
        from kenforma.ui.product_flex_dialog import open_flex_dialog
        open_flex_dialog(window)
    return _run


def _angle_limit(angle_unit: str) -> float:
    if _canonical_angle_name(angle_unit) == 'radian':
        return 2.0 * math.pi
    return 360.0


def parsed_offsets(spec: FlexSpec) -> tuple[Optional[float], Optional[float]]:
    return parse_number(spec.offset_1), parse_number(spec.offset_2)


def ordered_offsets(spec: FlexSpec) -> Optional[tuple[float, float]]:
    first, second = parsed_offsets(spec)
    if first is None or second is None:
        return None
    if first <= second:
        return (first, second)
    return (second, first)


def driving_number(spec: FlexSpec) -> Optional[float]:
    mode = (spec.mode or '').strip().lower()
    if mode in ANGLE_MODES:
        return parse_number(spec.angle)
    if mode == FACTOR_MODE:
        return parse_number(spec.factor)
    if mode == DISTANCE_MODE:
        return parse_number(spec.distance)
    return None


def driving_value_text(spec: FlexSpec) -> str:
    value = driving_number(spec)
    if value is None:
        return ''
    mode = (spec.mode or '').strip().lower()
    text = format_number(value)
    if mode in ANGLE_MODES:
        return f'{text} {spec.angle_unit}'
    if mode == DISTANCE_MODE:
        return f'{text} {spec.length_unit}'
    return text


def schematic_caption(spec: FlexSpec) -> str:
    """Label-section schematic. Not a B-rep preview."""
    mode = (spec.mode or 'bend').strip().lower() or 'bend'
    ref = (spec.trim_ref or 'XY').strip() or 'XY'
    length = spec.length_unit or 'mm'
    ordered = ordered_offsets(spec)
    if ordered is None:
        first = str(spec.offset_1 or '').strip() or '?'
        second = str(spec.offset_2 or '').strip() or '?'
        o1, o2 = first, second
    else:
        o1, o2 = format_number(ordered[0]), format_number(ordered[1])
    caption = (
        f'Schematic only — {mode} between {ref} +{o1} and +{o2} {length}'
    )
    driving = driving_value_text(spec)
    if driving:
        caption += f', {driving}'
    return caption


def _comma_or_none(text, field: str) -> Optional[FlexCheck]:
    hint = decimal_comma_hint(text)
    if hint is None:
        return None
    return FlexCheck(Refusal(hint, UNCHANGED), field)


def validate_flex_spec(spec: FlexSpec, *, part=None) -> FlexCheck:
    """Field checks from spec 5. Plane order is not refused."""
    length = spec.length_unit or 'mm'
    angle_unit = spec.angle_unit or 'degree'
    mode = (spec.mode or '').strip().lower()
    first, second = parsed_offsets(spec)
    if first is None:
        hinted = _comma_or_none(spec.offset_1, FIELD_OFFSET_1)
        if hinted is not None:
            return hinted
        return FlexCheck(
            Refusal(trim_offsets_message(length), UNCHANGED), FIELD_OFFSET_1)
    if second is None:
        hinted = _comma_or_none(spec.offset_2, FIELD_OFFSET_2)
        if hinted is not None:
            return hinted
        return FlexCheck(
            Refusal(trim_offsets_message(length), UNCHANGED), FIELD_OFFSET_2)
    if first == second:
        return FlexCheck(Refusal(EQUAL_OFFSETS, UNCHANGED), FIELD_OFFSET_2)

    if mode in ANGLE_MODES:
        hinted = _comma_or_none(spec.angle, FIELD_ANGLE)
        if hinted is not None and parse_number(spec.angle) is None:
            return hinted
        angle = parse_number(spec.angle)
        limit = _angle_limit(angle_unit)
        if (
            angle is None
            or angle == 0.0
            or abs(angle) >= limit
        ):
            return FlexCheck(
                Refusal(angle_message(angle_unit), UNCHANGED), FIELD_ANGLE)
    elif mode == FACTOR_MODE:
        hinted = _comma_or_none(spec.factor, FIELD_FACTOR)
        if hinted is not None and parse_number(spec.factor) is None:
            return hinted
        factor = parse_number(spec.factor)
        if factor is None or factor <= 0.0:
            return FlexCheck(Refusal(FACTOR_MESSAGE, UNCHANGED), FIELD_FACTOR)
    elif mode == DISTANCE_MODE:
        hinted = _comma_or_none(spec.distance, FIELD_DISTANCE)
        if hinted is not None and parse_number(spec.distance) is None:
            return hinted
        distance = parse_number(spec.distance)
        if distance is None or distance == 0.0:
            return FlexCheck(
                Refusal(distance_message(length), UNCHANGED), FIELD_DISTANCE)
    else:
        return FlexCheck(
            Refusal(angle_message(angle_unit), UNCHANGED), FIELD_ANGLE)

    raw_defl = str(spec.deflection or '').strip()
    if raw_defl:
        hinted = _comma_or_none(spec.deflection, FIELD_DEFLECTION)
        if hinted is not None and parse_number(spec.deflection) is None:
            return hinted
        deflection = parse_number(spec.deflection)
        if deflection is None or deflection <= 0.0:
            return FlexCheck(
                Refusal(deflection_message(length), UNCHANGED),
                FIELD_DEFLECTION,
            )

    if part is not None:
        clash = feature_name_message(
            names_in_use(part), spec.name, allow_blank=True)
        if clash:
            return FlexCheck(Refusal(clash, UNCHANGED), FIELD_NAME)
    return FlexCheck()


def format_flex_call(
    host: str,
    spec: FlexSpec,
    *,
    length_expr: str | None = None,
    angle_expr: str | None = None,
) -> str:
    """One ``part.flex`` statement. Kwarg order is pinned."""
    ordered = ordered_offsets(spec)
    if ordered is None:
        lo, hi = 0.0, 0.0
    else:
        lo, hi = ordered
    length = length_expr or spec.length_unit or 'mm'
    angle_unit = angle_expr or spec.angle_unit or 'degree'
    mode = (spec.mode or 'bend').strip().lower()
    ref = (spec.trim_ref or 'XY').strip() or 'XY'
    plane = f'{host}.{ref}_plane'
    trim = (
        f'trim_planes=({host}.offset_plane({plane}, {format_number(lo)} * {length}), '
        f'{host}.offset_plane({plane}, {format_number(hi)} * {length}))'
    )
    args = [repr(spec.body), repr(mode), trim]
    if mode in ANGLE_MODES:
        args.append(
            f'angle={format_number(parse_number(spec.angle) or 0.0)} * {angle_unit}'
        )
    elif mode == FACTOR_MODE:
        args.append(f'factor={format_number(parse_number(spec.factor) or 0.0)}')
    else:
        args.append(
            f'distance={format_number(parse_number(spec.distance) or 0.0)} * {length}'
        )
    axis = str(spec.axis or '').strip()
    if mode in ANGLE_MODES and axis:
        args.append(f'axis={axis!r}')
    raw_defl = str(spec.deflection or '').strip()
    if raw_defl:
        deflection = parse_number(spec.deflection)
        if deflection is not None:
            args.append(f'deflection={format_number(deflection)} * {length}')
    name = str(spec.name or '').strip()
    if name:
        args.append(f'name={name!r}')
    return f'{host}.flex({", ".join(args)})'


def _length_qty(name: str):
    from kenforma.units import cm, inch, meter, mm

    key = _canonical_length_name(name)
    return {
        'mm': mm,
        'inch': inch,
        'cm': cm,
        'meter': meter,
        'm': meter,
    }.get(key, mm)


def _angle_qty(name: str):
    from kenforma.units import degree, radian

    key = _canonical_angle_name(name)
    return radian if key == 'radian' else degree


def preflight_flex(part, spec: FlexSpec) -> Optional[str]:
    """Call the public API on a deepcopy. ``None`` means clear."""
    if part is None:
        return None
    try:
        clone = copy.deepcopy(part)
    except Exception:
        return UNCHANGED
    ordered = ordered_offsets(spec)
    if ordered is None:
        return UNCHANGED
    lo, hi = ordered
    ref = (spec.trim_ref or 'XY').strip() or 'XY'
    plane = getattr(clone, f'{ref}_plane', None)
    if plane is None:
        return UNCHANGED
    length_u = _length_qty(spec.length_unit)
    angle_u = _angle_qty(spec.angle_unit)
    mode = (spec.mode or '').strip().lower()
    kwargs = {
        'trim_planes': (
            clone.offset_plane(plane, lo * length_u),
            clone.offset_plane(plane, hi * length_u),
        ),
    }
    if mode in ANGLE_MODES:
        kwargs['angle'] = (parse_number(spec.angle) or 0.0) * angle_u
    elif mode == FACTOR_MODE:
        kwargs['factor'] = parse_number(spec.factor)
    else:
        kwargs['distance'] = (parse_number(spec.distance) or 0.0) * length_u
    axis = str(spec.axis or '').strip()
    if mode in ANGLE_MODES and axis:
        kwargs['axis'] = axis
    raw_defl = str(spec.deflection or '').strip()
    if raw_defl:
        deflection = parse_number(spec.deflection)
        if deflection is not None:
            kwargs['deflection'] = deflection * length_u
    name = str(spec.name or '').strip()
    if name:
        kwargs['name'] = name
    try:
        clone.flex(spec.body, mode, **kwargs)
    except (ValueError, TypeError, RuntimeError) as exc:
        return str(exc) or UNCHANGED
    return None


def _resolve_unit(source: str, tree, canonical: str):
    """Alias-aware spelling, then the shared ``_bind_unit_expr`` fallback."""
    try:
        ensured = ensure_unit_import(source, canonical)
        if isinstance(ensured, tuple) and len(ensured) == 2:
            text, expr = ensured
            parsed = _parse(text)
            if isinstance(parsed, Refusal):
                return parsed
            if expr:
                return text, parsed, expr
        if isinstance(ensured, Refusal):
            return ensured
        return _bind_unit_expr(source, tree, canonical)
    except Exception:
        return Refusal(UNCHANGED)


def apply_flex(source: str, spec: FlexSpec, *, part=None
               ) -> 'SourceEdit | Refusal':
    """Validate, preflight, and append one ``part.flex`` call."""
    original = source
    check = validate_flex_spec(spec, part=part)
    if check.refusal is not None:
        return check.refusal
    message = preflight_flex(part, spec)
    if message:
        return Refusal(message, UNCHANGED)

    try:
        tree = _parse(source)
        if isinstance(tree, Refusal):
            return tree
        owner = _part_name(tree)
        if owner is None:
            return Refusal(NEED_BODY, UNCHANGED)

        length_canon = _canonical_length_name(
            spec.length_unit or document_length_unit(original, part))
        angle_canon = _canonical_angle_name(
            spec.angle_unit or document_angle_unit(original, part))
        bound_len = _resolve_unit(source, tree, length_canon)
        if isinstance(bound_len, Refusal):
            return bound_len
        source, tree, length_expr = bound_len
        bound_ang = _resolve_unit(source, tree, angle_canon)
        if isinstance(bound_ang, Refusal):
            return bound_ang
        source, tree, angle_expr = bound_ang

        after = _last_part_line(tree, owner)
        if after <= 0:
            return Refusal(NEED_BODY, UNCHANGED)

        block = format_flex_call(
            owner, spec, length_expr=length_expr, angle_expr=angle_expr)
        lines = source.split('\n')
        new = [block]
        if after > 0 and after <= len(lines) and lines[after - 1].strip():
            new = [''] + new
        out = lines[:after] + new + lines[after:]
        call_line = after + 1 + (1 if new and new[0] == '' else 0)
        text = '\n'.join(out)
        if source.endswith('\n') and not text.endswith('\n'):
            text += '\n'
        compile(text, '<kenforma-flex>', 'exec')
    except Exception:
        return Refusal(UNCHANGED)
    summary = f"Flex {spec.mode} {spec.body}".strip()
    return SourceEdit(
        text=text,
        call_line=call_line,
        summary=summary,
        base=original,
    )


def apply_flex_to_window(window, spec: FlexSpec) -> 'SourceEdit | Refusal':
    """One ``_replace_feature_source`` write, then rerun. Mirrors revolve."""
    if window_is_assembly(window):
        refused = Refusal(ASSEMBLY_REFUSAL, UNCHANGED)
        _show_window_error(window, refused)
        return refused
    source = current_source(window)
    part = getattr(window, '_last_part', None)
    prior_dirty = bool(getattr(window, '_dirty', False))
    edit = apply_flex(source, spec, part=part)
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
        refused = Refusal(UNCHANGED, outcome.message)
        _show_window_error(window, refused)
        return refused
    go = getattr(getattr(window, '_editor', None), 'go_to_line', None)
    if callable(go) and edit.call_line:
        go(edit.call_line)
    return edit


def _show_window_error(window, refused: Refusal) -> None:
    bar = getattr(window, '_statusbar', None)
    show = getattr(bar, 'show_error', None)
    if callable(show):
        show(str(refused))


__all__ = (
    'ASSEMBLY_REFUSAL',
    'AXIS_CHOICES',
    'AXIS_LABELS',
    'EQUAL_OFFSETS',
    'FACTOR_MESSAGE',
    'FIELD_ANGLE',
    'FIELD_DEFLECTION',
    'FIELD_DISTANCE',
    'FIELD_FACTOR',
    'FIELD_OFFSET_1',
    'FIELD_OFFSET_2',
    'FLEX_KEYWORDS',
    'FlexCheck',
    'FlexSpec',
    'KEY_FLEX',
    'MODE_LABELS',
    'MODES',
    'NEED_BODY',
    'TITLE_FLEX',
    'TRIM_REFS',
    'UNCHANGED',
    'angle_message',
    'apply_flex',
    'apply_flex_to_window',
    'bind_flex',
    'deflection_message',
    'distance_message',
    'driving_value_text',
    'flex_command_enabled',
    'flex_disabled_reason',
    'format_flex_call',
    'format_number',
    'ordered_offsets',
    'parse_number',
    'preflight_flex',
    'schematic_caption',
    'trim_offsets_message',
    'units_for_part',
    'validate_flex_spec',
)
