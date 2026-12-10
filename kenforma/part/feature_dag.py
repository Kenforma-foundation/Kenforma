"""Feature Dependency DAG: rollback/suppression state machine & dirty-subtree invalidation."""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
from typing import Any, Sequence


@dataclass
class FeatureNode:
    """Single parametric feature node in the Part dependency DAG."""

    name: str
    kind: str
    order_index: int
    parents: list[str] = field(default_factory=list)
    params_hash: str = ""
    suppressed: bool = False
    rolled_back: bool = False
    dirty: bool = True

    @property
    def is_active(self) -> bool:
        return not self.suppressed and not self.rolled_back

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "kind": self.kind,
            "order_index": int(self.order_index),
            "parents": list(self.parents),
            "params_hash": self.params_hash,
            "suppressed": bool(self.suppressed),
            "rolled_back": bool(self.rolled_back),
            "dirty": bool(self.dirty),
            "is_active": bool(self.is_active),
        }


def _hash_params(params: dict[str, Any] | None) -> str:
    canonical = json.dumps(params or {}, sort_keys=True, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


class FeatureDAG:
    """Ordered parametric feature DAG with suppression, rollback & dirty-subtree invalidation."""

    def __init__(self) -> None:
        self._nodes: dict[str, FeatureNode] = {}
        self._order: list[str] = []
        self._children: dict[str, list[str]] = {}
        self._rollback_target: str | None = None

    def add_feature(
        self,
        name: str,
        kind: str,
        *,
        parents: Sequence[str] = (),
        params: dict[str, Any] | None = None,
    ) -> FeatureNode:
        if not name.strip():
            raise ValueError("Feature name must be non-empty")
        if name in self._nodes:
            raise ValueError(f"Duplicate feature name {name!r}")
        parent_list: list[str] = []
        for p in parents:
            if p not in self._nodes:
                raise KeyError(f"Unknown parent feature {p!r} for {name!r}")
            if p == name:
                raise ValueError(f"Self-dependency on feature {name!r}")
            if p not in parent_list:
                parent_list.append(p)

        node = FeatureNode(
            name=name,
            kind=kind,
            order_index=len(self._order),
            parents=parent_list,
            params_hash=_hash_params(params),
            dirty=True,
        )
        self._nodes[name] = node
        self._order.append(name)
        self._children[name] = []
        for p in parent_list:
            self._children[p].append(name)

        if self._rollback_target is not None:
            self.rollback_to(self._rollback_target)
        return node

    def get(self, name: str) -> FeatureNode:
        if name not in self._nodes:
            raise KeyError(f"Unknown feature {name!r}")
        return self._nodes[name]

    def parents_of(self, name: str) -> tuple[str, ...]:
        return tuple(self.get(name).parents)

    def children_of(self, name: str) -> tuple[str, ...]:
        self.get(name)
        return tuple(self._children[name])

    def descendants_of(self, name: str) -> list[str]:
        """Return all transitive downstream dependents in creation order."""
        self.get(name)
        visited: set[str] = set()
        queue = list(self._children[name])
        while queue:
            cur = queue.pop(0)
            if cur in visited:
                continue
            visited.add(cur)
            queue.extend(self._children[cur])
        return [n for n in self._order if n in visited]

    def ancestors_of(self, name: str) -> list[str]:
        """Return all transitive upstream parents in creation order."""
        self.get(name)
        visited: set[str] = set()
        queue = list(self._nodes[name].parents)
        while queue:
            cur = queue.pop(0)
            if cur in visited:
                continue
            visited.add(cur)
            queue.extend(self._nodes[cur].parents)
        return [n for n in self._order if n in visited]

    def update_params(self, name: str, params: dict[str, Any]) -> list[str]:
        """Update feature parameters; if hash changed, dirty this node and all descendants."""
        node = self.get(name)
        new_hash = _hash_params(params)
        if new_hash == node.params_hash:
            return []
        node.params_hash = new_hash
        return self.invalidate(name)

    def invalidate(self, name: str) -> list[str]:
        """Mark feature and its entire downstream subtree dirty; return affected names."""
        self.get(name)
        affected = [name, *self.descendants_of(name)]
        for fname in affected:
            self._nodes[fname].dirty = True
        return affected

    def mark_clean(self, name: str) -> None:
        self.get(name).dirty = False

    def suppress(self, name: str, *, cascade_children: bool = True) -> list[str]:
        """Suppress a feature (and optionally all dependent children)."""
        self.get(name)
        targets = [name, *self.descendants_of(name)] if cascade_children else [name]
        for fname in targets:
            self._nodes[fname].suppressed = True
            self._nodes[fname].dirty = True
        return targets

    def unsuppress(self, name: str, *, unsuppress_parents: bool = True) -> list[str]:
        """Unsuppress a feature (and optionally its required upstream ancestors)."""
        self.get(name)
        targets = [*self.ancestors_of(name), name] if unsuppress_parents else [name]
        for fname in targets:
            self._nodes[fname].suppressed = False
            self._nodes[fname].dirty = True
        return targets

    def rollback_to(self, name: str | None) -> list[str]:
        """Park rollback bar after `name` (or `None` to roll forward to end)."""
        self._rollback_target = name
        if name is None:
            for fname in self._order:
                if self._nodes[fname].rolled_back:
                    self._nodes[fname].rolled_back = False
                    self._nodes[fname].dirty = True
            return list(self._order)

        target_idx = self.get(name).order_index
        active: list[str] = []
        for fname in self._order:
            n = self._nodes[fname]
            should_rb = n.order_index > target_idx
            if n.rolled_back != should_rb:
                n.rolled_back = should_rb
                n.dirty = True
            if n.is_active:
                active.append(fname)
        return active

    def topological_rebuild_plan(self, *, dirty_only: bool = True) -> list[str]:
        """Return active features needing rebuild in valid topological order."""
        plan: list[str] = []
        for fname in self._order:
            node = self._nodes[fname]
            if not node.is_active:
                continue
            if dirty_only and not node.dirty:
                continue
            plan.append(fname)
        return plan

    def to_dict(self) -> dict[str, Any]:
        return {
            "total_features": len(self._order),
            "active_features": sum(1 for f in self._order if self._nodes[f].is_active),
            "dirty_active_features": len(self.topological_rebuild_plan(dirty_only=True)),
            "rollback_target": self._rollback_target,
            "features": [self._nodes[f].to_dict() for f in self._order],
        }
