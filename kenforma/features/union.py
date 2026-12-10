"""
kenforma.features.union
=======================
Self-registering plugin for ``kind='union'`` (Monolith Burn-Down Wave 17).

Pure Python — zero OCC, PyQt6, or OpenGL imports at module load time.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from kenforma.features.registry import FeatureSpec, register_feature

if TYPE_CHECKING:
    from kenforma.part import FeatureNode


def union(
    self,
    *bodies: 'FeatureNode',
    merge: bool = True,
    name: Optional[str] = None,
) -> 'FeatureNode':
    """
    Boolean union of two or more solid bodies.

    ``merge=True`` (the default) builds a fused solid
    (``BRepAlgoAPI_Fuse`` on the operand seeds). Overlap is
    removed. ``merge=False`` keeps the operands as separate
    solids in a ``TopoDS_Compound`` with no fuse. Volume is
    the sum of the operand volumes; overlapping material is
    not removed. STEP writes one solid per operand.

    The result replaces the part's current body. An imported
    (S1) body is a valid operand — ``merge=True`` writes the
    joined solid (or solids, when operands are disjoint), not
    a compound of the pre-boolean import. Overlapping solids
    inside one import are fused to true material first. A
    free face, shell, edge, wire or vertex in the same import
    is refused rather than dropped. A tangent or coplanar
    imported Fuse that fails raises
    :class:`~kenforma.export.BooleanBuildError`.

    A later feature on that compound — fillet, chamfer, shell,
    rib, thicken, face op, additive extrude / revolve / sweep /
    loft, cut or hollow, pattern / mirror, Difference,
    Intersection, or ``merge=True`` union — needs one solid
    and raises rather than fusing.

    Parameters
    ----------
    *bodies : FeatureNode
        Bodies to union. At least two additive solids.
    merge : bool
        ``True`` fuses the operands (overlap removed).
        ``False`` keeps separate solids (overlap not
        removed). Stored as ``params['merge']``.

    Raises
    ------
    ValueError
        Fewer than two bodies.
    """
    from kenforma.part import FeatureNode

    if len(bodies) < 2:
        raise ValueError(
            "Part.union needs at least two solid bodies."
        )
    for body in bodies:
        self._require_live_feature(body)
    feature_name = name or self._auto_name('Union')
    node = FeatureNode(
        name=feature_name,
        kind='union',
        params={
            'bodies': [b.name for b in bodies],
            'merge': merge,
        },
        children=list(bodies),
    )
    return self._register_feature(node)


def propagate_union_plugin(reg, node, part):
    """Propagate named faces for ``kind='union'``."""
    from kenforma.geometry._propagation import propagate_union

    return propagate_union(reg, node, part)


def eval_union(evaluator, node, params, current_solid):
    """Lazy OCC evaluator hook for ``kind='union'``."""
    return evaluator._apply_boolean(node, current_solid)


UNION_SPEC = register_feature(FeatureSpec(
    kind='union',
    part_method='union',
    part_builder=union,
    propagate=propagate_union_plugin,
    occ_eval='kenforma.features.union:eval_union',
    format_spec_shipped=True,
    modifies_faces=False,
))
