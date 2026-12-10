"""A shorter note after the body unscrolls takes its own one-wrap height.

#4275 UI FU-1 (MEDIUM, test-only): ``_unscroll_body`` deletes each
QWidgetItem it takes from the scroll body (``sip.delete(item)``) before
the widget goes back into the root layout. While the old item lives the
widget's new item is not registered, so its heightForWidth cache keeps
the old wrap. ``test_back_to_13px_unscrolls_with_one_wrap_labels``
catches a missing delete only on box fonts: under DejaVu-only fonts
(the hardware runner) the note's two-wrap height at 13 px happens to
equal the cached one.

Setting a *shorter* note after the unscroll exposes it on both font
sets: without the delete the note keeps its two-wrap height (DejaVu
27 px vs a true 12 px; box 34 vs 17).
"""
from __future__ import annotations

import pytest

from .test_ui_l23_component_linear_grid import _pump, _teardown
from .test_ui_l39_grid_refusal_fit import _natural, _refused
from .test_ui_l39_note_scroll_into_view import _at_144

SHORT_NOTE = 'Pick a second direction.'


@pytest.mark.xdist_group('app_chrome')
def test_a_shorter_note_after_unscroll_takes_one_wrap(qapp, tmp_path, request):
    from PyQt6.QtGui import QFont

    if not _at_144(request):
        return
    dialog, _scroll = _refused(qapp, tmp_path)
    try:
        font = QFont(dialog.font())
        font.setPixelSize(13)
        dialog.setFont(font)
        _pump(qapp)
        assert getattr(dialog, '_body_scroll', None) is None
        note = dialog._note
        dialog.set_status(SHORT_NOTE)
        _pump(qapp)
        assert note.text() == SHORT_NOTE
        natural = _natural(note)
        line = note.fontMetrics().lineSpacing()
        assert natural < 2 * line, ('the short note must be one wrap', natural, line)
        assert 0 < note.height() <= natural + 1, (note.height(), natural)
    finally:
        _teardown(dialog)
