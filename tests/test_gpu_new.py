"""
tests/test_gpu_new.py
=====================
Tests for the new GPU components:
  - JAX solver backend (PCGSolver with JAX)
  - CuPy SDF evaluator
  - Vectorized SketchCurve.evaluate()
  - GPUSolverBackend diagnostics and benchmark

All tests run on CPU — GPU paths are skipped gracefully when
CUDA/CuPy/JAX-GPU is not present. On a T4 GCP instance with
jax[cuda12] and cupy-cuda12x installed, the GPU tests will run.
"""

import math
import time

import numpy as np
import pytest

from kenforma.sketch import Sketch, SketchPlane
from kenforma.units import UnitSystem, inch, degree, mm
from kenforma.color import ColorRegistry
from kenforma.solver import ConstraintSolver, SolverConfig, SolveMethod
from kenforma.gpu.solver import (
    GPUSolverBackend, DeviceInfo, GPUSolverInfo,
    gpu_solver_info, benchmark_solver,
)
from kenforma.gpu.sdf import SDFGrid, sdf_sphere, sdf_box, KernelEvaluator
from kenforma.gpu.sdf_cupy import CupySDFEvaluator, CUPY_AVAILABLE, benchmark_sdf
from kenforma.solver.pcg import JAX_AVAILABLE, JAX_GPU


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture
def units_inch():
    return UnitSystem(length=inch, angle=degree)

@pytest.fixture
def reg():
    return ColorRegistry()

@pytest.fixture
def simple_sketch(units_inch, reg):
    """Fully constrained right triangle: legs 3in, 4in."""
    sk = Sketch(plane=SketchPlane.XY, units=units_inch, registry=reg)
    O  = sk.point(0.0*inch, 0.0*inch, name='O')
    A  = sk.point(3.0*inch, 0.0*inch, name='A')
    B  = sk.point(0.0*inch, 4.0*inch, name='B')
    L1 = sk.line(O, A, name='L1')
    sk.line(A, B, name='L2')
    L3 = sk.line(B, O, name='L3')
    sk.constrain(
        sk.coincident(O, sk.origin),
        sk.horizontal(L1),
        sk.vertical(L3),
        sk.length(L1) == 3.0,
        sk.length(L3) == 4.0,
    )
    return sk


# ── DeviceInfo / gpu_solver_info ──────────────────────────────────────────────

class TestDeviceInfo:

    def test_returns_device_info(self):
        info = gpu_solver_info()
        assert isinstance(info, DeviceInfo)

    def test_backend_is_valid_string(self):
        info = gpu_solver_info()
        assert info.backend in ('cuda', 'cpu', 'scipy')

    def test_jax_detected(self):
        info = gpu_solver_info()
        if JAX_AVAILABLE:
            assert info.backend in ('cuda', 'cpu')
            assert info.jax_version != 'n/a'
        else:
            assert info.backend == 'scipy'

    def test_gpu_solver_info_alias(self):
        """GPUSolverInfo is a backward-compat alias for DeviceInfo."""
        assert GPUSolverInfo is DeviceInfo

    def test_vram_non_negative(self):
        info = gpu_solver_info()
        assert info.vram_gb >= 0.0

    def test_device_str_is_string(self):
        info = gpu_solver_info()
        assert isinstance(info.device_str, str)
        assert len(info.device_str) > 0


# ── JAX solver backend in PCGSolver ──────────────────────────────────────────

class TestJAXSolverBackend:

    def test_simple_sketch_solves(self, simple_sketch):
        """Constraint solver converges regardless of backend."""
        cfg    = SolverConfig(tol=1e-8)
        result = ConstraintSolver(cfg).solve(simple_sketch)
        assert result.converged
        assert result.residual < 1e-6

    def test_hypotenuse_correct(self, simple_sketch):
        """3-4-5 triangle: hypotenuse should be 5 inches in SI."""
        cfg    = SolverConfig(tol=1e-8)
        result = ConstraintSolver(cfg).solve(simple_sketch)
        pos    = result.positions
        # B.x=0, B.y=4in, A.x=3in, A.y=0
        A = pos.get('A', (0, 0))
        B = pos.get('B', (0, 0))
        dx = A[0] - B[0]
        dy = A[1] - B[1]
        hyp_m = math.sqrt(dx**2 + dy**2)
        hyp_in = hyp_m / 0.0254
        assert abs(hyp_in - 5.0) < 1e-4

    def test_scipy_fallback_still_works(self, simple_sketch):
        """Force scipy path by using LBFGS method with JAX disabled."""
        from kenforma.solver import pcg as _pcg
        orig = _pcg.JAX_AVAILABLE
        _pcg.JAX_AVAILABLE = False
        try:
            cfg    = SolverConfig(tol=1e-8, method=SolveMethod.LBFGS)
            result = ConstraintSolver(cfg).solve(simple_sketch)
            assert result.converged
        finally:
            _pcg.JAX_AVAILABLE = orig

    @pytest.mark.gpu
    @pytest.mark.skipif(not JAX_AVAILABLE, reason="JAX not installed")
    def test_jax_path_converges(self, simple_sketch):
        """With JAX available, AUTO method routes through JAX path."""
        cfg    = SolverConfig(tol=1e-8, method=SolveMethod.AUTO)
        result = ConstraintSolver(cfg).solve(simple_sketch)
        assert result.converged
        assert result.residual < 1e-6

    @pytest.mark.gpu
    @pytest.mark.skipif(not JAX_AVAILABLE, reason="JAX not installed")
    def test_cpu_and_jax_agree_on_scaled_offset_rectangle(self):
        """0.1 mm rectangle at 1 m: CPU and JAX take the same scaled root."""
        from kenforma.solver import pcg as _pcg

        def make():
            sk = Sketch(
                plane=SketchPlane.XY,
                units=UnitSystem(length=mm, angle=degree),
                registry=ColorRegistry(),
            )
            width = 0.1 * mm
            height = 0.06 * mm
            ox = 1000.0 * mm
            oy = 1000.0 * mm
            a = sk.point(ox, oy, name='A')
            b = sk.point(ox + (5.0 / 6.0) * width, oy + (0.5 / 4.0) * height, name='B')
            c = sk.point(ox + (5.5 / 6.0) * width, oy + (3.0 / 4.0) * height, name='C')
            d = sk.point(ox + (0.4 / 6.0) * width, oy + (3.5 / 4.0) * height, name='D')
            bottom = sk.line(a, b, name='AB')
            right = sk.line(b, c, name='BC')
            top = sk.line(c, d, name='CD')
            left = sk.line(d, a, name='DA')
            sk.constrain(
                sk.fixed_point(a),
                sk.horizontal(bottom),
                sk.horizontal(top),
                sk.vertical(right),
                sk.vertical(left),
                sk.length(bottom) == width,
                sk.length(right) == height,
            )
            return sk

        orig = _pcg.JAX_AVAILABLE
        _pcg.JAX_AVAILABLE = False
        try:
            cpu = ConstraintSolver(SolverConfig(method=SolveMethod.LBFGS)).solve(make())
        finally:
            _pcg.JAX_AVAILABLE = orig
        jax_result = ConstraintSolver(SolverConfig(method=SolveMethod.LBFGS)).solve(make())
        assert cpu.converged, cpu.summary()
        assert jax_result.converged, jax_result.summary()
        side = 0.1 * 1e-3
        for name in ('A', 'B', 'C', 'D'):
            cx, cy = cpu.positions[name]
            jx, jy = jax_result.positions[name]
            err = math.hypot(cx - jx, cy - jy)
            assert err <= 1e-9, f'{name}: {err:.3e} m > 1e-9 m'
        cpu_rel = max(
            math.hypot(cpu.positions[n][0] - xy[0], cpu.positions[n][1] - xy[1])
            for n, xy in {
                'A': (1.0, 1.0),
                'B': (1.0 + side, 1.0),
                'C': (1.0 + side, 1.0 + 0.6 * side),
                'D': (1.0, 1.0 + 0.6 * side),
            }.items()
        ) / side
        assert cpu_rel <= 1e-9, f'cpu relerr={cpu_rel:.3e}'

    @pytest.mark.gpu
    @pytest.mark.skipif(not JAX_AVAILABLE, reason="JAX not installed")
    @pytest.mark.timing
    def test_jax_warm_faster_than_cold(self, units_inch, reg):
        """Second JAX solve should be faster (JIT compiled)."""
        def make_sk():
            sk = Sketch(plane=SketchPlane.XY, units=units_inch, registry=reg)
            O  = sk.point(0.0*inch, 0.0*inch, name='O')
            A  = sk.point(3.0*inch, 0.0*inch, name='A')
            B  = sk.point(0.0*inch, 4.0*inch, name='B')
            L1 = sk.line(O, A, name='L1')
            L3 = sk.line(B, O, name='L3')
            sk.constrain(
                sk.coincident(O, sk.origin),
                sk.horizontal(L1), sk.vertical(L3),
                sk.length(L1) == 3.0, sk.length(L3) == 4.0,
            )
            return sk

        cfg   = SolverConfig(tol=1e-6)
        slvr  = ConstraintSolver(cfg)

        # cold
        t0    = time.perf_counter()
        slvr.solve(make_sk())
        cold  = time.perf_counter() - t0

        # warm — reuse solver (JIT cache preserved in PCGSolver instance)
        t0    = time.perf_counter()
        slvr.solve(make_sk())
        warm  = time.perf_counter() - t0

        # warm should not be significantly slower than cold
        # (may be faster due to JIT; we just assert it doesn't regress badly)
        assert warm < cold * 10  # loose bound — cold includes JIT overhead


# ── GPUSolverBackend ──────────────────────────────────────────────────────────

class TestGPUSolverBackend:

    def test_instantiates(self):
        backend = GPUSolverBackend()
        assert isinstance(backend, GPUSolverBackend)

    def test_available_property(self):
        backend = GPUSolverBackend()
        assert isinstance(backend.available, bool)

    def test_gpu_available_property(self):
        backend = GPUSolverBackend()
        assert isinstance(backend.gpu_available, bool)
        if JAX_GPU:
            assert backend.gpu_available
        else:
            assert not backend.gpu_available

    def test_device_info_property(self):
        backend = GPUSolverBackend()
        assert isinstance(backend.device_info, DeviceInfo)

    def test_info_alias(self):
        backend = GPUSolverBackend()
        assert backend.info is backend.device_info

    def test_solve_returns_result(self, simple_sketch):
        backend = GPUSolverBackend()
        result  = backend.solve(simple_sketch)
        assert result is not None
        assert result.converged

    def test_repr(self):
        backend = GPUSolverBackend()
        r = repr(backend)
        assert 'GPUSolverBackend' in r
        assert 'backend' in r


# ── Solver benchmark ──────────────────────────────────────────────────────────

class TestBenchmarkSolver:

    def test_benchmark_runs(self):
        result = benchmark_solver(n_points=4)
        assert result.scipy_ms > 0
        assert result.scipy_converged

    def test_benchmark_has_correct_fields(self):
        result = benchmark_solver(n_points=4)
        assert result.n_constraints > 0
        assert result.n_free_vars == 8  # 4 points * 2 DOF each
        assert result.speedup_warm > 0
        assert isinstance(result.device, DeviceInfo)

    def test_benchmark_summary_string(self):
        result = benchmark_solver(n_points=4)
        s = result.summary()
        assert 'scipy' in s
        assert 'JAX' in s
        assert 'Speedup' in s

    @pytest.mark.gpu
    @pytest.mark.skipif(not JAX_AVAILABLE, reason="JAX not installed")
    def test_jax_also_converges_in_benchmark(self):
        result = benchmark_solver(n_points=4)
        assert result.jax_converged


# ── CuPy SDF Evaluator ───────────────────────────────────────────────────────

class TestCupySDFEvaluator:

    def sphere_sdf(self, p):
        """Sphere of radius 0.5 — works with numpy and cupy."""
        try:
            import cupy as cp
            xp = cp.get_array_module(p)
        except Exception:
            xp = np
        return xp.linalg.norm(p, axis=-1) - 0.5

    def test_numpy_fallback_runs(self):
        ev     = CupySDFEvaluator(self.sphere_sdf)
        grid   = SDFGrid(resolution=(8, 8, 8))
        result = ev._evaluate_numpy(grid)
        assert result.values.shape == (8, 8, 8)
        assert result.device == 'cpu'

    def test_numpy_sphere_values(self):
        """Origin should be inside sphere (sdf < 0), corners outside (sdf > 0)."""
        ev     = CupySDFEvaluator(self.sphere_sdf)
        grid   = SDFGrid(origin=(-1, -1, -1), extent=(2, 2, 2),
                         resolution=(16, 16, 16))
        result = ev._evaluate_numpy(grid)
        # Centre of grid (index 8,8,8 approx) should be negative
        assert result.values[8, 8, 8] < 0
        # Corners should be positive
        assert result.values[0, 0, 0] > 0

    def test_evaluate_dispatches_correctly(self):
        ev     = CupySDFEvaluator(self.sphere_sdf)
        grid   = SDFGrid(resolution=(4, 4, 4))
        result = ev.evaluate(grid)
        assert result.values.shape == (4, 4, 4)
        assert result.eval_time_ms >= 0
        expected_device = 'cuda' if CUPY_AVAILABLE else 'cpu'
        assert result.device == expected_device

    def test_eval_time_recorded(self):
        ev     = CupySDFEvaluator(self.sphere_sdf)
        result = ev.evaluate(SDFGrid(resolution=(8, 8, 8)))
        assert result.eval_time_ms >= 0

    @pytest.mark.gpu
    @pytest.mark.skipif(not CUPY_AVAILABLE, reason="CuPy not installed")
    def test_cupy_path_produces_same_values_as_numpy(self):
        ev    = CupySDFEvaluator(self.sphere_sdf)
        grid  = SDFGrid(origin=(-1,-1,-1), extent=(2,2,2), resolution=(8,8,8))
        r_np  = ev._evaluate_numpy(grid)
        r_cp  = ev._evaluate_cupy(grid)
        np.testing.assert_allclose(r_np.values, r_cp.values, rtol=1e-5)
        assert r_cp.device == 'cuda'

    @pytest.mark.gpu
    @pytest.mark.skipif(not CUPY_AVAILABLE, reason="CuPy not installed")
    @pytest.mark.timing
    def test_cupy_faster_than_numpy_large_grid(self):
        ev   = CupySDFEvaluator(self.sphere_sdf)
        grid = SDFGrid(origin=(-1,-1,-1), extent=(2,2,2), resolution=(64,64,64))

        # warmup
        ev._evaluate_cupy(grid)

        t0 = time.perf_counter()
        ev._evaluate_numpy(grid)
        numpy_ms = (time.perf_counter() - t0) * 1000

        t0 = time.perf_counter()
        ev._evaluate_cupy(grid)
        cupy_ms = (time.perf_counter() - t0) * 1000

        assert cupy_ms < numpy_ms  # GPU should be faster on 64^3 grid


# ── SDF benchmark ─────────────────────────────────────────────────────────────

class TestSDFBenchmark:

    def test_benchmark_returns_dict(self):
        result = benchmark_sdf(resolution=16)
        assert isinstance(result, dict)
        assert result['resolution'] == 16
        assert result['n_points'] == 16**3
        assert result['numpy_ms'] > 0

    def test_cupy_available_field(self):
        result = benchmark_sdf(resolution=8)
        assert result['cupy_available'] == CUPY_AVAILABLE

    @pytest.mark.gpu
    @pytest.mark.skipif(not CUPY_AVAILABLE, reason="CuPy not installed")
    def test_cupy_speedup_positive(self):
        result = benchmark_sdf(resolution=32)
        assert result['cupy_ms'] is not None
        assert result['speedup'] is not None
        assert result['speedup'] > 0


# ── SDF benchmark correctness ────────────────────────────────────────────────
#
# The QA seat's finding, 2026-09: benchmark_sdf timed both paths and never
# compared what either produced. A CuPy kernel returning the wrong field, or
# a grid with its axes transposed, would report a handsome speedup and
# nothing else. These pin the checks that now run alongside the timings.

class TestSDFBenchmarkCorrectness:

    def test_numpy_field_matches_the_analytic_sphere(self):
        """The benchmark's SDF is a sphere of radius 0.5, so the exact answer
        is |p| - 0.5 at every sample point. Checking against it validates the
        grid — origin, extent, spacing, meshgrid axis order — which is the
        part that silently yields a plausible wrong field."""
        result = benchmark_sdf(resolution=16)
        assert result['analytic_max_error'] < 1e-5

    def test_correct_flag_is_reported(self):
        result = benchmark_sdf(resolution=8)
        assert result['correct'] is True

    def test_correct_is_true_only_when_every_check_ran_clean(self):
        result = benchmark_sdf(resolution=8)
        expected = (result['analytic_max_error'] < 1e-5
                    and (result['cupy_max_error'] is None
                         or result['cupy_max_error'] < 1e-5))
        assert result['correct'] is expected

    def test_cupy_error_is_none_without_cupy(self):
        result = benchmark_sdf(resolution=8)
        if not CUPY_AVAILABLE:
            assert result['cupy_max_error'] is None

    def test_the_check_actually_catches_a_wrong_field(self):
        """A correctness check nobody has seen fail is not a check. This
        evaluates a deliberately wrong SDF — a sphere of the wrong radius —
        through the same path the benchmark uses, and confirms the analytic
        comparison rejects it."""
        from kenforma.gpu.sdf import SDFGrid
        from kenforma.gpu.sdf_cupy import CupySDFEvaluator

        grid = SDFGrid(origin=(-1.0, -1.0, -1.0), extent=(2.0, 2.0, 2.0),
                       resolution=(8, 8, 8))
        wrong = CupySDFEvaluator(lambda p: np.linalg.norm(p, axis=-1) - 0.6)
        values = wrong._evaluate_numpy(grid).values

        analytic = np.linalg.norm(grid.sample_points(), axis=-1) - 0.5
        assert float(np.max(np.abs(values - analytic))) > 1e-5

    @pytest.mark.gpu
    @pytest.mark.skipif(not CUPY_AVAILABLE, reason="CuPy not installed")
    def test_cupy_field_matches_numpy(self):
        """The check that can only run on the laptop, and the one that would
        catch a broken kernel."""
        result = benchmark_sdf(resolution=32)
        assert result['cupy_max_error'] is not None
        assert result['cupy_max_error'] < 1e-5
        assert result['correct'] is True


# ── Vectorized SketchCurve.evaluate() ────────────────────────────────────────

class TestVectorizedCurveEvaluate:

    def test_parametric_correct_output(self, units_inch, reg):
        """Parametric circle: x=cos(t), y=sin(t) → unit circle."""
        sk = Sketch(plane=SketchPlane.XY, units=units_inch, registry=reg)
        cv = sk.curve_parametric(
            x=lambda t: math.cos(t),
            y=lambda t: math.sin(t),
            t=(0, 2 * math.pi),
            n=128,
            name='circle',
        )
        pts = cv.evaluate()
        assert pts.shape == (128, 2)
        # All points should be on the unit circle in SI
        radii = np.sqrt(pts[:, 0]**2 + pts[:, 1]**2)
        # 1.0 inch in meters
        expected_r = 0.0254
        np.testing.assert_allclose(radii, expected_r, rtol=0.01)

    def test_explicit_correct_output(self, units_inch, reg):
        """Explicit parabola: y = x^2 over [-1, 1] inches."""
        sk = Sketch(plane=SketchPlane.XY, units=units_inch, registry=reg)
        cv = sk.curve_explicit(
            f=lambda x: x ** 2,
            x=(-1.0, 1.0),
            n=64,
            name='parabola',
        )
        pts = cv.evaluate()
        assert pts.shape == (64, 2)
        # x range should span [-1in, 1in] in SI
        x_min = pts[:, 0].min() / 0.0254
        x_max = pts[:, 0].max() / 0.0254
        assert abs(x_min - (-1.0)) < 0.05
        assert abs(x_max - 1.0) < 0.05

    def test_cache_preserved(self, units_inch, reg):
        """Second call to evaluate() returns cached result."""
        sk = Sketch(plane=SketchPlane.XY, units=units_inch, registry=reg)
        cv = sk.curve_parametric(
            x=lambda t: t, y=lambda t: t,
            t=(0, 1), n=32, name='line',
        )
        pts1 = cv.evaluate()
        pts2 = cv.evaluate()
        assert pts1 is pts2  # same object

    def test_invalidate_cache(self, units_inch, reg):
        """invalidate_cache() forces re-evaluation."""
        sk = Sketch(plane=SketchPlane.XY, units=units_inch, registry=reg)
        cv = sk.curve_parametric(
            x=lambda t: t, y=lambda t: t,
            t=(0, 1), n=32, name='line',
        )
        pts1 = cv.evaluate()
        cv.invalidate_cache()
        pts2 = cv.evaluate()
        assert pts1 is not pts2
        np.testing.assert_array_equal(pts1, pts2)

    @pytest.mark.timing
    def test_vectorized_faster_than_loop_large_n(self, units_inch, reg):
        """
        Vectorized evaluate should be at least as fast as the old loop.
        We test by timing — vectorized should not be significantly slower.
        """
        import time
        n = 1024

        sk  = Sketch(plane=SketchPlane.XY, units=units_inch, registry=reg)
        cv1 = sk.curve_parametric(
            x=lambda t: math.cos(t),
            y=lambda t: math.sin(t),
            t=(0, 2 * math.pi), n=n, name='cv1',
        )

        # Time vectorized
        t0  = time.perf_counter()
        pts = cv1.evaluate()
        vectorized_ms = (time.perf_counter() - t0) * 1000

        # Benchmark old loop directly
        t_arr = np.linspace(0, 2 * math.pi, n)
        t0    = time.perf_counter()
        xs    = np.array([cv1._length_to_si(math.cos(ti)) for ti in t_arr])
        ys    = np.array([cv1._length_to_si(math.sin(ti)) for ti in t_arr])
        loop_pts = np.column_stack([xs, ys])
        loop_ms  = (time.perf_counter() - t0) * 1000

        # Same answer, not just a faster one. Both results were being
        # computed and discarded, so the timing assertion below was
        # comparing two paths without ever checking they agree — a
        # vectorized path that returned garbage quickly would pass.
        assert np.allclose(pts, loop_pts), (
            'vectorized evaluate() disagrees with the element-wise loop'
        )

        # Vectorized should not be more than 5× slower than loop
        # (in practice it's usually faster or equal)
        assert vectorized_ms < loop_ms * 5, (
            f"Vectorized ({vectorized_ms:.1f}ms) much slower than "
            f"loop ({loop_ms:.1f}ms)"
        )
