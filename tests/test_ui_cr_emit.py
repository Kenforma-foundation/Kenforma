"""
tests/test_ui_cr_emit.py
========================
Writing ``controlled_radius=True`` into the .kenforma source.

The viewport is an editor for the file, so the test of
Mark as CR is what the file says afterwards. Pure
Python — no Qt, no OpenCASCADE.
"""

from __future__ import annotations

import ast

from kenforma.ui.cr_emit import apply_placement, flag_text
from kenforma.ui.cr_place import ControlledRadiusPlacement
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit


PART = '''\
from kenforma.units import mm
from kenforma.geometry.dimension import DimensionKind
from kenforma.part import Part

THICK = 10.0 * mm

part = Part(name='box')
Box = part.extrude(profile, depth=THICK, name='Box')
part.named_face('Box.top').dimension(DimensionKind.RADIAL, 4.5 * mm)
'''

EMPTY = '''\
from kenforma.part import Part

part = Part(name='bare')
'''


def _place(**kwargs):
    defaults = dict(face='Box.top')
    defaults.update(kwargs)
    return ControlledRadiusPlacement(**defaults)


def _edit(source=PART, placement=None):
    placement = placement or _place()
    got = apply_placement(source, placement)
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


class TestTheCallLandsInTheFile:

    def test_it_writes_controlled_radius_on_the_dimension(self):
        got = _edit()
        assert (
            "part.named_face('Box.top').dimension("
            "DimensionKind.RADIAL, 4.5 * mm, "
            "controlled_radius=True)"
        ) in got.text.replace('\n', '')
        assert 'Marked Box.top CR' in got.summary

    def test_it_sits_on_the_existing_call(self):
        got = _edit()
        dim = got.text.index('.dimension(')
        flag = got.text.index('controlled_radius=True')
        assert dim < flag

    def test_it_keeps_a_present_at_chain(self):
        source = PART.replace(
            '4.5 * mm)',
            '4.5 * mm).present_at((35.0 * mm, 10.0 * mm, 15.0 * mm))',
        )
        got = _edit(source)
        assert (
            '4.5 * mm, controlled_radius=True)'
            '.present_at((35.0 * mm, 10.0 * mm, 15.0 * mm))'
        ) in got.text.replace('\n', '')

    def test_a_trailing_comma_does_not_double(self):
        source = PART.replace(
            '4.5 * mm)',
            '4.5 * mm,)',
        )
        got = _edit(source)
        assert got.text.count('controlled_radius=True') == 1
        assert ',,' not in got.text

    def test_a_later_dimension_on_the_same_face_is_the_one_marked(self):
        source = PART + (
            "part.named_face('Box.top').dimension("
            "DimensionKind.RADIAL, 6.0 * mm)\n"
        )
        got = _edit(source)
        later = got.text.index('DimensionKind.RADIAL, 6.0 * mm')
        flag = got.text.index('controlled_radius=True')
        assert later < flag
        assert got.text.count('controlled_radius=True') == 1

    def test_kind_keyword_is_still_radial(self):
        source = PART.replace(
            'DimensionKind.RADIAL, 4.5 * mm)',
            '4.5 * mm, kind=DimensionKind.RADIAL)',
        )
        got = _edit(source)
        assert 'controlled_radius=True)' in got.text

    def test_it_composes_with_plus_minus(self):
        source = PART.replace(
            '4.5 * mm)',
            '4.5 * mm, plus_minus=0.1 * mm)',
        )
        got = _edit(source)
        assert 'plus_minus=0.1 * mm, controlled_radius=True)' in got.text

    def test_it_composes_with_places(self):
        source = PART.replace(
            '4.5 * mm)',
            '4.5 * mm, places=4)',
        )
        got = _edit(source)
        assert 'places=4, controlled_radius=True)' in got.text

    def test_it_composes_with_statistical(self):
        source = PART.replace(
            '4.5 * mm)',
            '4.5 * mm, plus_minus=0.1 * mm, statistical=True)',
        )
        got = _edit(source)
        assert 'statistical=True, controlled_radius=True)' in got.text

    def test_it_composes_with_basic(self):
        source = PART.replace(
            '4.5 * mm)',
            '4.5 * mm, basic=True)',
        )
        got = _edit(source)
        assert 'basic=True, controlled_radius=True)' in got.text

    def test_it_composes_with_not_to_scale(self):
        source = PART.replace(
            '4.5 * mm)',
            '4.5 * mm, not_to_scale=True)',
        )
        got = _edit(source)
        assert 'not_to_scale=True, controlled_radius=True)' in got.text

    def test_it_composes_with_arc_length(self):
        source = PART.replace(
            '4.5 * mm)',
            '4.5 * mm, arc_length=True)',
        )
        got = _edit(source)
        assert 'arc_length=True, controlled_radius=True)' in got.text


class TestTheCallText:

    def test_the_examples_flag(self):
        assert flag_text() == 'controlled_radius=True'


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

    def test_already_controlled_radius(self):
        first = _edit()
        got = apply_placement(first.text, _place())
        assert isinstance(got, Refusal)
        assert 'already has a controlled-radius' in str(got)

    def test_spherical_is_refused(self):
        source = PART.replace(
            '4.5 * mm)',
            '4.5 * mm, spherical=True)',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'already has a spherical' in str(got)
        assert 'controlled_radius=' not in source

    def test_diametral_is_refused(self):
        source = PART.replace(
            'DimensionKind.RADIAL, 4.5 * mm',
            'DimensionKind.DIAMETRAL, 9.0 * mm',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'diametral' in str(got)

    def test_through_line_diameter_is_refused(self):
        source = PART.replace(
            'DimensionKind.RADIAL, 4.5 * mm',
            'DimensionKind.DIAMETER, 9.0 * mm',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'diameter' in str(got)

    def test_linear_is_refused(self):
        source = PART.replace(
            'DimensionKind.RADIAL, 4.5 * mm',
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom'",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'linear' in str(got)

    def test_angular_is_refused(self):
        source = PART.replace(
            'DimensionKind.RADIAL, 4.5 * mm',
            'DimensionKind.ANGULAR, 90.0',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'angular' in str(got)

    def test_hole_is_refused(self):
        source = PART.replace(
            'DimensionKind.RADIAL, 4.5 * mm',
            'DimensionKind.HOLE, 9.0 * mm',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'hole' in str(got)

    def test_ordinate_string_kind_is_refused(self):
        source = PART.replace(
            'DimensionKind.RADIAL, 4.5 * mm',
            "'ORDINATE', 10.0 * mm",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'ordinate' in str(got)

    def test_diametral_kind_keyword_is_refused(self):
        source = PART.replace(
            'DimensionKind.RADIAL, 4.5 * mm)',
            '9.0 * mm, kind=DimensionKind.DIAMETRAL)',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'diametral' in str(got)

    def test_missing_kind_is_refused(self):
        source = PART.replace(
            'DimensionKind.RADIAL, 4.5 * mm)',
            '4.5 * mm)',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'no radius' in str(got)

    def test_controlled_radius_false_is_not_already_marked(self):
        source = PART.replace(
            '4.5 * mm)',
            '4.5 * mm, controlled_radius=False)',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, SourceEdit)
        assert 'controlled_radius=True' in got.text

    def test_spherical_false_is_not_already_spherical(self):
        source = PART.replace(
            '4.5 * mm)',
            '4.5 * mm, spherical=False)',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, SourceEdit)
        assert 'controlled_radius=True' in got.text

    def test_another_face_is_left_alone(self):
        got = apply_placement(PART, _place(face='Box.bottom'))
        assert isinstance(got, Refusal)
        assert 'Box.bottom' in str(got)
        assert 'no dimension' in str(got)
