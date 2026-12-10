"""
tests/test_sketch_arc_model.py
==============================
A1 of the arc-end model (#2529): ``SketchArc`` carries start and end
``SketchPoint`` references.

Authored the existing way — centre, radius, start angle, sweep — the
points are derived. Angles then stay in sync as derived values. Old
``.kenforma`` files load unchanged: no extra sketch points, and an
emitter still writes the centre / radius / angle form. Authored ends
(passed on the ``SketchArc`` constructor, not a new ``sk.arc`` spelling)
are the only path that changes that emit shape.

This file does not touch solver variables, ``entity_dof``,
``degrees_of_freedom``, or ``_trim.py``.
"""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from kenforma.color import ColorRegistry
from kenforma.runner import KenformaRunner
from kenforma.sketch import (
    ArcEndOffCircleError,
    ArcStartOnCentreError,
    Point2D,
    Sketch,
    SketchArc,
    SketchPlane,
    SketchPoint,
)
from kenforma.sketch._corner import profile_area_m2
from kenforma.units import UnitSystem, Q_, degree, meter, mm, radian


REPO = Path(__file__).resolve().parent.parent
EXAMPLES = REPO / 'examples'
PIPE_LOOP = EXAMPLES / 'pipe_expansion_loop.kenforma'

# The four elbow calls in pipe_expansion_loop.kenforma, byte-for-byte.
_PIPE_ARC_SOURCE = (
    "    sk.arc(elbow_1_c, radius=R, start_angle=LEFT, sweep_angle=RIGHT,\n"
    "           name='elbow_1')\n"
    "    sk.line(outbound_start, outbound_end, name='outbound_leg')\n"
    "    sk.arc(elbow_2_c, radius=R, start_angle=180.0 * degree, sweep_angle=LEFT,\n"
    "           name='elbow_2')\n"
    "    sk.line(cross_start, cross_end, name='cross_leg')\n"
    "    sk.arc(elbow_3_c, radius=R, start_angle=RIGHT, sweep_angle=LEFT,\n"
    "           name='elbow_3')\n"
    "    sk.line(return_start, return_end, name='return_leg')\n"
    "    sk.arc(elbow_4_c, radius=R, start_angle=180.0 * degree, sweep_angle=RIGHT,\n"
    "           name='elbow_4')\n"
)


def _sketch():
    return Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem(length=mm, angle=degree),
        registry=ColorRegistry(),
    )


def _xy(entity):
    return (entity.x, entity.y)


def _place_xy(point, x, y):
    """Write SI coordinates onto a SketchPoint (authored-end tests)."""
    point._x_si = float(x)
    point._y_si = float(y)


class TestDerivedEndsFromAngles:
    """sk.arc still takes centre / radius / angles; ends appear as points."""

    def test_start_and_end_are_sketchpoints(self):
        sk = _sketch()
        origin = sk.point(0 * mm, 0 * mm, name='O')
        arc = sk.arc(
            origin, 10 * mm, 0 * degree, 90 * degree, name='A1',
        )
        assert isinstance(arc.start, SketchPoint)
        assert isinstance(arc.end, SketchPoint)
        assert arc.start is not arc.end
        assert arc.ends_authored is False

    def test_start_point_stays_point2d(self):
        """trim / offset still read Point2D; the SketchPoint is ``start``."""
        sk = _sketch()
        origin = sk.point(0 * mm, 0 * mm, name='O')
        arc = sk.arc(
            origin, 10 * mm, 0 * degree, 90 * degree, name='A1',
        )
        assert isinstance(arc.start_point, Point2D)
        assert isinstance(arc.end_point, Point2D)
        assert not isinstance(arc.start_point, SketchPoint)
        assert not isinstance(arc.end_point, SketchPoint)

    def test_derived_points_are_not_sketch_entities(self):
        sk = _sketch()
        origin = sk.point(0 * mm, 0 * mm, name='O')
        before = list(sk._points)
        before_entities = list(sk.entities)
        arc = sk.arc(
            origin, 10 * mm, 0 * degree, 90 * degree, name='A1',
        )
        assert list(sk._points) == before
        assert arc.start not in sk._points.values()
        assert arc.end not in sk._points.values()
        assert arc.start not in sk.entities
        assert arc.end not in sk.entities
        assert sk.entities == before_entities + [arc]

    def test_positions_match_centre_radius_angles(self):
        sk = _sketch()
        origin = sk.point(0 * mm, 0 * mm, name='O')
        r = 10 * mm
        arc = sk.arc(origin, r, 0 * degree, 90 * degree, name='A1')
        r_si = 0.010
        assert arc.start.x == pytest.approx(r_si, abs=1e-12)
        assert arc.start.y == pytest.approx(0.0, abs=1e-12)
        assert arc.end.x == pytest.approx(0.0, abs=1e-12)
        assert arc.end.y == pytest.approx(r_si, abs=1e-12)
        assert arc.start_point.x == pytest.approx(arc.start.x)
        assert arc.end_point.y == pytest.approx(arc.end.y)


class TestRoundTrip:
    """Angles → points → angles keep the same geometry."""

    def test_rebuild_from_derived_ends_keeps_angles(self):
        sk = _sketch()
        origin = sk.point(0 * mm, 0 * mm, name='O')
        arc = sk.arc(
            origin, 10 * mm, 30 * degree, 120 * degree, name='A1',
        )
        rebuild = SketchArc(
            origin,
            10 * mm,
            Q_(arc.start_angle, radian),
            Q_(arc.sweep_angle, radian),
            name='A2',
            registry=sk._registry,
            units=sk._units,
            start=arc.start,
            end=arc.end,
        )
        assert rebuild.ends_authored is True
        assert rebuild.start is arc.start
        assert rebuild.end is arc.end
        assert rebuild.start_angle == pytest.approx(arc.start_angle, abs=1e-12)
        assert rebuild.sweep_angle == pytest.approx(arc.sweep_angle, abs=1e-12)

    def test_fresh_points_at_the_ends_recover_the_locus(self):
        sk = _sketch()
        origin = sk.point(0 * mm, 0 * mm, name='O')
        arc = sk.arc(
            origin, 10 * mm, 45 * degree, -90 * degree, name='A1',
        )
        start = sk.point(
            Q_(arc.start.x, meter), Q_(arc.start.y, meter), name='S',
        )
        end = sk.point(
            Q_(arc.end.x, meter), Q_(arc.end.y, meter), name='E',
        )
        # Dummy stored angles — points do not sit on that locus, so
        # sync must recompute. Sweep sign comes from the dummy sweep.
        rebuild = SketchArc(
            origin,
            10 * mm,
            0 * radian,
            Q_(math.copysign(0.1, arc.sweep_angle), radian),
            name='A2',
            registry=sk._registry,
            units=sk._units,
            start=start,
            end=end,
        )
        assert rebuild.sweep_angle == pytest.approx(arc.sweep_angle, abs=1e-12)
        assert math.copysign(1.0, rebuild.sweep_angle) == math.copysign(
            1.0, arc.sweep_angle,
        )
        assert _xy(rebuild.start) == pytest.approx(_xy(arc.start), abs=1e-12)
        assert _xy(rebuild.end) == pytest.approx(_xy(arc.end), abs=1e-12)
        assert rebuild.to_polyline(16) == pytest.approx(arc.to_polyline(16))


class TestClockwiseAndCounterclockwise:
    def test_ccw_quarter(self):
        sk = _sketch()
        origin = sk.point(0 * mm, 0 * mm, name='O')
        arc = sk.arc(origin, 10 * mm, 0 * degree, 90 * degree, name='CCW')
        r = 0.010
        assert arc.sweep_angle > 0.0
        assert _xy(arc.start) == pytest.approx((r, 0.0), abs=1e-12)
        assert _xy(arc.end) == pytest.approx((0.0, r), abs=1e-12)

    def test_cw_quarter(self):
        sk = _sketch()
        origin = sk.point(0 * mm, 0 * mm, name='O')
        arc = sk.arc(origin, 10 * mm, 0 * degree, -90 * degree, name='CW')
        r = 0.010
        assert arc.sweep_angle < 0.0
        assert _xy(arc.start) == pytest.approx((r, 0.0), abs=1e-12)
        assert _xy(arc.end) == pytest.approx((0.0, -r), abs=1e-12)

    def test_moving_the_end_keeps_the_sweep_sign(self):
        sk = _sketch()
        origin = sk.point(0 * mm, 0 * mm, name='O')
        ccw_s = sk.point(10 * mm, 0 * mm, name='CCW_S')
        ccw_e = sk.point(0 * mm, 10 * mm, name='CCW_E')
        cw_s = sk.point(10 * mm, 0 * mm, name='CW_S')
        cw_e = sk.point(0 * mm, -10 * mm, name='CW_E')
        ccw = SketchArc(
            origin, 10 * mm, 0 * degree, 90 * degree,
            name='CCW', registry=sk._registry, units=sk._units,
            start=ccw_s, end=ccw_e,
        )
        cw = SketchArc(
            origin, 10 * mm, 0 * degree, -90 * degree,
            name='CW', registry=sk._registry, units=sk._units,
            start=cw_s, end=cw_e,
        )
        # Slide each end 10° further along its own direction.
        _place_xy(
            ccw.end,
            0.010 * math.cos(math.radians(100)),
            0.010 * math.sin(math.radians(100)),
        )
        _place_xy(
            cw.end,
            0.010 * math.cos(math.radians(-100)),
            0.010 * math.sin(math.radians(-100)),
        )
        assert ccw.sweep_angle == pytest.approx(math.radians(100), abs=1e-12)
        assert cw.sweep_angle == pytest.approx(math.radians(-100), abs=1e-12)


class TestPiWrap:
    """+π and −π share end points; crossing ±π must not flip the sweep."""

    def test_plus_and_minus_pi_share_ends_and_keep_sign(self):
        sk = _sketch()
        origin = sk.point(0 * mm, 0 * mm, name='O')
        plus = sk.arc(origin, 10 * mm, 0 * degree, 180 * degree, name='P')
        minus = sk.arc(origin, 10 * mm, 0 * degree, -180 * degree, name='M')
        r = 0.010
        assert _xy(plus.start) == pytest.approx((r, 0.0), abs=1e-12)
        assert _xy(minus.start) == pytest.approx((r, 0.0), abs=1e-12)
        assert _xy(plus.end) == pytest.approx((-r, 0.0), abs=1e-12)
        assert _xy(minus.end) == pytest.approx((-r, 0.0), abs=1e-12)
        assert plus.sweep_angle == pytest.approx(math.pi, abs=1e-12)
        assert minus.sweep_angle == pytest.approx(-math.pi, abs=1e-12)
        assert plus.start_angle == pytest.approx(0.0, abs=1e-12)
        assert minus.start_angle == pytest.approx(0.0, abs=1e-12)

    def test_authored_pi_and_minus_pi_start_stay_as_written(self):
        """atan2(0, −r) is ±π; the stored start must not flip."""
        sk = _sketch()
        origin = sk.point(0 * mm, 0 * mm, name='O')
        pos = sk.arc(origin, 10 * mm, 180 * degree, 90 * degree, name='POS')
        neg = sk.arc(origin, 10 * mm, -180 * degree, 90 * degree, name='NEG')
        assert pos.start_angle == pytest.approx(math.pi, abs=1e-12)
        assert neg.start_angle == pytest.approx(-math.pi, abs=1e-12)
        assert _xy(pos.start) == pytest.approx(_xy(neg.start), abs=1e-12)

    def test_a_small_sweep_crossing_the_branch_cut(self):
        sk = _sketch()
        origin = sk.point(0 * mm, 0 * mm, name='O')
        arc = sk.arc(
            origin, 10 * mm, 170 * degree, 20 * degree, name='CUT',
        )
        assert arc.start_angle == pytest.approx(math.radians(170), abs=1e-12)
        assert arc.sweep_angle == pytest.approx(math.radians(20), abs=1e-12)
        assert arc.start.y > 0.0
        assert arc.end.y < 0.0
        # Nudge the authored end further across the cut; sweep stays small and CCW.
        start = sk.point(
            Q_(arc.start.x, meter), Q_(arc.start.y, meter), name='CUT_S',
        )
        end = sk.point(
            Q_(arc.end.x, meter), Q_(arc.end.y, meter), name='CUT_E',
        )
        authored = SketchArc(
            origin, 10 * mm,
            Q_(arc.start_angle, radian), Q_(arc.sweep_angle, radian),
            name='CUT_A',
            registry=sk._registry,
            units=sk._units,
            start=start,
            end=end,
        )
        _place_xy(
            authored.end,
            0.010 * math.cos(math.radians(195)),
            0.010 * math.sin(math.radians(195)),
        )
        assert authored.sweep_angle == pytest.approx(math.radians(25), abs=1e-12)
        assert authored.sweep_angle > 0.0


class TestEmittedSource:
    def test_derived_ends_emit_the_angle_form(self):
        sk = _sketch()
        origin = sk.point(0 * mm, 0 * mm, name='O')
        arc = sk.arc(origin, 10 * mm, 0 * degree, 90 * degree, name='A1')
        emitted = arc.emitted_source()
        assert emitted['type'] == 'arc'
        assert emitted['name'] == 'A1'
        assert emitted['center'] == 'O'
        assert emitted['radius_si'] == pytest.approx(arc.radius)
        assert emitted['start_rad'] == pytest.approx(0.0, abs=1e-12)
        assert emitted['sweep_rad'] == pytest.approx(math.pi / 2, abs=1e-12)
        assert 'start' not in emitted
        assert 'end' not in emitted
        stored = arc.to_dict()
        assert set(stored) == {
            'type', 'name', 'center', 'radius_si', 'start_rad', 'sweep_rad',
        }
        assert stored['start_rad'] == pytest.approx(0.0, abs=1e-12)
        assert stored['sweep_rad'] == pytest.approx(math.pi / 2, abs=1e-12)

    def test_authored_ends_emit_the_point_names(self):
        sk = _sketch()
        origin = sk.point(0 * mm, 0 * mm, name='O')
        start = sk.point(10 * mm, 0 * mm, name='S')
        end = sk.point(0 * mm, 10 * mm, name='E')
        arc = SketchArc(
            origin, 10 * mm, 0 * degree, 90 * degree,
            name='A1',
            registry=sk._registry,
            units=sk._units,
            start=start,
            end=end,
        )
        emitted = arc.emitted_source()
        assert emitted['start'] == 'S'
        assert emitted['end'] == 'E'
        assert 'start_rad' not in emitted
        assert 'sweep_rad' not in emitted
        assert arc.to_dict()['start'] == 'S'
        assert arc.to_dict()['end'] == 'E'


class TestExistingExampleUnchanged:
    """pipe_expansion_loop is the shipped file that authors sk.arc."""

    def test_the_example_loads_and_keeps_its_arcs(self):
        source = PIPE_LOOP.read_bytes()
        result = KenformaRunner().run(str(PIPE_LOOP))
        assert result.errors == [], result.errors
        assert result.part is not None
        assert PIPE_LOOP.read_bytes() == source

        spine = result.part.get_feature('centerline').params['sketch']
        expected = {
            'elbow_1': (-math.pi / 2, math.pi / 2),
            'elbow_2': (math.pi, -math.pi / 2),
            'elbow_3': (math.pi / 2, -math.pi / 2),
            'elbow_4': (math.pi, math.pi / 2),
        }
        authored_points = {
            'inlet_start', 'inlet_end',
            'outbound_start', 'outbound_end',
            'cross_start', 'cross_end',
            'return_start', 'return_end',
            'outlet_start', 'outlet_end',
            'elbow_1_center', 'elbow_2_center',
            'elbow_3_center', 'elbow_4_center',
        }
        # The origin datum is not a user-point name.
        assert set(spine._points) == authored_points
        assert 'origin' in spine._points
        assert spine.origin in spine._points.values()
        assert 'origin' not in set(spine._points)
        assert len(spine._points) == len(set(spine._points))
        for name, (start, sweep) in expected.items():
            arc = spine._arcs[name]
            assert arc.ends_authored is False
            assert isinstance(arc.start, SketchPoint)
            assert isinstance(arc.end, SketchPoint)
            assert arc.start not in spine._points.values()
            assert arc.start_angle == pytest.approx(start, abs=1e-12)
            assert arc.sweep_angle == pytest.approx(sweep, abs=1e-12)
            r = float(arc.radius)
            cx, cy = arc.center.x, arc.center.y
            assert _xy(arc.start) == pytest.approx(
                (cx + r * math.cos(start), cy + r * math.sin(start)),
                abs=1e-12,
            )
            assert _xy(arc.end) == pytest.approx(
                (cx + r * math.cos(start + sweep),
                 cy + r * math.sin(start + sweep)),
                abs=1e-12,
            )

    def test_emitted_source_of_the_example_is_the_angle_form(self):
        source = PIPE_LOOP.read_text(encoding='utf-8')
        assert _PIPE_ARC_SOURCE in source
        result = KenformaRunner().run(str(PIPE_LOOP))
        assert result.part is not None
        assert PIPE_LOOP.read_text(encoding='utf-8') == source
        spine = result.part.get_feature('centerline').params['sketch']
        expected = (
            ('elbow_1', 'elbow_1_center', -math.pi / 2, math.pi / 2),
            ('elbow_2', 'elbow_2_center', math.pi, -math.pi / 2),
            ('elbow_3', 'elbow_3_center', math.pi / 2, -math.pi / 2),
            ('elbow_4', 'elbow_4_center', math.pi, math.pi / 2),
        )
        for name, center, start, sweep in expected:
            emitted = spine._arcs[name].emitted_source()
            assert 'start' not in emitted
            assert 'end' not in emitted
            assert emitted['name'] == name
            assert emitted['center'] == center
            assert emitted['start_rad'] == pytest.approx(start, abs=1e-12)
            assert emitted['sweep_rad'] == pytest.approx(sweep, abs=1e-12)

    def test_no_example_with_arcs_invents_end_points_in_source(self):
        """Every shipped file that calls sk.arc stays the angle spelling."""
        for path in sorted(EXAMPLES.glob('*.kenforma')):
            text = path.read_text(encoding='utf-8')
            if 'sk.arc(' not in text:
                continue
            before = path.read_bytes()
            result = KenformaRunner().run(str(path))
            assert result.errors == [], (path.name, result.errors)
            assert path.read_bytes() == before
            # sk.arc in shipped files is the angle form (start_angle=),
            # never a start=<point> keyword. 'start=' in 'start_angle='
            # made the old or-check vacuous.
            assert 'start_angle=' in text
            sketches = []
            if result.part is not None:
                for feature in result.part.features:
                    if feature.kind == 'sketch':
                        sketches.append(feature.params.get('sketch'))
            visited_sketches = 0
            visited_arcs = 0
            for sketch in sketches:
                if sketch is None:
                    continue
                visited_sketches += 1
                for arc in sketch._arcs.values():
                    visited_arcs += 1
                    emitted = arc.emitted_source()
                    assert 'start' not in emitted, path.name
                    assert arc.ends_authored is False
                    assert f"{arc.name}.start" not in text
                    assert f"{arc.name}.end" not in text
            assert visited_sketches >= 1, path.name
            assert visited_arcs >= 1, path.name


class TestLiveDerivedEnds:
    """Derived ends follow centre / radius; slot merge keeps the union."""

    def test_two_fillets_merge_to_a_semicircle(self):
        sk = _sketch()
        a = sk.point(0 * mm, 0 * mm, name='A')
        b = sk.point(40 * mm, 0 * mm, name='B')
        c = sk.point(40 * mm, 20 * mm, name='C')
        d = sk.point(0 * mm, 20 * mm, name='D')
        bottom = sk.line(a, b, name='bottom')
        right = sk.line(b, c, name='right')
        top = sk.line(c, d, name='top')
        sk.line(d, a, name='left')
        sk.fillet(right, top, 10 * mm, name='ne')
        arc = sk.fillet(bottom, right, 10 * mm, name='se')
        assert abs(arc.sweep_angle) == pytest.approx(math.pi, abs=1e-12)
        ends = (
            (arc.start.x, arc.start.y),
            (arc.end.x, arc.end.y),
        )
        for point in (bottom.end, top.start):
            gap = min(math.hypot(point.x - x, point.y - y) for x, y in ends)
            assert gap < 1e-9
        expected_m2 = (600.0 + 50.0 * math.pi) * 1e-6
        assert profile_area_m2(sk) == pytest.approx(expected_m2, abs=1e-15)

    def test_moving_center_moves_derived_ends_and_keeps_angles(self):
        sk = _sketch()
        origin = sk.point(0 * mm, 0 * mm, name='O')
        arc = sk.arc(origin, 10 * mm, 30 * degree, 120 * degree, name='A1')
        start_obj = arc.start
        end_obj = arc.end
        start_before = _xy(arc.start)
        end_before = _xy(arc.end)
        start_ang = arc.start_angle
        sweep_ang = arc.sweep_angle
        _place_xy(origin, origin.x + 0.005, origin.y + 0.005)
        assert arc.start is start_obj
        assert arc.end is end_obj
        assert arc.start_angle == pytest.approx(start_ang, abs=1e-12)
        assert arc.sweep_angle == pytest.approx(sweep_ang, abs=1e-12)
        assert _xy(arc.start) == pytest.approx(
            (start_before[0] + 0.005, start_before[1] + 0.005), abs=1e-12,
        )
        assert _xy(arc.end) == pytest.approx(
            (end_before[0] + 0.005, end_before[1] + 0.005), abs=1e-12,
        )

    def test_changing_radius_scales_derived_ends_and_keeps_angles(self):
        sk = _sketch()
        origin = sk.point(0 * mm, 0 * mm, name='O')
        arc = sk.arc(origin, 10 * mm, 0 * degree, 90 * degree, name='A1')
        start_obj = arc.start
        end_obj = arc.end
        start_ang = arc.start_angle
        sweep_ang = arc.sweep_angle
        arc._radius_si = 0.020
        assert arc.start is start_obj
        assert arc.end is end_obj
        assert arc.start_angle == pytest.approx(start_ang, abs=1e-12)
        assert arc.sweep_angle == pytest.approx(sweep_ang, abs=1e-12)
        assert _xy(arc.start) == pytest.approx((0.020, 0.0), abs=1e-12)
        assert _xy(arc.end) == pytest.approx((0.0, 0.020), abs=1e-12)


class TestFullCircleWrap:
    """N2: coincident ends pick 2π, −2π, or 0 from the stored sweep."""

    def _coincident_rebuild(self, sk, name, stored_sweep_rad):
        origin = sk.point(0 * mm, 0 * mm, name=f'{name}_O')
        start = sk.point(10 * mm, 0 * mm, name=f'{name}_S')
        end = sk.point(10 * mm, 0 * mm, name=f'{name}_E')
        # Dummy start (90°) so the ends are off that locus and sync runs.
        return SketchArc(
            origin, 10 * mm,
            90 * degree, Q_(stored_sweep_rad, radian),
            name=name,
            registry=sk._registry,
            units=sk._units,
            start=start,
            end=end,
        )

    def test_full_circle_keeps_two_pi(self):
        sk = _sketch()
        arc = self._coincident_rebuild(sk, 'CCW', 2.0 * math.pi)
        assert arc.sweep_angle == pytest.approx(2.0 * math.pi, abs=1e-12)
        assert arc.start_angle == pytest.approx(0.0, abs=1e-12)

    def test_full_circle_keeps_minus_two_pi(self):
        sk = _sketch()
        arc = self._coincident_rebuild(sk, 'CW', -2.0 * math.pi)
        assert arc.sweep_angle == pytest.approx(-2.0 * math.pi, abs=1e-12)
        assert arc.start_angle == pytest.approx(0.0, abs=1e-12)

    def test_zero_sweep_stays_zero(self):
        sk = _sketch()
        arc = self._coincident_rebuild(sk, 'Z', 0.0)
        assert arc.sweep_angle == pytest.approx(0.0, abs=1e-12)
        assert arc.start_angle == pytest.approx(0.0, abs=1e-12)


class TestZeroSweepIsCcw:
    """N4: a stored zero sweep is the CCW side of the wrap."""

    def test_zero_stored_sweep_is_ccw(self):
        sk = _sketch()
        origin = sk.point(0 * mm, 0 * mm, name='O')
        start = sk.point(10 * mm, 0 * mm, name='S')
        end = sk.point(10 * mm, 0 * mm, name='E')
        arc = SketchArc(
            origin, 10 * mm, 0 * degree, 0 * degree,
            name='Z',
            registry=sk._registry,
            units=sk._units,
            start=start,
            end=end,
        )
        assert arc.sweep_angle == pytest.approx(0.0, abs=1e-12)
        _place_xy(
            end,
            0.010 * math.cos(math.radians(10)),
            0.010 * math.sin(math.radians(10)),
        )
        assert arc.sweep_angle == pytest.approx(math.radians(10), abs=1e-12)
        assert arc.sweep_angle > 0.0
        # Restore coincidence, then a CW nudge: zero is CCW, so wrap to ~2π.
        _place_xy(end, 0.010, 0.0)
        arc._set_angles(0.0, 0.0)
        _place_xy(
            end,
            0.010 * math.cos(math.radians(-10)),
            0.010 * math.sin(math.radians(-10)),
        )
        assert arc.sweep_angle == pytest.approx(
            2.0 * math.pi - math.radians(10), abs=1e-12,
        )
        assert arc.sweep_angle > 0.0


class TestAuthoredEndsOffCircle:
    """Off-circle authored ends are refused at authoring time."""

    def test_arc_start_on_centre_is_off_circle_subclass(self):
        assert issubclass(ArcStartOnCentreError, ArcEndOffCircleError)

    def test_authored_start_off_circle_raises(self):
        sk = _sketch()
        origin = sk.point(0 * mm, 0 * mm, name='O')
        start = sk.point(20 * mm, 0 * mm, name='S')
        end = sk.point(0 * mm, 10 * mm, name='E')
        with pytest.raises(ArcEndOffCircleError, match='OFF_S'):
            SketchArc(
                origin, 10 * mm, 0 * degree, 90 * degree,
                name='OFF_S',
                registry=sk._registry,
                units=sk._units,
                start=start,
                end=end,
            )

    def test_authored_end_off_circle_raises(self):
        sk = _sketch()
        origin = sk.point(0 * mm, 0 * mm, name='O')
        start = sk.point(10 * mm, 0 * mm, name='S')
        end = sk.point(0 * mm, 20 * mm, name='E')
        with pytest.raises(ArcEndOffCircleError, match='OFF_E'):
            SketchArc(
                origin, 10 * mm, 0 * degree, 90 * degree,
                name='OFF_E',
                registry=sk._registry,
                units=sk._units,
                start=start,
                end=end,
            )

    def test_authored_end_on_centre_raises(self):
        sk = _sketch()
        origin = sk.point(0 * mm, 0 * mm, name='O')
        start = sk.point(10 * mm, 0 * mm, name='S')
        with pytest.raises(ArcEndOffCircleError, match='CTR_E'):
            SketchArc(
                origin, 10 * mm, 0 * degree, 90 * degree,
                name='CTR_E',
                registry=sk._registry,
                units=sk._units,
                start=start,
                end=origin,
            )

    def test_authored_start_on_centre_raises(self):
        sk = _sketch()
        origin = sk.point(0 * mm, 0 * mm, name='O')
        end = sk.point(10 * mm, 0 * mm, name='E')
        with pytest.raises(ArcStartOnCentreError, match='centre'):
            SketchArc(
                origin, 10 * mm, 0 * degree, 90 * degree,
                name='BAD',
                registry=sk._registry,
                units=sk._units,
                start=origin,
                end=end,
            )

    def test_authored_end_within_tolerance_is_accepted(self):
        sk = _sketch()
        origin = sk.point(0 * mm, 0 * mm, name='O')
        r = 0.010
        start = sk.point(Q_(r * (1.0 + 5e-7), meter), 0 * mm, name='S')
        end = sk.point(0 * mm, 10 * mm, name='E')
        arc = SketchArc(
            origin, 10 * mm, 0 * degree, 90 * degree,
            name='TOL',
            registry=sk._registry,
            units=sk._units,
            start=start,
            end=end,
        )
        assert arc.start_angle == pytest.approx(0.0, abs=1e-9)
        assert arc.sweep_angle == pytest.approx(math.pi / 2, abs=1e-9)

    def test_reading_and_solving_an_existing_arc_never_raises(self):
        from kenforma.geometry.hashing import _sketch_entities
        from kenforma.solver import ConstraintSolver

        sk = _sketch()
        origin = sk.point(0 * mm, 0 * mm, name='O')
        derived = sk.arc(origin, 10 * mm, 0 * degree, 90 * degree, name='A1')
        start = sk.point(10 * mm, 0 * mm, name='S')
        end = sk.point(0 * mm, 10 * mm, name='E')
        authored = SketchArc(
            origin, 10 * mm, 0 * degree, 90 * degree,
            name='A2',
            registry=sk._registry,
            units=sk._units,
            start=start,
            end=end,
        )
        for arc in (derived, authored):
            assert arc.start is not None
            assert arc.end is not None
            assert arc.start_angle == pytest.approx(0.0, abs=1e-12)
            assert arc.sweep_angle == pytest.approx(math.pi / 2, abs=1e-12)
            assert arc.start_point.x == pytest.approx(0.010, abs=1e-12)
            assert arc.end_point.y == pytest.approx(0.010, abs=1e-12)
            assert arc.to_dict()['name'] == arc.name
            assert arc.emitted_source()['name'] == arc.name
            assert arc.name in repr(arc)
        _place_xy(end, 0.020, 0.0)
        assert authored.start_angle == pytest.approx(0.0, abs=1e-12)
        assert authored.to_dict()['name'] == 'A2'
        assert authored.emitted_source()['name'] == 'A2'
        assert 'A2' in repr(authored)
        _sketch_entities(sk, where='read')
        ConstraintSolver().solve(sk)


class TestAuthoredArcHash:
    """An end move hashes as the arc rebuilt at the new angles."""

    def test_authored_arc_after_end_move_hashes_equal_to_rebuild(self):
        from kenforma.geometry.hashing import _sketch_entities

        sk = _sketch()
        origin = sk.point(0 * mm, 0 * mm, name='O')
        start = sk.point(10 * mm, 0 * mm, name='S')
        end = sk.point(0 * mm, 10 * mm, name='E')
        arc = SketchArc(
            origin, 10 * mm, 0 * degree, 90 * degree,
            name='A1',
            registry=sk._registry,
            units=sk._units,
            start=start,
            end=end,
        )
        sk._arcs[arc.name] = arc
        _place_xy(
            end,
            0.010 * math.cos(math.radians(120)),
            0.010 * math.sin(math.radians(120)),
        )
        moved = [row for row in _sketch_entities(sk, where='moved')
                 if row.startswith('arc|')]
        rebuilt_sk = _sketch()
        rebuilt_o = rebuilt_sk.point(0 * mm, 0 * mm, name='O')
        rebuilt_sk.arc(
            rebuilt_o, 10 * mm,
            Q_(arc.start_angle, radian), Q_(arc.sweep_angle, radian),
            name='A1',
        )
        rebuilt = [row for row in _sketch_entities(rebuilt_sk, where='rebuilt')
                   if row.startswith('arc|')]
        assert moved == rebuilt


class TestReprDoesNotMutate:
    """N5: __repr__ reads stored sweep; it does not sync authored ends."""

    def test_repr_does_not_sync_stale_authored_ends(self):
        sk = _sketch()
        origin = sk.point(0 * mm, 0 * mm, name='O')
        start = sk.point(10 * mm, 0 * mm, name='S')
        end = sk.point(0 * mm, 10 * mm, name='E')
        arc = SketchArc(
            origin, 10 * mm, 0 * degree, 90 * degree,
            name='A1',
            registry=sk._registry,
            units=sk._units,
            start=start,
            end=end,
        )
        assert arc.sweep_angle == pytest.approx(math.pi / 2, abs=1e-12)
        _place_xy(
            end,
            0.010 * math.cos(math.radians(120)),
            0.010 * math.sin(math.radians(120)),
        )
        stored_start = arc._start_rad
        stored_sweep = arc._sweep_rad
        text = repr(arc)
        assert arc._start_rad == stored_start
        assert arc._sweep_rad == stored_sweep
        assert '90.0°' in text
        assert arc.sweep_angle == pytest.approx(math.radians(120), abs=1e-12)
