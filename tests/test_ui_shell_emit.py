"""
tests/test_ui_shell_emit.py
==========================
Writing ``part.shell`` into the .kenforma source.

The viewport is an editor for the file, so the test of Place
shell is what the file says afterwards. Pure Python — no Qt,
no OpenCASCADE.
"""

from __future__ import annotations

import ast
import re

import pytest

from kenforma.ui.picking import Refusal
from kenforma.ui.shell_emit import apply_placement, call_text
from kenforma.ui.shell_place import ShellPlacement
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

MM_ONLY_BOX = '''\
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm

part = Part(
    name='box',
    units=UnitSystem(length=mm, angle=degree),
    material=Material.aluminum(),
)

@part.sketch(part.XY_plane, name='outline')
def outline(sk):
    sk.polyline([(0 * mm, 0 * mm), (10 * mm, 0 * mm),
                 (10 * mm, 10 * mm), (0 * mm, 10 * mm)])
    return sk

part.extrude(outline, depth=10 * mm, name='Box')
'''


def _place(**kwargs):
    defaults = dict(face='Box.top', thickness=2.0)
    defaults.update(kwargs)
    return ShellPlacement(**defaults)


def _edit(source=PART, placement=None):
    placement = placement or _place()
    got = apply_placement(source, placement)
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    return got


class TestTheCallLandsInTheFile:

    def test_it_writes_part_shell_opening_the_face(self):
        got = _edit()
        assert "part.shell(2.0 * mm, openings='Box.top')" in got.text
        assert 'Placed shell 2.0 mm opening Box.top' in got.summary

    def test_a_closed_hollow_omits_openings(self):
        got = _edit(placement=_place(face='', openings=()))
        assert 'part.shell(2.0 * mm)' in got.text
        assert 'openings=' not in got.text.split('part.shell(')[1]
        assert got.summary == 'Placed shell 2.0 mm (closed)'

    def test_overrides_write_face_thickness(self):
        got = _edit(placement=_place(
            face='Box.top',
            face_thickness=(('Box.bottom', 3.0),)))
        assert "openings='Box.top'" in got.text
        assert "face_thickness={'Box.bottom': 3.0 * mm}" in got.text

    def test_it_sits_after_the_last_feature(self):
        got = _edit()
        assert got.text.index('part.extrude') < got.text.index('part.shell(')

    def test_an_inch_file_writes_inch(self):
        source = PART.replace('mm', 'inch')
        got = _edit(source, _place(thickness=0.0625))
        assert "openings='Box.top'" in got.text
        assert '0.0625 * inch' in got.text

    def test_a_bare_part_still_gets_the_call(self):
        got = _edit(EMPTY, _place())
        assert 'part.shell(' in got.text
        assert got.text.index('part = Part') < got.text.index('part.shell(')

    def test_it_does_not_pin_name(self):
        """The kernel auto-names Skin1; Edit Feature pins later."""
        got = _edit()
        assert 'name=' not in got.text.split('part.shell(')[1]


class TestTheCallText:

    def test_the_examples_form(self):
        assert call_text('part', _place(), 'mm') == (
            "part.shell(2.0 * mm, openings='Box.top')")

    def test_typed_inch_is_written_in_the_file_unit(self):
        assert call_text('part', _place(
            face_thickness=(('Box.bottom', 0.125, 'inch'),)), 'mm') == (
            "part.shell(2.0 * mm, openings='Box.top', "
            "face_thickness={'Box.bottom': 3.175 * mm})")

    def test_typed_in_is_never_emitted(self):
        text = call_text('part', _place(
            face_thickness=(('Box.bottom', 0.125, 'in'),)), 'mm')
        assert not re.search(r'\* in\b', text)
        assert not re.search(r'\* m\b', text)
        assert "face_thickness={'Box.bottom': 3.175 * mm}" in text

    def test_typed_m_is_never_emitted(self):
        text = call_text('part', _place(
            face_thickness=(('Box.bottom', 3.0, 'm'),)), 'mm')
        assert not re.search(r'\* m\b', text)
        assert "face_thickness={'Box.bottom': 3000.0 * mm}" in text

    def test_quarter_mm_into_meter_is_full_precision(self):
        assert call_text('part', _place(
            face_thickness=(('Box.bottom', 0.25, 'mm'),)), 'meter') == (
            "part.shell(2.0 * meter, openings='Box.top', "
            "face_thickness={'Box.bottom': 0.00025 * meter})")


class TestTypedInchOverrideUsesTheFileUnit:
    """mm-only file, type 0.125 inch in Place, then Run."""

    def test_place_inch_on_mm_only_file_round_trips(self):
        from kenforma.units import execute_kenforma_source

        got = _edit(MM_ONLY_BOX, _place(
            face='Box.top',
            face_thickness=(('Box.bottom', 0.125, 'inch'),)))
        assert not re.search(r'\* in\b', got.text)
        assert not re.search(r'\* m\b', got.text)
        assert "face_thickness={'Box.bottom': 3.175 * mm}" in got.text
        ast.parse(got.text)
        part = execute_kenforma_source(got.text)['part']
        shells = [feat for feat in part.features if feat.kind == 'shell']
        assert len(shells) == 1
        assert shells[0].params['face_thickness'] == {
            'Box.bottom': pytest.approx(0.003175, rel=1e-12),
        }

    def test_place_three_in_round_trips_through_part_shell(self):
        from kenforma.units import execute_kenforma_source

        got = _edit(MM_ONLY_BOX, _place(
            face='Box.top',
            face_thickness=(('Box.bottom', 3.0, 'in'),)))
        ast.parse(got.text)
        assert not re.search(r'\* in\b', got.text)
        assert "face_thickness={'Box.bottom': 76.2 * mm}" in got.text
        part = execute_kenforma_source(got.text)['part']
        shells = [feat for feat in part.features if feat.kind == 'shell']
        assert shells[0].params['face_thickness'] == {
            'Box.bottom': pytest.approx(0.0762, rel=1e-12),
        }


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
        assert got.message == 'No shell to write.'
        assert str(got).startswith('No shell to write.')

    def test_unknown_unit_alias_is_refused(self):
        got = apply_placement(PART, _place(
            face_thickness=(('Box.bottom', 0.25, 'MM'),)))
        assert isinstance(got, Refusal)
        assert str(got) == (
            "'MM' is not a known length unit. "
            'Use mm, inch, or meter for a face override.')
