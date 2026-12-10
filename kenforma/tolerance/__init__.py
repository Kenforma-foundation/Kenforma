"""Pure-Python + NumPy GD&T & tolerance stack-up analysis engine (zero OCC/Qt imports).

Exports:
- :class:`ToleranceDimension`, :class:`DimensionContribution`, :class:`StackupResult`,
  :func:`analyze_stackup`
- :class:`BonusToleranceResult`, :func:`compute_bonus_tolerance`
"""

from __future__ import annotations

from kenforma.tolerance.stackup import (
    BonusToleranceResult,
    DimensionContribution,
    StackupResult,
    ToleranceDimension,
    analyze_stackup,
    compute_bonus_tolerance,
)

__all__ = [
    'ToleranceDimension',
    'DimensionContribution',
    'StackupResult',
    'BonusToleranceResult',
    'analyze_stackup',
    'compute_bonus_tolerance',
]
