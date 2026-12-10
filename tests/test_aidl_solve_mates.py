"""AIDL assembly-mate honesty.

Above, LeftOf, Taller, the At* / Abutting* / On* family, and the
centered and aligned mates either reconstruct the authored mate or
refuse. Invented names (TransverselyAligned, AlignedWith, and the
other non-library spellings) stay unknown constructors. Emit does not
invent those names from a bbox.

Split from ``tests/test_aidl_solve.py`` (SG3a-S3).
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
    _two_solids,
    _flush_above_from_mates,
    _stack_above_from_mates,
    _stack_left_of_from_mates,
    _stack_in_front_from_mates,
    _left_of_from_mates,
    _in_front_from_mates,
    _right_aligned_from_mates,
    _stack_right_aligned_from_mates,
    _left_aligned_from_mates,
    _stack_left_aligned_from_mates,
    _top_aligned_from_mates,
    _stack_top_aligned_from_mates,
    _bottom_aligned_from_mates,
    _stack_bottom_aligned_from_mates,
    _front_aligned_from_mates,
    _stack_front_aligned_from_mates,
    _back_aligned_from_mates,
    _stack_back_aligned_from_mates,
    _taller_from_mates,
    _centered_from_mates,
    _plate_with_hole,
    _wrap_as_drawing,
    _horizontally_symmetric_off_target,
    _vertically_symmetric_off_target,
    _orthogonal_off_target,
    _lengthdifference_off_target,
    _atright_sketch_refuse,
    _atleft_sketch_refuse,
    _attop_sketch_refuse,
    _atbottom_sketch_refuse,
    _atfront_sketch_refuse,
    _atback_sketch_refuse,
    _horizontally_aligned_sketch_refuse,
    _vertically_aligned_sketch_refuse,
    _longitudinally_aligned_sketch_refuse,
    _centered_horizontally_sketch_refuse,
    _centered_vertically_sketch_refuse,
    _aligned_horizontally_sketch_refuse,
    _aligned_vertically_sketch_refuse,
    _aligned_longitudinally_sketch_refuse,
    _centered_longitudinally_sketch_refuse,
    _centered_with_sketch_refuse,
)

class TestAidlAboveLeftOfMixedHonesty:
    """Named mixed / line-circle Above / LeftOf — honest refuse."""

    def test_point_circle_above_is_refused(self):
        """Circle bbox is not this hinge — do not invent a lowest Y."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'O = Point((0.0 * inch, 4.0 * inch), fixed=True)\n'
            'outer = Circle(O, 1.0 * inch)\n'
            'AddConstraint(Above(A, outer))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Above' in w and 'mixed' in w and 'no AABB invent' in w
            for w in result.warnings
        )
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)

    def test_honest_point_above_still_consumes_beside_a_mixed_refuse(self):
        """Point–point Above still moves; the line–circle stays refused."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((0.0 * inch, 4.0 * inch), fixed=True)\n'
            'C = Point((2.0 * inch, 0.0 * inch), fixed=True)\n'
            'D = Point((2.0 * inch, 1.0 * inch))\n'
            'O = Point((5.0 * inch, 4.0 * inch), fixed=True)\n'
            'L1 = Line(C, D)\n'
            'outer = Circle(O, 1.0 * inch)\n'
            'AddConstraint(Above(A, B))\n'
            'AddConstraint(Above(L1, outer))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Above' in w and 'mixed' in w and 'no AABB invent' in w
            for w in result.warnings
        )
        assert not any(
            'Above(A' in w or ('A, B' in w and 'AABB' in w)
            for w in result.warnings
        )
        _ax, ay = result.positions['A']
        _bx, by = result.positions['B']
        assert ay >= by - 1e-6
        assert ay != pytest.approx(0.0, abs=1e-4)
        _dx, dy = result.positions['D']
        assert dy == pytest.approx(INCH_SI, rel=1e-9)

    def test_authored_line_circle_above_still_emits(self):
        """Emit-only goldens stay honest — the author-written ctor is written."""
        sk = _sketch()
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(0.0 * inch, 1.0 * inch, name='B')
        o = sk.point(3.0 * inch, 4.0 * inch, name='O')
        l1 = sk.line(a, b, name='L1')
        outer = sk.circle(o, 2.0 * inch, name='outer')
        sk.constrain(sk.above(l1, outer))
        text = emit_aidl(sk)
        assert 'AddConstraint(Above(L1, outer))\n' in text
        result = solve_aidl(text)
        assert any(
            'Above' in w and 'mixed' in w and 'no AABB invent' in w
            for w in result.warnings
        )

class TestAidlBehindHonesty:
    """Named Behind consume or honest refuse — no AABB invent."""

    def test_assembly_from_aidl_reconstructs_behind_as_inverse_infront(self):
        """Behind(back, front) mates back +Y to front −Y — inverse InFront."""
        text = (
            'Assembly("stack")\n'
            'back = Solid("back")\n'
            'front = Solid("front")\n'
            'AddConstraint(Behind(back, front))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        mate = asm.mates[0]
        assert mate.kind.name == 'COINCIDENT'
        assert mate.entity_a.name == '+Y'
        assert mate.entity_a.instance.name == 'back'
        assert mate.entity_b.name == '-Y'
        assert mate.entity_b.instance.name == 'front'

    def test_behind_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'back = Solid("back")\n'
            'front = Solid("front")\n'
            'AddConstraint(Behind(back, front))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert result.translations['back'][1] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['front'][1] == pytest.approx(0.0, abs=1e-9)

    def test_behind_moves_the_free_instance(self):
        """Authored Behind is inverse InFront — same +Y/−Y flush."""
        from kenforma.assembly.solver import solve_assembly

        src = _in_front_from_mates()
        front = src.instances[1]
        front.translate(0.0 * inch, 3.0 * inch, 0.0 * inch)
        text = (
            'Assembly("stack")\n'
            'back = Solid("back")\n'
            'front = Solid("front")\n'
            'AddConstraint(Behind(back, front))\n'
        )
        asm, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        assert not any('emit-only' in w for w in skipped)
        assert asm.instances[1].transform[1, 3] == pytest.approx(3.0 * INCH_SI)
        mate = solve_assembly(asm)
        assert mate.converged
        assert asm.instances[1].transform[1, 3] == pytest.approx(0.0, abs=1e-6)
        assert asm.instances[0].transform[1, 3] == pytest.approx(0.0, abs=1e-6)
        assert front.transform[1, 3] == pytest.approx(3.0 * INCH_SI)

    def test_distance_behind_consumes_authored_gap(self):
        """Third-arg Behind is authored OFFSET — never invented."""
        from kenforma.assembly.solver import solve_assembly

        src = _stack_in_front_from_mates()
        front = src.instances[1]
        front.translate(0.0 * inch, 3.0 * inch, 0.0 * inch)
        text = (
            'Assembly("stack")\n'
            'back = Solid("back")\n'
            'front = Solid("front")\n'
            'AddConstraint(Behind(back, front, 0.25 * inch))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        mate = asm.mates[0]
        assert mate.kind.name == 'OFFSET'
        assert mate.offset_si == pytest.approx(0.25 * INCH_SI)
        assert mate.entity_a.name == '+Y'
        assert mate.entity_a.instance.name == 'back'
        assert mate.entity_b.name == '-Y'
        assert mate.entity_b.instance.name == 'front'
        placed, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        mate = solve_assembly(placed)
        assert mate.converged
        assert placed.instances[1].transform[1, 3] == pytest.approx(
            0.25 * INCH_SI, abs=1e-6)
        assert placed.instances[0].transform[1, 3] == pytest.approx(
            0.0, abs=1e-6)
        assert front.transform[1, 3] == pytest.approx(3.0 * INCH_SI)

    def test_drawing_child_behind_consumes(self):
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'back = Solid("back")\n'
            'front = Solid("front")\n'
            'AddConstraint(Behind(back, front))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'Behind' in w and 'emit-only' in w for w in result.warnings)
        assert result.translations['front'][1] == pytest.approx(0.0, abs=1e-6)

class TestAidlBelowHonesty:
    """Named Below consume or honest refuse — no AABB invent."""

    def test_assembly_from_aidl_reconstructs_below_as_inverse_above(self):
        """Below(bracket, plate) mates bracket +Z to plate −Z — inverse Above."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Below(bracket, plate))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        mate = asm.mates[0]
        assert mate.kind.name == 'COINCIDENT'
        assert mate.entity_a.name == '+Z'
        assert mate.entity_a.instance.name == 'bracket'
        assert mate.entity_b.name == '-Z'
        assert mate.entity_b.instance.name == 'plate'

    def test_below_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Below(bracket, plate))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert result.translations['bracket'][2] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['plate'][2] == pytest.approx(0.0, abs=1e-9)

    def test_below_moves_the_free_instance(self):
        """Authored Below is inverse Above — same +Z/−Z flush."""
        from kenforma.assembly.solver import solve_assembly

        src = _flush_above_from_mates()
        plate = src.instances[1]
        plate.translate(0.0 * inch, 0.0 * inch, 5.0 * inch)
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Below(bracket, plate))\n'
        )
        asm, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        assert not any('emit-only' in w for w in skipped)
        assert asm.instances[1].transform[2, 3] == pytest.approx(5.0 * INCH_SI)
        mate = solve_assembly(asm)
        assert mate.converged
        assert asm.instances[1].transform[2, 3] == pytest.approx(0.0, abs=1e-6)
        assert asm.instances[0].transform[2, 3] == pytest.approx(0.0, abs=1e-6)
        assert plate.transform[2, 3] == pytest.approx(5.0 * INCH_SI)

    def test_distance_below_consumes_authored_gap(self):
        """Third-arg Below is authored OFFSET — never invented."""
        from kenforma.assembly.solver import solve_assembly

        src = _stack_above_from_mates()
        plate = src.instances[1]
        plate.translate(0.0 * inch, 0.0 * inch, 5.0 * inch)
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Below(bracket, plate, 0.375 * inch))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        mate = asm.mates[0]
        assert mate.kind.name == 'OFFSET'
        assert mate.offset_si == pytest.approx(0.375 * INCH_SI)
        assert mate.entity_a.name == '+Z'
        assert mate.entity_a.instance.name == 'bracket'
        assert mate.entity_b.name == '-Z'
        assert mate.entity_b.instance.name == 'plate'
        placed, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        mate = solve_assembly(placed)
        assert mate.converged
        assert placed.instances[1].transform[2, 3] == pytest.approx(
            0.375 * INCH_SI, abs=1e-6)
        assert placed.instances[0].transform[2, 3] == pytest.approx(
            0.0, abs=1e-6)
        assert plate.transform[2, 3] == pytest.approx(5.0 * INCH_SI)

    def test_drawing_child_below_consumes(self):
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Below(bracket, plate))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'Below' in w and 'emit-only' in w for w in result.warnings)
        assert result.translations['plate'][2] == pytest.approx(0.0, abs=1e-6)

class TestAidlRightOfHonesty:
    """Named RightOf consume or honest refuse — no AABB invent."""

    def test_assembly_from_aidl_reconstructs_rightof_as_inverse_leftof(self):
        """RightOf(right, left) mates left +X to right −X — inverse LeftOf."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(RightOf(right, left))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        mate = asm.mates[0]
        assert mate.kind.name == 'COINCIDENT'
        assert mate.entity_a.name == '+X'
        assert mate.entity_a.instance.name == 'left'
        assert mate.entity_b.name == '-X'
        assert mate.entity_b.instance.name == 'right'

    def test_rightof_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(RightOf(right, left))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert result.translations['left'][0] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['right'][0] == pytest.approx(0.0, abs=1e-9)

    def test_rightof_moves_the_free_instance(self):
        """Authored RightOf is inverse LeftOf — same +X/−X flush."""
        from kenforma.assembly.solver import solve_assembly

        src = _left_of_from_mates()
        right = src.instances[1]
        right.translate(4.0 * inch, 0.0 * inch, 0.0 * inch)
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(RightOf(right, left))\n'
        )
        asm, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        assert not any('emit-only' in w for w in skipped)
        assert asm.instances[1].transform[0, 3] == pytest.approx(4.0 * INCH_SI)
        mate = solve_assembly(asm)
        assert mate.converged
        assert asm.instances[1].transform[0, 3] == pytest.approx(0.0, abs=1e-6)
        assert asm.instances[0].transform[0, 3] == pytest.approx(0.0, abs=1e-6)
        assert right.transform[0, 3] == pytest.approx(4.0 * INCH_SI)

    def test_distance_rightof_consumes_authored_gap(self):
        """Third-arg RightOf is authored OFFSET — never invented."""
        from kenforma.assembly.solver import solve_assembly

        src = _stack_left_of_from_mates()
        right = src.instances[1]
        right.translate(4.0 * inch, 0.0 * inch, 0.0 * inch)
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(RightOf(right, left, 0.25 * inch))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        mate = asm.mates[0]
        assert mate.kind.name == 'OFFSET'
        assert mate.offset_si == pytest.approx(0.25 * INCH_SI)
        assert mate.entity_a.name == '+X'
        assert mate.entity_a.instance.name == 'left'
        assert mate.entity_b.name == '-X'
        assert mate.entity_b.instance.name == 'right'
        placed, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        mate = solve_assembly(placed)
        assert mate.converged
        assert placed.instances[1].transform[0, 3] == pytest.approx(
            0.25 * INCH_SI, abs=1e-6)
        assert placed.instances[0].transform[0, 3] == pytest.approx(
            0.0, abs=1e-6)
        assert right.transform[0, 3] == pytest.approx(4.0 * INCH_SI)

    def test_drawing_child_rightof_consumes(self):
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(RightOf(right, left))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'RightOf' in w and 'emit-only' in w for w in result.warnings)
        assert result.translations['right'][0] == pytest.approx(0.0, abs=1e-6)

class TestAidlTallerHonesty:
    """Named Taller consume or honest refuse — no AABB invent.

    Taller is AIDL's vertical size (deGravity/aidl; same-sign
    ``-Z``/``+Z``). Size-family primary after Contains (#1115)
    closed the nest-inverse sibling. Assembly / Drawing
    consume the shared minus-face coincident (#794) with
    optional authored plus-face size-delta (#824). Sketch
    Taller consumes the Y-span / circle-radius residual
    (#770) when kinds match and refuses mixed / point — a
    bbox height is not invented. Emit of Shorter / Wider /
    Narrower / Deeper / Shallower stays those names —
    Taller is not invented from another axis, AABB, or pose.
    """

    def test_assembly_from_aidl_reconstructs_taller_as_minus_z_datum(self):
        """Taller(plate, bracket) shares −Z the way Wider shares −X."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Taller(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        mate = asm.mates[0]
        assert mate.kind.name == 'COINCIDENT'
        assert mate.entity_a.name == '-Z'
        assert mate.entity_b.name == '-Z'
        assert mate.entity_a.instance.name == 'plate'
        assert mate.entity_b.instance.name == 'bracket'
        assert mate.offset_si == pytest.approx(0.0)

    def test_taller_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Taller(plate, bracket))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'Taller' in w and 'emit-only' in w for w in result.warnings)
        assert result.translations['bracket'][2] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['plate'][2] == pytest.approx(0.0, abs=1e-9)

    def test_taller_moves_z_only(self):
        """Shared −Z datum; X and Y are not invented axes."""
        from kenforma.assembly.solver import solve_assembly

        src = _two_solids()[0]
        plate = src.instances[1]
        plate.translate(2.0 * inch, 3.0 * inch, 1.0 * inch)
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Taller(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        assert not any('emit-only' in w for w in skipped)
        assert {m.entity_a.name for m in asm.mates} == {'-Z'}
        assert {m.entity_b.name for m in asm.mates} == {'-Z'}
        assert solve_assembly(asm).converged
        assert asm.instances[1].transform[2, 3] == pytest.approx(0.0, abs=1e-3)
        assert asm.instances[1].transform[2, 3] != pytest.approx(
            1.0 * INCH_SI, abs=1e-4)
        # One-axis Z solve; X and Y stay the authored pose.
        assert asm.instances[1].transform[0, 3] == pytest.approx(
            2.0 * INCH_SI, abs=1e-5)
        assert asm.instances[1].transform[1, 3] == pytest.approx(
            3.0 * INCH_SI, abs=1e-5)
        assert plate.transform[0, 3] == pytest.approx(2.0 * INCH_SI)
        assert plate.transform[1, 3] == pytest.approx(3.0 * INCH_SI)
        assert plate.transform[2, 3] == pytest.approx(1.0 * INCH_SI)

    def test_drawing_child_taller_consumes(self):
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Taller(plate, bracket))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'Taller' in w and 'emit-only' in w for w in result.warnings)
        assert result.translations['plate'][2] == pytest.approx(0.0, abs=1e-6)

    def test_sketch_mixed_taller_is_refused(self):
        """Line Y-span vs circle radius is not one size residual."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((0.0 * inch, 1.0 * inch))\n'
            'O = Point((3.0 * inch, 0.0 * inch), fixed=True)\n'
            'L1 = Line(A, B)\n'
            'outer = Circle(O, 2.0 * inch)\n'
            'AddConstraint(Vertical(L1))\n'
            'AddConstraint(Taller(L1, outer))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Taller' in w and 'mixed' in w and 'no AABB invent' in w
            for w in result.warnings)
        _bx, by = result.positions['B']
        assert by == pytest.approx(INCH_SI, rel=1e-9)

    def test_sketch_shorter_and_mixed_taller_refuses_are_not_one_skip(self):
        """Sketch Shorter refuse and mixed Taller refuse are not one skip."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((0.0 * inch, 1.0 * inch))\n'
            'O = Point((3.0 * inch, 0.0 * inch), fixed=True)\n'
            'L1 = Line(A, B)\n'
            'outer = Circle(O, 2.0 * inch)\n'
            'Q = Point((4.0 * inch, 0.5 * inch))\n'
            'R = Point((4.0 * inch, 2.0 * inch), fixed=True)\n'
            'AddConstraint(Vertical(L1))\n'
            'AddConstraint(Taller(L1, outer))\n'
            'AddConstraint(Shorter(Q, R))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Taller' in w and 'mixed' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert any(
            'sketch Shorter is not a residual' in w
            and 'no AABB invent' in w
            for w in result.warnings)
        assert not any(
            'sketch Shorter is not a residual' in w
            and 'mixed' in w
            for w in result.warnings)
        _bx, by = result.positions['B']
        assert by == pytest.approx(INCH_SI, rel=1e-9)
        qx, qy = result.positions['Q']
        assert qx == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert qy == pytest.approx(0.5 * INCH_SI, rel=1e-9)

    def test_drawing_child_sketch_taller_consumes(self):
        solid = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((0.0 * inch, 1.0 * inch))\n'
            'C = Point((2.0 * inch, 0.0 * inch), fixed=True)\n'
            'D = Point((2.0 * inch, 4.0 * inch), fixed=True)\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(C, D)\n'
            'AddConstraint(Vertical(L1))\n'
            'AddConstraint(Vertical(L2))\n'
            'AddConstraint(Taller(L1, L2))\n'
        )
        result = solve_aidl(_wrap_as_drawing(solid, ident='part'))
        assert result.converged, result.summary()
        assert not any(
            'Taller' in w and 'emit-only' in w for w in result.warnings)
        _ax, ay = result.positions['A']
        _bx, by = result.positions['B']
        assert abs(by - ay) >= 4.0 * INCH_SI - 1e-6

class TestAidlAboveHonesty:
    """Named Above consume or honest refuse — no AABB invent.

    Above is AIDL's vertical placement (deGravity/aidl; opposing
    ``+Z``/``-Z``). First unused dedicated placement honesty
    after Taller (#1121) closed the size-family sibling. Assembly
    / Drawing consume opposing ``+Z``/``-Z`` (#759) with optional
    authored ``mate_distance`` (#803). Sketch Above consumes the
    Y-up point–point hinge (#763) when kinds match and refuses
    mixed / line-circle — a bbox is not invented. Emit of Below
    / Taller / InFront / Wider stays those names — Above is not
    invented from another axis, AABB, or pose. Not a redo of
    early #722 / #759 / #763.
    """

    def test_assembly_from_aidl_reconstructs_above_as_plus_minus_z(self):
        """Above(plate, bracket) mates bracket +Z to plate −Z."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Above(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        mate = asm.mates[0]
        assert mate.kind.name == 'COINCIDENT'
        assert mate.entity_a.name == '+Z'
        assert mate.entity_b.name == '-Z'
        assert mate.entity_a.instance.name == 'bracket'
        assert mate.entity_b.instance.name == 'plate'
        assert mate.offset_si == pytest.approx(0.0)

    def test_above_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Above(plate, bracket))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'Above' in w and 'emit-only' in w for w in result.warnings)
        assert result.translations['bracket'][2] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['plate'][2] == pytest.approx(0.0, abs=1e-9)

    def test_above_moves_z_only(self):
        """Opposing +Z/−Z placement; X and Y are not invented axes."""
        from kenforma.assembly.solver import solve_assembly

        src = _two_solids()[0]
        plate = src.instances[1]
        plate.translate(2.0 * inch, 3.0 * inch, 5.0 * inch)
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Above(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        assert not any('emit-only' in w for w in skipped)
        assert {m.entity_a.name for m in asm.mates} == {'+Z'}
        assert {m.entity_b.name for m in asm.mates} == {'-Z'}
        assert solve_assembly(asm).converged
        assert asm.instances[1].transform[2, 3] == pytest.approx(0.0, abs=1e-3)
        assert asm.instances[1].transform[2, 3] != pytest.approx(
            5.0 * INCH_SI, abs=1e-4)
        # One-axis Z solve; X and Y stay the authored pose.
        assert asm.instances[1].transform[0, 3] == pytest.approx(
            2.0 * INCH_SI, abs=1e-5)
        assert asm.instances[1].transform[1, 3] == pytest.approx(
            3.0 * INCH_SI, abs=1e-5)
        assert plate.transform[0, 3] == pytest.approx(2.0 * INCH_SI)
        assert plate.transform[1, 3] == pytest.approx(3.0 * INCH_SI)
        assert plate.transform[2, 3] == pytest.approx(5.0 * INCH_SI)

    def test_drawing_child_above_consumes(self):
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Above(plate, bracket))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'Above' in w and 'emit-only' in w for w in result.warnings)
        assert result.translations['plate'][2] == pytest.approx(0.0, abs=1e-6)

    def test_drawing_child_sketch_above_consumes(self):
        solid = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((0.0 * inch, 4.0 * inch), fixed=True)\n'
            'AddConstraint(Above(A, B))\n'
        )
        result = solve_aidl(_wrap_as_drawing(solid, ident='part'))
        assert result.converged, result.summary()
        assert not any(
            'Above' in w and 'emit-only' in w for w in result.warnings)
        _ax, ay = result.positions['A']
        _bx, by = result.positions['B']
        assert ay >= by - 1e-6
        assert ay != pytest.approx(0.0, abs=1e-4)

class TestAidlLeftOfHonesty:
    """Named LeftOf consume or honest refuse — no AABB invent.

    LeftOf is AIDL's horizontal placement (deGravity/aidl; opposing
    ``+X``/``-X``). First unused dedicated placement honesty
    after Above (#1127) closed the vertical-placement sibling.
    Assembly / Drawing consume opposing ``+X``/``-X`` (#759) with
    optional authored ``mate_distance`` (#803). Sketch LeftOf
    consumes the X-left point–point hinge (#763) when kinds match
    and refuses mixed / line-circle — a bbox is not invented.
    Emit of RightOf / Wider / Above / InFront stays those names
    — LeftOf is not invented from another axis, AABB, or pose.
    Not a redo of early #722 / #759 / #763 / #1127.
    """

    def test_assembly_from_aidl_reconstructs_leftof_as_plus_minus_x(self):
        """LeftOf(left, right) mates left +X to right −X."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(LeftOf(left, right))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        mate = asm.mates[0]
        assert mate.kind.name == 'COINCIDENT'
        assert mate.entity_a.name == '+X'
        assert mate.entity_b.name == '-X'
        assert mate.entity_a.instance.name == 'left'
        assert mate.entity_b.instance.name == 'right'
        assert mate.offset_si == pytest.approx(0.0)

    def test_leftof_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(LeftOf(left, right))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'LeftOf' in w and 'emit-only' in w for w in result.warnings)
        assert result.translations['left'][0] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['right'][0] == pytest.approx(0.0, abs=1e-9)

    def test_leftof_moves_x_only(self):
        """Opposing +X/−X placement; Y and Z are not invented axes."""
        from kenforma.assembly.solver import solve_assembly

        src = _two_solids(left='left', right='right')[0]
        right = src.instances[1]
        right.translate(4.0 * inch, 2.0 * inch, 3.0 * inch)
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(LeftOf(left, right))\n'
        )
        asm, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        assert not any('emit-only' in w for w in skipped)
        assert {m.entity_a.name for m in asm.mates} == {'+X'}
        assert {m.entity_b.name for m in asm.mates} == {'-X'}
        assert solve_assembly(asm).converged
        assert asm.instances[1].transform[0, 3] == pytest.approx(0.0, abs=1e-3)
        assert asm.instances[1].transform[0, 3] != pytest.approx(
            4.0 * INCH_SI, abs=1e-4)
        # One-axis X solve; Y and Z stay the authored pose.
        assert asm.instances[1].transform[1, 3] == pytest.approx(
            2.0 * INCH_SI, abs=1e-5)
        assert asm.instances[1].transform[2, 3] == pytest.approx(
            3.0 * INCH_SI, abs=1e-5)
        assert right.transform[0, 3] == pytest.approx(4.0 * INCH_SI)
        assert right.transform[1, 3] == pytest.approx(2.0 * INCH_SI)
        assert right.transform[2, 3] == pytest.approx(3.0 * INCH_SI)

    def test_drawing_child_leftof_consumes(self):
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(LeftOf(left, right))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'LeftOf' in w and 'emit-only' in w for w in result.warnings)
        assert result.translations['right'][0] == pytest.approx(0.0, abs=1e-6)

    def test_drawing_child_sketch_leftof_consumes(self):
        solid = (
            'Solid("sketch")\n'
            'A = Point((4.0 * inch, 0.0 * inch))\n'
            'B = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'AddConstraint(LeftOf(A, B))\n'
        )
        result = solve_aidl(_wrap_as_drawing(solid, ident='part'))
        assert result.converged, result.summary()
        assert not any(
            'LeftOf' in w and 'emit-only' in w for w in result.warnings)
        ax, _ay = result.positions['A']
        bx, _by = result.positions['B']
        assert ax <= bx + 1e-6
        assert ax != pytest.approx(4.0 * INCH_SI, abs=1e-4)

class TestAidlAtRightHonesty:
    """Named AtRight consume or honest refuse — no AABB invent.

    Wave 215 leftover after #1408 LengthDifference: walking unused
    deGravity/aidl constructors after the HS / VS / Orthogonal /
    LengthDifference walk closed, AtRight is the next unused
    first-class leftover (AIDL Aligned+ horizontal alias of
    RightAligned; same-side ``+X``/``+X``). Authored
    ``AtRight(left, right)`` consumes as that same-side
    placement when both operands are Assembly / Drawing
    Solids. Sketch / mixed / unary / valued-without-length
    AtRight refuse — do not invent RightAligned, LeftOf,
    RightOf, Wider, HorizontallyCentered, LengthDifference,
    Orthogonal, Symmetric, or Hole Diameter. A two-point
    pair does not invent an XY hinge. Kenforma emit stays
    LeftOf / Wider — ``AtRight`` is not invented. Same-side
    ``+X``/``+X`` mates stay unemitted. Spotface is not a
    ``Part.hole`` kind. Assembly Hole stays skipped (not a
    mate). Decision 9 superseded — booleans already shipped;
    do not rework Union / Difference / Intersection.
    DualBrep / CADFS parked. Not a redo of #1408 / #1401 /
    #1391 / #1051 RightAligned. No AABB invent.
    """

    def test_assembly_from_aidl_reconstructs_at_right_as_aligned_plus(self):
        """AtRight(left, right) mates left +X to right +X."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(AtRight(left, right))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        mate = asm.mates[0]
        assert mate.kind.name == 'COINCIDENT'
        assert mate.entity_a.name == '+X'
        assert mate.entity_a.instance.name == 'left'
        assert mate.entity_b.name == '+X'
        assert mate.entity_b.instance.name == 'right'

    def test_at_right_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(AtRight(left, right))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert result.translations['left'][0] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['right'][0] == pytest.approx(0.0, abs=1e-9)

    def test_at_right_moves_the_free_instance(self):
        """Authored AtRight is Aligned+ horizontal — same +X/+X flush."""
        from kenforma.assembly.solver import solve_assembly

        src = _right_aligned_from_mates()
        right = src.instances[1]
        right.translate(3.0 * inch, 0.0 * inch, 0.0 * inch)
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(AtRight(left, right))\n'
        )
        asm, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        assert not any('emit-only' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert asm.instances[1].transform[0, 3] == pytest.approx(3.0 * INCH_SI)
        mate = solve_assembly(asm)
        assert mate.converged
        assert asm.instances[1].transform[0, 3] == pytest.approx(0.0, abs=1e-6)
        assert asm.instances[0].transform[0, 3] == pytest.approx(0.0, abs=1e-6)
        assert right.transform[0, 3] == pytest.approx(3.0 * INCH_SI)

    def test_distance_at_right_consumes_authored_gap(self):
        """Third-arg AtRight is authored OFFSET — never invented."""
        from kenforma.assembly.solver import solve_assembly

        src = _stack_right_aligned_from_mates()
        right = src.instances[1]
        right.translate(3.0 * inch, 0.0 * inch, 0.0 * inch)
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(AtRight(left, right, 0.25 * inch))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        mate = asm.mates[0]
        assert mate.kind.name == 'OFFSET'
        assert mate.offset_si == pytest.approx(0.25 * INCH_SI)
        assert mate.entity_a.name == '+X'
        assert mate.entity_a.instance.name == 'left'
        assert mate.entity_b.name == '+X'
        assert mate.entity_b.instance.name == 'right'
        placed, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        mate = solve_assembly(placed)
        assert mate.converged
        assert placed.instances[1].transform[0, 3] == pytest.approx(
            0.25 * INCH_SI, abs=1e-6)
        assert placed.instances[0].transform[0, 3] == pytest.approx(
            0.0, abs=1e-6)
        assert right.transform[0, 3] == pytest.approx(3.0 * INCH_SI)

    def test_drawing_child_at_right_consumes(self):
        """Drawing-child Assembly AtRight flatten stays beside the leftover."""
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(AtRight(left, right))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'AtRight' in w and 'emit-only' in w for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        assert result.translations['right'][0] == pytest.approx(0.0, abs=1e-6)

    def test_empty_drawing_root_hole_still_skips_beside_at_right(self):
        """#1321 empty Drawing-root Hole still skips; AtRight is not a fake bore."""
        result = solve_aidl(
            'Drawing("sheet")\n'
            'h = Hole("h")\n'
        )
        assert result.converged
        assert any(
            'Hole' in w and 'skips' in w for w in result.warnings)
        refused = solve_aidl(_atright_sketch_refuse())
        assert any(
            'AtRight' in w and 'no AABB invent' in w
            for w in refused.warnings)

    def test_part_hole_emit_stays_circle_not_at_right(self):
        """Kenforma Part.hole emit does not invent AtRight or spotface."""
        text = emit_aidl(_plate_with_hole())
        assert 'AtRight' not in text
        assert 'RightAligned' not in text
        assert 'LengthDifference' not in text
        assert 'Orthogonal' not in text
        assert 'spotface' not in text
        assert 'AddConstraint(Diameter(Hole1_circ, 9.0 * mm))\n' in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()

class TestAidlAtLeftHonesty:
    """Named AtLeft consume or honest refuse — no AABB invent.

    Wave 216 leftover after #1416 AtRight: walking unused
    deGravity/aidl constructors after the HS / VS / Orthogonal /
    LengthDifference / AtRight walk closed, AtLeft is the next
    unused first-class leftover (AIDL Aligned- horizontal
    alias of LeftAligned; same-side ``-X``/``-X``). Authored
    ``AtLeft(left, right)`` consumes as that same-side
    placement when both operands are Assembly / Drawing
    Solids. Sketch / mixed / unary / valued-without-length
    AtLeft refuse — do not invent LeftAligned, LeftOf,
    RightOf, AtRight, Wider, HorizontallyCentered,
    LengthDifference, Orthogonal, Symmetric, or Hole
    Diameter. A two-point pair does not invent an XY hinge.
    Kenforma emit stays LeftOf / Wider — ``AtLeft`` is
    not invented. Same-side ``-X``/``-X`` mates stay
    unemitted. Spotface is not a ``Part.hole`` kind.
    Assembly Hole stays skipped (not a mate). Decision 9
    superseded — booleans already shipped; do not rework
    Union / Difference / Intersection. DualBrep / CADFS
    parked. Not a redo of #1416 / #1408 / #1401 / #1391 /
    #1051 LeftAligned. No AABB invent.
    """

    def test_assembly_from_aidl_reconstructs_at_left_as_aligned_minus(self):
        """AtLeft(left, right) mates left -X to right -X."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(AtLeft(left, right))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        mate = asm.mates[0]
        assert mate.kind.name == 'COINCIDENT'
        assert mate.entity_a.name == '-X'
        assert mate.entity_a.instance.name == 'left'
        assert mate.entity_b.name == '-X'
        assert mate.entity_b.instance.name == 'right'

    def test_at_left_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(AtLeft(left, right))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert result.translations['left'][0] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['right'][0] == pytest.approx(0.0, abs=1e-9)

    def test_at_left_moves_the_free_instance(self):
        """Authored AtLeft is Aligned- horizontal — same -X/-X flush."""
        from kenforma.assembly.solver import solve_assembly

        src = _left_aligned_from_mates()
        right = src.instances[1]
        right.translate(3.0 * inch, 0.0 * inch, 0.0 * inch)
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(AtLeft(left, right))\n'
        )
        asm, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        assert not any('emit-only' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert asm.instances[1].transform[0, 3] == pytest.approx(3.0 * INCH_SI)
        mate = solve_assembly(asm)
        assert mate.converged
        assert asm.instances[1].transform[0, 3] == pytest.approx(0.0, abs=1e-6)
        assert asm.instances[0].transform[0, 3] == pytest.approx(0.0, abs=1e-6)
        assert right.transform[0, 3] == pytest.approx(3.0 * INCH_SI)

    def test_distance_at_left_consumes_authored_gap(self):
        """Third-arg AtLeft is authored OFFSET — never invented.

        ``-X`` normal points −X, so a positive authored gap places
        the free instance at −0.25 in (Kenforma face-a normal).
        """
        from kenforma.assembly.solver import solve_assembly

        src = _stack_left_aligned_from_mates()
        right = src.instances[1]
        right.translate(3.0 * inch, 0.0 * inch, 0.0 * inch)
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(AtLeft(left, right, 0.25 * inch))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        mate = asm.mates[0]
        assert mate.kind.name == 'OFFSET'
        assert mate.offset_si == pytest.approx(0.25 * INCH_SI)
        assert mate.entity_a.name == '-X'
        assert mate.entity_a.instance.name == 'left'
        assert mate.entity_b.name == '-X'
        assert mate.entity_b.instance.name == 'right'
        placed, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        mate = solve_assembly(placed)
        assert mate.converged
        assert placed.instances[1].transform[0, 3] == pytest.approx(
            -0.25 * INCH_SI, abs=1e-6)
        assert placed.instances[0].transform[0, 3] == pytest.approx(
            0.0, abs=1e-6)
        assert right.transform[0, 3] == pytest.approx(3.0 * INCH_SI)

    def test_drawing_child_at_left_consumes(self):
        """Drawing-child Assembly AtLeft flatten stays beside the leftover."""
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(AtLeft(left, right))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'AtLeft' in w and 'emit-only' in w for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        assert result.translations['right'][0] == pytest.approx(0.0, abs=1e-6)

    def test_empty_drawing_root_hole_still_skips_beside_at_left(self):
        """#1321 empty Drawing-root Hole still skips; AtLeft is not a fake bore."""
        result = solve_aidl(
            'Drawing("sheet")\n'
            'h = Hole("h")\n'
        )
        assert result.converged
        assert any(
            'Hole' in w and 'skips' in w for w in result.warnings)
        refused = solve_aidl(_atleft_sketch_refuse())
        assert any(
            'AtLeft' in w and 'no AABB invent' in w
            for w in refused.warnings)

    def test_part_hole_emit_stays_circle_not_at_left(self):
        """Kenforma Part.hole emit does not invent AtLeft or spotface."""
        text = emit_aidl(_plate_with_hole())
        assert 'AtLeft' not in text
        assert 'LeftAligned' not in text
        assert 'AtRight' not in text
        assert 'LengthDifference' not in text
        assert 'Orthogonal' not in text
        assert 'spotface' not in text
        assert 'AddConstraint(Diameter(Hole1_circ, 9.0 * mm))\n' in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()

class TestAidlAtTopHonesty:
    """Named AtTop consume or honest refuse — no AABB invent.

    Wave 217 leftover after #1424 AtLeft: walking unused
    deGravity/aidl constructors after the HS / VS / Orthogonal /
    LengthDifference / AtRight / AtLeft walk closed, AtTop is
    the next unused first-class leftover (AIDL Aligned+
    vertical alias of TopAligned; same-side ``+Z``/``+Z``).
    Authored ``AtTop(left, right)`` consumes as that
    same-side placement when both operands are Assembly /
    Drawing Solids. Sketch / mixed / unary / valued-without-
    length AtTop refuse — do not invent TopAligned, Above,
    Below, AtLeft, AtRight, Taller, VerticallyCentered,
    LengthDifference, Orthogonal, Symmetric, or Hole
    Diameter. A two-point pair does not invent an XY hinge.
    Kenforma emit stays Above / Taller — ``AtTop`` is
    not invented. Same-side ``+Z``/``+Z`` mates stay
    unemitted. Spotface is not a ``Part.hole`` kind.
    Assembly Hole stays skipped (not a mate). Decision 9
    superseded — booleans already shipped; do not rework
    Union / Difference / Intersection. DualBrep / CADFS
    parked. Not a redo of #1424 / #1416 / #1408 / #1401 /
    #1391 / #1063 TopAligned. No AABB invent.
    """

    def test_assembly_from_aidl_reconstructs_at_top_as_aligned_plus(self):
        """AtTop(left, right) mates left +Z to right +Z."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(AtTop(left, right))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        mate = asm.mates[0]
        assert mate.kind.name == 'COINCIDENT'
        assert mate.entity_a.name == '+Z'
        assert mate.entity_a.instance.name == 'left'
        assert mate.entity_b.name == '+Z'
        assert mate.entity_b.instance.name == 'right'

    def test_at_top_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(AtTop(left, right))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert result.translations['left'][2] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['right'][2] == pytest.approx(0.0, abs=1e-9)

    def test_at_top_moves_the_free_instance(self):
        """Authored AtTop is Aligned+ vertical — same +Z/+Z flush."""
        from kenforma.assembly.solver import solve_assembly

        src = _top_aligned_from_mates()
        right = src.instances[1]
        right.translate(0.0 * inch, 0.0 * inch, 3.0 * inch)
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(AtTop(left, right))\n'
        )
        asm, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        assert not any('emit-only' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert asm.instances[1].transform[2, 3] == pytest.approx(3.0 * INCH_SI)
        mate = solve_assembly(asm)
        assert mate.converged
        assert asm.instances[1].transform[2, 3] == pytest.approx(0.0, abs=1e-6)
        assert asm.instances[0].transform[2, 3] == pytest.approx(0.0, abs=1e-6)
        assert right.transform[2, 3] == pytest.approx(3.0 * INCH_SI)

    def test_distance_at_top_consumes_authored_gap(self):
        """Third-arg AtTop is authored OFFSET — never invented.

        ``+Z`` normal points +Z, so a positive authored gap places
        the free instance at +0.25 in (Kenforma face-a normal).
        """
        from kenforma.assembly.solver import solve_assembly

        src = _stack_top_aligned_from_mates()
        right = src.instances[1]
        right.translate(0.0 * inch, 0.0 * inch, 3.0 * inch)
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(AtTop(left, right, 0.25 * inch))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        mate = asm.mates[0]
        assert mate.kind.name == 'OFFSET'
        assert mate.offset_si == pytest.approx(0.25 * INCH_SI)
        assert mate.entity_a.name == '+Z'
        assert mate.entity_a.instance.name == 'left'
        assert mate.entity_b.name == '+Z'
        assert mate.entity_b.instance.name == 'right'
        placed, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        mate = solve_assembly(placed)
        assert mate.converged
        assert placed.instances[1].transform[2, 3] == pytest.approx(
            0.25 * INCH_SI, abs=1e-6)
        assert placed.instances[0].transform[2, 3] == pytest.approx(
            0.0, abs=1e-6)
        assert right.transform[2, 3] == pytest.approx(3.0 * INCH_SI)

    def test_drawing_child_at_top_consumes(self):
        """Drawing-child Assembly AtTop flatten stays beside the leftover."""
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(AtTop(left, right))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'AtTop' in w and 'emit-only' in w for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        assert result.translations['right'][2] == pytest.approx(0.0, abs=1e-6)

    def test_empty_drawing_root_hole_still_skips_beside_at_top(self):
        """#1321 empty Drawing-root Hole still skips; AtTop is not a fake bore."""
        result = solve_aidl(
            'Drawing("sheet")\n'
            'h = Hole("h")\n'
        )
        assert result.converged
        assert any(
            'Hole' in w and 'skips' in w for w in result.warnings)
        refused = solve_aidl(_attop_sketch_refuse())
        assert any(
            'AtTop' in w and 'no AABB invent' in w
            for w in refused.warnings)

    def test_part_hole_emit_stays_circle_not_at_top(self):
        """Kenforma Part.hole emit does not invent AtTop or spotface."""
        text = emit_aidl(_plate_with_hole())
        assert 'AtTop' not in text
        assert 'TopAligned' not in text
        assert 'AtLeft' not in text
        assert 'AtRight' not in text
        assert 'LengthDifference' not in text
        assert 'Orthogonal' not in text
        assert 'spotface' not in text
        assert 'AddConstraint(Diameter(Hole1_circ, 9.0 * mm))\n' in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()

class TestAidlAtBottomHonesty:
    """Named AtBottom consume or honest refuse — no AABB invent.

    Wave 218 leftover after #1430 AtTop: walking unused
    deGravity/aidl constructors after the HS / VS / Orthogonal /
    LengthDifference / AtRight / AtLeft / AtTop walk closed,
    AtBottom is the next unused first-class leftover (AIDL
    Aligned- vertical alias of BottomAligned; same-side
    ``-Z``/``-Z``). Authored ``AtBottom(left, right)``
    consumes as that same-side placement when both operands
    are Assembly / Drawing Solids. Sketch / mixed / unary /
    valued-without-length AtBottom refuse — do not invent
    BottomAligned, Above, Below, AtTop, AtLeft, AtRight,
    Taller, VerticallyCentered, LengthDifference, Orthogonal,
    Symmetric, or Hole Diameter. A two-point pair does not
    invent an XY hinge. Kenforma emit stays Above / Taller
    — ``AtBottom`` is not invented. Same-side ``-Z``/``-Z``
    mates stay unemitted. Spotface is not a ``Part.hole``
    kind. Assembly Hole stays skipped (not a mate).
    Decision 9 superseded — booleans already shipped; do
    not rework Union / Difference / Intersection. DualBrep /
    CADFS parked. Not a redo of #1430 / #1424 / #1416 /
    #1408 / #1401 / #1391 / #1067 BottomAligned. No AABB
    invent.
    """

    def test_assembly_from_aidl_reconstructs_at_bottom_as_aligned_minus(self):
        """AtBottom(left, right) mates left -Z to right -Z."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(AtBottom(left, right))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        mate = asm.mates[0]
        assert mate.kind.name == 'COINCIDENT'
        assert mate.entity_a.name == '-Z'
        assert mate.entity_a.instance.name == 'left'
        assert mate.entity_b.name == '-Z'
        assert mate.entity_b.instance.name == 'right'

    def test_at_bottom_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(AtBottom(left, right))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert result.translations['left'][2] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['right'][2] == pytest.approx(0.0, abs=1e-9)

    def test_at_bottom_moves_the_free_instance(self):
        """Authored AtBottom is Aligned- vertical — same -Z/-Z flush."""
        from kenforma.assembly.solver import solve_assembly

        src = _bottom_aligned_from_mates()
        right = src.instances[1]
        right.translate(0.0 * inch, 0.0 * inch, 3.0 * inch)
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(AtBottom(left, right))\n'
        )
        asm, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        assert not any('emit-only' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert asm.instances[1].transform[2, 3] == pytest.approx(3.0 * INCH_SI)
        mate = solve_assembly(asm)
        assert mate.converged
        assert asm.instances[1].transform[2, 3] == pytest.approx(0.0, abs=1e-6)
        assert asm.instances[0].transform[2, 3] == pytest.approx(0.0, abs=1e-6)
        assert right.transform[2, 3] == pytest.approx(3.0 * INCH_SI)

    def test_distance_at_bottom_consumes_authored_gap(self):
        """Third-arg AtBottom is authored OFFSET — never invented.

        ``-Z`` normal points −Z, so a positive authored gap places
        the free instance at −0.25 in (Kenforma face-a normal).
        """
        from kenforma.assembly.solver import solve_assembly

        src = _stack_bottom_aligned_from_mates()
        right = src.instances[1]
        right.translate(0.0 * inch, 0.0 * inch, 3.0 * inch)
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(AtBottom(left, right, 0.25 * inch))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        mate = asm.mates[0]
        assert mate.kind.name == 'OFFSET'
        assert mate.offset_si == pytest.approx(0.25 * INCH_SI)
        assert mate.entity_a.name == '-Z'
        assert mate.entity_a.instance.name == 'left'
        assert mate.entity_b.name == '-Z'
        assert mate.entity_b.instance.name == 'right'
        placed, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        mate = solve_assembly(placed)
        assert mate.converged
        assert placed.instances[1].transform[2, 3] == pytest.approx(
            -0.25 * INCH_SI, abs=1e-6)
        assert placed.instances[0].transform[2, 3] == pytest.approx(
            0.0, abs=1e-6)
        assert right.transform[2, 3] == pytest.approx(3.0 * INCH_SI)

    def test_drawing_child_at_bottom_consumes(self):
        """Drawing-child Assembly AtBottom flatten stays beside the leftover."""
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(AtBottom(left, right))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'AtBottom' in w and 'emit-only' in w for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        assert result.translations['right'][2] == pytest.approx(0.0, abs=1e-6)

    def test_empty_drawing_root_hole_still_skips_beside_at_bottom(self):
        """#1321 empty Drawing-root Hole still skips; AtBottom is not a fake bore."""
        result = solve_aidl(
            'Drawing("sheet")\n'
            'h = Hole("h")\n'
        )
        assert result.converged
        assert any(
            'Hole' in w and 'skips' in w for w in result.warnings)
        refused = solve_aidl(_atbottom_sketch_refuse())
        assert any(
            'AtBottom' in w and 'no AABB invent' in w
            for w in refused.warnings)

    def test_part_hole_emit_stays_circle_not_at_bottom(self):
        """Kenforma Part.hole emit does not invent AtBottom or spotface."""
        text = emit_aidl(_plate_with_hole())
        assert 'AtBottom' not in text
        assert 'BottomAligned' not in text
        assert 'AtTop' not in text
        assert 'AtLeft' not in text
        assert 'AtRight' not in text
        assert 'LengthDifference' not in text
        assert 'Orthogonal' not in text
        assert 'spotface' not in text
        assert 'AddConstraint(Diameter(Hole1_circ, 9.0 * mm))\n' in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()

class TestAidlAtFrontHonesty:
    """Named AtFront consume or honest refuse — no AABB invent.

    Wave 219 leftover after #1451 AtBottom: walking unused
    deGravity/aidl constructors after the HS / VS / Orthogonal /
    LengthDifference / AtRight / AtLeft / AtTop / AtBottom walk
    closed, AtFront is the next unused first-class leftover
    (AIDL Aligned+ depth alias of FrontAligned; same-side
    ``+Y``/``+Y``). Authored ``AtFront(left, right)``
    consumes as that same-side placement when both operands
    are Assembly / Drawing Solids. Sketch / mixed / unary /
    valued-without-length AtFront refuse — do not invent
    FrontAligned, InFront, Behind, AtBottom, AtTop, AtLeft,
    AtRight, Deeper, LongitudinallyCentered, LengthDifference,
    Orthogonal, Symmetric, or Hole Diameter. A two-point pair
    does not invent an XY hinge. Kenforma emit stays InFront /
    Deeper — ``AtFront`` is not invented. Same-side ``+Y``/``+Y``
    mates stay unemitted. Spotface is not a ``Part.hole``
    kind. Assembly Hole stays skipped (not a mate).
    Decision 9 superseded — booleans already shipped; do
    not rework Union / Difference / Intersection. DualBrep /
    CADFS parked. Not a redo of #1451 / #1430 / #1424 / #1416 /
    #1408 / #1401 / #1391 / #1073 FrontAligned. No AABB
    invent.
    """

    def test_assembly_from_aidl_reconstructs_at_front_as_aligned_plus(self):
        """AtFront(left, right) mates left +Y to right +Y."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(AtFront(left, right))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        mate = asm.mates[0]
        assert mate.kind.name == 'COINCIDENT'
        assert mate.entity_a.name == '+Y'
        assert mate.entity_a.instance.name == 'left'
        assert mate.entity_b.name == '+Y'
        assert mate.entity_b.instance.name == 'right'

    def test_at_front_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(AtFront(left, right))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert result.translations['left'][1] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['right'][1] == pytest.approx(0.0, abs=1e-9)

    def test_at_front_moves_the_free_instance(self):
        """Authored AtFront is Aligned+ depth — same +Y/+Y flush."""
        from kenforma.assembly.solver import solve_assembly

        src = _front_aligned_from_mates()
        right = src.instances[1]
        right.translate(0.0 * inch, 3.0 * inch, 0.0 * inch)
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(AtFront(left, right))\n'
        )
        asm, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        assert not any('emit-only' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert asm.instances[1].transform[1, 3] == pytest.approx(3.0 * INCH_SI)
        mate = solve_assembly(asm)
        assert mate.converged
        assert asm.instances[1].transform[1, 3] == pytest.approx(0.0, abs=1e-6)
        assert asm.instances[0].transform[1, 3] == pytest.approx(0.0, abs=1e-6)
        assert right.transform[1, 3] == pytest.approx(3.0 * INCH_SI)

    def test_distance_at_front_consumes_authored_gap(self):
        """Third-arg AtFront is authored OFFSET — never invented.

        ``+Y`` normal points +Y, so a positive authored gap places
        the free instance at +0.25 in (Kenforma face-a normal).
        """
        from kenforma.assembly.solver import solve_assembly

        src = _stack_front_aligned_from_mates()
        right = src.instances[1]
        right.translate(0.0 * inch, 3.0 * inch, 0.0 * inch)
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(AtFront(left, right, 0.25 * inch))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        mate = asm.mates[0]
        assert mate.kind.name == 'OFFSET'
        assert mate.offset_si == pytest.approx(0.25 * INCH_SI)
        assert mate.entity_a.name == '+Y'
        assert mate.entity_a.instance.name == 'left'
        assert mate.entity_b.name == '+Y'
        assert mate.entity_b.instance.name == 'right'
        placed, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        mate = solve_assembly(placed)
        assert mate.converged
        assert placed.instances[1].transform[1, 3] == pytest.approx(
            0.25 * INCH_SI, abs=1e-6)
        assert placed.instances[0].transform[1, 3] == pytest.approx(
            0.0, abs=1e-6)
        assert right.transform[1, 3] == pytest.approx(3.0 * INCH_SI)

    def test_drawing_child_at_front_consumes(self):
        """Drawing-child Assembly AtFront flatten stays beside the leftover."""
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(AtFront(left, right))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'AtFront' in w and 'emit-only' in w for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        assert result.translations['right'][1] == pytest.approx(0.0, abs=1e-6)

    def test_honest_infront_still_consumes_beside_authored_at_front(self):
        """InFront emit still consumes; AtFront is not invented from it."""
        src = _in_front_from_mates()
        text = emit_aidl(src)
        assert 'AddConstraint(InFront(' in text
        assert 'AtFront' not in text
        assert 'FrontAligned' not in text
        result = solve_aidl(src)
        assert result.converged, result.summary()
        assert not any(
            'InFront' in w and 'emit-only' in w for w in result.warnings)

    def test_empty_drawing_root_hole_still_skips_beside_at_front(self):
        """#1321 empty Drawing-root Hole still skips; AtFront is not a fake bore."""
        result = solve_aidl(
            'Drawing("sheet")\n'
            'h = Hole("h")\n'
        )
        assert result.converged
        assert any(
            'Hole' in w and 'skips' in w for w in result.warnings)
        refused = solve_aidl(_atfront_sketch_refuse())
        assert any(
            'AtFront' in w and 'no AABB invent' in w
            for w in refused.warnings)

    def test_part_hole_emit_stays_circle_not_at_front(self):
        """Kenforma Part.hole emit does not invent AtFront or spotface."""
        text = emit_aidl(_plate_with_hole())
        assert 'AtFront' not in text
        assert 'FrontAligned' not in text
        assert 'AtBottom' not in text
        assert 'AtTop' not in text
        assert 'AtLeft' not in text
        assert 'AtRight' not in text
        assert 'LengthDifference' not in text
        assert 'Orthogonal' not in text
        assert 'spotface' not in text
        assert 'AddConstraint(Diameter(Hole1_circ, 9.0 * mm))\n' in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()

class TestAidlAtBackHonesty:
    """Named AtBack consume or honest refuse — no AABB invent.

    Wave 221 leftover after #1456 AtFront: walking unused
    deGravity/aidl constructors after the AtFront / AtBottom /
    AtTop / AtLeft / AtRight walk closed, AtBack is the next
    unused first-class leftover (AIDL Aligned- depth alias of
    BackAligned; same-side ``-Y``/``-Y``). Authored
    ``AtBack(left, right)`` consumes as that same-side
    placement when both operands are Assembly / Drawing
    Solids. Sketch / mixed / unary / valued-without-length
    AtBack refuse — do not invent BackAligned, InFront,
    Behind, AtFront, AtBottom, AtTop, AtLeft, AtRight,
    Deeper, LongitudinallyCentered, LengthDifference,
    Orthogonal, Symmetric, or Hole Diameter. A two-point
    pair does not invent an XY hinge. Kenforma emit stays
    InFront / Deeper — ``AtBack`` is not invented. Same-side
    ``-Y``/``-Y`` mates stay unemitted. Spotface is not a
    ``Part.hole`` kind. Assembly Hole stays skipped (not a
    mate). Decision 9 superseded — booleans already shipped;
    do not rework Union / Difference / Intersection.
    DualBrep / CADFS parked. Not a redo of #1456 / #1451 /
    #1430 / #1424 / #1416 / #1408 / #1401 / #1391 / #1079
    BackAligned. No AABB invent.
    """

    def test_assembly_from_aidl_reconstructs_at_back_as_aligned_minus(self):
        """AtBack(left, right) mates left -Y to right -Y."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(AtBack(left, right))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        mate = asm.mates[0]
        assert mate.kind.name == 'COINCIDENT'
        assert mate.entity_a.name == '-Y'
        assert mate.entity_a.instance.name == 'left'
        assert mate.entity_b.name == '-Y'
        assert mate.entity_b.instance.name == 'right'

    def test_at_back_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(AtBack(left, right))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert result.translations['left'][1] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['right'][1] == pytest.approx(0.0, abs=1e-9)

    def test_at_back_moves_the_free_instance(self):
        """Authored AtBack is Aligned- depth — same -Y/-Y flush."""
        from kenforma.assembly.solver import solve_assembly

        src = _back_aligned_from_mates()
        right = src.instances[1]
        right.translate(0.0 * inch, 3.0 * inch, 0.0 * inch)
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(AtBack(left, right))\n'
        )
        asm, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        assert not any('emit-only' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert asm.instances[1].transform[1, 3] == pytest.approx(3.0 * INCH_SI)
        mate = solve_assembly(asm)
        assert mate.converged
        assert asm.instances[1].transform[1, 3] == pytest.approx(0.0, abs=1e-6)
        assert asm.instances[0].transform[1, 3] == pytest.approx(0.0, abs=1e-6)
        assert right.transform[1, 3] == pytest.approx(3.0 * INCH_SI)

    def test_distance_at_back_consumes_authored_gap(self):
        """Third-arg AtBack is authored OFFSET — never invented.

        ``-Y`` normal points −Y, so a positive authored gap places
        the free instance at −0.25 in (Kenforma face-a normal).
        """
        from kenforma.assembly.solver import solve_assembly

        src = _stack_back_aligned_from_mates()
        right = src.instances[1]
        right.translate(0.0 * inch, 3.0 * inch, 0.0 * inch)
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(AtBack(left, right, 0.25 * inch))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        mate = asm.mates[0]
        assert mate.kind.name == 'OFFSET'
        assert mate.offset_si == pytest.approx(0.25 * INCH_SI)
        assert mate.entity_a.name == '-Y'
        assert mate.entity_a.instance.name == 'left'
        assert mate.entity_b.name == '-Y'
        assert mate.entity_b.instance.name == 'right'
        placed, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        mate = solve_assembly(placed)
        assert mate.converged
        assert placed.instances[1].transform[1, 3] == pytest.approx(
            -0.25 * INCH_SI, abs=1e-6)
        assert placed.instances[0].transform[1, 3] == pytest.approx(
            0.0, abs=1e-6)
        assert right.transform[1, 3] == pytest.approx(3.0 * INCH_SI)

    def test_drawing_child_at_back_consumes(self):
        """Drawing-child Assembly AtBack flatten stays beside the leftover."""
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(AtBack(left, right))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'AtBack' in w and 'emit-only' in w for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        assert result.translations['right'][1] == pytest.approx(0.0, abs=1e-6)

    def test_sketch_point_at_back_is_refused_geometry_unchanged(self):
        """Sketch XY has no AtBack residual — do not invent a hinge."""
        result = solve_aidl(_atback_sketch_refuse())
        assert any(
            'sketch AtBack is not a residual' in w
            and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        assert not any(
            'sketch BackAligned is not a residual' in w
            for w in result.warnings)
        assert not any(
            'sketch AtFront is not a residual' in w
            for w in result.warnings)
        assert not any(
            'sketch AtBottom is not a residual' in w
            for w in result.warnings)
        assert not any(
            'sketch AtTop is not a residual' in w
            for w in result.warnings)
        assert not any(
            'sketch AtLeft is not a residual' in w
            for w in result.warnings)
        assert not any(
            'sketch AtRight is not a residual' in w
            for w in result.warnings)
        assert not any(
            'sketch Above' in w
            for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)

    def test_empty_drawing_root_hole_still_skips_beside_at_back(self):
        """#1321 empty Drawing-root Hole still skips; AtBack is not a fake bore."""
        result = solve_aidl(
            'Drawing("sheet")\n'
            'h = Hole("h")\n'
        )
        assert result.converged
        assert any(
            'Hole' in w and 'skips' in w for w in result.warnings)
        refused = solve_aidl(_atback_sketch_refuse())
        assert any(
            'AtBack' in w and 'no AABB invent' in w
            for w in refused.warnings)

    def test_part_hole_emit_stays_circle_not_at_back(self):
        """Kenforma Part.hole emit does not invent AtBack or spotface."""
        text = emit_aidl(_plate_with_hole())
        assert 'AtBack' not in text
        assert 'BackAligned' not in text
        assert 'AtFront' not in text
        assert 'AtBottom' not in text
        assert 'AtTop' not in text
        assert 'AtLeft' not in text
        assert 'AtRight' not in text
        assert 'LengthDifference' not in text
        assert 'Orthogonal' not in text
        assert 'spotface' not in text
        assert 'AddConstraint(Diameter(Hole1_circ, 9.0 * mm))\n' in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()

class TestAidlHorizontallyAlignedHonesty:
    """Named HorizontallyAligned consume or honest refuse — no AABB invent.

    Wave 222 leftover after #1472 AtBack: walking unused
    deGravity/aidl constructors after the AtBack / AtFront /
    AtBottom / AtTop / AtLeft / AtRight walk closed,
    FullyBehind / FullyInFront / ForwardOf already consume
    or honest-refuse. HorizontallyAligned is the next unused
    first-class leftover (AIDL Aligned horizontal midplane
    alias of HorizontallyCentered; same ``+X`` midplane).
    Authored ``HorizontallyAligned(plate, bracket)`` consumes
    as that one-axis midplane when both operands are
    Assembly / Drawing Solids. A third argument is refused
    (AIDL midplane equality, no size / OFFSET). Sketch /
    mixed / unary HorizontallyAligned refuse — do not invent
    HorizontallyCentered, Centered, Wider, AtBack, AtFront,
    AtBottom, AtTop, AtLeft, AtRight, LengthDifference,
    Orthogonal, Symmetric, or Hole Diameter. A two-point
    pair does not invent an XY hinge. Kenforma emit stays
    Centered / Wider — ``HorizontallyAligned`` is not
    invented. One-axis midplanes stay unemitted. Spotface
    is not a ``Part.hole`` kind. Assembly Hole stays skipped
    (not a mate). Decision 9 superseded — booleans already
    shipped; do not rework Union / Difference / Intersection.
    DualBrep / CADFS parked. Not a redo of #1472 / #1456 /
    #1451 / #1430 / #1424 / #1416 / #1086 HorizontallyCentered.
    No AABB invent.
    """

    def test_assembly_from_aidl_reconstructs_horizontally_aligned_as_x_midplane(self):
        """HorizontallyAligned(plate, bracket) mates plate +X to bracket +X."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(HorizontallyAligned(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        mate = asm.mates[0]
        assert mate.kind.name == 'MIDPLANE'
        assert mate.entity_a.name == '+X'
        assert mate.entity_b.name == '+X'
        assert mate.entity_a.instance.name == 'plate'
        assert mate.entity_b.instance.name == 'bracket'

    def test_horizontally_aligned_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(HorizontallyAligned(plate, bracket))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any('unknown constructor' in w for w in result.warnings)
        assert result.translations['plate'][0] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['bracket'][0] == pytest.approx(0.0, abs=1e-9)

    def test_horizontally_aligned_moves_the_free_instance(self):
        """Authored HorizontallyAligned is +X midplane — Z is not invented."""
        from kenforma.assembly.solver import solve_assembly

        src = _two_solids()[0]
        plate = src.instances[1]
        plate.translate(2.0 * inch, 0.0 * inch, 3.0 * inch)
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(HorizontallyAligned(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        assert not any('emit-only' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert len(asm.mates) == 1
        assert {m.entity_a.name for m in asm.mates} == {'+X'}
        assert solve_assembly(asm).converged
        assert asm.instances[1].transform[0, 3] == pytest.approx(0.0, abs=1e-3)
        assert asm.instances[1].transform[0, 3] != pytest.approx(
            2.0 * INCH_SI, abs=1e-4)
        assert asm.instances[1].transform[2, 3] == pytest.approx(
            3.0 * INCH_SI, abs=1e-6)
        assert plate.transform[0, 3] == pytest.approx(2.0 * INCH_SI)
        assert plate.transform[2, 3] == pytest.approx(3.0 * INCH_SI)

    def test_drawing_child_horizontally_aligned_consumes(self):
        """Drawing-child Assembly HorizontallyAligned flatten stays beside the leftover."""
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(HorizontallyAligned(plate, bracket))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'HorizontallyAligned' in w and 'emit-only' in w
            for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        assert result.translations['plate'][0] == pytest.approx(0.0, abs=1e-6)

    def test_empty_drawing_root_hole_still_skips_beside_horizontally_aligned(self):
        """#1321 empty Drawing-root Hole still skips; HorizontallyAligned is not a fake bore."""
        result = solve_aidl(
            'Drawing("sheet")\n'
            'h = Hole("h")\n'
        )
        assert result.converged
        assert any(
            'Hole' in w and 'skips' in w for w in result.warnings)
        refused = solve_aidl(_horizontally_aligned_sketch_refuse())
        assert any(
            'HorizontallyAligned' in w and 'no AABB invent' in w
            for w in refused.warnings)

    def test_part_hole_emit_stays_circle_not_horizontally_aligned(self):
        """Kenforma Part.hole emit does not invent HorizontallyAligned or spotface."""
        text = emit_aidl(_plate_with_hole())
        assert 'HorizontallyAligned' not in text
        assert 'HorizontallyCentered' not in text
        assert 'AtBack' not in text
        assert 'AtFront' not in text
        assert 'LengthDifference' not in text
        assert 'Orthogonal' not in text
        assert 'spotface' not in text
        assert 'AddConstraint(Diameter(Hole1_circ, 9.0 * mm))\n' in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()

class TestAidlVerticallyAlignedHonesty:
    """Named VerticallyAligned consume or honest refuse — no AABB invent.

    Wave 223 leftover after #1481 HorizontallyAligned: walking unused
    deGravity/aidl constructors after the AtBack / AtFront /
    AtBottom / AtTop / AtLeft / AtRight / HorizontallyAligned
    walk closed, FullyBehind / FullyInFront / ForwardOf already
    consume or honest-refuse. VerticallyAligned is the next unused
    first-class leftover (AIDL Aligned vertical midplane
    alias of VerticallyCentered; same ``+Y`` midplane).
    Authored ``VerticallyAligned(plate, bracket)`` consumes
    as that one-axis midplane when both operands are
    Assembly / Drawing Solids. A third argument is refused
    (AIDL midplane equality, no size / OFFSET). Sketch /
    mixed / unary VerticallyAligned refuse — do not invent
    VerticallyCentered, HorizontallyAligned, Centered, Deeper,
    AtBack, AtFront, AtBottom, AtTop, AtLeft, AtRight,
    LengthDifference, Orthogonal, Symmetric, or Hole Diameter.
    A two-point pair does not invent an XY hinge. Kenforma emit
    stays Centered / Deeper — ``VerticallyAligned`` is not
    invented. One-axis midplanes stay unemitted. Spotface
    is not a ``Part.hole`` kind. Assembly Hole stays skipped
    (not a mate). Decision 9 superseded — booleans already
    shipped; do not rework Union / Difference / Intersection.
    DualBrep / CADFS parked. Not a redo of #1481 / #1472 /
    #1456 / #1451 / #1430 / #1424 / #1416 / VerticallyCentered.
    No AABB invent.
    """

    def test_assembly_from_aidl_reconstructs_vertically_aligned_as_y_midplane(self):
        """VerticallyAligned(plate, bracket) mates plate +Y to bracket +Y."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(VerticallyAligned(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        mate = asm.mates[0]
        assert mate.kind.name == 'MIDPLANE'
        assert mate.entity_a.name == '+Y'
        assert mate.entity_b.name == '+Y'
        assert mate.entity_a.instance.name == 'plate'
        assert mate.entity_b.instance.name == 'bracket'

    def test_vertically_aligned_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(VerticallyAligned(plate, bracket))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any('unknown constructor' in w for w in result.warnings)
        assert result.translations['plate'][1] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['bracket'][1] == pytest.approx(0.0, abs=1e-9)

    def test_vertically_aligned_moves_the_free_instance(self):
        """Authored VerticallyAligned is +Y midplane — X and Z are not invented."""
        from kenforma.assembly.solver import solve_assembly

        src = _two_solids()[0]
        plate = src.instances[1]
        plate.translate(2.0 * inch, 3.0 * inch, 1.0 * inch)
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(VerticallyAligned(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        assert not any('emit-only' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert len(asm.mates) == 1
        assert {m.entity_a.name for m in asm.mates} == {'+Y'}
        assert solve_assembly(asm).converged
        assert asm.instances[1].transform[1, 3] == pytest.approx(0.0, abs=1e-3)
        assert asm.instances[1].transform[1, 3] != pytest.approx(
            3.0 * INCH_SI, abs=1e-4)
        assert asm.instances[1].transform[0, 3] == pytest.approx(
            2.0 * INCH_SI, abs=1e-6)
        assert asm.instances[1].transform[2, 3] == pytest.approx(
            1.0 * INCH_SI, abs=1e-6)
        assert plate.transform[0, 3] == pytest.approx(2.0 * INCH_SI)
        assert plate.transform[1, 3] == pytest.approx(3.0 * INCH_SI)
        assert plate.transform[2, 3] == pytest.approx(1.0 * INCH_SI)

    def test_drawing_child_vertically_aligned_consumes(self):
        """Drawing-child Assembly VerticallyAligned flatten stays beside the leftover."""
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(VerticallyAligned(plate, bracket))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'VerticallyAligned' in w and 'emit-only' in w
            for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        assert result.translations['plate'][1] == pytest.approx(0.0, abs=1e-6)

    def test_empty_drawing_root_hole_still_skips_beside_vertically_aligned(self):
        """#1321 empty Drawing-root Hole still skips; VerticallyAligned is not a fake bore."""
        result = solve_aidl(
            'Drawing("sheet")\n'
            'h = Hole("h")\n'
        )
        assert result.converged
        assert any(
            'Hole' in w and 'skips' in w for w in result.warnings)
        refused = solve_aidl(_vertically_aligned_sketch_refuse())
        assert any(
            'VerticallyAligned' in w and 'no AABB invent' in w
            for w in refused.warnings)

    def test_part_hole_emit_stays_circle_not_vertically_aligned(self):
        """Kenforma Part.hole emit does not invent VerticallyAligned or spotface."""
        text = emit_aidl(_plate_with_hole())
        assert 'VerticallyAligned' not in text
        assert 'VerticallyCentered' not in text
        assert 'HorizontallyAligned' not in text
        assert 'AtBack' not in text
        assert 'AtFront' not in text
        assert 'LengthDifference' not in text
        assert 'Orthogonal' not in text
        assert 'spotface' not in text
        assert 'AddConstraint(Diameter(Hole1_circ, 9.0 * mm))\n' in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()

class TestAidlLongitudinallyAlignedHonesty:
    """Named LongitudinallyAligned consume or honest refuse — no AABB invent.

    Wave 224 leftover after 8cd65f26 VerticallyAligned: walking unused
    deGravity/aidl constructors after the AtBack / AtFront /
    AtBottom / AtTop / AtLeft / AtRight / HorizontallyAligned /
    VerticallyAligned walk closed, FullyBehind / FullyInFront /
    ForwardOf already consume or honest-refuse. LongitudinallyAligned
    is the next unused first-class leftover (AIDL Aligned
    longitudinal midplane alias of LongitudinallyCentered; same
    ``+Z`` midplane). Authored ``LongitudinallyAligned(plate, bracket)``
    consumes as that one-axis midplane when both operands are
    Assembly / Drawing Solids. A third argument is refused
    (AIDL midplane equality, no size / OFFSET). Sketch /
    mixed / unary LongitudinallyAligned refuse — do not invent
    LongitudinallyCentered, VerticallyAligned, HorizontallyAligned,
    Centered, Taller, AtBack, AtFront, AtBottom, AtTop, AtLeft,
    AtRight, LengthDifference, Orthogonal, Symmetric, or Hole
    Diameter. A two-point pair does not invent an XY hinge.
    Kenforma emit stays Centered / Taller — ``LongitudinallyAligned``
    is not invented. One-axis midplanes stay unemitted. Spotface
    is not a ``Part.hole`` kind. Assembly Hole stays skipped
    (not a mate). Decision 9 superseded — booleans already
    shipped; do not rework Union / Difference / Intersection.
    DualBrep / CADFS parked. Not a redo of 8cd65f26 / #1481 /
    VerticallyCentered / HorizontallyCentered. No AABB invent.
    """

    def test_assembly_from_aidl_reconstructs_longitudinally_aligned_as_z_midplane(self):
        """LongitudinallyAligned(plate, bracket) mates plate +Z to bracket +Z."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(LongitudinallyAligned(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        mate = asm.mates[0]
        assert mate.kind.name == 'MIDPLANE'
        assert mate.entity_a.name == '+Z'
        assert mate.entity_b.name == '+Z'
        assert mate.entity_a.instance.name == 'plate'
        assert mate.entity_b.instance.name == 'bracket'

    def test_longitudinally_aligned_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(LongitudinallyAligned(plate, bracket))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any('unknown constructor' in w for w in result.warnings)
        assert result.translations['plate'][2] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['bracket'][2] == pytest.approx(0.0, abs=1e-9)

    def test_longitudinally_aligned_moves_the_free_instance(self):
        """Authored LongitudinallyAligned is +Z midplane — X and Y are not invented."""
        from kenforma.assembly.solver import solve_assembly

        src = _two_solids()[0]
        plate = src.instances[1]
        plate.translate(2.0 * inch, 3.0 * inch, 1.0 * inch)
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(LongitudinallyAligned(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        assert not any('emit-only' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert len(asm.mates) == 1
        assert {m.entity_a.name for m in asm.mates} == {'+Z'}
        assert solve_assembly(asm).converged
        assert asm.instances[1].transform[2, 3] == pytest.approx(0.0, abs=1e-3)
        assert asm.instances[1].transform[2, 3] != pytest.approx(
            1.0 * INCH_SI, abs=1e-4)
        assert asm.instances[1].transform[0, 3] == pytest.approx(
            2.0 * INCH_SI, abs=1e-6)
        assert asm.instances[1].transform[1, 3] == pytest.approx(
            3.0 * INCH_SI, abs=1e-6)
        assert plate.transform[0, 3] == pytest.approx(2.0 * INCH_SI)
        assert plate.transform[1, 3] == pytest.approx(3.0 * INCH_SI)
        assert plate.transform[2, 3] == pytest.approx(1.0 * INCH_SI)

    def test_drawing_child_longitudinally_aligned_consumes(self):
        """Drawing-child Assembly LongitudinallyAligned flatten stays beside the leftover."""
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(LongitudinallyAligned(plate, bracket))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'LongitudinallyAligned' in w and 'emit-only' in w
            for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        assert result.translations['plate'][2] == pytest.approx(0.0, abs=1e-6)

    def test_empty_drawing_root_hole_still_skips_beside_longitudinally_aligned(self):
        """#1321 empty Drawing-root Hole still skips; LongitudinallyAligned is not a fake bore."""
        result = solve_aidl(
            'Drawing("sheet")\n'
            'h = Hole("h")\n'
        )
        assert result.converged
        assert any(
            'Hole' in w and 'skips' in w for w in result.warnings)
        refused = solve_aidl(_longitudinally_aligned_sketch_refuse())
        assert any(
            'LongitudinallyAligned' in w and 'no AABB invent' in w
            for w in refused.warnings)

    def test_part_hole_emit_stays_circle_not_longitudinally_aligned(self):
        """Kenforma Part.hole emit does not invent LongitudinallyAligned or spotface."""
        text = emit_aidl(_plate_with_hole())
        assert 'LongitudinallyAligned' not in text
        assert 'LongitudinallyCentered' not in text
        assert 'VerticallyAligned' not in text
        assert 'HorizontallyAligned' not in text
        assert 'AtBack' not in text
        assert 'AtFront' not in text
        assert 'LengthDifference' not in text
        assert 'Orthogonal' not in text
        assert 'spotface' not in text
        assert 'AddConstraint(Diameter(Hole1_circ, 9.0 * mm))\n' in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()

class TestAidlCenteredHorizontallyHonesty:
    """Named CenteredHorizontally consume or honest refuse — no AABB invent.

    Wave 225 leftover after c7b8de75 LongitudinallyAligned: walking
    unused deGravity/aidl constructors after the AtBack / AtFront /
    AtBottom / AtTop / AtLeft / AtRight / HorizontallyAligned /
    VerticallyAligned / LongitudinallyAligned walk closed,
    FullyBehind / FullyInFront / ForwardOf already consume or
    honest-refuse. TransverselyAligned is not a first-class leftover
    (not in deGravity/aidl compositional library). CenteredHorizontally
    is the next unused first-class leftover (AIDL Centered
    horizontal midplane alias of HorizontallyCentered; same
    ``+X`` midplane). Authored ``CenteredHorizontally(plate, bracket)``
    consumes as that one-axis midplane when both operands are
    Assembly / Drawing Solids. A third argument is refused
    (AIDL midplane equality, no size / OFFSET). Sketch /
    mixed / unary CenteredHorizontally refuse — do not invent
    HorizontallyCentered, HorizontallyAligned, VerticallyAligned,
    LongitudinallyAligned, Centered, Wider, AtBack, AtFront,
    AtBottom, AtTop, AtLeft, AtRight, LengthDifference,
    Orthogonal, Symmetric, or Hole Diameter. A two-point
    pair does not invent an XY hinge. Kenforma emit stays
    Centered / Wider — ``CenteredHorizontally`` is not
    invented. TransverselyAligned is not invented. One-axis
    midplanes stay unemitted. Spotface is not a ``Part.hole``
    kind. Assembly Hole stays skipped (not a mate). Decision 9
    superseded — booleans already shipped; do not rework Union /
    Difference / Intersection. DualBrep / CADFS parked. Not a
    redo of c7b8de75 / 8cd65f26 / #1481 LongitudinallyAligned /
    VerticallyAligned / HorizontallyAligned. No AABB invent.
    """

    def test_assembly_from_aidl_reconstructs_centered_horizontally_as_x_midplane(self):
        """CenteredHorizontally(plate, bracket) mates plate +X to bracket +X."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(CenteredHorizontally(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        mate = asm.mates[0]
        assert mate.kind.name == 'MIDPLANE'
        assert mate.entity_a.name == '+X'
        assert mate.entity_b.name == '+X'
        assert mate.entity_a.instance.name == 'plate'
        assert mate.entity_b.instance.name == 'bracket'

    def test_centered_horizontally_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(CenteredHorizontally(plate, bracket))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any('unknown constructor' in w for w in result.warnings)
        assert result.translations['plate'][0] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['bracket'][0] == pytest.approx(0.0, abs=1e-9)

    def test_centered_horizontally_moves_the_free_instance(self):
        """Authored CenteredHorizontally is +X midplane — Z is not invented."""
        from kenforma.assembly.solver import solve_assembly

        src = _two_solids()[0]
        plate = src.instances[1]
        plate.translate(2.0 * inch, 0.0 * inch, 3.0 * inch)
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(CenteredHorizontally(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        assert not any('emit-only' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert len(asm.mates) == 1
        assert {m.entity_a.name for m in asm.mates} == {'+X'}
        assert solve_assembly(asm).converged
        assert asm.instances[1].transform[0, 3] == pytest.approx(0.0, abs=1e-3)
        assert asm.instances[1].transform[0, 3] != pytest.approx(
            2.0 * INCH_SI, abs=1e-4)
        assert asm.instances[1].transform[2, 3] == pytest.approx(
            3.0 * INCH_SI, abs=1e-6)
        assert plate.transform[0, 3] == pytest.approx(2.0 * INCH_SI)
        assert plate.transform[2, 3] == pytest.approx(3.0 * INCH_SI)

    def test_drawing_child_centered_horizontally_consumes(self):
        """Drawing-child Assembly CenteredHorizontally flatten stays beside the leftover."""
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(CenteredHorizontally(plate, bracket))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'CenteredHorizontally' in w and 'emit-only' in w
            for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        assert result.translations['plate'][0] == pytest.approx(0.0, abs=1e-6)

    def test_sketch_point_centered_horizontally_is_refused_geometry_unchanged(self):
        """Sketch XY has no CenteredHorizontally residual — do not invent a hinge."""
        result = solve_aidl(_centered_horizontally_sketch_refuse())
        assert any(
            'sketch CenteredHorizontally is not a residual' in w
            and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        assert not any(
            'sketch HorizontallyCentered is not a residual' in w
            for w in result.warnings)
        assert not any(
            'sketch HorizontallyAligned is not a residual' in w
            for w in result.warnings)
        assert not any(
            'sketch Above' in w
            for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)

    def test_empty_drawing_root_hole_still_skips_beside_centered_horizontally(self):
        """#1321 empty Drawing-root Hole still skips; CenteredHorizontally is not a fake bore."""
        result = solve_aidl(
            'Drawing("sheet")\n'
            'h = Hole("h")\n'
        )
        assert result.converged
        assert any(
            'Hole' in w and 'skips' in w for w in result.warnings)
        refused = solve_aidl(_centered_horizontally_sketch_refuse())
        assert any(
            'CenteredHorizontally' in w and 'no AABB invent' in w
            for w in refused.warnings)

    def test_part_hole_emit_stays_circle_not_centered_horizontally(self):
        """Kenforma Part.hole emit does not invent CenteredHorizontally or spotface."""
        text = emit_aidl(_plate_with_hole())
        assert 'CenteredHorizontally' not in text
        assert 'TransverselyAligned' not in text
        assert 'HorizontallyCentered' not in text
        assert 'HorizontallyAligned' not in text
        assert 'LongitudinallyAligned' not in text
        assert 'VerticallyAligned' not in text
        assert 'AtBack' not in text
        assert 'AtFront' not in text
        assert 'LengthDifference' not in text
        assert 'Orthogonal' not in text
        assert 'spotface' not in text
        assert 'AddConstraint(Diameter(Hole1_circ, 9.0 * mm))\n' in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()

class TestAidlCenteredVerticallyHonesty:
    """Named CenteredVertically consume or honest refuse — no AABB invent.

    Wave 229 leftover after 5546a9de CenteredHorizontally: walking
    unused deGravity/aidl constructors after the AtBack / AtFront /
    AtBottom / AtTop / AtLeft / AtRight / HorizontallyAligned /
    VerticallyAligned / LongitudinallyAligned /
    CenteredHorizontally walk closed, FullyBehind / FullyInFront /
    ForwardOf already consume or honest-refuse. TransverselyAligned
    is not a first-class leftover (not in deGravity/aidl
    compositional library). AlignedHorizontally now consumes
    (Wave 230). AlignedVertically now consumes (Wave 231).
    AlignedLongitudinally now consumes (Wave 232).
    CenteredLongitudinally now consumes (Wave 233).
    CenteredVertically is the next unused first-class leftover
    (AIDL Centered vertical midplane alias of VerticallyCentered;
    same ``+Y`` midplane). Authored ``CenteredVertically(plate, bracket)``
    consumes as that one-axis midplane when both operands are
    Assembly / Drawing Solids. A third argument is refused
    (AIDL midplane equality, no size / OFFSET). Sketch /
    mixed / unary CenteredVertically refuse — do not invent
    VerticallyCentered, VerticallyAligned, CenteredHorizontally,
    HorizontallyAligned, LongitudinallyAligned, Centered, Deeper,
    AtBack, AtFront, AtBottom, AtTop, AtLeft, AtRight,
    LengthDifference, Orthogonal, Symmetric, or Hole Diameter. A
    two-point pair does not invent an XY hinge. Kenforma emit
    stays Centered / Deeper — ``CenteredVertically`` is not
    invented. AlignedHorizontally is not invented from emit.
    AlignedVertically is not invented from emit.
    AlignedLongitudinally is not invented from emit.
    CenteredLongitudinally is not invented from emit. One-axis
    midplanes stay unemitted. Spotface is not a ``Part.hole``
    kind. Assembly Hole stays skipped (not a mate). Decision 9
    superseded — booleans already shipped; do not rework Union /
    Difference / Intersection. DualBrep / CADFS parked. Not a
    redo of 5546a9de / c7b8de75 / 8cd65f26 / #1481
    CenteredHorizontally / LongitudinallyAligned /
    VerticallyAligned / HorizontallyAligned. No AABB invent.
    """

    def test_assembly_from_aidl_reconstructs_centered_vertically_as_y_midplane(self):
        """CenteredVertically(plate, bracket) mates plate +Y to bracket +Y."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(CenteredVertically(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        mate = asm.mates[0]
        assert mate.kind.name == 'MIDPLANE'
        assert mate.entity_a.name == '+Y'
        assert mate.entity_b.name == '+Y'
        assert mate.entity_a.instance.name == 'plate'
        assert mate.entity_b.instance.name == 'bracket'

    def test_centered_vertically_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(CenteredVertically(plate, bracket))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any('unknown constructor' in w for w in result.warnings)
        assert result.translations['plate'][1] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['bracket'][1] == pytest.approx(0.0, abs=1e-9)

    def test_centered_vertically_moves_the_free_instance(self):
        """Authored CenteredVertically is +Y midplane — X and Z are not invented."""
        from kenforma.assembly.solver import solve_assembly

        src = _two_solids()[0]
        plate = src.instances[1]
        plate.translate(2.0 * inch, 3.0 * inch, 1.0 * inch)
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(CenteredVertically(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        assert not any('emit-only' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert len(asm.mates) == 1
        assert {m.entity_a.name for m in asm.mates} == {'+Y'}
        assert solve_assembly(asm).converged
        assert asm.instances[1].transform[1, 3] == pytest.approx(0.0, abs=1e-3)
        assert asm.instances[1].transform[1, 3] != pytest.approx(
            3.0 * INCH_SI, abs=1e-4)
        assert asm.instances[1].transform[0, 3] == pytest.approx(
            2.0 * INCH_SI, abs=1e-6)
        assert asm.instances[1].transform[2, 3] == pytest.approx(
            1.0 * INCH_SI, abs=1e-6)
        assert plate.transform[0, 3] == pytest.approx(2.0 * INCH_SI)
        assert plate.transform[1, 3] == pytest.approx(3.0 * INCH_SI)
        assert plate.transform[2, 3] == pytest.approx(1.0 * INCH_SI)

    def test_drawing_child_centered_vertically_consumes(self):
        """Drawing-child Assembly CenteredVertically flatten stays beside the leftover."""
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(CenteredVertically(plate, bracket))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'CenteredVertically' in w and 'emit-only' in w
            for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        assert result.translations['plate'][1] == pytest.approx(0.0, abs=1e-6)

    def test_empty_drawing_root_hole_still_skips_beside_centered_vertically(self):
        """#1321 empty Drawing-root Hole still skips; CenteredVertically is not a fake bore."""
        result = solve_aidl(
            'Drawing("sheet")\n'
            'h = Hole("h")\n'
        )
        assert result.converged
        assert any(
            'Hole' in w and 'skips' in w for w in result.warnings)
        refused = solve_aidl(_centered_vertically_sketch_refuse())
        assert any(
            'CenteredVertically' in w and 'no AABB invent' in w
            for w in refused.warnings)

    def test_part_hole_emit_stays_circle_not_centered_vertically(self):
        """Kenforma Part.hole emit does not invent CenteredVertically or spotface."""
        text = emit_aidl(_plate_with_hole())
        assert 'CenteredVertically' not in text
        assert 'AlignedHorizontally' not in text
        assert 'VerticallyCentered' not in text
        assert 'VerticallyAligned' not in text
        assert 'CenteredHorizontally' not in text
        assert 'LongitudinallyAligned' not in text
        assert 'AtBack' not in text
        assert 'AtFront' not in text
        assert 'LengthDifference' not in text
        assert 'Orthogonal' not in text
        assert 'spotface' not in text
        assert 'AddConstraint(Diameter(Hole1_circ, 9.0 * mm))\n' in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()

class TestAidlAlignedHorizontallyHonesty:
    """Named AlignedHorizontally consume or honest refuse — no AABB invent.

    Wave 230 leftover after 18e3e2b8 CenteredVertically: walking
    unused deGravity/aidl constructors after the AtBack / AtFront /
    AtBottom / AtTop / AtLeft / AtRight / HorizontallyAligned /
    VerticallyAligned / LongitudinallyAligned /
    CenteredHorizontally / CenteredVertically walk closed,
    FullyBehind / FullyInFront / ForwardOf already consume or
    honest-refuse. TransverselyAligned is not a first-class leftover
    (not in deGravity/aidl compositional library). AlignedVertically
    now consumes (Wave 231). AlignedLongitudinally now consumes
    (Wave 232). CenteredLongitudinally now consumes
    (Wave 233).
    AlignedHorizontally is the next unused first-class leftover
    (AIDL Aligned horizontal midplane word-order alias of
    HorizontallyAligned; same ``+X`` midplane). Authored
    ``AlignedHorizontally(plate, bracket)`` consumes as that
    one-axis midplane when both operands are Assembly / Drawing
    Solids. A third argument is refused (AIDL midplane equality,
    no size / OFFSET). Sketch / mixed / unary AlignedHorizontally
    refuse — do not invent HorizontallyAligned, HorizontallyCentered,
    CenteredHorizontally, CenteredVertically, VerticallyAligned,
    LongitudinallyAligned, Centered, Wider, AtBack, AtFront,
    AtBottom, AtTop, AtLeft, AtRight, LengthDifference, Orthogonal,
    Symmetric, or Hole Diameter. A two-point pair does not invent
    an XY hinge. Kenforma emit stays Centered / Wider —
    ``AlignedHorizontally`` is not invented. AlignedVertically is
    not invented from emit. AlignedLongitudinally is not
    invented from emit. CenteredLongitudinally is not
    invented from emit.
    One-axis midplanes stay unemitted. Spotface is
    not a ``Part.hole`` kind. Assembly Hole stays skipped (not a
    mate). Decision 9 superseded — booleans already shipped; do
    not rework Union / Difference / Intersection. DualBrep /
    CADFS parked. Not a redo of 18e3e2b8 / 5546a9de / c7b8de75 /
    8cd65f26 / #1481 CenteredVertically / CenteredHorizontally /
    LongitudinallyAligned / VerticallyAligned /
    HorizontallyAligned. No AABB invent.
    """

    def test_assembly_from_aidl_reconstructs_aligned_horizontally_as_x_midplane(self):
        """AlignedHorizontally(plate, bracket) mates plate +X to bracket +X."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(AlignedHorizontally(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        mate = asm.mates[0]
        assert mate.kind.name == 'MIDPLANE'
        assert mate.entity_a.name == '+X'
        assert mate.entity_b.name == '+X'
        assert mate.entity_a.instance.name == 'plate'
        assert mate.entity_b.instance.name == 'bracket'

    def test_aligned_horizontally_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(AlignedHorizontally(plate, bracket))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any('unknown constructor' in w for w in result.warnings)
        assert result.translations['plate'][0] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['bracket'][0] == pytest.approx(0.0, abs=1e-9)

    def test_aligned_horizontally_moves_the_free_instance(self):
        """Authored AlignedHorizontally is +X midplane — Z is not invented."""
        from kenforma.assembly.solver import solve_assembly

        src = _two_solids()[0]
        plate = src.instances[1]
        plate.translate(2.0 * inch, 0.0 * inch, 3.0 * inch)
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(AlignedHorizontally(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        assert not any('emit-only' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert len(asm.mates) == 1
        assert {m.entity_a.name for m in asm.mates} == {'+X'}
        assert solve_assembly(asm).converged
        assert asm.instances[1].transform[0, 3] == pytest.approx(0.0, abs=1e-3)
        assert asm.instances[1].transform[0, 3] != pytest.approx(
            2.0 * INCH_SI, abs=1e-4)
        assert asm.instances[1].transform[2, 3] == pytest.approx(
            3.0 * INCH_SI, abs=1e-6)
        assert plate.transform[0, 3] == pytest.approx(2.0 * INCH_SI)
        assert plate.transform[2, 3] == pytest.approx(3.0 * INCH_SI)

    def test_drawing_child_aligned_horizontally_consumes(self):
        """Drawing-child Assembly AlignedHorizontally flatten stays beside the leftover."""
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(AlignedHorizontally(plate, bracket))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'AlignedHorizontally' in w and 'emit-only' in w
            for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        assert result.translations['plate'][0] == pytest.approx(0.0, abs=1e-6)

    def test_sketch_centered_vertically_and_aligned_horizontally_refuses_are_not_one_skip(self):
        """Sketch CenteredVertically refuse and AlignedHorizontally refuse are not one skip."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((2.0 * inch, 0.0 * inch))\n'
            'D = Point((2.0 * inch, 1.0 * inch), fixed=True)\n'
            'AddConstraint(CenteredVertically(A, B))\n'
            'AddConstraint(AlignedHorizontally(C, D))\n'
        )
        result = solve_aidl(text)
        assert any(
            'sketch AlignedHorizontally is not a residual' in w
            and 'no AABB invent' in w
            for w in result.warnings)
        assert any(
            'sketch CenteredVertically is not a residual' in w
            and 'no AABB invent' in w
            for w in result.warnings)
        assert not any(
            'sketch AlignedHorizontally is not a residual' in w
            and 'sketch CenteredVertically is not a residual' in w
            for w in result.warnings)

    def test_empty_drawing_root_hole_still_skips_beside_aligned_horizontally(self):
        """#1321 empty Drawing-root Hole still skips; AlignedHorizontally is not a fake bore."""
        result = solve_aidl(
            'Drawing("sheet")\n'
            'h = Hole("h")\n'
        )
        assert result.converged
        assert any(
            'Hole' in w and 'skips' in w for w in result.warnings)
        refused = solve_aidl(_aligned_horizontally_sketch_refuse())
        assert any(
            'AlignedHorizontally' in w and 'no AABB invent' in w
            for w in refused.warnings)

    def test_part_hole_emit_stays_circle_not_aligned_horizontally(self):
        """Kenforma Part.hole emit does not invent AlignedHorizontally or spotface."""
        text = emit_aidl(_plate_with_hole())
        assert 'AlignedHorizontally' not in text
        assert 'AlignedVertically' not in text
        assert 'HorizontallyAligned' not in text
        assert 'HorizontallyCentered' not in text
        assert 'CenteredHorizontally' not in text
        assert 'CenteredVertically' not in text
        assert 'LongitudinallyAligned' not in text
        assert 'AtBack' not in text
        assert 'AtFront' not in text
        assert 'LengthDifference' not in text
        assert 'Orthogonal' not in text
        assert 'spotface' not in text
        assert 'AddConstraint(Diameter(Hole1_circ, 9.0 * mm))\n' in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()

class TestAidlAlignedVerticallyHonesty:
    """Named AlignedVertically consume or honest refuse — no AABB invent.

    Wave 231 leftover after c3827ee2 AlignedHorizontally: walking
    unused deGravity/aidl constructors after the AtBack / AtFront /
    AtBottom / AtTop / AtLeft / AtRight / HorizontallyAligned /
    VerticallyAligned / LongitudinallyAligned /
    CenteredHorizontally / CenteredVertically /
    AlignedHorizontally walk closed,
    FullyBehind / FullyInFront / ForwardOf already consume or
    honest-refuse. TransverselyAligned is not a first-class leftover
    (not in deGravity/aidl compositional library). AlignedLongitudinally
    now consumes (Wave 232). CenteredLongitudinally now consumes
    (Wave 233).
    AlignedVertically is the next unused first-class leftover
    (AIDL Aligned vertical midplane word-order alias of
    VerticallyAligned; same ``+Y`` midplane). Authored
    ``AlignedVertically(plate, bracket)`` consumes as that
    one-axis midplane when both operands are Assembly / Drawing
    Solids. A third argument is refused (AIDL midplane equality,
    no size / OFFSET). Sketch / mixed / unary AlignedVertically
    refuse — do not invent VerticallyAligned, VerticallyCentered,
    CenteredVertically, AlignedHorizontally, HorizontallyAligned,
    LongitudinallyAligned, Centered, Deeper, AtBack, AtFront,
    AtBottom, AtTop, AtLeft, AtRight, LengthDifference, Orthogonal,
    Symmetric, or Hole Diameter. A two-point pair does not invent
    an XY hinge. Kenforma emit stays Centered / Deeper —
    ``AlignedVertically`` is not invented. AlignedLongitudinally is
    not invented from emit. CenteredLongitudinally is
    not invented from emit. One-axis midplanes stay unemitted. Spotface is
    not a ``Part.hole`` kind. Assembly Hole stays skipped (not a
    mate). Decision 9 superseded — booleans already shipped; do
    not rework Union / Difference / Intersection. DualBrep /
    CADFS parked. Not a redo of c3827ee2 / 18e3e2b8 / 5546a9de /
    c7b8de75 / 8cd65f26 / #1481 AlignedHorizontally /
    CenteredVertically / CenteredHorizontally /
    LongitudinallyAligned / VerticallyAligned /
    HorizontallyAligned. No AABB invent.
    """

    def test_assembly_from_aidl_reconstructs_aligned_vertically_as_y_midplane(self):
        """AlignedVertically(plate, bracket) mates plate +Y to bracket +Y."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(AlignedVertically(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        mate = asm.mates[0]
        assert mate.kind.name == 'MIDPLANE'
        assert mate.entity_a.name == '+Y'
        assert mate.entity_b.name == '+Y'
        assert mate.entity_a.instance.name == 'plate'
        assert mate.entity_b.instance.name == 'bracket'

    def test_aligned_vertically_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(AlignedVertically(plate, bracket))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any('unknown constructor' in w for w in result.warnings)
        assert result.translations['plate'][1] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['bracket'][1] == pytest.approx(0.0, abs=1e-9)

    def test_aligned_vertically_moves_the_free_instance(self):
        """Authored AlignedVertically is +Y midplane — X and Z are not invented."""
        from kenforma.assembly.solver import solve_assembly

        src = _two_solids()[0]
        plate = src.instances[1]
        plate.translate(2.0 * inch, 3.0 * inch, 1.0 * inch)
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(AlignedVertically(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        assert not any('emit-only' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert len(asm.mates) == 1
        assert {m.entity_a.name for m in asm.mates} == {'+Y'}
        assert solve_assembly(asm).converged
        assert asm.instances[1].transform[1, 3] == pytest.approx(0.0, abs=1e-3)
        assert asm.instances[1].transform[1, 3] != pytest.approx(
            3.0 * INCH_SI, abs=1e-4)
        assert asm.instances[1].transform[0, 3] == pytest.approx(
            2.0 * INCH_SI, abs=1e-6)
        assert asm.instances[1].transform[2, 3] == pytest.approx(
            1.0 * INCH_SI, abs=1e-6)
        assert plate.transform[0, 3] == pytest.approx(2.0 * INCH_SI)
        assert plate.transform[1, 3] == pytest.approx(3.0 * INCH_SI)
        assert plate.transform[2, 3] == pytest.approx(1.0 * INCH_SI)

    def test_two_arg_aligned_vertically_stays_midplane_not_invented_gap(self):
        """Missing third argument is midplane — consume does not invent a gap."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(AlignedVertically(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        assert asm.mates[0].kind.name == 'MIDPLANE'
        assert float(getattr(asm.mates[0], 'offset_si', 0.0) or 0.0) == pytest.approx(0.0)

    def test_drawing_child_aligned_vertically_consumes(self):
        """Drawing-child Assembly AlignedVertically flatten stays beside the leftover."""
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(AlignedVertically(plate, bracket))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'AlignedVertically' in w and 'emit-only' in w
            for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        assert result.translations['plate'][1] == pytest.approx(0.0, abs=1e-6)

    def test_sketch_point_aligned_vertically_is_refused_geometry_unchanged(self):
        """Sketch XY has no AlignedVertically residual — do not invent a hinge."""
        result = solve_aidl(_aligned_vertically_sketch_refuse())
        assert any(
            'sketch AlignedVertically is not a residual' in w
            and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        assert not any(
            'sketch VerticallyAligned is not a residual' in w
            for w in result.warnings)
        assert not any(
            'sketch VerticallyCentered is not a residual' in w
            for w in result.warnings)
        assert not any(
            'sketch Above' in w
            for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)

    def test_empty_drawing_root_hole_still_skips_beside_aligned_vertically(self):
        """#1321 empty Drawing-root Hole still skips; AlignedVertically is not a fake bore."""
        result = solve_aidl(
            'Drawing("sheet")\n'
            'h = Hole("h")\n'
        )
        assert result.converged
        assert any(
            'Hole' in w and 'skips' in w for w in result.warnings)
        refused = solve_aidl(_aligned_vertically_sketch_refuse())
        assert any(
            'AlignedVertically' in w and 'no AABB invent' in w
            for w in refused.warnings)

    def test_part_hole_emit_stays_circle_not_aligned_vertically(self):
        """Kenforma Part.hole emit does not invent AlignedVertically or spotface."""
        text = emit_aidl(_plate_with_hole())
        assert 'AlignedVertically' not in text
        assert 'AlignedLongitudinally' not in text
        assert 'CenteredLongitudinally' not in text
        assert 'AlignedHorizontally' not in text
        assert 'VerticallyAligned' not in text
        assert 'VerticallyCentered' not in text
        assert 'CenteredVertically' not in text
        assert 'LongitudinallyAligned' not in text
        assert 'AtBack' not in text
        assert 'AtFront' not in text
        assert 'LengthDifference' not in text
        assert 'Orthogonal' not in text
        assert 'spotface' not in text
        assert 'AddConstraint(Diameter(Hole1_circ, 9.0 * mm))\n' in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()

class TestAidlAlignedLongitudinallyHonesty:
    """Named AlignedLongitudinally consume or honest refuse — no AABB invent.

    Wave 232 leftover after fe8e9db5 AlignedVertically: walking
    unused deGravity/aidl constructors after the AtBack / AtFront /
    AtBottom / AtTop / AtLeft / AtRight / HorizontallyAligned /
    VerticallyAligned / LongitudinallyAligned /
    CenteredHorizontally / CenteredVertically /
    AlignedHorizontally / AlignedVertically walk closed,
    FullyBehind / FullyInFront / ForwardOf already consume or
    honest-refuse. TransverselyAligned is not a first-class leftover
    (not in deGravity/aidl compositional library). CenteredLongitudinally
    now consumes (Wave 233).
    AlignedLongitudinally is the next unused first-class leftover
    (AIDL Aligned longitudinal midplane word-order alias of
    LongitudinallyAligned; same ``+Z`` midplane). Authored
    ``AlignedLongitudinally(plate, bracket)`` consumes as that
    one-axis midplane when both operands are Assembly / Drawing
    Solids. A third argument is refused (AIDL midplane equality,
    no size / OFFSET). Sketch / mixed / unary AlignedLongitudinally
    refuse — do not invent LongitudinallyAligned, LongitudinallyCentered,
    AlignedVertically, AlignedHorizontally, VerticallyAligned,
    HorizontallyAligned, Centered, Taller, AtBack, AtFront,
    AtBottom, AtTop, AtLeft, AtRight, LengthDifference, Orthogonal,
    Symmetric, or Hole Diameter. A two-point pair does not invent
    an XY hinge. Kenforma emit stays Centered / Taller —
    ``AlignedLongitudinally`` is not invented. CenteredLongitudinally is
    not invented from emit. One-axis midplanes stay unemitted. Spotface is
    not a ``Part.hole`` kind. Assembly Hole stays skipped (not a
    mate). Decision 9 superseded — booleans already shipped; do
    not rework Union / Difference / Intersection. DualBrep /
    CADFS parked. Not a redo of fe8e9db5 / c3827ee2 / 18e3e2b8 /
    5546a9de / c7b8de75 / 8cd65f26 / #1481 AlignedVertically /
    AlignedHorizontally / CenteredVertically / CenteredHorizontally /
    LongitudinallyAligned / VerticallyAligned /
    HorizontallyAligned. No AABB invent.
    """

    def test_assembly_from_aidl_reconstructs_aligned_longitudinally_as_z_midplane(self):
        """AlignedLongitudinally(plate, bracket) mates plate +Z to bracket +Z."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(AlignedLongitudinally(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        mate = asm.mates[0]
        assert mate.kind.name == 'MIDPLANE'
        assert mate.entity_a.name == '+Z'
        assert mate.entity_b.name == '+Z'
        assert mate.entity_a.instance.name == 'plate'
        assert mate.entity_b.instance.name == 'bracket'

    def test_aligned_longitudinally_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(AlignedLongitudinally(plate, bracket))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any('unknown constructor' in w for w in result.warnings)
        assert result.translations['plate'][2] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['bracket'][2] == pytest.approx(0.0, abs=1e-9)

    def test_aligned_longitudinally_moves_the_free_instance(self):
        """Authored AlignedLongitudinally is +Z midplane — X and Y are not invented."""
        from kenforma.assembly.solver import solve_assembly

        src = _two_solids()[0]
        plate = src.instances[1]
        plate.translate(2.0 * inch, 3.0 * inch, 1.0 * inch)
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(AlignedLongitudinally(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        assert not any('emit-only' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert len(asm.mates) == 1
        assert {m.entity_a.name for m in asm.mates} == {'+Z'}
        assert solve_assembly(asm).converged
        assert asm.instances[1].transform[2, 3] == pytest.approx(0.0, abs=1e-3)
        assert asm.instances[1].transform[2, 3] != pytest.approx(
            1.0 * INCH_SI, abs=1e-4)
        assert asm.instances[1].transform[0, 3] == pytest.approx(
            2.0 * INCH_SI, abs=1e-6)
        assert asm.instances[1].transform[1, 3] == pytest.approx(
            3.0 * INCH_SI, abs=1e-6)
        assert plate.transform[0, 3] == pytest.approx(2.0 * INCH_SI)
        assert plate.transform[1, 3] == pytest.approx(3.0 * INCH_SI)
        assert plate.transform[2, 3] == pytest.approx(1.0 * INCH_SI)

    def test_drawing_child_aligned_longitudinally_consumes(self):
        """Drawing-child Assembly AlignedLongitudinally flatten stays beside the leftover."""
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(AlignedLongitudinally(plate, bracket))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'AlignedLongitudinally' in w and 'emit-only' in w
            for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        assert result.translations['plate'][2] == pytest.approx(0.0, abs=1e-6)

    def test_sketch_longitudinally_aligned_and_aligned_longitudinally_refuses_are_not_one_skip(self):
        """Sketch LongitudinallyAligned refuse and AlignedLongitudinally refuse are not one skip."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((2.0 * inch, 0.0 * inch))\n'
            'D = Point((2.0 * inch, 1.0 * inch), fixed=True)\n'
            'AddConstraint(LongitudinallyAligned(A, B))\n'
            'AddConstraint(AlignedLongitudinally(C, D))\n'
        )
        result = solve_aidl(text)
        assert any(
            'sketch AlignedLongitudinally is not a residual' in w
            and 'no AABB invent' in w
            for w in result.warnings)
        assert any(
            'sketch LongitudinallyAligned is not a residual' in w
            and 'no AABB invent' in w
            for w in result.warnings)
        assert not any(
            'sketch AlignedLongitudinally is not a residual' in w
            and 'sketch LongitudinallyAligned is not a residual' in w
            for w in result.warnings)

    def test_empty_drawing_root_hole_still_skips_beside_aligned_longitudinally(self):
        """#1321 empty Drawing-root Hole still skips; AlignedLongitudinally is not a fake bore."""
        result = solve_aidl(
            'Drawing("sheet")\n'
            'h = Hole("h")\n'
        )
        assert result.converged
        assert any(
            'Hole' in w and 'skips' in w for w in result.warnings)
        refused = solve_aidl(_aligned_longitudinally_sketch_refuse())
        assert any(
            'AlignedLongitudinally' in w and 'no AABB invent' in w
            for w in refused.warnings)

    def test_part_hole_emit_stays_circle_not_aligned_longitudinally(self):
        """Kenforma Part.hole emit does not invent AlignedLongitudinally or spotface."""
        text = emit_aidl(_plate_with_hole())
        assert 'AlignedLongitudinally' not in text
        assert 'CenteredLongitudinally' not in text
        assert 'AlignedVertically' not in text
        assert 'AlignedHorizontally' not in text
        assert 'LongitudinallyAligned' not in text
        assert 'LongitudinallyCentered' not in text
        assert 'VerticallyAligned' not in text
        assert 'AtBack' not in text
        assert 'AtFront' not in text
        assert 'LengthDifference' not in text
        assert 'Orthogonal' not in text
        assert 'spotface' not in text
        assert 'AddConstraint(Diameter(Hole1_circ, 9.0 * mm))\n' in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()

class TestAidlCenteredLongitudinallyHonesty:
    """Named CenteredLongitudinally consume or honest refuse — no AABB invent.

    Wave 233 leftover after 26de2073 AlignedLongitudinally: walking
    unused deGravity/aidl constructors after the AtBack / AtFront /
    AtBottom / AtTop / AtLeft / AtRight / HorizontallyAligned /
    VerticallyAligned / LongitudinallyAligned /
    CenteredHorizontally / CenteredVertically /
    AlignedHorizontally / AlignedVertically /
    AlignedLongitudinally walk closed,
    FullyBehind / FullyInFront / ForwardOf already consume or
    honest-refuse. TransverselyAligned is not a first-class leftover
    (not in deGravity/aidl compositional library). The deGravity
    Centered template walk is closed after this leftover.
    CenteredLongitudinally is the next unused first-class leftover
    (AIDL Centered longitudinal midplane alias of
    LongitudinallyCentered; same ``+Z`` midplane). Authored
    ``CenteredLongitudinally(plate, bracket)`` consumes as that
    one-axis midplane when both operands are Assembly / Drawing
    Solids. A third argument is refused (AIDL midplane equality,
    no size / OFFSET). Sketch / mixed / unary CenteredLongitudinally
    refuse — do not invent LongitudinallyAligned, LongitudinallyCentered,
    AlignedLongitudinally, AlignedVertically, AlignedHorizontally,
    VerticallyAligned, HorizontallyAligned, Centered, Taller, AtBack, AtFront,
    AtBottom, AtTop, AtLeft, AtRight, LengthDifference, Orthogonal,
    Symmetric, or Hole Diameter. A two-point pair does not invent
    an XY hinge. Kenforma emit stays Centered / Taller —
    ``CenteredLongitudinally`` is not invented. AlignedLongitudinally is
    not invented from emit. One-axis midplanes stay unemitted. Spotface is
    not a ``Part.hole`` kind. Assembly Hole stays skipped (not a
    mate). Decision 9 superseded — booleans already shipped; do
    not rework Union / Difference / Intersection. DualBrep /
    CADFS parked. Not a redo of 26de2073 / fe8e9db5 / c3827ee2 /
    18e3e2b8 / 5546a9de / c7b8de75 / 8cd65f26 / #1481
    AlignedLongitudinally / AlignedVertically / AlignedHorizontally /
    CenteredVertically / CenteredHorizontally / LongitudinallyAligned /
    VerticallyAligned / HorizontallyAligned. No AABB invent.
    """

    def test_assembly_from_aidl_reconstructs_centered_longitudinally_as_z_midplane(self):
        """CenteredLongitudinally(plate, bracket) mates plate +Z to bracket +Z."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(CenteredLongitudinally(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        mate = asm.mates[0]
        assert mate.kind.name == 'MIDPLANE'
        assert mate.entity_a.name == '+Z'
        assert mate.entity_b.name == '+Z'
        assert mate.entity_a.instance.name == 'plate'
        assert mate.entity_b.instance.name == 'bracket'

    def test_centered_longitudinally_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(CenteredLongitudinally(plate, bracket))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any('unknown constructor' in w for w in result.warnings)
        assert result.translations['plate'][2] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['bracket'][2] == pytest.approx(0.0, abs=1e-9)

    def test_centered_longitudinally_moves_the_free_instance(self):
        """Authored CenteredLongitudinally is +Z midplane — X and Y are not invented."""
        from kenforma.assembly.solver import solve_assembly

        src = _two_solids()[0]
        plate = src.instances[1]
        plate.translate(2.0 * inch, 3.0 * inch, 1.0 * inch)
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(CenteredLongitudinally(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        assert not any('emit-only' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert len(asm.mates) == 1
        assert {m.entity_a.name for m in asm.mates} == {'+Z'}
        assert solve_assembly(asm).converged
        assert asm.instances[1].transform[2, 3] == pytest.approx(0.0, abs=1e-3)
        assert asm.instances[1].transform[2, 3] != pytest.approx(
            1.0 * INCH_SI, abs=1e-4)
        assert asm.instances[1].transform[0, 3] == pytest.approx(
            2.0 * INCH_SI, abs=1e-6)
        assert asm.instances[1].transform[1, 3] == pytest.approx(
            3.0 * INCH_SI, abs=1e-6)
        assert plate.transform[0, 3] == pytest.approx(2.0 * INCH_SI)
        assert plate.transform[1, 3] == pytest.approx(3.0 * INCH_SI)
        assert plate.transform[2, 3] == pytest.approx(1.0 * INCH_SI)

    def test_drawing_child_centered_longitudinally_consumes(self):
        """Drawing-child Assembly CenteredLongitudinally flatten stays beside the leftover."""
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(CenteredLongitudinally(plate, bracket))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'CenteredLongitudinally' in w and 'emit-only' in w
            for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        assert result.translations['plate'][2] == pytest.approx(0.0, abs=1e-6)

    def test_sketch_aligned_vertically_and_centered_longitudinally_refuses_are_not_one_skip(self):
        """Sketch AlignedVertically refuse and CenteredLongitudinally refuse are not one skip."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((2.0 * inch, 0.0 * inch))\n'
            'D = Point((2.0 * inch, 1.0 * inch), fixed=True)\n'
            'AddConstraint(AlignedVertically(A, B))\n'
            'AddConstraint(CenteredLongitudinally(C, D))\n'
        )
        result = solve_aidl(text)
        assert any(
            'sketch CenteredLongitudinally is not a residual' in w
            and 'no AABB invent' in w
            for w in result.warnings)
        assert any(
            'sketch AlignedVertically is not a residual' in w
            and 'no AABB invent' in w
            for w in result.warnings)
        assert not any(
            'sketch CenteredLongitudinally is not a residual' in w
            and 'sketch AlignedVertically is not a residual' in w
            for w in result.warnings)

    def test_empty_drawing_root_hole_still_skips_beside_centered_longitudinally(self):
        """#1321 empty Drawing-root Hole still skips; CenteredLongitudinally is not a fake bore."""
        result = solve_aidl(
            'Drawing("sheet")\n'
            'h = Hole("h")\n'
        )
        assert result.converged
        assert any(
            'Hole' in w and 'skips' in w for w in result.warnings)
        refused = solve_aidl(_centered_longitudinally_sketch_refuse())
        assert any(
            'CenteredLongitudinally' in w and 'no AABB invent' in w
            for w in refused.warnings)

    def test_part_hole_emit_stays_circle_not_centered_longitudinally(self):
        """Kenforma Part.hole emit does not invent CenteredLongitudinally or spotface."""
        text = emit_aidl(_plate_with_hole())
        assert 'CenteredLongitudinally' not in text
        assert 'AlignedLongitudinally' not in text
        assert 'AlignedVertically' not in text
        assert 'AlignedHorizontally' not in text
        assert 'LongitudinallyAligned' not in text
        assert 'LongitudinallyCentered' not in text
        assert 'VerticallyAligned' not in text
        assert 'AtBack' not in text
        assert 'AtFront' not in text
        assert 'LengthDifference' not in text
        assert 'Orthogonal' not in text
        assert 'spotface' not in text
        assert 'AddConstraint(Diameter(Hole1_circ, 9.0 * mm))\n' in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()

class TestAidlCenteredWithHonesty:
    """Named CenteredWith consume or honest refuse — no AABB invent.

    Wave 234 leftover after eb0ac2a4 CenteredLongitudinally: walking
    unused deGravity/aidl constructors after the AtBack / AtFront /
    AtBottom / AtTop / AtLeft / AtRight / HorizontallyAligned /
    VerticallyAligned / LongitudinallyAligned /
    CenteredHorizontally / CenteredVertically /
    AlignedHorizontally / AlignedVertically /
    AlignedLongitudinally / CenteredLongitudinally walk closed,
    FullyBehind / FullyInFront / ForwardOf already consume or
    honest-refuse. TransverselyAligned is not a first-class leftover
    (not in deGravity/aidl compositional library). The deGravity
    one-axis Centered template walk is closed after
    CenteredLongitudinally. CenteredWith is the next unused
    first-class leftover (AIDL Centered planar combo alias of
    Centered; same ``+X``/``+Z`` midplanes). Authored
    ``CenteredWith(plate, bracket)`` consumes as those planar
    midplanes when both operands are Assembly / Drawing
    Solids. A third argument is refused (AIDL midplane equality,
    no size / OFFSET). Sketch / mixed / unary CenteredWith
    refuse — do not invent Centered, CenteredLongitudinally,
    LongitudinallyAligned, LongitudinallyCentered,
    AlignedLongitudinally, AlignedVertically, AlignedHorizontally,
    VerticallyAligned, HorizontallyAligned, Taller, AtBack, AtFront,
    AtBottom, AtTop, AtLeft, AtRight, LengthDifference, Orthogonal,
    Symmetric, or Hole Diameter. A two-point pair does not invent
    an XY hinge. Kenforma emit stays Centered / Taller —
    ``CenteredWith`` is not invented. CenteredLongitudinally is
    not invented from emit. One-axis midplanes stay unemitted.
    Spotface is not a ``Part.hole`` kind. Assembly Hole stays
    skipped (not a mate). Decision 9 superseded — booleans already
    shipped; do not rework Union / Difference / Intersection.
    DualBrep / CADFS parked. Not a redo of eb0ac2a4 / 26de2073 /
    fe8e9db5 / c3827ee2 / 18e3e2b8 / 5546a9de / c7b8de75 /
    8cd65f26 / #1481 CenteredLongitudinally / AlignedLongitudinally /
    AlignedVertically / AlignedHorizontally / CenteredVertically /
    CenteredHorizontally / LongitudinallyAligned / VerticallyAligned /
    HorizontallyAligned. No AABB invent. STATUS/ROADMAP list no
    Issue — do not invent Issues.
    """

    def test_assembly_from_aidl_reconstructs_centered_with_as_xz_midplanes(self):
        """CenteredWith(plate, bracket) mates plate +X/+Z to bracket +X/+Z."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(CenteredWith(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 2
        assert {m.kind.name for m in asm.mates} == {'MIDPLANE'}
        assert {m.entity_a.name for m in asm.mates} == {'+X', '+Z'}
        assert {m.entity_b.name for m in asm.mates} == {'+X', '+Z'}
        assert all(m.entity_a.instance.name == 'plate' for m in asm.mates)
        assert all(m.entity_b.instance.name == 'bracket' for m in asm.mates)

    def test_centered_with_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(CenteredWith(plate, bracket))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any('unknown constructor' in w for w in result.warnings)
        assert result.translations['plate'][0] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['plate'][2] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['bracket'][0] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['bracket'][2] == pytest.approx(0.0, abs=1e-9)

    def test_centered_with_moves_the_free_instance(self):
        """Authored CenteredWith is +X/+Z midplanes — Y is not invented."""
        from kenforma.assembly.solver import solve_assembly

        src = _two_solids()[0]
        plate = src.instances[1]
        plate.translate(2.0 * inch, 3.0 * inch, 1.0 * inch)
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(CenteredWith(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        assert not any('emit-only' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert len(asm.mates) == 2
        assert {m.entity_a.name for m in asm.mates} == {'+X', '+Z'}
        assert solve_assembly(asm).converged
        assert asm.instances[1].transform[0, 3] == pytest.approx(0.0, abs=1e-3)
        assert asm.instances[1].transform[2, 3] == pytest.approx(0.0, abs=1e-3)
        assert asm.instances[1].transform[0, 3] != pytest.approx(
            2.0 * INCH_SI, abs=1e-4)
        assert asm.instances[1].transform[2, 3] != pytest.approx(
            1.0 * INCH_SI, abs=1e-4)
        assert asm.instances[1].transform[1, 3] != pytest.approx(0.0, abs=1e-3)
        assert asm.instances[1].transform[1, 3] == pytest.approx(
            3.0 * INCH_SI, abs=1e-5)
        assert plate.transform[0, 3] == pytest.approx(2.0 * INCH_SI)
        assert plate.transform[1, 3] == pytest.approx(3.0 * INCH_SI)
        assert plate.transform[2, 3] == pytest.approx(1.0 * INCH_SI)

    def test_drawing_child_centered_with_consumes(self):
        """Drawing-child Assembly CenteredWith flatten stays beside the leftover."""
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(CenteredWith(plate, bracket))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'CenteredWith' in w and 'emit-only' in w
            for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        assert result.translations['plate'][0] == pytest.approx(0.0, abs=1e-6)
        assert result.translations['plate'][2] == pytest.approx(0.0, abs=1e-6)

    def test_empty_drawing_root_hole_still_skips_beside_centered_with(self):
        """#1321 empty Drawing-root Hole still skips; CenteredWith is not a fake bore."""
        result = solve_aidl(
            'Drawing("sheet")\n'
            'h = Hole("h")\n'
        )
        assert result.converged
        assert any(
            'Hole' in w and 'skips' in w for w in result.warnings)
        refused = solve_aidl(_centered_with_sketch_refuse())
        assert any(
            'CenteredWith' in w and 'no AABB invent' in w
            for w in refused.warnings)

    def test_part_hole_emit_stays_circle_not_centered_with(self):
        """Kenforma Part.hole emit does not invent CenteredWith or spotface."""
        text = emit_aidl(_plate_with_hole())
        assert 'CenteredWith' not in text
        assert 'CenteredLongitudinally' not in text
        assert 'AlignedLongitudinally' not in text
        assert 'AlignedVertically' not in text
        assert 'AlignedHorizontally' not in text
        assert 'LongitudinallyAligned' not in text
        assert 'LongitudinallyCentered' not in text
        assert 'VerticallyAligned' not in text
        assert 'AtBack' not in text
        assert 'AtFront' not in text
        assert 'LengthDifference' not in text
        assert 'Orthogonal' not in text
        assert 'spotface' not in text
        assert 'AddConstraint(Diameter(Hole1_circ, 9.0 * mm))\n' in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()

class TestAidlLeftoverSlotHonesty:
    """Empty leftover-slot after CenteredWith — refuse inventing.

    Wave 235 leftover after aaaa29d7 CenteredWith: walking unused
    deGravity/aidl constructors after the AtBack / AtFront /
    AtBottom / AtTop / AtLeft / AtRight / HorizontallyAligned /
    VerticallyAligned / LongitudinallyAligned /
    CenteredHorizontally / CenteredVertically /
    AlignedHorizontally / AlignedVertically /
    AlignedLongitudinally / CenteredLongitudinally /
    CenteredWith walk closed. STATUS/AIDL list no first-class
    leftover name after CenteredWith in the Centered / Aligned /
    Inside / Contains family. TransverselyAligned is not a
    first-class leftover (not in deGravity/aidl compositional
    library). AlignedWith / VerticalCenterAligned /
    HorizontalCenterAligned / InsideWith / ContainsWith are
    not first-class either. Authored invented names stay
    unknown constructors — do not invent consume, mates, or
    sketch residuals. CenteredWith / CenteredLongitudinally /
    AlignedLongitudinally still consume or honest-refuse
    beside the empty slot. Kenforma emit stays Centered /
    Taller — leftover-slot names are not invented. Decision 9
    superseded — booleans already shipped; do not rework
    Union / Difference / Intersection. DualBrep / CADFS
    parked. Not a redo of aaaa29d7 CenteredWith. No AABB
    invent. STATUS/ROADMAP list no Issue — do not invent
    Issues.
    """

    def test_transversely_aligned_stays_unknown_leftover_slot_refuse(self):
        """TransverselyAligned is not first-class — leftover-slot refuse."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(TransverselyAligned(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert any(
            'unknown constructor' in w
            and 'TransverselyAligned' in w
            and 'not a first-class leftover after CenteredWith' in w
            for w in skipped)
        assert asm.mates == []
        emitted = emit_aidl(_centered_from_mates())
        assert 'TransverselyAligned' not in emitted
        assert 'AlignedWith' not in emitted

    def test_vertical_center_aligned_stays_unknown_leftover_slot_refuse(self):
        """VerticalCenterAligned is docs-only — not deGravity first-class."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(VerticalCenterAligned(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert any(
            'unknown constructor' in w
            and 'VerticalCenterAligned' in w
            and 'not a first-class leftover after CenteredWith' in w
            for w in skipped)
        assert asm.mates == []

    def test_horizontal_center_aligned_stays_unknown_leftover_slot_refuse(self):
        """HorizontalCenterAligned is docs-only — not deGravity first-class."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(HorizontalCenterAligned(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert any(
            'unknown constructor' in w
            and 'HorizontalCenterAligned' in w
            and 'not a first-class leftover after CenteredWith' in w
            for w in skipped)
        assert asm.mates == []

    def test_inside_with_stays_unknown_leftover_slot_refuse(self):
        """InsideWith is not an Inside alias — do not invent consume."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(InsideWith(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert any(
            'unknown constructor' in w
            and 'InsideWith' in w
            and 'not a first-class leftover after CenteredWith' in w
            for w in skipped)
        assert asm.mates == []

    def test_contains_with_stays_unknown_leftover_slot_refuse(self):
        """ContainsWith is not a Contains alias — do not invent consume."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(ContainsWith(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert any(
            'unknown constructor' in w
            and 'ContainsWith' in w
            and 'not a first-class leftover after CenteredWith' in w
            for w in skipped)
        assert asm.mates == []

    def test_sketch_aligned_with_stays_unknown_geometry_unchanged(self):
        """Sketch XY has no AlignedWith residual — leftover-slot refuse."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'AddConstraint(AlignedWith(A, B))\n'
        )
        result = solve_aidl(text)
        assert any(
            'unknown constructor' in w
            and 'AlignedWith' in w
            and 'not a first-class leftover after CenteredWith' in w
            for w in result.warnings)
        assert not any(
            'sketch CenteredWith is not a residual' in w
            for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)

    def test_empty_drawing_root_hole_still_skips_beside_leftover_slot(self):
        """#1321 empty Drawing-root Hole still skips; leftover-slot is not a fake bore."""
        result = solve_aidl(
            'Drawing("sheet")\n'
            'h = Hole("h")\n'
        )
        assert result.converged
        assert any(
            'Hole' in w and 'skips' in w for w in result.warnings)
        refused = solve_aidl(
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(AlignedWith(plate, bracket))\n'
        )
        assert any(
            'unknown constructor' in w and 'AlignedWith' in w
            for w in refused.warnings)

    def test_part_hole_emit_stays_circle_not_leftover_slot_name(self):
        """Kenforma Part.hole emit does not invent leftover-slot names."""
        text = emit_aidl(_plate_with_hole())
        assert 'TransverselyAligned' not in text
        assert 'AlignedWith' not in text
        assert 'VerticalCenterAligned' not in text
        assert 'HorizontalCenterAligned' not in text
        assert 'InsideWith' not in text
        assert 'ContainsWith' not in text
        assert 'AddConstraint(Diameter(Hole1_circ, 9.0 * mm))\n' in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()

class TestAidlAbuttingRightHonesty:
    """Named AbuttingRight consume or honest refuse — no AABB invent.

    Wave 236 leftover after d059652c leftover-slot: walking unused
    deGravity/aidl constructors after the AtBack / AtFront /
    AtBottom / AtTop / AtLeft / AtRight / HorizontallyAligned /
    VerticallyAligned / LongitudinallyAligned /
    CenteredHorizontally / CenteredVertically /
    AlignedHorizontally / AlignedVertically /
    AlignedLongitudinally / CenteredLongitudinally /
    CenteredWith / leftover-slot walk closed. STATUS/AIDL
    list no first-class leftover name after CenteredWith in
    the Centered / Aligned / Inside / Contains family.
    TransverselyAligned is not a first-class leftover (not
    in deGravity/aidl compositional library). AbuttingRight
    is the next unused first-class leftover (AIDL Abutting+
    horizontal; same ``+X``/``-X`` as RightOf). Authored
    ``AbuttingRight(right, left)`` consumes as those opposing
    faces when both operands are Assembly / Drawing Solids.
    Two-arg is flush coincident. An authored third length is
    ``mate_distance`` (never invented). Sketch / mixed /
    unary / valued-without-length AbuttingRight refuse — do
    not invent RightOf, ToTheRightOf, LeftOf, CenteredWith,
    leftover-slot names, Taller, or Hole Diameter.     OnRight
    is the next leftover after AbuttingRight (AIDL Abutting+
    horizontal alias) — Wave 237 consumes it. AbuttingTop
    is the leftover after OnRight (AIDL Abutting+ vertical;
    same ``+Z``/``-Z`` as Above) — Wave 238 consumes it.
    OnTop is the leftover after AbuttingTop (AIDL Abutting+
    vertical alias) — Wave 239 consumes it. Atop is the
    leftover after OnTop (AIDL third Abutting+ vertical
    alias) — Wave 240 consumes it. Wave 241 leftover-slot
    after Atop is empty — STATUS/AIDL list no first-class
    leftover name after Atop (do not invent).
    Kenforma emit stays LeftOf / RightOf / Centered / Taller —
    ``AbuttingRight`` is not invented. Decision 9 superseded
    — booleans already shipped; do not rework Union /
    Difference / Intersection. DualBrep / CADFS parked. Not
    a redo of d059652c leftover-slot or aaaa29d7
    CenteredWith. No AABB invent. STATUS/ROADMAP list no
    Issue — do not invent Issues.
    """

    def test_assembly_from_aidl_reconstructs_abutting_right_as_rightof_faces(self):
        """AbuttingRight(right, left) mates left +X to right −X."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(AbuttingRight(right, left))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        mate = asm.mates[0]
        assert mate.kind.name == 'COINCIDENT'
        assert mate.entity_a.name == '+X'
        assert mate.entity_a.instance.name == 'left'
        assert mate.entity_b.name == '-X'
        assert mate.entity_b.instance.name == 'right'

    def test_abutting_right_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(AbuttingRight(right, left))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any('unknown constructor' in w for w in result.warnings)
        assert result.translations['left'][0] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['right'][0] == pytest.approx(0.0, abs=1e-9)

    def test_abutting_right_moves_the_free_instance(self):
        """Authored AbuttingRight is Abutting+ horizontal — same +X/−X flush."""
        from kenforma.assembly.solver import solve_assembly

        src = _left_of_from_mates()
        right = src.instances[1]
        right.translate(4.0 * inch, 0.0 * inch, 0.0 * inch)
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(AbuttingRight(right, left))\n'
        )
        asm, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        assert not any('emit-only' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert asm.instances[1].transform[0, 3] == pytest.approx(4.0 * INCH_SI)
        mate = solve_assembly(asm)
        assert mate.converged
        assert asm.instances[1].transform[0, 3] == pytest.approx(0.0, abs=1e-6)
        assert asm.instances[0].transform[0, 3] == pytest.approx(0.0, abs=1e-6)
        assert right.transform[0, 3] == pytest.approx(4.0 * INCH_SI)

    def test_distance_abutting_right_consumes_authored_gap(self):
        """Third-arg AbuttingRight is authored OFFSET — never invented."""
        from kenforma.assembly.solver import solve_assembly

        src = _stack_left_of_from_mates()
        right = src.instances[1]
        right.translate(4.0 * inch, 0.0 * inch, 0.0 * inch)
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(AbuttingRight(right, left, 0.25 * inch))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        mate = asm.mates[0]
        assert mate.kind.name == 'OFFSET'
        assert mate.offset_si == pytest.approx(0.25 * INCH_SI)
        assert mate.entity_a.name == '+X'
        assert mate.entity_a.instance.name == 'left'
        assert mate.entity_b.name == '-X'
        assert mate.entity_b.instance.name == 'right'
        placed, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        mate = solve_assembly(placed)
        assert mate.converged
        assert placed.instances[1].transform[0, 3] == pytest.approx(
            0.25 * INCH_SI, abs=1e-6)
        assert placed.instances[0].transform[0, 3] == pytest.approx(
            0.0, abs=1e-6)
        assert right.transform[0, 3] == pytest.approx(4.0 * INCH_SI)

    def test_drawing_child_abutting_right_consumes(self):
        """Drawing-child Assembly AbuttingRight flatten stays beside the leftover."""
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(AbuttingRight(right, left))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'AbuttingRight' in w and 'emit-only' in w
            for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        assert result.translations['right'][0] == pytest.approx(0.0, abs=1e-6)

    def test_empty_drawing_root_hole_still_skips_beside_abutting_right(self):
        """#1321 empty Drawing-root Hole still skips; AbuttingRight is not a fake bore."""
        result = solve_aidl(
            'Drawing("sheet")\n'
            'h = Hole("h")\n'
        )
        assert result.converged
        assert any(
            'Hole' in w and 'skips' in w for w in result.warnings)
        refused = solve_aidl(
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'AddConstraint(AbuttingRight(A, B))\n'
        )
        assert any(
            'AbuttingRight' in w and 'no AABB invent' in w
            for w in refused.warnings)

    def test_part_hole_emit_stays_circle_not_abutting_right(self):
        """Kenforma Part.hole emit does not invent AbuttingRight or leftover-slot names."""
        text = emit_aidl(_plate_with_hole())
        assert 'AbuttingRight' not in text
        assert 'OnRight' not in text
        assert 'TransverselyAligned' not in text
        assert 'AlignedWith' not in text
        assert 'spotface' not in text
        assert 'AddConstraint(Diameter(Hole1_circ, 9.0 * mm))\n' in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()

class TestAidlOnRightHonesty:
    """Named OnRight consume or honest refuse — no AABB invent.

    Wave 237 leftover after 4841cade AbuttingRight: walking unused
    deGravity/aidl constructors after the AtBack / AtFront /
    AtBottom / AtTop / AtLeft / AtRight / HorizontallyAligned /
    VerticallyAligned / LongitudinallyAligned /
    CenteredHorizontally / CenteredVertically /
    AlignedHorizontally / AlignedVertically /
    AlignedLongitudinally / CenteredLongitudinally /
    CenteredWith / leftover-slot / AbuttingRight walk closed.
    OnRight is the next unused first-class leftover (AIDL
    Abutting+ horizontal alias of AbuttingRight; same
    ``+X``/``-X`` as RightOf). Authored
    ``OnRight(right, left)`` consumes as those opposing
    faces when both operands are Assembly / Drawing Solids.
    Two-arg is flush coincident. An authored third length is
    ``mate_distance`` (never invented). Sketch / mixed /
    unary / valued-without-length OnRight refuse — do not
    invent AbuttingRight, RightOf, ToTheRightOf, LeftOf,
    CenteredWith, leftover-slot names, Taller, or Hole
    Diameter. AbuttingTop is the leftover after OnRight
    (AIDL Abutting+ vertical; same ``+Z``/``-Z`` as
    Above) — Wave 238 consumes it. OnTop is the leftover
    after AbuttingTop (AIDL Abutting+ vertical alias) —
    Wave 239 consumes it. Atop is the leftover after
    OnTop (AIDL third Abutting+ vertical alias) — Wave
    240 consumes it. Wave 241 leftover-slot after Atop
    is empty — STATUS/AIDL list no first-class leftover
    name after Atop — this slice does not invent consume.
    TransverselyAligned is not first-class.
    Kenforma emit stays LeftOf / RightOf / Centered / Taller —
    ``OnRight`` is not invented. Decision 9 superseded —
    booleans already shipped; do not rework Union /
    Difference / Intersection. DualBrep / CADFS parked.
    Not a redo of 4841cade AbuttingRight or d059652c
    leftover-slot. No AABB invent. STATUS/ROADMAP list no
    Issue — do not invent Issues.
    """

    def test_assembly_from_aidl_reconstructs_on_right_as_abutting_right_faces(self):
        """OnRight(right, left) mates left +X to right −X."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(OnRight(right, left))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        mate = asm.mates[0]
        assert mate.kind.name == 'COINCIDENT'
        assert mate.entity_a.name == '+X'
        assert mate.entity_a.instance.name == 'left'
        assert mate.entity_b.name == '-X'
        assert mate.entity_b.instance.name == 'right'

    def test_on_right_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(OnRight(right, left))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any('unknown constructor' in w for w in result.warnings)
        assert result.translations['left'][0] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['right'][0] == pytest.approx(0.0, abs=1e-9)

    def test_on_right_moves_the_free_instance(self):
        """Authored OnRight is Abutting+ alias — same +X/−X flush."""
        from kenforma.assembly.solver import solve_assembly

        src = _left_of_from_mates()
        right = src.instances[1]
        right.translate(4.0 * inch, 0.0 * inch, 0.0 * inch)
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(OnRight(right, left))\n'
        )
        asm, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        assert not any('emit-only' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert asm.instances[1].transform[0, 3] == pytest.approx(4.0 * INCH_SI)
        mate = solve_assembly(asm)
        assert mate.converged
        assert asm.instances[1].transform[0, 3] == pytest.approx(0.0, abs=1e-6)
        assert asm.instances[0].transform[0, 3] == pytest.approx(0.0, abs=1e-6)
        assert right.transform[0, 3] == pytest.approx(4.0 * INCH_SI)

    def test_distance_on_right_consumes_authored_gap(self):
        """Third-arg OnRight is authored OFFSET — never invented."""
        from kenforma.assembly.solver import solve_assembly

        src = _stack_left_of_from_mates()
        right = src.instances[1]
        right.translate(4.0 * inch, 0.0 * inch, 0.0 * inch)
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(OnRight(right, left, 0.25 * inch))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        mate = asm.mates[0]
        assert mate.kind.name == 'OFFSET'
        assert mate.offset_si == pytest.approx(0.25 * INCH_SI)
        assert mate.entity_a.name == '+X'
        assert mate.entity_a.instance.name == 'left'
        assert mate.entity_b.name == '-X'
        assert mate.entity_b.instance.name == 'right'
        placed, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        mate = solve_assembly(placed)
        assert mate.converged
        assert placed.instances[1].transform[0, 3] == pytest.approx(
            0.25 * INCH_SI, abs=1e-6)
        assert placed.instances[0].transform[0, 3] == pytest.approx(
            0.0, abs=1e-6)
        assert right.transform[0, 3] == pytest.approx(4.0 * INCH_SI)

    def test_drawing_child_on_right_consumes(self):
        """Drawing-child Assembly OnRight flatten stays beside the leftover."""
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(OnRight(right, left))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'OnRight' in w and 'emit-only' in w
            for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        assert result.translations['right'][0] == pytest.approx(0.0, abs=1e-6)

    def test_sketch_abutting_right_refuse_and_on_right_refuse_are_not_one_skip(self):
        """Sketch AbuttingRight refuse and OnRight refuse are not one skip."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((2.0 * inch, 0.0 * inch))\n'
            'D = Point((2.0 * inch, 1.0 * inch), fixed=True)\n'
            'AddConstraint(AbuttingRight(A, B))\n'
            'AddConstraint(OnRight(C, D))\n'
        )
        result = solve_aidl(text)
        assert any(
            'sketch OnRight is not a residual' in w
            and 'no AABB invent' in w
            for w in result.warnings)
        assert any(
            'sketch AbuttingRight is not a residual' in w
            and 'no AABB invent' in w
            for w in result.warnings)
        assert not any(
            'sketch OnRight is not a residual' in w
            and 'sketch AbuttingRight is not a residual' in w
            for w in result.warnings)

    def test_empty_drawing_root_hole_still_skips_beside_on_right(self):
        """#1321 empty Drawing-root Hole still skips; OnRight is not a fake bore."""
        result = solve_aidl(
            'Drawing("sheet")\n'
            'h = Hole("h")\n'
        )
        assert result.converged
        assert any(
            'Hole' in w and 'skips' in w for w in result.warnings)
        refused = solve_aidl(
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'AddConstraint(OnRight(A, B))\n'
        )
        assert any(
            'OnRight' in w and 'no AABB invent' in w
            for w in refused.warnings)

    def test_part_hole_emit_stays_circle_not_on_right(self):
        """Kenforma Part.hole emit does not invent OnRight or leftover-slot names."""
        text = emit_aidl(_plate_with_hole())
        assert 'OnRight' not in text
        assert 'AbuttingRight' not in text
        assert 'AbuttingTop' not in text
        assert 'TransverselyAligned' not in text
        assert 'AlignedWith' not in text
        assert 'spotface' not in text
        assert 'AddConstraint(Diameter(Hole1_circ, 9.0 * mm))\n' in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()

class TestAidlAbuttingTopHonesty:
    """Named AbuttingTop consume or honest refuse — no AABB invent.

    Wave 238 leftover after 02c0323d OnRight: walking unused
    deGravity/aidl constructors after the AtBack / AtFront /
    AtBottom / AtTop / AtLeft / AtRight / HorizontallyAligned /
    VerticallyAligned / LongitudinallyAligned /
    CenteredHorizontally / CenteredVertically /
    AlignedHorizontally / AlignedVertically /
    AlignedLongitudinally / CenteredLongitudinally /
    CenteredWith / leftover-slot / AbuttingRight / OnRight
    walk closed. AbuttingTop is the next unused first-class
    leftover (AIDL Abutting+ vertical; same ``+Z``/``-Z`` as
    Above). Authored ``AbuttingTop(plate, bracket)`` consumes
    as those opposing faces when both operands are Assembly /
    Drawing Solids. Two-arg is flush coincident. An authored
    third length is ``mate_distance`` (never invented). Sketch /
    mixed / unary / valued-without-length AbuttingTop refuse —
    do not invent OnRight, AbuttingRight, Above, FullyAbove,
    CenteredWith, leftover-slot names, Taller, or Hole
    Diameter. OnTop is the leftover after AbuttingTop
    (AIDL Abutting+ vertical alias) — Wave 239 consumes
    it. Atop is the leftover after OnTop (AIDL third
    Abutting+ vertical alias) — Wave 240 consumes it.
    Wave 241 leftover-slot after Atop is empty —
    STATUS/AIDL list no first-class leftover name after
    Atop — this slice does not invent consume.
    TransverselyAligned is not first-class. Kenforma emit
    stays Above / LeftOf /
    Centered / Taller — ``AbuttingTop`` is not invented.
    Decision 9 superseded — booleans already shipped; do not
    rework Union / Difference / Intersection. DualBrep /
    CADFS parked. Not a redo of 02c0323d OnRight or 4841cade
    AbuttingRight. No AABB invent. STATUS/ROADMAP list no
    Issue — do not invent Issues.
    """

    def test_assembly_from_aidl_reconstructs_abutting_top_as_above_faces(self):
        """AbuttingTop(plate, bracket) mates bracket +Z to plate −Z."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(AbuttingTop(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        mate = asm.mates[0]
        assert mate.kind.name == 'COINCIDENT'
        assert mate.entity_a.name == '+Z'
        assert mate.entity_a.instance.name == 'bracket'
        assert mate.entity_b.name == '-Z'
        assert mate.entity_b.instance.name == 'plate'

    def test_abutting_top_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(AbuttingTop(plate, bracket))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any('unknown constructor' in w for w in result.warnings)
        assert result.translations['bracket'][2] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['plate'][2] == pytest.approx(0.0, abs=1e-9)

    def test_abutting_top_moves_the_free_instance(self):
        """Authored AbuttingTop is Abutting+ vertical — same +Z/−Z flush."""
        from kenforma.assembly.solver import solve_assembly

        src = _flush_above_from_mates()
        plate = src.instances[1]
        plate.translate(0.0 * inch, 0.0 * inch, 4.0 * inch)
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(AbuttingTop(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        assert not any('emit-only' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert asm.instances[1].transform[2, 3] == pytest.approx(4.0 * INCH_SI)
        mate = solve_assembly(asm)
        assert mate.converged
        assert asm.instances[1].transform[2, 3] == pytest.approx(0.0, abs=1e-6)
        assert asm.instances[0].transform[2, 3] == pytest.approx(0.0, abs=1e-6)
        assert plate.transform[2, 3] == pytest.approx(4.0 * INCH_SI)

    def test_distance_abutting_top_consumes_authored_gap(self):
        """Third-arg AbuttingTop is authored OFFSET — never invented."""
        from kenforma.assembly.solver import solve_assembly

        src = _stack_above_from_mates()
        plate = src.instances[1]
        plate.translate(0.0 * inch, 0.0 * inch, 4.0 * inch)
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(AbuttingTop(plate, bracket, 0.375 * inch))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        mate = asm.mates[0]
        assert mate.kind.name == 'OFFSET'
        assert mate.offset_si == pytest.approx(0.375 * INCH_SI)
        assert mate.entity_a.name == '+Z'
        assert mate.entity_a.instance.name == 'bracket'
        assert mate.entity_b.name == '-Z'
        assert mate.entity_b.instance.name == 'plate'
        placed, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        mate = solve_assembly(placed)
        assert mate.converged
        assert placed.instances[1].transform[2, 3] == pytest.approx(
            0.375 * INCH_SI, abs=1e-6)
        assert placed.instances[0].transform[2, 3] == pytest.approx(
            0.0, abs=1e-6)
        assert plate.transform[2, 3] == pytest.approx(4.0 * INCH_SI)

    def test_drawing_child_abutting_top_consumes(self):
        """Drawing-child Assembly AbuttingTop flatten stays beside the leftover."""
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(AbuttingTop(plate, bracket))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'AbuttingTop' in w and 'emit-only' in w
            for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        assert result.translations['plate'][2] == pytest.approx(0.0, abs=1e-6)

    def test_empty_drawing_root_hole_still_skips_beside_abutting_top(self):
        """#1321 empty Drawing-root Hole still skips; AbuttingTop is not a fake bore."""
        result = solve_aidl(
            'Drawing("sheet")\n'
            'h = Hole("h")\n'
        )
        assert result.converged
        assert any(
            'Hole' in w and 'skips' in w for w in result.warnings)
        refused = solve_aidl(
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'AddConstraint(AbuttingTop(A, B))\n'
        )
        assert any(
            'AbuttingTop' in w and 'no AABB invent' in w
            for w in refused.warnings)

    def test_part_hole_emit_stays_circle_not_abutting_top(self):
        """Kenforma Part.hole emit does not invent AbuttingTop or leftover-slot names."""
        text = emit_aidl(_plate_with_hole())
        assert 'AbuttingTop' not in text
        assert 'OnTop' not in text
        assert 'OnRight' not in text
        assert 'AbuttingRight' not in text
        assert 'TransverselyAligned' not in text
        assert 'AlignedWith' not in text
        assert 'spotface' not in text
        assert 'AddConstraint(Diameter(Hole1_circ, 9.0 * mm))\n' in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()

class TestAidlOnTopHonesty:
    """Named OnTop consume or honest refuse — no AABB invent.

    Wave 239 leftover after 9dcac0d8 AbuttingTop: walking unused
    deGravity/aidl constructors after the AtBack / AtFront /
    AtBottom / AtTop / AtLeft / AtRight / HorizontallyAligned /
    VerticallyAligned / LongitudinallyAligned /
    CenteredHorizontally / CenteredVertically /
    AlignedHorizontally / AlignedVertically /
    AlignedLongitudinally / CenteredLongitudinally /
    CenteredWith / leftover-slot / AbuttingRight / OnRight /
    AbuttingTop walk closed. OnTop is the next unused
    first-class leftover (AIDL Abutting+ vertical alias of
    AbuttingTop; same ``+Z``/``-Z`` as Above). Authored
    ``OnTop(plate, bracket)`` consumes as those opposing
    faces when both operands are Assembly / Drawing Solids.
    Two-arg is flush coincident. An authored third length is
    ``mate_distance`` (never invented). Sketch / mixed /
    unary / valued-without-length OnTop refuse — do not
    invent AbuttingTop, OnRight, AbuttingRight, Above,
    FullyAbove, CenteredWith, leftover-slot names, Taller, or
    Hole Diameter. Atop is the leftover after OnTop (AIDL
    third Abutting+ vertical alias) — Wave 240 consumes
    it. Wave 241 leftover-slot after Atop is empty —
    STATUS/AIDL list no first-class leftover name after
    Atop — this slice does not invent consume.
    TransverselyAligned is not first-class. Kenforma emit
    stays Above / LeftOf / Centered / Taller — ``OnTop``
    is not invented.
    Decision 9 superseded — booleans already shipped; do not
    rework Union / Difference / Intersection. DualBrep /
    CADFS parked. Not a redo of 9dcac0d8 AbuttingTop or
    02c0323d OnRight. No AABB invent. STATUS/ROADMAP list no
    Issue — do not invent Issues.
    """

    def test_assembly_from_aidl_reconstructs_on_top_as_abutting_top_faces(self):
        """OnTop(plate, bracket) mates bracket +Z to plate −Z."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(OnTop(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        mate = asm.mates[0]
        assert mate.kind.name == 'COINCIDENT'
        assert mate.entity_a.name == '+Z'
        assert mate.entity_a.instance.name == 'bracket'
        assert mate.entity_b.name == '-Z'
        assert mate.entity_b.instance.name == 'plate'

    def test_on_top_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(OnTop(plate, bracket))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any('unknown constructor' in w for w in result.warnings)
        assert result.translations['bracket'][2] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['plate'][2] == pytest.approx(0.0, abs=1e-9)

    def test_on_top_moves_the_free_instance(self):
        """Authored OnTop is Abutting+ alias — same +Z/−Z flush."""
        from kenforma.assembly.solver import solve_assembly

        src = _flush_above_from_mates()
        plate = src.instances[1]
        plate.translate(0.0 * inch, 0.0 * inch, 4.0 * inch)
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(OnTop(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        assert not any('emit-only' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert asm.instances[1].transform[2, 3] == pytest.approx(4.0 * INCH_SI)
        mate = solve_assembly(asm)
        assert mate.converged
        assert asm.instances[1].transform[2, 3] == pytest.approx(0.0, abs=1e-6)
        assert asm.instances[0].transform[2, 3] == pytest.approx(0.0, abs=1e-6)
        assert plate.transform[2, 3] == pytest.approx(4.0 * INCH_SI)

    def test_distance_on_top_consumes_authored_gap(self):
        """Third-arg OnTop is authored OFFSET — never invented."""
        from kenforma.assembly.solver import solve_assembly

        src = _stack_above_from_mates()
        plate = src.instances[1]
        plate.translate(0.0 * inch, 0.0 * inch, 4.0 * inch)
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(OnTop(plate, bracket, 0.375 * inch))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        mate = asm.mates[0]
        assert mate.kind.name == 'OFFSET'
        assert mate.offset_si == pytest.approx(0.375 * INCH_SI)
        assert mate.entity_a.name == '+Z'
        assert mate.entity_a.instance.name == 'bracket'
        assert mate.entity_b.name == '-Z'
        assert mate.entity_b.instance.name == 'plate'
        placed, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        mate = solve_assembly(placed)
        assert mate.converged
        assert placed.instances[1].transform[2, 3] == pytest.approx(
            0.375 * INCH_SI, abs=1e-6)
        assert placed.instances[0].transform[2, 3] == pytest.approx(
            0.0, abs=1e-6)
        assert plate.transform[2, 3] == pytest.approx(4.0 * INCH_SI)

    def test_drawing_child_on_top_consumes(self):
        """Drawing-child Assembly OnTop flatten stays beside the leftover."""
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(OnTop(plate, bracket))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'OnTop' in w and 'emit-only' in w
            for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        assert result.translations['plate'][2] == pytest.approx(0.0, abs=1e-6)

    def test_sketch_abutting_top_refuse_and_on_top_refuse_are_not_one_skip(self):
        """Sketch AbuttingTop refuse and OnTop refuse are not one skip."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((2.0 * inch, 0.0 * inch))\n'
            'D = Point((2.0 * inch, 1.0 * inch), fixed=True)\n'
            'AddConstraint(AbuttingTop(A, B))\n'
            'AddConstraint(OnTop(C, D))\n'
        )
        result = solve_aidl(text)
        assert any(
            'sketch OnTop is not a residual' in w
            and 'no AABB invent' in w
            for w in result.warnings)
        assert any(
            'sketch AbuttingTop is not a residual' in w
            and 'no AABB invent' in w
            for w in result.warnings)
        assert not any(
            'sketch OnTop is not a residual' in w
            and 'sketch AbuttingTop is not a residual' in w
            for w in result.warnings)

    def test_empty_drawing_root_hole_still_skips_beside_on_top(self):
        """#1321 empty Drawing-root Hole still skips; OnTop is not a fake bore."""
        result = solve_aidl(
            'Drawing("sheet")\n'
            'h = Hole("h")\n'
        )
        assert result.converged
        assert any(
            'Hole' in w and 'skips' in w for w in result.warnings)
        refused = solve_aidl(
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'AddConstraint(OnTop(A, B))\n'
        )
        assert any(
            'OnTop' in w and 'no AABB invent' in w
            for w in refused.warnings)

    def test_part_hole_emit_stays_circle_not_on_top(self):
        """Kenforma Part.hole emit does not invent OnTop or leftover-slot names."""
        text = emit_aidl(_plate_with_hole())
        assert 'OnTop' not in text
        assert 'Atop' not in text
        assert 'AbuttingTop' not in text
        assert 'OnRight' not in text
        assert 'AbuttingRight' not in text
        assert 'TransverselyAligned' not in text
        assert 'AlignedWith' not in text
        assert 'spotface' not in text
        assert 'AddConstraint(Diameter(Hole1_circ, 9.0 * mm))\n' in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()

class TestAidlAtopHonesty:
    """Named Atop consume or honest refuse — no AABB invent.

    Wave 240 leftover after 2191f36b OnTop: walking unused
    deGravity/aidl constructors after the AtBack / AtFront /
    AtBottom / AtTop / AtLeft / AtRight / HorizontallyAligned /
    VerticallyAligned / LongitudinallyAligned /
    CenteredHorizontally / CenteredVertically /
    AlignedHorizontally / AlignedVertically /
    AlignedLongitudinally / CenteredLongitudinally /
    CenteredWith / leftover-slot / AbuttingRight / OnRight /
    AbuttingTop / OnTop walk closed. Atop is the next unused
    first-class leftover (AIDL third Abutting+ vertical alias
    of AbuttingTop; same ``+Z``/``-Z`` as Above). Authored
    ``Atop(plate, bracket)`` consumes as those opposing
    faces when both operands are Assembly / Drawing Solids.
    Two-arg is flush coincident. An authored third length is
    ``mate_distance`` (never invented). Sketch / mixed /
    unary / valued-without-length Atop refuse — do not
    invent OnTop, AbuttingTop, OnRight, AbuttingRight, Above,
    FullyAbove, CenteredWith, leftover-slot names, Taller, or
    Hole Diameter. Wave 241 leftover-slot after Atop is
    empty — STATUS/AIDL list no first-class leftover name
    after Atop — this slice does not invent consume.
    TransverselyAligned is not first-class. Kenforma emit
    stays Above / LeftOf / Centered / Taller — ``Atop`` is
    not invented. Decision 9 superseded — booleans already
    shipped; do not rework Union / Difference / Intersection.
    DualBrep / CADFS parked. Not a redo of 2191f36b OnTop or
    9dcac0d8 AbuttingTop. No AABB invent. STATUS/ROADMAP list
    no Issue — do not invent Issues.
    """

    def test_assembly_from_aidl_reconstructs_atop_as_abutting_top_faces(self):
        """Atop(plate, bracket) mates bracket +Z to plate −Z."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Atop(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        mate = asm.mates[0]
        assert mate.kind.name == 'COINCIDENT'
        assert mate.entity_a.name == '+Z'
        assert mate.entity_a.instance.name == 'bracket'
        assert mate.entity_b.name == '-Z'
        assert mate.entity_b.instance.name == 'plate'

    def test_atop_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Atop(plate, bracket))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any('unknown constructor' in w for w in result.warnings)
        assert result.translations['bracket'][2] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['plate'][2] == pytest.approx(0.0, abs=1e-9)

    def test_atop_moves_the_free_instance(self):
        """Authored Atop is Abutting+ alias — same +Z/−Z flush."""
        from kenforma.assembly.solver import solve_assembly

        src = _flush_above_from_mates()
        plate = src.instances[1]
        plate.translate(0.0 * inch, 0.0 * inch, 4.0 * inch)
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Atop(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        assert not any('emit-only' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert asm.instances[1].transform[2, 3] == pytest.approx(4.0 * INCH_SI)
        mate = solve_assembly(asm)
        assert mate.converged
        assert asm.instances[1].transform[2, 3] == pytest.approx(0.0, abs=1e-6)
        assert asm.instances[0].transform[2, 3] == pytest.approx(0.0, abs=1e-6)
        assert plate.transform[2, 3] == pytest.approx(4.0 * INCH_SI)

    def test_distance_atop_consumes_authored_gap(self):
        """Third-arg Atop is authored OFFSET — never invented."""
        from kenforma.assembly.solver import solve_assembly

        src = _stack_above_from_mates()
        plate = src.instances[1]
        plate.translate(0.0 * inch, 0.0 * inch, 4.0 * inch)
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Atop(plate, bracket, 0.375 * inch))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        mate = asm.mates[0]
        assert mate.kind.name == 'OFFSET'
        assert mate.offset_si == pytest.approx(0.375 * INCH_SI)
        assert mate.entity_a.name == '+Z'
        assert mate.entity_a.instance.name == 'bracket'
        assert mate.entity_b.name == '-Z'
        assert mate.entity_b.instance.name == 'plate'
        placed, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        mate = solve_assembly(placed)
        assert mate.converged
        assert placed.instances[1].transform[2, 3] == pytest.approx(
            0.375 * INCH_SI, abs=1e-6)
        assert placed.instances[0].transform[2, 3] == pytest.approx(
            0.0, abs=1e-6)
        assert plate.transform[2, 3] == pytest.approx(4.0 * INCH_SI)

    def test_drawing_child_atop_consumes(self):
        """Drawing-child Assembly Atop flatten stays beside the leftover."""
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Atop(plate, bracket))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'Atop' in w and 'emit-only' in w
            for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        assert result.translations['plate'][2] == pytest.approx(0.0, abs=1e-6)

    def test_empty_drawing_root_hole_still_skips_beside_atop(self):
        """#1321 empty Drawing-root Hole still skips; Atop is not a fake bore."""
        result = solve_aidl(
            'Drawing("sheet")\n'
            'h = Hole("h")\n'
        )
        assert result.converged
        assert any(
            'Hole' in w and 'skips' in w for w in result.warnings)
        refused = solve_aidl(
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'AddConstraint(Atop(A, B))\n'
        )
        assert any(
            'Atop' in w and 'no AABB invent' in w
            for w in refused.warnings)

    def test_part_hole_emit_stays_circle_not_atop(self):
        """Kenforma Part.hole emit does not invent Atop or leftover-slot names."""
        text = emit_aidl(_plate_with_hole())
        assert 'Atop' not in text
        assert 'OnTop' not in text
        assert 'AbuttingTop' not in text
        assert 'OnRight' not in text
        assert 'AbuttingRight' not in text
        assert 'TransverselyAligned' not in text
        assert 'AlignedWith' not in text
        assert 'spotface' not in text
        assert 'AddConstraint(Diameter(Hole1_circ, 9.0 * mm))\n' in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()

class TestAidlAbuttingLeftoverSlotHonesty:
    """Empty leftover-slot after Atop — refuse inventing.

    Wave 241 leftover after ea48eb9e Atop: walking unused
    deGravity/aidl constructors after the AtBack / AtFront /
    AtBottom / AtTop / AtLeft / AtRight / HorizontallyAligned /
    VerticallyAligned / LongitudinallyAligned /
    CenteredHorizontally / CenteredVertically /
    AlignedHorizontally / AlignedVertically /
    AlignedLongitudinally / CenteredLongitudinally /
    CenteredWith / leftover-slot / AbuttingRight / OnRight /
    AbuttingTop / OnTop / Atop walk closed. STATUS/AIDL list
    no first-class leftover name after Atop in the Abutting+
    family. Specialized first-class vertical Abutting+ names
    are exhausted. TransverselyAligned is not a first-class
    leftover (not in deGravity/aidl compositional library).
    AlignedWith / VerticalCenterAligned /
    HorizontalCenterAligned / InsideWith / ContainsWith are
    not first-class either. Authored invented names stay
    unknown constructors — do not invent consume, mates, or
    sketch residuals. Atop / OnTop / AbuttingTop /
    OnRight / AbuttingRight still consume or honest-refuse
    beside the empty slot. Kenforma emit stays Above /
    LeftOf / Centered / Taller — leftover-slot names are
    not invented. Decision 9 superseded — booleans already
    shipped; do not rework Union / Difference /
    Intersection. DualBrep / CADFS parked. Not a redo of
    ea48eb9e Atop or d059652c leftover-slot. No AABB
    invent. STATUS/ROADMAP list no Issue — do not invent
    Issues.
    """

    def test_sketch_aligned_with_stays_unknown_beside_abutting_empty_slot(self):
        """Sketch XY has no AlignedWith residual — leftover-slot refuse."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'AddConstraint(AlignedWith(A, B))\n'
        )
        result = solve_aidl(text)
        assert any(
            'unknown constructor' in w
            and 'AlignedWith' in w
            and 'not a first-class leftover after CenteredWith' in w
            for w in result.warnings)
        assert not any(
            'sketch Atop is not a residual' in w
            for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)

    def test_empty_drawing_root_hole_still_skips_beside_abutting_leftover_slot(self):
        """#1321 empty Drawing-root Hole still skips; leftover-slot is not a fake bore."""
        result = solve_aidl(
            'Drawing("sheet")\n'
            'h = Hole("h")\n'
        )
        assert result.converged
        assert any(
            'Hole' in w and 'skips' in w for w in result.warnings)
        refused = solve_aidl(
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(AlignedWith(plate, bracket))\n'
        )
        assert any(
            'unknown constructor' in w and 'AlignedWith' in w
            for w in refused.warnings)

    def test_part_hole_emit_stays_circle_not_abutting_leftover_slot_name(self):
        """Kenforma Part.hole emit does not invent leftover-slot names."""
        text = emit_aidl(_plate_with_hole())
        assert 'TransverselyAligned' not in text
        assert 'AlignedWith' not in text
        assert 'Atop' not in text
        assert 'OnTop' not in text
        assert 'AbuttingTop' not in text
        assert 'spotface' not in text
        assert 'AddConstraint(Diameter(Hole1_circ, 9.0 * mm))\n' in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()

class TestAidlAbuttingFrontHonesty:
    """Named AbuttingFront consume or honest refuse — no AABB invent.

    Wave 242 leftover after 5290cfbc leftover-slot: walking unused
    deGravity/aidl constructors after the AtBack / AtFront /
    AtBottom / AtTop / AtLeft / AtRight / HorizontallyAligned /
    VerticallyAligned / LongitudinallyAligned /
    CenteredHorizontally / CenteredVertically /
    AlignedHorizontally / AlignedVertically /
    AlignedLongitudinally / CenteredLongitudinally /
    CenteredWith / leftover-slot / AbuttingRight / OnRight /
    AbuttingTop / OnTop / Atop / leftover-slot walk closed.
    STATUS/AIDL listed no first-class leftover name after
    Atop in the vertical Abutting+ family. AbuttingFront is
    the next unused first-class leftover (AIDL Abutting+
    longitudinal; same ``+Y``/``-Y`` as InFront — already
    present as unknown-constructor refuse). Authored
    ``AbuttingFront(front, back)`` consumes as those
    opposing faces when both operands are Assembly /
    Drawing Solids. Two-arg is flush coincident. An authored
    third length is ``mate_distance`` (never invented). Sketch /
    mixed / unary / valued-without-length AbuttingFront refuse
    — do not invent OnFront, Atop, OnTop, AbuttingTop, InFront,
    FullyInFront, leftover-slot names, Deeper, or Hole
    Diameter. OnFront is AIDL's Abutting+ longitudinal alias
    of AbuttingFront — Wave 243 consumes it. Wave 243
    leftover-slot after OnFront is empty — STATUS/AIDL list
    no first-class leftover name after OnFront in the
    Abutting+ family — this slice does not invent consume.
    TransverselyAligned is not first-class. Kenforma emit
    stays InFront / Above / LeftOf / Centered / Taller —
    ``AbuttingFront`` is not invented. Decision 9 superseded
    — booleans already shipped; do not rework Union /
    Difference / Intersection. DualBrep / CADFS parked. Not
    a redo of 5290cfbc leftover-slot or ea48eb9e Atop. No
    AABB invent. STATUS/ROADMAP list no Issue — do not
    invent Issues.
    """

    def test_assembly_from_aidl_reconstructs_abutting_front_as_infront_faces(self):
        """AbuttingFront(front, back) mates back +Y to front −Y."""
        text = (
            'Assembly("stack")\n'
            'back = Solid("back")\n'
            'front = Solid("front")\n'
            'AddConstraint(AbuttingFront(front, back))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        mate = asm.mates[0]
        assert mate.kind.name == 'COINCIDENT'
        assert mate.entity_a.name == '+Y'
        assert mate.entity_a.instance.name == 'back'
        assert mate.entity_b.name == '-Y'
        assert mate.entity_b.instance.name == 'front'

    def test_abutting_front_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'back = Solid("back")\n'
            'front = Solid("front")\n'
            'AddConstraint(AbuttingFront(front, back))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any('unknown constructor' in w for w in result.warnings)
        assert result.translations['back'][1] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['front'][1] == pytest.approx(0.0, abs=1e-9)

    def test_abutting_front_moves_the_free_instance(self):
        """Authored AbuttingFront is Abutting+ longitudinal — same +Y/−Y flush."""
        from kenforma.assembly.solver import solve_assembly

        src = _in_front_from_mates()
        front = src.instances[1]
        front.translate(0.0 * inch, 3.0 * inch, 0.0 * inch)
        text = (
            'Assembly("stack")\n'
            'back = Solid("back")\n'
            'front = Solid("front")\n'
            'AddConstraint(AbuttingFront(front, back))\n'
        )
        asm, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        assert not any('emit-only' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert asm.instances[1].transform[1, 3] == pytest.approx(3.0 * INCH_SI)
        mate = solve_assembly(asm)
        assert mate.converged
        assert asm.instances[1].transform[1, 3] == pytest.approx(0.0, abs=1e-6)
        assert asm.instances[0].transform[1, 3] == pytest.approx(0.0, abs=1e-6)
        assert front.transform[1, 3] == pytest.approx(3.0 * INCH_SI)

    def test_distance_abutting_front_consumes_authored_gap(self):
        """Third-arg AbuttingFront is authored OFFSET — never invented."""
        from kenforma.assembly.solver import solve_assembly

        src = _stack_in_front_from_mates()
        front = src.instances[1]
        front.translate(0.0 * inch, 3.0 * inch, 0.0 * inch)
        text = (
            'Assembly("stack")\n'
            'back = Solid("back")\n'
            'front = Solid("front")\n'
            'AddConstraint(AbuttingFront(front, back, 0.25 * inch))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        mate = asm.mates[0]
        assert mate.kind.name == 'OFFSET'
        assert mate.offset_si == pytest.approx(0.25 * INCH_SI)
        assert mate.entity_a.name == '+Y'
        assert mate.entity_a.instance.name == 'back'
        assert mate.entity_b.name == '-Y'
        assert mate.entity_b.instance.name == 'front'
        placed, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        mate = solve_assembly(placed)
        assert mate.converged
        assert placed.instances[1].transform[1, 3] == pytest.approx(
            0.25 * INCH_SI, abs=1e-6)
        assert placed.instances[0].transform[1, 3] == pytest.approx(
            0.0, abs=1e-6)
        assert front.transform[1, 3] == pytest.approx(3.0 * INCH_SI)

    def test_drawing_child_abutting_front_consumes(self):
        """Drawing-child Assembly AbuttingFront flatten stays beside the leftover."""
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'back = Solid("back")\n'
            'front = Solid("front")\n'
            'AddConstraint(AbuttingFront(front, back))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'AbuttingFront' in w and 'emit-only' in w
            for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        assert result.translations['front'][1] == pytest.approx(0.0, abs=1e-6)

    def test_empty_drawing_root_hole_still_skips_beside_abutting_front(self):
        """#1321 empty Drawing-root Hole still skips; AbuttingFront is not a fake bore."""
        result = solve_aidl(
            'Drawing("sheet")\n'
            'h = Hole("h")\n'
        )
        assert result.converged
        assert any(
            'Hole' in w and 'skips' in w for w in result.warnings)
        refused = solve_aidl(
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'AddConstraint(AbuttingFront(A, B))\n'
        )
        assert any(
            'AbuttingFront' in w and 'no AABB invent' in w
            for w in refused.warnings)

    def test_part_hole_emit_stays_circle_not_abutting_front(self):
        """Kenforma Part.hole emit does not invent AbuttingFront or leftover names."""
        text = emit_aidl(_plate_with_hole())
        assert 'AbuttingFront' not in text
        assert 'OnFront' not in text
        assert 'Atop' not in text
        assert 'OnTop' not in text
        assert 'AbuttingTop' not in text
        assert 'TransverselyAligned' not in text
        assert 'AlignedWith' not in text
        assert 'spotface' not in text
        assert 'AddConstraint(Diameter(Hole1_circ, 9.0 * mm))\n' in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()

class TestAidlOnFrontHonesty:
    """Named OnFront consume or honest refuse — no AABB invent.

    Wave 243 leftover after 1751fa66 AbuttingFront: walking unused
    deGravity/aidl constructors after the AtBack / AtFront /
    AtBottom / AtTop / AtLeft / AtRight / HorizontallyAligned /
    VerticallyAligned / LongitudinallyAligned /
    CenteredHorizontally / CenteredVertically /
    AlignedHorizontally / AlignedVertically /
    AlignedLongitudinally / CenteredLongitudinally /
    CenteredWith / leftover-slot / AbuttingRight / OnRight /
    AbuttingTop / OnTop / Atop / leftover-slot /
    AbuttingFront walk closed. OnFront is the next unused
    first-class leftover (AIDL Abutting+ longitudinal alias of
    AbuttingFront; same ``+Y``/``-Y`` as InFront). Authored
    ``OnFront(front, back)`` consumes as those opposing
    faces when both operands are Assembly / Drawing Solids.
    Two-arg is flush coincident. An authored third length is
    ``mate_distance`` (never invented). Sketch / mixed /
    unary / valued-without-length OnFront refuse — do not
    invent AbuttingFront, Atop, OnTop, AbuttingTop, InFront,
    FullyInFront, leftover-slot names, Deeper, or Hole
    Diameter. Wave 243 leftover-slot after OnFront is
    empty — STATUS/AIDL list no first-class leftover name
    after OnFront in the Abutting+ family — this slice does
    not invent consume. Specialized first-class Abutting+
    names are exhausted. TransverselyAligned is not
    first-class. Kenforma emit stays InFront / Above /
    LeftOf / Centered / Taller — ``OnFront`` is not
    invented. Decision 9 superseded — booleans already
    shipped; do not rework Union / Difference /
    Intersection. DualBrep / CADFS parked. Not a redo of
    1751fa66 AbuttingFront or 5290cfbc leftover-slot. No
    AABB invent. STATUS/ROADMAP list no Issue — do not
    invent Issues.
    """

    def test_assembly_from_aidl_reconstructs_on_front_as_abutting_front_faces(self):
        """OnFront(front, back) mates back +Y to front −Y."""
        text = (
            'Assembly("stack")\n'
            'back = Solid("back")\n'
            'front = Solid("front")\n'
            'AddConstraint(OnFront(front, back))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        mate = asm.mates[0]
        assert mate.kind.name == 'COINCIDENT'
        assert mate.entity_a.name == '+Y'
        assert mate.entity_a.instance.name == 'back'
        assert mate.entity_b.name == '-Y'
        assert mate.entity_b.instance.name == 'front'

    def test_on_front_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'back = Solid("back")\n'
            'front = Solid("front")\n'
            'AddConstraint(OnFront(front, back))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any('unknown constructor' in w for w in result.warnings)
        assert result.translations['back'][1] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['front'][1] == pytest.approx(0.0, abs=1e-9)

    def test_on_front_moves_the_free_instance(self):
        """Authored OnFront is Abutting+ alias — same +Y/−Y flush."""
        from kenforma.assembly.solver import solve_assembly

        src = _in_front_from_mates()
        front = src.instances[1]
        front.translate(0.0 * inch, 3.0 * inch, 0.0 * inch)
        text = (
            'Assembly("stack")\n'
            'back = Solid("back")\n'
            'front = Solid("front")\n'
            'AddConstraint(OnFront(front, back))\n'
        )
        asm, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        assert not any('emit-only' in w for w in skipped)
        assert not any('unknown constructor' in w for w in skipped)
        assert asm.instances[1].transform[1, 3] == pytest.approx(3.0 * INCH_SI)
        mate = solve_assembly(asm)
        assert mate.converged
        assert asm.instances[1].transform[1, 3] == pytest.approx(0.0, abs=1e-6)
        assert asm.instances[0].transform[1, 3] == pytest.approx(0.0, abs=1e-6)
        assert front.transform[1, 3] == pytest.approx(3.0 * INCH_SI)

    def test_distance_on_front_consumes_authored_gap(self):
        """Third-arg OnFront is authored OFFSET — never invented."""
        from kenforma.assembly.solver import solve_assembly

        src = _stack_in_front_from_mates()
        front = src.instances[1]
        front.translate(0.0 * inch, 3.0 * inch, 0.0 * inch)
        text = (
            'Assembly("stack")\n'
            'back = Solid("back")\n'
            'front = Solid("front")\n'
            'AddConstraint(OnFront(front, back, 0.25 * inch))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        mate = asm.mates[0]
        assert mate.kind.name == 'OFFSET'
        assert mate.offset_si == pytest.approx(0.25 * INCH_SI)
        assert mate.entity_a.name == '+Y'
        assert mate.entity_a.instance.name == 'back'
        assert mate.entity_b.name == '-Y'
        assert mate.entity_b.instance.name == 'front'
        placed, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        mate = solve_assembly(placed)
        assert mate.converged
        assert placed.instances[1].transform[1, 3] == pytest.approx(
            0.25 * INCH_SI, abs=1e-6)
        assert placed.instances[0].transform[1, 3] == pytest.approx(
            0.0, abs=1e-6)
        assert front.transform[1, 3] == pytest.approx(3.0 * INCH_SI)

    def test_drawing_child_on_front_consumes(self):
        """Drawing-child Assembly OnFront flatten stays beside the leftover."""
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'back = Solid("back")\n'
            'front = Solid("front")\n'
            'AddConstraint(OnFront(front, back))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'OnFront' in w and 'emit-only' in w
            for w in result.warnings)
        assert not any('unknown constructor' in w for w in result.warnings)
        assert result.translations['front'][1] == pytest.approx(0.0, abs=1e-6)

    def test_sketch_abutting_front_refuse_and_on_front_refuse_are_not_one_skip(self):
        """Sketch AbuttingFront refuse and OnFront refuse are not one skip."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((2.0 * inch, 0.0 * inch))\n'
            'D = Point((2.0 * inch, 1.0 * inch), fixed=True)\n'
            'AddConstraint(AbuttingFront(A, B))\n'
            'AddConstraint(OnFront(C, D))\n'
        )
        result = solve_aidl(text)
        assert any(
            'sketch OnFront is not a residual' in w
            and 'no AABB invent' in w
            for w in result.warnings)
        assert any(
            'sketch AbuttingFront is not a residual' in w
            and 'no AABB invent' in w
            for w in result.warnings)
        assert not any(
            'sketch OnFront is not a residual' in w
            and 'sketch AbuttingFront is not a residual' in w
            for w in result.warnings)

    def test_sketch_aligned_with_stays_unknown_beside_after_next_leftover_slot(self):
        """Sketch XY has no AlignedWith residual — leftover-slot-after-next refuse."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'AddConstraint(AlignedWith(A, B))\n'
        )
        result = solve_aidl(text)
        assert any(
            'unknown constructor' in w
            and 'AlignedWith' in w
            and 'not a first-class leftover after CenteredWith' in w
            for w in result.warnings)
        assert not any(
            'sketch OnFront is not a residual' in w
            for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)

    def test_empty_drawing_root_hole_still_skips_beside_after_next_leftover_slot(self):
        """#1321 empty Drawing-root Hole still skips; leftover-slot-after-next is not a fake bore."""
        result = solve_aidl(
            'Drawing("sheet")\n'
            'h = Hole("h")\n'
        )
        assert result.converged
        assert any(
            'Hole' in w and 'skips' in w for w in result.warnings)
        refused = solve_aidl(
            'Assembly("stack")\n'
            'back = Solid("back")\n'
            'front = Solid("front")\n'
            'AddConstraint(AlignedWith(front, back))\n'
        )
        assert any(
            'unknown constructor' in w and 'AlignedWith' in w
            for w in refused.warnings)

    def test_part_hole_emit_stays_circle_not_after_next_leftover_slot_name(self):
        """Kenforma Part.hole emit does not invent leftover-slot-after-next names."""
        text = emit_aidl(_plate_with_hole())
        assert 'TransverselyAligned' not in text
        assert 'AlignedWith' not in text
        assert 'OnFront' not in text
        assert 'AbuttingFront' not in text
        assert 'Atop' not in text
        assert 'spotface' not in text
        assert 'AddConstraint(Diameter(Hole1_circ, 9.0 * mm))\n' in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()

    def test_empty_drawing_root_hole_still_skips_beside_on_front(self):
        """#1321 empty Drawing-root Hole still skips; OnFront is not a fake bore."""
        result = solve_aidl(
            'Drawing("sheet")\n'
            'h = Hole("h")\n'
        )
        assert result.converged
        assert any(
            'Hole' in w and 'skips' in w for w in result.warnings)
        refused = solve_aidl(
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'AddConstraint(OnFront(A, B))\n'
        )
        assert any(
            'OnFront' in w and 'no AABB invent' in w
            for w in refused.warnings)

    def test_part_hole_emit_stays_circle_not_on_front(self):
        """Kenforma Part.hole emit does not invent OnFront or leftover-slot names."""
        text = emit_aidl(_plate_with_hole())
        assert 'OnFront' not in text
        assert 'AbuttingFront' not in text
        assert 'Atop' not in text
        assert 'OnTop' not in text
        assert 'AbuttingTop' not in text
        assert 'TransverselyAligned' not in text
        assert 'AlignedWith' not in text
        assert 'spotface' not in text
        assert 'AddConstraint(Diameter(Hole1_circ, 9.0 * mm))\n' in text
        result = solve_aidl(text)
        assert result.status.name == 'CONVERGED', result.summary()
