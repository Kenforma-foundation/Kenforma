"""OCC B-Rep tests for G1 tangent-chain variable fillets, chord-width mode, and ChFi3d_FilletShape."""

from __future__ import annotations

import math
import pickle

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core')

from kenforma.color import ColorRegistry
from kenforma.export._step.errors import FeatureBuildError
from kenforma.export._step.fillet_variable import (
    build_variable_radius_fillet, closed_sentence, matching_edge_in_solid,
    tangent_sentence,
)
from kenforma.export.step import FeatureEvaluator
from kenforma.part import FeatureNode, Material, Part
from kenforma.part._fillet_variable import (
    CHORD_ANGLE,
    CHORD_QUANTITY,
    CLOSED_CHAIN,
    CLOSED_EDGE,
    FILLET_SHAPE_INVALID,
    NEEDS_RADII_OR_CHORD,
    RADIUS_TOO_LARGE,
    TANGENT_CHAIN,
    build_chain_or_chord_fillet,
    chord_width_to_radius_mm,
)
from kenforma.units import UnitSystem, mm

from tests.test_fillet_variable_occ import (
    ASYM,
    ASYM_SI,
    _STALE_EVALUATE,
    _cube,
    _end_widths_mm,
    _evaluate,
    _occ_edge,
    _volume,
)

VOLUME_ASYM = 7972.00487
VOLUME_CYL_CONST1 = 6270.002662
VOLUME_CYL_CONST2 = 6231.659467
VOLUME_CYL_121 = 6252.379034
VOLUME_LOOP_CONST1 = 46861.566868
VOLUME_LOOP_CONST2 = 46743.756423
_CLOSING_LAW = [(0.0, 1 * mm), (0.5, 2 * mm), (1.0, 1 * mm)]
_CONST1_LAW = [(0.0, 1 * mm), (1.0, 1 * mm)]
_CONST2_LAW = [(0.0, 2 * mm), (1.0, 2 * mm)]
_DEFAULT_PARAM_KEYS = [
    'radii', 'selector', 'selector_kind', 'selectors', 'whole_face',
]


def _make_rounded_corner_box(length=60.0, width=40.0, height=20.0, corner_r=8.0) -> Part:
    """Create a box with one vertical corner filleted so top face has a 3-edge G1 chain."""
    part = Part(name='chain_box')

    @part.sketch(part.XY_plane)
    def base(sk):
        p0 = sk.point(0 * mm, 0 * mm)
        p1 = sk.point(length * mm, 0 * mm)
        p2 = sk.point(length * mm, width * mm)
        p3 = sk.point(0 * mm, width * mm)
        sk.constrain(sk.coincident(p0, sk.origin))
        l0 = sk.line(p0, p1)
        l1 = sk.line(p1, p2)
        l2 = sk.line(p2, p3)
        l3 = sk.line(p3, p0)
        sk.constrain(sk.horizontal(l0))
        sk.constrain(sk.vertical(l1))
        sk.constrain(sk.horizontal(l2))
        sk.constrain(sk.vertical(l3))
        sk.constrain(sk.length(l0) == length * mm)
        sk.constrain(sk.length(l1) == width * mm)
        return sk

    part.extrude(base(), height * mm, name='Box')
    # Fillet vertical corner edge at (0, 0, z)
    vert_edge = next(
        e for e in part.named_face('Box.side_0').edges
        if abs(e.start[0] - e.end[0]) < 1e-3 and abs(e.start[2] - e.end[2]) > 10.0
        and abs(e.start[0]) < 1e-3 and abs(e.start[1]) < 1e-3
    )
    part.fillet(vert_edge, radius=corner_r * mm, name='CornerFillet')
    return part


def _make_closed_loop_box(length=60.0, width=40.0, height=20.0, corner_r=8.0) -> Part:
    """Box with all four vertical corners filleted: top outline is a closed G1 loop."""
    part = Part(name='loop_box')

    @part.sketch(part.XY_plane)
    def base(sk):
        p0 = sk.point(0 * mm, 0 * mm)
        p1 = sk.point(length * mm, 0 * mm)
        p2 = sk.point(length * mm, width * mm)
        p3 = sk.point(0 * mm, width * mm)
        sk.constrain(sk.coincident(p0, sk.origin))
        l0 = sk.line(p0, p1)
        l1 = sk.line(p1, p2)
        l2 = sk.line(p2, p3)
        l3 = sk.line(p3, p0)
        sk.constrain(sk.horizontal(l0))
        sk.constrain(sk.vertical(l1))
        sk.constrain(sk.horizontal(l2))
        sk.constrain(sk.vertical(l3))
        sk.constrain(sk.length(l0) == length * mm)
        sk.constrain(sk.length(l1) == width * mm)
        return sk

    part.extrude(base(), height * mm, name='Box')
    keys = set()
    verticals = []
    for face in part.named_faces():
        for e in face.edges:
            sx, sy, sz = e.start
            ex, ey, ez = e.end
            if (abs(sz - ez) > 10.0
                    and abs(sx - ex) < 1e-3
                    and abs(sy - ey) < 1e-3):
                key = (round(float(sx), 3), round(float(sy), 3))
                if key not in keys:
                    keys.add(key)
                    verticals.append(e.identifier)
    assert len(verticals) == 4
    for i, ident in enumerate(verticals):
        part.fillet(ident, radius=corner_r * mm, name=f'Corner{i}')
    return part


def _make_simple_box(lx=40.0, ly=30.0, lz=20.0) -> Part:
    part = Part(name='simple_box')

    @part.sketch(part.XY_plane)
    def base(sk):
        p0 = sk.point(0 * mm, 0 * mm)
        p1 = sk.point(lx * mm, 0 * mm)
        p2 = sk.point(lx * mm, ly * mm)
        p3 = sk.point(0 * mm, ly * mm)
        sk.constrain(sk.coincident(p0, sk.origin))
        l0 = sk.line(p0, p1)
        l1 = sk.line(p1, p2)
        l2 = sk.line(p2, p3)
        l3 = sk.line(p3, p0)
        sk.constrain(sk.horizontal(l0))
        sk.constrain(sk.vertical(l1))
        sk.constrain(sk.horizontal(l2))
        sk.constrain(sk.vertical(l3))
        sk.constrain(sk.length(l0) == lx * mm)
        sk.constrain(sk.length(l1) == ly * mm)
        return sk

    part.extrude(base(), lz * mm, name='Box')
    return part


def _cylinder():
    part = Part(
        name='cyl',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane)
    def disk(sk):
        sk.circle(sk.point(0 * mm, 0 * mm), radius=10 * mm, name='rim')
        return sk

    part.extrude(disk, depth=20 * mm, name='Cyl')
    return part


def _stadium():
    part = Part(
        name='stad',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane)
    def outline(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (20 * mm, 0 * mm),
             (20 * mm, 10 * mm), (0 * mm, 10 * mm)],
            name='p',
        )
        return sk

    part.extrude(outline, depth=10 * mm, name='Stad')
    verticals = [
        edge.identifier
        for edge in part.named_face('Stad.side_0').edges
        if abs(edge.start[2] - edge.end[2]) > 1.0
        and abs(edge.start[0] - edge.end[0]) < 1e-6
        and abs(edge.start[1] - edge.end[1]) < 1e-6
    ]
    assert len(verticals) == 2
    part.fillet(verticals, radius=5 * mm, name='Rounds')
    return part


def _top_g1_seed_edge(part: Part):
    return next(
        e for e in part.named_face('Box.top').edges
        if abs(e.start[1]) < 1e-3 and abs(e.end[1]) < 1e-3
    )


def _try_section_radius_mm(rail, point, direction):
    """Like ``_section_radius_mm`` but returns ``None`` instead of failing."""
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Section
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.gp import gp_Dir, gp_Pln, gp_Pnt
    from OCC.Core.gce import gce_MakeCirc

    plane = gp_Pln(
        gp_Pnt(point[0], point[1], point[2]),
        gp_Dir(direction[0], direction[1], direction[2]),
    )
    section = BRepAlgoAPI_Section(
        rail, BRepBuilderAPI_MakeFace(plane).Face())
    section.Approximation(True)
    section.Build()
    walk = TopExp_Explorer(section.Shape(), TopAbs_EDGE)
    radii = []
    while walk.More():
        curve = BRepAdaptor_Curve(walk.Current())
        u0, u1 = curve.FirstParameter(), curve.LastParameter()
        if abs(u1 - u0) < 1e-12:
            walk.Next()
            continue
        p0 = curve.Value(u0)
        p1 = curve.Value(0.5 * (u0 + u1))
        p2 = curve.Value(u1)
        maker = gce_MakeCirc(p0, p1, p2)
        if maker.IsDone():
            radii.append(maker.Value().Radius())
        walk.Next()
    return min(radii) if radii else None


def _width_near_point_mm(shape, point, direction):
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.GeomAbs import GeomAbs_Plane
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    walk = TopExp_Explorer(shape, TopAbs_FACE)
    radii = []
    while walk.More():
        face = topods.Face(walk.Current())
        walk.Next()
        if BRepAdaptor_Surface(face, True).GetType() == GeomAbs_Plane:
            continue
        got = _try_section_radius_mm(face, point, direction)
        if got is not None:
            radii.append(got)
    if not radii:
        pytest.fail(f'no rail section at {point}')
    return min(radii)


def _chain_fixture_probes(length=60.0, width=40.0, height=20.0, corner_r=8.0,
                          inset: float = 0.02):
    """Lex-min free end first: (point, direction) on the open G1 chain.

    After the (0,0) vertical corner fillet, the top chain runs
    (0, width, height) → arc → (length, 0, height). Lex-min free end
    is (0, width, height).
    """
    lex_min = (0.0, width, height)
    other = (length, 0.0, height)
    dir_min = (0.0, corner_r - width, 0.0)
    dir_other = (corner_r - length, 0.0, 0.0)
    p_min = (
        lex_min[0] + inset * dir_min[0],
        lex_min[1] + inset * dir_min[1],
        lex_min[2] + inset * dir_min[2],
    )
    p_other = (
        other[0] + inset * dir_other[0],
        other[1] + inset * dir_other[1],
        other[2] + inset * dir_other[2],
    )
    return (p_min, dir_min), (p_other, dir_other)


def _top_g1_other_edge(part: Part):
    """The x≈0 straight edge of the top G1 chain (not the y≈0 seed)."""
    return next(
        e for e in part.named_face('Box.top').edges
        if abs(e.start[0]) < 1e-3 and abs(e.end[0]) < 1e-3
    )


def test_g1_tangent_chain_refused_by_default():
    part = _make_rounded_corner_box()
    seed = _top_g1_seed_edge(part)
    with pytest.raises(ValueError) as exc:
        part.fillet_variable(seed, radii=[(0.0, 1.5 * mm), (1.0, 3.0 * mm)])
    assert str(exc.value) == TANGENT_CHAIN


def test_g1_tangent_chain_arc_length_law_builds_valid_brep(tmp_path):
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from kenforma.export.step import export_step

    part = _make_rounded_corner_box()
    seed = _top_g1_seed_edge(part)
    part.fillet_variable(
        seed,
        radii=[(0.0, 1.5 * mm), (0.5, 3.5 * mm), (1.0, 2.0 * mm)],
        propagate_tangent=True,
    )
    solid, _ = FeatureEvaluator(part).evaluate()
    assert solid is not None and not solid.IsNull()
    assert BRepCheck_Analyzer(solid).IsValid()
    step_out = tmp_path / 'chain.step'
    export_step(part, step_out)
    assert step_out.is_file() and step_out.stat().st_size > 1000


def test_constant_chord_width_on_90_deg_edge():
    from OCC.Core.BRepCheck import BRepCheck_Analyzer

    part = _make_simple_box()
    # On a 90 deg corner, chord_width = 4.0 mm -> radius = 4.0 / sqrt(2) = 2.8284 mm
    solid_before, _ = FeatureEvaluator(part).evaluate()
    seed = part.named_face('Box.top').edges[0].occ_edge()
    r_mm = chord_width_to_radius_mm(solid_before, seed, 4.0)
    assert math.isclose(r_mm, 4.0 / math.sqrt(2.0), rel_tol=1e-4)

    part.fillet_variable('Box.top.edge_0', chord_width=4.0 * mm)
    solid_after, _ = FeatureEvaluator(part).evaluate()
    assert solid_after is not None and BRepCheck_Analyzer(solid_after).IsValid()


def test_variable_chord_width_on_g1_chain():
    from OCC.Core.BRepCheck import BRepCheck_Analyzer

    part = _make_rounded_corner_box()
    seed = _top_g1_seed_edge(part)
    part.fillet_variable(
        seed,
        chord_width=[(0.0, 2.5 * mm), (0.5, 4.5 * mm), (1.0, 2.5 * mm)],
        propagate_tangent=True,
    )
    solid, _ = FeatureEvaluator(part).evaluate()
    assert solid is not None and BRepCheck_Analyzer(solid).IsValid()


@pytest.mark.parametrize('shape_mode', ['rational', 'quasi_angular', 'polynomial'])
def test_fillet_shape_modes_build_valid_brep(shape_mode):
    from OCC.Core.BRepCheck import BRepCheck_Analyzer

    part = _make_simple_box()
    part.fillet_variable(
        'Box.top.edge_0',
        radii=[(0.0, 1.5 * mm), (1.0, 3.5 * mm)],
        fillet_shape=shape_mode,
    )
    solid, _ = FeatureEvaluator(part).evaluate()
    assert solid is not None and BRepCheck_Analyzer(solid).IsValid()


def test_validation_errors_for_new_options():
    part = _make_simple_box()
    with pytest.raises(TypeError) as e1:
        part.fillet_variable(
            'Box.top.edge_0',
            radii=[(0.0, 2 * mm), (1.0, 3 * mm)],
            chord_width=4 * mm,
        )
    assert str(e1.value) == NEEDS_RADII_OR_CHORD

    with pytest.raises(ValueError) as e2:
        part.fillet_variable(
            'Box.top.edge_0',
            radii=[(0.0, 2 * mm), (1.0, 3 * mm)],
            fillet_shape='invalid_mode',
        )
    assert str(e2.value) == FILLET_SHAPE_INVALID

    with pytest.raises(TypeError) as e3:
        part.fillet_variable('Box.top.edge_0', chord_width=4.0)
    assert str(e3.value) == CHORD_QUANTITY


def test_direct_build_chain_or_chord_fillet_helper():
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    box = BRepPrimAPI_MakeBox(40.0, 30.0, 20.0).Shape()
    exp = TopExp_Explorer(box, TopAbs_EDGE)
    edge = topods.Edge(exp.Current())
    out = build_chain_or_chord_fillet(
        box, edge, [(0.0, 3.0), (1.0, 3.0)],
        is_chord_width=True, fillet_shape='quasi_angular',
    )
    assert out is not None and not out.IsNull()


# ── F1: lex-min end rule ──────────────────────────────────────────────────

@pytest.mark.parametrize('shape_mode', ['rational', 'quasi_angular', 'polynomial'])
def test_f1_fillet_shape_asym_end_widths_lex_min(shape_mode):
    part = _cube()
    selector = 'Box.top.edge_0'
    edge = _occ_edge(part, selector)
    part.fillet_variable(
        selector, radii=ASYM, name='Asym', fillet_shape=shape_mode,
    )
    shape, warnings = _evaluate(part)
    assert warnings == []
    r_min, r_max = _end_widths_mm(shape, edge)
    assert r_min == pytest.approx(1.1, abs=0.15)
    assert r_max == pytest.approx(1.55, abs=0.15)
    assert r_min < r_max


def test_f1_propagate_tangent_single_edge_asym_end_widths():
    part = _cube()
    selector = 'Box.top.edge_0'
    edge = _occ_edge(part, selector)
    part.fillet_variable(
        selector, radii=ASYM, name='Asym', propagate_tangent=True,
    )
    shape, warnings = _evaluate(part)
    assert warnings == []
    r_min, r_max = _end_widths_mm(shape, edge)
    assert r_min == pytest.approx(1.1, abs=0.15)
    assert r_max == pytest.approx(1.55, abs=0.15)
    assert r_min < r_max


def test_f1_propagate_tangent_single_edge_matches_default_volume():
    part = _cube()
    part.fillet_variable(
        'Box.top.edge_0', radii=ASYM, name='Asym',
        propagate_tangent=True, fillet_shape='rational',
    )
    shape, warnings = _evaluate(part)
    assert warnings == []
    assert _volume(shape) == pytest.approx(VOLUME_ASYM, abs=1e-4)


def test_f1_tangent_chain_asym_law_lex_min_end_and_seed_independence():
    probes = _chain_fixture_probes()

    part = _make_rounded_corner_box()
    seed = _top_g1_seed_edge(part)
    part.fillet_variable(seed, radii=ASYM, propagate_tangent=True, name='ChainA')
    shape_a, warnings = _evaluate(part)
    assert warnings == []
    w_min_a = _width_near_point_mm(shape_a, *probes[0])
    w_other_a = _width_near_point_mm(shape_a, *probes[1])
    assert w_min_a == pytest.approx(1.0, abs=0.15)
    assert w_other_a == pytest.approx(1.5, abs=0.15)

    part_b = _make_rounded_corner_box()
    other_b = _top_g1_other_edge(part_b)
    part_b.fillet_variable(
        other_b, radii=ASYM, propagate_tangent=True, name='ChainB')
    shape_b, warnings_b = _evaluate(part_b)
    assert warnings_b == []
    w_min_b = _width_near_point_mm(shape_b, *probes[0])
    w_other_b = _width_near_point_mm(shape_b, *probes[1])
    assert w_min_b == pytest.approx(w_min_a, abs=0.05)
    assert w_other_b == pytest.approx(w_other_a, abs=0.05)

    part_c = _make_rounded_corner_box()
    seed_c = _top_g1_seed_edge(part_c)
    evaluator = FeatureEvaluator(part_c)
    solid_c, _ = evaluator.evaluate()
    named_face = part_c.named_face('Box.top')
    node = FeatureNode(
        name='ChainC',
        kind='fillet_variable',
        params={
            'radii': ASYM_SI,
            'propagate_tangent': True,
        },
    )
    occ_faces = evaluator._matched_faces_on(
        solid_c, named_face, node, 'fillet_variable')
    edge = evaluator._edges_for_named_selectors(
        node, 'fillet_variable', occ_faces, [seed_c.identifier])[0]
    shape_c = build_variable_radius_fillet(
        node, seed_c.identifier, solid_c, [edge.Reversed()],
        node.params, occ_faces=occ_faces)
    w_min_c = _width_near_point_mm(shape_c, *probes[0])
    w_other_c = _width_near_point_mm(shape_c, *probes[1])
    assert w_min_c == pytest.approx(w_min_a, abs=0.05)
    assert w_other_c == pytest.approx(w_other_a, abs=0.05)


# ── F2: refusals on the new path ──────────────────────────────────────────

def test_f2_closed_polynomial_authoring_and_evaluate():
    part = _cylinder()
    with pytest.raises(ValueError) as caught:
        part.fillet_variable(
            'Cyl.top.edge_0',
            radii=[(0.0, 1 * mm), (1.0, 2 * mm)],
            fillet_shape='polynomial',
        )
    assert str(caught.value) == CLOSED_EDGE

    part = _cylinder()
    occ = part.named_face('Cyl.top').edges[0].occ_edge()
    solid, _ = FeatureEvaluator(part).evaluate()
    edge = matching_edge_in_solid(solid, occ) or occ
    expected = closed_sentence('Var', 'Cyl.top.edge_0', edge)
    part._register_feature(FeatureNode(
        name='Var',
        kind='fillet_variable',
        params={
            'selector': 'Cyl.top.edge_0',
            'selectors': ['Cyl.top.edge_0'],
            'selector_kind': 'edge',
            'whole_face': False,
            'radii': [[0.0, 0.001], [1.0, 0.002]],
            'fillet_shape': 'polynomial',
        },
    ))
    with pytest.raises(FeatureBuildError) as caught:
        FeatureEvaluator(part).evaluate(use_cache=False)
    assert str(caught.value) == expected


def test_f2_closed_propagate_tangent_varying_and_constant():
    from OCC.Core.BRepCheck import BRepCheck_Analyzer

    part = _cylinder()
    with pytest.raises(ValueError) as caught:
        part.fillet_variable(
            'Cyl.top.edge_0',
            radii=[(0.0, 1 * mm), (1.0, 2 * mm)],
            propagate_tangent=True,
        )
    assert str(caught.value) == CLOSED_CHAIN

    part = _cylinder()
    part.fillet_variable(
        'Cyl.top.edge_0',
        radii=[(0.0, 1 * mm), (1.0, 1 * mm)],
        propagate_tangent=True,
        name='ConstRim',
    )
    solid, _ = FeatureEvaluator(part).evaluate()
    assert solid is not None and not solid.IsNull()
    assert BRepCheck_Analyzer(solid).IsValid()


def test_f2_closed_rim_varying_law_after_authoring_uses_closed_sentence():
    """HIGH-1: edited params with propagate_tangent=True must still refuse a closed rim."""
    part = _cylinder()
    occ = part.named_face('Cyl.top').edges[0].occ_edge()
    solid, _ = FeatureEvaluator(part).evaluate()
    edge = matching_edge_in_solid(solid, occ) or occ
    expected = closed_sentence('Var', 'Cyl.top.edge_0', edge)
    part._register_feature(FeatureNode(
        name='Var',
        kind='fillet_variable',
        params={
            'selector': 'Cyl.top.edge_0',
            'selectors': ['Cyl.top.edge_0'],
            'selector_kind': 'edge',
            'whole_face': False,
            'radii': [[0.0, 0.001], [1.0, 0.002]],
            'propagate_tangent': True,
        },
    ))
    with pytest.raises(FeatureBuildError) as caught:
        FeatureEvaluator(part).evaluate(use_cache=False)
    assert str(caught.value) == expected

    part = _cylinder()
    part.fillet_variable(
        'Cyl.top.edge_0',
        radii=[(0.0, 1 * mm), (1.0, 1 * mm)],
        propagate_tangent=True,
        name='ConstRim',
    )
    shape, warnings = _evaluate(part)
    assert warnings == []
    assert _volume(shape) == pytest.approx(6270.0027, rel=1e-6)


def _closing_law_volumes(make_part, seed):
    """Author 1->2->1 / const-1 / const-2; return (v121, v1, v2) on valid solids."""
    from OCC.Core.BRepCheck import BRepCheck_Analyzer

    out = []
    for radii in (_CLOSING_LAW, _CONST1_LAW, _CONST2_LAW):
        part = make_part()
        part.fillet_variable(seed(part), radii=radii, propagate_tangent=True)
        shape, warnings = _evaluate(part)
        assert warnings == []
        assert shape is not None and not shape.IsNull()
        assert BRepCheck_Analyzer(shape).IsValid()
        out.append(_volume(shape))
    return out


def test_f2_closing_law_on_cylinder_rim_builds_distinct_solid():
    v121, v1, v2 = _closing_law_volumes(_cylinder, lambda p: 'Cyl.top.edge_0')
    assert v121 == pytest.approx(VOLUME_CYL_121, rel=1e-6)
    assert v1 == pytest.approx(VOLUME_CYL_CONST1, rel=1e-6)
    assert v2 == pytest.approx(VOLUME_CYL_CONST2, rel=1e-6)
    assert v121 != pytest.approx(v1, rel=1e-6)
    assert v121 != pytest.approx(v2, rel=1e-6)


def test_f2_closing_law_on_four_corner_loop_builds_distinct_solid():
    v121, v1, v2 = _closing_law_volumes(
        _make_closed_loop_box, lambda p: 'Box.top.edge_0')
    assert v1 == pytest.approx(VOLUME_LOOP_CONST1, rel=1e-6)
    assert v2 == pytest.approx(VOLUME_LOOP_CONST2, rel=1e-6)
    assert v121 != pytest.approx(v1, rel=1e-6)
    assert v121 != pytest.approx(v2, rel=1e-6)
    assert v2 < v121 < v1


def test_f2_tangent_polynomial_authoring_and_evaluate():
    part = _stadium()
    with pytest.raises(ValueError) as caught:
        part.fillet_variable(
            'Stad.top.edge_0',
            radii=[(0.0, 1 * mm), (1.0, 3 * mm)],
            fillet_shape='polynomial',
        )
    assert str(caught.value) == TANGENT_CHAIN

    part = _stadium()
    occ = part.named_face('Stad.top').edges[0].occ_edge()
    solid, _ = FeatureEvaluator(part).evaluate()
    edge = matching_edge_in_solid(solid, occ) or occ
    expected = tangent_sentence('Var', 'Stad.top.edge_0', edge)
    part._register_feature(FeatureNode(
        name='Var',
        kind='fillet_variable',
        params={
            'selector': 'Stad.top.edge_0',
            'selectors': ['Stad.top.edge_0'],
            'selector_kind': 'edge',
            'whole_face': False,
            'radii': [[0.0, 0.001], [1.0, 0.003]],
            'fillet_shape': 'polynomial',
        },
    ))
    with pytest.raises(FeatureBuildError) as caught:
        FeatureEvaluator(part).evaluate(use_cache=False)
    assert str(caught.value) == expected


def test_f2_stale_edge_on_new_path_uses_existing_evaluate_sentence():
    part = _cube()
    part.fillet('Box.top.edge_0', radius=3 * mm, name='Plain')
    part._register_feature(FeatureNode(
        name='Var',
        kind='fillet_variable',
        params={
            'selector': 'Box.top.edge_0',
            'selectors': ['Box.top.edge_0'],
            'selector_kind': 'edge',
            'whole_face': False,
            'radii': [[0.0, 0.002], [0.5, 0.004], [1.0, 0.002]],
            'fillet_shape': 'polynomial',
        },
    ))
    with pytest.raises(FeatureBuildError) as caught:
        FeatureEvaluator(part).evaluate(use_cache=False)
    assert str(caught.value) == _STALE_EVALUATE


def test_f2_chord_oversize_converts_width_to_radius():
    # 20 mm cube: extent = 20. On a 90-degree edge r = w / sqrt(2).
    # w=25: r≈17.68 < 20 <= 25 → accepted (was over-refused).
    part = _cube()
    node = part.fillet_variable('Box.top.edge_0', chord_width=25 * mm, name='Wide')
    assert node.name == 'Wide'

    # w=30: r≈21.21 >= 20 → RADIUS_TOO_LARGE.
    part = _cube()
    with pytest.raises(ValueError) as caught:
        part.fillet_variable('Box.top.edge_0', chord_width=30 * mm)
    assert str(caught.value) == RADIUS_TOO_LARGE


def test_f2_missing_normal_refuses_chord_angle(monkeypatch):
    from kenforma.part import _fillet_variable as fv

    monkeypatch.setattr(fv, '_edge_dihedral_angle_rad', lambda *a, **k: None)
    part = _cube()
    with pytest.raises(ValueError) as caught:
        part.fillet_variable('Box.top.edge_0', chord_width=4 * mm)
    assert str(caught.value) == CHORD_ANGLE


# ── F3: saved format ──────────────────────────────────────────────────────

def test_f3_default_call_params_match_main():
    part = _cube()
    node = part.fillet_variable('Box.top.edge_0', radii=ASYM, name='Asym')
    assert sorted(node.params) == _DEFAULT_PARAM_KEYS
    assert node.params['selector'] == 'Box.top.edge_0'
    assert node.params['selectors'] == ['Box.top.edge_0']
    assert node.params['selector_kind'] == 'edge'
    assert node.params['whole_face'] is False
    assert node.params['radii'][0] == [pytest.approx(0.0), pytest.approx(0.001)]
    assert node.params['radii'][1] == [pytest.approx(0.3), pytest.approx(0.003)]
    assert node.params['radii'][2] == [pytest.approx(1.0), pytest.approx(0.0015)]
    dumped = part.to_dict()
    var = next(f for f in dumped['features'] if f['kind'] == 'fillet_variable')
    assert sorted(var['params']) == _DEFAULT_PARAM_KEYS


def test_f3_polynomial_stores_only_fillet_shape_extra():
    part = _cube()
    node = part.fillet_variable(
        'Box.top.edge_0', radii=ASYM, name='Asym',
        fillet_shape='polynomial',
    )
    assert sorted(node.params) == [
        'fillet_shape', 'radii', 'selector', 'selector_kind',
        'selectors', 'whole_face',
    ]
    assert node.params['fillet_shape'] == 'polynomial'
    assert 'propagate_tangent' not in node.params
    assert 'is_chord_width' not in node.params


def test_f3_default_round_trip_rebuilds_asym_volume():
    part = _cube()
    part.fillet_variable('Box.top.edge_0', radii=ASYM, name='Asym')
    loaded = pickle.loads(pickle.dumps(part))
    shape, warnings = _evaluate(loaded)
    assert warnings == []
    assert _volume(shape) == pytest.approx(VOLUME_ASYM, abs=1e-4)
