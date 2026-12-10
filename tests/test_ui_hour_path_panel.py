"""
tests/test_ui_hour_path_panel.py
================================
Offscreen widget tests for the Hour path dock.

The tour cursor is claimed in ``tests/test_hour_path.py`` (no Qt).
This file is the shell: the action row gates to the current beat,
out-of-order clicks refuse with the Decision 5 status line, and
verified completion paints a green check then auto-advances.

Everything here needs a Qt6 stack, so the whole file carries the
``display`` marker and the ``require_qt()`` guard.
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import QApplication                      # noqa: E402

from kenforma.ui.hour_path import (                           # noqa: E402
    ACTION_BUTTON_MIN_PX,
    EXTRUDE_ACTION,
    FINISH_ACTION,
    HOUR_PATH_BANNER,
    HOUR_PATH_PARKED,
    OPEN_SAMPLE_ACTION,
    OUT_OF_ORDER,
    READ_MORE_LABEL,
    action_for_step,
)
from kenforma.ui.hour_path_panel import HourPathPanel         # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def panel(qapp):
    p = HourPathPanel()
    yield p
    p.deleteLater()


class TestStepGate:

    def test_the_primary_is_the_current_beat_only(self, panel):
        assert panel._primary_btn.text() == OPEN_SAMPLE_ACTION
        assert panel._primary_btn.minimumHeight() >= ACTION_BUTTON_MIN_PX
        assert panel._primary_btn.minimumHeight() <= 32
        assert panel._primary_btn.sizePolicy().horizontalPolicy() != 0

    def test_skipping_ahead_refuses_with_the_status_line(self, panel):
        panel.go(3)
        assert panel.tour.index == 0
        assert panel._status.text() == OUT_OF_ORDER

    def test_complete_advances_and_marks_the_row(self, panel):
        panel.complete_current('sample')
        assert panel.tour.step.key == 'sketch'
        assert panel.tour.is_completed(0)
        assert panel._list.item(0).text().startswith('✓')
        assert '(current)' in panel._list.item(1).text()

    def test_extrude_primary_uses_the_toolbar_verb(self, panel):
        for key in ('sample', 'sketch'):
            panel.complete_current(key)
        assert panel.tour.step.key == 'extrude'
        assert panel._primary_btn.text() == EXTRUDE_ACTION
        assert panel._primary_btn.text() == action_for_step(panel.tour.step)

    def test_finish_is_the_primary_after_beat_five(self, panel):
        for step in panel.tour.steps:
            panel.complete_current(step.key)
        assert panel.tour.finished
        assert panel._primary_btn.text() == FINISH_ACTION

    def test_primary_click_emits_the_current_verb(self, panel):
        seen = []
        panel.open_sample_requested.connect(lambda: seen.append('sample'))
        panel._primary_btn.click()
        assert seen == ['sample']

    def test_the_banner_names_extrude(self, panel):
        assert panel._banner.text() == HOUR_PATH_BANNER
        assert 'extrude' in panel._banner.text()

    def test_read_more_is_the_dock_writeup(self, panel):
        assert panel._writeup_btn.text() == READ_MORE_LABEL
        assert panel._read_more.isHidden()
        panel.show_read_more(True)
        assert not panel._read_more.isHidden()
        assert 'Hour path' in panel._read_more.toHtml()

    def test_completed_rows_are_dimmed(self, panel):
        panel.complete_current('sample')
        color = panel._list.item(0).foreground().color()
        assert color.name().lower() != '#a6e3a1'

    def test_park_shows_the_parked_status(self, panel):
        panel.park()
        assert panel.tour.parked
        assert panel._status.text() == HOUR_PATH_PARKED
        assert panel._primary_btn.text() == OPEN_SAMPLE_ACTION
