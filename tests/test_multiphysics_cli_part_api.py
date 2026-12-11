"""Tests for the 12 coupled multiphysics/CAM engines wired into Part.analyze() and kenforma analyze."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.part._part_multiphysics_api import ALL_ANALYSIS_MODES, MULTIPHYSICS_MODES
from kenforma.units import UnitSystem, mm


def _make_sample_part(name: str = 'MultiphysicsBlock') -> Part:
    part = Part(
        name=name,
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    zero = 0.0 * mm
    w, d = 60.0 * mm, 40.0 * mm

    @part.sketch(part.XY_plane)
    def base_sk(sk):
        sk.polyline([(zero, zero), (w, zero), (w, d), (zero, d)], name='outline')
        return sk

    part.extrude(base_sk, depth=20.0 * mm, name='BasePad')
    return part


def test_list_analysis_modes_contains_all_12_multiphysics_modes() -> None:
    part = _make_sample_part()
    modes = part.list_analysis_modes()
    assert modes == ALL_ANALYSIS_MODES
    assert len(MULTIPHYSICS_MODES) == 12
    for mode in MULTIPHYSICS_MODES:
        assert mode in modes


@pytest.mark.parametrize('mode', MULTIPHYSICS_MODES)
def test_part_analyze_all_12_modes_pure_python(mode: str) -> None:
    import dataclasses
    from kenforma.part._part_multiphysics_api import result_to_json_dict

    part = _make_sample_part()
    res = part.analyze(mode, use_occ=False)
    assert res is not None
    assert dataclasses.is_dataclass(res)
    payload = result_to_json_dict(mode, part.name, res)
    assert payload['mode'] == mode
    assert isinstance(payload['passed'], bool)


def test_part_analyze_dfm_release_gate_and_invalid_mode() -> None:
    part = _make_sample_part()
    dfm = part.analyze('dfm', use_occ=False)
    assert dfm.passed is True
    gate = part.analyze('release-gate', use_occ=False)
    assert gate.verdict in ('GO', 'CONDITIONAL', 'NO_GO')
    with pytest.raises(ValueError, match='Unsupported analysis mode'):
        part.analyze('nonexistent_physics_mode')


def test_cli_analyze_list_modes() -> None:
    proc = subprocess.run(
        [sys.executable, '-m', 'kenforma.runner', 'analyze', '--list-modes', '--json'],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert set(MULTIPHYSICS_MODES).issubset(set(data['modes']))


@pytest.mark.parametrize('mode', MULTIPHYSICS_MODES)
def test_cli_analyze_all_12_modes_json(mode: str) -> None:
    proc = subprocess.run(
        [
            sys.executable,
            '-m',
            'kenforma.runner',
            'analyze',
            'examples/first_hour.kenforma',
            '--mode',
            mode,
            '--json',
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    payload = json.loads(proc.stdout)
    assert payload['mode'] == mode
    assert 'passed' in payload


@pytest.mark.occ
@pytest.mark.parametrize(
    'mode',
    ('creep', 'cnc_cycle', 'radiation', 'fracture', 'weld_distortion', 'emc'),
)
def test_part_analyze_occ_backed_modes(mode: str) -> None:
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')
    part = _make_sample_part('OccMultiphysicsBlock')
    res = part.analyze(mode, use_occ=True)
    assert res is not None
