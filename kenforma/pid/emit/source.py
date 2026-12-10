# SPDX-License-Identifier: AGPL-3.0-only
"""Whole-system source drawing (unsplit). Owner: KP-2."""

from __future__ import annotations

from kenforma.pid.drawing_set import DrawingSet
from kenforma.pid.emit.grid import build_grid
from kenforma.pid.emit.plan import MARGIN, realize
from kenforma.pid.emit.svgw import Transform, Writer, document
from kenforma.pid.emit.types import EmitStyle, SourceDrawing
from kenforma.pid.sheetset import Box


def emit_source(ds: DrawingSet, style: EmitStyle | None = None) -> SourceDrawing:
    """Lay out and draw every live tag and connection once, deterministically.

    Graphviz may be used when present and is never required.
    """
    style = style or EmitStyle()
    gp = build_grid(ds)
    geo = realize(ds, gp, style)
    width = geo.bbox[2] + MARGIN
    height = geo.bbox[3] + MARGIN
    w = Writer(font_family=style.font_family)
    for item in geo.items():
        w.write(item, Transform())
    svg = document(width, height, w.lines, title=f'{ds.project.title} - source')
    return SourceDrawing(
        svg=svg,
        width=width,
        height=height,
        positions=dict(geo.positions),
        footprints={t: Box(b[0], b[1], b[2] - b[0], b[3] - b[1]) for t, b in geo.footprints.items()},
        routes={k: list(v) for k, v in geo.routes.items()},
        style=style,
    )
