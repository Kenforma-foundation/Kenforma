"""AIDL sketch-residual honesty.

Each constructor either consumes the sketch residual it names or refuses
without inventing an AABB, a mate, or a sibling residual (Length is not
Diameter, Equal is not Tangent, and so on). Assembly text for these
sketch residuals is an honest refuse.

Split from ``tests/test_aidl_solve.py`` (SG3a-S3). Consume paths are
``tests/test_aidl_solve_consume.py``.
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
    _coincident_off_target,
    _midpoint_off_target,
    _equal_off_target,
    _distance_off_target,
    _concentric_off_target,
    _radius_off_target,
    _on_curve_off_target,
    _unary_angle_off_target,
    _two_line_angle_off_target,
    _heading_deg,
    _inch_box,
    _two_solids,
    _plate_with_hole,
    _hole_child_diameter_off_target,
    _plate_with_counterbore,
    _plate_with_countersink,
    _plate_with_tapped,
    _hole_child_cbore_csk_diameter_off_target,
    _hole_child_cbore_line_diameter_refuse,
    _hole_child_tapped_line_diameter_refuse,
    _wrap_as_drawing,
    _drawing_root_hole_diameter_off_target,
    _drawing_root_hole_line_diameter_refuse,
    _equallength_off_target,
    _equallength_line_circle_refuse,
    _equalradius_off_target,
    _equalradius_line_line_refuse,
    _equalangle_off_target,
    _equalangle_two_line_refuse,
    _equalpointlinedistance_off_target,
    _equalpointlinedistance_two_arg_refuse,
    _lengthratio_off_target,
    _lengthratio_two_line_refuse,
    _equation_distance_off_target,
    _equation_entity_eq_refuse,
    _horizontally_symmetric_off_target,
    _horizontally_symmetric_two_line_refuse,
    _vertically_symmetric_off_target,
    _vertically_symmetric_two_line_refuse,
    _orthogonal_off_target,
    _orthogonal_two_point_refuse,
    _lengthdifference_off_target,
    _lengthdifference_two_line_refuse,
    _arc_oncurve_off_target,
    _arc_line_refuse,
)

class TestAidlMixedKindHonesty:
    """Named mixed/point consume or honest refuse — no AABB invent."""

    def test_point_centered_is_refused(self):
        """A point has no midplane — do not invent a bbox centre."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((2.0 * inch, 1.0 * inch))\n'
            'outer = Circle(O, 2.0 * inch)\n'
            'AddConstraint(Centered(P, outer))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Centered' in w and 'point' in w and 'no AABB invent' in w
            for w in result.warnings
        )
        px, py = result.positions['P']
        assert px == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert py == pytest.approx(INCH_SI, rel=1e-9)

    def test_honest_taller_still_consumes_beside_a_point_refuse(self):
        """Line-line Taller still moves; the point Taller stays refused."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((0.0 * inch, 1.0 * inch))\n'
            'C = Point((2.0 * inch, 0.0 * inch), fixed=True)\n'
            'D = Point((2.0 * inch, 4.0 * inch), fixed=True)\n'
            'P = Point((4.0 * inch, 0.5 * inch))\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(C, D)\n'
            'AddConstraint(Vertical(L1))\n'
            'AddConstraint(Taller(L1, L2))\n'
            'AddConstraint(Taller(P, L2))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Taller' in w and 'point' in w and 'no AABB invent' in w
            for w in result.warnings
        )
        assert not any(
            'Taller(L1' in w or ('L1' in w and 'AABB' in w)
            for w in result.warnings
        )
        _ax, ay = result.positions['A']
        _bx, by = result.positions['B']
        assert abs(by - ay) >= 4.0 * INCH_SI - 1e-6
        px, py = result.positions['P']
        assert px == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert py == pytest.approx(0.5 * INCH_SI, rel=1e-9)

    def test_honest_line_centered_still_consumes(self):
        """Two-line Centered still shares midpoints."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((0.0 * inch, 4.0 * inch), fixed=True)\n'
            'C = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'D = Point((4.0 * inch, 2.0 * inch))\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(C, D)\n'
            'AddConstraint(Centered(L1, L2))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'Centered' in w and 'AABB' in w for w in result.warnings)
        ax, ay = result.positions['A']
        bx, by = result.positions['B']
        cx, cy = result.positions['C']
        dx, dy = result.positions['D']
        mid1x = (ax + bx) / 2
        mid1y = (ay + by) / 2
        mid2x = (cx + dx) / 2
        mid2y = (cy + dy) / 2
        assert mid2x == pytest.approx(mid1x, abs=1e-6)
        assert mid2y == pytest.approx(mid1y, abs=1e-6)
        assert dx != pytest.approx(4.0 * INCH_SI, abs=1e-4)

    def test_authored_point_taller_still_emits(self):
        """Emit-only goldens stay honest — the author-written ctor is written."""
        sk = _sketch()
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        c = sk.point(2.0 * inch, 0.0 * inch, name='C')
        d = sk.point(2.0 * inch, 4.0 * inch, name='D')
        l2 = sk.line(c, d, name='L2')
        sk.constrain(sk.taller(a, l2))
        text = emit_aidl(sk)
        assert 'AddConstraint(Taller(A, L2))\n' in text
        result = solve_aidl(text)
        assert any(
            'Taller' in w and 'point' in w and 'no AABB invent' in w
            for w in result.warnings
        )

class TestAidlParallelHonesty:
    """Named Parallel consume or honest refuse — no AABB invent.

    Parallel is AIDL's two-line residual (deGravity/aidl; cross = 0).
    First unused dedicated sketch-residual honesty after LeftOf
    (#1134) closed the placement-family sibling. Sketch Parallel
    consumes when both operands are lines (construction unwraps)
    and refuses mixed / point / circle — a bbox is not invented.
    A third argument is refused (Parallel has no offset). Assembly
    Parallel is an honest refuse — not ``mate_parallel``. Emit of
    Perpendicular / Horizontal / LeftOf stays those names —
    Parallel is not invented from another residual, AABB, or pose.
    Not a redo of early #672 / #1134.
    """

    def test_sketch_line_line_parallel_consumes(self):
        """Two-line Parallel is the residual — consume, do not invent AABB."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'D = Point((3.0 * inch, 3.0 * inch))\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(C, D)\n'
            'AddConstraint(Parallel(L1, L2))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'Parallel' in w and 'emit-only' in w for w in result.warnings)
        assert not any(
            'sketch Parallel' in w and 'AABB' in w for w in result.warnings)
        _cx, cy = result.positions['C']
        dx, dy = result.positions['D']
        assert cy == pytest.approx(2.0 * INCH_SI, abs=1e-6)
        assert dx == pytest.approx(3.0 * INCH_SI, abs=1e-5)
        assert dy == pytest.approx(cy, abs=1e-6)
        assert dy != pytest.approx(3.0 * INCH_SI, abs=1e-4)

    def test_construction_line_unwraps_for_parallel(self):
        """Construction wrappers unwrap — Parallel still consumes."""
        sk = _sketch()
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 0.0 * inch, name='B')
        c = sk.point(0.0 * inch, 2.0 * inch, name='C')
        d = sk.point(3.0 * inch, 3.0 * inch, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(b),
            sk.fixed_point(c),
            sk.parallel(sk.construction(l1), l2),
        )
        text = emit_aidl(sk)
        assert 'AddConstraint(Parallel(L1, L2))\n' in text
        assert 'construction' not in text
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'sketch Parallel' in w and 'AABB' in w for w in result.warnings)
        _cx, cy = result.positions['C']
        dx, dy = result.positions['D']
        assert dx == pytest.approx(3.0 * INCH_SI, abs=1e-5)
        assert dy == pytest.approx(cy, abs=1e-6)

    def test_sketch_point_point_parallel_is_refused(self):
        """Two points are not a two-line Parallel residual."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 2.0 * inch), fixed=True)\n'
            'AddConstraint(Parallel(A, B))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Parallel' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)

    def test_sketch_mixed_parallel_is_refused(self):
        """Point vs line bbox is not one two-line residual."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'L1 = Line(B, C)\n'
            'AddConstraint(Parallel(A, L1))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Parallel' in w and 'mixed' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)

    def test_sketch_line_circle_parallel_is_refused(self):
        """A line or circle bbox is not a Parallel residual."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch))\n'
            'O = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'L1 = Line(A, B)\n'
            'outer = Circle(O, 1.0 * inch)\n'
            'AddConstraint(Horizontal(L1))\n'
            'AddConstraint(Parallel(L1, outer))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Parallel' in w and 'mixed' in w and 'no AABB invent' in w
            for w in result.warnings)
        _bx, by = result.positions['B']
        assert by == pytest.approx(0.0, abs=1e-12)

    def test_sketch_circle_circle_parallel_is_refused(self):
        """Two circles are not a two-line Parallel residual."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((2.0 * inch, 1.0 * inch))\n'
            'inner = Circle(P, 0.5 * inch)\n'
            'outer = Circle(O, 2.0 * inch)\n'
            'AddConstraint(Parallel(inner, outer))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Parallel' in w and 'no AABB invent' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert py == pytest.approx(1.0 * INCH_SI, rel=1e-9)

    def test_sketch_parallel_third_arg_is_refused(self):
        """An authored length does not invent a Parallel offset."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'D = Point((3.0 * inch, 3.0 * inch))\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(C, D)\n'
            'AddConstraint(Parallel(L1, L2, 0.375 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Parallel' in w and 'no AABB invent' in w for w in result.warnings)
        dx, dy = result.positions['D']
        assert dx == pytest.approx(3.0 * INCH_SI, rel=1e-9)
        assert dy == pytest.approx(3.0 * INCH_SI, rel=1e-9)

    def test_drawing_child_sketch_parallel_consumes(self):
        solid = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'D = Point((3.0 * inch, 3.0 * inch))\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(C, D)\n'
            'AddConstraint(Parallel(L1, L2))\n'
        )
        result = solve_aidl(_wrap_as_drawing(solid, ident='part'))
        assert result.converged, result.summary()
        assert not any(
            'Parallel' in w and 'emit-only' in w for w in result.warnings)
        _cx, cy = result.positions['C']
        dx, dy = result.positions['D']
        assert dx == pytest.approx(3.0 * INCH_SI, abs=1e-5)
        assert dy == pytest.approx(cy, abs=1e-6)

    def test_assembly_parallel_is_refused_no_mates(self):
        """Do not alias Parallel to mate_parallel or invent AABB faces."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(Parallel(left, right))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert any(
            'Parallel' in w and 'no AABB invent' in w for w in skipped)
        assert not any('emit-only' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert asm.mates == []

class TestAidlPerpendicularHonesty:
    """Named Perpendicular consume or honest refuse — no AABB invent.

    Perpendicular is AIDL's two-line residual (deGravity/aidl; dot = 0).
    First unused dedicated sketch-residual honesty after Parallel
    (#1141) closed the two-line sibling. Sketch Perpendicular
    consumes when both operands are lines (construction unwraps)
    and refuses mixed / point / circle — a bbox is not invented.
    A third argument is refused (Perpendicular has no offset).
    Assembly Perpendicular is an honest refuse — not
    ``mate_perpendicular``. Emit of Horizontal / Vertical /
    Parallel stays those names — Perpendicular is not invented
    from another residual, AABB, or pose. Not a redo of #1141 /
    #672 / #681.
    """

    def test_sketch_line_line_perpendicular_consumes(self):
        """Two-line Perpendicular is the residual — consume, do not invent AABB."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((2.0 * inch, 0.0 * inch), fixed=True)\n'
            'D = Point((3.0 * inch, 3.0 * inch))\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(C, D)\n'
            'AddConstraint(Perpendicular(L1, L2))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'Perpendicular' in w and 'emit-only' in w for w in result.warnings)
        assert not any(
            'sketch Perpendicular' in w and 'AABB' in w for w in result.warnings)
        cx, cy = result.positions['C']
        dx, dy = result.positions['D']
        assert cx == pytest.approx(2.0 * INCH_SI, abs=1e-6)
        assert cy == pytest.approx(0.0, abs=1e-6)
        assert dx == pytest.approx(cx, abs=1e-6)
        assert dy == pytest.approx(3.0 * INCH_SI, abs=1e-5)
        assert dx != pytest.approx(3.0 * INCH_SI, abs=1e-4)

    def test_honest_perpendicular_emit_still_consumes(self):
        """#681 Perpendicular emit still consumes; Horizontal/Vertical stay those names."""
        sk = _sketch()
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 0.0 * inch, name='B')
        c = sk.point(0.0 * inch, 2.0 * inch, name='C')
        d = sk.point(1.0 * inch, 3.0 * inch, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(b),
            sk.fixed_point(c),
            sk.horizontal(l1),
            sk.perpendicular(l1, l2),
        )
        text = emit_aidl(sk)
        assert 'AddConstraint(Horizontal(L1))\n' in text
        assert 'AddConstraint(Perpendicular(L1, L2))\n' in text
        assert 'Vertical' not in text
        assert 'Parallel' not in text
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'Perpendicular' in w and 'emit-only' in w for w in result.warnings)
        _cx, cy = result.positions['C']
        dx, dy = result.positions['D']
        assert dx == pytest.approx(0.0, abs=1e-6)
        assert dy == pytest.approx(3.0 * INCH_SI, abs=1e-5)
        assert cy == pytest.approx(2.0 * INCH_SI, abs=1e-6)

    def test_construction_line_unwraps_for_perpendicular(self):
        """Construction wrappers unwrap — Perpendicular still consumes."""
        sk = _sketch()
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 0.0 * inch, name='B')
        c = sk.point(2.0 * inch, 0.0 * inch, name='C')
        d = sk.point(3.0 * inch, 3.0 * inch, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(b),
            sk.fixed_point(c),
            sk.perpendicular(sk.construction(l1), l2),
        )
        text = emit_aidl(sk)
        assert 'AddConstraint(Perpendicular(L1, L2))\n' in text
        assert 'construction' not in text
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'sketch Perpendicular' in w and 'AABB' in w for w in result.warnings)
        cx, _cy = result.positions['C']
        dx, dy = result.positions['D']
        assert dx == pytest.approx(cx, abs=1e-6)
        assert dy == pytest.approx(3.0 * INCH_SI, abs=1e-5)

    def test_sketch_point_point_perpendicular_is_refused(self):
        """Two points are not a two-line Perpendicular residual."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 2.0 * inch), fixed=True)\n'
            'AddConstraint(Perpendicular(A, B))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Perpendicular' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)

    def test_sketch_mixed_perpendicular_is_refused(self):
        """Point vs line bbox is not one two-line residual."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'L1 = Line(B, C)\n'
            'AddConstraint(Perpendicular(A, L1))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Perpendicular' in w and 'mixed' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)

    def test_sketch_line_circle_perpendicular_is_refused(self):
        """A line or circle bbox is not a Perpendicular residual."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch))\n'
            'O = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'L1 = Line(A, B)\n'
            'outer = Circle(O, 1.0 * inch)\n'
            'AddConstraint(Horizontal(L1))\n'
            'AddConstraint(Perpendicular(L1, outer))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Perpendicular' in w and 'mixed' in w and 'no AABB invent' in w
            for w in result.warnings)
        _bx, by = result.positions['B']
        assert by == pytest.approx(0.0, abs=1e-12)

    def test_sketch_circle_circle_perpendicular_is_refused(self):
        """Two circles are not a two-line Perpendicular residual."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((2.0 * inch, 1.0 * inch))\n'
            'inner = Circle(P, 0.5 * inch)\n'
            'outer = Circle(O, 2.0 * inch)\n'
            'AddConstraint(Perpendicular(inner, outer))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Perpendicular' in w and 'no AABB invent' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert py == pytest.approx(1.0 * INCH_SI, rel=1e-9)

    def test_sketch_perpendicular_third_arg_is_refused(self):
        """An authored length does not invent a Perpendicular offset."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((2.0 * inch, 0.0 * inch), fixed=True)\n'
            'D = Point((3.0 * inch, 3.0 * inch))\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(C, D)\n'
            'AddConstraint(Perpendicular(L1, L2, 0.375 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Perpendicular' in w and 'no AABB invent' in w for w in result.warnings)
        dx, dy = result.positions['D']
        assert dx == pytest.approx(3.0 * INCH_SI, rel=1e-9)
        assert dy == pytest.approx(3.0 * INCH_SI, rel=1e-9)

    def test_drawing_child_sketch_perpendicular_consumes(self):
        solid = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((2.0 * inch, 0.0 * inch), fixed=True)\n'
            'D = Point((3.0 * inch, 3.0 * inch))\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(C, D)\n'
            'AddConstraint(Perpendicular(L1, L2))\n'
        )
        result = solve_aidl(_wrap_as_drawing(solid, ident='part'))
        assert result.converged, result.summary()
        assert not any(
            'Perpendicular' in w and 'emit-only' in w for w in result.warnings)
        cx, _cy = result.positions['C']
        dx, dy = result.positions['D']
        assert dx == pytest.approx(cx, abs=1e-6)
        assert dy == pytest.approx(3.0 * INCH_SI, abs=1e-5)

    def test_assembly_perpendicular_is_refused_no_mates(self):
        """Do not alias Perpendicular to mate_perpendicular or invent AABB faces."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(Perpendicular(left, right))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert any(
            'Perpendicular' in w and 'no AABB invent' in w for w in skipped)
        assert not any('emit-only' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert asm.mates == []

class TestAidlHorizontalHonesty:
    """Named Horizontal consume or honest refuse — no AABB invent.

    Horizontal is AIDL's one-line residual (deGravity/aidl;
    start_y = end_y). First unused dedicated sketch-residual
    honesty after Perpendicular (#1150) closed the two-line
    sibling. Sketch Horizontal consumes when the operand is a
    line (construction unwraps) and refuses point / circle /
    mixed — a bbox is not invented. A second argument is
    refused (Horizontal has no offset and is not Vertical).
    Assembly Horizontal is an honest refuse — not a mate.
    Emit of Vertical stays that name — Horizontal is not
    invented from another residual, AABB, or pose. Not a redo
    of #1150 / #1141 / #681.
    """

    def test_sketch_line_horizontal_consumes(self):
        """One-line Horizontal is the residual — consume, do not invent AABB."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 2.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Horizontal(L))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'Horizontal' in w and 'emit-only' in w for w in result.warnings)
        assert not any(
            'sketch Horizontal' in w and 'AABB' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(4.0 * INCH_SI, abs=1e-5)
        assert by == pytest.approx(0.0, abs=1e-6)
        assert by != pytest.approx(2.0 * INCH_SI, abs=1e-4)

    def test_construction_line_unwraps_for_horizontal(self):
        """Construction wrappers unwrap — Horizontal still consumes."""
        sk = _sketch()
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 2.0 * inch, name='B')
        raw = sk.line(a, b, name='L')
        sk.constrain(sk.fixed_point(a), sk.horizontal(sk.construction(raw)))
        text = emit_aidl(sk)
        assert 'AddConstraint(Horizontal(L))\n' in text
        assert 'construction' not in text
        assert 'Vertical' not in text
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'sketch Horizontal' in w and 'AABB' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(4.0 * INCH_SI, abs=1e-5)
        assert by == pytest.approx(0.0, abs=1e-6)

    def test_sketch_point_horizontal_is_refused(self):
        """A point is not a one-line Horizontal residual."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 2.0 * inch), fixed=True)\n'
            'AddConstraint(Horizontal(A))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Horizontal' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)

    def test_sketch_mixed_horizontal_is_refused(self):
        """Point vs line bbox is not one one-line residual."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'L1 = Line(B, C)\n'
            'AddConstraint(Horizontal(A, L1))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Horizontal' in w and 'mixed' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)

    def test_sketch_line_circle_horizontal_is_refused(self):
        """A line or circle bbox is not a unary Horizontal residual."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 2.0 * inch))\n'
            'O = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'L = Line(A, B)\n'
            'outer = Circle(O, 1.0 * inch)\n'
            'AddConstraint(Horizontal(L, outer))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Horizontal' in w and 'mixed' in w and 'no AABB invent' in w
            for w in result.warnings)
        _bx, by = result.positions['B']
        assert by == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_circle_horizontal_is_refused(self):
        """A circle is not a one-line Horizontal residual."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((2.0 * inch, 1.0 * inch))\n'
            'outer = Circle(P, 0.5 * inch)\n'
            'AddConstraint(Horizontal(outer))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Horizontal' in w and 'no AABB invent' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert py == pytest.approx(1.0 * INCH_SI, rel=1e-9)

    def test_sketch_two_line_horizontal_is_refused(self):
        """Two lines are not a unary Horizontal — Parallel is not invented."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'D = Point((3.0 * inch, 3.0 * inch))\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(C, D)\n'
            'AddConstraint(Horizontal(L1, L2))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Horizontal' in w and 'no AABB invent' in w for w in result.warnings)
        dx, dy = result.positions['D']
        assert dx == pytest.approx(3.0 * INCH_SI, rel=1e-9)
        assert dy == pytest.approx(3.0 * INCH_SI, rel=1e-9)

    def test_sketch_horizontal_second_arg_is_refused(self):
        """An authored length does not invent a Horizontal offset."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 2.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Horizontal(L, 0.375 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Horizontal' in w and 'no AABB invent' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_drawing_child_sketch_horizontal_consumes(self):
        solid = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 2.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Horizontal(L))\n'
        )
        result = solve_aidl(_wrap_as_drawing(solid, ident='part'))
        assert result.converged, result.summary()
        assert not any(
            'Horizontal' in w and 'emit-only' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(4.0 * INCH_SI, abs=1e-5)
        assert by == pytest.approx(0.0, abs=1e-6)

    def test_assembly_horizontal_is_refused_no_mates(self):
        """Do not alias Horizontal to a mate or invent AABB faces."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(Horizontal(left, right))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert any(
            'Horizontal' in w and 'no AABB invent' in w for w in skipped)
        assert not any('emit-only' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert asm.mates == []

class TestAidlVerticalHonesty:
    """Named Vertical consume or honest refuse — no AABB invent.

    Vertical is AIDL's one-line residual (deGravity/aidl;
    start_x = end_x). First unused dedicated sketch-residual
    honesty after Horizontal (#1155) closed the unary H/V
    sibling. Sketch Vertical consumes when the operand is a
    line (construction unwraps) and refuses point / circle /
    mixed — a bbox is not invented. A second argument is
    refused (Vertical has no offset and is not Symmetric).
    Assembly Vertical is an honest refuse — not a mate.
    Emit of Symmetric stays that name — Vertical is not
    invented from another residual, AABB, or pose. Not a redo
    of #1155 / #1150 / #1141 / #681.
    """

    def test_sketch_line_vertical_consumes(self):
        """One-line Vertical is the residual — consume, do not invent AABB."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((2.0 * inch, 4.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Vertical(L))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'Vertical' in w and 'emit-only' in w for w in result.warnings)
        assert not any(
            'sketch Vertical' in w and 'AABB' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(0.0, abs=1e-6)
        assert by == pytest.approx(4.0 * INCH_SI, abs=1e-5)
        assert bx != pytest.approx(2.0 * INCH_SI, abs=1e-4)

    def test_construction_line_unwraps_for_vertical(self):
        """Construction wrappers unwrap — Vertical still consumes."""
        sk = _sketch()
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(2.0 * inch, 4.0 * inch, name='B')
        raw = sk.line(a, b, name='L')
        sk.constrain(sk.fixed_point(a), sk.vertical(sk.construction(raw)))
        text = emit_aidl(sk)
        assert 'AddConstraint(Vertical(L))\n' in text
        assert 'construction' not in text
        assert 'Symmetric' not in text
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'sketch Vertical' in w and 'AABB' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(0.0, abs=1e-6)
        assert by == pytest.approx(4.0 * INCH_SI, abs=1e-5)

    def test_sketch_point_vertical_is_refused(self):
        """A point is not a one-line Vertical residual."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((2.0 * inch, 4.0 * inch), fixed=True)\n'
            'AddConstraint(Vertical(A))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Vertical' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)

    def test_sketch_mixed_vertical_is_refused(self):
        """Point vs line bbox is not one one-line residual."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'L1 = Line(B, C)\n'
            'AddConstraint(Vertical(A, L1))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Vertical' in w and 'mixed' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)

    def test_sketch_line_circle_vertical_is_refused(self):
        """A line or circle bbox is not a unary Vertical residual."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((2.0 * inch, 4.0 * inch))\n'
            'O = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'L = Line(A, B)\n'
            'outer = Circle(O, 1.0 * inch)\n'
            'AddConstraint(Vertical(L, outer))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Vertical' in w and 'mixed' in w and 'no AABB invent' in w
            for w in result.warnings)
        bx, _by = result.positions['B']
        assert bx == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_circle_vertical_is_refused(self):
        """A circle is not a one-line Vertical residual."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((2.0 * inch, 1.0 * inch))\n'
            'outer = Circle(P, 0.5 * inch)\n'
            'AddConstraint(Vertical(outer))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Vertical' in w and 'no AABB invent' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert py == pytest.approx(1.0 * INCH_SI, rel=1e-9)

    def test_sketch_two_line_vertical_is_refused(self):
        """Two lines are not a unary Vertical — Symmetric is not invented."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'D = Point((3.0 * inch, 3.0 * inch))\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(C, D)\n'
            'AddConstraint(Vertical(L1, L2))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Vertical' in w and 'no AABB invent' in w for w in result.warnings)
        dx, dy = result.positions['D']
        assert dx == pytest.approx(3.0 * INCH_SI, rel=1e-9)
        assert dy == pytest.approx(3.0 * INCH_SI, rel=1e-9)

    def test_sketch_vertical_second_arg_is_refused(self):
        """An authored length does not invent a Vertical offset."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((2.0 * inch, 4.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Vertical(L, 0.375 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Vertical' in w and 'no AABB invent' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(4.0 * INCH_SI, rel=1e-9)

    def test_drawing_child_sketch_vertical_consumes(self):
        solid = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((2.0 * inch, 4.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Vertical(L))\n'
        )
        result = solve_aidl(_wrap_as_drawing(solid, ident='part'))
        assert result.converged, result.summary()
        assert not any(
            'Vertical' in w and 'emit-only' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(0.0, abs=1e-6)
        assert by == pytest.approx(4.0 * INCH_SI, abs=1e-5)

    def test_assembly_vertical_is_refused_no_mates(self):
        """Do not alias Vertical to a mate or invent AABB faces."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(Vertical(left, right))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert any(
            'Vertical' in w and 'no AABB invent' in w for w in skipped)
        assert not any('emit-only' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert asm.mates == []

class TestAidlSymmetricHonesty:
    """Named Symmetric consume or honest refuse — no AABB invent.

    Symmetric is AIDL's two-point residual (deGravity/aidl;
    midpoint on the about-line, AB perpendicular). First unused
    dedicated sketch-residual honesty after Vertical (#1162)
    closed the unary H/V sibling. Sketch Symmetric consumes when
    both operands are points and about is a line (construction
    unwraps) and refuses mixed / line / circle — a bbox is not
    invented. A fourth argument is refused (Symmetric has no
    offset and is not Tangent). Unary Symmetric is not Vertical.
    Assembly Symmetric is an honest refuse — not a mate. Emit of
    Tangent / Vertical stays those names — Symmetric is not
    invented from another residual, AABB, or pose. Not a redo
    of #1162 / #1155 / #1150 / #1141 / #681.
    """

    def test_sketch_points_symmetric_consumes(self):
        """Two-point Symmetric about a line is the residual — consume."""
        text = (
            'Solid("sketch")\n'
            'O = Point((3.0 * inch, 0.0 * inch), fixed=True)\n'
            'T = Point((3.0 * inch, 4.0 * inch), fixed=True)\n'
            'axis = Line(O, T)\n'
            'A = Point((1.0 * inch, 2.0 * inch), fixed=True)\n'
            'B = Point((6.0 * inch, 1.0 * inch))\n'
            'AddConstraint(Symmetric(A, B, axis))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'Symmetric' in w and 'emit-only' in w for w in result.warnings)
        assert not any(
            'sketch Symmetric' in w and 'AABB' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(5.0 * INCH_SI, abs=1e-5)
        assert by == pytest.approx(2.0 * INCH_SI, abs=1e-5)
        assert bx != pytest.approx(6.0 * INCH_SI, abs=1e-4)

    def test_construction_unwraps_for_symmetric(self):
        """Construction wrappers unwrap — Symmetric still consumes."""
        sk = _sketch()
        o = sk.point(3.0 * inch, 0.0 * inch, name='O')
        t = sk.point(3.0 * inch, 4.0 * inch, name='T')
        raw = sk.line(o, t, name='axis')
        a = sk.point(1.0 * inch, 2.0 * inch, name='A')
        b = sk.point(6.0 * inch, 1.0 * inch, name='B')
        sk.constrain(
            sk.fixed_point(o),
            sk.fixed_point(t),
            sk.fixed_point(a),
            sk.symmetric(
                sk.construction(a), sk.construction(b),
                about=sk.construction(raw),
            ),
        )
        text = emit_aidl(sk)
        assert 'AddConstraint(Symmetric(A, B, axis))\n' in text
        assert 'construction' not in text
        assert 'Vertical' not in text
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'sketch Symmetric' in w and 'AABB' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(5.0 * INCH_SI, abs=1e-5)
        assert by == pytest.approx(2.0 * INCH_SI, abs=1e-5)

    def test_sketch_point_symmetric_is_refused(self):
        """A lone point is not a two-point Symmetric residual."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((6.0 * inch, 1.0 * inch), fixed=True)\n'
            'AddConstraint(Symmetric(A))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Symmetric' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)

    def test_sketch_mixed_symmetric_is_refused(self):
        """Point vs line bbox is not one two-point residual."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'L1 = Line(B, C)\n'
            'AddConstraint(Symmetric(A, L1))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Symmetric' in w and 'mixed' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)

    def test_sketch_line_circle_symmetric_is_refused(self):
        """A line or circle bbox is not a two-point Symmetric residual."""
        text = (
            'Solid("sketch")\n'
            'O = Point((3.0 * inch, 0.0 * inch), fixed=True)\n'
            'T = Point((3.0 * inch, 4.0 * inch), fixed=True)\n'
            'axis = Line(O, T)\n'
            'A = Point((1.0 * inch, 2.0 * inch), fixed=True)\n'
            'B = Point((6.0 * inch, 1.0 * inch))\n'
            'L = Line(A, B)\n'
            'C0 = Point((1.0 * inch, 1.0 * inch), fixed=True)\n'
            'outer = Circle(C0, 1.0 * inch)\n'
            'AddConstraint(Symmetric(L, outer, axis))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Symmetric' in w and 'mixed' in w and 'no AABB invent' in w
            for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(6.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(1.0 * INCH_SI, rel=1e-9)

    def test_sketch_circle_symmetric_is_refused(self):
        """A circle is not a two-point Symmetric residual."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((2.0 * inch, 1.0 * inch))\n'
            'outer = Circle(P, 0.5 * inch)\n'
            'AddConstraint(Symmetric(outer))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Symmetric' in w and 'no AABB invent' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert py == pytest.approx(1.0 * INCH_SI, rel=1e-9)

    def test_sketch_two_line_symmetric_is_refused(self):
        """Two lines are not two-point Symmetric — Tangent is not invented."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'D = Point((3.0 * inch, 3.0 * inch))\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(C, D)\n'
            'AddConstraint(Symmetric(L1, L2))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Symmetric' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Tangent' in w for w in result.warnings)
        dx, dy = result.positions['D']
        assert dx == pytest.approx(3.0 * INCH_SI, rel=1e-9)
        assert dy == pytest.approx(3.0 * INCH_SI, rel=1e-9)

    def test_sketch_symmetric_fourth_arg_is_refused(self):
        """An authored length does not invent a Symmetric offset."""
        text = (
            'Solid("sketch")\n'
            'O = Point((3.0 * inch, 0.0 * inch), fixed=True)\n'
            'T = Point((3.0 * inch, 4.0 * inch), fixed=True)\n'
            'axis = Line(O, T)\n'
            'A = Point((1.0 * inch, 2.0 * inch), fixed=True)\n'
            'B = Point((6.0 * inch, 1.0 * inch))\n'
            'AddConstraint(Symmetric(A, B, axis, 0.375 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Symmetric' in w and 'no AABB invent' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(6.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(1.0 * INCH_SI, rel=1e-9)

    def test_sketch_symmetric_does_not_invent_vertical(self):
        """Unary Symmetric is not Vertical — do not invent the one-line residual."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((2.0 * inch, 4.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Symmetric(L))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Symmetric' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Vertical' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert bx != pytest.approx(0.0, abs=1e-4)

    def test_sketch_symmetric_does_not_invent_tangent(self):
        """Two-arg circle/line Symmetric is not Tangent — do not invent."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((6.0 * inch, 0.0 * inch), fixed=True)\n'
            'L = Line(A, B)\n'
            'O = Point((3.0 * inch, 2.0 * inch))\n'
            'C = Circle(O, 1.0 * inch)\n'
            'AddConstraint(Symmetric(C, L))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Symmetric' in w and 'mixed' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('Tangent' in w for w in result.warnings)
        ox, oy = result.positions['O']
        assert ox == pytest.approx(3.0 * INCH_SI, rel=1e-9)
        assert oy == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_drawing_child_sketch_symmetric_consumes(self):
        solid = (
            'Solid("sketch")\n'
            'O = Point((3.0 * inch, 0.0 * inch), fixed=True)\n'
            'T = Point((3.0 * inch, 4.0 * inch), fixed=True)\n'
            'axis = Line(O, T)\n'
            'A = Point((1.0 * inch, 2.0 * inch), fixed=True)\n'
            'B = Point((6.0 * inch, 1.0 * inch))\n'
            'AddConstraint(Symmetric(A, B, axis))\n'
        )
        result = solve_aidl(_wrap_as_drawing(solid, ident='part'))
        assert result.converged, result.summary()
        assert not any(
            'Symmetric' in w and 'emit-only' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(5.0 * INCH_SI, abs=1e-5)
        assert by == pytest.approx(2.0 * INCH_SI, abs=1e-5)

    def test_assembly_symmetric_is_refused_no_mates(self):
        """Do not alias Symmetric to a mate or invent AABB faces."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(Symmetric(left, right))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert any(
            'Symmetric' in w and 'no AABB invent' in w for w in skipped)
        assert not any('emit-only' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert asm.mates == []

class TestAidlTangentHonesty:
    """Named Tangent consume or honest refuse — no AABB invent.

    Tangent is AIDL's circle–line / circle–circle residual
    (deGravity/aidl; dist² − R² / d² − (r1+r2)²). First unused
    dedicated sketch-residual honesty after Symmetric (#1167)
    closed the two-point sibling. Sketch Tangent consumes when
    the pair is circle–line or circle–circle (construction
    unwraps) and refuses mixed / point / line — a bbox is not
    invented. A third argument is refused (Tangent has no
    offset and is not Symmetric). Unary Tangent is not Diameter.
    Assembly Tangent is an honest refuse — not a mate. Emit of
    Symmetric / Parallel stays those names — Tangent is not
    invented from another residual, AABB, or pose. Not a redo
    of #1167 / #1162 / #1155 / #1150 / #1141 / #681.
    """

    def test_sketch_circle_line_tangent_consumes(self):
        """Circle–line Tangent is the residual — consume, do not invent AABB."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((6.0 * inch, 0.0 * inch), fixed=True)\n'
            'L = Line(A, B)\n'
            'O = Point((3.0 * inch, 2.0 * inch))\n'
            'C = Circle(O, 1.0 * inch)\n'
            'AddConstraint(Diameter(C, 2.0 * inch))\n'
            'AddConstraint(Tangent(C, L))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'Tangent' in w and 'emit-only' in w for w in result.warnings)
        assert not any(
            'sketch Tangent' in w and 'AABB' in w for w in result.warnings)
        ox, oy = result.positions['O']
        assert ox == pytest.approx(3.0 * INCH_SI, abs=1e-5)
        assert abs(oy) == pytest.approx(1.0 * INCH_SI, rel=1e-3)
        assert oy != pytest.approx(2.0 * INCH_SI, abs=1e-4)

    def test_sketch_line_circle_tangent_consumes(self):
        """Argument order does not invent a different residual."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((6.0 * inch, 0.0 * inch), fixed=True)\n'
            'L = Line(A, B)\n'
            'O = Point((3.0 * inch, 2.0 * inch))\n'
            'C = Circle(O, 1.0 * inch)\n'
            'AddConstraint(Diameter(C, 2.0 * inch))\n'
            'AddConstraint(Tangent(L, C))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'Tangent' in w and 'emit-only' in w for w in result.warnings)
        ox, oy = result.positions['O']
        assert ox == pytest.approx(3.0 * INCH_SI, abs=1e-5)
        assert abs(oy) == pytest.approx(1.0 * INCH_SI, rel=1e-3)

    def test_sketch_circle_circle_tangent_consumes(self):
        """Circle–circle Tangent is the residual — consume."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((4.0 * inch, 0.0 * inch))\n'
            'C1 = Circle(O, 1.0 * inch)\n'
            'C2 = Circle(P, 1.0 * inch)\n'
            'AddConstraint(Diameter(C1, 2.0 * inch))\n'
            'AddConstraint(Diameter(C2, 2.0 * inch))\n'
            'AddConstraint(Tangent(C1, C2))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'Tangent' in w and 'emit-only' in w for w in result.warnings)
        assert not any(
            'sketch Tangent' in w and 'AABB' in w for w in result.warnings)
        ox, oy = result.positions['O']
        px, py = result.positions['P']
        dist = math.hypot(px - ox, py - oy)
        assert dist == pytest.approx(2.0 * INCH_SI, rel=1e-3)
        assert px != pytest.approx(4.0 * INCH_SI, abs=1e-4)

    def test_construction_unwraps_for_tangent(self):
        """Construction wrappers unwrap — Tangent still consumes."""
        sk = _sketch()
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(6.0 * inch, 0.0 * inch, name='B')
        line = sk.line(a, b, name='L')
        centre = sk.point(3.0 * inch, 2.0 * inch, name='O')
        circle = sk.circle(centre, 1.0 * inch, name='C')
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(b),
            sk.radius(circle) == 1.0 * inch,
            sk.tangent(sk.construction(circle), line),
        )
        text = emit_aidl(sk)
        assert 'AddConstraint(Tangent(C, L))\n' in text
        assert 'construction' not in text
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'sketch Tangent' in w and 'AABB' in w for w in result.warnings)
        ox, oy = result.positions['O']
        assert ox == pytest.approx(3.0 * INCH_SI, abs=1e-5)
        assert abs(oy) == pytest.approx(1.0 * INCH_SI, rel=1e-3)

    def test_sketch_point_point_tangent_is_refused(self):
        """Two points are not a circle–line Tangent residual."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 2.0 * inch), fixed=True)\n'
            'AddConstraint(Tangent(A, B))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Tangent' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)

    def test_sketch_mixed_tangent_is_refused(self):
        """Point vs line bbox is not one circle–line residual."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'L1 = Line(B, C)\n'
            'AddConstraint(Tangent(A, L1))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Tangent' in w and 'mixed' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)

    def test_sketch_two_line_tangent_is_refused(self):
        """Two lines are not circle–line Tangent — Parallel is not invented."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'D = Point((3.0 * inch, 3.0 * inch))\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(C, D)\n'
            'AddConstraint(Tangent(L1, L2))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Tangent' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Parallel' in w for w in result.warnings)
        dx, dy = result.positions['D']
        assert dx == pytest.approx(3.0 * INCH_SI, rel=1e-9)
        assert dy == pytest.approx(3.0 * INCH_SI, rel=1e-9)

    def test_sketch_unary_tangent_is_refused(self):
        """A lone circle is not a Tangent residual — Diameter is not invented."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((2.0 * inch, 1.0 * inch))\n'
            'outer = Circle(P, 0.5 * inch)\n'
            'AddConstraint(Tangent(outer))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Tangent' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Diameter' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert py == pytest.approx(1.0 * INCH_SI, rel=1e-9)

    def test_sketch_tangent_third_arg_is_refused(self):
        """An authored length does not invent a Tangent offset."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((6.0 * inch, 0.0 * inch), fixed=True)\n'
            'L = Line(A, B)\n'
            'O = Point((3.0 * inch, 2.0 * inch))\n'
            'C = Circle(O, 1.0 * inch)\n'
            'AddConstraint(Tangent(C, L, 0.375 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Tangent' in w and 'no AABB invent' in w for w in result.warnings)
        ox, oy = result.positions['O']
        assert ox == pytest.approx(3.0 * INCH_SI, rel=1e-9)
        assert oy == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_drawing_child_sketch_tangent_consumes(self):
        solid = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((6.0 * inch, 0.0 * inch), fixed=True)\n'
            'L = Line(A, B)\n'
            'O = Point((3.0 * inch, 2.0 * inch))\n'
            'C = Circle(O, 1.0 * inch)\n'
            'AddConstraint(Diameter(C, 2.0 * inch))\n'
            'AddConstraint(Tangent(C, L))\n'
        )
        result = solve_aidl(_wrap_as_drawing(solid, ident='part'))
        assert result.converged, result.summary()
        assert not any(
            'Tangent' in w and 'emit-only' in w for w in result.warnings)
        ox, oy = result.positions['O']
        assert ox == pytest.approx(3.0 * INCH_SI, abs=1e-5)
        assert abs(oy) == pytest.approx(1.0 * INCH_SI, rel=1e-3)

    def test_assembly_tangent_is_refused_no_mates(self):
        """Do not alias Tangent to a mate or invent AABB faces."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(Tangent(left, right))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert any(
            'Tangent' in w and 'no AABB invent' in w for w in skipped)
        assert not any('emit-only' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert asm.mates == []

class TestAidlDiameterHonesty:
    """Named Diameter consume or honest refuse — no AABB invent.

    Diameter is AIDL's unary circle residual (deGravity/aidl;
    value is 2r). First unused dedicated sketch-residual
    honesty after Tangent (#1172) closed the circle–line /
    circle–circle sibling. Unary Tangent refuse is not
    Diameter — this slice is Diameter consume / honest
    refuse. Sketch Diameter consumes when the operand is a
    circle (construction unwraps) and refuses line / point
    — a bbox is not invented. Diameter on a line is not
    Length. Two-entity Diameter is not Tangent. A third
    argument is refused (Diameter has no offset and is not
    Symmetric). Assembly Diameter is an honest refuse —
    not a mate. Emit of Tangent / Symmetric / Length /
    Parallel stays those names — Diameter is not invented
    from another residual, AABB, or pose. Not a redo of
    #1172 / #1167 / #1162 / #1155 / #1150 / #1141 / #681.
    """

    def test_sketch_circle_diameter_consumes(self):
        """Unary circle Diameter is the residual — consume, do not invent AABB."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((1.0 * inch, 0.0 * inch))\n'
            'C = Circle(O, 1.0 * inch)\n'
            'L = Line(O, P)\n'
            'AddConstraint(Horizontal(L))\n'
            'AddConstraint(Coincident(P, C))\n'
            'AddConstraint(Diameter(C, 4.0 * inch))\n'
        )
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'Diameter' in w and 'emit-only' in w for w in result.warnings)
        assert not any(
            'sketch Diameter' in w and 'AABB' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(2.0 * INCH_SI, rel=1e-3)
        assert py == pytest.approx(0.0, abs=1e-6)
        assert px != pytest.approx(1.0 * INCH_SI, abs=1e-4)

    def test_construction_unwraps_for_diameter(self):
        """Construction wrappers unwrap — Diameter still consumes."""
        sk = _sketch()
        o = sk.point(0.0 * inch, 0.0 * inch, name='O')
        raw = sk.circle(o, 1.0 * inch, name='C')
        p = sk.point(1.0 * inch, 0.0 * inch, name='P')
        spoke = sk.line(o, p, name='L')
        sk.constrain(
            sk.fixed_point(o),
            sk.horizontal(spoke),
            sk.on_curve(p, raw),
            sk.radius(sk.construction(raw)) == 2.0 * inch,
        )
        text = emit_aidl(sk)
        assert 'AddConstraint(Diameter(C, 4.0 * inch))\n' in text
        assert 'construction' not in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'sketch Diameter' in w and 'AABB' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(2.0 * INCH_SI, rel=1e-3)
        assert py == pytest.approx(0.0, abs=1e-6)

    def test_sketch_line_diameter_is_refused(self):
        """A line is not a unary circle Diameter — Length is not invented."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Horizontal(L))\n'
            'AddConstraint(Diameter(L, 5.0 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Diameter' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(0.0, abs=1e-12)

    def test_sketch_point_diameter_is_refused(self):
        """A point is not a unary circle Diameter residual."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 2.0 * inch), fixed=True)\n'
            'AddConstraint(Diameter(A, 4.0 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Diameter' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)

    def test_sketch_circle_line_diameter_is_refused(self):
        """Circle–line Diameter is not Tangent — do not invent the residual."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((6.0 * inch, 0.0 * inch), fixed=True)\n'
            'L = Line(A, B)\n'
            'O = Point((3.0 * inch, 2.0 * inch))\n'
            'C = Circle(O, 1.0 * inch)\n'
            'AddConstraint(Diameter(C, L))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Diameter' in w and 'mixed' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('Tangent' in w for w in result.warnings)
        ox, oy = result.positions['O']
        assert ox == pytest.approx(3.0 * INCH_SI, rel=1e-9)
        assert oy == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_two_circle_diameter_is_refused(self):
        """Two circles are not unary Diameter — Tangent is not invented."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((4.0 * inch, 0.0 * inch))\n'
            'C1 = Circle(O, 1.0 * inch)\n'
            'C2 = Circle(P, 1.0 * inch)\n'
            'AddConstraint(Diameter(C1, C2))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Diameter' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Tangent' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert py == pytest.approx(0.0, abs=1e-12)

    def test_sketch_two_line_diameter_is_refused(self):
        """Two lines are not unary Diameter — Parallel is not invented."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'D = Point((3.0 * inch, 3.0 * inch))\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(C, D)\n'
            'AddConstraint(Diameter(L1, L2))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Diameter' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Parallel' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        dx, dy = result.positions['D']
        assert dx == pytest.approx(3.0 * INCH_SI, rel=1e-9)
        assert dy == pytest.approx(3.0 * INCH_SI, rel=1e-9)

    def test_sketch_unary_diameter_is_refused(self):
        """A lone circle is not a Diameter residual — Tangent is not invented."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((2.0 * inch, 1.0 * inch))\n'
            'outer = Circle(P, 0.5 * inch)\n'
            'AddConstraint(Diameter(outer))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Diameter' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Tangent' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert py == pytest.approx(1.0 * INCH_SI, rel=1e-9)

    def test_sketch_diameter_third_arg_is_refused(self):
        """An authored length does not invent a Diameter offset."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((1.0 * inch, 0.0 * inch))\n'
            'C = Circle(O, 1.0 * inch)\n'
            'AddConstraint(Coincident(P, C))\n'
            'AddConstraint(Diameter(C, 4.0 * inch, 0.375 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Diameter' in w and 'no AABB invent' in w for w in result.warnings)
        px, py = result.positions['P']
        assert math.hypot(px, py) == pytest.approx(1.0 * INCH_SI, rel=1e-3)

    def test_drawing_child_sketch_diameter_consumes(self):
        solid = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((1.0 * inch, 0.0 * inch))\n'
            'C = Circle(O, 1.0 * inch)\n'
            'L = Line(O, P)\n'
            'AddConstraint(Horizontal(L))\n'
            'AddConstraint(Coincident(P, C))\n'
            'AddConstraint(Diameter(C, 4.0 * inch))\n'
        )
        result = solve_aidl(_wrap_as_drawing(solid, ident='part'))
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'Diameter' in w and 'emit-only' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(2.0 * INCH_SI, rel=1e-3)
        assert py == pytest.approx(0.0, abs=1e-6)

    def test_assembly_diameter_is_refused_no_mates(self):
        """Do not alias Diameter to a mate or invent AABB faces."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(Diameter(left, right))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert any(
            'Diameter' in w and 'no AABB invent' in w for w in skipped)
        assert not any('emit-only' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert asm.mates == []

class TestAidlLengthHonesty:
    """Named Length consume or honest refuse — no AABB invent.

    Length is Kenforma's unary line residual (AIDL has no Length
    ctor; spelled like Diameter). First unused dedicated
    sketch-residual honesty after Diameter (#1181) closed the
    unary circle sibling. Circle Length refuse is not Diameter
    — this slice is Length consume / honest refuse. Sketch
    Length consumes when the operand is a line (construction
    unwraps) and refuses circle / point — a bbox is not
    invented. Length on a circle is not Diameter. Two-entity
    Length is not Tangent. A third argument is refused (Length
    has no offset and is not Equal). Assembly Length is an
    honest refuse — not a mate. Emit of Diameter / Tangent /
    Equal stays those names — Length is not invented from
    another residual, AABB, or pose. Not a redo of #1181 /
    #1172 / #1167 / #743. No AABB invent.
    """

    def test_sketch_line_length_consumes(self):
        """Unary line Length is the residual — consume, do not invent AABB."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Horizontal(L))\n'
            'AddConstraint(Length(L, 5.0 * inch))\n'
        )
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'Length' in w and 'emit-only' in w for w in result.warnings)
        assert not any(
            'sketch Length' in w and 'AABB' in w for w in result.warnings)
        ax, ay = result.positions['A']
        bx, by = result.positions['B']
        assert abs(bx - ax) == pytest.approx(5.0 * INCH_SI, rel=1e-3)
        assert ay == pytest.approx(by, abs=1e-6)
        assert bx != pytest.approx(4.0 * INCH_SI, abs=1e-4)

    def test_construction_unwraps_for_length(self):
        """Construction wrappers unwrap — Length still consumes."""
        sk = _sketch()
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 0.0 * inch, name='B')
        raw = sk.line(a, b, name='L')
        sk.constrain(
            sk.fixed_point(a),
            sk.horizontal(raw),
            sk.length(sk.construction(raw)) == 5.0 * inch,
        )
        text = emit_aidl(sk)
        assert 'AddConstraint(Length(L, 5.0 * inch))\n' in text
        assert 'construction' not in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'sketch Length' in w and 'AABB' in w for w in result.warnings)
        ax, ay = result.positions['A']
        bx, by = result.positions['B']
        assert abs(bx - ax) == pytest.approx(5.0 * INCH_SI, rel=1e-3)
        assert ay == pytest.approx(by, abs=1e-6)

    def test_sketch_point_length_is_refused(self):
        """A point is not a unary line Length residual."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 2.0 * inch), fixed=True)\n'
            'AddConstraint(Length(A, 4.0 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Length' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)

    def test_sketch_circle_line_length_is_refused(self):
        """Circle–line Length is not Tangent — do not invent the residual."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((6.0 * inch, 0.0 * inch), fixed=True)\n'
            'L = Line(A, B)\n'
            'O = Point((3.0 * inch, 2.0 * inch))\n'
            'C = Circle(O, 1.0 * inch)\n'
            'AddConstraint(Length(C, L))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Length' in w and 'mixed' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('Tangent' in w for w in result.warnings)
        assert not any('Diameter' in w for w in result.warnings)
        ox, oy = result.positions['O']
        assert ox == pytest.approx(3.0 * INCH_SI, rel=1e-9)
        assert oy == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_two_circle_length_is_refused(self):
        """Two circles are not unary Length — Tangent is not invented."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((4.0 * inch, 0.0 * inch))\n'
            'C1 = Circle(O, 1.0 * inch)\n'
            'C2 = Circle(P, 1.0 * inch)\n'
            'AddConstraint(Length(C1, C2))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Length' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Tangent' in w for w in result.warnings)
        assert not any('Diameter' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert py == pytest.approx(0.0, abs=1e-12)

    def test_sketch_two_line_length_is_refused(self):
        """Two lines are not unary Length — Equal is not invented."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'D = Point((3.0 * inch, 3.0 * inch))\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(C, D)\n'
            'AddConstraint(Length(L1, L2))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Length' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Equal' in w for w in result.warnings)
        assert not any('Parallel' in w for w in result.warnings)
        dx, dy = result.positions['D']
        assert dx == pytest.approx(3.0 * INCH_SI, rel=1e-9)
        assert dy == pytest.approx(3.0 * INCH_SI, rel=1e-9)

    def test_sketch_unary_length_is_refused(self):
        """A lone line is not a Length residual — Diameter is not invented."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Horizontal(L))\n'
            'AddConstraint(Length(L))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Length' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Diameter' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(0.0, abs=1e-12)

    def test_sketch_length_third_arg_is_refused(self):
        """An authored length does not invent a Length offset."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Horizontal(L))\n'
            'AddConstraint(Length(L, 5.0 * inch, 0.375 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Length' in w and 'no AABB invent' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(0.0, abs=1e-12)

    def test_sketch_diameter_and_circle_length_refuses_are_not_one_skip(self):
        """Sketch Diameter consume and circle Length refuse are not one skip."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((1.0 * inch, 0.0 * inch))\n'
            'C = Circle(O, 1.0 * inch)\n'
            'Spoke = Line(O, P)\n'
            'AddConstraint(Horizontal(Spoke))\n'
            'AddConstraint(Coincident(P, C))\n'
            'AddConstraint(Diameter(C, 4.0 * inch))\n'
            'A = Point((0.0 * inch, 4.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 4.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Horizontal(L))\n'
            'AddConstraint(Length(L, 5.0 * inch))\n'
            'Q = Point((0.0 * inch, 6.0 * inch), fixed=True)\n'
            'outer = Circle(Q, 0.5 * inch)\n'
            'AddConstraint(Length(outer, 4.0 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Length' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any(
            'Diameter' in w and 'AABB' in w for w in result.warnings)
        assert not any(
            'sketch Diameter' in w and 'mixed' in w
            for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(2.0 * INCH_SI, rel=1e-3)
        assert py == pytest.approx(0.0, abs=1e-6)
        ax, ay = result.positions['A']
        bx, by = result.positions['B']
        assert abs(bx - ax) == pytest.approx(5.0 * INCH_SI, rel=1e-3)
        assert ay == pytest.approx(by, abs=1e-6)

    def test_drawing_child_sketch_length_consumes(self):
        solid = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Horizontal(L))\n'
            'AddConstraint(Length(L, 5.0 * inch))\n'
        )
        result = solve_aidl(_wrap_as_drawing(solid, ident='part'))
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'Length' in w and 'emit-only' in w for w in result.warnings)
        ax, ay = result.positions['A']
        bx, by = result.positions['B']
        assert abs(bx - ax) == pytest.approx(5.0 * INCH_SI, rel=1e-3)
        assert ay == pytest.approx(by, abs=1e-6)

    def test_assembly_length_is_refused_no_mates(self):
        """Do not alias Length to a mate or invent AABB faces."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(Length(left, right))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert any(
            'Length' in w and 'no AABB invent' in w for w in skipped)
        assert not any('emit-only' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert asm.mates == []

class TestAidlEqualHonesty:
    """Named Equal consume or honest refuse — no AABB invent.

    Equal is Kenforma's two-line residual (squared lengths
    equal). First unused dedicated sketch-residual honesty
    after Length (#1186) closed the unary line sibling.
    Two-entity / third-arg Length refuse is not Equal —
    this slice is Equal consume / honest refuse. Sketch
    Equal consumes when both operands are lines
    (construction unwraps) and refuses mixed / point /
    circle — a bbox is not invented. Equal on circles is
    not Diameter. Line–circle Equal is not Tangent. Unary
    Equal is not Length. A third argument is refused
    (Equal has no offset and is not Length). Assembly
    Equal is an honest refuse — not a mate. Emit of
    Length / Diameter / Tangent stays those names —
    Equal is not invented from another residual, AABB, or
    pose. Not a redo of #1186 / #1181 / #1172 / #743.
    No AABB invent.
    """

    def test_sketch_line_line_equal_consumes(self):
        """Two-line Equal is the residual — consume, do not invent AABB."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'D = Point((2.0 * inch, 2.0 * inch))\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(C, D)\n'
            'AddConstraint(Horizontal(L2))\n'
            'AddConstraint(Equal(L1, L2))\n'
        )
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'Equal' in w and 'emit-only' in w for w in result.warnings)
        assert not any(
            'sketch Equal' in w and 'AABB' in w for w in result.warnings)
        ax, _ay = result.positions['A']
        bx, _by = result.positions['B']
        cx, cy = result.positions['C']
        dx, dy = result.positions['D']
        assert abs(bx - ax) == pytest.approx(abs(dx - cx), rel=1e-3)
        assert abs(dx - cx) == pytest.approx(4.0 * INCH_SI, rel=1e-3)
        assert dy == pytest.approx(2.0 * INCH_SI, abs=1e-5)
        assert cy == pytest.approx(2.0 * INCH_SI, abs=1e-5)
        assert dx != pytest.approx(2.0 * INCH_SI, abs=1e-4)

    def test_construction_unwraps_for_equal(self):
        """Construction wrappers unwrap — Equal still consumes."""
        sk = _sketch()
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 0.0 * inch, name='B')
        c = sk.point(0.0 * inch, 2.0 * inch, name='C')
        d = sk.point(2.0 * inch, 2.0 * inch, name='D')
        l1 = sk.line(a, b, name='L1')
        raw = sk.line(c, d, name='L2')
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(b),
            sk.fixed_point(c),
            sk.horizontal(raw),
            sk.equal(l1, sk.construction(raw)),
        )
        text = emit_aidl(sk)
        assert 'AddConstraint(Equal(L1, L2))\n' in text
        assert 'construction' not in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'sketch Equal' in w and 'AABB' in w for w in result.warnings)
        cx, cy = result.positions['C']
        dx, dy = result.positions['D']
        assert abs(dx - cx) == pytest.approx(4.0 * INCH_SI, rel=1e-3)
        assert dy == pytest.approx(cy, abs=1e-6)

    def test_sketch_point_point_equal_is_refused(self):
        """Two points are not a two-line Equal residual."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 2.0 * inch), fixed=True)\n'
            'AddConstraint(Equal(A, B))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Equal' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)

    def test_sketch_mixed_equal_is_refused(self):
        """Point vs line bbox is not one two-line residual."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'L1 = Line(B, C)\n'
            'AddConstraint(Equal(A, L1))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Equal' in w and 'mixed' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)

    def test_sketch_circle_circle_equal_is_refused(self):
        """Two circles are not two-line Equal — Diameter is not invented."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((4.0 * inch, 0.0 * inch))\n'
            'C1 = Circle(O, 1.0 * inch)\n'
            'C2 = Circle(P, 2.0 * inch)\n'
            'AddConstraint(Equal(C1, C2))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Equal' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Diameter' in w for w in result.warnings)
        assert not any('Tangent' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert py == pytest.approx(0.0, abs=1e-12)

    def test_sketch_unary_equal_is_refused(self):
        """A lone line is not an Equal residual — Length is not invented."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Horizontal(L))\n'
            'AddConstraint(Equal(L))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Equal' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        assert not any('Diameter' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(0.0, abs=1e-12)

    def test_sketch_equal_span_is_not_length(self):
        """Equal(line, span) is not Length — do not invent the unary."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Horizontal(L))\n'
            'AddConstraint(Equal(L, 5.0 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Equal' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(0.0, abs=1e-12)

    def test_sketch_equal_third_arg_is_refused(self):
        """An authored length does not invent an Equal offset."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'D = Point((2.0 * inch, 2.0 * inch))\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(C, D)\n'
            'AddConstraint(Horizontal(L2))\n'
            'AddConstraint(Equal(L1, L2, 0.375 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Equal' in w and 'no AABB invent' in w for w in result.warnings)
        dx, dy = result.positions['D']
        assert dx == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert dy == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_drawing_child_sketch_equal_consumes(self):
        solid = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'D = Point((2.0 * inch, 2.0 * inch))\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(C, D)\n'
            'AddConstraint(Horizontal(L2))\n'
            'AddConstraint(Equal(L1, L2))\n'
        )
        result = solve_aidl(_wrap_as_drawing(solid, ident='part'))
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'Equal' in w and 'emit-only' in w for w in result.warnings)
        cx, cy = result.positions['C']
        dx, dy = result.positions['D']
        assert abs(dx - cx) == pytest.approx(4.0 * INCH_SI, rel=1e-3)
        assert dy == pytest.approx(cy, abs=1e-6)

    def test_assembly_equal_is_refused_no_mates(self):
        """Do not alias Equal to a mate or invent AABB faces."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(Equal(left, right))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert any(
            'Equal' in w and 'no AABB invent' in w for w in skipped)
        assert not any('emit-only' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert asm.mates == []

class TestAidlEqualLengthHonesty:
    """Named EqualLength consume or honest refuse — no AABB invent.

    Wave 204 leftover after #1328 Arc: Point / Line / Circle /
    Arc basic geometry seats are closed. Walking unused
    deGravity/aidl constructors, EqualLength is the first
    unused constraint leftover (immediately after Equal).
    Authored ``EqualLength(A, B)`` consumes as ``sk.equal``
    when both operands are lines. Line–circle / line–arc /
    circle–circle / point / unary / valued EqualLength
    refuse — do not invent Length, Diameter, Tangent,
    Radius, Hole Diameter, or mates. A line–circle pair
    does not invent circumference-as-length. Kenforma
    ``sk.equal`` emit stays ``Equal`` — ``EqualLength`` is
    not invented. Spotface is not a ``Part.hole`` kind.
    Assembly Hole stays skipped (not a mate). Not a redo
    of #1328 / #1321 / #1310 / #1301 / #1297 / #1191.
    No AABB invent.
    """

    def test_sketch_line_line_equallength_consumes(self):
        """Two-line EqualLength is the residual — consume, do not invent AABB."""
        result = solve_aidl(_equallength_off_target())
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any('emit-only' in w for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        assert not any(
            'EqualLength' in w and 'AABB' in w for w in result.warnings)
        assert not any('Hole' in w for w in result.warnings)
        ax, _ay = result.positions['A']
        bx, _by = result.positions['B']
        cx, cy = result.positions['C']
        dx, dy = result.positions['D']
        assert abs(bx - ax) == pytest.approx(abs(dx - cx), rel=1e-3)
        assert abs(dx - cx) == pytest.approx(4.0 * INCH_SI, rel=1e-3)
        assert dy == pytest.approx(2.0 * INCH_SI, abs=1e-5)
        assert cy == pytest.approx(2.0 * INCH_SI, abs=1e-5)
        assert dx != pytest.approx(2.0 * INCH_SI, abs=1e-4)

    def test_drawing_child_solid_equallength_still_consumes(self):
        """Drawing-child Solid EqualLength flatten stays beside the leftover."""
        result = solve_aidl(
            _wrap_as_drawing(_equallength_off_target(), ident='part'))
        assert result.status.name == 'CONVERGED', result.summary()
        cx, cy = result.positions['C']
        dx, dy = result.positions['D']
        assert abs(dx - cx) == pytest.approx(4.0 * INCH_SI, rel=1e-3)
        assert dy == pytest.approx(cy, abs=1e-6)

    def test_sketch_line_arc_equallength_is_refused(self):
        """Line–arc EqualLength does not invent arc-length / Radius / Hole."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'S = Point((1.0 * inch, 0.0 * inch), fixed=True)\n'
            'E = Point((0.0 * inch, 1.0 * inch), fixed=True)\n'
            'A = Arc(O, S, E)\n'
            'P = Point((4.0 * inch, 0.0 * inch))\n'
            'L = Line(O, P)\n'
            'AddConstraint(Horizontal(L))\n'
            'AddConstraint(EqualLength(L, A))\n'
        )
        result = solve_aidl(text)
        assert any(
            'EqualLength' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('sketch Radius' in w for w in result.warnings)
        assert not any('Hole' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert py == pytest.approx(0.0, abs=1e-12)

    def test_sketch_equallength_span_is_not_length(self):
        """EqualLength(line, span) is not Length — do not invent the unary."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Horizontal(L))\n'
            'AddConstraint(EqualLength(L, 5.0 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'EqualLength' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('sketch Length' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(0.0, abs=1e-12)

    def test_assembly_equallength_is_refused_no_mates(self):
        """Do not alias EqualLength to a mate or invent AABB faces."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(EqualLength(left, right))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert any(
            'EqualLength' in w and 'no AABB invent' in w for w in skipped)
        assert not any('emit-only' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert not any('Hole' in w for w in skipped)
        assert asm.mates == []

    def test_empty_drawing_root_hole_still_skips_beside_equallength(self):
        """#1321 empty Drawing-root Hole still skips; EqualLength is not a fake bore."""
        result = solve_aidl(
            'Drawing("sheet")\n'
            'h = Hole("h")\n'
        )
        assert result.converged
        assert any(
            'Hole' in w and 'skips' in w for w in result.warnings)
        refused = solve_aidl(_equallength_line_circle_refuse())
        assert any(
            'EqualLength' in w and 'no AABB invent' in w
            for w in refused.warnings)

    def test_part_hole_emit_stays_circle_not_equallength(self):
        """Kenforma Part.hole emit does not invent EqualLength or spotface."""
        text = emit_aidl(_plate_with_hole())
        assert 'EqualLength' not in text
        assert 'spotface' not in text
        assert 'AddConstraint(Diameter(Hole1_circ, 9.0 * mm))\n' in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()

class TestAidlEqualRadiusHonesty:
    """Named EqualRadius consume or honest refuse — no AABB invent.

    Wave 205 leftover after #1332 EqualLength: walking unused
    deGravity/aidl constructors, EqualRadius is the first
    unused constraint leftover (immediately after
    EqualLength). Authored ``EqualRadius(A, B)`` consumes
    as ``sk.equal`` when both operands are circles or
    arcs. Line–line / line–circle / line–arc / point /
    unary / valued EqualRadius refuse — do not invent
    EqualLength, Length, Diameter, Tangent, Radius, Hole
    Diameter, or mates. A line–circle pair does not
    invent circumference-as-radius. Kenforma ``sk.equal``
    emit stays ``Equal`` — ``EqualRadius`` is not
    invented. Spotface is not a ``Part.hole`` kind.
    Assembly Hole stays skipped (not a mate). Not a redo
    of #1332 / #1328 / #1321 / #1191 / Hole Diameter.
    No AABB invent.
    """

    def test_sketch_circle_circle_equalradius_consumes(self):
        """Two-circle EqualRadius is the residual — consume, do not invent AABB."""
        result = solve_aidl(_equalradius_off_target())
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any('emit-only' in w for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        assert not any(
            'EqualRadius' in w and 'AABB' in w for w in result.warnings)
        assert not any('Hole' in w for w in result.warnings)
        qx, qy = result.positions['Q']
        assert qx == pytest.approx(6.0 * INCH_SI, rel=1e-3)
        assert qy == pytest.approx(0.0, abs=1e-6)
        assert qx != pytest.approx(5.0 * INCH_SI, abs=1e-4)

    def test_sketch_circle_arc_equalradius_consumes(self):
        """Circle–arc EqualRadius is the same radius residual."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'S = Point((2.0 * inch, 0.0 * inch), fixed=True)\n'
            'E = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'A = Arc(O, S, E)\n'
            'P = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Circle(P, 1.0 * inch)\n'
            'Q = Point((5.0 * inch, 0.0 * inch))\n'
            'L = Line(P, Q)\n'
            'AddConstraint(Coincident(S, A))\n'
            'AddConstraint(Horizontal(L))\n'
            'AddConstraint(Coincident(Q, C))\n'
            'AddConstraint(EqualRadius(A, C))\n'
        )
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()
        qx, qy = result.positions['Q']
        assert qx == pytest.approx(6.0 * INCH_SI, rel=1e-3)
        assert qy == pytest.approx(0.0, abs=1e-6)

    def test_sketch_from_aidl_reconstructs_authored_equalradius(self):
        """Authored EqualRadius becomes ``sk.equal``; aliases are not invented."""
        sketch, skipped = sketch_from_aidl(_equalradius_off_target())
        assert not any('unknown constructor' in w for w in skipped)
        kinds = {expr.kind for expr in sketch.constraints}
        assert 'equal' in kinds
        assert not any('EqualLength' in w for w in skipped)
        assert not any('Radius' in w and 'AABB' in w for w in skipped)
        assert not any('Diameter' in w for w in skipped)
        assert not any('Hole' in w for w in skipped)

    def test_sketch_line_circle_equalradius_is_refused(self):
        """Line–circle EqualRadius is not Length / Diameter / Tangent / Hole."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((6.0 * inch, 0.0 * inch), fixed=True)\n'
            'L = Line(A, B)\n'
            'O = Point((3.0 * inch, 2.0 * inch))\n'
            'C = Circle(O, 1.0 * inch)\n'
            'AddConstraint(EqualRadius(C, L))\n'
        )
        result = solve_aidl(text)
        assert any(
            'EqualRadius' in w and 'mixed' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        assert not any('sketch Length' in w for w in result.warnings)
        assert not any('sketch Diameter' in w for w in result.warnings)
        assert not any('Tangent' in w for w in result.warnings)
        assert not any('Hole' in w for w in result.warnings)
        ox, oy = result.positions['O']
        assert ox == pytest.approx(3.0 * INCH_SI, rel=1e-9)
        assert oy == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_point_point_equalradius_is_refused(self):
        """Two points are not a two-circle EqualRadius residual."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 2.0 * inch), fixed=True)\n'
            'AddConstraint(EqualRadius(A, B))\n'
        )
        result = solve_aidl(text)
        assert any(
            'EqualRadius' in w and 'no AABB invent' in w
            for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)

    def test_sketch_line_arc_equalradius_is_refused(self):
        """Line–arc EqualRadius does not invent arc-length / Radius / Hole."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'S = Point((1.0 * inch, 0.0 * inch), fixed=True)\n'
            'E = Point((0.0 * inch, 1.0 * inch), fixed=True)\n'
            'A = Arc(O, S, E)\n'
            'P = Point((4.0 * inch, 0.0 * inch))\n'
            'L = Line(O, P)\n'
            'AddConstraint(Horizontal(L))\n'
            'AddConstraint(EqualRadius(L, A))\n'
        )
        result = solve_aidl(text)
        assert any(
            'EqualRadius' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('sketch Radius' in w for w in result.warnings)
        assert not any('Hole' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert py == pytest.approx(0.0, abs=1e-12)

    def test_sketch_unary_equalradius_is_refused(self):
        """A lone circle is not EqualRadius — Radius / Diameter are not invented."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((1.0 * inch, 0.0 * inch))\n'
            'C = Circle(O, 1.0 * inch)\n'
            'L = Line(O, P)\n'
            'AddConstraint(Horizontal(L))\n'
            'AddConstraint(Coincident(P, C))\n'
            'AddConstraint(EqualRadius(C))\n'
        )
        result = solve_aidl(text)
        assert any(
            'EqualRadius' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('sketch Radius' in w for w in result.warnings)
        assert not any('sketch Diameter' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(1.0 * INCH_SI, rel=1e-9)
        assert py == pytest.approx(0.0, abs=1e-12)

    def test_sketch_equalradius_span_is_not_radius(self):
        """EqualRadius(circle, span) is not Radius — do not invent the unary."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((1.0 * inch, 0.0 * inch))\n'
            'C = Circle(O, 1.0 * inch)\n'
            'L = Line(O, P)\n'
            'AddConstraint(Horizontal(L))\n'
            'AddConstraint(Coincident(P, C))\n'
            'AddConstraint(EqualRadius(C, 2.0 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'EqualRadius' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('sketch Radius' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(1.0 * INCH_SI, rel=1e-9)
        assert py == pytest.approx(0.0, abs=1e-12)

    def test_assembly_equalradius_is_refused_no_mates(self):
        """Do not alias EqualRadius to a mate or invent AABB faces."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(EqualRadius(left, right))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert any(
            'EqualRadius' in w and 'no AABB invent' in w for w in skipped)
        assert not any('emit-only' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert not any('Hole' in w for w in skipped)
        assert asm.mates == []

    def test_empty_drawing_root_hole_still_skips_beside_equalradius(self):
        """#1321 empty Drawing-root Hole still skips; EqualRadius is not a fake bore."""
        result = solve_aidl(
            'Drawing("sheet")\n'
            'h = Hole("h")\n'
        )
        assert result.converged
        assert any(
            'Hole' in w and 'skips' in w for w in result.warnings)
        refused = solve_aidl(_equalradius_line_line_refuse())
        assert any(
            'EqualRadius' in w and 'no AABB invent' in w
            for w in refused.warnings)

    def test_part_hole_emit_stays_circle_not_equalradius(self):
        """Kenforma Part.hole emit does not invent EqualRadius or spotface."""
        text = emit_aidl(_plate_with_hole())
        assert 'EqualRadius' not in text
        assert 'spotface' not in text
        assert 'AddConstraint(Diameter(Hole1_circ, 9.0 * mm))\n' in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()

class TestAidlEqualAngleHonesty:
    """Named EqualAngle consume or honest refuse — no AABB invent.

    Wave 206 leftover after #1340 EqualRadius: walking unused
    deGravity/aidl constructors, EqualAngle is the first
    unused constraint leftover (immediately after
    EqualRadius). Authored ``EqualAngle(A1, B1, A2, B2)``
    consumes as ``sk.equal_angle`` when all four operands
    are lines. Two-line / point / circle / mixed / unary
    / valued EqualAngle refuse — do not invent Angle,
    Equal, EqualLength, EqualRadius, Parallel, Length,
    Diameter, Hole Diameter, or mates. A two-line pair
    does not invent a numeric Angle. Six-point forms
    refuse — unnamed lines are not invented. Kenforma
    ``sk.angle`` emit stays ``Angle`` — ``EqualAngle`` is
    not invented. Spotface is not a ``Part.hole`` kind.
    Assembly Hole stays skipped (not a mate). Not a redo
    of #1340 / #1332 / #1328 / #1191 / Hole Diameter.
    No AABB invent.
    """

    def test_sketch_four_line_equalangle_consumes(self):
        """Four-line EqualAngle is the residual — consume, do not invent AABB."""
        result = solve_aidl(_equalangle_off_target())
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any('emit-only' in w for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        assert not any(
            'EqualAngle' in w and 'AABB' in w for w in result.warnings)
        assert not any('Hole' in w for w in result.warnings)
        fx, fy = result.positions['F']
        assert fx == pytest.approx(0.0, abs=1e-5)
        assert fy == pytest.approx(5.0 * INCH_SI, abs=1e-6)
        assert fx != pytest.approx(2.0 * INCH_SI, abs=1e-4)

    def test_honest_angle_emit_still_consumes_as_angle_not_equalangle(self):
        """#1226 Angle emit stays Angle; EqualAngle is not invented."""
        sk = _two_line_angle_off_target()
        text = emit_aidl(sk)
        assert 'AddConstraint(Angle(' in text
        assert 'EqualAngle' not in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()

    def test_sketch_from_aidl_reconstructs_authored_equalangle(self):
        """Authored EqualAngle becomes ``sk.equal_angle``; aliases are not invented."""
        sketch, skipped = sketch_from_aidl(_equalangle_off_target())
        assert not any('unknown constructor' in w for w in skipped)
        kinds = {expr.kind for expr in sketch.constraints}
        assert 'equal_angle' in kinds
        assert not any('sketch Angle' in w for w in skipped)
        assert not any('EqualLength' in w for w in skipped)
        assert not any('EqualRadius' in w for w in skipped)
        assert not any('Hole' in w for w in skipped)

    def test_sketch_line_circle_equalangle_is_refused(self):
        """Line–circle EqualAngle is not Angle / EqualRadius / Tangent / Hole."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((6.0 * inch, 0.0 * inch), fixed=True)\n'
            'L = Line(A, B)\n'
            'O = Point((3.0 * inch, 2.0 * inch))\n'
            'C = Circle(O, 1.0 * inch)\n'
            'AddConstraint(EqualAngle(C, L))\n'
        )
        result = solve_aidl(text)
        assert any(
            'EqualAngle' in w and 'mixed' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        assert not any('sketch Angle' in w for w in result.warnings)
        assert not any('sketch EqualRadius' in w for w in result.warnings)
        assert not any('Tangent' in w for w in result.warnings)
        assert not any('Hole' in w for w in result.warnings)
        ox, oy = result.positions['O']
        assert ox == pytest.approx(3.0 * INCH_SI, rel=1e-9)
        assert oy == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_point_point_equalangle_is_refused(self):
        """Two points are not a four-line EqualAngle residual."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 2.0 * inch), fixed=True)\n'
            'AddConstraint(EqualAngle(A, B))\n'
        )
        result = solve_aidl(text)
        assert any(
            'EqualAngle' in w and 'no AABB invent' in w
            for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)

    def test_sketch_circle_circle_equalangle_is_refused(self):
        """Two circles are not EqualAngle — EqualRadius is not invented."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'A = Point((2.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C1 = Circle(O, 2.0 * inch)\n'
            'C2 = Circle(P, 1.0 * inch)\n'
            'Q = Point((5.0 * inch, 0.0 * inch))\n'
            'L = Line(P, Q)\n'
            'AddConstraint(Coincident(A, C1))\n'
            'AddConstraint(Horizontal(L))\n'
            'AddConstraint(Coincident(Q, C2))\n'
            'AddConstraint(EqualAngle(C1, C2))\n'
        )
        result = solve_aidl(text)
        assert any(
            'EqualAngle' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('sketch EqualRadius' in w for w in result.warnings)
        qx, qy = result.positions['Q']
        assert qx == pytest.approx(5.0 * INCH_SI, rel=1e-9)
        assert qy == pytest.approx(0.0, abs=1e-12)

    def test_sketch_unary_equalangle_is_refused(self):
        """A lone line is not EqualAngle — Angle / Length are not invented."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((2.0 * inch, 1.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Horizontal(L))\n'
            'AddConstraint(EqualAngle(L))\n'
        )
        result = solve_aidl(text)
        assert any(
            'EqualAngle' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('sketch Angle' in w for w in result.warnings)
        assert not any('sketch Length' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(0.0, abs=1e-6)

    def test_sketch_equalangle_span_is_not_angle(self):
        """EqualAngle(line, theta) is not Angle — do not invent the unary."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((2.0 * inch, 1.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Horizontal(L))\n'
            'AddConstraint(EqualAngle(L, 30.0 * degree))\n'
        )
        result = solve_aidl(text)
        assert any(
            'EqualAngle' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('sketch Angle' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(0.0, abs=1e-6)

    def test_sketch_equalangle_fifth_arg_is_refused(self):
        """An authored length does not invent an EqualAngle offset."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((0.0 * inch, 4.0 * inch), fixed=True)\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(A, C)\n'
            'D = Point((0.0 * inch, 1.0 * inch), fixed=True)\n'
            'E = Point((4.0 * inch, 1.0 * inch), fixed=True)\n'
            'F = Point((2.0 * inch, 5.0 * inch))\n'
            'G = Point((6.0 * inch, 5.0 * inch), fixed=True)\n'
            'L3 = Line(D, E)\n'
            'L4 = Line(D, F)\n'
            'H = Line(F, G)\n'
            'AddConstraint(Horizontal(H))\n'
            'AddConstraint(EqualAngle(L1, L2, L3, L4, 0.375 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'EqualAngle' in w and 'no AABB invent' in w
            for w in result.warnings)
        fx, fy = result.positions['F']
        assert fx == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert fy == pytest.approx(5.0 * INCH_SI, rel=1e-9)

    def test_sketch_six_point_equalangle_is_refused(self):
        """Six-point EqualAngle does not invent unnamed lines / Angle."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((0.0 * inch, 4.0 * inch), fixed=True)\n'
            'D = Point((0.0 * inch, 1.0 * inch), fixed=True)\n'
            'E = Point((4.0 * inch, 1.0 * inch), fixed=True)\n'
            'F = Point((2.0 * inch, 5.0 * inch))\n'
            'AddConstraint(EqualAngle(A, B, C, D, E, F))\n'
        )
        result = solve_aidl(text)
        assert any(
            'EqualAngle' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('sketch Angle' in w for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        fx, fy = result.positions['F']
        assert fx == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert fy == pytest.approx(5.0 * INCH_SI, rel=1e-9)

    def test_assembly_equalangle_is_refused_no_mates(self):
        """Do not alias EqualAngle to a mate or invent AABB faces."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(EqualAngle(left, right))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert any(
            'EqualAngle' in w and 'no AABB invent' in w for w in skipped)
        assert not any('emit-only' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert not any('Hole' in w for w in skipped)
        assert asm.mates == []

    def test_empty_drawing_root_hole_still_skips_beside_equalangle(self):
        """#1321 empty Drawing-root Hole still skips; EqualAngle is not a fake bore."""
        result = solve_aidl(
            'Drawing("sheet")\n'
            'h = Hole("h")\n'
        )
        assert result.converged
        assert any(
            'Hole' in w and 'skips' in w for w in result.warnings)
        refused = solve_aidl(_equalangle_two_line_refuse())
        assert any(
            'EqualAngle' in w and 'no AABB invent' in w
            for w in refused.warnings)

    def test_part_hole_emit_stays_circle_not_equalangle(self):
        """Kenforma Part.hole emit does not invent EqualAngle or spotface."""
        text = emit_aidl(_plate_with_hole())
        assert 'EqualAngle' not in text
        assert 'spotface' not in text
        assert 'AddConstraint(Diameter(Hole1_circ, 9.0 * mm))\n' in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()

class TestAidlEqualPointLineDistanceHonesty:
    """Named EqualPointLineDistance consume or honest refuse — no AABB invent.

    Wave 207 leftover after #1350 EqualAngle: walking unused
    deGravity/aidl constructors, EqualPointLineDistance is
    the first unused constraint leftover (immediately after
    EqualAngle). Authored
    ``EqualPointLineDistance(P1, L1, P2, L2)`` consumes as
    ``sk.equal_point_line_distance`` when the operands are
    point, line, point, line. Two-arg / two-line / point /
    circle / mixed / unary / valued EqualPointLineDistance
    refuse — do not invent Distance, OnCurve, Equal,
    EqualLength, EqualRadius, EqualAngle, Length,
    Diameter, Hole Diameter, or mates. A two-arg
    point–line pair does not invent Distance or OnCurve.
    Six-point forms refuse — unnamed lines are not
    invented. Kenforma ``sk.distance`` emit stays
    ``Equation(Distance)`` — ``EqualPointLineDistance``
    is not invented. Spotface is not a ``Part.hole``
    kind. Assembly Hole stays skipped (not a mate).
    Not a redo of #1350 / #1340 / #1332 / #1328 / #1191
    / Hole Diameter. No AABB invent.
    """

    def test_sketch_point_line_pairs_consume(self):
        """Two point–line pairs are the residual — consume, do not invent AABB."""
        result = solve_aidl(_equalpointlinedistance_off_target())
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any('emit-only' in w for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        assert not any(
            'EqualPointLineDistance' in w and 'AABB' in w
            for w in result.warnings)
        assert not any('Hole' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(1.0 * INCH_SI, abs=1e-5)
        assert py == pytest.approx(1.0 * INCH_SI, abs=1e-6)
        assert py != pytest.approx(3.0 * INCH_SI, abs=1e-4)

    def test_honest_distance_emit_still_consumes_as_distance_not_epld(self):
        """#1042 Distance emit stays Equation(Distance); EPLD is not invented."""
        sk = _distance_off_target()
        text = emit_aidl(sk)
        assert 'AddConstraint(Equation(Distance(' in text
        assert 'EqualPointLineDistance' not in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()

    def test_sketch_from_aidl_reconstructs_authored_epld(self):
        """Authored EqualPointLineDistance becomes the Kenforma residual."""
        sketch, skipped = sketch_from_aidl(
            _equalpointlinedistance_off_target())
        assert not any('unknown constructor' in w for w in skipped)
        kinds = {expr.kind for expr in sketch.constraints}
        assert 'equal_point_line_distance' in kinds
        assert not any('sketch Distance' in w for w in skipped)
        assert not any('OnCurve' in w for w in skipped)
        assert not any('EqualAngle' in w for w in skipped)
        assert not any('Hole' in w for w in skipped)

    def test_construction_unwraps_for_equalpointlinedistance(self):
        """Construction wrappers unwrap — EqualPointLineDistance still consumes."""
        sk = _sketch()
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 0.0 * inch, name='B')
        c = sk.point(0.0 * inch, 4.0 * inch, name='C')
        d = sk.point(4.0 * inch, 4.0 * inch, name='D')
        p = sk.point(1.0 * inch, 3.0 * inch, name='P')
        q = sk.point(2.0 * inch, 5.0 * inch, name='Q')
        raw = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(b),
            sk.fixed_point(c),
            sk.fixed_point(d),
            sk.fixed_point(q),
            sk.equal_point_line_distance(p, sk.construction(raw), q, l2),
        )
        result = ConstraintSolver().solve(sk)
        assert result.status.name == 'CONVERGED', result.summary()
        px, py = result.positions['P']
        assert px == pytest.approx(1.0 * INCH_SI, abs=1e-5)
        assert py == pytest.approx(1.0 * INCH_SI, abs=1e-6)

    def test_sketch_two_line_equalpointlinedistance_is_refused(self):
        """Two lines are not EqualPointLineDistance — Equal / Distance stay put."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'D = Point((2.0 * inch, 2.0 * inch))\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(C, D)\n'
            'AddConstraint(Horizontal(L2))\n'
            'AddConstraint(EqualPointLineDistance(L1, L2))\n'
        )
        result = solve_aidl(text)
        assert any(
            'EqualPointLineDistance' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('sketch EqualLength' in w for w in result.warnings)
        assert not any('sketch Distance' in w for w in result.warnings)
        dx, dy = result.positions['D']
        assert dx == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert dy == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_line_circle_equalpointlinedistance_is_refused(self):
        """Line–circle EqualPointLineDistance is not Distance / Tangent / Hole."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((6.0 * inch, 0.0 * inch), fixed=True)\n'
            'L = Line(A, B)\n'
            'O = Point((3.0 * inch, 2.0 * inch))\n'
            'C = Circle(O, 1.0 * inch)\n'
            'AddConstraint(EqualPointLineDistance(C, L))\n'
        )
        result = solve_aidl(text)
        assert any(
            'EqualPointLineDistance' in w and 'mixed' in w
            and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        assert not any('sketch Distance' in w for w in result.warnings)
        assert not any('Tangent' in w for w in result.warnings)
        assert not any('Hole' in w for w in result.warnings)
        ox, oy = result.positions['O']
        assert ox == pytest.approx(3.0 * INCH_SI, rel=1e-9)
        assert oy == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_point_point_equalpointlinedistance_is_refused(self):
        """Two points are not a two point–line residual."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 2.0 * inch), fixed=True)\n'
            'AddConstraint(EqualPointLineDistance(A, B))\n'
        )
        result = solve_aidl(text)
        assert any(
            'EqualPointLineDistance' in w and 'no AABB invent' in w
            for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)

    def test_sketch_circle_circle_equalpointlinedistance_is_refused(self):
        """Two circles are not EqualPointLineDistance — EqualRadius is not invented."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'A = Point((2.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C1 = Circle(O, 2.0 * inch)\n'
            'C2 = Circle(P, 1.0 * inch)\n'
            'Q = Point((5.0 * inch, 0.0 * inch))\n'
            'L = Line(P, Q)\n'
            'AddConstraint(Coincident(A, C1))\n'
            'AddConstraint(Horizontal(L))\n'
            'AddConstraint(Coincident(Q, C2))\n'
            'AddConstraint(EqualPointLineDistance(C1, C2))\n'
        )
        result = solve_aidl(text)
        assert any(
            'EqualPointLineDistance' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('sketch EqualRadius' in w for w in result.warnings)
        qx, qy = result.positions['Q']
        assert qx == pytest.approx(5.0 * INCH_SI, rel=1e-9)
        assert qy == pytest.approx(0.0, abs=1e-12)

    def test_sketch_unary_equalpointlinedistance_is_refused(self):
        """A lone line is not EqualPointLineDistance — Distance / Length stay put."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((2.0 * inch, 1.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Horizontal(L))\n'
            'AddConstraint(EqualPointLineDistance(L))\n'
        )
        result = solve_aidl(text)
        assert any(
            'EqualPointLineDistance' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('sketch Distance' in w for w in result.warnings)
        assert not any('sketch Length' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(0.0, abs=1e-6)

    def test_sketch_equalpointlinedistance_span_is_not_distance(self):
        """EqualPointLineDistance(point, line, span) is not Distance."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'L = Line(A, B)\n'
            'P = Point((1.0 * inch, 2.0 * inch))\n'
            'AddConstraint(EqualPointLineDistance(P, L, 1.0 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'EqualPointLineDistance' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('sketch Distance' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(1.0 * INCH_SI, rel=1e-9)
        assert py == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_six_point_equalpointlinedistance_is_refused(self):
        """Six-point EqualPointLineDistance does not invent unnamed lines."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((0.0 * inch, 4.0 * inch), fixed=True)\n'
            'D = Point((4.0 * inch, 4.0 * inch), fixed=True)\n'
            'P = Point((1.0 * inch, 3.0 * inch))\n'
            'Q = Point((2.0 * inch, 5.0 * inch), fixed=True)\n'
            'AddConstraint(EqualPointLineDistance(A, B, C, D, P, Q))\n'
        )
        result = solve_aidl(text)
        assert any(
            'EqualPointLineDistance' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('sketch Distance' in w for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(1.0 * INCH_SI, rel=1e-9)
        assert py == pytest.approx(3.0 * INCH_SI, rel=1e-9)

    def test_sketch_line_point_line_point_order_is_refused(self):
        """Wrong operand order does not invent a reorder / Distance."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'L1 = Line(A, B)\n'
            'C = Point((0.0 * inch, 4.0 * inch), fixed=True)\n'
            'D = Point((4.0 * inch, 4.0 * inch), fixed=True)\n'
            'L2 = Line(C, D)\n'
            'P = Point((1.0 * inch, 3.0 * inch))\n'
            'Q = Point((2.0 * inch, 5.0 * inch), fixed=True)\n'
            'AddConstraint(EqualPointLineDistance(L1, P, L2, Q))\n'
        )
        result = solve_aidl(text)
        assert any(
            'EqualPointLineDistance' in w and 'mixed' in w
            and 'no AABB invent' in w
            for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(1.0 * INCH_SI, rel=1e-9)
        assert py == pytest.approx(3.0 * INCH_SI, rel=1e-9)

    def test_assembly_equalpointlinedistance_is_refused_no_mates(self):
        """Do not alias EqualPointLineDistance to a mate or invent AABB faces."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(EqualPointLineDistance(left, right))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert any(
            'EqualPointLineDistance' in w and 'no AABB invent' in w
            for w in skipped)
        assert not any('emit-only' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert not any('Hole' in w for w in skipped)
        assert asm.mates == []

    def test_empty_drawing_root_hole_still_skips_beside_epld(self):
        """#1321 empty Drawing-root Hole still skips; EPLD is not a fake bore."""
        result = solve_aidl(
            'Drawing("sheet")\n'
            'h = Hole("h")\n'
        )
        assert result.converged
        assert any(
            'Hole' in w and 'skips' in w for w in result.warnings)
        refused = solve_aidl(_equalpointlinedistance_two_arg_refuse())
        assert any(
            'EqualPointLineDistance' in w and 'no AABB invent' in w
            for w in refused.warnings)

    def test_part_hole_emit_stays_circle_not_equalpointlinedistance(self):
        """Kenforma Part.hole emit does not invent EqualPointLineDistance or spotface."""
        text = emit_aidl(_plate_with_hole())
        assert 'EqualPointLineDistance' not in text
        assert 'spotface' not in text
        assert 'AddConstraint(Diameter(Hole1_circ, 9.0 * mm))\n' in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()

class TestAidlLengthRatioHonesty:
    """Named LengthRatio consume or honest refuse — no AABB invent.

    Wave 208 leftover after #1356 EqualPointLineDistance: walking
    unused deGravity/aidl constructors, LengthRatio is the first
    unused constraint leftover (immediately after
    EqualPointLineDistance). Authored ``LengthRatio(L1, L2,
    ratio)`` consumes as ``sk.length_ratio`` when both
    operands are lines and ratio is a positive unitless
    number. Two-line-without-ratio / point / circle /
    mixed / unary / valued-length / four-point LengthRatio
    refuse — do not invent Equal, EqualLength, Length,
    Diameter, Distance, EqualRadius, EqualAngle, Hole
    Diameter, or mates. A two-line pair does not invent
    Equal or EqualLength. Four-point forms refuse —
    unnamed lines are not invented. Kenforma ``sk.equal``
    emit stays ``Equal`` and ``sk.length`` stays
    ``Length`` — ``LengthRatio`` is not invented. Emit of
    ``sk.length_ratio`` stays skipped. Spotface is not a
    ``Part.hole`` kind. Assembly Hole stays skipped (not
    a mate). Not a redo of #1356 / #1350 / #1340 / #1332
    / #1328 / #1191 / Hole Diameter. No AABB invent.
    """

    def test_sketch_line_line_ratio_consumes(self):
        """Two-line LengthRatio is the residual — consume, do not invent AABB."""
        result = solve_aidl(_lengthratio_off_target())
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any('emit-only' in w for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        assert not any(
            'LengthRatio' in w and 'AABB' in w for w in result.warnings)
        assert not any('Hole' in w for w in result.warnings)
        ax, _ay = result.positions['A']
        bx, _by = result.positions['B']
        cx, cy = result.positions['C']
        dx, dy = result.positions['D']
        assert abs(dx - cx) == pytest.approx(2.0 * abs(bx - ax), rel=1e-3)
        assert abs(dx - cx) == pytest.approx(8.0 * INCH_SI, rel=1e-3)
        assert dy == pytest.approx(2.0 * INCH_SI, abs=1e-5)
        assert cy == pytest.approx(2.0 * INCH_SI, abs=1e-5)
        assert dx != pytest.approx(2.0 * INCH_SI, abs=1e-4)

    def test_sketch_from_aidl_reconstructs_authored_lengthratio(self):
        """Authored LengthRatio becomes ``sk.length_ratio``; aliases are not invented."""
        sketch, skipped = sketch_from_aidl(_lengthratio_off_target())
        assert not any('unknown constructor' in w for w in skipped)
        kinds = {expr.kind for expr in sketch.constraints}
        assert 'length_ratio' in kinds
        assert not any('sketch Equal' in w for w in skipped)
        assert not any('sketch EqualLength' in w for w in skipped)
        assert not any('sketch Length on' in w for w in skipped)
        assert not any('Hole' in w for w in skipped)
        ratio_expr = next(
            expr for expr in sketch.constraints if expr.kind == 'length_ratio')
        assert ratio_expr.value == pytest.approx(2.0)

    def test_construction_unwraps_for_lengthratio(self):
        """Construction wrappers unwrap — LengthRatio still consumes."""
        sk = _sketch()
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 0.0 * inch, name='B')
        c = sk.point(0.0 * inch, 2.0 * inch, name='C')
        d = sk.point(2.0 * inch, 2.0 * inch, name='D')
        raw = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(b),
            sk.fixed_point(c),
            sk.horizontal(l2),
            sk.length_ratio(sk.construction(raw), l2, 2.0),
        )
        result = ConstraintSolver().solve(sk)
        assert result.status.name == 'CONVERGED', result.summary()
        dx, dy = result.positions['D']
        assert abs(dx) == pytest.approx(8.0 * INCH_SI, rel=1e-3)
        assert dy == pytest.approx(2.0 * INCH_SI, abs=1e-5)

    def test_sketch_line_circle_lengthratio_is_refused(self):
        """Line–circle LengthRatio is not Length / EqualRadius / Tangent / Hole."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((6.0 * inch, 0.0 * inch), fixed=True)\n'
            'L = Line(A, B)\n'
            'O = Point((3.0 * inch, 2.0 * inch))\n'
            'C = Circle(O, 1.0 * inch)\n'
            'AddConstraint(LengthRatio(C, L, 2.0))\n'
        )
        result = solve_aidl(text)
        assert any(
            'LengthRatio' in w and 'mixed' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        assert not any('sketch Length on' in w for w in result.warnings)
        assert not any('sketch EqualRadius' in w for w in result.warnings)
        assert not any('Tangent' in w for w in result.warnings)
        assert not any('Hole' in w for w in result.warnings)
        ox, oy = result.positions['O']
        assert ox == pytest.approx(3.0 * INCH_SI, rel=1e-9)
        assert oy == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_point_point_lengthratio_is_refused(self):
        """Two points are not a two-line LengthRatio residual."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 2.0 * inch), fixed=True)\n'
            'AddConstraint(LengthRatio(A, B, 2.0))\n'
        )
        result = solve_aidl(text)
        assert any(
            'LengthRatio' in w and 'no AABB invent' in w
            for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)

    def test_sketch_circle_circle_lengthratio_is_refused(self):
        """Two circles are not LengthRatio — EqualRadius is not invented."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'A = Point((2.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C1 = Circle(O, 2.0 * inch)\n'
            'C2 = Circle(P, 1.0 * inch)\n'
            'Q = Point((5.0 * inch, 0.0 * inch))\n'
            'L = Line(P, Q)\n'
            'AddConstraint(Coincident(A, C1))\n'
            'AddConstraint(Horizontal(L))\n'
            'AddConstraint(Coincident(Q, C2))\n'
            'AddConstraint(LengthRatio(C1, C2, 2.0))\n'
        )
        result = solve_aidl(text)
        assert any(
            'LengthRatio' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('sketch EqualRadius' in w for w in result.warnings)
        qx, qy = result.positions['Q']
        assert qx == pytest.approx(5.0 * INCH_SI, rel=1e-9)
        assert qy == pytest.approx(0.0, abs=1e-12)

    def test_sketch_unary_lengthratio_is_refused(self):
        """A lone line is not LengthRatio — Length stays put."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((2.0 * inch, 1.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Horizontal(L))\n'
            'AddConstraint(LengthRatio(L))\n'
        )
        result = solve_aidl(text)
        assert any(
            'LengthRatio' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('sketch Length on' in w for w in result.warnings)
        assert not any('sketch Distance' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(0.0, abs=1e-6)

    def test_sketch_lengthratio_span_is_not_length(self):
        """LengthRatio(line, span) is not Length."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((2.0 * inch, 1.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Horizontal(L))\n'
            'AddConstraint(LengthRatio(L, 4.0 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'LengthRatio' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('sketch Length on' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(0.0, abs=1e-6)

    def test_sketch_lengthratio_quantity_ratio_is_refused(self):
        """A length Quantity is not a LengthRatio ratio — Length is not invented."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'D = Point((2.0 * inch, 2.0 * inch))\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(C, D)\n'
            'AddConstraint(Horizontal(L2))\n'
            'AddConstraint(LengthRatio(L1, L2, 2.0 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'LengthRatio' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('sketch Length on' in w for w in result.warnings)
        assert not any('sketch EqualLength' in w for w in result.warnings)
        dx, dy = result.positions['D']
        assert dx == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert dy == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_lengthratio_fourth_arg_is_refused(self):
        """An authored extra length does not invent a LengthRatio offset."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'D = Point((2.0 * inch, 2.0 * inch))\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(C, D)\n'
            'AddConstraint(Horizontal(L2))\n'
            'AddConstraint(LengthRatio(L1, L2, 2.0, 0.375 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'LengthRatio' in w and 'no AABB invent' in w
            for w in result.warnings)
        dx, dy = result.positions['D']
        assert dx == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert dy == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_four_point_lengthratio_is_refused(self):
        """Four-point LengthRatio does not invent unnamed lines."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'D = Point((2.0 * inch, 2.0 * inch))\n'
            'AddConstraint(LengthRatio(A, B, C, D, 2.0))\n'
        )
        result = solve_aidl(text)
        assert any(
            'LengthRatio' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('sketch EqualLength' in w for w in result.warnings)
        assert not any('sketch Distance' in w for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        dx, dy = result.positions['D']
        assert dx == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert dy == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_nonpositive_ratio_is_refused(self):
        """A non-positive ratio is not Length / EqualLength."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'D = Point((2.0 * inch, 2.0 * inch))\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(C, D)\n'
            'AddConstraint(Horizontal(L2))\n'
            'AddConstraint(LengthRatio(L1, L2, 0.0))\n'
        )
        result = solve_aidl(text)
        assert any(
            'LengthRatio' in w and 'no AABB invent' in w
            for w in result.warnings)
        dx, dy = result.positions['D']
        assert dx == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert dy == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_assembly_lengthratio_is_refused_no_mates(self):
        """Do not alias LengthRatio to a mate or invent AABB faces."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(LengthRatio(left, right, 2.0))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert any(
            'LengthRatio' in w and 'no AABB invent' in w
            for w in skipped)
        assert not any('emit-only' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert not any('Hole' in w for w in skipped)
        assert asm.mates == []

    def test_empty_drawing_root_hole_still_skips_beside_lengthratio(self):
        """#1321 empty Drawing-root Hole still skips; LengthRatio is not a fake bore."""
        result = solve_aidl(
            'Drawing("sheet")\n'
            'h = Hole("h")\n'
        )
        assert result.converged
        assert any(
            'Hole' in w and 'skips' in w for w in result.warnings)
        refused = solve_aidl(_lengthratio_two_line_refuse())
        assert any(
            'LengthRatio' in w and 'no AABB invent' in w
            for w in refused.warnings)

    def test_part_hole_emit_stays_circle_not_lengthratio(self):
        """Kenforma Part.hole emit does not invent LengthRatio or spotface."""
        text = emit_aidl(_plate_with_hole())
        assert 'LengthRatio' not in text
        assert 'spotface' not in text
        assert 'AddConstraint(Diameter(Hole1_circ, 9.0 * mm))\n' in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()

class TestAidlEquationHonesty:
    """Named Equation consume or honest refuse — no AABB invent.

    Wave 210 leftover after #1365 LengthRatio: walking unused
    ``_SOLVE_CTORS`` leftovers, Equation is the leftover
    (``Equation not consumed this slice``). Authored
    ``Equation(Distance(A, B) == span)`` consumes as
    ``sk.distance`` when both operands are points and
    span is a length Quantity. Bare / entity-equality /
    valueless / Length / Angle / Equal / EqualLength /
    EqualRadius / EqualAngle / EqualPointLineDistance /
    LengthRatio / extra-arg Equation refuse — do not
    invent Length, Equal, EqualLength, EqualRadius,
    EqualAngle, EqualPointLineDistance, LengthRatio,
    Coincident, Angle, Diameter, Radius, or mates.
    ``Distance == Distance`` does not invent
    EqualPointLineDistance. Kenforma ``sk.distance``
    emit stays ``Equation(Distance)`` — ``Equation(Length)``
    / ``Equation(Equal)`` / ``Equation(LengthRatio)``
    are not invented. Emit of ``sk.length`` stays
    ``Length``. Spotface is not a ``Part.hole`` kind.
    Assembly Hole stays skipped (not a mate). Decision 9
    superseded — booleans already shipped; do not rework
    Union / Difference / Intersection. DualBrep / CADFS
    parked. Not a redo of #1365 / #1356 / #1350 / #1340 /
    #1332 / #1191 / Hole Diameter. No AABB invent.
    """

    def test_sketch_equation_distance_consumes(self):
        """Two-point Equation(Distance) is the residual — consume, do not invent AABB."""
        result = solve_aidl(_equation_distance_off_target())
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any('emit-only' in w for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        assert not any('not consumed this slice' in w for w in result.warnings)
        assert not any(
            'Equation' in w and 'AABB' in w for w in result.warnings)
        assert not any('Hole' in w for w in result.warnings)
        ax, ay = result.positions['A']
        bx, by = result.positions['B']
        assert ax == pytest.approx(0.0, abs=1e-6)
        assert ay == pytest.approx(0.0, abs=1e-6)
        assert abs(bx - ax) == pytest.approx(5.0 * INCH_SI, rel=1e-3)
        assert ay == pytest.approx(by, abs=1e-6)
        assert bx != pytest.approx(2.0 * INCH_SI, abs=1e-3)

    def test_sketch_from_aidl_reconstructs_authored_equation(self):
        """Authored Equation(Distance) becomes ``sk.distance``; aliases are not invented."""
        sketch, skipped = sketch_from_aidl(_equation_distance_off_target())
        assert skipped == []
        kinds = {expr.kind for expr in sketch.constraints}
        assert 'distance' in kinds
        assert 'length' not in kinds
        assert 'equal' not in kinds
        assert 'length_ratio' not in kinds
        assert not any('not consumed this slice' in w for w in skipped)
        assert not any('Hole' in w for w in skipped)

    def test_construction_unwraps_for_equation_distance(self):
        """Construction wrappers unwrap — Equation(Distance) still consumes."""
        sk = _sketch()
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(2.0 * inch, 0.0 * inch, name='B')
        line = sk.line(a, b, name='L')
        sk.constrain(
            sk.fixed_point(a),
            sk.horizontal(line),
            sk.distance(sk.construction(a), b) == 5.0 * inch,
        )
        text = emit_aidl(sk)
        assert 'AddConstraint(Equation(Distance(A, B) == 5.0 * inch))\n' in text
        assert 'construction' not in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()
        ax, ay = result.positions['A']
        bx, by = result.positions['B']
        assert abs(bx - ax) == pytest.approx(5.0 * INCH_SI, rel=1e-3)
        assert ay == pytest.approx(by, abs=1e-6)

    def test_sketch_equation_valueless_distance_is_refused(self):
        """Equation(Distance(A, B)) without a span is not Coincident."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 2.0 * inch))\n'
            'AddConstraint(Equation(Distance(A, B)))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Equation' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('Coincident' in w for w in result.warnings)
        assert not any('not consumed this slice' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_equation_length_is_refused(self):
        """Equation(Length) is not Length — do not invent the unary."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((2.0 * inch, 1.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Horizontal(L))\n'
            'AddConstraint(Equation(Length(L) == 5.0 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Equation' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('sketch Length on' in w for w in result.warnings)
        assert not any('not consumed this slice' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(0.0, abs=1e-6)

    def test_sketch_equation_equal_is_refused(self):
        """Equation(Equal) is not Equal / EqualLength."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'D = Point((2.0 * inch, 2.0 * inch))\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(C, D)\n'
            'AddConstraint(Horizontal(L2))\n'
            'AddConstraint(Equation(Equal(L1, L2)))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Equation' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('sketch EqualLength' in w for w in result.warnings)
        assert not any('sketch Equal(' in w for w in result.warnings)
        dx, dy = result.positions['D']
        assert dx == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert dy == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_equation_lengthratio_is_refused(self):
        """Equation(LengthRatio) is not LengthRatio — #1365 stays put."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'D = Point((2.0 * inch, 2.0 * inch))\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(C, D)\n'
            'AddConstraint(Horizontal(L2))\n'
            'AddConstraint(Equation(LengthRatio(L1, L2, 2.0)))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Equation' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('sketch LengthRatio' in w for w in result.warnings)
        assert not any('sketch EqualLength' in w for w in result.warnings)
        dx, dy = result.positions['D']
        assert dx == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert dy == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_equation_distance_equals_distance_is_refused(self):
        """Distance == Distance is not EqualPointLineDistance."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((0.0 * inch, 4.0 * inch), fixed=True)\n'
            'D = Point((4.0 * inch, 4.0 * inch), fixed=True)\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(C, D)\n'
            'P = Point((1.0 * inch, 3.0 * inch))\n'
            'Q = Point((2.0 * inch, 5.0 * inch), fixed=True)\n'
            'AddConstraint(Equation(Distance(P, L1) == Distance(Q, L2)))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Equation' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any(
            'EqualPointLineDistance' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(1.0 * INCH_SI, rel=1e-9)
        assert py == pytest.approx(3.0 * INCH_SI, rel=1e-9)

    def test_sketch_equation_bare_constant_is_refused(self):
        """A lone number is not a Distance residual."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 2.0 * inch))\n'
            'AddConstraint(Equation(5.0))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Equation' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('not consumed this slice' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_equation_empty_is_refused(self):
        """Equation() is not Length / Distance."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 2.0 * inch))\n'
            'AddConstraint(Equation())\n'
        )
        result = solve_aidl(text)
        assert any(
            'Equation' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('not consumed this slice' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_equation_second_arg_is_refused(self):
        """A second Equation expression does not invent another residual."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((2.0 * inch, 0.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Horizontal(L))\n'
            'AddConstraint(Equation('
            'Distance(A, B) == 5.0 * inch, '
            'Distance(A, B) == 4.0 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Equation' in w and 'no AABB invent' in w
            for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(0.0, abs=1e-12)

    def test_assembly_equation_is_refused_no_mates(self):
        """Do not alias Equation to a mate or invent AABB faces."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(Equation(Distance(left, right) == 5.0 * inch))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert any(
            'Equation' in w and 'no AABB invent' in w
            for w in skipped)
        assert not any('emit-only' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert not any('not consumed this slice' in w for w in skipped)
        assert not any('Hole' in w for w in skipped)
        assert asm.mates == []

    def test_empty_drawing_root_hole_still_skips_beside_equation(self):
        """#1321 empty Drawing-root Hole still skips; Equation is not a fake bore."""
        result = solve_aidl(
            'Drawing("sheet")\n'
            'h = Hole("h")\n'
        )
        assert result.converged
        assert any(
            'Hole' in w and 'skips' in w for w in result.warnings)
        refused = solve_aidl(_equation_entity_eq_refuse())
        assert any(
            'Equation' in w and 'no AABB invent' in w
            for w in refused.warnings)

    def test_part_hole_emit_stays_circle_not_equation_length(self):
        """Kenforma Part.hole emit does not invent Equation(Length) or spotface."""
        text = emit_aidl(_plate_with_hole())
        assert 'Equation(Length' not in text
        assert 'LengthRatio' not in text
        assert 'spotface' not in text
        assert 'AddConstraint(Diameter(Hole1_circ, 9.0 * mm))\n' in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()

class TestAidlHorizontallySymmetricHonesty:
    """Named HorizontallySymmetric consume or honest refuse — no AABB invent.

    Wave 211 leftover after #1380 Equation: walking unused
    deGravity/aidl constructors, HorizontallySymmetric is
    the next unused first-class leftover (immediately after
    Symmetric in constraints.py; Equation closed the prior
    ``_SOLVE_CTORS`` walk leftover). Authored
    ``HorizontallySymmetric(A, B)`` consumes as
    ``sk.horizontally_symmetric`` when both operands are
    points. The pair mirrors across the sketch v-axis
    (Kenforma Y-axis / ``x=0``). Line / circle / mixed /
    unary / valued / three-arg HorizontallySymmetric
    refuse — do not invent Symmetric, Coincident,
    Horizontal, Vertical, Equal, Length, Diameter, Hole
    Diameter, or mates. A two-point pair does not invent
    an about-line — that is Symmetric. Kenforma
    ``sk.symmetric`` emit stays ``Symmetric`` —
    ``HorizontallySymmetric`` is not invented. Emit of
    ``sk.horizontally_symmetric`` stays skipped. Spotface
    is not a ``Part.hole`` kind. Assembly Hole stays
    skipped (not a mate). Decision 9 superseded —
    booleans already shipped; do not rework Union /
    Difference / Intersection. DualBrep / CADFS parked.
    Not a redo of #1380 / #1365 / #1356 / #1350 / #1340
    / #1332 / #1191 / Hole Diameter. No AABB invent.
    """

    def test_sketch_point_point_horizontally_symmetric_consumes(self):
        """Two-point HorizontallySymmetric is the residual — consume."""
        result = solve_aidl(_horizontally_symmetric_off_target())
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any('emit-only' in w for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        assert not any(
            'HorizontallySymmetric' in w and 'AABB' in w
            for w in result.warnings)
        assert not any('Hole' in w for w in result.warnings)
        ax, ay = result.positions['A']
        bx, by = result.positions['B']
        assert ax == pytest.approx(2.0 * INCH_SI, abs=1e-6)
        assert ay == pytest.approx(1.0 * INCH_SI, abs=1e-6)
        assert bx == pytest.approx(-ax, abs=1e-5)
        assert by == pytest.approx(ay, abs=1e-5)
        assert bx != pytest.approx(3.0 * INCH_SI, abs=1e-4)

    def test_sketch_from_aidl_reconstructs_authored_horizontally_symmetric(self):
        """Authored HorizontallySymmetric becomes ``sk.horizontally_symmetric``."""
        sketch, skipped = sketch_from_aidl(_horizontally_symmetric_off_target())
        assert not any('unknown constructor' in w for w in skipped)
        kinds = {expr.kind for expr in sketch.constraints}
        assert 'horizontally_symmetric' in kinds
        assert 'symmetric' not in kinds
        assert not any('sketch Symmetric' in w for w in skipped)
        assert not any('sketch Coincident' in w for w in skipped)
        assert not any('Hole' in w for w in skipped)

    def test_construction_unwraps_for_horizontally_symmetric(self):
        """Construction wrappers unwrap — HorizontallySymmetric still consumes."""
        sk = _sketch()
        a = sk.point(2.0 * inch, 1.0 * inch, name='A')
        b = sk.point(3.0 * inch, 3.0 * inch, name='B')
        sk.constrain(
            sk.fixed_point(a),
            sk.horizontally_symmetric(sk.construction(a), b),
        )
        result = ConstraintSolver().solve(sk)
        assert result.status.name == 'CONVERGED', result.summary()
        bx, by = result.positions['B']
        assert bx == pytest.approx(-2.0 * INCH_SI, abs=1e-5)
        assert by == pytest.approx(1.0 * INCH_SI, abs=1e-5)

    def test_sketch_line_circle_horizontally_symmetric_is_refused(self):
        """Line–circle HorizontallySymmetric is not Symmetric / Tangent / Hole."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((6.0 * inch, 0.0 * inch), fixed=True)\n'
            'L = Line(A, B)\n'
            'O = Point((3.0 * inch, 2.0 * inch))\n'
            'C = Circle(O, 1.0 * inch)\n'
            'AddConstraint(HorizontallySymmetric(C, L))\n'
        )
        result = solve_aidl(text)
        assert any(
            'HorizontallySymmetric' in w and 'mixed' in w
            and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        assert not any('sketch Symmetric' in w for w in result.warnings)
        assert not any('Tangent' in w for w in result.warnings)
        assert not any('Hole' in w for w in result.warnings)
        ox, oy = result.positions['O']
        assert ox == pytest.approx(3.0 * INCH_SI, rel=1e-9)
        assert oy == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_circle_circle_horizontally_symmetric_is_refused(self):
        """Two circles are not HorizontallySymmetric — Concentric is not invented."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C1 = Circle(O, 2.0 * inch)\n'
            'C2 = Circle(P, 1.0 * inch)\n'
            'AddConstraint(HorizontallySymmetric(C1, C2))\n'
        )
        result = solve_aidl(text)
        assert any(
            'HorizontallySymmetric' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('sketch Concentric' in w for w in result.warnings)
        assert not any('sketch EqualRadius' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert py == pytest.approx(0.0, abs=1e-12)

    def test_sketch_unary_horizontally_symmetric_is_refused(self):
        """A lone point is not HorizontallySymmetric — Coincident stays put."""
        text = (
            'Solid("sketch")\n'
            'A = Point((2.0 * inch, 1.0 * inch))\n'
            'AddConstraint(HorizontallySymmetric(A))\n'
        )
        result = solve_aidl(text)
        assert any(
            'HorizontallySymmetric' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('sketch Coincident' in w for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert ay == pytest.approx(1.0 * INCH_SI, rel=1e-9)

    def test_sketch_horizontally_symmetric_third_arg_is_refused(self):
        """An authored extra length does not invent a HorizontallySymmetric offset."""
        text = (
            'Solid("sketch")\n'
            'A = Point((2.0 * inch, 1.0 * inch), fixed=True)\n'
            'B = Point((3.0 * inch, 3.0 * inch))\n'
            'AddConstraint(HorizontallySymmetric(A, B, 0.375 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'HorizontallySymmetric' in w and 'no AABB invent' in w
            for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(3.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(3.0 * INCH_SI, rel=1e-9)

    def test_sketch_horizontally_symmetric_about_line_is_refused(self):
        """Three-arg HorizontallySymmetric does not invent Symmetric."""
        text = (
            'Solid("sketch")\n'
            'O = Point((3.0 * inch, 0.0 * inch), fixed=True)\n'
            'T = Point((3.0 * inch, 4.0 * inch), fixed=True)\n'
            'axis = Line(O, T)\n'
            'A = Point((1.0 * inch, 2.0 * inch), fixed=True)\n'
            'B = Point((6.0 * inch, 1.0 * inch))\n'
            'AddConstraint(HorizontallySymmetric(A, B, axis))\n'
        )
        result = solve_aidl(text)
        assert any(
            'HorizontallySymmetric' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        assert not any('sketch Symmetric' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(6.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(1.0 * INCH_SI, rel=1e-9)

    def test_two_arg_symmetric_still_refuses_beside_hs_consume(self):
        """Two-arg Symmetric still needs an about-line; HS does not invent it."""
        text = (
            'Solid("sketch")\n'
            'A = Point((2.0 * inch, 1.0 * inch), fixed=True)\n'
            'B = Point((3.0 * inch, 3.0 * inch))\n'
            'AddConstraint(Symmetric(A, B))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Symmetric' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('HorizontallySymmetric' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(3.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(3.0 * INCH_SI, rel=1e-9)

    def test_assembly_horizontally_symmetric_is_refused_no_mates(self):
        """Do not alias HorizontallySymmetric to a mate or invent AABB faces."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(HorizontallySymmetric(left, right))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert any(
            'HorizontallySymmetric' in w and 'no AABB invent' in w
            for w in skipped)
        assert not any('emit-only' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert not any('Hole' in w for w in skipped)
        assert asm.mates == []

    def test_empty_drawing_root_hole_still_skips_beside_hs(self):
        """#1321 empty Drawing-root Hole still skips; HS is not a fake bore."""
        result = solve_aidl(
            'Drawing("sheet")\n'
            'h = Hole("h")\n'
        )
        assert result.converged
        assert any(
            'Hole' in w and 'skips' in w for w in result.warnings)
        refused = solve_aidl(_horizontally_symmetric_two_line_refuse())
        assert any(
            'HorizontallySymmetric' in w and 'no AABB invent' in w
            for w in refused.warnings)

    def test_part_hole_emit_stays_circle_not_horizontally_symmetric(self):
        """Kenforma Part.hole emit does not invent HorizontallySymmetric or spotface."""
        text = emit_aidl(_plate_with_hole())
        assert 'HorizontallySymmetric' not in text
        assert 'LengthRatio' not in text
        assert 'spotface' not in text
        assert 'AddConstraint(Diameter(Hole1_circ, 9.0 * mm))\n' in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()

class TestAidlVerticallySymmetricHonesty:
    """Named VerticallySymmetric consume or honest refuse — no AABB invent.

    Wave 212 leftover after #1385 HorizontallySymmetric: walking
    unused deGravity/aidl constructors, VerticallySymmetric is
    the next unused first-class leftover (immediately after
    HorizontallySymmetric; Orthogonal / LengthDifference come
    later). Authored ``VerticallySymmetric(A, B)`` consumes as
    ``sk.vertically_symmetric`` when both operands are points.
    The pair mirrors across the sketch h-axis (Kenforma X-axis
    / ``y=0``). Line / circle / mixed / unary / valued /
    three-arg VerticallySymmetric refuse — do not invent
    Symmetric, Coincident, Horizontal, Vertical, Equal,
    Length, Diameter, Hole Diameter, HorizontallySymmetric, or
    mates. A two-point pair does not invent an about-line —
    that is Symmetric. Kenforma ``sk.symmetric`` emit stays
    ``Symmetric`` — ``VerticallySymmetric`` is not invented.
    Emit of ``sk.vertically_symmetric`` stays skipped.
    Spotface is not a ``Part.hole`` kind. Assembly Hole stays
    skipped (not a mate). Decision 9 superseded — booleans
    already shipped; do not rework Union / Difference /
    Intersection. DualBrep / CADFS parked. Not a redo of
    #1385 / #1380 / #1365 / #1356 / #1350 / #1340 / #1332 /
    #1191 / Hole Diameter / Symmetric. No AABB invent.
    """

    def test_sketch_point_point_vertically_symmetric_consumes(self):
        """Two-point VerticallySymmetric is the residual — consume."""
        result = solve_aidl(_vertically_symmetric_off_target())
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any('emit-only' in w for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        assert not any(
            'VerticallySymmetric' in w and 'AABB' in w
            for w in result.warnings)
        assert not any('Hole' in w for w in result.warnings)
        ax, ay = result.positions['A']
        bx, by = result.positions['B']
        assert ax == pytest.approx(2.0 * INCH_SI, abs=1e-6)
        assert ay == pytest.approx(1.0 * INCH_SI, abs=1e-6)
        assert by == pytest.approx(-ay, abs=1e-5)
        assert bx == pytest.approx(ax, abs=1e-5)
        assert by != pytest.approx(3.0 * INCH_SI, abs=1e-4)

    def test_sketch_from_aidl_reconstructs_authored_vertically_symmetric(self):
        """Authored VerticallySymmetric becomes ``sk.vertically_symmetric``."""
        sketch, skipped = sketch_from_aidl(_vertically_symmetric_off_target())
        assert not any('unknown constructor' in w for w in skipped)
        kinds = {expr.kind for expr in sketch.constraints}
        assert 'vertically_symmetric' in kinds
        assert 'horizontally_symmetric' not in kinds
        assert 'symmetric' not in kinds
        assert not any('sketch Symmetric' in w for w in skipped)
        assert not any('sketch Coincident' in w for w in skipped)
        assert not any('sketch HorizontallySymmetric' in w for w in skipped)
        assert not any('Hole' in w for w in skipped)

    def test_construction_unwraps_for_vertically_symmetric(self):
        """Construction wrappers unwrap — VerticallySymmetric still consumes."""
        sk = _sketch()
        a = sk.point(2.0 * inch, 1.0 * inch, name='A')
        b = sk.point(3.0 * inch, 3.0 * inch, name='B')
        sk.constrain(
            sk.fixed_point(a),
            sk.vertically_symmetric(sk.construction(a), b),
        )
        result = ConstraintSolver().solve(sk)
        assert result.status.name == 'CONVERGED', result.summary()
        bx, by = result.positions['B']
        assert bx == pytest.approx(2.0 * INCH_SI, abs=1e-5)
        assert by == pytest.approx(-1.0 * INCH_SI, abs=1e-5)

    def test_sketch_line_circle_vertically_symmetric_is_refused(self):
        """Line–circle VerticallySymmetric is not Symmetric / Tangent / Hole."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((6.0 * inch, 0.0 * inch), fixed=True)\n'
            'L = Line(A, B)\n'
            'O = Point((3.0 * inch, 2.0 * inch))\n'
            'C = Circle(O, 1.0 * inch)\n'
            'AddConstraint(VerticallySymmetric(C, L))\n'
        )
        result = solve_aidl(text)
        assert any(
            'VerticallySymmetric' in w and 'mixed' in w
            and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        assert not any('sketch Symmetric' in w for w in result.warnings)
        assert not any('Tangent' in w for w in result.warnings)
        assert not any('Hole' in w for w in result.warnings)
        ox, oy = result.positions['O']
        assert ox == pytest.approx(3.0 * INCH_SI, rel=1e-9)
        assert oy == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_circle_circle_vertically_symmetric_is_refused(self):
        """Two circles are not VerticallySymmetric — Concentric is not invented."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C1 = Circle(O, 2.0 * inch)\n'
            'C2 = Circle(P, 1.0 * inch)\n'
            'AddConstraint(VerticallySymmetric(C1, C2))\n'
        )
        result = solve_aidl(text)
        assert any(
            'VerticallySymmetric' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('sketch Concentric' in w for w in result.warnings)
        assert not any('sketch EqualRadius' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert py == pytest.approx(0.0, abs=1e-12)

    def test_sketch_unary_vertically_symmetric_is_refused(self):
        """A lone point is not VerticallySymmetric — Coincident stays put."""
        text = (
            'Solid("sketch")\n'
            'A = Point((2.0 * inch, 1.0 * inch))\n'
            'AddConstraint(VerticallySymmetric(A))\n'
        )
        result = solve_aidl(text)
        assert any(
            'VerticallySymmetric' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('sketch Coincident' in w for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert ay == pytest.approx(1.0 * INCH_SI, rel=1e-9)

    def test_sketch_vertically_symmetric_third_arg_is_refused(self):
        """An authored extra length does not invent a VerticallySymmetric offset."""
        text = (
            'Solid("sketch")\n'
            'A = Point((2.0 * inch, 1.0 * inch), fixed=True)\n'
            'B = Point((3.0 * inch, 3.0 * inch))\n'
            'AddConstraint(VerticallySymmetric(A, B, 0.375 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'VerticallySymmetric' in w and 'no AABB invent' in w
            for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(3.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(3.0 * INCH_SI, rel=1e-9)

    def test_sketch_vertically_symmetric_about_line_is_refused(self):
        """Three-arg VerticallySymmetric does not invent Symmetric."""
        text = (
            'Solid("sketch")\n'
            'O = Point((3.0 * inch, 0.0 * inch), fixed=True)\n'
            'T = Point((3.0 * inch, 4.0 * inch), fixed=True)\n'
            'axis = Line(O, T)\n'
            'A = Point((1.0 * inch, 2.0 * inch), fixed=True)\n'
            'B = Point((6.0 * inch, 1.0 * inch))\n'
            'AddConstraint(VerticallySymmetric(A, B, axis))\n'
        )
        result = solve_aidl(text)
        assert any(
            'VerticallySymmetric' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        assert not any('sketch Symmetric' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(6.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(1.0 * INCH_SI, rel=1e-9)

    def test_assembly_vertically_symmetric_is_refused_no_mates(self):
        """Do not alias VerticallySymmetric to a mate or invent AABB faces."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(VerticallySymmetric(left, right))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert any(
            'VerticallySymmetric' in w and 'no AABB invent' in w
            for w in skipped)
        assert not any('emit-only' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert not any('Hole' in w for w in skipped)
        assert asm.mates == []

    def test_empty_drawing_root_hole_still_skips_beside_vs(self):
        """#1321 empty Drawing-root Hole still skips; VS is not a fake bore."""
        result = solve_aidl(
            'Drawing("sheet")\n'
            'h = Hole("h")\n'
        )
        assert result.converged
        assert any(
            'Hole' in w and 'skips' in w for w in result.warnings)
        refused = solve_aidl(_vertically_symmetric_two_line_refuse())
        assert any(
            'VerticallySymmetric' in w and 'no AABB invent' in w
            for w in refused.warnings)

    def test_part_hole_emit_stays_circle_not_vertically_symmetric(self):
        """Kenforma Part.hole emit does not invent VerticallySymmetric or spotface."""
        text = emit_aidl(_plate_with_hole())
        assert 'VerticallySymmetric' not in text
        assert 'HorizontallySymmetric' not in text
        assert 'LengthRatio' not in text
        assert 'spotface' not in text
        assert 'AddConstraint(Diameter(Hole1_circ, 9.0 * mm))\n' in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()

class TestAidlOrthogonalHonesty:
    """Named Orthogonal consume or honest refuse — no AABB invent.

    Wave 213 leftover after #1391 VerticallySymmetric: walking
    unused deGravity/aidl constructors, Orthogonal is
    the next unused first-class leftover (immediately after
    VerticallySymmetric; LengthDifference comes later).
    Jones et al. treat ``Orthogonal(A, B)`` as AIDL's
    Perpendicular synonym. Authored ``Orthogonal(A, B)``
    consumes as ``sk.perpendicular`` when both operands
    are lines (dot = 0). Point / circle / mixed / unary /
    valued / three-arg Orthogonal refuse — do not invent
    Symmetric, Coincident, Horizontal, Vertical, Equal,
    Length, Diameter, Hole Diameter, HorizontallySymmetric,
    or VerticallySymmetric. A two-line pair does not
    invent an about-line — that is Symmetric. Kenforma
    ``sk.perpendicular`` emit stays ``Perpendicular`` —
    ``Orthogonal`` is not invented. Spotface is not a
    ``Part.hole`` kind. Assembly Hole stays skipped
    (not a mate). Decision 9 superseded — booleans
    already shipped; do not rework Union / Difference /
    Intersection. DualBrep / CADFS parked. Not a redo of
    #1391 / #1385 / #1380 / #1365 / #1356 / #1350 / #1340 /
    #1332 / #1191 / Hole Diameter / Symmetric. No AABB invent.
    """

    def test_sketch_line_line_orthogonal_consumes(self):
        """Two-line Orthogonal is the residual — consume."""
        result = solve_aidl(_orthogonal_off_target())
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any('emit-only' in w for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        assert not any(
            'Orthogonal' in w and 'AABB' in w
            for w in result.warnings)
        assert not any('Hole' in w for w in result.warnings)
        cx, cy = result.positions['C']
        dx, dy = result.positions['D']
        assert cx == pytest.approx(2.0 * INCH_SI, abs=1e-6)
        assert cy == pytest.approx(0.0, abs=1e-6)
        assert dx == pytest.approx(cx, abs=1e-6)
        assert dy == pytest.approx(3.0 * INCH_SI, abs=1e-5)
        assert dx != pytest.approx(3.0 * INCH_SI, abs=1e-4)

    def test_sketch_from_aidl_reconstructs_authored_orthogonal(self):
        """Authored Orthogonal becomes ``sk.perpendicular``."""
        sketch, skipped = sketch_from_aidl(_orthogonal_off_target())
        assert not any('unknown constructor' in w for w in skipped)
        kinds = {expr.kind for expr in sketch.constraints}
        assert 'perpendicular' in kinds
        assert 'symmetric' not in kinds
        assert 'horizontally_symmetric' not in kinds
        assert 'vertically_symmetric' not in kinds
        assert not any('sketch Symmetric' in w for w in skipped)
        assert not any('sketch Coincident' in w for w in skipped)
        assert not any('sketch VerticallySymmetric' in w for w in skipped)
        assert not any('Hole' in w for w in skipped)

    def test_construction_unwraps_for_orthogonal(self):
        """Construction wrappers unwrap — Orthogonal still consumes."""
        sk = _sketch()
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 0.0 * inch, name='B')
        c = sk.point(2.0 * inch, 0.0 * inch, name='C')
        d = sk.point(3.0 * inch, 3.0 * inch, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(b),
            sk.fixed_point(c),
            sk.perpendicular(sk.construction(l1), l2),
        )
        result = ConstraintSolver().solve(sk)
        assert result.status.name == 'CONVERGED', result.summary()
        dx, dy = result.positions['D']
        assert dx == pytest.approx(2.0 * INCH_SI, abs=1e-5)
        assert dy == pytest.approx(3.0 * INCH_SI, abs=1e-5)

    def test_sketch_line_circle_orthogonal_is_refused(self):
        """Line–circle Orthogonal is not Symmetric / Tangent / Hole."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((6.0 * inch, 0.0 * inch), fixed=True)\n'
            'L = Line(A, B)\n'
            'O = Point((3.0 * inch, 2.0 * inch))\n'
            'C = Circle(O, 1.0 * inch)\n'
            'AddConstraint(Orthogonal(C, L))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Orthogonal' in w and 'mixed' in w
            and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        assert not any('sketch Symmetric' in w for w in result.warnings)
        assert not any('Tangent' in w for w in result.warnings)
        assert not any('Hole' in w for w in result.warnings)
        ox, oy = result.positions['O']
        assert ox == pytest.approx(3.0 * INCH_SI, rel=1e-9)
        assert oy == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_circle_circle_orthogonal_is_refused(self):
        """Two circles are not Orthogonal — Concentric is not invented."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C1 = Circle(O, 2.0 * inch)\n'
            'C2 = Circle(P, 1.0 * inch)\n'
            'AddConstraint(Orthogonal(C1, C2))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Orthogonal' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('sketch Concentric' in w for w in result.warnings)
        assert not any('sketch EqualRadius' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert py == pytest.approx(0.0, abs=1e-12)

    def test_sketch_unary_orthogonal_is_refused(self):
        """A lone line is not Orthogonal — Horizontal / Vertical stay put."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 1.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Orthogonal(L))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Orthogonal' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('sketch Horizontal' in w for w in result.warnings)
        assert not any('sketch Vertical' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(1.0 * INCH_SI, rel=1e-9)

    def test_sketch_orthogonal_third_arg_is_refused(self):
        """An authored extra length does not invent an Orthogonal offset."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((2.0 * inch, 0.0 * inch), fixed=True)\n'
            'D = Point((3.0 * inch, 3.0 * inch))\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(C, D)\n'
            'AddConstraint(Orthogonal(L1, L2, 0.375 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Orthogonal' in w and 'no AABB invent' in w
            for w in result.warnings)
        dx, dy = result.positions['D']
        assert dx == pytest.approx(3.0 * INCH_SI, rel=1e-9)
        assert dy == pytest.approx(3.0 * INCH_SI, rel=1e-9)

    def test_sketch_orthogonal_about_line_is_refused(self):
        """Three-arg Orthogonal does not invent Symmetric."""
        text = (
            'Solid("sketch")\n'
            'O = Point((3.0 * inch, 0.0 * inch), fixed=True)\n'
            'T = Point((3.0 * inch, 4.0 * inch), fixed=True)\n'
            'axis = Line(O, T)\n'
            'A = Point((1.0 * inch, 2.0 * inch), fixed=True)\n'
            'B = Point((6.0 * inch, 1.0 * inch))\n'
            'AddConstraint(Orthogonal(A, B, axis))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Orthogonal' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        assert not any('sketch Symmetric' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(6.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(1.0 * INCH_SI, rel=1e-9)

    def test_assembly_orthogonal_is_refused_no_mates(self):
        """Do not alias Orthogonal to a mate or invent AABB faces."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(Orthogonal(left, right))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert any(
            'Orthogonal' in w and 'no AABB invent' in w
            for w in skipped)
        assert not any('emit-only' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert not any('Hole' in w for w in skipped)
        assert asm.mates == []

    def test_empty_drawing_root_hole_still_skips_beside_orthogonal(self):
        """#1321 empty Drawing-root Hole still skips; Orthogonal is not a fake bore."""
        result = solve_aidl(
            'Drawing("sheet")\n'
            'h = Hole("h")\n'
        )
        assert result.converged
        assert any(
            'Hole' in w and 'skips' in w for w in result.warnings)
        refused = solve_aidl(_orthogonal_two_point_refuse())
        assert any(
            'Orthogonal' in w and 'no AABB invent' in w
            for w in refused.warnings)

    def test_part_hole_emit_stays_circle_not_orthogonal(self):
        """Kenforma Part.hole emit does not invent Orthogonal or spotface."""
        text = emit_aidl(_plate_with_hole())
        assert 'Orthogonal' not in text
        assert 'VerticallySymmetric' not in text
        assert 'HorizontallySymmetric' not in text
        assert 'LengthRatio' not in text
        assert 'spotface' not in text
        assert 'AddConstraint(Diameter(Hole1_circ, 9.0 * mm))\n' in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()

class TestAidlLengthDifferenceHonesty:
    """Named LengthDifference consume or honest refuse — no AABB invent.

    Wave 214 leftover after #1401 Orthogonal: walking unused
    deGravity/aidl constructors, LengthDifference is the next
    unused first-class leftover (immediately after Orthogonal).
    Authored ``LengthDifference(L1, L2, difference)`` consumes
    as ``sk.length_difference`` when both operands are lines
    and difference is a nonzero length Quantity (``|L1| −
    |L2|``). Two-line-without-difference / point / circle /
    mixed / unary / unitless / valued-length-as-second /
    four-point / zero-difference LengthDifference refuse —
    do not invent Symmetric, Coincident, Horizontal,
    Vertical, Equal, EqualLength, Length, LengthRatio,
    Diameter, Hole Diameter, HorizontallySymmetric,
    VerticallySymmetric, or Orthogonal. A two-line pair
    does not invent Equal or an about-line. A unitless
    number does not invent LengthRatio. A zero difference
    does not invent Equal. Four-point forms refuse —
    unnamed lines are not invented. Kenforma ``sk.equal``
    emit stays ``Equal`` and ``sk.length`` stays
    ``Length`` — ``LengthDifference`` is not invented.
    Emit of ``sk.length_difference`` stays skipped.
    Spotface is not a ``Part.hole`` kind. Assembly Hole
    stays skipped (not a mate). Decision 9 superseded —
    booleans already shipped; do not rework Union /
    Difference / Intersection. DualBrep / CADFS parked.
    Not a redo of #1401 / #1391 / #1385 / Symmetric.
    No AABB invent.
    """

    def test_sketch_line_line_difference_consumes(self):
        """Two-line LengthDifference is the residual — consume."""
        result = solve_aidl(_lengthdifference_off_target())
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any('emit-only' in w for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        assert not any(
            'LengthDifference' in w and 'AABB' in w
            for w in result.warnings)
        assert not any('Hole' in w for w in result.warnings)
        ax, _ay = result.positions['A']
        bx, _by = result.positions['B']
        cx, cy = result.positions['C']
        dx, dy = result.positions['D']
        assert abs(dx - cx) == pytest.approx(
            abs(bx - ax) + 2.0 * INCH_SI, rel=1e-3)
        assert abs(dx - cx) == pytest.approx(6.0 * INCH_SI, rel=1e-3)
        assert dy == pytest.approx(2.0 * INCH_SI, abs=1e-5)
        assert cy == pytest.approx(2.0 * INCH_SI, abs=1e-5)
        assert dx != pytest.approx(2.0 * INCH_SI, abs=1e-4)

    def test_sketch_from_aidl_reconstructs_authored_lengthdifference(self):
        """Authored LengthDifference becomes ``sk.length_difference``."""
        sketch, skipped = sketch_from_aidl(_lengthdifference_off_target())
        assert not any('unknown constructor' in w for w in skipped)
        kinds = {expr.kind for expr in sketch.constraints}
        assert 'length_difference' in kinds
        assert 'length_ratio' not in kinds
        assert 'equal' not in kinds
        assert not any('sketch Equal' in w for w in skipped)
        assert not any('sketch EqualLength' in w for w in skipped)
        assert not any('sketch Length on' in w for w in skipped)
        assert not any('sketch Orthogonal' in w for w in skipped)
        assert not any('Hole' in w for w in skipped)
        diff_expr = next(
            expr for expr in sketch.constraints
            if expr.kind == 'length_difference'
        )
        assert hasattr(diff_expr.value, 'to')
        assert float(diff_expr.value.to(inch).magnitude) == pytest.approx(2.0)

    def test_construction_unwraps_for_lengthdifference(self):
        """Construction wrappers unwrap — LengthDifference still consumes."""
        sk = _sketch()
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 0.0 * inch, name='B')
        c = sk.point(0.0 * inch, 2.0 * inch, name='C')
        d = sk.point(2.0 * inch, 2.0 * inch, name='D')
        raw = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(b),
            sk.fixed_point(c),
            sk.horizontal(l2),
            sk.length_difference(l2, sk.construction(raw), 2.0 * inch),
        )
        result = ConstraintSolver().solve(sk)
        assert result.status.name == 'CONVERGED', result.summary()
        dx, dy = result.positions['D']
        assert abs(dx) == pytest.approx(6.0 * INCH_SI, rel=1e-3)
        assert dy == pytest.approx(2.0 * INCH_SI, abs=1e-5)

    def test_sketch_line_circle_lengthdifference_is_refused(self):
        """Line–circle LengthDifference is not Length / EqualRadius / Tangent / Hole."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((6.0 * inch, 0.0 * inch), fixed=True)\n'
            'L = Line(A, B)\n'
            'O = Point((3.0 * inch, 2.0 * inch))\n'
            'C = Circle(O, 1.0 * inch)\n'
            'AddConstraint(LengthDifference(C, L, 2.0 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'LengthDifference' in w and 'mixed' in w
            and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        assert not any('sketch Length on' in w for w in result.warnings)
        assert not any('sketch EqualRadius' in w for w in result.warnings)
        assert not any('Tangent' in w for w in result.warnings)
        assert not any('Hole' in w for w in result.warnings)
        ox, oy = result.positions['O']
        assert ox == pytest.approx(3.0 * INCH_SI, rel=1e-9)
        assert oy == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_point_point_lengthdifference_is_refused(self):
        """Two points are not LengthDifference — Symmetric / Coincident stay put."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 2.0 * inch), fixed=True)\n'
            'AddConstraint(LengthDifference(A, B, 2.0 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'LengthDifference' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('sketch Symmetric' in w for w in result.warnings)
        assert not any('sketch Coincident' in w for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)

    def test_sketch_circle_circle_lengthdifference_is_refused(self):
        """Two circles are not LengthDifference — EqualRadius is not invented."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C1 = Circle(O, 2.0 * inch)\n'
            'C2 = Circle(P, 1.0 * inch)\n'
            'AddConstraint(LengthDifference(C1, C2, 2.0 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'LengthDifference' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('sketch EqualRadius' in w for w in result.warnings)
        assert not any('sketch Concentric' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert py == pytest.approx(0.0, abs=1e-12)

    def test_sketch_unary_lengthdifference_is_refused(self):
        """A lone line is not LengthDifference — Length / Horizontal / Vertical stay put."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((2.0 * inch, 1.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(LengthDifference(L))\n'
        )
        result = solve_aidl(text)
        assert any(
            'LengthDifference' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('sketch Length on' in w for w in result.warnings)
        assert not any('sketch Horizontal' in w for w in result.warnings)
        assert not any('sketch Vertical' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(1.0 * INCH_SI, rel=1e-9)

    def test_sketch_lengthdifference_span_is_not_length(self):
        """LengthDifference(line, span) is not Length."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((2.0 * inch, 1.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Horizontal(L))\n'
            'AddConstraint(LengthDifference(L, 4.0 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'LengthDifference' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('sketch Length on' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(0.0, abs=1e-6)

    def test_sketch_lengthdifference_unitless_is_refused(self):
        """A unitless number is not a LengthDifference — LengthRatio stays put."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'D = Point((2.0 * inch, 2.0 * inch))\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(C, D)\n'
            'AddConstraint(Horizontal(L2))\n'
            'AddConstraint(LengthDifference(L1, L2, 2.0))\n'
        )
        result = solve_aidl(text)
        assert any(
            'LengthDifference' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('sketch LengthRatio' in w for w in result.warnings)
        assert not any('sketch Length on' in w for w in result.warnings)
        dx, dy = result.positions['D']
        assert dx == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert dy == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_lengthdifference_zero_is_refused(self):
        """A zero difference is not Equal / EqualLength."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'D = Point((2.0 * inch, 2.0 * inch))\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(C, D)\n'
            'AddConstraint(Horizontal(L2))\n'
            'AddConstraint(LengthDifference(L1, L2, 0.0 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'LengthDifference' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('sketch EqualLength' in w for w in result.warnings)
        dx, dy = result.positions['D']
        assert dx == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert dy == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_lengthdifference_fourth_arg_is_refused(self):
        """An authored extra length does not invent a LengthDifference offset."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'D = Point((2.0 * inch, 2.0 * inch))\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(C, D)\n'
            'AddConstraint(Horizontal(L2))\n'
            'AddConstraint(LengthDifference(L1, L2, 2.0 * inch, 0.375 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'LengthDifference' in w and 'no AABB invent' in w
            for w in result.warnings)
        dx, dy = result.positions['D']
        assert dx == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert dy == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_four_point_lengthdifference_is_refused(self):
        """Four-point LengthDifference does not invent unnamed lines."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'D = Point((2.0 * inch, 2.0 * inch))\n'
            'AddConstraint(LengthDifference(A, B, C, D, 2.0 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'LengthDifference' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('sketch EqualLength' in w for w in result.warnings)
        assert not any('sketch Distance' in w for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        dx, dy = result.positions['D']
        assert dx == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert dy == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_lengthdifference_about_line_is_refused(self):
        """Three-arg entity LengthDifference does not invent Symmetric."""
        text = (
            'Solid("sketch")\n'
            'O = Point((3.0 * inch, 0.0 * inch), fixed=True)\n'
            'T = Point((3.0 * inch, 4.0 * inch), fixed=True)\n'
            'axis = Line(O, T)\n'
            'A = Point((1.0 * inch, 2.0 * inch), fixed=True)\n'
            'B = Point((6.0 * inch, 1.0 * inch))\n'
            'AddConstraint(LengthDifference(A, B, axis))\n'
        )
        result = solve_aidl(text)
        assert any(
            'LengthDifference' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        assert not any('sketch Symmetric' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(6.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(1.0 * INCH_SI, rel=1e-9)

    def test_assembly_lengthdifference_is_refused_no_mates(self):
        """Do not alias LengthDifference to a mate or invent AABB faces."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(LengthDifference(left, right, 2.0 * inch))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert any(
            'LengthDifference' in w and 'no AABB invent' in w
            for w in skipped)
        assert not any('emit-only' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert not any('Hole' in w for w in skipped)
        assert asm.mates == []

    def test_empty_drawing_root_hole_still_skips_beside_lengthdifference(self):
        """#1321 empty Drawing-root Hole still skips; LengthDifference is not a fake bore."""
        result = solve_aidl(
            'Drawing("sheet")\n'
            'h = Hole("h")\n'
        )
        assert result.converged
        assert any(
            'Hole' in w and 'skips' in w for w in result.warnings)
        refused = solve_aidl(_lengthdifference_two_line_refuse())
        assert any(
            'LengthDifference' in w and 'no AABB invent' in w
            for w in refused.warnings)

    def test_part_hole_emit_stays_circle_not_lengthdifference(self):
        """Kenforma Part.hole emit does not invent LengthDifference or spotface."""
        text = emit_aidl(_plate_with_hole())
        assert 'LengthDifference' not in text
        assert 'Orthogonal' not in text
        assert 'VerticallySymmetric' not in text
        assert 'HorizontallySymmetric' not in text
        assert 'LengthRatio' not in text
        assert 'spotface' not in text
        assert 'AddConstraint(Diameter(Hole1_circ, 9.0 * mm))\n' in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()

class TestAidlCoincidentHonesty:
    """Named Coincident consume or honest refuse — no AABB invent.

    Coincident is Kenforma's two-point residual (Δx = 0,
    Δy = 0) and AIDL's point-on-curve spelling
    (``Coincident(point, curve)``). First unused dedicated
    sketch-residual honesty after Equal (#1191) closed the
    two-line sibling. Two-entity / third-arg Equal refuse
    is not Coincident — this slice is Coincident consume /
    honest refuse. Sketch Coincident consumes when both
    operands are points or a point and a line / circle
    (construction unwraps) and refuses line / circle —
    a bbox is not invented. Coincident on lines is not
    Equal. Line–circle Coincident is not Tangent.
    Circle–circle Coincident is not Tangent / Diameter.
    Unary Coincident is not Length. A third argument is
    refused (Coincident has no offset and is not Equal /
    Length). Assembly Coincident is an honest refuse —
    not a mate. Emit of Equal / Length / Tangent stays
    those names — Coincident is not invented from another
    residual, AABB, or pose. Not a redo of #1191 / #1186 /
    #1181 / #1172. No AABB invent.
    """

    def test_sketch_point_point_coincident_consumes(self):
        """Two-point Coincident is the residual — consume, do not invent AABB."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 2.0 * inch))\n'
            'AddConstraint(Coincident(A, B))\n'
        )
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'Coincident' in w and 'emit-only' in w for w in result.warnings)
        assert not any(
            'sketch Coincident' in w and 'AABB' in w for w in result.warnings)
        ax, ay = result.positions['A']
        bx, by = result.positions['B']
        assert bx == pytest.approx(ax, abs=1e-6)
        assert by == pytest.approx(ay, abs=1e-6)
        assert bx == pytest.approx(0.0, abs=1e-6)
        assert by == pytest.approx(0.0, abs=1e-6)
        assert bx != pytest.approx(4.0 * INCH_SI, abs=1e-4)

    def test_construction_unwraps_for_coincident(self):
        """Construction wrappers unwrap — Coincident still consumes."""
        sk = _sketch()
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 2.0 * inch, name='B')
        sk.constrain(
            sk.fixed_point(a),
            sk.coincident(a, sk.construction(b)),
        )
        text = emit_aidl(sk)
        assert 'AddConstraint(Coincident(A, B))\n' in text
        assert 'construction' not in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'sketch Coincident' in w and 'AABB' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(0.0, abs=1e-6)
        assert by == pytest.approx(0.0, abs=1e-6)

    def test_sketch_point_line_coincident_consumes(self):
        """Point-on-line Coincident is the on_curve residual — consume."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'L = Line(A, B)\n'
            'P = Point((2.0 * inch, 1.0 * inch))\n'
            'AddConstraint(Coincident(P, L))\n'
        )
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'Coincident' in w and 'emit-only' in w for w in result.warnings)
        assert not any(
            'sketch Coincident' in w and 'AABB' in w for w in result.warnings)
        assert not any('Equal' in w for w in result.warnings)
        assert not any('Tangent' in w for w in result.warnings)
        _px, py = result.positions['P']
        assert py == pytest.approx(0.0, abs=1e-5)
        assert py != pytest.approx(1.0 * INCH_SI, abs=1e-4)

    def test_sketch_line_point_coincident_consumes(self):
        """Argument order does not invent a different residual."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'L = Line(A, B)\n'
            'P = Point((2.0 * inch, 1.0 * inch))\n'
            'AddConstraint(Coincident(L, P))\n'
        )
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()
        _px, py = result.positions['P']
        assert py == pytest.approx(0.0, abs=1e-5)

    def test_sketch_point_circle_coincident_consumes(self):
        """Point-on-circle Coincident is the on_curve residual — consume.

        ``on_curve`` is ``|P−O|² − r²``. ``C_r`` stays a free
        Diameter residual — Coincident does not invent Diameter.
        Horizontal pins P to the x-axis; authored Diameter holds
        the 1 in span so consume has to move P onto C. A lone
        Coincident can meet the residual by growing r (laptop
        d21bf512 saw |P| ≈ 1.45 in). Same support pair as native
        ``test_a_point_moves_onto_a_circle`` / Diameter honesty.
        """
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((2.0 * inch, 0.0 * inch))\n'
            'C = Circle(O, 1.0 * inch)\n'
            'L = Line(O, P)\n'
            'AddConstraint(Horizontal(L))\n'
            'AddConstraint(Diameter(C, 2.0 * inch))\n'
            'AddConstraint(Coincident(P, C))\n'
        )
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'Coincident' in w and 'emit-only' in w for w in result.warnings)
        assert not any(
            'sketch Coincident' in w and 'AABB' in w for w in result.warnings)
        assert not any('Tangent' in w for w in result.warnings)
        assert not any('Equal' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        assert not any(
            'Diameter' in w and 'AABB' in w for w in result.warnings)
        px, py = result.positions['P']
        radius = (px ** 2 + py ** 2) ** 0.5
        assert radius == pytest.approx(1.0 * INCH_SI, rel=1e-3)
        assert abs(px) == pytest.approx(1.0 * INCH_SI, rel=1e-3)
        assert py == pytest.approx(0.0, abs=1e-6)
        assert px != pytest.approx(2.0 * INCH_SI, abs=1e-4)

    def test_sketch_line_line_coincident_is_refused(self):
        """Two lines are not a Coincident residual — Equal is not invented."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'D = Point((2.0 * inch, 2.0 * inch))\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(C, D)\n'
            'AddConstraint(Horizontal(L2))\n'
            'AddConstraint(Coincident(L1, L2))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Coincident' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Equal' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        assert not any('Tangent' in w for w in result.warnings)
        dx, dy = result.positions['D']
        assert dx == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert dy == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_line_circle_coincident_is_refused(self):
        """Line–circle Coincident is not Tangent / Equal / Length."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((6.0 * inch, 0.0 * inch), fixed=True)\n'
            'L = Line(A, B)\n'
            'O = Point((3.0 * inch, 2.0 * inch))\n'
            'C = Circle(O, 1.0 * inch)\n'
            'AddConstraint(Coincident(C, L))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Coincident' in w and 'mixed' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('Tangent' in w for w in result.warnings)
        assert not any('Equal' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        ox, oy = result.positions['O']
        assert ox == pytest.approx(3.0 * INCH_SI, rel=1e-9)
        assert oy == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_circle_circle_coincident_is_refused(self):
        """Two circles are not Coincident — Tangent / Diameter are not invented."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((4.0 * inch, 0.0 * inch))\n'
            'C1 = Circle(O, 1.0 * inch)\n'
            'C2 = Circle(P, 2.0 * inch)\n'
            'AddConstraint(Coincident(C1, C2))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Coincident' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Tangent' in w for w in result.warnings)
        assert not any('Diameter' in w for w in result.warnings)
        assert not any('Equal' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert py == pytest.approx(0.0, abs=1e-12)

    def test_sketch_unary_coincident_is_refused(self):
        """A lone line is not a Coincident residual — Length is not invented."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Horizontal(L))\n'
            'AddConstraint(Coincident(L))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Coincident' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        assert not any('Equal' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(0.0, abs=1e-12)

    def test_sketch_coincident_span_is_not_length(self):
        """Coincident(line, span) is not Length — do not invent the unary."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Horizontal(L))\n'
            'AddConstraint(Coincident(L, 5.0 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Coincident' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(0.0, abs=1e-12)

    def test_sketch_coincident_third_arg_is_refused(self):
        """An authored length does not invent a Coincident offset."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 2.0 * inch))\n'
            'AddConstraint(Coincident(A, B, 0.375 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Coincident' in w and 'no AABB invent' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_drawing_child_sketch_coincident_consumes(self):
        solid = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 2.0 * inch))\n'
            'AddConstraint(Coincident(A, B))\n'
        )
        result = solve_aidl(_wrap_as_drawing(solid, ident='part'))
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'Coincident' in w and 'emit-only' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(0.0, abs=1e-6)
        assert by == pytest.approx(0.0, abs=1e-6)

    def test_assembly_coincident_is_refused_no_mates(self):
        """Do not alias Coincident to a mate or invent AABB faces."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(Coincident(left, right))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert any(
            'Coincident' in w and 'no AABB invent' in w for w in skipped)
        assert not any('emit-only' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert asm.mates == []

class TestAidlAtMidpointHonesty:
    """Named AtMidpoint consume or honest refuse — no AABB invent.

    AtMidpoint is Kenforma's point-on-line-midpoint residual
    (P = (A+B)/2). First unused dedicated sketch-residual
    honesty after Coincident (#1197) closed the two-point /
    point-on-curve sibling. Two-entity / third-arg
    Coincident refuse is not AtMidpoint — this slice is
    AtMidpoint consume / honest refuse. Sketch AtMidpoint
    consumes when the pair is a point and a line
    (construction unwraps) and refuses point / circle —
    a bbox is not invented. AtMidpoint on points is not
    Coincident. AtMidpoint on lines is not Equal.
    Line–circle AtMidpoint is not Tangent. Point–circle
    AtMidpoint is not Coincident / Diameter. Unary
    AtMidpoint is not Length. A third argument is refused
    (AtMidpoint has no offset and is not Coincident /
    Equal / Length). Assembly AtMidpoint is an honest
    refuse — not a mate. Emit of Coincident / Equal /
    Length stays those names — AtMidpoint is not invented
    from another residual, AABB, or pose. Not a redo of
    #1197 / #1191 / #1186 / #1181. No AABB invent.

    Consume is well-constrained: midpoint is two residuals
    that pin P when the endpoints are held. Do not invent
    Horizontal / Length / Coincident / Diameter so the
    consume assertion is the residual, not extra geometry.
    """

    def test_sketch_point_line_at_midpoint_consumes(self):
        """Point-on-line midpoint is the residual — consume, do not invent AABB.

        Endpoints A and B are fixed. Midpoint is px−(ax+bx)/2
        and py−(ay+by)/2, so M is pinned. A lone AtMidpoint
        without held endpoints is underconstrained — do not
        assert a pose the residual alone cannot pin.
        """
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'L = Line(A, B)\n'
            'M = Point((1.0 * inch, 2.0 * inch))\n'
            'AddConstraint(AtMidpoint(M, L))\n'
        )
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'AtMidpoint' in w and 'emit-only' in w for w in result.warnings)
        assert not any(
            'sketch AtMidpoint' in w and 'AABB' in w for w in result.warnings)
        assert not any('Coincident' in w for w in result.warnings)
        assert not any('Equal' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        ax, ay = result.positions['A']
        bx, by = result.positions['B']
        mx, my = result.positions['M']
        assert mx == pytest.approx((ax + bx) / 2, abs=1e-6)
        assert my == pytest.approx((ay + by) / 2, abs=1e-6)
        assert mx == pytest.approx(2.0 * INCH_SI, abs=1e-6)
        assert my == pytest.approx(0.0, abs=1e-6)
        assert mx != pytest.approx(1.0 * INCH_SI, abs=1e-4)

    def test_construction_unwraps_for_at_midpoint(self):
        """Construction wrappers unwrap — AtMidpoint still consumes."""
        sk = _sketch()
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 0.0 * inch, name='B')
        m = sk.point(1.0 * inch, 2.0 * inch, name='M')
        raw = sk.line(a, b, name='L')
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(b),
            sk.midpoint(m, sk.construction(raw)),
        )
        text = emit_aidl(sk)
        assert 'AddConstraint(AtMidpoint(M, L))\n' in text
        assert 'construction' not in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'sketch AtMidpoint' in w and 'AABB' in w for w in result.warnings)
        mx, my = result.positions['M']
        assert mx == pytest.approx(2.0 * INCH_SI, abs=1e-6)
        assert my == pytest.approx(0.0, abs=1e-6)

    def test_sketch_line_point_at_midpoint_consumes(self):
        """Argument order does not invent a different residual."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'L = Line(A, B)\n'
            'M = Point((1.0 * inch, 2.0 * inch))\n'
            'AddConstraint(AtMidpoint(L, M))\n'
        )
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()
        mx, my = result.positions['M']
        assert mx == pytest.approx(2.0 * INCH_SI, abs=1e-6)
        assert my == pytest.approx(0.0, abs=1e-6)

    def test_sketch_point_point_at_midpoint_is_refused(self):
        """Two points are not AtMidpoint — Coincident is not invented."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 2.0 * inch))\n'
            'AddConstraint(AtMidpoint(A, B))\n'
        )
        result = solve_aidl(text)
        assert any(
            'AtMidpoint' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Coincident' in w for w in result.warnings)
        assert not any('Equal' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_line_line_at_midpoint_is_refused(self):
        """Two lines are not AtMidpoint — Equal is not invented."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'D = Point((2.0 * inch, 2.0 * inch))\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(C, D)\n'
            'AddConstraint(Horizontal(L2))\n'
            'AddConstraint(AtMidpoint(L1, L2))\n'
        )
        result = solve_aidl(text)
        assert any(
            'AtMidpoint' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Equal' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        assert not any('Coincident' in w for w in result.warnings)
        dx, dy = result.positions['D']
        assert dx == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert dy == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_point_circle_at_midpoint_is_refused(self):
        """Point–circle AtMidpoint is not Coincident / Diameter."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'M = Point((1.0 * inch, 2.0 * inch))\n'
            'O = Point((2.0 * inch, 1.0 * inch), fixed=True)\n'
            'C = Circle(O, 1.0 * inch)\n'
            'AddConstraint(AtMidpoint(M, C))\n'
        )
        result = solve_aidl(text)
        assert any(
            'AtMidpoint' in w and 'mixed' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('Coincident' in w for w in result.warnings)
        assert not any('Diameter' in w for w in result.warnings)
        assert not any('Equal' in w for w in result.warnings)
        mx, my = result.positions['M']
        assert mx == pytest.approx(1.0 * INCH_SI, rel=1e-9)
        assert my == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_line_circle_at_midpoint_is_refused(self):
        """Line–circle AtMidpoint is not Tangent / Equal / Length."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((6.0 * inch, 0.0 * inch), fixed=True)\n'
            'L = Line(A, B)\n'
            'O = Point((3.0 * inch, 2.0 * inch))\n'
            'C = Circle(O, 1.0 * inch)\n'
            'AddConstraint(AtMidpoint(C, L))\n'
        )
        result = solve_aidl(text)
        assert any(
            'AtMidpoint' in w and 'mixed' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('Tangent' in w for w in result.warnings)
        assert not any('Equal' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        ox, oy = result.positions['O']
        assert ox == pytest.approx(3.0 * INCH_SI, rel=1e-9)
        assert oy == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_circle_circle_at_midpoint_is_refused(self):
        """Two circles are not AtMidpoint — Tangent / Diameter are not invented."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((4.0 * inch, 0.0 * inch))\n'
            'C1 = Circle(O, 1.0 * inch)\n'
            'C2 = Circle(P, 2.0 * inch)\n'
            'AddConstraint(AtMidpoint(C1, C2))\n'
        )
        result = solve_aidl(text)
        assert any(
            'AtMidpoint' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Tangent' in w for w in result.warnings)
        assert not any('Diameter' in w for w in result.warnings)
        assert not any('Equal' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert py == pytest.approx(0.0, abs=1e-12)

    def test_sketch_unary_at_midpoint_is_refused(self):
        """A lone line is not an AtMidpoint residual — Length is not invented."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Horizontal(L))\n'
            'AddConstraint(AtMidpoint(L))\n'
        )
        result = solve_aidl(text)
        assert any(
            'AtMidpoint' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        assert not any('Equal' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(0.0, abs=1e-12)

    def test_sketch_at_midpoint_span_is_not_length(self):
        """AtMidpoint(line, span) is not Length — do not invent the unary."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Horizontal(L))\n'
            'AddConstraint(AtMidpoint(L, 5.0 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'AtMidpoint' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(0.0, abs=1e-12)

    def test_sketch_at_midpoint_third_arg_is_refused(self):
        """An authored length does not invent an AtMidpoint offset."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'L = Line(A, B)\n'
            'M = Point((1.0 * inch, 2.0 * inch))\n'
            'AddConstraint(AtMidpoint(M, L, 0.375 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'AtMidpoint' in w and 'no AABB invent' in w for w in result.warnings)
        mx, my = result.positions['M']
        assert mx == pytest.approx(1.0 * INCH_SI, rel=1e-9)
        assert my == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_drawing_child_sketch_at_midpoint_consumes(self):
        solid = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'L = Line(A, B)\n'
            'M = Point((1.0 * inch, 2.0 * inch))\n'
            'AddConstraint(AtMidpoint(M, L))\n'
        )
        result = solve_aidl(_wrap_as_drawing(solid, ident='part'))
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'AtMidpoint' in w and 'emit-only' in w for w in result.warnings)
        mx, my = result.positions['M']
        assert mx == pytest.approx(2.0 * INCH_SI, abs=1e-6)
        assert my == pytest.approx(0.0, abs=1e-6)

    def test_assembly_at_midpoint_is_refused_no_mates(self):
        """Do not alias AtMidpoint to a mate or invent AABB faces."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(AtMidpoint(left, right))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert any(
            'AtMidpoint' in w and 'no AABB invent' in w for w in skipped)
        assert not any('emit-only' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert asm.mates == []

class TestAidlAngleHonesty:
    """Named Angle consume or honest refuse — no AABB invent.

    Angle is Kenforma's unary line heading (from +X) and
    two-line residual (value is theta). First unused
    dedicated sketch-residual honesty after AtMidpoint
    (#1204) closed the point-on-line-midpoint sibling.
    Point / circle Angle refuse is not AtMidpoint /
    Coincident / Length / Equal — this slice is Angle
    consume / honest refuse. Sketch Angle consumes when
    the operand is a line plus a value, or two lines plus
    a value (construction unwraps) and refuses point /
    circle — a bbox is not invented. Angle on points is
    not Coincident. Point–line Angle is not AtMidpoint.
    Two-line Angle without a value is not Equal. Unary
    Angle without a value is not Length. A length
    Quantity is not Length. A fourth argument is refused
    (Angle has no offset and is not Equal / Length).
    Assembly Angle is an honest refuse — not a mate.
    Emit of AtMidpoint / Coincident / Length / Equal
    stays those names — Angle is not invented from
    another residual, AABB, or pose. Not a redo of
    #1204 / #1197 / #1191 / #1186. No AABB invent.

    Consume is well-constrained: Angle is one residual
    that pins heading when the start (unary) or the
    other line (two-line) is held. Do not invent
    Length / Horizontal / AtMidpoint / Coincident /
    Equal so the consume assertion is the residual,
    not extra geometry. Do not assert a pose the
    residual alone cannot pin (length stays free).
    """

    def test_sketch_unary_angle_consumes(self):
        """Unary line heading is the residual — consume, do not invent AABB.

        Start A is fixed. Angle is dy·cosθ − dx·sinθ, so
        heading is pinned. |AB| is not. A lone Angle
        without a held start is underconstrained — do
        not invent Length / Horizontal so the consume
        assertion is the residual, not extra geometry.
        """
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((3.0 * inch, 3.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Angle(L, 30.0 * degree))\n'
        )
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'Angle' in w and 'emit-only' in w for w in result.warnings)
        assert not any(
            'sketch Angle' in w and 'AABB' in w for w in result.warnings)
        assert not any('AtMidpoint' in w for w in result.warnings)
        assert not any('Coincident' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        assert not any('Equal' in w for w in result.warnings)
        heading = _heading_deg(result, 'A', 'B')
        assert heading == pytest.approx(30.0, abs=1e-3)
        assert heading != pytest.approx(45.0, abs=1.0)

    def test_sketch_two_line_angle_consumes(self):
        """Two-line Angle is the residual — consume, do not invent AABB.

        A, B, C are fixed so L1 and L2's start are held.
        Angle is one residual that pins L2's heading.
        Do not invent Horizontal / Length / Equal.
        """
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'D = Point((2.0 * inch, 2.5 * inch))\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(C, D)\n'
            'AddConstraint(Angle(L1, L2, 45.0 * degree))\n'
        )
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'Angle' in w and 'emit-only' in w for w in result.warnings)
        assert not any(
            'sketch Angle' in w and 'AABB' in w for w in result.warnings)
        assert not any('AtMidpoint' in w for w in result.warnings)
        assert not any('Equal' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        heading = _heading_deg(result, 'C', 'D')
        assert heading == pytest.approx(45.0, abs=1e-3)
        assert heading != pytest.approx(math.degrees(math.atan2(0.5, 2.0)), abs=1.0)

    def test_construction_unwraps_for_angle(self):
        """Construction wrappers unwrap — Angle still consumes."""
        sk = _sketch()
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(3.0 * inch, 3.0 * inch, name='B')
        raw = sk.line(a, b, name='L')
        sk.constrain(
            sk.fixed_point(a),
            sk.angle(sk.construction(raw)) == 30.0 * degree,
        )
        text = emit_aidl(sk)
        assert 'AddConstraint(Angle(L, 30.0 * degree))\n' in text
        assert 'construction' not in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'sketch Angle' in w and 'AABB' in w for w in result.warnings)
        assert _heading_deg(result, 'A', 'B') == pytest.approx(30.0, abs=1e-3)

    def test_sketch_point_point_angle_is_refused(self):
        """Two points are not Angle — Coincident is not invented."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 2.0 * inch))\n'
            'AddConstraint(Angle(A, B))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Angle' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Coincident' in w for w in result.warnings)
        assert not any('AtMidpoint' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        assert not any('Equal' in w for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_point_line_angle_is_refused(self):
        """Point–line Angle is not AtMidpoint — do not invent the residual."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'L = Line(A, B)\n'
            'M = Point((1.0 * inch, 2.0 * inch))\n'
            'AddConstraint(Angle(M, L))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Angle' in w and 'mixed' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('AtMidpoint' in w for w in result.warnings)
        assert not any('Coincident' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        mx, my = result.positions['M']
        assert mx == pytest.approx(1.0 * INCH_SI, rel=1e-9)
        assert my == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_two_line_angle_without_value_is_refused(self):
        """Two lines without theta are not Equal — do not invent the residual."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'D = Point((2.0 * inch, 2.0 * inch))\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(C, D)\n'
            'AddConstraint(Angle(L1, L2))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Angle' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Equal' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        assert not any('AtMidpoint' in w for w in result.warnings)
        dx, dy = result.positions['D']
        assert dx == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert dy == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_circle_angle_is_refused(self):
        """A circle is not a unary line Angle — Diameter is not invented."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((1.0 * inch, 0.0 * inch))\n'
            'C = Circle(O, 1.0 * inch)\n'
            'AddConstraint(Coincident(P, C))\n'
            'AddConstraint(Angle(C, 30.0 * degree))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Angle' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Diameter' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        px, py = result.positions['P']
        assert math.hypot(px, py) == pytest.approx(1.0 * INCH_SI, rel=1e-3)

    def test_sketch_point_angle_is_refused(self):
        """A point is not a unary line Angle residual."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 2.0 * inch), fixed=True)\n'
            'AddConstraint(Angle(A, 30.0 * degree))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Angle' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Coincident' in w for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)

    def test_sketch_line_circle_angle_is_refused(self):
        """Line–circle Angle is not Tangent / AtMidpoint."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((6.0 * inch, 0.0 * inch), fixed=True)\n'
            'L = Line(A, B)\n'
            'O = Point((3.0 * inch, 2.0 * inch))\n'
            'C = Circle(O, 1.0 * inch)\n'
            'AddConstraint(Angle(C, L, 45.0 * degree))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Angle' in w and 'mixed' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('Tangent' in w for w in result.warnings)
        assert not any('AtMidpoint' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        ox, oy = result.positions['O']
        assert ox == pytest.approx(3.0 * INCH_SI, rel=1e-9)
        assert oy == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_circle_circle_angle_is_refused(self):
        """Two circles are not Angle — Tangent / Diameter are not invented."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((4.0 * inch, 0.0 * inch))\n'
            'C1 = Circle(O, 1.0 * inch)\n'
            'C2 = Circle(P, 2.0 * inch)\n'
            'AddConstraint(Angle(C1, C2, 45.0 * degree))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Angle' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Tangent' in w for w in result.warnings)
        assert not any('Diameter' in w for w in result.warnings)
        assert not any('Equal' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert py == pytest.approx(0.0, abs=1e-12)

    def test_sketch_unary_angle_without_value_is_refused(self):
        """A lone line is not an Angle residual — Length is not invented."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Angle(L))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Angle' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        assert not any('Equal' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(0.0, abs=1e-12)

    def test_sketch_angle_span_is_not_length(self):
        """Angle(line, span) is not Length — do not invent the unary."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Angle(L, 5.0 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Angle' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(0.0, abs=1e-12)

    def test_sketch_angle_third_arg_on_unary_is_refused(self):
        """An authored extra does not invent an Angle offset."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((3.0 * inch, 3.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Angle(L, 30.0 * degree, 0.375 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Angle' in w and 'no AABB invent' in w for w in result.warnings)
        heading = _heading_deg(result, 'A', 'B')
        assert heading == pytest.approx(45.0, abs=1e-6)

    def test_sketch_angle_does_not_invent_equal(self):
        """Four-arg / length-valued two-line Angle is not Equal."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'D = Point((2.0 * inch, 2.0 * inch))\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(C, D)\n'
            'AddConstraint(Angle(L1, L2, 5.0 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Angle' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Equal' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        dx, dy = result.positions['D']
        assert dx == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert dy == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_angle_fourth_arg_is_refused(self):
        """A fourth argument does not invent an Angle offset."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'D = Point((2.0 * inch, 2.5 * inch))\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(C, D)\n'
            'AddConstraint(Angle(L1, L2, 45.0 * degree, 0.375 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Angle' in w and 'no AABB invent' in w for w in result.warnings)
        heading = _heading_deg(result, 'C', 'D')
        assert heading == pytest.approx(math.degrees(math.atan2(0.5, 2.0)), abs=1e-6)

    def test_drawing_child_sketch_angle_consumes(self):
        solid = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((3.0 * inch, 3.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Angle(L, 30.0 * degree))\n'
        )
        result = solve_aidl(_wrap_as_drawing(solid, ident='part'))
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'Angle' in w and 'emit-only' in w for w in result.warnings)
        assert _heading_deg(result, 'A', 'B') == pytest.approx(30.0, abs=1e-3)

    def test_assembly_angle_is_refused_no_mates(self):
        """Do not alias Angle to a mate or invent AABB faces."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(Angle(left, right))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert any(
            'Angle' in w and 'no AABB invent' in w for w in skipped)
        assert not any('emit-only' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert asm.mates == []

class TestAidlFixedHonesty:
    """Named Fixed consume or honest refuse — no AABB invent.

    Fixed is Kenforma's unary point pin (``sk.fixed_point``;
    ``px − x0``, ``py − y0``). First unused dedicated
    sketch-residual honesty after Angle (#1226) closed the
    unary-line / two-line sibling. Line / circle Fixed
    refuse is not Angle / AtMidpoint / Length / Equal /
    Coincident — this slice is Fixed consume / honest
    refuse. Sketch Fixed consumes when the operand is a
    point (construction unwraps) and refuses line /
    circle — a bbox is not invented. Fixed on a line is
    not Length / Angle. Fixed on a circle is not
    Diameter. Two-point Fixed is not Coincident.
    Point–line Fixed is not AtMidpoint. Two-line Fixed
    is not Equal / Angle. A second argument is refused
    (Fixed has no offset and is not Coincident / Length /
    Equal / Angle / AtMidpoint). Assembly Fixed is an
    honest refuse — not a mate. Emit of Angle /
    AtMidpoint / Length / Equal / Coincident stays those
    names — Fixed is not invented from another residual,
    AABB, or pose. Emit of ``sk.fixed_point`` stays
    Geometry ``fixed=`` — ``AddConstraint(Fixed)`` is not
    invented. Not a redo of #1226 / #1204 / #1197 / #1191
    / #1186. No AABB invent.

    Consume is well-constrained: Fixed is two residuals
    that pin a point at its reconstructed position. Do
    not invent Coincident / Length / Angle / AtMidpoint /
    Equal so the consume assertion is the residual, not
    extra geometry.
    """

    def test_sketch_point_fixed_consumes(self):
        """Unary point Fixed is the residual — consume, do not invent AABB.

        A is authored Fixed (not Geometry ``fixed=``).
        Coincident must move B to A. Do not invent
        Coincident from two-arg Fixed — this is unary
        Fixed + authored Coincident. Do not invent
        Angle / AtMidpoint / Length / Equal so the
        consume assertion is the residual, not extra
        geometry.
        """
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 2.0 * inch))\n'
            'AddConstraint(Fixed(A))\n'
            'AddConstraint(Coincident(A, B))\n'
        )
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'Fixed' in w and 'emit-only' in w for w in result.warnings)
        assert not any(
            'sketch Fixed' in w and 'AABB' in w for w in result.warnings)
        assert not any('Angle' in w for w in result.warnings)
        assert not any('AtMidpoint' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        assert not any('Equal' in w for w in result.warnings)
        ax, ay = result.positions['A']
        bx, by = result.positions['B']
        assert ax == pytest.approx(0.0, abs=1e-6)
        assert ay == pytest.approx(0.0, abs=1e-6)
        assert bx == pytest.approx(0.0, abs=1e-6)
        assert by == pytest.approx(0.0, abs=1e-6)
        assert bx != pytest.approx(4.0 * INCH_SI, abs=1e-3)

    def test_construction_unwraps_for_fixed(self):
        """Construction wrappers unwrap — Fixed still consumes via Geometry ``fixed=``."""
        sk = _sketch()
        a = sk.point(1.0 * inch, 2.0 * inch, name='A')
        sk.constrain(ConstraintExpr(kind='fixed_point', lhs=sk.construction(a)))
        text = emit_aidl(sk)
        assert 'A = Point((1.0 * inch, 2.0 * inch), fixed=True)\n' in text
        assert 'construction' not in text
        assert 'AddConstraint(Fixed' not in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'sketch Fixed' in w and 'AABB' in w for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(1.0 * INCH_SI, rel=1e-9)
        assert ay == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_from_aidl_reconstructs_authored_fixed(self):
        """Authored Fixed becomes ``sk.fixed_point``; aliases are not invented."""
        text = (
            'Solid("sketch")\n'
            'A = Point((1.0 * inch, 2.0 * inch))\n'
            'AddConstraint(Fixed(A))\n'
        )
        sketch, skipped = sketch_from_aidl(text)
        assert skipped == []
        kinds = {expr.kind for expr in sketch.constraints}
        assert kinds == {'fixed_point'}
        assert not any('Angle' in w for w in skipped)
        assert not any('AtMidpoint' in w for w in skipped)
        assert not any('Length' in w for w in skipped)
        assert not any('Equal' in w for w in skipped)
        assert not any('Coincident' in w for w in skipped)

    def test_sketch_line_fixed_is_refused(self):
        """A line is not a unary point Fixed — Length / Angle are not invented."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Fixed(L))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Fixed' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        assert not any('Angle' in w for w in result.warnings)
        assert not any('Equal' in w for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(0.0, abs=1e-12)

    def test_sketch_circle_fixed_is_refused(self):
        """A circle is not a unary point Fixed — Diameter is not invented."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((1.0 * inch, 0.0 * inch))\n'
            'C = Circle(O, 1.0 * inch)\n'
            'AddConstraint(Coincident(P, C))\n'
            'AddConstraint(Fixed(C))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Fixed' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Diameter' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        assert not any('Angle' in w for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        px, py = result.positions['P']
        assert math.hypot(px, py) == pytest.approx(1.0 * INCH_SI, rel=1e-3)

    def test_sketch_point_point_fixed_is_refused(self):
        """Two points are not Fixed — Coincident is not invented."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 2.0 * inch))\n'
            'AddConstraint(Fixed(A, B))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Fixed' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Coincident' in w for w in result.warnings)
        assert not any('AtMidpoint' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        assert not any('Equal' in w for w in result.warnings)
        assert not any('Angle' in w for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_point_line_fixed_is_refused(self):
        """Point–line Fixed is not AtMidpoint — do not invent the residual."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'L = Line(A, B)\n'
            'M = Point((1.0 * inch, 2.0 * inch))\n'
            'AddConstraint(Fixed(M, L))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Fixed' in w and 'mixed' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('AtMidpoint' in w for w in result.warnings)
        assert not any('Coincident' in w for w in result.warnings)
        assert not any('Angle' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        mx, my = result.positions['M']
        assert mx == pytest.approx(1.0 * INCH_SI, rel=1e-9)
        assert my == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_two_line_fixed_is_refused(self):
        """Two lines are not Fixed — Equal / Angle are not invented."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'D = Point((2.0 * inch, 2.0 * inch))\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(C, D)\n'
            'AddConstraint(Fixed(L1, L2))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Fixed' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Equal' in w for w in result.warnings)
        assert not any('Angle' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        assert not any('AtMidpoint' in w for w in result.warnings)
        dx, dy = result.positions['D']
        assert dx == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert dy == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_line_circle_fixed_is_refused(self):
        """Line–circle Fixed is not Tangent / AtMidpoint / Angle."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((6.0 * inch, 0.0 * inch), fixed=True)\n'
            'L = Line(A, B)\n'
            'O = Point((3.0 * inch, 2.0 * inch))\n'
            'C = Circle(O, 1.0 * inch)\n'
            'AddConstraint(Fixed(C, L))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Fixed' in w and 'mixed' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('Tangent' in w for w in result.warnings)
        assert not any('AtMidpoint' in w for w in result.warnings)
        assert not any('Angle' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        ox, oy = result.positions['O']
        assert ox == pytest.approx(3.0 * INCH_SI, rel=1e-9)
        assert oy == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_circle_circle_fixed_is_refused(self):
        """Two circles are not Fixed — Tangent / Diameter are not invented."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((4.0 * inch, 0.0 * inch))\n'
            'C1 = Circle(O, 1.0 * inch)\n'
            'C2 = Circle(P, 2.0 * inch)\n'
            'AddConstraint(Fixed(C1, C2))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Fixed' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Tangent' in w for w in result.warnings)
        assert not any('Diameter' in w for w in result.warnings)
        assert not any('Equal' in w for w in result.warnings)
        assert not any('Angle' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert py == pytest.approx(0.0, abs=1e-12)

    def test_sketch_fixed_span_is_not_length(self):
        """Fixed(line, span) is not Length — do not invent the unary."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Fixed(L, 5.0 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Fixed' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        assert not any('Angle' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(0.0, abs=1e-12)

    def test_drawing_child_sketch_fixed_consumes(self):
        solid = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 2.0 * inch))\n'
            'AddConstraint(Fixed(A))\n'
            'AddConstraint(Coincident(A, B))\n'
        )
        result = solve_aidl(_wrap_as_drawing(solid, ident='part'))
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'Fixed' in w and 'emit-only' in w for w in result.warnings)
        ax, ay = result.positions['A']
        bx, by = result.positions['B']
        assert ax == pytest.approx(0.0, abs=1e-6)
        assert ay == pytest.approx(0.0, abs=1e-6)
        assert bx == pytest.approx(0.0, abs=1e-6)
        assert by == pytest.approx(0.0, abs=1e-6)

    def test_assembly_fixed_is_refused_no_mates(self):
        """Do not alias Fixed to a mate or invent AABB faces."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(Fixed(left, right))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert any(
            'Fixed' in w and 'no AABB invent' in w for w in skipped)
        assert not any('emit-only' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert asm.mates == []

class TestAidlDistanceHonesty:
    """Named Distance consume or honest refuse — no AABB invent.

    Distance is Kenforma's two-point residual
    (``sk.distance``; ``dx² + dy² − target²``). First unused
    dedicated sketch-residual honesty after Fixed (#1238)
    closed the unary-point sibling. Line / circle Distance
    refuse is not Fixed / Coincident / Length / Angle /
    Equal / AtMidpoint — this slice is Distance consume /
    honest refuse. Sketch Distance consumes when both
    operands are points plus a span (construction unwraps)
    and refuses line / circle — a bbox is not invented.
    Distance on a line is not Length. Distance on a
    circle is not Diameter. Two-line Distance is not
    Equal / Angle. Point–line Distance is not
    AtMidpoint. Two-point Distance without a value is
    not Coincident. Unary Distance is not Fixed. A
    fourth argument is refused (Distance has no offset
    and is not Length / Equal / Angle / AtMidpoint /
    Coincident / Fixed). Assembly Distance is an
    honest refuse — not a mate. Emit of
    ``sk.distance`` stays ``Equation(Distance == span)``
    — ``AddConstraint(Distance)`` is not invented.
    Emit of Fixed / Coincident / Length / Angle /
    Equal / AtMidpoint stays those names — Distance is
    not invented from another residual, AABB, or pose.
    Not a redo of #1238 / #1226 / #1204 / #1197 / #1191
    / #1186. No AABB invent.

    Consume is well-constrained: Distance is one residual
    that pins span when the start and heading are held.
    Do not invent Fixed / Coincident / Length / Angle /
    Equal / AtMidpoint so the consume assertion is the
    residual, not extra geometry.
    """

    def test_sketch_point_point_distance_consumes(self):
        """Two-point Distance is the residual — consume, do not invent AABB.

        A is fixed. Horizontal holds heading. Distance
        pins |AB|. Do not invent Length / Fixed /
        Coincident so the consume assertion is the
        residual, not extra geometry.
        """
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
        assert not any('Fixed' in w for w in result.warnings)
        assert not any('Coincident' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        assert not any('Angle' in w for w in result.warnings)
        assert not any('Equal' in w for w in result.warnings)
        assert not any('AtMidpoint' in w for w in result.warnings)
        ax, ay = result.positions['A']
        bx, by = result.positions['B']
        assert ax == pytest.approx(0.0, abs=1e-6)
        assert ay == pytest.approx(0.0, abs=1e-6)
        assert abs(bx - ax) == pytest.approx(5.0 * INCH_SI, rel=1e-3)
        assert ay == pytest.approx(by, abs=1e-6)
        assert bx != pytest.approx(2.0 * INCH_SI, abs=1e-3)

    def test_construction_unwraps_for_distance(self):
        """Construction wrappers unwrap — Distance still consumes via Equation."""
        sk = _sketch()
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(2.0 * inch, 0.0 * inch, name='B')
        line = sk.line(a, b, name='L')
        sk.constrain(
            sk.fixed_point(a),
            sk.horizontal(line),
            sk.distance(sk.construction(a), b) == 5.0 * inch,
        )
        text = emit_aidl(sk)
        assert 'AddConstraint(Equation(Distance(A, B) == 5.0 * inch))\n' in text
        assert 'construction' not in text
        assert 'AddConstraint(Distance' not in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'sketch Distance' in w and 'AABB' in w for w in result.warnings)
        ax, ay = result.positions['A']
        bx, by = result.positions['B']
        assert abs(bx - ax) == pytest.approx(5.0 * INCH_SI, rel=1e-3)
        assert ay == pytest.approx(by, abs=1e-6)

    def test_sketch_from_aidl_reconstructs_authored_distance(self):
        """Authored Distance becomes ``sk.distance``; aliases are not invented."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((2.0 * inch, 0.0 * inch))\n'
            'AddConstraint(Distance(A, B, 5.0 * inch))\n'
        )
        sketch, skipped = sketch_from_aidl(text)
        assert skipped == []
        kinds = {expr.kind for expr in sketch.constraints}
        # Geometry fixed=True is the Wave 194 Fixed path, not Distance invent.
        assert kinds == {'distance', 'fixed_point'}
        assert not any('Fixed' in w for w in skipped)
        assert not any('Coincident' in w for w in skipped)
        assert not any('Length' in w for w in skipped)
        assert not any('Angle' in w for w in skipped)
        assert not any('Equal' in w for w in skipped)
        assert not any('AtMidpoint' in w for w in skipped)

    def test_sketch_circle_distance_is_refused(self):
        """A circle is not two-point Distance — Diameter is not invented."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((1.0 * inch, 0.0 * inch))\n'
            'C = Circle(O, 1.0 * inch)\n'
            'AddConstraint(Coincident(P, C))\n'
            'AddConstraint(Distance(C, 5.0 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Distance' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Diameter' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        assert not any('Fixed' in w for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        px, py = result.positions['P']
        assert math.hypot(px, py) == pytest.approx(1.0 * INCH_SI, rel=1e-3)

    def test_sketch_point_point_distance_without_value_is_refused(self):
        """Two points without a span are not Coincident — do not invent the residual."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 2.0 * inch))\n'
            'AddConstraint(Distance(A, B))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Distance' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Coincident' in w for w in result.warnings)
        assert not any('Fixed' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        assert not any('Angle' in w for w in result.warnings)
        assert not any('Equal' in w for w in result.warnings)
        assert not any('AtMidpoint' in w for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_point_line_distance_is_refused(self):
        """Point–line Distance is not AtMidpoint — do not invent the residual."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'L = Line(A, B)\n'
            'M = Point((1.0 * inch, 2.0 * inch))\n'
            'AddConstraint(Distance(M, L, 5.0 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Distance' in w and 'mixed' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('AtMidpoint' in w for w in result.warnings)
        assert not any('Coincident' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        assert not any('Fixed' in w for w in result.warnings)
        mx, my = result.positions['M']
        assert mx == pytest.approx(1.0 * INCH_SI, rel=1e-9)
        assert my == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_line_circle_distance_is_refused(self):
        """Line–circle Distance is not Tangent / AtMidpoint / Length."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((6.0 * inch, 0.0 * inch), fixed=True)\n'
            'L = Line(A, B)\n'
            'O = Point((3.0 * inch, 2.0 * inch))\n'
            'C = Circle(O, 1.0 * inch)\n'
            'AddConstraint(Distance(C, L, 5.0 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Distance' in w and 'mixed' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('Tangent' in w for w in result.warnings)
        assert not any('AtMidpoint' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        assert not any('Angle' in w for w in result.warnings)
        ox, oy = result.positions['O']
        assert ox == pytest.approx(3.0 * INCH_SI, rel=1e-9)
        assert oy == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_circle_circle_distance_is_refused(self):
        """Two circles are not Distance — Tangent / Diameter are not invented."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((4.0 * inch, 0.0 * inch))\n'
            'C1 = Circle(O, 1.0 * inch)\n'
            'C2 = Circle(P, 2.0 * inch)\n'
            'AddConstraint(Distance(C1, C2, 5.0 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Distance' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Tangent' in w for w in result.warnings)
        assert not any('Diameter' in w for w in result.warnings)
        assert not any('Equal' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert py == pytest.approx(0.0, abs=1e-12)

    def test_sketch_unary_distance_is_not_fixed(self):
        """A lone point is not a Distance residual — Fixed is not invented.

        B is Geometry-fixed. Coincident must move A to B. If
        Distance invented Fixed on A, A would stay at (1, 2).
        """
        text = (
            'Solid("sketch")\n'
            'A = Point((1.0 * inch, 2.0 * inch))\n'
            'B = Point((4.0 * inch, 2.0 * inch), fixed=True)\n'
            'AddConstraint(Distance(A))\n'
            'AddConstraint(Coincident(A, B))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Distance' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Fixed' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        ax, ay = result.positions['A']
        bx, by = result.positions['B']
        assert ax == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert ay == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert bx == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert ax != pytest.approx(1.0 * INCH_SI, abs=1e-3)

    def test_sketch_distance_span_is_not_length(self):
        """Distance(line, span) is not Length — do not invent the unary."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Distance(L, 5.0 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Distance' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        assert not any('Angle' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(0.0, abs=1e-12)

    def test_sketch_distance_angle_value_is_refused(self):
        """Distance(A, B, theta) is not Angle — do not invent the residual."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((2.0 * inch, 0.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Horizontal(L))\n'
            'AddConstraint(Distance(A, B, 30.0 * degree))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Distance' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Angle' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(0.0, abs=1e-12)

    def test_sketch_distance_fourth_arg_is_refused(self):
        """A fourth argument does not invent a Distance offset."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((2.0 * inch, 0.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Horizontal(L))\n'
            'AddConstraint(Distance(A, B, 5.0 * inch, 0.375 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Distance' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(0.0, abs=1e-12)

    def test_sketch_equation_distance_on_lines_is_refused(self):
        """Equation(Distance) on lines is not Length / Equal."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch))\n'
            'L = Line(A, B)\n'
            'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'D = Point((2.0 * inch, 2.0 * inch))\n'
            'L2 = Line(C, D)\n'
            'AddConstraint(Equation(Distance(L, L2) == 5.0 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Distance' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        assert not any('Equal' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(0.0, abs=1e-12)

    def test_drawing_child_sketch_distance_consumes(self):
        solid = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((2.0 * inch, 0.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Horizontal(L))\n'
            'AddConstraint(Distance(A, B, 5.0 * inch))\n'
        )
        result = solve_aidl(_wrap_as_drawing(solid, ident='part'))
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'Distance' in w and 'emit-only' in w for w in result.warnings)
        ax, ay = result.positions['A']
        bx, by = result.positions['B']
        assert abs(bx - ax) == pytest.approx(5.0 * INCH_SI, rel=1e-3)
        assert ay == pytest.approx(by, abs=1e-6)

    def test_assembly_distance_is_refused_no_mates(self):
        """Do not alias Distance to a mate or invent AABB faces."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(Distance(left, right, 5.0 * inch))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert any(
            'Distance' in w and 'no AABB invent' in w for w in skipped)
        assert not any('emit-only' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert asm.mates == []

class TestAidlConcentricHonesty:
    """Named Concentric consume or honest refuse — no AABB invent.

    Concentric is Kenforma's two-circle residual
    (``sk.concentric``; centre coincidence). First unused
    dedicated sketch-residual honesty after Distance (#1251)
    closed the two-point sibling. Point / line Concentric
    refuse is not Fixed / Length / Angle / Distance /
    Coincident (point-line) / Equal / AtMidpoint — this
    slice is Concentric consume / honest refuse. Sketch
    Concentric consumes when both operands are circles
    (construction unwraps) and refuses point / line — a
    bbox is not invented. Two-point Concentric is not
    Coincident / Distance. Point–line Concentric is not
    Coincident / AtMidpoint. Two-line Concentric is not
    Equal / Angle / Distance. Line–circle Concentric is
    not Tangent. Unary Concentric is not Fixed / Length /
    Diameter. A third argument is refused (Concentric
    has no offset and is not Distance / Equal / Length /
    Angle / AtMidpoint / Coincident / Fixed). Assembly
    Concentric is an honest refuse — not a mate. Emit of
    ``sk.concentric`` stays ``Coincident`` of the centres
    — ``AddConstraint(Concentric)`` is not invented
    (AIDL has no Concentric ctor). Emit of Fixed /
    Length / Angle / Distance / Equal / AtMidpoint
    stays those names — Concentric is not invented
    from another residual, AABB, or pose. Not a redo
    of #1251 / #1238 / #1226 / #1204 / #1197 / #1191
    / #1186. No AABB invent.

    Consume is well-constrained: Concentric is centre
    coincidence that pins the free centre when the
    other is held. Do not invent Fixed / Length /
    Angle / Distance / Coincident / Equal /
    AtMidpoint so the consume assertion is the
    residual, not extra geometry. Geometry
    ``fixed=True`` beside Concentric reconstructs
    ``fixed_point`` (Wave 194) — do not assert kinds
    == {only concentric}.
    """

    def test_sketch_circle_circle_concentric_consumes(self):
        """Two-circle Concentric is the residual — consume, do not invent AABB.

        O is Geometry-fixed. Concentric pins P to O.
        Do not invent Coincident / Distance / Fixed
        so the consume assertion is the residual,
        not extra geometry.
        """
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
        assert not any('Fixed' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        assert not any('Angle' in w for w in result.warnings)
        assert not any('Distance' in w for w in result.warnings)
        assert not any('Coincident' in w for w in result.warnings)
        assert not any('Equal' in w for w in result.warnings)
        assert not any('AtMidpoint' in w for w in result.warnings)
        ox, oy = result.positions['O']
        px, py = result.positions['P']
        assert ox == pytest.approx(0.0, abs=1e-6)
        assert oy == pytest.approx(0.0, abs=1e-6)
        assert px == pytest.approx(ox, abs=1e-6)
        assert py == pytest.approx(oy, abs=1e-6)
        assert px != pytest.approx(3.0 * INCH_SI, abs=1e-3)

    def test_construction_unwraps_for_concentric(self):
        """Construction wrappers unwrap — Concentric still consumes via centre Coincident."""
        sk = _sketch()
        o = sk.point(0.0 * inch, 0.0 * inch, name='O')
        p = sk.point(3.0 * inch, 2.0 * inch, name='P')
        c1 = sk.circle(o, 1.0 * inch, name='C1')
        c2 = sk.circle(p, 2.0 * inch, name='C2')
        sk.constrain(
            sk.fixed_point(o),
            sk.concentric(sk.construction(c1), c2),
        )
        text = emit_aidl(sk)
        assert 'AddConstraint(Coincident(O, P))\n' in text
        assert 'construction' not in text
        assert 'Concentric' not in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'sketch Concentric' in w and 'AABB' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(0.0, abs=1e-6)
        assert py == pytest.approx(0.0, abs=1e-6)

    def test_sketch_from_aidl_reconstructs_authored_concentric(self):
        """Authored Concentric becomes ``sk.concentric``; aliases are not invented.

        Geometry ``fixed=True`` is the Wave 194 Fixed path, not
        Concentric inventing Fixed. Expect ``fixed_point`` beside
        ``concentric`` — do not assert kinds == {only concentric}.
        """
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((3.0 * inch, 2.0 * inch))\n'
            'C1 = Circle(O, 1.0 * inch)\n'
            'C2 = Circle(P, 2.0 * inch)\n'
            'AddConstraint(Concentric(C1, C2))\n'
        )
        sketch, skipped = sketch_from_aidl(text)
        assert skipped == []
        kinds = {expr.kind for expr in sketch.constraints}
        assert kinds == {'concentric', 'fixed_point'}
        assert not any('Fixed' in w for w in skipped)
        assert not any('Length' in w for w in skipped)
        assert not any('Angle' in w for w in skipped)
        assert not any('Distance' in w for w in skipped)
        assert not any('Coincident' in w for w in skipped)
        assert not any('Equal' in w for w in skipped)
        assert not any('AtMidpoint' in w for w in skipped)

    def test_sketch_point_point_concentric_is_refused(self):
        """Two points are not Concentric — Coincident / Distance are not invented."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 2.0 * inch))\n'
            'AddConstraint(Concentric(A, B))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Concentric' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Coincident' in w for w in result.warnings)
        assert not any('Distance' in w for w in result.warnings)
        assert not any('Fixed' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        assert not any('Angle' in w for w in result.warnings)
        assert not any('Equal' in w for w in result.warnings)
        assert not any('AtMidpoint' in w for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_point_line_concentric_is_refused(self):
        """Point–line Concentric is not Coincident / AtMidpoint."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'L = Line(A, B)\n'
            'M = Point((1.0 * inch, 2.0 * inch))\n'
            'AddConstraint(Concentric(M, L))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Concentric' in w and 'mixed' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('Coincident' in w for w in result.warnings)
        assert not any('AtMidpoint' in w for w in result.warnings)
        assert not any('Distance' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        assert not any('Fixed' in w for w in result.warnings)
        mx, my = result.positions['M']
        assert mx == pytest.approx(1.0 * INCH_SI, rel=1e-9)
        assert my == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_two_line_concentric_is_refused(self):
        """Two lines are not Concentric — Equal / Angle / Distance are not invented."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'D = Point((2.0 * inch, 2.0 * inch))\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(C, D)\n'
            'AddConstraint(Concentric(L1, L2))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Concentric' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Equal' in w for w in result.warnings)
        assert not any('Angle' in w for w in result.warnings)
        assert not any('Distance' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        assert not any('AtMidpoint' in w for w in result.warnings)
        dx, dy = result.positions['D']
        assert dx == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert dy == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_line_circle_concentric_is_refused(self):
        """Line–circle Concentric is not Tangent / AtMidpoint / Length."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((6.0 * inch, 0.0 * inch), fixed=True)\n'
            'L = Line(A, B)\n'
            'O = Point((3.0 * inch, 2.0 * inch))\n'
            'C = Circle(O, 1.0 * inch)\n'
            'AddConstraint(Concentric(C, L))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Concentric' in w and 'mixed' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('Tangent' in w for w in result.warnings)
        assert not any('AtMidpoint' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        assert not any('Distance' in w for w in result.warnings)
        ox, oy = result.positions['O']
        assert ox == pytest.approx(3.0 * INCH_SI, rel=1e-9)
        assert oy == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_point_circle_concentric_is_refused(self):
        """Point–circle Concentric is not Coincident (point-on-curve)."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((2.0 * inch, 1.0 * inch))\n'
            'C = Circle(O, 1.0 * inch)\n'
            'AddConstraint(Concentric(P, C))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Concentric' in w and 'mixed' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('Coincident' in w for w in result.warnings)
        assert not any('Distance' in w for w in result.warnings)
        assert not any('Fixed' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert py == pytest.approx(1.0 * INCH_SI, rel=1e-9)

    def test_sketch_unary_concentric_is_not_fixed(self):
        """A lone point is not a Concentric residual — Fixed is not invented.

        B is Geometry-fixed. Coincident must move A to B. If
        Concentric invented Fixed on A, A would stay at (1, 2).
        """
        text = (
            'Solid("sketch")\n'
            'A = Point((1.0 * inch, 2.0 * inch))\n'
            'B = Point((4.0 * inch, 2.0 * inch), fixed=True)\n'
            'AddConstraint(Concentric(A))\n'
            'AddConstraint(Coincident(A, B))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Concentric' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Fixed' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        assert not any('Distance' in w for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        ax, ay = result.positions['A']
        bx, by = result.positions['B']
        assert ax == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert ay == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert bx == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert ax != pytest.approx(1.0 * INCH_SI, abs=1e-3)

    def test_sketch_unary_circle_concentric_is_not_diameter(self):
        """A lone circle is not Concentric — Diameter / Length are not invented."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((1.0 * inch, 0.0 * inch))\n'
            'C = Circle(O, 1.0 * inch)\n'
            'AddConstraint(Coincident(P, C))\n'
            'AddConstraint(Concentric(C))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Concentric' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Diameter' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        assert not any('Fixed' in w for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        px, py = result.positions['P']
        assert math.hypot(px, py) == pytest.approx(1.0 * INCH_SI, rel=1e-3)

    def test_sketch_concentric_third_arg_is_refused(self):
        """A third argument does not invent a Concentric Distance / Equal."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((3.0 * inch, 2.0 * inch))\n'
            'C1 = Circle(O, 1.0 * inch)\n'
            'C2 = Circle(P, 2.0 * inch)\n'
            'AddConstraint(Concentric(C1, C2, 5.0 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Concentric' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Distance' in w for w in result.warnings)
        assert not any('Equal' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(3.0 * INCH_SI, rel=1e-9)
        assert py == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_line_concentric_span_is_not_length(self):
        """Concentric(line, span) is not Length — do not invent the unary."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Concentric(L, 5.0 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Concentric' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        assert not any('Angle' in w for w in result.warnings)
        assert not any('Distance' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(0.0, abs=1e-12)

    def test_drawing_child_sketch_concentric_consumes(self):
        solid = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((3.0 * inch, 2.0 * inch))\n'
            'C1 = Circle(O, 1.0 * inch)\n'
            'C2 = Circle(P, 2.0 * inch)\n'
            'AddConstraint(Concentric(C1, C2))\n'
        )
        result = solve_aidl(_wrap_as_drawing(solid, ident='part'))
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'Concentric' in w and 'emit-only' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(0.0, abs=1e-6)
        assert py == pytest.approx(0.0, abs=1e-6)

    def test_assembly_concentric_is_refused_no_mates(self):
        """Do not alias Concentric to a mate or invent AABB faces."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(Concentric(left, right))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert any(
            'Concentric' in w and 'no AABB invent' in w for w in skipped)
        assert not any('emit-only' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert asm.mates == []

class TestAidlRadiusHonesty:
    """Named Radius consume or honest refuse — no AABB invent.

    Radius is Kenforma's unary circle / arc residual
    (``sk.radius``; value is r). First unused dedicated
    sketch-residual honesty after Concentric (#1273)
    closed the two-circle sibling. Line / point Radius
    refuse is not Concentric / Coincident / Length /
    Diameter / Fixed / Distance / Equal / Angle /
    Tangent — this slice is Radius consume / honest
    refuse. Sketch Radius consumes when the operand is
    a circle or arc plus a span (construction unwraps)
    and refuses line / point — a bbox is not invented.
    Radius on a line is not Length. Radius on a point
    is not Fixed. Unary Radius is not Diameter / Fixed /
    Length. Two-entity Radius is not Tangent /
    Concentric / Coincident / Distance / Equal / Angle.
    A third argument is refused (Radius has no offset
    and is not Diameter / Distance / Equal / Length /
    Angle / AtMidpoint / Coincident / Fixed /
    Concentric / Tangent). Assembly Radius is an
    honest refuse — not a mate. Emit of ``sk.radius``
    stays ``Diameter`` (2r) — ``AddConstraint(Radius)``
    is not invented (AIDL has no Radius ctor). Emit of
    Concentric / Coincident / Length / Diameter /
    Fixed / Distance / Equal / Angle / Tangent stays
    those names — Radius is not invented from another
    residual, AABB, or pose. Not a redo of #1273 /
    #1251 / #1238 / #1226 / #1204 / #1197 / #1191 /
    #1186 / #1181. No AABB invent.

    Consume is well-constrained: Radius is one residual
    that pins r when the centre and heading are held.
    Do not invent Diameter / Fixed / Length /
    Concentric / Coincident so the consume assertion
    is the residual, not extra geometry. Geometry
    ``fixed=True`` beside Radius reconstructs
    ``fixed_point`` (Wave 194) — do not assert kinds
    == {only radius}. Authored Radius value is r, not
    2r — do not invent Diameter's half-span.
    """

    def test_sketch_circle_radius_consumes(self):
        """Unary circle Radius is the residual — consume, do not invent AABB.

        O is Geometry-fixed. Horizontal holds heading.
        Coincident keeps P on C. Radius pins r. Do not
        invent Diameter / Fixed / Length so the consume
        assertion is the residual, not extra geometry.
        Radius(C, 2.0 * inch) is r = 2 in, not Diameter's
        span/2.
        """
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
        assert not any('Diameter' in w for w in result.warnings)
        assert not any('Fixed' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        assert not any('Concentric' in w for w in result.warnings)
        assert not any('Distance' in w for w in result.warnings)
        assert not any('Equal' in w for w in result.warnings)
        assert not any('Angle' in w for w in result.warnings)
        assert not any('Tangent' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(2.0 * INCH_SI, rel=1e-3)
        assert py == pytest.approx(0.0, abs=1e-6)
        assert px != pytest.approx(1.0 * INCH_SI, abs=1e-4)

    def test_honest_radius_emit_stays_diameter(self):
        """#712 Diameter emit still consumes; AddConstraint(Radius) is not invented."""
        sk = _radius_off_target()
        text = emit_aidl(sk)
        assert 'AddConstraint(Diameter(C, 4.0 * inch))\n' in text
        assert 'AddConstraint(Radius' not in text
        assert 'Concentric' not in text
        assert 'AddConstraint(Fixed' not in text
        assert 'Length' not in text
        assert 'Distance' not in text
        assert 'Equal' not in text
        assert 'Angle' not in text
        assert 'Tangent' not in text
        native = ConstraintSolver().solve(sk)
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'Radius' in w and 'emit-only' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(native.positions['P'][0], rel=1e-12)
        assert px == pytest.approx(2.0 * INCH_SI, rel=1e-3)
        assert py == pytest.approx(0.0, abs=1e-6)

    def test_construction_unwraps_for_radius(self):
        """Construction wrappers unwrap — Radius still consumes via Diameter emit."""
        sk = _sketch()
        o = sk.point(0.0 * inch, 0.0 * inch, name='O')
        raw = sk.circle(o, 1.0 * inch, name='C')
        p = sk.point(1.0 * inch, 0.0 * inch, name='P')
        spoke = sk.line(o, p, name='L')
        sk.constrain(
            sk.fixed_point(o),
            sk.horizontal(spoke),
            sk.on_curve(p, raw),
            sk.radius(sk.construction(raw)) == 2.0 * inch,
        )
        text = emit_aidl(sk)
        assert 'AddConstraint(Diameter(C, 4.0 * inch))\n' in text
        assert 'construction' not in text
        assert 'AddConstraint(Radius' not in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'sketch Radius' in w and 'AABB' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(2.0 * INCH_SI, rel=1e-3)
        assert py == pytest.approx(0.0, abs=1e-6)

    def test_sketch_from_aidl_reconstructs_authored_radius(self):
        """Authored Radius becomes ``sk.radius``; aliases are not invented.

        Geometry ``fixed=True`` is the Wave 194 Fixed path, not
        Radius inventing Fixed. Expect ``fixed_point`` beside
        ``radius`` — do not assert kinds == {only radius}.
        """
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Circle(O, 1.0 * inch)\n'
            'AddConstraint(Radius(C, 2.0 * inch))\n'
        )
        sketch, skipped = sketch_from_aidl(text)
        assert skipped == []
        kinds = {expr.kind for expr in sketch.constraints}
        assert kinds == {'radius', 'fixed_point'}
        assert not any('Diameter' in w for w in skipped)
        assert not any('Fixed' in w for w in skipped)
        assert not any('Length' in w for w in skipped)
        assert not any('Concentric' in w for w in skipped)
        assert not any('Coincident' in w for w in skipped)
        assert not any('Distance' in w for w in skipped)
        assert not any('Equal' in w for w in skipped)
        assert not any('Angle' in w for w in skipped)
        assert not any('Tangent' in w for w in skipped)

    def test_sketch_point_radius_is_refused(self):
        """A point is not unary circle Radius — Fixed is not invented."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 2.0 * inch), fixed=True)\n'
            'AddConstraint(Radius(A, 4.0 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Radius' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Fixed' in w for w in result.warnings)
        assert not any('Diameter' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)

    def test_sketch_circle_line_radius_is_refused(self):
        """Circle–line Radius is not Tangent — do not invent the residual."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((6.0 * inch, 0.0 * inch), fixed=True)\n'
            'L = Line(A, B)\n'
            'O = Point((3.0 * inch, 2.0 * inch))\n'
            'C = Circle(O, 1.0 * inch)\n'
            'AddConstraint(Radius(C, L))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Radius' in w and 'mixed' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('Tangent' in w for w in result.warnings)
        assert not any('Diameter' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        ox, oy = result.positions['O']
        assert ox == pytest.approx(3.0 * INCH_SI, rel=1e-9)
        assert oy == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_two_circle_radius_is_refused(self):
        """Two circles are not unary Radius — Concentric / Tangent are not invented."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((4.0 * inch, 0.0 * inch))\n'
            'C1 = Circle(O, 1.0 * inch)\n'
            'C2 = Circle(P, 1.0 * inch)\n'
            'AddConstraint(Radius(C1, C2))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Radius' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Concentric' in w for w in result.warnings)
        assert not any('Tangent' in w for w in result.warnings)
        assert not any('Diameter' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert py == pytest.approx(0.0, abs=1e-12)

    def test_sketch_two_point_radius_is_refused(self):
        """Two points are not Radius — Coincident / Distance are not invented."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 2.0 * inch))\n'
            'AddConstraint(Radius(A, B))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Radius' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Coincident' in w for w in result.warnings)
        assert not any('Distance' in w for w in result.warnings)
        assert not any('Fixed' in w for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_point_line_radius_is_refused(self):
        """Point–line Radius is not Coincident / AtMidpoint."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'L = Line(A, B)\n'
            'M = Point((1.0 * inch, 2.0 * inch))\n'
            'AddConstraint(Radius(M, L))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Radius' in w and 'mixed' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('Coincident' in w for w in result.warnings)
        assert not any('AtMidpoint' in w for w in result.warnings)
        assert not any('Distance' in w for w in result.warnings)
        mx, my = result.positions['M']
        assert mx == pytest.approx(1.0 * INCH_SI, rel=1e-9)
        assert my == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_two_line_radius_is_refused(self):
        """Two lines are not Radius — Equal / Angle / Length are not invented."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'D = Point((2.0 * inch, 2.0 * inch))\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(C, D)\n'
            'AddConstraint(Radius(L1, L2))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Radius' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Equal' in w for w in result.warnings)
        assert not any('Angle' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        assert not any('Distance' in w for w in result.warnings)
        dx, dy = result.positions['D']
        assert dx == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert dy == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_point_circle_radius_is_refused(self):
        """Point–circle Radius is not Coincident (point-on-curve)."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((2.0 * inch, 1.0 * inch))\n'
            'C = Circle(O, 1.0 * inch)\n'
            'AddConstraint(Radius(P, C))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Radius' in w and 'mixed' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('Coincident' in w for w in result.warnings)
        assert not any('Diameter' in w for w in result.warnings)
        assert not any('Distance' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert py == pytest.approx(1.0 * INCH_SI, rel=1e-9)

    def test_sketch_unary_radius_is_not_diameter(self):
        """A lone circle is not a Radius residual — Diameter is not invented."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((1.0 * inch, 0.0 * inch))\n'
            'C = Circle(O, 1.0 * inch)\n'
            'AddConstraint(Coincident(P, C))\n'
            'AddConstraint(Radius(C))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Radius' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Diameter' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        assert not any('Fixed' in w for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        px, py = result.positions['P']
        assert math.hypot(px, py) == pytest.approx(1.0 * INCH_SI, rel=1e-3)

    def test_sketch_unary_radius_is_not_fixed(self):
        """A lone point is not a Radius residual — Fixed is not invented.

        B is Geometry-fixed. Coincident must move A to B. If
        Radius invented Fixed on A, A would stay at (1, 2).
        """
        text = (
            'Solid("sketch")\n'
            'A = Point((1.0 * inch, 2.0 * inch))\n'
            'B = Point((4.0 * inch, 2.0 * inch), fixed=True)\n'
            'AddConstraint(Radius(A))\n'
            'AddConstraint(Coincident(A, B))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Radius' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Fixed' in w for w in result.warnings)
        assert not any('Diameter' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        ax, ay = result.positions['A']
        bx, by = result.positions['B']
        assert ax == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert ay == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert bx == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert ax != pytest.approx(1.0 * INCH_SI, abs=1e-3)

    def test_sketch_radius_span_is_not_length(self):
        """Radius(line, span) is not Length — do not invent the unary."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Radius(L, 5.0 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Radius' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        assert not any('Angle' in w for w in result.warnings)
        assert not any('Diameter' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(0.0, abs=1e-12)

    def test_sketch_radius_angle_value_is_refused(self):
        """Radius(C, theta) is not Angle — do not invent the residual."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((1.0 * inch, 0.0 * inch))\n'
            'C = Circle(O, 1.0 * inch)\n'
            'AddConstraint(Coincident(P, C))\n'
            'AddConstraint(Radius(C, 30.0 * degree))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Radius' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Angle' in w for w in result.warnings)
        assert not any('Diameter' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        px, py = result.positions['P']
        assert math.hypot(px, py) == pytest.approx(1.0 * INCH_SI, rel=1e-3)

    def test_sketch_radius_third_arg_is_refused(self):
        """A third argument does not invent a Radius Diameter / Distance."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((1.0 * inch, 0.0 * inch))\n'
            'C = Circle(O, 1.0 * inch)\n'
            'AddConstraint(Coincident(P, C))\n'
            'AddConstraint(Radius(C, 2.0 * inch, 0.375 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Radius' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Diameter' in w for w in result.warnings)
        assert not any('Distance' in w for w in result.warnings)
        assert not any('Equal' in w for w in result.warnings)
        px, py = result.positions['P']
        assert math.hypot(px, py) == pytest.approx(1.0 * INCH_SI, rel=1e-3)

    def test_drawing_child_sketch_radius_consumes(self):
        solid = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((1.0 * inch, 0.0 * inch))\n'
            'C = Circle(O, 1.0 * inch)\n'
            'L = Line(O, P)\n'
            'AddConstraint(Horizontal(L))\n'
            'AddConstraint(Coincident(P, C))\n'
            'AddConstraint(Radius(C, 2.0 * inch))\n'
        )
        result = solve_aidl(_wrap_as_drawing(solid, ident='part'))
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'Radius' in w and 'emit-only' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(2.0 * INCH_SI, rel=1e-3)
        assert py == pytest.approx(0.0, abs=1e-6)

    def test_assembly_radius_is_refused_no_mates(self):
        """Do not alias Radius to a mate or invent AABB faces."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(Radius(left, right))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert any(
            'Radius' in w and 'no AABB invent' in w for w in skipped)
        assert not any('emit-only' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert asm.mates == []

class TestAidlOnCurveHonesty:
    """Named OnCurve / PointOn consume or honest refuse — no AABB invent.

    OnCurve is Kenforma's point-on-curve residual
    (``sk.on_curve``). PointOn is the same residual.
    First unused dedicated sketch-residual honesty
    after Radius (#1284) closed the unary circle /
    arc sibling. Two-point / two-line / two-circle /
    line-circle OnCurve refuse is not Coincident /
    Radius / Length / Diameter / Fixed / Distance /
    Equal / Angle / Tangent / Concentric — this
    slice is OnCurve consume / honest refuse. Sketch
    OnCurve / PointOn consumes when the pair is a
    point and a line or circle (construction
    unwraps) and refuses two-point / two-line /
    two-circle / line-circle — a bbox is not
    invented. Two-point OnCurve is not Coincident /
    Distance. Two-line OnCurve is not Equal / Angle
    / Distance. Two-circle OnCurve is not
    Concentric / Tangent. Line–circle OnCurve is
    not Tangent. Unary OnCurve is not Fixed /
    Length / Diameter / Radius. A third argument
    is refused (OnCurve has no offset and is not
    Distance / Equal / Length / Angle / AtMidpoint
    / Coincident / Fixed / Radius / Diameter /
    Concentric / Tangent). Assembly OnCurve /
    PointOn is an honest refuse — not a mate. Emit
    of ``sk.on_curve`` stays ``Coincident(point,
    curve)`` — ``AddConstraint(OnCurve)`` /
    ``PointOn`` is not invented (established emit
    shape). Emit of Radius / Coincident / Length /
    Diameter / Fixed / Distance / Equal / Angle /
    Tangent / Concentric stays those names —
    OnCurve is not invented from another residual,
    AABB, or pose. Not a redo of #1284 / #1273 /
    #1251 / #1238 / #1226 / #1204 / #1197. No
    AABB invent.

    Consume is well-constrained: OnCurve is the
    point-on-curve residual that pins P when the
    curve is held. Do not invent Coincident /
    Fixed / Radius / Diameter so the consume
    assertion is the residual, not extra
    geometry. Geometry ``fixed=True`` beside
    OnCurve reconstructs ``fixed_point`` (Wave
    194) — do not assert kinds == {only
    on_curve}. OnCurve must not invent Fixed.
    """

    def test_sketch_point_line_oncurve_consumes(self):
        """Point-on-line OnCurve is the residual — consume, do not invent AABB."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'L = Line(A, B)\n'
            'P = Point((2.0 * inch, 1.0 * inch))\n'
            'AddConstraint(OnCurve(P, L))\n'
        )
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'OnCurve' in w and 'emit-only' in w for w in result.warnings)
        assert not any(
            'sketch OnCurve' in w and 'AABB' in w for w in result.warnings)
        assert not any('Coincident' in w for w in result.warnings)
        assert not any('Radius' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        assert not any('Diameter' in w for w in result.warnings)
        assert not any('Fixed' in w for w in result.warnings)
        assert not any('Distance' in w for w in result.warnings)
        assert not any('Equal' in w for w in result.warnings)
        assert not any('Angle' in w for w in result.warnings)
        assert not any('Tangent' in w for w in result.warnings)
        assert not any('Concentric' in w for w in result.warnings)
        _px, py = result.positions['P']
        assert py == pytest.approx(0.0, abs=1e-5)
        assert py != pytest.approx(1.0 * INCH_SI, abs=1e-4)

    def test_sketch_line_point_oncurve_consumes(self):
        """Argument order does not invent a different residual."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'L = Line(A, B)\n'
            'P = Point((2.0 * inch, 1.0 * inch))\n'
            'AddConstraint(OnCurve(L, P))\n'
        )
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()
        _px, py = result.positions['P']
        assert py == pytest.approx(0.0, abs=1e-5)

    def test_sketch_point_circle_oncurve_consumes(self):
        """Point-on-circle OnCurve is the residual — consume.

        ``on_curve`` is ``|P−O|² − r²``. ``C_r`` stays a free
        Diameter residual — OnCurve does not invent Diameter
        or Radius. Horizontal pins P to the x-axis; authored
        Diameter holds the 1 in span so consume has to move
        P onto C.
        """
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((2.0 * inch, 0.0 * inch))\n'
            'C = Circle(O, 1.0 * inch)\n'
            'L = Line(O, P)\n'
            'AddConstraint(Horizontal(L))\n'
            'AddConstraint(Diameter(C, 2.0 * inch))\n'
            'AddConstraint(OnCurve(P, C))\n'
        )
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'OnCurve' in w and 'emit-only' in w for w in result.warnings)
        assert not any(
            'sketch OnCurve' in w and 'AABB' in w for w in result.warnings)
        assert not any('Coincident' in w for w in result.warnings)
        assert not any('Radius' in w for w in result.warnings)
        assert not any('Tangent' in w for w in result.warnings)
        assert not any('Equal' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        assert not any(
            'Diameter' in w and 'AABB' in w for w in result.warnings)
        px, py = result.positions['P']
        radius = (px ** 2 + py ** 2) ** 0.5
        assert radius == pytest.approx(1.0 * INCH_SI, rel=1e-3)
        assert abs(px) == pytest.approx(1.0 * INCH_SI, rel=1e-3)
        assert py == pytest.approx(0.0, abs=1e-6)
        assert px != pytest.approx(2.0 * INCH_SI, abs=1e-4)

    def test_sketch_point_line_pointon_consumes(self):
        """PointOn is the OnCurve alias — consume the same residual."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'L = Line(A, B)\n'
            'P = Point((2.0 * inch, 1.0 * inch))\n'
            'AddConstraint(PointOn(P, L))\n'
        )
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'PointOn' in w and 'emit-only' in w for w in result.warnings)
        assert not any(
            'sketch PointOn' in w and 'AABB' in w for w in result.warnings)
        assert not any('OnCurve' in w for w in result.warnings)
        assert not any('Coincident' in w for w in result.warnings)
        _px, py = result.positions['P']
        assert py == pytest.approx(0.0, abs=1e-5)
        assert py != pytest.approx(1.0 * INCH_SI, abs=1e-4)

    def test_honest_oncurve_emit_stays_coincident(self):
        """#706 Coincident emit still consumes; AddConstraint(OnCurve) is not invented."""
        sk = _on_curve_off_target()
        text = emit_aidl(sk)
        assert 'AddConstraint(Coincident(P, C))\n' in text
        assert 'OnCurve' not in text
        assert 'PointOn' not in text
        assert 'AddConstraint(Fixed' not in text
        native = ConstraintSolver().solve(sk)
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'OnCurve' in w and 'emit-only' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(native.positions['P'][0], rel=1e-12)
        assert abs(px) == pytest.approx(1.0 * INCH_SI, rel=1e-3)
        assert py == pytest.approx(0.0, abs=1e-6)

    def test_construction_unwraps_for_oncurve(self):
        """Construction wrappers unwrap — OnCurve still consumes via Coincident emit."""
        sk = _sketch()
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 0.0 * inch, name='B')
        p = sk.point(2.0 * inch, 1.0 * inch, name='P')
        raw = sk.line(a, b, name='L')
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(b),
            sk.on_curve(p, sk.construction(raw)),
        )
        text = emit_aidl(sk)
        assert 'AddConstraint(Coincident(P, L))\n' in text
        assert 'construction' not in text
        assert 'OnCurve' not in text
        assert 'PointOn' not in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'sketch OnCurve' in w and 'AABB' in w for w in result.warnings)
        _px, py = result.positions['P']
        assert py == pytest.approx(0.0, abs=1e-5)

    def test_sketch_from_aidl_reconstructs_authored_oncurve(self):
        """Authored OnCurve becomes ``sk.on_curve``; aliases are not invented.

        Geometry ``fixed=True`` is the Wave 194 Fixed path, not
        OnCurve inventing Fixed. Expect ``fixed_point`` beside
        ``on_curve`` — do not assert kinds == {only on_curve}.
        """
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((2.0 * inch, 1.0 * inch))\n'
            'C = Circle(O, 1.0 * inch)\n'
            'AddConstraint(OnCurve(P, C))\n'
        )
        sketch, skipped = sketch_from_aidl(text)
        assert skipped == []
        kinds = {expr.kind for expr in sketch.constraints}
        assert kinds == {'on_curve', 'fixed_point'}
        assert not any('Coincident' in w for w in skipped)
        assert not any('Radius' in w for w in skipped)
        assert not any('Length' in w for w in skipped)
        assert not any('Diameter' in w for w in skipped)
        assert not any('Fixed' in w for w in skipped)
        assert not any('Distance' in w for w in skipped)
        assert not any('Equal' in w for w in skipped)
        assert not any('Angle' in w for w in skipped)
        assert not any('Tangent' in w for w in skipped)
        assert not any('Concentric' in w for w in skipped)

    def test_sketch_from_aidl_reconstructs_authored_pointon(self):
        """Authored PointOn becomes ``sk.on_curve``; OnCurve is not invented."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'L = Line(A, B)\n'
            'P = Point((2.0 * inch, 1.0 * inch))\n'
            'AddConstraint(PointOn(P, L))\n'
        )
        sketch, skipped = sketch_from_aidl(text)
        assert skipped == []
        kinds = {expr.kind for expr in sketch.constraints}
        assert kinds == {'on_curve', 'fixed_point'}
        assert not any('OnCurve' in w for w in skipped)
        assert not any('Coincident' in w for w in skipped)
        assert not any('Fixed' in w for w in skipped)

    def test_sketch_two_point_oncurve_is_refused(self):
        """Two points are not OnCurve — Coincident / Distance are not invented."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 2.0 * inch))\n'
            'AddConstraint(OnCurve(A, B))\n'
        )
        result = solve_aidl(text)
        assert any(
            'OnCurve' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Coincident' in w for w in result.warnings)
        assert not any('Distance' in w for w in result.warnings)
        assert not any('Fixed' in w for w in result.warnings)
        assert not any('Radius' in w for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_two_line_oncurve_is_refused(self):
        """Two lines are not OnCurve — Equal / Angle / Distance are not invented."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'D = Point((2.0 * inch, 2.0 * inch))\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(C, D)\n'
            'AddConstraint(OnCurve(L1, L2))\n'
        )
        result = solve_aidl(text)
        assert any(
            'OnCurve' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Equal' in w for w in result.warnings)
        assert not any('Angle' in w for w in result.warnings)
        assert not any('Distance' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        dx, dy = result.positions['D']
        assert dx == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert dy == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_two_circle_oncurve_is_refused(self):
        """Two circles are not OnCurve — Concentric / Tangent are not invented."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((4.0 * inch, 0.0 * inch))\n'
            'C1 = Circle(O, 1.0 * inch)\n'
            'C2 = Circle(P, 2.0 * inch)\n'
            'AddConstraint(OnCurve(C1, C2))\n'
        )
        result = solve_aidl(text)
        assert any(
            'OnCurve' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Concentric' in w for w in result.warnings)
        assert not any('Tangent' in w for w in result.warnings)
        assert not any('Coincident' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert py == pytest.approx(0.0, abs=1e-12)

    def test_sketch_line_circle_oncurve_is_refused(self):
        """Line–circle OnCurve is not Tangent — do not invent the residual."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((6.0 * inch, 0.0 * inch), fixed=True)\n'
            'L = Line(A, B)\n'
            'O = Point((3.0 * inch, 2.0 * inch))\n'
            'C = Circle(O, 1.0 * inch)\n'
            'AddConstraint(OnCurve(C, L))\n'
        )
        result = solve_aidl(text)
        assert any(
            'OnCurve' in w and 'mixed' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('Tangent' in w for w in result.warnings)
        assert not any('Radius' in w for w in result.warnings)
        assert not any('Concentric' in w for w in result.warnings)
        ox, oy = result.positions['O']
        assert ox == pytest.approx(3.0 * INCH_SI, rel=1e-9)
        assert oy == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_sketch_unary_oncurve_is_not_fixed(self):
        """A lone point is not an OnCurve residual — Fixed is not invented.

        B is Geometry-fixed. Coincident must move A to B. If
        OnCurve invented Fixed on A, A would stay at (1, 2).
        """
        text = (
            'Solid("sketch")\n'
            'A = Point((1.0 * inch, 2.0 * inch))\n'
            'B = Point((4.0 * inch, 2.0 * inch), fixed=True)\n'
            'AddConstraint(OnCurve(A))\n'
            'AddConstraint(Coincident(A, B))\n'
        )
        result = solve_aidl(text)
        assert any(
            'OnCurve' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Fixed' in w for w in result.warnings)
        assert not any('Coincident' in w and 'AABB' in w for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        ax, ay = result.positions['A']
        bx, by = result.positions['B']
        assert ax == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert ay == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert bx == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert ax != pytest.approx(1.0 * INCH_SI, abs=1e-3)

    def test_sketch_unary_oncurve_is_not_length(self):
        """A lone line is not an OnCurve residual — Length is not invented."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Horizontal(L))\n'
            'AddConstraint(OnCurve(L))\n'
        )
        result = solve_aidl(text)
        assert any(
            'OnCurve' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        assert not any('Radius' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(0.0, abs=1e-12)

    def test_sketch_unary_oncurve_is_not_diameter(self):
        """A lone circle is not an OnCurve residual — Diameter / Radius are not invented."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((1.0 * inch, 0.0 * inch))\n'
            'C = Circle(O, 1.0 * inch)\n'
            'AddConstraint(Coincident(P, C))\n'
            'AddConstraint(OnCurve(C))\n'
        )
        result = solve_aidl(text)
        assert any(
            'OnCurve' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Diameter' in w for w in result.warnings)
        assert not any('Radius' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        px, py = result.positions['P']
        assert math.hypot(px, py) == pytest.approx(1.0 * INCH_SI, rel=1e-3)

    def test_sketch_oncurve_span_is_not_length(self):
        """OnCurve(line, span) is not Length — do not invent the unary."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(OnCurve(L, 5.0 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'OnCurve' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        assert not any('Distance' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(0.0, abs=1e-12)

    def test_sketch_oncurve_third_arg_is_refused(self):
        """A third argument does not invent an OnCurve Distance / Radius."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((2.0 * inch, 0.0 * inch))\n'
            'C = Circle(O, 1.0 * inch)\n'
            'AddConstraint(OnCurve(P, C, 0.375 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'OnCurve' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Distance' in w for w in result.warnings)
        assert not any('Radius' in w for w in result.warnings)
        assert not any('Coincident' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert py == pytest.approx(0.0, abs=1e-12)

    def test_drawing_child_sketch_oncurve_consumes(self):
        solid = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'L = Line(A, B)\n'
            'P = Point((2.0 * inch, 1.0 * inch))\n'
            'AddConstraint(OnCurve(P, L))\n'
        )
        result = solve_aidl(_wrap_as_drawing(solid, ident='part'))
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'OnCurve' in w and 'emit-only' in w for w in result.warnings)
        _px, py = result.positions['P']
        assert py == pytest.approx(0.0, abs=1e-5)

    def test_assembly_oncurve_is_refused_no_mates(self):
        """Do not alias OnCurve to a mate or invent AABB faces."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(OnCurve(left, right))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert any(
            'OnCurve' in w and 'no AABB invent' in w for w in skipped)
        assert not any('emit-only' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert not any('Coincident' in w for w in skipped)
        assert asm.mates == []

    def test_assembly_pointon_is_refused_no_mates(self):
        """Do not alias PointOn to a mate or invent AABB faces."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(PointOn(left, right))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert any(
            'PointOn' in w and 'no AABB invent' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert not any('OnCurve' in w for w in skipped)
        assert asm.mates == []

class TestAidlHoleBoreDiameterHonesty:
    """Named Hole-child Diameter consume or honest refuse — no AABB invent.

    Wave 199: ``Part.hole`` bore → Hole-child ``Diameter``
    consume-or-honest-refuse. Not a redo of #1290 OnCurve,
    #1181 sketch Diameter, or #722 Hole Structure emit.
    Solid-child Hole flattens; authored ``Diameter(C, span)``
    consumes as the unary circle residual (value is the
    bore, 2r) when C is a circle. Line / point / two-entity
    / unary / valued Hole Diameter refuse — do not invent
    OnCurve, Radius, Coincident, Length, Fixed, Distance,
    Equal, Angle, Tangent, Concentric, or mates. Emit of
    ``Part.hole`` stays ``Hole`` + ``Diameter`` — those
    sibling forms are not invented. Drawing-root Hole
    still skips (not a Solid-child bore). Assembly Hole
    still skips (not a mate). No AABB invent.
    """

    def test_hole_child_circle_diameter_consumes(self):
        """Hole-child unary circle Diameter is the bore residual."""
        result = solve_aidl(_hole_child_diameter_off_target())
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'Hole' in w and 'skips' in w for w in result.warnings)
        assert not any(
            'Diameter' in w and 'emit-only' in w for w in result.warnings)
        assert not any(
            'sketch Diameter' in w and 'AABB' in w for w in result.warnings)
        assert not any('OnCurve' in w for w in result.warnings)
        assert not any('Radius' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        assert not any('Fixed' in w for w in result.warnings)
        assert not any('Distance' in w for w in result.warnings)
        assert not any('Equal' in w for w in result.warnings)
        assert not any('Angle' in w for w in result.warnings)
        assert not any('Tangent' in w for w in result.warnings)
        assert not any('Concentric' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(2.0 * INCH_SI, rel=1e-3)
        assert py == pytest.approx(0.0, abs=1e-6)
        assert px != pytest.approx(1.0 * INCH_SI, abs=1e-4)

    def test_sketch_from_aidl_reconstructs_hole_child_diameter(self):
        """Authored Hole-child Diameter becomes ``sk.radius``; aliases stay out.

        Geometry ``fixed=True`` is the Wave 194 Fixed path, not
        Hole Diameter inventing Fixed. Expect ``fixed_point``
        beside ``radius`` — do not assert kinds == {only
        radius}. Coincident is not authored here so OnCurve
        is not invented from Diameter.
        """
        text = (
            'Solid("plate")\n'
            'h = Hole("h")\n'
            'with h:\n'
            '    O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            '    C = Circle(O, 1.0 * inch)\n'
            '    AddConstraint(Diameter(C, 4.0 * inch))\n'
        )
        sketch, skipped = sketch_from_aidl(text)
        assert skipped == []
        kinds = {expr.kind for expr in sketch.constraints}
        assert kinds == {'radius', 'fixed_point'}
        assert not any('OnCurve' in w for w in skipped)
        assert not any('Radius' in w for w in skipped)
        assert not any('Length' in w for w in skipped)
        assert not any('Fixed' in w for w in skipped)
        assert not any('Distance' in w for w in skipped)
        assert not any('Equal' in w for w in skipped)
        assert not any('Angle' in w for w in skipped)
        assert not any('Tangent' in w for w in skipped)
        assert not any('Concentric' in w for w in skipped)
        assert not any('Hole' in w and 'skips' in w for w in skipped)

    def test_hole_child_two_point_diameter_is_refused(self):
        """Hole-child two-point Diameter is not Coincident / Distance."""
        text = (
            'Solid("plate")\n'
            'h = Hole("h")\n'
            'with h:\n'
            '    A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            '    B = Point((4.0 * inch, 2.0 * inch))\n'
            '    AddConstraint(Diameter(A, B))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Diameter' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Coincident' in w for w in result.warnings)
        assert not any('Distance' in w for w in result.warnings)
        assert not any('OnCurve' in w for w in result.warnings)
        bx, by = result.positions['B']
        assert bx == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert by == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_drawing_child_solid_hole_diameter_consumes(self):
        """Drawing-child Solid flattens Hole-child Diameter like siblings."""
        result = solve_aidl(
            _wrap_as_drawing(_hole_child_diameter_off_target(), ident='part'))
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'Hole' in w and 'skips' in w for w in result.warnings)
        assert not any(
            'Diameter' in w and 'emit-only' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(2.0 * INCH_SI, rel=1e-3)
        assert py == pytest.approx(0.0, abs=1e-6)

    def test_drawing_root_hole_still_skipped(self):
        """Drawing-root Hole is not a Solid-child bore — still skip, not fake."""
        result = solve_aidl(
            'Drawing("sheet")\n'
            'h = Hole("h")\n'
        )
        assert result.converged
        assert any(
            'Hole' in w and 'skips' in w for w in result.warnings)
        assert not any('Diameter' in w for w in result.warnings)
        assert not any('OnCurve' in w for w in result.warnings)

    def test_assembly_hole_child_is_skipped_not_a_mate(self):
        """Assembly-child Hole is not a mate — Diameter is not invented."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'h = Hole("h")\n'
            'with h:\n'
            '    O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            '    C = Circle(O, 1.0 * inch)\n'
            '    AddConstraint(Diameter(C, 4.0 * inch))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert any(
            'Hole' in w and 'skips' in w for w in skipped)
        assert not any('OnCurve' in w for w in skipped)
        assert not any('Radius' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert asm.mates == []

class TestAidlHoleCboreCskDiameterHonesty:
    """Named Hole-child cbore/csk Diameter consume or honest refuse.

    Wave 200: ``Part.hole`` counterbore / countersink → Hole-child
    ``Diameter`` consume-or-honest-refuse. Not a redo of #1297
    bore Diameter, #1181 sketch Diameter, or #722 Hole Structure.
    Solid-child Hole flattens; authored ``Diameter(C, span)``
    consumes as the unary circle residual (value is the cbore /
    csk, 2r) when C is a circle. Line / point / two-entity /
    unary / valued Hole Diameter refuse — do not invent bore
    Diameter, OnCurve, Radius, Coincident, Length, Fixed,
    Distance, Equal, Angle, Tangent, Concentric, or mates.
    Emit of ``Part.hole`` stays one ``Hole`` + ``Diameter`` per
    circle — a second Hole() ctor is not invented. Drawing-root
    Hole still skips. Assembly Hole still skips (not a mate).
    No AABB invent.
    """

    def test_hole_child_cbore_and_csk_diameter_consumes(self):
        """Hole-child unary circle Diameters are bore + pocket residuals."""
        result = solve_aidl(_hole_child_cbore_csk_diameter_off_target())
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'Hole' in w and 'skips' in w for w in result.warnings)
        assert not any(
            'Diameter' in w and 'emit-only' in w for w in result.warnings)
        assert not any(
            'sketch Diameter' in w and 'AABB' in w for w in result.warnings)
        assert not any('OnCurve' in w for w in result.warnings)
        assert not any('Radius' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        assert not any('Fixed' in w for w in result.warnings)
        assert not any('Distance' in w for w in result.warnings)
        assert not any('Equal' in w for w in result.warnings)
        assert not any('Angle' in w for w in result.warnings)
        assert not any('Tangent' in w for w in result.warnings)
        assert not any('Concentric' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(2.0 * INCH_SI, rel=1e-3)
        assert py == pytest.approx(0.0, abs=1e-6)
        qx, qy = result.positions['Q']
        assert qx == pytest.approx(3.5 * INCH_SI, rel=1e-3)
        assert qy == pytest.approx(0.0, abs=1e-6)
        assert qx != pytest.approx(2.0 * INCH_SI, abs=1e-4)

    def test_part_hole_counterbore_emit_diameter_still_consumes(self):
        """#722 Hole + bore/cbore Diameter consume; siblings are not invented."""
        text = emit_aidl(_plate_with_counterbore())
        assert 'CBore1 = Hole("CBore1")\n' in text
        assert 'AddConstraint(Diameter(CBore1_circ, 9.0 * mm))\n' in text
        assert (
            'AddConstraint(Diameter(CBore1_counterbore_circ, 14.0 * mm))\n'
            in text)
        assert text.count(' = Hole(') == 1
        assert 'OnCurve' not in text
        assert 'AddConstraint(Radius' not in text
        assert 'Concentric' not in text
        sketch, skipped = sketch_from_aidl(text)
        assert not any('Hole' in w and 'skips' in w for w in skipped)
        kinds = {expr.kind for expr in sketch.constraints}
        assert 'radius' in kinds
        assert 'on_curve' not in kinds
        assert 'concentric' not in kinds
        radii = [
            expr for expr in sketch.constraints if expr.kind == 'radius']
        assert len(radii) == 2
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'Hole' in w and 'skips' in w for w in result.warnings)
        assert not any(
            'Diameter' in w and 'emit-only' in w for w in result.warnings)
        assert not any('OnCurve' in w for w in result.warnings)
        assert not any('Radius' in w for w in result.warnings)

    def test_part_hole_countersink_emit_diameter_still_consumes(self):
        """#722 Hole + bore/csk Diameter consume; siblings are not invented."""
        text = emit_aidl(_plate_with_countersink())
        assert 'CSink1 = Hole("CSink1")\n' in text
        assert 'AddConstraint(Diameter(CSink1_circ, 9.0 * mm))\n' in text
        assert (
            'AddConstraint(Diameter(CSink1_countersink_circ, 16.0 * mm))\n'
            in text)
        assert text.count(' = Hole(') == 1
        sketch, skipped = sketch_from_aidl(text)
        assert skipped == [] or not any(
            'Hole' in w and 'skips' in w for w in skipped)
        kinds = {expr.kind for expr in sketch.constraints}
        assert 'radius' in kinds
        assert 'on_curve' not in kinds
        radii = [
            expr for expr in sketch.constraints if expr.kind == 'radius']
        assert len(radii) == 2
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'Diameter' in w and 'emit-only' in w for w in result.warnings)
        assert not any('OnCurve' in w for w in result.warnings)

    def test_sketch_from_aidl_reconstructs_cbore_diameter_without_aliases(self):
        """Authored pocket Diameter becomes ``sk.radius``; aliases stay out."""
        text = (
            'Solid("plate")\n'
            'h = Hole("h")\n'
            'with h:\n'
            '    O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            '    C = Circle(O, 1.0 * inch)\n'
            '    Pocket = Circle(O, 2.0 * inch)\n'
            '    AddConstraint(Diameter(C, 4.0 * inch))\n'
            '    AddConstraint(Diameter(Pocket, 7.0 * inch))\n'
        )
        sketch, skipped = sketch_from_aidl(text)
        assert skipped == []
        kinds = {expr.kind for expr in sketch.constraints}
        assert kinds == {'radius', 'fixed_point'}
        radii = [
            expr for expr in sketch.constraints if expr.kind == 'radius']
        assert len(radii) == 2
        assert not any('OnCurve' in w for w in skipped)
        assert not any('Radius' in w for w in skipped)
        assert not any('Concentric' in w for w in skipped)
        assert not any('Hole' in w and 'skips' in w for w in skipped)

    def test_drawing_child_solid_cbore_diameter_consumes(self):
        """Drawing-child Solid flattens Hole-child pocket Diameter."""
        result = solve_aidl(
            _wrap_as_drawing(
                _hole_child_cbore_csk_diameter_off_target(), ident='part'))
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'Hole' in w and 'skips' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(2.0 * INCH_SI, rel=1e-3)
        qx, qy = result.positions['Q']
        assert qx == pytest.approx(3.5 * INCH_SI, rel=1e-3)
        assert qy == pytest.approx(0.0, abs=1e-6)

    def test_drawing_root_hole_still_skipped(self):
        """Drawing-root Hole is not a Solid-child pocket — still skip."""
        result = solve_aidl(
            'Drawing("sheet")\n'
            'h = Hole("h")\n'
        )
        assert result.converged
        assert any(
            'Hole' in w and 'skips' in w for w in result.warnings)
        assert not any('Diameter' in w for w in result.warnings)
        assert not any('OnCurve' in w for w in result.warnings)

    def test_assembly_hole_child_is_skipped_not_a_mate(self):
        """Assembly-child Hole is not a mate — pocket Diameter is not invented."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'h = Hole("h")\n'
            'with h:\n'
            '    O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            '    Pocket = Circle(O, 2.0 * inch)\n'
            '    AddConstraint(Diameter(Pocket, 7.0 * inch))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert any(
            'Hole' in w and 'skips' in w for w in skipped)
        assert not any('OnCurve' in w for w in skipped)
        assert not any('Radius' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert asm.mates == []

class TestAidlHoleTappedDiameterHonesty:
    """Named Hole-child tapped Diameter consume or honest refuse.

    Wave 201 leftover after #1301 cbore/csk: ``Part.hole``
    tapped → Hole-child tap-drill ``Diameter``
    consume-or-honest-refuse. Not a redo of #1301 cbore/csk,
    #1297 bore, #1181 sketch Diameter, or #722 Hole
    Structure. Spotface is not stamped by ``Part.hole`` —
    inventing it would be dishonest. Solid-child Hole
    flattens; authored ``Diameter(C, span)`` consumes as the
    unary circle residual (value is the tap-drill, 2r) when
    C is a circle. Line / point / two-entity / unary /
    valued Hole Diameter refuse — do not invent bore
    Diameter, thread-major Diameter, cbore/csk Diameter,
    OnCurve, Radius, Coincident, Length, Fixed, Distance,
    Equal, Angle, Tangent, Concentric, or mates. Emit of
    ``Part.hole`` stays one ``Hole`` + tap-drill
    ``Diameter`` — a second Hole() ctor is not invented.
    Drawing-root Hole still skips. Assembly Hole still
    skips (not a mate). No AABB invent.
    """

    def test_hole_child_tapped_diameter_consumes(self):
        """Hole-child unary circle Diameter is the tap-drill residual."""
        result = solve_aidl(_hole_child_diameter_off_target())
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'Hole' in w and 'skips' in w for w in result.warnings)
        assert not any(
            'Diameter' in w and 'emit-only' in w for w in result.warnings)
        assert not any(
            'sketch Diameter' in w and 'AABB' in w for w in result.warnings)
        assert not any('OnCurve' in w for w in result.warnings)
        assert not any('Radius' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        assert not any('Fixed' in w for w in result.warnings)
        assert not any('Distance' in w for w in result.warnings)
        assert not any('Equal' in w for w in result.warnings)
        assert not any('Angle' in w for w in result.warnings)
        assert not any('Tangent' in w for w in result.warnings)
        assert not any('Concentric' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(2.0 * INCH_SI, rel=1e-3)
        assert py == pytest.approx(0.0, abs=1e-6)
        assert px != pytest.approx(1.0 * INCH_SI, abs=1e-4)

    def test_part_hole_tapped_emit_diameter_still_consumes(self):
        """#722 Hole + tap-drill Diameter consume; siblings stay out."""
        text = emit_aidl(_plate_with_tapped())
        assert 'Tap1 = Hole("Tap1")\n' in text
        assert 'AddConstraint(Diameter(Tap1_bore, 6.8 * mm))\n' in text  # re-pinned for ISO tap drill D-P
        assert text.count(' = Hole(') == 1
        assert text.count('AddConstraint(Diameter(') == 1
        assert '9.0 * mm' not in text
        assert '8.0 * mm' not in text
        assert 'OnCurve' not in text
        assert 'AddConstraint(Radius' not in text
        assert 'Concentric' not in text
        sketch, skipped = sketch_from_aidl(text)
        assert not any('Hole' in w and 'skips' in w for w in skipped)
        kinds = {expr.kind for expr in sketch.constraints}
        assert 'radius' in kinds
        assert 'on_curve' not in kinds
        assert 'concentric' not in kinds
        radii = [
            expr for expr in sketch.constraints if expr.kind == 'radius']
        assert len(radii) == 1
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'Hole' in w and 'skips' in w for w in result.warnings)
        assert not any(
            'Diameter' in w and 'emit-only' in w for w in result.warnings)
        assert not any('OnCurve' in w for w in result.warnings)
        assert not any('Radius' in w for w in result.warnings)

    def test_sketch_from_aidl_reconstructs_tapped_diameter_without_aliases(self):
        """Authored tap-drill Diameter becomes ``sk.radius``; aliases stay out."""
        text = (
            'Solid("plate")\n'
            'h = Hole("h")\n'
            'with h:\n'
            '    O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            '    C = Circle(O, 1.0 * inch)\n'
            '    AddConstraint(Diameter(C, 7.0625 * mm))\n'
        )
        sketch, skipped = sketch_from_aidl(text)
        assert skipped == []
        kinds = {expr.kind for expr in sketch.constraints}
        assert kinds == {'radius', 'fixed_point'}
        radii = [
            expr for expr in sketch.constraints if expr.kind == 'radius']
        assert len(radii) == 1
        assert not any('OnCurve' in w for w in skipped)
        assert not any('Radius' in w for w in skipped)
        assert not any('Concentric' in w for w in skipped)
        assert not any('Hole' in w and 'skips' in w for w in skipped)

    def test_drawing_child_solid_tapped_diameter_consumes(self):
        """Drawing-child Solid flattens Hole-child tap-drill Diameter."""
        result = solve_aidl(
            _wrap_as_drawing(
                _hole_child_diameter_off_target(), ident='part'))
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'Hole' in w and 'skips' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(2.0 * INCH_SI, rel=1e-3)
        assert py == pytest.approx(0.0, abs=1e-6)

    def test_drawing_root_hole_still_skipped(self):
        """Drawing-root Hole is not a Solid-child tap-drill — still skip."""
        result = solve_aidl(
            'Drawing("sheet")\n'
            'h = Hole("h")\n'
        )
        assert result.converged
        assert any(
            'Hole' in w and 'skips' in w for w in result.warnings)
        assert not any('Diameter' in w for w in result.warnings)
        assert not any('OnCurve' in w for w in result.warnings)

    def test_assembly_hole_child_is_skipped_not_a_mate(self):
        """Assembly-child Hole is not a mate — tap-drill is not invented."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'h = Hole("h")\n'
            'with h:\n'
            '    O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            '    Tap = Circle(O, 3.53125 * mm)\n'
            '    AddConstraint(Diameter(Tap, 7.0625 * mm))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert any(
            'Hole' in w and 'skips' in w for w in skipped)
        assert not any('OnCurve' in w for w in skipped)
        assert not any('Radius' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert asm.mates == []

class TestAidlDrawingRootHoleDiameterHonesty:
    """Named Drawing-root Hole Diameter consume or honest refuse.

    Wave 202 leftover after #1310 tapped: ``HOLE_KINDS``
    simple / tapped / cbore / csk Diameter seats are closed.
    Drawing-root Hole was the remaining skip. Authored
    ``Diameter(C, span)`` on a Drawing-root Hole consumes as
    the unary circle residual (value is 2r) when C is a
    circle. Line / point / two-entity / unary Diameter refuse
    — do not invent OnCurve, Radius, Coincident, Length,
    Fixed, Distance, Equal, Angle, Tangent, Concentric,
    bore / tapped / cbore / csk Diameter, or mates. An empty
    Drawing-root Hole still skips (no residual — not a fake
    bore). Assembly Hole still skips (not a mate). Emit of a
    Kenforma Drawing stays Solid-child Hole — a Drawing-root
    Hole() ctor is not invented. Not a redo of #1310 / #1301
    / #1297 / #1181. No AABB invent.
    """

    def test_drawing_root_hole_circle_diameter_consumes(self):
        """Drawing-root Hole unary circle Diameter is the residual."""
        result = solve_aidl(_drawing_root_hole_diameter_off_target())
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'Hole' in w and 'skips' in w for w in result.warnings)
        assert not any(
            'Diameter' in w and 'emit-only' in w for w in result.warnings)
        assert not any(
            'sketch Diameter' in w and 'AABB' in w for w in result.warnings)
        assert not any('OnCurve' in w for w in result.warnings)
        assert not any('Radius' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        assert not any('Fixed' in w for w in result.warnings)
        assert not any('Distance' in w for w in result.warnings)
        assert not any('Equal' in w for w in result.warnings)
        assert not any('Angle' in w for w in result.warnings)
        assert not any('Tangent' in w for w in result.warnings)
        assert not any('Concentric' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(2.0 * INCH_SI, rel=1e-3)
        assert py == pytest.approx(0.0, abs=1e-6)
        assert px != pytest.approx(1.0 * INCH_SI, abs=1e-4)

    def test_empty_drawing_root_hole_still_skips(self):
        """Empty Drawing-root Hole has no residual — still skip, not fake."""
        result = solve_aidl(
            'Drawing("sheet")\n'
            'h = Hole("h")\n'
        )
        assert result.converged
        assert any(
            'Hole' in w and 'skips' in w for w in result.warnings)
        assert not any('Diameter' in w for w in result.warnings)
        assert not any('OnCurve' in w for w in result.warnings)
        assert not any('Radius' in w for w in result.warnings)

    def test_assembly_hole_child_is_skipped_not_a_mate(self):
        """Assembly-child Hole is not a mate — Drawing-root is not invented."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'h = Hole("h")\n'
            'with h:\n'
            '    O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            '    C = Circle(O, 1.0 * inch)\n'
            '    AddConstraint(Diameter(C, 4.0 * inch))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert any(
            'Hole' in w and 'skips' in w for w in skipped)
        assert not any('OnCurve' in w for w in skipped)
        assert not any('Radius' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert asm.mates == []

    def test_part_hole_emit_stays_solid_child_not_drawing_root(self):
        """Kenforma Drawing emit does not invent a Drawing-root Hole()."""
        part = _plate_with_hole()
        drawing = Drawing(sheet=Sheet.B())
        drawing.metadata.title = 'sheet'
        drawing.part_refs.append(PartRef(
            path=Path(f'{part.name}.kenforma'), part=part))
        text = emit_aidl(drawing)
        assert 'plate = Solid("plate")\n' in text
        assert 'Hole1 = Hole("Hole1")\n' in text
        assert not text.startswith('Drawing("sheet")\nHole1 = Hole(')
        assert 'OnCurve' not in text
        assert 'AddConstraint(Radius' not in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any(
            'Hole' in w and 'skips' in w for w in result.warnings)

class TestAidlArcHonesty:
    """Named Arc consume or honest refuse — no AABB invent.

    Wave 203 leftover after #1321 Drawing-root Hole Diameter:
    ``HOLE_KINDS`` simple / tapped / cbore / csk Diameter
    seats are closed. Spotface is not a ``Part.hole`` kind
    and is not invented. Assembly Hole stays skipped (not
    a mate). Arc is the first unused leftover: authored
    ``Arc(center, start, end)`` (Jones et al.; deGravity/aidl)
    reconstructs as ``sk.arc`` when the three operands are
    points and the start / end radii match. ``OnCurve(P, A)``
    / ``PointOn`` then consume as ``sk.on_curve`` on that
    reconstructed Arc (supporting-circle residual). Line /
    circle / unary / two-arg / valued / extra-arg Arc
    refuse — do not invent Circle, Diameter, Radius,
    Length, OnCurve, Coincident, Hole Diameter, or mates.
    A mismatched start / end radius does not invent a
    Circle. Coincident start / end does not invent a full
    Circle. Kenforma ``SketchArc`` emit stays skipped —
    named start / end points are not invented. Not a redo
    of #1321 / #1310 / #1301 / #1297 / #1290 / #1284 /
    #1181. No AABB invent.
    """

    def test_arc_point_oncurve_consumes(self):
        """Reconstructed Arc + OnCurve moves P onto the supporting circle."""
        result = solve_aidl(_arc_oncurve_off_target())
        assert result.status.name == 'CONVERGED', result.summary()
        assert not any('Arc' in w and 'AABB' in w for w in result.warnings)
        assert not any('OnCurve' in w and 'AABB' in w for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        assert not any('Hole' in w for w in result.warnings)
        assert not any('Diameter' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        assert not any('Circle' in w and 'invent' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(1.0 * INCH_SI, rel=1e-3)
        assert py == pytest.approx(0.0, abs=1e-6)
        assert px != pytest.approx(2.0 * INCH_SI, abs=1e-4)

    def test_arc_pointon_consumes(self):
        """PointOn aliases OnCurve on a reconstructed Arc."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'S = Point((1.0 * inch, 0.0 * inch), fixed=True)\n'
            'E = Point((0.0 * inch, 1.0 * inch), fixed=True)\n'
            'A = Arc(O, S, E)\n'
            'P = Point((2.0 * inch, 0.0 * inch))\n'
            'L = Line(O, P)\n'
            'AddConstraint(Horizontal(L))\n'
            'AddConstraint(Radius(A, 1.0 * inch))\n'
            'AddConstraint(PointOn(P, A))\n'
        )
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()
        px, py = result.positions['P']
        assert px == pytest.approx(1.0 * INCH_SI, rel=1e-3)
        assert py == pytest.approx(0.0, abs=1e-6)

    def test_arc_circle_operand_is_refused(self):
        """Arc with a circle operand is not Diameter / Concentric / Tangent."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'S = Point((1.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((4.0 * inch, 0.0 * inch))\n'
            'C = Circle(O, 1.0 * inch)\n'
            'A = Arc(O, S, C)\n'
        )
        result = solve_aidl(text)
        assert any(
            'Arc' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Diameter' in w for w in result.warnings)
        assert not any('Concentric' in w for w in result.warnings)
        assert not any('Tangent' in w for w in result.warnings)
        assert not any('Hole' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert py == pytest.approx(0.0, abs=1e-12)

    def test_arc_unary_is_refused(self):
        """Unary Arc is not Fixed / Circle / Diameter."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((4.0 * inch, 2.0 * inch))\n'
            'A = Arc(O)\n'
        )
        result = solve_aidl(text)
        assert any(
            'Arc' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Fixed' in w for w in result.warnings)
        assert not any('Diameter' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert py == pytest.approx(2.0 * INCH_SI, rel=1e-9)

    def test_arc_two_arg_is_refused(self):
        """Two-arg Arc is not Circle / Diameter / Radius / OnCurve."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'S = Point((1.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((4.0 * inch, 0.0 * inch))\n'
            'A = Arc(O, S)\n'
        )
        result = solve_aidl(text)
        assert any(
            'Arc' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Diameter' in w for w in result.warnings)
        assert not any('Radius' in w for w in result.warnings)
        assert not any('OnCurve' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(4.0 * INCH_SI, rel=1e-9)

    def test_arc_valued_is_refused(self):
        """Valued Arc is not Circle / Diameter / Radius / Length."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'S = Point((1.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((4.0 * inch, 0.0 * inch))\n'
            'A = Arc(O, S, 1.0 * inch)\n'
        )
        result = solve_aidl(text)
        assert any(
            'Arc' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Diameter' in w for w in result.warnings)
        assert not any('Length' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(4.0 * INCH_SI, rel=1e-9)

    def test_arc_mismatched_radius_is_refused(self):
        """Mismatched start/end radius does not invent Circle / Diameter."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'S = Point((1.0 * inch, 0.0 * inch), fixed=True)\n'
            'E = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'P = Point((4.0 * inch, 0.0 * inch))\n'
            'A = Arc(O, S, E)\n'
        )
        result = solve_aidl(text)
        assert any(
            'Arc' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Hole' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(4.0 * INCH_SI, rel=1e-9)

    def test_arc_coincident_start_end_is_refused(self):
        """Coincident start/end does not invent a full Circle."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'S = Point((1.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((4.0 * inch, 0.0 * inch))\n'
            'A = Arc(O, S, S)\n'
        )
        result = solve_aidl(text)
        assert any(
            'Arc' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Circle' in w and 'invent' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(4.0 * INCH_SI, rel=1e-9)

    def test_assembly_arc_is_skipped_not_a_mate(self):
        """Assembly-child Arc is not a mate — Hole Diameter is not invented."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'S = Point((1.0 * inch, 0.0 * inch), fixed=True)\n'
            'E = Point((0.0 * inch, 1.0 * inch), fixed=True)\n'
            'A = Arc(O, S, E)\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert not any('unknown constructor' in w for w in skipped)
        assert not any('Hole' in w for w in skipped)
        assert asm.mates == []

    def test_empty_drawing_root_hole_still_skips_beside_arc(self):
        """#1321 empty Drawing-root Hole still skips; Arc is not a fake bore."""
        result = solve_aidl(
            'Drawing("sheet")\n'
            'h = Hole("h")\n'
        )
        assert result.converged
        assert any(
            'Hole' in w and 'skips' in w for w in result.warnings)
        refused = solve_aidl(_arc_line_refuse())
        assert any(
            'Arc' in w and 'no AABB invent' in w for w in refused.warnings)

    def test_part_hole_emit_stays_circle_not_arc(self):
        """Kenforma Part.hole emit does not invent Arc() or spotface."""
        text = emit_aidl(_plate_with_hole())
        assert 'Arc(' not in text
        assert 'spotface' not in text
        assert 'AddConstraint(Diameter(Hole1_circ, 9.0 * mm))\n' in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()
