"""Tests for kenforma.physics.subsea_hydrodynamics (buoyancy, hull implosion & drag)."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.physics.subsea_hydrodynamics import (
    SUBSEA_HULL_MATERIALS,
    BuoyancyStabilitySpec,
    PressureHullSpec,
    SubseaDragSpec,
    analyze_pressure_hull_implosion,
    analyze_subsea_buoyancy,
    analyze_subsea_drag,
)
from kenforma.units import meter, mm


def test_buoyancy_and_metacentric_stability() -> None:
    stable = analyze_subsea_buoyancy(BuoyancyStabilitySpec(
        displaced_volume_m3=1.2, dry_mass_kg=1200.0, kb_m=0.45, kg_m=0.35,
    ))
    assert stable.is_positively_buoyant is True
    assert stable.gm_m == pytest.approx(0.10, rel=1e-9)
    assert stable.is_stable is True
    assert stable.righting_moment_nm_per_deg > 0.0

    unstable = analyze_subsea_buoyancy(BuoyancyStabilitySpec(
        displaced_volume_m3=1.2, dry_mass_kg=1200.0, kb_m=0.30, kg_m=0.45,
    ))
    assert unstable.is_stable is False
    payload = json.loads(json.dumps(stable.to_dict()))
    assert payload['is_stable'] is True


def test_spherical_and_cylindrical_pressure_hull_implosion() -> None:
    ti_sphere = analyze_pressure_hull_implosion(PressureHullSpec(
        geometry='sphere', outer_diameter=1800.0 * mm, wall_thickness=55.0 * mm,
        material='ti_6al_4v', operating_depth_m=4500.0,
    ))
    assert ti_sphere.passes_depth is True
    assert ti_sphere.crush_depth_m > 6500.0
    assert ti_sphere.buoyancy_ratio > 1.0

    acrylic_cyl = analyze_pressure_hull_implosion(PressureHullSpec(
        geometry='cylinder', outer_diameter=200.0 * mm, wall_thickness=8.0 * mm,
        hull_length=400.0 * mm, material='acrylic_pmma', operating_depth_m=300.0,
    ))
    assert acrylic_cyl.governing_mode == 'elastic_buckling'
    assert acrylic_cyl.crush_depth_m < ti_sphere.crush_depth_m
    assert set(SUBSEA_HULL_MATERIALS) == {'ti_6al_4v', 'al_7075_t6', 'acrylic_pmma', 'hy_80_steel'}


def test_ittc57_drag_cubic_power_scaling() -> None:
    slow = analyze_subsea_drag(SubseaDragSpec(4.0 * meter, 0.5 * meter, speed_m_s=1.5))
    fast = analyze_subsea_drag(SubseaDragSpec(4.0 * meter, 0.5 * meter, speed_m_s=3.0))
    assert slow.reynolds_number > 1e6
    assert fast.drag_force_n > 3.0 * slow.drag_force_n
    assert fast.shaft_power_w > 6.5 * slow.shaft_power_w
    payload = json.loads(json.dumps(fast.to_dict()))
    assert payload['shaft_power_w'] > payload['effective_power_w']


def test_validation_refuses_bare_numbers_and_bad_geometry() -> None:
    with pytest.raises(TypeError, match='length Quantity'):
        analyze_pressure_hull_implosion(PressureHullSpec('sphere', 1000.0, 40.0 * mm, 'ti_6al_4v', 1000.0))
    with pytest.raises(ValueError, match='hull_length'):
        analyze_pressure_hull_implosion(PressureHullSpec('cylinder', 200.0 * mm, 10.0 * mm, 'al_7075_t6', 500.0))


def test_zero_occ_qt_opengl_import_hygiene() -> None:
    code = (
        'import sys; '
        'import kenforma.physics.subsea_hydrodynamics as m; '
        'bad = [k for k in sys.modules if k.startswith(("OCC", "PyQt", "OpenGL"))]; '
        'assert not bad, f"Unexpected heavy imports: {bad}"; '
        'assert hasattr(m, "analyze_subsea_drag")'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout
