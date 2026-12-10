"""#3674 items 1, 2 and 5: thread span pins.

Follow-ups from the #3667 reviews. The thread tool and the thread faces
must sit exactly on [offset, offset + length] along the axis: for an
external cut and extrude with offset > 0, for an internal (tap-drill)
cut, and for the thread faces of a flush extrude, where extra tool
would fuse into the shoulder and hide from a volume check.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required')

from kenforma.export._step import thread as thread_mod  # noqa: E402
from kenforma.export.step import FeatureEvaluator  # noqa: E402
from kenforma.units import mm  # noqa: E402

import tests.test_thread_feature_occ as base  # noqa: E402


def _tool(part, host, name):
    host_shape, _solids = FeatureEvaluator(host).evaluate()
    evaluator = FeatureEvaluator(part)
    node = part.get_feature(name)
    tool = thread_mod.build_thread_tool(
        evaluator, node, node.params, host_shape)
    assert base._is_valid(tool)
    return tool


def _offset_shaft(method, offset_mm, *, thread=True):
    part = base._shaft(method=method, length_mm=6.0)
    if thread:
        part.thread(
            'Boss.top.edge_0', spec='M6x1', length=6.0 * mm,
            method=method, offset=offset_mm * mm, name='M6',
        )
    return part


@pytest.mark.parametrize('method', ['cut', 'extrude'])
@pytest.mark.parametrize('offset_mm', [2.0, 5.0])
def test_an_offset_tool_spans_offset_to_offset_plus_length(method, offset_mm):
    # Boss.top is z = 20; the thread runs down into the boss.
    tool = _tool(_offset_shaft(method, offset_mm),
                 _offset_shaft(method, offset_mm, thread=False), 'M6')
    z0, z1 = base._vertex_z_span_mm(tool)
    assert z1 == pytest.approx(20.0 - offset_mm, abs=0.02)
    assert z0 == pytest.approx(20.0 - offset_mm - 6.0, abs=0.02)


@pytest.mark.parametrize('method', ['cut', 'extrude'])
def test_an_offset_thread_leaves_the_top_untouched(method):
    shape = base._evaluate(_offset_shaft(method, 2.0))
    bare = base._evaluate(_offset_shaft(method, 2.0, thread=False))
    # Above the thread (z in [18, 20]) the shaft keeps its bare volume.
    # This catches a lost offset only; the clip's far-end pins are the
    # tool-span tests above and test_flush_extrude_tool_stays_on_the_boss.
    above = base._volume(shape) - base._volume_below_z(shape, 18.0)
    above_bare = base._volume(bare) - base._volume_below_z(bare, 18.0)
    assert above == pytest.approx(above_bare, rel=1e-6)


@pytest.mark.parametrize('offset_mm', [0.0, 3.0])
def test_a_tap_hole_tool_stays_inside_the_hole_span(offset_mm):
    host = base._offset_plane_tap_host()
    part = base._offset_plane_tap_host()
    edge = base._first_circular_edge(part, 'Cut.wall')
    part.thread(edge, spec='M6x1', length=10 * mm, method='cut',
                offset=offset_mm * mm, name='Tap')
    z0, z1 = base._vertex_z_span_mm(_tool(part, host, 'Tap'))
    assert (z1 - z0) == pytest.approx(10.0, abs=0.03)
    # No overrun into the block's bottom (z = 0) or past its top (z = 20).
    assert z0 >= -0.02
    assert z1 <= 20.02
    # The threaded edge is the hole's z = 0 end and the tool runs up
    # into the block, so the span is [offset, offset + 10] exactly.
    assert z0 == pytest.approx(offset_mm, abs=0.02)
    assert z1 == pytest.approx(offset_mm + 10.0, abs=0.02)


def _thread_face_z_span_mm(shape):
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.GeomAbs import GeomAbs_Cylinder, GeomAbs_Plane
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer

    zs = []
    walk = TopExp_Explorer(shape, TopAbs_FACE)
    while walk.More():
        face = walk.Current()
        kind = BRepAdaptor_Surface(face).GetType()
        if kind not in (GeomAbs_Plane, GeomAbs_Cylinder):
            lo, hi = base._vertex_z_span_mm(face)
            zs.extend((lo, hi))
        walk.Next()
    assert zs, 'no thread faces found'
    return min(zs), max(zs)


def test_flush_extrude_thread_faces_stay_on_the_boss():
    host = base._stepped_host(radius_mm=base._iso_minor_radius_mm())
    host.thread('Boss.top.edge_0', spec='M6x1', length=10 * mm,
                method='extrude', name='M6')
    z0, z1 = _thread_face_z_span_mm(base._evaluate(host))
    # Boss runs z = 8..18 on an 8 mm shoulder; no thread face below it.
    assert z0 >= 8.0 - 0.02
    assert z1 <= 18.0 + 0.02
    assert (z1 - z0) == pytest.approx(10.0, abs=0.05)


def test_flush_extrude_tool_stays_on_the_boss():
    # Tool extra past z = 8 fuses into the shoulder and leaves the
    # thread faces and the volume unchanged, so pin the tool itself.
    host = base._stepped_host(radius_mm=base._iso_minor_radius_mm())
    bare = base._stepped_host(radius_mm=base._iso_minor_radius_mm())
    host.thread('Boss.top.edge_0', spec='M6x1', length=10 * mm,
                method='extrude', name='M6')
    z0, z1 = base._vertex_z_span_mm(_tool(host, bare, 'M6'))
    assert z0 == pytest.approx(8.0, abs=0.02)
    assert z1 == pytest.approx(18.0, abs=0.02)
