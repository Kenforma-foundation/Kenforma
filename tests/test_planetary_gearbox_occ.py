"""Tests for the parametric OCC B-Rep planetary gearbox hero assembly."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.drawing.tables import BOMTable
from kenforma.toolbox.planetary_gearbox_occ import (
    PlanetaryGearboxBRepResult,
    PlanetaryGearboxSpec,
    build_planetary_gearbox_assembly,
)
from kenforma.units import degree, inch, mm


# ---------------------------------------------------------------------------
# Plain-tier (zero-OCC) tests
# ---------------------------------------------------------------------------


def test_zero_occ_qt_opengl_import_probe():
    """Importing planetary_gearbox_occ must pull zero OCC, PyQt6, or OpenGL."""
    code = (
        'import sys, kenforma.toolbox.planetary_gearbox_occ; '
        'bad = [m for m in sys.modules '
        'if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Unexpected heavy imports: {bad}"'
    )
    proc = subprocess.run(
        [sys.executable, '-c', code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr


@pytest.mark.parametrize(
    'kwargs',
    [
        {'module': 2.0, 'z_sun': 18, 'z_planet': 12, 'face_width': 12.0 * mm},
        {'module': 2.0 * degree, 'z_sun': 18, 'z_planet': 12, 'face_width': 12.0 * mm},
        {'module': 2.0 * mm, 'z_sun': 18, 'z_planet': 12, 'face_width': 12.0},
        {'module': 2.0 * mm, 'z_sun': 18, 'z_planet': 12, 'face_width': 12.0 * degree},
    ],
)
def test_pint_length_type_refusals(kwargs):
    """Bare numbers and non-length Quantities must raise TypeError."""
    with pytest.raises(TypeError):
        PlanetaryGearboxSpec(**kwargs)


def test_assembly_constraint_and_planet_overlap_refusals():
    """Planetary phasing and adjacent-planet clearance violations raise ValueError."""
    # (17 + 41) = 58 is not divisible by 3
    with pytest.raises(ValueError, match='not divisible by num_planets'):
        PlanetaryGearboxSpec(module=2.0 * mm, z_sun=17, z_planet=12, num_planets=3, face_width=10.0 * mm)

    # (10 + 50) % 5 == 0 passes phasing, but (20 + 2) = 22 >= 30 * sin(pi/5) = 17.63 -> overlap
    with pytest.raises(ValueError, match='Adjacent planets overlap'):
        PlanetaryGearboxSpec(module=2.0 * mm, z_sun=10, z_planet=20, num_planets=5, face_width=10.0 * mm)


def test_spec_kinematics_and_unit_conversion():
    """PlanetaryGearboxSpec computes exact z_ring, ratio, and inch/mm orbit radius."""
    s_mm = PlanetaryGearboxSpec(module=2.54 * mm, z_sun=18, z_planet=12, num_planets=3, face_width=12.7 * mm)
    s_in = PlanetaryGearboxSpec(module=0.1 * inch, z_sun=18, z_planet=12, num_planets=3, face_width=0.5 * inch)
    assert s_mm.z_ring == 42
    assert s_mm.reduction_ratio == pytest.approx(10.0 / 3.0, rel=1e-9)
    assert s_mm.orbit_radius_mm == pytest.approx(s_in.orbit_radius_mm, rel=1e-9)


# ---------------------------------------------------------------------------
# OCC B-Rep tests
# ---------------------------------------------------------------------------


@pytest.mark.occ
def test_build_three_planet_gearbox_occ_assembly_and_bom():
    """Build m=2mm, z_sun=18, z_planet=12, N=3 planetary gearbox with 6 valid B-Rep bodies."""
    spec = PlanetaryGearboxSpec(
        module=2.0 * mm,
        z_sun=18,
        z_planet=12,
        num_planets=3,
        face_width=12.0 * mm,
        input_torque_nm=30.0,
    )
    res = build_planetary_gearbox_assembly(spec)
    assert isinstance(res, PlanetaryGearboxBRepResult)
    assert res.z_ring == 42
    assert res.reduction_ratio == pytest.approx(10.0 / 3.0, rel=1e-9)
    assert res.orbit_radius_mm == pytest.approx(30.0, abs=1e-9)

    assert len(res.planet_gears) == 3
    assert len(res.body_validity) == 6
    assert res.all_bodies_valid is True
    assert all(res.body_validity.values())

    assert res.total_volume_mm3 > 0.0
    assert res.total_steel_mass_kg > 0.0
    assert res.sun_planet_stress.lewis_bending_stress_mpa > 0.0
    assert res.sun_planet_stress.hertz_contact_stress_mpa > 0.0

    # Verify BOMTable rollup matches all 6 bodies & total steel mass
    assert isinstance(res.bom_table, BOMTable)
    assert len(res.bom_table.rows) == 4
    assert sum(row.quantity for row in res.bom_table.rows) == 6
    bom_total_g = sum(row.quantity * row.unit_mass_g for row in res.bom_table.rows)
    assert bom_total_g == pytest.approx(res.total_steel_mass_kg * 1000.0, rel=1e-6)

    # JSON serialization roundtrip
    decoded = json.loads(json.dumps(res.to_dict()))
    assert decoded['all_bodies_valid'] is True
    assert decoded['body_count'] == 6
    assert decoded['z_ring'] == 42


@pytest.mark.occ
def test_build_four_planet_gearbox_occ_assembly():
    """Build a 4-planet stage (z_sun=20, z_planet=10, z_ring=40) with 7 valid B-Rep bodies."""
    spec = PlanetaryGearboxSpec(
        module=1.5 * mm,
        z_sun=20,
        z_planet=10,
        num_planets=4,
        face_width=10.0 * mm,
        input_torque_nm=20.0,
    )
    res = build_planetary_gearbox_assembly(spec)
    assert res.z_ring == 40
    assert res.reduction_ratio == pytest.approx(3.0, rel=1e-9)
    assert len(res.planet_gears) == 4
    assert len(res.body_validity) == 7
    assert res.all_bodies_valid is True
    assert sum(row.quantity for row in res.bom_table.rows) == 7
