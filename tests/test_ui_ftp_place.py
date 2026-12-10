"""
tests/test_ui_ftp_place.py
=========================
The Mark-as-FCF-tangent-plane payload. Cloud tier, no Qt.

The dialog (or a test) fills a ``FcfTangentPlanePlacement``;
``ftp_emit`` turns it into a ``tangent_plane=True``
keyword on the last ``.tolerance``. What is here is the
record and its refusals — a named face is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.ftp_place import FcfTangentPlanePlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = FcfTangentPlanePlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.label == 'tangent_plane'

    def test_it_strips_whitespace(self):
        got = FcfTangentPlanePlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == 'tangent_plane'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            FcfTangentPlanePlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            FcfTangentPlanePlacement(face='   ')
