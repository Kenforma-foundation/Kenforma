"""Recursive menu walk shared by the palette harvest and drawing-context tests.

Qt-free: it only calls ``text``, ``isSeparator``, ``menu`` and ``actions``.
"""

from __future__ import annotations


def strip_mnemonics(text: str) -> str:
    """Qt menu text with mnemonics removed. ``&&`` is a literal ampersand."""
    out = []
    index = 0
    raw = text or ''
    while index < len(raw):
        if raw[index] == '&' and index + 1 < len(raw):
            if raw[index + 1] == '&':
                out.append('&')
                index += 2
            else:
                index += 1
            continue
        out.append(raw[index])
        index += 1
    return ''.join(out).strip()


def menu_label(action) -> str:
    """Action text with mnemonics removed. ``&&`` stays as ``&``."""
    return strip_mnemonics(action.text() or '')


def walk_menu(actions, group: str = ''):
    """Yield ``(action, group)`` for every leaf under ``actions``.

    ``group`` is the immediate parent menu's label (mnemonic-free), or
    ``''`` for a menu-bar leaf. Submenus are walked, not yielded. Separators
    are skipped. The same shape ``harvest_menu_commands`` has always used.
    """
    for action in actions:
        if action.isSeparator():
            continue
        submenu = action.menu()
        if submenu is not None:
            name = menu_label(action)
            yield from walk_menu(submenu.actions(), name)
            continue
        yield action, group


__all__ = (
    'menu_label',
    'strip_mnemonics',
    'walk_menu',
)
