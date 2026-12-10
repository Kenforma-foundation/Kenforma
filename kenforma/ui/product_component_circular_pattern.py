"""
kenforma.ui.product_component_circular_pattern
==============================================
Ctrl+K Component Circular Pattern… — source adapter. No Qt.

Always appends ``asm.pattern_circular(...)`` after the last top-level
statement (end of the script). Preview never mutates the live
assembly; preflight is ``copy.deepcopy``. After the write, a verify
re-run of the edited source must build ``count - len(skip)`` members.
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
from kenforma.ui.mate_emit import _assembly_name, instance_variables
from kenforma.ui.picking import Refusal
from kenforma.ui.product_extrude_conditions import (
    current_source,
    window_is_assembly,
)
from kenforma.ui.product_inside_mate import instance_variable_map
from kenforma.ui.rebuild_after_edit import (
    ROLLBACK_EDIT_KEPT,
    run_after_edit,
    show_kept_edit,
    try_roll_back_edit,
)
from kenforma.ui.sketch_emit import SourceEdit, _parse
from kenforma.ui.source_undo import apply_replace_spans


KEY = 'component_circular_pattern'
TITLE = 'Component Circular Pattern…'
KEYWORDS = (
    'circular pattern', 'component pattern', 'polar pattern',
    'pattern', 'ring of components',
)
GROUP = 'Assembly'
CTX = 'assembly'
CHECKPOINT_ENV = 'KENFORMA_FEATURE_CHECKPOINTS'
NO_CACHE_ENV = 'KENFORMA_NO_CACHE'
OK_TOOLTIP = 'Add the component circular pattern and re-solve.'
OBJECT_NAME = 'componentCircularPatternDialog'
HOST_FALLBACK = 'asm'
AXES = ('X', 'Y', 'Z')
DEFAULT_AXIS = 'Z'
DEFAULT_COUNT = 4
MAX_COUNT = 100
PATTERN_PREFIX = 'Pattern'

ASSEMBLY_ONLY = (
    'Component Circular Pattern works on an assembly. Open an assembly '
    'document first.'
)
NEED_COMPONENT = (
    'This assembly has no components with their own variable. Insert a '
    'part with name= and its own variable in the script, then reopen '
    'Component Circular Pattern…'
)
ANGLE_NUMBER = (
    'Angle must be a number of degrees. Type 360 for a full circle, or '
    'leave it empty.'
)
ANGLE_RANGE = (
    'Angle must be more than 0 and at most 360. Type 180 for a half '
    'circle, or leave it empty.'
)
NEED_DEGREE = (
    'This script imports no degree to write the angle in. Add degree to '
    'its from kenforma.units import line, then reopen Component '
    'Circular Pattern…'
)
COUNT_LABEL = 'Count (incl. seed)'
COUNT_NUMBER = (
    'Count must be a whole number of 2 or more, counting the original. '
    'Type 3 for two copies.'
)
ANGLE_HINT = 'Total sweep. Empty or 360 = a full circle.'
COUNT_TOO_MANY = (
    'Count must be 100 or fewer from this dialog. Type a smaller count, '
    'or write the pattern call in the editor for more.'
)
VERIFY_FAILED = (
    'Pattern {name!r} did not build {count} components after {line!r} '
    'at line {lineno}. The edit was rolled back. Close this dialog, '
    'check the seed component in the editor, then reopen Component '
    'Circular Pattern…'
)
NOT_WRITTEN = (
    'The pattern was not added: {error}. Nothing was written. Close '
    'this dialog, then reopen Component Circular Pattern…'
)
UNCHANGED = (
    'The pattern was not added: {error}. The edit was rolled back. '
    'Close this dialog, then reopen Component Circular Pattern…'
)
ADDED_LINE = 'Added {call} at line {lineno}.'
AXIS_TOOLTIP = (
    'Rotates copies about this direction through the assembly origin.'
)
SKIP_LABEL = 'Skip (1 = first copy)'
SKIP_HINT = 'e.g. 1, 3'
SKIP_TOOLTIP = (
    'Copies to leave out, numbered from 1 around the axis. Copy 0 is '
    'the seed.'
)
SKIP_READY = (
    '1 is the first copy, not the seed. Leave empty to keep every copy.'
)
READY_HINT = f'{SKIP_READY} {ANGLE_HINT}'
SKIP_NUMBER = (
    'Skip must list copy numbers, such as 1, 3. Leave it empty to keep '
    'every copy.'
)
SKIP_RANGE = (
    'Skip numbers must be from 1 to {last}; copy 0 is the seed. Type '
    'numbers in that range, or leave it empty.'
)
SKIP_ALL = (
    'Skip leaves only the seed. Type fewer numbers, or leave it empty.'
)
_ZWSP = '\u200b'


def current_assembly(window):
    """Live assembly on ``window._mate_result``, or ``None``."""
    return getattr(getattr(window, '_mate_result', None), 'assembly', None)


def source_has_degree(source: str) -> bool:
    """True when the file binds ``degree`` at module scope."""
    tree = _parse(source or '')
    if isinstance(tree, Refusal):
        return False
    for node in tree.body:
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if (alias.asname or alias.name) == 'degree':
                    return True
        elif isinstance(node, ast.Import):
            for alias in node.names:
                bound = alias.asname or alias.name.split('.')[-1]
                if bound == 'degree':
                    return True
    return False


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


def axis_rows(_so_far=()) -> tuple[tuple[str, str], ...]:
    return tuple((axis, axis) for axis in AXES)


def component_circular_pattern_disabled_reason(window) -> str:
    if not window_is_assembly(window):
        return ASSEMBLY_ONLY
    if not instance_variable_map(current_source(window)):
        return NEED_COMPONENT
    return ''


def component_circular_pattern_command_enabled(window) -> bool:
    return not component_circular_pattern_disabled_reason(window)


def echo_count(text) -> str:
    """Strip-only echo of typed Count text."""
    return ('' if text is None else str(text)).strip()


def echo_angle(text) -> str:
    """Strip-only echo of typed Angle text."""
    return ('' if text is None else str(text)).strip()


def echo_skip(text) -> str:
    """Strip-only echo of typed Skip text."""
    return ('' if text is None else str(text)).strip()


def parse_skip(text, count) -> tuple[tuple[int, ...] | None, str]:
    """Copy indices 1..count-1, empty for every copy, or the field's refusal.

    Tokens split on commas and/or whitespace. Each token is folded
    through ``normalize_numeric_text`` then ``float`` and a finite
    whole-number check. Raw ``int()`` is not used on the typed text:
    ``'1_0'`` must refuse. The decimal-comma hint does not apply —
    ``'2,5'`` is copies 2 and 5. Duplicates collapse; the result is
    sorted. Skipping every copy except the seed is ``SKIP_ALL``.
    """
    original = '' if text is None else str(text)
    stripped = original.strip()
    if not stripped:
        return (), ''
    tokens = stripped.replace(',', ' ').split()
    if not tokens:
        return None, SKIP_NUMBER
    values: list[int] = []
    for token in tokens:
        raw = normalize_numeric_text(token)
        if not raw:
            return None, SKIP_NUMBER
        value = None
        try:
            parsed = float(raw)
        except (TypeError, ValueError):
            parsed = None
        if (parsed is not None and math.isfinite(parsed)
                and parsed == int(parsed)):
            value = int(parsed)
        if value is None:
            return None, SKIP_NUMBER
        values.append(value)
    last = int(count) - 1
    for value in values:
        if value < 1 or value > last:
            return None, SKIP_RANGE.format(last=last)
    unique = tuple(sorted(set(values)))
    if len(unique) == int(count) - 1:
        return None, SKIP_ALL
    return unique, ''


def expected_member_count(count: int, skip=()) -> int:
    """Built members after a circular pattern: seed plus unskipped copies."""
    return int(count) - len(tuple(skip or ()))


def parse_count(text) -> tuple[int | None, str]:
    """Whole number of 2..100, decimal-comma hint, or the field's refusal.

    Typed numbers go through ``normalize_numeric_text`` then ``float``
    and a finite whole-number check. Raw ``float()`` / ``int()`` is not
    used on the typed text: ``'1_0'`` must refuse.
    """
    original = '' if text is None else str(text)
    raw = normalize_numeric_text(text)
    if not raw:
        return None, COUNT_NUMBER
    hint = decimal_comma_hint(original)
    if hint is not None:
        return None, hint
    value = None
    try:
        parsed = float(raw)
    except (TypeError, ValueError):
        parsed = None
    if parsed is not None and math.isfinite(parsed) and parsed == int(parsed):
        value = int(parsed)
    if value is None:
        return None, COUNT_NUMBER
    if value < 2:
        return None, COUNT_NUMBER
    if value > MAX_COUNT:
        return None, COUNT_TOO_MANY
    return value, ''


def _angle_refusal(value: float) -> str:
    return ANGLE_RANGE if value <= 0 or value > 360 else ''


def parse_angle(text) -> tuple[float | None, str]:
    """Finite degrees in (0, 360], empty for a full circle, or a refusal.

    Typed numbers go through ``normalize_numeric_text`` then ``float``
    and a finite check. Raw ``float()`` is not used: ``'1_0'`` must
    refuse. A number-plus-unit suffix still refuses; the hint names
    the unit ``°``, as the sketch Polar Angle does (UXC r830_). Empty (after strip) is ``(None, '')`` — no
    ``angle=`` kwarg.
    """
    original = '' if text is None else str(text)
    raw = normalize_numeric_text(text)
    if not raw:
        return None, ''
    hint = decimal_comma_hint(original)
    if hint is not None:
        return None, hint
    suffix = unit_suffix_hint(
        original, '°', same_unit_only=True, refusal=_angle_refusal)
    if suffix is None:
        suffix = other_unit_hint(
            original, 'Angle', 'degree', refusal=_angle_refusal)
    if suffix is not None:
        return None, suffix
    value = None
    try:
        parsed = float(raw)
    except (TypeError, ValueError):
        parsed = None
    if parsed is not None and math.isfinite(parsed):
        value = parsed
    if value is None:
        return None, ANGLE_NUMBER
    if value <= 0 or value > 360:
        return None, ANGLE_RANGE
    return value, ''


def existing_pattern_names(source: str, assembly=None) -> set[str]:
    """Pattern names already used in the source or on the last-run assembly."""
    names: set[str] = set()
    tree = _parse(source or '')
    if not isinstance(tree, Refusal):
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if not (isinstance(func, ast.Attribute)
                    and func.attr in ('pattern_circular', 'pattern_linear')):
                continue
            for kw in node.keywords:
                if (kw.arg == 'name'
                        and isinstance(kw.value, ast.Constant)
                        and isinstance(kw.value.value, str)):
                    names.add(kw.value.value)
    if assembly is not None:
        patterns = getattr(assembly, '_patterns', None) or {}
        names.update(patterns)
        for inst in getattr(assembly, 'instances', ()) or ():
            inst_name = str(getattr(inst, 'name', '') or '')
            if '.instance_' in inst_name:
                names.add(inst_name.split('.', 1)[0])
            elif inst_name.startswith(PATTERN_PREFIX):
                names.add(inst_name)
    return names


def _instance_name_taken(assembly, name: str) -> bool:
    if assembly is None:
        return False
    prefix = name + '.'
    for inst in getattr(assembly, 'instances', ()) or ():
        inst_name = str(getattr(inst, 'name', '') or '')
        if inst_name == name or inst_name.startswith(prefix):
            return True
    return False


def next_pattern_name(source: str, assembly=None) -> str:
    taken = existing_pattern_names(source or '', assembly)
    n = 1
    while True:
        name = f'{PATTERN_PREFIX}{n}'
        if name not in taken and not _instance_name_taken(assembly, name):
            return name
        n += 1


def emit_pattern_circular_call(
    seed_var: str, axis: str, count: int, name: str,
    *, host: str = HOST_FALLBACK, angle=None, skip=(),
) -> str:
    call = (
        f'{host}.pattern_circular({seed_var}, axis={axis!r}, '
        f'count={int(count)}'
    )
    if angle is not None:
        call += f', angle={repr(float(angle))} * degree'
    if skip:
        call += f', skip={list(skip)!r}'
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
    """ZWSP after ``asm.pattern_circular``, never inside ``180.0``."""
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
    """ZWSP in a quoted ``pattern_circular`` call so it can wrap at min width.

    Insert a break after a dot only when it follows an identifier
    character and is followed by an identifier start, never between
    digits of a decimal.
    """
    clean = strip_zwsp(text)
    if 'pattern_circular(' not in clean:
        return clean
    marked = (
        clean.replace(', ', ',' + _ZWSP + ' ')
             .replace('(', '(' + _ZWSP)
    )
    return _zwsp_attr_dots(marked)


def format_exception(exc: BaseException) -> str:
    return f'{type(exc).__name__}: {exc}'


def validate_component_circular_pattern(
    *,
    seed: str = '',
    count_text: str = '',
    angle_text: str = '',
    skip_text: str = '',
    source: str = '',
) -> str:
    """Live-dialog / Qt-free refusal, or ``''`` when OK may write."""
    _count, error = parse_count(count_text)
    if error:
        return error
    _angle, error = parse_angle(angle_text)
    if error:
        return error
    if _angle is not None and not source_has_degree(source):
        return NEED_DEGREE
    _skip, error = parse_skip(skip_text, _count)
    if error:
        return error
    if seed is not None and not str(seed).strip():
        return NEED_COMPONENT
    return ''


def _angle_quantity(value: float):
    from kenforma.units import degree
    return float(value) * degree


def preflight_component_circular_pattern(
    assembly, instance_name: str, axis: str, count: int, name: str,
    *, angle=None, skip=(),
) -> str:
    """Empty when deepcopy + ``pattern_circular`` adds the unskipped copies.

    Pure Python on a copy. Must not import ``kenforma.export``.
    Expected members are ``count - len(skip)`` (seed plus copies).
    """
    if assembly is None:
        return 'the assembly is missing'
    skip = tuple(skip or ())
    expected = expected_member_count(count, skip)
    try:
        clone = copy.deepcopy(assembly)
        seed = clone.get_instance(instance_name)
        kwargs = {'axis': axis, 'count': int(count), 'name': name}
        if angle is not None:
            kwargs['angle'] = _angle_quantity(angle)
        if skip:
            kwargs['skip'] = list(skip)
        before = len(tuple(clone.instances))
        clone.pattern_circular(seed, **kwargs)
        added = len(tuple(clone.instances)) - before
        if added != expected - 1:
            return (
                f'pattern {name!r} added {added} copies, '
                f'expected {expected - 1}'
            )
        pattern = clone.pattern(name)
        built = len(tuple(pattern.instances))
        if built != expected:
            return (
                f'pattern {name!r} built {built} members, expected {expected}'
            )
    except Exception as exc:
        return format_exception(exc)
    return ''


def plan_component_circular_pattern(
    source: str, instance_name: str, axis: str, count: int,
    *, angle=None, skip=(), assembly=None,
) -> 'SourceEdit | Refusal':
    """Append ``host.pattern_circular`` after the last top-level statement."""
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    variables = instance_variables(tree)
    seed_var = variables.get(instance_name)
    if not seed_var:
        return _refuse(NEED_COMPONENT)
    host = _assembly_name(tree) or HOST_FALLBACK
    name = next_pattern_name(source, assembly)
    call = emit_pattern_circular_call(
        seed_var, axis, count, name, host=host, angle=angle, skip=skip)
    body = source if (not source or source.endswith('\n')) else source + '\n'
    result = body + call + '\n'
    call_line = body.count('\n') + 1
    return SourceEdit(
        text=result,
        call_line=call_line,
        summary=added_status(call, call_line),
        base=source,
    )


def apply_component_circular_pattern_to_window(
    window, selection,
) -> 'SourceEdit | Refusal':
    """One write, seam rebuild, then a cache-off verify re-run."""
    if not window_is_assembly(window):
        refused = _refuse(ASSEMBLY_ONLY)
        _show_window_error(window, refused)
        return refused
    seed, axis, count_text, angle_text, skip_text = _unwrap_selection(
        selection)
    source = current_source(window)
    note = validate_component_circular_pattern(
        seed=seed, count_text=count_text, angle_text=angle_text,
        skip_text=skip_text, source=source)
    if note:
        refused = _refuse(note)
        _show_window_error(window, refused)
        return refused
    if not instance_variable_map(source):
        refused = _refuse(NEED_COMPONENT)
        _show_window_error(window, refused)
        return refused
    count, error = parse_count(count_text)
    if error or count is None:
        refused = _refuse(error or COUNT_NUMBER)
        _show_window_error(window, refused)
        return refused
    angle, error = parse_angle(angle_text)
    if error:
        refused = _refuse(error)
        _show_window_error(window, refused)
        return refused
    if angle is not None and not source_has_degree(source):
        refused = _refuse(NEED_DEGREE)
        _show_window_error(window, refused)
        return refused
    skip, error = parse_skip(skip_text, count)
    if error:
        refused = _refuse(error)
        _show_window_error(window, refused)
        return refused
    skip = tuple(skip or ())
    axis = (axis or DEFAULT_AXIS).strip() or DEFAULT_AXIS
    assembly = current_assembly(window)
    edit = plan_component_circular_pattern(
        source, seed, axis, count, angle=angle, skip=skip,
        assembly=assembly)
    if isinstance(edit, Refusal):
        _show_window_error(window, edit)
        return edit
    tree = _parse(source)
    host = HOST_FALLBACK if isinstance(tree, Refusal) else (
        _assembly_name(tree) or HOST_FALLBACK)
    variables = {} if isinstance(tree, Refusal) else instance_variables(tree)
    name = next_pattern_name(source, assembly)
    call = emit_pattern_circular_call(
        variables.get(seed, seed), axis, count, name,
        host=host, angle=angle, skip=skip)
    try:
        pre = preflight_component_circular_pattern(
            assembly, seed, axis, count, name, angle=angle, skip=skip)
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
    if pattern_did_not_build(verified, name, count, skip=skip):
        return _roll_back(
            window, source, edit, prior_dirty,
            verify_failed_message(
                name, expected_member_count(count, skip), call,
                edit.call_line))
    go = getattr(getattr(window, '_editor', None), 'go_to_line', None)
    if callable(go) and edit.call_line:
        go(edit.call_line)
    _show_window_ok(window, edit.summary)
    return edit


def bind_component_circular_pattern(window):
    """Zero-arg palette trigger. Imports the dialog only when fired."""

    def _run():
        from kenforma.ui.product_clear_dialog_base import (
            dialog_parent, open_clear_dialog,
        )
        from kenforma.ui.product_component_circular_pattern_dialog import (
            ComponentCircularPatternDialog,
        )

        reason = component_circular_pattern_disabled_reason(window)
        dialog = ComponentCircularPatternDialog(
            dialog_parent(window), window=window)
        if window is not None:
            window._component_circular_pattern_dialog = dialog
        open_clear_dialog(window, dialog, disabled_reason=reason)
        return dialog

    return _run


def pattern_did_not_build(result, name: str, count: int, skip=()) -> bool:
    """True when verify must refuse: missing pattern or wrong member count."""
    assembly = getattr(result, 'assembly', None)
    if assembly is None:
        return True
    try:
        pattern = assembly.pattern(name)
    except Exception:
        return True
    members = tuple(getattr(pattern, 'instances', ()) or ())
    return len(members) != expected_member_count(count, skip)


def _unwrap_selection(selection) -> tuple[str, str, str, str, str]:
    if isinstance(selection, (tuple, list)) and len(selection) >= 5:
        seed = str(selection[0] or '').strip()
        axis = str(selection[1] or '').strip()
        count_text = '' if selection[2] is None else str(selection[2])
        angle_text = '' if selection[3] is None else str(selection[3])
        skip_text = '' if selection[4] is None else str(selection[4])
        return seed, axis, count_text, angle_text, skip_text
    if isinstance(selection, (tuple, list)) and len(selection) >= 4:
        seed = str(selection[0] or '').strip()
        axis = str(selection[1] or '').strip()
        count_text = '' if selection[2] is None else str(selection[2])
        angle_text = '' if selection[3] is None else str(selection[3])
        return seed, axis, count_text, angle_text, ''
    if isinstance(selection, (tuple, list)) and len(selection) >= 3:
        seed = str(selection[0] or '').strip()
        axis = str(selection[1] or '').strip()
        count_text = '' if selection[2] is None else str(selection[2])
        return seed, axis, count_text, '', ''
    return '', DEFAULT_AXIS, '', '', ''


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
    'ANGLE_HINT',
    'ANGLE_NUMBER',
    'ANGLE_RANGE',
    'ASSEMBLY_ONLY',
    'AXES',
    'AXIS_TOOLTIP',
    'CHECKPOINT_ENV',
    'COUNT_LABEL',
    'COUNT_NUMBER',
    'COUNT_TOO_MANY',
    'CTX',
    'DEFAULT_AXIS',
    'DEFAULT_COUNT',
    'GROUP',
    'KEY',
    'KEYWORDS',
    'MAX_COUNT',
    'NEED_COMPONENT',
    'NEED_DEGREE',
    'NO_CACHE_ENV',
    'NOT_WRITTEN',
    'OBJECT_NAME',
    'OK_TOOLTIP',
    'READY_HINT',
    'SKIP_ALL',
    'SKIP_HINT',
    'SKIP_LABEL',
    'SKIP_NUMBER',
    'SKIP_RANGE',
    'SKIP_READY',
    'SKIP_TOOLTIP',
    'TITLE',
    'UNCHANGED',
    'VERIFY_FAILED',
    'apply_component_circular_pattern_to_window',
    'axis_rows',
    'bind_component_circular_pattern',
    'component_circular_pattern_command_enabled',
    'component_circular_pattern_disabled_reason',
    'current_assembly',
    'echo_angle',
    'echo_count',
    'echo_skip',
    'emit_pattern_circular_call',
    'expected_member_count',
    'format_exception',
    'instance_rows',
    'next_pattern_name',
    'not_written_message',
    'parse_angle',
    'parse_count',
    'parse_skip',
    'pattern_did_not_build',
    'plan_component_circular_pattern',
    'preflight_component_circular_pattern',
    'source_has_degree',
    'strip_zwsp',
    'validate_component_circular_pattern',
    'wrap_note_breaks',
)
