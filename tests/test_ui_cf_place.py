"""
tests/test_ui_cf_place.py
=========================
The Mark-as-CF payload. Cloud tier, no Qt.

The dialog (or a test) fills a ``ContinuousFeaturePlacement``;
``cf_emit`` turns it into a ``continuous_feature=True`` keyword.
What is here is the record and its refusals — a named face
is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.cf_place import ContinuousFeaturePlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = ContinuousFeaturePlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.label == 'CF'

    def test_it_strips_whitespace(self):
        got = ContinuousFeaturePlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == 'CF'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            ContinuousFeaturePlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            ContinuousFeaturePlacement(face='   ')
