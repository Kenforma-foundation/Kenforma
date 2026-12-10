"""
tests/test_ui_l36_drawing_check_focus_row.py
============================================
Drawing Check findings list: the focus stroke does not shift row text,
plus two #3864 survivors (empty-state Tab stop, ``_chrome_paint``
fallback). Offscreen, no grab.

#3864 UI LOW: ``::item:focus`` adds a 3 px ``border-left`` on top of
the 10 px left padding, so the focused row's text moved 3 px right
when the stroke appeared. The text rect is read from the live style
(``SE_ItemViewItemText``), not from a pixel grab.

Behaviour mutant table:

=====  ==========================================================  ===============================================
id     mutant                                                      pin
=====  ==========================================================  ===============================================
F1     drop ``padding-left: 7px`` from ``::item:focus``            ``test_focus_stroke_does_not_shift_row_text``
M17    empty-state label ``StrongFocus``                           ``test_empty_state_label_is_not_a_tab_stop``
M19    ``_chrome_paint`` re-raises instead of the fallback table   ``test_chrome_paint_falls_back_when_theme_fails``
=====  ==========================================================  ===============================================
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QApplication, QStyle, QStyleOptionViewItem,
)

from kenforma.ui import drawing_check_panel as dcp  # noqa: E402
from kenforma.ui.drawing_check_panel import (  # noqa: E402
    CheckRow, DrawingCheckPanel,
)

from ._ui_window import _flush_deferred_delete  # noqa: E402

# Independent literals, not read from the module.
_ROW_TEXT_LEFT_PX = 10
_FALLBACK = {
    'window': '#11111b',
    'surface': '#1e1e2e',
    'button_bg': '#181825',
    'control_border': '#313244',
    'line': '#313244',
    'focus_border': '#cdd6f4',
}


@pytest.fixture
def panel():
    app = QApplication.instance() or QApplication([])
    widget = DrawingCheckPanel()
    widget.resize(400, 320)
    widget.show()
    app.processEvents()
    try:
        yield widget
    finally:
        widget.close()
        widget.deleteLater()
        _flush_deferred_delete()


def _text_left(lw, row, *, focus, selected):
    opt = QStyleOptionViewItem()
    lw.initViewItemOption(opt)
    index = lw.model().index(row, 0)
    opt.rect = lw.visualRect(index)
    opt.index = index
    opt.text = lw.item(row).text()
    opt.features |= QStyleOptionViewItem.ViewItemFeature.HasDisplay
    if focus:
        opt.state |= QStyle.StateFlag.State_HasFocus
    else:
        opt.state &= ~QStyle.StateFlag.State_HasFocus
    if selected:
        opt.state |= QStyle.StateFlag.State_Selected
    else:
        opt.state &= ~QStyle.StateFlag.State_Selected
    rect = lw.style().subElementRect(
        QStyle.SubElement.SE_ItemViewItemText, opt, lw)
    return rect.left() - opt.rect.left()


def test_focus_stroke_does_not_shift_row_text(panel):
    panel.set_rows([CheckRow(f'Finding {i}', f'item {i}') for i in range(3)])
    QApplication.processEvents()
    lw = panel._list
    assert lw.count() == 3
    lefts = {
        (focus, selected): _text_left(lw, 1, focus=focus, selected=selected)
        for focus in (False, True) for selected in (False, True)
    }
    assert lefts == {
        (False, False): _ROW_TEXT_LEFT_PX,
        (False, True): _ROW_TEXT_LEFT_PX,
        (True, False): _ROW_TEXT_LEFT_PX,
        (True, True): _ROW_TEXT_LEFT_PX,
    }


def test_empty_state_label_is_not_a_tab_stop(panel):
    panel.set_rows([])
    QApplication.processEvents()
    assert panel._empty.focusPolicy() == Qt.FocusPolicy.NoFocus
    chain = []
    widget = panel._recheck
    for _ in range(8):
        chain.append(widget)
        widget = widget.nextInFocusChain()
        if widget is panel._recheck:
            break
    tab_stops = [
        w for w in chain
        if w.focusPolicy() & Qt.FocusPolicy.TabFocus and w.isEnabled()
        and panel.isAncestorOf(w)
    ]
    assert panel._empty not in tab_stops


def test_chrome_paint_falls_back_when_theme_fails(monkeypatch):
    import kenforma.ui.theme as theme

    def _boom(*_args, **_kwargs):
        raise RuntimeError('theme unavailable')

    monkeypatch.setattr(theme, 'chrome_tokens', _boom)
    paint = dcp._chrome_paint()
    assert {key: paint[key] for key in _FALLBACK} == _FALLBACK
    assert paint['text'] == paint['empty']
    sheet = dcp._panel_stylesheet(paint)
    assert 'border: 2px solid #313244' in sheet
