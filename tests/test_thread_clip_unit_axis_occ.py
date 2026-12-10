"""#4522 LOW-1 and LOW-2: span-clip pins in kenforma/export/_step/thread.py.

LOW-1: ``_clip_extent_mm`` returns the 200 mm default for a tool whose
bounding box is void; nothing presented one before.
LOW-2: ``_clip_to_span`` normalises ``axis`` the way ``_clip_extent_mm``
does, so a non-unit axis still clips to ``[z0, z1]`` millimetres.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required')

from kenforma.export._step import thread as thread_mod  # noqa: E402

import tests.test_thread_feature_occ as base  # noqa: E402

_ORIGIN = (0.0, 0.0, 0.0)


def _empty_compound():
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.TopoDS import TopoDS_Compound

    compound = TopoDS_Compound()
    BRep_Builder().MakeCompound(compound)
    return compound


def _rod(height_mm=40.0, radius_mm=5.0):
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeCylinder

    return BRepPrimAPI_MakeCylinder(radius_mm, height_mm).Shape()


@pytest.mark.parametrize('axis', [(0.0, 0.0, 1.0), (1.0, 1.0, 1.0)])
def test_a_void_tool_keeps_the_200_mm_box(axis):
    assert thread_mod._clip_extent_mm(
        _empty_compound(), _ORIGIN, axis) == 200.0


@pytest.mark.parametrize('scale', [1.0, 2.0, 3.0, 0.5])
def test_a_non_unit_axis_clips_the_same_span(scale):
    clipped = thread_mod._clip_to_span(
        _rod(), _ORIGIN, (0.0, 0.0, scale), 5.0, 15.0, 'M6', 'cut')
    assert base._is_valid(clipped)
    z0, z1 = base._vertex_z_span_mm(clipped)
    assert z0 == pytest.approx(5.0, abs=1e-6)
    assert z1 == pytest.approx(15.0, abs=1e-6)

