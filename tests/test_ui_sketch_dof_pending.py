"""
#3374: Edit Sketch DOF report must arrive (or fail visibly).

QA1 saw the chip stuck on ``DOF pending`` after sitting ``profile``
when a hidden offset-XY sketch ``other`` was also in the tree. The
automatic 200 ms budget was keyed from ``DofRequest.started_at`` at
queue time. ``KenformaViewport._schedule_dof_delivery`` then defers
``flush`` via ``QTimer.singleShot(0, …)``. Any UI-thread delay of
200 ms (GPU upload, camera entry, paint) makes ``should_stop`` true
before the first Jacobian row, so the report is incomplete and the
chip stays pending until a click.

#3373's ``_sketch_is_sitting`` plane-name match is not this root
cause: ``sitting_sketch`` already compares offset, and the request
is that function, not the overlay helper.
"""

from __future__ import annotations

import textwrap

import pytest

from kenforma.color import ColorRegistry


@pytest.fixture(autouse=True)
def _dof_test_actions(monkeypatch):
    """N9: production ``run_job`` gates sleep/hang/crash on this env."""
    monkeypatch.setenv('KENFORMA_DOF_TEST_ACTIONS', '1')


from kenforma.part import Material, Part
from kenforma.ui.sketch_constraint import OverlayLine
from kenforma.ui.sketch_dof import (
    AUTOMATIC_DIAGNOSIS_BUDGET_S,
    DIAGNOSIS_TIMEOUT_S,
    DOF_TIMEOUT_STATUS,
    DofSession,
    sitting_sketch,
)
from kenforma.ui.sketch_on_plane import place_on_standard
from kenforma.units import UnitSystem, execute_kenforma_source, mm


DOF_PENDING_ITERS = 20

_FIXTURE = textwrap.dedent('''
    from kenforma.color import ColorRegistry
    from kenforma.part import Material, Part
    from kenforma.units import UnitSystem, mm

    part = Part(
        name='dof_pending',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    side = 40.0 * mm
    zero = 0.0 * mm

    @part.sketch(part.XY_plane, name='profile')
    def profile(sk):
        a = sk.point(zero, zero, name='A')
        b = sk.point(side, zero, name='B')
        c = sk.point(side, side, name='C')
        d = sk.point(zero, side, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(b, c, name='L2')
        l3 = sk.line(c, d, name='L3')
        l4 = sk.line(d, a, name='L4')
        diag = sk.line(a, c, name='diag')
        sk.construction(diag, name='CL')
        sk.constrain(
            sk.coincident(a, sk.origin),
            sk.horizontal(l1), sk.horizontal(l3),
            sk.vertical(l2), sk.vertical(l4),
            sk.length(l1) == side,
            sk.length(l2) == side,
        )
        sk.circle(
            sk.point(10.0 * mm, 10.0 * mm, name='P'),
            4.0 * mm,
            name='free_circ',
        )
        sk.line(
            sk.point(20.0 * mm, 5.0 * mm, name='E'),
            sk.point(30.0 * mm, 8.0 * mm, name='F'),
            name='free_line',
        )
        over = sk.line(
            sk.point(5.0 * mm, 25.0 * mm, name='G'),
            sk.point(15.0 * mm, 25.0 * mm, name='H'),
            name='over',
        )
        sk.constrain(sk.horizontal(over), sk.horizontal(over))
        return sk

    lifted = part.offset_plane(part.XY_plane, offset=12.0 * mm, name='Lifted')

    @part.sketch(lifted, name='other')
    def other(sk):
        sk.line(
            sk.point(zero, zero, name='OA'),
            sk.point(side, zero, name='OB'),
            name='OL',
        )
        return sk

    profile()
    other()
''').strip() + '\n'


class _Clock:
    def __init__(self, now=0.0):
        self.now = float(now)

    def __call__(self):
        return self.now


def _3374_part():
    namespace = execute_kenforma_source(
        _FIXTURE, filename='dof_pending.kenforma')
    part = namespace['part']
    other = part.get_feature('other')
    other.visible = False
    profile = part.get_feature('profile').params['sketch']
    return part, profile, other


def test_sitting_sketch_is_profile_not_the_hidden_offset():
    """#3373 is not this bug: offset still selects profile."""
    part, profile, _other = _3374_part()
    placed = place_on_standard('xy')
    assert sitting_sketch(part, placed) is profile


def test_queue_to_flush_delay_does_not_starve_automatic_dof():
    """The 200 ms budget starts at flush, not at queue.

    Mutant: restore ``deadline = request.started_at + budget``. Then a
    250 ms UI delay after ``select_sketch`` makes ``should_stop`` true
    before diagnosis and the chip stays ``DOF pending``.
    """
    _part, profile, _other = _3374_part()
    clock = _Clock()
    seen = []

    def diagnose(sketch, should_stop=None):
        seen.append(None if should_stop is None else should_stop())
        from kenforma.solver import entity_dof
        return entity_dof(sketch, should_stop=should_stop)

    session = DofSession(clock=clock, diagnose=diagnose)
    session.select_sketch(profile)
    assert session.queued is not None
    assert session.chip_text() == 'DOF pending'
    clock.now = AUTOMATIC_DIAGNOSIS_BUDGET_S + 0.050
    session.flush()
    assert seen == [False]
    assert session.current_report() is not None
    assert session.chip_text() != 'DOF pending'


def test_dof_report_arrives_for_3374_fixture_in_a_loop():
    """20 Edit-Sketch sits. Main starves each iteration after 200 ms."""
    chips = []
    for _ in range(DOF_PENDING_ITERS):
        _part, profile, _other = _3374_part()
        clock = _Clock()
        session = DofSession(clock=clock)
        session.select_sketch(profile)
        clock.now = AUTOMATIC_DIAGNOSIS_BUDGET_S + 0.050
        session.flush()
        chips.append(session.chip_text())
        assert session.current_report() is not None
        assert session.chip_text() != 'DOF pending'
    assert len(chips) == DOF_PENDING_ITERS
    assert all(chip != 'DOF pending' for chip in chips)


def test_diagnose_exception_leaves_visible_status():
    """A swallowed worker/solver exception must not blank the chip."""
    _part, profile, _other = _3374_part()

    def boom(sketch, should_stop=None):
        raise RuntimeError('solver died')

    session = DofSession(clock=lambda: 0.0, diagnose=boom)
    session.select_sketch(profile)
    try:
        session.flush()
    except RuntimeError:
        pass
    assert session.chip_text() == 'DOF failed'
    assert session.status_line == (
        'DOF check failed. Click the chip to retry.')


def test_mark_timeout_and_failed_do_not_need_the_clock():
    """R6: the UI timer drives the chip; the worker clock is not required."""
    _part, profile, _other = _3374_part()
    session = DofSession(clock=lambda: 0.0)
    session.select_sketch(profile)
    assert session.mark_timeout() is True
    assert session.chip_text() == 'DOF timed out'
    session = DofSession(clock=lambda: 0.0)
    session.select_sketch(profile)
    assert session.mark_failed() is True
    assert session.chip_text() == 'DOF failed'
    session = DofSession(clock=lambda: 0.0)
    session.select_sketch(profile)
    assert session.mark_timeout() is True
    assert session.mark_failed() is False
    assert session.chip_text() == 'DOF timed out'
    assert session.mark_failed(child_exit=True) is True
    assert session.chip_text() == 'DOF failed'


def test_frozen_worker_command_uses_hidden_flag(monkeypatch):
    """B9: frozen exe gets ``--kenforma-dof-worker``, not ``python -m``."""
    import sys
    from kenforma.ui.dof_process import WORKER_FLAG, maybe_run_worker, worker_command

    monkeypatch.setattr(sys, 'frozen', True, raising=False)
    monkeypatch.setattr(sys, 'executable', r'C:\Kenforma\kenforma.exe')
    program, args = worker_command()
    assert program == r'C:\Kenforma\kenforma.exe'
    assert args == [WORKER_FLAG]
    program, args = worker_command(executable='/usr/bin/python3', frozen=False)
    assert args == ['-m', 'kenforma.ui.dof_process']
    maybe_run_worker(['kenforma', 'check'])
    from kenforma.ui.dof_process import console_main
    import inspect
    from pathlib import Path
    src = inspect.getsource(console_main)
    assert 'SystemExit' in src and 'main()' in src
    setup = (
        Path(__file__).resolve().parents[1] / 'setup.py'
    ).read_text(encoding='utf-8')
    assert 'kenforma=kenforma.runner:main' in setup
    assert 'kenforma-dof-worker=kenforma.ui.dof_process:console_main' in setup


def test_launch_dispatches_frozen_worker_flag():
    """N10: frozen spec entry ``launch()`` dispatches ``WORKER_FLAG``."""
    import inspect
    from kenforma.ui import launch
    from kenforma.ui.dof_process import WORKER_FLAG, maybe_run_worker

    src = inspect.getsource(launch)
    assert 'maybe_run_worker' in src
    inner = inspect.getsource(maybe_run_worker)
    assert 'WORKER_FLAG' in inner
    assert WORKER_FLAG == '--kenforma-dof-worker'
    assert 'main(' in inner


def test_run_job_test_actions_need_env(monkeypatch):
    """N9: sleep/hang/crash are inert without KENFORMA_DOF_TEST_ACTIONS."""
    from kenforma.ui.dof_process import run_job

    monkeypatch.delenv('KENFORMA_DOF_TEST_ACTIONS', raising=False)
    _part, profile, _other = _3374_part()
    crashed = run_job({
        'generation': 1, 'action': 'crash', 'sketch': profile,
    })
    assert crashed['error'] is None
    assert crashed['report'] is not None


def test_kill_does_not_block_ui_on_timeout_path():
    """N6: busy-edit / timeout kill does not waitForFinished(500)."""
    import inspect
    from kenforma.ui.viewport import KenformaViewport

    src = inspect.getsource(KenformaViewport._kill_dof_process)
    assert 'waitForFinished(2000 if wait else 500)' not in src
    assert 'if wait:' in src
    assert 'waitForFinished(2000)' not in src
    assert '_wait_dof_process_exit(proc, 2000)' in src


def test_stderr_is_drained():
    """N8: child stderr is discarded to the null device, not slotted."""
    import inspect
    from kenforma.ui.viewport import KenformaViewport

    src = inspect.getsource(KenformaViewport._ensure_dof_process)
    assert 'nullDevice' in src
    assert 'readyReadStandardError' not in src
    disc = inspect.getsource(KenformaViewport._disconnect_dof_process)
    assert 'readyReadStandardError' not in disc


def test_destroyed_reaps_captured_proc_not_self():
    """deleteLater closer captures the QProcess, not the viewport."""
    import inspect
    from kenforma.ui import viewport
    from kenforma.ui.viewport import KenformaViewport

    src = inspect.getsource(KenformaViewport._ensure_dof_process)
    assert 'waitForFinished(100)' not in src
    assert '_wait_dof_process_exit(proc, 100)' in src
    assert '_kf_destroyed_reap' in src
    assert 'self.destroyed.connect' in src
    assert 'finished' in src and 'errorOccurred' in src
    assert 'readyReadStandardOutput' in src
    assert 'deleteLater()' in src
    assert 'signal.disconnect()' not in src
    assert '_kf_finished_slot' in src
    shut = inspect.getsource(viewport._shutdown_all_viewport_dof)
    assert '_LIVE_VIEWPORTS' in shut
    assert 'allWidgets' not in shut
    assert 'sip.isdeleted' in shut
    assert '_mark_live_viewports_dof_dying' in shut
    assert '_reap_app_parented_dof_processes' in shut
    assert shut.index('_mark_live_viewports_dof_dying') < shut.index(
        '_shutdown_dof')
    assert shut.index('_shutdown_dof') < shut.index(
        '_reap_app_parented_dof_processes')
    wait = inspect.getsource(viewport._wait_dof_process_exit)
    assert 'waitForFinished(2000)' not in wait
    assert 'waitForFinished(0)' in wait
    assert 'processEvents' not in wait
    assert 'os.waitpid' not in wait
    body = wait.split('"""', 2)[-1]
    assert 'os.kill' not in body
    # B1: sync Qt state on every pass, before the sleep.
    assert wait.index('_sync_dof_process_finished') < wait.index('time.sleep')
    # B4: do not steal Qt's reap on a QProcess-owned pid.
    assert not hasattr(viewport, '_dof_pid_reaped')
    shut_one = inspect.getsource(KenformaViewport._shutdown_dof)
    assert '_dof_dying = True' not in shut_one
    close = inspect.getsource(KenformaViewport._shutdown_dof_for_close)
    assert '_dof_dying = True' in close
    assert close.index('_dof_dying = True') < close.index('self._shutdown_dof()')
    mark = inspect.getsource(viewport._mark_live_viewports_dof_dying)
    assert 'except Exception' in mark
    reap_app = inspect.getsource(viewport._reap_app_parented_dof_processes)
    assert 'except Exception' in reap_app
    assert 'except Exception' in shut
    closer = inspect.getsource(KenformaViewport._ensure_dof_process)
    assert closer.count('except Exception') >= 1
    assert '_log_dof_teardown_exception' in closer
    from tests.conftest import _live_dof_children, _no_live_dof_child
    live = inspect.getsource(_live_dof_children)
    assert '_LIVE_VIEWPORTS' in live
    assert 'allWidgets' not in live
    assert 'findChildren' in live
    guard = inspect.getsource(_no_live_dof_child)
    assert guard.index('_live_dof_children') < guard.index(
        '_shutdown_all_viewport_dof')
    # N14: the guard must see live children before any teardown reap.
    assert 'exit_sitting_sketches_and_shutdown_dof' not in guard
    import tests.conftest as _conftest
    assert not hasattr(_conftest, '_reap_sitting_sketch_dof')
    from tests._ui_window import reset_main_window
    reset = inspect.getsource(reset_main_window)
    assert reset.index('_drop_shadowing_instance_attrs') < reset.index(
        '_exit_sketch')
    assert reset.index('_exit_sketch') < reset.index('_shutdown_window_dof')


@pytest.mark.timing
def test_wait_dof_process_exit_sees_a_killed_qprocess_and_destroy_does_not_block():
    """B4: Qt reaps its own child; ``~QProcess`` must not wait 30 s."""
    import sys
    import time

    from ._qt import require_qt

    require_qt()
    from PyQt6 import sip
    from PyQt6.QtCore import QProcess
    from PyQt6.QtWidgets import QApplication
    from kenforma.ui import viewport

    _app = QApplication.instance() or QApplication([])
    _ = _app
    proc = QProcess()
    proc.start(sys.executable, ['-c', 'import time; time.sleep(30)'])
    assert proc.waitForStarted(5000)
    proc.kill()
    t0 = time.monotonic()
    viewport._wait_dof_process_exit(proc, 2000)
    elapsed = time.monotonic() - t0
    assert proc.state() == QProcess.ProcessState.NotRunning
    assert proc.exitStatus() == QProcess.ExitStatus.CrashExit
    assert elapsed < 0.4
    t1 = time.monotonic()
    sip.delete(proc)
    assert time.monotonic() - t1 < 1.0


def test_blank_document_clear_does_not_refuse_the_next_dof_spawn():
    """File → New clear() must not leave ``_dof_dying`` set.

    hardware-quick 39879221075 B14 window mid-check printed ``CHILD 0``
    after ``_shutdown_dof`` started marking dying (sketch exit is not
    window teardown).
    """
    from ._qt import require_qt

    require_qt()
    from PyQt6.QtWidgets import QApplication
    from kenforma.ui.viewport import KenformaViewport

    _app = QApplication.instance() or QApplication([])
    _ = _app
    vp = KenformaViewport()
    try:
        vp.clear()
        assert vp._dof_dying is False
        proc = vp._ensure_dof_process()
        assert proc is not None
        assert proc.processId() or proc.state() != proc.ProcessState.NotRunning
    finally:
        vp.close()


def test_destroyed_closer_disconnects_own_slots_before_kill():
    """N3/N11: closer drops only its slots, then kill; extras still fire."""
    import textwrap

    script = textwrap.dedent(r'''
        import os, time
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        from PyQt6.QtWidgets import QApplication
        from kenforma.ui.sketch_on_plane import place_on_standard
        from kenforma.ui.viewport import KenformaViewport
        app = QApplication([])
        vp = KenformaViewport()
        vp.set_sketch_plane(place_on_standard('xy'))
        child = 0
        proc = None
        for _wait in range(80):
            app.processEvents()
            proc = getattr(vp, '_dof_proc', None)
            child = proc.processId() if proc is not None else 0
            if child:
                break
            time.sleep(0.02)
        if not child or proc is None:
            raise SystemExit('no DOF child')
        own = []
        extra = []
        vp._on_dof_proc_finished = lambda *a: own.append(a)
        proc.finished.connect(lambda *a: extra.append(a))
        closer = getattr(proc, '_kf_destroyed_reap', None)
        if closer is None:
            raise SystemExit('no closer')
        closer()
        app.processEvents()
        alive = 1
        deadline = time.monotonic() + 1.0
        while time.monotonic() < deadline:
            try:
                os.kill(child, 0)
            except OSError:
                alive = 0
                break
            app.processEvents()
            time.sleep(0.02)
        print('OWN', len(own), flush=True)
        print('EXTRA', len(extra), flush=True)
        print('ALIVE', alive, flush=True)
        if own:
            raise SystemExit('own finished slot still connected')
        if not extra:
            raise SystemExit('bare disconnect dropped extra slot')
        if alive:
            raise SystemExit('child still alive')
        app.quit()
    ''')
    proc = _dof_churn_subprocess(script, timeout=60)
    err = proc.stderr or ''
    out = proc.stdout or ''
    assert proc.returncode == 0, err or out
    assert 'Traceback' not in err
    assert 'Fatal Python error' not in err
    own_n = extra_n = alive = None
    for line in out.splitlines():
        if line.startswith('OWN '):
            own_n = int(line.split()[1])
        elif line.startswith('EXTRA '):
            extra_n = int(line.split()[1])
        elif line.startswith('ALIVE '):
            alive = int(line.split()[1])
    assert own_n == 0, out
    assert extra_n, out
    assert alive == 0, out


def _dof_churn_subprocess(script: str, *, timeout: int):
    import os
    import subprocess
    import sys
    import tempfile
    from pathlib import Path

    env = os.environ.copy()
    env.setdefault('QT_QPA_PLATFORM', 'offscreen')
    env['PYTHONPATH'] = str(Path(__file__).resolve().parents[1]) + (
        os.pathsep + env['PYTHONPATH'] if env.get('PYTHONPATH') else '')
    # Isolate QSettings('Kenforma', 'Kenforma') so -n 8 workers do not
    # contend on ~/.config/Kenforma (#3537).
    with tempfile.TemporaryDirectory(prefix='kf-qsettings-') as config_home:
        env['XDG_CONFIG_HOME'] = config_home
        return subprocess.run(
            [sys.executable, '-c', script],
            cwd=str(Path(__file__).resolve().parents[1]),
            env=env, capture_output=True, text=True, timeout=timeout,
        )


def test_rapid_window_churn_with_live_dof_children_does_not_crash():
    """R9: deleteLater without close() must not segfault a live DOF child.

    Eight sitting windows, not twenty: twenty sequential cold spawns
    exceeded the 15 s hang guard on kf-runner-cpu-1 (38162775988).
    Local 20-window timing finished in ~6 s with every PID still
    alive — a leak, not a hang. The leak pin below covers that.
    """
    import os
    import textwrap

    script = textwrap.dedent(r'''
        import os, time
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        from PyQt6.QtCore import QCoreApplication, QEvent
        from PyQt6.QtWidgets import QApplication
        from kenforma.ui.mainwindow import KenformaMainWindow
        from kenforma.ui.sketch_on_plane import place_on_standard
        from tests._ui_window import without_gl
        app = QApplication([])
        pids = []
        for _ in range(8):
            with without_gl():
                win = KenformaMainWindow()
            vp = win._viewport
            vp.set_sketch_plane(place_on_standard('xy'))
            child = 0
            for _wait in range(80):
                app.processEvents()
                proc = getattr(vp, '_dof_proc', None)
                child = proc.processId() if proc is not None else 0
                armed = getattr(vp, '_dof_startup_mono', None) is not None
                if child and (getattr(vp, '_dof_ready', False) or armed):
                    break
                time.sleep(0.02)
            if not child:
                raise SystemExit('no DOF child')
            pids.append(child)
            win.deleteLater()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            app.processEvents()
        print('PIDS', ' '.join(str(p) for p in pids), flush=True)
        time.sleep(0.3)
        app.processEvents()
        app.quit()
    ''')
    proc = _dof_churn_subprocess(script, timeout=60)
    err = proc.stderr or ''
    out = proc.stdout or ''
    assert proc.returncode == 0, err or out
    assert 'Fatal Python error' not in err
    assert 'Segmentation fault' not in err
    assert 'Traceback' not in err
    pids = []
    for line in out.splitlines():
        if line.startswith('PIDS '):
            pids = [int(p) for p in line.split()[1:]]
    assert len(pids) == 8, out
    for pid in pids:
        try:
            os.kill(pid, 0)
        except OSError:
            continue
        raise AssertionError(f'DOF child {pid} still alive')


def test_deletelater_without_close_reaps_orphaned_dof_children():
    """deleteLater without close() must kill the app-parented DOF child.

    At 69750f75 the destroyed -> _shutdown_dof_for_close receiver is
    already gone, so five sitting windows leak five live children.
    Hang guard is 60 s; there is no wall-clock assert.
    """
    import os
    import textwrap

    script = textwrap.dedent(r'''
        import os, time
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        from PyQt6.QtCore import QCoreApplication, QEvent, QProcess
        from PyQt6.QtWidgets import QApplication
        from kenforma.ui.mainwindow import KenformaMainWindow
        from kenforma.ui.sketch_on_plane import place_on_standard
        from tests._ui_window import without_gl
        app = QApplication([])
        pids = []
        windows = []
        for _ in range(5):
            with without_gl():
                win = KenformaMainWindow()
            vp = win._viewport
            vp.set_sketch_plane(place_on_standard('xy'))
            child = 0
            for _wait in range(80):
                app.processEvents()
                proc = getattr(vp, '_dof_proc', None)
                child = proc.processId() if proc is not None else 0
                armed = getattr(vp, '_dof_startup_mono', None) is not None
                if child and (getattr(vp, '_dof_ready', False) or armed):
                    break
                time.sleep(0.02)
            if not child:
                raise SystemExit('no DOF child')
            pids.append(child)
            windows.append(win)
        for win in windows:
            win.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.processEvents()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.processEvents()
        live = []
        for child in app.findChildren(QProcess):
            try:
                if child.state() != QProcess.ProcessState.NotRunning:
                    live.append(int(child.processId() or 0))
            except RuntimeError:
                pass
        print('PIDS', ' '.join(str(p) for p in pids), flush=True)
        print('LIVE', ' '.join(str(p) for p in live if p), flush=True)
        app.quit()
    ''')
    proc = _dof_churn_subprocess(script, timeout=60)
    err = proc.stderr or ''
    out = proc.stdout or ''
    assert proc.returncode == 0, err or out
    assert 'Fatal Python error' not in err
    assert 'Segmentation fault' not in err
    assert 'Traceback' not in err
    pids = []
    live = []
    for line in out.splitlines():
        if line.startswith('PIDS '):
            pids = [int(p) for p in line.split()[1:]]
        elif line.startswith('LIVE '):
            live = [int(p) for p in line.split()[1:]]
    assert len(pids) == 5, out
    assert live == [], out
    for pid in pids:
        try:
            os.kill(pid, 0)
        except OSError:
            continue
        raise AssertionError(f'DOF child {pid} still alive')


def test_shutdown_all_after_deletelater_does_not_segfault():
    """Teardown must not walk allWidgets() after deleteLater + DeferredDelete.

    T3: no leftover ``KENFORMA_DOF_PARENT_PID`` child, and the two
    ``_shutdown_all`` calls stay well under a 2 s-per-child poll.
    """
    import os
    import textwrap

    script = textwrap.dedent(r'''
        import os, time
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        from PyQt6.QtCore import QCoreApplication, QEvent, QProcess
        from PyQt6.QtWidgets import QApplication
        from kenforma.ui.mainwindow import KenformaMainWindow
        from kenforma.ui.sketch_on_plane import place_on_standard
        from kenforma.ui.viewport import _shutdown_all_viewport_dof
        from tests._ui_window import without_gl
        from tests.conftest import _live_dof_children
        app = QApplication([])
        pids = []
        windows = []
        for _ in range(5):
            with without_gl():
                win = KenformaMainWindow()
            vp = win._viewport
            vp.set_sketch_plane(place_on_standard('xy'))
            child = 0
            for _wait in range(80):
                app.processEvents()
                proc = getattr(vp, '_dof_proc', None)
                child = proc.processId() if proc is not None else 0
                armed = getattr(vp, '_dof_startup_mono', None) is not None
                if child and (getattr(vp, '_dof_ready', False) or armed):
                    break
                time.sleep(0.02)
            if not child:
                raise SystemExit('no DOF child')
            pids.append(child)
            windows.append(win)
        for win in windows:
            win.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.processEvents()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.processEvents()
        t0 = time.monotonic()
        _shutdown_all_viewport_dof()
        _shutdown_all_viewport_dof()
        elapsed = time.monotonic() - t0
        live = _live_dof_children()
        leftover = []
        for child in app.findChildren(QProcess):
            try:
                env = child.processEnvironment()
                if env is None or not env.contains('KENFORMA_DOF_PARENT_PID'):
                    continue
                if child.state() != QProcess.ProcessState.NotRunning:
                    leftover.append(int(child.processId() or 0))
            except RuntimeError:
                pass
        print('PIDS', ' '.join(str(p) for p in pids), flush=True)
        print('LIVE', len(live), flush=True)
        print('LEFTOVER', ' '.join(str(p) for p in leftover if p), flush=True)
        print('SHUTDOWN_S', f'{elapsed:.3f}', flush=True)
        app.quit()
    ''')
    proc = _dof_churn_subprocess(script, timeout=60)
    err = proc.stderr or ''
    out = proc.stdout or ''
    assert proc.returncode == 0, err or out
    assert 'Fatal Python error' not in err
    assert 'Segmentation fault' not in err
    assert 'Traceback' not in err
    pids = []
    live_n = None
    leftover = []
    shutdown_s = None
    for line in out.splitlines():
        if line.startswith('PIDS '):
            pids = [int(p) for p in line.split()[1:]]
        elif line.startswith('LIVE '):
            live_n = int(line.split()[1])
        elif line.startswith('LEFTOVER '):
            leftover = [int(p) for p in line.split()[1:] if p]
        elif line.startswith('SHUTDOWN_S '):
            shutdown_s = float(line.split()[1])
    assert len(pids) == 5, out
    assert live_n == 0, out
    assert leftover == [], out
    assert shutdown_s is not None, out
    # Structural ceiling: five 2 s waits would be 10 s. Allow
    # thread.join(0.2) × 5 viewports × two shutdowns with headroom
    # (T4 / review 5623921485). The tight <0.4 s wait is the
    # timing-marked QProcess pin.
    assert shutdown_s < 6.0, out
    for pid in pids:
        try:
            os.kill(pid, 0)
        except OSError:
            continue
        raise AssertionError(f'DOF child {pid} still alive')


def test_shutdown_all_while_deletelater_still_in_allwidgets():
    """Shutdown while a deleteLater'd window is still in allWidgets()."""
    import os
    import textwrap

    script = textwrap.dedent(r'''
        import os, time
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        from PyQt6.QtWidgets import QApplication
        from kenforma.ui.mainwindow import KenformaMainWindow
        from kenforma.ui.sketch_on_plane import place_on_standard
        from kenforma.ui.viewport import _shutdown_all_viewport_dof
        from tests._ui_window import without_gl
        from tests.conftest import _live_dof_children
        app = QApplication([])
        pids = []
        windows = []
        for _ in range(5):
            with without_gl():
                win = KenformaMainWindow()
            vp = win._viewport
            vp.set_sketch_plane(place_on_standard('xy'))
            child = 0
            for _wait in range(80):
                app.processEvents()
                proc = getattr(vp, '_dof_proc', None)
                child = proc.processId() if proc is not None else 0
                armed = getattr(vp, '_dof_startup_mono', None) is not None
                if child and (getattr(vp, '_dof_ready', False) or armed):
                    break
                time.sleep(0.02)
            if not child:
                raise SystemExit('no DOF child')
            pids.append(child)
            windows.append(win)
        for win in windows:
            win.deleteLater()
        remaining = [w for w in windows if w in list(app.allWidgets())]
        if len(remaining) != 5:
            raise SystemExit(
                f'expected 5 still in allWidgets, got {len(remaining)}')
        _shutdown_all_viewport_dof()
        _shutdown_all_viewport_dof()
        live = _live_dof_children()
        print('PIDS', ' '.join(str(p) for p in pids), flush=True)
        print('LIVE', len(live), flush=True)
        print('STILL', len(remaining), flush=True)
        app.quit()
    ''')
    proc = _dof_churn_subprocess(script, timeout=60)
    err = proc.stderr or ''
    out = proc.stdout or ''
    assert proc.returncode == 0, err or out
    assert 'Fatal Python error' not in err
    assert 'Segmentation fault' not in err
    assert 'Traceback' not in err
    pids = []
    live_n = None
    for line in out.splitlines():
        if line.startswith('PIDS '):
            pids = [int(p) for p in line.split()[1:]]
        elif line.startswith('LIVE '):
            live_n = int(line.split()[1])
    assert len(pids) == 5, out
    assert live_n == 0, out
    for pid in pids:
        try:
            os.kill(pid, 0)
        except OSError:
            continue
        raise AssertionError(f'DOF child {pid} still alive')


def test_destroyed_closer_survives_already_deleted_qprocess():
    """Closer must not abort if _kill_dof_process already deleted the QProcess."""
    import textwrap

    script = textwrap.dedent(r'''
        import os, time
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        from PyQt6.QtCore import QCoreApplication, QEvent
        from PyQt6.QtWidgets import QApplication
        from kenforma.ui.mainwindow import KenformaMainWindow
        from kenforma.ui.sketch_on_plane import place_on_standard
        from kenforma.ui.viewport import _shutdown_all_viewport_dof
        from tests._ui_window import without_gl
        from tests.conftest import _live_dof_children
        app = QApplication([])
        with without_gl():
            win = KenformaMainWindow()
        vp = win._viewport
        vp.set_sketch_plane(place_on_standard('xy'))
        child = 0
        for _wait in range(80):
            app.processEvents()
            proc = getattr(vp, '_dof_proc', None)
            child = proc.processId() if proc is not None else 0
            armed = getattr(vp, '_dof_startup_mono', None) is not None
            if child and (getattr(vp, '_dof_ready', False) or armed):
                break
            time.sleep(0.02)
        if not child:
            raise SystemExit('no DOF child')
        vp._shutdown_dof()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.processEvents()
        win.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.processEvents()
        _shutdown_all_viewport_dof()
        live = _live_dof_children()
        print('LIVE', len(live), flush=True)
        print('PID', child, flush=True)
        app.quit()
    ''')
    proc = _dof_churn_subprocess(script, timeout=60)
    err = proc.stderr or ''
    out = proc.stdout or ''
    assert proc.returncode == 0, err or out
    assert 'Fatal Python error' not in err
    assert 'Segmentation fault' not in err
    assert 'Aborted' not in err
    assert 'Traceback' not in err
    live_n = None
    pid = None
    for line in out.splitlines():
        if line.startswith('LIVE '):
            live_n = int(line.split()[1])
        elif line.startswith('PID '):
            pid = int(line.split()[1])
    assert live_n == 0, out
    assert pid, out
    import os
    try:
        os.kill(pid, 0)
    except OSError:
        pass
    else:
        raise AssertionError(f'DOF child {pid} still alive')


def test_ten_windows_without_sketch_spawn_no_dof_child():
    """Ten windows with no sketch: 0 spawns, 0 waits. Sitting one: 1 spawn."""
    import os
    import textwrap
    import time
    import warnings

    script = textwrap.dedent(r'''
        import os
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        from PyQt6.QtCore import QCoreApplication, QEvent
        from PyQt6.QtWidgets import QApplication
        from kenforma.ui import settings as _kf_settings
        from kenforma.ui.mainwindow import KenformaMainWindow
        from kenforma.ui.sketch_on_plane import place_on_standard
        from kenforma.ui.viewport import (
            dof_process_counts, reset_dof_process_counts,
        )
        from tests._ui_window import without_gl
        # Deliberate belt-and-braces with the XDG_CONFIG_HOME tmpdir in _dof_churn_subprocess.
        _kf_settings.ORGANISATION = 'KenformaTest3537'
        _kf_settings.APPLICATION = 'ten-windows-dof'
        app = QApplication([])
        reset_dof_process_counts()
        for _ in range(10):
            with without_gl():
                win = KenformaMainWindow()
            if getattr(win._viewport, '_dof_proc', None) is not None:
                raise SystemExit('DOF child spawned without a sketch')
            win.close()
            win.deleteLater()
            QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
            app.processEvents()
        print('NO_SKETCH', *dof_process_counts(), flush=True)
        with without_gl():
            sitting = KenformaMainWindow()
        sitting._viewport.set_sketch_plane(place_on_standard('xy'))
        print('SITTING', *dof_process_counts(), flush=True)
        sitting.close()
        sitting.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.processEvents()
        app.quit()
    ''')
    # #3537: 60 s timed out under hw-quick -n 8 (runs 40887922986,
    # 41045371433, 41051850790). pytest-timeout on occ/serial stays 300 s.
    t0 = time.monotonic()
    proc = _dof_churn_subprocess(script, timeout=120)
    elapsed = time.monotonic() - t0
    elapsed_msg = f'ten-windows elapsed: {elapsed:.1f}s'
    print(elapsed_msg)
    # Soft bound: a slowdown from ~9 s to >30 s stays visible. Do not
    # fail here — the hard bound is the 120 s subprocess timeout.
    if elapsed > 30:
        warnings.warn(elapsed_msg, pytest.PytestWarning, stacklevel=1)
    err = proc.stderr or ''
    out = proc.stdout or ''
    assert proc.returncode == 0, f'{elapsed_msg}\n{err or out}'
    assert 'Fatal Python error' not in err, elapsed_msg
    assert 'Segmentation fault' not in err, elapsed_msg
    assert 'Traceback' not in err, elapsed_msg
    no_sketch = sitting = None
    for line in out.splitlines():
        if line.startswith('NO_SKETCH '):
            parts = line.split()
            no_sketch = (int(parts[1]), int(parts[2]))
        elif line.startswith('SITTING '):
            parts = line.split()
            sitting = (int(parts[1]), int(parts[2]))
    assert no_sketch == (0, 0), f'{elapsed_msg}\n{out}'
    assert sitting is not None, f'{elapsed_msg}\n{out}'
    assert sitting[0] == 1, f'{elapsed_msg}\n{out}'


def test_dof_process_job_roundtrip_is_spawn_safe():
    """Picklable snapshot + importable run_job (Windows spawn)."""
    import pickle
    from kenforma.ui.dof_process import report_from_wire, run_job

    _part, profile, _other = _3374_part()
    blob = pickle.dumps({'generation': 3, 'action': 'diagnose', 'sketch': profile})
    result = run_job(pickle.loads(blob))
    assert result['generation'] == 3
    assert result['error'] is None
    report = report_from_wire(result['report'])
    assert report is not None and report.complete is True
    slept = run_job({
        'generation': 1, 'action': 'sleep', 'sleep_s': 0.0, 'sketch': profile,
    })
    assert slept['error'] is None
    boom = run_job({
        'generation': 2, 'action': 'raise', 'message': 'nope', 'sketch': profile,
    })
    assert boom['error'] and 'nope' in boom['error']


def test_hard_timeout_sets_visible_status():
    class Clock(_Clock):
        pass

    clock = Clock()
    _part, profile, _other = _3374_part()

    def diagnose(sketch, should_stop=None):
        clock.now = 30.0
        from kenforma.solver.config import (
            ConstraintSystemStatus, EntityDof, EntityDofReport,
        )
        unknown = {
            entity.id: EntityDof(dof=0, state=ConstraintSystemStatus.UNKNOWN)
            for entity in sketch.entities
        }
        return EntityDofReport(
            by_id=unknown,
            total_dof=-1,
            status=ConstraintSystemStatus.UNKNOWN,
            complete=False,
            constraints_processed=0,
        )

    session = DofSession(clock=clock, diagnose=diagnose)
    session.select_sketch(profile)
    session.flush()
    assert session.chip_text() == 'DOF timed out'
    assert session.status_line == (
        'DOF check timed out. Click the chip to retry.')


def test_schedule_dof_uses_a_parented_timer():
    """Static ``QTimer.singleShot(0, callable)`` can drop the reply."""
    from pathlib import Path

    text = (
        Path(__file__).resolve().parents[1] / 'kenforma' / 'ui' / 'viewport.py'
    ).read_text(encoding='utf-8')
    start = text.index('    def _schedule_dof_delivery')
    end = text.index('    def _deliver_dof')
    source = text[start:end]
    assert 'QTimer.singleShot' not in source
    assert '_dof_deliver_timer' in source


def _diag_overlay_line():
    return OverlayLine(
        name='diag',
        start_name='A',
        end_name='C',
        start_uv=(0.0, 0.0),
        end_uv=(0.04, 0.04),
        construction_name='',
    )


def test_committed_entities_pen_uses_sitting_sketch():
    """A4 O4: committed strokes take the sitting-sketch pen cache."""
    from pathlib import Path

    text = (
        Path(__file__).resolve().parents[1]
        / 'kenforma' / 'ui' / 'sketch_overlay.py'
    ).read_text(encoding='utf-8')
    start = text.index('    def _draw_committed_entities')
    end = text.index('    def _draw_feedback_dots')
    source = text[start:end]
    assert '_entity_pen_cache(sitting' in source
    assert '_entity_pen_cache(None' not in source


def test_pending_fallback_recognises_construction_by_name():
    """OverlayLine without ``construction_name`` is still construction."""
    from kenforma.ui.sketch_entity_feedback import entity_is_construction

    _part, profile, _other = _3374_part()
    assert entity_is_construction(_diag_overlay_line(), profile) is True


def _incomplete(sketch):
    from kenforma.solver.config import (
        ConstraintSystemStatus, EntityDof, EntityDofReport,
    )
    unknown = {
        entity.id: EntityDof(dof=0, state=ConstraintSystemStatus.UNKNOWN)
        for entity in sketch.entities
    }
    return EntityDofReport(
        by_id=unknown,
        total_dof=-1,
        status=ConstraintSystemStatus.UNKNOWN,
        complete=False,
        constraints_processed=0,
    )


def test_slowed_jacobian_report_still_arrives():
    """Moving clock +300 ms inside diagnose. No click. Report lands.

    Mutant: 200 ms ``should_stop`` abandon (c2437931). Then the first
    pass is incomplete and the chip stays ``DOF pending``.
    """
    from kenforma.solver import entity_dof

    _part, profile, _other = _3374_part()
    clock = _Clock()

    def diagnose(sketch, should_stop=None):
        clock.now += 0.300
        if should_stop is not None and should_stop():
            return _incomplete(sketch)
        return entity_dof(sketch)

    session = DofSession(clock=clock, diagnose=diagnose)
    session.select_sketch(profile)
    session.flush()
    assert session.current_report() is not None
    assert session.chip_text() != 'DOF pending'
    assert session.chip_text() != 'DOF timed out'
    assert session.status_line != DOF_TIMEOUT_STATUS


def test_forced_stall_shows_timeout_within_threshold():
    """Moving clock past 5 s on the automatic path. Chip is timed out."""
    _part, profile, _other = _3374_part()
    clock = _Clock()

    def diagnose(sketch, should_stop=None):
        clock.now += DIAGNOSIS_TIMEOUT_S + 0.1
        if should_stop is not None and should_stop():
            return _incomplete(sketch)
        return _incomplete(sketch)

    session = DofSession(clock=clock, diagnose=diagnose)
    session.select_sketch(profile)
    session.flush()
    assert session.current_report() is None
    assert session.chip_text() == 'DOF timed out'
    assert session.status_line == (
        'DOF check timed out. Click the chip to retry.')
    assert session.queued is None


def test_click_incomplete_is_timeout_chip():
    """A4 D5/D6: a non-automatic incomplete report is a timeout."""
    _part, profile, _other = _3374_part()

    def diagnose(sketch, should_stop=None):
        return _incomplete(sketch)

    session = DofSession(clock=lambda: 0.0, diagnose=diagnose)
    session.bind_sketch(profile)
    session._pending = True
    session.click_chip()
    assert session.current_report() is None
    assert session.chip_text() == 'DOF timed out'
    assert session.status_line == (
        'DOF check timed out. Click the chip to retry.')


def test_superseding_edit_keeps_only_the_newest_report():
    """A held generation-N result is dropped after a newer sit."""
    from kenforma.solver import entity_dof

    _part, profile, _other = _3374_part()
    other = _other.params['sketch']
    session = DofSession(clock=_Clock(), diagnose=lambda sk, should_stop=None: entity_dof(sk))
    session.select_sketch(profile)
    held = session.hold_in_flight()
    session.select_sketch(other)
    assert session.apply_worker_result(held.generation, _incomplete(profile)) is False
    session.flush()
    assert session.sketch is other
    assert session.current_report() is not None
    assert session.diagnosed[-1] is other


def test_clear_sitting_and_replace_and_undo_drop_the_queue():
    """B3: exit, load_part, and undo bump. Queue and status die."""
    _part, profile, _other = _3374_part()
    other = _other.params['sketch']
    def boom(sk, should_stop=None):
        raise AssertionError('stale')
    session = DofSession(clock=lambda: 0.0, diagnose=boom)
    session.select_sketch(profile)
    session._status_line = DOF_TIMEOUT_STATUS
    session.clear_sitting()
    assert session.queued is None and session.status_line == ''
    session = DofSession(clock=lambda: 0.0, diagnose=boom)
    session.select_sketch(profile)
    session._status_line = DOF_TIMEOUT_STATUS
    session.load_part(other)
    assert session.queued.sketch is other and session.status_line == ''
    session = DofSession(clock=lambda: 0.0, diagnose=boom)
    session.select_sketch(profile)
    session._status_line = DOF_TIMEOUT_STATUS
    session.commit_stroke()
    assert session.queued is None and session.status_line == ''
    session.load_part(other)
    assert session.queued.sketch is other


def test_deliver_dof_starts_a_worker_not_flush():
    """B1 / A4 V2/V3: worker start; chrome while queued; isActive guard."""
    from pathlib import Path
    text = (
        Path(__file__).resolve().parents[1] / 'kenforma' / 'ui' / 'viewport.py'
    ).read_text(encoding='utf-8')
    deliver = text[text.index('    def _deliver_dof'):text.index('    def _cycle_dof')]
    arm = text[text.index('    def _arm_dof_timer'):text.index('    def _dof_result_bridge')]
    sched = text[text.index('    def _schedule_dof_delivery'):text.index('    def _arm_dof_timer')]
    assert 'flush' not in deliver and '_start_dof_worker' in deliver
    assert '_requeue_resume' not in text
    assert 'isActive()' in arm
    assert sched.index('_publish_dof_chrome') < sched.index('queued is None')
    assert 'kenforma.ui.dof_process' in text
    assert 'worker_command' in text
    start = text[text.index('    def _start_dof_worker'):text.index('    def _arm_dof_watch')]
    assert '_submit_dof_job' in start
    assert '_kill_dof_process' in start
    assert 'deepcopy' not in start
    flush = text[text.index('    def _flush_dof_pending_frame'):text.index('    def _submit_dof_job')]
    assert '_arm_dof_timeout' in flush
    assert '_dof_ready' in flush


def test_pending_fallback_dashes_a_named_construction_line():
    """Pending paints the active teal; construction must stay dashed.

    The sitting overlay often draws an OverlayLine whose
    ``construction_name`` was not copied. Main then takes the colour-key
    path (``active``, solid). The fallback must still dash.
    """
    from ._qt import require_qt

    require_qt()
    from PyQt6.QtCore import Qt
    from PyQt6.QtWidgets import QApplication

    _app = QApplication.instance() or QApplication([])
    _ = _app

    from kenforma.ui.sketch_overlay import SketchOverlay

    part, profile, _other = _3374_part()
    session = DofSession(clock=lambda: 0.0)
    session.select_sketch(profile)
    assert session.current_report() is None
    overlay = SketchOverlay()
    overlay._dof_session = session
    overlay._part = part
    pen = overlay._entity_pen_cache(profile, suppressed=False)(
        _diag_overlay_line())
    try:
        assert pen.style() == Qt.PenStyle.DashDotLine
    finally:
        overlay.deleteLater()
