"""l39_314: a right-to-left selection keeps its direction across a refit.

#4317 UI review LOW FU: ShapeDialog._put_focus_back restored a held
selection with setSelection(start, length), which puts the caret at the
right end, so a selection made right-to-left came back left-to-right and
Shift+Arrow then moved the wrong end. FaceMovesDialog._restore_focus
(the #4161 wrap / unwrap) did the same. After #4324 the RTL restore
lives in ClearDialogBase._put_focus_back; ShapeDialog calls super() so
the deferred put-back still runs, then clears Unlink defaults. Face
Moves keeps the matching branch (it is not a ClearDialogBase subclass).

#4317 UXC LOW (mutant M3 survived): no pin said a refit must not restore
a field that is hidden or disabled by the time the put-back runs.

Mutants this file kills:
D1  base put-back always setSelection(start, length)      conic / rho pins
D2  face moves restore always setSelection(start, length) backward pin
D3  conic put-back drops the isVisible()/isEnabled() guard guard pins
D5  face moves restore always backward                    forward / all pins
D8  spin-box stash skips lineEdit()                       rho pins
U1  Unlink not held across a live font change             unlink pins
D9  ShapeDialog restore skips super() deferral            parabola deferral pin
"""
from __future__ import annotations

import pytest

from tests.test_ui_l39_conic import (  # noqa: F401
    _chrome, _open, _pick, _require_api, _settle, _sketch, _teardown,
    qapp, window,
)
from tests.test_ui_l39_conic_unlink_focus import _row, _unlinked
from tests.test_ui_l39_face_moves_font_refit import (
    _close as _close_moves,
    _open as _open_moves,
    _process_dpi,
    _relaunch_at_dpi,
)


def _assert_backward(field, text, selected, start):
    assert field.text() == text, field.text()
    assert field.selectedText() == selected, (
        field.selectedText(), field.selectionStart())
    assert field.selectionStart() == start
    assert field.cursorPosition() == start, (
        'a right-to-left selection came back left-to-right: caret %d, '
        'expected %d' % (field.cursorPosition(), start))


@pytest.mark.parametrize('dpi', (96, 144))
@pytest.mark.parametrize('trip', ('13-26-13', '26-13-26'))
@pytest.mark.parametrize('kind', ('conic', 'parabola'))
def test_live_font_cycle_keeps_focus_on_unlink(
        window, qapp, request, kind, trip, dpi):
    """A keyboard user on Unlink keeps it across a live font change; at
    DPI 144 a lost hold landed on OK (Space would apply)."""
    if _process_dpi() != dpi:
        _relaunch_at_dpi(dpi, request.node.nodeid)
        return
    _require_api()
    specs = [s + 'px' for s in trip.split('-')]
    _chrome(qapp, specs[0])
    _sketch(window, qapp)
    _pick(window, qapp, 'C', 'A', 'B')
    dialog = _open(window, qapp, kind)
    try:
        dialog.activateWindow()
        _settle(qapp, 4)
        row = _row(dialog)
        row.clear.setFocus()
        _settle(qapp, 4)
        assert dialog.focusWidget() is row.clear
        for spec in specs[1:]:
            _chrome(qapp, spec)
            _settle(qapp, 12)
            fw = dialog.focusWidget()
            assert fw is row.clear, (
                spec, type(fw).__name__, getattr(fw, 'text', lambda: '')())
    finally:
        _teardown(dialog)


def test_parabola_live_shrink_defers_put_back(
        window, qapp, monkeypatch, request):
    """Parabola at DPI 144 takes #4324's deferred put-back (kills D9)."""
    if _process_dpi() != 144:
        _relaunch_at_dpi(144, request.node.nodeid)
        return
    _require_api()
    dialog, row = _unlinked(window, qapp, monkeypatch, 'parabola', '26px', 533)
    try:
        row.x.setText('12.5')
        row.x.setSelection(3, -2)
        _assert_backward(row.x, '12.5', '2.', 1)
        n = {'n': 0}
        real = dialog._put_focus_back_later

        def wrapped():
            n['n'] += 1
            return real()

        dialog._put_focus_back_later = wrapped
        for spec in ('13px', '26px'):
            _chrome(qapp, spec)
            _settle(qapp, 12)
        assert n['n'] >= 1, n['n']
        assert dialog.focusWidget() is row.x, type(dialog.focusWidget())
        _assert_backward(row.x, '12.5', '2.', 1)
    finally:
        _teardown(dialog)


@pytest.mark.parametrize('kind', ('conic', 'parabola'))
def test_refit_keeps_a_backward_x_selection(window, qapp, monkeypatch, kind):
    _require_api()
    dialog, row = _unlinked(window, qapp, monkeypatch, kind, '26px', 533)
    try:
        row.x.setText('12.5')
        row.x.setSelection(3, -2)
        _assert_backward(row.x, '12.5', '2.', 1)
        dialog._fit_to_font()
        _settle(qapp, 12)
        assert dialog.focusWidget() is row.x, type(dialog.focusWidget())
        _assert_backward(row.x, '12.5', '2.', 1)
    finally:
        _teardown(dialog)


@pytest.mark.parametrize('kind', ('conic', 'parabola'))
def test_refit_keeps_a_forward_x_selection_forward(
        window, qapp, monkeypatch, kind):
    _require_api()
    dialog, row = _unlinked(window, qapp, monkeypatch, kind, '26px', 533)
    try:
        row.x.setText('12.5')
        row.x.setSelection(1, 2)
        dialog._fit_to_font()
        _settle(qapp, 12)
        assert row.x.selectedText() == '2.'
        assert row.x.selectionStart() == 1
        assert row.x.cursorPosition() == 3
    finally:
        _teardown(dialog)


@pytest.mark.parametrize('kind', ('conic', 'parabola'))
def test_live_font_cycle_keeps_a_backward_x_selection(
        window, qapp, monkeypatch, kind):
    """'2.' selected right-to-left inside '12.5' survives a live 13→26→13."""
    _require_api()
    dialog, row = _unlinked(window, qapp, monkeypatch, kind, '13px', 0)
    try:
        row.x.setText('12.5')
        row.x.setSelection(3, -2)
        _assert_backward(row.x, '12.5', '2.', 1)
        for spec in ('26px', '13px'):
            _chrome(qapp, spec)
            _settle(qapp, 12)
            assert dialog.focusWidget() is row.x, (
                spec, type(dialog.focusWidget()))
            _assert_backward(row.x, '12.5', '2.', 1)
    finally:
        _teardown(dialog)


@pytest.mark.parametrize('state', ('hidden', 'disabled'))
def test_put_back_skips_a_field_that_is_gone(
        window, qapp, monkeypatch, state):
    """A held field hidden or disabled before the put-back is left alone."""
    _require_api()
    dialog, row = _unlinked(window, qapp, monkeypatch, 'conic', '13px', 0)
    try:
        row.x.setText('12.5')
        row.x.setSelection(1, 2)
        held = dialog._held_focus()
        assert held is not None and held[0] is row.x
        assert held[1:] == (1, 2, 3)
        row.x.setCursorPosition(0)
        assert not row.x.hasSelectedText()
        if state == 'hidden':
            row.x.setVisible(False)
        else:
            row.x.setEnabled(False)
        _settle(qapp, 4)
        dialog._put_focus_back(held)
        _settle(qapp, 4)
        assert not row.x.hasSelectedText(), row.x.selectedText()
        assert row.x.cursorPosition() == 0
        assert dialog.focusWidget() is not row.x
    finally:
        _teardown(dialog)


def test_face_moves_wrap_keeps_a_backward_distance_selection(
        window, qapp, request):
    """At DPI 144 a live 13→26 wraps the body and 26→13 unwraps it."""
    _face_moves_wrap_keeps(
        window, qapp, request, lambda f: f.setSelection(4, -3),
        '2.25', '.25', 1, 1)


@pytest.mark.parametrize('kind', ('forward', 'all'))
def test_face_moves_wrap_keeps_a_distance_selection(
        window, qapp, request, kind):
    """Forward and select-all survive wrap; kills D5 (always backward)."""
    if kind == 'forward':
        apply, selected, start, caret = (
            lambda f: f.setSelection(1, 3), '.25', 1, 4)
    else:
        apply, selected, start, caret = (
            lambda f: f.selectAll(), '2.25', 0, 4)
    _face_moves_wrap_keeps(
        window, qapp, request, apply, '2.25', selected, start, caret)


def _face_moves_wrap_keeps(window, qapp, request, apply, text, selected,
                           start, caret):
    if _process_dpi() != 144:
        _relaunch_at_dpi(144, request.node.nodeid)
        return
    _chrome(qapp, '13px')
    dialog = _open_moves(window, qapp)
    try:
        field = dialog._distance
        field.setText(text)
        field.setFocus()
        apply(field)
        qapp.processEvents()
        assert field.text() == text, field.text()
        assert field.selectedText() == selected, field.selectedText()
        assert field.selectionStart() == start
        assert field.cursorPosition() == caret, (
            'selection direction flipped: caret %d, expected %d'
            % (field.cursorPosition(), caret))
        _chrome(qapp, '26px')
        assert getattr(dialog, '_body_scroll', None) is not None, (
            'live 13 px -> 26 px at DPI 144 must wrap a body scroller')
        assert field.hasFocus()
        assert field.selectedText() == selected, field.selectedText()
        assert field.selectionStart() == start
        assert field.cursorPosition() == caret, (
            'selection direction flipped: caret %d, expected %d'
            % (field.cursorPosition(), caret))
        _chrome(qapp, '13px')
        assert field.hasFocus()
        assert field.selectedText() == selected, field.selectedText()
        assert field.selectionStart() == start
        assert field.cursorPosition() == caret, (
            'selection direction flipped: caret %d, expected %d'
            % (field.cursorPosition(), caret))
    finally:
        _close_moves(dialog, qapp)


@pytest.mark.parametrize('palette_name', ('A', 'B'))
def test_rho_keeps_a_backward_selection_at_26px_144(
        window, qapp, request, palette_name):
    """Conic Rho '.5' selected right-to-left in '0.55' at 26 px / DPI 144."""
    if _process_dpi() != 144:
        _relaunch_at_dpi(144, request.node.nodeid)
        return
    from kenforma.ui.theme import PALETTE_A, PALETTE_B
    palette = PALETTE_A if palette_name == 'A' else PALETTE_B
    _require_api()
    _chrome(qapp, '26px', palette=palette)
    _sketch(window, qapp)
    dialog = _open(window, qapp, 'conic')
    try:
        rho = dialog._rho
        rho.setValue(0.55)
        _settle(qapp, 4)
        edit = rho.lineEdit()
        rho.setFocus()
        edit.setSelection(3, -2)
        _settle(qapp, 4)
        _assert_backward(edit, '0.55', '.5', 1)
        for spec in ('13px', '26px'):
            _chrome(qapp, spec, palette=palette)
            _settle(qapp, 12)
            edit = rho.lineEdit()
            fw = dialog.focusWidget()
            assert fw is rho or fw is edit, (spec, type(fw))
            _assert_backward(edit, '0.55', '.5', 1)
    finally:
        _teardown(dialog)
