"""
U1 item 3 — drag a dimension, change the parameter. Cloud tier.

No Qt here. ``kenforma/ui/dimension_drag.py`` has no Qt import for the
same reason ``view_drag`` has none: the tracing rule is the work, and a
rule that can only be exercised on a machine with a display is a rule
that is exercised once.

Two halves, tested apart:

* **which dimension the pointer grabbed**, and what a drag of so many
  sheet millimetres asks the value to become — geometry, and the view
  scale taken as the ratio of what a dimension prints to how far apart
  it is drawn;
* **what the drop writes** — the tracing rule, which is where every
  refusal lives.

The part source used below is inline rather than an example file,
because these tests are about text: a fixture that came off disk would
make every assertion a claim about ``bracket.kenforma`` as well.
``test_the_shipped_bracket_traces`` is the one that deliberately does
use the shipped part, so the rule is not only tested against sources
written to suit it.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.ui.dimension_drag import (
    DimensionBox, ParameterEdit, apply_resize, dimension_at,
    format_magnitude,
)
from kenforma.ui.picking import Refusal

BRACKET = Path(__file__).parent.parent / 'examples' / 'bracket.kenforma'

#: 6.0 inch, in the millimetres a dimension prints.
SIX_INCH_MM = 152.4

PART = '''\
from kenforma.units import inch
from kenforma.part import Part

WIDTH  = 6.0 * inch
HEIGHT = 4.0 * inch

part = Part(name='plate')
'''


def box(*, length_mm=SIX_INCH_MM, drawn_mm=SIX_INCH_MM,
        a=(0.0, 0.0), b=None, text_pos=(76.2, 20.0), index=0,
        label='width') -> DimensionBox:
    """A DimensionBox with the horizontal-and-1:1 defaults spelled out."""
    return DimensionBox(index=index, label=label,
                        a=a, b=b if b is not None else (drawn_mm, 0.0),
                        text_pos=text_pos,
                        length_mm=length_mm, drawn_mm=drawn_mm)


# ── What a drag measures ──────────────────────────────────────────────────────

class TestWhatADragAsksFor:

    def test_dragging_along_the_dimension_lengthens_it(self):
        assert box().resized_to(10.0, 0.0) == pytest.approx(SIX_INCH_MM + 10)

    def test_dragging_back_shortens_it(self):
        assert box().resized_to(-10.0, 0.0) == pytest.approx(SIX_INCH_MM - 10)

    def test_dragging_across_it_changes_nothing(self):
        """Moving the label is a different gesture, and not this one."""
        assert box().resized_to(0.0, 25.0) == pytest.approx(SIX_INCH_MM)

    def test_only_the_component_along_the_dimension_counts(self):
        assert box().resized_to(10.0, 40.0) == pytest.approx(SIX_INCH_MM + 10)

    def test_a_half_scale_view_asks_for_twice_the_model_length(self):
        """The view's scale is the ratio of what the dimension prints to
        how far apart it is drawn — carried on the box so this module
        never has to know what a view is. At 1:2, ten millimetres of
        mouse is twenty millimetres of part."""
        half = box(length_mm=SIX_INCH_MM, drawn_mm=SIX_INCH_MM / 2)
        assert half.resized_to(10.0, 0.0) == pytest.approx(SIX_INCH_MM + 20)

    def test_a_diagonal_dimension_lengthens_along_itself(self):
        diagonal = box(length_mm=100.0, drawn_mm=100.0,
                       a=(0.0, 0.0), b=(60.0, 80.0))
        assert diagonal.resized_to(6.0, 8.0) == pytest.approx(110.0)


# ── Which dimension the pointer grabbed ───────────────────────────────────────

class TestGrabbing:

    def test_a_press_on_the_dimension_line_grabs_it(self):
        """The line the user aims at runs through the *text*, parallel
        to the measured endpoints — not through the endpoints
        themselves, which is where the part is."""
        one = box(text_pos=(76.2, 20.0))
        assert dimension_at([one], 76.2, 20.0) is one

    def test_a_press_on_the_measured_geometry_does_not(self):
        one = box(text_pos=(76.2, 20.0))
        assert dimension_at([one], 76.2, 0.0) is None

    def test_a_press_just_past_the_end_of_the_line_does_not(self):
        one = box(text_pos=(76.2, 20.0))
        assert dimension_at([one], SIX_INCH_MM + 10.0, 20.0) is None

    def test_a_press_within_the_pad_grabs_it(self):
        one = box(text_pos=(76.2, 20.0))
        assert dimension_at([one], 76.2, 22.0) is one

    def test_the_nearest_wins_not_the_first(self):
        """Dimensions on a crowded sheet overlap, and "the one I clicked
        on" is the closest one every time."""
        far = box(index=0, label='far', text_pos=(76.2, 20.0))
        near = box(index=1, label='near', text_pos=(76.2, 23.0))
        assert dimension_at([far, near], 76.2, 22.5) is near

    def test_nothing_there_is_None(self):
        assert dimension_at([box()], 300.0, 300.0) is None

    def test_no_dimensions_is_None(self):
        assert dimension_at([], 10.0, 10.0) is None


# ── The tracing rule ──────────────────────────────────────────────────────────

class TestTracing:

    def test_one_constant_holds_the_value_and_is_rewritten(self):
        edit = apply_resize(PART, SIX_INCH_MM, 158.75, label='width')
        assert isinstance(edit, ParameterEdit)
        assert 'WIDTH  = 6.25 * inch' in edit.text
        assert edit.constant_name == 'WIDTH'
        assert edit.summary == 'WIDTH = 6.25 * inch'
        assert not edit.promoted

    def test_nothing_else_in_the_file_moves(self):
        edit = apply_resize(PART, SIX_INCH_MM, 158.75)
        before = PART.splitlines()
        after = edit.text.splitlines()
        assert len(before) == len(after)
        assert [i for i, (x, y) in enumerate(zip(before, after)) if x != y] \
            == [3]

    def test_the_line_the_cursor_goes_to_is_the_constants(self):
        edit = apply_resize(PART, SIX_INCH_MM, 158.75)
        assert edit.text.splitlines()[edit.constant_line - 1] \
            .startswith('WIDTH')

    def test_the_unit_the_author_wrote_is_kept(self):
        """A part dimensioned in inches is rewritten in inches. The
        drag arrives in millimetres and leaves in whatever the literal
        was already saying."""
        source = PART.replace('WIDTH  = 6.0 * inch', 'WIDTH  = 152.4 * mm') \
                     .replace('import inch', 'import inch, mm')
        edit = apply_resize(source, SIX_INCH_MM, 158.75)
        assert 'WIDTH  = 158.75 * mm' in edit.text

    def test_a_value_no_literal_holds_is_refused(self):
        """Most spans are this: a distance the source computes rather
        than states."""
        refusal = apply_resize(PART, 114.3, 120.0, label='hole span')
        assert isinstance(refusal, Refusal)
        assert '114.3' in str(refusal)
        assert 'hole span' in str(refusal)

    def test_two_literals_with_the_same_value_are_refused_by_name(self):
        source = PART.replace('HEIGHT = 4.0 * inch', 'HEIGHT = 6.0 * inch')
        refusal = apply_resize(source, SIX_INCH_MM, 158.75)
        assert isinstance(refusal, Refusal)
        assert 'WIDTH' in str(refusal) and 'HEIGHT' in str(refusal)

    def test_a_computed_constant_is_not_a_literal(self):
        """``HALF = WIDTH / 2`` holds a length and is not one. It is not
        a candidate, so a dimension measuring it is refused for having
        no literal rather than rewritten into an expression."""
        source = PART + 'HALF = WIDTH / 2\n'
        refusal = apply_resize(source, SIX_INCH_MM / 2, 80.0)
        assert isinstance(refusal, Refusal)

    def test_an_angle_is_not_a_length(self):
        """``152.4 * degree`` is 152.4 of something, and a linear
        dimension that matched it would be matching a number, not a
        value. The file below holds no length at all, so a candidate
        here could only be the angle."""
        source = ('from kenforma.units import degree\n\n'
                  'DRAFT = 152.4 * degree\n')
        refusal = apply_resize(source, 152.4, 158.75)
        assert isinstance(refusal, Refusal)

    def test_an_angle_beside_a_length_is_not_a_second_candidate(self):
        """The same file with a real 152.4 mm in it resolves to exactly
        one match — if ``degree`` counted, this would be the ambiguity
        refusal instead."""
        source = PART.replace('import inch', 'import degree, inch') \
                     .replace('HEIGHT = 4.0 * inch', 'DRAFT = 152.4 * degree')
        edit = apply_resize(source, SIX_INCH_MM, 158.75)
        assert isinstance(edit, ParameterEdit)
        assert edit.constant_name == 'WIDTH' 

    def test_source_that_does_not_parse_is_refused(self):
        refusal = apply_resize('WIDTH = (6.0 * inch', SIX_INCH_MM, 158.75)
        assert isinstance(refusal, Refusal)
        assert 'parse' in str(refusal)

    def test_a_drag_through_zero_is_refused(self):
        refusal = apply_resize(PART, SIX_INCH_MM, -3.0, label='width')
        assert isinstance(refusal, Refusal)
        assert 'width' in str(refusal)

    def test_exactly_zero_is_refused_too(self):
        assert isinstance(apply_resize(PART, SIX_INCH_MM, 0.0), Refusal)

    def test_a_literal_inside_a_function_is_refused_with_the_lift(self):
        source = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')


@part.sketch(part.XY_plane)
def profile(sk):
    return sk.point(6.0 * inch, 0.0 * inch)
'''
        refusal = apply_resize(source, SIX_INCH_MM, 158.75, label='width')
        assert isinstance(refusal, Refusal)
        assert 'inside a function' in str(refusal)
        assert '6.0 * inch' in str(refusal)

    def test_a_unit_the_file_renamed_is_still_a_length(self):
        """``import kenforma.units as u`` then ``6.0 * u.inch``."""
        source = ('import kenforma.units as u\n\n'
                  'WIDTH = 6.0 * u.inch\n')
        edit = apply_resize(source, SIX_INCH_MM, 158.75)
        assert isinstance(edit, ParameterEdit)
        assert 'WIDTH = 6.25 * u.inch' in edit.text


# ── Promotion: the first drag on a call-site literal ──────────────────────────

class TestPromotion:

    SOURCE = '''\
from kenforma.units import inch
from kenforma.part import Part

THICK = 0.25 * inch

part = Part(name='plate')
Boss1 = part.extrude(profile, depth=6.0 * inch, name='Boss1')
'''

    def test_the_literal_moves_into_a_constant_named_for_its_keyword(self):
        edit = apply_resize(self.SOURCE, SIX_INCH_MM, 158.75, label='depth')
        assert isinstance(edit, ParameterEdit)
        assert edit.promoted
        assert edit.constant_name == 'DEPTH_POS' or \
            edit.constant_name.startswith('DEPTH')
        assert f'{edit.constant_name} = 6.25 * inch' in edit.text
        assert f'depth={edit.constant_name}' in edit.text

    def test_the_constant_goes_after_the_last_constant(self):
        edit = apply_resize(self.SOURCE, SIX_INCH_MM, 158.75, label='depth')
        lines = edit.text.splitlines()
        assert lines[edit.constant_line - 1].startswith(edit.constant_name)
        assert lines.index('THICK = 0.25 * inch') < edit.constant_line - 1

    def test_the_call_site_number_is_gone(self):
        edit = apply_resize(self.SOURCE, SIX_INCH_MM, 158.75, label='depth')
        assert '6.0 * inch' not in edit.text

    def test_a_name_the_file_already_uses_is_not_taken_twice(self):
        source = self.SOURCE.replace('THICK = 0.25 * inch',
                                     'DEPTH = 0.25 * inch')
        edit = apply_resize(source, SIX_INCH_MM, 158.75, label='depth')
        assert edit.constant_name != 'DEPTH'
        assert 'DEPTH = 0.25 * inch' in edit.text


# ── The number that gets written ──────────────────────────────────────────────

class TestFormatting:

    def test_a_round_number_keeps_one_decimal(self):
        assert format_magnitude(6.0) == '6.0'

    def test_trailing_zeros_go(self):
        assert format_magnitude(6.2500) == '6.25'

    def test_a_float_artefact_does_not_reach_the_file(self):
        assert format_magnitude(0.1 + 0.2) == '0.3'

    def test_the_drag_is_rounded_before_it_is_converted(self):
        """A hundredth of a millimetre, then into the literal's unit —
        so a mouse that landed on 158.7503 mm writes 6.25, not a number
        with the mouse's own noise in it."""
        edit = apply_resize(PART, SIX_INCH_MM, 158.7503)
        assert 'WIDTH  = 6.25 * inch' in edit.text


# ── Against the shipped part, not one written to suit ─────────────────────────

def test_the_shipped_bracket_traces():
    """``bracket.kenforma``'s hole diameter is one constant, and the
    bracket drawing dimensions it — so this is a real drag on a real
    file, end to end through the rule."""
    source = BRACKET.read_text(encoding='utf-8')
    hole_dia_mm = 0.375 * 25.4

    edit = apply_resize(source, hole_dia_mm, 12.7, label='4x hole')
    assert isinstance(edit, ParameterEdit)
    assert edit.constant_name == 'HOLE_DIA'
    assert 'HOLE_DIA  = 0.5 * inch' in edit.text
    assert not edit.promoted


def test_the_shipped_brackets_hole_span_is_refused():
    """The other dimension on that sheet — first hole to last — is a
    distance the file computes from the pattern, so there is no one
    number to write. Refused, with what to do instead."""
    refusal = apply_resize(BRACKET.read_text(encoding='utf-8'), 114.3, 120.0,
                           label='hole span')
    assert isinstance(refusal, Refusal)
    assert 'computed' in str(refusal)
