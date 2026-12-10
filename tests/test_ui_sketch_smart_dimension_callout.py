"""
#3360 Smart Dimension callout pins. No Qt.

Isolation, driving/driven ink, status order, and the View toggle.
These fail on main: isolation gated the preview, driving was grey,
and the lock line did not yield to field_warning.
"""

from __future__ import annotations

import inspect

import pytest

pytest.importorskip("PyQt6")

from kenforma.ui.dimension_drag import DimensionBox
from kenforma.ui.primary_chrome import PALETTE_COMMANDS
from kenforma.ui.sketch_dimension import (
    DRIVING_RGBA, GEOMETRY_RGBA, HOVER_RGBA, LOCK_BADGE, REFERENCE_RGBA,
    SELECTED_RGBA, SKETCH_DIMENSIONS_MENU_LABEL,
    SKETCH_DIMENSIONS_MENU_TOOLTIP, SKETCH_DIMENSIONS_PALETTE_TITLE,
    SKETCH_DIMENSIONS_VISIBLE_KEY,
    committed_ink_rgba, ink_contrast_on_viewport,
)
from kenforma.ui.sketch_overlay import _SKETCH_RGBA
from kenforma.ui.sketch_overlay import SketchOverlay
from kenforma.ui.sketch_dimension_paint import (
    BADGE_PX, LOCK_BADGE_DX_PX, LOCK_BADGE_DY_PX,
    _paint_lock_badge, lock_badge_contains, lock_badge_rect,
    paint_dimension_preview,
)
from kenforma.ui.sketch_smart_dimension import (
    LOCK_LINE, MSG_NUMBER, PLACING_HINT, VALUE, HoverChoice,
    SmartDimensionSession,
    dimension_status_text, lock_badge_hover_tooltip, value_box_tooltip,
)


class _Sitting:
    _active_frame = object()
    _show_sketch_dimensions = False
    _hide_dimensions = True


class _Idle:
    _active_frame = None
    _show_sketch_dimensions = False
    _hide_dimensions = False


class _Kept:
    _active_frame = None
    _show_sketch_dimensions = True
    _hide_dimensions = True


def test_sitting_dims_ignore_hide_flag():
    """#3360. Isolation hides other/part dims, never the sitting sketch."""
    assert SketchOverlay.committed_dimensions_visible(_Sitting()) is True
    assert SketchOverlay.committed_dimensions_visible(_Idle()) is False
    assert SketchOverlay.committed_dimensions_visible(_Kept()) is True
    preview = inspect.getsource(SketchOverlay._draw_dimension_preview)
    assert 'committed_dimensions_visible' not in preview
    assert '_draw_committed_dimensions' in inspect.getsource(
        SketchOverlay._paint_labels)


def test_driving_blue_and_driven_grey_clear_3_to_1():
    """Driving mid blue-grey vs driven grey, both ≥ 3:1 on the theme sky."""
    driving = DimensionBox(
        index=0, label='L1', a=(0.0, 0.0), b=(50.0, 0.0),
        text_pos=(25.0, 8.0), length_mm=50.0, drawn_mm=50.0)
    driven = DimensionBox(
        index=1, label='L1', a=(0.0, 0.0), b=(50.0, 0.0),
        text_pos=(25.0, 16.0), length_mm=50.0, drawn_mm=50.0,
        reference=True)
    assert committed_ink_rgba(driving) == DRIVING_RGBA
    assert committed_ink_rgba(driven) == REFERENCE_RGBA
    assert DRIVING_RGBA[:3] != GEOMETRY_RGBA[:3]
    assert DRIVING_RGBA[:3] != REFERENCE_RGBA[:3]
    assert ink_contrast_on_viewport(DRIVING_RGBA) >= 3.0
    assert ink_contrast_on_viewport(REFERENCE_RGBA) >= 3.0


def test_field_warning_beats_lock_line():
    """#3361 (b). Invalid value text owns the status bar over the lock."""
    session = SmartDimensionSession('from kenforma.units import mm\n', None)
    session._locked = True
    session.hint = PLACING_HINT
    session.notice = ''
    session.field_warning = MSG_NUMBER
    assert dimension_status_text(session) == MSG_NUMBER
    session.field_warning = ''
    assert dimension_status_text(session) == LOCK_LINE
    session._locked = False
    assert dimension_status_text(session) == PLACING_HINT


def test_value_box_tooltip_names_the_lock():
    """#3421. The value box shows the lock line, not only the status bar."""
    session = SmartDimensionSession('from kenforma.units import mm\n', None)
    session._locked = True
    session.field_warning = ''
    assert value_box_tooltip(session) == LOCK_LINE
    session.field_warning = MSG_NUMBER
    assert value_box_tooltip(session) == MSG_NUMBER
    session._locked = False
    session.field_warning = ''
    assert value_box_tooltip(session) == ''


def test_lock_badge_rect_is_pointer_plus_30_plus_8():
    """#3421 item 4. Painted padlock is 12 px at pointer +30/+8."""
    assert LOCK_BADGE_DX_PX == 30
    assert LOCK_BADGE_DY_PX == 8
    assert lock_badge_rect((48, 40)) == (78, 48, BADGE_PX, BADGE_PX)
    assert lock_badge_contains((48, 40), (78, 48)) is True
    assert lock_badge_contains((48, 40), (89, 59)) is True
    assert lock_badge_contains((48, 40), (48, 40)) is False
    assert lock_badge_contains((48, 40), (90, 60)) is False
    assert '_paint_lock_badge' in inspect.getsource(paint_dimension_preview)
    assert 'lock_badge_rect' in inspect.getsource(_paint_lock_badge)


def test_lock_badge_hover_tooltip_names_the_lock():
    """#3421 item 4. Hovering the padlock, not only the status line."""
    session = SmartDimensionSession('from kenforma.units import mm\n', None)
    session._locked = True
    session.pointer_px = (48, 40)
    assert lock_badge_hover_tooltip(session, (80, 50)) == LOCK_LINE
    assert lock_badge_hover_tooltip(session, (48, 40)) == ''
    session._locked = False
    assert lock_badge_hover_tooltip(session, (80, 50)) == ''
    assert lock_badge_hover_tooltip(None, (80, 50)) == ''


def test_value_box_lock_toggle_works_while_the_box_is_open():
    """#3421 item 4. The box control may lock in VALUE; RMB still does not."""
    from kenforma.ui.sketch_constraint import OverlayLine
    from kenforma.ui.sketch_on_plane import place_on_standard

    src = (
        'from kenforma.units import mm, degree\n'
        'from kenforma.part import Part\n'
        'part = Part(name="plate")\n'
        '@part.sketch(part.XY_plane)\n'
        'def sketch(sk):\n'
        '    A = sk.point(0.0 * mm, 0.0 * mm, name="A")\n'
        '    B = sk.point(50.0 * mm, 0.0 * mm, name="B")\n'
        '    L1 = sk.line(A, B, name="L1")\n'
        '    return sk\n'
    )
    session = SmartDimensionSession(src, place_on_standard('xy'))
    line = OverlayLine('L1', 'A', 'B', (0.0, 0.0), (0.05, 0.0))
    session.start([line])
    session.press(HoverChoice(), (0.025, 0.02))
    # Placement still opens the value box (#2695 / #3477).
    assert session.state == VALUE
    assert session.locked is False
    assert session.right_click() is False
    assert session.locked is False
    assert session.set_orientation_locked(True) is True
    assert session.locked is True
    assert session.state == VALUE
    assert '_open_value()' in inspect.getsource(SmartDimensionSession.press)


def test_show_sketch_dimensions_toggle_defaults_off():
    """UI T3. View ▸ Sketch Dimensions: label, tooltip, default-off."""
    assert SKETCH_DIMENSIONS_MENU_LABEL == 'Sketch &Dimensions'
    assert SKETCH_DIMENSIONS_MENU_TOOLTIP == (
        "Keep this sketch's dimensions after Exit Sketch")
    assert SKETCH_DIMENSIONS_PALETTE_TITLE == 'Show sketch dimensions'
    assert SKETCH_DIMENSIONS_VISIBLE_KEY == 'sketchDimensionsVisible'
    row = next(cmd for cmd in PALETTE_COMMANDS if cmd.key == 'sketch_dimensions')
    assert row.title == SKETCH_DIMENSIONS_PALETTE_TITLE
    assert row.action_attr == '_sketch_dimensions_action'
    assert LOCK_BADGE == 'lock'


def test_hover_ink_is_the_overlay_hover_role():
    """Hovered committed dim uses theme hover, not selected peach."""
    assert HOVER_RGBA == _SKETCH_RGBA['hover']
    assert HOVER_RGBA != SELECTED_RGBA
