"""Tests for Additive v10: Multi-Laser LPBF Scan-Strategy, Thermal History & Build-Rate Optimizer."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.additive.multilaser_lpbf import (
    LPBF_ALLOY_PRESETS,
    MultiLaserLPBFSpec,
    analyze_multilaser_lpbf,
    get_lpbf_alloy_preset,
    optimize_multilaser_count,
)


def test_multilaser_scaling_stitch_penalty_and_recoater_amdahl():
    assert len(LPBF_ALLOY_PRESETS) == 5
    results = [
        analyze_multilaser_lpbf(
            MultiLaserLPBFSpec(
                alloy='ti_6al_4v', part_volume_cm3=250.0, part_height_mm=120.0,
                n_lasers=n_l, n_parts_on_plate=4,
            )
        )
        for n_l in (1, 2, 4, 8)
    ]
    rates = [r.effective_build_rate_cm3_hr for r in results]
    rec_fracs = [r.recoater_time_fraction for r in results]
    assert rates[0] < rates[1] < rates[2] < rates[3]
    assert rec_fracs[0] < rec_fracs[1] < rec_fracs[2] < rec_fracs[3]
    assert results[0].stitch_overhead_fraction == pytest.approx(0.0, abs=1e-12)
    assert results[0].speedup_vs_1_laser == pytest.approx(1.0, rel=1e-9)
    for r in results[1:]:
        assert r.stitch_overhead_fraction > 0.0
        assert 1.0 < r.speedup_vs_1_laser < float(r.n_lasers)


def test_min_layer_time_overheating_and_variable_area_profile():
    # Tapered part: wide base layers + tiny tip layers that fall below min_layer_time_s
    areas = tuple([5000.0] * 50 + [80.0] * 50)
    spec_unenforced = MultiLaserLPBFSpec(
        alloy='inconel_718', part_volume_cm3=50.0, part_height_mm=4.0,
        n_lasers=4, recoater_time_s=6.0, enforce_min_layer_time=False,
        layer_areas_mm2=areas,
    )
    res_un = analyze_multilaser_lpbf(spec_unenforced)
    assert res_un.n_layers == 100
    assert res_un.overheating_layers_count == 50
    assert res_un.overheating_warning is True
    assert res_un.dwell_time_hr == pytest.approx(0.0, abs=1e-12)

    spec_enforced = MultiLaserLPBFSpec(
        alloy='inconel_718', part_volume_cm3=50.0, part_height_mm=4.0,
        n_lasers=4, recoater_time_s=6.0, enforce_min_layer_time=True,
        layer_areas_mm2=areas,
    )
    res_en = analyze_multilaser_lpbf(spec_enforced)
    assert res_en.dwell_time_hr > 0.0
    assert res_en.total_build_time_hr > res_un.total_build_time_hr
    assert res_en.mean_layer_time_s >= get_lpbf_alloy_preset('inconel_718').min_layer_time_s


def test_plate_amortization_and_optimizer():
    single = analyze_multilaser_lpbf(MultiLaserLPBFSpec('al_si10mg', 120.0, 90.0, n_lasers=4, n_parts_on_plate=1))
    batch = analyze_multilaser_lpbf(MultiLaserLPBFSpec('al_si10mg', 120.0, 90.0, n_lasers=4, n_parts_on_plate=4))
    assert batch.cost_per_part_usd < single.cost_per_part_usd
    assert batch.effective_build_rate_cm3_hr > single.effective_build_rate_cm3_hr

    opt_rate = optimize_multilaser_count(
        MultiLaserLPBFSpec('ss_316l', 300.0, 100.0, n_parts_on_plate=4), objective='max_build_rate'
    )
    assert opt_rate.best_n_lasers == 8
    opt_cost = optimize_multilaser_count(
        MultiLaserLPBFSpec('ss_316l', 300.0, 100.0, n_parts_on_plate=4), objective='min_cost'
    )
    assert opt_cost.best_n_lasers in (1, 2, 4, 8)
    assert opt_cost.best_result.cost_per_part_usd == min(c.cost_per_part_usd for c in opt_cost.candidates)

    blob = json.dumps(opt_cost.to_dict())
    assert '"objective": "min_cost"' in blob


def test_validation_guards():
    with pytest.raises(KeyError, match='Unknown alloy'):
        get_lpbf_alloy_preset('mythril')
    with pytest.raises(ValueError, match='n_lasers'):
        analyze_multilaser_lpbf(MultiLaserLPBFSpec('ti_6al_4v', 100.0, 80.0, n_lasers=3))
    with pytest.raises(ValueError, match='layer_areas_mm2'):
        analyze_multilaser_lpbf(MultiLaserLPBFSpec('ti_6al_4v', 100.0, 80.0, layer_areas_mm2=()))
    with pytest.raises(ValueError, match='objective'):
        optimize_multilaser_count(MultiLaserLPBFSpec('ti_6al_4v', 100.0, 80.0), objective='fastest')


def test_lazy_import_hygiene_no_occ_qt_opengl():
    code = (
        'import sys, kenforma.additive.multilaser_lpbf; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
