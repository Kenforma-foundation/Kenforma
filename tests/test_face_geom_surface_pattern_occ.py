"""
tests/test_face_geom_surface_pattern_occ.py
===========================================
A pattern copy's surface is placed once.

``BRepBuilderAPI_Transform(..., copy=False)`` shares the seed B-rep
and stores the instance as a face location. One-argument
``BRep_Tool.Surface(face)`` already returns that surface with the
location applied. ``_face_geom_surface`` used to apply
``face.Location()`` a second time, so a copy at θ was read at 2θ
(a linear copy at spacing s was read at 2s). The Wave-144 extrusion
path consumes that helper before the adaptor, which is how the
impeller and turbine vanes reported three directions twice.

These tests build a small pattern and read each copy back through
``occ_face_attrs`` (the production reader of that helper). The
oracle is the instance placement: the angle for a circular copy,
the spacing for a one-row linear copy, not another copy's centre.
"""

from __future__ import annotations

import math

import pytest


pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required')


from kenforma.drawing.binding.occ_attrs import occ_face_attrs
from kenforma.export.step import FeatureEvaluator
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm


_RADIUS_MM = 40.0
_COUNT = 4
_SPACING_MM = 25.0
_LINEAR_COUNT = 3


def _patterned_ellipse():
    """Four elliptical bosses on a circle about Z.

    The seed centre is on +X, so instance i sits at
    ``i * 90°``. Twice that angle is a different point for i = 1
    and i = 3, which is the bug.
    """
    part = Part(units=UnitSystem(length=mm, angle=degree), name='ring',
                material=Material.aluminum())

    @part.sketch(part.XY_plane, name='sk')
    def sk(sk):
        centre = sk.point(_RADIUS_MM * mm, 0 * mm, name='C')
        sk.ellipse(centre, 6 * mm, 2 * mm, name='E')
        return sk

    boss = part.extrude(sk, depth=8 * mm, name='Boss')
    part.pattern_circular(
        boss, axis=part.axis.Z, count=_COUNT, angle=360 * degree, name='Ring')
    return part


def _linear_ellipse():
    """One row of elliptical bosses along +X.

    The seed centre is the origin, so instance i sits at
    ``i * spacing``. Twice that spacing is a different point
    for i = 1, which is the bug.
    """
    part = Part(units=UnitSystem(length=mm, angle=degree), name='row',
                material=Material.aluminum())

    @part.sketch(part.XY_plane, name='sk')
    def sk(sk):
        centre = sk.point(0 * mm, 0 * mm, name='C')
        sk.ellipse(centre, 6 * mm, 2 * mm, name='E')
        return sk

    boss = part.extrude(sk, depth=8 * mm, name='Boss')
    part.pattern_linear(
        boss, direction='+X', spacing=_SPACING_MM * mm,
        count=_LINEAR_COUNT, name='Row')
    return part


def _ellipse_laterals(part):
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    compound, _solids = FeatureEvaluator(part).evaluate()
    laterals = []
    explorer = TopExp_Explorer(compound, TopAbs_FACE)
    while explorer.More():
        attrs = occ_face_attrs(topods.Face(explorer.Current()))
        if attrs.get('kind') == 'extruded_ellipse':
            laterals.append(attrs)
        explorer.Next()
    return laterals


def _match_centre(laterals, x_mm, y_mm):
    hits = [
        attrs for attrs in laterals
        if math.hypot(attrs['center'][0] - x_mm, attrs['center'][1] - y_mm) < 1e-6
    ]
    assert len(hits) == 1, (x_mm, y_mm, [a['center'] for a in laterals])
    return hits[0]


class TestPatternCopySurfaceIsAtItsOwnAngle:
    def test_each_elliptical_copy_is_read_at_theta_not_twice_theta(self):
        laterals = _ellipse_laterals(_patterned_ellipse())
        assert len(laterals) == _COUNT

        for i in range(_COUNT):
            theta = i * (2.0 * math.pi / _COUNT)
            expected_x = _RADIUS_MM * math.cos(theta)
            expected_y = _RADIUS_MM * math.sin(theta)
            attrs = _match_centre(laterals, expected_x, expected_y)
            centre = attrs['center']
            major = attrs['major_dir']
            assert centre[0] == pytest.approx(expected_x, abs=1e-9)
            assert centre[1] == pytest.approx(expected_y, abs=1e-9)
            assert major[0] == pytest.approx(math.cos(theta), abs=1e-9)
            assert major[1] == pytest.approx(math.sin(theta), abs=1e-9)
            assert major[2] == pytest.approx(0.0, abs=1e-9)
            axis = attrs['axis']
            assert axis[0] == pytest.approx(0.0, abs=1e-9)
            assert axis[1] == pytest.approx(0.0, abs=1e-9)
            assert abs(axis[2]) == pytest.approx(1.0, abs=1e-9)

    def test_a_linear_copy_is_read_at_spacing_not_twice_spacing(self):
        laterals = _ellipse_laterals(_linear_ellipse())
        assert len(laterals) == _LINEAR_COUNT

        for i in range(_LINEAR_COUNT):
            expected_x = i * _SPACING_MM
            attrs = _match_centre(laterals, expected_x, 0.0)
            centre = attrs['center']
            major = attrs['major_dir']
            assert centre[0] == pytest.approx(expected_x, abs=1e-9)
            assert centre[1] == pytest.approx(0.0, abs=1e-9)
            assert major[0] == pytest.approx(1.0, abs=1e-9)
            assert major[1] == pytest.approx(0.0, abs=1e-9)
            assert major[2] == pytest.approx(0.0, abs=1e-9)
