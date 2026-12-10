"""
tests/test_part_fillet_chamfer_vertex_occ.py
===========================================
Item B7 B-rep acceptance: full-round on a rib, face-face fillet,
vertex chamfer volume, and the exact topology refusals (including
planar/parallel full-round sides, oversize and curved vertex
chamfers, and a wrong removed volume after the flip retry).
"""

from __future__ import annotations

import math
import re

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required')

from kenforma.export.step import FeatureBuildError, FeatureEvaluator
from kenforma.part import Material, Part
from kenforma.part._fillet_parity import (
    CENTER_NOT_BETWEEN,
    CHAMFER_VOLUME_WRONG,
    CURVED_INCIDENT_EDGE,
    DISTANCE_EXCEEDS_EDGE,
    NON_ADJACENT_FACES,
    RADIUS_TOO_LARGE,
    SIDES_NOT_PLANAR_PARALLEL,
    VERTEX_NOT_3_VALENT,
)
from kenforma.units import UnitSystem, degree, mm


def _part(name='parity'):
    return Part(
        units=UnitSystem(length=mm, angle=degree),
        name=name,
        material=Material.aluminum(),
    )


def _box(size=40.0):
    part = _part('box')

    @part.sketch(part.XY_plane, name='box_sk')
    def box_sk(sk):
        sk.polyline([
            (0 * mm, 0 * mm),
            (size * mm, 0 * mm),
            (size * mm, size * mm),
            (0 * mm, size * mm),
        ])
        return sk

    part.extrude(box_sk, depth=size * mm, name='Box')
    return part


def _rib(thickness=4.0, length=40.0, height=20.0):
    """A thin wall — the SolidWorks full-round rib case."""
    part = _part('rib')

    @part.sketch(part.XY_plane, name='rib_sk')
    def rib_sk(sk):
        sk.polyline([
            (0 * mm, 0 * mm),
            (length * mm, 0 * mm),
            (length * mm, thickness * mm),
            (0 * mm, thickness * mm),
        ])
        return sk

    part.extrude(rib_sk, depth=height * mm, name='Rib')
    return part


def _tapered_rib(length=40.0, height=20.0):
    """Opposite sides are planar but not parallel."""
    part = _part('taper')

    @part.sketch(part.XY_plane, name='taper_sk')
    def taper_sk(sk):
        sk.polyline([
            (0 * mm, 0 * mm),
            (length * mm, 0 * mm),
            (length * mm, 8 * mm),
            (0 * mm, 2 * mm),
        ])
        return sk

    part.extrude(taper_sk, depth=height * mm, name='Rib')
    return part


def _annulus(outer=20.0, inner=10.0, height=8.0):
    """Concentric cylinders — f1 and f2 of a full-round are not planar."""
    part = _part('ring')

    @part.sketch(part.XY_plane, name='ring_sk')
    def ring_sk(sk):
        origin = sk.point(0 * mm, 0 * mm)
        sk.circle(origin, outer * mm, name='outer')
        sk.circle(origin, inner * mm, name='inner')
        return sk

    part.extrude(ring_sk, depth=height * mm, name='Ring')
    return part


def _ell():
    """L-extrusion with a concave inner corner at (15, 15, 40)."""
    part = _part('ell')

    @part.sketch(part.XY_plane, name='ell_sk')
    def ell_sk(sk):
        sk.polyline([
            (0 * mm, 0 * mm),
            (40 * mm, 0 * mm),
            (40 * mm, 15 * mm),
            (15 * mm, 15 * mm),
            (15 * mm, 40 * mm),
            (0 * mm, 40 * mm),
        ])
        return sk

    part.extrude(ell_sk, depth=40 * mm, name='Ell')
    return part


def _dee():
    """Semicircle-plus-chord extrusion — two 3-valent arc vertices."""
    part = _part('dee')

    @part.sketch(part.XY_plane, name='dee_sk')
    def dee_sk(sk):
        a = sk.point(-10 * mm, 0 * mm)
        b = sk.point(10 * mm, 0 * mm)
        sk.line(a, b, name='chord')
        sk.arc(
            sk.point(0 * mm, 0 * mm), 10 * mm,
            start_angle=0 * degree, sweep_angle=180 * degree,
            name='round',
        )
        return sk

    part.extrude(dee_sk, depth=20 * mm, name='D')
    return part


def _evaluate(part):
    shape, _ = FeatureEvaluator(part).evaluate()
    return shape


def _volume(shape) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return props.Mass()


def _cylinder_radii(shape) -> list[float]:
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.GeomAbs import GeomAbs_Cylinder
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    radii = []
    walk = TopExp_Explorer(shape, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        surf = BRepAdaptor_Surface(face, True)
        if surf.GetType() == GeomAbs_Cylinder:
            radii.append(float(surf.Cylinder().Radius()))
        walk.Next()
    return radii


class TestFullRoundOnARib:
    def test_resulting_radius_is_half_thickness(self):
        thickness = 4.0
        part = _rib(thickness=thickness)
        part.fillet_full_round(
            'Rib.side_0', 'Rib.top', 'Rib.side_2', name='RibRound')
        shape = _evaluate(part)
        radii = _cylinder_radii(shape)
        assert radii, 'full-round produced no cylindrical face'
        assert min(abs(radius - thickness / 2.0) for radius in radii) == (
            pytest.approx(0.0, abs=1e-4)
        )


class TestFaceFaceFillet:
    def test_volume_drops_by_the_edge_fillet(self):
        size = 40.0
        radius = 3.0
        plain = _evaluate(_box(size))
        part = _box(size)
        part.fillet_faces(['Box.top'], ['Box.side_0'], radius * mm, name='FF')
        rounded = _evaluate(part)
        removed = _volume(plain) - _volume(rounded)
        expected = size * (1.0 - math.pi / 4.0) * radius ** 2
        assert removed == pytest.approx(expected, rel=0.05)
        assert _volume(rounded) < _volume(plain)


class TestVertexChamferVolume:
    def test_three_distances_cut_the_tetrahedron(self):
        size = 40.0
        d1, d2, d3 = 3.0, 4.0, 5.0
        part = _box(size)
        part.chamfer_vertex(
            'Box.top.vertex_0', d1 * mm, d2 * mm, d3 * mm, name='Corner')
        shape = _evaluate(part)
        expected = size ** 3 - (d1 * d2 * d3 / 6.0)
        assert _volume(shape) == pytest.approx(expected, rel=1e-4, abs=1e-3)


class TestExactStringRefusals:
    def test_non_adjacent_faces(self):
        part = _box()
        with pytest.raises(
                FeatureBuildError,
                match=f'^{re.escape(NON_ADJACENT_FACES)}$'):
            part.fillet_faces(['Box.top'], ['Box.bottom'], 2 * mm, name='No')
            _evaluate(part)

    def test_center_face_not_between(self):
        part = _box()
        with pytest.raises(
                FeatureBuildError,
                match=f'^{re.escape(CENTER_NOT_BETWEEN)}$'):
            part.fillet_full_round(
                'Box.side_0', 'Box.top', 'Box.side_1', name='No')
            _evaluate(part)

    def test_radius_too_large(self):
        part = _box()
        with pytest.raises(
                FeatureBuildError,
                match=f'^{re.escape(RADIUS_TOO_LARGE)}$'):
            part.fillet_faces(
                ['Box.top'], ['Box.side_0'], 100 * mm, name='Huge')
            _evaluate(part)

    def test_vertex_not_3_valent(self):
        """A cone apex is a solid vertex that is not 3-valent."""
        part = _part('cone')

        @part.sketch(part.XZ_plane, name='tri')
        def tri(sk):
            sk.polyline([
                (0 * mm, 0 * mm),
                (10 * mm, 0 * mm),
                (0 * mm, 20 * mm),
            ])
            return sk

        part.revolve(tri, angle=360 * degree, name='Cone')
        with pytest.raises(
                FeatureBuildError,
                match=f'^{re.escape(VERTEX_NOT_3_VALENT)}$'):
            part.chamfer_vertex(
                (0 * mm, 0 * mm, 20 * mm), 1 * mm, 1 * mm, 1 * mm,
                name='Apex')
            _evaluate(part)

    def test_sides_not_parallel(self):
        part = _tapered_rib()
        with pytest.raises(
                FeatureBuildError,
                match=f'^{re.escape(SIDES_NOT_PLANAR_PARALLEL)}$'):
            part.fillet_full_round(
                'Rib.side_0', 'Rib.top', 'Rib.side_2', name='Taper')
            _evaluate(part)

    def test_sides_not_planar(self):
        part = _annulus()
        with pytest.raises(
                FeatureBuildError,
                match=f'^{re.escape(SIDES_NOT_PLANAR_PARALLEL)}$'):
            part.fillet_full_round(
                'Ring.lateral_outer', 'Ring.top', 'Ring.lateral_inner',
                name='RoundEnd')
            _evaluate(part)

    def test_distance_exceeds_edge_length(self):
        part = _box(40.0)
        with pytest.raises(
                FeatureBuildError,
                match=f'^{re.escape(DISTANCE_EXCEEDS_EDGE)}$'):
            part.chamfer_vertex(
                'Box.top.vertex_0', 40 * mm, 3 * mm, 4 * mm, name='Long')
            _evaluate(part)

    def test_curved_incident_edge(self):
        part = _dee()
        with pytest.raises(
                FeatureBuildError,
                match=f'^{re.escape(CURVED_INCIDENT_EDGE)}$'):
            part.chamfer_vertex(
                (10 * mm, 0 * mm, 0 * mm), 1 * mm, 1 * mm, 1 * mm,
                name='ArcCorner')
            _evaluate(part)

    def test_removed_volume_still_wrong_after_flip(self):
        part = _ell()
        with pytest.raises(
                FeatureBuildError,
                match=f'^{re.escape(CHAMFER_VOLUME_WRONG)}$'):
            part.chamfer_vertex(
                (15 * mm, 15 * mm, 40 * mm), 5 * mm, 5 * mm, 5 * mm,
                name='Inner')
            _evaluate(part)
