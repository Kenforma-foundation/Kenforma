"""Tests for Live OCC B-Rep PLM GO/NO-GO Release Gate."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.analysis.geom_engine_bridge import LiveBRepFeatures
from kenforma.plm.coupled_release_gate import (
    ReleaseGatePolicy,
    evaluate_release_gate_from_features,
    run_live_brep_release_gate,
)


def test_release_gate_go_nogo_and_zero_occ_import_hygiene():
    good_feats = LiveBRepFeatures(
        part_name='AvionicsMount',
        material='aluminum_6061',
        is_valid=True,
        volume_mm3=120000.0,
        surface_area_mm2=24000.0,
        mass_kg=0.324,
        bbox_size_mm=(100.0, 60.0, 20.0),
        center_of_mass_mm=(50.0, 30.0, 10.0),
        planar_face_count=6,
        cylindrical_face_count=0,
        bolt_holes=(),
        bolt_circle_diameter_mm=0.0,
        min_wall_thickness_mm=4.0,
    )
    go_rep = evaluate_release_gate_from_features(good_feats, unit_cost_usd=95.0)
    assert go_rep.verdict == 'GO'
    assert go_rep.passed_checks == go_rep.total_checks
    assert len(go_rep.sha256_seal) == 64
    assert json.dumps(go_rep.to_dict())

    # Over-budget mass & thin wall -> NO-GO with explicit blockers
    nogo_rep = evaluate_release_gate_from_features(
        good_feats,
        policy=ReleaseGatePolicy(min_wall_mm=6.0, max_mass_kg=0.2),
    )
    assert nogo_rep.verdict == 'NO-GO'
    assert len(nogo_rep.blockers) >= 2

    with pytest.raises(ValueError, match='stage must be'):
        ReleaseGatePolicy(stage='INVALID')

    code = (
        'import sys, kenforma.plm.coupled_release_gate; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_live_occ_release_gate_produces_go_verdict():
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt

    block = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 80.0, 50.0, 15.0).Shape()
    rep = run_live_brep_release_gate(block, part_name='FlightBlock', material='aluminum_6061', unit_cost_usd=110.0)
    assert rep.verdict == 'GO'
    assert rep.passed_checks == 7
    assert rep.mass_kg > 0.1
    assert rep.net_co2_kg > 0.0
