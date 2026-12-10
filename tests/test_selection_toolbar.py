"""
Selection context toolbar helpers — no display.

Status copy, which actions the bar offers, mouse-away geometry, and
feeding a selected pair into an existing MateSession. The widget half
lives in ``tests/test_ui_box_select_wiring.py``.
"""

from __future__ import annotations

from pathlib import Path

from kenforma.ui.mate_controller import MateSession
from kenforma.ui.named_face_model import FaceRow
from kenforma.ui.selection_toolbar import (
    ACTION_MATE,
    cursor_is_away,
    faces_selected_status,
    prefill_mate_session,
    toolbar_actions,
)


REPO = Path(__file__).resolve().parent.parent
MAINWINDOW = REPO / 'kenforma' / 'ui' / 'mainwindow.py'


def test_two_assembly_faces_name_ctrl_m():
    assert faces_selected_status(2, in_assembly=True) == (
        '2 faces selected. Ctrl+M opens the mate palette.')


def test_two_part_faces_have_no_mate_hint():
    assert faces_selected_status(2, in_assembly=False) == '2 faces selected.'


def test_one_face_is_singular():
    assert faces_selected_status(1, in_assembly=True) == '1 face selected.'


def test_three_plus_in_an_assembly_says_pick_two():
    assert faces_selected_status(3, in_assembly=True) == (
        '3 faces selected. Pick two for a mate.')
    assert faces_selected_status(40, in_assembly=True) == (
        '40 faces selected. Pick two for a mate.')


def test_three_plus_in_a_part_run_has_no_mate_hint():
    assert faces_selected_status(3, in_assembly=False) == '3 faces selected.'


def test_mate_is_offered_only_for_a_two_face_assembly_pair():
    assert toolbar_actions(
        n_faces=2, in_assembly=True, mate_active=False) == (ACTION_MATE,)
    assert toolbar_actions(
        n_faces=2, in_assembly=True, mate_active=True) == ()
    assert toolbar_actions(
        n_faces=2, in_assembly=False, mate_active=False) == ()
    assert toolbar_actions(
        n_faces=1, in_assembly=True, mate_active=False) == ()
    assert toolbar_actions(
        n_faces=3, in_assembly=True, mate_active=False) == ()


def test_cursor_over_the_bar_is_not_away():
    assert cursor_is_away(10, 10, 80, 40, 20, 20) is False


def test_cursor_just_outside_stays_until_the_dismiss_distance():
    assert cursor_is_away(10, 10, 80, 40, 90, 25, distance_px=80) is False
    assert cursor_is_away(10, 10, 80, 40, 200, 25, distance_px=80) is True


def _lookup(instance_name, identifier):
    return FaceRow(identifier=identifier, kind='planar', status='active')


def test_prefill_loads_both_session_slots():
    session = MateSession(face_lookup=_lookup)
    pair = (('plate_bottom', 'Plate.top'), ('plate_top', 'Plate.bottom'))
    assert prefill_mate_session(session, pair) is True
    assert [(p.instance_name, p.identifier) for p in session.picks] == list(
        pair)


def test_prefill_leaves_a_session_that_already_has_picks():
    session = MateSession(face_lookup=_lookup)
    pair = (('plate_bottom', 'Plate.top'), ('plate_top', 'Plate.bottom'))
    assert prefill_mate_session(session, pair) is True
    other = (('plate_bottom', 'Plate.bottom'), ('plate_top', 'Plate.top'))
    assert prefill_mate_session(session, other) is True
    assert session.picks[0].identifier == 'Plate.top'


def test_prefill_skips_a_missing_pair():
    session = MateSession(face_lookup=_lookup)
    assert prefill_mate_session(session, None) is False
    assert session.state == 'empty'


def test_dead_quick_mate_helpers_are_gone_from_source():
    text = MAINWINDOW.read_text(encoding='utf-8')
    assert '_schedule_quick_mates' not in text
    assert '_offer_quick_mates' not in text
    assert '_cancel_pending_quick_mates' not in text
