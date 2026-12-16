"""Scale, GPU/accelerator, and coupled-multiphysics real-part benchmark helpers."""

from __future__ import annotations

import contextlib
import io
from pathlib import Path
import platform
import sys
import time
from typing import Any

import numpy as np


def detect_accelerator_device() -> str:
    """Auto-detect CUDA/CuPy/PyTorch/JAX accelerator or report host CPU."""
    try:
        import cupy as cp  # type: ignore[import-not-found]

        n_dev = int(cp.cuda.runtime.getDeviceCount())
        if n_dev > 0:
            props = cp.cuda.runtime.getDeviceProperties(0)
            name = props.get("name", b"CUDA").decode("utf-8", errors="ignore")
            return f"CUDA via CuPy ({name})"
    except Exception:
        pass
    try:
        import torch  # type: ignore[import-not-found]

        if torch.cuda.is_available():
            return f"CUDA via PyTorch ({torch.cuda.get_device_name(0)})"
    except Exception:
        pass
    try:
        import jax  # type: ignore[import-not-found]

        devs = jax.devices()
        if devs and devs[0].platform != "cpu":
            return f"{devs[0].platform.upper()} via JAX ({devs[0].device_kind})"
    except Exception:
        pass
    return f"CPU ({platform.processor() or platform.machine()})"


def bench_scale_gpu_pipeline(
    n_instances: int = 10_000,
    n_verts: int = 100_000,
    n_moved: int = 256,
) -> list[dict[str, Any]]:
    """Benchmark 10k-instance BVH build/256-refit/Hi-Z+MDI cull and 100k-vert quantization."""
    from kenforma.gpu.first_paint_lod import (
        FirstPaintGpuPipeline,
        first_paint_leaf_pack,
        pack_first_paint_mesh_quantized,
    )

    t0 = time.perf_counter()
    pack = first_paint_leaf_pack(n_instances, pitch=0.35, half=0.05)
    pipe = FirstPaintGpuPipeline.from_leaf_pack(pack, leaf_size=8)
    build_ms = (time.perf_counter() - t0) * 1000.0

    moved = np.arange(0, min(n_moved, n_instances), dtype=np.int32)
    new_min = pipe.aabb_min[moved] + np.array([0.04, 0.0, 0.0], dtype=np.float32)
    new_max = pipe.aabb_max[moved] + np.array([0.04, 0.0, 0.0], dtype=np.float32)
    t1 = time.perf_counter()
    refit = pipe.refit_moved_instances(moved, new_min, new_max)
    refit_ms = (time.perf_counter() - t1) * 1000.0

    vp = np.eye(4, dtype=np.float32)
    vp[0, 0] = 0.04
    vp[1, 1] = 0.04
    vp[2, 2] = 0.04
    depth_buf = np.full((64, 64), 0.55, dtype=np.float32)
    t2 = time.perf_counter()
    cull = pipe.cull_frame(vp, depth_buffer=depth_buf)
    cull_ms = (time.perf_counter() - t2) * 1000.0

    rng = np.random.default_rng(2025)
    pos = rng.uniform(-50.0, 50.0, size=(n_verts, 3)).astype(np.float32)
    norms = rng.normal(size=(n_verts, 3)).astype(np.float32)
    norms /= np.maximum(np.linalg.norm(norms, axis=1, keepdims=True), 1e-6)
    idx = np.arange((n_verts // 3) * 3, dtype=np.uint32)
    t3 = time.perf_counter()
    qmesh = pack_first_paint_mesh_quantized(pos, norms, idx, normal_bits=16)
    quant_ms = (time.perf_counter() - t3) * 1000.0

    return [
        {
            "category": "Scale GPU Pipeline",
            "name": f"IncrementalBvh build ({n_instances:,} inst)",
            "cold_ms": build_ms,
            "warm_ms": None,
            "speedup_x": None,
            "detail": f"{pipe.telemetry().bvh_node_count} nodes",
        },
        {
            "category": "Scale GPU Pipeline",
            "name": f"IncrementalBvh refit ({len(moved)} moved / {n_instances:,} inst)",
            "cold_ms": refit_ms,
            "warm_ms": None,
            "speedup_x": None,
            "detail": f"{refit.leaves_updated} leaves updated",
        },
        {
            "category": "Scale GPU Pipeline",
            "name": f"Hi-Z + MDI cull ({n_instances:,} inst)",
            "cold_ms": cull_ms,
            "warm_ms": None,
            "speedup_x": None,
            "detail": f"{cull.hiz_survivors}/{cull.total_instances} vis, {cull.mdi_draw_count} MDI",
        },
        {
            "category": "Scale GPU Pipeline",
            "name": f"16-bit mesh quantization ({n_verts:,} verts)",
            "cold_ms": quant_ms,
            "warm_ms": None,
            "speedup_x": None,
            "detail": f"{qmesh.vertex_compression_ratio:.2f}x vert ratio, err={qmesh.max_position_error_mm:.4f} mm",
        },
    ]


def bench_scale_assembly(
    body_counts: tuple[int, ...] = (100, 500),
    n_aabbs: int = 10_000,
) -> list[dict[str, Any]]:
    """Benchmark 100-body & 500-body sparse_se3_solver and 10k-AABB spatial_hash_broadphase."""
    from kenforma.assembly.sparse_se3_solver import MateConstraintSE3, SE3Pose, solve_sparse_se3_mates
    from kenforma.assembly.spatial_hash_broadphase import spatial_hash_broadphase

    rows: list[dict[str, Any]] = []
    for n_bodies in body_counts:
        poses = [
            SE3Pose(
                rotation=np.eye(3, dtype=np.float64),
                translation=np.array([i * 10.0 + (0.15 if i > 0 else 0.0), 0.0, 0.0], dtype=np.float64),
            )
            for i in range(n_bodies)
        ]
        mates = [MateConstraintSE3(kind="ground", body1=0)] + [
            MateConstraintSE3(
                kind="coincident_point",
                body1=i,
                body2=i + 1,
                p1=(10.0, 0.0, 0.0),
                p2=(0.0, 0.0, 0.0),
            )
            for i in range(n_bodies - 1)
        ]
        t0 = time.perf_counter()
        res = solve_sparse_se3_mates(poses, mates, tol=1e-9, max_iterations=30)
        dt = (time.perf_counter() - t0) * 1000.0
        rows.append(
            {
                "category": "Scale Assembly",
                "name": f"sparse_se3_solver ({n_bodies} bodies / {len(mates)} mates)",
                "cold_ms": dt,
                "warm_ms": None,
                "speedup_x": None,
                "detail": f"iters={res.iterations}, residual={res.residual_norm:.2e}, converged={res.converged}",
            }
        )

    rng = np.random.default_rng(155)
    centers = rng.uniform(0.0, 500.0, size=(n_aabbs, 3))
    lo = centers - 1.5
    hi = centers + 1.5
    t1 = time.perf_counter()
    sh_res = spatial_hash_broadphase(lo, hi, cell_size=6.0)
    sh_ms = (time.perf_counter() - t1) * 1000.0
    rows.append(
        {
            "category": "Scale Assembly",
            "name": f"spatial_hash_broadphase ({n_aabbs:,} AABBs)",
            "cold_ms": sh_ms,
            "warm_ms": None,
            "speedup_x": None,
            "detail": f"{len(sh_res.pairs)} candidate pairs",
        }
    )
    return rows


def bench_multiphysics_cli_and_part_api(repo_root: Path) -> list[dict[str, Any]]:
    """Benchmark coupled multiphysics CLI (`kenforma analyze`) and `Part.analyze(...)`."""
    from kenforma.runner import KenformaRunner, main as cli_main

    part_path = str(repo_root / "examples/filleted_block.kenforma")
    res = KenformaRunner().run(part_path)
    assert res.success and res.part is not None
    part = res.part
    modes = ("cnc_cycle", "bolted_joint", "gear_stress")
    rows: list[dict[str, Any]] = []

    for mode in modes:
        buf_out = io.StringIO()
        buf_err = io.StringIO()
        old_argv = sys.argv
        sys.argv = ["kenforma", "analyze", part_path, "--mode", mode, "--json"]
        t0 = time.perf_counter()
        try:
            with contextlib.redirect_stdout(buf_out), contextlib.redirect_stderr(buf_err):
                rc = cli_main()
        except SystemExit as exc:
            rc = exc.code if isinstance(exc.code, int) else 0
        finally:
            sys.argv = old_argv
        dt_cli = (time.perf_counter() - t0) * 1000.0
        rows.append(
            {
                "category": "Multiphysics CLI",
                "name": f"kenforma analyze --mode {mode}",
                "cold_ms": dt_cli,
                "warm_ms": None,
                "speedup_x": None,
                "detail": f"exit={rc}",
            }
        )

        t1 = time.perf_counter()
        out = part.analyze(mode, use_occ=False)
        dt_api = (time.perf_counter() - t1) * 1000.0
        rows.append(
            {
                "category": "Multiphysics Part API",
                "name": f"Part.analyze('{mode}')",
                "cold_ms": dt_api,
                "warm_ms": None,
                "speedup_x": None,
                "detail": type(out).__name__,
            }
        )
    return rows


def bench_gpu_compute_kernels(
    n_pairs: int = 100_000,
    n_spheres: int = 100_000,
    n_verts: int = 1_000_000,
    sdf_grid: int = 64,
) -> list[dict[str, Any]]:
    """Benchmark v0.5.0 GPU/CUDA compute kernels at 100k-1M scale with throughput & parity."""
    from kenforma.gpu._cuda_compute_kernels import benchmark_gpu_vs_cpu_kernels

    n_inst = max(int(n_pairs), int(n_spheres))
    res = benchmark_gpu_vs_cpu_kernels(
        n_instances=n_inst,
        n_verts=int(n_verts),
        sdf_res=int(sdf_grid),
    )
    tag = f"backend={res['backend']} ({res['device']}, gpu={res['is_gpu']})"
    labels = {
        "batched_aabb_refit": f"gpu_batched_aabb_refit ({n_inst:,} pairs)",
        "hiz_mdi_cull": f"gpu_hiz_mdi_cull ({n_inst:,} spheres)",
        "quantize_mesh_16bit": f"gpu_quantize_mesh_16bit ({int(n_verts):,} verts)",
        "narrowband_sdf_union": f"gpu_narrowband_sdf_boolean ({int(sdf_grid)}^3 = {int(sdf_grid)**3:,} vox)",
    }
    rows: list[dict[str, Any]] = []
    for k in res["kernels"]:
        extra = k["extra"]
        parts = [f"{k['throughput_melems_s']:.2f} M-elems/s"]
        if "visible" in extra:
            parts.append(f"{extra['visible']}/{n_inst} vis")
        if "compression_ratio" in extra:
            parts.append(f"{extra['compression_ratio']:.2f}x ratio")
        if res["is_gpu"]:
            parts.append(f"max_err={k['max_abs_err']:.2e}")
        parts.append(tag)
        rows.append(
            {
                "category": "GPU Compute Kernels",
                "name": labels[k["kernel"]],
                "cold_ms": float(k["cpu_ms"]) if res["is_gpu"] else float(k["active_ms"]),
                "warm_ms": float(k["active_ms"]) if res["is_gpu"] else None,
                "speedup_x": float(k["speedup_x"]) if res["is_gpu"] else None,
                "detail": ", ".join(parts),
            }
        )
    return rows


def _make_stepped_plate_part(*, top_boss_depth_mm: float = 10.0) -> Any:
    """Build a multi-feature OCC Part with base, 3 stepped bosses, fillet, and top boss."""
    from kenforma.color import ColorRegistry
    from kenforma.part import Material, Part
    from kenforma.units import UnitSystem, mm

    part = Part(
        name="partial_rebuild_bench",
        units=UnitSystem("mm", "degree"),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    z = 0.0 * mm

    @part.sketch(part.XY_plane)
    def base_sk(sk):
        sk.polyline([(z, z), (80.0 * mm, z), (80.0 * mm, 60.0 * mm), (z, 60.0 * mm)], name="b0")
        return sk

    part.extrude(base_sk, depth=10.0 * mm, name="BasePlate")
    part.fillet(part.named_face("BasePlate.top"), radius=1.5 * mm, name="BaseFillet")

    @part.sketch(part.plane_from_face("BasePlate.top"))
    def mid1_sk(sk):
        sk.polyline(
            [(8.0 * mm, 8.0 * mm), (72.0 * mm, 8.0 * mm), (72.0 * mm, 52.0 * mm), (8.0 * mm, 52.0 * mm)],
            name="b1",
        )
        return sk

    part.extrude(mid1_sk, depth=8.0 * mm, name="StepOne")
    part.fillet(part.named_face("StepOne.top"), radius=1.2 * mm, name="StepOneFillet")

    @part.sketch(part.plane_from_face("StepOne.top"))
    def mid2_sk(sk):
        sk.polyline(
            [(16.0 * mm, 14.0 * mm), (64.0 * mm, 14.0 * mm), (64.0 * mm, 46.0 * mm), (16.0 * mm, 46.0 * mm)],
            name="b2",
        )
        return sk

    part.extrude(mid2_sk, depth=8.0 * mm, name="StepTwo")

    @part.sketch(part.plane_from_face("StepTwo.top"))
    def top_sk(sk):
        sk.polyline(
            [(24.0 * mm, 20.0 * mm), (56.0 * mm, 20.0 * mm), (56.0 * mm, 40.0 * mm), (24.0 * mm, 40.0 * mm)],
            name="b3",
        )
        return sk

    part.extrude(top_sk, depth=top_boss_depth_mm * mm, name="TopBoss")
    return part


def bench_occ_prefix_checkpoint_partial_rebuild() -> list[dict[str, Any]]:
    """Benchmark cold full OCC build vs editing last feature with PrefixCheckpointStore."""
    from kenforma.export._step._eval_prefix_checkpoint import PrefixCheckpointStore
    from kenforma.export._step.evaluator import FeatureEvaluator

    store = PrefixCheckpointStore(max_entries=64)
    part_cold = _make_stepped_plate_part(top_boss_depth_mm=10.0)
    t0 = time.perf_counter()
    ev_cold = FeatureEvaluator(part_cold, prefix_checkpoints=store)
    ev_cold.evaluate(use_cache=True)
    cold_ms = (time.perf_counter() - t0) * 1000.0

    part_edited = _make_stepped_plate_part(top_boss_depth_mm=18.0)
    t1 = time.perf_counter()
    ev_partial = FeatureEvaluator(part_edited, prefix_checkpoints=store)
    ev_partial.evaluate(use_cache=True)
    partial_ms = (time.perf_counter() - t1) * 1000.0
    tel = ev_partial.partial_rebuild_telemetry
    assert tel is not None

    return [
        {
            "category": "OCC Partial Rebuild",
            "name": "PrefixCheckpointStore (10-feature edit last)",
            "cold_ms": cold_ms,
            "warm_ms": partial_ms,
            "speedup_x": cold_ms / max(partial_ms, 1e-4),
            "detail": (
                f"resumed_idx={tel.resumed_from_index}, "
                f"skipped={tel.features_skipped}/{tel.total_features}, "
                f"rebuilt={tel.features_rebuilt}"
            ),
        }
    ]


def bench_gpu_steady_state_kernels(
    n_instances: int = 100_000,
    n_verts: int = 1_000_000,
    sdf_res: int = 128,
    *,
    n_iters: int = 10,
) -> list[dict[str, Any]]:
    """Benchmark steady-state @jax.jit device-resident GPU kernels vs NumPy CPU."""
    from kenforma.gpu._cuda_jit_kernels import benchmark_gpu_steady_state

    res = benchmark_gpu_steady_state(
        n_instances=int(n_instances),
        n_verts=int(n_verts),
        sdf_res=int(sdf_res),
        n_iters=int(n_iters),
    )
    tag = f"backend={res['backend']} ({res['device']}, gpu={res['is_gpu']})"
    labels = {
        "aabb_refit": f"jit_aabb_refit ({int(n_instances):,} pairs)",
        "hiz_mdi_cull": f"jit_hiz_mdi_cull ({int(n_instances):,} spheres)",
        "quantize_mesh_16bit": f"jit_quantize_mesh_16bit ({int(n_verts):,} verts)",
        "narrowband_sdf_boolean": f"jit_narrowband_sdf_boolean ({int(sdf_res)}^3 = {int(sdf_res)**3:,} vox)",
    }
    rows: list[dict[str, Any]] = []
    for k in res["kernels"]:
        parts = [f"{k['throughput_melems_s']:.2f} M-elems/s"]
        if res["is_gpu"]:
            parts.append(f"max_err={k['max_abs_err']:.2e}")
        parts.append(tag)
        rows.append(
            {
                "category": "GPU Steady-State JIT Kernels",
                "name": labels[k["kernel"]],
                "cold_ms": float(k["cpu_ms"]),
                "warm_ms": float(k["steady_gpu_ms"]) if res["is_gpu"] else None,
                "speedup_x": float(k["speedup_x"]) if res["is_gpu"] else None,
                "detail": ", ".join(parts),
            }
        )
    return rows
