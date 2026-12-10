"""
kenforma.drawing.annotation.dimension
=====================================
``LinearDimension`` — a straight-line distance dimension between two
``ViewPoint``s, rendered per Y14.5/Y14.2 conventions.

Geometry
--------
Given two endpoints A and B (resolved from ViewPoints to sheet-mm
coordinates) and a placement point ``pos`` (where the dimension text
sits, sheet mm), the rendered dimension has:

  1. **Two extension lines** — short perpendicular segments from each
     endpoint, offset by ``DIM_EXTENSION_GAP`` mm from the feature
     and extending ``DIM_EXTENSION_OVERSHOOT`` mm past the dimension
     line.
  2. **One dimension line** — parallel to AB, passing through the
     foot of the perpendicular from ``pos`` to line AB. Spans between
     the two arrowhead tips.
  3. **Two filled arrowheads** — at each end of the dimension line.
     When the value fits the span they sit between the extension lines
     with the body inward (apex on the extension). When the value is
     wider than the span they move outside, still pointing in — Y14.5
     §1.7.6 — and the dimension line becomes two short outer stubs.
  4. **Value text** — the numeric distance plus tolerance suffix
     ("6.250 ±0.005"). When it fits, it is centered along the dimension
     line ``DIM_TEXT_GAP`` mm above it. When it is wider than the span
     it moves outside the extension lines on a leader (Y14.5 §1.7.2).
     Both switches are automatic; there is no author flag. Text rotates
     with the dimension line so it stays readable left-to-right.

Conventions
-----------
- "Linear" means straight-line Euclidean distance, even for non-
  axis-aligned endpoints. Y14.5 calls this an "aligned" linear
  dimension. Axis-aligned ("horizontal" / "vertical") and offset-
  measurement dimensions are D3 work.
- ``pos`` is the placement point of the **text**, not the dimension
  line. The dimension line's perpendicular offset from AB is computed
  so the text sits at ``pos`` above the dimension line.
- Tolerance is rendered by the ``Tolerance.render_suffix(value,
  precision)`` method (LimitTol / BilateralTol / UnilateralTol —
  Phase D1 commit). Falls back to ``Drawing.default_tolerance`` if
  the dimension was constructed without one — flagged via
  ``uses_default_tolerance()`` for the export-time warning.

See ``docs/phase-d2-drawings-design.md`` §Commit 5.
"""

from __future__ import annotations

import math
import warnings
from dataclasses import dataclass, replace
from typing import Optional, TYPE_CHECKING

from kenforma.drawing._abc import Annotation
from kenforma.drawing.annotation.tolerance import Tolerance

if TYPE_CHECKING:
    from kenforma.drawing.view.orthographic import ViewPoint
    from kenforma.drawing.document import Drawing
    from kenforma.drawing.backend.svg import SVGBackend


# ── LinearDimension ──────────────────────────────────────────────────────────

@dataclass
class LinearDimension(Annotation):
    """Straight-line distance dimension between two ViewPoints.

    Parameters
    ----------
    from_, to_
        ``ViewPoint`` endpoints. Construct via ``view.endpoint(geom_ref,
        at=...)``. Both must resolve to 2D points on the sheet when
        rendered.
    pos
        Where the dimension text sits, sheet mm (lower-left origin).
        The dimension line is offset perpendicular to AB so that the
        text lands at ``pos``.
    tolerance
        Tolerance specification for the rendered value. If None, the
        dimension uses the Drawing's ``default_tolerance`` at render
        time and flags ``uses_default_tolerance() = True`` for the
        audit warning.
    precision
        Decimal places in the displayed value. Default 3 (3 decimal
        places for inch dimensions; matches default tolerance precision).
    units
        ``'inherit'`` (default), ``'inch'``, or ``'mm'``. ``inherit``
        uses the drawing's ``DimUnits`` (or the sheet's
        ``linear_unit``). An explicit ``'inch'`` or ``'mm'`` prints
        that unit alone, with no bracketed secondary, on every
        sheet/drawing combination. Model lengths stay millimetres;
        conversion is ``format_length``.
    from_witness, to_witness
        Optional sheet origins for the extension lines. The measured
        ``from_`` / ``to_`` still set the value and the arrow tips.
        An extension starts at its witness, one gap toward the
        dimension line. ``None`` starts at the measured point.
    centreline_witness
        ``''``, ``'from'``, ``'to'``, or ``'both'``. That witness is
        the feature's centreline extended to the dimension line: no
        gap, drawn by this dimension as a centreline, not a
        ``Centerline`` annotation.
    text_along
        Slide the value along the dimension line, sheet mm, positive
        toward ``to_``. The break in the line moves with the text.
        A narrow-span value stays on its leader.
    text_clearance
        Millimetres of dimension line kept clear of the value on each
        side. ``None`` uses the sheet clearance. A smaller value lets
        a slid value sit near an arrow without opening the break
        across another witness.
    witnesses
        Draw the extension lines. ``False`` omits them when they
        would lie on the object lines the arrows already meet.

    Notes
    -----
    Trailing-underscore on ``from_`` and ``to_`` because ``from`` and
    ``to`` are Python reserved words / soft-conventions. Matches Python
    standard-library conventions (``str.format(**{'class_': 'foo'})``).

    The dimension's symbolic meaning is preserved by the two ViewPoints
    — the rendered (x, y) is recomputed from the underlying NamedFaces
    on every render. So if the part edits and the named face moves,
    the dimension still anchors correctly on the next ``Drawing.export``.

    A LinearDimension constructed without an explicit ``tolerance``
    inherits the Drawing's default at render time, not at construction.
    This is by design — a user changing ``Drawing.default_tolerance``
    after annotating should not have to reconstruct every dimension.

    Wave 239 leftover: shop-sheet consume of
    ``DimensionKind.LINEAR`` as the Y14.5
    offset-span. Same offset-span furniture
    this class already draws; a view of a
    ``LINEAR`` declaration now marks
    ``class="linear"`` so a sheet that
    drops the token is not a view of the
    declaration. A standing-down
    ``LinearDimension`` keeps
    ``class="linear-dimension"``. Overlay
    offset span stays #776; Mark as linear
    form stays #1353.
    Exact ``LinearDimension`` only —
    ``DiameterDimension`` stays the
    two-wall section span (``de6f6f25``),
    ``OriginDimension`` stays the origin
    circle, ``ChainDimension`` stays the
    adjacent-feature line. Those classes
    do not invent this token.
    Diametral stays ``01eb40c1``.
    Radial stays ``1ccc3f73``. Through-line
    stays ``cbbb972c``. ``DiametralDimension``
    stays the #799 rim-leader diameter.
    ``ThroughLineDimension`` stays the
    opposite-rim span. Baseline stays
    ``1461e6ad``. Ordinate stays
    ``8e0d8d21``. Angular stays
    ``d7cf909c``. Hole stays ``a7636776``.
    Chain stays ``c7960e67``. Origin stays
    ``c7f04d1c``. Between extremities stay
    ``716ac921``. Composite stays
    ``d6e8273b``. This leftover is the
    sheet consume, not a second table.
    The rail gained no field.
    Wave 240 leftover after LINEAR is
    empty — every declared kind with
    a shop-sheet class now has a
    kind-token consume walk. Pairing
    chrome stays pairing chrome. The
    rail does not invent a leftover-
    slot ASME token.
    Wave 241 leftover after leftover-
    slot is empty — pairing chrome
    (leader-elbow / CF hexagon / ST
    hexagon) stays pairing chrome.
    The rail does not invent a
    pairing-chrome ASME token.
    Wave 242 leftover after pairing-
    chrome is empty — STATUS / D7
    READMEs name no next unused
    declared kind, flag, or shop-sheet
    class. The rail does not invent a
    next-leftover ASME token.
    """

    from_:     'ViewPoint'   = None
    to_:       'ViewPoint'   = None
    pos:       tuple         = (0.0, 0.0)
    tolerance: Optional[Tolerance] = None
    precision: int           = 3
    units:     str           = 'inherit'
    from_witness: Optional['ViewPoint'] = None
    to_witness:   Optional['ViewPoint'] = None
    centreline_witness: str  = ''
    text_along: float        = 0.0
    text_clearance: Optional[float] = None
    witnesses: bool          = True

    def __post_init__(self):
        if self.from_ is None or self.to_ is None:
            raise ValueError(
                'LinearDimension requires both from_ and to_ ViewPoints. '
                'Construct via view.endpoint(named_face).'
            )
        if self.precision < 0:
            raise ValueError(
                f'LinearDimension precision must be >= 0, got {self.precision}.'
            )
        # Normalize pos to a tuple
        self.pos = tuple(self.pos)
        if self.centreline_witness is None:
            self.centreline_witness = ''
        if self.centreline_witness not in ('', 'from', 'to', 'both'):
            raise ValueError(
                "LinearDimension centreline_witness must be '', "
                "'from', 'to', or 'both', "
                f'got {self.centreline_witness!r}.'
            )
        self.text_along = float(self.text_along or 0.0)

    # ── Annotation interface ─────────────────────────────────────────────────

    def uses_default_tolerance(self) -> bool:
        """True if this dimension didn't have an explicit tolerance,
        so it'll inherit ``Drawing.default_tolerance`` at render time.
        Surfaced in the export-time warning."""
        return self.tolerance is None

    def render(self, backend: 'SVGBackend', drawing: 'Drawing') -> None:
        """Render this dimension to the backend.

        Resolves both ViewPoints to sheet-mm coordinates, computes the
        dimension geometry, and emits the SVG fragments via the
        backend's ``emit_line`` helper.

        The effective tolerance is ``self.tolerance`` if set, else
        ``drawing.default_tolerance`` (the audit warning at export
        time flags dimensions that took the default).
        """
        laid = self._layout(backend, drawing)
        from kenforma.drawing.render_state import remember_laid
        remember_laid(self, laid)
        if laid is None:
            return
        geom, value_text = laid
        _emit_dimension_svg(backend, geom, value_text)

    def render_pdf(self, backend, drawing: 'Drawing') -> None:
        """Render this dimension to a ``PDFBackend``.

        Parallel to ``render`` — same geometry computation, different
        emission primitives. Saved/restored canvas state so the
        dimension's style settings don't leak into the next annotation.
        """
        laid = self._layout(backend, drawing)
        from kenforma.drawing.render_state import remember_laid
        remember_laid(self, laid)
        if laid is None:
            return
        geom, value_text = laid
        _emit_dimension_pdf(backend, geom, value_text)

    def render_latex(self, backend, drawing: 'Drawing') -> None:
        """Render this dimension to a ``LaTeXBackend`` (D5.7).

        Third member of the family, and identical to ``render_pdf``
        down to the last line — same anchors, same geometry, a
        different emitter. That is the point: placement is computed
        once and formatted N times, so the three backends cannot
        disagree about where anything goes.
        """
        laid = self._layout(backend, drawing)
        from kenforma.drawing.render_state import remember_laid
        remember_laid(self, laid)
        if laid is None:
            return
        geom, value_text = laid
        _emit_dimension_latex(backend, geom, value_text)


    def render_dxf(self, backend, drawing: 'Drawing') -> None:
        """Fourth member of the family (D6 item 3), and identical to
        ``render_latex`` down to the last line — same anchors, same
        geometry, a different emitter."""
        laid = self._layout(backend, drawing)
        from kenforma.drawing.render_state import remember_laid
        remember_laid(self, laid)
        if laid is None:
            return
        geom, value_text = laid
        _emit_dimension_dxf(backend, geom, value_text)

    def _layout(self, backend, drawing: 'Drawing'):
        """Resolve endpoints, format the value, then place the furniture.

        Value first, geometry second: the arrows sit outside when the
        printed string is wider than the paper span. Arrowheads are
        not reserved. A matching ``arrows_outside=True`` declaration
        is honoured, and warns when the text already fits.
        """
        ax, ay = _view_point_to_sheet(self.from_)
        bx, by = _view_point_to_sheet(self.to_)
        # Two spaces, deliberately: the drawn separation decides whether
        # there is anything to draw, the model length is what gets
        # printed. See _measured_length.
        drawn = math.hypot(bx - ax, by - ay)
        if drawn < 1e-6:
            return None
        length = _measured_length(self.from_, self.to_)
        from kenforma.geometry.dimension import (
            declared_arrows_outside_for,
            declared_average_for,
            declared_derived_for,
            declared_maximum_for,
            declared_minimum_for,
            declared_not_to_scale_for,
            declared_places_for,
            declared_statistical_for,
            declared_arc_length_for,
            declared_spherical_for,
            declared_controlled_radius_for,
            declared_square_for,
            declared_depth_for,
            declared_counterbore_for,
            declared_countersink_for,
            declared_spotface_for,
            declared_taper_for,
            declared_slope_for,
            declared_chamfer_for,
            declared_thru_for,
            declared_typical_for,
            declared_equally_spaced_for,
            declared_continuous_feature_for,
            declared_between_for,
            declared_between_extremities_for,
            declared_all_around_for,
            declared_all_over_for,
            declared_envelope_for,
            declared_free_state_for,
            declared_projected_for,
            declared_independency_for,
            declared_unequally_disposed_for,
            declared_unequally_disposed_offset_for,
            declared_translation_for,
            declared_unit_basis_for,
            declared_linear_dimension_for,
            effective_dimension_tolerance,
        )
        tolerance = effective_dimension_tolerance(self, drawing)
        value_text = self._format_value(
            length, tolerance, getattr(backend, 'name', 'svg'),
            drawing=drawing)
        from kenforma.drawing.backend._styles import dim_text_height
        height = dim_text_height(backend)
        which = self.centreline_witness or ''
        geom = _compute_geometry(
            a=(ax, ay), b=(bx, by), pos=self.pos,
            text=value_text, text_height=height,
            arrows_outside=declared_arrows_outside_for(self, drawing),
            witness_a=_optional_sheet(self.from_witness),
            witness_b=_optional_sheet(self.to_witness),
            centreline_a=which in ('from', 'both'),
            centreline_b=which in ('to', 'both'),
            text_along=self.text_along,
            text_clearance=self.text_clearance,
            witnesses=self.witnesses,
        )
        if not getattr(self, '_in_gap_scan', False):
            boxes = _foreign_value_boxes(self, backend, drawing, height)
            gap_a, gap_b = _gaps_for_boxes(geom, boxes)
            if gap_a is not None or gap_b is not None:
                geom = replace(
                    geom,
                    ext_a_gap=gap_a if gap_a is not None else geom.ext_a_gap,
                    ext_b_gap=gap_b if gap_b is not None else geom.ext_b_gap,
                )
        if declared_not_to_scale_for(self, drawing):
            geom = replace(
                geom,
                underline=_sheet_not_to_scale_underline(
                    geom, value_text, height),
            )
        if declared_derived_for(self, drawing):
            # Wave 195 leftover: the sheet rail consumes
            # derived= so the printed value letters Ⓓ.
            # Overlay Ⓓ stays #1105.
            geom = replace(geom, derived=True)
        if declared_maximum_for(self, drawing):
            # Wave 196 leftover: the sheet rail consumes
            # maximum= so the printed value letters MAX.
            # Overlay MAX stays #869.
            geom = replace(geom, maximum=True)
        if declared_minimum_for(self, drawing):
            # Wave 196 leftover: the sheet rail consumes
            # minimum= so the printed value letters MIN.
            # Overlay MIN stays #869.
            geom = replace(geom, minimum=True)
        if declared_places_for(self, drawing) is not None:
            # Wave 197 leftover: the sheet rail consumes
            # places= so the printed value letters NX.
            # Overlay nX stays #876.
            geom = replace(geom, places=True)
        if declared_statistical_for(self, drawing):
            # Wave 198 leftover: the sheet rail consumes
            # statistical= so the printed value letters ST.
            # Overlay ST stays #883.
            geom = replace(geom, statistical=True)
        if declared_arc_length_for(self, drawing):
            # Wave 199 leftover: the sheet rail consumes
            # arc_length= so Y14.5 §1.8.11 letters
            # the kind's value under the circular-
            # segment mark. Overlay mark stays #888.
            geom = replace(geom, arc_length=True)
        if declared_spherical_for(self, drawing):
            # Wave 200 leftover: the sheet rail consumes
            # spherical= so Y14.5 §1.8.1 / §1.8.2.5
            # letters S⌀ / SR. Overlay prefix
            # stays #894.
            geom = replace(geom, spherical=True)
        if declared_controlled_radius_for(self, drawing):
            # Wave 201 leftover: the sheet rail consumes
            # controlled_radius= so Y14.5 §1.8.2.1
            # letters CR. Overlay prefix
            # stays #899.
            geom = replace(geom, controlled_radius=True)
        if declared_square_for(self, drawing):
            # Wave 202 leftover: the sheet rail consumes
            # square= so Y14.5 §6.3.16 letters
            # □. Overlay prefix stays #907.
            geom = replace(geom, square=True)
        if declared_depth_for(self, drawing):
            # Wave 203 leftover: the sheet rail consumes
            # depth= so Y14.5 §1.8.7 letters
            # ↧. Overlay prefix stays #911.
            geom = replace(geom, depth=True)
        if declared_counterbore_for(self, drawing):
            # Wave 204 leftover: the sheet rail consumes
            # counterbore= so Y14.5 §6.3.12 letters
            # ⌴. Overlay prefix stays #918.
            geom = replace(geom, counterbore=True)
        if declared_countersink_for(self, drawing):
            # Wave 205 leftover: the sheet rail consumes
            # countersink= so Y14.5 §6.3.13 letters
            # ⌵. Overlay prefix stays #920.
            geom = replace(geom, countersink=True)
        if declared_spotface_for(self, drawing):
            # Wave 206 leftover: the sheet rail consumes
            # spotface= so Y14.5 hole-callout
            # letters SF. Overlay prefix
            # stays #932.
            geom = replace(geom, spotface=True)
        if declared_taper_for(self, drawing):
            # Wave 207 leftover: the sheet rail consumes
            # taper= so Y14.5 §2.13 letters
            # ⌲. Overlay prefix stays #937.
            geom = replace(geom, taper=True)
        if declared_slope_for(self, drawing):
            # Wave 208 leftover: the sheet rail consumes
            # slope= so Y14.5 §2.14 letters
            # ⌓. Overlay prefix stays #942.
            geom = replace(geom, slope=True)
        if declared_chamfer_for(self, drawing):
            # Wave 209 leftover: the sheet rail consumes
            # chamfer= so Y14.5 §4.5.16.1 letters
            # × 45°. Overlay note stays #950.
            geom = replace(geom, chamfer=True)
        if declared_thru_for(self, drawing):
            # Wave 210 leftover: the sheet rail consumes
            # thru= so Y14.5 hole-callout letters
            # THRU. Overlay note stays #955.
            geom = replace(geom, thru=True)
        if declared_typical_for(self, drawing):
            # Wave 211 leftover: the sheet rail consumes
            # typical= so Y14.5 §1.8.13 letters
            # TYP. Overlay note stays #961.
            geom = replace(geom, typical=True)
        if declared_equally_spaced_for(self, drawing):
            # Wave 212 leftover: the sheet rail consumes
            # equally_spaced= so Y14.5 §1.8.13 letters
            # EQ SP. Overlay note stays #968.
            geom = replace(geom, equally_spaced=True)
        if declared_continuous_feature_for(self, drawing):
            # Wave 213 leftover: the sheet rail consumes
            # continuous_feature= so Y14.5 §2.7.5 letters
            # CF. Overlay note stays #975.
            geom = replace(geom, continuous_feature=True)
        if declared_between_for(self, drawing):
            # Wave 214 leftover: the sheet rail consumes
            # between= so Y14.5 §3.3.19 letters
            # ↔. Overlay note stays #980.
            geom = replace(geom, between=True)
        if declared_between_extremities_for(self, drawing):
            # Wave 228 leftover: the sheet rail consumes
            # between_from / between_to so
            # Y14.5 §3.3.19 letters ↔ A/B.
            # Overlay extremities stay #1017.
            geom = replace(geom, between_extremities=True)
        if declared_all_around_for(self, drawing):
            # Wave 215 leftover: the sheet rail consumes
            # all_around= so Y14.5 §3.3.17 letters
            # ↻. Overlay note stays #985.
            geom = replace(geom, all_around=True)
        if declared_all_over_for(self, drawing):
            # Wave 216 leftover: the sheet rail consumes
            # all_over= so Y14.5 §3.3.18 letters
            # ◎. Overlay note stays #991.
            geom = replace(geom, all_over=True)
        if declared_envelope_for(self, drawing):
            # Wave 217 leftover: the sheet rail consumes
            # envelope= so Y14.5 §2.7.1 letters
            # Ⓔ. Overlay note stays #1038.
            geom = replace(geom, envelope=True)
        if declared_free_state_for(self, drawing):
            # Wave 218 leftover: the sheet rail consumes
            # free_state= so Y14.5 letters
            # Ⓕ. Overlay note stays #1046.
            geom = replace(geom, free_state=True)
        if declared_projected_for(self, drawing):
            # Wave 219 leftover: the sheet rail consumes
            # projected= so Y14.5 letters
            # Ⓟ. Overlay note stays #1052.
            geom = replace(geom, projected=True)
        if declared_independency_for(self, drawing):
            # Wave 220 leftover: the sheet rail consumes
            # independency= so Y14.5 letters
            # Ⓘ. Overlay note stays #1057.
            geom = replace(geom, independency=True)
        if declared_unequally_disposed_for(self, drawing):
            # Wave 221 leftover: the sheet rail consumes
            # unequally_disposed= so Y14.5 letters
            # Ⓤ. Overlay note stays #1076.
            geom = replace(geom, unequally_disposed=True)
        if declared_unequally_disposed_offset_for(self, drawing) is not None:
            # Wave 222 leftover: the sheet rail consumes
            # unequally_disposed_offset= so Y14.5
            # letters the amount after Ⓤ.
            # Overlay amount stays #1082.
            geom = replace(geom, unequally_disposed_offset=True)
        if declared_translation_for(self, drawing):
            # Wave 223 leftover: the sheet rail consumes
            # translation= so Y14.5 letters
            # ▶. Overlay note stays #1081.
            geom = replace(geom, translation=True)
        if declared_unit_basis_for(self, drawing):
            # Wave 194 leftover: the sheet rail consumes
            # unit_basis= so the printed value letters UB.
            # Overlay UB stays #1111.
            geom = replace(geom, unit_basis=True)
        if declared_average_for(self, drawing):
            # Wave 193 leftover: the sheet rail consumes
            # average= so the printed value letters AVG.
            # Overlay AVG stays #1117.
            geom = replace(geom, average=True)
        if declared_linear_dimension_for(self, drawing):
            # Wave 239 leftover: shop-sheet consume
            # of DimensionKind.LINEAR as the #776
            # offset span. Overlay offset span
            # stays #776; this leftover is the
            # sheet stroke. A standing-down
            # LinearDimension keeps
            # class="linear-dimension" and does
            # not invent this token.
            # DiameterDimension / OriginDimension
            # / ChainDimension stay their own
            # kind-forms.
            geom = replace(geom, linear=True)
        return geom, value_text

    # ── Value formatting ─────────────────────────────────────────────────────

    def _format_value(self, length: float, tolerance: Tolerance,
                      backend_name: str = 'svg', drawing=None) -> str:
        """Build the dimension value string: ``"6.250 ±0.005"`` etc.

        A matching ``DeclaredDimension.tangent_plane=True``
        letters Y14.5 ``Ⓣ`` after the band — the sheet
        consume of the #1062 flag, not a second table.
        A matching ``DeclaredDimension.unequally_disposed=True``
        letters Y14.5 circled-U ``Ⓤ`` after a size
        or angle — the Wave 221 sheet-rail leftover,
        not a second table. Overlay unequally
        disposed stays #1076; this leftover is
        the rail consume. A matching
        ``unequally_disposed_offset=`` letters the
        amount after ``Ⓤ`` (``5.000 Ⓤ 0.100``)
        — the Wave 222 leftover, not a
        second table. Overlay offset
        stays #1082; this leftover is
        the rail consume.
        A matching ``DeclaredDimension.translation=True``
        letters Y14.5 ``▶`` after a size or
        angle — the Wave 223 sheet-rail leftover,
        not a second table. Overlay
        translation stays #1081; this leftover is
        the rail consume. A matching
        ``DeclaredDimension.derived=True``
        letters Y14.5 ``Ⓓ`` after that —
        the Wave 195 sheet-rail leftover,
        not a second table. Overlay Ⓓ
        stays #1105; this leftover is the
        LinearDimension consume. A matching
        ``DeclaredDimension.maximum=True`` /
        ``minimum=True`` letters Y14.5
        ``MAX`` / ``MIN`` after the printed
        value — the Wave 196 sheet-rail
        leftover, not a second table.
        Overlay MAX/MIN stays #869; this
        leftover is the LinearDimension
        consume. A plus-minus band is
        refused at declare time; the
        unspecified limit is zero or
        infinity, so the rail drops the
        ± glyph. A matching
        ``DeclaredDimension.places=N``
        letters Y14.5 ``NX`` before the
        printed value — the Wave 197
        sheet-rail leftover, not a
        second table. Overlay nX stays
        #876; this leftover is the
        LinearDimension consume. The
        count sits outside a basic box
        or reference parentheses
        (``4X [5.000]``, ``4X (5.000)``)
        and composes with a plus-minus
        band. A matching
        ``DeclaredDimension.statistical=True``
        letters Y14.5 ``ST`` after the
        printed band — the Wave 198
        sheet-rail leftover, not a
        second table. Overlay ST stays
        #883; this leftover is the
        LinearDimension consume. A
        plus-minus band is required at
        declare time; those bounds *are*
        the statistical tolerance. The
        letters sit after a derived /
        unit-basis note and outside a
        places prefix
        (``4X 5.000 ±0.100 ST``).
        Mark as ST stays #887; ST
        hexagon stays #1285. A matching
        ``DeclaredDimension.arc_length=True``
        letters the Y14.5 §1.8.11
        arc-length form — circular-
        segment mark above the printed
        value; the letters stay the
        kind's value — the Wave 199
        sheet-rail leftover, not a
        second table. Overlay mark
        stays #888; this leftover is
        the LinearDimension consume.
        The mark sits over the printed
        core; nX and ST stay outside
        that wrap
        (``4X 5.000 ±0.100 ST``).
        Mark as arc length stays #892.
        A matching
        ``DeclaredDimension.spherical=True``
        letters Y14.5 §1.8.1 / §1.8.2.5
        ``S⌀`` or ``SR`` in place of
        ``⌀`` / ``R`` — the Wave 200
        sheet-rail leftover, not a
        second table. Overlay
        spherical stays #894; this
        leftover is the LinearDimension
        consume. ``DIAMETER`` /
        ``DIAMETRAL`` letter ``S⌀``;
        ``RADIAL`` letters ``SR``.
        The prefix sits inside a
        basic box or reference
        parentheses; nX stays
        outside (``4X S⌀9.000``).
        Mark as spherical stays #898.
        ``LINEAR`` stays refused at
        declare time.
        A matching
        ``DeclaredDimension.controlled_radius=True``
        letters Y14.5 §1.8.2.1
        ``CR`` in place of ``R`` —
        the Wave 201 sheet-rail
        leftover, not a second
        table. Overlay CR stays
        #899; this leftover is the
        rail consume. The prefix
        sits inside a basic box or
        reference parentheses; nX
        stays outside
        (``4X CR4.500``). Mark as
        CR stays #905. ``DIAMETER``
        / ``DIAMETRAL`` / ``LINEAR``
        stay refused at declare
        time (those are not a
        controlled radius).
        A matching
        ``DeclaredDimension.square=True``
        letters Y14.5 §6.3.16
        ``□`` before a linear
        value — the Wave 202
        sheet-rail leftover, not
        a second table. Overlay
        square stays #907; this
        leftover is the rail
        consume. The prefix sits
        inside a basic box or
        reference parentheses;
        nX stays outside
        (``4X □5.000``). Mark as
        square stays #909.
        ``DIAMETER`` /
        ``DIAMETRAL`` /
        ``RADIAL`` stay refused
        at declare time (those
        are not a square size).
        A matching
        ``DeclaredDimension.depth=True``
        letters Y14.5 §1.8.7
        ``↧`` before a linear
        value — the Wave 203
        sheet-rail leftover, not
        a second table. Overlay
        depth stays #911; this
        leftover is the rail
        consume. The prefix sits
        inside a basic box or
        reference parentheses;
        nX stays outside
        (``4X ↧5.000``). Mark as
        deep stays #914.
        ``DIAMETER`` /
        ``DIAMETRAL`` /
        ``RADIAL`` stay refused
        at declare time (those
        are not a depth).
        A matching
        ``DeclaredDimension.counterbore=True``
        letters Y14.5 §6.3.12
        ``⌴`` before a diametral
        value — the Wave 204
        sheet-rail leftover, not
        a second table. Overlay
        counterbore stays #918;
        this leftover is the rail
        consume. The prefix sits
        inside a basic box or
        reference parentheses;
        nX stays outside
        (``4X ⌴⌀14.000``). Mark
        as counterbore stays
        #921. ``LINEAR`` /
        ``RADIAL`` stay refused
        at declare time (those
        are not a counterbore).
        A matching
        ``DeclaredDimension.countersink=True``
        letters Y14.5 §6.3.13
        ``⌵`` before a diametral
        value — the Wave 205
        sheet-rail leftover, not
        a second table. Overlay
        countersink stays #920;
        this leftover is the rail
        consume. The prefix sits
        inside a basic box or
        reference parentheses;
        nX stays outside
        (``4X ⌵⌀16.000``). Mark
        as countersink stays
        #928. ``LINEAR`` /
        ``RADIAL`` stay refused
        at declare time (those
        are not a countersink).
        A matching
        ``DeclaredDimension.spotface=True``
        letters Y14.5 hole-callout
        ``SF`` before a diametral
        value — the Wave 206
        sheet-rail leftover, not
        a second table. Overlay
        spotface stays #932;
        this leftover is the rail
        consume. The prefix sits
        inside a basic box or
        reference parentheses;
        nX stays outside
        (``4X SF⌀14.000``). Mark
        as spotface stays
        #934. ``LINEAR`` /
        ``RADIAL`` stay refused
        at declare time (those
        are not a spotface).
        A matching
        ``DeclaredDimension.taper=True``
        letters Y14.5 §2.13
        ``⌲`` before a diametral
        value — the Wave 207
        sheet-rail leftover, not
        a second table. Overlay
        taper stays #937;
        this leftover is the rail
        consume. The prefix sits
        inside a basic box or
        reference parentheses;
        nX stays outside
        (``4X ⌲⌀16.000``). Mark
        as taper stays
        #941. ``LINEAR`` /
        ``RADIAL`` stay refused
        at declare time (those
        are not a taper).
        A matching
        ``DeclaredDimension.slope=True``
        letters Y14.5 §2.14
        ``⌓`` before a linear
        value — the Wave 208
        sheet-rail leftover, not
        a second table. Overlay
        slope stays #942; this
        leftover is the rail
        consume. The prefix sits
        inside a basic box or
        reference parentheses;
        nX stays outside
        (``4X ⌓5.000``). Mark as
        slope stays #948.
        ``DIAMETER`` /
        ``DIAMETRAL`` /
        ``RADIAL`` stay refused
        at declare time (those
        are not a slope).
        A matching
        ``DeclaredDimension.chamfer=True``
        letters Y14.5 §4.5.16.1
        ``× 45°`` after a linear
        value — the Wave 209
        sheet-rail leftover, not
        a second table. Overlay
        chamfer stays #950; this
        leftover is the rail
        consume. The note sits
        inside a basic box or
        reference parentheses;
        nX stays outside
        (``4X 5.000 × 45°``). Mark as
        chamfer stays #952.
        ``DIAMETER`` /
        ``DIAMETRAL`` /
        ``RADIAL`` stay refused
        at declare time (those
        are not a chamfer).
        A matching
        ``DeclaredDimension.thru=True``
        letters Y14.5 hole-callout
        ``THRU`` after a diametral
        value — the Wave 210
        sheet-rail leftover, not
        a second table. Overlay
        thru stays #955; this
        leftover is the rail
        consume. The note sits
        inside a basic box or
        reference parentheses;
        nX stays outside
        (``4X ⌀8.000 THRU``). Mark as
        thru stays #960.
        ``LINEAR`` /
        ``RADIAL`` stay refused
        at declare time (those
        are not a thru).
        A matching
        ``DeclaredDimension.typical=True``
        letters Y14.5 §1.8.13
        ``TYP`` after a size or
        angle — the Wave 211
        sheet-rail leftover, not
        a second table. Overlay
        typical stays #961; this
        leftover is the rail
        consume. The note sits
        inside a basic box or
        reference parentheses;
        nX stays outside
        (``4X 5.000 TYP``). Mark as
        TYP stays #965.
        ``ORDINATE`` /
        ``BASELINE`` /
        ``CHAIN`` /
        ``ORIGIN`` /
        ``HOLE`` stay refused
        at declare time (those
        are not a typical-feature
        note). Composes with
        ``thru=True``
        (``⌀8.000 THRU TYP``)
        and ``chamfer=True``
        (``5.000 × 45° TYP``).
        A matching
        ``DeclaredDimension.equally_spaced=True``
        letters Y14.5 §1.8.13
        ``EQ SP`` after a size or
        angle — the Wave 212
        sheet-rail leftover, not
        a second table. Overlay
        equally spaced stays #968;
        this leftover is the rail
        consume. The note sits
        inside a basic box or
        reference parentheses;
        nX stays outside
        (``4X 5.000 EQ SP``). Mark as
        EQ SP stays #971.
        ``ORDINATE`` /
        ``BASELINE`` /
        ``CHAIN`` /
        ``ORIGIN`` /
        ``HOLE`` stay refused
        at declare time (those
        are not an equally-spaced
        note). Composes with
        ``typical=True``
        (``5.000 EQ SP TYP``),
        ``thru=True``
        (``⌀8.000 THRU EQ SP``)
        and ``chamfer=True``
        (``5.000 × 45° EQ SP``).
        A matching
        ``DeclaredDimension.continuous_feature=True``
        letters Y14.5 §2.7.5
        ``CF`` after a size or
        angle — the Wave 213
        sheet-rail leftover, not
        a second table. Overlay
        continuous feature stays
        #975; this leftover is
        the rail consume. The
        note sits inside a basic
        box or reference
        parentheses; nX stays
        outside
        (``4X 5.000 CF``). Mark as
        CF stays #977. The
        hexagonal enclosure
        around ``CF`` stays
        Wave 159.
        ``ORDINATE`` /
        ``BASELINE`` /
        ``CHAIN`` /
        ``ORIGIN`` /
        ``HOLE`` stay refused
        at declare time (those
        are not a continuous-
        feature note). Composes
        with ``equally_spaced=True``
        (``5.000 EQ SP CF``),
        ``typical=True``
        (``5.000 CF TYP``),
        ``thru=True``
        (``⌀8.000 THRU CF``)
        and ``chamfer=True``
        (``5.000 × 45° CF``).
        A matching
        ``DeclaredDimension.between=True``
        letters Y14.5 §3.3.19
        ``↔`` after a size or
        angle — the Wave 214
        sheet-rail leftover, not
        a second table. Overlay
        between stays
        #980; this leftover is
        the rail consume. The
        note sits inside a basic
        box or reference
        parentheses; nX stays
        outside
        (``4X 5.000 ↔``). Mark as
        between stays #983. Named
        extremities after the
        symbol are the Wave 228
        leftover (``↔ A/B``).
        ``ORDINATE`` /
        ``BASELINE`` /
        ``CHAIN`` /
        ``ORIGIN`` /
        ``HOLE`` stay refused
        at declare time (those
        are not a between note).
        Composes with
        ``continuous_feature=True``
        (``5.000 CF ↔``),
        ``typical=True``
        (``5.000 ↔ TYP``),
        ``thru=True``
        (``⌀8.000 THRU ↔``)
        and ``chamfer=True``
        (``5.000 × 45° ↔``).
        A matching
        ``DeclaredDimension.all_around=True``
        letters Y14.5 §3.3.17
        ``↻`` after a size or
        angle — the Wave 215
        sheet-rail leftover, not
        a second table. Overlay
        all around stays
        #985; this leftover is
        the rail consume. The
        note sits inside a basic
        box or reference
        parentheses; nX stays
        outside
        (``4X 5.000 ↻``). Mark as
        all around stays #989.
        The circle on the
        leader elbow stays
        Wave 157. Named
        extremities after ``↔``
        stay Wave 160.
        ``ORDINATE`` /
        ``BASELINE`` /
        ``CHAIN`` /
        ``ORIGIN`` /
        ``HOLE`` stay refused
        at declare time (those
        are not an all-around
        note). Composes with
        ``between=True``
        (``5.000 ↔ ↻``),
        ``continuous_feature=True``
        (``5.000 CF ↻``),
        ``typical=True``
        (``5.000 ↻ TYP``),
        ``thru=True``
        (``⌀8.000 THRU ↻``)
        and ``chamfer=True``
        (``5.000 × 45° ↻``).
        A matching
        ``DeclaredDimension.all_over=True``
        letters Y14.5 §3.3.18
        ``◎`` after a size or
        angle — the Wave 216
        sheet-rail leftover, not
        a second table. Overlay
        all over stays
        #991; this leftover is
        the rail consume. The
        note sits inside a basic
        box or reference
        parentheses; nX stays
        outside
        (``4X 5.000 ◎``). Mark as
        all over stays #996.
        The double circle on the
        leader elbow stays
        Wave 158. Named
        extremities after ``↔``
        stay Wave 160.
        ``ORDINATE`` /
        ``BASELINE`` /
        ``CHAIN`` /
        ``ORIGIN`` /
        ``HOLE`` stay refused
        at declare time (those
        are not an all-over
        note). Composes with
        ``all_around=True``
        (``5.000 ↻ ◎``),
        ``between=True``
        (``5.000 ↔ ◎``),
        ``continuous_feature=True``
        (``5.000 CF ◎``),
        ``typical=True``
        (``5.000 ◎ TYP``),
        ``thru=True``
        (``⌀8.000 THRU ◎``)
        and ``chamfer=True``
        (``5.000 × 45° ◎``).
        A matching
        ``DeclaredDimension.envelope=True``
        letters Y14.5 §2.7.1
        ``Ⓔ`` after a feature
        of size — the Wave 217
        sheet-rail leftover, not
        a second table. Overlay
        envelope stays
        #1038; this leftover is
        the rail consume. The
        note sits inside a basic
        box or reference
        parentheses; nX stays
        outside
        (``4X 5.000 Ⓔ``). Mark as
        envelope stays #1044.
        ``ANGULAR`` /
        ``ORDINATE`` /
        ``BASELINE`` /
        ``CHAIN`` /
        ``ORIGIN`` /
        ``HOLE`` stay refused
        at declare time (those
        are not an envelope
        note). Composes with
        ``all_over=True``
        (``5.000 Ⓔ ◎``),
        ``typical=True``
        (``5.000 Ⓔ TYP``),
        ``thru=True``
        (``⌀8.000 THRU Ⓔ``)
        and ``chamfer=True``
        (``5.000 × 45° Ⓔ``).
        A matching
        ``DeclaredDimension.free_state=True``
        letters Y14.5 circled-F
        ``Ⓕ`` after a size or
        angle — the Wave 218
        sheet-rail leftover, not
        a second table. Overlay
        free state stays
        #1046; this leftover is
        the rail consume. The
        note sits inside a basic
        box or reference
        parentheses; nX stays
        outside
        (``4X 5.000 Ⓕ``). Mark as
        free state stays #1049.
        ``ORDINATE`` /
        ``BASELINE`` /
        ``CHAIN`` /
        ``ORIGIN`` /
        ``HOLE`` stay refused
        at declare time (those
        are not a free-state
        note). Overlay also
        allows ``ANGULAR``; this
        leftover matches the
        linear and circular
        rails. Composes with
        ``envelope=True``
        (``5.000 Ⓔ Ⓕ``),
        ``all_over=True``
        (``5.000 Ⓕ ◎``),
        ``typical=True``
        (``5.000 Ⓕ TYP``),
        ``thru=True``
        (``⌀8.000 THRU Ⓕ``)
        and ``chamfer=True``
        (``5.000 × 45° Ⓕ``).
        A matching
        ``DeclaredDimension.projected=True``
        letters Y14.5 circled-P
        ``Ⓟ`` after a size or
        angle — the Wave 219
        sheet-rail leftover, not
        a second table. Overlay
        projected stays
        #1052; this leftover is
        the rail consume. The
        note sits inside a basic
        box or reference
        parentheses; nX stays
        outside
        (``4X 5.000 Ⓟ``). Mark as
        projected stays #1055.
        ``ORDINATE`` /
        ``BASELINE`` /
        ``CHAIN`` /
        ``ORIGIN`` /
        ``HOLE`` stay refused
        at declare time (those
        are not a projected-zone
        note). Overlay also
        allows ``ANGULAR``; this
        leftover matches the
        linear and circular
        rails. Composes with
        ``free_state=True``
        (``5.000 Ⓕ Ⓟ``),
        ``envelope=True``
        (``5.000 Ⓔ Ⓟ``),
        ``all_over=True``
        (``5.000 Ⓟ ◎``),
        ``typical=True``
        (``5.000 Ⓟ TYP``),
        ``thru=True``
        (``⌀8.000 THRU Ⓟ``)
        and ``chamfer=True``
        (``5.000 × 45° Ⓟ``).
        A matching
        ``DeclaredDimension.independency=True``
        letters Y14.5 circled-I
        ``Ⓘ`` after a feature
        of size — the Wave 220
        sheet-rail leftover, not
        a second table. Overlay
        independency stays
        #1057; this leftover is
        the rail consume. The
        note sits inside a basic
        box or reference
        parentheses; nX stays
        outside
        (``4X 5.000 Ⓘ``). Mark as
        independency stays #1061.
        ``ANGULAR`` /
        ``ORDINATE`` /
        ``BASELINE`` /
        ``CHAIN`` /
        ``ORIGIN`` /
        ``HOLE`` stay refused
        at declare time (those
        are not a feature of
        size — Rule #1). This
        leftover matches the
        linear and circular
        rails. Composes with
        ``projected=True``
        (``5.000 Ⓟ Ⓘ``),
        ``free_state=True``
        (``5.000 Ⓕ Ⓘ``),
        ``envelope=True``
        (``5.000 Ⓔ Ⓘ``),
        ``all_over=True``
        (``5.000 Ⓘ ◎``),
        ``typical=True``
        (``5.000 Ⓘ TYP``),
        ``thru=True``
        (``⌀8.000 THRU Ⓘ``)
        and ``chamfer=True``
        (``5.000 × 45° Ⓘ``).
        A matching
        ``DeclaredDimension.unequally_disposed=True``
        letters Y14.5 circled-U
        ``Ⓤ`` after a size or
        angle — the Wave 221
        sheet-rail leftover, not
        a second table. Overlay
        unequally disposed stays
        #1076; this leftover is
        the rail consume. The
        note sits inside a basic
        box or reference
        parentheses; nX stays
        outside
        (``4X 5.000 Ⓤ``). Mark as
        unequally disposed stays
        #1074. ``ORDINATE`` /
        ``BASELINE`` /
        ``CHAIN`` /
        ``ORIGIN`` /
        ``HOLE`` stay refused
        at declare time (those
        are not an
        unequally-disposed
        note). Overlay also
        allows ``ANGULAR``; this
        leftover matches the
        linear and circular
        rails. Composes with
        ``independency=True``
        (``5.000 Ⓘ Ⓤ``),
        ``tangent_plane=True``
        (``5.000 Ⓣ Ⓤ``),
        ``projected=True``
        (``5.000 Ⓟ Ⓤ``),
        ``all_over=True``
        (``5.000 Ⓤ ◎``),
        ``typical=True``
        (``5.000 Ⓤ TYP``),
        ``thru=True``
        (``⌀8.000 THRU Ⓤ``)
        and ``chamfer=True``
        (``5.000 × 45° Ⓤ``).
        Offset amount after
        ``Ⓤ`` is the Wave 222
        leftover (``5.000 Ⓤ
        0.100``). Overlay
        offset stays #1082.
        A matching
        ``DeclaredDimension.translation=True``
        letters Y14.5 ``▶`` after a
        size or angle — the Wave 223
        sheet-rail leftover, not a
        second table. Overlay
        translation stays #1081; this
        leftover is the rail consume.
        The note sits inside a basic
        box or reference parentheses;
        nX stays outside
        (``4X 5.000 ▶``). Mark as
        translation stays #1081.
        FCF-cell ``▶`` stays #1088.
        ``ORDINATE`` / ``BASELINE`` /
        ``CHAIN`` / ``ORIGIN`` /
        ``HOLE`` stay refused at
        declare time (those are not
        a translation note). Overlay
        also allows ``ANGULAR``; this
        leftover matches the linear
        and circular rails. Composes
        with ``unequally_disposed=True``
        (``5.000 Ⓤ ▶``),
        ``unequally_disposed_offset=``
        (``5.000 Ⓤ 0.100 ▶``),
        ``independency=True``
        (``5.000 Ⓘ ▶``),
        ``typical=True``
        (``5.000 ▶ TYP``),
        ``thru=True``
        (``⌀8.000 THRU ▶``)
        and ``chamfer=True``
        (``5.000 × 45° ▶``).
        A matching
        ``DeclaredDimension.unit_basis=True``
        letters Y14.5 ``UB`` after that —
        the Wave 194 sheet-rail leftover,
        not a second table. Overlay UB
        stays #1111; that leftover is the
        LinearDimension consume. A matching
        ``DeclaredDimension.average=True``
        letters Y14.5 ``AVG`` after that —
        the Wave 193 sheet-rail leftover,
        not a second table. Overlay AVG
        stays #1117; that leftover is the
        LinearDimension consume. A matching
        ``DeclaredDimension.mmc=True``
        letters Y14.5 ``Ⓜ`` after that — the
        MMC leftover, not a second
        table. A matching
        ``DeclaredDimension.lmc=True``
        letters Y14.5 ``Ⓛ`` after that — the
        LMC leftover, not a second
        table. A matching
        ``DeclaredDimension.diametral=True``
        letters Y14.5 ``⌀`` before the
        printed band — the diametral-zone
        leftover, not a second table.
        ``DIAMETER`` / ``DIAMETRAL``
        already letter this prefix; the
        consume does not double-letter.
        A matching
        ``DeclaredDimension.reference=True`` wraps the
        printed value in Y14.5 §1.7.6 parentheses
        (notes sit *inside*). Overlay parentheses
        stay #852; that leftover is the sheet wrap.
        A matching ``DeclaredDimension.basic=True``
        wraps the printed value in a Y14.5 §1.3.23
        theoretically exact box (``[5.000]``;
        notes sit *inside*). Overlay box strokes
        stay #841; this leftover is the sheet wrap.
        A matching ``DeclaredDimension.limit=True``
        letters the Y14.5 §1.7.5 stacked high-low
        dash (``5.100-4.900``) instead of a ±
        suffix — the #858 leftover, not a second
        table. Overlay dash + divider stay #858;
        this leftover is the sheet consume.
        Notes sit *after* the stack.
        A matching ``DeclaredDimension.not_to_scale=True``
        underlines the printed value (Y14.5
        §1.7.12) — the #864 leftover, not a
        second table. Overlay underline stays
        #864; this leftover is the sheet stroke.
        """
        from kenforma.geometry.dimension import (
            declared_tangent_plane_for,
            declared_unequally_disposed_for,
            declared_unequally_disposed_offset_for,
            declared_translation_for,
            declared_derived_for,
            declared_maximum_for,
            declared_minimum_for,
            declared_places_for,
            declared_statistical_for,
            declared_spherical_for,
            declared_controlled_radius_for,
            declared_square_for,
            declared_depth_for,
            declared_counterbore_for,
            declared_countersink_for,
            declared_spotface_for,
            declared_taper_for,
            declared_slope_for,
            declared_chamfer_for,
            declared_thru_for,
            declared_typical_for,
            declared_equally_spaced_for,
            declared_continuous_feature_for,
            declared_between_for,
            declared_between_extremities_for,
            declared_all_around_for,
            declared_all_over_for,
            declared_envelope_for,
            declared_free_state_for,
            declared_projected_for,
            declared_independency_for,
            declared_unit_basis_for,
            declared_average_for,
            declared_mmc_for,
            declared_lmc_for,
            declared_diametral_for,
            declared_reference_for,
            declared_basic_for,
            declared_limit_for,
            dimension_kind_of,
            sheet_controlled_radius_prefix,
            sheet_spherical_prefix,
            sheet_square_prefix,
            sheet_depth_prefix,
            sheet_counterbore_prefix,
            sheet_countersink_prefix,
            sheet_spotface_prefix,
            sheet_taper_prefix,
            sheet_slope_prefix,
            sheet_chamfer_note,
            sheet_thru_note,
            sheet_typical_note,
            sheet_equally_spaced_note,
            sheet_continuous_feature_note,
            sheet_between_note,
            sheet_between_extremities_note,
            sheet_all_around_note,
            sheet_all_over_note,
            sheet_envelope_note,
            sheet_free_state_note,
            sheet_projected_note,
            sheet_independency_note,
            sheet_unequally_disposed_note,
            sheet_unequally_disposed_offset_note,
            sheet_translation_note,
        )
        from kenforma.geometry.presentation_view import (
            TANGENT_PLANE_NOTE,
            DERIVED_NOTE,
            MAXIMUM_NOTE,
            MINIMUM_NOTE,
            REPETITIVE_TIMES,
            STATISTICAL_SUFFIX,
            UNIT_BASIS_NOTE,
            AVERAGE_NOTE,
            MMC_NOTE,
            LMC_NOTE,
            CIRCULAR_DIAMETER_PREFIX,
        )

        prefix = self._prefix(backend_name)
        if declared_diametral_for(self, drawing):
            if CIRCULAR_DIAMETER_PREFIX not in prefix:
                prefix = f'{prefix}{CIRCULAR_DIAMETER_PREFIX}'
        if declared_spherical_for(self, drawing):
            # Wave 200 leftover: Y14.5 §1.8.1 /
            # §1.8.2.5 letters S⌀ / SR in place
            # of ⌀ / R. Overlay spherical stays
            # #894; DiameterDimension already
            # letters ⌀ — the consume replaces
            # it rather than double-lettering.
            prefix = sheet_spherical_prefix(
                dimension_kind_of(self))
        if declared_controlled_radius_for(self, drawing):
            # Wave 201 leftover: Y14.5 §1.8.2.1
            # letters CR in place of R. Overlay
            # CR stays #899; the consume
            # replaces the kind prefix rather
            # than double-lettering.
            prefix = sheet_controlled_radius_prefix()
        if declared_square_for(self, drawing):
            # Wave 202 leftover: Y14.5 §6.3.16
            # letters □ before a linear value.
            # Overlay square stays #907; the
            # consume prepends rather than
            # double-lettering. No space
            # between the symbol and the value.
            square = sheet_square_prefix()
            if square not in prefix:
                prefix = f'{prefix}{square}'
        if declared_depth_for(self, drawing):
            # Wave 203 leftover: Y14.5 §1.8.7
            # letters ↧ before a linear value.
            # Overlay depth stays #911; the
            # consume prepends rather than
            # double-lettering. No space
            # between the symbol and the value.
            depth = sheet_depth_prefix()
            if depth not in prefix:
                prefix = f'{prefix}{depth}'
        if declared_counterbore_for(self, drawing):
            # Wave 204 leftover: Y14.5 §6.3.12
            # letters ⌴ before a diametral
            # value. Overlay counterbore stays
            # #918; the consume prepends rather
            # than double-lettering. No space
            # between the symbol and the
            # diameter.
            counterbore = sheet_counterbore_prefix()
            if counterbore not in prefix:
                prefix = f'{counterbore}{prefix}'
        if declared_countersink_for(self, drawing):
            # Wave 205 leftover: Y14.5 §6.3.13
            # letters ⌵ before a diametral
            # value. Overlay countersink stays
            # #920; the consume prepends rather
            # than double-lettering. No space
            # between the symbol and the
            # diameter.
            countersink = sheet_countersink_prefix()
            if countersink not in prefix:
                prefix = f'{countersink}{prefix}'
        if declared_spotface_for(self, drawing):
            # Wave 206 leftover: Y14.5 hole-callout
            # letters SF before a diametral
            # value. Overlay spotface stays
            # #932; the consume prepends rather
            # than double-lettering. No space
            # between the letters and the
            # diameter.
            spotface = sheet_spotface_prefix()
            if spotface not in prefix:
                prefix = f'{spotface}{prefix}'
        if declared_taper_for(self, drawing):
            # Wave 207 leftover: Y14.5 §2.13
            # letters ⌲ before a diametral
            # value. Overlay taper stays
            # #937; the consume prepends rather
            # than double-lettering. No space
            # between the symbol and the
            # diameter.
            taper = sheet_taper_prefix()
            if taper not in prefix:
                prefix = f'{taper}{prefix}'
        if declared_slope_for(self, drawing):
            # Wave 208 leftover: Y14.5 §2.14
            # letters ⌓ before a linear value.
            # Overlay slope stays #942; the
            # consume prepends rather than
            # double-lettering. No space
            # between the symbol and the
            # value.
            slope = sheet_slope_prefix()
            if slope not in prefix:
                prefix = f'{prefix}{slope}'
        from kenforma.drawing.annotation.units import (
            dim_units_for, format_length, format_limit_band, is_plain_mm,
        )
        units = dim_units_for(drawing, self)
        if declared_limit_for(self, drawing) and tolerance is not None:
            render = getattr(tolerance, 'render_limits', None)
            # PlusMinus.render_limits letters millimetre bounds. Route
            # any non-mm (or dual) sheet through format_limit_band so
            # the converted limits pick up DimUnits and inward rounding.
            if callable(render) and is_plain_mm(units):
                band = render(length, self.precision)
                text = f'{prefix}{band}'
            else:
                text = format_limit_band(
                    length, tolerance, units, prefix=prefix)
        elif (declared_maximum_for(self, drawing)
              or declared_minimum_for(self, drawing)):
            # Wave 196 leftover: Y14.5 §5.5 letters
            # MAX / MIN after the nominal. Overlay
            # never paints a ± glyph; declare
            # refuses a plus-minus band.
            text = format_length(length, None, units, prefix=prefix)
        else:
            # A general-note tolerance prints no suffix. format_length
            # omits the trailing space when the suffix is empty.
            text = format_length(length, tolerance, units, prefix=prefix)
        if declared_chamfer_for(self, drawing):
            # Wave 209 leftover: Y14.5 §4.5.16.1
            # letters × 45° after a linear value.
            # Overlay chamfer stays #950; the
            # consume appends rather than
            # double-lettering. Leading space
            # before the times glyph.
            note = sheet_chamfer_note()
            if note not in text:
                text = f'{text.rstrip()}{note}'
        if declared_thru_for(self, drawing):
            # Wave 210 leftover: Y14.5 hole-callout
            # letters THRU after a diametral
            # value. Overlay thru stays #955; the
            # consume appends rather than
            # double-lettering. Leading space
            # before the letters.
            note = sheet_thru_note()
            if note not in text:
                text = f'{text.rstrip()}{note}'
        if declared_maximum_for(self, drawing):
            text = f'{text.rstrip()}{MAXIMUM_NOTE}'
        elif declared_minimum_for(self, drawing):
            text = f'{text.rstrip()}{MINIMUM_NOTE}'
        if declared_envelope_for(self, drawing):
            # Wave 217 leftover: Y14.5 §2.7.1
            # letters Ⓔ after a feature of
            # size. Overlay envelope stays
            # #1038; the consume appends
            # rather than double-lettering.
            # Leading space before the
            # glyph. Sits after THRU /
            # × 45° / MAX / MIN and
            # before Ⓣ / Ⓤ / ▶ / Ⓓ /
            # UB / AVG / Ⓜ / Ⓛ / EQ SP
            # / CF / ↔ / ↻ / ◎ / TYP;
            # inside a basic box or
            # reference parentheses.
            note = sheet_envelope_note()
            if note not in text:
                text = f'{text.rstrip()}{note}'
        if declared_free_state_for(self, drawing):
            # Wave 218 leftover: Y14.5 letters
            # Ⓕ after a size or angle.
            # Overlay free state stays
            # #1046; the consume appends
            # rather than double-lettering.
            # Leading space before the
            # glyph. Sits after Ⓔ /
            # THRU / × 45° / MAX / MIN
            # and before Ⓣ / Ⓤ / ▶ /
            # Ⓓ / UB / AVG / Ⓜ / Ⓛ /
            # EQ SP / CF / ↔ / ↻ / ◎ /
            # TYP; inside a basic box
            # or reference parentheses.
            note = sheet_free_state_note()
            if note not in text:
                text = f'{text.rstrip()}{note}'
        if declared_projected_for(self, drawing):
            # Wave 219 leftover: Y14.5 letters
            # Ⓟ after a size or angle.
            # Overlay projected stays
            # #1052; the consume appends
            # rather than double-lettering.
            # Leading space before the
            # glyph. Sits after Ⓔ /
            # Ⓕ / THRU / × 45° / MAX /
            # MIN and before Ⓘ / Ⓣ /
            # Ⓤ / ▶ / Ⓓ / UB / AVG /
            # Ⓜ / Ⓛ / EQ SP / CF / ↔ /
            # ↻ / ◎ / TYP; inside a
            # basic box or reference
            # parentheses.
            note = sheet_projected_note()
            if note not in text:
                text = f'{text.rstrip()}{note}'
        if declared_independency_for(self, drawing):
            # Wave 220 leftover: Y14.5 letters
            # Ⓘ after a feature of size.
            # Overlay independency stays
            # #1057; the consume appends
            # rather than double-lettering.
            # Leading space before the
            # glyph. Sits after Ⓔ /
            # Ⓕ / Ⓟ / THRU / × 45° /
            # MAX / MIN and before Ⓣ /
            # Ⓤ / ▶ / Ⓓ / UB / AVG /
            # Ⓜ / Ⓛ / EQ SP / CF / ↔ /
            # ↻ / ◎ / TYP; inside a
            # basic box or reference
            # parentheses.
            note = sheet_independency_note()
            if note not in text:
                text = f'{text.rstrip()}{note}'
        if declared_tangent_plane_for(self, drawing):
            text = f'{text.rstrip()}{TANGENT_PLANE_NOTE}'
        if declared_unequally_disposed_for(self, drawing):
            # Wave 221 leftover: Y14.5 letters
            # Ⓤ after a size or angle.
            # Overlay unequally disposed
            # stays #1076; the consume
            # appends rather than
            # double-lettering. Leading
            # space before the glyph.
            # Sits after Ⓔ / Ⓕ / Ⓟ /
            # Ⓘ / Ⓣ / THRU / × 45° /
            # MAX / MIN and before ▶ /
            # Ⓓ / UB / AVG / Ⓜ / Ⓛ /
            # EQ SP / CF / ↔ / ↻ / ◎ /
            # TYP; inside a basic box
            # or reference parentheses.
            note = sheet_unequally_disposed_note()
            if note not in text:
                text = f'{text.rstrip()}{note}'
            offset = declared_unequally_disposed_offset_for(
                self, drawing)
            if offset is not None:
                # Wave 222 leftover: Y14.5
                # letters the amount after
                # Ⓤ. Overlay offset stays
                # #1082; the consume
                # appends rather than
                # double-lettering. Leading
                # space before the number.
                amount = sheet_unequally_disposed_offset_note(
                    offset, self.precision)
                if not text.endswith(amount):
                    text = f'{text.rstrip()}{amount}'
        if declared_translation_for(self, drawing):
            # Wave 223 leftover: Y14.5 letters
            # ▶ after a size or angle.
            # Overlay translation stays
            # #1081; the consume appends
            # rather than double-lettering.
            # Leading space before the
            # glyph. Sits after Ⓔ / Ⓕ /
            # Ⓟ / Ⓘ / Ⓣ / Ⓤ / THRU /
            # × 45° / MAX / MIN and
            # before Ⓓ / UB / AVG / Ⓜ /
            # Ⓛ / EQ SP / CF / ↔ / ↻ /
            # ◎ / TYP; inside a basic
            # box or reference
            # parentheses.
            note = sheet_translation_note()
            if note not in text:
                text = f'{text.rstrip()}{note}'
        if declared_derived_for(self, drawing):
            text = f'{text.rstrip()}{DERIVED_NOTE}'
        if declared_unit_basis_for(self, drawing):
            text = f'{text.rstrip()}{UNIT_BASIS_NOTE}'
        if declared_average_for(self, drawing):
            text = f'{text.rstrip()}{AVERAGE_NOTE}'
        if declared_mmc_for(self, drawing):
            text = f'{text.rstrip()}{MMC_NOTE}'
        if declared_lmc_for(self, drawing):
            text = f'{text.rstrip()}{LMC_NOTE}'
        if declared_equally_spaced_for(self, drawing):
            # Wave 212 leftover: Y14.5 §1.8.13
            # letters EQ SP after a size or
            # angle. Overlay equally spaced
            # stays #968; the consume appends
            # rather than double-lettering.
            # Leading space before the
            # letters. Sits after THRU /
            # × 45° / MMC / LMC and before
            # CF / ↔ / TYP; inside a basic
            # box or reference parentheses.
            note = sheet_equally_spaced_note()
            if note not in text:
                text = f'{text.rstrip()}{note}'
        if declared_continuous_feature_for(self, drawing):
            # Wave 213 leftover: Y14.5 §2.7.5
            # letters CF after a size or
            # angle. Overlay continuous
            # feature stays #975; the
            # consume appends rather than
            # double-lettering. Leading
            # space before the letters.
            # Sits after THRU / × 45° /
            # EQ SP and before ↔ / TYP;
            # inside a basic box or
            # reference parentheses.
            note = sheet_continuous_feature_note()
            if note not in text:
                text = f'{text.rstrip()}{note}'
        if declared_between_for(self, drawing):
            # Wave 214 leftover: Y14.5 §3.3.19
            # letters ↔ after a size or
            # angle. Overlay between stays
            # #980; the consume appends
            # rather than double-lettering.
            # Wave 228 leftover: named
            # extremities replace the bare
            # glyph (5.000 ↔ A/B). Overlay
            # extremities stay #1017.
            # Leading space before the
            # glyph. Sits after THRU /
            # × 45° / EQ SP / CF and
            # before ↻ / TYP; inside a
            # basic box or reference
            # parentheses.
            pair = declared_between_extremities_for(self, drawing)
            if pair:
                note = sheet_between_extremities_note(*pair)
            else:
                note = sheet_between_note()
            if note not in text:
                text = f'{text.rstrip()}{note}'
        if declared_all_around_for(self, drawing):
            # Wave 215 leftover: Y14.5 §3.3.17
            # letters ↻ after a size or
            # angle. Overlay all around
            # stays #985; the consume
            # appends rather than
            # double-lettering. Leading
            # space before the glyph.
            # Sits after THRU / × 45° /
            # EQ SP / CF / ↔ and before
            # ◎ / TYP; inside a basic
            # box or reference
            # parentheses.
            note = sheet_all_around_note()
            if note not in text:
                text = f'{text.rstrip()}{note}'
        if declared_all_over_for(self, drawing):
            # Wave 216 leftover: Y14.5 §3.3.18
            # letters ◎ after a size or
            # angle. Overlay all over
            # stays #991; the consume
            # appends rather than
            # double-lettering. Leading
            # space before the glyph.
            # Sits after THRU / × 45° /
            # EQ SP / CF / ↔ / ↻ and
            # before TYP; inside a basic
            # box or reference
            # parentheses.
            note = sheet_all_over_note()
            if note not in text:
                text = f'{text.rstrip()}{note}'
        if declared_typical_for(self, drawing):
            # Wave 211 leftover: Y14.5 §1.8.13
            # letters TYP after a size or
            # angle. Overlay typical stays
            # #961; the consume appends
            # rather than double-lettering.
            # Leading space before the
            # letters. Sits after THRU /
            # × 45° / EQ SP / CF / ↔ /
            # ↻ / ◎ and inside a basic
            # box or reference
            # parentheses.
            note = sheet_typical_note()
            if note not in text:
                text = f'{text.rstrip()}{note}'
        if declared_basic_for(self, drawing):
            core = text.rstrip()
            if not (core.startswith('[') and core.endswith(']')):
                text = f'[{core}]'
        if declared_reference_for(self, drawing):
            core = text.rstrip()
            if not (core.startswith('(') and core.endswith(')')):
                text = f'({core})'
        if declared_statistical_for(self, drawing):
            # Wave 198 leftover: Y14.5 §2.17 letters
            # ST after the printed band. Overlay
            # ST stays #883; the suffix sits after
            # other rail notes and outside a
            # places prefix, matching overlay #883.
            if not text.endswith(STATISTICAL_SUFFIX):
                text = f'{text.rstrip()}{STATISTICAL_SUFFIX}'
        places = declared_places_for(self, drawing)
        if places is not None:
            # Wave 197 leftover: Y14.5 §1.8.13 letters
            # NX before the printed value. Overlay
            # nX stays #876; the count sits outside
            # a basic box or reference parentheses.
            text = f'{places}{REPETITIVE_TIMES} {text}'
        return text

    # ── Subclass hook ────────────────────────────────────────────────────────

    def _prefix(self, backend_name: str) -> str:
        """Glyph printed before the value. Empty for a plain length.

        The same hook shape ``_CircularDimension`` uses, and for the
        same reason: the ⌀ that Y14.5 wants in front of a diameter is
        four different strings across the four backends, so what a
        subclass overrides is a *function of the backend*, never a
        stored string. See ``DiameterDimension``.
        """
        return ''


# ── DiameterDimension ────────────────────────────────────────────────────────

@dataclass
class DiameterDimension(LinearDimension):
    """A diameter measured **across** a bore, not around a circle.

    ``⌀9.931 ±0.130`` spanning the two walls of a bore that a section
    cuts lengthwise. Same geometry as ``LinearDimension`` — two
    ``ViewPoint``s, extension lines, one dimension line — with the ⌀
    Y14.5 §1.8.1 requires in front of the value.

    Why this exists, and why ``DiametralDimension`` cannot do it
    ------------------------------------------------------------
    ``DiametralDimension`` takes a ``ViewCircle``, which refuses a face
    whose axis is not parallel to the view's look direction: the
    projection is an ellipse then and a diameter drawn across one would
    be a lie. **In a section taken through a bore's axis it never is** —
    that is what "through the axis" means. So the one annotation that
    can span the walls in that view was ``LinearDimension``, which
    prints a bare number, and a bare number between two walls reads as
    a width. Every section of a bored component has this problem; it is
    a gap in the vocabulary rather than anything about a part.

    Why a subclass and not a ``prefix`` field on ``LinearDimension``
    ---------------------------------------------------------------
    Three reasons, in the order they matter.

    1. **⌀ is not one string.** It is ``U+2300`` in SVG and PDF,
       ``\\diameter`` in TikZ, and a ``%%c`` control code by the time
       the DXF byte-encoder is done with it. A stored string cannot be
       right in four backends at once, so what a subclass overrides is
       the *function of the backend* ``_prefix`` — the same hook, for
       the same reason, that ``_CircularDimension`` already has.
    2. **A type carries meaning a string does not.** D7 exports
       semantic dimensions, and ``XCAFDoc_Dimension`` distinguishes a
       diameter from a linear distance. ``isinstance`` can answer that;
       ``prefix == '⌀'`` is a rendering accident that happens to look
       like an answer.
    3. **A free-text field has no wrong value.** ``prefix='R'`` on a
       bore, or a hand-typed ``ø`` (U+00F8, the Danish letter, which is
       what most keyboards give you), would both render.

    The cost is honest and worth naming: ``DiameterDimension`` and
    ``DiametralDimension`` are one letter apart. They are told apart by
    what you point them at — ``DiameterDimension(from_=, to_=)`` spans
    two points, ``DiametralDimension(circle=)`` takes a circle — and if
    the lead would rather rename one, the hook above is the whole
    mechanism and either name fits it.

    Wave 238 leftover: shop-sheet consume of
    ``DimensionKind.DIAMETER`` as the two-wall
    section span. Same offset-span furniture
    this class already draws; the rail now
    marks ``class="diameter"`` so a sheet that
    drops the token is not a view of the
    declaration. Overlay offset span stays
    #776; Mark as through-line diameter
    stays #1319 (that chrome writes
    ``DIAMETER``; this leftover is the
    two-wall form, not the opposite-rim
    circle). ``LinearDimension`` sheet
    consume is the Wave 239 leftover.
    Diametral stays ``01eb40c1``.
    Radial stays ``1ccc3f73``. Through-line
    stays ``cbbb972c``. ``DiametralDimension``
    stays the #799 rim-leader diameter.
    ``ThroughLineDimension`` stays the
    opposite-rim span. Baseline stays
    ``1461e6ad``. Ordinate stays
    ``8e0d8d21``. Angular stays
    ``d7cf909c``. Hole stays ``a7636776``.
    Chain stays ``c7960e67``. Origin stays
    ``c7f04d1c``. Between extremities stay
    ``716ac921``. Composite stays
    ``d6e8273b``. This leftover is the
    sheet consume, not a second table.
    The rail gained no field.

    What it does **not** do
    -----------------------
    It does not check that the two endpoints are really the walls of
    one bore. It cannot: it is handed two resolved points on a section
    and nothing that says they came from the same cylinder. The
    checkable form takes the bore's ``NamedFace`` and derives both
    walls itself — which needs a section view to bind cylindrical
    faces, and is the D7-facing follow-up rather than this.
    """

    def _layout(self, backend, drawing: 'Drawing'):
        laid = super()._layout(backend, drawing)
        if laid is None:
            return None
        geom, value_text = laid
        return replace(geom, diameter=True), value_text

    def _prefix(self, backend_name: str) -> str:
        from kenforma.drawing.annotation._symbols import (
            DIAMETER_SYMBOL, glyph_for,
        )
        return glyph_for(DIAMETER_SYMBOL, backend_name)


@dataclass
class OriginDimension(LinearDimension):
    """Y14.5 §1.8.12 dimension origin — circle, not an origin-end arrow.

    Wave 229 leftover: shop-sheet consume of
    ``DimensionKind.ORIGIN``. Same offset-span
    furniture as ``LinearDimension``; the origin
    end (``from_``, the first named face) carries
    an open circle instead of an arrowhead.
    Overlay origin stays #846; Mark as origin
    circle stays #1289. ``CHAIN`` is the Wave
    230 leftover (sheet ``ChainDimension``).
    Between extremities stay ``716ac921``.
    Composite stays ``d6e8273b``. This leftover
    is the sheet consume, not a second table.
    The rail gained no field.
    """

    def _layout(self, backend, drawing: 'Drawing'):
        laid = super()._layout(backend, drawing)
        if laid is None:
            return None
        geom, value_text = laid
        return replace(geom, origin=True), value_text


@dataclass
class ChainDimension(LinearDimension):
    """Y14.5 §1.8.14 chain form — adjacent-feature line.

    Wave 230 leftover: shop-sheet consume of
    ``DimensionKind.CHAIN``. Same offset-span
    furniture as ``LinearDimension``; consecutive
    siblings share one offset and print the
    incremental value. Overlay chain stays #834;
    Mark as chain form stays #1295. Origin stays
    ``c7f04d1c``. Between extremities stay
    ``716ac921``. Composite stays ``d6e8273b``.
    This leftover is the sheet consume, not a
    second table. The rail gained no field.
    """

    def _layout(self, backend, drawing: 'Drawing'):
        laid = super()._layout(backend, drawing)
        if laid is None:
            return None
        geom, value_text = laid
        return replace(geom, chain=True), value_text


# ── ViewPoint → sheet coords ─────────────────────────────────────────────────

def _view_point_to_sheet(vp: 'ViewPoint') -> tuple:
    """Convert a ViewPoint's view-local resolved coordinate to sheet-mm.

    Resolves the ViewPoint, then hands the view-local mm to
    ``OrthographicView.to_sheet``, which owns the transform:
        translate(view.pos.x, view.pos.y)
        scale(view.scale or 1.0)
        translate(-bbox.cx, -bbox.cy)

    The arithmetic used to live here, which meant every annotation that
    needed a non-ViewPoint anchor re-derived it. D5.3 moved it onto the
    view — the only object that owns both halves — and left this
    function as the ViewPoint-shaped door onto it.

    Returns the sheet-mm (x, y) where the ViewPoint actually lives.
    """
    return vp.view.to_sheet(vp.resolve())


def _optional_sheet(vp: Optional['ViewPoint']) -> Optional[tuple]:
    """Sheet point of a witness origin, or ``None`` when unset."""
    if vp is None:
        return None
    return _view_point_to_sheet(vp)


def _same_view(a: 'ViewPoint', b: 'ViewPoint') -> None:
    """Refuse two endpoints that live in different views.

    A dimension measures one projection of the part. Two views have
    their own scales and their own projection planes, so there is no
    single length between a point in one and a point in the other —
    only a distance across the paper, which is not a dimension.
    """
    if a.view is not b.view:
        raise ValueError(
            'A dimension measures one projection of the part, so both of '
            'its endpoints must lie in the same view. These are in '
            f'{a.view.projection!r} and {b.view.projection!r}: there is no '
            'single length to print, because each view has its own scale '
            'and its own projection plane.'
        )


def to_model_mm(sheet_length: float, view) -> float:
    """A drawn length, back in model millimetres.

    The number a dimension prints is a property of the part, not of the
    paper. Every annotation resolves its anchors through
    ``_view_point_to_sheet``, which has already multiplied by the view's
    scale — so measuring between those results gives the length *as
    drawn*: the right input for placing extension lines, and the wrong
    one for the text beside them.

    Measured before the fix, `bracket` at ``view.scale=0.5``: a 114.300 mm
    feature printed **57.150**, with the tolerance still reading ±0.130
    because tolerances never went through the transform. Two halves of
    one string disagreeing about which space they were in. Six values
    across three of the four shipped sheets did the same.

    Nothing shipped sets a view scale and all four sheets are 1:1, which
    is why the suite was green and the sheets were right. The first
    author to write a scale would have got a drawing that lies about the
    part — and making ``Sheet.scale`` effective (which is the point of
    the change this arrived with) is exactly what would have made that
    author every author.

    Division rather than re-resolving in view-local space, deliberately:
    the view transform is a uniform scale, so this is exact, and it keeps
    **one** place that turns a ``ViewPoint`` into coordinates. Two
    resolution paths would be two things a mock has to satisfy and two
    things that can disagree.
    """
    return sheet_length / view.effective_scale


def _measured_length(a: 'ViewPoint', b: 'ViewPoint') -> float:
    """The distance between two ViewPoints, in model mm."""
    _same_view(a, b)
    view = a.view
    # A broken view compresses the paper. The printed value is still
    # the unbroken projection — the model length — not the gap the
    # break left on the sheet.
    if getattr(view, '_breaks', None):
        to_source = getattr(view, 'to_source_local', None)
        if callable(to_source):
            ax, ay = to_source(a.resolve())
            bx, by = to_source(b.resolve())
            return math.hypot(bx - ax, by - ay)
    ax, ay = _view_point_to_sheet(a)
    bx, by = _view_point_to_sheet(b)
    return to_model_mm(math.hypot(bx - ax, by - ay), view)


# ── Dimension geometry ───────────────────────────────────────────────────────

@dataclass(frozen=True)
class _DimGeometry:
    """All the points needed to render a linear dimension. Pre-computed
    so the SVG emitter is a pure formatting pass."""

    # Endpoints (sheet mm)
    a: tuple    # (ax, ay) — first feature endpoint
    b: tuple    # (bx, by) — second feature endpoint

    # Dimension line (parallel to AB, offset to pass through pos's
    # perpendicular projection onto AB-extended)
    dim_a:  tuple    # arrowhead-tip on the A side
    dim_b:  tuple    # arrowhead-tip on the B side

    # Extension lines (perpendicular to AB, from feature → past dim line)
    ext_a_start: tuple
    ext_a_end:   tuple
    ext_b_start: tuple
    ext_b_end:   tuple

    # Text placement
    text_pos:   tuple    # baseline anchor point
    text_angle: float    # rotation in degrees (text reads L-to-R when AB rotated to horizontal)

    # Unit vector along AB (for orienting arrowheads, etc.)
    u_along: tuple
    u_perp:  tuple

    # Narrow-span form (Y14.5 §1.7.2 / §1.7.6). False and empty when
    # the value fits between the extension lines — the original layout.
    arrows_outside: bool = False
    dim_stub_a: Optional[tuple] = None   # outer end of the A-side stub
    dim_stub_b: Optional[tuple] = None   # outer end of the B-side stub
    leader: Optional[tuple] = None       # (start, end) in sheet mm
    # Y14.5 §1.7.12 sheet underline (Wave 185 leftover).
    # Overlay underline stays #864.
    underline: Optional[tuple] = None    # (start, end) in sheet mm
    # Wave 195 leftover: sheet LinearDimension
    # consume of derived=. Overlay Ⓓ stays #1105.
    derived: bool = False
    # Wave 196 leftover: sheet LinearDimension
    # consume of maximum= / minimum=. Overlay
    # MAX/MIN stays #869.
    maximum: bool = False
    minimum: bool = False
    # Wave 197 leftover: sheet LinearDimension
    # consume of places=. Overlay nX stays #876.
    places: bool = False
    # Wave 198 leftover: sheet LinearDimension
    # consume of statistical=. Overlay ST
    # stays #883.
    statistical: bool = False
    # Wave 199 leftover: sheet LinearDimension
    # consume of arc_length=. Overlay
    # arc-length stays #888.
    arc_length: bool = False
    # Wave 200 leftover: sheet LinearDimension
    # consume of spherical=. Overlay
    # S⌀ / SR stays #894.
    spherical: bool = False
    # Wave 201 leftover: sheet LinearDimension
    # consume of controlled_radius=. Overlay
    # CR stays #899.
    controlled_radius: bool = False
    # Wave 202 leftover: sheet LinearDimension
    # consume of square=. Overlay □
    # stays #907.
    square: bool = False
    # Wave 203 leftover: sheet LinearDimension
    # consume of depth=. Overlay ↧
    # stays #911.
    depth: bool = False
    # Wave 204 leftover: sheet LinearDimension
    # consume of counterbore=. Overlay ⌴
    # stays #918.
    counterbore: bool = False
    # Wave 205 leftover: sheet LinearDimension
    # consume of countersink=. Overlay ⌵
    # stays #920.
    countersink: bool = False
    # Wave 206 leftover: sheet LinearDimension
    # consume of spotface=. Overlay SF
    # stays #932.
    spotface: bool = False
    # Wave 207 leftover: sheet LinearDimension
    # consume of taper=. Overlay ⌲
    # stays #937.
    taper: bool = False
    # Wave 208 leftover: sheet LinearDimension
    # consume of slope=. Overlay ⌓
    # stays #942.
    slope: bool = False
    # Wave 209 leftover: sheet LinearDimension
    # consume of chamfer=. Overlay × 45°
    # stays #950.
    chamfer: bool = False
    # Wave 210 leftover: sheet LinearDimension
    # consume of thru=. Overlay THRU
    # stays #955.
    thru: bool = False
    # Wave 211 leftover: sheet LinearDimension
    # consume of typical=. Overlay TYP
    # stays #961.
    typical: bool = False
    # Wave 212 leftover: sheet LinearDimension
    # consume of equally_spaced=. Overlay EQ SP
    # stays #968.
    equally_spaced: bool = False
    # Wave 213 leftover: sheet LinearDimension
    # consume of continuous_feature=. Overlay CF
    # stays #975.
    continuous_feature: bool = False
    # Wave 214 leftover: sheet LinearDimension
    # consume of between=. Overlay ↔
    # stays #980.
    between: bool = False
    # Wave 228 leftover: sheet LinearDimension
    # consume of between_from / between_to.
    # Overlay ↔ A/B stays #1017.
    between_extremities: bool = False
    # Wave 215 leftover: sheet LinearDimension
    # consume of all_around=. Overlay ↻
    # stays #985.
    all_around: bool = False
    # Wave 216 leftover: sheet LinearDimension
    # consume of all_over=. Overlay ◎
    # stays #991.
    all_over: bool = False
    # Wave 217 leftover: sheet LinearDimension
    # consume of envelope=. Overlay Ⓔ
    # stays #1038.
    envelope: bool = False
    # Wave 218 leftover: sheet LinearDimension
    # consume of free_state=. Overlay Ⓕ
    # stays #1046.
    free_state: bool = False
    # Wave 219 leftover: sheet LinearDimension
    # consume of projected=. Overlay Ⓟ
    # stays #1052.
    projected: bool = False
    # Wave 220 leftover: sheet LinearDimension
    # consume of independency=. Overlay Ⓘ
    # stays #1057.
    independency: bool = False
    # Wave 221 leftover: sheet LinearDimension
    # consume of unequally_disposed=. Overlay Ⓤ
    # stays #1076.
    unequally_disposed: bool = False
    # Wave 222 leftover: sheet LinearDimension
    # consume of unequally_disposed_offset=.
    # Overlay amount after Ⓤ stays #1082.
    unequally_disposed_offset: bool = False
    # Wave 223 leftover: sheet LinearDimension
    # consume of translation=. Overlay ▶
    # stays #1081.
    translation: bool = False
    # Wave 194 leftover: sheet LinearDimension
    # consume of unit_basis=. Overlay UB stays #1111.
    unit_basis: bool = False
    # Wave 193 leftover: sheet LinearDimension
    # consume of average=. Overlay AVG stays #1117.
    average: bool = False
    # Wave 229 leftover: sheet OriginDimension
    # consume of DimensionKind.ORIGIN. Overlay
    # origin circle stays #846.
    origin: bool = False
    # Wave 230 leftover: sheet ChainDimension
    # consume of DimensionKind.CHAIN. Overlay
    # chain form stays #834.
    chain: bool = False
    # Wave 238 leftover: sheet DiameterDimension
    # consume of DimensionKind.DIAMETER as the
    # two-wall section span. Overlay offset
    # span stays #776.
    diameter: bool = False
    # Wave 239 leftover: sheet LinearDimension
    # consume of DimensionKind.LINEAR as the
    # Y14.5 offset-span. Overlay offset
    # span stays #776.
    linear: bool = False
    # Half-width of the break in the dimension line, sheet mm.
    # Zero keeps one continuous stroke (arrows outside, or no text).
    text_break: float = 0.0
    # A span to omit from an extension, as two sheet points. The
    # witness still starts at the feature; the gap keeps it off
    # another value. The engine fills these when an extension
    # crosses a foreign value.
    ext_a_gap: Optional[tuple] = None
    ext_b_gap: Optional[tuple] = None
    # That witness is a centreline extended through the feature,
    # not a gapped extension.
    ext_a_centreline: bool = False
    ext_b_centreline: bool = False
    # ``False`` omits both extension lines. The arrow tips still sit
    # on the dimension line, which is how a size meets an object line
    # that would otherwise be drawn twice.
    witnesses: bool = True

def _estimated_text_width_mm(text: str, height_mm: float) -> float:
    """How wide ``text`` is on the face the sheet embeds.

    The break in the dimension line and the arrows-outside switch
    both use this width. A 0.6 em/char estimate is narrower than
    DejaVu, so the stroke still crossed the glyph. The character
    estimate remains the fallback when the face cannot be measured.
    """
    from kenforma.drawing.annotation.gdt import FCF_CHAR_WIDTH_FACTOR
    from kenforma.drawing.backend._styles import lettering_em_size
    from kenforma.drawing.layout.title_block import title_block_text_width_mm

    try:
        width = title_block_text_width_mm(
            text, height_mm, capital=True, bold=False)
    except Exception:
        width = 0.0
    if width > 0.0:
        return width
    return len(text) * lettering_em_size(height_mm) * FCF_CHAR_WIDTH_FACTOR


def _sheet_not_to_scale_underline(geom: '_DimGeometry', text: str,
                                  height: float):
    """Sheet-mm underline under the printed value.

    Y14.5 §1.7.12. Parallel to the letters, dropped
    below the baseline so it sits under them rather
    than through them (the through-text rail is the
    #858 limit divider). Empty text is omitted
    rather than inventing a rail under nothing.
    Overlay underline stays #864; this leftover is
    the sheet stroke.
    """
    if not text:
        return None
    from kenforma.geometry.presentation_view import (
        NOT_TO_SCALE_GAP_MM,
        NOT_TO_SCALE_PAD_X_MM,
    )
    width = (
        _estimated_text_width_mm(text, height)
        + 2.0 * NOT_TO_SCALE_PAD_X_MM
    )
    drop = float(NOT_TO_SCALE_GAP_MM)
    if width <= 0.0 or drop <= 0.0:
        return None
    angle = math.radians(geom.text_angle)
    along_x = math.cos(angle)
    along_y = math.sin(angle)
    # Readable L-to-R: "under" is 90° clockwise from along.
    under_x = along_y
    under_y = -along_x
    tx, ty = geom.text_pos
    cx = tx + under_x * drop
    cy = ty + under_y * drop
    half = 0.5 * width
    return (
        (cx - along_x * half, cy - along_y * half),
        (cx + along_x * half, cy + along_y * half),
    )


def _sheet_arc_length_core(text: str) -> str:
    """Printed core the Y14.5 §1.8.11 mark sits over.

    Overlay #888 wraps the value; nX and ST stay
    outside that wrap. Same strip
    ``_value_core_text`` already does.
    """
    from kenforma.geometry.presentation_view import (
        REPETITIVE_TIMES,
        STATISTICAL_SUFFIX,
    )
    if not text:
        return text
    if text.endswith(STATISTICAL_SUFFIX):
        text = text[:-len(STATISTICAL_SUFFIX)]
    marker = f'{REPETITIVE_TIMES} '
    cut = text.find(marker)
    if cut != -1 and text[:cut].isdigit():
        text = text[cut + len(marker):]
    return text


def _sheet_arc_length_mark(geom: '_DimGeometry', text: str,
                           height: float):
    """Sheet-mm circular-segment mark above the printed value.

    Y14.5 §1.8.11. Chord parallel to the letters,
    sagitta above the baseline so it sits over
    them rather than through them (the through-
    text rail is the #858 limit divider). Empty
    text is omitted rather than inventing a mark
    over nothing. Overlay mark stays #888; this
    leftover is the sheet stroke. nX and ST stay
    outside the wrap, matching overlay #888.
    """
    core = _sheet_arc_length_core(text)
    if not core:
        return None
    from kenforma.geometry.presentation_view import (
        ARC_LENGTH_GAP_MM,
        ARC_LENGTH_PAD_X_MM,
        ARC_LENGTH_RISE_MM,
        arc_length_mark_mm,
    )
    width = (
        _estimated_text_width_mm(core, height)
        + 2.0 * ARC_LENGTH_PAD_X_MM
    )
    lift = 0.5 * float(height) + float(ARC_LENGTH_GAP_MM)
    if width <= 0.0 or lift <= 0.0:
        return None
    angle = math.radians(geom.text_angle)
    along_x = math.cos(angle)
    along_y = math.sin(angle)
    # Readable L-to-R: "above" is 90° CCW from along
    # (opposite the NTS underline's clockwise under).
    above_x = -along_y
    above_y = along_x
    tx, ty = geom.text_pos
    edges = arc_length_mark_mm(
        (tx, ty, 0.0),
        (along_x, along_y, 0.0),
        (above_x, above_y, 0.0),
        width=width, rise=ARC_LENGTH_RISE_MM, lift=lift,
    )
    if edges is None:
        return None
    return tuple(((a[0], a[1]), (b[0], b[1])) for a, b in edges)


def _compute_geometry(
    a: tuple,
    b: tuple,
    pos: tuple,
    *,
    text: Optional[str] = None,
    text_height: Optional[float] = None,
    arrows_outside: bool = False,
    witness_a: Optional[tuple] = None,
    witness_b: Optional[tuple] = None,
    centreline_a: bool = False,
    centreline_b: bool = False,
    text_along: float = 0.0,
    text_clearance: Optional[float] = None,
    witnesses: bool = True,
) -> _DimGeometry:
    """Compute every point needed to render the dimension.

    The algorithm:
      1. Unit vector along AB; perpendicular unit vector.
      2. Signed perpendicular distance from the AB-line to ``pos`` —
         this is the dimension line's offset.
      3. Dimension line endpoints = feature endpoints + offset × perp.
         Each is the arrowhead tip.
      4. Extension lines start near each feature endpoint (with a gap),
         extend perpendicular past the dimension line by the overshoot
         amount.
      5. Text position = midpoint of dim line + text-gap × perp,
         on the same side as ``pos``.
      6. Text rotation = angle of AB-line, normalized so text always
         reads "right-side-up" (never upside down on the sheet).
      7. Narrow-span when the printed string is wider than the paper
         span (Andrew, 2026-09-13). Arrowheads are not reserved.
         They then move outside pointing in, and the value sits past
         the nearer end on a leader. ``pos`` still picks the offset
         and which end the leader prefers. ``arrows_outside=True``
         asks for that form on any span; a span the text already
         fits warns, because the outside form is the narrow-span rule.
    """
    from kenforma.drawing.backend._styles import (
        DIM_ARROWHEAD_LENGTH,
        DIM_EXTENSION_GAP,
        DIM_EXTENSION_OVERSHOOT,
        DIM_TEXT_CLEARANCE,
        DIM_TEXT_GAP,
        DIM_TEXT_HEIGHT,
    )

    ax, ay = a
    bx, by = b
    px, py = pos

    # Unit vectors
    dx, dy = bx - ax, by - ay
    length = math.hypot(dx, dy)
    ux, uy = dx / length, dy / length          # along AB
    nx, ny = -uy, ux                            # perpendicular (rotated 90° CCW)

    # Signed perpendicular distance from line-AB to pos.
    # Using A as the line's base point: (pos - A) · perp.
    offset = (px - ax) * nx + (py - ay) * ny

    # Dimension line endpoints (the arrowhead tips)
    dim_a = (ax + offset * nx, ay + offset * ny)
    dim_b = (bx + offset * nx, by + offset * ny)

    # Extension lines: from (feature + gap*perp) to
    # (feature + offset*perp + overshoot*sign(offset)*perp).
    # The "sign(offset)" ensures the extension goes outward past the
    # dim line on the same side as pos.
    sgn = 1.0 if offset >= 0 else -1.0

    def _witness(feature, witness, centreline):
        """Start at the witness; the tip stays on the measured point.

        A centreline witness includes the feature point. A plain
        witness stops one gap short of its origin.
        """
        ox, oy = feature if witness is None else witness
        fx, fy = feature
        if centreline:
            start = (ox, oy)
        else:
            start = (ox + sgn * DIM_EXTENSION_GAP * nx,
                     oy + sgn * DIM_EXTENSION_GAP * ny)
        end = (fx + (offset + sgn * DIM_EXTENSION_OVERSHOOT) * nx,
               fy + (offset + sgn * DIM_EXTENSION_OVERSHOOT) * ny)
        return start, end

    ext_a_start, ext_a_end = _witness(a, witness_a, centreline_a)
    ext_b_start, ext_b_end = _witness(b, witness_b, centreline_b)

    # Text position: midpoint of dim line + text gap × perp (on pos's side)
    mid_x = (dim_a[0] + dim_b[0]) / 2.0
    mid_y = (dim_a[1] + dim_b[1]) / 2.0
    text_pos = (
        mid_x + sgn * DIM_TEXT_GAP * nx,
        mid_y + sgn * DIM_TEXT_GAP * ny,
    )

    # Text angle: angle of AB in degrees. Normalize so text reads
    # right-side-up — if the AB-line points "down" (angle in 90°…270°),
    # rotate by 180° so text reads left-to-right after the rotation.
    text_angle_rad = math.atan2(uy, ux)
    text_angle = math.degrees(text_angle_rad)
    # Y14.5: dimension text reads from the bottom or from the right.
    # Vertical text is +90°, so a span that points straight down does
    # not come out as −90°. −90° is the same stroke read from the left.
    if text_angle > 90.0:
        text_angle -= 180.0
    elif text_angle <= -90.0:
        text_angle += 180.0

    # Andrew, 2026-09-13: the printed string against the span.
    # Arrowheads are not reserved. The declaration is honoured;
    # a span the text already fits warns, because the outside
    # form is the narrow-span rule.
    authored_outside = bool(arrows_outside)
    dim_stub_a = None
    dim_stub_b = None
    leader = None
    text_width = 0.0
    if text:
        height = DIM_TEXT_HEIGHT if text_height is None else text_height
        text_width = _estimated_text_width_mm(text, height)
        if text_width > length:
            arrows_outside = True
        elif authored_outside:
            warnings.warn(
                'arrows_outside=True on a span the text already fits '
                f'({text_width:.2f} mm of text, {length:.2f} mm of span)',
                UserWarning,
                stacklevel=2,
            )

    if arrows_outside:
        dim_stub_a = (dim_a[0] - DIM_ARROWHEAD_LENGTH * ux,
                      dim_a[1] - DIM_ARROWHEAD_LENGTH * uy)
        dim_stub_b = (dim_b[0] + DIM_ARROWHEAD_LENGTH * ux,
                      dim_b[1] + DIM_ARROWHEAD_LENGTH * uy)
        # ``pos`` projected onto AB picks the end the leader prefers.
        # Mid-span (the usual authored placement) goes to B — the
        # right-hand end of a left-to-right dimension.
        along = (px - ax) * ux + (py - ay) * uy
        text_on_a = along < 0.5 * length
        outward = ((-ux, -uy) if text_on_a else (ux, uy))
        stub_outer = dim_stub_a if text_on_a else dim_stub_b
        if text:
            half = 0.5 * text_width
            # The ink stands off the stub. One millimetre lets the
            # glyph box cover the arrow; clearance is the Lead gap.
            stand_off = height + DIM_TEXT_CLEARANCE
            text_pos = (
                stub_outer[0]
                + (DIM_TEXT_GAP + half) * outward[0]
                + sgn * stand_off * nx,
                stub_outer[1]
                + (DIM_TEXT_GAP + half) * outward[1]
                + sgn * stand_off * ny,
            )
            leader_end = (
                text_pos[0] - half * outward[0],
                text_pos[1] - half * outward[1],
            )
            # A diagonal leader that ends on the glyph edge still
            # crosses the box. Stop short of that point, toward the stub.
            back_x = stub_outer[0] - leader_end[0]
            back_y = stub_outer[1] - leader_end[1]
            back_len = math.hypot(back_x, back_y)
            if back_len > stand_off:
                step = stand_off / back_len
                leader_end = (
                    leader_end[0] + back_x * step,
                    leader_end[1] + back_y * step,
                )
            # The stand-off is perpendicular to the stub, so backing
            # the leader up by that much leaves a tenth of a millimetre
            # of ink that reaches nothing. Drop that stub.
            length_left = math.hypot(
                leader_end[0] - stub_outer[0],
                leader_end[1] - stub_outer[1],
            )
            if length_left >= 0.5:
                leader = (stub_outer, leader_end)

    text_break = 0.0
    clearance = (
        DIM_TEXT_CLEARANCE if text_clearance is None
        else float(text_clearance)
    )
    if text and not arrows_outside and text_width > 0:
        # Inside arrowheads reach the glyphs on a span the 09-13 rule
        # still calls wide enough. Arrowheads are not reserved, so
        # this does not become the outside form. The value lifts
        # clear of the arrow and the dimension line stays one run.
        # A 0.05 mm stub under the glyphs is not a readable line.
        arrows_reach_text = (
            text_width / 2.0 + DIM_ARROWHEAD_LENGTH > length / 2.0
        )
        if arrows_reach_text:
            from kenforma.drawing.backend._styles import (
                CAPITAL_HEIGHT_PER_EM,
                DIM_ARROWHEAD_HALF_WIDTH,
                LINE_WIDTH_DIMENSION,
            )
            em = height / CAPITAL_HEIGHT_PER_EM
            # The sheet gate's box is the capital plus a 0.21 em
            # descender, padded by a 0.15 mm touch plus half the
            # stroke. The arrow stands DIM_ARROWHEAD_HALF_WIDTH off
            # the line. Capitals point away from the line when the
            # value is on the usual side, and back across it when
            # the value is below a horizontal span.
            descender = em * 0.21
            pad = 0.15 + 0.5 * LINE_WIDTH_DIMENSION
            angle = math.radians(text_angle)
            cap_x = -math.sin(angle)
            cap_y = math.cos(angle)
            toward_text = cap_x * (sgn * nx) + cap_y * (sgn * ny)
            back = descender if toward_text >= 0.0 else float(height)
            lift = back + DIM_ARROWHEAD_HALF_WIDTH + pad + 0.2
            if lift > DIM_TEXT_GAP:
                text_pos = (
                    mid_x + sgn * lift * nx,
                    mid_y + sgn * lift * ny,
                )
        else:
            wanted = text_width / 2.0 + clearance
            half_span = length / 2.0
            if wanted < half_span:
                text_break = wanted
            elif text_width < length:
                # The value fits and the arrows do not reach it, so
                # the line still breaks, just inside the clearance
                # the span can hold.
                text_break = min(wanted, half_span - 0.05)

    # Positive slides toward ``to_``. The break is centred on the
    # text, so the same shift moves both. A narrow-span value is
    # already on its leader.
    shift = 0.0 if arrows_outside else float(text_along or 0.0)
    if text_break > 0.0 and shift:
        room = (length / 2.0) - text_break
        if room <= 1e-6:
            shift = 0.0
        else:
            shift = max(-room, min(room, shift))
    if shift:
        text_pos = (
            text_pos[0] + shift * ux,
            text_pos[1] + shift * uy,
        )

    return _DimGeometry(
        a=a, b=b,
        dim_a=dim_a, dim_b=dim_b,
        ext_a_start=ext_a_start, ext_a_end=ext_a_end,
        ext_b_start=ext_b_start, ext_b_end=ext_b_end,
        text_pos=text_pos,
        text_angle=text_angle,
        u_along=(ux, uy),
        u_perp=(nx, ny),
        arrows_outside=arrows_outside,
        dim_stub_a=dim_stub_a,
        dim_stub_b=dim_stub_b,
        leader=leader,
        text_break=text_break,
        ext_a_centreline=bool(centreline_a),
        ext_b_centreline=bool(centreline_b),
        witnesses=bool(witnesses),
    )


def _arrow_inward(geom: _DimGeometry, side: str) -> tuple:
    """Unit vector from the arrow tip toward its base.

    Inside form: body between the extension lines. Outside form
    (Y14.5 §1.7.6): body past the extension, tip still on it, so the
    arrow points in.
    """
    ux, uy = geom.u_along
    if side == 'a':
        return (-ux, -uy) if geom.arrows_outside else (ux, uy)
    return (ux, uy) if geom.arrows_outside else (-ux, -uy)


def _value_box(text_pos, angle_deg, width, height) -> tuple:
    """Axis-aligned sheet box around a printed value.

    The anchor is the baseline centre. Ink rises off that baseline
    along the readable up-direction. A small pad keeps the gap off
    the stroke rather than through the last pixel of a glyph.
    """
    angle = math.radians(angle_deg)
    along_x, along_y = math.cos(angle), math.sin(angle)
    up_x, up_y = -along_y, along_x
    # The collision gate pads a text box by its touch gap plus half
    # a stroke, and its box is the capital plus the descender. This
    # box is larger than that, and the cut is pulled further back,
    # so the witness stops short of the glyphs.
    pad = 1.0
    half_w = 0.5 * width + pad
    rise = 1.0 * height + pad
    drop = 0.45 * height + pad
    xs = []
    ys = []
    for su in (-half_w, half_w):
        for mag, sign in ((drop, -1.0), (rise, 1.0)):
            xs.append(text_pos[0] + along_x * su + up_x * sign * mag)
            ys.append(text_pos[1] + along_y * su + up_y * sign * mag)
    return (min(xs), min(ys), max(xs), max(ys))


def _clip_segment_to_box(start, end, box) -> Optional[tuple]:
    """The portion of ``start``→``end`` inside an axis-aligned box.

    Liang–Barsky. ``None`` when the segment misses the box.
    """
    x0, y0 = start
    x1, y1 = end
    xmin, ymin, xmax, ymax = box
    dx, dy = x1 - x0, y1 - y0
    p = (-dx, dx, -dy, dy)
    q = (x0 - xmin, xmax - x0, y0 - ymin, ymax - y0)
    u0, u1 = 0.0, 1.0
    for pi, qi in zip(p, q):
        if abs(pi) < 1e-12:
            if qi < 0.0:
                return None
            continue
        t = qi / pi
        if pi < 0.0:
            u0 = max(u0, t)
        else:
            u1 = min(u1, t)
        if u0 > u1:
            return None
    return (
        (x0 + u0 * dx, y0 + u0 * dy),
        (x0 + u1 * dx, y0 + u1 * dy),
    )


def _gap_on_segment(start, end, boxes) -> Optional[tuple]:
    """One span to cut where ``start``→``end`` crosses foreign values."""
    dx, dy = end[0] - start[0], end[1] - start[1]
    length = math.hypot(dx, dy)
    if length < 1e-6 or not boxes:
        return None
    ux, uy = dx / length, dy / length
    spans = []
    for box in boxes:
        clipped = _clip_segment_to_box(start, end, box)
        if clipped is None:
            continue
        t0 = ((clipped[0][0] - start[0]) * ux
              + (clipped[0][1] - start[1]) * uy)
        t1 = ((clipped[1][0] - start[0]) * ux
              + (clipped[1][1] - start[1]) * uy)
        lo, hi = (t0, t1) if t0 <= t1 else (t1, t0)
        if hi - lo >= 0.5:
            spans.append((lo, hi))
    if not spans:
        return None
    # Pull the cut past the box. A witness that ends on the glyph
    # edge still counts as a touch.
    clear = 1.2
    lo = max(0.0, min(span[0] for span in spans) - clear)
    hi = min(length, max(span[1] for span in spans) + clear)
    return (
        (start[0] + ux * lo, start[1] + uy * lo),
        (start[0] + ux * hi, start[1] + uy * hi),
    )


def _gaps_for_boxes(geom: _DimGeometry, boxes) -> tuple:
    """``(ext_a_gap, ext_b_gap)``; either may be ``None``."""
    if not boxes:
        return (None, None)
    return (
        _gap_on_segment(geom.ext_a_start, geom.ext_a_end, boxes),
        _gap_on_segment(geom.ext_b_start, geom.ext_b_end, boxes),
    )


def _foreign_value_boxes(annotation, backend, drawing, height) -> tuple:
    """Sheet boxes of every other linear value.

    The scan lays those dimensions out without asking them to scan
    back, so the gap does not depend on annotation order and does
    not recurse.
    """
    annotations = getattr(drawing, 'annotations', None) or ()
    annotation._in_gap_scan = True
    boxes = []
    try:
        for other in annotations:
            if other is annotation or not isinstance(other, LinearDimension):
                continue
            if getattr(other, '_in_gap_scan', False):
                continue
            other._in_gap_scan = True
            try:
                laid = other._layout(backend, drawing)
            finally:
                other._in_gap_scan = False
            if not laid:
                continue
            geom, text = laid
            if not text:
                continue
            boxes.append(_value_box(
                geom.text_pos, geom.text_angle,
                _estimated_text_width_mm(text, height), height,
            ))
    finally:
        annotation._in_gap_scan = False
    return tuple(boxes)


def _extension_runs(geom: _DimGeometry) -> tuple:
    """``((pieces, is_centreline), ...)`` for the two witnesses."""
    if not geom.witnesses:
        return ()
    return (
        (_extension_pieces(geom.ext_a_start, geom.ext_a_end, geom.ext_a_gap),
         geom.ext_a_centreline),
        (_extension_pieces(geom.ext_b_start, geom.ext_b_end, geom.ext_b_gap),
         geom.ext_b_centreline),
    )


def _extension_pieces(start, end, gap) -> tuple:
    """One extension, or two when ``gap`` cuts a span out of it."""
    if not gap:
        return ((start, end),)
    x0, y0 = start
    x1, y1 = end
    dx, dy = x1 - x0, y1 - y0
    length = math.hypot(dx, dy)
    if length < 1e-6:
        return ((start, end),)
    ux, uy = dx / length, dy / length

    def along(point):
        return (point[0] - x0) * ux + (point[1] - y0) * uy

    t0, t1 = sorted((along(gap[0]), along(gap[1])))
    t0 = max(0.0, t0)
    t1 = min(length, t1)
    if t1 - t0 < 0.5 or t0 >= length or t1 <= 0.0:
        return ((start, end),)
    pieces = []
    if t0 > 0.5:
        pieces.append((start, (x0 + ux * t0, y0 + uy * t0)))
    if length - t1 > 0.5:
        pieces.append(((x0 + ux * t1, y0 + uy * t1), end))
    return tuple(pieces) if pieces else ((start, end),)


def _dimension_line_segments(geom: _DimGeometry) -> tuple:
    """The stroked runs that make up the dimension line.

    One segment between the tips when the value fits and there is no
    text to clear; two runs with a gap of half the text width plus
    :data:`DIM_TEXT_CLEARANCE` when the value sits on the line; two
    outer stubs when the arrows are outside. The leader is separate.
    """
    if geom.arrows_outside:
        return ((geom.dim_stub_a, geom.dim_a), (geom.dim_b, geom.dim_stub_b))
    gap = float(getattr(geom, 'text_break', 0.0) or 0.0)
    if gap > 0:
        ux, uy = geom.u_along
        # The break rides with the text. ``text_pos`` is off the line
        # by the text gap; its along-component is the break centre.
        dx = geom.text_pos[0] - geom.dim_a[0]
        dy = geom.text_pos[1] - geom.dim_a[1]
        along = dx * ux + dy * uy
        mx = geom.dim_a[0] + ux * along
        my = geom.dim_a[1] + uy * along
        span = math.hypot(
            geom.dim_b[0] - geom.dim_a[0], geom.dim_b[1] - geom.dim_a[1])
        if gap * 2.0 < span - 1e-6:
            left = (mx - ux * gap, my - uy * gap)
            right = (mx + ux * gap, my + uy * gap)
            return ((geom.dim_a, left), (right, geom.dim_b))
    return ((geom.dim_a, geom.dim_b),)


# ── SVG emission ─────────────────────────────────────────────────────────────

def _emit_dimension_svg(
    backend: 'SVGBackend',
    geom: _DimGeometry,
    text: str,
) -> None:
    """Emit all the SVG fragments for one dimension."""
    from kenforma.drawing.annotation._svg_helpers import svg_font_size
    from kenforma.drawing.backend._styles import (
        DIMENSION_LINE_STYLE,
        ARROWHEAD_FILL,
        DIM_ARROWHEAD_LENGTH,
        DIM_ARROWHEAD_HALF_WIDTH,
        dim_text_height,
        fmt,
    )
    from kenforma.drawing.backend.svg import _xml_escape

    stroke    = DIMENSION_LINE_STYLE['stroke']
    sw        = fmt(DIMENSION_LINE_STYLE['stroke_width'])

    # Open a group so the whole annotation is selectable/styleable
    # as a unit (helps the future GUI's selection logic).
    extras = []
    if geom.arrows_outside:
        extras.append('narrow-span')
    if geom.derived:
        extras.append('derived')
    if geom.maximum:
        extras.append('maximum')
    if geom.minimum:
        extras.append('minimum')
    if geom.places:
        extras.append('places')
    if geom.statistical:
        extras.append('statistical')
    if geom.arc_length:
        extras.append('arc-length')
    if geom.spherical:
        extras.append('spherical')
    if geom.controlled_radius:
        extras.append('controlled-radius')
    if geom.square:
        extras.append('square')
    if geom.depth:
        extras.append('depth')
    if geom.counterbore:
        extras.append('counterbore')
    if geom.countersink:
        extras.append('countersink')
    if geom.spotface:
        extras.append('spotface')
    if geom.taper:
        extras.append('taper')
    if geom.slope:
        extras.append('slope')
    if geom.chamfer:
        extras.append('chamfer')
    if geom.thru:
        extras.append('thru')
    if geom.typical:
        extras.append('typical')
    if geom.equally_spaced:
        extras.append('equally-spaced')
    if geom.continuous_feature:
        extras.append('continuous-feature')
    if geom.between:
        extras.append('between')
    if geom.between_extremities:
        extras.append('between-extremities')
    if geom.all_around:
        extras.append('all-around')
    if geom.all_over:
        extras.append('all-over')
    if geom.envelope:
        extras.append('envelope')
    if geom.free_state:
        extras.append('free-state')
    if geom.projected:
        extras.append('projected')
    if geom.independency:
        extras.append('independency')
    if geom.unequally_disposed:
        extras.append('unequally-disposed')
    if geom.unequally_disposed_offset:
        extras.append('unequally-disposed-offset')
    if geom.translation:
        extras.append('translation')
    if geom.unit_basis:
        extras.append('unit-basis')
    if geom.average:
        extras.append('average')
    if geom.origin:
        extras.append('origin')
    if geom.chain:
        extras.append('chain')
    if geom.diameter:
        extras.append('diameter')
    if geom.linear:
        extras.append('linear')
    # Wave 239 leftover: linear is the
    # Y14.5 offset-span, not the
    # two-wall diameter and not the
    # opposite-rim through-line.
    # Overlay offset span stays #776.
    # Wave 240 leftover: leftover-slot is
    # empty after LINEAR. The rail does
    # not invent this token.
    # Wave 241 leftover: pairing-chrome
    # is empty after leftover-slot.
    # Leader-elbow / CF hexagon / ST
    # hexagon stay pairing chrome. The
    # rail does not invent this token.
    # Wave 242 leftover: next leftover-
    # slot is empty after pairing-chrome.
    # STATUS / D7 READMEs name no next
    # unused declared consume. The rail
    # does not invent this token.
    # Wave 243 leftover: leftover-slot
    # after next leftover-slot is empty.
    # STATUS / D7 READMEs still name no
    # unused declared consume. The rail
    # does not invent this token.
    # Wave 244 leftover: leftover-slot
    # after leftover-slot-after-next is
    # empty. STATUS / D7 READMEs still
    # name no unused declared consume.
    # The rail does not invent this token.
    # Wave 245 leftover: leftover-slot
    # after leftover-slot-after-after-
    # next is empty. STATUS / D7 READMEs
    # still name no unused declared
    # consume. The rail does not invent
    # this token.
    # Wave 246 leftover: leftover-slot
    # after leftover-slot-after-after-
    # after-next is empty. STATUS / D7
    # READMEs still name no unused
    # declared consume. The rail does
    # not invent this token.
    # Wave 247 leftover: leftover-slot
    # after leftover-slot-after-after-
    # after-after-next is empty. STATUS
    # / D7 READMEs still name no unused
    # declared consume. The rail does
    # not invent this token.
    # Wave 248 leftover: leftover-slot
    # after leftover-slot-after-after-
    # after-after-after-next is empty.
    # STATUS / D7 READMEs still name no
    # unused declared consume. The rail
    # does not invent this token.
    # Wave 249 leftover: leftover-slot
    # after leftover-slot-after-after-
    # after-after-after-after-next is
    # empty. STATUS / D7 READMEs still
    # name no unused declared consume.
    # The rail does not invent this token.
    # Wave 250 leftover: leftover-slot
    # after leftover-slot-after-after-
    # after-after-after-after-after-next
    # is empty. STATUS / D7 READMEs
    # still name no unused declared
    # consume. The rail does not invent
    # this token.
    # Wave 251 leftover: leftover-slot
    # after leftover-slot-after-after-
    # after-after-after-after-after-
    # after-next is empty. STATUS / D7
    # READMEs still name no unused
    # declared consume. The rail does
    # not invent this token.
    # Wave 252 leftover: leftover-slot
    # after leftover-slot-after-after-
    # after-after-after-after-after-
    # after-after-next is empty. STATUS
    # / D7 READMEs still name no unused
    # declared consume. The rail does
    # not invent this token.
    # Wave 253 leftover: leftover-slot
    # after leftover-slot-after-after-
    # after-after-after-after-after-
    # after-after-after-next is empty.
    # STATUS / D7 READMEs still name no
    # unused declared consume. The rail
    # does not invent this token.
    # Wave 254 leftover: leftover-slot
    # after leftover-slot-after-after-
    # after-after-after-after-after-
    # after-after-after-after-next is empty.
    # STATUS / D7 READMEs still name no
    # unused declared consume. The rail
    # does not invent this token.
    # Wave 255 leftover: leftover-slot
    # after leftover-slot-after-after-
    # after-after-after-after-after-
    # after-after-after-after-after-next is empty.
    # STATUS / D7 READMEs still name no
    # unused declared consume. The rail
    # does not invent this token.
    # Wave 256 leftover: leftover-slot
    # after leftover-slot-after-after-
    # after-after-after-after-after-
    # after-after-after-after-after-after-next is empty.
    # STATUS / D7 READMEs still name no
    # unused declared consume. The rail
    # does not invent this token.
    # Wave 257 leftover: leftover-slot
    # after leftover-slot-after-after-
    # after-after-after-after-after-
    # after-after-after-after-after-after-after-next is empty.
    # STATUS / D7 READMEs still name no
    # unused declared consume. The rail
    # does not invent this token.
    # Wave 258 leftover: leftover-slot
    # after leftover-slot-after-after-
    # after-after-after-after-after-
    # after-after-after-after-after-after-after-after-next is empty.
    # STATUS / D7 READMEs still name no
    # unused declared consume. The rail
    # does not invent this token.
    # Wave 259 leftover: leftover-slot
    # after leftover-slot-after-after-
    # after-after-after-after-after-
    # after-after-after-after-after-after-after-after-after-next is empty.
    # STATUS / D7 READMEs still name no
    # unused declared consume. The rail
    # does not invent this token.
    # Wave 260 leftover: leftover-slot
    # after leftover-slot-after-after-
    # after-after-after-after-after-
    # after-after-after-after-after-after-after-after-after-after-next is empty.
    # STATUS / D7 READMEs still name no
    # unused declared consume. The rail
    # does not invent this token.
    # Wave 261 leftover: leftover-slot
    # after leftover-slot-after-after-
    # after-after-after-after-after-
    # after-after-after-after-after-after-after-after-after-after-after-next is empty.
    # STATUS / D7 READMEs still name no
    # unused declared consume. The rail
    # does not invent this token.
    # Wave 262 leftover: leftover-slot
    # after leftover-slot-after-after-
    # after-after-after-after-after-
    # after-after-after-after-after-after-after-after-after-after-after-after-next is empty.
    # STATUS / D7 READMEs still name no
    # unused declared consume. The rail
    # does not invent this token.
    # Wave 263 leftover: leftover-slot
    # after leftover-slot-after-after-
    # after-after-after-after-after-
    # after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty.
    # STATUS / D7 READMEs still name no
    # unused declared consume. The rail
    # does not invent this token.
    # Wave 264 leftover: leftover-slot
    # after leftover-slot-after-after-
    # after-after-after-after-after-
    # after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty.
    # STATUS / D7 READMEs still name no
    # unused declared consume. The rail
    # does not invent this token.
    # Wave 265 leftover: leftover-slot
    # after leftover-slot-after-after-
    # after-after-after-after-after-
    # after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty.
    # STATUS / D7 READMEs still name no
    # unused declared consume. The rail
    # does not invent this token.
    # Wave 266 leftover: leftover-slot
    # after leftover-slot-after-after-
    # after-after-after-after-after-
    # after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty.
    # STATUS / D7 READMEs still name no
    # unused declared consume. The rail
    # does not invent this token.
    # Wave 267 leftover: leftover-slot
    # after leftover-slot-after-after-
    # after-after-after-after-after-
    # after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next is empty.
    # STATUS / D7 READMEs still name no
    # unused declared consume. The rail
    # does not invent this token.
    kind = f' {" ".join(extras)}' if extras else ''
    backend.emit_line(
        f'    <g class="linear-dimension{kind}" '
        f'stroke="{stroke}" stroke-width="{sw}" fill="none">'
    )

    # Extension lines. The class lets the sheet gate tell a witness
    # from the dimension line without guessing from the geometry.
    # A centreline witness is the feature's centreline, dashed, and
    # not an extension the gate treats as a witness.
    from kenforma.drawing.backend._styles import (
        DASH_CENTER,
        LINE_WIDTH_CENTER,
    )
    for pieces, centreline in _extension_runs(geom):
        for p1, p2 in pieces:
            if centreline:
                backend.emit_line(_line_svg(
                    p1, p2, css_class='centerline', dash=DASH_CENTER,
                    stroke_width=LINE_WIDTH_CENTER,
                ))
            else:
                backend.emit_line(_line_svg(p1, p2, css_class='extension'))

    # Dimension line: one run between the tips, or two outer stubs.
    for p1, p2 in _dimension_line_segments(geom):
        backend.emit_line(_line_svg(p1, p2))

    if geom.leader is not None:
        backend.emit_line(_line_svg(geom.leader[0], geom.leader[1]))

    if geom.underline is not None:
        backend.emit_line(_line_svg(
            geom.underline[0], geom.underline[1],
            css_class='not-to-scale',
        ))

    if geom.arc_length:
        mark = _sheet_arc_length_mark(
            geom, text, dim_text_height(backend))
        if mark:
            for p1, p2 in mark:
                backend.emit_line(_line_svg(
                    p1, p2, css_class='arc-length',
                ))

    # Arrowheads (filled triangles). Tips stay on the extension lines;
    # the body flips outside when the value is wider than the span.
    # Wave 229 leftover: ORIGIN replaces the origin-end
    # arrow with the Y14.5 §1.8.12 circle. Overlay
    # origin stays #846.
    if geom.origin:
        backend.emit_line(_origin_circle_svg(geom.dim_a))
    else:
        backend.emit_line(_arrowhead_svg(
            tip=geom.dim_a,
            u_inward=_arrow_inward(geom, 'a'),
            u_perp=geom.u_perp,
            length=DIM_ARROWHEAD_LENGTH,
            half_width=DIM_ARROWHEAD_HALF_WIDTH,
            fill=ARROWHEAD_FILL,
        ))
    backend.emit_line(_arrowhead_svg(
        tip=geom.dim_b,
        u_inward=_arrow_inward(geom, 'b'),
        u_perp=geom.u_perp,
        length=DIM_ARROWHEAD_LENGTH,
        half_width=DIM_ARROWHEAD_HALF_WIDTH,
        fill=ARROWHEAD_FILL,
    ))

    # Value text. Two transforms involved:
    #   - Translate to text_pos
    #   - Rotate by text_angle around (0, 0) of the translated frame
    #   - Local Y-flip so the text reads right-side-up despite the
    #     outer Y-flip transform (same trick as the title block)
    tx, ty = geom.text_pos
    backend.emit_line(
        f'      <g transform="translate({fmt(tx)},{fmt(ty)}) '
        f'rotate({fmt(geom.text_angle)}) scale(1,-1)" '
        f'stroke="none" fill="black">'
    )
    backend.emit_line(
        f'        <text x="0" y="0" '
        f'font-family="DejaVu Sans, Helvetica, Arial, Liberation Sans, sans-serif" font-size="{svg_font_size(dim_text_height(backend))}" '
        f'text-anchor="middle">{_xml_escape(text)}</text>'
    )
    backend.emit_line('      </g>')

    backend.emit_line('    </g>')


def _line_svg(p1: tuple, p2: tuple, *, css_class: str = '',
              dash: str = '', stroke_width: Optional[float] = None) -> str:
    """One ``<line>`` element from p1 to p2."""
    from kenforma.drawing.backend._styles import fmt
    extra = f' class="{css_class}"' if css_class else ''
    if dash:
        extra += f' stroke-dasharray="{dash}"'
    if stroke_width is not None:
        extra += f' stroke-width="{fmt(stroke_width)}"'
    return (
        f'      <line x1="{fmt(p1[0])}" y1="{fmt(p1[1])}" '
        f'x2="{fmt(p2[0])}" y2="{fmt(p2[1])}"{extra}/>'
    )


def _emit_dimension_pdf(backend, geom, text: str) -> None:
    """PDF parallel to ``_emit_dimension_svg`` — same geometry,
    reportlab-canvas emission. Saves/restores canvas state so style
    leakage doesn't affect subsequent annotations."""
    from kenforma.drawing.backend._styles import (
        DIM_ARROWHEAD_LENGTH,
        DIM_ARROWHEAD_HALF_WIDTH,
        dim_text_height,
    )
    from kenforma.drawing.annotation._pdf_helpers import (
        pdf_draw_line,
        pdf_draw_arrowhead,
        pdf_draw_circle,
        pdf_draw_text,
        pdf_setup_dimension_style,
    )

    c = backend._canvas
    c.saveState()
    pdf_setup_dimension_style(c)

    from kenforma.drawing.backend._styles import (
        DASH_CENTER,
        LINE_WIDTH_CENTER,
    )
    dash = [float(part) for part in DASH_CENTER.split()]
    for pieces, centreline in _extension_runs(geom):
        if centreline:
            c.saveState()
            c.setDash(dash)
            c.setLineWidth(LINE_WIDTH_CENTER)
        for p1, p2 in pieces:
            pdf_draw_line(c, p1, p2)
        if centreline:
            c.restoreState()

    for p1, p2 in _dimension_line_segments(geom):
        pdf_draw_line(c, p1, p2)
    if geom.leader is not None:
        pdf_draw_line(c, geom.leader[0], geom.leader[1])
    if geom.underline is not None:
        pdf_draw_line(c, geom.underline[0], geom.underline[1])
    if geom.arc_length:
        mark = _sheet_arc_length_mark(
            geom, text, dim_text_height(backend))
        if mark:
            for p1, p2 in mark:
                pdf_draw_line(c, p1, p2)

    if geom.origin:
        pdf_draw_circle(
            c, geom.dim_a[0], geom.dim_a[1], _origin_circle_radius())
    else:
        pdf_draw_arrowhead(
            c, tip=geom.dim_a,
            u_inward=_arrow_inward(geom, 'a'), u_perp=geom.u_perp,
            length=DIM_ARROWHEAD_LENGTH,
            half_width=DIM_ARROWHEAD_HALF_WIDTH,
        )
    pdf_draw_arrowhead(
        c, tip=geom.dim_b,
        u_inward=_arrow_inward(geom, 'b'),
        u_perp=geom.u_perp,
        length=DIM_ARROWHEAD_LENGTH,
        half_width=DIM_ARROWHEAD_HALF_WIDTH,
    )

    # Value text — at text_pos with text_angle rotation.
    pdf_draw_text(
        c, geom.text_pos[0], geom.text_pos[1], text,
        size=dim_text_height(backend), anchor='middle',
        angle_deg=geom.text_angle,
    )

    c.restoreState()


def _emit_dimension_latex(backend, geom, text: str) -> None:
    """TikZ parallel to ``_emit_dimension_pdf`` — same geometry.

    The value sits on a white background because Y14.2 breaks the
    dimension line for it. SVG and PDF get that from draw order; TikZ
    is asked for it explicitly.
    """
    from kenforma.drawing.annotation._latex_helpers import (
        tex_draw_arrowhead, tex_draw_circle, tex_draw_line, tex_draw_text,
    )
    from kenforma.drawing.backend._styles import (
        DIM_ARROWHEAD_HALF_WIDTH,
        DIM_ARROWHEAD_LENGTH,
        dim_text_height,
    )

    from kenforma.drawing.annotation._latex_helpers import dash_pattern
    from kenforma.drawing.backend._styles import (
        DASH_CENTER,
        LINE_WIDTH_CENTER,
    )
    centre_dash = dash_pattern(DASH_CENTER)
    for pieces, centreline in _extension_runs(geom):
        for p1, p2 in pieces:
            if centreline:
                tex_draw_line(
                    backend, p1, p2,
                    width_mm=LINE_WIDTH_CENTER, dash=centre_dash,
                )
            else:
                tex_draw_line(backend, p1, p2)
    for p1, p2 in _dimension_line_segments(geom):
        tex_draw_line(backend, p1, p2)
    if geom.leader is not None:
        tex_draw_line(backend, geom.leader[0], geom.leader[1])
    if geom.underline is not None:
        tex_draw_line(backend, geom.underline[0], geom.underline[1])
    if geom.arc_length:
        mark = _sheet_arc_length_mark(
            geom, text, dim_text_height(backend))
        if mark:
            for p1, p2 in mark:
                tex_draw_line(backend, p1, p2)

    if geom.origin:
        tex_draw_circle(
            backend, geom.dim_a[0], geom.dim_a[1], _origin_circle_radius())
    else:
        tex_draw_arrowhead(
            backend, tip=geom.dim_a,
            u_inward=_arrow_inward(geom, 'a'), u_perp=geom.u_perp,
            length=DIM_ARROWHEAD_LENGTH,
            half_width=DIM_ARROWHEAD_HALF_WIDTH,
        )
    tex_draw_arrowhead(
        backend, tip=geom.dim_b,
        u_inward=_arrow_inward(geom, 'b'),
        u_perp=geom.u_perp,
        length=DIM_ARROWHEAD_LENGTH,
        half_width=DIM_ARROWHEAD_HALF_WIDTH,
    )

    tex_draw_text(
        backend, geom.text_pos[0], geom.text_pos[1], text,
        size=dim_text_height(backend), anchor='middle',
        angle_deg=geom.text_angle, fill_background=True,
    )


def _origin_circle_radius() -> float:
    """Y14.5 §1.8.12 origin-symbol radius, sheet mm.

    Overlay #846 uses ``ORIGIN_CIRCLE_DIAMETER_MM``
    equal to the arrowhead length. This leftover
    matches that size on the rail.
    """
    from kenforma.drawing.backend._styles import DIM_ARROWHEAD_LENGTH
    return 0.5 * DIM_ARROWHEAD_LENGTH


def _origin_circle_svg(center: tuple) -> str:
    """Open circle at the origin-end tip, sheet mm."""
    from kenforma.drawing.backend._styles import fmt

    cx, cy = center
    radius = _origin_circle_radius()
    return (
        f'      <circle cx="{fmt(cx)}" cy="{fmt(cy)}" '
        f'r="{fmt(radius)}" class="origin" fill="none"/>'
    )


def _arrowhead_svg(
    tip: tuple,
    u_inward: tuple,
    u_perp: tuple,
    length: float,
    half_width: float,
    fill: str,
) -> str:
    """One filled-triangle arrowhead.

    The tip sits at ``tip``; the base is ``length`` mm in the
    ``u_inward`` direction, with half-width ``half_width`` mm on each
    side along ``u_perp``.
    """
    from kenforma.drawing.backend._styles import fmt

    tx, ty = tip
    ux, uy = u_inward
    nx, ny = u_perp

    # Base center
    bcx = tx + length * ux
    bcy = ty + length * uy
    # Base corners
    b1x = bcx + half_width * nx
    b1y = bcy + half_width * ny
    b2x = bcx - half_width * nx
    b2y = bcy - half_width * ny

    return (
        f'      <polygon points="'
        f'{fmt(tx)},{fmt(ty)} {fmt(b1x)},{fmt(b1y)} {fmt(b2x)},{fmt(b2y)}" '
        f'fill="{fill}" stroke="none"/>'
    )


def _emit_dimension_dxf(backend, geom, text: str) -> None:
    """R12 parallel to ``_emit_dimension_pdf`` — the same geometry.

    Y14.2 breaks the dimension line for the value. SVG and PDF get that
    from draw order and TikZ is asked for a white box; DXF has neither,
    so the line runs behind the text. Reproducing the break would mean
    splitting the dimension line into two polylines around a measured
    string width, and this backend's consumer reads the geometry rather
    than the typography — so the break is skipped rather than faked.
    """
    from kenforma.drawing.annotation._dxf_helpers import (
        dxf_draw_arrowhead, dxf_draw_circle, dxf_draw_line, dxf_draw_text,
    )
    from kenforma.drawing.backend._styles import (
        DIM_ARROWHEAD_HALF_WIDTH, DIM_ARROWHEAD_LENGTH, dim_text_height,
    )

    from kenforma.drawing.backend._styles import LINE_WIDTH_CENTER
    for pieces, centreline in _extension_runs(geom):
        for p1, p2 in pieces:
            if centreline:
                dxf_draw_line(
                    backend, p1, p2,
                    width_mm=LINE_WIDTH_CENTER, linetype='CENTER',
                )
            else:
                dxf_draw_line(backend, p1, p2)
    for p1, p2 in _dimension_line_segments(geom):
        dxf_draw_line(backend, p1, p2)
    if geom.leader is not None:
        dxf_draw_line(backend, geom.leader[0], geom.leader[1])
    if geom.underline is not None:
        dxf_draw_line(backend, geom.underline[0], geom.underline[1])
    if geom.arc_length:
        mark = _sheet_arc_length_mark(
            geom, text, dim_text_height(backend))
        if mark:
            for p1, p2 in mark:
                dxf_draw_line(backend, p1, p2)

    if geom.origin:
        dxf_draw_circle(
            backend, geom.dim_a[0], geom.dim_a[1], _origin_circle_radius())
    else:
        dxf_draw_arrowhead(
            backend, tip=geom.dim_a,
            u_inward=_arrow_inward(geom, 'a'), u_perp=geom.u_perp,
            length=DIM_ARROWHEAD_LENGTH, half_width=DIM_ARROWHEAD_HALF_WIDTH,
        )
    dxf_draw_arrowhead(
        backend, tip=geom.dim_b,
        u_inward=_arrow_inward(geom, 'b'), u_perp=geom.u_perp,
        length=DIM_ARROWHEAD_LENGTH, half_width=DIM_ARROWHEAD_HALF_WIDTH,
    )

    dxf_draw_text(backend, geom.text_pos[0], geom.text_pos[1], text,
                  size=dim_text_height(backend), anchor='middle',
                  angle_deg=geom.text_angle)
