"""
kenforma.drawing.backend
========================
Output backends. D2 ships SVG; D3 adds PDF (reportlab); D5 adds
LaTeX/TikZ; D6 adds DXF (ezdxf). KF1DWG wraps the R12 stream.
R2013 DXF is ``dxf2013``. ``backend='dwg'`` is no longer a key.
"""

from kenforma.drawing.backend._backend_base import Backend
from kenforma.drawing.backend.svg import SVGBackend
from kenforma.drawing.backend.pdf import PDFBackend
from kenforma.drawing.backend.latex import LaTeXBackend
from kenforma.drawing.backend.dxf import DXFBackend
from kenforma.drawing.backend.dxf_r2013 import DXFR2013Backend
from kenforma.drawing.backend.dwg import DWGBackend
from kenforma.drawing.backend import _styles


# ── Backend factory ───────────────────────────────────────────────────────────

#: Mapping of backend name → Backend subclass. Keys are the strings
#: accepted by ``Drawing.export(backend=...)``. Add entries when new
#: backends ship. ``dwg`` was renamed to ``kf1dwg``.
_BACKENDS: dict = {
    'svg': SVGBackend,
    'pdf': PDFBackend,
    'latex': LaTeXBackend,
    'dxf': DXFBackend,
    'dxf2013': DXFR2013Backend,
    'kf1dwg': DWGBackend,
}

_DWG_REMOVED = (
    "backend='dwg' is no longer a drawing backend. "
    "Use backend='kf1dwg' for the Kenforma first-slice wrapper, "
    'or the external converter for vendor DWG.'
)


def get_backend(name: str) -> Backend:
    """Return a fresh Backend instance for the named output format.

    Raises ``ValueError`` for unknown backend names. ``backend='dwg'``
    names ``kf1dwg`` and the external converter; no file is written.
    """
    if name == 'dwg':
        raise ValueError(_DWG_REMOVED)
    cls = _BACKENDS.get(name)
    if cls is None:
        available = ', '.join(sorted(_BACKENDS))
        raise ValueError(
            f'Unknown drawing backend {name!r}. Available: {available}.'
        )
    return cls()


__all__ = [
    'Backend',
    'SVGBackend',
    'PDFBackend',
    'LaTeXBackend',
    'DXFBackend',
    'DXFR2013Backend',
    'DWGBackend',
    'get_backend',
]
