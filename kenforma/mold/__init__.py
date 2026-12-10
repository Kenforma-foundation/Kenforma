"""Pure-Python + NumPy mold & tooling analysis engine (zero OCC imports).

Exports:
- Draft analysis: :class:`DraftClassification`, :class:`MoldFace`,
  :class:`FaceDraftReport`, :class:`DraftAnalysisResult`, :func:`analyze_draft`
- Parting line extraction: :class:`MoldEdge`, :class:`PartingLineResult`,
  :func:`extract_parting_line`
- Core/cavity tooling split: :class:`MoldBlockSpec`, :class:`ToolingSplitResult`,
  :func:`compute_tooling_split`
"""

from __future__ import annotations

from kenforma.mold.tooling import (
    DraftAnalysisResult,
    DraftClassification,
    FaceDraftReport,
    MoldBlockSpec,
    MoldEdge,
    MoldFace,
    PartingLineResult,
    ToolingSplitResult,
    analyze_draft,
    compute_tooling_split,
    extract_parting_line,
)

__all__ = [
    'DraftClassification',
    'MoldFace',
    'MoldEdge',
    'FaceDraftReport',
    'DraftAnalysisResult',
    'PartingLineResult',
    'MoldBlockSpec',
    'ToolingSplitResult',
    'analyze_draft',
    'extract_parting_line',
    'compute_tooling_split',
]
