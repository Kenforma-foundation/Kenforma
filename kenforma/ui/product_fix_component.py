"""
kenforma.ui.product_fix_component
=================================
Ctrl+K Fix Component… — source adapter. No Qt.

Always appends ``asm.mate_fixed(box_b)`` after the last top-level
statement (end of the script). Preview never mutates the live
assembly; preflight is ``copy.deepcopy``. After the write, a verify
re-run of the edited source must record a FIXED mate and settle.
"""

from __future__ import annotations

import copy
import os
from pathlib import Path

from kenforma.ui.hole_emit import replacement_span
from kenforma.ui.mate_emit import _assembly_name, instance_variables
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


KEY = 'fix_component'
KEY_FIX_COMPONENT = KEY
TITLE = 'Fix Component…'
KEYWORDS = (
    'fix component', 'ground component', 'anchor component', 'fixed',
)
GROUP = 'Assembly'
CTX = 'assembly'
CHECKPOINT_ENV = 'KENFORMA_FEATURE_CHECKPOINTS'
NO_CACHE_ENV = 'KENFORMA_NO_CACHE'
OK_TOOLTIP = 'Fix the selected component and re-solve.'
OBJECT_NAME = 'fixComponentDialog'
HOST_FALLBACK = 'asm'
_ZWSP = '\u200b'

ASSEMBLY_ONLY = (
    'Fix Component works on an assembly. Open an assembly document first.'
)
NEED_COMPONENT = (
    'This assembly has no components with their own variable. Insert a '
    'part with name= and its own variable in the script, then reopen '
    'Fix Component…'
)
ALREADY_FIXED = (
    '{name!r} is already fixed by mate {mate!r}. Choose another component.'
)
NAME_TAKEN = (
    'A mate is already named {name!r}, and the fixed mate would take '
    'that name. Rename that mate in the script, then reopen Fix Component…'
)
NOT_SETTLED = (
    'The assembly did not settle with {line!r} at line {lineno}. The '
    'edit was rolled back. Delete or change the mates that place '
    '{name!r} in the editor, then reopen Fix Component…'
)
VERIFY_FAILED = (
    '{name!r} is not fixed after {line!r} at line {lineno}. The edit '
    'was rolled back. Close this dialog, then reopen Fix Component…'
)
UNCHANGED = (
    'The component was not fixed: {error}. The edit was rolled back. '
    'Close this dialog, then reopen Fix Component…'
)
NOT_WRITTEN = (
    'The component was not fixed: {error}. Nothing was written. '
    'Close this dialog, then reopen Fix Component…'
)
MOVES_TO_ORIGIN = (
    'Fixing {name!r} anchors it at the assembly origin, as '
    'Assembly.mate_fixed does.'
)
ADDED_LINE = 'Added {call} at line {lineno}.'


def current_assembly(window):
    """Live assembly on ``window._mate_result``, or ``None``."""
    return getattr(getattr(window, '_mate_result', None), 'assembly', None)


def _source_tree(source: str):
    return _parse(source or '')


def instance_variable_map(source: str) -> dict[str, str]:
    tree = _source_tree(source)
    if isinstance(tree, Refusal):
        return {}
    return instance_variables(tree)


def fix_component_disabled_reason(window) -> str:
    if not window_is_assembly(window):
        return ASSEMBLY_ONLY
    if not instance_variable_map(current_source(window)):
        return NEED_COMPONENT
    return ''


def fix_component_command_enabled(window) -> bool:
    return not fix_component_disabled_reason(window)


def instance_source_name(inst) -> str:
    path = getattr(inst, 'source_path', None)
    if path is None:
        return ''
    name = getattr(path, 'name', None)
    if isinstance(name, str) and name.strip():
        return name.strip()
    text = str(path).strip()
    return Path(text).name if text else ''


def instance_row_label(inst) -> str:
    """``box_b — box.kenforma``."""
    name = str(getattr(inst, 'name', '') or '').strip() or '?'
    source = instance_source_name(inst)
    if source:
        return f'{name} — {source}'
    return name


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
            rows.append((instance_row_label(inst), name))
            seen.add(name)
    for name in variables:
        if name not in seen:
            rows.append((name, name))
            seen.add(name)
    return tuple(rows)


def unwrap_name(selection) -> str:
    if isinstance(selection, str):
        return selection.strip()
    if isinstance(selection, (tuple, list)):
        if not selection:
            return ''
        item = selection[0]
        if isinstance(item, str):
            return item.strip()
    return ''


def _kind_name(kind) -> str:
    raw = getattr(kind, 'name', None)
    if not isinstance(raw, str) or not raw.strip():
        raw = str(kind or '')
    if '.' in raw:
        raw = raw.rsplit('.', 1)[-1]
    return raw.strip().upper()


def _is_fixed_mate(mate) -> bool:
    return _kind_name(getattr(mate, 'kind', None)) == 'FIXED'


def _entity_instance_name(entity) -> str:
    inst = getattr(entity, 'instance', None)
    if inst is None:
        inst = entity
    return str(getattr(inst, 'name', '') or '').strip()


def fixed_mate_for(assembly, name: str):
    """FIXED mate whose ``entity_a.instance`` is ``name``, or ``None``."""
    wanted = str(name or '').strip()
    if not wanted or assembly is None:
        return None
    for mate in getattr(assembly, 'mates', ()) or ():
        if not _is_fixed_mate(mate):
            continue
        if _entity_instance_name(getattr(mate, 'entity_a', None)) == wanted:
            return mate
    return None


def name_taken_by_other_mate(assembly, name: str) -> bool:
    """True when a non-FIXED mate already uses the instance name."""
    wanted = str(name or '').strip()
    if not wanted or assembly is None:
        return False
    for mate in getattr(assembly, 'mates', ()) or ():
        if _is_fixed_mate(mate):
            continue
        mate_name = str(getattr(mate, 'name', '') or '').strip()
        if mate_name == wanted:
            return True
    return False


def _split_note(value) -> tuple[str, bool]:
    if value is None:
        return '', False
    if isinstance(value, tuple) and len(value) == 2:
        text, flag = value
        if flag is True:
            return str(text or ''), True
        if flag is False:
            return str(text or ''), False
    return str(value or ''), False


def note_fn(selection, assembly=None):
    name = unwrap_name(selection)
    if not name or assembly is None:
        return ''
    mate = fixed_mate_for(assembly, name)
    if mate is not None:
        mate_name = str(getattr(mate, 'name', '') or '').strip() or name
        return ALREADY_FIXED.format(name=name, mate=mate_name)
    if name_taken_by_other_mate(assembly, name):
        return NAME_TAKEN.format(name=name)
    return (MOVES_TO_ORIGIN.format(name=name), True)


def emit_fix_component_call(variable: str, *, host: str = HOST_FALLBACK) -> str:
    return f'{host}.mate_fixed({variable})'


def added_status(call: str, lineno: int) -> str:
    return ADDED_LINE.format(call=call, lineno=lineno)


def not_settled_message(call: str, lineno: int, name: str) -> str:
    return NOT_SETTLED.format(line=call, lineno=lineno, name=name)


def verify_failed_message(name: str, call: str, lineno: int) -> str:
    return VERIFY_FAILED.format(name=name, line=call, lineno=lineno)


def unchanged_message(error: str) -> str:
    text = (error or '').strip() or 'rebuild failed'
    return UNCHANGED.format(error=text)


def not_written_message(error: str) -> str:
    text = (error or '').strip() or 'rebuild failed'
    return NOT_WRITTEN.format(error=text)


def strip_zwsp(text: str) -> str:
    """Copyable note / tooltip / ``_error`` must not contain U+200B."""
    return (text or '').replace(_ZWSP, '')


def _ident_char(ch: str) -> bool:
    return bool(ch) and (ch.isalnum() or ch == '_')


def _ident_start(ch: str) -> bool:
    return bool(ch) and (ch.isalpha() or ch == '_')


def wrap_identifier_breaks(text: str) -> str:
    """ZWSP after identifier ``.`` / ``_`` so the note wraps at min width."""
    clean = strip_zwsp(text or '')
    if not clean:
        return clean
    out: list[str] = []
    for i, ch in enumerate(clean):
        out.append(ch)
        if i + 1 >= len(clean):
            continue
        prev = clean[i - 1] if i else ''
        nxt = clean[i + 1]
        if ch == '_' and _ident_char(prev) and _ident_char(nxt):
            out.append(_ZWSP)
        elif ch == '.' and _ident_char(prev) and _ident_start(nxt):
            out.append(_ZWSP)
    return ''.join(out)


def attach_note_wrap(dialog) -> None:
    """Show identifier ZWSP in the note; keep tooltip / ``_error`` copyable."""
    original = dialog.set_status

    def wrapped(text: str, *, informational: bool = False) -> None:
        clean = strip_zwsp(text or '')
        original(wrap_identifier_breaks(clean), informational=informational)
        dialog._error = '' if informational else clean
        note = getattr(dialog, '_note', None)
        if note is not None:
            note.setToolTip(clean)

    dialog.set_status = wrapped
    note = getattr(dialog, '_note', None)
    if note is not None:
        informational = bool(getattr(dialog, '_note_informational', False))
        wrapped(note.text() or '', informational=informational)


def _fixed_mate_count(assembly, name: str) -> int:
    wanted = str(name or '').strip()
    if not wanted or assembly is None:
        return 0
    n = 0
    for mate in getattr(assembly, 'mates', ()) or ():
        if _is_fixed_mate(mate) and (
                _entity_instance_name(getattr(mate, 'entity_a', None))
                == wanted):
            n += 1
    return n


def instance_is_fixed_by_mate(assembly, name: str) -> bool:
    return fixed_mate_for(assembly, name) is not None


def fix_did_not_settle(result) -> bool:
    """True when verify must refuse: the assembly solve did not converge."""
    solve = getattr(result, 'assembly_solve_result', None)
    if solve is None:
        assembly = getattr(result, 'assembly', None)
        solve = getattr(assembly, '_last_solve', None)
    return solve is None or not getattr(solve, 'converged', False)


def preflight_fix_component(assembly, name: str) -> str:
    """Empty when deepcopy + ``mate_fixed`` adds one FIXED mate.

    Pure Python on a copy. Must not import ``kenforma.export``.
    """
    wanted = str(name or '').strip()
    if assembly is None or not wanted:
        return 'the component was not fixed'
    try:
        clone = copy.deepcopy(assembly)
        inst = clone.get_instance(wanted)
        prior = _fixed_mate_count(clone, wanted)
        clone.mate_fixed(inst)
        if _fixed_mate_count(clone, wanted) != prior + 1:
            return 'the component was not fixed'
    except Exception as exc:
        return str(exc)
    return ''


def plan_fix_component(source: str, name: str) -> 'SourceEdit | Refusal':
    """Append ``host.mate_fixed`` after the last top-level statement."""
    wanted = str(name or '').strip()
    if not wanted:
        return _refuse(NEED_COMPONENT)
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    variables = instance_variables(tree)
    variable = variables.get(wanted)
    if not variable:
        return _refuse(NEED_COMPONENT)
    host = _assembly_name(tree) or HOST_FALLBACK
    call = emit_fix_component_call(variable, host=host)
    body = source if (not source or source.endswith('\n')) else source + '\n'
    result = body + call + '\n'
    call_line = body.count('\n') + 1
    return SourceEdit(
        text=result,
        call_line=call_line,
        summary=added_status(call, call_line),
        base=source,
    )


def apply_fix_component_to_window(
    window, selection,
) -> 'SourceEdit | Refusal':
    """One write, seam rebuild, then a cache-off verify re-run."""
    if not window_is_assembly(window):
        refused = _refuse(ASSEMBLY_ONLY)
        _show_window_error(window, refused)
        return refused
    name = unwrap_name(selection)
    if not name:
        refused = _refuse(NEED_COMPONENT)
        _show_window_error(window, refused)
        return refused
    assembly = current_assembly(window)
    text, informational = _split_note(
        note_fn(selection, assembly=assembly))
    if text and not informational:
        refused = _refuse(text)
        _show_window_error(window, refused)
        return refused
    source = current_source(window)
    if name not in instance_variable_map(source):
        refused = _refuse(NEED_COMPONENT)
        _show_window_error(window, refused)
        return refused
    edit = plan_fix_component(source, name)
    if isinstance(edit, Refusal):
        _show_window_error(window, edit)
        return edit
    host = _host_of(source)
    tree = _parse(source)
    variables = {} if isinstance(tree, Refusal) else instance_variables(tree)
    call = emit_fix_component_call(
        variables.get(name, name), host=host)
    try:
        pre = preflight_fix_component(assembly, name)
    except Exception as exc:
        refused = _refuse(not_written_message(str(exc)))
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
            unchanged_message(str(exc)))
    if verified is None or not getattr(verified, 'success', False):
        error = _first_error(verified) or 'rebuild failed'
        return _roll_back(
            window, source, edit, prior_dirty,
            unchanged_message(error))
    rebuilt = getattr(verified, 'assembly', None)
    if rebuilt is None:
        rebuilt = current_assembly(window)
    if not instance_is_fixed_by_mate(rebuilt, name):
        return _roll_back(
            window, source, edit, prior_dirty,
            verify_failed_message(name, call, edit.call_line))
    if fix_did_not_settle(verified):
        return _roll_back(
            window, source, edit, prior_dirty,
            not_settled_message(call, edit.call_line, name))
    go = getattr(getattr(window, '_editor', None), 'go_to_line', None)
    if callable(go) and edit.call_line:
        go(edit.call_line)
    _show_window_ok(window, edit.summary)
    return edit


def bind_fix_component(window):
    """Zero-arg palette trigger. Imports the dialog only when fired."""

    def _run():
        from kenforma.ui.product_clear_dialog_base import (
            ComboClearDialog, ComboField,
            dialog_parent, open_clear_dialog,
        )

        def _rows(_so_far):
            return instance_rows(window)

        def _note(selection):
            return note_fn(selection, assembly=current_assembly(window))

        reason = fix_component_disabled_reason(window)
        dialog = ComboClearDialog(
            dialog_parent(window),
            window=window,
            object_name=OBJECT_NAME,
            title=TITLE,
            fields=(ComboField('Component', 'Component', _rows),),
            note_fn=_note,
            apply_fn=apply_fix_component_to_window,
            ok_tooltip=OK_TOOLTIP,
        )
        attach_note_wrap(dialog)
        if window is not None:
            window._fix_component_dialog = dialog
        open_clear_dialog(window, dialog, disabled_reason=reason)
        return dialog

    return _run


def _host_of(source: str) -> str:
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return HOST_FALLBACK
    return _assembly_name(tree) or HOST_FALLBACK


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
    return Refusal(strip_zwsp((message or '').strip()) or not_written_message(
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
    'ALREADY_FIXED',
    'ASSEMBLY_ONLY',
    'CHECKPOINT_ENV',
    'CTX',
    'GROUP',
    'KEY',
    'KEYWORDS',
    'KEY_FIX_COMPONENT',
    'MOVES_TO_ORIGIN',
    'NAME_TAKEN',
    'NEED_COMPONENT',
    'NO_CACHE_ENV',
    'NOT_SETTLED',
    'NOT_WRITTEN',
    'OBJECT_NAME',
    'OK_TOOLTIP',
    'TITLE',
    'UNCHANGED',
    'VERIFY_FAILED',
    'apply_fix_component_to_window',
    'attach_note_wrap',
    'bind_fix_component',
    'current_assembly',
    'emit_fix_component_call',
    'fix_component_command_enabled',
    'fix_component_disabled_reason',
    'instance_rows',
    'note_fn',
    'not_written_message',
    'plan_fix_component',
    'preflight_fix_component',
    'strip_zwsp',
    'unwrap_name',
    'wrap_identifier_breaks',
)
