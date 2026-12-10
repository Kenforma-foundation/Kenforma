"""
kenforma.ui.grouped_menu
========================
SolidWorks / Fusion grouping for a right-click list.

A menu is a list of groups. Empty groups are omitted. A separator sits
between groups that remain. The helper does not invent commands:
callers pass the actions they already have.

Not a public CAD API. The window, the feature tree, and tests are the
consumers. Do not cache widget pointers across a rebuild (#3101).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Callable, Iterable, Optional, Sequence


_LOG = logging.getLogger(__name__)

GROUP_COMMON = 'common'
GROUP_SELECTION = 'selection'
GROUP_VIEW = 'view'
GROUP_OTHER = 'other'
GROUP_DESTRUCTIVE = 'destructive'

GROUP_ORDER = (
    GROUP_COMMON,
    GROUP_SELECTION,
    GROUP_OTHER,
    GROUP_VIEW,
    GROUP_DESTRUCTIVE,
)

GROUP_TITLES = {
    GROUP_COMMON: None,
    GROUP_SELECTION: 'Selection',
    GROUP_VIEW: 'View',
    GROUP_OTHER: None,
    GROUP_DESTRUCTIVE: None,
}

TREE_GROUPS = {
    'edit': GROUP_COMMON,
    'rename': GROUP_COMMON,
    'hide': GROUP_COMMON,
    'suppress': GROUP_COMMON,
    'import_dxf': GROUP_COMMON,
    'move_triad': GROUP_COMMON,
    'flexible': GROUP_COMMON,
    'move_up': GROUP_OTHER,
    'move_down': GROUP_OTHER,
    'rollback': GROUP_VIEW,
    'clear': GROUP_VIEW,
}


@dataclass(frozen=True)
class MenuSection:
    """One run of rows, optionally titled, optionally after a separator."""

    items: tuple
    title: Optional[str] = None
    group: str = ''
    separator_before: bool = False


def item_key(item) -> str:
    """Dispatch key of a row or a ``(key, label)`` pair."""
    if isinstance(item, (tuple, list)) and item:
        return str(item[0])
    return str(getattr(item, 'key', '') or '')


def _is_submenu(item) -> bool:
    nested = getattr(item, 'entries', None)
    return getattr(item, 'title', None) is not None and nested is not None


def group_menu_items(
        items: Iterable,
        group_of: Callable,
        *,
        titles: Optional[dict] = None,
        order: Sequence[str] = GROUP_ORDER) -> list:
    """Partition ``items`` into non-empty groups in ``order``.

    ``group_of(item)`` returns a group id, or None to drop the item.
    The first remaining group has no leading separator; the rest do.
    """
    names = titles if titles is not None else GROUP_TITLES
    buckets = {name: [] for name in order}
    extra = []
    for item in items:
        group = group_of(item)
        if group is None:
            continue
        if group in buckets:
            buckets[group].append(item)
        else:
            extra.append(item)
    sections = []
    for name in order:
        rows = buckets[name]
        if not rows:
            continue
        sections.append(MenuSection(
            items=tuple(rows),
            title=names.get(name),
            group=name,
            separator_before=bool(sections),
        ))
    if extra:
        sections.append(MenuSection(
            items=tuple(extra),
            title=None,
            group=GROUP_OTHER,
            separator_before=bool(sections),
        ))
    return sections


def group_of_tree_action(item) -> str:
    """Feature-tree row → group. Unknown keys go to ``GROUP_OTHER``."""
    key = item_key(item)
    group = TREE_GROUPS.get(key)
    if group is None:
        _LOG.warning(
            'unknown feature-tree menu key %r; routing to %s',
            key, GROUP_OTHER)
        return GROUP_OTHER
    return group


def sections_from_entries(entries: Iterable) -> list:
    """Turn a mixed list (rows, ``separator_before``, submenus) into sections.

    Consecutive submenu titles stay in one section so a part-face nest
    still gets a single separator above Modify / View / …, not one
    between every submenu. A ``separator_before`` on a row starts a
    new section.
    """
    sections: list[MenuSection] = []
    current: list = []
    submenu_cluster = False

    def flush(*, submenu: bool) -> None:
        nonlocal current, submenu_cluster
        if not current:
            submenu_cluster = False
            return
        sections.append(MenuSection(
            items=tuple(current),
            title=None,
            group='submenu' if submenu else '',
            separator_before=bool(sections),
        ))
        current = []
        submenu_cluster = False

    for entry in entries:
        if _is_submenu(entry):
            if current and not submenu_cluster:
                flush(submenu=False)
            current.append(entry)
            submenu_cluster = True
            continue
        if submenu_cluster:
            flush(submenu=True)
        if getattr(entry, 'separator_before', False) and current:
            flush(submenu=False)
        current.append(entry)
    flush(submenu=submenu_cluster)
    return sections


def flatten_sections(sections: Sequence[MenuSection]) -> list:
    """Test snapshot: ``'separator'``, a header title, then each key."""
    out = []
    for section in sections:
        if section.separator_before:
            out.append('separator')
        if section.title:
            out.append(section.title)
        for item in section.items:
            if _is_submenu(item):
                out.append(item.title)
            else:
                out.append(item_key(item))
    return out


def fill_grouped_menu(menu, sections: Sequence[MenuSection], add_item,
                      *, headers: bool = True) -> None:
    """Populate ``menu`` from ``sections``.

    ``add_item(menu, item)`` adds one existing row or submenu. This
    function never stores a widget pointer. Headers are disabled
    QActions created on this fill only.
    """
    first = True
    for section in sections:
        if not section.items:
            continue
        if not first and section.separator_before:
            menu.addSeparator()
        first = False
        if headers and section.title:
            header = menu.addAction(str(section.title))
            header.setEnabled(False)
        for item in section.items:
            add_item(menu, item)
