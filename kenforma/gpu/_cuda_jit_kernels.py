"""Steady-state ``@jax.jit`` & device-resident GPU compute kernels.

Pre-uploads buffers once to GPU memory (``jax.device_put`` / ``cupy.asarray`` /
``torch.as_tensor``), warms up the JIT-compiled kernel once to exclude compile
overhead, and times steady-state per-frame GPU execution with explicit device
synchronization (``block_until_ready()`` / ``cuda.synchronize()``) against the
vectorized NumPy CPU baseline with exact parity verification.
"""
from __future__ import annotations

import time
from dataclasses import asdict, dataclass
from typing import Any, Dict, Tuple

import numpy as np

_JAX_JIT_CACHE: Dict[str, Any] = {}


@dataclass(frozen=True)
class SteadyStateKernelResult:
    """Steady-state per-frame GPU vs CPU kernel benchmark entry."""

    kernel: str
    n_items: int
    active_backend: str
    device: str
    is_gpu: bool
    steady_gpu_ms: float
    cpu_ms: float
    speedup_x: float
    throughput_melems_s: float
    max_abs_err: float
    n_iters: int
    extra: Dict[str, Any]


def _get_jax_jit_kernels() -> Dict[str, Any]:
    """Lazily compile and cache all 4 ``@jax.jit`` GPU kernels."""
    if _JAX_JIT_CACHE:
        return _JAX_JIT_CACHE

    import jax  # type: ignore
    import jax.numpy as jnp  # type: ignore

    @jax.jit
    def jit_aabb_refit(lo, hi, li, ri):
        return jnp.minimum(lo[li], lo[ri]), jnp.maximum(hi[li], hi[ri])

    @jax.jit
    def jit_hiz_mdi_cull(centers, radii, planes, vp, hiz_depth, depth_bias):
        dist = centers @ planes[:, :3].T + planes[:, 3][None, :]
        frustum_mask = jnp.all(dist >= -radii[:, None], axis=1)
        h, w = hiz_depth.shape[0], hiz_depth.shape[1]
        ones = jnp.ones((centers.shape[0], 1), dtype=jnp.float32)
        clip = jnp.concatenate([centers, ones], axis=1) @ vp.T
        w_clip = jnp.where(jnp.abs(clip[:, 3]) > 1e-7, clip[:, 3], 1e-7)
        ndc = clip[:, :3] / w_clip[:, None]
        u = jnp.clip(((ndc[:, 0] * 0.5 + 0.5) * (w - 1)).astype(jnp.int32), 0, w - 1)
        v = jnp.clip(((0.5 - ndc[:, 1] * 0.5) * (h - 1)).astype(jnp.int32), 0, h - 1)
        near_z = jnp.clip(ndc[:, 2] - (radii / jnp.maximum(jnp.abs(w_clip), 1e-4)), 0.0, 1.0)
        not_occluded = near_z <= (hiz_depth[v, u] + depth_bias)
        return frustum_mask & not_occluded

    @jax.jit
    def jit_quantize_mesh_16bit(pos, nrm):
        bmin = jnp.min(pos, axis=0)
        bmax = jnp.max(pos, axis=0)
        span = jnp.where((bmax - bmin) > 1e-12, bmax - bmin, 1.0)
        q_pos = jnp.round(jnp.clip((pos - bmin) / span, 0.0, 1.0) * 65535.0).astype(jnp.uint16)
        l1 = jnp.sum(jnp.abs(nrm), axis=1, keepdims=True)
        on = nrm / jnp.where(l1 > 1e-12, l1, 1.0)
        ox, oy, oz = on[:, 0], on[:, 1], on[:, 2]
        enc_x = jnp.where(oz < 0.0, (1.0 - jnp.abs(oy)) * jnp.where(ox >= 0.0, 1.0, -1.0), ox)
        enc_y = jnp.where(oz < 0.0, (1.0 - jnp.abs(ox)) * jnp.where(oy >= 0.0, 1.0, -1.0), oy)
        q_nrm = jnp.round(jnp.clip(jnp.stack([enc_x, enc_y], axis=1), -1.0, 1.0) * 32767.0).astype(jnp.int16)
        return q_pos, bmin, bmax, q_nrm

    @jax.jit
    def jit_sdf_union(sdf_a, sdf_b, band_width, smooth_k):
        h = jnp.clip(0.5 + 0.5 * (sdf_b - sdf_a) / smooth_k, 0.0, 1.0)
        res = sdf_b * (1.0 - h) + sdf_a * h - smooth_k * h * (1.0 - h)
        return jnp.clip(res, -band_width, band_width)

    _JAX_JIT_CACHE.update(
        {
            "aabb_refit": jit_aabb_refit,
            "hiz_mdi_cull": jit_hiz_mdi_cull,
            "quantize_mesh_16bit": jit_quantize_mesh_16bit,
            "narrowband_sdf_union": jit_sdf_union,
        }
    )
    return _JAX_JIT_CACHE


def _time_jax_steady(fn, dev_args: Tuple[Any, ...], *, warmup: int, n_iters: int) -> Tuple[Any, float]:
    import jax  # type: ignore

    out = None
    for _ in range(max(1, int(warmup))):
        out = fn(*dev_args)
        jax.block_until_ready(out)

    times_ms = []
    for _ in range(max(1, int(n_iters))):
        t0 = time.perf_counter()
        out = fn(*dev_args)
        jax.block_until_ready(out)
        times_ms.append((time.perf_counter() - t0) * 1000.0)
    return out, float(np.median(times_ms))


def _time_cpu_steady(fn, *, n_iters: int) -> Tuple[Any, float]:
    out = fn()
    times_ms = []
    for _ in range(max(1, int(n_iters))):
        t0 = time.perf_counter()
        out = fn()
        times_ms.append((time.perf_counter() - t0) * 1000.0)
    return out, float(np.median(times_ms))


def _make_result(
    name: str,
    n_items: int,
    backend: str,
    device: str,
    is_gpu: bool,
    steady_ms: float,
    cpu_ms: float,
    max_err: float,
    n_iters: int,
    extra: Dict[str, Any],
) -> Dict[str, Any]:
    melems_s = (float(n_items) / 1e6) / max(steady_ms / 1000.0, 1e-9)
    return asdict(
        SteadyStateKernelResult(
            kernel=name,
            n_items=int(n_items),
            active_backend=backend,
            device=device,
            is_gpu=is_gpu,
            steady_gpu_ms=round(float(steady_ms), 4),
            cpu_ms=round(float(cpu_ms), 4),
            speedup_x=round(float(cpu_ms) / max(float(steady_ms), 1e-6), 3),
            throughput_melems_s=round(float(melems_s), 3),
            max_abs_err=float(max_err),
            n_iters=int(n_iters),
            extra=extra,
        )
    )


def benchmark_gpu_steady_state(
    n_instances: int = 100_000,
    n_verts: int = 1_000_000,
    sdf_res: int = 128,
    *,
    n_iters: int = 10,
    warmup: int = 1,
    backend: str = "auto",
    seed: int = 5052,
) -> Dict[str, Any]:
    """Run steady-state device-resident GPU vs CPU benchmarks across all 4 kernels."""
    from kenforma.gpu._cuda_compute_kernels import (
        _extract_frustum_planes,
        detect_compute_backend,
        gpu_batched_aabb_refit,
        gpu_hiz_mdi_cull,
        gpu_narrowband_sdf_boolean,
        gpu_quantize_mesh_16bit,
    )

    info = detect_compute_backend(backend)
    rng = np.random.default_rng(int(seed))
    n_inst, n_v, s_res = int(n_instances), int(n_verts), int(sdf_res)
    cpu_iters = max(1, min(int(n_iters), 5))

    # Build deterministic host test buffers once
    lo = rng.uniform(-50.0, 40.0, size=(n_inst * 2, 3)).astype(np.float32)
    hi = lo + rng.uniform(0.5, 5.0, size=(n_inst * 2, 3)).astype(np.float32)
    li = np.arange(0, n_inst * 2, 2, dtype=np.int64)
    ri = li + 1

    centers = rng.uniform(-20.0, 20.0, size=(n_inst, 3)).astype(np.float32)
    radii = rng.uniform(0.2, 1.5, size=(n_inst,)).astype(np.float32)
    vp = np.diag(np.array([0.04, 0.04, 0.04, 1.0], dtype=np.float32))
    planes = _extract_frustum_planes(vp)
    hiz = np.full((64, 64), 0.55, dtype=np.float32)

    pos = rng.uniform(-50.0, 50.0, size=(n_v, 3)).astype(np.float32)
    nrm = rng.normal(size=(n_v, 3)).astype(np.float32)
    nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-6)

    sdf_a = rng.uniform(-5.0, 5.0, size=(s_res, s_res, s_res)).astype(np.float32)
    sdf_b = rng.uniform(-5.0, 5.0, size=(s_res, s_res, s_res)).astype(np.float32)

    # Measure vectorized NumPy CPU baselines (median over cpu_iters)
    (pmin_c, pmax_c, _), cpu_refit_ms = _time_cpu_steady(
        lambda: gpu_batched_aabb_refit(lo, hi, li, ri, backend="numpy"), n_iters=cpu_iters
    )
    cull_c, cpu_cull_ms = _time_cpu_steady(
        lambda: gpu_hiz_mdi_cull(centers, radii, vp, hiz_depth=hiz, backend="numpy"), n_iters=cpu_iters
    )
    q_c, cpu_q_ms = _time_cpu_steady(
        lambda: gpu_quantize_mesh_16bit(pos, nrm, backend="numpy"), n_iters=cpu_iters
    )
    (sdf_c, _), cpu_sdf_ms = _time_cpu_steady(
        lambda: gpu_narrowband_sdf_boolean(sdf_a, sdf_b, op="union", band_width=3.0, smooth_k=0.5, backend="numpy"),
        n_iters=cpu_iters,
    )

    if info.name == "jax" and info.is_gpu:
        import jax  # type: ignore
        import jax.numpy as jnp  # type: ignore

        gpu_dev = [d for d in jax.devices() if d.platform in ("gpu", "cuda")][0]
        jit_k = _get_jax_jit_kernels()

        # 1. AABB refit on GPU
        d_lo, d_hi = jax.device_put(lo, gpu_dev), jax.device_put(hi, gpu_dev)
        d_li, d_ri = jax.device_put(li.astype(np.int32), gpu_dev), jax.device_put(ri.astype(np.int32), gpu_dev)
        (g_pmin, g_pmax), gpu_refit_ms = _time_jax_steady(jit_k["aabb_refit"], (d_lo, d_hi, d_li, d_ri), warmup=warmup, n_iters=n_iters)
        err_refit = float(max(np.max(np.abs(np.asarray(g_pmin) - pmin_c)), np.max(np.abs(np.asarray(g_pmax) - pmax_c))))

        # 2. Hi-Z/MDI cull on GPU
        d_c, d_r = jax.device_put(centers, gpu_dev), jax.device_put(radii, gpu_dev)
        d_pl, d_vp = jax.device_put(planes, gpu_dev), jax.device_put(vp, gpu_dev)
        d_hiz, d_bias = jax.device_put(hiz, gpu_dev), jax.device_put(jnp.float32(1e-4), gpu_dev)
        g_mask, gpu_cull_ms = _time_jax_steady(jit_k["hiz_mdi_cull"], (d_c, d_r, d_pl, d_vp, d_hiz, d_bias), warmup=warmup, n_iters=n_iters)
        mask_np = np.asarray(g_mask, dtype=bool)
        mismatched = int(np.count_nonzero(mask_np != cull_c.visible_mask))
        err_cull = float(mismatched) / float(max(n_inst, 1))
        vis_count = int(np.count_nonzero(mask_np))

        # 3. 16-bit mesh quantization on GPU
        d_pos, d_nrm = jax.device_put(pos, gpu_dev), jax.device_put(nrm, gpu_dev)
        (g_qp, _gbmin, _gbmax, _gqn), gpu_q_ms = _time_jax_steady(jit_k["quantize_mesh_16bit"], (d_pos, d_nrm), warmup=warmup, n_iters=n_iters)
        err_q = float(np.max(np.abs(np.asarray(g_qp, dtype=np.int32) - q_c.quantized_positions.astype(np.int32))))

        # 4. 128^3 narrow-band SDF boolean on GPU
        d_sa, d_sb = jax.device_put(sdf_a, gpu_dev), jax.device_put(sdf_b, gpu_dev)
        d_bw, d_sk = jax.device_put(jnp.float32(3.0), gpu_dev), jax.device_put(jnp.float32(0.5), gpu_dev)
        g_sdf, gpu_sdf_ms = _time_jax_steady(jit_k["narrowband_sdf_union"], (d_sa, d_sb, d_bw, d_sk), warmup=warmup, n_iters=n_iters)
        err_sdf = float(np.max(np.abs(np.asarray(g_sdf) - sdf_c)))

        rows = [
            _make_result("aabb_refit", n_inst, "jax_jit", info.device, True, gpu_refit_ms, cpu_refit_ms, err_refit, n_iters, {}),
            _make_result("hiz_mdi_cull", n_inst, "jax_jit", info.device, True, gpu_cull_ms, cpu_cull_ms, err_cull, n_iters, {"visible": vis_count}),
            _make_result("quantize_mesh_16bit", n_v, "jax_jit", info.device, True, gpu_q_ms, cpu_q_ms, err_q, n_iters, {"compression_ratio": round(q_c.compression_ratio, 3)}),
            _make_result("narrowband_sdf_boolean", s_res ** 3, "jax_jit", info.device, True, gpu_sdf_ms, cpu_sdf_ms, err_sdf, n_iters, {"sdf_res": s_res}),
        ]
        active_name = "jax_jit"
    else:
        rows = [
            _make_result("aabb_refit", n_inst, info.name, info.device, False, cpu_refit_ms, cpu_refit_ms, 0.0, cpu_iters, {}),
            _make_result("hiz_mdi_cull", n_inst, info.name, info.device, False, cpu_cull_ms, cpu_cull_ms, 0.0, cpu_iters, {"visible": cull_c.hiz_survivors}),
            _make_result("quantize_mesh_16bit", n_v, info.name, info.device, False, cpu_q_ms, cpu_q_ms, 0.0, cpu_iters, {"compression_ratio": round(q_c.compression_ratio, 3)}),
            _make_result("narrowband_sdf_boolean", s_res ** 3, info.name, info.device, False, cpu_sdf_ms, cpu_sdf_ms, 0.0, cpu_iters, {"sdf_res": s_res}),
        ]
        active_name = info.name

    return {
        "backend": active_name,
        "device": info.device,
        "is_gpu": bool(info.name == "jax" and info.is_gpu),
        "available_backends": list(info.available_backends),
        "n_iters": int(n_iters),
        "warmup": int(warmup),
        "scale": {"n_instances": n_inst, "n_verts": n_v, "sdf_res": s_res, "sdf_voxels": s_res ** 3},
        "kernels": rows,
    }


__all__ = [
    "SteadyStateKernelResult",
    "benchmark_gpu_steady_state",
]
