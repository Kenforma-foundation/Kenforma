"""
tests/test_dxf_import_occ.py
============================
The imported 40×20 plate with an r=5 hole, and what volume means.

``test_rectangle_with_hole_built_directly_in_occ`` builds the face in
OCC itself. That bypasses the product path (``Part.extrude`` →
``FeatureEvaluator`` → ``_sketch_to_face``).

``test_plate_with_hole_through_part_extrude`` is that product path.
Before #2648 the one-loop builder kept the hole and dropped the
rectangle (about 392.70 mm³). #2648 is merged. The product path
checks the analytic volume ``(40*20 - π*25)*5`` at relative 1e-9.
GProp's last bit depends on the build and the CPU, so the test does
not pin an exact float.
"""

from __future__ import annotations

import math

import ezdxf
import pytest

from kenforma.sketch.dxf_import import sketch_from_dxf
from kenforma.sketch import SketchCircle, SketchLine


def _plate(tmp_path):
    doc = ezdxf.new('R2010')
    doc.header['$INSUNITS'] = 4
    msp = doc.modelspace()
    msp.add_line((0, 0), (40, 0))
    msp.add_line((40, 0), (40, 20))
    msp.add_line((40, 20), (0, 20))
    msp.add_line((0, 20), (0, 0))
    msp.add_circle((20, 10), 5)
    path = tmp_path / 'plate.dxf'
    doc.saveas(path)
    return path


def _ordered_loop(lines):
    """Corners of the one closed line loop, counter-clockwise in the plane."""
    by_point = {}
    for line in lines:
        by_point.setdefault(id(line.start), []).append(line)
        by_point.setdefault(id(line.end), []).append(line)
    start = lines[0].start
    loop = [start]
    previous = None
    current = start
    seen = set()
    while True:
        nxt = None
        for line in by_point[id(current)]:
            if line is previous or id(line) in seen:
                continue
            nxt = line
            break
        if nxt is None:
            break
        seen.add(id(nxt))
        other = nxt.end if nxt.start is current else nxt.start
        if other is start:
            break
        loop.append(other)
        previous = nxt
        current = other
    area = 0.0
    for i, point in enumerate(loop):
        nxt = loop[(i + 1) % len(loop)]
        area += point.x * nxt.y - nxt.x * point.y
    if area < 0.0:
        loop.reverse()
    return loop


def _volume_mm3(sketch, depth_mm):
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakePolygon,
        BRepBuilderAPI_MakeWire,
    )
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt, gp_Vec

    lines = [e for e in sketch.entities if isinstance(e, SketchLine)]
    circles = [e for e in sketch.entities if isinstance(e, SketchCircle)]
    assert len(lines) == 4
    assert len(circles) == 1

    poly = BRepBuilderAPI_MakePolygon()
    for point in _ordered_loop(lines):
        # Sketch coordinates are metres. The solid is built in millimetres,
        # which is the unit the rest of the OCC tier measures volume in.
        poly.Add(gp_Pnt(point.x * 1000.0, point.y * 1000.0, 0.0))
    poly.Close()
    assert poly.IsDone()
    face = BRepBuilderAPI_MakeFace(poly.Wire())
    assert face.IsDone()

    hole = circles[0]
    axis = gp_Ax2(
        gp_Pnt(hole.center.x * 1000.0, hole.center.y * 1000.0, 0.0),
        gp_Dir(0.0, 0.0, 1.0),
    )
    edge = BRepBuilderAPI_MakeEdge(gp_Circ(axis, hole.radius * 1000.0))
    wire = BRepBuilderAPI_MakeWire(edge.Edge())
    assert wire.IsDone()
    # Outer wire is counter-clockwise about +Z. The hole runs the
    # other way, or OCC treats it as a second outer boundary.
    face.Add(wire.Wire().Reversed())
    assert face.IsDone()

    prism = BRepPrimAPI_MakePrism(face.Face(), gp_Vec(0.0, 0.0, depth_mm))
    assert prism.IsDone()
    props = GProp_GProps()
    brepgprop.VolumeProperties(prism.Shape(), props)
    return props.Mass()


def _cylinder_faces(shape):
    """Faces whose ``BRepAdaptor_Surface.GetType()`` is a cylinder."""
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.GeomAbs import GeomAbs_Cylinder
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    count = 0
    walk = TopExp_Explorer(shape, TopAbs_FACE)
    while walk.More():
        surface = BRepAdaptor_Surface(topods.Face(walk.Current()))
        if surface.GetType() == GeomAbs_Cylinder:
            count += 1
        walk.Next()
    return count


@pytest.mark.occ
def test_rectangle_with_hole_built_directly_in_occ(tmp_path):
    """40×20 plate, hole r=5, depth 5 mm, built in OCC by this test.

    This bypasses the product path. The face and the prism are
    constructed here from the imported lines and circle; ``Part.extrude``
    is not called. Volume is ``40*20*5 - π*25*5`` to a relative 1e-6.
    """
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='needs pythonocc')
    sketch, report = sketch_from_dxf(_plate(tmp_path))
    assert report.unit_scale == 1.0
    volume = _volume_mm3(sketch, 5.0)
    expected = 40.0 * 20.0 * 5.0 - math.pi * 25.0 * 5.0
    assert volume == pytest.approx(expected, rel=1e-6)


@pytest.mark.occ
def test_plate_with_hole_through_part_extrude(tmp_path):
    """Product-path volume of the plate with a hole, depth 5 mm.

    ``Part.extrude`` then ``FeatureEvaluator.evaluate``. Volume is
    ``(40*20 - math.pi*25)*5`` at relative 1e-9. One solid, valid, and
    one cylindrical face (the through hole).
    """
    pytest.importorskip('OCC.Core.BRepGProp', reason='needs pythonocc')
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    from kenforma.export.step import FeatureEvaluator
    from kenforma.part import Part
    from kenforma.units import mm

    sketch, _report = sketch_from_dxf(_plate(tmp_path))
    part = Part(name='plate')

    @part.sketch(part.XY_plane, name='profile')
    def profile(_sk):
        return sketch

    part.extrude(profile, depth=5 * mm, name='pad')
    _compound, solids = FeatureEvaluator(part).evaluate()
    assert len(solids) == 1
    shape = solids[0]
    assert BRepCheck_Analyzer(shape).IsValid()
    assert _cylinder_faces(shape) == 1
    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    assert props.Mass() == pytest.approx((40*20 - math.pi*25)*5, rel=1e-9)


def _slot(tmp_path):
    """Closed 30×10 slot: two lines and two outward semicircle bulges.

    Vertices ``(0, 0, bulge 0), (30, 0, bulge 1), (30, 10, bulge 0),
    (0, 10, bulge 1)``. Each bulge of 1 is a semicircle of radius 5
    outside the rectangle, so the area is ``300 + 25π``.
    """
    doc = ezdxf.new('R2010')
    doc.header['$INSUNITS'] = 4
    doc.modelspace().add_lwpolyline(
        [(0, 0, 0), (30, 0, 1), (30, 10, 0), (0, 10, 1)],
        format='xyb',
        close=True,
    )
    path = tmp_path / 'slot.dxf'
    doc.saveas(path)
    return path


@pytest.mark.occ
def test_closed_slot_through_part_extrude(tmp_path):
    """Product-path volume of a closed slot, depth 5 mm.

    ``Part.extrude`` then ``FeatureEvaluator.evaluate``. The analytic
    volume is ``(300 + 25π) · 5`` mm³. The loop finder joins each arc
    end to the neighbouring line by distance, so the profile closes
    without the arc endpoints being ``SketchPoint``s. One solid, valid,
    and two cylindrical faces (the two outward semicircles).
    """
    pytest.importorskip('OCC.Core.BRepGProp', reason='needs pythonocc')
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    from kenforma.export.step import FeatureEvaluator
    from kenforma.part import Part
    from kenforma.sketch import SketchArc, SketchLine
    from kenforma.units import mm

    sketch, report = sketch_from_dxf(_slot(tmp_path))
    assert report.imported == {'LWPOLYLINE': 1}
    assert report.skipped == {}
    lines = [e for e in sketch.entities if isinstance(e, SketchLine)]
    arcs = [e for e in sketch.entities if isinstance(e, SketchArc)]
    assert len(lines) == 2
    assert len(arcs) == 2

    part = Part(name='slot')

    @part.sketch(part.XY_plane, name='profile')
    def profile(_sk):
        return sketch

    part.extrude(profile, depth=5 * mm, name='pad')
    _compound, solids = FeatureEvaluator(part).evaluate()
    assert len(solids) == 1
    shape = solids[0]
    assert BRepCheck_Analyzer(shape).IsValid()
    # Two outward semicircles, so two cylindrical faces.
    assert _cylinder_faces(shape) == 2
    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    expected = (300.0 + 25.0 * math.pi) * 5.0
    assert props.Mass() == pytest.approx(expected, rel=1e-6)
