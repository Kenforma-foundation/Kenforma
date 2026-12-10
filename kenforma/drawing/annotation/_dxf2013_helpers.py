"""
kenforma.drawing.annotation._dxf2013_helpers
============================================
True ``DIMENSION`` entities for the R2013 backend.

Each dimension is passed through ezdxf ``render()`` so the anonymous
block is stored. The text override (group 1) is the SVG string. DIMLFAC
is a per-view override so a recomputing reader shows the model value
in the sheet's ``linear_unit``.
"""

from __future__ import annotations

import math
import re

from kenforma.drawing.annotation._dxf_helpers import dxf2013_text_encode
from kenforma.drawing.backend._styles import (
    DIM_ARROWHEAD_LENGTH,
    DIM_EXTENSION_GAP,
    DIM_EXTENSION_OVERSHOOT,
    dim_text_height,
    dim_text_height_for,
    r2013_lineweight_thin,
)
from kenforma.drawing.layout.sheet_format import format_for

DIMSTYLE_NAME = 'KENFORMA'
STYLE_NAME = 'KENFORMA'
LAYER_DIMENSIONS = 'DIMENSIONS'


def _linear_unit(sheet) -> str:
    return (format_for(sheet).linear_unit or 'MM').strip().upper()


def is_inch_sheet(sheet) -> bool:
    return _linear_unit(sheet) in ('IN', 'INCH', 'INCHES')


def dimlfac_for(view, sheet, *, inch=None) -> float:
    """``DIMLFAC`` so the recomputed measurement is the model value.

    Defpoints stay in sheet millimetres. ``MM`` uses
    ``1 / effective_scale``. ``IN`` uses
    ``1 / (effective_scale * 25.4)``.
    """
    scale = float(getattr(view, 'effective_scale', 1.0) or 1.0)
    if scale <= 0.0:
        scale = 1.0
    if inch is None:
        inch = is_inch_sheet(sheet)
    if inch:
        return 1.0 / (scale * 25.4)
    return 1.0 / scale


def dimzin_for(sheet) -> int:
    """``DIMZIN`` 8 on a metric sheet, 4 on an inch sheet."""
    if is_inch_sheet(sheet):
        return 4
    return 8


def style_font_basename() -> str:
    """STYLE font file basename, never a directory.

    DejaVu registered → ``DejaVuSans.ttf``. Otherwise ``Helvetica``.
    """
    from kenforma.drawing.annotation._pdf_helpers import _FONT_NAME

    if _FONT_NAME == 'DejaVuSans':
        return 'DejaVuSans.ttf'
    return 'Helvetica'


def ensure_dimstyle(backend, drawing) -> None:
    """Install the Kenforma dimstyle from the sheet constants."""
    doc = backend.doc
    sheet = drawing.sheet
    height = dim_text_height_for(sheet)
    attribs = {
        'dimasz': float(DIM_ARROWHEAD_LENGTH),
        'dimtxt': float(height),
        'dimexo': float(DIM_EXTENSION_GAP),
        'dimexe': float(DIM_EXTENSION_OVERSHOOT),
        'dimzin': dimzin_for(sheet),
        'dimdec': 3,
        'dimdsep': ord('.'),
        'dimlfac': 1.0,
        'dimtxsty': STYLE_NAME,
        'dimclrd': 0,
        'dimclre': 0,
        'dimclrt': 0,
    }
    if DIMSTYLE_NAME in doc.dimstyles:
        style = doc.dimstyles.get(DIMSTYLE_NAME)
        for key, value in attribs.items():
            try:
                setattr(style.dxf, key, value)
            except Exception:
                continue
        return
    doc.dimstyles.add(DIMSTYLE_NAME, dxfattribs=attribs)


def _decimal_separator(text: str) -> int:
    if ',' in text and '.' not in text:
        return ord(',')
    return ord('.')


def _primary_length_units(annotation, drawing):
    """``(inch, places)`` for the printed primary length, or ``None``.

    Follows the same ``dim_units_for`` the SVG text uses, so a
    ``Drawing(units=DimUnits(primary='inch'))`` on an MM sheet gives the
    DIMENSION entity inch scale and 4 places, not sheet mm and 3.
    """
    try:
        from kenforma.drawing.annotation.units import (
            _precision, dim_units_for)
        units = dim_units_for(drawing, annotation)
    except Exception:
        return None
    inch = units.primary == 'inch'
    return inch, _precision(units.primary, units.primary_precision)


_PRINTED_DECIMAL = re.compile(r'(?<![\d.,])\d*[.,](\d+)')


def _printed_places(text: str) -> int:
    """Decimal places of the first number in ``text`` (the primary
    nominal), or 0. An inch nominal can carry a bumped fifth place
    (Y14.5 §1.6, ``.39370 ±.00007``)."""
    match = _PRINTED_DECIMAL.search(text or '')
    return len(match.group(1)) if match else 0


#: DXF DIMDEC range (AutoCAD: 0-8). A finer primary precision or a
#: tolerance-bumped nominal still prints in full in the overlay text.
_DIMDEC_MAX = 8


def _dimdec(places: int) -> int:
    """``places`` clamped to the DXF DIMDEC range 0-8."""
    return max(0, min(_DIMDEC_MAX, int(places)))


def _override(backend, annotation, drawing, view, *, length=True) -> dict:
    sheet = drawing.sheet
    precision = int(getattr(annotation, 'precision', 3) or 0)
    inch = is_inch_sheet(sheet)
    resolved = _primary_length_units(annotation, drawing) if length else None
    if resolved is not None:
        inch, precision = resolved
    svg_text = _svg_text(annotation, backend, drawing)
    if resolved is not None and inch:
        # dimdec matches the printed nominal, which takes the bumped
        # tolerance places (#4504 x #4505).
        precision = max(precision, _printed_places(svg_text))
    return {
        'dimlfac': dimlfac_for(view, sheet, inch=inch),
        'dimzin': 4 if inch else 8,
        'dimdec': _dimdec(precision),
        'dimdsep': _decimal_separator(svg_text),
        'dimasz': float(DIM_ARROWHEAD_LENGTH),
        'dimtxt': float(dim_text_height(backend)),
        'dimexo': float(DIM_EXTENSION_GAP),
        'dimexe': float(DIM_EXTENSION_OVERSHOOT),
        'dimtxsty': STYLE_NAME,
    }


def _svg_text(annotation, backend, drawing) -> str:
    """The string the SVG backend prints for ``annotation``."""
    laid = _layout(annotation, backend, drawing)
    if laid is None:
        return ''
    _geom, value_text = laid
    return str(value_text)


def _layout(annotation, backend, drawing):
    if hasattr(annotation, '_layout'):
        return annotation._layout(backend, drawing)
    if hasattr(annotation, '_resolve'):
        try:
            return annotation._resolve(backend, drawing)
        except TypeError:
            return annotation._resolve(backend)
    if hasattr(annotation, '_compute'):
        return annotation._compute(backend, drawing)
    return None


def _view_of(annotation):
    from_ = getattr(annotation, 'from_', None)
    if from_ is not None:
        return getattr(from_, 'view', None)
    circle = getattr(annotation, 'circle', None)
    if circle is not None:
        return getattr(circle, 'view', None)
    origin = getattr(annotation, 'origin', None)
    if origin is not None:
        return getattr(origin, 'view', None)
    return getattr(annotation, 'view', None)


def _signed_offset(geom) -> float:
    ax, ay = geom.a
    dx = geom.dim_a[0] - ax
    dy = geom.dim_a[1] - ay
    return dx * geom.u_perp[0] + dy * geom.u_perp[1]


def _finish(dim, text: str) -> None:
    encoded = dxf2013_text_encode(text)
    if hasattr(dim, 'set_text'):
        dim.set_text(encoded)
    entity = getattr(dim, 'dimension', dim)
    entity.dxf.layer = LAYER_DIMENSIONS
    entity.dxf.lineweight = r2013_lineweight_thin()
    entity.dxf.text = encoded
    dim.render()


def emit_linear_dimension(backend, annotation, drawing) -> bool:
    laid = annotation._layout(backend, drawing)
    if laid is None:
        return False
    geom, value_text = laid
    view = _view_of(annotation)
    dim = backend.modelspace.add_aligned_dim(
        p1=geom.a,
        p2=geom.b,
        distance=_signed_offset(geom),
        dimstyle=DIMSTYLE_NAME,
        override=_override(backend, annotation, drawing, view),
        dxfattribs={'layer': LAYER_DIMENSIONS},
    )
    _finish(dim, value_text)
    return True


def emit_radial_dimension(backend, annotation, drawing, *, diameter: bool) -> bool:
    resolved = annotation._resolve(backend, drawing)
    if resolved is None or resolved[0] is None:
        return False
    geom, value_text = resolved
    view = _view_of(annotation)
    centre = getattr(geom, 'centre', None) or getattr(geom, 'center', None)
    radius = float(getattr(geom, 'radius', 0.0) or 0.0)
    if centre is None or radius <= 0.0:
        return False
    text_pos = getattr(geom, 'text_pos', None)
    angle = 0.0
    if text_pos is not None:
        angle = math.degrees(math.atan2(
            text_pos[1] - centre[1], text_pos[0] - centre[0]))
    factory = (
        backend.modelspace.add_diameter_dim
        if diameter else backend.modelspace.add_radius_dim
    )
    dim = factory(
        center=centre,
        radius=radius,
        angle=angle,
        dimstyle=DIMSTYLE_NAME,
        override=_override(backend, annotation, drawing, view),
        dxfattribs={'layer': LAYER_DIMENSIONS},
    )
    _finish(dim, value_text)
    return True


def emit_angular_dimension(backend, annotation, drawing) -> bool:
    computed = annotation._compute(backend, drawing)
    if computed is None or computed[0] is None:
        return False
    geom, value_text = computed
    view = _view_of(annotation)
    from kenforma.drawing.annotation.dimension import _view_point_to_sheet

    vertex = getattr(geom, 'vertex', None)
    p1 = _view_point_to_sheet(annotation.from_)
    p2 = _view_point_to_sheet(annotation.to_)
    # ``base`` is a point on the dimension arc — the same point the SVG
    # arc passes through (``pos``; radius is dist(vertex, pos)).
    base = tuple(annotation.pos)
    if vertex is None or p1 is None or p2 is None:
        return False
    # ezdxf ``add_angular_dim_3p`` always draws CCW from p1 to p2 and
    # ignores pos. Swap when the #4211 sweep is clockwise so the
    # entity arc is the same sector SVG/PDF/LaTeX/R12 draw — including
    # a reflex placement (pos outside the minor sector).
    if geom.sweep < 0:
        p1, p2 = p2, p1
    # The other backends anchor the value on its baseline at
    # ``text_pos``; the MTEXT here is middle-centred, so lift it half a
    # letter height to put the lettering where they do (#4213 FU-C).
    tx, ty = geom.text_pos
    location = (tx, ty + 0.5 * dim_text_height(backend))
    dim = backend.modelspace.add_angular_dim_3p(
        base=base,
        center=vertex,
        p1=p1,
        p2=p2,
        location=location,
        dimstyle=DIMSTYLE_NAME,
        override=_override(
            backend, annotation, drawing, view, length=False),
        dxfattribs={'layer': LAYER_DIMENSIONS},
    )
    _finish(dim, value_text)
    if geom.leader is not None:
        # Same leader stroke SVG/PDF/LaTeX/R12 draw (#4213 FU-C).
        backend.modelspace.add_line(
            geom.leader[0], geom.leader[1],
            dxfattribs={'layer': LAYER_DIMENSIONS})
    return True


def emit_ordinate_dimension(backend, annotation, drawing) -> bool:
    laid = annotation._layout(backend, drawing)
    if laid is None:
        return False
    geom, value_text = laid
    view = _view_of(annotation)
    axis = str(getattr(geom, 'axis', getattr(annotation, 'axis', 'x'))).lower()
    offset = (
        geom.leader_end[0] - geom.feature[0],
        geom.leader_end[1] - geom.feature[1],
    )
    factory = (
        backend.modelspace.add_ordinate_x_dim
        if axis == 'x' else backend.modelspace.add_ordinate_y_dim
    )
    dim = factory(
        feature_location=geom.feature,
        offset=offset,
        origin=geom.origin,
        dimstyle=DIMSTYLE_NAME,
        override=_override(backend, annotation, drawing, view),
        dxfattribs={'layer': LAYER_DIMENSIONS},
    )
    _finish(dim, value_text)
    return True


def emit_baseline_dimension(backend, annotation, drawing) -> bool:
    laid = annotation._layout(backend, drawing)
    if laid is None:
        return False
    geom, value_text = laid
    view = _view_of(annotation)
    dim = backend.modelspace.add_aligned_dim(
        p1=geom.a,
        p2=geom.b,
        distance=_signed_offset(geom),
        dimstyle=DIMSTYLE_NAME,
        override=_override(backend, annotation, drawing, view),
        dxfattribs={'layer': LAYER_DIMENSIONS},
    )
    _finish(dim, value_text)
    return True


def emit_dimension(backend, annotation, drawing) -> bool:
    """Emit a true ``DIMENSION`` for a supported annotation class."""
    from kenforma.drawing.annotation.angular import AngularDimension
    from kenforma.drawing.annotation.dimension import (
        DiameterDimension,
        LinearDimension,
    )
    from kenforma.drawing.annotation.ordinate import (
        BaselineDimension,
        OrdinateDimension,
    )
    from kenforma.drawing.annotation.radial import (
        DiametralDimension,
        RadialDimension,
        ThroughLineDimension,
    )

    if isinstance(annotation, BaselineDimension):
        return emit_baseline_dimension(backend, annotation, drawing)
    if isinstance(annotation, OrdinateDimension):
        return emit_ordinate_dimension(backend, annotation, drawing)
    if isinstance(annotation, AngularDimension):
        return emit_angular_dimension(backend, annotation, drawing)
    if isinstance(annotation, ThroughLineDimension):
        return emit_radial_dimension(
            backend, annotation, drawing, diameter=True)
    if isinstance(annotation, DiametralDimension):
        return emit_radial_dimension(
            backend, annotation, drawing, diameter=True)
    if isinstance(annotation, RadialDimension):
        return emit_radial_dimension(
            backend, annotation, drawing, diameter=False)
    if isinstance(annotation, (LinearDimension, DiameterDimension)):
        return emit_linear_dimension(backend, annotation, drawing)
    return False
