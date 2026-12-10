"""``Part.part_number`` and ``Part.description``.

The two columns a vendor asks for first, and the two an assembly BOM
could not carry until now: ``docs/phase-d6-assembly-drawing-design.md``
§7 Q3 says a BOM row today can hold name, quantity, source and material
and nothing else, because ``Part.__init__`` took ``units, material,
name, registry, color_hue`` and nothing else.

The point of the tests below is the boundary rather than the getter. A
part number is a string, a description is a string, and the mistake
available to every caller is to pass them the other way round — so they
are keyword-only, and a test says so. The second point is that neither
is geometry: the hash must not move when they change, and must still
move when the geometry does, or the pin proves nothing.
"""

from pathlib import Path

import pytest

from kenforma.part import Part
from kenforma.runner import KenformaRunner
from kenforma.units import UnitSystem, inch

EXAMPLES = Path(__file__).resolve().parent.parent / 'examples'


def _plate(name, **kwargs):
    """A one-feature part, so a geometry hash has something to hash."""
    part = Part(name=name, units=UnitSystem('inch', 'degree'), **kwargs)

    @part.sketch(part.XY_plane)
    def profile(sk):
        sk.polyline([
            (0 * inch, 0 * inch),
            (2 * inch, 0 * inch),
            (2 * inch, 1 * inch),
            (0 * inch, 1 * inch),
        ], name='outline')
        return sk

    part.extrude(profile, depth=0.25 * inch, name='Plate')
    return part


# ── The fields themselves ────────────────────────────────────────────────────

class TestTheFields:

    def test_both_default_to_none(self):
        part = Part(name='plain')
        assert part.part_number is None
        assert part.description is None

    def test_both_read_back_what_was_given(self):
        part = Part(name='p',
                    part_number='VA-10234-01',
                    description='BRACKET, MOUNTING, 6061-T6')
        assert part.part_number == 'VA-10234-01'
        assert part.description == 'BRACKET, MOUNTING, 6061-T6'

    def test_no_format_is_imposed_on_a_part_number(self):
        """Organisations number parts differently and none is more right."""
        for number in ['1', '10234-01', 'VA/SF/2001 rev C', 'ISO 4762 M6x20']:
            assert Part(name='p', part_number=number).part_number == number

    def test_neither_can_be_set_afterwards(self):
        """Read-only, like ``name``, and for the same reason.

        It identifies the part. A drawing rendered against one number
        must not find a different one on the same object later. A setter
        can be added if something needs to edit it; taking one away
        again could not.
        """
        part = Part(name='p', part_number='X-1')
        with pytest.raises(AttributeError):
            part.part_number = 'X-2'
        with pytest.raises(AttributeError):
            part.description = 'anything'


# ── The boundary ─────────────────────────────────────────────────────────────

class TestWhatItRefuses:

    def test_they_are_keyword_only(self):
        """The mistake this makes impossible.

        Both are strings, so passing them in the wrong order is a swap
        no type check would catch and no test in a part file would
        notice — the BOM would simply print the description in the
        number column. Positionally they are not reachable at all.
        """
        with pytest.raises(TypeError):
            Part(None, None, 'p', None, None, 'VA-1')

    @pytest.mark.parametrize('field', ['part_number', 'description'])
    def test_a_non_string_is_a_type_error(self, field):
        with pytest.raises(TypeError, match=field):
            Part(name='p', **{field: 10234})

    @pytest.mark.parametrize('field', ['part_number', 'description'])
    @pytest.mark.parametrize('blank', ['', '   ', '\t', '\n'])
    def test_a_blank_string_is_refused(self, field, blank):
        """``''`` and ``None`` render the same in a BOM cell and mean
        different things. ``None`` says the part has none; a blank says
        someone meant to fill it in. Keeping the second available to
        mean a mistake requires refusing to store it as the first."""
        with pytest.raises(ValueError, match=field):
            Part(name='p', **{field: blank})

    @pytest.mark.parametrize('field', ['part_number', 'description'])
    def test_the_refusal_says_how_to_say_none(self, field):
        with pytest.raises(ValueError) as excinfo:
            Part(name='p', **{field: ''})
        assert 'None' in str(excinfo.value)

    def test_surrounding_whitespace_is_kept_as_typed(self):
        """Not stripped. A number the author typed with a space in it is
        the number they meant; silently rewriting it would make the
        model and the vendor's system disagree by one character."""
        assert Part(name='p', part_number=' X 1 ').part_number == ' X 1 '


# ── Not geometry ─────────────────────────────────────────────────────────────

class TestTheGeometryHashDoesNotMove:

    def test_the_same_geometry_hashes_the_same_with_and_without(self):
        plain = _plate('hash_plain')
        tagged = _plate('hash_tagged',
                        part_number='KF-1', description='PLATE')
        assert plain.geometry_hash == tagged.geometry_hash

    def test_two_different_numbers_hash_the_same(self):
        a = _plate('hash_a', part_number='KF-1')
        b = _plate('hash_b', part_number='KF-2')
        assert a.geometry_hash == b.geometry_hash

    def test_but_the_hash_still_moves_when_the_geometry_does(self):
        """Otherwise the two assertions above prove nothing — a hash of
        a constant is unchanged by everything."""
        part = _plate('hash_moves', part_number='KF-1')
        before = part.geometry_hash

        @part.sketch(part.XY_plane)
        def hole(sk):
            sk.circle(sk.point(1 * inch, 0.5 * inch), radius=0.1 * inch,
                      name='bore')
            return sk

        part.cut_extrude(hole, depth=0.5 * inch, name='Bore')
        assert part.geometry_hash != before


# ── Through the runner, and past an undo ─────────────────────────────────────

class TestOnRealParts:

    NUMBERS = {
        'bracket.kenforma':          ('KF-BRK-0001',
                                      'BRACKET, MOUNTING, 6061-T6'),
        'starfighter_wing.kenforma': ('KF-SF-2001',
                                      'WING, S-FOIL, CARBON FIBRE'),
    }

    @pytest.mark.parametrize('filename', sorted(NUMBERS))
    def test_an_example_declares_them_and_the_runner_carries_them(
            self, filename):
        """The end D6 needs: ``instance.part.part_number`` reads
        something on a part the assembly actually inserts."""
        result = KenformaRunner().run(str(EXAMPLES / filename))
        assert result.errors == []
        number, description = self.NUMBERS[filename]
        assert result.part.part_number == number
        assert result.part.description == description

    def test_the_wing_hash_is_unchanged_by_its_new_number(self):
        """Declaring a part number must not move the geometry hash.

        The literal moved once since this was written — the fidelity
        pass changed the wing's planform and added a strake, so the
        geometry genuinely moved and the pin moved with it. It moved
        again for a naming-only INTERIOR mark (``Strake.bottom`` on
        the kinked planform); the solid is unchanged.

        The literal below must match
        ``EXAMPLE_HASHES['starfighter_wing']`` in
        tests/test_geometry_hash.py; regenerate the two together. Kept
        as a literal rather than imported from there, because a test
        that imports another test module passes or fails on sys.path,
        which is not what either file is about.
        """
        result = KenformaRunner().run(
            str(EXAMPLES / 'starfighter_wing.kenforma'))
        assert result.part.geometry_hash == (
            'sha256:855aa032715cda4b72e09a7cc1a868502'
            '92833621899de53c074a0d9f03330a6')

    def test_undo_does_not_take_the_number_away(self):
        """They are construction-time fields, so they are not in the
        snapshot the undo stack restores — asserted rather than assumed,
        because a BOM row vanishing on an undo would be a quiet loss."""
        part = _plate('undo_keeps', part_number='KF-1', description='PLATE')
        part.undo()
        assert part.part_number == 'KF-1'
        assert part.description == 'PLATE'
