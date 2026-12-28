"""Projected Adam inverse-design optimizer for differentiable Kenforma parts.

Computes exact autograd gradients (JAX / PyTorch when requested) or central
finite differences (NumPy default), optimizes continuous design parameters
within optional box bounds, and rebuilds the exact manufacturable B-Rep ``Part``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Any, Callable, Mapping, Optional

import numpy as np

from kenforma.optimize.diff_sdf import resolve_backend


@dataclass
class OptimizationResult:
    """Result returned by :func:`optimize_part`."""

    best_params: dict[str, float]
    best_loss: float
    initial_loss: float
    history: list[float] = field(default_factory=list)
    iterations: int = 0
    converged: bool = False
    backend: str = 'numpy'
    part: Any = None
    cli_params: list[str] = field(default_factory=list)


def format_cli_params(
    params: Mapping[str, float],
    *,
    units_map: Optional[Mapping[str, str]] = None,
    precision: int = 6,
) -> list[str]:
    """Format optimized parameters as repeatable ``--param KEY=VAL`` CLI flags."""
    out: list[str] = []
    umap = units_map or {}
    for key in sorted(params):
        val = float(params[key])
        unit = umap.get(key, '')
        if unit == 'mm':
            formatted = f"{val * 1000.0:.{precision}g}mm"
        elif unit == 'in':
            formatted = f"{val / 0.0254:.{precision}g}in"
        elif unit == 'deg':
            formatted = f"{val:.{precision}g}deg"
        elif unit:
            formatted = f"{val:.{precision}g}{unit}"
        else:
            formatted = f"{val:.{precision}g}"
        out.extend(['--param', f'{key}={formatted}'])
    return out


def _project_params(
    params: dict[str, float],
    bounds: Optional[Mapping[str, tuple[Optional[float], Optional[float]]]],
) -> dict[str, float]:
    if not bounds:
        return dict(params)
    out = dict(params)
    for k, (lo, hi) in bounds.items():
        if k not in out:
            continue
        v = out[k]
        if lo is not None and v < float(lo):
            v = float(lo)
        if hi is not None and v > float(hi):
            v = float(hi)
        out[k] = v
    return out


def compute_gradient(
    objective: Callable[[Mapping[str, Any], str], Any],
    params: Mapping[str, float],
    *,
    backend: str = 'numpy',
    eps: float = 1e-5,
) -> tuple[float, dict[str, float]]:
    """Evaluate ``(loss, grad_dict)`` using autograd (JAX/Torch) or central FD."""
    keys = list(params.keys())
    if backend == 'jax':
        import jax
        import jax.numpy as jnp

        def _loss_vec(vec):
            p_map = {k: vec[i] for i, k in enumerate(keys)}
            return objective(p_map, 'jax')

        x0 = jnp.asarray([float(params[k]) for k in keys], dtype=jnp.float64)
        val, grad = jax.value_and_grad(_loss_vec)(x0)
        return float(val), {k: float(grad[i]) for i, k in enumerate(keys)}

    if backend == 'torch':
        import torch

        tensors = {
            k: torch.tensor(float(params[k]), dtype=torch.float64, requires_grad=True)
            for k in keys
        }
        loss = objective(tensors, 'torch')
        loss.backward()
        return float(loss.detach().item()), {
            k: float(tensors[k].grad.detach().item()) if tensors[k].grad is not None else 0.0
            for k in keys
        }

    # Pure NumPy central finite differences
    base = {k: float(params[k]) for k in keys}
    loss_val = float(objective(base, 'numpy'))
    grads: dict[str, float] = {}
    for k in keys:
        h = max(float(eps), abs(base[k]) * 1e-5)
        p_plus = dict(base)
        p_minus = dict(base)
        p_plus[k] = base[k] + h
        p_minus[k] = base[k] - h
        f_plus = float(objective(p_plus, 'numpy'))
        f_minus = float(objective(p_minus, 'numpy'))
        grads[k] = (f_plus - f_minus) / (2.0 * h)
    return loss_val, grads


def optimize_part(
    builder: Optional[Callable[[dict[str, float]], Any]],
    init_params: Mapping[str, float],
    objective: Callable[[Mapping[str, Any], str], Any],
    *,
    bounds: Optional[Mapping[str, tuple[Optional[float], Optional[float]]]] = None,
    backend: str = 'auto',
    max_iter: int = 60,
    lr: float = 0.05,
    tol: float = 1e-8,
    grad_eps: float = 1e-5,
    units_map: Optional[Mapping[str, str]] = None,
) -> OptimizationResult:
    """Optimize continuous design parameters via projected Adam and rebuild ``Part``."""
    if not init_params:
        raise ValueError("init_params must contain at least one parameter")
    resolved = resolve_backend(backend)
    keys = list(init_params.keys())
    cur = _project_params({k: float(v) for k, v in init_params.items()}, bounds)

    m = {k: 0.0 for k in keys}
    v = {k: 0.0 for k in keys}
    beta1, beta2, adam_eps = 0.9, 0.999, 1e-8

    initial_loss, _ = compute_gradient(objective, cur, backend=resolved, eps=grad_eps)
    best_params = dict(cur)
    best_loss = float(initial_loss)
    history = [best_loss]
    converged = False
    iters_done = 0

    for step in range(1, int(max_iter) + 1):
        iters_done = step
        loss_val, grads = compute_gradient(objective, cur, backend=resolved, eps=grad_eps)
        if math.isfinite(loss_val) and loss_val < best_loss:
            best_loss = loss_val
            best_params = dict(cur)

        g_norm = math.sqrt(sum(g * g for g in grads.values()))
        if g_norm < tol:
            converged = True
            history.append(loss_val)
            break

        nxt: dict[str, float] = {}
        for k in keys:
            g = grads[k]
            if not math.isfinite(g):
                g = 0.0
            m[k] = beta1 * m[k] + (1.0 - beta1) * g
            v[k] = beta2 * v[k] + (1.0 - beta2) * (g * g)
            m_hat = m[k] / (1.0 - beta1 ** step)
            v_hat = v[k] / (1.0 - beta2 ** step)
            nxt[k] = cur[k] - float(lr) * m_hat / (math.sqrt(v_hat) + adam_eps)

        cur = _project_params(nxt, bounds)
        new_loss = float(objective(cur, resolved))
        history.append(new_loss)
        if math.isfinite(new_loss) and new_loss < best_loss:
            best_loss = new_loss
            best_params = dict(cur)
        if abs(new_loss - loss_val) < tol and g_norm < math.sqrt(tol):
            converged = True
            break

    rebuilt_part = builder(dict(best_params)) if builder is not None else None
    return OptimizationResult(
        best_params=best_params,
        best_loss=best_loss,
        initial_loss=float(initial_loss),
        history=history,
        iterations=iters_done,
        converged=converged or (best_loss < initial_loss),
        backend=resolved,
        part=rebuilt_part,
        cli_params=format_cli_params(best_params, units_map=units_map),
    )


__all__ = [
    'OptimizationResult',
    'compute_gradient',
    'format_cli_params',
    'optimize_part',
]
