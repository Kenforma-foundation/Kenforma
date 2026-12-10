"""#3306: two or more loft guides blend the sections (OCC 8.0.1)."""

from __future__ import annotations

import math

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required')

from kenforma.export.step import FeatureBuildError, FeatureEvaluator, export_step
from kenforma.part import FeatureNode, Material, Part
from kenforma.units import UnitSystem, degree, mm


def _part(name='multi_guide'):
    return Part(
        units=UnitSystem(length=mm, angle=degree),
        name=name,
        material=Material.aluminum(),
    )


def _naca_like(chord, thickness, n=11):
    """Closed symmetric airfoil-like polyline, LE then TE then lower."""
    pts = []
    for i in range(n):
        t = i / (n - 1)
        x = chord * t
        y = 0.0 if t in (0.0, 1.0) else thickness * 4.0 * t * (1.0 - t)
        pts.append((x, y))
    for i in range(n - 2, 0, -1):
        t = i / (n - 1)
        x = chord * t
        y = -thickness * 4.0 * t * (1.0 - t)
        pts.append((x, y))
    return pts


def _poly(sk, pts, name):
    sk.polyline([(x * mm, y * mm) for x, y in pts], name=name)
    return sk


HUB_THICK_MM = 2.0
SHROUD_THICK_MM = 6.0
CHORD_MM = 40.0
SPAN_MM = 30.0
HUB_THICKNESS_MM = 2.0 * HUB_THICK_MM
SHROUD_THICKNESS_MM = 2.0 * SHROUD_THICK_MM


def _blade_part(name='blade2', guides=None, *, scale=1.0,
                hub_thick=HUB_THICK_MM, shroud_thick=SHROUD_THICK_MM):
    part = _part(name)
    s = float(scale)
    hub_pts = _naca_like(CHORD_MM * s, hub_thick * s)
    shroud_pts = _naca_like(CHORD_MM * s, shroud_thick * s)
    span = SPAN_MM * s
    chord = CHORD_MM * s

    @part.sketch(part.XY_plane, name='hub')
    def hub(sk):
        return _poly(sk, hub_pts, 'hub_s')

    top = part.offset_plane(part.XY_plane, offset=span * mm)

    @part.sketch(top, name='shroud')
    def shroud(sk):
        return _poly(sk, shroud_pts, 'shroud_s')

    @part.sketch(part.YZ_plane, name='le')
    def le(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (6 * s * mm, 15 * s * mm),
             (0 * mm, span * mm)],
            name='le_rail')
        return sk

    te_plane = part.offset_plane(part.YZ_plane, offset=chord * mm)

    @part.sketch(te_plane, name='te')
    def te(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (-4 * s * mm, 15 * s * mm),
             (0 * mm, span * mm)],
            name='te_rail')
        return sk

    le()
    te()
    part.loft(hub, shroud, guides=guides or ['le', 'te'], name='Blade')
    return part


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


def _n_solids(shape):
    from OCC.Core.TopAbs import TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer

    n = 0
    explorer = TopExp_Explorer(shape, TopAbs_SOLID)
    while explorer.More():
        n += 1
        explorer.Next()
    return n


def _valid(solid):
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    return BRepCheck_Analyzer(solid).IsValid()


def _polyline_samples_mm(pts, n=21):
    pts = list(pts)
    segs = []
    total = 0.0
    for a, b in zip(pts, pts[1:]):
        dist = math.dist(a, b)
        segs.append((a, b, dist))
        total += dist
    samples = []
    for i in range(n):
        target = 0.0 if total < 1e-15 else total * i / (n - 1)
        acc = 0.0
        chosen = pts[-1]
        for a, b, dist in segs:
            if acc + dist >= target or (a, b, dist) == segs[-1]:
                t = 0.0 if dist < 1e-15 else min(1.0, (target - acc) / dist)
                chosen = tuple(a[k] + t * (b[k] - a[k]) for k in range(3))
                break
            acc += dist
        samples.append(chosen)
    return samples


def _midspan_thickness_mm(solid, z_mm=SPAN_MM / 2.0):
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Section
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_VERTEX
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.gp import gp_Pln, gp_Pnt, gp_Dir

    plane = gp_Pln(gp_Pnt(0.0, 0.0, float(z_mm)), gp_Dir(0.0, 0.0, 1.0))
    face = BRepBuilderAPI_MakeFace(plane, -200.0, 200.0, -200.0, 200.0).Face()
    section = BRepAlgoAPI_Section(solid, face)
    section.Build()
    if not section.IsDone():
        raise AssertionError('mid-span section was not done')
    points = []
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve

    edges = TopExp_Explorer(section.Shape(), TopAbs_EDGE)
    while edges.More():
        curve = BRepAdaptor_Curve(edges.Current())
        first = float(curve.FirstParameter())
        last = float(curve.LastParameter())
        for i in range(17):
            pnt = curve.Value(first + (last - first) * i / 16.0)
            points.append((float(pnt.X()), float(pnt.Y()), float(pnt.Z())))
        edges.Next()
    if len(points) < 2:
        verts = TopExp_Explorer(section.Shape(), TopAbs_VERTEX)
        while verts.More():
            pnt = BRep_Tool.Pnt(verts.Current())
            points.append((float(pnt.X()), float(pnt.Y()), float(pnt.Z())))
            verts.Next()
    if len(points) < 2:
        raise AssertionError('mid-span section has fewer than 2 points')
    le = min(points, key=lambda p: p[0])
    te = max(points, key=lambda p: p[0])
    chord = (te[0] - le[0], te[1] - le[1])
    length = math.hypot(chord[0], chord[1])
    assert length > 1e-6
    nx, ny = -chord[1] / length, chord[0] / length
    proj = [(p[0] - le[0]) * nx + (p[1] - le[1]) * ny for p in points]
    return max(proj) - min(proj)


def _oracle_gap_mm(solid, points_mm):
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
    from OCC.Core.BRepExtrema import BRepExtrema_DistShapeShape
    from OCC.Core.gp import gp_Pnt
    from kenforma.export._loft_guides import skin_edge_compound

    skin = skin_edge_compound(solid)
    farthest = 0.0
    for point in points_mm:
        vertex = BRepBuilderAPI_MakeVertex(
            gp_Pnt(float(point[0]), float(point[1]), float(point[2]))
        ).Vertex()
        dist = BRepExtrema_DistShapeShape(vertex, skin)
        dist.Perform()
        farthest = max(farthest, float(dist.Value()))
    return farthest


def _self_intersects(solid):
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Check

    check = BRepAlgoAPI_Check(solid)
    if hasattr(check, 'Perform'):
        check.Perform()
    return not check.IsValid()


def _midspan_area_mm2(solid, origin, normal):
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Section
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.TopAbs import TopAbs_VERTEX
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods
    from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt

    plane = gp_Pln(
        gp_Pnt(float(origin[0]), float(origin[1]), float(origin[2])),
        gp_Dir(float(normal[0]), float(normal[1]), float(normal[2])),
    )
    cutter = BRepBuilderAPI_MakeFace(plane, -200.0, 200.0, -200.0, 200.0).Face()
    section = BRepAlgoAPI_Section(solid, cutter)
    section.Build()
    # 8.0.1 section is two complementary wires. Summing MakeFace+GProp
    # was 185.16; one wire's hull was ~95. Hull every vertex.
    pts = []
    exp = TopExp_Explorer(section.Shape(), TopAbs_VERTEX)
    while exp.More():
        pnt = BRep_Tool.Pnt(topods.Vertex(exp.Current()))
        pts.append(_pnt_uv_mm(plane, pnt))
        exp.Next()
    area = _shoelace_mm2(_convex_hull_uv(pts))
    assert area > 0.0
    return area


def _pnt_uv_mm(plane, pnt):
    ax = plane.Position()
    origin = ax.Location()
    xdir = ax.XDirection()
    ydir = ax.YDirection()
    dx = float(pnt.X()) - float(origin.X())
    dy = float(pnt.Y()) - float(origin.Y())
    dz = float(pnt.Z()) - float(origin.Z())
    return (
        dx * float(xdir.X()) + dy * float(xdir.Y()) + dz * float(xdir.Z()),
        dx * float(ydir.X()) + dy * float(ydir.Y()) + dz * float(ydir.Z()),
    )


def _shoelace_mm2(pts):
    if len(pts) < 3:
        return 0.0
    area = 0.0
    for i, (u0, v0) in enumerate(pts):
        u1, v1 = pts[(i + 1) % len(pts)]
        area += u0 * v1 - u1 * v0
    return abs(area) * 0.5


def _convex_hull_uv(pts):
    uniq = sorted(set((round(u, 9), round(v, 9)) for u, v in pts))
    if len(uniq) <= 2:
        return uniq

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower = []
    for p in uniq:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0.0:
            lower.pop()
        lower.append(p)
    upper = []
    for p in reversed(uniq):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0.0:
            upper.pop()
        upper.append(p)
    return lower[:-1] + upper[:-1]


def _te_mm(x, elev, chord=40.0):
    rad = math.radians(elev)
    return (x, chord * math.cos(rad), chord * math.sin(rad))


def _signed_from_chord(point, le, te, span=(1.0, 0.0, 0.0)):
    chord = (te[0] - le[0], te[1] - le[1], te[2] - le[2])
    normal = (
        span[1] * chord[2] - span[2] * chord[1],
        span[2] * chord[0] - span[0] * chord[2],
        span[0] * chord[1] - span[1] * chord[0],
    )
    length = (normal[0] ** 2 + normal[1] ** 2 + normal[2] ** 2) ** 0.5
    assert length > 1e-9
    return (
        (point[0] - le[0]) * normal[0]
        + (point[1] - le[1]) * normal[1]
        + (point[2] - le[2]) * normal[2]
    ) / length


def _expected_rect_area(hub_elev, tip_elev, chord=40.0, thick=5.0, span=30.0):
    le = (span / 2.0, 0.0, 0.0)
    te = tuple(
        0.5 * (a + b) for a, b in zip(
            _te_mm(0.0, hub_elev, chord), _te_mm(span, tip_elev, chord)))
    return thick * math.dist(le, te)


LE_ORACLE_MM = ((0.0, 0.0, 0.0), (0.0, 6.0, 15.0), (0.0, 0.0, 30.0))
TE_ORACLE_MM = ((40.0, 0.0, 0.0), (40.0, -4.0, 15.0), (40.0, 0.0, 30.0))


def test_two_guide_blade_builds_on_the_rails():
    part = _blade_part()
    _ev, solid = _evaluate(part)
    assert _valid(solid) is True
    assert _n_solids(solid) == 1
    vol = _volume(solid)
    assert vol > 0.0
    le_pts = _polyline_samples_mm(LE_ORACLE_MM, 21)
    te_pts = _polyline_samples_mm(TE_ORACLE_MM, 21)
    assert _oracle_gap_mm(solid, le_pts) <= 1e-3
    assert _oracle_gap_mm(solid, te_pts) <= 1e-3
    assert _oracle_gap_mm(solid, (LE_ORACLE_MM[1],)) <= 1e-6
    assert _oracle_gap_mm(solid, (TE_ORACLE_MM[1],)) <= 1e-6
    mutant = [
        (p[0], p[1] + 0.734, p[2])
        for p in le_pts[1:-1]
    ]
    assert _oracle_gap_mm(solid, mutant) > 0.5


def test_two_guide_blade_blends_thickness():
    part = _blade_part('blend')
    _ev, solid = _evaluate(part)
    mid = _midspan_thickness_mm(solid)
    assert mid == pytest.approx(8.0, abs=1e-3)


def test_two_guide_order_is_symmetric():
    _ev, a = _evaluate(_blade_part('ord_le'))
    _ev2, b = _evaluate(_blade_part('ord_te', guides=['te', 'le']))
    assert _volume(b) == pytest.approx(_volume(a), rel=1e-9)
    assert _oracle_gap_mm(b, _polyline_samples_mm(LE_ORACLE_MM, 21)) <= 1e-3
    assert _oracle_gap_mm(b, _polyline_samples_mm(TE_ORACLE_MM, 21)) <= 1e-3


def test_two_guide_blade_step_round_trip(tmp_path):
    part = _blade_part('step_rt')
    _ev, solid = _evaluate(part)
    live = _volume(solid)
    path = tmp_path / 'blade.step'
    written = export_step(part, path)
    assert written.success, written.errors
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_Reader
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.BRepCheck import BRepCheck_Analyzer

    reader = STEPControl_Reader()
    status = reader.ReadFile(str(path))
    assert int(status) == int(IFSelect_RetDone)
    assert reader.TransferRoots() > 0
    shape = reader.OneShape()
    assert BRepCheck_Analyzer(shape).IsValid()
    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    exported = abs(float(props.Mass()))
    assert exported == pytest.approx(live, rel=1e-6)


def test_duplicate_guide_evaluate_names_the_rail():
    part = _blade_part('dup_eval')
    part._feature_index['Blade'].params['guides'] = ['le', 'le']
    with pytest.raises(FeatureBuildError) as caught:
        FeatureEvaluator(part).evaluate()
    assert str(caught.value) == (
        "'Blade': guide 'le' is listed more than once."
    )


def test_multi_guide_evaluate_does_not_construct_brepalgoapi_check(monkeypatch):
    """#3337: BRepAlgoAPI_Check is not constructed on the two-guide path."""
    import OCC.Core.BRepAlgoAPI as brepalgo

    constructed = []

    def _forbidden(*args, **kwargs):
        constructed.append((args, kwargs))
        raise AssertionError(
            'BRepAlgoAPI_Check must not be constructed on the multi-guide path'
        )

    monkeypatch.setattr(brepalgo, 'BRepAlgoAPI_Check', _forbidden)
    FeatureEvaluator(_blade_part('no_bop_check')).evaluate()
    assert constructed == []


def _uv_on_plane(plane, world_m):
    from kenforma.geometry.sketch_frame import sketch_plane_frame

    frame = sketch_plane_frame(plane)
    dx = world_m[0] - frame.origin[0]
    dy = world_m[1] - frame.origin[1]
    dz = world_m[2] - frame.origin[2]
    u = dx * frame.ax_x[0] + dy * frame.ax_x[1] + dz * frame.ax_x[2]
    v = dx * frame.ax_y[0] + dy * frame.ax_y[1] + dz * frame.ax_y[2]
    return u * 1000.0, v * 1000.0


def _line_rail(part, name, a_mm, b_mm):
    mid = (
        0.5 * (a_mm[0] + b_mm[0]),
        0.5 * (a_mm[1] + b_mm[1]) + 1.0,
        0.5 * (a_mm[2] + b_mm[2]),
    )
    plane = part.plane_through_points(
        (a_mm[0] * mm, a_mm[1] * mm, a_mm[2] * mm),
        (b_mm[0] * mm, b_mm[1] * mm, b_mm[2] * mm),
        (mid[0] * mm, mid[1] * mm, mid[2] * mm),
        name=name + '_pl',
    )
    u0, v0 = _uv_on_plane(plane, (a_mm[0] / 1000.0, a_mm[1] / 1000.0, a_mm[2] / 1000.0))
    u1, v1 = _uv_on_plane(plane, (b_mm[0] / 1000.0, b_mm[1] / 1000.0, b_mm[2] / 1000.0))

    @part.sketch(plane, name=name)
    def rail(sk):
        sk.line(sk.point(u0 * mm, v0 * mm, name='p0'),
                sk.point(u1 * mm, v1 * mm, name='p1'), name='g')
        return sk

    rail()
    return name


def _yz_rect(part, name, x_mm, chord, thick, elev_deg):
    plane = part.offset_plane(part.YZ_plane, offset=x_mm * mm)
    rad = math.radians(elev_deg)
    c, s = math.cos(rad), math.sin(rad)
    n = (-s * thick, c * thick)
    te = (chord * c, chord * s)
    pts = [(0.0, 0.0), (n[0], n[1]), (te[0] + n[0], te[1] + n[1]), te]

    @part.sketch(plane, name=name)
    def section(sk, pts=pts):
        sk.polyline([(px * mm, py * mm) for px, py in pts], name='s')
        return sk

    return section, (x_mm, te[0], te[1]), (x_mm, n[0], n[1])


def _twist_part(name, hub_elev, tip_elev, chord=40.0, thick=5.0, span=30.0):
    part = _part(name)
    hub, hub_te, hub_up = _yz_rect(part, 'hub', 0.0, chord, thick, hub_elev)
    tip, tip_te, tip_up = _yz_rect(part, 'shroud', span, chord, thick, tip_elev)
    _line_rail(part, 'le', (0.0, 0.0, 0.0), (span, 0.0, 0.0))
    _line_rail(part, 'te', hub_te, tip_te)
    part.loft(hub, tip, guides=['le', 'te'], name='Blade')
    return part, hub_up, tip_up


def _square_span_part(name, le_pts, te_pts, z=30.0, size=10.0,
                      *, shroud_size=None, register_sections=True):
    part = _part(name)
    tip = size if shroud_size is None else shroud_size

    @part.sketch(part.XY_plane, name='hub')
    def hub(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (size * mm, 0 * mm),
             (size * mm, size * mm), (0 * mm, size * mm)],
            name='s')
        return sk

    top = part.offset_plane(part.XY_plane, offset=z * mm)

    @part.sketch(top, name='shroud')
    def shroud(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (size * mm, 0 * mm),
             (size * mm, tip * mm), (0 * mm, tip * mm)],
            name='s')
        return sk

    def _path(sk, pts, tag):
        if len(pts) == 2:
            sk.line(sk.point(pts[0][0] * mm, pts[0][1] * mm, name=tag + '0'),
                    sk.point(pts[1][0] * mm, pts[1][1] * mm, name=tag + '1'),
                    name='g')
        else:
            sk.polyline([(x * mm, zz * mm) for x, zz in pts], name='g')
        return sk

    @part.sketch(part.XZ_plane, name='le')
    def le(sk, pts=le_pts):
        return _path(sk, pts, 'le')

    @part.sketch(part.XZ_plane, name='te')
    def te(sk, pts=te_pts):
        return _path(sk, pts, 'te')

    if register_sections:
        hub()
        shroud()
    le()
    te()
    return part, hub, shroud


def _section_points_mm(solid, origin, normal):
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Section
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt

    plane = gp_Pln(
        gp_Pnt(float(origin[0]), float(origin[1]), float(origin[2])),
        gp_Dir(float(normal[0]), float(normal[1]), float(normal[2])),
    )
    cutter = BRepBuilderAPI_MakeFace(plane, -200.0, 200.0, -200.0, 200.0).Face()
    section = BRepAlgoAPI_Section(solid, cutter)
    section.Build()
    points = []
    exp = TopExp_Explorer(section.Shape(), TopAbs_EDGE)
    while exp.More():
        curve = BRepAdaptor_Curve(exp.Current())
        first = float(curve.FirstParameter())
        last = float(curve.LastParameter())
        for i in range(9):
            pnt = curve.Value(first + (last - first) * i / 8.0)
            points.append((float(pnt.X()), float(pnt.Y()), float(pnt.Z())))
        exp.Next()
    return points


def test_twisted_blade_keeps_side_order():
    part, hub_up, tip_up = _twist_part('twist70', 70.0, 45.0)
    _ev, solid = _evaluate(part)
    assert _valid(solid) is True
    assert not _self_intersects(solid)
    # Stations are exact on a ruled skin; the world midpoint of the
    # upper corners is between stations (~2 um off). Side-sign of the
    # built mid-span section is the swap check (millimetres, not um).
    assert _oracle_gap_mm(solid, (hub_up, tip_up)) <= 1e-3
    station5 = tuple(0.5 * (a + b) for a, b in zip(hub_up, tip_up))
    assert _oracle_gap_mm(solid, (station5,)) <= 1e-3
    hub_te, tip_te = _te_mm(0.0, 70.0), _te_mm(30.0, 45.0)
    mid_le = (15.0, 0.0, 0.0)
    mid_te = tuple(0.5 * (a + b) for a, b in zip(hub_te, tip_te))
    signs = [
        _signed_from_chord(point, mid_le, mid_te)
        for point in _section_points_mm(solid, mid_le, (1.0, 0.0, 0.0))
    ]
    assert signs and max(signs) > 1.0
    area = _midspan_area_mm2(solid, (15.0, 0.0, 0.0), (1.0, 0.0, 0.0))
    expected = _expected_rect_area(70.0, 45.0)
    assert area == pytest.approx(expected, rel=0.05)
    assert area == pytest.approx(expected, rel=1e-4)


def test_kra_twist_40_and_60_keep_area():
    for elev in (40.0, 60.0):
        part, _hu, _tu = _twist_part(f'twist{int(elev)}', 90.0, elev)
        _ev, solid = _evaluate(part)
        assert _valid(solid) is True
        assert not _self_intersects(solid)
        area = _midspan_area_mm2(solid, (15.0, 0.0, 0.0), (1.0, 0.0, 0.0))
        expected = _expected_rect_area(90.0, elev)
        assert area == pytest.approx(expected, rel=0.01)
        assert area == pytest.approx(expected, rel=1e-4)


def test_collinear_split_matches_straight_rail():
    p0, h0, s0 = _square_span_part(
        'straight', [(0, 0), (0, 30)], [(10, 0), (10, 30)],
        register_sections=False)
    p0.loft(h0, s0, guides=['le', 'te'], name='Box')
    p1, h1, s1 = _square_span_part(
        'split', [(0, 0), (0, 2), (0, 10), (0, 30)], [(10, 0), (10, 30)],
        register_sections=False)
    p1.loft(h1, s1, guides=['le', 'te'], name='Box')
    assert _volume(_evaluate(p1)[1]) == pytest.approx(
        _volume(_evaluate(p0)[1]), rel=1e-9)


def test_evaluator_refuses_three_guides_after_edit():
    part = _blade_part('edit3')

    @part.sketch(part.XZ_plane, name='mid')
    def mid(sk):
        sk.line(sk.point(20 * mm, 0 * mm, name='p0'),
                sk.point(20 * mm, 30 * mm, name='p1'), name='g')
        return sk

    mid()
    part._feature_index['Blade'].params['guides'] = ['le', 'te', 'mid']
    with pytest.raises(FeatureBuildError) as caught:
        FeatureEvaluator(part).evaluate()
    assert str(caught.value) == Part._loft_too_many_guides_message('Blade', 3)


def test_evaluator_refuses_a_missed_section():
    part, hub, shroud = _square_span_part(
        'miss', [(-1, 0), (-1, 30)], [(10, 0), (10, 30)])
    part._register_feature(FeatureNode(
        name='Blade', kind='loft',
        params={'sketches': ['hub', 'shroud'], 'guides': ['le', 'te']},
    ))
    with pytest.raises(FeatureBuildError) as caught:
        FeatureEvaluator(part).evaluate()
    assert str(caught.value) == (
        "'Blade': guide 'le' does not touch section 'hub' "
        "(distance 1 mm, limit 1e-4 mm)."
    )


def test_same_vertex_is_refused():
    part, hub, shroud = _square_span_part(
        'samev', [(0, 0), (0, 30)], [(0, 0), (10, 30)])
    part._register_feature(FeatureNode(
        name='Blade', kind='loft',
        params={'sketches': ['hub', 'shroud'], 'guides': ['le', 'te']},
    ))
    with pytest.raises(FeatureBuildError) as caught:
        FeatureEvaluator(part).evaluate()
    assert str(caught.value) == (
        "'Blade': guides 'le' and 'te' meet a section at the same vertex."
    )


def test_zero_chord_at_mid_station_is_refused():
    part, hub, shroud = _square_span_part(
        'zero', [(0, 0), (5, 15), (0, 30)], [(10, 0), (5, 15), (10, 30)],
        size=10.0)
    part._register_feature(FeatureNode(
        name='Blade', kind='loft',
        params={'sketches': ['hub', 'shroud'], 'guides': ['le', 'te']},
    ))
    with pytest.raises(FeatureBuildError) as caught:
        FeatureEvaluator(part).evaluate()
    assert str(caught.value) == (
        "'Blade': guides 'le' and 'te' meet at station 2 of 3, "
        "so the chord between them is zero."
    )


def test_crossing_rails_are_refused():
    part, hub, shroud = _square_span_part(
        'cross', [(0, 0), (46, 13.5), (0, 30)], [(40, 0), (40, 30)],
        z=30.0, size=40.0)
    part._register_feature(FeatureNode(
        name='Blade', kind='loft',
        params={'sketches': ['hub', 'shroud'], 'guides': ['le', 'te']},
    ))
    with pytest.raises(FeatureBuildError) as caught:
        FeatureEvaluator(part).evaluate()
    assert str(caught.value) == (
        "'Blade': guides 'le' and 'te' cross between the sections, "
        "so the loft would turn inside out."
    )


def _two_poly_loft(name, hub_xy, shroud_xy, *, te_x=None, span=30.0):
    """Two polygon sections on XY / z=span, straight rails at x=0 and x=te_x."""
    te = hub_xy[1][0] if te_x is None else te_x
    part = _part(name)

    @part.sketch(part.XY_plane, name='hub')
    def hub(sk):
        sk.polyline([(x * mm, y * mm) for x, y in hub_xy], name='s')
        return sk

    top = part.offset_plane(part.XY_plane, offset=span * mm)

    @part.sketch(top, name='shroud')
    def shroud(sk):
        sk.polyline([(x * mm, y * mm) for x, y in shroud_xy], name='s')
        return sk

    @part.sketch(part.XZ_plane, name='le')
    def le(sk):
        sk.line(sk.point(0 * mm, 0 * mm, name='p0'),
                sk.point(0 * mm, span * mm, name='p1'), name='g')
        return sk

    @part.sketch(part.XZ_plane, name='te')
    def te_rail(sk):
        sk.line(sk.point(te * mm, 0 * mm, name='p0'),
                sk.point(te * mm, span * mm, name='p1'), name='g')
        return sk

    le()
    te_rail()
    part.loft(hub, shroud, guides=['le', 'te'], name='Blade')
    return part


CASE_A_HUB_MM = [(0, 0), (10, 0), (11, 6), (0, 8), (5, 5), (4, 1)]
CASE_A_SHROUD_MM = [(0, 0), (10, 0), (12, 3), (7, 1), (12, 12), (5, 9)]
CASE_A_STATION_MSG = (
    "'Blade': station 1 of the two-guide loft crosses itself "
    "(edges 2 and 4); a two-guide loft must not self-intersect "
    "(issue #3332)."
)

# Concave L, and the same L mirrored across x=5 then reindexed so
# vertices 0 and 1 stay the chord ends (straight parallel rails).
L_HUB_MM = [(0, 0), (10, 0), (10, 3), (3, 3), (3, 10), (0, 10)]
L_MIRROR_SHROUD_MM = [(0, 0), (10, 0), (10, 10), (7, 10), (7, 3), (0, 3)]
L_MIRROR_STATION_MSG = (
    "'Blade': station 2 of the two-guide loft crosses itself "
    "(edges 2 and 4); a two-guide loft must not self-intersect "
    "(issue #3332)."
)

CHORD_MIRROR_SHROUD_MM = [(x, -y) for x, y in L_HUB_MM]
CHORD_MIRROR_STATION_MSG = (
    "'Blade': station 2 of the two-guide loft crosses itself "
    "(edges 1 and 3); a two-guide loft must not self-intersect "
    "(issue #3332)."
)


def test_case_a_concave_blend_stations_are_refused():
    """QA2 Case A. Station 1, edges (2, 4) cross. Built at fde733a6."""
    part = _two_poly_loft('caseA', CASE_A_HUB_MM, CASE_A_SHROUD_MM)
    with pytest.raises(FeatureBuildError) as caught:
        FeatureEvaluator(part).evaluate()
    assert str(caught.value) == CASE_A_STATION_MSG


def test_l_against_mirrored_l_midspan_is_refused():
    """L hub vs mirrored L shroud. Station 2, edges (2, 4) cross. Built at fde733a6."""
    part = _two_poly_loft('l_mirror', L_HUB_MM, L_MIRROR_SHROUD_MM)
    with pytest.raises(FeatureBuildError) as caught:
        FeatureEvaluator(part).evaluate()
    assert str(caught.value) == L_MIRROR_STATION_MSG


def test_chord_mirrored_l_is_refused_as_self_crossing():
    """L mirrored across the chord. Station 2, edges (1, 3) cross before rail-on-skin."""
    part = _two_poly_loft('chord_mirror', L_HUB_MM, CHORD_MIRROR_SHROUD_MM)
    with pytest.raises(FeatureBuildError) as caught:
        FeatureEvaluator(part).evaluate()
    assert str(caught.value) == CHORD_MIRROR_STATION_MSG


def test_evaluator_refuses_three_sections():
    part = _part('e3sec')
    names = []
    for i, z in enumerate((0.0, 15.0, 30.0)):
        plane = part.offset_plane(part.XY_plane, offset=z * mm, name=f'p{i}')

        def _draw(sk):
            sk.polyline(
                [(0 * mm, 0 * mm), (10 * mm, 0 * mm),
                 (10 * mm, 10 * mm), (0 * mm, 10 * mm)],
                name='s')
            return sk

        part.sketch(plane, name=f's{i}')(_draw)()
        names.append(f's{i}')
    @part.sketch(part.XZ_plane, name='le')
    def le(sk):
        sk.line(sk.point(0 * mm, 0 * mm, name='p0'),
                sk.point(0 * mm, 30 * mm, name='p1'), name='g')
        return sk

    @part.sketch(part.XZ_plane, name='te')
    def te(sk):
        sk.line(sk.point(10 * mm, 0 * mm, name='p0'),
                sk.point(10 * mm, 30 * mm, name='p1'), name='g')
        return sk

    le()
    te()
    part._register_feature(FeatureNode(
        name='Blade', kind='loft',
        params={'sketches': names, 'guides': ['le', 'te']},
    ))
    with pytest.raises(FeatureBuildError) as caught:
        FeatureEvaluator(part).evaluate()
    assert str(caught.value) == (
        "'Blade': a loft with 2 guides needs two sections, got 3."
    )


@pytest.mark.parametrize('key,value', [
    ('smooth', True),
    ('continuity', 'C2'),
    ('max_degree', 6),
    ('parametrisation', 'iso'),
])
def test_evaluator_refuses_two_guide_options(key, value):
    part = _blade_part(f'opt_{key}')
    part._feature_index['Blade'].params[key] = value
    with pytest.raises(FeatureBuildError) as caught:
        FeatureEvaluator(part).evaluate()
    assert str(caught.value) == (
        "'Blade': a loft with 2 guides is ruled and C0; unset smooth, "
        "continuity, max_degree, and parametrisation (issue #3332)."
    )


def _assert_le_off_the_solid(part):
    with pytest.raises(FeatureBuildError) as caught:
        FeatureEvaluator(part).evaluate()
    assert str(caught.value).startswith(
        "'Blade': guide 'le' is off the solid (max distance ")
    assert str(caught.value).endswith(' mm, limit 1e-3 mm).')


@pytest.mark.parametrize('le_xz', [
    [(0, 0), (-6, 12), (0, 30)],
    [(0, 0), (6, 12), (0, 30)],
], ids=['outward', 'inward'])
def test_rail_postcheck_names_an_off_station_guide(monkeypatch, le_xz):
    """Uniform k/10 (no vertex union) still names the off-skin knee."""
    monkeypatch.setattr(FeatureEvaluator, '_LOFT_UNION_RAIL_VERTICES', False)
    monkeypatch.setattr(FeatureEvaluator, '_LOFT_DENSIFY_CURVED_GUIDES', False)
    part, hub, shroud = _square_span_part(
        'post', le_xz, [(10, 0), (10, 30)])
    part._register_feature(FeatureNode(
        name='Blade', kind='loft',
        params={'sketches': ['hub', 'shroud'], 'guides': ['le', 'te']},
    ))
    _assert_le_off_the_solid(part)


def test_rail_postcheck_names_an_inward_arc_without_densify(monkeypatch):
    """Face-interior oracle read 0 on this inward arc; edges refuse."""
    monkeypatch.setattr(FeatureEvaluator, '_LOFT_DENSIFY_CURVED_GUIDES', False)
    _assert_le_off_the_solid(_arc_le_square_part('arc_nodens'))


def test_two_lofts_on_one_evaluator_keep_their_own_rails():
    """QA2 A1: a second loft on the same evaluator follows its own rails."""
    part_a, hub_a, shroud_a = _square_span_part(
        'ev_a', [(0, 0), (6, 12), (0, 30)], [(10, 0), (10, 30)],
        register_sections=False)
    part_a.loft(hub_a, shroud_a, guides=['le', 'te'], name='Blade')
    ev = FeatureEvaluator(part_a)
    _compound, shapes = ev.evaluate()
    solid_a = shapes[0]
    assert _oracle_gap_mm(solid_a, (OFF_STATION_LE_MM[1],)) <= 1e-3

    part_b, hub_b, shroud_b = _square_span_part(
        'ev_b', [(0, 0), (-6, 12), (0, 30)], [(10, 0), (10, 30)],
        register_sections=False)
    part_b.loft(hub_b, shroud_b, guides=['le', 'te'], name='Blade')
    ev._part = part_b
    _compound, shapes = ev.evaluate()
    solid_b = shapes[0]
    assert _oracle_gap_mm(solid_b, (OUTWARD_OFF_STATION_LE_MM[1],)) <= 1e-3
    assert _oracle_gap_mm(solid_b, (OFF_STATION_LE_MM[1],)) > 1e-3


def test_guide_cost_bound_at_this_tip():
    """N3: wall + face count at this tip (pr-tier scrapes COST_TIP)."""
    import time

    bits = []
    for name, part in (
            ('arc_square', _arc_le_square_part('cost_arc')),
            ('line_airfoil', _blade_part('cost_line')),
            ('spline_line', _spline_blade_part('cost_spl')),
    ):
        t0 = time.perf_counter()
        _ev, solid = _evaluate(part)
        dt = time.perf_counter() - t0
        faces = _n_faces(solid)
        bits.append(f'{name}={dt:.3f}s/{faces}f')
        assert 1 <= faces <= FeatureEvaluator._LOFT_MAX_STATIONS * 40
    print('COST_TIP ' + ' '.join(bits))


def _n_faces(solid):
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer

    n = 0
    explorer = TopExp_Explorer(solid, TopAbs_FACE)
    while explorer.More():
        n += 1
        explorer.Next()
    return n


GUIDES_TURN_MSG = (
    "'Blade': the guides turn 90° or more between 'hub' and "
    "'shroud'; a two-guide loft needs less (issue #3332)."
)


def _arc_xz_mm(angle_deg, radius=15.0, n=10):
    pts = []
    for k in range(n + 1):
        theta = math.radians(angle_deg) * k / n
        pts.append((radius * (1.0 - math.cos(theta)), radius * math.sin(theta)))
    return pts


def _rect_on_plane(part, name, plane, origin_mm, chord_mm, thick_mm, thick_dir_mm):
    o = (origin_mm[0] / 1000.0, origin_mm[1] / 1000.0, origin_mm[2] / 1000.0)
    chord = (origin_mm[0] / 1000.0, (origin_mm[1] + chord_mm) / 1000.0,
             origin_mm[2] / 1000.0)
    thick = (
        (origin_mm[0] + thick_dir_mm[0]) / 1000.0,
        (origin_mm[1] + thick_dir_mm[1]) / 1000.0,
        (origin_mm[2] + thick_dir_mm[2]) / 1000.0,
    )
    far = (
        thick[0] + chord[0] - o[0],
        thick[1] + chord[1] - o[1],
        thick[2] + chord[2] - o[2],
    )
    uvs = [_uv_on_plane(plane, p) for p in (o, thick, far, chord)]

    @part.sketch(plane, name=name)
    def section(sk, uvs=uvs):
        sk.polyline([(u * mm, v * mm) for u, v in uvs], name='s')
        return sk

    return section


def _turned_rail_part(name, xz_pts, *, thick=4.0, chord=10.0):
    """Hub on XY, shroud ⊥ the rails at the last point, LE/TE in XZ."""
    part = _part(name)
    x0, z0 = xz_pts[0]
    x1, z1 = xz_pts[-1]
    dx, dz = x1 - xz_pts[-2][0], z1 - xz_pts[-2][1]
    length = math.hypot(dx, dz) or 1.0
    end_hat = (dx / length, 0.0, dz / length)
    # Thickness in the shroud plane: end tangent × chord (+Y).
    thick_dir = (end_hat[2] * thick, 0.0, -end_hat[0] * thick)
    hub_plane = part.XY_plane
    shroud_plane = part.plane_through_points(
        (x1 * mm, 0.0 * mm, z1 * mm),
        (x1 * mm, chord * mm, z1 * mm),
        ((x1 + thick_dir[0]) * mm, thick_dir[1] * mm,
         (z1 + thick_dir[2]) * mm),
        name='shroud_pl',
    )
    hub = _rect_on_plane(
        part, 'hub', hub_plane, (x0, 0.0, z0), chord, thick, (thick, 0.0, 0.0))
    shroud = _rect_on_plane(
        part, 'shroud', shroud_plane, (x1, 0.0, z1), chord, thick, thick_dir)

    def _draw_rail(sk, pts):
        sk.polyline([(x * mm, z * mm) for x, z in pts], name='g')
        return sk

    @part.sketch(part.XZ_plane, name='le')
    def le(sk, pts=xz_pts):
        return _draw_rail(sk, pts)

    te_plane = part.offset_plane(part.XZ_plane, offset=chord * mm)

    @part.sketch(te_plane, name='te')
    def te(sk, pts=xz_pts):
        return _draw_rail(sk, pts)

    le()
    te()
    part.loft(hub, shroud, guides=['le', 'te'], name='Blade')
    return part


def test_elbow120_refuses_guides_that_turn_90_deg_or_more():
    part = _turned_rail_part(
        'elbow120',
        [(0.0, 0.0), (0.0, 15.0), (15.0 * (3 ** 0.5) / 2.0, 7.5)])
    with pytest.raises(FeatureBuildError) as caught:
        FeatureEvaluator(part).evaluate()
    assert str(caught.value) == GUIDES_TURN_MSG


def _turned_rail_registered(name, xz_pts, *, thick=6.0, chord=10.0):
    """Same rails as ``_turned_rail_part``, registered so evaluate sees them."""
    part = _part(name)
    x0, z0 = xz_pts[0]
    x1, z1 = xz_pts[-1]
    dx, dz = x1 - xz_pts[-2][0], z1 - xz_pts[-2][1]
    length = math.hypot(dx, dz) or 1.0
    end_hat = (dx / length, 0.0, dz / length)
    thick_dir = (end_hat[2] * thick, 0.0, -end_hat[0] * thick)
    hub_plane = part.XY_plane
    shroud_plane = part.plane_through_points(
        (x1 * mm, 0.0 * mm, z1 * mm),
        (x1 * mm, chord * mm, z1 * mm),
        ((x1 + thick_dir[0]) * mm, thick_dir[1] * mm,
         (z1 + thick_dir[2]) * mm),
        name='shroud_pl',
    )
    _rect_on_plane(
        part, 'hub', hub_plane, (x0, 0.0, z0), chord, thick, (thick, 0.0, 0.0))()
    _rect_on_plane(
        part, 'shroud', shroud_plane, (x1, 0.0, z1), chord, thick, thick_dir)()

    def _draw_rail(sk, pts):
        sk.polyline([(x * mm, z * mm) for x, z in pts], name='g')
        return sk

    @part.sketch(part.XZ_plane, name='le')
    def le(sk, pts=xz_pts):
        return _draw_rail(sk, pts)

    te_plane = part.offset_plane(part.XZ_plane, offset=chord * mm)

    @part.sketch(te_plane, name='te')
    def te(sk, pts=xz_pts):
        return _draw_rail(sk, pts)

    le()
    te()
    part._register_feature(FeatureNode(
        name='Blade', kind='loft',
        params={'sketches': ['hub', 'shroud'], 'guides': ['le', 'te']},
    ))
    return part


def test_elbow150_refuses_guides_that_turn_90_deg_or_more():
    part = _turned_rail_registered('elbow150', _arc_xz_mm(150.0), thick=6.0)
    with pytest.raises(FeatureBuildError) as caught:
        FeatureEvaluator(part).evaluate()
    assert str(caught.value) == GUIDES_TURN_MSG


def test_ubend180_refuses_guides_that_turn_90_deg_or_more():
    part = _turned_rail_registered('ubend180', _arc_xz_mm(180.0), thick=6.0)
    with pytest.raises(FeatureBuildError) as caught:
        FeatureEvaluator(part).evaluate()
    assert str(caught.value) == GUIDES_TURN_MSG


def _vertex_mm(solid):
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_VERTEX
    from OCC.Core.TopExp import TopExp_Explorer

    points = []
    verts = TopExp_Explorer(solid, TopAbs_VERTEX)
    while verts.More():
        pnt = BRep_Tool.Pnt(verts.Current())
        points.append((float(pnt.X()), float(pnt.Y()), float(pnt.Z())))
        verts.Next()
    faces = []
    exp = TopExp_Explorer(solid, TopAbs_FACE)
    while exp.More():
        face_pts = []
        ve = TopExp_Explorer(exp.Current(), TopAbs_VERTEX)
        while ve.More():
            pnt = BRep_Tool.Pnt(ve.Current())
            face_pts.append((float(pnt.X()), float(pnt.Y()), float(pnt.Z())))
            ve.Next()
        faces.append(face_pts)
        exp.Next()
    return points, faces


def _station_z_mm(span=30.0, n_int=None):
    if n_int is None:
        n_int = FeatureEvaluator._LOFT_MULTI_GUIDE_STATIONS
    return [span * i / (n_int + 1) for i in range(n_int + 2)]


def _vertices_on_station_planes(solid, span=30.0, atol=1e-9):
    points, _faces = _vertex_mm(solid)
    allowed = _station_z_mm(span)
    for point in points:
        assert min(abs(point[2] - z) for z in allowed) <= atol, point
    return points


def test_station_normals_are_thickness_invariant():
    """KR-A S1: slab area / thickness is constant on the built solid."""
    chords = []
    for thick in (1.0, 5.0, 10.0):
        part, _hu, _tu = _twist_part(
            f'thick{int(thick)}', 90.0, 40.0, thick=thick)
        _ev, solid = _evaluate(part)
        assert _valid(solid) is True
        assert _volume(solid) > 0.0
        area = _midspan_area_mm2(solid, (15.0, 0.0, 0.0), (1.0, 0.0, 0.0))
        chords.append(area / thick)
    for other in chords[1:]:
        assert other == pytest.approx(chords[0], rel=1e-9)


def test_parallel_rails_keep_station_planes_parallel_to_ends():
    """Unequal 10×4 shroud: stations stay z = k·7.5 from the solid."""
    part, hub, shroud = _square_span_part(
        'par', [(0, 0), (0, 30)], [(10, 0), (10, 30)],
        shroud_size=4.0, register_sections=False)
    part.loft(hub, shroud, guides=['le', 'te'], name='Box')
    _ev, solid = _evaluate(part)
    assert _valid(solid) is True
    assert _volume(solid) > 0.0
    assert _n_faces(solid) > 0
    _vertices_on_station_planes(solid)


def test_centroid_span_tilts_the_twist_area(monkeypatch):
    """KR-A B2: centroid span fails the 90→40 area pin; 10×4 head passes.

    Parallel XY sections stay on z = k·7.5 even under a tilted frame
    (the interpolated polygons remain in the end planes). The
    centroid bug is visible on the twist, where thickness moves the
    centroid off the rail normal.
    """
    def _centroid_span(
            self, node, hub_plane, shroud_plane, guides, guide_names,
            hub_name, shroud_name, h0, h1, s0, s1):
        return self._vec_unit((0.870, 0.470, -0.152)), self._vec_unit(
            (0.870, 0.470, -0.152))

    monkeypatch.setattr(
        FeatureEvaluator, '_guided_end_plane_normals', _centroid_span)
    part, _hu, _tu = _twist_part('cent_twist', 90.0, 40.0)
    _ev, solid = _evaluate(part)
    area = _midspan_area_mm2(solid, (15.0, 0.0, 0.0), (1.0, 0.0, 0.0))
    expected = _expected_rect_area(90.0, 40.0)
    assert area != pytest.approx(expected, rel=0.01)


def test_dogleg_rails_keep_stations_parallel_to_ends():
    """KR-A S3: keep the blend; a dog-leg shears vs the rail tangents."""
    part, hub, shroud = _square_span_part(
        'dog', [(0, 0), (5, 15), (0, 30)], [(10, 0), (15, 15), (10, 30)],
        shroud_size=4.0, register_sections=False)
    part.loft(hub, shroud, guides=['le', 'te'], name='Box')
    _ev, solid = _evaluate(part)
    assert _valid(solid) is True
    assert _volume(solid) > 0.0
    _vertices_on_station_planes(solid)


def test_twist70_step_round_trip(tmp_path):
    part, _hu, _tu = _twist_part('twist70_rt', 70.0, 45.0)
    _ev, solid = _evaluate(part)
    live = _volume(solid)
    path = tmp_path / 'twist70.step'
    written = export_step(part, path)
    assert written.success, written.errors
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_Reader
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.BRepCheck import BRepCheck_Analyzer

    reader = STEPControl_Reader()
    status = reader.ReadFile(str(path))
    assert int(status) == int(IFSelect_RetDone)
    assert reader.TransferRoots() > 0
    shape = reader.OneShape()
    assert BRepCheck_Analyzer(shape).IsValid()
    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    exported = abs(float(props.Mass()))
    assert exported == pytest.approx(live, rel=1e-6)


def _authored_yz_rect_mm(x_mm, chord, thick, elev_deg):
    rad = math.radians(elev_deg)
    c, s = math.cos(rad), math.sin(rad)
    n = (-s * thick, c * thick)
    te = (chord * c, chord * s)
    return [(x_mm, y, z) for y, z in (
        (0.0, 0.0), n, (te[0] + n[0], te[1] + n[1]), te)]


def _face_matches_polygon(face_pts, expected, tol=1e-6):
    if len(face_pts) < len(expected):
        return False
    for want in expected:
        if min(math.dist(want, got) for got in face_pts) > tol:
            return False
    return True


def _newell_area_mm2(pts):
    nx = ny = nz = 0.0
    for a, b in zip(pts, pts[1:] + pts[:1]):
        nx += (a[1] - b[1]) * (a[2] + b[2])
        ny += (a[2] - b[2]) * (a[0] + b[0])
        nz += (a[0] - b[0]) * (a[1] + b[1])
    return 0.5 * math.sqrt(nx * nx + ny * ny + nz * nz)


def test_cap_faces_are_the_authored_polygons():
    part, _hu, _tu = _twist_part('caps', 90.0, 40.0)
    _ev, solid = _evaluate(part)
    _points, faces = _vertex_mm(solid)
    hub = _authored_yz_rect_mm(0.0, 40.0, 5.0, 90.0)
    shroud = _authored_yz_rect_mm(30.0, 40.0, 5.0, 40.0)
    assert any(_face_matches_polygon(face, hub) for face in faces)
    assert any(_face_matches_polygon(face, shroud) for face in faces)
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer

    hub_area = _newell_area_mm2(hub)
    shroud_area = _newell_area_mm2(shroud)
    exp = TopExp_Explorer(solid, TopAbs_FACE)
    saw = False
    idx = 0
    while exp.More():
        props = GProp_GProps()
        brepgprop.SurfaceProperties(exp.Current(), props)
        area = abs(float(props.Mass()))
        face_pts = faces[idx]
        if _face_matches_polygon(face_pts, hub):
            assert area == pytest.approx(hub_area, rel=1e-9)
            saw = True
        if _face_matches_polygon(face_pts, shroud):
            assert area == pytest.approx(shroud_area, rel=1e-9)
            saw = True
        idx += 1
        exp.Next()
    assert saw


def _three_point_le_arc_angles():
    """Centre (-15.75, 15), r=21.75 through (0,0), (6,15), (0,30)."""
    start = math.degrees(math.atan2(-15.0, 15.75))
    sweep = math.degrees(2.0 * math.atan2(15.0, 15.75))
    return start, sweep


ARC_LE_ORACLE_MM = ((0.0, 0.0, 0.0), (6.0, 0.0, 15.0), (0.0, 0.0, 30.0))
OFF_STATION_LE_MM = ((0.0, 0.0, 0.0), (6.0, 0.0, 12.0), (0.0, 0.0, 30.0))
OUTWARD_OFF_STATION_LE_MM = ((0.0, 0.0, 0.0), (-6.0, 0.0, 12.0), (0.0, 0.0, 30.0))
OFF_STATION_TE_MM = ((10.0, 0.0, 0.0), (10.0, 0.0, 30.0))
ARC_TE_ORACLE_MM = ((40.0, 0.0, 0.0), (40.0, 0.0, 30.0))
SPLINE_TE_ORACLE_MM = ((40.0, 0.0, 0.0), (40.0, 0.0, 30.0))


def _arc_le_square_part(name='arc_eval', *, size=40.0, span=30.0):
    """Issue #3332 3-point-arc LE (0,0,0)-(6,0,15)-(0,0,30) on XZ."""
    part = _part(name)
    start, sweep = _three_point_le_arc_angles()

    @part.sketch(part.XY_plane, name='hub')
    def hub(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (size * mm, 0 * mm),
             (size * mm, size * mm), (0 * mm, size * mm)], name='s')
        return sk

    top = part.offset_plane(part.XY_plane, offset=span * mm)

    @part.sketch(top, name='shroud')
    def shroud(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (size * mm, 0 * mm),
             (size * mm, size * mm), (0 * mm, size * mm)], name='s')
        return sk

    @part.sketch(part.XZ_plane, name='le')
    def le(sk):
        sk.arc(sk.point(-15.75 * mm, 15 * mm, name='c'), radius=21.75 * mm,
               start_angle=start * degree, sweep_angle=sweep * degree, name='g')
        return sk

    @part.sketch(part.XZ_plane, name='te')
    def te(sk):
        sk.line(sk.point(size * mm, 0 * mm, name='p0'),
                sk.point(size * mm, span * mm, name='p1'), name='g')
        return sk

    le()
    te()
    part.loft(hub, shroud, guides=['le', 'te'], name='Blade')
    return part


def _assert_solid_on_rails(solid, le_pts, te_pts, *, n=21):
    assert _valid(solid) is True
    assert _n_solids(solid) == 1
    vol = _volume(solid)
    assert vol > 0.0
    faces = _n_faces(solid)
    assert faces > 0
    le_samples = list(le_pts) + _polyline_samples_mm(le_pts, n)
    te_samples = list(te_pts) + _polyline_samples_mm(te_pts, n)
    assert _oracle_gap_mm(solid, le_samples) <= 1e-3
    assert _oracle_gap_mm(solid, te_samples) <= 1e-3
    return vol, faces


def _three_point_arc_samples_mm(n=41):
    """True circular LE (0,0,0)-(6,0,15)-(0,0,30), not the chord polyline."""
    cx, cz, r = -15.75, 15.0, 21.75
    a0 = math.atan2(-15.0, 15.75)
    a1 = math.atan2(15.0, 15.75)
    samples = []
    for i in range(n):
        ang = a0 + (a1 - a0) * i / (n - 1)
        samples.append((cx + r * math.cos(ang), 0.0, cz + r * math.sin(ang)))
    samples.extend(ARC_LE_ORACLE_MM)
    return samples


def test_evaluator_builds_an_arc_guide():
    part = _arc_le_square_part()
    _ev, solid = _evaluate(part)
    assert _valid(solid) is True
    assert _n_solids(solid) == 1
    vol = _volume(solid)
    faces = _n_faces(solid)
    assert vol > 1.0
    assert faces >= 6
    assert _oracle_gap_mm(solid, _three_point_arc_samples_mm()) <= 1e-3
    assert _oracle_gap_mm(solid, ARC_LE_ORACLE_MM) <= 1e-3
    assert _oracle_gap_mm(solid, _polyline_samples_mm(ARC_TE_ORACLE_MM, 21)) <= 1e-3


def _xz_arc_angles(p0, p1, p2):
    """Centre, radius, start deg, sweep deg of the circle through three XZ points."""
    (ax, az), (bx, bz), (cx, cz) = p0, p1, p2
    d = 2.0 * (ax * (bz - cz) + bx * (cz - az) + cx * (az - bz))
    ux = ((ax * ax + az * az) * (bz - cz)
          + (bx * bx + bz * bz) * (cz - az)
          + (cx * cx + cz * cz) * (az - bz)) / d
    uz = ((ax * ax + az * az) * (cx - bx)
          + (bx * bx + bz * bz) * (ax - cx)
          + (cx * cx + cz * cz) * (bx - ax)) / d
    r = math.hypot(ax - ux, az - uz)
    a0 = math.degrees(math.atan2(az - uz, ax - ux))
    a1 = math.degrees(math.atan2(bz - uz, bx - ux))
    a2 = math.degrees(math.atan2(cz - uz, cx - ux))
    sweep = a2 - a0
    while sweep <= -180.0:
        sweep += 360.0
    while sweep > 180.0:
        sweep -= 360.0
    mid = (a1 - a0)
    while mid <= -180.0:
        mid += 360.0
    while mid > 180.0:
        mid -= 360.0
    if (sweep > 0.0) != (mid > 0.0):
        sweep = sweep - 360.0 if sweep > 0.0 else sweep + 360.0
    return ux, uz, r, a0, sweep


def _xz_arc_samples_mm(p0, p1, p2, n=41):
    ux, uz, r, a0, sweep = _xz_arc_angles(p0, p1, p2)
    samples = []
    for i in range(n):
        ang = math.radians(a0 + sweep * i / (n - 1))
        samples.append((ux + r * math.cos(ang), 0.0, uz + r * math.sin(ang)))
    samples.extend((
        (p0[0], 0.0, p0[1]), (p1[0], 0.0, p1[1]), (p2[0], 0.0, p2[1]),
    ))
    return samples


def _draw_xz_arc(sk, p0, p1, p2, tag='c'):
    ux, uz, r, start, sweep = _xz_arc_angles(p0, p1, p2)
    sk.arc(sk.point(ux * mm, uz * mm, name=tag), radius=r * mm,
           start_angle=start * degree, sweep_angle=sweep * degree, name='g')
    return sk


def _wide_arc_le_square_part(name='wide_arc', *, size=40.0, span=30.0):
    """KR-A 153° LE (0,0)-(12,15)-(0,30). Cap 128 false-refused this."""
    part = _part(name)

    @part.sketch(part.XY_plane, name='hub')
    def hub(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (size * mm, 0 * mm),
             (size * mm, size * mm), (0 * mm, size * mm)], name='s')
        return sk

    top = part.offset_plane(part.XY_plane, offset=span * mm)

    @part.sketch(top, name='shroud')
    def shroud(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (size * mm, 0 * mm),
             (size * mm, size * mm), (0 * mm, size * mm)], name='s')
        return sk

    @part.sketch(part.XZ_plane, name='le')
    def le(sk):
        return _draw_xz_arc(sk, (0.0, 0.0), (12.0, 15.0), (0.0, span))

    @part.sketch(part.XZ_plane, name='te')
    def te(sk):
        sk.line(sk.point(size * mm, 0 * mm, name='p0'),
                sk.point(size * mm, span * mm, name='p1'), name='g')
        return sk

    le()
    te()
    part.loft(hub, shroud, guides=['le', 'te'], name='Blade')
    return part


WIDE_ARC_LE_XZ = ((0.0, 0.0), (12.0, 15.0), (0.0, 30.0))
TWO_ARC_LE_XZ = ((0.0, 0.0), (8.0, 10.0), (0.0, 30.0))
TWO_ARC_TE_XZ = ((40.0, 0.0), (33.0, 25.0), (40.0, 30.0))


def _two_bulge_arc_part(name='two_arc', *, size=40.0, span=30.0):
    """KR-A LE bulge 8 at z=10 plus TE bulge −7 at z=25."""
    part = _part(name)

    @part.sketch(part.XY_plane, name='hub')
    def hub(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (size * mm, 0 * mm),
             (size * mm, size * mm), (0 * mm, size * mm)], name='s')
        return sk

    top = part.offset_plane(part.XY_plane, offset=span * mm)

    @part.sketch(top, name='shroud')
    def shroud(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (size * mm, 0 * mm),
             (size * mm, size * mm), (0 * mm, size * mm)], name='s')
        return sk

    @part.sketch(part.XZ_plane, name='le')
    def le(sk):
        return _draw_xz_arc(sk, TWO_ARC_LE_XZ[0], TWO_ARC_LE_XZ[1],
                            TWO_ARC_LE_XZ[2], tag='lc')

    @part.sketch(part.XZ_plane, name='te')
    def te(sk):
        return _draw_xz_arc(sk, TWO_ARC_TE_XZ[0], TWO_ARC_TE_XZ[1],
                            TWO_ARC_TE_XZ[2], tag='tc')

    le()
    te()
    part.loft(hub, shroud, guides=['le', 'te'], name='Blade')
    return part


def test_wide_arc_keeps_margin_under_the_station_cap():
    part = _wide_arc_le_square_part()
    ev, solid = _evaluate(part)
    gap = _oracle_gap_mm(solid, _xz_arc_samples_mm(*WIDE_ARC_LE_XZ))
    assert ev._loft_stations_truncated is False
    assert _valid(solid) is True
    assert _n_solids(solid) == 1
    assert _volume(solid) > 1.0
    assert gap <= 1e-3


def test_two_bulge_arcs_keep_margin_under_the_station_cap():
    part = _two_bulge_arc_part()
    ev, solid = _evaluate(part)
    le_gap = _oracle_gap_mm(solid, _xz_arc_samples_mm(*TWO_ARC_LE_XZ))
    te_gap = _oracle_gap_mm(solid, _xz_arc_samples_mm(*TWO_ARC_TE_XZ))
    assert ev._loft_stations_truncated is False
    assert _valid(solid) is True
    assert _n_solids(solid) == 1
    assert _volume(solid) > 1.0
    assert le_gap <= 1e-3
    assert te_gap <= 1e-3


def test_truncated_densify_names_the_station_cap(monkeypatch):
    monkeypatch.setattr(FeatureEvaluator, '_LOFT_MAX_STATIONS', 128)
    with pytest.raises(FeatureBuildError) as caught:
        FeatureEvaluator(_wide_arc_le_square_part('cap128')).evaluate()
    text = str(caught.value)
    assert text.startswith(
        "'Blade': guide 'le' is off the solid (max distance ")
    assert 'station cap 128' in text
    assert 'truncated the densify' in text


@pytest.mark.parametrize('le_xz,oracle', [
    ([(0, 0), (6, 12), (0, 30)], OFF_STATION_LE_MM),
    ([(0, 0), (-6, 12), (0, 30)], OUTWARD_OFF_STATION_LE_MM),
], ids=['inward', 'outward'])
def test_evaluator_builds_an_off_station_knee(le_xz, oracle):
    part, hub, shroud = _square_span_part(
        'knee_eval', le_xz, [(10, 0), (10, 30)],
        register_sections=False)
    part.loft(hub, shroud, guides=['le', 'te'], name='Blade')
    _ev, solid = _evaluate(part)
    vol, faces = _assert_solid_on_rails(
        solid, oracle, OFF_STATION_TE_MM)
    assert _oracle_gap_mm(solid, (oracle[1],)) <= 1e-3
    assert vol > 1.0
    assert faces >= 6


def _blade_off_station_part(name='blade_z12'):
    """QA2 / #3332: LE knee at z=12 (off the k/10 stations)."""
    part = _part(name)
    hub_pts = _naca_like(CHORD_MM, HUB_THICK_MM)
    shroud_pts = _naca_like(CHORD_MM, SHROUD_THICK_MM)

    @part.sketch(part.XY_plane, name='hub')
    def hub(sk):
        return _poly(sk, hub_pts, 'hub_s')

    top = part.offset_plane(part.XY_plane, offset=SPAN_MM * mm)

    @part.sketch(top, name='shroud')
    def shroud(sk):
        return _poly(sk, shroud_pts, 'shroud_s')

    @part.sketch(part.YZ_plane, name='le')
    def le(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (6 * mm, 12 * mm), (0 * mm, SPAN_MM * mm)],
            name='le_rail')
        return sk

    te_plane = part.offset_plane(part.YZ_plane, offset=CHORD_MM * mm)

    @part.sketch(te_plane, name='te')
    def te(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (-4 * mm, 15 * mm),
             (0 * mm, SPAN_MM * mm)],
            name='te_rail')
        return sk

    le()
    te()
    part.loft(hub, shroud, guides=['le', 'te'], name='Blade')
    return part


BLADE_OFF_LE_MM = ((0.0, 0.0, 0.0), (0.0, 6.0, 12.0), (0.0, 0.0, 30.0))


def test_asymmetric_knee_at_z12_builds_on_the_rail():
    part = _blade_off_station_part()
    _ev, solid = _evaluate(part)
    vol, faces = _assert_solid_on_rails(
        solid, BLADE_OFF_LE_MM, TE_ORACLE_MM)
    assert _oracle_gap_mm(solid, (BLADE_OFF_LE_MM[1],)) <= 1e-3
    assert vol > 1.0
    assert faces >= 6


def _write_iso_png(path, mesh, *, width=480, height=360):
    """Software isometric of an OCC tessellation (SI metres)."""
    import struct
    import zlib

    pos = mesh.positions
    idx = mesh.indices
    if pos is None or idx is None or len(idx) < 1:
        raise AssertionError('tessellation has no triangles')
    pts = []
    for xyz in pos:
        x, y, z = (float(xyz[0]) * 1000.0, float(xyz[1]) * 1000.0,
                   float(xyz[2]) * 1000.0)
        pts.append((x - y, (x + y) * 0.5 + z, x + y + z))
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    span = max(max_x - min_x, max_y - min_y, 1e-9)
    pad = 24
    scale = (min(width, height) - 2 * pad) / span
    ox = (width - (max_x + min_x) * scale) * 0.5
    oy = (height - (max_y + min_y) * scale) * 0.5
    pixels = bytearray([245, 246, 248] * (width * height))
    zbuf = [float('-inf')] * (width * height)

    def _put(px, py, depth, rgb):
        if px < 0 or py < 0 or px >= width or py >= height:
            return
        slot = (height - 1 - py) * width + px
        if depth >= zbuf[slot]:
            zbuf[slot] = depth
            pixels[slot * 3:slot * 3 + 3] = rgb

    for tri in idx:
        a, b, c = int(tri[0]), int(tri[1]), int(tri[2])
        pa, pb, pc = pts[a], pts[b], pts[c]
        ux, uy = pb[0] - pa[0], pb[1] - pa[1]
        vx, vy = pc[0] - pa[0], pc[1] - pa[1]
        cross = ux * vy - uy * vx
        shade = 70 + int(110 * (0.5 + 0.5 * (1.0 if cross >= 0 else -1.0)))
        rgb = (bytes((shade, shade + 8, shade + 18)))
        xs_i = [int(ox + p[0] * scale) for p in (pa, pb, pc)]
        ys_i = [int(oy + p[1] * scale) for p in (pa, pb, pc)]
        min_i, max_i = min(xs_i), max(xs_i)
        min_j, max_j = min(ys_i), max(ys_i)
        denom = (ys_i[1] - ys_i[2]) * (xs_i[0] - xs_i[2]) + (
            xs_i[2] - xs_i[1]) * (ys_i[0] - ys_i[2])
        if denom == 0:
            continue
        depth = (pa[2] + pb[2] + pc[2]) / 3.0
        for py in range(min_j, max_j + 1):
            for px in range(min_i, max_i + 1):
                w0 = ((ys_i[1] - ys_i[2]) * (px - xs_i[2]) +
                      (xs_i[2] - xs_i[1]) * (py - ys_i[2])) / denom
                w1 = ((ys_i[2] - ys_i[0]) * (px - xs_i[2]) +
                      (xs_i[0] - xs_i[2]) * (py - ys_i[2])) / denom
                w2 = 1.0 - w0 - w1
                if w0 < -1e-6 or w1 < -1e-6 or w2 < -1e-6:
                    continue
                _put(px, py, depth, rgb)

    raw = b''.join(
        b'\x00' + bytes(pixels[row * width * 3:(row + 1) * width * 3])
        for row in range(height)
    )

    def _chunk(tag, data):
        return (struct.pack('>I', len(data)) + tag + data
                + struct.pack('>I', zlib.crc32(tag + data) & 0xffffffff))

    path.write_bytes(
        b'\x89PNG\r\n\x1a\n'
        + _chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0))
        + _chunk(b'IDAT', zlib.compress(raw, 9))
        + _chunk(b'IEND', b'')
    )


def test_arc_and_off_station_rails_render(tmp_path):
    from kenforma.geometry.step_tessellate import tessellate_shape

    renders = []
    for name, part in (
            ('arc_le', _arc_le_square_part('arc_render')),
            ('off_z12', _blade_off_station_part('off_render'))):
        _ev, solid = _evaluate(part)
        assert _valid(solid) is True
        assert _volume(solid) > 0.0
        assert _n_faces(solid) > 0
        mesh = tessellate_shape(solid)
        out = tmp_path / f'{name}.png'
        _write_iso_png(out, mesh)
        assert out.stat().st_size > 200
        renders.append(out)
    artifact_dir = tmp_path
    for src in renders:
        dest = artifact_dir / src.name
        assert dest.exists()


def test_evaluator_refuses_a_vertex_count_mismatch():
    part = _part('vcount')

    @part.sketch(part.XY_plane, name='hub')
    def hub(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (10 * mm, 0 * mm),
             (10 * mm, 10 * mm), (0 * mm, 10 * mm)], name='s')
        return sk

    top = part.offset_plane(part.XY_plane, offset=10 * mm)

    @part.sketch(top, name='shroud')
    def shroud(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (10 * mm, 0 * mm), (10 * mm, 5 * mm),
             (10 * mm, 10 * mm), (0 * mm, 10 * mm)], name='s')
        return sk

    @part.sketch(part.XZ_plane, name='le')
    def le(sk):
        sk.line(sk.point(0 * mm, 0 * mm, name='p0'),
                sk.point(0 * mm, 10 * mm, name='p1'), name='g')
        return sk

    @part.sketch(part.XZ_plane, name='te')
    def te(sk):
        sk.line(sk.point(10 * mm, 0 * mm, name='p0'),
                sk.point(10 * mm, 10 * mm, name='p1'), name='g')
        return sk

    hub()
    shroud()
    le()
    te()
    part._register_feature(FeatureNode(
        name='Blade', kind='loft',
        params={'sketches': ['hub', 'shroud'], 'guides': ['le', 'te']},
    ))
    with pytest.raises(FeatureBuildError) as caught:
        FeatureEvaluator(part).evaluate()
    assert str(caught.value) == (
        "'Blade': loft guides need matching vertex counts on "
        "'hub' and 'shroud'."
    )


def test_evaluator_refuses_a_spline_section_by_name():
    import numpy as np
    part = _part('spl_eval')
    pts = np.array([(0, 0), (10, 0), (10, 10), (0, 10)]) * mm

    @part.sketch(part.XY_plane, name='hub')
    def hub(sk):
        sk.curve_points(pts, closed=True, name='s')
        return sk

    top = part.offset_plane(part.XY_plane, offset=10 * mm)

    @part.sketch(top, name='shroud')
    def shroud(sk):
        sk.curve_points(pts, closed=True, name='s')
        return sk

    @part.sketch(part.XZ_plane, name='le')
    def le(sk):
        sk.line(sk.point(0 * mm, 0 * mm, name='p0'),
                sk.point(0 * mm, 10 * mm, name='p1'), name='g')
        return sk

    @part.sketch(part.XZ_plane, name='te')
    def te(sk):
        sk.line(sk.point(10 * mm, 0 * mm, name='p0'),
                sk.point(10 * mm, 10 * mm, name='p1'), name='g')
        return sk

    hub()
    shroud()
    le()
    te()
    part._register_feature(FeatureNode(
        name='Blade', kind='loft',
        params={'sketches': ['hub', 'shroud'], 'guides': ['le', 'te']},
    ))
    with pytest.raises(FeatureBuildError) as caught:
        FeatureEvaluator(part).evaluate()
    assert str(caught.value) == (
        "'Blade': a loft with 2 guides needs polygon sections; "
        "section 'hub' is a spline (issue #3332)."
    )


def test_rail_mean_none_has_its_own_sentence():
    ev = FeatureEvaluator.__new__(FeatureEvaluator)
    ev._plane_normal = lambda plane: (0.0, 0.0, 1.0)
    ev._sample_wire_tangent_at_t = lambda wire, t: (1.0, 0.0, 0.0)
    ev._rail_mean_normal = lambda *a, **k: None

    class _N:
        name = 'Blade'

    with pytest.raises(FeatureBuildError) as caught:
        ev._guided_end_plane_normals(
            _N(), None, None, [None, None], ['le', 'te'],
            'hub', 'shroud',
            (0.0, 0.0, 0.0), (10.0, 0.0, 0.0),
            (0.0, 0.0, 10.0), (10.0, 0.0, 10.0),
        )
    assert str(caught.value) == (
        "'Blade': guides 'le' and 'te' run along the chord at a "
        "section, so the section side is undefined."
    )
    assert '90' not in str(caught.value)


CASE_B_FOLD_SNIPPET = (
    "of the two-guide loft folds between stations; a "
    "two-guide loft must not self-intersect (issue #3332)."
)
BETWEEN_STATION_HUB_MM = [(0, 0), (10, 0), (12, 1), (11, 10), (5, 3), (3, 9)]
BETWEEN_STATION_SHROUD_MM = [(0, 0), (10, 0), (3, 5), (5, 9), (7, 11), (0, 9)]
BETWEEN_STATION_MSG = (
    "'Blade': station 3 of the two-guide loft crosses itself "
    "(edges 2 and 4); a two-guide loft must not self-intersect "
    "(issue #3332)."
)
NOCAP_HUB_MM = [(0, 0), (10, 0), (10, 4), (4, -2), (0, 4)]
NOCAP_STATION_MSG = (
    "'Blade': station 0 of the two-guide loft crosses itself "
    "(edges 0 and 2); a two-guide loft must not self-intersect "
    "(issue #3332)."
)
FLIPPED_WINDING_MSG = (
    "'Blade': station 3 of the two-guide loft reverses the hub's "
    "winding; a two-guide loft must not self-intersect "
    "(issue #3332)."
)
COLLAPSED_AREA_PREFIX = (
    "'Blade': station 0 of the two-guide loft has collapsed area; "
    "a two-guide loft must not self-intersect (issue #3332)."
)


def _diamond_on_plane(part, name, plane, origin_mm, chord_mm, thick_dir_mm):
    """Diamond: LE, +half-thickness at mid-chord, TE, −half-thickness."""
    o = (origin_mm[0] / 1000.0, origin_mm[1] / 1000.0, origin_mm[2] / 1000.0)
    chord = (
        origin_mm[0] / 1000.0,
        (origin_mm[1] + chord_mm) / 1000.0,
        origin_mm[2] / 1000.0,
    )
    mid = tuple(0.5 * (a + b) for a, b in zip(o, chord))
    top = (
        mid[0] + thick_dir_mm[0] / 1000.0,
        mid[1] + thick_dir_mm[1] / 1000.0,
        mid[2] + thick_dir_mm[2] / 1000.0,
    )
    bot = (
        mid[0] - thick_dir_mm[0] / 1000.0,
        mid[1] - thick_dir_mm[1] / 1000.0,
        mid[2] - thick_dir_mm[2] / 1000.0,
    )
    uvs = [_uv_on_plane(plane, p) for p in (o, top, chord, bot)]

    @part.sketch(plane, name=name)
    def section(sk, uvs=uvs):
        sk.polyline([(u * mm, v * mm) for u, v in uvs], name='s')
        return sk

    return section


def _case_b_part(name, angle_deg, half_w, *, chord=10.0, seg=15.0,
                 seg0=None, seg1=None):
    """QA2 Case B: diamond section, on-station knee (default station 2)."""
    part = _part(name)
    rad = math.radians(angle_deg)
    first = seg if seg0 is None else seg0
    second = seg if seg1 is None else seg1
    xz_pts = [
        (0.0, 0.0),
        (0.0, first),
        (second * math.sin(rad), first + second * math.cos(rad)),
    ]
    x0, z0 = xz_pts[0]
    x1, z1 = xz_pts[-1]
    dx, dz = x1 - xz_pts[-2][0], z1 - xz_pts[-2][1]
    length = math.hypot(dx, dz) or 1.0
    end_hat = (dx / length, 0.0, dz / length)
    thick_dir = (end_hat[2] * half_w, 0.0, -end_hat[0] * half_w)
    hub_plane = part.XY_plane
    shroud_plane = part.plane_through_points(
        (x1 * mm, 0.0 * mm, z1 * mm),
        (x1 * mm, chord * mm, z1 * mm),
        ((x1 + thick_dir[0]) * mm, thick_dir[1] * mm,
         (z1 + thick_dir[2]) * mm),
        name='shroud_pl',
    )
    _diamond_on_plane(
        part, 'hub', hub_plane, (x0, 0.0, z0), chord, (half_w, 0.0, 0.0))()
    _diamond_on_plane(
        part, 'shroud', shroud_plane, (x1, 0.0, z1), chord, thick_dir)()

    def _draw_rail(sk, pts):
        sk.polyline([(x * mm, z * mm) for x, z in pts], name='g')
        return sk

    @part.sketch(part.XZ_plane, name='le')
    def le(sk, pts=xz_pts):
        return _draw_rail(sk, pts)

    te_plane = part.offset_plane(part.XZ_plane, offset=chord * mm)

    @part.sketch(te_plane, name='te')
    def te(sk, pts=xz_pts):
        return _draw_rail(sk, pts)

    le()
    te()
    part._register_feature(FeatureNode(
        name='Blade', kind='loft',
        params={'sketches': ['hub', 'shroud'], 'guides': ['le', 'te']},
    ))
    return part


def _assert_case_b_fold(part):
    with pytest.raises(FeatureBuildError) as caught:
        FeatureEvaluator(part).evaluate()
    text = str(caught.value)
    assert text.startswith("'Blade': band ")
    assert CASE_B_FOLD_SNIPPET in text
    return text


def test_case_b_80deg_w20_fold_is_refused():
    """QA2 Case B. 80° / w=20: built stations overlap."""
    _assert_case_b_fold(_case_b_part('caseB_w20', 80.0, 20.0))


def test_case_b_80deg_w15_is_refused():
    """Lead 2 6069215683: 80° / w=15 onset is ~13.9 mm; stations overlap."""
    _assert_case_b_fold(_case_b_part('caseB_w15', 80.0, 15.0))


def test_case_b_80deg_w13_is_accepted():
    """Lead 2 6069215683: 80° / w=13 is below the ~13.9 mm onset."""
    part = _case_b_part('caseB_w13', 80.0, 13.0)
    _ev, solid = _evaluate(part)
    assert _valid(solid) is True
    assert _volume(solid) > 0.0


def test_between_station_crossing_is_refused():
    """Edges 2 and 4 cross on station 3 of the 3-station loft."""
    part = _two_poly_loft(
        'btw', BETWEEN_STATION_HUB_MM, BETWEEN_STATION_SHROUD_MM)
    with pytest.raises(FeatureBuildError) as caught:
        FeatureEvaluator(part).evaluate()
    assert str(caught.value) == BETWEEN_STATION_MSG


def test_self_crossing_hub_cap_is_refused_at_station_0():
    """KR-A nocap pin: only the hub-cap sentence kills skipping k=0."""
    part = _two_poly_loft('nocap', NOCAP_HUB_MM, NOCAP_HUB_MM)
    with pytest.raises(FeatureBuildError) as caught:
        FeatureEvaluator(part).evaluate()
    assert str(caught.value) == NOCAP_STATION_MSG


def test_thin_scaled_blade_trips_the_area_floor():
    """KR-A floor0 pin: blade ×1e-3 at 0.01 thickness, station 0."""
    part = _blade_part(
        'thin_e3', scale=1e-3, hub_thick=0.01, shroud_thick=0.01)
    with pytest.raises(FeatureBuildError) as caught:
        FeatureEvaluator(part).evaluate()
    assert str(caught.value) == COLLAPSED_AREA_PREFIX


def test_flipped_winding_has_its_own_sentence():
    """OCC N2: a large opposite-sign area is not 'collapsed area'."""
    ev = FeatureEvaluator.__new__(FeatureEvaluator)
    square = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]

    class _N:
        name = 'Blade'

    with pytest.raises(FeatureBuildError) as caught:
        ev._refuse_crossing_station(_N(), 3, square, hub_sign=-1.0)
    assert str(caught.value) == FLIPPED_WINDING_MSG
    assert 'collapsed' not in str(caught.value)


def test_case_b_45deg_w40_is_refused():
    """Lead 2 6069215683: 45° / w=40 onset is ~33.6 mm; stations overlap."""
    _assert_case_b_fold(_case_b_part('caseB_45_w40', 45.0, 40.0))


def test_case_b_45deg_w30_is_accepted():
    """Lead 2 6069215683: 45° / w=30 is below the ~33.6 mm onset."""
    part = _case_b_part('caseB_45_w30', 45.0, 30.0)
    _ev, solid = _evaluate(part)
    assert _valid(solid) is True
    assert _volume(solid) > 0.0


def test_case_b_80deg_921_w13_is_refused():
    """Lead 2 6069215683: 80° knee at station 3 (9/21), w=13 overlaps."""
    _assert_case_b_fold(
        _case_b_part('caseB_921_w13', 80.0, 13.0, seg0=9.0, seg1=21.0))


def test_case_b_80deg_921_w12_is_accepted():
    """80° 9/21, w=12 builds after the 9-station rail-gap fallback.

    Volume and faces match main's 9-station solid (Lead 2 A1 / Kernel B1).
    """
    part = _case_b_part('caseB_921_w12', 80.0, 12.0, seg0=9.0, seg1=21.0)
    _ev, solid = _evaluate(part)
    assert _valid(solid) is True
    assert _volume(solid) == pytest.approx(3192.881319, rel=1e-4)
    assert _n_faces(solid) == 42


def test_case_b_80deg_w15_brepalgoapi_check_self_intersects(monkeypatch):
    """Test-only BRepAlgoAPI_Check: 80° / w=15 self-intersects."""
    monkeypatch.setattr(FeatureEvaluator, '_SKIN_FOLD_GUARD', False)
    monkeypatch.setattr(FeatureEvaluator, '_SKIN_CROSS_GUARD', False)
    _ev, solid = _evaluate(_case_b_part('chk_w15', 80.0, 15.0))
    assert _valid(solid) is True
    assert _self_intersects(solid) is True


def test_case_b_45deg_w40_brepalgoapi_check_self_intersects(monkeypatch):
    """Test-only BRepAlgoAPI_Check: 45° / w=40 self-intersects."""
    monkeypatch.setattr(FeatureEvaluator, '_SKIN_FOLD_GUARD', False)
    monkeypatch.setattr(FeatureEvaluator, '_SKIN_CROSS_GUARD', False)
    _ev, solid = _evaluate(_case_b_part('chk_w40', 45.0, 40.0))
    assert _valid(solid) is True
    assert _self_intersects(solid) is True


def test_elbow80_thin_rectangle_still_builds():
    """An 80° on-station knee with a 4 mm rectangle is not Case B."""
    rad = math.radians(80.0)
    part = _turned_rail_part(
        'elbow80_thin',
        [(0.0, 0.0), (0.0, 15.0),
         (15.0 * math.sin(rad), 15.0 + 15.0 * math.cos(rad))],
        thick=4.0, chord=10.0)
    _ev, solid = _evaluate(part)
    assert _valid(solid) is True
    assert _volume(solid) > 0.0


def test_arc_88_5_thin_rectangle_still_builds():
    """88.5° arc rebuilds at 9 stations; volume/faces match main."""
    part = _turned_rail_part(
        'arc885', _arc_xz_mm(88.5), thick=4.0, chord=10.0)
    _ev, solid = _evaluate(part)
    assert _valid(solid) is True
    assert _volume(solid) == pytest.approx(805.392291, rel=1e-4)
    assert _n_faces(solid) == 42


def test_skin_fold_guard_off_lets_case_b_build(monkeypatch):
    """Mutant: guard off. Case B w=20 builds (kills _SKIN_FOLD_GUARD)."""
    monkeypatch.setattr(FeatureEvaluator, '_SKIN_FOLD_GUARD', False)
    monkeypatch.setattr(FeatureEvaluator, '_SKIN_CROSS_GUARD', False)
    part = _case_b_part('mut_off', 80.0, 20.0)
    _ev, solid = _evaluate(part)
    assert _valid(solid) is True
    assert _volume(solid) == pytest.approx(5514.289114, rel=1e-4)


def test_band_subsamples_off_still_refuses_on_station_crossing(monkeypatch):
    """Mutant: sub-sampling off. Station 3 still crosses (edges 2, 4)."""
    monkeypatch.setattr(FeatureEvaluator, '_BAND_SUBSAMPLES', 0)
    monkeypatch.setattr(FeatureEvaluator, '_SKIN_CROSS_GUARD', False)
    part = _two_poly_loft(
        'mut_sub', BETWEEN_STATION_HUB_MM, BETWEEN_STATION_SHROUD_MM)
    with pytest.raises(FeatureBuildError) as caught:
        FeatureEvaluator(part).evaluate()
    assert str(caught.value) == BETWEEN_STATION_MSG


# BETWEEN_STATION remapped so the (0.745, 0.775) crossing sits in
# band 2–3 (t ≈ 0.643) of the 3-station loft. Integer stations stay
# simple; `_BAND_SUBSAMPLES=0` therefore builds (Lead 2 A2).
_MID_BAND_T = 0.745 / 0.625
MID_BAND_HUB_MM = BETWEEN_STATION_HUB_MM
MID_BAND_SHROUD_MM = [
    ((1.0 - _MID_BAND_T) * a[0] + _MID_BAND_T * b[0],
     (1.0 - _MID_BAND_T) * a[1] + _MID_BAND_T * b[1])
    for a, b in zip(BETWEEN_STATION_HUB_MM, BETWEEN_STATION_SHROUD_MM)
]
MID_BAND_MSG = (
    "'Blade': band 2-3 of the two-guide loft crosses itself "
    "(edges 2 and 4); a two-guide loft must not self-intersect "
    "(issue #3332)."
)


def test_mid_band_crossing_is_refused():
    """Crossing sits between stations 2 and 3; default sub-samples refuse."""
    part = _two_poly_loft('midband', MID_BAND_HUB_MM, MID_BAND_SHROUD_MM)
    with pytest.raises(FeatureBuildError) as caught:
        FeatureEvaluator(part).evaluate()
    assert str(caught.value) == MID_BAND_MSG


def test_band_subsamples_off_lets_mid_band_crossing_build(monkeypatch):
    """Mutant: sub-sampling off. Mid-band stations stay simple (A2)."""
    monkeypatch.setattr(FeatureEvaluator, '_BAND_SUBSAMPLES', 0)
    monkeypatch.setattr(FeatureEvaluator, '_SKIN_CROSS_GUARD', False)
    part = _two_poly_loft(
        'mut_mid', MID_BAND_HUB_MM, MID_BAND_SHROUD_MM)
    _ev, solid = _evaluate(part)
    assert _valid(solid) is True
    assert _volume(solid) == pytest.approx(1772.667520, rel=1e-3)


def test_skin_fold_sign_flip_refuses_the_blade(monkeypatch):
    """Mutant: sign flip. A healthy blade's stations look overlapping."""
    orig = FeatureEvaluator._section_polygons_intersect

    def _flipped(self, a_pts, b_pts):
        return not orig(self, a_pts, b_pts)

    monkeypatch.setattr(
        FeatureEvaluator, '_section_polygons_intersect', _flipped)
    with pytest.raises(FeatureBuildError) as caught:
        FeatureEvaluator(_blade_part('mut_sign')).evaluate()
    assert 'folds between stations' in str(caught.value)


@pytest.mark.parametrize('scale', (1.0, 1e-3, 1e3))
def test_blade_scale_ladder_still_builds(scale):
    """×1 / ×1e-3 / ×1e3 at authored thickness stay above the floor."""
    part = _blade_part(f'scale_{scale}', scale=scale)
    _ev, solid = _evaluate(part)
    assert _valid(solid) is True
    assert _volume(solid) > 0.0


def test_s_bend_on_station_knees_still_builds():
    """S-bend 3:4:3 rebuilds at 9 stations; volume/faces match main."""
    le = [
        (0.0, 0.0), (4.0, 8.5),
        (0.9877272642119747, 20.65792341866476), (0.0, 30.0),
    ]
    te = [(x + 10.0, z) for x, z in le]
    part, hub, shroud = _square_span_part(
        'sbend', le, te, shroud_size=4.0, register_sections=False)
    part.loft(hub, shroud, guides=['le', 'te'], name='Box')
    _ev, solid = _evaluate(part)
    assert _valid(solid) is True
    assert _volume(solid) == pytest.approx(2082.316392, rel=1e-4)
    assert _n_faces(solid) == 42


from tests.test_loft_t4_phase2 import (
    _airfoil_sides, _two_open_spline_section as _two_spline_section, _xz_poly,
)


def _nose_sides(chord=40.0, thick=3.0, n=7, radius=2.0):
    upper, lower = [(0.0, 0.0)], [(0.0, 0.0)]
    for i in range(1, 5):
        au = math.pi - (math.pi / 2.0) * i / 5.0
        al = math.pi + (math.pi / 2.0) * i / 5.0
        upper.append((radius * (1.0 - math.cos(au)), radius * math.sin(au)))
        lower.append((radius * (1.0 - math.cos(al)), radius * math.sin(al)))
    for i in range(1, n):
        t = i / (n - 1)
        x = chord if i == n - 1 else radius + (chord - radius) * t
        y = 0.0 if i == n - 1 else thick * 4.0 * t * (1.0 - t)
        upper.append((x, y))
        lower.append((x, -y))
    return upper, lower


def _spline_blade_part(name='spl_blade', *, chord=40.0, span=30.0, sides=None,
                       le=None, te=None):
    part = _part(name)
    upper, lower = sides or _airfoil_sides(chord=chord)

    @part.sketch(part.XY_plane, name='hub')
    def hub(sk):
        return _two_spline_section(sk, upper, lower)

    top = part.offset_plane(part.XY_plane, offset=span * mm)

    @part.sketch(top, name='shroud')
    def shroud(sk):
        return _two_spline_section(sk, upper, lower)

    _xz_poly(part, 'le', le or [(0.0, 0.0), (0.0, span)])
    _xz_poly(part, 'te', te or [(chord, 0.0), (chord, span)])
    part.loft(hub, shroud, guides=['le', 'te'], name='Blade')
    return part


def _ring_xy(cx=0.0, n=16, r=10.0):
    return [(cx + r * math.cos(2 * math.pi * i / n),
             r * math.sin(2 * math.pi * i / n)) for i in range(n)]


def _adjacent_band_part(name, *, spline=False):
    r, peak, tip, shift, mid = 10.0, 10.0, 8.0, 4.0 * math.sqrt(3), 8
    hub_xy, sh_xy = _ring_xy(0.0), _ring_xy(shift)

    def _sides(ring):
        return ((ring[:mid + 1], ring[:1] + list(reversed(ring[mid:])))
                if spline else None)

    part = _part(name)

    @part.sketch(part.XY_plane, name='hub')
    def hub(sk):
        return (_two_spline_section(sk, *_sides(hub_xy)) if spline
                else _poly(sk, hub_xy, 's'))

    top = part.offset_plane(part.XY_plane, offset=tip * mm)

    @part.sketch(top, name='shroud')
    def shroud(sk):
        return (_two_spline_section(sk, *_sides(sh_xy)) if spline
                else _poly(sk, sh_xy, 's'))

    _xz_poly(part, 'le', [(r, 0), (r, peak), (r + shift, 6), (r + shift, tip)])
    _xz_poly(part, 'te', [(-r, 0), (-r, peak), (-r + shift, 6), (-r + shift, tip)])
    part.loft(hub, shroud, guides=['le', 'te'], name='Blade')
    return part


def _bop_self_interference_count(solid):
    from OCC.Core.BOPAlgo import BOPAlgo_ArgumentAnalyzer
    an = BOPAlgo_ArgumentAnalyzer()
    (getattr(an, 'SetShape1', None) or an.SetShape)(solid)
    an.SetSelfInterMode(True); an.Perform()
    r = an.GetCheckResult()
    return int(r.Size() if hasattr(r, 'Size') else bool(an.HasFaulty()))


def test_two_guide_spline_loft_has_about_10_faces():
    _ev, solid = _evaluate(_spline_blade_part())
    assert _valid(solid) is True
    assert _n_faces(solid) == 10
    assert _volume(solid) == pytest.approx(4754.118789, rel=1e-4)
    assert _bop_self_interference_count(solid) == 0
    zs = [30.0 * i / 20 for i in range(21)]
    assert _oracle_gap_mm(solid, [(0.0, 0.0, z) for z in zs]) <= 1e-3
    assert _oracle_gap_mm(solid, [(40.0, 0.0, z) for z in zs]) <= 1e-3


@pytest.mark.parametrize('le,oracle', [
    ([(0.0, 0.0), (6.0, 12.0), (0.0, 30.0)], OFF_STATION_LE_MM),
    ([(0.0, 0.0), (-6.0, 12.0), (0.0, 30.0)], OUTWARD_OFF_STATION_LE_MM),
], ids=['inward', 'outward'])
def test_two_spline_off_station_knee_builds_on_the_rail(le, oracle):
    """QA2 A1: `_multi_guide_spline_loft` follows an off-station LE knee."""
    part = _spline_blade_part('spl_knee', le=le)
    _ev, solid = _evaluate(part)
    vol, faces = _assert_solid_on_rails(
        solid, oracle, SPLINE_TE_ORACLE_MM)
    assert _oracle_gap_mm(solid, (oracle[1],)) <= 1e-3
    assert vol > 1.0
    assert faces >= 6


def test_spline_loft_circular_nose_does_not_overshoot_le():
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.TopAbs import TopAbs_VERTEX
    from OCC.Core.TopExp import TopExp_Explorer
    _ev, solid = _evaluate(_spline_blade_part('spl_nose', sides=_nose_sides()))
    xs = []
    exp = TopExp_Explorer(solid, TopAbs_VERTEX)
    while exp.More():
        pnt = BRep_Tool.Pnt(exp.Current())
        if float(pnt.Z()) <= 1.0 and float(pnt.X()) < 6.0:
            xs.append(float(pnt.X()))
        exp.Next()
    assert xs and min(xs) >= -0.05


@pytest.mark.parametrize('spline', [False, True], ids=['polygon', 'spline'])
def test_adjacent_band_evaluate_hits_pinned_sentence(monkeypatch, spline):
    monkeypatch.setattr(FeatureEvaluator, '_LOFT_MULTI_GUIDE_STATIONS', 1)
    monkeypatch.setattr(FeatureEvaluator, '_LOFT_UNION_RAIL_VERTICES', False)
    monkeypatch.setattr(FeatureEvaluator, '_LOFT_DENSIFY_CURVED_GUIDES', False)
    with pytest.raises(FeatureBuildError) as caught:
        FeatureEvaluator(_adjacent_band_part('adj', spline=spline)).evaluate()
    assert str(caught.value) == FeatureEvaluator._skin_self_crossing_message(
        'Blade', 0, 2)

