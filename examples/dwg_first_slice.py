#!/usr/bin/env python3
"""First-slice DWG writer path — sheet only, no part, no OCC.

Writes a KF1DWG file via ``Drawing.export(..., backend='kf1dwg')``,
reads the entity stream back, and prints the census. Reconstructing a
Drawing from that file is refused: that is the slice boundary, not a
missing call.

Imports come from ``kenforma.drawing``, not ``kenforma.drawing.dwg``.
The package's PEP 562 ``__getattr__`` used to turn the submodule path
into ``ModuleNotFoundError`` once ``Drawing`` was already imported —
the laptop gate on the first slice.

    python examples/dwg_first_slice.py [out.kf1dwg]
"""

from __future__ import annotations

import sys
from pathlib import Path

# Checkout runs (`python examples/dwg_first_slice.py`) put examples/ on
# sys.path, not the repo root. Pytest inserts the root for the suite
# process only; this subprocess does not inherit that.
_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from kenforma.drawing import (  # noqa: E402
    DWGRoundTripRefused,
    Drawing,
    DrawingMetadata,
    Sheet,
    entity_census,
    import_dwg,
    read_first_slice_dwg,
)


def build_sheet() -> Drawing:
    return Drawing(
        sheet=Sheet.B(scale='1:1'),
        metadata=DrawingMetadata(
            title='DWG first slice',
            drawing_number='DWG-1',
            author='Kenforma drawings seat',
            notes='Sheet-only KF1DWG example. No part. No vendor DWG.',
        ),
    )


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    out = Path(args[0] if args else 'dwg_first_slice.kf1dwg')

    drawing = build_sheet()
    written = drawing.export(out, backend='kf1dwg')
    doc = read_first_slice_dwg(written)
    census = entity_census(doc)

    print(f'wrote {written} ({written.stat().st_size} bytes)')
    print('entity census:')
    for kind in sorted(census):
        print(f'  {kind}: {census[kind]}')

    try:
        import_dwg(written)
    except DWGRoundTripRefused as exc:
        print(f'refused Drawing reconstruction: {exc}')
        return 0
    raise SystemExit(
        'import_dwg() accepted a first-slice DWG — that is the silent '
        'round-trip this example exists to refuse.')


if __name__ == '__main__':
    raise SystemExit(main())
