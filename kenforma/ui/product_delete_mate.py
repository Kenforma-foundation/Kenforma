"""
kenforma.ui.product_delete_mate
===============================
Ctrl+K Delete Mate… — source adapter. No Qt.

Always appends ``asm.delete_mate('gap')`` after the last top-level
statement (end of the script). It does not delete the mate's own
declaration line. Preview never mutates the live assembly; preflight
is ``copy.deepcopy``. After the write, a verify re-run of the edited
source must drop the chosen mate and re-solve.
"""

from __future__ import annotations

import copy
import os

from kenforma.assembly.configuration import mate_config_key
from kenforma.ui.hole_emit import replacement_span
from kenforma.ui.mate_emit import _assembly_name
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


KEY = 'delete_mate'
KEY_DELETE_MATE = KEY
TITLE = 'Delete Mate…'
KEYWORDS = ('delete mate', 'remove mate', 'unmate', 'mate')
GROUP = 'Assembly'
CTX = 'assembly'
CHECKPOINT_ENV = 'KENFORMA_FEATURE_CHECKPOINTS'
NO_CACHE_ENV = 'KENFORMA_NO_CACHE'
OK_TOOLTIP = 'Delete the selected mate and re-solve.'
OBJECT_NAME = 'deleteMateDialog'
HOST_FALLBACK = 'asm'

ASSEMBLY_ONLY = (
    'Delete Mate works on an assembly. Open an assembly document first.'
)
NEED_NAMED_MATE = (
    'No mate in this assembly has a name. Give the mate a name= in '
    'the script, then reopen Delete Mate…'
)
NO_MATES = (
    'This assembly has no mates. Add a named mate in the script, '
    'then reopen Delete Mate…'
)
DUPLICATE_NAME = (
    'Two mates are named {name!r}. Rename one in the script, then '
    'reopen Delete Mate…'
)
# ZWSP after set_mate_ / the slash so typist 14pt × 220 wraps the API
# tokens instead of cropping set_mate_suppressed mid-word.
MATE_OVERRIDDEN = (
    'Configuration {config!r} overrides {name!r}. Delete its '
    'set_mate_\u200boverride /\u200b set_mate_\u200bsuppressed lines '
    'in the editor, then reopen Delete Mate…'
)
VERIFY_FAILED = (
    'Mate {name!r} is still in the assembly after {line!r} at line '
    '{lineno}. The edit was rolled back. Close this dialog, then reopen '
    'Delete Mate…'
)
UNCHANGED = (
    'The mate was not deleted: {error}. The edit was rolled back. '
    'Close this dialog, then reopen Delete Mate…'
)
NOT_WRITTEN = (
    'The mate was not deleted: {error}. Nothing was written. '
    'Close this dialog, then reopen Delete Mate…'
)
ADDED_LINE = 'Added {call} at line {lineno}.'

_KIND_TITLES = {
    'OFFSET': 'Distance',
}


def current_assembly(window):
    """Live assembly on ``window._mate_result``, or ``None``."""
    return getattr(getattr(window, '_mate_result', None), 'assembly', None)


def delete_mate_disabled_reason(window) -> str:
    if not window_is_assembly(window):
        return ASSEMBLY_ONLY
    assembly = current_assembly(window)
    if assembly is None:
        return NEED_NAMED_MATE
    mates = tuple(getattr(assembly, 'mates', ()) or ())
    if not mates:
        return NO_MATES
    if not named_mates(assembly):
        return NEED_NAMED_MATE
    return ''


def delete_mate_command_enabled(window) -> bool:
    return not delete_mate_disabled_reason(window)


def mate_name(mate) -> str:
    return str(getattr(mate, 'name', '') or '').strip()


def named_mates(assembly) -> tuple:
    """Live mates that have a name, in declaration order."""
    found = []
    for mate in getattr(assembly, 'mates', ()) or ():
        if mate_name(mate):
            found.append(mate)
    return tuple(found)


def mate_kind_title(mate) -> str:
    """``Distance`` for OFFSET (mate_distance); otherwise the kind title."""
    kind = getattr(mate, 'kind', None)
    raw = getattr(kind, 'name', None)
    if not isinstance(raw, str) or not raw.strip():
        raw = str(kind or '')
    if '.' in raw:
        raw = raw.rsplit('.', 1)[-1]
    key = raw.strip().upper()
    if key in _KIND_TITLES:
        return _KIND_TITLES[key]
    return key.replace('_', ' ').title() if key else 'Mate'


def _instance_name(entity) -> str:
    inst = getattr(entity, 'instance', None)
    return str(getattr(inst, 'name', '') or '').strip()


def mate_row_label(mate) -> str:
    """``gap — Distance (bracket ↔ plate)``."""
    name = mate_name(mate) or '?'
    kind = mate_kind_title(mate)
    left = _instance_name(getattr(mate, 'entity_a', None))
    right = _instance_name(getattr(mate, 'entity_b', None))
    if left and right:
        return f'{name} — {kind} ({left} ↔ {right})'
    if left or right:
        return f'{name} — {kind} ({left or right})'
    return f'{name} — {kind}'


def mate_rows(assembly) -> tuple[tuple[str, str], ...]:
    """One combo row per named mate in declaration order."""
    return tuple(
        (mate_row_label(mate), mate_name(mate))
        for mate in named_mates(assembly)
    )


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


def mates_named(assembly, name: str) -> tuple:
    wanted = str(name or '').strip()
    if not wanted or assembly is None:
        return ()
    return tuple(
        mate for mate in getattr(assembly, 'mates', ()) or ()
        if mate_name(mate) == wanted
    )


def find_named_mate(assembly, name: str):
    matches = mates_named(assembly, name)
    return matches[0] if matches else None


def overridden_configuration(assembly, name: str) -> str:
    """First configuration (table order) whose bags name this mate."""
    mate = find_named_mate(assembly, name)
    if assembly is None or mate is None:
        return ''
    key = mate_config_key(assembly, mate) or mate_name(mate)
    if not key:
        return ''
    configs = getattr(assembly, 'configurations', ()) or ()
    for config in configs:
        try:
            bags = assembly.configuration_overrides(config)
        except Exception:
            continue
        mates = bags.get('mates') or {}
        suppress = bags.get('mate_suppress') or {}
        if key in mates or key in suppress:
            return str(config)
    return ''


def note_fn(selection, assembly=None) -> str:
    name = unwrap_name(selection)
    if not name or assembly is None:
        return ''
    if len(mates_named(assembly, name)) > 1:
        return DUPLICATE_NAME.format(name=name)
    config = overridden_configuration(assembly, name)
    if config:
        return MATE_OVERRIDDEN.format(config=config, name=name)
    return ''


def emit_delete_mate_call(name: str, *, host: str = HOST_FALLBACK) -> str:
    return f'{host}.delete_mate({name!r})'


def added_status(call: str, lineno: int) -> str:
    return ADDED_LINE.format(call=call, lineno=lineno)


def verify_failed_message(name: str, call: str, lineno: int) -> str:
    return VERIFY_FAILED.format(name=name, line=call, lineno=lineno)


def unchanged_message(error: str, lineno: int) -> str:
    text = (error or '').strip() or 'rebuild failed'
    return UNCHANGED.format(error=text, lineno=lineno)


def not_written_message(error: str) -> str:
    text = (error or '').strip() or 'rebuild failed'
    return NOT_WRITTEN.format(error=text)


def mate_still_present(assembly, name: str, *, prior_count: int) -> bool:
    """True when verify must refuse: the mate remains, or count is wrong."""
    if assembly is None:
        return True
    try:
        assembly.get_mate(name)
        return True
    except ValueError:
        pass
    except Exception:
        return True
    current = int(getattr(assembly, 'n_mates', len(getattr(assembly, 'mates', ()) or ())))
    return current != int(prior_count) - 1


def preflight_delete_mate(assembly, name: str) -> str:
    """Empty when deepcopy + ``delete_mate`` drops the chosen mate."""
    wanted = str(name or '').strip()
    if assembly is None or not wanted:
        return 'the mate is still in the assembly'
    try:
        clone = copy.deepcopy(assembly)
        prior = int(getattr(clone, 'n_mates', 0))
        delete = getattr(clone, 'delete_mate', None)
        if not callable(delete):
            return 'the mate is still in the assembly'
        delete(wanted)
        if mate_still_present(clone, wanted, prior_count=prior):
            return 'the mate is still in the assembly'
    except Exception as exc:
        return str(exc).strip() or 'the mate is still in the assembly'
    return ''


def plan_delete_mate(source: str, name: str) -> 'SourceEdit | Refusal':
    """Append ``host.delete_mate`` after the last top-level statement."""
    wanted = str(name or '').strip()
    if not wanted:
        return _refuse(NEED_NAMED_MATE)
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    host = _assembly_name(tree) or HOST_FALLBACK
    call = emit_delete_mate_call(wanted, host=host)
    body = source if (not source or source.endswith('\n')) else source + '\n'
    result = body + call + '\n'
    call_line = body.count('\n') + 1
    return SourceEdit(
        text=result,
        call_line=call_line,
        summary=added_status(call, call_line),
        base=source,
    )


def apply_delete_mate_to_window(
    window, selection,
) -> 'SourceEdit | Refusal':
    """One write, seam rebuild, then a cache-off verify re-run."""
    if not window_is_assembly(window):
        refused = _refuse(ASSEMBLY_ONLY)
        _show_window_error(window, refused)
        return refused
    name = unwrap_name(selection)
    if not name:
        refused = _refuse(NEED_NAMED_MATE)
        _show_window_error(window, refused)
        return refused
    assembly = current_assembly(window)
    note = note_fn(selection, assembly=assembly)
    if note:
        refused = _refuse(note)
        _show_window_error(window, refused)
        return refused
    source = current_source(window)
    edit = plan_delete_mate(source, name)
    if isinstance(edit, Refusal):
        _show_window_error(window, edit)
        return edit
    host = _host_of(source)
    call = emit_delete_mate_call(name, host=host)
    pre = preflight_delete_mate(assembly, name)
    if pre:
        refused = _refuse(not_written_message(pre))
        _show_window_error(window, refused)
        return refused
    prior_count = int(getattr(assembly, 'n_mates', 0)) if assembly is not None else 0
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
            unchanged_message(outcome.message, edit.call_line),
            kept_message=outcome.message)
    try:
        verified = _verify_edited_source(
            edit.text, file_path=_file_path_of(window))
    except Exception as exc:
        return _roll_back(
            window, source, edit, prior_dirty,
            unchanged_message(str(exc).strip() or 'rebuild failed',
                              edit.call_line))
    if verified is None or not getattr(verified, 'success', False):
        error = _first_error(verified) or 'rebuild failed'
        return _roll_back(
            window, source, edit, prior_dirty,
            unchanged_message(error, edit.call_line))
    rebuilt = getattr(verified, 'assembly', None)
    if rebuilt is None:
        rebuilt = current_assembly(window)
    if mate_still_present(rebuilt, name, prior_count=prior_count):
        return _roll_back(
            window, source, edit, prior_dirty,
            verify_failed_message(name, call, edit.call_line))
    go = getattr(getattr(window, '_editor', None), 'go_to_line', None)
    if callable(go) and edit.call_line:
        go(edit.call_line)
    _show_window_ok(window, edit.summary)
    return edit


def bind_delete_mate(window):
    """Zero-arg palette trigger. Imports the dialog only when fired."""

    def _run():
        from kenforma.ui.product_clear_dialog_base import (
            ComboClearDialog, ComboField, dialog_parent, open_clear_dialog,
        )

        def _rows(_so_far):
            return mate_rows(current_assembly(window))

        def _note(selection):
            return note_fn(selection, assembly=current_assembly(window))

        reason = delete_mate_disabled_reason(window)
        dialog = ComboClearDialog(
            dialog_parent(window),
            window=window,
            object_name=OBJECT_NAME,
            title=TITLE,
            fields=(ComboField('Mate', 'Mate', _rows),),
            note_fn=_note,
            apply_fn=apply_delete_mate_to_window,
            ok_tooltip=OK_TOOLTIP,
        )
        if window is not None:
            window._delete_mate_dialog = dialog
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


def _verify_edited_source(text: str, *, file_path: str = '<unsaved>'):
    """Re-run the edited source with cache and checkpoints off. Restore env."""
    from kenforma.runner import KenformaRunner

    keys = (CHECKPOINT_ENV, NO_CACHE_ENV)
    present = {key: key in os.environ for key in keys}
    previous = {key: os.environ.get(key) for key in keys}
    os.environ[CHECKPOINT_ENV] = '0'
    os.environ[NO_CACHE_ENV] = '1'
    try:
        return KenformaRunner().run_source(text, file_path)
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
    return Refusal((message or '').strip() or NOT_WRITTEN.format(
        error='rebuild failed'))


def _show_window_error(window, refused: Refusal) -> None:
    from kenforma.ui._copyable_text import copyable_text
    bar = getattr(window, '_statusbar', None)
    show = getattr(bar, 'show_error', None)
    if callable(show):
        show(copyable_text(str(refused)))


def _show_window_ok(window, text: str) -> None:
    bar = getattr(window, '_statusbar', None)
    show = getattr(bar, 'show_message', None)
    if callable(show):
        show(text)


__all__ = (
    'ADDED_LINE',
    'ASSEMBLY_ONLY',
    'CHECKPOINT_ENV',
    'CTX',
    'DUPLICATE_NAME',
    'GROUP',
    'KEY',
    'KEYWORDS',
    'KEY_DELETE_MATE',
    'MATE_OVERRIDDEN',
    'NEED_NAMED_MATE',
    'NO_MATES',
    'NO_CACHE_ENV',
    'NOT_WRITTEN',
    'OBJECT_NAME',
    'OK_TOOLTIP',
    'TITLE',
    'UNCHANGED',
    'VERIFY_FAILED',
    'apply_delete_mate_to_window',
    'bind_delete_mate',
    'current_assembly',
    'delete_mate_command_enabled',
    'delete_mate_disabled_reason',
    'emit_delete_mate_call',
    'mate_row_label',
    'mate_rows',
    'note_fn',
    'not_written_message',
    'plan_delete_mate',
    'preflight_delete_mate',
    'unwrap_name',
)
