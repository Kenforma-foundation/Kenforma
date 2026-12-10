# SPDX-License-Identifier: AGPL-3.0-only
"""Drawing-set PDF from the sheet SVGs. Owner: KP-2."""

from __future__ import annotations

import os
from pathlib import Path

FIXED_DATE = '2026-01-01T00:00:00Z'
DEFAULT_TITLE = 'Kenforma P&ID drawing set'


def write_set_pdf(svgs: list[tuple[str, str]], path: Path, title: str | None = None) -> None:
    """Write one PDF page per ``(sheet_id, svg_text)``, in the order given.

    ``title`` is the PDF /Title (``build_set`` passes the drawing set's title).
    It never comes from the file name, so the bytes do not depend on it.

    Uses cairosvg (``kenforma[pid]``). Output must be byte-identical across runs
    (no creation date, no random document id).
    """
    os.environ.setdefault('RL_invariant', '1')
    os.environ.setdefault('SOURCE_DATE_EPOCH', '1767225600')
    import cairocffi
    import cairosvg.parser
    import cairosvg.surface

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    shared = {'surface': None}

    class _Page(cairosvg.surface.PDFSurface):
        def _create_surface(self, width, height):
            surf = shared['surface']
            if surf is None:
                surf = cairocffi.PDFSurface(str(path), width, height)
                for key, value in ((cairocffi.PDF_METADATA_CREATE_DATE, FIXED_DATE),
                                   (cairocffi.PDF_METADATA_MOD_DATE, FIXED_DATE),
                                   (cairocffi.PDF_METADATA_CREATOR, 'Kenforma P&ID'),
                                   (cairocffi.PDF_METADATA_TITLE, title or DEFAULT_TITLE)):
                    surf.set_metadata(key, value)
                shared['surface'] = surf
            else:
                surf.set_size(width, height)
            return surf, width, height

    for _sheet_id, svg in svgs:
        tree = cairosvg.parser.Tree(bytestring=svg.encode('utf-8'), unsafe=False)
        page = _Page(tree, None, 96)
        page.cairo.show_page()
    if shared['surface'] is not None:
        shared['surface'].finish()
