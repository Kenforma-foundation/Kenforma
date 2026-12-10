"""Tests for kenforma.fem.impact_energy_absorber (crushable foam & honeycomb)."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.fem.impact_energy_absorber import (
    CRUSH_MATERIAL_PRESETS,
    ImpactAbsorberSpec,
    analyze_impact_absorber,
    optimize_cushion_pad,
)
from kenforma.units import meter, mm


def test_honeycomb_drop_test_passes_and_bottoms_out_when_thin() -> None:
    safe = analyze_impact_absorber(ImpactAbsorberSpec(
        material='al_honeycomb_5052',
        payload_mass_kg=25.0,
        drop_height=1.5 * meter,
        pad_length=60.0 * mm,
        pad_width=60.0 * mm,
        pad_thickness=90.0 * mm,
        max_allowed_g=40.0,
    ))
    assert safe.bottomed_out is False
    assert safe.passes_g_limit is True
    assert safe.passes_design is True
    assert safe.crush_strain < safe.densification_strain
    assert safe.stroke_safety_factor > 1.15
    assert safe.specific_energy_kj_per_kg > 15.0
    payload = json.loads(json.dumps(safe.to_dict()))
    assert payload['passes_design'] is True

    thin = analyze_impact_absorber(ImpactAbsorberSpec(
        material='al_honeycomb_5052',
        payload_mass_kg=25.0,
        drop_height=1.5 * meter,
        pad_length=60.0 * mm,
        pad_width=60.0 * mm,
        pad_thickness=20.0 * mm,
        max_allowed_g=40.0,
    ))
    assert thin.bottomed_out is True
    assert thin.peak_deceleration_g > safe.peak_deceleration_g
    assert thin.passes_design is False


def test_cushion_pad_optimizer_meets_target_g_and_margin() -> None:
    opt = optimize_cushion_pad('pu_foam_rigid', 15.0, 1.2 * meter, max_allowed_g=35.0, stroke_safety_factor=1.30)
    assert opt.predicted_g_peak < 35.0
    assert opt.min_thickness_mm > 20.0
    side = (opt.optimal_area_mm2 ** 0.5) * mm
    check = analyze_impact_absorber(ImpactAbsorberSpec(
        material='pu_foam_rigid', payload_mass_kg=15.0, drop_height=1.2 * meter,
        pad_length=side, pad_width=side, pad_thickness=opt.min_thickness_mm * mm,
        max_allowed_g=35.0, min_stroke_margin_pct=25.0,
    ))
    assert check.passes_design is True
    assert set(CRUSH_MATERIAL_PRESETS) == {'al_honeycomb_5052', 'pu_foam_rigid', 'epp_foam_60', 'nomex_crush'}


def test_validation_refuses_bare_numbers_and_bad_materials() -> None:
    with pytest.raises(ValueError, match='material'):
        analyze_impact_absorber(ImpactAbsorberSpec('balsa', 10.0, 1.0 * meter, 50.0 * mm, 50.0 * mm, 50.0 * mm))
    with pytest.raises(TypeError, match='length Quantity'):
        analyze_impact_absorber(ImpactAbsorberSpec('epp_foam_60', 10.0, 1.0, 50.0 * mm, 50.0 * mm, 50.0 * mm))


def test_zero_occ_qt_opengl_import_hygiene() -> None:
    code = (
        'import sys; '
        'import kenforma.fem.impact_energy_absorber as m; '
        'bad = [k for k in sys.modules if k.startswith(("OCC", "PyQt", "OpenGL"))]; '
        'assert not bad, f"Unexpected heavy imports: {bad}"; '
        'assert hasattr(m, "optimize_cushion_pad")'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout
