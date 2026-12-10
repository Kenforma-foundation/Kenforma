"""
The radial's six directions — cloud tier, no Qt.

U2 step 5. ``kenforma.ui.viewport_ring`` is the counterpart to
``context_menu``: same state, and one of them varies on purpose while
the other must not.

The defect these tests pin
--------------------------
``_viewport_ring_entries`` carried this sentence since the ring shipped:
*"a ring teaches directions, and directions that move with the situation
teach nothing."* Two of its six entries obeyed it. Measured on `main` at
`2de0599`, the ring was:

    no run, or an assembly with nothing picked   2 entries
    an assembly with an instance picked          4, ending Transparent, Open
    a part run                                   4, ending Drag dimension,
                                                    Drag depth

So the **third direction meant different things in different runs**. A
ring exists so a hand can learn a direction and stop reading; that one
taught a direction and then changed what it meant.

So the first test below is the one that matters: the same six keys, in
the same order, in every state. The rest check that nothing was lost to
achieve it — every command the ring could reach, it still reaches — and
that each dark direction says what to *do*.
"""

from __future__ import annotations

import pytest

from kenforma.ui.context_menu import MenuState
from kenforma.ui.viewport_ring import RING_ORDER, ring_entries


def keys(entries):
    return [e.key for e in entries]


def entry(entries, key):
    return next(e for e in entries if e.key == key)


#: Every situation the window can put the ring in.
STATES = {
    'nothing loaded': (MenuState(), False),
    'assembly, nothing picked': (MenuState(in_assembly=True), False),
    'assembly, instance picked': (MenuState(in_assembly=True), True),
    'part run, nothing draggable': (MenuState(has_part=True), False),
    'part run, feature selected': (
        MenuState(has_part=True, draggable_parameter='depth',
                  draggable_sketch_dimension=True), False),
    'mate mode on': (MenuState(in_assembly=True, mate_active=True), True),
}


class TestTheDirectionsNeverMove:
    """The whole point of the step."""

    @pytest.mark.parametrize('name', sorted(STATES))
    def test_the_same_six_in_the_same_order(self, name):
        state, has_instance = STATES[name]
        assert keys(ring_entries(state, has_instance=has_instance)) == \
            list(RING_ORDER)

    @pytest.mark.parametrize('name', sorted(STATES))
    def test_the_count_never_changes(self, name):
        """It was 2 or 4 before, depending. A ring's segments are laid
        out by count, so a changing count moves every direction at
        once."""
        state, has_instance = STATES[name]
        assert len(ring_entries(state, has_instance=has_instance)) == 6

    def test_a_direction_means_one_thing(self, ):
        """Position 3 was Transparent in an assembly and Drag dimension
        in a part run — the specific defect."""
        third = {name: keys(ring_entries(state, has_instance=has))[2]
                 for name, (state, has) in STATES.items()}
        assert len(set(third.values())) == 1, third

    def test_it_fits_a_ring(self):
        from kenforma.ui.radial_menu_model import fits_a_ring
        assert fits_a_ring(len(RING_ORDER))


class TestNothingWasLost:
    """Fixing the order by dropping commands would be a worse ring."""

    def test_mate_mode_is_live_in_an_assembly(self):
        got = ring_entries(MenuState(in_assembly=True))
        assert entry(got, 'mate_mode').enabled

    def test_the_instance_commands_are_live_with_a_part_picked(self):
        got = ring_entries(MenuState(in_assembly=True), has_instance=True)
        assert entry(got, 'toggle_transparency').enabled
        assert entry(got, 'open').enabled

    def test_the_drag_gestures_are_live_in_a_part_run(self):
        got = ring_entries(MenuState(has_part=True,
                                     draggable_parameter='depth',
                                     draggable_sketch_dimension=True))
        assert entry(got, 'drag_feature').enabled
        assert entry(got, 'drag_sketch_dimension').enabled

    def test_named_faces_is_always_live(self):
        """It toggles a dock. Nothing about a run can stop it."""
        for state, has_instance in STATES.values():
            got = ring_entries(state, has_instance=has_instance)
            assert entry(got, 'named_faces').enabled

    def test_the_feature_entry_names_the_parameter_when_it_has_one(self):
        got = ring_entries(MenuState(has_part=True,
                                     draggable_parameter='height'))
        assert entry(got, 'drag_feature').label == 'Drag height'


class TestEveryDarkDirectionSaysWhatToDo:

    def test_mate_mode_without_an_assembly(self):
        got = ring_entries(MenuState())
        assert 'F5' in entry(got, 'mate_mode').tooltip

    def test_the_instance_commands_without_a_pick(self):
        got = ring_entries(MenuState(in_assembly=True), has_instance=False)
        assert entry(got, 'open').tooltip == 'Click a part first'
        assert entry(got, 'toggle_transparency').tooltip == 'Click a part first'

    def test_the_drag_gestures_in_an_assembly_name_the_run(self):
        """Not "no draggable dimension" — an assembly run has no sketch
        tab at all, so the answer is a different run rather than a
        different selection, and telling someone looking at an assembly
        to open a sketch tab sends them hunting for one."""
        got = ring_entries(MenuState(in_assembly=True))
        assert 'assembly' in entry(got, 'drag_sketch_dimension').tooltip
        assert 'assembly' in entry(got, 'drag_feature').tooltip

    def test_and_in_a_part_run_name_the_selection(self):
        got = ring_entries(MenuState(has_part=True))
        assert 'sketch tab' in entry(got, 'drag_sketch_dimension').tooltip
        assert 'feature' in entry(got, 'drag_feature').tooltip

    @pytest.mark.parametrize('name', sorted(STATES))
    def test_no_live_direction_carries_a_reason(self, name):
        """A tooltip on a usable entry is a reason not to use it."""
        state, has_instance = STATES[name]
        for item in ring_entries(state, has_instance=has_instance):
            if item.enabled and item.key != 'mate_mode':
                assert item.tooltip == ''

    @pytest.mark.parametrize('name', sorted(STATES))
    def test_every_dark_direction_carries_one(self, name):
        state, has_instance = STATES[name]
        for item in ring_entries(state, has_instance=has_instance):
            if not item.enabled:
                assert item.tooltip, f'{item.key} is dark and silent'


class TestCheckedState:

    def test_mate_mode_shows_when_it_is_on(self):
        got = ring_entries(MenuState(in_assembly=True, mate_active=True))
        assert entry(got, 'mate_mode').checked

    def test_the_gizmo_shows_when_it_is_on(self):
        got = ring_entries(MenuState(has_part=True,
                                     draggable_parameter='depth',
                                     gizmo_on=True))
        assert entry(got, 'drag_feature').checked

    def test_the_dock_shows_when_it_is_open(self):
        assert entry(ring_entries(MenuState(named_faces_open=True)),
                     'named_faces').checked
