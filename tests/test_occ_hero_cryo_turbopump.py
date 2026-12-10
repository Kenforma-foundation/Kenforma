"""Tests for Hero Assembly v11: 7-solid OCC cryogenic LOX/RP-1 rocket turbopump."""
from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.features.occ_hero_cryo_turbopump import (
    CryoTurbopumpSpec,
    build_hero_cryo_turbopump_assembly,
    compute_turbopump_hydraulics,
    export_hero_cryo_turbopump_step,
)


def test_zero_occ_import_and_turbopump_hydraulics() -> None:
    hyd = compute_turbopump_hydraulics(CryoTurbopumpSpec())
    assert hyd.omega_rad_s > 2900.0
    assert hyd.head_rise_m > 1500.0
    assert hyd.npsh_available_m > 25.0
    assert hyd.shaft_power_kw > 600.0
    assert 150.0 < hyd.tip_speed_m_s < 300.0


@pytest.mark.occ
def test_hero_cryo_turbopump_7_solids_valid_and_step_export(tmp_path: Path) -> None:
    from OCC.Core.TopAbs import TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer

    asm = build_hero_cryo_turbopump_assembly()
    assert asm.n_solids == 7
    assert asm.all_valid is True
    assert asm.total_volume_mm3 > 500000.0
    assert asm.total_mass_kg > 5.0
    assert abs(asm.center_of_mass_mm[0]) < 1e-3
    assert abs(asm.center_of_mass_mm[1]) < 1e-3
    assert 50.0 < asm.center_of_mass_mm[2] < 150.0

    exp = TopExp_Explorer(asm.compound, TopAbs_SOLID)
    n_occ_solids = 0
    while exp.More():
        n_occ_solids += 1
        exp.Next()
    assert n_occ_solids == 7

    step_path = export_hero_cryo_turbopump_step(asm, tmp_path / "hero_cryo_turbopump.step")
    assert step_path.exists()
    assert step_path.stat().st_size > 5000
