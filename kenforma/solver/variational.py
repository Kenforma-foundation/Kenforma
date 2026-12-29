"""
kenforma.solver.variational
============================
Variational energy formulation for the constraint system.

Converts symbolic residual expressions into a differentiable energy
function suitable for numerical optimization:

    E(x) = Σ r_i(x)² + λ * ||x - x₀||²

Two backends are supported:

  numpy  — always available, uses finite-difference gradients.
  jax    — used when JAX is importable; sp.lambdify generates JAX-native
           functions that are fully traceable by jax.grad / jax.jit.
           This gives exact gradients with no finite-difference error,
           JIT compilation for repeated solves, and GPU execution when
           a CUDA device is present.

The JAX path works by substituting jax.numpy for numpy in sp.lambdify.
Sympy's code printer emits pure arithmetic (+, *, **, sqrt, sin, cos ...)
which JAX can trace through without modification.  No numpy calls cross
the JAX trace boundary, so jax.grad sees the full computation graph.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
import sympy as sp

from kenforma.solver.config import SolverConfig

if TYPE_CHECKING:
    from kenforma.solver.variables import VariableRegistry

# ── JAX availability ──────────────────────────────────────────────────────────

def _try_import_jax():
    try:
        import jax
        import jax.numpy as jnp
        jax.config.update('jax_enable_x64', True)
        _ = jax.grad(lambda x: x**2)(1.0)
        return jax, jnp
    except (ImportError, AttributeError, RuntimeError):
        # ImportError: JAX not installed. AttributeError: older JAX without
        # config.update. RuntimeError: JAX present but no working backend
        # (e.g. CUDA mismatch). All non-fatal — we fall back to NumPy.
        return None, None

def _jax_state():
    """``(jax, jnp)``, imported on first use and cached; ``(None, None)``
    when JAX is unusable.

    Lazy on purpose, and this was the worst of the three eager sites: it
    does not merely import JAX, it evaluates ``jax.grad(...)(1.0)``, which
    fully initialises the XLA backend. XLA preallocates about 75% of
    device memory when it starts, so importing ``kenforma.solver`` seized
    most of the GPU. On a machine whose desktop session already held VRAM
    that produced pages of

        Failed to allocate 5.65GiB ... CUDA_ERROR_OUT_OF_MEMORY

    ahead of a render benchmark that never solves anything — it imports
    ``kenforma.runner`` to build a Part, and the Part path reaches here.

    Cached into the module globals under the historical names, so
    ``variational.JAX_AVAILABLE = False`` still forces the NumPy path.
    """
    if '_JAX' not in globals():
        jax_mod, jnp_mod = _try_import_jax()
        globals()['_JAX'] = jax_mod
        globals()['_JNP'] = jnp_mod
        globals()['JAX_AVAILABLE'] = jax_mod is not None
    return globals()['_JAX'], globals()['_JNP']


def _jax_available() -> bool:
    _jax_state()
    return globals()['JAX_AVAILABLE']


def __getattr__(name):
    """PEP 562: ``variational.JAX_AVAILABLE`` and friends still read,
    triggering the import on first access rather than at module import."""
    if name in ('_JAX', '_JNP', 'JAX_AVAILABLE'):
        _jax_state()
        return globals()[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


class VariationalSystem:
    """
    Variational energy system for constraint solving.

    When JAX is available, residuals are lambdified against jax.numpy so
    that jax.grad can differentiate through them exactly — no finite
    differences, no numpy crossing the trace boundary.
    """

    def __init__(
        self,
        residuals:     list[sp.Expr],
        var_reg:       'VariableRegistry',
        substitutions: dict,
        config:        SolverConfig,
    ):
        self._residuals     = residuals
        self._var_reg       = var_reg
        self._substitutions = substitutions
        self._config        = config
        self._free_syms     = [v.sym for v in var_reg.free_vars]
        self._x0            = var_reg.initial_values()

        self._residual_funcs = self._build_residual_funcs_numpy()
        self._jax_valgrad_fn = None
        self._jax_grad_fn    = None
        self._jax_residual_fn = None

    # ── numpy path ────────────────────────────────────────────────────────────

    def _build_residual_funcs_numpy(self) -> list:
        from kenforma.solver.hierarchical import _fast_subs
        fixed_subs    = self._var_reg.substitution_dict()
        combined_subs = {**fixed_subs, **self._substitutions}
        np_mods = ['numpy', {'sqrt':np.sqrt,'Abs':np.abs,'tan':np.tan,'cos':np.cos,'sin':np.sin}]

        funcs = []
        for r in self._residuals:
            r_sub = _fast_subs(r, combined_subs)
            if r_sub in (sp.Integer(0), sp.Float(0.0)):
                funcs.append(lambda *a: 0.0); continue
            if not r_sub.free_symbols:
                val = float(r_sub); funcs.append(lambda *a, v=val: v); continue
            relevant = [s for s in self._free_syms if s in r_sub.free_symbols]
            if not relevant:
                val = float(r_sub); funcs.append(lambda *a, v=val: v); continue
            idx = [self._free_syms.index(s) for s in relevant]
            try:
                fi = sp.lambdify(relevant, r_sub, modules=np_mods)
                funcs.append(self._make_wrapper(fi, idx))
            except (TypeError, SyntaxError, NameError) as _e:
                # TypeError: sympy expression contains a node lambdify can't
                # translate to numpy. SyntaxError: generated function source
                # has illegal Python. NameError: unbound symbol in modules.
                # Falling back to a zero-residual silently breaks the
                # constraint — log so the user sees it.
                import logging
                logging.getLogger('kenforma.solver').warning(
                    "Could not lambdify residual %r: %s; "
                    "constraint will be unenforced.", r_sub, _e,
                )
                funcs.append(lambda *a: 0.0)
        return funcs

    @staticmethod
    def _make_wrapper(f, indices):
        def wrapper(*all_args):
            with np.errstate(divide='ignore', invalid='ignore'):
                return float(f(*[all_args[i] for i in indices]))
        return wrapper

    # ── JAX path ─────────────────────────────────────────────────────────────

    def _build_jax_fns(self):
        """Build and JIT-compile JAX energy + grad via sp.lambdify(jnp)."""
        if not _jax_available():
            return
        jax, jnp = _jax_state()

        fixed_subs    = self._var_reg.substitution_dict()
        combined_subs = {**fixed_subs, **self._substitutions}
        free_syms     = self._free_syms

        jax_mods = [jnp, {'sqrt':jnp.sqrt,'Abs':jnp.abs,'tan':jnp.tan,
                           'cos':jnp.cos,'sin':jnp.sin,'pi':float(sp.pi)}]

        # Build list of (fn, indices) where fn is a JAX-traceable callable
        from kenforma.solver.hierarchical import _fast_subs
        terms = []
        for r in self._residuals:
            r_sub = _fast_subs(r, combined_subs)
            if r_sub in (sp.Integer(0), sp.Float(0.0)):
                continue
            if not r_sub.free_symbols:
                val = float(r_sub)
                terms.append(('const', val))
                continue
            relevant = [s for s in free_syms if s in r_sub.free_symbols]
            if not relevant:
                val = float(r_sub); terms.append(('const', val)); continue
            idx = [free_syms.index(s) for s in relevant]
            try:
                fn = sp.lambdify(relevant, r_sub, modules=jax_mods)
                terms.append(('fn', fn, idx))
            except (TypeError, SyntaxError, NameError) as _e:
                # Same failure modes as numpy lambdify above. Silently
                # dropping the term would unenforce the constraint.
                import logging
                logging.getLogger('kenforma.solver').warning(
                    "Could not lambdify residual %r (JAX): %s; "
                    "constraint will be unenforced.", r_sub, _e,
                )

        x0_jnp = jnp.array(self._x0, dtype=jnp.float64)
        reg    = float(self._config.regularization)

        def energy(x):
            E = jnp.zeros((), dtype=jnp.float64)
            for t in terms:
                if t[0] == 'const':
                    E = E + t[1] ** 2
                else:
                    _, fn, indices = t
                    r = fn(*[x[i] for i in indices])
                    E = E + r * r
            if reg > 0.0:
                d = x - x0_jnp
                E = E + reg * jnp.dot(d, d)
            return E

        def residual(x):
            parts = []
            for t in terms:
                if t[0] == 'const':
                    parts.append(t[1])
                else:
                    _, fn, indices = t
                    parts.append(fn(*[x[i] for i in indices]))
            if not parts:
                return jnp.zeros((1,), dtype=jnp.float64)
            return jnp.stack([
                jnp.reshape(jnp.asarray(p, dtype=jnp.float64), ())
                for p in parts
            ])

        self._jax_valgrad_fn = jax.jit(jax.value_and_grad(energy))
        self._jax_grad_fn    = jax.jit(jax.grad(energy))
        self._jax_residual_fn = jax.jit(residual)

    def _ensure_jax(self):
        if self._jax_valgrad_fn is None and _jax_available():
            self._build_jax_fns()

    def jax_value_and_grad(self, x: np.ndarray):
        """Exact energy + gradient via JAX autodiff. Compatible with scipy jac=True."""
        if not _jax_available():
            raise RuntimeError("JAX not available")
        self._ensure_jax()
        _, jnp = _jax_state()
        x_j = jnp.array(x, dtype=jnp.float64)
        # Shared hold. Sketch compiles overlap; they wait only while an
        # assembly warm-up owns the cache exclusively. Re-enters on the
        # warm-up's own thread.
        from kenforma.assembly.jax_cache import compilation_cache_lock
        with compilation_cache_lock():
            val, grad = self._jax_valgrad_fn(x_j)
        return float(val), np.array(grad, dtype=np.float64)

    def jax_residual_vector(self, x: np.ndarray):
        """JAX residual vector, same terms as :meth:`jax_value_and_grad`."""
        if not _jax_available():
            raise RuntimeError("JAX not available")
        self._ensure_jax()
        if self._jax_residual_fn is None:
            raise RuntimeError("JAX residual not built")
        _, jnp = _jax_state()
        from kenforma.assembly.jax_cache import compilation_cache_lock
        with compilation_cache_lock():
            r = self._jax_residual_fn(jnp.array(x, dtype=jnp.float64))
        return r

    # ── Energy and gradient ───────────────────────────────────────────────────

    def energy(self, x: np.ndarray) -> float:
        E = 0.0
        for f in self._residual_funcs:
            try:
                v = f(*x); E += float(v) ** 2
            except (ValueError, TypeError, ZeroDivisionError, FloatingPointError):
                # ValueError: math domain (sqrt of negative, etc.).
                # TypeError: f received NaN/None somehow. ZeroDivisionError:
                # explicit divide-by-zero. FloatingPointError: NaN propagated
                # through a numpy ufunc with seterr. Penalize with a large
                # but finite energy so the optimizer steers away.
                E += 1e6
        if self._config.regularization > 0:
            E += self._config.regularization * float(np.sum((x - self._x0)**2))
        return E

    def gradient(self, x: np.ndarray) -> np.ndarray:
        """Exact gradient via JAX autodiff when available, finite-diff otherwise."""
        if _jax_available():
            try:
                self._ensure_jax()
                _, jnp = _jax_state()
                from kenforma.assembly.jax_cache import compilation_cache_lock
                with compilation_cache_lock():
                    g = self._jax_grad_fn(jnp.array(x, dtype=jnp.float64))
                return np.array(g, dtype=np.float64)
            except (ValueError, TypeError, RuntimeError):
                # ValueError/TypeError: bad x type for JAX. RuntimeError:
                # JIT compile/trace failure. Fall back to finite-difference.
                pass
        eps = 1e-7; g = np.zeros_like(x); E0 = self.energy(x)
        for i in range(len(x)):
            xp = x.copy(); xp[i] += eps; g[i] = (self.energy(xp) - E0) / eps
        if self._config.regularization > 0:
            g += 2.0 * self._config.regularization * (x - self._x0)
        return g

    # ── Diagnostics ───────────────────────────────────────────────────────────

    def residual_vector(self, x: np.ndarray) -> np.ndarray:
        vals = []
        for f in self._residual_funcs:
            try:
                vals.append(float(f(*x)))
            except (ValueError, TypeError, ZeroDivisionError, FloatingPointError):
                # Same numeric failure modes as energy() above.
                vals.append(1e3)
        return np.array(vals) if vals else np.array([0.0])

    def rms_residual(self, x: np.ndarray) -> float:
        r = self.residual_vector(x)
        return float(np.sqrt(np.mean(r**2))) if len(r) > 0 else 0.0
