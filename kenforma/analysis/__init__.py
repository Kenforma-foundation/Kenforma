"""Clearance, interference, draft, and curvature analysis of solids.

``analyze`` reports the minimum gap (closest point pair) and the
overlap volume (contact faces) of two or more solid bodies.
``analyze_draft`` classifies a part's named faces against a mould
pull. ``analyze_curvature`` samples mean / gaussian / max / min
curvature on the same UV grid. Both reports are read-only; the
viewport overlays are opt-in GLSL from the compiler.
"""

from kenforma.analysis.clearance import (
    KIND_CLEARANCE,
    KIND_CONTACT,
    KIND_INTERFERENCE,
    AnalysisError,
    AnalysisReport,
    AnalysisUnavailableError,
    Clearance,
    ContactFace,
    Interference,
    PairResult,
    analyze,
    clearance,
    interference,
)
from kenforma.analysis.contract import (
    BOOLEAN_FAILED,
    NOT_A_SOLID,
    OCC_UNAVAILABLE,
    TOO_FEW_BODIES,
)
from kenforma.analysis.curvature import (
    CurvatureFace,
    CurvatureReport,
    analyze_curvature,
)
from kenforma.analysis.deviation import (
    DeviationReport,
    DeviationSample,
    analyze_deviation,
)
from kenforma.analysis.dfm import (
    DFMDraftFace,
    DFMDraftResult,
    DFMReport,
    InternalCornerIssue,
    InternalCornersResult,
    WallThicknessFace,
    WallThicknessResult,
    analyze_draft as analyze_dfm_draft,
    analyze_internal_corners,
    analyze_wall_thickness,
    run_dfm_report,
)
from kenforma.analysis.draft import (
    COLOR_NEGATIVE,
    COLOR_POSITIVE,
    COLOR_REQUIRES_DRAFT,
    COLOR_STRADDLE,
    COLOR_UNKNOWN,
    KIND_NEGATIVE,
    KIND_POSITIVE,
    KIND_REQUIRES_DRAFT,
    KIND_STRADDLE,
    KIND_UNKNOWN,
    OVERLAY_COLORS,
    DraftFace,
    DraftReport,
    analyze_draft,
    overlay_glsl,
)

__all__ = [
    'COLOR_NEGATIVE',
    'COLOR_POSITIVE',
    'COLOR_REQUIRES_DRAFT',
    'COLOR_STRADDLE',
    'COLOR_UNKNOWN',
    'KIND_CLEARANCE',
    'KIND_CONTACT',
    'KIND_INTERFERENCE',
    'KIND_NEGATIVE',
    'KIND_POSITIVE',
    'KIND_REQUIRES_DRAFT',
    'KIND_STRADDLE',
    'KIND_UNKNOWN',
    'OVERLAY_COLORS',
    'AnalysisError',
    'AnalysisReport',
    'AnalysisUnavailableError',
    'BOOLEAN_FAILED',
    'Clearance',
    'ContactFace',
    'CurvatureFace',
    'CurvatureReport',
    'DeviationReport',
    'DeviationSample',
    'DFMDraftFace',
    'DFMDraftResult',
    'DFMReport',
    'DraftFace',
    'DraftReport',
    'InternalCornerIssue',
    'InternalCornersResult',
    'Interference',
    'NOT_A_SOLID',
    'OCC_UNAVAILABLE',
    'PairResult',
    'TOO_FEW_BODIES',
    'WallThicknessFace',
    'WallThicknessResult',
    'analyze',
    'analyze_curvature',
    'analyze_deviation',
    'analyze_dfm_draft',
    'analyze_draft',
    'analyze_internal_corners',
    'analyze_wall_thickness',
    'clearance',
    'interference',
    'overlay_glsl',
    'run_dfm_report',
]
