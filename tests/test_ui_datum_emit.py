"""
tests/test_ui_datum_emit.py
==========================
Writing ``part.named_face(...).as_datum`` into the .kenforma source.

The viewport is an editor for the file, so the test of Mark as
datum is what the file says afterwards. Pure Python — no Qt,
no OpenCASCADE.
"""

from __future__ import annotations

import ast

from kenforma.ui.datum_emit import apply_placement, call_text, used_letters
from kenforma.ui.datum_place import DatumPlacement
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit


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
    defaults = dict(face='Box.top', letter='A')
    defaults.update(kwargs)
    return DatumPlacement(**defaults)


def _edit(source=PART, placement=None):
    placement = placement or _place()
    got = apply_placement(source, placement)
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


class TestTheCallLandsInTheFile:

    def test_it_writes_as_datum_on_the_face(self):
        got = _edit()
        assert "part.named_face('Box.top').as_datum('A')" in got.text
        assert 'Placed datum A on Box.top' in got.summary

    def test_it_sits_after_the_last_feature(self):
        got = _edit()
        assert got.text.index('part.extrude') < got.text.index('.as_datum(')

    def test_a_second_datum_follows_the_first(self):
        first = _edit()
        second = _edit(first.text, _place(face='Box.side_0', letter='B'))
        assert second.text.count('.as_datum(') == 2
        assert second.text.index("as_datum('A')") < second.text.index(
            "as_datum('B')")

    def test_a_bare_part_still_gets_the_call(self):
        got = _edit(EMPTY, _place())
        assert '.as_datum(' in got.text
        assert got.text.index('part = Part') < got.text.index('.as_datum(')

    def test_kind_stays_off(self):
        """The kernel derives plane / axis / point from the surface."""
        got = _edit()
        assert 'kind=' not in got.text.split('.as_datum(')[1]


class TestTheCallText:

    def test_the_examples_form(self):
        assert call_text('part', _place()) == (
            "part.named_face('Box.top').as_datum('A')")

    def test_a_renamed_part_variable(self):
        assert call_text('body', _place(letter='C')) == (
            "body.named_face('Box.top').as_datum('C')")


class TestUsedLetters:

    def test_empty_source_has_none(self):
        assert used_letters(PART) == ()

    def test_it_reads_declared_letters(self):
        first = _edit()
        assert used_letters(first.text) == ('A',)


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

    def test_a_letter_already_used(self):
        first = _edit()
        got = apply_placement(first.text, _place(face='Box.side_0', letter='A'))
        assert isinstance(got, Refusal)
        assert 'already on Box.top' in str(got)

    def test_a_face_already_marked(self):
        first = _edit()
        got = apply_placement(first.text, _place(face='Box.top', letter='B'))
        assert isinstance(got, Refusal)
        assert 'already datum A' in str(got)
