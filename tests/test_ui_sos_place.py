"""
tests/test_ui_sos_place.py
=========================
The Mark-as-shared-origin-stack payload. Cloud
tier, no Qt.

The dialog (or a test) fills a
``SharedOriginStackPlacement``; ``sos_emit``
turns it into ``DimensionKind.BASELINE``
on the last ``.dimension``. What is here is
the record and its refusals — a named face
is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.sos_place import SharedOriginStackPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = SharedOriginStackPlacement(face='Box.top')
        assert got.face == 'Box.top'
        assert got.label == 'shared-origin stack'

    def test_it_strips_whitespace(self):
        got = SharedOriginStackPlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == 'shared-origin stack'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            SharedOriginStackPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            SharedOriginStackPlacement(face='   ')
