"""
kenforma.features.difference
============================
Self-registering plugin for ``kind='difference'`` (Monolith Burn-Down Wave 17).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from kenforma.features.registry import FeatureSpec, register_feature

if TYPE_CHECKING:
    from kenforma.part import FeatureNode


def difference(
    self,
    base: 'FeatureNode',
    *tools: 'FeatureNode',
    name: Optional[str] = None,
) -> 'FeatureNode':
    """Subtract one or more tools from the base body.

    ``Difference(base, *tools)`` takes N tools. Builds a real
    solid (``BRepAlgoAPI_Cut`` of the operand seeds). An
    imported (S1) body is a valid operand — the Cut writes the
    subtracted solid, not the pre-boolean import. Overlapping
    solids inside one import are fused to true material
    first. A free face, shell, edge, wire or vertex in the
    same import is refused rather than dropped. Empty
    results refuse at evaluate rather than writing the
    solid unchanged. A tangent or coplanar imported Cut
    that fails raises
    :class:`~kenforma.export.BooleanBuildError`
    (a :class:`~kenforma.export.step.FeatureBuildError`).

    One-tool params stay ``{'base', 'tool'}``. N tools store
    ``{'base', 'tools'}``.
    """
    from kenforma.part import FeatureNode

    if len(tools) < 1:
        raise ValueError(
            "Part.difference needs a base and at least one tool."
        )
    self._require_live_feature(base)
    for tool in tools:
        self._require_live_feature(tool)
    feature_name = name or self._auto_name('Diff')
    params = {'base': base.name}
    if len(tools) == 1:
        params['tool'] = tools[0].name
    else:
        params['tools'] = [tool.name for tool in tools]
    node = FeatureNode(
        name=feature_name,
        kind='difference',
        params=params,
        children=[base, *tools],
    )
    return self._register_feature(node)


def propagate_difference_plugin(reg, node, part):
    """Propagate named faces for ``kind='difference'``."""
    from kenforma.geometry._propagation import propagate_difference

    return propagate_difference(reg, node, part)


def eval_difference(evaluator, node, params, current_solid):
    """Lazy OCC evaluator hook for ``kind='difference'``."""
    return evaluator._apply_boolean(node, current_solid)


DIFFERENCE_SPEC = register_feature(FeatureSpec(
    kind='difference',
    part_method='difference',
    part_builder=difference,
    propagate=propagate_difference_plugin,
    occ_eval='kenforma.features.difference:eval_difference',
    format_spec_shipped=True,
    modifies_faces=False,
))
