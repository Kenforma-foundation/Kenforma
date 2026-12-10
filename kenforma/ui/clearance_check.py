"""
kenforma.ui.clearance_check
===========================
``analyze`` on a QThread. Older revisions are dropped. The thread
body never raises (``qFatal``). Quit does not wait for OCC.
"""

from __future__ import annotations

from dataclasses import dataclass

from kenforma.ui.clearance import (
    ClearanceReport, document_units, report_clearance,
)

try:
    from PyQt6.QtCore import QObject, QThread, Qt, pyqtSignal
    _QT = True
except ImportError:                                # pragma: no cover
    _QT = False
    QObject = object
    QThread = object


@dataclass(frozen=True)
class ClearanceDelivery:
    """One finished pass, addressed to a document revision."""

    revision: int
    assembly_id: int
    report: ClearanceReport
    announce: bool


class _ClearanceBridge(QObject if _QT else object):
    if _QT:
        result_ready = pyqtSignal(object)

    def __init__(self, parent=None):
        if not _QT:                            # pragma: no cover
            raise ImportError('PyQt6 required')
        super().__init__(parent)


class _ClearanceWorker(QThread if _QT else object):
    if _QT:
        finished_report = pyqtSignal(object)

    def __init__(self, assembly, selected, units, revision, assembly_id,
                 announce, analyze_fn, parent=None):
        if not _QT:                            # pragma: no cover
            raise ImportError('PyQt6 required')
        super().__init__(parent)
        self._assembly = assembly
        self._selected = tuple(selected or ())
        self._units = units
        self._revision = int(revision)
        self._assembly_id = int(assembly_id)
        self._announce = bool(announce)
        self._analyze_fn = analyze_fn

    def run(self):                             # pragma: no cover - thread body
        try:
            report = report_clearance(
                self._assembly,
                selected=self._selected,
                units=self._units,
                revision=self._revision,
                analyze_fn=self._analyze_fn,
            )
        except BaseException as exc:               # noqa: BLE001
            report = ClearanceReport(
                unavailable=f'Clearance check failed: {type(exc).__name__}: {exc}',
                revision=self._revision,
                length_unit='mm',
            )
        self.finished_report.emit(ClearanceDelivery(
            revision=self._revision,
            assembly_id=self._assembly_id,
            report=report,
            announce=self._announce,
        ))


class ClearanceChecker(QObject if _QT else object):
    """Schedules a worker and drops anything for an older revision."""

    if _QT:
        report_ready = pyqtSignal(object)
        job_finished = pyqtSignal(object)

    def __init__(self, panel=None, parent=None, analyze_fn=None):
        if not _QT:                            # pragma: no cover
            raise ImportError('PyQt6 required')
        super().__init__(parent)
        self._panel = panel
        self._analyze_fn = analyze_fn
        self._revision = 0
        self._assembly_id = 0
        self._announce = False
        self._running = False
        self._workers: list = []
        self._bridge = _ClearanceBridge(self)
        self._bridge.result_ready.connect(
            self._on_delivery, Qt.ConnectionType.QueuedConnection)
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

    def invalidate(self) -> None:
        self._revision += 1
        self._running = False
        self._reap_workers()

    def schedule(self, assembly, *, announce: bool = False,
                 selected=(), units=None, assembly_id: int | None = None,
                 analyze_fn=None) -> int:
        self.invalidate()
        revision = self._revision
        self._announce = bool(announce)
        self._assembly_id = (
            id(assembly) if assembly_id is None else int(assembly_id)
        )
        show = getattr(self._panel, 'show_verifying', None)
        if callable(show):
            show(revision)
        unit = units if units is not None else document_units(assembly)
        fn = analyze_fn if analyze_fn is not None else self._analyze_fn
        worker = _ClearanceWorker(
            assembly, selected, unit, revision, self._assembly_id,
            self._announce, fn, parent=self,
        )
        worker.finished_report.connect(
            self._bridge.result_ready, Qt.ConnectionType.QueuedConnection)
        worker.finished.connect(worker.deleteLater)
        self._workers.append(worker)
        try:
            worker.start()
        except BaseException as exc:                   # noqa: BLE001
            self._running = False
            self._on_delivery(ClearanceDelivery(
                revision=revision,
                assembly_id=self._assembly_id,
                report=ClearanceReport(
                    unavailable=(
                        f'Clearance check failed: {type(exc).__name__}: {exc}'),
                    revision=revision,
                    length_unit='mm',
                ),
                announce=self._announce,
            ))
            return revision
        self._running = True
        return revision

    def shutdown(self) -> None:
        self._revision += 1
        self._running = False
        self._reap_workers()

    def _reap_workers(self) -> None:
        live = []
        for worker in self._workers:
            if worker is None:
                continue
            try:
                running = worker.isRunning()
            except RuntimeError:
                continue
            if running:
                live.append(worker)
        self._workers = live

    def _on_delivery(self, delivery: ClearanceDelivery) -> None:
        if delivery is None:
            return
        self.job_finished.emit(delivery)
        if delivery.revision != self._revision:
            return
        self._running = False
        panel = self._panel
        load = getattr(panel, 'load_report', None)
        if callable(load):
            load(delivery.report, has_assembly=True)
        self.report_ready.emit(delivery)
