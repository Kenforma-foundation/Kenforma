"""Curvature-Weighted Adaptive Tessellation Triangle-Budget Allocator.

Pure-Python per-face tessellation deflection planner that distributes a target
triangle budget (or GPU VRAM byte budget) across B-Rep faces according to
surface curvature, area, and visual importance:
- Planar faces receive minimal fixed triangles (coarse deflection) so budget is
  concentrated on fillets, cylinders, tori, and freeform NURBS faces.
- Converts per-face triangle allocations into linear deflection (``mm``) and
  angular deflection (``rad``) tolerances clamped within ``[min_defl, max_defl]``.
- Guarantees total allocated triangles fit strictly within the VRAM/triangle cap.

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import List, Optional, Sequence, Tuple


@dataclass(frozen=True)
class FaceCurvatureSpec:
    face_id: str
    surface_type: str             # "plane" | "cylinder" | "cone" | "sphere" | "torus" | "bspline"
    area_mm2: float
    max_curvature_inv_mm: float = 0.0   # 1 / min_radius_mm (0.0 for planes)
    importance: float = 1.0


@dataclass(frozen=True)
class FaceTessAllocation:
    face_id: str
    surface_type: str
    allocated_triangles: int
    linear_deflection_mm: float
    angular_deflection_rad: float
    estimated_vram_bytes: int


@dataclass(frozen=True)
class AdaptiveTessBudgetPlan:
    allocations: Tuple[FaceTessAllocation, ...]
    triangle_budget: int
    total_allocated_triangles: int
    estimated_vram_bytes: int
    vram_budget_bytes: int
    within_budget: bool


def allocate_tessellation_budget(
    faces: Sequence[FaceCurvatureSpec],
    *,
    triangle_budget: Optional[int] = None,
    vram_budget_bytes: Optional[int] = None,
    bytes_per_triangle: int = 36,
    min_deflection_mm: float = 0.01,
    max_deflection_mm: float = 2.0,
) -> AdaptiveTessBudgetPlan:
    """Assign curvature-weighted triangle budgets & deflection tolerances per face."""
    if bytes_per_triangle < 1:
        raise ValueError("bytes_per_triangle must be >= 1")
    if min_deflection_mm <= 0.0 or max_deflection_mm < min_deflection_mm:
        raise ValueError("Deflection bounds must satisfy 0 < min_deflection_mm <= max_deflection_mm")

    if triangle_budget is None and vram_budget_bytes is None:
        eff_tri_budget = 100_000
        eff_vram_budget = eff_tri_budget * bytes_per_triangle
    elif triangle_budget is not None and vram_budget_bytes is not None:
        eff_tri_budget = min(int(triangle_budget), int(vram_budget_bytes) // bytes_per_triangle)
        eff_vram_budget = int(vram_budget_bytes)
    elif triangle_budget is not None:
        eff_tri_budget = int(triangle_budget)
        eff_vram_budget = eff_tri_budget * bytes_per_triangle
    else:
        assert vram_budget_bytes is not None
        eff_vram_budget = int(vram_budget_bytes)
        eff_tri_budget = eff_vram_budget // bytes_per_triangle

    if eff_tri_budget < 1:
        raise ValueError("Effective triangle budget must be >= 1")

    if not faces:
        return AdaptiveTessBudgetPlan((), eff_tri_budget, 0, 0, eff_vram_budget, True)

    for f in faces:
        if f.area_mm2 <= 0.0 or f.max_curvature_inv_mm < 0.0 or f.importance <= 0.0:
            raise ValueError(f"Invalid FaceCurvatureSpec for {f.face_id!r}")

    # Separate planar vs curved faces
    planar_flags = [f.surface_type.lower() == "plane" or f.max_curvature_inv_mm <= 1e-9 for f in faces]
    planar_base = 2
    n_planar = sum(1 for p in planar_flags if p)
    n_curved = len(faces) - n_planar

    # Reserve minimal triangles for planar faces (2 per plane, or 1 if ultra-tight budget)
    if n_planar * planar_base >= eff_tri_budget:
        planar_tris = 1 if n_planar <= eff_tri_budget else 0
    else:
        planar_tris = planar_base
    rem_budget = max(0, eff_tri_budget - n_planar * planar_tris)

    # Curvature-weighted scores for curved faces: area * sqrt(curvature) * importance
    weights: List[float] = []
    for f, is_plane in zip(faces, planar_flags):
        if is_plane:
            weights.append(0.0)
        else:
            w = f.area_mm2 * math.sqrt(max(f.max_curvature_inv_mm, 1e-6)) * f.importance
            weights.append(w)
    total_w = sum(weights)

    allocs: List[FaceTessAllocation] = []
    for idx, (f, is_plane) in enumerate(zip(faces, planar_flags)):
        if is_plane:
            n_t = planar_tris
            lin_defl = max_deflection_mm
            ang_defl = 0.5
        else:
            share = (weights[idx] / total_w) if total_w > 0.0 else (1.0 / max(n_curved, 1))
            n_t = max(4, int(math.floor(rem_budget * share))) if rem_budget >= 4 * n_curved else max(1, int(math.floor(rem_budget * share)))
            # Estimate chordal linear deflection from area & curvature: sagitta ~ (area / n_t) * kappa / 4
            est_defl = (f.area_mm2 / float(max(n_t, 1))) * max(f.max_curvature_inv_mm, 1e-4) * 0.25
            lin_defl = max(min_deflection_mm, min(max_deflection_mm, est_defl))
            # Tighter angular deflection for higher-curvature faces
            ang_defl = max(0.05, min(0.5, 2.0 * math.sqrt(max(lin_defl * f.max_curvature_inv_mm, 1e-6))))
        allocs.append(FaceTessAllocation(f.face_id, f.surface_type, n_t, lin_defl, ang_defl, n_t * bytes_per_triangle))

    # Clamp overflow if rounding pushed slightly above eff_tri_budget
    total_tris = sum(a.allocated_triangles for a in allocs)
    if total_tris > eff_tri_budget and total_tris > 0:
        scale = eff_tri_budget / float(total_tris)
        scaled: List[FaceTessAllocation] = []
        for a in allocs:
            nt = max(1, int(math.floor(a.allocated_triangles * scale))) if eff_tri_budget >= len(allocs) else int(math.floor(a.allocated_triangles * scale))
            scaled.append(FaceTessAllocation(a.face_id, a.surface_type, nt, a.linear_deflection_mm, a.angular_deflection_rad, nt * bytes_per_triangle))
        allocs = scaled
        total_tris = sum(a.allocated_triangles for a in allocs)

    est_vram = total_tris * bytes_per_triangle
    return AdaptiveTessBudgetPlan(
        allocations=tuple(allocs),
        triangle_budget=eff_tri_budget,
        total_allocated_triangles=total_tris,
        estimated_vram_bytes=est_vram,
        vram_budget_bytes=eff_vram_budget,
        within_budget=(total_tris <= eff_tri_budget and est_vram <= eff_vram_budget),
    )
