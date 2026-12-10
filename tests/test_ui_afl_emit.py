"""
tests/test_ui_afl_emit.py
========================
Writing ``DimensionKind.CHAIN`` into the .kenforma source
so the adjacent-feature line paints from a baseline.

The viewport is an editor for the file, so the test of
Mark as adjacent-feature line is what the file says afterwards.
Pure Python — no Qt, no OpenCASCADE.
"""

from __future__ import annotations

import ast

from kenforma.ui.afl_emit import apply_placement, kind_text
from kenforma.ui.afl_place import AdjacentFeatureLinePlacement
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit


PART = '''\
from kenforma.units import mm
from kenforma.geometry.dimension import DimensionKind
from kenforma.part import Part

THICK = 10.0 * mm

part = Part(name='box')
Box = part.extrude(profile, depth=THICK, name='Box')
part.named_face('Box.top').dimension(DimensionKind.BASELINE, 10.0 * mm, to='Box.bottom')
'''

EMPTY = '''\
from kenforma.part import Part

part = Part(name='bare')
'''


def _place(**kwargs):
    defaults = dict(face='Box.top')
    defaults.update(kwargs)
    return AdjacentFeatureLinePlacement(**defaults)


def _edit(source=PART, placement=None):
    placement = placement or _place()
    got = apply_placement(source, placement)
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


class TestTheCallLandsInTheFile:

    def test_it_rewrites_baseline_to_chain(self):
        got = _edit()
        assert (
            "part.named_face('Box.top').dimension("
            "DimensionKind.CHAIN, 10.0 * mm, to='Box.bottom')"
        ) in got.text.replace('\n', '')
        assert 'DimensionKind.BASELINE' not in got.text
        assert 'Marked Box.top adjacent-feature line' in got.summary

    def test_it_sits_on_the_existing_call(self):
        got = _edit()
        dim = got.text.index('.dimension(')
        kind = got.text.index('DimensionKind.CHAIN')
        assert dim < kind

    def test_it_keeps_a_present_at_chain(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom').present_at((35.0 * mm, 10.0 * mm, 15.0 * mm))",
        )
        got = _edit(source)
        assert (
            "DimensionKind.CHAIN, 10.0 * mm, to='Box.bottom')"
            ".present_at((35.0 * mm, 10.0 * mm, 15.0 * mm))"
        ) in got.text.replace('\n', '')

    def test_a_later_dimension_on_the_same_face_is_the_one_marked(self):
        source = PART + (
            "part.named_face('Box.top').dimension("
            "DimensionKind.BASELINE, 8.0 * mm, to='Box.side')\n"
        )
        got = _edit(source)
        # CHAIN replaces the kind token on that later call.
        # The first BASELINE stays BASELINE.
        # Assert both calls — not kind > second to= alone.
        compact = got.text.replace('\n', '')
        assert (
            "dimension(DimensionKind.BASELINE, 10.0 * mm, to='Box.bottom')"
        ) in compact
        assert (
            "dimension(DimensionKind.CHAIN, 8.0 * mm, to='Box.side')"
        ) in compact
        assert got.text.count('DimensionKind.CHAIN') == 1
        assert got.text.count('DimensionKind.BASELINE') == 1

    def test_it_composes_with_places(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', places=4)",
        )
        got = _edit(source)
        assert (
            "DimensionKind.CHAIN, 10.0 * mm, to='Box.bottom', places=4)"
        ) in got.text.replace('\n', '')

    def test_it_composes_with_plus_minus(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', plus_minus=0.1 * mm)",
        )
        got = _edit(source)
        assert (
            "DimensionKind.CHAIN, 10.0 * mm, to='Box.bottom', "
            "plus_minus=0.1 * mm)"
        ) in got.text.replace('\n', '')

    def test_a_string_kind_is_rewritten(self):
        source = PART.replace(
            'DimensionKind.BASELINE',
            "'baseline'",
        )
        got = _edit(source)
        assert "'chain'" in got.text
        assert "'baseline'" not in got.text

    def test_a_kind_keyword_is_rewritten(self):
        source = PART.replace(
            'DimensionKind.BASELINE, 10.0 * mm, to=',
            "10.0 * mm, kind=DimensionKind.BASELINE, to=",
        )
        got = _edit(source)
        assert 'kind=DimensionKind.CHAIN' in got.text
        assert 'kind=DimensionKind.BASELINE' not in got.text


class TestTheCallText:

    def test_the_examples_kind(self):
        assert kind_text() == 'DimensionKind.CHAIN'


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

    def test_already_chain(self):
        first = _edit()
        got = apply_placement(first.text, _place())
        assert isinstance(got, Refusal)
        assert 'already has an adjacent-feature line' in str(got)

    def test_linear_is_refused(self):
        """LINEAR → CHAIN stays #1295 chain form."""
        source = PART.replace(
            'DimensionKind.BASELINE',
            'DimensionKind.LINEAR',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'linear' in str(got)

    def test_ordinate_is_refused(self):
        source = PART.replace(
            'DimensionKind.BASELINE',
            'DimensionKind.ORDINATE',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'ordinate' in str(got)

    def test_origin_is_refused(self):
        """CHAIN → ORIGIN stays #1407 origin arrowhead."""
        source = PART.replace(
            'DimensionKind.BASELINE',
            'DimensionKind.ORIGIN',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'origin' in str(got)

    def test_chain_is_already_marked(self):
        source = PART.replace(
            'DimensionKind.BASELINE',
            'DimensionKind.CHAIN',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'already has an adjacent-feature line' in str(got)

    def test_angular_is_refused(self):
        """ANGULAR → LINEAR stays #1402 linear span."""
        source = PART.replace(
            'DimensionKind.BASELINE',
            'DimensionKind.ANGULAR',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'angular' in str(got)

    def test_radial_is_refused(self):
        source = PART.replace(
            "DimensionKind.BASELINE, 10.0 * mm, to='Box.bottom'",
            'DimensionKind.RADIAL, 10.0 * mm',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'radial' in str(got)

    def test_diametral_is_refused(self):
        source = PART.replace(
            "DimensionKind.BASELINE, 10.0 * mm, to='Box.bottom'",
            'DimensionKind.DIAMETRAL, 10.0 * mm',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'diametral' in str(got)

    def test_hole_is_refused(self):
        """HOLE → DIAMETRAL stays #1392 circular leader."""
        source = PART.replace(
            "DimensionKind.BASELINE, 10.0 * mm, to='Box.bottom'",
            'DimensionKind.HOLE, 10.0 * mm',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'hole' in str(got)

    def test_diameter_is_refused(self):
        """DIAMETER → DIAMETRAL stays #1384 rim leader."""
        source = PART.replace(
            "DimensionKind.BASELINE, 10.0 * mm, to='Box.bottom'",
            'DimensionKind.DIAMETER, 10.0 * mm',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'diameter' in str(got)

    def test_baseline_without_to_is_refused(self):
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
