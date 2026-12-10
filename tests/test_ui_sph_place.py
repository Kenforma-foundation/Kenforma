"""
tests/test_ui_sph_place.py
==========================
The Mark-as-spherical payload. Cloud tier, no Qt.

The dialog (or a test) fills a ``SphericalPlacement``;
``sph_emit`` turns it into a ``spherical=True`` keyword.
What is here is the record and its refusals — a named face
is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.sph_place import SphericalPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = SphericalPlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.label == 'SPH'

    def test_it_strips_whitespace(self):
        got = SphericalPlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == 'SPH'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            SphericalPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            SphericalPlacement(face='   ')
