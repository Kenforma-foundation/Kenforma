"""Tests for Additive v11: Metal/Ceramic Binder-Jetting Sintering Shrinkage & Distortion."""

from __future__ import annotations

import json
import subprocess
import sys

import numpy as np
import pytest

from kenforma.additive.binder_jet_sintering import (
    BINDER_JET_POWDERS,
    BinderJetSinterSpec,
    analyze_binder_jet_sintering,
    get_binder_jet_powder,
    prescale_cad_points,
)


def test_density_conservation_anisotropic_shrinkage_and_prescale_roundtrip():
    assert set(BINDER_JET_POWDERS) == {'ss_316l', 'ss_17_4ph', 'inconel_625', 'alumina_99'}
    spec = BinderJetSinterSpec(
        powder='ss_316l', target_bbox_mm=(40.0, 30.0, 20.0), target_volume_cm3=15.0,
    )
    res = analyze_binder_jet_sintering(spec)

    # Exact green-to-sintered mass conservation
    vol_ratio = (1.0 - res.shrinkage_x) * (1.0 - res.shrinkage_y) * (1.0 - res.shrinkage_z)
    assert vol_ratio == pytest.approx(res.green_rel_density / res.sintered_rel_density, rel=1e-9)
    assert res.shrinkage_z == pytest.approx(1.12 * res.shrinkage_x, rel=1e-9)
    assert res.prescale_x == pytest.approx(1.0 / (1.0 - res.shrinkage_x), rel=1e-9)
    assert res.prescale_z > res.prescale_x
    assert res.green_volume_cm3 * vol_ratio == pytest.approx(res.target_volume_cm3, rel=1e-9)

    # CAD point pre-scaling roundtrip
    target_pts = np.array([[10.0, 20.0, 30.0], [40.0, 15.0, 5.0]])
    green_pts = prescale_cad_points(target_pts, res)
    shrunk_pts = green_pts * np.array([1.0 - res.shrinkage_x, 1.0 - res.shrinkage_y, 1.0 - res.shrinkage_z])
    assert shrunk_pts == pytest.approx(target_pts, rel=1e-9)

    blob = json.dumps(res.to_dict())
    assert '"powder_name": "ss_316l"' in blob


def test_gravity_sag_creep_scaling_and_setter_trigger():
    short_ok = analyze_binder_jet_sintering(
        BinderJetSinterSpec('ss_17_4ph', (50.0, 40.0, 25.0), 25.0, overhang_length_mm=6.0, overhang_thickness_mm=4.0)
    )
    long_sag = analyze_binder_jet_sintering(
        BinderJetSinterSpec('ss_17_4ph', (50.0, 40.0, 25.0), 25.0, overhang_length_mm=30.0, overhang_thickness_mm=2.0)
    )
    assert short_ok.needs_sinter_setter is False
    assert long_sag.needs_sinter_setter is True
    assert long_sag.cantilever_sag_mm > short_ok.cantilever_sag_mm * 100.0
    assert any('setter' in w for w in long_sag.warnings)


def test_furnace_batch_cost_amortization_and_ceramic_preset():
    small_batch = analyze_binder_jet_sintering(
        BinderJetSinterSpec('alumina_99', (30.0, 30.0, 15.0), 8.0, n_parts_per_batch=5)
    )
    large_batch = analyze_binder_jet_sintering(
        BinderJetSinterSpec('alumina_99', (30.0, 30.0, 15.0), 8.0, n_parts_per_batch=50)
    )
    assert large_batch.furnace_cost_per_part_usd < small_batch.furnace_cost_per_part_usd
    assert large_batch.total_cost_per_part_usd < small_batch.total_cost_per_part_usd
    assert large_batch.sinter_temp_c == pytest.approx(1600.0, rel=1e-9)


def test_validation_guards():
    with pytest.raises(KeyError, match='Unknown powder'):
        get_binder_jet_powder('unobtanium')
    with pytest.raises(ValueError, match='green_rel_density'):
        analyze_binder_jet_sintering(
            BinderJetSinterSpec('ss_316l', (30.0, 30.0, 20.0), 10.0, green_rel_density=0.99, sintered_rel_density=0.95)
        )
    with pytest.raises(ValueError, match='z_anisotropy_ratio'):
        analyze_binder_jet_sintering(
            BinderJetSinterSpec('ss_316l', (30.0, 30.0, 20.0), 10.0, z_anisotropy_ratio=2.0)
        )


def test_lazy_import_hygiene_no_occ_qt_opengl():
    code = (
        'import sys, kenforma.additive.binder_jet_sintering; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
