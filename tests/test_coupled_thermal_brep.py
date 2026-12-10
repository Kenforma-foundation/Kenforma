"""Tests for Live OCC B-Rep Thermal Resistance Network & Lumped-Capacitance Solver."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.fem.coupled_thermal_brep import (
    ExtractedThermalGeometry,
    ThermalBRepBoundarySpec,
    analyze_brep_thermal,
    solve_thermal_network,
)


def test_pure_thermal_network_and_zero_occ_import_hygiene():
    geom = ExtractedThermalGeometry(
        volume_mm3=180000.0,
        total_surface_area_mm2=65000.0,
        source_contact_area_mm2=6000.0,
        convective_area_mm2=59000.0,
        conduction_length_mm=15.0,
        characteristic_length_mm=3.05,
    )
    al = solve_thermal_network(geom, ThermalBRepBoundarySpec(material='aluminum_6061', heat_load_w=40.0))
    cu = solve_thermal_network(geom, ThermalBRepBoundarySpec(material='copper_c110', heat_load_w=40.0))
    assert al.lumped_valid is True
    assert cu.r_conduction_k_w < al.r_conduction_k_w
    assert al.passes_thermal_limit is True
    assert al.temp_at_duration_c < al.steady_peak_temp_c + 1e-6
    assert json.dumps(al.to_dict())

    with pytest.raises(KeyError, match='Unknown material'):
        ThermalBRepBoundarySpec(material='unobtainium')

    code = (
        'import sys, kenforma.fem.coupled_thermal_brep; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_live_occ_finned_heatsink_reduces_steady_temp_vs_plain_block():
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Fuse
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt

    plain = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 80.0, 60.0, 12.0).Shape()
    finned = plain
    for i in range(6):
        fin = BRepPrimAPI_MakeBox(gp_Pnt(4.0 + i * 13.0, 0.0, 12.0), 4.0, 60.0, 24.0).Shape()
        finned = BRepAlgoAPI_Fuse(finned, fin).Shape()

    spec = ThermalBRepBoundarySpec(material='aluminum_6061', heat_load_w=50.0, convection_h_w_m2k=40.0)
    res_plain = analyze_brep_thermal(plain, spec)
    res_finned = analyze_brep_thermal(finned, spec)

    assert res_finned.geometry.convective_area_mm2 > 2.0 * res_plain.geometry.convective_area_mm2
    assert res_finned.steady_peak_temp_c < res_plain.steady_peak_temp_c
    assert res_finned.passes_thermal_limit is True
