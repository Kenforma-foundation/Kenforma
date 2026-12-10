"""l39_112: the Assembly tree context menu's rows follow the chrome font.

UXC #4105 follow-up. The menu stylesheet hard-coded ``font-size: 11px``,
so official 12 pt / 14 pt typography left the rows at 11 px. The size now
follows the view's chrome, ``max(11, round(chrome * 11 / 13))``: 11 px at
the shipped 13 px chrome (unchanged), 14 / 16 / 22 px at 16 / 19 / 26 px.

Drives the real ``AssemblyView._on_context_menu`` with ``QMenu.exec``
patched, and reads the polished menu's ``fontInfo()``. Offscreen.

=====  ==============================================  =========================
id     mutant (kenforma/ui/assembly_view.py)           killed by
=====  ==============================================  =========================
C1     literal ``font-size: 11px`` (= main)            ``test_rows_follow_*``
C2     ``px = chrome`` (no 11/13 scale)                every test
C3     no ``max`` floor, base 10                       every test
=====  ==============================================  =========================
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt('PyQt6.QtWidgets')


@pytest.fixture
def qapp():
    from PyQt6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def _menu_px(monkeypatch, chrome_px):
    from PyQt6.QtCore import QPoint
    from PyQt6.QtWidgets import QMenu
    from kenforma.ui.assembly_view import AssemblyView

    view = AssemblyView()
    font = view.font()
    font.setPixelSize(chrome_px)
    view.setFont(font)
    monkeypatch.setattr(view, 'instance_at', lambda pos: None)
    seen = {}

    def fake_exec(menu, *args, **kwargs):
        menu.ensurePolished()
        seen['px'] = menu.fontInfo().pixelSize()
        seen['rows'] = [a.text() for a in menu.actions()
                        if not a.isSeparator()]
        return None

    monkeypatch.setattr(QMenu, 'exec', fake_exec)
    try:
        assert view.fontInfo().pixelSize() == chrome_px
        view._on_context_menu(QPoint(1, 1))
    finally:
        view.deleteLater()
    assert seen.get('rows'), 'empty-space menu did not open'
    return seen['px']


def test_rows_stay_11px_at_the_shipped_13px_chrome(qapp, monkeypatch):
    assert _menu_px(monkeypatch, 13) == 11


@pytest.mark.parametrize('chrome, expected', [(16, 14), (19, 16), (26, 22)],
                         ids=['12pt', '14pt', '26px'])
def test_rows_follow_a_larger_chrome(qapp, monkeypatch, chrome, expected):
    assert _menu_px(monkeypatch, chrome) == expected
