"""
kenforma.ui.product_clear_datum
===============================
Ctrl+K Clear Datum… — source adapter. No Qt.

Always appends ``part.clear_datum('A')`` after the last top-level
statement (end of the script). Preview never mutates the live Part;
preflight is ``copy.deepcopy``. After the write, the rebuilt part must
not still list that letter or its targets.
"""

from __future__ import annotations

import copy
from kenforma.ui.picking import Refusal
from kenforma.ui.rebuild_after_edit import (
    ROLLBACK_EDIT_KEPT,
    run_after_edit,
    show_kept_edit,
    try_roll_back_edit,
)
from kenforma.ui.sketch_emit import SourceEdit, _parse, _part_name


KEY_CLEAR_DATUM = 'clear_datum'
TITLE = 'Clear Datum…'
KEYWORDS = (
    'clear datum', 'remove datum', 'delete datum', 'undeclare datum', 'datum',
)
GROUP = 'Annotate'
CTX = 'part'

PART_ONLY = (
    'Clear Datum works on a part. Open the part file that declares the datum.'
)
NEED_DATUM = (
    'This part has no datums. Mark a face as a datum first '
    '(right-click a named face, Mark as datum…).'
)
UNCHANGED = 'The datum was not cleared.'
ADDED_LINE = 'Added {call} at line {line}.'
REBUILD_FAILED = (
    'The datum was not cleared. {call} at line {line} did not rebuild. {error}'
)
STILL_PRESENT = (
    'The datum was not cleared. {call} at line {line} did not remove '
    'datum {letter}.'
)
TARGETS_LEFT = (
    'The datum was not cleared. {call} at line {line} did not remove '
    'the datum target(s) for {letter}.'
)
CLEAR_DATUM_CALL = '{host}.clear_datum({letter!r})'
DATUM_COMBO_LABEL = '{letter} — {face}'
TARGETS_NOTE = 'Also clears {count} datum target(s) on {face}: {labels}'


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


def current_source(window) -> str:
    editor = getattr(window, '_editor', None)
    getter = getattr(editor, 'text', None)
    if callable(getter):
        return str(getter() or '')
    return ''


def clear_datum_disabled_reason(window) -> str:
    if window is None:
        return PART_ONLY
    if window_is_drawing(window) or window_is_assembly(window):
        return PART_ONLY
    part = getattr(window, '_last_part', None)
    datums = getattr(part, 'datums', None) if part is not None else None
    if not datums:
        return NEED_DATUM
    return ''


def clear_datum_command_enabled(window) -> bool:
    return not clear_datum_disabled_reason(window)


def letter_key(letter: str) -> str:
    """Same normalisation as ``Part.clear_datum``: strip + upper."""
    return str(letter or '').strip().upper()


def datum_combo_label(letter: str, face: str) -> str:
    return DATUM_COMBO_LABEL.format(letter=letter, face=face)


def datum_rows(part) -> tuple[tuple[str, str], ...]:
    table = getattr(part, 'datums', None) or {}
    rows = []
    for key, datum in table.items():
        letter = letter_key(getattr(datum, 'letter', None) or key)
        face = str(getattr(datum, 'face_id', '') or '')
        rows.append((letter, face))
    rows.sort(key=lambda item: item[0])
    return tuple(rows)


def targets_for_letter(part, letter: str) -> tuple:
    key = letter_key(letter)
    found = []
    for target in getattr(part, 'datum_targets', ()) or ():
        if letter_key(getattr(target, 'letter', '')) == key:
            found.append(target)
    found.sort(key=lambda item: (
        str(getattr(item, 'face_id', '') or ''),
        int(getattr(item, 'index', 0)),
    ))
    return tuple(found)


def targets_note(part, letter: str) -> str:
    matching = targets_for_letter(part, letter)
    if not matching:
        return ''
    by_face: dict[str, list[str]] = {}
    for target in matching:
        face = str(getattr(target, 'face_id', '') or '')
        label = getattr(target, 'label', None) or (
            f'{letter_key(getattr(target, "letter", letter))}'
            f'{int(getattr(target, "index", 0))}'
        )
        by_face.setdefault(face, []).append(str(label))
    bits = [
        TARGETS_NOTE.format(
            count=len(labels), face=face, labels=', '.join(labels))
        for face, labels in by_face.items()
    ]
    return '; '.join(bits)


def _characteristic_title(tol) -> str:
    char = getattr(tol, 'characteristic', None)
    name = getattr(char, 'name', None)
    if not name:
        name = str(char or 'geometric')
    return str(name).replace('_', ' ').title()


def _join_en(items: list[str]) -> str:
    if not items:
        return ''
    if len(items) == 1:
        return items[0]
    if len(items) == 2:
        return f'{items[0]} and {items[1]}'
    return f'{", ".join(items[:-1])}, and {items[-1]}'


def used_by_tolerance_message(letter: str, tolerances) -> str:
    """Name each citing tolerance; tell the user to clear the whole frame."""
    key = letter_key(letter)
    if not key:
        return ''
    hits = []
    for tol in tolerances or ():
        if key not in _tolerance_letters(tol):
            continue
        face = str(getattr(tol, 'face_id', '') or '')
        hits.append(f'the {_characteristic_title(tol)} tolerance on {face}')
    if not hits:
        return ''
    joined = _join_en(hits)
    if len(hits) == 1:
        return (
            f'Datum {key} is used by {joined}. '
            f'Clear that tolerance first, then clear the datum.'
        )
    return (
        f'Datum {key} is used by {joined}. '
        f'Clear those tolerances first, then clear the datum.'
    )


def preflight_clear_datum(part, letter: str) -> str:
    """Refuse when a tolerance cites the letter, or deepcopy fails closed."""
    key = letter_key(letter)
    if part is None or not key:
        return UNCHANGED
    used = used_by_tolerance_message(key, getattr(part, 'tolerances', ()) or ())
    if used:
        return used
    try:
        clone = copy.deepcopy(part)
        clear = getattr(clone, 'clear_datum', None)
        if not callable(clear):
            return UNCHANGED
        clear(key)
        leftover = remaining_after_clear(clone, key, call='clear_datum', line=0)
        if leftover:
            return leftover
    except Exception as exc:
        text = str(exc).strip()
        return f'{UNCHANGED} {text}'.strip() if text else UNCHANGED
    return ''


def remaining_after_clear(part, letter: str, *, call: str, line: int) -> str:
    """Empty when ``letter`` and its targets are gone. Fail closed."""
    key = letter_key(letter)

    def _msg(template: str) -> str:
        if line:
            return template.format(call=call, line=line, letter=key)
        return UNCHANGED

    if part is None:
        return _msg(STILL_PRESENT)
    table = getattr(part, 'datums', None) or {}
    if key in table:
        return _msg(STILL_PRESENT)
    for target in getattr(part, 'datum_targets', ()) or ():
        if letter_key(getattr(target, 'letter', '')) == key:
            return _msg(TARGETS_LEFT)
    return ''


def added_line_message(call: str, line: int) -> str:
    return ADDED_LINE.format(call=call, line=line)


def rebuild_failed_message(call: str, line: int, error: str) -> str:
    text = (error or '').strip() or UNCHANGED
    return REBUILD_FAILED.format(call=call, line=line, error=text)


def emit_clear_datum_call(letter: str, *, host: str = 'part') -> str:
    return CLEAR_DATUM_CALL.format(host=host, letter=letter_key(letter))


def apply_clear_datum(
    source: str,
    letter: str,
    *,
    part=None,
) -> 'SourceEdit | Refusal':
    """Append ``host.clear_datum`` after the last top-level statement."""
    key = letter_key(letter)
    if not key:
        return _refuse(NEED_DATUM)
    pre = preflight_clear_datum(part, key)
    if pre:
        return _refuse(pre)
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    host = _part_name(tree) or 'part'
    return _append_clear_call(source, host, key)


def apply_clear_datum_to_window(window, letter: str) -> 'SourceEdit | Refusal':
    """One ``_replace_feature_source`` write, rebuild, then verify."""
    if window_is_drawing(window) or window_is_assembly(window):
        refused = _refuse(PART_ONLY)
        _show_window_error(window, refused)
        return refused
    source = current_source(window)
    part = getattr(window, '_last_part', None)
    edit = apply_clear_datum(source, letter, part=part)
    if isinstance(edit, Refusal):
        _show_window_error(window, edit)
        return edit
    replace_fn = getattr(window, '_replace_feature_source', None)
    if not callable(replace_fn):
        refused = _refuse(UNCHANGED)
        _show_window_error(window, refused)
        return refused
    prior_dirty = bool(getattr(window, '_dirty', False))
    if not replace_fn(edit.text, label=edit.summary):
        refused = _refuse(UNCHANGED)
        _show_window_error(window, refused)
        return refused
    update = getattr(window, '_update_title', None)
    if callable(update):
        update()
    call = edit.text.rstrip('\n').split('\n')[-1]
    line = edit.call_line
    outcome = run_after_edit(window)
    if outcome.should_roll_back:
        return _roll_back(
            window, source, edit.text, prior_dirty,
            rebuild_failed_message(call, line, outcome.message),
            kept_message=outcome.message)
    leftover = remaining_after_clear(
        getattr(window, '_last_part', None), letter, call=call, line=line)
    if leftover:
        return _roll_back(
            window, source, edit.text, prior_dirty, leftover)
    go = getattr(getattr(window, '_editor', None), 'go_to_line', None)
    if callable(go) and line:
        go(line)
    _show_window_status(window, edit.summary)
    return edit


def bind_clear_datum(window):
    """Zero-arg palette trigger. Imports the dialog only when fired."""

    def _run():
        from kenforma.ui.product_clear_datum_dialog import (
            open_clear_datum_dialog,
        )
        open_clear_datum_dialog(window)
    return _run


def _append_clear_call(source: str, host: str, letter: str) -> SourceEdit:
    """Append after the last top-level statement — the end of the script."""
    call = emit_clear_datum_call(letter, host=host)
    body = source if (not source or source.endswith('\n')) else source + '\n'
    result = body + call + '\n'
    call_line = body.count('\n') + 1
    return SourceEdit(
        text=result,
        call_line=call_line,
        summary=added_line_message(call, call_line),
        base=source,
    )


def _tolerance_letters(tol) -> set[str]:
    found: set[str] = set()
    for refs in (
        getattr(tol, 'datums', ()) or (),
        getattr(tol, 'composite_datums', ()) or (),
    ):
        for item in refs:
            letter = getattr(item, 'letter', None)
            if letter is None and isinstance(item, str):
                letter = item
            key = letter_key(letter or '')
            if key:
                found.add(key)
    return found


def _roll_back(window, before, after, prior_dirty, message, *,
               kept_message=None):
    restored = try_roll_back_edit(
        window, before, after, prior_dirty=prior_dirty, rebuild=True)
    if not restored:
        refused = Refusal(ROLLBACK_EDIT_KEPT, kept_message or message)
        show_kept_edit(window, refused)
        return refused
    refused = _refuse(message)
    _show_window_error(window, refused)
    return refused


def _refuse(message: str) -> Refusal:
    text = (message or '').strip() or UNCHANGED
    return Refusal(text)


def _show_window_error(window, refused: Refusal) -> None:
    _show_window_status(window, str(refused), error=True)


def _show_window_status(window, text: str, *, error: bool = False) -> None:
    bar = getattr(window, '_statusbar', None)
    if error:
        show = getattr(bar, 'show_error', None)
        if callable(show):
            show(text)
        return
    show = getattr(bar, 'show_message', None)
    if callable(show):
        show(text)
        return
    show = getattr(bar, 'show_error', None)
    if callable(show):
        show(text)
