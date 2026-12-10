"""
kenforma.features.intersection
==============================
Self-registering plugin for ``kind='intersection'`` (Monolith Burn-Down Wave 17).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from kenforma.features.registry import FeatureSpec, register_feature

if TYPE_CHECKING:
    from kenforma.part import FeatureNode


def intersection(
    self,
    a: 'FeatureNode',
    b: 'FeatureNode',
    name: Optional[str] = None,
) -> 'FeatureNode':
    """Keep only the overlapping volume of two bodies.

    Builds a real solid (``BRepAlgoAPI_Common`` of the two
    operand seeds). An imported (S1) body is a valid operand
    — the Common writes the overlapping solid (or solids),
    not a compound of the pre-boolean import. Overlapping
    solids inside one import are fused to true material
    first. A free face, shell, edge, wire or vertex in the
    same import is refused rather than dropped.
    Disjoint operands refuse
    at evaluate — an empty intersection is not a solid. A
    tangent or coplanar imported Common that fails raises
    :class:`~kenforma.export.BooleanBuildError`.
    """
    from kenforma.part import FeatureNode

    self._require_live_feature(a)
    self._require_live_feature(b)
    feature_name = name or self._auto_name('Inter')
    node = FeatureNode(
        name=feature_name,
        kind='intersection',
        params={'a': a.name, 'b': b.name},
        children=[a, b],
    )
    return self._register_feature(node)


def propagate_intersection_plugin(reg, node, part):
    """Propagate named faces for ``kind='intersection'``."""
    from kenforma.geometry._propagation import propagate_intersection

    return propagate_intersection(reg, node, part)


def eval_intersection(evaluator, node, params, current_solid):
    """Lazy OCC evaluator hook for ``kind='intersection'``."""
    return evaluator._apply_boolean(node, current_solid)


INTERSECTION_SPEC = register_feature(FeatureSpec(
    kind='intersection',
    part_method='intersection',
    part_builder=intersection,
    propagate=propagate_intersection_plugin,
    occ_eval='kenforma.features.intersection:eval_intersection',
    format_spec_shipped=True,
    modifies_faces=False,
))
