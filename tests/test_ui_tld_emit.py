"""
tests/test_ui_tld_emit.py
========================
Writing ``DimensionKind.DIAMETER`` into the .kenforma source
so the through-line diameter paints.

The viewport is an editor for the file, so the test of
Mark as through-line diameter is what the file says afterwards.
Pure Python — no Qt, no OpenCASCADE.
"""

from __future__ import annotations

import ast

from kenforma.ui.tld_emit import apply_placement, kind_text
from kenforma.ui.tld_place import ThroughLineDiameterPlacement
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit


PART = '''\
from kenforma.units import mm
from kenforma.geometry.dimension import DimensionKind
from kenforma.part import Part

THICK = 10.0 * mm

part = Part(name='box')
Box = part.extrude(profile, depth=THICK, name='Box')
part.named_face('Cut1.wall').dimension(DimensionKind.DIAMETRAL, 10.0 * mm)
'''

EMPTY = '''\
from kenforma.part import Part

part = Part(name='bare')
'''


def _place(**kwargs):
    defaults = dict(face='Cut1.wall')
    defaults.update(kwargs)
    return ThroughLineDiameterPlacement(**defaults)


def _edit(source=PART, placement=None):
    placement = placement or _place()
    got = apply_placement(source, placement)
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


class TestTheCallLandsInTheFile:

    def test_it_rewrites_diametral_to_diameter(self):
        got = _edit()
        assert (
            "part.named_face('Cut1.wall').dimension("
            "DimensionKind.DIAMETER, 10.0 * mm)"
        ) in got.text.replace('\n', '')
        assert 'DimensionKind.DIAMETRAL' not in got.text
        assert 'Marked Cut1.wall through-line diameter' in got.summary

    def test_it_sits_on_the_existing_call(self):
        got = _edit()
        dim = got.text.index('.dimension(')
        kind = got.text.index('DimensionKind.DIAMETER')
        assert dim < kind

    def test_it_keeps_a_present_at_chain(self):
        source = PART.replace(
            '10.0 * mm)',
            '10.0 * mm).present_at((35.0 * mm, 10.0 * mm, 15.0 * mm))',
        )
        got = _edit(source)
        assert (
            "DimensionKind.DIAMETER, 10.0 * mm)"
            ".present_at((35.0 * mm, 10.0 * mm, 15.0 * mm))"
        ) in got.text.replace('\n', '')

    def test_a_later_dimension_on_the_same_face_is_the_one_marked(self):
        source = PART + (
            "part.named_face('Cut1.wall').dimension("
            "DimensionKind.DIAMETRAL, 8.0 * mm)\n"
        )
        got = _edit(source)
        # DIAMETER replaces the kind token on that later call.
        # The first DIAMETRAL stays DIAMETRAL.
        # Assert both calls — not kind > second nominal alone.
        compact = got.text.replace('\n', '')
        assert (
            "dimension(DimensionKind.DIAMETRAL, 10.0 * mm)"
        ) in compact
        assert (
            "dimension(DimensionKind.DIAMETER, 8.0 * mm)"
        ) in compact
        assert got.text.count('DimensionKind.DIAMETER') == 1
        assert got.text.count('DimensionKind.DIAMETRAL') == 1

    def test_it_composes_with_places(self):
        source = PART.replace(
            '10.0 * mm)',
            '10.0 * mm, places=4)',
        )
        got = _edit(source)
        assert (
            "DimensionKind.DIAMETER, 10.0 * mm, places=4)"
        ) in got.text.replace('\n', '')

    def test_it_composes_with_plus_minus(self):
        source = PART.replace(
            '10.0 * mm)',
            '10.0 * mm, plus_minus=0.1 * mm)',
        )
        got = _edit(source)
        assert (
            "DimensionKind.DIAMETER, 10.0 * mm, "
            "plus_minus=0.1 * mm)"
        ) in got.text.replace('\n', '')

    def test_a_string_kind_is_rewritten(self):
        source = PART.replace(
            'DimensionKind.DIAMETRAL',
            "'diametral'",
        )
        got = _edit(source)
        assert "'diameter'" in got.text
        assert "'diametral'" not in got.text

    def test_a_kind_keyword_is_rewritten(self):
        source = PART.replace(
            'DimensionKind.DIAMETRAL, 10.0 * mm',
            '10.0 * mm, kind=DimensionKind.DIAMETRAL',
        )
        got = _edit(source)
        assert 'kind=DimensionKind.DIAMETER' in got.text
        assert 'kind=DimensionKind.DIAMETRAL' not in got.text


class TestTheCallText:

    def test_the_examples_kind(self):
        assert kind_text() == 'DimensionKind.DIAMETER'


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

    def test_already_through_line(self):
        first = _edit()
        got = apply_placement(first.text, _place())
        assert isinstance(got, Refusal)
        assert 'already has a through-line diameter' in str(got)

    def test_linear_is_refused(self):
        source = PART.replace(
            'DimensionKind.DIAMETRAL, 10.0 * mm',
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom'",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'linear' in str(got)

    def test_radial_is_refused(self):
        source = PART.replace(
            'DimensionKind.DIAMETRAL',
            'DimensionKind.RADIAL',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'radial' in str(got)

    def test_hole_is_refused(self):
        source = PART.replace(
            'DimensionKind.DIAMETRAL',
            'DimensionKind.HOLE',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'hole' in str(got)

    def test_ordinate_is_refused(self):
        source = PART.replace(
            'DimensionKind.DIAMETRAL, 10.0 * mm',
            "DimensionKind.ORDINATE, 10.0 * mm, to='Box.bottom'",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'ordinate' in str(got)

    def test_angular_is_refused(self):
        source = PART.replace(
            'DimensionKind.DIAMETRAL, 10.0 * mm',
            "DimensionKind.ANGULAR, 90.0, to='Box.bottom'",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'angular' in str(got)

    def test_diametral_with_to_is_refused(self):
        source = PART.replace(
            '10.0 * mm)',
            "10.0 * mm, to='Box.bottom')",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'another face' in str(got) or 'to=' in str(got)

    def test_another_face_is_left_alone(self):
        got = apply_placement(PART, _place(face='Box.bottom'))
        assert isinstance(got, Refusal)
        assert 'Box.bottom' in str(got)
        assert 'no dimension' in str(got)
