"""
tests/test_ui_l39_bolt_driven_followups.py
==========================================
Ctrl+K Bolt…: #4248 UI review follow-ups.

FU-1: a near-but-different retype of the carried length ('20.5' or
'20.0001' after a carried '20') is the user's value and stays put across
the next hole change, so ``_same_length`` must compare exactly, not
within a tolerance. FU-3: a live theme switch with a hole matched
re-inks the locked Spec and Hand fields in the new palette's driven
colour at once, not at the next hole change. Offscreen, no display
marker, no pixel pins.
"""

from __future__ import annotations

import os
from types import SimpleNamespace

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_editor_qt  # noqa: E402

require_editor_qt()

from PyQt6.QtGui import QPalette  # noqa: E402

from kenforma.ui.theme import (  # noqa: E402
    PALETTE_A,
    PALETTE_B,
    resolve_theme,
    set_current_theme,
)

from .test_ui_l39_bolt_match_hole_drives import (  # noqa: E402,F401
    _close,
    _open,
    part,
    qapp,
)

pytestmark = pytest.mark.xdist_group('app_chrome')


def _ink(widget):
    pal = widget.palette()
    return pal.color(QPalette.ColorGroup.Disabled,
                     QPalette.ColorRole.Text).name().upper()


@pytest.mark.parametrize('typed', ['20.5', '20.0001', '19.9999'])
def test_a_near_retype_of_the_carried_length_stays_typed(qapp, part, typed):
    dialog = _open(qapp, part)
    try:
        dialog.set_hole('TapA')
        qapp.processEvents()
        assert dialog.length_text() == '20'
        dialog.set_length(typed)
        qapp.processEvents()
        dialog.set_hole('TapB')
        qapp.processEvents()
        assert dialog.length_text() == typed
    finally:
        _close(dialog)


def test_the_two_palettes_use_different_driven_inks():
    assert (resolve_theme(PALETTE_A).dimension_driven.upper()
            != resolve_theme(PALETTE_B).dimension_driven.upper())


@pytest.mark.parametrize('start,switch', [(PALETTE_A, PALETTE_B),
                                          (PALETTE_B, PALETTE_A)])
def test_a_live_theme_switch_re_inks_the_locked_fields(
        qapp, part, start, switch):
    set_current_theme(start, settings=None)
    try:
        host = SimpleNamespace(_selected_feature_name='TapB',
                               _selected_feature_names=('TapB',))
        dialog = _open(qapp, part, host)
        try:
            assert dialog.selected_hole() == 'TapB'
            before = resolve_theme(start).dimension_driven.upper()
            assert _ink(dialog._hand) == before
            set_current_theme(switch, settings=None)
            qapp.processEvents()
            after = resolve_theme(switch).dimension_driven.upper()
            assert _ink(dialog._spec.lineEdit()) == after
            assert _ink(dialog._hand) == after
            assert after.lower() in dialog._hand.styleSheet().lower()
        finally:
            _close(dialog)
    finally:
        set_current_theme(PALETTE_A, settings=None)


def test_a_live_theme_switch_leaves_unlocked_fields_unstyled(qapp, part):
    set_current_theme(PALETTE_A, settings=None)
    try:
        dialog = _open(qapp, part)
        try:
            assert dialog.selected_hole() == ''
            set_current_theme(PALETTE_B, settings=None)
            qapp.processEvents()
            assert dialog._spec.styleSheet() == ''
            assert dialog._hand.styleSheet() == ''
        finally:
            _close(dialog)
    finally:
        set_current_theme(PALETTE_A, settings=None)
