"""#4296 r3 follow-ups: scrolled empty-note slot, live restore, pin self-test.

1. Scrolled (26 px / 533), an empty note reserves no height: the fields'
   viewport gets the slot, and a later refusal shrinks the viewport, not
   the frame.
2. Live 13 -> 26 -> 13 px puts the sign hint and note back on screen
   inside the frame (the #4296 r3 M6 mutant).
3. ``_assert_pairwise_no_overlap`` fails on its own for a non-buddy
   overprint and for a hint that is only partly inside the dialog.
4. A refusal while scrolled to End distance keeps that field in the
   viewport (UXC #4301 FU-1); clearing it does too.
5. The same-pass reveal puts the focused field in view before the event
   loop runs, and the deferred pass (UXC #4301 FU-3): a bar moved after the
   same-pass reveal, before the event loop runs, is put back so the
   focused field is in view again.
"""
from __future__ import annotations

import pytest

from tests.test_ui_l39_conic import (  # noqa: E402
    _assert_pairwise_no_overlap, _chrome, _click_all_clear, _dejavu,
    _mapped_rect, _open, _pick, _process_dpi, _relaunch, _require_api,
    _settle, _sketch, _teardown, qapp, window)  # noqa: F401

from kenforma.ui.product_conic_dialog import _NOTE_EMPTY_HEIGHT  # noqa: E402
from PyQt6.QtCore import QRect  # noqa: E402
from PyQt6.QtGui import QScreen  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QDialog, QDialogButtonBox, QLabel, QLineEdit)

MODES = ('typed', 'picked', 'cleared')


def _open_533(window, qapp, monkeypatch, mode, spec='26px', avail=533):
    monkeypatch.setattr(
        QScreen, 'availableGeometry',
        lambda self: QRect(0, 0, 533, avail))
    _sketch(window, qapp)
    if mode in ('picked', 'cleared'):
        _pick(window, qapp, 'C', 'A')
    _chrome(qapp, spec)
    dialog = _open(window, qapp, 'parabola')
    _settle(qapp, 8)
    if mode == 'cleared':
        _click_all_clear(dialog, qapp)
    return dialog


def _empty_slot(window, qapp, monkeypatch, mode):
    dialog = _open_533(window, qapp, monkeypatch, mode)
    try:
        assert dialog._note.text() == ''
        if getattr(dialog, '_body_scroll', None) is None:
            # This mode fits unscrolled in this cell: the slot stays.
            assert not dialog._chrome_pinned
            assert dialog._note_scroll.height() >= _NOTE_EMPTY_HEIGHT
            _assert_pairwise_no_overlap(dialog)
            return
        assert dialog._chrome_pinned
        scroll = dialog._note_scroll
        assert scroll.height() == 0, scroll.height()
        assert scroll.maximumHeight() == 0
        # Nothing but layout spacing between the last visible chrome and
        # OK/Cancel.
        box = _mapped_rect(dialog._buttons, dialog)
        above = max(_mapped_rect(w, dialog).bottom()
                    for w in (dialog._body_scroll, dialog._sign_holder)
                    if w.isVisible() and w.height() > 0)
        spacing = dialog.layout().spacing()
        assert box.top() - above - 1 <= 2 * spacing, (
            box.top(), above, spacing)
        _assert_pairwise_no_overlap(dialog)
        size = dialog.size()
        vp = dialog._body_scroll.viewport().height()
        dialog._distances[0].setText('nan')
        _settle(qapp, 8)
        note = dialog._note
        assert note.text()
        assert dialog.size() == size, (dialog.size(), size)
        assert note.height() >= note.heightForWidth(note.width()), (
            note.height(), note.heightForWidth(note.width()))
        assert dialog._body_scroll.viewport().height() < vp
        _assert_pairwise_no_overlap(dialog)
        dialog._distances[0].setText('-0.5')
        _settle(qapp, 8)
        assert dialog._note.text() == ''
        assert dialog._note_scroll.height() == 0
        assert dialog.size() == size
        _assert_pairwise_no_overlap(dialog)
    finally:
        _teardown(dialog)


class TestScrolledEmptyNote:
    @pytest.mark.parametrize('mode', MODES)
    def test_this_cell(self, window, qapp, monkeypatch, mode):
        _require_api()
        _empty_slot(window, qapp, monkeypatch, mode)

    @pytest.mark.parametrize('mode', MODES)
    def test_box_fonts_dpi144(self, window, qapp, monkeypatch, request,
                              mode):
        _require_api()
        if _process_dpi() != 144 or _dejavu():
            _relaunch(request.node.nodeid, dpi=144)
            return
        _empty_slot(window, qapp, monkeypatch, mode)

    def test_unscrolled_note_keeps_its_slot(self, window, qapp):
        _require_api()
        _sketch(window, qapp)
        _chrome(qapp, '13px')
        dialog = _open(window, qapp, 'parabola')
        try:
            _settle(qapp, 8)
            assert getattr(dialog, '_body_scroll', None) is None
            assert dialog._note_scroll.height() >= _NOTE_EMPTY_HEIGHT
            dialog._distances[0].setText('nan')
            _settle(qapp, 8)
            assert dialog._note.text()
            dialog._distances[0].setText('-0.5')
            _settle(qapp, 8)
            assert dialog._note.text() == ''
            assert dialog._note_scroll.height() >= _NOTE_EMPTY_HEIGHT
        finally:
            _teardown(dialog)


def _live_restore(window, qapp, monkeypatch, mode):
    dialog = _open_533(window, qapp, monkeypatch, mode, spec='13px')
    try:
        assert getattr(dialog, '_body_scroll', None) is None
        _chrome(qapp, '26px')
        _settle(qapp, 8)
        if getattr(dialog, '_body_scroll', None) is None:
            assert not dialog._chrome_pinned
            return
        assert dialog._chrome_pinned
        assert not dialog._body.isAncestorOf(dialog._sign_hint)
        _chrome(qapp, '13px')
        _settle(qapp, 8)
        assert getattr(dialog, '_body_scroll', None) is None
        assert not dialog._chrome_pinned
        frame = dialog.rect()
        for widget in (dialog._sign_holder, dialog._note_scroll):
            assert widget.isVisible(), widget
            r = _mapped_rect(widget, dialog)
            assert frame.contains(r), (r.getRect(), frame.getRect())
        assert dialog._note_scroll.height() >= _NOTE_EMPTY_HEIGHT
        _assert_pairwise_no_overlap(dialog)
    finally:
        _teardown(dialog)


class TestLiveRestore:
    @pytest.mark.parametrize('mode', MODES)
    def test_this_cell(self, window, qapp, monkeypatch, mode):
        _require_api()
        _live_restore(window, qapp, monkeypatch, mode)


def _field_in_viewport(dialog, field):
    scroll = dialog._body_scroll
    view = scroll.viewport()
    mapped = QRect(field.mapTo(view, field.rect().topLeft()), field.size())
    return view.rect().contains(mapped), mapped, view.rect()


def _assert_focused_in_viewport(dialog, field, label):
    focused = dialog.focusWidget()
    assert focused is field, (label, focused)
    ok, mapped, view = _field_in_viewport(dialog, focused)
    bar = dialog._body_scroll.verticalScrollBar()
    assert ok, (
        label, mapped.getRect(), view.getRect(), bar.value(), bar.maximum())


def _end_distance_round_trip(window, qapp, monkeypatch, mode):
    dialog = _open_533(window, qapp, monkeypatch, mode)
    try:
        scroll = getattr(dialog, '_body_scroll', None)
        if scroll is None:
            # This mode fits unscrolled in this cell (DejaVu picked is
            # 420x458 at 26 px / 533): nothing to keep in view. The box
            # dpi144 cell below always scrolls.
            assert not dialog._chrome_pinned
            return
        field = dialog._distances[1]
        field.setFocus()
        _settle(qapp, 4)
        bar = scroll.verticalScrollBar()
        bar.setValue(int(bar.maximum()))
        _settle(qapp, 8)
        _assert_focused_in_viewport(dialog, field, 'before refusal')
        size = dialog.size()
        original = field.text()
        field.setText('nan')
        _settle(qapp, 8)
        assert dialog._note.text()
        assert dialog.size() == size, (dialog.size(), size)
        _assert_focused_in_viewport(dialog, field, 'after refusal')
        field.setText(original)
        _settle(qapp, 8)
        assert dialog._note.text() == ''
        assert dialog.size() == size, (dialog.size(), size)
        _assert_focused_in_viewport(dialog, field, 'after clear')
    finally:
        _teardown(dialog)


# 533x360 forces overflow in every cell and mode at 26 px: the bar range
# is >= 40 px in all of box/DejaVu x DPI 96/120/144, typed and picked
# (DejaVu picked at 533x533 fits with a 0 px range, so the pin used to
# return early in 4 of 6 cells).
_LATE_AVAIL = 360


def _late_bar_move(window, qapp, monkeypatch, mode):
    dialog = _open_533(window, qapp, monkeypatch, mode, avail=_LATE_AVAIL)
    try:
        scroll = getattr(dialog, '_body_scroll', None)
        assert scroll is not None, (mode, dialog.size())
        assert dialog._chrome_pinned
        assert dialog.frameGeometry().height() <= _LATE_AVAIL
        field = dialog._distances[1]
        field.setFocus()
        _settle(qapp, 4)
        bar = scroll.verticalScrollBar()
        assert int(bar.maximum()) > 0, (mode, dialog.size(), bar.maximum())
        bar.setValue(int(bar.maximum()))
        _settle(qapp, 8)
        assert int(bar.value()) > 0, (mode, bar.value(), bar.maximum())
        field.setText('nan')
        assert dialog._note.text()
        # The same-pass reveal: in view before the event loop runs.
        assert _field_in_viewport(dialog, field)[0], (
            'the focused field left the viewport before the deferred pass')
        # A late layout pass moves the bar before the event loop runs;
        # only the deferred reveal can put the field back in view.
        bar.setValue(0)
        assert not _field_in_viewport(dialog, field)[0]
        _settle(qapp, 8)
        _assert_focused_in_viewport(dialog, field, 'after the deferred pass')
    finally:
        _teardown(dialog)


class TestFocusedFieldStaysInView:
    @pytest.mark.parametrize('mode', ('typed', 'picked'))
    def test_the_deferred_pass_reveals_after_a_late_bar_move(
            self, window, qapp, monkeypatch, mode):
        _require_api()
        _late_bar_move(window, qapp, monkeypatch, mode)

    @pytest.mark.parametrize('mode', ('typed', 'picked'))
    def test_the_deferred_pass_reveals_after_a_late_bar_move_box_fonts_dpi144(
            self, window, qapp, monkeypatch, request, mode):
        _require_api()
        if _process_dpi() != 144 or _dejavu():
            _relaunch(request.node.nodeid, dpi=144)
            return
        _late_bar_move(window, qapp, monkeypatch, mode)

    @pytest.mark.parametrize('mode', ('typed', 'picked'))
    def test_this_cell(self, window, qapp, monkeypatch, mode):
        _require_api()
        _end_distance_round_trip(window, qapp, monkeypatch, mode)

    @pytest.mark.parametrize('mode', ('typed', 'picked'))
    def test_box_fonts_dpi144(self, window, qapp, monkeypatch, request,
                              mode):
        _require_api()
        if _process_dpi() != 144 or _dejavu():
            _relaunch(request.node.nodeid, dpi=144)
            return
        _end_distance_round_trip(window, qapp, monkeypatch, mode)


def _synthetic(qapp, hint_rect, other_rect):
    dialog = QDialog()
    dialog.setGeometry(0, 0, 300, 300)
    hint = QLabel('Sign hint', dialog)
    hint.setGeometry(*hint_rect)
    dialog._sign_hint = hint
    other = QLabel('Other label', dialog)
    other.setGeometry(*other_rect)
    edit = QLineEdit(dialog)
    edit.setGeometry(10, 150, 100, 24)
    box = QDialogButtonBox(
        QDialogButtonBox.StandardButton.Ok
        | QDialogButtonBox.StandardButton.Cancel, dialog)
    box.setGeometry(100, 250, 190, 40)
    dialog._ok = box.button(QDialogButtonBox.StandardButton.Ok)
    dialog._cancel = box.button(QDialogButtonBox.StandardButton.Cancel)
    dialog.show()
    _settle(qapp, 4)
    return dialog


class TestPairwiseHelperSelfTest:
    def test_clean_layout_passes(self, qapp):
        dialog = _synthetic(qapp, (10, 10, 120, 24), (10, 40, 120, 24))
        try:
            _assert_pairwise_no_overlap(dialog)
        finally:
            dialog.close()
            dialog.deleteLater()

    def test_non_buddy_overprint_fails(self, qapp):
        dialog = _synthetic(qapp, (10, 10, 120, 24), (60, 20, 120, 24))
        try:
            with pytest.raises(AssertionError):
                _assert_pairwise_no_overlap(dialog)
        finally:
            dialog.close()
            dialog.deleteLater()

    def test_hint_partly_outside_fails(self, qapp):
        dialog = _synthetic(qapp, (250, 10, 120, 24), (10, 40, 120, 24))
        try:
            with pytest.raises(AssertionError):
                _assert_pairwise_no_overlap(dialog)
        finally:
            dialog.close()
            dialog.deleteLater()
