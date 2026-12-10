"""Tests for FEM v21 composite bolted-joint bearing-bypass & load sharing."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.fem.composite_bolted_joint import (
    COMPOSITE_LAMINATES,
    CompositeBoltedJointSpec,
    analyze_composite_bolted_joint,
)
from kenforma.units import inch, mm


def test_symmetric_three_row_spring_network_equilibrium_and_shear_lag() -> None:
    spec = CompositeBoltedJointSpec(
        fastener_diameter=6.35 * mm,
        strip_width=32.0 * mm,
        row_pitch=32.0 * mm,
        edge_distance=20.0 * mm,
        plate1_thickness=4.0 * mm,
        plate2_thickness=4.0 * mm,
        n_rows=3,
        fasteners_per_row=2,
        shear_planes=1,
        applied_load_n=20000.0,
        safety_factor=1.5,
        plate1_laminate='cfrp_quasi_iso',
        plate2_laminate='cfrp_quasi_iso',
    )
    res = analyze_composite_bolted_joint(spec)
    assert len(res.rows) == 3

    # Exact force equilibrium: sum of fastener loads == design load per column (15000 N)
    total_bolt = sum(r.fastener_load_n for r in res.rows)
    assert total_bolt == pytest.approx(res.design_load_per_column_n, rel=1e-9)

    # Classic symmetric 3-row shear-lag: outer rows carry equal & higher load than center row
    assert res.rows[0].fastener_load_n == pytest.approx(res.rows[2].fastener_load_n, rel=1e-6)
    assert res.rows[0].fastener_load_n > res.rows[1].fastener_load_n
    assert 0.0 < res.load_sharing_efficiency < 1.0

    # Verify Hart-Smith bearing-bypass interaction formula at row 1
    r1 = res.rows[0]
    expected_int = r1.plate1_bypass_ratio + 0.30 * r1.plate1_bearing_ratio
    assert r1.plate1_interaction_ratio == pytest.approx(expected_int, rel=1e-9)
    assert res.is_acceptable


def test_asymmetric_stiffness_and_governing_failure_modes() -> None:
    # Thick plate 2 shifts load onto row 3 (where plate 2 is grounded & stiff)
    asym = analyze_composite_bolted_joint(
        CompositeBoltedJointSpec(
            fastener_diameter=6.0 * mm,
            strip_width=30.0 * mm,
            row_pitch=28.0 * mm,
            edge_distance=18.0 * mm,
            plate1_thickness=3.0 * mm,
            plate2_thickness=9.0 * mm,
            n_rows=3,
            applied_load_n=12000.0,
        )
    )
    assert asym.rows[0].fastener_load_n != pytest.approx(asym.rows[2].fastener_load_n, rel=1e-2)

    # Short edge distance (e/D = 1.5 < 3.0) + narrow width triggers composite warnings & shear-out
    short_edge = analyze_composite_bolted_joint(
        CompositeBoltedJointSpec(
            fastener_diameter=8.0 * mm,
            strip_width=24.0 * mm,
            row_pitch=24.0 * mm,
            edge_distance=10.0 * mm,
            plate1_thickness=3.0 * mm,
            plate2_thickness=3.0 * mm,
            n_rows=1,
            applied_load_n=18000.0,
            plate1_laminate='cfrp_0_dominant',
        )
    )
    assert any('W/D' in w for w in short_edge.warnings)
    assert any('e/D' in w for w in short_edge.warnings)
    assert not short_edge.is_acceptable
    assert short_edge.margin_of_safety < 0.0


def test_pint_inch_mm_parity_json_and_refusals() -> None:
    r_mm = analyze_composite_bolted_joint(
        CompositeBoltedJointSpec(
            6.35 * mm, 25.4 * mm, 25.4 * mm, 19.05 * mm, 3.175 * mm, 3.175 * mm, n_rows=2
        )
    )
    r_in = analyze_composite_bolted_joint(
        CompositeBoltedJointSpec(
            0.25 * inch, 1.0 * inch, 1.0 * inch, 0.75 * inch, 0.125 * inch, 0.125 * inch, n_rows=2
        )
    )
    assert r_mm.margin_of_safety == pytest.approx(r_in.margin_of_safety, rel=1e-9)
    assert r_mm.fastener_stiffness_n_mm == pytest.approx(r_in.fastener_stiffness_n_mm, rel=1e-9)

    payload = json.loads(json.dumps(r_mm.to_dict()))
    assert len(payload['rows']) == 2
    assert isinstance(payload['warnings'], list)
    assert len(COMPOSITE_LAMINATES) >= 5

    with pytest.raises(TypeError):
        analyze_composite_bolted_joint(
            CompositeBoltedJointSpec(6.0, 25.0 * mm, 25.0 * mm, 18.0 * mm, 3.0 * mm, 3.0 * mm)
        )
    with pytest.raises(ValueError):
        analyze_composite_bolted_joint(
            CompositeBoltedJointSpec(10.0 * mm, 10.0 * mm, 25.0 * mm, 18.0 * mm, 3.0 * mm, 3.0 * mm)
        )
    with pytest.raises(ValueError):
        analyze_composite_bolted_joint(
            CompositeBoltedJointSpec(
                6.0 * mm, 25.0 * mm, 25.0 * mm, 18.0 * mm, 3.0 * mm, 3.0 * mm, shear_planes=3
            )
        )


def test_fresh_subprocess_zero_occ_qt_gl() -> None:
    code = (
        'import sys\n'
        'import kenforma.fem.composite_bolted_joint\n'
        'loaded = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not loaded, f"Unexpected heavy imports: {loaded}"\n'
    )
    proc = subprocess.run(
        [sys.executable, '-c', code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
