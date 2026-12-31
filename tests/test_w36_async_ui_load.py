"""Tests for Wave 36 PR 1/3: non-blocking BackgroundLoadWorker & status-bar progress widget."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import threading
from types import SimpleNamespace

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent

SAMPLE_PART = """# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='AsyncDemoPart',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane)
def base_sk(sk):
    sk.polyline([(0.0 * mm, 0.0 * mm), (40.0 * mm, 0.0 * mm), (40.0 * mm, 25.0 * mm), (0.0 * mm, 25.0 * mm)])
    return sk

part.extrude(base_sk, depth=10.0 * mm, name='Body')
"""


_QAPP_REF = None


def _ensure_qapp():
    global _QAPP_REF
    pytest.importorskip('PyQt6.QtWidgets')
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from PyQt6.QtWidgets import QApplication

    _QAPP_REF = QApplication.instance() or QApplication([])
    return _QAPP_REF


def _pump_until(app, predicate, max_iters: int = 5000) -> None:
    from PyQt6.QtCore import QCoreApplication

    for _ in range(max_iters):
        QCoreApplication.processEvents()
        if predicate():
            return
        threading.Event().wait(0.002)
    raise AssertionError('Condition not met while pumping Qt events')


def test_async_worker_module_has_zero_eager_occ_or_pyqt_imports() -> None:
    proc = subprocess.run(
        [
            sys.executable,
            '-c',
            (
                "import sys, kenforma.ui._async_load_worker as mod\n"
                "assert hasattr(mod, 'BackgroundLoadWorker')\n"
                "assert hasattr(mod, 'attach_async_load_progress')\n"
                "assert 'OCC' not in sys.modules and 'PyQt6' not in sys.modules\n"
            ),
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr


def test_background_load_worker_runs_off_thread_and_emits_progress_and_result(tmp_path: Path) -> None:
    app = _ensure_qapp()
    from kenforma.runner import KenformaRunner
    from kenforma.ui._async_load_worker import BackgroundLoadWorker

    part_file = tmp_path / 'async_part.kenforma'
    part_file.write_text(SAMPLE_PART, encoding='utf-8')

    main_tid = threading.get_ident()
    worker_tids: list[int] = []
    stages: list[str] = []
    completed: list[tuple[int, object]] = []

    class _TrackingRunner(KenformaRunner):
        def run(self, file_path: str, **kwargs):
            worker_tids.append(threading.get_ident())
            return super().run(file_path, **kwargs)

    worker = BackgroundLoadWorker()
    worker.progress.connect(stages.append)
    worker.finished.connect(lambda g, r: completed.append((g, r)))
    try:
        gen = worker.start(part_file, runner_factory=_TrackingRunner)
        _pump_until(app, lambda: len(completed) == 1)
        assert gen == 1
        assert worker_tids and worker_tids[0] != main_tid
        assert any('Loading async_part.kenforma' in s for s in stages)
        assert completed[0][0] == gen
        res = completed[0][1]
        assert res.success and res.part is not None and res.part.name == 'AsyncDemoPart'
    finally:
        worker.shutdown()
        assert not worker.is_running


def test_background_load_worker_drops_stale_generation_and_shuts_down_cleanly(tmp_path: Path) -> None:
    app = _ensure_qapp()
    from kenforma.ui._async_load_worker import BackgroundLoadWorker

    gate_1 = threading.Event()
    entered_1 = threading.Event()
    completed: list[tuple[int, object]] = []

    class _SlowRunner:
        def run(self, _path: str):
            entered_1.set()
            gate_1.wait(timeout=2.0)
            return SimpleNamespace(success=True, tag='gen1')

    class _FastRunner:
        def run(self, _path: str):
            return SimpleNamespace(success=True, tag='gen2')

    worker = BackgroundLoadWorker()
    worker.finished.connect(lambda g, r: completed.append((g, r)))
    try:
        g1 = worker.start(tmp_path / 'first.kenforma', runner_factory=_SlowRunner)
        assert entered_1.wait(timeout=2.0)
        g2 = worker.start(tmp_path / 'second.kenforma', runner_factory=_FastRunner)
        assert g2 == g1 + 1
        assert not worker.is_current_generation(g1)
        assert worker.is_current_generation(g2)
        _pump_until(app, lambda: len(completed) == 1)
        gate_1.set()
        worker.shutdown()
        assert len(completed) == 1
        assert completed[0][0] == g2 and completed[0][1].tag == 'gen2'
        assert not worker.is_running
    finally:
        gate_1.set()
        worker.shutdown()


def test_attach_async_load_progress_widget_show_stage_and_clear() -> None:
    _ensure_qapp()
    from PyQt6.QtWidgets import QStatusBar
    from kenforma.ui._async_load_worker import attach_async_load_progress

    sb = QStatusBar()
    widget = attach_async_load_progress(sb)
    assert widget.objectName() == 'asyncLoadProgress'
    assert widget.isHidden()

    widget.set_stage('Loading CyberCar…')
    assert not widget.isHidden()
    widget.clear()
    assert widget.isHidden()
    sb.deleteLater()
