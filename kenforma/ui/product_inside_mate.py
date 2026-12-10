"""
kenforma.ui.product_inside_mate
===============================
Ctrl+K Inside Mate… — source adapter. No Qt.

Always appends ``asm.mate_hinge(...)`` after the last top-level
statement (end of the script). Preview never mutates the live
assembly; preflight is ``copy.deepcopy``. After the write, a verify
re-run of the edited source must settle the named hinge.
"""

from __future__ import annotations

import copy
import math
import os

from kenforma.ui._inside_facing import NOT_FACING, faces_facing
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


KEY = 'inside_mate'
KEY_INSIDE_MATE = KEY
TITLE = 'Inside Mate…'
KEYWORDS = (
    'inside mate', 'inside', 'hinge', 'mate hinge',
)
GROUP = 'Assembly'
CTX = 'assembly'
CHECKPOINT_ENV = 'KENFORMA_FEATURE_CHECKPOINTS'
NO_CACHE_ENV = 'KENFORMA_NO_CACHE'
OK_TOOLTIP = 'Add the inside mate and re-solve.'
OBJECT_NAME = 'insideMateDialog'
HOST_FALLBACK = 'asm'
CANONICAL_FACES = ('+X', '-X', '+Y', '-Y', '+Z', '-Z')
LENGTH_UNITS = ('inch', 'in', 'mm', 'cm', 'm')
RESIDUAL_LIMIT = 1e-6

ASSEMBLY_ONLY = (
    'Inside Mate works on an assembly. Open an assembly document first.'
)
NEED_TWO_PARTS = (
    'Inside Mate needs two components that each have their own '
    'variable in the script. Insert a second part with name= and its '
    'own variable, then reopen Inside Mate…'
)
SAME_PART = (
    'Pick two different components. Choose another Moving component.'
)
CLEARANCE_NUMBER = (
    'Clearance must be a number of {unit}. Type 2 for 2 {unit} inside, '
    'or leave it empty for a flush nest.'
)
CLEARANCE_NEGATIVE = (
    'Clearance must be 0 or more. Type a depth such as 2, or leave it '
    'empty for a flush nest.'
)
NEED_UNIT = (
    'This script imports no length unit to write the clearance in. '
    'Add mm to its from kenforma.units import line, then reopen '
    'Inside Mate…'
)
NOT_SETTLED = (
    'The assembly did not settle with {line!r} at line {lineno}. The '
    'edit was rolled back. Choose faces that face each other, such as '
    '+Z on the Fixed component and -Z on the Moving one.'
)
UNCHANGED = (
    'The mate was not added: {error}. The edit was rolled back. '
    'Close this dialog, then reopen Inside Mate…'
)
NOT_WRITTEN = (
    'The mate was not added: {error}. Nothing was written. '
    'Close this dialog, then reopen Inside Mate…'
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
    """Unit shown on the Clearance label; ``mm`` when the file binds none."""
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


def face_rows(_so_far=()) -> tuple[tuple[str, str], ...]:
    return tuple((face, face) for face in CANONICAL_FACES)


def inside_mate_disabled_reason(window) -> str:
    if not window_is_assembly(window):
        return ASSEMBLY_ONLY
    if len(instance_variable_map(current_source(window))) < 2:
        return NEED_TWO_PARTS
    return ''


def inside_mate_command_enabled(window) -> bool:
    return not inside_mate_disabled_reason(window)


def echo_clearance(text) -> str:
    """Strip-only echo of typed Clearance text."""
    return ('' if text is None else str(text)).strip()


def _clearance_refusal(value: float) -> str:
    return CLEARANCE_NEGATIVE if value < 0 else ''


def parse_clearance(text, *, unit: str = 'mm') -> tuple[float | None, str]:
    """Finite non-negative number, decimal-comma hint, or the field's refusal.

    Empty (after strip) is ``(None, '')`` — the two-arg flush call.
    Typed numbers go through ``normalize_numeric_text`` then ``float``
    and a finite check. Raw ``float()`` is not used: ``'1_0'`` must
    refuse. A number-plus-unit suffix still refuses; ``unit`` only
    names the field in the copy.
    """
    original = '' if text is None else str(text)
    unit_name = (unit or 'mm').strip() or 'mm'
    raw = normalize_numeric_text(text)
    if not raw:
        return None, ''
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
            refusal=_clearance_refusal)
        if suffix is None:
            suffix = other_unit_hint(
                original, 'Clearance', unit_name, refusal=_clearance_refusal)
        if suffix is not None:
            return None, suffix
        return None, CLEARANCE_NUMBER.format(unit=unit_name)
    if value < 0:
        return None, CLEARANCE_NEGATIVE
    if value == 0.0:
        value = 0.0
    return value, ''


def next_inside_name(source: str) -> str:
    existing = set(existing_mate_names(source or ''))
    if 'inside' not in existing:
        return 'inside'
    n = 2
    while f'inside_{n}' in existing:
        n += 1
    return f'inside_{n}'


def emit_inside_mate_call(
    inst_a: str, face_a: str, inst_b: str, face_b: str, name: str,
    *, host: str = HOST_FALLBACK, clearance=None, unit: str = 'mm',
) -> str:
    call = (
        f'{host}.mate_hinge({inst_a}.face({face_a!r}), '
        f'{inst_b}.face({face_b!r}), name={name!r}'
    )
    if clearance is not None:
        call += f', clearance={repr(float(clearance))} * {unit}'
    return call + ')'


def added_status(call: str, lineno: int) -> str:
    return ADDED_LINE.format(call=call, lineno=lineno)


def not_settled_message(call: str, lineno: int) -> str:
    return NOT_SETTLED.format(line=call, lineno=lineno)


def unchanged_message(error: str) -> str:
    text = (error or '').strip() or 'rebuild failed'
    return UNCHANGED.format(error=text)


def not_written_message(error: str) -> str:
    text = (error or '').strip() or 'rebuild failed'
    return NOT_WRITTEN.format(error=text)


def strip_zwsp(text: str) -> str:
    """Copyable note / tooltip / ``_error`` must not contain U+200B."""
    return (text or '').replace(_ZWSP, '')


def wrap_note_breaks(text: str) -> str:
    """ZWSP so a quoted ``mate_hinge`` call or a long instance name can wrap."""
    clean = strip_zwsp(text)
    if 'mate_hinge(' in clean:
        return (
            clean.replace(', ', ',' + _ZWSP + ' ')
                 .replace('(', '(' + _ZWSP)
                 .replace('.', '.' + _ZWSP)
        )
    return _wrap_long_identifiers(clean)


def _ident_char(ch: str) -> bool:
    return bool(ch) and (ch.isalnum() or ch == '_')


def _wrap_long_identifiers(text: str, *, min_len: int = 16) -> str:
    """ZWSP inside identifier tokens of at least *min_len* characters.

    Short names such as ``box_a`` stay intact so live-dialog pins that
    compare ``_note.text()`` to ``NOT_FACING.format(...)`` keep working.
    A 40-character instance name wraps after ``_`` and every eight
    letters so the note fits the dialog minimum width.
    """
    if not text:
        return text
    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch.isalpha() or ch == '_':
            j = i + 1
            while j < n and _ident_char(text[j]):
                j += 1
            token = text[i:j]
            if len(token) >= min_len:
                run = 0
                for k, tok_ch in enumerate(token):
                    out.append(tok_ch)
                    nxt = token[k + 1] if k + 1 < len(token) else ''
                    prev = token[k - 1] if k else ''
                    if tok_ch == '_' and _ident_char(prev) and _ident_char(nxt):
                        out.append(_ZWSP)
                        run = 0
                    elif tok_ch.isalnum():
                        run += 1
                        if run >= 8 and nxt.isalnum():
                            out.append(_ZWSP)
                            run = 0
            else:
                out.append(token)
            i = j
            continue
        out.append(ch)
        i += 1
    return ''.join(out)


def format_exception(exc: BaseException) -> str:
    return f'{type(exc).__name__}: {exc}'


def validate_inside_mate(
    *,
    inst_a: str,
    inst_b: str,
    clearance_text: str = '',
    unit: str = 'mm',
    source: str = '',
    face_a: str | None = None,
    face_b: str | None = None,
    assembly=None,
) -> str:
    """Live-dialog / Qt-free refusal, or ``''`` when OK may write."""
    if (inst_a or '').strip() and (inst_a or '').strip() == (inst_b or '').strip():
        return SAME_PART
    facing = _not_facing_note(
        assembly, inst_a, face_a, inst_b, face_b)
    if facing:
        return facing
    _value, error = parse_clearance(clearance_text, unit=unit or 'mm')
    if error:
        return error
    if _value is not None and not source_length_unit(source):
        return NEED_UNIT
    return ''


def _not_facing_note(assembly, inst_a, face_a, inst_b, face_b) -> str:
    """``NOT_FACING`` when both instances resolve and the faces do not face.

    Unknown instance or face is left to the shipped path, not this
    sentence. Needs no deepcopy: ``normal_world`` is a read of the
    last run's assembly.
    """
    if assembly is None:
        return ''
    try:
        inst_obj_a = assembly.get_instance(inst_a)
        inst_obj_b = assembly.get_instance(inst_b)
    except Exception:
        return ''
    try:
        na = inst_obj_a.face(face_a).normal_world
        nb = inst_obj_b.face(face_b).normal_world
    except Exception:
        return ''
    if faces_facing(na, nb):
        return ''
    return NOT_FACING.format(
        face_a=face_a, inst_a=inst_a, face_b=face_b, inst_b=inst_b)


def _clearance_quantity(value: float, unit: str):
    from kenforma.units import cm, inch, meter, mm

    mapping = {'mm': mm, 'inch': inch, 'in': inch, 'cm': cm, 'm': meter}
    qty = mapping.get(unit)
    if qty is None:
        return None
    return value * qty


def preflight_inside_mate(
    assembly, inst_a: str, face_a: str, inst_b: str, face_b: str,
    name: str, *, clearance=None, unit: str = 'mm',
) -> str:
    """Empty when deepcopy + ``mate_hinge`` + ``solve_assembly`` runs.

    Pure Python on a copy. Must not import ``kenforma.export``.
    """
    if assembly is None:
        return 'the assembly is missing'
    try:
        clone = copy.deepcopy(assembly)
        a = clone.get_instance(inst_a)
        b = clone.get_instance(inst_b)
        fa = a.face(face_a)
        fb = b.face(face_b)
        if not faces_facing(fa.normal_world, fb.normal_world):
            return NOT_FACING.format(
                face_a=face_a, inst_a=inst_a, face_b=face_b, inst_b=inst_b)
        kwargs = {'name': name}
        if clearance is not None:
            qty = _clearance_quantity(float(clearance), unit)
            if qty is None:
                return NEED_UNIT
            kwargs['clearance'] = qty
        clone.mate_hinge(fa, fb, **kwargs)
        from kenforma.assembly.solver import solve_assembly
        solve_assembly(clone)
    except Exception as exc:
        return format_exception(exc)
    return ''


def plan_inside_mate(
    source: str, inst_a: str, face_a: str, inst_b: str, face_b: str,
    *, clearance=None, unit: str = '',
) -> 'SourceEdit | Refusal':
    """Append ``host.mate_hinge`` after the last top-level statement."""
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    variables = instance_variables(tree)
    var_a = variables.get(inst_a)
    var_b = variables.get(inst_b)
    if not var_a or not var_b:
        return _refuse(NEED_TWO_PARTS)
    host = _assembly_name(tree) or HOST_FALLBACK
    name = next_inside_name(source)
    length_unit = unit or source_length_unit(source) or 'mm'
    call = emit_inside_mate_call(
        var_a, face_a, var_b, face_b, name,
        host=host, clearance=clearance, unit=length_unit)
    body = source if (not source or source.endswith('\n')) else source + '\n'
    result = body + call + '\n'
    call_line = body.count('\n') + 1
    return SourceEdit(
        text=result,
        call_line=call_line,
        summary=added_status(call, call_line),
        base=source,
    )


def apply_inside_mate_to_window(
    window, selection,
) -> 'SourceEdit | Refusal':
    """One write, seam rebuild, then a cache-off verify re-run."""
    if not window_is_assembly(window):
        refused = _refuse(ASSEMBLY_ONLY)
        _show_window_error(window, refused)
        return refused
    inst_a, face_a, inst_b, face_b, clearance_text = _unwrap_selection(selection)
    source = current_source(window)
    unit = display_length_unit(source)
    note = validate_inside_mate(
        inst_a=inst_a, inst_b=inst_b,
        face_a=face_a, face_b=face_b,
        assembly=current_assembly(window),
        clearance_text=clearance_text, unit=unit, source=source)
    if note:
        refused = _refuse(note)
        _show_window_error(window, refused)
        return refused
    if len(instance_variable_map(source)) < 2:
        refused = _refuse(NEED_TWO_PARTS)
        _show_window_error(window, refused)
        return refused
    clearance, error = parse_clearance(clearance_text, unit=unit)
    if error:
        refused = _refuse(error)
        _show_window_error(window, refused)
        return refused
    bound_unit = source_length_unit(source)
    if clearance is not None and not bound_unit:
        refused = _refuse(NEED_UNIT)
        _show_window_error(window, refused)
        return refused
    write_unit = bound_unit or unit
    edit = plan_inside_mate(
        source, inst_a, face_a, inst_b, face_b,
        clearance=clearance, unit=write_unit)
    if isinstance(edit, Refusal):
        _show_window_error(window, edit)
        return edit
    tree = _parse(source)
    host = HOST_FALLBACK if isinstance(tree, Refusal) else (
        _assembly_name(tree) or HOST_FALLBACK)
    variables = {} if isinstance(tree, Refusal) else instance_variables(tree)
    call = emit_inside_mate_call(
        variables.get(inst_a, inst_a), face_a,
        variables.get(inst_b, inst_b), face_b,
        next_inside_name(source),
        host=host, clearance=clearance, unit=write_unit)
    name = next_inside_name(source)
    assembly = current_assembly(window)
    try:
        pre = preflight_inside_mate(
            assembly, inst_a, face_a, inst_b, face_b, name,
            clearance=clearance, unit=write_unit)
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
    if inside_did_not_settle(verified, name):
        return _roll_back(
            window, source, edit, prior_dirty,
            not_settled_message(call, edit.call_line))
    go = getattr(getattr(window, '_editor', None), 'go_to_line', None)
    if callable(go) and edit.call_line:
        go(edit.call_line)
    _show_window_ok(window, edit.summary)
    return edit


def bind_inside_mate(window):
    """Zero-arg palette trigger. Imports the dialog only when fired."""

    def _run():
        from kenforma.ui.product_clear_dialog_base import (
            dialog_parent, open_clear_dialog,
        )
        from kenforma.ui.product_inside_mate_dialog import InsideMateDialog

        reason = inside_mate_disabled_reason(window)
        dialog = InsideMateDialog(
            dialog_parent(window), window=window)
        if window is not None:
            window._inside_mate_dialog = dialog
        open_clear_dialog(window, dialog, disabled_reason=reason)
        return dialog

    return _run


def inside_residual(result, name: str):
    """Named hinge residual on a verify ``RunResult``, or ``None``."""
    solve = getattr(result, 'assembly_solve_result', None)
    if solve is None:
        assembly = getattr(result, 'assembly', None)
        solve = getattr(assembly, '_last_solve', None)
    residuals = getattr(solve, 'residuals', None) or {}
    if name not in residuals:
        return None
    try:
        return float(residuals[name])
    except (TypeError, ValueError):
        return None


def inside_did_not_settle(result, name: str) -> bool:
    """True when verify must refuse: not converged, or residual too large."""
    solve = getattr(result, 'assembly_solve_result', None)
    if solve is None:
        assembly = getattr(result, 'assembly', None)
        solve = getattr(assembly, '_last_solve', None)
    if solve is None or not getattr(solve, 'converged', False):
        return True
    residual = inside_residual(result, name)
    if residual is None:
        return True
    return residual > RESIDUAL_LIMIT


def _unwrap_selection(selection) -> tuple[str, str, str, str, str]:
    if isinstance(selection, (tuple, list)) and len(selection) >= 4:
        inst_a = str(selection[0] or '').strip()
        face_a = str(selection[1] or '').strip()
        inst_b = str(selection[2] or '').strip()
        face_b = str(selection[3] or '').strip()
        text = '' if len(selection) < 5 else selection[4]
        return inst_a, face_a, inst_b, face_b, '' if text is None else str(text)
    return '', '', '', '', ''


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
    'CANONICAL_FACES',
    'CHECKPOINT_ENV',
    'CLEARANCE_NEGATIVE',
    'CLEARANCE_NUMBER',
    'CTX',
    'GROUP',
    'KEY',
    'KEYWORDS',
    'KEY_INSIDE_MATE',
    'NEED_TWO_PARTS',
    'NEED_UNIT',
    'NO_CACHE_ENV',
    'NOT_SETTLED',
    'NOT_WRITTEN',
    'OBJECT_NAME',
    'OK_TOOLTIP',
    'SAME_PART',
    'TITLE',
    'UNCHANGED',
    'apply_inside_mate_to_window',
    'bind_inside_mate',
    'current_assembly',
    'display_length_unit',
    'echo_clearance',
    'emit_inside_mate_call',
    'face_rows',
    'format_exception',
    'inside_did_not_settle',
    'inside_mate_command_enabled',
    'inside_mate_disabled_reason',
    'inside_residual',
    'instance_rows',
    'next_inside_name',
    'not_written_message',
    'parse_clearance',
    'plan_inside_mate',
    'preflight_inside_mate',
    'strip_zwsp',
    'wrap_note_breaks',
    'source_length_unit',
    'validate_inside_mate',
)
