"""Relative Markdown links under ``docs/`` and repo-root ``*.md`` resolve.

A link counts when it is an inline ``[text](target)`` whose path ends
in ``.md``. Fragments and query strings are ignored. ``http``,
``https``, and ``mailto`` targets are not relative. Image links are
not checked. Heading anchors are not checked: this test only asserts
that the file exists. Fenced code blocks are skipped, so an example
in a fenced block is not a link. Link text that contains brackets is
not matched.

The test also requires at least 30 such links. A regex that matches
nothing, or an empty ``docs/``, fails that count instead of passing
on an empty missing-list.

Not covered: a title after the path (``[text](file.md "title")``) and
reference-style links (``[text][id]`` / ``[id]: file.md``).

Run with:
    pytest tests/test_docs_relative_md_links.py -q
"""

from __future__ import annotations

import re
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent.parent
DOCS = REPO_ROOT / 'docs'

# Inline link, not an image. Target runs until whitespace or ')'.
_LINK = re.compile(r'(?<!!)\[(?:[^\]]*)\]\(([^)\s]+)\)')

_MIN_RELATIVE_LINKS = 30


def _without_fences(text: str) -> str:
    """Drop fenced code blocks. A fence line starts with ``` or ~~~,
    after at most three spaces of indent.
    """
    kept: list[str] = []
    in_fence = False
    marker = ''
    for line in text.splitlines(keepends=True):
        indent = len(line) - len(line.lstrip(' '))
        stripped = line.lstrip(' ')
        is_fence = indent <= 3 and (
            stripped.startswith('```') or stripped.startswith('~~~')
        )
        if is_fence:
            opener = stripped[:3]
            if not in_fence:
                in_fence = True
                marker = opener
            elif stripped.startswith(marker):
                in_fence = False
                marker = ''
            continue
        if not in_fence:
            kept.append(line)
    return ''.join(kept)


def _relative_md_target(raw: str) -> str | None:
    target = raw.strip()
    if target.startswith('<') and target.endswith('>'):
        target = target[1:-1].strip()
    path = target.split('#', 1)[0].split('?', 1)[0]
    if not path or path.startswith(('http://', 'https://', 'mailto:')):
        return None
    if not path.lower().endswith('.md'):
        return None
    return path


def _markdown_files() -> list[Path]:
    root = sorted(path for path in REPO_ROOT.glob('*.md') if path.is_file())
    return root + sorted(DOCS.rglob('*.md'))


def test_relative_md_links_under_docs_resolve():
    missing: list[str] = []
    found = 0
    for path in _markdown_files():
        text = _without_fences(path.read_text(encoding='utf-8'))
        for match in _LINK.finditer(text):
            rel = _relative_md_target(match.group(1))
            if rel is None:
                continue
            found += 1
            resolved = (path.parent / rel).resolve()
            if not resolved.is_file():
                missing.append(
                    f'{path.relative_to(REPO_ROOT)} -> {match.group(1)}'
                )
    assert found >= _MIN_RELATIVE_LINKS, found
    assert missing == []
