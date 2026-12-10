"""
tests/test_ui_msz_emit.py
========================
Writing ``mmc=True`` / ``lmc=True`` onto the last
``.dimension`` so a Y14.5 MMC (Ⓜ) / LMC (Ⓛ)
size note can be authored.

The viewport is an editor for the file, so the test of
Mark as MMC / LMC size is what the file says afterwards.
Pure Python — no Qt, no OpenCASCADE.
"""

from __future__ import annotations

import ast

from kenforma.ui.msz_emit import (
    apply_placement, flag_text, last_dimension_hint,
)
from kenforma.ui.msz_place import MmcSizePlacement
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
    independency=True, tangent_plane=True, diametral=True)
'''


def _place(**kwargs):
    defaults = dict(face='Box.top')
    defaults.update(kwargs)
    return MmcSizePlacement(**defaults)


def _edit(source=PART, placement=None):
    placement = placement or _place()
    got = apply_placement(source, placement)
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


class TestTheCallLandsInTheFile:

    def test_it_writes_mmc_on_the_dimension(self):
        got = _edit()
        assert (
            "part.named_face('Box.top').dimension("
            "DimensionKind.LINEAR, 10.0 * mm, "
            "to='Box.bottom', mmc=True)"
        ) in got.text.replace('\n', '')
        assert 'Marked Box.top MMC size' in got.summary

    def test_it_writes_lmc_when_asked(self):
        got = _edit(placement=_place(kind='LMC'))
        assert 'lmc=True' in got.text
        assert 'mmc=True' not in got.text
        assert 'Marked Box.top LMC size' in got.summary

    def test_it_sits_on_the_existing_call(self):
        got = _edit()
        dim = got.text.index('.dimension(')
        flag = got.text.index('mmc=True')
        assert dim < flag

    def test_it_keeps_a_present_at_chain(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom').present_at((35.0 * mm, 10.0 * mm, 15.0 * mm))",
        )
        got = _edit(source)
        assert (
            "to='Box.bottom', mmc=True)"
            '.present_at((35.0 * mm, 10.0 * mm, 15.0 * mm))'
        ) in got.text.replace('\n', '')

    def test_a_trailing_comma_does_not_double(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom',)",
        )
        got = _edit(source)
        assert got.text.count('mmc=True') == 1
        assert ',,' not in got.text

    def test_a_later_dimension_on_the_same_face_is_the_one_marked(self):
        source = PART + (
            "part.named_face('Box.top').dimension("
            "DimensionKind.LINEAR, 12.0 * mm, to='Box.bottom')\n"
        )
        got = _edit(source)
        later = got.text.index("DimensionKind.LINEAR, 12.0 * mm")
        flag = got.text.index('mmc=True')
        assert later < flag
        assert got.text.count('mmc=True') == 1

    def test_it_accepts_radial(self):
        source = PART.replace(
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom'",
            'DimensionKind.RADIAL, 4.5 * mm',
        )
        got = _edit(source)
        assert 'DimensionKind.RADIAL, 4.5 * mm, mmc=True)' in got.text

    def test_it_accepts_diameter(self):
        source = PART.replace(
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom'",
            'DimensionKind.DIAMETER, 8.0 * mm',
        )
        got = _edit(source)
        assert 'DimensionKind.DIAMETER, 8.0 * mm, mmc=True)' in got.text

    def test_it_accepts_diametral_kind(self):
        source = PART.replace(
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom'",
            'DimensionKind.DIAMETRAL, 8.0 * mm',
        )
        got = _edit(source)
        assert 'DimensionKind.DIAMETRAL, 8.0 * mm, mmc=True)' in got.text

    def test_it_accepts_angular(self):
        source = PART.replace(
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom'",
            'DimensionKind.ANGULAR, 90.0',
        )
        got = _edit(source)
        assert 'DimensionKind.ANGULAR, 90.0, mmc=True)' in got.text

    def test_kind_keyword_is_still_linear(self):
        source = PART.replace(
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom')",
            "10.0 * mm, to='Box.bottom', kind=DimensionKind.LINEAR)",
        )
        got = _edit(source)
        assert 'kind=DimensionKind.LINEAR, mmc=True)' in got.text

    def test_it_composes_with_places(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', places=4)",
        )
        got = _edit(source)
        assert 'places=4, mmc=True)' in got.text

    def test_it_composes_with_plus_minus(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', plus_minus=0.1 * mm)",
        )
        got = _edit(source)
        assert 'plus_minus=0.1 * mm, mmc=True)' in got.text

    def test_it_composes_with_asymmetric_plus_minus(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', plus=0.1 * mm, minus=0.05 * mm)",
        )
        got = _edit(source)
        assert 'minus=0.05 * mm, mmc=True)' in got.text

    def test_it_composes_with_diametral_size(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', diametral=True)",
        )
        got = _edit(source)
        assert 'diametral=True, mmc=True)' in got.text

    def test_it_composes_with_arrows_outside(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', arrows_outside=True)",
        )
        got = _edit(source)
        assert 'arrows_outside=True, mmc=True)' in got.text

    def test_it_replaces_explicit_false(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', mmc=False)",
        )
        got = _edit(source)
        assert 'mmc=True' in got.text
        assert 'mmc=False' not in got.text
        assert got.text.count('mmc=') == 1


class TestTheCallText:

    def test_the_examples_flag(self):
        assert flag_text() == 'mmc=True'
        assert flag_text('LMC') == 'lmc=True'


class TestHint:

    def test_it_reads_a_size(self):
        hint = last_dimension_hint(PART, 'Box.top')
        assert hint.kind == 'LINEAR'
        assert hint.has_mmc is False
        assert hint.has_lmc is False
        assert hint.is_size_or_angle is True
        assert hint.suitable is True

    def test_empty_source_has_no_hint(self):
        hint = last_dimension_hint(EMPTY, 'Box.top')
        assert hint.kind == ''
        assert hint.has_mmc is False
        assert hint.suitable is False

    def test_already_marked_is_not_suitable(self):
        first = _edit()
        hint = last_dimension_hint(first.text, 'Box.top')
        assert hint.has_mmc is True
        assert hint.suitable is False

    def test_an_ordinate_is_not_suitable(self):
        source = PART.replace(
            'DimensionKind.LINEAR',
            'DimensionKind.ORDINATE',
        )
        hint = last_dimension_hint(source, 'Box.top')
        assert hint.kind == 'ORDINATE'
        assert hint.is_size_or_angle is False
        assert hint.suitable is False

    def test_a_tolerance_only_face_has_no_hint(self):
        source = '''\
from kenforma.drawing.annotation import Characteristic, ToleranceZone, Modifier
from kenforma.part import Part

part = Part(name='box')
part.named_face('Box.top').tolerance(
    Characteristic.POSITION,
    ToleranceZone(0.5, modifier=Modifier.MMC),
)
'''
        hint = last_dimension_hint(source, 'Box.top')
        assert hint.kind == ''
        assert hint.suitable is False


class TestCompose:

    def test_it_composes_with_size_furniture_on_the_same_face(self):
        got = _edit(FURNITURE)
        assert 'mmc=True' in got.text
        assert 'envelope=True' in got.text
        assert 'free_state=True' in got.text
        assert 'projected=True' in got.text
        assert 'independency=True' in got.text
        assert 'tangent_plane=True' in got.text
        assert 'diametral=True' in got.text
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

    def test_it_does_not_touch_an_fcf_zone(self):
        source = '''\
from kenforma.units import mm
from kenforma.drawing.annotation import Characteristic, ToleranceZone
from kenforma.geometry.dimension import DimensionKind
from kenforma.part import Part

part = Part(name='box')
part.named_face('Box.top').tolerance(
    Characteristic.POSITION,
    ToleranceZone(0.5),
)
part.named_face('Box.top').dimension(
    DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom')
'''
        got = _edit(source)
        assert got.text.count('mmc=True') == 1
        assert 'ToleranceZone(0.5)' in got.text
        assert "to='Box.bottom', mmc=True)" in got.text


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

    def test_a_tolerance_only_face_is_refused(self):
        source = '''\
from kenforma.drawing.annotation import Characteristic, ToleranceZone, Modifier
from kenforma.part import Part

part = Part(name='box')
part.named_face('Box.top').tolerance(
    Characteristic.POSITION,
    ToleranceZone(0.5, modifier=Modifier.MMC),
)
'''
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'no dimension' in str(got)

    def test_already_has_mmc_size(self):
        first = _edit()
        got = apply_placement(first.text, _place())
        assert isinstance(got, Refusal)
        assert 'already has a MMC size' in str(got)

    def test_already_has_lmc_refuses_mmc(self):
        first = _edit(placement=_place(kind='LMC'))
        got = apply_placement(first.text, _place(kind='MMC'))
        assert isinstance(got, Refusal)
        assert 'already has a LMC size' in str(got)

    def test_ordinate_is_refused(self):
        source = PART.replace(
            'DimensionKind.LINEAR',
            'DimensionKind.ORDINATE',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'ordinate' in str(got)

    def test_baseline_is_refused(self):
        source = PART.replace(
            'DimensionKind.LINEAR',
            'DimensionKind.BASELINE',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'baseline' in str(got)

    def test_chain_is_refused(self):
        source = PART.replace(
            'DimensionKind.LINEAR',
            'DimensionKind.CHAIN',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'chain' in str(got)

    def test_origin_is_refused(self):
        source = PART.replace(
            'DimensionKind.LINEAR',
            'DimensionKind.ORIGIN',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'origin' in str(got)

    def test_hole_is_refused(self):
        source = PART.replace(
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom'",
            'DimensionKind.HOLE, 8.0 * mm',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'hole' in str(got)

    def test_another_face_is_left_alone(self):
        got = apply_placement(PART, _place(face='Box.bottom'))
        assert isinstance(got, Refusal)
        assert 'Box.bottom' in str(got)
        assert 'no dimension' in str(got)
