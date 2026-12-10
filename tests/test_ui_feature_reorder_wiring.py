"""
tests/test_ui_feature_reorder_wiring.py
=======================================
Move Up / Move Down, wired to the window. Display tier.

The rewrite itself is ``test_ui_feature_reorder.py``. This file checks
that choosing Features ▸ Move Down rewrites the ``.kenforma`` in the
editor and asks for a re-run, and that a refused climb writes nothing.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtWidgets import QApplication  # noqa: E402

from kenforma.ui.mainwindow import KenformaMainWindow
from ._ui_window import closing


INDEPENDENT = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
part.fillet('Boss1.top', radius=1.0 * mm, name='Round1')
part.chamfer('Boss1.side_0', distance=1.0 * mm, name='Break1')
'''

SKETCH_THEN_BOSS = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane, name='profile')
def profile(sk):
    return sk

part.extrude(profile, depth=8.0 * mm, name='Boss1')
'''


class FakeFeature:
    def __init__(self, name, kind):
        self.name = name
        self.kind = kind
        self.params = {}


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp):
    win = KenformaMainWindow()
    yield win
    closing(win, destroy=True)


def _load(window, source, features, selected):
    window._editor.setText(source)
    window._last_part = SimpleNamespace(
        features=list(features),
        active_features=list(features),
    )
    window._selected_feature_name = selected
    window._mate_result = SimpleNamespace(assembly=None)
    window._run_now = lambda: setattr(window, '_reran', True)
    window._reran = False


def _features_menu(window):
    for action in window.menuBar().actions():
        if action.text().replace('&', '') == 'Features':
            return action.menu()
    raise AssertionError('no Features menu')


class TestTheFeaturesMenu:

    def test_move_up_and_down_are_on_the_menu(self, window):
        labels = [a.text().replace('&', '')
                  for a in _features_menu(window).actions()]
        assert 'Move Up' in labels
        assert 'Move Down' in labels
        assert labels.index('Edit Feature…') < labels.index('Move Up')


class TestMoveDownWritesTheBuffer:

    def test_the_menu_swaps_the_selected_feature(self, window):
        _load(window, INDEPENDENT, [
            FakeFeature('Round1', 'fillet'),
            FakeFeature('Break1', 'chamfer'),
        ], 'Round1')
        window._move_selected_feature_down()
        text = window._editor.text()
        assert text.index("name='Break1'") < text.index("name='Round1'")
        assert window._reran is True
        assert 'Moved Round1 later' in window._statusbar._msg_label.text()

    def test_a_tree_signal_uses_the_same_path(self, window):
        _load(window, INDEPENDENT, [
            FakeFeature('Round1', 'fillet'),
            FakeFeature('Break1', 'chamfer'),
        ], 'Round1')
        window._on_feature_reorder_requested('Break1', -1)
        text = window._editor.text()
        assert text.index("name='Break1'") < text.index("name='Round1'")
        assert window._selected_feature_name == 'Break1'
        assert window._reran is True

    def test_move_up_is_the_other_direction(self, window):
        _load(window, INDEPENDENT, [
            FakeFeature('Round1', 'fillet'),
            FakeFeature('Break1', 'chamfer'),
        ], 'Break1')
        window._move_selected_feature_up()
        text = window._editor.text()
        assert text.index("name='Break1'") < text.index("name='Round1'")
        assert window._reran is True


class TestRefusalsWriteNothing:

    def test_climbing_above_a_sketch_is_a_status_line(self, window):
        _load(window, SKETCH_THEN_BOSS, [
            FakeFeature('profile', 'sketch'),
            FakeFeature('Boss1', 'extrude'),
        ], 'Boss1')
        window._move_selected_feature_up()
        assert window._editor.text() == SKETCH_THEN_BOSS
        assert window._reran is False
        assert 'profile' in window._statusbar._msg_label.text()

    def test_no_selection_says_so(self, window):
        _load(window, INDEPENDENT, [
            FakeFeature('Round1', 'fillet'),
        ], '')
        window._move_selected_feature_down()
        assert window._editor.text() == INDEPENDENT
        assert window._reran is False
        assert 'Select a feature' in window._statusbar._msg_label.text()

    def test_an_assembly_is_refused(self, window):
        _load(window, INDEPENDENT, [
            FakeFeature('Round1', 'fillet'),
            FakeFeature('Break1', 'chamfer'),
        ], 'Round1')
        window._mate_result = SimpleNamespace(assembly=object())
        window._move_selected_feature_down()
        assert window._editor.text() == INDEPENDENT
        assert window._reran is False
        assert 'assembly' in window._statusbar._msg_label.text()
