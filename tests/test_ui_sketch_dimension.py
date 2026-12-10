"""
U1 item 3, the sketch half — where a sketch's dimensions are. Cloud tier.

No Qt. ``kenforma/ui/sketch_dimension.py`` produces the same
:class:`~kenforma.ui.dimension_drag.DimensionBox` the sheet half does,
so ``dimension_at`` and ``resized_to`` are shared rather than written
twice; what is tested here is the placing, and which constraints count
as dimensions at all.

``distance`` and ``angle`` are drawn. The kernel keeps the second
entity on ``==`` (``rhs`` stays the other point or line; the number
lives in ``value``). Smart Dimension S2a lifts those kinds into
``DIMENSIONED_KINDS`` so the preview can paint them (U1).
"""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from kenforma.sketch import Sketch
from kenforma.ui.dimension_drag import DimensionBox, dimension_at
from kenforma.ui.sketch_dimension import (
    DIMENSIONED_KINDS, LABEL_OFFSET_MM, dimension_boxes, dimension_caption,
)
from kenforma.units import UnitSystem, inch

BRACKET = Path(__file__).parent.parent / 'examples' / 'bracket.kenforma'


def plate(width=6.0, height=4.0) -> Sketch:
    """A rectangle with two dimensioned sides, solved by construction."""
    sk = Sketch('plate', UnitSystem('inch', 'degree'))
    a = sk.point(0.0 * inch, 0.0 * inch)
    b = sk.point(width * inch, 0.0 * inch)
    c = sk.point(width * inch, height * inch)
    bottom = sk.line(a, b, name='BOTTOM')
    right = sk.line(b, c, name='RIGHT')
    sk.constrain(
        sk.fixed_point(a),
        sk.horizontal(bottom),
        sk.length(bottom) == width * inch,
        sk.length(right) == height * inch,
    )
    return sk


# ── What counts as a dimension ────────────────────────────────────────────────

class TestWhichConstraints:

    def test_a_dimensioned_length_is_one(self):
        boxes = dimension_boxes(plate())
        assert [b.label for b in boxes] == ['BOTTOM', 'RIGHT']

    def test_a_geometric_constraint_is_not(self):
        """``horizontal`` and ``fixed_point`` are in the same list and
        measure nothing."""
        assert all(b.label in ('BOTTOM', 'RIGHT')
                   for b in dimension_boxes(plate()))

    def test_an_undimensioned_length_is_not(self):
        """``sk.length(L)`` without ``== value`` constrains nothing and
        has no number to drag."""
        sk = Sketch('s', UnitSystem('inch', 'degree'))
        a, b = sk.point(0.0 * inch, 0.0 * inch), sk.point(2.0 * inch,
                                                          0.0 * inch)
        line = sk.line(a, b, name='L')
        sk.constrain(sk.length(line))
        assert dimension_boxes(sk) == []

    def test_a_bare_number_is_not_a_length(self):
        """Strict units. A value with no unit could be inches as easily
        as metres, and guessing is how a part changes size by 25.4."""
        sk = Sketch('s', UnitSystem('inch', 'degree'))
        a, b = sk.point(0.0 * inch, 0.0 * inch), sk.point(2.0 * inch,
                                                          0.0 * inch)
        line = sk.line(a, b, name='L')
        sk.constrain(sk.length(line) == 2.0)
        assert dimension_boxes(sk) == []

    def test_a_sketch_with_no_constraints_has_none(self):
        assert dimension_boxes(Sketch('s', UnitSystem('inch',
                                                      'degree'))) == []

    def test_something_that_is_not_a_sketch_is_not_an_error(self):
        assert dimension_boxes(object()) == []


# ── Where they sit ────────────────────────────────────────────────────────────

class TestPlacement:

    def test_a_length_is_drawn_between_the_lines_own_ends(self):
        box = dimension_boxes(plate())[0]
        assert box.a == pytest.approx((0.0, 0.0))
        assert box.b == pytest.approx((152.4, 0.0))

    def test_the_value_is_the_constraints_not_the_geometrys(self):
        """They agree on a solved sketch and are not the same number:
        one is what the author asked for, the other what the sketch
        currently is, and their ratio is what scales a drag."""
        box = dimension_boxes(plate())[0]
        assert box.length_mm == pytest.approx(152.4)
        assert box.drawn_mm == pytest.approx(152.4)

    def test_the_index_is_the_constraints_place_in_the_sketch(self):
        """So a box stays identifiable across a re-render."""
        sk = plate()
        boxes = dimension_boxes(sk)
        assert [sk.constraints[b.index].kind for b in boxes] \
            == ['length', 'length']

    def test_the_label_sits_beside_the_geometry_not_on_it(self):
        box = dimension_boxes(plate())[0]
        assert box.text_pos[1] == pytest.approx(LABEL_OFFSET_MM)

    def test_two_dimensions_do_not_land_on_each_other(self):
        """A sketch has no ``pos`` for the author to place a dimension
        with, so the stacking is the whole of the placement."""
        boxes = dimension_boxes(plate())
        assert boxes[0].text_pos != boxes[1].text_pos

    def test_a_zero_length_line_is_skipped(self):
        sk = Sketch('s', UnitSystem('inch', 'degree'))
        a = sk.point(0.0 * inch, 0.0 * inch)
        b = sk.point(0.0 * inch, 0.0 * inch)
        line = sk.line(a, b, name='L')
        sk.constrain(sk.length(line) == 2.0 * inch)
        assert dimension_boxes(sk) == []


# ── The shared half really is shared ──────────────────────────────────────────

class TestSharedWithTheSheetHalf:

    def test_the_pointer_grabs_one_through_dimension_at(self):
        """The same function the drawing preview uses, on boxes built
        here — which is the point of producing the sheet half's type
        rather than a second one."""
        boxes = dimension_boxes(plate())
        assert dimension_at(boxes, 76.2, LABEL_OFFSET_MM) is boxes[0]

    def test_a_press_away_from_every_dimension_grabs_nothing(self):
        assert dimension_at(dimension_boxes(plate()), 400.0, 400.0) is None

    def test_dragging_along_it_asks_for_a_longer_part(self):
        box = dimension_boxes(plate())[0]
        assert box.resized_to(6.35, 0.0) == pytest.approx(158.75)

    def test_dragging_across_it_asks_for_nothing(self):
        box = dimension_boxes(plate())[0]
        assert box.resized_to(0.0, 25.0) == pytest.approx(152.4)


# ── The shipped bracket, end to end through the tracing ───────────────────────

def test_the_shipped_brackets_profile_carries_its_two_parameters():
    """``WIDTH`` and ``HEIGHT``, as the sketch sees them — and both
    trace, because the part a sketch belongs to is the file in the
    editor. This is the half of item 3 with no open question in it."""
    from kenforma.runner import KenformaRunner
    from kenforma.ui.dimension_drag import ParameterEdit, apply_resize

    result = KenformaRunner().run(str(BRACKET))
    assert result.success, result.errors
    sketch = next(f.params['sketch'] for f in result.part.features
                  if f.kind == 'sketch')
    boxes = dimension_boxes(sketch)
    assert sorted(round(b.length_mm, 1) for b in boxes) == [101.6, 152.4]

    source = BRACKET.read_text(encoding='utf-8')
    width = next(b for b in boxes if round(b.length_mm, 1) == 152.4)
    edit = apply_resize(source, width.length_mm,
                        width.resized_to(6.35, 0.0), label=width.label)
    assert isinstance(edit, ParameterEdit)
    assert edit.constant_name == 'WIDTH'
    assert 'WIDTH     = 6.25 * inch' in edit.text


# ── The defect that keeps distance and angle out ──────────────────────────────

def test_a_dimensioned_distance_keeps_the_entity_it_measures_to():
    """Flipped when the kernel seat fixed the defect this used to pin.

    ``ConstraintExpr.__eq__`` assigned ``rhs = other`` unconditionally, so
    ``sk.distance(a, b) == 5 * inch`` kept the value and dropped ``b`` —
    and ``ConstraintBuilder._distance``, which needs ``rhs`` to be a
    ``SketchPoint`` *and* ``value`` to be set, then produced no equation
    at all. ``rhs`` is now only filled when it is empty, so both survive.

    ``distance`` is still not in :data:`DIMENSIONED_KINDS`: the reason
    was a defect, and now it is a decision this seat has not taken.
    Placing one needs ``_endpoints_mm`` to handle a point pair, which is
    UI work, not kernel work."""
    from kenforma.sketch._base import ConstraintExpr

    sk = Sketch('s', UnitSystem('inch', 'degree'))
    a, b = sk.point(0.0 * inch, 0.0 * inch), sk.point(2.0 * inch, 0.0 * inch)

    undimensioned = sk.distance(a, b)
    assert undimensioned.rhs is b

    dimensioned = undimensioned == 5.0 * inch
    assert isinstance(dimensioned, ConstraintExpr)
    assert dimensioned.rhs is b
    assert dimensioned.value == 5.0 * inch


def test_a_dimensioned_two_line_angle_keeps_its_second_line():
    """The same flip. This one had been the worse of the two: ``_angle``
    fell through to its "angle from +X" branch when ``rhs`` was not a
    ``SketchLine``, so a dimensioned two-line angle did not fail — it
    silently constrained something else."""
    sk = Sketch('s', UnitSystem('inch', 'degree'))
    o = sk.point(0.0 * inch, 0.0 * inch)
    p = sk.point(1.0 * inch, 0.0 * inch)
    q = sk.point(0.0 * inch, 1.0 * inch)
    first, second = sk.line(o, p, name='A'), sk.line(o, q, name='B')

    assert sk.angle(first, second).rhs is second
    assert (sk.angle(first, second) == 45.0).rhs is second


def test_a_distance_and_an_angle_are_drawn():
    """Point–point distance and a two-line angle are boxes, not skipped."""
    from kenforma.units import degree

    sk = Sketch('s', UnitSystem('inch', 'degree'))
    a = sk.point(0.0 * inch, 0.0 * inch, name='A')
    b = sk.point(2.0 * inch, 0.0 * inch, name='B')
    c = sk.point(0.0 * inch, 2.0 * inch, name='C')
    horizontal = sk.line(a, b, name='H')
    vertical = sk.line(a, c, name='V')
    sk.constrain(
        sk.distance(b, c) == 2.0 * inch,
        sk.angle(horizontal, vertical) == 90.0 * degree,
    )
    boxes = dimension_boxes(sk)
    kinds = sorted(box.kind for box in boxes)
    assert kinds == ['angle', 'distance']
    assert all(box.length_mm > 0 for box in boxes)


def test_the_kinds_that_are_dimensions_are_stated_not_inferred():
    """A list rather than "anything with a value", so adding a kind is a
    decision somebody makes — and now that the kernel defect is fixed,
    adding ``distance`` and ``angle`` is available to be taken."""
    assert DIMENSIONED_KINDS == ('length', 'distance', 'angle', 'radius')
    assert math.isfinite(LABEL_OFFSET_MM) and LABEL_OFFSET_MM > 0


def _caption_box(length_mm, *, kind='linear', reference=False):
    return DimensionBox(
        index=0, label='L', a=(0.0, 0.0), b=(length_mm, 0.0),
        text_pos=(length_mm / 2.0, 6.0), length_mm=length_mm,
        drawn_mm=length_mm, kind=kind, reference=reference,
    )


def test_a_driven_dimension_uses_solidworks_brackets():
    """#3417: driven vs driving is the parenthetical, not hue.

    Error and driven stay the approved roles (protan ΔE is below 10).
    The caption is the non-colour cue.
    """
    assert dimension_caption(_caption_box(45.0)) == '45.00'
    assert dimension_caption(_caption_box(45.0, reference=True)) == '(45.00)'
    assert dimension_caption(
        _caption_box(45.0, kind='angle')) == '45.0°'
    assert dimension_caption(
        _caption_box(45.0, kind='angle', reference=True)) == '(45.0°)'
    assert dimension_caption(
        _caption_box(12.5, kind='radius', reference=True)) == '(R12.50)'
