"""
kenforma.features.pattern_linear
================================
Self-registering plugin for ``kind='pattern_linear'`` (Monolith Burn-Down Wave 15).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional, Union

from kenforma.features.registry import FeatureSpec, register_feature

if TYPE_CHECKING:
    from kenforma.part import FeatureNode


def pattern_linear(
    self,
    feature: 'FeatureNode',
    direction: str = '+X',
    spacing: Union[float, object] = None,
    count: int = 2,
    direction_2: Optional[str] = None,
    spacing_2: Optional[object] = None,
    count_2: Optional[int] = None,
    name: Optional[str] = None,
) -> 'FeatureNode':
    """Linear pattern of a feature."""
    from kenforma.part import FeatureNode

    if isinstance(feature, str):
        feature = self.get_feature(feature)
    self._require_live_feature(feature)
    feature_name = name or self._auto_name('Pat')
    node = FeatureNode(
        name=feature_name,
        kind='pattern_linear',
        params={
            'feature': feature.name,
            'direction': direction,
            'spacing_si': (
                self._to_si_length(
                    spacing, _method='Part.pattern_linear', _arg_name='spacing')
                if spacing else None
            ),
            'count': count,
            'direction_2': direction_2,
            'spacing_2_si': (
                self._to_si_length(
                    spacing_2, _method='Part.pattern_linear', _arg_name='spacing_2')
                if spacing_2 else None
            ),
            'count_2': count_2,
        },
        children=[feature],
    )
    return self._register_feature(node)


def propagate_pattern_linear(reg, node, part):
    """Propagate named faces for ``kind='pattern_linear'``."""
    from kenforma.geometry._propagation import _pattern_propagate

    _pattern_propagate(reg, node, part, 'pattern_linear')


def eval_pattern_linear(evaluator, node, params, current_solid):
    """Lazy OCC evaluator hook for ``kind='pattern_linear'``."""
    return evaluator._apply_pattern_linear(node, params, current_solid)


PATTERN_LINEAR_SPEC = register_feature(FeatureSpec(
    kind='pattern_linear',
    part_method='pattern_linear',
    part_builder=pattern_linear,
    propagate=propagate_pattern_linear,
    occ_eval='kenforma.features.pattern_linear:eval_pattern_linear',
    format_spec_shipped=True,
    modifies_faces=False,
))
