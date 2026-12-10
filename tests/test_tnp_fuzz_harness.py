"""Tests for Deterministic TNP Parametric Mutation Fuzzer."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.geometry.tnp_fuzz_harness import (
    TNPFuzzConfig,
    generate_tnp_mutations,
    run_tnp_fuzz_harness,
)


def test_deterministic_mutation_generation_and_import_hygiene():
    cfg = TNPFuzzConfig(seed=101, n_mutations=5)
    m1 = generate_tnp_mutations(cfg)
    m2 = generate_tnp_mutations(cfg)
    assert m1 == m2
    assert len(m1) == 5
    assert all(s.width_mm > 0.0 and s.fillet_radius_mm > 0.0 for s in m1)

    with pytest.raises(ValueError, match='n_mutations'):
        TNPFuzzConfig(n_mutations=0)
    with pytest.raises(ValueError, match='scale_jitter_frac'):
        TNPFuzzConfig(scale_jitter_frac=0.6)

    code = (
        'import sys, kenforma.geometry.tnp_fuzz_harness; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_tnp_fuzz_harness_100pct_face_and_fillet_survival():
    report = run_tnp_fuzz_harness(TNPFuzzConfig(seed=42, n_mutations=6))
    assert report.total_mutations == 6
    assert report.passed_mutations == 6
    assert report.survival_rate == pytest.approx(1.0)
    assert all(o.top_face_survived and o.bottom_face_survived for o in report.outcomes)
    assert all(o.fillet_valid and o.chamfer_valid for o in report.outcomes)
    assert json.dumps(report.to_dict())
