"""Tests for Hero Assembly v3: OCC centrifugal compressor / turbocharger package."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.assembly.hero_turbocharger import (
    OCCTurbochargerResult,
    TurbochargerSizingResult,
    build_turbocharger_rotor_occ,
    size_turbocharger,
)
from kenforma.units import inch, mm


def test_zero_occ_qt_opengl_import_probe():
    code = (
        'import sys\n'
        'from kenforma.assembly.hero_turbocharger import size_turbocharger, build_turbocharger_rotor_occ\n'
        'assert callable(build_turbocharger_rotor_occ)\n'
        'bad = [m for m in sys.modules if m == "OCC" or m.startswith(("OCC.", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr + proc.stdout


def test_turbocharger_aerothermal_stress_critical_speed_and_bom():
    res = size_turbocharger(
        impeller_tip_diameter=64.0 * mm,
        impeller_hub_diameter=20.0 * mm,
        turbine_diameter=58.0 * mm,
        shaft_diameter=10.0 * mm,
        bearing_span=55.0 * mm,
        rpm=95000.0,
        mass_flow_kg_s=0.22,
        impeller_alloy='ti6al4v',
    )
    assert isinstance(res, TurbochargerSizingResult)
    assert res.pressure_ratio > 1.8
    assert 0.5 < res.tip_mach < 1.2
    assert res.compressor_power_kw > 10.0
    assert res.blade_safety_factor > 1.5
    assert res.first_critical_speed_rpm > res.rpm
    assert res.bearing_dn_ok is True
    assert res.passes_design is True
    assert len(res.bom) == 5

    md = res.to_markdown()
    assert 'Turbocharger Engineering Dossier' in md
    assert 'TC-IMP-002' in md
    assert json.loads(json.dumps(res.to_dict()))['passes_design'] is True


def test_inch_pint_parity_and_validation_refusals():
    r_mm = size_turbocharger(impeller_tip_diameter=50.8 * mm, impeller_hub_diameter=19.05 * mm, rpm=80000.0)
    r_in = size_turbocharger(impeller_tip_diameter=2.0 * inch, impeller_hub_diameter=0.75 * inch, rpm=80000.0)
    assert r_in.pressure_ratio == pytest.approx(r_mm.pressure_ratio, rel=1e-6)
    assert r_in.blade_centrifugal_stress_mpa == pytest.approx(r_mm.blade_centrifugal_stress_mpa, rel=1e-6)

    with pytest.raises(TypeError, match='Pint length Quantity'):
        size_turbocharger(impeller_tip_diameter=64.0)
    with pytest.raises(ValueError, match='impeller_hub_diameter'):
        size_turbocharger(impeller_tip_diameter=50.0 * mm, impeller_hub_diameter=55.0 * mm)
    with pytest.raises(ValueError, match='Unknown impeller_alloy'):
        size_turbocharger(impeller_alloy='unobtainium')


@pytest.mark.occ
def test_occ_turbocharger_rotor_valid_volume_and_bbox():
    res = build_turbocharger_rotor_occ(
        impeller_tip_diameter=64.0 * mm,
        impeller_hub_diameter=20.0 * mm,
        turbine_diameter=58.0 * mm,
        shaft_diameter=10.0 * mm,
        bearing_span=55.0 * mm,
        rpm=95000.0,
        n_blades=8,
        blade_thickness=1.6 * mm,
    )
    assert isinstance(res, OCCTurbochargerResult)
    assert res.valid is True
    assert res.part_count == 11
    assert res.total_volume_mm3 > 0.0

    # Verify shaft + impeller hub + 8 blades + turbine wheel positive volume sum
    vol_shaft = math.pi * (5.0 ** 2) * 95.0
    vol_blade = 8.0 * (21.5 * 1.6 * 12.0)
    assert res.total_volume_mm3 > vol_shaft + vol_blade

    xmin, ymin, zmin, xmax, ymax, zmax = res.bbox_mm
    assert (xmax - xmin) == pytest.approx(64.0, abs=1.0)
    assert (zmax - zmin) == pytest.approx(95.0, abs=1.0)
    assert res.to_dict()['valid'] is True
