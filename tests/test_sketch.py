"""
tests/test_sketch.py
====================
Tests for the Kenforma sketch entity system.

Run with:
    pytest tests/test_sketch.py -v
"""

import math
import textwrap

import pytest
import numpy as np
import pint

from kenforma.sketch import (
    Sketch, SketchPlane, SketchEntity, SketchPoint, SketchLine,
    SketchArc, SketchCircle, SketchConstruction, SketchCurve,
    ConstraintExpr, Point2D,
)
from kenforma.solver import (
    ConstraintSolver,
    ConstraintSystemStatus,
    SolveStatus,
    entity_dof,
)
from kenforma.units import (
    UnitSystem, inch, mm, meter, degree, radian, Q_,
    execute_kenforma_source,
)
from kenforma.color import ColorRegistry, EntityType, Palette


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture
def units_inch():
    return UnitSystem(length=inch, angle=degree)

@pytest.fixture
def units_mm():
    return UnitSystem(length=mm, angle=degree)

@pytest.fixture
def registry():
    return ColorRegistry(palette=Palette.PLASMA)

@pytest.fixture
def sk(units_inch, registry):
    return Sketch(plane=SketchPlane.XY, units=units_inch, registry=registry)

@pytest.fixture
def sk_mm(units_mm, registry):
    return Sketch(plane=SketchPlane.XY, units=units_mm, registry=registry)


# ── Point2D ───────────────────────────────────────────────────────────────────

class TestSketch:

    def test_origin_always_exists(self, sk):
        """Origin point exists without being explicitly created."""
        assert sk.origin is not None
        assert sk.origin.x == pytest.approx(0.0)
        assert sk.origin.y == pytest.approx(0.0)

    def test_a_user_point_cannot_be_named_origin(self, sk):
        with pytest.raises(ValueError, match='reserved for the sketch origin'):
            sk.point(1.0 * inch, 1.0 * inch, name='origin')
        with pytest.raises(ValueError, match='reserved for the sketch origin'):
            sk.point(1.0 * inch, 1.0 * inch, name='sk.origin')
        assert list(sk._points) == list(sk._points.keys())
        assert 'origin' not in list(sk._points)
        assert 'origin' not in sk._points.keys()
        assert 'origin' in sk._points
        assert sk.origin in sk._points.values()
        with pytest.raises(ValueError, match='name fallback is refused'):
            sk._points['origin']
        with pytest.raises(ValueError, match='name fallback is refused'):
            sk.get_entity('origin')

    def test_the_origin_is_a_quantity_typed_zero_in_the_ambient_unit(
            self, sk, sk_mm):
        """What ``_make_origin``'s comment is actually about.

        The origin is built with ``Q_(0.0, self._units.length)`` rather
        than a bare ``0.0``, because ``SketchPoint`` refuses a float under
        the strict-units policy — so this is the one construction in the
        class that has to reach for the registry itself. The method used
        to re-import ``Q_`` locally on top of the module-level import,
        which is the F811 this pins the removal of: ``kenforma.units``
        binds ``Q_`` once at import and never rebinds it, so the local
        import could only ever have resolved to the same object.

        Asserted through the ambient unit rather than the value, because
        a millimetre sketch and an inch sketch both read 0.0 and only the
        unit distinguishes them.
        """
        for sketch, unit in ((sk, inch), (sk_mm, mm)):
            x = sketch.origin.x_display
            assert isinstance(x, pint.Quantity)
            assert x.units == unit
            assert x.magnitude == pytest.approx(0.0)

    def test_plane(self, sk):
        assert sk.plane == SketchPlane.XY

    def test_name(self):
        sk = Sketch(name='my_bracket')
        assert sk.name == 'my_bracket'

    def test_default_plane(self):
        sk = Sketch()
        assert sk.plane == SketchPlane.XY

    def test_entities_list(self, sk):
        A = sk.point(0.0*inch, 0.0*inch, name='A')
        B = sk.point(1.0*inch, 0.0*inch, name='B')
        L = sk.line(A, B, name='L1')
        # origin + A + B + L1
        assert A in sk.entities
        assert B in sk.entities
        assert L in sk.entities

    def test_n_entities(self, sk):
        sk.point(0.0*inch, 0.0*inch, name='A')
        sk.point(1.0*inch, 0.0*inch, name='B')
        # origin counts too
        assert sk.n_entities == 3

    def test_get_entity(self, sk):
        A = sk.point(0.0*inch, 0.0*inch, name='A')
        found = sk.get_entity('A')
        assert found is A

    def test_get_entity_missing(self, sk):
        assert sk.get_entity('NOTEXIST') is None

    def test_degrees_of_freedom_empty(self, sk):
        """Fresh sketch with just origin: 2 DOF for origin point, 0 constraints."""
        dof = sk.degrees_of_freedom()
        # origin point = 2 DOF
        assert dof == 2

    def test_degrees_of_freedom_constrained(self, sk):
        """Adding constraints reduces DOF."""
        A  = sk.point(0.0*inch, 0.0*inch, name='A')
        B  = sk.point(6.0*inch, 0.0*inch, name='B')
        L1 = sk.line(A, B, name='L1')
        dof_before = sk.degrees_of_freedom()
        sk.constrain(sk.coincident(A, sk.origin))
        sk.constrain(sk.length(L1) == 6.0*inch)
        dof_after = sk.degrees_of_freedom()
        assert dof_after < dof_before

    def test_constraints_accumulated(self, sk):
        A  = sk.point(0.0*inch, 0.0*inch, name='A')
        B  = sk.point(6.0*inch, 0.0*inch, name='B')
        L1 = sk.line(A, B, name='L1')
        sk.constrain(
            sk.coincident(A, sk.origin),
            sk.length(L1) == 6.0*inch,
        )
        assert sk.n_constraints == 2

    def test_constrain_returns_self(self, sk):
        A  = sk.point(0.0*inch, 0.0*inch, name='A')
        result = sk.constrain(sk.fixed_point(A))
        assert result is sk

    def test_constrain_wrong_type_raises(self, sk):
        with pytest.raises(TypeError, match="ConstraintExpr"):
            sk.constrain("not a constraint")

    def test_constraint_equality_syntax(self, sk):
        """sk.length(L) == 6.0 returns ConstraintExpr with rhs set."""
        A  = sk.point(0.0*inch, 0.0*inch, name='A')
        B  = sk.point(6.0*inch, 0.0*inch, name='B')
        L1 = sk.line(A, B, name='L1')
        expr = sk.length(L1) == 6.0
        assert isinstance(expr, ConstraintExpr)
        assert expr.rhs == 6.0

    def test_all_constraint_kinds(self, sk):
        """All constraint factories return ConstraintExpr."""
        A  = sk.point(0.0*inch, 0.0*inch, name='A')
        B  = sk.point(6.0*inch, 0.0*inch, name='B')
        L1 = sk.line(A, B, name='L1')
        L2 = sk.line(A, B, name='L2')
        O  = sk.point(3.0*inch, 3.0*inch, name='O')
        C1 = sk.circle(O, radius=1.0*inch, name='C1')

        assert isinstance(sk.coincident(A, B), ConstraintExpr)
        assert isinstance(sk.parallel(L1, L2), ConstraintExpr)
        assert isinstance(sk.collinear(L1, L2), ConstraintExpr)
        assert isinstance(sk.perpendicular(L1, L2), ConstraintExpr)
        assert isinstance(sk.tangent(C1, L1), ConstraintExpr)
        assert isinstance(sk.horizontal(L1), ConstraintExpr)
        assert isinstance(sk.vertical(L1), ConstraintExpr)
        assert isinstance(sk.symmetric(A, B, about=L1), ConstraintExpr)
        assert isinstance(sk.concentric(C1, C1), ConstraintExpr)
        assert isinstance(sk.length(L1), ConstraintExpr)
        assert isinstance(sk.distance(A, B), ConstraintExpr)
        assert isinstance(sk.angle(L1), ConstraintExpr)
        assert isinstance(sk.radius(C1), ConstraintExpr)
        assert isinstance(sk.equal(L1, L2), ConstraintExpr)
        assert isinstance(sk.merge(A, B), ConstraintExpr)
        assert isinstance(sk.equal_curve_length(L1, L2), ConstraintExpr)
        spline = sk.curve_points(
            [(6.0 * inch, 0.0 * inch),
             (7.0 * inch, 0.0 * inch),
             (8.0 * inch, 0.0 * inch)],
            name='S1',
        )
        assert isinstance(sk.curvature(spline, L1), ConstraintExpr)
        assert isinstance(sk.fixed_point(A), ConstraintExpr)
        assert isinstance(sk.midpoint(A, L1), ConstraintExpr)
        assert isinstance(sk.on_curve(A, C1), ConstraintExpr)
        from kenforma.geometry.model_curve import ModelCurve
        z_line = ModelCurve(
            kind='line', identifier='z',
            start=(0.0, 0.0, -0.01), end=(0.0, 0.0, 0.01),
        )
        assert isinstance(sk.pierce(A, z_line), ConstraintExpr)
        assert isinstance(sk.above(A, B), ConstraintExpr)
        assert isinstance(sk.left_of(A, B), ConstraintExpr)
        gap = sk.above(A, B, 0.375 * inch)
        assert isinstance(gap, ConstraintExpr)
        assert gap.value is not None
        assert isinstance(sk.taller(L1, L2), ConstraintExpr)
        delta = sk.taller(L1, L2, 0.375 * inch)
        assert isinstance(delta, ConstraintExpr)
        assert delta.value is not None
        assert isinstance(sk.inside(C1, C1), ConstraintExpr)
        clearance = sk.inside(C1, C1, 0.25 * inch)
        assert isinstance(clearance, ConstraintExpr)
        assert clearance.value is not None
        assert isinstance(sk.centered(C1, C1), ConstraintExpr)
        with pytest.raises(TypeError, match='size-distance is not invented'):
            sk.centered(C1, C1, 0.375 * inch)

    def test_summary(self, sk):
        sk.point(0.0*inch, 0.0*inch, name='A')
        sk.point(6.0*inch, 0.0*inch, name='B')
        s = sk.summary()
        assert 'Sketch' in s
        assert 'Points' in s

    def test_to_dict(self, sk):
        sk.point(0.0*inch, 0.0*inch, name='A')
        d = sk.to_dict()
        assert d['name']  == 'sketch'
        assert d['plane'] == 'XY'
        assert 'entities' in d

    def test_repr(self, sk):
        r = repr(sk)
        assert 'Sketch' in r
        assert 'XY' in r

    def test_xz_plane(self, units_inch, registry):
        sk = Sketch(plane=SketchPlane.XZ, units=units_inch, registry=registry)
        assert sk.plane == SketchPlane.XZ

    def test_yz_plane(self, units_inch, registry):
        sk = Sketch(plane=SketchPlane.YZ, units=units_inch, registry=registry)
        assert sk.plane == SketchPlane.YZ


# ── Integration: Bracket sketch ───────────────────────────────────────────────

class TestBracketSketchIntegration:
    """
    Simulate building a complete bracket sketch end to end.
    Verifies that the full entity + color + constraint pipeline works.
    """

    def test_full_bracket_sketch(self):
        units = UnitSystem(length=inch, angle=degree)
        reg   = ColorRegistry(palette=Palette.PLASMA)
        sk    = Sketch(plane=SketchPlane.XY, units=units, registry=reg)

        # Define corners
        A = sk.point(0.0*inch, 0.0*inch, name='A')
        B = sk.point(6.0*inch, 0.0*inch, name='B')
        C = sk.point(6.0*inch, 4.0*inch, name='C')
        D = sk.point(0.0*inch, 4.0*inch, name='D')

        # Define edges
        L1 = sk.line(A, B, name='L1')
        L2 = sk.line(B, C, name='L2')
        L3 = sk.line(C, D, name='L3')
        L4 = sk.line(D, A, name='L4')

        # Add hole
        O_hole = sk.point(3.0*inch, 2.0*inch, name='O_hole')
        sk.circle(O_hole, radius=0.5*inch, name='C1')

        # Add centerline
        CL = sk.construction(
            sk.line(
                sk.point(3.0*inch, 0.0*inch, name='CL_bot'),
                sk.point(3.0*inch, 4.0*inch, name='CL_top'),
                name='CL_line',
            ),
            name='CL1'
        )

        # Constraints
        sk.constrain(
            sk.coincident(A, sk.origin),
            sk.horizontal(L1),
            sk.horizontal(L3),
            sk.vertical(L2),
            sk.vertical(L4),
            sk.length(L1) == 6.0,
            sk.length(L2) == 4.0,
            sk.on_curve(O_hole, CL),
        )

        # Verify structure — count: origin + A,B,C,D + L1,L2,L3,L4
        #   + O_hole + C1 + CL_bot + CL_top + CL_line + CL1 = 15
        assert sk.n_entities == 15
        assert sk.n_constraints == 8

        # Verify colors
        # Points are plasma
        cA = reg.get_color('A', EntityType.POINT)
        cB = reg.get_color('B', EntityType.POINT)
        # A (index 1 since origin is index 0) and B (index 2) should be different
        assert cA != cB

        # Lines are bone (grayscale)
        cL1 = reg.get_color('L1', EntityType.LINE)
        assert abs(cL1.r - cL1.b) < 0.15  # bone is near-grayscale

        # Construction is dashed
        assert CL.style.dashed

        # DOF should be reasonable
        dof = sk.degrees_of_freedom()
        # After 8 constraints on a sketch with ~14 points × 2 + 1 circle = 29 raw DOF
        # DOF should be reduced
        assert dof < 30

    def test_nozzle_profile_sketch(self):
        """
        Equation-driven nozzle profile — the aerospace use case.
        """
        units = UnitSystem(length=inch, angle=degree)
        reg   = ColorRegistry()
        sk    = Sketch(plane=SketchPlane.XZ, units=units, registry=reg)

        # Throat and exit conditions
        r_throat = 1.0    # inch
        r_exit   = 3.0    # inch
        length   = 8.0    # inch

        # Parabolic contour
        def nozzle_x(t):
            return t * length

        def nozzle_y(t):
            return r_throat + (r_exit - r_throat) * t**2

        profile = sk.curve_parametric(
            x = nozzle_x,
            y = nozzle_y,
            t = (0.0, 1.0),
            n = 256,
            name = 'nozzle_contour',
        )

        # Centerline (axis of revolution)
        cl_start = sk.point(0.0*inch, 0.0*inch, name='CL_start')
        cl_end   = sk.point(length*inch, 0.0*inch, name='CL_end')
        CL       = sk.construction(
            sk.line(cl_start, cl_end, name='CL_line'),
            name = 'centerline'
        )

        # Constraints
        sk.constrain(
            sk.coincident(cl_start, sk.origin),
            sk.horizontal(CL.underlying),
        )

        # Verify
        pts = profile.evaluate()
        assert pts.shape == (256, 2)

        # Throat point (t=0): x≈0, y≈r_throat in SI
        assert pts[0, 0] == pytest.approx(0.0, abs=1e-6)
        assert pts[0, 1] == pytest.approx(r_throat * 0.0254, rel=1e-4)

        # Exit point (t=1): x=length, y=r_exit in SI
        assert pts[-1, 0] == pytest.approx(length * 0.0254, rel=1e-4)
        assert pts[-1, 1] == pytest.approx(r_exit * 0.0254, rel=1e-4)

        # Construction is dashed
        assert CL.style.dashed


# ── KR-A B2 / B3: origin is a kernel datum, not only a UI one ───────────────


class TestOriginKernelPins:
    """Qt-free pins for the sketch origin as a solver-held identity.

    B2: ``sk.fixed_point(sk.origin)`` is a Kenforma refusal, not a
    constraint. B3: identity at (0, 0), coincident DOF −2, conflict
    cases, and generated-code save/reload binds ``sk.origin`` by
    identity with no name fallback (#3235). A user point named
    origin — the UI emit ``sk._points['origin']`` — is refused on
    reload, as is ``get_entity('origin')``.
    """

    def test_fixed_point_refuses_the_origin(self, sk):
        with pytest.raises(ValueError, match='cannot be fixed') as raised:
            sk.fixed_point(sk.origin)
        assert str(raised.value) == Sketch.ORIGIN_FIXED_REFUSAL
        A = sk.point(1.0 * inch, 0.0 * inch, name='A')
        assert isinstance(sk.fixed_point(A), ConstraintExpr)
        with pytest.raises(ValueError, match='cannot be fixed'):
            sk.constrain(ConstraintExpr(kind='fixed_point', lhs=sk.origin))
        assert sk.n_constraints == 0

    def test_origin_keeps_identity_at_zero_after_solve(self, sk):
        origin = sk.origin
        A = sk.point(2.0 * inch, 1.0 * inch, name='A')
        sk.constrain(sk.coincident(A, sk.origin))
        result = ConstraintSolver().solve(sk)
        assert sk.origin is origin
        assert sk.origin in sk._points.values()
        with pytest.raises(ValueError, match='name fallback is refused'):
            sk._points['origin']
        assert sk.is_origin(origin)
        assert not sk.is_origin(A)
        assert sk.origin.x == pytest.approx(0.0)
        assert sk.origin.y == pytest.approx(0.0)
        ox, oy = result.positions['origin']
        assert ox == pytest.approx(0.0)
        assert oy == pytest.approx(0.0)

    def test_coincident_to_origin_drops_total_dof_by_two(self, sk):
        A = sk.point(2.0 * inch, 1.0 * inch, name='A')
        before = entity_dof(sk)
        sk.constrain(sk.coincident(A, sk.origin))
        after = entity_dof(sk)
        result = ConstraintSolver().solve(sk)
        assert result.converged, result.summary()
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-6)
        assert ay == pytest.approx(0.0, abs=1e-6)
        assert after.total_dof == before.total_dof - 2

    def test_origin_coincident_with_a_point_fixed_elsewhere_is_a_conflict(
            self, sk):
        A = sk.point(1.0 * inch, 1.0 * inch, name='A')
        sk.constrain(sk.fixed_point(A), sk.coincident(A, sk.origin))
        report = entity_dof(sk)
        result = ConstraintSolver().solve(sk)
        assert report.status is ConstraintSystemStatus.OVERCONSTRAINED
        assert any(finding.code == 'conflicting' for finding in report.findings)
        assert result.status is SolveStatus.OVERCONSTRAINED
        assert result.converged is False
        assert sk.origin.x == pytest.approx(0.0)
        assert sk.origin.y == pytest.approx(0.0)
        ox, oy = result.positions['origin']
        assert ox == pytest.approx(0.0)
        assert oy == pytest.approx(0.0)

    def test_two_origin_coincidents_pulled_apart_is_a_conflict(self, sk):
        A = sk.point(1.0 * inch, 0.0 * inch, name='A')
        B = sk.point(2.0 * inch, 0.0 * inch, name='B')
        sk.constrain(
            sk.coincident(A, sk.origin),
            sk.coincident(B, sk.origin),
            sk.distance(A, B) == 1.0 * inch,
        )
        report = entity_dof(sk)
        result = ConstraintSolver().solve(sk)
        assert report.status is ConstraintSystemStatus.OVERCONSTRAINED
        assert any(finding.code == 'conflicting' for finding in report.findings)
        assert result.status is SolveStatus.OVERCONSTRAINED
        assert result.converged is False
        assert sk.origin.x == pytest.approx(0.0)
        assert sk.origin.y == pytest.approx(0.0)
        ox, oy = result.positions['origin']
        assert ox == pytest.approx(0.0)
        assert oy == pytest.approx(0.0)

    def test_save_reload_rebinds_origin_by_identity(self, tmp_path):
        source = textwrap.dedent('''
            from kenforma.units import UnitSystem, mm
            from kenforma.part import Part
            part = Part(name='bind', units=UnitSystem('mm', 'degree'))
            @part.sketch(part.XY_plane, name='profile')
            def profile(sk):
                A = sk.point(10 * mm, 4 * mm, name='A')
                sk.constrain(sk.coincident(A, sk.origin))
                return sk
            profile()
        ''').strip() + '\n'
        path = tmp_path / 'origin_bind.kenforma'
        path.write_text(source, encoding='utf-8')
        namespace = execute_kenforma_source(
            path.read_text(encoding='utf-8'), filename=str(path),
        )
        sketch = namespace['part'].get_feature('profile').params['sketch']
        expr = sketch.constraints[0]
        assert expr.kind == 'coincident'
        assert expr.rhs is sketch.origin or expr.lhs is sketch.origin
        operand = expr.rhs if expr.rhs is sketch.origin else expr.lhs
        assert sketch.bind_origin(operand) is sketch.origin
        assert sketch.bind_origin('sk.origin') is sketch.origin

        reloaded = execute_kenforma_source(
            path.read_text(encoding='utf-8'), filename=str(path),
        )
        again = reloaded['part'].get_feature('profile').params['sketch']
        expr2 = again.constraints[0]
        assert expr2.rhs is again.origin or expr2.lhs is again.origin
        assert again.bind_origin('sk.origin') is again.origin
        assert again.origin in again._points.values()
        with pytest.raises(ValueError, match='name fallback is refused') as raised:
            again.bind_origin('origin')
        assert str(raised.value) == Sketch.ORIGIN_BIND_REFUSAL
        with pytest.raises(ValueError, match='name fallback is refused'):
            again.bind_origin("sk._points['origin']")
        with pytest.raises(ValueError, match='name fallback is refused'):
            again._points['origin']
        with pytest.raises(ValueError, match='name fallback is refused'):
            again.get_entity('origin')
        with pytest.raises(ValueError, match='name fallback is refused'):
            again.bind_origin(again.get_entity('A'))

    def test_save_reload_refuses_a_user_point_named_origin(self, tmp_path):
        """UI emit of a user overlay named origin is ``sk._points['origin']``.

        Reload must not bind that write, or ``get_entity('origin')``,
        to the datum (#3235). The datum binds only as ``sk.origin``.
        """
        source = textwrap.dedent('''
            from kenforma.units import UnitSystem, mm
            from kenforma.part import Part
            part = Part(name='bind', units=UnitSystem('mm', 'degree'))
            @part.sketch(part.XY_plane, name='profile')
            def profile(sk):
                A = sk.point(10 * mm, 4 * mm, name='A')
                sk.constrain(sk.coincident(A, sk._points['origin']))
                return sk
            profile()
        ''').strip() + '\n'
        path = tmp_path / 'user_origin.kenforma'
        path.write_text(source, encoding='utf-8')
        with pytest.raises(ValueError, match='name fallback is refused') as raised:
            execute_kenforma_source(
                path.read_text(encoding='utf-8'), filename=str(path),
            )
        assert str(raised.value) == Sketch.ORIGIN_BIND_REFUSAL

        get_entity_source = source.replace(
            "sk._points['origin']", "sk.get_entity('origin')",
        )
        with pytest.raises(ValueError, match='name fallback is refused') as raised:
            execute_kenforma_source(get_entity_source, filename=str(path))
        assert str(raised.value) == Sketch.ORIGIN_BIND_REFUSAL

        get_source = source.replace(
            "sk._points['origin']", "sk._points.get('origin')",
        )
        with pytest.raises(ValueError, match='name fallback is refused') as raised:
            execute_kenforma_source(get_source, filename=str(path))
        assert str(raised.value) == Sketch.ORIGIN_BIND_REFUSAL

    def test_user_point_enumeration_omits_the_origin(self, sk):
        """User-facing names omit the datum; identity still binds.

        Hardware 38260564676 failed when ``len(_points)`` counted
        the origin and ``set(_points)`` did not. Enumeration,
        auto-name, and example round-trips must not count the
        datum (KR-A / round 5).
        """
        assert list(sk._points) == []
        assert list(sk._points.keys()) == []
        assert set(sk._points) == set()
        assert len(sk._points) == 0
        assert len(sk._points) == len(set(sk._points))
        assert 'origin' in sk._points
        assert sk.origin in sk._points.values()
        assert ('origin', sk.origin) in sk._points.items()
        A = sk.point(1.0 * inch, 0.0 * inch, name='A')
        auto = sk.point(2.0 * inch, 0.0 * inch)
        assert auto.name == 'P0'
        assert auto.name not in ('origin', 'sk.origin')
        assert set(sk._points) == {'A', 'P0'}
        assert len(sk._points) == 2
        assert len(sk._points) == len(set(sk._points))
        assert 'origin' not in set(sk._points)
        assert 'origin' in sk._points
        assert A in sk._points.values() and auto in sk._points.values()
        assert sk.origin in sk._points.values()
        assert sk.degrees_of_freedom() == 2 * len(sk._points.values())

    def test_points_name_accessors_refuse_the_origin(self, sk):
        """``.get`` / ``setdefault`` / ``pop`` / ``dict()`` are not a bind."""
        A = sk.point(1.0 * inch, 0.0 * inch, name='A')
        assert sk._points.get('A') is A
        assert sk._points.setdefault('A', None) is A
        assert 'origin' in sk._points
        assert sk.origin in sk._points.values()
        assert list(sk._points) == list(sk._points.keys())
        assert 'origin' not in list(sk._points)
        assert 'origin' not in sk._points.keys()
        assert 'origin' not in dict(sk._points)
        assert len(sk._points) == 1
        assert len(sk._points) == len(set(sk._points))
        with pytest.raises(ValueError, match='name fallback is refused') as raised:
            sk._points.get('origin')
        assert str(raised.value) == Sketch.ORIGIN_BIND_REFUSAL
        with pytest.raises(ValueError, match='name fallback is refused'):
            sk._points.setdefault('origin', None)
        with pytest.raises(ValueError, match='name fallback is refused'):
            sk._points.pop('origin')
        with pytest.raises(ValueError, match='name fallback is refused'):
            del sk._points['origin']
        assert sk._points.pop('A') is A
        assert 'A' not in sk._points
        assert sk.origin in sk._points.values()
