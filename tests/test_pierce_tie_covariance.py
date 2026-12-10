"""
tests/test_pierce_tie_covariance.py
===================================
Shipped Pierce equal-distance tie-break and plane covariance.

When a curve meets the sketch plane twice, the pierce nearest the
point's current UV is used. Ties break toward the smaller curve
parameter (``kenforma.geometry.model_curve._pick_nearest``). This file
pins that secondary key and shows nearest-hit selection is
coordinate-frame covariant on the existing principal sketch planes.

It does **not** re-launch the existing nearest-seed cases in
``tests/test_sketch_pierce.py`` (those seed at +8 mm / −8 mm, so each
has an unambiguous nearer crossing). Expected crossings are derived
analytically in SI metres; ``pierce_hits`` / ``pierce_target_uv`` are
the functions under test, never the oracle.

No OCC. Production files are not edited.
"""

from __future__ import annotations

import math

import pytest

from kenforma.color import ColorRegistry
from kenforma.geometry.model_curve import (
    ModelCurve,
    _pick_nearest,
    pierce_hits,
    pierce_target_uv,
)
from kenforma.geometry.sketch_frame import (
    SUPPORTED_SKETCH_PLANES,
    sketch_plane_frame,
)
from kenforma.sketch import Sketch, SketchPlane
from kenforma.solver import (
    ConstraintBuilder,
    ConstraintSolver,
    ConstraintSystemStatus,
    diagnose_sketch,
    entity_dof,
)
from kenforma.units import UnitSystem, meter, mm


WELL = ConstraintSystemStatus.WELL_CONSTRAINED

# Documented principal-plane axes (sketch-x, sketch-y, normal) in world.
# Same table as kenforma.geometry.sketch_frame; copied here so expected
# UV is a geometric transform of ±R along sketch-x, not a call into
# pierce_hits / pierce_target_uv.
_PRINCIPAL = {
    'XY': ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
    'XZ': ((1.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, 1.0, 0.0)),
    'YZ': ((0.0, 1.0, 0.0), (0.0, 0.0, 1.0), (1.0, 0.0, 0.0)),
}

# Two modest SI radii (10 mm, 25 mm). Not a near-tie pair of seeds.
_SCALES_M = (0.010, 0.025)

# Closed-circle parameter of the Kenforma ModelCurve representation:
# P(θ) = C + R (cosθ U + sinθ V), U = unit(axis × helper),
# V = unit(axis × U), helper = +X unless |axis·X| > 0.9 then +Y.
# θ is wrapped to [0, 2π). This is the curve's own parameter, not an
# intersection routine.
_AXIS_HELPER_ALIGN = 0.9


@pytest.fixture
def solver():
    return ConstraintSolver()


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _unit(vec):
    length = math.sqrt(_dot(vec, vec))
    assert length > 0.0
    return (vec[0] / length, vec[1] / length, vec[2] / length)


def _wrap_0_2pi(theta):
    two_pi = 2.0 * math.pi
    while theta < 0.0:
        theta += two_pi
    while theta >= two_pi:
        theta -= two_pi
    return theta


def _kenforma_circle_axes(axis):
    axis = _unit(axis)
    helper = (1.0, 0.0, 0.0)
    if abs(_dot(axis, helper)) > _AXIS_HELPER_ALIGN:
        helper = (0.0, 1.0, 0.0)
    u_axis = _unit(_cross(axis, helper))
    v_axis = _unit(_cross(axis, u_axis))
    return u_axis, v_axis


def _kenforma_circle_theta(point, center, axis):
    u_axis, v_axis = _kenforma_circle_axes(axis)
    rel = (
        point[0] - center[0],
        point[1] - center[1],
        point[2] - center[2],
    )
    return _wrap_0_2pi(math.atan2(_dot(rel, v_axis), _dot(rel, u_axis)))


def _frame(plane_name):
    """Production frame, checked against the documented principal axes."""
    ax_x, ax_y, normal = _PRINCIPAL[plane_name]
    frame = sketch_plane_frame(plane_name)
    assert frame is not None
    assert frame.ax_x == ax_x
    assert frame.ax_y == ax_y
    assert frame.normal == normal
    assert frame.origin == (0.0, 0.0, 0.0)
    return frame


def _symmetric_circle(plane_name, radius_m, ident='tie-circle'):
    """Circle through ±R along sketch-x; axis is sketch-y.

    Centered at the origin, the circle lives in span(sketch-x, normal),
    so it meets the sketch plane at exactly two points: ±radius along
    sketch-x. Sketch UV of those points is (±R, 0) on every principal
    plane.
    """
    _ax_x, ax_y, _n = _PRINCIPAL[plane_name]
    return ModelCurve(
        kind='circle', identifier=ident,
        center=(0.0, 0.0, 0.0),
        axis=ax_y,
        radius=radius_m,
        closed=True,
    )


def _analytic_crossings(plane_name, radius_m):
    """``(u, v, t)`` of the two plane crossings, t = Kenforma circle θ.

    Geometric fact, not a call into pierce_hits: the circle is the set
    of world points at distance R from the origin in span(ax_x, normal),
    so the sketch plane (coordinate along normal = 0) meets it at
    ±R · ax_x. UV is therefore (±R, 0).
    """
    ax_x, ax_y, _n = _PRINCIPAL[plane_name]
    center = (0.0, 0.0, 0.0)
    plus_xyz = (radius_m * ax_x[0], radius_m * ax_x[1], radius_m * ax_x[2])
    minus_xyz = (-plus_xyz[0], -plus_xyz[1], -plus_xyz[2])
    plus = (radius_m, 0.0, _kenforma_circle_theta(plus_xyz, center, ax_y))
    minus = (-radius_m, 0.0, _kenforma_circle_theta(minus_xyz, center, ax_y))
    assert plus[2] != minus[2]
    return plus, minus


def _smaller_parameter(plus, minus):
    """Documented tie rule: smaller curve parameter wins."""
    return plus if plus[2] < minus[2] else minus


def _uv_distance2(hit, near):
    return (hit[0] - near[0]) ** 2 + (hit[1] - near[1]) ** 2


def _sketch(plane_name='XY'):
    return Sketch(
        plane=SketchPlane[plane_name],
        units=UnitSystem('mm', 'degree'),
        registry=ColorRegistry(),
    )


def _build_rows(sketch, expr):
    var_reg = ConstraintSolver()._build_variable_registry(sketch)
    return ConstraintBuilder(var_reg, sketch).build(expr)


def test_supported_planes_are_the_three_principal_frames():
    assert set(SUPPORTED_SKETCH_PLANES) == set(_PRINCIPAL)
    assert set(SUPPORTED_SKETCH_PLANES) == {'XY', 'XZ', 'YZ'}


# ── 1. Nearest-hit selector: equal-distance tie vs nearer larger-t ────────────


class TestPickNearestTie:
    """Drive ``_pick_nearest`` with analytic hits, both input orders."""

    def test_equal_distance_picks_smaller_parameter_in_either_order(self):
        # Exactly 10 mm from the seed on both hits; parameters distinct.
        smaller = (0.010, 0.0, 0.25)
        larger = (-0.010, 0.0, 1.75)
        near = (0.0, 0.0)
        assert _uv_distance2(smaller, near) == _uv_distance2(larger, near)
        assert smaller[2] < larger[2]
        assert _pick_nearest((smaller, larger), near) == smaller
        assert _pick_nearest((larger, smaller), near) == smaller

    def test_larger_parameter_wins_when_it_is_genuinely_nearer(self):
        """Control: the selector is not a global min(parameter)."""
        nearer_large_t = (0.002, 0.0, 1.75)
        farther_small_t = (0.010, 0.0, 0.25)
        near = (0.0, 0.0)
        assert nearer_large_t[2] > farther_small_t[2]
        assert _uv_distance2(nearer_large_t, near) < _uv_distance2(
            farther_small_t, near)
        assert _pick_nearest((farther_small_t, nearer_large_t), near) == (
            nearer_large_t)
        assert _pick_nearest((nearer_large_t, farther_small_t), near) == (
            nearer_large_t)

    def test_pierce_target_uv_tie_ignores_hit_enumeration_order(
            self, monkeypatch):
        """Public selector, same analytic tie, hits fed in reverse order."""
        plane_name = 'XY'
        radius_m = 0.010
        curve = _symmetric_circle(plane_name, radius_m)
        frame = _frame(plane_name)
        plus, minus = _analytic_crossings(plane_name, radius_m)
        expected = _smaller_parameter(plus, minus)
        near = (0.0, 0.0)
        assert _uv_distance2(plus, near) == _uv_distance2(minus, near)

        from kenforma.geometry import model_curve as mc

        produced = pierce_hits(curve, frame)
        assert len(produced) == 2
        reversed_hits = list(reversed(produced))
        assert reversed_hits != list(produced)
        monkeypatch.setattr(mc, 'pierce_hits', lambda *_a, **_k: reversed_hits)
        got = pierce_target_uv(curve, frame, near=near)
        assert got == pytest.approx(expected[:2], abs=1e-12)


# ── 2. Public pierce + solver, exact tie and side controls ────────────────────


class TestPierceEqualDistanceSolver:
    """``sk.constrain(sk.pierce(...))`` on a symmetric two-crossing circle."""

    RADIUS_M = 0.010

    def _solve_at(self, solver, seed_u_m, seed_v_m, plane_name='XY'):
        sk = _sketch(plane_name)
        p = sk.point(seed_u_m * meter, seed_v_m * meter, name='P')
        curve = _symmetric_circle(plane_name, self.RADIUS_M)
        before = sk.degrees_of_freedom()
        expr = sk.pierce(p, curve)
        assert len(_build_rows(sk, expr)) == 2
        sk.constrain(expr)
        assert sk.degrees_of_freedom() == before - 2
        result = solver.solve(sk)
        assert result.converged, result.summary()
        report = entity_dof(sk)
        return sk, p, expr, result, report

    def test_exact_midpoint_seed_picks_the_smaller_parameter(
            self, solver):
        plus, minus = _analytic_crossings('XY', self.RADIUS_M)
        expected = _smaller_parameter(plus, minus)
        near = (0.0, 0.0)
        # Exact symmetry: both crossings are identically R from the
        # origin. Not a floating near-tie.
        assert _uv_distance2(plus, near) == _uv_distance2(minus, near)
        assert plus[2] != minus[2]

        sk, point, expr, result, report = self._solve_at(solver, 0.0, 0.0)
        assert expr.params['u'] == pytest.approx(expected[0], abs=1e-12)
        assert expr.params['v'] == pytest.approx(expected[1], abs=1e-12)
        px, py = result.positions['P']
        assert px == pytest.approx(expected[0], abs=1e-9)
        assert py == pytest.approx(expected[1], abs=1e-9)
        assert result.dof_after == 0
        assert diagnose_sketch(sk) is WELL
        assert report.total_dof == 0
        assert report.fully_defined
        assert report[point].state is WELL
        assert report[point].dof == 0

    def test_seed_strictly_toward_plus_u_picks_plus_r(self, solver):
        seed_u = 0.8 * self.RADIUS_M
        plus, minus = _analytic_crossings('XY', self.RADIUS_M)
        near = (seed_u, 0.0)
        assert _uv_distance2(plus, near) < _uv_distance2(minus, near)
        _sk, _point, expr, result, report = self._solve_at(solver, seed_u, 0.0)
        assert expr.params['u'] == pytest.approx(plus[0], abs=1e-12)
        px, py = result.positions['P']
        assert px == pytest.approx(plus[0], abs=1e-9)
        assert py == pytest.approx(plus[1], abs=1e-9)
        assert report.fully_defined

    def test_seed_strictly_toward_minus_u_picks_minus_r(self, solver):
        seed_u = -0.8 * self.RADIUS_M
        plus, minus = _analytic_crossings('XY', self.RADIUS_M)
        near = (seed_u, 0.0)
        assert _uv_distance2(minus, near) < _uv_distance2(plus, near)
        _sk, _point, expr, result, report = self._solve_at(solver, seed_u, 0.0)
        assert expr.params['u'] == pytest.approx(minus[0], abs=1e-12)
        px, py = result.positions['P']
        assert px == pytest.approx(minus[0], abs=1e-9)
        assert py == pytest.approx(minus[1], abs=1e-9)
        assert report.fully_defined


# ── 3. Non-tie covariance on XY / XZ / YZ at two scales ───────────────────────


class TestPiercePlaneCovariance:
    """Equivalent non-tie geometry, transformed onto each principal plane."""

    def test_circle_parameter_order_is_local_to_the_representation(self):
        """Do not assume the XY minus-u branch keeps the smaller θ.

        On XY (axis +Y) the smaller Kenforma θ is the −R UV hit; on YZ
        (axis +Z) the same geometric construction assigns the smaller θ
        to the +R UV hit. Tie-breaking follows that representation's
        parameter, not a world-branch identity across reparameterization.
        """
        plus_xy, minus_xy = _analytic_crossings('XY', 0.010)
        plus_yz, minus_yz = _analytic_crossings('YZ', 0.010)
        assert minus_xy[2] < plus_xy[2]
        assert plus_yz[2] < minus_yz[2]

    @pytest.mark.parametrize('plane_name', SUPPORTED_SKETCH_PLANES)
    @pytest.mark.parametrize('radius_m', _SCALES_M)
    def test_nearest_hit_uv_is_covariant(self, plane_name, radius_m, solver):
        plus, minus = _analytic_crossings(plane_name, radius_m)
        # Proportional non-tie seed: 0.8 R along +u, 0.1 R along +v.
        # Distances stay strictly ordered at both scales.
        near = (0.8 * radius_m, 0.1 * radius_m)
        d2_plus = _uv_distance2(plus, near)
        d2_minus = _uv_distance2(minus, near)
        assert d2_plus < d2_minus
        expected_uv = plus[:2]

        curve = _symmetric_circle(plane_name, radius_m)
        frame = _frame(plane_name)
        got = pierce_target_uv(curve, frame, near=near)
        assert got == pytest.approx(expected_uv, abs=1e-12)

        sk = _sketch(plane_name)
        p = sk.point(near[0] * meter, near[1] * meter, name='P')
        before = sk.degrees_of_freedom()
        expr = sk.pierce(p, curve)
        sk.constrain(expr)
        assert sk.degrees_of_freedom() == before - 2
        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert expr.params['u'] == pytest.approx(expected_uv[0], abs=1e-12)
        assert expr.params['v'] == pytest.approx(expected_uv[1], abs=1e-12)
        px, py = result.positions['P']
        assert px == pytest.approx(expected_uv[0], abs=1e-9)
        assert py == pytest.approx(expected_uv[1], abs=1e-9)
        assert entity_dof(sk).fully_defined

    @pytest.mark.parametrize('plane_name', SUPPORTED_SKETCH_PLANES)
    def test_tie_follows_this_frame_parameter_not_xy_branch(
            self, plane_name, solver):
        """Equal-distance seed on every principal plane.

        Expected UV is the analytic crossing with the smaller Kenforma
        θ on *this* representation, which is −R on XY/XZ and +R on YZ.
        """
        radius_m = 0.010
        plus, minus = _analytic_crossings(plane_name, radius_m)
        expected = _smaller_parameter(plus, minus)
        near = (0.0, 0.0)
        assert _uv_distance2(plus, near) == _uv_distance2(minus, near)

        curve = _symmetric_circle(plane_name, radius_m)
        got = pierce_target_uv(curve, _frame(plane_name), near=near)
        assert got == pytest.approx(expected[:2], abs=1e-12)

        sk = _sketch(plane_name)
        p = sk.point(0.0 * mm, 0.0 * mm, name='P')
        sk.constrain(sk.pierce(p, curve))
        result = solver.solve(sk)
        assert result.converged, result.summary()
        px, py = result.positions['P']
        assert px == pytest.approx(expected[0], abs=1e-9)
        assert py == pytest.approx(expected[1], abs=1e-9)
