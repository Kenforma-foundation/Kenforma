"""Tests for cadena_gym v2 (25 SolidWorks/NX fixtures) and deterministic MCP eval harness."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.ai import (
    CADEvalCase,
    CADEvalScore,
    evaluate_candidate_source,
    evaluate_eval_suite,
    run_cadena_gym,
    score_cadena_gym,
    shipped_cadena_gym_fixtures,
)
from kenforma.part import Material, Part
from kenforma.units import UnitSystem

_VALID_BLOCK_SOURCE = """# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='eval_block',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane)
def base_sk(sk):
    sk.polyline(
        [(0 * mm, 0 * mm), (20 * mm, 0 * mm), (20 * mm, 10 * mm), (0 * mm, 10 * mm)],
        name='rect',
    )
    return sk

part.extrude(base_sk, depth=5 * mm, name='Block')
"""

_BROKEN_SOURCE = """# Classification: UNCONTROLLED
from kenforma.part import Part
part = Part(name='broken')
part.extrude('no_such_sketch', depth=10)
"""


def test_all_25_shipped_cadena_gym_fixtures_pass_strictly():
    fixtures = shipped_cadena_gym_fixtures()
    assert len(fixtures) == 25
    for fx in fixtures:
        part = Part(units=UnitSystem('mm', 'degree'), name=fx.id, material=Material.steel())
        result = run_cadena_gym(part, fx)
        scored = score_cadena_gym(result, fx)
        assert scored.passed is True, f'{fx.id} failed: {scored.checks}'
        assert result.best_score == pytest.approx(1.0, rel=1e-9)
        assert part.get_feature('extra') is None


def test_mcp_eval_harness_plain_tier_valid_and_broken():
    ok_score = evaluate_candidate_source(
        _VALID_BLOCK_SOURCE,
        case_id='valid_block',
        use_occ=False,
    )
    assert isinstance(ok_score, CADEvalScore)
    assert ok_score.check_clean is True
    assert ok_score.zero_dof_warnings is True
    assert ok_score.n_features == 2
    assert ok_score.occ_evaluated is False
    assert ok_score.overall_score == pytest.approx(1.0, rel=1e-9)
    assert ok_score.passed is True

    bad_score = evaluate_candidate_source(
        _BROKEN_SOURCE,
        case_id='broken_block',
        use_occ=False,
    )
    assert bad_score.check_clean is False
    assert bad_score.passed is False
    assert bad_score.overall_score < 0.5

    suite = evaluate_eval_suite(
        [
            CADEvalCase('ok', 'Valid 20x10x5 block', _VALID_BLOCK_SOURCE),
            CADEvalCase('bad', 'Broken script', _BROKEN_SOURCE),
        ],
        use_occ=False,
    )
    payload = json.loads(json.dumps(suite))
    assert payload['n_cases'] == 2
    assert payload['n_passed'] == 1
    assert payload['pass_rate'] == pytest.approx(0.5)


@pytest.mark.occ
def test_mcp_eval_harness_occ_volume_brep_and_dfm():
    # Exact expected volume: 20 * 10 * 5 = 1000 mm^3
    score = evaluate_candidate_source(
        _VALID_BLOCK_SOURCE,
        case_id='occ_block',
        expected_volume_mm3=1000.0,
        volume_rel_tol=0.01,
        run_dfm=True,
        use_occ=True,
    )
    assert score.occ_evaluated is True
    assert score.brep_valid is True
    assert score.euler_poincare_valid is True
    assert score.volume_mm3 == pytest.approx(1000.0, rel=1e-3)
    assert score.volume_rel_error is not None and score.volume_rel_error < 1e-3
    assert score.volume_score == pytest.approx(1.0, rel=1e-9)
    assert score.dfm_pass_rate is not None and 0.0 <= score.dfm_pass_rate <= 1.0
    assert score.passed is True
    assert score.overall_score > 0.8

    # Wrong expected volume fails volume check
    wrong_vol = evaluate_candidate_source(
        _VALID_BLOCK_SOURCE,
        case_id='occ_wrong_vol',
        expected_volume_mm3=5000.0,
        volume_rel_tol=0.02,
        use_occ=True,
    )
    assert wrong_vol.passed is False
    assert wrong_vol.overall_score < score.overall_score


def test_zero_occ_llm_http_qt_imports_in_fresh_subprocess():
    code = (
        'import sys\n'
        'from kenforma.ai import CADEvalCase, CADEvalScore, evaluate_candidate_source, '
        'evaluate_eval_suite, shipped_cadena_gym_fixtures\n'
        'forbidden = ("OCC", "PyQt6", "httpx", "requests", "openai", "anthropic", "google.genai")\n'
        'bad = [m for m in sys.modules if any(m == f or m.startswith(f + ".") for f in forbidden)]\n'
        'assert not bad, f"forbidden imports loaded: {bad}"\n'
        'assert len(shipped_cadena_gym_fixtures()) == 25\n'
        'print("ZERO_OCC_LLM_HTTP_QT_OK")\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=True)
    assert 'ZERO_OCC_LLM_HTTP_QT_OK' in proc.stdout
