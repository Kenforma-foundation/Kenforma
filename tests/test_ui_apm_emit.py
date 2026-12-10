"""
tests/test_ui_apm_emit.py
========================
Writing ``plus=`` / ``minus=`` onto the last
``.dimension`` so an asymmetric PlusMinus band
can be authored.

The viewport is an editor for the file, so the test of
Mark as asymmetric plus/minus is what the file says
afterwards. Pure Python — no Qt, no OpenCASCADE.
"""

from __future__ import annotations

import ast

from kenforma.ui.apm_emit import (
    apply_placement, flag_text, last_dimension_hint,
)
from kenforma.ui.apm_place import AsymPlusMinusPlacement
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

FURNITURE = '''\
from kenforma.units import mm
from kenforma.drawing.annotation import Characteristic, ToleranceZone
from kenforma.geometry.dimension import DimensionKind
from kenforma.part import Part

part = Part(name='box')
part.named_face('Box.top').as_datum('A')
part.named_face('Box.top').datum_target(1)
part.named_face('Box.top').tolerance(
    Characteristic.FLATNESS,
    ToleranceZone(0.05),
)
part.named_face('Box.top').dimension(
    DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom',
    between=True, between_from='A', between_to='B',
    continuous_feature=True, all_around=True, all_over=True,
    typical=True, equally_spaced=True, places=4,
    envelope=True, free_state=True, projected=True,
    independency=True, tangent_plane=True)
'''


def _place(**kwargs):
    defaults = dict(face='Box.top')
    defaults.update(kwargs)
    return AsymPlusMinusPlacement(**defaults)


def _edit(source=PART, placement=None):
    placement = placement or _place()
    got = apply_placement(source, placement)
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


class TestTheCallLandsInTheFile:

    def test_it_writes_plus_and_minus_on_the_dimension(self):
        got = _edit()
        assert (
            "part.named_face('Box.top').dimension("
            "DimensionKind.LINEAR, 10.0 * mm, "
            "to='Box.bottom', plus=0.1 * mm, minus=0.05 * mm)"
        ) in got.text.replace('\n', '')
        assert 'Marked Box.top +0.1 / -0.05' in got.summary

    def test_it_writes_the_asked_amounts(self):
        got = _edit(placement=_place(plus=0.2, minus=0.04))
        assert 'plus=0.2 * mm, minus=0.04 * mm)' in got.text
        assert 'Marked Box.top +0.2 / -0.04' in got.summary

    def test_it_sits_on_the_existing_call(self):
        got = _edit()
        dim = got.text.index('.dimension(')
        flag = got.text.index('plus=0.1 * mm, minus=0.05 * mm')
        assert dim < flag

    def test_it_keeps_a_present_at_chain(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom').present_at((35.0 * mm, 10.0 * mm, 15.0 * mm))",
        )
        got = _edit(source)
        assert (
            "to='Box.bottom', plus=0.1 * mm, minus=0.05 * mm)"
            '.present_at((35.0 * mm, 10.0 * mm, 15.0 * mm))'
        ) in got.text.replace('\n', '')

    def test_a_trailing_comma_does_not_double(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom',)",
        )
        got = _edit(source)
        assert got.text.count('plus=0.1 * mm') == 1
        assert got.text.count('minus=0.05 * mm') == 1
        assert ',,' not in got.text

    def test_a_later_dimension_on_the_same_face_is_the_one_marked(self):
        source = PART + (
            "part.named_face('Box.top').dimension("
            "DimensionKind.LINEAR, 12.0 * mm, to='Box.bottom')\n"
        )
        got = _edit(source)
        later = got.text.index("DimensionKind.LINEAR, 12.0 * mm")
        flag = got.text.index('plus=0.1 * mm, minus=0.05 * mm')
        assert later < flag
        assert got.text.count('plus=') == 1
        assert got.text.count('minus=') == 1

    def test_it_accepts_radial(self):
        source = PART.replace(
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom'",
            'DimensionKind.RADIAL, 4.5 * mm',
        )
        got = _edit(source)
        assert (
            'DimensionKind.RADIAL, 4.5 * mm, '
            'plus=0.1 * mm, minus=0.05 * mm)'
            in got.text
        )

    def test_it_accepts_diameter(self):
        source = PART.replace(
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom'",
            'DimensionKind.DIAMETER, 8.0 * mm',
        )
        got = _edit(source)
        assert (
            'DimensionKind.DIAMETER, 8.0 * mm, '
            'plus=0.1 * mm, minus=0.05 * mm)'
            in got.text
        )

    def test_it_accepts_diametral(self):
        source = PART.replace(
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom'",
            'DimensionKind.DIAMETRAL, 8.0 * mm',
        )
        got = _edit(source)
        assert (
            'DimensionKind.DIAMETRAL, 8.0 * mm, '
            'plus=0.1 * mm, minus=0.05 * mm)'
            in got.text
        )

    def test_it_accepts_angular(self):
        source = PART.replace(
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom'",
            'DimensionKind.ANGULAR, 90.0',
        )
        got = _edit(source)
        assert (
            'DimensionKind.ANGULAR, 90.0, '
            'plus=0.1 * mm, minus=0.05 * mm)'
            in got.text
        )

    def test_kind_keyword_is_still_linear(self):
        source = PART.replace(
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom')",
            "10.0 * mm, to='Box.bottom', kind=DimensionKind.LINEAR)",
        )
        got = _edit(source)
        assert 'plus=0.1 * mm, minus=0.05 * mm)' in got.text

    def test_it_composes_with_places(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', places=4)",
        )
        got = _edit(source)
        assert 'places=4, plus=0.1 * mm, minus=0.05 * mm)' in got.text

    def test_it_composes_with_not_to_scale(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', not_to_scale=True)",
        )
        got = _edit(source)
        assert 'not_to_scale=True, plus=0.1 * mm, minus=0.05 * mm)' in got.text

    def test_it_composes_with_arrows_outside(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', arrows_outside=True)",
        )
        got = _edit(source)
        assert (
            'arrows_outside=True, plus=0.1 * mm, minus=0.05 * mm)'
            in got.text
        )

    def test_it_composes_with_limit(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', limit=True)",
        )
        got = _edit(source)
        assert 'limit=True, plus=0.1 * mm, minus=0.05 * mm)' in got.text

    def test_it_composes_with_statistical(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', statistical=True)",
        )
        got = _edit(source)
        assert (
            'statistical=True, plus=0.1 * mm, minus=0.05 * mm)'
            in got.text
        )

    def test_zero_is_allowed(self):
        got = _edit(placement=_place(plus=0.0, minus=0.0))
        assert 'plus=0 * mm, minus=0 * mm)' in got.text


class TestTheCallText:

    def test_the_examples_flag(self):
        assert flag_text() == 'plus=0.1 * mm, minus=0.05 * mm'
        assert flag_text(0.2, 0.04) == 'plus=0.2 * mm, minus=0.04 * mm'


class TestHint:

    def test_it_reads_a_size(self):
        hint = last_dimension_hint(PART, 'Box.top')
        assert hint.kind == 'LINEAR'
        assert hint.has_plus_minus is False
        assert hint.suitable is True

    def test_empty_source_has_no_hint(self):
        hint = last_dimension_hint(EMPTY, 'Box.top')
        assert hint.kind == ''
        assert hint.has_plus_minus is False
        assert hint.suitable is False

    def test_already_marked_is_not_suitable(self):
        first = _edit()
        hint = last_dimension_hint(first.text, 'Box.top')
        assert hint.has_plus_minus is True
        assert hint.suitable is False

    def test_plus_minus_none_is_still_suitable(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', plus_minus=None)",
        )
        hint = last_dimension_hint(source, 'Box.top')
        assert hint.has_plus_minus is False
        assert hint.suitable is True


class TestCompose:

    def test_it_composes_with_size_furniture_on_the_same_face(self):
        got = _edit(FURNITURE)
        assert 'plus=0.1 * mm, minus=0.05 * mm' in got.text
        assert 'envelope=True' in got.text
        assert 'free_state=True' in got.text
        assert 'projected=True' in got.text
        assert 'independency=True' in got.text
        assert 'tangent_plane=True' in got.text
        assert 'between_from=' in got.text
        assert 'continuous_feature=True' in got.text
        assert 'all_around=True' in got.text
        assert 'all_over=True' in got.text
        assert 'typical=True' in got.text
        assert 'equally_spaced=True' in got.text
        assert got.text.count(".as_datum('A')") == 1
        assert got.text.count('.datum_target(1)') == 1
        assert got.text.count('.tolerance(') == 1

    def test_it_does_not_rewrite_the_nominal(self):
        got = _edit()
        assert '10.0 * mm' in got.text
        assert got.text.count('DimensionKind.LINEAR') == 1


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
        assert 'Declare a dimension' in str(got)

    def test_already_has_an_asymmetric_band(self):
        first = _edit()
        got = apply_placement(first.text, _place(plus=0.2, minus=0.04))
        assert isinstance(got, Refusal)
        assert 'already has a plus-minus' in str(got)

    def test_plus_minus_none_is_not_already_marked(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', plus_minus=None)",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, SourceEdit)
        assert 'plus=0.1 * mm, minus=0.05 * mm' in got.text

    def test_bilateral_plus_minus_counts_as_a_band(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', plus_minus=0.1 * mm)",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'already has a plus-minus' in str(got)

    def test_plus_alone_counts_as_a_band(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', plus=0.2 * mm)",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'already has a plus-minus' in str(got)

    def test_minus_alone_counts_as_a_band(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', minus=0.05 * mm)",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'already has a plus-minus' in str(got)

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

    def test_maximum_is_refused(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', maximum=True)",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'maximum' in str(got)

    def test_minimum_is_refused(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', minimum=True)",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'minimum' in str(got)

    def test_another_face_is_left_alone(self):
        got = apply_placement(PART, _place(face='Box.bottom'))
        assert isinstance(got, Refusal)
        assert 'Box.bottom' in str(got)
        assert 'no dimension' in str(got)
