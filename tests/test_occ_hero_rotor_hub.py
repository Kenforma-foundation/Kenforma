"""Tests for Hero Assembly v10: 7-solid OCC eVTOL tilt-rotor hub & swashplate."""
from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.features.occ_hero_rotor_hub import (
    RotorHubSpec,
    build_hero_rotor_hub_assembly,
    compute_rotor_hub_centrifugal_loads,
    export_hero_rotor_hub_step,
)


def test_zero_occ_import_and_centrifugal_load_physics() -> None:
    spec = RotorHubSpec(blade_mass_kg=3.8, blade_cg_radius_mm=620.0, rotor_rpm=950.0)
    loads = compute_rotor_hub_centrifugal_loads(spec)
    assert loads.omega_rad_s > 99.0
    assert loads.centrifugal_force_per_blade_n > 20000.0
    assert abs(loads.total_radial_centrifugal_n - 3.0 * loads.centrifugal_force_per_blade_n) < 1e-6
    assert loads.grip_pin_double_shear_mpa > 50.0
    assert loads.pitch_link_axial_load_n > 500.0
    assert 0.1 < loads.tip_mach_estimate < 0.8


@pytest.mark.occ
def test_hero_rotor_hub_7_solids_valid_and_step_export(tmp_path: Path) -> None:
    from OCC.Core.TopAbs import TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer

    asm = build_hero_rotor_hub_assembly()
    assert asm.n_solids == 7
    assert asm.all_valid is True
    assert asm.total_volume_mm3 > 100000.0
    assert asm.total_mass_kg > 0.5
    # 3-way symmetric hub -> X/Y CoM near 0
    assert abs(asm.center_of_mass_mm[0]) < 1e-2
    assert abs(asm.center_of_mass_mm[1]) < 1e-2
    assert 30.0 < asm.center_of_mass_mm[2] < 110.0

    exp = TopExp_Explorer(asm.compound, TopAbs_SOLID)
    solid_count = 0
    while exp.More():
        solid_count += 1
        exp.Next()
    assert solid_count == 7

    step_path = export_hero_rotor_hub_step(asm, tmp_path / "hero_evtol_rotor_hub.step")
    assert step_path.exists()
    assert step_path.stat().st_size > 5000
