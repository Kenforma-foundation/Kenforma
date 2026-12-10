"""Tests for Sprint 22 Track 3 — FEM v5 Pressure Vessel & Lamé Thick-Wall Engine.

Covers:
- Fresh-subprocess zero-OCC / zero-PyQt6 / zero-OpenGL / zero-gmsh probe
- Cylindrical hoop == 2 * axial & spherical hoop == axial membrane stresses
- ASME BPVC Sec VIII Div 1 (UG-27) ``t_min`` & MAWP exact roundtrip
- Lamé thick-wall convergence to thin-wall as ``t / R -> 0``
- External-pressure compressive hoop stress & boundary conditions
- Pint ``TypeError`` refusals & mixed inch/mm equivalence
"""

from __future__ import annotations

import subprocess
import sys

import pytest

from kenforma.fem.pressure_vessels import (
    ThickWallLameResult,
    ThinWallVesselResult,
    analyze_thick_wall_lame,
    analyze_thin_wall_vessel,
)
from kenforma.units import inch, mm


def test_pressure_vessels_zero_occ_qt_gmsh_probe():
    code = (
        'import sys\n'
        'class _BlockHeavy:\n'
        '    def find_spec(self, name, path=None, target=None):\n'
        '        for p in ("OCC", "PyQt6", "OpenGL", "gmsh"):\n'
        '            if name == p or name.startswith(p + "."):\n'
        '                raise ImportError(f"{p} blocked")\n'
        'sys.meta_path.insert(0, _BlockHeavy())\n'
        'from kenforma.fem.pressure_vessels import (\n'
        '    analyze_thin_wall_vessel, analyze_thick_wall_lame,\n'
        ')\n'
        'assert callable(analyze_thin_wall_vessel) and callable(analyze_thick_wall_lame)\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_thin_wall_cylindrical_and_spherical_asme_ug27():
    cyl = analyze_thin_wall_vessel(
        500.0 * mm, 10.0 * mm, internal_pressure_mpa=2.0,
        vessel_type='cylindrical', allowable_stress_mpa=138.0, weld_efficiency=0.85,
    )
    assert isinstance(cyl, ThinWallVesselResult)
    assert cyl.thin_wall_valid is True
    assert cyl.hoop_stress_mpa == pytest.approx(100.0)
    assert cyl.axial_stress_mpa == pytest.approx(50.0)
    assert cyl.hoop_stress_mpa == pytest.approx(2.0 * cyl.axial_stress_mpa)
    assert cyl.passed is True
    assert cyl.to_dict()['vessel_type'] == 'cylindrical'

    # Roundtrip: evaluating at t = asme_t_min_mm yields MAWP == internal_pressure_mpa
    cyl_min = analyze_thin_wall_vessel(
        500.0 * mm, cyl.asme_t_min_mm * mm, internal_pressure_mpa=2.0,
        vessel_type='cylindrical', allowable_stress_mpa=138.0, weld_efficiency=0.85,
    )
    assert cyl_min.asme_mawp_mpa == pytest.approx(2.0, rel=1e-9)
    assert cyl_min.safety_factor == pytest.approx(1.0, rel=1e-9)

    sph = analyze_thin_wall_vessel(500.0 * mm, 10.0 * mm, internal_pressure_mpa=2.0, vessel_type='spherical')
    assert sph.hoop_stress_mpa == pytest.approx(sph.axial_stress_mpa)
    assert sph.hoop_stress_mpa == pytest.approx(50.0)
    assert sph.asme_mawp_mpa > cyl.asme_mawp_mpa


def test_lame_thick_wall_boundary_conditions_convergence_and_external_pressure():
    # Exact boundary conditions: sigma_r(ri) == -pi, sigma_r(ro) == -po
    lame = analyze_thick_wall_lame(50.0 * mm, 80.0 * mm, internal_pressure_mpa=40.0, external_pressure_mpa=5.0)
    assert isinstance(lame, ThickWallLameResult)
    assert lame.inner.radial_stress_mpa == pytest.approx(-40.0, rel=1e-9)
    assert lame.outer.radial_stress_mpa == pytest.approx(-5.0, rel=1e-9)
    assert lame.inner.hoop_stress_mpa > lame.outer.hoop_stress_mpa > 0.0
    assert lame.radial_displacement_inner_mm > 0.0
    assert lame.to_dict()['end_condition'] == 'closed'

    # As t/R -> 0 (R=1000 mm, t=1 mm), Lamé hoop converges to thin-wall PR/t = 1000 * P
    thin_lame = analyze_thick_wall_lame(1000.0 * mm, 1001.0 * mm, internal_pressure_mpa=1.0)
    assert thin_lame.mid.hoop_stress_mpa == pytest.approx(1000.0, rel=2e-3)

    # Pure external pressure yields compressive (negative) hoop stress & inward displacement
    ext = analyze_thick_wall_lame(50.0 * mm, 70.0 * mm, internal_pressure_mpa=0.0, external_pressure_mpa=20.0)
    assert ext.inner.hoop_stress_mpa < 0.0
    assert ext.radial_displacement_inner_mm < 0.0

    # Inch/mm equivalence
    ext_in = analyze_thick_wall_lame(
        (50.0 / 25.4) * inch, (70.0 / 25.4) * inch, internal_pressure_mpa=0.0, external_pressure_mpa=20.0
    )
    assert ext_in.inner.hoop_stress_mpa == pytest.approx(ext.inner.hoop_stress_mpa, rel=1e-6)


def test_pressure_vessel_pint_and_validation_refusals():
    with pytest.raises(TypeError):
        analyze_thin_wall_vessel(500.0, 10.0 * mm, 2.0)
    with pytest.raises(TypeError):
        analyze_thick_wall_lame(50.0 * mm, 80.0, 10.0)
    with pytest.raises(ValueError):
        analyze_thick_wall_lame(80.0 * mm, 50.0 * mm, 10.0)
    with pytest.raises(ValueError):
        analyze_thin_wall_vessel(100.0 * mm, 5.0 * mm, 1.0, vessel_type='conical')
