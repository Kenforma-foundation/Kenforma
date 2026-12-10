"""
tests/test_ui_datum_place.py
===========================
The Mark-as-datum payload. Cloud tier, no Qt.

The dialog (or a test) fills a ``DatumPlacement``;
``datum_emit`` turns it into a ``part.named_face(...).as_datum``
insertion. What is here is the record and its refusals — a named
face is required, and I/O/Q are not Y14.5 letters.
"""

from __future__ import annotations

import pytest

from kenforma.ui.datum_place import (
    DATUM_LETTERS, DatumPlacement, next_datum_letter,
)


class TestTheRecord:

    def test_it_keeps_a_named_face_and_letter(self):
        got = DatumPlacement(face='Boss.top', letter='A')
        assert got.face == 'Boss.top'
        assert got.letter == 'A'

    def test_it_normalises_the_letter(self):
        got = DatumPlacement(face='Boss.top', letter=' b ')
        assert got.letter == 'B'

    def test_default_letter_is_a(self):
        assert DatumPlacement(face='Boss.top').letter == 'A'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            DatumPlacement(face='', letter='A')

    def test_i_is_reserved(self):
        with pytest.raises(ValueError, match='I, O and Q'):
            DatumPlacement(face='Boss.top', letter='I')

    def test_a_word_is_not_a_letter(self):
        with pytest.raises(ValueError, match='single letter'):
            DatumPlacement(face='Boss.top', letter='AA')


class TestNextLetter:

    def test_first_is_a(self):
        assert next_datum_letter(()) == 'A'

    def test_it_skips_used_and_reserved(self):
        assert next_datum_letter(['A', 'B']) == 'C'
        assert 'I' not in DATUM_LETTERS
        assert next_datum_letter(['A', 'B', 'C', 'D', 'E', 'F', 'G', 'H']) == 'J'

    def test_exhausted_raises(self):
        with pytest.raises(ValueError, match='already used'):
            next_datum_letter(DATUM_LETTERS)
