"""
kenforma.features.mirror
========================
Self-registering plugin for ``kind='mirror'`` (Monolith Burn-Down Wave 15).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional, Union

from kenforma.features.registry import FeatureSpec, register_feature

if TYPE_CHECKING:
    from kenforma.part import FeatureNode, ReferencePlane


def mirror(
    self,
    feature: 'FeatureNode',
    plane: Union['ReferencePlane', 'FeatureNode'] = None,
    name: Optional[str] = None,
) -> 'FeatureNode':
    """Mirror a feature about a plane.

    The copy is fused (or cut) into the solid the same way a
    pattern instance is. Supported planes are ``XY_plane``,
    ``XZ_plane``, ``YZ_plane``, ``offset_plane`` of those, and
    any plane that carries a placed frame: a datum
    (``plane_through_axis`` / ``plane_through_points`` /
    ``plane_normal_to_curve``, or an offset of one) or
    ``plane_from_face``, at any angle. Such a plane is stored as
    ``plane_origin_si`` / ``plane_normal``, so a 45 degree datum
    stays 45 degrees and is never read as an XY offset.
    A face used as a plane is accepted into the tree and refused
    at build time — guessed geometry is worse than a named refusal.

    Limitations of this slice are in the evaluator: a seed that
    builds no shape (a boolean, a face-as-plane) raises
    ``FeatureBuildError`` rather than exporting a part without the
    feature its author asked for.
    """
    from kenforma.part import FeatureNode, ReferencePlane

    self._require_live_feature(feature)
    if isinstance(plane, FeatureNode):
        self._require_live_feature(plane)
    feature_name = name or self._auto_name('Mir')
    plane = plane or self.XZ_plane
    plane_kind = None
    plane_offset_si = 0.0
    sketch_plane = getattr(plane, 'plane', None)
    if sketch_plane is not None:
        plane_kind = getattr(sketch_plane, 'value', None)
        try:
            plane_offset_si = float(getattr(plane, 'offset', 0.0) or 0.0)
        except (TypeError, ValueError):
            plane_offset_si = 0.0
    source_face = None
    if isinstance(plane, ReferencePlane) and plane.source_face:
        source_face = plane.source_face
    params = {
        'feature': feature.name,
        'plane': str(plane),
        'plane_kind': plane_kind,
        'plane_offset_si': plane_offset_si,
    }
    frame = (
        getattr(plane, 'frame', None)
        if isinstance(plane, ReferencePlane) else None
    )
    if frame is not None:
        # The frame is the authority; plane_kind is only its enum
        # dummy (XY for a tilted datum) and must not be built.
        params['plane_origin_si'] = tuple(float(c) for c in frame.origin)
        params['plane_normal'] = tuple(float(c) for c in frame.normal)
    node = FeatureNode(
        name=feature_name,
        kind='mirror',
        params=params,
        children=[feature],
        plane_source_face=source_face,
    )
    return self._register_feature(node)


def propagate_mirror(reg, node, part):
    """Mirror clones the faces of the mirrored feature, prefixed with
    the mirror feature name.
    """
    from kenforma.geometry._propagation import _add, _stem, _subtree_identifiers

    feat = node.params.get('feature')
    if feat is not None:
        feature_names = [feat]
    else:
        feature_names = node.params.get('features', [])
    for feat_name in feature_names:
        source_identifiers = _subtree_identifiers(
            reg, part, feat_name, owner=node)
        for src_id in source_identifiers:
            mirror_id = f'{_stem(node)}.{src_id}'
            src_face = reg.get(src_id)
            _add(reg, mirror_id, src_face.created_by, status=src_face.status)


def eval_mirror(evaluator, node, params, current_solid):
    """Lazy OCC evaluator hook for ``kind='mirror'``."""
    return evaluator._apply_mirror(node, params, current_solid)


MIRROR_SPEC = register_feature(FeatureSpec(
    kind='mirror',
    part_method='mirror',
    part_builder=mirror,
    propagate=propagate_mirror,
    occ_eval='kenforma.features.mirror:eval_mirror',
    format_spec_shipped=True,
    modifies_faces=False,
))
