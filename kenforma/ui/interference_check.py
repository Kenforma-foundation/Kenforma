"""
kenforma.ui.interference_check
==============================
Clash checks on a spawn pool, off the GUI thread.

``BRepExtrema`` holds the GIL for the whole ``Perform``. A daemon
thread running that call freezes Qt for the same span, which is why
the thread checker is not on this path and there is no flag that
turns it back on. :class:`SpawnClashPool` is the checker. Workers
are separate processes. OCC stays in them.

The window polls the pool from a ``QTimer``. Each pair is delivered
through a queued signal, so a result that was already posted when
the document changed is still dropped: the slot compares the
delivery's revision with the checker's. Cancel kills the workers,
drops the queue, and bumps the revision. Quit calls
:meth:`InterferenceChecker.shutdown`, which does not wait for OCC
and does not destroy a ``QThread`` (there isn't one).

A report stays stale or "verifying" until a full pass for the
current document revision completes. Partial rows are labelled
partial. Results for an older revision are not applied. A run
that ends with no kernel report still finishes: the panel leaves
the wait state with an unavailable sentence, and does not stay
on "verifying".
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from kenforma.assembly.clash import Clash
from kenforma.ui.interference import ClashReport, UncheckedPair

_LOG = logging.getLogger('kenforma.ui.interference_check')

try:
    from PyQt6.QtCore import QObject, Qt, QTimer, pyqtSignal
    _QT = True
except ImportError:                                # pragma: no cover
    _QT = False
    QObject = object


@dataclass(frozen=True)
class InterferenceDelivery:
    """One update from the pool, addressed to a document revision."""

    revision: int
    assembly_id: int
    report: ClashReport
    announce: bool
    partial: bool
    done: int = 0
    total: int = 0
    hits_changed: bool = True


class _ClashBridge(QObject if _QT else object):
    """GUI-owned receiver. The timer emits here with a queued connection."""

    if _QT:
        result_ready = pyqtSignal(object)

    def __init__(self, parent=None):
        if not _QT:                            # pragma: no cover
            raise ImportError('PyQt6 required')
        super().__init__(parent)


def _report_from(hits, *, revision, partial, unavailable=None,
                 unchecked=()) -> ClashReport:
    ordered = tuple(sorted(hits, key=lambda hit: (hit.a, hit.b)))
    failed = tuple(unchecked)
    return ClashReport(
        clashes=ordered,
        unavailable=unavailable,
        revision=int(revision),
        partial=bool(partial),
        unchecked=failed,
    )


class InterferenceChecker(QObject if _QT else object):
    """Schedules pool checks and drops anything for an older revision."""

    if _QT:
        report_ready = pyqtSignal(object)
        job_finished = pyqtSignal(object)

    def __init__(self, panel=None, parent=None, pool=None):
        if not _QT:                            # pragma: no cover
            raise ImportError('PyQt6 required')
        super().__init__(parent)
        self._panel = panel
        self._pool = pool
        self._owns_session = pool is None
        self._revision = 0
        self._assembly_id = 0
        self._announce = False
        self._hits: list[Clash] = []
        self._unchecked: list[UncheckedPair] = []
        self._done = 0
        self._total = 0
        self._failed = None
        self._running = False
        self._hits_changed = False
        self._progressed = False
        self._awaiting: int | None = None
        self._bridge = _ClashBridge(self)
        self._bridge.result_ready.connect(
            self._on_delivery, Qt.ConnectionType.QueuedConnection)
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._poll)
        app = None
        try:
            from PyQt6.QtWidgets import QApplication
            app = QApplication.instance()
        except ImportError:
            app = None
        if app is not None:
            app.aboutToQuit.connect(self.shutdown)

    @property
    def revision(self) -> int:
        return self._revision

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def announce(self) -> bool:
        return self._announce

    @property
    def pool(self):
        return self._pool

    def invalidate(self, *, notify: bool = False) -> None:
        """Cancel in-flight work. Do not clear the panel.

        The revision moves on, so a delivery already sitting in the
        Qt queue fails the check in :meth:`_on_delivery`. Workers
        that are inside OCC are killed. Their bytes are deleted with
        the run directory. ``notify=True`` emits ``job_finished``
        when the cancelled pool is actually idle, so the OCC gate
        can start the next job.
        """
        retired = self._revision
        was_running = self._running
        self._revision += 1
        self._running = False
        self._hits = []
        self._unchecked = []
        self._done = 0
        self._total = 0
        self._hits_changed = False
        self._progressed = False
        self._failed = None
        self._awaiting = None
        self._stop_timer()
        pool = self._pool
        if pool is not None:
            pool.cancel()
        if notify and was_running:
            self._await_job(retired)

    def schedule(self, assembly, *, announce: bool, source: str,
                 classification, assembly_id: int | None = None,
                 file_path: str | None = None,
                 build_s: float | None = None) -> int:
        """Start a check of ``source`` for ``assembly``. Returns the revision."""
        self.invalidate()
        # invalidate bumped the revision. This pass owns that number,
        # so a delivery from the job just killed no longer matches.
        revision = self._revision
        self._announce = bool(announce)
        self._assembly_id = id(assembly) if assembly_id is None else int(assembly_id)
        self._hits = []
        self._unchecked = []
        self._done = 0
        self._total = 0
        self._hits_changed = False
        self._progressed = False
        self._failed = None
        show = getattr(self._panel, 'show_verifying', None)
        if callable(show):
            show(revision)
        pool = self._ensure_pool()
        try:
            pool.start_check(
                source=source or '',
                revision=revision,
                classification=classification,
                precheck=True,
                file_path=file_path,
                build_s=build_s,
            )
        except Exception as exc:                  # noqa: BLE001
            report = _report_from(
                [], revision=revision, partial=False,
                unavailable=f'Interference check failed: {exc}',
            )
            self._emit(InterferenceDelivery(
                revision=revision,
                assembly_id=self._assembly_id,
                report=report,
                announce=self._announce,
                partial=False,
            ))
            self._running = False
            return revision
        self._running = True
        self._timer.start()
        return revision

    def shutdown(self) -> None:
        """Stop the timer and the pool. Does not wait out an OCC call.

        Called from ``aboutToQuit`` and from the window's close.
        A second call is a no-op inside the pool.
        """
        self._revision += 1
        self._running = False
        self._stop_timer()
        if self._owns_session:
            from kenforma.tools.clash_subprocess import shutdown_session_pool
            shutdown_session_pool()
            self._pool = None
        elif self._pool is not None:
            self._pool.shutdown()

    def _ensure_pool(self):
        if self._pool is None:
            from kenforma.tools.clash_subprocess import session_pool
            self._pool = session_pool()
            self._owns_session = True
        return self._pool

    def _stop_timer(self) -> None:
        timer = getattr(self, '_timer', None)
        if timer is not None:
            timer.stop()

    def _emit(self, delivery: InterferenceDelivery) -> None:
        if delivery.revision != self._revision:
            return
        self._bridge.result_ready.emit(delivery)

    def _await_job(self, revision: int) -> None:
        """Wait out a cancelled pool, then say that job is done."""
        pool = self._pool
        finished = getattr(pool, 'finished', None)
        if pool is None or not callable(finished) or finished():
            self._emit_job_finished(revision)
            return
        self._awaiting = int(revision)
        self._timer.start()

    def _emit_job_finished(self, revision: int) -> None:
        self._awaiting = None
        self._stop_timer()
        self.job_finished.emit(InterferenceDelivery(
            revision=int(revision),
            assembly_id=self._assembly_id,
            report=_report_from([], revision=int(revision), partial=False),
            announce=False,
            partial=False,
        ))

    def _poll(self) -> None:
        if self._awaiting is not None:
            pool = self._pool
            if pool is None:
                self._emit_job_finished(self._awaiting)
                return
            try:
                pool.poll(0)
            except Exception:                          # noqa: BLE001
                pass
            finished = getattr(pool, 'finished', None)
            if not callable(finished) or finished():
                self._emit_job_finished(self._awaiting)
            return
        pool = self._pool
        if pool is None or not self._running:
            return
        try:
            records = pool.poll(0)
        except Exception as exc:                  # noqa: BLE001
            # One sentence, then the timer stops. The next tick must
            # not raise the same exception again. Cancel so a worker
            # left inside the call does not keep running until the
            # next schedule.
            self._failed = f'{type(exc).__name__}: {exc}'
            try:
                pool.cancel()
            except Exception:                      # noqa: BLE001
                pass
            self._emit_final()
            return
        saw_done = False
        for record in records:
            if self._take(record) == 'done':
                saw_done = True
        if not self._running:
            return
        if saw_done:
            self._emit_final()
            return
        if pool.finished() and not records:
            # The pool went idle without a done record. That is still
            # a finished revision: say why, stop the timer, and leave
            # the panel off the wait state. An empty report here would
            # read as "no volume overlap".
            self._failed = self._failed or 'the check stopped before a report'
            self._emit_final()
            return
        if self._progressed or self._hits_changed:
            changed = self._hits_changed
            self._hits_changed = False
            self._progressed = False
            self._emit_partial(hits_changed=changed)

    def _take(self, record: dict) -> str | None:
        if not isinstance(record, dict):
            return None
        if record.get('cancelled'):
            return None
        if record.get('revision') not in (None, self._revision):
            return None
        for line in record.get('shell_log') or ():
            _LOG.info('%s', line)
        op = record.get('op')
        if op == 'status':
            n_pairs = record.get('n_pairs')
            if n_pairs is not None:
                self._total = int(n_pairs)
                self._progressed = True
            return None
        if op == 'unchecked' or (op == 'pair' and not record.get('ok')):
            self._note_unchecked(record)
            self._done += 1
            self._progressed = True
            self._hits_changed = True
            return None
        if op == 'crashed':
            if record.get('name_a') or record.get('name_b'):
                self._note_unchecked(record)
                self._done += 1
                self._progressed = True
                self._hits_changed = True
                return None
            self._failed = record.get('error') or 'worker exited'
            return None
        if op == 'pair' and record.get('ok'):
            payload = record.get('clash')
            if payload:
                self._hits.append(Clash(
                    a=str(payload['a']),
                    b=str(payload['b']),
                    distance_si=float(payload['distance_si']),
                ))
                self._hits_changed = True
            self._done += 1
            self._progressed = True
            return None
        if op == 'done':
            if record.get('error'):
                self._failed = record['error']
            return 'done'
        return None

    def _note_unchecked(self, record: dict) -> None:
        self._unchecked.append(UncheckedPair(
            a=str(record.get('name_a') or record.get('label') or '?'),
            b=str(record.get('name_b') or '?'),
            reason=str(record.get('error') or 'could not be checked'),
        ))

    def _emit_partial(self, *, hits_changed: bool) -> None:
        report = _report_from(
            self._hits, revision=self._revision, partial=True,
            unchecked=self._unchecked,
        )
        self._emit(InterferenceDelivery(
            revision=self._revision,
            assembly_id=self._assembly_id,
            report=report,
            announce=False,
            partial=True,
            done=self._done,
            total=self._total,
            hits_changed=hits_changed,
        ))

    def _emit_final(self) -> None:
        self._running = False
        self._stop_timer()
        unavailable = None
        if self._failed:
            unavailable = f'Interference check failed: {self._failed}'
        report = _report_from(
            self._hits, revision=self._revision, partial=False,
            unavailable=unavailable,
            unchecked=self._unchecked,
        )
        delivery = InterferenceDelivery(
            revision=self._revision,
            assembly_id=self._assembly_id,
            report=report,
            announce=self._announce,
            partial=False,
            done=self._done,
            total=self._total,
            hits_changed=True,
        )
        self._emit(delivery)
        self._land_unavailable(delivery)

    def _land_unavailable(self, delivery: InterferenceDelivery) -> None:
        """A finished run with no kernel report must leave the wait state.

        The window paints the same delivery when it still names the
        document on screen. This lands it on the checker's panel in
        the same turn, so a slot that is dropped later cannot leave
        the header on "verifying". A clear report is not this path:
        an empty ``ClashReport`` means the kernel ran and found nothing.
        """
        report = delivery.report
        if delivery.partial or report is None or not report.unavailable:
            return
        if delivery.revision != self._revision:
            return
        panel = self._panel
        load = getattr(panel, 'load_report', None)
        if callable(load):
            load(report, has_assembly=True)

    def _on_delivery(self, delivery: InterferenceDelivery) -> None:
        if delivery is None:
            return
        if not getattr(delivery, 'partial', False):
            self.job_finished.emit(delivery)
        if delivery.revision != self._revision:
            return
        self.report_ready.emit(delivery)
