"""
tests/test_ui_oah_emit.py
========================
Writing ``DimensionKind.ORIGIN`` into the .kenforma source
so the origin arrowhead paints from a chain.

The viewport is an editor for the file, so the test of
Mark as origin arrowhead is what the file says afterwards.
Pure Python — no Qt, no OpenCASCADE.
"""

from __future__ import annotations

import ast

from kenforma.ui.oah_emit import apply_placement, kind_text
from kenforma.ui.oah_place import OriginArrowheadPlacement
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit


PART = '''\
from kenforma.units import mm
from kenforma.geometry.dimension import DimensionKind
from kenforma.part import Part

THICK = 10.0 * mm

part = Part(name='box')
Box = part.extrude(profile, depth=THICK, name='Box')
part.named_face('Box.top').dimension(DimensionKind.CHAIN, 10.0 * mm, to='Box.bottom')
'''

EMPTY = '''\
from kenforma.part import Part

part = Part(name='bare')
'''


def _place(**kwargs):
    defaults = dict(face='Box.top')
    defaults.update(kwargs)
    return OriginArrowheadPlacement(**defaults)


def _edit(source=PART, placement=None):
    placement = placement or _place()
    got = apply_placement(source, placement)
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


class TestTheCallLandsInTheFile:

    def test_it_rewrites_chain_to_origin(self):
        got = _edit()
        assert (
            "part.named_face('Box.top').dimension("
            "DimensionKind.ORIGIN, 10.0 * mm, to='Box.bottom')"
        ) in got.text.replace('\n', '')
        assert 'DimensionKind.CHAIN' not in got.text
        assert 'Marked Box.top origin arrowhead' in got.summary

    def test_it_sits_on_the_existing_call(self):
        got = _edit()
        dim = got.text.index('.dimension(')
        kind = got.text.index('DimensionKind.ORIGIN')
        assert dim < kind

    def test_it_keeps_a_present_at_chain(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom').present_at((35.0 * mm, 10.0 * mm, 15.0 * mm))",
        )
        got = _edit(source)
        assert (
            "DimensionKind.ORIGIN, 10.0 * mm, to='Box.bottom')"
            ".present_at((35.0 * mm, 10.0 * mm, 15.0 * mm))"
        ) in got.text.replace('\n', '')

    def test_a_later_dimension_on_the_same_face_is_the_one_marked(self):
        source = PART + (
            "part.named_face('Box.top').dimension("
            "DimensionKind.CHAIN, 8.0 * mm, to='Box.side')\n"
        )
        got = _edit(source)
        # ORIGIN replaces the kind token on that later call.
        # The first CHAIN stays CHAIN.
        # Assert both calls — not kind > second to= alone.
        compact = got.text.replace('\n', '')
        assert (
            "dimension(DimensionKind.CHAIN, 10.0 * mm, to='Box.bottom')"
        ) in compact
        assert (
            "dimension(DimensionKind.ORIGIN, 8.0 * mm, to='Box.side')"
        ) in compact
        assert got.text.count('DimensionKind.ORIGIN') == 1
        assert got.text.count('DimensionKind.CHAIN') == 1

    def test_it_composes_with_places(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', places=4)",
        )
        got = _edit(source)
        assert (
            "DimensionKind.ORIGIN, 10.0 * mm, to='Box.bottom', places=4)"
        ) in got.text.replace('\n', '')

    def test_it_composes_with_plus_minus(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', plus_minus=0.1 * mm)",
        )
        got = _edit(source)
        assert (
            "DimensionKind.ORIGIN, 10.0 * mm, to='Box.bottom', "
            "plus_minus=0.1 * mm)"
        ) in got.text.replace('\n', '')

    def test_a_string_kind_is_rewritten(self):
        source = PART.replace(
            'DimensionKind.CHAIN',
            "'chain'",
        )
        got = _edit(source)
        assert "'origin'" in got.text
        assert "'chain'" not in got.text

    def test_a_kind_keyword_is_rewritten(self):
        source = PART.replace(
            'DimensionKind.CHAIN, 10.0 * mm, to=',
            "10.0 * mm, kind=DimensionKind.CHAIN, to=",
        )
        got = _edit(source)
        assert 'kind=DimensionKind.ORIGIN' in got.text
        assert 'kind=DimensionKind.CHAIN' not in got.text


class TestTheCallText:

    def test_the_examples_kind(self):
        assert kind_text() == 'DimensionKind.ORIGIN'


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

    def test_already_origin(self):
        first = _edit()
        got = apply_placement(first.text, _place())
        assert isinstance(got, Refusal)
        assert 'already has an origin arrowhead' in str(got)

    def test_linear_is_refused(self):
        """LINEAR → ORIGIN stays #1289 origin circle."""
        source = PART.replace(
            'DimensionKind.CHAIN',
            'DimensionKind.LINEAR',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'linear' in str(got)

    def test_ordinate_is_refused(self):
        source = PART.replace(
            'DimensionKind.CHAIN',
            'DimensionKind.ORDINATE',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'ordinate' in str(got)

    def test_baseline_is_refused(self):
        source = PART.replace(
            'DimensionKind.CHAIN',
            'DimensionKind.BASELINE',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'baseline' in str(got)

    def test_angular_is_refused(self):
        """ANGULAR → LINEAR stays #1402 linear span."""
        source = PART.replace(
            'DimensionKind.CHAIN',
            'DimensionKind.ANGULAR',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'angular' in str(got)

    def test_radial_is_refused(self):
        source = PART.replace(
            "DimensionKind.CHAIN, 10.0 * mm, to='Box.bottom'",
            'DimensionKind.RADIAL, 10.0 * mm',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'radial' in str(got)

    def test_diametral_is_refused(self):
        source = PART.replace(
            "DimensionKind.CHAIN, 10.0 * mm, to='Box.bottom'",
            'DimensionKind.DIAMETRAL, 10.0 * mm',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'diametral' in str(got)

    def test_hole_is_refused(self):
        """HOLE → DIAMETRAL stays #1392 circular leader."""
        source = PART.replace(
            "DimensionKind.CHAIN, 10.0 * mm, to='Box.bottom'",
            'DimensionKind.HOLE, 10.0 * mm',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'hole' in str(got)

    def test_diameter_is_refused(self):
        """DIAMETER → DIAMETRAL stays #1384 rim leader."""
        source = PART.replace(
            "DimensionKind.CHAIN, 10.0 * mm, to='Box.bottom'",
            'DimensionKind.DIAMETER, 10.0 * mm',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'diameter' in str(got)

    def test_chain_without_to_is_refused(self):
        source = PART.replace(
            ", to='Box.bottom')",
            ')',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'other face' in str(got) or 'to=' in str(got)

    def test_another_face_is_left_alone(self):
        got = apply_placement(PART, _place(face='Box.bottom'))
        assert isinstance(got, Refusal)
        assert 'Box.bottom' in str(got)
        assert 'no dimension' in str(got)
