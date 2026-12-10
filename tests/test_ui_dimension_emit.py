"""
tests/test_ui_dimension_emit.py
===============================
Writing ``part.named_face(...).dimension`` into the .kenforma source.

The viewport is an editor for the file, so the test of Declare
dimension is what the file says afterwards. Pure Python — no Qt,
no OpenCASCADE.
"""

from __future__ import annotations

import ast

from kenforma.ui.dimension_emit import apply_placement, call_text
from kenforma.ui.dimension_place import DimensionPlacement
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
    defaults = dict(face='Box.top', kind='LINEAR', nominal=10.0,
                    to='Box.bottom')
    defaults.update(kwargs)
    return DimensionPlacement(**defaults)


def _edit(source=PART, placement=None):
    placement = placement or _place()
    got = apply_placement(source, placement)
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


class TestTheCallLandsInTheFile:

    def test_it_writes_dimension_on_the_face(self):
        got = _edit()
        assert "part.named_face('Box.top').dimension(" in got.text
        assert 'DimensionKind.LINEAR' in got.text
        assert "to='Box.bottom'" in got.text
        assert '10.0 * mm' in got.text
        assert 'Placed LINEAR on Box.top–Box.bottom' in got.summary

    def test_it_sits_after_the_last_feature(self):
        got = _edit()
        assert got.text.index('part.extrude') < got.text.index('.dimension(')

    def test_it_imports_dimension_kind(self):
        got = _edit()
        assert ('from kenforma.geometry.dimension import DimensionKind'
                in got.text)
        assert got.text.index('DimensionKind') < got.text.index('part = Part')

    def test_a_second_kind_follows_the_first(self):
        first = _edit()
        second = _edit(first.text, _place(kind='ORDINATE', nominal=5.0))
        assert second.text.count('.dimension(') == 2
        assert second.text.index('LINEAR') < second.text.index('ORDINATE')

    def test_a_bare_part_still_gets_the_call(self):
        got = _edit(EMPTY, _place(kind='DIAMETRAL', to='', nominal=9.931))
        assert '.dimension(' in got.text
        assert got.text.index('part = Part') < got.text.index('.dimension(')
        assert 'from kenforma.units import mm' in got.text

    def test_diametral_omits_to(self):
        got = _edit(placement=_place(
            face='Cut1.wall', kind='DIAMETRAL', to='', nominal=9.931))
        assert 'DimensionKind.DIAMETRAL' in got.text
        assert 'to=' not in got.text

    def test_plus_minus_and_basic_spellings(self):
        band = _edit(placement=_place(plus_minus=0.1))
        assert 'plus_minus=0.1 * mm' in band.text
        boxed = _edit(placement=_place(basic=True))
        assert 'basic=True' in boxed.text
        assert 'plus_minus=' not in boxed.text

    def test_angular_uses_degree(self):
        got = _edit(placement=_place(
            kind='ANGULAR', nominal=90.0, to='Box.side_0'))
        assert '90.0 * degree' in got.text
        assert 'degree' in got.text


class TestTheCallText:

    def test_the_examples_form(self):
        assert call_text('part', _place(), 'mm') == (
            "part.named_face('Box.top').dimension("
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom')")

    def test_a_renamed_part_variable(self):
        assert call_text('body', _place(kind='DIAMETRAL', to=''), 'mm') == (
            "body.named_face('Box.top').dimension("
            "DimensionKind.DIAMETRAL, 10.0 * mm)")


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

    def test_same_kind_already_on_the_faces(self):
        first = _edit()
        got = apply_placement(first.text, _place())
        assert isinstance(got, Refusal)
        assert 'already declared' in str(got)

    def test_reverse_face_order_is_the_same_declaration(self):
        first = _edit()
        got = apply_placement(first.text, _place(
            face='Box.bottom', to='Box.top'))
        assert isinstance(got, Refusal)
        assert 'already declared' in str(got)
