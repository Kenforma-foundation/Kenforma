"""
tests/test_ui_cfh_emit.py
=========================
Writing ``continuous_feature=True`` into the .kenforma source so
the #1009 CF hexagon paints.

The viewport is an editor for the file, so the test of
Mark as CF hexagon is what the file says afterwards. Pure
Python — no Qt, no OpenCASCADE.
"""

from __future__ import annotations

import ast

from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit
from kenforma.ui.cfh_emit import apply_placement, flag_text
from kenforma.ui.cfh_place import ContinuousFeatureHexagonPlacement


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
    return ContinuousFeatureHexagonPlacement(**defaults)


def _edit(source=PART, placement=None):
    placement = placement or _place()
    got = apply_placement(source, placement)
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


class TestTheCallLandsInTheFile:

    def test_it_writes_continuous_feature_on_the_dimension(self):
        got = _edit()
        assert (
            "part.named_face('Box.top').dimension("
            "DimensionKind.LINEAR, 10.0 * mm, "
            "to='Box.bottom', continuous_feature=True)"
        ) in got.text.replace('\n', '')
        assert 'Marked Box.top ⬡' in got.summary

    def test_it_sits_on_the_existing_call(self):
        got = _edit()
        dim = got.text.index('.dimension(')
        flag = got.text.index('continuous_feature=True')
        assert dim < flag

    def test_it_keeps_a_present_at_chain(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom').present_at((35.0 * mm, 10.0 * mm, 15.0 * mm))",
        )
        got = _edit(source)
        assert (
            "to='Box.bottom', continuous_feature=True)"
            '.present_at((35.0 * mm, 10.0 * mm, 15.0 * mm))'
        ) in got.text.replace('\n', '')

    def test_a_trailing_comma_does_not_double(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom',)",
        )
        got = _edit(source)
        assert got.text.count('continuous_feature=True') == 1
        assert ',,' not in got.text

    def test_a_later_dimension_on_the_same_face_is_the_one_marked(self):
        source = PART + (
            "part.named_face('Box.top').dimension("
            "DimensionKind.LINEAR, 12.0 * mm, to='Box.bottom')\n"
        )
        got = _edit(source)
        later = got.text.index("DimensionKind.LINEAR, 12.0 * mm")
        flag = got.text.index('continuous_feature=True')
        assert later < flag
        assert got.text.count('continuous_feature=True') == 1

    def test_it_accepts_radial(self):
        source = PART.replace(
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom'",
            'DimensionKind.RADIAL, 4.5 * mm',
        )
        got = _edit(source)
        assert 'DimensionKind.RADIAL, 4.5 * mm, continuous_feature=True)' in got.text

    def test_it_accepts_diameter(self):
        source = PART.replace(
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom'",
            'DimensionKind.DIAMETER, 8.0 * mm',
        )
        got = _edit(source)
        assert 'DimensionKind.DIAMETER, 8.0 * mm, continuous_feature=True)' in got.text

    def test_it_accepts_diametral(self):
        source = PART.replace(
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom'",
            'DimensionKind.DIAMETRAL, 8.0 * mm',
        )
        got = _edit(source)
        assert 'DimensionKind.DIAMETRAL, 8.0 * mm, continuous_feature=True)' in got.text

    def test_it_accepts_angular(self):
        source = PART.replace(
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom'",
            'DimensionKind.ANGULAR, 90.0',
        )
        got = _edit(source)
        assert 'DimensionKind.ANGULAR, 90.0, continuous_feature=True)' in got.text

    def test_kind_keyword_is_still_linear(self):
        source = PART.replace(
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom')",
            "10.0 * mm, to='Box.bottom', kind=DimensionKind.LINEAR)",
        )
        got = _edit(source)
        assert 'continuous_feature=True)' in got.text

    def test_it_composes_with_plus_minus(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', plus_minus=0.1 * mm)",
        )
        got = _edit(source)
        assert "plus_minus=0.1 * mm, continuous_feature=True)" in got.text

    def test_it_composes_with_places(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', places=4)",
        )
        got = _edit(source)
        assert 'places=4, continuous_feature=True)' in got.text

    def test_it_composes_with_statistical(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', plus_minus=0.1 * mm, statistical=True)",
        )
        got = _edit(source)
        assert 'statistical=True, continuous_feature=True)' in got.text

    def test_it_composes_with_basic(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', basic=True)",
        )
        got = _edit(source)
        assert 'basic=True, continuous_feature=True)' in got.text

    def test_it_composes_with_not_to_scale(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', not_to_scale=True)",
        )
        got = _edit(source)
        assert 'not_to_scale=True, continuous_feature=True)' in got.text

    def test_it_composes_with_arc_length(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', arc_length=True)",
        )
        got = _edit(source)
        assert 'arc_length=True, continuous_feature=True)' in got.text

    def test_it_composes_with_reference(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', reference=True)",
        )
        got = _edit(source)
        assert 'reference=True, continuous_feature=True)' in got.text

    def test_it_composes_with_chamfer(self):
        """#952 wrote chamfer=True. #1009 paints × 45° plus the hexagon."""
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', chamfer=True)",
        )
        got = _edit(source)
        assert 'chamfer=True, continuous_feature=True)' in got.text

    def test_it_composes_with_thru(self):
        """#960 wrote thru=True. #1009 paints ⌀ THRU plus the hexagon."""
        source = PART.replace(
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom'",
            'DimensionKind.DIAMETRAL, 8.0 * mm, thru=True',
        )
        got = _edit(source)
        assert 'thru=True, continuous_feature=True)' in got.text

    def test_it_composes_with_typical(self):
        """#965 wrote typical=True. #1009 paints the hexagon plus TYP."""
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', typical=True)",
        )
        got = _edit(source)
        assert 'typical=True, continuous_feature=True)' in got.text

    def test_it_composes_with_equally_spaced(self):
        """#971 wrote equally_spaced=True. #1009 paints EQ SP plus the hexagon."""
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', equally_spaced=True)",
        )
        got = _edit(source)
        assert 'equally_spaced=True, continuous_feature=True)' in got.text

    def test_it_composes_with_between(self):
        """#983 wrote between=True. #1009 paints ↔ plus the hexagon."""
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', between=True)",
        )
        got = _edit(source)
        assert 'between=True, continuous_feature=True)' in got.text

    def test_it_composes_with_all_around(self):
        """#989 wrote all_around=True. #1009 paints ↻ plus the hexagon."""
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', all_around=True)",
        )
        got = _edit(source)
        assert 'all_around=True, continuous_feature=True)' in got.text

    def test_it_composes_with_all_over(self):
        """#996 / #1007 wrote all_over=True. #1009 paints ◎ plus the hexagon."""
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', all_over=True)",
        )
        got = _edit(source)
        assert 'all_over=True, continuous_feature=True)' in got.text

    def test_it_composes_with_slope(self):
        """#948 wrote slope=True. The hexagon wraps CF on the letters."""
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', slope=True)",
        )
        got = _edit(source)
        assert 'slope=True, continuous_feature=True)' in got.text


class TestTheCallText:

    def test_the_examples_flag(self):
        """#1009 consumes continuous_feature= — no new author switch."""
        assert flag_text() == 'continuous_feature=True'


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

    def test_already_continuous_feature_is_already_the_hexagon(self):
        first = _edit()
        got = apply_placement(first.text, _place())
        assert isinstance(got, Refusal)
        assert 'already has a CF hexagon' in str(got)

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

    def test_continuous_feature_false_is_not_already_marked(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', continuous_feature=False)",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, SourceEdit)
        assert 'continuous_feature=True' in got.text

    def test_another_face_is_left_alone(self):
        got = apply_placement(PART, _place(face='Box.bottom'))
        assert isinstance(got, Refusal)
        assert 'Box.bottom' in str(got)
        assert 'no dimension' in str(got)
