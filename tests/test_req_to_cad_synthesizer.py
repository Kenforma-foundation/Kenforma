"""Tests for AI Generative Requirement-to-CAD Synthesizer (Sprint 140 Track 1)."""

from __future__ import annotations

from pathlib import Path
import pytest

from kenforma.ai.req_to_cad_synthesizer import (
    parse_requirement_spec,
    synthesize_requirement_to_cad,
)


def test_parse_and_synthesize_valid_kenforma_source_with_rfq(tmp_path: Path) -> None:
    text = (
        "Part: GimbalBracket; Load: 1800 N; Span: 90 mm; "
        "MaxEnvelope: 55x35 mm; Material: aluminum_6061; SF: 2.0; "
        "Process: cnc_3axis; Hole: 10 mm; Qty: 20"
    )
    req = parse_requirement_spec(text)
    assert req.part_name == "GimbalBracket"
    assert req.load_n == pytest.approx(1800.0)
    assert req.max_width_mm == pytest.approx(55.0)
    assert req.quantity == 20

    res = synthesize_requirement_to_cad(req, output_dir=tmp_path)
    assert res.runner_success is True
    assert res.runner_errors == ()
    assert res.feature_count >= 3
    assert res.dimensions.safety_factor >= 2.0
    assert res.dimensions.dfm_passed is True
    assert res.all_gates_passed is True
    assert len(res.rfq_package.package_sha256) == 64
    assert (tmp_path / "gimbalbracket.kenforma").exists()

    # Deterministic repeat produces identical source SHA-256
    res2 = synthesize_requirement_to_cad(text)
    assert res2.source_sha256 == res.source_sha256
    assert res.to_dict()["schema"] == "kenforma.req_to_cad_synthesizer.v1"


def test_dict_input_titanium_and_invalid_material_raises() -> None:
    res = synthesize_requirement_to_cad(
        {"part_name": "TiLug", "load_n": 4000.0, "span_mm": 80.0, "material": "titanium_6al4v", "sf": 1.8}
    )
    assert res.runner_success is True
    assert res.all_gates_passed is True

    with pytest.raises(ValueError, match="Unsupported material_key"):
        parse_requirement_spec({"material": "unobtainium"})
