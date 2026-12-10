"""O(K log N) Selective Bottom-Up Incremental BVH Refit for Moving Instances.

Pure-Python + NumPy mutable BVH with parent pointers and ``instance -> leaf``
reverse index supporting:
- Selective bottom-up refit touching ONLY ancestor paths of the ``K`` moved
  instances (early-stopping when a parent AABB does not change).
- Surface-Area Heuristic (SAH) bloat ratio tracking to recommend a full
  rebuild when accumulated drags degrade tree quality.
- Exact AABB consistency invariant verification helper.

Zero OpenGL, PyQt6, or OCC imports at module load.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Sequence, Set, Tuple
import numpy as np


@dataclass(frozen=True)
class BvhRefitStats:
    moved_instances: int
    leaves_updated: int
    internal_nodes_updated: int
    early_stops: int
    total_nodes: int
    surface_area_bloat_ratio: float
    rebuild_recommended: bool


def _aabb_surface_area(lo: np.ndarray, hi: np.ndarray) -> float:
    ext = np.maximum(hi - lo, 0.0)
    return float(2.0 * (ext[0] * ext[1] + ext[1] * ext[2] + ext[2] * ext[0]))


class IncrementalBvh:
    """Mutable flat BVH with parent pointers and O(K log N) selective refit."""

    def __init__(
        self,
        aabb_min: np.ndarray,
        aabb_max: np.ndarray,
        *,
        leaf_size: int = 8,
        bloat_rebuild_threshold: float = 1.5,
    ) -> None:
        bmin = np.asarray(aabb_min, dtype=np.float32).copy()
        bmax = np.asarray(aabb_max, dtype=np.float32).copy()
        if bmin.ndim != 2 or bmin.shape[1] != 3 or bmax.shape != bmin.shape:
            raise ValueError(f"aabb_min and aabb_max must have shape (N, 3), got {bmin.shape} and {bmax.shape}")
        if leaf_size < 1:
            raise ValueError("leaf_size must be >= 1")
        self._aabb_min = bmin
        self._aabb_max = bmax
        self._leaf_size = int(leaf_size)
        self._bloat_threshold = float(bloat_rebuild_threshold)

        n = int(bmin.shape[0])
        self._order = np.arange(n, dtype=np.int32)
        self._inst_to_leaf = np.full((n,), -1, dtype=np.int32)

        # Flat node arrays built dynamically, then packed into NumPy arrays
        node_min: List[np.ndarray] = []
        node_max: List[np.ndarray] = []
        left_ch: List[int] = []
        right_ch: List[int] = []
        parents: List[int] = []
        starts: List[int] = []
        counts: List[int] = []

        if n > 0:
            centroids = 0.5 * (bmin + bmax)

            def _build(start: int, end: int, parent: int) -> int:
                ids = self._order[start:end]
                lo = bmin[ids].min(axis=0)
                hi = bmax[ids].max(axis=0)
                cnt = end - start
                idx = len(node_min)
                node_min.append(lo.copy())
                node_max.append(hi.copy())
                left_ch.append(-1)
                right_ch.append(-1)
                parents.append(parent)
                starts.append(start)
                counts.append(cnt)

                if cnt <= self._leaf_size:
                    self._inst_to_leaf[ids] = idx
                    return idx

                c_slice = centroids[ids]
                ext = c_slice.max(axis=0) - c_slice.min(axis=0)
                axis = int(np.argmax(ext))
                if float(ext[axis]) <= 1e-9:
                    self._inst_to_leaf[ids] = idx
                    return idx

                mid = cnt // 2
                part = np.argpartition(c_slice[:, axis], mid)
                self._order[start:end] = ids[part]
                lc = _build(start, start + mid, idx)
                rc = _build(start + mid, end, idx)
                left_ch[idx] = lc
                right_ch[idx] = rc
                counts[idx] = 0
                return idx

            _build(0, n, -1)

        m = len(node_min)
        self.node_min = np.asarray(node_min, dtype=np.float32) if m > 0 else np.zeros((0, 3), dtype=np.float32)
        self.node_max = np.asarray(node_max, dtype=np.float32) if m > 0 else np.zeros((0, 3), dtype=np.float32)
        self.left = np.asarray(left_ch, dtype=np.int32)
        self.right = np.asarray(right_ch, dtype=np.int32)
        self.parent = np.asarray(parents, dtype=np.int32)
        self.start = np.asarray(starts, dtype=np.int32)
        self.count = np.asarray(counts, dtype=np.int32)
        self._baseline_sah = self.total_internal_surface_area()

    @property
    def node_count(self) -> int:
        return int(self.node_min.shape[0])

    def total_internal_surface_area(self) -> float:
        if self.node_count == 0:
            return 0.0
        ext = np.maximum(self.node_max - self.node_min, 0.0)
        areas = 2.0 * (ext[:, 0] * ext[:, 1] + ext[:, 1] * ext[:, 2] + ext[:, 2] * ext[:, 0])
        return float(np.sum(areas))

    def refit_instances(
        self,
        instance_ids: Sequence[int],
        new_aabb_min: np.ndarray,
        new_aabb_max: np.ndarray,
    ) -> BvhRefitStats:
        """Selectively refit ONLY ancestor paths of ``instance_ids`` in O(K log N)."""
        ids = np.asarray(instance_ids, dtype=np.int32)
        nmin = np.asarray(new_aabb_min, dtype=np.float32)
        nmax = np.asarray(new_aabb_max, dtype=np.float32)
        k = int(ids.size)
        if k == 0 or self.node_count == 0:
            return BvhRefitStats(0, 0, 0, 0, self.node_count, 1.0, False)
        if nmin.shape != (k, 3) or nmax.shape != (k, 3):
            raise ValueError("new_aabb_min and new_aabb_max must have shape (K, 3)")

        self._aabb_min[ids] = nmin
        self._aabb_max[ids] = nmax

        dirty_leaves: Set[int] = {int(self._inst_to_leaf[i]) for i in ids}
        frontier: Set[int] = set()
        leaves_updated = 0
        early_stops = 0

        for leaf in dirty_leaves:
            s = int(self.start[leaf])
            c = int(self.count[leaf])
            sub_ids = self._order[s : s + c]
            new_lo = self._aabb_min[sub_ids].min(axis=0)
            new_hi = self._aabb_max[sub_ids].max(axis=0)
            if np.array_equal(new_lo, self.node_min[leaf]) and np.array_equal(new_hi, self.node_max[leaf]):
                early_stops += 1
                continue
            self.node_min[leaf] = new_lo
            self.node_max[leaf] = new_hi
            leaves_updated += 1
            p = int(self.parent[leaf])
            if p >= 0:
                frontier.add(p)

        # Bottom-up walk in descending node index order (since children always have idx > parent!)
        internal_updated = 0
        while frontier:
            cur = max(frontier)
            frontier.remove(cur)
            lc = int(self.left[cur])
            rc = int(self.right[cur])
            new_lo = np.minimum(self.node_min[lc], self.node_min[rc])
            new_hi = np.maximum(self.node_max[lc], self.node_max[rc])
            if np.array_equal(new_lo, self.node_min[cur]) and np.array_equal(new_hi, self.node_max[cur]):
                early_stops += 1
                continue
            self.node_min[cur] = new_lo
            self.node_max[cur] = new_hi
            internal_updated += 1
            p = int(self.parent[cur])
            if p >= 0:
                frontier.add(p)

        cur_sah = self.total_internal_surface_area()
        bloat = (cur_sah / self._baseline_sah) if self._baseline_sah > 1e-9 else 1.0
        return BvhRefitStats(
            moved_instances=k,
            leaves_updated=leaves_updated,
            internal_nodes_updated=internal_updated,
            early_stops=early_stops,
            total_nodes=self.node_count,
            surface_area_bloat_ratio=bloat,
            rebuild_recommended=(bloat > self._bloat_threshold),
        )

    def verify_bounds_invariant(self) -> Tuple[bool, str]:
        """Check that every internal node tightly encloses its two children."""
        for i in range(self.node_count):
            if self.count[i] == 0:
                lc, rc = int(self.left[i]), int(self.right[i])
                exp_lo = np.minimum(self.node_min[lc], self.node_min[rc])
                exp_hi = np.maximum(self.node_max[lc], self.node_max[rc])
                if not (np.allclose(self.node_min[i], exp_lo, atol=1e-5) and np.allclose(self.node_max[i], exp_hi, atol=1e-5)):
                    return False, f"Internal node {i} bounds mismatch"
        return True, "ok"
