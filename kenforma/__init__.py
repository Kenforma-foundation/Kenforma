"""
kenforma — GPU-native, text-driven parametric CAD
Ken (剣) · Forma (Latin) — The blade that shapes

GPU-native, text-driven, git-native parametric CAD.
"""

__version__ = '0.3.0'
__author__  = 'Andrew Duggleby'


_LAZY_EXPORTS = {
    'BooleanBuildError': ('kenforma.export.step', 'BooleanBuildError'),
    'build_surface_loft': ('kenforma.geometry.class_a', 'build_surface_loft'),
    'build_surface_fill': ('kenforma.geometry.class_a', 'build_surface_fill'),
    'project_curve_onto_surface': ('kenforma.geometry.surface_ops', 'project_curve_onto_surface'),
    'split_face_by_curves': ('kenforma.geometry.surface_ops', 'split_face_by_curves'),
    'mirror_surface_symmetric': ('kenforma.geometry.surface_ops', 'mirror_surface_symmetric'),
    'ContinuityReport': ('kenforma.geometry.surface_ops', 'ContinuityReport'),
    'slice_mesh_stations': ('kenforma.geometry.surface_diagnostics', 'slice_mesh_stations'),
    'surface_curvature_diagnostics': ('kenforma.geometry.surface_diagnostics', 'surface_curvature_diagnostics'),
    'CurvatureDiagnostics': ('kenforma.geometry.surface_diagnostics', 'CurvatureDiagnostics'),
}


def __getattr__(name: str):
    """Lazy public API. ``import kenforma`` does not load OCC/STEP."""
    if name in _LAZY_EXPORTS:
        mod_name, attr = _LAZY_EXPORTS[name]
        import importlib
        return getattr(importlib.import_module(mod_name), attr)
    raise AttributeError(f'module {__name__!r} has no attribute {name!r}')


def __dir__():
    return sorted((*globals(), *_LAZY_EXPORTS))
