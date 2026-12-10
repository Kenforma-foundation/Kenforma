"""
tests/test_example_bracket_tolerances.py
========================================
``examples/bracket.kenforma``'s two geometric tolerances, and the sheet
that draws them.

D7 §2, Andrew's answer to Q2: a tolerance is a fact about the **part**,
so two drawings of one bracket must not be able to disagree about it.
Both callouts used to be built inline in
``drawings/bracket_gdt.kendraw``, which is exactly the arrangement that
lets a second sheet quietly specify something else. They now live on the
part and the sheet draws a *view* of them.

**What this file guards is the equality, not the values.** Anyone can
change 0.05 to 0.08 in the part and both would still be self-consistent;
that is a design change and not this file's business. What must not
happen is the two drifting apart — the part saying one thing and the
sheet drawing another — which is precisely what the move was for. So the
load-bearing test reads the frame the drawing actually renders and
compares it against what the part declares, field by field.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.runner import KenformaRunner


ROOT = Path(__file__).parent.parent
EXAMPLE = ROOT / 'examples' / 'bracket.kenforma'
DRAWING = ROOT / 'drawings' / 'bracket_gdt.kendraw'


@pytest.fixture(scope='module')
def part():
    result = KenformaRunner().run(str(EXAMPLE))
    assert result.errors == [], result.errors
    return result.part


@pytest.fixture(scope='module')
def frames():
    """The feature control frames the sheet actually renders."""
    from kenforma.drawing.annotation import FeatureControlFrame

    result = KenformaRunner().run(str(DRAWING))
    assert result.errors == [], result.errors
    drawing = result.drawing
    annotations = (getattr(drawing, 'annotations', None)
                   or getattr(drawing, '_annotations', []))
    return [a for a in annotations if isinstance(a, FeatureControlFrame)]


class TestThePartDeclaresBoth:

    def test_the_example_still_builds_clean(self):
        result = KenformaRunner().run(str(EXAMPLE))
        assert result.errors == []
        assert result.warnings == []

    def test_there_are_exactly_two(self, part):
        assert len(part.tolerances) == 2

    def test_the_seating_face_carries_flatness(self, part):
        from kenforma.drawing.annotation import Characteristic

        declared = part.named_face('Boss1.top').tolerances
        assert [t.characteristic for t in declared] == [Characteristic.FLATNESS]
        assert declared[0].zone.value == pytest.approx(0.05)

    def test_flatness_cites_no_datums(self, part):
        """A form tolerance constrains datum feature A against itself.

        Not decoration: ``gdt.py`` refuses a form tolerance that cites
        datums, so this also proves the declaration went through that
        validator rather than around it.
        """
        assert part.named_face('Boss1.top').tolerances[0].datums == ()

    def test_the_hole_carries_position_at_mmc(self, part):
        from kenforma.drawing.annotation import Characteristic, Modifier

        declared = part.named_face('Cut1.wall').tolerances
        assert [t.characteristic for t in declared] == [Characteristic.POSITION]
        zone = declared[0].zone
        assert zone.value == pytest.approx(0.1)
        assert zone.diametral is True
        assert zone.modifier is Modifier.MMC

    def test_position_cites_a_b_c_with_b_at_mmc(self, part):
        from kenforma.drawing.annotation import Modifier

        datums = part.named_face('Cut1.wall').tolerances[0].datums
        assert [d.letter for d in datums] == ['A', 'B', 'C']
        assert datums[1].modifier is Modifier.MMC

    def test_it_is_declared_once_for_the_pattern_not_four_times(self, part):
        """Y14.5 tolerances a pattern of identical holes once. The three
        pattern instances carry their own face identifiers, and a
        declaration on each would be three more requirements."""
        instanced = [f for f in part.named_faces()
                     if f.identifier.startswith('HolePattern.')
                     and f.tolerances]
        assert instanced == []


class TestTheSheetDrawsWhatThePartDeclares:
    """The equality this whole change exists to make impossible to lose."""

    def test_the_sheet_still_renders_clean(self):
        result = KenformaRunner().run(str(DRAWING))
        assert result.errors == []
        assert result.warnings == []

    def test_it_draws_two_frames(self, frames):
        assert len(frames) == 2

    @pytest.mark.parametrize('identifier', ['Cut1.wall', 'Boss1.top'])
    def test_each_frame_matches_its_declaration(self, part, frames,
                                                identifier):
        declared = part.named_face(identifier).tolerances[0]
        drawn = [f for f in frames
                 if f.characteristic == declared.characteristic]
        assert len(drawn) == 1, identifier
        frame = drawn[0]

        assert frame.zone.value == pytest.approx(declared.zone.value)
        assert frame.zone.diametral == declared.zone.diametral
        assert frame.zone.modifier == declared.zone.modifier
        assert [d.letter for d in frame.datums] == \
               [d.letter for d in declared.datums]
        assert [d.modifier for d in frame.datums] == \
               [d.modifier for d in declared.datums]

    def test_where_it_is_drawn_is_still_the_sheets_own(self, frames):
        """Moving the tolerance to the part must not have moved the
        frame off the sheet's own coordinates. The flatness callout
        keeps the explicit position the 2026-09-27 view turn placed
        (180° about the top-view centre, from (340, 115)), and the
        position frame keeps having none so it follows the dimension
        it hangs beneath."""
        from kenforma.drawing.annotation import Characteristic

        by_kind = {f.characteristic: f for f in frames}
        assert by_kind[Characteristic.FLATNESS].pos == (92, 235)
        assert by_kind[Characteristic.POSITION].pos is None


class TestAnUndeclaredToleranceIsRefused:
    """``FeatureControlFrame.of`` will not invent a requirement.

    The reason the move is safe: if someone deletes a declaration from
    the part, the sheet fails loudly instead of silently dropping a
    callout that a released drawing was relied upon to carry.
    """

    def test_a_face_with_no_tolerance_raises(self, part):
        from kenforma.drawing.annotation import FeatureControlFrame
        from kenforma.geometry.tolerance import ToleranceNotDeclaredError

        with pytest.raises(ToleranceNotDeclaredError):
            FeatureControlFrame.of(part.named_face('Boss1.bottom'))

    def test_the_message_says_where_to_declare_it(self, part):
        from kenforma.drawing.annotation import FeatureControlFrame
        from kenforma.geometry.tolerance import ToleranceNotDeclaredError

        with pytest.raises(ToleranceNotDeclaredError,
                           match='Declare it on the part'):
            FeatureControlFrame.of(part.named_face('Boss1.bottom'))
