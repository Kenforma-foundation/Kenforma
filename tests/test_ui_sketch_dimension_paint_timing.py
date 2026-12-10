"""
50 committed sketch dimensions under the 2 ms/frame overlay budget.

Lead 2 / GPU: the c30bebaf loop rebuilt ``dimension_boxes`` and
reprojected every paint (~5 ms median, all Python). The overlay now
caches boxes + projections per (camera, sketch revision) and batches
the stroke. This pin drives ``SketchOverlay._draw_committed_dimensions``.

The 2 ms figure is a wall-clock frame budget. Under ``-n 8`` the median
reads 2.2–2.5 ms (main full, #3376, #3413) because other workers share
the machine — not because the overlay regressed. This file skips on an
xdist worker (hardware.yml quick is ``-n 8``). hardware.yml full runs
the file isolated. A 2× slowdown of a just-under-budget median must
still miss 2 ms; that guard is a scripted clock, not a second paint.
"""

from __future__ import annotations

import math
import os
import statistics
import time
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtCore import Qt                                      # noqa: E402
from PyQt6.QtGui import QImage, QPainter                         # noqa: E402
from PyQt6.QtWidgets import QApplication                         # noqa: E402

from kenforma.ui.sketch_overlay import SketchOverlay             # noqa: E402
from kenforma.units import Q_ as Q                               # noqa: E402

pytestmark = pytest.mark.timing

FRAMES = 80
WARMUP = 10
WIDTH, HEIGHT = 1920, 1080
BUDGET_MS = 2.0

# Just-under-budget median used by the scripted-clock 2× guard.
# Twice this (3.2 ms) must miss 2 ms on any machine. The laptop-under-
# load band that burned reruns was 2.2–2.5 ms.
_QUIET_HEAD_MS = 1.6
_LOAD_HEAD_MS = 2.4

HARDWARE = Path(__file__).resolve().parent.parent / '.github' / 'workflows' / 'hardware.yml'
ISOLATED_STEP = 'Isolated paint and CPU-ratio timing'
_OLD_PAINT_ONLY_STEP = 'Isolated 50-dim paint timing'
_ISOLATED_STEP_MARKER = f'- name: {ISOLATED_STEP}'
_OLD_PAINT_ONLY_STEP_MARKER = f'- name: {_OLD_PAINT_ONLY_STEP}'
CPU_RATIO_NODES = (
    'tests/test_gl_render_benchmark.py::TestTheScaleSuite::'
    'test_one_thousand_brackets_report_cpu_times',
    'tests/test_gl_render_benchmark.py::TestTheScaleSuite::'
    'test_a_threefold_refit_still_fails_the_cpu_budget',
)
XDIST_SKIP = (
    '50-dim paint budget is wall-clock; skipped under xdist. '
    'hardware.yml full runs this file isolated.'
)

# QA2 B3(b): a local ``QApplication([])`` is collected before the
# overlay is built when this file runs alone (SIGABRT). Hold the app
# for the module. The pin is ``timing``, so hardware.yml quick skips
# it (``KF_RUNNER_KIND=cloud-gpu``); on a laptop worker it skips
# via ``PYTEST_XDIST_WORKER`` and runs in the isolated full step.
_APP = None


@pytest.fixture(scope='module')
def qapp():
    global _APP
    _APP = QApplication.instance() or QApplication([])
    return _APP


def skip_if_xdist():
    """Wall-clock paint budget is meaningless next to seven other workers."""
    if os.environ.get('PYTEST_XDIST_WORKER'):
        pytest.skip(XDIST_SKIP)


def _now():
    """Clock hook. The 2× guard patches this, not ``time.perf_counter``."""
    return time.perf_counter()


def assert_median_under_budget(median_ms, *, budget=BUDGET_MS):
    """The 2 ms pin: isolated median, not a raised wall-clock slack."""
    assert median_ms < budget, (
        f'50 committed dims painted in {median_ms:.3f} ms median; '
        f'budget is {budget:.1f} ms'
    )
    return median_ms


def _scripted_clock(monkeypatch, per_frame_ms):
    """One ``_now`` pair per frame: start, then start + *per_frame_ms*."""
    ticks = []
    t = 0.0
    for ms in per_frame_ms:
        ticks.append(t)
        t += ms / 1e3
        ticks.append(t)
    it = iter(ticks)
    monkeypatch.setattr(
        'tests.test_ui_sketch_dimension_paint_timing._now',
        lambda: next(it),
    )
    return it


def _make_sketch(n):
    cons = []
    for i in range(n):
        row, col = divmod(i, 10)
        x0, y0 = col * 0.012, row * 0.012
        line = NS(
            name=f'L{i}',
            start=NS(x=x0, y=y0),
            end=NS(x=x0 + 0.010, y=y0),
        )
        cons.append(NS(
            kind='length', lhs=line, rhs=None,
            value=Q(10.0 + i, 'mm'),
            is_reference=(i % 5 == 0),
            reported_value=None, origin=None, label_at=None,
        ))
    return NS(constraints=cons)


def _mvp(angle, w, h):
    import numpy as np

    eye = np.array([
        0.06 + 0.2 * math.cos(angle),
        0.03 + 0.2 * math.sin(angle),
        0.15,
    ])
    tgt = np.array([0.06, 0.03, 0.0])
    up = np.array([0.0, 0.0, 1.0])
    forward = tgt - eye
    forward /= np.linalg.norm(forward)
    side = np.cross(forward, up)
    side /= np.linalg.norm(side)
    lift = np.cross(side, forward)
    view = np.eye(4)
    view[0, :3], view[1, :3], view[2, :3] = side, lift, -forward
    view[:3, 3] = -view[:3, :3] @ eye
    fy = 1 / math.tan(math.radians(22.5))
    near, far = 0.01, 10.0
    proj = np.zeros((4, 4))
    proj[0, 0] = fy / (w / h)
    proj[1, 1] = fy
    proj[2, 2] = (far + near) / (near - far)
    proj[2, 3] = 2 * far * near / (near - far)
    proj[3, 2] = -1
    return proj @ view


def _measure(n=50, mode='static'):
    frame = NS(
        origin=(0.0, 0.0, 0.0),
        ax_x=(1.0, 0.0, 0.0),
        ax_y=(0.0, 1.0, 0.0),
    )
    overlay = SketchOverlay()
    overlay.resize(WIDTH, HEIGHT)
    overlay._active_frame = frame
    overlay._solved_sketch = _make_sketch(n)
    overlay._dimension_findings = lambda sketch: None
    image = QImage(WIDTH, HEIGHT, QImage.Format.Format_ARGB32_Premultiplied)
    mvp0 = _mvp(0.3, WIDTH, HEIGHT)
    samples = []
    try:
        for step in range(FRAMES + WARMUP):
            image.fill(Qt.GlobalColor.transparent)
            mvp = _mvp(0.3 + 0.01 * step, WIDTH, HEIGHT) if mode == 'orbit' else mvp0
            overlay._dimension_hover_index = (
                step % max(n, 1) if mode == 'hover' else None)
            painter = QPainter(image)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            t0 = _now()
            overlay._draw_committed_dimensions(painter, mvp, WIDTH, HEIGHT)
            painter.end()
            dt = (_now() - t0) * 1e3
            if step >= WARMUP:
                samples.append(dt)
    finally:
        overlay.deleteLater()
    samples.sort()
    median = statistics.median(samples)
    p95 = samples[int(0.95 * len(samples)) - 1]
    return median, p95


def test_the_paint_pin_skips_under_xdist(monkeypatch):
    """Quick and full ``-n 8`` must not assert the wall-clock budget."""
    monkeypatch.setenv('PYTEST_XDIST_WORKER', 'gw3')
    with pytest.raises(pytest.skip.Exception, match='isolated'):
        skip_if_xdist()


def _isolated_step_body(text: str) -> str:
    """The YAML step's run block, not the full-job header comment."""
    assert _ISOLATED_STEP_MARKER in text
    rest = text.split(_ISOLATED_STEP_MARKER, 1)[1]
    nxt = rest.find('\n      - name:')
    return rest if nxt < 0 else rest[:nxt]


def assert_isolated_step(text: str) -> None:
    """full keeps the 2 ms pin and the CPU-ratio pins off the -n 8 pool."""
    isolated = _isolated_step_body(text)
    assert 'tests/test_ui_sketch_dimension_paint_timing.py' in isolated
    for node in CPU_RATIO_NODES:
        assert node in isolated, node
    assert '-p no:xdist' in isolated
    assert '-p no:cacheprovider' in isolated
    assert ': "${KF_RUNNER_KIND:?set by the Runner kind step}"' in isolated


def test_hardware_full_runs_this_file_isolated():
    """full keeps the 2 ms pin; it just does not share the -n 8 pool."""
    assert_isolated_step(HARDWARE.read_text(encoding='utf-8'))


def test_dropping_a_cpu_ratio_node_from_the_isolated_step_fails():
    """A mutant that drops either 1k-bracket node must fail the pin."""
    text = HARDWARE.read_text(encoding='utf-8')
    for node in CPU_RATIO_NODES:
        with pytest.raises(AssertionError):
            assert_isolated_step(text.replace(node, '', 1))


def test_dropping_no_xdist_from_the_isolated_step_fails():
    text = HARDWARE.read_text(encoding='utf-8')
    isolated = _isolated_step_body(text)
    mutant = _ISOLATED_STEP_MARKER + isolated.replace('-p no:xdist', '', 1)
    with pytest.raises(AssertionError):
        assert_isolated_step(mutant)


def test_the_old_paint_only_step_name_fails_the_pin():
    """A rename-back mutant must not match the isolated step."""
    text = HARDWARE.read_text(encoding='utf-8')
    assert _ISOLATED_STEP_MARKER in text
    assert _OLD_PAINT_ONLY_STEP_MARKER not in text
    with pytest.raises(AssertionError):
        assert_isolated_step(
            text.replace(_ISOLATED_STEP_MARKER, _OLD_PAINT_ONLY_STEP_MARKER, 1))


def test_gate_rejects_twofold_of_the_load_band():
    """2.4 ms was the flaky absolute; 4.8 ms is a 2× paint-path mutant."""
    assert_median_under_budget(_QUIET_HEAD_MS)
    with pytest.raises(AssertionError, match='budget is 2.0 ms'):
        assert_median_under_budget(2.0 * _LOAD_HEAD_MS)


def test_fifty_committed_dims_paint_under_two_ms_median(qapp):
    """50 dims, offscreen raster, after warmup: median under 2 ms/frame."""
    skip_if_xdist()
    assert qapp is not None
    median, p95 = _measure(50, 'static')
    assert_median_under_budget(median)
    assert p95 >= median


def test_a_twofold_committed_dim_paint_still_fails_the_budget(
        qapp, monkeypatch):
    """2× a just-under-budget median misses 2 ms, at any machine speed.

    The clock is scripted: each timed draw is 1.6 ms, then 3.2 ms.
    The painter still runs. Isolation and runner speed do not enter.
    A fast box that paints twice in 1.665 ms must not make this pass.
    """
    assert qapp is not None
    n = FRAMES + WARMUP
    leftover = _scripted_clock(
        monkeypatch,
        (_QUIET_HEAD_MS,) * n + (2.0 * _QUIET_HEAD_MS,) * n,
    )
    median, p95 = _measure(50, 'static')
    assert median == pytest.approx(_QUIET_HEAD_MS)
    assert p95 == pytest.approx(_QUIET_HEAD_MS)
    assert_median_under_budget(median)
    twofold, twofold_p95 = _measure(50, 'static')
    assert twofold == pytest.approx(2.0 * _QUIET_HEAD_MS)
    assert twofold_p95 == pytest.approx(2.0 * _QUIET_HEAD_MS)
    with pytest.raises(AssertionError, match='budget is 2.0 ms'):
        assert_median_under_budget(twofold)
    assert list(leftover) == []
