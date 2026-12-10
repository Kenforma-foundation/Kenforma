"""
kenforma.drawing.annotation.units
=================================
Drawing-level dual-unit display for linear dimensions and hole callouts.

Model geometry is millimetres. ``format_length`` is the only converter
(÷ 25.4) and the only formatter of a nominal plus its tolerance in the
primary unit, with an optional bracketed secondary. Angular dimensions
stay in degrees and do not come through here.

``DimUnits`` is the drawing-level setting. A per-dimension ``units=``
of ``'mm'`` or ``'inch'`` prints that unit alone — no bracketed
secondary — on every sheet/drawing combination.

In ± form, the converted tolerance magnitude is truncated (rounded
inward, per ASTM SI 10 practice) while the nominal rounds to
nearest, so the implied limits can sit just outside the true band
by up to half a display digit. For example, ``.6240 ±.0005``
implies ``.6235``, while the true lower limit is ``.62350``. In
limit form, the bounds are floored or ceilinged so they never
widen.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_CEILING, ROUND_DOWN, ROUND_FLOOR

from kenforma.drawing.annotation.tolerance import (
    BilateralTol,
    GeneralNoteTol,
    LimitTol,
    UnilateralTol,
)


MM_PER_INCH = 25.4
VALID_UNITS = ('mm', 'inch')
VALID_STYLES = ('brackets', 'below')
_INCH_LINEAR_UNITS = frozenset({'IN', 'INCH', 'INCHES'})


@dataclass(frozen=True)
class DimUnits:
    """How a drawing prints linear values.

    ``primary`` / ``secondary``
        ``'mm'`` or ``'inch'``. ``secondary`` of ``None`` prints one
        unit. Inch values drop the leading zero below 1 (``.6240``);
        millimetres keep it (``0.624``).
    ``secondary_style``
        ``'brackets'`` prints ``P [S]`` beside the primary.
        ``'below'`` prints the secondary on a second line in brackets.
    ``primary_precision`` / ``secondary_precision``
        Decimal places. ``None`` is 4 for inch and 3 for millimetres,
        matching the existing millimetre default. A dimension's own
        ``precision`` still drives the millimetre primary when this is
        left ``None``.
    """

    primary: str = 'mm'
    secondary: str | None = None
    secondary_style: str = 'brackets'
    primary_precision: int | None = None
    secondary_precision: int | None = None

    def __post_init__(self):
        _validate_unit(self.primary, 'primary')
        if self.secondary is not None:
            _validate_unit(self.secondary, 'secondary')
        if self.secondary_style not in VALID_STYLES:
            raise ValueError(
                f"DimUnits.secondary_style must be 'brackets' or 'below', "
                f"got {self.secondary_style!r}."
            )
        for name in ('primary_precision', 'secondary_precision'):
            value = getattr(self, name)
            if value is not None and int(value) < 0:
                raise ValueError(
                    f'DimUnits.{name} must be >= 0, got {value!r}.'
                )


def format_limit_band(mm_value, tolerance, units, *, prefix='') -> str:
    """Upper-lower limit form in ``units``, including a dual secondary.

    Converted bounds are floored (upper) or ceilinged (lower) so
    the printed band never widens past the true band. ± form is
    ``format_length``: there the tolerance magnitude truncates
    inward while the nominal rounds to nearest, so implied limits
    can sit just outside the true band by up to half a display
    digit.
    """
    if not isinstance(units, DimUnits):
        raise TypeError(
            f'format_limit_band units must be DimUnits, got '
            f'{type(units).__name__}.'
        )
    primary = _limit_pair(
        mm_value, tolerance, units.primary,
        _precision(units.primary, units.primary_precision),
        prefix,
    )
    secondary_unit = units.secondary
    if secondary_unit is None or secondary_unit == units.primary:
        return primary
    secondary = _limit_pair(
        mm_value, tolerance, secondary_unit,
        _precision(secondary_unit, units.secondary_precision),
        prefix,
    )
    return _join_dual(primary, secondary, units.secondary_style)


def is_plain_mm(units) -> bool:
    """True when ``units`` prints millimetres with no secondary."""
    return (
        isinstance(units, DimUnits)
        and units.primary == 'mm'
        and units.secondary is None
    )


def format_length(mm_value, tolerance, units, *, prefix='') -> str:
    """Convert ``mm_value`` and print nominal plus tolerance in ``units``.

    ``tolerance`` is a ``Tolerance`` or ``PlusMinus`` or ``None``
    (nominal only). Basic and reference wrapping is applied here when
    the tolerance object carries ``basic`` / ``reference`` (the sheet
    rail still wraps after this returns when those flags live on the
    declaration, not the tolerance). Prefix (``⌀``, ``R``, …) is
    repeated on the secondary.

    Nominal conversion uses round-to-nearest. In ± form, the
    converted tolerance magnitude is truncated toward zero
    (rounded inward, per ASTM SI 10 practice), so the implied
    limits can sit just outside the true band by up to half a
    display digit. For example, ``.6240 ±.0005`` implies
    ``.6235``, while the true lower limit is ``.62350``. Limit
    form is ``format_limit_band``: those bounds are floored or
    ceilinged so they never widen. A nonzero converted magnitude
    that would print as zero at the display precision gains one
    more decimal place instead of lettering ``±0``.
    """
    if not isinstance(units, DimUnits):
        raise TypeError(
            f'format_length units must be DimUnits, got '
            f'{type(units).__name__}.'
        )
    primary = _format_one(
        mm_value, tolerance, units.primary,
        _precision(units.primary, units.primary_precision),
        prefix,
    )
    secondary_unit = units.secondary
    if secondary_unit is None or secondary_unit == units.primary:
        return primary
    secondary = _format_one(
        mm_value, tolerance, secondary_unit,
        _precision(secondary_unit, units.secondary_precision),
        prefix,
    )
    return _join_dual(primary, secondary, units.secondary_style)


def effective_dim_units(drawing, sheet=None) -> DimUnits:
    """``Drawing.effective_units`` when present, else millimetres."""
    if drawing is None:
        return DimUnits()
    getter = getattr(drawing, 'effective_units', None)
    if callable(getter):
        if sheet is None:
            sheet = getattr(drawing, 'sheet', None)
        try:
            units = getter(sheet)
        except TypeError:
            units = getter()
        if isinstance(units, DimUnits):
            return units
    return dim_units_from_sheet(sheet if sheet is not None
                                else getattr(drawing, 'sheet', drawing))


def dim_units_from_sheet(sheet) -> DimUnits:
    """``DimUnits(primary='inch')`` when the sheet format is INCH."""
    if sheet is None:
        return DimUnits()
    from kenforma.drawing.layout.sheet_format import format_for
    try:
        raw = format_for(sheet).linear_unit
    except Exception:
        raw = getattr(sheet, 'linear_unit', None)
    unit = str(raw or 'MM').strip().upper()
    if unit in _INCH_LINEAR_UNITS:
        return DimUnits(primary='inch')
    return DimUnits()


def dim_units_for(drawing, annotation=None) -> DimUnits:
    """Effective units, with a per-dimension ``units=`` override.

    ``'inherit'`` keeps the drawing setting, including a bracketed
    secondary. An explicit ``'mm'`` or ``'inch'`` prints that unit
    alone — no secondary — on every sheet/drawing combination.
    """
    base = effective_dim_units(drawing)
    override = 'inherit'
    precision = None
    if annotation is not None:
        override = getattr(annotation, 'units', 'inherit')
        if override is None:
            override = 'inherit'
        precision = getattr(annotation, 'precision', None)
    primary = base.primary
    secondary = base.secondary
    if override in VALID_UNITS:
        primary = override
        secondary = None
    primary_prec = base.primary_precision
    if primary_prec is None and primary == 'mm' and isinstance(precision, int):
        primary_prec = precision
    return DimUnits(
        primary=primary,
        secondary=secondary,
        secondary_style=base.secondary_style,
        primary_precision=primary_prec,
        secondary_precision=base.secondary_precision,
    )


def mm_to_unit(mm_value: float, unit: str) -> float:
    """Convert a model-mm length into ``unit``. The ÷ 25.4 lives here."""
    _validate_unit(unit, 'unit')
    value = float(mm_value)
    if unit == 'inch':
        return value / MM_PER_INCH
    return value


def _validate_unit(value: str, field: str) -> str:
    if value not in VALID_UNITS:
        raise ValueError(
            f"DimUnits.{field} must be 'mm' or 'inch', got {value!r}."
        )
    return value


def _precision(unit: str, explicit: int | None) -> int:
    if explicit is not None:
        return int(explicit)
    return 4 if unit == 'inch' else 3


def _limit_pair(mm_value, tolerance, unit, precision, prefix) -> str:
    hi = mm_to_unit(tolerance.upper_bound(mm_value), unit)
    lo = mm_to_unit(tolerance.lower_bound(mm_value), unit)
    if unit == 'inch':
        # Floor upper / ceiling lower so the printed band never widens.
        hi_d = _quantize_inward_bound(hi, precision, upper=True)
        lo_d = _quantize_inward_bound(lo, precision, upper=False)
        return (
            f'{prefix}{_format_decimal(hi_d, unit)}-'
            f'{_format_decimal(lo_d, unit)}'
        )
    return (
        f'{prefix}{_format_number(hi, unit, precision)}-'
        f'{_format_number(lo, unit, precision)}'
    )


def _format_one(mm_value, tolerance, unit, precision, prefix) -> str:
    value = mm_to_unit(mm_value, unit)
    suffix, places = _format_suffix(
        mm_value, tolerance, unit, precision, value)
    # Y14.5 §1.6: a toleranced inch nominal carries the tolerance's places.
    nominal = _format_number(value, unit, places)
    text = f'{prefix}{nominal} {suffix}' if suffix else f'{prefix}{nominal}'
    if _flag(tolerance, 'basic'):
        core = text.rstrip()
        if not (core.startswith('[') and core.endswith(']')):
            text = f'[{core}]'
    if _flag(tolerance, 'reference'):
        core = text.rstrip()
        if not (core.startswith('(') and core.endswith(')')):
            text = f'({core})'
    return text


def _format_suffix(mm_value, tolerance, unit, precision, converted_value):
    """Return ``(suffix, places)``; ``places`` grows when an inch
    tolerance needs an extra place so it does not print as zero."""
    if tolerance is None:
        return '', precision
    scaled = _scaled_tolerance(tolerance, unit)
    if scaled is None:
        return '', precision
    if unit == 'inch':
        scaled, precision = _round_tolerance_inward(scaled, precision)
    suffix = scaled.render_suffix(converted_value, precision)
    if unit == 'inch':
        suffix = _asme_inch_text(suffix)
    return suffix, precision


def _plus_minus_type():
    from kenforma.geometry.dimension import PlusMinus
    return PlusMinus


def _scaled_tolerance(tolerance, unit: str):
    """Scale a millimetre tolerance into ``unit``.

    Known drawing ``Tolerance`` types and part-declared ``PlusMinus``
    convert. An unknown type on millimetres is passed through. An
    unknown type on inch raises — passing the millimetre magnitude
    through would letter a band 25.4× too wide.
    """
    scale = (1.0 / MM_PER_INCH) if unit == 'inch' else 1.0
    if isinstance(tolerance, BilateralTol):
        return BilateralTol(tolerance.value * scale)
    if isinstance(tolerance, LimitTol):
        return LimitTol(plus=tolerance.plus * scale,
                        minus=tolerance.minus * scale)
    if isinstance(tolerance, UnilateralTol):
        if tolerance.plus_only is not None:
            return UnilateralTol(plus_only=tolerance.plus_only * scale)
        return UnilateralTol(minus_only=tolerance.minus_only * scale)
    if isinstance(tolerance, GeneralNoteTol):
        return GeneralNoteTol(plus=tolerance.plus * scale,
                              minus=tolerance.minus * scale)
    PlusMinus = _plus_minus_type()
    if isinstance(tolerance, PlusMinus):
        return PlusMinus(tolerance.plus * scale, tolerance.minus * scale)
    if scale == 1.0:
        return tolerance
    raise TypeError(
        f'Cannot convert {type(tolerance).__name__} tolerance to inch. '
        f'Known types are BilateralTol, LimitTol, UnilateralTol, '
        f'GeneralNoteTol, and PlusMinus.'
    )


def _round_tolerance_inward(tolerance, precision: int):
    """Round converted ±-form tolerance magnitudes inward (toward zero).

    ASTM SI 10 practice truncates the converted tolerance magnitude
    (``ROUND_DOWN`` toward zero). The nominal still rounds to
    nearest, so the implied ± limits can sit just outside the true
    band by up to half a display digit. ``+-0.02 mm`` is
    ``+-0.000787 in`` and prints ``±.0007`` at 4 places, not
    ``±.0008``. If a nonzero magnitude would print as zero at
    ``precision``, one more decimal place is used. Limit form does
    not use this helper; ``_quantize_inward_bound`` floors the
    upper bound and ceilings the lower so those printed bounds
    never widen.
    """
    if isinstance(tolerance, BilateralTol):
        mag, prec = _inward_magnitude(tolerance.value, precision)
        return BilateralTol(mag), prec
    if isinstance(tolerance, LimitTol):
        plus, minus, prec = _inward_pair(
            tolerance.plus, tolerance.minus, precision)
        return LimitTol(plus=plus, minus=minus), prec
    if isinstance(tolerance, UnilateralTol):
        if tolerance.plus_only is not None:
            mag, prec = _inward_magnitude(tolerance.plus_only, precision)
            return UnilateralTol(plus_only=mag), prec
        mag, prec = _inward_magnitude(tolerance.minus_only, precision)
        return UnilateralTol(minus_only=mag), prec
    if isinstance(tolerance, GeneralNoteTol):
        return tolerance, precision
    PlusMinus = _plus_minus_type()
    if isinstance(tolerance, PlusMinus):
        plus, minus, prec = _inward_pair(
            tolerance.plus, tolerance.minus, precision)
        return PlusMinus(plus, minus), prec
    return tolerance, precision


def _inward_pair(plus, minus, precision: int):
    plus_q, plus_prec = _inward_magnitude(plus, precision)
    minus_q, minus_prec = _inward_magnitude(minus, precision)
    prec = max(plus_prec, minus_prec)
    if prec != precision:
        plus_q, _ = _inward_magnitude(plus, prec)
        minus_q, _ = _inward_magnitude(minus, prec)
    return plus_q, minus_q, prec


def _inward_magnitude(value, precision: int):
    magnitude = abs(float(value))
    if magnitude == 0.0:
        return 0.0, precision
    prec = int(precision)
    sign = 1.0 if float(value) >= 0 else -1.0
    while prec <= 12:
        quantized = _quantize_toward_zero(magnitude, prec)
        if quantized != 0:
            return sign * float(quantized), prec
        prec += 1
    return sign * magnitude, prec


def _quantize_toward_zero(value, precision: int) -> Decimal:
    quantum = Decimal(1).scaleb(-int(precision))
    return _as_decimal(value).quantize(quantum, rounding=ROUND_DOWN)


def _quantize_inward_bound(value, precision: int, *, upper: bool) -> Decimal:
    """Floor an upper bound or ceiling a lower bound (never widen)."""
    quantum = Decimal(1).scaleb(-int(precision))
    rounding = ROUND_FLOOR if upper else ROUND_CEILING
    return _as_decimal(value).quantize(quantum, rounding=rounding)


def _as_decimal(value) -> Decimal:
    if isinstance(value, Decimal):
        return value
    return Decimal(str(float(value)))


def _format_decimal(value: Decimal, unit: str) -> str:
    text = format(value, 'f')
    if unit == 'inch':
        return _asme_inch_text(text)
    return text


def _format_number(value: float, unit: str, precision: int) -> str:
    text = f'{value:.{precision}f}'
    if unit == 'inch':
        return _asme_inch_text(text)
    return text


def _asme_inch_text(text: str) -> str:
    """Drop the leading zero on |value| < 1: ``0.6240`` → ``.6240``."""
    if text.startswith('-0.'):
        return '-' + text[2:]
    if text.startswith('0.'):
        return text[1:]
    # Tolerance suffixes: ``±0.0005``, ``+0.010 / -0.000``.
    out = []
    i = 0
    while i < len(text):
        if (text[i] == '0' and i + 1 < len(text) and text[i + 1] == '.'
                and (i == 0 or not text[i - 1].isdigit())):
            i += 1
            continue
        out.append(text[i])
        i += 1
    return ''.join(out)


def _join_dual(primary: str, secondary: str, style: str) -> str:
    if style == 'below':
        return f'{primary}\n[{secondary}]'
    return f'{primary} [{secondary}]'


def _flag(tolerance, name: str) -> bool:
    if tolerance is None:
        return False
    return bool(getattr(tolerance, name, False))
