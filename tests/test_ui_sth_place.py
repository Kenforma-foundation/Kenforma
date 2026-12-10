"""
tests/test_ui_sth_place.py
=========================
The Mark-as-ST-hexagon payload. Cloud
tier, no Qt.

The dialog (or a test) fills a
``StatisticalHexagonPlacement``; ``sth_emit``
turns it into a ``statistical=True`` keyword
on the last ``.dimension``. What is here is
the record and its refusals — a named face
is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.sth_place import StatisticalHexagonPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = StatisticalHexagonPlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.label == 'ST hexagon'

    def test_it_strips_whitespace(self):
        got = StatisticalHexagonPlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == 'ST hexagon'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            StatisticalHexagonPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            StatisticalHexagonPlacement(face='   ')
