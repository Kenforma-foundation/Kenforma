"""
tests/test_ui_al_emit.py
========================
Writing ``arc_length=True`` into the .kenforma source.

The viewport is an editor for the file, so the test of
Mark as arc length is what the file says afterwards. Pure
Python — no Qt, no OpenCASCADE.
"""

from __future__ import annotations

import ast

from kenforma.ui.al_emit import apply_placement, flag_text
from kenforma.ui.al_place import ArcLengthPlacement
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit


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
    return ArcLengthPlacement(**defaults)


def _edit(source=PART, placement=None):
    placement = placement or _place()
    got = apply_placement(source, placement)
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


class TestTheCallLandsInTheFile:

    def test_it_writes_arc_length_on_the_dimension(self):
        got = _edit()
        assert (
            "part.named_face('Box.top').dimension("
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom', "
            "arc_length=True)"
        ) in got.text.replace('\n', '')
        assert 'Marked Box.top ARC' in got.summary

    def test_it_sits_on_the_existing_call(self):
        got = _edit()
        dim = got.text.index('.dimension(')
        flag = got.text.index('arc_length=True')
        assert dim < flag

    def test_it_keeps_a_present_at_chain(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom').present_at((35.0 * mm, 10.0 * mm, 15.0 * mm))",
        )
        got = _edit(source)
        assert (
            "to='Box.bottom', arc_length=True)"
            ".present_at((35.0 * mm, 10.0 * mm, 15.0 * mm))"
        ) in got.text.replace('\n', '')

    def test_a_trailing_comma_does_not_double(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom',)",
        )
        got = _edit(source)
        assert got.text.count('arc_length=True') == 1
        assert ',,' not in got.text

    def test_a_later_dimension_on_the_same_face_is_the_one_marked(self):
        source = PART + (
            "part.named_face('Box.top').dimension("
            "DimensionKind.DIAMETRAL, 8.0 * mm)\n"
        )
        got = _edit(source)
        diam = got.text.index('DimensionKind.DIAMETRAL')
        flag = got.text.index('arc_length=True')
        assert diam < flag
        assert got.text.count('arc_length=True') == 1

    def test_it_composes_with_plus_minus(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', plus_minus=0.1 * mm)",
        )
        got = _edit(source)
        assert 'plus_minus=0.1 * mm, arc_length=True)' in got.text

    def test_it_composes_with_places(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', places=4)",
        )
        got = _edit(source)
        assert 'places=4, arc_length=True)' in got.text

    def test_it_composes_with_statistical(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', plus_minus=0.1 * mm, statistical=True)",
        )
        got = _edit(source)
        assert 'statistical=True, arc_length=True)' in got.text

    def test_it_composes_with_basic(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', basic=True)",
        )
        got = _edit(source)
        assert 'basic=True, arc_length=True)' in got.text

    def test_it_composes_with_not_to_scale(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', not_to_scale=True)",
        )
        got = _edit(source)
        assert 'not_to_scale=True, arc_length=True)' in got.text

    def test_kind_keyword_is_still_linear(self):
        source = PART.replace(
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom')",
            "10.0 * mm, to='Box.bottom', kind=DimensionKind.LINEAR)",
        )
        got = _edit(source)
        assert 'arc_length=True)' in got.text


class TestTheCallText:

    def test_the_examples_flag(self):
        assert flag_text() == 'arc_length=True'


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

    def test_already_arc_length(self):
        first = _edit()
        got = apply_placement(first.text, _place())
        assert isinstance(got, Refusal)
        assert 'already has an arc-length' in str(got)

    def test_angular_is_refused(self):
        source = PART.replace(
            'DimensionKind.LINEAR, 10.0 * mm',
            'DimensionKind.ANGULAR, 90.0',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'angular' in str(got)

    def test_angular_string_kind_is_refused(self):
        source = PART.replace(
            'DimensionKind.LINEAR, 10.0 * mm',
            "'ANGULAR', 90.0",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'angular' in str(got)

    def test_angular_kind_keyword_is_refused(self):
        source = PART.replace(
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom')",
            "90.0, to='Box.bottom', kind=DimensionKind.ANGULAR)",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'angular' in str(got)

    def test_arc_length_false_is_not_already_marked(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', arc_length=False)",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, SourceEdit)
        assert 'arc_length=True' in got.text

    def test_another_face_is_left_alone(self):
        got = apply_placement(PART, _place(face='Box.bottom'))
        assert isinstance(got, Refusal)
        assert 'Box.bottom' in str(got)
        assert 'no dimension' in str(got)
