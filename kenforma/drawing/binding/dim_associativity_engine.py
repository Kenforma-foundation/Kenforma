"""Associative drawing dimension re-attachment engine across Rev A -> Rev B edits.

Verifies that linear, radial, and angular drawing dimensions survive model
revisions via 3-tier resolution:
1. Exact semantic entity ID survival.
2. TNP lineage map propagation (face/edge split or rename).
3. Geometric signature proximity fallback (anchor + direction/normal + kind).
Recomputes updated nominal values and flags unresolvable dimensions as DANGLING.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Mapping, Sequence

Vec3 = tuple[float, float, float]


def _dist3d(a: Vec3, b: Vec3) -> float:
    return math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)


def _dot(a: Vec3, b: Vec3) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _unit(v: Vec3) -> Vec3:
    n = math.sqrt(_dot(v, v))
    if n <= 1e-12:
        return (0.0, 0.0, 0.0)
    return (v[0] / n, v[1] / n, v[2] / n)


@dataclass(frozen=True)
class DrawingEntitySnapshot:
    """Projected geometric entity that a drawing dimension can attach to."""

    entity_id: str
    kind: str  # "plane" | "edge" | "circle"
    anchor_mm: Vec3
    direction: Vec3 = (0.0, 0.0, 1.0)
    radius_mm: float | None = None


@dataclass(frozen=True)
class AssociativeDimension:
    """Drawing dimension bound to one (radial) or two (linear/angular) entities."""

    dim_id: str
    dim_kind: str  # "linear" | "radial" | "angular"
    ref_entities: tuple[str, ...]
    nominal_value: float


@dataclass(frozen=True)
class ReattachmentOutcome:
    """Outcome of re-attaching one drawing dimension on Rev B geometry."""

    dim_id: str
    dim_kind: str
    status: str  # "ATTACHED_EXACT" | "REATTACHED_LINEAGE" | "REATTACHED_GEOMETRIC" | "DANGLING"
    resolved_entities: tuple[str, ...]
    old_value: float
    new_value: float | None
    value_delta: float | None
    detail: str


@dataclass(frozen=True)
class AssociativityReport:
    """Summary of drawing dimension associativity across Rev A -> Rev B."""

    total_dims: int
    attached_count: int
    dangling_count: int
    survival_rate_pct: float
    outcomes: tuple[ReattachmentOutcome, ...]

    @property
    def all_survived(self) -> bool:
        return self.dangling_count == 0


def _measure_dimension(
    dim_kind: str,
    entities: Sequence[DrawingEntitySnapshot],
) -> float | None:
    if dim_kind == "radial":
        if len(entities) != 1 or entities[0].radius_mm is None:
            return None
        return float(entities[0].radius_mm)

    if len(entities) != 2:
        return None
    e0, e1 = entities[0], entities[1]
    if dim_kind == "linear":
        # Distance between parallel planes or anchor-to-anchor distance
        if e0.kind == "plane" and e1.kind == "plane":
            n0 = _unit(e0.direction)
            diff = (
                e1.anchor_mm[0] - e0.anchor_mm[0],
                e1.anchor_mm[1] - e0.anchor_mm[1],
                e1.anchor_mm[2] - e0.anchor_mm[2],
            )
            return abs(_dot(diff, n0))
        return _dist3d(e0.anchor_mm, e1.anchor_mm)

    if dim_kind == "angular":
        u0 = _unit(e0.direction)
        u1 = _unit(e1.direction)
        cos_a = max(-1.0, min(1.0, abs(_dot(u0, u1))))
        return math.degrees(math.acos(cos_a))

    return None


def _resolve_single_entity(
    ref_id: str,
    rev_a_map: Mapping[str, DrawingEntitySnapshot],
    rev_b_map: Mapping[str, DrawingEntitySnapshot],
    lineage_map: Mapping[str, Sequence[str]],
    pos_tol_mm: float,
) -> tuple[DrawingEntitySnapshot | None, str]:
    # Tier 1: Exact semantic ID
    if ref_id in rev_b_map:
        return rev_b_map[ref_id], "ATTACHED_EXACT"

    # Tier 2: TNP lineage map propagation
    for cand_id in lineage_map.get(ref_id, ()):
        if cand_id in rev_b_map:
            return rev_b_map[cand_id], "REATTACHED_LINEAGE"

    # Tier 3: Geometric proximity fallback
    old = rev_a_map.get(ref_id)
    if old is None:
        return None, "DANGLING"

    old_dir = _unit(old.direction)
    best: DrawingEntitySnapshot | None = None
    best_dist = float("inf")
    for cand in rev_b_map.values():
        if cand.kind != old.kind:
            continue
        dist = _dist3d(old.anchor_mm, cand.anchor_mm)
        if dist > pos_tol_mm:
            continue
        # Direction alignment check for planes/edges
        if old.kind in ("plane", "edge"):
            if abs(_dot(old_dir, _unit(cand.direction))) < 0.9:
                continue
        if dist < best_dist:
            best_dist = dist
            best = cand

    if best is not None:
        return best, "REATTACHED_GEOMETRIC"
    return None, "DANGLING"


def reattach_dimensions(
    dimensions: Sequence[AssociativeDimension],
    rev_a_entities: Sequence[DrawingEntitySnapshot],
    rev_b_entities: Sequence[DrawingEntitySnapshot],
    *,
    lineage_map: Mapping[str, Sequence[str]] | None = None,
    pos_tol_mm: float = 5.0,
) -> AssociativityReport:
    """Re-attach Rev A drawing dimensions onto Rev B geometry and recompute values."""
    rev_a_map = {e.entity_id: e for e in rev_a_entities}
    rev_b_map = {e.entity_id: e for e in rev_b_entities}
    lmap = lineage_map or {}

    tier_rank = {
        "ATTACHED_EXACT": 0,
        "REATTACHED_LINEAGE": 1,
        "REATTACHED_GEOMETRIC": 2,
        "DANGLING": 3,
    }
    outcomes: list[ReattachmentOutcome] = []

    for dim in dimensions:
        resolved_snaps: list[DrawingEntitySnapshot] = []
        worst_tier = "ATTACHED_EXACT"
        missing_refs: list[str] = []

        for ref_id in dim.ref_entities:
            snap, tier = _resolve_single_entity(
                ref_id, rev_a_map, rev_b_map, lmap, pos_tol_mm
            )
            if tier_rank[tier] > tier_rank[worst_tier]:
                worst_tier = tier
            if snap is None:
                missing_refs.append(ref_id)
            else:
                resolved_snaps.append(snap)

        if missing_refs:
            outcomes.append(
                ReattachmentOutcome(
                    dim_id=dim.dim_id,
                    dim_kind=dim.dim_kind,
                    status="DANGLING",
                    resolved_entities=tuple(s.entity_id for s in resolved_snaps),
                    old_value=dim.nominal_value,
                    new_value=None,
                    value_delta=None,
                    detail=f"Unresolved reference(s): {missing_refs}",
                )
            )
            continue

        new_val = _measure_dimension(dim.dim_kind, resolved_snaps)
        if new_val is None:
            outcomes.append(
                ReattachmentOutcome(
                    dim_id=dim.dim_id,
                    dim_kind=dim.dim_kind,
                    status="DANGLING",
                    resolved_entities=tuple(s.entity_id for s in resolved_snaps),
                    old_value=dim.nominal_value,
                    new_value=None,
                    value_delta=None,
                    detail="Resolved entities incompatible with dimension kind",
                )
            )
            continue

        delta = round(new_val - dim.nominal_value, 6)
        outcomes.append(
            ReattachmentOutcome(
                dim_id=dim.dim_id,
                dim_kind=dim.dim_kind,
                status=worst_tier,
                resolved_entities=tuple(s.entity_id for s in resolved_snaps),
                old_value=dim.nominal_value,
                new_value=round(new_val, 6),
                value_delta=delta,
                detail=f"{worst_tier}: {dim.nominal_value:.3f} -> {new_val:.3f}",
            )
        )

    attached = sum(1 for o in outcomes if o.status != "DANGLING")
    dangling = len(outcomes) - attached
    rate = 100.0 * attached / max(len(outcomes), 1)
    return AssociativityReport(
        total_dims=len(outcomes),
        attached_count=attached,
        dangling_count=dangling,
        survival_rate_pct=round(rate, 2),
        outcomes=tuple(outcomes),
    )


__all__ = [
    "AssociativeDimension",
    "AssociativityReport",
    "DrawingEntitySnapshot",
    "ReattachmentOutcome",
    "Vec3",
    "reattach_dimensions",
]
