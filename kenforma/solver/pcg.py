"""
kenforma.solver.pcg
===================
Preconditioned Conjugate Gradient solver for the variational system.

CPU implementation uses scipy optimizers (L-BFGS-B, CG, Newton-CG).
When JAX is available with a GPU device, this module automatically
delegates to the JAX backend — the interface is identical.

Backend selection (automatic, in priority order):
    1. JAX + GPU   — if jax installed and cuda device found
    2. JAX + CPU   — if jax installed but no GPU
    3. scipy       — always available fallback

JAX advantages over scipy:
    - JIT compilation: first call slow, subsequent calls 10-100× faster
    - Autodiff gradient: exact gradient instead of finite differences
    - GPU execution: constraint solving on CUDA cores
    - vmap: batch-solve multiple independent sketches in parallel

GPU upgrade path
----------------
Replace the scipy.optimize.minimize call with:
    jax.scipy.optimize.minimize(energy, x0, method='BFGS')
    or
    custom JAX + cuSPARSE PCG with autodiff gradient
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
from scipy.optimize import minimize

from kenforma.solver.config import SolverConfig, SolveMethod
from kenforma.solver.scaling import ScaledObjective

if TYPE_CHECKING:
    from kenforma.solver.variational import VariationalSystem


# ── JAX backend detection ─────────────────────────────────────────────────────

def _detect_jax() -> tuple[bool, bool, str]:
    """
    Detect JAX availability and GPU presence.

    Returns
    -------
    (jax_available, gpu_available, device_str)
    """
    try:
        import jax
        import jax.numpy as jnp  # noqa: F401
        devices = jax.devices()
        gpu_devices = [d for d in devices if d.platform == 'gpu']
        if gpu_devices:
            return True, True, str(gpu_devices[0])
        return True, False, str(devices[0])
    except (ImportError, AttributeError, RuntimeError):
        # Same JAX-optional failure modes as elsewhere.
        return False, False, 'scipy'


def _jax_state() -> tuple:
    """``(available, gpu, device)``, detected on first use and cached.

    Lazy for the same reason as kenforma/assembly/solver.py: ``jax.devices()``
    initialises XLA, which preallocates ~75% of device memory by default.
    ``kenforma.solver`` is imported transitively by anything that builds a
    Part, including a render benchmark that never solves anything.

    Cached into the module globals under the historical names, so
    ``pcg.JAX_AVAILABLE = False`` still forces the scipy path.
    """
    if 'JAX_AVAILABLE' not in globals():
        avail, gpu, device = _detect_jax()
        globals()['JAX_AVAILABLE'] = avail
        globals()['JAX_GPU']       = gpu
        globals()['JAX_DEVICE']    = device
    return (globals()['JAX_AVAILABLE'],
            globals()['JAX_GPU'],
            globals()['JAX_DEVICE'])


def __getattr__(name):
    """PEP 562: ``pcg.JAX_AVAILABLE`` still reads, detecting on first access."""
    if name in ('JAX_AVAILABLE', 'JAX_GPU', 'JAX_DEVICE'):
        _jax_state()
        return globals()[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


class PCGSolver:
    """
    Preconditioned Conjugate Gradient solver for the variational system.

    Automatically uses JAX (GPU or CPU) when available, falls back to
    scipy L-BFGS-B otherwise. The solve() interface is identical in all cases.

    Backend priority:
        1. JAX + GPU  (fastest — JIT + CUDA autodiff)
        2. JAX + CPU  (JIT compilation still helps for repeated solves)
        3. scipy      (always available, no compilation overhead)

    Parameters
    ----------
    system : VariationalSystem
        The energy function and gradient to minimize.
    config : SolverConfig
        Solver configuration (method, tolerance, max iterations).
    """

    def __init__(self, system: 'VariationalSystem', config: SolverConfig):
        self._system = system
        self._config = config
        self._jax_energy_jit = None   # lazily compiled on first solve

    def solve(
        self,
        x0: np.ndarray,
    ) -> tuple[np.ndarray, list[float], int]:
        """
        Run the optimization.

        Parameters
        ----------
        x0 : np.ndarray
            Initial free variable values (SI).

        Returns
        -------
        x_sol : np.ndarray
            Optimized free variable values.
        history : list[float]
            RMS residual at each iteration.
        n_iter : int
            Number of iterations performed.
        """
        # Lengths are SI metres. An absolute gtol on the unscaled
        # sum of squares stops at mm and inch scale with the gradient
        # already under 1e-6 and the point unmoved. Both the scipy
        # path and the JAX path take the step in dimensionless
        # variables; see kenforma.solver.scaling.
        if (
            self._config.method in (SolveMethod.AUTO, SolveMethod.LBFGS)
            and not hasattr(self._system, 'analytic_residuals_and_jacobian')
            and _jax_state()[0]
        ):
            try:
                return self._solve_jax(x0)
            except (ValueError, TypeError, RuntimeError) as _e:
                # ValueError/TypeError: bad x0 type or shape for JAX.
                # RuntimeError: JIT compile or device failure. Fall through
                # to scipy; log so JAX-path regressions don't go silent.
                import logging
                logging.getLogger('kenforma.solver').info(
                    "JAX PCG path failed: %s; falling back to scipy.", _e,
                )
        return self._solve_scaled(x0)

    def _solve_jax(
        self,
        x0: np.ndarray,
    ) -> tuple[np.ndarray, list[float], int]:
        """JAX-backed L-BFGS-B on the same scaled energy as the CPU path.

        Uses :meth:`ScaledObjective.jax_value_and_grad`: ``y`` is a
        displacement in characteristic lengths, each residual is
        weighed by ``1/rho``, and JAX autodiffs that dimensionless
        energy. The trust-region and near-null polish after L-BFGS
        are the same finish as :meth:`_solve_scaled`.
        """
        objective = ScaledObjective(self._system, x0)
        y0 = objective.to_y(x0)
        n_vars = len(y0)
        history: list[float] = []

        def scipy_fn(y_np):
            val, grad = objective.jax_value_and_grad(y_np)
            history.append(float(np.sqrt(val / max(n_vars, 1))))
            return val, grad

        bounds = objective.scaled_bounds()
        has_bounds = any(b != (None, None) for b in bounds)

        result = minimize(
            fun     = scipy_fn,
            x0      = y0,
            jac     = True,
            method  = 'L-BFGS-B',
            bounds  = bounds if has_bounds else None,
            options = {
                'maxiter': self._config.max_iter,
                'ftol':    1e-16,
                'gtol':    1e-12,
            },
        )
        y = np.asarray(result.x, dtype=float)
        x = objective.to_x(y)
        lo = np.array([
            -np.inf if b[0] is None else b[0] for b in bounds
        ], dtype=float)
        hi = np.array([
            np.inf if b[1] is None else b[1] for b in bounds
        ], dtype=float)
        y = np.minimum(np.maximum(y, lo), hi)
        x, y = self._trust_polish(objective, y, x, lo, hi, has_bounds)
        x = self._degenerate_polish(objective, y, x, lo, hi, has_bounds)
        rms = self._system.rms_residual(x)
        if len(history) == 0 or history[-1] != rms:
            history.append(rms)
        return x, history, len(history)

    def _solve_scaled(
        self,
        x0: np.ndarray,
    ) -> tuple[np.ndarray, list[float], int]:
        """Minimize the dimensionless energy, then polish with a trust region.

        ``x = x_ref + y * scales`` puts every length in units of the
        sketch's characteristic length. Residuals are divided by the
        change one such step produces, so a squared length and a
        linear axis row pull with the same weight. L-BFGS / CG /
        Newton run in ``y``.
        A trust-region polish on the same dimensionless residual runs
        when that residual is still above a relative floor — the
        absolute ``gtol`` on the old metres-squared energy is what
        stopped a millimetre sketch on iteration 0.

        :meth:`_solve_jax` minimises this same scaled energy when
        JAX is available. :meth:`VariationalSystem.jax_value_and_grad`
        is unchanged for callers that want the unscaled energy.
        """
        from scipy.optimize import least_squares

        objective = ScaledObjective(self._system, x0)
        y0 = objective.to_y(x0)
        method = self._resolve_method(x0)
        bounds = objective.scaled_bounds()
        has_bounds = any(b != (None, None) for b in bounds)
        if has_bounds and method != 'L-BFGS-B':
            method = 'L-BFGS-B'

        history: list[float] = []
        n_iter = [0]

        def callback(yk):
            n_iter[0] += 1
            rms = self._system.rms_residual(objective.to_x(yk))
            history.append(rms)
            if self._config.verbose:
                print(f"  iter {n_iter[0]:4d}: rms = {rms:.3e}")

        result = minimize(
            fun      = objective.energy,
            x0       = y0,
            jac      = objective.gradient,
            method   = method,
            bounds   = bounds if has_bounds else None,
            callback = callback,
            options  = self._build_options(method),
        )
        y = np.asarray(result.x, dtype=float)
        x = objective.to_x(y)

        # Relative floor on the dimensionless residual. An unscaled RMS
        # under tol can still be a tenth of a millimetre when the row
        # is metres squared.
        lo = np.array([
            -np.inf if b[0] is None else b[0] for b in bounds
        ], dtype=float)
        hi = np.array([
            np.inf if b[1] is None else b[1] for b in bounds
        ], dtype=float)
        y = np.minimum(np.maximum(y, lo), hi)
        x, y = self._trust_polish(objective, y, x, lo, hi, has_bounds)
        x = self._degenerate_polish(objective, y, x, lo, hi, has_bounds)
        rms = self._system.rms_residual(x)
        if len(history) == 0 or history[-1] != rms:
            history.append(rms)
        return x, history, n_iter[0]

    def _trust_polish(self, objective, y, x, lo, hi, has_bounds):
        """Trust-region on the dimensionless residual.

        Returns ``(x, y)``. Iteration counts stay with the minimizer
        above: ``njev`` from this polish is not added, because a
        warm start that skips the polish would then look slower than
        the cold start it resumed.
        """
        from scipy.optimize import least_squares

        r_hat = objective.residual_hat(y)
        scaled_rms = float(np.sqrt(np.mean(r_hat ** 2))) if r_hat.size else 0.0
        if scaled_rms <= 1e-10:
            return x, y
        kwargs = {'bounds': (lo, hi)} if has_bounds else {}
        polished = least_squares(
            objective.residual_hat,
            y,
            method  = 'trf',
            xtol    = 1e-12,
            ftol    = 1e-12,
            gtol    = 1e-12,
            max_nfev = max(self._config.max_iter, 1) * (y.size + 1),
            **kwargs,
        )
        y_pol = np.asarray(polished.x, dtype=float)
        x_pol = objective.to_x(y_pol)
        if self._system.rms_residual(x_pol) <= self._system.rms_residual(x):
            return x_pol, y_pol
        return x, y

    def _degenerate_polish(self, objective, y, x, lo, hi, has_bounds):
        """Step along a near-null direction, then re-solve.

        Where two squared lengths are tangent — a chord of twice the
        orbit, the antipode — both rows have the same gradient. The
        tangential miss is second order in the residual and third
        order in the gradient, so L-BFGS and TRF stop on ``gtol``
        with the point still microns off a millimetre feature.
        Moving along the smallest right singular vector and solving
        again lets the well-conditioned directions cancel the radial
        error that straight step picks up.

        A step is kept only when the unscaled RMS falls by ten. An
        under-constrained sketch whose residual is already at
        roundoff does not wander its real null space, and a
        full-rank sketch never enters.
        """
        from scipy.optimize import least_squares

        r_hat = objective.residual_hat(y)
        if r_hat.size == 0:
            return x
        scaled_rms = float(np.sqrt(np.mean(r_hat ** 2)))
        # A tangency can sit under 1e-12 here while the point is still
        # a few times 1e-7 radii off: the squared residual is the
        # square of that miss. Only an exact zero skips the SVD.
        if scaled_rms <= 1e-18:
            return x
        jac = objective.jacobian(y)
        if jac.size == 0 or jac.shape[1] == 0:
            return x
        try:
            singular = np.linalg.svd(jac, compute_uv=False)
        except np.linalg.LinAlgError:
            return x
        if singular.size == 0 or singular[0] <= 0.0:
            return x
        # Full rank: the trust region already had a direction to walk.
        if singular[-1] > 1e-3 * singular[0]:
            return x
        try:
            _, singular, vt = np.linalg.svd(jac, full_matrices=False)
        except np.linalg.LinAlgError:
            return x
        if singular.size == 0 or singular[-1] > 1e-3 * singular[0]:
            return x
        direction = np.array(vt[-1], dtype=float, copy=True)
        pivot = int(np.argmax(np.abs(direction)))
        sign = float(np.sign(direction[pivot])) or 1.0
        direction *= sign

        kwargs = {'bounds': (lo, hi)} if has_bounds else {}
        current = self._system.rms_residual(x)
        best_x = x
        best_rms = current
        steps = (
            1e-3, -1e-3, 3e-4, -3e-4, 1e-4, -1e-4,
            3e-3, -3e-3, 1e-2, -1e-2, 3e-2, -3e-2,
            1e-5, -1e-5,
        )
        for step in steps:
            y0 = np.minimum(np.maximum(y + step * direction, lo), hi)
            try:
                polished = least_squares(
                    objective.residual_hat,
                    y0,
                    method   = 'trf',
                    xtol     = 1e-14,
                    ftol     = 1e-14,
                    gtol     = 1e-14,
                    max_nfev = 20 * (y.size + 1),
                    **kwargs,
                )
            except (ValueError, np.linalg.LinAlgError):
                continue
            x_try = objective.to_x(np.asarray(polished.x, dtype=float))
            rms = self._system.rms_residual(x_try)
            if rms < best_rms:
                best_rms = rms
                best_x = x_try
            if best_rms < current * 1e-3:
                break
        if best_rms < current * 0.1:
            return best_x
        return x

    def _resolve_method(self, x0: np.ndarray) -> str:
        """Map SolveMethod enum to scipy method string."""
        method = self._config.method
        if method == SolveMethod.AUTO:
            # Heuristic: use L-BFGS-B for all sizes (robust default)
            return 'L-BFGS-B'
        return {
            SolveMethod.PCG:    'CG',
            SolveMethod.LBFGS:  'L-BFGS-B',
            SolveMethod.NEWTON: 'Newton-CG',
        }.get(method, 'L-BFGS-B')

    def _build_options(self, method: str) -> dict:
        """Tolerances for the dimensionless energy, not for metres.

        ``SolverConfig.tol`` remains the unscaled RMS gate in
        :meth:`ConstraintSolver._polish`. The options here are on
        ``y`` and on the scaled energy, where a step of ``1e-12`` is
        1e-12 characteristic lengths. Using ``tol`` itself as ``gtol``
        is what returned in one iteration at inch and millimetre scale.
        """
        base = {'maxiter': self._config.max_iter}
        if method == 'L-BFGS-B':
            base['ftol'] = 1e-16
            base['gtol'] = 1e-12
        elif method == 'CG':
            base['gtol'] = 1e-12
        elif method == 'Newton-CG':
            base['xtol'] = 1e-12
        return base
