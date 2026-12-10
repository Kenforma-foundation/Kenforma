"""
tests/test_ui_cfh_place.py
==========================
The Mark-as-CF-hexagon payload. Cloud tier, no Qt.

The dialog (or a test) fills a ``ContinuousFeatureHexagonPlacement``;
``cfh_emit`` turns it into a ``continuous_feature=True`` keyword.
What is here is the record and its refusals — a named face
is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.cfh_place import ContinuousFeatureHexagonPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = ContinuousFeatureHexagonPlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.label == '⬡'

    def test_it_strips_whitespace(self):
        got = ContinuousFeatureHexagonPlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == '⬡'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            ContinuousFeatureHexagonPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            ContinuousFeatureHexagonPlacement(face='   ')
