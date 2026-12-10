"""
Quick mates — cloud tier, no Qt.

U2 step 4. ``kenforma.ui.quick_mates`` filters the palette the mate
session already computes down to the kinds that fit the selected pair.
The window half — when it pops, and what applying one does — is in
``tests/test_ui_quick_mates_wiring.py``.

The module is thin on purpose, and these tests are mostly about *that*
being right: "which kinds apply to this pair" is a question
``MateSession.palette`` has answered since mate mode shipped. A second
table here would be a second place for the rule to live, and the two
would drift the first time the kernel gained a mate type.

So what is asserted is the filtering and the refusal sentence, and the
palette itself is stubbed to the shape it really returns.
"""

from __future__ import annotations

from kenforma.ui.quick_mates import nothing_applies, offered


class Entry:
    """A ``PaletteEntry``, as much of one as this module reads."""

    def __init__(self, key, label='', enabled=True, tooltip=''):
        self.key = key
        self.label = label or key.capitalize()
        self.enabled = enabled
        self.tooltip = tooltip


def two_planes():
    """What the palette returns for a plane + plane pair."""
    return [
        Entry('coincident', enabled=True),
        Entry('distance', enabled=True,
              tooltip='Writes the distance as a named constant.'),
        Entry('angle', enabled=True,
              tooltip='Writes the angle as a named constant.'),
        Entry('aligned', enabled=False,
              tooltip='Needs two cylindrical faces — Plate.top is planar.'),
        Entry('concentric', enabled=False,
              tooltip='Needs two cylindrical faces — Plate.top is planar.'),
        Entry('fixed', enabled=True,
              tooltip='Anchor arm at the assembly origin. Uses the first '
                      'pick only.'),
        Entry('parallel', enabled=True),
        Entry('perpendicular', enabled=True),
        Entry('tangent', enabled=False,
              tooltip='Needs one planar face and one cylindrical face — '
                      'Plate.top is planar, Plate.bottom is planar.'),
    ]


def plane_and_cylinder():
    """The U2 table: plane+cylinder is Tangent."""
    return [
        Entry('coincident', enabled=False,
              tooltip='Needs two planar faces — Shaft.side is cylindrical.'),
        Entry('distance', enabled=False,
              tooltip='Needs two planar faces — Shaft.side is cylindrical.'),
        Entry('angle', enabled=False,
              tooltip='Needs two planar faces — Shaft.side is cylindrical.'),
        Entry('aligned', enabled=False,
              tooltip='Needs two cylindrical faces — Plate.top is planar.'),
        Entry('concentric', enabled=False,
              tooltip='Needs two cylindrical faces — Plate.top is planar.'),
        Entry('fixed', enabled=True, tooltip='Anchor arm at the origin.'),
        Entry('parallel', enabled=False,
              tooltip='Needs two planar faces — Shaft.side is cylindrical.'),
        Entry('perpendicular', enabled=False,
              tooltip='Needs two planar faces — Shaft.side is cylindrical.'),
        Entry('tangent', enabled=True,
              tooltip='Writes the radius from the cylinder as a named '
                      'constant.'),
    ]


def cone_and_other():
    """cone / other — none, fall back to Ctrl+M."""
    return [
        Entry('coincident', enabled=False,
              tooltip='Needs two planar faces — Nose.side is conical.'),
        Entry('distance', enabled=False,
              tooltip='Needs two planar faces — Nose.side is conical.'),
        Entry('aligned', enabled=False,
              tooltip='Needs two cylindrical faces — Nose.side is conical.'),
        Entry('fixed', enabled=True, tooltip='Anchor nose at the origin.'),
        Entry('tangent', enabled=False,
              tooltip='Needs one planar face and one cylindrical face — '
                      'Nose.side is conical.'),
    ]


class TestWhatIsOffered:

    def test_only_the_kinds_that_apply(self):
        """The popup is a shortcut. A shortcut whose rows are mostly
        unusable is slower than the menu it replaces."""
        assert [e.key for e in offered(two_planes())] == [
            'coincident', 'distance', 'angle',
            'parallel', 'perpendicular']

    def test_palette_order_is_kept(self):
        """The same kind in the same place every time, which is what
        makes the second use faster than the first."""
        keys = [e.key for e in offered(two_planes())]
        assert keys == sorted(keys, key=['coincident', 'distance',
                                         'angle', 'parallel',
                                         'perpendicular'].index)

    def test_fixed_is_dropped_even_though_it_is_enabled(self):
        """It anchors one instance and ignores the second pick — a good
        command, and a surprising one to find in a list that appeared
        because *two* faces were selected. Ctrl+M still offers it."""
        assert 'fixed' not in [e.key for e in offered(two_planes())]

    def test_a_mixed_pair_offers_tangent(self):
        """The note's plane+cylinder row. The filter does not name
        Tangent; the session enabled it and this keeps it."""
        assert [e.key for e in offered(plane_and_cylinder())] == ['tangent']

    def test_cone_and_other_offers_nothing(self):
        """The note's fallback: none, Ctrl+M, and say why."""
        assert offered(cone_and_other()) == []

    def test_an_empty_palette_offers_nothing(self):
        assert offered([]) == []

    def test_an_entry_with_no_enabled_flag_is_not_offered(self):
        """Absent is not the same as True here: this list decides what a
        click will run, so the default has to be the safe one."""
        class Bare:
            key = 'coincident'
        assert offered([Bare()]) == []


class TestSayingWhy:
    """The note's "cone / other — none, fall back to Ctrl+M, and say
    why". A popup that simply does not appear is indistinguishable from
    a feature that is broken."""

    def test_it_repeats_the_palettes_own_reason(self):
        message = nothing_applies(cone_and_other())
        assert 'conical' in message

    def test_it_names_the_way_out(self):
        assert 'Ctrl+M' in nothing_applies(cone_and_other())

    def test_it_collapses_duplicate_reasons(self):
        """Five kinds refusing for two reasons is two facts, not five."""
        message = nothing_applies(plane_and_cylinder())
        assert message.count('Needs two planar faces') <= 1

    def test_it_still_says_something_with_no_reasons_to_repeat(self):
        """A palette that came back all-enabled-but-filtered, or empty.
        Silence is the one answer that is never right."""
        message = nothing_applies([])
        assert 'Ctrl+M' in message

    def test_it_never_invents_a_reason(self):
        """Only the palette knows why a kind was refused; making one up
        here would be a second explanation to keep in step."""
        entries = [Entry('coincident', enabled=False, tooltip='WIDGET')]
        assert 'WIDGET' in nothing_applies(entries)

    def test_enabled_entries_contribute_no_reason(self):
        entries = [Entry('coincident', enabled=True, tooltip='LIVE'),
                   Entry('aligned', enabled=False, tooltip='DEAD')]
        message = nothing_applies(entries)
        assert 'DEAD' in message and 'LIVE' not in message
