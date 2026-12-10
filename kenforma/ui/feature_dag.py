"""
kenforma.ui.feature_dag
=======================
The feature DAG for one Part — no Qt.

The feature tree on the left is a flat build-order list
(``Part.features``). The graph behind it is already on those nodes:

* ``FeatureNode.children`` — the inputs a boolean / pattern / mirror
  recorded when it was created
* the geometry-hash reference keys (``sketch``, ``feature``, ``bodies``,
  …) — the same names ``feature_geometry_hash`` already folds in
* a fillet / chamfer ``selector`` resolved through the face registry
  to ``created_by``

This module reads those. It does not invent a second parent/child
scheme, and it does not turn "later in the list" into an edge.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from kenforma.geometry.hashing import referenced_feature_names


@dataclass(frozen=True)
class FeatureDagNode:
    """One feature in the DAG, in the Part's build order."""

    name:    str
    kind:    str
    index:   int
    uses:    tuple[str, ...]
    used_by: tuple[str, ...]


@dataclass(frozen=True)
class FeatureDag:
    """The dependency graph of one Part's feature tree.

    ``nodes`` are in ``Part.features`` order. ``edges`` are
    ``(used, user)`` — the named feature produces something the later
    feature consumes. That is also the arrow the panel draws.
    """

    part_name: str
    nodes:     tuple[FeatureDagNode, ...]
    edges:     tuple[tuple[str, str], ...]

    def __len__(self) -> int:
        return len(self.nodes)

    def node(self, name: str) -> FeatureDagNode:
        for item in self.nodes:
            if item.name == name:
                return item
        raise KeyError(name)

    def names(self) -> tuple[str, ...]:
        return tuple(item.name for item in self.nodes)

    def roots(self) -> tuple[FeatureDagNode, ...]:
        """Features that do not name another feature as an input."""
        return tuple(item for item in self.nodes if not item.uses)

    def dependents(self, name: str) -> tuple[FeatureDagNode, ...]:
        """Features that use ``name``, in build order."""
        wanted = set(self.node(name).used_by)
        return tuple(item for item in self.nodes if item.name in wanted)

    def edge_labels(self) -> tuple[str, ...]:
        return tuple(f'{used} → {user}' for used, user in self.edges)


def feature_dag(part) -> FeatureDag:
    """Read the DAG already stored on ``part.features``.

    Unknown names (placeholders such as ``'unknown'``, or a string
    that happens to sit in a reference key but names no feature on
    this Part) are dropped. A node never lists itself.
    """
    features = list(getattr(part, 'features', ()) or ())
    known = {getattr(node, 'name', '') for node in features}
    known.discard('')

    uses_by: dict[str, tuple[str, ...]] = {}
    for node in features:
        uses_by[node.name] = _uses_of(node, known, part)

    used_by: dict[str, list[str]] = {name: [] for name in uses_by}
    edges: list[tuple[str, str]] = []
    for user, uses in uses_by.items():
        for used in uses:
            used_by.setdefault(used, []).append(user)
            edges.append((used, user))

    nodes = tuple(
        FeatureDagNode(
            name=node.name,
            kind=getattr(node, 'kind', '') or '',
            index=index,
            uses=uses_by.get(node.name, ()),
            used_by=tuple(used_by.get(node.name, ())),
        )
        for index, node in enumerate(features)
    )
    return FeatureDag(
        part_name=getattr(part, 'name', '') or '',
        nodes=nodes,
        edges=tuple(edges),
    )


def empty_dag() -> FeatureDag:
    return FeatureDag(part_name='', nodes=(), edges=())


def _uses_of(node, known: set[str], part) -> tuple[str, ...]:
    """The named features ``node`` already records as inputs."""
    names: list[str] = []
    seen: set[str] = set()
    own = getattr(node, 'name', None)

    def add(name: Optional[str]) -> None:
        if (not name or name == own or name not in known
                or name in seen):
            return
        seen.add(name)
        names.append(name)

    for child in getattr(node, 'children', None) or ():
        add(getattr(child, 'name', None) if not isinstance(child, str)
            else child)

    for name in referenced_feature_names(node):
        add(name)

    params = getattr(node, 'params', None) or {}
    from kenforma.geometry.rounding_select import (
        rounding_face_id, shell_opening_ids,
    )
    faces = []
    face_id = rounding_face_id(params)
    if face_id:
        faces.append(face_id)
    selector = params.get('selector')
    if isinstance(selector, str):
        faces.append(selector)
    faces.extend(shell_opening_ids(params))
    if part is not None:
        registry = getattr(part, '_face_registry', None)
        find = getattr(registry, 'find', None)
        if callable(find):
            for handle in faces:
                face = find(handle)
                if face is not None:
                    add(getattr(face, 'created_by', None))

    return tuple(names)
