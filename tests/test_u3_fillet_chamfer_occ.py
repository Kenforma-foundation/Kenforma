"""
tests/test_u3_fillet_chamfer_occ.py
===================================
U3 chamfer modes, fillet chains, and the multi-face refusal, on a solid.

26 tests. Base count for this file: 0. ``tests/test_part_fillet_brep_occ.py``
stays at 22 and is not edited here.
"""

from __future__ import annotations

import math

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required')

from OCC.Core.BRepClass3d import BRepClass3d_SolidClassifier  # noqa: E402
from OCC.Core.TopAbs import TopAbs_IN, TopAbs_OUT  # noqa: E402
from OCC.Core.gp import gp_Pnt  # noqa: E402

from kenforma.export.step import (  # noqa: E402
    FeatureBuildError, FeatureEvaluator, chamfer_reference_face,
)
from kenforma.part import Material, Part  # noqa: E402
from kenforma.runner import KenformaRunner  # noqa: E402
from kenforma.units import UnitSystem, degree, inch, mm  # noqa: E402


BOX_MM = 50.8
HEIGHT_MM = 25.4
EPS_MM = 1e-3  # 1e-6 m, the setback band along a face
PROBE_MM = 1e-5  # into the solid, so a steep plane is not read as IN


def _box():
    part = Part(units=UnitSystem(length=inch, angle=degree),
                name='u3', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='box_sk')
    def box_sk(sk):
        sk.polyline([
            (0 * inch, 0 * inch),
            (2 * inch, 0 * inch),
            (2 * inch, 2 * inch),
            (0 * inch, 2 * inch),
        ])
        return sk

    part.extrude(box_sk, depth=1.0 * inch, name='Box')
    return part


def _volume(shape) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return props.Mass()


def _n_faces(shape) -> int:
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    explorer = TopExp_Explorer(shape, TopAbs_FACE)
    count = 0
    while explorer.More():
        count += 1
        explorer.Next()
    return count


def _evaluate(part):
    shape, _ = FeatureEvaluator(part).evaluate()
    return shape


def _state(shape, x, y, z):
    classifier = BRepClass3d_SolidClassifier(shape, gp_Pnt(x, y, z), 1e-7)
    return classifier.State()


def _inside(shape, x, y, z) -> bool:
    return _state(shape, x, y, z) == TopAbs_IN


def _outside(shape, x, y, z) -> bool:
    return _state(shape, x, y, z) == TopAbs_OUT


def _edge(part, side):
    from kenforma.geometry.rounding_select import edge_index_to_side
    for index in range(4):
        if edge_index_to_side(part, 'Box.top', index) == side:
            return f'Box.top.edge_{index}'
    raise AssertionError(side)


def test_25_five_on_the_top_and_one_down_the_side_builds():
    """40×40×3 mm, distance on the top, distance2 down the side.

    Confirmed on OCCT 7.9.0 and 8.0.1: 4700.0 mm³, 100 mm³ removed.
    """
    part = Part(units=UnitSystem(length=mm, angle=degree),
                name='plate', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='sk')
    def sk_(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (40 * mm, 0 * mm),
            (40 * mm, 40 * mm), (0 * mm, 40 * mm),
        ])
        return sk

    part.extrude(sk_, depth=3.0 * mm, name='Plate')
    part.chamfer('Plate.top.edge_1', distance=5 * mm, distance2=1 * mm,
                 name='Lead')
    shape = _evaluate(part)
    volume = _volume(shape)
    assert volume == pytest.approx(4700.0, abs=1e-6)
    assert 40.0 * 40.0 * 3.0 - volume == pytest.approx(100.0, abs=1e-6)


def test_01_distance_alone_is_the_45_degree_chamfer():
    part = _box()
    part.chamfer(_edge(part, 0), distance=2 * mm, name='Lead')
    shape = _evaluate(part)
    length = BOX_MM
    removed = BOX_MM * BOX_MM * HEIGHT_MM - _volume(shape)
    assert removed == pytest.approx(0.5 * 2.0 * 2.0 * length, rel=1e-7)
    plain = _evaluate(_box())
    assert _n_faces(shape) == _n_faces(plain) + 1


def test_02_distance_distance_setbacks():
    part = _box()
    part.chamfer(_edge(part, 0), distance=2 * mm, distance2=4 * mm, name='Lead')
    shape = _evaluate(part)
    # 2 mm along the top (named), 4 mm down the side. Probe just inside
    # the solid so the long leg is not read as material.
    mid = BOX_MM / 2.0
    removed = BOX_MM * BOX_MM * HEIGHT_MM - _volume(shape)
    assert removed == pytest.approx(0.5 * 2.0 * 4.0 * BOX_MM, rel=1e-7)
    assert _outside(shape, mid, 2.0 - EPS_MM, HEIGHT_MM - PROBE_MM)
    assert _inside(shape, mid, 2.0 + EPS_MM, HEIGHT_MM - PROBE_MM)
    assert _outside(shape, mid, PROBE_MM, HEIGHT_MM - 4.0 + EPS_MM)
    assert _inside(shape, mid, PROBE_MM, HEIGHT_MM - 4.0 - EPS_MM)


def test_03_flip_swaps_the_setbacks():
    part = _box()
    part.chamfer(_edge(part, 0), distance=2 * mm, distance2=4 * mm,
                 flip=True, name='Lead')
    shape = _evaluate(part)
    mid = BOX_MM / 2.0
    removed = BOX_MM * BOX_MM * HEIGHT_MM - _volume(shape)
    assert removed == pytest.approx(0.5 * 4.0 * 2.0 * BOX_MM, rel=1e-7)
    assert _outside(shape, mid, PROBE_MM, HEIGHT_MM - 2.0 + EPS_MM)
    assert _inside(shape, mid, PROBE_MM, HEIGHT_MM - 2.0 - EPS_MM)
    assert _outside(shape, mid, 4.0 - EPS_MM, HEIGHT_MM - PROBE_MM)
    assert _inside(shape, mid, 4.0 + EPS_MM, HEIGHT_MM - PROBE_MM)


def test_04_distance_angle_45_matches_equal_distance():
    equal = _box()
    equal.chamfer(_edge(equal, 0), distance=2 * mm, name='Lead')
    angled = _box()
    angled.chamfer(_edge(angled, 0), distance=2 * mm, angle=45 * degree,
                   name='Lead')
    assert _volume(_evaluate(angled)) == pytest.approx(
        _volume(_evaluate(equal)), rel=1e-7)


def test_05_distance_angle_30_degrees():
    part = _box()
    part.chamfer(_edge(part, 0), distance=2 * mm, angle=30 * degree, name='Lead')
    shape = _evaluate(part)
    other = 2.0 * math.tan(math.radians(30.0))
    mid = BOX_MM / 2.0
    removed = BOX_MM * BOX_MM * HEIGHT_MM - _volume(shape)
    # OCC 7.9 and 8.0.1: 30.00° from +z, 58.658787350 mm³ removed.
    assert removed == pytest.approx(58.658787350, rel=1e-7)
    assert other == pytest.approx(1.154700538, abs=1e-6)
    assert _inside(shape, mid, 2.0 + EPS_MM, HEIGHT_MM - PROBE_MM)
    assert _outside(shape, mid, 2.0 - EPS_MM, HEIGHT_MM - PROBE_MM)
    assert _inside(shape, mid, PROBE_MM, HEIGHT_MM - other - EPS_MM)
    assert _outside(shape, mid, PROBE_MM, HEIGHT_MM - other + EPS_MM)
    normal = _sole_new_plane_normal(shape)
    assert _angle(normal, (0.0, 0.0, 1.0)) == pytest.approx(
        math.radians(30.0), abs=1e-6)


def test_06_flip_measures_the_angle_from_the_other_face():
    part = _box()
    part.chamfer(_edge(part, 0), distance=2 * mm, angle=30 * degree,
                 flip=True, name='Lead')
    shape = _evaluate(part)
    other = 2.0 * math.tan(math.radians(30.0))
    mid = BOX_MM / 2.0
    removed = BOX_MM * BOX_MM * HEIGHT_MM - _volume(shape)
    # Same removed volume as test_05. The outward normal is 30.00° from −y.
    assert removed == pytest.approx(58.658787350, rel=1e-7)
    assert _inside(shape, mid, PROBE_MM, HEIGHT_MM - 2.0 - EPS_MM)
    assert _outside(shape, mid, PROBE_MM, HEIGHT_MM - 2.0 + EPS_MM)
    assert _inside(shape, mid, other + EPS_MM, HEIGHT_MM - PROBE_MM)
    assert _outside(shape, mid, other - EPS_MM, HEIGHT_MM - PROBE_MM)
    normal = _sole_new_plane_normal(shape)
    assert _angle(normal, (0.0, -1.0, 0.0)) == pytest.approx(
        math.radians(30.0), abs=1e-6)


def test_07_whole_face_distance_distance():
    part = _box()
    part.chamfer('Box.top', distance=2 * mm, distance2=4 * mm, name='Lead')
    shape = _evaluate(part)
    mid = BOX_MM / 2.0
    removed = BOX_MM * BOX_MM * HEIGHT_MM - _volume(shape)
    assert removed == pytest.approx(791.466666667, rel=1e-7)
    samples = (
        (mid, 2.0 - EPS_MM, mid, PROBE_MM),
        (2.0 - EPS_MM, mid, PROBE_MM, mid),
        (mid, BOX_MM - 2.0 + EPS_MM, mid, BOX_MM - PROBE_MM),
        (BOX_MM - 2.0 + EPS_MM, mid, BOX_MM - PROBE_MM, mid),
    )
    for top_x, top_y, side_x, side_y in samples:
        assert _outside(shape, top_x, top_y, HEIGHT_MM - PROBE_MM)
        assert _inside(shape, side_x, side_y, HEIGHT_MM - 4.0 - EPS_MM)
        assert _outside(shape, side_x, side_y, HEIGHT_MM - 4.0 + EPS_MM)
    assert _inside(shape, mid, mid, HEIGHT_MM - PROBE_MM)


def test_08_tangent_chain_true_matches_the_three_edges():
    part = _slot()
    seed = _arc_edge(part)
    part.fillet(seed, radius=1 * mm, tangent_chain=True, name='Rim')
    chained = _evaluate(part)
    explicit = _slot()
    edges = _slot_chain(explicit)
    explicit.fillet(edges, radius=1 * mm, tangent_chain=True, name='Rim')
    three = _volume(_evaluate(explicit))
    assert _volume(chained) == pytest.approx(three, rel=1e-7)
    wider = _slot()
    wider.fillet(_slot_chain(wider) + [_closing_edge(wider)],
                 radius=1 * mm, tangent_chain=True, name='Rim')
    assert _volume(_evaluate(wider)) != pytest.approx(three, rel=1e-7)


def test_09_explicit_false_refuses_the_extra_edges():
    part = _slot()
    with pytest.raises(FeatureBuildError) as caught:
        part.fillet(_arc_edge(part), radius=1 * mm, tangent_chain=False,
                    name='Rim')
        _evaluate(part)
    assert caught.value.feature == 'Rim'
    assert caught.value.seed
    assert len(caught.value.extra_edges) == 2


def test_10_omitted_key_matches_the_native_chain():
    native = _slot()
    native.fillet(_arc_edge(native), radius=1 * mm, name='Rim')
    explicit = _slot()
    explicit.fillet(_slot_chain(explicit), radius=1 * mm, tangent_chain=True,
                    name='Rim')
    left, right = _evaluate(native), _evaluate(explicit)
    assert _volume(left) == pytest.approx(_volume(right), rel=1e-7)
    assert _n_faces(left) == _n_faces(right)


def test_11_a_sharp_box_edge_fillets_only_itself():
    omitted = _box()
    omitted.fillet(_edge(omitted, 0), radius=2 * mm, name='Rim')
    explicit = _box()
    explicit.fillet(_edge(explicit, 0), radius=2 * mm, tangent_chain=False,
                    name='Rim')
    assert _volume(_evaluate(omitted)) == pytest.approx(
        _volume(_evaluate(explicit)), rel=1e-7)


def test_12_five_degrees_chains_and_six_and_a_half_does_not():
    from OCC.Core.BRepFilletAPI import BRepFilletAPI_MakeFillet
    for kink, count in ((5.0, 2), (6.5, 1)):
        shape = _evaluate(_kinked(kink))
        edge = _kink_top_edge(shape)
        builder = BRepFilletAPI_MakeFillet(shape)
        builder.Add(1.0, edge)
        builder.Build()
        assert builder.IsDone()
        contour = int(builder.Contour(edge))
        assert int(builder.NbEdges(contour)) == count


def test_13_a_rounded_rectangle_loop():
    from OCC.Core.BRepFilletAPI import BRepFilletAPI_MakeFillet
    host = _rounded_rect()
    shape = _evaluate(host)
    edges = _cap_edges(shape, 5.0)
    seed_occ = _edge_near(edges, 5.0, 0.0, 5.0)
    builder = BRepFilletAPI_MakeFillet(shape)
    builder.Add(1.0, seed_occ)
    builder.Build()
    assert builder.IsDone()
    contour = int(builder.Contour(seed_occ))
    assert int(builder.NbEdges(contour)) == 8
    seed = _ident(edges, seed_occ, 'Plate.top')
    omitted = _rounded_rect()
    omitted.fillet(seed, radius=1 * mm, name='Rim')
    explicit = _rounded_rect()
    explicit.fillet(seed, radius=1 * mm, tangent_chain=True, name='Rim')
    left, right = _evaluate(omitted), _evaluate(explicit)
    assert _volume(left) == pytest.approx(_volume(right), rel=1e-7)
    refused = _rounded_rect()
    with pytest.raises(FeatureBuildError):
        refused.fillet(seed, radius=1 * mm, tangent_chain=False, name='Rim')
        _evaluate(refused)


def test_14_two_radii_on_opposite_edges():
    both = _box()
    edge_a = _edge(both, 0)
    edge_b = _edge(both, 2)
    both.fillet(sets=[(2 * mm, [edge_a]), (4 * mm, [edge_b])], name='Breaks')
    assert both.get_feature('Breaks').name == 'Breaks'
    small = _box()
    small.fillet([edge_a, edge_b], radius=2 * mm, name='Breaks')
    large = _box()
    large.fillet([edge_a, edge_b], radius=4 * mm, name='Breaks')
    mixed = _volume(_evaluate(both))
    assert mixed != pytest.approx(_volume(_evaluate(small)), rel=1e-7)
    assert mixed != pytest.approx(_volume(_evaluate(large)), rel=1e-7)


def test_15_two_radii_on_one_contour_and_a_two_face_chamfer():
    host = _rounded_rect()
    shape = _evaluate(host)
    edges = _cap_edges(shape, 5.0)
    seed = _edge_near(edges, 5.0, 0.0, 5.0)
    tangent = next(edge for edge in edges
                   if not edge.IsSame(seed) and _shares(edge, seed))
    part = _rounded_rect()
    with pytest.raises(FeatureBuildError) as caught:
        part.fillet(sets=[
            (1 * mm, [_ident(edges, seed, 'Plate.top')]),
            (2 * mm, [_ident(edges, tangent, 'Plate.top')]),
        ], name='Rim')
        _evaluate(part)
    assert caught.value.edge_ids
    assert caught.value.values
    assert '1 mm' in str(caught.value) and '2 mm' in str(caught.value)
    again = _slot()
    again.fillet([_arc_edge(again), _arc_edge(again)], radius=1 * mm,
                 tangent_chain=True, name='Rim')
    _evaluate(again)
    host = _box()
    before = host._counters.get('Chamfer', 0)
    with pytest.raises(FeatureBuildError) as chamfer:
        host.chamfer(['Box.top.edge_0', 'Box.front.edge_1'], distance=1 * mm)
    call_line = _call_line(chamfer, 'chamfer(')
    assert str(chamfer.value) == (
        f'Chamfer at line {call_line} names more than one face: '
        f'Box.top, Box.front.')
    assert host._counters.get('Chamfer', 0) == before


def test_16_the_same_edge_in_two_sets():
    part = _box()
    edge = _edge(part, 0)
    with pytest.raises(FeatureBuildError) as caught:
        part.fillet(sets=[(2 * mm, [edge]), (4 * mm, [edge])], name='Rim')
        _evaluate(part)
    assert caught.value.sets == (0, 1)
    assert edge in caught.value.edge_ids


def test_26_equal_radii_on_one_edge_are_refused():
    """Two sets that share an edge are refused when the radii match.

    ``_add_fillet_sets`` raises on a shared contour before ``Build()``.
    The radii are not compared, so equal and unequal sets take the
    same path.
    """
    part = _box()
    edge = _edge(part, 0)
    with pytest.raises(FeatureBuildError) as caught:
        part.fillet(sets=[(2 * mm, [edge]), (2 * mm, [edge])], name='Rim')
        _evaluate(part)
    assert caught.value.sets == (0, 1)
    assert caught.value.edge_ids == (edge, edge)
    assert caught.value.values[0] == caught.value.values[1]
    message = str(caught.value)
    assert message.count('2 mm') == 2
    assert 'on one contour' in message


def test_17_an_arc_and_its_tangent_are_one_contour():
    part = _slot()
    chain = _slot_chain(part)
    with pytest.raises(FeatureBuildError) as caught:
        part.fillet(sets=[
            (1 * mm, [chain[0]]),
            (2 * mm, [chain[1]]),
        ], name='Rim')
        _evaluate(part)
    message = str(caught.value)
    assert caught.value.sets == (0, 1)
    assert 'Slot.top.edge_3' in message
    assert 'Slot.top.edge_3' in caught.value.edge_ids
    assert '1 mm' in message and '2 mm' in message


def test_18_ids_that_name_two_faces_are_refused_before_auto_name():
    host = _box()
    before = host._counters.get('Fillet', 0)
    with pytest.raises(FeatureBuildError) as caught:
        host.fillet(['Box.top.edge_0', 'Box.side_1.edge_0'], radius=2 * mm)
    call_line = _call_line(caught, 'fillet(')
    assert str(caught.value) == (
        f'Fillet at line {call_line} names more than one face: '
        f'Box.top, Box.side_1.')
    assert host._counters.get('Fillet', 0) == before
    cross = _box()
    sets_before = cross._counters.get('Fillet', 0)
    with pytest.raises(FeatureBuildError) as sets_caught:
        cross.fillet(sets=[
            (2 * mm, ['Box.top.edge_0']),
            (4 * mm, ['Box.side_1.edge_0']),
        ])
    sets_line = _call_line(sets_caught, 'fillet(')
    assert str(sets_caught.value) == (
        f'Fillet at line {sets_line} names more than one face: '
        f'Box.top, Box.side_1.')
    assert cross._counters.get('Fillet', 0) == sets_before
    control = _box()
    control.fillet(['Box.top.edge_0', 'Box.top.edge_2'], radius=2 * mm)
    assert control.get_feature('Fillet1').name == 'Fillet1'
    _evaluate(control)


def test_19_one_degree_builds_and_eighty_nine_names_the_setback():
    part = _box()
    part.chamfer(_edge(part, 0), distance=2 * mm, angle=1 * degree, name='Lead')
    shape = _evaluate(part)
    other = 2.0 * math.tan(math.radians(1.0))
    removed = BOX_MM * BOX_MM * HEIGHT_MM - _volume(shape)
    assert other == pytest.approx(0.034910, abs=1e-6)
    assert removed == pytest.approx(1.773434597, rel=1e-7)
    steep = _box()
    with pytest.raises(FeatureBuildError) as caught:
        steep.chamfer(_edge(steep, 0), distance=2 * mm, angle=89 * degree,
                      name='Lead')
        _evaluate(steep)
    assert caught.value.feature == 'Lead'
    assert caught.value.mode == 'distance-angle'
    assert caught.value.values == pytest.approx(
        2.0 * math.tan(math.radians(89.0)), rel=1e-6)


def test_20_whole_face_distance_angle_flip_puts_distance_on_the_sides():
    part = _box()
    part.chamfer('Box.top', distance=2 * mm, angle=30 * degree, flip=True,
                 name='Lead')
    shape = _evaluate(part)
    mid = BOX_MM / 2.0
    other = 2.0 * math.tan(math.radians(30.0))
    removed = BOX_MM * BOX_MM * HEIGHT_MM - _volume(shape)
    # OCC 7.9 and 8.0.1: 231.079593843 mm³ removed. Each flipped face
    # is 30.00° from its side normal.
    assert removed == pytest.approx(231.079593843, rel=1e-7)
    assert _inside(shape, mid, PROBE_MM, HEIGHT_MM - 2.0 - EPS_MM)
    assert _outside(shape, mid, PROBE_MM, HEIGHT_MM - 2.0 + EPS_MM)
    assert _inside(shape, mid, other + EPS_MM, HEIGHT_MM - PROBE_MM)
    assert _outside(shape, mid, other - EPS_MM, HEIGHT_MM - PROBE_MM)
    normal = _new_plane_normal_at(shape, axis=1, end='min')
    assert _angle(normal, (0.0, -1.0, 0.0)) == pytest.approx(
        math.radians(30.0), abs=1e-6)


def test_21_a_face_that_does_not_touch_the_edge_is_refused():
    part = _box()
    shape = _evaluate(part)
    from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer, topexp
    from OCC.Core.TopoDS import topods
    from OCC.Core.TopTools import TopTools_IndexedDataMapOfShapeListOfShape

    edge = topods.Edge(TopExp_Explorer(shape, TopAbs_EDGE).Current())
    ancestors = TopTools_IndexedDataMapOfShapeListOfShape()
    topexp.MapShapesAndAncestors(shape, TopAbs_EDGE, TopAbs_FACE, ancestors)
    touching = []
    for index in range(1, ancestors.Size() + 1):
        key = topods.Edge(ancestors.FindKey(index))
        if not key.IsSame(edge):
            continue
        faces = ancestors.FindFromIndex(index)
        touching = [faces.First(), faces.Last()]
        break
    foreign = None
    walk = TopExp_Explorer(shape, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        if not any(face.IsSame(item) for item in touching):
            foreign = face
            break
        walk.Next()
    assert foreign is not None
    with pytest.raises(FeatureBuildError) as caught:
        chamfer_reference_face(
            shape, edge, [foreign], feature='Lead', edge_id='crafted')
    assert caught.value.feature == 'Lead'
    assert caught.value.edge_ids == ('crafted',)


def test_22_the_five_examples_keep_volume_and_face_count():
    from pathlib import Path
    root = Path(__file__).parent.parent / 'examples'
    runner = KenformaRunner()
    # sae_manifold's mass is the pre-U3 measurement in
    # tests/test_example_sae_manifold_fillet.py. The other four examples
    # have no recorded mass; their calls are unchanged, so two builds
    # of each are the rebuild proof at the same tolerance.
    pinned = {'sae_manifold': 144804.009156}
    for name in ('filleted_block', 'chamfered_block', 'sae_manifold',
                 'castle_dice_tower', 'open_box'):
        source = (root / f'{name}.kenforma').read_text(encoding='utf-8')
        part = runner.run_source(source).part
        first = _evaluate(part)
        second = _evaluate(runner.run_source(source).part)
        assert _volume(first) == pytest.approx(_volume(second), rel=1e-7)
        assert _n_faces(first) == _n_faces(second)
        if name in pinned:
            assert _volume(first) == pytest.approx(pinned[name], rel=1e-7)


def test_23_two_evaluations_keep_the_propagated_names():
    def build():
        part = _box()
        part.fillet('Box.top.edge_0', radius=2 * mm, tangent_chain=True,
                    name='Rim')
        return part
    left, right = build(), build()
    assert left.get_feature('Rim').params == right.get_feature('Rim').params
    assert _volume(_evaluate(left)) == pytest.approx(
        _volume(_evaluate(right)), rel=1e-7)
    left_names = {face.identifier for face in left.named_faces()
                  if face.identifier.endswith('.fillet')}
    right_names = {face.identifier for face in right.named_faces()
                   if face.identifier.endswith('.fillet')}
    assert left_names == right_names
    assert any(name.startswith('Box.top.side_') for name in left_names)


def test_24_whole_face_without_new_keywords_matches():
    fillet = _box()
    fillet.fillet('Box.top', radius=2 * mm, name='Rim')
    again = _box()
    again.fillet('Box.top', radius=2 * mm, name='Rim')
    assert _volume(_evaluate(fillet)) == pytest.approx(
        _volume(_evaluate(again)), rel=1e-7)
    chamfer = _box()
    chamfer.chamfer('Box.top', distance=1 * mm, name='Lead')
    chamfer_again = _box()
    chamfer_again.chamfer('Box.top', distance=1 * mm, name='Lead')
    assert _volume(_evaluate(chamfer)) == pytest.approx(
        _volume(_evaluate(chamfer_again)), rel=1e-7)


def _call_line(caught, needle):
    import linecache
    for entry in reversed(caught.traceback):
        if getattr(entry.path, 'name', '') != 'test_u3_fillet_chamfer_occ.py':
            continue
        for lineno in (entry.lineno, entry.lineno + 1):
            if needle in linecache.getline(str(entry.path), lineno):
                return lineno
    raise AssertionError(needle)


def _cap_edges(shape, z):
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods
    from kenforma.geometry.face import edge_sort_key

    found = []
    explorer = TopExp_Explorer(shape, TopAbs_EDGE)
    while explorer.More():
        edge = topods.Edge(explorer.Current())
        curve = BRepAdaptor_Curve(edge)
        start = curve.Value(curve.FirstParameter())
        end = curve.Value(curve.LastParameter())
        if abs(start.Z() - z) < 1e-4 and abs(end.Z() - z) < 1e-4:
            if not any(edge.IsSame(kept) for kept in found):
                found.append(edge)
        explorer.Next()
    found.sort(key=edge_sort_key)
    return found


def _ends(edge):
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
    curve = BRepAdaptor_Curve(edge)
    start = curve.Value(curve.FirstParameter())
    end = curve.Value(curve.LastParameter())
    return ((start.X(), start.Y(), start.Z()),
            (end.X(), end.Y(), end.Z()))


def _midpoint(edge):
    a, b = _ends(edge)
    return tuple((a[i] + b[i]) / 2.0 for i in range(3))


def _shares(left, right, tol=1e-3):
    for a in _ends(left):
        for b in _ends(right):
            if sum((a[i] - b[i]) ** 2 for i in range(3)) < tol * tol:
                return True
    return False


def _is_circle(edge):
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
    from OCC.Core.GeomAbs import GeomAbs_Circle
    return BRepAdaptor_Curve(edge).GetType() == GeomAbs_Circle


def _ident(edges, edge, face):
    for index, candidate in enumerate(edges):
        if candidate.IsSame(edge):
            return f'{face}.edge_{index}'
    raise AssertionError(face)


def _edge_near(edges, x, y, z):
    best = None
    best_d = None
    for edge in edges:
        mid = _midpoint(edge)
        dist = (mid[0] - x) ** 2 + (mid[1] - y) ** 2 + (mid[2] - z) ** 2
        if best_d is None or dist < best_d:
            best, best_d = edge, dist
    return best


def _kink_top_edge(shape):
    """A top edge of the kink vertex at sketch (10, 0), z = 5 mm."""
    for edge in _cap_edges(shape, 5.0):
        for point in _ends(edge):
            if abs(point[0] - 10.0) < 1e-3 and abs(point[1]) < 1e-3:
                return edge
    raise AssertionError('kink')


def _outward_normal(face):
    """Unit normal that honours ``TopAbs_REVERSED``.

    ``Plane().Axis().Direction()`` follows a left-handed ``gp_Ax3``.
    On a flipped chamfer that direction points into the solid.
    ``BRepGProp_Face.Normal`` uses the parametric cross product and
    reverses it when the face orientation is ``TopAbs_REVERSED``.
    """
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.BRepGProp import BRepGProp_Face
    from OCC.Core.GeomAbs import GeomAbs_Plane
    from OCC.Core.gp import gp_Pnt, gp_Vec

    surface = BRepAdaptor_Surface(face, True)
    if surface.GetType() != GeomAbs_Plane:
        return None
    tool = BRepGProp_Face(face)
    u1, u2, v1, v2 = tool.Bounds()
    point = gp_Pnt()
    vector = gp_Vec()
    tool.Normal(
        0.5 * (u1 + u2), 0.5 * (v1 + v2), point, vector)
    length = vector.Magnitude()
    if length == 0.0:
        return None
    return (vector.X() / length, vector.Y() / length, vector.Z() / length)


def _faces(shape):
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods
    found = []
    explorer = TopExp_Explorer(shape, TopAbs_FACE)
    while explorer.More():
        found.append(topods.Face(explorer.Current()))
        explorer.Next()
    return found


def _off_axis(normal, tol=1e-6):
    return max(abs(component) for component in normal) < 1.0 - tol


def _new_faces(shape):
    """Chamfer planes in this one solid.

    Two ``evaluate()`` calls never share TShapes, so ``IsSame``
    against a plain box marked every face new. A chamfer plane is
    the face in this build whose normal is off every axis.
    """
    found = []
    for face in _faces(shape):
        normal = _outward_normal(face)
        if normal is None or not _off_axis(normal):
            continue
        found.append(face)
    return found


def _sole_new_plane_normal(shape):
    normals = [normal for face in _new_faces(shape)
               if (normal := _outward_normal(face)) is not None]
    assert len(normals) == 1
    return normals[0]


def _new_plane_normal_at(shape, *, axis, end):
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    ranked = []
    for face in _new_faces(shape):
        normal = _outward_normal(face)
        if normal is None:
            continue
        props = GProp_GProps()
        brepgprop.SurfaceProperties(face, props)
        centre = props.CentreOfMass()
        point = (centre.X(), centre.Y(), centre.Z())
        ranked.append((point[axis], normal))
    assert ranked
    ranked.sort(key=lambda item: item[0])
    return ranked[0][1] if end == 'min' else ranked[-1][1]


def _angle(left, right):
    dot = sum(a * b for a, b in zip(left, right))
    dot = max(-1.0, min(1.0, dot))
    return math.acos(dot)


def _slot():
    """Line, semicircle, tangent line, closing line. Height 5 mm."""
    part = Part(units=UnitSystem(length=mm, angle=degree),
                name='slot', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='sk')
    def sk_(sk):
        a = sk.point(0 * mm, 0 * mm)
        b = sk.point(10 * mm, 0 * mm)
        c = sk.point(10 * mm, 10 * mm)
        d = sk.point(0 * mm, 10 * mm)
        centre = sk.point(10 * mm, 5 * mm)
        sk.line(a, b)
        sk.arc(centre, radius=5 * mm,
               start_angle=-90 * degree, sweep_angle=180 * degree)
        sk.line(c, d)
        sk.line(d, a)
        return sk

    part.extrude(sk_, depth=5 * mm, name='Slot')
    return part


def _slot_groups(part):
    edges = _cap_edges(_evaluate(part), 5.0)
    arc = next(edge for edge in edges if _is_circle(edge))
    tangent = [edge for edge in edges
               if not edge.IsSame(arc) and _shares(edge, arc)]
    closing = [edge for edge in edges
               if not edge.IsSame(arc)
               and not any(edge.IsSame(item) for item in tangent)]
    return edges, arc, tangent, closing


def _arc_edge(part):
    edges, arc, _tangent, _closing = _slot_groups(part)
    return _ident(edges, arc, 'Slot.top')


def _slot_chain(part):
    edges, arc, tangent, _closing = _slot_groups(part)
    return [_ident(edges, arc, 'Slot.top')] + [
        _ident(edges, edge, 'Slot.top') for edge in tangent]


def _closing_edge(part):
    edges, _arc, _tangent, closing = _slot_groups(part)
    assert len(closing) == 1
    return _ident(edges, closing[0], 'Slot.top')


def _kinked(degrees):
    part = Part(units=UnitSystem(length=mm, angle=degree),
                name='kink', material=Material.aluminum())
    rad = math.radians(degrees)
    bend_x = 10.0 + 10.0 * math.cos(rad)
    bend_y = 10.0 * math.sin(rad)

    @part.sketch(part.XY_plane, name='sk')
    def sk_(sk):
        sk.polyline([
            (0 * mm, 0 * mm),
            (10 * mm, 0 * mm),
            (bend_x * mm, bend_y * mm),
            (bend_x * mm, bend_y * mm + 10 * mm),
            (0 * mm, bend_y * mm + 10 * mm),
        ])
        return sk

    part.extrude(sk_, depth=5 * mm, name='Kink')
    return part


def _rounded_rect():
    """Four lines and four quarter-circles, one G1 loop. Height 5 mm."""
    part = Part(units=UnitSystem(length=mm, angle=degree),
                name='loop', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='sk')
    def sk_(sk):
        sk.line(sk.point(2 * mm, 0 * mm), sk.point(8 * mm, 0 * mm))
        sk.arc(sk.point(8 * mm, 2 * mm), radius=2 * mm,
               start_angle=-90 * degree, sweep_angle=90 * degree)
        sk.line(sk.point(10 * mm, 2 * mm), sk.point(10 * mm, 8 * mm))
        sk.arc(sk.point(8 * mm, 8 * mm), radius=2 * mm,
               start_angle=0 * degree, sweep_angle=90 * degree)
        sk.line(sk.point(8 * mm, 10 * mm), sk.point(2 * mm, 10 * mm))
        sk.arc(sk.point(2 * mm, 8 * mm), radius=2 * mm,
               start_angle=90 * degree, sweep_angle=90 * degree)
        sk.line(sk.point(0 * mm, 8 * mm), sk.point(0 * mm, 2 * mm))
        sk.arc(sk.point(2 * mm, 2 * mm), radius=2 * mm,
               start_angle=180 * degree, sweep_angle=90 * degree)
        return sk

    part.extrude(sk_, depth=5 * mm, name='Plate')
    return part
