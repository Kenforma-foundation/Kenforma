"""
tests/test_ui_l39_suggest_dims_chrome_font.py
=============================================
The Suggest dimensions dock's text follows the chrome font.

Every sheet in ``SuggestDimensionsPanel`` pinned its text at 10 / 11 px
(header, both buttons, the Re-run checkbox, the suggestion list, the
snippet view and the row menu), so at 12 pt / 14 pt / 26 px chrome the
dock stayed the smallest text in the window. Each size now scales with
the chrome (``max(base, round(chrome * base / 13))``, the l39_84 rule),
re-scales on a live font change, and the shipped 13 px is unchanged.
Offscreen.

=====  ==============================================  ===========================
id     mutant (suggest_dimensions_panel.py)            killed by
=====  ==============================================  ===========================
S1     sheets set unscaled (= main)                    ``test_dock_text_*``
S2     no re-scale on a font change                    ``test_a_live_font_change_*``
S3     floor instead of round                          ``test_dock_text_*[12pt]``
S4     row menu unscaled                               ``test_the_row_menu_*``
S5     scale may shrink below the 13 px size           ``test_dock_text_*[10px]``
W1     action rows never stack (round 1, UXC M1)       ``test_the_action_rows_*``
W2     rows stack even when they fit                   ``test_the_shipped_row_*``
W3     sheets scaled before the QSS font resolves      ``test_the_action_rows_*``
W4     no re-flow on resize                            ``test_the_action_rows_*``
=====  ==============================================  ===========================

Round 1 (UXC M1): the dock opens at its 320 px minimum, so in the shipped
QSS at 12 pt / 14 pt / 26 px "Suggest dimensions" and "Re-run after
insert" were cropped side by side. A row now stacks its buttons only
when they do not fit; labels and the default width are unchanged, and
the shipped 13 px row stays side by side.
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtGui import QFont                              # noqa: E402
from PyQt6.QtWidgets import QApplication, QListWidgetItem, QMenu  # noqa: E402

from kenforma.ui.suggest_dimensions_panel import SuggestDimensionsPanel  # noqa: E402

CHROME = {'10px': 10, '13px': 13, '12pt': 16, '14pt': 19, '26px': 26}
#: widget attribute -> its size at the shipped 13 px chrome.
BASE = {'_header': 10, '_run_btn': 11, '_copy_btn': 11, '_insert_btn': 11,
        '_rerun_cb': 11, '_list': 11, '_text': 11}


def _px(chrome: int, base: int) -> int:
    return max(base, round(chrome * base / 13))


@pytest.fixture(scope='module')
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def chrome(request, qapp):
    before = QFont(qapp.font())
    before_sheet = qapp.styleSheet()
    qapp.setStyleSheet('')
    f = QFont(before)
    f.setPixelSize(CHROME[request.param])
    qapp.setFont(f)
    yield CHROME[request.param]
    qapp.setFont(before)
    qapp.setStyleSheet(before_sheet)


@pytest.fixture
def panel(qapp, chrome):
    p = SuggestDimensionsPanel()
    p.resize(360, 600)
    p.show()
    qapp.processEvents()
    yield p
    p.close()
    p.deleteLater()
    qapp.processEvents()


def _sizes(panel):
    return {name: getattr(panel, name).fontInfo().pixelSize() for name in BASE}


@pytest.mark.parametrize('chrome', list(CHROME), indirect=True)
def test_dock_text_follows_the_chrome(panel, chrome):
    assert _sizes(panel) == {n: _px(chrome, b) for n, b in BASE.items()}


@pytest.mark.parametrize('chrome', ['13px'], indirect=True)
def test_the_shipped_dock_is_unchanged(panel, chrome):
    assert _sizes(panel) == BASE


@pytest.mark.parametrize('chrome', ['13px'], indirect=True)
def test_a_live_font_change_rescales_the_open_dock(panel, qapp, chrome):
    f = QFont(qapp.font())
    f.setPixelSize(19)
    qapp.setFont(f)
    qapp.processEvents()
    assert _sizes(panel) == {n: _px(19, b) for n, b in BASE.items()}


@pytest.mark.parametrize('chrome', ['14pt'], indirect=True)
def test_the_row_menu_follows_the_chrome(panel, qapp, chrome, monkeypatch):
    seen = {}

    def fake_exec(menu, *args, **kwargs):
        menu.ensurePolished()
        seen['px'] = menu.fontInfo().pixelSize()
        return None

    monkeypatch.setattr(QMenu, 'exec', fake_exec)
    panel._list.addItem(QListWidgetItem('Dimension A'))
    qapp.processEvents()
    pos = panel._list.visualItemRect(panel._list.item(0)).center()
    panel._on_context_menu(pos)
    assert seen['px'] == _px(19, 11)


# ── Round 1: the action rows fit at the 320 px default-open width ──────────

#: Shipped QSS ``font-size`` token per chrome size (UXC M1 sizes).
QSS_SIZE = {'13px': '13px', '12pt': '12pt', '14pt': '14pt', '26px': '26px'}
#: QPushButton sheet padding, left + right (``padding: 4px 10px``).
BUTTON_PAD = 20


@pytest.fixture
def shipped(request, qapp):
    """Shipped application QSS with its font-size token replaced."""
    from kenforma.ui.app import application_stylesheet
    from kenforma.ui.theme import PALETTE_A, current_theme, set_current_theme
    before = (qapp.styleSheet(), current_theme())
    qapp.setStyleSheet('')
    set_current_theme(PALETTE_A, settings=None)
    qapp.setStyleSheet(application_stylesheet(PALETTE_A).replace(
        'font-size: 13px;', f'font-size: {QSS_SIZE[request.param]};', 1))
    qapp.processEvents()
    yield request.param
    set_current_theme(before[1], settings=None)
    qapp.setStyleSheet(before[0])
    qapp.processEvents()


@pytest.fixture
def dock320(qapp, shipped):
    p = SuggestDimensionsPanel()
    p.resize(320, 600)
    p.show()
    qapp.processEvents()
    assert p.width() == 320
    yield p
    p.close()
    p.deleteLater()
    qapp.processEvents()


def _padding(widget) -> int:
    from PyQt6.QtWidgets import QCheckBox, QStyle
    if isinstance(widget, QCheckBox):
        style = widget.style()
        return (style.pixelMetric(QStyle.PixelMetric.PM_IndicatorWidth,
                                  None, widget)
                + style.pixelMetric(
                    QStyle.PixelMetric.PM_CheckBoxLabelSpacing, None, widget))
    return BUTTON_PAD


def _row_widgets(panel):
    return [panel._run_btn, panel._rerun_cb, panel._copy_btn,
            panel._insert_btn]


@pytest.mark.parametrize('shipped', ['12pt', '14pt', '26px'], indirect=True)
def test_the_action_rows_fit_the_default_open_dock(dock320, shipped):
    for w in _row_widgets(dock320):
        text = w.text()
        need = w.fontMetrics().horizontalAdvance(text) + _padding(w)
        assert need <= w.rect().width(), (shipped, text, need, w.width())
        assert w.fontMetrics().height() <= w.rect().height(), (shipped, text)
        assert w.parentWidget().contentsRect().contains(w.geometry()), (
            shipped, text, w.geometry())
        assert dock320.contentsRect().contains(
            w.parentWidget().geometry()), (shipped, text)
    # Labels unchanged.
    assert [w.text() for w in _row_widgets(dock320)] == [
        'Suggest dimensions', 'Re-run after insert', 'Copy all', 'Insert all']


@pytest.mark.parametrize('shipped', ['13px'], indirect=True)
def test_the_shipped_row_stays_side_by_side(dock320, shipped):
    run, rerun, copy, insert = _row_widgets(dock320)
    assert rerun.x() > run.geometry().right()
    assert insert.x() > copy.geometry().right()
