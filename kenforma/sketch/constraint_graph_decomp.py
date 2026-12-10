"""Owen/Hoffmann triangle decomposition & rigid-cluster planner for 2D sketches.

Decomposes a 2D geometric constraint graph (points, lines, circles + distance /
angle / coincidence constraints) into rigid clusters using deterministic
triangle-recombination (3 clusters pairwise sharing 1 hinge entity each) to
produce a sequential bottom-up solver execution plan.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence


@dataclass(frozen=True)
class SketchEntityNode:
    """2D geometric primitive in a sketch constraint graph."""

    entity_id: str
    kind: str = "point"  # "point" (2 DOF) | "line" (2 DOF) | "circle" (3 DOF)
    dof: int = 2
    grounded: bool = False


@dataclass(frozen=True)
class SketchConstraintEdge:
    """Binary or unary geometric constraint between sketch entities."""

    constraint_id: str
    entity_a: str
    entity_b: str | None = None
    dof_removed: int = 1
    kind: str = "distance"


@dataclass(frozen=True)
class RigidCluster2D:
    """A 2D rigid body cluster (3 rigid-body DOF in plane if ungrounded)."""

    cluster_id: str
    members: tuple[str, ...]
    grounded: bool = False


@dataclass(frozen=True)
class SolverPlanStep:
    """One sequential step in the bottom-up cluster recombination solver plan."""

    step_index: int
    action: str  # "SEED_PAIR" | "MERGE_TRIANGLE" | "ABSORB_GROUNDED" | "GLOBAL_FALLBACK"
    input_clusters: tuple[str, ...]
    output_cluster: str
    shared_hinges: tuple[str, ...] = ()


@dataclass(frozen=True)
class DecompositionReport:
    """Full Owen/Hoffmann constraint-graph decomposition & sequential solve plan."""

    n_entities: int
    n_constraints: int
    estimated_remaining_dof: int
    final_clusters: tuple[RigidCluster2D, ...]
    plan_steps: tuple[SolverPlanStep, ...]
    fully_decomposed: bool


def decompose_constraint_graph(
    entities: Sequence[SketchEntityNode],
    constraints: Sequence[SketchConstraintEdge],
) -> DecompositionReport:
    """Run Owen/Hoffmann rigid-cluster triangle decomposition on a 2D sketch."""
    entity_map = {e.entity_id: e for e in entities}
    for c in constraints:
        if c.entity_a not in entity_map:
            raise KeyError(f"Constraint {c.constraint_id!r} references unknown entity {c.entity_a!r}")
        if c.entity_b is not None and c.entity_b not in entity_map:
            raise KeyError(f"Constraint {c.constraint_id!r} references unknown entity {c.entity_b!r}")

    total_entity_dof = sum(0 if e.grounded else e.dof for e in entities)
    total_removed = sum(c.dof_removed for c in constraints)
    est_dof = total_entity_dof - total_removed

    # Step 1: Build initial pairwise rigid clusters for every binary constraint
    # connecting two distinct entities (e.g., point-point distance = 1 rigid bar).
    active_clusters: dict[str, set[str]] = {}
    grounded_ids = {e.entity_id for e in entities if e.grounded}
    plan_steps: list[SolverPlanStep] = []
    next_cid = 0

    def _new_cid() -> str:
        nonlocal next_cid
        cid = f"C{next_cid}"
        next_cid += 1
        return cid

    seen_pairs: set[tuple[str, str]] = set()
    for c in sorted(constraints, key=lambda x: x.constraint_id):
        if c.entity_b is None or c.entity_a == c.entity_b:
            continue
        pair = (min(c.entity_a, c.entity_b), max(c.entity_a, c.entity_b))
        if pair in seen_pairs:
            continue
        seen_pairs.add(pair)
        cid = _new_cid()
        active_clusters[cid] = {pair[0], pair[1]}
        plan_steps.append(
            SolverPlanStep(
                step_index=len(plan_steps),
                action="SEED_PAIR",
                input_clusters=pair,
                output_cluster=cid,
                shared_hinges=(),
            )
        )

    # Ensure grounded entities form a grounded cluster if >= 2 are grounded
    if len(grounded_ids) >= 2:
        gcid = _new_cid()
        active_clusters[gcid] = set(grounded_ids)
        plan_steps.append(
            SolverPlanStep(
                step_index=len(plan_steps),
                action="ABSORB_GROUNDED",
                input_clusters=tuple(sorted(grounded_ids)),
                output_cluster=gcid,
                shared_hinges=(),
            )
        )

    # Step 2: Iterative Owen/Hoffmann triangle recombination:
    # Find 3 distinct clusters (A, B, C) sharing 3 distinct hinge vertices
    # h_ab in A∩B, h_bc in B∩C, h_ca in C∩A (or 2 clusters sharing >= 2 vertices).
    merged_any = True
    while merged_any and len(active_clusters) > 1:
        merged_any = False
        cids = sorted(active_clusters.keys())

        # Sub-rule 2a: Two clusters sharing >= 2 distinct entities are rigidly locked
        for i in range(len(cids)):
            for j in range(i + 1, len(cids)):
                ca, cb = cids[i], cids[j]
                shared = sorted(active_clusters[ca] & active_clusters[cb])
                if len(shared) >= 2:
                    new_id = _new_cid()
                    active_clusters[new_id] = active_clusters.pop(ca) | active_clusters.pop(cb)
                    plan_steps.append(
                        SolverPlanStep(
                            step_index=len(plan_steps),
                            action="MERGE_TRIANGLE",
                            input_clusters=(ca, cb),
                            output_cluster=new_id,
                            shared_hinges=tuple(shared),
                        )
                    )
                    merged_any = True
                    break
            if merged_any:
                break
        if merged_any:
            continue

        # Sub-rule 2b: Three clusters (A, B, C) forming a triangle of single hinges
        n = len(cids)
        for i in range(n):
            for j in range(i + 1, n):
                hab = active_clusters[cids[i]] & active_clusters[cids[j]]
                if not hab:
                    continue
                for k in range(j + 1, n):
                    hbc = active_clusters[cids[j]] & active_clusters[cids[k]]
                    hca = active_clusters[cids[k]] & active_clusters[cids[i]]
                    if hbc and hca:
                        # Must have 3 distinct hinge entities
                        p_ab = min(hab)
                        p_bc = min(hbc)
                        p_ca = min(hca)
                        if len({p_ab, p_bc, p_ca}) == 3:
                            ca, cb, cc = cids[i], cids[j], cids[k]
                            new_id = _new_cid()
                            active_clusters[new_id] = (
                                active_clusters.pop(ca)
                                | active_clusters.pop(cb)
                                | active_clusters.pop(cc)
                            )
                            plan_steps.append(
                                SolverPlanStep(
                                    step_index=len(plan_steps),
                                    action="MERGE_TRIANGLE",
                                    input_clusters=(ca, cb, cc),
                                    output_cluster=new_id,
                                    shared_hinges=tuple(sorted((p_ab, p_bc, p_ca))),
                                )
                            )
                            merged_any = True
                            break
                if merged_any:
                    break
            if merged_any:
                break

    # Add any isolated entities that never appeared in a binary constraint
    covered = set().union(*active_clusters.values()) if active_clusters else set()
    for eid in sorted(set(entity_map.keys()) - covered):
        cid = _new_cid()
        active_clusters[cid] = {eid}

    # If multiple clusters remain, emit a single GLOBAL_FALLBACK step
    if len(active_clusters) > 1:
        rem = tuple(sorted(active_clusters.keys()))
        plan_steps.append(
            SolverPlanStep(
                step_index=len(plan_steps),
                action="GLOBAL_FALLBACK",
                input_clusters=rem,
                output_cluster="GLOBAL",
                shared_hinges=(),
            )
        )

    final_clusters = tuple(
        RigidCluster2D(
            cluster_id=cid,
            members=tuple(sorted(members)),
            grounded=any(m in grounded_ids for m in members),
        )
        for cid, members in sorted(active_clusters.items())
    )
    fully_decomposed = len(final_clusters) == 1 and len(final_clusters[0].members) == len(entity_map)

    return DecompositionReport(
        n_entities=len(entity_map),
        n_constraints=len(constraints),
        estimated_remaining_dof=est_dof,
        final_clusters=final_clusters,
        plan_steps=tuple(plan_steps),
        fully_decomposed=fully_decomposed,
    )


__all__ = [
    "DecompositionReport",
    "RigidCluster2D",
    "SketchConstraintEdge",
    "SketchEntityNode",
    "SolverPlanStep",
    "decompose_constraint_graph",
]
