"""
kenforma.features.surface_extend
================================
Self-registering plugin for ``kind='surface_extend'`` (Monolith Burn-Down Wave 7).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import Optional, TYPE_CHECKING

from kenforma.features.registry import FeatureSpec, register_feature

if TYPE_CHECKING:
    from kenforma.part import FeatureNode


def surface_extend(
    self,
    surface,
    edges,
    distance,
    *,
    mode: str = 'same',
    name: Optional[str] = None,
) -> 'FeatureNode':
    """Grow chosen free straight edges of a planar surface body.

    ``edges`` is a list of ``<face>.edge_<k>`` identifiers on
    that body's faces. ``distance`` is a positive length.
    ``mode='same'`` moves each picked edge outward in the face
    plane; ``mode='linear'`` is accepted as a keyword and
    refused. Planar faces only; at most one edge per face.
    The target is consumed. Grown faces are ``<name>.side_<i>``
    in the host's face order when OCC measured the count.
    Without OCC the call registers as one ``<name>.face`` and
    the build refuses only if a stored ``n_faces`` differs.

        part.surface_extend(wall, ['Wall.side_0.edge_0'],
                            5 * mm, name='Ext')
    """
    from kenforma.part import FeatureNode
    from kenforma.part.active import _NON_SOLID_KINDS
    from kenforma.part.surfaces import (
        BODY_KIND_SURFACE,
        EXTEND_BAD_MODE,
        EXTEND_MODE_NOT_V1,
        EXTEND_MODES,
        EXTEND_NONPOSITIVE,
        EXTEND_REFERENCE_TARGET,
        EXTEND_SOLID_TARGET,
        _finite_positive,
        _is_surface_body,
        _name_echo,
        _preflight_result,
        collect_extend_edges,
        resolve_surface_name,
    )

    preview = name or self._next_auto_name('SurfaceExtend')
    surf_name = resolve_surface_name(self, surface)
    if not _is_surface_body(self, surf_name):
        kind = getattr(self.get_feature(surf_name), 'kind', None)
        refusal = (EXTEND_REFERENCE_TARGET if kind in _NON_SOLID_KINDS
                   else EXTEND_SOLID_TARGET)
        raise TypeError(refusal.format(
            name=preview, surface=_name_echo(surf_name)))
    distance_si = self._to_si_length(
        distance, _method='Part.surface_extend',
        _arg_name='distance')
    if distance_si is None or not _finite_positive(distance_si):
        raise ValueError(EXTEND_NONPOSITIVE.format(
            distance=str(distance).replace('\u03bc', '\u00b5')))
    if mode == 'linear':
        raise ValueError(EXTEND_MODE_NOT_V1.format(mode=mode))
    if mode not in EXTEND_MODES:
        raise ValueError(EXTEND_BAD_MODE.format(mode=mode))
    ids = collect_extend_edges(self, edges, surf_name, preview)
    n_faces = _preflight_result(
        'preflight_surface_extend', self,
        surf_name, ids, float(distance_si), preview)
    feature_name = name or self._auto_name('SurfaceExtend')
    params = {
        'surface': surf_name,
        'edges': ids,
        'distance_si': float(distance_si),
        'mode': 'same',
        'body_kind': BODY_KIND_SURFACE,
    }
    if n_faces is not None:
        params['n_faces'] = int(n_faces)
    node = FeatureNode(
        name=feature_name,
        kind='surface_extend',
        params=params,
    )
    return self._register_feature(node)


def propagate_surface_extend(reg, node, part):
    """The grown piece is ``side_<i>``; the target's names are REMOVED."""
    from kenforma.geometry._propagation import _add, _prefixed_identifiers, _remove, _stem

    params = node.params or {}
    target = params.get('surface')
    if target:
        for ident in _prefixed_identifiers(reg, target):
            _remove(reg, ident, node.name)
    n_faces = params.get('n_faces')
    stem = _stem(node)
    if n_faces is None:
        _add(reg, f'{stem}.face', node.name)
        return
    for i in range(int(n_faces)):
        _add(reg, f'{stem}.side_{i}', node.name)


SURFACE_EXTEND_SPEC = register_feature(FeatureSpec(
    kind='surface_extend',
    part_method='surface_extend',
    part_builder=surface_extend,
    propagate=propagate_surface_extend,
    occ_eval='kenforma.export._step.surfaces:build_surface_extend',
    format_spec_shipped=True,
    modifies_faces=False,
))
