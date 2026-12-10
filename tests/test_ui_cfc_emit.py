"""
tests/test_ui_cfc_emit.py
=========================
Writing ``composite=`` / ``composite_datums=`` into the
.kenforma source so the #1029 stacked FCF paints.

The viewport is an editor for the file, so the test of
Mark as composite FCF is what the file says afterwards.
Pure Python — no Qt, no OpenCASCADE.
"""

from __future__ import annotations

import ast

from kenforma.ui.cfc_emit import (
    apply_placement, default_lower_zone, flag_text, last_tolerance_hint,
)
from kenforma.ui.cfc_place import CompositeFcfPlacement
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit


PART = '''\
from kenforma.units import mm
from kenforma.drawing.annotation import Characteristic, ToleranceZone
from kenforma.part import Part

THICK = 10.0 * mm

part = Part(name='box')
Box = part.extrude(profile, depth=THICK, name='Box')
part.named_face('Box.top').tolerance(
    Characteristic.POSITION,
    ToleranceZone(0.5, diametral=True),
    datums=('A', 'B', 'C'),
)
'''

EMPTY = '''\
from kenforma.part import Part

part = Part(name='bare')
'''

FURNITURE = '''\
from kenforma.units import mm
from kenforma.drawing.annotation import Characteristic, ToleranceZone
from kenforma.geometry.dimension import DimensionKind
from kenforma.part import Part

part = Part(name='box')
part.named_face('Box.top').as_datum('A')
part.named_face('Box.top').datum_target(1)
part.named_face('Box.top').tolerance(
    Characteristic.POSITION,
    ToleranceZone(0.5, diametral=True),
    datums=('A', 'B', 'C'),
)
part.named_face('Box.top').dimension(
    DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom',
    between=True, between_from='A', between_to='B',
    continuous_feature=True, all_around=True, all_over=True)
'''


def _place(**kwargs):
    defaults = dict(face='Box.top', zone=0.1, diametral=True, datums=('A',))
    defaults.update(kwargs)
    return CompositeFcfPlacement(**defaults)


def _edit(source=PART, placement=None):
    placement = placement or _place()
    got = apply_placement(source, placement)
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


class TestTheCallLandsInTheFile:

    def test_it_writes_the_lower_segment_on_the_tolerance(self):
        got = _edit()
        flat = got.text.replace('\n', '')
        assert 'composite=ToleranceZone(0.1, diametral=True)' in flat
        assert "composite_datums=('A',)" in flat
        assert 'Marked Box.top // \u23000.100 A' in got.summary

    def test_it_sits_on_the_existing_call(self):
        got = _edit()
        tol = got.text.index('.tolerance(')
        flag = got.text.index('composite=')
        assert tol < flag

    def test_it_keeps_a_present_at_chain(self):
        source = PART.replace(
            "    datums=('A', 'B', 'C'),\n)",
            "    datums=('A', 'B', 'C'),\n"
            ").present_at((35.0 * mm, 10.0 * mm, 15.0 * mm))",
        )
        got = _edit(source)
        flat = got.text.replace('\n', '')
        assert 'composite=ToleranceZone(0.1, diametral=True)' in flat
        assert '.present_at((35.0 * mm, 10.0 * mm, 15.0 * mm))' in flat

    def test_a_trailing_comma_does_not_double(self):
        got = _edit()
        assert got.text.count('composite=') == 1
        assert ',,' not in got.text

    def test_a_later_tolerance_on_the_same_face_is_the_one_marked(self):
        source = PART + (
            "part.named_face('Box.top').tolerance(\n"
            "    Characteristic.PERPENDICULARITY,\n"
            "    ToleranceZone(0.2),\n"
            "    datums=('A',),\n"
            ")\n"
        )
        got = _edit(source, _place(zone=0.1, diametral=False, datums=()))
        later = got.text.index('PERPENDICULARITY')
        flag = got.text.index('composite=')
        assert later < flag
        assert got.text.count('composite=') == 1
        assert 'POSITION' in got.text

    def test_it_writes_a_form_tolerance_without_datums(self):
        source = PART.replace(
            "    Characteristic.POSITION,\n"
            "    ToleranceZone(0.5, diametral=True),\n"
            "    datums=('A', 'B', 'C'),\n",
            "    Characteristic.FLATNESS,\n"
            "    ToleranceZone(0.05),\n",
        )
        got = _edit(source, _place(zone=0.02, diametral=False, datums=()))
        assert 'composite=ToleranceZone(0.02)' in got.text.replace('\n', '')
        assert 'composite_datums=' not in got.text

    def test_equal_zones_are_allowed(self):
        got = _edit(placement=_place(zone=0.5))
        assert 'composite=ToleranceZone(0.5, diametral=True)' in (
            got.text.replace('\n', ''))


class TestTheCallText:

    def test_the_examples_keywords(self):
        assert flag_text(_place()) == (
            "composite=ToleranceZone(0.1, diametral=True), "
            "composite_datums=('A',)")

    def test_zone_only_when_datums_are_empty(self):
        assert flag_text(_place(diametral=False, datums=())) == (
            'composite=ToleranceZone(0.1)')


class TestHintAndDefault:

    def test_it_reads_the_upper_zone(self):
        hint = last_tolerance_hint(PART, 'Box.top')
        assert hint.zone == 0.5
        assert hint.diametral is True
        assert hint.datums == ('A', 'B', 'C')
        assert hint.characteristic == 'POSITION'
        assert hint.has_composite is False

    def test_empty_source_has_no_hint(self):
        hint = last_tolerance_hint(EMPTY, 'Box.top')
        assert hint.zone is None
        assert hint.has_composite is False

    def test_default_lower_is_the_example_tenth(self):
        assert default_lower_zone(0.5) == 0.1
        assert default_lower_zone(0.05) == 0.05
        assert default_lower_zone(None) == 0.1


class TestCompose:

    def test_it_composes_with_size_furniture_on_the_same_face(self):
        got = _edit(FURNITURE)
        assert 'composite=ToleranceZone(0.1, diametral=True)' in (
            got.text.replace('\n', ''))
        assert "composite_datums=('A',)" in got.text
        assert 'between_from=' in got.text
        assert 'continuous_feature=True' in got.text
        assert 'all_around=True' in got.text
        assert 'all_over=True' in got.text
        assert got.text.count(".as_datum('A')") == 1
        assert got.text.count('.datum_target(1)') == 1

    def test_it_composes_onto_a_chained_present_at(self):
        source = PART.replace(
            "    datums=('A', 'B', 'C'),\n)",
            "    datums=('A', 'B', 'C')).present_at((1.0 * mm, 2.0 * mm, 3.0 * mm))",
        )
        got = _edit(source)
        assert 'composite=' in got.text
        assert '.present_at((1.0 * mm, 2.0 * mm, 3.0 * mm))' in got.text

    def test_it_does_not_rewrite_the_upper_datums(self):
        got = _edit()
        assert "datums=('A', 'B', 'C')" in got.text
        assert got.text.count('Characteristic.POSITION') == 1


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

    def test_no_tolerance_on_the_face(self):
        got = apply_placement(EMPTY, _place())
        assert isinstance(got, Refusal)
        assert 'no tolerance' in str(got)
        assert 'Declare a tolerance' in str(got)

    def test_already_has_composite(self):
        first = _edit()
        got = apply_placement(first.text, _place())
        assert isinstance(got, Refusal)
        assert 'already has a composite FCF' in str(got)

    def test_already_has_composite_datums_alone(self):
        source = PART.replace(
            "    datums=('A', 'B', 'C'),\n)",
            "    datums=('A', 'B', 'C'), composite_datums=('A',),\n)",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'already has a composite FCF' in str(got)

    def test_a_looser_lower_zone_is_refused(self):
        got = apply_placement(PART, _place(zone=0.8))
        assert isinstance(got, Refusal)
        assert 'looser' in str(got)
        assert 'tighter' in str(got)
        assert 'composite=' not in PART

    def test_an_unreadable_upper_zone_is_refused(self):
        source = PART.replace(
            'ToleranceZone(0.5, diametral=True)',
            'ToleranceZone(THICK)',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'cannot read' in str(got)

    def test_diametral_on_flatness_is_refused(self):
        source = PART.replace(
            "    Characteristic.POSITION,\n"
            "    ToleranceZone(0.5, diametral=True),\n"
            "    datums=('A', 'B', 'C'),\n",
            "    Characteristic.FLATNESS,\n"
            "    ToleranceZone(0.05),\n",
        )
        got = apply_placement(source, _place(zone=0.02, diametral=True))
        assert isinstance(got, Refusal)
        assert 'diametral' in str(got).lower()
        assert 'FLATNESS' in str(got)

    def test_another_face_is_left_alone(self):
        got = apply_placement(PART, _place(face='Box.bottom'))
        assert isinstance(got, Refusal)
        assert 'Box.bottom' in str(got)
        assert 'no tolerance' in str(got)
