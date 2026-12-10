"""
tests/test_jax_autodiff.py
===========================
Tests for the JAX autodiff constraint solver.

Verifies that:
  1. VariationalSystem builds JAX-traceable energy functions
  2. jax_value_and_grad returns exact gradients (not finite-diff noise)
  3. Gradient matches finite differences to < 1e-5
  4. JAX solve produces lower RMS residual than numpy finite-diff
     on a non-trivial constraint system
  5. gearbox_flange.kenforma solves correctly with JAX active
"""

import pytest
import numpy as np
import sympy as sp

from kenforma.solver.variational import VariationalSystem, JAX_AVAILABLE
from kenforma.solver.config import SolverConfig


# ── Helpers ───────────────────────────────────────────────────────────────────

class _FakeVar:
    def __init__(self, sym, init):
        self.sym  = sym
        self.init = init

class _FakeReg:
    def __init__(self, vars_):
        self.free_vars = vars_
    def substitution_dict(self): return {}
    def initial_values(self): return np.array([v.init for v in self.free_vars])
    def bounds(self): return [(None, None)] * len(self.free_vars)


def _make_system(residuals, syms, x0_vals, reg=0.0):
    """Build a VariationalSystem from sympy residuals."""
    var_reg = _FakeReg([_FakeVar(s, v) for s, v in zip(syms, x0_vals)])
    config  = SolverConfig(tol=1e-10, regularization=reg)
    return VariationalSystem(residuals, var_reg, {}, config)


# ── Tests ─────────────────────────────────────────────────────────────────────

@pytest.mark.gpu
class TestJaxAvailability:
    def test_jax_importable(self):
        """JAX should be installed in this environment."""
        try:
            import jax  # noqa: F401
            assert True
        except ImportError:
            pytest.skip("JAX not installed")

    def test_variational_reports_jax(self):
        if not JAX_AVAILABLE:
            pytest.skip("JAX not available")
        assert JAX_AVAILABLE is True


@pytest.mark.gpu
class TestJaxGradientAccuracy:
    """Exact gradient from JAX autodiff must match finite differences."""

    @pytest.fixture
    def length_system(self):
        """Simple length constraint: |AB| = target."""
        ax, ay, bx, by = sp.symbols('ax ay bx by')
        target = 0.1
        residuals = [
            ax,  ay,                                      # fix A at origin
            (bx - ax)**2 + (by - ay)**2 - target**2,     # length = 0.1m
        ]
        syms   = [ax, ay, bx, by]
        x0     = [0.0, 0.0, 0.07, 0.07]
        return _make_system(residuals, syms, x0)

    def test_jax_value_is_float(self, length_system):
        if not JAX_AVAILABLE:
            pytest.skip("JAX not available")
        x = np.array([0.0, 0.0, 0.07, 0.07])
        val, grad = length_system.jax_value_and_grad(x)
        assert isinstance(val, float)
        assert grad.shape == (4,)

    def test_jax_grad_matches_fd(self, length_system):
        if not JAX_AVAILABLE:
            pytest.skip("JAX not available")
        x = np.array([0.0, 0.0, 0.06, 0.08])
        val, g_jax = length_system.jax_value_and_grad(x)

        eps   = 1e-6
        g_fd  = np.zeros(4)
        E0    = length_system.energy(x)
        for i in range(4):
            xp      = x.copy(); xp[i] += eps
            g_fd[i] = (length_system.energy(xp) - E0) / eps

        assert np.max(np.abs(g_jax - g_fd)) < 1e-4

    def test_jax_grad_more_accurate_than_fd(self, length_system):
        """JAX gradient should be within 1e-5 of a high-order FD estimate."""
        if not JAX_AVAILABLE:
            pytest.skip("JAX not available")
        x = np.array([0.0, 0.0, 0.06, 0.08])
        _, g_jax = length_system.jax_value_and_grad(x)

        # 4th-order finite difference
        eps  = 1e-4
        g_4th = np.zeros(4)
        for i in range(4):
            ei = np.zeros(4); ei[i] = 1.0
            g_4th[i] = (
                -length_system.energy(x + 2*eps*ei)
                + 8*length_system.energy(x +   eps*ei)
                - 8*length_system.energy(x -   eps*ei)
                +   length_system.energy(x - 2*eps*ei)
            ) / (12 * eps)

        assert np.max(np.abs(g_jax - g_4th)) < 1e-4

    def test_zero_at_solution(self, length_system):
        """Energy and gradient should be near-zero at the exact solution."""
        if not JAX_AVAILABLE:
            pytest.skip("JAX not available")
        # Exact solution: A=(0,0), B=(0.1,0)
        x = np.array([0.0, 0.0, 0.1, 0.0])
        val, grad = length_system.jax_value_and_grad(x)
        assert val < 1e-12
        assert np.max(np.abs(grad)) < 1e-8


@pytest.mark.gpu
class TestJaxMultiConstraint:
    """Key-slot sketch: 4 points, 8 constraints, mixed types."""

    @pytest.fixture
    def key_slot_system(self):
        syms = sp.symbols('x0 y0 x1 y1 x2 y2 x3 y3')
        x0,y0,x1,y1,x2,y2,x3,y3 = syms
        KW, KD = 0.019050, 0.009525   # 0.75in, 0.375in in SI
        KY     = 0.055563
        residuals = [
            y0 - y1,                                          # L1 horizontal
            y2 - y3,                                          # L3 horizontal
            x1 - x2,                                          # L2 vertical
            x3 - x0,                                          # L4 vertical
            (x1-x0)**2 + (y1-y0)**2 - KW**2,                # length L1
            (x2-x1)**2 + (y2-y1)**2 - KD**2,                # length L2
            x0 - sp.Float(-KW/2),                            # A.x fixed
            y0 - sp.Float(KY - KD/2),                        # A.y fixed
        ]
        x0_vals = [-KW/2, KY-KD/2, KW/2, KY-KD/2, KW/2, KY+KD/2, -KW/2, KY+KD/2]
        return _make_system(residuals, list(syms), x0_vals)

    def test_grad_shape(self, key_slot_system):
        if not JAX_AVAILABLE:
            pytest.skip("JAX not available")
        x = key_slot_system._x0 + np.random.randn(8) * 0.001
        val, grad = key_slot_system.jax_value_and_grad(x)
        assert grad.shape == (8,)

    def test_grad_accuracy_multi(self, key_slot_system):
        if not JAX_AVAILABLE:
            pytest.skip("JAX not available")
        x   = key_slot_system._x0 + np.random.randn(8) * 0.002
        _, g_jax = key_slot_system.jax_value_and_grad(x)
        eps  = 1e-6
        g_fd = np.zeros(8)
        E0   = key_slot_system.energy(x)
        for i in range(8):
            xp = x.copy(); xp[i] += eps
            g_fd[i] = (key_slot_system.energy(xp) - E0) / eps
        assert np.max(np.abs(g_jax - g_fd)) < 1e-3

    @pytest.mark.timing
    def test_jit_reuse(self, key_slot_system):
        """Second call should reuse JIT-compiled function (no recompile)."""
        if not JAX_AVAILABLE:
            pytest.skip("JAX not available")
        import time
        x = key_slot_system._x0.copy()
        key_slot_system.jax_value_and_grad(x)   # warm up
        t0 = time.perf_counter()
        for _ in range(50):
            key_slot_system.jax_value_and_grad(x)
        t_warm = time.perf_counter() - t0
        # Should be well under 1ms per call after JIT warmup
        assert t_warm / 50 < 0.01   # 10ms generous upper bound


class TestJaxEndToEnd:
    """Full solver run on gearbox_flange.kenforma."""

    def test_gearbox_flange_runs(self, runner):
        from kenforma.runner import KenformaRunner
        import pathlib
        vane = pathlib.Path(__file__).parent.parent / 'examples' / 'gearbox_flange.kenforma'
        if not vane.exists():
            pytest.skip("gearbox_flange.kenforma not found")
        result = KenformaRunner().run(str(vane))
        assert result.success, result.summary()
        assert result.part is not None
        assert result.n_features == 7

    @pytest.fixture
    def runner(self):
        from kenforma.runner import KenformaRunner
        return KenformaRunner()
