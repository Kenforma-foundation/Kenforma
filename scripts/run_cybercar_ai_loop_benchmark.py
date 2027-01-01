#!/usr/bin/env python3
"""Closed-loop AI engineering benchmark runner for CyberCar or any .kenforma file.

Runs ``kenforma.optimize.run_design_loop`` (Part.param sweep + diagnostics +
optional ``sparse_se3`` assembly solve + C++20/OpenMP AABB clash check) and
prints a structured JSON summary.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from kenforma.optimize import DesignConstraint, run_design_loop

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SOURCE = REPO_ROOT / 'docs' / 'examples' / 'ai_design_loop_suspension_bracket.kenforma'


def _parse_bounds(raw_bounds: list[str]) -> dict[str, tuple[float, float]]:
    bounds: dict[str, tuple[float, float]] = {}
    for item in raw_bounds:
        name, span = item.split('=', 1)
        lo_s, hi_s = span.split(':', 1)
        bounds[name.strip()] = (float(lo_s), float(hi_s))
    return bounds


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Run Kenforma closed-loop AI design benchmark.')
    parser.add_argument('--source', type=Path, default=DEFAULT_SOURCE, help='Path to .kenforma part or assembly.')
    parser.add_argument('--objective', default='mass_kg', help='Objective metric (mass_kg, volume_mm3, clash_count).')
    parser.add_argument('--bound', action='append', default=[], help='Parameter bound KEY=LO:HI (repeatable).')
    parser.add_argument('--max-evals', type=int, default=16, help='Maximum candidate evaluations.')
    parser.add_argument('--method', default='nelder_mead', choices=['nelder_mead', 'coordinate', 'grid'])
    parser.add_argument('--workers', type=int, default=1, help='Parallel worker threads for batch evaluation.')
    parser.add_argument('--min-volume-mm3', type=float, default=None, help='Optional minimum volume constraint.')
    parser.add_argument('--out-json', type=Path, default=None, help='Optional output JSON path.')
    args = parser.parse_args(argv)

    bounds = _parse_bounds(args.bound) if args.bound else {
        'flange_thickness': (3.5, 10.0),
        'rib_height': (12.0, 30.0),
        'hole_spacing': (40.0, 65.0),
    }
    constraints = []
    if args.min_volume_mm3 is not None:
        constraints.append(
            DesignConstraint('min_volume', 'volume_mm3', kind='ge', limit=float(args.min_volume_mm3)),
        )

    res = run_design_loop(
        args.source,
        objective=args.objective,
        param_bounds=bounds,
        constraints=constraints,
        max_evals=args.max_evals,
        method=args.method,
        check_clashes=True,
        workers=args.workers,
        out_json=args.out_json,
    )
    print(json.dumps(res.as_dict(), indent=2))
    return 0 if res.feasible else 1


if __name__ == '__main__':
    raise SystemExit(main())
