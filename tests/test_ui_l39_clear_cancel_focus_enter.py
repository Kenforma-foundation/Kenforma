"""l39_332: a live font change keeps Cancel focused, so Enter cancels.

#4341 QA2 FU-4 (HIGH, pre-existing on main): in Helix, Mounting Boss and
Replace Face, a Cancel start followed by a live 13-26-13 font trip ended
with no focus. The 26->13 shrink in ClearDialogBase._relayout_for_font
clearFocus()es Cancel (so a refit paints like a fresh open), and
_held_focus skipped every push button, so nothing put Cancel back.
default_ok stays True, so Enter then pressed OK: ok=1, accepted=1, a
wrong write from a Cancel start. Space did nothing (UXC r776_ MED, FU-2).

ClearDialogBase._held_focus now holds OK and Cancel for focus only (no
selection). The changeEvent stash and the Helix / Mounting Boss posted
_fit_after_font both put it back, so Cancel keeps focus, stays the
autoDefault target, and Enter or Space cancels. Other push buttons are
still not held (a row's Unlink is ShapeDialog's own hold).

FU-1 (UI r775_ MED): _KeepButtonFocus reaches every _install_buttons
dialog but was pinned only on base / Conic / Parabola. The Cancel and OK
cells below run on every _install_buttons call site: the 17 dialogs in
DIALOGS (16 product dialogs plus the ComboClearDialog base path).
FU-3 (UXC r776_ LOW): a start on a visible combo is pinned on Helix and
Mounting Boss (focus stays on the combo after the trip).

Mutants this file kills:
H1  _held_focus skips OK / Cancel again (main)        cancel cells
H2  _held_focus holds Cancel but not OK                ok cells (13-26-13)
H3  _held_focus holds every push button                other-button pin
K1  _KeepButtonFocus not installed                     cancel/ok cells

Focus is read from dialog.focusWidget() and keys go to that widget, never
QApplication.focusWidget(). Offscreen.
"""
from __future__ import annotations

import pytest

from . import test_ui_l39_clear_dialog_font as CF
from . import test_ui_l39_helix as H
from . import test_ui_l39_mounting_boss as MB
from . import test_ui_l39_replace_face_standing_pins as RF
from .test_ui_l39_conic import qapp, window  # noqa: F401
from .test_ui_l39_replace_face_standing_pins import no_occ_walk  # noqa: F401


@pytest.fixture(autouse=True)
def _exec_shows(monkeypatch):
    """open_linked / open_sketch_pattern exec(); show instead (as their
    own window fixtures do)."""
    from PyQt6.QtWidgets import QDialog
    monkeypatch.setattr(QDialog, 'exec', lambda self: (self.show(), 0)[1])


_chrome = RF._chrome


def _settle(qapp, n=5):
    from PyQt6.QtTest import QTest
    for _ in range(max(n, 5)):
        QTest.qWait(30)


def _consumer(name):
    build = dict(CF.CONSUMERS)[name]

    def opener(window, qapp, request):
        dialog = build()
        dialog.show()
        _settle(qapp)
        return dialog
    return opener


def _module_opener(module_name, fn, *args):
    def opener(window, qapp, request):
        import importlib
        mod = importlib.import_module(f'tests.{module_name}')
        return getattr(mod, fn)(window, qapp, *args)
    return opener


def _replace(window, qapp, request):
    return RF._open(window, qapp, picks=('Box.top',))


def _conic(window, qapp, request):
    from . import test_ui_l39_conic as C
    C._sketch(window, qapp)
    C._pick(window, qapp, 'C', 'A', 'B')
    return C._open(window, qapp)


def _sketch_pattern(window, qapp, request):
    from . import test_ui_l39_sketch_pattern as SP
    by = SP._sit(window, qapp)
    SP._pick(window, by, 'L1', 'C1', 'CL')
    return SP._open(window, qapp)


def _linked_curves(window, qapp, request):
    from . import test_ui_l39_linked_curves as LC
    LC._stub_preview(request.getfixturevalue('monkeypatch'))
    LC._sit_used(window, qapp)
    return LC._open(window, qapp)


def _path_mate(window, qapp, request):
    from . import test_ui_l39_path_mate as PM
    PM._stub_edges(request.getfixturevalue('monkeypatch'))
    dest, _source = PM._write_stack(request.getfixturevalue('tmp_path'))
    PM._load_assembly(window, qapp, dest)
    return PM._open_dialog(window, qapp)


DIALOGS = (
    ('helix', lambda w, q, r: H._open_dialog(w, q)),
    ('mounting_boss', lambda w, q, r: MB._open_dialog(w, q)),
    ('replace_face', _replace),
    ('clear_tolerance', _consumer('Clear Tolerance')),
    ('clear_datum', _consumer('Clear Datum')),
    ('inside_mate', _consumer('Inside Mate')),
    ('component_linear_pattern', _consumer('Component Linear Pattern')),
    ('component_circular_pattern', _consumer('Component Circular Pattern')),
    ('combo_clear_base', _consumer('Fix Component')),
    ('thread_bolt', _module_opener('test_ui_l39_thread_bolt', '_open_dialog')),
    ('vent', _module_opener('test_ui_l39_vent', '_open_dialog')),
    ('path_mate', _path_mate),
    ('symmetric_mate',
     _module_opener('test_ui_l39_symmetric_mate', '_open_dialog')),
    ('width_mate', _module_opener('test_ui_l39_width_mate', '_open_dialog')),
    ('sketch_pattern', _sketch_pattern),
    ('linked_curves', _linked_curves),
    ('conic', _conic),
)


# OK is disabled at open until a pick / value is valid; their OK cells
# would start on a disabled button, so they run Cancel only.
OK_OFF_AT_OPEN = frozenset((
    'clear_tolerance', 'clear_datum', 'inside_mate',
    'component_linear_pattern', 'component_circular_pattern',
    'path_mate', 'symmetric_mate', 'width_mate',
))
CELLS = tuple(
    (name, build, button)
    for name, build in DIALOGS
    for button in ('ok', 'cancel')
    if not (button == 'ok' and name in OK_OFF_AT_OPEN))


def _named(widget):
    if widget is None:
        return None
    text = getattr(widget, 'text', lambda: '')()
    return (type(widget).__name__, text, widget.accessibleName())


def _spies(dialog):
    n = {'ok': 0, 'cancel': 0, 'accepted': 0, 'rejected': 0}

    def bump(key):
        return lambda *_: n.__setitem__(key, n[key] + 1)

    dialog._ok.clicked.connect(bump('ok'))
    dialog._cancel.clicked.connect(bump('cancel'))
    dialog.accepted.connect(bump('accepted'))
    dialog.rejected.connect(bump('rejected'))
    return n


def _trip(qapp, dialog, target, trip):
    specs = [s + 'px' for s in trip.split('-')]
    _chrome(qapp, specs[0])
    _settle(qapp, 6)
    dialog.activateWindow()
    target.setFocus()
    _settle(qapp, 4)
    assert dialog.focusWidget() is target, _named(dialog.focusWidget())
    for spec in specs[1:]:
        _chrome(qapp, spec)
        _settle(qapp, 12)
        fw = dialog.focusWidget()
        assert fw is target, (spec, _named(fw))


def _close(dialog, qapp):
    try:
        if dialog.isVisible():
            dialog.reject()
    finally:
        RF._teardown(dialog)
        _chrome(qapp, '13px')


@pytest.mark.parametrize('name,build', DIALOGS, ids=[d[0] for d in DIALOGS])
@pytest.mark.parametrize('key', ('enter', 'space'))
def test_cancel_start_keeps_cancel_and_the_key_cancels(
        window, qapp, no_occ_walk, request, name, build, key):
    """FU-4 / FU-2 / FU-1: Cancel keeps focus across 13-26-13; Enter or
    Space cancels and never presses OK."""
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    _chrome(qapp, '13px')
    dialog = build(window, qapp, request)
    try:
        _trip(qapp, dialog, dialog._cancel, '13-26-13')
        n = _spies(dialog)
        QTest.keyClick(
            dialog.focusWidget(),
            Qt.Key.Key_Return if key == 'enter' else Qt.Key.Key_Space)
        _settle(qapp, 4)
        assert (n['ok'], n['accepted']) == (0, 0), n
        assert (n['cancel'], n['rejected']) == (1, 1), n
        assert not dialog.isVisible()
    finally:
        _close(dialog, qapp)


@pytest.mark.parametrize('name,build,button', CELLS,
                         ids=[f'{c[0]}-{c[2]}' for c in CELLS])
@pytest.mark.parametrize('trip', ('13-26-13', '26-13-26'))
def test_live_trip_keeps_ok_or_cancel_focused(
        window, qapp, no_occ_walk, request, name, build, button, trip):
    """FU-1: every _install_buttons dialog keeps OK / Cancel across a live
    font trip either way (no key is pressed, so OK never writes)."""
    dialog = build(window, qapp, request)
    try:
        target = dialog._ok if button == 'ok' else dialog._cancel
        assert target.isEnabled(), (name, button)
        _trip(qapp, dialog, target, trip)
    finally:
        _close(dialog, qapp)


COMBO_STARTS = (
    ('helix', lambda w, q, r: H._open_dialog(w, q), '_circle'),
    ('mounting_boss', lambda w, q, r: MB._open_dialog(w, q), '_face'),
)


@pytest.mark.parametrize('name,build,attr', COMBO_STARTS,
                         ids=[c[0] for c in COMBO_STARTS])
def test_combo_start_keeps_the_combo(
        window, qapp, no_occ_walk, request, name, build, attr):
    """FU-3: a visible combo start keeps the combo (main does too)."""
    dialog = build(window, qapp, request)
    try:
        combo = getattr(dialog, attr)
        assert combo.isVisible()
        _trip(qapp, dialog, combo, '13-26-13')
    finally:
        _close(dialog, qapp)


def test_held_focus_holds_ok_and_cancel_only(window, qapp, no_occ_walk):
    """H3: OK and Cancel are held for focus only; any other push button
    is still not held."""
    from PyQt6.QtWidgets import QPushButton
    dialog = H._open_dialog(window, qapp)
    try:
        dialog.activateWindow()
        for button in (dialog._ok, dialog._cancel):
            button.setFocus()
            _settle(qapp, 4)
            assert dialog._held_focus() == (button, None, 0, None)
        other = QPushButton('Other', dialog)
        other.show()
        other.setFocus()
        _settle(qapp, 4)
        assert dialog.focusWidget() is other
        assert dialog._held_focus() is None
        other.deleteLater()
    finally:
        _close(dialog, qapp)
