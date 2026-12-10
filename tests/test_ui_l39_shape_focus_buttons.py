"""l39_326: a live font change keeps focus on OK or Cancel (#4327 UXC MED).

Two causes, both measured:

1. QDialogButtonBox answers every StyleChange (each live font change
   restyles the app, and _apply_chrome restyles the dialog) by hiding and
   re-showing its standard buttons. A hidden focus widget passes focus on
   (FocusOut, TabFocusReason) to the next widget in the chain: a row's
   Unlink or a field such as End distance. QApplication.setStyleSheet
   reaches widgets in hash order, so when the box is restyled before the
   dialog, that hop lands before the dialog's FontChange snapshot. On main
   UXC r754_ already saw 7 of 16 cells end on a field. ClearDialogBase now
   installs _KeepButtonFocus on OK and Cancel: when the button that lost
   focus shows again and focus is still where Qt's hop put it (or nowhere),
   focus goes back to that button. A user's own move is never undone.
2. #4327 (l39_314) held a row's Unlink but not OK / Cancel, so with focus
   on OK or Cancel the posted ShapeDialog._fit_to_font re-snapshotted
   after the relayout had moved focus to the first Unlink: Space unlinked
   that row (UXC r754_: 12 of 16 cells; parabola Cancel 26-13-26 ended
   with no focus). ShapeDialog now holds any focused child for focus only
   (no selection), and the posted font fit never re-snapshots.

The ShapeDialog hold alone was not enough: with only (2), two
sequential runs of the 8 DPI 96 live cells failed 2 and 3 of 8, and a
32-cell loop (4 repeats per DPI 96 cell) failed 10 of 32, all through the
box hop. With both, 64 of 64 loop cells pass, and the live and hold pins
pass in 3 of 3 runs at -n 4.

_put_focus_back(None) is a no-op in ShapeDialog and in ClearDialogBase
(a latent TypeError; no shipped caller passes None).

Mutants this file kills:
B1  ShapeDialog._held_focus holds only Unlink again     held pins, live cells
B2  posted font fit re-snapshots _held_focus()          re-snapshot pin
N1  ShapeDialog._put_focus_back(None) guard dropped      none pins
N2  ClearDialogBase._put_focus_back(None) guard dropped  none pins
G1  _KeepButtonFocus not installed                      box pins (6 of 6)
G2  guard restores even after the user moved focus      guard pin, moved
G3  any button's Show consumes the hop                  box pins, cancel
G4  guard also undoes a Tab off a visible button        guard pin, tabbed
D12 stray Unlink default kept after a put-back          default pins

Unlink trips: a live 13-26-13 trip that starts on each row's Unlink
keeps that Unlink (main does too); Space unlinks that row only.

Focus is read from dialog.focusWidget() (the window's own focus child)
and keys go straight to the widget, never QApplication.focusWidget(), so
the pins do not depend on which window is active on a shared display.
"""
from __future__ import annotations

import pytest

from tests.test_ui_l39_conic import (  # noqa: F401
    _chrome, _open, _pick, _require_api, _settle, _sketch, _teardown,
    qapp, window,
)
from tests.test_ui_l39_face_moves_font_refit import (
    _process_dpi,
    _relaunch_at_dpi,
)


def _spies(dialog):
    n = {'ok': 0, 'unlink': 0, 'accepted': 0, 'rejected': 0}

    def bump(key):
        return lambda *_: n.__setitem__(key, n[key] + 1)

    dialog._ok.clicked.connect(bump('ok'))
    for row in dialog._rows:
        btn = getattr(row, 'clear', None)
        if btn is not None:
            btn.clicked.connect(bump('unlink'))
    dialog.accepted.connect(bump('accepted'))
    dialog.rejected.connect(bump('rejected'))
    return n


def _named(widget):
    if widget is None:
        return None
    text = getattr(widget, 'text', lambda: '')()
    return (type(widget).__name__, text, widget.accessibleName())


def _opened(window, qapp, monkeypatch, kind, font_spec, dpi):
    """The dialog at font_spec; at DPI 144 on a 533 screen, parked at
    the bottom-right corner (as in UXC r754_)."""
    from PyQt6.QtCore import QRect
    from PyQt6.QtGui import QScreen
    if dpi == 144:
        monkeypatch.setattr(
            QScreen, 'availableGeometry',
            lambda self: QRect(0, 0, 533, 533))
    _chrome(qapp, font_spec)
    _sketch(window, qapp)
    _pick(window, qapp, 'C', 'A', 'B')
    dialog = _open(window, qapp, kind)
    if dpi == 144:
        frame = dialog.frameGeometry()
        dialog.move(max(0, 533 - frame.width()), max(0, 533 - frame.height()))
    dialog.activateWindow()
    _settle(qapp, 4)
    return dialog


@pytest.mark.parametrize('dpi', (96, 144))
@pytest.mark.parametrize('trip', ('13-26-13', '26-13-26'))
@pytest.mark.parametrize('kind', ('conic', 'parabola'))
@pytest.mark.parametrize('button', ('ok', 'cancel'))
def test_live_font_cycle_keeps_focus_on_ok_or_cancel(
        window, qapp, monkeypatch, request, button, kind, trip, dpi):
    """Focus stays on OK / Cancel; Space then applies / cancels and never
    unlinks a row (#4327 UXC MED, parabola Cancel 26-13-26 LOW)."""
    if _process_dpi() != dpi:
        _relaunch_at_dpi(dpi, request.node.nodeid)
        return
    _require_api()
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    specs = [s + 'px' for s in trip.split('-')]
    dialog = _opened(window, qapp, monkeypatch, kind, specs[0], dpi)
    try:
        target = dialog._ok if button == 'ok' else dialog._cancel
        assert target.isEnabled()
        target.setFocus()
        _settle(qapp, 4)
        assert dialog.focusWidget() is target
        for spec in specs[1:]:
            _chrome(qapp, spec)
            _settle(qapp, 12)
            fw = dialog.focusWidget()
            assert fw is target, (spec, _named(fw))
        n = _spies(dialog)
        QTest.keyClick(dialog.focusWidget(), Qt.Key.Key_Space)
        _settle(qapp, 4)
        assert n['unlink'] == 0, n
        if button == 'ok':
            assert (n['ok'], n['accepted'], n['rejected']) == (1, 1, 0), n
        else:
            assert (n['ok'], n['accepted'], n['rejected']) == (0, 0, 1), n
    finally:
        _teardown(dialog)


@pytest.mark.parametrize('kind', ('conic', 'parabola'))
def test_posted_font_fit_does_not_resnapshot(window, qapp, monkeypatch, kind):
    """With no pre-change stash, the posted font fit restores nothing: a
    snapshot taken then sees where the relayout moved focus (kills B2)."""
    _require_api()
    dialog = _opened(window, qapp, monkeypatch, kind, '13px', 96)
    try:
        row = next(r for r in dialog._rows if r.clear.isVisible())
        row.clear.setFocus()
        _settle(qapp, 4)
        assert dialog.focusWidget() is row.clear
        seen = []
        real = dialog._restore_focus

        def spy(held):
            seen.append(held)
            return real(held)

        monkeypatch.setattr(dialog, '_restore_focus', spy)
        dialog._held_across_font = None
        dialog._font_fit_pending = True
        dialog._fit_to_font()
        assert seen == [None], [_named(h[0]) if h else h for h in seen]
    finally:
        _teardown(dialog)


@pytest.mark.parametrize('kind', ('conic', 'parabola'))
def test_put_focus_back_none_is_a_no_op(window, qapp, monkeypatch, kind):
    """No shipped caller passes None; if one ever does, nothing moves and
    nothing raises (kills N1, N2)."""
    _require_api()
    from kenforma.ui.product_clear_dialog_base import ClearDialogBase
    dialog = _opened(window, qapp, monkeypatch, kind, '13px', 96)
    try:
        dialog._ok.setFocus()
        _settle(qapp, 4)
        dialog._put_focus_back(None)
        ClearDialogBase._put_focus_back(dialog, None)
        _settle(qapp, 4)
        assert dialog.focusWidget() is dialog._ok
    finally:
        _teardown(dialog)


@pytest.mark.parametrize('kind', ('conic', 'parabola'))
@pytest.mark.parametrize('button', ('ok', 'cancel'))
def test_held_focus_holds_ok_and_cancel_for_focus_only(
        window, qapp, monkeypatch, button, kind):
    """The pre-refit stash holds OK / Cancel, focus only, no selection
    (kills B1)."""
    _require_api()
    dialog = _opened(window, qapp, monkeypatch, kind, '13px', 96)
    try:
        target = dialog._ok if button == 'ok' else dialog._cancel
        target.setFocus()
        _settle(qapp, 4)
        assert dialog.focusWidget() is target
        assert dialog._held_focus() == (target, None, 0, None)
    finally:
        _teardown(dialog)

def _bare(qapp):
    """A bare ClearDialogBase: a line edit, then the shared OK / Cancel."""
    from PyQt6.QtWidgets import QLineEdit
    from kenforma.ui.product_clear_dialog_base import ClearDialogBase
    dialog = ClearDialogBase()
    root = dialog._root_layout()
    dialog._edit = QLineEdit('1.0')
    root.addWidget(dialog._edit)
    dialog._edit2 = QLineEdit('2.0')
    root.addWidget(dialog._edit2)
    dialog._install_buttons(root)
    dialog.show()
    dialog.activateWindow()
    _settle(qapp, 4)
    return dialog


def _restyle_box(dialog):
    """What QApplication.setStyleSheet does to the button box when it
    reaches it before (or after) the dialog: one StyleChange."""
    from PyQt6.QtCore import QEvent
    from PyQt6.QtWidgets import QApplication
    QApplication.sendEvent(dialog._buttons, QEvent(QEvent.Type.StyleChange))


@pytest.mark.parametrize('kind', ('base', 'conic', 'parabola'))
@pytest.mark.parametrize('button', ('ok', 'cancel'))
def test_box_style_change_keeps_button_focus(
        window, qapp, monkeypatch, button, kind):
    """The button box hides and re-shows OK / Cancel on StyleChange; the
    focused one gets focus back on its own Show (kills G1, G3)."""
    _require_api()
    if kind == 'base':
        dialog = _bare(qapp)
    else:
        dialog = _opened(window, qapp, monkeypatch, kind, '13px', 96)
    try:
        target = dialog._ok if button == 'ok' else dialog._cancel
        target.setFocus()
        _settle(qapp, 4)
        assert dialog.focusWidget() is target
        _restyle_box(dialog)
        assert dialog.focusWidget() is target, _named(dialog.focusWidget())
        _settle(qapp, 4)
        assert dialog.focusWidget() is target, _named(dialog.focusWidget())
    finally:
        _teardown(dialog)


@pytest.mark.parametrize('case', ('moved', 'tabbed'))
def test_button_guard_leaves_user_focus_alone(qapp, case):
    """Only a hop Qt made while hiding the button is undone, and only
    while focus is still where the hop put it.

    moved (kills G2): the whole box hides (OK's focus hops to the first
    field), the user then focuses the second field, and the box shows
    again: focus stays on the second field.
    tabbed (kills G4): a Tab off a visible Cancel is the user's own move,
    so a later box restyle leaves focus on the field.
    """
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    dialog = _bare(qapp)
    try:
        if case == 'moved':
            dialog._ok.setFocus()
            _settle(qapp, 4)
            dialog._buttons.hide()
            assert dialog.focusWidget() is dialog._edit
            dialog._edit2.setFocus()
            dialog._buttons.show()
            want = dialog._edit2
        else:
            dialog._cancel.setFocus()
            _settle(qapp, 4)
            QTest.keyClick(dialog._cancel, Qt.Key.Key_Tab)
            assert dialog.focusWidget() is dialog._edit
            _restyle_box(dialog)
            want = dialog._edit
        _settle(qapp, 4)
        assert dialog.focusWidget() is want, _named(dialog.focusWidget())
    finally:
        _teardown(dialog)


_UNLINK_CELLS = [('conic', 0), ('conic', 1), ('conic', 2),
                 ('parabola', 0), ('parabola', 1)]


@pytest.mark.parametrize('dpi', (96, 144))
@pytest.mark.parametrize('kind,index', _UNLINK_CELLS)
def test_live_font_cycle_keeps_focus_on_each_unlink(
        window, qapp, monkeypatch, request, kind, index, dpi):
    """A live 13-26-13 trip that starts on a row's Unlink ends on that
    Unlink, and Space unlinks that row only (main holds Unlink too)."""
    if _process_dpi() != dpi:
        _relaunch_at_dpi(dpi, request.node.nodeid)
        return
    _require_api()
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    dialog = _opened(window, qapp, monkeypatch, kind, '13px', dpi)
    try:
        target = dialog._rows[index].clear
        assert target.isVisible() and target.isEnabled()
        target.setFocus()
        _settle(qapp, 4)
        assert dialog.focusWidget() is target
        for spec in ('26px', '13px'):
            _chrome(qapp, spec)
            _settle(qapp, 12)
            fw = dialog.focusWidget()
            assert fw is target, (spec, _named(fw))
        hits = []
        for i, row in enumerate(dialog._rows):
            row.clear.clicked.connect(lambda *_, i=i: hits.append(i))
        n = _spies(dialog)
        QTest.keyClick(target, Qt.Key.Key_Space)
        _settle(qapp, 4)
        assert hits == [index], hits
        assert (n['ok'], n['accepted'], n['rejected']) == (0, 0, 0), n
    finally:
        _teardown(dialog)


@pytest.mark.parametrize('kind', ('conic', 'parabola'))
@pytest.mark.parametrize('held', ('ok', 'unlink'))
def test_put_focus_back_clears_stray_unlink_defaults(
        window, qapp, monkeypatch, kind, held):
    """A focus hop through an Unlink (autoDefault) can leave it the
    default button, so Enter in a field would unlink that row. Putting
    focus back clears every other visible Unlink's default (kills D12,
    the #4327 FU that only a timing-dependent cell caught)."""
    _require_api()
    dialog = _opened(window, qapp, monkeypatch, kind, '13px', 96)
    try:
        unlinks = [r.clear for r in dialog._rows if r.clear.isVisible()]
        assert len(unlinks) >= 2
        for btn in unlinks:
            btn.setDefault(True)
        widget = dialog._ok if held == 'ok' else unlinks[0]
        dialog._put_focus_back((widget, None, 0, None))
        _settle(qapp, 4)
        others = [b for b in unlinks if b is not widget]
        assert [b.isDefault() for b in others] == [False] * len(others)
    finally:
        _teardown(dialog)
