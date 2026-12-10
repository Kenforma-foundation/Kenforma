"""
kenforma.gpu.sdf
================
CUDA SDF (Signed Distance Field) kernel evaluator.

Architecture
------------
The Kenforma geometry kernel is SDF-based during authoring and rendering.
The SDF is evaluated on a 3D grid in parallel using a custom CUDA kernel.

Pipeline
--------
    Part (feature tree)
        │
        ├─ each feature has a _sdf(p) method returning signed distance
        │
        ▼
    KernelEvaluator.evaluate(grid)
        │  CUDA: parallel evaluation of SDF at each grid point
        │  CPU fallback: numpy vectorized evaluation
        ▼
    np.ndarray / cp.ndarray  (Nx × Ny × Nz float32)
        │
        ▼
    SDFRaymarcher  (viewport rendering)
    or
    Marching Cubes → mesh → STEP export

SDF semantics (standard)
--------------------------
    sdf(p) < 0   → inside the solid
    sdf(p) = 0   → on the surface
    sdf(p) > 0   → outside the solid

    gradient(sdf(p)) / |gradient(sdf(p))|  → surface normal

Feature SDF primitives (Round 2 full implementation)
----------------------------------------------------
    box(p, half_extents)         → extrude
    cylinder(p, r, h)            → revolve (axis-aligned)
    sphere(p, r)                 → revolve (full sphere)
    torus(p, R, r)               → revolve (torus)
    smooth_union(a, b, k)        → Part.smooth_union
    union(a, b)                  → Part.union
    subtract(a, b)               → Part.difference
    intersect(a, b)              → Part.intersection
    transform(sdf, M)            → affine transform (mirror, pattern)

Current status: CPU numpy fallback only.
CUDA kernel implementation target: RTX PRO 2000 Blackwell (CC 12.0).
"""

from __future__ import annotations

import numpy as np
from dataclasses import dataclass
from typing import Optional, Callable, TYPE_CHECKING

if TYPE_CHECKING:
    from kenforma.part import Part


# ── Grid spec ─────────────────────────────────────────────────────────────────

@dataclass
class SDFGrid:
    """
    Specification for a 3D SDF evaluation grid.

    All dimensions in SI (meters).

    Parameters
    ----------
    origin : tuple[float, float, float]
        Grid origin (x_min, y_min, z_min) in meters.
    extent : tuple[float, float, float]
        Grid size (dx, dy, dz) in meters.
    resolution : tuple[int, int, int]
        Number of cells (Nx, Ny, Nz).
    """
    origin:     tuple[float, float, float] = (-0.5, -0.5, -0.5)
    extent:     tuple[float, float, float] = (1.0,  1.0,  1.0)
    resolution: tuple[int,   int,   int]   = (64,   64,   64)

    @property
    def cell_size(self) -> tuple[float, float, float]:
        """Cell size in meters."""
        return tuple(e / r for e, r in zip(self.extent, self.resolution))

    @property
    def n_cells(self) -> int:
        return self.resolution[0] * self.resolution[1] * self.resolution[2]

    def sample_points(self) -> np.ndarray:
        """
        Return an (Nx, Ny, Nz, 3) array of sample point coordinates.
        Used for CPU fallback evaluation.
        """
        nx, ny, nz = self.resolution
        ox, oy, oz = self.origin
        ex, ey, ez = self.extent

        xs = np.linspace(ox, ox + ex, nx)
        ys = np.linspace(oy, oy + ey, ny)
        zs = np.linspace(oz, oz + ez, nz)

        X, Y, Z = np.meshgrid(xs, ys, zs, indexing='ij')
        return np.stack([X, Y, Z], axis=-1).astype(np.float32)


@dataclass
class SDFResult:
    """
    Result of an SDF evaluation.

    Attributes
    ----------
    values : np.ndarray
        SDF values (Nx, Ny, Nz) in meters. Negative inside, positive outside.
    gradients : np.ndarray or None
        Normalized gradients (Nx, Ny, Nz, 3). None if not computed.
    grid : SDFGrid
        The grid spec used.
    device : str
        'cpu' or 'cuda'.
    eval_time_ms : float
        Evaluation time in milliseconds.
    """
    values:       np.ndarray
    grid:         SDFGrid
    device:       str               = 'cpu'
    eval_time_ms: float             = 0.0
    gradients:    Optional[np.ndarray] = None


# ── SDF primitives (CPU numpy, vectorized) ────────────────────────────────────

def sdf_box(p: np.ndarray, half: np.ndarray) -> np.ndarray:
    """
    Box SDF centered at origin.
    p: (..., 3)  half: (3,)  → (...)
    """
    q = np.abs(p) - half
    return (np.linalg.norm(np.maximum(q, 0.0), axis=-1) +
            np.minimum(np.max(q, axis=-1), 0.0))


def sdf_cylinder(p: np.ndarray, r: float, h: float) -> np.ndarray:
    """Cylinder along Z axis, half-height h."""
    d = np.stack([
        np.sqrt(p[..., 0]**2 + p[..., 1]**2) - r,
        np.abs(p[..., 2]) - h
    ], axis=-1)
    return (np.linalg.norm(np.maximum(d, 0.0), axis=-1) +
            np.minimum(np.max(d, axis=-1), 0.0))


def sdf_sphere(p: np.ndarray, r: float) -> np.ndarray:
    """Sphere SDF centered at origin."""
    return np.linalg.norm(p, axis=-1) - r


def sdf_union(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    return np.minimum(a, b)


def sdf_subtract(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    return np.maximum(a, -b)


def sdf_intersect(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    return np.maximum(a, b)


def sdf_smooth_union(a: np.ndarray, b: np.ndarray, k: float) -> np.ndarray:
    """
    Smooth minimum (Inigo Quilez polynomial) for organic blending.

    Returns a smooth approximation of min(a, b).
    k controls the blend radius — larger k = smoother transition.
    As k → 0, approaches regular union (min) exactly.

    Reference: https://iquilezles.org/articles/smin/
    """
    h = np.maximum(k - np.abs(a - b), 0.0) / k
    return np.minimum(a, b) - h * h * k / 4.0


# ── Kernel evaluator ──────────────────────────────────────────────────────────

class KernelEvaluator:
    """
    Evaluates the SDF of a Part across a 3D grid.

    CPU fallback uses numpy vectorized evaluation.
    CUDA path (Round 2) uses a custom CUDA kernel via CuPy raw kernel.

    The CUDA kernel will be in kenforma/gpu/kernels/sdf_eval.cu and will
    exploit the RTX PRO 2000's tensor cores for batched float16 evaluation
    with float32 accumulation, targeting ~500M evaluations/second.

    Parameters
    ----------
    part : Part
        The Part whose SDF to evaluate.
    use_gpu : bool
        If True, attempt GPU evaluation (falls back to CPU silently).
    compute_gradients : bool
        If True, also compute surface normals via central differences.
    """

    def __init__(
        self,
        part:              'Part',
        use_gpu:           bool = True,
        compute_gradients: bool = False,
    ):
        self._part              = part
        self._use_gpu           = use_gpu
        self._compute_gradients = compute_gradients
        self._sdf_fn            = self._build_sdf_fn()

    def _build_sdf_fn(self) -> Callable[[np.ndarray], np.ndarray]:
        """
        Build the composite SDF function from the Part's feature tree.

        Round 1: returns a placeholder that gives a large positive distance
        (empty space) for all points, since feature SDF methods are stubs.

        Round 2: walks the feature tree and composes SDF primitives into
        a tree of numpy/CUDA operations mirroring the feature operations
        (union, subtract, intersect, smooth_union, transform).
        """
        # TODO Round 2: compose feature SDFs from self._part._features
        def _placeholder(p: np.ndarray) -> np.ndarray:
            # Return large positive distance (empty space everywhere)
            return np.full(p.shape[:-1], 1e6, dtype=np.float32)

        return _placeholder

    def evaluate(self, grid: Optional[SDFGrid] = None) -> SDFResult:
        """
        Evaluate the SDF across the grid.

        Parameters
        ----------
        grid : SDFGrid, optional
            Evaluation grid. Defaults to a 64³ unit cube centered at origin.

        Returns
        -------
        SDFResult
        """
        import time
        if grid is None:
            grid = SDFGrid()

        t0 = time.perf_counter()

        # GPU path (Round 2)
        if self._use_gpu:
            try:
                result = self._evaluate_gpu(grid)
                result.eval_time_ms = (time.perf_counter() - t0) * 1000
                return result
            except (ImportError, RuntimeError, ValueError) as _e:
                # Same fallback rationale as raymarcher above.
                import logging
                logging.getLogger('kenforma.gpu').info(
                    "GPU SDF eval failed, falling back to CPU: %s", _e,
                )

        # CPU path
        result = self._evaluate_cpu(grid)
        result.eval_time_ms = (time.perf_counter() - t0) * 1000
        return result

    def _evaluate_cpu(self, grid: SDFGrid) -> SDFResult:
        """Numpy vectorized CPU evaluation."""
        pts    = grid.sample_points()   # (Nx, Ny, Nz, 3)
        values = self._sdf_fn(pts)      # (Nx, Ny, Nz)

        gradients = None
        if self._compute_gradients:
            gradients = self._central_diff_gradients(pts, values, grid)

        return SDFResult(values=values, grid=grid, device='cpu',
                         gradients=gradients)

    def _evaluate_gpu(self, grid: SDFGrid) -> SDFResult:
        """
        CuPy CUDA kernel evaluation.

        Round 2: implement the CUDA kernel in kenforma/gpu/kernels/sdf_eval.cu
        and load it here with cp.RawKernel.

        Current: raises NotImplementedError to trigger CPU fallback.
        """
        raise NotImplementedError("CUDA SDF kernel — Round 2")

    def _central_diff_gradients(
        self, pts: np.ndarray, values: np.ndarray, grid: SDFGrid
    ) -> np.ndarray:
        """
        Compute approximate surface normals via central differences.
        Returns (Nx, Ny, Nz, 3) normalized gradient vectors.
        """
        eps = min(grid.cell_size) * 0.5
        e   = eps * np.eye(3, dtype=np.float32)
        grads = np.stack([
            self._sdf_fn(pts + e[i]) - self._sdf_fn(pts - e[i])
            for i in range(3)
        ], axis=-1)
        norm = np.linalg.norm(grads, axis=-1, keepdims=True)
        return grads / np.maximum(norm, 1e-8)
