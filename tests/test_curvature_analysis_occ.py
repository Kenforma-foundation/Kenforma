"""
tests/test_curvature_analysis_occ.py
====================================
Curvature analysis on real B-rep faces. OpenCASCADE only.

Samples ``BRepLProp_SLProps`` at order 2 on the same UV grid as
draft analysis. Values are SI: 1/m (mean / max / min) and 1/m²
(gaussian). A sphere of radius 10 mm is mean 100 1/m and gaussian
1e4 1/m² on every sample; a box face is 0; a cylinder of radius
5 mm has max 200 1/m and min 0.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.analysis.curvature import (
    KIND_GAUSSIAN,
    KIND_MAX,
    KIND_MEAN,
    KIND_MIN,
    analyze_curvature,
)
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


def _occ_ready() -> bool:
    try:
        import OCC.Core.BRepAdaptor  # noqa: F401
        import OCC.Core.BRepLProp  # noqa: F401
        import OCC.Core.BRepPrimAPI  # noqa: F401
    except ImportError:
        return False
    return True


pytestmark = [
    pytest.mark.occ,
    pytest.mark.skipif(
        not _occ_ready(),
        reason='pythonocc-core is not installed',
    ),
]


def _units():
    return UnitSystem('mm', 'degree')


def _box() -> Part:
    part = Part(name='curv_box', units=_units(), material=Material.aluminum())

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline([(0 * mm, 0 * mm), (10 * mm, 0 * mm),
                     (10 * mm, 10 * mm), (0 * mm, 10 * mm)])
        return sk

    part.extrude(outline, depth=10 * mm, name='Boss')
    return part


def _cylinder() -> Part:
    part = Part(name='curv_cyl', units=_units(), material=Material.aluminum())

    @part.sketch(part.XY_plane, name='disk')
    def disk(sk):
        sk.circle(sk.point(0 * mm, 0 * mm), radius=5 * mm, name='rim')
        return sk

    part.extrude(disk, depth=10 * mm, name='Boss')
    return part


def _sphere(tmp_path: Path) -> Part:
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeSphere
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer
    from OCC.Core.gp import gp_Pnt

    step = tmp_path / 'sphere.step'
    writer = STEPControl_Writer()
    writer.Transfer(
        BRepPrimAPI_MakeSphere(gp_Pnt(0.0, 0.0, 0.0), 10.0).Solid(),
        STEPControl_AsIs,
    )
    assert int(writer.Write(str(step))) == int(IFSelect_RetDone)
    part = Part(name='curv_sphere', units=_units(), material=Material.aluminum())
    part.import_step(step, name='Ball')
    return part


def _rel(expected: float):
    return dict(rel=1e-6, abs=1e-9) if expected == 0.0 else dict(rel=1e-6)


class TestSphere:
    def test_gaussian_and_mean_on_every_sample(self, tmp_path):
        part = _sphere(tmp_path)
        gauss = analyze_curvature(part, kind=KIND_GAUSSIAN)
        mean = analyze_curvature(part, kind=KIND_MEAN)
        assert gauss.faces, 'sphere produced no curvature samples'
        for face in gauss.faces:
            assert face.min == pytest.approx(1.0e4, **_rel(1.0e4)), face
            assert face.max == pytest.approx(1.0e4, **_rel(1.0e4)), face
        for face in mean.faces:
            assert face.min == pytest.approx(100.0, **_rel(100.0)), face
            assert face.max == pytest.approx(100.0, **_rel(100.0)), face


class TestBox:
    def test_planar_faces_are_zero(self):
        part = _box()
        for kind in (KIND_MEAN, KIND_GAUSSIAN, KIND_MAX, KIND_MIN):
            report = analyze_curvature(part, kind=kind)
            assert report.faces, kind
            for face in report.faces:
                assert face.min == pytest.approx(0.0, abs=1e-9), (kind, face)
                assert face.max == pytest.approx(0.0, abs=1e-9), (kind, face)


class TestCylinder:
    def test_max_is_200_and_min_is_0(self):
        part = _cylinder()
        lateral_max = [
            face for face in analyze_curvature(part, kind=KIND_MAX).faces
            if face.name.endswith('.lateral')
        ]
        lateral_min = [
            face for face in analyze_curvature(part, kind=KIND_MIN).faces
            if face.name.endswith('.lateral')
        ]
        assert lateral_max, 'no cylinder lateral in max report'
        assert lateral_min, 'no cylinder lateral in min report'
        for face in lateral_max:
            assert face.min == pytest.approx(200.0, rel=1e-6), face
            assert face.max == pytest.approx(200.0, rel=1e-6), face
        for face in lateral_min:
            assert face.min == pytest.approx(0.0, abs=1e-6), face
            assert face.max == pytest.approx(0.0, abs=1e-6), face
        caps = [
            face for face in analyze_curvature(part, kind=KIND_MAX).faces
            if face.name.endswith(('.top', '.bottom'))
        ]
        for face in caps:
            assert face.min == pytest.approx(0.0, abs=1e-6), face
            assert face.max == pytest.approx(0.0, abs=1e-6), face
