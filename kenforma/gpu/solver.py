"""
kenforma.gpu.solver
===================
JAX + cuSPARSE constraint solver backend.

Exposes:
    GPUSolverBackend    — availability detection + solve interface
    gpu_solver_info()   — diagnostic: devices, JAX version, GPU memory
    benchmark_solver()  — compare CPU vs JAX/GPU solve times
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Optional, TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from kenforma.sketch import Sketch
    from kenforma.solver.config import SolverConfig


@dataclass
class DeviceInfo:
    """JAX/CUDA compute device info."""
    backend:       str   = 'scipy'
    device_str:    str   = 'scipy'
    jax_version:   str   = 'n/a'
    cuda_version:  str   = 'n/a'
    vram_gb:       float = 0.0
    jit_available: bool  = False


def gpu_solver_info() -> DeviceInfo:
    """Return diagnostic info about the JAX/CUDA environment."""
    try:
        import jax
        devices   = jax.devices()
        gpu_dev   = [d for d in devices if d.platform == 'gpu']
        jax_ver   = jax.__version__

        if gpu_dev:
            dev = gpu_dev[0]
            vram = 0.0
            try:
                stats = dev.memory_stats()
                vram  = stats.get('bytes_limit', 0) / 1024**3
            except (AttributeError, RuntimeError):
                # AttributeError: memory_stats() missing on this JAX version.
                # RuntimeError: device not initialized. Non-fatal — VRAM
                # display defaults to 0.
                pass

            cuda_ver = 'unknown'
            try:
                import jaxlib
                cv = getattr(jaxlib, 'cuda_version', 'unknown')
                if isinstance(cv, int):
                    cuda_ver = f'{cv // 1000}.{(cv % 1000) // 10}'
                else:
                    cuda_ver = str(cv)
            except (ImportError, AttributeError):
                # ImportError: jaxlib missing. AttributeError: cuda_version
                # symbol absent. Non-fatal — display 'unknown'.
                pass

            return DeviceInfo(
                backend='cuda', device_str=str(dev),
                jax_version=jax_ver, cuda_version=cuda_ver,
                vram_gb=vram, jit_available=True,
            )
        return DeviceInfo(
            backend='cpu',
            device_str=str(devices[0]) if devices else 'cpu',
            jax_version=jax_ver, jit_available=True,
        )
    except (ImportError, RuntimeError, AttributeError):
        # ImportError: JAX not installed. RuntimeError: JAX backend broken.
        # AttributeError: API drift. Fall back to default DeviceInfo
        # (which reports backend='cpu' and jit_available=False).
        return DeviceInfo()


@dataclass
class BenchmarkResult:
    """CPU vs JAX solver benchmark result."""
    n_constraints:   int
    n_free_vars:     int
    scipy_ms:        float
    jax_ms:          float
    jax_ms_warm:     float
    speedup_warm:    float
    scipy_converged: bool
    jax_converged:   bool
    device:          DeviceInfo = field(default_factory=DeviceInfo)

    def summary(self) -> str:
        return '\n'.join([
            f"Solver benchmark: {self.n_constraints} constraints, "
            f"{self.n_free_vars} free variables",
            f"  scipy L-BFGS-B : {self.scipy_ms:.1f} ms  "
            f"(converged={self.scipy_converged})",
            f"  JAX cold       : {self.jax_ms:.1f} ms  (includes JIT compile)",
            f"  JAX warm       : {self.jax_ms_warm:.1f} ms  "
            f"(converged={self.jax_converged})",
            f"  Speedup (warm) : {self.speedup_warm:.1f}x",
            f"  Device         : {self.device.backend} / "
            f"{self.device.device_str}",
        ])


def benchmark_solver(n_points: int = 8) -> BenchmarkResult:
    """
    Benchmark CPU vs JAX solver on a synthetic polygon sketch.

    Parameters
    ----------
    n_points : int
        Points in the test polygon (controls problem size, 4–20 typical).
    """
    import math
    from kenforma.sketch import Sketch, SketchPlane
    from kenforma.units import UnitSystem, inch, degree
    from kenforma.color import ColorRegistry
    from kenforma.solver import ConstraintSolver, SolverConfig, SolveMethod

    units = UnitSystem(length=inch, angle=degree)

    def make_sketch():
        reg = ColorRegistry()
        sk  = Sketch(plane=SketchPlane.XY, units=units, registry=reg)
        pts = []
        for i in range(n_points):
            a = 2 * math.pi * i / n_points
            pts.append(sk.point(math.cos(a) * 3.0 * inch,
                                math.sin(a) * 3.0 * inch,
                                name=f'P{i}'))
        lines = []
        for i in range(n_points):
            lines.append(sk.line(pts[i], pts[(i+1) % n_points], name=f'L{i}'))
        sk.constrain(sk.coincident(pts[0], sk.origin))
        for ln in lines:
            sk.constrain(sk.length(ln) == 2.0)
        return sk

    device = gpu_solver_info()

    # scipy baseline — force by patching JAX flag
    from kenforma.solver import pcg as _pcg
    orig = _pcg.JAX_AVAILABLE
    _pcg.JAX_AVAILABLE = False
    t0 = time.perf_counter()
    rs = ConstraintSolver(SolverConfig(tol=1e-6, method=SolveMethod.LBFGS)).solve(make_sketch())
    scipy_ms = (time.perf_counter() - t0) * 1000
    _pcg.JAX_AVAILABLE = orig

    # JAX cold
    t0 = time.perf_counter()
    ConstraintSolver(SolverConfig(tol=1e-6)).solve(make_sketch())
    jax_cold_ms = (time.perf_counter() - t0) * 1000

    # JAX warm
    slvr = ConstraintSolver(SolverConfig(tol=1e-6))
    t0 = time.perf_counter()
    rw = slvr.solve(make_sketch())
    jax_warm_ms = (time.perf_counter() - t0) * 1000

    sk_ref = make_sketch()
    return BenchmarkResult(
        n_constraints   = sk_ref.n_constraints,
        n_free_vars     = n_points * 2,
        scipy_ms        = scipy_ms,
        jax_ms          = jax_cold_ms,
        jax_ms_warm     = jax_warm_ms,
        speedup_warm    = scipy_ms / max(jax_warm_ms, 0.001),
        scipy_converged = rs.converged,
        jax_converged   = rw.converged,
        device          = device,
    )


class GPUSolverBackend:
    """
    High-level GPU solver backend with availability detection.

    Usage::

        from kenforma.gpu.solver import GPUSolverBackend
        backend = GPUSolverBackend()
        print(backend.device_info)
        result = backend.solve(sketch)
    """

    def __init__(self):
        self._info = gpu_solver_info()

    @property
    def available(self) -> bool:
        return self._info.backend in ('cuda', 'cpu')

    @property
    def gpu_available(self) -> bool:
        return self._info.backend == 'cuda'

    @property
    def device_info(self) -> DeviceInfo:
        return self._info

    @property
    def info(self) -> DeviceInfo:
        """Alias for device_info — backward compat."""
        return self._info

    def solve(self, sketch: 'Sketch',
              config: Optional['SolverConfig'] = None) -> object:
        from kenforma.solver import ConstraintSolver, SolverConfig, SolveMethod
        cfg = config or SolverConfig(method=SolveMethod.AUTO)
        return ConstraintSolver(cfg).solve(sketch)

    def __repr__(self) -> str:
        return (f"GPUSolverBackend(backend={self._info.backend!r}, "
                f"device={self._info.device_str!r})")

# Backward-compatible alias
GPUSolverInfo = DeviceInfo
