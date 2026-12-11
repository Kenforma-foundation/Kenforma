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
