"""
tests/test_ui_mmc_place.py
=========================
The Mark-as-MMC/LMC payload. Cloud tier, no Qt.

The dialog (or a test) fills a ``MmcPlacement``;
``mmc_emit`` turns it into a ``modifier=Modifier.MMC``
or ``modifier=Modifier.LMC`` keyword on the last FCF
zone. What is here is the record and its refusals —
a named face and one modifier are required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.mmc_place import KIND_LABELS, MmcPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = MmcPlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.kind == 'MMC'
        assert got.label == 'MMC'

    def test_it_strips_whitespace(self):
        got = MmcPlacement(face='  Box.top  ', kind='  LMC  ')
        assert got.face == 'Box.top'
        assert got.kind == 'LMC'
        assert got.label == 'LMC'

    def test_lmc_is_l(self):
        got = MmcPlacement(face='Box.top', kind='lmc')
        assert got.kind == 'LMC'
        assert got.label == KIND_LABELS['LMC']

    def test_m_alias_is_mmc(self):
        got = MmcPlacement(face='Box.top', kind='M')
        assert got.kind == 'MMC'
        assert got.label == 'MMC'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            MmcPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            MmcPlacement(face='   ')

    def test_an_unknown_kind_is_refused(self):
        with pytest.raises(ValueError, match='MMC or LMC'):
            MmcPlacement(face='Box.top', kind='RFS')
