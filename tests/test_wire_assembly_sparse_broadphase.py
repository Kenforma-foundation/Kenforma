"""Integration tests for Wave 1 live wiring of sparse_se3_solver & spatial_hash_broadphase."""

from __future__ import annotations

from pathlib import Path
import numpy as np
import pytest

from kenforma.assembly import Assembly, FaceRef, MateConstraint, MateType, PartInstance
from kenforma.assembly.clash import (
    _broadphase_candidate_pairs,
    _sweep_and_prune_pairs,
    find_clashes,
    last_broadphase_method,
)
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


def _make_cube_part(name: str = "cube", size_mm: float = 20.0) -> Part:
    p = Part(
        name=name,
        units=UnitSystem("mm", "degree"),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @p.sketch(p.XY_plane)
    def prof(sk):
        sk.polyline(
            [
                (0.0 * mm, 0.0 * mm),
                (size_mm * mm, 0.0 * mm),
                (size_mm * mm, size_mm * mm),
                (0.0 * mm, size_mm * mm),
            ],
            name="outline",
        )
        return sk

    p.extrude(prof, depth=size_mm * mm, name="Block")
    return p


def test_broadphase_spatial_hash_parity_with_sap_and_auto_threshold() -> None:
    # 24 non-overlapping + 2 overlapping boxes -> auto threshold (>= 16) picks spatial_hash
    boxes = [
        (float(i * 30), 0.0, 0.0, float(i * 30 + 10), 10.0, 10.0)
        for i in range(24)
    ]
    # Add overlapping box colliding with box 5
    boxes.append((152.0, 2.0, 2.0, 162.0, 12.0, 12.0))

    sap_pairs = _sweep_and_prune_pairs(boxes)
    sh_pairs = _broadphase_candidate_pairs(boxes, method="auto")
    assert last_broadphase_method() == "spatial_hash"
    assert sh_pairs == sap_pairs
    assert (5, 24) in sh_pairs

    # Explicit 'sap' mode stays on sap
    sap_explicit = _broadphase_candidate_pairs(boxes, method="sap")
    assert last_broadphase_method() == "sap"
    assert sap_explicit == sap_pairs


def _add_instance(asm: Assembly, part: Part, name: str) -> PartInstance:
    inst = PartInstance(name, Path(f"{name}.kenforma"), part, part.units)
    asm._instances.append(inst)
    return inst


def test_assembly_solve_mates_auto_routes_to_sparse_se3_solver() -> None:
    asm = Assembly(name="chain_asm", units=UnitSystem("mm", "degree"))
    cube = _make_cube_part("block", 20.0)

    insts = []
    for i in range(6):
        inst = _add_instance(asm, cube, f"B{i}")
        if i == 0:
            inst.fixed()
        else:
            # Perturb initial pose away from target
            inst.translate((50.0 * i + 20.0) * mm, (10.0 * i) * mm, (-10.0 * i) * mm)
        insts.append(inst)

    # Chain 5 coincident mates; trigger sparse_se3 via sparse_se3_threshold=4
    for i in range(5):
        fa = FaceRef(
            insts[i],
            "+X",
            normal_local=np.array([1.0, 0.0, 0.0]),
            point_local=np.array([0.02, 0.0, 0.0]),
        )
        fb = FaceRef(
            insts[i + 1],
            "-X",
            normal_local=np.array([1.0, 0.0, 0.0]),
            point_local=np.array([0.0, 0.0, 0.0]),
        )
        asm._mates.append(MateConstraint(MateType.COINCIDENT, fa, fb, name=f"M{i}"))

    res = asm.solve_mates(tol=1e-6, sparse_se3_threshold=4)
    assert res.converged is True
    assert res.gradient_backend == "sparse-se3"
    assert res.residual < 1e-5
    # Verify chain translation converged: B5 origin at x = 5 * 0.02 = 0.10 m
    assert insts[5].transform[0, 3] == pytest.approx(0.10, abs=1e-4)


@pytest.mark.occ
def test_find_clashes_spatial_hash_broadphase_live_occ() -> None:
    asm = Assembly(name="clash_grid", units=UnitSystem("mm", "degree"))
    cube = _make_cube_part("c", 20.0)
    for i in range(18):
        inst = _add_instance(asm, cube, f"P{i}")
        inst.translate((50.0 * i) * mm, 0.0 * mm, 0.0 * mm)  # 50 mm pitch > 20 mm cube -> clear
    # Add one clashing cube overlapping P3 (at x = 150 mm)
    clash_inst = _add_instance(asm, cube, "Intruder")
    clash_inst.translate(155.0 * mm, 2.0 * mm, 2.0 * mm)

    clashes = find_clashes(asm, broadphase="auto")
    assert last_broadphase_method() == "spatial_hash"
    assert len(clashes) == 1
    pair = {clashes[0].a, clashes[0].b}
    assert pair == {"P3", "Intruder"}
