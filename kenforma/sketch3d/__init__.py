"""
kenforma.sketch3d
=================
Free 3D sketch: points, lines, and through-point splines in world XYZ.

This package is a new solver dimension (3 DOF per point). It does not
import or call the 2D sketch solver. Constraints in this slice:

* coincident, fixed, distance, parallel-to-axis (X/Y/Z), length

A ``spline3d`` used as a ``Part.sweep`` ``path_feature`` is swept as
a polyline through its control points, not as an OCC spline edge.

Refusals (exact strings):

* ``sk3.line '{name}' is a zero-length line.``
* ``sk3.constrain: '{kind}' is not supported on a 3D sketch entity.``
"""

from kenforma.sketch3d._entities import (
    ZERO_LENGTH_LINE,
    Sketch3DLine,
    Sketch3DPoint,
    Sketch3DSpline,
)
from kenforma.sketch3d.constraints_3d import (
    SUPPORTED_3D_CONSTRAINTS,
    Sketch3DConstraint,
    Sketch3DConstraintSolver,
    Sketch3DSolveResult,
)
from kenforma.sketch3d._sketch import (
    PATH_BRANCHING,
    PATH_DISCONNECTED,
    PATH_NOT_CONVERGED,
    SUPPORTED_CONSTRAINTS,
    UNSUPPORTED_CONSTRAINT,
    Sketch3D,
)

__all__ = [
    'Sketch3D',
    'Sketch3DPoint',
    'Sketch3DLine',
    'Sketch3DSpline',
    'Sketch3DConstraint',
    'Sketch3DConstraintSolver',
    'Sketch3DSolveResult',
    'SUPPORTED_3D_CONSTRAINTS',
    'SUPPORTED_CONSTRAINTS',
    'UNSUPPORTED_CONSTRAINT',
    'ZERO_LENGTH_LINE',
    'PATH_NOT_CONVERGED',
    'PATH_DISCONNECTED',
    'PATH_BRANCHING',
]
