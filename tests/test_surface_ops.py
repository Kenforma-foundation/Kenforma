"""Tests for kenforma.geometry.surface_ops (projection, face split, symmetry mirror)."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip("OCC.Core")

from OCC.Core.BRepBuilderAPI import (
    BRepBuilderAPI_MakeEdge,
    BRepBuilderAPI_MakeFace,
    BRepBuilderAPI_MakeWire,
)
from OCC.Core.Geom import Geom_BezierSurface
from OCC.Core.TColgp import TColgp_Array2OfPnt
from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE
from OCC.Core.TopExp import TopExp_Explorer
from OCC.Core.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pln, gp_Pnt

from kenforma.geometry.surface_ops import (
    ContinuityReport,
    SurfaceOpsError,
    mirror_surface_symmetric,
    project_curve_onto_surface,
    split_face_by_curves,
)


def _count_shapes(shape, shape_type) -> int:
    n = 0
    exp = TopExp_Explorer(shape, shape_type)
    while exp.More():
        n += 1
        exp.Next()
    return n


def _make_dome_face(z_peak: float = 20.0, y_start: float = 0.0, tangent_at_y0: bool = True):
    """Create a smooth curved Bezier surface over X in [-50, 50], Y in [y_start, 60]."""
    poles = TColgp_Array2OfPnt(1, 3, 1, 3)
    xs = (-50.0, 0.0, 50.0)
    ys = (y_start, 0.5 * (y_start + 60.0), 60.0)
    for i, x in enumerate(xs, start=1):
        for j, y in enumerate(ys, start=1):
            if tangent_at_y0:
                # Zero dZ/dY at Y=0 -> smooth G1 across Y=0 centerplane
                z = z_peak * (1.0 - (x / 70.0) ** 2) * (1.0 if j < 3 else 0.35)
            else:
                # Linear slope in Y -> non-zero dZ/dY at Y=0 -> G0 crease across Y=0
                z = z_peak * (1.0 - 0.012 * y) * (1.0 - (x / 80.0) ** 2)
            poles.SetValue(i, j, gp_Pnt(x, y, z))
    surf = Geom_BezierSurface(poles)
    return BRepBuilderAPI_MakeFace(surf, 1e-6).Face()


def test_project_curve_onto_curved_face_explicit_and_auto_direction():
    face = _make_dome_face(z_peak=25.0, y_start=-50.0, tangent_at_y0=True)
    # Circle floating above the dome at Z=60
    circ = gp_Circ(gp_Ax2(gp_Pnt(0.0, 0.0, 60.0), gp_Dir(0.0, 0.0, 1.0)), 22.0)
    edge = BRepBuilderAPI_MakeEdge(circ).Edge()
    wire = BRepBuilderAPI_MakeWire(edge).Wire()

    proj_explicit = project_curve_onto_surface(wire, face, direction=(0.0, 0.0, -1.0))
    assert not proj_explicit.IsNull()
    assert _count_shapes(proj_explicit, TopAbs_EDGE) >= 1

    proj_auto = project_curve_onto_surface(edge, face, direction=None)
    assert not proj_auto.IsNull()
    assert _count_shapes(proj_auto, TopAbs_EDGE) >= 1


def test_split_face_by_projected_shutline_and_closed_loop():
    face = _make_dome_face(z_peak=20.0, y_start=-60.0, tangent_at_y0=True)
    assert _count_shapes(face, TopAbs_FACE) == 1

    # Split with a closed circle (like a wheel-arch / fuel-door / window cutout)
    circ = gp_Circ(gp_Ax2(gp_Pnt(0.0, 0.0, 60.0), gp_Dir(0.0, 0.0, 1.0)), 18.0)
    circ_wire = BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(circ).Edge()).Wire()
    split_res = split_face_by_curves(face, circ_wire, direction=(0.0, 0.0, -1.0))
    assert _count_shapes(split_res, TopAbs_FACE) == 2

    # Split a planar face with a straight edge (shutline)
    pln_face = BRepBuilderAPI_MakeFace(gp_Pln(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), -40.0, 40.0, -40.0, 40.0).Face()
    line_edge = BRepBuilderAPI_MakeEdge(gp_Pnt(-40.0, 5.0, 10.0), gp_Pnt(40.0, 5.0, 10.0)).Edge()
    split_pln = split_face_by_curves(pln_face, line_edge, direction=(0.0, 0.0, -1.0))
    assert _count_shapes(split_pln, TopAbs_FACE) == 2

    # Split with multiple edges at once
    e2 = BRepBuilderAPI_MakeEdge(gp_Pnt(-40.0, -10.0, 10.0), gp_Pnt(40.0, -10.0, 10.0)).Edge()
    split_multi = split_face_by_curves(pln_face, [line_edge, e2], direction=(0.0, 0.0, -1.0))
    assert _count_shapes(split_multi, TopAbs_FACE) == 3


def test_mirror_surface_symmetric_unstitched_and_custom_plane():
    pln_face = BRepBuilderAPI_MakeFace(gp_Pln(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), 10.0, 50.0, -20.0, 20.0).Face()
    comp, report = mirror_surface_symmetric(
        pln_face,
        plane_origin=(10.0, 0.0, 0.0),
        plane_normal=(1.0, 0.0, 0.0),
        stitch=False,
        tol_deg=1.0,
    )
    assert _count_shapes(comp, TopAbs_FACE) == 2
    assert report.is_g0 is True
    assert report.is_g1 is True


def test_mirror_surface_symmetric_g1_smooth_centerplane():
    half_hood = _make_dome_face(z_peak=30.0, y_start=0.0, tangent_at_y0=True)
    full_hood, report = mirror_surface_symmetric(
        half_hood,
        plane_origin=(0.0, 0.0, 0.0),
        plane_normal=(0.0, 1.0, 0.0),
        stitch=True,
        tol_deg=1.0,
    )
    assert isinstance(report, ContinuityReport)
    assert _count_shapes(full_hood, TopAbs_FACE) == 2
    assert report.seam_edge_count >= 1
    assert report.g0_max_gap_mm < 1e-3
    assert report.g1_max_angle_deg < 0.05
    assert report.is_g0 is True
    assert report.is_g1 is True
    assert report.is_g2 is True


def test_mirror_surface_symmetric_detects_centerplane_crease():
    creased_half = _make_dome_face(z_peak=30.0, y_start=0.0, tangent_at_y0=False)
    full_hood, report = mirror_surface_symmetric(
        creased_half,
        plane_origin=(0.0, 0.0, 0.0),
        plane_normal=(0.0, 1.0, 0.0),
        stitch=True,
        tol_deg=1.0,
    )
    assert _count_shapes(full_hood, TopAbs_FACE) == 2
    assert report.is_g0 is True
    assert report.g1_max_angle_deg > 10.0
    assert report.is_g1 is False


def test_surface_ops_error_on_invalid_inputs():
    face = _make_dome_face()
    far_edge = BRepBuilderAPI_MakeEdge(gp_Pnt(500.0, 500.0, 50.0), gp_Pnt(600.0, 500.0, 50.0)).Edge()
    with pytest.raises(SurfaceOpsError):
        project_curve_onto_surface(far_edge, face, direction=(0.0, 0.0, -1.0))
    with pytest.raises(SurfaceOpsError):
        mirror_surface_symmetric(face, plane_normal=(0.0, 0.0, 0.0))
