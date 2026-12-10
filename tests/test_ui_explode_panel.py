"""
tests/test_ui_explode_panel.py
==============================
Offscreen tests for the Exploded Views dock.

The kernel apply/clear/hash path is ``tests/test_assembly_explode.py``.
This file is the chrome: two views list two rows, apply matches a
direct ``apply_explode``, collapse restores solved transforms, one
undo, source stays byte-identical, the tween model pins t=0 / 0.5 / 1
to 1e-12, reduce-motion jumps to t=1, animate end-hash equals apply,
and a part document disables the dock with the pinned tooltip.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtCore import QTimer                              # noqa: E402
from PyQt6.QtWidgets import QApplication, QTreeWidgetItem    # noqa: E402

from kenforma.assembly import Assembly, PartInstance         # noqa: E402
from kenforma.assembly.explode import (                      # noqa: E402
    _apply_explode_fraction,
    apply_explode,
    clear_explode,
    compute_explode_offsets,
    explode_state,
    explode_state_hash,
    instance_display_transform,
    instance_solved_transform,
)
from kenforma.part import Material, Part                     # noqa: E402
from kenforma.ui.explode_panel import (                      # noqa: E402
    ACTIVE_MARK,
    ANIMATE_LABEL,
    COLLAPSE_LABEL,
    EMPTY_VIEWS,
    PANEL_TITLE,
    PART_ONLY_TOOLTIP,
    REFUSE_ROW_NO_NAME,
    REFUSE_TICK_NO_TARGET,
    STATUS_APPLY,
    STATUS_CLEAR,
    STATUS_REFUSE,
    ExplodePanel,
    explode_active_name,
    explode_header_text,
    explode_tween_t,
    explode_view_rows,
    tween_offsets,
)
from kenforma.ui.undo_scope import ChromeUndoStack           # noqa: E402
from kenforma.units import UnitSystem, degree, mm            # noqa: E402

pytestmark = pytest.mark.display


class _Cube:
    def __init__(self, name='cube', side=0.010):
        self.name = name
        self._side = float(side)

    def bbox_si(self):
        s = self._side
        return (0.0, 0.0, 0.0), (s, s, s)


def _units():
    return UnitSystem('mm', 'degree')


def _attach(assembly, name, tx=0.0, ty=0.0, tz=0.0, part=None):
    inst = PartInstance(name, Path(f'{name}.kenforma'), part, assembly._units)
    inst.transform[0, 3] = float(tx)
    inst.transform[1, 3] = float(ty)
    inst.transform[2, 3] = float(tz)
    inst._initial_transform = inst.transform.copy()
    inst._assembly = assembly
    assembly._bind_visibility_clock(inst)
    inst._slot_index = len(assembly._instances)
    assembly._instances.append(inst)
    return inst


def _two_view_assembly():
    asm = Assembly(name='explode_case', units=_units())
    _attach(asm, 'base', part=_Cube('base'))
    _attach(asm, 'cover', tz=0.012, part=_Cube('cover'))
    asm.explode_view('service').step(
        instances=['cover'], direction='+Z', distance=20.0 * mm,
    )
    asm.explode_view('spread').step(
        instances=['cover'], direction='+X', distance=10.0 * mm,
    )
    return asm


def _part():
    part = Part(
        units=UnitSystem(length=mm, angle=degree),
        name='block',
        material=Material.aluminum(),
    )
    zero = 0.0 * mm
    side = 10.0 * mm

    @part.sketch(part.XY_plane, name='pad_profile')
    def pad_profile(sk):
        sk.polyline(
            [(zero, zero), (side, zero), (side, side), (zero, side)],
            name='outline',
        )
        return sk

    part.extrude(pad_profile, depth=10.0 * mm, name='Pad')
    return part


def _result(*, success=True, part=None, assembly=None):
    return SimpleNamespace(
        success=success, part=part, assembly=assembly, drawing=None,
    )


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def panel(qapp):
    p = ExplodePanel()
    yield p
    p.deleteLater()


def test_private_fraction_hook_is_not_a_public_export():
    import kenforma.assembly as assembly_pkg
    from kenforma.assembly import explode as explode_mod

    assert hasattr(explode_mod, '_apply_explode_fraction')
    assert hasattr(explode_mod, '_clear_explode_tween')
    assert '_apply_explode_fraction' not in getattr(assembly_pkg, '__all__', ())
    assert '_clear_explode_tween' not in getattr(assembly_pkg, '__all__', ())
    assert not hasattr(assembly_pkg, '_apply_explode_fraction')
    assert not hasattr(assembly_pkg, '_clear_explode_tween')


def test_two_views_list_two_rows(panel):
    asm = _two_view_assembly()
    panel.load(asm)
    assert explode_view_rows(asm) == ('service', 'spread')
    assert panel.row_names() == ('service', 'spread')
    assert panel._tree.topLevelItemCount() == 2
    assert EMPTY_VIEWS not in panel._caption.text()
    assert panel._caption.isHidden()
    assert panel._header.text() == 'Exploded Views  ·  2 views'


def test_empty_assembly_pins_the_empty_sentence(panel):
    asm = Assembly(name='empty', units=_units())
    panel.load(asm)
    assert panel.row_names() == ()
    assert panel._caption.text() == EMPTY_VIEWS
    assert not panel._caption.isHidden()
    assert panel._header.text() == 'Exploded Views  ·  0 views'


def test_apply_matches_direct_apply_explode(panel):
    asm = _two_view_assembly()
    panel.load(asm)
    panel.apply_named_view('service')
    via_panel = explode_state(asm)
    clear_explode(asm)
    apply_explode(asm, 'service')
    assert explode_state(asm) == via_panel
    assert explode_active_name(asm) == 'service'
    assert panel.is_row_bold('service')
    assert not panel.is_row_bold('spread')


def test_collapse_restores_solved_transforms(panel):
    asm = _two_view_assembly()
    panel.load(asm)
    before = {
        inst.name: instance_solved_transform(inst).copy()
        for inst in asm.instances
    }
    panel.apply_named_view('service')
    moved = False
    for inst in asm.instances:
        if not np.allclose(
                instance_display_transform(inst),
                instance_solved_transform(inst)):
            moved = True
            break
    assert moved
    panel.collapse()
    assert explode_active_name(asm) is None
    for inst in asm.instances:
        np.testing.assert_allclose(
            instance_display_transform(inst),
            instance_solved_transform(inst),
            atol=1e-15,
        )
        np.testing.assert_allclose(
            instance_solved_transform(inst),
            before[inst.name],
            atol=1e-15,
        )


def test_one_undo_returns_to_the_prior_state(panel):
    asm = _two_view_assembly()
    chrome = ChromeUndoStack()
    panel.bind_chrome(chrome)
    panel.load(asm)
    assert explode_active_name(asm) is None
    panel.apply_named_view('service')
    assert explode_active_name(asm) == 'service'
    assert chrome.kinds == ('explode',)
    assert chrome.undo() is True
    assert explode_active_name(asm) is None
    for inst in asm.instances:
        np.testing.assert_allclose(
            instance_display_transform(inst),
            instance_solved_transform(inst),
            atol=1e-15,
        )


def test_source_is_byte_identical_after_apply_clear_and_undo(panel):
    asm = _two_view_assembly()
    source = (
        '# Classification: UNCONTROLLED\n'
        'from kenforma.assembly import Assembly\n'
        "asm = Assembly(name='explode_case')\n"
    )
    held = source
    panel.bind_source(lambda: held)
    chrome = ChromeUndoStack()
    panel.bind_chrome(chrome)
    panel.load(asm)
    panel.apply_named_view('service')
    assert panel.source_text() == source
    panel.collapse()
    assert panel.source_text() == source
    chrome.undo()
    assert panel.source_text() == source
    chrome.undo()
    assert panel.source_text() == source


def test_tween_t0_t05_t1_against_full_offsets():
    asm = _two_view_assembly()
    view = next(v for v in asm.explode_views if v.name == 'service')
    full = compute_explode_offsets(asm, view)
    assert full
    zero = tween_offsets(asm, view, 0.0)
    assert set(zero) == set(full)
    for name, vec in zero.items():
        assert float(np.linalg.norm(vec)) < 1e-12
    half = tween_offsets(asm, view, 0.5)
    for name, vec in full.items():
        np.testing.assert_allclose(half[name], vec * 0.5, atol=1e-12)
    one = tween_offsets(asm, view, 1.0)
    for name, vec in full.items():
        assert float(np.linalg.norm(one[name] - vec)) < 1e-12


def test_tween_refuses_t_outside_unit_interval():
    asm = _two_view_assembly()
    view = next(v for v in asm.explode_views if v.name == 'service')
    with pytest.raises(ValueError, match='t must be in'):
        tween_offsets(asm, view, -0.1)
    with pytest.raises(ValueError, match='t must be in'):
        tween_offsets(asm, view, 1.1)
    with pytest.raises(ValueError, match='t must be in'):
        tween_offsets(asm, view, float('nan'))


def test_reduce_motion_jumps_straight_to_t1():
    assert explode_tween_t(reduce_motion=True) == 1.0
    assert explode_tween_t(reduce_motion=True, t=0.25) == 1.0
    assert explode_tween_t(reduce_motion=False, t=0.25) == 0.25
    with pytest.raises(ValueError, match='t must be in'):
        explode_tween_t(reduce_motion=False, t=2.0)


def test_fraction_hook_scales_and_t1_equals_apply():
    asm = _two_view_assembly()
    view = next(v for v in asm.explode_views if v.name == 'service')
    full = compute_explode_offsets(asm, view)
    _apply_explode_fraction(asm, 'service', 0.0)
    for inst in asm.instances:
        np.testing.assert_allclose(
            instance_display_transform(inst)[:3, 3],
            instance_solved_transform(inst)[:3, 3],
            atol=1e-12,
        )
    _apply_explode_fraction(asm, 'service', 0.5)
    cover = next(inst for inst in asm.instances if inst.name == 'cover')
    expected = instance_solved_transform(cover)[:3, 3] + full['cover'] * 0.5
    np.testing.assert_allclose(
        instance_display_transform(cover)[:3, 3], expected, atol=1e-12)
    _apply_explode_fraction(asm, 'service', 1.0)
    apply_hash = explode_state_hash(asm)
    other = _two_view_assembly()
    apply_explode(other, 'service')
    assert explode_state_hash(other) == apply_hash


def test_animate_end_hash_equals_direct_apply(panel, monkeypatch):
    monkeypatch.setenv('KENFORMA_REDUCE_MOTION', '1')
    asm = _two_view_assembly()
    panel.load(asm)
    panel.animate('service')
    animated = explode_state_hash(asm)
    other = _two_view_assembly()
    apply_explode(other, 'service')
    assert animated == explode_state_hash(other)
    assert explode_state(asm) == explode_state(other)


def test_decision_5_strings_are_pinned():
    assert PANEL_TITLE == 'Exploded Views'
    assert EMPTY_VIEWS == 'No explode views in this assembly'
    assert PART_ONLY_TOOLTIP == (
        'Exploded Views are available on assemblies only.')
    assert COLLAPSE_LABEL == 'Collapse'
    assert ANIMATE_LABEL == '▶ Animate'
    assert ACTIVE_MARK == '✓'
    assert STATUS_APPLY == 'Exploded view: {name}.'
    assert STATUS_CLEAR == 'Exploded view cleared.'
    assert STATUS_REFUSE == 'Exploded Views: {detail}'
    assert explode_header_text(0) == 'Exploded Views  ·  0 views'
    assert explode_header_text(1) == 'Exploded Views  ·  1 view'
    assert explode_header_text(2) == 'Exploded Views  ·  2 views'


def test_fraction_half_leaves_explode_state_and_reloads_unexploded():
    src = _two_view_assembly()
    before = explode_state(src)
    _apply_explode_fraction(src, 'service', 0.5)
    assert explode_state(src) == before
    assert src._active_explode is None
    payload = src.to_dict()
    assert payload['active_explode'] is None
    dst = _two_view_assembly()
    dst.load_explode_state(payload)
    assert dst.active_explode is None
    assert getattr(dst, '_explode_tween', None) is None
    for inst in dst.instances:
        np.testing.assert_allclose(
            instance_display_transform(inst),
            instance_solved_transform(inst),
            atol=1e-15,
        )


def test_fraction_half_then_clear_restores_display_and_cache():
    asm = _two_view_assembly()
    _apply_explode_fraction(asm, 'service', 0.5)
    clear_explode(asm)
    assert getattr(asm, '_explode_tween', None) is None
    assert asm._explode_offset_cache is None
    for inst in asm.instances:
        np.testing.assert_allclose(
            instance_display_transform(inst),
            instance_solved_transform(inst),
            atol=1e-15,
        )


def test_panel_load_mid_tween_leaves_committed_state(panel):
    asm = _two_view_assembly()
    panel.load(asm)
    before = explode_state(asm)
    panel._start_animation('service', collapsing=False, duration_s=10.0)
    assert getattr(asm, '_explode_tween', None) is not None
    assert panel._anim_timer is not None
    panel.load(asm)
    assert explode_state(asm) == before
    assert getattr(asm, '_explode_tween', None) is None
    assert panel._anim_timer is None
    for inst in asm.instances:
        np.testing.assert_allclose(
            instance_display_transform(inst),
            instance_solved_transform(inst),
            atol=1e-15,
        )


def test_vanished_view_mid_tween_stops_and_refuses(panel):
    asm = _two_view_assembly()
    panel.load(asm)
    messages = []
    panel.status_message.connect(messages.append)
    panel._start_animation('service', collapsing=False, duration_s=10.0)
    assert panel._anim_timer is not None
    del asm._explode_views['service']
    panel._on_anim_tick()
    assert panel._anim_timer is None
    assert getattr(asm, '_explode_tween', None) is None
    assert explode_state(asm)['active_explode'] is None
    assert messages
    assert messages[-1] == STATUS_REFUSE.format(
        detail="Explode view 'service' was not found.")
    for inst in asm.instances:
        np.testing.assert_allclose(
            instance_display_transform(inst),
            instance_solved_transform(inst),
            atol=1e-15,
        )


def test_tick_missing_target_refuses_without_raising(panel):
    asm = _two_view_assembly()
    panel.load(asm)
    messages = []
    panel.status_message.connect(messages.append)
    timer = QTimer(panel)
    panel._anim_timer = timer
    panel._anim_name = None
    timer.start(16)
    panel._on_anim_tick()
    assert panel._anim_timer is None
    assert not timer.isActive()
    assert messages[-1] == STATUS_REFUSE.format(detail=REFUSE_TICK_NO_TARGET)


def test_nameless_row_click_refuses_without_raising(panel):
    asm = _two_view_assembly()
    panel.load(asm)
    messages = []
    panel.status_message.connect(messages.append)
    item = QTreeWidgetItem()
    item.setText(0, '')
    panel._on_item_clicked(item, 0)
    assert explode_state(asm)['active_explode'] is None
    assert messages[-1] == STATUS_REFUSE.format(detail=REFUSE_ROW_NO_NAME)


def test_part_only_click_refuses_without_raising(panel):
    panel.load_part(_part())
    messages = []
    panel.status_message.connect(messages.append)
    item = QTreeWidgetItem()
    item.setText(0, 'service')
    panel._on_item_clicked(item, 0)
    assert messages
    assert messages[-1] == STATUS_REFUSE.format(detail=PART_ONLY_TOOLTIP)


def test_animate_clicked_false_is_not_the_view_name(panel, monkeypatch):
    monkeypatch.setenv('KENFORMA_REDUCE_MOTION', '1')
    asm = _two_view_assembly()
    panel.load(asm)
    panel._animate_btn.clicked.emit(False)
    assert explode_active_name(asm) in ('service', 'spread')
    assert explode_active_name(asm) != 'False'
    assert 'False' not in {view.name for view in asm.explode_views}


def test_part_only_disables_panel_with_pinned_tooltip(panel):
    panel.load_part(_part())
    assert panel.part_only is True
    assert panel.toolTip() == PART_ONLY_TOOLTIP
    assert panel.isEnabled() is False
    with pytest.raises(RuntimeError, match=PART_ONLY_TOOLTIP):
        panel.apply_named_view('service')


class TestWindowWiring:

    def test_part_only_disables_the_dock(self, qapp):
        from ._qt import require_editor_qt
        from ._ui_window import closing, without_gl

        require_editor_qt(allow_module_level=False)
        from kenforma.ui.mainwindow import KenformaMainWindow

        with without_gl():
            window = KenformaMainWindow()
        try:
            window._update_explode_views(_result(part=_part()))
            dock = window._explode_dock
            assert dock.isEnabled() is False
            assert dock.toolTip() == PART_ONLY_TOOLTIP
            assert window._explode_action.toolTip() == PART_ONLY_TOOLTIP
            assert window._explode_panel.part_only is True
        finally:
            closing(window, destroy=True)

    def test_assembly_run_lists_rows_and_does_not_write_source(self, qapp):
        from ._qt import require_editor_qt
        from ._ui_window import closing, without_gl

        require_editor_qt(allow_module_level=False)
        from kenforma.ui.mainwindow import KenformaMainWindow

        with without_gl():
            window = KenformaMainWindow()
        try:
            before = window._editor.text()
            asm = _two_view_assembly()
            window._update_explode_views(_result(assembly=asm))
            panel = window._explode_panel
            panel.bind_chrome(window._chrome_undo_stack())
            assert window._explode_dock.isEnabled() is True
            assert panel.row_names() == ('service', 'spread')
            panel.apply_named_view('service')
            panel.collapse()
            window._chrome_undo_stack().undo()
            assert window._editor.text() == before
        finally:
            closing(window, destroy=True)

    def test_view_menu_shows_and_raises(self, qapp):
        from ._qt import require_editor_qt
        from ._ui_window import closing, without_gl

        require_editor_qt(allow_module_level=False)
        from kenforma.ui.mainwindow import KenformaMainWindow

        with without_gl():
            window = KenformaMainWindow()
        try:
            window._settings().setValue('explodedViewsVisible', False)
            window._explode_dock.hide()
            window._explode_action.setChecked(False)
            assert window._explode_dock.isHidden()
            window._show_explode_dock()
            assert not window._explode_dock.isHidden()
            assert window._explode_action.isChecked()
            titles = [
                action.text().replace('&', '')
                for action in window.menuBar().actions()
                if action.menu() is not None
            ]
            view = next(
                action.menu()
                for action in window.menuBar().actions()
                if action.text().replace('&', '') == 'View'
            )
            labels = [a.text().replace('&', '') for a in view.actions()]
            assert 'Exploded Views' in labels
            assert 'View' in titles
        finally:
            closing(window, destroy=True)
