"""Tests for Live OCC B-Rep Fatigue Life Engine."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.fem.coupled_fatigue_brep import (
    FatigueSpec,
    StressSpectrumBlock,
    analyze_brep_fatigue,
    solve_coupled_fatigue,
)


def test_pure_fatigue_goodman_miner_and_zero_occ_import_hygiene():
    mild = (StressSpectrumBlock('Cruise', 70.0, 40.0, 5e5),)
    res_mild = solve_coupled_fatigue(mild, fillet_radius_mm=4.0, section_height_mm=20.0)
    assert res_mild.passes_fatigue_gate is True
    assert res_mild.goodman_sf > res_mild.soderberg_sf > 1.5
    assert res_mild.miner_damage_sum < 0.1
    assert json.dumps(res_mild.to_dict())

    severe = (StressSpectrumBlock('Overload', 260.0, 120.0, 2e5),)
    res_sev = solve_coupled_fatigue(severe, fillet_radius_mm=0.5, section_height_mm=20.0)
    assert res_sev.kf_fatigue > res_mild.kf_fatigue
    assert res_sev.goodman_sf < res_mild.goodman_sf
    assert res_sev.passes_fatigue_gate is False

    with pytest.raises(KeyError, match='Unknown material'):
        FatigueSpec(material='glass')

    code = (
        'import sys, kenforma.fem.coupled_fatigue_brep; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_live_occ_bracket_fatigue_analysis():
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt

    bar = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 120.0, 24.0, 16.0).Shape()
    spectrum = (
        StressSpectrumBlock('Normal', 80.0, 50.0, 1e6),
        StressSpectrumBlock('Gust', 130.0, 60.0, 5e4),
    )
    res = analyze_brep_fatigue(bar, spectrum, FatigueSpec(material='titanium_ti64'))
    assert res.endurance_limit_se_mpa > 200.0
    assert res.passes_fatigue_gate is True
