"""
tests/test_ui_draft_place.py
===========================
The Place-draft payload. Cloud tier, no Qt.

The dialog (or a test) fills a ``DraftPlacement``;
``draft_emit`` turns it into a ``part.draft`` insertion. What
is here is the record and its refusals — a named face is
required, and a zero or ±90° angle is not a draft.
"""

from __future__ import annotations

import math

import pytest

from kenforma.ui.draft_place import DEFAULT_DIRECTION, DraftPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = DraftPlacement(face='Boss.side_0', angle=2.0)
        assert got.face == 'Boss.side_0'
        assert got.angle == pytest.approx(2.0)
        assert got.direction == DEFAULT_DIRECTION
        assert not got.writes_direction

    def test_a_negative_angle_is_a_draft(self):
        got = DraftPlacement(face='Boss.side_0', angle=-3.0)
        assert got.angle == pytest.approx(-3.0)

    def test_a_non_default_pull_is_written(self):
        got = DraftPlacement(
            face='Boss.side_0', angle=2.0, direction='+X')
        assert got.writes_direction
        assert got.direction == '+X'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            DraftPlacement(face='', angle=2.0)

    def test_zero_angle_is_refused(self):
        with pytest.raises(ValueError, match='non-zero'):
            DraftPlacement(face='Boss.side_0', angle=0.0)

    def test_ninety_degrees_is_refused(self):
        with pytest.raises(ValueError, match='±90'):
            DraftPlacement(face='Boss.side_0', angle=90.0)

    def test_a_radian_right_angle_is_refused(self):
        with pytest.raises(ValueError, match='±90'):
            DraftPlacement(
                face='Boss.side_0', angle=math.pi / 2.0,
                angle_unit='radian')
