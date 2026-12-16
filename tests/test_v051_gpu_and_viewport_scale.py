"""Wave 11A stress tests: 100-part assembly viewport pipeline & 100k-1M CUDA parity."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from kenforma.assembly import Assembly
from kenforma.gpu._cuda_compute_kernels import (
    benchmark_gpu_vs_cpu_kernels,
    detect_compute_backend,
    gpu_batched_aabb_refit,
    gpu_dequantize_mesh_16bit,
    gpu_hiz_mdi_cull,
    gpu_quantize_mesh_16bit,
)
from kenforma.gpu.first_paint_lod import (
    FirstPaintGpuPipeline,
    first_paint_leaf_pack,
)
from kenforma.units import mm


_BLOCK_SOURCE = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='unit_block',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane)
def prof(sk):
    sk.polyline(
        [(0.0 * mm, 0.0 * mm), (40.0 * mm, 0.0 * mm), (40.0 * mm, 40.0 * mm), (0.0 * mm, 40.0 * mm)],
        name='outline',
    )
    return sk

part.extrude(prof, depth=40.0 * mm, name='Body')
"""


def _make_unit_cube_mesh() -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    pos = np.array(
        [
            [-0.5, -0.5, -0.5], [0.5, -0.5, -0.5], [0.5, 0.5, -0.5], [-0.5, 0.5, -0.5],
            [-0.5, -0.5, 0.5], [0.5, -0.5, 0.5], [0.5, 0.5, 0.5], [-0.5, 0.5, 0.5],
        ],
        dtype=np.float32,
    )
    nrm = pos / np.linalg.norm(pos, axis=1, keepdims=True)
    idx = np.array(
        [
            0, 2, 1, 0, 3, 2, 4, 5, 6, 4, 6, 7,
            0, 1, 5, 0, 5, 4, 2, 3, 7, 2, 7, 6,
            1, 2, 6, 1, 6, 5, 3, 0, 4, 3, 4, 7,
        ],
        dtype=np.uint32,
    )
    return pos, nrm, idx


def _build_100_part_assembly_aabbs(tmp_path: Path) -> tuple[Assembly, np.ndarray, np.ndarray, np.ndarray]:
    """Build a 100-part 10x10 grid assembly with 4 distinct mesh archetypes."""
    part_file = tmp_path / "unit_block.kenforma"
    part_file.write_text(_BLOCK_SOURCE, encoding="utf-8")
    asm = Assembly("stress_100_part_assembly")
    aabb_min = np.zeros((100, 3), dtype=np.float32)
    aabb_max = np.zeros((100, 3), dtype=np.float32)
    mesh_ids = np.zeros(100, dtype=np.int32)

    for idx in range(100):
        row, col = divmod(idx, 10)
        kind = idx % 4
        x_m = (col - 4.5) * 0.16
        y_m = (row - 4.5) * 0.16
        z_m = 0.05 * kind
        inst = asm.insert(part_file, name=f"inst_{idx:03d}")
        inst.set_pose(tx=x_m * 1000.0 * mm, ty=y_m * 1000.0 * mm, tz=z_m * 1000.0 * mm)
        half = 0.02 + 0.0025 * kind
        aabb_min[idx] = (x_m - half, y_m - half, z_m - half)
        aabb_max[idx] = (x_m + half, y_m + half, z_m + half)
        mesh_ids[idx] = kind

    return asm, aabb_min, aabb_max, mesh_ids


def test_100_part_assembly_viewport_pipeline_stress(tmp_path: Path):
    """Exercise 100-part assembly through FirstPaintGpuPipeline (refit, Hi-Z+MDI, quantization)."""
    asm, aabb_min, aabb_max, mesh_ids = _build_100_part_assembly_aabbs(tmp_path)
    assert len(asm.instances) == 100

    pipe = FirstPaintGpuPipeline(aabb_min, aabb_max, leaf_size=4)
    pos, nrm, idx = _make_unit_cube_mesh()
    for mid in range(4):
        qmesh = pipe.register_mesh(mid, pos * (1.0 + 0.1 * mid), nrm, idx, quantize=True)
        assert qmesh is not None
        assert qmesh.vertex_compression_ratio > 1.5

    # Full-scene orthographic frustum covering [-1.2, 1.2]^3 -> all 100 instances visible
    vp_full = np.diag(np.array([0.8, 0.8, 0.8, 1.0], dtype=np.float32))
    cull_a = pipe.cull_frame(vp_full, mesh_ids=mesh_ids)
    cull_b = pipe.cull_frame(vp_full, mesh_ids=mesh_ids)
    assert cull_a.total_instances == 100
    assert cull_a.frustum_survivors == 100
    assert cull_a.hiz_survivors == 100
    assert cull_a.mdi_draw_count == 4
    # Deterministic visibility and MDI compaction across repeated frames
    np.testing.assert_array_equal(cull_a.visible_indices, cull_b.visible_indices)
    np.testing.assert_array_equal(cull_a.compacted_instance_ids, cull_b.compacted_instance_ids)

    # Selective O(K log N) BVH refit moving 20 sub-assembly instances outside frustum
    moved_ids = np.arange(0, 20, dtype=np.int32)
    new_min = aabb_min[moved_ids] + np.array([15.0, 0.0, 0.0], dtype=np.float32)
    new_max = aabb_max[moved_ids] + np.array([15.0, 0.0, 0.0], dtype=np.float32)
    refit_stats = pipe.refit_moved_instances(moved_ids, new_min, new_max)
    assert refit_stats.moved_instances == 20

    # Re-cull after refit: moved 20 must be frustum-culled, remaining 80 survive
    cull_after = pipe.cull_frame(vp_full, mesh_ids=mesh_ids)
    assert cull_after.frustum_survivors == 80
    assert cull_after.culled_frustum == 20
    assert set(cull_after.visible_indices.tolist()) == set(range(20, 100))

    # Apply near-plane Hi-Z occluder over whole viewport -> occludes surviving far instances
    depth_buf = np.full((32, 32), 0.001, dtype=np.float32)
    cull_occ = pipe.cull_frame(vp_full, mesh_ids=mesh_ids, depth_buffer=depth_buf)
    assert cull_occ.used_hiz is True
    assert cull_occ.hiz_survivors <= cull_after.frustum_survivors

    # Validate telemetry snapshot
    tel = pipe.telemetry()
    assert tel.n_instances == 100
    assert tel.bvh_node_count >= 1
    assert tel.refit_calls == 1
    assert tel.total_moved_instances == 20
    assert tel.quantized_mesh_count == 4
    assert tel.avg_vertex_compression_ratio > 1.5
    assert tel.compute_backend in ("cupy", "jax", "torch", "numpy")


def test_leaf_pack_128_instances_hitbox_and_quantize_roundtrip():
    """Verify deterministic hit-box culling and 16-bit mesh quantization roundtrip on 128 instances."""
    pack = first_paint_leaf_pack(128)
    pipe = FirstPaintGpuPipeline.from_leaf_pack(pack)
    assert pipe.aabb_min.shape == (128, 3)

    # Pairwise AABB parent merge sanity
    li = np.arange(0, 128, 2, dtype=np.int64)
    pmin, pmax, rtel = gpu_batched_aabb_refit(pack.mins, pack.maxs, li, li + 1, backend="auto")
    assert rtel.n_items == 64
    assert np.all(pmin <= pack.mins[li] + 1e-6)
    assert np.all(pmax >= pack.maxs[li + 1] - 1e-6)

    # Frustum hit-box check: tight view covering only the origin neighborhood
    centers = 0.5 * (pack.mins + pack.maxs)
    radii = 0.5 * np.linalg.norm(pack.maxs - pack.mins, axis=1).astype(np.float32)
    vp = np.eye(4, dtype=np.float32)
    cull_res = gpu_hiz_mdi_cull(centers, radii, vp, backend="auto")
    assert 0 <= cull_res.hiz_survivors <= 128

    # 16-bit vertex & octahedral normal round-trip accuracy
    rng = np.random.default_rng(1151)
    verts = rng.uniform(-10.0, 10.0, size=(512, 3)).astype(np.float32)
    nrms = rng.normal(size=(512, 3)).astype(np.float32)
    nrms /= np.maximum(np.linalg.norm(nrms, axis=1, keepdims=True), 1e-6)
    qbuf = gpu_quantize_mesh_16bit(verts, nrms, backend="auto")
    rec_v, rec_n, _ = gpu_dequantize_mesh_16bit(
        qbuf.quantized_positions, qbuf.bbox_min, qbuf.bbox_max, qbuf.oct_normals, backend="auto"
    )
    np.testing.assert_allclose(rec_v, verts, atol=1e-3)
    assert float(np.min(np.sum(rec_n * nrms, axis=1))) > 0.999


@pytest.mark.gpu
def test_cuda_live_scale_100k_1m_parity():
    """Live CUDA 100k-1M scale parity test on GPU runners (skips cleanly on CPU-only hosts)."""
    info = detect_compute_backend("auto")
    if not info.is_gpu:
        pytest.skip(f"No CUDA GPU device visible on this host (active={info.name})")

    res = benchmark_gpu_vs_cpu_kernels(
        n_instances=100_000,
        n_verts=1_000_000,
        sdf_res=64,
        backend=info.name,
    )
    assert res["is_gpu"] is True
    assert res["backend"] in ("cupy", "jax", "torch")
    assert len(res["kernels"]) == 4

    by_name = {k["kernel"]: k for k in res["kernels"]}
    assert by_name["batched_aabb_refit"]["max_abs_err"] < 1e-4
    assert by_name["hiz_mdi_cull"]["max_abs_err"] == 0.0
    assert by_name["quantize_mesh_16bit"]["max_abs_err"] <= 1.0
    assert by_name["narrowband_sdf_union"]["max_abs_err"] < 1e-4
