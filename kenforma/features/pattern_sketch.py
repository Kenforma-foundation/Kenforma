"""
kenforma.features.pattern_sketch
================================
Self-registering plugin for ``kind='pattern_sketch'`` (Monolith Burn-Down Wave 14).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional, Union

from kenforma.features.registry import FeatureSpec, register_feature
from kenforma.geometry.pattern_driven import (
    NO_SKETCH_POINTS,
    collect_author_points,
    unknown_feature,
)

if TYPE_CHECKING:
    from kenforma.part import FeatureNode


def _resolve_pattern_seed(part, feature, method: str):
    """Live seed feature, or the exact unknown-feature refusal."""
    from kenforma.part import FeatureNode

    if isinstance(feature, FeatureNode):
        part._require_live_feature(feature)
        return feature
    if isinstance(feature, str):
        node = part.get_feature(feature)
        if node is None:
            raise ValueError(unknown_feature(method, feature))
        return node
    raise ValueError(unknown_feature(method, feature))


def pattern_sketch(
    self,
    feature: Union['FeatureNode', str],
    sk_points,
    *,
    name: Optional[str] = None,
) -> 'FeatureNode':
    """Place copies of ``feature`` at sketch points.

    ``sk_points`` is a sketch (every user point except the origin),
    a sequence of ``SketchPoint``s, or world-SI point triples.
    Instance 0 is the seed; the other points are translations of
    ``P_i − P_0``.
    """
    from kenforma.part import FeatureNode

    seed = _resolve_pattern_seed(self, feature, 'pattern_sketch')
    sketch_name, point_names, points_si = collect_author_points(
        self, sk_points)
    if len(points_si) < 2:
        raise ValueError(NO_SKETCH_POINTS)
    feature_name = name or self._auto_name('SkPat')
    params = {
        'feature': seed.name,
        'sketch': sketch_name,
        'points': list(point_names) if point_names else None,
        'count': len(points_si),
    }
    if sketch_name is None:
        params['points_si'] = [list(p) for p in points_si]
    node = FeatureNode(
        name=feature_name,
        kind='pattern_sketch',
        params=params,
        children=[seed],
    )
    return self._register_feature(node)


def propagate_pattern_sketch(reg, node, part):
    """Propagate named faces for ``kind='pattern_sketch'``."""
    from kenforma.geometry._propagation import _pattern_propagate

    _pattern_propagate(reg, node, part, 'pattern_sketch')


def eval_pattern_sketch(evaluator, node, params, current_solid):
    """Lazy OCC evaluator hook for ``kind='pattern_sketch'``."""
    return evaluator._apply_pattern_driven(node, params, current_solid)


PATTERN_SKETCH_SPEC = register_feature(FeatureSpec(
    kind='pattern_sketch',
    part_method='pattern_sketch',
    part_builder=pattern_sketch,
    propagate=propagate_pattern_sketch,
    occ_eval='kenforma.features.pattern_sketch:eval_pattern_sketch',
    format_spec_shipped=True,
    modifies_faces=False,
))
