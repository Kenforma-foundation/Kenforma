"""
kenforma.drawing.sheet
======================
``Sheet`` — paper size, scale, projection convention, title-block
template binding.

A ``Sheet`` is a frozen description of the drawing canvas. Internal
coordinates throughout the drawing module are millimeters regardless
of whether the sheet was constructed with inch or metric factories —
mixing coordinate systems per-dimension is a footgun the data model
sidesteps by picking one and using it consistently. Inch factories
just multiply width/height by 25.4 at construction.

Factories
---------
Inch (ANSI Y14.1):       ``A`` (8.5×11), ``B`` (11×17), ``C`` (17×22),
                         ``D`` (22×34), ``E`` (34×44)
Metric (ANSI Y14.1M):    ``A4``, ``A3``, ``A2``, ``A1``, ``A0``
Anything else:           ``custom(width_mm, height_mm)``

Default in ``Drawing(sheet=Sheet.B())`` is the B-size landscape sheet —
large enough for typical small parts, small enough for an office
printer.

See ``docs/phase-d2-drawings-design.md`` §F (sheet sizes) and §G
(projection convention).
"""

from __future__ import annotations

import math
import numbers
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional


# ── Constants ─────────────────────────────────────────────────────────────────

INCH_TO_MM = 25.4

# Built-in title block template lives alongside this module. The actual
# template file ships in Commit 4; the path is wired up now so the
# data model is complete.
_LAYOUT_DIR = Path(__file__).parent / 'layout'
DEFAULT_TITLE_BLOCK = _LAYOUT_DIR / 'title_block_y14_1.svg.template'
#: Reduced Y14.1 continuation block. Not the default — a continuation
#: sheet keeps the full block unless the author points ``title_block``
#: here, or passes ``continuation_block=True`` to ``Drawing.add_sheet``.
CONTINUATION_TITLE_BLOCK = (
    _LAYOUT_DIR / 'title_block_y14_1_continuation.svg.template'
)

VALID_PROJECTIONS = frozenset({'third_angle', 'first_angle'})


# ── Sheet ─────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Sheet:
    """A drawing's paper canvas.

    Construct via the factory classmethods (``Sheet.B()``, ``Sheet.A4()``,
    etc.) rather than calling the constructor directly. The factories
    encode standard ANSI Y14.1 / Y14.1M sizes.

    Parameters
    ----------
    width_mm, height_mm
        Canvas dimensions in millimeters. Always mm regardless of which
        factory was used.
    scale
        Display scale as a string ``'1:1'``, ``'1:2'``, ``'2:1'``, etc.
        Numeric ratios (``0.5``, ``2.0``) also accepted. Used by views
        that don't override their own scale.
    projection
        ``'third_angle'`` (US/ASME, default) or ``'first_angle'``
        (ISO/European). Affects the title-block projection symbol;
        D3 will consider it for auto-layout placement.
    title_block
        Path to a Mustache-style ``{{slot}}`` SVG template. Defaults
        to the built-in Y14.1 template.
    title_block_slot_overrides
        Per-drawing overrides for individual template slots. Keys are
        slot names from the template; values are the literal strings
        that will be substituted in.

    Notes
    -----
    Frozen because a Sheet is a description, not a workspace. Mutate
    by constructing a new one — Python's ``dataclasses.replace`` works
    fine here.
    """

    width_mm: float
    height_mm: float
    scale: str = '1:1'
    projection: str = 'third_angle'
    title_block: Path = DEFAULT_TITLE_BLOCK
    title_block_slot_overrides: dict = field(default_factory=dict)
    #: ``None`` selects the ASME inch sheet format for this size.
    #: A :class:`~kenforma.drawing.layout.sheet_format.SheetFormat`
    #: replaces the border, zones and blocks. The title-block
    #: template is still ``title_block``.
    sheet_format: object = None

    def __post_init__(self):
        # Validate dimensions
        if self.width_mm <= 0 or self.height_mm <= 0:
            raise ValueError(
                f'Sheet dimensions must be positive '
                f'(got width_mm={self.width_mm}, height_mm={self.height_mm})'
            )
        # Validate projection
        if self.projection not in VALID_PROJECTIONS:
            raise ValueError(
                f'Sheet projection must be one of {sorted(VALID_PROJECTIONS)}, '
                f'got {self.projection!r}'
            )
        # Validate scale by parsing it once. We discard the parsed value
        # here — render-time code calls parse_scale_ratio() — but this
        # surfaces malformed strings at construction rather than at
        # export time, which is far easier to debug.
        parse_scale_ratio(self.scale)

    # ── Inch factories (ANSI Y14.1) ──────────────────────────────────────────

    @classmethod
    def A(cls, **kwargs) -> 'Sheet':
        """ANSI A — 8.5×11 inch (216×279 mm). Letter size, portrait."""
        return cls(width_mm=8.5 * INCH_TO_MM, height_mm=11 * INCH_TO_MM, **kwargs)

    @classmethod
    def B(cls, **kwargs) -> 'Sheet':
        """ANSI B — 11×17 inch (279×432 mm). Tabloid, landscape.

        D2 default. Large enough for typical small parts, small enough
        for an office printer.
        """
        return cls(width_mm=17 * INCH_TO_MM, height_mm=11 * INCH_TO_MM, **kwargs)

    @classmethod
    def C(cls, **kwargs) -> 'Sheet':
        """ANSI C — 17×22 inch (432×559 mm)."""
        return cls(width_mm=22 * INCH_TO_MM, height_mm=17 * INCH_TO_MM, **kwargs)

    @classmethod
    def D(cls, **kwargs) -> 'Sheet':
        """ANSI D — 22×34 inch (559×864 mm)."""
        return cls(width_mm=34 * INCH_TO_MM, height_mm=22 * INCH_TO_MM, **kwargs)

    @classmethod
    def E(cls, **kwargs) -> 'Sheet':
        """ANSI E — 34×44 inch (864×1118 mm)."""
        return cls(width_mm=44 * INCH_TO_MM, height_mm=34 * INCH_TO_MM, **kwargs)

    # ── Metric factories (ANSI Y14.1M / ISO 216) ─────────────────────────────

    @classmethod
    def A4(cls, **kwargs) -> 'Sheet':
        """ISO A4 — 210×297 mm. Letter equivalent."""
        return cls(width_mm=297, height_mm=210, **kwargs)

    @classmethod
    def A3(cls, **kwargs) -> 'Sheet':
        """ISO A3 — 297×420 mm."""
        return cls(width_mm=420, height_mm=297, **kwargs)

    @classmethod
    def A2(cls, **kwargs) -> 'Sheet':
        """ISO A2 — 420×594 mm."""
        return cls(width_mm=594, height_mm=420, **kwargs)

    @classmethod
    def A1(cls, **kwargs) -> 'Sheet':
        """ISO A1 — 594×841 mm."""
        return cls(width_mm=841, height_mm=594, **kwargs)

    @classmethod
    def A0(cls, **kwargs) -> 'Sheet':
        """ISO A0 — 841×1189 mm."""
        return cls(width_mm=1189, height_mm=841, **kwargs)

    # ── Custom ───────────────────────────────────────────────────────────────

    @classmethod
    def custom(cls, width_mm: float, height_mm: float, **kwargs) -> 'Sheet':
        """Arbitrary canvas dimensions in millimeters.

        For non-standard sheets — engine release drawings, posters,
        oversized assembly drawings. Inch-input callers should multiply
        their dimensions by ``INCH_TO_MM`` before calling.
        """
        return cls(width_mm=width_mm, height_mm=height_mm, **kwargs)

    # ── Derived properties ───────────────────────────────────────────────────

    @property
    def aspect(self) -> float:
        """Width-to-height ratio. >1 means landscape, <1 means portrait."""
        return self.width_mm / self.height_mm

    @property
    def is_landscape(self) -> bool:
        return self.width_mm >= self.height_mm

    @property
    def scale_ratio(self) -> float:
        """``self.scale`` parsed to a float multiplier.

        ``'1:1'`` → 1.0, ``'1:2'`` → 0.5, ``'2:1'`` → 2.0.
        Numeric input passes through.
        """
        return parse_scale_ratio(self.scale)


# ── Scale parsing ─────────────────────────────────────────────────────────────

def parse_scale_ratio(scale) -> float:
    """Parse a scale spec into a numeric multiplier.

    Accepted forms:
      - ``'1:1'``, ``'1:2'``, ``'2:1'``, ``'1:50'``, etc.
      - Numeric ``0.5``, ``2.0``, etc.

    Returns the multiplier applied to model coordinates: ``0.5`` means
    half-size, ``2.0`` means double-size.

    Raises
    ------
    ValueError
        Malformed string, non-positive number, or zero divisor. Also a
        NaN or infinite number or side, and a ratio that is zero,
        infinite, or whose reciprocal overflows (``'1:inf'``,
        ``'1e200:1e-200'``, ``5e-324``): none of those is a scale a
        sheet can draw or print (#4358 r851_ / QA2 LOW follow-ups).
    """
    try:
        value = _parse_scale_ratio(scale)
    except OverflowError as exc:
        # float(10**400) overflows before any sign check.
        raise ValueError(f'{SCALE_REFUSAL} Got {scale_echo(scale)}.') from exc
    return _checked_scale(scale, value)


#: Leads every refusal of a scale that is not a usable number.
SCALE_REFUSAL = 'Scale must be a positive number.'

#: Longest typed scale a refusal echoes back. Longer text is cut with an
#: ellipsis, so a pasted paragraph cannot push the Sheet verb status
#: line off screen (#4385 Drawings N2).
SCALE_ECHO_MAX = 24


def scale_echo(scale) -> str:
    """``repr`` of the typed scale, at most ``SCALE_ECHO_MAX + 2`` long.

    A string longer than ``SCALE_ECHO_MAX`` is cut with an ellipsis,
    and a cut string is shortened until its ``repr`` (quotes and
    escapes included) fits, so pasted tabs or control characters
    cannot grow past the bound (#4392 Drawings NOTE-1). Any other
    value with a longer ``repr`` (``10**400``) shows the head of that
    ``repr`` and an ellipsis (#4392 Drawings NOTE-2).
    """
    limit = SCALE_ECHO_MAX + 2
    # A numpy scalar echoes the plain number, not 'np.float64(-1.0)'
    # (#4402 QA2 FU-1).
    if isinstance(scale, float) and type(scale) is not float:
        scale = float(scale)
    elif isinstance(scale, int) and type(scale) not in (int, bool):
        scale = int(scale)
    elif isinstance(scale, str) and type(scale) is not str:
        # np.str_('1:0') echoes '1:0', not "np.str_('1:0')" (#4413
        # Drawings NOTE-2). str.__str__ copies the parsed text, so a
        # subclass that overrides __str__ cannot echo something else
        # (#4421 UXC LOW).
        scale = str.__str__(scale)
    elif _other_real(scale):
        # np.int64(-2) echoes -2, not 'np.int64(-2)' (#4421 UXC MED).
        try:
            plain = _plain_real(scale)
        except OverflowError:
            plain = None
        if plain is None or (plain == 0 and scale != 0):
            # Fraction(10**400) / Fraction(1, 10**400) echo their exact
            # value, not an OverflowError or 0.0 (#4433 Drawings LOW-1/2).
            text = str(scale)
            return text if len(text) <= limit else text[:limit - 1] + '\u2026'
        scale = plain
    if isinstance(scale, str):
        if len(scale) <= SCALE_ECHO_MAX and len(repr(scale)) <= limit:
            return repr(scale)
        keep = min(len(scale), SCALE_ECHO_MAX - 1)
        while keep > 0 and len(repr(scale[:keep] + '\u2026')) > limit:
            keep -= 1
        return repr(scale[:keep] + '\u2026')
    text = repr(scale)
    if len(text) > limit:
        return text[:limit - 1] + '\u2026'
    return text


def _checked_scale(scale, value: float) -> float:
    if (not math.isfinite(value) or value <= 0.0
            or not math.isfinite(1.0 / value)):
        raise ValueError(f'{SCALE_REFUSAL} Got {scale_echo(scale)}.')
    return value


def _underflows(text: str, value: float) -> bool:
    """True for typed text that names a non-zero number but reads as 0.0.

    ``'1e-400'`` underflows ``float`` to ``0.0``; a typed zero such as
    ``'0'``, ``'0E5'`` or ``'-0'`` does not (#4362 UXC r861_ LOW-1).
    """
    if value != 0.0:
        return False
    mantissa = text.lower().partition('e')[0]
    return any(ch in '123456789' for ch in mantissa)


def _refuse_underflow(scale, text: str, value: float) -> None:
    """Refuse typed text that names a non-zero number but reads as 0.0.

    It gets the same SCALE_REFUSAL lead the Sheet verb shows, not the
    'got 0.0' wording a typed zero keeps (#4362 UXC r861_ LOW-1).
    """
    if _underflows(text, value):
        raise ValueError(f'{SCALE_REFUSAL} Got {scale_echo(scale)}.')


def _other_real(scale) -> bool:
    """A real number that is not a built-in int, float or bool.

    ``np.int64(2)``, ``np.float32(0.5)`` and ``Fraction(1, 2)`` are
    numbers a drawing script computes; they are not a wrong type
    (#4421 UXC MED).
    """
    return (isinstance(scale, numbers.Real)
            and not isinstance(scale, (bool, int, float)))


def _plain_real(scale):
    if isinstance(scale, numbers.Integral):
        return int(scale)
    # np.float32(0.1) is 0.1, not its float64 widening
    # 0.10000000149011612 (#4433 UXC LOW / Drawings NOTE-1). The title
    # block words read the same value (#4443 Drawings LOW-1).
    from kenforma.drawing.layout.lead_rulings import scale_value
    return scale_value(scale)


def _parse_scale_ratio(scale) -> float:
    if _other_real(scale):
        plain = _plain_real(scale)
        if plain == 0 and scale != 0:
            # Fraction(1, 10**400) is not zero: refuse it as 5e-324 is
            # refused, with its true value (#4433 Drawings LOW-2).
            if scale > 0:
                raise ValueError(f'{SCALE_REFUSAL} Got {scale_echo(scale)}.')
            raise ValueError(
                f'Scale ratio must be positive, got {scale_echo(scale)}')
        scale = plain
    if isinstance(scale, (int, float)):
        if scale <= 0:
            raise ValueError(
                f'Scale ratio must be positive, got {scale_echo(scale)}')
        return float(scale)
    if isinstance(scale, str):
        if ':' not in scale:
            # Numeric-as-string fallback.
            try:
                v = float(scale)
            except ValueError as e:
                # Example first and short, so the Sheet verb status line
                # (this sentence plus its hint) stays on screen at 26 px
                # in a 1400 px window (#4383 UXC FU-1).
                raise ValueError(
                    f'Scale string {scale_echo(scale)} must be a ratio like 1:2 '
                    f'or a number'
                ) from e
            _refuse_underflow(scale, scale, v)
            if v <= 0:
                raise ValueError(f'Scale ratio must be positive, got {v}')
            return v
        parts = scale.split(':')
        if len(parts) != 2:
            raise ValueError(
                f'Scale string {scale_echo(scale)} must contain exactly one colon'
            )
        try:
            num = float(parts[0])
            den = float(parts[1])
        except ValueError as e:
            raise ValueError(
                f'Scale string {scale_echo(scale)} parts must be numeric'
            ) from e
        # A side typed as zero or negative keeps the parts sentence even
        # when the other side underflows ('1e-400:0', '0:1e-400'): the
        # typed zero is the specific reason (#4370 QA2 FU-1).
        sides = ((parts[0], num), (parts[1], den))
        if any(v <= 0 and not _underflows(t, v) for t, v in sides):
            raise ValueError(
                f'Scale string {scale_echo(scale)} parts must both be positive'
            )
        for text, value in sides:
            _refuse_underflow(scale, text, value)
        if num <= 0 or den <= 0:
            raise ValueError(
                f'Scale string {scale_echo(scale)} parts must both be positive'
            )
        return num / den
    raise TypeError(
        f'Scale must be str or numeric, got {type(scale).__name__}'
    )
