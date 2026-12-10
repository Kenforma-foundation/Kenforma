"""l39_297 (B2): long hover tips stay inside the screen at the right edge.

On main 018447c0 a tip shown flush with the screen's right edge painted
past it: the #4304 Suggest dimensions header tip ended at 801/802 on an
800 px screen (QA2 FU-2, 1-2 px) and the #4305 Parabola / Conic Unlink
tip at dx_right -2 (UXC FU-1). Qt places a tip by its client width while
the tip window carries frame margins (2 px a side under the offscreen
platform, probed; other platforms are unverified). The fix is one shared
show-time clamp in ``kenforma/ui/_tip_fit.py`` that moves the shown tip
window so its whole frame is inside the available area, installed on the
header and on every Unlink button. The header and Unlink packers are one
copy there too (``_break_wide_token`` keeps a final '.ext' whole).

Each pin sends a real ToolTip event at the x where Qt puts the tip's
client right edge on avail.right(), then reads the tip window's
frameGeometry. Every pin fails on 018447c0 (frame right = avail.right()+2).

Mutants this file kills:
C1  clamp is a no-op                       every edge pin
C2  clamp measures geometry(), not frame   every edge pin (801 > 799)
C3  header filter not installed            header edge pins
C4  Unlink filter not installed            conic / parabola edge pins
C5  clamp over-shifts (right < avail)      exact right == avail.right()
D1  conic keeps its own packer copy        identity pins

#4312 FU bundle (UXC FU-1, UI / QA2 C4 C5): the edge pins below push the
header tip past each edge of the real screen's avail and of a forced
inset avail (QRect(100, 60, 600, 500) at 800 x 800), which Qt's own placement (by the
real screen) does not clamp to, so each branch of the clamp is needed.
C2x bottom branch dropped (QA2's C5)      inset bottom / bottom_right pins
C2y right branch dropped                   inset right / bottom_right pins
C4' left floor dropped (QA2's C4)          inset left pin
C6  top floor dropped                      inset top pin
G1  screen.geometry() for availableGeometry()  inset pins
"""
from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip('PyQt6')

from PyQt6.QtCore import QEvent, QPoint, QRect  # noqa: E402
from PyQt6.QtGui import QHelpEvent, QScreen  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication, QToolTip  # noqa: E402

import kenforma.ui._tip_fit as tip_fit  # noqa: E402
import kenforma.ui.product_conic_dialog as pcd  # noqa: E402
import kenforma.ui.suggest_dimensions_panel as sdp  # noqa: E402
from tests.test_ui_l39_conic import (  # noqa: E402,F401
    _chrome, _open, _pick, _settle, _sketch, _teardown, qapp, window,
)
from tests.test_ui_l39_suggest_dims_plain import (  # noqa: E402,F401
    _official_chrome, _one_suggestion, panel,
)

SPECS = ('13px', '26px')
HEADER_NAMES = ('N' * 30 + '.kendraw', 'bracket_left_mounting_plate_rev_c.kendraw')


def _tiplabel():
    for widget in QApplication.topLevelWidgets():
        if widget.metaObject().className() == 'QTipLabel' and widget.isVisible():
            return widget
    return None


def _hide(qapp):
    QToolTip.hideText()
    _settle(qapp, 4)
    QTest.qWait(600)


def _edge_frame(widget, qapp):
    """(frame, avail) of ``widget``'s tip shown by a real ToolTip event
    whose client right edge Qt places on ``avail.right()``."""
    QToolTip.showText(widget.mapToGlobal(widget.rect().center()),
                      widget.toolTip(), widget)
    _settle(qapp, 12)
    tip = _tiplabel()
    assert tip is not None
    width = tip.width()
    _hide(qapp)
    avail = (widget.screen() or qapp.primaryScreen()).availableGeometry()
    # Qt shows the tip at pos + (2, 16) and keeps it when the client fits.
    glob = QPoint(avail.right() + 1 - width - 2, avail.top() + 40)
    QApplication.sendEvent(
        widget, QHelpEvent(QEvent.Type.ToolTip, widget.mapFromGlobal(glob),
                           glob))
    _settle(qapp, 12)
    tip = _tiplabel()
    assert tip is not None and tip.isVisible()
    assert tip.width() == width, (tip.width(), width)
    frame = tip.frameGeometry()
    _hide(qapp)
    return frame, avail


# Qt shows a tip at pos + (2, 16) (client origin; the offscreen frame
# adds 2 px a side). Each glob puts the client edge on, and so the frame
# 2 px past, the named edge(s) of avail.
_EDGES = ('right', 'bottom', 'bottom_right', 'left', 'top')


def _inset(qapp):
    """An avail inside the real screen: (100, 60, 600, 500) at 800 x 800.

    Scaled from the real geometry, so at DPI 120 / 144 (a 640 / 533
    logical screen) Qt's own placement by the real screen never reaches
    it and only the clamp can land the frame on its edges.
    """
    g = qapp.primaryScreen().geometry()
    return QRect(g.x() + g.width() // 8, g.y() + g.height() * 3 // 40,
                 g.width() * 3 // 4, g.height() * 5 // 8)


def _edge_glob(edge, avail, width, height):
    x = avail.left() + 40
    y = avail.top() + 40
    # Qt puts the tip client at pos + (2, 16); push 6 px past the edge
    # so the overshoot survives DPI 144 rounding of that offset.
    if edge in ('right', 'bottom_right'):
        x = avail.right() + 1 - width - 2 + 6
    if edge == 'left':
        x = avail.left() - 2 - 3
    if edge in ('bottom', 'bottom_right'):
        y = avail.bottom() + 1 - height - 16 + 6
    if edge == 'top':
        y = avail.top() - 16 - 3
    return QPoint(x, y)


def _frame_at_edge(widget, qapp, edge):
    QToolTip.showText(widget.mapToGlobal(widget.rect().center()),
                      widget.toolTip(), widget)
    _settle(qapp, 12)
    tip = _tiplabel()
    assert tip is not None
    width, height = tip.width(), tip.height()
    _hide(qapp)
    avail = (widget.screen() or qapp.primaryScreen()).availableGeometry()
    glob = _edge_glob(edge, avail, width, height)
    QApplication.sendEvent(
        widget, QHelpEvent(QEvent.Type.ToolTip, widget.mapFromGlobal(glob),
                           glob))
    _settle(qapp, 12)
    tip = _tiplabel()
    assert tip is not None and tip.isVisible()
    frame = tip.frameGeometry()
    _hide(qapp)
    return frame, avail


def _assert_inside(frame, avail):
    assert frame.left() >= avail.left(), (frame.getRect(), avail.getRect())
    assert frame.right() <= avail.right(), (frame.getRect(), avail.getRect())
    assert frame.top() >= avail.top(), (frame.getRect(), avail.getRect())
    assert frame.bottom() <= avail.bottom(), (frame.getRect(), avail.getRect())
    # The clamp moves the tip only as far as it overshot (C5).
    assert frame.right() == avail.right(), (frame.getRect(), avail.getRect())


@pytest.mark.parametrize('name', HEADER_NAMES)
@pytest.mark.parametrize('spec', SPECS)
def test_header_tip_stays_on_screen_at_the_right_edge(panel, qapp, spec,
                                                      name):
    with _official_chrome(qapp, spec):
        panel.set_kendraw_path(Path(name))
        panel._result = _one_suggestion()
        panel._update_header()
        panel.resize(320, 600)
        panel.move(40, 80)
        panel.show()
        qapp.processEvents()
        assert panel._header.toolTip()
        frame, avail = _edge_frame(panel._header, qapp)
        _assert_inside(frame, avail)


@pytest.mark.parametrize('kind,picks', (
    ('conic', ('C', 'A')),
    ('parabola', ('origin', 'C', 'A', 'B')),
))
@pytest.mark.parametrize('spec', SPECS)
def test_unlink_tip_stays_on_screen_at_the_right_edge(window, qapp, spec,
                                                      kind, picks):
    _sketch(window, qapp)
    _pick(window, qapp, *picks)
    _chrome(qapp, spec)
    dialog = _open(window, qapp, kind)
    try:
        _settle(qapp, 8)
        buttons = [r.clear for r in dialog._rows if r.clear.isVisible()]
        assert buttons
        frame, avail = _edge_frame(buttons[0], qapp)
        _assert_inside(frame, avail)
    finally:
        QToolTip.hideText()
        _settle(qapp, 4)
        _teardown(dialog)


def test_a_tip_already_on_screen_is_not_moved(panel, qapp):
    with _official_chrome(qapp, '13px'):
        panel.set_kendraw_path(Path('untitled.kendraw'))
        panel._result = _one_suggestion()
        panel._update_header()
        panel.move(40, 80)
        panel.show()
        qapp.processEvents()
        header = panel._header
        glob = header.mapToGlobal(header.rect().center())
        # Qt's own placement, with no filter in the way.
        QToolTip.showText(glob, header.toolTip(), header)
        _settle(qapp, 12)
        tip = _tiplabel()
        assert tip is not None
        qt_frame = tip.frameGeometry()
        _hide(qapp)
        QApplication.sendEvent(header, QHelpEvent(
            QEvent.Type.ToolTip, header.rect().center(), glob))
        _settle(qapp, 12)
        tip = _tiplabel()
        assert tip is not None
        assert tip.frameGeometry() == qt_frame, (
            tip.frameGeometry().getRect(), qt_frame.getRect())
        _hide(qapp)


def test_one_packer_serves_both_tips():
    for name in ('_wrap_wide_tokens', '_pack_tip_line'):
        assert getattr(pcd, name) is getattr(tip_fit, name)
        assert getattr(sdp, name) is getattr(tip_fit, name)
    assert sdp._break_wide_token is tip_fit._break_wide_token
    assert pcd._unlink_tip_budget is tip_fit._tip_budget


@pytest.mark.parametrize('avail', ('screen', 'inset'))
@pytest.mark.parametrize('edge', _EDGES)
def test_header_tip_is_clamped_at_every_edge(panel, qapp, monkeypatch,
                                             edge, avail):
    inset = _inset(qapp)
    if avail == 'inset':
        monkeypatch.setattr(
            QScreen, 'availableGeometry', lambda self: QRect(inset))
    with _official_chrome(qapp, '13px'):
        panel.set_kendraw_path(Path(HEADER_NAMES[0]))
        panel._result = _one_suggestion()
        panel._update_header()
        panel.resize(320, 600)
        panel.move(140, 100)
        panel.show()
        qapp.processEvents()
        frame, got = _frame_at_edge(panel._header, qapp, edge)
        if avail == 'inset':
            assert got == inset, got.getRect()
        rect = (frame.getRect(), got.getRect())
        assert frame.left() >= got.left(), rect
        assert frame.right() <= got.right(), rect
        assert frame.top() >= got.top(), rect
        assert frame.bottom() <= got.bottom(), rect
        if avail == 'screen':
            # Qt's own placement by the real screen may flip or shift
            # the tip first, so only "inside" is the clamp's contract.
            return
        # Moved only as far as it overshot, on the pushed edge(s).
        if edge in ('right', 'bottom_right'):
            assert frame.right() == got.right(), rect
        if edge in ('bottom', 'bottom_right'):
            assert frame.bottom() == got.bottom(), rect
        if edge == 'left':
            assert frame.left() == got.left(), rect
        if edge == 'top':
            assert frame.top() == got.top(), rect
