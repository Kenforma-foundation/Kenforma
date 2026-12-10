"""Tests for kenforma.plm.cost_estimator (zero OCC/PyQt6/OpenGL)."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.plm.cost_estimator import (
    DEFAULT_VOLUME_TIERS,
    RAW_MATERIAL_COSTS,
    VALID_PROCESSES,
    CostBreakdown,
    ProcessComparisonResult,
    RawMaterialCost,
    compare_processes,
    estimate_manufacturing_cost,
    resolve_material,
)


class TestRawMaterials:
    def test_required_material_presets_and_serialization(self) -> None:
        expected = {
            'aluminum_6061',
            'steel_1018',
            'stainless_304',
            'titanium_ti64',
            'abs_resin',
            'pa12_powder',
        }
        assert expected.issubset(set(RAW_MATERIAL_COSTS))
        for key in expected:
            mat = RAW_MATERIAL_COSTS[key]
            assert mat.key == key
            assert mat.density_g_cm3 > 0.0
            assert mat.cost_usd_per_kg > 0.0
            d = mat.to_dict()
            assert json.loads(json.dumps(d)) == d

    def test_resolve_material_and_validation(self) -> None:
        assert resolve_material('ALUMINUM-6061') is RAW_MATERIAL_COSTS['aluminum_6061']
        assert resolve_material('  Titanium Ti64 ') is RAW_MATERIAL_COSTS['titanium_ti64']
        custom = RawMaterialCost('brass_360', 'Brass 360', 8.5, 9.2, 0.9, 0.2)
        assert resolve_material(custom) is custom
        with pytest.raises(KeyError, match='Unknown material'):
            resolve_material('vibranium')
        with pytest.raises(TypeError, match='preset name'):
            resolve_material(42)  # type: ignore[arg-type]
        with pytest.raises(ValueError, match='density_g_cm3'):
            RawMaterialCost('bad', 'Bad', 0.0, 5.0)


class TestManufacturingCostModel:
    @pytest.mark.parametrize('process', VALID_PROCESSES)
    def test_unit_cost_strictly_decreases_with_volume(self, process: str) -> None:
        bd = estimate_manufacturing_cost(
            process=process,
            part_volume_cm3=45.0,
            bounding_volume_cm3=120.0,
            material='aluminum_6061' if process != 'injection_molding' else 'abs_resin',
            quantity=100,
        )
        assert isinstance(bd, CostBreakdown)
        assert tuple(pt.quantity for pt in bd.volume_curve) == DEFAULT_VOLUME_TIERS
        unit_costs = [pt.unit_cost_usd for pt in bd.volume_curve]
        for lo, hi in zip(unit_costs, unit_costs[1:]):
            assert lo > hi, f'{process}: expected strictly decreasing cost, got {unit_costs}'
        assert math.isclose(bd.total_cost_usd, bd.unit_cost_usd * bd.quantity, rel_tol=1e-12)
        assert math.isclose(
            bd.unit_cost_usd,
            bd.net_material_cost_usd
            + bd.machine_cost_usd
            + bd.amortized_setup_per_unit_usd
            + bd.amortized_tooling_per_unit_usd,
            rel_tol=1e-12,
        )
        payload = bd.to_dict()
        assert json.loads(json.dumps(payload)) == payload

    def test_buy_to_fly_scrap_impact_titanium_vs_aluminum(self) -> None:
        al_low_btf = estimate_manufacturing_cost(
            'cnc_3axis', 50.0, 75.0, 'aluminum_6061', quantity=100,
        )
        al_high_btf = estimate_manufacturing_cost(
            'cnc_3axis', 50.0, 300.0, 'aluminum_6061', quantity=100,
        )
        ti_high_btf = estimate_manufacturing_cost(
            'cnc_3axis', 50.0, 300.0, 'titanium_ti64', quantity=100,
        )
        assert al_high_btf.buy_to_fly_ratio > al_low_btf.buy_to_fly_ratio
        assert al_high_btf.scrap_cost_usd > al_low_btf.scrap_cost_usd
        assert al_high_btf.unit_cost_usd > al_low_btf.unit_cost_usd

        # Titanium has >10x raw cost/kg and 3x machinability penalty vs Aluminum 6061
        assert math.isclose(
            ti_high_btf.buy_to_fly_ratio, al_high_btf.buy_to_fly_ratio, rel_tol=1e-12
        )
        assert ti_high_btf.scrap_cost_usd > 10.0 * al_high_btf.scrap_cost_usd
        assert ti_high_btf.machine_cost_usd > 2.0 * al_high_btf.machine_cost_usd
        assert ti_high_btf.unit_cost_usd > 3.0 * al_high_btf.unit_cost_usd

    def test_custom_setup_and_tooling_overrides(self) -> None:
        bd = estimate_manufacturing_cost(
            'injection_molding',
            part_volume_cm3=30.0,
            bounding_volume_cm3=60.0,
            material='abs_resin',
            quantity=500,
            setup_cost_usd=500.0,
            tooling_cost_usd=15000.0,
        )
        assert math.isclose(bd.amortized_setup_per_unit_usd, 1.0, rel_tol=1e-12)
        assert math.isclose(bd.amortized_tooling_per_unit_usd, 30.0, rel_tol=1e-12)


class TestProcessComparisonAndBreakevens:
    def test_injection_molding_wins_high_vol_vs_am_low_vol(self) -> None:
        cmp = compare_processes(
            part_volume_cm3=35.0,
            bounding_volume_cm3=90.0,
            material='abs_resin',
            quantities=(1, 10, 100, 1000, 10000),
            processes=('am_fdm', 'cnc_3axis', 'injection_molding'),
        )
        assert isinstance(cmp, ProcessComparisonResult)
        assert cmp.winner_by_quantity[1] == 'am_fdm'
        assert cmp.winner_by_quantity[10000] == 'injection_molding'
        assert len(cmp.breakevens) >= 1

        # Verify each breakeven crossover actually switches cost ordering
        for be in cmp.breakevens:
            assert be.crossover_quantity > 1
            c_low_at = estimate_manufacturing_cost(
                be.process_low_vol, 35.0, 90.0, 'abs_resin', be.crossover_quantity,
            ).unit_cost_usd
            c_high_at = estimate_manufacturing_cost(
                be.process_high_vol, 35.0, 90.0, 'abs_resin', be.crossover_quantity,
            ).unit_cost_usd
            assert c_high_at <= c_low_at
            c_low_prev = estimate_manufacturing_cost(
                be.process_low_vol, 35.0, 90.0, 'abs_resin', be.crossover_quantity - 1,
            ).unit_cost_usd
            c_high_prev = estimate_manufacturing_cost(
                be.process_high_vol, 35.0, 90.0, 'abs_resin', be.crossover_quantity - 1,
            ).unit_cost_usd
            assert c_high_prev > c_low_prev

        payload = cmp.to_dict()
        assert json.loads(json.dumps(payload)) == payload
        assert payload['winner_by_quantity']['1'] == 'am_fdm'
        assert payload['winner_by_quantity']['10000'] == 'injection_molding'


class TestRefusals:
    def test_invalid_inputs_refused(self) -> None:
        with pytest.raises(ValueError, match='Unknown process'):
            estimate_manufacturing_cost('sand_casting', 50.0, 100.0, 'aluminum_6061')
        with pytest.raises(KeyError, match='Unknown material'):
            estimate_manufacturing_cost('cnc_3axis', 50.0, 100.0, 'unobtainium')
        with pytest.raises(ValueError, match='bounding_volume_cm3'):
            estimate_manufacturing_cost('cnc_3axis', 100.0, 50.0, 'aluminum_6061')
        with pytest.raises(ValueError, match='finite and > 0'):
            estimate_manufacturing_cost('cnc_3axis', 0.0, 50.0, 'aluminum_6061')
        with pytest.raises(ValueError, match='>= 1'):
            estimate_manufacturing_cost('cnc_3axis', 50.0, 100.0, 'aluminum_6061', quantity=0)
        with pytest.raises(TypeError, match='positive integer'):
            estimate_manufacturing_cost('cnc_3axis', 50.0, 100.0, 'aluminum_6061', quantity=True)
        with pytest.raises(ValueError, match='finite and >= 0'):
            estimate_manufacturing_cost('cnc_3axis', 50.0, 100.0, 'aluminum_6061', setup_cost_usd=-10.0)
        with pytest.raises(ValueError, match='non-empty'):
            compare_processes(50.0, 100.0, 'aluminum_6061', quantities=())
        with pytest.raises(ValueError, match='non-empty'):
            compare_processes(50.0, 100.0, 'aluminum_6061', processes=())


class TestZeroHeavyImports:
    def test_fresh_subprocess_zero_occ_pyqt_opengl(self) -> None:
        code = (
            "import sys; "
            "import kenforma.plm.cost_estimator as ce; "
            "res = ce.compare_processes(35.0, 90.0, 'abs_resin'); "
            "assert res.winner_by_quantity[10000] == 'injection_molding'; "
            "bad = [k for k in sys.modules if k.startswith(('OCC', 'PyQt6', 'OpenGL'))]; "
            "assert not bad, f'Heavy modules loaded: {bad}'"
        )
        proc = subprocess.run(
            [sys.executable, '-c', code],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr
