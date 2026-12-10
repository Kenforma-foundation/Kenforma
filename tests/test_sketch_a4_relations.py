"""
tests/test_sketch_a4_relations.py
================================
A4 kernel relations: ``sk.merge``, ``sk.equal_curve_length``,
``sk.curvature`` (G2).

None of these factories were on main (checked 2026-11-02). Style
splines are not on main; equal-curve-length covers the shipped
line / arc / ``SketchCurve`` forms.

Merge decision (in-sketch): alias of coincident — same residual
rows (``ax − bx``, ``ay − by``). The kind stays ``merge`` (hash
need not match coincident). A merge on a pair that already has
coincident charges 0 and is flagged redundant (no duplicate DOF
accounting). Across sketches, merge pins the first point to the
second's projected position like a converted reference.

Curvature decision: refuse unless the pair is already G0+G1
(geometric contact + tangency, or an authored coincident / merge /
tangent). Does not invent separate coincident / tangent
constraints. The residual then keeps G0, G1, and G2 (four DOF)
so a later solve cannot open the joint.

There is no product JSON dump of these kinds (sibling relations
are the same). Tests pickle the expression or rebuild the source;
they do not claim a save/load round trip.
"""

from __future__ import annotations

import math
import pickle

import pytest

from kenforma.color import ColorRegistry
from kenforma.sketch import ConstraintExpr, Sketch, SketchPlane
from kenforma.sketch._a4 import (
    CURVATURE_CONTACT,
    CURVATURE_SELF,
    CURVATURE_TANGENT,
    CURVATURE_TYPES,
    EQUAL_SELF,
    EQUAL_TYPES,
    MERGE_FIRST_OWNED,
    MERGE_SELF,
    MERGE_TYPES,
    curve_end_frames,
)
from kenforma.solver import (
    ConstraintBuilder,
    ConstraintSolver,
    ConstraintSystemStatus,
    diagnose_sketch,
    entity_dof,
    layer_of,
    redundant_constraints,
)
from kenforma.units import UnitSystem, mm, radian


OVER = ConstraintSystemStatus.OVERCONSTRAINED


@pytest.fixture
def solver():
    return ConstraintSolver()


def _sketch(unit='mm'):
    return Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem(unit, 'degree'),
        registry=ColorRegistry(),
    )


def _build_rows(sketch, expr):
    var_reg = ConstraintSolver()._build_variable_registry(sketch)
    return ConstraintBuilder(var_reg, sketch).build(expr)


# ── merge ────────────────────────────────────────────────────────────────────


class TestMergeInSketch:
    def test_merge_is_the_coincident_residual(self, solver):
        sk = _sketch()
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(12.0 * mm, 8.0 * mm, name='B')
        merge = sk.merge(a, b)
        coin = sk.coincident(a, b)
        assert isinstance(merge, ConstraintExpr)
        assert merge.kind == 'merge'
        assert coin.kind == 'coincident'
        assert len(_build_rows(sk, merge)) == 2
        assert [str(row) for row in _build_rows(sk, merge)] == [
            str(row) for row in _build_rows(sk, coin)
        ]
        sk.constrain(sk.fixed_point(a), merge)
        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(0.0, abs=1e-9)
        assert by == pytest.approx(0.0, abs=1e-9)

    def test_merge_charges_two_dof(self):
        sk = _sketch()
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(10.0 * mm, 0.0 * mm, name='B')
        static_before = sk.degrees_of_freedom()
        before = entity_dof(sk).total_dof
        sk.constrain(sk.merge(a, b))
        after = entity_dof(sk)
        assert before - after.total_dof == 2
        assert sk.degrees_of_freedom() == static_before - 2

    def test_merge_after_coincident_is_redundant(self):
        sk = _sketch()
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(6.0 * mm, 2.0 * mm, name='B')
        sk.constrain(sk.coincident(a, b))
        dof_coin = entity_dof(sk).total_dof
        static_coin = sk.degrees_of_freedom()
        sk.constrain(sk.merge(a, b))
        report = entity_dof(sk)
        assert report.total_dof == dof_coin
        assert sk.degrees_of_freedom() == static_coin
        assert report.status is OVER
        assert diagnose_sketch(sk) is OVER
        codes = {finding.code for finding in redundant_constraints(sk)}
        assert 'redundant' in codes

    def test_self_merge_refuses(self):
        sk = _sketch()
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        with pytest.raises(ValueError, match='same point twice'):
            sk.merge(a, a)
        assert MERGE_SELF
        with pytest.raises(ValueError, match='same point twice'):
            sk.merge(a, sk.construction(a, name='CA'))

    def test_wrong_types_refuse(self):
        sk = _sketch()
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(10.0 * mm, 0.0 * mm, name='B')
        line = sk.line(a, b, name='L')
        with pytest.raises(ValueError, match='needs two points') as caught:
            sk.merge(a, line)
        assert MERGE_TYPES.split('{')[0] in str(caught.value)
        with pytest.raises(ValueError, match='needs two points'):
            sk.merge(line, a)


class TestMergeAcrossSketches:
    def test_pins_to_projected_reference(self, solver):
        host = _sketch()
        foreign = Sketch(
            plane=SketchPlane.XY,
            units=UnitSystem('mm', 'degree'),
            registry=ColorRegistry(),
        )
        p = host.point(4.0 * mm, 7.0 * mm, name='P')
        q = foreign.point(20.0 * mm, -5.0 * mm, name='Q')
        expr = host.merge(p, q)
        assert expr.params['reference_xy'] == pytest.approx(
            (0.020, -0.005), abs=1e-12,
        )
        host.constrain(expr)
        result = solver.solve(host)
        assert result.converged, result.summary()
        px, py = result.positions['P']
        assert px == pytest.approx(0.020, abs=1e-9)
        assert py == pytest.approx(-0.005, abs=1e-9)

    def test_xz_foreign_point_projects_onto_xy(self, solver):
        host = _sketch()
        foreign = Sketch(
            plane=SketchPlane.XZ,
            units=UnitSystem('mm', 'degree'),
            registry=ColorRegistry(),
        )
        p = host.point(1.0 * mm, 2.0 * mm, name='P')
        q = foreign.point(30.0 * mm, 40.0 * mm, name='Q')
        # XZ (u, v) = (x, z) → XY (x, y) = (x, 0) after dropping Y=0 lift.
        expr = host.merge(p, q)
        assert expr.params['reference_xy'] == pytest.approx(
            (0.030, 0.0), abs=1e-12,
        )
        host.constrain(expr)
        result = solver.solve(host)
        assert result.converged, result.summary()
        px, py = result.positions['P']
        assert px == pytest.approx(0.030, abs=1e-9)
        assert py == pytest.approx(0.0, abs=1e-9)

    def test_foreign_first_point_refuses(self):
        host = _sketch()
        foreign = _sketch()
        p = foreign.point(1.0 * mm, 1.0 * mm, name='P')
        q = host.point(0.0 * mm, 0.0 * mm, name='Q')
        with pytest.raises(ValueError, match='first point'):
            host.merge(p, q)
        assert 'belong to this sketch' in MERGE_FIRST_OWNED


class TestMergeRegistration:
    def test_layer_matches_coincident(self):
        assert layer_of('merge') == layer_of('coincident')

    def test_construction_point_is_the_same_merge(self, solver):
        sk = _sketch()
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        raw = sk.point(5.0 * mm, 9.0 * mm, name='B')
        wrapped = sk.construction(raw, name='CB')
        sk.constrain(sk.fixed_point(a), sk.merge(a, wrapped))
        result = solver.solve(sk)
        assert result.converged, result.summary()
        bx, by = result.positions['B']
        assert bx == pytest.approx(0.0, abs=1e-9)
        assert by == pytest.approx(0.0, abs=1e-9)

    def test_pickle_and_source_rebuild(self):
        from kenforma.runner import KenformaRunner

        sk = _sketch()
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(3.0 * mm, 1.0 * mm, name='B')
        expr = sk.merge(a, b)
        clone = pickle.loads(pickle.dumps(expr))
        assert clone.kind == 'merge'
        assert clone.lhs.name == 'A'
        assert clone.rhs.name == 'B'

        source = """
from kenforma.units import UnitSystem, mm
from kenforma.part import Part, Material
from kenforma.color import ColorRegistry

part = Part(
    name='merge_roundtrip',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane, name='profile')
def profile(sk):
    a = sk.point(0 * mm, 0 * mm, name='A')
    b = sk.point(40 * mm, 0 * mm, name='B')
    c = sk.point(40 * mm, 40 * mm, name='C')
    d = sk.point(0 * mm, 40 * mm, name='D')
    sk.line(a, b, name='L1')
    sk.line(b, c, name='L2')
    sk.line(c, d, name='L3')
    sk.line(d, a, name='L4')
    p = sk.point(12 * mm, 8 * mm, name='P')
    sk.constrain(sk.fixed_point(a), sk.merge(p, a))
    return sk

part.extrude(profile, depth=8.0 * mm, name='Pad')
"""
        first = KenformaRunner().run_source(
            source, file_path='merge_roundtrip.kenforma',
        )
        second = KenformaRunner().run_source(
            source, file_path='merge_roundtrip.kenforma',
        )
        assert first.success, first.errors
        assert second.success, second.errors
        sketch = next(
            node.params['sketch']
            for node in first.part.features
            if node.kind == 'sketch'
        )
        kinds = [item.kind for item in sketch.constraints]
        assert kinds.count('merge') == 1
        assert first.part.geometry_hash == second.part.geometry_hash


# ── equal_curve_length ───────────────────────────────────────────────────────


class TestEqualCurveLength:
    def test_two_lines_become_equal_length(self, solver):
        sk = _sketch()
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(40.0 * mm, 0.0 * mm, name='B')
        c = sk.point(0.0 * mm, 10.0 * mm, name='C')
        d = sk.point(20.0 * mm, 10.0 * mm, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        expr = sk.equal_curve_length(l1, l2)
        assert expr.kind == 'equal_curve_length'
        assert len(_build_rows(sk, expr)) == 1
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(b),
            sk.horizontal(l2),
            sk.fixed_point(c),
            expr,
        )
        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)
        dx = result.positions['D'][0] - result.positions['C'][0]
        dy = result.positions['D'][1] - result.positions['C'][1]
        assert math.hypot(dx, dy) == pytest.approx(0.040, abs=1e-6)

    def test_line_and_arc_share_a_length(self, solver):
        sk = _sketch()
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(math.pi * 5.0 * mm, 0.0 * mm, name='B')
        line = sk.line(a, b, name='L')
        centre = sk.point(0.0 * mm, 20.0 * mm, name='O')
        arc = sk.arc(
            centre, 6.0 * mm, 0.0 * radian, (math.pi / 2) * radian, name='Arc',
        )
        # Line is 5π mm; a 90° arc of that length has r = 10 mm.
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(b),
            sk.fixed_point(centre),
            sk.equal_curve_length(line, arc),
        )
        result = solver.solve(sk)
        assert result.converged, result.summary()
        from kenforma.solver.constraints import oriented_arc_sweep

        ox, oy = result.positions['O']
        sx, sy = result.positions[arc.start.name]
        ex, ey = result.positions[arc.end.name]
        radius = math.hypot(sx - ox, sy - oy)
        vx, vy = sx - ox, sy - oy
        wx, wy = ex - ox, ey - oy
        sweep = oriented_arc_sweep(vx * wy - vy * wx, vx * wx + vy * wy, True)
        assert radius * abs(sweep) == pytest.approx(
            math.pi * 0.005, abs=1e-6,
        )

    def test_arc_sweep_is_rebuilt_from_solver_variables(self, solver):
        """B3: length uses the live atan2 sweep, not the authored angle."""
        from kenforma.solver.constraints import oriented_arc_sweep

        sk = _sketch()
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(10.0 * mm, 0.0 * mm, name='B')
        line = sk.line(a, b, name='L')
        centre = sk.point(0.0 * mm, 0.0 * mm, name='O')
        # Authored 90° of r = 10 mm is ~15.7 mm, longer than the 10 mm line.
        arc = sk.arc(
            centre, 10.0 * mm, 0.0 * radian, (math.pi / 2) * radian, name='Arc',
        )
        authored_sweep = float(arc.sweep_angle)
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(b),
            sk.fixed_point(centre),
            sk.fixed_point(arc.start),
            sk.equal_curve_length(line, arc),
        )
        result = solver.solve(sk)
        assert result.converged, result.summary()
        ox, oy = result.positions['O']
        sx, sy = result.positions[arc.start.name]
        ex, ey = result.positions[arc.end.name]
        radius = math.hypot(sx - ox, sy - oy)
        vx, vy = sx - ox, sy - oy
        wx, wy = ex - ox, ey - oy
        sweep = oriented_arc_sweep(vx * wy - vy * wx, vx * wx + vy * wy, True)
        assert radius * abs(sweep) == pytest.approx(0.010, abs=1e-6)
        assert abs(sweep) != pytest.approx(authored_sweep, abs=1e-3)

    def test_spline_and_line(self, solver):
        sk = _sketch()
        # Straight three-node spline of length 20 mm.
        spline = sk.curve_points(
            [(0.0 * mm, 0.0 * mm),
             (10.0 * mm, 0.0 * mm),
             (20.0 * mm, 0.0 * mm)],
            name='S',
        )
        a = sk.point(0.0 * mm, 8.0 * mm, name='A')
        b = sk.point(8.0 * mm, 8.0 * mm, name='B')
        line = sk.line(a, b, name='L')
        sk.constrain(
            sk.fixed_point(a),
            sk.horizontal(line),
            sk.equal_curve_length(spline, line),
        )
        result = solver.solve(sk)
        assert result.converged, result.summary()
        dx = result.positions['B'][0] - result.positions['A'][0]
        dy = result.positions['B'][1] - result.positions['A'][1]
        assert math.hypot(dx, dy) == pytest.approx(0.020, abs=1e-6)

    def test_charges_one_dof(self):
        sk = _sketch()
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(10.0 * mm, 0.0 * mm, name='B')
        c = sk.point(0.0 * mm, 4.0 * mm, name='C')
        d = sk.point(6.0 * mm, 4.0 * mm, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        before = entity_dof(sk).total_dof
        sk.constrain(sk.equal_curve_length(l1, l2))
        assert entity_dof(sk).total_dof == before - 1

    def test_duplicate_equal_length_is_redundant(self):
        sk = _sketch()
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(10.0 * mm, 0.0 * mm, name='B')
        c = sk.point(0.0 * mm, 4.0 * mm, name='C')
        d = sk.point(6.0 * mm, 4.0 * mm, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        sk.constrain(sk.equal_curve_length(l1, l2), sk.equal(l1, l2))
        report = entity_dof(sk)
        assert report.status is OVER
        codes = {finding.code for finding in redundant_constraints(sk)}
        assert codes

    def test_self_and_wrong_types_refuse(self):
        sk = _sketch()
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(10.0 * mm, 0.0 * mm, name='B')
        line = sk.line(a, b, name='L')
        circ = sk.circle(a, 4.0 * mm, name='C1')
        with pytest.raises(ValueError, match='same curve twice'):
            sk.equal_curve_length(line, line)
        assert EQUAL_SELF
        with pytest.raises(ValueError, match='line, arc, or spline'):
            sk.equal_curve_length(line, circ)
        assert 'line, arc, or spline' in EQUAL_TYPES
        with pytest.raises(ValueError, match='line, arc, or spline'):
            sk.equal_curve_length(a, b)

    def test_source_rebuild_is_stable(self):
        from kenforma.runner import KenformaRunner

        source = """
from kenforma.units import UnitSystem, mm
from kenforma.part import Part, Material
from kenforma.color import ColorRegistry

part = Part(
    name='eql_rebuild',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane, name='profile')
def profile(sk):
    a = sk.point(0 * mm, 0 * mm, name='A')
    b = sk.point(40 * mm, 0 * mm, name='B')
    c = sk.point(0 * mm, 10 * mm, name='C')
    d = sk.point(20 * mm, 10 * mm, name='D')
    l1 = sk.line(a, b, name='L1')
    l2 = sk.line(c, d, name='L2')
    sk.constrain(
        sk.fixed_point(a), sk.fixed_point(b),
        sk.horizontal(l2), sk.fixed_point(c),
        sk.equal_curve_length(l1, l2),
    )
    return sk

part.extrude(profile, depth=8.0 * mm, name='Pad')
"""
        first = KenformaRunner().run_source(
            source, file_path='eql_rebuild.kenforma',
        )
        second = KenformaRunner().run_source(
            source, file_path='eql_rebuild.kenforma',
        )
        assert first.success, first.errors
        assert second.success, second.errors
        assert first.part.geometry_hash == second.part.geometry_hash


# ── curvature (G2) ───────────────────────────────────────────────────────────


def _touching_spline_and_arc(sk, radius=10.0):
    """CW arc start at (R, 0); spline continues +Y. Built κ is positive."""
    centre = sk.point(0.0 * mm, 0.0 * mm, name='O')
    arc = sk.arc(
        centre, radius * mm, 0.0 * radian, (-math.pi / 2) * radian, name='Arc',
    )
    # Smooth G1: interior tangents antiparallel. Veer left of +Y so
    # the built κ is positive and the CW centre stays on that side.
    spline = sk.curve_points(
        [(radius * mm, 0.0 * mm),
         (radius * mm, 5.0 * mm),
         ((radius + 2.0) * mm, 12.0 * mm)],
        name='S',
    )
    return centre, arc, spline


def _paired_spline_and_arc(sk, s_end, c_end, radius=10.0):
    """CCW quarter-arc and a spline touching at the named ends (G0+G1)."""
    centre = sk.point(0.0 * mm, 0.0 * mm, name='O')
    arc = sk.arc(
        centre, radius * mm, 0.0 * radian, (math.pi / 2) * radian, name='Arc',
    )
    if c_end == 'start':
        contact = (radius, 0.0)
        # Arc start interior tan is +Y; spline interior must be −Y.
        interior = (0.0, -1.0)
    else:
        contact = (0.0, radius)
        # Arc end interior tan is +X; spline interior must be −X.
        interior = (-1.0, 0.0)
    tx, ty = interior
    # CCW arc: r = 1/(σ κ) > 0 needs κ to have the same sign as σ.
    sigma = 1.0 if s_end != c_end else -1.0
    if s_end == 'start':
        veer = -1.0 if sigma > 0.0 else 1.0
    else:
        veer = 1.0 if sigma > 0.0 else -1.0
    mid = (contact[0] + 5.0 * tx, contact[1] + 5.0 * ty)
    far = (
        contact[0] + 12.0 * tx - veer * 2.0 * ty,
        contact[1] + 12.0 * ty + veer * 2.0 * tx,
    )
    nodes = (contact, mid, far) if s_end == 'start' else (far, mid, contact)
    spline = sk.curve_points(
        [(x * mm, y * mm) for x, y in nodes],
        name='S',
    )
    return centre, arc, spline


def _unit_xy(dx, dy):
    mag = math.hypot(dx, dy)
    assert mag > 1e-15
    return (dx / mag, dy / mag)


class TestCurvature:
    def test_drives_arc_radius_to_spline_kappa(self, solver):
        sk = _sketch()
        _centre, arc, spline = _touching_spline_and_arc(sk, radius=10.0)
        expr = sk.curvature(spline, arc)
        assert expr.kind == 'curvature'
        assert len(_build_rows(sk, expr)) == 4
        kappa = expr.params['spline_kappa']
        assert kappa != 0.0
        sk.constrain(expr)
        result = solver.solve(sk)
        assert result.converged, result.summary()
        s_xy, s_tan, s_kappa = curve_end_frames(spline)[0]
        ax, ay = result.positions[arc.start.name]
        ox, oy = result.positions[arc.center.name]
        assert math.hypot(ax - s_xy[0], ay - s_xy[1]) <= 1e-9
        sign = 1.0 if float(arc.sweep_angle) >= 0.0 else -1.0
        a_tan = _unit_xy(sign * -(ay - oy), sign * (ax - ox))
        assert (s_tan[0] * a_tan[0] + s_tan[1] * a_tan[1]
                ) == pytest.approx(-1.0, abs=1e-9)
        radius = math.hypot(ax - ox, ay - oy)
        assert abs(s_kappa) * radius == pytest.approx(1.0, rel=1e-4, abs=1e-4)

    def test_curvature_keeps_g0_and_g1_after_solve(self, solver):
        """B1: the residual keeps positional and tangent continuity."""
        sk = _sketch()
        _centre, arc, spline = _touching_spline_and_arc(sk, radius=10.0)
        sk.constrain(sk.curvature(spline, arc))
        result = solver.solve(sk)
        assert result.converged, result.summary()
        s_xy, s_tan, _kappa = curve_end_frames(spline)[0]
        ax, ay = result.positions[arc.start.name]
        ox, oy = result.positions[arc.center.name]
        assert math.hypot(ax - s_xy[0], ay - s_xy[1]) <= 1e-9
        sign = 1.0 if float(arc.sweep_angle) >= 0.0 else -1.0
        a_tan = _unit_xy(sign * -(ay - oy), sign * (ax - ox))
        assert (s_tan[0] * a_tan[0] + s_tan[1] * a_tan[1]
                ) == pytest.approx(-1.0, abs=1e-9)

    @pytest.mark.parametrize('s_end,c_end', (
        ('start', 'start'),
        ('start', 'end'),
        ('end', 'start'),
        ('end', 'end'),
    ))
    def test_all_end_pairings_put_centre_on_spline_side(
        self, solver, s_end, c_end,
    ):
        """G2 orientation: arc centre matches the spline's signed normal."""
        sk = _sketch()
        centre, arc, spline = _paired_spline_and_arc(sk, s_end, c_end)
        expr = sk.curvature(spline, arc)
        assert expr.params['spline_end'] == s_end
        assert expr.params['curve_end'] == c_end
        sk.constrain(expr)
        result = solver.solve(sk)
        assert result.converged, result.summary()
        frames = curve_end_frames(spline)
        s_xy, s_tan, s_kappa = frames[0 if s_end == 'start' else 1]
        assert s_kappa != 0.0
        contact = (
            result.positions[arc.start.name] if c_end == 'start'
            else result.positions[arc.end.name]
        )
        ox, oy = result.positions[arc.center.name]
        assert math.hypot(contact[0] - s_xy[0], contact[1] - s_xy[1]) <= 1e-9
        sign = 1.0 if float(arc.sweep_angle) >= 0.0 else -1.0
        if c_end == 'start':
            a_tan = _unit_xy(
                sign * -(contact[1] - oy), sign * (contact[0] - ox),
            )
        else:
            a_tan = _unit_xy(
                sign * (contact[1] - oy), sign * -(contact[0] - ox),
            )
        assert (s_tan[0] * a_tan[0] + s_tan[1] * a_tan[1]
                ) == pytest.approx(-1.0, abs=1e-9)
        fwd = s_tan if s_end == 'start' else (-s_tan[0], -s_tan[1])
        want = ((-fwd[1]) / s_kappa, fwd[0] / s_kappa)
        got = (ox - contact[0], oy - contact[1])
        assert got[0] == pytest.approx(want[0], rel=1e-4, abs=1e-6)
        assert got[1] == pytest.approx(want[1], rel=1e-4, abs=1e-6)

    def test_end_kappa_matches_evaluated_bezier(self):
        """B2: end κ is the built Catmull–Rom, not raw-node Menger."""
        import numpy as np
        from kenforma.sketch._catmull import bezier_spans

        sk = _sketch()
        nodes_mm = ((0.0, 0.0), (10.0, 4.0), (22.0, 1.0))
        spline = sk.curve_points(
            [(x * mm, y * mm) for x, y in nodes_mm],
            name='S',
        )
        start, _end = curve_end_frames(spline)
        pts = np.asarray(nodes_mm, dtype=float) * 0.001
        b0, b1, b2, b3 = bezier_spans(pts, False)[0]
        d1 = 3.0 * (b1 - b0)
        d2 = 6.0 * (b2 - 2.0 * b1 + b0)
        speed2 = float(d1[0]) ** 2 + float(d1[1]) ** 2
        analytic = (
            (float(d1[0]) * float(d2[1]) - float(d1[1]) * float(d2[0]))
            / (speed2 ** 1.5)
        )
        assert start[2] == pytest.approx(analytic, rel=1e-12, abs=1e-15)
        ax, ay = float(pts[1, 0] - pts[0, 0]), float(pts[1, 1] - pts[0, 1])
        bx, by = float(pts[2, 0] - pts[1, 0]), float(pts[2, 1] - pts[1, 1])
        la, lb, lc = (
            math.hypot(ax, ay), math.hypot(bx, by),
            math.hypot(float(pts[2, 0] - pts[0, 0]),
                       float(pts[2, 1] - pts[0, 1])),
        )
        menger = 2.0 * (ax * by - ay * bx) / (la * lb * lc)
        assert start[2] != pytest.approx(menger, rel=1e-6, abs=1e-9)

    def test_charges_four_dof(self):
        sk = _sketch()
        _centre, arc, spline = _touching_spline_and_arc(sk)
        expr = sk.curvature(spline, arc)
        static_before = sk.degrees_of_freedom()
        assert len(_build_rows(sk, expr)) == 4
        sk.constrain(expr)
        assert sk.degrees_of_freedom() == static_before - 4

    def test_straight_spline_and_arc_is_over_defined(self):
        sk = _sketch()
        centre = sk.point(0.0 * mm, 0.0 * mm, name='O')
        arc = sk.arc(
            centre, 10.0 * mm, 0.0 * radian, (math.pi / 2) * radian, name='Arc',
        )
        # Straight +Y from the arc start — G0+G1, but κ_spline = 0.
        spline = sk.curve_points(
            [(10.0 * mm, 0.0 * mm),
             (10.0 * mm, 5.0 * mm),
             (10.0 * mm, 12.0 * mm)],
            name='S',
        )
        sk.constrain(
            sk.fixed_point(centre),
            sk.radius(arc) == 10.0 * mm,
            sk.curvature(spline, arc),
        )
        assert diagnose_sketch(sk) is OVER

    def test_non_touching_ends_refuse(self):
        sk = _sketch()
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(10.0 * mm, 0.0 * mm, name='B')
        line = sk.line(a, b, name='L')
        spline = sk.curve_points(
            [(0.0 * mm, 5.0 * mm),
             (5.0 * mm, 5.0 * mm),
             (10.0 * mm, 5.0 * mm)],
            name='S',
        )
        with pytest.raises(ValueError, match='do not touch'):
            sk.curvature(spline, line)
        assert 'do not touch' in CURVATURE_CONTACT

    def test_touching_but_not_tangent_refuses(self):
        sk = _sketch()
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(10.0 * mm, 0.0 * mm, name='B')
        line = sk.line(a, b, name='L')
        # Touches B but leaves vertically (not tangent to +X).
        spline = sk.curve_points(
            [(10.0 * mm, 0.0 * mm),
             (10.0 * mm, 5.0 * mm),
             (12.0 * mm, 10.0 * mm)],
            name='S',
        )
        with pytest.raises(ValueError, match='not already tangent'):
            sk.curvature(spline, line)
        assert 'not already tangent' in CURVATURE_TANGENT

    def test_wrong_types_and_self_refuse(self):
        sk = _sketch()
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(10.0 * mm, 0.0 * mm, name='B')
        line = sk.line(a, b, name='L')
        spline = sk.curve_points(
            [(10.0 * mm, 0.0 * mm),
             (14.0 * mm, 0.0 * mm),
             (18.0 * mm, 0.0 * mm)],
            name='S',
        )
        with pytest.raises(ValueError, match='cannot constrain a curve to itself'):
            sk.curvature(spline, spline)
        assert CURVATURE_SELF
        with pytest.raises(ValueError, match='spline and a curve'):
            sk.curvature(line, spline)
        assert 'spline and a curve' in CURVATURE_TYPES
        with pytest.raises(ValueError, match='spline and a curve'):
            sk.curvature(a, line)

    def test_source_rebuild_is_stable(self):
        from kenforma.runner import KenformaRunner

        source = """
from kenforma.units import UnitSystem, degree, mm
from kenforma.part import Part, Material
from kenforma.color import ColorRegistry

part = Part(
    name='g2_rebuild',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane, name='profile')
def profile(sk):
    o = sk.point(0 * mm, 0 * mm, name='O')
    arc = sk.arc(o, 10 * mm, 0 * degree, 90 * degree, name='Arc')
    s = sk.curve_points(
        [(10 * mm, 0 * mm), (10 * mm, -5 * mm), (12 * mm, -12 * mm)],
        name='S',
    )
    sk.constrain(sk.curvature(s, arc))
    return sk
"""
        first = KenformaRunner().run_source(
            source, file_path='g2_rebuild.kenforma',
        )
        second = KenformaRunner().run_source(
            source, file_path='g2_rebuild.kenforma',
        )
        assert first.success, first.errors
        assert second.success, second.errors
        assert first.part.geometry_hash == second.part.geometry_hash


class TestExistingKindsUnchanged:
    def test_coincident_kind_and_layer_stay(self):
        sk = _sketch()
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(1.0 * mm, 1.0 * mm, name='B')
        expr = sk.coincident(a, b)
        assert expr.kind == 'coincident'
        assert layer_of('coincident') == 0
        assert layer_of('equal') == 3
        assert layer_of('tangent') == 4

    def test_inch_merge_round_trip_hash_stable(self):
        """A file that only uses coincident keeps a stable hash."""
        from kenforma.runner import KenformaRunner

        source = """
from kenforma.units import UnitSystem, mm
from kenforma.part import Part, Material
from kenforma.color import ColorRegistry

part = Part(
    name='coin_hash',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane, name='profile')
def profile(sk):
    a = sk.point(0 * mm, 0 * mm, name='A')
    b = sk.point(10 * mm, 0 * mm, name='B')
    c = sk.point(10 * mm, 10 * mm, name='C')
    d = sk.point(0 * mm, 10 * mm, name='D')
    sk.line(a, b, name='L1')
    sk.line(b, c, name='L2')
    sk.line(c, d, name='L3')
    sk.line(d, a, name='L4')
    sk.constrain(sk.coincident(a, sk.origin))
    return sk

part.extrude(profile, depth=8.0 * mm, name='Pad')
"""
        first = KenformaRunner().run_source(
            source, file_path='coin_hash.kenforma',
        )
        second = KenformaRunner().run_source(
            source, file_path='coin_hash.kenforma',
        )
        assert first.success, first.errors
        assert first.part.geometry_hash == second.part.geometry_hash
