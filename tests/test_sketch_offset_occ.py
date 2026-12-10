"""
tests/test_sketch_offset_occ.py
===============================
The offset rectangle is a solid.

The inward offset is four lines. ``Part.extrude`` builds that through
``FeatureEvaluator``, which already chains a closed loop of lines.
The outward offset adds four corner arcs. ``_sketch_to_face`` does not
read arcs (``kenforma/export/step.py`` is outside this change), so that
solid is prismed here from the offset entities themselves. Both volumes
are the profile area times the depth.

Requires pythonocc-core. Run on 7.9 and on 8.0.1.
"""

from __future__ import annotations

import math

import pytest


pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required for solid checks')


from kenforma.export.step import FeatureEvaluator
from kenforma.part import Material, Part
from kenforma.sketch import Sketch, SketchArc, SketchLine
from kenforma.sketch.offset import offset_entities
from kenforma.units import UnitSystem, degree, meter, mm


DEPTH_MM = 10.0
# 40 mm by 20 mm, inward 2 mm → 36 mm by 16 mm, extruded 10 mm.
INWARD_VOLUME_MM3 = 36.0 * 16.0 * DEPTH_MM
# Outward 2 mm → bounding 44 mm by 24 mm with r = 2 mm corner arcs.
OUTWARD_AREA_MM2 = 44.0 * 24.0 - (4.0 - math.pi) * 4.0
OUTWARD_VOLUME_MM3 = OUTWARD_AREA_MM2 * DEPTH_MM


def _volume_mm3(shape) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return props.Mass()


def _rectangle(sk):
    a = sk.point(0 * mm, 0 * mm)
    b = sk.point(40 * mm, 0 * mm)
    c = sk.point(40 * mm, 20 * mm)
    d = sk.point(0 * mm, 20 * mm)
    return [
        sk.line(a, b),
        sk.line(b, c),
        sk.line(c, d),
        sk.line(d, a),
    ]


def _part_with_lines(lines):
    """A part whose only profile is a copy of ``lines``."""
    part = Part(
        name='offset_plate',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='offset_profile')
    def offset_profile(sk):
        shared = {}

        def point_of(source):
            key = id(source)
            if key not in shared:
                shared[key] = sk.point(source.x * meter, source.y * meter)
            return shared[key]

        for line in lines:
            sk.line(point_of(line.start), point_of(line.end))
        return sk

    part.extrude(offset_profile, depth=DEPTH_MM * mm, name='Plate')
    return part


def _prism_mm3(entities, depth_mm):
    """Extrude a closed chain of lines and arcs along +Z, in mm³."""
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakeWire,
    )
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCC.Core.GC import GC_MakeArcOfCircle
    from OCC.Core.gp import gp_Pnt, gp_Vec

    wire = BRepBuilderAPI_MakeWire()
    for entity in entities:
        if isinstance(entity, SketchLine):
            start = gp_Pnt(entity.start.x * 1000.0, entity.start.y * 1000.0, 0.0)
            end = gp_Pnt(entity.end.x * 1000.0, entity.end.y * 1000.0, 0.0)
            edge = BRepBuilderAPI_MakeEdge(start, end)
        else:
            start = entity.start_point
            mid = entity.point_at(0.5)
            end = entity.end_point
            maker = GC_MakeArcOfCircle(
                gp_Pnt(start.x * 1000.0, start.y * 1000.0, 0.0),
                gp_Pnt(mid.x * 1000.0, mid.y * 1000.0, 0.0),
                gp_Pnt(end.x * 1000.0, end.y * 1000.0, 0.0),
            )
            if not maker.IsDone():
                raise RuntimeError('GC_MakeArcOfCircle was not done')
            edge = BRepBuilderAPI_MakeEdge(maker.Value())
        if not edge.IsDone():
            raise RuntimeError('BRepBuilderAPI_MakeEdge failed')
        wire.Add(edge.Edge())
    if not wire.IsDone():
        raise RuntimeError('BRepBuilderAPI_MakeWire failed')
    face = BRepBuilderAPI_MakeFace(wire.Wire())
    if not face.IsDone():
        raise RuntimeError('BRepBuilderAPI_MakeFace failed')
    prism = BRepPrimAPI_MakePrism(face.Face(), gp_Vec(0.0, 0.0, depth_mm))
    shape = prism.Shape()
    if shape is None or shape.IsNull():
        raise RuntimeError('prism produced no solid')
    return _volume_mm3(shape)


class TestOffsetRectangleExtrudes:
    """Both offsets of the 40 mm by 20 mm rectangle are solids."""

    def test_inward_rectangle_extrudes_through_the_part(self):
        source = Sketch(name='source', units=UnitSystem('mm', 'degree'))
        made = offset_entities(
            source, _rectangle(source), 2 * mm, side='inward',
        )
        assert all(isinstance(entity, SketchLine) for entity in made)

        shape, _solids = FeatureEvaluator(_part_with_lines(made)).evaluate()
        assert shape is not None and not shape.IsNull()
        assert _volume_mm3(shape) == pytest.approx(INWARD_VOLUME_MM3, abs=1e-4)

    def test_outward_rectangle_extrudes_to_the_rounded_volume(self):
        source = Sketch(name='source', units=UnitSystem('mm', 'degree'))
        made = offset_entities(source, _rectangle(source), 2 * mm)
        assert any(isinstance(entity, SketchArc) for entity in made)

        volume = _prism_mm3(made, DEPTH_MM)
        assert volume == pytest.approx(OUTWARD_VOLUME_MM3, abs=1e-4)
