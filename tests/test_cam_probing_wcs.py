"""Tests for CAM v9: CNC In-Process Probing Cycles & 3-Point/6-Point WCS Alignment."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import numpy as np
import pytest

from kenforma.cam.probing_wcs import (
    ProbeConfig,
    emit_bore_boss_probe,
    emit_protected_move,
    emit_single_surface_probe,
    emit_web_pocket_probe,
    solve_wcs_alignment,
)
from kenforma.units import degree, inch, mm


def test_import_has_zero_occ_pyqt_opengl_footprint() -> None:
    """Importing probing_wcs in a fresh interpreter must pull zero OCC/Qt/GL."""
    code = (
        'import sys\n'
        'import kenforma.cam.probing_wcs\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_renishaw_macro_emitters_and_stylus_compensation() -> None:
    """Verify P9810, P9811, P9812, P9814 macro emission, stylus comp, and tolerance H."""
    cfg = ProbeConfig(
        stylus_ball_diameter=6.0 * mm,
        feed_protected_mm_min=2500.0,
        overtravel=4.0 * mm,
        work_offset_num=2,
        tolerance_alarm=0.05 * mm,
    )
    p10 = emit_protected_move(10.0 * mm, 20.0 * mm, 50.0 * mm, cfg)
    assert 'G65 P9810 X10.000 Y20.000 Z50.000 F2500.0' in p10.gcode

    p11 = emit_single_surface_probe('X', 25.0 * mm, approach_sign=1, config=cfg)
    assert p11.compensated_target_mm == pytest.approx(28.0, rel=1e-9)
    assert 'G65 P9811 X25.000 Q4.000 S2 H0.050' in p11.gcode
    assert p11.wcs_code == 'G55'

    p12_pkt = emit_web_pocket_probe('Y', 30.0 * mm, -8.0 * mm, cfg, is_web=False)
    assert p12_pkt.compensated_target_mm == pytest.approx(24.0, rel=1e-9)
    assert 'G65 P9812 Y30.000 Q4.000 S2 H0.050' in p12_pkt.gcode

    p12_web = emit_web_pocket_probe('X', 20.0 * mm, -5.0 * mm, cfg, is_web=True)
    assert p12_web.compensated_target_mm == pytest.approx(26.0, rel=1e-9)
    assert 'G65 P9812 X20.000 Z-5.000 Q4.000 S2 H0.050' in p12_web.gcode

    p14_bore = emit_bore_boss_probe(25.4 * mm, -10.0 * mm, cfg, is_boss=False)
    p14_in = emit_bore_boss_probe(1.0 * inch, -10.0 * mm, cfg, is_boss=False)
    assert p14_bore.compensated_target_mm == pytest.approx(p14_in.compensated_target_mm, rel=1e-9)
    assert 'G65 P9814 D25.400 Q4.000 S2 H0.050' in p14_bore.gcode

    payload = json.loads(json.dumps(p14_bore.to_dict()))
    assert payload['macro_code'] == 'P9814'


def test_kabsch_wcs_alignment_3pt_exact_and_6pt_noisy() -> None:
    """Verify exact SE(3) recovery on 3-point planar rotation & 6-point 3D transform."""
    nom3 = np.array([[0.0, 0.0, 0.0], [100.0, 0.0, 0.0], [0.0, 80.0, 0.0]], dtype=float)
    ang = math.radians(12.5)
    rz = np.array([
        [math.cos(ang), -math.sin(ang), 0.0],
        [math.sin(ang), math.cos(ang), 0.0],
        [0.0, 0.0, 1.0],
    ])
    t_true = np.array([15.25, -8.5, 4.0])
    meas3 = (nom3 @ rz.T) + t_true

    res3 = solve_wcs_alignment(nom3, meas3, work_offset='G54', max_allowed_rms=0.01 * mm)
    assert res3.rms_residual_mm == pytest.approx(0.0, abs=1e-11)
    assert res3.g68_angle_deg == pytest.approx(12.5, abs=1e-9)
    assert np.allclose(res3.g54_offset_mm, t_true, atol=1e-9)
    assert np.linalg.det(np.array(res3.rotation_matrix)) == pytest.approx(1.0, abs=1e-12)
    assert res3.within_tolerance is True
    assert any('G10 L2 P1' in line for line in res3.gcode_lines)
    assert any('G68 X0.000 Y0.000 R12.5000' in line for line in res3.gcode_lines)

    # 6-point 3D fixture with small measurement noise
    nom6 = np.array([
        [0.0, 0.0, 0.0], [100.0, 0.0, 0.0], [100.0, 60.0, 0.0],
        [0.0, 60.0, 10.0], [50.0, 30.0, 25.0], [80.0, 15.0, 18.0],
    ])
    rng = np.random.default_rng(7)
    meas6 = (nom6 @ rz.T) + t_true + rng.normal(0.0, 0.005, size=nom6.shape)
    res6 = solve_wcs_alignment(nom6, meas6, work_offset='G56', max_allowed_rms=0.02 * mm)
    assert res6.point_count == 6
    assert res6.rms_residual_mm < 0.02
    assert res6.within_tolerance is True
    assert res6.g68_angle_deg == pytest.approx(12.5, abs=0.05)

    payload = json.loads(json.dumps(res6.to_dict()))
    assert payload['work_offset'] == 'G56'
    assert payload['point_count'] == 6


def test_refusals_pint_types_stylus_clearance_and_collinear_points() -> None:
    """Verify strict Pint TypeError, stylus-fit ValueError, and collinear refusal."""
    with pytest.raises(TypeError):
        ProbeConfig(stylus_ball_diameter=6.0)
    with pytest.raises(TypeError):
        ProbeConfig(stylus_ball_diameter=6.0 * degree)
    with pytest.raises(ValueError, match='work_offset_num'):
        ProbeConfig(work_offset_num=9)

    cfg = ProbeConfig(stylus_ball_diameter=6.0 * mm)
    with pytest.raises(ValueError, match='Bore diameter'):
        emit_bore_boss_probe(5.0 * mm, -5.0 * mm, cfg, is_boss=False)
    with pytest.raises(ValueError, match='Pocket width'):
        emit_web_pocket_probe('X', 6.0 * mm, -5.0 * mm, cfg, is_web=False)
    with pytest.raises(ValueError, match='collinear'):
        solve_wcs_alignment(
            [[0.0, 0.0, 0.0], [10.0, 0.0, 0.0], [20.0, 0.0, 0.0]],
            [[0.0, 0.0, 0.0], [10.0, 0.0, 0.0], [20.0, 0.0, 0.0]],
        )
    with pytest.raises(ValueError, match='work_offset'):
        solve_wcs_alignment(
            [[0.0, 0.0, 0.0], [10.0, 0.0, 0.0], [0.0, 10.0, 0.0]],
            [[0.0, 0.0, 0.0], [10.0, 0.0, 0.0], [0.0, 10.0, 0.0]],
            work_offset='G99',
        )
