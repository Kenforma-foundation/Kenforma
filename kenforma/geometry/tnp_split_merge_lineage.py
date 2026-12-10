"""1-to-N face split & N-to-1 face merge TNP provenance lineage DAG & query API.

Tracks full topological face ancestry across parametric rebuilds, supporting
1-to-N splits (cuts, split lines, booleans), N-to-1 merges (coplanar fuse,
heal/unify same-domain), deletions, forward active-descendant queries, backward
root-ancestor provenance, shortest provenance paths, and deterministic digests.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import hashlib
import json
from typing import Any, Sequence


@dataclass(frozen=True)
class LineageNode:
    """Topological face node in the TNP provenance DAG."""

    face_id: str
    created_by: str
    status: str  # "ACTIVE" | "SPLIT" | "MERGED" | "DELETED"


@dataclass(frozen=True)
class LineageEvent:
    """Immutable provenance event recording a create, split, merge, or delete."""

    event_index: int
    feature_name: str
    kind: str  # "CREATE" | "SPLIT" | "MERGE" | "DELETE"
    parents: tuple[str, ...]
    children: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_index": self.event_index,
            "feature_name": self.feature_name,
            "kind": self.kind,
            "parents": list(self.parents),
            "children": list(self.children),
        }


class TnpLineageDag:
    """Directed acyclic provenance graph for 1-to-N face splits and N-to-1 merges."""

    def __init__(self) -> None:
        self._nodes: dict[str, LineageNode] = {}
        self._children: dict[str, list[str]] = {}
        self._parents: dict[str, list[str]] = {}
        self._events: list[LineageEvent] = []

    def _ensure_node(self, face_id: str, feature_name: str, status: str = "ACTIVE") -> None:
        if face_id not in self._nodes:
            self._nodes[face_id] = LineageNode(face_id, feature_name, status)
            self._children.setdefault(face_id, [])
            self._parents.setdefault(face_id, [])

    def _add_edge(self, parent: str, child: str) -> None:
        if parent == child:
            raise ValueError(f"Self-loop forbidden in TNP lineage DAG: {parent!r}")
        # Prevent cycles: child must not already be an ancestor of parent
        if self._is_reachable(child, parent):
            raise ValueError(f"Cycle detected adding lineage edge {parent!r} -> {child!r}")
        if child not in self._children[parent]:
            self._children[parent].append(child)
        if parent not in self._parents[child]:
            self._parents[child].append(parent)

    def _is_reachable(self, start: str, target: str) -> bool:
        if start not in self._children:
            return False
        seen = {start}
        q: deque[str] = deque([start])
        while q:
            cur = q.popleft()
            if cur == target:
                return True
            for nxt in self._children.get(cur, ()):
                if nxt not in seen:
                    seen.add(nxt)
                    q.append(nxt)
        return False

    def record_create(self, feature_name: str, face_ids: Sequence[str]) -> LineageEvent:
        faces = tuple(face_ids)
        for fid in faces:
            self._ensure_node(fid, feature_name, status="ACTIVE")
        ev = LineageEvent(len(self._events), feature_name, "CREATE", (), faces)
        self._events.append(ev)
        return ev

    def record_split(
        self,
        feature_name: str,
        parent_face: str,
        child_faces: Sequence[str],
    ) -> LineageEvent:
        """Record a 1-to-N face split event (e.g., cut or split line)."""
        children = tuple(child_faces)
        if len(children) < 2:
            raise ValueError(f"Split requires at least 2 child faces, got {len(children)}")
        if parent_face not in self._nodes:
            raise KeyError(f"Unknown parent face {parent_face!r}")
        orig = self._nodes[parent_face]
        self._nodes[parent_face] = LineageNode(orig.face_id, orig.created_by, "SPLIT")
        for cid in children:
            self._ensure_node(cid, feature_name, status="ACTIVE")
            self._add_edge(parent_face, cid)
        ev = LineageEvent(len(self._events), feature_name, "SPLIT", (parent_face,), children)
        self._events.append(ev)
        return ev

    def record_merge(
        self,
        feature_name: str,
        parent_faces: Sequence[str],
        merged_face: str,
    ) -> LineageEvent:
        """Record an N-to-1 face merge event (e.g., coplanar boolean union / unify)."""
        parents = tuple(parent_faces)
        if len(parents) < 2:
            raise ValueError(f"Merge requires at least 2 parent faces, got {len(parents)}")
        for pid in parents:
            if pid not in self._nodes:
                raise KeyError(f"Unknown parent face {pid!r}")
        self._ensure_node(merged_face, feature_name, status="ACTIVE")
        for pid in parents:
            orig = self._nodes[pid]
            self._nodes[pid] = LineageNode(orig.face_id, orig.created_by, "MERGED")
            self._add_edge(pid, merged_face)
        ev = LineageEvent(len(self._events), feature_name, "MERGE", parents, (merged_face,))
        self._events.append(ev)
        return ev

    def record_delete(self, feature_name: str, face_ids: Sequence[str]) -> LineageEvent:
        faces = tuple(face_ids)
        for fid in faces:
            if fid not in self._nodes:
                raise KeyError(f"Unknown face {fid!r}")
            orig = self._nodes[fid]
            self._nodes[fid] = LineageNode(orig.face_id, orig.created_by, "DELETED")
        ev = LineageEvent(len(self._events), feature_name, "DELETE", faces, ())
        self._events.append(ev)
        return ev

    def get_node(self, face_id: str) -> LineageNode:
        return self._nodes[face_id]

    def active_descendants(self, face_id: str) -> tuple[str, ...]:
        """Return all currently ACTIVE faces reachable forward from face_id."""
        if face_id not in self._nodes:
            raise KeyError(f"Unknown face {face_id!r}")
        seen = {face_id}
        q: deque[str] = deque([face_id])
        active: list[str] = []
        while q:
            cur = q.popleft()
            if self._nodes[cur].status == "ACTIVE":
                active.append(cur)
            for nxt in self._children.get(cur, ()):
                if nxt not in seen:
                    seen.add(nxt)
                    q.append(nxt)
        return tuple(sorted(active))

    def root_ancestors(self, face_id: str) -> tuple[str, ...]:
        """Return all original root faces (no parents) that contributed to face_id."""
        if face_id not in self._nodes:
            raise KeyError(f"Unknown face {face_id!r}")
        seen = {face_id}
        q: deque[str] = deque([face_id])
        roots: list[str] = []
        while q:
            cur = q.popleft()
            parents = self._parents.get(cur, ())
            if not parents:
                roots.append(cur)
            else:
                for p in parents:
                    if p not in seen:
                        seen.add(p)
                        q.append(p)
        return tuple(sorted(roots))

    def provenance_path(self, src_face: str, dst_face: str) -> tuple[str, ...]:
        """Return shortest directed lineage path from src_face to dst_face, or ()."""
        if src_face not in self._nodes or dst_face not in self._nodes:
            return ()
        q: deque[tuple[str, tuple[str, ...]]] = deque([(src_face, (src_face,))])
        seen = {src_face}
        while q:
            cur, path = q.popleft()
            if cur == dst_face:
                return path
            for nxt in sorted(self._children.get(cur, ())):
                if nxt not in seen:
                    seen.add(nxt)
                    q.append((nxt, path + (nxt,)))
        return ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "nodes": {
                k: {"created_by": v.created_by, "status": v.status}
                for k, v in sorted(self._nodes.items())
            },
            "events": [e.to_dict() for e in self._events],
        }

    def sha256_digest(self) -> str:
        canonical = json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


__all__ = [
    "LineageEvent",
    "LineageNode",
    "TnpLineageDag",
]
