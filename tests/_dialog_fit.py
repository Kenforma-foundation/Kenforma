"""Fit checks for Clear-dialog family pins that must hold at any screen size.

At QT_FONT_DPI 120/144 the offscreen screen is 640x640 / 533x533 logical
(800 * 96 / dpi). A dialog taller than that moves its body into
``_body_scroll`` (ClearDialogBase._scroll_body, #4181), and a form that no
longer fits side by side switches to WrapAllRows with word-wrapped labels.
The pre-#4181 pins compared the note's position with OK and a label's
one-line advance with the label column, which is only meaningful
unscrolled and unwrapped. These helpers check the same promise in both
layouts.
"""
from __future__ import annotations


def _top(widget, dialog) -> int:
    return int(widget.mapTo(dialog, widget.rect().topLeft()).y())


def _bottom(widget, dialog) -> int:
    return int(widget.mapTo(dialog, widget.rect().bottomLeft()).y())


def assert_note_clear_of_ok(dialog, *, strict: bool = False, tag=()):
    """The note never sits under OK, and the whole note can be reached.

    Unscrolled: note bottom is above OK's top (``<`` when strict).
    Scrolled: the scroll viewport ends above OK, the note lives in the
    scrolled body, and the body is tall enough to scroll the note's last
    line into view. The frame also stays inside the screen.
    """
    note = dialog._note
    ok_top = _top(dialog._ok, dialog)
    scroll = getattr(dialog, '_body_scroll', None)
    if scroll is None:
        note_bottom = _bottom(note, dialog)
        if strict:
            assert note_bottom < ok_top, (*tag, note_bottom, ok_top)
        else:
            assert note_bottom <= ok_top, (*tag, note_bottom, ok_top)
        return
    view = scroll.viewport()
    view_bottom = _bottom(view, dialog)
    assert view_bottom < ok_top, (*tag, 'viewport', view_bottom, ok_top)
    body = scroll.widget()
    assert body is not None and body.isAncestorOf(note), tag
    note_end = int(note.mapTo(body, note.rect().bottomLeft()).y())
    assert note_end < int(body.height()), (*tag, 'note', note_end, body.height())
    screen = dialog.screen()
    if screen is not None:
        avail = screen.availableGeometry()
        assert int(dialog.frameGeometry().height()) <= int(avail.height()), (
            *tag, 'frame', dialog.frameGeometry().height(), avail.height())


def assert_form_labels_fit(dialog, form, labels, column):
    """Each label shows its whole text.

    Side by side: the one-line advance fits the label column. WrapAllRows
    (narrow screen): the label word-wraps and is at least as tall as its
    heightForWidth at its laid-out width.
    """
    from PyQt6.QtGui import QFontMetrics
    from PyQt6.QtWidgets import QFormLayout

    wrapped = form.rowWrapPolicy() == QFormLayout.RowWrapPolicy.WrapAllRows
    for label in labels:
        shown = label.text().replace('&', '', 1)
        if not wrapped:
            advance = QFontMetrics(label.font()).horizontalAdvance(shown)
            assert advance <= column, (shown, advance, column)
            continue
        assert label.wordWrap(), shown
        width = max(int(label.width()), 1)
        hfw = int(label.heightForWidth(width) or 0)
        assert hfw > 0 and int(label.height()) >= hfw, (
            shown, width, label.height(), hfw)
