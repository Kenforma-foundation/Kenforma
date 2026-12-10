"""
U1 item 5 — a feature gizmo. Cloud tier.

No Qt. ``kenforma/ui/feature_drag.py`` finds a feature's length literal
by **name** where ``dimension_drag`` finds one by **value**, and hands
the same :func:`~kenforma.ui.dimension_drag.rewrite_length` the result —
so what is tested here is the finding and the refusals around it, and
the writing is tested once, in ``tests/test_ui_dimension_drag.py``.

The name is the stronger of the two routes, and the tests that say so
are ``test_a_second_constant_of_the_same_value_is_not_a_candidate`` and
its neighbour: item 3 has to refuse that file and item 5 does not.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.ui.dimension_drag import ParameterEdit
from kenforma.ui.feature_drag import (
    LENGTH_PARAMETER, apply_drag, draggable_parameter, feature_length_mm,
)
from kenforma.ui.picking import Refusal

BRACKET = Path(__file__).parent.parent / 'examples' / 'bracket.kenforma'

PART = '''\
from kenforma.units import inch
from kenforma.part import Part

THICK = 0.25 * inch

part = Part(name='plate')
Boss1 = part.extrude(profile, depth=THICK, name='Boss1')
'''


class FakeFeature:
    def __init__(self, kind, name='Boss1', **params):
        self.kind = kind
        self.name = name
        self.params = params


class FakeQuantity:
    """Enough of a pint Quantity for feature_length_mm."""

    def __init__(self, mm):
        self._mm = mm

    def to(self, unit):
        assert unit == 'mm'
        return type('M', (), {'magnitude': self._mm})()


# ── Which features can be dragged ─────────────────────────────────────────────

class TestWhichFeatures:

    @pytest.mark.parametrize('kind,parameter', sorted(LENGTH_PARAMETER.items()))
    def test_each_listed_kind_names_its_length(self, kind, parameter):
        assert draggable_parameter(FakeFeature(kind)) == parameter

    @pytest.mark.parametrize('kind', ['sketch', 'revolve', 'sweep', 'mirror',
                                      'union', 'difference', 'intersection',
                                      'pattern_circular', 'smooth_union'])
    def test_a_kind_with_no_single_length_is_not_draggable(self, kind):
        """An angle, a path, a plane or two solids. The list is the
        reminder to think about a new kind rather than inherit it."""
        assert draggable_parameter(FakeFeature(kind)) is None

    def test_something_that_is_not_a_feature_is_not_draggable(self):
        assert draggable_parameter(object()) is None


# ── What it currently measures ────────────────────────────────────────────────

class TestCurrentLength:

    def test_the_built_value_is_read_off_the_feature(self):
        """The source says THICK and the run says 6.35 mm, and it is the
        run the user is looking at."""
        f = FakeFeature('extrude', depth=FakeQuantity(6.35))
        assert feature_length_mm(f) == pytest.approx(6.35)

    def test_a_bare_float_is_not_a_length(self):
        """Strict units: a number with no unit on it could be anything,
        and guessing millimetres is how a part grows by 25.4x."""
        assert feature_length_mm(FakeFeature('extrude', depth=6.35)) is None

    def test_a_feature_with_no_such_parameter_is_None(self):
        assert feature_length_mm(FakeFeature('extrude')) is None

    def test_a_kind_with_no_length_is_None(self):
        assert feature_length_mm(FakeFeature('revolve', angle=90)) is None


# ── Finding the literal by name ───────────────────────────────────────────────

class TestTracing:

    def test_the_named_constant_is_rewritten(self):
        edit = apply_drag(PART, 'Boss1', 12.7)
        assert isinstance(edit, ParameterEdit)
        assert 'THICK = 0.5 * inch' in edit.text
        assert edit.constant_name == 'THICK'
        assert not edit.promoted

    def test_a_second_constant_of_the_same_value_is_not_a_candidate(self):
        """This is the file item 3 has to refuse and item 5 does not: the
        feature names its parameter, so a second constant that happens to
        be equal is simply not the one."""
        source = PART.replace('THICK = 0.25 * inch',
                              'THICK = 0.25 * inch\nGAP   = 0.25 * inch')
        edit = apply_drag(source, 'Boss1', 12.7)
        assert isinstance(edit, ParameterEdit)
        assert edit.constant_name == 'THICK'
        assert 'GAP   = 0.25 * inch' in edit.text

    def test_a_call_site_literal_is_promoted(self):
        source = PART.replace('depth=THICK', 'depth=0.25 * inch')
        edit = apply_drag(source, 'Boss1', 12.7)
        assert isinstance(edit, ParameterEdit)
        assert edit.promoted
        assert f'{edit.constant_name} = 0.5 * inch' in edit.text
        assert f'depth={edit.constant_name}' in edit.text

    def test_a_feature_named_only_by_its_variable_is_found(self):
        """``Boss1 = part.extrude(...)`` with no name= is how several
        shipped examples read, and the kernel takes the same fallback."""
        source = PART.replace(", name='Boss1'", '')
        edit = apply_drag(source, 'Boss1', 12.7)
        assert isinstance(edit, ParameterEdit)
        assert 'THICK = 0.5 * inch' in edit.text

    def test_a_computed_parameter_is_refused_with_the_expression(self):
        source = PART.replace('depth=THICK', 'depth=THICK / 2')
        refusal = apply_drag(source, 'Boss1', 12.7)
        assert isinstance(refusal, Refusal)
        assert 'THICK / 2' in str(refusal)

    def test_a_constant_that_is_itself_computed_is_refused(self):
        source = PART.replace('THICK = 0.25 * inch',
                              'BASE  = 0.5 * inch\nTHICK = BASE / 2')
        refusal = apply_drag(source, 'Boss1', 12.7)
        assert isinstance(refusal, Refusal)
        assert 'THICK' in str(refusal)

    def test_a_constant_assigned_twice_is_refused_by_line(self):
        source = PART.replace('THICK = 0.25 * inch',
                              'THICK = 0.25 * inch\nTHICK = 0.30 * inch')
        refusal = apply_drag(source, 'Boss1', 12.7)
        assert isinstance(refusal, Refusal)
        assert 'more than one line' in str(refusal)

    def test_a_constant_the_file_does_not_assign_is_refused(self):
        source = PART.replace('THICK = 0.25 * inch\n', '')
        refusal = apply_drag(source, 'Boss1', 12.7)
        assert isinstance(refusal, Refusal)
        assert 'not assigned' in str(refusal)

    def test_a_call_with_no_such_keyword_is_refused_with_the_keyword(self):
        source = PART.replace('depth=THICK, ', '')
        refusal = apply_drag(source, 'Boss1', 12.7)
        assert isinstance(refusal, Refusal)
        assert 'depth' in str(refusal)

    def test_a_feature_no_call_makes_is_refused(self):
        refusal = apply_drag(PART, 'Cut7', 12.7)
        assert isinstance(refusal, Refusal)
        assert 'Cut7' in str(refusal)

    def test_a_feature_made_twice_is_refused(self):
        source = PART + "Boss1 = part.extrude(other, depth=THICK, " \
                        "name='Boss1')\n"
        refusal = apply_drag(source, 'Boss1', 12.7)
        assert isinstance(refusal, Refusal)
        assert 'more than once' in str(refusal)

    def test_a_feature_made_inside_a_loop_is_refused(self):
        source = PART.replace(
            "Boss1 = part.extrude(profile, depth=THICK, name='Boss1')",
            "for i in range(2):\n"
            "    part.extrude(profile, depth=THICK, name='Boss1')")
        refusal = apply_drag(source, 'Boss1', 12.7)
        assert isinstance(refusal, Refusal)
        assert 'module scope' in str(refusal)

    def test_source_that_does_not_parse_is_refused(self):
        refusal = apply_drag('THICK = (0.25 * inch', 'Boss1', 12.7)
        assert isinstance(refusal, Refusal)
        assert 'parse' in str(refusal)

    def test_a_drag_through_zero_is_refused(self):
        refusal = apply_drag(PART, 'Boss1', -1.0, label='Boss1')
        assert isinstance(refusal, Refusal)
        assert 'Boss1' in str(refusal)


# ── Against the shipped bracket ───────────────────────────────────────────────

def test_the_shipped_brackets_extrude_traces_to_THICK():
    edit = apply_drag(BRACKET.read_text(encoding='utf-8'), 'Boss1', 12.7, label='Boss1')
    assert isinstance(edit, ParameterEdit)
    assert edit.constant_name == 'THICK'
    assert 'THICK     = 0.5 * inch' in edit.text


def test_the_shipped_brackets_hole_pattern_is_refused_for_being_derived():
    """``HOLE_SPACING = (WIDTH - 2.0 * HOLE_EDGE) / (N_HOLES - 1)`` — a
    real derived parameter in a shipped file, and exactly the case that
    must not be silently overwritten with one number. The refusal names
    the constant and says to give this feature its own."""
    refusal = apply_drag(BRACKET.read_text(encoding='utf-8'), 'HolePattern', 50.0,
                         label='HolePattern')
    assert isinstance(refusal, Refusal)
    assert 'HOLE_SPACING' in str(refusal)
    assert 'N_HOLES' in str(refusal)          # the expression, quoted back
