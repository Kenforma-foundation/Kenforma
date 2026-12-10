"""
tests/test_ui_ori_place.py
=========================
The Mark-as-origin-circle payload. Cloud
tier, no Qt.

The dialog (or a test) fills an
``OriginCirclePlacement``; ``ori_emit``
turns it into ``DimensionKind.ORIGIN``
on the last ``.dimension``. What is here is
the record and its refusals — a named face
is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.ori_place import OriginCirclePlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = OriginCirclePlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.label == 'origin circle'

    def test_it_strips_whitespace(self):
        got = OriginCirclePlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == 'origin circle'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            OriginCirclePlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            OriginCirclePlacement(face='   ')
