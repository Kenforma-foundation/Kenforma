"""MCP tool schema and handler for differentiable inverse-design optimization (``optimize_part``).

Wraps :mod:`kenforma.optimize` over JSON-RPC 2.0 with workspace jail enforcement.
Zero eager OCC, JAX, PyTorch, or PyQt6 imports at module load.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

OPTIMIZE_TOOL_NAMES: tuple[str, ...] = ('optimize_part',)


def optimize_tool_definitions() -> list[dict[str, Any]]:
    """Return MCP ``tools/list`` definitions for optimization tools."""
    return [{
        'name': 'optimize_part',
        'description': (
            'Run differentiable parametric SDF inverse-design optimization '
            '(target volume or solid-to-solid clearance) and return converged '
            'parameters plus ready-to-run --param KEY=VAL CLI flags.'
        ),
        'inputSchema': {
            'type': 'object',
            'properties': {
                'mode': {'type': 'string', 'enum': ['volume', 'clearance'], 'default': 'volume'},
                'path': {'type': 'string', 'description': 'Optional workspace .kenforma path.'},
                'init_params': {'type': 'object', 'description': 'Initial parameter values (mm).'},
                'target_volume_mm3': {'type': 'number', 'description': 'Target volume for mode=volume.'},
                'min_clearance_mm': {'type': 'number', 'default': 2.0},
                'bounds': {'type': 'object', 'description': 'Optional {name: [lo, hi]} bounds.'},
                'max_iter': {'type': 'integer', 'default': 35},
                'lr': {'type': 'number', 'default': 0.5},
                'backend': {'type': 'string', 'enum': ['auto', 'numpy', 'jax', 'torch'], 'default': 'auto'},
            },
        },
    }]


def _coerce_bounds(raw: Any) -> dict[str, tuple[float, float]] | None:
    if not isinstance(raw, dict) or not raw:
        return None
    out = {
        str(k): (float(v[0]), float(v[1]))
        for k, v in raw.items()
        if isinstance(v, (list, tuple)) and len(v) == 2
    }
    return out or None


def _format_result(mode: str, res: Any) -> dict[str, Any]:
    from kenforma.optimize import format_cli_params

    return {
        'ok': True,
        'mode': mode,
        'backend': res.backend,
        'best_params': {k: round(float(v), 4) for k, v in res.best_params.items()},
        'initial_loss': float(res.initial_loss),
        'final_loss': float(res.best_loss),
        'iterations': int(res.iterations),
        'converged': bool(res.converged),
        'cli_params': format_cli_params(res.best_params),
    }


def _run_volume_optimize(args: dict[str, Any], init_params: dict[str, float]) -> dict[str, Any]:
    from kenforma.optimize import DifferentiablePart, optimize_part, sdf_box

    params0 = dict(init_params) if init_params else {'lx': 20.0, 'ly': 20.0, 'lz': 20.0}
    target_vol = float(args.get('target_volume_mm3', 16000.0))
    bounds = _coerce_bounds(args.get('bounds')) or {k: (2.0, 200.0) for k in params0}
    max_iter = max(1, min(200, int(args.get('max_iter', 35))))
    lr = float(args.get('lr', 0.5))
    backend = str(args.get('backend', 'auto'))
    keys = list(params0.keys())

    def _sdf(pts: Any, p: dict[str, Any], bk: str):
        lx = p[keys[0]]
        ly = p[keys[1]] if len(keys) > 1 else lx
        lz = p[keys[2]] if len(keys) > 2 else ly
        return sdf_box(pts, (lx * 0.5, ly * 0.5, lz * 0.5), backend=bk)

    dpart = DifferentiablePart(_sdf, ((-60.0, -60.0, -60.0), (60.0, 60.0, 60.0)), resolution=16, tau=1.5)

    def _objective(p: dict[str, Any], bk: str):
        vol = dpart.volume(p, backend=bk)
        diff = (vol - target_vol) / max(target_vol, 1.0)
        return diff * diff

    res = optimize_part(None, params0, _objective, bounds=bounds, backend=backend, max_iter=max_iter, lr=lr)
    return _format_result('volume', res)


def _run_clearance_optimize(args: dict[str, Any], init_params: dict[str, float]) -> dict[str, Any]:
    from kenforma.optimize import DifferentiablePart, optimize_part, sdf_box

    params0 = dict(init_params) if init_params else {'dx': 14.0}
    key = next(iter(params0.keys()))
    min_clr = float(args.get('min_clearance_mm', 2.0))
    bounds = _coerce_bounds(args.get('bounds')) or {key: (0.0, 100.0)}
    max_iter = max(1, min(200, int(args.get('max_iter', 35))))
    lr = float(args.get('lr', 0.5))
    backend = str(args.get('backend', 'auto'))

    def _sdf_a(pts: Any, _p: dict[str, Any], bk: str):
        return sdf_box(pts, (10.0, 10.0, 10.0), backend=bk)

    def _sdf_b(pts: Any, p: dict[str, Any], bk: str):
        return sdf_box(pts, (10.0, 10.0, 10.0), center=(p[key], 0.0, 0.0), backend=bk)

    dpart_a = DifferentiablePart(_sdf_a, ((-20.0, -20.0, -20.0), (50.0, 20.0, 20.0)), resolution=16, tau=1.0)

    def _objective(p: dict[str, Any], bk: str):
        return dpart_a.clearance_loss(
            p, _sdf_b, min_clearance=min_clr, beta=1.5, overlap_weight=0.01, backend=bk,
        )

    res = optimize_part(None, params0, _objective, bounds=bounds, backend=backend, max_iter=max_iter, lr=lr)
    return _format_result('clearance', res)


def optimize_tool_dispatch(
    *,
    jail: Any,
    run_file: Callable[[Path], Any] | None = None,
) -> dict[str, Callable[[dict[str, Any]], dict[str, Any]]]:
    """Return workspace-jailed MCP handlers for ``optimize_part``."""

    def _handle_optimize_part(args: dict[str, Any]) -> dict[str, Any]:
        init_raw = args.get('init_params')
        init_params: dict[str, float] = (
            {str(k): float(v) for k, v in init_raw.items()} if isinstance(init_raw, dict) else {}
        )
        raw_path = args.get('path')
        if isinstance(raw_path, str) and raw_path.strip():
            resolved = jail.resolve(raw_path)
            if not resolved.is_file():
                return {'ok': False, 'error': f'File not found: {resolved.name}'}
            if not init_params and callable(run_file):
                res = run_file(resolved)
                part = getattr(res, 'part', None)
                bb = part.bbox_si() if (part is not None and hasattr(part, 'bbox_si')) else None
                if bb is not None and len(bb) == 2:
                    init_params = {
                        'lx': max((float(bb[1][0]) - float(bb[0][0])) * 1000.0, 2.0),
                        'ly': max((float(bb[1][1]) - float(bb[0][1])) * 1000.0, 2.0),
                        'lz': max((float(bb[1][2]) - float(bb[0][2])) * 1000.0, 2.0),
                    }
        mode = str(args.get('mode', 'volume')).strip().lower()
        return _run_clearance_optimize(args, init_params) if mode == 'clearance' else _run_volume_optimize(args, init_params)

    return {'optimize_part': _handle_optimize_part, 'kenforma_optimize_part': _handle_optimize_part}


__all__ = ['OPTIMIZE_TOOL_NAMES', 'optimize_tool_definitions', 'optimize_tool_dispatch']
