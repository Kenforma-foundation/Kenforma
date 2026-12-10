"""Kenforma Mechanical Power Transmission Toolbox (gears, springs, bearings)."""

from kenforma.toolbox.mechanical import (
    VALID_BEARING_TYPES,
    VALID_SPRING_ENDS,
    BearingLifeResult,
    CompressionSpringResult,
    SpurGearPairResult,
    compute_bearing_l10_life,
    design_compression_spring,
    design_spur_gear_pair,
)

__all__ = [
    'BearingLifeResult',
    'CompressionSpringResult',
    'SpurGearPairResult',
    'VALID_BEARING_TYPES',
    'VALID_SPRING_ENDS',
    'compute_bearing_l10_life',
    'design_compression_spring',
    'design_spur_gear_pair',
]
