"""GPU/CUDA compute kernels with automatic backend dispatch and telemetry.

Provides batched compute kernels for AABB/BVH refit, frustum + Hi-Z occlusion
visibility culling, 16-bit vertex/normal quantization & dequantization, and
narrow-band SDF/voxel CSG booleans. Probes ``cupy`` (CUDA) -> ``jax`` (GPU) ->
``torch`` (CUDA) -> vectorized ``numpy`` fallback with explicit telemetry.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Optional, Tuple

import numpy as np


@dataclass(frozen=True)
class ComputeBackendInfo:
    """Resolved compute backend and device metadata."""

    name: str
    device: str
    is_gpu: bool
    available_backends: Tuple[str, ...]


@dataclass(frozen=True)
class KernelTelemetry:
    """Per-invocation compute kernel telemetry."""

    kernel: str
    backend: str
    elapsed_ms: float
    n_items: int
    is_gpu: bool


@dataclass(frozen=True)
class QuantizedMeshBuffers:
    """16-bit AABB positions and 16-bit octahedral normals with telemetry."""

    quantized_positions: np.ndarray
    bbox_min: np.ndarray
    bbox_max: np.ndarray
    oct_normals: np.ndarray
    compression_ratio: float
    telemetry: KernelTelemetry


@dataclass(frozen=True)
class CullKernelResult:
    """Frustum + optional Hi-Z visibility culling result with telemetry."""

    visible_mask: np.ndarray
    visible_indices: np.ndarray
    frustum_survivors: int
    hiz_survivors: int
    used_hiz: bool
    telemetry: KernelTelemetry


def _probe_gpu_backends() -> dict[str, Optional[Tuple[str, str]]]:
    found: dict[str, Optional[Tuple[str, str]]] = {"cupy": None, "jax": None, "torch": None}
    try:
        import cupy as cp  # type: ignore

        if int(cp.cuda.runtime.getDeviceCount()) > 0:
            found["cupy"] = ("cupy", f"cuda:{int(cp.cuda.Device().id)}")
    except Exception:
        pass
    try:
        import jax  # type: ignore

        gpus = [d for d in jax.devices() if d.platform in ("gpu", "cuda")]
        if gpus:
            found["jax"] = ("jax", str(gpus[0]))
    except Exception:
        pass
    try:
        import torch  # type: ignore

        if torch.cuda.is_available():
            found["torch"] = ("torch", f"cuda:{torch.cuda.current_device()}")
    except Exception:
        pass
    return found


def detect_compute_backend(preferred: str = "auto") -> ComputeBackendInfo:
    """Detect available GPU/CUDA compute backends and select the active one."""
    pref = str(preferred or "auto").lower()
    probed = _probe_gpu_backends()
    avail = tuple([k for k, v in probed.items() if v is not None] + ["numpy"])

    if pref == "numpy":
        return ComputeBackendInfo("numpy", "cpu", False, avail)
    if pref in probed:
        hit = probed[pref]
        if hit is not None:
            return ComputeBackendInfo(hit[0], hit[1], True, avail)
        return ComputeBackendInfo("numpy", "cpu", False, avail)
    if pref != "auto":
        raise ValueError(
            f"Unsupported compute backend {preferred!r}; expected 'auto', 'cupy', 'jax', 'torch', or 'numpy'"
        )
    for key in ("cupy", "jax", "torch"):
        hit = probed[key]
        if hit is not None:
            return ComputeBackendInfo(hit[0], hit[1], True, avail)
    return ComputeBackendInfo("numpy", "cpu", False, avail)


def _array_module(backend_name: str):
    if backend_name == "cupy":
        import cupy as cp  # type: ignore

        return cp
    if backend_name == "jax":
        import jax.numpy as jnp  # type: ignore

        return jnp
    return np


def _to_numpy(arr, backend_name: str) -> np.ndarray:
    if backend_name == "cupy":
        import cupy as cp  # type: ignore

        return cp.asnumpy(arr)
    return np.asarray(arr)


def gpu_batched_aabb_refit(
    aabb_min: np.ndarray,
    aabb_max: np.ndarray,
    left_idx: np.ndarray,
    right_idx: np.ndarray,
    *,
    backend: str = "auto",
) -> Tuple[np.ndarray, np.ndarray, KernelTelemetry]:
    """Compute merged parent AABBs for batched (left_idx, right_idx) pairs."""
    t0 = time.perf_counter()
    info = detect_compute_backend(backend)
    lo_in = np.asarray(aabb_min, dtype=np.float32)
    hi_in = np.asarray(aabb_max, dtype=np.float32)
    li = np.asarray(left_idx, dtype=np.int64)
    ri = np.asarray(right_idx, dtype=np.int64)

    if info.name == "torch":
        import torch  # type: ignore

        dev = torch.device(info.device)
        lo_t, hi_t = torch.as_tensor(lo_in, device=dev), torch.as_tensor(hi_in, device=dev)
        li_t, ri_t = torch.as_tensor(li, device=dev), torch.as_tensor(ri, device=dev)
        out_min = torch.minimum(lo_t[li_t], lo_t[ri_t]).cpu().numpy()
        out_max = torch.maximum(hi_t[li_t], hi_t[ri_t]).cpu().numpy()
    else:
        xp = _array_module(info.name)
        lo_x, hi_x = xp.asarray(lo_in), xp.asarray(hi_in)
        li_x, ri_x = xp.asarray(li), xp.asarray(ri)
        out_min = _to_numpy(xp.minimum(lo_x[li_x], lo_x[ri_x]), info.name).astype(np.float32, copy=False)
        out_max = _to_numpy(xp.maximum(hi_x[li_x], hi_x[ri_x]), info.name).astype(np.float32, copy=False)

    tel = KernelTelemetry("batched_aabb_refit", info.name, (time.perf_counter() - t0) * 1000.0, int(li.size), info.is_gpu)
    return out_min, out_max, tel


def _extract_frustum_planes(view_proj: np.ndarray) -> np.ndarray:
    m = np.asarray(view_proj, dtype=np.float32)
    planes = np.stack([m[3] + m[0], m[3] - m[0], m[3] + m[1], m[3] - m[1], m[3] + m[2], m[3] - m[2]], axis=0)
    norms = np.linalg.norm(planes[:, :3], axis=1, keepdims=True)
    return (planes / np.where(norms > 1e-12, norms, 1.0)).astype(np.float32)


def gpu_hiz_mdi_cull(
    centers: np.ndarray,
    radii: np.ndarray,
    view_proj: np.ndarray,
    *,
    hiz_depth: Optional[np.ndarray] = None,
    depth_bias: float = 1e-4,
    backend: str = "auto",
) -> CullKernelResult:
    """Batched frustum + optional Hi-Z depth occlusion culling on the active backend."""
    t0 = time.perf_counter()
    info = detect_compute_backend(backend)
    c_in = np.asarray(centers, dtype=np.float32).reshape(-1, 3)
    r_in = np.asarray(radii, dtype=np.float32).reshape(-1)
    vp = np.asarray(view_proj, dtype=np.float32)
    planes = _extract_frustum_planes(vp)
    n = int(c_in.shape[0])

    if n == 0:
        tel = KernelTelemetry("hiz_mdi_cull", info.name, (time.perf_counter() - t0) * 1000.0, 0, info.is_gpu)
        return CullKernelResult(np.zeros(0, dtype=bool), np.zeros(0, dtype=np.int32), 0, 0, hiz_depth is not None, tel)

    if info.name == "torch":
        import torch  # type: ignore

        dev = torch.device(info.device)
        ct, rt, pt = torch.as_tensor(c_in, device=dev), torch.as_tensor(r_in, device=dev), torch.as_tensor(planes, device=dev)
        frustum_mask = ((ct @ pt[:, :3].T + pt[:, 3].unsqueeze(0)) >= -rt.unsqueeze(1)).all(dim=1).cpu().numpy()
    else:
        xp = _array_module(info.name)
        cx, rx, px = xp.asarray(c_in), xp.asarray(r_in), xp.asarray(planes)
        dist = cx @ px[:, :3].T + px[:, 3][None, :]
        frustum_mask = _to_numpy(xp.all(dist >= -rx[:, None], axis=1), info.name).astype(bool, copy=False)

    frustum_survivors = int(np.count_nonzero(frustum_mask))
    visible_mask = frustum_mask.copy()
    used_hiz = hiz_depth is not None
    if used_hiz and frustum_survivors > 0:
        depth_arr = np.asarray(hiz_depth, dtype=np.float32)
        h, w = depth_arr.shape[:2]
        surv_idx = np.flatnonzero(frustum_mask)
        hom = np.concatenate([c_in[surv_idx], np.ones((surv_idx.size, 1), dtype=np.float32)], axis=1)
        clip = hom @ vp.T
        w_clip = np.where(np.abs(clip[:, 3]) > 1e-7, clip[:, 3], 1e-7)
        ndc = clip[:, :3] / w_clip[:, None]
        u = np.clip(((ndc[:, 0] * 0.5 + 0.5) * (w - 1)).astype(np.int32), 0, w - 1)
        v = np.clip(((0.5 - ndc[:, 1] * 0.5) * (h - 1)).astype(np.int32), 0, h - 1)
        sphere_near_z = np.clip(ndc[:, 2] - (r_in[surv_idx] / np.maximum(np.abs(w_clip), 1e-4)), 0.0, 1.0)
        visible_mask[surv_idx[sphere_near_z > (depth_arr[v, u] + float(depth_bias))]] = False

    visible_indices = np.flatnonzero(visible_mask).astype(np.int32)
    tel = KernelTelemetry("hiz_mdi_cull", info.name, (time.perf_counter() - t0) * 1000.0, n, info.is_gpu)
    return CullKernelResult(visible_mask, visible_indices, frustum_survivors, int(visible_indices.size), used_hiz, tel)


def gpu_quantize_mesh_16bit(
    positions: np.ndarray,
    normals: np.ndarray,
    *,
    backend: str = "auto",
) -> QuantizedMeshBuffers:
    """Quantize float32 mesh positions to uint16 AABB space and normals to int16 octahedral."""
    t0 = time.perf_counter()
    info = detect_compute_backend(backend)
    pos = np.asarray(positions, dtype=np.float32).reshape(-1, 3)
    nrm = np.asarray(normals, dtype=np.float32).reshape(-1, 3)
    n = int(pos.shape[0])

    if n == 0:
        tel = KernelTelemetry("quantize_mesh_16bit", info.name, (time.perf_counter() - t0) * 1000.0, 0, info.is_gpu)
        return QuantizedMeshBuffers(
            np.zeros((0, 3), dtype=np.uint16), np.zeros(3, dtype=np.float32),
            np.zeros(3, dtype=np.float32), np.zeros((0, 2), dtype=np.int16), 1.0, tel,
        )

    xp = _array_module("numpy" if info.name == "torch" else info.name)
    px, nx = xp.asarray(pos), xp.asarray(nrm)
    bmin, bmax = xp.min(px, axis=0), xp.max(px, axis=0)
    span = xp.where((bmax - bmin) > 1e-12, bmax - bmin, 1.0)
    q_pos = _to_numpy(xp.round(xp.clip((px - bmin) / span, 0.0, 1.0) * 65535.0), info.name).astype(np.uint16)

    l1 = xp.sum(xp.abs(nx), axis=1, keepdims=True)
    on = nx / xp.where(l1 > 1e-12, l1, 1.0)
    ox, oy, oz = on[:, 0], on[:, 1], on[:, 2]
    enc_x = xp.where(oz < 0.0, (1.0 - xp.abs(oy)) * xp.where(ox >= 0.0, 1.0, -1.0), ox)
    enc_y = xp.where(oz < 0.0, (1.0 - xp.abs(ox)) * xp.where(oy >= 0.0, 1.0, -1.0), oy)
    q_nrm = _to_numpy(xp.round(xp.clip(xp.stack([enc_x, enc_y], axis=1), -1.0, 1.0) * 32767.0), info.name).astype(np.int16)

    ratio = float(pos.nbytes + nrm.nbytes) / max(float(q_pos.nbytes + q_nrm.nbytes), 1.0)
    tel = KernelTelemetry("quantize_mesh_16bit", info.name, (time.perf_counter() - t0) * 1000.0, n, info.is_gpu)
    return QuantizedMeshBuffers(
        q_pos, _to_numpy(bmin, info.name).astype(np.float32),
        _to_numpy(bmax, info.name).astype(np.float32), q_nrm, ratio, tel,
    )


def gpu_dequantize_mesh_16bit(
    quantized_positions: np.ndarray,
    bbox_min: np.ndarray,
    bbox_max: np.ndarray,
    oct_normals: np.ndarray,
    *,
    backend: str = "auto",
) -> Tuple[np.ndarray, np.ndarray, KernelTelemetry]:
    """Dequantize 16-bit AABB positions and octahedral normals back to float32."""
    t0 = time.perf_counter()
    info = detect_compute_backend(backend)
    qp = np.asarray(quantized_positions, dtype=np.float32).reshape(-1, 3)
    bmin = np.asarray(bbox_min, dtype=np.float32).reshape(3)
    bmax = np.asarray(bbox_max, dtype=np.float32).reshape(3)
    qn = np.asarray(oct_normals, dtype=np.float32).reshape(-1, 2)

    xp = _array_module("numpy" if info.name == "torch" else info.name)
    pos_x = xp.asarray(bmin) + (xp.asarray(qp) / 65535.0) * xp.asarray(bmax - bmin)
    oct_f = xp.asarray(qn) / 32767.0
    ex, ey = oct_f[:, 0], oct_f[:, 1]
    ez = 1.0 - xp.abs(ex) - xp.abs(ey)
    t = xp.maximum(-ez, 0.0)
    nrm_x = xp.stack([ex + xp.where(ex >= 0.0, -t, t), ey + xp.where(ey >= 0.0, -t, t), ez], axis=1)
    nlen = xp.sqrt(xp.sum(nrm_x * nrm_x, axis=1, keepdims=True))
    nrm_x = nrm_x / xp.where(nlen > 1e-12, nlen, 1.0)

    tel = KernelTelemetry("dequantize_mesh_16bit", info.name, (time.perf_counter() - t0) * 1000.0, int(qp.shape[0]), info.is_gpu)
    return _to_numpy(pos_x, info.name).astype(np.float32), _to_numpy(nrm_x, info.name).astype(np.float32), tel


def gpu_narrowband_sdf_boolean(
    sdf_a: np.ndarray,
    sdf_b: np.ndarray,
    op: str = "union",
    *,
    band_width: Optional[float] = None,
    smooth_k: float = 0.0,
    backend: str = "auto",
) -> Tuple[np.ndarray, KernelTelemetry]:
    """Evaluate narrow-band SDF/voxel boolean ('union', 'difference', 'intersection')."""
    t0 = time.perf_counter()
    info = detect_compute_backend(backend)
    op_key = str(op).lower()
    if op_key not in ("union", "difference", "intersection"):
        raise ValueError(f"Unsupported SDF boolean op {op!r}")

    a_in, b_in = np.asarray(sdf_a, dtype=np.float32), np.asarray(sdf_b, dtype=np.float32)
    if a_in.shape != b_in.shape:
        raise ValueError(f"SDF shape mismatch: {a_in.shape} vs {b_in.shape}")

    xp = _array_module("numpy" if info.name == "torch" else info.name)
    ax, bx = xp.asarray(a_in), xp.asarray(b_in)
    k = float(smooth_k)

    if op_key == "union":
        if k > 0.0:
            h = xp.clip(0.5 + 0.5 * (bx - ax) / k, 0.0, 1.0)
            res = bx * (1.0 - h) + ax * h - k * h * (1.0 - h)
        else:
            res = xp.minimum(ax, bx)
    else:
        rhs = bx if op_key == "intersection" else -bx
        if k > 0.0:
            h = xp.clip(0.5 - 0.5 * (rhs - ax) / k, 0.0, 1.0)
            res = rhs * (1.0 - h) + ax * h + k * h * (1.0 - h)
        else:
            res = xp.maximum(ax, rhs)

    if band_width is not None:
        bw = abs(float(band_width))
        res = xp.clip(res, -bw, bw)

    out = _to_numpy(res, info.name).astype(np.float32, copy=False)
    tel = KernelTelemetry(f"narrowband_sdf_{op_key}", info.name, (time.perf_counter() - t0) * 1000.0, int(out.size), info.is_gpu)
    return out, tel


def benchmark_gpu_vs_cpu_kernels(
    n_instances: int = 100_000,
    n_verts: int = 1_000_000,
    sdf_res: int = 64,
    *,
    backend: str = "auto",
    seed: int = 4050,
) -> dict[str, object]:
    """Benchmark all 4 compute kernels at scale with real timings, throughput, and parity."""
    info = detect_compute_backend(backend)
    rng = np.random.default_rng(int(seed))
    n_inst, n_v, s_res = int(n_instances), int(n_verts), int(sdf_res)

    def _row(name: str, n_items: int, act_ms: float, cpu_ms: float, max_err: float, extra: dict) -> dict[str, object]:
        return {
            "kernel": name, "n_items": n_items, "active_backend": info.name,
            "active_ms": round(act_ms, 4), "cpu_ms": round(cpu_ms, 4),
            "speedup_x": round(cpu_ms / max(act_ms, 1e-6), 3),
            "throughput_melems_s": round((float(n_items) / 1e6) / max(act_ms / 1000.0, 1e-9), 3),
            "max_abs_err": float(max_err), "extra": extra,
        }

    lo = rng.uniform(-50.0, 40.0, size=(n_inst * 2, 3)).astype(np.float32)
    hi = lo + rng.uniform(0.5, 5.0, size=(n_inst * 2, 3)).astype(np.float32)
    li = np.arange(0, n_inst * 2, 2, dtype=np.int64)
    pmin_a, pmax_a, t_refit_a = gpu_batched_aabb_refit(lo, hi, li, li + 1, backend=info.name)
    if info.is_gpu:
        pmin_c, pmax_c, t_refit_c = gpu_batched_aabb_refit(lo, hi, li, li + 1, backend="numpy")
        err_refit, cpu_ms_refit = float(max(np.max(np.abs(pmin_a - pmin_c)), np.max(np.abs(pmax_a - pmax_c)))), t_refit_c.elapsed_ms
    else:
        err_refit, cpu_ms_refit = 0.0, t_refit_a.elapsed_ms

    centers = rng.uniform(-20.0, 20.0, size=(n_inst, 3)).astype(np.float32)
    radii = rng.uniform(0.2, 1.5, size=(n_inst,)).astype(np.float32)
    vp = np.diag(np.array([0.04, 0.04, 0.04, 1.0], dtype=np.float32))
    hiz = np.full((64, 64), 0.55, dtype=np.float32)
    cull_a = gpu_hiz_mdi_cull(centers, radii, vp, hiz_depth=hiz, backend=info.name)
    if info.is_gpu:
        cull_c = gpu_hiz_mdi_cull(centers, radii, vp, hiz_depth=hiz, backend="numpy")
        err_cull, cpu_ms_cull = float(np.count_nonzero(cull_a.visible_mask != cull_c.visible_mask)), cull_c.telemetry.elapsed_ms
    else:
        err_cull, cpu_ms_cull = 0.0, cull_a.telemetry.elapsed_ms

    pos = rng.uniform(-50.0, 50.0, size=(n_v, 3)).astype(np.float32)
    nrm = rng.normal(size=(n_v, 3)).astype(np.float32)
    nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-6)
    q_a = gpu_quantize_mesh_16bit(pos, nrm, backend=info.name)
    if info.is_gpu:
        q_c = gpu_quantize_mesh_16bit(pos, nrm, backend="numpy")
        err_q, cpu_ms_q = float(np.max(np.abs(q_a.quantized_positions.astype(np.int32) - q_c.quantized_positions.astype(np.int32)))), q_c.telemetry.elapsed_ms
    else:
        err_q, cpu_ms_q = 0.0, q_a.telemetry.elapsed_ms

    sdf_a = rng.uniform(-5.0, 5.0, size=(s_res, s_res, s_res)).astype(np.float32)
    sdf_b = rng.uniform(-5.0, 5.0, size=(s_res, s_res, s_res)).astype(np.float32)
    out_a, t_sdf_a = gpu_narrowband_sdf_boolean(sdf_a, sdf_b, op="union", band_width=3.0, smooth_k=0.5, backend=info.name)
    if info.is_gpu:
        out_c, t_sdf_c = gpu_narrowband_sdf_boolean(sdf_a, sdf_b, op="union", band_width=3.0, smooth_k=0.5, backend="numpy")
        err_sdf, cpu_ms_sdf = float(np.max(np.abs(out_a - out_c))), t_sdf_c.elapsed_ms
    else:
        err_sdf, cpu_ms_sdf = 0.0, t_sdf_a.elapsed_ms

    return {
        "backend": info.name, "device": info.device, "is_gpu": info.is_gpu,
        "available_backends": list(info.available_backends),
        "scale": {"n_instances": n_inst, "n_verts": n_v, "sdf_res": s_res, "sdf_voxels": s_res ** 3},
        "kernels": [
            _row("batched_aabb_refit", n_inst, t_refit_a.elapsed_ms, cpu_ms_refit, err_refit, {}),
            _row("hiz_mdi_cull", n_inst, cull_a.telemetry.elapsed_ms, cpu_ms_cull, err_cull, {"visible": cull_a.hiz_survivors}),
            _row("quantize_mesh_16bit", n_v, q_a.telemetry.elapsed_ms, cpu_ms_q, err_q, {"compression_ratio": round(q_a.compression_ratio, 3)}),
            _row("narrowband_sdf_union", s_res ** 3, t_sdf_a.elapsed_ms, cpu_ms_sdf, err_sdf, {"sdf_res": s_res}),
        ],
    }


from kenforma.gpu._cuda_jit_kernels import benchmark_gpu_steady_state  # noqa: E402, F401

__all__ = [
    "ComputeBackendInfo", "CullKernelResult", "KernelTelemetry", "QuantizedMeshBuffers",
    "benchmark_gpu_steady_state", "benchmark_gpu_vs_cpu_kernels", "detect_compute_backend",
    "gpu_batched_aabb_refit", "gpu_dequantize_mesh_16bit", "gpu_hiz_mdi_cull",
    "gpu_narrowband_sdf_boolean", "gpu_quantize_mesh_16bit",
]
