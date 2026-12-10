"""
The radial menu's geometry — cloud tier, no display.

A pie menu is correct or not entirely on angles: which direction falls
in which slice, what the dead zone swallows, and the wrap from 359° back
to 0°, which is the one a naive ``start <= a < end`` gets wrong on
exactly one segment out of every ring. None of that needs a screen, so
none of it is tested on one.
"""

import math

import pytest

from kenforma.ui.radial_menu_model import (
    DEAD_ZONE_PX,
    MAX_ITEMS,
    MIN_ITEMS,
    RadialItem,
    Segment,
    angle_of,
    chosen,
    fits_a_ring,
    hit_test,
    item_from,
    items_from,
    label_anchor,
    layout,
    polar,
)


def items(n, **kw):
    return [RadialItem(f'k{i}', f'Item {i}', **kw) for i in range(n)]


# ── The angle convention ──────────────────────────────────────────────────────

@pytest.mark.parametrize('dx,dy,deg', [
    (0, -1, 0),      # up
    (1, 0, 90),      # right
    (0, 1, 180),     # down
    (-1, 0, 270),    # left
    (1, -1, 45),     # up-right
    (-1, -1, 315),   # up-left
])
def test_screen_directions_read_clockwise_from_up(dx, dy, deg):
    """Screen y grows downward, and that sign is dealt with here once."""
    assert angle_of(dx, dy) == pytest.approx(deg)


def test_the_angle_is_always_in_range():
    for degrees in range(-720, 720, 7):
        rad = math.radians(degrees)
        got = angle_of(math.sin(rad), -math.cos(rad))
        assert 0.0 <= got < 360.0


def test_polar_is_the_inverse_of_angle_of():
    for deg in (0, 30, 90, 179, 180, 270, 359):
        dx, dy = polar(deg, 100.0)
        assert angle_of(dx, dy) == pytest.approx(deg, abs=1e-9)


# ── The ring ──────────────────────────────────────────────────────────────────

def test_the_first_item_is_centred_on_up():
    """The hand goes up first, so item 0 is up — for every count."""
    for n in range(MIN_ITEMS, MAX_ITEMS + 1):
        ring = layout(items(n))
        assert ring[0].mid_deg == pytest.approx(0.0)


@pytest.mark.parametrize('n', range(MIN_ITEMS, MAX_ITEMS + 1))
def test_the_segments_tile_the_circle_exactly(n):
    ring = layout(items(n))
    assert len(ring) == n
    assert sum(s.span_deg for s in ring) == pytest.approx(360.0)
    assert all(s.span_deg == pytest.approx(360.0 / n) for s in ring)


@pytest.mark.parametrize('n', range(MIN_ITEMS, MAX_ITEMS + 1))
def test_every_direction_lands_in_exactly_one_segment(n):
    """The property that matters: no gaps, no double claims, including
    across the wrap."""
    ring = layout(items(n))
    for degrees in range(0, 3600):
        angle = degrees / 10.0
        claiming = [s.index for s in ring if s.contains_angle(angle)]
        assert len(claiming) == 1, f'{n} items, {angle}° claimed by {claiming}'


def test_a_four_item_ring_is_up_right_down_left():
    ring = layout(items(4))
    assert [s.mid_deg for s in ring] == pytest.approx([0.0, 90.0, 180.0, 270.0])


def test_a_two_item_ring_is_the_top_half_and_the_bottom_half():
    ring = layout(items(2))
    assert ring[0].contains_angle(0) and ring[0].contains_angle(45)
    assert ring[0].contains_angle(315)
    assert ring[1].contains_angle(180)
    assert not ring[1].contains_angle(0)


def test_the_boundary_between_two_segments_goes_to_the_later_one():
    """Half-open, so a perfect 45° diagonal on a four-item ring belongs
    to one neighbour and not both. Which one matters less than that it
    is only ever one."""
    ring = layout(items(4))
    assert hit_test(ring, 100, -100) == 1
    assert sum(1 for s in ring if s.contains_angle(45.0)) == 1


def test_the_first_segment_straddles_zero_and_still_works():
    """The wrap case, stated on its own because it is the one a naive
    comparison gets wrong."""
    first = layout(items(4))[0]
    assert first.start_deg == pytest.approx(315.0)
    assert first.contains_angle(350.0)
    assert first.contains_angle(10.0)
    assert not first.contains_angle(46.0)


def test_an_empty_ring_is_empty_rather_than_a_crash():
    assert layout([]) == []
    assert hit_test([], 0, -100) is None
    assert chosen([], 0, -100) is None


def test_one_item_still_lays_out_even_though_it_is_the_wrong_shape():
    ring = layout(items(1))
    assert ring[0].span_deg == pytest.approx(360.0)
    assert fits_a_ring(1) is False


@pytest.mark.parametrize('n,ok', [(0, False), (1, False), (2, True),
                                  (8, True), (9, False), (40, False)])
def test_fits_a_ring_marks_the_counts_a_ring_suits(n, ok):
    assert fits_a_ring(n) is ok


# ── Hit testing ───────────────────────────────────────────────────────────────

def test_a_direction_picks_the_segment_it_points_at():
    ring = layout(items(4))
    assert hit_test(ring, 0, -100) == 0        # up
    assert hit_test(ring, 100, 0) == 1         # right
    assert hit_test(ring, 0, 100) == 2         # down
    assert hit_test(ring, -100, 0) == 3        # left


def test_the_dead_zone_chooses_nothing():
    """Open the ring, let go without moving, nothing happens — the
    escape hatch that makes a menu opening under the cursor safe."""
    ring = layout(items(4))
    assert hit_test(ring, 0, 0) is None
    assert hit_test(ring, 0, -(DEAD_ZONE_PX - 1)) is None
    assert hit_test(ring, 0, -(DEAD_ZONE_PX + 1)) == 0


def test_the_dead_zone_is_a_circle_not_a_square():
    """A diagonal at 0.9 of the radius is inside a square dead zone and
    outside a round one, so this is the point that tells them apart."""
    ring = layout(items(4))
    dx, dy = DEAD_ZONE_PX * 0.9, -DEAD_ZONE_PX * 0.7
    assert max(abs(dx), abs(dy)) < DEAD_ZONE_PX      # a square would swallow it
    assert math.hypot(dx, dy) > DEAD_ZONE_PX         # the circle does not
    assert hit_test(ring, dx, dy) is not None


def test_there_is_no_outer_limit():
    """A ring that stops responding past some radius punishes the fast
    flick it exists to reward."""
    ring = layout(items(4))
    assert hit_test(ring, 0, -10_000) == 0


def test_the_dead_zone_is_adjustable_per_call():
    ring = layout(items(4))
    assert hit_test(ring, 0, -10, dead_zone=4.0) == 0


# ── Disabled items keep their direction ───────────────────────────────────────

def test_a_disabled_item_is_still_hit_so_the_ring_can_say_why():
    ring = layout([RadialItem('a', 'A'), RadialItem('b', 'B', enabled=False)])
    assert hit_test(ring, 0, 100) == 1


def test_but_a_disabled_item_is_never_chosen():
    ring = layout([RadialItem('a', 'A'), RadialItem('b', 'B', enabled=False)])
    assert chosen(ring, 0, 100) is None
    assert chosen(ring, 0, -100).key == 'a'


def test_the_dead_zone_and_a_disabled_item_both_choose_nothing():
    """Different reasons, same outcome; neither may act."""
    ring = layout([RadialItem('a', 'A'), RadialItem('b', 'B', enabled=False)])
    assert chosen(ring, 0, 0) is None
    assert chosen(ring, 0, 100) is None


def test_disabling_an_item_does_not_move_the_others():
    """Directions are the thing being learned, so they must not depend
    on what happens to be available this time."""
    enabled = [s.mid_deg for s in layout(items(5))]
    mixed = layout([RadialItem(f'k{i}', f'I{i}', enabled=(i % 2 == 0))
                    for i in range(5)])
    assert [s.mid_deg for s in mixed] == pytest.approx(enabled)


# ── Adapting the entries this package already has ─────────────────────────────

class FakeMenuEntry:
    """The shape assembly_actions.MenuEntry has."""
    key = 'toggle_transparency'
    label = 'Transparent'
    enabled = True
    checkable = True
    checked = True
    tooltip = 'see through it'


class FakePaletteEntry:
    """The shape mate_controller.PaletteEntry has — note: no `checked`."""
    key = 'coincident'
    label = 'Coincident'
    enabled = False
    tooltip = 'pick two faces first'


def test_a_context_menu_entry_becomes_an_item():
    got = item_from(FakeMenuEntry())
    assert (got.key, got.label, got.checked) == \
        ('toggle_transparency', 'Transparent', True)
    assert got.tooltip == 'see through it'


def test_a_palette_entry_becomes_an_item_without_the_fields_it_lacks():
    got = item_from(FakePaletteEntry())
    assert got.key == 'coincident'
    assert got.enabled is False
    assert got.checked is False


def test_an_item_passes_through_unchanged():
    item = RadialItem('a', 'A')
    assert item_from(item) is item


def test_items_from_takes_a_mixed_list():
    got = items_from([RadialItem('a', 'A'), FakeMenuEntry()])
    assert [i.key for i in got] == ['a', 'toggle_transparency']


def test_an_entry_with_no_label_falls_back_to_its_key():
    class Bare:
        key = 'fit'
        label = ''

    assert item_from(Bare()).label == 'fit'


# ── Painting ──────────────────────────────────────────────────────────────────

def test_a_label_sits_in_the_middle_of_its_own_segment():
    ring = layout(items(4))
    for segment in ring:
        dx, dy = label_anchor(segment)
        assert hit_test(ring, dx, dy) == segment.index


def test_the_label_anchor_is_outside_the_dead_zone():
    """A label the pointer cannot reach without leaving the dead zone is
    a label whose own position would choose nothing."""
    for segment in layout(items(8)):
        dx, dy = label_anchor(segment)
        assert math.hypot(dx, dy) > DEAD_ZONE_PX


def test_a_segment_can_be_built_by_hand_without_layout():
    """Consumers may lay out their own; hit_test must not assume ours."""
    hand = [Segment(0, RadialItem('a', 'A'), 0.0, 90.0)]
    assert hit_test(hand, 100, -100) == 0
    assert hit_test(hand, -100, -100) is None      # outside the one segment
