"""
kenforma.ui.product_clear_dimension
===================================
Ctrl+K Clear Dimension… — source adapter. No Qt.

Always appends ``part.clear_dimension('Cut1.wall', 'diameter')`` after
the last top-level statement (end of the script). It does not delete
the original ``.dimension(...)`` line, so earlier reads in the script
still see the dimension. Preview never mutates the live Part; preflight
is ``copy.deepcopy``. After the write, a verify re-run of the edited
source must not still list the chosen dimension.
"""

from __future__ import annotations

import copy
import os
from dataclasses import dataclass

from kenforma.ui.hole_emit import replacement_span
from kenforma.ui.picking import Refusal
from kenforma.ui.rebuild_after_edit import (
    ROLLBACK_EDIT_KEPT,
    run_after_edit,
    show_kept_edit,
    try_roll_back_edit,
)
from kenforma.ui.sketch_emit import SourceEdit, _parse, _part_name
from kenforma.ui.source_undo import apply_replace_spans


KEY_CLEAR_DIMENSION = 'clear_dimension'
TITLE = 'Clear Dimension…'
KEYWORDS = (
    'clear dimension',
    'remove dimension',
    'delete dimension',
    'undeclare dimension',
    'mbd dimension',
)
GROUP = 'Annotate'
CTX = 'part'
CHECKPOINT_ENV = 'KENFORMA_FEATURE_CHECKPOINTS'
OK_TOOLTIP = 'Clear the selected dimension and rebuild.'
OBJECT_NAME = 'clearDimensionDialog'

PART_ONLY = (
    'Clear Dimension works on a part. Open the part file that declares '
    'the dimension.'
)
NEED_DIMENSION = (
    'This part has no declared dimensions. Declare one first: '
    'right-click a named face and choose Declare dimension…, '
    'or press Ctrl+K and type Declare dimension.'
)
VERIFY_FAILED = (
    'The dimension is still declared after {line!r} at line {lineno}. '
    'The edit was rolled back. Delete the declaration by hand in the '
    'editor, or press OK to try again.'
)
UNCHANGED = (
    'The dimension was not cleared: {error} (line {lineno}). '
    'Fix that line, then press OK again.'
)
ADDED_LINE = 'Added {call} at line {lineno}.'
ALSO_CLEARS = 'Also clears: {items}.'


@dataclass(frozen=True)
class ClearDimensionChoice:
    """One combo row: a declared dimension viewed from one of its faces."""

    face_id: str
    kind: str
    face_ids: tuple[str, ...]
    nominal: object = None


def window_is_assembly(window) -> bool:
    result = getattr(window, '_mate_result', None)
    return getattr(result, 'assembly', None) is not None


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


def current_source(window) -> str:
    editor = getattr(window, '_editor', None)
    getter = getattr(editor, 'text', None)
    if callable(getter):
        return str(getter() or '')
    return ''


def clear_dimension_disabled_reason(window) -> str:
    if not window_is_part(window):
        return PART_ONLY
    part = getattr(window, '_last_part', None)
    table = getattr(part, 'dimensions', None) if part is not None else None
    if not table:
        return NEED_DIMENSION
    return ''


def clear_dimension_command_enabled(window) -> bool:
    return not clear_dimension_disabled_reason(window)


def kind_value(kind) -> str:
    value = getattr(kind, 'value', None)
    if value:
        return str(value)
    return str(kind or '')


def kind_title(kind) -> str:
    return kind_value(kind).replace('_', ' ').title()


def _nominal_suffix(nominal) -> str:
    if nominal is None:
        return ''
    try:
        value = float(nominal)
    except (TypeError, ValueError):
        return f' {nominal}'
    if value.is_integer():
        return f' {int(value)}'
    text = f'{value:g}'
    return f' {text}' if text else ''


def dimension_row_label(dimension, face_id: str) -> str:
    """``Diameter — Cut1.wall`` / ``Linear — Box.left (with Box.right) 20``."""
    others = [item for item in (dimension.face_ids or ()) if item != face_id]
    extra = f' (with {", ".join(others)})' if others else ''
    return (
        f'{kind_title(dimension.kind)} — {face_id}{extra}'
        f'{_nominal_suffix(getattr(dimension, "nominal", None))}'
    )


def other_dimension_label(dimension) -> str:
    faces = ', '.join(dimension.face_ids or ())
    return f'{kind_title(dimension.kind)} — {faces}'


def _as_choice(dimension, face_id: str) -> ClearDimensionChoice:
    return ClearDimensionChoice(
        face_id=str(face_id),
        kind=kind_value(dimension.kind),
        face_ids=tuple(dimension.face_ids or ()),
        nominal=getattr(dimension, 'nominal', None),
    )


def unwrap_choice(selection) -> ClearDimensionChoice | None:
    if isinstance(selection, ClearDimensionChoice):
        return selection
    if isinstance(selection, (tuple, list)):
        if not selection:
            return None
        item = selection[0]
        if isinstance(item, ClearDimensionChoice):
            return item
        if isinstance(item, (tuple, list)) and len(item) >= 2:
            face_ids = tuple(item[2]) if len(item) > 2 else (str(item[0]),)
            return ClearDimensionChoice(
                face_id=str(item[0]), kind=kind_value(item[1]),
                face_ids=face_ids)
    return None


def dimension_rows(part) -> tuple[tuple[str, ClearDimensionChoice], ...]:
    """One combo row per ``(DeclaredDimension, face)`` in declaration order."""
    rows = []
    for dimension in getattr(part, 'dimensions', ()) or ():
        for face_id in dimension.face_ids or ():
            rows.append((
                dimension_row_label(dimension, face_id),
                _as_choice(dimension, face_id),
            ))
    return tuple(rows)


def rows_fn(selection_so_far, part=None):
    return dimension_rows(part)


def _same_dimension(dimension, choice: ClearDimensionChoice) -> bool:
    return (
        kind_value(dimension.kind) == choice.kind
        and tuple(dimension.face_ids or ()) == tuple(choice.face_ids)
    )


def _would_drop(dimension, choice: ClearDimensionChoice) -> bool:
    return (
        kind_value(dimension.kind) == choice.kind
        and choice.face_id in (dimension.face_ids or ())
    )


def also_clears_note(part, selection) -> str:
    """Other dimensions the API call would drop, or ``''`` when none."""
    choice = unwrap_choice(selection)
    if part is None or choice is None:
        return ''
    others = [
        other_dimension_label(dimension)
        for dimension in getattr(part, 'dimensions', ()) or ()
        if _would_drop(dimension, choice) and not _same_dimension(dimension, choice)
    ]
    if not others:
        return ''
    return ALSO_CLEARS.format(items=', '.join(others))


def note_fn(selection, part=None) -> str:
    return also_clears_note(part, selection)


def emit_clear_dimension_call(
    face_id: str, kind: str, *, host: str = 'part',
) -> str:
    return f'{host}.clear_dimension({face_id!r}, {kind!r})'


def added_status(call: str, lineno: int) -> str:
    return ADDED_LINE.format(call=call, lineno=lineno)


def verify_failed_message(call: str, lineno: int) -> str:
    return VERIFY_FAILED.format(line=call, lineno=lineno)


def unchanged_message(error: str, lineno: int) -> str:
    text = (error or '').strip() or 'rebuild failed'
    return UNCHANGED.format(error=text, lineno=lineno)


def chosen_still_present(part, choice: ClearDimensionChoice) -> bool:
    if part is None or choice is None:
        return True
    for dimension in getattr(part, 'dimensions', ()) or ():
        if _same_dimension(dimension, choice):
            return True
    return False


def preflight_clear_dimension(part, choice: ClearDimensionChoice) -> str:
    """Empty when deepcopy + ``clear_dimension`` drops the chosen row."""
    if part is None or choice is None:
        return 'the chosen dimension is still declared'
    try:
        clone = copy.deepcopy(part)
        clear = getattr(clone, 'clear_dimension', None)
        if not callable(clear):
            return 'the chosen dimension is still declared'
        clear(choice.face_id, choice.kind)
        if chosen_still_present(clone, choice):
            return 'the chosen dimension is still declared'
    except Exception as exc:
        return str(exc).strip() or 'the chosen dimension is still declared'
    return ''


def plan_clear_dimension(
    source: str, choice: ClearDimensionChoice,
) -> 'SourceEdit | Refusal':
    """Append ``host.clear_dimension`` after the last top-level statement."""
    if choice is None or not choice.face_id or not choice.kind:
        return _refuse(NEED_DIMENSION)
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    host = _part_name(tree) or 'part'
    call = emit_clear_dimension_call(choice.face_id, choice.kind, host=host)
    body = source if (not source or source.endswith('\n')) else source + '\n'
    result = body + call + '\n'
    call_line = body.count('\n') + 1
    return SourceEdit(
        text=result,
        call_line=call_line,
        summary=added_status(call, call_line),
        base=source,
    )


def apply_clear_dimension_to_window(
    window, selection,
) -> 'SourceEdit | Refusal':
    """One write, seam rebuild, then a cache-off verify re-run."""
    if not window_is_part(window):
        refused = _refuse(PART_ONLY)
        _show_window_error(window, refused)
        return refused
    choice = unwrap_choice(selection)
    if choice is None:
        refused = _refuse(NEED_DIMENSION)
        _show_window_error(window, refused)
        return refused
    source = current_source(window)
    part = getattr(window, '_last_part', None)
    edit = plan_clear_dimension(source, choice)
    if isinstance(edit, Refusal):
        _show_window_error(window, edit)
        return edit
    call = emit_clear_dimension_call(
        choice.face_id, choice.kind,
        host=_host_of(source))
    pre = preflight_clear_dimension(part, choice)
    if pre:
        refused = _refuse(unchanged_message(pre, edit.call_line))
        _show_window_error(window, refused)
        return refused
    prior_dirty = bool(getattr(window, '_dirty', False))
    wrote = _write_edit(window, source, edit)
    if not wrote:
        refused = _refuse(unchanged_message('the editor rejected the write',
                                            edit.call_line))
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
    verified = _verify_edited_source(edit.text)
    if verified is None or not getattr(verified, 'success', False):
        error = _first_error(verified) or 'rebuild failed'
        return _roll_back(
            window, source, edit, prior_dirty,
            unchanged_message(error, edit.call_line))
    leftover_part = getattr(verified, 'part', None)
    if leftover_part is None:
        leftover_part = getattr(window, '_last_part', None)
    if chosen_still_present(leftover_part, choice):
        return _roll_back(
            window, source, edit, prior_dirty,
            verify_failed_message(call, edit.call_line))
    go = getattr(getattr(window, '_editor', None), 'go_to_line', None)
    if callable(go) and edit.call_line:
        go(edit.call_line)
    _show_window_ok(window, edit.summary)
    return edit


def bind_clear_dimension(window):
    """Zero-arg palette trigger. Imports the dialog only when fired."""

    def _run():
        from kenforma.ui.product_clear_dialog_base import (
            ClearNote, ComboClearDialog, ComboField, dialog_parent,
            open_clear_dialog,
        )

        def _rows(_so_far):
            return dimension_rows(getattr(window, '_last_part', None))

        def _note(selection):
            text = also_clears_note(
                getattr(window, '_last_part', None), selection)
            if not text:
                return ''
            return ClearNote(text, informational=True)

        reason = clear_dimension_disabled_reason(window)
        dialog = ComboClearDialog(
            dialog_parent(window),
            window=window,
            object_name=OBJECT_NAME,
            title=TITLE,
            fields=(ComboField('Dimension', 'Dimension', _rows),),
            note_fn=_note,
            apply_fn=apply_clear_dimension_to_window,
            ok_tooltip=OK_TOOLTIP,
        )
        if window is not None:
            window._clear_dimension_dialog = dialog
        open_clear_dialog(window, dialog, disabled_reason=reason)
        return dialog

    return _run


def _host_of(source: str) -> str:
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return 'part'
    return _part_name(tree) or 'part'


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


def _verify_edited_source(text: str):
    """Re-run the edited source with checkpoints off. Restore the env."""
    from kenforma.runner import KenformaRunner

    present = CHECKPOINT_ENV in os.environ
    previous = os.environ.get(CHECKPOINT_ENV)
    os.environ[CHECKPOINT_ENV] = '0'
    try:
        return KenformaRunner().run_source(text)
    finally:
        if present:
            os.environ[CHECKPOINT_ENV] = previous
        else:
            os.environ.pop(CHECKPOINT_ENV, None)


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
    return Refusal((message or '').strip() or UNCHANGED.format(
        error='rebuild failed', lineno=0))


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
    'CTX',
    'ClearDimensionChoice',
    'GROUP',
    'KEY_CLEAR_DIMENSION',
    'KEYWORDS',
    'NEED_DIMENSION',
    'OBJECT_NAME',
    'OK_TOOLTIP',
    'PART_ONLY',
    'TITLE',
    'UNCHANGED',
    'VERIFY_FAILED',
    'also_clears_note',
    'apply_clear_dimension_to_window',
    'bind_clear_dimension',
    'chosen_still_present',
    'clear_dimension_command_enabled',
    'clear_dimension_disabled_reason',
    'dimension_row_label',
    'dimension_rows',
    'emit_clear_dimension_call',
    'note_fn',
    'plan_clear_dimension',
    'preflight_clear_dimension',
    'rows_fn',
    'unwrap_choice',
)
