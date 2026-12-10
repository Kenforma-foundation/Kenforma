"""
tests/test_ui_dtt_emit.py
=========================
Writing ``part.named_face(...).datum_target`` into the
.kenforma source so the #1023 divided circle paints.

The viewport is an editor for the file, so the test of
Mark as datum target is what the file says afterwards.
Pure Python — no Qt, no OpenCASCADE.
"""

from __future__ import annotations

import ast

from kenforma.ui.dtt_emit import apply_placement, call_text, used_indexes
from kenforma.ui.dtt_place import DatumTargetPlacement
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit


PART = '''\
from kenforma.units import mm
from kenforma.part import Part

THICK = 10.0 * mm

part = Part(name='box')
Box = part.extrude(profile, depth=THICK, name='Box')
part.named_face('Box.top').as_datum('A')
'''

EMPTY = '''\
from kenforma.part import Part

part = Part(name='bare')
'''

FURNITURE = '''\
from kenforma.units import mm
from kenforma.geometry.dimension import DimensionKind
from kenforma.part import Part

part = Part(name='box')
part.named_face('Box.top').as_datum('A')
part.named_face('Box.top').dimension(
    DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom',
    between=True, between_from='A', between_to='B',
    continuous_feature=True, all_around=True, all_over=True)
'''


def _place(**kwargs):
    defaults = dict(face='Box.top', index=1)
    defaults.update(kwargs)
    return DatumTargetPlacement(**defaults)


def _edit(source=PART, placement=None):
    placement = placement or _place()
    got = apply_placement(source, placement)
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


class TestTheCallLandsInTheFile:

    def test_it_writes_a_point_target_on_the_face(self):
        got = _edit()
        assert "part.named_face('Box.top').datum_target(1)" in got.text
        assert 'Marked Box.top A1' in got.summary

    def test_it_writes_an_area_target(self):
        got = _edit(placement=_place(index=2, area=6.0))
        assert (
            "part.named_face('Box.top').datum_target(2, area=6.0)"
        ) in got.text
        assert 'Marked Box.top A2 \u23006.000' in got.summary

    def test_it_sits_after_the_last_feature(self):
        got = _edit()
        assert got.text.index('.as_datum(') < got.text.index('.datum_target(')

    def test_a_second_target_follows_the_first(self):
        first = _edit()
        second = _edit(first.text, _place(index=2, area=6.0))
        assert second.text.count('.datum_target(') == 2
        assert second.text.index('datum_target(1)') < second.text.index(
            'datum_target(2, area=6.0)')

    def test_it_does_not_rewrite_as_datum(self):
        got = _edit()
        assert got.text.count(".as_datum('A')") == 1
        assert '.datum_target(' in got.text

    def test_kind_stays_off(self):
        got = _edit()
        assert 'kind=' not in got.text.split('.datum_target(')[1]

    def test_movable_stays_off(self):
        """Mark as datum target authors the #1023 circle, not #1034."""
        got = _edit()
        assert 'movable=' not in got.text


class TestTheCallText:

    def test_the_examples_point_form(self):
        assert call_text('part', _place()) == (
            "part.named_face('Box.top').datum_target(1)")

    def test_the_examples_area_form(self):
        assert call_text('part', _place(index=2, area=6.0)) == (
            "part.named_face('Box.top').datum_target(2, area=6.0)")

    def test_a_renamed_part_variable(self):
        assert call_text('body', _place(index=3, area=4.5)) == (
            "body.named_face('Box.top').datum_target(3, area=4.5)")


class TestUsedIndexes:

    def test_empty_source_has_none(self):
        assert used_indexes(PART, 'Box.top') == ()

    def test_it_reads_declared_indexes(self):
        first = _edit()
        assert used_indexes(first.text, 'Box.top') == (1,)

    def test_it_reads_a_chained_target(self):
        source = PART.replace(
            ".as_datum('A')",
            ".as_datum('A').datum_target(1)",
        )
        assert used_indexes(source, 'Box.top') == (1,)

    def test_it_reads_a_movable_target(self):
        source = PART.replace(
            ".as_datum('A')",
            ".as_datum('A').datum_target(1, movable=True)",
        )
        assert used_indexes(source, 'Box.top') == (1,)


class TestCompose:

    def test_it_composes_with_size_furniture(self):
        got = _edit(FURNITURE)
        assert "part.named_face('Box.top').datum_target(1)" in got.text
        assert 'between_from=' in got.text
        assert 'continuous_feature=True' in got.text
        assert 'all_around=True' in got.text
        assert 'all_over=True' in got.text
        assert got.text.count(".as_datum('A')") == 1

    def test_it_composes_onto_a_chained_as_datum(self):
        source = PART.replace(
            "part.named_face('Box.top').as_datum('A')",
            "part.named_face('Box.top').as_datum('A').dimension("
            "10.0 * mm, to='Box.bottom')",
        )
        got = _edit(source)
        assert '.datum_target(1)' in got.text
        assert ".as_datum('A').dimension(" in got.text

    def test_it_composes_with_a_tolerance_on_the_same_face(self):
        source = PART + (
            "part.named_face('Box.top').tolerance("
            "'FLATNESS', 0.05)\n"
        )
        got = _edit(source)
        assert '.datum_target(1)' in got.text
        assert '.tolerance(' in got.text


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

    def test_a_face_without_as_datum_is_refused(self):
        got = apply_placement(EMPTY, _place())
        assert isinstance(got, Refusal)
        assert 'not a datum' in str(got)
        assert 'Mark as datum' in str(got)
        assert '.datum_target(' not in EMPTY

    def test_as_datum_on_another_face_does_not_count(self):
        got = apply_placement(PART, _place(face='Box.side_0'))
        assert isinstance(got, Refusal)
        assert 'not a datum' in str(got)

    def test_an_index_already_used(self):
        first = _edit()
        got = apply_placement(first.text, _place(index=1, area=6.0))
        assert isinstance(got, Refusal)
        assert 'already has datum target A1' in str(got)

    def test_a_chained_index_already_used(self):
        source = PART.replace(
            ".as_datum('A')",
            ".as_datum('A').datum_target(1)",
        )
        got = apply_placement(source, _place(index=1))
        assert isinstance(got, Refusal)
        assert 'already has datum target A1' in str(got)
