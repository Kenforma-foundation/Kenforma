"""Undo/redo error-panel re-sync: when a Run may save.

#3063 added a re-run flag (Ctrl+Z during a live Run) and a no-save
flag (an undo-triggered Run does not write when Auto is off). The
no-save flag is consumed at the start of ``_run``. If a flush hits
``_run`` while another Run is still live, the early return must not
eat that intent — the deferred re-sync still owes the Auto-off
decision.

#3212: ``_run``'s ``finally`` must not re-arm a timer or save after
the user has chosen Discard (or the window has started closing).
``closeEvent`` sets ``_closing`` before that path returns.

This module is the policy those window methods share. It is
not a public API.
"""

from __future__ import annotations

_CLOSE_TIMERS = (
    '_run_timer',
    '_recovery_timer',
    '_error_panel_sync_timer',
)


def consume_sync_without_save(window) -> bool:
    """Take the no-save flag for this ``_run``. Clears it."""
    skip = bool(getattr(window, '_error_panel_sync_without_save', False))
    window._error_panel_sync_without_save = False
    return skip


def apply_auto_sync_without_save(window) -> None:
    """Set the no-save flag from Auto (off → skip save)."""
    cb = getattr(window, '_auto_run_cb', None)
    window._error_panel_sync_without_save = not (
        cb is not None and cb.isChecked())


def defer_resync_if_run_in_progress(window) -> bool:
    """True when a live Run should finish before this sync runs.

    Records ``_rerun_after_source_edit`` so ``_run``'s ``finally``
    restarts the panel sync. Does not consume the no-save flag.
    """
    if not getattr(window, '_run_in_progress', False):
        return False
    window._rerun_after_source_edit = True
    return True


def mark_status_stale_like_panel(window) -> None:
    """Copy the panel's stale wording onto the status bar.

    Only when the panel actually went stale. An error or warning
    keeps its sentence, and so does the status bar. A held tool
    message is left alone so a mid-Run refuse survives the
    deferred re-run.
    """
    panel = getattr(window, '_error_panel', None)
    if getattr(panel, '_state', None) != 'stale':
        return
    status = getattr(window, '_statusbar', None)
    # A hold armed mid-Run (tool summary, refused relation) must
    # survive the deferred re-sync. Copying "stale" here is the
    # same class of overwrite as a released hold painting OK (UI B1).
    if getattr(status, '_held', False) or getattr(status, '_hold_error', False):
        return
    title = getattr(panel, '_title', None)
    wording = None
    text = getattr(title, 'text', None)
    if callable(text):
        wording = text()
    if not wording:
        wording = 'stale'
    show = getattr(status, 'show_message', None)
    if callable(show):
        show(wording)


def mark_closing(window) -> None:
    """Record that closeEvent has accepted Discard or Save."""
    window._closing = True


def is_closing(window) -> bool:
    """True once closeEvent has accepted the close."""
    return bool(getattr(window, '_closing', False))


def should_rearm_or_save(window) -> bool:
    """False once the window is closing: no timer re-arm, no save."""
    return not is_closing(window)


def stop_run_and_sync_timers(window) -> None:
    """Stop Auto-run, recovery, and undo-sync timers. Close path."""
    for name in _CLOSE_TIMERS:
        timer = getattr(window, name, None)
        if timer is None:
            continue
        try:
            timer.stop()
        except RuntimeError:
            pass
