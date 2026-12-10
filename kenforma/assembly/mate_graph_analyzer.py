"""Assembly mate graph analyzer: Grübler-Kutzbach mobility, loops & clusters.

Analyzes 3D rigid-body assembly mate graphs to compute theoretical spatial
mobility (Grübler-Kutzbach DOF), enumerate fundamental kinematic cycles,
detect redundant or over-constraining mates, and condense rigidly locked
sub-assemblies into super-nodes.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping, Sequence

DEFAULT_MATE_DOF_REMOVED: Mapping[str, int] = {
    "rigid": 6,
    "fixed": 6,
    "lock": 6,
    "revolute": 5,
    "hinge": 5,
    "prismatic": 5,
    "slider": 5,
    "screw": 5,
    "cylindrical": 4,
    "concentric": 4,
    "spherical": 3,
    "ball": 3,
    "planar": 3,
    "coincident_plane": 3,
    "parallel": 2,
    "distance": 1,
    "angle": 1,
    "perpendicular": 1,
    "tangent": 1,
}


@dataclass(frozen=True)
class AssemblyBodyNode:
    """Rigid body component node in an assembly mate graph."""

    body_id: str
    grounded: bool = False


@dataclass(frozen=True)
class AssemblyMateEdge:
    """Kinematic mate constraint connecting two assembly bodies."""

    mate_id: str
    body_a: str
    body_b: str
    mate_type: str
    dof_removed: int | None = None

    def effective_dof_removed(self) -> int:
        if self.dof_removed is not None:
            return int(self.dof_removed)
        key = self.mate_type.strip().lower()
        if key not in DEFAULT_MATE_DOF_REMOVED:
            raise ValueError(f"Unknown mate_type {self.mate_type!r}")
        return DEFAULT_MATE_DOF_REMOVED[key]


@dataclass(frozen=True)
class RedundantMateFinding:
    """Diagnostic record for a redundant or over-constraining mate edge."""

    mate_id: str
    reason: str
    involved_bodies: tuple[str, ...]


@dataclass(frozen=True)
class RigidCluster:
    """Condensation super-node grouping bodies locked rigidly together."""

    cluster_id: str
    members: tuple[str, ...]
    grounded: bool


@dataclass(frozen=True)
class MateGraphReport:
    """Full structural and kinematic analysis report of an assembly mate graph."""

    n_bodies: int
    n_grounded: int
    n_mates: int
    grubler_mobility: int
    kinematic_loops: tuple[tuple[str, ...], ...]
    redundant_mates: tuple[RedundantMateFinding, ...]
    rigid_clusters: tuple[RigidCluster, ...]
    is_overconstrained: bool


class _UnionFind:
    def __init__(self, items: Sequence[str]) -> None:
        self._parent = {x: x for x in items}

    def find(self, x: str) -> str:
        while self._parent[x] != x:
            self._parent[x] = self._parent[self._parent[x]]
            x = self._parent[x]
        return x

    def union(self, a: str, b: str) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            if ra < rb:
                self._parent[rb] = ra
            else:
                self._parent[ra] = rb


def _find_fundamental_loops(
    body_ids: Sequence[str],
    mates: Sequence[AssemblyMateEdge],
) -> tuple[tuple[str, ...], ...]:
    """Find fundamental cycles in the mate multigraph via deterministic DFS."""
    adj: dict[str, list[tuple[str, str]]] = {b: [] for b in body_ids}
    for m in mates:
        if m.body_a in adj and m.body_b in adj:
            adj[m.body_a].append((m.body_b, m.mate_id))
            adj[m.body_b].append((m.body_a, m.mate_id))

    visited: set[str] = set()
    parent_node: dict[str, str | None] = {}
    parent_edge: dict[str, str | None] = {}
    depth: dict[str, int] = {}
    loops: list[tuple[str, ...]] = []
    seen_back_edges: set[str] = set()

    for root in sorted(body_ids):
        if root in visited:
            continue
        stack: list[tuple[str, str | None, str | None]] = [(root, None, None)]
        while stack:
            node, pnode, pedge = stack.pop()
            if node in visited:
                continue
            visited.add(node)
            parent_node[node] = pnode
            parent_edge[node] = pedge
            depth[node] = 0 if pnode is None else depth[pnode] + 1

            for nbr, mid in sorted(adj[node], key=lambda item: (item[0], item[1])):
                if mid == pedge:
                    continue
                if nbr not in visited:
                    stack.append((nbr, node, mid))
                elif mid not in seen_back_edges and depth[nbr] <= depth[node]:
                    seen_back_edges.add(mid)
                    # Trace path from node up to nbr
                    path = [node]
                    cur = node
                    while cur != nbr and parent_node.get(cur) is not None:
                        cur = parent_node[cur]  # type: ignore[assignment]
                        path.append(cur)
                    if path[-1] == nbr:
                        loops.append(tuple(reversed(path)))

    return tuple(loops)


def analyze_mate_graph(
    bodies: Sequence[AssemblyBodyNode],
    mates: Sequence[AssemblyMateEdge],
) -> MateGraphReport:
    """Compute Grübler-Kutzbach mobility, loops, redundancies, and rigid clusters."""
    body_map = {b.body_id: b for b in bodies}
    body_ids = sorted(body_map.keys())
    grounded_set = {b.body_id for b in bodies if b.grounded}

    for m in mates:
        if m.body_a not in body_map or m.body_b not in body_map:
            raise KeyError(
                f"Mate {m.mate_id!r} references unknown body ({m.body_a!r}, {m.body_b!r})"
            )

    # Grübler-Kutzbach 3D spatial mobility:
    # M = 6 * (N_movable) - sum(dof_removed_i)
    n_movable = max(0, len(body_ids) - len(grounded_set))
    total_dof_removed = sum(m.effective_dof_removed() for m in mates)
    mobility = 6 * n_movable - total_dof_removed

    # Detect redundant mates:
    # 1. Self-loops or grounded-to-grounded mates
    # 2. Parallel mates between the same pair exceeding 6 total DOF
    # 3. Rigid-cluster internal cycle mates (locking already-locked bodies)
    redundant: list[RedundantMateFinding] = []
    pair_dof: dict[tuple[str, str], int] = {}
    uf_rigid = _UnionFind(body_ids)

    # First merge all grounded bodies into a single conceptual ground frame
    grounded_sorted = sorted(grounded_set)
    for g in grounded_sorted[1:]:
        uf_rigid.union(grounded_sorted[0], g)

    for m in mates:
        dof = m.effective_dof_removed()
        if m.body_a == m.body_b:
            redundant.append(
                RedundantMateFinding(
                    mate_id=m.mate_id,
                    reason="self-mate on single body",
                    involved_bodies=(m.body_a,),
                )
            )
            continue

        if m.body_a in grounded_set and m.body_b in grounded_set:
            redundant.append(
                RedundantMateFinding(
                    mate_id=m.mate_id,
                    reason="mate connects two already-grounded bodies",
                    involved_bodies=(m.body_a, m.body_b),
                )
            )
            continue

        pair_key = (min(m.body_a, m.body_b), max(m.body_a, m.body_b))
        prev_dof = pair_dof.get(pair_key, 0)
        pair_dof[pair_key] = prev_dof + dof
        if pair_dof[pair_key] > 6:
            redundant.append(
                RedundantMateFinding(
                    mate_id=m.mate_id,
                    reason=f"parallel mates between {pair_key[0]} and {pair_key[1]} exceed 6 DOF ({pair_dof[pair_key]})",
                    involved_bodies=pair_key,
                )
            )

        if dof >= 6:
            if uf_rigid.find(m.body_a) == uf_rigid.find(m.body_b):
                redundant.append(
                    RedundantMateFinding(
                        mate_id=m.mate_id,
                        reason="rigid mate closes an already-rigidly-locked cluster",
                        involved_bodies=(m.body_a, m.body_b),
                    )
                )
            else:
                uf_rigid.union(m.body_a, m.body_b)

    # Also merge pairs whose combined parallel mates reach >= 6 DOF
    for (ba, bb), total_pair_dof in sorted(pair_dof.items()):
        if total_pair_dof >= 6:
            uf_rigid.union(ba, bb)

    # Build deterministic rigid clusters
    cluster_members: dict[str, list[str]] = {}
    for bid in body_ids:
        root = uf_rigid.find(bid)
        cluster_members.setdefault(root, []).append(bid)

    clusters = tuple(
        RigidCluster(
            cluster_id=f"Cluster_{idx}",
            members=tuple(sorted(members)),
            grounded=any(m in grounded_set for m in members),
        )
        for idx, (_, members) in enumerate(sorted(cluster_members.items()))
    )

    loops = _find_fundamental_loops(body_ids, mates)
    is_overconstrained = mobility < 0 or len(redundant) > 0

    return MateGraphReport(
        n_bodies=len(body_ids),
        n_grounded=len(grounded_set),
        n_mates=len(mates),
        grubler_mobility=mobility,
        kinematic_loops=loops,
        redundant_mates=tuple(redundant),
        rigid_clusters=clusters,
        is_overconstrained=is_overconstrained,
    )


__all__ = [
    "AssemblyBodyNode",
    "AssemblyMateEdge",
    "DEFAULT_MATE_DOF_REMOVED",
    "MateGraphReport",
    "RedundantMateFinding",
    "RigidCluster",
    "analyze_mate_graph",
]
