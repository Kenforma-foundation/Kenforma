"""
tests/test_ui_l39_sketch_pattern_spacing_unit.py
================================================
Linear Sketch Pattern's Spacing field says to drop a typed unit.

'10 mm' in a mm file was refused as "Enter a spacing greater than 0.",
which reads as if 10 were too small (#4334 UXC r742_ FU-3/4 LOW).
parse_spacing now gives the same unit hint as Component Linear Pattern
(unit_suffix_hint, same unit only); the field still refuses. Qt-free.

=====  ======================================  ===========================
id     mutant                                  killed by
=====  ======================================  ===========================
U0     main (no unit hint)                     ``test_a_same_unit_*``
U1     same_unit_only dropped                  ``test_another_unit_*``
=====  ======================================  ===========================
"""

from __future__ import annotations

import pytest

from kenforma.ui.product_sketch_pattern import (
    NEED_SPACING,
    NEGATIVE_SPACING,
    parse_spacing,
)


@pytest.mark.parametrize('text, unit, words', [
    ('10 mm', 'mm',
     'Enter a number (mm) without the unit. Type 10, not 10 mm.'),
    ('10mm', 'mm',
     'Enter a number (mm) without the unit. Type 10, not 10mm.'),
    ('2.5 in', 'inch',
     'Enter a number (in) without the unit. Type 2.5, not 2.5 in.'),
])
def test_a_same_unit_suffix_says_to_drop_the_unit(text, unit, words):
    assert parse_spacing(text, unit) == (None, words)


@pytest.mark.parametrize('text, words', [
    ('10 in', 'Spacing is in mm. Type 254 for 10 in.'),
    ('10 cm', 'Spacing is in mm. Type 100 for 10 cm.'),
])
def test_another_unit_says_the_converted_number(text, words):
    # UXC copy ruling 08:20 CT: the converted number, never accepted.
    assert parse_spacing(text, 'mm') == (None, words)


@pytest.mark.parametrize('text, expected', [
    ('abc', (None, NEED_SPACING)),
    ('-3', (None, NEGATIVE_SPACING)),
    ('10', (0.01, '')),
])
def test_other_text_reads_as_before(text, expected):
    assert parse_spacing(text, 'mm') == expected
