"""Regression tests for Issue #171: Part.material in cnc_cycle & release-gate + CLI budgets."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

REPO_ROOT = Path(__file__).resolve().parent.parent


def _make_cube_part(material: Material, side_mm: float = 100.0) -> Part:
    part = Part(
        name='Cube100',
        units=UnitSystem('mm', 'degree'),
        material=material,
        registry=ColorRegistry(),
    )
    z0 = 0.0 * mm
    s = side_mm * mm

    @part.sketch(part.XY_plane)
    def cube_sk(sk):
        sk.polyline([(z0, z0), (s, z0), (s, s), (z0, s)], name='outline')
        return sk

    part.extrude(cube_sk, depth=s, name='Cube')
    return part


def _write_steel_cube_file(tmp_path: Path) -> Path:
    path = tmp_path / 'steel_cube_100mm.kenforma'
    path.write_text(
        '# Classification: UNCONTROLLED\n'
        'from kenforma.color import ColorRegistry\n'
        'from kenforma.part import Material, Part\n'
        'from kenforma.units import UnitSystem, mm\n'
        "part = Part(name='SteelCube100', units=UnitSystem('mm', 'degree'), "
        'material=Material.steel(), registry=ColorRegistry())\n'
        '@part.sketch(part.XY_plane)\n'
        'def sk(s):\n'
        "    s.polyline([(0*mm, 0*mm), (100*mm, 0*mm), (100*mm, 100*mm), (0*mm, 100*mm)], name='o')\n"
        '    return s\n'
        "part.extrude(sk, depth=100*mm, name='Cube')\n",
        encoding='utf-8',
    )
    return path


def test_cnc_cycle_respects_part_material_and_rates() -> None:
    al = _make_cube_part(Material.aluminum()).analyze('cnc_cycle', use_occ=False)
    st = _make_cube_part(Material.steel()).analyze('cnc_cycle', use_occ=False)
    ti = _make_cube_part(Material.titanium()).analyze('cnc_cycle', use_occ=False)
    inc = _make_cube_part(Material.inconel()).analyze('cnc_cycle', use_occ=False)

    assert 'Al' in al.material_name
    assert 'Steel' in st.material_name and 'Al' not in st.material_name
    assert 'Ti' in ti.material_name
    assert 'Inconel' in inc.material_name

    assert al.total_cycle_min < st.total_cycle_min < ti.total_cycle_min < inc.total_cycle_min
    assert al.tool_wear_fraction < st.tool_wear_fraction < ti.tool_wear_fraction < inc.tool_wear_fraction


def test_release_gate_respects_material_density_and_real_cnc_cost() -> None:
    steel_gate = _make_cube_part(Material.steel()).release_gate(use_occ=False)
    al_gate = _make_cube_part(Material.aluminum()).release_gate(use_occ=False)

    assert steel_gate.mass_kg == pytest.approx(7.85, abs=0.05)
    assert al_gate.mass_kg == pytest.approx(2.70, abs=0.05)
    assert steel_gate.unit_cost_usd > 0.0
    assert steel_gate.unit_cost_usd != 125.0
    assert steel_gate.unit_cost_usd != al_gate.unit_cost_usd

    override_gate = _make_cube_part(Material.steel()).release_gate(
        use_occ=False, unit_cost_usd=222.5
    )
    assert override_gate.unit_cost_usd == pytest.approx(222.5, abs=0.01)


def test_cli_release_gate_budget_overrides_and_cnc_material(tmp_path: Path) -> None:
    part_file = _write_steel_cube_file(tmp_path)

    cnc_proc = subprocess.run(
        [sys.executable, '-m', 'kenforma.runner', 'analyze', str(part_file), '--mode', 'cnc_cycle', '--json'],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert cnc_proc.returncode == 0, cnc_proc.stderr
    cnc_data = json.loads(cnc_proc.stdout)
    assert 'Steel' in cnc_data['material_name']

    rg_proc = subprocess.run(
        [sys.executable, '-m', 'kenforma.runner', 'analyze', str(part_file), '--mode', 'release-gate', '--json'],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert rg_proc.returncode == 0, rg_proc.stderr
    rg_data = json.loads(rg_proc.stdout)
    assert rg_data['mass_kg'] == pytest.approx(7.85, abs=0.05)
    assert rg_data['unit_cost_usd'] != 125.0
    assert rg_data['verdict'] == 'GO'

    mass_proc = subprocess.run(
        [
            sys.executable, '-m', 'kenforma.runner', 'analyze', str(part_file),
            '--mode', 'release-gate', '--max-mass-kg', '5.0', '--json',
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert mass_proc.returncode == 0, mass_proc.stderr
    mass_data = json.loads(mass_proc.stdout)
    assert mass_data['verdict'] == 'NO-GO'
    rg04 = next(c for c in mass_data['check_results'] if c['gate_id'] == 'RG-04')
    assert rg04['passed'] is False
    assert rg04['requirement'] == '<= 5.000 kg'

    co2_proc = subprocess.run(
        [
            sys.executable, '-m', 'kenforma.runner', 'analyze', str(part_file),
            '--mode', 'release-gate', '--max-carbon-kg', '1.0', '--json',
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert co2_proc.returncode == 0, co2_proc.stderr
    co2_data = json.loads(co2_proc.stdout)
    assert co2_data['verdict'] == 'NO-GO'
    rg05 = next(c for c in co2_data['check_results'] if c['gate_id'] == 'RG-05')
    assert rg05['passed'] is False
    assert rg05['requirement'] == '<= 1.00 kgCO2e'


@pytest.mark.occ
def test_live_occ_steel_cube_cnc_cycle_and_release_gate(tmp_path: Path) -> None:
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')
    steel_part = _make_cube_part(Material.steel())

    cnc = steel_part.analyze('cnc_cycle', use_occ=True)
    assert 'Steel' in cnc.material_name and 'Al' not in cnc.material_name

    gate = steel_part.release_gate(use_occ=True)
    assert gate.mass_kg == pytest.approx(7.85, abs=0.05)
    assert gate.unit_cost_usd != 125.0
    assert gate.verdict == 'GO'

    part_file = _write_steel_cube_file(tmp_path)
    proc = subprocess.run(
        [
            sys.executable, '-m', 'kenforma.runner', 'analyze', str(part_file),
            '--mode', 'release-gate', '--use-occ', '--max-mass-kg', '5.0', '--json',
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data['use_occ'] is True
    assert data['mass_kg'] == pytest.approx(7.85, abs=0.05)
    assert data['unit_cost_usd'] != 125.0
    assert data['verdict'] == 'NO-GO'
