"""
tests/test_ui_msz_place.py
=========================
The Mark-as-MMC/LMC-size payload. Cloud
tier, no Qt.

The dialog (or a test) fills a
``MmcSizePlacement``; ``msz_emit``
turns it into an ``mmc=True`` or
``lmc=True`` keyword on the last
``.dimension``. What is here is the
record and its refusals — a named
face and MMC or LMC are required.
"""

from __future__ import annotations

import pytest

from kenforma.ui.msz_place import MmcSizePlacement


class TestTheRecord:

    def test_it_keeps_a_named_face(self):
        got = MmcSizePlacement(face='Boss.top')
        assert got.face == 'Boss.top'
        assert got.kind == 'mmc'
        assert got.label == 'MMC size'

    def test_it_strips_whitespace(self):
        got = MmcSizePlacement(face='  Box.top  ', kind='LMC')
        assert got.face == 'Box.top'
        assert got.kind == 'lmc'
        assert got.label == 'LMC size'

    def test_it_accepts_aliases(self):
        assert MmcSizePlacement(face='Box.top', kind='m').kind == 'mmc'
        assert MmcSizePlacement(face='Box.top', kind='least').kind == 'lmc'


class TestRefusals:

    def test_empty_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            MmcSizePlacement(face='')

    def test_whitespace_is_not_a_face(self):
        with pytest.raises(ValueError, match='named face'):
            MmcSizePlacement(face='   ')

    def test_rfs_is_not_a_condition(self):
        with pytest.raises(ValueError, match='MMC or LMC'):
            MmcSizePlacement(face='Box.top', kind='RFS')
