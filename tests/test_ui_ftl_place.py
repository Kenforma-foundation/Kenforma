"""
tests/test_ui_ftl_place.py
=========================
The Mark-as-FCF-translation payload. Cloud tier, no Qt.

The dialog (or a test) fills a ``FcfTranslationPlacement``;
``ftl_emit`` turns it into a ``translation=True`` keyword
on the last ``.tolerance``. What is here is the record
and its refusals — a named face is required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.ftl_place import FcfTranslationPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = FcfTranslationPlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.label == 'translation'

    def test_it_strips_whitespace(self):
        got = FcfTranslationPlacement(face='  Box.top  ')
        assert got.face == 'Box.top'
        assert got.label == 'translation'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            FcfTranslationPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            FcfTranslationPlacement(face='   ')
