"""
tests/test_ui_l39_error_panel_live_resize_reveal.py
===================================================
A live width change re-wraps the Script Run error body. The panel now
reveals again, so a live panel matches a fresh open at the new width
(#4395 UI MED: 26 px 1114 -> 700 left the sentence out of view). When the selected
'line N' frame and the sentence's first line fit in the body together,
the scroll stops at the frame so both show (#4395 UXC LOW); when they
do not fit, the frame line wins and starts the view (Andrew,
2026-11-25, #4395 FU). Offscreen.

=====  ==============================================  ==========================
id     mutant                                          killed by
=====  ==============================================  ==========================
L1     no reveal on a width change                     ``test_a_live_width_*``
L2     sentence start always, frame never kept         ``test_the_frame_and_*``
L3     sentence wins when both cannot fit (old rule)   ``test_the_frame_wins_*``
=====  ==============================================  ==========================
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtWidgets import QApplication  # noqa: E402

from kenforma.ui.error_panel import ErrorPanel  # noqa: E402
from tests.test_ui_l39_error_panel_header_font import _set_qss_chrome  # noqa: E402
from tests.test_ui_l39_error_panel_reason_in_view import (  # noqa: E402
    PANEL_W, TB, _in_view, _reason_top,
)

LONG = TB + ' and more words' * 60
NARROW_W = 700


@pytest.fixture
def qapp():
    app = QApplication.instance() or QApplication([])
    before = app.styleSheet()
    yield app
    app.setStyleSheet(before)
    app.processEvents()


def _settle(app):
    for _ in range(4):
        app.processEvents()


def _open(app, tb, width):
    panel = ErrorPanel()
    panel.resize(width, 400)
    panel.show()
    _settle(app)
    panel.show_error('x', tb)
    _settle(app)
    return panel


def _value(panel):
    return panel._body.verticalScrollBar().value()


def _frame_top(panel):
    doc = panel._body.document()
    cursor = panel._body.textCursor()
    block = doc.findBlock(cursor.selectionStart())
    line = block.layout().lineForTextPosition(
        cursor.selectionStart() - block.position())
    return int(doc.documentLayout().blockBoundingRect(block).top() + line.y())


@pytest.mark.parametrize('spec', ['13px', '26px'])
@pytest.mark.parametrize('tb', [TB, LONG], ids=['linear', 'long'])
def test_a_live_width_change_matches_a_fresh_open(qapp, spec, tb):
    _set_qss_chrome(qapp, spec)
    fresh = _open(qapp, tb, NARROW_W)
    try:
        fresh_value = _value(fresh)
    finally:
        fresh.close()
    live = _open(qapp, tb, PANEL_W)
    try:
        live.resize(NARROW_W, 400)
        _settle(qapp)
        assert _in_view(live, _frame_top(live))
        assert _value(live) == fresh_value
    finally:
        live.close()


def test_the_frame_and_the_sentence_show_together_when_they_fit(qapp):
    _set_qss_chrome(qapp, '13px')
    panel = _open(qapp, LONG, PANEL_W)
    try:
        assert panel._body.textCursor().selectedText() == 'line 14'
        assert _frame_top(panel) < _reason_top(panel)
        assert _in_view(panel, _frame_top(panel))
        assert _in_view(panel, _reason_top(panel))
    finally:
        panel.close()


def test_the_frame_wins_when_both_cannot_fit(qapp):
    _set_qss_chrome(qapp, '26px')
    panel = _open(qapp, TB, PANEL_W)
    try:
        assert panel._body.textCursor().selectedText() == 'line 14'
        assert _reason_top(panel) - _frame_top(panel) >= (
            panel._body.viewport().height())
        assert _value(panel) == _frame_top(panel)
        assert _in_view(panel, _frame_top(panel))
        assert not _in_view(panel, _reason_top(panel))
    finally:
        panel.close()
