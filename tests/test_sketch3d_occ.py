"""OCC sweep along a 3D-sketch path."""

from __future__ import annotations

import math

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required')

from kenforma.export.step import FeatureEvaluator  # noqa: E402
from kenforma.geometry.sweep_path import (  # noqa: E402
    POLYLINE_PATH_MM,
    POLYLINE_SQUARE_MM,
    polyline_fixture_volume_mm3,
)
from kenforma.part import Material, Part  # noqa: E402
from kenforma.units import UnitSystem, degree, mm  # noqa: E402


def _part(name: str) -> Part:
    return Part(
        units=UnitSystem(length=mm, angle=degree),
        name=name,
        material=Material.aluminum(),
    )


def _unit(vector):
    length = math.sqrt(sum(component * component for component in vector))
    return tuple(component / length for component in vector)


def _cross(left, right):
    return (
        left[1] * right[2] - left[2] * right[1],
        left[2] * right[0] - left[0] * right[2],
        left[0] * right[1] - left[1] * right[0],
    )


def _normal_plane(part, origin_mm, tangent, name: str):
    tangent_hat = _unit(tangent)
    hint = (1.0, 0.0, 0.0) if abs(tangent_hat[0]) < 0.9 else (0.0, 1.0, 0.0)
    proj = sum(hint[i] * tangent_hat[i] for i in range(3))
    radial = _unit(tuple(
        hint[i] - proj * tangent_hat[i] for i in range(3)))
    second = _cross(tangent_hat, radial)
    origin = tuple(float(component) * mm for component in origin_mm)
    along = tuple(
        (origin_mm[index] + radial[index]) * mm for index in range(3))
    up = tuple(
        (origin_mm[index] + second[index]) * mm for index in range(3))
    return part.plane_through_points(origin, along, up, name=name), radial, second


def _square_on(part, plane, name: str, half: float):
    @part.sketch(plane, name=name)
    def profile(sk):
        sk.polyline([
            ((-half) * mm, (-half) * mm),
            (half * mm, (-half) * mm),
            (half * mm, half * mm),
            ((-half) * mm, half * mm),
        ], name='outline')
        return sk
    return profile


def test_sweep_along_sketch3d_line_chain():
    part = _part('sk3path')
    sk3 = part.sketch_3d(name='Path3D')
    pts = [
        sk3.point(tuple(c * mm for c in xyz), name=f'P{i}')
        for i, xyz in enumerate(POLYLINE_PATH_MM)
    ]
    for i in range(len(pts) - 1):
        sk3.line(pts[i], pts[i + 1], name=f'L{i}')
    start = POLYLINE_PATH_MM[0]
    tangent = (
        POLYLINE_PATH_MM[1][0] - start[0],
        POLYLINE_PATH_MM[1][1] - start[1],
        POLYLINE_PATH_MM[1][2] - start[2],
    )
    plane, _, _ = _normal_plane(part, start, tangent, 'Normal')
    profile = _square_on(part, plane, 'Square', POLYLINE_SQUARE_MM / 2.0)
    part.sweep(profile, path_feature=sk3, name='Rail')
    evaluator = FeatureEvaluator(part)
    compound, solids = evaluator.evaluate()
    shape = solids[0] if solids else compound
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    assert BRepCheck_Analyzer(shape).IsValid()
    volume = FeatureEvaluator._solid_volume(shape)
    assert volume == pytest.approx(polyline_fixture_volume_mm3(), abs=0.05)
