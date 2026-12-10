"""
kenforma.ui.tooltip_text
========================
One helper for tooltips that carry user names.

Qt auto-detects a tooltip string as rich text when it looks like it
holds a tag, so a feature, face or instance name such as ``Pad<A>&B``
loses ``<A>`` (eaten as a tag) and shows as ``Pad&B``.
:func:`plain_tooltip` escapes the text and wraps it in ``<qt>`` so the
name is shown as typed; newlines become ``<br>``.
"""

from __future__ import annotations

import html

__all__ = ['plain_tooltip']


def plain_tooltip(text: str) -> str:
    """``text`` as an escaped ``<qt>`` tooltip, or ``''``."""
    if not text:
        return ''
    body = html.escape(text, quote=False).replace('\n', '<br>')
    return f'<qt>{body}</qt>'
