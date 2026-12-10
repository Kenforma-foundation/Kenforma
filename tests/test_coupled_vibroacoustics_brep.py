"""Tests for Live OCC B-Rep Panel Vibro-Acoustics Engine."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.physics.coupled_vibroacoustics_brep import (
    ExtractedRadiatingPanel,
    VibroAcousticSpec,
    analyze_brep_vibroacoustics,
    solve_coupled_vibroacoustics,
)


def test_pure_vibroacoustics_and_zero_occ_import_hygiene():
    panel = ExtractedRadiatingPanel(400.0, 300.0, 3.0, 0.12, 1.4)
    res = solve_coupled_vibroacoustics(panel, VibroAcousticSpec(excitation_freq_hz=1000.0, rms_surface_velocity_m_s=0.002))
    assert res.coincidence_freq_hz > 2000.0
    assert 0.0 < res.radiation_efficiency <= 2.5
    assert res.sound_pressure_level_db > 0.0
    assert json.dumps(res.to_dict())

    with pytest.raises(ValueError, match='observer_distance_m'):
        VibroAcousticSpec(observer_distance_m=0.0)

    code = (
        'import sys, kenforma.physics.coupled_vibroacoustics_brep; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_live_occ_thicker_panel_lowers_coincidence_frequency():
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt

    thin = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 300.0, 200.0, 2.0).Shape()
    thick = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), 300.0, 200.0, 6.0).Shape()

    r_thin = analyze_brep_vibroacoustics(thin)
    r_thick = analyze_brep_vibroacoustics(thick)
    assert r_thick.coincidence_freq_hz < r_thin.coincidence_freq_hz
    assert r_thick.bending_stiffness_nm > 20.0 * r_thin.bending_stiffness_nm
