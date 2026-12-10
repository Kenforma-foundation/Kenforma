"""
kenforma.features.pattern_circular
==================================
Self-registering plugin for ``kind='pattern_circular'`` (Monolith Burn-Down Wave 15).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional, Union

from kenforma.features.registry import FeatureSpec, register_feature
from kenforma.units import degree

if TYPE_CHECKING:
    from kenforma.part import FeatureNode, ReferenceAxis


def pattern_circular(
    self,
    feature: 'FeatureNode',
    axis: Union['ReferenceAxis', object] = None,
    count: int = 4,
    angle: Union[float, object] = None,
    symmetric: bool = False,
    skip: Optional[list[int]] = None,
    name: Optional[str] = None,
) -> 'FeatureNode':
    """Circular pattern of a feature.

    ``angle`` defaults to a full revolution (360°). To override,
    pass an explicit angle Quantity such as ``180 * degree``.
    """
    from kenforma.part import FeatureNode

    self._require_live_feature(feature)
    feature_name = name or self._auto_name('CPat')
    axis = axis or self.axis.Z
    if angle is None:
        angle = 360 * degree
    params = {
        'feature': feature.name,
        'axis': str(axis),
        'count': count,
        'angle_rad': self._to_si_angle(
            angle, _method='Part.pattern_circular', _arg_name='angle'),
        'symmetric': symmetric,
        'skip': skip or [],
    }
    # User axes carry an origin. Principal X/Y/Z keep the shipped
    # save form (axis string only) so old files hash and load
    # unchanged. ``axis_point`` is SI metres. Every user-axis
    # token is ``user:<name>`` so ``parse_axis_string`` (any
    # name or case) takes the ValueError path rather than
    # reading a principal axis. feature_edit writes the name back.
    resolved = self._user_pattern_axis(axis)
    if resolved is not None:
        origin, direction = resolved
        params['axis_point'] = [float(c) for c in origin]
        params['axis_dir'] = [float(c) for c in direction]
        params['axis'] = self._pattern_axis_token(axis)
    node = FeatureNode(
        name=feature_name,
        kind='pattern_circular',
        params=params,
        children=[feature],
    )
    return self._register_feature(node)


def propagate_pattern_circular(reg, node, part):
    """Propagate named faces for ``kind='pattern_circular'``."""
    from kenforma.geometry._propagation import _pattern_propagate

    _pattern_propagate(reg, node, part, 'pattern_circular')


def eval_pattern_circular(evaluator, node, params, current_solid):
    """Lazy OCC evaluator hook for ``kind='pattern_circular'``."""
    return evaluator._apply_pattern_circular(node, params, current_solid)


PATTERN_CIRCULAR_SPEC = register_feature(FeatureSpec(
    kind='pattern_circular',
    part_method='pattern_circular',
    part_builder=pattern_circular,
    propagate=propagate_pattern_circular,
    occ_eval='kenforma.features.pattern_circular:eval_pattern_circular',
    format_spec_shipped=True,
    modifies_faces=False,
))
