"""
kenforma.gpu.hybrid_bvh
=======================
Instanced BLAS reuse: one local AABB per shape fingerprint, world
boxes from per-instance transforms, SAH TLAS via ``BVHBuilder``.

Internal to the compile / host-identity path. Not in
``kenforma.gpu.__all__``. See ``docs/design/gpu-hybrid-bvh.md``.
DualBrep and a two-level feature BVH stay parked. Do not import
this from a per-frame function.
"""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Callable, Iterator, List, Optional, Sequence, Tuple

import numpy as np

from kenforma.bvh import AABB, BVHBuilder, BVHNode, instance_id

#: Grouping arms. ``id`` is what main's
#: ``_world_bboxes_for_instances`` did (one local AABB per
#: ``id(part)``). ``key`` is this slice: merge those objects when a
#: *live* feature-tree hash matches. ``none`` is one AABB per job —
#: not a main path; tests may use it only as a labelled control.
SHARE_NONE = 'none'
SHARE_ID = 'id'
SHARE_KEY = 'key'

#: Same 10 % + 5 mm floor ``GlslSdfCompiler._world_aabb_from_extents`` uses.
_WORLD_MARGIN_FRAC = 0.1
_WORLD_MARGIN_ABS = 0.005

#: Six float64s per local AABB (min + max).
_AABB_BYTES = 6 * 8

#: Entry-slab face names for a Z-extruded pad. Matches the named-face
#: stems an axis-aligned ``Pad`` extrude grows (top / bottom / side_*).
_FACE_BY_AXIS_HIGH = {
    (2, 1): 'top',
    (2, 0): 'bottom',
    (0, 1): 'side_0',
    (0, 0): 'side_1',
    (1, 1): 'side_2',
    (1, 0): 'side_3',
}

ExtentsFn = Callable[[object], Tuple[float, float, float, float, float, float]]
Job = Tuple[int, object, object]

#: One ``part_geometry_hash`` per ``id(part)`` for a compile / update
#: batch. ``compile_assembly`` used to hash every clone once to share
#: ``sdf_partdef``, then again for undrawn notes, world boxes, and
#: slot fingerprints (4× + 1 on a 128-clone grid). Not a public API.
_LIVE_KEY_CACHE: ContextVar[Optional[dict]] = ContextVar(
    'kenforma_gpu_live_key_cache', default=None)


@contextmanager
def _live_key_batch() -> Iterator[dict]:
    """Reuse live shape keys for the current compile / update.

    Re-entrant: a nested call (``update_assembly`` falling through
    to ``compile_assembly``) keeps the outer cache so clones are
    not hashed again.
    """
    existing = _LIVE_KEY_CACHE.get()
    if existing is not None:
        yield existing
        return
    token = _LIVE_KEY_CACHE.set({})
    try:
        yield _LIVE_KEY_CACHE.get()  # type: ignore[misc]
    finally:
        _LIVE_KEY_CACHE.reset(token)


@dataclass(frozen=True)
class _BlasEntry:
    """One shared local AABB. The Kenforma BLAS for a unique solid."""

    key: str
    extents: Tuple[float, float, float, float, float, float]


@dataclass
class _InstancedScene:
    """Shared BLAS table + the shipping SAH TLAS over world boxes."""

    blas: Tuple[_BlasEntry, ...]
    instance_blas: np.ndarray
    world_mins: np.ndarray
    world_maxs: np.ndarray
    nodes: List[BVHNode]
    extent_walks: int
    hash_calls: int
    share: str
    jobs: Tuple[Job, ...]
    slot_to_row: dict

    @property
    def n_instances(self) -> int:
        return int(self.instance_blas.shape[0])

    @property
    def n_blas(self) -> int:
        return len(self.blas)

    @property
    def blas_bytes(self) -> int:
        return self.n_blas * _AABB_BYTES

    @property
    def duplicated_bytes(self) -> int:
        return self.n_instances * _AABB_BYTES


def _world_aabb_bounds_from_extents(extents, transforms):
    """Vectorized world AABB + the compiler's 10 % margin.

    ``transforms`` is ``(N, 4, 4)``. Returns ``(mins, maxs)`` each
    ``(N, 3)``. Same 8-corner transform as
    ``GlslSdfCompiler._world_aabb_bounds_from_extents``.
    """
    xmin, xmax, ymin, ymax, zmin, zmax = extents
    corners = np.array(
        [[sx, sy, sz]
         for sx in (xmin, xmax)
         for sy in (ymin, ymax)
         for sz in (zmin, zmax)],
        dtype=np.float64)
    Ts = np.asarray(transforms, dtype=np.float64)
    R = Ts[:, :3, :3]
    t = Ts[:, :3, 3]
    world = np.einsum('nij,kj->nki', R, corners) + t[:, None, :]
    mn = world.min(axis=1)
    mx = world.max(axis=1)
    margin = (mx - mn).max(axis=1) * _WORLD_MARGIN_FRAC + _WORLD_MARGIN_ABS
    return mn - margin[:, None], mx + margin[:, None]


def _world_aabb_from_extents(extents, transform) -> AABB:
    """Scalar twin of :func:`_world_aabb_bounds_from_extents`."""
    xmin, xmax, ymin, ymax, zmin, zmax = extents
    corners = [[sx, sy, sz]
               for sx in (xmin, xmax)
               for sy in (ymin, ymax)
               for sz in (zmin, zmax)]
    T = np.asarray(transform, dtype=float)
    R = T[:3, :3]
    t = T[:3, 3]
    world = [list(R @ np.array(c) + t) for c in corners]
    mn = [min(w[i] for w in world) for i in range(3)]
    mx = [max(w[i] for w in world) for i in range(3)]
    margin = max((mx[i] - mn[i]) for i in range(3)) * _WORLD_MARGIN_FRAC + _WORLD_MARGIN_ABS
    return AABB(
        min=[v - margin for v in mn],
        max=[v + margin for v in mx],
    )


def _normalize_share(share) -> str:
    if share is True or share == SHARE_KEY:
        return SHARE_KEY
    if share is False or share == SHARE_NONE:
        return SHARE_NONE
    if share == SHARE_ID:
        return SHARE_ID
    raise ValueError(
        f'share must be {SHARE_KEY!r}, {SHARE_ID!r}, or {SHARE_NONE!r}, '
        f'not {share!r}')


def _live_shape_key(part) -> Tuple[str, bool]:
    """Share key that cannot reuse a stale stored ``geometry_hash``.

    ``instance_shape_key`` prefers a string ``part.geometry_hash``.
    A real :class:`~kenforma.part.Part` computes that property live,
    but a stuffed instance attribute (or a pin stub) can freeze a
    hash that no longer matches the feature tree. Feature-bearing
    objects always go through :func:`part_geometry_hash`.

    Returns ``(key, hashed)`` — ``hashed`` is True when this call
    ran ``part_geometry_hash``. A cache hit from
    :func:`_live_key_batch` returns ``hashed=False``. If the hash
    call raises, the key is ``id(part)`` — not
    ``instance_shape_key``, which can return a stale stored
    ``geometry_hash``.
    """
    cache = _LIVE_KEY_CACHE.get()
    if cache is not None:
        hit = cache.get(id(part))
        if hit is not None:
            return hit[0], False
    result = _compute_live_shape_key(part)
    if cache is not None:
        cache[id(part)] = result
    return result


def _compute_live_shape_key(part) -> Tuple[str, bool]:
    """Uncached :func:`_live_shape_key` body."""
    if getattr(part, '_features', None) or getattr(part, 'features', None):
        try:
            from kenforma.geometry import part_geometry_hash
            return f'hash:{part_geometry_hash(part)}', True
        except Exception:
            return f'id:{id(part)}', False
    from kenforma.gpu.shape_match import instance_shape_key
    return instance_shape_key(part), False


def _group_job_indices(jobs: Sequence[Job], *, share) -> Tuple[dict, int]:
    """Job-list indices that share one local AABB.

    Returns ``(groups, hash_calls)``. Keys are share labels; values
    are job-list indices (not instance slots). Slots stay on
    ``jobs[i][0]``.
    """
    mode = _normalize_share(share)
    if mode == SHARE_NONE:
        return {f'job:{job_i}': [job_i] for job_i in range(len(jobs))}, 0
    by_id: dict[int, list[int]] = {}
    part_of: dict[int, object] = {}
    for job_i, (_slot, part, _T) in enumerate(jobs):
        pid = id(part)
        by_id.setdefault(pid, []).append(job_i)
        part_of[pid] = part
    if mode == SHARE_ID:
        return {f'id:{pid}': idxs for pid, idxs in by_id.items()}, 0
    by_key: dict[str, list[int]] = {}
    hash_calls = 0
    for pid, idxs in by_id.items():
        key, hashed = _live_shape_key(part_of[pid])
        if hashed:
            hash_calls += 1
        by_key.setdefault(key, []).extend(idxs)
    return by_key, hash_calls


def _extents_and_boxes(
        jobs: Sequence[Job],
        extents_of: ExtentsFn,
        *,
        share=True,
) -> Tuple[dict, dict, List[Tuple[int, AABB]], int]:
    """One extent walk per group, then world boxes in job-list order."""
    if not jobs:
        return {}, {}, [], 0
    groups, hash_calls = _group_job_indices(jobs, share=share)
    extents: dict[str, tuple] = {}
    for key, idxs in groups.items():
        extents[key] = extents_of(jobs[idxs[0]][1])
    out: List[Optional[Tuple[int, AABB]]] = [None] * len(jobs)
    for key, idxs in groups.items():
        ext = extents[key]
        if len(idxs) == 1:
            job_i = idxs[0]
            slot, _part, T = jobs[job_i]
            out[job_i] = (slot, _world_aabb_from_extents(ext, T))
            continue
        Ts = np.stack([np.asarray(jobs[job_i][2], dtype=float) for job_i in idxs])
        mns, mxs = _world_aabb_bounds_from_extents(ext, Ts)
        for k, job_i in enumerate(idxs):
            out[job_i] = (jobs[job_i][0], AABB(
                min=mns[k].tolist(), max=mxs[k].tolist()))
    return groups, extents, out, hash_calls  # type: ignore[return-value]


def _world_boxes_for_jobs(
        jobs: Sequence[Job],
        extents_of: ExtentsFn,
        *,
        share=True,
) -> List[Tuple[int, AABB]]:
    """World AABBs for ``(slot, part, transform)`` rows.

    Production hook for
    ``GlslSdfCompiler._world_bboxes_for_instances``. Same boxes as
    calling :func:`_world_aabb_from_extents` per row when extents
    match.
    """
    _groups, _extents, boxes, _hash_calls = _extents_and_boxes(
        jobs, extents_of, share=share)
    return boxes


def _build_instanced_tlas(
        jobs: Sequence[Job],
        extents_of: ExtentsFn,
        *,
        share=True,
) -> _InstancedScene:
    """Shared (or main-equivalent) local AABBs, then the shipping SAH TLAS."""
    mode = _normalize_share(share)
    groups, extents, boxes, hash_calls = _extents_and_boxes(
        jobs, extents_of, share=mode)
    blas_keys = tuple(groups)
    blas = tuple(_BlasEntry(key=k, extents=extents[k]) for k in blas_keys)
    key_index = {k: i for i, k in enumerate(blas_keys)}
    instance_blas = np.empty(len(jobs), dtype=np.int32)
    for key, idxs in groups.items():
        instance_blas[np.asarray(idxs, dtype=np.int64)] = key_index[key]
    n = len(jobs)
    world_mins = np.empty((n, 3), dtype=np.float64)
    world_maxs = np.empty((n, 3), dtype=np.float64)
    slot_to_row: dict[int, int] = {}
    for job_i, (slot, box) in enumerate(boxes):
        world_mins[job_i] = box.min
        world_maxs[job_i] = box.max
        slot_to_row[int(slot)] = job_i
    nodes = BVHBuilder().build(boxes) if boxes else []
    return _InstancedScene(
        blas=blas,
        instance_blas=instance_blas,
        world_mins=world_mins,
        world_maxs=world_maxs,
        nodes=nodes,
        extent_walks=len(blas_keys),
        hash_calls=hash_calls,
        share=mode,
        jobs=tuple(jobs),
        slot_to_row=slot_to_row,
    )


def _aabb_leaf_sdf(scene: _InstancedScene):
    """Exact leaf field for :func:`instance_id`: distance to the world box."""

    def leaf_sdf(part_idx: int, p) -> float:
        row = scene.slot_to_row.get(int(part_idx))
        if row is None:
            return 1e9
        box = AABB(
            min=scene.world_mins[row].tolist(),
            max=scene.world_maxs[row].tolist(),
        )
        return box.distance_to(p)

    return leaf_sdf


def _point_hits(scene: _InstancedScene, points) -> List[int]:
    """``instance_id`` on the instanced TLAS for each point."""
    leaf = _aabb_leaf_sdf(scene)
    return [int(instance_id(scene.nodes, leaf, p)) for p in points]


def _slab_entry_face(ro, rd, mn, mx) -> Optional[str]:
    """Named face of the AABB the ray enters, or None on a miss."""
    from kenforma.gpu.orbit_select import ray_aabb_tmin_batch
    t = ray_aabb_tmin_batch(ro, rd, mn.reshape(1, 3), mx.reshape(1, 3))
    if not np.isfinite(t[0]):
        return None
    origin = np.asarray(ro, dtype=np.float64).reshape(3)
    direction = np.asarray(rd, dtype=np.float64).reshape(3)
    lo = np.asarray(mn, dtype=np.float64).reshape(3)
    hi = np.asarray(mx, dtype=np.float64).reshape(3)
    best_axis = 0
    best_high = 1
    best_ta = -1e300
    for a in range(3):
        d = float(direction[a])
        o = float(origin[a])
        if abs(d) < 1e-15:
            continue
        inv = 1.0 / d
        ta = (lo[a] - o) * inv
        tb = (hi[a] - o) * inv
        entry = ta if ta < tb else tb
        high = 0 if (ta < tb) else 1
        if entry >= best_ta:
            best_ta = entry
            best_axis = a
            best_high = high
    return _FACE_BY_AXIS_HIGH[(best_axis, best_high)]


def _ray_hits(scene: _InstancedScene, rays) -> List[Tuple[int, Optional[str]]]:
    """``(instance_slot, face_label)`` per ray. ``-1`` / None on a miss.

    Instance id is :func:`pick_instance_along_ray` on the shipping
    node table. Face is the entry slab of that instance's world box.
    """
    from kenforma.gpu.orbit_select import pick_instance_along_ray
    out: List[Tuple[int, Optional[str]]] = []
    nodes = scene.nodes
    for ro, rd in rays:
        slot = int(pick_instance_along_ray(nodes, ro, rd))
        if slot < 0:
            out.append((-1, None))
            continue
        row = scene.slot_to_row.get(slot)
        if row is None:
            out.append((-1, None))
            continue
        face = _slab_entry_face(
            ro, rd, scene.world_mins[row], scene.world_maxs[row])
        part = scene.jobs[row][1]
        stem = getattr(part, 'name', None) or 'Pad'
        label = f'{stem}.{face}' if face else None
        out.append((slot, label))
    return out
