"""
Mate triad first slice — a distance-mate gizmo. Cloud tier.

No Qt. ``kenforma/ui/mate_drag.py`` finds a mate's distance literal
by **name** where ``dimension_drag`` finds one by **value**, and hands
the same :func:`~kenforma.ui.dimension_drag.rewrite_length` the result.
What is tested here is the finding, the signed-gap rule, and the
current-document refusals. The writing is tested once, in
``tests/test_ui_dimension_drag.py``.

This is not a 3-axis triad and not a FreeCAD timeline. One handle,
one ``mate_distance``, one named constant in the file the editor holds.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from kenforma.ui.dimension_drag import ParameterEdit
from kenforma.ui.mate_drag import (
    DISTANCE_PARAMETER, apply_drag, default_draggable_mate, distance_mates,
    draggable_parameter, mate_distance_mm,
)
from kenforma.ui.picking import Refusal

EXAMPLES = Path(__file__).parent.parent / 'examples'
ROCKER = EXAMPLES / 'rocker_arm.kenforma'

ASSEMBLY = '''\
from kenforma.units import inch
from kenforma.assembly import Assembly

GAP = 0.25 * inch

assembly = Assembly(name='stack')
plate = assembly.insert('plate.kenforma', name='plate')
block = assembly.insert('block.kenforma', name='block')
assembly.mate_distance(
    plate.face('+Z'),
    block.face('-Z'),
    distance=GAP,
    name='stack_gap',
)
'''


class FakeMate:
    def __init__(self, kind='OFFSET', name='stack_gap', offset_si=0.00635):
        self.kind = SimpleNamespace(name=kind)
        self.name = name
        self.offset_si = offset_si


class FakeAssembly:
    def __init__(self, mates):
        self.mates = list(mates)


# ── Which mates can be dragged ────────────────────────────────────────────────

class TestWhichMates:

    def test_an_offset_mate_is_draggable(self):
        assert draggable_parameter(FakeMate('OFFSET')) == 'distance'

    def test_the_distance_alias_is_draggable(self):
        assert draggable_parameter(FakeMate('DISTANCE')) == 'distance'

    @pytest.mark.parametrize('kind', [
        'COINCIDENT', 'ALIGNED', 'CONCENTRIC', 'FIXED',
        'ANGLE', 'PARALLEL', 'PERPENDICULAR', 'TANGENT',
    ])
    def test_a_kind_with_no_single_length_is_not_draggable(self, kind):
        """An angle, an axis pair, or a flush. The list is the reminder
        to think about a new kind rather than inherit a triad axis."""
        assert draggable_parameter(FakeMate(kind)) is None

    def test_something_that_is_not_a_mate_is_not_draggable(self):
        assert draggable_parameter(object()) is None

    def test_only_distance_calls_are_in_the_rewrite_table(self):
        assert set(DISTANCE_PARAMETER) == {'mate_distance', 'mate_offset'}


# ── What it currently measures ────────────────────────────────────────────────

class TestCurrentGap:

    def test_the_built_value_is_read_off_the_constraint(self):
        """The source says GAP and the run says 6.35 mm, and it is the
        run the user is looking at."""
        assert mate_distance_mm(FakeMate(offset_si=0.00635)) == pytest.approx(6.35)

    def test_a_negative_gap_keeps_its_sign(self):
        """rocker_arm's lever arm is signed along the datum normal."""
        assert mate_distance_mm(FakeMate(offset_si=-0.1143)) == pytest.approx(-114.3)

    def test_zero_is_a_flush_gap_not_a_missing_one(self):
        assert mate_distance_mm(FakeMate(offset_si=0.0)) == pytest.approx(0.0)

    def test_a_kind_with_no_length_is_None(self):
        assert mate_distance_mm(FakeMate('COINCIDENT', offset_si=0.01)) is None

    def test_a_missing_offset_is_None_not_zero(self):
        mate = FakeMate()
        del mate.offset_si
        assert mate_distance_mm(mate) is None


# ── Default target ────────────────────────────────────────────────────────────

class TestDefaultTarget:

    def test_a_selected_distance_mate_wins(self):
        assembly = FakeAssembly([
            FakeMate(name='a'), FakeMate(name='b'),
        ])
        assert default_draggable_mate(assembly, 'b') == 'b'

    def test_a_selected_non_distance_mate_is_ignored(self):
        assembly = FakeAssembly([
            FakeMate('COINCIDENT', name='flush'),
            FakeMate(name='gap'),
        ])
        assert default_draggable_mate(assembly, 'flush') == 'gap'

    def test_the_only_distance_mate_is_the_target(self):
        assembly = FakeAssembly([
            FakeMate('COINCIDENT', name='flush'),
            FakeMate(name='gap'),
        ])
        assert default_draggable_mate(assembly) == 'gap'

    def test_two_distance_mates_without_a_selection_are_not_guessed(self):
        assembly = FakeAssembly([
            FakeMate(name='a'), FakeMate(name='b'),
        ])
        assert default_draggable_mate(assembly) == ''

    def test_no_assembly_is_empty(self):
        assert default_draggable_mate(None) == ''
        assert distance_mates(None) == []


# ── Finding the literal by name ───────────────────────────────────────────────

class TestTracing:

    def test_the_named_constant_is_rewritten(self):
        edit = apply_drag(ASSEMBLY, 'stack_gap', 12.7)
        assert isinstance(edit, ParameterEdit)
        assert 'GAP = 0.5 * inch' in edit.text
        assert edit.constant_name == 'GAP'
        assert not edit.promoted

    def test_a_second_constant_of_the_same_value_is_not_a_candidate(self):
        """The mate names its parameter, so a second constant that
        happens to be equal is simply not the one."""
        source = ASSEMBLY.replace('GAP = 0.25 * inch',
                                  'GAP = 0.25 * inch\nTHICK = 0.25 * inch')
        edit = apply_drag(source, 'stack_gap', 12.7)
        assert isinstance(edit, ParameterEdit)
        assert edit.constant_name == 'GAP'
        assert 'THICK = 0.25 * inch' in edit.text

    def test_a_call_site_literal_is_promoted(self):
        source = ASSEMBLY.replace('distance=GAP', 'distance=0.25 * inch')
        edit = apply_drag(source, 'stack_gap', 12.7)
        assert isinstance(edit, ParameterEdit)
        assert edit.promoted
        assert f'{edit.constant_name} = 0.5 * inch' in edit.text
        assert f'distance={edit.constant_name}' in edit.text

    def test_a_negative_literal_is_rewritten_with_its_sign(self):
        source = ASSEMBLY.replace('distance=GAP', 'distance=-0.25 * inch')
        edit = apply_drag(source, 'stack_gap', -12.7)
        assert isinstance(edit, ParameterEdit)
        assert '-0.5 * inch' in edit.text

    def test_dragging_through_zero_is_allowed(self):
        """A flush mate is a legal distance. Feature depth is not."""
        edit = apply_drag(ASSEMBLY, 'stack_gap', 0.0)
        assert isinstance(edit, ParameterEdit)
        assert 'GAP = 0.0 * inch' in edit.text

    def test_a_computed_parameter_is_refused_with_the_expression(self):
        source = ASSEMBLY.replace('distance=GAP', 'distance=GAP / 2')
        refusal = apply_drag(source, 'stack_gap', 12.7)
        assert isinstance(refusal, Refusal)
        assert 'GAP / 2' in str(refusal)

    def test_a_constant_that_is_itself_computed_is_refused(self):
        source = ASSEMBLY.replace('GAP = 0.25 * inch',
                                  'BASE = 0.5 * inch\nGAP = BASE / 2')
        refusal = apply_drag(source, 'stack_gap', 12.7)
        assert isinstance(refusal, Refusal)
        assert 'GAP' in str(refusal)

    def test_a_constant_assigned_twice_is_refused_by_line(self):
        source = ASSEMBLY.replace('GAP = 0.25 * inch',
                                  'GAP = 0.25 * inch\nGAP = 0.30 * inch')
        refusal = apply_drag(source, 'stack_gap', 12.7)
        assert isinstance(refusal, Refusal)
        assert 'more than one line' in str(refusal)

    def test_a_constant_the_file_does_not_assign_is_refused(self):
        """Current-document write-back: a name owned elsewhere is not
        rewritten, and no second file is opened."""
        source = ASSEMBLY.replace('GAP = 0.25 * inch\n', '')
        refusal = apply_drag(source, 'stack_gap', 12.7)
        assert isinstance(refusal, Refusal)
        assert 'not assigned' in str(refusal)
        assert 'this file does not own' in str(refusal)

    def test_a_call_with_no_such_keyword_is_refused_with_the_keyword(self):
        source = ASSEMBLY.replace('    distance=GAP,\n', '')
        refusal = apply_drag(source, 'stack_gap', 12.7)
        assert isinstance(refusal, Refusal)
        assert 'distance' in str(refusal)

    def test_a_mate_no_call_makes_is_refused(self):
        refusal = apply_drag(ASSEMBLY, 'missing_gap', 12.7)
        assert isinstance(refusal, Refusal)
        assert 'missing_gap' in str(refusal)

    def test_a_mate_made_twice_is_refused(self):
        source = ASSEMBLY + (
            "assembly.mate_distance(\n"
            "    plate.face('+Z'), block.face('-Z'),\n"
            "    distance=GAP, name='stack_gap',\n"
            ")\n")
        refusal = apply_drag(source, 'stack_gap', 12.7)
        assert isinstance(refusal, Refusal)
        assert 'more than once' in str(refusal)

    def test_a_mate_made_inside_a_loop_is_refused(self):
        source = ASSEMBLY.replace(
            "assembly.mate_distance(\n"
            "    plate.face('+Z'),\n"
            "    block.face('-Z'),\n"
            "    distance=GAP,\n"
            "    name='stack_gap',\n"
            ")",
            "for i in range(2):\n"
            "    assembly.mate_distance(\n"
            "        plate.face('+Z'), block.face('-Z'),\n"
            "        distance=GAP, name='stack_gap')")
        refusal = apply_drag(source, 'stack_gap', 12.7)
        assert isinstance(refusal, Refusal)
        assert 'module scope' in str(refusal)

    def test_source_that_does_not_parse_is_refused(self):
        refusal = apply_drag('GAP = (0.25 * inch', 'stack_gap', 12.7)
        assert isinstance(refusal, Refusal)
        assert 'parse' in str(refusal)

    def test_an_empty_name_is_refused_rather_than_guessed(self):
        refusal = apply_drag(ASSEMBLY, '', 12.7)
        assert isinstance(refusal, Refusal)
        assert 'selected' in str(refusal)

    def test_the_deprecated_offset_spelling_still_drags(self):
        source = ASSEMBLY.replace('mate_distance', 'mate_offset').replace(
            'distance=GAP', 'offset=GAP')
        edit = apply_drag(source, 'stack_gap', 12.7)
        assert isinstance(edit, ParameterEdit)
        assert 'GAP = 0.5 * inch' in edit.text


# ── Against the shipped rocker ────────────────────────────────────────────────

def test_the_shipped_rockers_lever_arm_promotes_the_literal():
    """``distance=-4.5 * inch`` at the call site — the first drag
    lifts it into a named constant, same as a feature's first drag."""
    edit = apply_drag(ROCKER.read_text(encoding='utf-8'), 'rod_lever_arm', -127.0,
                      label='rod_lever_arm')
    assert isinstance(edit, ParameterEdit)
    assert edit.promoted
    assert '-5.0 * inch' in edit.text
    assert f'distance={edit.constant_name}' in edit.text
    assert "name='rod_lever_arm'" in edit.text
