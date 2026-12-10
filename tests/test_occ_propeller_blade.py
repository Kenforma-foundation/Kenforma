"""Tests for OCC Wind-Turbine / Propeller Blade Multi-Station Twisted Loft & BEM Solver."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import pytest

from kenforma.physics.occ_propeller_blade import (
    PropellerBladeSpec,
    analyze_propeller_bem,
    build_propeller_blade_occ,
)
from kenforma.units import inch, mm


def test_zero_occ_qt_gl_import_probe() -> None:
    """Importing occ_propeller_blade must pull zero OCC, PyQt6, or OpenGL."""
    code = (
        "import sys; "
        "import kenforma.physics.occ_propeller_blade as pb; "
        "bad = [m for m in sys.modules if m.startswith(('OCC', 'PyQt6', 'OpenGL'))]; "
        "assert not bad, f'Forbidden imports loaded: {bad}'"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_bem_cruise_aerodynamics_and_dimensionless_identity() -> None:
    """Cruise BEM produces positive thrust/power, valid eta = J*C_T/C_P, and centrifugal pull."""
    spec = PropellerBladeSpec(
        hub_radius=40.0 * mm,
        tip_radius=250.0 * mm,
        root_chord=42.0 * mm,
        tip_chord=20.0 * mm,
        root_pitch_deg=34.0,
        tip_pitch_deg=14.0,
        num_blades=3,
        naca_code="4412",
        rpm=4200.0,
        freestream_velocity_m_s=18.0,
    )
    res = analyze_propeller_bem(spec)
    assert res.thrust_n > 0.0
    assert res.torque_nm > 0.0
    assert res.shaft_power_w > 0.0
    assert 0.0 < res.propulsive_efficiency < 1.0
    assert res.propulsive_efficiency == pytest.approx(res.advance_ratio_j * res.ct / res.cp, rel=1e-9)
    assert 0.1 < res.tip_mach < 0.8
    assert res.centrifugal_root_force_n > 0.0
    assert len(res.stations) == spec.n_stations

    payload = json.loads(json.dumps(res.to_dict()))
    assert len(payload["stations"]) == spec.n_stations
    assert payload["thrust_n"] == pytest.approx(res.thrust_n)


def test_bem_rpm_scaling_and_static_hover() -> None:
    """Higher RPM increases thrust, power, tip Mach & root pull; hover gives eta == 0."""
    low = analyze_propeller_bem(PropellerBladeSpec(rpm=3200.0, freestream_velocity_m_s=15.0))
    high = analyze_propeller_bem(PropellerBladeSpec(rpm=5000.0, freestream_velocity_m_s=15.0))

    assert high.thrust_n > low.thrust_n
    assert high.shaft_power_w > low.shaft_power_w
    assert high.tip_mach > low.tip_mach
    assert high.centrifugal_root_force_n > low.centrifugal_root_force_n

    hover = analyze_propeller_bem(PropellerBladeSpec(rpm=4000.0, freestream_velocity_m_s=0.0))
    assert hover.thrust_n > 0.0
    assert hover.advance_ratio_j == 0.0
    assert hover.propulsive_efficiency == 0.0


def test_pint_inch_mm_parity() -> None:
    """Specifying rotor radii & chords in inches matches millimeters identically."""
    r_mm = analyze_propeller_bem(
        PropellerBladeSpec(
            hub_radius=25.4 * mm,
            tip_radius=254.0 * mm,
            root_chord=50.8 * mm,
            tip_chord=25.4 * mm,
        )
    )
    r_in = analyze_propeller_bem(
        PropellerBladeSpec(
            hub_radius=1.0 * inch,
            tip_radius=10.0 * inch,
            root_chord=2.0 * inch,
            tip_chord=1.0 * inch,
        )
    )
    assert r_in.thrust_n == pytest.approx(r_mm.thrust_n, rel=1e-9)
    assert r_in.torque_nm == pytest.approx(r_mm.torque_nm, rel=1e-9)
    assert r_in.centrifugal_root_force_n == pytest.approx(r_mm.centrifugal_root_force_n, rel=1e-9)


def test_validation_refusals() -> None:
    """Bare floats raise TypeError; invalid geometry/operating values raise ValueError."""
    with pytest.raises(TypeError, match="Pint length Quantity"):
        analyze_propeller_bem(PropellerBladeSpec(tip_radius=250.0))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="tip_radius"):
        analyze_propeller_bem(PropellerBladeSpec(hub_radius=250.0 * mm, tip_radius=200.0 * mm))
    with pytest.raises(ValueError, match="num_blades"):
        analyze_propeller_bem(PropellerBladeSpec(num_blades=0))
    with pytest.raises(ValueError, match="rpm"):
        analyze_propeller_bem(PropellerBladeSpec(rpm=-100.0))
    with pytest.raises(ValueError, match="n_loft_stations"):
        build_propeller_blade_occ(PropellerBladeSpec(), n_loft_stations=1)


@pytest.mark.occ
def test_occ_propeller_blade_loft_validity_volume_and_step(tmp_path: Path) -> None:
    """Multi-station twisted NACA loft builds a valid OCC solid with accurate volume & STEP."""
    spec = PropellerBladeSpec(
        hub_radius=40.0 * mm,
        tip_radius=250.0 * mm,
        root_chord=42.0 * mm,
        tip_chord=20.0 * mm,
        root_pitch_deg=34.0,
        tip_pitch_deg=14.0,
        naca_code="4412",
    )
    step_file = tmp_path / "prop_blade.step"
    res = build_propeller_blade_occ(spec, n_loft_stations=6, n_points_per_surface=20, step_out=step_file)

    assert res.valid is True
    assert res.n_loft_stations == 6
    assert res.solid_volume_mm3 > 0.0
    assert res.solid_volume_mm3 == pytest.approx(res.bem_result.blade_volume_est_mm3, rel=0.05)

    _xmin, _ymin, zmin, _xmax, _ymax, zmax = res.bbox_mm
    assert zmin == pytest.approx(40.0, abs=0.5)
    assert zmax == pytest.approx(250.0, abs=0.5)
    assert step_file.exists() and step_file.stat().st_size > 1000

    payload = json.loads(json.dumps(res.to_dict()))
    assert payload["valid"] is True
    assert payload["solid_volume_mm3"] == pytest.approx(res.solid_volume_mm3)
