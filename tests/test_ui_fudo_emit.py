"""
tests/test_ui_fudo_emit.py
=========================
Writing ``unequally_disposed_offset=`` onto the last
``.tolerance`` so FCF/tolerance unequally disposed
offset can be authored.

The viewport is an editor for the file, so the test of
Mark as FCF unequally disposed offset is what the file
says afterwards. Pure Python — no Qt, no OpenCASCADE.
"""

from __future__ import annotations

import ast

from kenforma.ui.fudo_emit import (
    apply_placement, flag_text, last_tolerance_hint,
)
from kenforma.ui.fudo_place import FcfUnequallyDisposedOffsetPlacement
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
    tangent_plane=True,
    translation=True,
    unequally_disposed=True,
)
part.named_face('Box.top').dimension(
    DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom',
    unequally_disposed_offset=0.2 * mm)
'''


def _place(**kwargs):
    defaults = dict(face='Box.top')
    defaults.update(kwargs)
    return FcfUnequallyDisposedOffsetPlacement(**defaults)


def _edit(source=PART, placement=None):
    placement = placement or _place()
    got = apply_placement(source, placement)
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


class TestTheCallLandsInTheFile:

    def test_it_writes_the_offset_on_the_tolerance(self):
        got = _edit()
        assert 'unequally_disposed_offset=0.1 * mm' in got.text
        assert '.tolerance(' in got.text
        assert 'Marked Box.top \u24CA 0.1' in got.summary

    def test_it_writes_the_asked_amount(self):
        got = _edit(placement=_place(offset=0.2))
        assert 'unequally_disposed_offset=0.2 * mm' in got.text
        assert 'Marked Box.top \u24CA 0.2' in got.summary

    def test_it_sits_on_the_existing_call(self):
        got = _edit()
        tol = got.text.index('.tolerance(')
        flag = got.text.index('unequally_disposed_offset=0.1 * mm')
        assert tol < flag

    def test_it_does_not_write_on_a_dimension(self):
        got = _edit()
        assert got.text.count('unequally_disposed_offset=') == 1
        assert got.text.index('.tolerance(') < got.text.index(
            'unequally_disposed_offset=')
        assert '.dimension(' not in got.text

    def test_it_keeps_a_present_at_chain(self):
        source = PART.replace(
            "    datums=('A', 'B', 'C'),\n)",
            "    datums=('A', 'B', 'C'),\n"
            ").present_at((35.0 * mm, 10.0 * mm, 15.0 * mm))",
        )
        got = _edit(source)
        flat = got.text.replace('\n', '')
        assert 'unequally_disposed_offset=0.1 * mm' in flat
        assert '.present_at((35.0 * mm, 10.0 * mm, 15.0 * mm))' in flat

    def test_a_trailing_comma_does_not_double(self):
        got = _edit()
        assert got.text.count('unequally_disposed_offset=0.1 * mm') == 1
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
        flag = got.text.index('unequally_disposed_offset=0.1 * mm')
        assert later < flag
        assert got.text.count('unequally_disposed_offset=') == 1

    def test_it_accepts_flatness(self):
        source = PART.replace(
            'Characteristic.POSITION',
            'Characteristic.FLATNESS',
        ).replace(
            'ToleranceZone(0.5, diametral=True),\n    datums=(\'A\', \'B\', \'C\'),',
            'ToleranceZone(0.05),',
        )
        got = _edit(source)
        assert 'unequally_disposed_offset=0.1 * mm' in got.text
        assert 'FLATNESS' in got.text

    def test_it_composes_with_datums_and_composite(self):
        got = _edit(FURNITURE)
        assert 'unequally_disposed_offset=0.1 * mm' in got.text
        assert 'composite=ToleranceZone(0.1, diametral=True)' in got.text
        assert "composite_datums=('A',)" in got.text
        assert 'tangent_plane=True' in got.text
        assert 'translation=True' in got.text
        assert 'unequally_disposed=True' in got.text
        assert got.text.count(".as_datum('A')") == 1
        assert got.text.count('.datum_target(1)') == 1
        assert got.text.count('.dimension(') == 1

    def test_it_leaves_a_dimension_offset_alone(self):
        got = _edit(FURNITURE)
        assert got.text.count('unequally_disposed_offset=') == 2
        assert 'unequally_disposed_offset=0.2 * mm' in got.text
        assert 'unequally_disposed_offset=0.1 * mm' in got.text

    def test_it_composes_with_glyph_only_fcf_unequally_disposed(self):
        """#1160 leftover: the bool is already there; this writes the amount."""
        source = PART.replace(
            "    datums=('A', 'B', 'C'),\n)",
            "    datums=('A', 'B', 'C'),\n    unequally_disposed=True,\n)",
        )
        got = _edit(source)
        assert 'unequally_disposed=True' in got.text
        assert 'unequally_disposed_offset=0.1 * mm' in got.text

    def test_zero_is_allowed(self):
        got = _edit(placement=_place(offset=0.0))
        assert 'unequally_disposed_offset=0 * mm' in got.text


class TestTheCallText:

    def test_the_examples_flag(self):
        assert flag_text() == 'unequally_disposed_offset=0.1 * mm'
        assert flag_text(0.2) == 'unequally_disposed_offset=0.2 * mm'


class TestHint:

    def test_it_reads_a_tolerance(self):
        hint = last_tolerance_hint(PART, 'Box.top')
        assert hint.characteristic == 'POSITION'
        assert hint.has_unequally_disposed_offset is False
        assert hint.suitable is True

    def test_empty_source_has_no_hint(self):
        hint = last_tolerance_hint(EMPTY, 'Box.top')
        assert hint.characteristic == ''
        assert hint.has_unequally_disposed_offset is False
        assert hint.suitable is False

    def test_already_offset_is_not_suitable(self):
        first = _edit()
        hint = last_tolerance_hint(first.text, 'Box.top')
        assert hint.has_unequally_disposed_offset is True
        assert hint.suitable is False

    def test_glyph_only_is_still_suitable(self):
        source = PART.replace(
            "    datums=('A', 'B', 'C'),\n)",
            "    datums=('A', 'B', 'C'),\n    unequally_disposed=True,\n)",
        )
        hint = last_tolerance_hint(source, 'Box.top')
        assert hint.has_unequally_disposed_offset is False
        assert hint.suitable is True

    def test_a_dimension_only_face_has_no_hint(self):
        source = '''\
from kenforma.geometry.dimension import DimensionKind
from kenforma.part import Part
from kenforma.units import mm

part = Part(name='box')
part.named_face('Box.top').dimension(
    DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom',
    unequally_disposed_offset=0.1 * mm)
'''
        hint = last_tolerance_hint(source, 'Box.top')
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

    def test_already_has_an_offset(self):
        first = _edit()
        got = apply_placement(first.text, _place(offset=0.2))
        assert isinstance(got, Refusal)
        assert 'already has an FCF unequally disposed offset' in str(got)

    def test_offset_none_is_not_already_marked(self):
        source = PART.replace(
            "    datums=('A', 'B', 'C'),\n)",
            "    datums=('A', 'B', 'C'),\n"
            "    unequally_disposed_offset=None,\n)",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, SourceEdit)
        assert 'unequally_disposed_offset=0.1 * mm' in got.text

    def test_another_face_is_left_alone(self):
        got = apply_placement(PART, _place(face='Box.bottom'))
        assert isinstance(got, Refusal)
        assert 'Box.bottom' in str(got)
        assert 'no tolerance' in str(got)
