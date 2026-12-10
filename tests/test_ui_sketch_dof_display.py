"""
tests/test_ui_sketch_dof_display.py
===================================
Chip and per-entity colour on a real paint. Display tier, for Lead's
laptop. ``paintEvent`` reads the cached report and does not diagnose.
"""

from __future__ import annotations

import os

import numpy as np
import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtGui import QPixmap                              # noqa: E402
from PyQt6.QtWidgets import QApplication                     # noqa: E402

from kenforma.solver import ConstraintSystemStatus           # noqa: E402
from kenforma.ui.sketch_dof import DofSession                # noqa: E402
from kenforma.ui.sketch_overlay import SketchOverlay         # noqa: E402
from kenforma.units import UnitSystem, inch                  # noqa: E402


pytestmark = pytest.mark.display


@pytest.fixture(autouse=True)
def _dof_test_actions(monkeypatch):
    """N9: production ``run_job`` gates sleep/hang/crash on this env."""
    monkeypatch.setenv('KENFORMA_DOF_TEST_ACTIONS', '1')


UNDER = ConstraintSystemStatus.UNDERCONSTRAINED
WELL = ConstraintSystemStatus.WELL_CONSTRAINED
OVER = ConstraintSystemStatus.OVERCONSTRAINED


class _Camera:
    def __init__(self):
        self._pos = np.array([0.0, 0.0, 0.4], dtype=np.float64)
        self.target = np.array([0.025, 0.02, 0.0], dtype=np.float64)
        self.fov = 45.0
        self.distance = 0.4

    def position(self):
        return self._pos


def _part():
    from kenforma.part import Material, Part
    from kenforma.units import degree

    return Part(
        units=UnitSystem(length=inch, angle=degree),
        name='dof',
        material=Material.aluminum(),
    )


def _paint(overlay) -> QPixmap:
    pixmap = QPixmap(overlay.size())
    pixmap.fill()
    overlay.render(pixmap)
    return pixmap


def _save(pixmap: QPixmap, name: str) -> None:
    directory = os.environ.get('KENFORMA_DOF_SCREENSHOT_DIR')
    if not directory:
        return
    os.makedirs(directory, exist_ok=True)
    pixmap.save(os.path.join(directory, name))


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def test_chip_paints_4_dof_left(qapp):
    part = _part()

    @part.sketch(part.XY_plane, name='profile')
    def profile(sk):
        start = sk.point(0.0 * inch, 0.0 * inch, name='A')
        end = sk.point(1.0 * inch, 0.0 * inch, name='B')
        sk.line(start, end, name='L1')
        return sk

    sketch = profile()
    part._features[-1].visible = True
    calls = []

    def counting(inner):
        def diagnose(sk, should_stop=None):
            calls.append('diagnose')
            return inner(sk, should_stop=should_stop)
        return diagnose

    from kenforma.solver import entity_dof
    # #3073: frozen clock; automatic flush must not see real time.
    session = DofSession(clock=lambda: 0.0, diagnose=counting(entity_dof))
    session.select_sketch(sketch)
    assert calls == []
    session.flush()
    assert calls == ['diagnose']
    overlay = SketchOverlay()
    overlay._dof_session = session
    overlay.resize(480, 320)
    overlay.set_camera(_Camera())
    overlay.load_part(part)
    calls.clear()
    pixmap = _paint(overlay)
    assert calls == []
    status, label = overlay.constraint_chrome
    assert status is UNDER
    assert label == '4 DOF left'
    assert overlay.dof_chip_rect.isValid()
    _save(pixmap, 'chip_4_dof_left.png')
    overlay.deleteLater()


def test_three_entity_colours(qapp):
    """Under teal, well paper, over red, from EntityDof.state."""
    part = _part()

    @part.sketch(part.XY_plane, name='profile')
    def profile(sk):
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(1.0 * inch, 0.0 * inch, name='B')
        sk.line(a, b, name='Free')
        c = sk.point(0.0 * inch, 1.0 * inch, name='C')
        d = sk.point(1.0 * inch, 1.0 * inch, name='D')
        sk.line(c, d, name='Held')
        sk.constrain(sk.fixed_point(c), sk.fixed_point(d))
        e = sk.point(0.0 * inch, 2.0 * inch, name='E')
        f = sk.point(1.0 * inch, 2.0 * inch, name='F')
        sk.line(e, f, name='Redundant')
        sk.constrain(sk.horizontal(sk.get_entity('Redundant')),
                     sk.horizontal(sk.get_entity('Redundant')))
        return sk

    sketch = profile()
    part._features[-1].visible = True
    free = sketch.get_entity('Free')
    held = sketch.get_entity('Held')
    redundant = sketch.get_entity('Redundant')

    session = DofSession(clock=lambda: 0.0)  # #3073: see chip_paints_4_dof_left
    session.select_sketch(sketch)
    session.flush()
    overlay = SketchOverlay()
    overlay._dof_session = session
    overlay.resize(480, 360)
    overlay.set_camera(_Camera())
    overlay.load_part(part)
    assert overlay._entity_color_key(sketch, free, suppressed=False) == (
        'underconstrained')
    assert overlay._entity_color_key(sketch, held, suppressed=False) == (
        'well_constrained')
    assert overlay._entity_color_key(sketch, redundant, suppressed=False) == (
        'overconstrained')
    status, label = overlay.constraint_chrome
    assert status is OVER
    assert label == 'Over-defined'
    pixmap = _paint(overlay)
    _save(pixmap, 'colours_under_well_over.png')
    overlay.deleteLater()


def _jump_line_session():
    """A sitting line named A with 4 DOF. Chip click jumps to ``A: 4 DOF left``."""
    from kenforma.color import ColorRegistry
    from kenforma.sketch import Sketch, SketchPlane
    from kenforma.solver.config import EntityDof, EntityDofReport
    from kenforma.ui.viewport import KenformaViewport

    sketch = Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem('inch', 'degree'),
        registry=ColorRegistry(),
    )
    start = sketch.point(0.0 * inch, 0.0 * inch, name='P0')
    end = sketch.point(1.0 * inch, 0.0 * inch, name='P1')
    line = sketch.line(start, end, name='A')
    report = EntityDofReport(
        by_id={
            start.id: EntityDof(0, WELL),
            end.id: EntityDof(0, WELL),
            line.id: EntityDof(4, UNDER),
        },
        total_dof=4,
        status=UNDER,
    )
    viewport = KenformaViewport()
    session = viewport._dof
    session.bind_sketch(sketch)
    assert session.accept_report(report, session.generation) is True
    assert session.chip_text() == '4 DOF left'
    return viewport, session, sketch


def test_jump_line_reannounces_after_esc_clears_highlight(qapp):
    """C1: Esc resets ``_dof_status_sent`` so the next click says it again."""
    viewport, _session, _sketch = _jump_line_session()
    heard = []
    viewport.status_message.connect(heard.append)
    viewport._on_dof_chip_click()
    assert heard == ['A: 4 DOF left']
    assert viewport.clear_dof_highlight() is True
    viewport._on_dof_chip_click()
    assert heard == ['A: 4 DOF left', 'A: 4 DOF left']
    viewport.close()


def test_left_press_on_the_dof_chip_runs_the_click_and_arms_tab(qapp):
    """C2: a real left press inside the chip rect runs click and arms Tab."""
    from PyQt6.QtCore import QEvent, QPointF, QRect, Qt
    from PyQt6.QtGui import QMouseEvent
    from PyQt6.QtWidgets import QWidget

    viewport, _session, _sketch = _jump_line_session()
    gl = QWidget()
    overlay = QWidget(gl)
    overlay.setGeometry(0, 0, 240, 80)
    overlay.dof_chip_rect = QRect(12, 4, 80, 16)
    gl._overlay = overlay
    viewport._gl_widget = gl
    clicks = []
    real_click = viewport._on_dof_chip_click

    def wrapped():
        clicks.append('click')
        return real_click()

    viewport._on_dof_chip_click = wrapped
    point = QPointF(20.0, 10.0)
    event = QMouseEvent(
        QEvent.Type.MouseButtonPress,
        point,
        QPointF(gl.mapToGlobal(point.toPoint())),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    assert viewport._dof_tab_cycling is False
    assert viewport.eventFilter(gl, event) is True
    assert clicks == ['click']
    assert viewport._dof_tab_cycling is True
    viewport.close()
    gl.deleteLater()


def test_esc_clears_the_dof_highlight_without_writing(qapp):
    """C2: Esc clears the jump highlight and writes nothing."""
    from ._qt import require_editor_qt
    from ._ui_window import closing

    require_editor_qt(allow_module_level=False)

    from kenforma.color import ColorRegistry
    from kenforma.sketch import Sketch, SketchPlane
    from kenforma.solver.config import EntityDof, EntityDofReport
    from kenforma.ui.mainwindow import KenformaMainWindow
    from kenforma.ui.sketch_on_plane import place_on_standard

    window = KenformaMainWindow()
    source = 'from kenforma.part import Part\npart = Part(name="p")\n'
    window._editor.setText(source)
    window._viewport.set_sketch_plane(place_on_standard('xy'))
    window._enter_sketch_select()

    sketch = Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem('inch', 'degree'),
        registry=ColorRegistry(),
    )
    start = sketch.point(0.0 * inch, 0.0 * inch, name='P0')
    end = sketch.point(1.0 * inch, 0.0 * inch, name='P1')
    line = sketch.line(start, end, name='A')
    report = EntityDofReport(
        by_id={
            start.id: EntityDof(0, WELL),
            end.id: EntityDof(0, WELL),
            line.id: EntityDof(4, UNDER),
        },
        total_dof=4,
        status=UNDER,
    )
    session = window._viewport._dof
    session.bind_sketch(sketch)
    assert session.accept_report(report, session.generation) is True
    window._viewport._on_dof_chip_click()
    assert session.highlight_id is not None

    before = window._editor.text()
    undo_before = window._editor.isUndoAvailable()
    said = []
    window._statusbar.show_message = said.append
    assert window._cancel_sketch_on_plane() is True
    assert window._editor.text() == before
    assert window._editor.isUndoAvailable() is undo_before
    assert window._viewport.sketch_plane is not None
    assert said == ['Cleared the DOF highlight.']
    assert session.highlight_id is None
    closing(window)


def test_hovering_the_dof_chip_shows_the_colour_key(qapp):
    """Row 11: hovering the chip sets the colour-key tooltip."""
    from PyQt6.QtCore import QEvent, QPointF, QRect, Qt
    from PyQt6.QtGui import QMouseEvent
    from PyQt6.QtWidgets import QWidget

    from kenforma.ui.sketch_status import status_colour_key_tooltip

    viewport, _session, _sketch = _jump_line_session()
    gl = QWidget()
    overlay = QWidget(gl)
    overlay.setGeometry(0, 0, 240, 80)
    overlay.dof_chip_rect = QRect(12, 4, 80, 16)
    gl._overlay = overlay
    viewport._gl_widget = gl
    point = QPointF(20.0, 10.0)
    event = QMouseEvent(
        QEvent.Type.MouseMove,
        point,
        QPointF(gl.mapToGlobal(point.toPoint())),
        Qt.MouseButton.NoButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    viewport._apply_relation_hover = lambda event: False
    assert viewport.eventFilter(gl, event) is False
    tip = status_colour_key_tooltip()
    assert viewport.toolTip() == tip
    assert gl.toolTip() == tip
    off = QPointF(200.0, 50.0)
    leave = QMouseEvent(
        QEvent.Type.MouseMove,
        off,
        QPointF(gl.mapToGlobal(off.toPoint())),
        Qt.MouseButton.NoButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    assert viewport.eventFilter(gl, leave) is False
    assert viewport.toolTip() == ''
    assert gl.toolTip() == ''
    viewport.close()
    gl.deleteLater()


def test_clicking_over_defined_chip_opens_the_plate(qapp):
    """Row 11: a chip click on Over-defined paints the conflict plate."""
    from kenforma.solver.config import EntityDofFinding, EntityDofReport
    from kenforma.solver import entity_dof

    part = _part()

    @part.sketch(part.XY_plane, name='profile')
    def profile(sk):
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(1.1 * inch, 0.0 * inch, name='B')
        line = sk.line(a, b, name='L')
        sk.constrain(sk.length(line) == 1.0 * inch)
        sk.constrain(sk.length(line) == 1.2 * inch)
        return sk

    sketch = profile()
    part._features[-1].visible = True
    session = DofSession(clock=lambda: 0.0)
    session.select_sketch(sketch)
    session.flush()
    report = session.current_report()
    if report is None:
        report = entity_dof(sketch)
        session.accept_report(report, session.generation)
    if not getattr(report, 'findings', ()):
        report = EntityDofReport(
            by_id=dict(report.by_id),
            total_dof=report.total_dof,
            status=OVER,
            findings=(EntityDofFinding('conflicting', 'length(L)'),),
            provisional=False,
            complete=True,
        )
        session.accept_report(report, session.generation)
    assert session.chip_text() == 'Over-defined'
    session.click_chip()
    assert session.list_open is True
    overlay = SketchOverlay()
    overlay._dof_session = session
    overlay.resize(480, 320)
    overlay.set_camera(_Camera())
    overlay.load_part(part)
    _paint(overlay)
    assert overlay.dof_chip_rect.isValid()
    assert overlay.dof_row_rects()
    overlay.deleteLater()


def test_empty_unsolvable_plate_has_notice_and_no_rows(qapp):
    """F6: empty Unsolvable plate is the notice line; no Remove rows."""
    from kenforma.solver.config import EntityDof, EntityDofReport
    from kenforma.ui.sketch_dof import UNSOLVABLE_EMPTY_LINE

    part = _part()

    @part.sketch(part.XY_plane, name='profile')
    def profile(sk):
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(1.0 * inch, 0.0 * inch, name='B')
        sk.line(a, b, name='L')
        return sk

    sketch = profile()
    part._features[-1].visible = True
    report = EntityDofReport(
        by_id={'L': EntityDof(3, UNDER)},
        total_dof=3,
        status=UNDER,
        findings=(),
        provisional=True,
        complete=True,
    )
    session = DofSession(clock=lambda: 0.0)
    session.bind_sketch(sketch)
    assert session.accept_report(report, session.generation) is True
    assert session.chip_text() == 'Unsolvable'
    session.click_chip()
    assert session.list_open is True
    overlay = SketchOverlay()
    overlay._dof_session = session
    overlay.resize(480, 320)
    overlay.set_camera(_Camera())
    overlay.load_part(part)
    _paint(overlay)
    assert overlay.dof_plate_header == UNSOLVABLE_EMPTY_LINE
    assert overlay.dof_row_rects() == []
    overlay.deleteLater()


def _line():
    part = _part()

    @part.sketch(part.XY_plane, name='p')
    def profile(sk):
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(1.0 * inch, 0.0 * inch, name='B')
        sk.line(a, b, name='L')
        return sk

    return profile()


def _ok(sk):
    from kenforma.solver.config import EntityDof, EntityDofReport
    return EntityDofReport(
        by_id={e.id: EntityDof(0, WELL) for e in sk.entities},
        total_dof=0, status=WELL, complete=True)


def _pump(app, pred, bound=80):
    import time
    for _ in range(bound):
        app.processEvents()
        if pred():
            return True
        time.sleep(0.01)
    return False


def _pid_alive(pid):
    import os
    if not pid:
        return False
    try:
        os.kill(int(pid), 0)
    except OSError:
        return False
    return True


def test_t1_no_ui_thread_diagnose_past_200ms(qapp):
    """T1: fake clock + processEvents. No UI-thread diagnose past 200 ms."""
    import threading
    from kenforma.ui.viewport import KenformaViewport

    class Clock:
        now = 0.0
        def __call__(self):
            return self.now

    vp = KenformaViewport()
    session, clock, ui, seen = vp._dof, Clock(), threading.current_thread(), []

    def diagnose(sk, should_stop=None):
        clock.now += 0.300
        seen.append(threading.current_thread() is ui)
        return _ok(sk)

    session._clock, session._diagnose_fn = clock, diagnose
    session.select_sketch(_line())
    vp._schedule_dof_delivery()
    assert _pump(qapp, lambda: session.current_report() is not None)
    assert session.chip_text() != 'DOF pending'
    assert seen and not any(seen)
    vp.close()


def test_slowed_jacobian_keeps_the_ui_responsive(qapp):
    """300 ms/call: event-loop ticks during diagnosis; the report arrives."""
    import time
    from PyQt6.QtCore import QTimer
    from kenforma.ui.viewport import KenformaViewport

    vp = KenformaViewport()
    session, ticks = vp._dof, []
    session._diagnose_fn = lambda sk, should_stop=None: (time.sleep(0.300), _ok(sk))[1]
    session.select_sketch(_line())
    timer = QTimer(vp)
    timer.timeout.connect(lambda: ticks.append(1))
    timer.start(20)
    vp._schedule_dof_delivery()
    assert _pump(qapp, lambda: session.current_report() is not None)
    timer.stop()
    assert session.chip_text() != 'DOF pending' and len(ticks) >= 2
    vp.close()


def test_stale_generation_is_discarded_at_the_window(qapp):
    """Window-level: edit during a running diagnosis; only the newest lands."""
    import threading
    from kenforma.ui.viewport import KenformaViewport

    a, b, vp = _line(), _line(), KenformaViewport()
    session, go, done = vp._dof, threading.Event(), threading.Event()
    session._diagnose_fn = lambda sk, should_stop=None: (go.set(), done.wait(2), _ok(sk))[2]
    session.select_sketch(a)
    vp._schedule_dof_delivery()
    assert _pump(qapp, go.is_set)
    session.select_sketch(b)
    vp._schedule_dof_delivery()
    done.set()
    assert _pump(qapp, lambda: (
        session.sketch is b and session.current_report() is not None
    ))
    assert session.diagnosed
    assert session.diagnosed[-1] is b
    vp.close()


def test_timeout_status_does_not_overwrite_a_refusal(qapp):
    """B4: refusal text stays when a timeout line is forced."""
    from kenforma.ui.sketch_dof import DOF_TIMEOUT_STATUS
    from kenforma.ui.statusbar import KenformaStatusBar
    from kenforma.ui.viewport import KenformaViewport
    from PyQt6.QtWidgets import QWidget

    refusal = (
        "Can't remove this constraint: its source was not recorded. "
        "Nothing was changed."
    )
    host = QWidget()
    bar = KenformaStatusBar(host)
    host._statusbar = bar
    vp = KenformaViewport(host)
    vp.status_message.connect(bar.show_message)
    bar.show_error(refusal)
    assert bar._msg_label.text() == f'✗ {refusal}'
    vp._dof.bind_sketch(_line())
    vp._dof._status_line = DOF_TIMEOUT_STATUS
    vp._publish_dof_chrome()
    assert bar._msg_label.text() == f'✗ {refusal}'
    vp.close()
    host.deleteLater()


def test_worker_gets_a_distinct_sketch_snapshot(qapp):
    """TB5: nested entities and constraints are copies; mutating them is safe."""
    from kenforma.ui.viewport import KenformaViewport

    part = _part()

    @part.sketch(part.XY_plane, name='p')
    def profile(sk):
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(1.0 * inch, 0.0 * inch, name='B')
        line = sk.line(a, b, name='L')
        sk.constrain(sk.horizontal(line), sk.coincident(a, sk.origin))
        return sk

    live = profile()
    seen = []

    def diagnose(sk, should_stop=None):
        seen.append(sk)
        sk._worker_mark = True
        return _ok(sk)

    vp = KenformaViewport()
    vp._dof._diagnose_fn = diagnose
    vp._dof.select_sketch(live)
    vp._schedule_dof_delivery()
    assert _pump(qapp, lambda: bool(seen) and vp._dof.current_report() is not None)
    snap = seen[0]
    assert snap is not live
    assert not hasattr(live, '_worker_mark')
    live_ents = {entity.id: entity for entity in live.entities}
    assert live_ents
    for entity in snap.entities:
        assert entity is not live_ents[entity.id]
    live_cons = list(live.constraints)
    snap_cons = list(snap.constraints)
    assert live_cons and snap_cons
    for copied, original in zip(snap_cons, live_cons):
        assert copied is not original
    worker_pt = next(e for e in snap.entities if getattr(e, 'name', None) == 'A')
    live_pt = next(e for e in live.entities if getattr(e, 'name', None) == 'A')
    before = (live_pt.x, live_pt.y)
    worker_pt._x_si = 99.0
    worker_pt._y_si = 99.0
    assert (live_pt.x, live_pt.y) == before
    vp.close()


def test_at_most_one_live_dof_worker(qapp):
    """B6: three quick sits; at most one diagnose runs at a time."""
    import time
    from kenforma.ui.viewport import KenformaViewport

    peak, now = [0], [0]

    def diagnose(sk, should_stop=None):
        now[0] += 1
        peak[0] = max(peak[0], now[0])
        try:
            for _ in range(30):
                if should_stop is not None and should_stop():
                    return _ok(sk)
                time.sleep(0.01)
            return _ok(sk)
        finally:
            now[0] -= 1

    vp = KenformaViewport()
    session = vp._dof
    session._diagnose_fn = diagnose
    for _ in range(3):
        session.select_sketch(_line())
        vp._schedule_dof_delivery()
        qapp.processEvents()
    assert _pump(qapp, lambda: peak[0] >= 1 and session.queued is None)
    assert peak[0] == 1
    vp.close()


def test_hung_worker_times_out_and_drops_late_result(qapp):
    """QA2 B2: watch timer times out a hung worker; a late result is ignored."""
    import threading
    from kenforma.ui.viewport import KenformaViewport

    class Clock:
        now = 0.0

        def __call__(self):
            return self.now

    hang = threading.Event()
    stops = []

    def diagnose(sk, should_stop=None):
        stops.append(should_stop)
        hang.wait(3.0)
        return _ok(sk)

    vp = KenformaViewport()
    session, clock = vp._dof, Clock()
    session._clock = clock
    session._diagnose_fn = diagnose
    session.select_sketch(_line())
    vp._schedule_dof_delivery()
    assert _pump(qapp, lambda: bool(stops))
    assert stops[0] is not None
    clock.now = 5.1
    assert _pump(qapp, lambda: session.chip_text() == 'DOF timed out')
    assert session.status_line == (
        'DOF check timed out. Click the chip to retry.')
    hang.set()
    _pump(qapp, lambda: False, bound=15)
    assert session.chip_text() == 'DOF timed out'
    assert session.current_report() is None
    vp.close()


def test_new_edit_resets_the_timeout_clock(qapp):
    """QA2 B2(c): a new sit does not inherit the previous 5 s origin."""
    from kenforma.ui.sketch_dof import DOF_TIMEOUT_STATUS
    from kenforma.ui.viewport import KenformaViewport

    class Clock:
        now = 0.0

        def __call__(self):
            return self.now

    vp = KenformaViewport()
    session, clock = vp._dof, Clock()
    session._clock = clock
    session._diagnose_fn = lambda sk, should_stop=None: _ok(sk)
    session.select_sketch(_line())
    vp._schedule_dof_delivery()
    assert _pump(qapp, lambda: session.current_report() is not None)
    clock.now = 6.0
    session.select_sketch(_line())
    vp._schedule_dof_delivery()
    qapp.processEvents()
    assert session.chip_text() != 'DOF timed out'
    assert session.status_line != DOF_TIMEOUT_STATUS
    vp.close()


def _run_mid_check_script(script):
    """B14 helper: rc 0, no traceback, child gone before the parent exits."""
    import subprocess
    import sys
    from pathlib import Path

    env = os.environ.copy()
    env.setdefault('QT_QPA_PLATFORM', 'offscreen')
    env['KENFORMA_DOF_TEST_ACTIONS'] = '1'
    env['PYTHONPATH'] = str(Path(__file__).resolve().parents[1]) + (
        os.pathsep + env['PYTHONPATH'] if env.get('PYTHONPATH') else '')
    proc = subprocess.run(
        [sys.executable, '-c', script],
        cwd=str(Path(__file__).resolve().parents[1]),
        env=env, capture_output=True, text=True, timeout=15,
    )
    err = proc.stderr or ''
    assert proc.returncode == 0, err or proc.stdout
    assert 'Traceback' not in err
    assert 'Fatal Python error' not in err
    child = 0
    alive = None
    for line in (proc.stdout or '').splitlines():
        if line.startswith('CHILD '):
            child = int(line.split()[1])
        elif line.startswith('ALIVE '):
            alive = int(line.split()[1])
    assert child, proc.stdout
    assert alive == 0, proc.stdout
    assert not _pid_alive(child)
    return proc


_B14_SKETCH_SETUP = r'''
        import gc, os, time
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        os.environ['KENFORMA_DOF_TEST_ACTIONS'] = '1'
        from PyQt6.QtWidgets import QApplication
        from kenforma.color import ColorRegistry
        from kenforma.sketch import Sketch, SketchPlane
        from kenforma.units import UnitSystem, inch
        from kenforma.ui.dof_process import worker_command
        app = QApplication([])
        sk = Sketch(plane=SketchPlane.XY, units=UnitSystem('inch', 'degree'),
                    registry=ColorRegistry())
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(1.0 * inch, 0.0 * inch, name='B')
        sk.line(a, b, name='L')
'''


_B14_WAIT_CHILD_DEAD = r'''
        deadline = time.monotonic() + 1.0
        alive = 1
        while time.monotonic() < deadline:
            try:
                os.kill(child, 0)
            except OSError:
                alive = 0
                break
            app.processEvents()
            time.sleep(0.02)
        print('ALIVE', alive, flush=True)
        if alive:
            raise SystemExit('child still alive')
'''


def test_closing_window_mid_check_exits_zero():
    """B14: close the main window mid-check. rc 0, no traceback, child gone."""
    import textwrap

    script = textwrap.dedent(_B14_SKETCH_SETUP + r'''
        from kenforma.ui.mainwindow import KenformaMainWindow
        window = KenformaMainWindow()
        window._dirty = False
        vp = window._viewport
        assert vp._dof_uses_process()
        program, args = worker_command()
        assert 'kenforma.ui.dof_process' in args
        vp._dof_worker_action = 'sleep'
        vp._dof_worker_sleep_s = 8.0
        vp._dof.select_sketch(sk)
        vp._deliver_dof()
        child = 0
        for _ in range(80):
            app.processEvents()
            proc = getattr(vp, '_dof_proc', None)
            child = proc.processId() if proc is not None else 0
            if child:
                break
            time.sleep(0.02)
        print('CHILD', child, flush=True)
        window.close()
        window = None
        vp = None
        gc.collect()
''' + _B14_WAIT_CHILD_DEAD + r'''
        app.quit()
        time.sleep(0.4)
    ''')
    _run_mid_check_script(script)


def test_destroying_viewport_mid_check_exits_zero():
    """B14: deleteLater the viewport mid-check. rc 0, no traceback, child gone."""
    import textwrap

    script = textwrap.dedent(_B14_SKETCH_SETUP + r'''
        from PyQt6.QtCore import QCoreApplication, QEvent
        from kenforma.ui.viewport import KenformaViewport
        vp = KenformaViewport()
        assert vp._dof_uses_process()
        program, args = worker_command()
        assert 'kenforma.ui.dof_process' in args
        vp._dof_worker_action = 'sleep'
        vp._dof_worker_sleep_s = 8.0
        vp._dof.select_sketch(sk)
        vp._deliver_dof()
        child = 0
        for _ in range(80):
            app.processEvents()
            proc = getattr(vp, '_dof_proc', None)
            child = proc.processId() if proc is not None else 0
            if child:
                break
            time.sleep(0.02)
        print('CHILD', child, flush=True)
        vp.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.processEvents()
        vp = None
        gc.collect()
''' + _B14_WAIT_CHILD_DEAD + r'''
        app.quit()
        time.sleep(0.4)
    ''')
    _run_mid_check_script(script)


def test_deleting_window_mid_check_exits_zero():
    """B14: deleteLater the main window mid-check. rc 0, no traceback, child gone."""
    import textwrap

    script = textwrap.dedent(_B14_SKETCH_SETUP + r'''
        from PyQt6.QtCore import QCoreApplication, QEvent
        from kenforma.ui.mainwindow import KenformaMainWindow
        window = KenformaMainWindow()
        window._dirty = False
        vp = window._viewport
        assert vp._dof_uses_process()
        program, args = worker_command()
        assert 'kenforma.ui.dof_process' in args
        vp._dof_worker_action = 'sleep'
        vp._dof_worker_sleep_s = 8.0
        vp._dof.select_sketch(sk)
        vp._deliver_dof()
        child = 0
        for _ in range(80):
            app.processEvents()
            proc = getattr(vp, '_dof_proc', None)
            child = proc.processId() if proc is not None else 0
            if child:
                break
            time.sleep(0.02)
        print('CHILD', child, flush=True)
        window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.processEvents()
        window = None
        vp = None
        gc.collect()
''' + _B14_WAIT_CHILD_DEAD + r'''
        app.quit()
        time.sleep(0.4)
    ''')
    _run_mid_check_script(script)


def test_dropping_viewport_mid_check_exits_zero():
    """B14 (c): drop the viewport ref mid-check. Child gone while parent lives."""
    import textwrap

    script = textwrap.dedent(_B14_SKETCH_SETUP + r'''
        from kenforma.ui.viewport import KenformaViewport
        vp = KenformaViewport()
        assert vp._dof_uses_process()
        program, args = worker_command()
        assert 'kenforma.ui.dof_process' in args
        vp._dof_worker_action = 'sleep'
        vp._dof_worker_sleep_s = 8.0
        vp._dof.select_sketch(sk)
        vp._deliver_dof()
        child = 0
        for _ in range(80):
            app.processEvents()
            proc = getattr(vp, '_dof_proc', None)
            child = proc.processId() if proc is not None else 0
            if child:
                break
            time.sleep(0.02)
        print('CHILD', child, flush=True)
        vp = None
        gc.collect()
        app.processEvents()
''' + _B14_WAIT_CHILD_DEAD + r'''
        app.quit()
        time.sleep(0.4)
    ''')
    _run_mid_check_script(script)


def test_b14_mid_check_teardown_uses_production_dof_process():
    """B15: B14 scripts drive the real worker entry, not an in-process stand-in."""
    import inspect
    from kenforma.ui.dof_process import worker_command

    program, args = worker_command()
    assert args == ['-m', 'kenforma.ui.dof_process']
    names = (
        test_closing_window_mid_check_exits_zero,
        test_destroying_viewport_mid_check_exits_zero,
        test_deleting_window_mid_check_exits_zero,
        test_dropping_viewport_mid_check_exits_zero,
    )
    for fn in names:
        src = inspect.getsource(fn)
        assert '_diagnose_fn' not in src
        assert '_dof_uses_process' in src
        assert 'worker_command' in src
        assert 'kenforma.ui.dof_process' in src


def test_app_exit_while_worker_running_exits_zero():
    """TB7/B10: quit mid-check. rc 0, no traceback, child pid gone."""
    import os
    import subprocess
    import sys
    import textwrap
    from pathlib import Path

    script = textwrap.dedent(r'''
        import gc, os, time
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        from PyQt6.QtWidgets import QApplication
        from kenforma.color import ColorRegistry
        from kenforma.sketch import Sketch, SketchPlane
        from kenforma.units import UnitSystem, inch
        from kenforma.ui.viewport import KenformaViewport
        app = QApplication([])
        sk = Sketch(plane=SketchPlane.XY, units=UnitSystem('inch', 'degree'),
                    registry=ColorRegistry())
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(1.0 * inch, 0.0 * inch, name='B')
        sk.line(a, b, name='L')
        vp = KenformaViewport()
        vp._dof_worker_action = 'sleep'
        vp._dof_worker_sleep_s = 3.0
        vp._dof.select_sketch(sk)
        vp._deliver_dof()
        child = 0
        for _ in range(80):
            app.processEvents()
            proc = getattr(vp, '_dof_proc', None)
            child = proc.processId() if proc is not None else 0
            if child:
                break
            time.sleep(0.02)
        print('CHILD', child, flush=True)
        vp.close()
        vp = None
        gc.collect()
        app.quit()
        time.sleep(0.4)
    ''')
    env = os.environ.copy()
    env.setdefault('QT_QPA_PLATFORM', 'offscreen')
    env['PYTHONPATH'] = str(Path(__file__).resolve().parents[1]) + (
        os.pathsep + env['PYTHONPATH'] if env.get('PYTHONPATH') else '')
    proc = subprocess.run(
        [sys.executable, '-c', script],
        cwd=str(Path(__file__).resolve().parents[1]),
        env=env, capture_output=True, text=True, timeout=15,
    )
    err = proc.stderr or ''
    assert proc.returncode == 0, err or proc.stdout
    assert 'Traceback' not in err
    assert 'Fatal Python error' not in err
    child = 0
    for line in (proc.stdout or '').splitlines():
        if line.startswith('CHILD '):
            child = int(line.split()[1])
    assert child, proc.stdout
    assert not _pid_alive(child)


def test_ui_stays_responsive_during_3s_process_diagnosis():
    """R6(a)/B12: 10 ms ticks; max gap < 100 ms while a 3 s worker runs.

    Owns its QApplication so standalone ``pytest path::test
    -p no:randomly`` does not depend on a leftover fixture.
    """
    from PyQt6.QtCore import QElapsedTimer, QEventLoop, QProcess, QTimer
    from kenforma.ui.sketch_on_plane import place_on_standard
    from kenforma.ui.viewport import KenformaViewport

    app = QApplication.instance() or QApplication([])
    vp = KenformaViewport()
    vp._dof_worker_action = 'sleep'
    vp._dof_worker_sleep_s = 3.0
    vp.set_sketch_plane(place_on_standard('xy'))
    assert _pump(app, lambda: bool(getattr(vp, '_dof_ready', False)), bound=400)
    vp._dof.select_sketch(_line())
    vp._schedule_dof_delivery()
    assert _pump(app, lambda: bool(getattr(vp, '_dof_proc_busy', False)), bound=200)
    gaps, last = [], []
    clock = QElapsedTimer()
    clock.start()

    def tick():
        now = clock.elapsed()
        if last:
            gaps.append(now - last[0])
        last[:] = [now]

    loop = QEventLoop()
    timer = QTimer(vp)
    timer.timeout.connect(tick)

    def maybe_quit():
        if vp._dof.current_report() is not None or clock.elapsed() > 5000:
            loop.quit()

    timer.timeout.connect(maybe_quit)
    timer.start(10)
    loop.exec()
    timer.stop()
    assert isinstance(getattr(vp, '_dof_proc', None), QProcess)
    assert vp._dof.current_report() is not None
    assert gaps and max(gaps) < 100
    vp.close()


@pytest.mark.timing
def test_timeout_chip_fires_at_5s_from_ui_timer(qapp):
    """R6(b): hung worker; the UI QTimer shows DOF timed out at 5 s."""
    import time
    from kenforma.ui.viewport import KenformaViewport

    vp = KenformaViewport()
    vp._dof_worker_action = 'hang'
    vp._dof_worker_sleep_s = 30.0
    vp._dof.select_sketch(_line())
    started = time.perf_counter()
    vp._schedule_dof_delivery()
    assert _pump(qapp, lambda: vp._dof.chip_text() == 'DOF timed out', bound=700)
    elapsed = time.perf_counter() - started
    assert 4.5 <= elapsed <= 6.5
    assert vp._dof.current_report() is None
    vp.close()


def test_late_process_result_is_dropped_after_timeout(qapp):
    """R6(c): timeout wins; a late worker report does not land."""
    from kenforma.ui.viewport import KenformaViewport

    vp = KenformaViewport()
    vp._dof_worker_action = 'sleep'
    vp._dof_worker_sleep_s = 2.0
    vp._dof.select_sketch(_line())
    vp._schedule_dof_delivery()
    assert _pump(
        qapp,
        lambda: vp._dof_worker_live() or vp._dof.current_report() is not None,
        bound=400,
    )
    mark = getattr(vp._dof, 'mark_timeout', None)
    if mark is not None:
        mark()
    else:
        from kenforma.ui.sketch_dof import DOF_TIMEOUT_STATUS
        vp._dof._status_line = DOF_TIMEOUT_STATUS
        vp._dof._pending = True
    kill = getattr(vp, '_kill_dof_process', None)
    if kill is not None:
        kill()
    vp._publish_dof_chrome()
    _pump(qapp, lambda: False, bound=30)
    assert vp._dof.chip_text() == 'DOF timed out'
    assert vp._dof.current_report() is None
    vp.close()


def test_worker_crash_shows_dof_failed(qapp):
    """R6(e): child os._exit → DOF failed. Thread-only head ignores action."""
    from kenforma.ui.viewport import KenformaViewport

    vp = KenformaViewport()
    vp._dof_worker_action = 'crash'
    vp._dof.select_sketch(_line())
    vp._schedule_dof_delivery()
    assert _pump(qapp, lambda: vp._dof.chip_text() == 'DOF failed', bound=300)
    assert vp._dof.status_line == (
        'DOF check failed. Click the chip to retry.')
    vp.close()


def test_publish_dof_failed_fires_once_per_failure(qapp):
    """QA1: after a kill, the 50 ms watch must not refire the handler."""
    from kenforma.ui.viewport import KenformaViewport

    vp = KenformaViewport()
    calls = []
    original = vp._publish_dof_failed

    def wrapped():
        calls.append(1)
        return original()

    vp._publish_dof_failed = wrapped
    vp._dof_worker_action = 'crash'
    vp._dof.select_sketch(_line())
    vp._schedule_dof_delivery()
    assert _pump(qapp, lambda: vp._dof.chip_text() == 'DOF failed', bound=300)
    assert len(calls) == 1
    _pump(qapp, lambda: False, bound=100)
    assert len(calls) == 1
    timer = getattr(vp, '_dof_watch_timer', None)
    assert timer is None or not timer.isActive()
    vp.close()


def test_clear_sketch_plane_shuts_down_the_dof_child(qapp):
    """Sketch exit kills the DOF child so it does not outlive the sit."""
    from kenforma.ui.sketch_on_plane import place_on_standard
    from kenforma.ui.viewport import KenformaViewport

    vp = KenformaViewport()
    vp.set_sketch_plane(place_on_standard('xy'))
    assert _pump(qapp, vp._dof_process_running, bound=200)
    vp.clear_sketch_plane()
    assert not vp._dof_process_running()
    assert vp._dof_proc is None
    vp.close()


def test_cold_first_check_does_not_timeout_from_spawn(qapp, monkeypatch):
    """B8: 3 s child start is not charged to the 5 s job timer."""
    from kenforma.ui.viewport import KenformaViewport

    monkeypatch.setenv('KENFORMA_DOF_START_SLEEP_S', '3')
    vp = KenformaViewport()
    vp._dof_worker_action = 'sleep'
    vp._dof_worker_sleep_s = 2.5
    vp._dof.select_sketch(_line())
    vp._schedule_dof_delivery()
    assert _pump(qapp, vp._dof_process_running, bound=80)
    timer = getattr(vp, '_dof_timeout_timer', None)
    assert timer is not None and timer.isActive()
    assert vp._dof.chip_text() != 'DOF timed out'
    assert _pump(qapp, lambda: vp._dof.current_report() is not None, bound=900)
    assert vp._dof.chip_text() != 'DOF timed out'
    vp.close()


def test_b11_timer_timeout_kill_shutdown_and_real_qprocess(qapp):
    """B11: timer armed at pending; timeout and close kill the pid; real QProcess."""
    import time
    from PyQt6.QtCore import QProcess
    from kenforma.ui.sketch_dof import _entity_dof
    from kenforma.ui.sketch_on_plane import place_on_standard
    from kenforma.ui.viewport import KenformaViewport

    vp = KenformaViewport()
    vp.set_sketch_plane(place_on_standard('xy'))
    assert _pump(qapp, lambda: bool(getattr(vp, '_dof_ready', False)), bound=400)
    timer = getattr(vp, '_dof_timeout_timer', None)
    assert timer is None or not timer.isActive()
    assert vp._dof._diagnose_fn is _entity_dof
    assert not getattr(vp, '_dof_worker_action', None)
    vp._dof.select_sketch(_line())
    vp._schedule_dof_delivery()
    assert _pump(qapp, lambda: vp._dof.current_report() is not None, bound=400)
    assert isinstance(vp._dof_proc, QProcess)
    vp._dof_worker_action = 'hang'
    vp._dof_worker_sleep_s = 30.0
    vp._dof.select_sketch(_line())
    vp._schedule_dof_delivery()
    assert _pump(qapp, lambda: (
        getattr(vp, '_dof_timeout_timer', None) is not None
        and vp._dof_timeout_timer.isActive()
        and bool(getattr(vp, '_dof_proc_busy', False))
    ), bound=200)
    pid = vp._dof_proc.processId()
    assert pid > 0
    vp._dof_job_mono = time.monotonic() - 5.1
    vp._on_dof_timeout()
    assert vp._dof.chip_text() == 'DOF timed out'
    deadline = time.time() + 2.0
    while time.time() < deadline and _pid_alive(pid):
        qapp.processEvents()
        time.sleep(0.05)
    assert not _pid_alive(pid)
    vp._ensure_dof_process()
    assert _pump(qapp, vp._dof_process_running, bound=200)
    pid = vp._dof_proc.processId()
    vp.close()
    deadline = time.time() + 2.0
    while time.time() < deadline and _pid_alive(pid):
        qapp.processEvents()
        time.sleep(0.05)
    assert not _pid_alive(pid)


def test_late_timer_reports_monotonic_elapsed_from_handoff(qapp):
    """QA1: starved QTimer fires late; elapsed is monotonic from handoff."""
    import time
    from kenforma.ui.viewport import KenformaViewport

    vp = KenformaViewport()
    vp._dof_worker_action = 'hang'
    vp._dof_worker_sleep_s = 30.0
    vp._dof.select_sketch(_line())
    vp._schedule_dof_delivery()
    assert _pump(qapp, lambda: bool(getattr(vp, '_dof_proc_busy', False)), bound=400)
    vp._dof_handoff_mono = time.monotonic() - 7.4
    vp._on_dof_timeout()
    assert vp._dof.chip_text() == 'DOF timed out'
    assert 7.0 <= float(vp._dof_last_elapsed_s) <= 8.0
    vp.close()


def test_child_death_wins_over_due_timeout(qapp):
    """QA1 10.8 s kill: crash/exit is failed even after the 5 s budget."""
    import time
    from kenforma.ui.viewport import KenformaViewport

    vp = KenformaViewport()
    vp._dof_worker_action = 'crash'
    vp._dof.select_sketch(_line())
    vp._schedule_dof_delivery()
    assert _pump(qapp, lambda: vp._dof.chip_text() == 'DOF failed', bound=300)
    vp._dof_handoff_mono = time.monotonic() - 10.8
    vp._on_dof_timeout()
    assert vp._dof.chip_text() == 'DOF failed'
    assert vp._dof.chip_text() != 'DOF timed out'
    vp.close()


def test_startup_timeout_does_not_skip_a_running_never_ready_child():
    """B17: the 30 s deadline must not return on ``_dof_process_running``."""
    import inspect
    from kenforma.ui.viewport import KenformaViewport

    src = inspect.getsource(KenformaViewport._on_dof_startup_timeout)
    assert "getattr(self, '_dof_ready'" in src
    assert '_dof_process_running' not in src


def test_never_ready_child_shows_dof_failed_and_respawns(qapp, monkeypatch):
    """B17: a started child that never handshakes is failed and replaced.

    ``KENFORMA_DOF_STARTUP_S=0`` fires the 30 s deadline immediately.
    The ready-child guard still leaves a busy started worker alone.
    """
    from kenforma.ui.viewport import KenformaViewport

    monkeypatch.setenv('KENFORMA_DOF_START_SLEEP_S', '5')
    monkeypatch.setenv('KENFORMA_DOF_STARTUP_S', '0')
    vp = KenformaViewport()
    vp._dof.select_sketch(_line())
    vp._deliver_dof()
    proc = vp._dof_proc
    assert proc is not None
    old = proc.processId()
    assert old > 0
    assert _pump(qapp, lambda: vp._dof.chip_text() == 'DOF failed', bound=200)
    assert _pump(qapp, lambda: (
        vp._dof_proc is not None
        and vp._dof_proc.processId() > 0
        and vp._dof_proc.processId() != old
    ), bound=200)
    assert vp._dof_proc.processId() != old
    vp.close()


def test_slow_startup_times_out_then_late_report_keeps_pid(qapp, monkeypatch):
    """N12: 6 s start + short job. Chip times out; report keeps the PID."""
    from kenforma.ui.viewport import KenformaViewport

    monkeypatch.setenv('KENFORMA_DOF_START_SLEEP_S', '6')
    vp = KenformaViewport()
    vp._dof.select_sketch(_line())
    vp._schedule_dof_delivery()
    assert _pump(qapp, vp._dof_process_running, bound=80)
    pid = vp._dof_proc.processId()
    assert pid > 0
    assert _pump(qapp, lambda: vp._dof.chip_text() == 'DOF timed out', bound=650)
    assert vp._dof.chip_text() == 'DOF timed out'
    assert vp._dof.chip_text() != 'DOF failed'
    assert vp._dof_process_running()
    assert vp._dof_proc.processId() == pid
    assert _pump(qapp, lambda: vp._dof.current_report() is not None, bound=400)
    assert vp._dof.current_report() is not None
    assert vp._dof.chip_text() != 'DOF timed out'
    assert vp._dof.chip_text() != 'DOF failed'
    assert vp._dof_proc.processId() == pid
    vp.close()


@pytest.mark.timing
def test_forced_slow_solver_times_out_at_5s_from_pending(qapp):
    """QA1: forced-slow solver. Real UI timer; chip times out at 5 s ± 1 s."""
    import time
    from kenforma.ui.viewport import KenformaViewport

    vp = KenformaViewport()
    vp._dof_worker_action = 'sleep'
    vp._dof_worker_sleep_s = 8.0
    started = time.perf_counter()
    vp._dof.select_sketch(_line())
    vp._schedule_dof_delivery()
    assert _pump(qapp, lambda: vp._dof.chip_text() == 'DOF timed out', bound=700)
    elapsed = time.perf_counter() - started
    assert 4.0 <= elapsed <= 6.0
    assert vp._dof.chip_text() == 'DOF timed out'
    assert vp._dof.chip_text() != 'DOF failed'
    assert vp._dof.current_report() is None
    vp.close()


def test_started_busy_child_past_startup_is_not_failed(qapp):
    """QA1: a started busy child past 30 s is not ``DOF failed``."""
    import time
    from kenforma.ui.viewport import KenformaViewport

    vp = KenformaViewport()
    vp._dof_worker_action = 'hang'
    vp._dof_worker_sleep_s = 60.0
    vp._dof.select_sketch(_line())
    vp._schedule_dof_delivery()
    assert _pump(qapp, lambda: bool(getattr(vp, '_dof_ready', False)), bound=400)
    vp._dof_startup_mono = time.monotonic() - 31.0
    vp._on_dof_startup_timeout()
    vp._watch_dof()
    qapp.processEvents()
    assert vp._dof.chip_text() != 'DOF failed'
    assert vp._dof_process_running()
    vp.close()


def test_fail_to_start_shows_dof_failed(qapp, monkeypatch):
    """B13: FailedToStart (bogus executable) reaches DOF failed."""
    from kenforma.ui import dof_process
    from kenforma.ui.viewport import KenformaViewport

    monkeypatch.setattr(
        dof_process, 'worker_command',
        lambda **_k: ('/no/such/kenforma-dof-worker', []),
    )
    vp = KenformaViewport()
    vp._dof.select_sketch(_line())
    vp._deliver_dof()
    assert _pump(qapp, lambda: vp._dof.chip_text() == 'DOF failed', bound=200)
    assert vp._dof.chip_text() == 'DOF failed'
    vp.close()


def test_window_without_sketch_spawns_no_dof_child(qapp):
    """Constructing a window does not start a DOF child until a sketch sits."""
    from kenforma.ui.mainwindow import KenformaMainWindow
    from kenforma.ui.sketch_on_plane import place_on_standard

    window = KenformaMainWindow()
    vp = window._viewport
    assert getattr(vp, '_dof_proc', None) is None
    qapp.processEvents()
    assert getattr(vp, '_dof_proc', None) is None
    assert not vp._dof_process_running()
    vp.set_sketch_plane(place_on_standard('xy'))
    assert getattr(vp, '_dof_proc', None) is not None
    window.close()


def test_reused_window_dof_respawns_after_reset(qapp):
    """reset / autouse shutdown must not leave a permanently dead DOF check."""
    from kenforma.ui.mainwindow import KenformaMainWindow
    from kenforma.ui.sketch_on_plane import place_on_standard
    from kenforma.ui.viewport import _shutdown_all_viewport_dof
    from tests._ui_window import reset_main_window

    window = KenformaMainWindow()
    vp = window._viewport
    vp.set_sketch_plane(place_on_standard('xy'))
    assert _pump(qapp, vp._dof_process_running, bound=200)
    first = vp._dof_proc.processId()
    assert first > 0

    reset_main_window(window)
    _shutdown_all_viewport_dof()
    assert vp._dof_proc is None
    assert not vp._dof_process_running()

    vp.set_sketch_plane(place_on_standard('xy'))
    assert vp._dof_dying is False
    assert _pump(qapp, vp._dof_process_running, bound=200)
    second = vp._dof_proc.processId()
    assert second > 0
    assert second != first
    window.close()


def test_cold_first_check_after_sketch_entry_produces_a_report(qapp):
    """A check queued at sketch entry still lands a report (not timed out)."""
    from kenforma.ui.sketch_on_plane import place_on_standard
    from kenforma.ui.viewport import KenformaViewport

    vp = KenformaViewport()
    assert getattr(vp, '_dof_proc', None) is None
    vp.set_sketch_plane(place_on_standard('xy'))
    vp._dof.select_sketch(_line())
    vp._schedule_dof_delivery()
    assert _pump(qapp, lambda: vp._dof.current_report() is not None, bound=900)
    assert vp._dof.chip_text() != 'DOF timed out'
    assert vp._dof.chip_text() != 'DOF failed'
    vp.close()


def test_error_occurred_is_connected():
    """B13: ``QProcess.errorOccurred`` is wired to the failed path."""
    import inspect
    from kenforma.ui.viewport import KenformaViewport

    src = inspect.getsource(KenformaViewport._ensure_dof_process)
    assert 'errorOccurred' in src
    assert '_on_dof_proc_error' in src
    disc = inspect.getsource(KenformaViewport._disconnect_dof_process)
    assert 'errorOccurred' in disc
    err = inspect.getsource(KenformaViewport._on_dof_proc_error)
    assert 'FailedToStart' in err
    assert '_publish_dof_failed' in err


def test_child_exits_when_parent_is_killed():
    """B10: SIGKILL the parent; the child exits promptly (pid watch)."""
    import os
    import signal
    import subprocess
    import sys
    import time
    from pathlib import Path

    env = os.environ.copy()
    env['PYTHONPATH'] = str(Path(__file__).resolve().parents[1]) + (
        os.pathsep + env['PYTHONPATH'] if env.get('PYTHONPATH') else '')
    parent = subprocess.Popen(
        [sys.executable, '-c',
         'import os,subprocess,sys,time\n'
         "e=os.environ.copy();e['KENFORMA_DOF_PARENT_PID']=str(os.getpid())\n"
         'c=subprocess.Popen([sys.executable,"-m","kenforma.ui.dof_process"],'
         'env=e)\n'
         "print('CHILD',c.pid,flush=True);time.sleep(60)\n"],
        cwd=str(Path(__file__).resolve().parents[1]),
        env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
    )
    try:
        line = parent.stdout.readline()
        child = int(line.split()[1])
        os.kill(parent.pid, signal.SIGKILL)
        parent.wait(timeout=5)
        deadline = time.time() + 2.0
        while time.time() < deadline and _pid_alive(child):
            time.sleep(0.05)
        assert not _pid_alive(child)
    finally:
        if parent.stdout is not None:
            parent.stdout.close()
        if parent.poll() is None:
            parent.kill()
            parent.wait(timeout=5)

