"""The same note scrolls into view once the body starts scrolling (#4261 FU-3).

``_show_note_in_scroll`` skips a note whose text it already showed
(``_note_shown_text``). An unscrolled body records the text too, so a
refusal set at 13 px and set again after a 26 px re-zoom moved the body
into ``_body_scroll`` was skipped and stayed below the viewport. Moving
the body into a new scroll area now forgets the shown text.

Offscreen Qt scales its 800x800 screen to 533x533 at QT_FONT_DPI=144,
which is what makes Component Linear Pattern scroll at 26 px. The
144-dpi relaunch helper lives in test_ui_l39_note_scroll_into_view.
"""
from __future__ import annotations

import pytest

from .test_ui_l23_component_linear_grid import (
    GRID_TOO_MANY,
    PatternHost,
    _open_dialog,
    _pump,
    _run,
    _set_combo,
    _teardown,
    _write_stack,
)
from .test_ui_l39_note_scroll_into_view import _at_144, _in_viewport


def _unscrolled_then_regrown(qapp, tmp_path, note):
    from PyQt6.QtGui import QFont

    dest, source = _write_stack(tmp_path)
    assembly = _run(source, str(dest))
    host = PatternHost(source, assembly, file_path=dest)
    dialog = _open_dialog(host)
    dialog.show()
    _pump(qapp)
    if getattr(dialog, '_body_scroll', None) is not None:
        _teardown(dialog)
        pytest.skip('13 px body already scrolls on this screen')
    _set_combo(dialog._direction_2, '+Y')
    _pump(qapp)
    dialog.set_status(note)
    _pump(qapp)
    assert dialog._note_shown_text == note
    font = QFont(dialog.font())
    font.setPixelSize(26)
    dialog.setFont(font)
    _pump(qapp)
    assert dialog._note.text() == note
    scroll = getattr(dialog, '_body_scroll', None)
    assert scroll is not None, 'Component Linear Pattern did not scroll at 26 px / 144 dpi'
    return dialog, scroll


@pytest.mark.xdist_group('app_chrome')
def test_a_new_scroll_area_forgets_the_shown_note(qapp, tmp_path, request):
    if not _at_144(request):
        return
    dialog, _scroll = _unscrolled_then_regrown(qapp, tmp_path, GRID_TOO_MANY)
    try:
        assert dialog._note_shown_text != GRID_TOO_MANY
    finally:
        _teardown(dialog)


@pytest.mark.xdist_group('app_chrome')
def test_the_same_note_scrolls_after_the_body_starts_scrolling(
        qapp, tmp_path, request):
    if not _at_144(request):
        return
    dialog, scroll = _unscrolled_then_regrown(qapp, tmp_path, GRID_TOO_MANY)
    try:
        bar = scroll.verticalScrollBar()
        bar.setValue(0)
        _pump(qapp)
        top, _bottom, height = _in_viewport(dialog._note, scroll)
        assert top >= height, ('note already in view at the top', top, height)
        dialog.set_status(GRID_TOO_MANY)
        _pump(qapp)
        top, _bottom, height = _in_viewport(dialog._note, scroll)
        assert 0 <= top < height, (top, height, bar.value())
    finally:
        _teardown(dialog)


@pytest.mark.xdist_group('app_chrome')
def test_the_same_note_still_does_not_rescroll_once_shown(
        qapp, tmp_path, request):
    """The dedupe #4261 added still holds inside one scroll area."""
    if not _at_144(request):
        return
    dialog, scroll = _unscrolled_then_regrown(qapp, tmp_path, GRID_TOO_MANY)
    try:
        dialog.set_status(GRID_TOO_MANY)
        _pump(qapp)
        bar = scroll.verticalScrollBar()
        bar.setValue(0)
        _pump(qapp)
        dialog.set_status(GRID_TOO_MANY)
        _pump(qapp)
        assert bar.value() == 0
    finally:
        _teardown(dialog)
