"""
tests/test_ui_dmmc_place.py
==========================
The Mark-as-datum-MMC/LMC payload. Cloud tier, no Qt.

The dialog (or a test) fills a ``DatumMmcPlacement``;
``dmmc_emit`` turns it into a ``DatumReference`` with
``Modifier.MMC`` or ``Modifier.LMC`` on the last FCF
datum. What is here is the record and its refusals —
a named face and one modifier are required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.dmmc_place import KIND_LABELS, DatumMmcPlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = DatumMmcPlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.kind == 'MMC'
        assert got.label == 'datum MMC'

    def test_it_strips_whitespace(self):
        got = DatumMmcPlacement(face='  Box.top  ', kind='  LMC  ')
        assert got.face == 'Box.top'
        assert got.kind == 'LMC'
        assert got.label == 'datum LMC'

    def test_lmc_is_l(self):
        got = DatumMmcPlacement(face='Box.top', kind='lmc')
        assert got.kind == 'LMC'
        assert got.label == KIND_LABELS['LMC']

    def test_m_alias_is_mmc(self):
        got = DatumMmcPlacement(face='Box.top', kind='M')
        assert got.kind == 'MMC'
        assert got.label == 'datum MMC'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            DatumMmcPlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            DatumMmcPlacement(face='   ')

    def test_an_unknown_kind_is_refused(self):
        with pytest.raises(ValueError, match='MMC or LMC'):
            DatumMmcPlacement(face='Box.top', kind='RFS')
