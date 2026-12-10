"""
kenforma.drawing.annotation.radial
==================================
``RadialDimension`` and ``DiametralDimension`` — size dimensions for
circular features, anchored symbolically via ``ViewCircle``.

Form
----
Both dimensions ship in B4 with the **leader form**:

  - An arrowhead on the circle's edge, pointing toward the centre
  - A short leader line from the arrowhead outward
  - Value text at the outer end of the leader, prefixed with ``R`` or
    ``⌀`` per Y14.5

The through-line form (two arrowheads on the circle's perimeter with
the value above the line) is ``ThroughLineDimension`` — the Wave 231
leftover shop-sheet consume of ``DimensionKind.DIAMETER`` on a
circle. Overlay through-line stays #815. The leader form remains
the only form for radius dimensions per the standard. Wave 236
leftover: ``RadialDimension`` consumes authored
``DimensionKind.RADIAL`` and marks ``class="radial"``.
Wave 237 leftover: ``DiametralDimension`` consumes
authored ``DimensionKind.DIAMETRAL`` and marks
``class="diametral"``. Overlay circular leader
stays #799.

Leader direction
----------------
The user supplies a ``pos`` — the sheet-mm point where the value text
sits. A short horizontal shoulder leaves that note, then the inclined
run goes toward the circle's centre and stops on the circumference.
The arrowhead's tip is that stop; its body lies outside the circle,
along the leader, so the head points at the centre. The user controls
the leader angle by placing ``pos``.

Symbol
------
The value prefix is sourced from ``_symbols.py``'s
``DIAMETER_SYMBOL`` / ``RADIUS_PREFIX`` registry so a future LaTeX
backend can substitute ``\\diameter`` (from ``wasysym``) without
touching this module. See ``_symbols.py``'s docstring.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Optional, TYPE_CHECKING

from kenforma.drawing._abc import Annotation
from kenforma.drawing.annotation.tolerance import Tolerance
from kenforma.drawing.annotation._symbols import (
    DIAMETER_SYMBOL,
    RADIUS_PREFIX,
    glyph_for,
)

if TYPE_CHECKING:
    from kenforma.drawing.view.orthographic import ViewCircle
    from kenforma.drawing.document import Drawing
    from kenforma.drawing.backend.svg import SVGBackend


# ── Base class ────────────────────────────────────────────────────────────────

@dataclass
class _CircularDimension(Annotation):
    """Shared base for ``RadialDimension`` and ``DiametralDimension``.

    Both have identical geometry (leader from ``pos`` to the circle's
    edge) and identical tolerance handling. The only differences are
    the value-prefix glyph and whether the displayed value is radius
    or diameter.
    """

    circle:    'ViewCircle' = None
    pos:       tuple = (0.0, 0.0)
    tolerance: Optional[Tolerance] = None
    precision: int = 3
    count:     int = 1
    units:     str = 'inherit'

    def __post_init__(self):
        if self.circle is None:
            raise ValueError(
                f'{type(self).__name__} requires a circle ViewCircle. '
                f'Construct via view.circle(named_face).'
            )
        if self.precision < 0:
            raise ValueError(
                f'{type(self).__name__} precision must be >= 0, got '
                f'{self.precision}.'
            )
        if self.count < 1:
            raise ValueError(
                f'{type(self).__name__} count must be >= 1, got '
                f'{self.count}.'
            )
        self.pos = tuple(self.pos)

    def uses_default_tolerance(self) -> bool:
        return self.tolerance is None

    # ── Render ──────────────────────────────────────────────────────────────

    def render(self, backend: 'SVGBackend', drawing: 'Drawing') -> None:
        """Render the dimension. Resolves the ViewCircle, computes
        leader geometry, emits SVG via the shared helpers."""
        laid = self._resolve(backend, drawing)
        from kenforma.drawing.render_state import remember_laid
        remember_laid(self, laid)
        geom, value_text = laid
        if geom is None:
            return
        _emit_circular_dimension_svg(backend, geom, value_text)

    def render_pdf(self, backend, drawing: 'Drawing') -> None:
        """PDF parallel to ``render`` — same geometry, reportlab emit."""
        laid = self._resolve(backend, drawing)
        from kenforma.drawing.render_state import remember_laid
        remember_laid(self, laid)
        geom, value_text = laid
        if geom is None:
            return
        _emit_circular_dimension_pdf(backend, geom, value_text)

    def render_latex(self, backend, drawing: 'Drawing') -> None:
        """TikZ parallel to ``render`` — same geometry, TikZ emit."""
        laid = self._resolve(backend, drawing)
        from kenforma.drawing.render_state import remember_laid
        remember_laid(self, laid)
        geom, value_text = laid
        if geom is None:
            return
        _emit_circular_dimension_latex(backend, geom, value_text)


    def render_dxf(self, backend, drawing: 'Drawing') -> None:
        """R12 parallel to ``render`` — same geometry, DXF emit."""
        laid = self._resolve(backend, drawing)
        from kenforma.drawing.render_state import remember_laid
        remember_laid(self, laid)
        geom, value_text = laid
        if geom is None:
            return
        _emit_circular_dimension_dxf(backend, geom, value_text)

    def _resolve(self, backend, drawing):
        """Resolve the ViewCircle, compute sheet-mm leader geometry,
        format the value text. Shared between SVG and PDF render.

        Returns ``(geom, value_text)`` or ``(None, None)`` if the
        geometry is undefined (text_pos coincident with circle centre)
        or the parent view has no HLR data."""
        (cx_local, cy_local), radius_mm = self.circle.resolve()

        view = self.circle.view
        if view.hidden_line_data().bbox is None:
            # This caller answers with (None, None) rather than raising,
            # which is why the guard stays here and `to_sheet` is only
            # asked once it can answer.
            return None, None
        scale = view.effective_scale
        sheet_cx, sheet_cy = view.to_sheet((cx_local, cy_local))
        sheet_r  = radius_mm * scale

        geom = _compute_leader_geometry(
            centre=(sheet_cx, sheet_cy),
            radius=sheet_r,
            text_pos=self.pos,
        )
        if geom is None:
            return None, None

        from kenforma.geometry.dimension import (
            declared_controlled_radius_for,
            declared_counterbore_for,
            declared_countersink_for,
            declared_spotface_for,
            declared_taper_for,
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
            declared_spherical_for,
            dimension_kind_of,
            effective_dimension_tolerance,
            sheet_controlled_radius_prefix,
            sheet_counterbore_prefix,
            sheet_countersink_prefix,
            sheet_spotface_prefix,
            sheet_taper_prefix,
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
            sheet_spherical_prefix,
        )
        tolerance = effective_dimension_tolerance(self, drawing)
        display_value, _value_for_tolerance = self._displayed_value(radius_mm)
        backend_name = getattr(backend, 'name', 'svg')
        prefix = self._prefix(backend_name)
        if declared_spherical_for(self, drawing):
            # Wave 200 leftover: the sheet rail
            # consumes spherical= so Y14.5
            # §1.8.1 / §1.8.2.5 letters S⌀ /
            # SR. Overlay prefix stays #894.
            prefix = sheet_spherical_prefix(
                dimension_kind_of(self))
            geom = replace(geom, spherical=True)
        if declared_controlled_radius_for(self, drawing):
            # Wave 201 leftover: the sheet rail
            # consumes controlled_radius= so
            # Y14.5 §1.8.2.1 letters CR.
            # Overlay prefix stays #899.
            prefix = sheet_controlled_radius_prefix()
            geom = replace(geom, controlled_radius=True)
        if declared_counterbore_for(self, drawing):
            # Wave 204 leftover: the sheet rail
            # consumes counterbore= so Y14.5
            # §6.3.12 letters ⌴ before the
            # diameter. Overlay prefix stays
            # #918; the consume prepends
            # rather than double-lettering.
            counterbore = sheet_counterbore_prefix()
            if counterbore not in prefix:
                prefix = f'{counterbore}{prefix}'
            geom = replace(geom, counterbore=True)
        if declared_countersink_for(self, drawing):
            # Wave 205 leftover: the sheet rail
            # consumes countersink= so Y14.5
            # §6.3.13 letters ⌵ before the
            # diameter. Overlay prefix stays
            # #920; the consume prepends
            # rather than double-lettering.
            countersink = sheet_countersink_prefix()
            if countersink not in prefix:
                prefix = f'{countersink}{prefix}'
            geom = replace(geom, countersink=True)
        if declared_spotface_for(self, drawing):
            # Wave 206 leftover: the sheet rail
            # consumes spotface= so Y14.5
            # hole-callout letters SF before
            # the diameter. Overlay prefix
            # stays #932; the consume prepends
            # rather than double-lettering.
            spotface = sheet_spotface_prefix()
            if spotface not in prefix:
                prefix = f'{spotface}{prefix}'
            geom = replace(geom, spotface=True)
        if declared_taper_for(self, drawing):
            # Wave 207 leftover: the sheet rail
            # consumes taper= so Y14.5
            # §2.13 letters ⌲ before
            # the diameter. Overlay prefix
            # stays #937; the consume prepends
            # rather than double-lettering.
            taper = sheet_taper_prefix()
            if taper not in prefix:
                prefix = f'{taper}{prefix}'
            geom = replace(geom, taper=True)
        envelope = declared_envelope_for(self, drawing)
        if envelope:
            # Wave 217 leftover: the sheet rail
            # consumes envelope= so
            # Y14.5 §2.7.1 letters Ⓔ
            # after the size. Overlay note
            # stays #1038; the consume
            # appends rather than
            # double-lettering.
            geom = replace(geom, envelope=True)
        free_state = declared_free_state_for(self, drawing)
        if free_state:
            # Wave 218 leftover: the sheet rail
            # consumes free_state= so
            # Y14.5 letters Ⓕ after
            # the size. Overlay note
            # stays #1046; the consume
            # appends rather than
            # double-lettering.
            geom = replace(geom, free_state=True)
        projected = declared_projected_for(self, drawing)
        if projected:
            # Wave 219 leftover: the sheet rail
            # consumes projected= so
            # Y14.5 letters Ⓟ after
            # the size. Overlay note
            # stays #1052; the consume
            # appends rather than
            # double-lettering.
            geom = replace(geom, projected=True)
        independency = declared_independency_for(self, drawing)
        if independency:
            # Wave 220 leftover: the sheet rail
            # consumes independency= so
            # Y14.5 letters Ⓘ after
            # the size. Overlay note
            # stays #1057; the consume
            # appends rather than
            # double-lettering.
            geom = replace(geom, independency=True)
        unequally_disposed = declared_unequally_disposed_for(
            self, drawing)
        if unequally_disposed:
            # Wave 221 leftover: the sheet rail
            # consumes unequally_disposed= so
            # Y14.5 letters Ⓤ after
            # the size. Overlay note
            # stays #1076; the consume
            # appends rather than
            # double-lettering.
            geom = replace(geom, unequally_disposed=True)
        offset = declared_unequally_disposed_offset_for(
            self, drawing)
        if offset is not None:
            # Wave 222 leftover: the sheet rail
            # consumes unequally_disposed_offset=
            # so Y14.5 letters the amount
            # after Ⓤ. Overlay amount
            # stays #1082; the consume
            # appends rather than
            # double-lettering.
            geom = replace(geom, unequally_disposed_offset=True)
        translation = declared_translation_for(self, drawing)
        if translation:
            # Wave 223 leftover: the sheet rail
            # consumes translation= so
            # Y14.5 letters ▶ after
            # the size. Overlay note
            # stays #1081; the consume
            # appends rather than
            # double-lettering.
            geom = replace(geom, translation=True)
        thru = declared_thru_for(self, drawing)
        if thru:
            # Wave 210 leftover: the sheet rail
            # consumes thru= so Y14.5
            # hole-callout letters THRU
            # after the diameter. Overlay
            # note stays #955; the consume
            # appends rather than
            # double-lettering.
            geom = replace(geom, thru=True)
        typical = declared_typical_for(self, drawing)
        if typical:
            # Wave 211 leftover: the sheet rail
            # consumes typical= so Y14.5
            # §1.8.13 letters TYP after
            # the size. Overlay note
            # stays #961; the consume
            # appends rather than
            # double-lettering.
            geom = replace(geom, typical=True)
        equally_spaced = declared_equally_spaced_for(self, drawing)
        if equally_spaced:
            # Wave 212 leftover: the sheet rail
            # consumes equally_spaced= so
            # Y14.5 §1.8.13 letters EQ SP
            # after the size. Overlay note
            # stays #968; the consume
            # appends rather than
            # double-lettering.
            geom = replace(geom, equally_spaced=True)
        continuous_feature = declared_continuous_feature_for(self, drawing)
        if continuous_feature:
            # Wave 213 leftover: the sheet rail
            # consumes continuous_feature= so
            # Y14.5 §2.7.5 letters CF
            # after the size. Overlay note
            # stays #975; the consume
            # appends rather than
            # double-lettering.
            geom = replace(geom, continuous_feature=True)
        between = declared_between_for(self, drawing)
        if between:
            # Wave 214 leftover: the sheet rail
            # consumes between= so
            # Y14.5 §3.3.19 letters ↔
            # after the size. Overlay note
            # stays #980; the consume
            # appends rather than
            # double-lettering.
            geom = replace(geom, between=True)
        pair = declared_between_extremities_for(self, drawing)
        if pair:
            # Wave 228 leftover: the sheet rail
            # consumes between_from /
            # between_to so Y14.5 §3.3.19
            # letters ↔ A/B. Overlay
            # extremities stay #1017.
            geom = replace(geom, between_extremities=True)
        all_around = declared_all_around_for(self, drawing)
        if all_around:
            # Wave 215 leftover: the sheet rail
            # consumes all_around= so
            # Y14.5 §3.3.17 letters ↻
            # after the size. Overlay note
            # stays #985; the consume
            # appends rather than
            # double-lettering.
            geom = replace(geom, all_around=True)
        all_over = declared_all_over_for(self, drawing)
        if all_over:
            # Wave 216 leftover: the sheet rail
            # consumes all_over= so
            # Y14.5 §3.3.18 letters ◎
            # after the size. Overlay note
            # stays #991; the consume
            # appends rather than
            # double-lettering.
            geom = replace(geom, all_over=True)
        from kenforma.drawing.annotation.units import dim_units_for, format_length
        # Y14.5 §1.7.5 count prefix: when the same diameter applies to
        # multiple identical features, the callout text reads
        # 'N× ⌀X.XXX' with one leader pointing at a representative
        # hole. ``count`` defaults to 1 (no prefix) so existing
        # single-hole callouts render unchanged. Dual-unit conversion
        # of the size (and its tolerance) is format_length; the
        # count sits outside that wrap.
        count_prefix = f'{self.count}× ' if self.count > 1 else ''
        value_text = format_length(
            display_value, tolerance, dim_units_for(drawing, self),
            prefix=prefix,
        )
        if count_prefix:
            value_text = f'{count_prefix}{value_text}'
        if thru:
            note = sheet_thru_note()
            if note not in value_text:
                value_text = f'{value_text.rstrip()}{note}'
        if envelope:
            note = sheet_envelope_note()
            if note not in value_text:
                value_text = f'{value_text.rstrip()}{note}'
        if free_state:
            note = sheet_free_state_note()
            if note not in value_text:
                value_text = f'{value_text.rstrip()}{note}'
        if projected:
            note = sheet_projected_note()
            if note not in value_text:
                value_text = f'{value_text.rstrip()}{note}'
        if independency:
            note = sheet_independency_note()
            if note not in value_text:
                value_text = f'{value_text.rstrip()}{note}'
        if unequally_disposed:
            note = sheet_unequally_disposed_note()
            if note not in value_text:
                value_text = f'{value_text.rstrip()}{note}'
            offset = declared_unequally_disposed_offset_for(
                self, drawing)
            if offset is not None:
                # Wave 222 leftover: Y14.5
                # letters the amount after
                # Ⓤ. Overlay offset stays
                # #1082; the consume
                # appends rather than
                # double-lettering.
                amount = sheet_unequally_disposed_offset_note(
                    offset, self.precision)
                if not value_text.endswith(amount):
                    value_text = f'{value_text.rstrip()}{amount}'
        if translation:
            note = sheet_translation_note()
            if note not in value_text:
                value_text = f'{value_text.rstrip()}{note}'
        if equally_spaced:
            note = sheet_equally_spaced_note()
            if note not in value_text:
                value_text = f'{value_text.rstrip()}{note}'
        if continuous_feature:
            note = sheet_continuous_feature_note()
            if note not in value_text:
                value_text = f'{value_text.rstrip()}{note}'
        if between:
            if pair:
                note = sheet_between_extremities_note(*pair)
            else:
                note = sheet_between_note()
            if note not in value_text:
                value_text = f'{value_text.rstrip()}{note}'
        if all_around:
            note = sheet_all_around_note()
            if note not in value_text:
                value_text = f'{value_text.rstrip()}{note}'
        if all_over:
            note = sheet_all_over_note()
            if note not in value_text:
                value_text = f'{value_text.rstrip()}{note}'
        if typical:
            note = sheet_typical_note()
            if note not in value_text:
                value_text = f'{value_text.rstrip()}{note}'
        return geom, value_text

    # ── Subclass hooks ──────────────────────────────────────────────────────

    def _displayed_value(self, radius_mm: float) -> tuple:
        """Return ``(displayed_value, value_for_tolerance)``.

        For RadialDimension: ``(radius, radius)``.
        For DiametralDimension: ``(2*radius, 2*radius)``.

        ``value_for_tolerance`` is passed to ``Tolerance.render_suffix``
        — for limit tolerances ("MIN/MAX"), the tolerance value is
        absolute, not relative, so the same scaling applies.
        """
        raise NotImplementedError

    def _prefix(self, backend_name: str) -> str:
        """Return the value prefix glyph for the given backend."""
        raise NotImplementedError


# ── RadialDimension ───────────────────────────────────────────────────────────

@dataclass
class RadialDimension(_CircularDimension):
    """Radius callout: ``R5.000 ±0.005``.

    Wave 236 leftover: shop-sheet consume of
    ``DimensionKind.RADIAL``. Same rim-leader
    furniture this class already draws; the
    rail now marks ``class="radial"`` so a
    sheet that drops the token is not a view
    of the declaration. Overlay circular
    leader stays #799; Mark as radial stays
    #1339. ``LinearDimension`` sheet
    consume is the Wave 239 leftover.
    Baseline stays ``1461e6ad``. Ordinate
    stays ``8e0d8d21``. Angular stays
    ``d7cf909c``. Hole stays ``a7636776``.
    Through-line stays ``cbbb972c``.
    ``DiametralDimension`` sheet consume is
    ``01eb40c1``. ``DiameterDimension``
    sheet consume is ``de6f6f25``.
    Chain stays ``c7960e67``. Origin stays
    ``c7f04d1c``. Between extremities stay
    ``716ac921``. Composite stays
    ``d6e8273b``. This leftover is the
    sheet consume, not a second table.
    The rail gained no field.

    Parameters
    ----------
    circle
        ``ViewCircle`` for the cylindrical / conical feature.
        Construct via ``view.circle(named_face)``.
    pos
        Sheet-mm point where the value text sits. The leader runs from
        ``pos`` toward the circle's centre, terminating with an
        arrowhead on the circle's edge.
    tolerance
        Tolerance specification. None → uses Drawing.default_tolerance
        at render time (flagged in the export-time audit warning).
    precision
        Decimal places in the displayed radius. Default 3.

    Use a RadialDimension for fillets, rounds, and any partial circle.
    Use a DiametralDimension for through-holes and full circles per
    Y14.5 §1.8.3.
    """

    def _displayed_value(self, radius_mm: float) -> tuple:
        return (radius_mm, radius_mm)

    def _prefix(self, backend_name: str) -> str:
        return glyph_for(RADIUS_PREFIX, backend_name)

    def _resolve(self, backend, drawing):
        geom, value_text = super()._resolve(backend, drawing)
        if geom is None:
            return None, None
        return replace(geom, radial=True), value_text


# ── DiametralDimension ────────────────────────────────────────────────────────

@dataclass
class DiametralDimension(_CircularDimension):
    """Diameter callout: ``⌀10.000 ±0.005``.

    Wave 237 leftover: shop-sheet consume of
    ``DimensionKind.DIAMETRAL``. Same rim-leader
    furniture this class already draws; the
    rail now marks ``class="diametral"`` so a
    sheet that drops the token is not a view
    of the declaration. Overlay circular
    leader stays #799; Mark as diametral form
    stays #1348. ``LinearDimension`` sheet
    consume is the Wave 239 leftover.
    Radial stays ``1ccc3f73``.
    Baseline stays ``1461e6ad``. Ordinate
    stays ``8e0d8d21``. Angular stays
    ``d7cf909c``. Hole stays ``a7636776``.
    Through-line stays ``cbbb972c``.
    ``RadialDimension`` stays the #799
    rim-leader radius. ``DiameterDimension``
    sheet consume is ``de6f6f25``.
    Chain stays ``c7960e67``. Origin stays
    ``c7f04d1c``. Between extremities stay
    ``716ac921``. Composite stays
    ``d6e8273b``. This leftover is the
    sheet consume, not a second table.
    The rail gained no field.

    Same shape as ``RadialDimension`` but displays the diameter
    (``2 × radius``) and uses the ``⌀`` prefix.

    Parameters
    ----------
    circle, pos, tolerance, precision
        Same as ``RadialDimension``.

    Use a DiametralDimension for through-holes, bores, and any full
    circular feature. Use ``RadialDimension`` for fillets, rounds, and
    partial circles per Y14.5 §1.8.3.
    """

    def _displayed_value(self, radius_mm: float) -> tuple:
        diameter = 2.0 * radius_mm
        return (diameter, diameter)

    def _prefix(self, backend_name: str) -> str:
        return glyph_for(DIAMETER_SYMBOL, backend_name)

    def _resolve(self, backend, drawing):
        geom, value_text = super()._resolve(backend, drawing)
        if geom is None:
            return None, None
        return replace(geom, diametral=True), value_text


@dataclass
class ThroughLineDimension(DiametralDimension):
    """Y14.5 §1.8.2 through-line diameter — opposite-rim arrows.

    Wave 231 leftover: shop-sheet consume of
    ``DimensionKind.DIAMETER`` on a circle
    (the ``DiametralDimension`` through-line
    B-followup). Same circular furniture as
    ``DiametralDimension``; the rail is the
    through-axis line with inward arrows on
    both rims, not the rim leader.
    Overlay through-line stays #815; Mark as
    through-line diameter stays #1319.
    Leader-form ``DiametralDimension`` stays
    ``DIAMETRAL``. ``LinearDimension``
    sheet consume is the Wave 239 leftover.
    ``DiameterDimension`` sheet consume
    is ``de6f6f25``.
    Chain stays ``c7960e67``. Origin stays
    ``c7f04d1c``. Between extremities stay
    ``716ac921``. Composite stays
    ``d6e8273b``. This leftover is the
    sheet consume, not a second table.
    The rail gained no field.
    """

    def _resolve(self, backend, drawing):
        geom, value_text = super()._resolve(backend, drawing)
        if geom is None:
            return None, None
        return replace(geom, through_line=True, diametral=False), value_text


# ── Leader geometry ───────────────────────────────────────────────────────────

@dataclass(frozen=True)
class _LeaderGeometry:
    """Geometry for a single-leader circular dimension."""
    centre:        tuple    # sheet (cx, cy)
    radius:        float    # sheet mm
    arrow_tip:     tuple    # on the circle edge, pointing toward centre
    leader_start:  tuple    # the same as arrow_tip — leader runs outward from here
    leader_end:    tuple    # outer end of the shoulder; text anchors just past it
    text_pos:      tuple    # explicit user-provided text position
    u_inward:      tuple    # unit vector from the tip toward the centre
    u_perp:        tuple    # perpendicular (for arrowhead base)
    # Inner end of the horizontal shoulder. Empty on a through-line,
    # which does not land a note.
    bend: tuple = ()
    # Wave 200 leftover: sheet circular consume
    # of spherical=. Overlay S⌀ / SR stays #894.
    spherical: bool = False
    # Wave 201 leftover: sheet circular consume
    # of controlled_radius=. Overlay CR
    # stays #899.
    controlled_radius: bool = False
    # Wave 204 leftover: sheet circular consume
    # of counterbore=. Overlay ⌴
    # stays #918.
    counterbore: bool = False
    # Wave 205 leftover: sheet circular consume
    # of countersink=. Overlay ⌵
    # stays #920.
    countersink: bool = False
    # Wave 206 leftover: sheet circular consume
    # of spotface=. Overlay SF
    # stays #932.
    spotface: bool = False
    # Wave 207 leftover: sheet circular consume
    # of taper=. Overlay ⌲
    # stays #937.
    taper: bool = False
    # Wave 210 leftover: sheet circular consume
    # of thru=. Overlay THRU
    # stays #955.
    thru: bool = False
    # Wave 211 leftover: sheet circular consume
    # of typical=. Overlay TYP
    # stays #961.
    typical: bool = False
    # Wave 212 leftover: sheet circular consume
    # of equally_spaced=. Overlay EQ SP
    # stays #968.
    equally_spaced: bool = False
    # Wave 213 leftover: sheet circular consume
    # of continuous_feature=. Overlay CF
    # stays #975.
    continuous_feature: bool = False
    # Wave 214 leftover: sheet circular consume
    # of between=. Overlay ↔
    # stays #980.
    between: bool = False
    # Wave 228 leftover: sheet circular consume
    # of between_from / between_to.
    # Overlay ↔ A/B stays #1017.
    between_extremities: bool = False
    # Wave 215 leftover: sheet circular consume
    # of all_around=. Overlay ↻
    # stays #985.
    all_around: bool = False
    # Wave 216 leftover: sheet circular consume
    # of all_over=. Overlay ◎
    # stays #991.
    all_over: bool = False
    # Wave 217 leftover: sheet circular consume
    # of envelope=. Overlay Ⓔ
    # stays #1038.
    envelope: bool = False
    # Wave 218 leftover: sheet circular consume
    # of free_state=. Overlay Ⓕ
    # stays #1046.
    free_state: bool = False
    # Wave 219 leftover: sheet circular consume
    # of projected=. Overlay Ⓟ
    # stays #1052.
    projected: bool = False
    # Wave 220 leftover: sheet circular consume
    # of independency=. Overlay Ⓘ
    # stays #1057.
    independency: bool = False
    # Wave 221 leftover: sheet circular consume
    # of unequally_disposed=. Overlay Ⓤ
    # stays #1076.
    unequally_disposed: bool = False
    # Wave 222 leftover: sheet circular consume
    # of unequally_disposed_offset=. Overlay
    # amount after Ⓤ stays #1082.
    unequally_disposed_offset: bool = False
    # Wave 223 leftover: sheet circular consume
    # of translation=. Overlay ▶
    # stays #1081.
    translation: bool = False
    # Wave 231 leftover: sheet ThroughLineDimension
    # consume of DimensionKind.DIAMETER on a
    # circle. Overlay through-line stays #815.
    through_line: bool = False
    # Wave 232 leftover: sheet HoleCallout
    # consume of DimensionKind.HOLE. Overlay
    # hole-callout stack stays #808.
    hole: bool = False
    # Wave 236 leftover: sheet RadialDimension
    # consume of DimensionKind.RADIAL. Overlay
    # circular leader stays #799.
    radial: bool = False
    # Wave 237 leftover: sheet DiametralDimension
    # consume of DimensionKind.DIAMETRAL. Overlay
    # circular leader stays #799.
    diametral: bool = False


def _through_line_rims(geom: _LeaderGeometry) -> tuple:
    """Opposite rims (far, near) of a through-line diameter.

    Near is the rim toward ``pos``; far is the opposite rim
    through the centre — the same pair overlay
    ``through_line_ends_mm`` already names.
    """
    cx, cy = geom.centre
    nx, ny = geom.arrow_tip
    return (2.0 * cx - nx, 2.0 * cy - ny), (nx, ny)


#: Horizontal landing at the note, sheet millimetres. Short enough
#: that a callout parked beside a hole does not grow a second leader,
#: long enough that the shoulder is a segment and not a kink.
LEADER_SHOULDER_MM = 6.0


def _compute_leader_geometry(
    centre: tuple,
    radius: float,
    text_pos: tuple,
) -> Optional[_LeaderGeometry]:
    """Leader from a note to a circle: shoulder, then the rim.

    The note keeps a horizontal shoulder. From the shoulder's inner
    end the inclined run goes toward the centre and stops on the
    circumference. The arrowhead tip is that point; the body sits
    outside the circle, along the run, pointing at the centre.

    Returns None if ``text_pos`` coincides with the centre — direction
    is undefined in that case, and we skip rendering rather than
    arbitrarily picking a direction.
    """
    from kenforma.drawing.backend._styles import DIM_ARROWHEAD_LENGTH

    cx, cy = centre
    tx, ty = text_pos
    if math.hypot(tx - cx, ty - cy) < 1e-6:
        return None

    # +1 when the note sits to the right of the centre. A note on
    # the centre's vertical lands to the right, same as a leader
    # that has no horizontal preference yet.
    side = 1.0 if tx >= cx else -1.0
    # The arrow body needs room outside the circle. The bend stays
    # at least that far out, on the note's side, at the note's height
    # when a horizontal landing can still clear the head.
    clearance = float(radius) + DIM_ARROWHEAD_LENGTH
    rise = ty - cy
    if abs(rise) < clearance:
        reach = math.sqrt(max(clearance * clearance - rise * rise, 0.0))
    else:
        reach = 0.0
    limit_x = cx + side * reach
    bend_x = tx - side * LEADER_SHOULDER_MM
    if side > 0.0:
        bend_x = max(bend_x, limit_x)
    else:
        bend_x = min(bend_x, limit_x)
    bend = (bend_x, ty)

    dx = bend_x - cx
    dy = ty - cy
    dist = math.hypot(dx, dy)
    if dist < 1e-6:
        return None
    # Outward: centre → bend. The tip is this direction at the radius,
    # so the run toward the centre stops on the circumference.
    ux_out, uy_out = dx / dist, dy / dist
    ux_in, uy_in = -ux_out, -uy_out
    nx, ny = -uy_in, ux_in

    arrow_tip = (cx + float(radius) * ux_out, cy + float(radius) * uy_out)
    # Shoulder outer end. The authored note is the landing when it
    # sits outside the bend; a note inside the clearance is parked
    # one shoulder past the bend so the landing stays horizontal.
    outer_x = bend_x + side * LEADER_SHOULDER_MM
    if side > 0.0:
        outer_x = max(outer_x, tx)
    else:
        outer_x = min(outer_x, tx)
    leader_end = (outer_x, ty)

    return _LeaderGeometry(
        centre=centre,
        radius=radius,
        arrow_tip=arrow_tip,
        leader_start=arrow_tip,
        leader_end=leader_end,
        text_pos=text_pos,
        u_inward=(ux_in, uy_in),
        u_perp=(nx, ny),
        bend=bend,
    )


def _leader_runs(geom: _LeaderGeometry) -> tuple:
    """Inclined run to the rim, then the horizontal shoulder.

    A through-line has no bend. Callers that still ask get the
    straight tip-to-text run.
    """
    bend = geom.bend if geom.bend else geom.leader_end
    runs = [(geom.arrow_tip, bend)]
    if (abs(bend[0] - geom.leader_end[0]) > 1e-6
            or abs(bend[1] - geom.leader_end[1]) > 1e-6):
        runs.append((bend, geom.leader_end))
    return tuple(runs)


def _leader_head_shaft(geom: _LeaderGeometry) -> tuple:
    """Tip-to-base direction for a rim leader.

    Opposite of ``u_inward``: the body lies outside the circle and
    the head points at the centre. Through-line heads keep
    ``u_inward`` itself.
    """
    return (-geom.u_inward[0], -geom.u_inward[1])


def _note_anchor(geom: _LeaderGeometry) -> tuple:
    """``(x, y, anchor)`` for the horizontal note past the shoulder."""
    from kenforma.drawing.backend._styles import DIM_TEXT_GAP

    bend = geom.bend if geom.bend else geom.leader_end
    ex, ey = geom.leader_end
    if abs(ex - bend[0]) < 1e-6 and abs(ey - bend[1]) < 1e-6:
        ux = -geom.u_inward[0]
        uy = -geom.u_inward[1]
        return (
            geom.text_pos[0] + DIM_TEXT_GAP * ux,
            geom.text_pos[1] + DIM_TEXT_GAP * uy,
            'start' if ux >= 0.0 else 'end',
        )
    side = 1.0 if ex >= bend[0] else -1.0
    return (
        ex + side * DIM_TEXT_GAP,
        ey,
        'start' if side >= 0.0 else 'end',
    )


# ── SVG emission ──────────────────────────────────────────────────────────────

def _emit_circular_dimension_svg(
    backend: 'SVGBackend',
    geom: _LeaderGeometry,
    text: str,
) -> None:
    """Emit SVG for the leader + arrowhead + text of a circular dimension."""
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
    # Reuse the same line / arrowhead emitters as LinearDimension.
    from kenforma.drawing.annotation.dimension import _line_svg, _arrowhead_svg

    stroke = DIMENSION_LINE_STYLE['stroke']
    sw     = fmt(DIMENSION_LINE_STYLE['stroke_width'])

    extras = []
    if geom.spherical:
        extras.append('spherical')
    if geom.controlled_radius:
        extras.append('controlled-radius')
    if geom.counterbore:
        extras.append('counterbore')
    if geom.countersink:
        extras.append('countersink')
    if geom.spotface:
        extras.append('spotface')
    if geom.taper:
        extras.append('taper')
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
    if geom.through_line:
        extras.append('through-line')
    if geom.hole:
        extras.append('hole')
    if geom.radial:
        extras.append('radial')
    if geom.diametral:
        extras.append('diametral')
    kind = f' {" ".join(extras)}' if extras else ''
    backend.emit_line(
        f'    <g class="circular-dimension{kind}" '
        f'stroke="{stroke}" stroke-width="{sw}" fill="none">'
    )

    # Wave 231 leftover: through-line is the opposite-rim
    # span, not the rim leader. Overlay through-line
    # stays #815.
    # Wave 236 leftover: radial is the rim-leader
    # radius, not the diametral rim leader.
    # Wave 237 leftover: diametral is the
    # rim-leader diameter, not the through-line
    # span and not the two-wall section.
    # Overlay circular leader stays #799.
    if geom.through_line:
        far, near = _through_line_rims(geom)
        backend.emit_line(_line_svg(far, near))
        ux, uy = geom.u_inward
        backend.emit_line(_arrowhead_svg(
            tip=near,
            u_inward=geom.u_inward,
            u_perp=geom.u_perp,
            length=DIM_ARROWHEAD_LENGTH,
            half_width=DIM_ARROWHEAD_HALF_WIDTH,
            fill=ARROWHEAD_FILL,
        ))
        backend.emit_line(_arrowhead_svg(
            tip=far,
            u_inward=(-ux, -uy),
            u_perp=geom.u_perp,
            length=DIM_ARROWHEAD_LENGTH,
            half_width=DIM_ARROWHEAD_HALF_WIDTH,
            fill=ARROWHEAD_FILL,
        ))
    else:
        # Inclined run toward the centre, stopping on the circle, then
        # the horizontal shoulder at the note.
        for start, end in _leader_runs(geom):
            backend.emit_line(_line_svg(start, end))

        # Tip on the circumference. The body extends outward along the
        # leader, so the head points at the centre and does not enter it.
        shaft = _leader_head_shaft(geom)
        backend.emit_line(_arrowhead_svg(
            tip=geom.arrow_tip,
            u_inward=shaft,
            u_perp=geom.u_perp,
            length=DIM_ARROWHEAD_LENGTH,
            half_width=DIM_ARROWHEAD_HALF_WIDTH,
            fill=ARROWHEAD_FILL,
        ))

    # Text sits just past the shoulder, and it stays horizontal
    # (Y14.5 §1.8.4: radial / diametral text is always horizontal).
    text_x, text_y, text_anchor = _note_anchor(geom)

    backend.emit_line(
        f'      <g transform="translate({fmt(text_x)},{fmt(text_y)}) '
        f'scale(1,-1)" stroke="none" fill="black">'
    )
    backend.emit_line(
        f'        <text x="0" y="0" '
        f'font-family="DejaVu Sans, Helvetica, Arial, Liberation Sans, sans-serif" font-size="{svg_font_size(dim_text_height(backend))}" '
        f'text-anchor="{text_anchor}">{_xml_escape(text)}</text>'
    )
    backend.emit_line('      </g>')

    backend.emit_line('    </g>')


def _emit_circular_dimension_pdf(backend, geom, text):
    """PDF parallel to ``_emit_circular_dimension_svg`` — leader line,
    arrowhead on circle edge, horizontal value text past the leader."""
    from kenforma.drawing.backend._styles import (
        DIM_ARROWHEAD_LENGTH,
        DIM_ARROWHEAD_HALF_WIDTH,
        dim_text_height,
    )
    from kenforma.drawing.annotation._pdf_helpers import (
        pdf_draw_line,
        pdf_draw_arrowhead,
        pdf_draw_text,
        pdf_setup_dimension_style,
    )

    c = backend._canvas
    c.saveState()
    pdf_setup_dimension_style(c)

    if geom.through_line:
        far, near = _through_line_rims(geom)
        pdf_draw_line(c, far, near)
        ux, uy = geom.u_inward
        pdf_draw_arrowhead(
            c, tip=near,
            u_inward=geom.u_inward, u_perp=geom.u_perp,
            length=DIM_ARROWHEAD_LENGTH,
            half_width=DIM_ARROWHEAD_HALF_WIDTH,
        )
        pdf_draw_arrowhead(
            c, tip=far,
            u_inward=(-ux, -uy), u_perp=geom.u_perp,
            length=DIM_ARROWHEAD_LENGTH,
            half_width=DIM_ARROWHEAD_HALF_WIDTH,
        )
    else:
        for start, end in _leader_runs(geom):
            pdf_draw_line(c, start, end)
        shaft = _leader_head_shaft(geom)
        pdf_draw_arrowhead(
            c, tip=geom.arrow_tip,
            u_inward=shaft, u_perp=geom.u_perp,
            length=DIM_ARROWHEAD_LENGTH,
            half_width=DIM_ARROWHEAD_HALF_WIDTH,
        )

    text_x, text_y, anchor = _note_anchor(geom)
    pdf_draw_text(c, text_x, text_y, text,
                  size=dim_text_height(backend), anchor=anchor)

    c.restoreState()


def _emit_circular_dimension_latex(backend, geom, text):
    """TikZ parallel to ``_emit_circular_dimension_pdf``.

    No white background under the value here, unlike a linear
    dimension: a radial or diametral callout's text sits past the end
    of its leader rather than on top of it (Y14.5 §1.8.4 keeps the text
    horizontal and clear of the line), so there is nothing to break.
    """
    from kenforma.drawing.annotation._latex_helpers import (
        tex_draw_arrowhead, tex_draw_line, tex_draw_text,
    )
    from kenforma.drawing.backend._styles import (
        DIM_ARROWHEAD_HALF_WIDTH,
        DIM_ARROWHEAD_LENGTH,
        dim_text_height,
    )

    if geom.through_line:
        far, near = _through_line_rims(geom)
        tex_draw_line(backend, far, near)
        ux, uy = geom.u_inward
        tex_draw_arrowhead(
            backend, tip=near,
            u_inward=geom.u_inward, u_perp=geom.u_perp,
            length=DIM_ARROWHEAD_LENGTH,
            half_width=DIM_ARROWHEAD_HALF_WIDTH,
        )
        tex_draw_arrowhead(
            backend, tip=far,
            u_inward=(-ux, -uy), u_perp=geom.u_perp,
            length=DIM_ARROWHEAD_LENGTH,
            half_width=DIM_ARROWHEAD_HALF_WIDTH,
        )
    else:
        for start, end in _leader_runs(geom):
            tex_draw_line(backend, start, end)
        shaft = _leader_head_shaft(geom)
        tex_draw_arrowhead(
            backend, tip=geom.arrow_tip,
            u_inward=shaft, u_perp=geom.u_perp,
            length=DIM_ARROWHEAD_LENGTH,
            half_width=DIM_ARROWHEAD_HALF_WIDTH,
        )

    text_x, text_y, anchor = _note_anchor(geom)
    tex_draw_text(
        backend, text_x, text_y, text,
        size=dim_text_height(backend),
        anchor=anchor,
    )


def _emit_circular_dimension_dxf(backend, geom, text):
    """R12 parallel to ``_emit_circular_dimension_pdf`` — leader line,
    arrowhead on the circle edge, horizontal value past the leader."""
    from kenforma.drawing.annotation._dxf_helpers import (
        dxf_draw_arrowhead, dxf_draw_line, dxf_draw_text,
    )
    from kenforma.drawing.backend._styles import (
        DIM_ARROWHEAD_HALF_WIDTH, DIM_ARROWHEAD_LENGTH,
        dim_text_height,
    )

    if geom.through_line:
        far, near = _through_line_rims(geom)
        dxf_draw_line(backend, far, near)
        ux, uy = geom.u_inward
        dxf_draw_arrowhead(
            backend, tip=near,
            u_inward=geom.u_inward, u_perp=geom.u_perp,
            length=DIM_ARROWHEAD_LENGTH, half_width=DIM_ARROWHEAD_HALF_WIDTH,
        )
        dxf_draw_arrowhead(
            backend, tip=far,
            u_inward=(-ux, -uy), u_perp=geom.u_perp,
            length=DIM_ARROWHEAD_LENGTH, half_width=DIM_ARROWHEAD_HALF_WIDTH,
        )
    else:
        for start, end in _leader_runs(geom):
            dxf_draw_line(backend, start, end)
        shaft = _leader_head_shaft(geom)
        dxf_draw_arrowhead(
            backend, tip=geom.arrow_tip,
            u_inward=shaft, u_perp=geom.u_perp,
            length=DIM_ARROWHEAD_LENGTH, half_width=DIM_ARROWHEAD_HALF_WIDTH,
        )

    text_x, text_y, anchor = _note_anchor(geom)
    dxf_draw_text(backend, text_x, text_y, text,
                  size=dim_text_height(backend),
                  anchor=anchor)
