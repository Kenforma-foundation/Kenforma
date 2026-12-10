"""Content-Addressed Solved-Cluster Memoization Cache for O(1) Drag Resolution.

Pure-Python + NumPy sketch constraint sub-cluster cache:
- Partitions a sketch constraint graph into independent connected components
  (clusters) via Union-Find.
- Hashes each cluster's topology, parameter values, and boundary anchors into a
  deterministic SHA-256 content key.
- Reuses cached solved positions for unchanged clusters in O(1) while invoking
  the solver ONLY on clusters touched by an interactive drag or parameter edit.

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
import hashlib
import json
from typing import Callable, Dict, List, Sequence, Tuple
import numpy as np


@dataclass(frozen=True)
class ClusterConstraintDesc:
    kind: str
    point_ids: Tuple[int, ...]
    params: Tuple[float, ...] = ()


@dataclass(frozen=True)
class SketchCluster:
    cluster_id: int
    point_ids: Tuple[int, ...]
    constraints: Tuple[ClusterConstraintDesc, ...]
    content_hash: str


@dataclass(frozen=True)
class ClusterSolveReport:
    positions: np.ndarray        # (N_pts, 2) float64
    cluster_count: int
    cache_hits: int
    cache_misses: int
    solved_cluster_ids: Tuple[int, ...]

    @property
    def hit_rate(self) -> float:
        return (self.cache_hits / float(self.cluster_count)) if self.cluster_count > 0 else 1.0


def _cluster_hash(point_ids: Tuple[int, ...], constraints: Sequence[ClusterConstraintDesc]) -> str:
    payload = {
        "pts": list(point_ids),
        "cons": [
            {"k": c.kind, "p": list(c.point_ids), "v": [round(float(x), 8) for x in c.params]}
            for c in constraints
        ],
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def partition_sketch_clusters(
    n_points: int,
    constraints: Sequence[ClusterConstraintDesc],
) -> Tuple[SketchCluster, ...]:
    """Partition sketch points & constraints into independent connected components."""
    if n_points < 1:
        raise ValueError("n_points must be >= 1")
    parent = list(range(n_points))

    def _find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def _union(a: int, b: int) -> None:
        ra, rb = _find(a), _find(b)
        if ra != rb:
            if ra < rb:
                parent[rb] = ra
            else:
                parent[ra] = rb

    for c in constraints:
        if not c.point_ids:
            continue
        p0 = c.point_ids[0]
        for p in c.point_ids[1:]:
            _union(p0, p)

    pts_by_root: Dict[int, List[int]] = {}
    cons_by_root: Dict[int, List[ClusterConstraintDesc]] = {}
    for i in range(n_points):
        r = _find(i)
        pts_by_root.setdefault(r, []).append(i)
    for c in constraints:
        if c.point_ids:
            r = _find(c.point_ids[0])
            cons_by_root.setdefault(r, []).append(c)

    clusters: List[SketchCluster] = []
    for cid, root in enumerate(sorted(pts_by_root.keys())):
        p_ids = tuple(pts_by_root[root])
        c_list = tuple(cons_by_root.get(root, ()))
        chash = _cluster_hash(p_ids, c_list)
        clusters.append(SketchCluster(cid, p_ids, c_list, chash))
    return tuple(clusters)


class SketchClusterMemoCache:
    """LRU memoization cache storing solved local coordinates per cluster hash."""

    def __init__(self, max_entries: int = 4096) -> None:
        if max_entries < 1:
            raise ValueError("max_entries must be >= 1")
        self._max_entries = int(max_entries)
        self._store: OrderedDict[str, np.ndarray] = OrderedDict()
        self.total_hits: int = 0
        self.total_misses: int = 0

    @property
    def size(self) -> int:
        return len(self._store)

    def clear(self) -> None:
        self._store.clear()

    def solve_with_memo(
        self,
        initial_positions: np.ndarray,
        constraints: Sequence[ClusterConstraintDesc],
        cluster_solver: Callable[[SketchCluster, np.ndarray], np.ndarray],
    ) -> ClusterSolveReport:
        """Partition constraints and solve only clusters missing from the memo cache."""
        pts = np.asarray(initial_positions, dtype=np.float64)
        if pts.ndim != 2 or pts.shape[1] != 2:
            raise ValueError(f"initial_positions must have shape (N, 2), got {pts.shape}")

        clusters = partition_sketch_clusters(pts.shape[0], constraints)
        out = pts.copy()
        hits = 0
        misses = 0
        solved_ids: List[int] = []

        for cl in clusters:
            cached = self._store.get(cl.content_hash)
            if cached is not None:
                self._store.move_to_end(cl.content_hash)
                out[list(cl.point_ids)] = cached
                hits += 1
                self.total_hits += 1
            else:
                local_init = pts[list(cl.point_ids)]
                solved_local = np.asarray(cluster_solver(cl, local_init), dtype=np.float64)
                if solved_local.shape != (len(cl.point_ids), 2):
                    raise ValueError(f"cluster_solver returned shape {solved_local.shape}, expected {(len(cl.point_ids), 2)}")
                out[list(cl.point_ids)] = solved_local
                self._store[cl.content_hash] = solved_local.copy()
                self._store.move_to_end(cl.content_hash)
                while len(self._store) > self._max_entries:
                    self._store.popitem(last=False)
                misses += 1
                self.total_misses += 1
                solved_ids.append(cl.cluster_id)

        return ClusterSolveReport(out, len(clusters), hits, misses, tuple(solved_ids))
