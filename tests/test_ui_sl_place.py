"""
tests/test_ui_sl_place.py
=========================
The Mark-as-MAX/MIN payload. Cloud tier, no Qt.

The dialog (or a test) fills a ``SingleLimitPlacement``;
``sl_emit`` turns it into a ``maximum=True`` or
``minimum=True`` keyword. What is here is the record and
its refusals — a named face and one suffix are required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.sl_place import KIND_LABELS, SingleLimitPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = SingleLimitPlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.kind == 'maximum'
        assert got.label == 'MAX'

    def test_it_strips_whitespace(self):
        got = SingleLimitPlacement(face='  Box.top  ', kind='  MIN  ')
        assert got.face == 'Box.top'
        assert got.kind == 'minimum'
        assert got.label == 'MIN'

    def test_minimum_is_min(self):
        got = SingleLimitPlacement(face='Box.top', kind='minimum')
        assert got.kind == 'minimum'
        assert got.label == KIND_LABELS['minimum']

    def test_max_alias_is_maximum(self):
        got = SingleLimitPlacement(face='Box.top', kind='MAX')
        assert got.kind == 'maximum'
        assert got.label == 'MAX'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            SingleLimitPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            SingleLimitPlacement(face='   ')

    def test_an_unknown_kind_is_refused(self):
        with pytest.raises(ValueError, match='maximum or minimum'):
            SingleLimitPlacement(face='Box.top', kind='limit')
