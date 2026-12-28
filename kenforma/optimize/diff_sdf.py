"""Differentiable parametric SDF primitives and physical objectives.

Supports pure NumPy (zero extra dependencies) plus optional JAX and PyTorch
autograd backends via lazy imports. Zero eager OCC, JAX, or PyTorch imports.
"""

from __future__ import annotations

import math
from typing import Any, Callable, Mapping, Optional, Sequence

import numpy as np


def resolve_backend(backend: str = 'auto') -> str:
    """Resolve ``'auto'`` / ``'numpy'`` / ``'jax'`` / ``'torch'`` backend name."""
    name = (backend or 'auto').strip().lower()
    if name == 'numpy':
        return 'numpy'
    if name == 'jax':
        import jax.numpy  # noqa: F401
        return 'jax'
    if name == 'torch':
        import torch  # noqa: F401
        return 'torch'
    if name == 'auto':
        return 'numpy'
    raise ValueError(f"Unsupported backend {backend!r}; expected auto, numpy, jax, or torch")


def _mod(backend: str):
    if backend == 'jax':
        import jax.numpy as jnp
        return jnp
    if backend == 'torch':
        import torch
        return torch
    return np


def _to_vec3(val: Any, backend: str):
    xp = _mod(backend)
    if backend == 'torch':
        if isinstance(val, xp.Tensor):
            return val.to(dtype=xp.float64)
        return xp.tensor(val, dtype=xp.float64)
    return xp.asarray(val, dtype=xp.float64)


def _norm(arr: Any, backend: str):
    xp = _mod(backend)
    # Smooth norm avoiding 0/0 gradient singularity at origin
    eps = 1e-18
    if backend == 'torch':
        return xp.sqrt(xp.sum(arr * arr, dim=-1) + eps)
    return xp.sqrt(xp.sum(arr * arr, axis=-1) + eps)


def _max_last(arr: Any, backend: str):
    xp = _mod(backend)
    if backend == 'torch':
        return xp.max(arr, dim=-1).values
    return xp.max(arr, axis=-1)


def _maximum(a: Any, b: Any, backend: str):
    xp = _mod(backend)
    if backend == 'torch':
        if not isinstance(b, xp.Tensor):
            b = xp.tensor(b, dtype=a.dtype, device=a.device)
        return xp.maximum(a, b)
    return xp.maximum(a, b)


def _minimum(a: Any, b: Any, backend: str):
    xp = _mod(backend)
    if backend == 'torch':
        if not isinstance(b, xp.Tensor):
            b = xp.tensor(b, dtype=a.dtype, device=a.device)
        return xp.minimum(a, b)
    return xp.minimum(a, b)


def _clip(a: Any, lo: float, hi: float, backend: str):
    xp = _mod(backend)
    if backend == 'torch':
        return xp.clamp(a, lo, hi)
    return xp.clip(a, lo, hi)


def _sigmoid(x: Any, backend: str):
    xp = _mod(backend)
    xc = _clip(x, -40.0, 40.0, backend)
    return 1.0 / (1.0 + xp.exp(-xc))


def sdf_box(
    points: Any,
    half_extents: Sequence[Any],
    center: Optional[Sequence[Any]] = None,
    *,
    backend: str = 'numpy',
) -> Any:
    """Exact differentiable SDF of an axis-aligned box."""
    xp = _mod(backend)
    p = _to_vec3(points, backend)
    if center is not None:
        c = _to_vec3(center, backend)
        p = p - c
    b = _to_vec3(half_extents, backend)
    q = xp.abs(p) - b
    outside = _norm(_maximum(q, 0.0, backend), backend)
    inside = _minimum(_max_last(q, backend), 0.0, backend)
    return outside + inside


def sdf_sphere(
    points: Any,
    radius: Any,
    center: Optional[Sequence[Any]] = None,
    *,
    backend: str = 'numpy',
) -> Any:
    """Exact differentiable SDF of a sphere."""
    p = _to_vec3(points, backend)
    if center is not None:
        p = p - _to_vec3(center, backend)
    return _norm(p, backend) - radius


def sdf_cylinder(
    points: Any,
    radius: Any,
    height: Any,
    center: Optional[Sequence[Any]] = None,
    *,
    axis: str = 'z',
    backend: str = 'numpy',
) -> Any:
    """Exact differentiable SDF of a capped cylinder along x, y, or z."""
    xp = _mod(backend)
    p = _to_vec3(points, backend)
    if center is not None:
        p = p - _to_vec3(center, backend)
    ax = axis.strip().lower()
    if ax == 'z':
        r_vec = p[..., :2]
        a_coord = p[..., 2]
    elif ax == 'y':
        r_vec = xp.stack([p[..., 0], p[..., 2]], dim=-1) if backend == 'torch' else xp.stack([p[..., 0], p[..., 2]], axis=-1)
        a_coord = p[..., 1]
    elif ax == 'x':
        r_vec = p[..., 1:]
        a_coord = p[..., 0]
    else:
        raise ValueError(f"axis must be 'x', 'y', or 'z', got {axis!r}")
    dr = _norm(r_vec, backend) - radius
    da = xp.abs(a_coord) - 0.5 * height
    d2 = xp.stack([dr, da], dim=-1) if backend == 'torch' else xp.stack([dr, da], axis=-1)
    outside = _norm(_maximum(d2, 0.0, backend), backend)
    inside = _minimum(_maximum(dr, da, backend), 0.0, backend)
    return outside + inside


def sdf_union(d1: Any, d2: Any, *, backend: str = 'numpy') -> Any:
    """Hard CSG union ``min(d1, d2)``."""
    return _minimum(d1, d2, backend)


def sdf_subtract(d_base: Any, d_tool: Any, *, backend: str = 'numpy') -> Any:
    """Hard CSG subtraction ``max(d_base, -d_tool)``."""
    return _maximum(d_base, -d_tool, backend)


def sdf_intersect(d1: Any, d2: Any, *, backend: str = 'numpy') -> Any:
    """Hard CSG intersection ``max(d1, d2)``."""
    return _maximum(d1, d2, backend)


def sdf_smooth_union(d1: Any, d2: Any, k: Any, *, backend: str = 'numpy') -> Any:
    """C1-smooth polynomial CSG union with blend radius ``k > 0``."""
    h = _clip(0.5 + 0.5 * (d2 - d1) / k, 0.0, 1.0, backend)
    return d2 * (1.0 - h) + d1 * h - k * h * (1.0 - h)


def make_quadrature_grid(
    bbox: tuple[tuple[float, float, float], tuple[float, float, float]],
    resolution: int = 20,
) -> tuple[np.ndarray, float]:
    """Build a cell-centered 3D quadrature grid and voxel volume ``dv``."""
    if resolution < 2:
        raise ValueError(f"resolution must be >= 2, got {resolution}")
    lo, hi = bbox
    axes = []
    steps = []
    for i in range(3):
        span = float(hi[i]) - float(lo[i])
        if span <= 0.0:
            raise ValueError(f"bbox axis {i} must have positive span, got {lo[i]}..{hi[i]}")
        dx = span / float(resolution)
        steps.append(dx)
        axes.append(np.linspace(lo[i] + 0.5 * dx, hi[i] - 0.5 * dx, resolution, dtype=np.float64))
    gx, gy, gz = np.meshgrid(*axes, indexing='ij')
    pts = np.stack([gx.ravel(), gy.ravel(), gz.ravel()], axis=-1)
    dv = float(steps[0] * steps[1] * steps[2])
    return pts, dv


class DifferentiablePart:
    """Differentiable SDF evaluator for volume, mass, Chamfer fit, and clearance."""

    def __init__(
        self,
        sdf_fn: Callable[[Any, Mapping[str, Any], str], Any],
        bbox: tuple[tuple[float, float, float], tuple[float, float, float]],
        *,
        resolution: int = 20,
        tau: float = 1.5e-3,
        density_kg_m3: float = 2700.0,
    ) -> None:
        self.sdf_fn = sdf_fn
        self.bbox = bbox
        self.resolution = int(resolution)
        self.tau = float(tau)
        self.density_kg_m3 = float(density_kg_m3)
        self.grid_points, self.voxel_volume = make_quadrature_grid(bbox, self.resolution)

    def evaluate_sdf(
        self,
        params: Mapping[str, Any],
        points: Optional[Any] = None,
        *,
        backend: str = 'numpy',
    ) -> Any:
        """Evaluate signed distance at ``points`` (defaults to quadrature grid)."""
        pts = self.grid_points if points is None else points
        return self.sdf_fn(pts, params, backend)

    def volume(self, params: Mapping[str, Any], *, backend: str = 'numpy') -> Any:
        """Differentiable volume via soft-indicator quadrature ``sigmoid(-sdf / tau)``."""
        xp = _mod(backend)
        d = self.evaluate_sdf(params, backend=backend)
        occ = _sigmoid(-d / self.tau, backend)
        return xp.sum(occ) * self.voxel_volume

    def mass(
        self,
        params: Mapping[str, Any],
        *,
        density_kg_m3: Optional[float] = None,
        backend: str = 'numpy',
    ) -> Any:
        """Differentiable mass ``volume * density_kg_m3``."""
        rho = self.density_kg_m3 if density_kg_m3 is None else float(density_kg_m3)
        return self.volume(params, backend=backend) * rho

    def chamfer_distance(
        self,
        params: Mapping[str, Any],
        target_points: Any,
        *,
        backend: str = 'numpy',
    ) -> Any:
        """Differentiable squared surface distance from ``target_points`` to ``sdf = 0``."""
        xp = _mod(backend)
        d = self.evaluate_sdf(params, points=target_points, backend=backend)
        return xp.mean(d * d)

    def overlap_volume(
        self,
        params: Mapping[str, Any],
        other_sdf_fn: Callable[[Any, Mapping[str, Any], str], Any],
        *,
        backend: str = 'numpy',
    ) -> Any:
        """Differentiable solid-to-solid interference overlap volume."""
        xp = _mod(backend)
        d_a = self.evaluate_sdf(params, backend=backend)
        d_b = other_sdf_fn(self.grid_points, params, backend)
        d_inter = sdf_intersect(d_a, d_b, backend=backend)
        occ = _sigmoid(-d_inter / self.tau, backend)
        return xp.sum(occ) * self.voxel_volume

    def signed_clearance(
        self,
        params: Mapping[str, Any],
        other_sdf_fn: Callable[[Any, Mapping[str, Any], str], Any],
        *,
        backend: str = 'numpy',
    ) -> float:
        """Numeric signed clearance ``min_p(d_a(p) + d_b(p))`` (> 0 separated, < 0 overlap)."""
        d_a = np.asarray(self.evaluate_sdf(params, backend='numpy'), dtype=np.float64)
        d_b = np.asarray(other_sdf_fn(self.grid_points, params, 'numpy'), dtype=np.float64)
        return float(np.min(d_a + d_b))

    def clearance_loss(
        self,
        params: Mapping[str, Any],
        other_sdf_fn: Callable[[Any, Mapping[str, Any], str], Any],
        *,
        min_clearance: float = 0.002,
        beta: float = 400.0,
        overlap_weight: float = 100.0,
        backend: str = 'numpy',
    ) -> Any:
        """Differentiable clearance loss driving two solids to ``>= min_clearance``."""
        xp = _mod(backend)
        d_a = self.evaluate_sdf(params, backend=backend)
        d_b = other_sdf_fn(self.grid_points, params, backend)
        pair_sum = d_a + d_b
        # Numerically stable smooth soft-min of (d_a + d_b)
        scaled = -beta * pair_sum
        m_max = xp.max(scaled)
        soft_min_gap = -(m_max + xp.log(xp.sum(xp.exp(scaled - m_max)))) / beta
        shortfall = _maximum(float(min_clearance) - soft_min_gap, 0.0, backend)
        ov = self.overlap_volume(params, other_sdf_fn, backend=backend)
        return shortfall * shortfall + float(overlap_weight) * ov


__all__ = [
    'DifferentiablePart',
    'make_quadrature_grid',
    'resolve_backend',
    'sdf_box',
    'sdf_cylinder',
    'sdf_intersect',
    'sdf_smooth_union',
    'sdf_sphere',
    'sdf_subtract',
    'sdf_union',
]
