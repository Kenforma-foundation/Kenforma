"""
tests/test_ui_present_emit.py
=============================
Writing ``part.named_face(...).present_at`` into the .kenforma source.

The viewport is an editor for the file, so the test of Place PMI
here is what the file says afterwards. Pure Python — no Qt,
no OpenCASCADE.
"""

from __future__ import annotations

import ast

from kenforma.ui.picking import Refusal
from kenforma.ui.present_emit import apply_placement, chain_text
from kenforma.ui.present_place import PresentPlacement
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

TOLERANCE = '''\
from kenforma.units import mm
from kenforma.drawing.annotation import Characteristic, ToleranceZone
from kenforma.part import Part

part = Part(name='box')
part.named_face('Box.top').tolerance(
    Characteristic.FLATNESS,
    ToleranceZone(0.05),
)
'''

EMPTY = '''\
from kenforma.part import Part

part = Part(name='bare')
'''


def _place(**kwargs):
    defaults = dict(face='Box.top', x=35.0, y=10.0, z=15.0)
    defaults.update(kwargs)
    return PresentPlacement(**defaults)


def _edit(source=PART, placement=None):
    placement = placement or _place()
    got = apply_placement(source, placement)
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


class TestTheCallLandsInTheFile:

    def test_it_chains_present_at_on_the_dimension(self):
        got = _edit()
        assert (
            "part.named_face('Box.top').dimension("
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom')"
            ".present_at((35.0 * mm, 10.0 * mm, 15.0 * mm))"
        ) in got.text.replace('\n', '')
        assert 'Placed PMI on Box.top' in got.summary

    def test_it_sits_on_the_existing_call(self):
        got = _edit()
        dim = got.text.index('.dimension(')
        present = got.text.index('.present_at(')
        assert dim < present

    def test_it_chains_a_multiline_tolerance(self):
        got = _edit(TOLERANCE)
        assert '.present_at((35.0 * mm, 10.0 * mm, 15.0 * mm))' in got.text
        assert got.text.index('.tolerance(') < got.text.index('.present_at(')
        assert got.text.index('ToleranceZone(0.05)') < got.text.index(
            '.present_at(')

    def test_it_imports_mm_when_the_file_has_none(self):
        source = (
            "from kenforma.part import Part\n"
            "from kenforma.geometry.dimension import DimensionKind\n"
            "part = Part(name='box')\n"
            "part.named_face('Box.top').dimension("
            "DimensionKind.LINEAR, 10, to='Box.bottom')\n"
        )
        got = _edit(source)
        assert 'from kenforma.units import mm' in got.text
        assert '.present_at((35.0 * mm, 10.0 * mm, 15.0 * mm))' in got.text

    def test_a_later_pmi_on_the_same_face_is_the_one_chained(self):
        source = PART + (
            "part.named_face('Box.top').tolerance("
            "Characteristic.FLATNESS, ToleranceZone(0.05))\n"
        )
        got = _edit(source)
        present = got.text.index('.present_at(')
        assert got.text.index('.dimension(') < got.text.index('.tolerance(')
        assert got.text.index('.tolerance(') < present
        assert got.text.count('.present_at(') == 1


class TestTheCallText:

    def test_the_millimetre_triple(self):
        assert chain_text(_place(), 'mm') == (
            '.present_at((35.0 * mm, 10.0 * mm, 15.0 * mm))')

    def test_a_renamed_unit(self):
        assert chain_text(_place(x=1.0, y=0.0, z=-2.5), 'inch') == (
            '.present_at((1.0 * inch, 0.0 * inch, -2.5 * inch))')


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

    def test_no_pmi_on_the_face(self):
        got = apply_placement(EMPTY, _place())
        assert isinstance(got, Refusal)
        assert 'no dimension or tolerance' in str(got)

    def test_already_presented(self):
        first = _edit()
        got = apply_placement(first.text, _place(x=1.0, y=2.0, z=3.0))
        assert isinstance(got, Refusal)
        assert 'already has a present_at' in str(got)

    def test_a_standalone_present_at_still_counts(self):
        source = PART + "part.named_face('Box.top').present_at((1, 2, 3))\n"
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'already has a present_at' in str(got)

    def test_another_face_is_left_alone(self):
        got = apply_placement(PART, _place(face='Box.bottom'))
        assert isinstance(got, Refusal)
        assert 'Box.bottom' in str(got)
        assert 'no dimension or tolerance' in str(got)
