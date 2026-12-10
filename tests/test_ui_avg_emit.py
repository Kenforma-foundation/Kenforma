"""
tests/test_ui_avg_emit.py
========================
Writing ``average=True`` onto the last ``.dimension``
so a Y14.5 average size or location can be authored.

The viewport is an editor for the file, so the test of
Mark as average is what the file says afterwards.
Pure Python — no Qt, no OpenCASCADE.
"""

from __future__ import annotations

import ast

from kenforma.ui.avg_emit import (
    apply_placement, flag_text, last_dimension_hint,
)
from kenforma.ui.avg_place import AveragePlacement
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
part.named_face('Box.top').tolerance(
    Characteristic.POSITION,
    ToleranceZone(0.5, diametral=True),
    datums=('A', 'B', 'C'),
    translation=True,
)
part.named_face('Box.top').dimension(
    DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom',
    typical=True, places=4)
'''


def _place(**kwargs):
    defaults = dict(face='Box.top')
    defaults.update(kwargs)
    return AveragePlacement(**defaults)


def _edit(source=PART, placement=None):
    placement = placement or _place()
    got = apply_placement(source, placement)
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


class TestTheCallLandsInTheFile:

    def test_it_writes_average_on_the_dimension(self):
        got = _edit()
        assert (
            "part.named_face('Box.top').dimension("
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom', "
            "average=True)"
        ) in got.text.replace('\n', '')
        assert 'Marked Box.top average' in got.summary

    def test_it_sits_on_the_existing_call(self):
        got = _edit()
        dim = got.text.index('.dimension(')
        flag = got.text.index('average=True')
        assert dim < flag

    def test_it_does_not_write_on_a_tolerance(self):
        got = _edit(FURNITURE)
        assert got.text.count('average=True') == 1
        assert got.text.index('.dimension(') < got.text.index(
            'average=True')
        assert got.text.index('.tolerance(') < got.text.index('.dimension(')

    def test_it_keeps_a_present_at_chain(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom').present_at((35.0 * mm, 10.0 * mm, 15.0 * mm))",
        )
        got = _edit(source)
        assert (
            "to='Box.bottom', average=True)"
            ".present_at((35.0 * mm, 10.0 * mm, 15.0 * mm))"
        ) in got.text.replace('\n', '')

    def test_a_trailing_comma_does_not_double(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom',)",
        )
        got = _edit(source)
        assert got.text.count('average=True') == 1
        assert ',,' not in got.text

    def test_a_later_dimension_on_the_same_face_is_the_one_marked(self):
        source = PART + (
            "part.named_face('Box.top').dimension("
            "DimensionKind.DIAMETRAL, 8.0 * mm)\n"
        )
        got = _edit(source)
        diam = got.text.index('DimensionKind.DIAMETRAL')
        flag = got.text.index('average=True')
        assert diam < flag
        assert got.text.count('average=True') == 1

    def test_it_composes_with_typical_and_places(self):
        got = _edit(FURNITURE)
        assert 'average=True' in got.text
        assert 'typical=True' in got.text
        assert 'places=4' in got.text
        assert 'translation=True' in got.text
        assert got.text.count(".as_datum('A')") == 1
        assert got.text.count('.tolerance(') == 1

    def test_it_composes_with_derived(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', derived=True)",
        )
        got = _edit(source)
        assert 'derived=True' in got.text
        assert 'average=True' in got.text

    def test_it_composes_with_unit_basis(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', unit_basis=True)",
        )
        got = _edit(source)
        assert 'unit_basis=True' in got.text
        assert 'average=True' in got.text


class TestTheCallText:

    def test_the_examples_flag(self):
        assert flag_text() == 'average=True'


class TestHint:

    def test_it_reads_a_dimension(self):
        hint = last_dimension_hint(PART, 'Box.top')
        assert hint.kind == 'LINEAR'
        assert hint.has_average is False
        assert hint.suitable is True

    def test_empty_source_has_no_hint(self):
        hint = last_dimension_hint(EMPTY, 'Box.top')
        assert hint.kind == ''
        assert hint.has_average is False
        assert hint.suitable is False

    def test_already_average_is_not_suitable(self):
        first = _edit()
        hint = last_dimension_hint(first.text, 'Box.top')
        assert hint.has_average is True
        assert hint.suitable is False

    def test_an_angle_is_not_suitable(self):
        source = PART.replace(
            'DimensionKind.LINEAR, 10.0 * mm, to=\'Box.bottom\'',
            'DimensionKind.ANGULAR, 90.0',
        )
        hint = last_dimension_hint(source, 'Box.top')
        assert hint.kind == 'ANGULAR'
        assert hint.suitable is False

    def test_a_tolerance_only_face_has_no_hint(self):
        source = '''\
from kenforma.drawing.annotation import Characteristic, ToleranceZone
from kenforma.part import Part

part = Part(name='box')
part.named_face('Box.top').tolerance(
    Characteristic.FLATNESS,
    ToleranceZone(0.05),
)
'''
        hint = last_dimension_hint(source, 'Box.top')
        assert hint.kind == ''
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

    def test_no_dimension_on_the_face(self):
        got = apply_placement(EMPTY, _place())
        assert isinstance(got, Refusal)
        assert 'no dimension' in str(got)
        assert 'Declare a dimension' in str(got)

    def test_a_tolerance_only_face_is_refused(self):
        source = '''\
from kenforma.drawing.annotation import Characteristic, ToleranceZone
from kenforma.part import Part

part = Part(name='box')
part.named_face('Box.top').tolerance(
    Characteristic.FLATNESS,
    ToleranceZone(0.05),
)
'''
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'no dimension' in str(got)

    def test_already_average(self):
        first = _edit()
        got = apply_placement(first.text, _place())
        assert isinstance(got, Refusal)
        assert 'already has an average' in str(got)

    def test_average_false_is_not_already_marked(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', average=False)",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, SourceEdit)
        assert 'average=True' in got.text

    def test_reference_is_refused(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', reference=True)",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'reference' in str(got)

    def test_an_angle_is_refused(self):
        source = PART.replace(
            'DimensionKind.LINEAR, 10.0 * mm, to=\'Box.bottom\'',
            'DimensionKind.ANGULAR, 90.0',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'angular' in str(got).lower()

    def test_another_face_is_left_alone(self):
        got = apply_placement(PART, _place(face='Box.bottom'))
        assert isinstance(got, Refusal)
        assert 'Box.bottom' in str(got)
        assert 'no dimension' in str(got)
