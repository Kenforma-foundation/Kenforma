"""Unit tests for AI Automated Engineering Trade-Study Matrix Runner."""

from __future__ import annotations

import json

import pytest

from kenforma.ai.trade_study_runner import (
    DEFAULT_MATERIALS,
    DEFAULT_TOPOLOGIES,
    TradeStudyRequirements,
    run_trade_study,
)


def test_trade_study_matrix_pareto_and_reports() -> None:
    req = TradeStudyRequirements(
        study_name="Aerospace Actuator Bracket",
        applied_load_n=1_200.0,
        span_mm=120.0,
        width_mm=40.0,
        thickness_mm=12.0,
        min_safety_factor=1.8,
        operating_temp_c=85.0,
    )
    report = run_trade_study(req)
    assert len(report.options) == len(DEFAULT_MATERIALS) * len(DEFAULT_TOPOLOGIES)
    assert len(report.pareto_front) >= 1
    assert report.recommended is not None
    assert report.recommended.feasible is True
    assert report.recommended.safety_factor >= 1.8

    md = report.to_markdown()
    assert "# Engineering Trade Study: Aerospace Actuator Bracket" in md
    assert "Al-6061-T6" in md and "Ti-6Al-4V" in md and "Inconel-718" in md and "CFRP-IM7" in md

    data = json.loads(report.to_json())
    assert data["recommended_id"] == report.recommended.option_id
    assert len(data["options"]) == 16


def test_trade_study_high_temp_filters_non_superalloys() -> None:
    req = TradeStudyRequirements(
        study_name="Turbine Exhaust Mount",
        applied_load_n=800.0,
        span_mm=90.0,
        width_mm=35.0,
        thickness_mm=10.0,
        min_safety_factor=1.5,
        operating_temp_c=550.0,
    )
    report = run_trade_study(req)
    feasible_materials = {o.material for o in report.options if o.feasible}
    assert feasible_materials == {"Inconel-718"}
    assert report.recommended is not None
    assert report.recommended.material == "Inconel-718"


def test_trade_study_validation() -> None:
    with pytest.raises(ValueError):
        run_trade_study(TradeStudyRequirements("Bad", applied_load_n=-5.0, span_mm=50.0, width_mm=20.0, thickness_mm=5.0))
