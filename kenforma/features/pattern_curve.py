"""
kenforma.features.pattern_curve
===============================
Self-registering plugin for ``kind='pattern_curve'`` (Monolith Burn-Down Wave 14).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional, Union

from kenforma.features.registry import FeatureSpec, register_feature
from kenforma.geometry.pattern_driven import (
    NOT_A_CURVE,
    curve_stations,
    require_align,
    require_count,
    resolve_curve,
    resolved_entity_name,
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


def _curve_storage(part, curve, resolved):
    """Serializable ``(curve_name, entity_name)`` for the node params."""
    entity_name = resolved_entity_name(resolved)
    node = getattr(resolved, 'node', None)
    if node is not None:
        return node.name, entity_name
    if getattr(curve, 'kind', None) in ('helix', 'polyline_path', 'sketch'):
        return curve.name, entity_name
    if isinstance(curve, str):
        return curve, entity_name
    sketch = getattr(resolved, 'sketch', None)
    if sketch is not None:
        return getattr(sketch, 'name', None), entity_name
    raise ValueError(NOT_A_CURVE)


def pattern_curve(
    self,
    feature: Union['FeatureNode', str],
    curve,
    count: int = 2,
    *,
    align: str = 'none',
    name: Optional[str] = None,
) -> 'FeatureNode':
    """Copy ``feature`` equally along ``curve``.

    Instance 0 is the seed. Remaining instances sit at equal
    arc-length stations, including the far end of an open curve.
    ``align='tangent'`` rotates each copy so the curve tangent at
    the seed maps onto the tangent at that station.
    """
    from kenforma.part import FeatureNode

    seed = _resolve_pattern_seed(self, feature, 'pattern_curve')
    n = require_count(count)
    align_s = require_align(align)
    resolved = resolve_curve(self, curve)
    geom = getattr(resolved, 'geom', None)
    curve_stations(self, curve, n, entity=geom)
    curve_name, entity_name = _curve_storage(self, curve, resolved)
    feature_name = name or self._auto_name('CrvPat')
    node = FeatureNode(
        name=feature_name,
        kind='pattern_curve',
        params={
            'feature': seed.name,
            'curve': curve_name,
            'entity': entity_name,
            'count': n,
            'align': align_s,
        },
        children=[seed],
    )
    return self._register_feature(node)


def propagate_pattern_curve(reg, node, part):
    """Propagate named faces for ``kind='pattern_curve'``."""
    from kenforma.geometry._propagation import _pattern_propagate

    _pattern_propagate(reg, node, part, 'pattern_curve')


def eval_pattern_curve(evaluator, node, params, current_solid):
    """Lazy OCC evaluator hook for ``kind='pattern_curve'``."""
    return evaluator._apply_pattern_driven(node, params, current_solid)


PATTERN_CURVE_SPEC = register_feature(FeatureSpec(
    kind='pattern_curve',
    part_method='pattern_curve',
    part_builder=pattern_curve,
    propagate=propagate_pattern_curve,
    occ_eval='kenforma.features.pattern_curve:eval_pattern_curve',
    format_spec_shipped=True,
    modifies_faces=False,
))
