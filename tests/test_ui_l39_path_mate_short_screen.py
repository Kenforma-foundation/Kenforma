"""#4375 UXC standing MED: Path Mate fits a 533 px-wide screen.

UXC r882_ on #4375 (e): "Path Mate on a 13 px / 533 screen is still
client 533 / frame 537, 4 px of frame chrome outside, tip == main
(``product_path_mate_dialog.py`` still ``adjustSize()``s after the base
fit)." Path Mate's own ``_keep_frame_on_screen`` capped only the height,
so the 4 px of frame chrome stayed past availableGeometry. ``_fit_to_font``
now caps the client width to ``_max_available_width()`` before the note
is measured.
"""

from __future__ import annotations

import pytest

from tests.test_ui_l39_path_mate import (  # noqa: F401
    _assert_frame_and_buttons_on_screen, _chrome, _load_assembly,
    _open_dialog, _settle, _teardown, _write_stack, qapp, window,
)

from PyQt6.QtCore import QEvent, QObject, QRect  # noqa: E402
from PyQt6.QtGui import QScreen  # noqa: E402

SHORT = 533
BIG = 1000


def _screen(monkeypatch, side):
    monkeypatch.setattr(
        QScreen, 'availableGeometry', lambda self: QRect(0, 0, side, side))


def _open_on(window, qapp, tmp_path, font_spec):
    dest, _source = _write_stack(tmp_path)
    _load_assembly(window, qapp, dest)
    _chrome(qapp, font_spec)
    dialog = _open_dialog(window, qapp)
    _settle(qapp, 8)
    return dialog


@pytest.mark.parametrize('font_spec', ['13px', '14pt', '26px'])
def test_open_on_533_fits(font_spec, window, qapp, tmp_path, monkeypatch):
    _screen(monkeypatch, SHORT)
    dialog = _open_on(window, qapp, tmp_path, font_spec)
    try:
        frame = dialog.frameGeometry()
        assert frame.width() <= SHORT, (font_spec, frame.getRect())
        _assert_frame_and_buttons_on_screen(dialog)
    finally:
        _teardown(dialog)
        _chrome(qapp, '13px')


def test_live_13_26_13_on_533_fits(window, qapp, tmp_path, monkeypatch):
    _screen(monkeypatch, SHORT)
    dialog = _open_on(window, qapp, tmp_path, '13px')
    try:
        for spec in ('26px', '13px'):
            _chrome(qapp, spec)
            _settle(qapp, 8)
            frame = dialog.frameGeometry()
            assert frame.width() <= SHORT, (spec, frame.getRect())
            _assert_frame_and_buttons_on_screen(dialog)
    finally:
        _teardown(dialog)
        _chrome(qapp, '13px')


def test_roomy_open_keeps_its_width(window, qapp, tmp_path, monkeypatch):
    # No cap on a roomy screen: the width is the plain adjustSize() width.
    _screen(monkeypatch, BIG)
    dialog = _open_on(window, qapp, tmp_path, '13px')
    try:
        # The cap did not fire: the width is the plain adjustSize() width.
        # (No absolute '> 533' clause: at QT_FONT_DPI 144 the natural
        # 13 px frame is 357, #4382 UI MED.)
        width = dialog.width()
        dialog.adjustSize()
        assert dialog.width() == width
        _assert_frame_and_buttons_on_screen(dialog)
    finally:
        _teardown(dialog)


TINY = 400


def _assert_note_reaches_hfw(dialog):
    note = dialog._note
    if note.text():
        assert note.height() >= note.heightForWidth(note.width()), (
            note.height(), note.heightForWidth(note.width()))


@pytest.mark.parametrize('font_spec', ['13px', '14pt', '26px'])
def test_open_on_a_screen_under_the_min_width_fits(
        font_spec, window, qapp, tmp_path, monkeypatch):
    # 400 is under _DIALOG_MIN_WIDTH (420): the floor drops to the cap.
    # Every font cell, not only 13 px (#4391 UI FU).
    _screen(monkeypatch, TINY)
    dialog = _open_on(window, qapp, tmp_path, font_spec)
    try:
        frame = dialog.frameGeometry()
        assert frame.width() <= TINY, frame.getRect()
        _assert_frame_and_buttons_on_screen(dialog)
    finally:
        _teardown(dialog)
        _chrome(qapp, '13px')


@pytest.mark.parametrize('font_spec', ['13px', '14pt', '26px'])
@pytest.mark.parametrize('side', [SHORT, TINY])
def test_user_resize_wider_than_the_screen_is_capped(
        side, font_spec, window, qapp, tmp_path, monkeypatch):
    # #4382 UXC LOW-1: a user resize(800) at 14 pt / 26 px went past a
    # 533 screen because only _fit_to_font capped the width.
    _screen(monkeypatch, side)
    dialog = _open_on(window, qapp, tmp_path, font_spec)
    try:
        from kenforma.ui.product_path_mate import NEED_TWO_PARTS
        dialog._note.setText(NEED_TWO_PARTS)
        _settle(qapp, 4)
        dialog.resize(800, dialog.height())
        _settle(qapp, 8)
        frame = dialog.frameGeometry()
        assert frame.width() <= side, (font_spec, side, frame.getRect())
        _assert_frame_and_buttons_on_screen(dialog)
        _assert_note_reaches_hfw(dialog)
    finally:
        _teardown(dialog)
        _chrome(qapp, '13px')


def test_user_resize_on_a_roomy_screen_is_kept(
        window, qapp, tmp_path, monkeypatch):
    _screen(monkeypatch, BIG)
    dialog = _open_on(window, qapp, tmp_path, '13px')
    try:
        dialog.resize(800, dialog.height())
        _settle(qapp, 8)
        assert dialog.width() == 800
        _assert_frame_and_buttons_on_screen(dialog)
    finally:
        _teardown(dialog)


@pytest.mark.parametrize('font_spec', ['13px', '14pt', '26px'])
@pytest.mark.parametrize('side', [SHORT, TINY])
def test_capped_open_keeps_the_form_at_its_minimum_height(
        side, font_spec, window, qapp, tmp_path, monkeypatch):
    # UI r879_ HIGH: the nested cap in _keep_frame_on_screen ran inside
    # adjustSize()'s resizeEvent, so at QT_FONT_DPI 144 / 400 screen /
    # 26 px the client stayed 355 under a 372 minimum (rows squeezed).
    _screen(monkeypatch, side)
    dialog = _open_on(window, qapp, tmp_path, font_spec)
    try:
        dialog.layout().activate()
        assert dialog.height() >= dialog.minimumSizeHint().height(), (
            font_spec, side, dialog.width(), dialog.height(),
            dialog.minimumSizeHint().height())
        assert int(getattr(dialog, '_user_width', 0) or 0) == 0
        _assert_frame_and_buttons_on_screen(dialog)
    finally:
        _teardown(dialog)
        _chrome(qapp, '13px')


class _ResizeCount(QObject):
    def __init__(self):
        super().__init__()
        self.count = 0

    def eventFilter(self, obj, event):  # noqa: N802
        if event.type() == QEvent.Type.Resize:
            self.count += 1
        return False


@pytest.mark.parametrize('font_spec', ['13px', '26px'])
def test_a_same_size_screen_signal_does_not_resize(
        font_spec, window, qapp, tmp_path, monkeypatch):
    # #4391 UXC/UI FU: the same-size early return in _refit_for_screen
    # was unpinned; without it each signal re-ran the fit (8 resize
    # events over 4 signals at 13 px and 26 px, DPI 96).
    _screen(monkeypatch, SHORT)
    dialog = _open_on(window, qapp, tmp_path, font_spec)
    counter = _ResizeCount()
    try:
        before = dialog.size()
        dialog.installEventFilter(counter)
        for _ in range(4):
            dialog.screen().availableGeometryChanged.emit(
                QRect(0, 0, SHORT, SHORT))
            _settle(qapp, 2)
        assert counter.count == 0, (font_spec, counter.count)
        assert dialog.size() == before
    finally:
        dialog.removeEventFilter(counter)
        _teardown(dialog)
        _chrome(qapp, '13px')
