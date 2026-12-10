"""
tests/test_ui_l39_tree_menu_ampersand.py
========================================
L39 #60 (b): the feature-tree right-click menu shows a typed feature
name with ``&`` as typed. QMenu reads one ``&`` as a mnemonic marker,
so on main a feature named ``R&D boss`` showed ``Rename "RD boss"…``
(and Suppress / Move / Rebuild from / Edit the same) with D bound as
Alt+D. ``feature_tree_menu.order_tree_actions`` - the one helper every
tree row passes through - now returns each label as QMenu text.

Literal pins: ``QAction.iconText()`` (the text with mnemonics stripped,
which is what the menu draws) and ``QKeySequence.mnemonic``. Offscreen,
no main window, no grab, no OCC.

Mutant table:

=====  ==========================================  ==============================
id     mutant                                      pin
=====  ==========================================  ==============================
M1     no escape (main)                            every name test
M2     only the first ``&`` doubled                ``test_two_ampersands``
M3     escape applied twice (``&&&&``)             every name test
M4     only the suppress row escaped               ``test_every_named_row``
=====  ==========================================  ==============================
"""

from __future__ import annotations

import os
from types import SimpleNamespace

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

pytest.importorskip('PyQt6.QtWidgets')
from PyQt6.QtGui import QKeySequence                          # noqa: E402
from PyQt6.QtWidgets import QApplication, QMenu               # noqa: E402

from kenforma.ui.feature_tree import FeatureTreePanel         # noqa: E402
from kenforma.ui.feature_tree_menu import order_tree_actions  # noqa: E402
from kenforma.ui.grouped_menu import fill_grouped_menu        # noqa: E402

NAMED_KEYS = {'suppress', 'rename', 'move_up', 'move_down', 'rollback'}


class _Panel:
    _file_suppresses = FeatureTreePanel._file_suppresses
    _context_actions = FeatureTreePanel._context_actions
    _context_menu_sections = FeatureTreePanel._context_menu_sections

    def __init__(self, part):
        self._part = part
        self._skip_tips = {}
        self._rollback_name = None


def _rows(name, kind='extrude'):
    feature = SimpleNamespace(name=name, kind=kind, method=kind)
    part = SimpleNamespace(features=[feature], _file_suppressed_ids=set())
    tree = _Panel(part)
    return feature, tree, tree._context_actions(feature)


def _drawn(tree, feature):
    """What the real QMenu draws, row key -> mnemonic-stripped text."""
    _app = QApplication.instance() or QApplication([])
    menu = QMenu()
    drawn = {}

    def add_item(menu, row):
        action = menu.addAction(row[1])
        drawn[row[0]] = (action.iconText(), action.text())

    fill_grouped_menu(menu, tree._context_menu_sections(feature), add_item)
    menu.deleteLater()
    return drawn


@pytest.mark.parametrize('name', ['R&D boss', 'A&B&C', 'Pad &1'])
def test_every_named_row(name):
    feature, tree, rows = _rows(name)
    drawn = _drawn(tree, feature)
    named = {key for key, label in rows if name.replace('&', '&&') in label}
    assert NAMED_KEYS <= named, rows
    for key in named:
        shown, text = drawn[key]
        assert f'"{name}"' in shown, (key, shown)
        assert QKeySequence.mnemonic(text).isEmpty(), (key, text)


def test_two_ampersands():
    feature, tree, _rows_ = _rows('A&B&C')
    shown, _text = _drawn(tree, feature)['rename']
    assert shown.startswith('Rename "A&B&C"'), shown  # iconText drops the …


def test_sketch_row_keeps_the_name():
    feature, tree, rows = _rows('R&D sketch', kind='sketch')
    assert dict(rows)['edit'] == 'Edit Sketch "R&&D sketch"'
    assert _drawn(tree, feature)['edit'][0] == 'Edit Sketch "R&D sketch"'


def test_plain_names_and_fixed_rows_are_unchanged():
    _feature, _tree, rows = _rows('Boss1')
    rows = dict(rows)
    assert rows['rename'] == 'Rename "Boss1"…'
    assert rows['suppress'] == 'Suppress "Boss1"'
    assert order_tree_actions([('flexible', 'Flexible'), ('hide', 'Hide')]) == [
        ('hide', 'Hide'), ('flexible', 'Flexible')]
