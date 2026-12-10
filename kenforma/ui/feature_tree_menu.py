"""
kenforma.ui.feature_tree_menu
=============================
History-list right-click order and disabled Move-up/down reasons.

Edit Sketch is first on a sketch row. Hide (when the row has one) and
Suppress sit near the top. Rename follows Suppress. Disabled Move up /
Move down carry a why. The helper does not invent commands: callers
pass the rows they already have.

Not a public CAD API. The feature tree is the only production caller.
"""

from __future__ import annotations

from typing import Iterable

#: Common-group order after #3151. Unknown keys keep their given order
#: at the end of that group.
COMMON_TREE_KEYS = (
    'edit',
    'hide',
    'suppress',
    'flexible',
    'rename',
    'import_dxf',
    'move_triad',
)

MOVE_FIRST = 'Already the first feature'
MOVE_LAST = 'Already the last feature'
MOVE_DEPENDENCY = 'Cannot move past a dependency'


def tree_menu_text(label) -> str:
    """A row label as QMenu text: a literal ``&`` is doubled.

    The labels carry typed feature names. QMenu reads one ``&`` as a
    mnemonic marker, so ``Rename "R&D boss"…`` would show as
    ``Rename "RD boss"…`` with D underlined. The doubled form shows as
    typed. No tree row carries a mnemonic of its own.
    """
    return str(label).replace('&', '&&')


def order_tree_actions(rows: Iterable) -> list:
    """``(key, label)`` rows with Edit / Hide / Suppress / Rename first.

    Other keys keep their relative order after the common block. Each
    label comes back as QMenu text (:func:`tree_menu_text`); the rows
    are only ever QMenu items, so callers pass the plain sentence.
    """
    items = [
        (row[0], tree_menu_text(row[1]), *row[2:])
        if isinstance(row, (tuple, list)) and len(row) >= 2 else row
        for row in rows
    ]
    by_key = {}
    extras = []
    for row in items:
        key = row[0] if isinstance(row, (tuple, list)) and row else ''
        if key in COMMON_TREE_KEYS:
            by_key[key] = row
        else:
            extras.append(row)
    ordered = [by_key[key] for key in COMMON_TREE_KEYS if key in by_key]
    ordered.extend(extras)
    return ordered


def move_disabled_reason(*, index: int, count: int, delta: int) -> str:
    """Why Move up / down is disabled, from tree position.

    ``delta`` is -1 (up) or +1 (down). A destination outside the list
    is first or last. A destination that is still in range is the
    dependency case the window still refuses from the file.
    """
    if count <= 0 or index < 0:
        return MOVE_DEPENDENCY
    dest = index + delta
    if dest < 0:
        return MOVE_FIRST
    if dest >= count:
        return MOVE_LAST
    return MOVE_DEPENDENCY
