"""AIDL solve consume.

``solve_aidl`` parses ``emit_aidl`` (ast only — no ``exec``) and runs
``ConstraintSolver``. These tests are the consume paths: an authored
Length, Angle, Fixed, Distance, Concentric, Radius, sketch hinge, or
assembly placement moves free geometry, including a drawing child.

Split from ``tests/test_aidl_solve.py`` (SG3a-S3). Sketch-residual
honesty is ``tests/test_aidl_solve_honesty.py``. Assembly mates are
``tests/test_aidl_solve_mates.py``. Comparative mates (size, containment,
full-side, face alignment, width/height/depth) are
``tests/test_aidl_solve_compare.py``.
"""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from kenforma.assembly import Assembly, PartInstance
from kenforma.color import ColorRegistry
from kenforma.drawing.document import Drawing, PartRef
from kenforma.drawing.sheet import Sheet
from kenforma.part import Material, Part
from kenforma.sketch import ConstraintExpr, Sketch, SketchPlane
from kenforma.solver import (
    ConstraintSolver,
    SolveResult,
    assembly_from_aidl,
    emit_aidl,
    parse_aidl,
    sketch_from_aidl,
    solve_aidl,
)
from kenforma.units import UnitSystem, degree, inch, mm

from .aidl_solve_fixtures import (
    INCH_SI,
    _sketch,
    _length_off_target,
    _distance_off_target,
    _concentric_off_target,
    _radius_off_target,
    _unary_angle_off_target,
    _two_line_angle_off_target,
    _length_mm,
    _disjoint_lengths,
    _heading_deg,
    _flush_above_from_mates,
    _stack_above_from_mates,
    _stack_left_of_from_mates,
    _stack_in_front_from_mates,
    _left_of_from_mates,
    _in_front_from_mates,
    _taller_from_mates,
    _wider_from_mates,
    _inside_from_mates,
    _centered_from_mates,
    _wrap_as_drawing,
    _sheet_drawing,
)

class TestSolveLength:
    """Named first consume: Length through ConstraintSolver."""

    def test_length_moves_the_free_end(self):
        sk = _length_off_target()
        text = emit_aidl(sk)
        assert 'AddConstraint(Length(L, 5.0 * inch))' in text
        native = ConstraintSolver().solve(sk)
        result = solve_aidl(text)
        assert result.positions['B'][0] == pytest.approx(
            native.positions['B'][0], rel=1e-12)
        ax, ay = result.positions['A']
        bx, by = result.positions['B']
        assert abs(bx - ax) == pytest.approx(5.0 * INCH_SI, rel=1e-3)
        assert ay == pytest.approx(by, abs=1e-6)

    def test_length_mm(self):
        sk = _length_mm()
        text = emit_aidl(sk)
        assert '25.0 * mm' in text
        assert 'inch' not in text
        native = ConstraintSolver().solve(sk)
        result = solve_aidl(text)
        assert result.positions['B'][0] == pytest.approx(
            native.positions['B'][0], rel=1e-12)
        ax, _ = result.positions['A']
        bx, _ = result.positions['B']
        assert abs(bx - ax) == pytest.approx(0.025, abs=2e-4)

    def test_disjoint_structure_lengths_flatten_and_solve(self):
        text = emit_aidl(_disjoint_lengths())
        assert 'g0 = Structure("g0")' in text
        assert 'g1 = Structure("g1")' in text
        result = solve_aidl(text)
        assert result.converged, result.summary()
        ax, _ = result.positions['A']
        bx, _ = result.positions['B']
        cx, _ = result.positions['C']
        dx, _ = result.positions['D']
        assert abs(bx - ax) == pytest.approx(5.0 * INCH_SI, rel=1e-4)
        assert abs(dx - cx) == pytest.approx(3.0 * INCH_SI, rel=1e-4)

class TestSolveAngle:
    """Named first consume: Angle through ConstraintSolver."""

    def test_unary_angle_from_plus_x(self):
        text = emit_aidl(_unary_angle_off_target())
        assert 'AddConstraint(Angle(L, 30.0 * degree))' in text
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert _heading_deg(result, 'A', 'B') == pytest.approx(30.0, abs=0.5)

    def test_two_line_angle(self):
        text = emit_aidl(_two_line_angle_off_target())
        assert 'AddConstraint(Angle(L1, L2, 45.0 * degree))' in text
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert _heading_deg(result, 'C', 'D') == pytest.approx(45.0, abs=0.5)

class TestSolveFixed:
    """Named first consume: Fixed through ConstraintSolver."""

    def test_authored_fixed_pins_the_point(self):
        """Unary Fixed + Length: A stays; B moves. Do not invent Geometry."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 0.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Fixed(A))\n'
            'AddConstraint(Horizontal(L))\n'
            'AddConstraint(Length(L, 5.0 * inch))\n'
        )
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'Fixed' in w and 'emit-only' in w for w in result.warnings)
        assert not any(
            'sketch Fixed' in w and 'AABB' in w for w in result.warnings)
        ax, ay = result.positions['A']
        bx, by = result.positions['B']
        assert ax == pytest.approx(0.0, abs=1e-6)
        assert ay == pytest.approx(0.0, abs=1e-6)
        assert abs(bx - ax) == pytest.approx(5.0 * INCH_SI, rel=1e-3)
        assert ay == pytest.approx(by, abs=1e-6)

    def test_geometry_fixed_still_consumes(self):
        """#712 Geometry ``fixed=`` still consumes; AddConstraint(Fixed) is not invented."""
        sk = _length_off_target()
        text = emit_aidl(sk)
        assert 'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n' in text
        assert 'AddConstraint(Fixed' not in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()
        ax, ay = result.positions['A']
        bx, by = result.positions['B']
        assert ax == pytest.approx(0.0, abs=1e-6)
        assert ay == pytest.approx(0.0, abs=1e-6)
        assert abs(bx - ax) == pytest.approx(5.0 * INCH_SI, rel=1e-3)

class TestSolveDistance:
    """Named first consume: Distance through ConstraintSolver."""

    def test_authored_distance_moves_the_free_end(self):
        """Two-point Distance + Horizontal: A stays; B moves. Do not invent Length."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((2.0 * inch, 0.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Horizontal(L))\n'
            'AddConstraint(Distance(A, B, 5.0 * inch))\n'
        )
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'Distance' in w and 'emit-only' in w for w in result.warnings)
        assert not any(
            'sketch Distance' in w and 'AABB' in w for w in result.warnings)
        ax, ay = result.positions['A']
        bx, by = result.positions['B']
        assert ax == pytest.approx(0.0, abs=1e-6)
        assert ay == pytest.approx(0.0, abs=1e-6)
        assert abs(bx - ax) == pytest.approx(5.0 * INCH_SI, rel=1e-3)
        assert ay == pytest.approx(by, abs=1e-6)

    def test_equation_distance_still_consumes(self):
        """#672 Equation(Distance) emit still consumes; AddConstraint(Distance) is not invented."""
        sk = _distance_off_target()
        text = emit_aidl(sk)
        assert 'AddConstraint(Equation(Distance(A, B) == 5.0 * inch))\n' in text
        assert 'AddConstraint(Distance' not in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()
        ax, ay = result.positions['A']
        bx, by = result.positions['B']
        assert ax == pytest.approx(0.0, abs=1e-6)
        assert ay == pytest.approx(0.0, abs=1e-6)
        assert abs(bx - ax) == pytest.approx(5.0 * INCH_SI, rel=1e-3)
        assert ay == pytest.approx(by, abs=1e-6)

class TestSolveConcentric:
    """Named first consume: Concentric through ConstraintSolver."""

    def test_authored_concentric_moves_the_free_centre(self):
        """Two-circle Concentric: O stays; P moves. Do not invent Coincident."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((3.0 * inch, 2.0 * inch))\n'
            'C1 = Circle(O, 1.0 * inch)\n'
            'C2 = Circle(P, 2.0 * inch)\n'
            'AddConstraint(Concentric(C1, C2))\n'
        )
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'Concentric' in w and 'emit-only' in w for w in result.warnings)
        assert not any(
            'sketch Concentric' in w and 'AABB' in w for w in result.warnings)
        ox, oy = result.positions['O']
        px, py = result.positions['P']
        assert ox == pytest.approx(0.0, abs=1e-6)
        assert oy == pytest.approx(0.0, abs=1e-6)
        assert px == pytest.approx(ox, abs=1e-6)
        assert py == pytest.approx(oy, abs=1e-6)
        assert px != pytest.approx(3.0 * INCH_SI, abs=1e-3)

    def test_coincident_centres_emit_still_consumes(self):
        """#706 centre-Coincident emit still consumes; AddConstraint(Concentric) is not invented."""
        sk = _concentric_off_target()
        text = emit_aidl(sk)
        assert 'AddConstraint(Coincident(O, P))\n' in text
        assert 'Concentric' not in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()
        ox, oy = result.positions['O']
        px, py = result.positions['P']
        assert px == pytest.approx(ox, abs=1e-6)
        assert py == pytest.approx(oy, abs=1e-6)

class TestSolveRadius:
    """Named first consume: Radius through ConstraintSolver."""

    def test_authored_radius_moves_the_free_spoke(self):
        """Unary circle Radius: O stays; P moves to r. Do not invent Diameter."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((1.0 * inch, 0.0 * inch))\n'
            'C = Circle(O, 1.0 * inch)\n'
            'L = Line(O, P)\n'
            'AddConstraint(Horizontal(L))\n'
            'AddConstraint(Coincident(P, C))\n'
            'AddConstraint(Radius(C, 2.0 * inch))\n'
        )
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'Radius' in w and 'emit-only' in w for w in result.warnings)
        assert not any(
            'sketch Radius' in w and 'AABB' in w for w in result.warnings)
        ox, oy = result.positions['O']
        px, py = result.positions['P']
        assert ox == pytest.approx(0.0, abs=1e-6)
        assert oy == pytest.approx(0.0, abs=1e-6)
        assert px == pytest.approx(2.0 * INCH_SI, rel=1e-3)
        assert py == pytest.approx(0.0, abs=1e-6)
        assert px != pytest.approx(1.0 * INCH_SI, abs=1e-4)

    def test_diameter_emit_still_consumes(self):
        """#712 Diameter emit still consumes; AddConstraint(Radius) is not invented."""
        sk = _radius_off_target()
        text = emit_aidl(sk)
        assert 'AddConstraint(Diameter(C, 4.0 * inch))\n' in text
        assert 'AddConstraint(Radius' not in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()
        px, py = result.positions['P']
        assert px == pytest.approx(2.0 * INCH_SI, rel=1e-3)
        assert py == pytest.approx(0.0, abs=1e-6)

class TestSolveHonestScope:
    """Emit still does not solve. Size/combo kinds are not faked."""

    def test_emit_does_not_solve_length(self):
        sk = _length_off_target()
        assert getattr(sk, '_system_status', None) is None
        text = emit_aidl(sk)
        assert getattr(sk, '_system_status', None) is None
        bx = next(e.x for e in sk.entities if getattr(e, 'name', None) == 'B')
        assert float(bx) == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert 'Length(L, 5.0 * inch)' in text

    def test_sketch_centered_third_arg_is_skipped(self):
        """Sketch Centered is midplane equality — refuse the third arg."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((2.0 * inch, 1.0 * inch))\n'
            'inner = Circle(P, 0.5 * inch)\n'
            'outer = Circle(O, 2.0 * inch)\n'
            'AddConstraint(Centered(inner, outer, 1.0 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'sketch Centered' in w and 'not invented' in w
            for w in result.warnings
        )
        px, py = result.positions['P']
        assert px == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert py == pytest.approx(1.0 * INCH_SI, rel=1e-9)

    def test_already_above_stays_put(self):
        """Satisfied hinge is inactive — consume does not invent a gap."""
        sk = _sketch()
        a = sk.point(0.0 * inch, 4.0 * inch, name='A')
        b = sk.point(0.0 * inch, 0.0 * inch, name='B')
        sk.constrain(sk.above(a, b))
        text = emit_aidl(sk)
        assert 'AddConstraint(Above(A, B))' in text
        result = solve_aidl(text)
        assert not any('emit-only' in w for w in result.warnings)
        ax, ay = result.positions['A']
        bx, by = result.positions['B']
        assert ay == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(0.0, abs=1e-12)
        assert ax == pytest.approx(bx, abs=1e-12)

    def test_above_moves_the_free_point(self):
        """A starts below B; consume must raise A so ``ay ≥ by``."""
        sk = _sketch()
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(0.0 * inch, 4.0 * inch, name='B')
        sk.constrain(sk.fixed_point(b), sk.above(a, b))
        text = emit_aidl(sk)
        assert 'AddConstraint(Above(A, B))' in text
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any('Above' in w and 'emit-only' in w for w in result.warnings)
        _ax, ay = result.positions['A']
        _bx, by = result.positions['B']
        assert by == pytest.approx(4.0 * INCH_SI, abs=1e-6)
        assert ay >= by - 1e-6
        assert ay != pytest.approx(0.0, abs=1e-4)

    def test_left_of_moves_the_free_point(self):
        sk = _sketch()
        a = sk.point(4.0 * inch, 0.0 * inch, name='A')
        b = sk.point(0.0 * inch, 0.0 * inch, name='B')
        sk.constrain(sk.fixed_point(b), sk.left_of(a, b))
        text = emit_aidl(sk)
        assert 'AddConstraint(LeftOf(A, B))' in text
        result = solve_aidl(text)
        assert result.converged, result.summary()
        ax, _ay = result.positions['A']
        bx, _by = result.positions['B']
        assert bx == pytest.approx(0.0, abs=1e-6)
        assert ax <= bx + 1e-6
        assert ax != pytest.approx(4.0 * INCH_SI, abs=1e-4)

    def test_above_min_gap_moves_a_already_above(self):
        """A starts 0.1 in above B; two-arg would stay. Authored 0.375 in lifts A."""
        sk = _sketch()
        a = sk.point(0.0 * inch, 0.1 * inch, name='A')
        b = sk.point(0.0 * inch, 0.0 * inch, name='B')
        sk.constrain(sk.fixed_point(b), sk.above(a, b, 0.375 * inch))
        text = emit_aidl(sk)
        assert 'AddConstraint(Above(A, B, 0.375 * inch))' in text
        native = ConstraintSolver().solve(sk)
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any('Above' in w and 'emit-only' in w for w in result.warnings)
        assert not any('Assembly-only' in w for w in result.warnings)
        _ax, ay = result.positions['A']
        _bx, by = result.positions['B']
        assert by == pytest.approx(0.0, abs=1e-12)
        assert ay >= by + 0.375 * INCH_SI - 1e-6
        assert ay != pytest.approx(0.1 * INCH_SI, abs=1e-4)
        assert ay == pytest.approx(native.positions['A'][1], rel=1e-9)

    def test_left_of_min_gap_moves_a_already_left(self):
        sk = _sketch()
        a = sk.point(3.8 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 0.0 * inch, name='B')
        sk.constrain(sk.fixed_point(b), sk.left_of(a, b, 0.375 * inch))
        text = emit_aidl(sk)
        assert 'AddConstraint(LeftOf(A, B, 0.375 * inch))' in text
        result = solve_aidl(text)
        assert result.converged, result.summary()
        ax, _ay = result.positions['A']
        bx, _by = result.positions['B']
        assert bx == pytest.approx(4.0 * INCH_SI, abs=1e-6)
        assert ax <= bx - 0.375 * INCH_SI + 1e-6
        assert ax != pytest.approx(3.8 * INCH_SI, abs=1e-4)

    def test_two_arg_above_does_not_invent_a_sketch_gap(self):
        """Missing third argument is the flush hinge — A at 0.1 in stays."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.1 * inch))\n'
            'B = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'AddConstraint(Above(A, B))\n'
        )
        result = solve_aidl(text)
        assert not any('length Quantity' in w for w in result.warnings)
        _ax, ay = result.positions['A']
        assert ay == pytest.approx(0.1 * INCH_SI, rel=1e-9)

    def test_bare_number_sketch_gap_is_refused_not_invented(self):
        """A unitless third argument is not a length — refuse, do not flush."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.1 * inch))\n'
            'B = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'AddConstraint(Above(A, B, 0.375))\n'
        )
        result = solve_aidl(text)
        assert any('length Quantity' in w for w in result.warnings)
        _ax, ay = result.positions['A']
        assert ay == pytest.approx(0.1 * INCH_SI, rel=1e-9)

    def test_already_clearing_sketch_gap_stays_put(self):
        """Satisfied min-gap is inactive — consume does not invent a shrink."""
        sk = _sketch()
        a = sk.point(0.0 * inch, 4.0 * inch, name='A')
        b = sk.point(0.0 * inch, 0.0 * inch, name='B')
        sk.constrain(sk.above(a, b, 0.375 * inch))
        text = emit_aidl(sk)
        assert 'AddConstraint(Above(A, B, 0.375 * inch))' in text
        result = solve_aidl(text)
        _ax, ay = result.positions['A']
        assert ay == pytest.approx(4.0 * INCH_SI, rel=1e-9)

    def test_already_inside_stays_put(self):
        """Inside hinge is inactive when already contained."""
        sk = _sketch()
        a = sk.point(1.0 * inch, 0.0 * inch, name='A')
        b = sk.point(0.0 * inch, 0.0 * inch, name='B')
        inner = sk.circle(a, 0.5 * inch, name='inner')
        outer = sk.circle(b, 2.0 * inch, name='outer')
        spoke = sk.line(b, a, name='Spoke')
        sk.constrain(
            sk.horizontal(spoke),
            sk.inside(inner, outer),
        )
        text = emit_aidl(sk)
        assert 'AddConstraint(Inside(inner, outer))' in text
        result = solve_aidl(text)
        assert not any('Inside' in w and 'emit-only' in w for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(1.0 * INCH_SI, rel=1e-9)
        assert ay == pytest.approx(0.0, abs=1e-12)

    def test_centered_moves_the_offset_circle(self):
        """Inner starts off the host centre; consume must share it."""
        sk = _sketch()
        o = sk.point(0.0 * inch, 0.0 * inch, name='O')
        p = sk.point(2.0 * inch, 1.0 * inch, name='P')
        inner = sk.circle(p, 0.5 * inch, name='inner')
        outer = sk.circle(o, 2.0 * inch, name='outer')
        # Join the two clusters so emit stays flat (entity names).
        # Compositional Centered does not union SolveSpace groups.
        spoke = sk.line(o, p, name='Spoke')
        sk.constrain(
            sk.fixed_point(o),
            sk.centered(inner, outer),
        )
        text = emit_aidl(sk)
        assert 'AddConstraint(Centered(inner, outer))' in text
        assert spoke.name == 'Spoke'
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any('Centered' in w and 'emit-only' in w for w in result.warnings)
        px, py = result.positions['P']
        ox, oy = result.positions['O']
        assert ox == pytest.approx(0.0, abs=1e-6)
        assert oy == pytest.approx(0.0, abs=1e-6)
        assert px == pytest.approx(ox, abs=1e-6)
        assert py == pytest.approx(oy, abs=1e-6)
        assert px != pytest.approx(2.0 * INCH_SI, abs=1e-4)

    def test_taller_moves_the_short_line(self):
        sk = _sketch()
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(0.0 * inch, 1.0 * inch, name='B')
        c = sk.point(2.0 * inch, 0.0 * inch, name='C')
        d = sk.point(2.0 * inch, 4.0 * inch, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        # Join the two clusters so emit stays flat (entity names).
        # Compositional Taller does not union SolveSpace groups.
        join = sk.line(a, c, name='Join')
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(c),
            sk.fixed_point(d),
            sk.vertical(l1),
            sk.vertical(l2),
            sk.horizontal(join),
            sk.taller(l1, l2),
        )
        text = emit_aidl(sk)
        assert 'AddConstraint(Taller(L1, L2))' in text
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any('Taller' in w and 'emit-only' in w for w in result.warnings)
        _ax, ay = result.positions['A']
        _bx, by = result.positions['B']
        _cx, cy = result.positions['C']
        _dx, dy = result.positions['D']
        assert abs(dy - cy) == pytest.approx(4.0 * INCH_SI, abs=1e-6)
        assert abs(by - ay) >= abs(dy - cy) - 1e-6
        assert abs(by - ay) != pytest.approx(1.0 * INCH_SI, abs=1e-4)

    def test_taller_size_delta_moves_a_already_taller(self):
        """L1 starts 1.1 in; two-arg would stay. Authored 0.375 in grows it."""
        sk = _sketch()
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(0.0 * inch, 1.1 * inch, name='B')
        c = sk.point(2.0 * inch, 0.0 * inch, name='C')
        d = sk.point(2.0 * inch, 1.0 * inch, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        join = sk.line(a, c, name='Join')
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(c),
            sk.fixed_point(d),
            sk.vertical(l1),
            sk.vertical(l2),
            sk.horizontal(join),
            sk.taller(l1, l2, 0.375 * inch),
        )
        text = emit_aidl(sk)
        assert 'AddConstraint(Taller(L1, L2, 0.375 * inch))' in text
        native = ConstraintSolver().solve(sk)
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any('Taller' in w and 'emit-only' in w for w in result.warnings)
        assert not any('not invented' in w for w in result.warnings)
        _ax, ay = result.positions['A']
        _bx, by = result.positions['B']
        _cx, cy = result.positions['C']
        _dx, dy = result.positions['D']
        assert abs(dy - cy) == pytest.approx(1.0 * INCH_SI, abs=1e-6)
        assert abs(by - ay) >= abs(dy - cy) + 0.375 * INCH_SI - 1e-6
        assert abs(by - ay) != pytest.approx(1.1 * INCH_SI, abs=1e-4)
        assert by == pytest.approx(native.positions['B'][1], rel=1e-9)

    def test_two_arg_taller_does_not_invent_a_size(self):
        """Missing third argument is the flush size hinge — 1.1 in stays."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((0.0 * inch, 1.1 * inch))\n'
            'C = Point((2.0 * inch, 0.0 * inch), fixed=True)\n'
            'D = Point((2.0 * inch, 1.0 * inch), fixed=True)\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(C, D)\n'
            'AddConstraint(Vertical(L1))\n'
            'AddConstraint(Taller(L1, L2))\n'
        )
        result = solve_aidl(text)
        assert not any('length Quantity' in w for w in result.warnings)
        _bx, by = result.positions['B']
        assert by == pytest.approx(1.1 * INCH_SI, rel=1e-9)

    def test_bare_number_taller_delta_is_refused_not_invented(self):
        """A unitless third argument is not a length — refuse, do not flush."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((0.0 * inch, 1.1 * inch))\n'
            'C = Point((2.0 * inch, 0.0 * inch), fixed=True)\n'
            'D = Point((2.0 * inch, 1.0 * inch), fixed=True)\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(C, D)\n'
            'AddConstraint(Taller(L1, L2, 0.375))\n'
        )
        result = solve_aidl(text)
        assert any('length Quantity' in w for w in result.warnings)
        _bx, by = result.positions['B']
        assert by == pytest.approx(1.1 * INCH_SI, rel=1e-9)

    def test_inside_moves_the_outer_circle(self):
        sk = _sketch()
        o = sk.point(0.0 * inch, 0.0 * inch, name='O')
        p = sk.point(3.0 * inch, 0.0 * inch, name='P')
        inner = sk.circle(p, 0.5 * inch, name='inner')
        outer = sk.circle(o, 2.0 * inch, name='outer')
        spoke = sk.line(o, p, name='Spoke')
        sk.constrain(
            sk.fixed_point(o),
            sk.horizontal(spoke),
            sk.radius(inner) == 0.5 * inch,
            sk.radius(outer) == 2.0 * inch,
            sk.inside(inner, outer),
        )
        text = emit_aidl(sk)
        assert 'AddConstraint(Inside(inner, outer))' in text
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any('Inside' in w and 'emit-only' in w for w in result.warnings)
        px, py = result.positions['P']
        ox, oy = result.positions['O']
        d = math.hypot(px - ox, py - oy)
        assert d <= (2.0 - 0.5) * INCH_SI + 1e-6
        assert px != pytest.approx(3.0 * INCH_SI, abs=1e-4)

    def test_inside_clearance_moves_a_already_inside(self):
        """Inner starts 1.4 in out; two-arg would stay. Authored 0.375 in pulls in."""
        sk = _sketch()
        o = sk.point(0.0 * inch, 0.0 * inch, name='O')
        p = sk.point(1.4 * inch, 0.0 * inch, name='P')
        inner = sk.circle(p, 0.5 * inch, name='inner')
        outer = sk.circle(o, 2.0 * inch, name='outer')
        spoke = sk.line(o, p, name='Spoke')
        sk.constrain(
            sk.fixed_point(o),
            sk.horizontal(spoke),
            sk.radius(inner) == 0.5 * inch,
            sk.radius(outer) == 2.0 * inch,
            sk.inside(inner, outer, 0.375 * inch),
        )
        text = emit_aidl(sk)
        assert 'AddConstraint(Inside(inner, outer, 0.375 * inch))' in text
        native = ConstraintSolver().solve(sk)
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any('Inside' in w and 'emit-only' in w for w in result.warnings)
        px, py = result.positions['P']
        ox, oy = result.positions['O']
        d = math.hypot(px - ox, py - oy)
        assert d <= (2.0 - 0.5 - 0.375) * INCH_SI + 1e-6
        assert px != pytest.approx(1.4 * INCH_SI, abs=1e-4)
        assert px == pytest.approx(native.positions['P'][0], rel=1e-9)

    def test_sketch_from_aidl_still_refuses_assembly(self):
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Above(plate, bracket))\n'
        )
        with pytest.raises(ValueError, match='assembly_from_aidl'):
            sketch_from_aidl(text)
        shape = parse_aidl(text)
        assert shape['kind'] == 'Assembly'
        assert shape['constraints'] == [{
            'ctor': 'Above',
            'args': ['plate', 'bracket'],
        }]

    def test_import_is_rejected_not_executed(self):
        """parse_aidl / solve_aidl are ast-only — Import never runs."""
        with pytest.raises(ValueError, match='unexpected AIDL statement'):
            parse_aidl('import os\nSolid("x")\n')
        with pytest.raises(ValueError, match='unexpected AIDL'):
            solve_aidl('__import__("os")\n')

    def test_sketch_from_aidl_uses_parse_shape(self):
        text = emit_aidl(_length_off_target())
        sketch, skipped = sketch_from_aidl(text)
        assert skipped == []
        assert sketch.name == 'sketch'
        names = {e.name for e in sketch.entities}
        assert {'A', 'B', 'L'} <= names
        kinds = {expr.kind for expr in sketch.constraints}
        assert kinds == {'fixed_point', 'horizontal', 'length'}

class TestSolveAssemblyPlacement:
    """Named consume: Above / LeftOf / InFront / Behind / Below / RightOf / Taller / Wider / Shorter / Narrower / Inside / Contains / Centered / HorizontallyCentered / VerticallyCentered / LongitudinallyCentered / HorizontallyInside / VerticallyInside / LongitudinallyInside / HorizontallyContains / VerticallyContains / LongitudinallyContains."""

    def test_assembly_from_aidl_reconstructs_above_mate(self):
        asm, skipped = assembly_from_aidl(emit_aidl(_flush_above_from_mates()))
        assert skipped == []
        assert asm.name == 'stack'
        assert [i.name for i in asm.instances] == ['bracket', 'plate']
        assert len(asm.mates) == 1
        mate = asm.mates[0]
        assert mate.kind.name == 'COINCIDENT'
        assert mate.entity_a.name == '+Z'
        assert mate.entity_a.instance.name == 'bracket'
        assert mate.entity_b.name == '-Z'
        assert mate.entity_b.instance.name == 'plate'

    def test_above_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Above(plate, bracket))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert result.translations['bracket'][2] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['plate'][2] == pytest.approx(0.0, abs=1e-9)

    def test_above_moves_the_free_instance(self):
        src = _flush_above_from_mates()
        plate = src.instances[1]
        plate.translate(0.0 * inch, 0.0 * inch, 5.0 * inch)
        assert plate.transform[2, 3] == pytest.approx(5.0 * INCH_SI)
        text = emit_aidl(src)
        assert 'AddConstraint(Above(plate, bracket))\n' in text
        assert getattr(src, '_system_status', None) is None
        result = solve_aidl(src)
        assert result.converged, result.summary()
        assert result.translations['plate'][2] == pytest.approx(0.0, abs=1e-6)
        assert result.translations['bracket'][2] == pytest.approx(0.0, abs=1e-6)
        assert plate.transform[2, 3] == pytest.approx(5.0 * INCH_SI)

    def test_left_of_moves_the_free_instance(self):
        src = _left_of_from_mates()
        right = src.instances[1]
        right.translate(4.0 * inch, 0.0 * inch, 0.0 * inch)
        result = solve_aidl(src)
        assert result.converged, result.summary()
        assert result.translations['right'][0] == pytest.approx(0.0, abs=1e-6)
        assert result.translations['left'][0] == pytest.approx(0.0, abs=1e-6)
        assert right.transform[0, 3] == pytest.approx(4.0 * INCH_SI)

    def test_in_front_moves_the_free_instance(self):
        src = _in_front_from_mates()
        front = src.instances[1]
        front.translate(0.0 * inch, 3.0 * inch, 0.0 * inch)
        result = solve_aidl(src)
        assert result.converged, result.summary()
        assert result.translations['front'][1] == pytest.approx(0.0, abs=1e-6)
        assert result.translations['back'][1] == pytest.approx(0.0, abs=1e-6)
        assert front.transform[1, 3] == pytest.approx(3.0 * INCH_SI)

    def test_assembly_from_aidl_reconstructs_distance_above(self):
        """Third-arg Above is OFFSET; the 0.375 in is authored."""
        asm, skipped = assembly_from_aidl(emit_aidl(_stack_above_from_mates()))
        assert skipped == []
        assert len(asm.mates) == 1
        mate = asm.mates[0]
        assert mate.kind.name == 'OFFSET'
        assert mate.offset_si == pytest.approx(0.375 * INCH_SI)
        assert mate.entity_a.name == '+Z'
        assert mate.entity_a.instance.name == 'bracket'
        assert mate.entity_b.name == '-Z'
        assert mate.entity_b.instance.name == 'plate'

    def test_distance_above_consumes_authored_gap(self):
        """Third-arg Above drives the authored 0.375 in, not flush."""
        src = _stack_above_from_mates()
        plate = src.instances[1]
        plate.translate(0.0 * inch, 0.0 * inch, 5.0 * inch)
        text = emit_aidl(src)
        assert 'AddConstraint(Above(plate, bracket, 0.375 * inch))\n' in text
        result = solve_aidl(src)
        assert result.converged, result.summary()
        assert result.translations['plate'][2] == pytest.approx(
            0.375 * INCH_SI, abs=1e-6)
        assert result.translations['bracket'][2] == pytest.approx(0.0, abs=1e-6)
        assert plate.transform[2, 3] == pytest.approx(5.0 * INCH_SI)

    def test_mm_gap_round_trips_assembly_units(self):
        units = UnitSystem('mm', 'degree')
        assembly = Assembly(name='stack', units=units)
        bracket = PartInstance(
            'bracket', Path('bracket.kenforma'), None, units)
        plate = PartInstance('plate', Path('plate.kenforma'), None, units)
        assembly._instances.append(bracket)
        assembly._instances.append(plate)
        assembly.mate_distance(
            bracket.face('+Z'), plate.face('-Z'),
            distance=10.0 * mm, name='gap',
        )
        text = emit_aidl(assembly)
        assert 'AddConstraint(Above(plate, bracket, 10.0 * mm))\n' in text
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert asm.mates[0].kind.name == 'OFFSET'
        assert asm.mates[0].offset_si == pytest.approx(0.01)

    def test_two_arg_above_stays_flush_not_invented_gap(self):
        """Missing third argument is flush — consume does not invent 0.375 in."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Above(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        assert asm.mates[0].kind.name == 'COINCIDENT'
        assert asm.mates[0].offset_si == pytest.approx(0.0)
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert result.translations['plate'][2] == pytest.approx(0.0, abs=1e-9)

    def test_bare_number_gap_is_refused_not_invented(self):
        """A unitless third argument is not a length — refuse, do not flush."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Above(plate, bracket, 0.375))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert any('length Quantity' in w for w in skipped)
        assert asm.mates == []

    def test_taller_third_arg_is_plus_face_size(self):
        """Authored third-arg is plus-face OFFSET — not invented."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Taller(plate, bracket, 1.0 * inch))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 2
        minus = next(m for m in asm.mates if m.kind.name == 'COINCIDENT')
        plus = next(m for m in asm.mates if m.kind.name == 'OFFSET')
        assert minus.entity_a.name == '-Z'
        assert minus.entity_b.name == '-Z'
        assert plus.entity_a.name == '+Z'
        assert plus.entity_b.name == '+Z'
        assert plus.entity_a.instance.name == 'bracket'
        assert plus.entity_b.instance.name == 'plate'
        assert plus.offset_si == pytest.approx(INCH_SI)

    def test_two_arg_taller_does_not_invent_plus_face(self):
        """Missing third argument stays the minus-face datum."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Taller(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        assert asm.mates[0].kind.name == 'COINCIDENT'
        assert asm.mates[0].entity_a.name == '-Z'
        assert asm.mates[0].offset_si == pytest.approx(0.0)

    def test_bare_number_plus_face_is_refused(self):
        """A unitless third argument is not a length — refuse, do not flush."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Taller(plate, bracket, 1.0))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert any('length Quantity' in w for w in skipped)
        assert asm.mates == []

    def test_inside_third_arg_is_nest_clearance(self):
        """Authored third-arg is one HINGE clearance — not invented."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Inside(plate, bracket, 0.25 * inch))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 4
        assert {m.kind.name for m in asm.mates} == {'HINGE'}
        assert {m.entity_a.name for m in asm.mates} == {
            '+X', '-X', '+Z', '-Z'}
        assert all(
            m.offset_si == pytest.approx(-0.25 * INCH_SI) for m in asm.mates)
        assert all(m.entity_a.instance.name == 'bracket' for m in asm.mates)
        assert all(m.entity_b.instance.name == 'plate' for m in asm.mates)

    def test_two_arg_inside_does_not_invent_clearance(self):
        """Missing third argument stays the flush nest."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Inside(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 4
        assert {m.kind.name for m in asm.mates} == {'HINGE'}
        assert all(m.offset_si == pytest.approx(0.0) for m in asm.mates)

    def test_bare_number_inside_clearance_is_refused(self):
        """A unitless third argument is not a length — refuse, do not flush."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Inside(plate, bracket, 0.25))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert any('length Quantity' in w for w in skipped)
        assert asm.mates == []

    def test_centered_third_arg_is_refused(self):
        """Centered is midplane equality — a size is not invented."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Centered(plate, bracket, 0.25 * inch))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert any('Centered' in w and 'not invented' in w for w in skipped)
        assert asm.mates == []

    def test_inside_clearance_round_trips_emit(self):
        """Consumed third-arg HINGE mates re-emit the authored clearance."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Inside(plate, bracket, 0.25 * inch))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert emit_aidl(asm) == text

    def test_two_arg_inside_hinges_re_emit_flush(self):
        """Consumed flush hinges stay two-arg — no invented clearance."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Inside(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert 'AddConstraint(Inside(plate, bracket))\n' in emit_aidl(asm)
        assert 'Inside(plate, bracket, ' not in emit_aidl(asm)

    def test_width_height_depth_are_not_invented(self):
        """AIDL unary fix-size — Kenforma does not author AABB sizes."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'AddConstraint(Height(bracket, 2.0 * inch))\n'
            'AddConstraint(Width(bracket, 1.0 * inch))\n'
            'AddConstraint(Depth(bracket, 0.5 * inch))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        for name in ('Height', 'Width', 'Depth'):
            assert any(name in w and 'no AABB invent' in w for w in skipped)
        assert asm.mates == []

    def test_sketch_height_is_not_invented(self):
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((0.0 * inch, 1.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Height(L, 2.0 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Height' in w and 'no AABB invent' in w for w in result.warnings)
        _bx, by = result.positions['B']
        assert by == pytest.approx(INCH_SI, rel=1e-9)

    def test_distance_left_of_consumes_authored_gap(self):
        src = _stack_left_of_from_mates()
        right = src.instances[1]
        right.translate(4.0 * inch, 0.0 * inch, 0.0 * inch)
        text = emit_aidl(src)
        assert 'AddConstraint(LeftOf(left, right, 0.25 * inch))\n' in text
        result = solve_aidl(src)
        assert result.converged, result.summary()
        assert result.translations['right'][0] == pytest.approx(
            0.25 * INCH_SI, abs=1e-6)
        assert result.translations['left'][0] == pytest.approx(0.0, abs=1e-6)
        assert right.transform[0, 3] == pytest.approx(4.0 * INCH_SI)

    def test_distance_in_front_consumes_authored_gap(self):
        src = _stack_in_front_from_mates()
        front = src.instances[1]
        front.translate(0.0 * inch, 3.0 * inch, 0.0 * inch)
        text = emit_aidl(src)
        assert 'AddConstraint(InFront(front, back, 0.25 * inch))\n' in text
        result = solve_aidl(src)
        assert result.converged, result.summary()
        assert result.translations['front'][1] == pytest.approx(
            0.25 * INCH_SI, abs=1e-6)
        assert result.translations['back'][1] == pytest.approx(0.0, abs=1e-6)
        assert front.transform[1, 3] == pytest.approx(3.0 * INCH_SI)

    def test_assembly_from_aidl_reconstructs_taller_floor(self):
        """Taller keeps the −Z datum and the authored +Z size-delta."""
        asm, skipped = assembly_from_aidl(emit_aidl(_taller_from_mates()))
        assert skipped == []
        assert len(asm.mates) == 2
        minus = next(m for m in asm.mates if m.kind.name == 'COINCIDENT')
        plus = next(m for m in asm.mates if m.kind.name == 'OFFSET')
        assert minus.entity_a.name == '-Z'
        assert minus.entity_b.name == '-Z'
        assert {minus.entity_a.instance.name,
                minus.entity_b.instance.name} == {'bracket', 'plate'}
        assert plus.entity_a.name == '+Z'
        assert plus.entity_b.name == '+Z'
        assert plus.offset_si == pytest.approx(INCH_SI)

    def test_taller_moves_the_free_instance(self):
        src = _taller_from_mates()
        plate = src.instances[1]
        plate.translate(0.0 * inch, 0.0 * inch, 3.0 * inch)
        text = emit_aidl(src)
        assert 'AddConstraint(Taller(plate, bracket, 1.0 * inch))\n' in text
        result = solve_aidl(src)
        assert result.converged, result.summary()
        assert not any(
            'Taller' in w and 'emit-only' in w for w in result.warnings)
        assert result.translations['plate'][2] == pytest.approx(0.0, abs=1e-6)
        assert result.translations['bracket'][2] == pytest.approx(0.0, abs=1e-6)
        assert plate.transform[2, 3] == pytest.approx(3.0 * INCH_SI)

    def test_wider_moves_the_free_instance(self):
        src = _wider_from_mates()
        plate = src.instances[1]
        plate.translate(4.0 * inch, 0.0 * inch, 0.0 * inch)
        text = emit_aidl(src)
        assert 'AddConstraint(Wider(plate, bracket, 1.0 * inch))\n' in text
        result = solve_aidl(src)
        assert result.converged, result.summary()
        assert not any(
            'Wider' in w and 'emit-only' in w for w in result.warnings)
        assert result.translations['plate'][0] == pytest.approx(0.0, abs=1e-6)
        assert result.translations['bracket'][0] == pytest.approx(0.0, abs=1e-6)
        assert plate.transform[0, 3] == pytest.approx(4.0 * INCH_SI)

    def test_inside_moves_the_free_instance(self):
        """Part-less faces sit at the origin — containment drives them together."""
        src = _inside_from_mates()
        plate = src.instances[1]
        plate.translate(4.0 * inch, 0.0 * inch, 3.0 * inch)
        text = emit_aidl(src)
        assert 'AddConstraint(Inside(plate, bracket))\n' in text
        result = solve_aidl(src)
        assert result.converged, result.summary()
        assert not any(
            'Inside' in w and 'emit-only' in w for w in result.warnings)
        assert result.translations['plate'][0] == pytest.approx(0.0, abs=1e-6)
        assert result.translations['plate'][2] == pytest.approx(0.0, abs=1e-6)
        assert result.translations['bracket'][0] == pytest.approx(0.0, abs=1e-6)
        assert result.translations['bracket'][2] == pytest.approx(0.0, abs=1e-6)
        assert plate.transform[0, 3] == pytest.approx(4.0 * INCH_SI)
        assert plate.transform[2, 3] == pytest.approx(3.0 * INCH_SI)

    def test_already_inside_stays_put(self):
        """Satisfied hinge is inactive — consume does not invent a nest gap."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Inside(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 4
        assert {m.kind.name for m in asm.mates} == {'HINGE'}
        faces = {m.entity_a.name for m in asm.mates}
        assert faces == {'+X', '-X', '+Z', '-Z'}
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'Inside' in w and 'emit-only' in w for w in result.warnings)
        assert result.translations['plate'][2] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['bracket'][2] == pytest.approx(0.0, abs=1e-9)

    def test_assembly_from_aidl_reconstructs_centered_midplanes(self):
        """Centered aligns midplanes; the plus-face size gap is not invented."""
        asm, skipped = assembly_from_aidl(emit_aidl(_centered_from_mates()))
        assert skipped == []
        assert len(asm.mates) == 2
        assert {m.kind.name for m in asm.mates} == {'MIDPLANE'}
        faces = {m.entity_a.name for m in asm.mates}
        assert faces == {'+X', '+Z'}

    def test_centered_moves_the_free_instance(self):
        src = _centered_from_mates()
        plate = src.instances[1]
        plate.translate(2.0 * inch, 0.0 * inch, 3.0 * inch)
        text = emit_aidl(src)
        assert 'AddConstraint(Centered(bracket, plate))\n' in text
        result = solve_aidl(src)
        assert result.converged, result.summary()
        assert not any(
            'Centered' in w and 'emit-only' in w for w in result.warnings)
        assert result.translations['plate'][0] == pytest.approx(0.0, abs=1e-6)
        assert result.translations['plate'][2] == pytest.approx(0.0, abs=1e-6)
        assert result.translations['bracket'][0] == pytest.approx(0.0, abs=1e-6)
        assert result.translations['bracket'][2] == pytest.approx(0.0, abs=1e-6)
        assert plate.transform[0, 3] == pytest.approx(2.0 * INCH_SI)
        assert plate.transform[2, 3] == pytest.approx(3.0 * INCH_SI)

    def test_already_centered_stays_put(self):
        """Satisfied midplane residual is 0 — consume does not invent a size."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Centered(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 2
        assert {m.kind.name for m in asm.mates} == {'MIDPLANE'}
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'Centered' in w and 'emit-only' in w for w in result.warnings)
        assert result.translations['plate'][0] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['plate'][2] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['bracket'][0] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['bracket'][2] == pytest.approx(0.0, abs=1e-9)

    def test_emit_does_not_solve_assembly(self):
        src = _flush_above_from_mates()
        plate = src.instances[1]
        plate.translate(0.0 * inch, 0.0 * inch, 5.0 * inch)
        emit_aidl(src)
        assert plate.transform[2, 3] == pytest.approx(5.0 * INCH_SI)

    def test_nested_assembly_child_is_skipped(self):
        text = (
            'Assembly("product")\n'
            'sub = Assembly("sub")\n'
            'with sub:\n'
            '    a = Solid("a")\n'
            '    b = Solid("b")\n'
            '    AddConstraint(Above(b, a))\n'
            'c = Solid("c")\n'
        )
        result = solve_aidl(text)
        assert any('Assembly' in w and 'skips' in w for w in result.warnings)
        assert 'c' in result.translations
        assert 'a' not in result.translations
        assert 'b' not in result.translations

    def test_non_ident_instance_names_bind(self):
        text = (
            'Assembly("stack")\n'
            's0 = Solid("my-bracket")\n'
            's1 = Solid("my-plate")\n'
            'AddConstraint(Above(s1, s0))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert [i.name for i in asm.instances] == ['my-bracket', 'my-plate']
        mate = asm.mates[0]
        assert mate.entity_a.instance.name == 'my-bracket'
        assert mate.entity_b.instance.name == 'my-plate'
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert 'my-plate' in result.translations

class TestSolveDrawing:
    """Named consume: Drawing walks Solid / Assembly children."""

    def test_empty_drawing_converges(self):
        result = solve_aidl('Drawing("sheet")\n')
        assert isinstance(result, SolveResult)
        assert result.converged
        assert result.positions == {}
        assert result.translations == {}
        assert result.n_constraints == 0

    def test_drawing_solid_length_moves_the_free_end(self):
        solid = emit_aidl(_length_off_target())
        text = _wrap_as_drawing(solid, ident='part')
        assert text.startswith('Drawing("sheet")\n')
        native = ConstraintSolver().solve(_length_off_target())
        result = solve_aidl(text)
        # Length residual is ~1e-6 (same as the Solid path); pin geometry.
        assert result.positions['B'][0] == pytest.approx(
            native.positions['B'][0], rel=1e-12)
        ax, ay = result.positions['A']
        bx, by = result.positions['B']
        assert abs(bx - ax) == pytest.approx(5.0 * INCH_SI, rel=1e-3)
        assert ay == pytest.approx(by, abs=1e-6)

    def test_drawing_assembly_centered_moves_the_free_instance(self):
        src = _centered_from_mates()
        plate = src.instances[1]
        plate.translate(2.0 * inch, 0.0 * inch, 3.0 * inch)
        text = _wrap_as_drawing(emit_aidl(src), title='stack', ident='stack')
        assert 'AddConstraint(Centered(bracket, plate))\n' in text
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'Centered' in w and 'emit-only' in w for w in result.warnings)
        assert result.translations['plate'][0] == pytest.approx(0.0, abs=1e-6)
        assert result.translations['plate'][2] == pytest.approx(0.0, abs=1e-6)
        assert plate.transform[0, 3] == pytest.approx(2.0 * INCH_SI)
        assert plate.transform[2, 3] == pytest.approx(3.0 * INCH_SI)

    def test_drawing_assembly_taller_moves_the_free_instance(self):
        src = _taller_from_mates()
        plate = src.instances[1]
        plate.translate(0.0 * inch, 0.0 * inch, 5.0 * inch)
        drawing = _sheet_drawing(title='stack')
        drawing.assembly = src
        text = emit_aidl(drawing)
        assert 'AddConstraint(Taller(plate, bracket, 1.0 * inch))\n' in text
        result = solve_aidl(drawing)
        assert result.converged, result.summary()
        assert not any(
            'Taller' in w and 'emit-only' in w for w in result.warnings)
        assert result.translations['plate'][2] == pytest.approx(0.0, abs=1e-6)
        assert plate.transform[2, 3] == pytest.approx(5.0 * INCH_SI)

    def test_drawing_assembly_above_moves_the_free_instance(self):
        src = _flush_above_from_mates()
        plate = src.instances[1]
        plate.translate(0.0 * inch, 0.0 * inch, 5.0 * inch)
        text = _wrap_as_drawing(emit_aidl(src), title='stack', ident='stack')
        assert 'AddConstraint(Above(plate, bracket))\n' in text
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert result.translations['plate'][2] == pytest.approx(0.0, abs=1e-6)
        assert result.translations['bracket'][2] == pytest.approx(0.0, abs=1e-6)
        assert plate.transform[2, 3] == pytest.approx(5.0 * INCH_SI)

    def test_drawing_distance_above_consumes_authored_gap(self):
        src = _stack_above_from_mates()
        plate = src.instances[1]
        plate.translate(0.0 * inch, 0.0 * inch, 5.0 * inch)
        text = _wrap_as_drawing(emit_aidl(src), title='stack', ident='stack')
        assert 'AddConstraint(Above(plate, bracket, 0.375 * inch))\n' in text
        result = solve_aidl(text)
        assert result.converged, result.summary()
        # Text path has no source transforms — both start at identity.
        # The authored gap is the relative OFFSET, not a world pose.
        dz = (result.translations['plate'][2]
              - result.translations['bracket'][2])
        assert dz == pytest.approx(0.375 * INCH_SI, abs=1e-6)
        assert plate.transform[2, 3] == pytest.approx(5.0 * INCH_SI)

    def test_drawing_object_distance_above_keeps_source_start(self):
        src = _stack_above_from_mates()
        plate = src.instances[1]
        plate.translate(0.0 * inch, 0.0 * inch, 5.0 * inch)
        drawing = _sheet_drawing(title='stack')
        drawing.assembly = src
        result = solve_aidl(drawing)
        assert result.converged, result.summary()
        assert result.translations['plate'][2] == pytest.approx(
            0.375 * INCH_SI, abs=1e-6)
        assert result.translations['bracket'][2] == pytest.approx(0.0, abs=1e-6)
        assert plate.transform[2, 3] == pytest.approx(5.0 * INCH_SI)

    def test_drawing_object_is_not_mutated(self):
        src = _flush_above_from_mates()
        plate = src.instances[1]
        plate.translate(0.0 * inch, 0.0 * inch, 5.0 * inch)
        drawing = _sheet_drawing(title='stack')
        drawing.assembly = src
        result = solve_aidl(drawing)
        assert result.converged, result.summary()
        assert result.translations['plate'][2] == pytest.approx(0.0, abs=1e-6)
        assert plate.transform[2, 3] == pytest.approx(5.0 * INCH_SI)
        assert getattr(drawing, '_system_status', None) is None

    def test_mixed_solid_and_assembly(self):
        solid = emit_aidl(_length_off_target()).strip('\n').splitlines()
        assembly = (
            'stack = Assembly("stack")\n'
            'with stack:\n'
            '    bracket = Solid("bracket")\n'
            '    plate = Solid("plate")\n'
            '    AddConstraint(Above(plate, bracket))\n'
        )
        text = (
            'Drawing("sheet")\n'
            'part = ' + solid[0] + '\n'
            'with part:\n'
            + ''.join(f'    {row}\n' for row in solid[1:])
            + assembly
        )
        result = solve_aidl(text)
        ax, _ = result.positions['A']
        bx, _ = result.positions['B']
        assert abs(bx - ax) == pytest.approx(5.0 * INCH_SI, rel=1e-3)
        assert result.translations['plate'][2] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['bracket'][2] == pytest.approx(0.0, abs=1e-9)

    def test_two_solids_prefix_colliding_point_names(self):
        text = (
            'Drawing("sheet")\n'
            'left = Solid("left")\n'
            'with left:\n'
            '    A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            '    B = Point((4.0 * inch, 0.0 * inch))\n'
            '    L = Line(A, B)\n'
            '    AddConstraint(Horizontal(L))\n'
            '    AddConstraint(Length(L, 5.0 * inch))\n'
            'right = Solid("right")\n'
            'with right:\n'
            '    A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            '    B = Point((2.0 * inch, 0.0 * inch))\n'
            '    L = Line(A, B)\n'
            '    AddConstraint(Horizontal(L))\n'
            '    AddConstraint(Length(L, 3.0 * inch))\n'
        )
        result = solve_aidl(text)
        assert 'A' not in result.positions
        assert 'B' not in result.positions
        ax, _ = result.positions['left.A']
        bx, _ = result.positions['left.B']
        cx, _ = result.positions['right.A']
        dx, _ = result.positions['right.B']
        assert abs(bx - ax) == pytest.approx(5.0 * INCH_SI, rel=1e-3)
        assert abs(dx - cx) == pytest.approx(3.0 * INCH_SI, rel=1e-3)

    def test_nested_drawing_child_solves(self):
        inner = _wrap_as_drawing(emit_aidl(_length_off_target()),
                                 title='inner', ident='part')
        lines = inner.strip('\n').splitlines()
        text = (
            'Drawing("outer")\n'
            'inner = ' + lines[0] + '\n'
            'with inner:\n'
            + ''.join(f'    {row}\n' for row in lines[1:])
        )
        result = solve_aidl(text)
        ax, _ = result.positions['A']
        bx, _ = result.positions['B']
        assert abs(bx - ax) == pytest.approx(5.0 * INCH_SI, rel=1e-3)

    def test_hole_child_is_skipped_not_faked(self):
        result = solve_aidl(
            'Drawing("sheet")\n'
            'h = Hole("h")\n'
        )
        assert result.converged
        assert any(
            'Hole' in w and 'skips' in w for w in result.warnings)

    def test_sketch_from_aidl_still_refuses_drawing(self):
        text = 'Drawing("sheet")\npart = Solid("part")\n'
        with pytest.raises(ValueError, match='not Drawing'):
            sketch_from_aidl(text)
        with pytest.raises(ValueError, match='not Drawing'):
            assembly_from_aidl(text)
        shape = parse_aidl(text)
        assert shape['kind'] == 'Drawing'
        assert [child['kind'] for child in shape['children']] == ['Solid']

    def test_emit_does_not_solve_drawing(self):
        src = _flush_above_from_mates()
        plate = src.instances[1]
        plate.translate(0.0 * inch, 0.0 * inch, 5.0 * inch)
        drawing = _sheet_drawing(title='stack')
        drawing.assembly = src
        emit_aidl(drawing)
        assert plate.transform[2, 3] == pytest.approx(5.0 * INCH_SI)
        assert getattr(drawing, '_system_status', None) is None
        assert getattr(src, '_system_status', None) is None
