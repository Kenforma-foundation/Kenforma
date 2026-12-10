"""Tests for kenforma.geometry.brep_property_fuzzer."""

from __future__ import annotations

import pytest

from kenforma.geometry.brep_property_fuzzer import (
    check_euler_poincare,
    generate_fuzz_sequence,
    run_occ_brep_property_fuzz,
)


def test_euler_poincare_and_deterministic_sequence_generation() -> None:
    # Cube: V=8, E=12, F=6, S=1 -> chi=2, genus=0
    cube = check_euler_poincare(8, 12, 6, shells=1)
    assert cube.valid_closed_manifold is True
    assert cube.implied_genus == 0.0

    # Genus-1 torus-like solid: V=16, E=32, F=16, S=1 -> chi=0, genus=1
    torus = check_euler_poincare(16, 32, 16, shells=1)
    assert torus.valid_closed_manifold is True
    assert torus.implied_genus == 1.0

    s1 = generate_fuzz_sequence(42, n_steps=5)
    s2 = generate_fuzz_sequence(42, n_steps=5)
    assert s1 == s2
    assert len(s1) == 5
    assert s1[0].kind == "box"


@pytest.mark.occ
def test_occ_brep_property_fuzz_campaign_and_step(tmp_path) -> None:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer

    report = run_occ_brep_property_fuzz(seeds=(1, 7, 42, 99), n_steps=4)
    assert report.all_passed is True
    assert report.passed_seeds == 4
    assert report.failed_seeds == ()

    sample = report.outcomes[0].shape
    assert BRepCheck_Analyzer(sample).IsValid()
    step_path = tmp_path / "fuzzed_solid.step"
    writer = STEPControl_Writer()
    writer.Transfer(sample, STEPControl_AsIs)
    assert writer.Write(str(step_path)) == IFSelect_RetDone
    assert step_path.stat().st_size > 100
