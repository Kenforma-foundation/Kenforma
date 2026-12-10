"""l39_382: Move/Rotate Face unit hints never offer a wrong-size or refused number.

Before: every unit token got 'Type N, not N <unit>.', so '10 in' in a mm
file offered 10 (mm), '30 deg' in a radian file offered 30 (rad), and
'0 mm' / '95 deg' offered a number the next try refused. Now the field's
own unit drops the unit, another unit of the same kind shows the
converted number, and the field's range refusal wins, as Sketch
Pattern does. Qt-free.
"""
from __future__ import annotations

import pytest

from kenforma.ui.product_face_moves import (
    MIN_DISTANCE,
    FaceMoveSpec,
    angle_needed,
    distance_needed,
    validate_face_move,
)

FACES = ('Boss.top',)


def _move(text, unit='mm'):
    issue = validate_face_move(FaceMoveSpec(
        mode='move', faces=FACES, distance=text, length_unit=unit))
    assert issue is not None and issue.field == 'distance'
    return issue.message


def _rotate(text, unit='degree'):
    issue = validate_face_move(FaceMoveSpec(
        mode='rotate', faces=FACES, angle=text, angle_unit=unit,
        axis_kind='edge', edge='E1'))
    assert issue is not None and issue.field == 'angle'
    return issue.message


def _origin(text, unit='mm'):
    issue = validate_face_move(FaceMoveSpec(
        mode='rotate', faces=FACES, angle='30', origin_x=text,
        length_unit=unit))
    assert issue is not None and issue.field == 'origin_x'
    return issue.message


@pytest.mark.parametrize('text, unit, expected', [
    ('10 mm', 'mm', 'Enter a number (mm) without the unit. Type 10, not 10 mm.'),
    ('10 in', 'mm', 'Distance is in mm. Type 254 for 10 in.'),
    ('2 cm', 'mm', 'Distance is in mm. Type 20 for 2 cm.'),
    ('10 mm', 'in', 'Distance is in inches. Type about 0.3937 for 10 mm.'),
    ('10 in', 'in', 'Enter a number (in) without the unit. Type 10, not 10 in.'),
    ('5 kg', 'mm', 'Distance is in mm. Type a number with no unit.'),
])
def test_distance_hint_is_never_the_wrong_size(text, unit, expected):
    assert _move(text, unit) == expected


@pytest.mark.parametrize('text, unit, expected', [
    ('0 mm', 'mm', distance_needed('mm')),
    ('0.0001 mm', 'mm', MIN_DISTANCE),
    ('0 in', 'in', distance_needed('in')),
    ('0 in', 'mm', '0 in is 0 mm. ' + distance_needed('mm')),
])
def test_distance_hint_never_offers_a_refused_number(text, unit, expected):
    assert _move(text, unit) == expected
    assert 'Type 0' not in _move(text, unit)


@pytest.mark.parametrize('text, unit, expected', [
    ('30 deg', 'degree',
     'Enter a number (degree) without the unit. Type 30, not 30 deg.'),
    ('30°', 'degree',
     'Enter a number (degree) without the unit. Type 30, not 30°.'),
    ('1 rad', 'degree', 'Angle is in degrees. Type about 57.296 for 1 rad.'),
    ('30 deg', 'radian', 'Angle is in radians. Type about 0.5236 for 30 deg.'),
    ('1 rad', 'radian',
     'Enter a number (radian) without the unit. Type 1, not 1 rad.'),
    ('10 mm', 'degree', 'Angle is in degrees. Type a number with no unit.'),
])
def test_angle_hint_is_never_the_wrong_size(text, unit, expected):
    assert _rotate(text, unit) == expected


@pytest.mark.parametrize('text, unit', [
    ('95 deg', 'degree'), ('-95 deg', 'degree'), ('0 deg', 'degree'),
    ('2 rad', 'radian'), ('90°', 'degree'),
])
def test_angle_hint_never_offers_a_refused_number(text, unit):
    message = _rotate(text, unit)
    assert message == angle_needed(unit)
    assert 'Type' not in message


@pytest.mark.parametrize('text, unit', [
    ('95 deg', 'radian'), ('2 rad', 'degree'),
])
def test_converted_out_of_range_angle_names_the_range(text, unit):
    message = _rotate(text, unit)
    assert message.endswith(angle_needed(unit))
    assert 'Type' not in message


@pytest.mark.parametrize('text, expected', [
    ('5 mm', 'Enter a number (mm) without the unit. Type 5, not 5 mm.'),
    ('5 in', 'Origin is in mm. Type 127 for 5 in.'),
    ('5 kg', 'Origin is in mm. Type a number with no unit.'),
])
def test_origin_hint_is_never_the_wrong_size(text, expected):
    assert _origin(text) == expected


def test_bare_numbers_still_pass_and_refuse_as_before():
    assert validate_face_move(FaceMoveSpec(
        mode='move', faces=FACES, distance='-5')) is None
    assert _move('0') == distance_needed('mm')
    assert _move('0.0001') == MIN_DISTANCE
    assert _rotate('95') == angle_needed('degree')
    assert _rotate('2', 'radian') == angle_needed('radian')
    assert validate_face_move(FaceMoveSpec(
        mode='rotate', faces=FACES, angle='30', axis_kind='edge',
        edge='E1')) is None
