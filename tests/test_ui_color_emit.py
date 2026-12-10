"""
tests/test_ui_color_emit.py
===========================
Writing ``part.named_face(...).set_color`` into the .kenforma source.

The viewport is an editor for the file, so the test of Paint this
face is what the file says afterwards. Pure Python — no Qt,
no OpenCASCADE.
"""

from __future__ import annotations

import ast

from kenforma.ui.color_emit import apply_placement, call_text
from kenforma.ui.color_place import ColorPlacement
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
    defaults = dict(face='Box.top', hex='#3366cc')
    defaults.update(kwargs)
    return ColorPlacement(**defaults)


def _edit(source=PART, placement=None):
    placement = placement or _place()
    got = apply_placement(source, placement)
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


class TestTheCallLandsInTheFile:

    def test_it_writes_set_color_on_the_face(self):
        got = _edit()
        assert "part.named_face('Box.top').set_color('#3366cc')" in got.text
        assert 'Painted Box.top #3366cc' in got.summary

    def test_it_sits_after_the_last_feature(self):
        got = _edit()
        assert got.text.index('part.extrude') < got.text.index('.set_color(')

    def test_a_second_face_follows_the_first(self):
        first = _edit()
        second = _edit(first.text, _place(face='Box.bottom', hex='#cc3333'))
        assert second.text.count('.set_color(') == 2
        assert second.text.index('Box.top') < second.text.index('Box.bottom')

    def test_a_bare_part_still_gets_the_call(self):
        got = _edit(EMPTY, _place())
        assert '.set_color(' in got.text
        assert got.text.index('part = Part') < got.text.index('.set_color(')


class TestTheCallText:

    def test_the_hex_form(self):
        assert call_text('part', _place()) == (
            "part.named_face('Box.top').set_color('#3366cc')")

    def test_a_renamed_part_variable(self):
        assert call_text('body', _place(hex='#00ff00')) == (
            "body.named_face('Box.top').set_color('#00ff00')")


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

    def test_already_painted(self):
        first = _edit()
        got = apply_placement(first.text, _place(hex='#ff0000'))
        assert isinstance(got, Refusal)
        assert 'already painted' in str(got)

    def test_a_tuple_spelling_still_counts(self):
        source = PART + "part.named_face('Box.top').set_color((1.0, 0.0, 0.0))\n"
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'already painted' in str(got)
