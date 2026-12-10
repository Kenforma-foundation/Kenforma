"""B-Rep Invariants v2 Audit Suite: Euler-Poincare, manifoldness, watertightness & tolerances."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class BRepInvariantAuditV2:
    """Comprehensive topological and geometric invariant report for an OCC B-Rep solid."""

    is_valid_occ: bool
    n_solids: int
    n_shells: int
    n_faces: int
    n_edges: int
    n_vertices: int
    euler_characteristic: int
    estimated_genus: int
    is_manifold: bool
    free_boundary_edge_count: int
    non_manifold_edge_count: int
    is_watertight: bool
    positive_volume: bool
    volume_mm3: float
    surface_area_mm2: float
    max_vertex_tol_mm: float
    max_edge_tol_mm: float
    max_face_tol_mm: float
    within_tolerance_budget: bool
    all_passed: bool
    issues: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "is_valid_occ": bool(self.is_valid_occ),
            "n_solids": int(self.n_solids),
            "n_shells": int(self.n_shells),
            "n_faces": int(self.n_faces),
            "n_edges": int(self.n_edges),
            "n_vertices": int(self.n_vertices),
            "euler_characteristic": int(self.euler_characteristic),
            "estimated_genus": int(self.estimated_genus),
            "is_manifold": bool(self.is_manifold),
            "free_boundary_edge_count": int(self.free_boundary_edge_count),
            "non_manifold_edge_count": int(self.non_manifold_edge_count),
            "is_watertight": bool(self.is_watertight),
            "positive_volume": bool(self.positive_volume),
            "volume_mm3": float(self.volume_mm3),
            "surface_area_mm2": float(self.surface_area_mm2),
            "max_vertex_tol_mm": float(self.max_vertex_tol_mm),
            "max_edge_tol_mm": float(self.max_edge_tol_mm),
            "max_face_tol_mm": float(self.max_face_tol_mm),
            "within_tolerance_budget": bool(self.within_tolerance_budget),
            "all_passed": bool(self.all_passed),
            "issues": list(self.issues),
        }


def compute_euler_characteristic(n_vertices: int, n_edges: int, n_faces: int) -> int:
    """Compute Euler-Poincare characteristic chi = V - E + F."""
    return int(n_vertices - n_edges + n_faces)


def estimate_genus_from_euler(chi: int, n_shells: int = 1) -> int:
    """Estimate topological genus g from chi = 2*(S - g) -> g = S - chi/2."""
    return max(0, int(round(n_shells - 0.5 * chi)))


def audit_brep_invariants_v2(
    shape: Any,
    *,
    max_tol_mm: float = 0.05,
    require_watertight: bool = True,
) -> BRepInvariantAuditV2:
    """Run full Euler-Poincare, manifoldness, watertightness & tolerance audit on an OCC shape."""
    if max_tol_mm <= 0.0:
        raise ValueError("max_tol_mm must be > 0")

    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_SHELL, TopAbs_SOLID, TopAbs_VERTEX
    from OCC.Core.TopExp import topexp
    from OCC.Core.TopoDS import topods
    from OCC.Core.TopTools import TopTools_IndexedDataMapOfShapeListOfShape, TopTools_IndexedMapOfShape

    is_valid_occ = bool(shape is not None and not shape.IsNull() and BRepCheck_Analyzer(shape).IsValid())

    v_map = TopTools_IndexedMapOfShape()
    e_map = TopTools_IndexedMapOfShape()
    f_map = TopTools_IndexedMapOfShape()
    sh_map = TopTools_IndexedMapOfShape()
    so_map = TopTools_IndexedMapOfShape()

    topexp.MapShapes(shape, TopAbs_VERTEX, v_map)
    topexp.MapShapes(shape, TopAbs_EDGE, e_map)
    topexp.MapShapes(shape, TopAbs_FACE, f_map)
    topexp.MapShapes(shape, TopAbs_SHELL, sh_map)
    topexp.MapShapes(shape, TopAbs_SOLID, so_map)

    n_v = v_map.Extent()
    n_e = e_map.Extent()
    n_f = f_map.Extent()
    n_sh = sh_map.Extent()
    n_so = so_map.Extent()

    # Edge -> Face adjacency for manifoldness & watertightness (skip degenerate edges)
    ef_map = TopTools_IndexedDataMapOfShapeListOfShape()
    topexp.MapShapesAndAncestors(shape, TopAbs_EDGE, TopAbs_FACE, ef_map)
    free_edges = 0
    non_manifold_edges = 0
    for i in range(1, ef_map.Extent() + 1):
        edge = topods.Edge(ef_map.FindKey(i))
        if BRep_Tool.Degenerated(edge):
            continue
        adj_count = ef_map.FindFromIndex(i).Extent()
        if adj_count == 1:
            free_edges += 1
        elif adj_count > 2:
            non_manifold_edges += 1

    # Tolerance audit across vertices, edges & faces
    max_v_tol = 0.0
    for i in range(1, n_v + 1):
        max_v_tol = max(max_v_tol, float(BRep_Tool.Tolerance(topods.Vertex(v_map.FindKey(i)))))
    max_e_tol = 0.0
    for i in range(1, n_e + 1):
        max_e_tol = max(max_e_tol, float(BRep_Tool.Tolerance(topods.Edge(e_map.FindKey(i)))))
    max_f_tol = 0.0
    for i in range(1, n_f + 1):
        max_f_tol = max(max_f_tol, float(BRep_Tool.Tolerance(topods.Face(f_map.FindKey(i)))))

    vp = GProp_GProps()
    brepgprop.VolumeProperties(shape, vp)
    vol_mm3 = float(vp.Mass())

    sp = GProp_GProps()
    brepgprop.SurfaceProperties(shape, sp)
    area_mm2 = float(sp.Mass())

    chi = compute_euler_characteristic(n_v, n_e, n_f)
    est_genus = estimate_genus_from_euler(chi, max(1, n_sh))
    is_manifold = non_manifold_edges == 0
    is_watertight = (free_edges == 0) and (n_so >= 1)
    positive_vol = vol_mm3 > 1e-9
    within_tol = max(max_v_tol, max_e_tol, max_f_tol) <= max_tol_mm

    issues: list[str] = []
    if not is_valid_occ:
        issues.append("BRepCheck_Analyzer reported invalid shape")
    if not is_manifold:
        issues.append(f"Detected {non_manifold_edges} non-manifold edge(s)")
    if require_watertight and not is_watertight:
        issues.append(f"Shape is not watertight (free_edges={free_edges}, solids={n_so})")
    if require_watertight and not positive_vol:
        issues.append(f"Non-positive solid volume ({vol_mm3:.6f} mm3)")
    if not within_tol:
        issues.append(
            f"Tolerance exceeds budget {max_tol_mm} mm (v={max_v_tol:.4g}, e={max_e_tol:.4g}, f={max_f_tol:.4g})"
        )

    return BRepInvariantAuditV2(
        is_valid_occ=is_valid_occ,
        n_solids=n_so,
        n_shells=n_sh,
        n_faces=n_f,
        n_edges=n_e,
        n_vertices=n_v,
        euler_characteristic=chi,
        estimated_genus=est_genus,
        is_manifold=is_manifold,
        free_boundary_edge_count=free_edges,
        non_manifold_edge_count=non_manifold_edges,
        is_watertight=is_watertight,
        positive_volume=positive_vol,
        volume_mm3=vol_mm3,
        surface_area_mm2=area_mm2,
        max_vertex_tol_mm=max_v_tol,
        max_edge_tol_mm=max_e_tol,
        max_face_tol_mm=max_f_tol,
        within_tolerance_budget=within_tol,
        all_passed=len(issues) == 0,
        issues=tuple(issues),
    )
