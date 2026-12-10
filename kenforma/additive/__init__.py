"""
kenforma.additive
=================
Additive manufacturing (FDM / SLA / SLS / DMLS) overhang analysis,
Z-plane mesh slicing, and build cost/time estimation.
Pure Python + NumPy — zero OCC imports.
"""

from kenforma.additive.build_prep import (
    AM_PROCESS_PRESETS,
    AMProcessProfile,
    BuildEstimateResult,
    LayerSlice,
    OverhangAnalysisResult,
    SlicingResult,
    analyze_overhangs,
    estimate_am_build,
    slice_mesh_layers,
)

__all__ = [
    'AMProcessProfile',
    'AM_PROCESS_PRESETS',
    'OverhangAnalysisResult',
    'LayerSlice',
    'SlicingResult',
    'BuildEstimateResult',
    'analyze_overhangs',
    'slice_mesh_layers',
    'estimate_am_build',
]
