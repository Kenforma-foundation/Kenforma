"""ClearDialogBase._scroll_body keeps the focused field (l39_398).

A live font change can reach _scroll_body from a nested resizeEvent
(resizeEvent -> _relayout_for_font -> _fit_note -> _scroll_body) before
changeEvent has stashed the focus hold. Reparenting the fields into the
scroll area then dropped focus to None (~1 in 10 runs of
test_live_13_26_13_keeps_boss_at_u_focus at 26 px / DPI 144). These pins
drive that path directly, with no changeEvent, so they fail every time
on main and pass with the hold inside _scroll_body.
"""
from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_editor_qt  # noqa: E402

require_editor_qt()

from PyQt6.QtWidgets import QApplication  # noqa: E402
from PyQt6.QtGui import QResizeEvent  # noqa: E402

from . import test_ui_l39_mounting_boss as MB  # noqa: E402
from . import test_ui_l39_replace_face_standing_pins as RF  # noqa: E402
from .test_ui_l39_replace_face_standing_pins import (  # noqa: E402,F401
    no_occ_walk, qapp, window,
)


def _settle(qapp, n: int = 8):
    from PyQt6.QtTest import QTest
    for _ in range(n):
        QTest.qWait(30)


def _nested_resize_scrolls(d, qapp, monkeypatch):
    """Force resizeEvent -> _fit_note -> _scroll_body outside changeEvent."""
    assert getattr(d, '_body_scroll', None) is None
    assert getattr(d, '_held_across_font', None) is None
    # The app sheet already says 26 px but the dialog's changeEvent has
    # not run yet: the window in which the flake lost focus.
    monkeypatch.setattr(d, '_font_is_above_13px', lambda font=None: True)
    monkeypatch.setattr(d, '_app_font_is_above_13px', lambda: True)
    monkeypatch.setattr(d, '_available_client_size', lambda: (533, 200))
    QApplication.sendEvent(d, QResizeEvent(d.size(), d.size()))
    _settle(qapp)
    assert getattr(d, '_body_scroll', None) is not None, 'path not reached'


@pytest.mark.parametrize('field_name, text, selected, cursor', [
    ('_at_u', '0.25', '0.', 2),
    ('_od', '12.5', '12', 2),
    ('_name', 'Boss1', 'Bo', 2),
])
def test_nested_resize_scroll_keeps_field_focus(
        window, qapp, no_occ_walk, monkeypatch,
        field_name, text, selected, cursor):
    RF._chrome(qapp, '13px')
    d = MB._open_dialog(window, qapp)
    try:
        field = getattr(d, field_name)
        d.activateWindow()
        field.setFocus()
        field.setText(text)
        field.setSelection(0, len(selected))
        _settle(qapp)
        assert d.focusWidget() is field
        _nested_resize_scrolls(d, qapp, monkeypatch)
        assert d.focusWidget() is field, (field_name, d.focusWidget())
        assert field.selectedText() == selected, field_name
        assert field.cursorPosition() == cursor, field_name
    finally:
        monkeypatch.undo()
        RF._teardown(d)
        RF._chrome(qapp, '13px')

