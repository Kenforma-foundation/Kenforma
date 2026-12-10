"""#4472 UI LOW: a later exact unit word is never rewritten as a file name.

With only ``M`` named (``M = 5 * mm``), ``5 mm -- 2 M + 1 m`` clashes on
``M``. The later ``1 m`` is a real meter: ``_rest_forms`` folds a later
word onto the clash name only when that word is not itself an exact
``_UNIT_CANON`` spelling. The name offer must keep ``+ 1 m`` (1015 mm),
not turn it into ``+ 1 * M`` (20 mm). Each offer is typed back as the
whole box. No Qt.
"""

from __future__ import annotations

import pytest

from kenforma.ui.sketch_dimension_value import (
    module_constants, parse_dimension_value)

TWIN_CONSTANTS = module_constants(
    'from kenforma.units import mm\n'
    'M = 5 * mm\n'
)


def _parse(text):
    return parse_dimension_value(
        text, kind='length', file_unit='mm', angle_unit='degree',
        constants=TWIN_CONSTANTS, imported=('mm', 'degree'))


CASES = [
    # (typed, exact note, [(Type string, mm)])
    ('5 mm -- 2 M + 1 m',
     '`M` is a name in this file. Type 5 mm - -2 * M + 1 m for the name, '
     'or 5 mm - -2 m + 1 m for the unit.',
     [('5 mm - -2 * M + 1 m', 1015.0), ('5 mm - -2 m + 1 m', 3005.0)]),
    ('2 M + 1 m',
     '`M` is a name in this file. Type 2 * M + 1 m for the name, or '
     '2 m + 1 m for the unit.',
     [('2 * M + 1 m', 1010.0), ('2 m + 1 m', 3000.0)]),
    ('5 mm -- 2 M + 2 m + 1 M',
     '`M` is a name in this file. Type 5 mm - -2 * M + 2 m + 1 * M for '
     'the name, or 5 mm - -2 m + 2 m + 1 m for the unit.',
     [('5 mm - -2 * M + 2 m + 1 * M', 2020.0),
      ('5 mm - -2 m + 2 m + 1 m', 5005.0)]),
]


@pytest.mark.parametrize('typed, note, offers', CASES,
                         ids=[c[0] for c in CASES])
def test_a_later_exact_unit_keeps_its_unit(typed, note, offers):
    result = _parse(typed)
    assert result.quantity is None
    assert result.reason == note
    for offer, value in offers:
        back = _parse(offer)
        assert back.quantity is not None, (offer, back.reason)
        assert back.quantity.to('mm').magnitude == pytest.approx(value)


def test_a_later_fold_of_the_clash_name_is_still_rewritten():
    """Control: ``+ 1 M`` (the clash name itself) is the name on the name
    offer, so the guard is the only thing keeping ``+ 1 m`` a meter."""
    result = _parse('5 mm -- 2 M + 1 M')
    assert result.reason == (
        '`M` is a name in this file. Type 5 mm - -2 * M + 1 * M for the '
        'name, or 5 mm - -2 m + 1 m for the unit.')
