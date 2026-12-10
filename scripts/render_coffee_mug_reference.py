#!/usr/bin/env python3
"""Render the coffee-mug reference PDF from the commit checked out now.

``SOURCE_SHA`` is ``git rev-parse HEAD`` at render time, written into
``PROVENANCE.md``. A rebase or a squash merge does not pin an ancestor
the script then refuses. The text and MediaBox checks are the guard.

    python3 scripts/render_coffee_mug_reference.py

Writes ``docs/drawing-references/coffee_mug_b.pdf`` and refreshes
the matching paragraph in ``docs/drawing-references/PROVENANCE.md``.
MediaBox is 1224 × 792 pt.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PDF = REPO / 'docs' / 'drawing-references' / 'coffee_mug_b.pdf'
PROVENANCE = REPO / 'docs' / 'drawing-references' / 'PROVENANCE.md'
KENDRAW = REPO / 'drawings' / 'coffee_mug.kendraw'
COMMAND = 'python3 scripts/render_coffee_mug_reference.py'


def _head_sha() -> str:
    """The commit this working tree is on. Recorded as ``SOURCE_SHA``."""
    result = subprocess.run(
        ['git', 'rev-parse', 'HEAD'],
        cwd=REPO, check=True, capture_output=True, text=True,
    )
    return result.stdout.strip()


def _render() -> None:
    from kenforma.drawing._runner import draw_kendraw_file

    result = draw_kendraw_file(KENDRAW, out=PDF, backend='pdf', strict=True)
    if not result.success:
        raise SystemExit(
            'coffee mug PDF is incomplete: '
            + '; '.join(result.errors or result.warnings or ['unknown'])
        )


def _mediabox() -> None:
    import pypdfium2 as pdfium

    page = pdfium.PdfDocument(str(PDF))[0]
    width = page.get_width()
    height = page.get_height()
    if abs(width - 1224) > 0.2 or abs(height - 792) > 0.2:
        raise SystemExit(f'MediaBox {width}×{height} pt, expected 1224×792')
    text = page.get_textpage().get_text_bounded()
    for required in ('1:2', 'ISO 2768-m', 'Kenforma Examples'):
        if required not in text:
            raise SystemExit(f'PDF text is missing {required!r}')
    for forbidden in ('SECTION A-A', '<org name>', 'UNLESS NOTED', 'DRAWING DEFAULT'):
        if forbidden in text:
            raise SystemExit(f'PDF text still contains {forbidden!r}')


def _provenance(source_sha: str) -> None:
    paragraph = (
        '# Coffee mug reference PDF\n'
        '\n'
        f'`coffee_mug_b.pdf` was rendered by `{COMMAND}` from\n'
        f'commit `{source_sha}` (`SOURCE_SHA`, `git rev-parse HEAD` at\n'
        'render time).\n'
        'MediaBox 1224 × 792 pt. The sheet is ANSI B at the true scale\n'
        '1:2, with the views, the dimensions, ISO 2768-m, and no section\n'
        'caption.\n'
    )
    PROVENANCE.write_text(paragraph, encoding='utf-8')


def main() -> int:
    source_sha = _head_sha()
    _render()
    _mediabox()
    _provenance(source_sha)
    print(source_sha)
    print(PDF)
    return 0


if __name__ == '__main__':
    sys.exit(main())
