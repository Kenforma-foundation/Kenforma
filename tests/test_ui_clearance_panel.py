"""
tests/test_ui_clearance_panel.py
================================
Offscreen widget tests for Clearance mode.
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt

require_qt()

from types import SimpleNamespace                              # noqa: E402

from PyQt6.QtWidgets import QApplication                       # noqa: E402

from kenforma.analysis import (                          # noqa: E402
    AnalysisReport, Clearance, ContactFace, Interference, PairResult,
)
from kenforma.ui.clearance import (                            # noqa: E402
    DOCK_TITLE,
    MODE_CLEARANCE,
    MODE_INTERFERENCE,
    STALE_CAPTION,
    TITLE,
    TITLE_STALE,
    VERIFYING_CAPTION,
    ClearanceReport,
    OccWorkGate,
)
from kenforma.ui.clearance_check import ClearanceChecker       # noqa: E402
from kenforma.ui.clearance_panel import (                      # noqa: E402
    ClearancePanel, build_analysis_host,
)
from kenforma.ui.interference_panel import InterferencePanel   # noqa: E402
from kenforma.ui.mainwindow import KenformaMainWindow          # noqa: E402
from ._ui_window import closing                                # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def panel(qapp):
    p = ClearancePanel()
    yield p
    p.deleteLater()


def _pair(a, b, distance, volume=0.0, faces=()):
    kind = 'clearance'
    if volume > 0.0:
        kind = 'interference'
    elif distance <= 0.0:
        kind = 'contact'
    contacts = tuple(
        face if isinstance(face, ContactFace) else ContactFace(*face)
        for face in faces
    )
    return PairResult(
        a, b, kind,
        Clearance(distance, (0.0, 0.0, 0.0), (distance, 0.0, 0.0)),
        Interference(volume, contacts),
    )


def _report(*pairs, unavailable=None):
    return ClearanceReport(pairs=tuple(pairs), unavailable=unavailable)


class TestTheList:
    def test_a_gap_row_shows_three_decimals(self, panel):
        panel.load_report(_report(_pair('left', 'right', 5.0)), has_assembly=True)
        item = panel._tree.topLevelItem(0)
        assert item.text(0) == 'left · right'
        assert item.text(1) == '5.000 mm'
        assert '1 pair' in panel._header.text()

    def test_touching_lists_contact_children(self, panel):
        panel.load_report(_report(_pair(
            'a', 'b', 0.0,
            faces=(('a', 'Box.side_1'), ('b', 'Box.side_0')),
        )), has_assembly=True)
        item = panel._tree.topLevelItem(0)
        assert item.text(1) == '0.000 mm'
        assert item.childCount() == 2
        assert item.child(0).text(1) == 'contact'
        assert item.isExpanded()

    def test_overlap_shows_the_volume(self, panel):
        panel.load_report(
            _report(_pair('a', 'b', 0.0, volume=500.0)), has_assembly=True)
        assert panel._tree.topLevelItem(0).text(2) == '500.000 mm³'

    def test_smallest_clearance_is_first(self, panel):
        panel.load_report(_report(
            _pair('far', 'x', 20.0), _pair('near', 'y', 2.0),
        ), has_assembly=True)
        assert panel._tree.topLevelItem(0).text(0) == 'near · y'

    def test_unavailable_is_a_caption(self, panel):
        panel.load_report(_report(
            unavailable='pythonocc-core is required for clearance analysis.'),
            has_assembly=True)
        assert panel._tree.topLevelItemCount() == 0
        assert 'unavailable' in panel._header.text()
        assert 'pythonocc' in panel._caption.text().lower()

    def test_clear_empties_it(self, panel):
        panel.load_report(_report(_pair('a', 'b', 5.0)), has_assembly=True)
        panel.clear()
        assert panel._tree.topLevelItemCount() == 0
        assert panel._header.text() == 'Clearance'


class TestAClick:
    def test_a_click_announces_the_pair(self, panel):
        panel.load_report(_report(_pair('left', 'right', 5.0)), has_assembly=True)
        seen = []
        panel.pair_selected.connect(lambda a, b: seen.append((a, b)))
        item = panel._tree.topLevelItem(0)
        panel._on_item_clicked(item, 0)
        assert seen == [('left', 'right')]
        assert panel.selected_pair() == ('left', 'right')

    def test_a_contact_child_selects_the_pair(self, panel):
        panel.load_report(_report(_pair(
            'a', 'b', 0.0, faces=(('a', 'Box.side_1'),),
        )), has_assembly=True)
        seen = []
        panel.pair_selected.connect(lambda a, b: seen.append((a, b)))
        panel._on_item_clicked(panel._tree.topLevelItem(0).child(0), 0)
        assert seen == [('a', 'b')]


class TestTheChecker:
    def test_a_finished_pass_lands_on_the_panel(self, qapp, panel):
        checker = ClearanceChecker(panel)
        kernel = AnalysisReport((_pair('left', 'right', 5.0),))
        asm = SimpleNamespace(
            name='asm',
            instances=[
                SimpleNamespace(
                    name=n, part=object(), suppressed=False,
                    transform=object(), source_path=f'{n}.kenforma',
                ) for n in ('left', 'right')
            ],
            n_instances=2, clashes=lambda: (), _units=None,
        )
        try:
            checker.schedule(asm, analyze_fn=lambda *a, names=None: kernel)
            for worker in list(checker._workers):
                try:
                    worker.wait(2000)
                except RuntimeError:
                    continue
            qapp.processEvents()
            qapp.processEvents()
            assert panel._tree.topLevelItem(0).text(1) == '5.000 mm'
            assert not panel.is_checking
        finally:
            checker.shutdown()

    def test_a_worker_error_emits_report_ready(self, qapp, panel):
        checker = ClearanceChecker(panel)
        ready = []
        done = []
        checker.report_ready.connect(ready.append)
        checker.job_finished.connect(done.append)
        asm = SimpleNamespace(
            name='asm',
            instances=[
                SimpleNamespace(
                    name=n, part=object(), suppressed=False,
                    transform=object(), source_path=f'{n}.kenforma',
                ) for n in ('left', 'right')
            ],
            n_instances=2, clashes=lambda: (), _units=None,
        )

        def boom(*_a, names=None):
            raise RuntimeError('occ blew up')

        try:
            checker.schedule(asm, analyze_fn=boom)
            for worker in list(checker._workers):
                try:
                    worker.wait(2000)
                except RuntimeError:
                    continue
            qapp.processEvents()
            qapp.processEvents()
            assert ready
            assert done
            assert 'occ blew up' in ready[0].report.unavailable
            assert ready[0].revision == done[0].revision
        finally:
            checker.shutdown()

    def test_a_stale_finish_still_frees_the_job(self, qapp, panel):
        checker = ClearanceChecker(panel)
        ready = []
        done = []
        checker.report_ready.connect(ready.append)
        checker.job_finished.connect(done.append)
        asm = SimpleNamespace(
            name='asm',
            instances=[
                SimpleNamespace(
                    name=n, part=object(), suppressed=False,
                    transform=object(), source_path=f'{n}.kenforma',
                ) for n in ('left', 'right')
            ],
            n_instances=2, clashes=lambda: (), _units=None,
        )
        kernel = AnalysisReport((_pair('left', 'right', 5.0),))
        try:
            checker.schedule(
                asm, analyze_fn=lambda *a, names=None: kernel)
            checker.invalidate()
            for worker in list(checker._workers):
                try:
                    worker.wait(2000)
                except RuntimeError:
                    continue
            qapp.processEvents()
            qapp.processEvents()
            assert ready == []
            assert done
            assert done[0].revision != checker.revision
        finally:
            checker.shutdown()


class TestInterferenceNotify:
    def test_a_cancelled_pool_emits_job_finished_when_idle(self, qapp):
        from kenforma.ui.interference_check import InterferenceChecker

        class _Pool:
            def __init__(self):
                self._finished = False

            def start_check(self, **_kwargs):
                self._finished = False

            def cancel(self):
                self._finished = True

            def poll(self, wait_s=0):
                return []

            def finished(self):
                return self._finished

            def shutdown(self):
                self.cancel()

        panel = InterferencePanel()
        checker = InterferenceChecker(panel, pool=_Pool())
        done = []
        ready = []
        checker.job_finished.connect(done.append)
        checker.report_ready.connect(ready.append)
        try:
            checker.schedule(
                object(), announce=False, source='',
                classification='UNCONTROLLED',
            )
            checker.invalidate(notify=True)
            qapp.processEvents()
            assert done
            assert ready == []
            assert done[0].revision != checker.revision
        finally:
            checker.shutdown()
            panel.deleteLater()


class TestTheModeHost:
    def test_the_combo_switches_the_stack(self, qapp):
        clash = InterferencePanel()
        clearance = ClearancePanel()
        host, mode, stack = build_analysis_host(clash, clearance)
        try:
            assert mode.itemData(1) == MODE_CLEARANCE
            assert stack.currentWidget() is clash
            mode.setCurrentIndex(1)
            assert stack.currentWidget() is clearance
        finally:
            host.deleteLater()
            clash.deleteLater()
            clearance.deleteLater()


class TestCaptions:
    def test_verifying_and_stale_use_the_constants(self, panel):
        panel.show_verifying(1)
        assert panel._header.text() == TITLE
        assert panel._caption.text() == VERIFYING_CAPTION
        panel.mark_stale()
        assert panel._header.text() == TITLE_STALE
        assert panel._caption.text() == STALE_CAPTION


class _FakeChecker:
    def __init__(self):
        self.calls = []
        self.revision = 1

    def schedule(self, assembly, **kwargs):
        self.calls.append(dict(kwargs, assembly=assembly))
        return self.revision


class _FakeMode:
    def __init__(self, data):
        self._data = data

    def currentData(self):
        return self._data

    def itemData(self, _index):
        return self._data


class _FakeDock:
    def __init__(self, hidden=False):
        self._hidden = hidden

    def isHidden(self):
        return self._hidden


class _ScheduleWin:
    _schedule_clearance = KenformaMainWindow._schedule_clearance
    _clearance_should_run = KenformaMainWindow._clearance_should_run
    _dock_is_open = staticmethod(KenformaMainWindow._dock_is_open)
    _on_clearance_report = KenformaMainWindow._on_clearance_report
    _invalidate_interference = KenformaMainWindow._invalidate_interference
    _remember_occ_job = KenformaMainWindow._remember_occ_job
    _release_occ_job = KenformaMainWindow._release_occ_job
    _on_occ_work_error = KenformaMainWindow._on_occ_work_error

    def __init__(self, *, mode=MODE_CLEARANCE, hidden=False):
        self._clearance_checker = _FakeChecker()
        self._interference_checker = SimpleNamespace(
            invalidate=lambda notify=False: None, revision=1)
        self._analysis_mode = _FakeMode(mode)
        self._interference_dock = _FakeDock(hidden)
        self.instance_selection = ['left', 'right']
        self._clearance_from_pair_click = False
        self._occ_work = OccWorkGate(on_error=self._on_occ_work_error)
        self._occ_jobs = {}
        self._clearance_panel = None
        self._viewport = SimpleNamespace(_assembly=None)
        self._statusbar = SimpleNamespace(show_message=lambda _m: None)
        self._interference_deferred = False
        self._interference_restore = None

    def _feature_tree_is_scrubbing(self):
        return False


class TestCostAndScope:
    def test_no_analyze_in_interference_mode_or_when_hidden(self, qapp):
        asm = object()
        hidden = _ScheduleWin(mode=MODE_CLEARANCE, hidden=True)
        hidden._schedule_clearance(asm, announce=False)
        assert hidden._clearance_checker.calls == []

        clash = _ScheduleWin(mode=MODE_INTERFERENCE, hidden=False)
        clash._schedule_clearance(asm, announce=False)
        assert clash._clearance_checker.calls == []

        ready = _ScheduleWin(mode=MODE_CLEARANCE, hidden=False)
        ready._schedule_clearance(asm, announce=False)
        assert len(ready._clearance_checker.calls) == 1

    def test_a_pair_click_does_not_narrow_the_next_run(self, qapp):
        win = _ScheduleWin(mode=MODE_CLEARANCE, hidden=False)
        win.instance_selection = ['left', 'right']
        win._clearance_from_pair_click = True
        win._schedule_clearance(object(), announce=False)
        assert win._clearance_checker.calls[0]['selected'] == ()

    def test_a_later_multi_selection_narrows_again(self, qapp):
        win = _ScheduleWin(mode=MODE_CLEARANCE, hidden=False)
        win.instance_selection = ['left', 'right']
        win._clearance_from_pair_click = True
        win._schedule_clearance(object(), announce=False)
        assert win._clearance_from_pair_click is False
        win._occ_work.release('clearance')
        win.instance_selection = ['a', 'c']
        win._schedule_clearance(object(), announce=False)
        assert win._clearance_checker.calls[1]['selected'] == ('a', 'c')

    def test_occ_workers_are_serialized(self, qapp):
        win = _ScheduleWin(mode=MODE_CLEARANCE, hidden=False)
        win._occ_work.request('interference', lambda: None)
        win._schedule_clearance(object(), announce=False)
        assert win._clearance_checker.calls == []
        assert win._occ_work.busy == 'interference'
        win._occ_work.release('interference')
        assert len(win._clearance_checker.calls) == 1
        assert win._occ_work.busy == 'clearance'

    def test_invalidate_does_not_free_a_running_job(self, qapp):
        win = _ScheduleWin(mode=MODE_CLEARANCE, hidden=False)
        started = []
        win._occ_work.request('interference', lambda: started.append('i'))
        win._invalidate_interference()
        win._schedule_clearance(object(), announce=False)
        assert started == ['i']
        assert win._clearance_checker.calls == []
        assert win._occ_work.busy == 'interference'
        win._occ_work.release('interference')
        assert len(win._clearance_checker.calls) == 1
        assert started == ['i']

    def test_a_raising_start_shows_the_error(self, qapp):
        from kenforma.ui.clearance import START_FAILED

        messages = []
        win = _ScheduleWin()
        win._statusbar = SimpleNamespace(show_message=messages.append)
        win._occ_work = OccWorkGate(on_error=win._on_occ_work_error)

        def boom():
            raise RuntimeError('no occ')

        win._occ_work.request('clearance', boom)
        assert messages == [START_FAILED.format(
            kind='clearance', exc='RuntimeError: no occ')]
        assert win._occ_work.busy is None

    def test_a_stale_report_does_not_free_a_newer_job(self, qapp):
        win = _ScheduleWin(mode=MODE_CLEARANCE, hidden=False)
        win._occ_jobs['clearance'] = (1, 4)
        win._occ_work.request('clearance', lambda: None)
        assert win._occ_work.job == 1
        win._release_occ_job('clearance', SimpleNamespace(revision=3, partial=False))
        assert win._occ_work.busy == 'clearance'
        win._release_occ_job('clearance', SimpleNamespace(revision=4, partial=False))
        assert win._occ_work.busy is None


class TestLoadOnce:
    def test_one_delivery_loads_the_panel_once(self, qapp, panel):
        loads = []
        original = panel.load_report

        def _count(report, **kwargs):
            loads.append(report)
            return original(report, **kwargs)

        panel.load_report = _count
        checker = ClearanceChecker(panel)
        kernel = AnalysisReport((_pair('left', 'right', 5.0),))
        asm = SimpleNamespace(
            name='asm',
            instances=[
                SimpleNamespace(
                    name=n, part=object(), suppressed=False,
                    transform=object(), source_path=f'{n}.kenforma',
                ) for n in ('left', 'right')
            ],
            n_instances=2, clashes=lambda: (), _units=None,
        )
        seen = []
        checker.report_ready.connect(seen.append)
        try:
            checker.schedule(asm, analyze_fn=lambda *a, names=None: kernel)
            for worker in list(checker._workers):
                try:
                    worker.wait(2000)
                except RuntimeError:
                    continue
            qapp.processEvents()
            qapp.processEvents()
            assert len(loads) == 1
            assert seen
            win = _ScheduleWin()
            win._clearance_checker = checker
            win._viewport = SimpleNamespace(_assembly=asm)
            win._on_clearance_report(seen[0])
            assert len(loads) == 1
        finally:
            checker.shutdown()


class TestDockTitle:
    def test_the_dock_title_covers_both_modes(self, qapp):
        win = KenformaMainWindow()
        try:
            assert win._interference_dock.windowTitle() == DOCK_TITLE
            assert DOCK_TITLE == 'Interference / Clearance'
        finally:
            closing(win, destroy=True)
