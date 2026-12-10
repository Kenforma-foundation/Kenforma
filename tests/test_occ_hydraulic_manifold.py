"""Tests for OCC Hydraulic Manifold Block with Intersecting Cross-Drilled Galleries."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.physics.occ_hydraulic_manifold import (
    ManifoldBlockSpec,
    ManifoldBoreSpec,
    analyze_hydraulic_manifold,
    build_hydraulic_manifold_occ,
)
from kenforma.units import degree, inch, mm


def _sample_manifold_spec() -> ManifoldBlockSpec:
    """120x80x60 mm manifold with intersecting P-gallery + separate T-gallery."""
    bores = (
        ManifoldBoreSpec('P_main', (0.0, 25.0, 30.0), (100.0, 25.0, 30.0), 12.0 * mm, 'P'),
        ManifoldBoreSpec('P_port_top', (50.0, 25.0, 30.0), (50.0, 25.0, 60.0), 10.0 * mm, 'P'),
        ManifoldBoreSpec('T_main', (0.0, 58.0, 30.0), (100.0, 58.0, 30.0), 12.0 * mm, 'T'),
        ManifoldBoreSpec('T_port_top', (75.0, 58.0, 30.0), (75.0, 58.0, 60.0), 10.0 * mm, 'T'),
    )
    return ManifoldBlockSpec(
        length_x=120.0 * mm, width_y=80.0 * mm, height_z=60.0 * mm,
        bores=bores, working_pressure_mpa=21.0, flow_rate_lpm=40.0,
        material_yield_mpa=275.0, min_wall_allowance=5.0 * mm,
    )


def test_import_has_zero_occ_pyqt_opengl_footprint() -> None:
    """Importing occ_hydraulic_manifold in a fresh interpreter pulls zero OCC/Qt/GL."""
    code = (
        'import sys\n'
        'import kenforma.physics.occ_hydraulic_manifold\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_manifold_hydraulics_breakout_clearance_and_lame_rating() -> None:
    """Verify velocity, Darcy dP, exact 3D inter-gallery wall clearance, and Lamé stress."""
    spec = _sample_manifold_spec()
    res = analyze_hydraulic_manifold(spec)

    # P_main (y=25, r=6) vs T_main (y=58, r=6) -> wall = 33 - 12 = 21 mm
    assert res.min_inter_gallery_wall_mm == pytest.approx(21.0, rel=1e-9)
    assert res.breakout_risk is False
    assert res.total_pressure_drop_kpa > 0.0
    assert res.max_velocity_m_s > 0.0
    assert res.lame_safety_factor > 1.5
    assert res.passes_design is True

    # Moving T_main close to P_main triggers breakout risk
    tight_bores = (
        ManifoldBoreSpec('P_main', (0.0, 25.0, 30.0), (100.0, 25.0, 30.0), 12.0 * mm, 'P'),
        ManifoldBoreSpec('T_close', (0.0, 39.0, 30.0), (100.0, 39.0, 30.0), 12.0 * mm, 'T'),
    )
    tight_spec = ManifoldBlockSpec(120.0 * mm, 80.0 * mm, 60.0 * mm, tight_bores, min_wall_allowance=5.0 * mm)
    tight_res = analyze_hydraulic_manifold(tight_spec)
    assert tight_res.min_inter_gallery_wall_mm == pytest.approx(2.0, rel=1e-9)
    assert tight_res.breakout_risk is True
    assert tight_res.passes_design is False

    payload = json.loads(json.dumps(res.to_dict()))
    assert payload['passes_design'] is True


def test_inch_mm_pint_parity_and_refusals() -> None:
    """Equivalent inch/mm specs match exactly; bad Pint types & zero-length bores fail."""
    b_mm = (
        ManifoldBoreSpec('P', (0.0, 25.4, 25.4), (76.2, 25.4, 25.4), 12.7 * mm, 'P'),
        ManifoldBoreSpec('T', (0.0, 50.8, 25.4), (76.2, 50.8, 25.4), 12.7 * mm, 'T'),
    )
    b_in = (
        ManifoldBoreSpec('P', (0.0 * inch, 1.0 * inch, 1.0 * inch), (3.0 * inch, 1.0 * inch, 1.0 * inch), 0.5 * inch, 'P'),
        ManifoldBoreSpec('T', (0.0 * inch, 2.0 * inch, 1.0 * inch), (3.0 * inch, 2.0 * inch, 1.0 * inch), 0.5 * inch, 'T'),
    )
    r_mm = analyze_hydraulic_manifold(ManifoldBlockSpec(101.6 * mm, 76.2 * mm, 50.8 * mm, b_mm))
    r_in = analyze_hydraulic_manifold(ManifoldBlockSpec(4.0 * inch, 3.0 * inch, 2.0 * inch, b_in))
    assert r_in.min_inter_gallery_wall_mm == pytest.approx(r_mm.min_inter_gallery_wall_mm, rel=1e-9)
    assert r_in.total_pressure_drop_kpa == pytest.approx(r_mm.total_pressure_drop_kpa, rel=1e-9)

    with pytest.raises(TypeError):
        ManifoldBoreSpec('P', (0, 10, 10), (50, 10, 10), 10.0)
    with pytest.raises(TypeError):
        ManifoldBoreSpec('P', (0, 10, 10), (50, 10, 10), 10.0 * degree)
    with pytest.raises(ValueError, match='strictly positive length'):
        ManifoldBoreSpec('P', (10, 10, 10), (10, 10, 10), 10.0 * mm)
    with pytest.raises(TypeError):
        ManifoldBlockSpec(120.0, 80.0 * mm, 60.0 * mm, b_mm)


@pytest.mark.occ
def test_build_hydraulic_manifold_occ_valid_bbox_and_net_volume() -> None:
    """Build real OCC B-Rep manifold block with intersecting cross-drilled galleries."""
    spec = _sample_manifold_spec()
    res = build_hydraulic_manifold_occ(spec)
    assert res.is_valid is True
    assert res.gross_volume_mm3 == pytest.approx(120.0 * 80.0 * 60.0, rel=1e-9)
    assert 0.0 < res.net_volume_mm3 < res.gross_volume_mm3

    # Exact bounding box matches manifold block dimensions
    xmin, ymin, zmin, xmax, ymax, zmax = res.bbox_mm
    assert (xmax - xmin) == pytest.approx(120.0, abs=1e-3)
    assert (ymax - ymin) == pytest.approx(80.0, abs=1e-3)
    assert (zmax - zmin) == pytest.approx(60.0, abs=1e-3)

    # Removed volume is strictly less than sum of individual cylinder volumes (due to T-junction overlap)
    sum_cyl_vol = sum(0.25 * math.pi * (b.diameter_mm ** 2) * b.length_mm for b in spec.bores)
    assert 0.85 * sum_cyl_vol < res.removed_volume_mm3 < sum_cyl_vol

    payload = json.loads(json.dumps(res.to_dict()))
    assert payload['is_valid'] is True
    assert payload['net_volume_mm3'] == pytest.approx(res.net_volume_mm3, abs=1e-2)
