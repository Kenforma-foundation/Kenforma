"""sk.style_spline — SolidWorks style spline (kernel entity).

A single-span Bezier of degree 3 / 5 / 7, or a clamped uniform
B-spline when there are more than degree+1 control points.
"""

from __future__ import annotations

import pickle

import numpy as np
import pytest

from kenforma.color import ColorRegistry
from kenforma.geometry.hashing import _sketch_entities
from kenforma.part import Material, Part
from kenforma.sketch import Sketch, SketchPlane, SketchStyleSpline
from kenforma.sketch._style_spline import (
    coincident_control_points_message,
    too_few_points_message,
    unique_knots_and_multiplicities,
    unsupported_degree_message,
)
from kenforma.solver import ConstraintSolver, ConstraintSystemStatus, entity_dof
from kenforma.units import UnitSystem, inch, meter, mm


UNDER = ConstraintSystemStatus.UNDERCONSTRAINED


@pytest.fixture
def sk():
    return Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem('mm', 'degree'),
        registry=ColorRegistry(),
    )


def _cubic_poles(sk):
    """Unit-square cubic: C(0)=(0,0), C(1)=(0,1), C(0.5)=(0.75, 0.5) m."""
    p0 = sk.point(0.0 * meter, 0.0 * meter, name='P0')
    p1 = sk.point(1.0 * meter, 0.0 * meter, name='P1')
    p2 = sk.point(1.0 * meter, 1.0 * meter, name='P2')
    p3 = sk.point(0.0 * meter, 1.0 * meter, name='P3')
    return p0, p1, p2, p3


class TestEvaluate:
    def test_shape_at_t_0_half_1(self, sk):
        spline = sk.style_spline(_cubic_poles(sk), degree=3, name='S')
        assert spline.evaluate_at(0.0) == pytest.approx((0.0, 0.0))
        assert spline.evaluate_at(1.0) == pytest.approx((0.0, 1.0))
        # Bernstein: (P0 + 3 P1 + 3 P2 + P3) / 8
        assert spline.evaluate_at(0.5) == pytest.approx((0.75, 0.5))

    def test_quantity_coordinates(self, sk):
        spline = sk.style_spline(
            [
                (0 * mm, 0 * mm),
                (10 * mm, 0 * mm),
                (10 * mm, 10 * mm),
                (0 * mm, 10 * mm),
            ],
            degree=3,
            name='Q',
        )
        assert spline.evaluate_at(0.0) == pytest.approx((0.0, 0.0))
        assert spline.evaluate_at(1.0) == pytest.approx((0.0, 0.01))

    def test_degree_5_and_7_are_accepted(self, sk):
        poles5 = [
            sk.point(float(i) * mm, (i % 2) * mm, name=f'A{i}')
            for i in range(6)
        ]
        poles7 = [
            sk.point(float(i) * mm, ((i + 1) % 2) * mm, name=f'B{i}')
            for i in range(8)
        ]
        s5 = sk.style_spline(poles5, degree=5, name='D5')
        s7 = sk.style_spline(poles7, degree=7, name='D7')
        assert s5.degree == 5
        assert s7.degree == 7
        assert s5.evaluate_at(0.0) == pytest.approx((poles5[0].x, poles5[0].y))
        assert s7.evaluate_at(1.0) == pytest.approx((poles7[-1].x, poles7[-1].y))

    def test_extra_poles_are_a_clamped_bspline(self, sk):
        poles = [
            sk.point(float(i) * mm, 0 * mm, name=f'C{i}')
            for i in range(7)
        ]
        spline = sk.style_spline(poles, degree=3, name='multi')
        assert spline.n_points == 7
        assert spline.evaluate_at(0.0) == pytest.approx((0.0, 0.0))
        assert spline.evaluate_at(1.0) == pytest.approx((0.006, 0.0))
        mid = spline.evaluate_at(0.5)
        assert mid[1] == pytest.approx(0.0)
        assert 0.0 < mid[0] < 0.006


class TestRefusals:
    def test_too_few_points(self, sk):
        pts = [
            sk.point(0 * mm, 0 * mm, name='A'),
            sk.point(1 * mm, 0 * mm, name='B'),
            sk.point(2 * mm, 1 * mm, name='C'),
        ]
        with pytest.raises(ValueError) as excinfo:
            sk.style_spline(pts, degree=3, name='short')
        assert str(excinfo.value) == too_few_points_message('short', 3, 3)

    def test_unsupported_degree(self, sk):
        pts = _cubic_poles(sk)
        with pytest.raises(ValueError) as excinfo:
            sk.style_spline(pts, degree=4, name='deg4')
        assert str(excinfo.value) == unsupported_degree_message('deg4', 4)

    def test_coincident_consecutive_control_points(self, sk):
        pts = [
            sk.point(0 * mm, 0 * mm, name='D0'),
            sk.point(0 * mm, 0 * mm, name='D1'),
            sk.point(10 * mm, 5 * mm, name='D2'),
            sk.point(20 * mm, 0 * mm, name='D3'),
        ]
        with pytest.raises(ValueError) as excinfo:
            sk.style_spline(pts, degree=3, name='degen')
        assert str(excinfo.value) == coincident_control_points_message('degen')


def _sketch_fingerprint(sk):
    """Entity count, point count, ids, and hash-feeding sketch lines."""
    return (
        sk.n_entities,
        len(sk._points),
        tuple(entity.id for entity in sk._entities),
        tuple(point.id for point in sk._points.values()),
        tuple(sk._style_splines),
        tuple(_sketch_entities(sk, where='style-spline-refuse')),
    )


class TestRefusalLeavesSketchUnchanged:
    """A refused style_spline call must not create points or entities."""

    def test_each_refusal_path_leaves_the_sketch_unchanged(self, sk):
        existing = sk.style_spline(
            [
                (0 * mm, 0 * mm),
                (10 * mm, 0 * mm),
                (10 * mm, 10 * mm),
                (0 * mm, 10 * mm),
            ],
            degree=3,
            name='S',
        )
        assert existing.name == 'S'
        before = _sketch_fingerprint(sk)
        cases = (
            (
                ValueError,
                too_few_points_message('short', 3, 3),
                {
                    'points': [
                        (0 * mm, 0 * mm),
                        (1 * mm, 0 * mm),
                        (2 * mm, 1 * mm),
                    ],
                    'degree': 3,
                    'name': 'short',
                },
            ),
            (
                ValueError,
                too_few_points_message('short_unit', 3, 3),
                {
                    'points': [(0, 0), (1, 0), (2, 1)] * mm,
                    'degree': 3,
                    'name': 'short_unit',
                },
            ),
            (
                ValueError,
                unsupported_degree_message('deg4', 4),
                {
                    'points': [
                        (0 * mm, 0 * mm),
                        (10 * mm, 0 * mm),
                        (10 * mm, 10 * mm),
                        (0 * mm, 10 * mm),
                    ],
                    'degree': 4,
                    'name': 'deg4',
                },
            ),
            (
                ValueError,
                coincident_control_points_message('degen'),
                {
                    'points': [
                        (0 * mm, 0 * mm),
                        (0 * mm, 0 * mm),
                        (10 * mm, 5 * mm),
                        (20 * mm, 0 * mm),
                    ],
                    'degree': 3,
                    'name': 'degen',
                },
            ),
            (
                ValueError,
                "Style spline 'S' already exists in sketch",
                {
                    'points': [
                        (0 * mm, 0 * mm),
                        (10 * mm, 0 * mm),
                        (10 * mm, 10 * mm),
                        (0 * mm, 10 * mm),
                    ],
                    'degree': 3,
                    'name': 'S',
                },
            ),
            (
                TypeError,
                (
                    "sk.style_spline 'bare' expects each point to "
                    "contain length Quantities (e.g. (0*mm, 0*mm)), "
                    "or SketchPoints, or the whole list times a unit "
                    "([(0, 0), (1, 0)] * mm). Got bare "
                    "int."
                ),
                {
                    'points': [
                        (0 * mm, 0 * mm),
                        (1, 0),
                        (10 * mm, 10 * mm),
                        (0 * mm, 10 * mm),
                    ],
                    'degree': 3,
                    'name': 'bare',
                },
            ),
            (
                TypeError,
                (
                    "sk.style_spline 'pair' expects (x, y) Quantity "
                    "pairs or SketchPoints."
                ),
                {
                    'points': [
                        (0 * mm, 0 * mm),
                        (10 * mm, 0 * mm, 1 * mm),
                        (10 * mm, 10 * mm),
                        (0 * mm, 10 * mm),
                    ],
                    'degree': 3,
                    'name': 'pair',
                },
            ),
            (
                TypeError,
                (
                    "sk.style_spline 'seq' expects a sequence of "
                    "SketchPoints or Quantity coordinates, got "
                    "int."
                ),
                {'points': 3, 'degree': 3, 'name': 'seq'},
            ),
        )
        for exc_type, message, kwargs in cases:
            with pytest.raises(exc_type) as excinfo:
                sk.style_spline(**kwargs)
            assert str(excinfo.value) == message
            assert _sketch_fingerprint(sk) == before

    def test_mixed_quantity_refusal_does_not_create_points(self, sk):
        p0 = sk.point(0 * mm, 0 * mm, name='A')
        before = _sketch_fingerprint(sk)
        with pytest.raises(ValueError) as excinfo:
            sk.style_spline(
                [p0, (0 * mm, 0 * mm), (10 * mm, 5 * mm), (20 * mm, 0 * mm)],
                degree=3,
                name='degen',
            )
        assert str(excinfo.value) == coincident_control_points_message('degen')
        assert _sketch_fingerprint(sk) == before


class TestDof:
    def test_two_dof_per_control_point(self, sk):
        spline = sk.style_spline(_cubic_poles(sk), degree=3, name='S')
        report = entity_dof(sk)
        assert report[spline.id].dof == 8
        assert report[spline.id].state is UNDER
        assert report.total_dof == 8
        for name in ('P0', 'P1', 'P2', 'P3'):
            assert report[sk.get_entity(name).id].dof == 2


class TestTangent:
    def test_tangent_to_a_line_at_an_end(self, sk):
        p0 = sk.point(0 * mm, 0 * mm, name='P0')
        p1 = sk.point(10 * mm, 0 * mm, name='P1')
        p2 = sk.point(20 * mm, 10 * mm, name='P2')
        p3 = sk.point(30 * mm, 0 * mm, name='P3')
        spline = sk.style_spline([p0, p1, p2, p3], degree=3, name='S')
        free = sk.point(40 * mm, 20 * mm, name='Q')
        line = sk.line(p3, free, name='L')
        sk.constrain(
            sk.fixed_point(p0),
            sk.fixed_point(p1),
            sk.fixed_point(p2),
            sk.fixed_point(p3),
            sk.tangent(spline, line),
        )
        result = ConstraintSolver().solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)
        qx, qy = result.positions['Q']
        px, py = result.positions['P3']
        hx = p3.x - p2.x
        hy = p3.y - p2.y
        cross = (qx - px) * hy - (qy - py) * hx
        assert abs(cross) == pytest.approx(0.0, abs=1e-9)
        assert abs(qy - py) + abs(qx - px) > 1e-6


class TestClosedProfileExtrude:
    def test_closed_profile_extrude_containing_a_style_spline(self):
        part = Part(
            name='boss',
            units=UnitSystem('mm', 'degree'),
            material=Material.aluminum(),
            registry=ColorRegistry(),
        )

        @part.sketch(part.XY_plane, name='profile')
        def profile(sk):
            p0 = sk.point(0 * mm, 0 * mm, name='P0')
            p1 = sk.point(10 * mm, 15 * mm, name='P1')
            p2 = sk.point(30 * mm, 15 * mm, name='P2')
            p3 = sk.point(40 * mm, 0 * mm, name='P3')
            sk.style_spline([p0, p1, p2, p3], degree=3, name='bump')
            p4 = sk.point(40 * mm, -10 * mm, name='P4')
            p5 = sk.point(0 * mm, -10 * mm, name='P5')
            sk.line(p3, p4, name='R')
            sk.line(p4, p5, name='B')
            sk.line(p5, p0, name='L')
            return sk

        feature = part.extrude(profile, depth=8 * mm, name='Pad')
        assert feature is not None
        assert part.get_feature('Pad') is feature
        assert part.has_named_face('Pad.top')
        assert part.has_named_face('Pad.bottom')
        poly = part.get_feature('profile').params['sketch'].get_entity('bump')
        assert isinstance(poly, SketchStyleSpline)
        samples = poly.to_polyline()
        assert len(samples) >= 2
        assert samples[0] == pytest.approx((0.0, 0.0))
        assert samples[-1] == pytest.approx((0.04, 0.0))

    def test_closed_profile_loop_includes_the_style_spline(self):
        from kenforma.export.sketch_loops import closed_profile_loops

        part = Part(
            name='boss',
            units=UnitSystem('mm', 'degree'),
            material=Material.aluminum(),
            registry=ColorRegistry(),
        )

        @part.sketch(part.XY_plane, name='profile')
        def profile(sk):
            p0 = sk.point(0 * mm, 0 * mm, name='P0')
            p1 = sk.point(10 * mm, 15 * mm, name='P1')
            p2 = sk.point(30 * mm, 15 * mm, name='P2')
            p3 = sk.point(40 * mm, 0 * mm, name='P3')
            sk.style_spline([p0, p1, p2, p3], degree=3, name='bump')
            p4 = sk.point(40 * mm, -10 * mm, name='P4')
            p5 = sk.point(0 * mm, -10 * mm, name='P5')
            sk.line(p3, p4, name='R')
            sk.line(p4, p5, name='B')
            sk.line(p5, p0, name='L')
            return sk

        part.extrude(profile, depth=8 * mm, name='Pad')
        sk = part.get_feature('profile').params['sketch']
        loops = closed_profile_loops(sk, feature='Pad')
        assert len(loops) == 1
        kinds = [seg[0] for seg in loops[0].segments]
        assert kinds.count('style_spline') == 1
        assert kinds.count('line') == 3


class TestKnots:
    def test_unique_knots_match_clamped_uniform(self):
        knots, mults = unique_knots_and_multiplicities(4, 3)
        assert knots == [0.0, 1.0]
        assert mults == [4, 4]
        knots, mults = unique_knots_and_multiplicities(5, 3)
        assert knots == [0.0, 0.5, 1.0]
        assert mults == [4, 1, 4]


class TestSaveLoad:
    def test_to_dict_and_from_dict_round_trip(self, sk):
        spline = sk.style_spline(_cubic_poles(sk), degree=3, name='S')
        payload = spline.to_dict()
        assert payload['type'] == 'style_spline'
        assert payload['degree'] == 3
        assert payload['points'] == ['P0', 'P1', 'P2', 'P3']
        other = Sketch(
            plane=SketchPlane.XY,
            units=sk._units,
            registry=ColorRegistry(),
        )
        rebuilt_pts = [
            other.point(x * meter, y * meter, name=name)
            for name, (x, y) in zip(payload['points'], payload['points_si'])
        ]
        loaded = SketchStyleSpline.from_dict(
            payload, registry=other._registry, units=other._units,
            points=rebuilt_pts,
        )
        for t in (0.0, 0.5, 1.0):
            assert loaded.evaluate_at(t) == pytest.approx(spline.evaluate_at(t))

    def test_pickle_round_trip(self, sk):
        spline = sk.style_spline(_cubic_poles(sk), degree=3, name='S')
        expected = [spline.evaluate_at(t) for t in (0.0, 0.5, 1.0)]
        loaded = pickle.loads(pickle.dumps(sk))
        again = loaded.get_entity('S')
        assert isinstance(again, SketchStyleSpline)
        assert again.degree == 3
        for t, want in zip((0.0, 0.5, 1.0), expected):
            assert again.evaluate_at(t) == pytest.approx(want)


class TestHashing:
    def test_style_spline_is_hashed_and_existing_lines_stay_put(self, sk):
        a = sk.point(0 * mm, 0 * mm, name='A')
        b = sk.point(10 * mm, 0 * mm, name='B')
        sk.line(a, b, name='L')
        before = _sketch_entities(sk, where='style-spline')
        assert all(not line.startswith('style_spline|') for line in before)
        sk.style_spline(_cubic_poles(sk), degree=3, name='S')
        after = _sketch_entities(sk, where='style-spline')
        for line in before:
            assert line in after
        spline_lines = [line for line in after if line.startswith('style_spline|')]
        assert len(spline_lines) == 1
        assert '|3|' in spline_lines[0]
        assert spline_lines[0].startswith('style_spline|S|')
