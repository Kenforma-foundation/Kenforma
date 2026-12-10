"""Tests for CAM v5: 3+2 Indexed 5-Axis Trunnion Solver & G68.2 G-Code."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import numpy as np
import pytest

from kenforma.cam.indexed_5axis import (
    Indexed5AxisOpResult,
    IndexedWorkplaneResult,
    RotaryHeadConfig,
    _rx,
    _rz,
    generate_3plus2_facing_gcode,
    solve_3plus2_orientation,
)
from kenforma.cam.toolpath import CuttingParams, EndMillTool
from kenforma.units import mm


def _default_tool_and_params() -> tuple[EndMillTool, CuttingParams]:
    tool = EndMillTool(tool_type='flat', diameter=10.0 * mm, flute_length=25.0 * mm, flutes=4)
    params = CuttingParams(
        spindle_rpm=8000.0,
        feed_rate_mm_min=900.0,
        plunge_rate_mm_min=200.0,
        stepdown=1.5 * mm,
        stepover_ratio=0.6,
        clearance_z=25.0 * mm,
    )
    return tool, params


def test_import_hygiene_zero_occ_qt_opengl() -> None:
    """Importing kenforma.cam.indexed_5axis pulls ZERO OCC/PyQt6/OpenGL."""
    code = (
        'import sys\n'
        'import kenforma.cam.indexed_5axis as m\n'
        'bad = [k for k in sys.modules if k.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
        'assert hasattr(m, "solve_3plus2_orientation")\n'
        'assert hasattr(m, "generate_3plus2_facing_gcode")\n'
    )
    proc = subprocess.run(
        [sys.executable, '-c', code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout


@pytest.mark.parametrize('kinematics', ['trunnion_AC', 'trunnion_BC'])
@pytest.mark.parametrize(
    'normal',
    [
        (0.0, 0.0, 1.0),
        (0.0, 1.0, 1.0),
        (1.0, 0.0, 1.0),
        (1.0, -2.0, 3.0),
        (-2.0, -1.0, 0.5),
    ],
)
def test_trunnion_ik_and_g68_2_zxz_euler_exact(kinematics: str, normal: tuple[float, float, float]) -> None:
    """Both trunnion_AC and trunnion_BC satisfy R @ e_z == unit(n) & ZXZ Euler == R."""
    cfg = RotaryHeadConfig(kinematics=kinematics)
    res = solve_3plus2_orientation(normal, config=cfg)
    assert isinstance(res, IndexedWorkplaneResult)
    assert res.within_limits is True
    assert res.tilt_axis == ('A' if kinematics == 'trunnion_AC' else 'B')
    assert res.rotary_axis == 'C'

    target = np.asarray(normal, dtype=float)
    target = target / float(np.linalg.norm(target))
    R = res.rotation_matrix_3x3
    # Valid SO(3) rotation aligning +Z with target face normal
    assert np.allclose(R.T @ R, np.eye(3), atol=1e-12)
    assert float(np.linalg.det(R)) == pytest.approx(1.0, abs=1e-12)
    assert np.allclose(R @ np.array([0.0, 0.0, 1.0]), target, atol=1e-9)

    # Fanuc/Haas G68.2 ZXZ Euler reconstruction matches R exactly
    eu_i, eu_j, eu_k = (math.radians(a) for a in res.g68_2_euler_deg)
    R_zxz = _rz(eu_i) @ _rx(eu_j) @ _rz(eu_k)
    assert np.allclose(R_zxz, R, atol=1e-9)
    assert '"within_limits": true' in json.dumps(res.to_dict())


def test_travel_limit_branch_selection_and_violation_refusal() -> None:
    """Asymmetric tilt limits pick alternate branch; unreachable normal is refused."""
    # Tilt of 45 deg exceeds tilt_max=30, so alternate branch (-45 deg, C+180) is used
    asym_cfg = RotaryHeadConfig(kinematics='trunnion_AC', tilt_min_deg=-90.0, tilt_max_deg=30.0)
    res_alt = solve_3plus2_orientation((0.0, -1.0, 1.0), config=asym_cfg)
    assert res_alt.within_limits is True
    assert res_alt.tilt_deg == pytest.approx(-45.0, abs=1e-6)
    target = np.array([0.0, -1.0, 1.0]) / math.sqrt(2.0)
    assert np.allclose(res_alt.rotation_matrix_3x3 @ np.array([0.0, 0.0, 1.0]), target, atol=1e-9)

    # Tilt of 90 deg exceeds tight [-45, 45] limits on BOTH branches
    tight_cfg = RotaryHeadConfig(kinematics='trunnion_BC', tilt_min_deg=-45.0, tilt_max_deg=45.0)
    res_bad = solve_3plus2_orientation((1.0, 0.0, 0.0), config=tight_cfg)
    assert res_bad.within_limits is False
    assert 'B=' in res_bad.limit_message

    tool, params = _default_tool_and_params()
    with pytest.raises(ValueError, match='travel limits'):
        generate_3plus2_facing_gcode(
            (1.0, 0.0, 0.0),
            40.0 * mm,
            30.0 * mm,
            2.0 * mm,
            0.0 * mm,
            tool,
            params,
            config=tight_cfg,
        )


def test_generate_3plus2_facing_gcode_and_pint_refusals() -> None:
    """Emits deterministic G68.2/G53.1/G69 ISO G-code and refuses bare floats."""
    tool, params = _default_tool_and_params()
    res = generate_3plus2_facing_gcode(
        face_normal=(1.0, 1.0, 2.0),
        stock_x=50.0 * mm,
        stock_y=30.0 * mm,
        top_z=3.0 * mm,
        target_z=0.0 * mm,
        tool=tool,
        params=params,
        config=RotaryHeadConfig(kinematics='trunnion_AC'),
        work_offset='G55',
        program_number=5042,
    )
    assert isinstance(res, Indexed5AxisOpResult)
    assert res.cycle_time_s > 0.0
    assert res.move_count > 4
    assert 'O5042' in res.gcode
    assert 'G55' in res.gcode
    assert 'G68.2 X0.000 Y0.000 Z0.000 I' in res.gcode
    assert 'G53.1' in res.gcode
    assert f'G00 A{res.workplane.tilt_deg:.3f} C{res.workplane.rotary_deg:.3f}' in res.gcode
    assert 'G01' in res.gcode
    assert 'G69' in res.gcode
    assert 'M30' in res.gcode
    assert '"has_gcode": true' in json.dumps(res.to_dict())

    # Pint TypeError refusals on bare floats
    with pytest.raises(TypeError):
        generate_3plus2_facing_gcode(
            (0.0, 0.0, 1.0), 50.0, 30.0 * mm, 3.0 * mm, 0.0 * mm, tool, params
        )
    with pytest.raises(TypeError):
        generate_3plus2_facing_gcode(
            (0.0, 0.0, 1.0), 50.0 * mm, 30.0 * mm, 3.0, 0.0 * mm, tool, params
        )
    with pytest.raises(ValueError, match='kinematics'):
        RotaryHeadConfig(kinematics='head_AB')
    with pytest.raises(ValueError, match='non-zero'):
        solve_3plus2_orientation((0.0, 0.0, 0.0))
