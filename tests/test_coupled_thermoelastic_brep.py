"""Tests for Live OCC B-Rep Thermoelastic Stress & Flange Growth Engine."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.fem.coupled_thermoelastic_brep import (
    ExtractedThermoelasticSpan,
    ThermoelasticSpec,
    analyze_brep_thermoelastic,
    solve_coupled_thermoelastic,
)


def test_pure_thermoelastic_and_zero_occ_import_hygiene():
    span = ExtractedThermoelasticSpan(length_mm=200.0, outer_dia_mm=140.0, thickness_mm=18.0, volume_mm3=280_000.0)
    al = solve_coupled_thermoelastic(span, ThermoelasticSpec(material='aluminum_6061', mating_material='steel_304', delta_t_bulk_k=100.0))
    ti = solve_coupled_thermoelastic(span, ThermoelasticSpec(material='titanium_ti64', mating_material='titanium_ti64', delta_t_bulk_k=100.0))
    assert al.free_axial_growth_mm > ti.free_axial_growth_mm > 0.0
    assert ti.differential_radial_growth_mm == pytest.approx(0.0)
    assert al.passes_thermoelastic_gate is True
    assert json.dumps(al.to_dict())

    with pytest.raises(ValueError, match='axial_restraint_factor'):
        ThermoelasticSpec(axial_restraint_factor=1.5)

    code = (
        'import sys, kenforma.fem.coupled_thermoelastic_brep; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_live_occ_flange_thermoelastic_cryo_vs_hot():
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    flange = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)), 80.0, 24.0).Shape()
    res = analyze_brep_thermoelastic(
        flange,
        ThermoelasticSpec(material='aluminum_6061', mating_material='invar_36', delta_t_bulk_k=150.0),
    )
    assert res.differential_radial_growth_mm > 0.2
    assert res.peak_combined_stress_mpa > 0.0
