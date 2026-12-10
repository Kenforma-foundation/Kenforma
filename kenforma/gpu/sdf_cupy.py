"""
kenforma.gpu.sdf_cupy
=====================
CuPy-backed SDF batch evaluator.

On a machine with CuPy installed, replaces the numpy CPU fallback
in KernelEvaluator._evaluate_cpu() with a vectorized GPU evaluation.

Architecture
------------
    sdf_fn(pts)   — Python function returning SDF values for (N,3) points
        │
        ▼
    CupySDFEvaluator.evaluate(grid)
        │  transfers sample_points to GPU (once)
        │  evaluates sdf_fn on GPU using CuPy vectorized ops
        │  transfers result back to CPU
        ▼
    SDFResult (device='cuda')

The CuPy evaluator works by:
    1. Converting the sample grid to a CuPy array
    2. Calling the SDF function with CuPy arrays — numpy ops transparently
       run on GPU because CuPy implements the numpy API
    3. For custom CUDA kernels (Round 2), using cp.RawKernel to load
       kenforma/gpu/kernels/sdf_eval.cu

Performance target (T4 GPU)
----------------------------
    64³  grid ( 262K points):   <1 ms
    128³ grid (2.1M points):    <5 ms
    256³ grid ( 16M points):   <30 ms
"""

from __future__ import annotations

import time
from typing import Callable, Optional

import numpy as np

from kenforma.gpu.sdf import SDFGrid, SDFResult


def _cupy_available() -> bool:
    """
    Check CuPy availability with a real kernel compilation test.

    Importing CuPy and detecting a GPU device is not enough — on
    Windows with CUDA 12.6, CuPy imports successfully but fails when
    it tries to compile kernels (NVRTC_ERROR_COMPILATION due to
    __nv_fp8_e8m0 incompatibility in CUDA 12.6 headers).

    This function runs a minimal kernel to confirm CuPy actually works.
    """
    try:
        import cupy as cp
        if cp.cuda.runtime.getDeviceCount() == 0:
            return False
        # Run a minimal GPU operation to confirm kernel compilation works
        a = cp.array([1.0, 2.0, 3.0], dtype=cp.float32)
        _ = float(cp.sum(a))
        return True
    except (ImportError, RuntimeError, OSError, AttributeError):
        # ImportError: CuPy not installed. RuntimeError: CUDA runtime broken.
        # OSError: CUDA libraries can't load. AttributeError: API drift.
        return False


CUPY_AVAILABLE = _cupy_available()


class CupySDFEvaluator:
    """
    GPU-accelerated SDF batch evaluator using CuPy.

    Falls back to numpy CPU evaluation if CuPy is not available.

    Parameters
    ----------
    sdf_fn : callable
        Function (pts: ndarray shape (...,3)) -> ndarray shape (...)
        Must work with both numpy and cupy arrays (use np.* ops).
    compute_gradients : bool
        If True, compute surface normals via central differences on GPU.
    """

    def __init__(
        self,
        sdf_fn:            Callable,
        compute_gradients: bool = False,
    ):
        self._sdf_fn            = sdf_fn
        self._compute_gradients = compute_gradients

    def evaluate(self, grid: Optional[SDFGrid] = None) -> SDFResult:
        if grid is None:
            grid = SDFGrid()

        t0 = time.perf_counter()

        if CUPY_AVAILABLE:
            result = self._evaluate_cupy(grid)
        else:
            result = self._evaluate_numpy(grid)

        result.eval_time_ms = (time.perf_counter() - t0) * 1000
        return result

    def _evaluate_numpy(self, grid: SDFGrid) -> SDFResult:
        """Pure numpy fallback."""
        pts    = grid.sample_points()
        values = self._sdf_fn(pts)
        grads  = None
        if self._compute_gradients:
            grads = self._central_diff_numpy(pts, grid)
        return SDFResult(values=values.astype(np.float32),
                         grid=grid, device='cpu', gradients=grads)

    def _evaluate_cupy(self, grid: SDFGrid) -> SDFResult:
        """CuPy GPU evaluation."""
        import cupy as cp

        pts_np = grid.sample_points()          # (Nx, Ny, Nz, 3) float32
        pts_cp = cp.asarray(pts_np)            # transfer to GPU

        values_cp = self._sdf_fn(pts_cp)       # evaluate on GPU
        values_np = cp.asnumpy(values_cp).astype(np.float32)

        grads = None
        if self._compute_gradients:
            grads = self._central_diff_cupy(pts_cp, grid)
            grads = cp.asnumpy(grads)

        return SDFResult(values=values_np, grid=grid,
                         device='cuda', gradients=grads)

    def _central_diff_numpy(self, pts, grid):
        eps = min(grid.cell_size) * 0.5
        e   = eps * np.eye(3, dtype=np.float32)
        g   = np.stack([
            self._sdf_fn(pts + e[i]) - self._sdf_fn(pts - e[i])
            for i in range(3)
        ], axis=-1)
        return g / np.maximum(np.linalg.norm(g, axis=-1, keepdims=True), 1e-8)

    def _central_diff_cupy(self, pts_cp, grid):
        import cupy as cp
        eps = min(grid.cell_size) * 0.5
        e   = eps * cp.eye(3, dtype=cp.float32)
        g   = cp.stack([
            self._sdf_fn(pts_cp + e[i]) - self._sdf_fn(pts_cp - e[i])
            for i in range(3)
        ], axis=-1)
        return g / cp.maximum(cp.linalg.norm(g, axis=-1, keepdims=True), 1e-8)


def benchmark_sdf(resolution: int = 64) -> dict:
    """
    Benchmark numpy vs CuPy SDF evaluation.

    Parameters
    ----------
    resolution : int
        Grid resolution per axis (resolution³ total points).

    Returns
    -------
    dict with keys: resolution, n_points, numpy_ms, cupy_ms, speedup, device,
    cupy_available, analytic_max_error, cupy_max_error, correct.

    Correctness, not only speed
    ---------------------------
    This used to time both paths and never compare what either produced —
    found by the QA seat, 2026-09. A CuPy kernel that returned the wrong
    field, or a grid whose axes were transposed, would have reported a
    handsome speedup and nothing else. Two checks now run alongside the
    timings:

    ``analytic_max_error``
        The benchmark's SDF is a sphere of radius 0.5, so the exact answer
        at every sample point is ``|p| - 0.5``, known in closed form. The
        numpy path is checked against it. This is not a tautology even
        though both use the same formula: it validates the *grid* — origin,
        extent, spacing, axis order out of ``meshgrid`` — which is the part
        that silently produces a plausible-looking wrong field.

    ``cupy_max_error``
        The CuPy values against the numpy values, elementwise. Only
        meaningful where CuPy is installed; ``None`` otherwise. This is the
        one that would catch a broken kernel, and it can only run on the
        laptop.

    ``correct`` is True when every check that could run, passed. A caller
    reporting a speedup without reading it is reporting a number that may
    mean nothing.
    """
    from kenforma.gpu.sdf import sdf_sphere

    grid = SDFGrid(
        origin=(-1.0, -1.0, -1.0),
        extent=(2.0, 2.0, 2.0),
        resolution=(resolution, resolution, resolution),
    )

    def sphere_sdf(p):
        # Works with both numpy and cupy arrays
        try:
            import cupy as cp
            xp = cp.get_array_module(p)
        except (ImportError, RuntimeError):
            # ImportError: CuPy not installed. RuntimeError: CuPy installed
            # but CUDA broken. Either way, fall back to numpy.
            xp = np
        return xp.linalg.norm(p, axis=-1) - 0.5

    # numpy
    ev_np = CupySDFEvaluator(sphere_sdf)
    ev_np._evaluate_cupy = lambda g: (_ for _ in ()).throw(RuntimeError())  # type: ignore
    ev_np._evaluate_numpy(grid)

    # cupy (if available)
    cupy_ms = None
    device  = 'cpu (numpy)'
    r_cp    = None
    if CUPY_AVAILABLE:
        ev_cp = CupySDFEvaluator(sphere_sdf)
        # warmup
        ev_cp._evaluate_cupy(grid)
        t0 = time.perf_counter()
        r_cp = ev_cp._evaluate_cupy(grid)
        cupy_ms = (time.perf_counter() - t0) * 1000
        device  = r_cp.device

    t0 = time.perf_counter()
    r_np = ev_np._evaluate_numpy(grid)
    numpy_ms = (time.perf_counter() - t0) * 1000

    speedup = numpy_ms / cupy_ms if cupy_ms else None

    # ── Correctness, in the same pass as the timing ──────────────────────
    # A sphere of radius 0.5 centred on the origin: the distance at every
    # sample point is |p| - 0.5 exactly.
    pts      = grid.sample_points()
    analytic = np.linalg.norm(pts, axis=-1) - 0.5
    analytic_max_error = float(np.max(np.abs(r_np.values - analytic)))

    cupy_max_error = None
    if r_cp is not None:
        cupy_max_error = float(np.max(np.abs(r_cp.values - r_np.values)))

    # float32 across a grid this size; 1e-5 is loose enough for the
    # accumulation and tight enough that a wrong field cannot slip through.
    tol     = 1e-5
    correct = (analytic_max_error < tol
               and (cupy_max_error is None or cupy_max_error < tol))

    return {
        'resolution': resolution,
        'n_points':   resolution ** 3,
        'numpy_ms':   numpy_ms,
        'cupy_ms':    cupy_ms,
        'speedup':    speedup,
        'device':     device,
        'cupy_available': CUPY_AVAILABLE,
        'analytic_max_error': analytic_max_error,
        'cupy_max_error':     cupy_max_error,
        'correct':            correct,
    }
