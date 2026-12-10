"""
tests/test_solver_variable_scaling.py
=====================================
The numeric step used to stop on an absolute gradient tolerance while a
millimetre or inch sketch was still short of the root. Squared lengths,
linear axis rows and angle rows do not share a unit, so ``gtol`` meant
something different in each of them.

These tests put the same well-posed sketches at 1e-3 mm, 1 mm, 1 inch
(25.4 mm) and 1 m. The answer is computed from the constraints in the
test. A relative tolerance is the gate, so a pass at 1 mm does not
excuse a miss at the other three.

The pattern rows are the #2672 seed-move cases written as constraints
on a Sketch, with no transform helper. The point-distance plus an x or
y row is the #2688 S4 case in that same public form (``along`` is not
on this tree). Kernel seat rule 5: convergence is checked at several
unit scales, not only at 1.
"""

from __future__ import annotations

import math

import pytest

from kenforma.sketch import Sketch, SketchPlane
from kenforma.solver import (
    ConstraintSolver,
    ConstraintSystemStatus,
    SolverConfig,
    SolveMethod,
    VariableRegistry,
    entity_dof,
)
from kenforma.solver.scaling import characteristic_length
from kenforma.units import UnitSystem, degree, inch, mm


SCALES_MM = (1e-3, 1.0, 25.4, 1000.0)

# Offset rows: (feature_mm of the 10-unit side, offset_mm). A 10×6
# rectangle drawn away from the origin. Median |value| took L as the
# offset and the solve stalled with converged=True; these rows exist
# so that cannot come back silently.
OFFSET_SCALES_MM = (
    (0.01, 100.0),        # 0.01 mm at 100 mm
    (0.1, 1000.0),        # 0.1 mm at 1 m
    (0.01, 10.0),         # 0.01 mm at 10 mm (KR-A probe)
    (1.0, 1000.0),        # 1 mm at 1 m (KR-A probe)
    (10.0, 100_000.0),    # 10 mm at 100 m
)


def _sketch(unit=mm):
    return Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem(length=unit, angle=degree),
    )


def _solve(sketch, method=None, check_start_dof=True):
    config = SolverConfig() if method is None else SolverConfig(method=method)
    # Rank at the authored point. A start that sits on a tangency or
    # on top of the seed is a singular configuration; the solve still
    # has to leave it at a regular root. Those callers pass False.
    if check_start_dof:
        report = entity_dof(sketch)
        assert report.fully_defined, report.total_dof
    result = ConstraintSolver(config).solve(sketch)
    assert result.converged, result.summary()
    assert result.warnings == []
    assert result.errors == []
    assert result.system_status is ConstraintSystemStatus.WELL_CONSTRAINED
    assert result.fully_defined
    return result


def _rel_tol(feature_m: float) -> float:
    """1e-6 of the feature, with a 1e-12 m floor so a tiny sketch is not loose."""
    return max(1e-12, 1e-6 * feature_m)


def _antipode_tol(radius_m: float) -> float:
    """Position resolution of a squared-length tangency.

    An orbit and a chord of twice the orbit meet at one point and
    share a gradient there. The tangential miss ``δ`` appears as
    ``δ²`` in the residual, and that square falls through float64
    once ``δ`` is about ``1e-7`` of the radius. The copies that are
    not on that station are held to the ordinary relative gate.
    """
    return 5e-7 * radius_m


def _assert_at(result, name, x_m, y_m, tol):
    x, y = result.positions[name]
    err = math.hypot(x - x_m, y - y_m)
    assert err <= tol, f'{name}: {err:.3e} m > {tol:.3e} m'


def _metres(mm_value, scale_mm):
    return mm_value * scale_mm * 1e-3


# ── same sketches, four scales ────────────────────────────────────────────────

class TestVariableScaling:
    """One geometry, four length units, default solver."""

    @pytest.mark.parametrize('scale_mm', SCALES_MM)
    def test_distance_and_horizontal(self, scale_mm):
        sketch = _sketch()
        target = 5.0 * scale_mm
        origin = sketch.point(0 * mm, 0 * mm, name='A')
        # One millimetre of this scale short, and off the axis.
        end = sketch.point(4.0 * scale_mm * mm, 1.0 * scale_mm * mm, name='B')
        line = sketch.line(origin, end, name='AB')
        sketch.constrain(
            sketch.fixed_point(origin),
            sketch.horizontal(line),
            sketch.distance(origin, end) == (target * mm),
        )
        result = _solve(sketch)
        feature = _metres(5.0, scale_mm)
        _assert_at(result, 'B', feature, 0.0, _rel_tol(feature))

    @pytest.mark.parametrize('scale_mm', SCALES_MM)
    def test_distance_and_vertical(self, scale_mm):
        sketch = _sketch()
        target = 5.0 * scale_mm
        origin = sketch.point(0 * mm, 0 * mm, name='A')
        end = sketch.point(1.0 * scale_mm * mm, 4.0 * scale_mm * mm, name='B')
        line = sketch.line(origin, end, name='AB')
        sketch.constrain(
            sketch.fixed_point(origin),
            sketch.vertical(line),
            sketch.distance(origin, end) == (target * mm),
        )
        result = _solve(sketch)
        feature = _metres(5.0, scale_mm)
        _assert_at(result, 'B', 0.0, feature, _rel_tol(feature))

    @pytest.mark.parametrize('scale_mm', SCALES_MM)
    def test_point_on_line_and_distance(self, scale_mm):
        sketch = _sketch()
        origin = sketch.point(0 * mm, 0 * mm, name='A')
        far = sketch.point(10.0 * scale_mm * mm, 0 * mm, name='B')
        # Off the segment, nearer the +x intersection than the −x one.
        point = sketch.point(3.0 * scale_mm * mm, 2.0 * scale_mm * mm, name='P')
        segment = sketch.line(origin, far, name='AB')
        sketch.constrain(
            sketch.fixed_point(origin),
            sketch.fixed_point(far),
            sketch.on_curve(point, segment),
            sketch.distance(origin, point) == (5.0 * scale_mm * mm),
        )
        result = _solve(sketch)
        feature = _metres(5.0, scale_mm)
        _assert_at(result, 'P', feature, 0.0, _rel_tol(feature))

    @pytest.mark.parametrize('scale_mm', SCALES_MM)
    def test_circular_orbit_and_chord(self, scale_mm):
        """One copy, 60° authored, seed turned +10°. The nearer root is 70°."""
        sketch = _sketch()
        radius_mm = 20.0 * scale_mm
        turn = math.radians(10.0)
        authored = math.radians(60.0)
        centre = sketch.point(0 * mm, 0 * mm, name='C')
        seed = sketch.point(
            radius_mm * math.cos(turn) * mm,
            radius_mm * math.sin(turn) * mm,
            name='S',
        )
        copy = sketch.point(
            radius_mm * math.cos(authored) * mm,
            radius_mm * math.sin(authored) * mm,
            name='P',
        )
        chord_mm = 2.0 * radius_mm * math.sin(authored / 2.0)
        sketch.constrain(
            sketch.fixed_point(centre),
            sketch.fixed_point(seed),
            sketch.distance(centre, copy) == (radius_mm * mm),
            sketch.distance(seed, copy) == (chord_mm * mm),
        )
        result = _solve(sketch)
        radius_m = _metres(20.0, scale_mm)
        image = authored + turn
        _assert_at(
            result, 'P',
            radius_m * math.cos(image),
            radius_m * math.sin(image),
            _rel_tol(radius_m),
        )

    @pytest.mark.parametrize('scale_mm', SCALES_MM)
    def test_linear_pattern(self, scale_mm):
        """Seed at (3, 5) of this scale; copies were authored on the x axis."""
        sketch = _sketch()
        origin = sketch.point(0 * mm, 0 * mm, name='O')
        direction_end = sketch.point(10.0 * scale_mm * mm, 0 * mm, name='D')
        seed = sketch.point(3.0 * scale_mm * mm, 5.0 * scale_mm * mm, name='S')
        first = sketch.point(10.0 * scale_mm * mm, 0 * mm, name='C1')
        second = sketch.point(20.0 * scale_mm * mm, 0 * mm, name='C2')
        direction = sketch.line(origin, direction_end, name='DIR')
        sketch.constrain(
            sketch.fixed_point(origin),
            sketch.fixed_point(direction_end),
            sketch.fixed_point(seed),
            sketch.distance(seed, first) == (10.0 * scale_mm * mm),
            sketch.distance(seed, second) == (20.0 * scale_mm * mm),
            sketch.equal_point_line_distance(first, direction, seed, direction),
            sketch.equal_point_line_distance(second, direction, seed, direction),
        )
        result = _solve(sketch)
        feature = _metres(10.0, scale_mm)
        tol = _rel_tol(feature)
        _assert_at(result, 'C1', _metres(13.0, scale_mm), _metres(5.0, scale_mm), tol)
        _assert_at(result, 'C2', _metres(23.0, scale_mm), _metres(5.0, scale_mm), tol)

    @pytest.mark.parametrize('scale_mm', SCALES_MM)
    def test_rectangle(self, scale_mm):
        sketch = _sketch()
        width = 6.0 * scale_mm
        height = 4.0 * scale_mm
        # Corners start off the rectangle the constraints describe.
        corner_a = sketch.point(0 * mm, 0 * mm, name='A')
        corner_b = sketch.point(5.0 * scale_mm * mm, 0.5 * scale_mm * mm, name='B')
        corner_c = sketch.point(5.5 * scale_mm * mm, 3.0 * scale_mm * mm, name='C')
        corner_d = sketch.point(0.4 * scale_mm * mm, 3.5 * scale_mm * mm, name='D')
        bottom = sketch.line(corner_a, corner_b, name='AB')
        right = sketch.line(corner_b, corner_c, name='BC')
        top = sketch.line(corner_c, corner_d, name='CD')
        left = sketch.line(corner_d, corner_a, name='DA')
        sketch.constrain(
            sketch.coincident(corner_a, sketch.origin),
            sketch.horizontal(bottom),
            sketch.horizontal(top),
            sketch.vertical(right),
            sketch.vertical(left),
            sketch.length(bottom) == (width * mm),
            sketch.length(right) == (height * mm),
        )
        result = _solve(sketch)
        feature = _metres(6.0, scale_mm)
        tol = _rel_tol(feature)
        _assert_at(result, 'A', 0.0, 0.0, tol)
        _assert_at(result, 'B', _metres(6.0, scale_mm), 0.0, tol)
        _assert_at(result, 'C', _metres(6.0, scale_mm), _metres(4.0, scale_mm), tol)
        _assert_at(result, 'D', 0.0, _metres(4.0, scale_mm), tol)


# ── #2672 seed moves, constraints written on the sketch ───────────────────────

def _circular_seed_move(count, turn_deg, scale_mm=1.0):
    """Orbit plus chord, the pattern a circular seed move writes.

    Copies are authored at ``k * 2π / count`` and the seed is already
    at ``turn``. The chord is the authored separation from a seed at
    angle 0, so the rigid image is ``authored + turn``.
    """
    sketch = _sketch()
    radius_mm = 20.0 * scale_mm
    turn = math.radians(turn_deg)
    centre = sketch.point(0 * mm, 0 * mm, name='C')
    seed = sketch.point(
        radius_mm * math.cos(turn) * mm,
        radius_mm * math.sin(turn) * mm,
        name='S',
    )
    authored = {}
    copies = []
    for index in range(1, count):
        angle = 2.0 * math.pi * index / count
        authored[index] = angle
        copies.append(sketch.point(
            radius_mm * math.cos(angle) * mm,
            radius_mm * math.sin(angle) * mm,
            name=f'P{index}',
        ))
    constraints = [sketch.fixed_point(centre), sketch.fixed_point(seed)]
    for index, copy in enumerate(copies, start=1):
        chord_mm = 2.0 * radius_mm * abs(math.sin(authored[index] / 2.0))
        constraints.append(sketch.distance(centre, copy) == (radius_mm * mm))
        constraints.append(sketch.distance(seed, copy) == (chord_mm * mm))
    sketch.constrain(*constraints)
    return sketch, authored, radius_mm * 1e-3, turn


class TestSeedMove2672:
    """Comment 5851882359: re-solve after the seed moves, no transform code."""

    @pytest.mark.parametrize('count', (3, 4, 6))
    @pytest.mark.parametrize('scale_mm', SCALES_MM)
    def test_circular_plus_10_degrees(self, count, scale_mm):
        sketch, authored, radius_m, turn = _circular_seed_move(count, 10.0, scale_mm)
        result = _solve(sketch)
        for index, angle in authored.items():
            image = angle + turn
            singular = abs(abs(angle) - math.pi) < 1e-9
            tol = _antipode_tol(radius_m) if singular else min(
                1e-9, _rel_tol(radius_m),
            )
            # At 1e-3 mm the feature itself is 2e-5 m, so 1e-9 m is
            # the tighter ask and stays the gate. The antipode uses
            # the tangency floor instead of 1e-9 m, which is inside
            # the float64 valley of a squared chord.
            if not singular and radius_m < 1e-3:
                tol = _rel_tol(radius_m)
            _assert_at(
                result, f'P{index}',
                radius_m * math.cos(image),
                radius_m * math.sin(image),
                tol,
            )

    def test_linear_seed_at_3_5_mm(self):
        """Copies authored at 10 mm and 20 mm on y = 0; seed moves to (3, 5)."""
        sketch = _sketch()
        origin = sketch.point(0 * mm, 0 * mm, name='O')
        direction_end = sketch.point(10 * mm, 0 * mm, name='D')
        seed = sketch.point(3 * mm, 5 * mm, name='S')
        first = sketch.point(10 * mm, 0 * mm, name='C1')
        second = sketch.point(20 * mm, 0 * mm, name='C2')
        direction = sketch.line(origin, direction_end, name='DIR')
        sketch.constrain(
            sketch.fixed_point(origin),
            sketch.fixed_point(direction_end),
            sketch.fixed_point(seed),
            sketch.distance(seed, first) == (10 * mm),
            sketch.distance(seed, second) == (20 * mm),
            sketch.equal_point_line_distance(first, direction, seed, direction),
            sketch.equal_point_line_distance(second, direction, seed, direction),
        )
        result = _solve(sketch)
        _assert_at(result, 'C1', 0.013, 0.005, 1e-9)
        _assert_at(result, 'C2', 0.023, 0.005, 1e-9)

    def test_linear_along_a_slanted_line(self):
        """Same residuals, direction (0.8, 0.6), copies started near the forward root."""
        sketch = _sketch()
        origin = sketch.point(0 * mm, 0 * mm, name='O')
        direction_end = sketch.point(0.8 * mm, 0.6 * mm, name='D')
        seed = sketch.point(3 * mm, 5 * mm, name='S')
        # Forward images: seed + spacing * unit direction.
        # A 1 mm sideways nudge keeps that root nearer than the backward one.
        normal = (0.6, -0.8)
        first = sketch.point((11.0 + normal[0]) * mm, (11.0 + normal[1]) * mm, name='C1')
        second = sketch.point((19.0 + normal[0]) * mm, (17.0 + normal[1]) * mm, name='C2')
        direction = sketch.line(origin, direction_end, name='DIR')
        sketch.constrain(
            sketch.fixed_point(origin),
            sketch.fixed_point(direction_end),
            sketch.fixed_point(seed),
            sketch.distance(seed, first) == (10 * mm),
            sketch.distance(seed, second) == (20 * mm),
            sketch.equal_point_line_distance(first, direction, seed, direction),
            sketch.equal_point_line_distance(second, direction, seed, direction),
        )
        result = _solve(sketch)
        _assert_at(result, 'C1', 0.011, 0.011, 1e-9)
        _assert_at(result, 'C2', 0.019, 0.017, 1e-9)

    @pytest.mark.parametrize('count', (3, 4, 6))
    def test_circular_plus_90_uses_the_nearer_root(self, count):
        """+90° has two roots. The local step owes the nearer one.

        For a copy whose rigid image is the farther intersection, the
        two circle intersections are ``2 R sin(Δ/2)`` apart. At
        R = 20 mm that gap is 34.6 mm on the copies where the authored
        station sits past the perpendicular. Requiring the rigid image
        there asks the solver to leave the basin it started in.
        """
        sketch, authored, radius_m, turn = _circular_seed_move(count, 90.0, 1.0)
        # A +90° start can place a copy on the seed. That Jacobian is
        # singular before the solve; DOF 0 is the post-solve rank.
        result = _solve(sketch, check_start_dof=False)
        for index, angle in authored.items():
            start = angle
            rigid = angle + turn
            # Reflection of the rigid image across the seed angle.
            other = turn - angle
            start_xy = (radius_m * math.cos(start), radius_m * math.sin(start))
            rigid_xy = (radius_m * math.cos(rigid), radius_m * math.sin(rigid))
            other_xy = (radius_m * math.cos(other), radius_m * math.sin(other))
            gap_rigid = math.hypot(start_xy[0] - rigid_xy[0], start_xy[1] - rigid_xy[1])
            gap_other = math.hypot(start_xy[0] - other_xy[0], start_xy[1] - other_xy[1])
            singular = abs(abs(angle) - math.pi) < 1e-9
            tol = _antipode_tol(radius_m) if singular else 1e-9
            # Equidistant start (the copy began on the seed): both
            # intersections are the same step away, so either is the
            # local root. Otherwise the nearer one is the one owed.
            x, y = result.positions[f'P{index}']
            err_rigid = math.hypot(x - rigid_xy[0], y - rigid_xy[1])
            err_other = math.hypot(x - other_xy[0], y - other_xy[1])
            if abs(gap_rigid - gap_other) <= 1e-9:
                assert min(err_rigid, err_other) <= tol
            else:
                nearer = err_rigid if gap_rigid < gap_other else err_other
                assert nearer <= tol, (
                    f'P{index}: nearer {nearer:.3e} m, '
                    f'rigid {err_rigid:.3e}, other {err_other:.3e}'
                )


# ── #2688 S4: squared point–point plus an x or y row ──────────────────────────

class TestAxisAndDistance2688:
    """Comment 5851472431. ``along`` is not on main; this is the same algebra.

    A fixed point at x = 3 and a vertical through it is ``Bx - 3`` after
    substitution, plus the squared distance from the origin. B starts
    at (1, 1) in the same unit, so the root in the positive half is
    the 3-4-5 point (3, 4).
    """

    @pytest.mark.parametrize('scale_mm', SCALES_MM)
    @pytest.mark.parametrize('method', (SolveMethod.PCG, SolveMethod.LBFGS))
    def test_vertical_through_fixed_x(self, scale_mm, method):
        sketch = _sketch()
        origin = sketch.point(0 * mm, 0 * mm, name='A')
        on_axis = sketch.point(3.0 * scale_mm * mm, 0 * mm, name='X')
        free = sketch.point(1.0 * scale_mm * mm, 1.0 * scale_mm * mm, name='B')
        sketch.constrain(
            sketch.fixed_point(origin),
            sketch.fixed_point(on_axis),
            sketch.vertical(sketch.line(on_axis, free, name='XB')),
            sketch.distance(origin, free) == (5.0 * scale_mm * mm),
        )
        result = _solve(sketch, method=method)
        feature = _metres(5.0, scale_mm)
        _assert_at(
            result, 'B',
            _metres(3.0, scale_mm),
            _metres(4.0, scale_mm),
            min(1e-9, _rel_tol(feature)) if feature >= 1e-3 else _rel_tol(feature),
        )

    def test_inch_vertical_through_fixed_x(self):
        sketch = _sketch(inch)
        origin = sketch.point(0 * inch, 0 * inch, name='A')
        on_axis = sketch.point(3 * inch, 0 * inch, name='X')
        free = sketch.point(1 * inch, 1 * inch, name='B')
        sketch.constrain(
            sketch.fixed_point(origin),
            sketch.fixed_point(on_axis),
            sketch.vertical(sketch.line(on_axis, free, name='XB')),
            sketch.distance(origin, free) == (5 * inch),
        )
        result = _solve(sketch)
        inch_m = 0.0254
        _assert_at(result, 'B', 3 * inch_m, 4 * inch_m, 1e-9)

    def test_horizontal_through_fixed_y(self):
        sketch = _sketch()
        origin = sketch.point(0 * mm, 0 * mm, name='A')
        on_axis = sketch.point(0 * mm, 3 * mm, name='Y')
        free = sketch.point(1 * mm, 1 * mm, name='B')
        sketch.constrain(
            sketch.fixed_point(origin),
            sketch.fixed_point(on_axis),
            sketch.horizontal(sketch.line(on_axis, free, name='YB')),
            sketch.distance(origin, free) == (5 * mm),
        )
        result = _solve(sketch)
        _assert_at(result, 'B', 0.004, 0.003, 1e-9)


# ── B1: feature spread, not distance from the origin ─────────────────────────

def _offset_rectangle(width, height, ox, oy, unit):
    """10×6-unit rectangle at (ox, oy), one corner fixed, seed perturbed.

    The seed is the same relative miss the origin-centered rectangle
    uses, scaled to this width and height. ``relerr`` is the max
    corner miss divided by the 10-unit side (``width``).
    """
    sketch = _sketch(unit)
    # Existing origin-centered 6×4 seed, mapped onto this rectangle.
    corner_a = sketch.point(ox, oy, name='A')
    corner_b = sketch.point(ox + (5.0 / 6.0) * width, oy + (0.5 / 4.0) * height, name='B')
    corner_c = sketch.point(ox + (5.5 / 6.0) * width, oy + (3.0 / 4.0) * height, name='C')
    corner_d = sketch.point(ox + (0.4 / 6.0) * width, oy + (3.5 / 4.0) * height, name='D')
    bottom = sketch.line(corner_a, corner_b, name='AB')
    right = sketch.line(corner_b, corner_c, name='BC')
    top = sketch.line(corner_c, corner_d, name='CD')
    left = sketch.line(corner_d, corner_a, name='DA')
    sketch.constrain(
        sketch.fixed_point(corner_a),
        sketch.horizontal(bottom),
        sketch.horizontal(top),
        sketch.vertical(right),
        sketch.vertical(left),
        sketch.length(bottom) == width,
        sketch.length(right) == height,
    )
    return sketch


def _rectangle_relerr(result, ox_m, oy_m, width_m, height_m):
    expected = {
        'A': (ox_m, oy_m),
        'B': (ox_m + width_m, oy_m),
        'C': (ox_m + width_m, oy_m + height_m),
        'D': (ox_m, oy_m + height_m),
    }
    return max(
        math.hypot(result.positions[name][0] - xy[0],
                   result.positions[name][1] - xy[1])
        for name, xy in expected.items()
    ) / width_m


class TestOffsetCharacteristicLength:
    """KR-A B1: a feature drawn away from the origin still scales."""

    @pytest.mark.parametrize('feature_mm, offset_mm', OFFSET_SCALES_MM)
    def test_offset_rectangle_relerr(self, feature_mm, offset_mm):
        width = feature_mm * mm
        height = (0.6 * feature_mm) * mm
        ox = offset_mm * mm
        oy = offset_mm * mm
        sketch = _offset_rectangle(width, height, ox, oy, mm)
        result = _solve(sketch)
        relerr = _rectangle_relerr(
            result,
            offset_mm * 1e-3,
            offset_mm * 1e-3,
            feature_mm * 1e-3,
            0.6 * feature_mm * 1e-3,
        )
        assert result.converged
        assert relerr <= 1e-9, f'relerr={relerr:.3e}'

    def test_inch_rectangle_at_40_in(self):
        width = 10 * inch
        height = 6 * inch
        ox = 40 * inch
        oy = 40 * inch
        sketch = _offset_rectangle(width, height, ox, oy, inch)
        result = _solve(sketch)
        inch_m = 0.0254
        relerr = _rectangle_relerr(result, 40 * inch_m, 40 * inch_m, 10 * inch_m, 6 * inch_m)
        assert result.converged
        assert relerr <= 1e-9, f'relerr={relerr:.3e}'


class TestCharacteristicLengthDegenerate:
    """Zero spread (one point, or every length equal) has a sane fallback."""

    def test_empty_registry_is_one_metre(self):
        assert characteristic_length(VariableRegistry()) == 1.0

    def test_single_point_at_origin_is_one_metre(self):
        reg = VariableRegistry()
        reg.add_point('P', 0.0, 0.0)
        assert characteristic_length(reg) == 1.0

    def test_single_point_away_from_origin_uses_median_abs(self):
        reg = VariableRegistry()
        reg.add_point('P', 0.1, 0.1, fixed=True)
        assert characteristic_length(reg) == pytest.approx(0.1)

    def test_all_equal_values_use_median_abs(self):
        reg = VariableRegistry()
        reg.add_point('A', 0.05, 0.05)
        reg.add_point('B', 0.05, 0.05)
        assert characteristic_length(reg) == pytest.approx(0.05)

    def test_offset_rectangle_reports_spread_not_offset(self):
        reg = VariableRegistry()
        ox, oy, w, h = 0.1, 0.1, 0.01, 0.006
        # The sketch origin is a (0, 0) datum. Counting it would make
        # L the 0.1 m offset. It must not.
        reg.add_point('origin', 0.0, 0.0, fixed=True)
        reg.add_point('A', ox, oy, fixed=True)
        reg.add_point('B', ox + w, oy)
        reg.add_point('C', ox + w, oy + h)
        reg.add_point('D', ox, oy + h)
        length = characteristic_length(reg)
        assert length == pytest.approx(w)

    def test_three_four_five_seed_does_not_collapse(self):
        """Two equal free coordinates still leave a 3-unit x-span."""
        inch_m = 0.0254
        reg = VariableRegistry()
        reg.add_point('A', 0.0, 0.0, fixed=True)
        reg.add_point('X', 3.0 * inch_m, 0.0, fixed=True)
        reg.add_point('B', 1.0 * inch_m, 1.0 * inch_m)
        length = characteristic_length(reg)
        assert length == pytest.approx(3.0 * inch_m)

    def test_centred_cross_uses_the_axis_span(self):
        """Opposite signs around the origin are a diameter, not a near-zero MAD."""
        reg = VariableRegistry()
        reg.add_point('C', 0.0, 0.0, fixed=True)
        reg.add_point('S', 0.0197, 0.0035, fixed=True)
        reg.add_point('P1', 0.0, 0.02)
        reg.add_point('P2', -0.02, 0.0)
        reg.add_point('P3', 0.0, -0.02)
        length = characteristic_length(reg)
        assert length == pytest.approx(0.04)
