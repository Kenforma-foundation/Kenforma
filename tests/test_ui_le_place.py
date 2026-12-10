"""
tests/test_ui_le_place.py
=========================
The Mark-as-leader-elbow payload. Cloud tier, no Qt.

The dialog (or a test) fills a ``LeaderElbowPlacement``;
``le_emit`` turns it into a ``all_around=True`` keyword.
What is here is the record and its refusals — a named face
is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.le_place import LeaderElbowPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = LeaderElbowPlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.label == '○'

    def test_it_strips_whitespace(self):
        got = LeaderElbowPlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == '○'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            LeaderElbowPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            LeaderElbowPlacement(face='   ')
