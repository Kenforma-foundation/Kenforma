"""Tests for Hero Assembly v8: 6-Solid OCC Humanoid Robot Joint Actuator."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from kenforma.features.occ_hero_robot_actuator import (
    RobotActuatorSpec,
    analyze_robot_actuator,
    build_hero_robot_actuator_brep,
    export_hero_robot_actuator_step,
)


def test_actuator_analysis_validation_and_zero_occ_import_hygiene():
    res = analyze_robot_actuator(RobotActuatorSpec())
    assert res.output_peak_torque_nm > res.output_continuous_torque_nm > 50.0
    assert res.peak_torque_density_nm_kg > 50.0
    assert res.estimated_mass_kg > 0.5
    assert json.dumps(res.to_dict())

    with pytest.raises(ValueError, match='Outer diameters'):
        RobotActuatorSpec(stator_od_mm=60.0, stator_id_mm=80.0)
    with pytest.raises(ValueError, match='reduction_ratio'):
        RobotActuatorSpec(reduction_ratio=0.5)

    code = (
        'import sys, kenforma.features.occ_hero_robot_actuator; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_build_hero_v8_6solid_robot_actuator_and_export_step(tmp_path: Path):
    res = build_hero_robot_actuator_brep(RobotActuatorSpec())
    assert res.is_valid is True
    assert res.n_solids == 6
    assert len(res.solid_names) == 6
    assert all(v > 0.0 for v in res.volumes_mm3.values())
    assert res.total_volume_mm3 > 100000.0
    assert res.peak_torque_density_nm_kg > 50.0
    assert json.dumps(res.to_dict())

    step_file = export_hero_robot_actuator_step(res, tmp_path / 'hero_v8_robot_actuator.step')
    assert 'ISO-10303-21' in step_file.read_text(encoding='utf-8', errors='ignore')
