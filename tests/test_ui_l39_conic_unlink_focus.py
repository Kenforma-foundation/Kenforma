"""l39_297 (B2): #4309 UXC LOW FUs on the Unlink caret.

FU-1: after Unlink the row's X field has its whole value selected, so
typing replaces it (as Tab into a field does in Qt, SolidWorks and
Fusion). FU-2: the focus request runs after Qt has finished moving focus
off the hidden Unlink button, not inside the click; on #4309 a
synchronous call still passed every pin.

Mutants this file kills:
F1  _focus_x skips selectAll()             selection pins
F2  _focus_x called synchronously          deferral pin
F3  deferred _focus_x dropped              deferral + selection pins
H1  _focus_x guard dropped                 re-pick + hide race pins
H3  isVisible() half of the guard dropped  hide race pin
H4  RuntimeError not caught                dialog-gone pins
(H2, the picked-is-None half alone, is equivalent: a linked row always
hides X, so the isVisible() half refuses it too.)

#4312 UXC FU-3: a later typography refit (_fit_to_font) unstacks rows,
which reparents (hides) the focused field for a pass, and Qt moved focus
to the next Unlink (autoDefault) or field, dropping the select-all.
A live qapp.setFont + stylesheet change runs _relayout_for_font (and a
26→13 clearFocus) before the deferred fit, so the snapshot must be
taken before super() / that relayout.
R1  _fit_to_font does not restore focus     refit pins
R2  restore skips setSelection()            select-all / partial pins
R3  restore drops the caret position        caret refit pin
R4  live FontChange shrink not captured     live 13→26→13 pin
R5  snapshot after relayout                 live 13→26→13 pin
R6  restore drops selection length          partial-selection pin
"""
from __future__ import annotations

import pytest

from tests.test_ui_l39_conic import (  # noqa: F401
    _chrome, _open, _pick, _require_api, _settle, _sketch, _teardown,
    qapp, window,
)


def _row(dialog):
    return next(r for r in dialog._rows if r.clear.isVisible())


@pytest.mark.parametrize('font_spec', ('13px', '26px'))
@pytest.mark.parametrize('kind', ('conic', 'parabola'))
def test_unlink_selects_the_whole_x_value(window, qapp, kind, font_spec):
    _require_api()
    _chrome(qapp, font_spec)
    _sketch(window, qapp)
    _pick(window, qapp, 'C', 'A', 'B')
    dialog = _open(window, qapp, kind)
    try:
        dialog.activateWindow()
        _settle(qapp, 4)
        row = _row(dialog)
        row.clear.setFocus()
        _settle(qapp, 4)
        row.clear.click()
        _settle(qapp, 12)
        assert dialog.focusWidget() is row.x
        assert row.x.text()
        assert row.x.selectedText() == row.x.text(), (
            row.x.selectedText(), row.x.text())
    finally:
        _teardown(dialog)


@pytest.mark.parametrize('kind', ('conic', 'parabola'))
def test_unlink_defers_the_focus_request(window, qapp, kind):
    _require_api()
    _chrome(qapp, '13px')
    _sketch(window, qapp)
    _pick(window, qapp, 'C', 'A', 'B')
    dialog = _open(window, qapp, kind)
    try:
        dialog.activateWindow()
        _settle(qapp, 4)
        row = _row(dialog)
        calls = []
        real = row._focus_x
        row._focus_x = lambda: (calls.append(row.picked), real())
        row.clear.setFocus()
        _settle(qapp, 4)
        row.clear.click()
        assert calls == [], 'focus request ran inside the click'
        _settle(qapp, 12)
        assert calls == [None], calls
        assert dialog.focusWidget() is row.x
    finally:
        _teardown(dialog)


# QA2 #4309 FU-1 (UI F3b): the _focus_x guard. It must not move focus or
# select into X while the row is linked again or the dialog is hidden, and
# a timer that fires after the dialog is gone must not raise.

@pytest.mark.parametrize('kind', ('conic', 'parabola'))
def test_focus_x_leaves_a_linked_row_alone(window, qapp, kind):
    _require_api()
    _chrome(qapp, '13px')
    _sketch(window, qapp)
    _pick(window, qapp, 'C', 'A', 'B')
    dialog = _open(window, qapp, kind)
    try:
        dialog.activateWindow()
        _settle(qapp, 4)
        row = _row(dialog)
        assert row.picked is not None
        row.clear.setFocus()
        _settle(qapp, 4)
        row.x.deselect()
        row._focus_x()
        _settle(qapp, 4)
        assert dialog.focusWidget() is not row.x
        assert row.x.selectedText() == ''
    finally:
        _teardown(dialog)


@pytest.mark.parametrize('kind', ('conic', 'parabola'))
def test_focus_x_skips_a_hidden_field(window, qapp, kind):
    _require_api()
    _chrome(qapp, '13px')
    _sketch(window, qapp)
    _pick(window, qapp, 'C', 'A', 'B')
    dialog = _open(window, qapp, kind)
    try:
        dialog.activateWindow()
        _settle(qapp, 4)
        row = _row(dialog)
        row.clear.click()
        _settle(qapp, 12)
        assert row.picked is None and row.x.text()
        dialog.hide()
        _settle(qapp, 4)
        row.x.deselect()
        row._focus_x()
        assert row.x.selectedText() == ''
    finally:
        _teardown(dialog)


@pytest.mark.parametrize('kind', ('conic', 'parabola'))
def test_focus_x_after_the_dialog_is_gone(window, qapp, kind):
    _require_api()
    from PyQt6 import sip

    _chrome(qapp, '13px')
    _sketch(window, qapp)
    _pick(window, qapp, 'C', 'A', 'B')
    dialog = _open(window, qapp, kind)
    row = _row(dialog)
    row.clear.click()
    sip.delete(dialog)
    row._focus_x()  # must not raise
    _settle(qapp, 12)


# QA2 #4309 FU-1 as Lead worded it: the 0 ms timer is already queued by the
# Unlink click when the row is linked again or the dialog hides. Nothing
# runs between the click and the change, so these are the real race.

@pytest.mark.parametrize('kind', ('conic', 'parabola'))
def test_repick_before_the_timer_keeps_x_unselected(window, qapp, kind):
    _require_api()
    _chrome(qapp, '13px')
    _sketch(window, qapp)
    _pick(window, qapp, 'C', 'A', 'B')
    dialog = _open(window, qapp, kind)
    try:
        dialog.activateWindow()
        _settle(qapp, 4)
        row = _row(dialog)
        seed = row.picked
        assert seed is not None
        row.clear.setFocus()
        _settle(qapp, 4)
        row.clear.click()
        row.picked = seed  # linked again before the 0 ms timer fires
        row._sync()
        row.x.deselect()
        _settle(qapp, 12)
        assert row.picked is seed and not row.x.isVisible()
        assert dialog.focusWidget() is not row.x
        assert row.x.selectedText() == '', row.x.selectedText()
    finally:
        _teardown(dialog)


@pytest.mark.parametrize('kind', ('conic', 'parabola'))
def test_hide_before_the_timer_keeps_x_unselected(window, qapp, kind):
    _require_api()
    _chrome(qapp, '13px')
    _sketch(window, qapp)
    _pick(window, qapp, 'C', 'A', 'B')
    dialog = _open(window, qapp, kind)
    try:
        dialog.activateWindow()
        _settle(qapp, 4)
        row = _row(dialog)
        row.clear.setFocus()
        _settle(qapp, 4)
        row.clear.click()
        dialog.hide()  # before the 0 ms timer fires
        row.x.deselect()
        _settle(qapp, 12)
        assert row.picked is None and row.x.text()
        assert row.x.selectedText() == '', row.x.selectedText()
    finally:
        _teardown(dialog)


@pytest.mark.parametrize('kind', ('conic', 'parabola'))
def test_dialog_deleted_before_the_timer_does_not_raise(window, qapp, kind):
    _require_api()
    from PyQt6 import sip

    _chrome(qapp, '13px')
    _sketch(window, qapp)
    _pick(window, qapp, 'C', 'A', 'B')
    dialog = _open(window, qapp, kind)
    row = _row(dialog)
    errors = []
    import sys
    old = sys.excepthook
    sys.excepthook = lambda *a: errors.append(a[1])
    try:
        row.clear.click()
        sip.delete(dialog)  # the queued timer now meets a dead row
        _settle(qapp, 12)
    finally:
        sys.excepthook = old
    assert errors == [], errors


def _unlinked(window, qapp, monkeypatch, kind, font_spec, avail):
    """The dialog right after Unlink by click, on a forced avail."""
    from PyQt6.QtCore import QRect
    from PyQt6.QtGui import QScreen
    if avail:
        monkeypatch.setattr(
            QScreen, 'availableGeometry',
            lambda self: QRect(0, 0, 533, 533))
    _chrome(qapp, font_spec)
    _sketch(window, qapp)
    _pick(window, qapp, 'C', 'A', 'B')
    dialog = _open(window, qapp, kind)
    dialog.activateWindow()
    _settle(qapp, 4)
    row = _row(dialog)
    row.clear.setFocus()
    _settle(qapp, 4)
    row.clear.click()
    _settle(qapp, 12)
    assert dialog.focusWidget() is row.x
    return dialog, row


@pytest.mark.parametrize('avail', (0, 533))
@pytest.mark.parametrize('font_spec', ('13px', '26px'))
@pytest.mark.parametrize('kind', ('conic', 'parabola'))
def test_refit_keeps_the_unlinked_x_selected(window, qapp, monkeypatch,
                                             kind, font_spec, avail):
    _require_api()
    dialog, row = _unlinked(window, qapp, monkeypatch, kind, font_spec,
                            avail)
    try:
        assert row.x.selectedText() == row.x.text()
        dialog._fit_to_font()
        _settle(qapp, 12)
        assert dialog.focusWidget() is row.x, type(dialog.focusWidget())
        assert row.x.text()
        assert row.x.selectedText() == row.x.text(), (
            row.x.selectedText(), row.x.text())
        defaults = [r.clear for r in dialog._rows
                    if r.clear.isVisible() and r.clear.isDefault()]
        assert defaults == []
    finally:
        _teardown(dialog)


@pytest.mark.parametrize('kind', ('conic', 'parabola'))
def test_refit_keeps_a_caret_without_selection(window, qapp, monkeypatch,
                                               kind):
    _require_api()
    dialog, row = _unlinked(window, qapp, monkeypatch, kind, '26px', 533)
    try:
        row.x.setText('12.5')
        row.x.setCursorPosition(2)
        assert not row.x.hasSelectedText()
        dialog._fit_to_font()
        _settle(qapp, 12)
        assert dialog.focusWidget() is row.x, type(dialog.focusWidget())
        assert not row.x.hasSelectedText()
        assert row.x.cursorPosition() == 2
    finally:
        _teardown(dialog)


@pytest.mark.parametrize('kind', ('conic', 'parabola'))
def test_refit_keeps_a_partial_x_selection(window, qapp, monkeypatch, kind):
    _require_api()
    dialog, row = _unlinked(window, qapp, monkeypatch, kind, '26px', 533)
    try:
        row.x.setText('12.5')
        row.x.setSelection(1, 2)
        assert row.x.selectedText() == '2.'
        dialog._fit_to_font()
        _settle(qapp, 12)
        _assert_partial_x(dialog, row, '12.5', '2.', 1)
    finally:
        _teardown(dialog)


def _assert_no_unlink_default(dialog):
    focused = dialog.focusWidget()
    for r in dialog._rows:
        if not r.clear.isVisible():
            continue
        assert focused is not r.clear, r.clear.text()
        assert not r.clear.hasFocus(), r.clear.text()
        assert not r.clear.isDefault(), r.clear.text()


def _assert_unlinked_x_selected(dialog, row):
    assert dialog.focusWidget() is row.x, type(dialog.focusWidget())
    assert row.x.text()
    assert row.x.selectedText() == row.x.text(), (
        row.x.selectedText(), row.x.text())
    _assert_no_unlink_default(dialog)


def _assert_partial_x(dialog, row, text, selected, start):
    assert dialog.focusWidget() is row.x, type(dialog.focusWidget())
    assert row.x.text() == text, row.x.text()
    assert row.x.selectedText() == selected, (
        row.x.selectedText(), row.x.selectionStart())
    assert row.x.selectionStart() == start
    _assert_no_unlink_default(dialog)


@pytest.mark.parametrize('kind', ('conic', 'parabola'))
def test_live_font_cycle_keeps_the_unlinked_x_selected(
        window, qapp, monkeypatch, kind):
    """Live qapp.setFont + stylesheet 13→26→13, not a direct _fit_to_font."""
    _require_api()
    dialog, row = _unlinked(window, qapp, monkeypatch, kind, '13px', 0)
    try:
        _assert_unlinked_x_selected(dialog, row)
        _chrome(qapp, '26px')
        _settle(qapp, 12)
        _assert_unlinked_x_selected(dialog, row)
        _chrome(qapp, '13px')
        _settle(qapp, 12)
        _assert_unlinked_x_selected(dialog, row)
    finally:
        _teardown(dialog)


@pytest.mark.parametrize('kind', ('conic', 'parabola'))
def test_live_font_cycle_keeps_a_partial_x_selection(
        window, qapp, monkeypatch, kind):
    """'2.' inside '12.5' survives a live 13→26→13 chrome change."""
    _require_api()
    dialog, row = _unlinked(window, qapp, monkeypatch, kind, '13px', 0)
    try:
        row.x.setText('12.5')
        row.x.setSelection(1, 2)
        _assert_partial_x(dialog, row, '12.5', '2.', 1)
        _chrome(qapp, '26px')
        _settle(qapp, 12)
        _assert_partial_x(dialog, row, '12.5', '2.', 1)
        _chrome(qapp, '13px')
        _settle(qapp, 12)
        _assert_partial_x(dialog, row, '12.5', '2.', 1)
    finally:
        _teardown(dialog)
