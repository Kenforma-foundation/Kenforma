"""Tests for Live OCC B-Rep Internal Flow & Cavitation Engine."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.physics.coupled_internal_flow_brep import (
    ExtractedFluidPassage,
    InternalFlowSpec,
    analyze_brep_internal_flow,
    solve_internal_flow,
)


def test_pure_internal_flow_and_zero_occ_import_hygiene():
    passage = ExtractedFluidPassage(
        fluid_volume_mm3=31415.9,
        total_surface_area_mm2=12880.5,
        flow_length_mm=400.0,
        mean_cross_section_mm2=78.54,
        hydraulic_diameter_mm=10.0,
        estimated_bend_count=2,
    )
    res = solve_internal_flow(passage, InternalFlowSpec(volumetric_flow_lpm=12.0))
    assert res.reynolds_number > 10000.0
    assert res.flow_regime == 'turbulent'
    assert res.total_dp_kpa > res.major_dp_kpa > 0.0
    assert res.cavitation_ok is True
    assert json.dumps(res.to_dict())

    with pytest.raises(ValueError, match='volumetric_flow_lpm'):
        InternalFlowSpec(volumetric_flow_lpm=0.0)

    code = (
        'import sys, kenforma.physics.coupled_internal_flow_brep; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_live_occ_narrow_tube_has_much_higher_dp_than_wide_tube():
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    narrow = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)), 4.0, 250.0).Shape()
    wide = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)), 8.0, 250.0).Shape()

    spec = InternalFlowSpec(volumetric_flow_lpm=15.0)
    r_narrow = analyze_brep_internal_flow(narrow, spec)
    r_wide = analyze_brep_internal_flow(wide, spec)

    assert r_narrow.passage.hydraulic_diameter_mm == pytest.approx(8.0, abs=0.2)
    assert r_wide.passage.hydraulic_diameter_mm == pytest.approx(16.0, abs=0.2)
    assert r_narrow.total_dp_kpa > 10.0 * r_wide.total_dp_kpa
