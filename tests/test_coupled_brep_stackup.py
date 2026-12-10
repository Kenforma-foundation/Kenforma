"""Tests for Live OCC B-Rep Tolerance Stack-Up (Worst-Case, RSS & Monte-Carlo Cpk)."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.tolerance.coupled_brep_stackup import (
    StackupContributor,
    analyze_two_body_axial_clearance,
    run_brep_tolerance_stackup,
)


def test_pure_stackup_wc_rss_mc_and_zero_occ_import_hygiene():
    contribs = (
        StackupContributor('HousingBore', 50.0, 0.05, 0.05, sign=1),
        StackupContributor('BearingA', 24.5, 0.03, 0.03, sign=-1),
        StackupContributor('BearingB', 24.5, 0.03, 0.03, sign=-1),
    )
    res = run_brep_tolerance_stackup('AxialPlay', contribs, spec_min_mm=0.5, spec_max_mm=1.5, seed=7)
    assert res.nominal_gap_mm == pytest.approx(1.0)
    assert res.wc_min_mm == pytest.approx(0.89)
    assert res.wc_max_mm == pytest.approx(1.11)
    assert res.passes_wc is True
    assert res.passes_cpk is True
    assert res.cpk > 5.0
    assert res.yield_pct == pytest.approx(100.0)
    assert json.dumps(res.to_dict())

    with pytest.raises(ValueError, match='sign must be'):
        StackupContributor('Bad', 10.0, 0.1, 0.1, sign=0)

    code = (
        'import sys, kenforma.tolerance.coupled_brep_stackup; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_live_occ_two_body_axial_clearance_stackup():
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt

    housing = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 40.0, 40.0, 21.0).Shape()
    insert = BRepPrimAPI_MakeBox(gp_Pnt(5.0, 5.0, 0.0), 30.0, 30.0, 20.0).Shape()

    res = analyze_two_body_axial_clearance(housing, insert, axis=(0.0, 0.0, 1.0))
    assert res.nominal_gap_mm == pytest.approx(1.0, abs=1e-4)
    assert res.passes_wc is True
    assert res.passes_cpk is True
    assert res.yield_pct >= 99.9
