"""Per-face B-Rep content-hash & TNP incremental tessellation cache.

Pure-Python + NumPy incremental tessellation engine that computes canonical
per-face content hashes (combining TNP face ID, geometry/topology signature,
and linear/angular deflection tolerances), diffs rebuild generations, and
reuses cached face triangle buffers for unchanged faces while only
re-tessellating modified or added faces.

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
import hashlib
import json
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple
import numpy as np


@dataclass(frozen=True)
class FaceTessSpec:
    face_id: str
    surface_type: str
    geometry_signature: Mapping[str, Any]
    linear_deflection_mm: float = 0.1
    angular_deflection_rad: float = 0.2


@dataclass(frozen=True)
class FaceMeshBuffer:
    face_id: str
    content_hash: str
    vertices: np.ndarray  # (V, 3) float32
    indices: np.ndarray   # (T, 3) uint32
    normals: np.ndarray   # (V, 3) float32

    @property
    def vertex_count(self) -> int:
        return int(self.vertices.shape[0])

    @property
    def triangle_count(self) -> int:
        return int(self.indices.shape[0])


@dataclass(frozen=True)
class FaceDiffReport:
    unchanged: Tuple[str, ...]
    modified: Tuple[str, ...]
    added: Tuple[str, ...]
    removed: Tuple[str, ...]


@dataclass(frozen=True)
class CombinedMeshResult:
    vertices: np.ndarray       # (V_tot, 3) float32
    indices: np.ndarray        # (T_tot, 3) uint32
    normals: np.ndarray        # (V_tot, 3) float32
    face_ranges: Dict[str, Tuple[int, int]]  # face_id -> (start_tri, tri_count)
    diff: FaceDiffReport
    cache_hits: int
    cache_misses: int
    total_faces: int

    @property
    def hit_rate(self) -> float:
        return (self.cache_hits / float(self.total_faces)) if self.total_faces > 0 else 1.0


def compute_face_content_hash(spec: FaceTessSpec) -> str:
    """Compute deterministic SHA-256 content hash for a face tessellation spec."""
    if spec.linear_deflection_mm <= 0.0 or spec.angular_deflection_rad <= 0.0:
        raise ValueError("Deflection tolerances must be positive")
    payload = {
        "face_id": spec.face_id,
        "surface_type": spec.surface_type,
        "geometry": spec.geometry_signature,
        "lin_defl": round(float(spec.linear_deflection_mm), 6),
        "ang_defl": round(float(spec.angular_deflection_rad), 6),
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def diff_face_hashes(
    previous: Mapping[str, str],
    current: Mapping[str, str],
) -> FaceDiffReport:
    """Compute TNP face-level diff between two rebuild generations."""
    unchanged: List[str] = []
    modified: List[str] = []
    added: List[str] = []
    removed: List[str] = []

    for fid, chash in current.items():
        if fid not in previous:
            added.append(fid)
        elif previous[fid] == chash:
            unchanged.append(fid)
        else:
            modified.append(fid)

    for fid in previous:
        if fid not in current:
            removed.append(fid)

    return FaceDiffReport(
        unchanged=tuple(unchanged),
        modified=tuple(modified),
        added=tuple(added),
        removed=tuple(removed),
    )


def _validate_buffer(buf: FaceMeshBuffer) -> FaceMeshBuffer:
    v = np.asarray(buf.vertices, dtype=np.float32)
    idx = np.asarray(buf.indices, dtype=np.uint32)
    nrm = np.asarray(buf.normals, dtype=np.float32)
    if v.ndim != 2 or v.shape[1] != 3:
        raise ValueError(f"vertices must have shape (V, 3), got {v.shape}")
    if idx.ndim != 2 or idx.shape[1] != 3:
        raise ValueError(f"indices must have shape (T, 3), got {idx.shape}")
    if nrm.shape != v.shape:
        raise ValueError(f"normals must match vertices shape {v.shape}, got {nrm.shape}")
    return FaceMeshBuffer(buf.face_id, buf.content_hash, v, idx, nrm)


class IncrementalTessCache:
    """LRU per-face tessellation buffer cache keyed by ``(face_id, content_hash)``."""

    def __init__(self, max_entries: int = 8192) -> None:
        if max_entries < 1:
            raise ValueError("max_entries must be >= 1")
        self._max_entries = int(max_entries)
        self._store: OrderedDict[Tuple[str, str], FaceMeshBuffer] = OrderedDict()
        self._last_hashes: Dict[str, str] = {}
        self.total_hits: int = 0
        self.total_misses: int = 0
        self.total_evictions: int = 0

    @property
    def size(self) -> int:
        return len(self._store)

    def get(self, face_id: str, content_hash: str) -> Optional[FaceMeshBuffer]:
        key = (face_id, content_hash)
        buf = self._store.get(key)
        if buf is not None:
            self._store.move_to_end(key)
        return buf

    def put(self, buf: FaceMeshBuffer) -> None:
        validated = _validate_buffer(buf)
        key = (validated.face_id, validated.content_hash)
        self._store[key] = validated
        self._store.move_to_end(key)
        while len(self._store) > self._max_entries:
            self._store.popitem(last=False)
            self.total_evictions += 1

    def invalidate_face(self, face_id: str) -> int:
        keys = [k for k in self._store if k[0] == face_id]
        for k in keys:
            del self._store[k]
        self._last_hashes.pop(face_id, None)
        return len(keys)

    def clear(self) -> None:
        self._store.clear()
        self._last_hashes.clear()

    def rebuild_mesh(
        self,
        specs: Sequence[FaceTessSpec],
        tessellator: Callable[[FaceTessSpec, str], FaceMeshBuffer],
    ) -> CombinedMeshResult:
        """Rebuild combined mesh, invoking ``tessellator`` only on cache misses."""
        current_hashes = {s.face_id: compute_face_content_hash(s) for s in specs}
        diff = diff_face_hashes(self._last_hashes, current_hashes)

        buffers: List[FaceMeshBuffer] = []
        hits = 0
        misses = 0
        for s in specs:
            chash = current_hashes[s.face_id]
            cached = self.get(s.face_id, chash)
            if cached is not None:
                hits += 1
                buffers.append(cached)
            else:
                misses += 1
                fresh = _validate_buffer(tessellator(s, chash))
                self.put(fresh)
                buffers.append(fresh)

        self.total_hits += hits
        self.total_misses += misses
        self._last_hashes = current_hashes

        return assemble_combined_mesh(buffers, diff, hits, misses)


def assemble_combined_mesh(
    buffers: Sequence[FaceMeshBuffer],
    diff: FaceDiffReport,
    cache_hits: int,
    cache_misses: int,
) -> CombinedMeshResult:
    """Concatenate per-face buffers into a single indexed triangle mesh."""
    if not buffers:
        empty_v = np.zeros((0, 3), dtype=np.float32)
        empty_i = np.zeros((0, 3), dtype=np.uint32)
        return CombinedMeshResult(empty_v, empty_i, empty_v, {}, diff, cache_hits, cache_misses, 0)

    verts_list: List[np.ndarray] = []
    norms_list: List[np.ndarray] = []
    idx_list: List[np.ndarray] = []
    face_ranges: Dict[str, Tuple[int, int]] = {}

    v_offset = 0
    tri_offset = 0
    for buf in buffers:
        verts_list.append(buf.vertices)
        norms_list.append(buf.normals)
        idx_list.append(buf.indices + np.uint32(v_offset))
        t_cnt = buf.triangle_count
        face_ranges[buf.face_id] = (tri_offset, t_cnt)
        v_offset += buf.vertex_count
        tri_offset += t_cnt

    return CombinedMeshResult(
        vertices=np.concatenate(verts_list, axis=0),
        indices=np.concatenate(idx_list, axis=0),
        normals=np.concatenate(norms_list, axis=0),
        face_ranges=face_ranges,
        diff=diff,
        cache_hits=cache_hits,
        cache_misses=cache_misses,
        total_faces=len(buffers),
    )
