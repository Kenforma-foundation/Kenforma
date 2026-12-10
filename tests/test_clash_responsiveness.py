"""
tests/test_clash_responsiveness.py
==================================
The GUI thread keeps ticking while a clash worker is busy.

The worker sleeps, which is the same shape as ``Perform`` from the
parent's side: the parent is not in that call. A real
``DistShapeShape.Perform`` is the occ test; this machine's event-loop
bound is the sleep. The gap is the worst pause between 10 ms timer
slots. It has to stay under 100 ms.
"""

from __future__ import annotations

import time

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtCore import QEventLoop, QTimer          # noqa: E402
from PyQt6.QtWidgets import QApplication             # noqa: E402

from kenforma.tools.clash_subprocess import SpawnClashPool  # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def _gap_while(pool, seconds: float) -> float:
    ticks = []
    timer = QTimer()
    timer.setInterval(10)
    timer.timeout.connect(lambda: ticks.append(time.perf_counter()))
    timer.start()
    loop = QEventLoop()
    cap = QTimer()
    cap.setSingleShot(True)
    cap.timeout.connect(loop.quit)
    cap.start(int(seconds * 1000))
    pump = QTimer()
    pump.setInterval(5)
    pump.timeout.connect(lambda: pool.poll(0))
    pump.start()
    t0 = time.perf_counter()
    loop.exec()
    t1 = time.perf_counter()
    timer.stop()
    pump.stop()
    points = [t0, *[stamp for stamp in ticks if t0 <= stamp <= t1], t1]
    gaps = [b - a for a, b in zip(points, points[1:])]
    return max(gaps) if gaps else t1 - t0


class TestTheEventLoopKeepsTicking:

    @pytest.mark.timing
    def test_a_busy_worker_leaves_the_parent_under_100_ms(self, qapp, tmp_path, monkeypatch):
        monkeypatch.setenv('KENFORMA_CLASH_WORK_ROOT', str(tmp_path / 'jobs'))
        pool = SpawnClashPool(workers=1)
        try:
            pool.ensure_started()
            deadline = time.perf_counter() + 25
            while pool.ready_workers < 1 and time.perf_counter() < deadline:
                pool.poll(0.05)
                qapp.processEvents()
            assert pool.ready_workers == 1
            pool.enqueue([
                {'op': 'sleep', 'seconds': 0.6, 'revision': 1, 'label': 'perform'},
            ])
            gap = _gap_while(pool, 0.45)
            assert gap < 0.100, gap
        finally:
            pool.shutdown()


@pytest.mark.occ
class TestARealPerformDoesNotStallTheParent:

    @pytest.mark.timing
    def test_dist_shape_shape_in_a_worker_stays_under_100_ms(
            self, qapp, tmp_path, monkeypatch):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for Perform')
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCC.Core.gp import gp_Pnt

        from kenforma.tools.clash_subprocess import _write_brep

        monkeypatch.setenv('KENFORMA_CLASH_WORK_ROOT', str(tmp_path / 'jobs'))
        run = tmp_path / 'shapes'
        run.mkdir()
        a = run / 'a.brep'
        b = run / 'b.brep'
        _write_brep(
            BRepPrimAPI_MakeBox(gp_Pnt(0, 0, 0), gp_Pnt(20, 20, 4)).Solid(), a)
        _write_brep(
            BRepPrimAPI_MakeBox(gp_Pnt(0, 0, 2), gp_Pnt(20, 20, 8)).Solid(), b)
        pool = SpawnClashPool(workers=1)
        try:
            pool.ensure_started()
            deadline = time.perf_counter() + 60
            while pool.ready_workers < 1 and time.perf_counter() < deadline:
                pool.poll(0.05)
                qapp.processEvents()
            pool.enqueue([{
                'op': 'pair',
                'revision': 1,
                'label': 'a x b',
                'path_a': str(a),
                'path_b': str(b),
                'name_a': 'a',
                'name_b': 'b',
                'precheck': False,
            }])
            gap = _gap_while(pool, 0.4)
            assert gap < 0.100, gap
        finally:
            pool.shutdown()
