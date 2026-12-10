"""
tests/test_ui_face_ops_emit.py
==============================
Writing ``part.thicken`` / ``offset_face`` / ``delete_face``
into the .kenforma source. Pure Python — no Qt, no OpenCASCADE.
"""

from __future__ import annotations

import ast
from types import SimpleNamespace

import pytest

from kenforma.ui.delete_face_emit import (
    apply_placement as apply_delete,
    call_text as delete_call,
)
from kenforma.ui.delete_face_place import DeleteFacePlacement
from kenforma.ui.offset_face_emit import (
    apply_placement as apply_offset,
    call_text as offset_call,
)
from kenforma.ui.offset_face_place import OffsetFacePlacement
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import SourceEdit
from kenforma.ui.thicken_emit import (
    apply_placement as apply_thicken,
    call_text as thicken_call,
)
from kenforma.ui.thicken_place import ThickenPlacement


PART = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='box')
Box = part.extrude(profile, depth=10.0 * mm, name='Box')
'''


def test_thicken_writes_the_call():
    got = apply_thicken(PART, ThickenPlacement(face='Box.top', thickness=2.0))
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    assert "part.thicken('Box.top', 2.0 * mm)" in got.text
    assert 'Placed thicken 2.0 mm on Box.top' in got.summary


def test_thicken_writes_side_and_flip():
    text = thicken_call(
        'part',
        ThickenPlacement(
            face='Box.top', thickness=2.0, side='midplane', flip=True,
            name='Coat'),
        'mm',
    )
    assert "side='midplane'" in text
    assert 'flip=True' in text
    assert "name='Coat'" in text
    assert 'thickness2' not in text


def test_thicken_writes_thickness2_when_both_sides_differ():
    text = thicken_call(
        'part',
        ThickenPlacement(
            face='Box.top', thickness=2.0, side='both',
            thickness2=3.0, name='Coat'),
        'mm',
    )
    assert "side='both'" in text
    assert 'thickness2=3.0 * mm' in text


def test_thicken_omits_thickness2_when_it_defaults_to_t():
    text = thicken_call(
        'part',
        ThickenPlacement(
            face='Box.top', thickness=2.0, side='both',
            thickness2=2.0),
        'mm',
    )
    assert "side='both'" in text
    assert 'thickness2' not in text


def test_dialog_labels_are_the_published_sentences():
    from kenforma.part.face_ops import (
        BOTH_SIDE_LABEL, FACE_OP_EDIT_NO_SPAN, MIDPLANE_SIDE_LABEL,
    )

    assert MIDPLANE_SIDE_LABEL == (
        'Midplane: total thickness T, split T/2 each side')
    assert BOTH_SIDE_LABEL == (
        'Both: T for the first side, T2 for the second, T2 defaults to T')
    assert FACE_OP_EDIT_NO_SPAN == (
        'Could not replace the feature call in the source.')


def test_features_menu_delete_face_accelerator():
    from pathlib import Path

    source = Path('kenforma/ui/mainwindow.py').read_text(encoding='utf-8')
    assert "act('De&lete Face…', self._place_delete_face_from_menu)" in source


def test_thicken_refuses_a_file_with_no_part():
    got = apply_thicken(
        'x = 1\n', ThickenPlacement(face='Box.top', thickness=2.0))
    assert isinstance(got, Refusal)
    assert 'no Part' in got.message


def test_thicken_placement_refuses_nonfinite_from_non_dialog_caller():
    for thickness in (float('nan'), float('inf'), float('-inf')):
        with pytest.raises(ValueError, match='positive thickness'):
            ThickenPlacement(face='Box.top', thickness=thickness)
    for t2 in (float('nan'), float('inf')):
        with pytest.raises(ValueError, match='positive thickness'):
            ThickenPlacement(
                face='Box.top', thickness=2.0, side='both', thickness2=t2)


def test_thicken_apply_placement_refuses_nonfinite_duck_without_writing():
    payloads = (
        SimpleNamespace(
            face='Box.top', thickness=float('inf'), side='one',
            flip=False, thickness2=None, name=''),
        SimpleNamespace(
            face='Box.top', thickness=float('nan'), side='one',
            flip=False, thickness2=None, name=''),
        SimpleNamespace(
            face='Box.top', thickness=2.0, side='both',
            flip=False, thickness2=float('inf'), name=''),
        SimpleNamespace(
            face='Box.top', thickness=2.0, side='both',
            flip=False, thickness2=float('nan'), name=''),
    )
    for payload in payloads:
        got = apply_thicken(PART, payload)
        assert isinstance(got, Refusal), got
        assert 'positive thickness' in got.message
        assert not isinstance(got, SourceEdit)
        assert getattr(got, 'text', '') == ''
        assert 'part.thicken(' not in PART
        assert 'inf' not in PART.lower()
        assert 'nan' not in PART.lower()


def test_offset_face_writes_the_call():
    got = apply_offset(
        PART, OffsetFacePlacement(face='Box.top', distance=2.0))
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    assert "part.offset_face('Box.top', 2.0 * mm)" in got.text


def test_offset_face_writes_a_negative_distance():
    text = offset_call(
        'part', OffsetFacePlacement(face='Box.top', distance=-1.5), 'mm')
    assert '-1.5 * mm' in text


def test_delete_face_writes_the_call():
    got = apply_delete(PART, DeleteFacePlacement(face='Box.top'))
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    assert "part.delete_face('Box.top')" in got.text
    assert 'Placed delete face on Box.top' in got.summary


def test_delete_face_pins_name_when_asked():
    text = delete_call(
        'part', DeleteFacePlacement(face='Box.top', name='Open'))
    assert "name='Open'" in text


def test_feature_edit_rewrites_thicken_thickness():
    from kenforma.ui.feature_edit import ThickenEdit, apply_edit

    source = PART + "\npart.thicken('Box.top', 2.0 * mm, name='Coat')\n"
    got = apply_edit(
        source,
        ThickenEdit(name='Coat', thickness=3.0, unit='mm',
                    faces=('Box.top',)),
        unit='mm',
    )
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    assert "3.0 * mm" in got.text
    assert "name='Coat'" in got.text


def test_feature_edit_writes_thickness2_for_both():
    from kenforma.ui.feature_edit import ThickenEdit, apply_edit

    source = PART + (
        "\npart.thicken('Box.top', 2.0 * mm, side='both', name='Coat')\n")
    got = apply_edit(
        source,
        ThickenEdit(name='Coat', thickness=2.0, thickness2=4.0,
                    unit='mm', faces=('Box.top',), side='both'),
        unit='mm',
    )
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    assert "thickness2=4.0 * mm" in got.text
    assert "side='both'" in got.text


def test_feature_edit_rewrites_offset_distance():
    from kenforma.ui.feature_edit import OffsetFaceEdit, apply_edit

    source = PART + "\npart.offset_face('Box.top', 2.0 * mm, name='Raise')\n"
    got = apply_edit(
        source,
        OffsetFaceEdit(name='Raise', distance=4.0, unit='mm',
                       faces=('Box.top',)),
        unit='mm',
    )
    assert isinstance(got, SourceEdit), got
    ast.parse(got.text)
    assert "4.0 * mm" in got.text
