"""
kenforma.features.smooth_union
==============================
Self-registering plugin for ``kind='smooth_union'`` (Monolith Burn-Down Wave 16).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional, Union

from kenforma.features.registry import FeatureSpec, register_feature

if TYPE_CHECKING:
    from kenforma.part import FeatureNode


def smooth_union(
    self,
    a: 'FeatureNode',
    b: 'FeatureNode',
    blend_radius: Union[float, object] = 0.1,
    name: Optional[str] = None,
) -> 'FeatureNode':
    """
    Smooth boolean union with blended transition.

    Unique to SDF representation — produces a smooth fillet-like
    blend between two solids without a separate fillet operation.

    Not built this slice. Evaluate / STEP export raises
    ``FeatureBuildError`` rather than warn-and-write. Use
    ``Part.union`` for a sharp weld, or a fillet on the
    resulting edges.

    Parameters
    ----------
    blend_radius : float or Quantity
        Blend radius in ambient length units.
    """
    from kenforma.part import FeatureNode

    self._require_live_feature(a)
    self._require_live_feature(b)
    feature_name = name or self._auto_name('SmoothUnion')
    node = FeatureNode(
        name=feature_name,
        kind='smooth_union',
        params={
            'a': a.name,
            'b': b.name,
            'blend_radius_si': self._to_si_length(
                blend_radius,
                _method='Part.smooth_union',
                _arg_name='blend_radius',
            ),
        },
        children=[a, b],
    )
    return self._register_feature(node)


def propagate_smooth_union(reg, node, part):
    """Smooth union is refused at build time; no faces propagated."""
    return None


SMOOTH_UNION_SPEC = register_feature(FeatureSpec(
    kind='smooth_union',
    part_method='smooth_union',
    part_builder=smooth_union,
    propagate=propagate_smooth_union,
    occ_eval=None,
    format_spec_shipped=False,
    modifies_faces=False,
))
