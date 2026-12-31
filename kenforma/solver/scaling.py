"""
kenforma.solver.scaling
=======================
Variable and residual scales for the numeric sketch step.

Coordinates are SI metres. A squared length residual is metres
squared, a coordinate difference is metres, and an angle residual
carries a length factor from the line directions. L-BFGS, CG and
Newton stop on an absolute gradient tolerance. At millimetre and
inch scale that gradient drops through ``gtol`` while a point is
still a visible fraction of the feature away from the root — often
on the first iteration, with the geometry unmoved.

Every free length (coordinates and radii) is measured in units of
one characteristic length taken from the sketch. A curve parameter
keeps its own span, so a radian or a ``t`` in ``[0, 1]`` is not
divided by a millimetre. Each residual is measured by how far it
moves when one variable takes one characteristic step, which puts a
squared length, a linear length and an angle row on one
dimensionless scale. The optimizer then sees the same relative miss
at 1e-3 mm and at 1 m.
"""

from __future__ import annotations

import math
from weakref import WeakKeyDictionary

import numpy as np


# residual_vector substitutes exactly this for a residual that cannot
# be evaluated. A probe that lands on it is a cliff, not a scale.
# A threshold below this catches real metre-squared rows: a 20 m
# chord is already hundreds.
_SENTINEL = 1e3
_LENGTH_FLOOR_M = 1e-15
# Relative cap on |r| / L^k. A 29 % miss fails at every scale
# (#3311); a 10 mm / 10.0005 mm near-tau compromise (2.5e-5)
# still converges so entity_dof findings stay at the solved
# point. Matches the F1 unitless order.
_RELATIVE_ROW_TOL = 1e-3
# Raw |r| this far past any CAD L^k * 1e-3 cannot meet the
# metre+relative gate. Skip expand / as_poly on that row.
_RAW_REFUSE = 1e3
_CACHE_CAP = 4096
_MISSING = object()

# Identity then structural hash. Degree and length-names are
# properties of the expression, not the current values; L is
# not cached (it moves with the sketch). The hash layer is
# what keeps the 2160-case hinge sweep from re-expanding the
# same angle / length / hinge rows on every polish.
_DEGREE_BY_ID: WeakKeyDictionary = WeakKeyDictionary()
_DEGREE_BY_HASH: dict[int, int] = {}
_NAMES_BY_ID: WeakKeyDictionary = WeakKeyDictionary()
_NAMES_BY_HASH: dict[int, set[str] | None] = {}
_EVAL_BY_ID: WeakKeyDictionary = WeakKeyDictionary()
_EVAL_BY_HASH: dict = {}

# Same numpy modules VariationalSystem lambdifies with, plus
# atan2 so an angle row compiles without falling back to
# sympy.subs (the #3438 hinge_as_drawn hang).
_NP_MODULES = [
    'numpy',
    {
        'sqrt': np.sqrt,
        'Abs': np.abs,
        'abs': np.abs,
        'tan': np.tan,
        'cos': np.cos,
        'sin': np.sin,
        'atan2': np.arctan2,
    },
]


def _is_parameter(name: str) -> bool:
    """Curve parameter ``{name}_t``. Not a length."""
    return name.endswith('_t')


def _is_sketch_origin(name: str) -> bool:
    """The fixed datum ``origin`` at (0, 0). Not a feature."""
    return name == 'origin_x' or name == 'origin_y'


def _span(values: list[float]) -> float:
    """Axis-aligned extent, or 0 when the group is empty or a point."""
    if len(values) < 2:
        return 0.0
    return max(values) - min(values)


def characteristic_length(var_reg) -> float:
    """Feature extent of length variables, in metres.

    The scale is the largest span of x, of y, or of a radius — the
    size of the geometry, not its distance from the origin. A 10 mm
    rectangle drawn at x = 100 mm spans 10 mm on x; median |value|
    would take L as the 100 mm offset, every length would be
    divided by 0.1 m, and the solve would stop with
    ``converged=True`` while the corners had not moved.

    The sketch ``origin`` is a fixed datum at (0, 0). Counting it
    turns the x-span of that same rectangle into the offset. It is
    skipped; the remaining fixed and free coordinates and radii
    still set the scale, so a free point that sits at the origin
    picks up the geometry it is tied to. Curve parameters are
    skipped.

    Per-axis extent, rather than one pooled median-absolute-
    deviation, is the simple robust choice: a centred cross has
    opposite signs and many zeros (MAD collapses onto a seed
    coordinate), and a 3-4-5 seed whose two free coordinates match
    still has a 3-unit x-span.

    Zero extent (a single point, or every remaining length equal)
    falls back to the median |value|, then to 1 m — the same
    numeric problem the unscaled solver already solved.
    """
    xs: list[float] = []
    ys: list[float] = []
    others: list[float] = []
    for var in var_reg.all_vars:
        name = getattr(var, 'name', '')
        if _is_parameter(name) or _is_sketch_origin(name):
            continue
        val = float(var.value)
        if not math.isfinite(val):
            continue
        if name.endswith('_x'):
            xs.append(val)
        elif name.endswith('_y'):
            ys.append(val)
        else:
            others.append(val)
    extents = [_span(xs), _span(ys)]
    if others:
        extents.append(max(abs(v) for v in others))
        extents.append(_span(others))
    extent = max(extents)
    if extent > 0.0:
        return max(extent, _LENGTH_FLOOR_M)
    mags = [abs(v) for v in (*xs, *ys, *others) if abs(v) > 0.0]
    if not mags:
        return 1.0
    mags.sort()
    return max(mags[len(mags) // 2], _LENGTH_FLOOR_M)


def _residual_length_names(expr) -> set[str] | None:
    """Length-variable names in one residual, or None when unknown."""
    symbols = getattr(expr, 'free_symbols', None)
    if not symbols:
        return None
    names = {
        str(sym) for sym in symbols
        if not _is_parameter(str(sym))
    }
    return names or None


def _length_stems(names: set[str]) -> set[str]:
    """Entity stems in a residual name set (``P`` from ``P_x`` / ``P_r``)."""
    stems: set[str] = set()
    for name in names:
        if name.endswith('_x') or name.endswith('_y') or name.endswith('_r'):
            stems.add(name[:-2])
        else:
            stems.add(name)
    return stems


def _cache_lookup(id_cache, hash_cache, expr):
    """Identity hit, else structural hash, else ``_MISSING``."""
    try:
        found = id_cache.get(expr, _MISSING)
    except TypeError:
        found = _MISSING
    if found is not _MISSING:
        return found
    try:
        found = hash_cache.get(hash(expr), _MISSING)
    except TypeError:
        return _MISSING
    if found is not _MISSING:
        try:
            id_cache[expr] = found
        except TypeError:
            pass
    return found


def _cache_store(id_cache, hash_cache, expr, value) -> None:
    try:
        id_cache[expr] = value
    except TypeError:
        pass
    try:
        key = hash(expr)
    except TypeError:
        return
    if len(hash_cache) >= _CACHE_CAP and key not in hash_cache:
        hash_cache.pop(next(iter(hash_cache)), None)
    hash_cache[key] = value


def _cached_residual_length_names(expr) -> set[str] | None:
    """``_residual_length_names`` with the degree/L identity+hash cache."""
    found = _cache_lookup(_NAMES_BY_ID, _NAMES_BY_HASH, expr)
    if found is not _MISSING:
        return found
    names = _residual_length_names(expr)
    _cache_store(_NAMES_BY_ID, _NAMES_BY_HASH, expr, names)
    return names


def _compile_residual(expr):
    """Lambdify ``expr`` once. Returns ``(symbol_names, fn_or_const)``."""
    import sympy as sp
    symbols = getattr(expr, 'free_symbols', None)
    if not symbols:
        return None, float(expr)
    order = tuple(sorted(symbols, key=str))
    fn = sp.lambdify(order, expr, modules=_NP_MODULES)
    return tuple(str(sym) for sym in order), fn


def _numeric_residual_value(expr, var_reg) -> float:
    """Evaluate one residual at current registry values.

    Sympy rows go through a cached lambdify — no ``expr.subs``.
    Test doubles without ``free_symbols`` still use ``.subs`` so
    the unevaluable-row pin keeps raising into ``inf``.
    """
    if not hasattr(expr, 'free_symbols'):
        if hasattr(expr, 'subs'):
            subs = {var.sym: float(var.value) for var in var_reg.all_vars}
            return float(expr.subs(subs))
        return float(expr)
    found = _cache_lookup(_EVAL_BY_ID, _EVAL_BY_HASH, expr)
    if found is _MISSING:
        found = _compile_residual(expr)
        _cache_store(_EVAL_BY_ID, _EVAL_BY_HASH, expr, found)
    names, fn_or_const = found
    if names is None:
        return float(fn_or_const)
    by_name = {var.name: float(var.value) for var in var_reg.all_vars}
    args = []
    for name in names:
        if name not in by_name:
            raise TypeError(f'unbound residual symbol {name}')
        args.append(by_name[name])
    with np.errstate(divide='ignore', invalid='ignore'):
        raw = fn_or_const(*args)
    try:
        number = float(raw)
    except (TypeError, ValueError):
        array = np.asarray(raw, dtype=float).reshape(-1)
        if array.size == 0:
            raise TypeError('empty residual value') from None
        number = float(array[0])
    return number


def _metre_rel(mag: float, power: int, length: float) -> tuple[float, float]:
    """Metre-scale |r|/L^{k-1} and relative |r|/L^k (#3311)."""
    if power <= 0:
        return mag, mag
    if power > 1:
        return mag / (length ** (power - 1)), mag / (length ** power)
    return mag, mag / length


def _characteristic_length_of(var_reg, names: set[str] | None) -> float:
    """Feature extent of ``names``, or of the whole registry when None."""
    xs: list[float] = []
    ys: list[float] = []
    others: list[float] = []
    for var in var_reg.all_vars:
        name = getattr(var, 'name', '')
        if names is not None and name not in names:
            continue
        if _is_parameter(name) or _is_sketch_origin(name):
            continue
        val = float(var.value)
        if not math.isfinite(val):
            continue
        if name.endswith('_x'):
            xs.append(val)
        elif name.endswith('_y'):
            ys.append(val)
        else:
            others.append(val)
    extents = [_span(xs), _span(ys)]
    if others:
        extents.append(max(abs(v) for v in others))
        extents.append(_span(others))
    extent = max(extents)
    mags = [abs(v) for v in (*xs, *ys, *others) if abs(v) > 0.0]
    typical = 0.0
    if mags:
        mags.sort()
        typical = mags[len(mags) // 2]
    # A vertical (or horizontal) row has two nearly-equal axis
    # coordinates; that span is noise, not the feature size.
    # A lone coord at the origin has typical ~ 0 or machine
    # epsilon; |r|/L then blows up (|O_x|/|O_x| = 1). Below
    # the 1e-6 m CAD floor that is not a feature — use the
    # sketch extent instead.
    if extent > max(typical * 1e-6, _LENGTH_FLOOR_M) and extent > 1e-6:
        return max(extent, _LENGTH_FLOOR_M)
    if typical > 1e-6:
        return max(typical, _LENGTH_FLOOR_M)
    if names is not None:
        return characteristic_length(var_reg)
    return 1.0


def row_characteristic_length(expr, var_reg) -> float:
    """Characteristic length of the entities in ``expr``, in metres.

    A 1 mm length row next to a held point 1 m away must use the
    millimetre, not the frame (#3310 / KR-A). A one-entity row
    (fixed / coincident coordinate) cannot name a feature size
    and falls back to the sketch extent, as do residuals that
    lost their symbols (fixed-variable substitution).
    """
    names = _cached_residual_length_names(expr)
    if names is None or len(_length_stems(names)) < 2:
        return characteristic_length(var_reg)
    return _characteristic_length_of(var_reg, names)


def variable_scales(var_reg, n: int) -> np.ndarray:
    """Per free variable, in that variable's own unit.

    Lengths share :func:`characteristic_length`. A curve parameter
    uses its bound span when it has one, otherwise 1. ``n`` is the
    free-variable count the caller is about to optimize; a mismatch
    falls back to ones so a stand-in registry cannot divide by zero.
    """
    free = list(var_reg.free_vars)
    if len(free) != n:
        return np.ones(n, dtype=float)
    length = characteristic_length(var_reg)
    scales = np.empty(n, dtype=float)
    for i, var in enumerate(free):
        name = getattr(var, 'name', '')
        if _is_parameter(name):
            lo = getattr(var, 'lo', None)
            hi = getattr(var, 'hi', None)
            if (lo is not None and hi is not None
                    and math.isfinite(lo) and math.isfinite(hi)
                    and hi > lo):
                scales[i] = float(hi - lo)
            else:
                scales[i] = 1.0
        else:
            scales[i] = length
        if not math.isfinite(scales[i]) or scales[i] <= 0.0:
            scales[i] = 1.0
    return scales


def _eval(residual_fn, x: np.ndarray):
    """Residual vector, or None when it is non-finite."""
    try:
        r = np.atleast_1d(np.asarray(residual_fn(x), dtype=float))
    except (ValueError, TypeError, ZeroDivisionError, FloatingPointError):
        return None
    if r.ndim != 1 or not np.all(np.isfinite(r)):
        return None
    return r


def residual_scales(
    residual_fn,
    x0: np.ndarray,
    var_scales: np.ndarray,
) -> np.ndarray:
    """Characteristic size of each residual, same shape as ``r(x0)``.

    The size is the largest change produced by moving one variable one
    characteristic step (either direction). A squared length, a linear
    length and an angle row each report their own size, so mixing them
    in one sketch does not let the metres-squared row vanish under
    ``gtol``. A step that hits the penalty value used for a residual
    that cannot be evaluated is ignored; a shorter step is extrapolated
    back up to one characteristic length. A residual with no
    sensitivity keeps a tiny floor so a genuine zero stays zero and a
    nonzero constant stays visible.
    """
    x0 = np.asarray(x0, dtype=float)
    r0 = _eval(residual_fn, x0)
    if r0 is None:
        return np.ones(1, dtype=float)
    sens = np.zeros(r0.shape, dtype=float)
    for j, scale in enumerate(np.asarray(var_scales, dtype=float)):
        step = float(scale)
        if not math.isfinite(step) or step <= 0.0:
            continue
        for frac in (1.0, 1e-2):
            moved = False
            for sign in (1.0, -1.0):
                xp = x0.copy()
                xp[j] += sign * step * frac
                rp = _eval(residual_fn, xp)
                if rp is None or rp.shape != r0.shape:
                    continue
                delta = np.abs(rp - r0)
                cliff = np.isclose(rp, _SENTINEL) & ~np.isclose(r0, _SENTINEL)
                delta = np.where(cliff, 0.0, delta)
                sens = np.maximum(sens, delta / frac)
                moved = True
            if moved and frac == 1.0:
                break
    # A probe that saw nothing still has to scale a residual that is
    # already nonzero, or that row is multiplied by 1e16 and swamps
    # the sketch.
    sens = np.maximum(sens, np.abs(r0))
    return np.maximum(sens, 1e-16)


def _compute_residual_length_power(expr) -> int:
    """``residual_length_power`` without the identity/hash cache."""
    if expr is None:
        return 1
    has = getattr(expr, 'has', None)
    if callable(has):
        try:
            import sympy as sp
            if has(sp.atan2):
                return 0
        except (TypeError, ValueError):
            pass
    try:
        import sympy as sp
        expanded = sp.expand(expr)
        free = [s for s in expanded.free_symbols if not str(s).endswith('_t')]
        if not free:
            # A reducer-substituted constant lost its symbols.
            # Squared-length is the row the absolute-tol bug hides.
            return 2
        poly = expanded.as_poly(*free)
        if poly is None:
            return 1
        deg = int(poly.total_degree())
        if deg <= 0:
            return 0
        return deg
    except (AttributeError, TypeError, ValueError):
        return 1


def residual_length_power(expr) -> int:
    """Homogeneous length degree of one residual (0, 1, 2, 3 or 4).

    ``atan2`` direction rows are dimensionless (degree 0). A
    squared length is 2; ``equal_angle`` (``cross·dot``) is 4.
    Used when the Jacobian is missing — all-fixed diagnoses —
    so an absolute ``tol`` is not compared to a raw m² / m⁴
    row (#3311). Cached: expand / as_poly stay off the polish
    accept hot path after the first unique expression.
    """
    if expr is None:
        return 1
    found = _cache_lookup(_DEGREE_BY_ID, _DEGREE_BY_HASH, expr)
    if found is not _MISSING:
        return int(found)
    power = _compute_residual_length_power(expr)
    _cache_store(_DEGREE_BY_ID, _DEGREE_BY_HASH, expr, power)
    return power


def row_equilibration_weights(jac: np.ndarray, residual: np.ndarray) -> np.ndarray:
    """Per-row 1 / L^{k-1} weights from Jacobian size (#3310).

    A length row has ‖J‖ ~ 2L; an ``equal_angle`` row has ‖J‖ ~
    L³. Scaling both the Jacobian and the residual by 1 / that
    size puts mixed-unit rows on one ``lstsq`` scale so a 0.5 mm
    feature is not cut by ``rcond=1e-8``.
    """
    residual = np.asarray(residual, dtype=float).reshape(-1)
    jac = np.asarray(jac, dtype=float)
    if residual.size == 0:
        return residual
    if jac.ndim != 2 or jac.shape[0] != residual.size or jac.shape[1] == 0:
        mag = np.abs(residual)
    else:
        mag = np.maximum(np.max(np.abs(jac), axis=1), np.abs(residual))
    return 1.0 / np.maximum(mag, 1e-16)


def symbolic_row_errors(residuals, var_reg) -> tuple[float, float]:
    """Max metre-scale error and max |r| / L^k at current values.

    Each row uses the characteristic length of the entities in
    that residual, not the whole-sketch extent, so a 1 mm miss
    next to a 1 m datum is still a miss (#3310). Reduction
    substitutes held points and leaves numeric constants whose
    degree is lost; the pre-reduction rows keep L^k. Metre-scale
    is |r| / L^{k-1} (the ``_row_scale`` unit); relative is
    |r| / L^k.

    Values are numeric (cached lambdify). Degree and per-row
    length names are cached. A raw |r| above ``_RAW_REFUSE``
    is a miss without expand / as_poly.
    """
    if not residuals:
        return 0.0, 0.0
    worst_metre = 0.0
    worst_rel = 0.0
    for expr in residuals:
        if expr is None:
            return float('inf'), float('inf')
        try:
            number = _numeric_residual_value(expr, var_reg)
        except (TypeError, ValueError, ZeroDivisionError, FloatingPointError,
                NameError, SyntaxError, OverflowError):
            return float('inf'), float('inf')
        if not math.isfinite(number):
            return float('inf'), float('inf')
        mag = abs(number)
        if mag > _RAW_REFUSE:
            worst_metre = max(worst_metre, mag)
            worst_rel = max(worst_rel, mag)
            continue
        power = residual_length_power(expr)
        L = max(float(row_characteristic_length(expr, var_reg)), _LENGTH_FLOOR_M)
        metre, rel = _metre_rel(mag, power, L)
        worst_metre = max(worst_metre, metre)
        worst_rel = max(worst_rel, rel)
    return float(worst_metre), float(worst_rel)


def symbolic_meets_tol(residuals, var_reg, tol: float) -> bool:
    """True when metre-scale rows are under ``tol`` and |r|/L^k < 1e-3.

    ``tol`` is applied to the metre-scaled row (absolute, so a
    0.7 mm miss on a 1 mm arm is refused). L is per-row. The
    relative cap keeps the 29 % miss refused at 1e-3 / 1 / 1e3;
    a 1e-4 relative miss is not scale-invariant because the
    1e-6 m floor is absolute (#3311).
    """
    metre, rel = symbolic_row_errors(residuals, var_reg)
    return metre < float(tol) and rel < _RELATIVE_ROW_TOL


class ScaledObjective:
    """Dimensionless energy in ``y``, with ``x = x_ref + y * scales`` in SI.

    ``y`` is a displacement in characteristic lengths from the seed
    ``x_ref``. A 10 mm feature at x = 100 m then starts at ``y = 0``
    rather than ``y = 1e4``, so the trust region walks the miss
    instead of treating a 0.1-feature step as a 1e-5 relative move.
    ``energy`` and ``gradient`` are what the numeric solver minimizes.
    ``residual_hat`` is the dimensionless residual vector a trust-region
    polish drives to zero. The unscaled RMS the rest of the solver
    reports is still :meth:`VariationalSystem.rms_residual`.
    """

    def __init__(self, system, x0: np.ndarray):
        self.system = system
        self.x_ref = np.asarray(x0, dtype=float)
        self.scales = variable_scales(system._var_reg, len(x0))
        rho = residual_scales(system.residual_vector, x0, self.scales)
        # A probe that collapsed (no free variables in a residual) must
        # not broadcast a length-1 scale across a longer residual.
        r0 = _eval(system.residual_vector, np.asarray(x0, dtype=float))
        if r0 is None or rho.shape != r0.shape:
            rho = np.ones(0 if r0 is None else r0.shape, dtype=float)
            if r0 is not None:
                rho = np.ones(r0.shape, dtype=float)
        self.rho = rho
        self.weights = 1.0 / self.rho
        self.reg = float(system._config.regularization)

    def to_x(self, y: np.ndarray) -> np.ndarray:
        return self.x_ref + np.asarray(y, dtype=float) * self.scales

    def to_y(self, x: np.ndarray) -> np.ndarray:
        return (np.asarray(x, dtype=float) - self.x_ref) / self.scales

    def residual_hat(self, y: np.ndarray) -> np.ndarray:
        return self.system.residual_vector(self.to_x(y)) * self.weights

    def energy(self, y: np.ndarray) -> float:
        r = self.residual_hat(y)
        e = float(np.dot(r, r))
        if self.reg > 0.0:
            d = self.to_x(y) - self.x_ref
            e += self.reg * float(np.dot(d, d))
        return e

    def jacobian(self, y: np.ndarray) -> np.ndarray:
        """∂r̂/∂y — exact analytic when available, else forward differences."""
        y = np.asarray(y, dtype=float)
        analytic_fn = getattr(self.system, 'analytic_residuals_and_jacobian', None)
        if callable(analytic_fn):
            _r, jac_x = analytic_fn(self.to_x(y))
            if jac_x.shape == (self.weights.size, y.size) and np.isfinite(jac_x).all():
                return (jac_x * self.scales[None, :]) * self.weights[:, None]
        r0 = self.residual_hat(y)
        eps = 1e-7
        jac = np.zeros((r0.size, y.size), dtype=float)
        for i in range(y.size):
            yp = y.copy()
            yp[i] += eps
            jac[:, i] = (self.residual_hat(yp) - r0) / eps
        return jac

    def gradient(self, y: np.ndarray) -> np.ndarray:
        """Gradient of :meth:`energy`. Gauss-Newton on the scaled residual
        plus the same Tikhonov term ``energy`` adds in SI.
        """
        y = np.asarray(y, dtype=float)
        r = self.residual_hat(y)
        g = 2.0 * self.jacobian(y).T @ r
        if self.reg > 0.0:
            g = g + 2.0 * self.reg * (self.to_x(y) - self.x_ref) * self.scales
        return g

    def scaled_bounds(self) -> list[tuple]:
        raw = self.system._var_reg.bounds()
        out = []
        for (lo, hi), scale, x_ref in zip(raw, self.scales, self.x_ref):
            out.append((
                None if lo is None else (float(lo) - x_ref) / scale,
                None if hi is None else (float(hi) - x_ref) / scale,
            ))
        return out

    def jax_value_and_grad(self, y: np.ndarray):
        """Scaled energy + ∂E/∂y via JAX autodiff. Same ``(val, grad)`` as scipy ``jac=True``."""
        from kenforma.solver.variational import _jax_available, _jax_state
        if not _jax_available():
            raise RuntimeError("JAX not available")
        self.system._ensure_jax()
        residual_fn = getattr(self.system, '_jax_residual_fn', None)
        if residual_fn is None:
            raise RuntimeError("JAX residual not built")
        jax, jnp = _jax_state()
        scales = jnp.asarray(self.scales, dtype=jnp.float64)
        x_ref = jnp.asarray(self.x_ref, dtype=jnp.float64)
        weights = jnp.asarray(self.weights, dtype=jnp.float64)
        reg = self.reg

        def energy(y_):
            x = x_ref + y_ * scales
            r = residual_fn(x)
            w = weights if r.shape == weights.shape else jnp.ones_like(r)
            rhat = r * w
            e = jnp.dot(rhat, rhat)
            if reg > 0.0:
                d = x - x_ref
                e = e + reg * jnp.dot(d, d)
            return e

        from kenforma.assembly.jax_cache import compilation_cache_lock
        with compilation_cache_lock():
            val, grad = jax.value_and_grad(energy)(
                jnp.asarray(y, dtype=jnp.float64),
            )
        return float(val), np.array(grad, dtype=np.float64)
