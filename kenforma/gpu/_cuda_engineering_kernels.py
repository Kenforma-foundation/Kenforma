"""Phase 2 GPU-native CUDA engineering kernels with automatic NumPy CPU fallback.

Device-resident ``@jax.jit`` CUDA kernels for:
  1. ``gpu_pcg_solve`` — Jacobi-preconditioned Conjugate Gradient sparse solver
     for SPD FEM stiffness systems ``K u = f``.
  2. ``gpu_batch_clearance_aabb`` — vectorized pairwise/batched AABB + sphere
     minimum clearance matrix for large assemblies (``N >= 1,000`` bodies).
  3. ``gpu_sdf_isosurface_extract`` — vectorized 3D SDF active-cell surface
     point + unit gradient normal extraction (e.g. ``128^3`` grid).

Zero OCC, PyQt6, OpenGL, or eager JAX imports at module load.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple

import numpy as np

_ENG_JIT_CACHE: Dict[str, Any] = {}


@dataclass(frozen=True)
class GpuPcgResult:
    """Result of Jacobi-preconditioned Conjugate Gradient solve ``K u = f``."""

    solution: np.ndarray
    residual_norm: float
    relative_residual: float
    iterations: int
    converged: bool
    backend: str
    device: str


@dataclass(frozen=True)
class GpuClearanceResult:
    """Result of batched pairwise AABB (+ optional sphere) clearance evaluation."""

    clearance_matrix: np.ndarray
    min_clearance_per_body: np.ndarray
    nearest_partner: np.ndarray
    global_min_clearance: float
    backend: str
    device: str


@dataclass(frozen=True)
class GpuIsosurfaceResult:
    """Extracted active-cell surface points and unit normals from a 3D SDF grid."""

    points: np.ndarray
    normals: np.ndarray
    active_cell_count: int
    grid_shape: Tuple[int, int, int]
    backend: str
    device: str


def detect_jax_cuda() -> Tuple[bool, str]:
    """Return ``(has_cuda_gpu, device_label)`` without raising if JAX is absent."""
    try:
        import jax  # type: ignore

        gpus = [d for d in jax.devices() if getattr(d, "platform", "") == "gpu"]
        if gpus:
            return True, str(gpus[0])
        devs = jax.devices()
        return False, str(devs[0]) if devs else "cpu"
    except Exception:
        return False, "numpy-cpu"


def _get_jit_engineering_kernels() -> Dict[str, Any]:
    """Lazily compile and cache Phase 2 ``@jax.jit`` engineering kernels."""
    if _ENG_JIT_CACHE:
        return _ENG_JIT_CACHE

    import jax  # type: ignore
    import jax.numpy as jnp  # type: ignore

    @jax.jit(static_argnames=("max_iter",))
    def jit_pcg_coo(rows, cols, vals, inv_diag, rhs, max_iter: int = 200):
        n = rhs.shape[0]
        x0 = jnp.zeros((n,), dtype=rhs.dtype)
        z0 = inv_diag * rhs
        rz0 = jnp.dot(rhs, z0)

        def body(_, state):
            x, r, p, rz = state
            ap = jnp.zeros((n,), dtype=rhs.dtype).at[rows].add(vals * p[cols])
            alpha = jnp.where(rz > 1e-24, rz / jnp.maximum(jnp.dot(p, ap), 1e-30), 0.0)
            x_new = x + alpha * p
            r_new = r - alpha * ap
            z_new = inv_diag * r_new
            rz_new = jnp.dot(r_new, z_new)
            beta = jnp.where(rz > 1e-24, rz_new / jnp.maximum(rz, 1e-30), 0.0)
            return (x_new, r_new, z_new + beta * p, rz_new)

        x_f, r_f, _, _ = jax.lax.fori_loop(0, max_iter, body, (x0, rhs, z0, rz0))
        return x_f, r_f

    @jax.jit
    def jit_aabb_clearance_matrix(mins_a, maxs_a, mins_b, maxs_b):
        axis_gap = jnp.maximum(mins_a[:, None, :] - maxs_b[None, :, :], mins_b[None, :, :] - maxs_a[:, None, :])
        pos_gap = jnp.maximum(axis_gap, 0.0)
        euclid_sep = jnp.sqrt(jnp.sum(pos_gap * pos_gap, axis=-1))
        return jnp.where(jnp.any(axis_gap > 0.0, axis=-1), euclid_sep, jnp.max(axis_gap, axis=-1))

    @jax.jit
    def jit_sphere_clearance_matrix(centers_a, radii_a, centers_b, radii_b):
        diff = centers_a[:, None, :] - centers_b[None, :, :]
        return jnp.sqrt(jnp.maximum(jnp.sum(diff * diff, axis=-1), 0.0)) - (radii_a[:, None] + radii_b[None, :])

    @jax.jit
    def jit_sdf_active_cells_and_normals(sdf_grid, iso_level, voxel_size):
        c000, c001 = sdf_grid[:-1, :-1, :-1], sdf_grid[:-1, :-1, 1:]
        c010, c011 = sdf_grid[:-1, 1:, :-1], sdf_grid[:-1, 1:, 1:]
        c100, c101 = sdf_grid[1:, :-1, :-1], sdf_grid[1:, :-1, 1:]
        c110, c111 = sdf_grid[1:, 1:, :-1], sdf_grid[1:, 1:, 1:]
        cmin = jnp.minimum(
            jnp.minimum(jnp.minimum(c000, c001), jnp.minimum(c010, c011)),
            jnp.minimum(jnp.minimum(c100, c101), jnp.minimum(c110, c111)),
        )
        cmax = jnp.maximum(
            jnp.maximum(jnp.maximum(c000, c001), jnp.maximum(c010, c011)),
            jnp.maximum(jnp.maximum(c100, c101), jnp.maximum(c110, c111)),
        )
        active = (cmin <= iso_level) & (cmax >= iso_level) & (cmax > cmin)
        center_val = 0.125 * (c000 + c001 + c010 + c011 + c100 + c101 + c110 + c111) - iso_level
        gx = 0.25 * ((c100 + c101 + c110 + c111) - (c000 + c001 + c010 + c011)) / voxel_size
        gy = 0.25 * ((c010 + c011 + c110 + c111) - (c000 + c001 + c100 + c101)) / voxel_size
        gz = 0.25 * ((c001 + c011 + c101 + c111) - (c000 + c010 + c100 + c110)) / voxel_size
        gnorm = jnp.sqrt(gx * gx + gy * gy + gz * gz)
        safe_g = jnp.where(gnorm > 1e-12, gnorm, 1.0)
        inv_g = jnp.where(gnorm > 1e-12, 1.0 / safe_g, 0.0)
        return active, center_val, gx * inv_g, gy * inv_g, gz * inv_g

    _ENG_JIT_CACHE.update(
        {
            "pcg_coo": jit_pcg_coo,
            "aabb_clearance": jit_aabb_clearance_matrix,
            "sphere_clearance": jit_sphere_clearance_matrix,
            "sdf_iso": jit_sdf_active_cells_and_normals,
        }
    )
    return _ENG_JIT_CACHE


def _cpu_pcg_coo(
    rows: np.ndarray, cols: np.ndarray, vals: np.ndarray, inv_diag: np.ndarray, rhs: np.ndarray,
    *, max_iter: int, tol: float,
) -> Tuple[np.ndarray, float, int]:
    n = rhs.shape[0]
    x = np.zeros((n,), dtype=np.float64)
    r = rhs.astype(np.float64, copy=True)
    rhs_norm = max(float(np.linalg.norm(r)), 1e-12)
    z = inv_diag * r
    p = z.copy()
    rz = float(np.dot(r, z))
    iters = 0
    for it in range(1, max_iter + 1):
        iters = it
        if float(np.linalg.norm(r)) <= tol * rhs_norm:
            break
        ap = np.zeros((n,), dtype=np.float64)
        np.add.at(ap, rows, vals * p[cols])
        denom = float(np.dot(p, ap))
        if denom <= 1e-30:
            break
        alpha = rz / denom
        x += alpha * p
        r -= alpha * ap
        z = inv_diag * r
        rz_new = float(np.dot(r, z))
        p = z + (rz_new / max(rz, 1e-30)) * p
        rz = rz_new
    return x, float(np.linalg.norm(r)), iters


def gpu_pcg_solve(
    rows: np.ndarray, cols: np.ndarray, vals: np.ndarray, diag: np.ndarray, rhs: np.ndarray,
    *, max_iter: int = 200, tol: float = 1e-6, use_gpu: bool = True,
) -> GpuPcgResult:
    """Solve SPD sparse system ``K u = f`` via Jacobi-PCG on CUDA GPU or NumPy CPU."""
    r_arr = np.asarray(rows, dtype=np.int32)
    c_arr = np.asarray(cols, dtype=np.int32)
    v_arr = np.asarray(vals, dtype=np.float64)
    d_arr = np.asarray(diag, dtype=np.float64)
    b_arr = np.asarray(rhs, dtype=np.float64)
    inv_diag = 1.0 / np.where(np.abs(d_arr) > 1e-12, d_arr, 1.0)
    rhs_norm = max(float(np.linalg.norm(b_arr)), 1e-12)

    has_gpu, dev = detect_jax_cuda() if use_gpu else (False, "numpy-cpu")
    if use_gpu and has_gpu:
        import jax  # type: ignore

        kernels = _get_jit_engineering_kernels()
        x_dev, res_dev = kernels["pcg_coo"](
            jax.device_put(r_arr),
            jax.device_put(c_arr),
            jax.device_put(v_arr.astype(np.float32)),
            jax.device_put(inv_diag.astype(np.float32)),
            jax.device_put(b_arr.astype(np.float32)),
            max_iter=int(max_iter),
        )
        jax.block_until_ready(x_dev)
        sol = np.asarray(x_dev, dtype=np.float64)
        res_norm = float(np.linalg.norm(np.asarray(res_dev, dtype=np.float64)))
        rel = res_norm / rhs_norm
        return GpuPcgResult(sol, res_norm, rel, int(max_iter), rel <= max(tol, 1e-4), "jax-cuda", dev)

    sol, res_norm, iters = _cpu_pcg_coo(r_arr, c_arr, v_arr, inv_diag, b_arr, max_iter=int(max_iter), tol=float(tol))
    rel = res_norm / rhs_norm
    return GpuPcgResult(sol, res_norm, rel, iters, rel <= tol, "numpy-cpu", "cpu")


def _cpu_aabb_clearance(
    mins_a: np.ndarray, maxs_a: np.ndarray, mins_b: np.ndarray, maxs_b: np.ndarray,
    centers_a: Optional[np.ndarray] = None, radii_a: Optional[np.ndarray] = None,
    centers_b: Optional[np.ndarray] = None, radii_b: Optional[np.ndarray] = None,
) -> np.ndarray:
    axis_gap = np.maximum(mins_a[:, None, :] - maxs_b[None, :, :], mins_b[None, :, :] - maxs_a[:, None, :])
    pos_gap = np.maximum(axis_gap, 0.0)
    euclid_sep = np.sqrt(np.sum(pos_gap * pos_gap, axis=-1))
    mat = np.where(np.any(axis_gap > 0.0, axis=-1), euclid_sep, np.max(axis_gap, axis=-1))
    if centers_a is not None and radii_a is not None and centers_b is not None and radii_b is not None:
        diff = centers_a[:, None, :] - centers_b[None, :, :]
        s_gap = np.sqrt(np.maximum(np.sum(diff * diff, axis=-1), 0.0)) - (radii_a[:, None] + radii_b[None, :])
        mat = np.maximum(mat, s_gap)
    return mat


def gpu_batch_clearance_aabb(
    mins_a: np.ndarray, maxs_a: np.ndarray,
    mins_b: Optional[np.ndarray] = None, maxs_b: Optional[np.ndarray] = None,
    *, centers_a: Optional[np.ndarray] = None, radii_a: Optional[np.ndarray] = None,
    centers_b: Optional[np.ndarray] = None, radii_b: Optional[np.ndarray] = None,
    use_gpu: bool = True,
) -> GpuClearanceResult:
    """Compute pairwise AABB (+ optional sphere) clearance matrix on CUDA GPU or NumPy CPU."""
    ma = np.asarray(mins_a, dtype=np.float32)
    xa = np.asarray(maxs_a, dtype=np.float32)
    self_mode = mins_b is None or maxs_b is None
    mb = ma if self_mode else np.asarray(mins_b, dtype=np.float32)
    xb = xa if self_mode else np.asarray(maxs_b, dtype=np.float32)
    ca = None if centers_a is None else np.asarray(centers_a, dtype=np.float32)
    ra = None if radii_a is None else np.asarray(radii_a, dtype=np.float32)
    cb = ca if (self_mode and ca is not None) else (None if centers_b is None else np.asarray(centers_b, dtype=np.float32))
    rb = ra if (self_mode and ra is not None) else (None if radii_b is None else np.asarray(radii_b, dtype=np.float32))

    has_gpu, dev = detect_jax_cuda() if use_gpu else (False, "numpy-cpu")
    if use_gpu and has_gpu:
        import jax  # type: ignore
        import jax.numpy as jnp  # type: ignore

        kernels = _get_jit_engineering_kernels()
        mat_dev = kernels["aabb_clearance"](jax.device_put(ma), jax.device_put(xa), jax.device_put(mb), jax.device_put(xb))
        if ca is not None and ra is not None and cb is not None and rb is not None:
            s_dev = kernels["sphere_clearance"](jax.device_put(ca), jax.device_put(ra), jax.device_put(cb), jax.device_put(rb))
            mat_dev = jnp.maximum(mat_dev, s_dev)
        jax.block_until_ready(mat_dev)
        mat = np.asarray(mat_dev, dtype=np.float64)
        backend = "jax-cuda"
    else:
        mat = _cpu_aabb_clearance(ma, xa, mb, xb, ca, ra, cb, rb).astype(np.float64)
        backend, dev = "numpy-cpu", "cpu"

    if self_mode and mat.shape[0] == mat.shape[1]:
        np.fill_diagonal(mat, np.inf)
    nearest = np.argmin(mat, axis=1).astype(np.int32)
    min_per = mat[np.arange(mat.shape[0]), nearest]
    global_min = float(np.min(min_per)) if min_per.size else float("inf")
    return GpuClearanceResult(mat, min_per, nearest, global_min, backend, dev)


def _cpu_sdf_iso(
    sdf_grid: np.ndarray, iso_level: float, voxel_size: float
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    c000, c001 = sdf_grid[:-1, :-1, :-1], sdf_grid[:-1, :-1, 1:]
    c010, c011 = sdf_grid[:-1, 1:, :-1], sdf_grid[:-1, 1:, 1:]
    c100, c101 = sdf_grid[1:, :-1, :-1], sdf_grid[1:, :-1, 1:]
    c110, c111 = sdf_grid[1:, 1:, :-1], sdf_grid[1:, 1:, 1:]
    cmin = np.minimum(
        np.minimum(np.minimum(c000, c001), np.minimum(c010, c011)),
        np.minimum(np.minimum(c100, c101), np.minimum(c110, c111)),
    )
    cmax = np.maximum(
        np.maximum(np.maximum(c000, c001), np.maximum(c010, c011)),
        np.maximum(np.maximum(c100, c101), np.maximum(c110, c111)),
    )
    active = (cmin <= iso_level) & (cmax >= iso_level) & (cmax > cmin)
    center_val = 0.125 * (c000 + c001 + c010 + c011 + c100 + c101 + c110 + c111) - iso_level
    gx = 0.25 * ((c100 + c101 + c110 + c111) - (c000 + c001 + c010 + c011)) / voxel_size
    gy = 0.25 * ((c010 + c011 + c110 + c111) - (c000 + c001 + c100 + c101)) / voxel_size
    gz = 0.25 * ((c001 + c011 + c101 + c111) - (c000 + c010 + c100 + c110)) / voxel_size
    gnorm = np.sqrt(gx * gx + gy * gy + gz * gz)
    safe_g = np.where(gnorm > 1e-12, gnorm, 1.0)
    inv_g = np.where(gnorm > 1e-12, 1.0 / safe_g, 0.0)
    return active, center_val, gx * inv_g, gy * inv_g, gz * inv_g


def gpu_sdf_isosurface_extract(
    sdf_grid: np.ndarray, *, origin: Tuple[float, float, float] = (0.0, 0.0, 0.0),
    voxel_size: float = 1.0, iso_level: float = 0.0, use_gpu: bool = True,
) -> GpuIsosurfaceResult:
    """Extract active-cell surface points and unit normals from a 3D SDF grid."""
    grid = np.asarray(sdf_grid, dtype=np.float32)
    if grid.ndim != 3 or min(grid.shape) < 2:
        raise ValueError(f"sdf_grid must be 3D with each dim >= 2, got {grid.shape!r}")
    vs, iso = float(voxel_size), float(iso_level)

    has_gpu, dev = detect_jax_cuda() if use_gpu else (False, "numpy-cpu")
    if use_gpu and has_gpu:
        import jax  # type: ignore

        out = _get_jit_engineering_kernels()["sdf_iso"](jax.device_put(grid), np.float32(iso), np.float32(vs))
        jax.block_until_ready(out)
        active, cval, nx, ny, nz = (np.asarray(t) for t in out)
        backend = "jax-cuda"
    else:
        active, cval, nx, ny, nz = _cpu_sdf_iso(grid, iso, vs)
        backend, dev = "numpy-cpu", "cpu"

    ix, iy, iz = np.nonzero(active)
    if ix.size == 0:
        empty = np.zeros((0, 3), dtype=np.float64)
        return GpuIsosurfaceResult(empty, empty, 0, tuple(int(s) for s in grid.shape), backend, dev)

    normals = np.stack([nx[ix, iy, iz], ny[ix, iy, iz], nz[ix, iy, iz]], axis=1).astype(np.float64)
    centers = np.stack(
        [
            origin[0] + (ix.astype(np.float64) + 0.5) * vs,
            origin[1] + (iy.astype(np.float64) + 0.5) * vs,
            origin[2] + (iz.astype(np.float64) + 0.5) * vs,
        ],
        axis=1,
    )
    pts = centers - cval[ix, iy, iz, None].astype(np.float64) * normals
    return GpuIsosurfaceResult(pts, normals, int(ix.size), tuple(int(s) for s in grid.shape), backend, dev)


def benchmark_gpu_engineering_kernels(
    n_dof: int = 2048, n_bodies: int = 1024, sdf_res: int = 128, *, n_iters: int = 5, warmup: int = 1
) -> Dict[str, Any]:
    """Benchmark steady-state ``@jax.jit`` CUDA vs NumPy CPU on all 3 engineering kernels."""
    has_gpu, dev = detect_jax_cuda()
    rng = np.random.default_rng(42)
    idx, off = np.arange(n_dof, dtype=np.int32), np.arange(n_dof - 1, dtype=np.int32)
    rows = np.concatenate([idx, off, off + 1])
    cols = np.concatenate([idx, off + 1, off])
    vals = np.concatenate([np.full(n_dof, 4.0), np.full(n_dof - 1, -1.0), np.full(n_dof - 1, -1.0)])
    inv_d = np.full(n_dof, 0.25)
    rhs = rng.standard_normal(n_dof).astype(np.float64)
    mins = rng.uniform(0.0, 500.0, size=(n_bodies, 3)).astype(np.float32)
    maxs = mins + rng.uniform(5.0, 25.0, size=(n_bodies, 3)).astype(np.float32)
    lin = np.linspace(-1.0, 1.0, sdf_res, dtype=np.float32)
    gx, gy, gz = np.meshgrid(lin, lin, lin, indexing="ij")
    sdf_grid = (np.sqrt(gx * gx + gy * gy + gz * gz) - np.float32(0.65)).astype(np.float32)

    def _med_ms(fn, reps: int) -> Tuple[Any, float]:
        out = fn()
        ts = []
        for _ in range(max(1, reps)):
            t0 = time.perf_counter()
            out = fn()
            ts.append((time.perf_counter() - t0) * 1000.0)
        return out, float(np.median(ts))

    cpu_pcg, cpu_pcg_ms = _med_ms(lambda: _cpu_pcg_coo(rows, cols, vals, inv_d, rhs, max_iter=60, tol=1e-12), n_iters)
    cpu_clr, cpu_clr_ms = _med_ms(lambda: _cpu_aabb_clearance(mins, maxs, mins, maxs), n_iters)
    cpu_iso, cpu_iso_ms = _med_ms(lambda: _cpu_sdf_iso(sdf_grid, 0.0, 2.0 / (sdf_res - 1)), n_iters)

    if has_gpu:
        import jax  # type: ignore

        kernels = _get_jit_engineering_kernels()

        def _time_dev(fn, args):
            out = None
            for _ in range(max(1, warmup)):
                out = fn(*args)
                jax.block_until_ready(out)
            ts = []
            for _ in range(max(1, n_iters)):
                t0 = time.perf_counter()
                out = fn(*args)
                jax.block_until_ready(out)
                ts.append((time.perf_counter() - t0) * 1000.0)
            return out, float(np.median(ts))

        pcg_args = (
            jax.device_put(rows), jax.device_put(cols),
            jax.device_put(vals.astype(np.float32)), jax.device_put(inv_d.astype(np.float32)),
            jax.device_put(rhs.astype(np.float32)),
        )
        (g_x, _), g_pcg_ms = _time_dev(lambda r, c, v, idg, b: kernels["pcg_coo"](r, c, v, idg, b, max_iter=60), pcg_args)
        pcg_err = float(np.max(np.abs(np.asarray(g_x, dtype=np.float64) - cpu_pcg[0])))
        g_clr, g_clr_ms = _time_dev(kernels["aabb_clearance"], (jax.device_put(mins), jax.device_put(maxs), jax.device_put(mins), jax.device_put(maxs)))
        clr_err = float(np.max(np.abs(np.asarray(g_clr, dtype=np.float64) - cpu_clr)))
        g_iso, g_iso_ms = _time_dev(kernels["sdf_iso"], (jax.device_put(sdf_grid), np.float32(0.0), np.float32(2.0 / (sdf_res - 1))))
        iso_err = float(np.max(np.abs(np.asarray(g_iso[1], dtype=np.float64) - cpu_iso[1])))
        backend = "jax-cuda"
    else:
        g_pcg_ms, g_clr_ms, g_iso_ms = cpu_pcg_ms, cpu_clr_ms, cpu_iso_ms
        pcg_err = clr_err = iso_err = 0.0
        backend = "numpy-cpu"

    entries = [
        {
            "kernel": name, "n_items": int(n_items), "active_backend": backend, "device": dev,
            "is_gpu": has_gpu, "steady_gpu_ms": round(g_ms, 4), "cpu_ms": round(c_ms, 4),
            "speedup_x": round(c_ms / max(g_ms, 1e-6), 3), "max_abs_err": err,
        }
        for name, n_items, g_ms, c_ms, err in (
            ("jit_pcg_solve", n_dof * 60, g_pcg_ms, cpu_pcg_ms, pcg_err),
            ("jit_batch_clearance_aabb", n_bodies * n_bodies, g_clr_ms, cpu_clr_ms, clr_err),
            ("jit_sdf_isosurface_extract", sdf_res ** 3, g_iso_ms, cpu_iso_ms, iso_err),
        )
    ]
    return {"is_gpu": has_gpu, "device": dev, "backend": backend, "kernels": entries}
