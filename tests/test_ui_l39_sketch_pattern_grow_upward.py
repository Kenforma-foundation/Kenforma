"""
tests/test_ui_l39_sketch_pattern_grow_upward.py
===============================================
Linear / Polar Sketch Pattern… grow and shrink upward: a typed value that
makes the note longer or shorter keeps the frame's bottom edge, so OK and
Cancel stay put.

#4353 UXC r822_ LOW 3: at 13 px the 217 px Polar frame moved OK from y 495
to y 477 when the three-line hint appeared, and at 14 pt / 26 px a shorter
note moved OK up 26 / 35 px, until a re-park.

Offscreen; no display marker, no widget grabs. QScreen.availableGeometry is
pinned to 533 x 533; DPI 144 cells run in a child process (box fonts and
DejaVu-only fonts).

=====  ==========================================  ==========================
id     mutant                                      killed by
=====  ==========================================  ==========================
G0     main                                        ``test_ok_stays_put*``
G1     bottom edge not kept after the refresh      ``test_ok_stays_put*``
G2     bottom edge read after the body, not before ``test_ok_stays_put*``
=====  ==========================================  ==========================
"""

from __future__ import annotations

import pytest

from tests.test_ui_l39_sketch_pattern import (  # noqa: F401
    _API, CIRCULAR, LINEAR, _assert_buttons_clear_of_body,
    _assert_frame_and_buttons_on_screen, _assert_note_reaches_hfw, _chrome,
    _dejavu, _open, _park_bottom, _pick, _process_dpi, _relaunch,
    _require_api, _settle, _sit, _teardown, qapp, window,
)

from PyQt6.QtCore import QRect                                  # noqa: E402
from PyQt6.QtGui import QScreen                                 # noqa: E402

# Each sequence makes the note longer, then shorter, then longer again.
POLAR = ('30 deg', '30', 'abc', '30 deg', '360')
LINEAR_SEQ = ('1 inch', '10', '', '10 ft', '10')


def _ok_rect(dialog):
    ok = dialog._ok
    return QRect(ok.mapToGlobal(ok.rect().topLeft()), ok.size())


def _run(window, qapp, monkeypatch, kind, font_spec, *, park=True,
         top=None):
    monkeypatch.setattr(
        QScreen, 'availableGeometry', lambda self: QRect(0, 0, 533, 533))
    by = _sit(window, qapp)
    _chrome(qapp, font_spec)
    if kind == 'polar':
        _pick(window, by, 'L1', 'P')
        dialog = _open(window, qapp, CIRCULAR)
        field, seq = dialog._angle, POLAR
    else:
        _pick(window, by, 'L1')
        dialog = _open(window, qapp, LINEAR)
        field, seq = dialog._spacing, LINEAR_SEQ
    try:
        _settle(qapp, 8)
        if park:
            _park_bottom(dialog, qapp)
        if top is not None:
            dialog.move(dialog.x(), top)
            _settle(qapp, 4)
        ok0 = _ok_rect(dialog)
        heights = {dialog._note.height()}
        for text in seq:
            field.setText(text)
            _settle(qapp, 8)
            heights.add(dialog._note.height())
            assert _ok_rect(dialog) == ok0, (
                font_spec, kind, text, ok0.getRect(),
                _ok_rect(dialog).getRect(), dialog._note.text())
            _assert_note_reaches_hfw(dialog)
            _assert_buttons_clear_of_body(dialog)
            _assert_frame_and_buttons_on_screen(dialog)
        return heights
    finally:
        _teardown(dialog)
        _chrome(qapp, '13px')


@pytest.mark.parametrize('font_spec', ['13px', '14pt', '26px'])
def test_ok_stays_put_polar(window, qapp, monkeypatch, font_spec):
    _require_api()
    heights = _run(window, qapp, monkeypatch, 'polar', font_spec)
    # The pin bites: the note really changed height.
    assert len(heights) > 1, heights


@pytest.mark.parametrize('font_spec', ['13px', '14pt', '26px'])
def test_ok_stays_put_linear(window, qapp, monkeypatch, font_spec):
    _require_api()
    _run(window, qapp, monkeypatch, 'linear', font_spec)


def test_ok_stays_put_mid_screen(window, qapp, monkeypatch):
    _require_api()
    heights = _run(window, qapp, monkeypatch, 'polar', '14pt', park=False,
                   top=120)
    assert len(heights) > 1, heights


def test_ok_stays_put_polar_box_dpi144(window, qapp, monkeypatch, request):
    _require_api()
    if _process_dpi() != 144 or _dejavu():
        _relaunch(request.node.nodeid, dpi=144)
        return
    heights = _run(window, qapp, monkeypatch, 'polar', '26px')
    assert len(heights) > 1, heights


def test_ok_stays_put_polar_dejavu_dpi144(window, qapp, monkeypatch, request):
    _require_api()
    if _process_dpi() != 144 or not _dejavu():
        _relaunch(request.node.nodeid, dpi=144, dejavu=True)
        return
    heights = _run(window, qapp, monkeypatch, 'polar', '26px')
    assert len(heights) > 1, heights
