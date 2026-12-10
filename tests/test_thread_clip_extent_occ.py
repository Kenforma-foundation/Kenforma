"""#3674: the thread span clip no longer cuts tools wider than 200 mm.

_clip_to_span (kenforma/export/_step/thread.py) keeps a thread tool
inside [z0, z1] by intersecting it with a box. The box was a fixed
+/-200 mm across the axis, so any tool reaching past 200 mm lost its
outside. The box now covers the tool's own bounding box, and stays
200 mm for every smaller tool, so those clip exactly as before.
"""

from __future__ import annotations

import math

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required')

from OCC.Core.BRepGProp import brepgprop  # noqa: E402
from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeCylinder  # noqa: E402
from OCC.Core.GProp import GProp_GProps  # noqa: E402
from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt  # noqa: E402

from kenforma.export._step import thread as thread_mod  # noqa: E402

_Z_AXIS = (0.0, 0.0, 1.0)
_ORIGIN = (0.0, 0.0, 0.0)


def _volume(shape) -> float:
    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return props.Mass()


def _clipped_cylinder(radius_mm, axis=_Z_AXIS, height=40.0):
    ax2 = gp_Ax2(gp_Pnt(0.0, 0.0, -5.0), gp_Dir(*axis))
    tool = BRepPrimAPI_MakeCylinder(ax2, radius_mm, height).Shape()
    return thread_mod._clip_to_span(
        tool, _ORIGIN, axis, 0.0, 10.0, 'Thread1', 'cut')


def _helical_v60_tool(radius_mm, offset_mm=0.0, length_mm=30.0, pitch_mm=6.0):
    """Real ISO 68-1 V60 helical sweep, the tool `_clip_to_span` sees."""
    axis = _Z_AXIS
    radial = thread_mod._radial(axis)
    turns = length_mm / pitch_mm
    start = thread_mod._add(
        thread_mod._add(_ORIGIN, thread_mod._scale3(axis, offset_mm)),
        thread_mod._scale3(radial, radius_mm),
    )
    spine = thread_mod._helix_wire(
        _ORIGIN, axis, radial, radius_mm, pitch_mm, turns, 'right', offset_mm)
    section = thread_mod._iso_profile_wire(
        start, radial, axis, pitch_mm, 'V60', True, True)
    return thread_mod._sweep_thread(spine, section, axis, 'Thread1', 'cut')


@pytest.mark.parametrize('radius_mm', [210.0, 300.0])
def test_a_tool_wider_than_200_mm_keeps_its_outside(radius_mm):
    clipped = _clipped_cylinder(radius_mm)
    expected = math.pi * radius_mm ** 2 * 10.0
    assert _volume(clipped) == pytest.approx(expected, rel=1e-6)


@pytest.mark.parametrize('radius_mm', [5.0, 150.0, 198.0])
def test_a_tool_inside_200_mm_clips_as_before(radius_mm):
    clipped = _clipped_cylinder(radius_mm)
    expected = math.pi * radius_mm ** 2 * 10.0
    assert _volume(clipped) == pytest.approx(expected, rel=1e-6)
    ax2 = gp_Ax2(gp_Pnt(0.0, 0.0, -5.0), gp_Dir(*_Z_AXIS))
    tool = BRepPrimAPI_MakeCylinder(ax2, radius_mm, 40.0).Shape()
    assert thread_mod._clip_extent_mm(tool, _ORIGIN, _Z_AXIS) == 200.0


def test_the_extent_covers_the_tool_plus_a_millimetre():
    ax2 = gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    tool = BRepPrimAPI_MakeCylinder(ax2, 300.0, 10.0).Shape()
    extent = thread_mod._clip_extent_mm(tool, _ORIGIN, _Z_AXIS)
    assert 301.0 <= extent <= 301.0 + 1e-3


def test_an_x_axis_tool_wider_than_200_mm_keeps_its_outside():
    clipped = _clipped_cylinder(260.0, axis=(1.0, 0.0, 0.0))
    expected = math.pi * 260.0 ** 2 * 10.0
    assert _volume(clipped) == pytest.approx(expected, rel=1e-6)


def test_a_helical_tool_at_radius_190_mm_keeps_the_200_mm_box():
    tool = _helical_v60_tool(190.0)
    assert thread_mod._clip_extent_mm(tool, _ORIGIN, _Z_AXIS) == 200.0


def test_a_small_radius_tool_with_offset_and_length_past_200_mm_keeps_the_200_mm_box():
    tool = _helical_v60_tool(5.0, offset_mm=180.0, length_mm=30.0, pitch_mm=1.0)
    assert thread_mod._clip_extent_mm(tool, _ORIGIN, _Z_AXIS) == 200.0
