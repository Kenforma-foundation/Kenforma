"""#4446 FU: pin the 'meter' key in ``sketch_emit._M_PER_UNIT`` (l39_435).

#4446 pinned 'meter' in ``sketch_constraint._M_PER_UNIT``; the emit-side
key survived because the pattern path never reads that table (UI
r1044_). ``text_call_source`` does: without the key, a sketch text in an
``import meter`` file falls back to mm (``500.0 * mm``), and ``mm`` is not
bound there. Pure-function pins; no Qt.
"""

from __future__ import annotations

import pytest

from kenforma.ui.sketch_emit import _M_PER_UNIT, text_call_source

PARAMS = {'text': 'A', 'at': (0.5, 0.25), 'height': 0.01}


def test_meter_is_a_metre_in_the_emit_table():
    assert _M_PER_UNIT.get('meter') == 1.0


@pytest.mark.parametrize('unit', ['meter', 'm'])
def test_sketch_text_in_a_metre_file_writes_the_file_unit(unit):
    got = text_call_source(dict(PARAMS, unit=unit))
    assert got == (f"sk.text('A', at=(0.5 * {unit}, 0.25 * {unit}), "
                   f"height=0.01 * {unit})"), got
    assert '* mm' not in got


def test_mm_file_is_unchanged():
    got = text_call_source(dict(PARAMS, unit='mm'))
    assert got == "sk.text('A', at=(500.0 * mm, 250.0 * mm), height=10.0 * mm)"
