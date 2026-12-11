"""Cross-Discipline Regression Gate v25 (Sprints 141-148 Line 3 + Line 4).

Chains all 16 Line 3 (Coupled Multiphysics + Hero Assembly v12 Subsea ROV
Thruster) and Line 4 (Performance Engineering v7) modules end-to-end.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from kenforma.analysis.memory_budget_guard import run_memory_budget_guard
from kenforma.analysis.perf_suite_v7 import run_perf_suite_v7
from kenforma.assembly.simd_aabb_sweeper import sweep_and_prune_aabb_overlaps
from kenforma.cam.coupled_cnc_cycle_brep import estimate_cnc_cycle_cost
from kenforma.drawing.parallel_sheet_renderer import SheetRenderJob, render_drawing_batch_parallel
from kenforma.export.async_artifact_writer import AsyncArtifactWriter
from kenforma.features.occ_hero_rov_thruster import ROVThrusterSpec, compute_rov_thruster_performance
from kenforma.fem.coupled_bolted_joint_brep import evaluate_vdi2230_bolted_joint
from kenforma.fem.coupled_composite_shell_brep import evaluate_composite_layup
from kenforma.fem.coupled_creep_brep import evaluate_larson_miller_creep
from kenforma.gpu.morton_radix_sorter import sort_points_morton
from kenforma.gpu.rle_voxel_codec import decode_voxel_grid_rle, encode_voxel_grid_rle
from kenforma.physics.coupled_radiation_brep import solve_spacecraft_radiation_balance
from kenforma.plm.coupled_reliability_brep import SubsystemReliabilityInput, evaluate_rbd_and_fmea
from kenforma.solver.warmstart_basis_cache import WarmstartBasisCache, solve_newton_with_warmstart
from kenforma.toolbox.coupled_gear_stress_brep import evaluate_agma_gear_stress


def test_gate_v25_perf_suite_v7_exercises_all_7_live_engines() -> None:
    """Verify Perf Suite v7 passes all 7 Track C v7 benchmarks using live merged modules."""
    report = run_perf_suite_v7(profile="ci_fast")
    assert report.all_passed is True
    assert len(report.entries) == 7
    for entry in report.entries:
        assert entry.passed is True
        assert entry.used_live_module is True


def test_gate_v25_line4_v7_and_line3_pure_python_chain(tmp_path: Path) -> None:
    """Chain all 7 Line 4 v7 engines + all 8 Line 3 pure-Python analytical solvers."""
    # Line 4: Morton radix + SIMD AABB + RLE voxel + Warmstart + Parallel drawing + Async writer + Mem guard
    rng = np.random.default_rng(149)
    pts = rng.uniform(-50.0, 50.0, size=(2_000, 3))
    morton = sort_points_morton(pts)
    assert morton.n_points == 2_000
    assert bool(np.all(morton.sorted_codes[:-1] <= morton.sorted_codes[1:]))

    lo = pts - 0.5
    hi = pts + 0.5
    sap = sweep_and_prune_aabb_overlaps(lo, hi)
    assert sap.n_boxes == 2_000

    grid = np.zeros((24, 24, 24), dtype=np.int32)
    grid[8:14, 8:14, 8:14] = 3
    pkt = encode_voxel_grid_rle(grid)
    assert pkt.compression_ratio > 15.0
    np.testing.assert_array_equal(decode_voxel_grid_rle(pkt.payload), grid)

    cache = WarmstartBasisCache(max_entries=6)
    def _res(x: np.ndarray, p: np.ndarray) -> np.ndarray:
        return np.array([x[0] ** 2 + x[1] - p[0], x[0] + x[1] ** 2 - p[1]], dtype=np.float64)
    def _jac(x: np.ndarray, p: np.ndarray) -> np.ndarray:
        return np.array([[2.0 * x[0], 1.0], [1.0, 2.0 * x[1]]], dtype=np.float64)
    x_cold = np.array([0.2, 0.2], dtype=np.float64)
    for k in range(5):
        p = np.array([4.0 + 0.05 * k, 4.0 + 0.04 * k], dtype=np.float64)
        _, _, _ = solve_newton_with_warmstart(_res, _jac, p, x_cold, cache)
    assert len(cache) == 5

    jobs = [SheetRenderJob(f"S{i}", f"Sheet {i}", output_format="svg" if i % 2 == 0 else "dxf") for i in range(4)]
    batch = render_drawing_batch_parallel(jobs, max_workers=2)
    assert batch.sheet_count == 4

    with AsyncArtifactWriter(max_buffered_jobs=2) as writer:
        for art in batch.artifacts:
            writer.submit_bytes(tmp_path / f"{art.sheet_id}.{art.output_format}", art.content.encode("utf-8"))
        receipts = writer.wait_all()
    assert len(receipts) == 4
    assert [r.sha256_hex for r in receipts] == [a.sha256_hex for a in batch.artifacts]

    mem_rep = run_memory_budget_guard(lambda i: sum(range(i % 32 + 10)), iterations=6, warmup=2)
    assert mem_rep.passed is True

    # Line 3 pure-Python multiphysics solvers + Hero v12 ROV thruster performance
    creep = evaluate_larson_miller_creep(section_area_mm2=250.0, axial_force_n=25_000.0, temperature_c=600.0)
    assert creep.rupture_life_hours > 0.0

    bolt = evaluate_vdi2230_bolted_joint(clamp_thickness_mm=20.0, bolt_count=6, external_axial_load_n=12_000.0, external_shear_load_n=4_000.0)
    assert bolt.bolt_yield_sf > 1.0

    gear = evaluate_agma_gear_stress(torque_nm=180.0, module_mm=3.0, teeth=28, face_width_mm=25.0, bore_diameter_mm=30.0)
    assert gear.bending_sf > 0.0 and gear.pitting_sf > 0.0

    comp = evaluate_composite_layup([0.0, 45.0, -45.0, 90.0, 90.0, -45.0, 45.0, 0.0], nx_n_per_mm=150.0, shear_v_n_per_mm=10.0)
    assert comp.ex_eff_mpa > 0.0 and comp.fpf_reserve_factor > 0.0

    cnc = estimate_cnc_cycle_cost(part_volume_mm3=45_000.0, billet_volume_mm3=90_000.0, surface_area_mm2=14_000.0, hole_count=6)
    assert cnc.total_unit_cost_usd > 0.0

    rad = solve_spacecraft_radiation_balance(radiator_area_m2=0.45, mli_area_m2=1.2, internal_dissipation_w=120.0)
    assert rad.equilibrium_temp_k > 0.0

    rel = evaluate_rbd_and_fmea(
        [
            SubsystemReliabilityInput("thruster", "seal_leak", base_mtbf_hours=80_000.0, coupled_safety_factor=2.2),
            SubsystemReliabilityInput("motor", "winding_short", base_mtbf_hours=120_000.0, coupled_safety_factor=2.5),
        ],
        mission_hours=2_000.0,
    )
    assert 0.0 < rel.system_reliability <= 1.0

    rov_perf = compute_rov_thruster_performance(ROVThrusterSpec())
    assert rov_perf.rated_for_depth is True
    assert rov_perf.bollard_thrust_n > 0.0


@pytest.mark.occ
def test_gate_v25_occ_line3_multiphysics_and_hero_v12(tmp_path: Path) -> None:
    """Live OCC B-Rep gate across all 8 Line 3 modules + Hero Assembly v12 ROV Thruster."""
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder

    from kenforma.cam.coupled_cnc_cycle_brep import analyze_brep_cnc_cycle_cost
    from kenforma.features.occ_hero_rov_thruster import (
        build_hero_rov_thruster_assembly,
        export_hero_rov_thruster_step,
    )
    from kenforma.fem.coupled_bolted_joint_brep import analyze_brep_bolted_flange
    from kenforma.fem.coupled_composite_shell_brep import analyze_brep_composite_shell
    from kenforma.fem.coupled_creep_brep import analyze_brep_creep_rupture
    from kenforma.physics.coupled_radiation_brep import analyze_brep_spacecraft_radiation
    from kenforma.plm.coupled_reliability_brep import analyze_brep_assembly_reliability
    from kenforma.toolbox.coupled_gear_stress_brep import analyze_brep_gear_stress

    box = BRepPrimAPI_MakeBox(80.0, 60.0, 20.0).Shape()
    cyl = BRepPrimAPI_MakeCylinder(45.0, 25.0).Shape()

    creep = analyze_brep_creep_rupture(box, axial_force_n=20_000.0, temperature_c=580.0)
    assert creep.rupture_life_hours > 0.0

    flange = analyze_brep_bolted_flange(cyl, external_axial_load_n=10_000.0, external_shear_load_n=3_000.0)
    assert flange.bolt_yield_sf > 0.0

    gear = analyze_brep_gear_stress(cyl, torque_nm=150.0, teeth=28)
    assert gear.bending_sf > 0.0

    comp = analyze_brep_composite_shell(box, [0.0, 45.0, -45.0, 90.0, 90.0, -45.0, 45.0, 0.0], nx_n_per_mm=120.0)
    assert comp.shell_area_mm2 > 0.0

    cnc = analyze_brep_cnc_cycle_cost(box, batch_size=10)
    assert cnc.total_unit_cost_usd > 0.0

    rad = analyze_brep_spacecraft_radiation(box, internal_dissipation_w=80.0)
    assert rad.equilibrium_temp_k > 0.0

    # Hero Assembly v12: 7-solid 6000m deep-subsea ROV thruster
    hero = build_hero_rov_thruster_assembly(ROVThrusterSpec())
    assert hero.n_solids == 7
    assert hero.all_valid is True
    assert hero.total_mass_kg > 0.0
    assert hero.performance.rated_for_depth is True

    step_path = export_hero_rov_thruster_step(hero, tmp_path / "hero_rov_thruster_v12.step")
    assert step_path.exists() and step_path.stat().st_size > 1_000

    rel = analyze_brep_assembly_reliability(
        hero.compound,
        [
            SubsystemReliabilityInput("canister", "implosion", base_mtbf_hours=100_000.0, coupled_safety_factor=hero.performance.implosion_yield_sf),
            SubsystemReliabilityInput("mag_drive", "demag", base_mtbf_hours=90_000.0, coupled_safety_factor=2.1),
        ],
        mission_hours=1_000.0,
    )
    assert rel.assembly_solid_count == 7
    assert 0.0 < rel.system_reliability <= 1.0

    # Stream exported STEP artifact through AsyncArtifactWriter for end-to-end Line 3 -> Line 4 chaining
    with AsyncArtifactWriter(max_buffered_jobs=2) as writer:
        writer.submit_bytes(tmp_path / "staged_hero_rov.step", step_path.read_bytes())
        receipts = writer.wait_all()
    assert len(receipts) == 1
    assert receipts[0].bytes_written == step_path.stat().st_size
