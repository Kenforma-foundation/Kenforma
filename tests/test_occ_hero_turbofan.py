"""Tests for Hero Assembly v9: 7-Solid OCC Geared Turbofan Core & Nacelle."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from kenforma.features.occ_hero_turbofan import (
    HeroTurbofanSpec,
    analyze_hero_turbofan,
    build_hero_turbofan_brep,
    export_hero_turbofan_step,
)


def test_turbofan_cycle_validation_and_zero_occ_import_hygiene():
    res = analyze_hero_turbofan(HeroTurbofanSpec())
    assert res.bypass_ratio > 4.0
    assert res.static_thrust_kn > 2.0
    assert res.total_mass_flow_kg_s > res.bypass_mass_flow_kg_s > 0.0
    assert json.dumps(res.to_dict())

    with pytest.raises(ValueError, match='fan_tip_radius_mm'):
        HeroTurbofanSpec(fan_tip_radius_mm=40.0, fan_hub_radius_mm=50.0)
    with pytest.raises(ValueError, match='n_fan_blades'):
        HeroTurbofanSpec(n_fan_blades=2)

    code = (
        'import sys, kenforma.features.occ_hero_turbofan; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_build_hero_v9_7solid_geared_turbofan_and_export_step(tmp_path: Path):
    res = build_hero_turbofan_brep(HeroTurbofanSpec())
    assert res.is_valid is True
    assert res.n_solids == 7
    assert len(res.solid_names) == 7
    assert all(v > 0.0 for v in res.volumes_mm3.values())
    assert res.computed_mass_kg > 10.0
    assert res.thrust_to_weight_ratio > 1.0
    assert json.dumps(res.to_dict())

    step_file = export_hero_turbofan_step(res, tmp_path / 'hero_v9_turbofan.step')
    assert 'ISO-10303-21' in step_file.read_text(encoding='utf-8', errors='ignore')
