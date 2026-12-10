"""
tests/test_ui_l39_statusbar_long_message_elides.py
==================================================
L39 l39_376 (#4383 UXC LOW, #4374 26 px clipping LOW): a long status
message is cut on the right with an ellipsis and its full text goes in
the tooltip, instead of widening the status bar past the window.

``KenformaStatusBar._msg_label`` was a no-wrap QLabel whose minimum
size hint is its full text width. A Scale refusal sentence plus its
hint (132 characters, 1689 px at 26 px / DPI 144) grew the bar past a
1400 px window, so the tail was cut mid-word with no ellipsis and the
DOF / time / badge permanents went off the right edge.

Design (Lead 2 ruling 2026-11-25 09:52 CT): elide on the right, put
the full text in a tooltip; when the message links a feature, keep the
click-to-jump tooltip and add the full message under it. ``text()``
stays the full message for every reader. Real window, application QSS,
official typography 13 px / 14 pt / 26 px, at 1400 and 900 px wide;
run the file once per DPI cell (96 / 120 / 144), serially. Offscreen
metric pins, no grab, no OCC.

Mutant table:

=====  =========================================  ======================
id     mutant                                     pin
=====  =========================================  ======================
E1     plain QLabel (main)                        every long-message test
E2     no minimumSizeHint override                bar / permanents fit
E3     no full-text tooltip when elided           tooltip tests
E4     link tip replaced, not joined              link tooltip test
E5     tooltip kept after the text fits again     live walk / short
E6     auto tip clobbers another owner's tip      foreign tip test
E7     paint in contentsRect (no QLabel indent)   draw-rect left pin
E8     no changeEvent _refresh_tip                FontChange / StyleChange pin
E9     no resizeEvent _refresh_tip                resize-only tooltip pin
=====  =========================================  ======================
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtCore import QEvent  # noqa: E402
from PyQt6.QtGui import QFont, QPalette, QResizeEvent  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

SPECS = ('13px', '14pt', '26px')
WIDTHS = (1400, 900)
ELLIPSIS = '\u2026'
#: The #4383 UXC 'abc' Scale refusal, the longest live status line.
LONG = ('Scale string \'abc\' must be in the form "numerator:denominator" '
        'or a numeric value. Type a ratio like 1:2 or a multiplier like 0.5.')
#: Long enough to elide in every cell, even 13 px at 1400 px.
VERY_LONG = ' '.join([LONG] * 3)


@pytest.fixture(scope='module')
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp):
    from kenforma.ui.mainwindow import KenformaMainWindow
    from kenforma.ui.theme import current_theme, set_current_theme
    from ._ui_window import dispose_window
    theme = current_theme()
    saved = (qapp.styleSheet(), QPalette(qapp.palette()), QFont(qapp.font()))
    win = KenformaMainWindow()
    win.resize(1400, 900)
    win.show()
    qapp.processEvents()
    try:
        yield win
    finally:
        dispose_window(win)
        set_current_theme(theme, settings=None)
        qapp.setStyleSheet(saved[0])
        qapp.setPalette(saved[1])
        qapp.setFont(saved[2])
        qapp.processEvents()


def _chrome(qapp, font_spec):
    from kenforma.ui.app import application_stylesheet
    from kenforma.ui.theme import PALETTE_A, set_current_theme
    set_current_theme(PALETTE_A, settings=None)
    sheet = application_stylesheet(PALETTE_A)
    assert 'font-size: 13px;' in sheet
    font = QFont(qapp.font().family())
    if font_spec.endswith('px'):
        font.setPixelSize(int(font_spec[:-2]))
    else:
        font.setPointSize(int(font_spec[:-2]))
    qapp.setFont(font)
    qapp.setStyleSheet(sheet.replace('font-size: 13px;',
                                     f'font-size: {font_spec};'))
    qapp.processEvents()


def _settle(qapp):
    for _ in range(3):
        qapp.processEvents()


def _show(window, qapp, spec, width, text, *, error=True):
    _chrome(qapp, spec)
    window.resize(width, 900)
    _settle(qapp)
    bar = window._statusbar
    bar.show_message(text, error=error)
    _settle(qapp)
    return bar, bar._msg_label


def _fits_whole(label):
    full = str(label.text())
    return label.fontMetrics().horizontalAdvance(full) <= \
        label.text_draw_rect().width()


def _qlabel_indent(label):
    """QLabel's automatic indent: indent(), else half an 'x' if framed."""
    indent = int(label.indent())
    if indent >= 0:
        return indent
    if label.frameWidth() == 0:
        return 0
    return label.fontMetrics().horizontalAdvance('x') // 2


@pytest.mark.parametrize('width', WIDTHS)
@pytest.mark.parametrize('spec', SPECS)
def test_long_message_keeps_bar_and_permanents_on_screen(
        window, qapp, spec, width):
    bar, label = _show(window, qapp, spec, width, VERY_LONG)
    assert bar.minimumSizeHint().width() <= window.width(), (spec, width)
    assert bar.geometry().right() < window.width(), (spec, width)
    for perm in (bar._dof_label, bar._time_label, bar._badge_label):
        if not perm.isVisible() or not perm.text():
            continue
        assert perm.geometry().right() < bar.width(), (spec, width)
    assert label.geometry().right() < bar.width(), (spec, width)


@pytest.mark.parametrize('width', WIDTHS)
@pytest.mark.parametrize('spec', SPECS)
def test_long_message_elides_right_with_full_tooltip(
        window, qapp, spec, width):
    _bar, label = _show(window, qapp, spec, width, VERY_LONG)
    full = f'\u2717 {VERY_LONG}'
    assert label.text() == full
    shown = label.displayed_text()
    assert shown.endswith(ELLIPSIS), (spec, width, shown)
    assert full.startswith(shown[:-1])
    assert label.fontMetrics().horizontalAdvance(shown) <= \
        label.text_draw_rect().width()
    assert label.toolTip() == full


@pytest.mark.parametrize('spec', SPECS)
def test_short_message_draws_whole_and_has_no_tooltip(window, qapp, spec):
    _bar, label = _show(window, qapp, spec, 1400, VERY_LONG)
    assert label.toolTip()
    window._statusbar.show_message('OK')
    _settle(qapp)
    assert label.displayed_text() == 'OK'
    assert label.toolTip() == ''


@pytest.mark.parametrize('spec', SPECS)
def test_link_message_keeps_jump_tip_and_adds_full_text(window, qapp, spec):
    from kenforma.ui.statusbar import LINK_TIP
    bar, label = _show(window, qapp, spec, 900, VERY_LONG, error=False)
    bar.set_message_clickable(True)
    _settle(qapp)
    assert label.toolTip() == f'{LINK_TIP}\n{VERY_LONG}'
    bar.show_message('Pad1 needs a sketch.')
    bar.set_message_clickable(True)
    _settle(qapp)
    assert label.toolTip() == LINK_TIP
    bar.set_message_clickable(False)
    _settle(qapp)
    assert label.toolTip() == ''


def test_live_font_walk_elides_and_restores(window, qapp):
    """13 -> 26 -> 13 px at 1400: the 'abc' line cuts at 26 px only."""
    bar, label = _show(window, qapp, '13px', 1400, LONG)
    full = f'\u2717 {LONG}'
    walk = []
    for spec in ('13px', '26px', '13px'):
        _chrome(qapp, spec)
        _settle(qapp)
        assert bar.geometry().right() < window.width(), spec
        elided = not _fits_whole(label)
        assert label.is_elided() == elided, spec
        assert label.toolTip() == (full if elided else ''), spec
        if not elided:
            assert label.displayed_text() == full, spec
        walk.append(elided)
    assert walk[0] == walk[2]


def test_foreign_tooltip_is_left_alone(window, qapp):
    """Another owner's tip (library rebuild notice) survives a resize."""
    _bar, label = _show(window, qapp, '26px', 1400, VERY_LONG)
    label.setToolTip('Library tip')
    window.resize(900, 900)
    _settle(qapp)
    window.resize(1400, 900)
    _settle(qapp)
    assert label.toolTip() == 'Library tip'


@pytest.mark.parametrize('spec', ('13px', '26px'))
def test_elided_draw_rect_left_matches_qlabel_indent(window, qapp, spec):
    """First-ink x of an elided line equals a whole line (QLabel indent).

    Round-1 MEDIUM: paintEvent drew in contentsRect() and skipped the
    automatic indent (half an 'x' when indent() is -1 and frameWidth
    > 0), so an elided line sat 4–11 px left of a whole line. Pin at
    13 px / DPI 96 and 26 px / DPI 144: the draw-rect left matches
    what QLabel uses, and it is the same for an elided line and a
    short whole line.
    """
    bar, label = _show(window, qapp, spec, 1400, VERY_LONG)
    assert label.is_elided(), spec
    assert int(label.indent()) == -1, spec
    assert label.frameWidth() > 0, spec
    extra = _qlabel_indent(label)
    assert extra > 0, spec
    elided_left = label.text_draw_rect().left()
    assert elided_left == label.contentsRect().left() + extra, spec
    assert elided_left > label.contentsRect().left(), spec
    bar.show_message('OK')
    _settle(qapp)
    assert not label.is_elided(), spec
    whole_left = label.text_draw_rect().left()
    assert whole_left == label.contentsRect().left() + extra, spec
    assert whole_left == elided_left, spec


def test_change_event_refresh_restores_tooltip(window, qapp):
    """Removing changeEvent's _refresh_tip alone fails this pin."""
    _bar, label = _show(window, qapp, '26px', 1400, VERY_LONG)
    full = str(label.text())
    assert label.is_elided()
    assert label.toolTip() == full
    label.setToolTip('')
    label.changeEvent(QEvent(QEvent.Type.FontChange))
    assert label.toolTip() == full
    label.setToolTip('')
    label.changeEvent(QEvent(QEvent.Type.StyleChange))
    assert label.toolTip() == full


def test_resize_event_refresh_restores_tooltip(window, qapp):
    """Removing resizeEvent's _refresh_tip alone fails this pin."""
    _bar, label = _show(window, qapp, '26px', 1400, VERY_LONG)
    full = str(label.text())
    assert label.is_elided()
    assert label.toolTip() == full
    label.setToolTip('')
    label.resizeEvent(QResizeEvent(label.size(), label.size()))
    assert label.toolTip() == full
