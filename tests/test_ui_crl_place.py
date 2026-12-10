"""
tests/test_ui_crl_place.py
=========================
The Mark-as-circular-leader payload. Cloud
tier, no Qt.

The dialog (or a test) fills a
``CircularLeaderPlacement``; ``crl_emit``
turns it into ``DimensionKind.DIAMETRAL``
on the last ``.dimension``. What is here is
the record and its refusals — a named face
is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.crl_place import CircularLeaderPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = CircularLeaderPlacement(face='Cut1.wall')
        assert got.face == 'Cut1.wall'
        assert got.label == 'circular leader'

    def test_it_strips_whitespace(self):
        got = CircularLeaderPlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == 'circular leader'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            CircularLeaderPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            CircularLeaderPlacement(face='   ')
