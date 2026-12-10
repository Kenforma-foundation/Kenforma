"""
kenforma.features.intersect
===========================
Self-registering plugin for ``kind='intersect'`` (Monolith Burn-Down Wave 8).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import Optional, TYPE_CHECKING

from kenforma.features.registry import FeatureSpec, register_feature

if TYPE_CHECKING:
    from kenforma.part import FeatureNode


def intersect(
    self,
    *bodies,
    name: Optional[str] = None,
) -> 'FeatureNode':
    """Keep the common volume of two or more named bodies.

    Distinct from :meth:`intersection`, which is a two-operand
    boolean of feature seeds that replaces the current solid.
    ``intersect`` consumes the named bodies and keeps only
    their overlap. An empty common is refused at evaluate.

        part.intersect(left, right, name='Keep')
    """
    from kenforma.part import FeatureNode
    from kenforma.part.multibody import (
        INTERSECT_NEEDS_BODIES,
        resolve_body_name,
    )

    if len(bodies) == 1 and isinstance(bodies[0], (list, tuple)):
        bodies = tuple(bodies[0])
    if len(bodies) < 2:
        raise ValueError(INTERSECT_NEEDS_BODIES)
    names = []
    children = []
    for item in bodies:
        if item is None:
            raise TypeError(INTERSECT_NEEDS_BODIES)
        if not isinstance(item, str):
            self._require_live_feature(item)
            children.append(item)
        names.append(resolve_body_name(self, item, op='intersect'))
    feature_name = name or self._auto_name('Intersect')
    node = FeatureNode(
        name=feature_name,
        kind='intersect',
        params={'bodies': names},
        children=children,
    )
    return self._register_feature(node)


def propagate_intersect(reg, node, part):
    """Keep-common is a boolean remnant; reuse intersection marks.

    Every operand in ``params['bodies']`` is marked, not only the
    first two — a 3+ body keep-common must retire faces on the
    third and later operands too.
    """
    from kenforma.geometry._propagation import propagate_intersection

    return propagate_intersection(reg, node, part)


INTERSECT_SPEC = register_feature(FeatureSpec(
    kind='intersect',
    part_method='intersect',
    part_builder=intersect,
    propagate=propagate_intersect,
    occ_eval='kenforma.geometry.multibody:build_intersect',
    format_spec_shipped=True,
    is_body_op=True,
    modifies_faces=True,
))
