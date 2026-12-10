"""Cross-discipline numerical stability & invariant regression gate v2 (Sprints 29-32).

Pure-Python + NumPy (zero OCC/Qt, zero wall-clock assertions) end-to-end physics
and engineering invariant checks across all 14 engines merged in Sprints 29-32.
"""

from __future__ import annotations

import math
import subprocess
import sys
import xml.etree.ElementTree as ET

import numpy as np
import pytest

from kenforma.units import mm


def _cube_mesh(size_mm: float = 20.0) -> tuple[np.ndarray, np.ndarray]:
    s = float(size_mm)
    verts = np.array(
        [[0, 0, 0], [s, 0, 0], [s, s, 0], [0, s, 0],
         [0, 0, s], [s, 0, s], [s, s, s], [0, s, s]],
        dtype=np.float64,
    )
    tris = np.array(
        [[0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7],
         [0, 1, 5], [0, 5, 4], [2, 3, 7], [2, 7, 6],
         [0, 4, 7], [0, 7, 3], [1, 2, 6], [1, 6, 5]],
        dtype=np.int64,
    )
    return verts, tris


def test_01_electrical_nailboard_true_length_and_svg():
    from kenforma.routing.harness import AWG_PRESETS, HarnessSegment, HarnessWire
    from kenforma.routing.nailboard import flatten_harness_to_nailboard

    s1 = HarnessSegment('trunk', [(0 * mm, 0 * mm, 0 * mm), (100 * mm, 0 * mm, 0 * mm)], 20 * mm)
    s2 = HarnessSegment('br_a', [(100 * mm, 0 * mm, 0 * mm), (100 * mm, 60 * mm, 80 * mm)], 15 * mm)
    w1 = HarnessWire('W1', AWG_PRESETS[16], ('trunk', 'br_a'), 'red', 'SIG', current_a=2.0)
    layout = flatten_harness_to_nailboard([s1, s2], [w1])
    assert layout.total_harness_length_mm == pytest.approx(200.0, abs=1e-6)
    assert ET.fromstring(layout.to_svg()).tag.endswith('svg')


def test_02_obj_mtl_and_binary_ply_roundtrip(tmp_path):
    from kenforma.export.gltf import GltfMeshInstance
    from kenforma.export.obj_ply import export_binary_ply, export_obj, read_binary_ply_summary

    verts, tris = _cube_mesh(10.0)
    inst = GltfMeshInstance('block_a', verts, tris, color_rgba=(0.8, 0.2, 0.1, 1.0))
    obj_path = tmp_path / 'asm.obj'
    obj_res = export_obj([inst], obj_path, write_mtl=True)
    assert obj_res.object_names == ('block_a',)
    assert 'o block_a' in obj_path.read_text(encoding='utf-8')
    assert (tmp_path / 'asm.mtl').exists()

    ply_path = tmp_path / 'block.ply'
    export_binary_ply(verts, tris, ply_path)
    summary = read_binary_ply_summary(ply_path)
    assert summary['vertex_count'] == 8 and summary['triangle_count'] == 12


def test_03_assembly_auto_explosion_separation_and_trails():
    from kenforma.assembly.exploded_view import evaluate_exploded_poses, generate_auto_explosion

    bboxes = {'a': ((0, 0, 0), (20, 20, 10)), 'b': ((5, 5, 2), (15, 15, 18))}
    base_tf = {k: np.eye(4, dtype=np.float64) for k in bboxes}
    steps = generate_auto_explosion(bboxes, primary_axis=(0, 0, 1), gap_mm=20.0)
    res = evaluate_exploded_poses(base_tf, steps, progress=1.0, instance_bboxes_mm=bboxes)
    assert res.separated_all_pairs is True and res.min_gap_mm >= 19.8
    assert max(t.displacement_mm for t in res.trails) > 0.0


def test_04_drawing_section_cut_area_hatch_and_detail_clip():
    from kenforma.drawing.section_detail import generate_detail_view, generate_mesh_section_view

    verts, tris = _cube_mesh(20.0)
    sec = generate_mesh_section_view(verts, tris, (10.0, 10.0, 10.0), (0.0, 0.0, 1.0), hatch_spacing_mm=4.0)
    assert sec.area_mm2 == pytest.approx(400.0, rel=1e-4)
    assert len(sec.hatch_lines_mm) > 0
    assert ET.fromstring(sec.to_svg()).tag.endswith('svg')

    det = generate_detail_view(sec.segments_2d_mm, (0.0, 0.0), radius_mm=12.0, scale=2.0)
    assert len(det.clipped_segments_mm) > 0
    assert ET.fromstring(det.to_svg()).tag.endswith('svg')


def test_05_cam_5axis_indexed_kinematics_and_g68_2():
    from kenforma.cam.indexed_5axis import RotaryHeadConfig, generate_3plus2_facing_gcode, solve_3plus2_orientation
    from kenforma.cam.toolpath import CuttingParams, EndMillTool

    n = np.array([0.3, -0.4, 0.8660254], dtype=np.float64)
    n /= np.linalg.norm(n)
    for kin in ('trunnion_AC', 'trunnion_BC'):
        wp = solve_3plus2_orientation(n, RotaryHeadConfig(kinematics=kin))
        assert np.allclose(np.asarray(wp.rotation_matrix_3x3) @ np.array([0, 0, 1.0]), n, atol=1e-6)
    params = CuttingParams(6000.0, 600.0, 150.0, 2.0 * mm, 0.5, 5.0 * mm)
    op = generate_3plus2_facing_gcode(n, 40 * mm, 40 * mm, 0 * mm, -2 * mm, EndMillTool('flat', 10 * mm, 25 * mm), params)
    assert 'G68.2' in op.gcode and 'G69' in op.gcode


def test_06_fem_simp_topology_opt_compliance_and_volfrac():
    from kenforma.fem.topology_opt import TopologyOptSpec, run_simp_topology_opt

    res = run_simp_topology_opt(TopologyOptSpec(nx=12, ny=4, volfrac=0.45, max_iter=12, support='mbb_beam'))
    assert res.final_compliance < res.initial_compliance
    assert abs(res.final_volfrac - 0.45) < 1e-2


def test_07_assembly_interference_contact_clearance_matrix():
    from kenforma.assembly.interference_audit import audit_assembly_clearances

    bboxes = {
        'a': ((0, 0, 0), (10, 10, 10)),
        'b': ((5, 0, 0), (15, 10, 10)),
        'c': ((15, 0, 0), (25, 10, 10)),
        'd': ((30, 0, 0), (40, 10, 10)),
    }
    rep = audit_assembly_clearances(bboxes)
    assert rep.n_interferences == 1 and rep.n_contacts >= 1 and rep.n_clearances >= 1


def test_08_plm_revision_vault_locks_and_immutable_release(tmp_path):
    from kenforma.plm.vault import LifecycleState, LocalRevisionVault, VaultLockError, VaultStateError

    src = tmp_path / 'part.kenforma'
    src.write_text('x = 1\n', encoding='utf-8')
    vault = LocalRevisionVault(tmp_path / 'vault')
    vault.create_or_checkin('PN-100', src, 'alice', 'init')
    vault.checkout('PN-100', 'alice')
    with pytest.raises(VaultLockError):
        vault.checkout('PN-100', 'bob')
    vault.release_lock('PN-100', 'alice')
    vault.transition_state('PN-100', LifecycleState.IN_REVIEW, 'alice')
    vault.transition_state('PN-100', LifecycleState.RELEASED, 'alice')
    with pytest.raises(VaultStateError):
        vault.create_or_checkin('PN-100', src, 'alice', 'illegal edit')


def test_09_cam_lathe_od_turning_and_g76_threading():
    from kenforma.cam.turning_lathe import (
        LatheCuttingParams,
        LatheTool,
        generate_lathe_threading_gcode,
        generate_od_turning_toolpath,
    )

    params = LatheCuttingParams(1200.0, 0.2, 2.0 * mm, 0.3 * mm, 2.0 * mm, 2.0 * mm)
    op = generate_od_turning_toolpath([(20.0, 0.0), (20.0, -30.0), (30.0, -30.0), (30.0, -50.0)], 36.0 * mm, LatheTool('od_rough', 0.4 * mm), params)
    assert op.material_removal_mm3 > 0.0 and 'G18' in op.gcode
    thr = generate_lathe_threading_gcode(20.0 * mm, 2.5 * mm, 25.0 * mm)
    assert thr.minor_diameter_mm == pytest.approx(20.0 - 1.22687 * 2.5, abs=1e-3)
    assert 'G76' in thr.gcode


def test_10_aws_fillet_weld_and_eccentric_group_torsion():
    from kenforma.toolbox.weld_sizing import WeldSegment2D, analyze_eccentric_weld_group, analyze_fillet_weld

    w1 = analyze_fillet_weld(6.0 * mm, 100.0 * mm, 20000.0, electrode='E70XX')
    w2 = analyze_fillet_weld(6.0 * mm, 100.0 * mm, 20000.0, electrode='E70XX', double_sided=True)
    assert w2.resultant_throat_stress_mpa == pytest.approx(0.5 * w1.resultant_throat_stress_mpa, rel=1e-9)
    segs = (WeldSegment2D(0, 100, 60, 100), WeldSegment2D(0, 0, 0, 100), WeldSegment2D(0, 0, 60, 0))
    grp = analyze_eccentric_weld_group(segs, 6.0 * mm, (0.0, -15000.0), (160.0, 50.0))
    assert grp.max_throat_stress_mpa > grp.primary_shear_mpa


def test_11_sheet_metal_2d_bfdh_nesting_non_overlap():
    from kenforma.sheet_metal.nesting_2d import NestPart, SheetStock, nest_flat_patterns, verify_no_overlaps

    stock = SheetStock(300.0 * mm, 200.0 * mm, kerf=2.0 * mm, margin=5.0 * mm)
    parts = [NestPart('A', 100.0 * mm, 60.0 * mm, quantity=3), NestPart('B', 80.0 * mm, 50.0 * mm, quantity=2)]
    res = nest_flat_patterns(parts, stock)
    assert res.total_parts_placed == 5 and not res.unplaced_part_ids
    assert all(verify_no_overlaps(s, stock) for s in res.sheets)


def test_12_aero_naca4_polar_and_acoustic_laws():
    from kenforma.physics.aero_acoustics import analyze_acoustic_attenuation, analyze_airfoil_polar, combine_decibels

    sym = analyze_airfoil_polar('0012', 0.0, 30.0, 200.0 * mm, 1000.0 * mm)
    cam = analyze_airfoil_polar('2412', 0.0, 30.0, 200.0 * mm, 1000.0 * mm)
    assert abs(sym.cl) < 1e-6 and cam.cl > 0.1
    assert combine_decibels([80.0, 80.0]) == pytest.approx(80.0 + 10.0 * math.log10(2.0), abs=1e-4)
    a1 = analyze_acoustic_attenuation(90.0, 2.0, 10.0, 500.0)
    a2 = analyze_acoustic_attenuation(90.0, 4.0, 10.0, 500.0)
    assert a1.receiver_spl_db - a2.receiver_spl_db == pytest.approx(20.0 * math.log10(2.0), abs=1e-3)


def test_13_lefm_sif_limit_and_paris_crack_growth():
    from kenforma.fem.fracture_mechanics import compute_stress_intensity_factor, integrate_paris_crack_growth

    sif = compute_stress_intensity_factor(100.0, 1.0 * mm, 1000.0 * mm, geometry='edge_crack')
    assert sif.geometry_factor_y == pytest.approx(1.1215, abs=0.02)
    p_low = integrate_paris_crack_growth(1.0 * mm, 5.0 * mm, 80.0, 100.0 * mm)
    p_high = integrate_paris_crack_growth(1.0 * mm, 5.0 * mm, 160.0, 100.0 * mm)
    assert p_high.cycles_to_failure < p_low.cycles_to_failure


def test_14_cam_profile_svaj_zero_boundary_accel():
    from kenforma.toolbox.cam_profiles import CamSegment, synthesize_cam_profile

    segs = (
        CamSegment('cycloidal', 90.0, 0.0, 15.0),
        CamSegment('dwell', 90.0, 15.0, 15.0),
        CamSegment('poly345', 90.0, 15.0, 0.0),
        CamSegment('dwell', 90.0, 0.0, 0.0),
    )
    res = synthesize_cam_profile(50.0 * mm, 10.0 * mm, segs, n_samples=360)
    assert abs(res.accel_mm_per_rad2[0]) < 1e-9 and abs(res.accel_mm_per_rad2[90]) < 1e-9
    assert res.undercut_free is True and res.pressure_angle_ok is True


def test_zero_occ_qt_opengl_across_all_14_sprint29_32_modules():
    code = (
        'import sys, kenforma.routing.nailboard, kenforma.export.obj_ply, '
        'kenforma.assembly.exploded_view, kenforma.drawing.section_detail, '
        'kenforma.cam.indexed_5axis, kenforma.fem.topology_opt, '
        'kenforma.assembly.interference_audit, kenforma.plm.vault, '
        'kenforma.cam.turning_lathe, kenforma.toolbox.weld_sizing, '
        'kenforma.sheet_metal.nesting_2d, kenforma.physics.aero_acoustics, '
        'kenforma.fem.fracture_mechanics, kenforma.toolbox.cam_profiles; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Unexpected heavy imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
