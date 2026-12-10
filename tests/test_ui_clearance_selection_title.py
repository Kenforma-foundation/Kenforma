"""#3715: a Clearance pass narrowed to the selection says so in its title."""

from __future__ import annotations

import os
from types import SimpleNamespace

import pytest

from kenforma.analysis import (
    AnalysisReport,
    AnalysisUnavailableError,
    Clearance,
    Interference,
    PairResult,
)
from kenforma.ui.clearance import (
    SELECTION_SUFFIX,
    STALE_SUFFIX,
    TITLE_N_PAIRS,
    TITLE_NO_PAIRS,
    TITLE_ONE_PAIR,
    TITLE_UNAVAILABLE,
    ClearanceReport,
    panel_title,
    report_clearance,
)
from kenforma.units import UnitSystem


def _pair(a, b, distance):
    return PairResult(
        a, b, 'clearance',
        Clearance(distance, (0.0, 0.0, 0.0), (distance, 0.0, 0.0)),
        Interference(0.0, ()),
    )


def _inst(name, *, part=True, suppressed=False):
    return SimpleNamespace(
        name=name, part=object() if part else None, suppressed=suppressed,
        transform=object(), source_path=f'{name}.kenforma',
    )


def _asm(*instances):
    return SimpleNamespace(
        name='asm', instances=list(instances), n_instances=len(instances),
        clashes=lambda: (), _units=UnitSystem('mm', 'degree'),
    )


def _all_pairs(*_bodies, names=None):
    pairs = []
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            pairs.append(_pair(a, b, 5.0))
    return AnalysisReport(tuple(pairs))


def _none(*_bodies, names=None):
    return AnalysisReport(())


def _two_pairs(*_bodies, names=None):
    return AnalysisReport((
        _pair(names[0], names[1], 5.0),
        _pair(names[0], names[2], 6.0),
    ))


def test_suffix_text():
    assert SELECTION_SUFFIX == ' (selection)'


@pytest.mark.parametrize('selected, n, title', [
    (('a', 'b'), 1, TITLE_ONE_PAIR + ' (selection)'),
    (('a', 'b', 'c'), 3, TITLE_N_PAIRS.format(n=3) + ' (selection)'),
    ((), 6, TITLE_N_PAIRS.format(n=6)),
    (('a',), 6, TITLE_N_PAIRS.format(n=6)),
    (('a', 'b', 'c', 'd'), 6, TITLE_N_PAIRS.format(n=6)),
    (('a', 'zz'), 6, TITLE_N_PAIRS.format(n=6)),
])
def test_assembly_titles(selected, n, title):
    asm = _asm(*(_inst(x) for x in 'abcd'))
    report = report_clearance(asm, selected=selected, analyze_fn=_all_pairs)
    assert len(report.pairs) == n
    assert report.selection is (title.endswith(SELECTION_SUFFIX))
    assert panel_title(report) == title


def test_no_pairs_in_selection():
    asm = _asm(*(_inst(x) for x in 'abc'))
    report = report_clearance(asm, selected=('a', 'b'), analyze_fn=_none)
    assert panel_title(report) == TITLE_NO_PAIRS + ' (selection)'


def test_whole_live_set_selected_is_not_a_selection():
    # c is suppressed and d has no part: a and b ARE every live instance.
    asm = _asm(_inst('a'), _inst('b'), _inst('c', suppressed=True),
               _inst('d', part=False))
    report = report_clearance(asm, selected=('a', 'b'), analyze_fn=_all_pairs)
    assert report.selection is False
    assert panel_title(report) == TITLE_ONE_PAIR


def test_unavailable_title_has_no_suffix():
    def _raise(*_bodies, names=None):
        raise AnalysisUnavailableError()
    asm = _asm(*(_inst(x) for x in 'abc'))
    report = report_clearance(asm, selected=('a', 'b'), analyze_fn=_raise)
    assert panel_title(report) == TITLE_UNAVAILABLE


def test_body_list_run_is_never_a_selection():
    report = report_clearance([object(), object()], names=['p', 'q'],
                              selected=('p',), analyze_fn=_all_pairs)
    assert report.selection is False
    assert panel_title(report) == TITLE_ONE_PAIR


def test_part_run_title_unchanged():
    report = ClearanceReport(selection=True)
    assert panel_title(report, has_assembly=False) == 'Clearance'


def test_default_report_is_not_a_selection():
    assert ClearanceReport().selection is False


def test_panel_header_shows_selection():
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    pytest.importorskip('PyQt6.QtWidgets')
    from PyQt6.QtWidgets import QApplication
    from kenforma.ui.clearance_panel import ClearancePanel
    app = QApplication.instance() or QApplication([])
    panel = ClearancePanel()
    try:
        asm = _asm(*(_inst(x) for x in 'abc'))
        report = report_clearance(asm, selected=('a', 'b'),
                                  analyze_fn=_all_pairs)
        panel.load_report(report)
        assert panel._header.text() == TITLE_ONE_PAIR + ' (selection)'
        panel.mark_stale()
        assert panel._header.text().startswith(TITLE_ONE_PAIR + ' (selection)')
        full = report_clearance(asm, analyze_fn=_all_pairs)
        panel.load_report(full)
        assert panel._header.text() == TITLE_N_PAIRS.format(n=3)
    finally:
        panel.deleteLater()
        app.processEvents()


def test_stale_selection_title_does_not_widen_the_panel():
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    pytest.importorskip('PyQt6.QtWidgets')
    from PyQt6.QtWidgets import QApplication
    from kenforma.ui.clearance_panel import ClearancePanel
    app = QApplication.instance() or QApplication([])
    panel = ClearancePanel()
    try:
        asm = _asm(*(_inst(x) for x in 'abcd'))
        report = report_clearance(
            asm, selected=('a', 'b', 'c'), analyze_fn=_two_pairs)
        assert report.selection is True
        panel.load_report(report)
        panel.resize(256, 400)
        panel.show()
        app.processEvents()
        hint_before = panel._header.sizeHint().width()
        min_before = panel._header.minimumSizeHint().width()
        width_before = panel.width()
        panel.mark_stale()
        app.processEvents()
        full = (TITLE_N_PAIRS.format(n=2) + SELECTION_SUFFIX + STALE_SUFFIX)
        assert panel._header.full_text() == full
        assert panel._header.toolTip() == full
        assert panel._header.minimumSizeHint().width() <= 256
        assert panel._header.sizeHint().width() <= hint_before
        assert panel._header.minimumSizeHint().width() <= min_before
        assert panel.width() <= width_before
        shown = panel._header.text()
        avail = panel._header.contentsRect().width()
        if panel._header.fontMetrics().horizontalAdvance(full) <= avail:
            assert shown == full
            assert '(selection)' in shown
            assert 'stale' in shown
        panel.resize(800, 400)
        app.processEvents()
        shown = panel._header.text()
        assert '(selection)' in shown
        assert 'stale' in shown
    finally:
        panel.close()
        panel.deleteLater()
        app.processEvents()


def test_varargs_body_run_is_never_a_selection():
    report = report_clearance(object(), object(), names=['p', 'q'],
                              selected=('p', 'q'), analyze_fn=_all_pairs)
    assert report.selection is False
    assert panel_title(report) == TITLE_ONE_PAIR


def test_varargs_starting_with_an_assembly_is_never_a_selection():
    # Pins ``len(bodies) != 1`` in ``_narrowed_to_selection``. Dropping
    # that guard still sees an assembly in bodies[0] and fewer items
    # than its live set, and would mark a body-list run as a selection.
    asm = _asm(*(_inst(x) for x in 'abc'))
    report = report_clearance(
        asm, object(), names=['p', 'q'], selected=('a', 'b'),
        analyze_fn=_all_pairs,
    )
    assert report.selection is False
    assert panel_title(report) == TITLE_ONE_PAIR


def test_unavailable_wins_over_selection():
    report = ClearanceReport(unavailable='x', selection=True)
    assert panel_title(report) == TITLE_UNAVAILABLE
