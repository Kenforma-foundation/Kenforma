"""Tests for Multi-Guide Loft & Twisted Sweep with Thin-Wall Shelling."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from kenforma.features.multiguide_loft_sweep import (
    GuideCurvePoint,
    MultiGuideLoftSpec,
    TwistedSweepSpec,
    build_multiguide_loft,
    build_twisted_guide_sweep,
    evaluate_twist_deg,
    export_multiguide_step,
)


def test_twist_laws_validation_and_zero_occ_import_hygiene():
    assert evaluate_twist_deg(0.0, 90.0, 'linear') == pytest.approx(0.0)
    assert evaluate_twist_deg(0.5, 90.0, 'linear') == pytest.approx(45.0)
    assert evaluate_twist_deg(0.5, 90.0, 'sinusoidal') == pytest.approx(45.0)
    assert evaluate_twist_deg(1.0, 90.0, 'cubic_ease') == pytest.approx(90.0)

    with pytest.raises(ValueError, match='at least 2 guide curves'):
        MultiGuideLoftSpec(guide_curves=((GuideCurvePoint(0.0, 0.0, 0.0, 0.0), GuideCurvePoint(1.0, 0.0, 0.0, 10.0)),))
    with pytest.raises(ValueError, match='twist_law'):
        TwistedSweepSpec(twist_law='quadratic')

    code = (
        'import sys, kenforma.features.multiguide_loft_sweep; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_multiguide_loft_and_twisted_thin_wall_sweep_with_step(tmp_path: Path):
    g1 = (
        GuideCurvePoint(0.0, -15.0, 0.0, 0.0),
        GuideCurvePoint(0.5, -20.0, 0.0, 30.0),
        GuideCurvePoint(1.0, -10.0, 0.0, 60.0),
    )
    g2 = (
        GuideCurvePoint(0.0, 15.0, 0.0, 0.0),
        GuideCurvePoint(0.5, 20.0, 0.0, 30.0),
        GuideCurvePoint(1.0, 10.0, 0.0, 60.0),
    )
    loft = build_multiguide_loft(MultiGuideLoftSpec(guide_curves=(g1, g2), n_stations=10, twist_deg=30.0))
    assert loft.is_valid is True
    assert loft.volume_mm3 > 0.0
    assert json.dumps(loft.to_dict())

    solid_sweep = build_twisted_guide_sweep(TwistedSweepSpec(total_twist_deg=45.0, wall_thickness_mm=0.0))
    hollow_sweep = build_twisted_guide_sweep(TwistedSweepSpec(total_twist_deg=45.0, wall_thickness_mm=2.0))
    assert solid_sweep.is_valid is True
    assert hollow_sweep.is_valid is True
    assert hollow_sweep.is_thin_walled is True
    assert 0.0 < hollow_sweep.volume_mm3 < solid_sweep.volume_mm3

    step_path = export_multiguide_step(hollow_sweep, tmp_path / 'twisted_duct.step')
    assert 'ISO-10303-21' in step_path.read_text(encoding='utf-8', errors='ignore')
