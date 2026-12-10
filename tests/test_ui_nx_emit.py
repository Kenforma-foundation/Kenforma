"""
tests/test_ui_nx_emit.py
========================
Writing ``places=N`` into the .kenforma source.

The viewport is an editor for the file, so the test of
Mark as nX is what the file says afterwards. Pure
Python — no Qt, no OpenCASCADE.
"""

from __future__ import annotations

import ast

from kenforma.ui.nx_emit import apply_placement, flag_text
from kenforma.ui.nx_place import NxPlacement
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
    return NxPlacement(**defaults)


def _edit(source=PART, placement=None):
    placement = placement or _place()
    got = apply_placement(source, placement)
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


class TestTheCallLandsInTheFile:

    def test_it_writes_places_on_the_dimension(self):
        got = _edit()
        assert (
            "part.named_face('Box.top').dimension("
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom', "
            "places=2)"
        ) in got.text.replace('\n', '')
        assert 'Marked Box.top 2X' in got.summary

    def test_it_writes_the_asked_count(self):
        got = _edit(placement=_place(places=4))
        assert 'places=4)' in got.text
        assert 'Marked Box.top 4X' in got.summary

    def test_it_sits_on_the_existing_call(self):
        got = _edit()
        dim = got.text.index('.dimension(')
        flag = got.text.index('places=2')
        assert dim < flag

    def test_it_keeps_a_present_at_chain(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom').present_at((35.0 * mm, 10.0 * mm, 15.0 * mm))",
        )
        got = _edit(source)
        assert (
            "to='Box.bottom', places=2)"
            ".present_at((35.0 * mm, 10.0 * mm, 15.0 * mm))"
        ) in got.text.replace('\n', '')

    def test_a_trailing_comma_does_not_double(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom',)",
        )
        got = _edit(source)
        assert got.text.count('places=2') == 1
        assert ',,' not in got.text

    def test_a_later_dimension_on_the_same_face_is_the_one_marked(self):
        source = PART + (
            "part.named_face('Box.top').dimension("
            "DimensionKind.DIAMETRAL, 8.0 * mm)\n"
        )
        got = _edit(source)
        diam = got.text.index('DimensionKind.DIAMETRAL')
        flag = got.text.index('places=2')
        assert diam < flag
        assert got.text.count('places=2') == 1

    def test_it_composes_with_a_plus_minus_band(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', plus_minus=0.1 * mm)",
        )
        got = _edit(source)
        assert 'plus_minus=0.1 * mm, places=2)' in got.text

    def test_it_composes_with_maximum(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', maximum=True)",
        )
        got = _edit(source, _place(places=4))
        assert 'maximum=True, places=4)' in got.text

    def test_it_composes_with_not_to_scale(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', not_to_scale=True)",
        )
        got = _edit(source)
        assert 'not_to_scale=True, places=2)' in got.text


class TestTheCallText:

    def test_the_examples_flag(self):
        assert flag_text() == 'places=2'
        assert flag_text(4) == 'places=4'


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

    def test_already_places(self):
        first = _edit(placement=_place(places=4))
        got = apply_placement(first.text, _place(places=6))
        assert isinstance(got, Refusal)
        assert 'already has a places count' in str(got)

    def test_another_face_is_left_alone(self):
        got = apply_placement(PART, _place(face='Box.bottom'))
        assert isinstance(got, Refusal)
        assert 'Box.bottom' in str(got)
        assert 'no dimension' in str(got)
