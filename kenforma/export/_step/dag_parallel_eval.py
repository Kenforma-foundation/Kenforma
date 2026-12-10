"""Sub-DAG Topological Parallel Evaluator with content-hash memoization & cancellation.

Pure-Python feature-DAG scheduler that partitions independent feature branches
into topological levels, computes transitive content hashes (invalidating only
changed nodes and their descendants), executes independent nodes in parallel
via ``ThreadPoolExecutor``, and propagates ``RebuildCancelledError`` cleanly.

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import hashlib
import json
import threading
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple


class RebuildCancelledError(RuntimeError):
    """Raised when a B-Rep DAG rebuild is cancelled via CancellationToken."""


class CancellationToken:
    """Thread-safe cooperative cancellation flag for DAG rebuilds."""

    def __init__(self) -> None:
        self._event = threading.Event()

    def cancel(self) -> None:
        self._event.set()

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def check(self, context: str = "") -> None:
        if self._event.is_set():
            msg = f"Rebuild cancelled ({context})" if context else "Rebuild cancelled"
            raise RebuildCancelledError(msg)


@dataclass(frozen=True)
class DagNode:
    node_id: str
    op_kind: str
    deps: Tuple[str, ...]
    params: Mapping[str, Any]
    evaluate: Callable[[Mapping[str, Any]], Any]


@dataclass(frozen=True)
class DagNodeResult:
    node_id: str
    content_hash: str
    value: Any
    cache_hit: bool
    level: int


@dataclass(frozen=True)
class DagEvalReport:
    results: Dict[str, DagNodeResult]
    levels: Tuple[Tuple[str, ...], ...]
    cache_hits: int
    cache_misses: int
    max_parallel_width: int

    @property
    def hit_rate(self) -> float:
        tot = self.cache_hits + self.cache_misses
        return (self.cache_hits / float(tot)) if tot > 0 else 1.0


def topological_levels(nodes: Sequence[DagNode]) -> Tuple[Tuple[str, ...], ...]:
    """Group DAG nodes into Kahn topological levels; raises ValueError on cycles."""
    by_id: Dict[str, DagNode] = {}
    for n in nodes:
        if n.node_id in by_id:
            raise ValueError(f"Duplicate DAG node_id {n.node_id!r}")
        by_id[n.node_id] = n

    in_deg: Dict[str, int] = {nid: 0 for nid in by_id}
    children: Dict[str, List[str]] = {nid: [] for nid in by_id}
    for n in nodes:
        for dep in n.deps:
            if dep not in by_id:
                raise KeyError(f"Node {n.node_id!r} depends on unknown node {dep!r}")
            in_deg[n.node_id] += 1
            children[dep].append(n.node_id)

    frontier = sorted(nid for nid, deg in in_deg.items() if deg == 0)
    levels: List[Tuple[str, ...]] = []
    visited = 0

    while frontier:
        levels.append(tuple(frontier))
        visited += len(frontier)
        next_frontier: List[str] = []
        for nid in frontier:
            for ch in children[nid]:
                in_deg[ch] -= 1
                if in_deg[ch] == 0:
                    next_frontier.append(ch)
        frontier = sorted(next_frontier)

    if visited != len(by_id):
        raise ValueError("Cycle detected in B-Rep feature DAG")
    return tuple(levels)


def compute_node_hash(node: DagNode, dep_hashes: Mapping[str, str]) -> str:
    payload = {
        "node_id": node.node_id,
        "op_kind": node.op_kind,
        "params": node.params,
        "deps": {d: dep_hashes[d] for d in sorted(node.deps)},
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class DagMemoCache:
    """Thread-safe content-hash memo cache for evaluated DAG node values."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._store: Dict[str, Any] = {}

    def get(self, content_hash: str) -> Tuple[bool, Any]:
        with self._lock:
            if content_hash in self._store:
                return True, self._store[content_hash]
            return False, None

    def put(self, content_hash: str, value: Any) -> None:
        with self._lock:
            self._store[content_hash] = value

    @property
    def size(self) -> int:
        with self._lock:
            return len(self._store)

    def clear(self) -> None:
        with self._lock:
            self._store.clear()


def evaluate_dag_parallel(
    nodes: Sequence[DagNode],
    *,
    cache: Optional[DagMemoCache] = None,
    max_workers: int = 4,
    cancel_token: Optional[CancellationToken] = None,
) -> DagEvalReport:
    """Evaluate a feature DAG level-by-level in parallel with memoization."""
    if max_workers < 1:
        raise ValueError("max_workers must be >= 1")
    levels = topological_levels(nodes)
    by_id = {n.node_id: n for n in nodes}
    memo = cache if cache is not None else DagMemoCache()

    results: Dict[str, DagNodeResult] = {}
    hashes: Dict[str, str] = {}
    hits = 0
    misses = 0

    for lvl_idx, lvl_ids in enumerate(levels):
        if cancel_token is not None:
            cancel_token.check(f"level {lvl_idx}")

        lvl_hashes = {nid: compute_node_hash(by_id[nid], hashes) for nid in lvl_ids}

        def _eval_one(nid: str) -> DagNodeResult:
            if cancel_token is not None:
                cancel_token.check(nid)
            chash = lvl_hashes[nid]
            found, cached_val = memo.get(chash)
            if found:
                return DagNodeResult(nid, chash, cached_val, True, lvl_idx)
            node = by_id[nid]
            dep_vals = {d: results[d].value for d in node.deps}
            val = node.evaluate(dep_vals)
            if cancel_token is not None:
                cancel_token.check(nid)
            memo.put(chash, val)
            return DagNodeResult(nid, chash, val, False, lvl_idx)

        if len(lvl_ids) == 1 or max_workers == 1:
            lvl_res = [_eval_one(nid) for nid in lvl_ids]
        else:
            workers = min(max_workers, len(lvl_ids))
            with ThreadPoolExecutor(max_workers=workers) as pool:
                futs = [pool.submit(_eval_one, nid) for nid in lvl_ids]
                lvl_res = [f.result() for f in futs]

        for r in lvl_res:
            results[r.node_id] = r
            hashes[r.node_id] = r.content_hash
            if r.cache_hit:
                hits += 1
            else:
                misses += 1

    max_width = max((len(lv) for lv in levels), default=0)
    return DagEvalReport(results, levels, hits, misses, max_width)
