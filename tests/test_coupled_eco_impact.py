"""Tests for Live OCC B-Rep ECO Change-Impact Analyzer."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.plm.coupled_eco_impact import (
    RevisionGeometrySnapshot,
    analyze_eco_change_impact,
    compare_brep_revisions_eco,
)


def test_pure_eco_impact_and_zero_occ_import_hygiene():
    rev_a = RevisionGeometrySnapshot('A', 100_000.0, 18_000.0, 0.270, (25.0, 20.0, 10.0), (50.0, 40.0, 20.0), 6, 0.0)
    rev_b = RevisionGeometrySnapshot('B', 120_000.0, 20_500.0, 0.324, (28.0, 20.0, 12.0), (55.0, 40.0, 22.0), 8, 1.5)
    eco = analyze_eco_change_impact(rev_a, rev_b, eco_id='ECO-42', part_number='KF-999')
    assert eco.impact_class == 'MAJOR'
    assert eco.datum_a_broken is True
    assert eco.tooling_recut_required is True
    assert eco.mass_delta_kg > 0.0
    assert eco.lca_co2_delta_kg > 0.0
    assert len(eco.sha256_seal) == 64
    assert json.dumps(eco.to_dict())

    with pytest.raises(ValueError, match='eco_id'):
        analyze_eco_change_impact(rev_a, rev_b, eco_id='')

    code = (
        'import sys, kenforma.plm.coupled_eco_impact; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_live_occ_rev_a_vs_rev_b_pocket_cut_eco_dossier():
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt

    rev_a = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 60.0, 40.0, 20.0).Shape()
    pocket = BRepPrimAPI_MakeBox(gp_Pnt(15.0, 10.0, 10.0), 30.0, 20.0, 12.0).Shape()
    rev_b = BRepAlgoAPI_Cut(rev_a, pocket).Shape()

    eco = compare_brep_revisions_eco(rev_a, rev_b, eco_id='ECO-LIGHT-01', part_number='KF-BRKT')
    assert eco.mass_delta_kg < 0.0
    assert eco.lca_co2_delta_kg < 0.0
    assert eco.datum_a_broken is False
    assert eco.tooling_recut_required is True
    assert eco.face_count_delta > 0
