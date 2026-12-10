"""
kenforma.features.replace_face
==============================
Self-registering plugin for ``kind='replace_face'`` (Monolith Burn-Down Wave 3).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import Optional, TYPE_CHECKING

from kenforma.features.registry import FeatureSpec, register_feature

if TYPE_CHECKING:
    from kenforma.part import FeatureNode


def replace_face(
    self,
    old,
    new,
    *,
    name: Optional[str] = None,
) -> 'FeatureNode':
    """Replace a solid face with a surface (SolidWorks Replace Face).

    The surface must intersect the solid. A miss is refused.
    A surface that only partially covers or merely touches the
    old face is refused. A cut that is not bounded by the old
    face and its neighbouring sides is refused. A cut that
    leaves more than one body to keep is refused.

        part.replace_face('Box.top', cutter, name='Trim')
    """
    from kenforma.part import FeatureNode
    from kenforma.part.face_ops import collect_face_ids
    from kenforma.part.surfaces import (
        REPLACE_NO_SURFACE,
        _refuse_bodiless_operand,
        resolve_surface_name,
    )

    ids = collect_face_ids(self, old, method='replace_face')
    if len(ids) != 1:
        raise ValueError(
            'Part.replace_face(old=...) needs exactly one named face.'
        )
    surface_name = resolve_surface_name(self, new)
    _refuse_bodiless_operand(
        self, REPLACE_NO_SURFACE,
        name or self._next_auto_name('ReplaceFace'), surface_name)
    feature_name = name or self._auto_name('ReplaceFace')
    node = FeatureNode(
        name=feature_name,
        kind='replace_face',
        params={
            'face': ids[0],
            'surface': surface_name,
        },
    )
    return self._register_feature(node)


def propagate_replace_face(reg, node, part):
    """The replaced host face is REMOVED. The surface is consumed."""
    from kenforma.geometry._propagation import _remove

    ident = (node.params or {}).get('face')
    if ident:
        _remove(reg, ident, node.name)


REPLACE_FACE_SPEC = register_feature(FeatureSpec(
    kind='replace_face',
    part_method='replace_face',
    part_builder=replace_face,
    propagate=propagate_replace_face,
    occ_eval='kenforma.export._step.surfaces:build_replace_face',
    format_spec_shipped=True,
    modifies_faces=True,
))
