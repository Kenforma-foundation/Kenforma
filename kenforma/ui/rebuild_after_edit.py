"""
kenforma.ui.rebuild_after_edit
==============================
Did the rebuild after a source write succeed?

Dialogs that write the editor and then rebuild used to call
``MainWindow._run_now_after_edit``, which returns ``None`` on every
path and swallows exceptions inside ``_run``. Rollbacks that waited
for a False / a failed ``RunResult`` / an exception never fired, and
a failed rebuild committed. This module is the window-level seam
those callers share: it watches ``run_result_ready``, the in-progress
flag, and the editor buffer, and it restores a write without marking
a previously-dirty document clean.

Qt is optional at import. MainWindow is not imported here; the
callers already hold the window. Not a public API.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass


REBUILD_STOPPED = 'The rebuild stopped with an error before it finished.'
REBUILD_BUSY = 'Another rebuild is still running. This edit was not rebuilt.'
REBUILD_NO_HOST = 'This window cannot rebuild the part.'

_LOG = logging.getLogger(__name__)
ROLLBACK_RESTORE_RAISED = 'Rollback could not restore the editor buffer.'
ROLLBACK_REBUILD_RAISED = 'Rollback restored the buffer, but its rebuild raised.'
ROLLBACK_EDIT_KEPT = (
    'Use Undo (Ctrl+Z) before saving. The part did not rebuild, and '
    'the change could not be taken back out of the editor.')

_BUILT = 'built'
_FAILED = 'failed'
_NOT_RUN = 'not_run'
_SUPERSEDED = 'superseded'


@dataclass(frozen=True)
class RebuildOutcome:
    """One rebuild-after-edit attempt."""

    state: str
    result: object | None
    message: str

    @property
    def ok(self) -> bool:
        return self.state == _BUILT

    @property
    def should_roll_back(self) -> bool:
        return self.state in (_FAILED, _NOT_RUN)


def run_after_edit(window) -> RebuildOutcome:
    """Rebuild after a source write and report whether it landed.

    Real windows expose ``run_result_ready.connect``. Fake hosts used
    by panel tests do not: they still call ``_run_now_after_edit`` and
    stash the runner result on ``_last_run`` / ``_mate_result``.
    """
    run = getattr(window, '_run_now_after_edit', None)
    if not callable(run):
        return RebuildOutcome(_FAILED, None, REBUILD_NO_HOST)

    signal = getattr(window, 'run_result_ready', None)
    connect = getattr(signal, 'connect', None) if signal is not None else None
    if callable(connect):
        return _run_real_window(window, run, signal, connect)
    return _run_fake_host(window, run)


def roll_back_edit(
        window, before: str, after: str, *, prior_dirty: bool,
        rebuild: bool = True) -> None:
    """Restore ``before`` without a new undo entry or a Save.

    Consumes the matching feature-source command when its ``.after``
    equals ``after`` (so Ctrl+Z does not resurrect the failed write)
    and clears that stack's redo so Redo cannot bring it back.
    Otherwise ``setText(before)``. ``textChanged`` re-dirties, so
    ``_dirty`` is restored *after* the buffer write. ``rebuild=True``
    runs ``_run_now_after_edit`` once so the live model matches;
    this function does not call ``run_after_edit`` and does not
    roll back again.
    """
    try:
        _restore_buffer(window, before, after)
    except Exception:
        _LOG.warning(ROLLBACK_RESTORE_RAISED, exc_info=True)
        raise
    if getattr(window, '_source', None) == after:
        window._source = before
    window._dirty = prior_dirty
    update = getattr(window, '_update_title', None)
    if callable(update):
        update()
    if not rebuild:
        return
    run = getattr(window, '_run_now_after_edit', None)
    if callable(run):
        try:
            run()
        except Exception:
            _LOG.warning(ROLLBACK_REBUILD_RAISED, exc_info=True)
            raise


def try_roll_back_edit(
        window, before: str, after: str, *, prior_dirty: bool,
        rebuild: bool = True) -> bool:
    """Call ``roll_back_edit`` and swallow a raise it already logged.

    Returns False when restore raised (the rejected edit is still in
    the editor). Returns True when restore succeeded, including when
    the follow-up rebuild raised.
    """
    try:
        roll_back_edit(
            window, before, after, prior_dirty=prior_dirty, rebuild=rebuild)
    except Exception:
        editor = getattr(window, '_editor', None)
        text_fn = getattr(editor, 'text', None)
        current = text_fn() if callable(text_fn) else None
        return current == before
    return True


def show_kept_edit(window, refused) -> None:
    """Show the kept-edit sentence and elide it like Library (#3923).

    Tooltip is the full sentence, including the kernel reason.
    """
    bar = getattr(window, '_statusbar', None)
    show = getattr(bar, 'show_error', None)
    message = str(refused)
    if callable(show):
        show(message)
    label = getattr(bar, '_msg_label', None) if bar is not None else None
    if label is None:
        return
    from kenforma.ui.product_library import _install_library_status_elide
    shown = str(label.text() or '')
    _install_library_status_elide(label, shown, message, bar=bar)


def _run_real_window(window, run, signal, connect) -> RebuildOutcome:
    if getattr(window, '_run_in_progress', False):
        return RebuildOutcome(_NOT_RUN, None, REBUILD_BUSY)

    editor = getattr(window, '_editor', None)
    text_fn = getattr(editor, 'text', None)
    before = text_fn() if callable(text_fn) else ''
    held = []

    def _capture(result):
        held.append(result)

    connect(_capture)
    try:
        try:
            run()
        except Exception as exc:
            return RebuildOutcome(_FAILED, None, str(exc) or REBUILD_STOPPED)
    finally:
        disconnect = getattr(signal, 'disconnect', None)
        if callable(disconnect):
            try:
                disconnect(_capture)
            except (TypeError, RuntimeError, ValueError):
                pass

    current = text_fn() if callable(text_fn) else before
    # A result emitted for a buffer that moved on is the previous
    # source; MainWindow re-runs. Prefer superseded over that result.
    if current != before:
        return RebuildOutcome(_SUPERSEDED, None, '')
    if held:
        return _from_result(held[-1])
    return RebuildOutcome(_FAILED, None, REBUILD_STOPPED)


def _run_fake_host(window, run) -> RebuildOutcome:
    try:
        value = run()
    except Exception as exc:
        return RebuildOutcome(_FAILED, None, str(exc) or REBUILD_STOPPED)
    if value is False:
        return RebuildOutcome(_FAILED, None, REBUILD_STOPPED)
    if hasattr(value, 'success'):
        return _from_result(value)
    found = getattr(window, '_last_run', None)
    if found is None:
        found = getattr(window, '_mate_result', None)
    if found is None:
        return RebuildOutcome(_BUILT, None, '')
    return _from_result(found)


def _from_result(result) -> RebuildOutcome:
    if getattr(result, 'success', False):
        return RebuildOutcome(_BUILT, result, '')
    message = REBUILD_STOPPED
    for item in list(getattr(result, 'errors', None) or ()):
        text = str(item).strip() if item is not None else ''
        if text:
            message = str(item)
            break
    return RebuildOutcome(_FAILED, result, message)


def _feature_undo_stack(window):
    getter = getattr(window, '_feature_source_undo', None)
    marked = getter() if callable(getter) else None
    if callable(getattr(marked, 'peek_undo', None)):
        return marked
    stack = getattr(window, '_source_undo', None)
    if callable(getattr(stack, 'peek_undo', None)):
        return stack
    return marked


def _restore_buffer(window, before: str, after: str) -> None:
    editor = getattr(window, '_editor', None)
    stack = _feature_undo_stack(window)
    peek = getattr(stack, 'peek_undo', None)
    command = peek() if callable(peek) else None
    text_fn = getattr(editor, 'text', None)
    current = text_fn() if callable(text_fn) else None
    if (
        command is not None
        and getattr(command, 'after', None) == after
        and current == after
    ):
        take = getattr(stack, 'undo', None)
        step = getattr(editor, 'undo', None)
        if callable(take) and callable(step):
            taken = take()
            step()
            now = text_fn() if callable(text_fn) else None
            want = getattr(command, 'before', before)
            if now == want or now == before:
                _clear_failed_redo(stack, after)
                return
            put_back = getattr(stack, 'redo', None)
            if callable(put_back) and taken is not None:
                put_back()
    set_text = getattr(editor, 'setText', None)
    if callable(set_text):
        set_text(before)
    _discard_failed_command(stack, after)


def _clear_failed_redo(stack, after: str) -> None:
    """Drop the failed write from redo. Leaves earlier undo entries.

    ``SourceUndoStack.undo()`` parks the command on redo. After a
    feature write, that stack's redo is only this command (``push``
    already cleared it). ``clear_redo()`` removes it; earlier undo
    entries stay.
    """
    peek = getattr(stack, 'peek_redo', None)
    command = peek() if callable(peek) else None
    if command is None or getattr(command, 'after', None) != after:
        return
    clear = getattr(stack, 'clear_redo', None)
    if callable(clear):
        clear()


def _discard_failed_command(stack, after: str) -> None:
    """If the failed write is still on undo, take it and clear redo."""
    peek = getattr(stack, 'peek_undo', None)
    command = peek() if callable(peek) else None
    if command is not None and getattr(command, 'after', None) == after:
        take = getattr(stack, 'undo', None)
        if callable(take):
            take()
    _clear_failed_redo(stack, after)
