"""Regression tests for Issue #110: live-OCC weld_distortion thickness & RG-03 dfm_min_wall."""

from __future__ import annotations

import math
import subprocess
import sys

import pytest

from kenforma.analysis.geom_engine_bridge import (
    _compute_bore_wall_candidates,
    extract_live_brep_features,
)
from kenforma.fem.coupled_weld_distortion_brep import (
    STEEL_A36,
    analyze_brep_weld_distortion,
    weighted_median_thickness,
)
from kenforma.plm.coupled_release_gate import (
    ReleaseGatePolicy,
    run_live_brep_release_gate,
)


def test_weighted_median_thickness_prefers_dominant_rail_walls():
    # Ladder chassis: large 60 mm / 80 mm rail faces + tiny 300 mm upright caps
    samples = [
        (60.0, 985_000.0),
        (80.0, 580_000.0),
        (300.0, 14_400.0),
    ]
    assert weighted_median_thickness(samples) == pytest.approx(60.0)
    assert weighted_median_thickness([]) is None
    assert weighted_median_thickness([(0.0, 100.0), (-5.0, 50.0)]) is None


def test_bore_wall_candidates_coldplate_and_circular_flange():
    # 360 x 240 x 28 mm cold plate: 6x Ø10 X-axis channels at Z=0 + 4x Ø8.4 Z-axis corner holes
    bbox = (-180.0, -120.0, -14.0, 180.0, 120.0, 14.0)
    bores = []
    for y in (-85.0, -51.0, -17.0, 17.0, 51.0, 85.0):
        bores.append(((-180.0, y, 0.0), (1.0, 0.0, 0.0), 5.0, -180.0, 180.0))
    for x in (-160.0, 160.0):
        for y in (-100.0, 100.0):
            bores.append(((x, y, -14.0), (0.0, 0.0, 1.0), 4.2, -14.0, 14.0))

    cands = _compute_bore_wall_candidates(bores, bbox, outer_z_cyl=None)
    assert min(cands) == pytest.approx(9.0, abs=1e-6)
    assert any(abs(c - 15.8) < 1e-6 for c in cands)
    assert any(abs(c - 24.0) < 1e-6 for c in cands)

    # Circular flange: R_outer=90, central bore R=40, 6x Ø13 mm holes on BCD=140
    flange_bbox = (-90.0, -90.0, 0.0, 90.0, 90.0, 26.0)
    flange_bores = [((0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 40.0, 0.0, 26.0)]
    for k in range(6):
        ang = 2.0 * math.pi * k / 6.0
        flange_bores.append(
            ((70.0 * math.cos(ang), 70.0 * math.sin(ang), 0.0), (0.0, 0.0, 1.0), 6.5, 0.0, 26.0)
        )
    flange_cands = _compute_bore_wall_candidates(flange_bores, flange_bbox, outer_z_cyl=(0.0, 0.0, 90.0))
    assert min(flange_cands) == pytest.approx(13.5, abs=1e-6)


def test_zero_occ_import_hygiene_issue110_modules():
    code = (
        'import sys, kenforma.fem.coupled_weld_distortion_brep, kenforma.analysis.geom_engine_bridge; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_occ_weld_distortion_ladder_chassis_uses_rail_thickness_not_bbox_z():
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Fuse
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt

    # 1400 x 800 mm ladder chassis with 60 x 80 mm rails + 220 mm tall shock-tower uprights (300 mm Z bbox)
    left_rail = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 1400.0, 60.0, 80.0).Shape()
    right_rail = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 740.0, 0.0), 1400.0, 60.0, 80.0).Shape()
    chassis = BRepAlgoAPI_Fuse(left_rail, right_rail).Shape()
    for x in (0.0, 670.0, 1340.0):
        cross = BRepPrimAPI_MakeBox(gp_Pnt(x, 60.0, 0.0), 60.0, 680.0, 80.0).Shape()
        chassis = BRepAlgoAPI_Fuse(chassis, cross).Shape()
    for x in (200.0, 1140.0):
        for y in (0.0, 740.0):
            tower = BRepPrimAPI_MakeBox(gp_Pnt(x, y, 80.0), 60.0, 60.0, 220.0).Shape()
            chassis = BRepAlgoAPI_Fuse(chassis, tower).Shape()

    rep = analyze_brep_weld_distortion(chassis, material=STEEL_A36)
    assert rep.weld_length_mm == pytest.approx(1400.0, abs=1.0)
    # Representative rail thickness (~60 mm), NOT overall 300 mm Z bbox height
    assert 55.0 <= rep.plate_thickness_mm <= 85.0
    assert rep.plate_thickness_mm < 100.0
    # Cross-section from solid volume / span (~17,000 mm^2), NOT 300^2 = 90,000 mm^2
    assert rep.cross_section_area_mm2 < 30_000.0
    assert rep.angular_distortion_deg > 0.0


@pytest.mark.occ
def test_occ_weld_distortion_t_joint_uses_plate_wall_not_overall_height():
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Fuse
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt

    base = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 200.0, 100.0, 8.0).Shape()
    web = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 46.0, 8.0), 200.0, 8.0, 80.0).Shape()
    t_joint = BRepAlgoAPI_Fuse(base, web).Shape()

    rep = analyze_brep_weld_distortion(t_joint, material=STEEL_A36)
    assert rep.plate_thickness_mm == pytest.approx(8.0, abs=0.1)
    assert rep.weld_length_mm == pytest.approx(200.0, abs=0.5)


@pytest.mark.occ
def test_occ_release_gate_rg03_coldplate_measures_true_9mm_wall():
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    # 360 x 240 x 28 mm 6061-T6 cold-plate with 6x Ø10 mm X-axis channels at Z=0
    # (9.0 mm top/bottom wall, 24.0 mm web) + 4x Ø8.4 mm corner holes (15.8 mm edge distance)
    plate = BRepPrimAPI_MakeBox(gp_Pnt(-180.0, -120.0, -14.0), 360.0, 240.0, 28.0).Shape()
    for y in (-85.0, -51.0, -17.0, 17.0, 51.0, 85.0):
        ch = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(-185.0, y, 0.0), gp_Dir(1.0, 0.0, 0.0)), 5.0, 370.0).Shape()
        plate = BRepAlgoAPI_Cut(plate, ch).Shape()
    for x in (-160.0, 160.0):
        for y in (-100.0, 100.0):
            hole = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(x, y, -16.0), gp_Dir(0.0, 0.0, 1.0)), 4.2, 32.0).Shape()
            plate = BRepAlgoAPI_Cut(plate, hole).Shape()

    feats = extract_live_brep_features(plate, part_name='BatteryColdplate', material='aluminum_6061')
    assert feats.is_valid is True
    assert len(feats.bolt_holes) == 4
    assert feats.min_wall_thickness_mm == pytest.approx(9.0, abs=0.05)

    rep = run_live_brep_release_gate(
        plate,
        part_name='BatteryColdplate',
        material='aluminum_6061',
        policy=ReleaseGatePolicy(min_wall_mm=2.0, max_mass_kg=10.0),
    )
    rg03 = next(c for c in rep.checks if c.gate_id == 'RG-03')
    assert rg03.category == 'dfm_min_wall'
    assert rg03.passed is True
    assert rg03.measured == '9.00 mm'
    assert rep.verdict == 'GO'


@pytest.mark.occ
def test_occ_extract_live_brep_hollow_box_and_circular_flange_walls():
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    # Hollowed 280 x 200 x 110 mm box with 4.0 mm walls
    outer = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 280.0, 200.0, 110.0).Shape()
    inner = BRepPrimAPI_MakeBox(gp_Pnt(4.0, 4.0, 4.0), 272.0, 192.0, 102.0).Shape()
    hollow = BRepAlgoAPI_Cut(outer, inner).Shape()
    hollow_feats = extract_live_brep_features(hollow, part_name='FaradayBox', material='aluminum_6061')
    assert hollow_feats.min_wall_thickness_mm == pytest.approx(4.0, abs=0.05)

    # Circular flange: 180 mm OD, 80 mm ID, 26 mm thick, 6x Ø13 mm holes on 140 mm BCD
    disc = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)), 90.0, 26.0).Shape()
    bore = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0.0, 0.0, -2.0), gp_Dir(0.0, 0.0, 1.0)), 40.0, 30.0).Shape()
    flange = BRepAlgoAPI_Cut(disc, bore).Shape()
    for k in range(6):
        ang = 2.0 * math.pi * k / 6.0
        hole = BRepPrimAPI_MakeCylinder(
            gp_Ax2(gp_Pnt(70.0 * math.cos(ang), 70.0 * math.sin(ang), -2.0), gp_Dir(0.0, 0.0, 1.0)),
            6.5,
            30.0,
        ).Shape()
        flange = BRepAlgoAPI_Cut(flange, hole).Shape()
    flange_feats = extract_live_brep_features(flange, part_name='CircularFlange', material='steel_304')
    assert len(flange_feats.bolt_holes) == 6
    assert flange_feats.min_wall_thickness_mm == pytest.approx(13.5, abs=0.05)
