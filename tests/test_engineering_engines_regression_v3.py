"""Cross-discipline numerical stability & invariant regression gate v3 (Sprints 33-36).

Pure-Python + NumPy (zero OCC/Qt, zero wall-clock assertions) end-to-end physics
and engineering invariant checks across all Sprint 33-36 pure-Python engines on main.
"""

from __future__ import annotations

import subprocess
import sys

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


def test_01_exploded_assembly_glb_and_obj_export_roundtrip(tmp_path):
    from kenforma.export.exploded_export import export_exploded_assembly
    from kenforma.export.gltf import GltfMeshInstance, read_glb_summary

    verts, tris = _cube_mesh(15.0)
    instances = [
        GltfMeshInstance('base', verts, tris, color_rgba=(0.4, 0.5, 0.6, 1.0)),
        GltfMeshInstance('cap', verts + np.array([2.0, 2.0, 5.0]), tris, color_rgba=(0.8, 0.3, 0.2, 1.0)),
    ]
    glb_path = tmp_path / 'exploded.glb'
    res_glb = export_exploded_assembly(instances, glb_path, fmt='glb', progress=1.0, gap_mm=20.0)
    assert res_glb.separated_all_pairs is True and res_glb.min_gap_mm >= 19.8
    assert len(read_glb_summary(glb_path)['node_names']) >= 2

    obj_path = tmp_path / 'exploded.obj'
    res_obj = export_exploded_assembly(instances, obj_path, fmt='obj', progress=1.0, gap_mm=20.0)
    assert res_obj.separated_all_pairs is True
    assert obj_path.exists() and (tmp_path / 'exploded.mtl').exists()


def test_02_simp_topopt_to_watertight_mesh_stl_and_3mf(tmp_path):
    from kenforma.additive.export_3mf_stl import read_3mf_summary, read_binary_stl
    from kenforma.fem.topology_opt import TopologyOptSpec, run_simp_topology_opt
    from kenforma.fem.topopt_export import export_topopt_for_am

    opt = run_simp_topology_opt(TopologyOptSpec(nx=12, ny=4, volfrac=0.45, max_iter=10, support='mbb_beam'))
    res = export_topopt_for_am(opt, tmp_path, stem='opt_part', cell_size_mm=2.0, extrusion_depth_mm=10.0, density_threshold=0.5)
    expected_vol = res.solid_cell_count * (2.0 ** 2) * 10.0
    assert res.volume_mm3 == pytest.approx(expected_vol, rel=1e-6)
    assert read_binary_stl(res.stl_path)['triangle_count'] == res.triangle_count
    assert read_3mf_summary(res.threemf_path).triangle_count == res.triangle_count


def test_03_hertz_sphere_cylinder_scaling_and_concave_race():
    from kenforma.fem.hertz_contact import analyze_cylinder_contact, analyze_sphere_contact

    s1 = analyze_sphere_contact(10.0 * mm, None, 1000.0)
    s8 = analyze_sphere_contact(10.0 * mm, None, 8000.0)
    s_conc = analyze_sphere_contact(10.0 * mm, -15.0 * mm, 1000.0)
    assert s8.max_contact_pressure_mpa / s1.max_contact_pressure_mpa == pytest.approx(2.0, rel=1e-9)
    assert s_conc.max_contact_pressure_mpa < s1.max_contact_pressure_mpa

    c1 = analyze_cylinder_contact(15.0 * mm, 25.0 * mm, 20.0 * mm, 2000.0)
    c4 = analyze_cylinder_contact(15.0 * mm, 25.0 * mm, 20.0 * mm, 8000.0)
    assert c4.max_contact_pressure_mpa / c1.max_contact_pressure_mpa == pytest.approx(2.0, rel=1e-9)


def test_04_iso5167_orifice_scaling_and_api526_prv():
    from kenforma.routing.orifice_valves import analyze_orifice_meter, size_pressure_relief_valve

    o1 = analyze_orifice_meter(100.0 * mm, 50.0 * mm, pressure_drop_kpa=25.0)
    o4 = analyze_orifice_meter(100.0 * mm, 50.0 * mm, pressure_drop_kpa=100.0)
    assert o4.volumetric_flow_lpm / o1.volumetric_flow_lpm == pytest.approx(2.0, rel=1e-6)
    assert o1.permanent_pressure_loss_kpa < 25.0

    prv_lo = size_pressure_relief_valve(500.0, 50.0, required_flow_lpm=100.0)
    prv_hi = size_pressure_relief_valve(500.0, 50.0, required_flow_lpm=1500.0)
    assert prv_hi.selected_orifice_area_mm2 >= prv_lo.selected_orifice_area_mm2


def test_05_cam_2d_profile_cut_outside_expand_and_inside_shrink():
    from kenforma.cam.profile_2d_cutting import ProfileCutParams, generate_2d_profile_cut

    sq = [(0.0, 0.0), (40.0, 0.0), (40.0, 40.0), (0.0, 40.0)]
    params = ProfileCutParams(process='laser', kerf_width=0.4 * mm, feed_rate_mm_min=1800.0, lead_in_length=2.0 * mm)
    out_cut = generate_2d_profile_cut(sq, params, cut_side='outside')
    in_cut = generate_2d_profile_cut(sq, params, cut_side='inside')

    out_pts = np.asarray(out_cut.compensated_polygon_xy_mm)
    in_pts = np.asarray(in_cut.compensated_polygon_xy_mm)
    assert float(out_pts[:, 0].max() - out_pts[:, 0].min()) == pytest.approx(40.4, abs=1e-3)
    assert float(in_pts[:, 0].max() - in_pts[:, 0].min()) == pytest.approx(39.6, abs=1e-3)


def test_06_asme_de_goodman_shaft_exact_roundtrip():
    from kenforma.toolbox.shaft_design import ShaftLoadSpec, size_transmission_shaft

    loads = ShaftLoadSpec(bending_moment_amp_nm=180.0, torque_mean_nm=120.0, kf=1.5, kfs=1.3)
    base = size_transmission_shaft(loads, material='steel_4140', design_safety_factor=2.2)
    check = size_transmission_shaft(
        loads,
        material='steel_4140',
        design_safety_factor=2.2,
        candidate_diameter=base.min_diameter_mm * mm,
    )
    assert check.fatigue_safety_factor == pytest.approx(2.2, rel=1e-6)


def test_07_am_build_plate_packing_and_recoat_time_savings():
    from kenforma.additive.build_plate import BuildPlatePart, PrinterBuildVolume, pack_build_plate

    printer = PrinterBuildVolume(220 * mm, 220 * mm, 150 * mm, process='sls_pa12', recoat_time_per_layer_s=6.0)
    batch = pack_build_plate([BuildPlatePart('p', 60 * mm, 40 * mm, 50 * mm, 15.0, quantity=4)], printer)
    single = pack_build_plate([BuildPlatePart('p', 60 * mm, 40 * mm, 50 * mm, 15.0, quantity=1)], printer)
    assert batch.total_plates == 1 and batch.total_parts_placed == 4
    assert batch.total_build_time_hr < 4.0 * single.total_build_time_hr


def test_08_plm_eco_full_workflow_and_vault_revision_bump(tmp_path):
    from kenforma.plm.eco_workflow import ECOStatus, ECOWorkflowManager
    from kenforma.plm.vault import LifecycleState, LocalRevisionVault

    src = tmp_path / 'bracket.kenforma'
    src.write_text('t = 5.0\n', encoding='utf-8')
    vault = LocalRevisionVault(tmp_path / 'vault')
    vault.create_or_checkin('PN-42', src, 'eng', 'initial')
    vault.transition_state('PN-42', LifecycleState.IN_REVIEW, 'eng')
    vault.transition_state('PN-42', LifecycleState.RELEASED, 'eng')

    mgr = ECOWorkflowManager(vault)
    mgr.create_eco('ECO-42', 'Thicken wall', 'eng', affected_part_numbers=('PN-42',), required_roles=('mech', 'qa'))
    mgr.submit_eco('ECO-42')
    mgr.record_signoff('ECO-42', 'alice', 'mech', True)
    mgr.record_signoff('ECO-42', 'bob', 'qa', True)
    done = mgr.implement_eco('ECO-42', 'eng')
    assert done.status == ECOStatus.IMPLEMENTED
    assert vault.get_item('PN-42').current_revision == 'B'


def test_09_mcp_v6_tool_count_and_zero_occ_import_probe():
    from kenforma.mcp.server import TOOL_NAMES

    assert len(TOOL_NAMES) >= 38

    code = (
        'import sys, kenforma.export.exploded_export, kenforma.fem.topopt_export, '
        'kenforma.fem.hertz_contact, kenforma.routing.orifice_valves, '
        'kenforma.cam.profile_2d_cutting, kenforma.toolbox.shaft_design, '
        'kenforma.additive.build_plate, kenforma.plm.eco_workflow, '
        'kenforma.mcp.advanced_mfg_tools, kenforma.mcp.bench_v3; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Unexpected heavy imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
