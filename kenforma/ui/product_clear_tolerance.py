"""
kenforma.ui.product_clear_tolerance
===================================
Ctrl+K Clear Tolerance… — source adapter. No Qt.

Always appends ``part.clear_tolerance(...)`` after the last top-level
statement. It does not delete the original ``.tolerance(...)`` line, so
earlier reads in the script (for example PMI export) still see the
cleared tolerance. Preview never mutates the live Part; verify re-runs
the edited source and refuses if the chosen row is still declared.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from kenforma.ui.dimension_drag import format_magnitude
from kenforma.ui.picking import Refusal
from kenforma.ui.rebuild_after_edit import (
    ROLLBACK_EDIT_KEPT,
    run_after_edit,
    show_kept_edit,
    try_roll_back_edit,
)
from kenforma.ui.sketch_emit import SourceEdit, _parse, _part_name
from kenforma.ui.tolerance_emit import _characteristic_name


KEY_CLEAR_TOLERANCE = 'clear_tolerance'
TITLE_CLEAR_TOLERANCE = 'Clear Tolerance…'
CLEAR_TOLERANCE_STEM = 'clear'
CLEAR_TOLERANCE_KEYWORDS = (
    'clear tolerance',
    'remove tolerance',
    'untolerance',
    'delete tolerance',
    'gd&t',
    'feature control frame',
)
CLEAR_TOLERANCE_GROUP = 'Annotate'
CLEAR_TOLERANCE_CONTEXTS = frozenset(('part',))
EVERY_ON_FACE_LABEL = 'Every tolerance on this face'

PART_ONLY = (
    'Clear Tolerance works on a part. Open the part file that declares '
    'the tolerance.'
)
NEED_TOLERANCE = (
    'This part has no geometric tolerances. Declare one first '
    '(right-click a named face, Declare tolerance…).'
)
CHECKPOINT_ENV = 'KENFORMA_FEATURE_CHECKPOINTS'
NO_CACHE_ENV = 'KENFORMA_NO_CACHE'
UNCHANGED = (
    'The tolerance was not cleared: {error}. The edit was rolled back. '
    'Close this dialog, then reopen Clear Tolerance…'
)
NOT_WRITTEN = (
    'The tolerance was not cleared: {error}. Nothing was written. '
    'Close this dialog, then reopen Clear Tolerance…'
)
LEFTOVER = (
    '{name} on {face} is still declared after line {line}. The edit was '
    'rolled back. Check how {face} declares {name} in the editor, then '
    'reopen Clear Tolerance…'
)
LEFTOVER_PREVIEW = (
    '{name} on {face} would still be declared. Nothing was written. '
    'Check how {face} declares {name} in the editor, then reopen '
    'Clear Tolerance…'
)
NEED_ROW = 'Choose a tolerance to clear.'


@dataclass(frozen=True)
class ClearToleranceSpec:
    """One Clear Tolerance… request: a face, and optionally one characteristic."""

    face_id: str
    characteristic: object = None
    every: bool = False


def characteristic_display_name(characteristic) -> str:
    """Title-cased Y14.5 name (``FLATNESS`` → ``Flatness``)."""
    name = getattr(characteristic, 'name', None) or str(characteristic)
    return str(name).replace('_', ' ').title()


def tolerance_row_label(tolerance) -> str:
    """One combo row: ``Box.top — Flatness 0.05``."""
    value = getattr(tolerance.zone, 'value', tolerance.zone)
    return (
        f'{tolerance.face_id} — '
        f'{characteristic_display_name(tolerance.characteristic)} '
        f'{format_magnitude(float(value))}'
    )


def list_tolerance_rows(part) -> tuple:
    """``(label, face_id, characteristic)`` in declaration order."""
    if part is None:
        return ()
    return tuple(
        (tolerance_row_label(item), item.face_id, item.characteristic)
        for item in getattr(part, 'tolerances', ()) or ()
    )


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
    """True when this window is a part document, not an assembly or drawing."""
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


def clear_tolerance_disabled_reason(window) -> str:
    """Grey-row sentence. Empty when the command can run."""
    if not window_is_part(window):
        return PART_ONLY
    part = getattr(window, '_last_part', None)
    table = getattr(part, 'tolerances', None) if part is not None else None
    if not table:
        return NEED_TOLERANCE
    return ''


def clear_tolerance_command_enabled(window) -> bool:
    return not clear_tolerance_disabled_reason(window)


def current_source(window) -> str:
    editor = getattr(window, '_editor', None)
    getter = getattr(editor, 'text', None)
    if callable(getter):
        return str(getter() or '')
    return ''


def emit_clear_tolerance_call(
    spec: ClearToleranceSpec,
    *,
    host: str = 'part',
) -> str:
    """One ``part.clear_tolerance(...)`` statement."""
    face = spec.face_id
    if spec.every or spec.characteristic is None:
        return f'{host}.clear_tolerance({face!r})'
    token = _characteristic_token(spec.characteristic)
    return f'{host}.clear_tolerance({face!r}, Characteristic.{token})'


def added_status(
    spec: ClearToleranceSpec,
    line: int,
    *,
    host: str = 'part',
) -> str:
    """Status-bar copy quoting the written call."""
    return f'Added {emit_clear_tolerance_call(spec, host=host)} at line {line}.'


def leftover_message(part, spec: ClearToleranceSpec, line: int, *,
                     written: bool = True) -> str:
    """Empty when the chosen rows are gone; else names the leftover line."""
    remaining = _chosen_still_present(part, spec)
    if not remaining:
        return ''
    face, characteristic = remaining[0]
    name = characteristic_display_name(characteristic)
    template = LEFTOVER if written else LEFTOVER_PREVIEW
    return template.format(name=name, face=face, line=line)


def unchanged_message(error: str) -> str:
    text = (error or '').strip() or 'rebuild failed'
    return UNCHANGED.format(error=text)


def not_written_message(error: str) -> str:
    text = (error or '').strip() or 'rebuild failed'
    return NOT_WRITTEN.format(error=text)


def summary_for(spec: ClearToleranceSpec) -> str:
    if spec.every or spec.characteristic is None:
        return f'Cleared every tolerance on {spec.face_id}'
    return (
        f'Cleared {characteristic_display_name(spec.characteristic)} '
        f'on {spec.face_id}'
    )


def plan_clear_tolerance(
    source: str,
    spec: ClearToleranceSpec,
) -> 'SourceEdit | Refusal':
    """Append ``clear_tolerance`` after the last top-level statement."""
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    owner = _part_name(tree)
    if owner is None:
        return Refusal(PART_ONLY)
    text = source
    parsed = tree
    if not spec.every and spec.characteristic is not None:
        from kenforma.ui.suggest_insert import _ensure_imports
        names = ['Characteristic']
        text, parsed, _line, _summary = _ensure_imports(text, parsed, names)
        if not hasattr(parsed, 'body'):
            return _refuse_preview(
                'adding the annotation import left the file unreadable')
    call = emit_clear_tolerance_call(spec, host=owner)
    after = _last_top_level_line(parsed)
    lines = text.split('\n')
    if after <= 0:
        after = len(lines)
    new = [call]
    if after > 0 and after <= len(lines) and lines[after - 1].strip():
        new = [''] + new
    out = lines[:after] + new + lines[after:]
    call_line = after + 1 + (1 if new and new[0] == '' else 0)
    result = '\n'.join(out)
    if source.endswith('\n') and not result.endswith('\n'):
        result += '\n'
    elif text.endswith('\n') and not result.endswith('\n'):
        result += '\n'
    return SourceEdit(
        text=result,
        call_line=call_line,
        summary=summary_for(spec),
        base=source,
    )


def preflight_clear_tolerance(
    source: str,
    spec: ClearToleranceSpec,
) -> str:
    """Re-run the edited source. Empty when the chosen rows are gone."""
    edit = apply_clear_tolerance(source, spec)
    if isinstance(edit, Refusal):
        return str(edit)
    return ''


def apply_clear_tolerance(
    source: str,
    spec: ClearToleranceSpec,
) -> 'SourceEdit | Refusal':
    """Plan the append, re-run, and refuse if the target is still declared."""
    edit = plan_clear_tolerance(source, spec)
    if isinstance(edit, Refusal):
        return edit
    result = _preview_run(edit.text, use_cache=False)
    refused = _verify_run(result, spec, edit.call_line)
    if refused:
        return refused
    return edit


def apply_clear_tolerance_to_window(
    window, spec: ClearToleranceSpec,
) -> 'SourceEdit | Refusal':
    """One ``_replace_feature_source`` write, then one rebuild, then verify."""
    if not window_is_part(window):
        refused = Refusal(PART_ONLY)
        _show_window_error(window, refused)
        return refused
    source = current_source(window)
    tree = _parse(source)
    owner = 'part'
    if not isinstance(tree, Refusal):
        owner = _part_name(tree) or 'part'
    edit = plan_clear_tolerance(source, spec)
    if isinstance(edit, Refusal):
        _show_window_error(window, edit)
        return edit
    prior_dirty = bool(getattr(window, '_dirty', False))
    replace_fn = getattr(window, '_replace_feature_source', None)
    if not callable(replace_fn):
        refused = Refusal(not_written_message(
            'this window cannot edit the script'))
        _show_window_error(window, refused)
        return refused
    ok = replace_fn(edit.text, label=edit.summary)
    if not ok:
        refused = Refusal(not_written_message(
            'the editor rejected the write'))
        _show_window_error(window, refused)
        return refused
    if hasattr(window, '_dirty'):
        window._dirty = True
    update = getattr(window, '_update_title', None)
    if callable(update):
        update()
    outcome = run_after_edit(window)
    if outcome.should_roll_back:
        return _roll_back_window(
            window, source, edit, prior_dirty,
            Refusal(unchanged_message(outcome.message)))
    leftover = leftover_message(
        getattr(window, '_last_part', None), spec, edit.call_line,
        written=True)
    if leftover:
        return _roll_back_window(
            window, source, edit, prior_dirty, Refusal(leftover))
    go = getattr(getattr(window, '_editor', None), 'go_to_line', None)
    if callable(go) and edit.call_line:
        go(edit.call_line)
    _show_window_ok(window, added_status(spec, edit.call_line, host=owner))
    return edit


def bind_clear_tolerance(window):
    """Zero-arg palette trigger. Imports the dialog only when fired."""

    def _run():
        from kenforma.ui.product_clear_tolerance_dialog import (
            open_clear_tolerance_dialog,
        )
        open_clear_tolerance_dialog(window)
    return _run


def _last_top_level_line(tree) -> int:
    """1-based end line of the last top-level statement."""
    body = getattr(tree, 'body', None) or ()
    if not body:
        return 0
    node = body[-1]
    return int(getattr(node, 'end_lineno', None) or node.lineno)


def _chosen_still_present(part, spec: ClearToleranceSpec) -> tuple:
    if part is None or spec is None:
        return ((spec.face_id, spec.characteristic),)
    rows = tuple(getattr(part, 'tolerances', ()) or ())
    want_face = spec.face_id
    if spec.every or spec.characteristic is None:
        return tuple(
            (item.face_id, item.characteristic)
            for item in rows if item.face_id == want_face
        )
    token = _characteristic_token(spec.characteristic)
    found = []
    for item in rows:
        if item.face_id != want_face:
            continue
        if item.characteristic is spec.characteristic:
            found.append((item.face_id, item.characteristic))
            continue
        if _characteristic_token(item.characteristic) == token:
            found.append((item.face_id, item.characteristic))
    return tuple(found)


def _verify_run(result, spec: ClearToleranceSpec, call_line: int):
    if result is None or not getattr(result, 'success', False):
        errors = []
        for item in list(getattr(result, 'errors', None) or ()):
            text = str(item).strip() if item is not None else ''
            if text:
                errors.append(text)
        detail = errors[0] if errors else 'rebuild failed'
        return _refuse_preview(detail)
    leftover = leftover_message(
        getattr(result, 'part', None), spec, call_line, written=False)
    if leftover:
        return Refusal(leftover)
    return None


def _preview_run(text, *, use_cache: bool = False):
    """Re-run the edited source with cache and checkpoints off. Restore env."""
    from kenforma.runner import KenformaRunner

    keys = (CHECKPOINT_ENV, NO_CACHE_ENV)
    present = {key: key in os.environ for key in keys}
    previous = {key: os.environ.get(key) for key in keys}
    try:
        if not use_cache:
            os.environ[CHECKPOINT_ENV] = '0'
            os.environ[NO_CACHE_ENV] = '1'
        return KenformaRunner().run_source(text)
    finally:
        for key in keys:
            if present[key]:
                os.environ[key] = previous[key]
            else:
                os.environ.pop(key, None)


def _roll_back_window(window, source, edit, prior_dirty, refused):
    restored = try_roll_back_edit(
        window, source, edit.text,
        prior_dirty=prior_dirty, rebuild=True)
    if not restored:
        kept = Refusal(ROLLBACK_EDIT_KEPT, refused.fix or str(refused))
        show_kept_edit(window, kept)
        return kept
    _show_window_error(window, refused)
    return refused


def _characteristic_token(value) -> str:
    if value is None:
        return ''
    name = getattr(value, 'name', None)
    if name:
        return str(name).upper()
    parsed = _characteristic_name(value) if not isinstance(value, str) else ''
    if parsed:
        return parsed
    text = str(value).strip()
    if '.' in text:
        text = text.rsplit('.', 1)[-1]
    return text.upper()


def _refuse_preview(detail: str) -> Refusal:
    return Refusal(not_written_message(detail))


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
    'CHECKPOINT_ENV',
    'CLEAR_TOLERANCE_CONTEXTS',
    'CLEAR_TOLERANCE_GROUP',
    'CLEAR_TOLERANCE_KEYWORDS',
    'CLEAR_TOLERANCE_STEM',
    'ClearToleranceSpec',
    'EVERY_ON_FACE_LABEL',
    'KEY_CLEAR_TOLERANCE',
    'LEFTOVER',
    'LEFTOVER_PREVIEW',
    'NEED_ROW',
    'NEED_TOLERANCE',
    'NO_CACHE_ENV',
    'NOT_WRITTEN',
    'PART_ONLY',
    'TITLE_CLEAR_TOLERANCE',
    'UNCHANGED',
    'added_status',
    'apply_clear_tolerance',
    'apply_clear_tolerance_to_window',
    'bind_clear_tolerance',
    'clear_tolerance_command_enabled',
    'clear_tolerance_disabled_reason',
    'current_source',
    'emit_clear_tolerance_call',
    'leftover_message',
    'list_tolerance_rows',
    'not_written_message',
    'plan_clear_tolerance',
    'preflight_clear_tolerance',
    'summary_for',
    'tolerance_row_label',
    'unchanged_message',
)
