"""Move / Rotate Face in a micrometre document (#4397 UI LOW FU).

Andrew approved ``um`` as a public ``kenforma.units`` name (2026-11-25).
A ``UnitSystem('um', ...)`` part now reads as ``um`` in Move Face, a
plain number is micrometres, converted offers and refusals say ``µm``,
and the emitted call binds ``um`` and builds. Offscreen only.
"""

from __future__ import annotations

import pytest

import kenforma.units as units
from kenforma.ui.picking import Refusal
from kenforma.ui.product_extrude_conditions import (
    _canonical_length_name,
    document_length_unit,
)
from kenforma.ui.product_face_moves import (
    MIN_DISTANCE,
    MODE_MOVE,
    MODE_ROTATE,
    _to_mm,
    apply_face_move_to_window,
    default_rotate_axis,
    distance_needed,
    origin_needed,
    units_for_window,
)
from tests.test_ui_product_face_moves import (
    INCH_DOC,
    FaceMoveHost,
    _compile_exec,
    _run,
    _seed_text,
    _spec,
    _teardown,
    qapp,  # noqa: F401  (fixture)
)

UM_DOC = INCH_DOC.replace(
    'import UnitSystem, inch, mm, degree',
    'import UnitSystem, um, mm, degree',
).replace("UnitSystem('inch', 'degree')", "UnitSystem('um', 'degree')")


def _last(source: str, verb: str) -> str:
    return [row for row in source.splitlines() if verb in row][-1]


def test_um_is_a_public_length_unit():
    assert 'um' in units.__all__
    assert units.Q_(1.0, units.um).to('mm').magnitude == pytest.approx(0.001)


@pytest.mark.parametrize('spelling', ['um', 'µm', 'μm', 'micrometre',
                                      'micrometer', 'micron'])
def test_micrometre_spellings_convert_to_mm(spelling):
    assert _canonical_length_name(spelling) == 'um'
    assert _to_mm(5.0, spelling) == pytest.approx(0.005)


def test_a_micrometre_document_reads_as_um():
    assert UM_DOC != INCH_DOC
    part = _run(UM_DOC)
    assert document_length_unit(UM_DOC, part) == 'um'
    assert units_for_window(None, UM_DOC, part) == ('um', 'degree')


def test_move_face_emits_um_and_builds():
    host = FaceMoveHost(UM_DOC)
    edit = apply_face_move_to_window(
        host, _spec(distance='5', length_unit='um', name=''))
    assert not isinstance(edit, Refusal), edit
    assert _last(host._source, 'move_face') == (
        "part.move_face('Boss.top', (0 * um, 0 * um, 5 * um))")
    _compile_exec(host._source)


def test_rotate_face_origin_is_in_um_and_builds():
    host = FaceMoveHost(UM_DOC)
    origin, letter = default_rotate_axis(
        host._last_part, ('Boss.top',), 'um')
    edit = apply_face_move_to_window(host, _spec(
        mode=MODE_ROTATE, angle='15', length_unit='um',
        origin_x=_seed_text(origin[0]), origin_y=_seed_text(origin[1]),
        origin_z=_seed_text(origin[2]), direction=letter, name=''))
    assert not isinstance(edit, Refusal), edit
    line = _last(host._source, 'rotate_face')
    assert '* um' in line and '* mm' not in line
    _compile_exec(host._source)


def test_refusals_name_the_unit_as_um_symbol():
    assert distance_needed('um') == 'Distance must be a non-zero number in µm.'
    assert origin_needed('um') == 'Origin must be a number in µm.'
    assert distance_needed('mm') == 'Distance must be a non-zero number in mm.'
    assert origin_needed('inch') == 'Origin must be a number in inch.'


def test_live_dialog_in_a_micrometre_document(qapp):  # noqa: F811
    from kenforma.ui.product_face_moves_dialog import FaceMovesDialog

    host = FaceMoveHost(UM_DOC)
    dlg = FaceMovesDialog(window=host, mode=MODE_MOVE)
    try:
        dlg.set_checked_faces(['Boss.top'])
        dlg.set_distance('0')
        assert dlg.commit() is False
        assert dlg._note.text() == (
            'Distance must be a non-zero number in µm.')
        dlg.set_distance('0.5')  # 0.0005 mm is under the floor
        assert dlg._ok.isEnabled() is False
        assert dlg._note.text() == 'Distance must be at least 1 µm.'
        dlg.set_distance('5 mm')
        assert dlg._ok.isEnabled() is False
        assert dlg._note.text() == 'Distance is in µm. Type 5000 for 5 mm.'
        dlg.set_distance('5')
        assert dlg._ok.isEnabled() is True
        assert dlg.commit() is True
        assert _last(host._source, 'move_face') == (
            "part.move_face('Boss.top', (0 * um, 0 * um, 5 * um))")
    finally:
        _teardown(dlg)
