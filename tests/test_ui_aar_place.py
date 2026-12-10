"""
tests/test_ui_aar_place.py
=========================
The Mark-as-angular-arc payload. Cloud
tier, no Qt.

The dialog (or a test) fills a
``AngularArcPlacement``; ``aar_emit``
turns it into ``DimensionKind.ANGULAR``
on the last ``.dimension``. What is here is
the record and its refusals — a named face
is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.aar_place import AngularArcPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = AngularArcPlacement(face='Box.top')
        assert got.face == 'Box.top'
        assert got.label == 'angular arc'

    def test_it_strips_whitespace(self):
        got = AngularArcPlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == 'angular arc'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            AngularArcPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            AngularArcPlacement(face='   ')
