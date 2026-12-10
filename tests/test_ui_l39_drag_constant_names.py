"""
tests/test_ui_l39_drag_constant_names.py
========================================
L39 #56: dragging a sheet view or a dimension whose label starts with a
digit (or holds a character a Python name cannot, such as a superscript
or a diameter sign before a digit) promotes its literal to a constant
that parses. On main ``constant_name_for`` upper-cased the label as is,
so '2x hole spacing' became ``2X_HOLE_SPACING_POS = ...`` and the edited
part or sheet no longer compiled. Pure source edits; no Qt.
"""

from __future__ import annotations

import ast

import pytest

from kenforma.ui.dimension_drag import ParameterEdit, apply_resize
from kenforma.ui.view_drag import PositionEdit, apply_move, constant_name_for

PART = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')
Boss1 = part.extrude(profile, 6.0 * inch, name='Boss1')
'''
SIX_INCH_MM = 152.4

SHEET = '''\
from kenforma.drawing import Drawing
d = Drawing()
d.view(OrthographicView(part, projection='front', pos=(216, 180)))
'''

BAD = {
    'digit': '2x hole spacing',
    'diameter-digit': '\u230010 bore',
    'superscript': 'a\u00b2 area',
    'third-angle': '3rd angle',
}
KEEP = {'front': 'FRONT_POS', 'Section A-A': 'SECTION_A_A_POS',
        '\u00d810': '\u00d810_POS', 'view 1': 'VIEW_1_POS'}


def _parses(text):
    ast.parse(text)
    return True


@pytest.mark.parametrize('label', sorted(BAD.values()), ids=sorted(BAD))
def test_dimension_drag_writes_a_part_that_parses(label):
    edit = apply_resize(PART, SIX_INCH_MM, 158.75, label=label)
    assert isinstance(edit, ParameterEdit)
    assert edit.promoted
    assert edit.constant_name.isidentifier(), edit.constant_name
    assert f'{edit.constant_name} = 6.25 * inch' in edit.text
    assert _parses(edit.text)


@pytest.mark.parametrize('label', sorted(BAD.values()), ids=sorted(BAD))
def test_view_drag_writes_a_sheet_that_parses(label):
    edit = apply_move(SHEET, 0, 100.0, 90.0, view_count=1, label=label)
    assert isinstance(edit, PositionEdit)
    assert edit.promoted
    assert edit.constant_name.isidentifier(), edit.constant_name
    assert f'{edit.constant_name} = (100.0, 90.0)' in edit.text
    assert _parses(edit.text)


@pytest.mark.parametrize('label', sorted(BAD.values()), ids=sorted(BAD))
def test_the_name_keeps_the_label_words(label):
    name = constant_name_for(None, label, 0, set())
    assert name.isidentifier()
    words = [w for w in label.upper().replace('\u00b2', ' ').split()
             if w.isalpha()]
    assert all(w in name for w in words), (name, words)


@pytest.mark.parametrize('label', sorted(KEEP), ids=sorted(KEEP))
def test_names_that_already_parse_are_unchanged(label):
    assert constant_name_for(None, label, 0, set()) == KEEP[label]


def test_a_taken_name_still_gets_a_number():
    taken = {'_2X_HOLE_SPACING_POS'}
    assert constant_name_for(None, '2x hole spacing', 0, taken) == \
        '_2X_HOLE_SPACING_POS_2'
