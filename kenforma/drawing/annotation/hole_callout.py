"""
kenforma.drawing.annotation.hole_callout
========================================
``HoleCallout`` — the first drawing slice after ``Part.hole`` (#645).

A hole wizard feature already knows its type, size and thread. The
sheet's job is to print that, not to re-measure a cylinder and guess.
``DiametralDimension`` stays the right annotation for a plain
``cut_extrude`` whose only fact is a radius; this one refuses unless
the feature carries ``hole_kind``.

Form (first slice)
------------------
One leader, same geometry as ``DiametralDimension``, with Y14.5-style
stacked text on a single line:

  simple through     ``⌀9 THRU``
  simple blind       ``⌀6.6 ↧ 6``
  tapped through     ``M8 THRU``
  tapped LH through  ``M8 LH THRU``
  counterbore        ``⌀9 THRU ⌴ ⌀14 ↧ 8.6``
  countersink        ``⌀9 THRU ⌵ ⌀16 × 90°``
  spotface           ``⌀9 THRU ⌴ SF ⌀14 ↧ 3.2``
  taper              ``⌲⌀9 THRU``

Left-hand threads add the Y14.6 letters ``LH`` after
the thread spec when Kernel stamped ``thread_hand='left'``
(or ``hand='left'``). Right-hand is the default and is
omitted — existing RH callouts stay ``M8 THRU``.

The leader sits on the bore wall (``{name}.wall``, else ``.bore``).
Both names own the same cylinder (``alongside``); HLR's invert used
to keep only the name that sorts first (``.bore`` < ``.wall``), which
made a top-view callout on ``.wall`` look like an unbound face.
``face_to_occ_face`` now records every assigned name. No Hole Wizard
UI, no stacked tspans, no cosmetic thread helix — those are later
slices. Countersink angle comes from the same metadata the viewport
uses for the 82°/90° cone.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Optional, TYPE_CHECKING

from kenforma.drawing._abc import Annotation
from kenforma.drawing.annotation._symbols import (
    CONICAL_TAPER_SYMBOL,
    COUNTERBORE_SYMBOL,
    COUNTERSINK_SYMBOL,
    DEGREE_SYMBOL,
    DEPTH_SYMBOL,
    DIAMETER_SYMBOL,
    LH_TEXT,
    SPOTFACE_SYMBOL,
    THRU_TEXT,
    TIMES_SYMBOL,
    glyph_for,
)
from kenforma.drawing.annotation.radial import (
    _compute_leader_geometry,
    _emit_circular_dimension_dxf,
    _emit_circular_dimension_latex,
    _emit_circular_dimension_pdf,
    _emit_circular_dimension_svg,
)

if TYPE_CHECKING:
    from kenforma.drawing.document import Drawing
    from kenforma.drawing.view.orthographic import OrthographicView, ViewCircle
    from kenforma.part import FeatureNode, Part


_MM_PER_M = 1000.0

# Kernel stamps ``thread_hand='left'|'right'`` beside ``thread_spec``.
# ``hand=`` is the feature-param alias. Right-hand is Y14.6 default.
_LEFT_HAND_TOKENS = frozenset({'left', 'lh'})


# ── Public formatter ──────────────────────────────────────────────────────────

def format_hole_callout(
    params: dict,
    *,
    backend: str = 'svg',
    units: str = 'mm',
    precision: Optional[int] = None,
    count: int = 1,
    dim_units=None,
) -> str:
    """Render ``Part.hole`` wizard params as one Y14.5 callout line.

    ``params`` is ``FeatureNode.params`` (or a dict with the same
    keys). Refuses when ``hole_kind`` is missing — that is the stamp
    #645 put on the feature, and inventing a callout from a bare
    cylinder is ``DiametralDimension``'s job. A tapped callout
    whose Kernel stamp is ``thread_hand='left'`` (or ``hand='left'``)
    letters Y14.6 ``LH`` after the thread spec; right-hand omits it.
    """
    if not isinstance(params, dict):
        raise TypeError(
            f'format_hole_callout expects a params dict, got '
            f'{type(params).__name__}'
        )
    kind = params.get('hole_kind')
    if not kind:
        raise ValueError(
            'HoleCallout needs Part.hole wizard metadata (hole_kind). '
            'A plain cut_extrude is a DiametralDimension.'
        )
    if units not in ('mm', 'inch'):
        raise ValueError(
            f"HoleCallout units must be 'mm' or 'inch', got {units!r}."
        )
    if count < 1:
        raise ValueError(f'HoleCallout count must be >= 1, got {count}.')
    if dim_units is not None:
        from kenforma.drawing.annotation.units import DimUnits, _join_dual
        if not isinstance(dim_units, DimUnits):
            raise TypeError(
                f'format_hole_callout dim_units must be DimUnits, got '
                f'{type(dim_units).__name__}.'
            )
        convert = (
            dim_units.secondary
            or dim_units.primary == 'inch'
            or dim_units.primary_precision is not None
            or dim_units.secondary_precision is not None
        )
        if convert:
            primary = dim_units.primary
            primary_prec = dim_units.primary_precision
            if primary_prec is None:
                primary_prec = 4 if primary == 'inch' else 3
            if precision is not None:
                primary_prec = precision
            primary_text = format_hole_callout(
                params, backend=backend, units=primary,
                precision=primary_prec, count=count, dim_units=None,
            )
            secondary = dim_units.secondary
            if secondary is None or secondary == primary:
                return primary_text
            secondary_prec = dim_units.secondary_precision
            if secondary_prec is None:
                secondary_prec = 4 if secondary == 'inch' else 3
            secondary_text = format_hole_callout(
                params, backend=backend, units=secondary,
                precision=secondary_prec, count=count, dim_units=None,
            )
            return _join_dual(
                primary_text, secondary_text, dim_units.secondary_style)
    if precision is None:
        precision = 3 if units == 'inch' else 1
    if precision < 0:
        raise ValueError(
            f'HoleCallout precision must be >= 0, got {precision}.'
        )

    dia = glyph_for(DIAMETER_SYMBOL, backend)
    thru = glyph_for(THRU_TEXT, backend)
    depth_g = glyph_for(DEPTH_SYMBOL, backend)
    times = glyph_for(TIMES_SYMBOL, backend)
    deg = glyph_for(DEGREE_SYMBOL, backend)
    cbore = glyph_for(COUNTERBORE_SYMBOL, backend)
    csink = glyph_for(COUNTERSINK_SYMBOL, backend)
    spot = glyph_for(SPOTFACE_SYMBOL, backend)
    taper = glyph_for(CONICAL_TAPER_SYMBOL, backend)
    lh = glyph_for(LH_TEXT, backend)

    through = bool(params.get('hole_through'))
    end = thru if through else (
        f'{depth_g} {_fmt_len(params.get("hole_depth_si"), units, precision, field="hole_depth_si")}'
    )

    if kind == 'tapped':
        spec = params.get('thread_spec') or params.get('hole_size')
        if not spec:
            raise ValueError(
                'A tapped HoleCallout needs thread_spec (or hole_size) '
                'on the feature params.'
            )
        # Y14.6: LH follows the thread designation. Right-hand
        # is the default and is omitted. Kernel stamps
        # thread_hand alongside thread_spec; do not double-letter
        # a spec that already carries the mark.
        if thread_is_left_hand(params) and not _spec_already_letters_lh(spec, lh):
            spec = f'{spec} {lh}'
        body = f'{spec} {end}'
    else:
        bore = _fmt_len(
            params.get('hole_diameter_si'), units, precision,
            field='hole_diameter_si',
        )
        body = f'{dia}{bore} {end}'
        if kind == 'counterbore':
            body += (
                f' {cbore} {dia}'
                f'{_fmt_len(params.get("hole_counterbore_dia_si"), units, precision, field="hole_counterbore_dia_si")}'
                f' {depth_g} '
                f'{_fmt_len(params.get("hole_counterbore_depth_si"), units, precision, field="hole_counterbore_depth_si")}'
            )
        elif kind == 'countersink':
            angle = params.get('hole_countersink_angle_deg')
            if angle is None:
                raise ValueError(
                    'A countersink HoleCallout needs '
                    'hole_countersink_angle_deg on the feature params.'
                )
            body += (
                f' {csink} {dia}'
                f'{_fmt_len(params.get("hole_countersink_dia_si"), units, precision, field="hole_countersink_dia_si")}'
                f' {times} {_fmt_angle(angle)}{deg}'
            )
        elif kind == 'spotface':
            # Y14.5 hole-callout SF: the counterbore mark plus
            # the letters SF (no dedicated Unicode glyph).
            # Pocket size accepts the spotface stamps or the
            # counterbore fields a shallow face reuses.
            sf_dia_field = 'hole_spotface_dia_si'
            sf_dia = params.get(sf_dia_field)
            if sf_dia is None:
                sf_dia_field = 'hole_counterbore_dia_si'
                sf_dia = params.get(sf_dia_field)
            sf_depth_field = 'hole_spotface_depth_si'
            sf_depth = params.get(sf_depth_field)
            if sf_depth is None:
                sf_depth_field = 'hole_counterbore_depth_si'
                sf_depth = params.get(sf_depth_field)
            body += (
                f' {cbore} {spot} {dia}'
                f'{_fmt_len(sf_dia, units, precision, field=sf_dia_field)}'
                f' {depth_g} '
                f'{_fmt_len(sf_depth, units, precision, field=sf_depth_field)}'
            )
        elif kind == 'taper':
            # Y14.5 §2.13 conical taper: the mark sits
            # before the diameter (same as the 3D prefix
            # ``taper=True`` letters). Not a Hole Wizard
            # cut — wizard metadata may still stamp this
            # kind so the #808 consume shares the glyph.
            body = f'{taper}{dia}{bore} {end}'
        elif kind not in ('simple',):
            raise ValueError(
                f'Unknown hole_kind {kind!r}. Part.hole stamps simple / '
                f'tapped / counterbore / countersink / spotface / taper.'
            )

    prefix = f'{count}{times} ' if count > 1 else ''
    return f'{prefix}{body}'


def thread_is_left_hand(params: dict) -> bool:
    """True when Kernel stamped a left-hand thread.

    Reads ``thread_hand`` (the stamp) or ``hand`` (the feature
    param). ``left_handed=True`` is the boolean alias the Kernel
    first slice also accepts. Right-hand / missing / unknown is
    False — Y14.6 omits the letters.
    """
    raw = params.get('thread_hand')
    if raw is None:
        raw = params.get('hand')
    if raw is True:
        return True
    if raw is False:
        return False
    if raw is not None:
        return str(raw).strip().lower() in _LEFT_HAND_TOKENS
    return params.get('left_handed') is True


def _spec_already_letters_lh(spec, lh: str) -> bool:
    """True when the thread spec already carries the Y14.6 mark."""
    token = str(spec).strip().upper()
    mark = lh.strip().upper()
    return token.endswith(f' {mark}') or token.endswith(f'-{mark}')


def _fmt_len(si_m, units: str, precision: int, *, field: str) -> str:
    """ASME Y14.5-2018 §1.6 length text. ``precision`` rounds first.

    A hole diameter or depth is never zero or negative. ``field``
    is the params key, so the error can name it.

    Millimetres (ISO-unit sheets letter in mm too): drop trailing
    zeros and a bare decimal point, so a whole number is ``9`` and
    a non-whole value ends on its last significant digit (``6.6``).
    A value under 1 keeps its leading zero (``0.5``).

    Inches: keep the configured decimal places, so a whole inch
    stays ``1.000``. A value under 1 drops the leading zero
    (``.562``). The ``-0.`` strip stays for a formatter that
    letters a signed value; a hole length never reaches it.

    A positive length that rounds to zero at ``precision`` (under
    0.05 mm at 1 place, under .0005 in at 3) keeps two significant
    digits instead (``0.04``, ``.00040``); every other value is
    unchanged.

    The decimal marker stays a point. No tolerance is appended.
    """
    if si_m is None:
        raise ValueError(
            'HoleCallout is missing a length field (diameter or depth) '
            'on the hole feature params.'
        )
    length = float(si_m)
    if length <= 0:
        raise ValueError(
            f'HoleCallout {field} must be greater than zero, '
            f'got {si_m!r}.'
        )
    from kenforma.drawing.annotation.units import mm_to_unit
    value = mm_to_unit(length * _MM_PER_M, units)
    text = f'{value:.{precision}f}'
    if float(text) == 0.0:
        # A real size that rounds to zero would letter ``0`` / ``.000``.
        # Keep two significant digits instead; only this case changes.
        places = max(precision, 1 - math.floor(math.log10(value)))
        text = f'{value:.{places}f}'
    if units == 'inch':
        if text.startswith('-0.'):
            return '-' + text[2:]
        if text.startswith('0.'):
            return text[1:]
        return text
    if '.' in text:
        text = text.rstrip('0').rstrip('.')
    return text


def _fmt_angle(deg: float) -> str:
    angle = float(deg)
    if abs(angle - round(angle)) < 1e-9:
        return f'{int(round(angle))}'
    return f'{angle:g}'


# ── Feature / face lookup ─────────────────────────────────────────────────────

def hole_feature(part: 'Part', name: str) -> 'FeatureNode':
    """``part.get_feature(name)`` that refuses a miss or a non-hole."""
    from kenforma.part.feature_names import (
        AmbiguousFeatureName, ambiguous_name_message,
    )
    try:
        node = part.get_feature(name)
    except AmbiguousFeatureName as exc:
        raise ValueError(
            f'HoleCallout: {ambiguous_name_message(exc)}'
        ) from exc
    if node is None:
        raise ValueError(
            f'HoleCallout: no feature named {name!r} on {part.name!r}.'
        )
    if not (node.params or {}).get('hole_kind'):
        raise ValueError(
            f'HoleCallout: {name!r} has no hole_kind. Part.hole stamps '
            f'that; a plain {node.kind} is a DiametralDimension.'
        )
    return node


def hole_bore_face(part: 'Part', feature_name: str):
    """The cylindrical wall the leader lands on.

    ``{name}.wall`` is the geometric name ``cut_extrude`` / ``thread_hole``
    already emit. ``{name}.bore`` is the role #645 / the standards
    helpers sit alongside it. Wall first so an existing ``.kendraw``
    that already binds ``.wall`` keeps doing so. The two names share
    one OCC face; looking up either has to resolve.
    """
    for suffix in ('.wall', '.bore'):
        ident = f'{feature_name}{suffix}'
        if part.has_named_face(ident):
            return part.named_face(ident)
    raise ValueError(
        f'HoleCallout cannot find a bore wall for {feature_name!r}. '
        f'Tried {feature_name}.wall and {feature_name}.bore.'
    )


# ── Annotation ────────────────────────────────────────────────────────────────

@dataclass
class HoleCallout(Annotation):
    """Leader callout that prints ``Part.hole`` type / size / thread.

    Wave 232 leftover: shop-sheet consume of
    ``DimensionKind.HOLE``. Same circular
    furniture as ``DiametralDimension``; the
    letters are the wizard
    ``format_hole_callout`` stack, not a ±
    band. Overlay hole-callout stays #808;
    Mark as hole callout stays #1325.
    Leader-form ``DiametralDimension`` stays
    ``DIAMETRAL``. ``ThroughLineDimension``
    stays the opposite-rim ``DIAMETER``
    span. Through-line stays ``cbbb972c``.
    Chain stays ``c7960e67``. Origin stays
    ``c7f04d1c``. Between extremities stay
    ``716ac921``. Composite stays
    ``d6e8273b``. This leftover is the
    sheet consume, not a second table.
    The rail gained no field.

    A left-hand Kernel stamp (``thread_hand='left'`` or ``hand='left'``)
    adds the Y14.6 letters ``LH`` after the thread spec. Right-hand
    is the default and is omitted.

    Parameters
    ----------
    circle
        ``ViewCircle`` for the bore wall. Construct via
        ``view.circle(part.named_face('Clearance.wall'))``, or use
        :meth:`of` which finds the wall.
    feature
        The hole ``FeatureNode``, its name (looked up on
        ``circle.view.part``), or a params dict. Must carry
        ``hole_kind``.
    pos
        Sheet-mm point where the callout text sits. The leader runs
        from here to the circle's edge.
    units
        ``'inherit'`` (default), ``'mm'``, or ``'inch'``. ``inherit``
        follows the drawing's ``DimUnits`` (and an INCH sheet). An
        explicit ``'mm'`` or ``'inch'`` prints that unit alone, with
        no bracketed secondary. The feature stores SI.
    precision
        Decimal places used to round first. Default 1 in mm, 3 in
        inch. Millimetre callouts then drop trailing zeros (``⌀9``,
        not ``⌀9.0``). Inch callouts keep those places (``1.000``)
        and drop the leading zero under 1 (``.562``). Y14.5 §1.6.
        The decimal marker stays a point. A hole callout carries
        no tolerance.
    count
        Y14.5 §1.7.5 prefix. ``count=4`` prints ``4× `` in front.
    """

    circle:   'ViewCircle' = None
    feature:  object = None
    pos:      tuple = (0.0, 0.0)
    units:    str = 'inherit'
    precision: Optional[int] = None
    count:    int = 1

    def __post_init__(self):
        if self.circle is None:
            raise ValueError(
                'HoleCallout requires a circle ViewCircle. '
                'Construct via HoleCallout.of(view, feature, pos=...) '
                'or view.circle(named_face).'
            )
        if self.feature is None:
            raise ValueError(
                'HoleCallout requires a hole feature (FeatureNode, '
                'name, or params dict with hole_kind).'
            )
        if self.units not in ('mm', 'inch', 'inherit'):
            raise ValueError(
                f"HoleCallout units must be 'mm', 'inch', or 'inherit', "
                f'got {self.units!r}.'
            )
        if self.count < 1:
            raise ValueError(
                f'HoleCallout count must be >= 1, got {self.count}.'
            )
        if self.precision is not None and self.precision < 0:
            raise ValueError(
                f'HoleCallout precision must be >= 0, got {self.precision}.'
            )
        self.pos = tuple(self.pos)

    def uses_default_tolerance(self) -> bool:
        """A hole callout is type/size/thread, not a ± band."""
        return False

    @classmethod
    def of(cls, view: 'OrthographicView', feature, pos, **kwargs
           ) -> 'HoleCallout':
        """Bind the bore wall and read the wizard params.

            d.annotate(HoleCallout.of(top, 'Clearance', pos=(120, 150)))
        """
        part = view.part
        if isinstance(feature, str):
            node = hole_feature(part, feature)
        elif hasattr(feature, 'params') and hasattr(feature, 'name'):
            if not (feature.params or {}).get('hole_kind'):
                raise ValueError(
                    f'HoleCallout.of: {feature.name!r} has no hole_kind.'
                )
            node = feature
        else:
            raise TypeError(
                'HoleCallout.of feature must be a feature name or '
                f'FeatureNode, got {type(feature).__name__}.'
            )
        from kenforma.part.feature_names import face_stem
        face = hole_bore_face(part, face_stem(node) or node.name)
        return cls(circle=view.circle(face), feature=node, pos=pos, **kwargs)

    def callout_text(self, backend_name: str = 'svg', drawing=None) -> str:
        """The string the four backends draw. Public so a test can pin
        the text without standing up a sheet."""
        from kenforma.drawing.annotation.units import dim_units_for
        dim_units = dim_units_for(drawing, self) if drawing is not None else None
        units = self.units
        if dim_units is not None:
            units = dim_units.primary
        elif units == 'inherit':
            units = 'mm'
        return format_hole_callout(
            self._params(),
            backend=backend_name,
            units=units,
            precision=self.precision,
            count=self.count,
            dim_units=dim_units,
        )

    def render(self, backend, drawing: 'Drawing') -> None:
        geom, text = self._resolve(backend, drawing)
        if geom is None:
            return
        _emit_circular_dimension_svg(backend, geom, text)

    def render_pdf(self, backend, drawing: 'Drawing') -> None:
        geom, text = self._resolve(backend, drawing)
        if geom is None:
            return
        _emit_circular_dimension_pdf(backend, geom, text)

    def render_latex(self, backend, drawing: 'Drawing') -> None:
        geom, text = self._resolve(backend, drawing)
        if geom is None:
            return
        _emit_circular_dimension_latex(backend, geom, text)

    def render_dxf(self, backend, drawing: 'Drawing') -> None:
        geom, text = self._resolve(backend, drawing)
        if geom is None:
            return
        _emit_circular_dimension_dxf(backend, geom, text)

    def _resolve(self, backend, drawing=None):
        (cx_local, cy_local), radius_mm = self.circle.resolve()
        view = self.circle.view
        if view.hidden_line_data().bbox is None:
            return None, None
        scale = view.effective_scale
        sheet_cx, sheet_cy = view.to_sheet((cx_local, cy_local))
        geom = _compute_leader_geometry(
            centre=(sheet_cx, sheet_cy),
            radius=radius_mm * scale,
            text_pos=self.pos,
        )
        if geom is None:
            return None, None
        # Wave 232 leftover: shop-sheet consume of
        # DimensionKind.HOLE. Overlay hole-callout
        # stack stays #808; Mark as hole callout
        # stays #1325. The class token is the
        # sheet mark — a DiametralDimension stays
        # the #799 rim leader and does not invent
        # this token. Through-line stays cbbb972c.
        # Chain stays c7960e67. Origin stays
        # c7f04d1c. The rail gained no field.
        geom = replace(geom, hole=True)
        backend_name = getattr(backend, 'name', 'svg')
        return geom, self.callout_text(backend_name, drawing=drawing)

    def _params(self) -> dict:
        feat = self.feature
        if isinstance(feat, dict):
            return feat
        if isinstance(feat, str):
            part = self.circle.view.part
            return hole_feature(part, feat).params
        if hasattr(feat, 'params'):
            params = feat.params or {}
            if not params.get('hole_kind'):
                name = getattr(feat, 'name', type(feat).__name__)
                raise ValueError(
                    f'HoleCallout: {name!r} has no hole_kind. '
                    f'Part.hole stamps that.'
                )
            return params
        raise TypeError(
            'HoleCallout.feature must be a FeatureNode, feature name, '
            f'or params dict, got {type(feat).__name__}.'
        )
