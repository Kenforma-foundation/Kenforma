"""
tests/test_ui_bsl_place.py
=========================
The Mark-as-baseline-form payload. Cloud
tier, no Qt.

The dialog (or a test) fills a
``BaselineFormPlacement``; ``bsl_emit``
turns it into ``DimensionKind.BASELINE``
on the last ``.dimension``. What is here is
the record and its refusals — a named face
is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.bsl_place import BaselineFormPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = BaselineFormPlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.label == 'baseline form'

    def test_it_strips_whitespace(self):
        got = BaselineFormPlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == 'baseline form'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            BaselineFormPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            BaselineFormPlacement(face='   ')
