"""Tests for Real OCC B-Rep Turned-Shaft Revolve -> 2-Axis CNC Lathe G-Code Bridge."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.cam.occ_lathe_bridge import (
    OCCLathePipelineResult,
    TurnedShaftBRepResult,
    build_turned_shaft_occ_solid,
    generate_lathe_gcode_from_occ_shaft,
)
from kenforma.cam.turning_lathe import LatheCuttingParams, LatheTool
from kenforma.units import mm


def _default_lathe_setup() -> tuple[LatheTool, LatheCuttingParams]:
    tool = LatheTool(kind='od_rough', nose_radius=0.8 * mm, tool_number=1)
    params = LatheCuttingParams(
        spindle_rpm=1200.0,
        feed_mm_per_rev=0.2,
        depth_of_cut=1.5 * mm,
        finish_allowance=0.5 * mm,
        clearance_x=2.0 * mm,
        clearance_z=2.0 * mm,
    )
    return tool, params


# ---------------------------------------------------------------------------
# Plain (non-OCC) tests
# ---------------------------------------------------------------------------


def test_import_hygiene_zero_occ_qt_opengl() -> None:
    """Importing kenforma.cam.occ_lathe_bridge pulls ZERO OCC/PyQt6/OpenGL."""
    code = (
        'import sys\n'
        'import kenforma.cam.occ_lathe_bridge as m\n'
        'bad = [k for k in sys.modules if k.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
        'assert hasattr(m, "build_turned_shaft_occ_solid")\n'
        'assert hasattr(m, "generate_lathe_gcode_from_occ_shaft")\n'
    )
    proc = subprocess.run(
        [sys.executable, '-c', code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_invalid_profile_and_sampling_refusals_without_occ() -> None:
    """Malformed profiles, None shape, and bad z_samples/deflection raise ValueError."""
    tool, params = _default_lathe_setup()

    with pytest.raises(ValueError, match='>= 2'):
        build_turned_shaft_occ_solid([(20.0, 0.0)])
    with pytest.raises(ValueError, match='> 0'):
        build_turned_shaft_occ_solid([(0.0, 0.0), (20.0, -20.0)])
    with pytest.raises(ValueError, match='non-increasing'):
        build_turned_shaft_occ_solid([(20.0, -20.0), (20.0, 0.0)])
    with pytest.raises(ValueError, match='shape'):
        generate_lathe_gcode_from_occ_shaft(None, tool, params)
    with pytest.raises(ValueError, match='z_samples'):
        generate_lathe_gcode_from_occ_shaft(object(), tool, params, z_samples=1)
    with pytest.raises(ValueError, match='z_samples'):
        generate_lathe_gcode_from_occ_shaft(object(), tool, params, z_samples=True)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match='linear_deflection_mm'):
        generate_lathe_gcode_from_occ_shaft(object(), tool, params, linear_deflection_mm=0.0)


# ---------------------------------------------------------------------------
# Real OCC B-Rep tests
# ---------------------------------------------------------------------------


@pytest.mark.occ
def test_occ_two_step_turned_shaft_volume_and_gouge_free_gcode() -> None:
    """2-step shaft (D=20 mm x 25 mm + D=30 mm x 25 mm) -> OCC Revol -> gouge-free G-code."""
    # Front section D=20 mm for z in [0, -25], rear section D=30 mm for z in [-25, -50]
    profile = [(20.0, 0.0), (20.0, -25.0), (30.0, -25.0), (30.0, -50.0)]
    shaft = build_turned_shaft_occ_solid(profile)
    assert isinstance(shaft, TurnedShaftBRepResult)
    assert shaft.valid is True
    assert shaft.length_mm == pytest.approx(50.0, rel=1e-6)
    assert shaft.max_diameter_mm == pytest.approx(30.0, rel=1e-6)

    expected_vol = 0.25 * math.pi * (20.0 ** 2) * 25.0 + 0.25 * math.pi * (30.0 ** 2) * 25.0
    assert shaft.volume_mm3 == pytest.approx(expected_vol, rel=0.01)
    assert '"valid": true' in json.dumps(shaft.to_dict())

    tool, params = _default_lathe_setup()
    pipe = generate_lathe_gcode_from_occ_shaft(
        shaft.shape,
        tool=tool,
        params=params,
        z_samples=21,
        stock_diameter=36.0 * mm,
        linear_deflection_mm=0.1,
        program_number=6101,
    )
    assert isinstance(pipe, OCCLathePipelineResult)
    assert pipe.triangle_count >= 24
    assert pipe.max_extracted_diameter_mm == pytest.approx(30.0, abs=0.2)
    assert pipe.cycle_time_s > 0.0
    assert pipe.move_count > 10
    assert '"has_gcode": true' in json.dumps(pipe.to_dict())

    # Fanuc/Haas lathe ISO G-code syntax
    for token in ('O6101', 'G18', 'G21', 'G97', 'G01', 'M30'):
        assert token in pipe.gcode

    # Gouge-free verification against true 2-step shaft geometry (within mesh chord tol)
    for mv in pipe.lathe_result.moves:
        if mv.kind == 'G01':
            true_d = 30.0 if mv.z_mm < -25.0 - 1e-3 else 20.0
            assert mv.x_dia_mm >= true_d - 0.25, (
                f'Lathe gouge at Z={mv.z_mm:.3f}: X={mv.x_dia_mm:.3f} < {true_d}'
            )
