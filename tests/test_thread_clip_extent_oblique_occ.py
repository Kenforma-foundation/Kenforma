"""#4517 MED-1: the span-clip extent is measured in the clip frame.

_clip_extent_mm (kenforma/export/_step/thread.py) took the tool's
corners from the world-aligned bounding box. On a compound-oblique
axis that box is looser than the tool, so tools that fit inside 200 mm
still grew the clip box (a (1,1,1) thread at r160 gave 221.3). The box
is now taken in the clip frame, so those tools keep 200 mm.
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

_ORIGIN = (0.0, 0.0, 0.0)
_DIAGONAL = tuple(1.0 / math.sqrt(3.0) for _ in range(3))
_FORTY_FIVE = (math.sqrt(0.5), 0.0, math.sqrt(0.5))


def _volume(shape) -> float:
    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return props.Mass()


def _cylinder(radius_mm, axis, length_mm, center=_ORIGIN, back_mm=5.0):
    base = thread_mod._add(center, thread_mod._scale3(axis, -back_mm))
    ax2 = gp_Ax2(gp_Pnt(*base), gp_Dir(*axis))
    return BRepPrimAPI_MakeCylinder(ax2, radius_mm, length_mm).Shape()


def _helical_v60_tool(radius_mm, axis, length_mm=15.0, pitch_mm=3.0):
    """Real ISO 68-1 V60 helical sweep on ``axis`` through the origin."""
    radial = thread_mod._radial(axis)
    start = thread_mod._add(_ORIGIN, thread_mod._scale3(radial, radius_mm))
    spine = thread_mod._helix_wire(
        _ORIGIN, axis, radial, radius_mm, pitch_mm, length_mm / pitch_mm,
        'right', 0.0)
    section = thread_mod._iso_profile_wire(
        start, radial, axis, pitch_mm, 'V60', True, True)
    return thread_mod._sweep_thread(spine, section, axis, 'Thread1', 'cut')


@pytest.mark.parametrize('radius_mm', [160.0, 180.0])
def test_a_diagonal_axis_thread_that_fits_keeps_the_200_mm_box(radius_mm):
    tool = _helical_v60_tool(radius_mm, _DIAGONAL)
    assert thread_mod._clip_extent_mm(tool, _ORIGIN, _DIAGONAL) == 200.0


def test_a_diagonal_axis_cylinder_that_fits_keeps_the_200_mm_box():
    tool = _cylinder(150.0, _DIAGONAL, 100.0)
    assert thread_mod._clip_extent_mm(tool, _ORIGIN, _DIAGONAL) == 200.0


def test_a_long_45_degree_tool_does_not_leak_its_length_into_the_extent():
    tool = _cylinder(100.0, _FORTY_FIVE, 300.0)
    assert thread_mod._clip_extent_mm(tool, _ORIGIN, _FORTY_FIVE) == 200.0


def test_a_diagonal_axis_tool_wider_than_200_mm_gets_its_reach_plus_a_millimetre():
    tool = _cylinder(250.0, _DIAGONAL, 40.0)
    extent = thread_mod._clip_extent_mm(tool, _ORIGIN, _DIAGONAL)
    assert extent == pytest.approx(251.0, abs=1e-3)
    clipped = thread_mod._clip_to_span(
        tool, _ORIGIN, _DIAGONAL, 0.0, 10.0, 'Thread1', 'cut')
    assert _volume(clipped) == pytest.approx(
        math.pi * 250.0 ** 2 * 10.0, rel=1e-6)


def test_the_extent_is_measured_from_the_clip_centre_not_the_world_origin():
    center = (120.0, -80.0, 40.0)
    tool = _cylinder(190.0, _DIAGONAL, 40.0, center=center)
    assert thread_mod._clip_extent_mm(tool, center, _DIAGONAL) == 200.0
    wide = _cylinder(230.0, _DIAGONAL, 40.0, center=center)
    extent = thread_mod._clip_extent_mm(wide, center, _DIAGONAL)
    assert extent == pytest.approx(231.0, abs=1e-3)
