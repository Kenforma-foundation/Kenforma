"""Sketch fillet and sketch chamfer at a corner of two lines.

The plain volume is the profile area times the depth. The viewport
compiler still falls back to a bounding box when a sketch holds an
arc; that path is not this test.
"""

from __future__ import annotations

import copy
import math
import pickle

import pytest

from kenforma.color import ColorRegistry
from kenforma.sketch import Sketch, SketchCornerError, SketchPlane
from kenforma.sketch._corner import (
    extruded_volume_m3,
    profile_area_m2,
    profile_sdf_m,
)
from kenforma.units import UnitSystem, degree, mm


def _sketch():
    return Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem('mm', 'degree'),
        registry=ColorRegistry(),
        name='plate',
    )


def _rectangle(width=40.0, height=20.0):
    sk = _sketch()
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(width * mm, 0.0 * mm, name='B')
    c = sk.point(width * mm, height * mm, name='C')
    d = sk.point(0.0 * mm, height * mm, name='D')
    bottom = sk.line(a, b, name='bottom')
    right = sk.line(b, c, name='right')
    top = sk.line(c, d, name='top')
    left = sk.line(d, a, name='left')
    return sk, bottom, right, top, left


def _area_mm2(sk) -> float:
    return profile_area_m2(sk) / 1e-6


def _loop_names(loop) -> set[str]:
    return {name.strip() for name in loop.label.split(',') if name.strip()}


def _construction_names(sk) -> set[str]:
    from kenforma.sketch import SketchConstruction

    names = set()
    for item in sk.entities:
        if not isinstance(item, SketchConstruction):
            continue
        underlying = item.underlying
        name = getattr(underlying, 'name', None)
        if name:
            names.add(name)
    return names


def _constrained_plate_source(body: str) -> str:
    return f"""
from kenforma.units import UnitSystem, mm
from kenforma.part import Part, Material
from kenforma.color import ColorRegistry

units = UnitSystem('mm', 'degree')
part = Part(
    name='plate',
    units=units,
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane, name='profile')
def profile(sk):
    a = sk.point(0 * mm, 0 * mm, name='A')
    b = sk.point(40 * mm, 0 * mm, name='B')
    c = sk.point(40 * mm, 20 * mm, name='C')
    d = sk.point(0 * mm, 20 * mm, name='D')
    bottom = sk.line(a, b, name='bottom')
    right = sk.line(b, c, name='right')
    top = sk.line(c, d, name='top')
    left = sk.line(d, a, name='left')
    sk.constrain(
        sk.coincident(a, sk.origin),
        sk.horizontal(bottom),
        sk.vertical(right),
        sk.horizontal(top),
        sk.vertical(left),
        sk.length(bottom) == 40 * mm,
        sk.length(left) == 20 * mm,
    )
    {body}
    return sk

profile()
"""


def _assert_pinned_volume(volume, expected, pins, version=None):
    """Match a version pin, or a relative band for an unknown version.

    A version that is not in ``pins`` must not raise. The band is
    the same 1e-6 relative check an unpinned solid used.
    """
    if version is None:
        import OCC
        version = str(getattr(OCC, 'VERSION', '') or 'unknown')
    else:
        version = str(version)
    if version not in pins:
        assert abs(volume - expected) / abs(expected) < 1e-6
        return
    assert abs(volume - pins[version]) / abs(expected) < 1e-12


# Measured on the #2648 profile builder. An unlisted OCC release
# falls through to the relative band in ``_assert_pinned_volume``.
_FOUR_FILLET_MM3 = (700.0 + 25.0 * math.pi) * 10.0
_FULL_ROUND_MM3 = (600.0 + 50.0 * math.pi) * 10.0
_WIDE_SLOT_MM3 = (800.0 + 50.0 * math.pi) * 10.0
_MIXED_CORNER_MM3 = (741.0 + 12.5 * math.pi) * 10.0
_VOLUME_PINS = {
    'four fillets': {'7.9.0': _FOUR_FILLET_MM3, '8.0.1': _FOUR_FILLET_MM3, '8.0.1.2': _FOUR_FILLET_MM3},
    'centreline': {'7.9.0': 8000.0, '8.0.1': 8000.0, '8.0.1.2': 8000.0},
    'full round': {'7.9.0': _FULL_ROUND_MM3, '8.0.1': _FULL_ROUND_MM3, '8.0.1.2': _FULL_ROUND_MM3},
    'consuming chamfer': {'7.9.0': 6000.0, '8.0.1': 6000.0, '8.0.1.2': 6000.0},
    'wide slot': {'7.9.0': _WIDE_SLOT_MM3, '8.0.1': _WIDE_SLOT_MM3, '8.0.1.2': _WIDE_SLOT_MM3},
    'mixed corners': {'7.9.0': _MIXED_CORNER_MM3, '8.0.1': _MIXED_CORNER_MM3, '8.0.1.2': _MIXED_CORNER_MM3},
}


class TestOneFillet:
    def test_centre_tangent_points_and_area(self):
        sk, _bottom, right, top, _left = _rectangle()
        arc = sk.fillet(right, top, 5.0 * mm, name='round')
        assert abs(arc.center.x - 0.035) < 1e-9
        assert abs(arc.center.y - 0.015) < 1e-9
        assert abs(arc.radius - 0.005) < 1e-9
        assert abs(right.end.x - 0.040) < 1e-9
        assert abs(right.end.y - 0.015) < 1e-9
        assert abs(top.start.x - 0.035) < 1e-9
        assert abs(top.start.y - 0.020) < 1e-9
        expected = 800.0 - (25.0 - 25.0 * math.pi / 4.0)
        assert abs(_area_mm2(sk) - expected) < 1e-9

    def test_coincident_and_tangent_are_recorded(self):
        sk, _bottom, right, top, _left = _rectangle()
        sk.fillet(right, top, 5.0 * mm)
        kinds = [expr.kind for expr in sk.constraints]
        assert kinds.count('coincident') == 2
        assert kinds.count('tangent') == 2
        assert kinds.count('perpendicular') == 2
        assert kinds.count('radius') == 1
        assert kinds.count('on_curve') == 2
        sharp = sk.get_entity('C')
        assert any(
            wrapper.underlying is sharp
            for wrapper in sk._constructions.values()
        )
        assert right.end is not sharp
        assert top.start is not sharp
        for expr in sk.constraints:
            if expr.kind == 'coincident':
                assert sharp not in (expr.lhs, expr.rhs)


class TestFourFilletsExtrude:
    def _rounded(self):
        sk, bottom, right, top, left = _rectangle()
        sk.fillet(right, top, 5.0 * mm, name='ne')
        sk.fillet(bottom, right, 5.0 * mm, name='se')
        sk.fillet(left, bottom, 5.0 * mm, name='sw')
        sk.fillet(top, left, 5.0 * mm, name='nw')
        return sk

    def test_area_sdf_and_plain_volume(self):
        sk = self._rounded()
        expected_mm2 = 700.0 + 25.0 * math.pi
        assert abs(_area_mm2(sk) - expected_mm2) < 1e-9
        depth_m = 0.010
        expected_m3 = expected_mm2 * 1e-6 * depth_m
        assert abs(extruded_volume_m3(sk, depth_m) - expected_m3) < 1e-15

        inside = profile_sdf_m(sk, 0.020, 0.010)
        assert inside < 0.0
        outside = profile_sdf_m(sk, 0.040, 0.020)
        assert outside > 0.0
        assert abs(outside - 0.005 * (math.sqrt(2.0) - 1.0)) < 1e-9
        mid_x = 0.035 + 0.0025 * math.sqrt(2.0)
        mid_y = 0.015 + 0.0025 * math.sqrt(2.0)
        assert abs(profile_sdf_m(sk, mid_x, mid_y)) < 1e-9


class TestChamfer:
    def test_equal_distance_endpoints(self):
        sk, _bottom, right, top, _left = _rectangle()
        line = sk.chamfer(right, top, 3.0 * mm, name='flat')
        assert abs(right.end.x - 0.040) < 1e-12
        assert abs(right.end.y - 0.017) < 1e-12
        assert abs(top.start.x - 0.037) < 1e-12
        assert abs(top.start.y - 0.020) < 1e-12
        assert line.start is right.end
        assert line.end is top.start
        expected = 800.0 - 0.5 * 3.0 * 3.0
        assert abs(_area_mm2(sk) - expected) < 1e-9
        kinds = [expr.kind for expr in sk.constraints]
        assert kinds.count('on_curve') == 2
        assert kinds.count('distance') == 2
        sharp = sk.get_entity('C')
        assert right.end is not sharp
        assert top.start is not sharp

    def test_two_distances(self):
        _sk, _bottom, right, top, _left = _rectangle()
        _sk.chamfer(right, top, 3.0 * mm, distance2=4.0 * mm)
        assert abs(right.end.y - 0.017) < 1e-12
        assert abs(top.start.x - 0.036) < 1e-12

    def test_distance_and_angle_endpoints(self):
        _sk, _bottom, right, top, _left = _rectangle()
        _sk.chamfer(right, top, 3.0 * mm, angle=30.0 * degree)
        assert abs(right.end.x - 0.040) < 1e-12
        assert abs(right.end.y - 0.017) < 1e-12
        assert abs(top.start.x - (0.040 - math.sqrt(3.0) * 0.001)) < 1e-12
        assert abs(top.start.y - 0.020) < 1e-12


class TestConsumedWall:
    def test_full_round_slot_end_has_no_zero_line(self):
        sk, bottom, right, top, _left = _rectangle()
        sk.fillet(right, top, 10.0 * mm, name='ne')
        arc = sk.fillet(bottom, right, 10.0 * mm, name='se')
        assert sk._lines.get('right') is None
        assert all(line.length > 1e-9 for line in sk._lines.values())
        # One arc, one centre. The two quarter-circles are not left
        # as a split pair.
        assert list(sk._arcs) == ['ne']
        assert arc is sk.get_entity('ne')
        assert abs(abs(arc.sweep_angle) - math.pi) < 1e-9
        centres = [
            point for point in sk._points.values()
            if abs(point.x - 0.030) < 1e-9 and abs(point.y - 0.010) < 1e-9
        ]
        assert centres == [arc.center]
        ends = (
            (arc.start_point.x, arc.start_point.y),
            (arc.end_point.x, arc.end_point.y),
        )
        for point in (bottom.end, top.start):
            gap = min(
                math.hypot(point.x - x, point.y - y) for x, y in ends
            )
            assert gap < 1e-9
        # The height is the diameter. No radius dimension is added.
        assert all(expr.kind != 'radius' for expr in sk.constraints)
        tangents = {
            expr.lhs for expr in sk.constraints if expr.kind == 'tangent'
        }
        assert bottom in tangents and top in tangents and right in tangents
        # 30 mm straight plus a semicircle of radius 10 mm.
        expected = 600.0 + 50.0 * math.pi
        assert abs(_area_mm2(sk) - expected) < 1e-9

    def test_chamfer_equal_to_the_line_length_has_no_zero_line(self):
        sk, bottom, right, top, _left = _rectangle()
        flat = sk.chamfer(right, top, 20.0 * mm, name='flat')
        assert sk._lines.get('right') is None
        assert all(line.length > 1e-9 for line in sk._lines.values())
        # The chamfer and the remaining wall share one vertex.
        assert flat.start is bottom.end or flat.end is bottom.end
        # The 20 mm side is replaced by the chamfer. Area drops by 200.
        assert abs(_area_mm2(sk) - 600.0) < 1e-9


class TestVirtualSharp:
    def _constrained(self):
        sk, bottom, right, top, left = _rectangle()
        width = sk.length(bottom) == 40.0 * mm
        sk.constrain(
            sk.coincident(sk.get_entity('A'), sk.origin),
            sk.horizontal(bottom),
            sk.vertical(right),
            sk.horizontal(top),
            sk.vertical(left),
            width,
            sk.length(left) == 20.0 * mm,
        )
        return sk, bottom, right, top, left, width

    def _solve(self, sk):
        from kenforma.solver import (
            ConstraintSolver, ConstraintSystemStatus, SolveMethod, SolverConfig,
        )

        result = ConstraintSolver(SolverConfig(
            method=SolveMethod.LBFGS,
            tol=1e-9,
            max_iter=400,
            verbose=False,
            sympy_simplify=True,
            hierarchical=False,
            regularization=0.0,
        )).solve(sk)
        assert result.dof_after == 0
        assert result.converged
        assert result.residual < 1e-9
        assert result.system_status is ConstraintSystemStatus.WELL_CONSTRAINED
        return result

    def test_four_fillets_stay_fully_constrained(self):
        sk, bottom, right, top, left, _width = self._constrained()
        sk.fillet(right, top, 5.0 * mm)
        sk.fillet(bottom, right, 5.0 * mm)
        sk.fillet(left, bottom, 5.0 * mm)
        sk.fillet(top, left, 5.0 * mm)
        self._solve(sk)

    def test_four_chamfers_stay_fully_constrained(self):
        sk, bottom, right, top, left, _width = self._constrained()
        sk.chamfer(right, top, 3.0 * mm)
        sk.chamfer(bottom, right, 3.0 * mm)
        sk.chamfer(left, bottom, 3.0 * mm)
        sk.chamfer(top, left, 3.0 * mm)
        self._solve(sk)
        assert abs(_area_mm2(sk) - 782.0) < 1e-9

    def test_length_stays_sharp_to_sharp_when_the_width_changes(self):
        from kenforma.solver import (
            ConstraintSolver, ConstraintSystemStatus, SolveMethod, SolverConfig,
        )

        sk, bottom, right, top, left, width = self._constrained()
        sk.fillet(right, top, 5.0 * mm)
        sk.fillet(bottom, right, 5.0 * mm)
        sk.fillet(left, bottom, 5.0 * mm)
        sk.fillet(top, left, 5.0 * mm)
        assert width.lhs is bottom
        assert bottom._extent_start is sk.get_entity('A')
        assert bottom._extent_end is sk.get_entity('B')
        width.rhs = 50.0 * mm
        width.value = 50.0 * mm
        # gtol stops a little above the requested tol. With JAX the
        # residual is ~1e-14. Without it, scipy L-BFGS stops near
        # 1.1e-8 and the sharp is within 5e-7 m of the 50 mm corner.
        # 1e-6 m is above that stop and far from the unmoved 40 mm one.
        result = ConstraintSolver(SolverConfig(
            method=SolveMethod.LBFGS,
            tol=1e-14,
            max_iter=400,
            verbose=False,
            sympy_simplify=True,
            hierarchical=False,
            regularization=0.0,
        )).solve(sk)
        assert result.dof_after == 0
        assert result.system_status is ConstraintSystemStatus.WELL_CONSTRAINED
        pos = result.positions
        try:
            import jax  # noqa: F401
            tol = 1e-9
        except ImportError:
            tol = 1e-6
        assert result.residual < tol
        assert abs(pos['A'][0]) < tol
        assert abs(pos['A'][1]) < tol
        assert abs(pos['B'][0] - 0.050) < tol
        assert abs(pos['B'][1]) < tol
        assert abs(pos['D'][0]) < tol
        assert abs(pos['D'][1] - 0.020) < tol
        start = pos[bottom.start.name]
        end = pos[bottom.end.name]
        geometric = math.hypot(end[0] - start[0], end[1] - start[1])
        assert abs(geometric - 0.040) < tol


class TestConstructionLinesStayOutOfTheProfile:
    def test_a_centreline_does_not_join_the_line_chain(self):
        from kenforma.export.sketch_loops import closed_profile_loops

        sk, _bottom, _right, _top, _left = _rectangle()
        diag = sk.line(sk.get_entity('A'), sk.get_entity('C'), name='diag')
        sk.construction(diag)
        loops = closed_profile_loops(sk, feature='Boss')
        assert len(loops) == 1
        # The diagonal is a construction edge. The profile is the
        # four walls, and the builder reads this same loop list.
        assert loops[0].segments
        assert all(segment[0] == 'line' for segment in loops[0].segments)
        assert len(loops[0].segments) == 4
        assert 'diag' not in _loop_names(loops[0])

    def test_fillet_radii_do_not_close_a_line_loop(self):
        from kenforma.export.sketch_loops import closed_profile_loops

        sk, bottom, right, top, left = _rectangle()
        sk.fillet(right, top, 5.0 * mm, name='ne')
        sk.fillet(bottom, right, 5.0 * mm, name='se')
        sk.fillet(left, bottom, 5.0 * mm, name='sw')
        sk.fillet(top, left, 5.0 * mm, name='nw')
        loops = closed_profile_loops(sk, feature='Boss')
        assert len(loops) == 1
        # Four trimmed walls and four arcs. The construction radii
        # are not profile edges: a line count of four is that check.
        lines = [seg for seg in loops[0].segments if seg[0] == 'line']
        arcs = [seg for seg in loops[0].segments if seg[0] == 'arc']
        assert len(lines) == 4
        assert len(arcs) == 4
        names = _loop_names(loops[0])
        assert {'ne', 'se', 'sw', 'nw'} <= names
        assert names.isdisjoint(_construction_names(sk))


class TestFilletFollowsTheWidth:
    def test_resolving_a_new_width_keeps_the_arc_tangent(self):
        pytest.importorskip(
            'jax', reason='L-BFGS needs JAX gradients to hold 1e-9 here',
        )
        from kenforma.solver import ConstraintSolver, SolveMethod, SolverConfig

        sk, bottom, right, top, left = _rectangle()
        width = sk.length(bottom) == 40.0 * mm
        sk.constrain(
            sk.coincident(sk.get_entity('A'), sk.origin),
            sk.horizontal(bottom),
            sk.vertical(right),
            sk.horizontal(top),
            sk.vertical(left),
            width,
            sk.length(left) == 20.0 * mm,
        )
        arc = sk.fillet(right, top, 5.0 * mm, name='round')
        width.rhs = 50.0 * mm
        width.value = 50.0 * mm
        result = ConstraintSolver(SolverConfig(
            method=SolveMethod.LBFGS,
            tol=1e-14,
            max_iter=400,
            verbose=False,
            sympy_simplify=True,
            hierarchical=False,
            regularization=0.0,
        )).solve(sk)
        assert result.residual < 1e-9
        pos = result.positions
        centre = pos[arc.center.name]
        pa = pos[right.end.name]
        pb = pos[top.start.name]
        assert abs(pos['B'][0] - 0.050) < 1e-9
        assert abs(centre[0] - 0.045) < 1e-9
        assert abs(centre[1] - 0.015) < 1e-9
        assert abs(pa[0] - 0.050) < 1e-9
        assert abs(pa[1] - 0.015) < 1e-9
        assert abs(pb[0] - 0.045) < 1e-9
        assert abs(pb[1] - 0.020) < 1e-9
        assert abs(math.hypot(pa[0] - centre[0], pa[1] - centre[1]) - 0.005) < 1e-9
        assert abs(math.hypot(pb[0] - centre[0], pb[1] - centre[1]) - 0.005) < 1e-9
        assert abs(abs(centre[0] - pa[0]) - 0.005) < 1e-9
        assert abs(abs(centre[1] - pb[1]) - 0.005) < 1e-9


class TestRefusals:
    def test_parallel_lines(self):
        sk = _sketch()
        a = sk.point(0 * mm, 0 * mm, name='A')
        b = sk.point(10 * mm, 0 * mm, name='B')
        c = sk.point(0 * mm, 4 * mm, name='C')
        d = sk.point(10 * mm, 4 * mm, name='D')
        low = sk.line(a, b, name='low')
        high = sk.line(c, d, name='high')
        with pytest.raises(SketchCornerError) as caught:
            sk.fillet(low, high, 1 * mm)
        assert str(caught.value) == (
            'Those lines are parallel, so they have no corner to fillet.'
        )
        with pytest.raises(SketchCornerError) as caught:
            sk.chamfer(low, high, 1 * mm)
        assert str(caught.value) == (
            'Those lines are parallel, so they have no corner to chamfer.'
        )

    def test_lines_that_do_not_meet(self):
        sk = _sketch()
        a = sk.point(0 * mm, 0 * mm, name='A')
        b = sk.point(10 * mm, 0 * mm, name='B')
        c = sk.point(0 * mm, 5 * mm, name='C')
        d = sk.point(10 * mm, 6 * mm, name='D')
        low = sk.line(a, b, name='low')
        high = sk.line(c, d, name='high')
        with pytest.raises(SketchCornerError) as caught:
            sk.fillet(low, high, 1 * mm)
        assert str(caught.value) == (
            'Those lines do not meet or share an endpoint, so there is '
            'no corner to fillet.'
        )
        with pytest.raises(SketchCornerError) as caught:
            sk.chamfer(low, high, 1 * mm)
        assert str(caught.value) == (
            'Those lines do not meet or share an endpoint, so there is '
            'no corner to chamfer.'
        )

    def test_radius_too_large_names_the_line_and_the_max(self):
        sk, _bottom, right, top, _left = _rectangle()
        with pytest.raises(SketchCornerError) as caught:
            sk.fillet(right, top, 25 * mm)
        assert str(caught.value) == (
            "Line 'right' cannot take a 25 mm fillet; "
            "the longest fillet on 'right' is 20 mm."
        )
        assert caught.value.code == 'too_large'
        assert caught.value.requested_m == pytest.approx(0.025)
        assert caught.value.max_m == pytest.approx(0.020)

    def test_distance_too_large_names_the_line_and_the_max(self):
        sk = _sketch()
        a = sk.point(0 * mm, 0 * mm, name='A')
        b = sk.point(10 * mm, 0 * mm, name='B')
        c = sk.point(10 * mm, 10 * mm, name='C')
        bottom = sk.line(a, b, name='bottom')
        side = sk.line(b, c, name='side')
        with pytest.raises(SketchCornerError) as caught:
            sk.chamfer(bottom, side, 12 * mm)
        assert str(caught.value) == (
            "Line 'bottom' cannot take a 12 mm chamfer; "
            "the longest chamfer on 'bottom' is 10 mm."
        )
        assert caught.value.code == 'too_large'
        assert caught.value.requested_m == pytest.approx(0.012)
        assert caught.value.max_m == pytest.approx(0.010)

    def test_too_large_keeps_kernel_text_and_carries_metres(self):
        sk, _bottom, right, top, _left = _rectangle()
        with pytest.raises(SketchCornerError) as caught:
            sk.fillet(right, top, 20.0001 * mm)
        assert str(caught.value) == (
            "Line 'right' cannot take a 20.0001 mm fillet; "
            "the longest fillet on 'right' is 20 mm."
        )
        assert caught.value.requested_m == pytest.approx(0.0200001)
        assert caught.value.max_m == pytest.approx(0.020)
        with pytest.raises(SketchCornerError) as caught:
            sk.chamfer(right, top, 25 * mm, angle=45 * degree)
        assert str(caught.value) == (
            "Line 'right' cannot take a 25 mm chamfer; "
            "the longest chamfer on 'right' is 20 mm."
        )
        assert caught.value.code == 'too_large'
        assert caught.value.requested_m == pytest.approx(0.025)
        assert caught.value.max_m == pytest.approx(0.020)
        with pytest.raises(SketchCornerError) as caught:
            sk.chamfer(right, top, 3 * mm, angle=120 * degree)
        assert caught.value.requested_m is None
        assert caught.value.max_m is None

    def test_too_large_round_trips_through_pickle_and_deepcopy(self):
        sk, _bottom, right, top, _left = _rectangle()
        with pytest.raises(SketchCornerError) as caught:
            sk.fillet(right, top, 20.0001 * mm)
        exc = caught.value
        for clone in (pickle.loads(pickle.dumps(exc)), copy.deepcopy(exc)):
            assert type(clone) is SketchCornerError
            assert str(clone) == str(exc)
            assert clone.code == exc.code
            assert clone.requested_m == pytest.approx(exc.requested_m)
            assert clone.max_m == pytest.approx(exc.max_m)
        with pytest.raises(SketchCornerError) as caught:
            sk.chamfer(right, top, 3 * mm, angle=120 * degree)
        miss = caught.value
        for clone in (pickle.loads(pickle.dumps(miss)), copy.deepcopy(miss)):
            assert clone.code == 'misses'
            assert clone.requested_m is None
            assert clone.max_m is None

    def test_a_non_line_says_arcs_are_phase_2(self):
        sk, _bottom, right, _top, _left = _rectangle()
        centre = sk.point(5 * mm, 5 * mm, name='O')
        arc = sk.arc(centre, 2 * mm, name='bow')
        with pytest.raises(SketchCornerError) as caught:
            sk.fillet(right, arc, 1 * mm)
        assert str(caught.value) == (
            'Sketch fillet takes two lines, not a SketchArc. Arcs are phase 2.'
        )
        with pytest.raises(SketchCornerError) as caught:
            sk.chamfer(arc, right, 1 * mm)
        assert str(caught.value) == (
            'Sketch chamfer takes two lines, not a SketchArc. Arcs are phase 2.'
        )
        with pytest.raises(SketchCornerError) as caught:
            sk.fillet(centre, right, 1 * mm)
        assert str(caught.value) == (
            'Sketch fillet takes two lines, not a SketchPoint. Arcs are phase 2.'
        )

    def test_non_positive_and_non_finite_size(self):
        sk, _bottom, right, top, _left = _rectangle()
        for bad in (0 * mm, -1 * mm, float('nan') * mm, float('inf') * mm):
            with pytest.raises(SketchCornerError) as caught:
                sk.fillet(right, top, bad)
            assert str(caught.value) == (
                'Fillet radius must be a positive finite length.'
            )
            with pytest.raises(SketchCornerError) as caught:
                sk.chamfer(right, top, bad)
            assert str(caught.value) == (
                'Chamfer distance must be a positive finite length.'
            )

    def test_a_bool_is_not_a_length(self):
        sk, _bottom, right, top, _left = _rectangle()
        for bad in (True, False):
            with pytest.raises(SketchCornerError) as caught:
                sk.fillet(right, top, bad)
            assert str(caught.value) == (
                'Fillet radius must be a length, not a bool.'
            )
            with pytest.raises(SketchCornerError) as caught:
                sk.chamfer(right, top, bad)
            assert str(caught.value) == (
                'Chamfer distance must be a length, not a bool.'
            )

    def test_a_bare_float_and_a_non_length_are_refused(self):
        sk, _bottom, right, top, _left = _rectangle()
        with pytest.raises(SketchCornerError) as caught:
            sk.fillet(right, top, 5.0)
        assert str(caught.value) == (
            'Fillet radius requires a length Quantity (for example 5 * mm).'
        )
        with pytest.raises(SketchCornerError) as caught:
            sk.fillet(right, top, 5.0 * degree)
        assert str(caught.value) == (
            'Fillet radius requires a length Quantity (for example 5 * mm).'
        )

    def test_a_line_from_another_sketch(self):
        sk, _bottom, right, _top, _left = _rectangle()
        other, bottom, _side, _far, _up = _rectangle()
        with pytest.raises(SketchCornerError) as caught:
            sk.fillet(right, bottom, 1 * mm)
        assert str(caught.value) == 'That line is not in this sketch.'
        assert other is not sk

    def test_distance_and_angle_together(self):
        sk, _bottom, right, top, _left = _rectangle()
        with pytest.raises(SketchCornerError) as caught:
            sk.chamfer(right, top, 3 * mm, distance2=4 * mm, angle=30 * degree)
        assert str(caught.value) == (
            'Sketch chamfer takes a second distance or an angle, not both.'
        )

    def test_a_bool_angle_and_a_non_positive_angle(self):
        sk, _bottom, right, top, _left = _rectangle()
        with pytest.raises(SketchCornerError) as caught:
            sk.chamfer(right, top, 3 * mm, angle=True)
        assert str(caught.value) == (
            'Chamfer angle must be an angle, not a bool.'
        )
        with pytest.raises(SketchCornerError) as caught:
            sk.chamfer(right, top, 3 * mm, angle=0 * degree)
        assert str(caught.value) == (
            'Chamfer angle must be a positive finite angle.'
        )
        with pytest.raises(SketchCornerError) as caught:
            sk.chamfer(right, top, 3 * mm, angle=30.0)
        assert str(caught.value) == (
            'Chamfer angle requires an angle Quantity (for example 30 * degree).'
        )

    def test_an_angle_that_misses_the_second_line(self):
        sk, _bottom, right, top, _left = _rectangle()
        with pytest.raises(SketchCornerError) as caught:
            sk.chamfer(right, top, 3 * mm, angle=120 * degree)
        assert str(caught.value) == (
            'That chamfer does not meet the second line.'
        )

    def test_unequal_fillets_name_the_blocking_vertical(self):
        sk, _bottom, right, top, _left = _rectangle()
        sk.constrain(sk.vertical(right))
        sk.fillet(right, top, 12.0 * mm, name='ne')
        with pytest.raises(SketchCornerError) as caught:
            sk.fillet(sk.get_entity('bottom'), right, 8.0 * mm, name='se')
        assert str(caught.value) == (
            "Line 'right' cannot be consumed; "
            "vertical on 'right' blocks one arc."
        )
        assert sk._lines.get('right') is right

    def test_taller_on_a_consumed_wall_names_taller(self):
        sk, _bottom, right, top, left = _rectangle()
        sk.constrain(sk.taller(right, left))
        with pytest.raises(SketchCornerError) as caught:
            sk.fillet(right, top, 20.0 * mm)
        assert str(caught.value) == (
            "Line 'right' cannot be consumed; "
            "taller on 'right' blocks one arc."
        )
        assert sk._lines.get('right') is right


class TestConsumedWallStaysFullyConstrained:
    """A trim that eats a whole wall still reaches DOF 0.

    The wall's constraints measure the virtual-sharp pair. Two
    fillets that share a centre are one arc, and that arc has no
    radius dimension: the height is the diameter. A chamfer meets
    the remaining wall at one vertex, and the vertical stays on
    the sharp pair.
    """

    def _solve(self, sk, *, tol=1e-9):
        from kenforma.solver import (
            ConstraintSolver, ConstraintSystemStatus, SolveMethod, SolverConfig,
        )

        result = ConstraintSolver(SolverConfig(
            method=SolveMethod.LBFGS,
            tol=tol,
            max_iter=400,
            verbose=False,
            sympy_simplify=True,
            hierarchical=False,
            regularization=0.0,
        )).solve(sk)
        assert result.dof_after == 0
        assert result.system_status is ConstraintSystemStatus.WELL_CONSTRAINED
        assert result.converged
        text = ' '.join(result.warnings + result.errors).lower()
        assert 'overconstrained' not in text
        # The runner warns from this estimate. A negative count is
        # the overconstraint warning even when the solver is quiet.
        assert sk.degrees_of_freedom() >= 0
        return result

    def test_full_round_is_one_arc_at_dof_zero(self):
        sk, _bottom, right, top, _left, _width = TestVirtualSharp()._constrained()
        sk.fillet(right, top, 10.0 * mm, name='ne')
        arc = sk.fillet(_bottom, right, 10.0 * mm, name='se')
        assert list(sk._arcs) == ['ne']
        assert arc is sk.get_entity('ne')
        assert all(expr.kind != 'radius' for expr in sk.constraints)
        assert sk._lines.get('right') is None
        verticals = [expr for expr in sk.constraints if expr.kind == 'vertical']
        assert any(expr.lhs is right for expr in verticals)
        result = self._solve(sk)
        centre = result.positions[arc.center.name]
        assert abs(centre[0] - 0.030) < 1e-9
        assert abs(centre[1] - 0.010) < 1e-9

    def test_obround_is_two_arcs_at_dof_zero(self):
        sk, bottom, right, top, left, _width = TestVirtualSharp()._constrained()
        sk.fillet(right, top, 10.0 * mm, name='ne')
        sk.fillet(bottom, right, 10.0 * mm, name='se')
        sk.fillet(left, bottom, 10.0 * mm, name='sw')
        sk.fillet(top, left, 10.0 * mm, name='nw')
        assert len(sk._arcs) == 2
        assert all(expr.kind != 'radius' for expr in sk.constraints)
        assert sk._lines.get('right') is None
        assert sk._lines.get('left') is None
        self._solve(sk)
        expected = 400.0 + 100.0 * math.pi
        assert abs(_area_mm2(sk) - expected) < 1e-9

    def test_radius_equal_to_the_wall_stays_fully_constrained(self):
        sk, _bottom, right, top, _left, _width = TestVirtualSharp()._constrained()
        arc = sk.fillet(right, top, 20.0 * mm, name='ne')
        assert sk._lines.get('right') is None
        assert any(expr.kind == 'radius' for expr in sk.constraints)
        assert any(
            expr.kind == 'vertical' and expr.lhs is right
            for expr in sk.constraints
        )
        result = self._solve(sk)
        centre = result.positions[arc.center.name]
        assert abs(centre[0] - 0.020) < 1e-9
        assert abs(centre[1]) < 1e-9

    def test_chamfer_equal_to_the_wall_keeps_vertical_on_the_sharps(self):
        sk, bottom, right, top, _left, _width = TestVirtualSharp()._constrained()
        flat = sk.chamfer(right, top, 20.0 * mm, name='flat')
        assert sk._lines.get('right') is None
        assert flat.start is bottom.end or flat.end is bottom.end
        assert any(
            expr.kind == 'vertical' and expr.lhs is right
            for expr in sk.constraints
        )
        self._solve(sk)
        assert abs(_area_mm2(sk) - 600.0) < 1e-9

    def test_widening_the_slot_moves_the_round_end(self):
        from kenforma.solver import (
            ConstraintSolver, ConstraintSystemStatus, SolveMethod, SolverConfig,
        )

        sk, bottom, right, top, _left, width = TestVirtualSharp()._constrained()
        sk.fillet(right, top, 10.0 * mm, name='ne')
        arc = sk.fillet(bottom, right, 10.0 * mm, name='se')
        width.rhs = 50.0 * mm
        width.value = 50.0 * mm
        # gtol stops a little above the requested tol. With JAX the
        # residual is ~1e-14. Without it, scipy L-BFGS stops near
        # 1e-8. The centre lands about 2e-6 m short of x = 40 mm.
        # 5e-6 m is above that stop and ten millimetres from the
        # unmoved 30 mm centre.
        result = ConstraintSolver(SolverConfig(
            method=SolveMethod.LBFGS,
            tol=1e-14,
            max_iter=400,
            verbose=False,
            sympy_simplify=True,
            hierarchical=False,
            regularization=0.0,
        )).solve(sk)
        assert result.dof_after == 0
        assert result.system_status is ConstraintSystemStatus.WELL_CONSTRAINED
        text = ' '.join(result.warnings + result.errors).lower()
        assert 'overconstrained' not in text
        try:
            import jax  # noqa: F401
            tol = 1e-9
        except ImportError:
            tol = 5e-6
        assert result.residual < tol
        pos = result.positions
        assert abs(pos['B'][0] - 0.050) < tol
        assert abs(pos['C'][0] - 0.050) < tol
        centre = pos[arc.center.name]
        assert abs(centre[0] - 0.040) < tol
        assert abs(centre[1] - 0.010) < tol

    def test_the_runner_reports_no_overconstraint_warning(self):
        from kenforma.runner import KenformaRunner
        from kenforma.solver import ConstraintSystemStatus

        bodies = {
            'full round': (
                "sk.fillet(right, top, 10 * mm, name='ne')\n"
                "    sk.fillet(bottom, right, 10 * mm, name='se')"
            ),
            'obround': (
                "sk.fillet(right, top, 10 * mm, name='ne')\n"
                "    sk.fillet(bottom, right, 10 * mm, name='se')\n"
                "    sk.fillet(left, bottom, 10 * mm, name='sw')\n"
                "    sk.fillet(top, left, 10 * mm, name='nw')"
            ),
            'r20': "sk.fillet(right, top, 20 * mm, name='ne')",
            'd20': "sk.chamfer(right, top, 20 * mm, name='flat')",
        }
        for label, body in bodies.items():
            result = KenformaRunner().run_source(
                _constrained_plate_source(body),
                file_path=f'{label}.kenforma',
            )
            assert result.success, (label, result.errors)
            assert len(result.sketch_results) == 1
            check = result.sketch_results[0]
            assert check.dof == 0, label
            assert check.system_status is ConstraintSystemStatus.WELL_CONSTRAINED
            text = ' '.join(check.warnings + check.errors).lower()
            assert 'overconstrained' not in text, (label, text)
            assert 'underconstrained' not in text, (label, text)


class TestFreePointsSurviveASlotMerge:
    """A slot merge drops the meeting it orphaned, not every free point.

    FREE and FREE2 are placed before the fillets and are not part of
    the corner. A hole centre placed the same way still has freedom
    until it is constrained, and that later distance has residuals.
    """

    def _plate(self):
        sk, bottom, right, top, left, _width = TestVirtualSharp()._constrained()
        sk.point(10.0 * mm, 10.0 * mm, name='FREE')
        sk.point(70.0 * mm, 5.0 * mm, name='FREE2')
        hole = sk.point(15.0 * mm, 8.0 * mm, name='HOLE')
        return sk, bottom, right, top, left, hole

    def _solve(self, sk):
        from kenforma.solver import (
            ConstraintSolver, SolveMethod, SolverConfig,
        )

        return ConstraintSolver(SolverConfig(
            method=SolveMethod.LBFGS,
            tol=1e-9,
            max_iter=400,
            verbose=False,
            sympy_simplify=True,
            hierarchical=False,
            regularization=0.0,
        )).solve(sk)

    def test_free_points_survive_a_full_round(self):
        sk, bottom, right, top, _left, hole = self._plate()
        sk.fillet(right, top, 10.0 * mm, name='ne')
        assert sk.get_entity('FREE') is not None
        assert sk.get_entity('FREE2') is not None
        sk.fillet(bottom, right, 10.0 * mm, name='se')
        assert sk.get_entity('FREE') is not None
        assert sk.get_entity('FREE2') is not None
        assert sk.get_entity('HOLE') is hole
        # Three unused points. The plate itself is fully constrained,
        # so a solve that dropped them would report DOF 0.
        open_result = self._solve(sk)
        assert open_result.dof_after != 0
        sk.constrain(sk.distance(hole, sk.origin) == 10.0 * mm)
        held = self._solve(sk)
        assert not any(
            "Constraint 'distance' produced no residuals" in warning
            for warning in held.warnings
        )

    def test_free_points_survive_an_obround(self):
        sk, bottom, right, top, left, hole = self._plate()
        sk.fillet(right, top, 10.0 * mm, name='ne')
        sk.fillet(bottom, right, 10.0 * mm, name='se')
        sk.fillet(left, bottom, 10.0 * mm, name='sw')
        sk.fillet(top, left, 10.0 * mm, name='nw')
        assert sk.get_entity('FREE') is not None
        assert sk.get_entity('FREE2') is not None
        assert sk.get_entity('HOLE') is hole
        assert sk.get_entity('ne') is not None
        assert sk.get_entity('sw') is not None
        assert sk.get_entity('se') is None
        assert sk.get_entity('nw') is None


class TestCornerProfilesClose:
    def test_fillet_and_chamfer_output_is_not_an_open_chain(self):
        from kenforma.export.sketch_loops import (
            classify_sketch_profile,
            closed_profile_loops,
        )

        sk, bottom, right, top, left = _rectangle()
        sk.fillet(right, top, 5.0 * mm, name='ne')
        sk.chamfer(bottom, right, 3.0 * mm, name='se')
        sk.fillet(left, bottom, 5.0 * mm, name='sw')
        sk.chamfer(top, left, 3.0 * mm, name='nw')
        # Virtual sharps and the trimmed remnants are still in the
        # sketch. The profile is one closed loop, not an open chain.
        assert _construction_names(sk)
        loops = closed_profile_loops(sk, feature='Boss')
        assert len(loops) == 1
        names = _loop_names(loops[0])
        assert {'bottom', 'right', 'top', 'left', 'ne', 'se', 'sw', 'nw'} <= names
        assert names.isdisjoint(_construction_names(sk))
        faces = classify_sketch_profile(sk, feature='Boss')
        assert len(faces) == 1
        assert faces[0].holes == ()

    def test_a_slot_end_is_one_closed_arc(self):
        from kenforma.export.sketch_loops import closed_profile_loops

        sk, bottom, right, top, _left = _rectangle()
        sk.fillet(right, top, 10.0 * mm, name='ne')
        sk.fillet(bottom, right, 10.0 * mm, name='se')
        loops = closed_profile_loops(sk, feature='Boss')
        assert len(loops) == 1
        arcs = [seg for seg in loops[0].segments if seg[0] == 'arc']
        lines = [seg for seg in loops[0].segments if seg[0] == 'line']
        assert len(arcs) == 1
        assert len(lines) == 3
        _kind, cx, cy, radius, _start, sweep = arcs[0]
        assert abs(cx - 0.030) < 1e-9
        assert abs(cy - 0.010) < 1e-9
        assert abs(radius - 0.010) < 1e-9
        assert abs(abs(sweep) - math.pi) < 1e-9
        assert 'ne' in _loop_names(loops[0])
        assert _loop_names(loops[0]).isdisjoint(_construction_names(sk))

    def test_a_consuming_chamfer_closes(self):
        from kenforma.export.sketch_loops import closed_profile_loops

        sk, _bottom, right, top, _left = _rectangle()
        sk.chamfer(right, top, 20.0 * mm, name='flat')
        loops = closed_profile_loops(sk, feature='Boss')
        assert len(loops) == 1
        assert all(segment[0] == 'line' for segment in loops[0].segments)
        assert len(loops[0].segments) == 4
        assert 'flat' in _loop_names(loops[0])
        assert 'right' not in _loop_names(loops[0])


class TestUndoRestoresTheWalls:
    def test_undo_puts_the_four_walls_back(self):
        from kenforma.part import Material, Part

        units = UnitSystem('mm', 'degree')
        part = Part(
            name='slot',
            units=units,
            material=Material.aluminum(),
            registry=ColorRegistry(),
        )

        @part.sketch(part.XY_plane, name='profile')
        def profile(sk):
            a = sk.point(0 * mm, 0 * mm, name='A')
            b = sk.point(40 * mm, 0 * mm, name='B')
            c = sk.point(40 * mm, 20 * mm, name='C')
            d = sk.point(0 * mm, 20 * mm, name='D')
            sk.line(a, b, name='bottom')
            sk.line(b, c, name='right')
            sk.line(c, d, name='top')
            sk.line(d, a, name='left')
            return sk

        profile()
        sketch = part.get_feature('profile').params['sketch']
        with part.undo_group('full round'):
            sketch.fillet(sketch.get_entity('right'), sketch.get_entity('top'),
                          10 * mm, name='ne')
            sketch.fillet(sketch.get_entity('bottom'), sketch.get_entity('right'),
                          10 * mm, name='se')
        assert part.undo() is True
        restored = part.get_feature('profile').params['sketch']
        assert set(restored._lines) == {'bottom', 'right', 'top', 'left'}
        assert list(restored._arcs) == []


class TestVolumePinFallback:
    def test_an_unknown_occ_version_uses_a_relative_tolerance(self):
        _assert_pinned_volume(
            1000.0004,
            1000.0,
            {'7.9.0': 1000.0, '8.0.1': 999.0},
            version='0.0.0',
        )


class TestKenformaRoundTrip:
    def test_fillet_source_reruns_to_the_same_geometry_hash(self):
        from kenforma.runner import KenformaRunner

        source = """
from kenforma.units import UnitSystem, mm
from kenforma.part import Part, Material
from kenforma.color import ColorRegistry

units = UnitSystem('mm', 'degree')
part = Part(
    name='corner_roundtrip',
    units=units,
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane, name='profile')
def profile(sk):
    a = sk.point(0 * mm, 0 * mm, name='A')
    b = sk.point(40 * mm, 0 * mm, name='B')
    c = sk.point(40 * mm, 20 * mm, name='C')
    d = sk.point(0 * mm, 20 * mm, name='D')
    right = sk.line(b, c, name='right')
    top = sk.line(c, d, name='top')
    sk.line(a, b, name='bottom')
    sk.line(d, a, name='left')
    sk.fillet(right, top, 5 * mm, name='round')
    return sk

part.extrude(profile, depth=10 * mm, name='Boss')
"""
        assert 'sk.fillet(' in source
        first = KenformaRunner().run_source(source, file_path='roundtrip.kenforma')
        second = KenformaRunner().run_source(source, file_path='roundtrip.kenforma')
        assert first.success, first.errors
        assert second.success, second.errors
        assert first.part.geometry_hash == second.part.geometry_hash
        assert first.part.geometry_hash


@pytest.mark.occ
class TestOccExtrudeVolume:
    def test_four_fillets_match_the_analytic_volume(self):
        pytest.importorskip('OCC.Core')
        import OCC
        from kenforma.color import ColorRegistry
        from kenforma.part import Material, Part

        units = UnitSystem('mm', 'degree')
        part = Part(
            name='rounded_plate',
            units=units,
            material=Material.aluminum(),
            registry=ColorRegistry(),
        )

        @part.sketch(part.XY_plane, name='profile')
        def profile(sk):
            a = sk.point(0 * mm, 0 * mm, name='A')
            b = sk.point(40 * mm, 0 * mm, name='B')
            c = sk.point(40 * mm, 20 * mm, name='C')
            d = sk.point(0 * mm, 20 * mm, name='D')
            bottom = sk.line(a, b, name='bottom')
            right = sk.line(b, c, name='right')
            top = sk.line(c, d, name='top')
            left = sk.line(d, a, name='left')
            sk.fillet(right, top, 5 * mm, name='ne')
            sk.fillet(bottom, right, 5 * mm, name='se')
            sk.fillet(left, bottom, 5 * mm, name='sw')
            sk.fillet(top, left, 5 * mm, name='nw')
            return sk

        part.extrude(profile, depth=10 * mm, name='Boss')
        volume, faces = _one_solid_volume_mm3(part)
        # Four trimmed walls and four arcs. Tangent joins stay separate
        # faces, so the prism is those eight sides plus two caps.
        assert faces == 8 + 2
        assert volume > 7700.0
        _assert_pinned_volume(
            volume, _FOUR_FILLET_MM3, _VOLUME_PINS['four fillets'],
            version=str(getattr(OCC, 'VERSION', '') or 'unknown'),
        )

    def test_construction_lines_extrude_the_plate(self):
        pytest.importorskip('OCC.Core')
        from kenforma.color import ColorRegistry
        from kenforma.part import Material, Part

        units = UnitSystem('mm', 'degree')
        part = Part(
            name='plate_with_centreline',
            units=units,
            material=Material.aluminum(),
            registry=ColorRegistry(),
        )

        @part.sketch(part.XY_plane, name='profile')
        def profile(sk):
            a = sk.point(0 * mm, 0 * mm, name='A')
            b = sk.point(40 * mm, 0 * mm, name='B')
            c = sk.point(40 * mm, 20 * mm, name='C')
            d = sk.point(0 * mm, 20 * mm, name='D')
            sk.line(a, b, name='bottom')
            sk.line(b, c, name='right')
            sk.line(c, d, name='top')
            sk.line(d, a, name='left')
            sk.construction(sk.line(a, c, name='diag'))
            return sk

        part.extrude(profile, depth=10 * mm, name='Boss')
        volume, faces = _one_solid_volume_mm3(part)
        # The centreline is not an edge. Four walls plus two caps.
        assert faces == 4 + 2
        _assert_pinned_volume(
            volume, 8000.0, _VOLUME_PINS['centreline'],
        )

    def test_full_round_end_matches_the_analytic_volume(self):
        pytest.importorskip('OCC.Core')
        from kenforma.color import ColorRegistry
        from kenforma.part import Material, Part

        units = UnitSystem('mm', 'degree')
        part = Part(
            name='slot_end',
            units=units,
            material=Material.aluminum(),
            registry=ColorRegistry(),
        )

        @part.sketch(part.XY_plane, name='profile')
        def profile(sk):
            a = sk.point(0 * mm, 0 * mm, name='A')
            b = sk.point(40 * mm, 0 * mm, name='B')
            c = sk.point(40 * mm, 20 * mm, name='C')
            d = sk.point(0 * mm, 20 * mm, name='D')
            bottom = sk.line(a, b, name='bottom')
            right = sk.line(b, c, name='right')
            top = sk.line(c, d, name='top')
            sk.line(d, a, name='left')
            sk.fillet(right, top, 10 * mm, name='ne')
            sk.fillet(bottom, right, 10 * mm, name='se')
            return sk

        part.extrude(profile, depth=10 * mm, name='Boss')
        volume, faces = _one_solid_volume_mm3(part)
        # One semicircle and three lines. The tangent ends do not
        # fuse, so the prism is four sides plus two caps.
        assert faces == 4 + 2
        _assert_pinned_volume(
            volume, _FULL_ROUND_MM3, _VOLUME_PINS['full round'],
        )

    def test_chamfer_of_the_line_length_matches_the_analytic_volume(self):
        pytest.importorskip('OCC.Core')
        from kenforma.color import ColorRegistry
        from kenforma.part import Material, Part

        units = UnitSystem('mm', 'degree')
        part = Part(
            name='chamfered_end',
            units=units,
            material=Material.aluminum(),
            registry=ColorRegistry(),
        )

        @part.sketch(part.XY_plane, name='profile')
        def profile(sk):
            a = sk.point(0 * mm, 0 * mm, name='A')
            b = sk.point(40 * mm, 0 * mm, name='B')
            c = sk.point(40 * mm, 20 * mm, name='C')
            d = sk.point(0 * mm, 20 * mm, name='D')
            sk.line(a, b, name='bottom')
            right = sk.line(b, c, name='right')
            top = sk.line(c, d, name='top')
            sk.line(d, a, name='left')
            sk.chamfer(right, top, 20 * mm, name='flat')
            return sk

        part.extrude(profile, depth=10 * mm, name='Boss')
        volume, faces = _one_solid_volume_mm3(part)
        # The consumed wall is gone. Four lines plus two caps.
        assert faces == 4 + 2
        _assert_pinned_volume(
            volume, 6000.0, _VOLUME_PINS['consuming chamfer'],
        )

    def test_widened_slot_matches_the_analytic_volume(self):
        pytest.importorskip('OCC.Core')
        from kenforma.color import ColorRegistry
        from kenforma.part import Material, Part

        units = UnitSystem('mm', 'degree')
        part = Part(
            name='wide_slot',
            units=units,
            material=Material.aluminum(),
            registry=ColorRegistry(),
        )

        @part.sketch(part.XY_plane, name='profile')
        def profile(sk):
            a = sk.point(0 * mm, 0 * mm, name='A')
            b = sk.point(50 * mm, 0 * mm, name='B')
            c = sk.point(50 * mm, 20 * mm, name='C')
            d = sk.point(0 * mm, 20 * mm, name='D')
            bottom = sk.line(a, b, name='bottom')
            right = sk.line(b, c, name='right')
            top = sk.line(c, d, name='top')
            sk.line(d, a, name='left')
            sk.fillet(right, top, 10 * mm, name='ne')
            sk.fillet(bottom, right, 10 * mm, name='se')
            return sk

        part.extrude(profile, depth=10 * mm, name='Boss')
        volume, faces = _one_solid_volume_mm3(part)
        # Same four sides as the 40 mm slot. The extra 10 mm of
        # width is volume, not another face.
        assert faces == 4 + 2
        # 40 mm of straight wall plus a 10 mm semicircle, depth 10 mm.
        # The solver moves the round end to this same solid; it does
        # not write positions back, so the solid is authored at 50 mm.
        _assert_pinned_volume(
            volume, _WIDE_SLOT_MM3, _VOLUME_PINS['wide slot'],
        )

    def test_filleted_and_chamfered_rectangle_builds(self):
        pytest.importorskip('OCC.Core')
        from kenforma.color import ColorRegistry
        from kenforma.part import Material, Part

        units = UnitSystem('mm', 'degree')
        part = Part(
            name='mixed_corners',
            units=units,
            material=Material.aluminum(),
            registry=ColorRegistry(),
        )

        @part.sketch(part.XY_plane, name='profile')
        def profile(sk):
            a = sk.point(0 * mm, 0 * mm, name='A')
            b = sk.point(40 * mm, 0 * mm, name='B')
            c = sk.point(40 * mm, 20 * mm, name='C')
            d = sk.point(0 * mm, 20 * mm, name='D')
            bottom = sk.line(a, b, name='bottom')
            right = sk.line(b, c, name='right')
            top = sk.line(c, d, name='top')
            left = sk.line(d, a, name='left')
            sk.fillet(right, top, 5 * mm, name='ne')
            sk.chamfer(bottom, right, 3 * mm, name='se')
            sk.fillet(left, bottom, 5 * mm, name='sw')
            sk.chamfer(top, left, 3 * mm, name='nw')
            return sk

        part.extrude(profile, depth=10 * mm, name='Boss')
        volume, faces = _one_solid_volume_mm3(part)
        # Four walls, two arcs, two chamfer lines, plus two caps.
        assert faces == 8 + 2
        _assert_pinned_volume(
            volume, _MIXED_CORNER_MM3, _VOLUME_PINS['mixed corners'],
        )


def _one_solid_volume_mm3(part) -> tuple[float, int]:
    """Volume in mm³, and the face count, of the one valid solid."""
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer

    from kenforma.export.step import FeatureEvaluator

    _shape, solids = FeatureEvaluator(part).evaluate()
    assert len(solids) == 1
    solid = solids[0]
    assert BRepCheck_Analyzer(solid).IsValid()
    found = 0
    walk = TopExp_Explorer(solid, TopAbs_SOLID)
    while walk.More():
        found += 1
        walk.Next()
    assert found == 1
    faces = 0
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        faces += 1
        walk.Next()
    return FeatureEvaluator._solid_volume(solid), faces
