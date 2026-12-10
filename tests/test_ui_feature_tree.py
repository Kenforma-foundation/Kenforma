"""
tests/test_ui_feature_tree.py
=============================
Tests for the feature tree panel — the left column of the viewport that
lists reference planes and features, with per-feature suppression, a
sketch visibility toggle and a rollback bar.

273 statements at 0% coverage: nothing imported it. Everything here runs
offscreen; no real display is needed.

The behaviours worth pinning are the ones a user can break: suppression
surviving the rerun it triggers, rollback surviving the same, the tree
redrawing to match, a ✓/✗ or eye toggle leaving viewport Ctrl+Z on
the last program edit (chrome, not Part.suppress), an eye hide adding
no chrome undo step, and a ⏸ marker rebuilding from that feature
without stealing the Part stack.
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

# Guards the submodules, not just the PyQt6 package. See tests/_qt.py.
require_qt()

from PyQt6.QtCore import QEvent, QPointF, Qt                 # noqa: E402
from PyQt6.QtGui import QMouseEvent                          # noqa: E402
from PyQt6.QtWidgets import (                                # noqa: E402
    QApplication, QTreeWidgetItem, QWidget,
)

from kenforma.units import UnitSystem, inch, degree          # noqa: E402
from kenforma.part import Part, Material                     # noqa: E402
from kenforma.ui.feature_tree import (                       # noqa: E402
    FeatureTreePanel, _kind_badge,
)

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def _build_part(name='bracket'):
    """A part with two sketches and two solid features."""
    part = Part(units=UnitSystem(length=inch, angle=degree), name=name,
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
    part.cut_extrude(hole, depth=0.5 * inch, name='Cut1')
    return part


@pytest.fixture
def part():
    return _build_part()


@pytest.fixture
def panel(qapp):
    p = FeatureTreePanel()
    yield p
    p.deleteLater()


@pytest.fixture
def loaded(panel, part):
    panel.load_part(part)
    return panel


def _rows(panel):
    tree = panel._tree
    return [tree.topLevelItem(i) for i in range(tree.topLevelItemCount())]


def _feature_rows(panel):
    out = []
    for item in _rows(panel):
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if data and data[0] == 'feature':
            out.append((item, data[1]))
    return out


def _row_for(panel, feature_name):
    for item, feature in _feature_rows(panel):
        if feature.name == feature_name:
            return item, feature
    raise AssertionError(f'no row for {feature_name!r}')


def _rollback_handle(panel):
    for item in _rows(panel):
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if data and data[0] == 'rollback_bar':
            return panel._tree.itemWidget(item, 1)
    raise AssertionError('no rollback bar handle')


def _mouse_release(widget):
    local = QPointF(widget.rect().center())
    return QMouseEvent(
        QEvent.Type.MouseButtonRelease,
        local, local,
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )


# ── Loading ───────────────────────────────────────────────────────────────────

class TestLoading:

    def test_a_fresh_panel_has_the_default_header(self, panel):
        assert panel._header.text() == 'Feature Tree'
        assert panel._tree.topLevelItemCount() == 0

    def test_the_header_names_the_part_and_material(self, loaded, part):
        assert part.name in loaded._header.text()
        assert part.material.name in loaded._header.text()

    def test_the_three_reference_planes_are_listed_first(self, loaded):
        labels = [item.text(1) for item in _rows(loaded)[:3]]
        assert labels == ['XY Plane', 'XZ Plane', 'YZ Plane']

    def test_a_part_with_a_body_lists_the_solid_row(self, loaded, part):
        solids = [
            item for item in _rows(loaded)
            if (item.data(0, Qt.ItemDataRole.UserRole) or (None,))[0] == 'solid'
        ]
        assert len(solids) == 1
        assert solids[0].text(1) == part.name

    def test_a_part_with_only_an_imported_insert_lists_the_solid_row(self, panel):
        from types import SimpleNamespace

        from kenforma.geometry.step_import import imported_feature_nodes
        from kenforma.ui.new_document import blank_part, part_paints_a_solid

        blank = blank_part()
        insert = SimpleNamespace(
            name='Housing', kind='import_step', suppressed=False, params={},
        )
        # n_features stays 0 so part_paints_a_solid reaches
        # imported_feature_nodes rather than the regular-feature gate.
        part = SimpleNamespace(
            name='Housing',
            n_features=0,
            features=(),
            rollback_index=None,
            datum_planes=(),
            material=blank.material,
            XY_plane=blank.XY_plane,
            XZ_plane=blank.XZ_plane,
            YZ_plane=blank.YZ_plane,
            _features=[insert],
            _rollback_index=None,
            _face_registry=None,
        )
        assert imported_feature_nodes(part) == [insert]
        assert part_paints_a_solid(part)
        panel.load_part(part)
        solids = [
            item for item in _rows(panel)
            if (item.data(0, Qt.ItemDataRole.UserRole) or (None,))[0] == 'solid'
        ]
        assert len(solids) == 1
        assert solids[0].text(1) == part.name

    def test_a_blank_part_lists_only_the_datum_planes(self, panel):
        from kenforma.ui.new_document import DATUM_PLANE_LABELS, blank_part
        panel.load_part(blank_part())
        labels = [item.text(1) for item in _rows(panel) if item.text(1)]
        assert labels == list(DATUM_PLANE_LABELS)
        kinds = [
            (item.data(0, Qt.ItemDataRole.UserRole) or (None,))[0]
            for item in _rows(panel)
        ]
        assert 'solid' not in kinds

    def test_every_feature_gets_a_row(self, loaded, part):
        names = {f.name for _, f in _feature_rows(loaded)}
        assert names == {f.name for f in part.features}

    def test_the_rollback_chrome_is_idle_without_a_rollback(self, loaded):
        assert not loaded._rollback_chrome.isHidden()
        assert loaded.rollback_feature_name is None
        assert loaded._rebuild_all_btn.isHidden()
        assert 'marker' in loaded._rollback_label.text()

    def test_clear_resets_everything(self, loaded):
        loaded.rollback_to_feature('Boss1')
        loaded._suppressed_names.add('Boss1')
        loaded.set_edit_marks({'Boss1': 'failed'})
        loaded.select_feature('Boss1')
        row = loaded._tree.topLevelItem(0)
        child = QTreeWidgetItem(row)
        child.setText(1, 'leftover-child')
        row.setExpanded(True)
        loaded.clear()
        assert loaded._tree.topLevelItemCount() == 0
        assert loaded._header.text() == 'Feature Tree'
        assert loaded._rollback_chrome.isHidden()
        assert loaded.rollback_feature_name is None
        assert loaded._suppressed_names == set()
        assert loaded._edit_marks == {}
        assert loaded.selected_feature_name() is None
        assert loaded._tree.currentItem() is None

    def test_loading_a_second_part_replaces_the_first(self, loaded):
        other = _build_part(name='other')
        loaded.load_part(other)
        assert 'other' in loaded._header.text()
        assert len(_feature_rows(loaded)) == len(other.features)

    def test_reset_document_state_does_not_paint_a_shared_name(self, loaded):
        """A different document must not inherit hides keyed by name.

        ``load_part`` restores ``_suppressed_names`` on purpose for an
        F5 rerun. ``reset_document_state`` is what File → New (via
        ``clear``) and File → Open share before that restore.
        """
        item, feature = _row_for(loaded, 'Boss1')
        loaded._toggle_suppress(feature, item)
        loaded.rollback_to_feature('Boss1')
        loaded.select_feature('Boss1')
        loaded.set_edit_marks({'Boss1': 'failed'})
        row = loaded._tree.topLevelItem(0)
        row.setExpanded(True)
        assert 'Boss1' in loaded._suppressed_names
        loaded.reset_document_state()
        assert loaded._suppressed_names == set()
        assert loaded.rollback_feature_name is None
        assert loaded.selected_feature_name() is None
        assert loaded._edit_marks == {}
        assert loaded._tree.currentItem() is None
        assert not row.isExpanded()
        other = _build_part(name='other')
        loaded.load_part(other)
        _, boss = _row_for(loaded, 'Boss1')
        assert boss.suppressed is False
        assert other.rollback_index is None
        assert 'Boss1' not in loaded._suppressed_names


# ── Suppression ───────────────────────────────────────────────────────────────

class TestSuppression:

    def test_features_start_active(self, loaded):
        item, _ = _row_for(loaded, 'Boss1')
        assert item.text(0) == '✓'

    def test_toggling_suppresses_the_feature(self, loaded):
        item, feature = _row_for(loaded, 'Cut1')
        loaded._toggle_suppress(feature, item)
        assert feature.suppressed
        assert item.text(0) == '✗'

    def test_toggling_again_restores_it(self, loaded):
        item, feature = _row_for(loaded, 'Cut1')
        loaded._toggle_suppress(feature, item)
        loaded._toggle_suppress(feature, item)
        assert not feature.suppressed
        assert item.text(0) == '✓'

    def test_it_asks_for_a_rebuild(self, loaded):
        """Suppression changes the geometry, so the caller must rerun."""
        seen = []
        loaded.rebuild_requested.connect(lambda: seen.append(1))
        item, feature = _row_for(loaded, 'Cut1')
        loaded._toggle_suppress(feature, item)
        assert seen == [1]

    def test_suppression_survives_the_rerun_it_triggers(self, loaded):
        """The rerun builds a brand-new Part object; the panel restores
        suppression by feature name or the toggle would undo itself."""
        item, feature = _row_for(loaded, 'Cut1')
        loaded._toggle_suppress(feature, item)

        rebuilt = _build_part()
        loaded.load_part(rebuilt)

        _, restored = _row_for(loaded, 'Cut1')
        assert restored.suppressed
        assert restored is not feature

    def test_only_the_toggled_feature_is_suppressed_after_a_rerun(self, loaded):
        item, feature = _row_for(loaded, 'Cut1')
        loaded._toggle_suppress(feature, item)
        loaded.load_part(_build_part())
        _, boss = _row_for(loaded, 'Boss1')
        assert not boss.suppressed

    def test_unsuppressing_survives_the_rerun_too(self, loaded):
        item, feature = _row_for(loaded, 'Cut1')
        loaded._toggle_suppress(feature, item)
        loaded._toggle_suppress(feature, item)
        loaded.load_part(_build_part())
        _, restored = _row_for(loaded, 'Cut1')
        assert not restored.suppressed

    def test_clicking_column_zero_toggles(self, loaded):
        item, feature = _row_for(loaded, 'Cut1')
        loaded._on_item_clicked(item, 0)
        assert feature.suppressed

    def test_clicking_the_name_selects_rather_than_suppressing(self, loaded):
        selected = []
        loaded.feature_selected.connect(selected.append)
        item, feature = _row_for(loaded, 'Cut1')
        loaded._on_item_clicked(item, 1)
        assert selected == ['Cut1']
        assert not feature.suppressed

    def test_clicking_a_plane_row_does_nothing(self, loaded):
        selected = []
        loaded.feature_selected.connect(selected.append)
        loaded._on_item_clicked(_rows(loaded)[0], 1)
        assert selected == []


# ── Tree toggle is chrome, not program undo ───────────────────────────────────

class TestTreeToggleLeavesProgramUndo:
    """Leftover of #477 / #484: a ✓/✗ or eye must not steal Ctrl+Z.

    Part.suppress is a program edit and stays on the stack. The tree
    click is scratchpad chrome — write the flag, do not push. After
    either toggle, dispatch_keyboard_undo (viewport focus = Ctrl+Z)
    still rewinds the last Part.suppress, not the hide.
    """

    def _program_suppress(self, part, name):
        feature = part.get_feature(name)
        part.suppress(feature)
        return feature

    def test_suppress_toggle_does_not_push_the_part_stack(self, loaded, part):
        depth = len(part._undo_stack)
        item, feature = _row_for(loaded, 'Cut1')
        loaded._toggle_suppress(feature, item)
        assert feature.suppressed
        assert len(part._undo_stack) == depth
        assert not part.can_redo

    def test_ctrl_z_after_suppress_undoes_the_last_program_edit(
            self, loaded, part):
        from kenforma.ui.undo_scope import dispatch_keyboard_undo

        self._program_suppress(part, 'Boss1')
        assert part.get_feature('Boss1').suppressed

        item, cut = _row_for(loaded, 'Cut1')
        loaded._on_item_clicked(item, 0)
        assert cut.suppressed

        assert dispatch_keyboard_undo(
            editor_focused=False, part=part, editor=None) is True
        # If the tree click had called Part.suppress, Ctrl+Z would
        # unsuppress Cut1 and leave Boss1 hidden.
        assert part.get_feature('Boss1').suppressed is False
        assert part.get_feature('Cut1') is not None

    def test_restoring_suppress_on_rerun_does_not_push(self, loaded, part):
        """load_part writes the flag by name. Calling Part.suppress
        there would push on every rebuild the toggle already asked for."""
        from kenforma.ui.undo_scope import apply_program_undo

        item, feature = _row_for(loaded, 'Cut1')
        loaded._toggle_suppress(feature, item)

        rebuilt = _build_part()
        depth = len(rebuilt._undo_stack)
        loaded.load_part(rebuilt)
        assert rebuilt.get_feature('Cut1').suppressed
        assert len(rebuilt._undo_stack) == depth

        assert apply_program_undo(rebuilt) is True
        assert rebuilt.get_feature('Cut1') is None
        assert rebuilt.get_feature('Boss1') is not None

    def test_visibility_toggle_does_not_push_the_part_stack(
            self, loaded, part):
        depth = len(part._undo_stack)
        _, sketch = _row_for(loaded, 'profile')
        button = loaded._make_eye_button(sketch, sketch.visible)
        loaded._toggle_visibility(sketch, button)
        assert len(part._undo_stack) == depth
        assert not part.can_redo

    def test_ctrl_z_after_visibility_undoes_the_last_program_edit(
            self, loaded, part):
        from kenforma.ui.undo_scope import dispatch_keyboard_undo

        self._program_suppress(part, 'Boss1')
        _, sketch = _row_for(loaded, 'profile')
        button = loaded._make_eye_button(sketch, sketch.visible)
        loaded._toggle_visibility(sketch, button)

        assert dispatch_keyboard_undo(
            editor_focused=False, part=part, editor=None) is True
        # The eye is chrome. Viewport Ctrl+Z must still rewind
        # Part.suppress, not the hide.
        assert part.get_feature('Boss1').suppressed is False


# ── Chrome undo stack (leftover of #477 / #484 / #512) ────────────────────────

class TestChromeUndoStack:
    """Chrome undo is tree suppress / rollback, not visibility.

    Eye hide stays outside undo. Viewport-focus Ctrl+Z still
    undoes the last program edit. Neither path calls
    Part.suppress for the hide.
    """

    def _program_suppress(self, part, name):
        feature = part.get_feature(name)
        part.suppress(feature)
        return feature

    def _hide_sketch(self, panel, name):
        _, sketch = _row_for(panel, name)
        sketch.visible = True
        button = panel._make_eye_button(sketch, True)
        panel._toggle_visibility(sketch, button)
        return sketch, button

    def test_after_a_tree_hide_adds_no_chrome_undo_step(
            self, loaded, part):
        depth = list(part._undo_stack)
        kinds = list(loaded.chrome_undo.kinds)
        sketch, _ = self._hide_sketch(loaded, 'profile')
        assert sketch.visible is False
        assert list(part._undo_stack) == depth
        assert list(loaded.chrome_undo.kinds) == kinds

    def test_after_a_program_edit_then_a_hide_viewport_ctrl_z_undoes_the_edit(
            self, loaded, part):
        from kenforma.ui.undo_scope import dispatch_keyboard_undo

        self._program_suppress(part, 'Boss1')
        stack_after_edit = list(part._undo_stack)
        kinds = list(loaded.chrome_undo.kinds)
        sketch, _ = self._hide_sketch(loaded, 'profile')
        assert sketch.visible is False
        assert list(part._undo_stack) == stack_after_edit
        assert list(loaded.chrome_undo.kinds) == kinds

        assert dispatch_keyboard_undo(
            editor_focused=False, chrome_focused=False,
            part=part, editor=None, chrome=loaded.chrome_undo) is True
        assert part.get_feature('Boss1').suppressed is False
        assert sketch.visible is False

    def test_chrome_undo_of_tree_suppress_does_not_call_part_suppress(
            self, loaded, part):
        from kenforma.ui.undo_scope import dispatch_keyboard_undo

        calls = []
        original = part.suppress
        part.suppress = lambda feature: calls.append(feature.name) or original(
            feature)

        depth = list(part._undo_stack)
        item, feature = _row_for(loaded, 'Cut1')
        loaded._toggle_suppress(feature, item)
        assert feature.suppressed
        assert list(part._undo_stack) == depth
        assert calls == []

        assert dispatch_keyboard_undo(
            editor_focused=False, chrome_focused=True,
            part=part, editor=None, chrome=loaded.chrome_undo) is True
        assert feature.suppressed is False
        assert calls == []
        assert list(part._undo_stack) == depth
        assert not part.can_redo


# ── Visibility ────────────────────────────────────────────────────────────────

class TestVisibility:

    def test_toggling_a_sketch_flips_its_visible_flag(self, loaded):
        _, sketch = _row_for(loaded, 'profile')
        before = sketch.visible
        button = loaded._make_eye_button(sketch, sketch.visible)
        loaded._toggle_visibility(sketch, button)
        assert sketch.visible is not before

    def test_it_announces_the_change(self, loaded):
        seen = []
        loaded.visibility_changed.connect(lambda t, v: seen.append((t, v)))
        _, sketch = _row_for(loaded, 'profile')
        button = loaded._make_eye_button(sketch, sketch.visible)
        loaded._toggle_visibility(sketch, button)
        assert seen and seen[0][0] is sketch

    def test_toggling_a_reference_plane_does_not_raise(self, loaded, part):
        """Regression: ReferencePlane is a frozen dataclass, so the old
        `plane._visible = ...` raised FrozenInstanceError out of this Qt
        slot — clicking any plane's eye icon crashed."""
        from kenforma.ui.sketch_overlay import (
            plane_is_visible, reset_plane_visibility,
        )
        reset_plane_visibility()
        plane = part.XY_plane
        button = loaded._make_eye_button(plane, False)
        loaded._toggle_visibility(plane, button)
        assert plane_is_visible(plane)

    def test_toggling_a_plane_twice_hides_it_again(self, loaded, part):
        from kenforma.ui.sketch_overlay import (
            plane_is_visible, reset_plane_visibility,
        )
        reset_plane_visibility()
        plane = part.XZ_plane
        button = loaded._make_eye_button(plane, False)
        loaded._toggle_visibility(plane, button)
        loaded._toggle_visibility(plane, button)
        assert not plane_is_visible(plane)

    def test_a_plane_toggle_announces_its_new_state(self, loaded, part):
        from kenforma.ui.sketch_overlay import reset_plane_visibility
        reset_plane_visibility()
        seen = []
        loaded.visibility_changed.connect(lambda t, v: seen.append((t, v)))
        button = loaded._make_eye_button(part.YZ_plane, False)
        loaded._toggle_visibility(part.YZ_plane, button)
        assert seen == [(part.YZ_plane, True)]

    def test_the_plane_row_reflects_the_stored_state_on_reload(self,
                                                               loaded, part):
        """Showing a plane then rerunning should not silently hide it."""
        from kenforma.ui.sketch_overlay import (
            plane_is_visible, reset_plane_visibility, set_plane_visible,
        )
        reset_plane_visibility()
        set_plane_visible(part.XY_plane, True)
        loaded.load_part(_build_part())
        assert plane_is_visible(part.XY_plane)
        reset_plane_visibility()

    def test_only_sketches_get_an_eye_button(self, loaded):
        item, _ = _row_for(loaded, 'Boss1')
        assert loaded._tree.itemWidget(item, 2) is None
        sketch_item, _ = _row_for(loaded, 'profile')
        assert loaded._tree.itemWidget(sketch_item, 2) is not None


# ── Rollback ──────────────────────────────────────────────────────────────────

class TestRollback:

    def _roll_back_to(self, panel, name):
        assert panel.rollback_to_feature(name) is True
        return next(f for _, f in _feature_rows(panel) if f.name == name)

    def test_the_label_names_the_rollback_feature(self, loaded, part):
        self._roll_back_to(loaded, 'Boss1')
        assert not loaded._rollback_chrome.isHidden()
        assert 'Boss1' in loaded._rollback_label.text()
        assert loaded.rollback_feature_name == 'Boss1'
        assert not loaded._rebuild_all_btn.isHidden()

    def test_features_after_the_bar_are_greyed(self, loaded, part):
        from PyQt6.QtGui import QColor
        self._roll_back_to(loaded, 'profile')
        item, _ = _row_for(loaded, 'Cut1')
        assert item.foreground(1).color() == QColor('#6c7086')

    def test_rollback_survives_the_rerun(self, loaded, part):
        """Same contract as suppression: restored by name onto the new
        Part the rerun built."""
        self._roll_back_to(loaded, 'Boss1')
        rebuilt = _build_part()
        loaded.load_part(rebuilt)
        assert rebuilt.rollback_index is not None
        assert rebuilt.features[rebuilt.rollback_index].name == 'Boss1'
        assert rebuilt.rollback_feature_name == 'Boss1'

    def test_clearing_the_rollback_returns_to_idle_chrome(self, loaded, part):
        self._roll_back_to(loaded, 'Boss1')
        assert loaded.clear_rollback_bar() is True
        assert loaded.rollback_feature_name is None
        assert loaded._rebuild_all_btn.isHidden()
        assert 'marker' in loaded._rollback_label.text()
        assert not loaded._rollback_chrome.isHidden()

    def test_refresh_redraws_from_the_current_state(self, loaded, part):
        self._roll_back_to(loaded, 'Boss1')
        loaded.refresh()
        assert 'Boss1' in loaded._rollback_label.text()

    def test_refresh_without_a_part_is_a_no_op(self, panel):
        panel.refresh()          # must not raise
        assert panel._tree.topLevelItemCount() == 0


# ── Product chrome: rebuild from a feature marker ─────────────────────────────

class TestRollbackBarChrome:
    """Click a ⏸ marker to rebuild from that feature. DeCAD marks
    stay the debug jump and do not move the bar. Not a timeline.
    """

    def _marker(self, panel, name):
        item, _ = _row_for(panel, name)
        marker = panel._tree.itemWidget(item, 3)
        assert marker is not None
        return marker

    def test_every_feature_row_has_a_marker(self, loaded, part):
        for name in (f.name for f in part.features):
            marker = self._marker(loaded, name)
            assert marker.text() == '⏸'
            assert name in marker.toolTip()

    def _tree_order(self, panel):
        order = []
        for item in _rows(panel):
            data = item.data(0, Qt.ItemDataRole.UserRole)
            if not data:
                continue
            if data[0] == 'feature':
                order.append(data[1].name)
            elif data[0] == 'rollback_bar':
                order.append('BAR')
        return order

    def test_the_visual_bar_parks_at_the_end_when_idle(self, loaded):
        order = self._tree_order(loaded)
        assert order[-1] == 'BAR'
        texts = []
        for item in _rows(loaded):
            data = item.data(0, Qt.ItemDataRole.UserRole)
            if data and data[0] == 'rollback_bar':
                label = loaded._tree.itemWidget(item, 1)
                texts.append(label.text() if label is not None else '')
        assert texts
        assert any('rollback bar' in text for text in texts)

    def test_the_visual_bar_sits_after_the_parked_feature(self, loaded):
        loaded.rollback_to_feature('Boss1')
        order = self._tree_order(loaded)
        assert order.index('BAR') == order.index('Boss1') + 1
        assert order.index('hole') > order.index('BAR')
        assert order.index('Cut1') > order.index('BAR')

    def test_clicking_a_marker_rolls_back_and_asks_for_a_rebuild(self, loaded):
        seen = []
        selected = []
        loaded.rebuild_requested.connect(lambda: seen.append(1))
        loaded.feature_selected.connect(selected.append)
        assert loaded.rollback_to_feature('Boss1') is True
        assert loaded.rollback_feature_name == 'Boss1'
        assert loaded._part.rollback_feature_name == 'Boss1'
        assert seen == [1]
        assert selected == ['Boss1']
        assert loaded.selected_feature_name() == 'Boss1'

    def test_clicking_the_same_marker_rebuilds_again_without_a_new_undo(
            self, loaded, part):
        loaded.rollback_to_feature('Boss1')
        seen = []
        loaded.rebuild_requested.connect(lambda: seen.append(1))
        kinds = list(loaded.chrome_undo.kinds)
        depth = len(part._undo_stack)
        assert loaded.rollback_to_feature('Boss1') is True
        assert seen == [1]
        assert list(loaded.chrome_undo.kinds) == kinds
        assert len(part._undo_stack) == depth

    def test_unknown_feature_is_false_and_does_not_rebuild(self, loaded):
        seen = []
        loaded.rebuild_requested.connect(lambda: seen.append(1))
        assert loaded.rollback_to_feature('no-such-feature') is False
        assert seen == []
        assert loaded.rollback_feature_name is None

    def test_rebuild_all_clears_the_bar_and_asks_for_a_rebuild(self, loaded):
        loaded.rollback_to_feature('Cut1')
        seen = []
        loaded.rebuild_requested.connect(lambda: seen.append(1))
        assert loaded.clear_rollback_bar() is True
        assert loaded.rollback_feature_name is None
        assert loaded._part.rollback_index is None
        assert seen == [1]

    def test_rebuild_all_when_idle_is_false(self, loaded):
        seen = []
        loaded.rebuild_requested.connect(lambda: seen.append(1))
        assert loaded.clear_rollback_bar() is False
        assert seen == []

    def test_clicking_column_three_uses_the_chrome_path(self, loaded, part):
        seen = []
        loaded.rebuild_requested.connect(lambda: seen.append(1))
        item, _ = _row_for(loaded, 'Boss1')
        loaded._on_item_clicked(item, 3)
        assert loaded.rollback_feature_name == 'Boss1'
        assert seen == [1]
        assert len(part._undo_stack) == len(_build_part()._undo_stack)

    def test_a_decad_mark_click_does_not_move_the_bar(self, loaded):
        loaded.set_edit_marks({'Cut1': 'first_divergence'})
        jumped = []
        loaded.edit_mark_activated.connect(jumped.append)
        item, _ = _row_for(loaded, 'Cut1')
        loaded._on_item_clicked(item, 1)
        assert jumped == ['Cut1']
        assert loaded.rollback_feature_name is None
        assert loaded._part.rollback_index is None

    def test_chrome_marker_does_not_push_the_part_stack(self, loaded, part):
        depth = len(part._undo_stack)
        loaded.rollback_to_feature('Boss1')
        assert part.rollback_feature_name == 'Boss1'
        assert len(part._undo_stack) == depth
        assert not part.can_redo
        assert loaded.chrome_undo.kinds[-1] == 'tree_rollback'

    def test_restoring_rollback_on_rerun_does_not_push(self, loaded, part):
        loaded.rollback_to_feature('Boss1')
        rebuilt = _build_part()
        depth = len(rebuilt._undo_stack)
        loaded.load_part(rebuilt)
        assert rebuilt.rollback_feature_name == 'Boss1'
        assert len(rebuilt._undo_stack) == depth

    def test_a_missing_name_on_a_new_document_drops_the_bar(self, loaded):
        """Do not leak the parked name into a different file."""
        loaded.rollback_to_feature('Boss1')
        other = Part(units=UnitSystem(length=inch, angle=degree),
                     name='other', material=Material.aluminum())

        @other.sketch(other.XY_plane, name='only')
        def only(sk):
            sk.polyline([
                (0 * inch, 0 * inch), (1 * inch, 0 * inch),
                (1 * inch, 1 * inch), (0 * inch, 1 * inch),
            ])
            return sk

        loaded.load_part(other)
        assert loaded.rollback_feature_name is None
        assert other.rollback_index is None

    def test_chrome_focus_ctrl_z_restores_the_previous_bar(
            self, loaded, part):
        from kenforma.ui.undo_scope import dispatch_keyboard_undo

        depth = list(part._undo_stack)
        loaded.rollback_to_feature('Boss1')
        loaded.rollback_to_feature('Cut1')
        assert loaded.rollback_feature_name == 'Cut1'

        assert dispatch_keyboard_undo(
            editor_focused=False, chrome_focused=True,
            part=part, editor=None, chrome=loaded.chrome_undo) is True
        assert loaded.rollback_feature_name == 'Boss1'
        assert part.rollback_feature_name == 'Boss1'
        assert list(part._undo_stack) == depth

    def test_viewport_ctrl_z_after_a_marker_undoes_the_last_program_edit(
            self, loaded, part):
        from kenforma.ui.undo_scope import dispatch_keyboard_undo

        loaded.rollback_to_feature('Cut1')
        feature = part.get_feature('Boss1')
        part.suppress(feature)
        assert part.get_feature('Boss1').suppressed

        assert dispatch_keyboard_undo(
            editor_focused=False, chrome_focused=False,
            part=part, editor=None, chrome=loaded.chrome_undo) is True
        assert part.get_feature('Boss1').suppressed is False
        assert loaded.rollback_feature_name == 'Cut1'
        assert part.rollback_feature_name == 'Cut1'
        assert loaded.chrome_undo.can_undo


# ── Richer rollback-bar polish (Wave 112) ─────────────────────────────────────

class TestRollbackBarPolish:
    """Step ◀/▶, census chrome, and drag-to-park on the #642 bar.

    Not a FreeCAD timeline: DeCAD still does not move the bar, nothing
    is written into the ``.kenforma``, and exploring stays on
    ChromeUndoStack.
    """

    def test_idle_census_is_all_features(self, loaded, part):
        assert loaded.rollback_census() == (len(part.features), len(part.features))
        assert loaded.rollback_feature_name is None
        text = loaded._rollback_label.text()
        assert f'{len(part.features)}/{len(part.features)}' in text
        assert 'marker' in text

    def test_parked_census_names_the_active_count(self, loaded, part):
        loaded.rollback_to_feature('Boss1')
        # profile, Boss1 are active; hole + Cut1 sit after the bar.
        assert loaded.rollback_census() == (2, len(part.features))
        text = loaded._rollback_label.text()
        assert '2/4' in text
        assert 'Boss1' in text

    def test_a_cleared_panel_has_an_empty_census(self, panel):
        assert panel.rollback_census() == (0, 0)
        assert panel.can_rollback_step(-1) is False
        assert panel.can_rollback_step(1) is False
        assert panel.rollback_step(-1) is False

    def test_step_back_from_idle_parks_at_the_last_feature(
            self, loaded, part):
        seen = []
        loaded.rebuild_requested.connect(lambda: seen.append(1))
        assert loaded.can_rollback_step(-1) is True
        assert loaded.can_rollback_step(1) is False
        assert loaded.rollback_step(-1) is True
        assert loaded.rollback_feature_name == part.features[-1].name
        assert loaded.rollback_census() == (len(part.features), len(part.features))
        assert seen == [1]
        assert loaded.chrome_undo.kinds[-1] == 'tree_rollback'

    def test_step_forward_from_the_last_feature_rebuilds_all(self, loaded):
        loaded.rollback_to_feature('Cut1')
        assert loaded.can_rollback_step(1) is True
        assert loaded.rollback_step(1) is True
        assert loaded.rollback_feature_name is None
        assert 'marker' in loaded._rollback_label.text()
        assert loaded._rebuild_all_btn.isHidden()

    def test_step_back_from_the_first_feature_is_false(self, loaded):
        loaded.rollback_to_feature('profile')
        assert loaded.rollback_census() == (1, 4)
        assert loaded.can_rollback_step(-1) is False
        seen = []
        loaded.rebuild_requested.connect(lambda: seen.append(1))
        kinds = list(loaded.chrome_undo.kinds)
        assert loaded.rollback_step(-1) is False
        assert loaded.rollback_feature_name == 'profile'
        assert seen == []
        assert list(loaded.chrome_undo.kinds) == kinds

    def test_step_forward_includes_the_next_feature(self, loaded):
        loaded.rollback_to_feature('profile')
        assert loaded.rollback_step(1) is True
        assert loaded.rollback_feature_name == 'Boss1'
        assert loaded.rollback_census() == (2, 4)

    def test_step_does_not_push_the_part_stack(self, loaded, part):
        depth = len(part._undo_stack)
        loaded.rollback_step(-1)
        loaded.rollback_step(-1)
        assert len(part._undo_stack) == depth
        assert not part.can_redo
        assert loaded.chrome_undo.kinds[-1] == 'tree_rollback'

    def test_step_buttons_follow_the_census(self, loaded):
        assert not loaded._step_back_btn.isHidden()
        assert not loaded._step_fwd_btn.isHidden()
        assert loaded._step_back_btn.isEnabled()
        assert not loaded._step_fwd_btn.isEnabled()
        loaded.rollback_to_feature('profile')
        assert loaded._step_back_btn.isEnabled() is False
        assert loaded._step_fwd_btn.isEnabled() is True
        loaded.rollback_to_feature('Boss1')
        assert loaded._step_back_btn.isEnabled() is True
        assert loaded._step_fwd_btn.isEnabled() is True

    def test_clicking_step_back_walks_the_bar(self, loaded, part):
        loaded._step_back_btn.click()
        assert loaded.rollback_feature_name == part.features[-1].name
        loaded._step_back_btn.click()
        assert loaded.rollback_feature_name == part.features[-2].name

    def test_a_drag_from_idle_to_a_feature_is_one_chrome_undo(
            self, loaded, part):
        depth = len(part._undo_stack)
        kinds_before = list(loaded.chrome_undo.kinds)
        assert loaded.begin_rollback_drag() is True
        assert loaded.preview_rollback_at('Boss1') is True
        assert loaded.preview_rollback_at('profile') is True
        assert loaded.finish_rollback_drag() is True
        assert loaded.rollback_feature_name == 'profile'
        assert loaded.chrome_undo.kinds[len(kinds_before):] == ('tree_rollback',)
        assert len(part._undo_stack) == depth

        from kenforma.ui.undo_scope import dispatch_keyboard_undo
        assert dispatch_keyboard_undo(
            editor_focused=False, chrome_focused=True,
            part=part, editor=None, chrome=loaded.chrome_undo) is True
        assert loaded.rollback_feature_name is None

    def test_preview_without_a_drag_is_false(self, loaded):
        assert loaded.preview_rollback_at('Boss1') is False
        assert loaded.finish_rollback_drag() is False
        assert loaded.rollback_feature_name is None

    def test_a_drag_that_stays_put_does_not_push(self, loaded):
        loaded.rollback_to_feature('Boss1')
        kinds = list(loaded.chrome_undo.kinds)
        assert loaded.begin_rollback_drag() is True
        assert loaded.preview_rollback_at('Boss1') is True
        assert loaded.finish_rollback_drag() is False
        assert list(loaded.chrome_undo.kinds) == kinds

    def test_the_bar_handle_offers_a_drag_not_a_timeline(self, loaded):
        handle = _rollback_handle(loaded)
        assert handle.objectName() == 'rollback_bar_handle'
        tip = handle.toolTip().lower()
        assert 'drag' in tip
        assert 'timeline' in tip

    def test_pressing_the_handle_starts_a_drag(self, loaded):
        handle = _rollback_handle(loaded)
        handle.mousePressEvent(None)
        assert loaded.preview_rollback_at('Cut1') is True
        assert loaded.finish_rollback_drag() is True
        assert loaded.rollback_feature_name == 'Cut1'

    def test_release_after_the_handle_rebuilds_still_finishes(
            self, loaded, qapp):
        """Press → preview destroys the handle → release still ends the drag.

        The handle QLabel is rebuilt on every ``preview_rollback_at``.
        Without a viewport grab the MouseButtonRelease stays on the
        destroyed label, ``_bar_drag_origin`` leaks, and the bar keeps
        tracking the mouse.
        """
        from kenforma.ui.feature_tree import _NO_DRAG

        loaded.show()
        loaded.resize(268, 420)
        qapp.processEvents()
        viewport = loaded._tree.viewport()
        try:
            handle = _rollback_handle(loaded)
            handle.mousePressEvent(None)
            assert loaded._bar_drag_origin is not _NO_DRAG
            assert QWidget.mouseGrabber() is viewport

            assert loaded.preview_rollback_at('Boss1') is True
            rebuilt = _rollback_handle(loaded)
            assert rebuilt is not handle
            assert QWidget.mouseGrabber() is viewport

            finished = []
            real = loaded.finish_rollback_drag

            def wrapped():
                finished.append(True)
                return real()

            loaded.finish_rollback_drag = wrapped
            loaded.eventFilter(viewport, _mouse_release(viewport))
            assert finished == [True]
            assert loaded._bar_drag_origin is _NO_DRAG
            assert QWidget.mouseGrabber() is None
        finally:
            loaded.hide()

    def test_clearing_the_panel_cancels_a_bar_drag(self, loaded):
        from kenforma.ui.feature_tree import _NO_DRAG

        handle = _rollback_handle(loaded)
        handle.mousePressEvent(None)
        assert loaded._bar_drag_origin is not _NO_DRAG
        loaded.clear()
        assert loaded._bar_drag_origin is _NO_DRAG
        assert loaded.finish_rollback_drag() is False

    def test_a_decad_mark_still_does_not_move_the_bar(self, loaded):
        loaded.set_edit_marks({'Cut1': 'first_divergence'})
        jumped = []
        loaded.edit_mark_activated.connect(jumped.append)
        item, _ = _row_for(loaded, 'Cut1')
        loaded._on_item_clicked(item, 1)
        assert jumped == ['Cut1']
        assert loaded.rollback_feature_name is None
        assert loaded.rollback_census() == (4, 4)


# ── Presentation ──────────────────────────────────────────────────────────────

class TestTheScratchpadWording:
    """Round seven: the eye toggles say that what they change is gone
    on the next run. One wording for all three scratchpad panels --
    see kenforma.ui.scratchpad and tests/test_ui_scratchpad.py."""

    def test_a_visible_row_says_it_is_session_only(self, panel):
        from kenforma.ui.scratchpad import SESSION_ONLY
        btn = panel._make_eye_button(object(), True)
        assert SESSION_ONLY in btn.toolTip()

    def test_a_hidden_row_says_it_is_session_only(self, panel):
        from kenforma.ui.scratchpad import SESSION_ONLY
        btn = panel._make_eye_button(object(), False)
        assert SESSION_ONLY in btn.toolTip()

    def test_the_tooltip_still_says_what_a_click_does(self, panel):
        btn = panel._make_eye_button(object(), True)
        assert 'click to hide' in btn.toolTip()

    def test_a_sketch_eye_does_not_claim_session_only(self, panel):
        """#3416: sketch visibility persists with the document."""
        from types import SimpleNamespace

        from kenforma.ui.scratchpad import SESSION_ONLY

        target = SimpleNamespace(kind='sketch', name='profile', visible=True)
        btn = panel._make_eye_button(target, True)
        assert SESSION_ONLY not in btn.toolTip()
        assert 'click to hide' in btn.toolTip()


class TestBadges:

    @pytest.mark.parametrize('kind,badge', [
        ('sketch', 'SK'), ('extrude', 'EX'), ('cut_extrude', 'CUT'),
        ('revolve', 'REV'), ('pattern_linear', 'PAT'), ('plane', 'PLN'),
    ])
    def test_known_kinds_have_short_badges(self, kind, badge):
        assert _kind_badge(kind) == badge

    def test_an_unknown_kind_falls_back_to_three_letters(self):
        assert _kind_badge('loft') == 'LOF'
        assert _kind_badge('chamfer') == 'CHA'

    def test_the_fallback_is_upper_case(self):
        assert _kind_badge('shell').isupper()


# ── DeCAD prefix-report marks ─────────────────────────────────────────────────

def _name_label(panel, name):
    item, _ = _row_for(panel, name)
    return panel._tree.itemWidget(item, 1)


class TestEditDebugMarks:

    def test_rows_start_unmarked(self, loaded):
        assert loaded.edit_mark('Boss1') is None
        assert '●' not in _name_label(loaded, 'Boss1').text()
        assert '◆' not in _name_label(loaded, 'Cut1').text()

    def test_first_divergence_paints_a_mark(self, loaded):
        loaded.set_edit_marks({'Boss1': 'first_divergence'})
        assert loaded.edit_mark('Boss1') == 'first_divergence'
        assert '●' in _name_label(loaded, 'Boss1').text()
        assert 'start looking here' in _name_label(loaded, 'Boss1').toolTip()
        assert '●' not in _name_label(loaded, 'Cut1').text()

    def test_silent_interior_paints_a_different_mark(self, loaded):
        loaded.set_edit_marks({'Cut1': 'silent_interior'})
        assert '◆' in _name_label(loaded, 'Cut1').text()
        assert 'Silent interior' in _name_label(loaded, 'Cut1').toolTip()
        assert '◆' not in _name_label(loaded, 'Boss1').text()

    def test_both_marks_share_a_row(self, loaded):
        loaded.set_edit_marks({'Cut1': 'both'})
        text = _name_label(loaded, 'Cut1').text()
        assert '●' in text and '◆' in text

    def test_marks_survive_a_rerun(self, loaded):
        loaded.set_edit_marks({'Boss1': 'first_divergence'})
        loaded.load_part(_build_part())
        assert loaded.edit_mark('Boss1') == 'first_divergence'
        assert '●' in _name_label(loaded, 'Boss1').text()

    def test_clearing_marks_removes_the_glyph(self, loaded):
        loaded.set_edit_marks({'Boss1': 'first_divergence'})
        loaded.clear_edit_marks()
        assert loaded.edit_mark('Boss1') is None
        assert '●' not in _name_label(loaded, 'Boss1').text()

    def test_select_feature_jumps_to_the_row(self, loaded):
        selected = []
        loaded.feature_selected.connect(selected.append)
        assert loaded.select_feature('Cut1') is True
        assert selected == ['Cut1']
        assert loaded.selected_feature_name() == 'Cut1'

    def test_select_feature_unknown_is_false(self, loaded):
        assert loaded.select_feature('no-such-feature') is False
        assert loaded.selected_feature_name() is None

    def test_clicking_a_marked_row_still_selects(self, loaded):
        loaded.set_edit_marks({'Cut1': 'first_divergence'})
        selected = []
        loaded.feature_selected.connect(selected.append)
        item, _ = _row_for(loaded, 'Cut1')
        loaded._on_item_clicked(item, 1)
        assert selected == ['Cut1']
        assert not _row_for(loaded, 'Cut1')[1].suppressed

    def test_a_failed_mark_paints_red(self, loaded):
        loaded.set_edit_marks({'Cut1': 'failed'})
        assert loaded.edit_mark('Cut1') == 'failed'
        assert '✕' in _name_label(loaded, 'Cut1').text()
        assert 'Failed feature' in _name_label(loaded, 'Cut1').toolTip()
        assert '✕' not in _name_label(loaded, 'Boss1').text()

    def test_failed_and_silent_share_a_row(self, loaded):
        loaded.set_edit_marks({'Cut1': 'failed+silent_interior'})
        text = _name_label(loaded, 'Cut1').text()
        assert '✕' in text and '◆' in text

    def test_clicking_a_failed_mark_activates_the_jump(self, loaded):
        loaded.set_edit_marks({'Cut1': 'failed'})
        jumped = []
        loaded.edit_mark_activated.connect(jumped.append)
        item, _ = _row_for(loaded, 'Cut1')
        loaded._on_item_clicked(item, 1)
        assert jumped == ['Cut1']
        assert loaded.selected_feature_name() == 'Cut1'

    def test_activating_a_failed_mark_jumps(self, loaded):
        loaded.set_edit_marks({'Boss1': 'failed'})
        jumped = []
        loaded.edit_mark_activated.connect(jumped.append)
        item, _ = _row_for(loaded, 'Boss1')
        loaded._on_item_activated(item, 1)
        assert jumped == ['Boss1']
        assert loaded.selected_feature_name() == 'Boss1'

    def test_activating_an_unmarked_row_does_not_jump(self, loaded):
        jumped = []
        loaded.edit_mark_activated.connect(jumped.append)
        item, _ = _row_for(loaded, 'Boss1')
        loaded._on_item_activated(item, 1)
        assert jumped == []


class TestFeatureEditMenu:

    def _stamp_hole(self, loaded, name='Cut1'):
        item, feature = _row_for(loaded, name)
        feature.params['hole_kind'] = 'simple'
        feature.params['hole_size'] = 'M8'
        feature.params['hole_through'] = True
        return item, feature

    def test_a_hole_row_offers_edit_above_rollback(self, loaded):
        _, feature = self._stamp_hole(loaded)
        keys = [key for key, _label in loaded._context_actions(feature)]
        assert keys[0] == 'edit'
        assert 'rollback' in keys
        assert 'Edit hole "Cut1"' in loaded._context_actions(feature)[0][1]

    def test_an_extrude_offers_edit_above_rollback(self, loaded):
        _, feature = _row_for(loaded, 'Boss1')
        keys = [key for key, _label in loaded._context_actions(feature)]
        assert keys[0] == 'edit'
        assert 'rollback' in keys
        assert 'Edit extrude "Boss1"' in loaded._context_actions(feature)[0][1]
        assert 'hide' not in keys
        from kenforma.ui.grouped_menu import flatten_sections
        assert flatten_sections(loaded._context_menu_sections(feature)) == [
            'edit', 'suppress', 'rename', 'separator', 'move_up', 'move_down',
            'separator', 'View', 'rollback',
        ]

    def test_a_sketch_offers_hide_with_edit(self, loaded):
        _, feature = _row_for(loaded, 'profile')
        keys = [key for key, _label in loaded._context_actions(feature)]
        assert keys[:4] == ['edit', 'hide', 'suppress', 'rename']
        assert loaded._context_actions(feature)[0][1] == 'Edit Sketch "profile"'
        assert keys.index('rename') > keys.index('suppress')
        assert keys[4] == 'import_dxf'
        assert dict(loaded._context_actions(feature))['import_dxf'] == 'Import DXF…'

    def test_every_emitted_tree_key_is_in_tree_groups(self, loaded):
        from kenforma.ui.grouped_menu import TREE_GROUPS
        for _item, feature in _feature_rows(loaded):
            keys = [key for key, _label in loaded._context_actions(feature)]
            unknown = [key for key in keys if key not in TREE_GROUPS]
            assert unknown == [], feature.name
        solid = [key for key, _label in loaded._solid_context_actions()]
        assert all(key in TREE_GROUPS for key in solid)

    def test_a_cut_offers_edit(self, loaded):
        _, feature = _row_for(loaded, 'Cut1')
        assert loaded._context_actions(feature)[0][0] == 'edit'
        assert 'Edit cut "Cut1"' in loaded._context_actions(feature)[0][1]

    def test_a_fillet_offers_edit(self, loaded):
        from types import SimpleNamespace
        fillet = SimpleNamespace(name='Round1', kind='fillet',
                                 params={'radius_si': 0.001})
        keys = [key for key, _label in loaded._context_actions(fillet)]
        assert keys[0] == 'edit'
        assert 'rollback' in keys
        assert 'Edit fillet "Round1"' in loaded._context_actions(fillet)[0][1]

    def test_a_revolve_offers_edit(self, loaded):
        from types import SimpleNamespace
        hub = SimpleNamespace(name='Hub', kind='revolve',
                              params={'angle_deg': 360.0})
        keys = [key for key, _label in loaded._context_actions(hub)]
        assert keys[0] == 'edit'
        assert 'Edit revolve "Hub"' in loaded._context_actions(hub)[0][1]

    def test_a_chamfer_offers_edit(self, loaded):
        from types import SimpleNamespace
        chamfer = SimpleNamespace(name='Break1', kind='chamfer',
                                  params={'distance_si': 0.001})
        keys = [key for key, _label in loaded._context_actions(chamfer)]
        assert keys[0] == 'edit'
        assert 'rollback' in keys
        assert 'Edit chamfer "Break1"' in loaded._context_actions(chamfer)[0][1]

    def test_a_loft_offers_edit(self, loaded):
        from types import SimpleNamespace
        loft = SimpleNamespace(name='Duct', kind='loft',
                               params={'sketches': ['inlet', 'outlet']})
        keys = [key for key, _label in loaded._context_actions(loft)]
        assert keys[0] == 'edit'
        assert 'rollback' in keys
        assert 'Edit loft "Duct"' in loaded._context_actions(loft)[0][1]

    def test_a_draft_offers_edit(self, loaded):
        from types import SimpleNamespace
        taper = SimpleNamespace(name='Taper', kind='draft',
                                params={'angle_si': 0.087})
        keys = [key for key, _label in loaded._context_actions(taper)]
        assert keys[0] == 'edit'
        assert 'Edit draft "Taper"' in loaded._context_actions(taper)[0][1]

    def test_a_shell_offers_edit(self, loaded):
        from types import SimpleNamespace
        shell = SimpleNamespace(name='Skin', kind='shell',
                                params={'thickness_si': 0.002})
        keys = [key for key, _label in loaded._context_actions(shell)]
        assert keys[0] == 'edit'
        assert 'rollback' in keys
        assert 'Edit shell "Skin"' in loaded._context_actions(shell)[0][1]

    def test_a_rib_offers_edit(self, loaded):
        from types import SimpleNamespace
        gusset = SimpleNamespace(name='Gusset', kind='rib',
                                 params={'thickness_si': 0.004})
        keys = [key for key, _label in loaded._context_actions(gusset)]
        assert keys[0] == 'edit'
        assert 'rollback' in keys
        assert 'Edit rib "Gusset"' in loaded._context_actions(gusset)[0][1]

    def test_a_thicken_offers_edit(self, loaded):
        from types import SimpleNamespace
        node = SimpleNamespace(name='Coat', kind='thicken',
                               params={'thickness_si': 0.002})
        keys = [key for key, _label in loaded._context_actions(node)]
        assert keys[0] == 'edit'
        assert 'Edit thicken "Coat"' in loaded._context_actions(node)[0][1]

    def test_an_offset_face_offers_edit(self, loaded):
        from types import SimpleNamespace
        node = SimpleNamespace(name='Raise', kind='offset_face',
                               params={'distance_si': 0.002})
        keys = [key for key, _label in loaded._context_actions(node)]
        assert keys[0] == 'edit'
        assert 'Edit offset face "Raise"' in loaded._context_actions(node)[0][1]

    def test_a_delete_face_offers_edit(self, loaded):
        from types import SimpleNamespace
        node = SimpleNamespace(name='Heal', kind='delete_face',
                               params={'faces': ['Boss.top']})
        keys = [key for key, _label in loaded._context_actions(node)]
        assert keys[0] == 'edit'
        assert 'Edit delete face "Heal"' in loaded._context_actions(node)[0][1]

    def test_a_sweep_offers_edit(self, loaded):
        from types import SimpleNamespace
        sweep = SimpleNamespace(name='Rail1', kind='sweep',
                                params={'length_si': 0.012})
        keys = [key for key, _label in loaded._context_actions(sweep)]
        assert keys[0] == 'edit'
        assert 'rollback' in keys
        assert 'Edit sweep "Rail1"' in loaded._context_actions(sweep)[0][1]

    def test_a_mirror_offers_edit(self, loaded):
        from types import SimpleNamespace
        flip = SimpleNamespace(name='Flip1', kind='mirror',
                               params={'feature': 'Boss1'})
        keys = [key for key, _label in loaded._context_actions(flip)]
        assert keys[0] == 'edit'
        assert 'rollback' in keys
        assert 'Edit mirror "Flip1"' in loaded._context_actions(flip)[0][1]

    def test_a_linear_pattern_offers_edit(self, loaded):
        from types import SimpleNamespace
        row = SimpleNamespace(name='HolePattern', kind='pattern_linear',
                              params={'spacing_si': 0.020, 'count': 4})
        keys = [key for key, _label in loaded._context_actions(row)]
        assert keys[0] == 'edit'
        assert 'Edit pattern "HolePattern"' in loaded._context_actions(row)[0][1]

    def test_a_circular_pattern_offers_edit(self, loaded):
        from types import SimpleNamespace
        ring = SimpleNamespace(name='BoltPattern', kind='pattern_circular',
                               params={'count': 6})
        keys = [key for key, _label in loaded._context_actions(ring)]
        assert keys[0] == 'edit'
        assert 'Edit circular pattern "BoltPattern"' in (
            loaded._context_actions(ring)[0][1])

    def test_activating_a_hole_requests_the_edit(self, loaded):
        item, _ = self._stamp_hole(loaded)
        asked = []
        loaded.feature_edit_requested.connect(asked.append)
        loaded._on_item_activated(item, 1)
        assert asked == ['Cut1']
        assert loaded.selected_feature_name() == 'Cut1'

    def test_activating_an_extrude_requests_the_edit(self, loaded):
        asked = []
        loaded.feature_edit_requested.connect(asked.append)
        item, _ = _row_for(loaded, 'Boss1')
        loaded._on_item_activated(item, 1)
        assert asked == ['Boss1']
        assert loaded.selected_feature_name() == 'Boss1'

    def test_activating_a_fillet_requests_the_edit(self, loaded):
        asked = []
        loaded.feature_edit_requested.connect(asked.append)
        item, feature = _row_for(loaded, 'Boss1')
        feature.kind = 'fillet'
        feature.params = {'radius_si': 0.001}
        loaded._on_item_activated(item, 1)
        assert asked == ['Boss1']

    def test_activating_a_chamfer_requests_the_edit(self, loaded):
        asked = []
        loaded.feature_edit_requested.connect(asked.append)
        item, feature = _row_for(loaded, 'Boss1')
        feature.kind = 'chamfer'
        feature.params = {'distance_si': 0.001}
        loaded._on_item_activated(item, 1)
        assert asked == ['Boss1']

    def test_activating_a_loft_requests_the_edit(self, loaded):
        asked = []
        loaded.feature_edit_requested.connect(asked.append)
        item, feature = _row_for(loaded, 'Boss1')
        feature.kind = 'loft'
        feature.params = {'sketches': ['inlet', 'outlet']}
        loaded._on_item_activated(item, 1)
        assert asked == ['Boss1']

    def test_activating_a_draft_requests_the_edit(self, loaded):
        asked = []
        loaded.feature_edit_requested.connect(asked.append)
        item, feature = _row_for(loaded, 'Boss1')
        feature.kind = 'draft'
        feature.params = {'angle_si': 0.087}
        loaded._on_item_activated(item, 1)
        assert asked == ['Boss1']

    def test_activating_a_shell_requests_the_edit(self, loaded):
        asked = []
        loaded.feature_edit_requested.connect(asked.append)
        item, feature = _row_for(loaded, 'Boss1')
        feature.kind = 'shell'
        feature.params = {'thickness_si': 0.002}
        loaded._on_item_activated(item, 1)
        assert asked == ['Boss1']

    def test_activating_a_rib_requests_the_edit(self, loaded):
        asked = []
        loaded.feature_edit_requested.connect(asked.append)
        item, feature = _row_for(loaded, 'Boss1')
        feature.kind = 'rib'
        feature.params = {'thickness_si': 0.004}
        loaded._on_item_activated(item, 1)
        assert asked == ['Boss1']

    def test_activating_a_sweep_requests_the_edit(self, loaded):
        asked = []
        loaded.feature_edit_requested.connect(asked.append)
        item, feature = _row_for(loaded, 'Boss1')
        feature.kind = 'sweep'
        feature.params = {'length_si': 0.012}
        loaded._on_item_activated(item, 1)
        assert asked == ['Boss1']

    def test_a_decad_mark_still_jumps_instead_of_editing(self, loaded):
        item, _ = self._stamp_hole(loaded)
        loaded.set_edit_marks({'Cut1': 'first_divergence'})
        asked, jumped = [], []
        loaded.feature_edit_requested.connect(asked.append)
        loaded.edit_mark_activated.connect(jumped.append)
        loaded._on_item_activated(item, 1)
        assert jumped == ['Cut1']
        assert asked == []


# ── Feature reorder (Wave 114) ────────────────────────────────────────────────

class TestFeatureReorderMenu:
    """Move up / down on the tree. The AST swap is cloud-tier."""

    def test_every_feature_offers_move_above_rollback(self, loaded):
        _, feature = _row_for(loaded, 'Boss1')
        keys = [key for key, _label in loaded._context_actions(feature)]
        assert 'move_up' in keys
        assert 'move_down' in keys
        assert keys.index('move_up') < keys.index('rollback')

    def test_the_first_feature_cannot_move_up(self, loaded, part):
        first = part.features[0]
        assert loaded.can_reorder_feature(first, -1) is False
        assert loaded.can_reorder_feature(first, 1) is True

    def test_the_last_feature_cannot_move_down(self, loaded, part):
        last = part.features[-1]
        assert loaded.can_reorder_feature(last, 1) is False
        assert loaded.can_reorder_feature(last, -1) is True

    def test_a_middle_feature_can_move_either_way(self, loaded):
        _, feature = _row_for(loaded, 'Boss1')
        assert loaded.can_reorder_feature(feature, -1) is True
        assert loaded.can_reorder_feature(feature, 1) is True

    def test_the_labels_name_the_feature(self, loaded):
        _, feature = _row_for(loaded, 'Boss1')
        labels = {key: label for key, label in loaded._context_actions(feature)}
        assert 'Boss1' in labels['move_up']
        assert 'Boss1' in labels['move_down']


# ── FreeCAD-style timeline strip (Wave 113) ───────────────────────────────────

class TestFeatureTimelineChrome:
    """Horizontal history player under the #642 / #719 bar.

    Not a redo of rollback-bar census / step / drag: play from idle
    starts at the first feature, while ``rollback_step(-1)`` still
    parks on the last. The strip is session chrome — nothing is
    written into the ``.kenforma``.
    """

    def test_a_loaded_panel_paints_the_strip(self, loaded, part):
        assert not loaded._timeline_strip.isHidden()
        assert loaded._timeline_strip.pill_names() == tuple(
            f.name for f in part.features)
        view = loaded.feature_timeline_view()
        assert view.playhead is None
        assert view.names() == tuple(f.name for f in part.features)

    def test_play_from_idle_starts_at_the_first_not_the_last(
            self, loaded, part):
        seen = []
        loaded.rebuild_requested.connect(lambda: seen.append(1))
        assert loaded.rollback_step(-1) is True
        assert loaded.rollback_feature_name == part.features[-1].name
        loaded.clear_rollback_bar()
        seen.clear()
        assert loaded.timeline_play_step() is True
        assert loaded.rollback_feature_name == part.features[0].name
        assert loaded.rollback_feature_name != part.features[-1].name
        assert seen == [1]
        assert loaded.chrome_undo.kinds[-1] == 'tree_rollback'
        assert loaded._timeline_strip.pill_for('profile').property(
            'timeline_state') == 'playhead'

    def test_play_walks_forward_then_clears(self, loaded):
        assert loaded.timeline_play_step() is True
        assert loaded.rollback_feature_name == 'profile'
        assert loaded.timeline_play_step() is True
        assert loaded.rollback_feature_name == 'Boss1'
        loaded.timeline_play_step()
        loaded.timeline_play_step()
        assert loaded.rollback_feature_name == 'Cut1'
        assert loaded.timeline_play_step() is True
        assert loaded.rollback_feature_name is None
        assert 'marker' in loaded._rollback_label.text()

    def test_restart_jumps_to_the_first_feature(self, loaded):
        loaded.rollback_to_feature('Cut1')
        assert loaded.timeline_restart() is True
        assert loaded.rollback_feature_name == 'profile'
        assert loaded.timeline_restart() is False

    def test_scrub_parks_via_the_same_chrome_path(self, loaded, part):
        depth = len(part._undo_stack)
        assert loaded.timeline_scrub('Boss1') is True
        assert loaded.rollback_feature_name == 'Boss1'
        assert loaded._part.rollback_feature_name == 'Boss1'
        assert len(part._undo_stack) == depth
        assert loaded._timeline_strip.pill_for('Boss1').property(
            'timeline_state') == 'playhead'
        assert loaded._timeline_strip.pill_for('Cut1').property(
            'timeline_state') == 'future'

    def test_clicking_a_pill_scrubs(self, loaded):
        loaded._timeline_strip.pill_for('hole').click()
        assert loaded.rollback_feature_name == 'hole'

    def test_clicking_play_walks_the_player(self, loaded, part):
        loaded._timeline_strip._play_btn.click()
        assert loaded.rollback_feature_name == part.features[0].name

    def test_clicking_restart_jumps_to_the_first(self, loaded):
        loaded.rollback_to_feature('Cut1')
        loaded._timeline_strip._restart_btn.click()
        assert loaded.rollback_feature_name == 'profile'

    def test_a_cleared_panel_hides_the_strip(self, loaded):
        loaded.clear()
        assert loaded._timeline_strip.isHidden()
        assert loaded.feature_timeline_view().nodes == ()
        assert loaded.timeline_play_step() is False
        assert loaded.timeline_restart() is False

    def test_play_does_not_push_the_part_stack(self, loaded, part):
        depth = len(part._undo_stack)
        loaded.timeline_play_step()
        loaded.timeline_play_step()
        assert len(part._undo_stack) == depth
        assert not part.can_redo
        assert loaded.chrome_undo.kinds[-1] == 'tree_rollback'

    def test_a_decad_mark_still_does_not_move_the_playhead(self, loaded):
        loaded.set_edit_marks({'Cut1': 'first_divergence'})
        jumped = []
        loaded.edit_mark_activated.connect(jumped.append)
        item, _ = _row_for(loaded, 'Cut1')
        loaded._on_item_clicked(item, 1)
        assert jumped == ['Cut1']
        assert loaded.rollback_feature_name is None
        assert loaded.feature_timeline_view().playhead is None


# ── History-player scrub: suppress-rebuild (Wave 115) ─────────────────────────

class TestTimelineScrubSuppressRebuild:
    """Drag the strip: playhead follows, rebuild waits for release.

    Not a redo of #719 (that live-snaps the yellow bar and rebuilds
    on every preview) or #726 (click / ▶ / ↺). The measurable claim
    is: N pill previews → one ``rebuild_requested`` on finish.
    """

    def test_a_multi_pill_scrub_rebuilds_once(self, loaded, part):
        seen = []
        loaded.rebuild_requested.connect(lambda: seen.append(1))
        depth = len(part._undo_stack)
        kinds_before = list(loaded.chrome_undo.kinds)
        assert loaded.begin_timeline_scrub() is True
        assert loaded.is_timeline_scrubbing is True
        assert loaded.preview_timeline_scrub('profile') is True
        assert loaded.preview_timeline_scrub('Boss1') is True
        assert loaded.preview_timeline_scrub('hole') is True
        assert loaded.preview_timeline_scrub('Cut1') is True
        assert seen == []
        assert loaded.rollback_feature_name == 'Cut1'
        assert loaded._timeline_strip.pill_for('Cut1').property(
            'timeline_state') == 'playhead'
        assert loaded._timeline_strip.pill_for('profile').property(
            'timeline_state') == 'built'
        assert '4/4' in loaded._rollback_label.text()
        assert loaded.finish_timeline_scrub() is True
        assert seen == [1]
        assert loaded.is_timeline_scrubbing is False
        assert loaded.rollback_feature_name == 'Cut1'
        assert loaded.chrome_undo.kinds[len(kinds_before):] == ('tree_rollback',)
        assert len(part._undo_stack) == depth

    def test_preview_without_a_scrub_is_false(self, loaded):
        seen = []
        loaded.rebuild_requested.connect(lambda: seen.append(1))
        assert loaded.preview_timeline_scrub('Boss1') is False
        assert loaded.finish_timeline_scrub() is False
        assert loaded.rollback_feature_name is None
        assert seen == []

    def test_scrub_back_to_origin_does_not_rebuild(self, loaded):
        loaded.rollback_to_feature('Boss1')
        seen = []
        loaded.rebuild_requested.connect(lambda: seen.append(1))
        kinds = list(loaded.chrome_undo.kinds)
        assert loaded.begin_timeline_scrub() is True
        assert loaded.preview_timeline_scrub('Cut1') is True
        assert loaded.preview_timeline_scrub('Boss1') is True
        assert loaded.finish_timeline_scrub() is False
        assert seen == []
        assert list(loaded.chrome_undo.kinds) == kinds
        assert loaded.rollback_feature_name == 'Boss1'

    def test_the_end_pad_parks_idle_without_mid_scrub_rebuild(self, loaded):
        loaded.rollback_to_feature('Boss1')
        seen = []
        loaded.rebuild_requested.connect(lambda: seen.append(1))
        assert loaded.begin_timeline_scrub() is True
        assert loaded.preview_timeline_scrub(None) is True
        assert loaded.rollback_feature_name is None
        assert loaded._timeline_strip.rest_pad().property(
            'timeline_state') == 'playhead'
        assert seen == []
        assert loaded.finish_timeline_scrub() is True
        assert seen == [1]
        assert loaded.rollback_feature_name is None
        assert 'marker' in loaded._rollback_label.text()

    def test_clicking_the_end_pad_clears_the_bar(self, loaded):
        loaded.rollback_to_feature('hole')
        loaded._timeline_strip.rest_pad().click()
        assert loaded.rollback_feature_name is None
        assert loaded.feature_timeline_view().playhead is None

    def test_strip_signals_drive_the_same_one_rebuild(self, loaded, part):
        seen = []
        loaded.rebuild_requested.connect(lambda: seen.append(1))
        loaded._timeline_strip.scrub_started.emit()
        loaded._timeline_strip.scrub_previewed.emit('Boss1')
        loaded._timeline_strip.scrub_previewed.emit('Cut1')
        assert seen == []
        assert loaded.rollback_feature_name == 'Cut1'
        loaded._timeline_strip.scrub_finished.emit()
        assert seen == [1]
        assert loaded.rollback_feature_name == 'Cut1'
        assert loaded.chrome_undo.kinds[-1] == 'tree_rollback'
        assert not part.can_redo

    def test_the_719_bar_drag_still_rebuilds_on_each_preview(self, loaded):
        """Document the split: bar drag is live-rebuild; strip is not."""
        seen = []
        loaded.rebuild_requested.connect(lambda: seen.append(1))
        assert loaded.begin_rollback_drag() is True
        assert loaded.preview_rollback_at('Boss1') is True
        assert loaded.preview_rollback_at('Cut1') is True
        assert seen == [1, 1]
        assert loaded.finish_rollback_drag() is True
        assert seen == [1, 1]

    def test_part_tree_move_row_is_present_on_a_part_document(self, loaded):
        assert loaded.solid_move_available() is True
        assert loaded._solid_context_actions() == [('move_triad', 'Move')]

    def test_part_tree_move_row_is_absent_in_an_assembly(self, loaded):
        loaded.set_chrome_context(in_assembly=True)
        assert loaded.solid_move_available() is False
        assert loaded._solid_context_actions() == []

    def test_part_tree_move_row_is_absent_in_a_drawing(self, loaded):
        loaded.set_chrome_context(drawing_doc=True)
        assert loaded.solid_move_available() is False
        assert loaded._solid_context_actions() == []

    def test_part_tree_move_row_is_absent_while_a_sketch_is_sitting(
            self, loaded):
        loaded.set_chrome_context(sketch_active=True)
        assert loaded.solid_move_available() is False
        assert loaded._solid_context_actions() == []

    def test_part_tree_move_row_is_absent_while_the_rollback_bar_is_down(
            self, loaded, part):
        part.rollback_to('Boss1')
        loaded.load_part(part)
        assert loaded.solid_move_available() is False
        assert loaded._solid_context_actions() == []

    def test_a_decad_mark_still_does_not_move_during_scrub(self, loaded):
        loaded.set_edit_marks({'Cut1': 'first_divergence'})
        jumped = []
        loaded.edit_mark_activated.connect(jumped.append)
        item, _ = _row_for(loaded, 'Cut1')
        loaded._on_item_clicked(item, 1)
        assert jumped == ['Cut1']
        assert loaded.rollback_feature_name is None
        assert loaded.is_timeline_scrubbing is False
