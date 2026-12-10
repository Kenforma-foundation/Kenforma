"""
kenforma.ui.shortcut_sheet
==========================
The Ctrl+? keyboard sheet end users read inside the app.

Rows come from :func:`kenforma.ui.shortcut_registry.sheet_rows`,
which is :data:`kenforma.ui.primary_chrome.HELP_CHORDS` itself. This
module only paints that tuple. A second list here would drift from
the bindings.

Sketch letters share one row (``L / R / C / A / D / T / E``). When that row
is in the registry the old "no keyboard shortcut" sentence is not
painted under it.
"""

from __future__ import annotations

import html
import re

from kenforma.ui.primary_chrome import HelpChord

#: Hard cap for the in-app sheet. A longer list is a developer dump.
SHORTCUT_SHEET_ROW_LIMIT = 41

_STYLE = """
<style>
  body  { color: #cdd6f4; font-family: 'JetBrains Mono', monospace; font-size: 12px; }
  h3    { color: #89b4fa; margin: 16px 0 6px 0; border-bottom: 1px solid #313244; padding-bottom: 4px; }
  p     { color: #a6adc8; margin: 4px 0 8px 0; }
  table { width: 100%; border-collapse: collapse; margin-bottom: 4px; }
  td    { padding: 3px 8px; }
  td:first-child { color: #f9e2af; width: 180px; font-weight: bold; }
  td:last-child  { color: #a6adc8; }
</style>
"""

_SKETCH_NOTE = (
    'Sketch tools are on the toolbar and the right-click menu. '
    'They do not have their own keyboard shortcut.'
)

_ROW_RE = re.compile(
    r'<tr><td>(.*?)</td><td>(.*?)</td></tr>',
    re.DOTALL,
)


def shortcut_sheet_groups(
    chords: tuple[HelpChord, ...] | None = None,
) -> tuple[tuple[str, tuple[tuple[str, str], ...]], ...]:
    """``(heading, rows)`` in registry order. A row is ``(chord, action)``."""
    if chords is None:
        from kenforma.ui.shortcut_registry import sheet_rows

        chosen = sheet_rows()
    else:
        chosen = chords
    order: list[str] = []
    buckets: dict[str, list[tuple[str, str]]] = {}
    for row in chosen:
        if row.group not in buckets:
            order.append(row.group)
            buckets[row.group] = []
        buckets[row.group].append((row.chord, row.action))
    return tuple((name, tuple(buckets[name])) for name in order)


#: Painted from the registry's sheet rows (``HELP_CHORDS``). Not a second list.
SHORTCUT_SHEET_GROUPS = shortcut_sheet_groups()


def _html_cell(text: str) -> str:
    """Escape a cell. A backslash is ``&#92;`` so ``Ctrl+\\`` cannot collapse."""
    return html.escape(text, quote=False).replace('\\', '&#92;')


def shortcut_sheet_rows(
    sheet_html: str | None = None,
) -> tuple[tuple[str, str], ...]:
    """``(chord, action)`` pairs in the rendered sheet, in order."""
    if sheet_html is None:
        sheet_html = SHORTCUT_SHEET_HTML
    return tuple(
        (html.unescape(chord), html.unescape(action))
        for chord, action in _ROW_RE.findall(sheet_html)
    )


def render_shortcut_sheet_html(
    groups: tuple[tuple[str, tuple[tuple[str, str], ...]], ...] | None = None,
) -> str:
    """HTML for the Ctrl+? dialog."""
    chosen = SHORTCUT_SHEET_GROUPS if groups is None else groups
    parts = [_STYLE.rstrip(), '']
    sketch_in_sheet = any(heading == 'Sketch' for heading, _rows in chosen)
    for heading, rows in chosen:
        body = '\n'.join(
            f'<tr><td>{_html_cell(chord)}</td><td>{_html_cell(action)}</td></tr>'
            for chord, action in rows
        )
        block = f'<h3>{html.escape(heading, quote=False)}</h3>\n<table>\n{body}\n</table>'
        parts.append(block)
        if heading == 'View / Navigate' and not sketch_in_sheet:
            parts.append(
                f'<h3>Sketch</h3>\n<p>{html.escape(_SKETCH_NOTE, quote=False)}</p>'
            )
    return '\n'.join(parts) + '\n'


SHORTCUT_SHEET_HTML = render_shortcut_sheet_html()


__all__ = (
    'SHORTCUT_SHEET_GROUPS',
    'SHORTCUT_SHEET_HTML',
    'SHORTCUT_SHEET_ROW_LIMIT',
    'render_shortcut_sheet_html',
    'shortcut_sheet_groups',
    'shortcut_sheet_rows',
)
