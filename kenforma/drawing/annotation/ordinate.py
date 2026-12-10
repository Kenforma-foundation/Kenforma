"""
kenforma.drawing.annotation.ordinate
====================================
``OrdinateDimension`` (Y14.5 §1.8.16) and ``BaselineDimension``
(Y14.5 §1.8.15) — both measure features relative to a shared datum
origin along a single axis.

Conceptual difference
---------------------

**Ordinate**: each feature gets a numeric value next to it, no
dimension line, no arrowhead — just a perpendicular leader from the
feature to the value text. The values share a common datum origin
implicitly (by their visual alignment along an axis).

**Baseline**: each feature gets a full dimension line stack — extension
lines, dimension line, arrowheads, value. Multiple dimensions share
a common origin extension line. Each dimension sits at a different
"level" (vertical offset from the origin) so they don't collide.

Both classes ship in this module because they share the datum-origin
pattern: the user constructs a ViewPoint for the origin once and
passes it to every Ordinate / Baseline dimension. Per the B5 design
discussion, we don't introduce a separate ``DatumOrigin`` annotation
type — repetition is bounded (typically 5-6 dimensions per drawing)
and a future refactor is mechanical if it becomes painful.

Axis semantics
--------------
Both dimension types take an ``axis`` parameter:

  - ``'x'`` — measure horizontal distance (signed if the feature is
    left of the origin)
  - ``'y'`` — measure vertical distance

Signed values vs. absolute: per Y14.5 §1.8.16.2, ordinate dimensions
display **absolute** values (no minus signs); direction is implied by
the value's position on the drawing. Baseline dimensions also display
absolute values per §1.8.15.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional, TYPE_CHECKING

from kenforma.drawing._abc import Annotation
from kenforma.drawing.annotation.tolerance import Tolerance

if TYPE_CHECKING:
    from kenforma.drawing.view.orthographic import ViewPoint
    from kenforma.drawing.document import Drawing
    from kenforma.drawing.backend.svg import SVGBackend


# ── Shared base ───────────────────────────────────────────────────────────────

@dataclass
class _DatumRelativeDimension(Annotation):
    """Shared base for OrdinateDimension and BaselineDimension.

    Both measure a single feature point's distance from a datum
    origin along one axis. Subclasses differ only in how they render.
    """

    origin:    'ViewPoint' = None
    feature:   'ViewPoint' = None
    axis:      str = 'x'
    tolerance: Optional[Tolerance] = None
    precision: int = 3
    units:     str = 'inherit'

    def __post_init__(self):
        if self.origin is None:
            raise ValueError(
                f'{type(self).__name__} requires an origin ViewPoint. '
                f'Construct via view.endpoint(named_face) on the datum feature.'
            )
        if self.feature is None:
            raise ValueError(
                f'{type(self).__name__} requires a feature ViewPoint.'
            )
        if self.axis not in ('x', 'y'):
            raise ValueError(
                f'{type(self).__name__} axis must be "x" or "y", got '
                f'{self.axis!r}.'
            )
        if self.precision < 0:
            raise ValueError(
                f'{type(self).__name__} precision must be >= 0, got '
                f'{self.precision}.'
            )

    def uses_default_tolerance(self) -> bool:
        return self.tolerance is None

    def _effective_tolerance(self, drawing):
        from kenforma.geometry.dimension import effective_dimension_tolerance
        return effective_dimension_tolerance(self, drawing)

    def _value_text(self, distance: float, drawing) -> str:
        from kenforma.drawing.annotation.units import dim_units_for, format_length
        return format_length(
            distance, self._effective_tolerance(drawing),
            dim_units_for(drawing, self), prefix='',
        )

    def _measured_distance(self, ox: float, oy: float,
                           fx: float, fy: float) -> float:
        """Distance from origin to feature along the configured axis.
        Signed in math; the caller takes ``abs()`` for display per
        Y14.5 §1.8.16.2.

        Takes coordinates rather than reading the ViewPoints, because
        two callers want it in two spaces: ``_model_distance`` below for
        the printed value, and the layout pass for drawn extent.
        """
        if self.axis == 'x':
            return fx - ox
        return fy - oy

    def _model_distance(self) -> float:
        """The distance this dimension **prints**, in model mm.

        Signed, like ``_measured_distance``; callers take ``abs()``.

        The sheet separation divided by the view's scale. The two are
        the same number only at 1:1, and the value on a drawing
        describes the part, not the paper. See
        ``dimension.to_model_mm``, which carries the full account.
        """
        from kenforma.drawing.annotation.dimension import (
            _same_view, _view_point_to_sheet, to_model_mm,
        )

        _same_view(self.origin, self.feature)
        view = self.origin.view
        if getattr(view, '_breaks', None):
            to_source = getattr(view, 'to_source_local', None)
            if callable(to_source):
                ox, oy = to_source(self.origin.resolve())
                fx, fy = to_source(self.feature.resolve())
                return self._measured_distance(ox, oy, fx, fy)
        ox, oy = _view_point_to_sheet(self.origin)
        fx, fy = _view_point_to_sheet(self.feature)
        return to_model_mm(
            self._measured_distance(ox, oy, fx, fy), view)



# ── Baseline geometry (shared by render, render_pdf and the layout pass) ──────

@dataclass(frozen=True)
class BaselineGeometry:
    """Every point needed to draw one ``BaselineDimension``.

    Read-only geometry, computed from sheet-mm endpoints and the
    dimension's level. ``BaselineDimension.render`` and ``render_pdf``
    both build from this, and ``autodim._layout`` reads it to estimate
    how much sheet a baseline dimension covers before it is rendered —
    so a layout decision and the drawn result cannot disagree.
    """

    origin:      tuple    # datum origin, sheet mm
    feature:     tuple    # feature point, sheet mm
    distance:    float    # measured distance along the axis (absolute)
    offset:      float    # perpendicular offset of the dimension line
    dim_a:       tuple    # arrowhead tip on the origin side
    dim_b:       tuple    # arrowhead tip on the feature side
    ext_o_start: tuple
    ext_o_end:   tuple
    ext_f_start: tuple
    ext_f_end:   tuple
    text_pos:    tuple
    u_along:     tuple
    u_perp:      tuple

    @property
    def a(self) -> tuple:
        """Origin endpoint, the name ``emit_linear_dimension`` reads."""
        return self.origin

    @property
    def b(self) -> tuple:
        """Feature endpoint, the name ``emit_linear_dimension`` reads."""
        return self.feature


def compute_baseline_geometry(
    *,
    origin:      tuple,
    feature:     tuple,
    axis:        str,
    level:       int,
    base_offset: float,
    measured:    float = None,
) -> BaselineGeometry:
    """Compute a baseline dimension's drawn geometry in sheet mm.

    ``origin`` and ``feature`` are already-resolved sheet-mm points.
    The dimension line sits ``base_offset + level * BASELINE_LEVEL_STEP_MM``
    from the origin along the axis perpendicular, which is how a
    baseline set stacks without its dimension lines colliding
    (Y14.5 §1.8.15).

    ``measured`` is the value the dimension **prints**, in model mm. It
    is a separate argument because it is the one field here that is not
    a property of the drawn geometry: at a scaled view the sheet points
    are half as far apart as the part is, and the text has to say what
    the part is. Left ``None``, it falls back to the sheet separation —
    correct at 1:1, and what the layout pass wants, since that caller is
    estimating how much paper the dimension covers rather than
    typesetting it.
    """
    from kenforma.drawing.backend._styles import (
        DIM_EXTENSION_GAP, DIM_EXTENSION_OVERSHOOT,
        DIM_TEXT_GAP, BASELINE_LEVEL_STEP_MM,
    )

    ox, oy = origin
    fx, fy = feature

    offset = base_offset + level * BASELINE_LEVEL_STEP_MM

    if axis == 'x':
        # Measurement along X → dimension line is horizontal (along X),
        # offset is in +Y. Extension lines are vertical.
        nx, ny = 0.0, 1.0   # perpendicular
        ux, uy = 1.0, 0.0   # along
        distance = abs(fx - ox) if measured is None else abs(measured)
    else:
        # Measurement along Y → dimension line is vertical (along Y),
        # offset is in +X.
        nx, ny = 1.0, 0.0
        ux, uy = 0.0, 1.0
        distance = abs(fy - oy) if measured is None else abs(measured)

    ext_o_start = (ox + DIM_EXTENSION_GAP * nx,
                   oy + DIM_EXTENSION_GAP * ny)
    ext_o_end   = (ox + (offset + DIM_EXTENSION_OVERSHOOT) * nx,
                   oy + (offset + DIM_EXTENSION_OVERSHOOT) * ny)
    # The feature extension line is anchored at the feature point but
    # projected onto the dimension-line axis: it sits at the feature's
    # x (for axis='x') or y (for axis='y').
    if axis == 'x':
        ext_f_start = (fx + DIM_EXTENSION_GAP * nx,
                       oy + DIM_EXTENSION_GAP * ny)
        ext_f_end   = (fx + (offset + DIM_EXTENSION_OVERSHOOT) * nx,
                       oy + (offset + DIM_EXTENSION_OVERSHOOT) * ny)
        dim_a = (ox + offset * nx, oy + offset * ny)
        dim_b = (fx + offset * nx, oy + offset * ny)
    else:
        ext_f_start = (ox + DIM_EXTENSION_GAP * nx,
                       fy + DIM_EXTENSION_GAP * ny)
        ext_f_end   = (ox + (offset + DIM_EXTENSION_OVERSHOOT) * nx,
                       fy + (offset + DIM_EXTENSION_OVERSHOOT) * ny)
        dim_a = (ox + offset * nx, oy + offset * ny)
        dim_b = (ox + offset * nx, fy + offset * ny)

    mid_x = (dim_a[0] + dim_b[0]) / 2.0
    mid_y = (dim_a[1] + dim_b[1]) / 2.0
    text_pos = (mid_x + DIM_TEXT_GAP * nx, mid_y + DIM_TEXT_GAP * ny)

    return BaselineGeometry(
        origin=origin, feature=feature,
        distance=distance, offset=offset,
        dim_a=dim_a, dim_b=dim_b,
        ext_o_start=ext_o_start, ext_o_end=ext_o_end,
        ext_f_start=ext_f_start, ext_f_end=ext_f_end,
        text_pos=text_pos,
        u_along=(ux, uy), u_perp=(nx, ny),
    )

# ── OrdinateDimension ─────────────────────────────────────────────────────────

@dataclass
class OrdinateDimension(_DatumRelativeDimension):
    """Single-feature ordinate dimension.

    Wave 234 leftover: shop-sheet consume of
    ``DimensionKind.ORDINATE``. Same short
    perpendicular leader this class already
    draws; the rail now marks
    ``class="ordinate"`` so a sheet that
    drops the token is not a view of the
    declaration. Overlay ordinate form stays
    #821; Mark as ordinate form stays #1309.
    ``LINEAR`` stays the offset span.
    Angular stays ``d7cf909c``. Hole stays
    ``a7636776``. Through-line stays
    ``cbbb972c``. Chain stays ``c7960e67``.
    Origin stays ``c7f04d1c``. Between
    extremities stay ``716ac921``. Composite
    stays ``d6e8273b``. ``BASELINE`` stays
    the shared-origin stack. This leftover
    is the sheet consume, not a second
    table. The rail gained no field.

    Parameters
    ----------
    origin
        ViewPoint at the datum origin. Multiple OrdinateDimensions
        sharing this origin form an ordinate-dimensioning set —
        Y14.5 §1.8.16's standard chart-recorder-style layout.
    feature
        ViewPoint at the feature being dimensioned.
    axis
        ``'x'`` or ``'y'`` — which axis the measurement runs along.
    pos
        Sheet-mm point where the value text sits. Defaults to a
        position derived from the feature point + a small offset
        along the perpendicular axis; the user can override.
    tolerance
        Tolerance spec. None → uses Drawing.default_tolerance.
    precision
        Decimal places. Default 3.

    Render
    ------
    - **Short perpendicular leader** from the feature to the value
      text (ORDINATE_LEADER_MM long, in the +X or +Y direction
      depending on ``axis`` — for ``axis='x'`` the leader goes up
      in +Y; for ``axis='y'`` it goes right in +X).
    - **Value text** at the leader's far end. No prefix, no arrowhead,
      no dimension line.

    Per Y14.5 §1.8.16.2 the displayed value is always positive —
    direction is implied by the feature's location on the drawing.
    """

    # Add pos as an explicit parameter (the base doesn't have one
    # because the two subclasses use it differently).
    pos: Optional[tuple] = None

    def __post_init__(self):
        super().__post_init__()
        if self.pos is not None:
            self.pos = tuple(self.pos)

    def render(self, backend: 'SVGBackend', drawing: 'Drawing') -> None:
        from kenforma.drawing.annotation._svg_helpers import svg_font_size
        from kenforma.drawing.annotation.dimension import _view_point_to_sheet
        from kenforma.drawing.backend._styles import (
            DIMENSION_LINE_STYLE,
            dim_text_height,
            ORDINATE_LEADER_MM,
            fmt,
        )
        from kenforma.drawing.backend.svg import _xml_escape

        ox, oy = _view_point_to_sheet(self.origin)
        fx, fy = _view_point_to_sheet(self.feature)
        distance = abs(self._model_distance())

        # Leader direction: perpendicular to the measurement axis.
        if self.axis == 'x':
            # Measurement along X → leader goes in +Y.
            lx0, ly0 = fx, fy
            lx1, ly1 = fx, fy + ORDINATE_LEADER_MM
            text_anchor = 'middle'
        else:
            # Measurement along Y → leader goes in +X.
            lx0, ly0 = fx, fy
            lx1, ly1 = fx + ORDINATE_LEADER_MM, fy
            text_anchor = 'start'

        # Allow user to override the text position.
        text_pos = self.pos if self.pos is not None else (lx1, ly1)

        # Value formatting.
        value_text = self._value_text(distance, drawing)

        stroke = DIMENSION_LINE_STYLE['stroke']
        sw     = fmt(DIMENSION_LINE_STYLE['stroke_width'])

        # Wave 234 leftover: shop-sheet consume of
        # DimensionKind.ORDINATE. Overlay ordinate
        # form stays #821; Mark as ordinate form
        # stays #1309. The class token is the sheet
        # mark — a LinearDimension stays the
        # #776 offset span and does not invent
        # this token. Angular stays d7cf909c.
        # Hole stays a7636776. Through-line stays
        # cbbb972c. Chain stays c7960e67. Origin
        # stays c7f04d1c. BASELINE stays the
        # shared-origin stack. The rail gained
        # no field.
        extras = []
        extras.append('ordinate')
        kind = f' {" ".join(extras)}' if extras else ''
        backend.emit_line(
            f'    <g class="ordinate-dimension{kind}" '
            f'stroke="{stroke}" stroke-width="{sw}" fill="none">'
        )
        # Perpendicular leader.
        backend.emit_line(
            f'      <line x1="{fmt(lx0)}" y1="{fmt(ly0)}" '
            f'x2="{fmt(lx1)}" y2="{fmt(ly1)}"/>'
        )
        # Value text — small offset past the leader tip.
        tx, ty = text_pos
        backend.emit_line(
            f'      <g transform="translate({fmt(tx)},{fmt(ty)}) scale(1,-1)" '
            f'stroke="none" fill="black">'
        )
        backend.emit_line(
            f'        <text x="0" y="0" '
            f'font-family="DejaVu Sans, Helvetica, Arial, Liberation Sans, sans-serif" font-size="{svg_font_size(dim_text_height(backend))}" '
            f'text-anchor="{text_anchor}">{_xml_escape(value_text)}</text>'
        )
        backend.emit_line('      </g>')
        backend.emit_line('    </g>')

    def render_pdf(self, backend, drawing: 'Drawing') -> None:
        """PDF parallel to ``render`` — same geometry, reportlab emit."""
        from kenforma.drawing.annotation.dimension import _view_point_to_sheet
        from kenforma.drawing.backend._styles import (
            ORDINATE_LEADER_MM, dim_text_height,
        )
        from kenforma.drawing.annotation._pdf_helpers import (
            pdf_draw_line, pdf_draw_text, pdf_setup_dimension_style,
        )

        ox, oy = _view_point_to_sheet(self.origin)
        fx, fy = _view_point_to_sheet(self.feature)
        distance = abs(self._model_distance())

        if self.axis == 'x':
            lx0, ly0 = fx, fy
            lx1, ly1 = fx, fy + ORDINATE_LEADER_MM
            text_anchor = 'middle'
        else:
            lx0, ly0 = fx, fy
            lx1, ly1 = fx + ORDINATE_LEADER_MM, fy
            text_anchor = 'start'

        text_pos = self.pos if self.pos is not None else (lx1, ly1)

        value_text = self._value_text(distance, drawing)

        c = backend._canvas
        c.saveState()
        pdf_setup_dimension_style(c)
        pdf_draw_line(c, (lx0, ly0), (lx1, ly1))
        pdf_draw_text(c, text_pos[0], text_pos[1], value_text,
                      size=dim_text_height(backend), anchor=text_anchor)
        c.restoreState()

    def render_latex(self, backend, drawing: 'Drawing') -> None:
        """TikZ parallel to ``render`` — same geometry, TikZ emit."""
        from kenforma.drawing.annotation._latex_helpers import (
            tex_draw_line, tex_draw_text,
        )
        from kenforma.drawing.annotation.dimension import _view_point_to_sheet
        from kenforma.drawing.backend._styles import (
            ORDINATE_LEADER_MM, dim_text_height,
        )

        ox, oy = _view_point_to_sheet(self.origin)
        fx, fy = _view_point_to_sheet(self.feature)
        distance = abs(self._model_distance())

        if self.axis == 'x':
            lx0, ly0 = fx, fy
            lx1, ly1 = fx, fy + ORDINATE_LEADER_MM
            text_anchor = 'middle'
        else:
            lx0, ly0 = fx, fy
            lx1, ly1 = fx + ORDINATE_LEADER_MM, fy
            text_anchor = 'start'

        text_pos = self.pos if self.pos is not None else (lx1, ly1)

        value_text = self._value_text(distance, drawing)

        tex_draw_line(backend, (lx0, ly0), (lx1, ly1))
        tex_draw_text(backend, text_pos[0], text_pos[1], value_text,
                      size=dim_text_height(backend), anchor=text_anchor)


    def render_dxf(self, backend, drawing: 'Drawing') -> None:
        """R12 parallel to ``render`` — same geometry, DXF emit."""
        from kenforma.drawing.annotation._dxf_helpers import (
            dxf_draw_line, dxf_draw_text,
        )
        from kenforma.drawing.annotation.dimension import _view_point_to_sheet
        from kenforma.drawing.backend._styles import (
            ORDINATE_LEADER_MM, dim_text_height,
        )

        ox, oy = _view_point_to_sheet(self.origin)
        fx, fy = _view_point_to_sheet(self.feature)
        distance = abs(self._model_distance())

        if self.axis == 'x':
            lx0, ly0 = fx, fy
            lx1, ly1 = fx, fy + ORDINATE_LEADER_MM
            text_anchor = 'middle'
        else:
            lx0, ly0 = fx, fy
            lx1, ly1 = fx + ORDINATE_LEADER_MM, fy
            text_anchor = 'start'

        text_pos = self.pos if self.pos is not None else (lx1, ly1)

        value_text = self._value_text(distance, drawing)

        dxf_draw_line(backend, (lx0, ly0), (lx1, ly1))
        dxf_draw_text(backend, text_pos[0], text_pos[1], value_text,
                      size=dim_text_height(backend), anchor=text_anchor)

    def _layout(self, backend, drawing: 'Drawing'):
        """Leader end and value text — the same pair SVG prints."""
        from kenforma.drawing.annotation.dimension import _view_point_to_sheet
        from kenforma.drawing.backend._styles import ORDINATE_LEADER_MM

        origin = _view_point_to_sheet(self.origin)
        feature = _view_point_to_sheet(self.feature)
        distance = abs(self._model_distance())
        if self.axis == 'x':
            leader_end = (feature[0], feature[1] + ORDINATE_LEADER_MM)
        else:
            leader_end = (feature[0] + ORDINATE_LEADER_MM, feature[1])
        text_pos = self.pos if self.pos is not None else leader_end
        value_text = self._value_text(distance, drawing)
        geom = OrdinateGeometry(
            origin=origin,
            feature=feature,
            leader_end=leader_end,
            text_pos=text_pos,
            axis=self.axis,
        )
        return geom, value_text


@dataclass(frozen=True)
class OrdinateGeometry:
    """Sheet-mm leader used by the R2013 ordinate ``DIMENSION``."""

    origin:     tuple
    feature:    tuple
    leader_end: tuple
    text_pos:   tuple
    axis:       str


@dataclass
class BaselineDimension(_DatumRelativeDimension):
    """One dimension in a baseline-dimension stack.

    Wave 235 leftover: shop-sheet consume of
    ``DimensionKind.BASELINE``. Same shared-origin
    level-offset stack this class already
    draws; the rail now marks
    ``class="baseline"`` so a sheet that
    drops the token is not a view of the
    declaration. Overlay baseline stack stays
    #830; Mark as baseline form stays #1300.
    ``LINEAR`` stays the offset span.
    Ordinate stays ``8e0d8d21``. Angular stays
    ``d7cf909c``. Hole stays
    ``a7636776``. Through-line stays
    ``cbbb972c``. Chain stays ``c7960e67``.
    Origin stays ``c7f04d1c``. Between
    extremities stay ``716ac921``. Composite
    stays ``d6e8273b``. This leftover
    is the sheet consume, not a second
    table. The rail gained no field.

    Parameters
    ----------
    origin
        ViewPoint at the baseline / datum origin. Shared across
        every BaselineDimension in the stack.
    feature
        ViewPoint at the feature being dimensioned.
    axis
        ``'x'`` or ``'y'``.
    level
        Stack position. Each baseline dimension in a set sits at a
        different level so the dimension lines don't collide. The
        first dimension typically uses ``level=0``, the second
        ``level=1``, etc. The dimension line's perpendicular offset
        from the origin is ``base_offset + level × BASELINE_LEVEL_STEP``.
    base_offset
        Perpendicular distance from the origin axis to the **first**
        (level=0) dimension line, in sheet mm. Default 15 mm.
    tolerance, precision
        Same as OrdinateDimension.

    Render
    ------
    - **Extension line from origin** — from the origin point, perpendicular
      to the axis, extending to past the dimension line.
    - **Extension line from feature** — same, from the feature point.
    - **Dimension line** — parallel to the measurement axis, at the
      level-determined offset.
    - **Arrowheads** at both ends of the dimension line.
    - **Value text** centred above the dimension line.

    Per Y14.5 §1.8.15 baseline values are absolute (always positive).
    """

    level: int = 0
    base_offset: float = 15.0

    def __post_init__(self):
        super().__post_init__()
        if self.level < 0:
            raise ValueError(
                f'BaselineDimension level must be >= 0, got {self.level}.'
            )

    def render(self, backend: 'SVGBackend', drawing: 'Drawing') -> None:
        from kenforma.drawing.annotation._svg_helpers import svg_font_size
        from kenforma.drawing.annotation.dimension import (
            _view_point_to_sheet, _line_svg, _arrowhead_svg,
        )
        from kenforma.drawing.backend._styles import (
            DIMENSION_LINE_STYLE,
            DIM_ARROWHEAD_LENGTH, DIM_ARROWHEAD_HALF_WIDTH,
            dim_text_height,
            ARROWHEAD_FILL,
            fmt,
        )
        from kenforma.drawing.backend.svg import _xml_escape

        geom = compute_baseline_geometry(
            origin=_view_point_to_sheet(self.origin),
            feature=_view_point_to_sheet(self.feature),
            axis=self.axis,
            level=self.level,
            base_offset=self.base_offset,
            measured=abs(self._model_distance()),
        )
        distance = geom.distance
        ux, uy = geom.u_along
        nx, ny = geom.u_perp
        ext_o_start, ext_o_end = geom.ext_o_start, geom.ext_o_end
        ext_f_start, ext_f_end = geom.ext_f_start, geom.ext_f_end
        dim_a, dim_b = geom.dim_a, geom.dim_b

        # Value formatting.
        value_text = self._value_text(distance, drawing)

        text_x, text_y = geom.text_pos

        stroke = DIMENSION_LINE_STYLE['stroke']
        sw     = fmt(DIMENSION_LINE_STYLE['stroke_width'])

        # Wave 235 leftover: shop-sheet consume of
        # DimensionKind.BASELINE. Overlay baseline
        # stack stays #830; Mark as baseline form
        # stays #1300. The class token is the sheet
        # mark — a LinearDimension stays the
        # #776 offset span and does not invent
        # this token. Ordinate stays 8e0d8d21.
        # Angular stays d7cf909c.
        # Hole stays a7636776. Through-line stays
        # cbbb972c. Chain stays c7960e67. Origin
        # stays c7f04d1c. The rail gained
        # no field.
        extras = []
        extras.append('baseline')
        kind = f' {" ".join(extras)}' if extras else ''
        backend.emit_line(
            f'    <g class="baseline-dimension{kind}" '
            f'stroke="{stroke}" stroke-width="{sw}" fill="none">'
        )
        # Extension lines.
        backend.emit_line(_line_svg(ext_o_start, ext_o_end))
        backend.emit_line(_line_svg(ext_f_start, ext_f_end))
        # Dimension line.
        backend.emit_line(_line_svg(dim_a, dim_b))
        # Arrowheads pointing inward.
        backend.emit_line(_arrowhead_svg(
            tip=dim_a,
            u_inward=(ux, uy),
            u_perp=(nx, ny),
            length=DIM_ARROWHEAD_LENGTH,
            half_width=DIM_ARROWHEAD_HALF_WIDTH,
            fill=ARROWHEAD_FILL,
        ))
        backend.emit_line(_arrowhead_svg(
            tip=dim_b,
            u_inward=(-ux, -uy),
            u_perp=(nx, ny),
            length=DIM_ARROWHEAD_LENGTH,
            half_width=DIM_ARROWHEAD_HALF_WIDTH,
            fill=ARROWHEAD_FILL,
        ))
        # Value text.
        backend.emit_line(
            f'      <g transform="translate({fmt(text_x)},{fmt(text_y)}) '
            f'scale(1,-1)" stroke="none" fill="black">'
        )
        backend.emit_line(
            f'        <text x="0" y="0" '
            f'font-family="DejaVu Sans, Helvetica, Arial, Liberation Sans, sans-serif" font-size="{svg_font_size(dim_text_height(backend))}" '
            f'text-anchor="middle">{_xml_escape(value_text)}</text>'
        )
        backend.emit_line('      </g>')
        backend.emit_line('    </g>')
    def render_pdf(self, backend, drawing: 'Drawing') -> None:
        """PDF parallel to ``render`` — same geometry, reportlab emit."""
        from kenforma.drawing.annotation.dimension import _view_point_to_sheet
        from kenforma.drawing.backend._styles import (
            DIM_ARROWHEAD_LENGTH, DIM_ARROWHEAD_HALF_WIDTH,
            dim_text_height,
        )
        from kenforma.drawing.annotation._pdf_helpers import (
            pdf_draw_line, pdf_draw_arrowhead, pdf_draw_text,
            pdf_setup_dimension_style,
        )

        geom = compute_baseline_geometry(
            origin=_view_point_to_sheet(self.origin),
            feature=_view_point_to_sheet(self.feature),
            axis=self.axis,
            level=self.level,
            base_offset=self.base_offset,
            measured=abs(self._model_distance()),
        )
        distance = geom.distance
        ux, uy = geom.u_along
        nx, ny = geom.u_perp
        ext_o_start, ext_o_end = geom.ext_o_start, geom.ext_o_end
        ext_f_start, ext_f_end = geom.ext_f_start, geom.ext_f_end
        dim_a, dim_b = geom.dim_a, geom.dim_b

        value_text = self._value_text(distance, drawing)

        text_x, text_y = geom.text_pos

        c = backend._canvas
        c.saveState()
        pdf_setup_dimension_style(c)
        pdf_draw_line(c, ext_o_start, ext_o_end)
        pdf_draw_line(c, ext_f_start, ext_f_end)
        pdf_draw_line(c, dim_a, dim_b)
        pdf_draw_arrowhead(c, tip=dim_a, u_inward=(ux, uy),
                           u_perp=(nx, ny),
                           length=DIM_ARROWHEAD_LENGTH,
                           half_width=DIM_ARROWHEAD_HALF_WIDTH)
        pdf_draw_arrowhead(c, tip=dim_b, u_inward=(-ux, -uy),
                           u_perp=(nx, ny),
                           length=DIM_ARROWHEAD_LENGTH,
                           half_width=DIM_ARROWHEAD_HALF_WIDTH)
        pdf_draw_text(c, text_x, text_y, value_text,
                      size=dim_text_height(backend), anchor='middle')
        c.restoreState()

    def render_latex(self, backend, drawing: 'Drawing') -> None:
        """TikZ parallel to ``render`` — same geometry, TikZ emit."""
        from kenforma.drawing.annotation._latex_helpers import (
            tex_draw_arrowhead, tex_draw_line, tex_draw_text,
        )
        from kenforma.drawing.annotation.dimension import _view_point_to_sheet
        from kenforma.drawing.backend._styles import (
            DIM_ARROWHEAD_HALF_WIDTH, DIM_ARROWHEAD_LENGTH, dim_text_height,
        )

        geom = compute_baseline_geometry(
            origin=_view_point_to_sheet(self.origin),
            feature=_view_point_to_sheet(self.feature),
            axis=self.axis,
            level=self.level,
            base_offset=self.base_offset,
            measured=abs(self._model_distance()),
        )
        distance = geom.distance
        ux, uy = geom.u_along
        nx, ny = geom.u_perp

        value_text = self._value_text(distance, drawing)

        tex_draw_line(backend, geom.ext_o_start, geom.ext_o_end)
        tex_draw_line(backend, geom.ext_f_start, geom.ext_f_end)
        tex_draw_line(backend, geom.dim_a, geom.dim_b)
        tex_draw_arrowhead(backend, tip=geom.dim_a, u_inward=(ux, uy),
                           u_perp=(nx, ny),
                           length=DIM_ARROWHEAD_LENGTH,
                           half_width=DIM_ARROWHEAD_HALF_WIDTH)
        tex_draw_arrowhead(backend, tip=geom.dim_b, u_inward=(-ux, -uy),
                           u_perp=(nx, ny),
                           length=DIM_ARROWHEAD_LENGTH,
                           half_width=DIM_ARROWHEAD_HALF_WIDTH)
        tex_draw_text(backend, geom.text_pos[0], geom.text_pos[1], value_text,
                      size=dim_text_height(backend), anchor='middle',
                      fill_background=True)


    def render_dxf(self, backend, drawing: 'Drawing') -> None:
        """R12 parallel to ``render`` — same geometry, DXF emit."""
        from kenforma.drawing.annotation._dxf_helpers import (
            dxf_draw_arrowhead, dxf_draw_line, dxf_draw_text,
        )
        from kenforma.drawing.annotation.dimension import _view_point_to_sheet
        from kenforma.drawing.backend._styles import (
            DIM_ARROWHEAD_HALF_WIDTH, DIM_ARROWHEAD_LENGTH, dim_text_height,
        )

        geom = compute_baseline_geometry(
            origin=_view_point_to_sheet(self.origin),
            feature=_view_point_to_sheet(self.feature),
            axis=self.axis,
            level=self.level,
            base_offset=self.base_offset,
            measured=abs(self._model_distance()),
        )
        distance = geom.distance
        ux, uy = geom.u_along
        nx, ny = geom.u_perp

        value_text = self._value_text(distance, drawing)

        dxf_draw_line(backend, geom.ext_o_start, geom.ext_o_end)
        dxf_draw_line(backend, geom.ext_f_start, geom.ext_f_end)
        dxf_draw_line(backend, geom.dim_a, geom.dim_b)
        dxf_draw_arrowhead(backend, tip=geom.dim_a, u_inward=(ux, uy),
                           u_perp=(nx, ny),
                           length=DIM_ARROWHEAD_LENGTH,
                           half_width=DIM_ARROWHEAD_HALF_WIDTH)
        dxf_draw_arrowhead(backend, tip=geom.dim_b, u_inward=(-ux, -uy),
                           u_perp=(nx, ny),
                           length=DIM_ARROWHEAD_LENGTH,
                           half_width=DIM_ARROWHEAD_HALF_WIDTH)
        dxf_draw_text(backend, geom.text_pos[0], geom.text_pos[1], value_text,
                      size=dim_text_height(backend), anchor='middle')

    def _layout(self, backend, drawing: 'Drawing'):
        """Laid-out ``a`` / ``b`` / ``dim_a`` and the SVG value string."""
        from kenforma.drawing.annotation.dimension import _view_point_to_sheet

        geom = compute_baseline_geometry(
            origin=_view_point_to_sheet(self.origin),
            feature=_view_point_to_sheet(self.feature),
            axis=self.axis,
            level=self.level,
            base_offset=self.base_offset,
            measured=abs(self._model_distance()),
        )
        distance = geom.distance
        value_text = self._value_text(distance, drawing)
        return geom, value_text
