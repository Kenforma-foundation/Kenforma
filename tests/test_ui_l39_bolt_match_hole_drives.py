"""
tests/test_ui_l39_bolt_match_hole_drives.py
===========================================
Ctrl+K Bolt…: Match hole drives the fields it fills (#4233 UXC F3, F4).

While a tapped hole is matched, Spec and Hand are locked with a tooltip
that names the hole, and Length follows the hole's thread depth until
the user types a length. Choosing the none row unlocks Spec and Hand
and puts back the default length if the user never typed one.

Imports of the new helpers are guarded so a pin without them fails by
assertion, not a collection error. Offscreen, no display marker, no
pixel pins.
"""

from __future__ import annotations

import os
from types import SimpleNamespace

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from kenforma.runner import KenformaRunner  # noqa: E402

from ._qt import require_editor_qt  # noqa: E402

require_editor_qt()

from PyQt6.QtCore import QEvent  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

try:
    from kenforma.ui.product_thread_bolt import NONE_HOLE_ITEM  # noqa: E402
    from kenforma.ui.product_thread_bolt_dialog import ThreadBoltDialog  # noqa: E402
    _DIALOG = True
except ImportError:                                # pragma: no cover
    NONE_HOLE_ITEM = ''
    ThreadBoltDialog = None
    _DIALOG = False

try:
    from kenforma.ui.product_thread_bolt import (  # noqa: E402
        hole_thread_depth,
        match_hole_driven_tip,
    )
    _HELPERS = True
except ImportError:
    hole_thread_depth = match_hole_driven_tip = None
    _HELPERS = False


HOST = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='plate',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane, name='Outline')
def outline(sk):
    zero = 0.0 * mm
    side = 60.0 * mm
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

outline()
part.extrude(outline, depth=20.0 * mm, name='Block')
part.thread_hole(
    plane=part.offset_plane(part.XY_plane, offset=20 * mm),
    center=(15 * mm, 15 * mm), spec='M6x1', depth=20 * mm,
    through=True, name='TapA')
part.thread_hole(
    plane=part.offset_plane(part.XY_plane, offset=20 * mm),
    center=(40 * mm, 40 * mm), spec='M10x1.5', depth=12 * mm,
    blind=True, hand='left', name='TapB')
"""


def _require_dialog():
    assert _DIALOG, 'Bolt dialog is missing on this pin'


def _require():
    _require_dialog()
    assert _HELPERS, 'hole_thread_depth / match_hole_driven_tip are missing'


def _names_hole(tip: str, hole: str) -> bool:
    return hole in tip and NONE_HOLE_ITEM in tip


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture(scope='module')
def part():
    result = KenformaRunner().run_source(HOST)
    assert result.success and result.part is not None, list(result.errors or [])
    return result.part


def _open(qapp, part, host=None):
    _require_dialog()
    dialog = ThreadBoltDialog(None, source=HOST, part=part, window=host)
    dialog.show()
    for _ in range(3):
        qapp.processEvents()
    return dialog


def _close(dialog):
    dialog.close()
    dialog.deleteLater()
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    QApplication.instance().processEvents()


def _driven(dialog):
    return (dialog._spec.isEnabled(), dialog._hand.isEnabled(),
            dialog._spec.toolTip(), dialog._hand.toolTip())


def test_helpers_read_depth_in_the_document_unit():
    _require()
    hole = SimpleNamespace(name='H', kind='cut_extrude',
                           params={'thread_depth_si': 0.012})
    bad = SimpleNamespace(name='B', kind='cut_extrude',
                          params={'thread_depth_si': 'x'})
    zero = SimpleNamespace(name='Z', kind='cut_extrude',
                           params={'thread_depth_si': 0.0})
    host = SimpleNamespace(_features=[hole, bad, zero])
    assert hole_thread_depth(host, 'H', 'mm') == pytest.approx(12.0)
    assert hole_thread_depth(host, 'H', 'cm') == pytest.approx(1.2)
    assert hole_thread_depth(host, 'B', 'mm') is None
    assert hole_thread_depth(host, 'Z', 'mm') is None
    assert hole_thread_depth(host, 'missing', 'mm') is None
    assert hole_thread_depth(None, 'H', 'mm') is None
    tip = match_hole_driven_tip('TapB')
    assert 'TapB' in tip and NONE_HOLE_ITEM in tip
    assert 'kenforma' not in tip.lower()


def test_tree_seeded_open_locks_spec_and_hand_and_carries_depth(qapp, part):
    host = SimpleNamespace(_selected_feature_name='TapB',
                           _selected_feature_names=('TapB',))
    dialog = _open(qapp, part, host)
    try:
        assert dialog.selected_hole() == 'TapB'
        assert dialog.spec_text() == 'M10'
        assert dialog.hand() == 'left'
        assert dialog.length_text() == '12'
        spec_on, hand_on, spec_tip, hand_tip = _driven(dialog)
        assert (spec_on, hand_on) == (False, False)
        assert spec_tip == hand_tip
        assert _names_hole(spec_tip, 'TapB'), spec_tip
        assert dialog._ok.isEnabled()
    finally:
        _close(dialog)


def test_plain_open_leaves_spec_and_hand_free(qapp, part):
    dialog = _open(qapp, part)
    try:
        assert dialog.selected_hole() == ''
        assert dialog.length_text() == '30'
        assert _driven(dialog) == (True, True, '', '')
    finally:
        _close(dialog)


def test_match_then_none_relocks_and_restores_default_length(qapp, part):
    dialog = _open(qapp, part)
    try:
        dialog.set_hole('TapA')
        qapp.processEvents()
        assert dialog.spec_text() == 'M6'
        assert dialog.length_text() == '20'
        assert _driven(dialog)[:2] == (False, False)
        assert _names_hole(dialog._spec.toolTip(), 'TapA')
        dialog.set_hole('TapB')
        qapp.processEvents()
        assert dialog.length_text() == '12'
        assert _names_hole(dialog._hand.toolTip(), 'TapB')
        dialog.set_hole('')
        qapp.processEvents()
        assert dialog.length_text() == '30'
        assert _driven(dialog) == (True, True, '', '')
        # Unlocking keeps the last matched spec and hand to edit from.
        assert dialog.spec_text() == 'M10'
        assert dialog.hand() == 'left'
    finally:
        _close(dialog)


def test_typed_length_survives_hole_changes(qapp, part):
    dialog = _open(qapp, part)
    try:
        dialog._length.setFocus()
        dialog.set_length('45')
        qapp.processEvents()
        for hole in ('TapA', 'TapB', ''):
            dialog.set_hole(hole)
            qapp.processEvents()
            assert dialog.length_text() == '45', hole
        assert dialog._ok.isEnabled()
    finally:
        _close(dialog)


def test_typing_back_the_carried_value_still_counts_as_untouched(qapp, part):
    dialog = _open(qapp, part)
    try:
        dialog.set_hole('TapA')
        qapp.processEvents()
        dialog.set_length('20')
        qapp.processEvents()
        dialog.set_hole('TapB')
        qapp.processEvents()
        assert dialog.length_text() == '12'
    finally:
        _close(dialog)
