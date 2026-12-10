"""
kenforma.drawing
================
Engineering drawings — orthographic views, dimensions, GD&T, sheets,
title blocks.

The ``.kendraw`` file format is a sibling to ``.kenforma``: a Python
file in ``drawings/`` that imports a Part by relative path and
constructs a ``Drawing`` describing how it should be presented.

Phase D2 (current) ships:
- ``Drawing``, ``Sheet``, ``DrawingMetadata``, ``PartRef``
- ``Tolerance`` family (``LimitTol``, ``BilateralTol``, ``UnilateralTol``)
- ``OrthographicView`` + ``ViewPoint`` (Commit 3), ``ViewFace`` (D5.3)
- ``LinearDimension`` (Commit 5)
- SVG backend (Commit 4)
- One built-in Y14.1 title-block template (Commit 4)
- ``kenforma draw`` CLI (Commit 2)

D3+ adds the other view types, the other dimension types, PDF output,
GD&T, LaTeX backend, DXF, and release-mode hash enforcement. See
``docs/drawings-architecture.md`` for the full phasing.
"""

import importlib

from kenforma.drawing.dwg import (
    DWGFormatError,
    DWGRoundTripRefused,
    FIRST_SLICE_MAGIC,
    FIRST_SLICE_VERSION,
    entity_census,
    import_dwg,
    read_first_slice_dwg,
    write_first_slice_dwg,
)

# The rest resolve on first use and are then stored on this module.
# ``from kenforma.drawing import Name`` calls ``__getattr__``. The DWG
# names above stay in this module's dict: ``test_dwg_names_import_from_the_drawing_package``
# reads ``__dict__`` and a lazy name fails that check. Importing
# ``kenforma.drawing.view.orthographic`` therefore loads this light
# reader and not the sheet, the annotations, or the other view types.
_LAZY = {
    'Drawing': 'kenforma.drawing.document',
    'DrawingMetadata': 'kenforma.drawing.document',
    'DrawingSheet': 'kenforma.drawing.document',
    'PartRef': 'kenforma.drawing.document',
    'ReleaseInfo': 'kenforma.drawing.document',
    'View': 'kenforma.drawing.document',
    'Annotation': 'kenforma.drawing.document',
    'PartLoadError': 'kenforma.drawing.document',
    'PartHashMismatchError': 'kenforma.drawing.document',
    'Revision': 'kenforma.drawing.revision',
    'ORIGINAL_ISSUE': 'kenforma.drawing.revision',
    'next_revision_letter': 'kenforma.drawing.revision',
    'validate_revision_letter': 'kenforma.drawing.revision',
    'Sheet': 'kenforma.drawing.sheet',
    'CONTINUATION_TITLE_BLOCK': 'kenforma.drawing.sheet',
    'INCH_TO_MM': 'kenforma.drawing.sheet',
    'parse_scale_ratio': 'kenforma.drawing.sheet',
    'AssemblyView': 'kenforma.drawing.view',
    'AuxiliaryView': 'kenforma.drawing.view',
    'DetailView': 'kenforma.drawing.view',
    'OrthographicView': 'kenforma.drawing.view',
    'SectionView': 'kenforma.drawing.view',
    'ViewPoint': 'kenforma.drawing.view',
    'ViewFace': 'kenforma.drawing.view',
    'FaceRegion': 'kenforma.drawing.view',
    'HiddenLineData': 'kenforma.drawing.view',
    'HLRError': 'kenforma.drawing.view',
    'HLRUnavailableError': 'kenforma.drawing.view',
    'UnboundFaceError': 'kenforma.drawing.view',
    'UnknownEndpointError': 'kenforma.drawing.view',
    'InvalidBreakError': 'kenforma.drawing.view',
    'InvalidCropError': 'kenforma.drawing.view',
    'EmptyCropWarning': 'kenforma.drawing.view',
    'LinearDimension': 'kenforma.drawing.annotation',
    'DiameterDimension': 'kenforma.drawing.annotation',
    'OriginDimension': 'kenforma.drawing.annotation',
    'ChainDimension': 'kenforma.drawing.annotation',
    'Tolerance': 'kenforma.drawing.annotation',
    'LimitTol': 'kenforma.drawing.annotation',
    'BilateralTol': 'kenforma.drawing.annotation',
    'UnilateralTol': 'kenforma.drawing.annotation',
    'DEFAULT_TOLERANCE': 'kenforma.drawing.annotation',
    'DimUnits': 'kenforma.drawing.annotation.units',
    'AutodimRun': 'kenforma.drawing.autodim_api',
    'autodim_for_kendraw': 'kenforma.drawing.autodim_api',
    'DrawResult': 'kenforma.drawing._runner',
    'draw_kendraw_file': 'kenforma.drawing._runner',
    'draw_drawing': 'kenforma.drawing._runner',
    'rebuild_report': 'kenforma.drawing.rebuild_report',
    'repin_after_review': 'kenforma.drawing.rebuild_report',
    'ASME_Y14_5': 'kenforma.drawing.templates_and_dxf2013',
    'BOMRow': 'kenforma.drawing.templates_and_dxf2013',
    'DXFDimensionSpec': 'kenforma.drawing.templates_and_dxf2013',
    'DrawingTemplate': 'kenforma.drawing.templates_and_dxf2013',
    'ISO_128': 'kenforma.drawing.templates_and_dxf2013',
    'RevisionRow': 'kenforma.drawing.templates_and_dxf2013',
    'STANDARDS_PACKS': 'kenforma.drawing.templates_and_dxf2013',
    'STANDARD_SHEET_SIZES_MM': 'kenforma.drawing.templates_and_dxf2013',
    'StandardsPack': 'kenforma.drawing.templates_and_dxf2013',
    'TitleBlockSpec': 'kenforma.drawing.templates_and_dxf2013',
    'ViewPlacementSpec': 'kenforma.drawing.templates_and_dxf2013',
    'export_dxf2013_dimensions': 'kenforma.drawing.templates_and_dxf2013',
    'resolve_standards_pack': 'kenforma.drawing.templates_and_dxf2013',
    'BOMTable': 'kenforma.drawing.tables',
    'RevisionEntry': 'kenforma.drawing.tables',
    'RevisionTable': 'kenforma.drawing.tables',
    'HoleTableEntry': 'kenforma.drawing.tables',
    'HoleTable': 'kenforma.drawing.tables',
}

__all__ = [
    # document.py
    'Drawing',
    'DrawingMetadata',
    'DrawingSheet',
    'PartRef',
    'ReleaseInfo',
    'View',
    'Annotation',
    'PartLoadError',
    'PartHashMismatchError',
    # revision.py
    'Revision',
    'ORIGINAL_ISSUE',
    'next_revision_letter',
    'validate_revision_letter',
    # sheet.py
    'Sheet',
    'CONTINUATION_TITLE_BLOCK',
    'INCH_TO_MM',
    'parse_scale_ratio',
    # view/ — all four view types, so a .kendraw can name any of them
    # in the one import it already writes. Two of them were reachable
    # only from kenforma.drawing.view, which made
    # `from kenforma.drawing import SectionView` — the obvious line
    # after writing `OrthographicView` on the line above — an
    # ImportError.
    # AuxiliaryView is additive. PR #2577 also edits this re-export list.
    'AssemblyView',
    'AuxiliaryView',
    'DetailView',
    'OrthographicView',
    'SectionView',
    'ViewPoint',
    'ViewFace',
    'FaceRegion',
    'HiddenLineData',
    'HLRError',
    'HLRUnavailableError',
    'UnboundFaceError',
    'UnknownEndpointError',
    'InvalidBreakError',
    'InvalidCropError',
    'EmptyCropWarning',
    # annotation/
    'LinearDimension',
    'DiameterDimension',
    'OriginDimension',
    'ChainDimension',
    'Tolerance',
    'LimitTol',
    'BilateralTol',
    'UnilateralTol',
    'DEFAULT_TOLERANCE',
    'DimUnits',
    # autodim_api.py
    'AutodimRun',
    'autodim_for_kendraw',
    # _runner.py
    'DrawResult',
    'draw_kendraw_file',
    'draw_drawing',
    # rebuild_report.py — bound lazily so a bare import of this
    # package does not load the snapshot/diff worker.
    'rebuild_report',
    'repin_after_review',
    # dwg.py — first-slice KF1DWG. Bound above, not via __getattr__:
    # ``test_dwg_names_import_from_the_drawing_package`` reads the
    # module dict. A name that is only in __all__ fails that check.
    'DWGFormatError',
    'DWGRoundTripRefused',
    'FIRST_SLICE_MAGIC',
    'FIRST_SLICE_VERSION',
    'entity_census',
    'import_dwg',
    'read_first_slice_dwg',
    'write_first_slice_dwg',
    # templates_and_dxf2013.py
    'ASME_Y14_5',
    'BOMRow',
    'DXFDimensionSpec',
    'DrawingTemplate',
    'ISO_128',
    'RevisionRow',
    'STANDARDS_PACKS',
    'STANDARD_SHEET_SIZES_MM',
    'StandardsPack',
    'TitleBlockSpec',
    'ViewPlacementSpec',
    'export_dxf2013_dimensions',
    'resolve_standards_pack',
    # tables.py
    'BOMTable',
    'RevisionEntry',
    'RevisionTable',
    'HoleTableEntry',
    'HoleTable',
]


def __getattr__(name):
    """Expose the auto-dim entry point without importing it eagerly.

    ``autodim_for_kendraw`` pulls in the rules and the catalog. The
    optional model polish was removed before the public release
    (2026-09-26). Importing that chain every time
    anything touches ``kenforma.drawing`` would make ``Drawing`` and
    ``Sheet`` pay for a pipeline most callers never run, so it is
    resolved on first use instead.
    """
    module_name = _LAZY.get(name)
    if module_name is None:
        raise AttributeError(f'module {__name__!r} has no attribute {name!r}')
    value = getattr(importlib.import_module(module_name), name)
    globals()[name] = value
    return value


def __dir__():
    return sorted(set(globals()) | set(_LAZY))
