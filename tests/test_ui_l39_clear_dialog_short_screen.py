"""l39_349: ClearDialogBase consumers fit a short screen at 13 px.

UXC r839_ on #4361 (pre-existing MEDIUM): the Ctrl+K component pattern
dialogs opened 644 px wide (Qt's default 640 client width, taken as the
13 px home by ``_apply_layout_height_body``) on a 533 px available
screen, so the right edge and the OK button ran off screen.  Ten
ClearDialogBase consumers share that 640 home.  The fix narrows the
frame to ``availableGeometry`` only when it does not fit, on the first
13 px show and on a live 26 -> 13 return; roomy screens are unchanged.
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtCore import QCoreApplication, QEvent, QRect  # noqa: E402
from PyQt6.QtGui import QScreen  # noqa: E402
from PyQt6.QtWidgets import QApplication, QDialogButtonBox  # noqa: E402

from tests.test_ui_l39_clear_dialog_font import (  # noqa: E402
    CONSUMERS, _apply_app_typography, _official_13px,
)
from tests.test_ui_l39_sketch_pattern import (  # noqa: E402
    _dejavu, _process_dpi, _relaunch,
)

SHORT = 533
ROOMY = 800
IDS = [name for name, _ in CONSUMERS]
PATTERN = [c for c in CONSUMERS if c[0] in (
    'Inside Mate', 'Component Linear Pattern', 'Component Circular Pattern')]


@pytest.fixture(scope='module')
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def chrome(qapp):
    yield qapp
    _official_13px(qapp)


def _screen(monkeypatch, side):
    monkeypatch.setattr(QScreen, 'availableGeometry',
                        lambda self: QRect(0, 0, side, side))
    return QRect(0, 0, side, side)


def _settle(qapp, n=6):
    for _ in range(n):
        qapp.processEvents()


def _close(dialog, qapp):
    dialog.close()
    dialog.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    _settle(qapp)


def _assert_on_screen(dialog, avail):
    frame = dialog.frameGeometry()
    assert avail.contains(frame), (frame.getRect(), avail.getRect())
    box = dialog.findChildren(QDialogButtonBox)[0]
    for button in box.buttons():
        top = button.mapToGlobal(button.rect().topLeft())
        rect = QRect(top, button.size())
        assert avail.contains(rect), (button.text(), rect.getRect())


def _assert_note_fits(dialog):
    note = dialog._note
    if not note.isVisible() or not note.text():
        return
    hfw = note.heightForWidth(note.width())
    scroll = getattr(dialog, '_note_scroll', None)
    if scroll is not None and scroll.widget() is not None:
        assert scroll.widget().height() >= hfw or note.height() >= hfw
    else:
        assert note.height() >= hfw, (note.height(), hfw, note.text())


def _open(builder, qapp):
    dialog = builder()
    dialog.show()
    _settle(qapp)
    return dialog


@pytest.mark.parametrize('name,builder', CONSUMERS, ids=IDS)
def test_open_fits_short_screen(name, builder, qapp, chrome, monkeypatch):
    avail = _screen(monkeypatch, SHORT)
    _official_13px(qapp)
    dialog = _open(builder, qapp)
    try:
        assert dialog.frameGeometry().width() <= SHORT
        _assert_on_screen(dialog, avail)
        _assert_note_fits(dialog)
    finally:
        _close(dialog, qapp)


@pytest.mark.parametrize('name,builder', CONSUMERS, ids=IDS)
def test_roomy_open_keeps_home_width(name, builder, qapp, chrome,
                                     monkeypatch):
    avail = _screen(monkeypatch, ROOMY)
    _official_13px(qapp)
    dialog = _open(builder, qapp)
    try:
        home = dialog._home_geom
        assert home is not None
        # Default unchanged: a frame that fits keeps its 13 px home width.
        assert dialog.width() == home[0], (dialog.width(), home)
        _assert_on_screen(dialog, avail)
    finally:
        _close(dialog, qapp)


def _live_round_trip(builder, qapp, big):
    _official_13px(qapp)
    fresh = _open(builder, qapp)
    fresh_size = (fresh.width(), fresh.height())
    _close(fresh, qapp)
    dialog = _open(builder, qapp)
    _apply_app_typography(qapp, big)
    _settle(qapp)
    _official_13px(qapp)
    _settle(qapp, 10)
    return dialog, fresh_size


@pytest.mark.parametrize('big', ['14pt', '26px'])
@pytest.mark.parametrize('name,builder', CONSUMERS, ids=IDS)
def test_live_return_to_13_matches_fresh(name, builder, big, qapp, chrome,
                                         monkeypatch):
    avail = _screen(monkeypatch, SHORT)
    dialog, fresh_size = _live_round_trip(builder, qapp, big)
    try:
        assert (dialog.width(), dialog.height()) == fresh_size
        _assert_on_screen(dialog, avail)
        _assert_note_fits(dialog)
    finally:
        _close(dialog, qapp)


def test_refusal_note_fits_short_screen(qapp, chrome, monkeypatch):
    avail = _screen(monkeypatch, SHORT)
    _official_13px(qapp)
    builder = dict(CONSUMERS)['Component Linear Pattern']
    dialog = _open(builder, qapp)
    try:
        dialog._spacing.setText('-1 cm')
        _settle(qapp, 10)
        assert dialog._note.text()
        assert not dialog._ok.isEnabled()
        _assert_on_screen(dialog, avail)
        _assert_note_fits(dialog)
    finally:
        _close(dialog, qapp)


def _pattern_cell(qapp, monkeypatch):
    avail = _screen(monkeypatch, SHORT)
    for _name, builder in PATTERN:
        _official_13px(qapp)
        dialog = _open(builder, qapp)
        try:
            _assert_on_screen(dialog, avail)
        finally:
            _close(dialog, qapp)
        dialog, fresh_size = _live_round_trip(builder, qapp, '26px')
        try:
            assert (dialog.width(), dialog.height()) == fresh_size
            _assert_on_screen(dialog, avail)
            _assert_note_fits(dialog)
        finally:
            _close(dialog, qapp)


def test_pattern_fit_box_dpi144(qapp, chrome, monkeypatch, request):
    if _process_dpi() != 144 or _dejavu():
        _relaunch(request.node.nodeid, dpi=144)
        return
    _pattern_cell(qapp, monkeypatch)


def test_pattern_fit_dejavu_dpi144(qapp, chrome, monkeypatch, request):
    if _process_dpi() != 144 or not _dejavu():
        _relaunch(request.node.nodeid, dpi=144, dejavu=True)
        return
    _pattern_cell(qapp, monkeypatch)
