"""A 26 px refusal in a scrolled Linear Pattern body keeps an input in view.

#4266 UXC F1 LOW: at 26 px / 144 dpi, GRID_TOO_MANY scrolled the note
into view but no input field showed. The body carried ~200 px of
stretch: the Total prompt drew 140 px (true one-wrap height 70) and the
note 245 px (true 140). Three causes, all in ClearDialogBase:

* ``_wrapped_text_height`` read ``QLabel.heightForWidth``, which never
  reports below the label's own minimumHeight, so a floor set at a
  narrow width fed itself;
* a scroll area made while the dialog shows stays hidden until a queued
  show, so a fit in the same pass measured the body labels at their old
  178 px width;
* ``_show_note_in_scroll`` scrolled before the grown note resized the
  body, so the remedy line was cut off at the old scroll range.

Offscreen Qt scales its 800x800 screen to 533x533 at QT_FONT_DPI=144,
which is what makes Component Linear Pattern scroll at 26 px.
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


def _natural(label) -> int:
    """One-wrap height of *label* at its current width, floor ignored."""
    floor = label.minimumHeight()
    label.setMinimumHeight(0)
    try:
        return int(label.heightForWidth(label.width()))
    finally:
        label.setMinimumHeight(floor)


def _open_26(qapp, tmp_path):
    from PyQt6.QtGui import QFont

    dest, source = _write_stack(tmp_path)
    assembly = _run(source, str(dest))
    host = PatternHost(source, assembly, file_path=dest)
    dialog = _open_dialog(host)
    font = QFont(dialog.font())
    font.setPixelSize(26)
    dialog.setFont(font)
    dialog.show()
    _pump(qapp)
    scroll = getattr(dialog, '_body_scroll', None)
    assert scroll is not None, 'Component Linear Pattern did not scroll at 26 px / 144 dpi'
    return dialog, scroll


def _refused(qapp, tmp_path):
    dialog, scroll = _open_26(qapp, tmp_path)
    _set_combo(dialog._direction_2, '+Y')
    _pump(qapp)
    dialog._spacing.setFocus()
    _pump(qapp)
    dialog.set_status(GRID_TOO_MANY)
    _pump(qapp)
    return dialog, scroll


@pytest.mark.xdist_group('app_chrome')
def test_fresh_26px_open_labels_take_one_wrap(qapp, tmp_path, request):
    if not _at_144(request):
        return
    dialog, _scroll = _open_26(qapp, tmp_path)
    try:
        for label in (dialog._total, dialog._note):
            assert label.width() > 300, (label.objectName(), label.width())
            assert label.height() <= _natural(label) + 1, (
                label.objectName(), label.height(), _natural(label))
    finally:
        _teardown(dialog)


@pytest.mark.xdist_group('app_chrome')
def test_grid_refusal_keeps_an_input_and_the_whole_note_in_view(
        qapp, tmp_path, request):
    from PyQt6.QtWidgets import QLineEdit

    if not _at_144(request):
        return
    dialog, scroll = _refused(qapp, tmp_path)
    try:
        assert dialog._note.text() == GRID_TOO_MANY
        top, bottom, height = _in_viewport(dialog._note, scroll)
        assert 0 <= top and bottom <= height, (top, bottom, height)
        shown = []
        for field in dialog._body.findChildren(QLineEdit):
            if not field.isVisible():
                continue
            f_top, f_bottom, _h = _in_viewport(field, scroll)
            if 0 <= f_top and f_bottom <= height:
                shown.append(field.objectName())
        assert shown, 'no input field fully in view beside the refusal'
        for label in (dialog._total, dialog._note):
            assert label.height() <= _natural(label) + 1, (
                label.objectName(), label.height(), _natural(label))
    finally:
        _teardown(dialog)


@pytest.mark.xdist_group('app_chrome')
def test_wrapped_text_height_ignores_and_keeps_the_label_floor(qapp, tmp_path):
    dest, source = _write_stack(tmp_path)
    assembly = _run(source, str(dest))
    host = PatternHost(source, assembly, file_path=dest)
    dialog = _open_dialog(host)
    try:
        dialog.show()
        _pump(qapp)
        label = dialog._total
        width = max(label.width(), 200)
        natural = dialog._wrapped_text_height(label, width)
        label.setMinimumHeight(natural + 400)
        assert dialog._wrapped_text_height(label, width) == natural
        assert label.minimumHeight() == natural + 400
    finally:
        _teardown(dialog)


@pytest.mark.xdist_group('app_chrome')
def test_scroll_made_while_shown_is_visible_at_once(qapp, tmp_path):
    dest, source = _write_stack(tmp_path)
    assembly = _run(source, str(dest))
    host = PatternHost(source, assembly, file_path=dest)
    dialog = _open_dialog(host)
    try:
        dialog.show()
        _pump(qapp)
        if getattr(dialog, '_body_scroll', None) is not None:
            dialog._unscroll_body()
            _pump(qapp)
        dialog._scroll_body()
        assert dialog._body_scroll.isVisible()
    finally:
        _teardown(dialog)


@pytest.mark.xdist_group('app_chrome')
def test_back_to_13px_unscrolls_with_one_wrap_labels(qapp, tmp_path, request):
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
        for label in (dialog._total, dialog._note):
            assert label.height() <= _natural(label) + 1, (
                label.objectName(), label.height(), _natural(label))
    finally:
        _teardown(dialog)
