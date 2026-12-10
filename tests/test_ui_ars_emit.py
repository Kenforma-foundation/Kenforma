"""
tests/test_ui_ars_emit.py
========================
Writing ``DimensionKind.LINEAR`` into the .kenforma source
so the arrowed span paints from an ordinate.

The viewport is an editor for the file, so the test of
Mark as arrowed span is what the file says afterwards.
Pure Python — no Qt, no OpenCASCADE.
"""

from __future__ import annotations

import ast

from kenforma.ui.ars_emit import apply_placement, kind_text
from kenforma.ui.ars_place import ArrowedSpanPlacement
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit


PART = '''\
from kenforma.units import mm
from kenforma.geometry.dimension import DimensionKind
from kenforma.part import Part

THICK = 10.0 * mm

part = Part(name='box')
Box = part.extrude(profile, depth=THICK, name='Box')
part.named_face('Box.top').dimension(DimensionKind.ORDINATE, 10.0 * mm, to='Box.bottom')
'''

EMPTY = '''\
from kenforma.part import Part

part = Part(name='bare')
'''


def _place(**kwargs):
    defaults = dict(face='Box.top')
    defaults.update(kwargs)
    return ArrowedSpanPlacement(**defaults)


def _edit(source=PART, placement=None):
    placement = placement or _place()
    got = apply_placement(source, placement)
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


class TestTheCallLandsInTheFile:

    def test_it_rewrites_ordinate_to_linear(self):
        got = _edit()
        assert (
            "part.named_face('Box.top').dimension("
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom')"
        ) in got.text.replace('\n', '')
        assert 'DimensionKind.ORDINATE' not in got.text
        assert 'Marked Box.top arrowed span' in got.summary

    def test_it_sits_on_the_existing_call(self):
        got = _edit()
        dim = got.text.index('.dimension(')
        kind = got.text.index('DimensionKind.LINEAR')
        assert dim < kind

    def test_it_keeps_a_present_at_chain(self):
        source = PART.replace(
            "10.0 * mm, to='Box.bottom')",
            "10.0 * mm, to='Box.bottom')"
            ".present_at((35.0 * mm, 10.0 * mm, 15.0 * mm))",
        )
        got = _edit(source)
        assert (
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom')"
            ".present_at((35.0 * mm, 10.0 * mm, 15.0 * mm))"
        ) in got.text.replace('\n', '')

    def test_a_later_dimension_on_the_same_face_is_the_one_marked(self):
        source = PART + (
            "part.named_face('Box.top').dimension("
            "DimensionKind.ORDINATE, 8.0 * mm, to='Box.bottom')\n"
        )
        got = _edit(source)
        # LINEAR replaces the kind token on that later call.
        # The first ORDINATE stays ORDINATE.
        # Assert both calls — not kind > second nominal alone.
        compact = got.text.replace('\n', '')
        assert (
            "dimension(DimensionKind.ORDINATE, 10.0 * mm, to='Box.bottom')"
        ) in compact
        assert (
            "dimension(DimensionKind.LINEAR, 8.0 * mm, to='Box.bottom')"
        ) in compact
        assert got.text.count('DimensionKind.LINEAR') == 1
        assert got.text.count('DimensionKind.ORDINATE') == 1

    def test_it_composes_with_places(self):
        source = PART.replace(
            "10.0 * mm, to='Box.bottom')",
            "10.0 * mm, to='Box.bottom', places=4)",
        )
        got = _edit(source)
        assert (
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom', places=4)"
        ) in got.text.replace('\n', '')

    def test_it_composes_with_plus_minus(self):
        source = PART.replace(
            "10.0 * mm, to='Box.bottom')",
            "10.0 * mm, to='Box.bottom', plus_minus=0.1 * mm)",
        )
        got = _edit(source)
        assert (
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom', "
            "plus_minus=0.1 * mm)"
        ) in got.text.replace('\n', '')

    def test_a_string_kind_is_rewritten(self):
        source = PART.replace(
            'DimensionKind.ORDINATE',
            "'ordinate'",
        )
        got = _edit(source)
        assert "'linear'" in got.text
        assert "'ordinate'" not in got.text

    def test_a_kind_keyword_is_rewritten(self):
        source = PART.replace(
            "DimensionKind.ORDINATE, 10.0 * mm, to='Box.bottom'",
            "10.0 * mm, kind=DimensionKind.ORDINATE, to='Box.bottom'",
        )
        got = _edit(source)
        assert 'kind=DimensionKind.LINEAR' in got.text
        assert 'kind=DimensionKind.ORDINATE' not in got.text


class TestTheCallText:

    def test_the_examples_kind(self):
        assert kind_text() == 'DimensionKind.LINEAR'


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

    def test_already_linear(self):
        first = _edit()
        got = apply_placement(first.text, _place())
        assert isinstance(got, Refusal)
        assert 'already has an arrowed span' in str(got)

    def test_origin_is_refused(self):
        """ORIGIN → LINEAR stays #1353 linear form."""
        source = PART.replace(
            'DimensionKind.ORDINATE',
            'DimensionKind.ORIGIN',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'origin' in str(got)

    def test_chain_is_refused(self):
        """CHAIN → LINEAR stays #1364 offset span."""
        source = PART.replace(
            'DimensionKind.ORDINATE',
            'DimensionKind.CHAIN',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'chain' in str(got)

    def test_baseline_is_refused(self):
        """BASELINE → LINEAR stays #1372 dimension line."""
        source = PART.replace(
            'DimensionKind.ORDINATE',
            'DimensionKind.BASELINE',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'baseline' in str(got)

    def test_radial_is_refused(self):
        source = PART.replace(
            "DimensionKind.ORDINATE, 10.0 * mm, to='Box.bottom'",
            'DimensionKind.RADIAL, 10.0 * mm',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'radial' in str(got)

    def test_diametral_is_refused(self):
        source = PART.replace(
            "DimensionKind.ORDINATE, 10.0 * mm, to='Box.bottom'",
            'DimensionKind.DIAMETRAL, 10.0 * mm',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'diametral' in str(got)

    def test_hole_is_refused(self):
        source = PART.replace(
            "DimensionKind.ORDINATE, 10.0 * mm, to='Box.bottom'",
            'DimensionKind.HOLE, 10.0 * mm',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'hole' in str(got)

    def test_diameter_is_refused(self):
        source = PART.replace(
            "DimensionKind.ORDINATE, 10.0 * mm, to='Box.bottom'",
            'DimensionKind.DIAMETER, 10.0 * mm',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'diameter' in str(got)

    def test_angular_is_refused(self):
        source = PART.replace(
            "DimensionKind.ORDINATE, 10.0 * mm, to='Box.bottom'",
            "DimensionKind.ANGULAR, 90.0, to='Box.bottom'",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'angular' in str(got)

    def test_ordinate_without_to_is_refused(self):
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
