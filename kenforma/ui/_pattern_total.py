"""
kenforma.ui._pattern_total
==========================
Live Total readout for Component Linear Pattern… . Qt-free.

``total_text`` folds Count and Second count through the shipped
parsers (``normalize_numeric_text`` then ``float``, never raw
``int()`` / ``float()`` on the typed text) and never reads the
window.
"""

from __future__ import annotations

from kenforma.ui.product_component_linear_pattern import (
    parse_count,
    parse_count_2,
    second_axis_on,
)

TOTAL_LABEL = 'Total'
TOTAL_ROW = '{total} components in one row, including the seed'
TOTAL_GRID = (
    '{total} components in a {count} × {count_2} grid, including the seed')
TOTAL_UNKNOWN = 'Enter the counts to see the total'
OPTIONAL_CUE = ' (optional)'


def total_text(count_text, direction_2, count_2_text) -> str:
    """Live Total copy from the typed counts and second-direction value.

    Invalid Count (or an on second axis with invalid Second count) is
    :data:`TOTAL_UNKNOWN`. A product above the grid cap is still
    stated; the note already refuses with ``GRID_TOO_MANY``.
    """
    count = parse_count(count_text)[0]
    if count is None:
        return TOTAL_UNKNOWN
    if not second_axis_on(direction_2):
        return TOTAL_ROW.format(total=count)
    count_2 = parse_count_2(count_2_text)[0]
    if count_2 is None:
        return TOTAL_UNKNOWN
    return TOTAL_GRID.format(
        total=count * count_2, count=count, count_2=count_2)


__all__ = (
    'OPTIONAL_CUE',
    'TOTAL_GRID',
    'TOTAL_LABEL',
    'TOTAL_ROW',
    'TOTAL_UNKNOWN',
    'total_text',
)
