"""Deduplicated leaf-Part B-Rep evaluation cache & GPU/vectorized AABB broadphase.

Evaluates each unique leaf ``Part`` (keyed by geometry/IR content hash across
top-level and nested subassemblies) at most once per query, caches its local
3D AABB, and places individual ``PartInstance`` solids via
``BRepBuilderAPI_Transform(..., copy=True)``.

Also provides :func:`gpu_aabb_overlap_pairs`, a conservative vectorized/GPU
broad-phase AABB overlap filter backed by
``kenforma.gpu._cuda_engineering_kernels.gpu_batch_clearance_aabb`` (with
automatic NumPy CPU fallback when JAX/CUDA is absent).

Zero OCC, PyQt6, or OpenGL imports at module load.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import math
from typing import Any, Sequence

import numpy as np


@dataclass(frozen=True)
class EvalCacheStats:
    """Telemetry snapshot for one :class:`PartEvalCache` lifecycle."""

    unique_evaluations: int
    cache_hits: int
    total_requests: int
    placed_transforms: int

    @property
    def hit_rate(self) -> float:
        return (self.cache_hits / self.total_requests) if self.total_requests > 0 else 0.0


def _structural_ir_key(part: Any) -> str | None:
    """Deterministic fallback content digest when ``brep_reuse_key`` is unavailable."""
    features = getattr(part, '_features', None)
    if not features:
        return None
    rows = []
    for node in features:
        params = getattr(node, 'params', None) or {}
        scalar_items = []
        for k in sorted(params):
            v = params[k]
            if isinstance(v, (bool, int, float, str)) or v is None:
                scalar_items.append((str(k), v))
            elif hasattr(v, 'name'):
                scalar_items.append((str(k), str(v.name)))
            else:
                scalar_items.append((str(k), repr(v)))
        rows.append((
            str(getattr(node, 'kind', '')),
            str(getattr(node, 'name', '')),
            bool(getattr(node, 'suppressed', False)),
            scalar_items,
        ))
    payload = {
        'part_name': str(getattr(part, 'name', '')),
        'rollback': getattr(part, '_rollback_index', None),
        'features': rows,
    }
    raw = json.dumps(payload, sort_keys=True, default=str).encode('utf-8')
    return hashlib.sha256(raw).hexdigest()


def part_content_key(part: Any) -> tuple[str, Any]:
    """Return a stable content/IR hash key for deduplicating ``Part`` evaluations."""
    try:
        from kenforma.geometry.brep_cache import brep_reuse_key, memo_enabled

        if memo_enabled():
            hashed = brep_reuse_key(part)
            if hashed is not None:
                return ('brep_hash', hashed)
    except Exception:
        pass

    ir_digest = _structural_ir_key(part)
    if ir_digest is not None:
        return ('ir_sha256', ir_digest)
    return ('id', id(part))


def _transform_mm_4x4(transform_si: Any) -> np.ndarray:
    """Copy a 4x4 SI (metres) transform and scale its translation column to mm."""
    mat = np.array(transform_si, dtype=np.float64, copy=True)
    mat[:3, 3] *= 1000.0
    return mat


def _gp_trsf_from_4x4(mat_mm: np.ndarray) -> Any:
    from OCC.Core.gp import gp_Trsf

    trsf = gp_Trsf()
    trsf.SetValues(
        float(mat_mm[0, 0]), float(mat_mm[0, 1]), float(mat_mm[0, 2]), float(mat_mm[0, 3]),
        float(mat_mm[1, 0]), float(mat_mm[1, 1]), float(mat_mm[1, 2]), float(mat_mm[1, 3]),
        float(mat_mm[2, 0]), float(mat_mm[2, 1]), float(mat_mm[2, 2]), float(mat_mm[2, 3]),
    )
    return trsf


class PartEvalCache:
    """Content-hashed B-Rep evaluation & instance-placement cache for assemblies.

    Implements a ``dict``-compatible subset (``__contains__``, ``__getitem__``,
    ``__setitem__``) so it can be passed directly into existing clash helpers
    that expect a ``local_solids`` mapping while recording deduplication stats.
    """

    def __init__(self) -> None:
        self._local_solids: dict[tuple[str, Any], Any] = {}
        self._local_aabbs: dict[tuple[str, Any], tuple[float, float, float, float, float, float] | None] = {}
        self._placed_solids: dict[int, Any] = {}
        self._unique_evals = 0
        self._cache_hits = 0
        self._total_requests = 0
        self._placed_transforms = 0

    def __contains__(self, key: Any) -> bool:
        return key in self._local_solids

    def __getitem__(self, key: Any) -> Any:
        return self._local_solids[key]

    def __setitem__(self, key: Any, value: Any) -> None:
        self._local_solids[key] = value

    def stats(self) -> EvalCacheStats:
        return EvalCacheStats(
            unique_evaluations=self._unique_evals,
            cache_hits=self._cache_hits,
            total_requests=self._total_requests,
            placed_transforms=self._placed_transforms,
        )

    def get_local_solid(self, inst: Any) -> Any | None:
        """Evaluate *inst.part* once per unique content key and return its local solid."""
        from kenforma.export.step import FeatureEvaluator
        from kenforma.geometry.brep_cache import install
        from kenforma.part.active import has_active_solid

        install()
        part = inst.part
        if part is None:
            return None

        self._total_requests += 1
        key = part_content_key(part)
        if key in self._local_solids:
            self._cache_hits += 1
            return self._local_solids[key]

        if not has_active_solid(part):
            self._local_solids[key] = None
            return None

        self._unique_evals += 1
        _compound, shapes = FeatureEvaluator(part).evaluate()
        if not shapes:
            raise ValueError(
                f"instance {getattr(inst, 'name', '?')!r} evaluated to no solid "
                f"(part {getattr(part, 'name', '?')!r}); there is nothing to clash-check."
            )
        self._local_solids[key] = shapes[0]
        return shapes[0]

    def get_local_aabb(self, inst: Any) -> tuple[float, float, float, float, float, float] | None:
        """Return the cached part-local 3D AABB (mm) for *inst*."""
        part = getattr(inst, 'part', None)
        if part is None:
            return None
        key = part_content_key(part)
        if key in self._local_aabbs:
            return self._local_aabbs[key]

        local = self.get_local_solid(inst)
        if local is None:
            self._local_aabbs[key] = None
            return None

        from OCC.Core.Bnd import Bnd_Box
        from OCC.Core.BRepBndLib import brepbndlib

        bnd = Bnd_Box()
        brepbndlib.Add(local, bnd)
        if bnd.IsVoid():
            box = (-math.inf, -math.inf, -math.inf, math.inf, math.inf, math.inf)
        else:
            vals = bnd.Get()
            box = (
                tuple(float(v) for v in vals)
                if all(math.isfinite(float(v)) for v in vals)
                else (-math.inf, -math.inf, -math.inf, math.inf, math.inf, math.inf)
            )
        self._local_aabbs[key] = box
        return box

    def get_placed_solid(self, inst: Any) -> Any | None:
        """Return *inst*'s world-placed OCC solid (mm) using ``BRepBuilderAPI_Transform``."""
        inst_key = id(inst)
        if inst_key in self._placed_solids:
            return self._placed_solids[inst_key]

        local = self.get_local_solid(inst)
        if local is None:
            self._placed_solids[inst_key] = None
            return None

        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform

        xform = BRepBuilderAPI_Transform(local, _gp_trsf_from_4x4(_transform_mm_4x4(inst.transform)), True)
        placed = xform.Shape()
        self._placed_solids[inst_key] = placed
        self._placed_transforms += 1
        return placed

    def evaluate_assembly_leaves(
        self,
        assembly: Any,
        *,
        include_suppressed: bool = False,
    ) -> list[tuple[Any, Any]]:
        """Evaluate all leaf instances of *assembly* (including nested subassemblies)."""
        from kenforma.assembly.subassembly import iter_world_leaves

        out: list[tuple[Any, Any]] = []
        for leaf in iter_world_leaves(assembly, include_suppressed=include_suppressed):
            if getattr(leaf, 'part', None) is None:
                continue
            if not include_suppressed and bool(getattr(leaf, 'suppressed', False)):
                continue
            solid = self.get_placed_solid(leaf)
            if solid is not None:
                out.append((leaf, solid))
        return out


def gpu_aabb_overlap_pairs(
    boxes: Sequence[tuple[float, float, float, float, float, float] | None],
    *,
    tolerance_mm: float = 0.0,
    use_gpu: bool = True,
) -> tuple[list[tuple[int, int]], str]:
    """Find all overlapping/touching AABB index pairs via ``gpu_batch_clearance_aabb``.

    Conservative contract:
    - Any ``None`` box is skipped (no solid).
    - Any unbounded (non-finite) box pairs with every other non-None box so
      zero true clashes can ever be dropped.
    - Finite boxes are evaluated in one batched pass via
      :func:`kenforma.gpu._cuda_engineering_kernels.gpu_batch_clearance_aabb`
      (CUDA JAX JIT when available, automatic NumPy CPU fallback otherwise);
      every upper-triangle pair with ``clearance <= tolerance_mm`` survives.
    """
    finite_idx: list[int] = []
    unbounded_idx: list[int] = []
    mins_list: list[tuple[float, float, float]] = []
    maxs_list: list[tuple[float, float, float]] = []

    for i, box in enumerate(boxes):
        if box is None:
            continue
        if all(math.isfinite(float(v)) for v in box):
            finite_idx.append(i)
            mins_list.append((float(box[0]), float(box[1]), float(box[2])))
            maxs_list.append((float(box[3]), float(box[4]), float(box[5])))
        else:
            unbounded_idx.append(i)

    pairs: set[tuple[int, int]] = set()
    all_present = finite_idx + unbounded_idx
    for u in unbounded_idx:
        for other in all_present:
            if u != other:
                pairs.add((u, other) if u < other else (other, u))

    backend = 'numpy-cpu'
    if len(finite_idx) >= 2:
        # Pad by 1e-4 mm for float32 rounding safety so touching faces are never dropped;
        # avoid cold JAX JIT overhead on small N < 64 where vectorized NumPy is < 0.1 ms.
        pad = max(float(tolerance_mm), 0.0) + 1e-4
        native_pairs = None
        if use_gpu:
            from kenforma._native import aabb_overlap_pairs_native

            native_pairs = aabb_overlap_pairs_native(
                np.asarray(mins_list, dtype=np.float64),
                np.asarray(maxs_list, dtype=np.float64),
                margin=pad,
            )

        if native_pairs is not None:
            backend = 'cpp-openmp'
            for idx_a, idx_b in native_pairs.tolist():
                a = finite_idx[idx_a]
                b = finite_idx[idx_b]
                pairs.add((a, b) if a < b else (b, a))
        else:
            from kenforma.gpu._cuda_engineering_kernels import gpu_batch_clearance_aabb

            mins_arr = np.asarray(mins_list, dtype=np.float32)
            maxs_arr = np.asarray(maxs_list, dtype=np.float32)
            res = gpu_batch_clearance_aabb(
                mins_arr, maxs_arr, use_gpu=(use_gpu and len(finite_idx) >= 64),
            )
            backend = res.backend
            mat = res.clearance_matrix
            tri_i, tri_j = np.triu_indices(len(finite_idx), k=1)
            hits = np.nonzero(mat[tri_i, tri_j] <= pad)[0]
            for k in hits:
                a = finite_idx[int(tri_i[k])]
                b = finite_idx[int(tri_j[k])]
                pairs.add((a, b) if a < b else (b, a))

    return sorted(pairs), backend


__all__ = [
    'EvalCacheStats',
    'PartEvalCache',
    'gpu_aabb_overlap_pairs',
    'part_content_key',
]
