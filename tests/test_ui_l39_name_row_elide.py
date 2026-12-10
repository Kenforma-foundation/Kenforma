"""
tests/test_ui_l39_name_row_elide.py
===================================
A long sketch name no longer widens the Rib dialog.

The read-only name row was a plain QLabel: a 120-character name with
no spaces set the label's minimum width, so at 14 pt the dialog opened
about 1500 px wide and OK / Cancel could fall off a 1280 px screen.
``kenforma.ui.elided_name.fit_name_label`` keeps the row on one line at
the width the layout gives it, cut in the middle, with the full name in
a plain-text tooltip. Short names are unchanged. SITES is the list of
free name rows: Rib (#4085), and Extrude and the two Wrap rows (L39 #79,
after #4067 / #4068 made them plain text).

Offscreen, no grab, no display marker.

=====  ================================================  ==========================================
id     mutant                                            pin
=====  ================================================  ==========================================
N1     no fit at the Rib site (main)                     ``test_long_name_keeps_the_dialog_narrow``
N2     size policy left Preferred                        ``test_long_name_keeps_the_dialog_narrow``
N3     right elision instead of middle                   ``test_long_name_is_cut_in_the_middle``
N4     tooltip not the full name                         ``test_cut_name_tooltip_is_the_full_name``
N5     tooltip not escaped                               ``test_cut_name_tooltip_is_the_full_name``
N6     no re-fit on resize                               ``test_widening_shows_the_full_name``
N7     no re-fit on font change (height held)            ``test_font_change_recuts``
N8     cut while hidden (width 100 px)                   ``test_hidden_dialog_keeps_the_full_text``
N9     short name tooltip replaced                       ``test_short_name_is_unchanged``
=====  ================================================  ==========================================
"""

from __future__ import annotations

import html
import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

pytest.importorskip('PyQt6.QtWidgets')
from PyQt6.QtGui import QFont, QFontDatabase                  # noqa: E402
from PyQt6.QtWidgets import QApplication                      # noqa: E402

LONG = 'VeryLongSketchName_' + 'x' * 96 + '_tail'
HOSTILE = 'Pad<A>&B_' + 'y' * 100 + '_end'
SHORT = 'Sk<b>&1'
SCREEN = 1280


def _rib(name):
    from kenforma.ui.rib_dialog import _SKETCH_PROMPT, RibDialog
    d = RibDialog(sketch_name=name, thickness=2.0)
    return d, d._sketch, _SKETCH_PROMPT


def _extrude(name):
    from kenforma.ui.extrude_dialog import ExtrudeDialog
    d = ExtrudeDialog(sketch_name=name, depth=5.0)
    return d, d._sketch, ''


def _wrap_sketch(name):
    from kenforma.ui.wrap_dialog import _SKETCH_PROMPT, WrapDialog
    d = WrapDialog(sketch_name=name, face='Face1', depth=1.0)
    return d, d._sketch, _SKETCH_PROMPT


def _wrap_face(name):
    from kenforma.ui.wrap_dialog import WrapDialog
    d = WrapDialog(sketch_name='Sketch1', face=name, depth=1.0)
    return d, d._face, ''


SITES = [
    pytest.param(_rib, id='rib-sketch'),
    pytest.param(_extrude, id='extrude-sketch'),
    pytest.param(_wrap_sketch, id='wrap-sketch'),
    pytest.param(_wrap_face, id='wrap-face'),
]


@pytest.fixture(scope='module')
def qapp():
    app = QApplication.instance() or QApplication([])
    before = QFont(app.font())
    mono = [f for f in QFontDatabase.families() if 'JetBrains' in f]
    font = QFont(mono[0]) if mono else QFont(before)
    font.setPointSize(14)
    app.setFont(font)
    yield app
    app.setFont(before)


@pytest.fixture
def opened(qapp):
    made = []

    def _open(factory, name, show=True):
        dialog, label, tip = factory(name)
        made.append(dialog)
        if show:
            dialog.show()
            QApplication.processEvents()
        return dialog, label, tip

    yield _open
    for dialog in made:
        dialog.close()
        dialog.deleteLater()
    QApplication.processEvents()


def _fits(label):
    return (label.fontMetrics().horizontalAdvance(label.text())
            <= label.contentsRect().width())


@pytest.mark.parametrize('factory', SITES)
def test_long_name_keeps_the_dialog_narrow(opened, factory):
    short, _l, _t = opened(factory, 'Sketch1')
    long_, label, _t = opened(factory, LONG)
    assert long_.width() <= SCREEN
    assert long_.minimumSizeHint().width() <= SCREEN
    assert long_.width() <= short.width() + 8
    assert _fits(label)


@pytest.mark.parametrize('factory', SITES)
def test_long_name_is_cut_in_the_middle(opened, factory):
    _d, label, _t = opened(factory, LONG)
    shown = label.text()
    assert shown != LONG and '…' in shown
    head, tail = shown.split('…')
    assert head and LONG.startswith(head)
    assert tail and LONG.endswith(tail)


@pytest.mark.parametrize('factory', SITES)
def test_cut_name_tooltip_is_the_full_name(opened, factory):
    _d, label, _t = opened(factory, HOSTILE)
    tip = label.toolTip()
    assert label.text() != HOSTILE
    assert '<A>' not in tip
    assert tip.startswith('<qt>') and tip.endswith('</qt>')
    assert html.unescape(tip[len('<qt>'):-len('</qt>')]) == HOSTILE


@pytest.mark.parametrize('factory', SITES)
def test_short_name_is_unchanged(opened, factory):
    _d, label, tip = opened(factory, SHORT)
    assert label.text() == SHORT
    assert label.toolTip() == tip


@pytest.mark.parametrize('factory', SITES)
def test_widening_shows_the_full_name(opened, factory):
    dialog, label, tip = opened(factory, LONG)
    dialog.resize(2400, dialog.height())
    QApplication.processEvents()
    assert label.text() == LONG
    assert label.toolTip() == tip
    dialog.resize(400, dialog.height())
    QApplication.processEvents()
    assert label.text() != LONG and _fits(label)


@pytest.mark.parametrize('factory', SITES)
def test_font_change_recuts(opened, factory):
    _d, label, _t = opened(factory, LONG)
    label.setFixedHeight(label.height())   # only FontChange can re-cut
    before = label.text()
    big = QFont(label.font())
    big.setPointSize(big.pointSize() + 6)
    label.setFont(big)
    QApplication.processEvents()
    assert label.text() != before
    assert _fits(label)


@pytest.mark.parametrize('factory', SITES)
def test_hidden_dialog_keeps_the_full_text(opened, factory):
    _d, label, _t = opened(factory, LONG, show=False)
    assert label.text() == LONG
