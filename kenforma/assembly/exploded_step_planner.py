"""Collision-free assembly disassembly sequence planner and explode-trail generator.

Computes swept-AABB extraction clearance across canonical axes, prioritizes
fasteners before housings, emits 3D explode-line trails, and generates
reverse-ordered assembly work-instruction JSON with deterministic SHA-256.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Sequence

Vec3 = tuple[float, float, float]

_CANONICAL_AXES: tuple[tuple[str, Vec3], ...] = (
    ("+Z", (0.0, 0.0, 1.0)),
    ("-Z", (0.0, 0.0, -1.0)),
    ("+X", (1.0, 0.0, 0.0)),
    ("-X", (-1.0, 0.0, 0.0)),
    ("+Y", (0.0, 1.0, 0.0)),
    ("-Y", (0.0, -1.0, 0.0)),
)


@dataclass(frozen=True)
class ExplodablePartSpec:
    """Assembly component bounding box and disassembly hints."""

    part_id: str
    name: str
    aabb_min_mm: Vec3
    aabb_max_mm: Vec3
    is_fastener: bool = False
    is_base: bool = False
    preferred_axis: str | None = None

    def __post_init__(self) -> None:
        if not self.part_id:
            raise ValueError("part_id must be non-empty.")
        for i in range(3):
            if self.aabb_max_mm[i] <= self.aabb_min_mm[i]:
                raise ValueError(f"Invalid AABB for {self.part_id}: max <= min on axis {i}.")

    def centroid_mm(self) -> Vec3:
        return (
            0.5 * (self.aabb_min_mm[0] + self.aabb_max_mm[0]),
            0.5 * (self.aabb_min_mm[1] + self.aabb_max_mm[1]),
            0.5 * (self.aabb_min_mm[2] + self.aabb_max_mm[2]),
        )


@dataclass(frozen=True)
class ExplodeStep:
    """Single disassembly / explode step with 3D trail polyline."""

    step_index: int
    part_id: str
    part_name: str
    axis_label: str
    displacement_mm: Vec3
    trail_start_mm: Vec3
    trail_end_mm: Vec3
    instruction_text: str


@dataclass(frozen=True)
class ExplodedPlanResult:
    """Complete collision-free explode sequence and assembly work instructions."""

    disassembly_steps: tuple[ExplodeStep, ...]
    assembly_order: tuple[str, ...]
    deadlocked_part_ids: tuple[str, ...]
    collision_free: bool
    work_instructions_json: str
    sha256: str


def _axis_index_and_sign(label: str) -> tuple[int, int]:
    idx = {"X": 0, "Y": 1, "Z": 2}[label[1]]
    sign = 1 if label[0] == "+" else -1
    return idx, sign


def _is_blocked_along_axis(
    mover: ExplodablePartSpec,
    blocker: ExplodablePartSpec,
    axis_label: str,
    eps: float = 1e-6,
) -> bool:
    """Return True if `blocker` intersects the semi-infinite swept AABB of `mover`."""
    ax, sign = _axis_index_and_sign(axis_label)
    for k in range(3):
        if k == ax:
            continue
        if mover.aabb_max_mm[k] <= blocker.aabb_min_mm[k] + eps:
            return False
        if blocker.aabb_max_mm[k] <= mover.aabb_min_mm[k] + eps:
            return False
    if sign > 0:
        return blocker.aabb_max_mm[ax] > mover.aabb_min_mm[ax] + eps and blocker.aabb_min_mm[ax] >= mover.aabb_min_mm[ax] - eps
    return blocker.aabb_min_mm[ax] < mover.aabb_max_mm[ax] - eps and blocker.aabb_max_mm[ax] <= mover.aabb_max_mm[ax] + eps


def _find_free_axis(
    part: ExplodablePartSpec,
    remaining: Sequence[ExplodablePartSpec],
) -> tuple[str, Vec3] | None:
    ordered = list(_CANONICAL_AXES)
    if part.preferred_axis is not None:
        ordered.sort(key=lambda item: 0 if item[0] == part.preferred_axis else 1)
    for label, vec in ordered:
        blocked = any(
            _is_blocked_along_axis(part, other, label)
            for other in remaining
            if other.part_id != part.part_id
        )
        if not blocked:
            return label, vec
    return None


def plan_exploded_disassembly(
    parts: Sequence[ExplodablePartSpec],
    clearance_margin_mm: float = 20.0,
) -> ExplodedPlanResult:
    """Plan a collision-free disassembly sequence and explode-line trails."""
    if not parts:
        raise ValueError("At least one part is required.")
    if clearance_margin_mm < 0.0:
        raise ValueError("clearance_margin_mm must be non-negative.")

    # Compute overall assembly envelope for clean non-overlapping explode staging
    g_min = [min(p.aabb_min_mm[k] for p in parts) for k in range(3)]
    g_max = [max(p.aabb_max_mm[k] for p in parts) for k in range(3)]
    span = [g_max[k] - g_min[k] for k in range(3)]

    remaining = list(parts)
    base_parts = [p for p in remaining if p.is_base]
    steps: list[ExplodeStep] = []
    tier_count: dict[str, int] = {}

    while len(remaining) > max(1, len(base_parts)):
        candidates: list[tuple[int, str, ExplodablePartSpec, str, Vec3]] = []
        for p in remaining:
            if p.is_base:
                continue
            free = _find_free_axis(p, remaining)
            if free is not None:
                # Prioritize fasteners first, then deterministic part_id order
                prio = 0 if p.is_fastener else 1
                candidates.append((prio, p.part_id, p, free[0], free[1]))
        if not candidates:
            break
        candidates.sort(key=lambda item: (item[0], item[1]))
        _, _, chosen, axis_label, axis_vec = candidates[0]
        ax_i, _ = _axis_index_and_sign(axis_label)
        tier = tier_count.get(axis_label, 0) + 1
        tier_count[axis_label] = tier
        dist = span[ax_i] * 0.5 + tier * (clearance_margin_mm + (chosen.aabb_max_mm[ax_i] - chosen.aabb_min_mm[ax_i]))
        disp = (axis_vec[0] * dist, axis_vec[1] * dist, axis_vec[2] * dist)
        c0 = chosen.centroid_mm()
        c1 = (c0[0] + disp[0], c0[1] + disp[1], c0[2] + disp[2])
        steps.append(
            ExplodeStep(
                step_index=len(steps) + 1,
                part_id=chosen.part_id,
                part_name=chosen.name,
                axis_label=axis_label,
                displacement_mm=disp,
                trail_start_mm=c0,
                trail_end_mm=c1,
                instruction_text=f"Extract {chosen.name} ({chosen.part_id}) {dist:.1f} mm along {axis_label}",
            )
        )
        remaining = [p for p in remaining if p.part_id != chosen.part_id]

    non_base_left = [p.part_id for p in remaining if not p.is_base]
    # If no explicit base was marked, the final remaining single part is the base
    if not base_parts and len(non_base_left) == 1:
        base_ids = non_base_left
        deadlocked: tuple[str, ...] = ()
    else:
        base_ids = [p.part_id for p in base_parts]
        deadlocked = tuple(sorted(non_base_left))

    # Assembly order is base first, then reverse of disassembly steps
    asm_order = tuple(base_ids + [s.part_id for s in reversed(steps)])
    instructions = [
        {"step": 1, "action": "FIXTURE_BASE", "part_ids": list(base_ids)},
    ]
    for idx, st in enumerate(reversed(steps), start=2):
        instructions.append(
            {
                "step": idx,
                "action": "INSTALL",
                "part_id": st.part_id,
                "part_name": st.part_name,
                "approach_axis": st.axis_label,
                "travel_mm": round(max(abs(c) for c in st.displacement_mm), 2),
            }
        )
    wi_json = json.dumps({"assembly_instructions": instructions}, sort_keys=True, indent=2)
    digest = hashlib.sha256(wi_json.encode("utf-8")).hexdigest()

    return ExplodedPlanResult(
        disassembly_steps=tuple(steps),
        assembly_order=asm_order,
        deadlocked_part_ids=deadlocked,
        collision_free=(len(deadlocked) == 0),
        work_instructions_json=wi_json,
        sha256=digest,
    )
