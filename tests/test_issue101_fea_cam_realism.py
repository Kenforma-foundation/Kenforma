"""Tests for Issue #101: live-OCC FEA/CAM/release-gate diagnostics & realism."""

from __future__ import annotations

import json
import math
import subprocess
import sys
from pathlib import Path

import pytest

from kenforma.cam.coupled_cnc_cycle_brep import MachiningParams, estimate_cnc_cycle_cost
from kenforma.cam.coupled_five_axis_collision import (
    FiveAxisToolSpec,
    ToolPosePoint,
    check_brep_five_axis_collisions,
)
from kenforma.color import ColorRegistry
from kenforma.fem.coupled_bolted_joint_brep import analyze_brep_bolted_flange
from kenforma.fem.coupled_fracture_brep import resolve_fracture_material
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

REPO_ROOT = Path(__file__).resolve().parent.parent


def _make_billet_part(material: Material | None = None) -> Part:
    p = Part(
        name='BilletUpright',
        units=UnitSystem('mm', 'degree'),
        material=material or Material.aluminum(),
        registry=ColorRegistry(),
    )
    z0 = 0.0 * mm
    w, h = 130.0 * mm, 290.0 * mm

    @p.sketch(p.XY_plane)
    def body_sk(sk):
        sk.polyline([(z0, z0), (w, z0), (w, h), (z0, h)], name='outline')
        return sk

    p.extrude(body_sk, depth=76.0 * mm, name='Body')
    return p


def test_fracture_material_mapping_respects_part_material() -> None:
    al_part = _make_billet_part(Material.aluminum())
    rep_al = al_part.analyze('fracture', use_occ=False)
    assert rep_al.material_name == 'Al-6061-T6'

    st_part = _make_billet_part(Material.steel())
    rep_st = st_part.analyze('fracture', use_occ=False)
    assert rep_st.material_name == 'Steel-4140'

    ti_part = _make_billet_part(Material.titanium())
    rep_ti = ti_part.analyze('fracture', use_occ=False)
    assert rep_ti.material_name == 'Ti-6Al-4V'

    inc_part = _make_billet_part(Material.inconel())
    rep_inc = inc_part.analyze('fracture', use_occ=False)
    assert rep_inc.material_name == 'Inconel-718'

    assert resolve_fracture_material('Al-7075-T6').name == 'Al-7075-T6'


def test_cnc_cycle_aluminum_carbide_tool_wear_is_realistic() -> None:
    cfg = MachiningParams()
    assert cfg.taylor_tool_life_min >= 300.0
    # 130 x 290 x 76 mm billet with 60% material removed
    billet_vol = 134.0 * 294.0 * 80.0
    part_vol = 0.4 * billet_vol
    res = estimate_cnc_cycle_cost(
        part_volume_mm3=part_vol,
        billet_volume_mm3=billet_vol,
        surface_area_mm2=180_000.0,
        hole_count=8,
        batch_size=10,
    )
    assert res.material_name == 'Al-6061-T6'
    assert 0.0 < res.tool_wear_fraction < 0.25
    assert res.tool_wear_cost_usd < 12.0


def test_release_gate_cli_json_emits_per_check_breakdown(tmp_path: Path) -> None:
    part_file = tmp_path / 'upright.kenforma'
    part_file.write_text(
        '# Classification: UNCONTROLLED\n'
        'from kenforma.color import ColorRegistry\n'
        'from kenforma.part import Material, Part\n'
        'from kenforma.units import UnitSystem, mm\n'
        "part = Part(name='Upright', units=UnitSystem('mm', 'degree'), material=Material.aluminum(), registry=ColorRegistry())\n"
        '@part.sketch(part.XY_plane)\n'
        'def sk(s):\n'
        "    s.polyline([(0*mm, 0*mm), (130*mm, 0*mm), (130*mm, 290*mm), (0*mm, 290*mm)], name='o')\n"
        '    return s\n'
        "part.extrude(sk, depth=76*mm, name='Body')\n",
        encoding='utf-8',
    )
    proc = subprocess.run(
        [sys.executable, '-m', 'kenforma.runner', 'analyze', str(part_file), '--mode', 'release-gate', '--json'],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data['mode'] == 'release-gate'
    assert isinstance(data['check_results'], list)
    assert len(data['check_results']) == data['checks']
    assert isinstance(data['failed_checks'], list)
    assert isinstance(data['blockers'], list)
    assert all({'gate_id', 'category', 'passed', 'measured', 'requirement'} <= set(c) for c in data['check_results'])


@pytest.mark.occ
def test_live_occ_bolted_joint_clamp_fracture_material_and_five_axis_counts() -> None:
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    # 1. Bolted joint on 76 mm thick part -> clamp_thickness_mm == 76.0 (not 152.0)
    flange = BRepPrimAPI_MakeBox(130.0, 290.0, 76.0).Shape()
    for i in range(4):
        ang = i * 0.5 * math.pi
        hx, hy = 65.0 + 40.0 * math.cos(ang), 145.0 + 40.0 * math.sin(ang)
        hole = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(hx, hy, -1.0), gp_Dir(0.0, 0.0, 1.0)), 5.5, 78.0).Shape()
        flange = BRepAlgoAPI_Cut(flange, hole).Shape()
    bj = analyze_brep_bolted_flange(flange, external_axial_load_n=10_000.0, external_shear_load_n=2_500.0)
    assert bj.clamp_thickness_mm == pytest.approx(76.0, abs=0.2)

    # 2. Fracture --use-occ respects Part.material (Al-6061-T6, not hardcoded Al-7075-T6)
    al_part = _make_billet_part(Material.aluminum())
    frac = al_part.analyze('fracture', use_occ=True)
    assert frac.material_name == 'Al-6061-T6'

    # 3. FiveAxisCollisionReport: resolved_collisions counts actually resolved poses
    wall = BRepPrimAPI_MakeBox(gp_Pnt(10.0, -20.0, 0.0), gp_Pnt(40.0, 20.0, 80.0)).Shape()
    poses = [
        ToolPosePoint('RESOLVABLE', (2.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
        ToolPosePoint('BURIED', (25.0, 0.0, 10.0), (0.0, 0.0, 1.0)),
        ToolPosePoint('CLEAR', (-60.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
    ]
    rep = check_brep_five_axis_collisions(wall, poses, FiveAxisToolSpec(min_clearance_mm=1.5))
    assert rep.initial_collisions == 2
    assert rep.resolved_collisions == 1
    assert rep.remaining_collisions == 1
    assert rep.initial_collisions - rep.remaining_collisions == rep.resolved_collisions
    assert rep.all_collision_free is False
