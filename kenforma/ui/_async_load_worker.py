"""Non-blocking background QThread loader & status-bar progress indicator.

Executes ``KenformaRunner().run(path)`` (plus optional OCC fallback pre-warm)
off the Qt GUI thread with generation-token staleness rejection and leak-free
``cancel()`` / ``shutdown()``. Zero eager OCC or PyQt6 imports at module load.
"""

from __future__ import annotations

from pathlib import Path
import threading
from typing import Any, Callable, Optional


def _prewarm_occ_for_result(result: Any, cancel_ev: threading.Event) -> None:
    """Best-effort OCC mesh pre-warm on the worker thread (skips cleanly without OCC)."""
    if cancel_ev.is_set() or not getattr(result, 'success', False):
        return
    try:
        if getattr(result, 'assembly', None) is not None:
            from kenforma.ui.gl.imported_mesh import collect_assembly_imported_meshes

            collect_assembly_imported_meshes(result.assembly, ())
        elif getattr(result, 'part', None) is not None:
            from kenforma.ui.gl._occ_mesh_fallback import tessellate_part_for_viewport

            tessellate_part_for_viewport(result.part)
    except Exception:
        return


def _build_qt_classes() -> tuple[type, type]:
    from PyQt6.QtCore import QObject, QThread, pyqtSignal

    class _SignalHub(QObject):
        progress = pyqtSignal(str)
        finished = pyqtSignal(int, object)
        failed = pyqtSignal(int, str)

    class _LoadThread(QThread):
        _stage = pyqtSignal(int, str)
        _done = pyqtSignal(int, object)
        _err = pyqtSignal(int, str)

        def __init__(
            self,
            generation: int,
            path: str,
            cancel_ev: threading.Event,
            *,
            prewarm_occ: bool = False,
            runner_factory: Optional[Callable[[], Any]] = None,
            parent: Any = None,
        ) -> None:
            super().__init__(parent)
            self.generation = generation
            self._path = path
            self._cancel_ev = cancel_ev
            self._prewarm_occ = prewarm_occ
            self._runner_factory = runner_factory

        def run(self) -> None:
            if self._cancel_ev.is_set():
                return
            name = Path(self._path).name
            self._stage.emit(self.generation, f'Loading {name}\u2026')
            try:
                if self._runner_factory is not None:
                    runner = self._runner_factory()
                else:
                    from kenforma.runner import KenformaRunner

                    runner = KenformaRunner(should_cancel=self._cancel_ev.is_set)
                result = runner.run(self._path)
            except Exception as exc:
                if not self._cancel_ev.is_set():
                    self._err.emit(self.generation, str(exc))
                return
            if self._cancel_ev.is_set():
                return
            if self._prewarm_occ and getattr(result, 'success', False):
                self._stage.emit(self.generation, f'Tessellating {name}\u2026')
                _prewarm_occ_for_result(result, self._cancel_ev)
            if self._cancel_ev.is_set():
                return
            self._stage.emit(self.generation, 'Ready')
            self._done.emit(self.generation, result)

    return _SignalHub, _LoadThread


class BackgroundLoadWorker:
    """Manages off-thread ``.kenforma`` loads with generation-token staleness rejection."""

    def __init__(self, parent: Any = None) -> None:
        hub_cls, thread_cls = _build_qt_classes()
        self._parent = parent
        self._hub = hub_cls(parent)
        self._thread_cls = thread_cls
        self._generation = 0
        self._cancel_ev: Optional[threading.Event] = None
        self._threads: list[Any] = []

        self.progress = self._hub.progress
        self.finished = self._hub.finished
        self.failed = self._hub.failed

    @property
    def generation(self) -> int:
        return self._generation

    @property
    def is_running(self) -> bool:
        self._prune_threads()
        return any(t.isRunning() for t in self._threads)

    def is_current_generation(self, gen: int) -> bool:
        return int(gen) == self._generation

    def _prune_threads(self) -> None:
        self._threads = [t for t in self._threads if not t.isFinished()]

    def _on_stage(self, gen: int, message: str) -> None:
        if gen == self._generation:
            self.progress.emit(message)

    def _on_done(self, gen: int, result: Any) -> None:
        if gen == self._generation:
            self.finished.emit(gen, result)
        self._prune_threads()

    def _on_err(self, gen: int, message: str) -> None:
        if gen == self._generation:
            self.failed.emit(gen, message)
        self._prune_threads()

    def start(
        self,
        path: str | Path,
        *,
        prewarm_occ: bool = False,
        runner_factory: Optional[Callable[[], Any]] = None,
    ) -> int:
        """Cancel any prior in-flight load and start a new background load generation."""
        if self._cancel_ev is not None:
            self._cancel_ev.set()
        self._generation += 1
        gen = self._generation
        cancel_ev = threading.Event()
        self._cancel_ev = cancel_ev

        thread = self._thread_cls(
            gen,
            str(path),
            cancel_ev,
            prewarm_occ=prewarm_occ,
            runner_factory=runner_factory,
            parent=self._parent,
        )
        thread._stage.connect(self._on_stage)
        thread._done.connect(self._on_done)
        thread._err.connect(self._on_err)
        self._prune_threads()
        self._threads.append(thread)
        thread.start()
        return gen

    def cancel(self) -> None:
        """Cancel the current load and invalidate its generation token."""
        if self._cancel_ev is not None:
            self._cancel_ev.set()
        self._generation += 1

    def shutdown(self, timeout_ms: int = 3000) -> None:
        """Cancel active work and wait for all worker threads to exit cleanly."""
        self.cancel()
        for thread in list(self._threads):
            thread.quit()
            thread.wait(int(timeout_ms))
        self._threads.clear()


def attach_async_load_progress(statusbar: Any) -> Any:
    """Attach a compact indeterminate progress indicator to ``statusbar`` (hidden by default)."""
    from PyQt6.QtWidgets import QHBoxLayout, QLabel, QProgressBar, QWidget

    container = QWidget(statusbar)
    container.setObjectName('asyncLoadProgress')
    layout = QHBoxLayout(container)
    layout.setContentsMargins(4, 0, 4, 0)
    layout.setSpacing(6)

    bar = QProgressBar(container)
    bar.setObjectName('asyncLoadProgressBar')
    bar.setRange(0, 0)
    bar.setTextVisible(False)
    bar.setFixedWidth(84)
    bar.setFixedHeight(12)

    stage_lbl = QLabel('', container)
    stage_lbl.setObjectName('asyncLoadStageLabel')
    layout.addWidget(bar)
    layout.addWidget(stage_lbl)

    def _set_stage(text: str) -> None:
        stage_lbl.setText(str(text))
        container.show()

    def _clear() -> None:
        stage_lbl.setText('')
        container.hide()

    container.set_stage = _set_stage
    container.clear = _clear
    container.hide()
    if hasattr(statusbar, 'addPermanentWidget'):
        statusbar.addPermanentWidget(container)
    return container


def run_window_file_async(win: Any, path: str | Path, *, prewarm_occ: bool = False) -> int:
    """Start an off-thread load for ``win`` and update its status bar and viewport."""
    worker = win.__dict__.get('_async_load_worker')
    if worker is None:
        worker = BackgroundLoadWorker(win)

        def _on_prog(stage: str) -> None:
            prog = win.__dict__.get('_async_load_progress')
            if prog is not None:
                prog.set_stage(stage)

        def _on_done(_gen: int, result: Any) -> None:
            prog = win.__dict__.get('_async_load_progress')
            if prog is not None:
                prog.clear()
            if getattr(win, '_closing', False) or result is None or not getattr(result, 'success', False):
                return
            vp = win.__dict__.get('_viewport')
            if vp is not None:
                if getattr(result, 'assembly', None) is not None:
                    vp.load_assembly(result.assembly)
                elif getattr(result, 'part', None) is not None:
                    vp.load_part(result.part)

        def _on_fail(_gen: int, message: str) -> None:
            prog = win.__dict__.get('_async_load_progress')
            if prog is not None:
                prog.clear()
            sb = win.__dict__.get('_statusbar')
            if sb is not None and hasattr(sb, 'show_message'):
                sb.show_message(f'Async load failed: {message}')

        worker.progress.connect(_on_prog)
        worker.finished.connect(_on_done)
        worker.failed.connect(_on_fail)
        win._async_load_worker = worker

    prog = win.__dict__.get('_async_load_progress')
    if prog is not None:
        prog.set_stage(f'Loading {Path(path).name}\u2026')
    return worker.start(path, prewarm_occ=prewarm_occ)


def shutdown_window_async_load(win: Any) -> None:
    """Cleanly stop any active async load worker owned by ``win``."""
    worker = win.__dict__.get('_async_load_worker')
    if worker is not None:
        worker.shutdown()
