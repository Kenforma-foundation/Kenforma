"""Tests for Sprint 23 Track 3 — Belt & Roller Chain Drive Sizing.

Covers:
- Fresh-subprocess zero-OCC / zero-PyQt6 / zero-OpenGL probe
- Equal-pulley 180-deg wrap & exact open-belt pitch length ``L = pi*D + 2*C``
- V-belt vs flat-belt Capstan tension ratio (V-belt requires lower slack tension)
- Low wrap-angle ``< 120 deg`` warning
- Roller chain even-pitch rounding, adjusted center distance, and chordal
  speed variation monotonicity with ``z1``
- Inch/mm conversion & strict Pint ``TypeError`` refusals
"""

from __future__ import annotations

import math
import subprocess
import sys

import pytest

from kenforma.toolbox.belt_chain_drives import (
    BeltDriveResult,
    ChainDriveResult,
    design_belt_drive,
    design_roller_chain,
)
from kenforma.units import inch, mm


def test_belt_chain_zero_occ_qt_opengl_probe():
    code = (
        'import sys\n'
        'class _BlockHeavy:\n'
        '    def find_spec(self, name, path=None, target=None):\n'
        '        for p in ("OCC", "PyQt6", "OpenGL"):\n'
        '            if name == p or name.startswith(p + "."):\n'
        '                raise ImportError(f"{p} blocked")\n'
        'sys.meta_path.insert(0, _BlockHeavy())\n'
        'from kenforma.toolbox.belt_chain_drives import (\n'
        '    design_belt_drive, design_roller_chain,\n'
        ')\n'
        'assert callable(design_belt_drive) and callable(design_roller_chain)\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_belt_drive_equal_pulley_capstan_and_low_wrap_warning():
    eq = design_belt_drive(100.0 * mm, 100.0 * mm, 300.0 * mm, driver_rpm=1200.0, power_kw=5.0, belt_type='flat')
    assert isinstance(eq, BeltDriveResult)
    assert eq.driver_wrap_angle_deg == pytest.approx(180.0)
    assert eq.driven_wrap_angle_deg == pytest.approx(180.0)
    assert eq.pitch_length_mm == pytest.approx(math.pi * 100.0 + 2.0 * 300.0)
    assert eq.low_wrap_warning is False
    assert eq.tight_tension_n - eq.slack_tension_n == pytest.approx(eq.effective_tension_n)

    # V-belt effective friction > flat belt -> higher tension ratio & lower slack tension
    vb = design_belt_drive(100.0 * mm, 100.0 * mm, 300.0 * mm, driver_rpm=1200.0, power_kw=5.0, belt_type='v_belt')
    assert vb.tension_ratio > eq.tension_ratio
    assert vb.slack_tension_n < eq.slack_tension_n
    assert vb.to_dict()['belt_type'] == 'v_belt'

    # Large diameter difference on tight center distance triggers <120 deg wrap warning
    tight = design_belt_drive(60.0 * mm, 300.0 * mm, 200.0 * mm, driver_rpm=1000.0, power_kw=2.0)
    assert tight.driver_wrap_angle_deg < 120.0
    assert tight.low_wrap_warning is True


def test_roller_chain_even_pitch_chordal_variation_and_inches():
    ch15 = design_roller_chain(12.7 * mm, 15, 45, 400.0 * mm, driver_rpm=900.0, power_kw=4.0)
    assert isinstance(ch15, ChainDriveResult)
    assert ch15.chain_length_pitches % 2 == 0
    assert ch15.adjusted_center_distance_mm >= 400.0 - 1e-6
    assert ch15.chordal_variation_pct == pytest.approx((1.0 - math.cos(math.pi / 15.0)) * 100.0)
    assert ch15.to_dict()['z1'] == 15

    # Larger driver sprocket z1 strictly reduces chordal speed variation
    ch25 = design_roller_chain(12.7 * mm, 25, 45, 400.0 * mm, driver_rpm=900.0, power_kw=4.0)
    assert ch25.chordal_variation_pct < ch15.chordal_variation_pct

    # ANSI #40 chain (0.5 inch pitch == 12.7 mm) matches mm result
    ch_in = design_roller_chain(0.5 * inch, 15, 45, (400.0 / 25.4) * inch, driver_rpm=900.0, power_kw=4.0)
    assert ch_in.chain_length_pitches == ch15.chain_length_pitches
    assert ch_in.adjusted_center_distance_mm == pytest.approx(ch15.adjusted_center_distance_mm, rel=1e-6)


def test_belt_chain_pint_and_validation_refusals():
    with pytest.raises(TypeError):
        design_belt_drive(100.0, 100.0 * mm, 300.0 * mm, 1200.0, 5.0)
    with pytest.raises(TypeError):
        design_roller_chain(12.7, 15, 45, 400.0 * mm, 900.0, 4.0)
    with pytest.raises(ValueError):
        design_belt_drive(100.0 * mm, 100.0 * mm, 90.0 * mm, 1200.0, 5.0)
    with pytest.raises(ValueError):
        design_roller_chain(12.7 * mm, 5, 20, 300.0 * mm, 900.0, 4.0)
