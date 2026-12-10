"""Tests for Mechanical Toolbox: Planetary & Cycloidal Gearbox Assembly."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.toolbox.planetary_cycloidal import (
    CycloidalDriveSpec,
    PlanetaryGearsetSpec,
    analyze_cycloidal_drive,
    analyze_planetary_gearset,
)
from kenforma.units import degree, inch, mm


def test_import_has_zero_occ_pyqt_opengl_footprint() -> None:
    """Importing planetary_cycloidal in a fresh interpreter pulls zero OCC/Qt/GL."""
    code = (
        'import sys\n'
        'import kenforma.toolbox.planetary_cycloidal\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_planetary_gearset_assembly_willis_efficiency_and_backlash() -> None:
    """Verify coaxial Z_r, equal spacing, tip clearance, Willis efficiency > basic, backlash."""
    spec = PlanetaryGearsetSpec(
        module=2.0 * mm, z_sun=18, z_planet=15, num_planets=3,
        input_torque_nm=30.0, mode='ring_fixed',
    )
    res = analyze_planetary_gearset(spec)
    assert res.z_ring == 48
    assert res.equal_spacing_ok is True  # (18 + 48) % 3 == 0
    assert res.tip_clearance_ok is True
    assert res.assembly_feasible is True
    assert res.gear_ratio == pytest.approx(1.0 + 48.0 / 18.0, rel=1e-9)
    assert res.planetary_efficiency > res.basic_mesh_efficiency
    assert res.output_backlash_arcmin > 0.0

    # Non-divisible planet count fails equal_spacing_ok
    bad_space = PlanetaryGearsetSpec(2.0 * mm, 18, 15, num_planets=4, input_torque_nm=30.0)
    assert analyze_planetary_gearset(bad_space).equal_spacing_ok is False

    # Too many large planets fail adjacent tip clearance
    crowded = PlanetaryGearsetSpec(2.0 * mm, 12, 18, num_planets=6, input_torque_nm=30.0)
    assert analyze_planetary_gearset(crowded).tip_clearance_ok is False

    payload = json.loads(json.dumps(res.to_dict()))
    assert payload['z_ring'] == 48


def test_cycloidal_drive_ratio_undercut_hertz_and_inch_parity() -> None:
    """Verify cycloidal ratio Z_p/(Z_p-Z_c), undercut detection, Hertz stress, and inch parity."""
    spec_mm = CycloidalDriveSpec(
        num_ring_pins=12, num_cycloid_lobes=11,
        pin_circle_radius=50.8 * mm, pin_radius=5.08 * mm,
        eccentricity=2.54 * mm, disc_width=12.7 * mm,
        output_torque_nm=120.0, num_discs=2,
    )
    spec_in = CycloidalDriveSpec(
        num_ring_pins=12, num_cycloid_lobes=11,
        pin_circle_radius=2.0 * inch, pin_radius=0.2 * inch,
        eccentricity=0.1 * inch, disc_width=0.5 * inch,
        output_torque_nm=120.0, num_discs=2,
    )
    r_mm = analyze_cycloidal_drive(spec_mm)
    r_in = analyze_cycloidal_drive(spec_in)

    assert r_mm.pin_ratio == pytest.approx(12.0, rel=1e-9)
    assert r_mm.disc_ratio == pytest.approx(11.0, rel=1e-9)
    assert r_mm.undercut_risk is False
    assert r_mm.hertz_contact_stress_mpa > 0.0
    assert r_in.hertz_contact_stress_mpa == pytest.approx(r_mm.hertz_contact_stress_mpa, rel=1e-9)

    # Oversized pin radius triggers undercut_risk
    undercut_spec = CycloidalDriveSpec(
        num_ring_pins=12, num_cycloid_lobes=11,
        pin_circle_radius=50.0 * mm, pin_radius=16.0 * mm,
        eccentricity=3.2 * mm, disc_width=12.0 * mm,
        output_torque_nm=120.0,
    )
    r_uc = analyze_cycloidal_drive(undercut_spec)
    assert r_uc.undercut_risk is True
    assert r_uc.passes_geometry is False

    payload = json.loads(json.dumps(r_mm.to_dict()))
    assert payload['pin_ratio'] == pytest.approx(12.0, rel=1e-6)


def test_refusals_pint_types_and_invalid_parameters() -> None:
    """Verify strict Pint TypeError and ValueError refusals."""
    with pytest.raises(TypeError):
        PlanetaryGearsetSpec(2.0, 18, 15, 3, 30.0)
    with pytest.raises(TypeError):
        PlanetaryGearsetSpec(2.0 * degree, 18, 15, 3, 30.0)
    with pytest.raises(ValueError, match='mode'):
        PlanetaryGearsetSpec(2.0 * mm, 18, 15, 3, 30.0, mode='floating')

    with pytest.raises(TypeError):
        CycloidalDriveSpec(12, 11, 50.0, 5.0 * mm, 2.5 * mm, 12.0 * mm, 100.0)
    with pytest.raises(ValueError, match='Short-width coefficient'):
        CycloidalDriveSpec(12, 11, 50.0 * mm, 5.0 * mm, 5.0 * mm, 12.0 * mm, 100.0)
    with pytest.raises(ValueError, match='num_cycloid_lobes'):
        CycloidalDriveSpec(12, 12, 50.0 * mm, 5.0 * mm, 2.5 * mm, 12.0 * mm, 100.0)
