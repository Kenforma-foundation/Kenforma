"""
tests/test_ui_nts_emit.py
=========================
Writing ``not_to_scale=True`` into the .kenforma source.

The viewport is an editor for the file, so the test of Mark as
not to scale is what the file says afterwards. Pure Python —
no Qt, no OpenCASCADE.
"""

from __future__ import annotations

import ast

from kenforma.ui.nts_emit import apply_placement, flag_text
from kenforma.ui.nts_place import NtsPlacement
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
    return NtsPlacement(**defaults)


def _edit(source=PART, placement=None):
    placement = placement or _place()
    got = apply_placement(source, placement)
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


class TestTheCallLandsInTheFile:

    def test_it_writes_not_to_scale_on_the_dimension(self):
        got = _edit()
        assert (
            "part.named_face('Box.top').dimension("
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom', "
            "not_to_scale=True)"
        ) in got.text.replace('\n', '')
        assert 'Marked Box.top not to scale' in got.summary

    def test_it_sits_on_the_existing_call(self):
        got = _edit()
        dim = got.text.index('.dimension(')
        flag = got.text.index('not_to_scale=True')
        assert dim < flag

    def test_it_keeps_a_present_at_chain(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom').present_at((35.0 * mm, 10.0 * mm, 15.0 * mm))",
        )
        got = _edit(source)
        assert (
            "to='Box.bottom', not_to_scale=True)"
            ".present_at((35.0 * mm, 10.0 * mm, 15.0 * mm))"
        ) in got.text.replace('\n', '')

    def test_it_keeps_a_plus_minus_band(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', plus_minus=0.1 * mm)",
        )
        got = _edit(source)
        assert 'plus_minus=0.1 * mm, not_to_scale=True)' in got.text

    def test_a_trailing_comma_does_not_double(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom',)",
        )
        got = _edit(source)
        assert got.text.count('not_to_scale=True') == 1
        assert ',,' not in got.text

    def test_a_later_dimension_on_the_same_face_is_the_one_marked(self):
        source = PART + (
            "part.named_face('Box.top').dimension("
            "DimensionKind.DIAMETRAL, 8.0 * mm)\n"
        )
        got = _edit(source)
        diam = got.text.index('DimensionKind.DIAMETRAL')
        flag = got.text.index('not_to_scale=True')
        assert diam < flag
        assert got.text.count('not_to_scale=True') == 1


class TestTheCallText:

    def test_the_examples_flag(self):
        assert flag_text() == 'not_to_scale=True'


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

    def test_already_not_to_scale(self):
        first = _edit()
        got = apply_placement(first.text, _place())
        assert isinstance(got, Refusal)
        assert 'already has a not_to_scale' in str(got)

    def test_basic_is_refused(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', basic=True)",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'basic' in str(got)

    def test_reference_is_refused(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', reference=True)",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'reference' in str(got)

    def test_limit_is_refused(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', plus_minus=0.1 * mm, limit=True)",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'limit' in str(got)

    def test_another_face_is_left_alone(self):
        got = apply_placement(PART, _place(face='Box.bottom'))
        assert isinstance(got, Refusal)
        assert 'Box.bottom' in str(got)
        assert 'no dimension' in str(got)
