"""
kenforma.features.delete_face
=============================
Self-registering plugin for ``kind='delete_face'`` (Monolith Burn-Down Wave 6).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import Optional, TYPE_CHECKING

from kenforma.features.registry import FeatureSpec, register_feature

if TYPE_CHECKING:
    from kenforma.part import FeatureNode


def delete_face(
    self,
    faces,
    *,
    name: Optional[str] = None,
) -> 'FeatureNode':
    """Delete named face(s) and heal the solid.

    Adjacent faces extend to close the hole. A result that is
    not a closed solid raises at export rather than writing an
    open shell.

        part.delete_face('Chamfer1.side_0.chamfer', name='Unchamfer')
        part.delete_face(['Boss.side_0'])

    A missing or inactive face is refused here.
    """
    from kenforma.part import FeatureNode
    from kenforma.part.face_ops import collect_face_ids

    ids = collect_face_ids(self, faces, method='delete_face')
    feature_name = name or self._auto_name('DeleteFace')
    node = FeatureNode(
        name=feature_name,
        kind='delete_face',
        params={'faces': ids},
    )
    return self._register_feature(node)


def propagate_delete_face(reg, node, part):
    """Deleted faces become REMOVED. Healing adds no new names."""
    from kenforma.geometry._propagation import _remove

    for ident in (node.params or {}).get('faces') or ():
        _remove(reg, ident, node.name)


DELETE_FACE_SPEC = register_feature(FeatureSpec(
    kind='delete_face',
    part_method='delete_face',
    part_builder=delete_face,
    propagate=propagate_delete_face,
    occ_eval='kenforma.export._step.face_ops:build_delete_face',
    format_spec_shipped=True,
    modifies_faces=True,
))
