"""
tests/test_flex_occ.py
======================
B-rep for ``Part.flex`` on a 20×20×40 mm box: each mode is a
closed valid solid. Twist volume is conserved and taper volume
is analytic, both to a tolerance tied to the deflection. A 90°
bend lands known vertices on the arc. STEP write/read round-trips.

Requires pythonocc-core.

Run with:
    pytest tests/test_flex_occ.py -v
"""

from __future__ import annotations

import math

import pytest


pytestmark = pytest.mark.occ

pytest.importorskip(
    'OCC.Core', reason='pythonocc-core required for flex B-rep')


from kenforma.export.step import FeatureBuildError, FeatureEvaluator, export_step
from kenforma.geometry.flex import expected_warp_point
from kenforma.geometry.step_import import read_step_compound
from kenforma.part import Material, Part
from kenforma.part.flex import (
    ANGLE_WRAP,
    DEFLECTION_DIAG_FRAC,
    MULTI_SOLID,
    NO_SOLID,
    SELF_FOLD,
    SWEEP_BACK,
    ZERO_ANGLE,
    deflection_from_bbox_diagonal_si,
)
from kenforma.units import UnitSystem, degree, mm

from tests.test_face_ops_occ import _bbox, _evaluate, _is_closed, _is_valid, _volume


_XY_MM = 20.0
_Z_MM = 40.0
_BOX_MM3 = _XY_MM * _XY_MM * _Z_MM
_NEAR_MM = 10.0
_FLEX_MM = 20.0
_FAR_MM = 10.0
_STRETCH_MM = 20.0
_STRETCH_MM3 = (
    _XY_MM * _XY_MM * _NEAR_MM
    + _XY_MM * _XY_MM * (_FLEX_MM + _STRETCH_MM)
    + _XY_MM * _XY_MM * _FAR_MM
)
_TAPER = 0.5
_TAPER_MM3 = (
    _XY_MM * _XY_MM * _NEAR_MM
    + _XY_MM * _XY_MM * _FLEX_MM * (1.0 + _TAPER + _TAPER * _TAPER) / 3.0
    + _XY_MM * _XY_MM * _TAPER * _TAPER * _FAR_MM
)
_BOX_AREA_MM2 = 2.0 * (
    _XY_MM * _XY_MM + _XY_MM * _Z_MM + _XY_MM * _Z_MM
)
_STRETCH_TOL_MM3 = 5.0
_DEFLECTION_MM = 0.25


def _vol_tol_mm3(deflection_mm: float) -> float:
    """Volume slack tied to the chord deflection, not a ±20 % band."""
    return max(2.0, float(deflection_mm) * _BOX_AREA_MM2)


def _box(*, mode=None, **kwargs):
    part = Part(
        name='block',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (20 * mm, 0 * mm),
            (20 * mm, 20 * mm), (0 * mm, 20 * mm),
        ])
        return sk

    part.extrude(outline, depth=40 * mm, name='Boss')
    if mode is not None:
        lo = part.offset_plane(part.XY_plane, 10 * mm)
        hi = part.offset_plane(part.XY_plane, 30 * mm)
        part.flex('Boss', mode, trim_planes=(lo, hi), **kwargs)
    return part


def _used_deflection_mm(part, shape) -> float:
    node = next(
        n for n in part.features if getattr(n, 'kind', None) == 'flex')
    params = node.params
    if params.get('deflection_auto'):
        # Pre-warp box diagonal; the flexed bbox can grow.
        return DEFLECTION_DIAG_FRAC * math.sqrt(
            _XY_MM ** 2 + _XY_MM ** 2 + _Z_MM ** 2
        )
    return float(params['deflection_si']) * 1000.0


def _vertices(shape):
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.TopAbs import TopAbs_VERTEX
    from OCC.Core.TopExp import TopExp_Explorer

    pts = []
    walk = TopExp_Explorer(shape, TopAbs_VERTEX)
    while walk.More():
        point = BRep_Tool.Pnt(walk.Current())
        pts.append((float(point.X()), float(point.Y()), float(point.Z())))
        walk.Next()
    return pts


def _has_vertex_near(shape, xyz, tol):
    return any(math.dist(p, xyz) <= tol for p in _vertices(shape))


def _n_solids(shape) -> int:
    from OCC.Core.TopAbs import TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopTools import TopTools_IndexedMapOfShape

    seen = TopTools_IndexedMapOfShape()
    walk = TopExp_Explorer(shape, TopAbs_SOLID)
    while walk.More():
        seen.Add(walk.Current())
        walk.Next()
    return int(seen.Size())


def _n_shells(shape) -> int:
    from OCC.Core.TopAbs import TopAbs_SHELL
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopTools import TopTools_IndexedMapOfShape

    seen = TopTools_IndexedMapOfShape()
    walk = TopExp_Explorer(shape, TopAbs_SHELL)
    while walk.More():
        seen.Add(walk.Current())
        walk.Next()
    return int(seen.Size())


def _free_edges(shape) -> int:
    from kenforma.geometry.flex import _free_edge_count
    from OCC.Core.TopAbs import TopAbs_SHELL
    from OCC.Core.TopExp import TopExp_Explorer

    walk = TopExp_Explorer(shape, TopAbs_SHELL)
    total = 0
    while walk.More():
        total += _free_edge_count(walk.Current())
        walk.Next()
    return total


class TestFlexBrep:

    def test_box_without_flex_has_the_analytic_volume(self):
        shape = _evaluate(_box())
        assert _volume(shape) == pytest.approx(_BOX_MM3, abs=1e-3)

    def test_bend_is_a_closed_valid_solid_with_arc_vertices(self):
        part = _box(
            mode='bend', angle=90 * degree, name='Bend1',
            deflection=_DEFLECTION_MM * mm)
        shape = _evaluate(part)
        assert _is_valid(shape)
        assert _is_closed(shape)
        assert _n_solids(shape) == 1
        assert _n_shells(shape) == 1
        assert _free_edges(shape) == 0
        vol = _volume(shape)
        assert vol > 0.0
        assert vol == pytest.approx(
            _BOX_MM3, abs=_vol_tol_mm3(_DEFLECTION_MM))

        # Default triad: n=+Z, u=-Y, v=+X, origin (10, 10, 10) mm.
        origin = (10.0, 10.0, 10.0)
        normal = (0.0, 0.0, 1.0)
        u = (0.0, -1.0, 0.0)
        v = (1.0, 0.0, 0.0)
        warp_kw = dict(
            mode='bend', origin=origin, normal=normal, u=u, v=v,
            length=_FLEX_MM, angle=math.pi / 2.0, factor=1.0, distance=0.0,
        )
        far = expected_warp_point((0.0, 0.0, 40.0), **warp_kw)
        mid = expected_warp_point((0.0, 0.0, 20.0), **warp_kw)
        # Independent check of the far-face corner after a 90° bend.
        radius = _FLEX_MM / (math.pi / 2.0)
        assert far[0] == pytest.approx(0.0, abs=1e-9)
        assert far[1] == pytest.approx(20.0 + radius, abs=1e-9)
        assert far[2] == pytest.approx(20.0 + radius, abs=1e-9)
        assert _has_vertex_near(shape, far, _DEFLECTION_MM)

        # A 90° bend must leave vertices on the analytic arc, not a
        # single straight chord between the trim stations.
        center = (10.0, 10.0 + radius, 10.0)
        rho = radius + 10.0
        on_arc = []
        for point in _vertices(shape):
            if abs(point[0]) > _DEFLECTION_MM:
                continue
            radial = math.hypot(point[1] - center[1], point[2] - center[2])
            if abs(radial - rho) > _DEFLECTION_MM:
                continue
            phi = math.atan2(point[2] - center[2], -(point[1] - center[1]))
            if 0.2 < phi < (math.pi / 2.0 - 0.2):
                on_arc.append((point, phi, abs(radial - rho)))
        assert on_arc, '90° bend left no vertex on the outer arc'
        nearest_mid = min(on_arc, key=lambda item: math.dist(item[0], mid))
        assert nearest_mid[2] <= _DEFLECTION_MM

    def test_twist_volume_is_conserved_to_the_deflection(self):
        part = _box(
            mode='twist', angle=90 * degree, name='Twist1',
            deflection=_DEFLECTION_MM * mm)
        shape = _evaluate(part)
        assert _is_valid(shape)
        assert _is_closed(shape)
        assert _n_solids(shape) == 1
        assert _n_shells(shape) == 1
        assert _volume(shape) == pytest.approx(
            _BOX_MM3, abs=_vol_tol_mm3(_DEFLECTION_MM))

    def test_taper_volume_matches_the_analytic_frustum(self):
        part = _box(
            mode='taper', factor=_TAPER, name='Tap',
            deflection=_DEFLECTION_MM * mm)
        shape = _evaluate(part)
        assert _is_valid(shape)
        assert _is_closed(shape)
        vol = _volume(shape)
        assert vol > 0.0
        assert vol < _BOX_MM3
        assert vol == pytest.approx(
            _TAPER_MM3, abs=_vol_tol_mm3(_DEFLECTION_MM))

    def test_stretch_scales_volume(self):
        shape = _evaluate(
            _box(mode='stretch', distance=_STRETCH_MM * mm, name='Pull',
                 deflection=_DEFLECTION_MM * mm))
        assert _is_valid(shape)
        assert _is_closed(shape)
        vol = _volume(shape)
        assert vol > _BOX_MM3
        assert vol == pytest.approx(_STRETCH_MM3, abs=_STRETCH_TOL_MM3)
        _xmin, _ymin, zmin, _xmax, _ymax, zmax = _bbox(shape)
        assert zmin == pytest.approx(0.0, abs=0.5)
        assert zmax == pytest.approx(_Z_MM + _STRETCH_MM, abs=0.5)

    def test_auto_deflection_scales_with_the_bbox_diagonal(self):
        part = _box(mode='twist', angle=30 * degree, name='Auto')
        shape = _evaluate(part)
        used = _used_deflection_mm(part, shape)
        diag = math.sqrt(_XY_MM ** 2 + _XY_MM ** 2 + _Z_MM ** 2)
        assert used == pytest.approx(
            deflection_from_bbox_diagonal_si(diag / 1000.0) * 1000.0,
            rel=1e-9)
        assert _volume(shape) == pytest.approx(
            _BOX_MM3, abs=_vol_tol_mm3(used))

    def test_each_mode_produces_a_finite_bbox(self):
        for mode, kwargs in (
            ('bend', {'angle': 45 * degree, 'name': 'B'}),
            ('twist', {'angle': 30 * degree, 'name': 'Tw'}),
            ('taper', {'factor': 0.75, 'name': 'Ta'}),
            ('stretch', {'distance': 8 * mm, 'name': 'St'}),
        ):
            shape = _evaluate(_box(mode=mode, **kwargs))
            assert _is_valid(shape)
            assert math.isfinite(_volume(shape))
            box = _bbox(shape)
            assert all(math.isfinite(c) for c in box)

    def test_zero_angle_injected_is_a_clear_error(self):
        part = _box()
        lo = part.offset_plane(part.XY_plane, 10 * mm)
        hi = part.offset_plane(part.XY_plane, 30 * mm)
        part.flex(
            'Boss', 'bend', trim_planes=(lo, hi),
            angle=90 * degree, name='Bend1')
        node = part.get_feature('Bend1')
        node.params['angle_si'] = 0.0
        with pytest.raises(FeatureBuildError) as exc:
            FeatureEvaluator(part).evaluate()
        assert str(exc.value) == ZERO_ANGLE.format(name='Bend1')

    def test_a_self_folding_bend_is_refused(self):
        part = _box()
        lo = part.offset_plane(part.XY_plane, 10 * mm)
        hi = part.offset_plane(part.XY_plane, 30 * mm)
        part.flex(
            'Boss', 'bend', trim_planes=(lo, hi),
            angle=90 * degree, name='Fold')
        part.get_feature('Fold').params['angle_si'] = math.pi
        with pytest.raises(FeatureBuildError) as exc:
            FeatureEvaluator(part).evaluate()
        assert str(exc.value) == SELF_FOLD.format(name='Fold')

    def test_a_large_radius_270_bend_is_refused(self):
        part = Part(
            name='block',
            units=UnitSystem(length=mm, angle=degree),
            material=Material.aluminum(),
        )

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.polyline([
                (0 * mm, 0 * mm), (20 * mm, 0 * mm),
                (20 * mm, 20 * mm), (0 * mm, 20 * mm),
            ])
            return sk

        part.extrude(outline, depth=80 * mm, name='Boss')
        lo = part.offset_plane(part.XY_plane, 10 * mm)
        hi = part.offset_plane(part.XY_plane, 70 * mm)
        part.flex(
            'Boss', 'bend', trim_planes=(lo, hi),
            angle=90 * degree, name='Sweep',
            deflection=_DEFLECTION_MM * mm)
        part.get_feature('Sweep').params['angle_si'] = 1.5 * math.pi
        with pytest.raises(FeatureBuildError) as exc:
            FeatureEvaluator(part).evaluate()
        assert str(exc.value) == SWEEP_BACK.format(name='Sweep')

    def test_a_face_compound_is_not_silently_sewn(self):
        from kenforma.geometry.flex import _shell_to_solid
        from OCC.Core.BRepBuilderAPI import (
            BRepBuilderAPI_MakeFace,
            BRepBuilderAPI_MakePolygon,
        )
        from OCC.Core.gp import gp_Pnt

        poly = BRepBuilderAPI_MakePolygon()
        poly.Add(gp_Pnt(0.0, 0.0, 0.0))
        poly.Add(gp_Pnt(1.0, 0.0, 0.0))
        poly.Add(gp_Pnt(0.0, 1.0, 0.0))
        poly.Close()
        face = BRepBuilderAPI_MakeFace(poly.Wire(), True).Face()
        node = type('N', (), {'name': 'Bend1'})()
        with pytest.raises(FeatureBuildError) as exc:
            _shell_to_solid(node, face)
        assert str(exc.value) == NO_SOLID.format(name='Bend1')

    def test_unique_subshapes_does_not_swallow(self):
        from kenforma.geometry.flex import _unique_subshapes

        class Bad:
            def IsNull(self):
                raise RuntimeError('boom')

        with pytest.raises(RuntimeError, match='boom'):
            _unique_subshapes(Bad(), 'solid')

    def test_injected_360_degree_angle_is_refused(self):
        part = _box()
        lo = part.offset_plane(part.XY_plane, 10 * mm)
        hi = part.offset_plane(part.XY_plane, 30 * mm)
        part.flex(
            'Boss', 'twist', trim_planes=(lo, hi),
            angle=90 * degree, name='Wrap')
        part.get_feature('Wrap').params['angle_si'] = 2.0 * math.pi
        with pytest.raises(FeatureBuildError) as exc:
            FeatureEvaluator(part).evaluate()
        assert str(exc.value) == ANGLE_WRAP.format(name='Wrap')

    def test_two_solids_are_refused(self):
        part = _box()

        @part.sketch(part.XY_plane, name='other')
        def other(sk):
            sk.polyline([
                (40 * mm, 0 * mm), (60 * mm, 0 * mm),
                (60 * mm, 20 * mm), (40 * mm, 20 * mm),
            ])
            return sk

        part.extrude(other, depth=40 * mm, name='Other')
        lo = part.offset_plane(part.XY_plane, 10 * mm)
        hi = part.offset_plane(part.XY_plane, 30 * mm)
        part.flex(
            'Boss', 'stretch', trim_planes=(lo, hi),
            distance=5 * mm, name='Nope')
        with pytest.raises(FeatureBuildError) as exc:
            FeatureEvaluator(part).evaluate()
        assert str(exc.value) == MULTI_SOLID.format(name='Nope', count=2)

    def test_step_write_read_round_trip(self, tmp_path):
        part = _box(
            mode='stretch', distance=_STRETCH_MM * mm, name='Pull',
            deflection=_DEFLECTION_MM * mm)
        shape = _evaluate(part)
        vol = _volume(shape)
        path = tmp_path / 'flex.step'
        written = export_step(part, path)
        assert written.success
        reread, n_roots = read_step_compound(path)
        assert n_roots == 1
        assert _n_solids(reread) == 1
        assert _is_valid(reread)
        assert _is_closed(reread)
        assert _volume(reread) == pytest.approx(
            vol, abs=_vol_tol_mm3(_DEFLECTION_MM))
