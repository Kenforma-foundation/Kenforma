"""
tests/test_ui_btwe_place.py
===========================
The Mark-as-between-A/B payload. Cloud tier, no Qt.

The dialog (or a test) fills a ``BetweenExtremitiesPlacement``;
``btwe_emit`` turns it into ``between_from`` / ``between_to``
keywords. What is here is the record and its refusals — a
named face is required, both letters or neither, A–Z,
I/O/Q reserved, and the two letters must differ.
"""

from __future__ import annotations

import pytest

from kenforma.ui.btwe_place import BetweenExtremitiesPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face_and_the_pair(self):
        got = BetweenExtremitiesPlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.between_from == 'A'
        assert got.between_to == 'B'
        assert got.label == '↔ A/B'

    def test_it_strips_whitespace(self):
        got = BetweenExtremitiesPlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == '↔ A/B'

    def test_it_normalises_the_letters(self):
        got = BetweenExtremitiesPlacement(
            face='Boss.top', between_from=' c ', between_to=' d ')
        assert got.between_from == 'C'
        assert got.between_to == 'D'
        assert got.label == '↔ C/D'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            BetweenExtremitiesPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            BetweenExtremitiesPlacement(face='   ')

    def test_empty_from_is_not_a_letter(self):
        with pytest.raises(ValueError, match='between_from'):
            BetweenExtremitiesPlacement(
                face='Boss.top', between_from='', between_to='B')

    def test_empty_to_is_not_a_letter(self):
        with pytest.raises(ValueError, match='between_to'):
            BetweenExtremitiesPlacement(
                face='Boss.top', between_from='A', between_to='')

    def test_i_is_reserved(self):
        with pytest.raises(ValueError, match='between_from'):
            BetweenExtremitiesPlacement(
                face='Boss.top', between_from='I', between_to='B')

    def test_o_is_reserved(self):
        with pytest.raises(ValueError, match='between_to'):
            BetweenExtremitiesPlacement(
                face='Boss.top', between_from='A', between_to='O')

    def test_q_is_reserved(self):
        with pytest.raises(ValueError, match='between_from'):
            BetweenExtremitiesPlacement(
                face='Boss.top', between_from='Q', between_to='B')

    def test_the_same_letter_twice_is_refused(self):
        with pytest.raises(ValueError, match='distinct'):
            BetweenExtremitiesPlacement(
                face='Boss.top', between_from='A', between_to='A')

    def test_a_word_is_not_a_letter(self):
        with pytest.raises(ValueError, match='between_from'):
            BetweenExtremitiesPlacement(
                face='Boss.top', between_from='AA', between_to='B')

    def test_a_digit_is_not_a_letter(self):
        with pytest.raises(ValueError, match='between_from'):
            BetweenExtremitiesPlacement(
                face='Boss.top', between_from='1', between_to='B')
