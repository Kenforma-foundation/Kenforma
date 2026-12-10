"""Cross-Discipline Regression Gate v14 (Sprints 91-98 Track A Parity).

Verifies fresh-subprocess zero-OCC/PyQt6/OpenGL import hygiene, end-to-end
plain-tier chains, and OCC B-Rep + STEP export invariants across all 16
Track A1 (Sheet Metal + Parasolid) & Track A2 (Routing + Sketching) modules:
  1. kenforma.sheet_metal.swept_flange
  2. kenforma.sheet_metal.cross_break
  3. kenforma.sheet_metal.insert_bends_rip
  4. kenforma.sheet_metal.sm_vents
  5. kenforma.sheet_metal.multibody_sheet_metal
  6. kenforma.sheet_metal.band_parameters
  7. kenforma.sheet_metal.unfold_fold_roundtrip
  8. kenforma.export.parasolid_bridge
  9. kenforma.routing.library_wizard
 10. kenforma.routing.connection_points
 11. kenforma.routing.route_assembly
 12. kenforma.sketch.segments
 13. kenforma.sketch.shaded_contours
 14. kenforma.sketch.nosolve_move
 15. kenforma.sketch.continuity_relations
 16. kenforma.sketch.conic_solver
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from kenforma.units import mm

TRACK_A_MODULES = (
    'kenforma.sheet_metal.swept_flange',
    'kenforma.sheet_metal.cross_break',
    'kenforma.sheet_metal.insert_bends_rip',
    'kenforma.sheet_metal.sm_vents',
    'kenforma.sheet_metal.multibody_sheet_metal',
    'kenforma.sheet_metal.band_parameters',
    'kenforma.sheet_metal.unfold_fold_roundtrip',
    'kenforma.export.parasolid_bridge',
    'kenforma.routing.library_wizard',
    'kenforma.routing.connection_points',
    'kenforma.routing.route_assembly',
    'kenforma.sketch.segments',
    'kenforma.sketch.shaded_contours',
    'kenforma.sketch.nosolve_move',
    'kenforma.sketch.continuity_relations',
    'kenforma.sketch.conic_solver',
)


def test_all_16_track_a_modules_zero_occ_qt_opengl_import_hygiene():
    imports = ', '.join(TRACK_A_MODULES)
    code = (
        f'import sys, {imports}; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_chain_sheet_metal_and_parasolid_plain_tier():
    from kenforma.export.parasolid_bridge import (
        ParasolidBody,
        format_parasolid_xt,
        parse_parasolid_xt,
    )
    from kenforma.sheet_metal.band_parameters import (
        GaugeTableEntry,
        compute_din6935_compensation,
        dump_gauge_table_csv,
        load_gauge_table_csv,
        resolve_bend_parameters,
    )
    from kenforma.sheet_metal.cross_break import CrossBreakSpec, analyze_cross_break
    from kenforma.sheet_metal.insert_bends_rip import (
        InsertBendsRipSpec,
        convert_shell_to_sheet_metal,
    )
    from kenforma.sheet_metal.multibody_sheet_metal import (
        BodyFlangeDef,
        SheetMetalBodySpec,
        build_multibody_sheet_metal_report,
        export_cut_list_csv,
        export_cut_list_json,
    )
    from kenforma.sheet_metal.sm_vents import SheetMetalVentSpec, analyze_sheet_metal_vent
    from kenforma.sheet_metal.swept_flange import (
        SweptFlangeSpec,
        compute_swept_flange_flat_pattern,
    )
    from kenforma.sheet_metal.unfold_fold_roundtrip import (
        FlatCutout,
        UnfoldFoldSpec,
        run_unfold_cut_fold_roundtrip,
    )

    # 1. Band parameters & DIN 6935 gauge table round-trip
    din_ba, din_bd, din_k = compute_din6935_compensation(2.0, 2.0, 90.0)
    assert din_ba > 0.0 and din_bd > 0.0 and 0.0 < din_k < 1.0
    resolved = resolve_bend_parameters('B1', 2.0 * mm, 2.0 * mm, 90.0)
    assert resolved.bend_allowance_mm > 0.0
    csv_text = dump_gauge_table_csv([GaugeTableEntry('14ga', 'steel', 1.9, 2.0, 0.42, 1.5)])
    reloaded = load_gauge_table_csv(csv_text)
    assert len(reloaded) == 1 and reloaded[0].gauge_name == '14ga'

    # 2. Swept flange, cross-break, insert-bends-rip, and sheet-metal vent
    swept = compute_swept_flange_flat_pattern(SweptFlangeSpec())
    assert swept.n_segments >= 1 and swept.total_path_length_mm > 0.0

    cb = analyze_cross_break(CrossBreakSpec())
    assert cb.apex_height_mm > 0.0 and cb.flat_area_mm2 > 0.0

    rip = convert_shell_to_sheet_metal(InsertBendsRipSpec())
    assert rip.n_bends >= 4 and rip.n_corner_rips >= 4

    vent = analyze_sheet_metal_vent(SheetMetalVentSpec())
    assert 0.0 < vent.open_area_pct < 100.0

    # 3. Multi-body sheet metal cut-list
    mb_report = build_multibody_sheet_metal_report(
        'EnclosureAssembly',
        [
            SheetMetalBodySpec(
                body_id='Cover',
                material='aluminum_5052',
                thickness=2.0 * mm,
                bend_radius=2.0 * mm,
                k_factor=0.42,
                base_width=120.0 * mm,
                base_depth=80.0 * mm,
                flanges=(BodyFlangeDef('front', 20.0 * mm, 90.0),),
            ),
            SheetMetalBodySpec(
                body_id='Bracket',
                material='steel_1018',
                thickness=1.5 * mm,
                bend_radius=1.5 * mm,
                k_factor=0.40,
                base_width=60.0 * mm,
                base_depth=40.0 * mm,
                flanges=(BodyFlangeDef('left', 15.0 * mm, 90.0),),
            ),
        ],
    )
    assert mb_report.n_bodies == 2
    assert 'Cover' in export_cut_list_csv(mb_report)
    assert json.loads(export_cut_list_json(mb_report))['n_bodies'] == 2

    # 4. Unfold -> bend-zone cut -> Fold round-trip
    uf = run_unfold_cut_fold_roundtrip(
        UnfoldFoldSpec(),
        [FlatCutout('C1', 35.0, 55.0, 10.0, 30.0)],
    )
    assert uf.flat_length_mm > 0.0
    assert uf.bend_allowance_mm > 0.0

    # 5. Parasolid .x_t ASCII format + parse round-trip
    xt_bodies = (
        ParasolidBody('Housing', 'BOX', (80.0, 60.0, 20.0)),
        ParasolidBody('Boss', 'CYLINDER', (10.0, 15.0), origin_mm=(40.0, 30.0, 20.0)),
    )
    xt_text = format_parasolid_xt(xt_bodies)
    parsed = parse_parasolid_xt(xt_text)
    assert len(parsed.bodies) == 2
    assert parsed.bodies[0].name == 'Housing'


def test_chain_routing_wizard_cpoints_and_route_assembly():
    from kenforma.routing.connection_points import (
        ConnectionPoint,
        auto_pair_cpoints,
        check_cpoint_compatibility,
        compute_cpoint_snap_transform,
    )
    from kenforma.routing.library_wizard import (
        create_default_routing_library,
        lookup_nps_dimensions,
        validate_catalog_item,
    )
    from kenforma.routing.route_assembly import RouteBranchSpec, build_route_assembly

    lib = create_default_routing_library()
    items = lib.query()
    assert len(items) >= 4
    dn_mm, nps_od, nps_wall = lookup_nps_dimensions(2.0, 'SCH40')
    assert dn_mm > 0 and nps_od > nps_wall > 0.0
    val_rep = validate_catalog_item(items[0])
    assert val_rep.valid is True

    cp_a = ConnectionPoint(
        cp_id='PUMP-OUT',
        component_id='Pump1',
        discipline='pipe',
        origin_mm=(0.0, 0.0, 0.0),
        axis_dir=(1.0, 0.0, 0.0),
        nominal_diameter_mm=nps_od,
    )
    cp_b = ConnectionPoint(
        cp_id='VALVE-IN',
        component_id='Valve1',
        discipline='pipe',
        origin_mm=(10.0, 0.0, 0.0),
        axis_dir=(-1.0, 0.0, 0.0),
        nominal_diameter_mm=nps_od,
    )
    compatible, _reasons = check_cpoint_compatibility(cp_a, cp_b)
    assert compatible is True
    trsf = compute_cpoint_snap_transform(cp_b, cp_a)
    assert trsf.compatible is True
    pairs = auto_pair_cpoints([cp_a], [cp_b])
    assert len(pairs) == 1

    route = build_route_assembly(
        'CoolantSkid',
        [
            RouteBranchSpec(
                branch_id='MAIN-1',
                waypoints_mm=((0.0, 0.0, 0.0), (200.0, 0.0, 0.0), (200.0, 150.0, 0.0)),
                od_mm=nps_od,
                wall_mm=nps_wall,
                bend_radius_mm=1.5 * nps_od,
            ),
        ],
    )
    assert route.branch_count == 1
    assert route.total_pipe_length_mm > 300.0
    assert len(route.spools) >= 1


def test_chain_sketching_segments_contours_nosolve_continuity_conic():
    from kenforma.sketch import Sketch
    from kenforma.sketch.conic_solver import (
        FocusVertexParabolaSpec,
        RhoConicSpec,
        analyze_rho_conic,
        evaluate_rho_conic,
        point_on_parabola_residual,
    )
    from kenforma.sketch.continuity_relations import (
        equal_curve_length_residual_and_jacobian,
        g2_curvature_continuity_residual,
        g3_torsion_continuity_residual,
        pierce_residual_and_jacobian,
    )
    from kenforma.sketch.nosolve_move import NoSolveMoveSession
    from kenforma.sketch.segments import divide_line_segments
    from kenforma.sketch.shaded_contours import find_shaded_contours, pick_contour_at

    # 1. Sketch segments & No-Solve Move
    sk = Sketch(name='GateV14Sketch')
    p0 = sk.point(0.0 * mm, 0.0 * mm)
    p1 = sk.point(40.0 * mm, 0.0 * mm)
    ln = sk.line(p0, p1)
    seg_res = divide_line_segments(sk, ln, count=4)
    assert seg_res.count == 4

    sess = NoSolveMoveSession(sk)
    mv = sess.move_points([p1], dx_mm=5.0, dy_mm=0.0)
    assert mv == 1

    # 2. DCEL shaded contours
    square_segs = [
        ((0.0, 0.0), (20.0, 0.0)),
        ((20.0, 0.0), (20.0, 20.0)),
        ((20.0, 20.0), (0.0, 20.0)),
        ((0.0, 20.0), (0.0, 0.0)),
    ]
    contours = find_shaded_contours(square_segs)
    assert len(contours) == 1
    assert contours[0].area_mm2 == pytest.approx(400.0, rel=1e-4)
    picked = pick_contour_at(contours, 10.0, 10.0)
    assert picked is not None

    # 3. Continuity relations (Pierce, Equal-Length, G2, G3)
    ctrl_a = np.array([[0.0, 0.0], [10.0, 0.0], [20.0, 5.0], [30.0, 10.0]])
    ctrl_b = np.array([[30.0, 10.0], [40.0, 15.0], [50.0, 10.0], [60.0, 0.0]])
    eq = equal_curve_length_residual_and_jacobian(ctrl_a, ctrl_b)
    assert eq.jacobian_shape[0] == 1
    g2 = g2_curvature_continuity_residual(ctrl_a, ctrl_b)
    assert 'g2' in g2.relation
    c3a = np.column_stack([ctrl_a, np.array([0.0, 1.0, 2.0, 3.0])])
    c3b = np.column_stack([ctrl_b, np.array([3.0, 4.0, 5.0, 6.0])])
    g3 = g3_torsion_continuity_residual(c3a, c3b)
    assert 'g3' in g3.relation
    pierce = pierce_residual_and_jacobian(
        np.array([5.0, 5.0]),
        np.array([[5.0, 5.0, -10.0], [5.0, 5.0, 10.0]]),
        np.array([0.0, 0.0, 0.0]),
        np.array([1.0, 0.0, 0.0]),
        np.array([0.0, 1.0, 0.0]),
        np.array([0.0, 0.0, 1.0]),
    )
    assert pierce.satisfied is True

    # 4. Rho-conic & Focus-vertex parabola
    conic = RhoConicSpec((0.0, 0.0), (20.0, 30.0), (40.0, 0.0), rho=0.5)
    c_res = analyze_rho_conic(conic)
    assert c_res.conic_type == 'parabola'
    assert c_res.arc_length_mm > 40.0
    mid = evaluate_rho_conic(conic, 0.5)
    assert mid.point_mm[1] > 0.0
    para = FocusVertexParabolaSpec(vertex_mm=(0.0, 0.0), focus_mm=(0.0, 5.0), u_min_mm=-20.0, u_max_mm=20.0)
    assert abs(point_on_parabola_residual(para, (0.0, 0.0))) < 1e-9


@pytest.mark.occ
def test_occ_track_a_brep_builders_parasolid_and_conic_export(tmp_path: Path):
    from OCC.Core.BRepCheck import BRepCheck_Analyzer

    from kenforma.export.parasolid_bridge import (
        ParasolidBody,
        format_parasolid_xt,
        parasolid_xt_to_occ_shape,
    )
    from kenforma.sheet_metal.cross_break import (
        CrossBreakSpec,
        build_cross_break_brep,
        export_cross_break_step,
    )
    from kenforma.sheet_metal.insert_bends_rip import (
        InsertBendsRipSpec,
        build_ripped_enclosure_brep,
        export_ripped_enclosure_step,
    )
    from kenforma.sheet_metal.sm_vents import (
        SheetMetalVentSpec,
        build_sheet_metal_vent_brep,
        export_sheet_metal_vent_step,
    )
    from kenforma.sheet_metal.swept_flange import (
        SweptFlangeSpec,
        build_swept_flange_brep,
        export_swept_flange_step,
    )
    from kenforma.sheet_metal.unfold_fold_roundtrip import (
        FlatCutout,
        UnfoldFoldSpec,
        build_unfold_fold_roundtrip_brep,
    )
    from kenforma.sketch.conic_solver import RhoConicSpec, export_conic_to_occ_edge

    sf = build_swept_flange_brep(SweptFlangeSpec())
    assert sf.is_valid is True and sf.volume_mm3 > 0.0
    sf_step = export_swept_flange_step(sf, tmp_path / 'swept_flange.step')
    assert 'ISO-10303-21' in sf_step.read_text(encoding='utf-8', errors='ignore')

    cb = build_cross_break_brep(CrossBreakSpec())
    assert cb.is_valid is True and cb.volume_mm3 > 0.0
    cb_step = export_cross_break_step(cb, tmp_path / 'cross_break.step')
    assert 'ISO-10303-21' in cb_step.read_text(encoding='utf-8', errors='ignore')

    rip = build_ripped_enclosure_brep(InsertBendsRipSpec())
    assert rip.is_valid is True and rip.volume_mm3 > 0.0
    rip_step = export_ripped_enclosure_step(rip, tmp_path / 'ripped_enclosure.step')
    assert 'ISO-10303-21' in rip_step.read_text(encoding='utf-8', errors='ignore')

    vt = build_sheet_metal_vent_brep(SheetMetalVentSpec())
    assert vt.is_valid is True and vt.volume_mm3 > 0.0
    vt_step = export_sheet_metal_vent_step(vt, tmp_path / 'sm_vent.step')
    assert 'ISO-10303-21' in vt_step.read_text(encoding='utf-8', errors='ignore')

    uf = build_unfold_fold_roundtrip_brep(UnfoldFoldSpec(), [FlatCutout('C1', 35.0, 55.0, 10.0, 30.0)])
    assert uf.is_valid is True and uf.volume_mm3 > 0.0

    xt_text = format_parasolid_xt((ParasolidBody('Block', 'BOX', (30.0, 20.0, 10.0)),))
    xt_shape, xt_valid, xt_vol = parasolid_xt_to_occ_shape(xt_text)
    assert xt_valid is True and xt_vol == pytest.approx(6000.0, rel=1e-4)
    assert BRepCheck_Analyzer(xt_shape).IsValid() is True

    conic_edge = export_conic_to_occ_edge(RhoConicSpec((0.0, 0.0), (20.0, 30.0), (40.0, 0.0), rho=0.5))
    assert BRepCheck_Analyzer(conic_edge).IsValid() is True
