"""
tests/test_ui_ors_emit.py
========================
Writing ``DimensionKind.DIAMETER`` into the .kenforma source
so the opposite-rim span paints from a hole callout.

The viewport is an editor for the file, so the test of
Mark as opposite-rim span is what the file says afterwards.
Pure Python — no Qt, no OpenCASCADE.
"""

from __future__ import annotations

import ast

from kenforma.ui.ors_emit import apply_placement, kind_text
from kenforma.ui.ors_place import OppositeRimSpanPlacement
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit


PART = '''\
from kenforma.units import mm
from kenforma.geometry.dimension import DimensionKind
from kenforma.part import Part

DIA = 10.0 * mm

part = Part(name='box')
Box = part.extrude(profile, depth=DIA, name='Box')
part.named_face('Cut1.wall').dimension(DimensionKind.HOLE, 10.0 * mm)
'''

EMPTY = '''\
from kenforma.part import Part

part = Part(name='bare')
'''


def _place(**kwargs):
    defaults = dict(face='Cut1.wall')
    defaults.update(kwargs)
    return OppositeRimSpanPlacement(**defaults)


def _edit(source=PART, placement=None):
    placement = placement or _place()
    got = apply_placement(source, placement)
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


class TestTheCallLandsInTheFile:

    def test_it_rewrites_hole_to_diameter(self):
        got = _edit()
        assert (
            "part.named_face('Cut1.wall').dimension("
            "DimensionKind.DIAMETER, 10.0 * mm)"
        ) in got.text.replace('\n', '')
        assert 'DimensionKind.HOLE' not in got.text
        assert 'Marked Cut1.wall opposite-rim span' in got.summary

    def test_it_sits_on_the_existing_call(self):
        got = _edit()
        dim = got.text.index('.dimension(')
        kind = got.text.index('DimensionKind.DIAMETER')
        assert dim < kind

    def test_it_keeps_a_present_at_diameter(self):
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
            "DimensionKind.HOLE, 8.0 * mm)\n"
        )
        got = _edit(source)
        compact = got.text.replace('\n', '')
        assert (
            "dimension(DimensionKind.HOLE, 10.0 * mm)"
        ) in compact
        assert (
            "dimension(DimensionKind.DIAMETER, 8.0 * mm)"
        ) in compact
        assert got.text.count('DimensionKind.DIAMETER') == 1
        assert got.text.count('DimensionKind.HOLE') == 1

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
            'DimensionKind.HOLE',
            "'hole'",
        )
        got = _edit(source)
        assert "'diameter'" in got.text
        assert "'hole'" not in got.text

    def test_a_kind_keyword_is_rewritten(self):
        source = PART.replace(
            'DimensionKind.HOLE, 10.0 * mm',
            '10.0 * mm, kind=DimensionKind.HOLE',
        )
        got = _edit(source)
        assert 'kind=DimensionKind.DIAMETER' in got.text
        assert 'kind=DimensionKind.HOLE' not in got.text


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

    def test_already_diameter(self):
        first = _edit()
        got = apply_placement(first.text, _place())
        assert isinstance(got, Refusal)
        assert 'already has an opposite-rim span' in str(got)

    def test_diametral_is_refused(self):
        """DIAMETRAL → DIAMETER stays #1319 through-line diameter."""
        source = PART.replace(
            'DimensionKind.HOLE',
            'DimensionKind.DIAMETRAL',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'diametral' in str(got)

    def test_radial_is_refused(self):
        source = PART.replace(
            'DimensionKind.HOLE',
            'DimensionKind.RADIAL',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'radial' in str(got)

    def test_diameter_is_already_marked(self):
        source = PART.replace(
            'DimensionKind.HOLE',
            'DimensionKind.DIAMETER',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'already has an opposite-rim span' in str(got)

    def test_linear_is_refused(self):
        source = PART.replace(
            'DimensionKind.HOLE, 10.0 * mm',
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom'",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'linear' in str(got)

    def test_ordinate_is_refused(self):
        """ORDINATE → BASELINE stays #1423 shared-origin stack."""
        source = PART.replace(
            'DimensionKind.HOLE, 10.0 * mm',
            "DimensionKind.ORDINATE, 10.0 * mm, to='Box.bottom'",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'ordinate' in str(got)

    def test_baseline_is_refused(self):
        """BASELINE → CHAIN stays #1414 adjacent-feature line."""
        source = PART.replace(
            'DimensionKind.HOLE, 10.0 * mm',
            "DimensionKind.BASELINE, 10.0 * mm, to='Box.bottom'",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'baseline' in str(got)

    def test_chain_is_refused(self):
        """CHAIN → ORIGIN stays #1407 origin arrowhead."""
        source = PART.replace(
            'DimensionKind.HOLE, 10.0 * mm',
            "DimensionKind.CHAIN, 10.0 * mm, to='Box.bottom'",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'chain' in str(got)

    def test_origin_is_refused(self):
        source = PART.replace(
            'DimensionKind.HOLE, 10.0 * mm',
            "DimensionKind.ORIGIN, 10.0 * mm, to='Box.bottom'",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'origin' in str(got)

    def test_angular_is_refused(self):
        """ANGULAR → LINEAR stays #1402 linear span."""
        source = PART.replace(
            'DimensionKind.HOLE, 10.0 * mm',
            "DimensionKind.ANGULAR, 10.0 * mm, to='Box.bottom'",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'angular' in str(got)

    def test_hole_with_to_is_refused(self):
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
