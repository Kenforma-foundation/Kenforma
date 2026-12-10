"""
tests/test_ui_btwe_emit.py
==========================
Writing ``between_from`` / ``between_to`` into the .kenforma
source so the #1017 ↔ A/B pair paints.

The viewport is an editor for the file, so the test of
Mark as between A/B is what the file says afterwards. Pure
Python — no Qt, no OpenCASCADE.
"""

from __future__ import annotations

import ast

from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit
from kenforma.ui.btwe_emit import apply_placement, flag_text
from kenforma.ui.btwe_place import BetweenExtremitiesPlacement


PART = '''\
from kenforma.units import mm
from kenforma.geometry.dimension import DimensionKind
from kenforma.part import Part

THICK = 10.0 * mm

part = Part(name='box')
Box = part.extrude(profile, depth=THICK, name='Box')
part.named_face('Box.top').dimension(DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom')
'''

EMPTY = '''\
from kenforma.part import Part

part = Part(name='bare')
'''


def _place(**kwargs):
    defaults = dict(face='Box.top')
    defaults.update(kwargs)
    return BetweenExtremitiesPlacement(**defaults)


def _edit(source=PART, placement=None):
    placement = placement or _place()
    got = apply_placement(source, placement)
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


class TestTheCallLandsInTheFile:

    def test_it_writes_the_pair_on_the_dimension(self):
        got = _edit()
        assert (
            "part.named_face('Box.top').dimension("
            "DimensionKind.LINEAR, 10.0 * mm, "
            "to='Box.bottom', between=True, "
            "between_from='A', between_to='B')"
        ) in got.text.replace('\n', '')
        assert 'Marked Box.top ↔ A/B' in got.summary

    def test_it_sits_on_the_existing_call(self):
        got = _edit()
        dim = got.text.index('.dimension(')
        flag = got.text.index("between_from='A'")
        assert dim < flag

    def test_it_keeps_a_present_at_chain(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom').present_at((35.0 * mm, 10.0 * mm, 15.0 * mm))",
        )
        got = _edit(source)
        assert (
            "to='Box.bottom', between=True, "
            "between_from='A', between_to='B')"
            '.present_at((35.0 * mm, 10.0 * mm, 15.0 * mm))'
        ) in got.text.replace('\n', '')

    def test_a_trailing_comma_does_not_double(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom',)",
        )
        got = _edit(source)
        assert got.text.count("between_from='A'") == 1
        assert ',,' not in got.text

    def test_a_later_dimension_on_the_same_face_is_the_one_marked(self):
        source = PART + (
            "part.named_face('Box.top').dimension("
            "DimensionKind.LINEAR, 12.0 * mm, to='Box.bottom')\n"
        )
        got = _edit(source)
        later = got.text.index("DimensionKind.LINEAR, 12.0 * mm")
        flag = got.text.index("between_from='A'")
        assert later < flag
        assert got.text.count("between_from='A'") == 1

    def test_it_accepts_radial(self):
        source = PART.replace(
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom'",
            'DimensionKind.RADIAL, 4.5 * mm',
        )
        got = _edit(source)
        assert (
            "DimensionKind.RADIAL, 4.5 * mm, between=True, "
            "between_from='A', between_to='B')"
        ) in got.text

    def test_it_accepts_diameter(self):
        source = PART.replace(
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom'",
            'DimensionKind.DIAMETER, 8.0 * mm',
        )
        got = _edit(source)
        assert (
            "DimensionKind.DIAMETER, 8.0 * mm, between=True, "
            "between_from='A', between_to='B')"
        ) in got.text

    def test_it_accepts_diametral(self):
        source = PART.replace(
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom'",
            'DimensionKind.DIAMETRAL, 8.0 * mm',
        )
        got = _edit(source)
        assert (
            "DimensionKind.DIAMETRAL, 8.0 * mm, between=True, "
            "between_from='A', between_to='B')"
        ) in got.text

    def test_it_accepts_angular(self):
        source = PART.replace(
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom'",
            'DimensionKind.ANGULAR, 90.0',
        )
        got = _edit(source)
        assert (
            "DimensionKind.ANGULAR, 90.0, between=True, "
            "between_from='A', between_to='B')"
        ) in got.text

    def test_kind_keyword_is_still_linear(self):
        source = PART.replace(
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom')",
            "10.0 * mm, to='Box.bottom', kind=DimensionKind.LINEAR)",
        )
        got = _edit(source)
        assert "between_from='A', between_to='B')" in got.text

    def test_it_writes_the_letters_the_user_picked(self):
        got = _edit(placement=_place(between_from='C', between_to='D'))
        assert "between_from='C', between_to='D')" in got.text
        assert 'Marked Box.top ↔ C/D' in got.summary

    def test_it_composes_with_plus_minus(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', plus_minus=0.1 * mm)",
        )
        got = _edit(source)
        assert (
            "plus_minus=0.1 * mm, between=True, "
            "between_from='A', between_to='B')"
        ) in got.text

    def test_it_composes_with_places(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', places=4)",
        )
        got = _edit(source)
        assert "places=4, between=True, between_from='A'" in got.text

    def test_it_composes_with_statistical(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', plus_minus=0.1 * mm, statistical=True)",
        )
        got = _edit(source)
        assert "statistical=True, between=True, between_from='A'" in got.text

    def test_it_composes_with_basic(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', basic=True)",
        )
        got = _edit(source)
        assert "basic=True, between=True, between_from='A'" in got.text

    def test_it_composes_with_not_to_scale(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', not_to_scale=True)",
        )
        got = _edit(source)
        assert "not_to_scale=True, between=True, between_from='A'" in got.text

    def test_it_composes_with_arc_length(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', arc_length=True)",
        )
        got = _edit(source)
        assert "arc_length=True, between=True, between_from='A'" in got.text

    def test_it_composes_with_reference(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', reference=True)",
        )
        got = _edit(source)
        assert "reference=True, between=True, between_from='A'" in got.text

    def test_it_composes_with_chamfer(self):
        """#952 wrote chamfer=True. #1017 paints × 45° plus ↔ A/B."""
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', chamfer=True)",
        )
        got = _edit(source)
        assert "chamfer=True, between=True, between_from='A'" in got.text

    def test_it_composes_with_thru(self):
        """#960 wrote thru=True. #1017 paints ⌀ THRU plus ↔ A/B."""
        source = PART.replace(
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom'",
            'DimensionKind.DIAMETRAL, 8.0 * mm, thru=True',
        )
        got = _edit(source)
        assert "thru=True, between=True, between_from='A'" in got.text

    def test_it_composes_with_typical(self):
        """#965 wrote typical=True. #1017 paints ↔ A/B plus TYP."""
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', typical=True)",
        )
        got = _edit(source)
        assert "typical=True, between=True, between_from='A'" in got.text

    def test_it_composes_with_equally_spaced(self):
        """#971 wrote equally_spaced=True. #1017 paints EQ SP plus ↔ A/B."""
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', equally_spaced=True)",
        )
        got = _edit(source)
        assert "equally_spaced=True, between=True, between_from='A'" in got.text

    def test_it_composes_with_continuous_feature(self):
        """#977 wrote continuous_feature=True. #1017 paints CF ↔ A/B."""
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', continuous_feature=True)",
        )
        got = _edit(source)
        assert (
            "continuous_feature=True, between=True, "
            "between_from='A', between_to='B')"
        ) in got.text

    def test_it_composes_with_bare_between(self):
        """#983 wrote between=True. Honest compose: add the pair only."""
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', between=True)",
        )
        got = _edit(source)
        assert "between=True, between_from='A', between_to='B')" in got.text
        assert got.text.count('between=True') == 1

    def test_it_composes_with_all_around(self):
        """#989 wrote all_around=True. #1017 paints ↔ A/B plus ↻."""
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', all_around=True)",
        )
        got = _edit(source)
        assert "all_around=True, between=True, between_from='A'" in got.text

    def test_it_composes_with_all_over(self):
        """#996 / #1007 wrote all_over=True. #1017 paints ↔ A/B plus ◎."""
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', all_over=True)",
        )
        got = _edit(source)
        assert "all_over=True, between=True, between_from='A'" in got.text

    def test_it_composes_with_slope(self):
        """#948 wrote slope=True. The pair letters after ↔."""
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', slope=True)",
        )
        got = _edit(source)
        assert "slope=True, between=True, between_from='A'" in got.text


class TestTheCallText:

    def test_the_examples_flag(self):
        """#1017 consumes between_from / between_to; pair implies between."""
        assert flag_text() == "between=True, between_from='A', between_to='B'"

    def test_pair_only_when_between_is_already_there(self):
        assert flag_text(with_between=False) == (
            "between_from='A', between_to='B'")


class TestRefusals:

    def test_no_part(self):
        got = apply_placement('x = 1\n', _place())
        assert isinstance(got, Refusal)
        assert 'no Part' in str(got)

    def test_unparseable(self):
        got = apply_placement('part = Part(\n', _place())
        assert isinstance(got, Refusal)

    def test_none_placement(self):
        got = apply_placement(PART, None)
        assert isinstance(got, Refusal)
        assert 'No face' in str(got)

    def test_no_dimension_on_the_face(self):
        got = apply_placement(EMPTY, _place())
        assert isinstance(got, Refusal)
        assert 'no dimension' in str(got)

    def test_already_has_the_pair(self):
        first = _edit()
        got = apply_placement(first.text, _place())
        assert isinstance(got, Refusal)
        assert 'already has between extremities' in str(got)

    def test_already_has_between_from_alone(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', between_from='A')",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'already has between extremities' in str(got)

    def test_ordinate_is_refused(self):
        source = PART.replace(
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom'",
            "'ORDINATE', 10.0 * mm",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'ordinate' in str(got)

    def test_baseline_is_refused(self):
        source = PART.replace(
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom'",
            "DimensionKind.BASELINE, 8.0 * mm, to='Box.bottom'",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'baseline' in str(got)

    def test_chain_is_refused(self):
        source = PART.replace(
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom'",
            "DimensionKind.CHAIN, 8.0 * mm, to='Box.bottom'",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'chain' in str(got)

    def test_origin_is_refused(self):
        source = PART.replace(
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom'",
            'DimensionKind.ORIGIN, 0.0 * mm',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'origin' in str(got)

    def test_hole_is_refused(self):
        source = PART.replace(
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom'",
            'DimensionKind.HOLE, 9.0 * mm',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'hole' in str(got)

    def test_ordinate_kind_keyword_is_refused(self):
        source = PART.replace(
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom')",
            "10.0 * mm, kind=DimensionKind.ORDINATE)",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'ordinate' in str(got)

    def test_missing_kind_is_refused(self):
        source = PART.replace(
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom')",
            '10.0 * mm)',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'no size or angle' in str(got)

    def test_between_false_is_not_already_marked(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', between=False)",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, SourceEdit)
        assert "between_from='A', between_to='B'" in got.text
        assert got.text.count('between=True') == 1

    def test_another_face_is_left_alone(self):
        got = apply_placement(PART, _place(face='Box.bottom'))
        assert isinstance(got, Refusal)
        assert 'Box.bottom' in str(got)
        assert 'no dimension' in str(got)
