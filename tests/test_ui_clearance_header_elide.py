"""Clearance dock header: elide 'Clearance' first, keep count/selection/stale.

#4581 UI review MED + LOWs. Offscreen, plain tier, no display mark.
Widths are taken from the label's own font metrics, so the pins hold
under any font.
"""
from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
pytest.importorskip('PyQt6.QtWidgets')

from PyQt6.QtWidgets import QApplication, QSizePolicy  # noqa: E402

from kenforma.analysis import (  # noqa: E402
    AnalysisReport, Clearance, Interference, PairResult,
)
from kenforma.ui.clearance import (  # noqa: E402
    SELECTION_SUFFIX, STALE_SUFFIX, TITLE_N_PAIRS, TITLE_ONE_PAIR,
    ClearanceReport,
)

ELLIPSIS = '\u2026'
TAIL = '2 pairs' + SELECTION_SUFFIX + STALE_SUFFIX
FULL = TITLE_N_PAIRS.format(n=2) + SELECTION_SUFFIX + STALE_SUFFIX


def _pair(a, b):
    return PairResult(
        a, b, 'clearance',
        Clearance(5.0, (0.0, 0.0, 0.0), (5.0, 0.0, 0.0)),
        Interference(0.0, ()),
    )


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


def _label(app, text, width):
    from kenforma.ui.clearance_panel import _HeaderLabel
    label = _HeaderLabel(text)
    label.resize(width, 24)
    label.show()
    app.processEvents()
    return label


def _close(app, w):
    w.close()
    w.deleteLater()
    app.processEvents()


def test_full_literal():
    assert FULL == 'Clearance  \u00b7  2 pairs (selection)  \u00b7  stale'


def test_fits_shows_full_text(app):
    from kenforma.ui.clearance_panel import _HeaderLabel
    probe = _HeaderLabel('')
    wide = probe.fontMetrics().horizontalAdvance(FULL) + 40
    probe.deleteLater()
    label = _label(app, FULL, wide)
    try:
        assert label.text() == FULL
    finally:
        _close(app, label)


def test_narrow_drops_the_whole_clearance_segment_first(app):
    from kenforma.ui.clearance_panel import _HeaderLabel
    probe = _HeaderLabel('')
    fm = probe.fontMetrics()
    width = fm.horizontalAdvance(ELLIPSIS + '  \u00b7  ' + TAIL) + 2
    assert width < fm.horizontalAdvance(FULL)
    probe.deleteLater()
    label = _label(app, FULL, width)
    try:
        assert label.text() == TAIL
        assert label.full_text() == FULL
        assert label.toolTip() == FULL
    finally:
        _close(app, label)


def test_narrower_than_the_tail_elides_it_from_the_left(app):
    from kenforma.ui.clearance_panel import _HeaderLabel
    probe = _HeaderLabel('')
    width = probe.fontMetrics().horizontalAdvance(TAIL) * 2 // 3
    probe.deleteLater()
    label = _label(app, FULL, width)
    try:
        shown = label.text()
        assert shown.startswith(ELLIPSIS)
        assert shown.endswith('stale')
        assert 'Clear' not in shown
        assert 'rance' not in shown
    finally:
        _close(app, label)


def test_title_without_the_segment_elides_as_is(app):
    from kenforma.ui.clearance_panel import _HeaderLabel
    text = 'Checking clearance of many parts'
    probe = _HeaderLabel('')
    width = probe.fontMetrics().horizontalAdvance(text) // 2
    probe.deleteLater()
    label = _label(app, text, width)
    try:
        assert label.text().startswith(ELLIPSIS)
        assert label.text().endswith('parts')
    finally:
        _close(app, label)


def test_zero_width_shows_the_full_text(app):
    from kenforma.ui.clearance_panel import _HeaderLabel
    label = _HeaderLabel(FULL)
    try:
        assert label.contentsRect().width() <= 0 or not label.isVisible()
        label.resize(0, 24)
        label.setText(FULL)
        assert label.contentsRect().width() <= 0
        assert label.text() == FULL
    finally:
        label.deleteLater()
        app.processEvents()


def test_set_text_on_a_narrow_label_elides(app):
    from kenforma.ui.clearance_panel import _HeaderLabel
    probe = _HeaderLabel('')
    width = probe.fontMetrics().horizontalAdvance(ELLIPSIS + TAIL) + 2
    probe.deleteLater()
    label = _label(app, 'Clearance', width)
    try:
        assert label.text() == 'Clearance'
        label.setText(FULL)
        assert label.text() == TAIL
        assert label.full_text() == FULL
    finally:
        _close(app, label)


def test_font_change_re_elides(app):
    label = _label(app, FULL, 10)
    try:
        width = label.fontMetrics().horizontalAdvance(FULL) + 4
        label.resize(width, 24)
        app.processEvents()
        assert label.text() == FULL
        font = label.font()
        font.setPointSizeF(font.pointSizeF() * 2)
        label.setFont(font)
        app.processEvents()
        assert label.width() == width
        assert label.text() != FULL
        assert label.text().endswith('stale')
    finally:
        _close(app, label)


def test_regrow_restores_full_text(app):
    from kenforma.ui.clearance_panel import _HeaderLabel
    probe = _HeaderLabel('')
    fm = probe.fontMetrics()
    narrow = fm.horizontalAdvance(ELLIPSIS + TAIL) + 2
    wide = fm.horizontalAdvance(FULL) + 40
    probe.deleteLater()
    label = _label(app, FULL, narrow)
    try:
        assert label.text().endswith(TAIL)
        label.resize(wide, 24)
        app.processEvents()
        assert label.text() == FULL
    finally:
        _close(app, label)


def test_horizontal_policy_is_ignored(app):
    label = _label(app, FULL, 200)
    try:
        assert (label.sizePolicy().horizontalPolicy()
                == QSizePolicy.Policy.Ignored)
        assert label.sizeHint().width() == 0
        assert label.minimumSizeHint().width() == 0
    finally:
        _close(app, label)


def test_mark_stale_reads_the_full_title_not_the_elided_one(app):
    from kenforma.ui.clearance_panel import ClearancePanel
    panel = ClearancePanel()
    try:
        report = ClearanceReport(
            pairs=tuple(_pair(a, b) for a, b in (('a', 'b'), ('a', 'c'))),
            selection=True)
        panel.load_report(report)
        header = panel._header
        header.setFixedWidth(header.fontMetrics().horizontalAdvance(
            ELLIPSIS + '2 pairs' + SELECTION_SUFFIX) + 2)
        panel.show()
        app.processEvents()
        assert header.full_text() == TITLE_N_PAIRS.format(n=2) + SELECTION_SUFFIX
        assert header.text() != header.full_text()
        panel.mark_stale()
        app.processEvents()
        assert header.full_text() == FULL
        assert ELLIPSIS not in header.full_text()
        panel.mark_stale()
        app.processEvents()
        assert header.full_text() == FULL
    finally:
        _close(app, panel)


def test_one_pair_title_tail_kept(app):
    from kenforma.ui.clearance_panel import _HeaderLabel
    full = TITLE_ONE_PAIR + SELECTION_SUFFIX + STALE_SUFFIX
    tail = '1 pair' + SELECTION_SUFFIX + STALE_SUFFIX
    probe = _HeaderLabel('')
    width = probe.fontMetrics().horizontalAdvance(ELLIPSIS + tail) + 2
    probe.deleteLater()
    label = _label(app, full, width)
    try:
        assert label.text().endswith(tail)
    finally:
        _close(app, label)
