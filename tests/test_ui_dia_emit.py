"""
tests/test_ui_dia_emit.py
========================
Writing ``diametral=True`` onto the last FCF
``ToleranceZone`` so a Y14.5 diametral (⌀) zone
can be authored.

The viewport is an editor for the file, so the test of
Mark as diametral is what the file says afterwards.
Pure Python — no Qt, no OpenCASCADE.
"""

from __future__ import annotations

import ast

from kenforma.ui.dia_emit import (
    apply_placement, flag_text, last_zone_hint,
)
from kenforma.ui.dia_place import DiametralPlacement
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
    ToleranceZone(0.5),
    datums=('A', 'B', 'C'),
)
'''

EMPTY = '''\
from kenforma.part import Part

part = Part(name='bare')
'''

FURNITURE = '''\
from kenforma.units import mm
from kenforma.drawing.annotation import Characteristic, Modifier, ToleranceZone
from kenforma.geometry.dimension import DimensionKind
from kenforma.part import Part

part = Part(name='box')
part.named_face('Box.top').as_datum('A')
part.named_face('Box.top').datum_target(1)
part.named_face('Box.top').tolerance(
    Characteristic.POSITION,
    ToleranceZone(0.5, modifier=Modifier.MMC),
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
    return DiametralPlacement(**defaults)


def _edit(source=PART, placement=None):
    placement = placement or _place()
    got = apply_placement(source, placement)
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


class TestTheCallLandsInTheFile:

    def test_it_writes_diametral_on_the_zone(self):
        got = _edit()
        assert 'diametral=True' in got.text
        assert 'ToleranceZone(0.5, diametral=True)' in (
            got.text.replace('\n', ''))
        assert 'Marked Box.top diametral' in got.summary

    def test_it_sits_on_the_existing_zone(self):
        got = _edit()
        zone = got.text.index('ToleranceZone(')
        flag = got.text.index('diametral=True')
        assert zone < flag
        closer = got.text.index(')', zone)
        assert flag < closer

    def test_it_does_not_write_on_a_dimension(self):
        got = _edit(FURNITURE)
        assert got.text.count('diametral=True') == 2
        assert got.text.index('ToleranceZone(') < got.text.index(
            'diametral=True')
        assert got.text.index('.dimension(') > got.text.rindex(
            'diametral=True')

    def test_it_does_not_write_on_the_composite_zone(self):
        got = _edit(FURNITURE)
        primary = got.text.index('ToleranceZone(0.5, modifier=Modifier.MMC')
        flag = got.text.index('diametral=True')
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
        assert 'diametral=True' in flat
        assert '.present_at((35.0 * mm, 10.0 * mm, 15.0 * mm))' in flat

    def test_a_trailing_comma_does_not_double(self):
        source = PART.replace(
            'ToleranceZone(0.5)',
            'ToleranceZone(0.5,)',
        )
        got = _edit(source)
        assert got.text.count('diametral=True') == 1
        assert ',,' not in got.text

    def test_a_later_tolerance_on_the_same_face_is_the_one_marked(self):
        source = PART + (
            "part.named_face('Box.top').tolerance(\n"
            "    Characteristic.CONCENTRICITY,\n"
            "    ToleranceZone(0.2),\n"
            "    datums=('A',),\n"
            ")\n"
        )
        got = _edit(source)
        later = got.text.index('Characteristic.CONCENTRICITY')
        flag = got.text.index('diametral=True')
        assert later < flag
        assert got.text.count('diametral=True') == 1

    def test_it_accepts_straightness(self):
        source = PART.replace(
            'Characteristic.POSITION',
            'Characteristic.STRAIGHTNESS',
        ).replace(
            "ToleranceZone(0.5),\n    datums=('A', 'B', 'C'),",
            'ToleranceZone(0.05),',
        )
        got = _edit(source)
        assert 'diametral=True' in got.text
        assert 'STRAIGHTNESS' in got.text

    def test_it_composes_with_datums_and_mmc(self):
        got = _edit(FURNITURE)
        assert 'diametral=True' in got.text
        assert 'modifier=Modifier.MMC' in got.text
        assert 'composite=ToleranceZone(0.1, diametral=True)' in got.text
        assert "composite_datums=('A',)" in got.text
        assert 'translation=True' in got.text
        assert got.text.count(".as_datum('A')") == 1
        assert got.text.count('.datum_target(1)') == 1
        assert got.text.count('.dimension(') == 1
        assert 'average=True' in got.text

    def test_it_replaces_explicit_false(self):
        source = PART.replace(
            'ToleranceZone(0.5)',
            'ToleranceZone(0.5, diametral=False)',
        )
        got = _edit(source)
        assert 'diametral=True' in got.text
        assert 'diametral=False' not in got.text
        assert got.text.count('diametral=') == 1


class TestTheCallText:

    def test_the_examples_flag(self):
        assert flag_text() == 'diametral=True'


class TestHint:

    def test_it_reads_a_zone(self):
        hint = last_zone_hint(PART, 'Box.top')
        assert hint.characteristic == 'POSITION'
        assert hint.has_diametral is False
        assert hint.suitable is True

    def test_empty_source_has_no_hint(self):
        hint = last_zone_hint(EMPTY, 'Box.top')
        assert hint.characteristic == ''
        assert hint.has_diametral is False
        assert hint.suitable is False

    def test_already_diametral_is_not_suitable(self):
        first = _edit()
        hint = last_zone_hint(first.text, 'Box.top')
        assert hint.has_diametral is True
        assert hint.suitable is False

    def test_flatness_is_not_suitable(self):
        source = PART.replace(
            'Characteristic.POSITION',
            'Characteristic.FLATNESS',
        ).replace(
            "ToleranceZone(0.5),\n    datums=('A', 'B', 'C'),",
            'ToleranceZone(0.05),',
        )
        hint = last_zone_hint(source, 'Box.top')
        assert hint.characteristic == 'FLATNESS'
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

    def test_already_diametral(self):
        first = _edit()
        got = apply_placement(first.text, _place())
        assert isinstance(got, Refusal)
        assert 'already has a diametral' in str(got)

    def test_flatness_is_refused(self):
        source = PART.replace(
            'Characteristic.POSITION',
            'Characteristic.FLATNESS',
        ).replace(
            "ToleranceZone(0.5),\n    datums=('A', 'B', 'C'),",
            'ToleranceZone(0.05),',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'FLATNESS' in str(got)
        assert 'diametral=True' not in source

    def test_a_named_zone_is_refused(self):
        source = '''\
from kenforma.drawing.annotation import Characteristic, ToleranceZone
from kenforma.part import Part

part = Part(name='box')
zone = ToleranceZone(0.05)
part.named_face('Box.top').tolerance(Characteristic.POSITION, zone)
'''
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'no FCF zone' in str(got)

    def test_another_face_is_left_alone(self):
        got = apply_placement(PART, _place(face='Box.bottom'))
        assert isinstance(got, Refusal)
        assert 'Box.bottom' in str(got)
        assert 'no tolerance' in str(got)
