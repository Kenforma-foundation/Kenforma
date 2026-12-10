"""
tests/test_ui_tolerance_emit.py
===============================
Writing ``part.named_face(...).tolerance`` into the .kenforma source.

The viewport is an editor for the file, so the test of Declare
tolerance is what the file says afterwards. Pure Python — no Qt,
no OpenCASCADE.
"""

from __future__ import annotations

import ast

from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit
from kenforma.ui.tolerance_emit import apply_placement, call_text
from kenforma.ui.tolerance_place import TolerancePlacement


PART = '''\
from kenforma.units import mm
from kenforma.part import Part

THICK = 10.0 * mm

part = Part(name='box')
Box = part.extrude(profile, depth=THICK, name='Box')
'''

EMPTY = '''\
from kenforma.part import Part

part = Part(name='bare')
'''


def _place(**kwargs):
    defaults = dict(face='Box.top', characteristic='FLATNESS', zone=0.05)
    defaults.update(kwargs)
    return TolerancePlacement(**defaults)


def _edit(source=PART, placement=None):
    placement = placement or _place()
    got = apply_placement(source, placement)
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


class TestTheCallLandsInTheFile:

    def test_it_writes_tolerance_on_the_face(self):
        got = _edit()
        assert "part.named_face('Box.top').tolerance(" in got.text
        assert 'Characteristic.FLATNESS' in got.text
        assert 'ToleranceZone(0.05)' in got.text
        assert 'Placed FLATNESS on Box.top' in got.summary

    def test_it_sits_after_the_last_feature(self):
        got = _edit()
        assert got.text.index('part.extrude') < got.text.index('.tolerance(')

    def test_it_merges_the_annotation_import(self):
        got = _edit()
        assert 'from kenforma.drawing.annotation import (' in got.text
        assert 'Characteristic' in got.text
        assert got.text.index('from kenforma.drawing.annotation') < (
            got.text.index('part = Part'))

    def test_a_second_characteristic_follows_the_first(self):
        first = _edit()
        second = _edit(first.text, _place(
            characteristic='STRAIGHTNESS', zone=0.02))
        assert second.text.count('.tolerance(') == 2
        assert second.text.index('FLATNESS') < second.text.index(
            'STRAIGHTNESS')

    def test_a_bare_part_still_gets_the_call(self):
        got = _edit(EMPTY, _place())
        assert '.tolerance(' in got.text
        assert got.text.index('part = Part') < got.text.index('.tolerance(')

    def test_position_writes_datums_and_diametral(self):
        got = _edit(placement=_place(
            face='Cut1.wall', characteristic='POSITION',
            zone=0.1, diametral=True, datums=('A', 'B', 'C')))
        assert 'Characteristic.POSITION' in got.text
        assert 'diametral=True' in got.text
        assert "datums=('A', 'B', 'C')" in got.text

    def test_modifier_stays_off(self):
        """RFS is the kernel default — do not write it."""
        got = _edit()
        assert 'modifier=' not in got.text


class TestTheCallText:

    def test_the_examples_form(self):
        assert call_text('part', _place()) == (
            "part.named_face('Box.top').tolerance(\n"
            "    Characteristic.FLATNESS,\n"
            "    ToleranceZone(0.05),\n"
            ")")

    def test_a_renamed_part_variable(self):
        assert call_text('body', _place(characteristic='CYLINDRICITY')) == (
            "body.named_face('Box.top').tolerance(\n"
            "    Characteristic.CYLINDRICITY,\n"
            "    ToleranceZone(0.05),\n"
            ")")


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

    def test_same_characteristic_already_on_the_face(self):
        first = _edit()
        got = apply_placement(first.text, _place())
        assert isinstance(got, Refusal)
        assert 'already carries FLATNESS' in str(got)
