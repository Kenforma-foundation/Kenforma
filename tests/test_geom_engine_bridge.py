"""Tests for Geometry-Coupled Engine Bridge (Live B-Rep -> Flange, LCA, ERP BOM & FAIR)."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.analysis.geom_engine_bridge import (
    CylindricalHoleInfo,
    LiveBRepFeatures,
    extract_live_brep_features,
    run_geometry_coupled_analysis,
)


def test_pure_bridge_coupling_and_zero_occ_import_hygiene():
    feats = LiveBRepFeatures(
        part_name='SyntheticFlange',
        material='aluminum_6061',
        is_valid=True,
        volume_mm3=450000.0,
        surface_area_mm2=62000.0,
        mass_kg=1.215,
        bbox_size_mm=(180.0, 180.0, 28.0),
        center_of_mass_mm=(0.0, 0.0, 14.0),
        planar_face_count=2,
        cylindrical_face_count=10,
        bolt_holes=tuple(
            CylindricalHoleInfo(14.0, (70.0 * math.cos(k * math.pi / 4), 70.0 * math.sin(k * math.pi / 4)), 70.0)
            for k in range(8)
        ),
        bolt_circle_diameter_mm=140.0,
        min_wall_thickness_mm=13.0,
    )
    bundle = run_geometry_coupled_analysis(feats, design_pressure_mpa=4.0)
    assert bundle.fair_passed is True
    assert bundle.fair_total_chars == 3
    assert bundle.lca.net_lifecycle_kgco2e > 0.0
    assert bundle.erp_bom.total_mass_kg == pytest.approx(1.215, rel=1e-4)
    assert bundle.flange_result is not None
    assert bundle.flange_result.assembly_bolt_load_kn > 0.0
    assert json.dumps(bundle.to_dict())

    code = (
        'import sys, kenforma.analysis.geom_engine_bridge; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_live_occ_flange_extraction_feeds_all_four_engines():
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    # Build a 180 mm OD, 80 mm ID, 26 mm thick flange with 6x M12 clearance holes on 140 mm BCD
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

    feats = extract_live_brep_features(flange, part_name='LiveOCCFlange', material='steel_304')
    assert feats.is_valid is True
    assert feats.volume_mm3 > 0.0
    assert feats.mass_kg > 0.5
    assert len(feats.bolt_holes) == 6
    assert feats.bolt_circle_diameter_mm == pytest.approx(140.0, abs=0.5)

    bundle = run_geometry_coupled_analysis(feats, design_pressure_mpa=5.0)
    assert bundle.fair_passed is True
    assert bundle.flange_result is not None
    assert bundle.flange_result.seating_gasket_stress_mpa > 0.0
    assert bundle.lca.net_lifecycle_kgco2e > 0.0
    assert bundle.erp_bom.total_mass_kg == pytest.approx(feats.mass_kg, rel=1e-4)
