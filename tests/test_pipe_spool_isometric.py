"""Tests for ASME B31.3 pipe-spool isometric SVG generator."""

from __future__ import annotations

import pytest

from kenforma.routing.pipe_spool_isometric import (
    PipeSpoolSegment,
    SpoolDesignSpec,
    generate_pipe_spool_isometric,
)


def test_pipe_spool_isometric_svg_and_hydrotest() -> None:
    spec = SpoolDesignSpec(
        spool_id="SP-101A",
        line_number="L-200-316L-2",
        design_pressure_bar=30.0,
        design_temp_c=150.0,
        hydrotest_factor=1.5,
    )
    segs = [
        PipeSpoolSegment("P1", (0.0, 0.0, 0.0), (600.0, 0.0, 0.0), nps='2"'),
        PipeSpoolSegment("P2", (600.0, 0.0, 0.0), (600.0, 450.0, 0.0), nps='2"'),
        PipeSpoolSegment("P3", (600.0, 450.0, 0.0), (600.0, 450.0, 350.0), nps='2"', is_field_weld=True),
    ]
    res = generate_pipe_spool_isometric(spec, segs)
    assert abs(res.total_pipe_length_mm - 1400.0) < 1e-6
    assert abs(res.hydrotest_pressure_bar - 45.0) < 1e-6
    assert [w.weld_tag for w in res.weld_balloons] == ["SW1", "SW2", "FW3"]
    assert len(res.cut_bom) == 1
    assert res.cut_bom[0].piece_count == 3
    assert "<svg" in res.svg_text and "ASME B31.3 HYDROTEST" in res.svg_text
    assert 'id="north-arrow"' in res.svg_text


def test_pipe_spool_determinism_and_validation() -> None:
    spec = SpoolDesignSpec("SP-01")
    segs = [PipeSpoolSegment("P1", (0.0, 0.0, 0.0), (100.0, 0.0, 0.0))]
    r1 = generate_pipe_spool_isometric(spec, segs)
    r2 = generate_pipe_spool_isometric(spec, segs)
    assert r1.sha256 == r2.sha256

    with pytest.raises(ValueError):
        generate_pipe_spool_isometric(spec, [])
    with pytest.raises(ValueError):
        PipeSpoolSegment("BAD", (0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
