"""
tests/test_ui_thr_emit.py
=========================
Writing ``thru=True`` into the .kenforma source.

The viewport is an editor for the file, so the test of
Mark as thru is what the file says afterwards. Pure
Python — no Qt, no OpenCASCADE.
"""

from __future__ import annotations

import ast

from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit
from kenforma.ui.thr_emit import apply_placement, flag_text
from kenforma.ui.thr_place import ThruPlacement


PART = '''\
from kenforma.units import mm
from kenforma.geometry.dimension import DimensionKind
from kenforma.part import Part

THICK = 10.0 * mm

part = Part(name='box')
Box = part.extrude(profile, depth=THICK, name='Box')
part.named_face('Box.top').dimension(DimensionKind.DIAMETRAL, 8.0 * mm)
'''

EMPTY = '''\
from kenforma.part import Part

part = Part(name='bare')
'''


def _place(**kwargs):
    defaults = dict(face='Box.top')
    defaults.update(kwargs)
    return ThruPlacement(**defaults)


def _edit(source=PART, placement=None):
    placement = placement or _place()
    got = apply_placement(source, placement)
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


class TestTheCallLandsInTheFile:

    def test_it_writes_thru_on_the_dimension(self):
        got = _edit()
        assert (
            "part.named_face('Box.top').dimension("
            "DimensionKind.DIAMETRAL, 8.0 * mm, "
            "thru=True)"
        ) in got.text.replace('\n', '')
        assert 'Marked Box.top THRU' in got.summary

    def test_it_sits_on_the_existing_call(self):
        got = _edit()
        dim = got.text.index('.dimension(')
        flag = got.text.index('thru=True')
        assert dim < flag

    def test_it_keeps_a_present_at_chain(self):
        source = PART.replace(
            '8.0 * mm)',
            '8.0 * mm).present_at((35.0 * mm, 10.0 * mm, 15.0 * mm))',
        )
        got = _edit(source)
        assert (
            '8.0 * mm, thru=True)'
            '.present_at((35.0 * mm, 10.0 * mm, 15.0 * mm))'
        ) in got.text.replace('\n', '')

    def test_a_trailing_comma_does_not_double(self):
        source = PART.replace(
            '8.0 * mm)',
            '8.0 * mm,)',
        )
        got = _edit(source)
        assert got.text.count('thru=True') == 1
        assert ',,' not in got.text

    def test_a_later_dimension_on_the_same_face_is_the_one_marked(self):
        source = PART + (
            "part.named_face('Box.top').dimension("
            "DimensionKind.DIAMETER, 9.0 * mm)\n"
        )
        got = _edit(source)
        later = got.text.index('DimensionKind.DIAMETER, 9.0 * mm')
        flag = got.text.index('thru=True')
        assert later < flag
        assert got.text.count('thru=True') == 1

    def test_it_accepts_through_line_diameter(self):
        source = PART.replace(
            'DimensionKind.DIAMETRAL, 8.0 * mm',
            'DimensionKind.DIAMETER, 8.0 * mm',
        )
        got = _edit(source)
        assert 'DimensionKind.DIAMETER, 8.0 * mm, thru=True)' in got.text

    def test_kind_keyword_is_still_diametral(self):
        source = PART.replace(
            'DimensionKind.DIAMETRAL, 8.0 * mm)',
            '8.0 * mm, kind=DimensionKind.DIAMETRAL)',
        )
        got = _edit(source)
        assert 'thru=True)' in got.text

    def test_it_composes_with_plus_minus(self):
        source = PART.replace(
            '8.0 * mm)',
            '8.0 * mm, plus_minus=0.1 * mm)',
        )
        got = _edit(source)
        assert 'plus_minus=0.1 * mm, thru=True)' in got.text

    def test_it_composes_with_places(self):
        source = PART.replace(
            '8.0 * mm)',
            '8.0 * mm, places=4)',
        )
        got = _edit(source)
        assert 'places=4, thru=True)' in got.text

    def test_it_composes_with_statistical(self):
        source = PART.replace(
            '8.0 * mm)',
            '8.0 * mm, plus_minus=0.1 * mm, statistical=True)',
        )
        got = _edit(source)
        assert 'statistical=True, thru=True)' in got.text

    def test_it_composes_with_basic(self):
        source = PART.replace(
            '8.0 * mm)',
            '8.0 * mm, basic=True)',
        )
        got = _edit(source)
        assert 'basic=True, thru=True)' in got.text

    def test_it_composes_with_not_to_scale(self):
        source = PART.replace(
            '8.0 * mm)',
            '8.0 * mm, not_to_scale=True)',
        )
        got = _edit(source)
        assert 'not_to_scale=True, thru=True)' in got.text

    def test_it_composes_with_arc_length(self):
        source = PART.replace(
            '8.0 * mm)',
            '8.0 * mm, arc_length=True)',
        )
        got = _edit(source)
        assert 'arc_length=True, thru=True)' in got.text

    def test_it_composes_with_reference(self):
        source = PART.replace(
            '8.0 * mm)',
            '8.0 * mm, reference=True)',
        )
        got = _edit(source)
        assert 'reference=True, thru=True)' in got.text


class TestTheCallText:

    def test_the_examples_flag(self):
        assert flag_text() == 'thru=True'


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

    def test_already_thru(self):
        first = _edit()
        got = apply_placement(first.text, _place())
        assert isinstance(got, Refusal)
        assert 'already has a thru' in str(got)

    def test_spherical_is_refused(self):
        """#898 wrote spherical=True. S⌀ / SR is not THRU."""
        source = PART.replace(
            '8.0 * mm)',
            '8.0 * mm, spherical=True)',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'already has a spherical' in str(got)
        assert 'thru=True' not in source

    def test_square_is_refused(self):
        """#909 wrote square=True. □ is not THRU."""
        source = PART.replace(
            '8.0 * mm)',
            '8.0 * mm, square=True)',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'already has a square' in str(got)
        assert 'thru=True' not in source

    def test_depth_is_refused(self):
        """#914 wrote depth=True. ↧ is not THRU."""
        source = PART.replace(
            '8.0 * mm)',
            '8.0 * mm, depth=True)',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'already has a deep' in str(got)
        assert 'thru=True' not in source

    def test_controlled_radius_is_refused(self):
        source = PART.replace(
            '8.0 * mm)',
            '8.0 * mm, controlled_radius=True)',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'already has a controlled-radius' in str(got)
        assert 'thru=True' not in source

    def test_counterbore_is_refused(self):
        """#921 wrote counterbore=True. ⌴ is not THRU."""
        source = PART.replace(
            '8.0 * mm)',
            '8.0 * mm, counterbore=True)',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'already has a counterbore' in str(got)
        assert 'thru=True' not in source

    def test_countersink_is_refused(self):
        """#928 wrote countersink=True. ⌵ is not THRU."""
        source = PART.replace(
            '8.0 * mm)',
            '8.0 * mm, countersink=True)',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'already has a countersink' in str(got)
        assert 'thru=True' not in source

    def test_spotface_is_refused(self):
        """#934 wrote spotface=True. SF is not THRU."""
        source = PART.replace(
            '8.0 * mm)',
            '8.0 * mm, spotface=True)',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'already has a spotface' in str(got)
        assert 'thru=True' not in source

    def test_taper_is_refused(self):
        """#941 wrote taper=True. ⌲ is not THRU."""
        source = PART.replace(
            '8.0 * mm)',
            '8.0 * mm, taper=True)',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'already has a taper' in str(got)
        assert 'thru=True' not in source

    def test_slope_is_refused(self):
        """#948 wrote slope=True. ⌓ is not THRU."""
        source = PART.replace(
            '8.0 * mm)',
            '8.0 * mm, slope=True)',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'already has a slope' in str(got)
        assert 'thru=True' not in source

    def test_chamfer_is_refused(self):
        """#952 wrote chamfer=True. × 45° is not THRU."""
        source = PART.replace(
            '8.0 * mm)',
            '8.0 * mm, chamfer=True)',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'already has a chamfer' in str(got)
        assert 'thru=True' not in source

    def test_linear_is_refused(self):
        source = PART.replace(
            'DimensionKind.DIAMETRAL, 8.0 * mm',
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom'",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'linear' in str(got)

    def test_radial_is_refused(self):
        source = PART.replace(
            'DimensionKind.DIAMETRAL, 8.0 * mm',
            'DimensionKind.RADIAL, 4.5 * mm',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'radial' in str(got)

    def test_angular_is_refused(self):
        source = PART.replace(
            'DimensionKind.DIAMETRAL, 8.0 * mm',
            'DimensionKind.ANGULAR, 90.0',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'angular' in str(got)

    def test_hole_is_refused(self):
        source = PART.replace(
            'DimensionKind.DIAMETRAL, 8.0 * mm',
            'DimensionKind.HOLE, 9.0 * mm',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'hole' in str(got)

    def test_ordinate_string_kind_is_refused(self):
        source = PART.replace(
            'DimensionKind.DIAMETRAL, 8.0 * mm',
            "'ORDINATE', 10.0 * mm",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'ordinate' in str(got)

    def test_baseline_is_refused(self):
        source = PART.replace(
            'DimensionKind.DIAMETRAL, 8.0 * mm',
            "DimensionKind.BASELINE, 8.0 * mm, to='Box.bottom'",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'baseline' in str(got)

    def test_chain_is_refused(self):
        source = PART.replace(
            'DimensionKind.DIAMETRAL, 8.0 * mm',
            "DimensionKind.CHAIN, 8.0 * mm, to='Box.bottom'",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'chain' in str(got)

    def test_origin_is_refused(self):
        source = PART.replace(
            'DimensionKind.DIAMETRAL, 8.0 * mm',
            'DimensionKind.ORIGIN, 0.0 * mm',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'origin' in str(got)

    def test_radial_kind_keyword_is_refused(self):
        source = PART.replace(
            'DimensionKind.DIAMETRAL, 8.0 * mm)',
            '4.5 * mm, kind=DimensionKind.RADIAL)',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'radial' in str(got)

    def test_missing_kind_is_refused(self):
        source = PART.replace(
            'DimensionKind.DIAMETRAL, 8.0 * mm)',
            '8.0 * mm)',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'no diameter' in str(got)

    def test_thru_false_is_not_already_marked(self):
        source = PART.replace(
            '8.0 * mm)',
            '8.0 * mm, thru=False)',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, SourceEdit)
        assert 'thru=True' in got.text

    def test_spherical_false_is_not_already_spherical(self):
        source = PART.replace(
            '8.0 * mm)',
            '8.0 * mm, spherical=False)',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, SourceEdit)
        assert 'thru=True' in got.text

    def test_square_false_is_not_already_square(self):
        source = PART.replace(
            '8.0 * mm)',
            '8.0 * mm, square=False)',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, SourceEdit)
        assert 'thru=True' in got.text

    def test_depth_false_is_not_already_deep(self):
        source = PART.replace(
            '8.0 * mm)',
            '8.0 * mm, depth=False)',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, SourceEdit)
        assert 'thru=True' in got.text

    def test_controlled_radius_false_is_not_already_cr(self):
        source = PART.replace(
            '8.0 * mm)',
            '8.0 * mm, controlled_radius=False)',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, SourceEdit)
        assert 'thru=True' in got.text

    def test_counterbore_false_is_not_already_cb(self):
        source = PART.replace(
            '8.0 * mm)',
            '8.0 * mm, counterbore=False)',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, SourceEdit)
        assert 'thru=True' in got.text

    def test_countersink_false_is_not_already_cs(self):
        source = PART.replace(
            '8.0 * mm)',
            '8.0 * mm, countersink=False)',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, SourceEdit)
        assert 'thru=True' in got.text

    def test_spotface_false_is_not_already_sf(self):
        source = PART.replace(
            '8.0 * mm)',
            '8.0 * mm, spotface=False)',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, SourceEdit)
        assert 'thru=True' in got.text

    def test_taper_false_is_not_already_tp(self):
        source = PART.replace(
            '8.0 * mm)',
            '8.0 * mm, taper=False)',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, SourceEdit)
        assert 'thru=True' in got.text

    def test_slope_false_is_not_already_slo(self):
        source = PART.replace(
            '8.0 * mm)',
            '8.0 * mm, slope=False)',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, SourceEdit)
        assert 'thru=True' in got.text

    def test_chamfer_false_is_not_already_chf(self):
        source = PART.replace(
            '8.0 * mm)',
            '8.0 * mm, chamfer=False)',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, SourceEdit)
        assert 'thru=True' in got.text

    def test_another_face_is_left_alone(self):
        got = apply_placement(PART, _place(face='Box.bottom'))
        assert isinstance(got, Refusal)
        assert 'Box.bottom' in str(got)
        assert 'no dimension' in str(got)
