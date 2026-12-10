"""
kenforma.drawing.view
=====================
View types — orthographic projection in D2, section/detail/auxiliary
in D3.

Public exports:
- ``OrthographicView``        — top / front / right / left / etc.
- ``SectionView``             — orthographic view through a cutting plane
- ``AssemblyView``            — every instance of a solved assembly, one pass
- ``DetailView``              — magnified view of a 3D region
- ``AuxiliaryView``           — true-size view of an inclined face
- ``ViewPoint``               — symbolic 2D point in a view (lazy resolution)
- ``ViewFace``  / ``FaceRegion`` — symbolic 2D *surface* in a view, the
  anchor a feature control frame uses (D5.3)
- ``HiddenLineData``          — OCC HLR output: edge categories + face binding
- ``PROJECTION_DIRECTIONS``   — name → unit vector camera direction
- Error types: ``HLRError``, ``HLRUnavailableError``,
  ``UnboundFaceError``, ``UnknownEndpointError``,
  ``InvalidBreakError``, ``InvalidCropError``,
  ``EmptyCropWarning``
"""

import importlib

# Same rule as ``kenforma.drawing``: a caller that imports
# ``orthographic`` directly must not also import assembly, section,
# and detail through this package.
_LAZY = {
    'OrthographicView': 'kenforma.drawing.view.orthographic',
    'ViewPoint': 'kenforma.drawing.view.orthographic',
    'ViewCircle': 'kenforma.drawing.view.orthographic',
    'ViewFace': 'kenforma.drawing.view.orthographic',
    'FaceRegion': 'kenforma.drawing.view.orthographic',
    'FACE_REGION_FROM_POLYLINES': 'kenforma.drawing.view.orthographic',
    'FACE_REGION_FROM_EDGES': 'kenforma.drawing.view.orthographic',
    'PROJECTION_DIRECTIONS': 'kenforma.drawing.view.orthographic',
    'UnboundFaceError': 'kenforma.drawing.view.orthographic',
    'UnknownEndpointError': 'kenforma.drawing.view.orthographic',
    'AssemblyView': 'kenforma.drawing.view.assembly',
    'InstanceEdge': 'kenforma.drawing.view.assembly',
    'InstanceFace': 'kenforma.drawing.view.assembly',
    'project_assembly': 'kenforma.drawing.view.assembly',
    'SectionView': 'kenforma.drawing.view.section',
    'EmptyCropWarning': 'kenforma.drawing.view.section',
    'DetailView': 'kenforma.drawing.view.detail',
    'AuxiliaryView': 'kenforma.drawing.view.auxiliary',
    'InvalidBreakError': 'kenforma.drawing.view.break_crop',
    'InvalidCropError': 'kenforma.drawing.view.break_crop',
    'ViewBreak': 'kenforma.drawing.view.break_crop',
    'ViewCrop': 'kenforma.drawing.view.break_crop',
    'HiddenLineData': 'kenforma.drawing.view._hidden_line',
    'HLRError': 'kenforma.drawing.view._hidden_line',
    'HLRUnavailableError': 'kenforma.drawing.view._hidden_line',
}

__all__ = [
    'OrthographicView',
    'SectionView',
    'EmptyCropWarning',
    'AssemblyView',
    'InstanceFace',
    'InstanceEdge',
    'project_assembly',
    'DetailView',
    'AuxiliaryView',
    'ViewPoint',
    'ViewCircle',
    'ViewFace',
    'FaceRegion',
    'FACE_REGION_FROM_POLYLINES',
    'FACE_REGION_FROM_EDGES',
    'PROJECTION_DIRECTIONS',
    'HiddenLineData',
    'HLRError',
    'HLRUnavailableError',
    'UnboundFaceError',
    'UnknownEndpointError',
    'InvalidBreakError',
    'InvalidCropError',
]


def __getattr__(name):
    module_name = _LAZY.get(name)
    if module_name is None:
        raise AttributeError(f'module {__name__!r} has no attribute {name!r}')
    value = getattr(importlib.import_module(module_name), name)
    globals()[name] = value
    return value


def __dir__():
    return sorted(set(globals()) | set(_LAZY))
