"""
kenforma.features.delete_body
=============================
Self-registering plugin for ``kind='delete_body'`` (Monolith Burn-Down Wave 4).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import Optional, TYPE_CHECKING

from kenforma.features.registry import FeatureSpec, register_feature

if TYPE_CHECKING:
    from kenforma.part import FeatureNode


def delete_body(
    self,
    body,
    *,
    name: Optional[str] = None,
) -> 'FeatureNode':
    """Remove a named body. Refuses when it is the only solid.

        part.delete_body('Halves.negative')
    """
    from kenforma.part import FeatureNode
    from kenforma.part.multibody import (
        DELETE_NEEDS_BODY,
        ONLY_BODY,
        named_bodies,
        resolve_body_name,
    )

    if body is None:
        raise TypeError(DELETE_NEEDS_BODY)
    if not isinstance(body, str):
        self._require_live_feature(body)
    body_id = resolve_body_name(self, body, op='delete_body')
    live = named_bodies(self)
    if len(live) <= 1:
        raise ValueError(ONLY_BODY.format(body=body_id))
    feature_name = name or self._auto_name('Delete')
    node = FeatureNode(
        name=feature_name,
        kind='delete_body',
        params={'body': body_id},
    )
    return self._register_feature(node)


def propagate_delete_body(reg, node, part):
    """Deleted body faces leave the published set."""
    return None


DELETE_BODY_SPEC = register_feature(FeatureSpec(
    kind='delete_body',
    part_method='delete_body',
    part_builder=delete_body,
    propagate=propagate_delete_body,
    occ_eval='kenforma.geometry.multibody:build_delete_body',
    format_spec_shipped=True,
    modifies_faces=True,
))
