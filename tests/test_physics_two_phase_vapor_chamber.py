"""Tests for kenforma.physics.two_phase_vapor_chamber (boiling, condensation & vapor chamber)."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.physics.two_phase_vapor_chamber import (
    TWO_PHASE_FLUIDS,
    FilmCondensationSpec,
    PoolBoilingSpec,
    VaporChamberSpec,
    analyze_film_condensation,
    analyze_pool_boiling,
    analyze_vapor_chamber_spreader,
)
from kenforma.units import mm


def test_rohsenow_pool_boiling_and_zuber_chf_scaling() -> None:
    low = analyze_pool_boiling(PoolBoilingSpec('water_100c', excess_temp_c=8.0))
    high = analyze_pool_boiling(PoolBoilingSpec('water_100c', excess_temp_c=16.0))
    assert high.heat_flux_w_m2 == pytest.approx(low.heat_flux_w_m2 * 8.0, rel=1e-9)
    assert 90.0 < low.zuber_chf_w_cm2 < 140.0
    assert low.below_chf is True
    assert low.chf_safety_factor > 1.0

    fc72 = analyze_pool_boiling(PoolBoilingSpec('fc72_dielectric', excess_temp_c=10.0))
    assert fc72.zuber_chf_w_cm2 < low.zuber_chf_w_cm2
    assert set(TWO_PHASE_FLUIDS) == {'water_100c', 'r134a', 'fc72_dielectric', 'ammonia'}
    payload = json.loads(json.dumps(low.to_dict()))
    assert payload['below_chf'] is True


def test_nusselt_film_condensation_plate_and_tube() -> None:
    plate = analyze_film_condensation(FilmCondensationSpec(100.0 * mm, 10.0, 'water_100c', 'vertical_plate'))
    tube = analyze_film_condensation(FilmCondensationSpec(25.0 * mm, 10.0, 'water_100c', 'horizontal_tube'))
    assert plate.condensation_htc_w_m2k > 5000.0
    assert tube.condensation_htc_w_m2k > plate.condensation_htc_w_m2k
    assert plate.condensate_flux_kg_m2s > 0.0
    payload = json.loads(json.dumps(tube.to_dict()))
    assert payload['geometry'] == 'horizontal_tube'


def test_vapor_chamber_spreader_outperforms_thin_solid_copper() -> None:
    res = analyze_vapor_chamber_spreader(VaporChamberSpec(
        spreader_length=120.0 * mm,
        spreader_width=100.0 * mm,
        spreader_thickness=3.0 * mm,
        source_length=20.0 * mm,
        source_width=20.0 * mm,
        heat_load_w=150.0,
        sink_htc_w_m2k=1500.0,
        fluid='water_100c',
    ))
    assert res.outperforms_copper is True
    assert res.passes_chf is True
    assert res.vapor_chamber_total_r_k_w < res.copper_total_r_k_w
    assert res.effective_conductivity_w_mk > 390.0
    assert res.temp_reduction_c > 5.0
    payload = json.loads(json.dumps(res.to_dict()))
    assert payload['outperforms_copper'] is True


def test_validation_refuses_bare_numbers_and_bad_geometry() -> None:
    with pytest.raises(ValueError, match='fluid'):
        analyze_pool_boiling(PoolBoilingSpec('mercury', 10.0))
    with pytest.raises(TypeError, match='length Quantity'):
        analyze_film_condensation(FilmCondensationSpec(100.0, 10.0))
    with pytest.raises(ValueError, match='fit inside'):
        analyze_vapor_chamber_spreader(VaporChamberSpec(
            50.0 * mm, 50.0 * mm, 3.0 * mm, 60.0 * mm, 20.0 * mm, 100.0,
        ))


def test_zero_occ_qt_opengl_import_hygiene() -> None:
    code = (
        'import sys; '
        'import kenforma.physics.two_phase_vapor_chamber as m; '
        'bad = [k for k in sys.modules if k.startswith(("OCC", "PyQt", "OpenGL"))]; '
        'assert not bad, f"Unexpected heavy imports: {bad}"; '
        'assert hasattr(m, "analyze_vapor_chamber_spreader")'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout
