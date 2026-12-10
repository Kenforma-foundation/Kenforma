"""
tests/test_ui_l39_disabled_button_ink.py
========================================
A disabled push button looks disabled (UXC #4108 M1, app-wide).

``application_stylesheet()`` styled every push button through the
``QWidget`` rule only, so a disabled OK kept the live label ink
(#E8F0FA on Futuristic Blue, delta 0) and read as pressable. A
``QPushButton:disabled`` block now gives it the muted ink that disabled
menu items already use, on the flat panel surface with the hairline
border colour, in both palettes, from existing tokens only. The enabled
button is unchanged, the size hint does not move when the state flips,
and a button first polished while disabled keeps the enabled size.
Colours are read from the widget palette that the stylesheet configures
(no rendering). Offscreen.

=====  ==========================================  ===========================
id     mutant (kenforma/ui/app.py)                 killed by
=====  ==========================================  ===========================
D1     no QPushButton:disabled block (= main)      every test but the size ones
D2     disabled ink = live text                    ``test_disabled_*_ink*``
D3     surface not the panel token                 ``test_disabled_surface_*``
D4     rule on QPushButton (all states)            ``test_enabled_button_*``
D5     ``border: 1px solid`` shorthand back        ``test_first_polish_disabled_*``
=====  ==========================================  ===========================
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtGui import QColor, QPalette                   # noqa: E402
from PyQt6.QtWidgets import (                              # noqa: E402
    QApplication, QDialog, QDialogButtonBox, QPushButton, QVBoxLayout,
)

from kenforma.ui.app import application_stylesheet          # noqa: E402
from kenforma.ui.theme import THEMES, chrome_tokens          # noqa: E402

#: one key per distinct palette (THEMES also maps labels / aliases).
_SEEN, PALETTE_KEYS = set(), []
for _key, _theme in THEMES.items():
    if id(_theme) not in _SEEN:
        _SEEN.add(id(_theme))
        PALETTE_KEYS.append(_key)

ROLE_INK = QPalette.ColorRole.ButtonText
ROLE_BG = QPalette.ColorRole.Button
DISABLED = QPalette.ColorGroup.Disabled
ACTIVE = QPalette.ColorGroup.Active


@pytest.fixture(scope='module')
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(params=PALETTE_KEYS)
def theme(request, qapp):
    before = qapp.styleSheet()
    t = THEMES[request.param]
    qapp.setStyleSheet(application_stylesheet(t))
    yield t
    qapp.setStyleSheet(before)


def _button(qapp, enabled):
    b = QPushButton('OK')
    b.setEnabled(enabled)
    b.show()
    qapp.processEvents()
    b.ensurePolished()
    return b


def _first_polish_disabled_then_enable(qapp):
    """Build 'OK' disabled, show and polish, then enable (UXC #4112 H1).

    adjustSize() realises the disabled hint the way a layout would, so a
    collapsed first polish cannot hide behind a later sizeHint recovery.
    """
    b = QPushButton('OK')
    b.setEnabled(False)
    b.show()
    qapp.processEvents()
    b.ensurePolished()
    b.adjustSize()
    qapp.processEvents()
    b.setEnabled(True)
    qapp.processEvents()
    b.ensurePolished()
    return b


def _close(*widgets):
    for w in widgets:
        w.close()
        w.deleteLater()


def _name(color: QColor) -> str:
    return color.name().lower()


def test_disabled_label_ink_differs_from_enabled(qapp, theme):
    live, dead = _button(qapp, True), _button(qapp, False)
    try:
        on = _name(live.palette().color(ACTIVE, ROLE_INK))
        off = _name(dead.palette().color(DISABLED, ROLE_INK))
        assert on != off, 'a disabled button keeps the live label ink'
    finally:
        _close(live, dead)


def test_disabled_ink_is_the_muted_token(qapp, theme):
    dead = _button(qapp, False)
    try:
        assert _name(dead.palette().color(DISABLED, ROLE_INK)) == \
            chrome_tokens(theme)['muted'].lower()
    finally:
        _close(dead)


def test_disabled_surface_is_the_button_token(qapp, theme):
    dead = _button(qapp, False)
    try:
        assert _name(dead.palette().color(DISABLED, ROLE_BG)) == \
            chrome_tokens(theme)['button_bg'].lower()
    finally:
        _close(dead)


def test_enabled_button_keeps_the_live_ink(qapp, theme):
    live = _button(qapp, True)
    try:
        assert _name(live.palette().color(ACTIVE, ROLE_INK)) == \
            chrome_tokens(theme)['text'].lower()
    finally:
        _close(live)


def test_disabling_does_not_move_the_size_hint(qapp, theme):
    b = _button(qapp, True)
    try:
        before = b.sizeHint()
        b.setEnabled(False)
        qapp.processEvents()
        assert b.sizeHint() == before
    finally:
        _close(b)


def test_dialog_ok_with_its_own_sheet_dims(qapp, theme):
    """A dialog sheet without button rules still gets the app rule."""
    dlg = QDialog()
    dlg.setStyleSheet('QDialog { color: white; } QLabel { color: white; }')
    box = QDialogButtonBox(
        QDialogButtonBox.StandardButton.Ok
        | QDialogButtonBox.StandardButton.Cancel)
    QVBoxLayout(dlg).addWidget(box)
    ok = box.button(QDialogButtonBox.StandardButton.Ok)
    ok.setEnabled(False)
    dlg.show()
    qapp.processEvents()
    try:
        assert _name(ok.palette().color(DISABLED, ROLE_INK)) == \
            chrome_tokens(theme)['muted'].lower()
    finally:
        _close(dlg)


def test_knit_surfaces_disabled_ok_dims(qapp):
    """The #4108 case: Knit Surfaces' OK with one surface ticked."""
    from kenforma.ui.product_knit_dialog import KnitSurfacesDialog
    from kenforma.ui.theme import current_theme
    from tests.test_ui_l16_knit import KnitHost, _teardown

    before = qapp.styleSheet()
    qapp.setStyleSheet(application_stylesheet())
    dlg = KnitSurfacesDialog(window=KnitHost())
    try:
        dlg.show()
        qapp.processEvents()
        dlg.set_ticked(['S1'])
        qapp.processEvents()
        assert dlg._ok.isEnabled() is False
        off = _name(dlg._ok.palette().color(DISABLED, ROLE_INK))
        dlg.set_ticked(['S1', 'S2'])
        qapp.processEvents()
        assert dlg._ok.isEnabled() is True
        on = _name(dlg._ok.palette().color(ACTIVE, ROLE_INK))
        assert off == chrome_tokens(current_theme())['muted'].lower()
        assert on != off
    finally:
        _teardown(dlg)
        qapp.setStyleSheet(before)


def test_first_polish_disabled_keeps_the_enabled_size_hint(qapp, theme):
    """A button first shown disabled must not collapse (UXC #4112 H1)."""
    recovered = _first_polish_disabled_then_enable(qapp)
    live = _button(qapp, True)
    live.adjustSize()
    qapp.processEvents()
    try:
        # sizeHint can recover after enable on r0 while the realised
        # size stays the 18x20 stub, so pin both.
        assert recovered.sizeHint() == live.sizeHint(), (
            recovered.sizeHint(), live.sizeHint())
        assert recovered.size() == live.size(), (
            recovered.size(), live.size())
    finally:
        _close(recovered, live)


def test_first_polish_disabled_keeps_the_enabled_size_hint_at_14pt(qapp, theme):
    """Same pin at a 14 pt app font (UXC #4112 H1)."""
    before = qapp.styleSheet()
    qapp.setStyleSheet(before + '\nQWidget { font-size: 14pt; }')
    recovered = live = None
    try:
        recovered = _first_polish_disabled_then_enable(qapp)
        live = _button(qapp, True)
        live.adjustSize()
        qapp.processEvents()
        assert recovered.sizeHint() == live.sizeHint(), (
            recovered.sizeHint(), live.sizeHint())
        assert recovered.size() == live.size(), (
            recovered.size(), live.size())
    finally:
        _close(*(w for w in (recovered, live) if w is not None))
        qapp.setStyleSheet(before)
