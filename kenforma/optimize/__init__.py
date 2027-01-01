"""Differentiable parametric SDF and inverse-design optimization (``kenforma.optimize``).

Zero eager OCC, JAX, or PyTorch imports at module load.
"""

from __future__ import annotations

from kenforma.optimize.design_loop import (
    DesignConstraint,
    DesignLoopResult,
    run_design_loop,
)
from kenforma.optimize.diff_sdf import (
    DifferentiablePart,
    make_quadrature_grid,
    resolve_backend,
    sdf_box,
    sdf_cylinder,
    sdf_intersect,
    sdf_smooth_union,
    sdf_sphere,
    sdf_subtract,
    sdf_union,
)
from kenforma.optimize.solver import (
    OptimizationResult,
    compute_gradient,
    format_cli_params,
    optimize_part,
)

__all__ = [
    'DesignConstraint',
    'DesignLoopResult',
    'DifferentiablePart',
    'OptimizationResult',
    'compute_gradient',
    'format_cli_params',
    'make_quadrature_grid',
    'optimize_part',
    'resolve_backend',
    'run_design_loop',
    'sdf_box',
    'sdf_cylinder',
    'sdf_intersect',
    'sdf_smooth_union',
    'sdf_sphere',
    'sdf_subtract',
    'sdf_union',
]
