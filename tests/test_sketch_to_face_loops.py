"""``_sketch_to_face`` keeps every closed loop.

A 40×40 mm square with a Ø10 mm circle used to extrude as the circle
alone (785.398 mm³) because the builder read ``_circles`` and returned
before the line loop. These tests are the corrected solid.

Requires pythonocc-core.
"""

from __future__ import annotations

import math

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required for STEP export')

from kenforma.export.step import FeatureBuildError, FeatureEvaluator
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm


def _part(name):
    return Part(units=UnitSystem(length=mm, angle=degree),
                name=name, material=Material.aluminum())


def _volume(shape) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return props.Mass()


def _square(sk, x0, y0, size, prefix):
    a = sk.point(x0 * mm, y0 * mm, name=prefix + 'A')
    b = sk.point((x0 + size) * mm, y0 * mm, name=prefix + 'B')
    c = sk.point((x0 + size) * mm, (y0 + size) * mm, name=prefix + 'C')
    d = sk.point(x0 * mm, (y0 + size) * mm, name=prefix + 'D')
    sk.line(a, b, name=prefix + '1')
    sk.line(b, c, name=prefix + '2')
    sk.line(c, d, name=prefix + '3')
    sk.line(d, a, name=prefix + '4')


def _circle(sk, x, y, radius, name):
    center = sk.point(x * mm, y * mm, name=name + '_c')
    sk.circle(center, radius * mm, name=name)


def _extrude(part):
    compound, _solids = FeatureEvaluator(part).evaluate()
    return compound


def _profile(part, sketch='sk'):
    """The face ``_sketch_to_face`` builds, after the sketch index exists."""
    evaluator = FeatureEvaluator(part)
    evaluator.evaluate()
    sk, plane = evaluator._sketches_by_name[sketch]
    node = next(feature for feature in part.features
                if feature.kind != 'sketch')
    return evaluator._sketch_to_face(sk, plane, node)


def _valid(shape):
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    assert BRepCheck_Analyzer(shape).IsValid()


def _unique_vertices(shape) -> int:
    """Distinct vertices. A closed circle or spline wire has one."""
    from OCC.Core.TopAbs import TopAbs_VERTEX
    from OCC.Core.TopExp import topexp
    from OCC.Core.TopTools import TopTools_IndexedMapOfShape

    found = TopTools_IndexedMapOfShape()
    topexp.MapShapes(shape, TopAbs_VERTEX, found)
    return found.Size()


def _wires(face):
    from OCC.Core.TopAbs import TopAbs_WIRE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    wires = []
    explorer = TopExp_Explorer(face, TopAbs_WIRE)
    while explorer.More():
        wires.append(topods.Wire(explorer.Current()))
        explorer.Next()
    return wires


def _face_count(shape) -> int:
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer

    count = 0
    explorer = TopExp_Explorer(shape, TopAbs_FACE)
    while explorer.More():
        count += 1
        explorer.Next()
    return count


class TestSquareWithHole:
    def test_square_and_circle_is_the_square_minus_the_hole(self):
        # 40 mm × 40 mm × 10 mm square prism minus a Ø10 mm cylinder
        # of the same depth. The hole's area is π·(5 mm)², so the
        # volume is 40·40·10 − π·5²·10 = 16000 − 250π mm³.
        analytic = 16000 - 250 * math.pi
        literal = 15214.602
        assert analytic == pytest.approx(literal, abs=0.001)

        part = _part('plate')

        @part.sketch(part.XY_plane, name='sk')
        def sk_(sk):
            _square(sk, 0, 0, 40, 'S')
            _circle(sk, 20, 20, 5, 'Hole')
            return sk

        part.extrude(sk_, depth=10 * mm, name='Pad')
        solid = _extrude(part)
        profile = _profile(part)
        assert _volume(solid) == pytest.approx(analytic, abs=0.001)
        assert _volume(solid) == pytest.approx(literal, abs=0.001)
        # The hole wire is reversed against the outer wire, so the
        # face is a valid ring and not a disc OCC would still accept.
        _valid(profile)
        _valid(solid)

    def test_the_square_alone_is_16000(self):
        part = _part('square')

        @part.sketch(part.XY_plane, name='sk')
        def sk_(sk):
            _square(sk, 0, 0, 40, 'S')
            return sk

        part.extrude(sk_, depth=10 * mm, name='Pad')
        solid = _extrude(part)
        assert _volume(solid) == pytest.approx(16000.0, abs=0.001)
        _valid(_profile(part))
        _valid(solid)


class TestNestedIsland:
    def test_island_volume_is_outer_minus_hole_plus_island(self):
        # Outer 40×40 mm, circular hole Ø20 mm (r = 10) centred in it,
        # and a 10×10 mm square centred in the hole (half-diagonal
        # 5√2 ≈ 7.07 mm, inside the 10 mm radius). Extruded 10 mm:
        # (40·40 − π·10² + 10·10) · 10 = 17000 − 1000π mm³.
        analytic = 17000 - 1000 * math.pi

        part = _part('island')

        @part.sketch(part.XY_plane, name='sk')
        def sk_(sk):
            _square(sk, 0, 0, 40, 'S')
            _circle(sk, 20, 20, 10, 'Hole')
            _square(sk, 15, 15, 10, 'I')
            return sk

        part.extrude(sk_, depth=10 * mm, name='Pad')
        profile = _profile(part)
        # The hole holds an island, so the sketch is two faces: the
        # square with the circular hole, and the inner square.
        assert _face_count(profile) == 2
        _valid(profile)
        assert _volume(_extrude(part)) == pytest.approx(analytic, abs=0.001)


class TestDisjointProfiles:
    def test_two_profiles_are_two_faces(self):
        # 40×40×10 mm square, plus a Ø10 mm cylinder 10 mm tall whose
        # centre is 100 mm to the right — clear of the square.
        # 16000 + π·5²·10 = 16000 + 250π mm³.
        square = 16000.0
        disc = 250 * math.pi
        analytic = square + disc

        part = _part('two')

        @part.sketch(part.XY_plane, name='sk')
        def sk_(sk):
            _square(sk, 0, 0, 40, 'S')
            _circle(sk, 100, 20, 5, 'Disc')
            return sk

        part.extrude(sk_, depth=10 * mm, name='Pad')
        profile = _profile(part)
        assert _face_count(profile) == 2
        _valid(profile)
        assert _volume(_extrude(part)) == pytest.approx(analytic, abs=0.001)


class TestPolylineAndCircleNesting:
    """A circle wire has one vertex. Nesting still has to see the hole.

    Counting those vertices cannot tell a circle inside a polyline
    from a polyline inside a circle. The volume is the check: the
    inner loop is subtracted, whichever kind it is.
    """

    def test_a_circle_hole_inside_a_polyline(self):
        # 40×40 mm polyline, Ø10 mm circle at its centre, extruded
        # 10 mm. 40·40·10 − π·5²·10 = 16000 − 250π mm³.
        analytic = 16000 - 250 * math.pi

        part = _part('circle_hole')

        @part.sketch(part.XY_plane, name='sk')
        def sk_(sk):
            sk.polyline([
                (0 * mm, 0 * mm),
                (40 * mm, 0 * mm),
                (40 * mm, 40 * mm),
                (0 * mm, 40 * mm),
            ], name='Outline')
            _circle(sk, 20, 20, 5, 'Hole')
            return sk

        part.extrude(sk_, depth=10 * mm, name='Pad')
        profile = _profile(part)
        assert _face_count(profile) == 1
        _valid(profile)
        wires = _wires(profile)
        assert len(wires) == 2
        assert min(_unique_vertices(wire) for wire in wires) == 1
        assert _volume(_extrude(part)) == pytest.approx(analytic, abs=0.001)

    def test_a_polyline_hole_inside_a_circle(self):
        # Ø40 mm circle (r = 20) with a 10×10 mm polyline inside it,
        # extruded 10 mm. (π·20² − 10·10) · 10 = 4000π − 1000 mm³.
        analytic = 4000 * math.pi - 1000

        part = _part('polyline_hole')

        @part.sketch(part.XY_plane, name='sk')
        def sk_(sk):
            _circle(sk, 20, 20, 20, 'Outline')
            sk.polyline([
                (15 * mm, 15 * mm),
                (25 * mm, 15 * mm),
                (25 * mm, 25 * mm),
                (15 * mm, 25 * mm),
            ], name='Hole')
            return sk

        part.extrude(sk_, depth=10 * mm, name='Pad')
        profile = _profile(part)
        assert _face_count(profile) == 1
        _valid(profile)
        from OCC.Core.BRepTools import breptools
        outer = breptools.OuterWire(profile)
        # The outer boundary is the circle: one vertex, not the
        # polyline's corners.
        assert _unique_vertices(outer) == 1
        assert _volume(_extrude(part)) == pytest.approx(analytic, abs=0.001)


class TestClosedSplineWire:
    def test_a_one_vertex_spline_nests_inside_a_circle(self):
        """The nesting sample is the curve's mid-parameter, not the vertex."""
        from OCC.Core.BRepBuilderAPI import (
            BRepBuilderAPI_MakeEdge,
            BRepBuilderAPI_MakeFace,
            BRepBuilderAPI_MakeWire,
        )
        from OCC.Core.Geom import Geom_BSplineCurve
        from OCC.Core.TColStd import TColStd_Array1OfInteger, TColStd_Array1OfReal
        from OCC.Core.TColgp import TColgp_Array1OfPnt
        from OCC.Core.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt

        count = 6
        poles = TColgp_Array1OfPnt(1, count)
        for index in range(count):
            angle = 2.0 * math.pi * index / count
            poles.SetValue(
                index + 1,
                gp_Pnt(8.0 * math.cos(angle), 8.0 * math.sin(angle), 0.0),
            )
        knots = TColStd_Array1OfReal(1, count + 1)
        mults = TColStd_Array1OfInteger(1, count + 1)
        for index in range(1, count + 2):
            knots.SetValue(index, float(index - 1))
            mults.SetValue(index, 1)
        curve = Geom_BSplineCurve(poles, knots, mults, 3, True)
        spline = BRepBuilderAPI_MakeWire(
            BRepBuilderAPI_MakeEdge(curve).Edge()).Wire()
        assert _unique_vertices(spline) == 1

        circle_edge = BRepBuilderAPI_MakeEdge(
            gp_Circ(gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), 20.0)).Edge()
        circle = BRepBuilderAPI_MakeWire(circle_edge).Wire()
        assert _unique_vertices(circle) == 1

        spline_face = BRepBuilderAPI_MakeFace(spline).Face()
        circle_face = BRepBuilderAPI_MakeFace(circle).Face()
        relation = FeatureEvaluator(_part('spline'))._relate_wires(
            spline, spline_face, circle, circle_face)
        assert relation == 'a_inside_b'
        # The mid-parameter sample, not the single vertex, is what
        # the classifier placed inside the circle.
        samples = FeatureEvaluator._curve_samples(spline)
        assert samples
        assert FeatureEvaluator._classify_point3d(
            circle_face, samples[1]) == 'in'


class TestArcAndLineOuter:
    def test_an_outer_loop_of_arcs_and_lines_extrudes(self):
        # A 20 mm straight slot of height 10 mm, closed by a semicircle
        # of radius 5 mm at each end. Area is the 20×10 rectangle plus
        # one full circle: 200 + 25π mm². Extruded 10 mm the volume is
        # 2000 + 250π mm³. The boundary is two lines and two arcs, not
        # a circle primitive.
        analytic = 2000 + 250 * math.pi

        part = _part('slot')

        @part.sketch(part.XY_plane, name='sk')
        def sk_(sk):
            left = sk.point(0 * mm, 5 * mm, name='CL')
            right = sk.point(20 * mm, 5 * mm, name='CR')
            bottom_l = sk.point(0 * mm, 0 * mm, name='BL')
            bottom_r = sk.point(20 * mm, 0 * mm, name='BR')
            top_l = sk.point(0 * mm, 10 * mm, name='TL')
            top_r = sk.point(20 * mm, 10 * mm, name='TR')
            sk.line(bottom_l, bottom_r, name='Bottom')
            sk.arc(right, 5 * mm, -90 * degree, 180 * degree, name='Right')
            sk.line(top_r, top_l, name='Top')
            sk.arc(left, 5 * mm, 90 * degree, 180 * degree, name='Left')
            return sk

        part.extrude(sk_, depth=10 * mm, name='Pad')
        profile = _profile(part)
        assert _face_count(profile) == 1
        _valid(profile)
        assert _volume(_extrude(part)) == pytest.approx(analytic, abs=0.001)


class TestRefusedLoops:
    def test_a_circle_crossing_the_square_names_both_loops(self):
        part = _part('cross')

        @part.sketch(part.XY_plane, name='plate')
        def sk_(sk):
            _square(sk, 0, 0, 40, 'S')
            _circle(sk, 40, 20, 10, 'Hole')
            return sk

        part.extrude(sk_, depth=10 * mm, name='Pad')
        with pytest.raises(FeatureBuildError) as caught:
            FeatureEvaluator(part).evaluate()
        message = str(caught.value)
        assert "'Pad'" in message
        assert 'S1, S2, S3, S4' in message
        assert 'Hole' in message
        assert message.index('S1, S2, S3, S4') < message.index('Hole')
        assert 'intersect or overlap' in message

    def test_a_circle_tangent_to_the_square_names_both_loops(self):
        # Centre 5 mm in from the right edge, radius 5 mm: the circle
        # touches x = 40 and does not cross it. A tangent is an
        # overlap, not a hole.
        part = _part('tangent')

        @part.sketch(part.XY_plane, name='plate')
        def sk_(sk):
            _square(sk, 0, 0, 40, 'S')
            _circle(sk, 35, 20, 5, 'Tangent')
            return sk

        part.extrude(sk_, depth=10 * mm, name='Pad')
        with pytest.raises(FeatureBuildError) as caught:
            FeatureEvaluator(part).evaluate()
        message = str(caught.value)
        assert "'Pad'" in message
        assert "'plate'" in message
        assert 'S1, S2, S3, S4' in message
        assert 'Tangent' in message
        assert message.index('S1, S2, S3, S4') < message.index('Tangent')
        assert 'intersect or overlap' in message

    def test_an_open_loop_names_the_lines_and_the_feature(self):
        part = _part('open')

        @part.sketch(part.XY_plane, name='open_lines')
        def sk_(sk):
            a = sk.point(0 * mm, 0 * mm, name='A')
            b = sk.point(10 * mm, 0 * mm, name='B')
            c = sk.point(10 * mm, 10 * mm, name='C')
            sk.line(a, b, name='l1')
            sk.line(b, c, name='l2')
            return sk

        part.extrude(sk_, depth=10 * mm, name='Boss')
        with pytest.raises(FeatureBuildError) as caught:
            FeatureEvaluator(part).evaluate()
        message = str(caught.value)
        assert "'Boss'" in message
        assert "'open_lines'" in message
        assert 'open loop' in message
        assert message.index('l1') < message.index('l2')


class TestClosedSplineCrossing:
    def test_a_closed_spline_crossing_a_circle_is_a_named_overlap(self):
        """Three samples sit inside; the wires still cross.

        Poles at 10 mm, with one at 30 mm, on a periodic cubic. The
        Ø40 mm circle (r = 20) is crossed near the seam. Parameters
        1/4, 1/2 and 3/4 are all inside the circle, which is why a
        point test reports a hole. ``BRepExtrema`` distance is zero.
        """
        from OCC.Core.BRepBuilderAPI import (
            BRepBuilderAPI_MakeEdge,
            BRepBuilderAPI_MakeFace,
            BRepBuilderAPI_MakeWire,
        )
        from OCC.Core.Geom import Geom_BSplineCurve
        from OCC.Core.TColStd import TColStd_Array1OfInteger, TColStd_Array1OfReal
        from OCC.Core.TColgp import TColgp_Array1OfPnt
        from OCC.Core.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt

        from kenforma.export.sketch_loops import ProfileLoop, nest_loops

        radii = (10.0, 10.0, 10.0, 10.0, 10.0, 30.0)
        count = len(radii)
        poles = TColgp_Array1OfPnt(1, count)
        for index, radius in enumerate(radii):
            angle = 2.0 * math.pi * index / count
            poles.SetValue(
                index + 1,
                gp_Pnt(radius * math.cos(angle), radius * math.sin(angle), 0.0),
            )
        knots = TColStd_Array1OfReal(1, count + 1)
        mults = TColStd_Array1OfInteger(1, count + 1)
        for index in range(1, count + 2):
            knots.SetValue(index, float(index - 1))
            mults.SetValue(index, 1)
        curve = Geom_BSplineCurve(poles, knots, mults, 3, True)
        spline = BRepBuilderAPI_MakeWire(
            BRepBuilderAPI_MakeEdge(curve).Edge()).Wire()
        circle = BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(
            gp_Circ(gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), 20.0)).Edge()
        ).Wire()
        spline_face = BRepBuilderAPI_MakeFace(spline).Face()
        circle_face = BRepBuilderAPI_MakeFace(circle).Face()

        samples = FeatureEvaluator._curve_samples(spline)
        assert [
            FeatureEvaluator._classify_point3d(circle_face, point)
            for point in samples
        ] == ['in', 'in', 'in']
        assert FeatureEvaluator._wires_meet(spline, circle)

        circle_loop = ProfileLoop(
            label='Circle', order=0, kind='circle',
            segments=(('circle', 0.0, 0.0, 0.020),),
            vertices=(), circle=(0.0, 0.0, 0.020),
        )
        spline_loop = ProfileLoop(
            label='Spline', order=1, kind='path',
            segments=(('spline',),), vertices=(),
        )
        built = {
            id(circle_loop): (circle, circle_face),
            id(spline_loop): (spline, spline_face),
        }
        evaluator = FeatureEvaluator(_part('spline'))

        def relate(left, right, built=built, evaluator=evaluator):
            wire_a, face_a = built[id(left)]
            wire_b, face_b = built[id(right)]
            return evaluator._relate_wires(wire_a, face_a, wire_b, face_b)

        with pytest.raises(FeatureBuildError) as caught:
            nest_loops(
                [circle_loop, spline_loop],
                feature='Pad', sketch_name='plate', relate=relate)
        assert str(caught.value) == (
            "'Pad': sketch 'plate' loops 'Circle' and 'Spline' "
            "intersect or overlap."
        )


class TestHolesThatMeet:
    def test_overlapping_holes_name_both(self):
        part = _part('overlap')

        @part.sketch(part.XY_plane, name='plate')
        def sk_(sk):
            _square(sk, 0, 0, 40, 'S')
            _circle(sk, 15, 20, 8, 'H1')
            _circle(sk, 25, 20, 8, 'H2')
            return sk

        part.extrude(sk_, depth=10 * mm, name='Pad')
        with pytest.raises(FeatureBuildError) as caught:
            FeatureEvaluator(part).evaluate()
        assert str(caught.value) == (
            "'Pad': sketch 'plate' loops 'H1' and 'H2' intersect or overlap."
        )

    def test_touching_holes_name_both(self):
        part = _part('touch')

        @part.sketch(part.XY_plane, name='plate')
        def sk_(sk):
            _square(sk, 0, 0, 40, 'S')
            _circle(sk, 12, 20, 8, 'H1')
            _circle(sk, 28, 20, 8, 'H2')
            return sk

        part.extrude(sk_, depth=10 * mm, name='Pad')
        with pytest.raises(FeatureBuildError) as caught:
            FeatureEvaluator(part).evaluate()
        assert str(caught.value) == (
            "'Pad': sketch 'plate' loops 'H1' and 'H2' intersect or overlap."
        )


class TestMixedHolesOnEveryPlane:
    """A circle hole and a square hole, oriented per wire.

    On XZ the sketch axes are left-handed against the plane normal:
    a 2D-positive polygon is clockwise about +Y, and a circle built on
    that normal is counter-clockwise. Flipping every hole together
    repairs one kind and breaks the other, and the solid used to come
    back as volume 0 with a warning. Each hole is oriented on its own.
    A failure is ``FeatureBuildError``, not that warning.
    """

    @pytest.mark.parametrize('plane_name', ['XY_plane', 'YZ_plane', 'XZ_plane'])
    def test_circle_and_square_holes_keep_their_volume(self, plane_name):
        # Outer 40×40 mm. Circle r = 5 mm at (28, 28). Square hole
        # 8×8 mm at (2, 2). Neither hole meets the other or the wall.
        # Depth 10 mm: (40·40 − π·5² − 8·8) · 10 = 15360 − 250π mm³.
        # Faces: two caps, four outer walls, one cylinder, four hole walls.
        analytic = 15360 - 250 * math.pi
        # Default direction is +Z. YZ and XZ extrude along their own
        # normal; anything else warns and falls back, which would hide
        # a real build warning in this assertion.
        direction = {'XY_plane': '+Z', 'YZ_plane': '+X', 'XZ_plane': '+Y'}

        part = _part(f'mixed_{plane_name}')

        @part.sketch(getattr(part, plane_name), name='sk')
        def sk_(sk):
            _square(sk, 0, 0, 40, 'S')
            _circle(sk, 28, 28, 5, 'Round')
            _square(sk, 2, 2, 8, 'H')
            return sk

        part.extrude(sk_, depth=10 * mm, direction=direction[plane_name],
                     name='Pad')
        evaluator = FeatureEvaluator(part)
        solid = evaluator.evaluate()[0]
        assert evaluator.warnings == []
        assert _volume(solid) == pytest.approx(analytic, abs=0.001)
        assert _face_count(solid) == 11
        _valid(solid)
        _valid(_profile(part))


class TestConstructionIsNotProfile:
    """``sk.construction()`` stays in ``_lines`` / ``_circles``.

    It is a reference. On base a polyline ignores the extra line, so a
    centreline still extrudes the 40×40×10 mm plate (16000 mm³, 6
    faces). A construction pitch circle is not a loop either: the bolt
    holes are the profile. Base used ``circles[0]`` and, with the pitch
    circle created first, extruded that disc (4000π mm³) and warned.
    Excluding construction builds the bolts.
    """

    def test_a_polyline_and_a_construction_centreline_is_the_plate(self):
        part = _part('centreline')

        @part.sketch(part.XY_plane, name='sk')
        def sk_(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (40 * mm, 0 * mm),
                (40 * mm, 40 * mm), (0 * mm, 40 * mm),
            ], name='outline')
            start = sk.point(0 * mm, 20 * mm, name='A')
            end = sk.point(40 * mm, 20 * mm, name='B')
            axis = sk.line(start, end, name='axis')
            sk.construction(axis, name='CL')
            return sk

        part.extrude(sk_, depth=10 * mm, name='Pad')
        evaluator = FeatureEvaluator(part)
        solid = evaluator.evaluate()[0]
        assert evaluator.warnings == []
        assert _volume(solid) == pytest.approx(16000.0, abs=0.001)
        assert _face_count(solid) == 6
        _valid(solid)

    def test_a_construction_pitch_circle_leaves_the_bolts(self):
        # PCD r = 20 mm, four Ø6 mm bolts on it, depth 10 mm.
        # 4 · π · 3² · 10 = 360π mm³. Twelve faces: three per bolt.
        analytic = 360 * math.pi

        part = _part('bolts')

        @part.sketch(part.XY_plane, name='sk')
        def sk_(sk):
            origin = sk.point(0 * mm, 0 * mm, name='O')
            pitch = sk.circle(origin, 20 * mm, name='PCD')
            sk.construction(pitch, name='PCD_CL')
            for index, (x, y) in enumerate((
                (20, 0), (0, 20), (-20, 0), (0, -20),
            )):
                centre = sk.point(x * mm, y * mm, name=f'C{index}')
                sk.circle(centre, 3 * mm, name=f'B{index}')
            return sk

        part.extrude(sk_, depth=10 * mm, name='Pad')
        evaluator = FeatureEvaluator(part)
        solid = evaluator.evaluate()[0]
        assert evaluator.warnings == []
        assert _volume(solid) == pytest.approx(analytic, abs=0.001)
        assert _volume(solid) != pytest.approx(4000 * math.pi, rel=0.01)
        assert _face_count(solid) == 12
        _valid(solid)


class TestProductionPathCoversThePlainNesting:
    """The plain suite classifies without OpenCASCADE.

    These two are the plain cases that had no extruded twin: a
    concentric ring, and a stray line beside a closed square.
    """

    def test_concentric_circles_extrude_to_a_ring(self):
        # r = 20 mm and r = 10 mm, depth 10 mm.
        # (π·20² − π·10²) · 10 = 3000π mm³. Four faces.
        analytic = 3000 * math.pi

        part = _part('ring')

        @part.sketch(part.XY_plane, name='sk')
        def sk_(sk):
            _circle(sk, 0, 0, 20, 'Outer')
            _circle(sk, 0, 0, 10, 'Inner')
            return sk

        part.extrude(sk_, depth=10 * mm, name='Pad')
        evaluator = FeatureEvaluator(part)
        solid = evaluator.evaluate()[0]
        assert evaluator.warnings == []
        assert _volume(solid) == pytest.approx(analytic, abs=0.001)
        assert _face_count(solid) == 4
        profile = _profile(part)
        assert len(_wires(profile)) == 2
        _valid(profile)
        _valid(solid)

    def test_a_stray_line_beside_a_square_is_refused(self):
        part = _part('stray')

        @part.sketch(part.XY_plane, name='mixed')
        def sk_(sk):
            _square(sk, 0, 0, 40, 'S')
            start = sk.point(50 * mm, 0 * mm, name='P')
            end = sk.point(60 * mm, 0 * mm, name='Q')
            sk.line(start, end, name='stray')
            return sk

        part.extrude(sk_, depth=10 * mm, name='Pad')
        with pytest.raises(FeatureBuildError) as caught:
            FeatureEvaluator(part).evaluate()
        assert 'stray' in str(caught.value)
        assert 'open loop' in str(caught.value)


class TestClosedArcLoop:
    def test_two_semicircles_extrude_to_a_disc(self):
        # Radius 5 mm, depth 10 mm. π·5²·10 = 250π mm³.
        analytic = 250 * math.pi

        part = _part('arc_disc')

        @part.sketch(part.XY_plane, name='sk')
        def sk_(sk):
            origin = sk.point(0 * mm, 0 * mm, name='O')
            sk.arc(origin, 5 * mm, 0 * degree, 180 * degree, name='Upper')
            sk.arc(origin, 5 * mm, 180 * degree, 180 * degree, name='Lower')
            return sk

        part.extrude(sk_, depth=10 * mm, name='Pad')
        profile = _profile(part)
        assert _face_count(profile) == 1
        _valid(profile)
        assert _volume(_extrude(part)) == pytest.approx(analytic, abs=0.001)
