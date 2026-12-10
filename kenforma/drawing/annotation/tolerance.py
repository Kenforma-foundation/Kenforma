"""
kenforma.drawing.annotation.tolerance
=====================================
Tolerance types for linear dimensions (and, in later phases, for
GD&T feature control frames).

``Tolerance`` is the abstract base. Concrete forms in D2:

  ``LimitTol(plus, minus)``      → ``6.250 +0.005 / -0.003``
  ``BilateralTol(value)``        → ``6.250 ±0.005``
  ``UnilateralTol(plus_only=…)`` → ``6.250 +0.010 / -0`` or ``6.250 +0 / -0.005``

``minus`` and ``minus_only`` are stored as **positive** numbers
representing the magnitude. The minus sign appears only in the
rendered output. This avoids the ambiguity of whether ``minus=-0.005``
means "minus five thou" or "minus negative five thou" (i.e. plus five
thou). It bites every CAD system that gets it wrong; we pick the
convention up front.

Decimal-places-imply-precision (Y14.5 §1.6) is **not** enforced.
Formatting is controlled by ``LinearDimension.precision``, independent
of the tolerance. Users state tolerance explicitly.

See ``docs/phase-d2-drawings-design.md`` §H (tolerance handling).
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional


# ── Tolerance ABC ─────────────────────────────────────────────────────────────

class Tolerance(ABC):
    """Abstract base. Subclasses implement ``render_suffix(value, precision)``
    returning the tolerance text that follows the nominal dimension value.

    The nominal ``value`` is passed in for forms that need to format it
    alongside the tolerance (e.g. limit-form ``6.245 / 6.255``); most
    forms only consume ``precision``.
    """

    @abstractmethod
    def render_suffix(self, value: float, precision: int = 3) -> str:
        """Tolerance text to follow the nominal value in a dimension.

        Returns the suffix only — e.g. ``'±0.005'``, ``'+0.005 / -0.003'``.
        The caller is responsible for combining it with the nominal
        value and any units.
        """

    @abstractmethod
    def upper_bound(self, value: float) -> float:
        """Maximum acceptable feature size given nominal ``value``."""

    @abstractmethod
    def lower_bound(self, value: float) -> float:
        """Minimum acceptable feature size given nominal ``value``."""

    def width(self) -> float:
        """Total tolerance band — upper bound minus lower bound,
        independent of nominal value."""
        return self.upper_bound(0.0) - self.lower_bound(0.0)


# ── LimitTol ──────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class LimitTol(Tolerance):
    """Plus/minus tolerance with possibly-asymmetric bounds.

    ``LimitTol(plus=0.005, minus=0.003)`` renders as
    ``+0.005 / -0.003``. The ``minus`` value is the magnitude — the
    sign is added at render time.

    For symmetric ±X, prefer ``BilateralTol(X)`` — it's identical
    semantically but renders with the ± glyph that Y14.5 prefers.
    """

    plus: float
    minus: float    # magnitude; positive number

    def __post_init__(self):
        if self.plus < 0:
            raise ValueError(
                f'LimitTol.plus must be ≥ 0 (got {self.plus}). '
                f'Use a UnilateralTol for one-sided tolerances.'
            )
        if self.minus < 0:
            raise ValueError(
                f'LimitTol.minus must be ≥ 0 — store the magnitude, '
                f'the minus sign is added at render time (got {self.minus}).'
            )

    def render_suffix(self, value: float, precision: int = 3) -> str:
        fmt = f'%.{precision}f'
        return f'+{fmt % self.plus} / -{fmt % self.minus}'

    def upper_bound(self, value: float) -> float:
        return value + self.plus

    def lower_bound(self, value: float) -> float:
        return value - self.minus


# ── BilateralTol ──────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class BilateralTol(Tolerance):
    """Symmetric ± tolerance.

    ``BilateralTol(0.005)`` renders as ``±0.005``. Equivalent to
    ``LimitTol(plus=0.005, minus=0.005)`` but with the cleaner ±
    rendering Y14.5 prefers for symmetric bands.
    """

    value: float    # magnitude; positive number

    def __post_init__(self):
        if self.value < 0:
            raise ValueError(
                f'BilateralTol.value must be ≥ 0 — store the magnitude, '
                f'the ± sign is added at render time (got {self.value}).'
            )

    def render_suffix(self, value: float, precision: int = 3) -> str:
        fmt = f'%.{precision}f'
        return f'±{fmt % self.value}'

    def upper_bound(self, value: float) -> float:
        return value + self.value

    def lower_bound(self, value: float) -> float:
        return value - self.value


# ── UnilateralTol ─────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class UnilateralTol(Tolerance):
    """One-sided tolerance — the dimension may only deviate in one direction.

    Construct with exactly one of ``plus_only`` or ``minus_only``:

      ``UnilateralTol(plus_only=0.010)``  → ``+0.010 / -0``
      ``UnilateralTol(minus_only=0.005)`` → ``+0      / -0.005``

    The "zero" side renders as a literal ``-0`` or ``+0`` per Y14.5,
    not as a missing entry — this is what makes the dimension
    unambiguously unilateral on the drawing.
    """

    plus_only:  Optional[float] = None
    minus_only: Optional[float] = None

    def __post_init__(self):
        if (self.plus_only is None) == (self.minus_only is None):
            raise ValueError(
                'UnilateralTol requires exactly one of plus_only or '
                'minus_only (got plus_only=%r, minus_only=%r). '
                'Use LimitTol or BilateralTol for two-sided tolerances.'
                % (self.plus_only, self.minus_only)
            )
        for name, v in (('plus_only', self.plus_only),
                        ('minus_only', self.minus_only)):
            if v is not None and v < 0:
                raise ValueError(
                    f'UnilateralTol.{name} must be ≥ 0 — store the magnitude, '
                    f'the sign is added at render time (got {v}).'
                )

    def render_suffix(self, value: float, precision: int = 3) -> str:
        fmt = f'%.{precision}f'
        if self.plus_only is not None:
            return f'+{fmt % self.plus_only} / -{fmt % 0.0}'
        return f'+{fmt % 0.0} / -{fmt % self.minus_only}'

    def upper_bound(self, value: float) -> float:
        if self.plus_only is not None:
            return value + self.plus_only
        return value

    def lower_bound(self, value: float) -> float:
        if self.minus_only is not None:
            return value - self.minus_only
        return value


# ── General note ──────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class GeneralNoteTol(Tolerance):
    """Nominal only. The sheet's general tolerance note carries the band.

    ``render_suffix`` is empty, so a dimension does not repeat the
    title-block default on every callout. ``upper_bound`` and
    ``lower_bound`` still report that band (the drawing default,
    ±0.005 unless the caller passes another). This is an explicit
    tolerance, so export does not warn that the dimension fell back
    to ``Drawing.default_tolerance``.
    """

    plus: float = 0.005
    minus: float = 0.005

    def __post_init__(self):
        if self.plus < 0 or self.minus < 0:
            raise ValueError(
                'GeneralNoteTol stores magnitudes, both ≥ 0 '
                f'(got plus={self.plus}, minus={self.minus}).'
            )

    def render_suffix(self, value: float, precision: int = 3) -> str:
        return ''

    def upper_bound(self, value: float) -> float:
        return value + self.plus

    def lower_bound(self, value: float) -> float:
        return value - self.minus


# ── Convenience: default tolerance ────────────────────────────────────────────

#: Default tolerance applied to any ``LinearDimension`` constructed without
#: an explicit ``tolerance=`` argument. Per the design doc, every dimension
#: that ends up using this triggers a warning at export time so users see
#: which dimensions inherited the fallback.
DEFAULT_TOLERANCE: Tolerance = LimitTol(plus=0.005, minus=0.005)
