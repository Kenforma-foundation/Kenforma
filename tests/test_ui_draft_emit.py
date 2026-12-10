"""
tests/test_ui_draft_emit.py
==========================
Writing ``part.draft`` into the .kenforma source.

The viewport is an editor for the file, so the test of Place
draft is what the file says afterwards. Pure Python — no Qt,
no OpenCASCADE.
"""

from __future__ import annotations

import ast

from kenforma.ui.draft_emit import apply_placement, call_text
from kenforma.ui.draft_place import DraftPlacement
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
    defaults = dict(face='Box.side_0', angle=2.0)
    defaults.update(kwargs)
    return DraftPlacement(**defaults)


def _edit(source=PART, placement=None):
    placement = placement or _place()
    got = apply_placement(source, placement)
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


class TestTheCallLandsInTheFile:

    def test_it_writes_part_draft_on_the_face(self):
        got = _edit()
        assert "part.draft('Box.side_0', 2.0 * degree)" in got.text
        assert 'Placed draft 2.0 degree on Box.side_0' in got.summary

    def test_it_adds_degree_to_the_units_import(self):
        got = _edit()
        assert 'degree' in [
            line for line in got.text.splitlines()
            if 'kenforma.units' in line][0]

    def test_it_sits_after_the_last_feature(self):
        got = _edit()
        assert got.text.index('part.extrude') < got.text.index('part.draft(')

    def test_a_second_draft_follows_the_first(self):
        first = _edit()
        second = _edit(first.text, _place(face='Box.side_1', angle=3.0))
        assert second.text.count('part.draft(') == 2
        assert second.text.index('side_0') < second.text.index('side_1')

    def test_a_bare_part_still_gets_the_call(self):
        got = _edit(EMPTY, _place())
        assert 'part.draft(' in got.text
        assert got.text.index('part = Part') < got.text.index('part.draft(')

    def test_it_does_not_pin_name(self):
        """The kernel auto-names Draft1; Edit Feature pins later."""
        got = _edit()
        assert 'name=' not in got.text.split('part.draft(')[1]

    def test_default_direction_stays_off(self):
        got = _edit()
        assert 'direction=' not in got.text.split('part.draft(')[1]

    def test_a_non_default_pull_is_written(self):
        got = _edit(placement=_place(direction='+X'))
        assert "direction='+X'" in got.text


class TestTheCallText:

    def test_the_examples_form(self):
        assert call_text('part', _place(), 'degree') == (
            "part.draft('Box.side_0', 2.0 * degree)")

    def test_direction_when_asked(self):
        assert call_text('body', _place(direction='-Z'), 'degree') == (
            "body.draft('Box.side_0', 2.0 * degree, direction='-Z')")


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
