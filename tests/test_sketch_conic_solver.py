"""Tests for rational Bezier rho-conic & focus-vertex parabola solver + OCC export."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.sketch.conic_solver import (
    FocusVertexParabolaSpec,
    RhoConicSpec,
    analyze_rho_conic,
    evaluate_rho_conic,
    export_conic_to_occ_edge,
    point_on_parabola_residual,
)


def test_rho_conic_classification_and_quarter_circle_exactness() -> None:
    # Exact quarter circle of radius R=20: p0=(20,0), p1=(20,20), p2=(0,20), w1=sqrt(2)/2
    w1_circ = math.sqrt(0.5)
    rho_circ = w1_circ / (1.0 + w1_circ)
    arc_spec = RhoConicSpec((20.0, 0.0), (20.0, 20.0), (0.0, 20.0), rho=rho_circ)
    res = analyze_rho_conic(arc_spec)
    assert res.conic_type == "ellipse"
    assert res.arc_length_mm == pytest.approx(0.5 * math.pi * 20.0, rel=1e-4)
    assert abs(res.shoulder_curvature_per_mm) == pytest.approx(1.0 / 20.0, rel=1e-4)
    assert '"conic_type": "ellipse"' in json.dumps(res.to_dict())

    hyp = RhoConicSpec((0.0, 0.0), (10.0, 20.0), (20.0, 0.0), rho=0.72)
    assert hyp.conic_type == "hyperbola"


def test_focus_vertex_parabola_and_import_hygiene() -> None:
    parab = FocusVertexParabolaSpec(vertex_mm=(0.0, 0.0), focus_mm=(0.0, 10.0), u_min_mm=-20.0, u_max_mm=20.0)
    conic = parab.to_rho_conic()
    assert conic.conic_type == "parabola"
    for t in (0.0, 0.25, 0.5, 0.75, 1.0):
        samp = evaluate_rho_conic(conic, t)
        assert abs(point_on_parabola_residual(parab, samp.point_mm)) < 1e-6

    code = (
        "import sys; import kenforma.sketch.conic_solver as m; "
        "assert 'OCC' not in sys.modules and 'PyQt6' not in sys.modules; "
        "assert hasattr(m, 'analyze_rho_conic')"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_export_conic_to_occ_bspline_edge_valid_and_length_matches() -> None:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    spec = RhoConicSpec((0.0, 0.0), (15.0, 25.0), (30.0, 0.0), rho=0.62)
    edge = export_conic_to_occ_edge(spec)
    assert BRepCheck_Analyzer(edge).IsValid() is True

    props = GProp_GProps()
    brepgprop.LinearProperties(edge, props)
    occ_len = float(props.Mass())
    analytic = analyze_rho_conic(spec)
    assert occ_len == pytest.approx(analytic.arc_length_mm, rel=1e-3)
