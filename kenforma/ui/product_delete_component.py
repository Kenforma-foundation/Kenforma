"""
kenforma.ui.product_delete_component
====================================
Ctrl+K Delete Component… — source adapter. No Qt.

Always appends ``asm.delete_instance('box_b')`` after the last
top-level statement (end of the script). It does not delete the
insert line. Preview never mutates the live assembly; preflight is
``copy.deepcopy``. After the write, a verify re-run of the edited
source must drop the chosen instance.
"""

from __future__ import annotations

import ast
import copy
import os
from pathlib import Path

from kenforma.assembly.configuration import instance_config_key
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


KEY = 'delete_component'
KEY_DELETE_COMPONENT = KEY
TITLE = 'Delete Component…'
KEYWORDS = (
    'delete component', 'remove component', 'delete instance',
    'remove part', 'component',
)
GROUP = 'Assembly'
CTX = 'assembly'
CHECKPOINT_ENV = 'KENFORMA_FEATURE_CHECKPOINTS'
NO_CACHE_ENV = 'KENFORMA_NO_CACHE'
OK_TOOLTIP = 'Delete the selected component and re-solve.'
OBJECT_NAME = 'deleteComponentDialog'
HOST_FALLBACK = 'asm'
_ZWSP = '\u200b'
_KIND_WORDS = {
    'OFFSET': 'distance',
}

ASSEMBLY_ONLY = (
    'Delete Component works on an assembly. Open an assembly document first.'
)
NEED_COMPONENT = (
    'This assembly has no components with their own variable. Insert a '
    'part with name= and its own variable in the script, then reopen '
    'Delete Component…'
)
HAS_MATES = (
    '{name!r} is used by mates {mates}. Delete those mates first with '
    'Ctrl+K Delete Mate…, then reopen Delete Component…'
)
HAS_UNNAMED_MATES = (
    '{name!r} is used by {mates}. Add name= to that mate line in the '
    'editor, or delete that mate line in the editor, then reopen '
    'Delete Component…'
)
UNNAMED_AT_LINE = '{phrase} at line {lineno}'
IN_PATTERN = (
    '{name!r} is part of component pattern {pattern!r}. Delete that '
    'pattern line in the editor, then reopen Delete Component…'
)
CONFIG_OVERRIDES = (
    'Configuration {config!r} sets {name!r}. Delete its '
    '{apis} lines in the editor, then reopen Delete Component…'
)
VERIFY_FAILED = (
    '{name!r} is still in the assembly after {line!r} at line '
    '{lineno}. The edit was rolled back. Close this dialog, then reopen '
    'Delete Component…'
)
NOT_WRITTEN = (
    'The component was not deleted: {error}. Nothing was written. '
    'Close this dialog, then reopen Delete Component…'
)
UNCHANGED = (
    'The component was not deleted: {error}. The edit was rolled back. '
    'Close this dialog, then reopen Delete Component…'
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


def delete_component_disabled_reason(window) -> str:
    if not window_is_assembly(window):
        return ASSEMBLY_ONLY
    if not instance_variable_map(current_source(window)):
        return NEED_COMPONENT
    return ''


def delete_component_command_enabled(window) -> bool:
    return not delete_component_disabled_reason(window)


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


def _entity_instance_name(entity) -> str:
    inst = getattr(entity, 'instance', None)
    if inst is None:
        inst = entity
    return str(getattr(inst, 'name', '') or '').strip()


def mate_display_name(mate, index: int) -> str:
    """Named mates keep their name; unnamed mates are ``$N`` (1-based)."""
    name = str(getattr(mate, 'name', '') or '').strip()
    if name:
        return name
    return f'${int(index)}'


def mate_kind_word(mate) -> str:
    """``distance`` for OFFSET (mate_distance); otherwise the kind, lowercased."""
    kind = getattr(mate, 'kind', None)
    raw = getattr(kind, 'name', None)
    if not isinstance(raw, str) or not raw.strip():
        raw = str(kind or '')
    if '.' in raw:
        raw = raw.rsplit('.', 1)[-1]
    key = raw.strip().upper()
    if key in _KIND_WORDS:
        return _KIND_WORDS[key]
    return key.replace('_', ' ').lower() if key else 'mate'


def unnamed_mate_phrase(mate, selected: str) -> str:
    """``an unnamed coincident mate between box_a and box_b``."""
    kind = mate_kind_word(mate)
    left = _entity_instance_name(getattr(mate, 'entity_a', None))
    right = _entity_instance_name(getattr(mate, 'entity_b', None))
    wanted = str(selected or '').strip()
    if left and right:
        if wanted == left and right != left:
            other, named = right, left
        elif wanted == right and left != right:
            other, named = left, right
        else:
            other, named = (left, right) if left <= right else (right, left)
        return f'an unnamed {kind} mate between {other} and {named}'
    if left or right:
        return f'an unnamed {kind} mate on {left or right}'
    return f'an unnamed {kind} mate'


def mates_using_instance(assembly, name: str) -> tuple[str, ...]:
    """Named-mate labels, or unnamed kind/parts phrases, for ``name``."""
    named, unnamed = mate_blockers(assembly, name)
    return named + unnamed


def _unnamed_blocker_mates(assembly, name: str):
    """Unnamed mates that name ``name``, in ``assembly.mates`` order."""
    wanted = str(name or '').strip()
    if not wanted or assembly is None:
        return ()
    found = []
    for mate in getattr(assembly, 'mates', ()) or ():
        left = _entity_instance_name(getattr(mate, 'entity_a', None))
        right = _entity_instance_name(getattr(mate, 'entity_b', None))
        if left != wanted and right != wanted:
            continue
        mate_name = str(getattr(mate, 'name', '') or '').strip()
        if not mate_name:
            found.append(mate)
    return tuple(found)


def _call_arg_names(call: ast.Call) -> set[str]:
    names: set[str] = set()
    chunks = list(call.args)
    chunks.extend(kw.value for kw in call.keywords)
    for chunk in chunks:
        for node in ast.walk(chunk):
            if isinstance(node, ast.Name):
                names.add(node.id)
    return names


def _top_level_unnamed_mate_calls(tree) -> list[ast.Call]:
    """Module-scope ``host.mate*(...)`` expression statements with no ``name=``."""
    found: list[ast.Call] = []
    for node in getattr(tree, 'body', ()) or ():
        if not isinstance(node, ast.Expr):
            continue
        call = node.value
        if not isinstance(call, ast.Call):
            continue
        func = call.func
        if not isinstance(func, ast.Attribute):
            continue
        if not isinstance(func.value, ast.Name):
            continue
        if not str(func.attr or '').startswith('mate'):
            continue
        if any(kw.arg == 'name' for kw in call.keywords):
            continue
        found.append(call)
    return found


def _variable_pair(mate, variables: dict[str, str]):
    """Sorted instance-variable pair, or ``None`` when a name is computed."""
    names: list[str] = []
    for entity in (
            getattr(mate, 'entity_a', None), getattr(mate, 'entity_b', None)):
        inst_name = _entity_instance_name(entity)
        if not inst_name:
            continue
        var = variables.get(inst_name)
        if var is None:
            return None
        names.append(var)
    return tuple(sorted(set(names)))


def unnamed_mate_lines(source, assembly, name) -> tuple[int | None, ...]:
    """First line of each unnamed blocker, or ``None`` when it cannot be known."""
    unnamed = _unnamed_blocker_mates(assembly, name)
    if not unnamed:
        return ()
    tree = _source_tree(source)
    if isinstance(tree, Refusal):
        return tuple(None for _ in unnamed)
    variables = instance_variables(tree)
    var_set = set(variables.values())
    calls_by_pair: dict[tuple[str, ...], list[int]] = {}
    for call in _top_level_unnamed_mate_calls(tree):
        pair = tuple(sorted(_call_arg_names(call) & var_set))
        if not pair:
            continue
        calls_by_pair.setdefault(pair, []).append(int(call.lineno))
    blockers_by_pair: dict[tuple[str, ...], list[int]] = {}
    lines: list[int | None] = [None] * len(unnamed)
    for index, mate in enumerate(unnamed):
        pair = _variable_pair(mate, variables)
        if pair is None or not pair:
            continue
        blockers_by_pair.setdefault(pair, []).append(index)
    for pair, indices in blockers_by_pair.items():
        call_lines = calls_by_pair.get(pair, ())
        if len(call_lines) != len(indices):
            continue
        for index, lineno in zip(indices, call_lines):
            lines[index] = lineno
    return tuple(lines)


def mate_blockers(assembly, name: str, *, source=None
                  ) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """``(named_reprs, unnamed_phrases)`` for mates that name ``name``."""
    wanted = str(name or '').strip()
    if not wanted or assembly is None:
        return (), ()
    named: list[str] = []
    unnamed: list[str] = []
    for mate in getattr(assembly, 'mates', ()) or ():
        left = _entity_instance_name(getattr(mate, 'entity_a', None))
        right = _entity_instance_name(getattr(mate, 'entity_b', None))
        if left != wanted and right != wanted:
            continue
        mate_name = str(getattr(mate, 'name', '') or '').strip()
        if mate_name:
            named.append(repr(mate_name))
        else:
            unnamed.append(unnamed_mate_phrase(mate, wanted))
    if source is None or not unnamed:
        return tuple(named), tuple(unnamed)
    located = []
    for phrase, lineno in zip(unnamed, unnamed_mate_lines(source, assembly, wanted)):
        if lineno is None:
            located.append(phrase)
        else:
            located.append(UNNAMED_AT_LINE.format(phrase=phrase, lineno=lineno))
    return tuple(named), tuple(located)


def pattern_containing(assembly, name: str) -> str:
    """Pattern name when ``name`` is a seed or member, else ``''``."""
    wanted = str(name or '').strip()
    if not wanted or assembly is None:
        return ''
    inst = find_named_instance(assembly, wanted)
    patterns = getattr(assembly, '_patterns', None) or {}
    for pattern in patterns.values():
        seed = getattr(pattern, 'seed', None)
        members = list(getattr(pattern, 'instances', ()) or ())
        if inst is not None:
            if seed is inst or any(row is inst for row in members):
                return str(getattr(pattern, 'name', '') or '')
        if str(getattr(seed, 'name', '') or '').strip() == wanted:
            return str(getattr(pattern, 'name', '') or '')
        for member in members:
            if str(getattr(member, 'name', '') or '').strip() == wanted:
                return str(getattr(pattern, 'name', '') or '')
    return ''


def find_named_instance(assembly, name: str):
    wanted = str(name or '').strip()
    if not wanted or assembly is None:
        return None
    for inst in getattr(assembly, 'instances', ()) or ():
        if str(getattr(inst, 'name', '') or '').strip() == wanted:
            return inst
    return None


def overridden_configuration(assembly, name: str) -> str:
    """First configuration (table order) whose bags name this instance."""
    config, _apis = configuration_overrides_for(assembly, name)
    return config


def configuration_overrides_for(
        assembly, name: str) -> tuple[str, tuple[str, ...]]:
    """First config that names this instance, plus the APIs that apply."""
    wanted = str(name or '').strip()
    inst = find_named_instance(assembly, wanted)
    if assembly is None or inst is None:
        return '', ()
    key = instance_config_key(assembly, inst) or wanted
    configs = getattr(assembly, 'configurations', ()) or ()
    for config in configs:
        try:
            bags = assembly.configuration_overrides(config)
        except Exception:
            continue
        components = bags.get('components') or {}
        suppress = bags.get('suppress') or {}
        apis: list[str] = []
        if key in components or wanted in components:
            apis.append('set_component_configuration')
        if key in suppress or wanted in suppress:
            apis.append('set_configuration_suppressed')
        if apis:
            return str(config), tuple(apis)
    return '', ()


def note_fn(selection, assembly=None, *, source=None) -> str:
    name = unwrap_name(selection)
    if not name or assembly is None:
        return ''
    named, unnamed = mate_blockers(assembly, name, source=source)
    if unnamed:
        return HAS_UNNAMED_MATES.format(
            name=name, mates=', '.join(unnamed if not named else named + unnamed))
    if named:
        return HAS_MATES.format(name=name, mates=', '.join(named))
    pattern = pattern_containing(assembly, name)
    if pattern:
        return IN_PATTERN.format(name=name, pattern=pattern)
    config, apis = configuration_overrides_for(assembly, name)
    if config:
        return CONFIG_OVERRIDES.format(
            config=config, name=name, apis=' / '.join(apis))
    return ''


def emit_delete_component_call(name: str, *, host: str = HOST_FALLBACK) -> str:
    return f'{host}.delete_instance({name!r})'


def added_status(call: str, lineno: int) -> str:
    return ADDED_LINE.format(call=call, lineno=lineno)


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
    """ZWSP after identifier ``.`` / ``_`` so the note wraps at min width.

    Does not break inside a number such as ``50.0``. Matches the Delete
    Mate (#3957) wrap idea without using ``wrap_code_tokens``, which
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


def instance_still_present(assembly, name: str, *, prior_count: int) -> bool:
    """True when verify must refuse: the instance remains, or count is wrong."""
    if assembly is None:
        return True
    try:
        assembly.get_instance(name)
        return True
    except ValueError:
        pass
    except Exception:
        return True
    current = int(getattr(
        assembly, 'n_instances',
        len(getattr(assembly, 'instances', ()) or ())))
    return current != int(prior_count) - 1


def preflight_delete_component(assembly, name: str) -> str:
    """Empty when deepcopy + ``delete_instance`` drops the chosen instance.

    Pure Python on a copy. Must not import ``kenforma.export``.
    """
    wanted = str(name or '').strip()
    if assembly is None or not wanted:
        return 'the component is still in the assembly'
    try:
        clone = copy.deepcopy(assembly)
        prior = int(getattr(clone, 'n_instances', 0))
        delete = getattr(clone, 'delete_instance', None)
        if not callable(delete):
            return 'the component is still in the assembly'
        delete(wanted)
        if instance_still_present(clone, wanted, prior_count=prior):
            return 'the component is still in the assembly'
    except Exception as exc:
        return format_exception(exc)
    return ''


def plan_delete_component(source: str, name: str) -> 'SourceEdit | Refusal':
    """Append ``host.delete_instance`` after the last top-level statement."""
    wanted = str(name or '').strip()
    if not wanted:
        return _refuse(NEED_COMPONENT)
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    host = _assembly_name(tree) or HOST_FALLBACK
    call = emit_delete_component_call(wanted, host=host)
    body = source if (not source or source.endswith('\n')) else source + '\n'
    result = body + call + '\n'
    call_line = body.count('\n') + 1
    return SourceEdit(
        text=result,
        call_line=call_line,
        summary=added_status(call, call_line),
        base=source,
    )


def apply_delete_component_to_window(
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
    source = current_source(window)
    note = note_fn(selection, assembly=assembly, source=source)
    if note:
        refused = _refuse(note)
        _show_window_error(window, refused)
        return refused
    if name not in instance_variable_map(source):
        refused = _refuse(NEED_COMPONENT)
        _show_window_error(window, refused)
        return refused
    edit = plan_delete_component(source, name)
    if isinstance(edit, Refusal):
        _show_window_error(window, edit)
        return edit
    host = _host_of(source)
    call = emit_delete_component_call(name, host=host)
    try:
        pre = preflight_delete_component(assembly, name)
    except Exception as exc:
        refused = _refuse(not_written_message(format_exception(exc)))
        _show_window_error(window, refused)
        return refused
    if pre:
        refused = _refuse(not_written_message(pre))
        _show_window_error(window, refused)
        return refused
    prior_count = (
        int(getattr(assembly, 'n_instances', 0)) if assembly is not None else 0)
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
    rebuilt = getattr(verified, 'assembly', None)
    if rebuilt is None:
        rebuilt = current_assembly(window)
    if instance_still_present(rebuilt, name, prior_count=prior_count):
        return _roll_back(
            window, source, edit, prior_dirty,
            verify_failed_message(name, call, edit.call_line))
    go = getattr(getattr(window, '_editor', None), 'go_to_line', None)
    if callable(go) and edit.call_line:
        go(edit.call_line)
    _show_window_ok(window, edit.summary)
    return edit


def _watch_editor_source(window, dialog) -> None:
    """Recompute the note from ``current_source`` while the dialog is open.

    ComboClearDialog only re-runs ``note_fn`` on a combo change or a
    refill. Connect the editor's ``textChanged`` so an unnamed-mate
    line number cannot go stale, and disconnect on close.
    """
    editor = getattr(window, '_editor', None)
    changed = getattr(editor, 'textChanged', None)
    connect = getattr(changed, 'connect', None)
    disconnect = getattr(changed, 'disconnect', None)
    if not callable(connect) or not callable(disconnect):
        return
    try:
        from PyQt6.QtCore import QTimer
    except ImportError:  # pragma: no cover
        return
    timer = QTimer(dialog)
    timer.setSingleShot(True)
    timer.setInterval(0)

    def _refresh() -> None:
        try:
            refill = getattr(dialog, '_refill_from', None)
            combos = getattr(dialog, '_combos', ()) or ()
        except RuntimeError:
            return
        if not callable(refill):
            return
        refill(len(combos))

    def _schedule(*_a) -> None:
        timer.start()

    timer.timeout.connect(_refresh)

    def _stop(*_a) -> None:
        try:
            timer.stop()
        except RuntimeError:
            pass
        try:
            disconnect(_schedule)
        except (TypeError, RuntimeError):
            pass

    connect(_schedule)
    finished = getattr(dialog, 'finished', None)
    fin_connect = getattr(finished, 'connect', None)
    if callable(fin_connect):
        fin_connect(_stop)


def bind_delete_component(window):
    """Zero-arg palette trigger. Imports the dialog only when fired."""

    def _run():
        from kenforma.ui.product_clear_dialog_base import (
            ClearDialogBase, ComboClearDialog, ComboField,
            dialog_parent, open_clear_dialog,
        )

        def _rows(_so_far):
            return instance_rows(window)

        def _note(selection):
            return note_fn(
                selection,
                assembly=current_assembly(window),
                source=current_source(window),
            )

        reason = delete_component_disabled_reason(window)
        dialog = ComboClearDialog(
            dialog_parent(window),
            window=window,
            object_name=OBJECT_NAME,
            title=TITLE,
            fields=(ComboField('Component', 'Component', _rows),),
            note_fn=_note,
            apply_fn=apply_delete_component_to_window,
            ok_tooltip=OK_TOOLTIP,
        )
        attach_note_wrap(dialog)
        _ = ClearDialogBase
        if window is not None:
            window._delete_component_dialog = dialog
        if not reason:
            _watch_editor_source(window, dialog)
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
    'ASSEMBLY_ONLY',
    'CHECKPOINT_ENV',
    'CONFIG_OVERRIDES',
    'CTX',
    'GROUP',
    'HAS_MATES',
    'HAS_UNNAMED_MATES',
    'IN_PATTERN',
    'KEY',
    'KEYWORDS',
    'KEY_DELETE_COMPONENT',
    'NEED_COMPONENT',
    'NO_CACHE_ENV',
    'NOT_WRITTEN',
    'OBJECT_NAME',
    'OK_TOOLTIP',
    'TITLE',
    'UNCHANGED',
    'UNNAMED_AT_LINE',
    'VERIFY_FAILED',
    'apply_delete_component_to_window',
    'attach_note_wrap',
    'bind_delete_component',
    'current_assembly',
    'delete_component_command_enabled',
    'delete_component_disabled_reason',
    'emit_delete_component_call',
    'format_exception',
    'instance_rows',
    'note_fn',
    'not_written_message',
    'plan_delete_component',
    'preflight_delete_component',
    'strip_zwsp',
    'unnamed_mate_lines',
    'unwrap_name',
    'wrap_identifier_breaks',
)
