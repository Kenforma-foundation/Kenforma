"""
tests/test_ui_l39_configuration_stale_tip.py
============================================
The Configuration dock names stale overrides on the row.

``stale_configuration_overrides(name)`` is public on Part and
Assembly, and activate already warns with the kernel's sentence.
Until now the dock showed nothing: a row whose overrides point at a
deleted feature (Part) or a deleted instance / mate (Assembly) looked
clean. The row tooltip now carries that same kernel sentence, then a
dock-only line that names whether each stale id is a deleted
feature, instance, or mate; rows without stale overrides keep
their old tooltip; a last-good (greyed) dock adds nothing.

Offscreen Qt, no display marker: hardware quick's pure-Python tier
collects this file.
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import QApplication                     # noqa: E402

from kenforma.assembly.configuration import (                # noqa: E402
    CONFIGURATION_STALE_OVERRIDES as ASSEMBLY_STALE,
    StaleAssemblyOverride,
)
from kenforma.part import Part                               # noqa: E402
from kenforma.part.configuration import (                    # noqa: E402
    CONFIGURATION_STALE_OVERRIDES as PART_STALE,
    DEFAULT_CONFIGURATION_NAME,
    StaleConfigurationOverride,
    feature_config_key,
)
from kenforma.ui.configuration_panel import (                # noqa: E402
    ConfigurationPanel,
    stale_override_kind_note,
    stale_override_note,
    tooltip_html,
)
from kenforma.units import UnitSystem, degree, mm            # noqa: E402


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def panel(qapp):
    p = ConfigurationPanel()
    yield p
    p.deleteLater()
    QApplication.sendPostedEvents(None, 0)


def _pad(part, name, depth):
    zero = 0.0 * mm
    side = 10.0 * mm

    @part.sketch(part.XY_plane, name=f'{name}_profile')
    def profile(sk):
        sk.polyline(
            [(zero, zero), (side, zero), (side, side), (zero, side)],
            name='outline',
        )
        return sk

    return part.extrude(profile, depth=depth * mm, name=name)


def _part_with_stale_row():
    part = Part(units=UnitSystem(length=mm, angle=degree), name='stale_block')
    _pad(part, 'Base', 10.0)
    gone = _pad(part, 'Boss', 4.0)
    part.add_configuration('Thin')
    part.add_configuration('Clean')
    part.set_override('Thin', gone, 'depth', 2.0 * mm)
    key = feature_config_key(part, gone)
    part.delete_feature(gone)
    return part, key


def _tip(panel, name):
    item = panel.row_item(name)
    assert item is not None
    return item.toolTip(0)


def test_part_row_with_stale_override_names_it(panel):
    part, key = _part_with_stale_row()
    assert part.stale_configuration_overrides('Thin')
    panel.load(part)
    want = PART_STALE.format(name='Thin', keys=key)
    assert _tip(panel, 'Thin') == tooltip_html('\n'.join((
        want,
        f'{key} is a deleted feature.',
    )))
    assert _tip(panel, 'Clean') == ''
    assert _tip(panel, DEFAULT_CONFIGURATION_NAME) == (
        f'<qt>{DEFAULT_CONFIGURATION_NAME} (active)</qt>')


def test_active_stale_row_keeps_active_line_first(panel):
    part, key = _part_with_stale_row()
    with pytest.warns(UserWarning, match='no longer on the tree'):
        part.activate_configuration('Thin')
    panel.load(part)
    assert _tip(panel, 'Thin') == tooltip_html('\n'.join((
        'Thin (active)',
        PART_STALE.format(name='Thin', keys=key),
        f'{key} is a deleted feature.',
    )))


def test_stale_tip_escapes_a_bracketed_name(panel):
    part = Part(units=UnitSystem(length=mm, angle=degree), name='esc')
    _pad(part, 'Base', 10.0)
    gone = _pad(part, 'Boss', 4.0)
    part.add_configuration('Thin<B>&C')
    part.set_override('Thin<B>&C', gone, 'depth', 2.0 * mm)
    key = feature_config_key(part, gone)
    part.delete_feature(gone)
    panel.load(part)
    assert key == '#4'
    assert _tip(panel, 'Thin<B>&C') == (
        "<qt>Configuration 'Thin&lt;B&gt;&amp;C' has override(s) for "
        "feature(s) no longer on the tree: #4.<br>"
        "#4 is a deleted feature.</qt>")


def test_last_good_dock_adds_no_stale_note(panel):
    part, _ = _part_with_stale_row()
    panel.load(part)
    panel.mark_last_good()
    assert _tip(panel, 'Thin') == ''


class _AsmStandIn:
    configurations = (DEFAULT_CONFIGURATION_NAME, 'Collapsed')
    active_configuration = DEFAULT_CONFIGURATION_NAME

    def stale_configuration_overrides(self, name=None):
        if name != 'Collapsed':
            return []
        return [
            StaleAssemblyOverride('Collapsed', '$7', 'suppress'),
            StaleAssemblyOverride('Collapsed', '$3', 'component'),
            StaleAssemblyOverride('Collapsed', '$7', 'mate_suppress'),
        ]


def test_assembly_row_uses_the_assembly_sentence():
    asm = _AsmStandIn()
    assert stale_override_note(asm, 'Collapsed') == ASSEMBLY_STALE.format(
        name='Collapsed', keys='$3, $7')
    assert stale_override_note(asm, DEFAULT_CONFIGURATION_NAME) == ''


class _ThreeIdAsm:
    """Unsorted stale ids: $9, $3, $7 — the kind line must sort them."""

    configurations = (DEFAULT_CONFIGURATION_NAME, 'Collapsed')
    active_configuration = DEFAULT_CONFIGURATION_NAME

    def stale_configuration_overrides(self, name=None):
        if name != 'Collapsed':
            return []
        return [
            StaleAssemblyOverride('Collapsed', '$9', 'mate_suppress'),
            StaleAssemblyOverride('Collapsed', '$3', 'component'),
            StaleAssemblyOverride('Collapsed', '$7', 'suppress'),
        ]


def test_kind_line_lists_three_ids_sorted(panel):
    asm = _ThreeIdAsm()
    assert stale_override_kind_note(asm, 'Collapsed') == (
        '$3 and $7 are deleted instances; $9 is a deleted mate.')
    panel.load(asm)
    assert _tip(panel, 'Collapsed') == (
        "<qt>Configuration 'Collapsed' has override(s) for instance(s) or "
        "mate(s) no longer on the assembly: $3, $7, $9.<br>"
        "$3 and $7 are deleted instances; $9 is a deleted mate.</qt>")


def test_three_deleted_features_read_plural(panel):
    part = Part(units=UnitSystem(length=mm, angle=degree), name='many')
    _pad(part, 'Base', 10.0)
    gone = [_pad(part, f'Boss{i}', 4.0) for i in range(3)]
    part.add_configuration('Thin')
    for feature in gone:
        part.set_override('Thin', feature, 'depth', 2.0 * mm)
    part.set_configuration_suppressed('Thin', gone[0], True)
    for feature in gone:
        part.delete_feature(feature)
    panel.load(part)
    assert _tip(panel, 'Thin') == (
        "<qt>Configuration 'Thin' has override(s) for feature(s) no longer "
        "on the tree: #4, #6, #8.<br>"
        "#4, #6 and #8 are deleted features.</qt>")


class _NumericIds:
    """Lexicographic order would put #10 before #2."""

    configurations = (DEFAULT_CONFIGURATION_NAME, 'Thin')
    active_configuration = DEFAULT_CONFIGURATION_NAME

    def stale_configuration_overrides(self, name=None):
        if name != 'Thin':
            return []
        return [
            StaleConfigurationOverride('Thin', '#10', 'param'),
            StaleConfigurationOverride('Thin', '#2', 'param'),
        ]


def test_kind_line_sorts_ids_numerically(panel):
    target = _NumericIds()
    assert stale_override_kind_note(target, 'Thin') == (
        '#2 and #10 are deleted features.')
    panel.load(target)
    assert _tip(panel, 'Thin') == (
        "<qt>Configuration 'Thin' has override(s) for feature(s) no longer "
        "on the tree: #10, #2.<br>"
        "#2 and #10 are deleted features.</qt>")


class _SameKindTwice:
    """K11: param and suppress on one id are one kind, listed once."""

    configurations = (DEFAULT_CONFIGURATION_NAME, 'Thin')
    active_configuration = DEFAULT_CONFIGURATION_NAME

    def stale_configuration_overrides(self, name=None):
        if name != 'Thin':
            return []
        return [
            StaleConfigurationOverride('Thin', '#4', 'param'),
            StaleConfigurationOverride('Thin', '#4', 'suppress'),
        ]


def test_same_kind_param_and_suppress_lists_the_id_once(panel):
    target = _SameKindTwice()
    stale = target.stale_configuration_overrides('Thin')
    assert len(stale) == 2
    assert stale_override_kind_note(target, 'Thin') == (
        '#4 is a deleted feature.')
    panel.load(target)
    assert _tip(panel, 'Thin') == (
        "<qt>Configuration 'Thin' has override(s) for feature(s) no longer "
        "on the tree: #4.<br>"
        "#4 is a deleted feature.</qt>")


def test_stale_tips_do_not_mention_undo(panel):
    part, _ = _part_with_stale_row()
    panel.load(part)
    assert 'Undo' not in _tip(panel, 'Thin')
    panel.load(_ThreeIdAsm())
    assert 'Undo' not in _tip(panel, 'Collapsed')
    panel.load(_NumericIds())
    assert 'Undo' not in _tip(panel, 'Thin')
    panel.load(_SameKindTwice())
    assert 'Undo' not in _tip(panel, 'Thin')


def test_undo_delete_clears_the_stale_tip(panel):
    part, _ = _part_with_stale_row()
    panel.load(part)
    assert _tip(panel, 'Thin')
    assert part.undo() is True
    panel.load(part)
    assert _tip(panel, 'Thin') == ''


class _Refuses:
    def stale_configuration_overrides(self, name=None):
        raise KeyError(name)


def test_missing_or_refusing_method_gives_no_note():
    assert stale_override_note(object(), 'Thin') == ''
    assert stale_override_kind_note(object(), 'Thin') == ''
    assert stale_override_note(_Refuses(), 'Thin') == ''
    assert stale_override_kind_note(_Refuses(), 'Thin') == ''
    assert stale_override_note(None, 'Thin') == ''
    assert stale_override_kind_note(None, 'Thin') == ''
