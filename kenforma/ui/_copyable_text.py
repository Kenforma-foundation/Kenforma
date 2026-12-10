"""
kenforma.ui._copyable_text
==========================
Private Qt-free helper for copy surfaces (tooltip, last_error,
accessible description, window status-bar label).

Painted notes keep their wrap points. This strips only the invisible
characters in ``COPY_STRIP_CHARS`` so a copied sentence is selectable.
No Qt. No public API.
"""

from __future__ import annotations

COPY_STRIP_CHARS = ('\u200b', '\u200c', '\u200d', '\u2060', '\ufeff', '\u00ad')


def copyable_text(text: str) -> str:
    """Drop invisible wrap points. Nothing else (no ``.strip()``)."""
    value = text or ''
    for char in COPY_STRIP_CHARS:
        value = value.replace(char, '')
    return value
