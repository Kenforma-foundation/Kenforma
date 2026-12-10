"""Tests for the Parametric Assembly Exploded View Engine."""

from __future__ import annotations

import json
import subprocess
import sys

import numpy as np
import pytest

from kenforma.assembly.exploded_view import (
    ExplodedViewResult,
    ExplodeStep,
    ExplosionTrail,
    evaluate_exploded_poses,
    generate_auto_explosion,
)
from kenforma.units import degree, inch, mm


def test_zero_occ_qt_opengl_import_probe():
    """Importing kenforma.assembly.exploded_view must pull zero OCC, PyQt6, or OpenGL."""
    code = (
        'import sys, kenforma.assembly.exploded_view; '
        'bad = [m for m in sys.modules '
        'if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Unexpected heavy imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_progress_interpolation_and_cumulative_multi_step():
    """Exact progress=0.0/0.5/1.0 interpolation and cumulative multi-step translation."""
    base = {
        'housing': np.eye(4, dtype=np.float64),
        'cover': np.eye(4, dtype=np.float64),
        'bolt': np.eye(4, dtype=np.float64),
    }
    steps = (
        ExplodeStep(('cover', 'bolt'), (0.0, 0.0, 2.0), 40.0 * mm, order=1),
        ExplodeStep(('bolt',), (0.0, 0.0, 1.0), 20.0 * mm, order=2),
    )

    r0 = evaluate_exploded_poses(base, steps, progress=0.0)
    assert isinstance(r0, ExplodedViewResult)
    for name in base:
        assert np.allclose(r0.transforms[name], np.eye(4), atol=1e-12)

    r_half = evaluate_exploded_poses(base, steps, progress=0.5)
    assert r_half.transforms['housing'][:3, 3] == pytest.approx([0.0, 0.0, 0.0], abs=1e-12)
    assert r_half.transforms['cover'][:3, 3] == pytest.approx([0.0, 0.0, 0.020], abs=1e-12)
    assert r_half.transforms['bolt'][:3, 3] == pytest.approx([0.0, 0.0, 0.030], abs=1e-12)

    r1 = evaluate_exploded_poses(base, steps, progress=1.0)
    assert r1.transforms['cover'][:3, 3] == pytest.approx([0.0, 0.0, 0.040], abs=1e-12)
    assert r1.transforms['bolt'][:3, 3] == pytest.approx([0.0, 0.0, 0.060], abs=1e-12)

    trails_by_name = {t.instance_name: t for t in r1.trails}
    assert isinstance(trails_by_name['bolt'], ExplosionTrail)
    assert trails_by_name['bolt'].start_mm == pytest.approx((0.0, 0.0, 0.0), abs=1e-9)
    assert trails_by_name['bolt'].end_mm == pytest.approx((0.0, 0.0, 60.0), abs=1e-9)
    assert trails_by_name['bolt'].displacement_mm == pytest.approx(60.0, abs=1e-9)


def test_auto_explosion_separates_concentric_and_stacked_overlapping_aabbs():
    """Auto-explosion cleanly separates concentric, stacked, and radial overlapping AABBs."""
    bboxes = {
        'base': ((-25.0, -25.0, 0.0), (25.0, 25.0, 10.0)),
        'bearing': ((-15.0, -15.0, 2.0), (15.0, 15.0, 14.0)),
        'shaft': ((-8.0, -8.0, 0.0), (8.0, 8.0, 30.0)),
        'bolt_left': ((-22.0, -2.0, 8.0), (-18.0, 2.0, 20.0)),
        'bolt_right': ((18.0, -2.0, 8.0), (22.0, 2.0, 20.0)),
    }
    base_tf = {name: np.eye(4, dtype=np.float64) for name in bboxes}

    steps = generate_auto_explosion(bboxes, primary_axis=(0.0, 0.0, 1.0), gap_mm=20.0)
    assert len(steps) >= 4

    # At progress=0.0, parts overlap (not separated)
    r0 = evaluate_exploded_poses(base_tf, steps, progress=0.0, instance_bboxes_mm=bboxes)
    assert r0.separated_all_pairs is False
    assert r0.min_gap_mm <= 0.0

    # At progress=1.0, every pair is separated by >= 20.0 mm
    r1 = evaluate_exploded_poses(base_tf, steps, progress=1.0, instance_bboxes_mm=bboxes)
    assert r1.separated_all_pairs is True
    assert r1.min_gap_mm >= 20.0 * 0.99

    # JSON serialization roundtrip
    decoded = json.loads(json.dumps(r1.to_dict()))
    assert decoded['separated_all_pairs'] is True
    assert decoded['min_gap_mm'] >= 20.0 * 0.99
    assert len(decoded['trails']) == len(bboxes)


def test_inch_mm_pint_equivalence_and_input_refusals():
    """Inch and mm ExplodeStep distances match; bare numbers and invalid inputs raise."""
    s_in = ExplodeStep(('part_a',), (1.0, 0.0, 0.0), 1.0 * inch)
    s_mm = ExplodeStep(('part_a',), (1.0, 0.0, 0.0), 25.4 * mm)
    assert s_in.distance_mm == pytest.approx(s_mm.distance_mm, rel=1e-9)

    with pytest.raises(TypeError):
        ExplodeStep(('part_a',), (0.0, 0.0, 1.0), 20.0)
    with pytest.raises(TypeError):
        ExplodeStep(('part_a',), (0.0, 0.0, 1.0), 15.0 * degree)
    with pytest.raises(ValueError):
        ExplodeStep(('part_a',), (0.0, 0.0, 0.0), 10.0 * mm)
    with pytest.raises(ValueError):
        ExplodeStep(('part_a',), (0.0, 0.0, 1.0), -5.0 * mm)

    base = {'part_a': np.eye(4, dtype=np.float64)}
    with pytest.raises(ValueError):
        evaluate_exploded_poses(base, (s_mm,), progress=1.5)
    with pytest.raises(ValueError):
        evaluate_exploded_poses(base, (s_mm,), progress=-0.1)
    with pytest.raises(KeyError):
        evaluate_exploded_poses(base, (ExplodeStep(('unknown',), (1, 0, 0), 10.0 * mm),))
