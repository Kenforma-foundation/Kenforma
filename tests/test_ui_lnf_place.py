"""
tests/test_ui_lnf_place.py
=========================
The Mark-as-linear-form payload. Cloud
tier, no Qt.

The dialog (or a test) fills a
``LinearFormPlacement``; ``lnf_emit``
turns it into ``DimensionKind.LINEAR``
on the last ``.dimension``. What is here is
the record and its refusals — a named face
is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.lnf_place import LinearFormPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = LinearFormPlacement(face='Box.top')
        assert got.face == 'Box.top'
        assert got.label == 'linear form'

    def test_it_strips_whitespace(self):
        got = LinearFormPlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == 'linear form'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            LinearFormPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            LinearFormPlacement(face='   ')
