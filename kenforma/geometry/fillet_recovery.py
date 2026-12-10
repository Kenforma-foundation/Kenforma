"""Progressive OCC fillet/chamfer recovery: binary-search radius, chain split & blame.

Pure-Python recovery algorithms (binary-search max feasible radius, tangent-chain
partitioning, and structured blame reporting) run without OpenCASCADE. Live OCC
recovery helpers lazy-import ``pythonocc-core`` only when operating on real
``TopoDS_Shape`` solids.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Mapping, Sequence


@dataclass(frozen=True)
class FilletRecoveryAttempt:
    """Single trial evaluation performed during progressive recovery."""

    stage: str  # "FULL" | "BINARY_SEARCH" | "CHAIN_SPLIT"
    radius_mm: float
    edge_indices: tuple[int, ...]
    succeeded: bool
    detail: str = ""


@dataclass(frozen=True)
class FilletRecoveryReport:
    """Structured outcome of progressive fillet or chamfer recovery."""

    operation: str  # "fillet" | "chamfer"
    status: str  # "FULL_SUCCESS" | "REDUCED_RADIUS" | "PARTIAL_CHAIN" | "FAILED"
    requested_radius_mm: float
    achieved_radius_mm: float
    applied_edge_indices: tuple[int, ...]
    blamed_edge_indices: tuple[int, ...]
    blame_reasons: dict[int, str]
    attempts: tuple[FilletRecoveryAttempt, ...]
    shape: Any = None


def partition_tangent_chains(
    edge_indices: Sequence[int],
    adjacency: Mapping[int, Sequence[int]],
) -> tuple[tuple[int, ...], ...]:
    """Partition selected edge indices into deterministic connected tangent chains."""
    selected = set(int(i) for i in edge_indices)
    visited: set[int] = set()
    chains: list[tuple[int, ...]] = []

    for start in sorted(selected):
        if start in visited:
            continue
        chain: list[int] = []
        stack = [start]
        while stack:
            cur = stack.pop()
            if cur in visited:
                continue
            visited.add(cur)
            chain.append(cur)
            for nbr in sorted(adjacency.get(cur, ()), reverse=True):
                if nbr in selected and nbr not in visited:
                    stack.append(nbr)
        chains.append(tuple(sorted(chain)))

    return tuple(chains)


def binary_search_max_radius(
    try_radius: Callable[[float], tuple[bool, Any]],
    *,
    target_radius_mm: float,
    min_radius_mm: float = 0.05,
    max_iters: int = 8,
) -> tuple[float, Any, tuple[FilletRecoveryAttempt, ...]]:
    """Binary-search the largest feasible radius in [min_radius_mm, target_radius_mm]."""
    if target_radius_mm <= 0.0:
        raise ValueError(f"target_radius_mm must be positive, got {target_radius_mm}")
    lo_bound = min(min_radius_mm, target_radius_mm * 0.1)
    attempts: list[FilletRecoveryAttempt] = []

    ok_min, best_shape = try_radius(lo_bound)
    attempts.append(
        FilletRecoveryAttempt("BINARY_SEARCH", round(lo_bound, 6), (), ok_min, "min bound")
    )
    if not ok_min:
        return 0.0, None, tuple(attempts)

    lo = lo_bound
    hi = float(target_radius_mm)
    best_r = lo

    for _ in range(max_iters):
        mid = 0.5 * (lo + hi)
        ok_mid, cand = try_radius(mid)
        attempts.append(
            FilletRecoveryAttempt("BINARY_SEARCH", round(mid, 6), (), ok_mid)
        )
        if ok_mid:
            lo = mid
            best_r = mid
            best_shape = cand
        else:
            hi = mid

    return round(best_r, 6), best_shape, tuple(attempts)


def run_progressive_recovery(
    edge_indices: Sequence[int],
    try_apply: Callable[[Sequence[int], float], tuple[bool, Any]],
    *,
    target_radius_mm: float,
    min_radius_mm: float = 0.05,
    adjacency: Mapping[int, Sequence[int]] | None = None,
    operation: str = "fillet",
    max_iters: int = 8,
) -> FilletRecoveryReport:
    """Progressive 3-tier recovery: full -> binary-search radius -> chain split + blame."""
    edges = tuple(sorted(set(int(i) for i in edge_indices)))
    if not edges:
        raise ValueError("edge_indices must not be empty")

    attempts: list[FilletRecoveryAttempt] = []

    # Tier 1: Full requested radius on all edges
    ok_full, shape_full = try_apply(edges, target_radius_mm)
    attempts.append(
        FilletRecoveryAttempt("FULL", round(target_radius_mm, 6), edges, ok_full)
    )
    if ok_full:
        return FilletRecoveryReport(
            operation=operation,
            status="FULL_SUCCESS",
            requested_radius_mm=target_radius_mm,
            achieved_radius_mm=target_radius_mm,
            applied_edge_indices=edges,
            blamed_edge_indices=(),
            blame_reasons={},
            attempts=tuple(attempts),
            shape=shape_full,
        )

    # Tier 2: Binary search largest feasible radius across all edges
    best_r, best_shape, bs_attempts = binary_search_max_radius(
        lambda r: try_apply(edges, r),
        target_radius_mm=target_radius_mm,
        min_radius_mm=min_radius_mm,
        max_iters=max_iters,
    )
    attempts.extend(bs_attempts)
    if best_shape is not None and best_r > 0.0:
        return FilletRecoveryReport(
            operation=operation,
            status="REDUCED_RADIUS",
            requested_radius_mm=target_radius_mm,
            achieved_radius_mm=best_r,
            applied_edge_indices=edges,
            blamed_edge_indices=(),
            blame_reasons={},
            attempts=tuple(attempts),
            shape=best_shape,
        )

    # Tier 3: Partition into tangent chains (or single edges) and isolate blamed edges
    chains = (
        partition_tangent_chains(edges, adjacency)
        if adjacency is not None
        else tuple((e,) for e in edges)
    )
    feasible_edges: list[int] = []
    blamed_edges: list[int] = []
    blame_reasons: dict[int, str] = {}

    for chain in chains:
        ok_chain, _ = try_apply(chain, target_radius_mm)
        attempts.append(
            FilletRecoveryAttempt("CHAIN_SPLIT", round(target_radius_mm, 6), chain, ok_chain)
        )
        if ok_chain:
            feasible_edges.extend(chain)
        else:
            for e in chain:
                ok_e, _ = try_apply((e,), target_radius_mm)
                attempts.append(
                    FilletRecoveryAttempt("CHAIN_SPLIT", round(target_radius_mm, 6), (e,), ok_e)
                )
                if ok_e:
                    feasible_edges.append(e)
                else:
                    blamed_edges.append(e)
                    blame_reasons[e] = (
                        f"{operation} radius {target_radius_mm:.3f} mm exceeds local face/edge clearance"
                    )

    if feasible_edges:
        feasible_tuple = tuple(sorted(feasible_edges))
        ok_partial, partial_shape = try_apply(feasible_tuple, target_radius_mm)
        if ok_partial:
            return FilletRecoveryReport(
                operation=operation,
                status="PARTIAL_CHAIN",
                requested_radius_mm=target_radius_mm,
                achieved_radius_mm=target_radius_mm,
                applied_edge_indices=feasible_tuple,
                blamed_edge_indices=tuple(sorted(blamed_edges)),
                blame_reasons=blame_reasons,
                attempts=tuple(attempts),
                shape=partial_shape,
            )

    return FilletRecoveryReport(
        operation=operation,
        status="FAILED",
        requested_radius_mm=target_radius_mm,
        achieved_radius_mm=0.0,
        applied_edge_indices=(),
        blamed_edge_indices=edges,
        blame_reasons={
            e: blame_reasons.get(e, f"{operation} failed at all candidate radii")
            for e in edges
        },
        attempts=tuple(attempts),
        shape=None,
    )


def recover_occ_fillet(
    shape: Any,
    edge_indices: Sequence[int],
    target_radius_mm: float,
    *,
    min_radius_mm: float = 0.1,
    max_iters: int = 8,
) -> FilletRecoveryReport:
    """Apply progressive OCC fillet recovery on 1-based edge indices of a TopoDS_Shape."""
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepFilletAPI import BRepFilletAPI_MakeFillet
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import topexp
    from OCC.Core.TopTools import TopTools_IndexedMapOfShape
    from OCC.Core.TopoDS import topods

    edge_map = TopTools_IndexedMapOfShape()
    topexp.MapShapes(shape, TopAbs_EDGE, edge_map)

    def _try_occ(indices: Sequence[int], radius_mm: float) -> tuple[bool, Any]:
        try:
            maker = BRepFilletAPI_MakeFillet(shape)
            for idx in indices:
                if idx < 1 or idx > edge_map.Extent():
                    return False, None
                maker.Add(float(radius_mm), topods.Edge(edge_map.FindKey(idx)))
            maker.Build()
            if not maker.IsDone():
                return False, None
            out = maker.Shape()
            if not BRepCheck_Analyzer(out).IsValid():
                return False, None
            return True, out
        except Exception:
            return False, None

    return run_progressive_recovery(
        edge_indices,
        _try_occ,
        target_radius_mm=target_radius_mm,
        min_radius_mm=min_radius_mm,
        operation="fillet",
        max_iters=max_iters,
    )


__all__ = [
    "FilletRecoveryAttempt",
    "FilletRecoveryReport",
    "binary_search_max_radius",
    "partition_tangent_chains",
    "recover_occ_fillet",
    "run_progressive_recovery",
]
