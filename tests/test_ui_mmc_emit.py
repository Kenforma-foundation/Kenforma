"""
tests/test_ui_mmc_emit.py
========================
Writing ``modifier=Modifier.MMC`` / ``Modifier.LMC``
onto the last FCF ``ToleranceZone`` so a Y14.5 MMC
or LMC material condition can be authored.

The viewport is an editor for the file, so the test of
Mark as MMC / LMC is what the file says afterwards.
Pure Python — no Qt, no OpenCASCADE.
"""

from __future__ import annotations

import ast

from kenforma.ui.mmc_emit import (
    apply_placement, flag_text, last_zone_hint,
)
from kenforma.ui.mmc_place import MmcPlacement
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit


PART = '''\
from kenforma.units import mm
from kenforma.drawing.annotation import Characteristic, ToleranceZone
from kenforma.part import Part

THICK = 10.0 * mm

part = Part(name='box')
Box = part.extrude(profile, depth=THICK, name='Box')
part.named_face('Box.top').tolerance(
    Characteristic.POSITION,
    ToleranceZone(0.5, diametral=True),
    datums=('A', 'B', 'C'),
)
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
    Characteristic.POSITION,
    ToleranceZone(0.5, diametral=True),
    datums=('A', 'B', 'C'),
    composite=ToleranceZone(0.1, diametral=True),
    composite_datums=('A',),
    translation=True,
)
part.named_face('Box.top').dimension(
    DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom',
    average=True)
'''


def _place(**kwargs):
    defaults = dict(face='Box.top')
    defaults.update(kwargs)
    return MmcPlacement(**defaults)


def _edit(source=PART, placement=None):
    placement = placement or _place()
    got = apply_placement(source, placement)
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


class TestTheCallLandsInTheFile:

    def test_it_writes_mmc_on_the_zone(self):
        got = _edit()
        assert 'modifier=Modifier.MMC' in got.text
        assert 'ToleranceZone(0.5, diametral=True, modifier=Modifier.MMC)' in (
            got.text.replace('\n', ''))
        assert 'Marked Box.top MMC' in got.summary

    def test_it_writes_lmc_when_asked(self):
        got = _edit(placement=_place(kind='LMC'))
        assert 'modifier=Modifier.LMC' in got.text
        assert 'modifier=Modifier.MMC' not in got.text
        assert 'Marked Box.top LMC' in got.summary

    def test_it_sits_on_the_existing_zone(self):
        got = _edit()
        zone = got.text.index('ToleranceZone(')
        flag = got.text.index('modifier=Modifier.MMC')
        assert zone < flag
        closer = got.text.index(')', zone)
        assert flag < closer

    def test_it_does_not_write_on_a_dimension(self):
        got = _edit(FURNITURE)
        assert got.text.count('modifier=Modifier.MMC') == 1
        assert got.text.index('ToleranceZone(') < got.text.index(
            'modifier=Modifier.MMC')
        assert got.text.index('.dimension(') > got.text.index(
            'modifier=Modifier.MMC')

    def test_it_does_not_write_on_the_composite_zone(self):
        got = _edit(FURNITURE)
        primary = got.text.index('ToleranceZone(0.5, diametral=True')
        flag = got.text.index('modifier=Modifier.MMC')
        composite = got.text.index('composite=ToleranceZone(0.1, diametral=True)')
        assert primary < flag < composite

    def test_it_keeps_a_present_at_chain(self):
        source = PART.replace(
            "    datums=('A', 'B', 'C'),\n)",
            "    datums=('A', 'B', 'C'),\n"
            ").present_at((35.0 * mm, 10.0 * mm, 15.0 * mm))",
        )
        got = _edit(source)
        flat = got.text.replace('\n', '')
        assert 'modifier=Modifier.MMC' in flat
        assert '.present_at((35.0 * mm, 10.0 * mm, 15.0 * mm))' in flat

    def test_a_trailing_comma_does_not_double(self):
        source = PART.replace(
            'ToleranceZone(0.5, diametral=True)',
            'ToleranceZone(0.5, diametral=True,)',
        )
        got = _edit(source)
        assert got.text.count('modifier=Modifier.MMC') == 1
        assert ',,' not in got.text

    def test_a_later_tolerance_on_the_same_face_is_the_one_marked(self):
        source = PART + (
            "part.named_face('Box.top').tolerance(\n"
            "    Characteristic.PERPENDICULARITY,\n"
            "    ToleranceZone(0.2),\n"
            "    datums=('A',),\n"
            ")\n"
        )
        got = _edit(source)
        later = got.text.index('Characteristic.PERPENDICULARITY')
        flag = got.text.index('modifier=Modifier.MMC')
        assert later < flag
        assert got.text.count('modifier=Modifier.MMC') == 1

    def test_it_accepts_flatness(self):
        source = PART.replace(
            'Characteristic.POSITION',
            'Characteristic.FLATNESS',
        ).replace(
            "ToleranceZone(0.5, diametral=True),\n    datums=('A', 'B', 'C'),",
            'ToleranceZone(0.05),',
        )
        got = _edit(source)
        assert 'modifier=Modifier.MMC' in got.text
        assert 'FLATNESS' in got.text

    def test_it_composes_with_datums_and_composite(self):
        got = _edit(FURNITURE)
        assert 'modifier=Modifier.MMC' in got.text
        assert 'composite=ToleranceZone(0.1, diametral=True)' in got.text
        assert "composite_datums=('A',)" in got.text
        assert 'translation=True' in got.text
        assert got.text.count(".as_datum('A')") == 1
        assert got.text.count('.datum_target(1)') == 1
        assert got.text.count('.dimension(') == 1
        assert 'average=True' in got.text

    def test_it_imports_modifier_when_missing(self):
        got = _edit()
        assert 'Modifier' in got.text
        assert 'from kenforma.drawing.annotation import' in got.text

    def test_it_replaces_explicit_rfs(self):
        source = PART.replace(
            'ToleranceZone(0.5, diametral=True)',
            'ToleranceZone(0.5, diametral=True, modifier=Modifier.RFS)',
        )
        got = _edit(source)
        assert 'modifier=Modifier.MMC' in got.text
        assert 'modifier=Modifier.RFS' not in got.text
        assert got.text.count('modifier=') == 1


class TestTheCallText:

    def test_the_examples_flag(self):
        assert flag_text() == 'modifier=Modifier.MMC'
        assert flag_text('LMC') == 'modifier=Modifier.LMC'
        assert flag_text('l') == 'modifier=Modifier.LMC'


class TestHint:

    def test_it_reads_a_zone(self):
        hint = last_zone_hint(PART, 'Box.top')
        assert hint.characteristic == 'POSITION'
        assert hint.modifier == ''
        assert hint.suitable is True

    def test_empty_source_has_no_hint(self):
        hint = last_zone_hint(EMPTY, 'Box.top')
        assert hint.characteristic == ''
        assert hint.modifier == ''
        assert hint.suitable is False

    def test_already_mmc_is_not_suitable(self):
        first = _edit()
        hint = last_zone_hint(first.text, 'Box.top')
        assert hint.modifier == 'MMC'
        assert hint.suitable is False

    def test_a_dimension_only_face_has_no_hint(self):
        source = '''\
from kenforma.geometry.dimension import DimensionKind
from kenforma.part import Part
from kenforma.units import mm

part = Part(name='box')
part.named_face('Box.top').dimension(
    DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom')
'''
        hint = last_zone_hint(source, 'Box.top')
        assert hint.characteristic == ''
        assert hint.suitable is False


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

    def test_no_tolerance_on_the_face(self):
        got = apply_placement(EMPTY, _place())
        assert isinstance(got, Refusal)
        assert 'no tolerance' in str(got)
        assert 'Declare a tolerance' in str(got)

    def test_a_dimension_only_face_is_refused(self):
        source = '''\
from kenforma.geometry.dimension import DimensionKind
from kenforma.part import Part
from kenforma.units import mm

part = Part(name='box')
part.named_face('Box.top').dimension(
    DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom')
'''
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'no tolerance' in str(got)

    def test_already_mmc(self):
        first = _edit()
        got = apply_placement(first.text, _place())
        assert isinstance(got, Refusal)
        assert 'already has an MMC' in str(got)

    def test_already_lmc_refuses_mmc(self):
        first = _edit(placement=_place(kind='LMC'))
        got = apply_placement(first.text, _place())
        assert isinstance(got, Refusal)
        assert 'already has an LMC' in str(got)

    def test_a_named_zone_is_refused(self):
        source = '''\
from kenforma.drawing.annotation import Characteristic, ToleranceZone
from kenforma.part import Part

part = Part(name='box')
zone = ToleranceZone(0.05)
part.named_face('Box.top').tolerance(Characteristic.FLATNESS, zone)
'''
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'no FCF zone' in str(got)

    def test_another_face_is_left_alone(self):
        got = apply_placement(PART, _place(face='Box.bottom'))
        assert isinstance(got, Refusal)
        assert 'Box.bottom' in str(got)
        assert 'no tolerance' in str(got)
