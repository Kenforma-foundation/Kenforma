"""Unit tests for parametric solution-manifold warm-start predictor cache."""

from __future__ import annotations

import numpy as np
import pytest

from kenforma.solver.warmstart_basis_cache import (
    WarmstartBasisCache,
    solve_newton_with_warmstart,
)


def _nonlinear_res(x: np.ndarray, p: np.ndarray) -> np.ndarray:
    return np.array([x[0] ** 2 + x[1] - p[0], x[0] + x[1] ** 2 - p[1]], dtype=np.float64)


def _nonlinear_jac(x: np.ndarray, p: np.ndarray) -> np.ndarray:
    return np.array([[2.0 * x[0], 1.0], [1.0, 2.0 * x[1]]], dtype=np.float64)


def test_warmstart_modes_and_linear_exactness() -> None:
    cache = WarmstartBasisCache(max_entries=8)
    cache.record(np.array([0.0, 0.0]), np.array([1.0, 2.0]))
    p1 = cache.predict(np.array([1.0, 0.0]))
    assert p1.mode == "constant"
    np.testing.assert_allclose(p1.initial_guess, [1.0, 2.0])

    cache.record(np.array([1.0, 0.0]), np.array([3.0, 5.0]))
    p2 = cache.predict(np.array([2.0, 0.0]))
    assert p2.mode == "secant"
    np.testing.assert_allclose(p2.initial_guess, [5.0, 8.0], atol=1e-9)

    cache.record(np.array([0.0, 1.0]), np.array([2.0, 6.0]))
    p3 = cache.predict(np.array([2.0, 3.0]))
    assert p3.mode == "affine_lsq"
    # Exact linear map: x0 = 1 + 2*p0 + 1*p1, x1 = 2 + 3*p0 + 4*p1
    np.testing.assert_allclose(p3.initial_guess, [8.0, 20.0], atol=1e-6)


def test_warmstart_cuts_newton_drag_iterations_over_2x() -> None:
    cache = WarmstartBasisCache(max_entries=8)
    x_cold = np.array([0.1, 0.1], dtype=np.float64)
    cold_total = 0
    warm_total = 0
    for k in range(10):
        p = np.array([5.0 + 0.05 * k, 5.0 + 0.04 * k], dtype=np.float64)
        xc, it_c, mode_c = solve_newton_with_warmstart(_nonlinear_res, _nonlinear_jac, p, x_cold, None)
        xw, it_w, mode_w = solve_newton_with_warmstart(_nonlinear_res, _nonlinear_jac, p, x_cold, cache)
        np.testing.assert_allclose(xw, xc, atol=1e-7)
        assert mode_c == "cold"
        if k >= 2:
            assert mode_w in ("secant", "affine_lsq")
            cold_total += it_c
            warm_total += it_w

    assert cold_total >= 2 * warm_total


def test_warmstart_cache_validation() -> None:
    cache = WarmstartBasisCache(max_entries=4)
    with pytest.raises(ValueError):
        cache.predict(np.array([1.0]))
    with pytest.raises(ValueError):
        WarmstartBasisCache(max_entries=1)
