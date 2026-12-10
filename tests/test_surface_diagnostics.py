"""OCC B-Rep tests for kenforma.geometry.surface_diagnostics."""

from __future__ import annotations

import math

import numpy as np
import pytest

pytestmark = pytest.mark.occ

pytest.importorskip("OCC.Core")

from kenforma.geometry.surface_diagnostics import (
    CurvatureDiagnostics,
    StationSlice,
    _fit_polyline_occ,
    slice_mesh_stations,
    surface_curvature_diagnostics,
)


def _make_cylinder_mesh(radius: float = 20.0, height: float = 40.0, n_seg: int = 36):
    """Build an open-ended triangulated cylinder along Z=[0, height]."""
    angles = np.linspace(0.0, 2.0 * math.pi, n_seg, endpoint=False)
    bottom = np.column_stack([radius * np.cos(angles), radius * np.sin(angles), np.zeros(n_seg)])
    top = np.column_stack([radius * np.cos(angles), radius * np.sin(angles), np.full(n_seg, height)])
    verts = np.vstack([bottom, top])
    faces = []
    for i in range(n_seg):
        j = (i + 1) % n_seg
        faces.append([i, j, n_seg + j])
        faces.append([i, n_seg + j, n_seg + i])
    return verts, np.asarray(faces, dtype=int)


def _make_hood_mesh(nx: int = 12, ny: int = 16):
    """Build an open curved parabolic hood surface mesh Z = 10 - 0.02 * Y^2."""
    xs = np.linspace(0.0, 100.0, nx)
    ys = np.linspace(-20.0, 20.0, ny)
    verts = []
    for x in xs:
        for y in ys:
            verts.append([x, y, 10.0 - 0.02 * (y ** 2)])
    verts = np.asarray(verts, dtype=float)
    faces = []
    for ix in range(nx - 1):
        for iy in range(ny - 1):
            a = ix * ny + iy
            b = a + 1
            c = (ix + 1) * ny + iy
            d = c + 1
            faces.append([a, b, d])
            faces.append([a, d, c])
    return verts, np.asarray(faces, dtype=int)


def test_slice_cylinder_closed_stations():
    verts, faces = _make_cylinder_mesh(radius=25.0, height=50.0, n_seg=40)
    res = slice_mesh_stations(verts, faces, axis="Z", stations=[10.0, 25.0, 40.0])
    assert set(res.keys()) == {10.0, 25.0, 40.0}
    for st, sl in res.items():
        assert isinstance(sl, StationSlice)
        assert sl.axis == "Z"
        assert len(sl.polylines) == 1
        poly = sl.polylines[0]
        assert len(poly) >= 40
        assert np.allclose(poly[:, 2], st, atol=1e-6)
        radii = np.hypot(poly[:, 0], poly[:, 1])
        assert np.allclose(radii, 25.0, atol=0.15)
        assert len(sl.curves) == 1
        assert len(sl.wires) == 1


def test_slice_open_hood_x_stations():
    verts, faces = _make_hood_mesh()
    res = slice_mesh_stations(verts, faces, axis="x", stations=[25.0, 75.0])
    for st in (25.0, 75.0):
        sl = res[st]
        assert sl.axis == "X"
        assert len(sl.polylines) == 1
        poly = sl.polylines[0]
        assert np.allclose(poly[:, 0], st, atol=1e-6)
        # Y should span [-20, 20] monotonically
        assert abs(abs(poly[0, 1]) - 20.0) < 1e-4
        assert abs(abs(poly[-1, 1]) - 20.0) < 1e-4
        assert len(sl.curves) == 1
        assert len(sl.wires) == 1


def test_slice_out_of_bounds_and_invalid_axis():
    verts, faces = _make_hood_mesh()
    res = slice_mesh_stations(verts, faces, axis="X", stations=[-10.0, 200.0])
    assert res[-10.0].polylines == []
    assert res[200.0].wires == []
    with pytest.raises(ValueError, match="axis must be"):
        slice_mesh_stations(verts, faces, axis="W", stations=[0.0])


def test_two_point_station_slice_is_linear():
    verts = np.array([
        [0.0, 0.0, 0.0],
        [1.0, 0.0, 0.0],
        [0.5, 0.0, 1.0],
    ])
    faces = np.array([[0, 1, 2]])
    res = slice_mesh_stations(verts, faces, axis="Z", stations=[0.0])
    sl = res[0.0]
    assert len(sl.polylines) == 1
    assert len(sl.polylines[0]) == 2
    curve, wire = _fit_polyline_occ(
        sl.polylines[0],
        fit_bspline=True,
        deg_min=2,
        deg_max=5,
        continuity=None,
        bspline_tol=1e-2,
        merge_tol=1e-3,
    )
    assert curve is None
    assert wire is not None
    assert sl.curves == []
    assert len(sl.wires) == 1
    assert sl.wires[0] is not None


def test_collinear_three_point_station_slice_is_linear():
    verts = np.array([
        [0.0, 0.0, 0.0],
        [1.0, 0.0, 0.0],
        [2.0, 0.0, 0.0],
        [0.5, 0.0, 1.0],
        [1.5, 0.0, 1.0],
    ])
    faces = np.array([[0, 1, 3], [1, 2, 4]])
    res = slice_mesh_stations(verts, faces, axis="Z", stations=[0.0])
    sl = res[0.0]
    assert len(sl.polylines) == 1
    assert len(sl.polylines[0]) == 3
    curve, wire = _fit_polyline_occ(
        sl.polylines[0],
        fit_bspline=True,
        deg_min=2,
        deg_max=5,
        continuity=None,
        bspline_tol=1e-2,
        merge_tol=1e-3,
    )
    assert curve is None
    assert wire is not None
    assert sl.curves == []
    assert len(sl.wires) == 1
    assert sl.wires[0] is not None


def test_curvature_diagnostics_planar_face():
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.gp import gp_Pln, gp_Pnt, gp_Dir

    plane = gp_Pln(gp_Pnt(0.0, 0.0, 5.0), gp_Dir(0.0, 0.0, 1.0))
    face = BRepBuilderAPI_MakeFace(plane, -10.0, 10.0, -10.0, 10.0).Face()
    diag = surface_curvature_diagnostics(face, nu=8, nv=8)

    assert isinstance(diag, CurvatureDiagnostics)
    assert diag.points.shape == (8, 8, 3)
    assert diag.normals.shape == (8, 8, 3)
    assert diag.is_planar
    assert diag.max_abs_gaussian < 1e-8
    assert diag.max_abs_mean < 1e-8
    assert np.allclose(diag.normals[..., 2], 1.0, atol=1e-6)
    assert np.all(diag.zebra >= 0.0) and np.all(diag.zebra <= 1.0)
    assert np.ptp(diag.zebra) < 1e-6


def test_curvature_diagnostics_cylinder_face():
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.gp import gp_Ax3, gp_Cylinder, gp_Dir, gp_Pnt

    r = 25.0
    cyl = gp_Cylinder(gp_Ax3(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)), r)
    face = BRepBuilderAPI_MakeFace(cyl, 0.0, math.pi, 0.0, 20.0).Face()
    diag = surface_curvature_diagnostics(face, nu=16, nv=10, light_dir=(1.0, 0.0, 0.0))

    assert not diag.is_planar
    assert diag.max_abs_gaussian < 1e-6
    assert np.allclose(np.abs(diag.mean), 0.5 / r, atol=1e-4)
    assert np.ptp(diag.zebra) > 0.5


def test_curvature_diagnostics_sphere_face():
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeSphere
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    r = 10.0
    sphere = BRepPrimAPI_MakeSphere(r).Shape()
    face = topods.Face(TopExp_Explorer(sphere, TopAbs_FACE).Current())
    diag = surface_curvature_diagnostics(face, nu=12, nv=12)

    assert not diag.is_planar
    # Exclude poles (j=0, j=-1) where UV parameterization is singular
    interior_g = diag.gaussian[:, 1:-1]
    interior_m = diag.mean[:, 1:-1]
    assert np.allclose(interior_g, 1.0 / (r * r), atol=1e-4)
    assert np.allclose(np.abs(interior_m), 1.0 / r, atol=1e-4)
    norms = np.linalg.norm(diag.normals[:, 1:-1], axis=-1)
    assert np.allclose(norms, 1.0, atol=1e-6)
