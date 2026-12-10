"""
kenforma.ui.product_component_linear_pattern
============================================
Ctrl+K Component Linear Pattern… — source adapter. No Qt.

Always appends ``asm.pattern_linear(...)`` after the last top-level
statement (end of the script). Preview never mutates the live
assembly; preflight is ``copy.deepcopy``. After the write, a verify
re-run of the edited source must build ``count`` pattern members, or
``count * count_2`` when a second axis is fully specified.
"""

from __future__ import annotations

import ast
import copy
import math
import os

from kenforma.ui._numeric_text import (
    decimal_comma_hint,
    normalize_numeric_text,
    other_unit_hint,
    unit_suffix_hint,
)
from kenforma.ui.hole_emit import replacement_span
from kenforma.ui.mate_emit import (
    _assembly_name,
    file_length_unit,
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


KEY = 'component_linear_pattern'
KEY_COMPONENT_LINEAR_PATTERN = KEY
TITLE = 'Component Linear Pattern…'
KEYWORDS = (
    'linear pattern', 'component pattern', 'pattern', 'array',
    'repeat component',
)
GROUP = 'Assembly'
CTX = 'assembly'
CHECKPOINT_ENV = 'KENFORMA_FEATURE_CHECKPOINTS'
NO_CACHE_ENV = 'KENFORMA_NO_CACHE'
OK_TOOLTIP = 'Add the component linear pattern and re-solve.'
OBJECT_NAME = 'componentLinearPatternDialog'
HOST_FALLBACK = 'asm'
DIRECTIONS = ('+X', '-X', '+Y', '-Y', '+Z', '-Z')
MAX_COUNT = 100
DEFAULT_COUNT = 3
PATTERN_PREFIX = 'Pattern'

ASSEMBLY_ONLY = (
    'Component Linear Pattern works on an assembly. Open an assembly '
    'document first.'
)
NEED_COMPONENT = (
    'This assembly has no components with their own variable. Insert a '
    'part with name= and its own variable in the script, then reopen '
    'Component Linear Pattern…'
)
SPACING_NUMBER = (
    'Spacing must be a number of {unit}. Type 50 for 50 {unit} between '
    'copies.'
)
SPACING_POSITIVE = (
    'Spacing must be more than 0. Type the distance between copies, '
    'such as 50.'
)
NEED_UNIT = (
    'This script imports no length unit to write the spacing in. Add mm '
    'to its from kenforma.units import line, then reopen Component '
    'Linear Pattern…'
)
COUNT_NUMBER = (
    'Count must be a whole number of 2 or more, counting the original. '
    'Type 3 for two copies.'
)
COUNT_LABEL = 'Count (incl. seed)'
COUNT_TOO_MANY = (
    'Count must be 100 or fewer from this dialog. Type a smaller count, '
    'or write the pattern call in the editor for more.'
)
SECOND_NONE = 'None'
SECOND_DIRECTION_LABEL = 'Second direction'
COUNT_2_LABEL = 'Second count (incl. first row)'
DEFAULT_COUNT_2 = 2
SPACING_HINT = 'Distance between copies, such as 50'
SPACING_2_HINT = 'Distance between rows, such as 60'
SECOND_PARALLEL = (
    'The second direction runs along the first. Pick a direction at '
    'right angles to it, such as +Y.'
)
SPACING_2_NUMBER = (
    'Second spacing must be a number of {unit}. Type 60 for 60 {unit} '
    'between rows.'
)
SPACING_2_POSITIVE = (
    'Second spacing must be more than 0. Type the distance between '
    'rows, such as 60.'
)
COUNT_2_NUMBER = (
    'Second count must be a whole number of 2 or more, counting the '
    'first row. Type 2 for one more row.'
)
GRID_TOO_MANY = (
    'Count times second count must be 100 or fewer from this dialog. '
    'Type smaller counts, such as 10 and 10.'
)
VERIFY_FAILED = (
    'Pattern {name!r} did not build {count} components after {line!r} '
    'at line {lineno}. The edit was rolled back. Close this dialog, '
    'check the seed component in the editor, then reopen Component '
    'Linear Pattern…'
)
NOT_WRITTEN = (
    'The pattern was not added: {error}. Nothing was written. '
    'Close this dialog, then reopen Component Linear Pattern…'
)
UNCHANGED = (
    'The pattern was not added: {error}. The edit was rolled back. '
    'Close this dialog, then reopen Component Linear Pattern…'
)
ADDED_LINE = 'Added {call} at line {lineno}.'
_ZWSP = '\u200b'


def current_assembly(window):
    """Live assembly on ``window._mate_result``, or ``None``."""
    return getattr(getattr(window, '_mate_result', None), 'assembly', None)


def source_length_unit(source: str) -> str:
    """Length unit the file actually imports, or ``''`` when it binds none."""
    return file_length_unit(source or '', default='')


def display_length_unit(source: str) -> str:
    """Unit shown on the Spacing label; ``mm`` when the file binds none."""
    return source_length_unit(source) or 'mm'


def _source_tree(source: str):
    return _parse(source or '')


def instance_variable_map(source: str) -> dict[str, str]:
    tree = _source_tree(source)
    if isinstance(tree, Refusal):
        return {}
    return instance_variables(tree)


def instance_rows(window) -> tuple[tuple[str, str], ...]:
    """``(label, instance_name)`` in insert order, only named variables."""
    source = current_source(window)
    variables = instance_variable_map(source)
    if not variables:
        return ()
    rows: list[tuple[str, str]] = []
    seen: set[str] = set()
    assembly = current_assembly(window)
    for inst in getattr(assembly, 'instances', ()) or ():
        name = str(getattr(inst, 'name', '') or '').strip()
        if name and name in variables and name not in seen:
            rows.append((name, name))
            seen.add(name)
    for name in variables:
        if name not in seen:
            rows.append((name, name))
            seen.add(name)
    return tuple(rows)


def direction_rows(_so_far=()) -> tuple[tuple[str, str], ...]:
    return tuple((face, face) for face in DIRECTIONS)


def second_direction_rows(_so_far=()) -> tuple[tuple[str, str], ...]:
    return tuple((face, face) for face in (SECOND_NONE,) + DIRECTIONS)


def second_axis_on(direction_2) -> bool:
    """True when the dialog's second direction is a real axis, not None."""
    text = '' if direction_2 is None else str(direction_2).strip()
    return bool(text) and text != SECOND_NONE


def _axis_letter(face: str) -> str:
    text = (face or '').strip()
    if text[:1] in '+-':
        return text[1:]
    return text


def directions_are_parallel(first: str, second: str) -> bool:
    """True when ``second`` is ``first`` or its opposite (same axis)."""
    a = _axis_letter(first)
    b = _axis_letter(second)
    return bool(a) and a == b


def component_linear_pattern_disabled_reason(window) -> str:
    if not window_is_assembly(window):
        return ASSEMBLY_ONLY
    if not instance_variable_map(current_source(window)):
        return NEED_COMPONENT
    return ''


def component_linear_pattern_command_enabled(window) -> bool:
    return not component_linear_pattern_disabled_reason(window)


def echo_spacing(text) -> str:
    """Strip-only echo of typed Spacing text."""
    return ('' if text is None else str(text)).strip()


def echo_count(text) -> str:
    """Strip-only echo of typed Count text."""
    return ('' if text is None else str(text)).strip()


def _spacing_refusal(value: float) -> str:
    return SPACING_POSITIVE if value <= 0 else ''


def _spacing_2_refusal(value: float) -> str:
    return SPACING_2_POSITIVE if value <= 0 else ''


def parse_spacing(text, *, unit: str = 'mm') -> tuple[float | None, str]:
    """Finite positive number, decimal-comma hint, or the field's refusal.

    Typed numbers go through ``normalize_numeric_text`` then ``float``
    and a finite check. Raw ``float()`` is not used: ``'1_0'`` must
    refuse. A number-plus-unit suffix still refuses; ``unit`` only
    names the field in the copy.
    """
    original = '' if text is None else str(text)
    unit_name = (unit or 'mm').strip() or 'mm'
    raw = normalize_numeric_text(text)
    if not raw:
        return None, SPACING_NUMBER.format(unit=unit_name)
    value = None
    try:
        parsed = float(raw)
    except (TypeError, ValueError):
        parsed = None
    if parsed is not None and math.isfinite(parsed):
        value = parsed
    if value is None:
        hint = decimal_comma_hint(original)
        if hint is not None:
            return None, hint
        suffix = unit_suffix_hint(
            original, unit_name, same_unit_only=True,
            refusal=_spacing_refusal)
        if suffix is None:
            suffix = other_unit_hint(
                original, 'Spacing', unit_name, refusal=_spacing_refusal)
        if suffix is not None:
            return None, suffix
        return None, SPACING_NUMBER.format(unit=unit_name)
    if value <= 0:
        return None, SPACING_POSITIVE
    return value, ''


def parse_count(text) -> tuple[int | None, str]:
    """Whole number of 2..100, decimal-comma hint, or the field's refusal.

    Fold through ``normalize_numeric_text``, then ``float`` and a finite
    check, then require a whole number. Raw ``int()`` / ``float()`` on
    the typed text is not used: ``'1_0'`` must refuse, ``'3.0'`` must
    parse 3.
    """
    original = '' if text is None else str(text)
    raw = normalize_numeric_text(text)
    if not raw:
        return None, COUNT_NUMBER
    value = None
    try:
        parsed = float(raw)
    except (TypeError, ValueError):
        parsed = None
    if parsed is not None and math.isfinite(parsed):
        value = parsed
    if value is None:
        hint = decimal_comma_hint(original)
        if hint is not None:
            return None, hint
        return None, COUNT_NUMBER
    as_int = int(value)
    if value != as_int:
        return None, COUNT_NUMBER
    if as_int < 2:
        return None, COUNT_NUMBER
    if as_int > MAX_COUNT:
        return None, COUNT_TOO_MANY
    return as_int, ''


def echo_spacing_2(text) -> str:
    """Strip-only echo of typed Second spacing text."""
    return echo_spacing(text)


def echo_count_2(text) -> str:
    """Strip-only echo of typed Second count text."""
    return echo_count(text)


def parse_spacing_2(text, *, unit: str = 'mm') -> tuple[float | None, str]:
    """Finite positive second-axis spacing, or that field's refusal.

    Typed numbers go through ``normalize_numeric_text`` then ``float``
    and a finite check. Raw ``float()`` is not used: ``'1_0'`` must
    refuse. A number-plus-unit suffix still refuses; ``unit`` only
    names the field in the copy.
    """
    original = '' if text is None else str(text)
    unit_name = (unit or 'mm').strip() or 'mm'
    raw = normalize_numeric_text(text)
    if not raw:
        return None, SPACING_2_NUMBER.format(unit=unit_name)
    value = None
    try:
        parsed = float(raw)
    except (TypeError, ValueError):
        parsed = None
    if parsed is not None and math.isfinite(parsed):
        value = parsed
    if value is None:
        hint = decimal_comma_hint(original)
        if hint is not None:
            return None, hint
        suffix = unit_suffix_hint(
            original, unit_name, same_unit_only=True,
            refusal=_spacing_2_refusal)
        if suffix is None:
            suffix = other_unit_hint(
                original, 'Second spacing', unit_name,
                refusal=_spacing_2_refusal)
        if suffix is not None:
            return None, suffix
        return None, SPACING_2_NUMBER.format(unit=unit_name)
    if value <= 0:
        return None, SPACING_2_POSITIVE
    return value, ''


def parse_count_2(text) -> tuple[int | None, str]:
    """Whole number of 2 or more for the second axis, or that field's refusal.

    Fold through ``normalize_numeric_text``, then ``float`` and a finite
    check, then require a whole number. Raw ``int()`` / ``float()`` on
    the typed text is not used: ``'1_0'`` must refuse, ``'2.0'`` must
    parse 2. The grid cap is ``GRID_TOO_MANY`` on ``count * count_2``.
    """
    original = '' if text is None else str(text)
    raw = normalize_numeric_text(text)
    if not raw:
        return None, COUNT_2_NUMBER
    value = None
    try:
        parsed = float(raw)
    except (TypeError, ValueError):
        parsed = None
    if parsed is not None and math.isfinite(parsed):
        value = parsed
    if value is None:
        hint = decimal_comma_hint(original)
        if hint is not None:
            return None, hint
        return None, COUNT_2_NUMBER
    as_int = int(value)
    if value != as_int:
        return None, COUNT_2_NUMBER
    if as_int < 2:
        return None, COUNT_2_NUMBER
    return as_int, ''


def existing_pattern_names(source: str) -> set[str]:
    """``name=`` already used by a component pattern call in ``source``."""
    tree = _parse(source or '')
    if isinstance(tree, Refusal):
        return set()
    names: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not (isinstance(func, ast.Attribute)
                and func.attr in ('pattern_linear', 'pattern_circular')):
            continue
        for kw in node.keywords:
            if (kw.arg == 'name'
                    and isinstance(kw.value, ast.Constant)
                    and isinstance(kw.value.value, str)):
                names.add(kw.value.value)
    return names


def _assembly_pattern_taken(assembly, name: str) -> bool:
    if assembly is None or not name:
        return False
    try:
        assembly.pattern(name)
        return True
    except (KeyError, TypeError, AttributeError, ValueError):
        pass
    patterns = getattr(assembly, '_patterns', None) or {}
    if name in patterns:
        return True
    prefix = name + '.'
    for inst in getattr(assembly, 'instances', ()) or ():
        inst_name = str(getattr(inst, 'name', '') or '')
        if inst_name == name or inst_name.startswith(prefix):
            return True
    return False


def next_pattern_name(source: str, assembly=None) -> str:
    """Next unused ``PatternN``: not in source, last run, or ``PatternN.*``."""
    taken = existing_pattern_names(source or '')
    n = 1
    while True:
        name = f'{PATTERN_PREFIX}{n}'
        if name not in taken and not _assembly_pattern_taken(assembly, name):
            return name
        n += 1


def emit_pattern_linear_call(
    seed_variable: str, direction: str, spacing: float, count: int, name: str,
    *, host: str = HOST_FALLBACK, unit: str = 'mm',
    direction_2: str | None = None, spacing_2: float | None = None,
    count_2: int | None = None,
) -> str:
    call = (
        f'{host}.pattern_linear({seed_variable}, direction={direction!r}, '
        f'spacing={repr(float(spacing))} * {unit}, count={int(count)}'
    )
    if second_axis_on(direction_2):
        call += (
            f', direction_2={direction_2!r}, '
            f'spacing_2={repr(float(spacing_2))} * {unit}, '
            f'count_2={int(count_2)}'
        )
    return call + f', name={name!r})'


def added_status(call: str, lineno: int) -> str:
    return ADDED_LINE.format(call=call, lineno=lineno)


def verify_failed_message(name: str, count: int, call: str, lineno: int) -> str:
    return VERIFY_FAILED.format(
        name=name, count=count, line=call, lineno=lineno)


def unchanged_message(error: str) -> str:
    text = (error or '').strip() or 'rebuild failed'
    return UNCHANGED.format(error=text)


def not_written_message(error: str) -> str:
    text = (error or '').strip() or 'rebuild failed'
    return NOT_WRITTEN.format(error=text)


def strip_zwsp(text: str) -> str:
    """Copyable note / tooltip / ``_error`` must not contain U+200B."""
    return (text or '').replace(_ZWSP, '')


def _is_identifier_continue(ch: str) -> bool:
    return ch == '_' or ch.isalnum()


def _is_identifier_start(ch: str) -> bool:
    return ch == '_' or ch.isalpha()


def _zwsp_attr_dots(text: str) -> str:
    """ZWSP after ``asm.pattern_linear``, never inside ``50.0``."""
    out = []
    length = len(text)
    for i, ch in enumerate(text):
        out.append(ch)
        if ch != '.':
            continue
        prev = text[i - 1] if i else ''
        nxt = text[i + 1] if i + 1 < length else ''
        if (prev and nxt
                and _is_identifier_continue(prev)
                and _is_identifier_start(nxt)):
            out.append(_ZWSP)
    return ''.join(out)


def wrap_note_breaks(text: str) -> str:
    """ZWSP in a quoted ``pattern_linear`` call so it can wrap at min width.

    Insert a break after a dot only when it follows an identifier
    character and is followed by an identifier start, never between
    digits of a decimal.
    """
    clean = strip_zwsp(text)
    if 'pattern_linear(' not in clean:
        return clean
    marked = (
        clean.replace(', ', ',' + _ZWSP + ' ')
             .replace('(', '(' + _ZWSP)
    )
    return _zwsp_attr_dots(marked)


def format_exception(exc: BaseException) -> str:
    return f'{type(exc).__name__}: {exc}'


def validate_component_linear_pattern(
    *,
    seed: str,
    spacing_text: str = '',
    count_text: str = '',
    unit: str = 'mm',
    source: str = '',
    direction: str = '',
    direction_2: str = '',
    spacing_2_text: str = '',
    count_2_text: str = '',
) -> str:
    """Live-dialog / Qt-free refusal, or ``''`` when OK may write."""
    _spacing, error = parse_spacing(spacing_text, unit=unit or 'mm')
    if error:
        return error
    _count, error = parse_count(count_text)
    if error:
        return error
    if second_axis_on(direction_2):
        if directions_are_parallel(direction, direction_2):
            return SECOND_PARALLEL
        _spacing_2, error = parse_spacing_2(spacing_2_text, unit=unit or 'mm')
        if error:
            return error
        _count_2, error = parse_count_2(count_2_text)
        if error:
            return error
        if (_count is not None and _count_2 is not None
                and int(_count) * int(_count_2) > MAX_COUNT):
            return GRID_TOO_MANY
    if _spacing is not None and not source_length_unit(source):
        return NEED_UNIT
    if not (seed or '').strip():
        return NEED_COMPONENT
    return ''


def _spacing_quantity(value: float, unit: str):
    from kenforma.units import cm, inch, meter, mm

    mapping = {'mm': mm, 'inch': inch, 'in': inch, 'cm': cm, 'm': meter}
    qty = mapping.get(unit)
    if qty is None:
        return None
    return value * qty


def preflight_component_linear_pattern(
    assembly, seed_name: str, direction: str, spacing: float, count: int,
    name: str, *, unit: str = 'mm',
    direction_2: str | None = None, spacing_2: float | None = None,
    count_2: int | None = None,
) -> str:
    """Empty when deepcopy + ``pattern_linear`` adds the expected copies.

    Pure Python on a copy. Must not import ``kenforma.export``. A 1-D
    call adds ``count - 1`` instances; a 2-D grid adds
    ``count * count_2 - 1``.
    """
    if assembly is None:
        return 'the assembly is missing'
    try:
        clone = copy.deepcopy(assembly)
        seed = clone.get_instance(seed_name)
        qty = _spacing_quantity(float(spacing), unit)
        if qty is None:
            return NEED_UNIT
        before = len(tuple(getattr(clone, 'instances', ()) or ()))
        kwargs = dict(
            direction=direction, spacing=qty, count=int(count), name=name)
        extent = int(count)
        if second_axis_on(direction_2):
            qty_2 = _spacing_quantity(float(spacing_2), unit)
            if qty_2 is None:
                return NEED_UNIT
            kwargs['direction_2'] = direction_2
            kwargs['spacing_2'] = qty_2
            kwargs['count_2'] = int(count_2)
            extent = int(count) * int(count_2)
        clone.pattern_linear(seed, **kwargs)
        after = len(tuple(getattr(clone, 'instances', ()) or ()))
        expected = extent - 1
        if after - before != expected:
            return (
                f'did not add {expected} copies '
                f'(added {after - before})')
    except Exception as exc:
        return format_exception(exc)
    return ''


def plan_component_linear_pattern(
    source: str, seed_name: str, direction: str, spacing: float, count: int,
    *, unit: str = '', assembly=None,
    direction_2: str | None = None, spacing_2: float | None = None,
    count_2: int | None = None,
) -> 'SourceEdit | Refusal':
    """Append ``host.pattern_linear`` after the last top-level statement."""
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    variables = instance_variables(tree)
    seed_var = variables.get(seed_name)
    if not seed_var:
        return _refuse(NEED_COMPONENT)
    host = _assembly_name(tree) or HOST_FALLBACK
    name = next_pattern_name(source, assembly)
    length_unit = unit or source_length_unit(source) or 'mm'
    call = emit_pattern_linear_call(
        seed_var, direction, spacing, count, name,
        host=host, unit=length_unit,
        direction_2=direction_2, spacing_2=spacing_2, count_2=count_2)
    body = source if (not source or source.endswith('\n')) else source + '\n'
    result = body + call + '\n'
    call_line = body.count('\n') + 1
    return SourceEdit(
        text=result,
        call_line=call_line,
        summary=added_status(call, call_line),
        base=source,
    )


def apply_component_linear_pattern_to_window(
    window, selection,
) -> 'SourceEdit | Refusal':
    """One write, seam rebuild, then a cache-off verify re-run."""
    if not window_is_assembly(window):
        refused = _refuse(ASSEMBLY_ONLY)
        _show_window_error(window, refused)
        return refused
    (seed_name, direction, spacing_text, count_text,
     direction_2, spacing_2_text, count_2_text) = _unwrap_selection(selection)
    source = current_source(window)
    unit = display_length_unit(source)
    note = validate_component_linear_pattern(
        seed=seed_name, spacing_text=spacing_text, count_text=count_text,
        unit=unit, source=source, direction=direction,
        direction_2=direction_2, spacing_2_text=spacing_2_text,
        count_2_text=count_2_text)
    if note:
        refused = _refuse(note)
        _show_window_error(window, refused)
        return refused
    if not instance_variable_map(source):
        refused = _refuse(NEED_COMPONENT)
        _show_window_error(window, refused)
        return refused
    spacing, error = parse_spacing(spacing_text, unit=unit)
    if error:
        refused = _refuse(error)
        _show_window_error(window, refused)
        return refused
    count, error = parse_count(count_text)
    if error:
        refused = _refuse(error)
        _show_window_error(window, refused)
        return refused
    bound_unit = source_length_unit(source)
    if spacing is not None and not bound_unit:
        refused = _refuse(NEED_UNIT)
        _show_window_error(window, refused)
        return refused
    write_unit = bound_unit or unit
    face = (direction or '').strip() or DIRECTIONS[0]
    face_2 = None
    spacing_2 = None
    count_2 = None
    if second_axis_on(direction_2):
        face_2 = (direction_2 or '').strip()
        spacing_2, error = parse_spacing_2(spacing_2_text, unit=unit)
        if error:
            refused = _refuse(error)
            _show_window_error(window, refused)
            return refused
        count_2, error = parse_count_2(count_2_text)
        if error:
            refused = _refuse(error)
            _show_window_error(window, refused)
            return refused
        if directions_are_parallel(face, face_2):
            refused = _refuse(SECOND_PARALLEL)
            _show_window_error(window, refused)
            return refused
        if int(count) * int(count_2) > MAX_COUNT:
            refused = _refuse(GRID_TOO_MANY)
            _show_window_error(window, refused)
            return refused
    assembly = current_assembly(window)
    edit = plan_component_linear_pattern(
        source, seed_name, face, spacing, count,
        unit=write_unit, assembly=assembly,
        direction_2=face_2, spacing_2=spacing_2, count_2=count_2)
    if isinstance(edit, Refusal):
        _show_window_error(window, edit)
        return edit
    tree = _parse(source)
    host = HOST_FALLBACK if isinstance(tree, Refusal) else (
        _assembly_name(tree) or HOST_FALLBACK)
    variables = {} if isinstance(tree, Refusal) else instance_variables(tree)
    name = next_pattern_name(source, assembly)
    call = emit_pattern_linear_call(
        variables.get(seed_name, seed_name), face, spacing, count, name,
        host=host, unit=write_unit,
        direction_2=face_2, spacing_2=spacing_2, count_2=count_2)
    try:
        pre = preflight_component_linear_pattern(
            assembly, seed_name, face, spacing, count, name,
            unit=write_unit,
            direction_2=face_2, spacing_2=spacing_2, count_2=count_2)
    except Exception as exc:
        refused = _refuse(not_written_message(format_exception(exc)))
        _show_window_error(window, refused)
        return refused
    if pre:
        refused = _refuse(not_written_message(pre))
        _show_window_error(window, refused)
        return refused
    prior_dirty = bool(getattr(window, '_dirty', False))
    wrote = _write_edit(window, source, edit)
    if not wrote:
        refused = _refuse(not_written_message('the editor rejected the write'))
        _show_window_error(window, refused)
        return refused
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
            window, source, edit, prior_dirty,
            unchanged_message(error))
    members = int(count) * int(count_2) if count_2 is not None else int(count)
    if pattern_did_not_build(verified, name, members):
        return _roll_back(
            window, source, edit, prior_dirty,
            verify_failed_message(name, members, call, edit.call_line))
    go = getattr(getattr(window, '_editor', None), 'go_to_line', None)
    if callable(go) and edit.call_line:
        go(edit.call_line)
    _show_window_ok(window, edit.summary)
    return edit


def bind_component_linear_pattern(window):
    """Zero-arg palette trigger. Imports the dialog only when fired."""

    def _run():
        from kenforma.ui.product_clear_dialog_base import (
            dialog_parent, open_clear_dialog,
        )
        from kenforma.ui.product_component_linear_pattern_dialog import (
            ComponentLinearPatternDialog,
        )

        reason = component_linear_pattern_disabled_reason(window)
        dialog = ComponentLinearPatternDialog(
            dialog_parent(window), window=window)
        if window is not None:
            window._component_linear_pattern_dialog = dialog
        open_clear_dialog(window, dialog, disabled_reason=reason)
        return dialog

    return _run


def pattern_member_count(result, name: str) -> int:
    """How many built members ``assembly.pattern(name)`` has, or 0."""
    assembly = getattr(result, 'assembly', None)
    if assembly is None:
        return 0
    try:
        pattern = assembly.pattern(name)
    except (KeyError, TypeError, AttributeError, ValueError):
        return 0
    members = getattr(pattern, 'instances', None)
    if members is None:
        members = getattr(pattern, '_members', ()) or ()
        if isinstance(members, dict):
            return len(members)
    try:
        return len(members)
    except TypeError:
        return 0


def pattern_did_not_build(result, name: str, count: int) -> bool:
    """True when verify must refuse: missing pattern, or too few members."""
    return pattern_member_count(result, name) < int(count)


def _unwrap_selection(selection) -> tuple[str, str, str, str, str, str, str]:
    if not isinstance(selection, (tuple, list)) or not selection:
        return '', '', '', '', '', '', ''
    seed = str(selection[0] or '').strip()
    direction = (
        '' if len(selection) < 2 else str(selection[1] or '').strip())
    spacing = '' if len(selection) < 3 or selection[2] is None else str(
        selection[2])
    count = '' if len(selection) < 4 or selection[3] is None else str(
        selection[3])
    direction_2 = (
        '' if len(selection) < 5 else str(selection[4] or '').strip())
    spacing_2 = '' if len(selection) < 6 or selection[5] is None else str(
        selection[5])
    count_2 = '' if len(selection) < 7 or selection[6] is None else str(
        selection[6])
    return seed, direction, spacing, count, direction_2, spacing_2, count_2


def _file_path_of(window) -> str:
    path = getattr(window, '_file_path', None)
    if path is None:
        return '<unsaved>'
    return str(path)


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


def _verify_edited_source(
    text: str, *, file_path: str = '<unsaved>', use_cache: bool = False,
):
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
        window, source, edit.text,
        prior_dirty=prior_dirty, rebuild=True)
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
    bar = getattr(window, '_statusbar', None)
    show = getattr(bar, 'show_error', None)
    if callable(show):
        show(str(refused))


def _show_window_ok(window, text: str) -> None:
    bar = getattr(window, '_statusbar', None)
    show = getattr(bar, 'show_message', None)
    if callable(show):
        show(text)


__all__ = (
    'ADDED_LINE',
    'ASSEMBLY_ONLY',
    'CHECKPOINT_ENV',
    'COUNT_2_LABEL',
    'COUNT_2_NUMBER',
    'COUNT_LABEL',
    'COUNT_NUMBER',
    'COUNT_TOO_MANY',
    'CTX',
    'DEFAULT_COUNT',
    'DEFAULT_COUNT_2',
    'DIRECTIONS',
    'GRID_TOO_MANY',
    'GROUP',
    'KEY',
    'KEYWORDS',
    'KEY_COMPONENT_LINEAR_PATTERN',
    'MAX_COUNT',
    'NEED_COMPONENT',
    'NEED_UNIT',
    'NO_CACHE_ENV',
    'NOT_WRITTEN',
    'OBJECT_NAME',
    'OK_TOOLTIP',
    'SECOND_DIRECTION_LABEL',
    'SECOND_NONE',
    'SECOND_PARALLEL',
    'SPACING_2_HINT',
    'SPACING_2_NUMBER',
    'SPACING_2_POSITIVE',
    'SPACING_HINT',
    'SPACING_NUMBER',
    'SPACING_POSITIVE',
    'TITLE',
    'UNCHANGED',
    'VERIFY_FAILED',
    'apply_component_linear_pattern_to_window',
    'bind_component_linear_pattern',
    'component_linear_pattern_command_enabled',
    'component_linear_pattern_disabled_reason',
    'current_assembly',
    'direction_rows',
    'directions_are_parallel',
    'display_length_unit',
    'echo_count',
    'echo_count_2',
    'echo_spacing',
    'echo_spacing_2',
    'emit_pattern_linear_call',
    'format_exception',
    'instance_rows',
    'next_pattern_name',
    'not_written_message',
    'parse_count',
    'parse_count_2',
    'parse_spacing',
    'parse_spacing_2',
    'pattern_did_not_build',
    'pattern_member_count',
    'plan_component_linear_pattern',
    'preflight_component_linear_pattern',
    'second_axis_on',
    'second_direction_rows',
    'source_length_unit',
    'strip_zwsp',
    'validate_component_linear_pattern',
    'wrap_note_breaks',
)
