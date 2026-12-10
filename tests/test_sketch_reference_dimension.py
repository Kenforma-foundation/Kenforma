"""
tests/test_sketch_reference_dimension.py
========================================
K4: a reference (non-driving) sketch dimension.

Spec: ``docs/ux/sketch-smart-dimension.md`` §6 and S2c. The spelling
is ``reference=True`` on the factory — the spec named
``sk.reference(<expr>)`` as an example and left the Kernel seat the
call. UX should confirm. A reference dimension adds no residual, stays
out of ``degrees_of_freedom()``, and reports the measured geometry
through ``ConstraintExpr.reported_value`` (the same inspect slot
driving dimensions use for their authored target). The measurement
is authored entity geometry, including a fillet virtual sharp, and
is not a ``SolveResult``.

``sk.diameter`` is not a factory on this main — diameter is skipped.
"""

from __future__ import annotations

import pytest

from kenforma.color import ColorRegistry
from kenforma.sketch import Sketch, SketchPlane
from kenforma.solver import (
    ConstraintSolver,
    ConstraintSystemStatus,
    SolveMethod,
    SolverConfig,
    diagnose_sketch,
    emit_aidl,
    entity_dof,
)
from kenforma.units import UnitSystem, degree, mm


@pytest.fixture
def sk():
    return Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem('mm', 'degree'),
        registry=ColorRegistry(),
    )


@pytest.fixture
def solver():
    return ConstraintSolver(SolverConfig(
        method=SolveMethod.LBFGS, tol=1e-6, max_iter=3000,
        verbose=False, sympy_simplify=False,
    ))


def _residual_count(sketch):
    solver = ConstraintSolver(SolverConfig(
        method=SolveMethod.LBFGS, tol=1e-6, max_iter=3000,
        verbose=False, sympy_simplify=False,
    ))
    var_reg = solver._build_variable_registry(sketch)
    return len(solver._collect_residuals(sketch, var_reg))


def _point_snapshot(sketch):
    return {
        name: (float(pt.x), float(pt.y))
        for name, pt in sketch._points.items()
    }


def _assert_positions_unchanged(result, before, tol=1e-12):
    for name, (x0, y0) in before.items():
        x1, y1 = result.positions[name]
        assert abs(x1 - x0) <= tol, (name, x0, y0, x1, y1)
        assert abs(y1 - y0) <= tol, (name, x0, y0, x1, y1)


def test_a_reference_dimension_adds_no_residual(sk, solver):
    """The K4 form does not move a sketch.

    The line is authored at 10 mm. The reference asks for 20 mm — if
    it emitted a residual the free end would move. Mutation proof:
    drop the ``is_reference`` skip in ``ConstraintBuilder.build`` and
    this test fails (coordinates move, residual count and DOF change,
    reported value is no longer the measured 10 mm).
    """
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(10.0 * mm, 0.0 * mm, name='B')
    line = sk.line(a, b, name='L')
    sk.constrain(sk.fixed_point(a), sk.horizontal(line))

    before = _point_snapshot(sk)
    n_res = _residual_count(sk)
    dof = sk.degrees_of_freedom()

    dim = sk.length(line, reference=True) == 20.0 * mm
    sk.constrain(dim)

    assert dim.is_reference is True
    assert _residual_count(sk) == n_res
    assert sk.degrees_of_freedom() == dof

    result = solver.solve(sk)
    assert result.converged, result.summary()
    assert result.hierarchical is True
    assert not any('produced no residuals' in w for w in result.warnings)
    _assert_positions_unchanged(result, before)

    reported = dim.reported_value
    assert float(reported.to(mm).magnitude) == pytest.approx(10.0, abs=1e-9)
    assert float(reported.to('meter').magnitude) == pytest.approx(
        line.length, abs=1e-12)


def test_a_reference_that_duplicates_a_driving_dimension_is_not_overconstrained(
        sk, solver):
    """A reference copy of a driving length does not over-define."""
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(10.0 * mm, 0.0 * mm, name='B')
    line = sk.line(a, b, name='L')
    sk.constrain(
        sk.fixed_point(a),
        sk.horizontal(line),
        sk.length(line) == 10.0 * mm,
    )
    assert diagnose_sketch(sk) is ConstraintSystemStatus.WELL_CONSTRAINED

    sk.constrain(sk.length(line, reference=True) == 10.0 * mm)

    assert diagnose_sketch(sk) is ConstraintSystemStatus.WELL_CONSTRAINED
    report = entity_dof(sk)
    assert report.by_id[line.id].state is not ConstraintSystemStatus.OVERCONSTRAINED
    result = solver.solve(sk)
    assert result.converged, result.summary()
    assert result.hierarchical is True
    assert not result.errors
    assert not any('produced no residuals' in w for w in result.warnings)


def test_toggling_driving_to_reference_frees_exactly_its_dof(sk):
    """Marking a driving dimension reference frees the DOF it removed."""
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(10.0 * mm, 0.0 * mm, name='B')
    line = sk.line(a, b, name='L')
    driving = sk.length(line) == 10.0 * mm
    sk.constrain(sk.fixed_point(a), sk.horizontal(line), driving)

    dof_driving = sk.degrees_of_freedom()
    n_res_driving = _residual_count(sk)
    jac_driving = entity_dof(sk).total_dof
    assert driving.is_reference is False

    driving.params['reference'] = True

    assert driving.is_reference is True
    assert sk.degrees_of_freedom() == dof_driving + 1
    assert _residual_count(sk) == n_res_driving - 1
    assert entity_dof(sk).total_dof == jac_driving + 1


def test_reference_distance_angle_and_radius_add_no_residual(sk, solver):
    """K4 covers distance, angle, and radius. Diameter is not on this main."""
    assert not hasattr(sk, 'diameter')

    o = sk.point(0.0 * mm, 0.0 * mm, name='O')
    p = sk.point(10.0 * mm, 0.0 * mm, name='P')
    q = sk.point(0.0 * mm, 10.0 * mm, name='Q')
    first = sk.line(o, p, name='first')
    second = sk.line(o, q, name='second')
    circle = sk.circle(o, 5.0 * mm, name='C')
    sk.constrain(sk.fixed_point(o), sk.fixed_point(p), sk.fixed_point(q))

    before = _point_snapshot(sk)
    n_res = _residual_count(sk)
    dof = sk.degrees_of_freedom()
    radius_si = circle.radius

    dist = sk.distance(o, p, reference=True) == 20.0 * mm
    ang = sk.angle(first, second, reference=True) == 30.0 * degree
    rad = sk.radius(circle, reference=True) == 20.0 * mm
    sk.constrain(dist, ang, rad)

    assert _residual_count(sk) == n_res
    assert sk.degrees_of_freedom() == dof

    result = solver.solve(sk)
    assert result.converged, result.summary()
    assert not any('produced no residuals' in w for w in result.warnings)
    _assert_positions_unchanged(result, before)
    assert circle.radius == pytest.approx(radius_si, abs=1e-12)

    assert float(dist.reported_value.to(mm).magnitude) == pytest.approx(
        10.0, abs=1e-9)
    assert float(ang.reported_value.to(degree).magnitude) == pytest.approx(
        90.0, abs=1e-9)
    assert float(rad.reported_value.to(mm).magnitude) == pytest.approx(
        5.0, abs=1e-9)


def _constrained_rectangle(sk, width=40.0, height=20.0):
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(width * mm, 0.0 * mm, name='B')
    c = sk.point(width * mm, height * mm, name='C')
    d = sk.point(0.0 * mm, height * mm, name='D')
    bottom = sk.line(a, b, name='bottom')
    right = sk.line(b, c, name='right')
    top = sk.line(c, d, name='top')
    left = sk.line(d, a, name='left')
    driving = sk.length(bottom) == width * mm
    sk.constrain(
        sk.coincident(a, sk.origin),
        sk.horizontal(bottom),
        sk.vertical(right),
        sk.horizontal(top),
        sk.vertical(left),
        driving,
        sk.length(left) == height * mm,
    )
    return bottom, right, driving


def _assert_reference_matches_driving(sk, bottom, driving, solver, width=40.0):
    assert bottom.length < (width * 0.001) - 1e-6
    ref = sk.length(bottom, reference=True)
    sk.constrain(ref)
    result = solver.solve(sk)
    assert result.converged, result.summary()
    assert float(ref.reported_value.to(mm).magnitude) == pytest.approx(
        width, abs=1e-9)
    assert float(driving.value.to(mm).magnitude) == pytest.approx(
        width, abs=1e-9)
    return result


def test_a_reference_length_on_a_filleted_wall_reports_the_virtual_sharp(
        sk, solver):
    """B1: reference length uses the same sharp-to-sharp pair as driving."""
    bottom, right, driving = _constrained_rectangle(sk)
    sk.fillet(bottom, right, 5.0 * mm)
    _assert_reference_matches_driving(sk, bottom, driving, solver)


def test_a_reference_length_on_a_chamfered_wall_reports_the_virtual_sharp(
        sk, solver):
    """B1: chamfer stores the same virtual sharp as fillet."""
    bottom, right, driving = _constrained_rectangle(sk)
    sk.chamfer(bottom, right, 5.0 * mm)
    _assert_reference_matches_driving(sk, bottom, driving, solver)


def test_reported_value_reads_authored_geometry_not_a_solve(sk, solver):
    """S2: a drive that moves the line does not change the reference report."""
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(3.0 * mm, 0.0 * mm, name='B')
    line = sk.line(a, b, name='L')
    ref = sk.length(line, reference=True)
    sk.constrain(
        sk.fixed_point(a),
        sk.horizontal(line),
        sk.length(line) == 10.0 * mm,
        ref,
    )
    assert float(ref.reported_value.to(mm).magnitude) == pytest.approx(
        3.0, abs=1e-9)
    result = solver.solve(sk)
    assert result.converged, result.summary()
    ax, _ = result.positions['A']
    bx, _ = result.positions['B']
    assert abs(bx - ax) == pytest.approx(0.010, abs=1e-6)
    assert float(ref.reported_value.to(mm).magnitude) == pytest.approx(
        3.0, abs=1e-9)


def test_reported_value_is_none_for_pairs_the_builder_refuses(sk, solver):
    """S3: refused pairs do not crash inspect, and they still warn."""
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(10.0 * mm, 0.0 * mm, name='B')
    line = sk.line(a, b, name='L')
    bad_dist = sk.distance(a, line, reference=True) == 5.0 * mm
    bad_flip = sk.distance(line, a, reference=True) == 5.0 * mm
    bad_rad = sk.radius(line, reference=True) == 5.0 * mm
    sk.constrain(sk.fixed_point(a), bad_dist, bad_flip, bad_rad)

    assert bad_dist.reported_value is None
    assert bad_flip.reported_value is None
    assert bad_rad.reported_value is None

    result = solver.solve(sk)
    assert result.converged, result.summary()
    assert any('produced no residuals' in w for w in result.warnings)


def test_a_sketch_whose_only_dimension_is_a_reference_does_not_warn(
        sk, solver):
    """S1: the empty-residual warning is not raised for a lone reference."""
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(10.0 * mm, 0.0 * mm, name='B')
    line = sk.line(a, b, name='L')
    sk.constrain(sk.length(line, reference=True) == 10.0 * mm)
    result = solver.solve(sk)
    assert result.converged, result.summary()
    assert not any('produced no residuals' in w for w in result.warnings)
    assert 'AddConstraint(Length' not in emit_aidl(sk)


def test_reported_angle_maps_minus_pi_and_skips_a_zero_line(sk):
    """N1: range is (−180°, 180°]; a collapsed line has no direction."""
    o = sk.point(0.0 * mm, 0.0 * mm, name='O')
    p = sk.point(10.0 * mm, 0.0 * mm, name='P')
    q = sk.point(-10.0 * mm, 0.0 * mm, name='Q')
    east = sk.line(o, p, name='east')
    west = sk.line(o, q, name='west')
    plus = sk.angle(east, west, reference=True)
    minus = sk.angle(west, east, reference=True)
    assert float(plus.reported_value.to(degree).magnitude) == pytest.approx(
        180.0, abs=1e-9)
    assert float(minus.reported_value.to(degree).magnitude) == pytest.approx(
        180.0, abs=1e-9)

    collapsed = sk.line(o, sk.point(0.0 * mm, 0.0 * mm, name='Z'), name='zero')
    assert sk.angle(collapsed, east, reference=True).reported_value is None
    assert sk.angle(east, collapsed, reference=True).reported_value is None


def test_emit_aidl_skips_reference_dimensions_and_keeps_structure_groups(sk):
    """S1: a reference is not emitted and does not split Structure groups."""
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(10.0 * mm, 0.0 * mm, name='B')
    c = sk.point(20.0 * mm, 0.0 * mm, name='C')
    d = sk.point(28.0 * mm, 0.0 * mm, name='D')
    l1 = sk.line(a, b, name='L1')
    l2 = sk.line(c, d, name='L2')
    o = sk.point(0.0 * mm, 10.0 * mm, name='O')
    p = sk.point(4.0 * mm, 10.0 * mm, name='P')
    spoke = sk.line(o, p, name='spoke')
    circle = sk.circle(o, 5.0 * mm, name='C1')
    sk.constrain(
        sk.length(l1) == 10.0 * mm,
        sk.length(l2) == 8.0 * mm,
    )
    before = emit_aidl(sk)
    assert before.count('g0 = Structure') == 1
    assert before.count('g1 = Structure') == 1
    assert before.count('AddConstraint(Length(') == 2

    sk.constrain(
        sk.length(l1, reference=True) == 10.0 * mm,
        sk.distance(a, b, reference=True) == 10.0 * mm,
        sk.angle(spoke, reference=True) == 0.0 * degree,
        sk.radius(circle, reference=True) == 5.0 * mm,
    )
    after = emit_aidl(sk)
    assert after == before
    assert 'Equation(Distance' not in after
    assert 'AddConstraint(Angle(' not in after
    assert 'AddConstraint(Diameter(' not in after


def test_at_rejects_a_non_length_quantity(sk):
    """N2: ``at=`` is a pair of length Quantities."""
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(10.0 * mm, 0.0 * mm, name='B')
    line = sk.line(a, b, name='L')
    with pytest.raises(TypeError, match='length Quantity'):
        sk.length(line, at=(4, 6))
    with pytest.raises(TypeError, match='length Quantity'):
        sk.length(line, at=(4.0 * degree, 6.0 * mm))
    with pytest.raises(TypeError, match='at='):
        sk.length(line, at=(4.0 * mm,))
