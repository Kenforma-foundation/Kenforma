"""Target and anchor choice for the keyboard viewport menu. No display."""

from __future__ import annotations

from types import SimpleNamespace

from kenforma.ui.keyboard_menu import (
    ANCHOR_CENTRE, ANCHOR_CURSOR, ANCHOR_SELECTION, KeyboardMenuPlan,
    MenuPick, apply_keyboard_menu_plan, clamp_inside_view,
    overlay_anchor_uv, overlay_hit_kind, resolve_keyboard_menu,
    view_centre,
)
from kenforma.ui.sketch_constraint import OverlayCircle, OverlayLine, OverlayPoint


class OverlayDimension:
    """Duck-typed dimension; the helper keys on the type name."""

    def __init__(self, text_pos, key='d1'):
        self.text_pos = text_pos
        self.key = key


def test_clamp_and_centre_stay_inside_the_view():
    assert clamp_inside_view(-10, 50, 200, 100) == (0.0, 50.0)
    assert clamp_inside_view(250, 120, 200, 100) == (199.0, 99.0)
    assert clamp_inside_view(10, 10, 0, 0) == (0.0, 0.0)
    assert view_centre(200, 100) == (100.0, 50.0)
    assert view_centre(1, 1) == (0.0, 0.0)


def test_overlay_anchor_uv_is_midpoint_point_or_centre():
    line = OverlayLine('L1', 'A', 'B', (0.0, 0.0), (0.02, 0.0))
    point = OverlayPoint('A', uv=(0.003, 0.004))
    circle = OverlayCircle('C1', 'O', center_uv=(0.005, 0.006))
    dim = OverlayDimension(text_pos=(20.0, 10.0))
    assert overlay_anchor_uv(line) == (0.01, 0.0)
    assert overlay_anchor_uv(point) == (0.003, 0.004)
    assert overlay_anchor_uv(circle) == (0.005, 0.006)
    assert overlay_anchor_uv(dim) == (0.02, 0.01)
    assert overlay_hit_kind(line) == 'line'
    assert overlay_hit_kind(point) == 'point'
    assert overlay_hit_kind(circle) == 'circle'
    assert overlay_hit_kind(dim) == ''


def test_sketch_selection_uses_projected_midpoint_and_clamps():
    line = OverlayLine('L1', 'A', 'B', (0.0, 0.0), (0.02, 0.0))
    plan = resolve_keyboard_menu(
        sketch_active=True,
        selected=(line,),
        cursor=(10.0, 10.0),
        view_size=(200.0, 100.0),
        project_uv=lambda uv: (500.0, -20.0),
    )
    assert plan.overlay is line
    assert plan.dimension is None
    assert plan.hit_kind == 'line'
    assert plan.uv == (0.01, 0.0)
    assert (plan.local_x, plan.local_y) == (199.0, 0.0)
    assert plan.anchor == ANCHOR_SELECTION


def test_sketch_dimension_selection_sets_uv_in_metres():
    dim = OverlayDimension(text_pos=(12.0, 8.0), key='len')
    plan = resolve_keyboard_menu(
        sketch_active=True,
        selected=(dim,),
        cursor=(10.0, 10.0),
        view_size=(200.0, 100.0),
        project_uv=lambda uv: (40.0, 30.0),
    )
    assert plan.dimension is dim
    assert plan.overlay is None
    assert plan.uv == (0.012, 0.008)
    assert plan.anchor == ANCHOR_SELECTION
    assert (plan.local_x, plan.local_y) == (40.0, 30.0)


def test_sketch_hover_then_empty_use_cursor_or_centre():
    line = OverlayLine('L1', 'A', 'B', (0.0, 0.0), (0.02, 0.0))
    hover = SimpleNamespace(entity=line, kind='line')
    hovered = resolve_keyboard_menu(
        sketch_active=True,
        hovered=hover,
        cursor=(30.0, 40.0),
        view_size=(200.0, 100.0),
    )
    assert hovered.overlay is line
    assert hovered.hit_kind == 'line'
    assert hovered.anchor == ANCHOR_CURSOR
    assert (hovered.local_x, hovered.local_y) == (30.0, 40.0)

    inside = resolve_keyboard_menu(
        sketch_active=True,
        cursor=(30.0, 40.0),
        view_size=(200.0, 100.0),
    )
    assert inside.overlay is None
    assert inside.anchor == ANCHOR_CURSOR

    outside = resolve_keyboard_menu(
        sketch_active=True,
        cursor=(300.0, 40.0),
        view_size=(200.0, 100.0),
    )
    assert outside.overlay is None
    assert outside.anchor == ANCHOR_CENTRE
    assert (outside.local_x, outside.local_y) == (100.0, 50.0)


def test_part_selected_face_then_hover_then_empty():
    pick = MenuPick(face='Pad.top', identifier='Pad.top', instance_index=0)
    selected = resolve_keyboard_menu(
        sketch_active=False,
        selected_face='Pad.top',
        selected_pick=pick,
        face_pick_point=(80.0, 90.0),
        cursor=(10.0, 10.0),
        view_size=(200.0, 100.0),
    )
    assert selected.pick is pick
    assert selected.anchor == ANCHOR_SELECTION
    assert (selected.local_x, selected.local_y) == (80.0, 90.0)

    hover = MenuPick(face='Pad.side_0', identifier='Pad.side_0')
    hovered = resolve_keyboard_menu(
        sketch_active=False,
        hover_pick=hover,
        cursor=(25.0, 35.0),
        view_size=(200.0, 100.0),
    )
    assert hovered.pick is hover
    assert hovered.anchor == ANCHOR_CURSOR

    empty = resolve_keyboard_menu(
        sketch_active=False,
        cursor=None,
        view_size=(200.0, 100.0),
    )
    assert empty.pick is None
    assert empty.anchor == ANCHOR_CENTRE
    assert (empty.local_x, empty.local_y) == (100.0, 50.0)


def test_part_stale_hover_outside_the_view_is_empty_centre():
    """B2: a leftover _last_pick_result is not a target once the cursor left."""
    stale = MenuPick(face='Pad.top', identifier='Pad.top')
    plan = resolve_keyboard_menu(
        sketch_active=False,
        hover_pick=stale,
        cursor=(300.0, 40.0),
        view_size=(200.0, 100.0),
    )
    assert plan.pick is None
    assert plan.anchor == ANCHOR_CENTRE
    assert (plan.local_x, plan.local_y) == (100.0, 50.0)


def test_apply_keyboard_menu_plan_writes_last_menu_fields():
    viewport = SimpleNamespace()
    plan = KeyboardMenuPlan(
        overlay='line', pick='face', uv=(0.01, 0.0),
        hit_kind='line', dimension='dim',
    )
    apply_keyboard_menu_plan(viewport, plan)
    assert viewport._last_menu_overlay == 'line'
    assert viewport._last_menu_pick == 'face'
    assert viewport._last_menu_uv == (0.01, 0.0)
    assert viewport._last_menu_dimension == 'dim'
    assert viewport._last_menu_hit_kind == 'line'
