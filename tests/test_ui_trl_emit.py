"""
tests/test_ui_trl_emit.py
=========================
Writing ``translation=True`` into the .kenforma source so
the Wave 171 ▶ note paints.

The viewport is an editor for the file, so the test of
Mark as translation is what the file says afterwards. Pure
Python — no Qt, no OpenCASCADE.
"""

from __future__ import annotations

import ast

from kenforma.ui.trl_emit import (
    apply_placement, flag_text, last_dimension_hint,
)
from kenforma.ui.trl_place import TranslationPlacement
from kenforma.ui.picking import Refusal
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
    Characteristic.FLATNESS,
    ToleranceZone(0.05),
)
part.named_face('Box.top').dimension(
    DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom',
    between=True, between_from='A', between_to='B',
    continuous_feature=True, all_around=True, all_over=True,
    typical=True, equally_spaced=True, places=4,
    envelope=True, free_state=True, projected=True,
    independency=True, tangent_plane=True,
    unequally_disposed=True)
'''


def _place(**kwargs):
    defaults = dict(face='Box.top')
    defaults.update(kwargs)
    return TranslationPlacement(**defaults)


def _edit(source=PART, placement=None):
    placement = placement or _place()
    got = apply_placement(source, placement)
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


class TestTheCallLandsInTheFile:

    def test_it_writes_translation_on_the_dimension(self):
        got = _edit()
        assert (
            "part.named_face('Box.top').dimension("
            "DimensionKind.LINEAR, 10.0 * mm, "
            "to='Box.bottom', translation=True)"
        ) in got.text.replace('\n', '')
        assert 'Marked Box.top \u25B6' in got.summary

    def test_it_sits_on_the_existing_call(self):
        got = _edit()
        dim = got.text.index('.dimension(')
        flag = got.text.index('translation=True')
        assert dim < flag

    def test_it_keeps_a_present_at_chain(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom').present_at((35.0 * mm, 10.0 * mm, 15.0 * mm))",
        )
        got = _edit(source)
        assert (
            "to='Box.bottom', translation=True)"
            '.present_at((35.0 * mm, 10.0 * mm, 15.0 * mm))'
        ) in got.text.replace('\n', '')

    def test_a_trailing_comma_does_not_double(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom',)",
        )
        got = _edit(source)
        assert got.text.count('translation=True') == 1
        assert ',,' not in got.text

    def test_a_later_dimension_on_the_same_face_is_the_one_marked(self):
        source = PART + (
            "part.named_face('Box.top').dimension("
            "DimensionKind.LINEAR, 12.0 * mm, to='Box.bottom')\n"
        )
        got = _edit(source)
        later = got.text.index("DimensionKind.LINEAR, 12.0 * mm")
        flag = got.text.index('translation=True')
        assert later < flag
        assert got.text.count('translation=True') == 1

    def test_it_accepts_radial(self):
        source = PART.replace(
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom'",
            'DimensionKind.RADIAL, 4.5 * mm',
        )
        got = _edit(source)
        assert (
            'DimensionKind.RADIAL, 4.5 * mm, translation=True)'
            in got.text
        )

    def test_it_accepts_diameter(self):
        source = PART.replace(
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom'",
            'DimensionKind.DIAMETER, 8.0 * mm',
        )
        got = _edit(source)
        assert (
            'DimensionKind.DIAMETER, 8.0 * mm, translation=True)'
            in got.text
        )

    def test_it_accepts_diametral(self):
        source = PART.replace(
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom'",
            'DimensionKind.DIAMETRAL, 8.0 * mm',
        )
        got = _edit(source)
        assert (
            'DimensionKind.DIAMETRAL, 8.0 * mm, translation=True)'
            in got.text
        )

    def test_it_accepts_angular(self):
        source = PART.replace(
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom'",
            'DimensionKind.ANGULAR, 90.0',
        )
        got = _edit(source)
        assert (
            'DimensionKind.ANGULAR, 90.0, translation=True)'
            in got.text
        )

    def test_kind_keyword_is_still_linear(self):
        source = PART.replace(
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom')",
            "10.0 * mm, to='Box.bottom', kind=DimensionKind.LINEAR)",
        )
        got = _edit(source)
        assert 'translation=True)' in got.text

    def test_it_composes_with_plus_minus(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', plus_minus=0.1 * mm)",
        )
        got = _edit(source)
        assert "plus_minus=0.1 * mm, translation=True)" in got.text

    def test_it_composes_with_places(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', places=4)",
        )
        got = _edit(source)
        assert 'places=4, translation=True)' in got.text

    def test_it_composes_with_statistical(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', plus_minus=0.1 * mm, statistical=True)",
        )
        got = _edit(source)
        assert 'statistical=True, translation=True)' in got.text

    def test_it_composes_with_typical(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', typical=True)",
        )
        got = _edit(source)
        assert 'typical=True, translation=True)' in got.text

    def test_it_composes_with_equally_spaced(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', equally_spaced=True)",
        )
        got = _edit(source)
        assert 'equally_spaced=True, translation=True)' in got.text

    def test_it_composes_with_all_over(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', all_over=True)",
        )
        got = _edit(source)
        assert 'all_over=True, translation=True)' in got.text

    def test_it_composes_with_thru(self):
        source = PART.replace(
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom'",
            'DimensionKind.DIAMETRAL, 8.0 * mm, thru=True',
        )
        got = _edit(source)
        assert 'thru=True, translation=True)' in got.text

    def test_it_composes_with_envelope(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', envelope=True)",
        )
        got = _edit(source)
        assert 'envelope=True, translation=True)' in got.text

    def test_it_composes_with_free_state(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', free_state=True)",
        )
        got = _edit(source)
        assert 'free_state=True, translation=True)' in got.text

    def test_it_composes_with_projected(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', projected=True)",
        )
        got = _edit(source)
        assert 'projected=True, translation=True)' in got.text

    def test_it_composes_with_independency(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', independency=True)",
        )
        got = _edit(source)
        assert 'independency=True, translation=True)' in got.text

    def test_it_composes_with_tangent_plane(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', tangent_plane=True)",
        )
        got = _edit(source)
        assert 'tangent_plane=True, translation=True)' in got.text

    def test_it_composes_with_unequally_disposed(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', unequally_disposed=True)",
        )
        got = _edit(source)
        assert 'unequally_disposed=True, translation=True)' in got.text


class TestTheCallText:

    def test_the_examples_flag(self):
        assert flag_text() == 'translation=True'


class TestHint:

    def test_it_reads_a_size(self):
        hint = last_dimension_hint(PART, 'Box.top')
        assert hint.kind == 'LINEAR'
        assert hint.has_translation is False
        assert hint.is_size_or_angle is True
        assert hint.suitable is True

    def test_empty_source_has_no_hint(self):
        hint = last_dimension_hint(EMPTY, 'Box.top')
        assert hint.kind == ''
        assert hint.has_translation is False
        assert hint.suitable is False

    def test_already_translation_is_not_suitable(self):
        first = _edit()
        hint = last_dimension_hint(first.text, 'Box.top')
        assert hint.has_translation is True
        assert hint.suitable is False

    def test_an_angle_is_suitable(self):
        source = PART.replace(
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom'",
            'DimensionKind.ANGULAR, 90.0',
        )
        hint = last_dimension_hint(source, 'Box.top')
        assert hint.kind == 'ANGULAR'
        assert hint.is_size_or_angle is True
        assert hint.suitable is True

    def test_a_hole_is_not_suitable(self):
        source = PART.replace(
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom'",
            'DimensionKind.HOLE, 9.0 * mm',
        )
        hint = last_dimension_hint(source, 'Box.top')
        assert hint.kind == 'HOLE'
        assert hint.is_size_or_angle is False
        assert hint.suitable is False


class TestCompose:

    def test_it_composes_with_size_furniture_on_the_same_face(self):
        got = _edit(FURNITURE)
        assert 'translation=True' in got.text
        assert 'envelope=True' in got.text
        assert 'free_state=True' in got.text
        assert 'projected=True' in got.text
        assert 'independency=True' in got.text
        assert 'tangent_plane=True' in got.text
        assert 'unequally_disposed=True' in got.text
        assert 'between_from=' in got.text
        assert 'continuous_feature=True' in got.text
        assert 'all_around=True' in got.text
        assert 'all_over=True' in got.text
        assert 'typical=True' in got.text
        assert 'equally_spaced=True' in got.text
        assert got.text.count(".as_datum('A')") == 1
        assert got.text.count('.datum_target(1)') == 1
        assert got.text.count('.tolerance(') == 1

    def test_it_does_not_rewrite_the_nominal(self):
        got = _edit()
        assert '10.0 * mm' in got.text
        assert got.text.count('DimensionKind.LINEAR') == 1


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
        assert 'Declare a size or angle' in str(got)

    def test_already_translation(self):
        first = _edit()
        got = apply_placement(first.text, _place())
        assert isinstance(got, Refusal)
        assert 'already has a translation' in str(got)

    def test_ordinate_is_refused(self):
        source = PART.replace(
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom'",
            "'ORDINATE', 10.0 * mm",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'ordinate' in str(got)
        assert 'size or angle' in str(got)

    def test_baseline_is_refused(self):
        source = PART.replace(
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom'",
            "DimensionKind.BASELINE, 8.0 * mm, to='Box.bottom'",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'baseline' in str(got)

    def test_chain_is_refused(self):
        source = PART.replace(
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom'",
            "DimensionKind.CHAIN, 8.0 * mm, to='Box.bottom'",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'chain' in str(got)

    def test_origin_is_refused(self):
        source = PART.replace(
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom'",
            'DimensionKind.ORIGIN, 0.0 * mm',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'origin' in str(got)

    def test_hole_is_refused(self):
        source = PART.replace(
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom'",
            'DimensionKind.HOLE, 9.0 * mm',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'hole' in str(got)

    def test_ordinate_kind_keyword_is_refused(self):
        source = PART.replace(
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom')",
            "10.0 * mm, kind=DimensionKind.ORDINATE)",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'ordinate' in str(got)

    def test_missing_kind_is_refused(self):
        source = PART.replace(
            "DimensionKind.LINEAR, 10.0 * mm, to='Box.bottom')",
            '10.0 * mm)',
        )
        got = apply_placement(source, _place())
        assert isinstance(got, Refusal)
        assert 'no size or angle' in str(got)

    def test_translation_false_is_not_already_marked(self):
        source = PART.replace(
            "to='Box.bottom')",
            "to='Box.bottom', translation=False)",
        )
        got = apply_placement(source, _place())
        assert isinstance(got, SourceEdit)
        assert 'translation=True' in got.text

    def test_another_face_is_left_alone(self):
        got = apply_placement(PART, _place(face='Box.bottom'))
        assert isinstance(got, Refusal)
        assert 'Box.bottom' in str(got)
        assert 'no dimension' in str(got)
