"""
kenforma.features.surface_extrude
=================================
Self-registering plugin for ``kind='surface_extrude'`` (Monolith Burn-Down Wave 7).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import Optional, TYPE_CHECKING, Union

from kenforma.features.registry import FeatureSpec, register_feature

if TYPE_CHECKING:
    from kenforma.part import FeatureNode
    from kenforma.sketch import Sketch


def surface_extrude(
    self,
    sketch_or_func: Union['Sketch', object],
    depth,
    direction: str = '+Z',
    symmetric: bool = False,
    name: Optional[str] = None,
) -> 'FeatureNode':
    """Extrude a sketch into an open surface body.

    The sketch may be open or closed. The profile is swept as a
    wire (not a filled face), so a closed rectangle becomes a
    tube of side faces and an open line becomes one face.
    The result is a surface body, not a solid.

        part.surface_extrude(profile, depth=10 * mm, name='Wall')
    """
    from kenforma.part import FeatureNode
    from kenforma.part.surfaces import (
        BODY_KIND_SURFACE,
        NO_SURFACE_SKETCH,
        NONPOSITIVE_DEPTH,
        _finite_positive,
    )

    depth_si = self._to_si_length(
        depth, _method='Part.surface_extrude', _arg_name='depth')
    if (depth_si is None or not _finite_positive(depth_si)):
        raise ValueError(NONPOSITIVE_DEPTH)

    feature_name = self._name_planar_feature(
        name, 'Surface', sketch_or_func,
        refs=(sketch_or_func,), verb='surface_extrude')
    sk = self._resolve_sketch(sketch_or_func)
    if sk is None:
        raise TypeError(NO_SURFACE_SKETCH)
    self._require_profile(
        sk, _method='Part.surface_extrude', _arg_name='sketch')

    node = FeatureNode(
        name=feature_name,
        kind='surface_extrude',
        params={
            'sketch': sk.name if sk else 'unknown',
            'depth_si': float(depth_si),
            'direction': direction,
            'symmetric': bool(symmetric),
            'body_kind': BODY_KIND_SURFACE,
        },
    )
    return self._register_feature(node)


def propagate_surface_extrude(reg, node, part):
    """A surface extrude names one ``side_<i>`` per profile segment."""
    from kenforma.geometry._propagation import _add, _stem, _surface_extrude_n_faces

    n_faces = _surface_extrude_n_faces(node, part)
    if n_faces is None:
        _add(reg, f'{_stem(node)}.face', node.name)
        return
    for i in range(n_faces):
        _add(reg, f'{_stem(node)}.side_{i}', node.name)


SURFACE_EXTRUDE_SPEC = register_feature(FeatureSpec(
    kind='surface_extrude',
    part_method='surface_extrude',
    part_builder=surface_extrude,
    propagate=propagate_surface_extrude,
    occ_eval='kenforma.export._step.surfaces:build_surface_extrude',
    format_spec_shipped=True,
    modifies_faces=False,
))
