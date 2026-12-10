"""
tests/test_ui_alias_emit.py
===========================
Writing ``part.rename_face`` into the .kenforma source.

The viewport is an editor for the file, so the test of Name this
face is what the file says afterwards. Pure Python — no Qt,
no OpenCASCADE.
"""

from __future__ import annotations

import ast

from kenforma.ui.alias_emit import apply_placement, call_text
from kenforma.ui.alias_place import (
    DUPLICATE_ALIAS, AliasPlacement, duplicate_alias_message,
)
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
    defaults = dict(face='Box.top', alias='BoxTop')
    defaults.update(kwargs)
    return AliasPlacement(**defaults)


def _edit(source=PART, placement=None):
    placement = placement or _place()
    got = apply_placement(source, placement)
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


class TestTheCallLandsInTheFile:

    def test_it_writes_rename_face_on_the_face(self):
        got = _edit()
        assert "part.rename_face('Box.top', 'BoxTop')" in got.text
        assert 'Named Box.top BoxTop' in got.summary

    def test_it_sits_after_the_last_feature(self):
        got = _edit()
        assert got.text.index('part.extrude') < got.text.index(
            'rename_face(')

    def test_a_second_face_follows_the_first(self):
        first = _edit()
        second = _edit(first.text, _place(face='Box.bottom', alias='BoxBottom'))
        assert second.text.count('rename_face(') == 2
        assert second.text.index('Box.top') < second.text.index('Box.bottom')

    def test_a_bare_part_still_gets_the_call(self):
        got = _edit(EMPTY, _place())
        assert 'rename_face(' in got.text
        assert got.text.index('part = Part') < got.text.index('rename_face(')


class TestTheCallText:

    def test_the_examples_form(self):
        assert call_text('part', _place()) == (
            "part.rename_face('Box.top', 'BoxTop')")

    def test_a_renamed_part_variable(self):
        assert call_text('body', _place(alias='seat')) == (
            "body.rename_face('Box.top', 'seat')")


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

    def test_already_named(self):
        first = _edit()
        got = apply_placement(first.text, _place(alias='seat'))
        assert isinstance(got, Refusal)
        assert 'already has a rename_face' in str(got)

    def test_the_named_face_rename_spelling_still_counts(self):
        source = PART + "part.named_face('Box.top').rename('seat')\n"
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'already has a rename_face' in str(got)

    def test_an_alias_already_written_on_another_face(self):
        first = _edit()
        got = apply_placement(first.text, _place(face='Box.bottom'))
        assert isinstance(got, Refusal)
        assert str(got) == DUPLICATE_ALIAS.format(
            alias='BoxTop', owner='Box.top')
        assert str(got) == duplicate_alias_message('BoxTop', 'Box.top')
        assert 'clear that rename_face first' in str(got)
