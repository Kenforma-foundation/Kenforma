"""
tests/test_ui_feature_reorder.py
================================
Move one existing feature one slot earlier or later in the
``.kenforma``. Cloud tier.

No Qt. The window wiring is ``test_ui_feature_reorder_wiring.py``;
the tree menu is ``test_ui_feature_tree.py``. What is here is the
finding, the statement swap, and the refusals — not a redo of #719
rollback-bar step or #726 timeline scrub.
"""

from __future__ import annotations

import ast

from kenforma.ui.feature_reorder import (
    FEATURE_ATTRS,
    apply_reorder,
    can_reorder,
    feature_order,
)
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit


INDEPENDENT = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
part.fillet('Boss1.top', radius=1.0 * mm, name='Round1')
part.chamfer('Boss1.side_0', distance=1.0 * mm, name='Break1')
'''

SKETCH_THEN_BOSS = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane, name='profile')
def profile(sk):
    sk.polyline([(0 * mm, 0 * mm), (20 * mm, 0 * mm),
                 (20 * mm, 10 * mm), (0 * mm, 10 * mm)])
    return sk

part.extrude(profile, depth=8.0 * mm, name='Boss1')
'''

VARIABLE_BOUND = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
Boss1 = part.extrude(profile, depth=8.0 * mm)
Cut1 = part.cut_extrude(hole, depth=8.0 * mm)
'''

PATTERN_SEED = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
Cut1 = part.cut_extrude(hole, depth=8.0 * mm, name='Cut1')
HolePattern = part.pattern_linear(
    Cut1, direction='+X', spacing=10.0 * mm, count=4, name='HolePattern')
'''

MID_NAME = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
part.fillet('Boss1.top', radius=1.0 * mm, name='Round1')
EDGE = 2.0 * mm
part.chamfer('Boss1.side_0', distance=EDGE, name='Break1')
'''

FACE_SELECTOR = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
part.extrude(profile, depth=8.0 * mm, name='Boss1')
part.fillet('Boss1.top', radius=1.0 * mm, name='Round1')
'''

DUPLICATE = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
part.fillet('Boss1.top', radius=1.0 * mm, name='Round1')
part.chamfer('Boss1.side_0', distance=1.0 * mm, name='Round1')
'''


# ── Order ─────────────────────────────────────────────────────────────────────

class TestFeatureOrder:

    def test_two_named_calls_are_in_source_order(self):
        assert feature_order(INDEPENDENT) == ('Round1', 'Break1')

    def test_a_sketch_decorator_is_a_feature(self):
        assert feature_order(SKETCH_THEN_BOSS) == ('profile', 'Boss1')

    def test_a_variable_binding_names_the_call(self):
        assert feature_order(VARIABLE_BOUND) == ('Boss1', 'Cut1')

    def test_offset_plane_is_not_a_feature(self):
        src = '''\
from kenforma.part import Part
part = Part(name='plate')
bolt_plane = part.offset_plane(part.XY_plane, offset=1.0)
part.extrude(profile, depth=1.0, name='Boss1')
'''
        assert feature_order(src) == ('Boss1',)

    def test_unparseable_source_is_a_refusal(self):
        result = feature_order('part = Part(\n')
        assert isinstance(result, Refusal)
        assert 'line' in str(result).lower() or 'parse' in str(result).lower() \
            or result.message


# ── Independent swap ──────────────────────────────────────────────────────────

class TestIndependentSwap:

    def test_move_down_swaps_with_the_next_feature(self):
        edit = apply_reorder(INDEPENDENT, 'Round1', 1)
        assert isinstance(edit, SourceEdit)
        assert feature_order(edit.text) == ('Break1', 'Round1')
        assert "name='Round1'" in edit.text
        assert "name='Break1'" in edit.text
        assert edit.summary == 'Moved Round1 later (after Break1)'

    def test_move_up_swaps_with_the_previous_feature(self):
        edit = apply_reorder(INDEPENDENT, 'Break1', -1)
        assert isinstance(edit, SourceEdit)
        assert feature_order(edit.text) == ('Break1', 'Round1')
        assert edit.summary == 'Moved Break1 earlier (before Round1)'

    def test_the_two_directions_are_the_same_swap(self):
        down = apply_reorder(INDEPENDENT, 'Round1', 1)
        up = apply_reorder(INDEPENDENT, 'Break1', -1)
        assert down.text == up.text

    def test_a_second_move_puts_them_back(self):
        once = apply_reorder(INDEPENDENT, 'Round1', 1)
        back = apply_reorder(once.text, 'Round1', -1)
        assert feature_order(back.text) == ('Round1', 'Break1')
        assert ast.parse(back.text)

    def test_call_line_lands_on_the_moved_block(self):
        edit = apply_reorder(INDEPENDENT, 'Break1', -1)
        lines = edit.text.splitlines()
        assert "name='Break1'" in lines[edit.call_line - 1]

    def test_can_reorder_matches_apply(self):
        assert can_reorder(INDEPENDENT, 'Round1', 1) is True
        assert can_reorder(INDEPENDENT, 'Round1', -1) is False
        assert can_reorder(INDEPENDENT, 'Break1', 1) is False
        assert can_reorder(INDEPENDENT, 'Break1', -1) is True


# ── Ends of the tree ──────────────────────────────────────────────────────────

class TestTheEnds:

    def test_the_first_feature_cannot_move_up(self):
        result = apply_reorder(INDEPENDENT, 'Round1', -1)
        assert isinstance(result, Refusal)
        assert 'first' in str(result)

    def test_the_last_feature_cannot_move_down(self):
        result = apply_reorder(INDEPENDENT, 'Break1', 1)
        assert isinstance(result, Refusal)
        assert 'last' in str(result)

    def test_a_lone_feature_cannot_move_either_way(self):
        src = '''\
from kenforma.part import Part
part = Part(name='plate')
part.extrude(profile, depth=1.0, name='Boss1')
'''
        assert isinstance(apply_reorder(src, 'Boss1', -1), Refusal)
        assert isinstance(apply_reorder(src, 'Boss1', 1), Refusal)


# ── Dependency refusals ───────────────────────────────────────────────────────

class TestDependency:

    def test_an_extrude_cannot_climb_above_its_sketch(self):
        result = apply_reorder(SKETCH_THEN_BOSS, 'Boss1', -1)
        assert isinstance(result, Refusal)
        assert 'profile' in str(result)
        assert feature_order(SKETCH_THEN_BOSS) == ('profile', 'Boss1')

    def test_a_sketch_cannot_drop_below_its_extrude(self):
        result = apply_reorder(SKETCH_THEN_BOSS, 'profile', 1)
        assert isinstance(result, Refusal)
        assert 'profile' in str(result)

    def test_a_pattern_cannot_climb_above_its_seed(self):
        result = apply_reorder(PATTERN_SEED, 'HolePattern', -1)
        assert isinstance(result, Refusal)
        assert 'Cut1' in str(result)

    def test_a_fillet_cannot_climb_above_the_face_it_names(self):
        result = apply_reorder(FACE_SELECTOR, 'Round1', -1)
        assert isinstance(result, Refusal)
        assert 'Boss1' in str(result)

    def test_a_name_defined_between_the_two_blocks_the_climb(self):
        result = apply_reorder(MID_NAME, 'Break1', -1)
        assert isinstance(result, Refusal)
        assert 'EDGE' in str(result)
        assert feature_order(MID_NAME) == ('Round1', 'Break1')

    def test_a_gap_that_is_not_used_still_swaps(self):
        src = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
part.fillet('Boss1.top', radius=1.0 * mm, name='Round1')
NOTE = 1.0 * mm
part.chamfer('Boss1.side_0', distance=1.0 * mm, name='Break1')
'''
        edit = apply_reorder(src, 'Break1', -1)
        assert isinstance(edit, SourceEdit)
        assert feature_order(edit.text) == ('Break1', 'Round1')
        assert 'NOTE = 1.0 * mm' in edit.text
        # NOTE stays between the two calls.
        text = edit.text
        assert text.index("name='Break1'") < text.index('NOTE =')
        assert text.index('NOTE =') < text.index("name='Round1'")


# ── Finding / refusals ────────────────────────────────────────────────────────

class TestFinding:

    def test_an_unknown_name_is_refused(self):
        result = apply_reorder(INDEPENDENT, 'NoSuch', 1)
        assert isinstance(result, Refusal)
        assert 'NoSuch' in str(result)

    def test_a_duplicate_name_is_refused(self):
        result = apply_reorder(DUPLICATE, 'Round1', 1)
        assert isinstance(result, Refusal)
        assert 'more than once' in str(result)

    def test_a_loop_made_feature_is_refused(self):
        src = '''\
from kenforma.part import Part
part = Part(name='plate')
for i in range(3):
    part.fillet('Boss1.top', radius=1.0, name='Round1')
'''
        result = apply_reorder(src, 'Round1', 1)
        assert isinstance(result, Refusal)
        assert 'module scope' in result.fix or 'loop' in result.fix

    def test_a_delta_that_is_not_a_step_is_refused(self):
        result = apply_reorder(INDEPENDENT, 'Round1', 2)
        assert isinstance(result, Refusal)
        assert 'one feature' in str(result)

    def test_unparseable_source_is_refused(self):
        result = apply_reorder('part = Part(\n', 'Boss1', 1)
        assert isinstance(result, Refusal)


# ── Attr set ──────────────────────────────────────────────────────────────────

class TestFeatureAttrs:

    def test_the_kinds_the_tree_already_lists_are_covered(self):
        for kind in (
                'extrude', 'cut_extrude', 'revolve', 'cut_revolve',
                'fillet', 'chamfer', 'hole', 'loft', 'sweep', 'shell',
                'draft', 'thicken', 'offset_face', 'delete_face',
                'pattern_linear', 'pattern_circular', 'mirror'):
            assert kind in FEATURE_ATTRS

    def test_offset_plane_is_not_in_the_set(self):
        assert 'offset_plane' not in FEATURE_ATTRS

    def test_named_face_is_not_in_the_set(self):
        assert 'named_face' not in FEATURE_ATTRS
