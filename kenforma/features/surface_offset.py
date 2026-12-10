"""
kenforma.features.surface_offset
================================
Self-registering plugin for ``kind='surface_offset'`` (Monolith Burn-Down Wave 5).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import Optional, TYPE_CHECKING

from kenforma.features.registry import FeatureSpec, register_feature

if TYPE_CHECKING:
    from kenforma.part import FeatureNode


def surface_offset(
    self,
    face,
    d,
    *,
    name: Optional[str] = None,
) -> 'FeatureNode':
    """Offset a planar named face into a new surface body.

    Planar faces only. Positive ``d`` follows the face normal. The
    host solid or surface is not consumed. A zero or non-finite
    ``d``, a selection that is not exactly one face, and (when OCC
    is available) a non-planar face are refused at this call,
    before any name, hash, or face id changes. The OCC check
    evaluates the current tree once (O(model) per call).

        part.surface_offset('Boss.top', 5 * mm, name='Raised')
    """
    from kenforma.part import FeatureNode
    from kenforma.part.face_ops import collect_face_ids
    from kenforma.part.surfaces import (
        BODY_KIND_SURFACE,
        OFFSET_NO_FACE,
        OFFSET_ZERO,
        _finite_nonzero,
        _preflight_or_pass,
    )

    distance_si = self._to_si_length(
        d, _method='Part.surface_offset', _arg_name='d')
    if distance_si is None or not _finite_nonzero(distance_si):
        raise ValueError(OFFSET_ZERO)
    ids = collect_face_ids(self, face, method='surface_offset')
    if len(ids) != 1:
        raise ValueError(OFFSET_NO_FACE)
    preview = name or self._next_auto_name('SurfaceOffset')
    _preflight_or_pass(
        'preflight_surface_offset', self, ids[0],
        float(distance_si), preview)
    feature_name = name or self._auto_name('SurfaceOffset')
    node = FeatureNode(
        name=feature_name,
        kind='surface_offset',
        params={
            'face': ids[0],
            'distance_si': float(distance_si),
            'body_kind': BODY_KIND_SURFACE,
        },
    )
    return self._register_feature(node)


def propagate_surface_offset(reg, node, part):
    """Offset mints one new surface face. The host keeps its names."""
    from kenforma.geometry._propagation import _add, _stem

    _add(reg, f'{_stem(node)}.face', node.name)


SURFACE_OFFSET_SPEC = register_feature(FeatureSpec(
    kind='surface_offset',
    part_method='surface_offset',
    part_builder=surface_offset,
    propagate=propagate_surface_offset,
    occ_eval='kenforma.export._step.surfaces:build_surface_offset',
    format_spec_shipped=True,
    modifies_faces=False,
))
