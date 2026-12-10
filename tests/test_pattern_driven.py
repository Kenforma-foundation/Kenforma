"""Curve / sketch / fill pattern authoring, stations, refusals, save/load."""

from __future__ import annotations

import math
import pickle

import pytest

from kenforma.geometry.hashing import part_geometry_hash
from kenforma.geometry.pattern_driven import (
    COUNT_LT_2,
    CURVE_TOO_SHORT,
    FILL_SPACING,
    NO_FILL_POINTS,
    NO_SKETCH_POINTS,
    NOT_A_CURVE,
    curve_stations,
    driven_pattern_placements,
    fill_stations,
    sketch_point_stations,
    unknown_feature,
)
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

from tests.test_geometry_hash import EXAMPLE_HASHES, _slab


def _part(name='driven'):
    return Part(
        name=name,
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )


def _cube(part, *, x=0.0, y=0.0, size=5.0, name='Pad'):
    @part.sketch(part.XY_plane, name=f'{name}_sk')
    def profile(sk):
        sk.polyline([
            (x * mm, y * mm),
            ((x + size) * mm, y * mm),
            ((x + size) * mm, (y + size) * mm),
            (x * mm, (y + size) * mm),
        ], name=f'{name}_outline')
        return sk

    return part.extrude(profile, depth=size * mm, name=name)


def _guide_line(part, *, length=60.0, name='guide'):
    @part.sketch(part.XY_plane, name=name)
    def guide(sk):
        a = sk.point(0.0 * mm, 0.0 * mm, name='G0')
        b = sk.point(length * mm, 0.0 * mm, name='G1')
        sk.line(a, b, name='C1')
        return sk

    return guide()


class TestPatternCurveAuthoring:
    def test_stores_count_and_curve(self):
        part = _part()
        pad = _cube(part)
        guide = _guide_line(part)
        pat = part.pattern_curve(pad, guide, count=4, name='Along')
        assert pat.kind == 'pattern_curve'
        assert pat.params['feature'] == 'Pad'
        assert pat.params['count'] == 4
        assert pat.params['align'] == 'none'
        assert pat.params['curve'] == 'guide'
        assert pat.params['entity'] == 'C1'

    def test_tangent_align(self):
        part = _part()
        pad = _cube(part)
        guide = _guide_line(part)
        pat = part.pattern_curve(
            pad, guide, count=3, align='tangent', name='Follow')
        assert pat.params['align'] == 'tangent'

    def test_stations_are_equal_along_a_line(self):
        part = _part()
        pad = _cube(part)
        guide = _guide_line(part, length=60.0)
        part.pattern_curve(pad, guide, count=4, name='Along')
        stations = curve_stations(part, guide, 4)
        xs = [round(s.point[0] * 1000.0, 9) for s in stations]
        assert xs == [0.0, 20.0, 40.0, 60.0]
        assert all(abs(s.point[1]) < 1e-12 for s in stations)

    def test_helix_stations_include_ends(self):
        part = _part()
        pad = _cube(part)
        helix = part.helix(radius=10 * mm, pitch=20 * mm, turns=1, name='Coil')
        part.pattern_curve(pad, helix, count=3, name='Along')
        stations = curve_stations(part, helix, 3)
        assert len(stations) == 3
        assert stations[0].point[2] == pytest.approx(0.0)
        assert stations[-1].point[2] == pytest.approx(0.020)

    def test_count_lt_2(self):
        part = _part()
        pad = _cube(part)
        guide = _guide_line(part)
        with pytest.raises(ValueError) as exc:
            part.pattern_curve(pad, guide, count=1)
        assert str(exc.value) == COUNT_LT_2
        with pytest.raises(ValueError) as exc:
            part.pattern_curve(pad, guide, count=0)
        assert str(exc.value) == COUNT_LT_2

    def test_not_a_curve(self):
        part = _part()
        pad = _cube(part)
        with pytest.raises(ValueError) as exc:
            part.pattern_curve(pad, pad, count=3)
        assert str(exc.value) == NOT_A_CURVE

    def test_curve_too_short(self):
        part = _part()
        pad = _cube(part)
        @part.sketch(part.XY_plane, name='tiny')
        def tiny(sk):
            a = sk.point(0.0 * mm, 0.0 * mm)
            b = sk.point(1e-8 * mm, 0.0 * mm)
            sk.line(a, b, name='short')
            return sk

        with pytest.raises(ValueError) as exc:
            part.pattern_curve(pad, tiny(), count=4)
        assert str(exc.value) == CURVE_TOO_SHORT

    def test_unknown_feature(self):
        part = _part()
        guide = _guide_line(part)
        with pytest.raises(ValueError) as exc:
            part.pattern_curve('Missing', guide, count=3)
        assert str(exc.value) == unknown_feature('pattern_curve', 'Missing')

    def test_refused_call_leaves_state_unchanged(self):
        part = _part()
        pad = _cube(part)
        n_features = part.n_features
        counters = dict(part._counters)
        predicted = part._next_auto_name('CrvPat')
        with pytest.raises(ValueError) as exc:
            part.pattern_curve(pad, pad, count=3)
        assert str(exc.value) == NOT_A_CURVE
        assert part.n_features == n_features
        assert dict(part._counters) == counters
        guide = _guide_line(part)
        pat = part.pattern_curve(pad, guide, count=3)
        assert pat.name == predicted

    def test_circle_station_is_on_true_radius(self):
        part = _part()
        pad = _cube(part)

        @part.sketch(part.XY_plane, name='ring')
        def ring(sk):
            c = sk.point(0.0 * mm, 0.0 * mm, name='C')
            sk.circle(c, 50.0 * mm, name='R1')
            return sk

        guide = ring()
        part.pattern_curve(pad, guide, count=5, name='Along')
        stations = curve_stations(part, guide, 5)
        assert len(stations) == 5
        ang = 2.0 * math.pi / 5.0
        radius = 0.050
        point = stations[1].point
        assert math.hypot(point[0], point[1]) == pytest.approx(radius, abs=1e-9)
        assert point[0] == pytest.approx(radius * math.cos(ang), abs=1e-9)
        assert point[1] == pytest.approx(radius * math.sin(ang), abs=1e-9)
        assert point[2] == pytest.approx(0.0, abs=1e-9)
        tx, ty, tz = stations[1].tangent
        assert tx == pytest.approx(-math.sin(ang), abs=1e-12)
        assert ty == pytest.approx(math.cos(ang), abs=1e-12)
        assert tz == pytest.approx(0.0, abs=1e-12)

    def test_tapered_helix_equal_arc_length(self):
        part = _part()
        pad = _cube(part)
        helix = part.helix(
            radius=10 * mm, pitch=20 * mm, turns=1,
            end_radius=20 * mm, name='Coil')
        part.pattern_curve(pad, helix, count=5, name='Along')
        stations = curve_stations(part, helix, 5)
        pitch, turns = 0.020, 1.0
        r0, r1 = 0.010, 0.020

        def _arc(u0, u1, n=64):
            acc = 0.0
            prev = None
            for i in range(n + 1):
                u = u0 + (u1 - u0) * i / n
                theta = 2.0 * math.pi * turns * u
                radius = r0 + (r1 - r0) * u
                point = (
                    radius * math.cos(theta),
                    radius * math.sin(theta),
                    pitch * turns * u,
                )
                if prev is not None:
                    acc += math.dist(prev, point)
                prev = point
            return acc

        us = [s.point[2] / (pitch * turns) for s in stations]
        spans = [_arc(us[i], us[i + 1]) for i in range(4)]
        assert all(abs(span - spans[0]) < 1e-5 for span in spans)
        assert abs(us[1] - us[0] - (us[2] - us[1])) > 1e-6


class TestPatternSketchAuthoring:
    def test_places_at_user_points(self):
        part = _part()
        pad = _cube(part)

        @part.sketch(part.XY_plane, name='spots')
        def spots(sk):
            sk.point(0.0 * mm, 0.0 * mm, name='A')
            sk.point(20.0 * mm, 0.0 * mm, name='B')
            sk.point(40.0 * mm, 10.0 * mm, name='C')
            return sk

        sk = spots()
        pat = part.pattern_sketch(pad, sk, name='AtPts')
        assert pat.kind == 'pattern_sketch'
        assert pat.params['count'] == 3
        assert pat.params['points'] == ['A', 'B', 'C']
        stations = sketch_point_stations(part, sk)
        assert [round(s.point[0] * 1000.0, 9) for s in stations] == [
            0.0, 20.0, 40.0]
        assert round(stations[2].point[1] * 1000.0, 9) == 10.0

    def test_sequence_of_points(self):
        part = _part()
        pad = _cube(part)

        @part.sketch(part.XY_plane, name='spots')
        def spots(sk):
            a = sk.point(0.0 * mm, 0.0 * mm, name='A')
            b = sk.point(15.0 * mm, 0.0 * mm, name='B')
            return sk, a, b

        sk, a, b = spots()
        pat = part.pattern_sketch(pad, [a, b], name='Pair')
        assert pat.params['count'] == 2
        assert pat.params['points'] == ['A', 'B']

    def test_no_sketch_points(self):
        part = _part()
        pad = _cube(part)

        @part.sketch(part.XY_plane, name='empty_pts')
        def empty(sk):
            return sk

        with pytest.raises(ValueError) as exc:
            part.pattern_sketch(pad, empty())
        assert str(exc.value) == NO_SKETCH_POINTS
        with pytest.raises(ValueError) as exc:
            part.pattern_sketch(pad, [])
        assert str(exc.value) == NO_SKETCH_POINTS

    def test_unknown_feature(self):
        part = _part()

        @part.sketch(part.XY_plane, name='spots')
        def spots(sk):
            sk.point(0.0 * mm, 0.0 * mm, name='A')
            sk.point(10.0 * mm, 0.0 * mm, name='B')
            return sk

        with pytest.raises(ValueError) as exc:
            part.pattern_sketch('Gone', spots())
        assert str(exc.value) == unknown_feature('pattern_sketch', 'Gone')


class TestPatternFillAuthoring:
    def test_grid_inside_square(self):
        part = _part()
        pad = _cube(part)

        @part.sketch(part.XY_plane, name='region')
        def region(sk):
            sk.polyline([
                (0.0 * mm, 0.0 * mm),
                (40.0 * mm, 0.0 * mm),
                (40.0 * mm, 40.0 * mm),
                (0.0 * mm, 40.0 * mm),
            ], name='box')
            return sk

        sk = region()
        pat = part.pattern_fill(pad, sk, spacing=20 * mm, name='Fill')
        assert pat.kind == 'pattern_fill'
        assert pat.params['count'] == 9
        stations = fill_stations(part, sk, 0.020)
        xs = sorted({round(s.point[0] * 1000.0, 9) for s in stations})
        ys = sorted({round(s.point[1] * 1000.0, 9) for s in stations})
        assert xs == [0.0, 20.0, 40.0]
        assert ys == [0.0, 20.0, 40.0]

    def test_spacing_must_be_positive(self):
        part = _part()
        pad = _cube(part)

        @part.sketch(part.XY_plane, name='region')
        def region(sk):
            sk.polyline([
                (0.0 * mm, 0.0 * mm),
                (40.0 * mm, 0.0 * mm),
                (40.0 * mm, 40.0 * mm),
                (0.0 * mm, 40.0 * mm),
            ])
            return sk

        with pytest.raises(ValueError) as exc:
            part.pattern_fill(pad, region(), spacing=0 * mm)
        assert str(exc.value) == FILL_SPACING

    def test_no_fill_points(self):
        part = _part()
        pad = _cube(part)

        @part.sketch(part.XY_plane, name='sliver')
        def sliver(sk):
            sk.polyline([
                (0.0 * mm, 0.0 * mm),
                (1.0 * mm, 0.0 * mm),
                (1.0 * mm, 1.0 * mm),
                (0.0 * mm, 1.0 * mm),
            ])
            return sk

        with pytest.raises(ValueError) as exc:
            part.pattern_fill(pad, sliver(), spacing=20 * mm)
        assert str(exc.value) == NO_FILL_POINTS

    def test_unknown_feature(self):
        part = _part()

        @part.sketch(part.XY_plane, name='region')
        def region(sk):
            sk.polyline([
                (0.0 * mm, 0.0 * mm),
                (40.0 * mm, 0.0 * mm),
                (40.0 * mm, 40.0 * mm),
                (0.0 * mm, 40.0 * mm),
            ])
            return sk

        with pytest.raises(ValueError) as exc:
            part.pattern_fill('Nope', region(), spacing=20 * mm)
        assert str(exc.value) == unknown_feature('pattern_fill', 'Nope')

    def test_open_polyline_refuses(self):
        part = _part()
        pad = _cube(part)

        @part.sketch(part.XY_plane, name='open_region')
        def region(sk):
            sk.polyline([
                (0.0 * mm, 0.0 * mm),
                (40.0 * mm, 0.0 * mm),
                (40.0 * mm, 40.0 * mm),
                (0.0 * mm, 40.0 * mm),
            ], closed=False, name='open')
            return sk

        with pytest.raises(ValueError) as exc:
            part.pattern_fill(pad, region(), spacing=20 * mm)
        assert str(exc.value) == NO_FILL_POINTS

    def test_hole_is_not_filled(self):
        part = _part()
        _cube(part)

        @part.sketch(part.XY_plane, name='region')
        def region(sk):
            sk.polyline([
                (0.0 * mm, 0.0 * mm),
                (80.0 * mm, 0.0 * mm),
                (80.0 * mm, 80.0 * mm),
                (0.0 * mm, 80.0 * mm),
            ], name='outer')
            sk.polyline([
                (30.0 * mm, 30.0 * mm),
                (50.0 * mm, 30.0 * mm),
                (50.0 * mm, 50.0 * mm),
                (30.0 * mm, 50.0 * mm),
            ], name='hole')
            return sk

        sk = region()
        stations = fill_stations(part, sk, 0.020)
        pts = {(round(s.point[0] * 1000.0, 9),
                round(s.point[1] * 1000.0, 9)) for s in stations}
        assert (40.0, 40.0) not in pts
        assert (0.0, 0.0) in pts

    def test_names_follow_live_fill_count(self):
        part = _part()
        pad = _cube(part)

        @part.sketch(part.XY_plane, name='region')
        def region(sk):
            sk.polyline([
                (0.0 * mm, 0.0 * mm),
                (40.0 * mm, 0.0 * mm),
                (40.0 * mm, 40.0 * mm),
                (0.0 * mm, 40.0 * mm),
            ], name='box')
            return sk

        sk = region()
        part.pattern_fill(pad, sk, spacing=20 * mm, name='Fill')
        assert part.get_feature('Fill').params['count'] == 9
        assert part.pattern('Fill').count == 9
        poly = sk._polylines['box']
        poly._points_si[:] = [
            (0.0, 0.0), (0.080, 0.0), (0.080, 0.080), (0.0, 0.080),
        ]
        part._mark_face_registry_dirty()
        live = len(fill_stations(part, sk, 0.020))
        assert live == 25
        assert part.pattern('Fill').count == live
        ids = [face.identifier for face in part.named_faces()]
        assert 'Fill.instance_24.Pad.top' in ids
        assert not any(
            ident.startswith('Fill.instance_25.') for ident in ids)


class TestPlacementsAndNames:
    def test_instance_zero_is_identity(self):
        part = _part()
        pad = _cube(part)
        guide = _guide_line(part)
        node = part.pattern_curve(pad, guide, count=4, name='Along')
        placements = driven_pattern_placements(part, node)
        assert placements[0].translation_si == (0.0, 0.0, 0.0)
        assert placements[0].axis is None
        assert len(placements) == 4
        assert placements[1].translation_si[0] == pytest.approx(0.020)

    def test_named_faces_include_instances(self):
        part = _part()
        pad = _cube(part)
        guide = _guide_line(part)
        part.pattern_curve(pad, guide, count=3, name='Along')
        ids = [face.identifier for face in part.named_faces()]
        assert 'Pad.top' in ids
        assert 'Along.instance_1.Pad.top' in ids
        assert 'Along.instance_2.Pad.top' in ids

    def test_pattern_accessor(self):
        part = _part()
        pad = _cube(part)
        guide = _guide_line(part)
        part.pattern_curve(pad, guide, count=3, name='Along')
        pattern = part.pattern('Along')
        assert pattern.count == 3
        assert pattern.instance(1).face('Pad.top').identifier == (
            'Along.instance_1.Pad.top')


class TestSaveLoadAndHashes:
    def test_pickle_roundtrip(self):
        part = _part()
        pad = _cube(part)
        guide = _guide_line(part)
        part.pattern_curve(pad, guide, count=4, name='Along')
        loaded = pickle.loads(pickle.dumps(part))
        node = loaded.get_feature('Along')
        assert node.kind == 'pattern_curve'
        assert node.params['count'] == 4
        assert node.params['curve'] == 'guide'

    def test_to_dict_carries_the_kind(self):
        part = _part()
        pad = _cube(part)
        guide = _guide_line(part)
        part.pattern_curve(pad, guide, count=4, name='Along')
        dumped = part.to_dict()
        kinds = [row['kind'] for row in dumped['features']]
        assert 'pattern_curve' in kinds
        assert 'min_reader' not in dumped

    def test_old_saves_load(self):
        part = _slab()
        dumped = part.to_dict()
        assert all(
            row['kind'] not in (
                'pattern_curve', 'pattern_sketch', 'pattern_fill')
            for row in dumped['features'])
        loaded = pickle.loads(pickle.dumps(part))
        assert loaded.n_features == part.n_features
        assert part_geometry_hash(loaded) == part_geometry_hash(part)

    def test_existing_example_hashes_unchanged(self):
        from kenforma.runner import KenformaRunner

        result = KenformaRunner().run('examples/first_hour.kenforma')
        assert result.part is not None
        assert part_geometry_hash(result.part) == EXAMPLE_HASHES['first_hour']
        result = KenformaRunner().run('examples/filleted_block.kenforma')
        assert result.part is not None
        assert part_geometry_hash(result.part) == (
            EXAMPLE_HASHES['filleted_block'])

    def test_same_authoring_hashes_equal(self):
        def build():
            part = _part()
            pad = _cube(part)
            guide = _guide_line(part)
            part.pattern_curve(pad, guide, count=4, name='Along')
            return part

        assert part_geometry_hash(build()) == part_geometry_hash(build())


class TestLinearSkipLeftToA10:
    def test_part_pattern_linear_has_no_skip_kwarg(self):
        import inspect

        sig = inspect.signature(Part.pattern_linear)
        assert 'skip' not in sig.parameters
