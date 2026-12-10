"""Tests for SMC/BMC compression molding squeeze-flow, Kamal-Sourour cure & warpage."""

from __future__ import annotations

import json

import pytest

from kenforma.mold.compression_molding import (
    COMPRESSION_SMC_PRESETS,
    CompressionMoldingSpec,
    analyze_compression_molding,
)


def test_compression_molding_presets_and_json_roundtrip() -> None:
    for name, spec in COMPRESSION_SMC_PRESETS.items():
        res = analyze_compression_molding(spec)
        assert res.required_press_tonnage_kn > 150.0, name
        assert res.gel_time_s < res.time_to_90pct_cure_s, name
        assert res.demold_cure_degree >= 0.88, name
        assert res.process_acceptable is True, name
        payload = json.dumps(res.to_dict())
        assert '"process_acceptable": true' in payload


def test_lower_coverage_increases_flow_anisotropy_and_warpage() -> None:
    high_cov = analyze_compression_molding(CompressionMoldingSpec(charge_coverage_ratio=0.80))
    low_cov = analyze_compression_molding(CompressionMoldingSpec(charge_coverage_ratio=0.35))
    assert low_cov.fiber_orientation_anisotropy > high_cov.fiber_orientation_anisotropy
    assert low_cov.warpage_risk_index > high_cov.warpage_risk_index


def test_short_cure_time_flags_undercured_part() -> None:
    undercured = analyze_compression_molding(CompressionMoldingSpec(cure_hold_time_s=15.0))
    assert undercured.demold_cure_degree < 0.88
    assert undercured.process_acceptable is False


def test_validation_rejects_bare_numbers() -> None:
    with pytest.raises(TypeError):
        CompressionMoldingSpec(part_thickness=3.2).validate()  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        CompressionMoldingSpec(charge_coverage_ratio=1.1).validate()
