"""
kenforma.drawing.backend.dwg
============================
DWG output backend — first slice.

The render path is the DXF backend. Every stroke, circle, arc, skip
notice and title-block millimetre is the one ``DXFBackend`` already
emits. This file exists to write those entities as KF1DWG rather than
as a bare ``.dxf``, and to keep the two formats as two registry names
so a sweep that lists ``dwg`` is not silently covering DXF.

See ``kenforma/drawing/dwg.py`` for the wrapper, the refusals, and
what this slice will not do.
"""

from __future__ import annotations

from pathlib import Path

from kenforma.drawing.backend.dxf import DXFBackend


class DWGBackend(DXFBackend):
    """Render a Drawing to a first-slice KF1DWG file.

    Inherits the six DXF hooks. Only ``finalize`` is different: the
    in-memory ezdxf document is wrapped rather than written as DXF.
    ``render_annotation`` still dispatches to ``render_dxf`` — there
    is no second primitive vocabulary in this slice.
    """

    def finalize(self, out_path: Path) -> None:
        """Write the KF1DWG wrapper around the DXF entity stream."""
        if self.doc is None:
            raise RuntimeError('DWGBackend.finalize called before '
                               'begin_drawing.')
        from kenforma.drawing.dwg import write_first_slice_dwg

        self._draw_skip_notice()
        write_first_slice_dwg(self.doc, out_path)
        self.doc = None
        self.modelspace = None


def export(drawing, path, *, strict: bool = False, compile: bool = False):
    """Write ``drawing`` as first-slice DWG.

    Same signature as the SVG and PDF entry points: ``path`` plus
    ``strict`` and ``compile``. The implementation lives in
    :func:`kenforma.drawing.dwg.export`; this name re-exports it.
    """
    from kenforma.drawing.dwg import export as write_dwg

    return write_dwg(drawing, path, strict=strict, compile=compile)
