"""
kenforma.features.surface_trim
==============================
Self-registering plugin for ``kind='surface_trim'`` (Monolith Burn-Down Wave 5).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import Optional, TYPE_CHECKING

from kenforma.features.registry import FeatureSpec, register_feature

if TYPE_CHECKING:
    from kenforma.part import FeatureNode


def surface_trim(
    self,
    target,
    tool,
    *,
    keep,
    name: Optional[str] = None,
) -> 'FeatureNode':
    """Split a surface body with a planar tool and keep one piece.

    ``keep`` is a point of three length Quantities on the piece
    to keep. The tool must be all planar faces and must cut the
    target. A miss, a touch (no new face), a face lying in a
    tool plane, a keep point off the surface, and a keep point
    on the cut are refused. The target is consumed; the tool
    keeps its names. Kept faces are ``<name>.side_<i>`` in
    centre x, then y, then z order when OCC measured the
    count. Without OCC the call registers as one ``<name>.face``
    and the build refuses.

        part.surface_trim(wall, cutter, keep=(5 * mm, 0 * mm, 5 * mm),
                          name='Trim')
    """
    from kenforma.part import FeatureNode
    from kenforma.part.surfaces import (
        BODY_KIND_SURFACE,
        TRIM_NO_SURFACE,
        TRIM_NO_TOOL,
        TRIM_SAME,
        _is_surface_body,
        _name_echo,
        _preflight_result,
        resolve_surface_name,
    )

    keep_si = self._point3(
        keep, method='Part.surface_trim', arg='keep')
    preview = name or self._next_auto_name('SurfaceTrim')
    surf_name = resolve_surface_name(self, target)
    tool_name = resolve_surface_name(self, tool)
    if not _is_surface_body(self, surf_name):
        raise ValueError(TRIM_NO_SURFACE.format(
            name=preview, surface=_name_echo(surf_name)))
    if not _is_surface_body(self, tool_name):
        raise ValueError(TRIM_NO_TOOL.format(
            name=preview, tool=_name_echo(tool_name)))
    if surf_name == tool_name:
        raise ValueError(TRIM_SAME.format(
            name=preview, surf=surf_name))
    n_faces = _preflight_result(
        'preflight_surface_trim', self,
        surf_name, tool_name, tuple(float(c) for c in keep_si),
        preview)
    feature_name = name or self._auto_name('SurfaceTrim')
    params = {
        'surface': surf_name,
        'trim_tool': tool_name,
        'keep_si': [float(c) for c in keep_si],
        'body_kind': BODY_KIND_SURFACE,
    }
    if n_faces is not None:
        params['n_faces'] = int(n_faces)
    node = FeatureNode(
        name=feature_name,
        kind='surface_trim',
        params=params,
    )
    return self._register_feature(node)


def propagate_surface_trim(reg, node, part):
    """The kept piece is ``side_<i>``; the target's names are REMOVED."""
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


SURFACE_TRIM_SPEC = register_feature(FeatureSpec(
    kind='surface_trim',
    part_method='surface_trim',
    part_builder=surface_trim,
    propagate=propagate_surface_trim,
    occ_eval='kenforma.export._step.surfaces:build_surface_trim',
    format_spec_shipped=True,
    modifies_faces=False,
))
