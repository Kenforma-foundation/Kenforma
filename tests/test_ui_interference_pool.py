"""
tests/test_ui_interference_pool.py
==================================
The Interference dock on the spawn pool. Display tier.

A fake pool stands in for OCC so the revision rules can be pinned
without a solid: verifying, then a partial row, then a fresh report;
an edit cancels and a late delivery for the old revision is dropped.
Quit with a real sleeping worker must return without waiting the
sleep out. ``aboutToQuit`` is what the window's close path shares
with the checker.
"""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
import time
from types import SimpleNamespace

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtWidgets import QApplication                   # noqa: E402

from kenforma.ui.interference import ClashReport           # noqa: E402
from kenforma.ui.interference_check import (                # noqa: E402
    InterferenceChecker, InterferenceDelivery,
)
from kenforma.ui.interference_panel import InterferencePanel  # noqa: E402
from kenforma.ui.mainwindow import KenformaMainWindow      # noqa: E402
from ._ui_window import closing, without_gl                # noqa: E402

pytestmark = pytest.mark.display


def _stand_in(name='asm'):
    """An assembly stand-in with the fields the viewport header reads."""
    return SimpleNamespace(
        name=name,
        n_instances=1,
        n_mates=0,
        classification='UNCONTROLLED',
    )


class _Pool:
    """Records schedule and cancel. ``records`` are what ``poll`` returns."""

    def __init__(self):
        self.starts = []
        self.cancelled = 0
        self.shut = False
        self.closed = False
        self.records = []
        self._finished = False

    def start_check(self, **kwargs):
        self.starts.append(kwargs)
        self._finished = False

    def cancel(self):
        self.cancelled += 1
        self.records.clear()
        self._finished = True

    def poll(self, wait_s=0.0):
        out = list(self.records)
        self.records.clear()
        return out

    def finished(self):
        return self._finished and not self.records

    def shutdown(self):
        self.shut = True
        self.closed = True
        self.cancel()


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp):
    with without_gl():
        opened = KenformaMainWindow()
    yield opened
    closing(opened, destroy=True)


def _pump(qapp):
    for _ in range(5):
        qapp.processEvents()


class TestRevisionDelivery:

    def test_partial_then_fresh(self, qapp):
        panel = InterferencePanel()
        pool = _Pool()
        checker = InterferenceChecker(panel, pool=pool)
        seen = []
        checker.report_ready.connect(seen.append)
        try:
            revision = checker.schedule(
                object(), announce=True, source='assembly',
                classification='UNCONTROLLED', assembly_id=11,
            )
            assert panel.is_checking
            assert panel.is_stale
            assert panel._header.text() == 'Interference'
            assert 'Checking interference' in panel._caption.text()
            assert pool.starts and pool.starts[-1]['revision'] == revision
            pool.records = [{
                'op': 'pair',
                'ok': True,
                'revision': revision,
                'clash': {'a': 'liner', 'b': 'shaft', 'distance_si': 0.0},
                'shell_log': ['clash_shell pair=liner x shaft side=A index=0 state=IN'],
            }]
            checker._poll()
            _pump(qapp)
            assert seen and seen[-1].partial
            assert seen[-1].report.partial
            assert seen[-1].revision == revision
            pool.records = [{
                'op': 'done',
                'revision': revision,
                'cancelled': False,
            }]
            checker._poll()
            _pump(qapp)
            final = seen[-1]
            assert not final.partial
            assert final.announce
            assert final.report.revision == revision
            assert len(final.report.clashes) == 1
            assert not checker.is_running
        finally:
            checker.shutdown()
            panel.deleteLater()

    def test_an_old_revision_is_not_delivered(self, qapp):
        panel = InterferencePanel()
        pool = _Pool()
        checker = InterferenceChecker(panel, pool=pool)
        seen = []
        checker.report_ready.connect(seen.append)
        try:
            revision = checker.schedule(
                object(), announce=True, source='assembly',
                classification='UNCONTROLLED', assembly_id=4,
            )
            stale = InterferenceDelivery(
                revision=revision,
                assembly_id=4,
                report=ClashReport(revision=revision),
                announce=True,
                partial=False,
            )
            checker._bridge.result_ready.emit(stale)
            checker.invalidate()
            _pump(qapp)
            assert seen == []
            assert checker.revision != revision
        finally:
            checker.shutdown()
            panel.deleteLater()


    def test_a_silent_stop_is_an_unavailable_sentence(self, qapp):
        panel = InterferencePanel()
        pool = _Pool()
        checker = InterferenceChecker(panel, pool=pool)
        seen = []
        checker.report_ready.connect(seen.append)
        try:
            revision = checker.schedule(
                object(), announce=True, source='assembly',
                classification='UNCONTROLLED', assembly_id=8,
            )
            pool._finished = True
            checker._poll()
            assert not panel.is_checking
            assert panel._header.text() == 'Interference  ·  unavailable'
            assert 'stopped before a report' in panel._caption.text()
            assert 'verifying' not in panel._header.text()
            assert 'verifying' not in panel._caption.text()
            assert 'no volume overlap' not in panel._header.text()
            _pump(qapp)
            assert len(seen) == 1
            final = seen[0]
            assert not final.partial
            assert final.revision == revision
            assert final.report.unavailable.startswith(
                'Interference check failed: ')
            assert 'stopped before a report' in final.report.unavailable
            assert not checker.is_running
            assert not checker._timer.isActive()
            assert panel._header.text() == 'Interference  ·  unavailable'
            assert not panel.is_checking
            checker._poll()
            _pump(qapp)
            assert len(seen) == 1
        finally:
            checker.shutdown()
            panel.deleteLater()

    def test_a_poll_exception_is_reported_once(self, qapp):
        panel = InterferencePanel()
        pool = _Pool()

        def boom(wait_s=0.0):
            raise RuntimeError('disk gone')

        pool.poll = boom
        checker = InterferenceChecker(panel, pool=pool)
        seen = []
        checker.report_ready.connect(seen.append)
        try:
            checker.schedule(
                object(), announce=False, source='assembly',
                classification='UNCONTROLLED', assembly_id=9,
            )
            checker._poll()
            checker._poll()
            _pump(qapp)
            assert len(seen) == 1
            text = seen[0].report.unavailable
            assert text.startswith('Interference check failed: ')
            assert 'disk gone' in text
            assert not checker.is_running
            assert not checker._timer.isActive()
            # schedule's invalidate cancels once. The exception path
            # cancels again so the busy worker does not keep running.
            assert pool.cancelled == 2
        finally:
            checker.shutdown()
            panel.deleteLater()

    def test_one_poll_is_one_partial(self, qapp):
        panel = InterferencePanel()
        pool = _Pool()
        checker = InterferenceChecker(panel, pool=pool)
        seen = []
        checker.report_ready.connect(seen.append)
        try:
            revision = checker.schedule(
                object(), announce=False, source='assembly',
                classification='UNCONTROLLED', assembly_id=12,
            )
            pool.records = [
                {'op': 'status', 'n_pairs': 190, 'revision': revision},
                {
                    'op': 'pair', 'ok': True, 'revision': revision,
                    'clash': {'a': 'liner', 'b': 'shaft', 'distance_si': 0.0},
                },
                {
                    'op': 'pair', 'ok': True, 'revision': revision,
                    'clash': {'a': 'cap', 'b': 'nozzle', 'distance_si': 0.0},
                },
            ]
            checker._poll()
            _pump(qapp)
            partials = [item for item in seen if item.partial]
            assert len(partials) == 1
            assert partials[0].hits_changed
            assert partials[0].done == 2
            assert partials[0].total == 190
            assert len(partials[0].report.clashes) == 2
            panel.show_partial(
                partials[0].report, partials[0].revision,
                done=partials[0].done, total=partials[0].total,
            )
            assert panel._header.text() == 'Interference  ·  2 pairs so far'
            assert panel._caption.text() == (
                'Checking interference\u2026 2 of 190 pairs'
            )
        finally:
            checker.shutdown()
            panel.deleteLater()

    def test_a_failed_pair_does_not_drop_the_rest(self, qapp):
        panel = InterferencePanel()
        pool = _Pool()
        checker = InterferenceChecker(panel, pool=pool)
        seen = []
        checker.report_ready.connect(seen.append)
        try:
            revision = checker.schedule(
                object(), announce=True, source='assembly',
                classification='UNCONTROLLED', assembly_id=13,
            )
            pool.records = [
                {
                    'op': 'pair', 'ok': True, 'revision': revision,
                    'name_a': 'left', 'name_b': 'right',
                    'clash': {'a': 'left', 'b': 'right', 'distance_si': 0.0},
                },
                {
                    'op': 'pair', 'ok': False, 'revision': revision,
                    'name_a': 'left', 'name_b': 'cap',
                    'error': 'BRep failed',
                },
                {'op': 'done', 'revision': revision, 'cancelled': False},
            ]
            checker._poll()
            _pump(qapp)
            final = seen[-1]
            assert not final.partial
            assert final.report.unavailable is None
            assert len(final.report.clashes) == 1
            assert len(final.report.unchecked) == 1
            assert final.report.unchecked[0].a == 'left'
            assert final.report.unchecked[0].b == 'cap'
            panel.load_report(final.report, has_assembly=True)
            assert panel._caption.text() == '1 pair could not be checked'
            labels = [
                panel._tree.topLevelItem(i).text(0)
                for i in range(panel._tree.topLevelItemCount())
            ]
            assert 'left ∩ right' in labels
            assert 'left ∩ cap' in labels
        finally:
            checker.shutdown()
            panel.deleteLater()


class TestTheWindow:

    def _use(self, window, pool):
        checker = window._interference_checker
        checker.shutdown()
        checker._pool = pool
        checker._owns_session = False
        checker._running = False
        return checker

    def test_an_edit_cancels_and_marks_stale(self, window):
        pool = _Pool()
        checker = self._use(window, pool)
        window._viewport._assembly = _stand_in()
        revision = checker.schedule(
            window._viewport._assembly, announce=True, source='assembly',
            classification='UNCONTROLLED',
        )
        assert checker.is_running
        assert pool.starts
        window._on_text_changed()
        assert not checker.is_running
        assert checker.revision != revision
        assert pool.cancelled >= 1
        assert window._interference_panel.is_stale
        pool.records = [{
            'op': 'done',
            'revision': revision,
            'cancelled': False,
        }]
        checker._poll()
        assert checker.is_running is False

    def test_a_scrub_defers_one_check(self, window):
        pool = _Pool()
        checker = self._use(window, pool)
        assembly = _stand_in()
        window._viewport._assembly = assembly
        window._feature_tree_is_scrubbing = lambda: True
        window._schedule_interference(assembly, announce=True)
        assert window._interference_deferred
        assert pool.starts == []
        assert window._interference_panel.is_stale
        window._feature_tree_is_scrubbing = lambda: False
        window._run_in_progress = False
        window._flush_deferred_interference()
        assert pool.starts
        assert pool.starts[-1]['revision'] == checker.revision
        assert not window._interference_deferred

    def _arm_tree(self, window):
        from kenforma.part import Part
        from kenforma.ui.feature_tree import FeatureTreePanel
        from kenforma.units import UnitSystem, degree, inch

        part = Part(
            units=UnitSystem(length=inch, angle=degree), name='block',
        )

        @part.sketch(part.XY_plane, name='profile')
        def profile(sk):
            sk.polyline([
                (0 * inch, 0 * inch), (2 * inch, 0 * inch),
                (2 * inch, 1 * inch), (0 * inch, 1 * inch),
            ])
            return sk

        part.extrude(profile, depth=0.5 * inch, name='box')
        tree = FeatureTreePanel()
        tree.load_part(part)
        window._viewport._feature_tree_widget = tree
        window._interference_gesture_tree = None
        window._bind_interference_gestures()
        return tree

    def test_a_bar_click_that_does_not_move_rechecks(self, window, qapp):
        pool = _Pool()
        checker = self._use(window, pool)
        assembly = _stand_in()
        window._viewport._assembly = assembly
        tree = self._arm_tree(window)
        try:
            old = checker.schedule(
                assembly, announce=True, source='assembly',
                classification='UNCONTROLLED',
            )
            assert checker.is_running
            pool.starts.clear()
            assert tree.begin_rollback_drag() is True
            assert tree.finish_rollback_drag() is False
            assert len(pool.starts) == 1
            assert pool.starts[-1]['revision'] != old
            assert checker.is_running
            new = pool.starts[-1]['revision']
            pool.records = [{
                'op': 'done', 'revision': new, 'cancelled': False,
            }]
            checker._poll()
            _pump(qapp)
            assert not window._interference_panel.is_stale
            assert not window._interference_panel.is_checking
        finally:
            tree.deleteLater()

    def test_a_scrub_that_does_not_move_rechecks(self, window, qapp):
        pool = _Pool()
        checker = self._use(window, pool)
        assembly = _stand_in()
        window._viewport._assembly = assembly
        tree = self._arm_tree(window)
        try:
            checker.schedule(
                assembly, announce=False, source='assembly',
                classification='UNCONTROLLED',
            )
            pool.starts.clear()
            assert tree.begin_timeline_scrub() is True
            assert tree.finish_timeline_scrub() is False
            assert len(pool.starts) == 1
            new = pool.starts[-1]['revision']
            pool.records = [{
                'op': 'done', 'revision': new, 'cancelled': False,
            }]
            checker._poll()
            _pump(qapp)
            assert not window._interference_panel.is_stale
            assert not window._interference_panel.is_checking
        finally:
            tree.deleteLater()

    def test_a_noop_gesture_restores_a_finished_report(self, window):
        pool = _Pool()
        checker = self._use(window, pool)
        assembly = _stand_in()
        window._viewport._assembly = assembly
        tree = self._arm_tree(window)
        panel = window._interference_panel
        try:
            from kenforma.assembly.clash import Clash
            report = ClashReport(
                clashes=(Clash('left', 'right', 0.0),), revision=0,
            )
            panel.load_report(report, has_assembly=True)
            assert panel.revision == 0
            assert not panel.is_stale
            revision = checker.revision
            pool.starts.clear()
            assert tree.begin_rollback_drag() is True
            assert panel.is_stale
            assert tree.finish_rollback_drag() is False
            assert pool.starts == []
            assert checker.revision == revision
            assert not panel.is_stale
            assert not panel.is_checking
            assert panel._header.text() == 'Interference  ·  1 pair'
            assert panel.report is report
        finally:
            tree.deleteLater()

    def test_schedule_passes_the_document_path(self, window, tmp_path):
        pool = _Pool()
        self._use(window, pool)
        assembly = _stand_in()
        window._viewport._assembly = assembly
        window._file_path = tmp_path / 'asm.kenforma'
        window._schedule_interference(assembly, announce=False)
        assert pool.starts
        assert pool.starts[-1]['file_path'] == str(window._file_path)
        window._interference_build_s = 12.5
        window._schedule_interference(assembly, announce=False)
        assert pool.starts[-1]['build_s'] == 12.5

    def test_a_progress_tick_does_not_repaint_marks(self):
        assembly = object()
        calls = []
        window = SimpleNamespace(
            _interference_checker=SimpleNamespace(revision=3),
            _viewport=SimpleNamespace(
                _assembly=assembly,
                apply_clash_report=calls.append,
            ),
            _interference_panel=SimpleNamespace(
                show_partial=lambda *args, **kwargs: None,
                show_pair_progress=lambda *args, **kwargs: None,
            ),
            _update_interference=lambda *args, **kwargs: None,
            _announce_interference=lambda *args, **kwargs: None,
        )
        window._apply_interference_marks = (
            KenformaMainWindow._apply_interference_marks.__get__(window)
        )
        report = ClashReport(revision=3)
        KenformaMainWindow._on_interference_report(window, InterferenceDelivery(
            revision=3, assembly_id=id(assembly), report=report,
            announce=False, partial=True, done=4, total=10,
            hits_changed=False,
        ))
        assert calls == []
        KenformaMainWindow._on_interference_report(window, InterferenceDelivery(
            revision=3, assembly_id=id(assembly), report=report,
            announce=False, partial=True, hits_changed=True,
        ))
        assert calls == [report]
        KenformaMainWindow._on_interference_report(window, InterferenceDelivery(
            revision=3, assembly_id=id(assembly), report=report,
            announce=False, partial=False, hits_changed=False,
        ))
        assert calls == [report, report]

    @pytest.mark.timing
    def test_schedule_and_invalidate_wall_time(self, qapp, tmp_path, monkeypatch):
        monkeypatch.setenv('KENFORMA_CLASH_WORK_ROOT', str(tmp_path / 'jobs'))
        (tmp_path / 'jobs').mkdir()
        from kenforma.tools.clash_subprocess import SpawnClashPool

        pool = SpawnClashPool(workers=4)
        panel = InterferencePanel()
        checker = InterferenceChecker(panel, pool=pool)
        try:
            started = time.perf_counter()
            checker.schedule(
                object(), announce=False, source='x = 1\n',
                classification='UNCONTROLLED', assembly_id=1,
            )
            cold = time.perf_counter() - started
            deadline = time.perf_counter() + 30
            while checker.is_running and time.perf_counter() < deadline:
                checker._poll()
                qapp.processEvents()
            assert not checker.is_running
            started = time.perf_counter()
            checker.schedule(
                object(), announce=False, source='x = 1\n',
                classification='UNCONTROLLED', assembly_id=1,
            )
            warm = time.perf_counter() - started
            deadline = time.perf_counter() + 30
            while checker.is_running and time.perf_counter() < deadline:
                checker._poll()
                qapp.processEvents()
            checker.invalidate()
            pool.enqueue([
                {'op': 'sleep', 'seconds': 30, 'revision': 9, 'label': f's{i}'}
                for i in range(4)
            ])
            deadline = time.perf_counter() + 20
            while pool.busy_count < 4 and time.perf_counter() < deadline:
                pool.poll(0.05)
                qapp.processEvents()
            assert pool.busy_count == 4
            started = time.perf_counter()
            checker.invalidate()
            kill = time.perf_counter() - started
            print(
                f'GUI_TIMING schedule_cold={cold:.4f} '
                f'schedule_warm={warm:.4f} invalidate={kill:.4f} '
                f'gui_kill_s={pool.gui_kill_s:.4f} '
                f'gui_spawn_s={pool.gui_spawn_s:.4f}',
                flush=True,
            )
            assert cold < 2.0, cold
            assert warm < 1.0, warm
            assert kill < 1.5, kill
            assert pool.gui_kill_s < 0.5, pool.gui_kill_s
        finally:
            checker.shutdown()
            panel.deleteLater()

    def test_quit_does_not_wait_out_a_live_worker(self, qapp, tmp_path):
        script = textwrap.dedent(
            """
            import os, sys, time
            os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
            os.environ['KENFORMA_CLASH_WORK_ROOT'] = sys.argv[1]
            from PyQt6.QtWidgets import QApplication
            from kenforma.tools.clash_subprocess import SpawnClashPool
            from kenforma.ui.interference_check import InterferenceChecker
            app = QApplication([])
            pool = SpawnClashPool(workers=1)
            checker = InterferenceChecker(pool=pool)
            pool.enqueue([
                {'op': 'sleep', 'seconds': 30, 'revision': 1, 'label': 'long'},
            ])
            deadline = time.perf_counter() + 20
            while pool.busy_count == 0 and time.perf_counter() < deadline:
                pool.poll(0.05)
                app.processEvents()
            if pool.busy_count == 0:
                checker.shutdown()
                sys.exit(3)
            from PyQt6.QtCore import QTimer
            started = time.perf_counter()
            QTimer.singleShot(0, app.quit)
            app.exec()
            elapsed = time.perf_counter() - started
            if not pool.closed or elapsed >= 0.5 or pool.live_workers:
                print(f'elapsed={elapsed} closed={pool.closed} live={pool.live_workers}',
                      file=sys.stderr)
                sys.exit(4)
            print(f'quit_s={elapsed:.4f}')
            """
        )
        proc = subprocess.run(
            [sys.executable, '-c', script, str(tmp_path / 'jobs')],
            capture_output=True, text=True, timeout=40,
            env={**os.environ, 'QT_QPA_PLATFORM': 'offscreen'},
        )
        assert proc.returncode == 0, proc.stderr + proc.stdout


class TestKeepers:
    """Pool-path keepers. Display tier, no kernel query."""

    def _use(self, window, pool):
        checker = window._interference_checker
        checker.shutdown()
        checker._pool = pool
        checker._owns_session = False
        checker._running = False
        return checker

    def test_an_edit_marks_a_finished_report_stale(self, window):
        from kenforma.assembly.clash import Clash

        report = ClashReport(
            clashes=(Clash('left', 'right', 0.0),), revision=0,
        )
        panel = window._interference_panel
        panel.load_report(report, has_assembly=True)
        assert panel._header.text() == 'Interference  ·  1 pair'
        assert not panel.is_stale
        window._on_text_changed()
        assert panel.is_stale
        assert not panel.is_checking
        assert panel.report is report
        assert panel._header.text() == 'Interference  ·  1 pair  ·  stale'
        assert panel._caption.text() == 'stale'
        assert panel._tree.topLevelItemCount() == 1
        assert 'left' in panel._tree.topLevelItem(0).text(0)

    def test_a_run_error_marks_a_finished_report_stale(
            self, window, monkeypatch):
        from kenforma.assembly.clash import Clash

        report = ClashReport(
            clashes=(Clash('left', 'right', 0.0),), revision=0,
        )
        panel = window._interference_panel

        class Boom:
            def __init__(self, should_cancel=None, **kwargs):
                pass

            def run(self, path, source=None):
                raise RuntimeError('runner blew up')

            def run_source(self, source):
                raise RuntimeError('runner blew up')

        monkeypatch.setattr('kenforma.runner.KenformaRunner', Boom)
        window._editor.setText('x = 1\n')
        window._run_timer.stop()
        panel.load_report(report, has_assembly=True)
        assert not panel.is_stale
        assert panel._header.text() == 'Interference  ·  1 pair'
        window._run(solve=False)
        assert panel.is_stale
        assert not panel.is_checking
        assert panel.report is report
        assert panel._header.text() == 'Interference  ·  1 pair  ·  stale'
        assert panel._caption.text() == 'stale'
        assert 'runner blew up' in window._statusbar._msg_label.text()

    def test_new_close_and_open_drop_the_old_report(
            self, window, qapp, tmp_path):
        from kenforma.assembly.clash import Clash

        pool = _Pool()
        checker = self._use(window, pool)
        assembly = _stand_in('old')
        window._viewport._assembly = assembly
        report = ClashReport(
            clashes=(Clash('old_a', 'old_b', 0.0),), revision=1,
        )
        panel = window._interference_panel
        panel.load_report(report, has_assembly=True)
        revision = checker.schedule(
            assembly, announce=True, source='assembly',
            classification='UNCONTROLLED',
        )
        assert panel.is_checking
        window._dirty = False
        window.new_document()
        assert panel.report is None
        assert panel._header.text() == 'Interference'
        assert panel._tree.topLevelItemCount() == 0
        assert not panel.is_checking
        pool._finished = True
        pool.records = [{
            'op': 'done', 'revision': revision, 'cancelled': False,
        }]
        checker._poll()
        checker._bridge.result_ready.emit(InterferenceDelivery(
            revision=revision,
            assembly_id=id(assembly),
            report=report,
            announce=True,
            partial=False,
        ))
        _pump(qapp)
        assert panel.report is None
        assert panel._header.text() == 'Interference'
        assert 'old_a' not in panel._header.text()

        panel.load_report(report, has_assembly=True)
        window._dirty = False
        window.close_document()
        assert panel.report is None
        assert panel._header.text() == 'Interference'
        checker._bridge.result_ready.emit(InterferenceDelivery(
            revision=revision,
            assembly_id=id(assembly),
            report=report,
            announce=True,
            partial=False,
        ))
        _pump(qapp)
        assert panel.report is None

        path = tmp_path / 'next.kenforma'
        path.write_text(
            '# Classification: UNCONTROLLED\nx = 1\n', encoding='utf-8')
        panel.load_report(report, has_assembly=True)
        window._run_now = lambda: None
        window._dirty = False
        window._load_file(path)
        assert panel.report is None
        assert panel._header.text() == 'Interference'
        assert panel._tree.topLevelItemCount() == 0
        checker._bridge.result_ready.emit(InterferenceDelivery(
            revision=revision,
            assembly_id=id(assembly),
            report=report,
            announce=True,
            partial=False,
        ))
        _pump(qapp)
        assert panel.report is None
        assert 'old_a' not in panel._header.text()

    def test_apply_clash_report_refreshes_the_viewport_header(self, window):
        from pathlib import Path

        import numpy as np

        from kenforma.assembly.clash import Clash
        from kenforma.ui.assembly_view import AssemblyView

        def fake_inst(name):
            return SimpleNamespace(
                name=name,
                source_path=Path(f'{name}.kenforma'),
                part=SimpleNamespace(n_features=0, features=[]),
                transform=np.eye(4),
                transparency=1.0,
            )

        asm = SimpleNamespace(
            name='marks',
            n_instances=2,
            n_mates=0,
            classification='UNCONTROLLED',
            instances=[fake_inst('left'), fake_inst('right')],
            mates=[],
        )
        view = AssemblyView()
        try:
            view.load_assembly(asm)
            window._viewport._previews['__assembly__'] = view
            window._viewport._assembly = asm
            report = ClashReport(clashes=(Clash('left', 'right', 0.0),))
            window._viewport.apply_clash_report(report)
            assert window._viewport._header.text() == (
                "Assembly: 'marks'  ·  2 parts  ·  0 mates  ·  "
                'UNCONTROLLED  ·  1 clash'
            )
            assert '1 clash' in view._header.text()
            assert '✕ clash' in view._tree.topLevelItem(0).text(0)
            assert '✕ clash' in view._tree.topLevelItem(1).text(0)
        finally:
            view.deleteLater()


class TestAWorkerThatNeverStarts:
    """Kernel B3: a dead interpreter must not leave the panel on verifying."""

    def _run(self, qapp, tmp_path, monkeypatch, executable):
        monkeypatch.setenv('KENFORMA_CLASH_WORK_ROOT', str(tmp_path / 'jobs'))
        (tmp_path / 'jobs').mkdir()
        from kenforma.tools.clash_subprocess import SpawnClashPool

        panel = InterferencePanel()
        pool = SpawnClashPool(workers=1)
        pool._ctx.set_executable(executable)
        checker = InterferenceChecker(panel, pool=pool)
        assembly = object()

        def paint(delivery):
            if delivery.assembly_id != id(assembly) or delivery.partial:
                return
            panel.load_report(delivery.report, has_assembly=True)

        checker.report_ready.connect(paint)
        try:
            checker.schedule(
                assembly, announce=False,
                source='# Classification: UNCONTROLLED\n',
                classification='UNCONTROLLED',
                assembly_id=id(assembly),
            )
            assert panel.is_checking
            assert 'Checking interference' in panel._caption.text()
            deadline = time.perf_counter() + 15
            while checker.is_running and time.perf_counter() < deadline:
                checker._poll()
                qapp.processEvents()
            assert not checker.is_running
            assert panel._header.text() == 'Interference  ·  unavailable'
            assert 'verifying' not in panel._header.text()
            assert 'verifying' not in panel._caption.text()
            assert 'failed to start' in panel._caption.text()
            assert pool.spawn_count <= 2 * pool._workers_n
            frozen = pool.spawn_count
            checker._poll()
            qapp.processEvents()
            assert pool.spawn_count == frozen
        finally:
            checker.shutdown()
            panel.deleteLater()

    def test_a_worker_that_exits_before_ready_leaves_verifying(
            self, qapp, tmp_path, monkeypatch):
        self._run(qapp, tmp_path, monkeypatch, '/bin/true')

    def test_a_missing_interpreter_leaves_verifying(
            self, qapp, tmp_path, monkeypatch):
        self._run(qapp, tmp_path, monkeypatch, str(tmp_path / 'missing-python'))
