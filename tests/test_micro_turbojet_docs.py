"""
tests/test_micro_turbojet_docs.py
=================================
The notes under ``docs/micro-turbojet-2026-09-25/`` must say what
the shipped example does. This file is on ``TARGETED_SUBSET``
because it reads ``docs/``. Rebuild pins live in
``tests/test_micro_turbojet.py`` and do not open that path.
"""

from __future__ import annotations

import re
from pathlib import Path


REPO = Path(__file__).parent.parent
DOCS = REPO / 'docs' / 'micro-turbojet-2026-09-25' / 'README.md'
ASSEMBLY = (
    REPO / 'examples' / 'micro_turbojet' / 'micro_turbojet.kenforma'
)


def test_the_doc_and_the_file_header_agree():
    doc = DOCS.read_text(encoding='utf-8')
    header = ASSEMBLY.read_text(encoding='utf-8').split('import math', 1)[0]
    for text in (doc, header):
        assert 'SHAFT_DIA' in text
        assert 'CASING_LENGTH' in text
        assert 'named face' in text.lower() or 'named faces' in text.lower()
        assert 'not a flight engine' in text.lower()
        assert 'WHEEL_DIA' in text
        assert 'examples/micro_turbojet/micro_turbojet.kenforma' in text
    assert 'lofted' in header.lower()
    assert 'lofted' in doc.lower()
    assert 'axial-flow' in header.lower()
    assert 'axial-flow' in doc.lower()
    assert 'radial' in doc.lower() and 'vaned' in doc.lower()
    assert 'disk' in doc.lower() or 'r–θ' in doc.lower() or 'r-θ' in doc.lower()
    assert '2026-10-13' not in doc
    assert 'silent' not in doc.lower()
    assert 'centrifugal' not in doc.lower()
    assert 'impeller' not in doc.lower()
    assert 'fast-fuse' not in doc.lower()
    assert 'twelve-blade' in doc.lower()
    assert 'eight vanes' in doc.lower()
    assert 'eight-blade' in doc.lower()
    assert re.search(r'eight\s+holes', doc.lower())
    assert 'bearings are 7 mm wide' in doc.lower()
    assert 'sleeve' in doc.lower()
    assert 'counterbore' in doc.lower()
    assert 'stagger' in doc.lower()
    assert 'flowpath' in doc.lower()
    assert 'sixty-nine' in doc.lower()
    assert 'F5' in header or 'kenforma run' in header
    pics = DOCS.parent
    for name in (
        'micro-turbojet-section.png',
        'micro-turbojet-edited.png',
        'micro-turbojet-axial.png',
        'micro-turbojet-side.png',
    ):
        assert (pics / name).is_file(), name
