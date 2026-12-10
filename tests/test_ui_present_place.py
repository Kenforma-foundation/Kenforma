"""
tests/test_ui_present_place.py
==============================
The Place-PMI-here payload. Cloud tier, no Qt.

The dialog (or a test) fills a ``PresentPlacement``;
``present_emit`` turns it into a ``.present_at`` chain. What is
here is the record and its refusals — a named face is required,
and the triple is finite millimetres.
"""

from __future__ import annotations

import pytest

from kenforma.ui.present_place import (
    DEFAULT_TEXT, PresentPlacement, default_text_point,
)


class TestTheRecord:

    def test_it_keeps_a_named_face_and_triple(self):
        got = PresentPlacement(face='Boss.top', x=35.0, y=10.0, z=15.0)
        assert got.face == 'Boss.top'
        assert got.text_point == (35.0, 10.0, 15.0)

    def test_it_defaults_to_the_readable_offset(self):
        got = PresentPlacement(face='Box.top')
        assert got.text_point == DEFAULT_TEXT

    def test_it_accepts_a_negative_offset(self):
        got = PresentPlacement(face='Box.top', x=-4.0, y=0.0, z=2.5)
        assert got.text_point == (-4.0, 0.0, 2.5)


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            PresentPlacement(face='', x=1.0, y=2.0, z=3.0)

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            PresentPlacement(face='   ')

    def test_a_word_is_not_a_coordinate(self):
        with pytest.raises(ValueError, match='X'):
            PresentPlacement(face='Box.top', x='left')

    def test_nan_is_not_a_coordinate(self):
        with pytest.raises(ValueError, match='Y'):
            PresentPlacement(face='Box.top', y=float('nan'))

    def test_inf_is_not_a_coordinate(self):
        with pytest.raises(ValueError, match='Z'):
            PresentPlacement(face='Box.top', z=float('inf'))


class TestDefaultTextPoint:

    def test_no_part_keeps_the_constant(self):
        assert default_text_point(None, 'Box.top') == DEFAULT_TEXT

    def test_no_face_keeps_the_constant(self):
        assert default_text_point(object(), '') == DEFAULT_TEXT

    def test_a_part_that_cannot_frame_keeps_the_constant(self):
        class Bare:
            pass

        assert default_text_point(Bare(), 'Box.top') == DEFAULT_TEXT
