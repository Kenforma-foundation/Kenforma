"""Wave 1 live GPU hot-path wiring for first-paint LOD.

Provides Hi-Z/MDI culling, incremental BVH refit, and optional 16-bit mesh
quantization with unified frame telemetry. Extracted from
:mod:`kenforma.gpu.first_paint_lod` and re-exported there for backwards
compatibility.
"""
from __future__ import annotations

from dataclasses import dataclass
import time
from typing import Optional, Sequence

import numpy as np

from kenforma.gpu._cuda_compute_kernels import (
    ComputeBackendInfo,
    detect_compute_backend,
)
from kenforma.gpu._lod_types import FirstPaintGridHandle, FirstPaintLeafPack


@dataclass(frozen=True)
class HiZMdiCullTelemetry:
    """Live telemetry from frustum + Hi-Z occlusion culling and MDI compaction."""

    total_instances: int
    frustum_survivors: int
    hiz_survivors: int
    culled_frustum: int
    culled_hiz: int
    mdi_draw_count: int
    used_hiz: bool
    visible_indices: np.ndarray
    mdi_commands: np.ndarray
    compacted_instance_ids: np.ndarray


@dataclass(frozen=True)
class FirstPaintPipelineTelemetry:
    """Live telemetry snapshot for ``FirstPaintGpuPipeline``."""

    n_instances: int
    bvh_node_count: int
    refit_calls: int
    total_moved_instances: int
    last_refit_bloat_ratio: float
    rebuild_recommended: bool
    quantized_mesh_count: int
    avg_vertex_compression_ratio: float
    last_cull_visible: int
    last_cull_mdi_draws: int
    compute_backend: str = "numpy"
    compute_device: str = "cpu"
    compute_is_gpu: bool = False
    last_cull_ms: float = 0.0
    last_refit_ms: float = 0.0


def cull_first_paint_hiz_mdi(
    aabb_min: np.ndarray,
    aabb_max: np.ndarray,
    view_proj: np.ndarray,
    *,
    mesh_ids: Optional[np.ndarray] = None,
    templates: Optional[dict] = None,
    depth_buffer: Optional[np.ndarray] = None,
    hiz_pyramid: object = None,
    depth_bias: float = 0.0001,
) -> HiZMdiCullTelemetry:
    """Run frustum + optional Hi-Z occlusion culling and MDI draw compaction."""
    from kenforma.gpu.hiz_mdi_culler import (
        MeshDrawTemplate,
        build_hiz_pyramid,
        cull_and_compact_instances,
    )

    lo = np.asarray(aabb_min, dtype=np.float32)
    hi = np.asarray(aabb_max, dtype=np.float32)
    n = int(lo.shape[0])
    centers = 0.5 * (lo + hi)
    radii = 0.5 * np.linalg.norm(hi - lo, axis=1).astype(np.float32)

    mids = np.zeros(n, dtype=np.int32) if mesh_ids is None else np.asarray(mesh_ids, dtype=np.int32)
    tmpls = {0: MeshDrawTemplate(mesh_id=0, index_count=36)} if templates is None else templates
    pyr = hiz_pyramid if hiz_pyramid is not None else (
        build_hiz_pyramid(depth_buffer) if depth_buffer is not None else None
    )

    res = cull_and_compact_instances(
        centers=centers,
        radii=radii,
        mesh_ids=mids,
        templates=tmpls,
        view_proj=np.asarray(view_proj, dtype=np.float32),
        hiz_pyramid=pyr,
        depth_bias=depth_bias,
    )
    return HiZMdiCullTelemetry(
        total_instances=res.total_instances,
        frustum_survivors=res.frustum_survivors,
        hiz_survivors=res.hiz_survivors,
        culled_frustum=res.culled_frustum,
        culled_hiz=res.culled_hiz,
        mdi_draw_count=int(res.mdi_commands.shape[0]),
        used_hiz=pyr is not None,
        visible_indices=res.visible_indices,
        mdi_commands=res.mdi_commands,
        compacted_instance_ids=res.compacted_instance_ids,
    )


def pack_first_paint_mesh_quantized(
    positions: np.ndarray,
    normals: np.ndarray,
    indices: np.ndarray,
    *,
    normal_bits: int = 16,
):
    """Quantize mesh vertices (16-bit AABB) and octahedral normals for GPU upload."""
    from kenforma.gpu.mesh_quantizer import quantize_mesh

    return quantize_mesh(positions, normals, indices, normal_bits=normal_bits)


class FirstPaintGpuPipeline:
    """Stateful first-paint GPU pipeline combining BVH refit, Hi-Z/MDI, and quantization."""

    def __init__(
        self,
        aabb_min: np.ndarray,
        aabb_max: np.ndarray,
        *,
        leaf_size: int = 8,
        bloat_rebuild_threshold: float = 1.5,
        backend: str = "auto",
    ) -> None:
        from kenforma.gpu.incremental_bvh_refit import IncrementalBvh

        self.aabb_min = np.asarray(aabb_min, dtype=np.float32).copy()
        self.aabb_max = np.asarray(aabb_max, dtype=np.float32).copy()
        self._backend_info: ComputeBackendInfo = detect_compute_backend(backend)
        self._bvh = IncrementalBvh(
            self.aabb_min,
            self.aabb_max,
            leaf_size=leaf_size,
            bloat_rebuild_threshold=bloat_rebuild_threshold,
        )
        self._quantized_meshes: dict = {}
        self._mesh_templates: dict = {}
        self._refit_calls = 0
        self._total_moved = 0
        self._last_refit = None
        self._last_cull: Optional[HiZMdiCullTelemetry] = None
        self._last_refit_ms = 0.0
        self._last_cull_ms = 0.0

    @property
    def compute_backend_info(self) -> ComputeBackendInfo:
        """Return active compute backend metadata."""
        return self._backend_info

    @classmethod
    def from_leaf_pack(
        cls,
        leaf_pack: FirstPaintLeafPack,
        *,
        leaf_size: int = 8,
        bloat_rebuild_threshold: float = 1.5,
    ) -> "FirstPaintGpuPipeline":
        """Construct a live pipeline directly from a ``FirstPaintLeafPack``."""
        return cls(
            leaf_pack.mins,
            leaf_pack.maxs,
            leaf_size=leaf_size,
            bloat_rebuild_threshold=bloat_rebuild_threshold,
        )

    @classmethod
    def from_grid_handle(
        cls,
        handle: FirstPaintGridHandle,
        *,
        leaf_size: int = 8,
        bloat_rebuild_threshold: float = 1.5,
    ) -> "FirstPaintGpuPipeline":
        """Construct a live pipeline directly from a ``FirstPaintGridHandle``."""
        if handle.leaf_pack is not None:
            return cls.from_leaf_pack(
                handle.leaf_pack,
                leaf_size=leaf_size,
                bloat_rebuild_threshold=bloat_rebuild_threshold,
            )
        if handle.pack is not None:
            return cls(
                handle.pack.mins,
                handle.pack.maxs,
                leaf_size=leaf_size,
                bloat_rebuild_threshold=bloat_rebuild_threshold,
            )
        raise ValueError("FirstPaintGridHandle has neither leaf_pack nor pack")

    def register_mesh(
        self,
        mesh_id: int,
        positions: np.ndarray,
        normals: np.ndarray,
        indices: np.ndarray,
        *,
        quantize: bool = True,
        normal_bits: int = 16,
    ):
        """Register a mesh draw template with optional 16-bit vertex/normal quantization."""
        from kenforma.gpu import first_paint_lod as _fpl
        from kenforma.gpu.hiz_mdi_culler import MeshDrawTemplate

        idx_arr = np.asarray(indices, dtype=np.uint32).ravel()
        self._mesh_templates[int(mesh_id)] = MeshDrawTemplate(
            mesh_id=int(mesh_id),
            index_count=int(idx_arr.size),
        )
        if quantize:
            qmesh = _fpl.pack_first_paint_mesh_quantized(
                positions, normals, idx_arr, normal_bits=normal_bits
            )
            self._quantized_meshes[int(mesh_id)] = qmesh
            return qmesh
        return None

    def refit_moved_instances(
        self,
        instance_ids: Sequence[int],
        new_aabb_min: np.ndarray,
        new_aabb_max: np.ndarray,
    ):
        """Apply O(K log N) selective BVH refit for moving instances."""
        t0 = time.perf_counter()
        ids = np.asarray(instance_ids, dtype=np.int32)
        nmin = np.asarray(new_aabb_min, dtype=np.float32)
        nmax = np.asarray(new_aabb_max, dtype=np.float32)
        stats = self._bvh.refit_instances(ids, nmin, nmax)
        if ids.size > 0:
            self.aabb_min[ids] = nmin
            self.aabb_max[ids] = nmax
        self._refit_calls += 1
        self._total_moved += int(stats.moved_instances)
        self._last_refit = stats
        self._last_refit_ms = (time.perf_counter() - t0) * 1000.0
        return stats

    def cull_frame(
        self,
        view_proj: np.ndarray,
        *,
        mesh_ids: Optional[np.ndarray] = None,
        templates: Optional[dict] = None,
        depth_buffer: Optional[np.ndarray] = None,
        hiz_pyramid: object = None,
        depth_bias: float = 0.0001,
    ) -> HiZMdiCullTelemetry:
        """Cull live instances against frustum + optional Hi-Z pyramid and emit MDI commands."""
        from kenforma.gpu import first_paint_lod as _fpl

        t0 = time.perf_counter()
        use_templates = templates if templates is not None else (
            self._mesh_templates if self._mesh_templates else None
        )
        tel = _fpl.cull_first_paint_hiz_mdi(
            self.aabb_min,
            self.aabb_max,
            view_proj,
            mesh_ids=mesh_ids,
            templates=use_templates,
            depth_buffer=depth_buffer,
            hiz_pyramid=hiz_pyramid,
            depth_bias=depth_bias,
        )
        self._last_cull = tel
        self._last_cull_ms = (time.perf_counter() - t0) * 1000.0
        return tel

    def telemetry(self) -> FirstPaintPipelineTelemetry:
        """Return live telemetry across BVH refit, Hi-Z/MDI culling, and mesh quantization."""
        ratios = [q.vertex_compression_ratio for q in self._quantized_meshes.values()]
        avg_ratio = float(sum(ratios) / len(ratios)) if ratios else 1.0
        return FirstPaintPipelineTelemetry(
            n_instances=int(self.aabb_min.shape[0]),
            bvh_node_count=self._bvh.node_count,
            refit_calls=self._refit_calls,
            total_moved_instances=self._total_moved,
            last_refit_bloat_ratio=(
                self._last_refit.surface_area_bloat_ratio if self._last_refit is not None else 1.0
            ),
            rebuild_recommended=(
                self._last_refit.rebuild_recommended if self._last_refit is not None else False
            ),
            quantized_mesh_count=len(self._quantized_meshes),
            avg_vertex_compression_ratio=avg_ratio,
            last_cull_visible=(
                self._last_cull.hiz_survivors if self._last_cull is not None else 0
            ),
            last_cull_mdi_draws=(
                self._last_cull.mdi_draw_count if self._last_cull is not None else 0
            ),
            compute_backend=self._backend_info.name,
            compute_device=self._backend_info.device,
            compute_is_gpu=self._backend_info.is_gpu,
            last_cull_ms=self._last_cull_ms,
            last_refit_ms=self._last_refit_ms,
        )


__all__ = [
    'FirstPaintGpuPipeline',
    'FirstPaintPipelineTelemetry',
    'HiZMdiCullTelemetry',
    'cull_first_paint_hiz_mdi',
    'pack_first_paint_mesh_quantized',
]
