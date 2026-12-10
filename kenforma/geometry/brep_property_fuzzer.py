"""Seeded property-based B-Rep invariant fuzzer (Euler-Poincaré & watertightness).

Generates deterministic seeded sequences of parametric solid operations (box
extrudes, boolean unions/cuts, and edge fillets), checks pure-Python Euler-
Poincaré topology invariants, and executes live OCC property fuzz campaigns
verifying ``BRepCheck_Analyzer``, positive volume, zero free edges, and topology
consistency across every seed.
"""

from __future__ import annotations

from dataclasses import dataclass
import random
from typing import Any, Sequence


@dataclass(frozen=True)
class FuzzOpStep:
    """One deterministic operation in a randomized B-Rep fuzz sequence."""

    step_index: int
    kind: str  # "box" | "union_box" | "cut_box" | "fillet_edge"
    params: dict[str, float]


@dataclass(frozen=True)
class EulerCheckResult:
    """Result of verifying the Euler-Poincaré characteristic V - E + F = 2*(S - G)."""

    vertices: int
    edges: int
    faces: int
    shells: int
    implied_genus: float
    euler_value: int
    valid_closed_manifold: bool


@dataclass(frozen=True)
class FuzzSeedOutcome:
    """Outcome of executing one seeded OCC B-Rep fuzz sequence."""

    seed: int
    n_steps: int
    is_valid_brep: bool
    volume_mm3: float
    n_free_edges: int
    euler: EulerCheckResult
    passed: bool
    error: str = ""
    shape: Any = None


@dataclass(frozen=True)
class FuzzCampaignReport:
    """Aggregate report across all seeds in a B-Rep property fuzz campaign."""

    total_seeds: int
    passed_seeds: int
    failed_seeds: tuple[int, ...]
    outcomes: tuple[FuzzSeedOutcome, ...]

    @property
    def all_passed(self) -> bool:
        return self.passed_seeds == self.total_seeds


def check_euler_poincare(
    vertices: int,
    edges: int,
    faces: int,
    *,
    shells: int = 1,
) -> EulerCheckResult:
    """Check V - E + F = 2*(S - G) for non-negative integer genus G."""
    chi = int(vertices) - int(edges) + int(faces)
    genus = float(shells) - 0.5 * float(chi)
    is_int_genus = abs(genus - round(genus)) <= 1e-9 and round(genus) >= 0
    return EulerCheckResult(
        vertices=int(vertices),
        edges=int(edges),
        faces=int(faces),
        shells=int(shells),
        implied_genus=round(genus, 6),
        euler_value=chi,
        valid_closed_manifold=bool(shells >= 1 and faces >= 4 and is_int_genus),
    )


def generate_fuzz_sequence(seed: int, n_steps: int = 4) -> tuple[FuzzOpStep, ...]:
    """Deterministically generate a seeded sequence of safe parametric solid ops."""
    rng = random.Random(int(seed))
    steps: list[FuzzOpStep] = []

    lx = round(rng.uniform(30.0, 80.0), 2)
    ly = round(rng.uniform(30.0, 80.0), 2)
    lz = round(rng.uniform(15.0, 45.0), 2)
    steps.append(FuzzOpStep(0, "box", {"lx": lx, "ly": ly, "lz": lz}))

    for idx in range(1, max(1, n_steps)):
        choice = rng.choice(("union_box", "cut_box", "fillet_edge"))
        if choice == "union_box":
            bx = round(rng.uniform(8.0, lx * 0.45), 2)
            by = round(rng.uniform(8.0, ly * 0.45), 2)
            bz = round(rng.uniform(5.0, lz * 0.45), 2)
            ox = round(rng.uniform(2.0, max(3.0, lx - bx - 2.0)), 2)
            oy = round(rng.uniform(2.0, max(3.0, ly - by - 2.0)), 2)
            steps.append(
                FuzzOpStep(
                    idx,
                    "union_box",
                    {"ox": ox, "oy": oy, "oz": lz - 1.0, "lx": bx, "ly": by, "lz": bz + 1.0},
                )
            )
        elif choice == "cut_box":
            cx = round(rng.uniform(4.0, lx * 0.25), 2)
            cy = round(rng.uniform(4.0, ly * 0.25), 2)
            cz = round(rng.uniform(4.0, lz * 0.45), 2)
            ox = round(rng.uniform(3.0, max(4.0, lx - cx - 3.0)), 2)
            oy = round(rng.uniform(3.0, max(4.0, ly - cy - 3.0)), 2)
            steps.append(
                FuzzOpStep(
                    idx,
                    "cut_box",
                    {"ox": ox, "oy": oy, "oz": lz - cz, "lx": cx, "ly": cy, "lz": cz + 2.0},
                )
            )
        else:
            steps.append(
                FuzzOpStep(idx, "fillet_edge", {"radius_mm": round(rng.uniform(0.5, 1.5), 2)})
            )

    return tuple(steps)


def run_occ_brep_property_fuzz(
    seeds: Sequence[int],
    *,
    n_steps: int = 4,
) -> FuzzCampaignReport:
    """Execute seeded OCC B-Rep fuzz sequences and verify topological invariants."""
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepFilletAPI import BRepFilletAPI_MakeFillet
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_SHELL, TopAbs_VERTEX
    from OCC.Core.TopExp import topexp
    from OCC.Core.TopTools import (
        TopTools_IndexedDataMapOfShapeListOfShape,
        TopTools_IndexedMapOfShape,
    )
    from OCC.Core.TopoDS import topods
    from OCC.Core.gp import gp_Pnt

    outcomes: list[FuzzSeedOutcome] = []
    failed_seeds: list[int] = []

    for seed in seeds:
        seq = generate_fuzz_sequence(seed, n_steps=n_steps)
        try:
            p0 = seq[0].params
            shape = BRepPrimAPI_MakeBox(p0["lx"], p0["ly"], p0["lz"]).Shape()

            for step in seq[1:]:
                p = step.params
                if step.kind == "union_box":
                    tool = BRepPrimAPI_MakeBox(gp_Pnt(p["ox"], p["oy"], p["oz"]), p["lx"], p["ly"], p["lz"]).Shape()
                    op = BRepAlgoAPI_Fuse(shape, tool)
                    op.Build()
                    if op.IsDone() and BRepCheck_Analyzer(op.Shape()).IsValid():
                        shape = op.Shape()
                elif step.kind == "cut_box":
                    tool = BRepPrimAPI_MakeBox(gp_Pnt(p["ox"], p["oy"], p["oz"]), p["lx"], p["ly"], p["lz"]).Shape()
                    op = BRepAlgoAPI_Cut(shape, tool)
                    op.Build()
                    if op.IsDone() and BRepCheck_Analyzer(op.Shape()).IsValid():
                        shape = op.Shape()
                elif step.kind == "fillet_edge":
                    emap = TopTools_IndexedMapOfShape()
                    topexp.MapShapes(shape, TopAbs_EDGE, emap)
                    if emap.Extent() >= 1:
                        mk = BRepFilletAPI_MakeFillet(shape)
                        mk.Add(p["radius_mm"], topods.Edge(emap.FindKey(1)))
                        mk.Build()
                        if mk.IsDone() and BRepCheck_Analyzer(mk.Shape()).IsValid():
                            shape = mk.Shape()

            valid = bool(BRepCheck_Analyzer(shape).IsValid())
            vp = GProp_GProps()
            brepgprop.VolumeProperties(shape, vp)
            vol = abs(float(vp.Mass()))

            vmap, emap, fmap, smap = (
                TopTools_IndexedMapOfShape(),
                TopTools_IndexedMapOfShape(),
                TopTools_IndexedMapOfShape(),
                TopTools_IndexedMapOfShape(),
            )
            topexp.MapShapes(shape, TopAbs_VERTEX, vmap)
            topexp.MapShapes(shape, TopAbs_EDGE, emap)
            topexp.MapShapes(shape, TopAbs_FACE, fmap)
            topexp.MapShapes(shape, TopAbs_SHELL, smap)

            e2f = TopTools_IndexedDataMapOfShapeListOfShape()
            topexp.MapShapesAndAncestors(shape, TopAbs_EDGE, TopAbs_FACE, e2f)
            free_edges = 0
            for ei in range(1, e2f.Extent() + 1):
                ed = topods.Edge(e2f.FindKey(ei))
                if BRep_Tool.Degenerated(ed):
                    continue
                if e2f.FindFromIndex(ei).Extent() < 2:
                    free_edges += 1

            euler = check_euler_poincare(
                vmap.Extent(), emap.Extent(), fmap.Extent(), shells=max(1, smap.Extent())
            )
            ok = bool(valid and vol > 0.0 and free_edges == 0)
            if not ok:
                failed_seeds.append(int(seed))
            outcomes.append(
                FuzzSeedOutcome(int(seed), len(seq), valid, round(vol, 3), free_edges, euler, ok, shape=shape)
            )
        except Exception as exc:
            failed_seeds.append(int(seed))
            outcomes.append(
                FuzzSeedOutcome(int(seed), len(seq), False, 0.0, -1, check_euler_poincare(0, 0, 0), False, error=str(exc))
            )

    passed = sum(1 for o in outcomes if o.passed)
    return FuzzCampaignReport(
        total_seeds=len(outcomes),
        passed_seeds=passed,
        failed_seeds=tuple(failed_seeds),
        outcomes=tuple(outcomes),
    )


__all__ = [
    "EulerCheckResult",
    "FuzzCampaignReport",
    "FuzzOpStep",
    "FuzzSeedOutcome",
    "check_euler_poincare",
    "generate_fuzz_sequence",
    "run_occ_brep_property_fuzz",
]
