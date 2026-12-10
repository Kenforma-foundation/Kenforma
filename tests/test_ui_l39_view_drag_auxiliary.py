"""
Batch L39 — dragging a view on a sheet that has an auxiliary view.

Cloud tier: no Qt, no OpenCASCADE. ``x.auxiliary_view(...)`` registers
one view on the sheet (``kenforma/drawing/view/auxiliary.py`` calls
``self.view(view)`` itself), so the editor has to count it, in source
order. Before this, the call count never matched ``len(drawing.views)``
on such a sheet and every drag on it was refused with a count the
editor had got wrong.

Only calls on the name bound to ``Drawing(...)`` count when the file
also calls ``add_sheet``: ``Drawing.views`` is the first sheet's list,
so a ``s2.view(...)`` on a sheet from ``d.add_sheet()`` must not be
lined up against it. A single-sheet file keeps every receiver, including
an alias ``s = d``, ``d.sheet``, and ``d.sheets[0]``.
"""

import ast

import pytest

from pathlib import Path

from kenforma.drawing.document import Drawing, DrawingSheet
from kenforma.ui import view_drag
from kenforma.ui.picking import Refusal
from kenforma.ui.view_drag import PositionEdit, apply_move

# QA2 #4329 N1: pin the refusal code against the receiver's real method
# name (the call the editor counts), not against view_drag's own
# constant, so renaming the constant's string fails here.
AUX_CODE = 'auxiliary_view'

AUX_SENTENCE = (
    "This auxiliary view is placed at a set distance from its parent, so "
    "it can't be dragged. Change its distance (distance=) in the drawing, "
    "or drag the parent view and it will follow.")

_HEAD = (
    "from kenforma.drawing import Drawing, OrthographicView\n"
    "d = Drawing(part)\n"
    "front = d.view(OrthographicView(part, projection='front', "
    "pos=(120, 90)))\n")
_AUX = ("d.auxiliary_view(front, face='Gusset.side_1', distance=36, "
        "label='A')\n")
_TOP = "d.view(OrthographicView(part, projection='top', pos=(120, 200)))\n"

# Views on the sheet, in order: front, top, auxiliary.
AUX_LAST = _HEAD + _TOP + 'aux = ' + _AUX
# front, auxiliary, top.
AUX_MIDDLE = _HEAD + 'aux = ' + _AUX + _TOP
# front, auxiliary, top, with the auxiliary call bound to no name.
AUX_BARE = _HEAD + _AUX + _TOP

SHEETS = [
    pytest.param(AUX_LAST, 1, 2, id='aux-last'),
    pytest.param(AUX_MIDDLE, 2, 1, id='aux-middle'),
    pytest.param(AUX_BARE, 2, 1, id='aux-unbound'),
]


@pytest.mark.parametrize('source, top, aux', SHEETS)
def test_the_top_view_moves(source, top, aux):
    edit = apply_move(source, top, 150.0, 210.0, view_count=3, label='top')

    assert isinstance(edit, PositionEdit), edit
    assert 'TOP_POS = (150.0, 210.0)' in edit.text
    assert "projection='top', pos=TOP_POS" in edit.text
    assert "projection='front', pos=(120, 90)" in edit.text
    assert _AUX in edit.text
    ast.parse(edit.text)


@pytest.mark.parametrize('source, top, aux', SHEETS)
def test_the_front_view_moves(source, top, aux):
    edit = apply_move(source, 0, 60.0, 80.0, view_count=3, label='front')

    assert isinstance(edit, PositionEdit), edit
    assert 'FRONT_POS = (60.0, 80.0)' in edit.text
    assert "projection='front', pos=FRONT_POS" in edit.text
    assert "projection='top', pos=(120, 200)" in edit.text


@pytest.mark.parametrize('source, top, aux', SHEETS)
def test_the_auxiliary_view_refuses_with_its_own_reason(source, top, aux):
    edit = apply_move(source, aux, 150.0, 210.0, view_count=3,
                      label='auxiliary')

    assert isinstance(edit, Refusal), edit
    assert edit.error_code == AUX_CODE
    assert Drawing.auxiliary_view.__name__ == AUX_CODE
    assert DrawingSheet.auxiliary_view.__name__ == AUX_CODE
    assert str(edit) == AUX_SENTENCE
    # Plain reason first: no keyword or call name before the fix.
    assert '=' not in edit.message and '(' not in edit.message
    assert 'auxiliary_view(' not in str(edit)


def test_a_loop_still_refuses_on_the_count():
    source = _HEAD + 'aux = ' + _AUX + (
        "for p in ('top', 'right'):\n"
        "    d.view(OrthographicView(part, projection=p, pos=(0, 0)))\n")

    edit = apply_move(source, 0, 60.0, 80.0, view_count=4, label='front')

    assert isinstance(edit, Refusal), edit
    assert edit.error_code != AUX_CODE
    assert 'This sheet has 4 views but the file makes 2' in edit.message


# One hand-placed view and one loop view on sheet 1, then a second sheet.
_LOOP_TOP = (
    "for p in ('top',):\n"
    "    d.view(OrthographicView(part, projection=p, pos=(0, 0)))\n")
_SHEET2 = "s2 = d.add_sheet()\n"
_S2_RIGHT = "s2.view(OrthographicView(part, projection='right', pos=(60, 60)))\n"
_S2_AUX = ("s2.auxiliary_view(front, face='Gusset.side_1', distance=20, "
           "label='B')\n")


@pytest.mark.parametrize('tail', [_S2_RIGHT, _S2_AUX],
                         ids=['sheet2-view', 'sheet2-auxiliary'])
def test_a_second_sheet_call_does_not_stand_in_for_a_loop_view(tail):
    # Sheet 1 has front and a loop-made top: 2 views. The file makes
    # front plus one call on sheet 2, which used to add up to 2 and let
    # a drag of the loop view rewrite the sheet-2 call.
    source = _HEAD + _LOOP_TOP + _SHEET2 + tail

    edit = apply_move(source, 1, 150.0, 210.0, view_count=2, label='top')

    assert isinstance(edit, Refusal), edit
    assert edit.error_code != AUX_CODE
    assert 'This sheet has 2 views but the file makes 1' in edit.message


def test_a_second_sheet_does_not_block_a_first_sheet_drag():
    source = _HEAD + _TOP + _SHEET2 + _S2_RIGHT + _S2_AUX

    edit = apply_move(source, 1, 150.0, 210.0, view_count=2, label='top')

    assert isinstance(edit, PositionEdit), edit
    assert "projection='top', pos=TOP_POS" in edit.text
    assert _S2_RIGHT in edit.text and _S2_AUX in edit.text
    ast.parse(edit.text)


def test_a_dotted_drawing_constructor_binds_the_name():
    source = (_HEAD.replace('d = Drawing(part)', 'd = kd.Drawing(part)')
              + _TOP + _SHEET2 + _S2_RIGHT)

    edit = apply_move(source, 1, 150.0, 210.0, view_count=2, label='top')

    assert isinstance(edit, PositionEdit), edit
    assert "projection='top', pos=TOP_POS" in edit.text


FALLBACKS = [
    pytest.param('d = make_drawing(part)', id='factory'),
    pytest.param('d = Drawing(part)\nd2 = Drawing(part)', id='two-drawings'),
    pytest.param('d = Drawing(part)\nd = d', id='rebound'),
]


@pytest.mark.parametrize('head', FALLBACKS)
def test_without_one_drawing_name_every_receiver_counts(head):
    # No single name to tell sheets apart by, so the count is the old
    # any-receiver count: sheet-2 calls are counted and the drag of a
    # 3-view sheet still lines up.
    source = (_HEAD.replace('d = Drawing(part)', head)
              + _TOP + _SHEET2 + _S2_RIGHT)

    assert view_drag._bound_drawing_name(ast.parse(source)) is None
    edit = apply_move(source, 1, 150.0, 210.0, view_count=3, label='top')

    assert isinstance(edit, PositionEdit), edit
    assert "projection='top', pos=TOP_POS" in edit.text


# Three sheet-1 receivers that main counted and a Name-only bind dropped.
_DRAW = (
    "from kenforma.drawing import Drawing, OrthographicView\n"
    "d = Drawing(part)\n")
SHEET1_RECEIVERS = [
    pytest.param('', 'd', id='bound-name'),
    pytest.param('s = d\n', 's', id='alias'),
    pytest.param('', 'd.sheet', id='sheet-attr'),
    pytest.param('', 'd.sheets[0]', id='sheets-zero'),
]


@pytest.mark.parametrize('prefix, recv', SHEET1_RECEIVERS)
@pytest.mark.parametrize('tail', ['', _SHEET2 + _S2_RIGHT],
                         ids=['one-sheet', 'two-sheet'])
def test_a_sheet1_receiver_still_drags(prefix, recv, tail):
    # ``d.view(...)``, ``s = d; s.view(...)``, ``d.sheet.view(...)``,
    # and ``d.sheets[0].view(...)`` are sheet 1. A single-sheet file
    # keeps main's any-receiver count; a two-sheet file still counts
    # them as the drawing and does not let the sheet-2 call stand in.
    source = (
        _DRAW + prefix
        + f"{recv}.view(OrthographicView(part, projection='front', "
          "pos=(120, 90)))\n"
        + f"{recv}.view(OrthographicView(part, projection='top', "
          "pos=(120, 200)))\n"
        + tail)

    edit = apply_move(source, 1, 150.0, 210.0, view_count=2, label='top')

    assert isinstance(edit, PositionEdit), edit
    assert "projection='top', pos=TOP_POS" in edit.text
    if tail:
        assert _S2_RIGHT in edit.text
    ast.parse(edit.text)


def test_shipped_drawings_count_the_same_with_the_binding(monkeypatch):
    files = sorted((Path(__file__).resolve().parents[1] / 'drawings')
                   .glob('*.kendraw'))
    assert len(files) >= 9
    for path in files:
        tree = ast.parse(path.read_text(encoding='utf-8'))
        assert view_drag._bound_drawing_name(tree) is not None, path.name
        bound = [v for v, _ in view_drag._registrations(tree)]
        with monkeypatch.context() as m:
            m.setattr(view_drag, '_bound_drawing_name', lambda tree: None)
            loose = [v for v, _ in view_drag._registrations(tree)]
        assert bound == loose and bound, path.name
