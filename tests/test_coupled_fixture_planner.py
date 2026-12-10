"""Tests for Live OCC B-Rep 3-2-1 Workholding Fixture Planner."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.cam.coupled_fixture_planner import (
    FixtureCuttingLoadSpec,
    plan_321_fixture_from_bbox,
    plan_brep_321_fixture,
)


def test_pure_321_fixture_stability_and_zero_occ_import_hygiene():
    res = plan_321_fixture_from_bbox((0.0, 0.0, 0.0), (120.0, 80.0, 25.0), spec=FixtureCuttingLoadSpec(applied_clamp_force_each_n=5000.0))
    assert len(res.locators) == 6
    assert sum(1 for loc in res.locators if loc.datum == 'A') == 3
    assert sum(1 for loc in res.locators if loc.datum == 'B') == 2
    assert sum(1 for loc in res.locators if loc.datum == 'C') == 1
    assert res.passes_fixture_gate is True
    assert res.governing_stability_sf >= 1.5
    assert json.dumps(res.to_dict())

    weak = plan_321_fixture_from_bbox((0.0, 0.0, 0.0), (120.0, 80.0, 25.0), spec=FixtureCuttingLoadSpec(applied_clamp_force_each_n=500.0))
    assert weak.passes_fixture_gate is False

    code = (
        'import sys, kenforma.cam.coupled_fixture_planner; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_live_occ_billet_321_fixture_plan():
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt

    billet = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 150.0, 90.0, 30.0).Shape()
    plan = plan_brep_321_fixture(billet, part_name='AeroRib', spec=FixtureCuttingLoadSpec(applied_clamp_force_each_n=5000.0))
    assert plan.passes_fixture_gate is True
    assert plan.tool_clamp_clearance_ok is True
    assert len(plan.locators) == 6
