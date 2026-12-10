"""
kenforma.ui.drawing_rebuild_panel
=================================
Rebuild report panel, and the Qt bridge that carries a worker result
onto the GUI thread.

The scheduler itself is Qt-free. This module is the only place a
rebuild result touches a widget, and the slot applies it only when
``RebuildScheduler.accept`` says the generation is still current.

The worker returns a report and writes nothing shared. The slot stores
the report, and the baseline, only after ``accept``. The baseline is
the first accepted snapshot, or the snapshot at the last Accept
changes. A later Run diffs against that baseline.
"""

from __future__ import annotations

from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtWidgets import QLabel, QPushButton, QVBoxLayout, QWidget

from kenforma.drawing.rebuild_report import (
    NO_REPORT_YET,
    STALE_REPORT_MESSAGE,
    StaleRebuildReport,
    RebuildScheduler,
    format_rebuild_report,
    preview_diff,
    sheet_view_ids,
)


class RebuildReportPanel(QWidget):
    """Changed, broken, added, and changed-view rows."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle('Rebuild report')
        self.setObjectName('rebuild-report-panel')
        self.setWindowFlags(Qt.WindowType.Window)
        layout = QVBoxLayout(self)
        self._status = QLabel('')
        self._status.setObjectName('rebuild-report-status')
        self._body = QLabel(NO_REPORT_YET)
        self._body.setObjectName('rebuild-report-body')
        self._body.setWordWrap(True)
        self._body.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        self._accept = QPushButton('Accept changes')
        self._accept.setObjectName('rebuild-report-accept')
        self._accept.clicked.connect(self._on_accept)
        self._host = parent
        layout.addWidget(self._status)
        layout.addWidget(self._body, 1)
        layout.addWidget(self._accept)

    def set_status(self, text: str) -> None:
        self._status.setText(text)

    def show_report(self, report) -> None:
        self._body.setText(format_rebuild_report(report))

    def _on_accept(self) -> None:
        # Window flags make this widget its own window, so the host
        # that owns the drawing is the parent it was built with.
        accept_stored_report(self._host or self.parent() or self.window())


class _RebuildBridge(QObject):
    """Queued signal from the worker thread to the GUI thread."""

    result_ready = pyqtSignal(object)

    def __init__(self, window):
        super().__init__(window)
        self._window = window
        self.result_ready.connect(
            self._deliver, Qt.ConnectionType.QueuedConnection)

    def _deliver(self, payload) -> None:
        deliver_rebuild_result(self._window, payload)


def _scheduler_for(window) -> RebuildScheduler:
    sched = getattr(window, '_rebuild_scheduler', None)
    if sched is None:
        sched = RebuildScheduler()
        window._rebuild_scheduler = sched
    return sched


def _bridge_for(window) -> _RebuildBridge:
    bridge = getattr(window, '_rebuild_bridge', None)
    if bridge is None:
        bridge = _RebuildBridge(window)
        window._rebuild_bridge = bridge
    return bridge


def _preview_of(window):
    viewport = getattr(window, '_viewport', None)
    if viewport is None:
        return getattr(window, '_drawing_preview', None)
    return getattr(viewport, 'drawing_preview', None)


def _prior_cache(window) -> dict:
    cache = getattr(window, '_rebuild_priors', None)
    if cache is None:
        cache = {}
        window._rebuild_priors = cache
    return cache


def _check_generations(window) -> dict:
    """Scheduler generation -> check generation captured at schedule."""
    table = getattr(window, '_rebuild_check_generations', None)
    if table is None:
        table = {}
        window._rebuild_check_generations = table
    return table


def _path_key(window, path=None) -> str | None:
    if path is None:
        active = getattr(window, '_active_path', None)
        if callable(active):
            path = active()
        if path is None:
            path = getattr(window, '_file_path', None)
    if path is None:
        return None
    return str(path)


def _drawing_of(window):
    preview = _preview_of(window)
    result = getattr(preview, '_result', None) if preview is not None else None
    drawing = getattr(result, 'drawing', None)
    if drawing is not None:
        return drawing
    return getattr(window, '_drawing', None)


def ensure_panel(window) -> RebuildReportPanel:
    panel = getattr(window, '_rebuild_report_panel', None)
    if panel is None:
        panel = RebuildReportPanel(window)
        window._rebuild_report_panel = panel
    return panel


def _store_accepted(window, drawing, outcome, path) -> None:
    """GUI thread. A cancelled generation never reaches here."""
    report = outcome.get('report')
    snapshot = outcome.get('snapshot')
    if drawing is None or report is None:
        return
    if snapshot is not None:
        drawing._rebuild_reviewed_snapshot = snapshot
    if outcome.get('fresh_baseline') and snapshot is not None:
        drawing._rebuild_baseline = snapshot
        key = _path_key(window, path)
        if key is not None:
            _prior_cache(window)[key] = snapshot
    drawing.last_rebuild_report = report


#: Error-panel body for a rebuild worker that raised. It says what
#: failed, what is still on screen and what to do next, and it is not
#: shaped like a traceback's last line, so the panel title stays
#: ``Error  ·  Drawing preview: <msg>`` like a failed render's
#: (#4374 UXC LOW; the body was empty and the title a bare ``Error``).
#: No exception class: it is developer jargon in the first words the
#: user reads (#4384 UXC LOW). "Check" rather than "Fix": a worker raise
#: can be an internal bug, so the copy does not claim the drawing is the
#: cause (Lead 2 ruling, 2026-11-25 09:52 CT). The next step names
#: Run (F5), the control that starts a rebuild, not "Check", which is
#: Drawing > Check Drawing's verb (#4390 UXC LOW).
WORKER_RAISED_DETAIL = (
    'The drawing views could not be rebuilt. '
    'The last good sheet stays on screen. '
    'Look at the drawing, then run it again (F5).')


def _finish_failed(window, preview, message: str, detail: str = '') -> None:
    """Clear Updating views, keep the sheet that is already on screen."""
    if preview is not None and hasattr(preview, 'finish_rebuild'):
        preview.finish_rebuild()
    text = f'Drawing preview: {message}'
    bar = getattr(window, '_statusbar', None)
    # The same '✗' error line a failed render shows: both are a
    # failed drawing preview (#4368 UXC MED). The clean-render clear
    # in _on_drawing_rendered already matches '✗ {text}'.
    if bar is not None and hasattr(bar, 'show_error'):
        bar.show_error(text)
    elif bar is not None and hasattr(bar, 'show_message'):
        bar.show_message(text)
    errors = getattr(window, '_error_panel', None)
    if errors is not None and hasattr(errors, 'show_error'):
        if detail:
            errors.show_error(text, detail)
        else:
            errors.show_error(text)
        # Recorded like a failed render's error, so the next clean
        # render clears exactly this one (#4364 UI r864_ MED; the clear
        # itself is _on_drawing_rendered, #4359 / l39_351).
        title = getattr(errors, '_title', None)
        body = getattr(errors, '_body', None)
        if title is not None and body is not None:
            window._drawing_preview_error = (
                text, title.full_text(), body.toPlainText())


def deliver_rebuild_result(window, payload) -> None:
    """GUI-thread slot. Drops a generation that is no longer current."""
    from kenforma.ui.drawing_check_panel import (
        invalidate_check_basis,
        mark_check_basis,
    )

    from kenforma.ui.drawing_check_panel import check_generation

    generation, outcome = payload
    sched = getattr(window, '_rebuild_scheduler', None)
    # The check generation this worker captured when it was scheduled.
    # A raw-scheduler job (no entry) can fail but never certify.
    captured = _check_generations(window).pop(generation, None)
    if sched is None or not sched.accept(generation, outcome):
        # Cancelled or superseded: the basis was already dropped when
        # this (and any newer) generation was scheduled, and stays
        # dropped until a current generation renders. Touching it here
        # could only race a newer success.
        return
    preview = _preview_of(window)
    if captured is not None and captured != check_generation(window):
        # A Run (even an empty-buffer one) or another invalidation came
        # after this worker started: its sheet is not this document's
        # current state. Clear the Updating views and drop it.
        if preview is not None and hasattr(preview, 'finish_rebuild'):
            preview.finish_rebuild()
        return
    if isinstance(outcome, BaseException):
        message = str(outcome) or type(outcome).__name__
        _finish_failed(window, preview, message, WORKER_RAISED_DETAIL)
        # The last-good sheet stays on screen; it is not a check basis.
        invalidate_check_basis(window)
        return
    if not isinstance(outcome, dict) or outcome.get('cancelled'):
        if preview is not None and hasattr(preview, 'finish_rebuild'):
            preview.finish_rebuild()
        invalidate_check_basis(window)
        return
    drawing = outcome.get('drawing')
    if drawing is None:
        drawing = _drawing_of(window)
    _store_accepted(window, drawing, outcome, outcome.get('path'))
    if preview is not None and hasattr(preview, 'finish_rebuild'):
        preview.finish_rebuild()
    rendered = outcome.get('rendered')
    show = getattr(window, '_on_drawing_rendered', None)
    if rendered is not None and callable(show):
        show(rendered)
    panel = getattr(window, '_rebuild_report_panel', None)
    report = outcome.get('report')
    if panel is not None and report is not None:
        panel.set_status('')
        panel.show_report(report)
    # The only positive signal: this accepted generation rendered.
    if rendered is None or getattr(rendered, 'ok', True) is False:
        invalidate_check_basis(window)
        return
    fresh = getattr(rendered, 'drawing', None)
    if fresh is None:
        fresh = drawing
    if captured is None:
        # Not scheduled through schedule_preview_rebuild: no generation
        # to prove it is current, so it cannot certify a clean check.
        invalidate_check_basis(window)
        return
    mark_check_basis(window, fresh, outcome.get('path'), captured)


def schedule_preview_rebuild(window, path, drawing=None) -> int:
    """Schedule a view update. Returns while the job is still running.

    A second call while a job is running cancels that job and replaces
    the single pending generation. It does not start a second worker.
    The baseline is read here, on the GUI thread. The worker does not
    write it.
    """
    sched = _scheduler_for(window)
    bridge = _bridge_for(window)
    # A build in flight supersedes whatever was checked before it.
    from kenforma.ui.drawing_check_panel import invalidate_check_basis
    invalidate_check_basis(window)
    preview = _preview_of(window)
    if preview is not None and hasattr(preview, 'begin_rebuild'):
        preview.begin_rebuild(sheet_view_ids(drawing) if drawing is not None else [])
        preview._cancel_rebuild_hook = sched.cancel
    key = _path_key(window, path)
    baseline = None
    if key is not None:
        baseline = _prior_cache(window).get(key)
    if baseline is None and drawing is not None:
        baseline = getattr(drawing, '_rebuild_baseline', None)
    held_drawing = drawing
    held_path = path

    def work(cancel):
        from kenforma.ui.drawing_preview_controller import render_drawing

        rendered = render_drawing(str(held_path), drawing=held_drawing)
        if cancel.is_set():
            return {'cancelled': True, 'report': None, 'rendered': None}
        report = None
        snapshot = None
        fresh = False
        if held_drawing is not None:
            diffed = preview_diff(held_drawing, baseline, cancel=cancel)
            if diffed is None or cancel.is_set():
                return {
                    'cancelled': True, 'report': None, 'rendered': None,
                }
            report, snapshot, fresh = diffed
        return {
            'cancelled': False,
            'report': report,
            'rendered': rendered,
            'snapshot': snapshot,
            'fresh_baseline': fresh,
            'drawing': held_drawing,
            'path': held_path,
        }

    def listener(generation, outcome) -> None:
        bridge.result_ready.emit((generation, outcome))

    sched.listener = listener
    from kenforma.ui.drawing_check_panel import check_generation
    captured = check_generation(window)
    generation = sched.schedule(work)
    table = _check_generations(window)
    # Only the newest scheduled job can be accepted; older entries are
    # dead weight once superseded.
    for old in [key for key in table if key < generation]:
        table.pop(old, None)
    table[generation] = captured
    return generation


def open_rebuild_report(window) -> None:
    """Show the stored report. Does not start a rebuild."""
    panel = ensure_panel(window)
    drawing = _drawing_of(window)
    report = None
    if drawing is not None:
        report = getattr(drawing, 'last_rebuild_report', None)
    panel.show_report(report)
    panel.show()
    panel.raise_()


def accept_stored_report(window) -> None:
    """Accept changes: move the baseline and clear the draft notice."""
    panel = ensure_panel(window)
    drawing = _drawing_of(window)
    report = None
    if drawing is not None:
        report = getattr(drawing, 'last_rebuild_report', None)
    if drawing is None or report is None:
        panel.show_report(None)
        return
    try:
        drawing.repin_after_review(report)
    except StaleRebuildReport:
        panel.set_status(STALE_REPORT_MESSAGE)
        return
    key = _path_key(window)
    baseline = getattr(drawing, '_rebuild_baseline', None)
    if key is not None and baseline is not None:
        _prior_cache(window)[key] = baseline
    panel.set_status('')
    panel.show_report(None)


def shutdown_preview_rebuild(window) -> None:
    """Cancel the in-flight rebuild and return without joining it."""
    sched = getattr(window, '_rebuild_scheduler', None)
    if sched is not None:
        sched.close()
