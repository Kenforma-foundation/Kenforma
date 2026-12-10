"""
tests/test_ui_lim_emit.py
========================
Writing ``limit=True`` into the .kenforma source.

The viewport is an editor for the file, so the test of
Mark as limit is what the file says afterwards. Pure
Python — no Qt, no OpenCASCADE.
"""

from __future__ import annotations

import ast

from kenforma.ui.lim_emit import apply_placement, flag_text
from kenforma.ui.lim_place import LimitPlacement
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit


PART = '''\
from kenforma.units import mm
from kenforma.geometry.dimension import DimensionKind
from kenforma.part import Part

THICK = 10.0 * mm

part = Part(name='box')
Box = part.extrude(profile, depth=THICK, name='Box')
part.named_face('Box.top').dimension(DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom', plus_minus=0.1 * mm)
'''

EMPTY = '''\
from kenforma.part import Part

part = Part(name='bare')
'''


def _place(**kwargs):
    defaults = dict(face='Box.top')
    defaults.update(kwargs)
    return LimitPlacement(**defaults)


def _edit(source=PART, placement=None):
    placement = placement or _place()
    got = apply_placement(source, placement)
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


class TestTheCallLandsInTheFile:

    def test_it_writes_limit_on_the_dimension(self):
        got = _edit()
        assert (
            "part.named_face('Box.top').dimension("
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom', "
            "plus_minus=0.1 * mm, limit=True)"
        ) in got.text.replace('\n', '')
        assert 'Marked Box.top limit' in got.summary

    def test_it_sits_on_the_existing_call(self):
        got = _edit()
        dim = got.text.index('.dimension(')
        flag = got.text.index('limit=True')
        assert dim < flag

    def test_it_keeps_a_present_at_chain(self):
        source = PART.replace(
            "plus_minus=0.1 * mm)",
            "plus_minus=0.1 * mm).present_at((35.0 * mm, 10.0 * mm, 15.0 * mm))",
        )
        got = _edit(source)
        assert (
            "plus_minus=0.1 * mm, limit=True)"
            ".present_at((35.0 * mm, 10.0 * mm, 15.0 * mm))"
        ) in got.text.replace('\n', '')

    def test_a_trailing_comma_does_not_double(self):
        source = PART.replace(
            "plus_minus=0.1 * mm)",
            "plus_minus=0.1 * mm,)",
        )
        got = _edit(source)
        assert got.text.count('limit=True') == 1
        assert ',,' not in got.text

    def test_a_later_dimension_on_the_same_face_is_the_one_marked(self):
        source = PART + (
            "part.named_face('Box.top').dimension("
            "DimensionKind.DIAMETRAL, 8.0 * mm, plus_minus=0.2 * mm)\n"
        )
        got = _edit(source)
        diam = got.text.index('DimensionKind.DIAMETRAL')
        flag = got.text.index('limit=True')
        assert diam < flag
        assert got.text.count('limit=True') == 1

    def test_it_composes_with_places(self):
        source = PART.replace(
            "plus_minus=0.1 * mm)",
            "plus_minus=0.1 * mm, places=4)",
        )
        got = _edit(source)
        assert 'places=4, limit=True)' in got.text

    def test_it_composes_with_statistical(self):
        source = PART.replace(
            "plus_minus=0.1 * mm)",
            "plus_minus=0.1 * mm, statistical=True)",
        )
        got = _edit(source)
        assert 'statistical=True, limit=True)' in got.text

    def test_it_composes_with_arrows_outside(self):
        source = PART.replace(
            "plus_minus=0.1 * mm)",
            "plus_minus=0.1 * mm, arrows_outside=True)",
        )
        got = _edit(source)
        assert 'arrows_outside=True, limit=True)' in got.text

    def test_plus_minus_asymmetric_counts_as_a_band(self):
        source = PART.replace(
            "plus_minus=0.1 * mm)",
            "plus=0.2 * mm, minus=0.1 * mm)",
        )
        got = _edit(source)
        assert 'minus=0.1 * mm, limit=True)' in got.text


class TestTheCallText:

    def test_the_examples_flag(self):
        assert flag_text() == 'limit=True'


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

    def test_already_limit(self):
        first = _edit()
        got = apply_placement(first.text, _place())
        assert isinstance(got, Refusal)
        assert 'already has a limit' in str(got)

    def test_a_nominal_without_a_band_is_refused(self):
        source = PART.replace(
            ", plus_minus=0.1 * mm)",
            ")",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'plus-minus' in str(got)

    def test_plus_minus_none_is_not_a_band(self):
        source = PART.replace(
            "plus_minus=0.1 * mm)",
            "plus_minus=None)",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'plus-minus' in str(got)

    def test_basic_is_refused(self):
        source = PART.replace(
            "plus_minus=0.1 * mm)",
            "plus_minus=0.1 * mm, basic=True)",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'basic' in str(got)

    def test_reference_is_refused(self):
        source = PART.replace(
            "plus_minus=0.1 * mm)",
            "plus_minus=0.1 * mm, reference=True)",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'reference' in str(got)

    def test_not_to_scale_is_refused(self):
        source = PART.replace(
            "plus_minus=0.1 * mm)",
            "plus_minus=0.1 * mm, not_to_scale=True)",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'not_to_scale' in str(got)

    def test_maximum_is_refused(self):
        source = PART.replace(
            "plus_minus=0.1 * mm)",
            "maximum=True)",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'plus-minus' in str(got) or 'maximum' in str(got)

    def test_minimum_is_refused(self):
        source = PART.replace(
            "plus_minus=0.1 * mm)",
            "minimum=True)",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'plus-minus' in str(got) or 'minimum' in str(got)

    def test_another_face_is_left_alone(self):
        got = apply_placement(PART, _place(face='Box.bottom'))
        assert isinstance(got, Refusal)
        assert 'Box.bottom' in str(got)
        assert 'no dimension' in str(got)
