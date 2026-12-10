"""
kenforma.ui.product_delete_feature
==================================
Ctrl+K Delete Feature… — source adapter. No Qt.

Always appends ``part.delete_feature('Round')`` after the last
top-level statement (end of the script). It does not delete the
feature's own definition line. Preview never mutates the live Part;
preflight is pure Python (no ``delete_feature`` on a copy — that
rebuilds geometry). After the write, a verify re-run of the edited
source must drop the chosen feature.
"""

from __future__ import annotations

import os

from kenforma.part.configuration import feature_config_key, feature_occurrence_key
from kenforma.part.feature_names import AmbiguousFeatureName
from kenforma.ui.feature_dag import feature_dag
from kenforma.ui.hole_emit import replacement_span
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
from kenforma.ui.sketch_emit import SourceEdit, _parse, _part_name
from kenforma.ui.source_undo import apply_replace_spans


KEY = 'delete_feature'
KEY_DELETE_FEATURE = KEY
TITLE = 'Delete Feature…'
KEYWORDS = (
    'delete feature', 'remove feature', 'delete', 'feature',
)
GROUP = 'Features'
CTX = 'part'
CHECKPOINT_ENV = 'KENFORMA_FEATURE_CHECKPOINTS'
NO_CACHE_ENV = 'KENFORMA_NO_CACHE'
OK_TOOLTIP = 'Delete the selected feature and rebuild.'
OBJECT_NAME = 'deleteFeatureDialog'
HOST_FALLBACK = 'part'
_ZWSP = '\u200b'

PART_ONLY = (
    'Delete Feature works on a part. Open a part document first.'
)
NEED_FEATURE = (
    'This part has no features yet. Add a feature to the script, '
    'then reopen Delete Feature…'
)
HAS_DEPENDENTS = (
    '{name!r} is used by {users}. Delete those features first with '
    'Ctrl+K Delete Feature…, then reopen Delete Feature…'
)
FROZEN = (
    '{name!r} is frozen by part.freeze({bar!r}). Delete or move that '
    'freeze line in the editor, then reopen Delete Feature…'
)
CONFIG_OVERRIDES = (
    'Configuration {config!r} overrides {name!r}. Delete its '
    'set_override / set_configuration_suppressed lines in the editor, '
    'then reopen Delete Feature…'
)
VERIFY_FAILED = (
    'Appending {line!r} did not remove {name!r}, so the edit was '
    'rolled back. Close this dialog, check that feature in the editor, '
    'then reopen Delete Feature…'
)
NOT_WRITTEN = (
    'The feature was not deleted: {error}. Nothing was written. '
    'Close this dialog, then reopen Delete Feature…'
)
UNCHANGED = (
    'The feature was not deleted: {error}. The edit was rolled back. '
    'Close this dialog, then reopen Delete Feature…'
)
UNADDRESSABLE = (
    '{name!r} has no unique name, so Delete Feature… cannot address it. '
    'Give that feature a unique name= in the editor, then reopen Delete Feature…'
)
UNADDRESSABLE_PREFIX = '#unaddressable:'
ADDED_LINE = 'Added {call} at line {lineno}.'


def window_is_drawing(window) -> bool:
    path = getattr(window, '_file_path', None)
    if path is None:
        return False
    suffix = getattr(path, 'suffix', None)
    if suffix is None:
        text = str(path)
        suffix = text[text.rfind('.'):] if '.' in text else ''
    return str(suffix).lower() == '.kendraw'


def window_is_part(window) -> bool:
    if window is None:
        return False
    ctx = getattr(window, '_ui_context', None)
    if callable(ctx):
        try:
            return ctx() == 'part'
        except Exception:
            pass
    if window_is_assembly(window) or window_is_drawing(window):
        return False
    return True


def current_part(window):
    """Live part on ``window._last_part``, or ``None``."""
    return getattr(window, '_last_part', None)


def delete_feature_disabled_reason(window) -> str:
    if not window_is_part(window):
        return PART_ONLY
    part = current_part(window)
    features = getattr(part, 'features', None) if part is not None else None
    if not features:
        return NEED_FEATURE
    return ''


def delete_feature_command_enabled(window) -> bool:
    return not delete_feature_disabled_reason(window)


def unaddressable_lookup(name: str) -> str:
    return f'{UNADDRESSABLE_PREFIX}{str(name or "").strip()}'


def is_unaddressable_lookup(name: str) -> bool:
    return str(name or '').startswith(UNADDRESSABLE_PREFIX)


def unaddressable_feature_name(name: str) -> str:
    text = str(name or '')
    if text.startswith(UNADDRESSABLE_PREFIX):
        return text[len(UNADDRESSABLE_PREFIX):]
    return text


def unaddressable_message(name: str) -> str:
    return UNADDRESSABLE.format(name=unaddressable_feature_name(name))


def feature_row_label(node, ident: str = '') -> str:
    """``Round — fillet``; a duplicate lookup paints ``Rib.occ_2 — extrude``."""
    kind = str(getattr(node, 'kind', '') or '').strip()
    painted = str(ident or '').strip()
    if not painted or is_unaddressable_lookup(painted):
        painted = str(getattr(node, 'name', '') or '').strip() or '?'
    if kind:
        return f'{painted} — {kind}'
    return painted


def feature_lookup_name(part, node) -> str:
    """String ``Part.get_feature`` resolves to ``node``, or ``''``.

    A unique name is that name. A repeated name uses the occurrence
    stem (``Rib.occ_2``). A node no string resolves is listed as
    unaddressable, not omitted.
    """
    name = str(getattr(node, 'name', '') or '').strip()
    if not name or part is None:
        return ''
    candidates: list[str] = []
    try:
        occ = feature_occurrence_key(part, node)
    except Exception:
        occ = ''
    if occ:
        candidates.append(occ)
    if name not in candidates:
        candidates.insert(0, name)
    features = list(getattr(part, 'features', ()) or ())
    for rank in range(2, len(features) + 2):
        stem = f'{name}.occ_{rank}'
        if stem not in candidates:
            candidates.append(stem)
    for ident in candidates:
        try:
            found = part.get_feature(ident)
        except AmbiguousFeatureName:
            continue
        except Exception:
            continue
        if found is node:
            return ident
    return ''


def feature_rows(part) -> tuple[tuple[str, str], ...]:
    """``(label, lookup_name)`` in ``part.features`` build order.

    Unaddressable occurrences stay in the list with an
    ``#unaddressable:`` lookup so the dialog can refuse them.
    """
    rows: list[tuple[str, str]] = []
    if part is None:
        return ()
    for node in getattr(part, 'features', ()) or ():
        ident = feature_lookup_name(part, node)
        if not ident:
            ident = unaddressable_lookup(getattr(node, 'name', '') or '')
        rows.append((feature_row_label(node, ident), ident))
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


def resolve_live_feature(part, name: str):
    wanted = str(name or '').strip()
    if part is None or not wanted:
        return None
    getter = getattr(part, 'get_feature', None)
    if not callable(getter):
        return None
    try:
        return getter(wanted)
    except AmbiguousFeatureName:
        return None
    except Exception:
        return None


def freeze_bar_name(part) -> str:
    bar = getattr(part, 'freeze_after', None)
    if not bar:
        bar = getattr(part, '_freeze_after', None)
    return str(bar or '')


def feature_is_frozen(part, node) -> bool:
    if part is None or node is None:
        return False
    checker = getattr(part, '_feature_is_frozen', None)
    if callable(checker):
        try:
            return bool(checker(node))
        except Exception:
            pass
    bar = freeze_bar_name(part)
    if not bar:
        return False
    features = list(getattr(part, 'features', ()) or ())
    bar_idx = node_idx = None
    for index, feat in enumerate(features):
        if feat is node:
            node_idx = index
        if getattr(feat, 'name', None) == bar and bar_idx is None:
            bar_idx = index
    if node_idx is None or bar_idx is None:
        return False
    return node_idx <= bar_idx


def dependent_names(part, name: str) -> tuple[str, ...]:
    """Direct dependents of ``name``, in build order. Not later-in-list."""
    node = resolve_live_feature(part, name)
    if node is None or part is None:
        return ()
    try:
        deps = feature_dag(part).dependents(node.name)
    except KeyError:
        return ()
    return tuple(item.name for item in deps)


def overridden_configuration(part, name: str) -> str:
    """First configuration (table order) whose bags name this feature."""
    node = resolve_live_feature(part, name)
    if part is None or node is None:
        return ''
    try:
        key = feature_config_key(part, node)
    except Exception:
        return ''
    configs = getattr(part, 'configurations', ()) or ()
    for config in configs:
        try:
            bags = part.configuration_overrides(config)
        except Exception:
            continue
        params = bags.get('params') or {}
        suppress = bags.get('suppress') or {}
        if key in params or key in suppress:
            return str(config)
    return ''


def note_fn(selection, part=None) -> str:
    name = unwrap_name(selection)
    if not name or part is None:
        return ''
    if is_unaddressable_lookup(name):
        return unaddressable_message(name)
    node = resolve_live_feature(part, name)
    if node is None:
        getter = getattr(part, 'get_feature', None)
        if callable(getter):
            try:
                getter(name)
            except AmbiguousFeatureName:
                return unaddressable_message(name)
            except Exception:
                pass
        return ''
    if feature_is_frozen(part, node):
        return FROZEN.format(name=name, bar=freeze_bar_name(part))
    users = dependent_names(part, name)
    if users:
        return HAS_DEPENDENTS.format(
            name=name, users=', '.join(repr(item) for item in users))
    config = overridden_configuration(part, name)
    if config:
        return CONFIG_OVERRIDES.format(config=config, name=name)
    return ''


def emit_delete_feature_call(name: str, *, host: str = HOST_FALLBACK) -> str:
    return f'{host}.delete_feature({name!r})'


def added_status(call: str, lineno: int) -> str:
    return ADDED_LINE.format(call=call, lineno=lineno)


def verify_failed_message(name: str, call: str) -> str:
    return VERIFY_FAILED.format(name=name, line=call)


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
    """ZWSP after identifier ``.`` / ``_`` so the note wraps at min width.

    Does not break inside a number such as ``50.0``. Matches the Delete
    Component wrap idea without using ``wrap_code_tokens``, which
    would split numeric dots and skip bare API names.
    """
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


def format_exception(exc: BaseException) -> str:
    return f'{type(exc).__name__}: {exc}'


def feature_still_present(part, name: str) -> bool:
    """True when verify must refuse: the named feature is still on the tree."""
    if part is None:
        return True
    getter = getattr(part, 'get_feature', None)
    if not callable(getter):
        return True
    try:
        found = getter(name)
    except AmbiguousFeatureName:
        return True
    except Exception:
        return True
    return found is not None


def preflight_delete_feature(part, name: str) -> str:
    """Empty when the pick resolves and the three note checks are clear.

    Pure Python on the last run's model. Must not import
    ``kenforma.export``. Must not call ``delete_feature`` on a copy
    (that rebuilds geometry).
    """
    wanted = str(name or '').strip()
    if part is None or not wanted:
        return 'the feature is still in the tree'
    if is_unaddressable_lookup(wanted):
        return unaddressable_message(wanted)
    note = note_fn((wanted,), part=part)
    if note:
        return note
    node = resolve_live_feature(part, wanted)
    if node is None:
        return f'No feature is named {wanted!r}.'
    return ''


def plan_delete_feature(source: str, name: str) -> 'SourceEdit | Refusal':
    """Append ``host.delete_feature`` after the last top-level statement."""
    wanted = str(name or '').strip()
    if not wanted:
        return _refuse(NEED_FEATURE)
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    host = _part_name(tree) or HOST_FALLBACK
    call = emit_delete_feature_call(wanted, host=host)
    body = source if (not source or source.endswith('\n')) else source + '\n'
    result = body + call + '\n'
    call_line = body.count('\n') + 1
    return SourceEdit(
        text=result,
        call_line=call_line,
        summary=added_status(call, call_line),
        base=source,
    )


def apply_delete_feature_to_window(
    window, selection,
) -> 'SourceEdit | Refusal':
    """One write, seam rebuild, then a cache-off verify re-run."""
    if not window_is_part(window):
        refused = _refuse(PART_ONLY)
        _show_window_error(window, refused)
        return refused
    name = unwrap_name(selection)
    if not name:
        refused = _refuse(NEED_FEATURE)
        _show_window_error(window, refused)
        return refused
    if is_unaddressable_lookup(name):
        refused = _refuse(unaddressable_message(name))
        _show_window_error(window, refused)
        return refused
    part = current_part(window)
    note = note_fn(selection, part=part)
    if note:
        refused = _refuse(note)
        _show_window_error(window, refused)
        return refused
    source = current_source(window)
    edit = plan_delete_feature(source, name)
    if isinstance(edit, Refusal):
        _show_window_error(window, edit)
        return edit
    host = _host_of(source)
    call = emit_delete_feature_call(name, host=host)
    try:
        pre = preflight_delete_feature(part, name)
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
    rebuilt = getattr(verified, 'part', None)
    if rebuilt is None:
        rebuilt = current_part(window)
    if feature_still_present(rebuilt, name):
        return _roll_back(
            window, source, edit, prior_dirty,
            verify_failed_message(name, call))
    go = getattr(getattr(window, '_editor', None), 'go_to_line', None)
    if callable(go) and edit.call_line:
        go(edit.call_line)
    _show_window_ok(window, edit.summary)
    return edit


def bind_delete_feature(window):
    """Zero-arg palette trigger. Imports the dialog only when fired."""

    def _run():
        from kenforma.ui.product_clear_dialog_base import (
            ClearDialogBase, ComboClearDialog, ComboField,
            dialog_parent, open_clear_dialog,
        )

        def _rows(_so_far):
            return feature_rows(current_part(window))

        def _note(selection):
            return note_fn(selection, part=current_part(window))

        reason = delete_feature_disabled_reason(window)
        dialog = ComboClearDialog(
            dialog_parent(window),
            window=window,
            object_name=OBJECT_NAME,
            title=TITLE,
            fields=(ComboField('Feature', 'Feature', _rows),),
            note_fn=_note,
            apply_fn=apply_delete_feature_to_window,
            ok_tooltip=OK_TOOLTIP,
        )
        attach_note_wrap(dialog)
        select_first_deletable_row(dialog, current_part(window))
        _ = ClearDialogBase
        if window is not None:
            window._delete_feature_dialog = dialog
        open_clear_dialog(window, dialog, disabled_reason=reason)
        return dialog

    return _run


def select_first_deletable_row(dialog, part) -> None:
    """Prefer the first combo row whose note is empty (OK enabled)."""
    combos = getattr(dialog, '_combos', None) or ()
    if not combos:
        return
    combo = combos[0]
    count = int(combo.count()) if hasattr(combo, 'count') else 0
    for index in range(count):
        data = combo.itemData(index)
        if not note_fn((data,), part=part):
            if int(combo.currentIndex()) != index:
                combo.setCurrentIndex(index)
            return


def _host_of(source: str) -> str:
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return HOST_FALLBACK
    return _part_name(tree) or HOST_FALLBACK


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
    'CHECKPOINT_ENV',
    'CONFIG_OVERRIDES',
    'CTX',
    'FROZEN',
    'GROUP',
    'HAS_DEPENDENTS',
    'KEY',
    'KEYWORDS',
    'KEY_DELETE_FEATURE',
    'NEED_FEATURE',
    'NO_CACHE_ENV',
    'NOT_WRITTEN',
    'OBJECT_NAME',
    'OK_TOOLTIP',
    'PART_ONLY',
    'TITLE',
    'UNADDRESSABLE',
    'UNADDRESSABLE_PREFIX',
    'UNCHANGED',
    'VERIFY_FAILED',
    'apply_delete_feature_to_window',
    'attach_note_wrap',
    'bind_delete_feature',
    'current_part',
    'delete_feature_command_enabled',
    'delete_feature_disabled_reason',
    'emit_delete_feature_call',
    'feature_rows',
    'format_exception',
    'is_unaddressable_lookup',
    'note_fn',
    'not_written_message',
    'plan_delete_feature',
    'preflight_delete_feature',
    'select_first_deletable_row',
    'strip_zwsp',
    'unaddressable_lookup',
    'unwrap_name',
    'wrap_identifier_breaks',
)
