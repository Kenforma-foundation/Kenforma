"""
tests/test_ui_l39_sketch_pattern_top_edge.py
============================================
Polar Sketch Pattern… parked at the TOP of the screen: when a typed value
grows the note, the upward move (#4356, ``_keep_bottom_edge``) must not
push the frame above ``availableGeometry``; the on-screen clamp after the
move wins, so the title bar, note, OK and Cancel stay on screen.

#4356 UI r829_ LOW: dropping ``_keep_frame_on_screen()`` after the move
survived because no off-screen case was pinned.

Offscreen; no display marker, no widget grabs. QScreen.availableGeometry is
pinned to 533 x 533; DPI 144 cells run in a child process (box fonts and
DejaVu-only fonts).

=====  ===============================================  =====================
id     mutant                                           killed by
=====  ===============================================  =====================
T1     no ``_keep_frame_on_screen()`` after the move    ``test_top_parked*``
=====  ===============================================  =====================
"""

from __future__ import annotations

import pytest

from tests.test_ui_l39_sketch_pattern import (  # noqa: F401
    _API, CIRCULAR, _assert_buttons_clear_of_body,
    _assert_frame_and_buttons_on_screen, _assert_note_reaches_hfw, _chrome,
    _dejavu, _open, _pick, _process_dpi, _relaunch, _require_api, _settle,
    _sit, _teardown, qapp, window,
)

from PyQt6.QtCore import QRect                                  # noqa: E402
from PyQt6.QtGui import QScreen                                 # noqa: E402

# Longer note, shorter, longer again.
POLAR = ('30 deg', '30', '30 deg', 'abc', '30 deg')


def _run(window, qapp, monkeypatch, font_spec):
    monkeypatch.setattr(
        QScreen, 'availableGeometry', lambda self: QRect(0, 0, 533, 533))
    by = _sit(window, qapp)
    _chrome(qapp, font_spec)
    _pick(window, by, 'L1', 'P')
    dialog = _open(window, qapp, CIRCULAR)
    try:
        _settle(qapp, 8)
        dialog.move(dialog.x(), 0)
        _settle(qapp, 4)
        assert dialog.frameGeometry().y() == 0, dialog.frameGeometry()
        heights = {dialog._note.height()}
        for text in POLAR:
            dialog._angle.setText(text)
            _settle(qapp, 8)
            heights.add(dialog._note.height())
            frame = dialog.frameGeometry()
            assert frame.y() >= 0, (font_spec, text, frame.getRect())
            _assert_frame_and_buttons_on_screen(dialog)
            _assert_note_reaches_hfw(dialog)
            _assert_buttons_clear_of_body(dialog)
        # The pin bites: the note really grew while parked at the top.
        assert len(heights) > 1, heights
    finally:
        _teardown(dialog)
        _chrome(qapp, '13px')


@pytest.mark.parametrize('font_spec', ['13px', '14pt', '26px'])
def test_top_parked_polar_stays_on_screen(window, qapp, monkeypatch,
                                          font_spec):
    _require_api()
    _run(window, qapp, monkeypatch, font_spec)


def test_top_parked_polar_box_dpi144(window, qapp, monkeypatch, request):
    _require_api()
    if _process_dpi() != 144 or _dejavu():
        _relaunch(request.node.nodeid, dpi=144)
        return
    _run(window, qapp, monkeypatch, '26px')


def test_top_parked_polar_dejavu_dpi144(window, qapp, monkeypatch, request):
    _require_api()
    if _process_dpi() != 144 or not _dejavu():
        _relaunch(request.node.nodeid, dpi=144, dejavu=True)
        return
    _run(window, qapp, monkeypatch, '26px')
