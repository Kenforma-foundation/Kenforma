"""Tests for Cam-Follower Synthesis (Cycloidal / 3-4-5 / 4-5-6-7), Undercut & Jump."""

from __future__ import annotations

import json
import subprocess
import sys

import numpy as np
import pytest

from kenforma.toolbox.cam_follower import (
    CamFollowerSpec,
    VALID_MOTION_LAWS,
    analyze_cam_follower,
    evaluate_cam_motion_law,
)


def test_motion_laws_boundary_conditions_and_cam_synthesis():
    u = np.array([0.0, 0.5, 1.0])
    for law in VALID_MOTION_LAWS:
        s, sp, spp = evaluate_cam_motion_law(law, u)
        assert s[0] == pytest.approx(0.0, abs=1e-12)
        assert s[1] == pytest.approx(0.5, abs=1e-12)
        assert s[2] == pytest.approx(1.0, abs=1e-12)
        assert sp[0] == pytest.approx(0.0, abs=1e-12)
        assert sp[2] == pytest.approx(0.0, abs=1e-12)
        assert spp[0] == pytest.approx(0.0, abs=1e-12)
        assert spp[2] == pytest.approx(0.0, abs=1e-12)

    res = analyze_cam_follower(CamFollowerSpec(motion_law='cycloidal', cam_rpm=500.0, spring_preload_n=120.0))
    assert res.pressure_angle_ok is True
    assert res.undercut_ok is True
    assert res.jump_ok is True
    assert res.hertz_fatigue_sf >= 1.0
    assert res.passes_design is True
    assert json.dumps(res.to_dict())

    # Overspeed triggers follower jump failure
    fast = analyze_cam_follower(CamFollowerSpec(motion_law='poly_4567', cam_rpm=3500.0, spring_preload_n=30.0))
    assert fast.jump_ok is False
    assert fast.passes_design is False
    assert any('jump' in w.lower() for w in fast.warnings)


def test_validation_and_import_hygiene():
    with pytest.raises(ValueError, match='motion_law'):
        analyze_cam_follower(CamFollowerSpec(motion_law='parabolic'))
    with pytest.raises(ValueError, match='rise_angle_deg'):
        analyze_cam_follower(CamFollowerSpec(rise_angle_deg=400.0))
    code = (
        'import sys, kenforma.toolbox.cam_follower; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
