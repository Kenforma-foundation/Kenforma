"""View-Direction & B-Rep Content-Hash HLR Visibility Cache with Dirty-Body Re-Projection.

Pure-Python incremental HLR drawing cache that keys projected 2D edges by
``(quantized_view_direction, quantized_up_hint, body_id, brep_content_hash)``
so modifying a single body in a multi-body assembly re-projects ONLY the dirty
body while serving all unchanged bodies straight from the LRU cache.

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
import hashlib
import json
import math
from typing import Any, Callable, List, Mapping, Sequence, Tuple


@dataclass(frozen=True)
class BodyHlrSpec:
    body_id: str
    content_hash: str
    payload: Any = None


@dataclass(frozen=True)
class CachedBodyProjection:
    body_id: str
    content_hash: str
    edges: Tuple[Any, ...]


@dataclass(frozen=True)
class IncrementalHlrViewResult:
    view_key: str
    bodies: Tuple[CachedBodyProjection, ...]
    hit_body_ids: Tuple[str, ...]
    miss_body_ids: Tuple[str, ...]
    total_edges: int

    @property
    def hit_rate(self) -> float:
        tot = len(self.hit_body_ids) + len(self.miss_body_ids)
        return (len(self.hit_body_ids) / float(tot)) if tot > 0 else 1.0


def canonical_view_key(
    direction: Tuple[float, float, float],
    up_hint: Tuple[float, float, float] = (0.0, 0.0, 1.0),
    *,
    include_hidden: bool = True,
    precision: int = 4,
) -> str:
    """Compute canonical SHA-256 key for a normalized orthographic HLR camera view."""
    def _unit(v: Tuple[float, float, float]) -> Tuple[float, float, float]:
        mag = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
        if mag <= 1e-12:
            raise ValueError(f"View vector must be non-zero, got {v}")
        return (round(v[0] / mag, precision), round(v[1] / mag, precision), round(v[2] / mag, precision))

    doc = {
        "dir": _unit(direction),
        "up": _unit(up_hint),
        "hidden": bool(include_hidden),
    }
    raw = json.dumps(doc, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def hash_body_descriptor(body_id: str, descriptor: Mapping[str, Any]) -> str:
    raw = json.dumps({"id": body_id, "desc": descriptor}, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class HlrVisibilityCache:
    """LRU cache for per-body HLR edge projections keyed by (view_key, body_id, hash)."""

    def __init__(self, max_entries: int = 4096) -> None:
        if max_entries < 1:
            raise ValueError("max_entries must be >= 1")
        self._max_entries = int(max_entries)
        self._store: OrderedDict[Tuple[str, str, str], CachedBodyProjection] = OrderedDict()
        self.total_hits: int = 0
        self.total_misses: int = 0
        self.total_evictions: int = 0

    @property
    def size(self) -> int:
        return len(self._store)

    def invalidate_body(self, body_id: str) -> int:
        keys = [k for k in self._store if k[1] == body_id]
        for k in keys:
            del self._store[k]
        return len(keys)

    def invalidate_view(self, view_key: str) -> int:
        keys = [k for k in self._store if k[0] == view_key]
        for k in keys:
            del self._store[k]
        return len(keys)

    def clear(self) -> None:
        self._store.clear()

    def project_assembly_view(
        self,
        bodies: Sequence[BodyHlrSpec],
        direction: Tuple[float, float, float],
        projector: Callable[[BodyHlrSpec, Tuple[float, float, float]], Sequence[Any]],
        *,
        up_hint: Tuple[float, float, float] = (0.0, 0.0, 1.0),
        include_hidden: bool = True,
    ) -> IncrementalHlrViewResult:
        """Project all bodies for a view, reusing cached edges for unchanged bodies."""
        vkey = canonical_view_key(direction, up_hint, include_hidden=include_hidden)
        out: List[CachedBodyProjection] = []
        hits: List[str] = []
        misses: List[str] = []

        for b in bodies:
            ckey = (vkey, b.body_id, b.content_hash)
            cached = self._store.get(ckey)
            if cached is not None:
                self._store.move_to_end(ckey)
                out.append(cached)
                hits.append(b.body_id)
                self.total_hits += 1
            else:
                edges = tuple(projector(b, direction))
                entry = CachedBodyProjection(b.body_id, b.content_hash, edges)
                self._store[ckey] = entry
                self._store.move_to_end(ckey)
                while len(self._store) > self._max_entries:
                    self._store.popitem(last=False)
                    self.total_evictions += 1
                out.append(entry)
                misses.append(b.body_id)
                self.total_misses += 1

        total_edges = sum(len(p.edges) for p in out)
        return IncrementalHlrViewResult(
            view_key=vkey,
            bodies=tuple(out),
            hit_body_ids=tuple(hits),
            miss_body_ids=tuple(misses),
            total_edges=total_edges,
        )
