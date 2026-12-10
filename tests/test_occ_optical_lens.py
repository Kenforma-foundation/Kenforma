"""Tests for OCC Optical Lens / Mirror Mount & Paraxial ABCD Ray-Trace Builder."""

from __future__ import annotations

import json
import math
from pathlib import Path
import subprocess
import sys

import pytest

from kenforma.physics.occ_optical_lens import (
    OPTICAL_GLASS_PRESETS,
    OpticalLensSpec,
    analyze_optical_lens,
    build_optical_lens_bezel_occ,
    trace_paraxial_ray,
)
from kenforma.units import inch, mm


def test_zero_occ_qt_gl_import_probe() -> None:
    """Importing occ_optical_lens must pull zero OCC, PyQt6, or OpenGL."""
    code = (
        "import sys; "
        "import kenforma.physics.occ_optical_lens as ol; "
        "bad = [m for m in sys.modules if m.startswith(('OCC', 'PyQt6', 'OpenGL'))]; "
        "assert not bad, f'Forbidden imports loaded: {bad}'"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_biconvex_abcd_lensmaker_and_paraxial_focus() -> None:
    """Thick biconvex lens matches Lensmaker EFL, det(ABCD)==1, and focuses parallel rays at BFL."""
    spec = OpticalLensSpec(
        diameter=50.0 * mm,
        center_thickness=10.0 * mm,
        r1=100.0 * mm,
        r2=-100.0 * mm,
        material="BK7",
    )
    res = analyze_optical_lens(spec)
    n = OPTICAL_GLASS_PRESETS["BK7"]["n"]
    inv_f = (n - 1.0) * (1.0 / 100.0 - 1.0 / (-100.0) + ((n - 1.0) * 10.0) / (n * 100.0 * (-100.0)))
    assert res.efl_mm == pytest.approx(1.0 / inv_f, rel=1e-12)
    assert res.abcd_determinant == pytest.approx(1.0, rel=1e-12)
    assert res.bfl_mm == pytest.approx(res.ffl_mm, rel=1e-12)
    assert res.bfl_mm < res.efl_mm
    assert res.airy_radius_um == pytest.approx(1.22 * 0.5876 * res.f_number, rel=1e-12)

    y_focus, _theta = trace_paraxial_ray(res.abcd_matrix, y_in_mm=10.0, theta_in_rad=0.0, z_after_mm=res.bfl_mm)
    assert y_focus == pytest.approx(0.0, abs=1e-10)

    payload = json.loads(json.dumps(res.to_dict()))
    assert payload["efl_mm"] == pytest.approx(res.efl_mm)


def test_plano_convex_orientation_and_material_presets() -> None:
    """Curved-first plano-convex has lower Seidel SA than flat-first; higher n shortens EFL."""
    curved_first = analyze_optical_lens(
        OpticalLensSpec(diameter=40.0 * mm, center_thickness=8.0 * mm, r1=80.0 * mm, r2=None, material="BK7")
    )
    flat_first = analyze_optical_lens(
        OpticalLensSpec(diameter=40.0 * mm, center_thickness=8.0 * mm, r1=None, r2=-80.0 * mm, material="BK7")
    )
    assert curved_first.efl_mm == pytest.approx(flat_first.efl_mm, rel=1e-12)
    assert abs(curved_first.seidel_lsa_mm) < abs(flat_first.seidel_lsa_mm)

    efls = {
        mat: analyze_optical_lens(
            OpticalLensSpec(diameter=30.0 * mm, center_thickness=6.0 * mm, r1=60.0 * mm, r2=-60.0 * mm, material=mat)
        ).efl_mm
        for mat in ("fused_silica", "BK7", "sapphire", "ZnSe")
    }
    assert efls["ZnSe"] < efls["sapphire"] < efls["BK7"] < efls["fused_silica"]


def test_pint_inch_mm_parity_and_validation_refusals() -> None:
    """Inch and mm specs match identically; invalid inputs raise TypeError/ValueError."""
    r_mm = analyze_optical_lens(
        OpticalLensSpec(diameter=50.8 * mm, center_thickness=12.7 * mm, r1=101.6 * mm, r2=-101.6 * mm)
    )
    r_in = analyze_optical_lens(
        OpticalLensSpec(diameter=2.0 * inch, center_thickness=0.5 * inch, r1=4.0 * inch, r2=-4.0 * inch)
    )
    assert r_in.efl_mm == pytest.approx(r_mm.efl_mm, rel=1e-9)
    assert r_in.lens_volume_mm3 == pytest.approx(r_mm.lens_volume_mm3, rel=1e-9)

    with pytest.raises(TypeError, match="Pint length Quantity"):
        analyze_optical_lens(OpticalLensSpec(diameter=50.0))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="At least one surface"):
        analyze_optical_lens(OpticalLensSpec(r1=None, r2=None))
    with pytest.raises(ValueError, match="semi-diameter"):
        analyze_optical_lens(OpticalLensSpec(diameter=50.0 * mm, r1=20.0 * mm, r2=None))
    with pytest.raises(ValueError, match="edge thickness"):
        analyze_optical_lens(OpticalLensSpec(diameter=50.0 * mm, center_thickness=2.0 * mm, r1=35.0 * mm, r2=-35.0 * mm))
    with pytest.raises(ValueError, match="Unknown optical material"):
        analyze_optical_lens(OpticalLensSpec(material="unobtainium"))


@pytest.mark.occ
def test_occ_lens_and_bezel_compound_validity_volume_and_step(tmp_path: Path) -> None:
    """Both biconvex and plano-convex OCC lens+bezel compounds are valid with exact volumes."""
    spec_bi = OpticalLensSpec(
        diameter=50.0 * mm,
        center_thickness=10.0 * mm,
        r1=100.0 * mm,
        r2=-100.0 * mm,
        bezel_radial_wall=5.0 * mm,
        bezel_axial_margin=3.0 * mm,
    )
    step_file = tmp_path / "biconvex_lens_bezel.step"
    r_bi = build_optical_lens_bezel_occ(spec_bi, step_out=step_file)
    assert r_bi.valid is True
    assert r_bi.solid_count == 2
    assert r_bi.lens_volume_mm3 == pytest.approx(r_bi.optics_result.lens_volume_mm3, rel=1e-3)

    exp_bezel = math.pi * ((30.05 ** 2) - (25.05 ** 2)) * 16.0
    assert r_bi.bezel_volume_mm3 == pytest.approx(exp_bezel, rel=1e-3)
    xmin, ymin, zmin, xmax, ymax, zmax = r_bi.bbox_mm
    assert xmax - xmin == pytest.approx(60.1, abs=0.2)
    assert ymax - ymin == pytest.approx(60.1, abs=0.2)
    assert zmax - zmin == pytest.approx(16.0, abs=0.2)
    assert step_file.exists() and step_file.stat().st_size > 1000

    spec_pcx = OpticalLensSpec(
        diameter=40.0 * mm,
        center_thickness=8.0 * mm,
        r1=80.0 * mm,
        r2=None,
        material="fused_silica",
    )
    r_pcx = build_optical_lens_bezel_occ(spec_pcx)
    assert r_pcx.valid is True
    assert r_pcx.lens_volume_mm3 == pytest.approx(r_pcx.optics_result.lens_volume_mm3, rel=1e-3)
