"""Move/Copy/Stretch Entities: a typed distance needs a direction (#3736, #3717 MED).

On main, clicking the base point and typing a distance before the
cursor moves wrote the move along +U with no notice. The session now
refuses with "Move the cursor to set the direction, then type the
distance." in the status hint, writes no stroke and keeps the base
point. Moving the cursor clears the notice and the same typed value
then follows the cursor. Rotate and Scale type an angle or factor,
which needs no direction, and are unchanged.

No Qt; no display marker.

=====  ============================================  ==========================
id     mutant                                        killed by
=====  ============================================  ==========================
M1     guard removed (main: +U stroke)               ``test_typed_before_*``
M2     guard returns a stroke anyway                 ``test_typed_before_*``
M3     guard also applied to Rotate/Scale            ``test_rotate_and_scale_*``
M4     base point cleared on refusal                 ``test_moving_then_typing_*``
M5     notice not cleared by the next move           ``test_moving_then_typing_*``
=====  ============================================  ==========================
"""

from __future__ import annotations

import math

import pytest

from kenforma.ui.sketch_draw import (
    TOOL_COPY,
    TOOL_MOVE,
    TOOL_ROTATE,
    TOOL_SCALE,
    TOOL_STRETCH,
    SketchDrawSession,
)
from kenforma.ui.sketch_transform_tool import MSG_TYPED_NO_DIRECTION

from .test_ui_sketch_transform import _line


def _session(tool):
    session = SketchDrawSession(tool=tool)
    session.selection = (_line(),)
    if tool == TOOL_STRETCH:
        session.press((-0.001, -0.001), (0.0, 0.0))
        session.move((0.02, 0.001), (20.0, 1.0))
        session.release((0.02, 0.001), (20.0, 1.0))
    session.press((0.0, 0.0), (0.0, 0.0))
    session.release((0.0, 0.0), (0.0, 0.0))
    return session


@pytest.mark.parametrize('tool', [TOOL_MOVE, TOOL_COPY, TOOL_STRETCH])
def test_typed_before_the_cursor_moves_is_refused(tool):
    session = _session(tool)
    stage = session.click_stage
    assert stage >= 1
    assert session.apply_number(0.005) is None
    assert session.status_hint == MSG_TYPED_NO_DIRECTION
    assert session.click_stage == stage


@pytest.mark.parametrize('tool', [TOOL_MOVE, TOOL_COPY, TOOL_STRETCH])
def test_moving_then_typing_follows_the_cursor(tool):
    session = _session(tool)
    session.apply_number(0.005)
    session.move((0.0, -0.01), (0.0, 10.0))
    assert session.status_hint != MSG_TYPED_NO_DIRECTION
    stroke = session.apply_number(0.005)
    assert stroke is not None
    assert stroke.kind == tool
    assert 'typed' in stroke.snap_kinds
    assert stroke.start == (0.0, 0.0)
    assert math.isclose(stroke.end[0], 0.0, abs_tol=1e-12)
    assert math.isclose(stroke.end[1], -0.005, abs_tol=1e-12)


def test_rotate_and_scale_still_take_a_typed_value_without_a_move():
    session = SketchDrawSession(tool=TOOL_SCALE)
    session.selection = (_line(),)
    session.press((0.0, 0.0), (0.0, 0.0))
    stroke = session.apply_number(2.0)
    assert stroke is not None and stroke.radius == 2.0
    session = SketchDrawSession(tool=TOOL_ROTATE)
    session.selection = (_line(),)
    session.press((0.0, 0.0), (0.0, 0.0))
    stroke = session.apply_number(0.5)
    assert stroke is not None and stroke.start_angle == 0.5


def test_message_is_plain_copy():
    assert MSG_TYPED_NO_DIRECTION == (
        'Move the cursor to set the direction, then type the distance.')
