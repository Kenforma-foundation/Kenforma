"""TJ-T4 phase 2 OCC proofs: guided pipes, smoothing, correspondence.

Marker ``occ``. Shared-wrap behaviour only; no branch on a
version-specific failure.
"""

from __future__ import annotations

import math
import sys
import time

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required')

from kenforma.export.step import FeatureBuildError, FeatureEvaluator, export_step
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, inch, mm
from tests.test_loft_guides_sweep_spine import arc_rail_reducer, reducer
from tests.test_loft_t4_phase2 import _t1_turbine_part


def _part(name='t4_occ'):
    return Part(
        units=UnitSystem(length=mm, angle=degree),
        name=name,
        material=Material.aluminum(),
    )


def _evaluate(part):
    evaluator = FeatureEvaluator(part)
    _compound, shapes = evaluator.evaluate()
    assert shapes, f'{part.name} built no solid: {evaluator.warnings}'
    return evaluator, shapes[0]


def _volume(solid):
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(solid, props)
    return float(props.Mass())


def _n_faces(solid):
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer

    n = 0
    explorer = TopExp_Explorer(solid, TopAbs_FACE)
    while explorer.More():
        n += 1
        explorer.Next()
    return n


def _valid(solid):
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    return BRepCheck_Analyzer(solid).IsValid()


def _rect(cx, cy, hx, hy, angle_deg=0.0, scale=1.0):
    rad = math.radians(angle_deg)
    c, s = math.cos(rad), math.sin(rad)
    raw = [(-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy)]
    out = []
    for x, y in raw:
        x *= scale
        y *= scale
        out.append((cx + c * x - s * y, cy + s * x + c * y))
    return out


def _polyline_loft(part, sections, name='Loft', **kwargs):
    sketches = []
    for index, (z, pts) in enumerate(sections):
        plane = part.offset_plane(part.XY_plane, offset=z * mm, name=f'pl{index}')

        def _draw(sk, pts=pts):
            sk.polyline([(x * mm, y * mm) for x, y in pts], name='s')
            return sk

        sketches.append(part.sketch(plane, name=f'section_{index}')(_draw))
    part.loft(*sketches, name=name, **kwargs)
    return part


def _circle_guide_cone_part():
    part = _part('cone')

    @part.sketch(part.XY_plane, name='small')
    def small(sk):
        sk.circle(sk.point(0 * mm, 0 * mm, name='o'), radius=5 * mm, name='c')
        return sk

    top = part.offset_plane(part.XY_plane, offset=30 * mm)

    @part.sketch(top, name='large')
    def large(sk):
        sk.circle(sk.point(0 * mm, 0 * mm, name='o'), radius=8 * mm, name='c')
        return sk

    @part.sketch(part.XZ_plane, name='rail')
    def rail(sk):
        sk.line(
            sk.point(5 * mm, 0 * mm, name='a'),
            sk.point(8 * mm, 30 * mm, name='b'),
            name='g',
        )
        return sk

    rail()
    part.loft(small, large, guides='rail', name='Cone')
    return part


def _circle_guide_cone_part_unguided():
    part = _part('cone_u')

    @part.sketch(part.XY_plane, name='small')
    def small(sk):
        sk.circle(sk.point(0 * mm, 0 * mm, name='o'), radius=5 * mm, name='c')
        return sk

    top = part.offset_plane(part.XY_plane, offset=30 * mm)

    @part.sketch(top, name='large')
    def large(sk):
        sk.circle(sk.point(0 * mm, 0 * mm, name='o'), radius=8 * mm, name='c')
        return sk

    part.loft(small, large, name='Cone')
    return part


def _circle_guide_bowed_part():
    part = _part('cone_bow')

    @part.sketch(part.XY_plane, name='small')
    def small(sk):
        sk.circle(sk.point(0 * mm, 0 * mm, name='o'), radius=5 * mm, name='c')
        return sk

    top = part.offset_plane(part.XY_plane, offset=30 * mm)

    @part.sketch(top, name='large')
    def large(sk):
        sk.circle(sk.point(0 * mm, 0 * mm, name='o'), radius=8 * mm, name='c')
        return sk

    @part.sketch(part.XZ_plane, name='rail')
    def rail(sk):
        sk.polyline(
            [(5 * mm, 0 * mm), (14 * mm, 15 * mm), (8 * mm, 30 * mm)],
            name='g',
        )
        return sk

    rail()
    part.loft(small, large, guides='rail', name='Cone')
    return part


def _precheck_scale_part():
    """20×20 squares over 20√2 mm: the authored pre-check limit is 1e-4 mm."""
    part = _part('pre_scale')
    height = 20.0 * math.sqrt(2.0)

    @part.sketch(part.XY_plane, name='a')
    def a(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (20 * mm, 0 * mm),
             (20 * mm, 20 * mm), (0 * mm, 20 * mm)],
            name='s')
        return sk

    top = part.offset_plane(part.XY_plane, offset=height * mm)

    @part.sketch(top, name='b')
    def b(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (20 * mm, 0 * mm),
             (20 * mm, 20 * mm), (0 * mm, 20 * mm)],
            name='s')
        return sk

    @part.sketch(part.XZ_plane, name='rail')
    def rail(sk):
        sk.line(
            sk.point(0 * mm, 0 * mm, name='p0'),
            sk.point(0 * mm, height * mm, name='p1'),
            name='g')
        return sk

    rail()
    part.loft(a, b, guides='rail', name='Box')
    return part


def _blade_corners():
    root = _rect(0.0, 0.0, 5.0, 2.0)
    tip = _rect(0.0, 0.0, 5.0, 2.0, angle_deg=25.0, scale=0.72)
    mid = (5.0, 8.0, 15.0)
    return root, tip, (root[2][0], root[2][1], 0.0), mid, (tip[2][0], tip[2][1], 30.0)


def _uv_on_plane(plane, world):
    from kenforma.geometry.sketch_frame import sketch_plane_frame

    frame = sketch_plane_frame(plane)
    dx = world[0] - frame.origin[0]
    dy = world[1] - frame.origin[1]
    dz = world[2] - frame.origin[2]
    u = dx * frame.ax_x[0] + dy * frame.ax_x[1] + dz * frame.ax_x[2]
    v = dx * frame.ax_y[0] + dy * frame.ax_y[1] + dz * frame.ax_y[2]
    return u * 1000.0, v * 1000.0


def _blade_part(*, arc=False, name='Blade'):
    part = _part('blade_arc' if arc else 'blade_poly')
    root, tip, g0, g1, g2 = _blade_corners()

    @part.sketch(part.XY_plane, name='root')
    def root_sk(sk):
        sk.polyline([(x * mm, y * mm) for x, y in root], name='s')
        return sk

    top = part.offset_plane(part.XY_plane, offset=30 * mm)

    @part.sketch(top, name='tip')
    def tip_sk(sk):
        sk.polyline([(x * mm, y * mm) for x, y in tip], name='s')
        return sk

    plane = part.plane_through_points(
        (g0[0] * mm, g0[1] * mm, g0[2] * mm),
        (g1[0] * mm, g1[1] * mm, g1[2] * mm),
        (g2[0] * mm, g2[1] * mm, g2[2] * mm),
        name='guide_plane',
    )
    u0, v0 = _uv_on_plane(plane, (g0[0] / 1000.0, g0[1] / 1000.0, g0[2] / 1000.0))
    u1, v1 = _uv_on_plane(plane, (g1[0] / 1000.0, g1[1] / 1000.0, g1[2] / 1000.0))
    u2, v2 = _uv_on_plane(plane, (g2[0] / 1000.0, g2[1] / 1000.0, g2[2] / 1000.0))

    @part.sketch(plane, name='rail')
    def rail(sk):
        if arc:
            # Three-point arc via centre fit in the sketch plane.
            A, B, C = (u0, v0), (u1, v1), (u2, v2)
            d = 2 * (A[0] * (B[1] - C[1]) + B[0] * (C[1] - A[1]) + C[0] * (A[1] - B[1]))
            ux = ((A[0] ** 2 + A[1] ** 2) * (B[1] - C[1])
                  + (B[0] ** 2 + B[1] ** 2) * (C[1] - A[1])
                  + (C[0] ** 2 + C[1] ** 2) * (A[1] - B[1])) / d
            uy = ((A[0] ** 2 + A[1] ** 2) * (C[0] - B[0])
                  + (B[0] ** 2 + B[1] ** 2) * (A[0] - C[0])
                  + (C[0] ** 2 + C[1] ** 2) * (B[0] - A[0])) / d
            radius = math.hypot(A[0] - ux, A[1] - uy)
            a0 = math.degrees(math.atan2(A[1] - uy, A[0] - ux))
            a1 = math.degrees(math.atan2(B[1] - uy, B[0] - ux))
            a2 = math.degrees(math.atan2(C[1] - uy, C[0] - ux))

            def _sweep(start, mid, end):
                def wrap(delta):
                    while delta <= 0:
                        delta += 360.0
                    while delta > 360.0:
                        delta -= 360.0
                    return delta
                return wrap(mid - start) + wrap(end - mid)

            sweep = _sweep(a0, a1, a2)
            sk.arc(
                sk.point(ux * mm, uy * mm, name='C'),
                radius=radius * mm,
                start_angle=a0 * degree,
                sweep_angle=sweep * degree,
                name='g',
            )
        else:
            sk.polyline(
                [(u0 * mm, v0 * mm), (u1 * mm, v1 * mm), (u2 * mm, v2 * mm)],
                name='g',
            )
        return sk

    rail()
    part.loft(root_sk, tip_sk, guides='rail', name=name)
    return part


def _f0_part(**kwargs):
    tip = _rect(0.0, 0.0, 10.0, 4.0, angle_deg=35.0, scale=0.6)
    return _polyline_loft(
        _part('f0'),
        (
            (0.0, _rect(0.0, 0.0, 10.0, 4.0)),
            (12.0, _rect(0.0, 0.0, 16.0, 8.0)),
            (25.0, tip),
        ),
        name='F0',
        **kwargs,
    )


def _f1_part(**kwargs):
    tip = _rect(0.0, 0.0, 10.0, 5.0, angle_deg=30.0)
    return _polyline_loft(
        _part('f1'),
        (
            (0.0, _rect(0.0, 0.0, 10.0, 5.0)),
            (15.0, _rect(0.0, 0.0, 15.0, 7.5)),
            (30.0, tip),
        ),
        name='F1',
        **kwargs,
    )


def test_circle_guide_cone():
    _ev, solid = _evaluate(_circle_guide_cone_part())
    assert _valid(solid)
    assert _volume(solid) == pytest.approx(4052.669, abs=0.05)
    _ev_u, unguided = _evaluate(_circle_guide_cone_part_unguided())
    assert _volume(unguided) == pytest.approx(_volume(solid), abs=0.05)


def test_circle_guide_cone_honours_the_guide():
    """A bowed rail is not ignored: the post-check sees it off the frustum."""
    with pytest.raises(FeatureBuildError) as caught:
        FeatureEvaluator(_circle_guide_bowed_part()).evaluate()
    assert 'loft guide is off the solid' in str(caught.value)


def test_polyline_guide_blade():
    _ev, solid = _evaluate(_blade_part(arc=False))
    assert _valid(solid)
    assert _n_faces(solid) == 10
    assert _volume(solid) == pytest.approx(867.856730, abs=0.01)


def test_arc_guide_blade_locks_corrected_frenet():
    _ev, solid = _evaluate(_blade_part(arc=True))
    assert _valid(solid)
    assert _n_faces(solid) == 6
    assert _volume(solid) == pytest.approx(718.459190, abs=0.01)


def test_default_smooth_builds():
    _ev, f0 = _evaluate(_f0_part(smooth=True))
    assert _volume(f0) == pytest.approx(8869.7903, rel=1e-4)
    _ev, f1 = _evaluate(_f1_part(smooth=True))
    assert _volume(f1) == pytest.approx(10690.7933, rel=1e-4)
    _ev, blade = _evaluate(_blade_part(arc=True, name='SmoothBlade'))
    assert _n_faces(blade) == 6
    assert _volume(blade) == pytest.approx(718.459190, abs=0.01)


def test_centripetal_moves_f0():
    _ev, unset = _evaluate(_f0_part())
    _ev, centripetal = _evaluate(_f0_part(parametrisation='centripetal'))
    assert abs(_volume(centripetal) - _volume(unset)) > 1.0
    assert _volume(centripetal) == pytest.approx(8790.8038, rel=1e-3)
    assert _volume(unset) == pytest.approx(8869.7903, rel=1e-3)


def test_c1_degree_6_builds():
    _ev, solid = _evaluate(_f1_part(smooth=True, continuity='C1', max_degree=6))
    assert _volume(solid) == pytest.approx(10690.7933, rel=1e-3)


def test_c2_degree_4_not_done():
    part = _f1_part(smooth=True, continuity='C2', max_degree=4)
    with pytest.raises(FeatureBuildError) as caught:
        FeatureEvaluator(part).evaluate()
    assert str(caught.value).startswith("'F1': loft was not done")
    assert 'smoothing=True' in str(caught.value)
    assert 'continuity=C2' in str(caught.value)
    assert 'max_degree=4' in str(caught.value)


def test_smooth_two_section_matches_ruled():
    part_r = _part('ruled2')
    part_s = _part('smooth2')
    a = _rect(0.0, 0.0, 10.0, 5.0)
    b = _rect(0.0, 0.0, 10.0, 5.0, angle_deg=30.0)
    _polyline_loft(part_r, ((0.0, a), (20.0, b)), name='R')
    _polyline_loft(part_s, ((0.0, a), (20.0, b)), name='S', smooth=True)
    vr = _volume(_evaluate(part_r)[1])
    vs = _volume(_evaluate(part_s)[1])
    assert vr == pytest.approx(3821.367, rel=1e-3)
    assert vs == pytest.approx(vr, rel=1e-4)


def test_k5_nonsimilar_cycle_restarts():
    part = _part('k5')
    root = _rect(0.0, 0.0, 10.0, 5.0)
    tip = _rect(0.0, 0.0, 8.0, 3.0)
    tip = tip[1:] + tip[:1]
    _polyline_loft(part, ((0.0, root), (12.0, tip)), name='K5')
    vol = _volume(_evaluate(part)[1])
    assert vol == pytest.approx(1744, rel=0.01)
    assert vol != pytest.approx(1184, rel=0.01)


def test_unequal_triangle_quad_uses_compatibility():
    part = _part('tri_quad')

    @part.sketch(part.XY_plane, name='tri')
    def tri(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (10 * mm, 0 * mm), (5 * mm, 8 * mm)], name='s')
        return sk

    top = part.offset_plane(part.XY_plane, offset=15 * mm)

    @part.sketch(top, name='quad')
    def quad(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (10 * mm, 0 * mm),
             (10 * mm, 8 * mm), (0 * mm, 8 * mm)],
            name='s')
        return sk

    part.loft(tri, quad, name='Mix')
    _ev, solid = _evaluate(part)
    assert _valid(solid)
    vol = _volume(solid)
    assert vol == pytest.approx(903.547075, rel=0.01)
    assert vol != pytest.approx(739.473684, rel=0.01)


def test_circle_to_square_uses_compatibility():
    part = _part('circ_sq')

    @part.sketch(part.XY_plane, name='circ')
    def circ(sk):
        sk.circle(sk.point(0 * mm, 0 * mm, name='o'), radius=8 * mm, name='c')
        return sk

    top = part.offset_plane(part.XY_plane, offset=20 * mm)

    @part.sketch(top, name='sq')
    def sq(sk):
        sk.polyline(
            [(5 * mm, -5 * mm), (5 * mm, 5 * mm),
             (-5 * mm, 5 * mm), (-5 * mm, -5 * mm)],
            name='s')
        return sk

    part.loft(circ, sq, name='Mix')
    _ev, solid = _evaluate(part)
    assert _valid(solid)
    vol = _volume(solid)
    assert vol == pytest.approx(2967.416936, rel=0.01)
    assert vol != pytest.approx(1370.042497, rel=0.01)


def test_guide_precheck_passes_at_limit():
    part = _precheck_scale_part()
    rail = part._feature_index['rail'].params['sketch']
    line = next(iter(rail._lines.values()))
    line.start._x_si += 1e-7  # 1e-4 mm, the authored pre-check limit
    FeatureEvaluator(part).evaluate()


def test_guide_precheck_passes_clearly_inside():
    part = _precheck_scale_part()
    rail = part._feature_index['rail'].params['sketch']
    line = next(iter(rail._lines.values()))
    line.start._x_si += 0.99e-7  # 0.99e-4 mm, well inside 1e-4 mm
    FeatureEvaluator(part).evaluate()


def test_guide_precheck_passes_at_limit_plus_float_noise():
    part = _precheck_scale_part()
    rail = part._feature_index['rail'].params['sketch']
    line = next(iter(rail._lines.values()))
    line.start._x_si += 1.00000000001e-7
    FeatureEvaluator(part).evaluate()


def test_guide_does_not_touch_precheck():
    part = _precheck_scale_part()
    rail = part._feature_index['rail'].params['sketch']
    line = next(iter(rail._lines.values()))
    line.start._x_si += 1.1e-7  # just over 1e-4 mm
    with pytest.raises(FeatureBuildError) as caught:
        FeatureEvaluator(part).evaluate()
    assert str(caught.value).startswith(
        "'Box': guide 'rail' does not touch section")
    assert 'limit 1e-4 mm' in str(caught.value)

    miss = _circle_guide_cone_part()
    miss_rail = miss._feature_index['rail'].params['sketch']
    miss_line = next(iter(miss_rail._lines.values()))
    miss_line.start._x_si += 0.001  # 1 mm
    with pytest.raises(FeatureBuildError) as caught:
        FeatureEvaluator(miss).evaluate()
    assert str(caught.value).startswith(
        "'Cone': guide 'rail' does not touch section")
    assert 'distance 1 mm, limit 1e-4 mm' in str(caught.value)


def test_loft_guide_postcheck():
    ev = FeatureEvaluator(arc_rail_reducer())
    ev.evaluate()
    node = ev._part._feature_index['Reducer']

    class _Shape:
        def IsNull(self):
            return False

    shape = _Shape()
    ev._require_guided_loft_valid = lambda *_a, **_k: None
    ev._sample_wire_mm = lambda *_a, **_k: [(0.0, 0.0, 0.0)]
    ev._solid_volume_mm3 = lambda *_a, **_k: 100.0
    # A measured max of 0.05 mm does not raise.
    ev._point_to_shape_mm = lambda *_a, **_k: 0.05
    ev._loft_guide_postcheck(
        node, shape, [], [], [], object(), polygon=False)

    ev._point_to_shape_mm = lambda *_a, **_k: 0.0500001
    with pytest.raises(FeatureBuildError) as caught:
        ev._loft_guide_postcheck(
            node, shape, [], [], [], object(), polygon=False)
    assert str(caught.value) == (
        "'Reducer': loft guide is off the solid "
        "(max distance 0.0500001 mm, limit 0.05 mm)."
    )

    ev._point_to_shape_mm = lambda *_a, **_k: 0.0
    ev._solid_volume_mm3 = lambda *_a, **_k: 0.0
    with pytest.raises(FeatureBuildError) as caught:
        ev._loft_guide_postcheck(
            node, shape, [], [], [], object(), polygon=False)
    assert str(caught.value).startswith(
        "'Reducer': loft guide produced non-positive volume")


def test_tilted_reducer_bottom_postcheck():
    part = Part(
        units=UnitSystem(length=inch, angle=degree),
        name='tilted_reducer',
        material=Material.aluminum(),
    )
    plane = part.plane_through_points(
        (0 * inch, 0 * inch, 0 * inch),
        (1 * inch, 0 * inch, 0 * inch),
        (0 * inch, 1 * inch, 0.2 * inch),
        name='tilt',
    )

    @part.sketch(plane, name='large')
    def large(sk):
        sk.circle(sk.point(0 * inch, 0 * inch, name='O'),
                  radius=1 * inch, name='outer')
        return sk

    top = part.offset_plane(part.XY_plane, offset=2 * inch)

    @part.sketch(top, name='small')
    def small(sk):
        sk.circle(sk.point(0 * inch, 0 * inch, name='O'),
                  radius=0.5 * inch, name='outer')
        return sk

    @part.sketch(part.XZ_plane, name='rail')
    def rail(sk):
        centre = sk.point((5.0 / 12.0) * inch, (11.0 / 12.0) * inch, name='C')
        sk.arc(
            centre,
            radius=1.0865337342004413 * inch,
            start_angle=-57.52880770915151 * degree,
            sweep_angle=143.13010235415598 * degree,
            name='g',
        )
        return sk

    rail()
    part.loft(large, small, guides='rail', name='Reducer')
    with pytest.raises(FeatureBuildError) as caught:
        FeatureEvaluator(part).evaluate()
    assert str(caught.value).startswith(
        "'Reducer': loft guide is off the solid")
    assert 'limit 0.05 mm' in str(caught.value)


def test_loft_correspondence_refused(monkeypatch):
    part = _part('corr_refuse')

    @part.sketch(part.XY_plane, name='root')
    def root(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (10 * mm, 0 * mm),
             (10 * mm, 10 * mm), (0 * mm, 10 * mm)],
            name='s')
        return sk

    top = part.offset_plane(part.XY_plane, offset=10 * mm)

    @part.sketch(top, name='tip')
    def tip(sk):
        sk.polyline(
            [(1 * mm, 1 * mm), (8 * mm, 1 * mm),
             (8 * mm, 8 * mm), (1 * mm, 8 * mm)],
            name='s')
        return sk

    part.loft(root, tip, name='Bad')
    real = FeatureEvaluator._loft_section_nodes

    def _off_plane(self, sk, plane_obj):
        if getattr(sk, 'name', '') == 'tip':
            nodes_2d = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]
            nodes_3d = [
                (0.0, 0.0, 0.0), (1000.0, 0.0, 0.0),
                (1000.0, 1000.0, 0.0), (0.0, 1000.0, 1e-3),
            ]
            return 'polygon', nodes_2d, nodes_3d
        return real(self, sk, plane_obj)

    monkeypatch.setattr(FeatureEvaluator, '_loft_section_nodes', _off_plane)
    with pytest.raises(FeatureBuildError) as caught:
        FeatureEvaluator(part).evaluate()
    assert str(caught.value) == (
        "'Bad': loft correspondence could not be resolved "
        "(winding is not defined) for sections root, tip."
    )


def test_points_si_3_tuple_is_refused_on_evaluate():
    part = _part('p3_eval')

    @part.sketch(part.XY_plane, name='root')
    def root(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (10 * mm, 0 * mm),
             (10 * mm, 10 * mm), (0 * mm, 10 * mm)],
            name='s')
        return sk

    top = part.offset_plane(part.XY_plane, offset=10 * mm)

    @part.sketch(top, name='tip')
    def tip(sk):
        sk.polyline(
            [(1 * mm, 1 * mm), (8 * mm, 1 * mm),
             (8 * mm, 8 * mm), (1 * mm, 8 * mm)],
            name='s')
        return sk

    part.loft(root, tip, name='Box')
    next(iter(part._feature_index['tip'].params['sketch']._polylines.values()))._points_si = [
        (0.0, 0.0, 0.0), (0.008, 0.0, 0.0),
        (0.008, 0.008, 0.0), (0.0, 0.008, 0.0),
    ]
    with pytest.raises(FeatureBuildError) as caught:
        FeatureEvaluator(part).evaluate()
    assert str(caught.value) == (
        "sketch 'tip': _points_si must be 2-D sketch coordinates, "
        "not a 3-tuple."
    )


def test_points_si_later_3_tuple_is_refused_on_evaluate():
    """step.py checks every point, not only raw[0]."""
    part = _part('p3_tail_eval')

    @part.sketch(part.XY_plane, name='root')
    def root(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (10 * mm, 0 * mm),
             (10 * mm, 10 * mm), (0 * mm, 10 * mm)],
            name='s')
        return sk

    top = part.offset_plane(part.XY_plane, offset=10 * mm)

    @part.sketch(top, name='tip')
    def tip(sk):
        sk.polyline(
            [(1 * mm, 1 * mm), (8 * mm, 1 * mm),
             (8 * mm, 8 * mm), (1 * mm, 8 * mm)],
            name='s')
        return sk

    part.loft(root, tip, name='Box')
    next(iter(part._feature_index['tip'].params['sketch']._polylines.values()))._points_si = [
        (0.0, 0.0), (0.008, 0.0),
        (0.008, 0.008), (0.0, 0.008, 0.0),
    ]
    with pytest.raises(FeatureBuildError) as caught:
        FeatureEvaluator(part).evaluate()
    assert str(caught.value) == (
        "sketch 'tip': _points_si must be 2-D sketch coordinates, "
        "not a 3-tuple."
    )


def test_wrap_without_guide_path_refuses_by_name(monkeypatch):
    import OCC

    part = _circle_guide_cone_part()
    monkeypatch.setattr(
        FeatureEvaluator, '_make_pipe_shell_available',
        staticmethod(lambda: False),
    )
    monkeypatch.setattr(
        FeatureEvaluator, '_thru_sections_guide_callable',
        classmethod(lambda *_a, **_k: None),
    )
    with pytest.raises(FeatureBuildError) as caught:
        FeatureEvaluator(part).evaluate()
    message = str(caught.value)
    assert 'Cone' in message
    assert 'BRepOffsetAPI_MakePipeShell' in message
    assert 'AddGuide' in message
    assert str(OCC.VERSION) in message
    assert '7.9.3' not in message


def test_t1_turbine_sections_are_identity():
    part = _t1_turbine_part()
    _ev, solid = _evaluate(part)
    # Original fixture; same volume on origin/main 5db6e3b3.
    assert _volume(solid) == pytest.approx(179.795241, abs=0.01)


@pytest.mark.timing
def test_arc_rail_reducer_under_3s():
    part = arc_rail_reducer()
    started = time.perf_counter()
    _ev, solid = _evaluate(part)
    elapsed = time.perf_counter() - started
    assert _volume(solid) == pytest.approx(161446.884209, abs=0.05)
    # Windows native runner missed the 3 s Linux pin.
    limit_s = 6.0 if sys.platform == 'win32' else 3.0
    assert elapsed < limit_s


def test_spline_guide_is_refused():
    import numpy as np

    part = _part('spl_guide')
    square = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]

    @part.sketch(part.XY_plane, name='a')
    def a(sk):
        sk.curve_points(np.array(square) * mm, closed=True, name='c')
        return sk

    top = part.offset_plane(part.XY_plane, offset=10 * mm)

    @part.sketch(top, name='b')
    def b(sk):
        sk.curve_points(np.array(square) * mm, closed=True, name='c')
        return sk

    @part.sketch(part.YZ_plane, name='rail')
    def rail(sk):
        sk.line(
            sk.point(0 * mm, 0 * mm, name='p0'),
            sk.point(0 * mm, 10 * mm, name='p1'),
            name='g')
        return sk

    rail()
    part.loft(a, b, guides='rail', name='S')
    with pytest.raises(FeatureBuildError) as caught:
        FeatureEvaluator(part).evaluate()
    assert str(caught.value) == (
        "'S': loft guide cannot follow spline sections."
    )


def test_mixed_circle_polygon_guide_is_refused():
    part = _part('mix_guide')

    @part.sketch(part.XY_plane, name='circ')
    def circ(sk):
        sk.circle(sk.point(0 * mm, 0 * mm, name='o'), radius=5 * mm, name='c')
        return sk

    top = part.offset_plane(part.XY_plane, offset=30 * mm)

    @part.sketch(top, name='sq')
    def sq(sk):
        sk.polyline(
            [(8 * mm, 0 * mm), (0 * mm, 8 * mm),
             (-8 * mm, 0 * mm), (0 * mm, -8 * mm)],
            name='s')
        return sk

    @part.sketch(part.XZ_plane, name='rail')
    def rail(sk):
        sk.line(
            sk.point(5 * mm, 0 * mm, name='a'),
            sk.point(8 * mm, 30 * mm, name='b'),
            name='g')
        return sk

    rail()
    part.loft(circ, sq, guides='rail', name='Mix')
    with pytest.raises(FeatureBuildError) as caught:
        FeatureEvaluator(part).evaluate()
    assert str(caught.value) == (
        "'Mix': loft guide cannot follow mixed sections."
    )


def test_evaluator_refuses_a_non_string_guide():
    part = _circle_guide_cone_part()
    part._feature_index['Cone'].params['guides'] = [1, 2]
    with pytest.raises(FeatureBuildError) as caught:
        FeatureEvaluator(part).evaluate()
    assert str(caught.value) == (
        "'Cone': guide 1 is not a sketch name."
    )


def test_evaluator_refuses_a_nested_non_string_guide():
    part = _circle_guide_cone_part()
    part._feature_index['Cone'].params['guides'] = [[1], [2]]
    with pytest.raises(FeatureBuildError) as caught:
        FeatureEvaluator(part).evaluate()
    assert str(caught.value) == (
        "'Cone': guide 1 is not a sketch name."
    )


def test_with_correction_false_changes_the_blade_volume(monkeypatch):
    from kenforma.export import step as step_mod

    real = step_mod._make_pipe_shell

    def forced_true(*args, **kwargs):
        kwargs = dict(kwargs)
        kwargs['with_correction'] = True
        return real(*args, **kwargs)

    _ev, off = _evaluate(_blade_part(arc=False))
    monkeypatch.setattr(step_mod, '_make_pipe_shell', forced_true)
    monkeypatch.setattr(
        FeatureEvaluator, '_loft_guide_postcheck',
        lambda *a, **k: None)
    monkeypatch.setattr(
        FeatureEvaluator, '_require_guided_loft_valid',
        lambda *a, **k: None)
    _ev_on, on = _evaluate(_blade_part(arc=False))
    assert abs(_volume(on) - _volume(off)) > 1.0


def test_guide_inside_the_solid_is_refused():
    """Distance is to the shell: an axis point is 0 on the solid, not on the skin."""
    ev, solid = _evaluate(_circle_guide_cone_part())
    axis = (0.0, 0.0, 15.0)
    assert ev._point_to_shape_mm(axis, solid) == pytest.approx(0.0, abs=1e-9)
    skin = ev._loft_solid_skin(solid)
    assert ev._point_to_shape_mm(axis, skin) > 1.0
    node = ev._part._feature_index['Cone']
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakePolygon
    from OCC.Core.gp import gp_Pnt

    poly = BRepBuilderAPI_MakePolygon()
    poly.Add(gp_Pnt(5.0, 0.0, 0.0))
    poly.Add(gp_Pnt(0.0, 0.0, 15.0))
    poly.Add(gp_Pnt(8.0, 0.0, 30.0))
    interior = poly.Wire()
    with pytest.raises(FeatureBuildError) as caught:
        ev._loft_guide_postcheck(
            node, solid, [], [], [], interior, polygon=False)
    assert 'loft guide is off the solid' in str(caught.value)


def test_guided_polygon_loft_is_a_sweep():
    """Known limitation: a polygon guide is the sweep spine (10 faces)."""
    _ev, guided = _evaluate(_blade_part(arc=False))
    part = _part('blade_unguided')
    root, tip, *_ = _blade_corners()

    @part.sketch(part.XY_plane, name='root')
    def root_sk(sk):
        sk.polyline([(x * mm, y * mm) for x, y in root], name='s')
        return sk

    top = part.offset_plane(part.XY_plane, offset=30 * mm)

    @part.sketch(top, name='tip')
    def tip_sk(sk):
        sk.polyline([(x * mm, y * mm) for x, y in tip], name='s')
        return sk

    part.loft(root_sk, tip_sk, name='Blade')
    _ev_u, unguided = _evaluate(part)
    assert _n_faces(guided) == 10
    assert _n_faces(unguided) == 6
    assert _volume(guided) != pytest.approx(_volume(unguided), abs=0.1)


def test_three_circle_guide_uses_kinked_centre_polyline():
    """Known limitation: 3+ non-collinear centres stay a polyline spine."""
    part = _part('kink_circ')

    @part.sketch(part.XY_plane, name='a')
    def a(sk):
        sk.circle(sk.point(0 * mm, 0 * mm, name='o'), radius=5 * mm, name='c')
        return sk

    mid = part.offset_plane(part.XY_plane, offset=15 * mm)

    @part.sketch(mid, name='b')
    def b(sk):
        sk.circle(sk.point(6 * mm, 0 * mm, name='o'), radius=6 * mm, name='c')
        return sk

    top = part.offset_plane(part.XY_plane, offset=30 * mm)

    @part.sketch(top, name='c')
    def c(sk):
        sk.circle(sk.point(0 * mm, 0 * mm, name='o'), radius=8 * mm, name='c')
        return sk

    @part.sketch(part.XZ_plane, name='rail')
    def rail(sk):
        sk.polyline(
            [(5 * mm, 0 * mm), (12 * mm, 15 * mm), (8 * mm, 30 * mm)],
            name='g')
        return sk

    rail()
    part.loft(a, b, c, guides='rail', name='Kink')
    with pytest.raises(FeatureBuildError) as caught:
        FeatureEvaluator(part).evaluate()
    import OCC
    assert str(caught.value) == (
        f"'Kink': loft was not done (pythonocc {OCC.VERSION}, "
        f"smoothing=None, continuity=None, max_degree=None, "
        f"guide='rail'; RuntimeError: BRepOffsetAPI_MakePipeShell "
        f"was not done)."
    )


def test_loft_contributed_no_solid_is_refused():
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt

    face = BRepBuilderAPI_MakeFace(
        gp_Pln(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
        -1.0, 1.0, -1.0, 1.0,
    ).Face()
    node = type('Node', (), {'name': 'Cone'})()
    ev = FeatureEvaluator(_part('no_solid_gate'))
    with pytest.raises(FeatureBuildError) as caught:
        ev._require_loft_result_valid(node, face)
    assert str(caught.value) == "'Cone': loft contributed no solid."


def test_guided_postcheck_refuses_a_non_solid():
    ev = FeatureEvaluator(_circle_guide_cone_part())
    ev.evaluate()
    node = ev._part._feature_index['Cone']
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt

    face = BRepBuilderAPI_MakeFace(
        gp_Pln(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
        -1.0, 1.0, -1.0, 1.0,
    ).Face()
    with pytest.raises(FeatureBuildError) as caught:
        ev._require_guided_loft_valid(node, face)
    assert str(caught.value) == "'Cone': loft contributed no solid."


def test_guided_postcheck_refuses_invalid(monkeypatch):
    ev, solid = _evaluate(_circle_guide_cone_part())
    node = ev._part._feature_index['Cone']

    class _Bad:
        def IsValid(self):
            return False

    monkeypatch.setattr(
        'OCC.Core.BRepCheck.BRepCheck_Analyzer', lambda *_a, **_k: _Bad())
    with pytest.raises(FeatureBuildError) as caught:
        ev._require_guided_loft_valid(node, solid)
    assert str(caught.value) == "'Cone': loft is not a valid solid."


def test_guided_postcheck_refuses_open(monkeypatch):
    ev, _solid = _evaluate(_circle_guide_cone_part())
    node = ev._part._feature_index['Cone']
    from OCC.Core.TopAbs import TopAbs_SOLID

    class _Open:
        def IsNull(self):
            return False

        def ShapeType(self):
            return TopAbs_SOLID

        def Closed(self):
            return False

    class _Ok:
        def IsValid(self):
            return True

    monkeypatch.setattr(
        'OCC.Core.BRepCheck.BRepCheck_Analyzer', lambda *_a, **_k: _Ok())
    with pytest.raises(FeatureBuildError) as caught:
        ev._require_guided_loft_valid(node, _Open())
    assert str(caught.value) == "'Cone': loft is not closed."


def test_guided_postcheck_refuses_when_closed_raises(monkeypatch):
    ev, _solid = _evaluate(_circle_guide_cone_part())
    node = ev._part._feature_index['Cone']
    from OCC.Core.TopAbs import TopAbs_SOLID

    class _BrokenClosed:
        def IsNull(self):
            return False

        def ShapeType(self):
            return TopAbs_SOLID

        def Closed(self):
            raise RuntimeError('Closed() unavailable')

    class _Ok:
        def IsValid(self):
            return True

    monkeypatch.setattr(
        'OCC.Core.BRepCheck.BRepCheck_Analyzer', lambda *_a, **_k: _Ok())
    with pytest.raises(FeatureBuildError) as caught:
        ev._require_guided_loft_valid(node, _BrokenClosed())
    assert str(caught.value) == "'Cone': loft is not closed."


def test_guided_postcheck_refuses_a_real_open_shell():
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Sewing
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer

    box = BRepPrimAPI_MakeBox(10.0, 10.0, 10.0).Shape()
    sew = BRepBuilderAPI_Sewing()
    faces = TopExp_Explorer(box, TopAbs_FACE)
    kept = 0
    while faces.More():
        if kept < 5:
            sew.Add(faces.Current())
            kept += 1
        faces.Next()
    sew.Perform()
    shell = sew.SewedShape()
    ev, _solid = _evaluate(_circle_guide_cone_part())
    node = ev._part._feature_index['Cone']
    with pytest.raises(FeatureBuildError) as caught:
        ev._require_guided_loft_valid(node, shell)
    assert str(caught.value) == "'Cone': loft contributed no solid."


def test_loft_public_path_refuses_a_non_solid(monkeypatch):
    """S4: ThruSections returning a face is refused through evaluate()."""
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt

    face = BRepBuilderAPI_MakeFace(
        gp_Pln(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
        -1.0, 1.0, -1.0, 1.0,
    ).Face()

    class _Maker:
        def CheckCompatibility(self, *_a, **_k):
            return None

        def AddWire(self, *_a, **_k):
            return None

        def Build(self):
            return None

        def IsDone(self):
            return True

        def Shape(self):
            return face

    monkeypatch.setattr(
        'OCC.Core.BRepOffsetAPI.BRepOffsetAPI_ThruSections',
        lambda *_a, **_k: _Maker())

    part = _part('pub_shell')

    @part.sketch(part.XY_plane, name='a')
    def a(sk):
        sk.circle(sk.point(0 * mm, 0 * mm, name='o'), radius=5 * mm, name='c')
        return sk

    top = part.offset_plane(part.XY_plane, offset=10 * mm)

    @part.sketch(top, name='b')
    def b(sk):
        sk.circle(sk.point(0 * mm, 0 * mm, name='o'), radius=5 * mm, name='c')
        return sk

    part.loft(a, b, name='Tube')
    with pytest.raises(FeatureBuildError) as caught:
        FeatureEvaluator(part).evaluate()
    assert str(caught.value) == "'Tube': loft contributed no solid."


def test_make_solid_false_is_feature_build_error(monkeypatch):
    import OCC
    from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_MakePipeShell

    monkeypatch.setattr(
        BRepOffsetAPI_MakePipeShell, 'MakeSolid', lambda self: False)
    with pytest.raises(FeatureBuildError) as caught:
        FeatureEvaluator(_circle_guide_cone_part()).evaluate()
    assert str(caught.value) == (
        f"'Cone': loft was not done (pythonocc {OCC.VERSION}, "
        f"smoothing=None, continuity=None, max_degree=None, "
        f"guide='rail'; RuntimeError: BRepOffsetAPI_MakePipeShell "
        f"MakeSolid failed)."
    )


def test_ellipse_guide_is_refused():
    part = _part('ell_guide')

    @part.sketch(part.XY_plane, name='a')
    def a(sk):
        sk.ellipse(sk.point(0 * mm, 0 * mm, name='o'),
                   5 * mm, 3 * mm, name='e')
        return sk

    top = part.offset_plane(part.XY_plane, offset=10 * mm)

    @part.sketch(top, name='b')
    def b(sk):
        sk.ellipse(sk.point(0 * mm, 0 * mm, name='o'),
                   4 * mm, 2 * mm, name='e')
        return sk

    @part.sketch(part.XZ_plane, name='rail')
    def rail(sk):
        sk.line(
            sk.point(5 * mm, 0 * mm, name='p0'),
            sk.point(4 * mm, 10 * mm, name='p1'),
            name='g')
        return sk

    rail()
    part.loft(a, b, guides='rail', name='E')
    with pytest.raises(FeatureBuildError) as caught:
        FeatureEvaluator(part).evaluate()
    assert str(caught.value) == (
        "'E': loft guide cannot follow ellipse sections."
    )


def test_eccentric_reducer_keeps_today_solid(tmp_path):
    from kenforma.runner import KenformaRunner
    result = KenformaRunner().run('examples/eccentric_reducer.kenforma')
    assert result.success and result.part is not None
    written = export_step(result.part, tmp_path / 'eccentric_reducer.step')
    assert written.success, written.errors
    _ev, solid = _evaluate(result.part)
    assert _volume(solid) == pytest.approx(60061.727, rel=1e-4)


_MIXED_12_10_VOLUME_MM3 = 1456.0
_MIXED_12_10_FACES = 6
_MIXED_12_10_FRUSTUM_BOUND_MM3 = 1213.3
_KR_B_PERIODIC_VOLUME_MM3 = 704.148148
_UNEQUAL_MIXED_VOLUME_MM3 = 1052.8296500843721
_UNEQUAL_MIXED_FACES = 12
_UNEQUAL_SPLINE_SENTENCE = (
    "'Unequal': spline lofts with unequal node counts need "
    "T4 vertex correspondence."
)
_REVERSED_SENTENCE = "'Blade': loft is reversed."


def _register_sketches(ev):
    for feature in ev._part._features:
        if feature.kind != 'sketch':
            continue
        sk = feature.params.get('sketch')
        plane_obj = feature.params.get('plane_obj')
        if sk is not None:
            ev._sketches_by_name[sk.name] = (sk, plane_obj)
        ev._sketches_by_name[feature.name] = (sk, plane_obj)


def _mixed_cap_area_mm2(ev, solid):
    """Area of the lowest-z loft cap (the hub / start face)."""
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer

    best = None
    faces = TopExp_Explorer(solid, TopAbs_FACE)
    while faces.More():
        face = faces.Current()
        props = GProp_GProps()
        brepgprop.SurfaceProperties(face, props)
        centre = props.CentreOfMass()
        area = abs(float(props.Mass()))
        key = (centre.Z(), area)
        if best is None or key < best[0]:
            best = (key, area)
        faces.Next()
    assert best is not None
    return best[1]


def _guide_max_distance_mm(ev, solid, guide_name='rail'):
    sk, plane_obj = ev._sketches_by_name[guide_name]
    node = ev._part._feature_index.get('MixG') or ev._part._feature_index['Blade']
    guide = ev._open_wire(sk, plane_obj, node, role='guide')
    skin = ev._loft_solid_skin(solid)
    farthest = 0.0
    for point in ev._sample_wire_mm(guide, 21):
        farthest = max(farthest, ev._point_to_shape_mm(point, skin))
    return farthest


def _mixed_spline_polygon_part(name='mixed_loft', *, guides=False, loft_name='Blade'):
    import numpy as np

    part = _part(name)
    square12 = [(0.0, 0.0), (12.0, 0.0), (12.0, 12.0), (0.0, 12.0)]

    @part.sketch(part.XY_plane, name='hub')
    def hub(sk):
        sk.curve_points(np.array(square12) * mm, closed=True, name='c')
        return sk

    top = part.offset_plane(part.XY_plane, offset=10.0 * mm)

    @part.sketch(top, name='tip')
    def tip(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (10 * mm, 0 * mm),
             (10 * mm, 10 * mm), (0 * mm, 10 * mm)],
            name='s')
        return sk

    if guides:
        @part.sketch(part.XZ_plane, name='rail')
        def rail(sk):
            sk.line(
                sk.point(0 * mm, 0 * mm, name='p0'),
                sk.point(0 * mm, 10 * mm, name='p1'),
                name='g')
            return sk

        rail()
        part.loft(hub, tip, guides='rail', name=loft_name)
    else:
        part.loft(hub, tip, name=loft_name)
    return part


def test_mixed_spline_polygon_unguided_builds_a_valid_solid():
    """12→10 mixed unguided: pinned volume, faces, and frustum bound."""
    part = _mixed_spline_polygon_part()
    ev, solid = _evaluate(part)
    assert _valid(solid) is True
    volume = _volume(solid)
    assert volume == pytest.approx(_MIXED_12_10_VOLUME_MM3, rel=1e-4)
    assert volume > _MIXED_12_10_FRUSTUM_BOUND_MM3
    assert _n_faces(solid) == _MIXED_12_10_FACES


def test_mixed_guided_loft_is_pinned():
    """D2: guided mixed is one outcome on 8.0.1, not either-or."""
    part = _mixed_spline_polygon_part(
        'mix_guided', guides=True, loft_name='MixG')
    ev, solid = _evaluate(part)
    assert _valid(solid) is True
    assert _volume(solid) == pytest.approx(_MIXED_12_10_VOLUME_MM3, rel=1e-4)
    assert _n_faces(solid) == _MIXED_12_10_FACES
    assert _guide_max_distance_mm(ev, solid) <= 0.05


def test_mixed_spline_polygon_early_refusal_is_gone_on_evaluate():
    FeatureEvaluator(_mixed_spline_polygon_part()).evaluate()
    FeatureEvaluator(
        _mixed_spline_polygon_part(
            'mix_guided_eval', guides=True, loft_name='MixG')
    ).evaluate()


def test_unguided_loft_refuses_invalid_brep(monkeypatch):
    part = _part('inv')

    @part.sketch(part.XY_plane, name='a')
    def a(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (10 * mm, 0 * mm),
             (10 * mm, 10 * mm), (0 * mm, 10 * mm)],
            name='s')
        return sk

    top = part.offset_plane(part.XY_plane, offset=10 * mm)

    @part.sketch(top, name='b')
    def b(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (10 * mm, 0 * mm),
             (10 * mm, 10 * mm), (0 * mm, 10 * mm)],
            name='s')
        return sk

    part.loft(a, b, name='Box')
    ev, solid = _evaluate(part)
    node = ev._part._feature_index['Box']

    class _Bad:
        def IsValid(self):
            return False

    monkeypatch.setattr(
        'OCC.Core.BRepCheck.BRepCheck_Analyzer', lambda *_a, **_k: _Bad())
    with pytest.raises(FeatureBuildError) as caught:
        ev._require_loft_result_valid(node, solid)
    assert str(caught.value) == "'Box': loft is not a valid solid."


def test_krb_2887_periodic_wire_is_refused_as_invalid():
    """FAIL-WITHOUT-FIX: the old single-edge periodic wire is #2887.

    Builds the KR-B 12→10 geometry with ``_closed_bspline_wire`` and
    ``CheckCompatibility(False)``. That is the invalid ~704.148 mm³
    solid (NURBS-converted GProp). ``CheckCompatibility(True)`` on the
    same periodic wire now builds the valid 1456 mm³ solid, so a
    function-name swap on the evaluate path is not this failure.
    The gate must refuse the invalid solid with the BRepCheck sentence.
    """
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_ThruSections
    from tests.test_spline_exporter_occ import _nurbs_volume

    part = _mixed_spline_polygon_part('krb_old')
    ev = FeatureEvaluator(part)
    _register_sketches(ev)
    node = ev._part._feature_index['Blade']
    hub_sk, hub_plane = ev._sketches_by_name['hub']
    tip_sk, tip_plane = ev._sketches_by_name['tip']
    hub_item = ev._loft_section_nodes(hub_sk, hub_plane)
    tip_item = ev._loft_section_nodes(tip_sk, tip_plane)
    rewritten = ev._correspond_loft_sections([hub_item, tip_item])
    spline_wire = ev._wire_from_corresponded(
        hub_sk, hub_plane, node, rewritten[0], piecewise_spline=False)
    poly_wire = ev._wire_from_corresponded(
        tip_sk, tip_plane, node, rewritten[1], piecewise_spline=False)
    maker = BRepOffsetAPI_ThruSections(True, False)
    maker.CheckCompatibility(False)
    maker.AddWire(spline_wire)
    maker.AddWire(poly_wire)
    maker.Build()
    assert maker.IsDone()
    shape = maker.Shape()
    assert _nurbs_volume(shape) == pytest.approx(
        _KR_B_PERIODIC_VOLUME_MM3, rel=1e-4)
    assert BRepCheck_Analyzer(shape).IsValid() is False
    with pytest.raises(FeatureBuildError) as caught:
        ev._require_loft_result_valid(node, shape)
    assert str(caught.value) == "'Blade': loft is not a valid solid."


def test_krb_2887_piecewise_wire_builds_pinned_volume():
    """The same KR-B repro through the piecewise wire is the 1456 solid."""
    part = _mixed_spline_polygon_part('krb_new')
    _ev, solid = _evaluate(part)
    assert _valid(solid) is True
    assert _volume(solid) == pytest.approx(_MIXED_12_10_VOLUME_MM3, rel=1e-4)
    assert _n_faces(solid) == _MIXED_12_10_FACES
    assert _volume(solid) > _MIXED_12_10_FRUSTUM_BOUND_MM3


def test_piecewise_bezier_spans_match_closed_bspline_area():
    """The piecewise wire is the sketch's closed B-spline, split at nodes.

    MakeFace area on a single periodic edge differs from the same
    curve as four spans (~0.07 %). The wires match (Hausdorff 0) and
    the loft cap matches the piecewise face at rel=1e-6.
    """
    import math

    from OCC.Core.BRepAdaptor import BRepAdaptor_CompCurve

    part = _mixed_spline_polygon_part('area_match')
    ev, solid = _evaluate(part)
    _register_sketches(ev)
    hub_sk, hub_plane = ev._sketches_by_name['hub']
    item = ev._loft_section_nodes(hub_sk, hub_plane)
    nodes_2d = item[1]
    closed_wire = ev._closed_bspline_wire(nodes_2d, hub_plane)
    piecewise_wire = ev._piecewise_closed_bspline_wire(nodes_2d, hub_plane)
    piecewise_face = ev._checked_profile_face(
        piecewise_wire, 'Blade', 'hub', 'piecewise',
    )
    piecewise_area = ev._face_area_mm2(piecewise_face)
    assert _mixed_cap_area_mm2(ev, solid) == pytest.approx(
        piecewise_area, rel=1e-6)

    def _samples(wire, count=200):
        curve = BRepAdaptor_CompCurve(wire)
        first = float(curve.FirstParameter())
        last = float(curve.LastParameter())
        out = []
        for i in range(count):
            pnt = curve.Value(first + (last - first) * i / (count - 1))
            out.append((float(pnt.X()), float(pnt.Y()), float(pnt.Z())))
        return out

    closed_pts = _samples(closed_wire)
    piece_pts = _samples(piecewise_wire)

    def _nearest(point, cloud):
        return min(math.dist(point, other) for other in cloud)

    hausdorff = max(
        max(_nearest(pt, piece_pts) for pt in closed_pts),
        max(_nearest(pt, closed_pts) for pt in piece_pts),
    )
    assert hausdorff <= 1e-6


def test_check_compatibility_keeps_t4_seam_pairing():
    """Rolling the polygon start does not override T4 seam pairing."""
    part = _mixed_spline_polygon_part('seam_roll')
    poly = next(iter(
        part._feature_index['tip'].params['sketch']._polylines.values()))
    rolled = list(poly._points_si[1:]) + list(poly._points_si[:1])
    poly._points_si = rolled
    _ev, solid = _evaluate(part)
    assert _volume(solid) == pytest.approx(_MIXED_12_10_VOLUME_MM3, rel=1e-4)
    assert _n_faces(solid) == _MIXED_12_10_FACES


def test_unequal_count_mixed_loft_is_pinned():
    """6-node spline to a 4-gon: CheckCompatibility inserts vertices."""
    import numpy as np

    part = _part('uneq_mix')
    hexagon = [
        (6.0, 0.0), (3.0, 5.1961524227), (-3.0, 5.1961524227),
        (-6.0, 0.0), (-3.0, -5.1961524227), (3.0, -5.1961524227),
    ]

    @part.sketch(part.XY_plane, name='hub')
    def hub(sk):
        sk.curve_points(np.array(hexagon) * mm, closed=True, name='c')
        return sk

    top = part.offset_plane(part.XY_plane, offset=10.0 * mm)

    @part.sketch(top, name='tip')
    def tip(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (10 * mm, 0 * mm),
             (10 * mm, 10 * mm), (0 * mm, 10 * mm)],
            name='s')
        return sk

    part.loft(hub, tip, name='MixU')
    _ev, solid = _evaluate(part)
    assert _valid(solid) is True
    assert _volume(solid) == pytest.approx(_UNEQUAL_MIXED_VOLUME_MM3, rel=1e-4)
    assert _n_faces(solid) == _UNEQUAL_MIXED_FACES


def test_unequal_count_spline_loft_is_refused():
    """D1: spline-only unequal node counts stay refused."""
    import numpy as np

    part = _part('uneq_spl')
    square = [(0.0, 0.0), (12.0, 0.0), (12.0, 12.0), (0.0, 12.0)]
    hexagon = [
        (6.0, 0.0), (3.0, 5.1961524227), (-3.0, 5.1961524227),
        (-6.0, 0.0), (-3.0, -5.1961524227), (3.0, -5.1961524227),
    ]

    @part.sketch(part.XY_plane, name='hub')
    def hub(sk):
        sk.curve_points(np.array(square) * mm, closed=True, name='c')
        return sk

    top = part.offset_plane(part.XY_plane, offset=10.0 * mm)

    @part.sketch(top, name='tip')
    def tip(sk):
        sk.curve_points(np.array(hexagon) * mm, closed=True, name='c')
        return sk

    part.loft(hub, tip, name='Unequal')
    with pytest.raises(FeatureBuildError) as caught:
        FeatureEvaluator(part).evaluate()
    assert str(caught.value) == _UNEQUAL_SPLINE_SENTENCE


def test_reversed_loft_solid_is_refused():
    """The gate refuses shape.Reversed(); BRepCheck alone accepts it."""
    from OCC.Core.BRepCheck import BRepCheck_Analyzer

    part = _mixed_spline_polygon_part('rev_gate')
    ev, solid = _evaluate(part)
    reversed_shape = solid.Reversed()
    assert BRepCheck_Analyzer(reversed_shape).IsValid() is True
    node = ev._part._feature_index['Blade']
    with pytest.raises(FeatureBuildError) as caught:
        ev._require_loft_result_valid(node, reversed_shape)
    assert str(caught.value) == _REVERSED_SENTENCE


def test_evaluate_calls_the_loft_brep_gate(monkeypatch):
    seen = []
    real = FeatureEvaluator._require_loft_result_valid

    def _wrap(self, node, shape):
        seen.append(node.name)
        return real(self, node, shape)

    monkeypatch.setattr(FeatureEvaluator, '_require_loft_result_valid', _wrap)
    part = _part('gate_call')

    @part.sketch(part.XY_plane, name='a')
    def a(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (10 * mm, 0 * mm),
             (10 * mm, 10 * mm), (0 * mm, 10 * mm)],
            name='s')
        return sk

    top = part.offset_plane(part.XY_plane, offset=10 * mm)

    @part.sketch(top, name='b')
    def b(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (10 * mm, 0 * mm),
             (10 * mm, 10 * mm), (0 * mm, 10 * mm)],
            name='s')
        return sk

    part.loft(a, b, name='Box')
    FeatureEvaluator(part).evaluate()
    assert 'Box' in seen
