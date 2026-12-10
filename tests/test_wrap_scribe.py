"""Tests for Wrap Scribe / Emboss / Deboss on curved faces (Sprint 102 Track 1)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from kenforma.features.wrap_scribe import (
    WrapFeatureSpec,
    build_wrap_feature_brep,
    export_wrap_step,
    project_wrap_contour,
)
from kenforma.units import mm


@pytest.mark.parametrize('mode', ['scribe', 'emboss', 'deboss'])
def test_wrap_projection_metrics(mode: str) -> None:
    spec = WrapFeatureSpec(
        mode=mode,
        surface_kind='cone',
        base_radius=40.0 * mm,
        top_radius=30.0 * mm,
        host_height=80.0 * mm,
    )
    m = project_wrap_contour(spec)
    assert 20.0 < m.angular_span_deg < 60.0
    assert m.projected_area_mm2 > 400.0
    if mode == 'scribe':
        assert m.expected_volume_delta_mm3 == 0.0
    elif mode == 'emboss':
        assert m.expected_volume_delta_mm3 > 0.0
    else:
        assert m.expected_volume_delta_mm3 < 0.0


def test_wrap_validation() -> None:
    with pytest.raises(TypeError, match='Quantity'):
        project_wrap_contour(WrapFeatureSpec(base_radius=35.0))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match='mode'):
        project_wrap_contour(WrapFeatureSpec(mode='invalid'))


@pytest.mark.occ
def test_wrap_scribe_emboss_deboss_occ(tmp_path: Path) -> None:
    scribe = build_wrap_feature_brep(WrapFeatureSpec(mode='scribe'))
    assert scribe.is_valid is True
    assert scribe.n_faces_after > scribe.n_faces_before
    assert abs(scribe.volume_delta_mm3) < 1e-2

    emboss = build_wrap_feature_brep(WrapFeatureSpec(mode='emboss', depth=3.0 * mm))
    assert emboss.is_valid is True
    assert emboss.volume_delta_mm3 > 500.0

    deboss = build_wrap_feature_brep(WrapFeatureSpec(mode='deboss', depth=3.0 * mm))
    assert deboss.is_valid is True
    assert deboss.volume_delta_mm3 < -500.0

    step_file = export_wrap_step(emboss, tmp_path / 'wrap_emboss.step')
    assert step_file.exists()
    assert step_file.stat().st_size > 5_000


def test_wrap_zero_occ_and_sketch_probe() -> None:
    code = (
        'import sys\n'
        'import kenforma.sketch\n'
        'from kenforma.features.wrap_scribe import WrapFeatureSpec, project_wrap_contour\n'
        'm = project_wrap_contour(WrapFeatureSpec())\n'
        'assert m.projected_area_mm2 > 100.0\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, bad\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
