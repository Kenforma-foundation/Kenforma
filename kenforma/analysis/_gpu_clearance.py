"""Thin assembly clearance bridge backed by GPU batched AABB+sphere clearance.

Evaluates pairwise minimum clearances and interference flags across large
assemblies (``N >= 1,000`` bodies) via ``kenforma.gpu._cuda_engineering_kernels.gpu_batch_clearance_aabb``
with automatic NumPy CPU fallback when JAX/CUDA is absent.

Zero OCC, PyQt6, or OpenGL imports at module load.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Dict, Optional, Sequence, Tuple

import numpy as np

from kenforma.gpu._cuda_engineering_kernels import gpu_batch_clearance_aabb


@dataclass(frozen=True)
class ClearanceViolation:
    """Single body-pair clearance or interference finding."""

    body_a: str
    body_b: str
    clearance_mm: float
    is_interference: bool


@dataclass(frozen=True)
class GpuAssemblyClearanceReport:
    """Summary of pairwise assembly clearance & interference analysis."""

    body_count: int
    global_min_clearance_mm: float
    interference_count: int
    violation_count: int
    min_required_clearance_mm: float
    violations: Tuple[ClearanceViolation, ...]
    backend: str
    device: str
    passed: bool

    def to_dict(self) -> Dict[str, Any]:
        return {
            "body_count": self.body_count,
            "global_min_clearance_mm": round(self.global_min_clearance_mm, 6),
            "interference_count": self.interference_count,
            "violation_count": self.violation_count,
            "min_required_clearance_mm": round(self.min_required_clearance_mm, 6),
            "violations": [asdict(v) for v in self.violations],
            "backend": self.backend,
            "device": self.device,
            "passed": self.passed,
        }


def analyze_assembly_clearance_gpu(
    body_names: Sequence[str],
    aabb_mins_mm: np.ndarray,
    aabb_maxs_mm: np.ndarray,
    *,
    min_clearance_mm: float = 0.5,
    sphere_centers_mm: Optional[np.ndarray] = None,
    sphere_radii_mm: Optional[np.ndarray] = None,
    use_gpu: bool = True,
) -> GpuAssemblyClearanceReport:
    """Compute pairwise clearances & interference violations across an assembly."""
    names = [str(n) for n in body_names]
    mins = np.asarray(aabb_mins_mm, dtype=np.float32)
    maxs = np.asarray(aabb_maxs_mm, dtype=np.float32)
    n_bodies = len(names)
    if n_bodies < 2:
        raise ValueError(f"Need at least 2 bodies for clearance analysis, got {n_bodies}")
    if mins.shape != (n_bodies, 3) or maxs.shape != (n_bodies, 3):
        raise ValueError(f"Expected AABB shapes ({n_bodies}, 3), got {mins.shape} and {maxs.shape}")

    res = gpu_batch_clearance_aabb(
        mins,
        maxs,
        centers_a=sphere_centers_mm,
        radii_a=sphere_radii_mm,
        use_gpu=use_gpu,
    )
    mat = res.clearance_matrix
    req = float(min_clearance_mm)

    # Extract unique upper-triangle pairs below min_clearance_mm
    tri_i, tri_j = np.triu_indices(n_bodies, k=1)
    pair_vals = mat[tri_i, tri_j]
    bad_mask = pair_vals < req
    bad_idx = np.nonzero(bad_mask)[0]

    violations = tuple(
        sorted(
            (
                ClearanceViolation(
                    body_a=names[int(tri_i[k])],
                    body_b=names[int(tri_j[k])],
                    clearance_mm=float(pair_vals[k]),
                    is_interference=bool(pair_vals[k] < 0.0),
                )
                for k in bad_idx
            ),
            key=lambda v: (v.clearance_mm, v.body_a, v.body_b),
        )
    )
    interferences = sum(1 for v in violations if v.is_interference)
    return GpuAssemblyClearanceReport(
        body_count=n_bodies,
        global_min_clearance_mm=res.global_min_clearance,
        interference_count=interferences,
        violation_count=len(violations),
        min_required_clearance_mm=req,
        violations=violations,
        backend=res.backend,
        device=res.device,
        passed=(len(violations) == 0),
    )
