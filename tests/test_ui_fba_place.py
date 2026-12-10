"""
tests/test_ui_fba_place.py
=========================
The Mark-as-FCF-basic payload. Cloud tier, no Qt.

The dialog (or a test) fills a ``FcfBasicPlacement``;
``fba_emit`` turns it into a ``basic=True``
keyword on the last ``.tolerance``. What is here is the
record and its refusals — a named face is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.fba_place import FcfBasicPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = FcfBasicPlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.label == 'basic'

    def test_it_strips_whitespace(self):
        got = FcfBasicPlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == 'basic'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            FcfBasicPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            FcfBasicPlacement(face='   ')
