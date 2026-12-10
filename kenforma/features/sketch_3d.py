"""
kenforma.features.sketch_3d
===========================
Self-registering plugin for ``kind='sketch_3d'`` (Monolith Burn-Down Wave 23).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import Optional

from kenforma.features.registry import FeatureSpec, register_feature


def sketch_3d(self, name: Optional[str] = None):
    """A free 3D sketch in world XYZ.

    Returns a :class:`kenforma.sketch3d.Sketch3D`. Points have
    3 DOF each. ``sk3.line((x, y, z), (x, y, z))`` authors a
    segment; ``sk3.point`` and ``sk3.spline`` are the other
    entities in this slice. Constraints: coincident, fixed,
    distance, parallel-to-axis (X/Y/Z), length.

    The 2D sketch solver is not called. A ``spline3d`` used as
    a ``Part.sweep`` ``path_feature`` is the polyline through
    its control points, not an OCC spline.
    """
    from kenforma.part import FeatureNode
    from kenforma.sketch3d import Sketch3D

    feature_name = name or self._auto_name('Sketch3D')
    existing = next(
        (f for f in self._features
         if f.kind == 'sketch_3d' and f.name == feature_name),
        None,
    )
    if existing is not None:
        raise ValueError(
            f"Duplicate 3D sketch name '{feature_name}'."
        )
    sk = Sketch3D(
        units=self._units,
        registry=self._registry,
        name=feature_name,
    )
    node = FeatureNode(
        name=feature_name,
        kind='sketch_3d',
        params={'sketch': sk},
    )
    node.method = 'sketch_3d'
    self._register_feature(node)
    return sk


def propagate_sketch_3d_plugin(reg, node, part):
    """Propagate named faces for ``kind='sketch_3d'`` (no-op)."""
    from kenforma.geometry._propagation import propagate_sketch_3d

    return propagate_sketch_3d(reg, node, part)


SKETCH_3D_SPEC = register_feature(FeatureSpec(
    kind='sketch_3d',
    part_method='sketch_3d',
    part_builder=sketch_3d,
    propagate=propagate_sketch_3d_plugin,
    occ_eval=None,
    format_spec_shipped=False,
    modifies_faces=False,
))
