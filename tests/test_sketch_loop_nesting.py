"""Plain-tier nesting for ``_sketch_to_face``.

The classifier lives in ``kenforma.export.sketch_loops`` and does not
import OpenCASCADE, so these tests run with the pure-Python suite.
Production nesting is ``FeatureEvaluator._sketch_to_face``; the same
profiles are extruded there in ``tests/test_sketch_to_face_loops.py``.
"""

from __future__ import annotations

import numpy as np
import pytest

from kenforma.drawing.binding.expected import expected_attrs
from kenforma.export.sketch_loops import classify_sketch_profile
from kenforma.export.step import FeatureBuildError
from kenforma.part import Material, Part
from kenforma.sketch import Sketch
from kenforma.units import UnitSystem, degree, mm


def _sketch(name='sk'):
    return Sketch(name=name)


def _square(sk, x0, y0, size, names):
    a = sk.point(x0 * mm, y0 * mm, name=names[0])
    b = sk.point((x0 + size) * mm, y0 * mm, name=names[1])
    c = sk.point((x0 + size) * mm, (y0 + size) * mm, name=names[2])
    d = sk.point(x0 * mm, (y0 + size) * mm, name=names[3])
    sk.line(a, b, name=names[4])
    sk.line(b, c, name=names[5])
    sk.line(c, d, name=names[6])
    sk.line(d, a, name=names[7])


def _circle(sk, x, y, radius, name):
    center = sk.point(x * mm, y * mm, name=name + '_c')
    sk.circle(center, radius * mm, name=name)


class TestNesting:
    def test_a_circle_inside_a_square_is_a_hole(self):
        sk = _sketch()
        _square(sk, 0, 0, 40, ('A', 'B', 'C', 'D', 'S1', 'S2', 'S3', 'S4'))
        _circle(sk, 20, 20, 5, 'Hole')
        faces = classify_sketch_profile(sk, feature='Pad')
        assert len(faces) == 1
        assert faces[0].outer.label == 'S1, S2, S3, S4'
        assert [hole.label for hole in faces[0].holes] == ['Hole']

    def test_an_island_inside_a_hole_is_its_own_face(self):
        sk = _sketch()
        _square(sk, 0, 0, 40, ('A', 'B', 'C', 'D', 'S1', 'S2', 'S3', 'S4'))
        _circle(sk, 20, 20, 10, 'Hole')
        _square(sk, 15, 15, 10, ('E', 'F', 'G', 'H', 'I1', 'I2', 'I3', 'I4'))
        faces = classify_sketch_profile(sk, feature='Pad')
        assert len(faces) == 2
        assert faces[0].outer.label == 'S1, S2, S3, S4'
        assert [hole.label for hole in faces[0].holes] == ['Hole']
        assert faces[1].outer.label == 'I1, I2, I3, I4'
        assert faces[1].holes == ()

    def test_two_disjoint_profiles_are_two_faces(self):
        sk = _sketch()
        _square(sk, 0, 0, 40, ('A', 'B', 'C', 'D', 'S1', 'S2', 'S3', 'S4'))
        _circle(sk, 100, 20, 5, 'Disc')
        faces = classify_sketch_profile(sk, feature='Pad')
        assert len(faces) == 2
        assert faces[0].holes == ()
        assert faces[1].holes == ()
        assert {face.outer.label for face in faces} == {
            'S1, S2, S3, S4', 'Disc'}

    def test_concentric_circles_are_one_face_with_a_hole(self):
        sk = _sketch()
        _circle(sk, 0, 0, 10, 'Inner')
        _circle(sk, 0, 0, 20, 'Outer')
        faces = classify_sketch_profile(sk, feature='Ring')
        assert len(faces) == 1
        assert faces[0].outer.label == 'Outer'
        assert [hole.label for hole in faces[0].holes] == ['Inner']

    def test_two_semicircle_arcs_are_one_closed_loop(self):
        sk = _sketch()
        center = sk.point(0 * mm, 0 * mm, name='O')
        sk.arc(center, 5 * mm, 0 * degree, 180 * degree, name='Upper')
        sk.arc(center, 5 * mm, 180 * degree, 180 * degree, name='Lower')
        faces = classify_sketch_profile(sk, feature='Disc')
        assert len(faces) == 1
        assert faces[0].holes == ()
        assert 'Upper' in faces[0].outer.label
        assert 'Lower' in faces[0].outer.label


class TestInvalidLoops:
    def test_intersecting_loops_name_both_and_the_feature(self):
        sk = _sketch('plate')
        _square(sk, 0, 0, 40, ('A', 'B', 'C', 'D', 'S1', 'S2', 'S3', 'S4'))
        # Centre on the right edge, so the circle crosses S2.
        _circle(sk, 40, 20, 10, 'Hole')
        with pytest.raises(FeatureBuildError) as caught:
            classify_sketch_profile(sk, feature='Pad')
        message = str(caught.value)
        assert "'Pad'" in message
        assert "'plate'" in message
        assert 'S1, S2, S3, S4' in message
        assert 'Hole' in message
        assert message.index('S1, S2, S3, S4') < message.index('Hole')
        assert 'intersect or overlap' in message

    def test_a_circle_tangent_to_the_square_names_both_loops(self):
        sk = _sketch('plate')
        _square(sk, 0, 0, 40, ('A', 'B', 'C', 'D', 'S1', 'S2', 'S3', 'S4'))
        # Radius reaches the right edge and stops there.
        _circle(sk, 35, 20, 5, 'Tangent')
        with pytest.raises(FeatureBuildError) as caught:
            classify_sketch_profile(sk, feature='Pad')
        message = str(caught.value)
        assert "'Pad'" in message
        assert 'S1, S2, S3, S4' in message
        assert 'Tangent' in message
        assert message.index('S1, S2, S3, S4') < message.index('Tangent')
        assert 'intersect or overlap' in message

    def test_an_open_loop_names_its_lines_in_creation_order(self):
        sk = _sketch('open_lines')
        a = sk.point(0 * mm, 0 * mm, name='A')
        b = sk.point(10 * mm, 0 * mm, name='B')
        c = sk.point(10 * mm, 10 * mm, name='C')
        sk.line(a, b, name='l1')
        sk.line(b, c, name='l2')
        with pytest.raises(FeatureBuildError) as caught:
            classify_sketch_profile(sk, feature='Boss')
        message = str(caught.value)
        assert "'Boss'" in message
        assert "'open_lines'" in message
        assert 'open loop' in message
        assert message.index('l1') < message.index('l2')

    def test_an_open_line_beside_a_closed_square_is_still_refused(self):
        # Dropping the dangling line and extruding the square would be
        # the same silent miss this fix exists to stop.
        sk = _sketch('mixed')
        _square(sk, 0, 0, 40, ('A', 'B', 'C', 'D', 'S1', 'S2', 'S3', 'S4'))
        p = sk.point(50 * mm, 0 * mm, name='P')
        q = sk.point(60 * mm, 0 * mm, name='Q')
        sk.line(p, q, name='stray')
        with pytest.raises(FeatureBuildError) as caught:
            classify_sketch_profile(sk, feature='Pad')
        assert 'stray' in str(caught.value)


_CLOSED_CURVE_MESSAGE = (
    "'Pad': sketch 'plate' holds curves and lines, and closed curve "
    "'Hole' is not a profile loop. A closed loop of lines, arcs, "
    "conics and parabolas, a polyline, a circle, an ellipse, and "
    "nested or disjoint combinations of those are supported."
)

_HOLE_OVERLAP_MESSAGE = (
    "'Pad': sketch 'plate' loops 'H1' and 'H2' intersect or overlap."
)


def _square_with_closed_curve():
    sk = _sketch('plate')
    _square(sk, 0, 0, 40, ('A', 'B', 'C', 'D', 'S1', 'S2', 'S3', 'S4'))
    sk.curve_points(
        np.array([[10.0, 10.0], [20.0, 10.0], [20.0, 20.0], [10.0, 20.0]]) * mm,
        closed=True, name='Hole')
    return sk


class TestClosedCurvePoints:
    def test_the_message_says_what_the_sketch_holds(self):
        with pytest.raises(FeatureBuildError) as caught:
            classify_sketch_profile(_square_with_closed_curve(), feature='Pad')
        assert str(caught.value) == _CLOSED_CURVE_MESSAGE

    def test_the_message_lists_what_is_supported(self):
        with pytest.raises(FeatureBuildError) as caught:
            classify_sketch_profile(_square_with_closed_curve(), feature='Pad')
        assert str(caught.value) == _CLOSED_CURVE_MESSAGE

    def test_an_open_curve_beside_a_square_is_still_the_square(self):
        sk = _sketch()
        _square(sk, 0, 0, 40, ('A', 'B', 'C', 'D', 'S1', 'S2', 'S3', 'S4'))
        sk.curve_points(np.array([[0.0, 0.0], [1.0, 1.0]]) * mm, name='guide')
        faces = classify_sketch_profile(sk, feature='Pad')
        assert len(faces) == 1
        assert faces[0].outer.label == 'S1, S2, S3, S4'
        assert faces[0].holes == ()


class TestHolesThatMeet:
    def test_overlapping_holes_name_both(self):
        sk = _sketch('plate')
        _square(sk, 0, 0, 40, ('A', 'B', 'C', 'D', 'S1', 'S2', 'S3', 'S4'))
        _circle(sk, 15, 20, 8, 'H1')
        _circle(sk, 25, 20, 8, 'H2')
        with pytest.raises(FeatureBuildError) as caught:
            classify_sketch_profile(sk, feature='Pad')
        assert str(caught.value) == _HOLE_OVERLAP_MESSAGE

    def test_touching_holes_name_both(self):
        sk = _sketch('plate')
        _square(sk, 0, 0, 40, ('A', 'B', 'C', 'D', 'S1', 'S2', 'S3', 'S4'))
        # Centres 16 mm apart, each radius 8 mm: the holes touch.
        _circle(sk, 12, 20, 8, 'H1')
        _circle(sk, 28, 20, 8, 'H2')
        with pytest.raises(FeatureBuildError) as caught:
            classify_sketch_profile(sk, feature='Pad')
        assert str(caught.value) == _HOLE_OVERLAP_MESSAGE


class TestCreationOrderAndDefects:
    def test_open_lines_and_arcs_are_listed_in_creation_order(self):
        sk = _sketch('slot')
        a = sk.point(0 * mm, 0 * mm, name='A')
        b = sk.point(10 * mm, 0 * mm, name='B')
        sk.line(a, b, name='Bot')
        right = sk.point(30 * mm, 5 * mm, name='R0')
        sk.arc(right, 5 * mm, 0 * degree, 90 * degree, name='R')
        c = sk.point(0 * mm, 10 * mm, name='C')
        d = sk.point(10 * mm, 10 * mm, name='D')
        sk.line(d, c, name='Top')
        left = sk.point(-20 * mm, 5 * mm, name='L0')
        sk.arc(left, 5 * mm, 90 * degree, 90 * degree, name='L')
        with pytest.raises(FeatureBuildError) as caught:
            classify_sketch_profile(sk, feature='Boss')
        assert str(caught.value) == (
            "'Boss': sketch 'slot' has open loops (Bot) and (R) "
            "and (Top) and (L)."
        )

    def test_a_zero_length_line_is_not_called_self_intersecting(self):
        sk = _sketch('sk')
        origin = sk.point(0 * mm, 0 * mm, name='O')
        sk.line(origin, origin, name='Z')
        with pytest.raises(FeatureBuildError) as caught:
            classify_sketch_profile(sk, feature='Pad')
        assert str(caught.value) == (
            "'Pad': sketch 'sk' has a zero-length line (Z)."
        )

    def test_a_duplicate_line_is_not_called_self_intersecting(self):
        sk = _sketch('plate')
        _square(sk, 0, 0, 40, ('A', 'B', 'C', 'D', 'S1', 'S2', 'S3', 'S4'))
        a = sk._points['A']
        b = sk._points['B']
        sk.line(a, b, name='Again')
        with pytest.raises(FeatureBuildError) as caught:
            classify_sketch_profile(sk, feature='Pad')
        message = str(caught.value)
        assert message == (
            "'Pad': sketch 'plate' has duplicate line (S1, Again)."
        )
        assert 'self-intersecting' not in message

    def test_line_ends_within_a_nanometre_still_close(self):
        sk = _sketch()
        # Separate point objects, half a nanometre apart. Arc ends
        # already snap at 1 nm; line ends use the same tolerance.
        gap = 5e-7 * mm
        a0 = sk.point(0 * mm, 0 * mm, name='A0')
        a1 = sk.point(gap, 0 * mm, name='A1')
        b0 = sk.point(10 * mm, 0 * mm, name='B0')
        b1 = sk.point(10 * mm, gap, name='B1')
        c0 = sk.point(10 * mm, 10 * mm, name='C0')
        c1 = sk.point(10 * mm - gap, 10 * mm, name='C1')
        d0 = sk.point(0 * mm, 10 * mm, name='D0')
        d1 = sk.point(0 * mm, 10 * mm - gap, name='D1')
        sk.line(a1, b0, name='Bottom')
        sk.line(b1, c0, name='Right')
        sk.line(c1, d0, name='Top')
        sk.line(d1, a0, name='Left')
        faces = classify_sketch_profile(sk, feature='Pad')
        assert len(faces) == 1
        assert faces[0].holes == ()

    def test_a_bowtie_of_lines_crosses_itself(self):
        # A sampled polyline that crosses is the existing polygon
        # warning: shipped revolves do that and still build. A chain
        # of lines that crosses is a loop this builder refuses.
        sk = _sketch('plate')
        a = sk.point(0 * mm, 0 * mm, name='A')
        b = sk.point(10 * mm, 10 * mm, name='B')
        c = sk.point(0 * mm, 10 * mm, name='C')
        d = sk.point(10 * mm, 0 * mm, name='D')
        sk.line(a, b, name='L1')
        sk.line(b, c, name='L2')
        sk.line(c, d, name='L3')
        sk.line(d, a, name='L4')
        with pytest.raises(FeatureBuildError) as caught:
            classify_sketch_profile(sk, feature='Pad')
        assert str(caught.value) == (
            "'Pad': sketch 'plate' loop 'L1, L2, L3, L4' crosses itself."
        )

    def test_every_overlapping_pair_is_named(self):
        sk = _sketch('plate')
        _circle(sk, 0, 0, 5, 'H1')
        _circle(sk, 4, 0, 5, 'H2')
        _circle(sk, 2, 3, 5, 'H3')
        with pytest.raises(FeatureBuildError) as caught:
            classify_sketch_profile(sk, feature='Pad')
        assert str(caught.value) == (
            "'Pad': sketch 'plate' loops 'H1' and 'H2', "
            "'H1' and 'H3', and 'H2' and 'H3' intersect or overlap."
        )

    def test_construction_geometry_is_not_a_loop(self):
        sk = _sketch()
        sk.polyline([
            (0 * mm, 0 * mm), (40 * mm, 0 * mm),
            (40 * mm, 40 * mm), (0 * mm, 40 * mm),
        ], name='outline')
        a = sk.point(0 * mm, 20 * mm, name='A')
        b = sk.point(40 * mm, 20 * mm, name='B')
        axis = sk.line(a, b, name='axis')
        sk.construction(axis, name='CL')
        centre = sk.point(20 * mm, 20 * mm, name='O')
        pitch = sk.circle(centre, 15 * mm, name='PCD')
        sk.construction(pitch, name='PCD_CL')
        faces = classify_sketch_profile(sk, feature='Pad')
        assert len(faces) == 1
        assert faces[0].outer.label == 'outline'
        assert faces[0].holes == ()


def _part(name='plate'):
    return Part(units=UnitSystem(length=mm, angle=degree),
                name=name, material=Material.aluminum())


class TestInnerWallNames:
    def test_an_off_centre_ring_names_the_bore(self):
        part = _part()

        @part.sketch(part.XY_plane, name='sk')
        def sk_(sk):
            _circle(sk, 0, 0, 20, 'Outer')
            _circle(sk, 4, 0, 5, 'Hole')
            return sk

        part.extrude(sk_, depth=10 * mm, name='Pad')
        names = [face.identifier for face in part.named_faces()]
        assert 'Pad.inner_lateral_0' in names
        assert 'Pad.lateral_inner' not in names
        attrs = expected_attrs(part.named_face('Pad.inner_lateral_0'), part)
        assert attrs['kind'] == 'cylinder'
        assert attrs['radius'] == pytest.approx(5.0)

    def test_two_holes_are_numbered_in_creation_order(self):
        part = _part()

        @part.sketch(part.XY_plane, name='sk')
        def sk_(sk):
            _square(sk, 0, 0, 40, ('A', 'B', 'C', 'D', 'S1', 'S2', 'S3', 'S4'))
            _circle(sk, 10, 20, 4, 'H0')
            _circle(sk, 30, 20, 4, 'H1')
            return sk

        part.extrude(sk_, depth=10 * mm, name='Pad')
        names = [face.identifier for face in part.named_faces()]
        assert 'Pad.top' in names
        assert 'Pad.bottom' in names
        assert 'Pad.inner_lateral_0' in names
        assert 'Pad.inner_lateral_1' in names
        first = expected_attrs(part.named_face('Pad.inner_lateral_0'), part)
        second = expected_attrs(part.named_face('Pad.inner_lateral_1'), part)
        assert first['radius'] == pytest.approx(4.0)
        assert second['radius'] == pytest.approx(4.0)
        assert first['point'][0] == pytest.approx(10.0)
        assert second['point'][0] == pytest.approx(30.0)

    def test_a_concentric_ring_keeps_lateral_inner(self):
        part = _part()

        @part.sketch(part.XY_plane, name='sk')
        def sk_(sk):
            _circle(sk, 0, 0, 20, 'Outer')
            _circle(sk, 0, 0, 10, 'Inner')
            return sk

        part.extrude(sk_, depth=10 * mm, name='Pad')
        names = [face.identifier for face in part.named_faces()]
        assert 'Pad.lateral_outer' in names
        assert 'Pad.lateral_inner' in names
        assert not any(name.startswith('Pad.inner_lateral_') for name in names)
