"""
tests/test_ui_feature_dag_panel.py
==================================
Offscreen widget tests for the Feature DAG panel.

The graph itself is claimed in ``tests/test_ui_feature_dag.py`` (no
Qt). This file is the shell: the fixture part's edges appear as
caption and nested rows, a click announces the feature, and the
window fills or clears the dock the same way it does Named faces.

Everything here needs a Qt6 stack, so the whole file carries the
``display`` marker and the ``require_qt()`` guard.
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt, require_qt

require_qt()

from PyQt6.QtCore import Qt                                  # noqa: E402
from PyQt6.QtWidgets import QApplication, QTreeWidgetItem    # noqa: E402

from kenforma.part import Material, Part                     # noqa: E402
from kenforma.ui.feature_dag_panel import FeatureDagPanel    # noqa: E402
from kenforma.units import UnitSystem, degree, inch          # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def _fixture_part(name: str = 'bracket'):
    part = Part(name=name, units=UnitSystem(length=inch, angle=degree),
                material=Material.aluminum())

    @part.sketch(part.XY_plane, name='profile')
    def profile(sk):
        sk.polyline([
            (0 * inch, 0 * inch), (2 * inch, 0 * inch),
            (2 * inch, 1 * inch), (0 * inch, 1 * inch),
        ])
        return sk
    part.extrude(profile, depth=0.5 * inch, name='Boss1')

    @part.sketch(part.XY_plane, name='hole')
    def hole(sk):
        centre = sk.point(1 * inch, 0.5 * inch, name='hole_centre')
        sk.circle(center=centre, radius=0.1 * inch)
        return sk
    cut = part.cut_extrude(hole, depth=0.5 * inch, name='Cut1')
    part.pattern_linear(cut, direction='+X', spacing=0.4 * inch,
                        count=2, name='Holes')
    return part


@pytest.fixture
def part():
    return _fixture_part()


@pytest.fixture
def panel(qapp):
    p = FeatureDagPanel()
    yield p
    p.deleteLater()


@pytest.fixture
def loaded(panel, part):
    panel.load_part(part)
    return panel


def _items(panel):
    stack = [panel._tree.topLevelItem(i)
             for i in range(panel._tree.topLevelItemCount())]
    out = []
    while stack:
        item = stack.pop(0)
        out.append(item)
        for i in range(item.childCount()):
            stack.append(item.child(i))
    return out


def _item_for(panel, name) -> QTreeWidgetItem:
    for item in _items(panel):
        if item.data(0, Qt.ItemDataRole.UserRole) == name:
            return item
    raise AssertionError(f'no DAG row for {name!r}')


# ── Loading ───────────────────────────────────────────────────────────────────

class TestLoading:

    def test_a_fresh_panel_has_the_default_header(self, panel):
        assert panel._header.text() == 'Feature DAG'
        assert panel._tree.topLevelItemCount() == 0
        assert panel._edges.isHidden()

    def test_the_header_names_the_part_and_counts_edges(self, loaded):
        text = loaded._header.text()
        assert 'bracket' in text
        assert '5 features' in text
        assert '3 edges' in text

    def test_the_caption_lists_the_fixture_edges(self, loaded):
        caption = loaded._edges.text()
        assert 'profile → Boss1' in caption
        assert 'hole → Cut1' in caption
        assert 'Cut1 → Holes' in caption
        assert not loaded._edges.isHidden()

    def test_every_feature_gets_a_row(self, loaded, part):
        names = {item.data(0, Qt.ItemDataRole.UserRole) for item in _items(loaded)}
        assert names == {f.name for f in part.features}

    def test_dependents_nest_under_the_feature_they_use(self, loaded):
        """The tree is not a flat list: Boss1 sits under profile, the
        pattern under the cut, the cut under the hole."""
        profile = _item_for(loaded, 'profile')
        assert profile.parent() is None
        boss = _item_for(loaded, 'Boss1')
        assert boss.parent() is profile
        hole = _item_for(loaded, 'hole')
        cut = _item_for(loaded, 'Cut1')
        holes = _item_for(loaded, 'Holes')
        assert cut.parent() is hole
        assert holes.parent() is cut

    def test_the_uses_column_names_the_inputs(self, loaded):
        assert _item_for(loaded, 'Boss1').text(1) == 'profile'
        assert _item_for(loaded, 'Holes').text(1) == 'Cut1'
        assert _item_for(loaded, 'profile').text(1) == ''

    def test_roots_start_expanded(self, loaded):
        assert _item_for(loaded, 'profile').isExpanded()
        assert _item_for(loaded, 'hole').isExpanded()
        assert _item_for(loaded, 'Cut1').isExpanded()

    def test_the_model_is_the_one_on_the_part(self, loaded, part):
        assert loaded.dag.names() == tuple(f.name for f in part.features)
        assert ('profile', 'Boss1') in loaded.dag.edges

    def test_clear_resets_everything(self, loaded):
        loaded.clear()
        assert loaded._tree.topLevelItemCount() == 0
        assert loaded._header.text() == 'Feature DAG'
        assert loaded._edges.isHidden()
        assert loaded.dag.nodes == ()

    def test_loading_a_second_part_replaces_the_first(self, loaded):
        other = _fixture_part(name='other')
        loaded.load_part(other)
        assert 'other' in loaded._header.text()
        assert loaded.dag.part_name == 'other'


# ── Selection ─────────────────────────────────────────────────────────────────

class TestSelection:

    def test_clicking_a_row_announces_the_feature(self, loaded):
        selected = []
        loaded.feature_selected.connect(selected.append)
        loaded._on_item_clicked(_item_for(loaded, 'Cut1'), 0)
        assert selected == ['Cut1']

    def test_select_feature_scrolls_to_the_row(self, loaded):
        assert loaded.select_feature('Holes')
        assert loaded.selected_feature_name() == 'Holes'

    def test_select_feature_is_quiet_unless_asked(self, loaded):
        selected = []
        loaded.feature_selected.connect(selected.append)
        loaded.select_feature('Boss1')
        assert selected == []
        loaded.select_feature('Boss1', announce=True)
        assert selected == ['Boss1']

    def test_select_feature_returns_false_when_missing(self, loaded):
        assert loaded.select_feature('no-such') is False
        assert loaded.select_feature('') is False

    def test_selected_feature_name_is_none_when_empty(self, panel):
        assert panel.selected_feature_name() is None


# ── Main-window wiring ────────────────────────────────────────────────────────

class TestMainWindowWiring:
    """The dock, its View-menu toggle, and the refresh/clear rules are
    contract, so assert the symbols exist. Constructing the window needs
    the full editor + OpenGL stack, so the fill/clear cases stay
    structural — same shape as Named faces."""

    def test_mainwindow_declares_the_dock_hooks(self):
        require_editor_qt(allow_module_level=False)
        from kenforma.ui.mainwindow import KenformaMainWindow
        for name in ('_setup_feature_dag_dock', '_update_feature_dag',
                     '_reload_feature_dag',
                     '_remember_feature_dag_visibility',
                     '_sync_feature_dag_selection',
                     '_on_dag_feature_selected'):
            assert callable(getattr(KenformaMainWindow, name, None)), name

    def test_update_feature_dag_clears_on_failure_and_assembly(self):
        require_editor_qt(allow_module_level=False)
        from kenforma.ui.mainwindow import KenformaMainWindow

        class FakeResult:
            def __init__(self, part=None, assembly=None, success=True):
                self.part = part
                self.assembly = assembly
                self.success = success

        class FakePanel:
            def __init__(self):
                self.loaded = None
                self.cleared = 0
            def load_part(self, part):
                self.loaded = part
            def clear(self):
                self.cleared += 1

        class Stub:
            _update_feature_dag = KenformaMainWindow._update_feature_dag

        stub = Stub()
        stub._feature_dag_panel = FakePanel()

        stub._update_feature_dag(FakeResult(part='PART'))
        assert stub._feature_dag_panel.loaded == 'PART'

        stub._update_feature_dag(FakeResult(part='PART', success=False))
        assert stub._feature_dag_panel.cleared == 1

        stub._update_feature_dag(FakeResult(part='PART', assembly='ASM'))
        assert stub._feature_dag_panel.cleared == 2

        stub._update_feature_dag(FakeResult(part=None))
        assert stub._feature_dag_panel.cleared == 3

    def test_a_dag_click_focuses_the_feature_tree(self):
        """The window's job: a DAG click is the same selection the
        tree already knows how to announce, plus the matching row."""
        require_editor_qt(allow_module_level=False)
        from kenforma.ui.mainwindow import KenformaMainWindow

        class FakeTree:
            def __init__(self):
                self.names = []
            def select_feature(self, name):
                self.names.append(name)
                return True

        class Stub:
            _on_dag_feature_selected = (
                KenformaMainWindow._on_dag_feature_selected)
            def _on_feature_selected(self, name):
                self.focused = name

        stub = Stub()
        stub._viewport = type('V', (), {})()
        stub._viewport._feature_tree_widget = FakeTree()
        stub._on_dag_feature_selected('Cut1')
        assert stub.focused == 'Cut1'
        assert stub._viewport._feature_tree_widget.names == ['Cut1']
