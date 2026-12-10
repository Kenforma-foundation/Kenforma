"""
kenforma.features.pattern_fill
==============================
Self-registering plugin for ``kind='pattern_fill'`` (Monolith Burn-Down Wave 14).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional, Union

from kenforma.features.registry import FeatureSpec, register_feature
from kenforma.geometry.pattern_driven import (
    NO_FILL_POINTS,
    fill_stations,
    require_spacing_si,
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


def pattern_fill(
    self,
    feature: Union['FeatureNode', str],
    sketch,
    spacing,
    *,
    name: Optional[str] = None,
) -> 'FeatureNode':
    """Fill a closed sketch with a square grid of copies.

    ``spacing`` is a length Quantity. Points on the grid that sit
    inside the sketch region become instances; the seed is instance
    0 and stays put.
    """
    from kenforma.part import FeatureNode

    seed = _resolve_pattern_seed(self, feature, 'pattern_fill')
    spacing_si = require_spacing_si(self._to_si_length(
        spacing, _method='Part.pattern_fill', _arg_name='spacing'))
    stations = fill_stations(self, sketch, spacing_si)
    if len(stations) < 2:
        raise ValueError(NO_FILL_POINTS)
    sketch_obj = None
    resolve = getattr(self, '_resolve_sketch', None)
    if callable(resolve):
        try:
            sketch_obj = resolve(sketch)
        except LookupError:
            # A miss only (#3727); any other resolver error is a
            # kernel bug and propagates.
            sketch_obj = None
    if sketch_obj is None and getattr(sketch, 'kind', None) == 'sketch':
        sketch_obj = (sketch.params or {}).get('sketch')
    sketch_name = getattr(sketch_obj, 'name', None)
    if sketch_name is None and isinstance(sketch, str):
        sketch_name = sketch
    if not sketch_name:
        raise ValueError(NO_FILL_POINTS)
    feature_name = name or self._auto_name('FillPat')
    node = FeatureNode(
        name=feature_name,
        kind='pattern_fill',
        params={
            'feature': seed.name,
            'sketch': sketch_name,
            'spacing_si': spacing_si,
            'count': len(stations),
        },
        children=[seed],
    )
    return self._register_feature(node)


def propagate_pattern_fill(reg, node, part):
    """Propagate named faces for ``kind='pattern_fill'``."""
    from kenforma.geometry._propagation import _pattern_propagate

    _pattern_propagate(reg, node, part, 'pattern_fill')


def eval_pattern_fill(evaluator, node, params, current_solid):
    """Lazy OCC evaluator hook for ``kind='pattern_fill'``."""
    return evaluator._apply_pattern_driven(node, params, current_solid)


PATTERN_FILL_SPEC = register_feature(FeatureSpec(
    kind='pattern_fill',
    part_method='pattern_fill',
    part_builder=pattern_fill,
    propagate=propagate_pattern_fill,
    occ_eval='kenforma.features.pattern_fill:eval_pattern_fill',
    format_spec_shipped=True,
    modifies_faces=False,
))
