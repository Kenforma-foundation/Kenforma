"""AIDL comparative-mate honesty.

Shorter, narrower, deeper, shallower, contains, centered, inside,
wider, in-front, higher, lower, further, forward, backward, the
fully-* family, face alignment, and width/height/depth. Each either
consumes the authored relation or refuses. A bbox is not an authored
Width, Height, or Depth.

Split from ``tests/test_aidl_solve.py`` (SG3a-S3). These classes sat
after the leftover chain, including the tail past the 51.4 MB cutoff.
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
    _inch_box,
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
    _wider_from_mates,
    _deeper_from_mates,
    _inside_from_mates,
    _centered_from_mates,
    _wrap_as_drawing,
)

class TestAidlShorterHonesty:
    """Named Shorter consume or honest refuse — no AABB invent."""

    def test_assembly_from_aidl_reconstructs_shorter_as_inverse_taller(self):
        """Shorter(bracket, plate) shares −Z as Taller(plate, bracket)."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Shorter(bracket, plate))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        mate = asm.mates[0]
        assert mate.kind.name == 'COINCIDENT'
        assert mate.entity_a.name == '-Z'
        assert mate.entity_a.instance.name == 'plate'
        assert mate.entity_b.name == '-Z'
        assert mate.entity_b.instance.name == 'bracket'

    def test_shorter_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Shorter(bracket, plate))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert result.translations['bracket'][2] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['plate'][2] == pytest.approx(0.0, abs=1e-9)

    def test_shorter_moves_the_free_instance(self):
        """Authored Shorter is inverse Taller — same −Z datum."""
        from kenforma.assembly.solver import solve_assembly

        src = _taller_from_mates()
        plate = src.instances[1]
        plate.translate(0.0 * inch, 0.0 * inch, 3.0 * inch)
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Shorter(bracket, plate))\n'
        )
        asm, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        assert not any('emit-only' in w for w in skipped)
        assert asm.instances[1].transform[2, 3] == pytest.approx(3.0 * INCH_SI)
        mate = solve_assembly(asm)
        assert mate.converged
        assert asm.instances[1].transform[2, 3] == pytest.approx(0.0, abs=1e-6)
        assert asm.instances[0].transform[2, 3] == pytest.approx(0.0, abs=1e-6)
        assert plate.transform[2, 3] == pytest.approx(3.0 * INCH_SI)

    def test_distance_shorter_consumes_authored_gap(self):
        """Third-arg Shorter is authored plus-face OFFSET — never invented."""
        from kenforma.assembly.solver import solve_assembly

        src = _taller_from_mates()
        plate = src.instances[1]
        plate.translate(0.0 * inch, 0.0 * inch, 3.0 * inch)
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Shorter(bracket, plate, 1.0 * inch))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 2
        minus = next(m for m in asm.mates if m.kind.name == 'COINCIDENT')
        plus = next(m for m in asm.mates if m.kind.name == 'OFFSET')
        assert minus.entity_a.name == '-Z'
        assert minus.entity_b.name == '-Z'
        assert minus.entity_a.instance.name == 'plate'
        assert minus.entity_b.instance.name == 'bracket'
        assert plus.entity_a.name == '+Z'
        assert plus.entity_b.name == '+Z'
        assert plus.entity_a.instance.name == 'bracket'
        assert plus.entity_b.instance.name == 'plate'
        assert plus.offset_si == pytest.approx(INCH_SI)
        placed, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        mate = solve_assembly(placed)
        assert mate.converged
        assert placed.instances[1].transform[2, 3] == pytest.approx(
            0.0, abs=1e-6)
        assert placed.instances[0].transform[2, 3] == pytest.approx(
            0.0, abs=1e-6)
        assert plate.transform[2, 3] == pytest.approx(3.0 * INCH_SI)

    def test_bare_number_shorter_gap_is_refused_not_invented(self):
        """A unitless third argument is not a length — refuse, do not flush."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Shorter(bracket, plate, 1.0))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert any('length Quantity' in w for w in skipped)
        assert asm.mates == []

    def test_drawing_child_shorter_consumes(self):
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Shorter(bracket, plate))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'Shorter' in w and 'emit-only' in w for w in result.warnings)
        assert result.translations['plate'][2] == pytest.approx(0.0, abs=1e-6)

    def test_honest_taller_still_consumes_beside_authored_shorter(self):
        """Taller emit still consumes; authored Shorter is the inverse spelling."""
        src = _taller_from_mates()
        text = emit_aidl(src)
        assert 'AddConstraint(Taller(plate, bracket, 1.0 * inch))\n' in text
        assert 'Shorter' not in text
        result = solve_aidl(src)
        assert result.converged, result.summary()
        assert not any(
            'Taller' in w and 'emit-only' in w for w in result.warnings)

    def test_honest_taller_still_consumes_beside_a_shorter_refuse(self):
        """Line-line Taller still moves; authored sketch Shorter stays refused."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((0.0 * inch, 1.0 * inch))\n'
            'C = Point((2.0 * inch, 0.0 * inch), fixed=True)\n'
            'D = Point((2.0 * inch, 4.0 * inch), fixed=True)\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(C, D)\n'
            'P = Point((4.0 * inch, 0.5 * inch))\n'
            'Q = Point((4.0 * inch, 2.0 * inch), fixed=True)\n'
            'AddConstraint(Vertical(L1))\n'
            'AddConstraint(Vertical(L2))\n'
            'AddConstraint(Taller(L1, L2))\n'
            'AddConstraint(Shorter(P, Q))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Shorter' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any(
            'sketch Taller' in w and 'AABB' in w for w in result.warnings)
        _ax, ay = result.positions['A']
        _bx, by = result.positions['B']
        _cx, cy = result.positions['C']
        _dx, dy = result.positions['D']
        assert abs(dy - cy) == pytest.approx(4.0 * INCH_SI, abs=1e-6)
        assert abs(by - ay) >= abs(dy - cy) - 1e-6
        assert abs(by - ay) != pytest.approx(1.0 * INCH_SI, abs=1e-4)
        px, py = result.positions['P']
        assert px == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert py == pytest.approx(0.5 * INCH_SI, rel=1e-9)

class TestAidlNarrowerHonesty:
    """Named Narrower consume or honest refuse — no AABB invent."""

    def test_assembly_from_aidl_reconstructs_narrower_as_inverse_wider(self):
        """Narrower(bracket, plate) shares −X as Wider(plate, bracket)."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Narrower(bracket, plate))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        mate = asm.mates[0]
        assert mate.kind.name == 'COINCIDENT'
        assert mate.entity_a.name == '-X'
        assert mate.entity_a.instance.name == 'plate'
        assert mate.entity_b.name == '-X'
        assert mate.entity_b.instance.name == 'bracket'

    def test_narrower_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Narrower(bracket, plate))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert result.translations['bracket'][0] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['plate'][0] == pytest.approx(0.0, abs=1e-9)

    def test_narrower_moves_the_free_instance(self):
        """Authored Narrower is inverse Wider — same −X datum."""
        from kenforma.assembly.solver import solve_assembly

        src = _wider_from_mates()
        plate = src.instances[1]
        plate.translate(4.0 * inch, 0.0 * inch, 0.0 * inch)
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Narrower(bracket, plate))\n'
        )
        asm, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        assert not any('emit-only' in w for w in skipped)
        assert asm.instances[1].transform[0, 3] == pytest.approx(4.0 * INCH_SI)
        mate = solve_assembly(asm)
        assert mate.converged
        assert asm.instances[1].transform[0, 3] == pytest.approx(0.0, abs=1e-6)
        assert asm.instances[0].transform[0, 3] == pytest.approx(0.0, abs=1e-6)
        assert plate.transform[0, 3] == pytest.approx(4.0 * INCH_SI)

    def test_distance_narrower_consumes_authored_gap(self):
        """Third-arg Narrower is authored plus-face OFFSET — never invented."""
        from kenforma.assembly.solver import solve_assembly

        src = _wider_from_mates()
        plate = src.instances[1]
        plate.translate(4.0 * inch, 0.0 * inch, 0.0 * inch)
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Narrower(bracket, plate, 1.0 * inch))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 2
        minus = next(m for m in asm.mates if m.kind.name == 'COINCIDENT')
        plus = next(m for m in asm.mates if m.kind.name == 'OFFSET')
        assert minus.entity_a.name == '-X'
        assert minus.entity_b.name == '-X'
        assert minus.entity_a.instance.name == 'plate'
        assert minus.entity_b.instance.name == 'bracket'
        assert plus.entity_a.name == '+X'
        assert plus.entity_b.name == '+X'
        assert plus.entity_a.instance.name == 'bracket'
        assert plus.entity_b.instance.name == 'plate'
        assert plus.offset_si == pytest.approx(INCH_SI)
        placed, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        mate = solve_assembly(placed)
        assert mate.converged
        assert placed.instances[1].transform[0, 3] == pytest.approx(
            0.0, abs=1e-6)
        assert placed.instances[0].transform[0, 3] == pytest.approx(
            0.0, abs=1e-6)
        assert plate.transform[0, 3] == pytest.approx(4.0 * INCH_SI)

    def test_drawing_child_narrower_consumes(self):
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Narrower(bracket, plate))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'Narrower' in w and 'emit-only' in w for w in result.warnings)
        assert result.translations['plate'][0] == pytest.approx(0.0, abs=1e-6)

    def test_sketch_point_narrower_is_refused_geometry_unchanged(self):
        """Sketch XY has no Narrower residual — do not invent a size hinge."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'AddConstraint(Narrower(A, B))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Narrower' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)

class TestAidlDeeperHonesty:
    """Named Deeper consume or honest refuse — no AABB invent."""

    def test_assembly_from_aidl_reconstructs_deeper_as_minus_y_datum(self):
        """Deeper(plate, bracket) shares −Y the way Taller shares −Z."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Deeper(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        mate = asm.mates[0]
        assert mate.kind.name == 'COINCIDENT'
        assert mate.entity_a.name == '-Y'
        assert mate.entity_a.instance.name == 'plate'
        assert mate.entity_b.name == '-Y'
        assert mate.entity_b.instance.name == 'bracket'

    def test_deeper_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Deeper(plate, bracket))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert result.translations['bracket'][1] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['plate'][1] == pytest.approx(0.0, abs=1e-9)

    def test_deeper_moves_the_free_instance(self):
        """Authored Deeper shares the −Y datum — plus-face gap is not invented."""
        from kenforma.assembly.solver import solve_assembly

        src = _deeper_from_mates()
        plate = src.instances[1]
        plate.translate(0.0 * inch, 4.0 * inch, 0.0 * inch)
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Deeper(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        assert not any('emit-only' in w for w in skipped)
        assert asm.instances[1].transform[1, 3] == pytest.approx(4.0 * INCH_SI)
        mate = solve_assembly(asm)
        assert mate.converged
        assert asm.instances[1].transform[1, 3] == pytest.approx(0.0, abs=1e-6)
        assert asm.instances[0].transform[1, 3] == pytest.approx(0.0, abs=1e-6)
        assert plate.transform[1, 3] == pytest.approx(4.0 * INCH_SI)

    def test_distance_deeper_consumes_authored_gap(self):
        """Third-arg Deeper is authored plus-face OFFSET — never invented."""
        from kenforma.assembly.solver import solve_assembly

        src = _deeper_from_mates()
        plate = src.instances[1]
        plate.translate(0.0 * inch, 4.0 * inch, 0.0 * inch)
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Deeper(plate, bracket, 1.0 * inch))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 2
        minus = next(m for m in asm.mates if m.kind.name == 'COINCIDENT')
        plus = next(m for m in asm.mates if m.kind.name == 'OFFSET')
        assert minus.entity_a.name == '-Y'
        assert minus.entity_b.name == '-Y'
        assert minus.entity_a.instance.name == 'plate'
        assert minus.entity_b.instance.name == 'bracket'
        assert plus.entity_a.name == '+Y'
        assert plus.entity_b.name == '+Y'
        assert plus.entity_a.instance.name == 'bracket'
        assert plus.entity_b.instance.name == 'plate'
        assert plus.offset_si == pytest.approx(INCH_SI)
        placed, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        mate = solve_assembly(placed)
        assert mate.converged
        assert placed.instances[1].transform[1, 3] == pytest.approx(
            0.0, abs=1e-6)
        assert placed.instances[0].transform[1, 3] == pytest.approx(
            0.0, abs=1e-6)
        assert plate.transform[1, 3] == pytest.approx(4.0 * INCH_SI)

    def test_drawing_child_deeper_consumes(self):
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Deeper(plate, bracket))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'Deeper' in w and 'emit-only' in w for w in result.warnings)
        assert result.translations['plate'][1] == pytest.approx(0.0, abs=1e-6)

    def test_sketch_point_deeper_is_refused_geometry_unchanged(self):
        """Sketch XY has no Deeper residual — do not invent a size hinge."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'AddConstraint(Deeper(A, B))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Deeper' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)

class TestAidlShallowerHonesty:
    """Named Shallower consume or honest refuse — no AABB invent."""

    def test_assembly_from_aidl_reconstructs_shallower_as_inverse_deeper(self):
        """Shallower(bracket, plate) shares −Y as Deeper(plate, bracket)."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Shallower(bracket, plate))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 1
        mate = asm.mates[0]
        assert mate.kind.name == 'COINCIDENT'
        assert mate.entity_a.name == '-Y'
        assert mate.entity_a.instance.name == 'plate'
        assert mate.entity_b.name == '-Y'
        assert mate.entity_b.instance.name == 'bracket'

    def test_shallower_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Shallower(bracket, plate))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert result.translations['bracket'][1] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['plate'][1] == pytest.approx(0.0, abs=1e-9)

    def test_shallower_moves_the_free_instance(self):
        """Authored Shallower is inverse Deeper — same −Y datum."""
        from kenforma.assembly.solver import solve_assembly

        src = _deeper_from_mates()
        plate = src.instances[1]
        plate.translate(0.0 * inch, 4.0 * inch, 0.0 * inch)
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Shallower(bracket, plate))\n'
        )
        asm, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        assert not any('emit-only' in w for w in skipped)
        assert asm.instances[1].transform[1, 3] == pytest.approx(4.0 * INCH_SI)
        mate = solve_assembly(asm)
        assert mate.converged
        assert asm.instances[1].transform[1, 3] == pytest.approx(0.0, abs=1e-6)
        assert asm.instances[0].transform[1, 3] == pytest.approx(0.0, abs=1e-6)
        assert plate.transform[1, 3] == pytest.approx(4.0 * INCH_SI)

    def test_distance_shallower_consumes_authored_gap(self):
        """Third-arg Shallower is authored plus-face OFFSET — never invented."""
        from kenforma.assembly.solver import solve_assembly

        src = _deeper_from_mates()
        plate = src.instances[1]
        plate.translate(0.0 * inch, 4.0 * inch, 0.0 * inch)
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Shallower(bracket, plate, 1.0 * inch))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 2
        minus = next(m for m in asm.mates if m.kind.name == 'COINCIDENT')
        plus = next(m for m in asm.mates if m.kind.name == 'OFFSET')
        assert minus.entity_a.name == '-Y'
        assert minus.entity_b.name == '-Y'
        assert minus.entity_a.instance.name == 'plate'
        assert minus.entity_b.instance.name == 'bracket'
        assert plus.entity_a.name == '+Y'
        assert plus.entity_b.name == '+Y'
        assert plus.entity_a.instance.name == 'bracket'
        assert plus.entity_b.instance.name == 'plate'
        assert plus.offset_si == pytest.approx(INCH_SI)
        placed, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        mate = solve_assembly(placed)
        assert mate.converged
        assert placed.instances[1].transform[1, 3] == pytest.approx(
            0.0, abs=1e-6)
        assert placed.instances[0].transform[1, 3] == pytest.approx(
            0.0, abs=1e-6)
        assert plate.transform[1, 3] == pytest.approx(4.0 * INCH_SI)

    def test_drawing_child_shallower_consumes(self):
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Shallower(bracket, plate))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'Shallower' in w and 'emit-only' in w for w in result.warnings)
        assert result.translations['plate'][1] == pytest.approx(0.0, abs=1e-6)

    def test_sketch_point_shallower_is_refused_geometry_unchanged(self):
        """Sketch XY has no Shallower residual — do not invent a size hinge."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'AddConstraint(Shallower(A, B))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Shallower' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)

class TestAidlContainsHonesty:
    """Named Contains consume or honest refuse — no AABB invent.

    Contains is AIDL's planar nest inverse (deGravity/aidl;
    two-axis ``±X``/``±Z`` HINGE, swapped operands). Full nest
    inverse sibling after Inside (#1109). Assembly / Drawing
    consume both planar hinges as inverse Inside (#893 / #826).
    Sketch Contains has no residual — a bbox nest is not
    invented. Emit of HorizontallyContains / VerticallyContains
    / LongitudinallyContains and of Inside / Taller / Wider /
    Centered stays those names — Contains is not invented from
    one axis, AABB, or pose.
    """

    def test_assembly_from_aidl_reconstructs_contains_as_inverse_inside(self):
        """Contains(bracket, plate) hinges as Inside(plate, bracket)."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Contains(bracket, plate))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 4
        assert {m.kind.name for m in asm.mates} == {'HINGE'}
        assert {m.entity_a.name for m in asm.mates} == {
            '+X', '-X', '+Z', '-Z'}
        assert {m.entity_b.name for m in asm.mates} == {
            '+X', '-X', '+Z', '-Z'}
        assert all(m.entity_a.instance.name == 'bracket' for m in asm.mates)
        assert all(m.entity_b.instance.name == 'plate' for m in asm.mates)
        assert all(m.offset_si == pytest.approx(0.0) for m in asm.mates)

    def test_contains_moves_xz_only(self):
        """Planar ±X/±Z hinges (inverse Inside); Y is not an invented third axis."""
        from kenforma.assembly.solver import solve_assembly

        src = _two_solids()[0]
        plate = src.instances[1]
        plate.translate(2.0 * inch, 3.0 * inch, 1.0 * inch)
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Contains(bracket, plate))\n'
        )
        asm, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        assert {m.entity_a.name for m in asm.mates} == {'+X', '-X', '+Z', '-Z'}
        assert solve_assembly(asm).converged
        assert asm.instances[1].transform[0, 3] == pytest.approx(0.0, abs=1e-3)
        assert asm.instances[1].transform[2, 3] == pytest.approx(0.0, abs=1e-3)
        assert asm.instances[1].transform[0, 3] != pytest.approx(
            2.0 * INCH_SI, abs=1e-4)
        assert asm.instances[1].transform[2, 3] != pytest.approx(
            1.0 * INCH_SI, abs=1e-4)
        # Two-axis solve may couple a micron on Y; it is not a third nest.
        assert asm.instances[1].transform[1, 3] != pytest.approx(0.0, abs=1e-3)
        assert asm.instances[1].transform[1, 3] == pytest.approx(
            3.0 * INCH_SI, abs=1e-5)
        assert plate.transform[0, 3] == pytest.approx(2.0 * INCH_SI)
        assert plate.transform[1, 3] == pytest.approx(3.0 * INCH_SI)
        assert plate.transform[2, 3] == pytest.approx(1.0 * INCH_SI)

    def test_contains_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Contains(bracket, plate))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'Contains' in w and 'emit-only' in w for w in result.warnings)
        assert result.translations['bracket'][0] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['plate'][0] == pytest.approx(0.0, abs=1e-9)

    def test_contains_moves_the_free_instance(self):
        """Authored Contains is inverse Inside — same ±X/±Z hinges."""
        from kenforma.assembly.solver import solve_assembly

        src = _inside_from_mates()
        plate = src.instances[1]
        plate.translate(4.0 * inch, 0.0 * inch, 3.0 * inch)
        contains = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Contains(bracket, plate))\n'
        )
        inside = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Inside(plate, bracket))\n'
        )
        c_asm, c_skip = assembly_from_aidl(contains, source=src)
        i_asm, i_skip = assembly_from_aidl(inside, source=src)
        assert c_skip == []
        assert i_skip == []
        assert not any('emit-only' in w for w in c_skip)
        c_faces = {
            (m.entity_a.name, m.entity_a.instance.name, m.entity_b.instance.name)
            for m in c_asm.mates
        }
        i_faces = {
            (m.entity_a.name, m.entity_a.instance.name, m.entity_b.instance.name)
            for m in i_asm.mates
        }
        assert c_faces == i_faces
        assert solve_assembly(c_asm).converged
        assert solve_assembly(i_asm).converged
        assert c_asm.instances[1].transform[0, 3] == pytest.approx(
            i_asm.instances[1].transform[0, 3], abs=1e-6)
        assert c_asm.instances[1].transform[2, 3] == pytest.approx(
            i_asm.instances[1].transform[2, 3], abs=1e-6)
        assert plate.transform[0, 3] == pytest.approx(4.0 * INCH_SI)

    def test_sketch_longitudinally_contains_and_contains_refuses_are_not_one_skip(self):
        """Sketch LongitudinallyContains refuse and Contains refuse are not one skip."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((0.0 * inch, 4.0 * inch), fixed=True)\n'
            'C = Point((2.0 * inch, 0.0 * inch))\n'
            'D = Point((2.0 * inch, 1.0 * inch), fixed=True)\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(C, D)\n'
            'Q = Point((4.0 * inch, 0.5 * inch))\n'
            'R = Point((4.0 * inch, 2.0 * inch), fixed=True)\n'
            'AddConstraint(Contains(L2, L1))\n'
            'AddConstraint(LongitudinallyContains(Q, R))\n'
        )
        result = solve_aidl(text)
        assert any(
            'sketch Contains is not a residual' in w
            and 'no AABB invent' in w
            for w in result.warnings)
        assert any(
            'sketch LongitudinallyContains is not a residual' in w
            and 'no AABB invent' in w
            for w in result.warnings)
        assert not any(
            'sketch LongitudinallyContains is not a residual' in w
            and 'assembly Inside inverse' in w
            for w in result.warnings)
        cx, cy = result.positions['C']
        assert cx == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert cy == pytest.approx(0.0, abs=1e-12)
        qx, qy = result.positions['Q']
        assert qx == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert qy == pytest.approx(0.5 * INCH_SI, rel=1e-9)

    def test_distance_contains_consumes_authored_clearance(self):
        """Third-arg Contains is authored nest clearance — never invented."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Contains(bracket, plate, 0.25 * inch))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 4
        assert {m.kind.name for m in asm.mates} == {'HINGE'}
        assert all(
            m.offset_si == pytest.approx(-0.25 * INCH_SI) for m in asm.mates)
        assert all(m.entity_a.instance.name == 'bracket' for m in asm.mates)
        assert all(m.entity_b.instance.name == 'plate' for m in asm.mates)

    def test_bare_number_contains_clearance_is_refused_not_invented(self):
        """A unitless third argument is not a length — refuse, do not flush."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Contains(bracket, plate, 0.25))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert any('length Quantity' in w for w in skipped)
        assert asm.mates == []

    def test_drawing_child_contains_consumes(self):
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Contains(bracket, plate))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'Contains' in w and 'emit-only' in w for w in result.warnings)
        assert result.translations['plate'][0] == pytest.approx(0.0, abs=1e-6)

    def test_contains_hinges_re_emit_as_inside(self):
        """Consumed Contains mates re-emit Inside — Contains is not invented."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Contains(bracket, plate))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        emitted = emit_aidl(asm)
        assert 'Contains' not in emitted
        assert 'AddConstraint(Inside(plate, bracket))\n' in emitted

    def test_honest_inside_still_consumes_beside_a_contains_refuse(self):
        """Two-circle Inside still moves; authored sketch Contains stays refused."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((3.0 * inch, 0.0 * inch))\n'
            'inner = Circle(P, 0.5 * inch)\n'
            'outer = Circle(O, 2.0 * inch)\n'
            'Spoke = Line(O, P)\n'
            'Q = Point((4.0 * inch, 0.5 * inch))\n'
            'R = Point((4.0 * inch, 2.0 * inch), fixed=True)\n'
            'AddConstraint(Horizontal(Spoke))\n'
            'AddConstraint(Diameter(inner, 1.0 * inch))\n'
            'AddConstraint(Diameter(outer, 4.0 * inch))\n'
            'AddConstraint(Inside(inner, outer))\n'
            'AddConstraint(Contains(Q, R))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Contains' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any(
            'sketch Inside' in w and 'AABB' in w for w in result.warnings)
        px, py = result.positions['P']
        ox, oy = result.positions['O']
        d = math.hypot(px - ox, py - oy)
        assert d <= (2.0 - 0.5) * INCH_SI + 1e-6
        assert px != pytest.approx(3.0 * INCH_SI, abs=1e-4)
        qx, qy = result.positions['Q']
        assert qx == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert qy == pytest.approx(0.5 * INCH_SI, rel=1e-9)

class TestAidlHorizontallyCenteredHonesty:
    """Named HorizontallyCentered consume or honest refuse — no AABB invent.

    HorizontallyCentered is AIDL's Aligned horizontal midplane
    (deGravity/aidl; one-axis ``+X``). First unused Aligned-family
    sibling after the six face primaries close with BackAligned.
    Assembly consume is the ``+X`` midplane only. Sketch
    HorizontallyCentered has no residual. Emit of Centered /
    Wider stays those names — HorizontallyCentered is not
    invented from AABB or pose.
    """

    def test_assembly_from_aidl_reconstructs_one_x_midplane(self):
        """HorizontallyCentered(plate, bracket) is the +X midplane only."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(HorizontallyCentered(plate, bracket))\n'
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

    def test_horizontally_centered_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(HorizontallyCentered(plate, bracket))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'HorizontallyCentered' in w and 'emit-only' in w
            for w in result.warnings)
        assert result.translations['plate'][0] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['bracket'][0] == pytest.approx(0.0, abs=1e-9)

    def test_horizontally_centered_moves_x_only(self):
        """One-axis +X midplane; Z is not a second invented axis."""
        from kenforma.assembly.solver import solve_assembly

        src = _two_solids()[0]
        plate = src.instances[1]
        plate.translate(2.0 * inch, 0.0 * inch, 3.0 * inch)
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(HorizontallyCentered(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        assert len(asm.mates) == 1
        assert {m.entity_a.name for m in asm.mates} == {'+X'}
        assert solve_assembly(asm).converged
        # One residual from a 2 in start; X is driven, Z is not invented.
        assert asm.instances[1].transform[0, 3] == pytest.approx(0.0, abs=1e-3)
        assert asm.instances[1].transform[0, 3] != pytest.approx(
            2.0 * INCH_SI, abs=1e-4)
        assert asm.instances[1].transform[2, 3] == pytest.approx(
            3.0 * INCH_SI, abs=1e-6)
        assert plate.transform[0, 3] == pytest.approx(2.0 * INCH_SI)
        assert plate.transform[2, 3] == pytest.approx(3.0 * INCH_SI)

    def test_horizontally_centered_third_arg_is_refused(self):
        """HorizontallyCentered is midplane equality — a size is not invented."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(HorizontallyCentered(plate, bracket, 0.25 * inch))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert any(
            'HorizontallyCentered' in w and 'not invented' in w
            for w in skipped)
        assert asm.mates == []

    def test_drawing_child_horizontally_centered_consumes(self):
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(HorizontallyCentered(plate, bracket))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'HorizontallyCentered' in w and 'emit-only' in w
            for w in result.warnings)
        assert result.translations['plate'][0] == pytest.approx(0.0, abs=1e-6)

    def test_honest_centered_still_consumes_beside_a_horizontally_refuse(self):
        """Circle Centered still moves; authored sketch HorizontallyCentered stays refused."""
        text = (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((3.0 * inch, 1.0 * inch))\n'
            'inner = Circle(P, 0.5 * inch)\n'
            'outer = Circle(O, 2.0 * inch)\n'
            'Q = Point((4.0 * inch, 0.5 * inch))\n'
            'R = Point((4.0 * inch, 2.0 * inch), fixed=True)\n'
            'AddConstraint(Diameter(inner, 1.0 * inch))\n'
            'AddConstraint(Diameter(outer, 4.0 * inch))\n'
            'AddConstraint(Centered(inner, outer))\n'
            'AddConstraint(HorizontallyCentered(Q, R))\n'
        )
        result = solve_aidl(text)
        assert any(
            'HorizontallyCentered' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any(
            'sketch Centered' in w and 'AABB' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(0.0, abs=1e-6)
        assert py == pytest.approx(0.0, abs=1e-6)
        qx, qy = result.positions['Q']
        assert qx == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert qy == pytest.approx(0.5 * INCH_SI, rel=1e-9)

class TestAidlVerticallyCenteredHonesty:
    """Named VerticallyCentered consume or honest refuse — no AABB invent.

    VerticallyCentered is AIDL's Aligned vertical midplane
    (deGravity/aidl; one-axis ``+Y``). First unused Aligned-family
    sibling after HorizontallyCentered. Assembly consume is the
    ``+Y`` midplane only. Sketch VerticallyCentered has no
    residual. Emit of Centered / Deeper stays those names —
    VerticallyCentered is not invented from AABB or pose.
    """

    def test_assembly_from_aidl_reconstructs_one_y_midplane(self):
        """VerticallyCentered(plate, bracket) is the +Y midplane only."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(VerticallyCentered(plate, bracket))\n'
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

    def test_vertically_centered_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(VerticallyCentered(plate, bracket))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'VerticallyCentered' in w and 'emit-only' in w
            for w in result.warnings)
        assert result.translations['plate'][1] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['bracket'][1] == pytest.approx(0.0, abs=1e-9)

    def test_vertically_centered_moves_y_only(self):
        """One-axis +Y midplane; X and Z are not invented axes."""
        from kenforma.assembly.solver import solve_assembly

        src = _two_solids()[0]
        plate = src.instances[1]
        plate.translate(2.0 * inch, 3.0 * inch, 1.0 * inch)
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(VerticallyCentered(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        assert len(asm.mates) == 1
        assert {m.entity_a.name for m in asm.mates} == {'+Y'}
        assert solve_assembly(asm).converged
        # One residual from a 3 in start; Y is driven, X/Z are not invented.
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

    def test_drawing_child_vertically_centered_consumes(self):
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(VerticallyCentered(plate, bracket))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'VerticallyCentered' in w and 'emit-only' in w
            for w in result.warnings)
        assert result.translations['plate'][1] == pytest.approx(0.0, abs=1e-6)

class TestAidlLongitudinallyCenteredHonesty:
    """Named LongitudinallyCentered consume or honest refuse — no AABB invent.

    LongitudinallyCentered is AIDL's Aligned longitudinal midplane
    (deGravity/aidl; one-axis ``+Z``). First unused Aligned-family
    sibling after VerticallyCentered — closes the H/V/L Centered
    trio. Assembly consume is the ``+Z`` midplane only. Sketch
    LongitudinallyCentered has no residual. Emit of Centered /
    Taller stays those names — LongitudinallyCentered is not
    invented from AABB or pose.
    """

    def test_assembly_from_aidl_reconstructs_one_z_midplane(self):
        """LongitudinallyCentered(plate, bracket) is the +Z midplane only."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(LongitudinallyCentered(plate, bracket))\n'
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

    def test_longitudinally_centered_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(LongitudinallyCentered(plate, bracket))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'LongitudinallyCentered' in w and 'emit-only' in w
            for w in result.warnings)
        assert result.translations['plate'][2] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['bracket'][2] == pytest.approx(0.0, abs=1e-9)

    def test_longitudinally_centered_moves_z_only(self):
        """One-axis +Z midplane; X and Y are not invented axes."""
        from kenforma.assembly.solver import solve_assembly

        src = _two_solids()[0]
        plate = src.instances[1]
        plate.translate(2.0 * inch, 3.0 * inch, 1.0 * inch)
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(LongitudinallyCentered(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        assert len(asm.mates) == 1
        assert {m.entity_a.name for m in asm.mates} == {'+Z'}
        assert solve_assembly(asm).converged
        # One residual from a 1 in start; Z is driven, X/Y are not invented.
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

    def test_drawing_child_longitudinally_centered_consumes(self):
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(LongitudinallyCentered(plate, bracket))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'LongitudinallyCentered' in w and 'emit-only' in w
            for w in result.warnings)
        assert result.translations['plate'][2] == pytest.approx(0.0, abs=1e-6)

    def test_sketch_vertically_and_longitudinally_centered_refuses_are_not_one_skip(self):
        """Sketch VerticallyCentered refuse and LongitudinallyCentered refuse are not one skip."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((0.0 * inch, 4.0 * inch), fixed=True)\n'
            'C = Point((2.0 * inch, 0.0 * inch))\n'
            'D = Point((2.0 * inch, 1.0 * inch), fixed=True)\n'
            'AddConstraint(VerticallyCentered(A, B))\n'
            'AddConstraint(LongitudinallyCentered(C, D))\n'
        )
        result = solve_aidl(text)
        assert any(
            'sketch LongitudinallyCentered is not a residual' in w
            and 'no AABB invent' in w
            for w in result.warnings)
        assert any(
            'sketch VerticallyCentered is not a residual' in w
            and 'no AABB invent' in w
            for w in result.warnings)
        assert not any(
            'sketch VerticallyCentered is not a residual' in w
            and 'sketch LongitudinallyCentered is not a residual' in w
            for w in result.warnings)

class TestAidlCenteredHonesty:
    """Named Centered consume or honest refuse — no AABB invent.

    Centered is AIDL's Aligned planar midplane (deGravity/aidl;
    two-axis ``+X``/``+Z``). Full midplane sibling after the
    H/V/L Centered trio closed by LongitudinallyCentered.
    Assembly / Drawing consume both planar midplanes (#798).
    Sketch Centered consumes the planar-combo residual
    (circle centres / line midpoints) and refuses mixed /
    point — a bbox centre is not invented. Emit of
    HorizontallyCentered / VerticallyCentered /
    LongitudinallyCentered and of Taller / Wider stays
    those names — Centered is not invented from one axis
    or AABB.
    """

    def test_assembly_from_aidl_reconstructs_planar_xz_midplanes(self):
        """Centered(plate, bracket) is the +X and +Z midplanes."""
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
        assert {m.entity_a.name for m in asm.mates} == {'+X', '+Z'}
        assert {m.entity_b.name for m in asm.mates} == {'+X', '+Z'}
        assert all(m.entity_a.instance.name == 'plate' for m in asm.mates)
        assert all(m.entity_b.instance.name == 'bracket' for m in asm.mates)

    def test_centered_moves_xz_only(self):
        """Planar +X/+Z midplanes; Y is not an invented third axis."""
        from kenforma.assembly.solver import solve_assembly

        src = _two_solids()[0]
        plate = src.instances[1]
        plate.translate(2.0 * inch, 3.0 * inch, 1.0 * inch)
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Centered(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        assert {m.entity_a.name for m in asm.mates} == {'+X', '+Z'}
        assert solve_assembly(asm).converged
        assert asm.instances[1].transform[0, 3] == pytest.approx(0.0, abs=1e-3)
        assert asm.instances[1].transform[2, 3] == pytest.approx(0.0, abs=1e-3)
        assert asm.instances[1].transform[0, 3] != pytest.approx(
            2.0 * INCH_SI, abs=1e-4)
        assert asm.instances[1].transform[2, 3] != pytest.approx(
            1.0 * INCH_SI, abs=1e-4)
        # Two-axis solve may couple a micron on Y; it is not a third midplane.
        assert asm.instances[1].transform[1, 3] != pytest.approx(0.0, abs=1e-3)
        assert asm.instances[1].transform[1, 3] == pytest.approx(
            3.0 * INCH_SI, abs=1e-5)
        assert plate.transform[0, 3] == pytest.approx(2.0 * INCH_SI)
        assert plate.transform[1, 3] == pytest.approx(3.0 * INCH_SI)
        assert plate.transform[2, 3] == pytest.approx(1.0 * INCH_SI)

    def test_sketch_longitudinally_centered_and_mixed_centered_refuses_are_not_one_skip(self):
        """Sketch LongitudinallyCentered refuse and mixed Centered refuse are not one skip."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((0.0 * inch, 4.0 * inch))\n'
            'O = Point((3.0 * inch, 1.0 * inch), fixed=True)\n'
            'L1 = Line(A, B)\n'
            'outer = Circle(O, 2.0 * inch)\n'
            'C = Point((2.0 * inch, 0.0 * inch))\n'
            'D = Point((2.0 * inch, 1.0 * inch), fixed=True)\n'
            'AddConstraint(Centered(L1, outer))\n'
            'AddConstraint(LongitudinallyCentered(C, D))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Centered' in w and 'mixed' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert any(
            'sketch LongitudinallyCentered is not a residual' in w
            and 'no AABB invent' in w
            for w in result.warnings)
        assert not any(
            'sketch LongitudinallyCentered is not a residual' in w
            and 'mixed' in w
            for w in result.warnings)
        _bx, by = result.positions['B']
        assert by == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        cx, cy = result.positions['C']
        assert cx == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert cy == pytest.approx(0.0, abs=1e-12)

class TestAidlInsideHonesty:
    """Named Inside consume or honest refuse — no AABB invent.

    Inside is AIDL's planar nest (deGravity/aidl; two-axis
    ``±X``/``±Z`` HINGE). Full nest sibling after the H/V/L
    Inside trio closed by LongitudinallyInside. Assembly /
    Drawing consume both planar hinges (#794 / #826). Sketch
    Inside consumes the planar-combo residual (two-circle
    containment) and refuses line-line / mixed / point — a
    bbox nest is not invented. Emit of HorizontallyInside /
    VerticallyInside / LongitudinallyInside and of Taller /
    Wider / Centered stays those names — Inside is not
    invented from one axis or AABB.
    """

    def test_assembly_from_aidl_reconstructs_planar_xz_hinges(self):
        """Inside(plate, bracket) is the ±X and ±Z nest."""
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
        assert {m.entity_a.name for m in asm.mates} == {'+X', '-X', '+Z', '-Z'}
        assert {m.entity_b.name for m in asm.mates} == {'+X', '-X', '+Z', '-Z'}
        assert all(m.entity_a.instance.name == 'bracket' for m in asm.mates)
        assert all(m.entity_b.instance.name == 'plate' for m in asm.mates)
        assert all(m.offset_si == pytest.approx(0.0) for m in asm.mates)

    def test_inside_moves_xz_only(self):
        """Planar ±X/±Z hinges; Y is not an invented third axis."""
        from kenforma.assembly.solver import solve_assembly

        src = _two_solids()[0]
        plate = src.instances[1]
        plate.translate(2.0 * inch, 3.0 * inch, 1.0 * inch)
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Inside(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        assert {m.entity_a.name for m in asm.mates} == {'+X', '-X', '+Z', '-Z'}
        assert solve_assembly(asm).converged
        assert asm.instances[1].transform[0, 3] == pytest.approx(0.0, abs=1e-3)
        assert asm.instances[1].transform[2, 3] == pytest.approx(0.0, abs=1e-3)
        assert asm.instances[1].transform[0, 3] != pytest.approx(
            2.0 * INCH_SI, abs=1e-4)
        assert asm.instances[1].transform[2, 3] != pytest.approx(
            1.0 * INCH_SI, abs=1e-4)
        # Two-axis solve may couple a micron on Y; it is not a third nest.
        assert asm.instances[1].transform[1, 3] != pytest.approx(0.0, abs=1e-3)
        assert asm.instances[1].transform[1, 3] == pytest.approx(
            3.0 * INCH_SI, abs=1e-5)
        assert plate.transform[0, 3] == pytest.approx(2.0 * INCH_SI)
        assert plate.transform[1, 3] == pytest.approx(3.0 * INCH_SI)
        assert plate.transform[2, 3] == pytest.approx(1.0 * INCH_SI)

    def test_sketch_longitudinally_inside_and_line_line_inside_refuses_are_not_one_skip(self):
        """Sketch LongitudinallyInside refuse and line-line Inside refuse are not one skip."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((0.0 * inch, 4.0 * inch), fixed=True)\n'
            'C = Point((2.0 * inch, 0.0 * inch))\n'
            'D = Point((2.0 * inch, 1.0 * inch), fixed=True)\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(C, D)\n'
            'Q = Point((4.0 * inch, 0.5 * inch))\n'
            'R = Point((4.0 * inch, 2.0 * inch), fixed=True)\n'
            'AddConstraint(Inside(L2, L1))\n'
            'AddConstraint(LongitudinallyInside(Q, R))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Inside' in w and 'lines' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert any(
            'sketch LongitudinallyInside is not a residual' in w
            and 'no AABB invent' in w
            for w in result.warnings)
        assert not any(
            'sketch LongitudinallyInside is not a residual' in w
            and 'lines' in w
            for w in result.warnings)
        cx, cy = result.positions['C']
        assert cx == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert cy == pytest.approx(0.0, abs=1e-12)
        qx, qy = result.positions['Q']
        assert qx == pytest.approx(4.0 * INCH_SI, rel=1e-9)
        assert qy == pytest.approx(0.5 * INCH_SI, rel=1e-9)

class TestAidlHorizontallyInsideHonesty:
    """Named HorizontallyInside consume or honest refuse — no AABB invent."""

    def test_assembly_from_aidl_reconstructs_x_hinges_only(self):
        """HorizontallyInside(plate, bracket) is the ±X nest only."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(HorizontallyInside(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 2
        assert {m.kind.name for m in asm.mates} == {'HINGE'}
        assert {m.entity_a.name for m in asm.mates} == {'+X', '-X'}
        assert all(m.entity_a.instance.name == 'bracket' for m in asm.mates)
        assert all(m.entity_b.instance.name == 'plate' for m in asm.mates)
        assert all(m.offset_si == pytest.approx(0.0) for m in asm.mates)

    def test_horizontally_inside_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(HorizontallyInside(plate, bracket))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'HorizontallyInside' in w and 'emit-only' in w
            for w in result.warnings)
        assert result.translations['plate'][0] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['bracket'][0] == pytest.approx(0.0, abs=1e-9)

    def test_horizontally_inside_moves_x_only(self):
        """One-axis ±X nest; Z is not a second invented axis."""
        from kenforma.assembly.solver import solve_assembly

        src = _two_solids()[0]
        plate = src.instances[1]
        plate.translate(4.0 * inch, 0.0 * inch, 3.0 * inch)
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(HorizontallyInside(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        assert len(asm.mates) == 2
        assert {m.entity_a.name for m in asm.mates} == {'+X', '-X'}
        assert solve_assembly(asm).converged
        # One residual from a 4 in start; X is driven, Z is not invented.
        assert asm.instances[1].transform[0, 3] == pytest.approx(0.0, abs=1e-3)
        assert asm.instances[1].transform[0, 3] != pytest.approx(
            4.0 * INCH_SI, abs=1e-4)
        assert asm.instances[1].transform[2, 3] == pytest.approx(
            3.0 * INCH_SI, abs=1e-6)
        assert plate.transform[0, 3] == pytest.approx(4.0 * INCH_SI)
        assert plate.transform[2, 3] == pytest.approx(3.0 * INCH_SI)

    def test_distance_horizontally_inside_consumes_authored_clearance(self):
        """Third-arg HorizontallyInside is authored nest clearance — never invented."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(HorizontallyInside(plate, bracket, 0.25 * inch))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 2
        assert {m.kind.name for m in asm.mates} == {'HINGE'}
        assert {m.entity_a.name for m in asm.mates} == {'+X', '-X'}
        assert all(
            m.offset_si == pytest.approx(-0.25 * INCH_SI) for m in asm.mates)

    def test_drawing_child_horizontally_inside_consumes(self):
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(HorizontallyInside(plate, bracket))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'HorizontallyInside' in w and 'emit-only' in w
            for w in result.warnings)
        assert result.translations['plate'][0] == pytest.approx(0.0, abs=1e-6)

    def test_consumed_hinges_do_not_invent_horizontally_inside(self):
        """Consumed ±X HINGE mates are not re-emitted as HorizontallyInside."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(HorizontallyInside(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        emitted = emit_aidl(asm)
        assert 'HorizontallyInside' not in emitted
        assert 'Inside' not in emitted

    def test_sketch_point_horizontally_inside_is_refused(self):
        """Sketch XY has no one-axis Inside residual — do not invent one."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'AddConstraint(HorizontallyInside(A, B))\n'
        )
        result = solve_aidl(text)
        assert any(
            'HorizontallyInside' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)

class TestAidlVerticallyInsideHonesty:
    """Named VerticallyInside consume or honest refuse — no AABB invent."""

    def test_assembly_from_aidl_reconstructs_y_hinges_only(self):
        """VerticallyInside(plate, bracket) is the ±Y nest only."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(VerticallyInside(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 2
        assert {m.kind.name for m in asm.mates} == {'HINGE'}
        assert {m.entity_a.name for m in asm.mates} == {'+Y', '-Y'}
        assert all(m.entity_a.instance.name == 'bracket' for m in asm.mates)
        assert all(m.entity_b.instance.name == 'plate' for m in asm.mates)
        assert all(m.offset_si == pytest.approx(0.0) for m in asm.mates)

    def test_vertically_inside_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(VerticallyInside(plate, bracket))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'VerticallyInside' in w and 'emit-only' in w
            for w in result.warnings)
        assert result.translations['plate'][1] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['bracket'][1] == pytest.approx(0.0, abs=1e-9)

    def test_vertically_inside_moves_y_only(self):
        """One-axis ±Y nest; X and Z are not invented axes."""
        from kenforma.assembly.solver import solve_assembly

        src = _two_solids()[0]
        plate = src.instances[1]
        plate.translate(2.0 * inch, 4.0 * inch, 3.0 * inch)
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(VerticallyInside(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        assert len(asm.mates) == 2
        assert {m.entity_a.name for m in asm.mates} == {'+Y', '-Y'}
        assert solve_assembly(asm).converged
        # One residual from a 4 in start; Y is driven, X/Z are not invented.
        assert asm.instances[1].transform[1, 3] == pytest.approx(0.0, abs=1e-3)
        assert asm.instances[1].transform[1, 3] != pytest.approx(
            4.0 * INCH_SI, abs=1e-4)
        assert asm.instances[1].transform[0, 3] == pytest.approx(
            2.0 * INCH_SI, abs=1e-6)
        assert asm.instances[1].transform[2, 3] == pytest.approx(
            3.0 * INCH_SI, abs=1e-6)
        assert plate.transform[0, 3] == pytest.approx(2.0 * INCH_SI)
        assert plate.transform[1, 3] == pytest.approx(4.0 * INCH_SI)
        assert plate.transform[2, 3] == pytest.approx(3.0 * INCH_SI)

    def test_distance_vertically_inside_consumes_authored_clearance(self):
        """Third-arg VerticallyInside is authored nest clearance — never invented."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(VerticallyInside(plate, bracket, 0.25 * inch))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 2
        assert {m.kind.name for m in asm.mates} == {'HINGE'}
        assert {m.entity_a.name for m in asm.mates} == {'+Y', '-Y'}
        assert all(
            m.offset_si == pytest.approx(-0.25 * INCH_SI) for m in asm.mates)

    def test_drawing_child_vertically_inside_consumes(self):
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(VerticallyInside(plate, bracket))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'VerticallyInside' in w and 'emit-only' in w
            for w in result.warnings)
        assert result.translations['plate'][1] == pytest.approx(0.0, abs=1e-6)

    def test_consumed_hinges_do_not_invent_vertically_inside(self):
        """Consumed ±Y HINGE mates are not re-emitted as VerticallyInside."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(VerticallyInside(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        emitted = emit_aidl(asm)
        assert 'VerticallyInside' not in emitted
        assert 'Inside' not in emitted

    def test_sketch_point_vertically_inside_is_refused(self):
        """Sketch XY has no one-axis Inside residual — do not invent one."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'AddConstraint(VerticallyInside(A, B))\n'
        )
        result = solve_aidl(text)
        assert any(
            'VerticallyInside' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)

class TestAidlLongitudinallyInsideHonesty:
    """Named LongitudinallyInside consume or honest refuse — no AABB invent."""

    def test_assembly_from_aidl_reconstructs_z_hinges_only(self):
        """LongitudinallyInside(plate, bracket) is the ±Z nest only."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(LongitudinallyInside(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 2
        assert {m.kind.name for m in asm.mates} == {'HINGE'}
        assert {m.entity_a.name for m in asm.mates} == {'+Z', '-Z'}
        assert all(m.entity_a.instance.name == 'bracket' for m in asm.mates)
        assert all(m.entity_b.instance.name == 'plate' for m in asm.mates)
        assert all(m.offset_si == pytest.approx(0.0) for m in asm.mates)

    def test_longitudinally_inside_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(LongitudinallyInside(plate, bracket))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'LongitudinallyInside' in w and 'emit-only' in w
            for w in result.warnings)
        assert result.translations['plate'][2] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['bracket'][2] == pytest.approx(0.0, abs=1e-9)

    def test_longitudinally_inside_moves_z_only(self):
        """One-axis ±Z nest; X and Y are not invented axes."""
        from kenforma.assembly.solver import solve_assembly

        src = _two_solids()[0]
        plate = src.instances[1]
        plate.translate(2.0 * inch, 3.0 * inch, 4.0 * inch)
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(LongitudinallyInside(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        assert len(asm.mates) == 2
        assert {m.entity_a.name for m in asm.mates} == {'+Z', '-Z'}
        assert solve_assembly(asm).converged
        # One residual from a 4 in start; Z is driven, X/Y are not invented.
        assert asm.instances[1].transform[2, 3] == pytest.approx(0.0, abs=1e-3)
        assert asm.instances[1].transform[2, 3] != pytest.approx(
            4.0 * INCH_SI, abs=1e-4)
        assert asm.instances[1].transform[0, 3] == pytest.approx(
            2.0 * INCH_SI, abs=1e-6)
        assert asm.instances[1].transform[1, 3] == pytest.approx(
            3.0 * INCH_SI, abs=1e-6)
        assert plate.transform[0, 3] == pytest.approx(2.0 * INCH_SI)
        assert plate.transform[1, 3] == pytest.approx(3.0 * INCH_SI)
        assert plate.transform[2, 3] == pytest.approx(4.0 * INCH_SI)

    def test_distance_longitudinally_inside_consumes_authored_clearance(self):
        """Third-arg LongitudinallyInside is authored nest clearance — never invented."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(LongitudinallyInside(plate, bracket, 0.25 * inch))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 2
        assert {m.kind.name for m in asm.mates} == {'HINGE'}
        assert {m.entity_a.name for m in asm.mates} == {'+Z', '-Z'}
        assert all(
            m.offset_si == pytest.approx(-0.25 * INCH_SI) for m in asm.mates)

    def test_drawing_child_longitudinally_inside_consumes(self):
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(LongitudinallyInside(plate, bracket))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'LongitudinallyInside' in w and 'emit-only' in w
            for w in result.warnings)
        assert result.translations['plate'][2] == pytest.approx(0.0, abs=1e-6)

class TestAidlHorizontallyContainsHonesty:
    """Named HorizontallyContains consume or honest refuse — no AABB invent."""

    def test_assembly_from_aidl_reconstructs_contains_as_inverse_x_nest(self):
        """HorizontallyContains(bracket, plate) hinges as HorizontallyInside(plate, bracket)."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(HorizontallyContains(bracket, plate))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 2
        assert {m.kind.name for m in asm.mates} == {'HINGE'}
        assert {m.entity_a.name for m in asm.mates} == {'+X', '-X'}
        assert all(m.entity_a.instance.name == 'bracket' for m in asm.mates)
        assert all(m.entity_b.instance.name == 'plate' for m in asm.mates)
        assert all(m.offset_si == pytest.approx(0.0) for m in asm.mates)

    def test_horizontally_contains_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(HorizontallyContains(bracket, plate))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'HorizontallyContains' in w and 'emit-only' in w
            for w in result.warnings)
        assert result.translations['bracket'][0] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['plate'][0] == pytest.approx(0.0, abs=1e-9)

    def test_horizontally_contains_moves_x_only(self):
        """Authored HorizontallyContains is inverse HorizontallyInside — Z not invented."""
        from kenforma.assembly.solver import solve_assembly

        src = _two_solids()[0]
        plate = src.instances[1]
        plate.translate(4.0 * inch, 0.0 * inch, 3.0 * inch)
        contains = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(HorizontallyContains(bracket, plate))\n'
        )
        inside = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(HorizontallyInside(plate, bracket))\n'
        )
        c_asm, c_skip = assembly_from_aidl(contains, source=src)
        i_asm, i_skip = assembly_from_aidl(inside, source=src)
        assert c_skip == []
        assert i_skip == []
        assert not any('emit-only' in w for w in c_skip)
        c_faces = {
            (m.entity_a.name, m.entity_a.instance.name, m.entity_b.instance.name)
            for m in c_asm.mates
        }
        i_faces = {
            (m.entity_a.name, m.entity_a.instance.name, m.entity_b.instance.name)
            for m in i_asm.mates
        }
        assert c_faces == i_faces
        assert {m.entity_a.name for m in c_asm.mates} == {'+X', '-X'}
        assert solve_assembly(c_asm).converged
        assert solve_assembly(i_asm).converged
        # One residual from a 4 in start; X is driven, Z is not invented.
        assert c_asm.instances[1].transform[0, 3] == pytest.approx(0.0, abs=1e-3)
        assert c_asm.instances[1].transform[0, 3] != pytest.approx(
            4.0 * INCH_SI, abs=1e-4)
        assert c_asm.instances[1].transform[2, 3] == pytest.approx(
            3.0 * INCH_SI, abs=1e-6)
        assert c_asm.instances[1].transform[0, 3] == pytest.approx(
            i_asm.instances[1].transform[0, 3], abs=1e-6)
        assert plate.transform[0, 3] == pytest.approx(4.0 * INCH_SI)
        assert plate.transform[2, 3] == pytest.approx(3.0 * INCH_SI)

    def test_distance_horizontally_contains_consumes_authored_clearance(self):
        """Third-arg HorizontallyContains is authored nest clearance — never invented."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(HorizontallyContains(bracket, plate, 0.25 * inch))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 2
        assert {m.kind.name for m in asm.mates} == {'HINGE'}
        assert {m.entity_a.name for m in asm.mates} == {'+X', '-X'}
        assert all(
            m.offset_si == pytest.approx(-0.25 * INCH_SI) for m in asm.mates)
        assert all(m.entity_a.instance.name == 'bracket' for m in asm.mates)
        assert all(m.entity_b.instance.name == 'plate' for m in asm.mates)

    def test_drawing_child_horizontally_contains_consumes(self):
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(HorizontallyContains(bracket, plate))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'HorizontallyContains' in w and 'emit-only' in w
            for w in result.warnings)
        assert result.translations['plate'][0] == pytest.approx(0.0, abs=1e-6)

    def test_sketch_point_horizontally_contains_is_refused(self):
        """Sketch XY has no one-axis Contains residual — do not invent one."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'AddConstraint(HorizontallyContains(A, B))\n'
        )
        result = solve_aidl(text)
        assert any(
            'HorizontallyContains' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)

class TestAidlVerticallyContainsHonesty:
    """Named VerticallyContains consume or honest refuse — no AABB invent."""

    def test_assembly_from_aidl_reconstructs_contains_as_inverse_y_nest(self):
        """VerticallyContains(bracket, plate) hinges as VerticallyInside(plate, bracket)."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(VerticallyContains(bracket, plate))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 2
        assert {m.kind.name for m in asm.mates} == {'HINGE'}
        assert {m.entity_a.name for m in asm.mates} == {'+Y', '-Y'}
        assert all(m.entity_a.instance.name == 'bracket' for m in asm.mates)
        assert all(m.entity_b.instance.name == 'plate' for m in asm.mates)
        assert all(m.offset_si == pytest.approx(0.0) for m in asm.mates)

    def test_vertically_contains_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(VerticallyContains(bracket, plate))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'VerticallyContains' in w and 'emit-only' in w
            for w in result.warnings)
        assert result.translations['bracket'][1] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['plate'][1] == pytest.approx(0.0, abs=1e-9)

    def test_vertically_contains_moves_y_only(self):
        """Authored VerticallyContains is inverse VerticallyInside — X/Z not invented."""
        from kenforma.assembly.solver import solve_assembly

        src = _two_solids()[0]
        plate = src.instances[1]
        plate.translate(2.0 * inch, 4.0 * inch, 3.0 * inch)
        contains = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(VerticallyContains(bracket, plate))\n'
        )
        inside = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(VerticallyInside(plate, bracket))\n'
        )
        c_asm, c_skip = assembly_from_aidl(contains, source=src)
        i_asm, i_skip = assembly_from_aidl(inside, source=src)
        assert c_skip == []
        assert i_skip == []
        assert not any('emit-only' in w for w in c_skip)
        c_faces = {
            (m.entity_a.name, m.entity_a.instance.name, m.entity_b.instance.name)
            for m in c_asm.mates
        }
        i_faces = {
            (m.entity_a.name, m.entity_a.instance.name, m.entity_b.instance.name)
            for m in i_asm.mates
        }
        assert c_faces == i_faces
        assert {m.entity_a.name for m in c_asm.mates} == {'+Y', '-Y'}
        assert solve_assembly(c_asm).converged
        assert solve_assembly(i_asm).converged
        # One residual from a 4 in start; Y is driven, X/Z are not invented.
        assert c_asm.instances[1].transform[1, 3] == pytest.approx(0.0, abs=1e-3)
        assert c_asm.instances[1].transform[1, 3] != pytest.approx(
            4.0 * INCH_SI, abs=1e-4)
        assert c_asm.instances[1].transform[0, 3] == pytest.approx(
            2.0 * INCH_SI, abs=1e-6)
        assert c_asm.instances[1].transform[2, 3] == pytest.approx(
            3.0 * INCH_SI, abs=1e-6)
        assert c_asm.instances[1].transform[1, 3] == pytest.approx(
            i_asm.instances[1].transform[1, 3], abs=1e-6)
        assert plate.transform[0, 3] == pytest.approx(2.0 * INCH_SI)
        assert plate.transform[1, 3] == pytest.approx(4.0 * INCH_SI)
        assert plate.transform[2, 3] == pytest.approx(3.0 * INCH_SI)

    def test_distance_vertically_contains_consumes_authored_clearance(self):
        """Third-arg VerticallyContains is authored nest clearance — never invented."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(VerticallyContains(bracket, plate, 0.25 * inch))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 2
        assert {m.kind.name for m in asm.mates} == {'HINGE'}
        assert {m.entity_a.name for m in asm.mates} == {'+Y', '-Y'}
        assert all(
            m.offset_si == pytest.approx(-0.25 * INCH_SI) for m in asm.mates)
        assert all(m.entity_a.instance.name == 'bracket' for m in asm.mates)
        assert all(m.entity_b.instance.name == 'plate' for m in asm.mates)

    def test_drawing_child_vertically_contains_consumes(self):
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(VerticallyContains(bracket, plate))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'VerticallyContains' in w and 'emit-only' in w
            for w in result.warnings)
        assert result.translations['plate'][1] == pytest.approx(0.0, abs=1e-6)

    def test_sketch_point_vertically_contains_is_refused(self):
        """Sketch XY has no one-axis Contains residual — do not invent one."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'AddConstraint(VerticallyContains(A, B))\n'
        )
        result = solve_aidl(text)
        assert any(
            'VerticallyContains' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)

class TestAidlLongitudinallyContainsHonesty:
    """Named LongitudinallyContains consume or honest refuse — no AABB invent."""

    def test_assembly_from_aidl_reconstructs_contains_as_inverse_z_nest(self):
        """LongitudinallyContains(bracket, plate) hinges as LongitudinallyInside(plate, bracket)."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(LongitudinallyContains(bracket, plate))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 2
        assert {m.kind.name for m in asm.mates} == {'HINGE'}
        assert {m.entity_a.name for m in asm.mates} == {'+Z', '-Z'}
        assert all(m.entity_a.instance.name == 'bracket' for m in asm.mates)
        assert all(m.entity_b.instance.name == 'plate' for m in asm.mates)
        assert all(m.offset_si == pytest.approx(0.0) for m in asm.mates)

    def test_longitudinally_contains_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(LongitudinallyContains(bracket, plate))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'LongitudinallyContains' in w and 'emit-only' in w
            for w in result.warnings)
        assert result.translations['bracket'][2] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['plate'][2] == pytest.approx(0.0, abs=1e-9)

    def test_longitudinally_contains_moves_z_only(self):
        """Authored LongitudinallyContains is inverse LongitudinallyInside — X/Y not invented."""
        from kenforma.assembly.solver import solve_assembly

        src = _two_solids()[0]
        plate = src.instances[1]
        plate.translate(2.0 * inch, 3.0 * inch, 4.0 * inch)
        contains = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(LongitudinallyContains(bracket, plate))\n'
        )
        inside = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(LongitudinallyInside(plate, bracket))\n'
        )
        c_asm, c_skip = assembly_from_aidl(contains, source=src)
        i_asm, i_skip = assembly_from_aidl(inside, source=src)
        assert c_skip == []
        assert i_skip == []
        assert not any('emit-only' in w for w in c_skip)
        c_faces = {
            (m.entity_a.name, m.entity_a.instance.name, m.entity_b.instance.name)
            for m in c_asm.mates
        }
        i_faces = {
            (m.entity_a.name, m.entity_a.instance.name, m.entity_b.instance.name)
            for m in i_asm.mates
        }
        assert c_faces == i_faces
        assert {m.entity_a.name for m in c_asm.mates} == {'+Z', '-Z'}
        assert solve_assembly(c_asm).converged
        assert solve_assembly(i_asm).converged
        # One residual from a 4 in start; Z is driven, X/Y are not invented.
        assert c_asm.instances[1].transform[2, 3] == pytest.approx(0.0, abs=1e-3)
        assert c_asm.instances[1].transform[2, 3] != pytest.approx(
            4.0 * INCH_SI, abs=1e-4)
        assert c_asm.instances[1].transform[0, 3] == pytest.approx(
            2.0 * INCH_SI, abs=1e-6)
        assert c_asm.instances[1].transform[1, 3] == pytest.approx(
            3.0 * INCH_SI, abs=1e-6)
        assert c_asm.instances[1].transform[2, 3] == pytest.approx(
            i_asm.instances[1].transform[2, 3], abs=1e-6)
        assert plate.transform[0, 3] == pytest.approx(2.0 * INCH_SI)
        assert plate.transform[1, 3] == pytest.approx(3.0 * INCH_SI)
        assert plate.transform[2, 3] == pytest.approx(4.0 * INCH_SI)

    def test_distance_longitudinally_contains_consumes_authored_clearance(self):
        """Third-arg LongitudinallyContains is authored nest clearance — never invented."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(LongitudinallyContains(bracket, plate, 0.25 * inch))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert skipped == []
        assert len(asm.mates) == 2
        assert {m.kind.name for m in asm.mates} == {'HINGE'}
        assert {m.entity_a.name for m in asm.mates} == {'+Z', '-Z'}
        assert all(
            m.offset_si == pytest.approx(-0.25 * INCH_SI) for m in asm.mates)
        assert all(m.entity_a.instance.name == 'bracket' for m in asm.mates)
        assert all(m.entity_b.instance.name == 'plate' for m in asm.mates)

    def test_drawing_child_longitudinally_contains_consumes(self):
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(LongitudinallyContains(bracket, plate))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'LongitudinallyContains' in w and 'emit-only' in w
            for w in result.warnings)
        assert result.translations['plate'][2] == pytest.approx(0.0, abs=1e-6)

class TestAidlWiderHonesty:
    """Named Wider consume or honest refuse — no AABB invent."""

    def test_drawing_child_wider_consumes(self):
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Wider(plate, bracket))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'Wider' in w and 'emit-only' in w for w in result.warnings)
        assert result.translations['plate'][0] == pytest.approx(0.0, abs=1e-6)

    def test_sketch_point_wider_is_refused_geometry_unchanged(self):
        """Sketch XY has no Wider residual — do not invent a size hinge."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'AddConstraint(Wider(A, B))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Wider' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)

class TestAidlInFrontHonesty:
    """Named InFront consume or honest refuse — no AABB invent."""

    def test_assembly_infront_still_consumes(self):
        """Assembly InFront stays +Y/−Y flush — not emit-only."""
        src = _in_front_from_mates()
        front = src.instances[1]
        front.translate(0.0 * inch, 3.0 * inch, 0.0 * inch)
        text = emit_aidl(src)
        assert 'AddConstraint(InFront(front, back))\n' in text
        result = solve_aidl(src)
        assert result.converged, result.summary()
        assert not any(
            'InFront' in w and 'emit-only' in w for w in result.warnings)
        assert result.translations['front'][1] == pytest.approx(0.0, abs=1e-6)
        assert result.translations['back'][1] == pytest.approx(0.0, abs=1e-6)
        assert front.transform[1, 3] == pytest.approx(3.0 * INCH_SI)

    def test_drawing_child_infront_consumes(self):
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'back = Solid("back")\n'
            'front = Solid("front")\n'
            'AddConstraint(InFront(front, back))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'InFront' in w and 'emit-only' in w for w in result.warnings)
        assert result.translations['front'][1] == pytest.approx(0.0, abs=1e-6)

class TestAidlHigherHonesty:
    """Named Higher consume or honest refuse — no AABB invent.

    Higher is AIDL Further+ vertical (bbox-center compare).
    Kenforma has no center residual. Above stays placement /
    the sketch Y-up hinge. Taller stays vertical size.
    """

    def test_sketch_point_higher_is_refused_geometry_unchanged(self):
        """Do not alias point Higher to the Above Y-up hinge."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((0.0 * inch, 4.0 * inch), fixed=True)\n'
            'AddConstraint(Higher(A, B))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Higher' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)

    def test_assembly_higher_is_refused_no_mates(self):
        """Do not alias Higher to Above +Z/−Z or invent AABB centers."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Higher(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert any(
            'Higher' in w and 'no AABB invent' in w for w in skipped)
        assert not any('emit-only' in w for w in skipped)
        assert asm.mates == []

    def test_drawing_root_higher_refuses(self):
        """Higher on the Drawing node is refused, not silently dropped."""
        text = (
            'Drawing("sheet")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Higher(plate, bracket))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Higher' in w and 'no AABB invent' in w for w in result.warnings)
        assert result.converged

class TestAidlLowerHonesty:
    """Named Lower consume or honest refuse — no AABB invent.

    Lower is AIDL Further- vertical (bbox-center compare).
    Kenforma has no center residual. Below stays placement
    (inverse Above). Shorter stays vertical size (inverse
    Taller). The refuse string does not contain Below or
    Shorter, so beside-Below / beside-Shorter honesty
    checks stay honest.
    """

    def test_sketch_below_refuse_stays_distinct_from_lower(self):
        """Sketch Below refuse and Lower refuse are not one skip."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((0.0 * inch, 4.0 * inch), fixed=True)\n'
            'C = Point((2.0 * inch, 0.0 * inch))\n'
            'D = Point((2.0 * inch, 1.0 * inch), fixed=True)\n'
            'AddConstraint(Below(A, B))\n'
            'AddConstraint(Lower(C, D))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Lower' in w and 'no AABB invent' in w for w in result.warnings)
        assert any(
            'Below' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any(
            'Lower' in w and 'Below' in w for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)
        cx, cy = result.positions['C']
        assert cx == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert cy == pytest.approx(0.0, abs=1e-12)

    def test_assembly_lower_is_refused_no_mates(self):
        """Do not alias Lower to Below +Z/−Z or invent AABB centers."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Lower(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert any(
            'Lower' in w and 'no AABB invent' in w for w in skipped)
        assert not any('emit-only' in w for w in skipped)
        assert asm.mates == []

    def test_drawing_root_lower_refuses(self):
        """Lower on the Drawing node is refused, not silently dropped."""
        text = (
            'Drawing("sheet")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Lower(plate, bracket))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Lower' in w and 'no AABB invent' in w for w in result.warnings)
        assert result.converged

class TestAidlFurtherForwardHonesty:
    """Named FurtherForward consume or honest refuse — no AABB invent.

    FurtherForward is AIDL Further+ longitudinal (bbox-center
    compare). Kenforma has no center residual. InFront stays
    placement (opposing ``+Y``/``-Y``). Deeper stays
    longitudinal size. The refuse string does not contain
    InFront or Deeper, so beside-InFront / beside-Deeper
    honesty checks stay honest.
    """

    def test_sketch_infront_refuse_stays_distinct_from_further_forward(self):
        """Sketch InFront refuse and FurtherForward refuse are not one skip."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((0.0 * inch, 4.0 * inch), fixed=True)\n'
            'C = Point((2.0 * inch, 0.0 * inch))\n'
            'D = Point((2.0 * inch, 1.0 * inch), fixed=True)\n'
            'AddConstraint(InFront(A, B))\n'
            'AddConstraint(FurtherForward(C, D))\n'
        )
        result = solve_aidl(text)
        assert any(
            'FurtherForward' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert any(
            'InFront' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any(
            'FurtherForward' in w and 'InFront' in w for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)
        cx, cy = result.positions['C']
        assert cx == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert cy == pytest.approx(0.0, abs=1e-12)

    def test_assembly_further_forward_is_refused_no_mates(self):
        """Do not alias FurtherForward to InFront +Y/−Y or invent AABB centers."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(FurtherForward(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert any(
            'FurtherForward' in w and 'no AABB invent' in w for w in skipped)
        assert not any('emit-only' in w for w in skipped)
        assert asm.mates == []

    def test_drawing_root_further_forward_refuses(self):
        """FurtherForward on the Drawing node is refused, not silently dropped."""
        text = (
            'Drawing("sheet")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(FurtherForward(plate, bracket))\n'
        )
        result = solve_aidl(text)
        assert any(
            'FurtherForward' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert result.converged

class TestAidlFurtherBackwardHonesty:
    """Named FurtherBackward consume or honest refuse — no AABB invent.

    FurtherBackward is AIDL Further- longitudinal (bbox-center
    compare). Kenforma has no center residual. Behind stays
    placement (inverse InFront). Shallower stays
    longitudinal size (inverse Deeper). The refuse string
    does not contain Behind or Shallower, so beside-Behind
    / beside-Shallower honesty checks stay honest.
    """

    def test_sketch_behind_refuse_stays_distinct_from_further_backward(self):
        """Sketch Behind refuse and FurtherBackward refuse are not one skip."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((0.0 * inch, 4.0 * inch), fixed=True)\n'
            'C = Point((2.0 * inch, 0.0 * inch))\n'
            'D = Point((2.0 * inch, 1.0 * inch), fixed=True)\n'
            'AddConstraint(Behind(A, B))\n'
            'AddConstraint(FurtherBackward(C, D))\n'
        )
        result = solve_aidl(text)
        assert any(
            'FurtherBackward' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert any(
            'Behind' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any(
            'FurtherBackward' in w and 'Behind' in w for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)
        cx, cy = result.positions['C']
        assert cx == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert cy == pytest.approx(0.0, abs=1e-12)

    def test_assembly_further_backward_is_refused_no_mates(self):
        """Do not alias FurtherBackward to Behind +Y/−Y or invent AABB centers."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(FurtherBackward(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert any(
            'FurtherBackward' in w and 'no AABB invent' in w for w in skipped)
        assert not any('emit-only' in w for w in skipped)
        assert asm.mates == []

    def test_drawing_root_further_backward_refuses(self):
        """FurtherBackward on the Drawing node is refused, not silently dropped."""
        text = (
            'Drawing("sheet")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(FurtherBackward(plate, bracket))\n'
        )
        result = solve_aidl(text)
        assert any(
            'FurtherBackward' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert result.converged

class TestAidlForwardOfHonesty:
    """Named ForwardOf consume or honest refuse — no AABB invent.

    ForwardOf is AIDL's Further+ longitudinal alias of
    FurtherForward (bbox-center compare). Kenforma has no
    center residual. InFront stays placement (opposing
    ``+Y``/``-Y``). Deeper stays longitudinal size. The
    refuse string does not contain InFront, Deeper, or
    FurtherForward, so beside-InFront / beside-Deeper /
    beside-FurtherForward honesty checks stay honest.
    """

    def test_sketch_point_forward_of_is_refused_geometry_unchanged(self):
        """Do not alias point ForwardOf to an XY hinge."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((0.0 * inch, 4.0 * inch), fixed=True)\n'
            'AddConstraint(ForwardOf(A, B))\n'
        )
        result = solve_aidl(text)
        assert any(
            'ForwardOf is not a residual' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)

    def test_assembly_forward_of_is_refused_no_mates(self):
        """Do not alias ForwardOf to InFront +Y/−Y or invent AABB centers."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(ForwardOf(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert any(
            'ForwardOf is not a residual' in w and 'no AABB invent' in w for w in skipped)
        assert not any('emit-only' in w for w in skipped)
        assert asm.mates == []

    def test_drawing_root_forward_of_refuses(self):
        """ForwardOf on the Drawing node is refused, not silently dropped."""
        text = (
            'Drawing("sheet")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(ForwardOf(plate, bracket))\n'
        )
        result = solve_aidl(text)
        assert any(
            'ForwardOf is not a residual' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert result.converged

class TestAidlBackwardOfHonesty:
    """Named BackwardOf consume or honest refuse — no AABB invent.

    BackwardOf is AIDL's Further- longitudinal alias of
    FurtherBackward (bbox-center compare). Kenforma has no
    center residual. Behind stays placement (inverse
    InFront). Shallower stays longitudinal size (inverse
    Deeper). The refuse string does not contain Behind,
    Shallower, or FurtherBackward, so beside-Behind /
    beside-Shallower / beside-FurtherBackward honesty
    checks stay honest.
    """

    def test_sketch_point_backward_of_is_refused_geometry_unchanged(self):
        """Do not alias point BackwardOf to an XY hinge."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((0.0 * inch, 4.0 * inch), fixed=True)\n'
            'AddConstraint(BackwardOf(A, B))\n'
        )
        result = solve_aidl(text)
        assert any(
            'BackwardOf is not a residual' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)

    def test_assembly_backward_of_is_refused_no_mates(self):
        """Do not alias BackwardOf to Behind +Y/−Y or invent AABB centers."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(BackwardOf(plate, bracket))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert any(
            'BackwardOf is not a residual' in w and 'no AABB invent' in w for w in skipped)
        assert not any('emit-only' in w for w in skipped)
        assert asm.mates == []

    def test_drawing_root_backward_of_refuses(self):
        """BackwardOf on the Drawing node is refused, not silently dropped."""
        text = (
            'Drawing("sheet")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(BackwardOf(plate, bracket))\n'
        )
        result = solve_aidl(text)
        assert any(
            'BackwardOf is not a residual' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert result.converged

class TestAidlToTheRightOfHonesty:
    """Named ToTheRightOf consume or honest refuse — no AABB invent.

    ToTheRightOf is AIDL Beyond+ horizontal (deGravity/aidl).
    Assembly consume uses the same ``+X``/``-X`` faces as
    RightOf. Sketch ToTheRightOf has no residual. Emit of
    LeftOf / RightOf stays those names — ToTheRightOf is
    not invented from AABB or pose.
    """

    def test_assembly_from_aidl_reconstructs_to_the_right_of_as_beyond_plus(self):
        """ToTheRightOf(right, left) mates left +X to right −X."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(ToTheRightOf(right, left))\n'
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

    def test_to_the_right_of_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(ToTheRightOf(right, left))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert result.translations['left'][0] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['right'][0] == pytest.approx(0.0, abs=1e-9)

    def test_to_the_right_of_moves_the_free_instance(self):
        """Authored ToTheRightOf is Beyond+ horizontal — same +X/−X flush."""
        from kenforma.assembly.solver import solve_assembly

        src = _left_of_from_mates()
        right = src.instances[1]
        right.translate(4.0 * inch, 0.0 * inch, 0.0 * inch)
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(ToTheRightOf(right, left))\n'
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

    def test_distance_to_the_right_of_consumes_authored_gap(self):
        """Third-arg ToTheRightOf is authored OFFSET — never invented."""
        from kenforma.assembly.solver import solve_assembly

        src = _stack_left_of_from_mates()
        right = src.instances[1]
        right.translate(4.0 * inch, 0.0 * inch, 0.0 * inch)
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(ToTheRightOf(right, left, 0.25 * inch))\n'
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

    def test_bare_number_to_the_right_of_gap_is_refused_not_invented(self):
        """A unitless third argument is not a length — refuse, do not flush."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(ToTheRightOf(right, left, 0.25))\n'
        )
        asm, skipped = assembly_from_aidl(text)
        assert any('length Quantity' in w for w in skipped)
        assert asm.mates == []

    def test_drawing_child_to_the_right_of_consumes(self):
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(ToTheRightOf(right, left))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'ToTheRightOf' in w and 'emit-only' in w for w in result.warnings)
        assert result.translations['right'][0] == pytest.approx(0.0, abs=1e-6)

    def test_sketch_rightof_refuse_and_to_the_right_of_refuse_are_not_one_skip(self):
        """Sketch RightOf refuse and ToTheRightOf refuse are not one skip."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((2.0 * inch, 0.0 * inch))\n'
            'D = Point((2.0 * inch, 1.0 * inch), fixed=True)\n'
            'AddConstraint(RightOf(A, B))\n'
            'AddConstraint(ToTheRightOf(C, D))\n'
        )
        result = solve_aidl(text)
        assert any(
            'sketch ToTheRightOf is not a residual' in w
            and 'no AABB invent' in w
            for w in result.warnings)
        assert any(
            'sketch RightOf is not a residual' in w
            and 'no AABB invent' in w
            for w in result.warnings)
        assert not any(
            'sketch ToTheRightOf is not a residual' in w
            and 'sketch RightOf is not a residual' in w
            for w in result.warnings)

class TestAidlFullyRightOfHonesty:
    """Named FullyRightOf consume or honest refuse — no AABB invent.

    FullyRightOf is AIDL's Beyond+ horizontal alias of
    ToTheRightOf (deGravity/aidl). Assembly consume uses the
    same ``+X``/``-X`` faces as RightOf. Sketch FullyRightOf
    has no residual. Emit of LeftOf / RightOf / ToTheRightOf
    stays those names — FullyRightOf is not invented from
    AABB or pose.
    """

    def test_assembly_from_aidl_reconstructs_fully_right_of_as_beyond_plus(self):
        """FullyRightOf(right, left) mates left +X to right −X."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(FullyRightOf(right, left))\n'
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

    def test_fully_right_of_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(FullyRightOf(right, left))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert result.translations['left'][0] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['right'][0] == pytest.approx(0.0, abs=1e-9)

    def test_fully_right_of_moves_the_free_instance(self):
        """Authored FullyRightOf is Beyond+ horizontal — same +X/−X flush."""
        from kenforma.assembly.solver import solve_assembly

        src = _left_of_from_mates()
        right = src.instances[1]
        right.translate(4.0 * inch, 0.0 * inch, 0.0 * inch)
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(FullyRightOf(right, left))\n'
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

    def test_distance_fully_right_of_consumes_authored_gap(self):
        """Third-arg FullyRightOf is authored OFFSET — never invented."""
        from kenforma.assembly.solver import solve_assembly

        src = _stack_left_of_from_mates()
        right = src.instances[1]
        right.translate(4.0 * inch, 0.0 * inch, 0.0 * inch)
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(FullyRightOf(right, left, 0.25 * inch))\n'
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

    def test_drawing_child_fully_right_of_consumes(self):
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(FullyRightOf(right, left))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'FullyRightOf' in w and 'emit-only' in w for w in result.warnings)
        assert result.translations['right'][0] == pytest.approx(0.0, abs=1e-6)

class TestAidlToTheLeftOfHonesty:
    """Named ToTheLeftOf consume or honest refuse — no AABB invent.

    ToTheLeftOf is AIDL Beyond- horizontal (deGravity/aidl).
    Assembly consume uses the same ``+X``/``-X`` faces as
    LeftOf. Sketch ToTheLeftOf has no residual. Emit of
    LeftOf / RightOf / ToTheRightOf / FullyRightOf stays
    those names — ToTheLeftOf is not invented from AABB
    or pose.
    """

    def test_assembly_from_aidl_reconstructs_to_the_left_of_as_beyond_minus(self):
        """ToTheLeftOf(left, right) mates left +X to right −X."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(ToTheLeftOf(left, right))\n'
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

    def test_to_the_left_of_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(ToTheLeftOf(left, right))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert result.translations['left'][0] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['right'][0] == pytest.approx(0.0, abs=1e-9)

    def test_to_the_left_of_moves_the_free_instance(self):
        """Authored ToTheLeftOf is Beyond- horizontal — same +X/−X flush."""
        from kenforma.assembly.solver import solve_assembly

        src = _left_of_from_mates()
        right = src.instances[1]
        right.translate(4.0 * inch, 0.0 * inch, 0.0 * inch)
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(ToTheLeftOf(left, right))\n'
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

    def test_distance_to_the_left_of_consumes_authored_gap(self):
        """Third-arg ToTheLeftOf is authored OFFSET — never invented."""
        from kenforma.assembly.solver import solve_assembly

        src = _stack_left_of_from_mates()
        right = src.instances[1]
        right.translate(4.0 * inch, 0.0 * inch, 0.0 * inch)
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(ToTheLeftOf(left, right, 0.25 * inch))\n'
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

    def test_drawing_child_to_the_left_of_consumes(self):
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(ToTheLeftOf(left, right))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'ToTheLeftOf' in w and 'emit-only' in w for w in result.warnings)
        assert result.translations['right'][0] == pytest.approx(0.0, abs=1e-6)

    def test_honest_point_left_of_still_consumes_beside_a_to_the_left_of_refuse(self):
        """Point–point LeftOf still moves; authored sketch ToTheLeftOf stays refused."""
        text = (
            'Solid("sketch")\n'
            'A = Point((4.0 * inch, 0.0 * inch))\n'
            'B = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((2.0 * inch, 0.0 * inch))\n'
            'D = Point((2.0 * inch, 1.0 * inch), fixed=True)\n'
            'AddConstraint(LeftOf(A, B))\n'
            'AddConstraint(ToTheLeftOf(C, D))\n'
        )
        result = solve_aidl(text)
        assert any(
            'ToTheLeftOf' in w and 'no AABB invent' in w
            for w in result.warnings)
        assert not any(
            'sketch LeftOf' in w and 'AABB' in w for w in result.warnings)
        ax, _ay = result.positions['A']
        bx, _by = result.positions['B']
        assert bx == pytest.approx(0.0, abs=1e-6)
        assert ax <= bx + 1e-6
        assert ax != pytest.approx(4.0 * INCH_SI, abs=1e-4)
        cx, cy = result.positions['C']
        assert cx == pytest.approx(2.0 * INCH_SI, rel=1e-9)
        assert cy == pytest.approx(0.0, abs=1e-12)

    def test_sketch_fully_right_of_and_to_the_left_of_refuses_are_not_one_skip(self):
        """Sketch FullyRightOf refuse and ToTheLeftOf refuse are not one skip."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((2.0 * inch, 0.0 * inch))\n'
            'D = Point((2.0 * inch, 1.0 * inch), fixed=True)\n'
            'AddConstraint(FullyRightOf(A, B))\n'
            'AddConstraint(ToTheLeftOf(C, D))\n'
        )
        result = solve_aidl(text)
        assert any(
            'sketch ToTheLeftOf is not a residual' in w
            and 'no AABB invent' in w
            for w in result.warnings)
        assert any(
            'sketch FullyRightOf is not a residual' in w
            and 'no AABB invent' in w
            for w in result.warnings)
        assert not any(
            'sketch ToTheLeftOf is not a residual' in w
            and 'sketch FullyRightOf is not a residual' in w
            for w in result.warnings)

class TestAidlFullyLeftOfHonesty:
    """Named FullyLeftOf consume or honest refuse — no AABB invent.

    FullyLeftOf is AIDL's Beyond- horizontal alias of
    ToTheLeftOf (deGravity/aidl). Assembly consume uses the
    same ``+X``/``-X`` faces as LeftOf. Sketch FullyLeftOf
    has no residual. Emit of LeftOf / RightOf / ToTheRightOf
    / FullyRightOf / ToTheLeftOf stays those names —
    FullyLeftOf is not invented from AABB or pose.
    """

    def test_assembly_from_aidl_reconstructs_fully_left_of_as_beyond_minus(self):
        """FullyLeftOf(left, right) mates left +X to right −X."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(FullyLeftOf(left, right))\n'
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

    def test_fully_left_of_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(FullyLeftOf(left, right))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert result.translations['left'][0] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['right'][0] == pytest.approx(0.0, abs=1e-9)

    def test_fully_left_of_moves_the_free_instance(self):
        """Authored FullyLeftOf is Beyond- horizontal — same +X/−X flush."""
        from kenforma.assembly.solver import solve_assembly

        src = _left_of_from_mates()
        right = src.instances[1]
        right.translate(4.0 * inch, 0.0 * inch, 0.0 * inch)
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(FullyLeftOf(left, right))\n'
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

    def test_distance_fully_left_of_consumes_authored_gap(self):
        """Third-arg FullyLeftOf is authored OFFSET — never invented."""
        from kenforma.assembly.solver import solve_assembly

        src = _stack_left_of_from_mates()
        right = src.instances[1]
        right.translate(4.0 * inch, 0.0 * inch, 0.0 * inch)
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(FullyLeftOf(left, right, 0.25 * inch))\n'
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

    def test_drawing_child_fully_left_of_consumes(self):
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(FullyLeftOf(left, right))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'FullyLeftOf' in w and 'emit-only' in w for w in result.warnings)
        assert result.translations['right'][0] == pytest.approx(0.0, abs=1e-6)

    def test_sketch_point_fully_left_of_is_refused_geometry_unchanged(self):
        """Sketch XY has no FullyLeftOf residual — do not invent a hinge."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'AddConstraint(FullyLeftOf(A, B))\n'
        )
        result = solve_aidl(text)
        assert any(
            'sketch FullyLeftOf is not a residual' in w
            and 'no AABB invent' in w
            for w in result.warnings)
        assert not any(
            'sketch LeftOf is not a residual' in w
            for w in result.warnings)
        assert not any(
            'sketch FullyLeftOf is not a residual' in w and 'Wider' in w
            for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)

class TestAidlFullyAboveHonesty:
    """Named FullyAbove consume or honest refuse — no AABB invent.

    FullyAbove is AIDL's Beyond- vertical alias of
    Above (deGravity/aidl). Assembly consume uses the
    same ``+Z``/``-Z`` faces as Above. Sketch FullyAbove
    has no residual. Emit of Above / Below / Taller
    stays those names — FullyAbove is not invented from
    AABB or pose.
    """

    def test_assembly_from_aidl_reconstructs_fully_above_as_beyond_minus(self):
        """FullyAbove(plate, bracket) mates bracket +Z to plate −Z."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(FullyAbove(plate, bracket))\n'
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

    def test_fully_above_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(FullyAbove(plate, bracket))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert result.translations['bracket'][2] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['plate'][2] == pytest.approx(0.0, abs=1e-9)

    def test_fully_above_moves_the_free_instance(self):
        """Authored FullyAbove is Beyond- vertical — same +Z/−Z flush."""
        from kenforma.assembly.solver import solve_assembly

        src = _flush_above_from_mates()
        plate = src.instances[1]
        plate.translate(0.0 * inch, 0.0 * inch, 5.0 * inch)
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(FullyAbove(plate, bracket))\n'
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

    def test_distance_fully_above_consumes_authored_gap(self):
        """Third-arg FullyAbove is authored OFFSET — never invented."""
        from kenforma.assembly.solver import solve_assembly

        src = _stack_above_from_mates()
        plate = src.instances[1]
        plate.translate(0.0 * inch, 0.0 * inch, 5.0 * inch)
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(FullyAbove(plate, bracket, 0.375 * inch))\n'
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

    def test_drawing_child_fully_above_consumes(self):
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(FullyAbove(plate, bracket))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'FullyAbove' in w and 'emit-only' in w for w in result.warnings)
        assert result.translations['plate'][2] == pytest.approx(0.0, abs=1e-6)

    def test_sketch_point_fully_above_is_refused_geometry_unchanged(self):
        """Sketch XY has no FullyAbove residual — do not invent a hinge."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((0.0 * inch, 4.0 * inch), fixed=True)\n'
            'AddConstraint(FullyAbove(A, B))\n'
        )
        result = solve_aidl(text)
        assert any(
            'sketch FullyAbove is not a residual' in w
            and 'no AABB invent' in w
            for w in result.warnings)
        assert not any(
            'sketch Above is not a residual' in w
            for w in result.warnings)
        assert not any(
            'sketch FullyAbove is not a residual' in w and 'Taller' in w
            for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)

class TestAidlFullyInFrontHonesty:
    """Named FullyInFront consume or honest refuse — no AABB invent.

    FullyInFront is AIDL's Beyond- longitudinal alias of
    InFront (deGravity/aidl). Assembly consume uses the
    same ``+Y``/``-Y`` faces as InFront. Sketch FullyInFront
    has no residual. Emit of InFront / Behind / Deeper
    stays those names — FullyInFront is not invented from
    AABB or pose.
    """

    def test_assembly_from_aidl_reconstructs_fully_in_front_as_beyond_minus(self):
        """FullyInFront(front, back) mates back +Y to front −Y."""
        text = (
            'Assembly("stack")\n'
            'back = Solid("back")\n'
            'front = Solid("front")\n'
            'AddConstraint(FullyInFront(front, back))\n'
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

    def test_fully_in_front_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'back = Solid("back")\n'
            'front = Solid("front")\n'
            'AddConstraint(FullyInFront(front, back))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert result.translations['back'][1] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['front'][1] == pytest.approx(0.0, abs=1e-9)

    def test_fully_in_front_moves_the_free_instance(self):
        """Authored FullyInFront is Beyond- longitudinal — same +Y/−Y flush."""
        from kenforma.assembly.solver import solve_assembly

        src = _in_front_from_mates()
        front = src.instances[1]
        front.translate(0.0 * inch, 3.0 * inch, 0.0 * inch)
        text = (
            'Assembly("stack")\n'
            'back = Solid("back")\n'
            'front = Solid("front")\n'
            'AddConstraint(FullyInFront(front, back))\n'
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

    def test_distance_fully_in_front_consumes_authored_gap(self):
        """Third-arg FullyInFront is authored OFFSET — never invented."""
        from kenforma.assembly.solver import solve_assembly

        src = _stack_in_front_from_mates()
        front = src.instances[1]
        front.translate(0.0 * inch, 3.0 * inch, 0.0 * inch)
        text = (
            'Assembly("stack")\n'
            'back = Solid("back")\n'
            'front = Solid("front")\n'
            'AddConstraint(FullyInFront(front, back, 0.25 * inch))\n'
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

    def test_drawing_child_fully_in_front_consumes(self):
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'back = Solid("back")\n'
            'front = Solid("front")\n'
            'AddConstraint(FullyInFront(front, back))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'FullyInFront' in w and 'emit-only' in w for w in result.warnings)
        assert result.translations['front'][1] == pytest.approx(0.0, abs=1e-6)

    def test_sketch_point_fully_in_front_is_refused_geometry_unchanged(self):
        """Sketch XY has no FullyInFront residual — do not invent a hinge."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((0.0 * inch, 4.0 * inch), fixed=True)\n'
            'AddConstraint(FullyInFront(A, B))\n'
        )
        result = solve_aidl(text)
        assert any(
            'sketch FullyInFront is not a residual' in w
            and 'no AABB invent' in w
            for w in result.warnings)
        assert not any(
            'sketch InFront is not a residual' in w
            for w in result.warnings)
        assert not any(
            'sketch FullyInFront is not a residual' in w and 'Deeper' in w
            for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)

class TestAidlFullyBelowHonesty:
    """Named FullyBelow consume or honest refuse — no AABB invent.

    FullyBelow is AIDL's Beyond- vertical alias of
    Below (deGravity/aidl). Assembly consume uses the
    same ``+Z``/``-Z`` faces as Below. Sketch FullyBelow
    has no residual. Emit of Above / Below / Taller
    stays those names — FullyBelow is not invented from
    AABB or pose.
    """

    def test_assembly_from_aidl_reconstructs_fully_below_as_beyond_minus(self):
        """FullyBelow(bracket, plate) mates bracket +Z to plate −Z."""
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(FullyBelow(bracket, plate))\n'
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

    def test_fully_below_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(FullyBelow(bracket, plate))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert result.translations['bracket'][2] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['plate'][2] == pytest.approx(0.0, abs=1e-9)

    def test_fully_below_moves_the_free_instance(self):
        """Authored FullyBelow is Beyond- vertical — same +Z/−Z flush."""
        from kenforma.assembly.solver import solve_assembly

        src = _flush_above_from_mates()
        plate = src.instances[1]
        plate.translate(0.0 * inch, 0.0 * inch, 5.0 * inch)
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(FullyBelow(bracket, plate))\n'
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

    def test_distance_fully_below_consumes_authored_gap(self):
        """Third-arg FullyBelow is authored OFFSET — never invented."""
        from kenforma.assembly.solver import solve_assembly

        src = _stack_above_from_mates()
        plate = src.instances[1]
        plate.translate(0.0 * inch, 0.0 * inch, 5.0 * inch)
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(FullyBelow(bracket, plate, 0.375 * inch))\n'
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

    def test_drawing_child_fully_below_consumes(self):
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(FullyBelow(bracket, plate))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'FullyBelow' in w and 'emit-only' in w for w in result.warnings)
        assert result.translations['plate'][2] == pytest.approx(0.0, abs=1e-6)

    def test_sketch_point_fully_below_is_refused_geometry_unchanged(self):
        """Sketch XY has no FullyBelow residual — do not invent a hinge."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((0.0 * inch, 4.0 * inch), fixed=True)\n'
            'AddConstraint(FullyBelow(A, B))\n'
        )
        result = solve_aidl(text)
        assert any(
            'sketch FullyBelow is not a residual' in w
            and 'no AABB invent' in w
            for w in result.warnings)
        assert not any(
            'sketch Below is not a residual' in w
            for w in result.warnings)
        assert not any(
            'sketch FullyBelow is not a residual' in w and 'Taller' in w
            for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)

class TestAidlFullyBehindHonesty:
    """Named FullyBehind consume or honest refuse — no AABB invent.

    FullyBehind is AIDL's Beyond+ longitudinal alias of
    Behind (deGravity/aidl). Assembly consume uses the
    same ``+Y``/``-Y`` faces as Behind. Sketch FullyBehind
    has no residual. Emit of InFront / Behind / FullyInFront
    stays those names — FullyBehind is not invented from
    AABB or pose.
    """

    def test_assembly_from_aidl_reconstructs_fully_behind_as_beyond_plus(self):
        """FullyBehind(back, front) mates back +Y to front −Y."""
        text = (
            'Assembly("stack")\n'
            'back = Solid("back")\n'
            'front = Solid("front")\n'
            'AddConstraint(FullyBehind(back, front))\n'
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

    def test_fully_behind_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'back = Solid("back")\n'
            'front = Solid("front")\n'
            'AddConstraint(FullyBehind(back, front))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert result.translations['back'][1] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['front'][1] == pytest.approx(0.0, abs=1e-9)

    def test_fully_behind_moves_the_free_instance(self):
        """Authored FullyBehind is Beyond+ longitudinal — same +Y/−Y flush."""
        from kenforma.assembly.solver import solve_assembly

        src = _in_front_from_mates()
        front = src.instances[1]
        front.translate(0.0 * inch, 3.0 * inch, 0.0 * inch)
        text = (
            'Assembly("stack")\n'
            'back = Solid("back")\n'
            'front = Solid("front")\n'
            'AddConstraint(FullyBehind(back, front))\n'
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

    def test_distance_fully_behind_consumes_authored_gap(self):
        """Third-arg FullyBehind is authored OFFSET — never invented."""
        from kenforma.assembly.solver import solve_assembly

        src = _stack_in_front_from_mates()
        front = src.instances[1]
        front.translate(0.0 * inch, 3.0 * inch, 0.0 * inch)
        text = (
            'Assembly("stack")\n'
            'back = Solid("back")\n'
            'front = Solid("front")\n'
            'AddConstraint(FullyBehind(back, front, 0.25 * inch))\n'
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

    def test_drawing_child_fully_behind_consumes(self):
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'back = Solid("back")\n'
            'front = Solid("front")\n'
            'AddConstraint(FullyBehind(back, front))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'FullyBehind' in w and 'emit-only' in w for w in result.warnings)
        assert result.translations['front'][1] == pytest.approx(0.0, abs=1e-6)

    def test_sketch_point_fully_behind_is_refused_geometry_unchanged(self):
        """Sketch XY has no FullyBehind residual — do not invent a hinge."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((0.0 * inch, 4.0 * inch), fixed=True)\n'
            'AddConstraint(FullyBehind(A, B))\n'
        )
        result = solve_aidl(text)
        assert any(
            'sketch FullyBehind is not a residual' in w
            and 'no AABB invent' in w
            for w in result.warnings)
        assert not any(
            'sketch Behind is not a residual' in w
            for w in result.warnings)
        assert not any(
            'sketch FullyBehind is not a residual' in w and 'Deeper' in w
            for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)

class TestAidlRightAlignedHonesty:
    """Named RightAligned consume or honest refuse — no AABB invent.

    RightAligned is AIDL Aligned+ horizontal (deGravity/aidl).
    Assembly consume mates same-side ``+X``/``+X``. Sketch
    RightAligned has no residual. Emit of LeftOf / RightOf /
    FullyRightOf / Wider stays those names — RightAligned is
    not invented from AABB or pose.
    """

    def test_assembly_from_aidl_reconstructs_right_aligned_as_aligned_plus(self):
        """RightAligned(left, right) mates left +X to right +X."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(RightAligned(left, right))\n'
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

    def test_right_aligned_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(RightAligned(left, right))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert result.translations['left'][0] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['right'][0] == pytest.approx(0.0, abs=1e-9)

    def test_right_aligned_moves_the_free_instance(self):
        """Authored RightAligned is Aligned+ horizontal — same +X/+X flush."""
        from kenforma.assembly.solver import solve_assembly

        src = _right_aligned_from_mates()
        right = src.instances[1]
        right.translate(3.0 * inch, 0.0 * inch, 0.0 * inch)
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(RightAligned(left, right))\n'
        )
        asm, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        assert not any('emit-only' in w for w in skipped)
        assert asm.instances[1].transform[0, 3] == pytest.approx(3.0 * INCH_SI)
        mate = solve_assembly(asm)
        assert mate.converged
        assert asm.instances[1].transform[0, 3] == pytest.approx(0.0, abs=1e-6)
        assert asm.instances[0].transform[0, 3] == pytest.approx(0.0, abs=1e-6)
        assert right.transform[0, 3] == pytest.approx(3.0 * INCH_SI)

    def test_distance_right_aligned_consumes_authored_gap(self):
        """Third-arg RightAligned is authored OFFSET — never invented."""
        from kenforma.assembly.solver import solve_assembly

        src = _stack_right_aligned_from_mates()
        right = src.instances[1]
        right.translate(3.0 * inch, 0.0 * inch, 0.0 * inch)
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(RightAligned(left, right, 0.25 * inch))\n'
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

    def test_drawing_child_right_aligned_consumes(self):
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(RightAligned(left, right))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'RightAligned' in w and 'emit-only' in w for w in result.warnings)
        assert result.translations['right'][0] == pytest.approx(0.0, abs=1e-6)

    def test_honest_leftof_still_consumes_beside_authored_right_aligned(self):
        """LeftOf emit still consumes; RightAligned is not invented from it."""
        src = _left_of_from_mates()
        text = emit_aidl(src)
        assert 'AddConstraint(LeftOf(left, right))\n' in text
        assert 'RightAligned' not in text
        result = solve_aidl(src)
        assert result.converged, result.summary()
        assert not any(
            'LeftOf' in w and 'emit-only' in w for w in result.warnings)

    def test_sketch_point_right_aligned_is_refused_geometry_unchanged(self):
        """Sketch XY has no RightAligned residual — do not invent a hinge."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((0.0 * inch, 4.0 * inch), fixed=True)\n'
            'AddConstraint(RightAligned(A, B))\n'
        )
        result = solve_aidl(text)
        assert any(
            'sketch RightAligned is not a residual' in w
            and 'no AABB invent' in w
            for w in result.warnings)
        assert not any(
            'sketch RightOf' in w
            for w in result.warnings)
        assert not any(
            'sketch RightAligned is not a residual' in w and 'Wider' in w
            for w in result.warnings)
        assert not any('emit-only' in w for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)

class TestAidlLeftAlignedHonesty:
    """Named LeftAligned consume or honest refuse — no AABB invent.

    LeftAligned is AIDL Aligned- horizontal (deGravity/aidl).
    Assembly consume mates same-side ``-X``/``-X``. Sketch
    LeftAligned has no residual. Emit of LeftOf / RightOf /
    FullyLeftOf / Wider stays those names — LeftAligned is
    not invented from AABB or pose.
    """

    def test_assembly_from_aidl_reconstructs_left_aligned_as_aligned_minus(self):
        """LeftAligned(left, right) mates left -X to right -X."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(LeftAligned(left, right))\n'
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

    def test_left_aligned_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(LeftAligned(left, right))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert result.translations['left'][0] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['right'][0] == pytest.approx(0.0, abs=1e-9)

    def test_left_aligned_moves_the_free_instance(self):
        """Authored LeftAligned is Aligned- horizontal — same -X/-X flush."""
        from kenforma.assembly.solver import solve_assembly

        src = _left_aligned_from_mates()
        right = src.instances[1]
        right.translate(3.0 * inch, 0.0 * inch, 0.0 * inch)
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(LeftAligned(left, right))\n'
        )
        asm, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        assert not any('emit-only' in w for w in skipped)
        assert asm.instances[1].transform[0, 3] == pytest.approx(3.0 * INCH_SI)
        mate = solve_assembly(asm)
        assert mate.converged
        assert asm.instances[1].transform[0, 3] == pytest.approx(0.0, abs=1e-6)
        assert asm.instances[0].transform[0, 3] == pytest.approx(0.0, abs=1e-6)
        assert right.transform[0, 3] == pytest.approx(3.0 * INCH_SI)

    def test_distance_left_aligned_consumes_authored_gap(self):
        """Third-arg LeftAligned is authored OFFSET — never invented.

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
            'AddConstraint(LeftAligned(left, right, 0.25 * inch))\n'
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

    def test_drawing_child_left_aligned_consumes(self):
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(LeftAligned(left, right))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'LeftAligned' in w and 'emit-only' in w for w in result.warnings)
        assert result.translations['right'][0] == pytest.approx(0.0, abs=1e-6)

    def test_sketch_right_aligned_and_left_aligned_refuses_are_not_one_skip(self):
        """Sketch RightAligned refuse and LeftAligned refuse are not one skip."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((0.0 * inch, 4.0 * inch), fixed=True)\n'
            'C = Point((2.0 * inch, 0.0 * inch))\n'
            'D = Point((2.0 * inch, 1.0 * inch), fixed=True)\n'
            'AddConstraint(RightAligned(A, B))\n'
            'AddConstraint(LeftAligned(C, D))\n'
        )
        result = solve_aidl(text)
        assert any(
            'sketch LeftAligned is not a residual' in w
            and 'no AABB invent' in w
            for w in result.warnings)
        assert any(
            'sketch RightAligned is not a residual' in w
            and 'no AABB invent' in w
            for w in result.warnings)
        assert not any(
            'sketch LeftAligned is not a residual' in w
            and 'sketch RightAligned is not a residual' in w
            for w in result.warnings)

class TestAidlTopAlignedHonesty:
    """Named TopAligned consume or honest refuse — no AABB invent.

    TopAligned is AIDL Aligned+ vertical (deGravity/aidl).
    Assembly consume mates same-side ``+Z``/``+Z``. Sketch
    TopAligned has no residual. Emit of Above / Below /
    FullyAbove / Taller stays those names — TopAligned is
    not invented from AABB or pose.
    """

    def test_assembly_from_aidl_reconstructs_top_aligned_as_aligned_plus(self):
        """TopAligned(left, right) mates left +Z to right +Z."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(TopAligned(left, right))\n'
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

    def test_top_aligned_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(TopAligned(left, right))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert result.translations['left'][2] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['right'][2] == pytest.approx(0.0, abs=1e-9)

    def test_top_aligned_moves_the_free_instance(self):
        """Authored TopAligned is Aligned+ vertical — same +Z/+Z flush."""
        from kenforma.assembly.solver import solve_assembly

        src = _top_aligned_from_mates()
        right = src.instances[1]
        right.translate(0.0 * inch, 0.0 * inch, 3.0 * inch)
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(TopAligned(left, right))\n'
        )
        asm, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        assert not any('emit-only' in w for w in skipped)
        assert asm.instances[1].transform[2, 3] == pytest.approx(3.0 * INCH_SI)
        mate = solve_assembly(asm)
        assert mate.converged
        assert asm.instances[1].transform[2, 3] == pytest.approx(0.0, abs=1e-6)
        assert asm.instances[0].transform[2, 3] == pytest.approx(0.0, abs=1e-6)
        assert right.transform[2, 3] == pytest.approx(3.0 * INCH_SI)

    def test_distance_top_aligned_consumes_authored_gap(self):
        """Third-arg TopAligned is authored OFFSET — never invented."""
        from kenforma.assembly.solver import solve_assembly

        src = _stack_top_aligned_from_mates()
        right = src.instances[1]
        right.translate(0.0 * inch, 0.0 * inch, 3.0 * inch)
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(TopAligned(left, right, 0.25 * inch))\n'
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

    def test_drawing_child_top_aligned_consumes(self):
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(TopAligned(left, right))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'TopAligned' in w and 'emit-only' in w for w in result.warnings)
        assert result.translations['right'][2] == pytest.approx(0.0, abs=1e-6)

class TestAidlBottomAlignedHonesty:
    """Named BottomAligned consume or honest refuse — no AABB invent.

    BottomAligned is AIDL Aligned- vertical (deGravity/aidl).
    Assembly consume mates same-side ``-Z``/``-Z``. Sketch
    BottomAligned has no residual. Emit of Above / Below /
    FullyBelow / Taller stays those names — BottomAligned is
    not invented from AABB or pose.
    """

    def test_assembly_from_aidl_reconstructs_bottom_aligned_as_aligned_minus(self):
        """BottomAligned(left, right) mates left -Z to right -Z."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(BottomAligned(left, right))\n'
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

    def test_bottom_aligned_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(BottomAligned(left, right))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert result.translations['left'][2] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['right'][2] == pytest.approx(0.0, abs=1e-9)

    def test_bottom_aligned_moves_the_free_instance(self):
        """Authored BottomAligned is Aligned- vertical — same -Z/-Z flush."""
        from kenforma.assembly.solver import solve_assembly

        src = _bottom_aligned_from_mates()
        right = src.instances[1]
        right.translate(0.0 * inch, 0.0 * inch, 3.0 * inch)
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(BottomAligned(left, right))\n'
        )
        asm, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        assert not any('emit-only' in w for w in skipped)
        assert asm.instances[1].transform[2, 3] == pytest.approx(3.0 * INCH_SI)
        mate = solve_assembly(asm)
        assert mate.converged
        assert asm.instances[1].transform[2, 3] == pytest.approx(0.0, abs=1e-6)
        assert asm.instances[0].transform[2, 3] == pytest.approx(0.0, abs=1e-6)
        assert right.transform[2, 3] == pytest.approx(3.0 * INCH_SI)

    def test_distance_bottom_aligned_consumes_authored_gap(self):
        """Third-arg BottomAligned is authored OFFSET — never invented.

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
            'AddConstraint(BottomAligned(left, right, 0.25 * inch))\n'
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

    def test_drawing_child_bottom_aligned_consumes(self):
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(BottomAligned(left, right))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'BottomAligned' in w and 'emit-only' in w for w in result.warnings)
        assert result.translations['right'][2] == pytest.approx(0.0, abs=1e-6)

    def test_sketch_top_aligned_and_bottom_aligned_refuses_are_not_one_skip(self):
        """Sketch TopAligned refuse and BottomAligned refuse are not one skip."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((0.0 * inch, 4.0 * inch), fixed=True)\n'
            'C = Point((2.0 * inch, 0.0 * inch))\n'
            'D = Point((2.0 * inch, 1.0 * inch), fixed=True)\n'
            'AddConstraint(TopAligned(A, B))\n'
            'AddConstraint(BottomAligned(C, D))\n'
        )
        result = solve_aidl(text)
        assert any(
            'sketch BottomAligned is not a residual' in w
            and 'no AABB invent' in w
            for w in result.warnings)
        assert any(
            'sketch TopAligned is not a residual' in w
            and 'no AABB invent' in w
            for w in result.warnings)
        assert not any(
            'sketch BottomAligned is not a residual' in w
            and 'sketch TopAligned is not a residual' in w
            for w in result.warnings)

class TestAidlFrontAlignedHonesty:
    """Named FrontAligned consume or honest refuse — no AABB invent.

    FrontAligned is AIDL Aligned+ depth (deGravity/aidl).
    Assembly consume mates same-side ``+Y``/``+Y``. Sketch
    FrontAligned has no residual. Emit of InFront / Behind /
    FullyInFront / Deeper stays those names — FrontAligned is
    not invented from AABB or pose.
    """

    def test_assembly_from_aidl_reconstructs_front_aligned_as_aligned_plus(self):
        """FrontAligned(left, right) mates left +Y to right +Y."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(FrontAligned(left, right))\n'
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

    def test_front_aligned_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(FrontAligned(left, right))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert result.translations['left'][1] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['right'][1] == pytest.approx(0.0, abs=1e-9)

    def test_front_aligned_moves_the_free_instance(self):
        """Authored FrontAligned is Aligned+ depth — same +Y/+Y flush."""
        from kenforma.assembly.solver import solve_assembly

        src = _front_aligned_from_mates()
        right = src.instances[1]
        right.translate(0.0 * inch, 3.0 * inch, 0.0 * inch)
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(FrontAligned(left, right))\n'
        )
        asm, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        assert not any('emit-only' in w for w in skipped)
        assert asm.instances[1].transform[1, 3] == pytest.approx(3.0 * INCH_SI)
        mate = solve_assembly(asm)
        assert mate.converged
        assert asm.instances[1].transform[1, 3] == pytest.approx(0.0, abs=1e-6)
        assert asm.instances[0].transform[1, 3] == pytest.approx(0.0, abs=1e-6)
        assert right.transform[1, 3] == pytest.approx(3.0 * INCH_SI)

    def test_distance_front_aligned_consumes_authored_gap(self):
        """Third-arg FrontAligned is authored OFFSET — never invented."""
        from kenforma.assembly.solver import solve_assembly

        src = _stack_front_aligned_from_mates()
        right = src.instances[1]
        right.translate(0.0 * inch, 3.0 * inch, 0.0 * inch)
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(FrontAligned(left, right, 0.25 * inch))\n'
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

    def test_drawing_child_front_aligned_consumes(self):
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(FrontAligned(left, right))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'FrontAligned' in w and 'emit-only' in w for w in result.warnings)
        assert result.translations['right'][1] == pytest.approx(0.0, abs=1e-6)

class TestAidlBackAlignedHonesty:
    """Named BackAligned consume or honest refuse — no AABB invent.

    BackAligned is AIDL Aligned- depth (deGravity/aidl).
    Assembly consume mates same-side ``-Y``/``-Y``. Sketch
    BackAligned has no residual. Emit of InFront / Behind /
    FullyBehind / Deeper stays those names — BackAligned is
    not invented from AABB or pose.
    """

    def test_assembly_from_aidl_reconstructs_back_aligned_as_aligned_minus(self):
        """BackAligned(left, right) mates left -Y to right -Y."""
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(BackAligned(left, right))\n'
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

    def test_back_aligned_text_solves_at_identity(self):
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(BackAligned(left, right))\n'
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert result.translations['left'][1] == pytest.approx(0.0, abs=1e-9)
        assert result.translations['right'][1] == pytest.approx(0.0, abs=1e-9)

    def test_back_aligned_moves_the_free_instance(self):
        """Authored BackAligned is Aligned- depth — same -Y/-Y flush."""
        from kenforma.assembly.solver import solve_assembly

        src = _back_aligned_from_mates()
        right = src.instances[1]
        right.translate(0.0 * inch, 3.0 * inch, 0.0 * inch)
        text = (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(BackAligned(left, right))\n'
        )
        asm, skipped = assembly_from_aidl(text, source=src)
        assert skipped == []
        assert not any('emit-only' in w for w in skipped)
        assert asm.instances[1].transform[1, 3] == pytest.approx(3.0 * INCH_SI)
        mate = solve_assembly(asm)
        assert mate.converged
        assert asm.instances[1].transform[1, 3] == pytest.approx(0.0, abs=1e-6)
        assert asm.instances[0].transform[1, 3] == pytest.approx(0.0, abs=1e-6)
        assert right.transform[1, 3] == pytest.approx(3.0 * INCH_SI)

    def test_distance_back_aligned_consumes_authored_gap(self):
        """Third-arg BackAligned is authored OFFSET — never invented.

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
            'AddConstraint(BackAligned(left, right, 0.25 * inch))\n'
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

    def test_drawing_child_back_aligned_consumes(self):
        text = _wrap_as_drawing(
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(BackAligned(left, right))\n',
            title='stack', ident='stack',
        )
        result = solve_aidl(text)
        assert result.converged, result.summary()
        assert not any(
            'BackAligned' in w and 'emit-only' in w for w in result.warnings)
        assert result.translations['right'][1] == pytest.approx(0.0, abs=1e-6)

    def test_sketch_front_aligned_and_back_aligned_refuses_are_not_one_skip(self):
        """Sketch FrontAligned refuse and BackAligned refuse are not one skip."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((0.0 * inch, 4.0 * inch), fixed=True)\n'
            'C = Point((2.0 * inch, 0.0 * inch))\n'
            'D = Point((2.0 * inch, 1.0 * inch), fixed=True)\n'
            'AddConstraint(FrontAligned(A, B))\n'
            'AddConstraint(BackAligned(C, D))\n'
        )
        result = solve_aidl(text)
        assert any(
            'sketch BackAligned is not a residual' in w
            and 'no AABB invent' in w
            for w in result.warnings)
        assert any(
            'sketch FrontAligned is not a residual' in w
            and 'no AABB invent' in w
            for w in result.warnings)
        assert not any(
            'sketch FrontAligned is not a residual' in w
            and 'sketch BackAligned is not a residual' in w
            for w in result.warnings)

class TestAidlWidthHeightDepthRefuse:
    """Named Width/Height/Depth: honest refuse — Kenforma has no AABB size."""

    _CTORS = ('Width', 'Height', 'Depth')

    def test_sketch_width_is_not_consumed_as_length(self):
        """Length still consumes; Width on the same line refuses."""
        text = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Horizontal(L))\n'
            'AddConstraint(Length(L, 5.0 * inch))\n'
            'AddConstraint(Width(L, 2.0 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Width' in w and 'no AABB invent' in w for w in result.warnings)
        assert not any('Length' in w and 'AABB' in w for w in result.warnings)
        ax, ay = result.positions['A']
        bx, by = result.positions['B']
        assert abs(bx - ax) == pytest.approx(5.0 * INCH_SI, rel=1e-3)
        assert ay == pytest.approx(by, abs=1e-6)

    def test_assembly_each_ctor_is_refused(self):
        for ctor, span in (
            ('Width', '1.0'), ('Height', '2.0'), ('Depth', '0.5'),
        ):
            text = (
                'Assembly("stack")\n'
                'bracket = Solid("bracket")\n'
                f'AddConstraint({ctor}(bracket, {span} * inch))\n'
            )
            asm, skipped = assembly_from_aidl(text)
            assert any(
                ctor in w and 'no AABB invent' in w for w in skipped
            ), ctor
            assert asm.mates == []

    def test_solve_aidl_assembly_text_refuses_without_moving(self):
        text = (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'AddConstraint(Height(bracket, 2.0 * inch))\n'
        )
        result = solve_aidl(text)
        assert any(
            'Height' in w and 'no AABB invent' in w for w in result.warnings)
        assert result.translations['bracket'] == pytest.approx((0.0, 0.0, 0.0))

    def test_drawing_child_refuses(self):
        solid = (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((0.0 * inch, 1.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Depth(L, 2.0 * inch))\n'
        )
        result = solve_aidl(_wrap_as_drawing(solid, ident='part'))
        assert any(
            'Depth' in w and 'no AABB invent' in w for w in result.warnings)
        _bx, by = result.positions['B']
        assert by == pytest.approx(INCH_SI, rel=1e-9)

    def test_drawing_root_refuses(self):
        """WHD on the Drawing node is refused, not silently dropped."""
        text = (
            'Drawing("sheet")\n'
            'bracket = Solid("bracket")\n'
            'AddConstraint(Height(bracket, 2.0 * inch))\n'
            'AddConstraint(Width(bracket, 1.0 * inch))\n'
            'AddConstraint(Depth(bracket, 0.5 * inch))\n'
        )
        result = solve_aidl(text)
        for name in self._CTORS:
            assert any(name in w and 'no AABB invent' in w for w in result.warnings)
        assert result.converged

    def test_emit_boxed_assembly_does_not_invent(self):
        src, _a, _b = _two_solids(
            left_part=_inch_box(1, 2, 0.5, 'bracket'),
            right_part=_inch_box(2, 2, 0.5, 'plate'),
        )
        text = emit_aidl(src)
        assert 'Width(' not in text
        assert 'Height(' not in text
        assert 'Depth(' not in text
        assert 'AddConstraint' not in text
