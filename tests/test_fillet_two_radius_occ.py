"""
docs/design/fillet-variable-setback.md — OCC two-radius path.

Public ``radius=(r0, r1)`` drives ``FeatureEvaluator``. A few stored-end
guards still write ``radius_end_si`` onto a constant node.

Section 7 tests here: 1, 2, 8, 10, 11, 12, 14, 17.
"""

from __future__ import annotations

import math

import pytest


pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required')

from kenforma.color import ColorRegistry
from kenforma.export.step import FeatureBuildError, FeatureEvaluator
from kenforma.geometry.face import edge_sort_key
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm


PINNED_OCC = {'7.9.0', '8.0.1', '8.0.1.2'}
#: S-law is symmetric: 1→3 and 3→1 remove the same volume, so this
#: pin cannot tell which way the radius law runs.
VOLUME_1_TO_3 = 7981.04747
VOLUME_CONSTANT_2 = 7982.831853
R_L4 = 1.392857142857
R_L2 = 2.0000


def _occ_version() -> str:
    import OCC
    return OCC.VERSION


def _cube(side_mm: float = 20.0, name: str = 'Box') -> Part:
    part = Part(
        name='two_radius',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    side = side_mm * mm

    @part.sketch(part.XY_plane)
    def outline(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (side, 0 * mm),
             (side, side), (0 * mm, side)],
            name='p',
        )
        return sk

    part.extrude(outline, depth=side, name=name)
    return part


def _store_radius_end(node, end_mm: float) -> None:
    node.params['radius_end_si'] = float(end_mm) / 1000.0


def _evaluate(part):
    evaluator = FeatureEvaluator(part)
    shape, _ = evaluator.evaluate()
    return shape, list(evaluator._warnings)


def _volume(shape) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props, 1e-7)
    return props.Mass()


def _n_unique_faces(shape) -> int:
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopTools import TopTools_IndexedMapOfShape

    seen = TopTools_IndexedMapOfShape()
    walk = TopExp_Explorer(shape, TopAbs_FACE)
    while walk.More():
        seen.Add(walk.Current())
        walk.Next()
    return seen.Size()


def _n_solids(shape) -> int:
    from OCC.Core.TopAbs import TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer

    walk = TopExp_Explorer(shape, TopAbs_SOLID)
    count = 0
    while walk.More():
        count += 1
        walk.Next()
    return count


def _is_valid(shape) -> bool:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer

    return bool(BRepCheck_Analyzer(shape).IsValid())


def _occ_edge(part, identifier: str):
    face_id, _, index_text = identifier.rpartition('.edge_')
    edges = part.named_face(face_id).edges
    return edges[int(index_text)].occ_edge()


def _law_start_text(part, identifier: str) -> str:
    x, y, z = edge_sort_key(_occ_edge(part, identifier))[0]
    return f'({x + 0.0:.3f}, {y + 0.0:.3f}, {z + 0.0:.3f})'


def _two_radius_sentence(kind, name, r_start, r_end, selector, start):
    law = f'a two-radius law of {r_start:g} mm to {r_end:g} mm on {selector!r}'
    if kind == 'face-fit':
        body = (
            f"'{name}': Part.fillet cannot apply {law}: "
            f"r*tan(alpha/2) does not fit an adjacent face within 1e-6 mm."
        )
    elif kind == 'brepcheck':
        body = (
            f"'{name}': OpenCASCADE built an invalid solid for the "
            f"two-radius fillet of {r_start:g} mm to {r_end:g} mm on "
            f"{selector!r} (BRepCheck_Analyzer reports it invalid), so it "
            f"is not exported."
        )
    elif kind == 'tangent':
        body = (
            f"'{name}': Part.fillet cannot apply {law}: the edge is part "
            f"of a tangent-continuous chain, and OpenCASCADE's "
            f"BRepFilletAPI_MakeFillet spreads the law, and invented "
            f"radii, over every tangent neighbour."
        )
    elif kind == 'closed':
        body = (
            f"'{name}': Part.fillet cannot apply {law}: the edge is "
            f"closed, OpenCASCADE's BRepFilletAPI_MakeFillet silently "
            f"builds a constant-radius torus at the first radius, and "
            f"the start-to-end rule is undefined when the first vertex "
            f"is the last vertex."
        )
    elif kind == 'not-planar':
        body = (
            f"'{name}': Part.fillet cannot apply {law}: an adjacent "
            f"face is not planar, so in-face extent from the edge is "
            f"undefined."
        )
    else:
        raise ValueError(kind)
    return f'{body} Start of the law is {start} mm.'


def _assert_exact_refuse(part, kind, name, r_start, r_end, selector, start):
    expected = _two_radius_sentence(
        kind, name, r_start, r_end, selector, start)
    try:
        FeatureEvaluator(part).evaluate()
    except FeatureBuildError as exc:
        assert str(exc) == expected
        return
    except Exception as exc:  # pragma: no cover
        pytest.fail(
            f'reached as {type(exc).__name__}, not FeatureBuildError: {exc}')
    pytest.fail('evaluate() returned a solid for a refused two-radius fillet')


def _rail_face(shape):
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.GeomAbs import GeomAbs_Plane
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    found = []
    walk = TopExp_Explorer(shape, TopAbs_FACE)
    while walk.More():
        face = topods.Face(walk.Current())
        if BRepAdaptor_Surface(face, True).GetType() != GeomAbs_Plane:
            found.append(face)
        walk.Next()
    if len(found) != 1:
        pytest.fail(f'expected one rail face, found {len(found)}')
    return found[0]


def _section_radius_mm(rail, point, direction) -> float:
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
    if not radii:
        pytest.fail('no circular section on the rail')
    return min(radii)


def _edge_direction(edge):
    start, _middle, end = edge_sort_key(edge)
    return (end[0] - start[0], end[1] - start[1], end[2] - start[2])


def _point_along_law(edge, fraction: float):
    start, _middle, end = edge_sort_key(edge)
    return (
        start[0] + fraction * (end[0] - start[0]),
        start[1] + fraction * (end[1] - start[1]),
        start[2] + fraction * (end[2] - start[2]),
    )


def _vertical_edge_ids(part, solid_name: str = 'Box') -> list[str]:
    found = []
    for face in part.named_faces():
        if not face.identifier.startswith(f'{solid_name}.side_'):
            continue
        if '.fillet' in face.identifier:
            continue
        for edge in face.edges:
            start, end = edge.start, edge.end
            dx = abs(start[0] - end[0])
            dy = abs(start[1] - end[1])
            dz = abs(start[2] - end[2])
            if dz > 1.0 and dx < 1e-6 and dy < 1e-6:
                if edge.identifier not in found:
                    found.append(edge.identifier)
    return found


def _first_vertex_xyz(edge):
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.TopExp import topexp

    point = BRep_Tool.Pnt(topexp.FirstVertex(edge))
    return (point.X(), point.Y(), point.Z())


def _top_edge_between(part, face_id, a, b) -> str:
    for named in part.named_face(face_id).edges:
        edge = named.occ_edge()
        if edge is None:
            continue
        start, _mid, end = edge_sort_key(edge)
        if {start, end} == {a, b}:
            return named.identifier
    pytest.fail(f'{face_id} edge {a}–{b} not found')


def _triangle_base_selector(part) -> str:
    """``Tri.top`` edge along y = 0 (lowest mean Y, then longest)."""
    best = None
    best_key = None
    for named in part.named_face('Tri.top').edges:
        edge = named.occ_edge()
        if edge is None:
            continue
        start, _mid, end = edge_sort_key(edge)
        length2 = sum((end[i] - start[i]) ** 2 for i in range(3))
        y_mean = 0.5 * (start[1] + end[1])
        key = (y_mean, -length2)
        if best_key is None or key < best_key:
            best_key = key
            best = named.identifier
    if best is None:
        pytest.fail('Tri.top base edge not found')
    return best


def _assert_two_radius_builds(part, name, end_mm, selector, n_faces):
    part.fillet(selector, radius=(1 * mm, end_mm * mm), name=name)
    shape, warnings = _evaluate(part)
    assert _n_solids(shape) == 1
    assert _is_valid(shape)
    assert _n_unique_faces(shape) == n_faces
    assert warnings == []
    return shape


def _assert_s_law_sections(part, selector, shape, edge=None):
    # Capture the input-solid edge before evaluate; the named leftover
    # after the fillet is a different TopoDS_Edge and the S-law
    # stations would be wrong.
    if edge is None:
        edge = _occ_edge(part, selector)
    rail = _rail_face(shape)
    direction = _edge_direction(edge)
    r_l4 = _section_radius_mm(rail, _point_along_law(edge, 0.25), direction)
    r_l2 = _section_radius_mm(rail, _point_along_law(edge, 0.50), direction)
    version = _occ_version()
    if version in PINNED_OCC:
        assert r_l4 == pytest.approx(R_L4, rel=1e-5)
        assert r_l2 == pytest.approx(R_L2, rel=1e-5)
    else:
        assert r_l4 == pytest.approx(R_L4, abs=1e-3)
        assert r_l2 == pytest.approx(R_L2, abs=1e-3)


def _triangle_prism(side_mm: float = 20.0, height_mm: float | None = None):
    """Equilateral triangle; ``height_mm`` is the extrusion (default = side).

    A 0.2 mm all-small prism does not bind named OCC edges on 8.0.1
    (#3456 / #3461). Pass a 20 mm extrusion so the base edge binds.
    """
    if height_mm is None:
        height_mm = side_mm
    altitude = side_mm * math.sqrt(3.0) / 2.0
    part = Part(
        name='tri',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    side = side_mm * mm

    @part.sketch(part.XY_plane)
    def outline(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (side, 0 * mm),
             ((side_mm / 2.0) * mm, altitude * mm)],
            name='p',
        )
        return sk

    part.extrude(outline, depth=height_mm * mm, name='Tri')
    return part


def _parallelogram_prism():
    height = 20.0 * math.sqrt(3.0) / 2.0
    part = Part(
        name='para',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane)
    def outline(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (20 * mm, 0 * mm),
             (30 * mm, height * mm), (10 * mm, height * mm)],
            name='p',
        )
        return sk

    part.extrude(outline, depth=20 * mm, name='Para')
    return part


def _d_profile():
    part = Part(
        name='dee',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane)
    def outline(sk):
        a = sk.point(-10 * mm, 0 * mm)
        b = sk.point(10 * mm, 0 * mm)
        sk.line(a, b, name='chord')
        sk.arc(
            sk.point(0 * mm, 0 * mm), 10 * mm,
            start_angle=0 * degree, sweep_angle=180 * degree,
            name='round',
        )
        return sk

    part.extrude(outline, depth=20 * mm, name='D')
    return part


def _d_chord_selector(part) -> str:
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
    from OCC.Core.GeomAbs import GeomAbs_Line

    for named in part.named_face('D.top').edges:
        edge = named.occ_edge()
        if edge is None:
            continue
        if BRepAdaptor_Curve(edge).GetType() == GeomAbs_Line:
            return named.identifier
    pytest.fail('D.top straight edge not found')


def _wide_hook():
    """20 mm arm, 45° taper at (20, 0), 8 mm body. End bound is 2 mm."""
    part = Part(
        name='hook',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane)
    def outline(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (20 * mm, 0 * mm),
             (12 * mm, 8 * mm), (-5 * mm, 8 * mm),
             (-5 * mm, -15 * mm), (30 * mm, -15 * mm),
             (30 * mm, -5 * mm), (0 * mm, -5 * mm)],
            name='p',
        )
        return sk

    part.extrude(outline, depth=20 * mm, name='Hook')
    return part


def _sharp_wedge():
    """8° at the origin. Small-inset probe is OUT (θ ≲ 11.3°)."""
    height = 20.0 * math.tan(math.radians(8.0))
    part = Part(
        name='wedge',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane)
    def outline(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (20 * mm, 0 * mm),
             (20 * mm, height * mm)],
            name='p',
        )
        return sk

    part.extrude(outline, depth=20 * mm, name='Wedge')
    return part


class TestMeasuredSolid:
    """Section 7 test 1."""

    def test_one_to_three_on_the_twenty_mm_cube(self):
        part = _cube()
        edge = _occ_edge(part, 'Box.top.edge_0')
        part.fillet('Box.top.edge_0', radius=(1 * mm, 3 * mm), name='Var')
        shape, warnings = _evaluate(part)
        volume = _volume(shape)
        version = _occ_version()
        assert _n_unique_faces(shape) == 7
        assert _n_solids(shape) == 1
        assert _is_valid(shape)
        assert warnings == []
        if version in PINNED_OCC:
            assert volume == pytest.approx(VOLUME_1_TO_3, abs=0.01)
        else:
            assert volume == pytest.approx(VOLUME_1_TO_3, rel=1e-5)
        # Volume: pinned OCC abs=0.01, other versions rel=1e-5.
        # S-law: ``_assert_s_law_sections`` pins rel=1e-5 on 7.9.0 /
        # 8.0.1 / 8.0.1.2 and abs=1e-3 otherwise (#2893 item 2).
        _assert_s_law_sections(part, 'Box.top.edge_0', shape, edge=edge)


class TestConstantControl:
    """Section 7 test 2."""

    def test_constant_two_mm_on_the_same_edge(self):
        part = _cube()
        part.fillet('Box.top.edge_0', radius=2 * mm, name='Const')
        shape, warnings = _evaluate(part)
        volume = _volume(shape)
        version = _occ_version()
        assert _n_unique_faces(shape) == 7
        assert warnings == []
        if version in PINNED_OCC:
            assert volume == pytest.approx(VOLUME_CONSTANT_2, abs=0.01)
        else:
            assert volume == pytest.approx(VOLUME_CONSTANT_2, rel=1e-5)


class TestQ2Channel:
    """Section 7 test 8. All three must raise FeatureBuildError."""

    def test_one_to_five_hundred_is_face_fit(self):
        part = _cube()
        start = _law_start_text(part, 'Box.top.edge_0')
        node = part.fillet('Box.top.edge_0', radius=1 * mm, name='Huge')
        _store_radius_end(node, 500.0)
        _assert_exact_refuse(
            part, 'face-fit', 'Huge', 1, 500, 'Box.top.edge_0', start)

    def test_one_to_twenty_five_is_face_fit(self):
        part = _cube()
        start = _law_start_text(part, 'Box.top.edge_0')
        node = part.fillet('Box.top.edge_0', radius=1 * mm, name='Clamp')
        _store_radius_end(node, 25.0)
        _assert_exact_refuse(
            part, 'face-fit', 'Clamp', 1, 25, 'Box.top.edge_0', start)

    def test_slotted_cube_one_to_nineteen_is_brepcheck(self):
        part = _cube()

        @part.sketch(part.offset_plane(part.YZ_plane, offset=-1 * mm),
                     name='slot_sk')
        def slot(sk):
            sk.polyline(
                [(5 * mm, 8 * mm), (21 * mm, 8 * mm),
                 (21 * mm, 12 * mm), (5 * mm, 12 * mm)],
                name='slot',
            )
            return sk

        part.cut_extrude(slot, depth=22 * mm, name='Slot')
        selector = None
        verticals = _vertical_edge_ids(part)
        for ident in verticals:
            edge = _occ_edge(part, ident)
            start, _mid, end = edge_sort_key(edge)
            ends = {start, end}
            if (0.0, 0.0, 0.0) in ends and (0.0, 0.0, 20.0) in ends:
                selector = ident
                break
        if selector is None:
            pytest.fail(
                'vertical edge (0,0,0)-(0,0,20) not found after the slot')
        start = _law_start_text(part, selector)
        node = part.fillet(selector, radius=1 * mm, name='SlotFillet')
        _store_radius_end(node, 19.0)
        _assert_exact_refuse(
            part, 'brepcheck', 'SlotFillet', 1, 19, selector, start)


class TestTangentChainRefuse:
    """Section 7 test 10."""

    def test_verticals_then_top_raises(self):
        part = _cube()
        # U3 refuses a multi-face edge list before _auto_name. Both
        # verticals of one side are one face, so the constant fillet
        # still authors; the later two-radius top edge is then a
        # tangent-continuous chain, same OCC sentence as on main.
        verticals = [
            edge.identifier
            for edge in part.named_face('Box.side_0').edges
            if abs(edge.start[2] - edge.end[2]) > 1.0
            and abs(edge.start[0] - edge.end[0]) < 1e-6
            and abs(edge.start[1] - edge.end[1]) < 1e-6
        ]
        assert len(verticals) == 2
        part.fillet(verticals, radius=2 * mm, name='Verts')
        selector = 'Box.top.edge_0'
        start = '(0.000, 2.000, 20.000)'
        node = part.fillet(selector, radius=1 * mm, name='TopVar')
        _store_radius_end(node, 3.0)
        _assert_exact_refuse(
            part, 'tangent', 'TopVar', 1, 3, selector, start)

    def test_stadium_top_edge_raises(self):
        part = Part(
            name='stadium',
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
        selector = 'Stad.top.edge_0'
        start = '(0.000, 5.000, 10.000)'
        node = part.fillet(selector, radius=1 * mm, name='StadVar')
        _store_radius_end(node, 3.0)
        _assert_exact_refuse(
            part, 'tangent', 'StadVar', 1, 3, selector, start)


class TestClosedEdgeRefuse:
    """Section 7 test 11."""

    def test_cylinder_rim_raises(self):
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
        selector = 'Cyl.top.edge_0'
        start = _law_start_text(part, selector)
        node = part.fillet(selector, radius=1 * mm, name='RimVar')
        _store_radius_end(node, 2.0)
        _assert_exact_refuse(
            part, 'closed', 'RimVar', 1, 2, selector, start)


class TestFirstVertexSwap:
    """Section 7 test 12."""

    def _clockwise_prism(self) -> Part:
        part = Part(
            name='cw',
            units=UnitSystem('mm', 'degree'),
            material=Material.aluminum(),
            registry=ColorRegistry(),
        )

        @part.sketch(part.XY_plane)
        def outline(sk):
            sk.polyline(
                [(0 * mm, 0 * mm), (0 * mm, 20 * mm),
                 (20 * mm, 20 * mm), (20 * mm, 0 * mm)],
                name='p',
            )
            return sk

        part.extrude(outline, depth=20 * mm, name='CW')
        return part

    def _swapped_edge_id(self, part) -> str:
        from kenforma.geometry.face import EDGE_KEY_PLACES

        for face in part.named_faces():
            if face.identifier.endswith(('.fillet',)):
                continue
            for named in face.edges:
                edge = named.occ_edge()
                if edge is None:
                    continue
                lex_start = edge_sort_key(edge)[0]
                first = _first_vertex_xyz(edge)
                first_xyz = (
                    round(first[0], EDGE_KEY_PLACES),
                    round(first[1], EDGE_KEY_PLACES),
                    round(first[2], EDGE_KEY_PLACES),
                )
                if first_xyz != lex_start:
                    return named.identifier
        pytest.fail('no edge with FirstVertex at the lex-larger end')

    def test_section_at_first_vertex_is_the_end_radius(self):
        part = self._clockwise_prism()
        selector = self._swapped_edge_id(part)
        edge = _occ_edge(part, selector)
        node = part.fillet(selector, radius=1 * mm, name='Swap')
        _store_radius_end(node, 3.0)
        shape, _ = _evaluate(part)
        rail = _rail_face(shape)
        first = _first_vertex_xyz(edge)
        radius = _section_radius_mm(rail, first, _edge_direction(edge))
        assert radius == pytest.approx(3.0, abs=1e-3)

    def test_face_fit_prints_stored_order_and_lex_min(self):
        part = self._clockwise_prism()
        selector = self._swapped_edge_id(part)
        start = _law_start_text(part, selector)
        node = part.fillet(selector, radius=1 * mm, name='SwapFit')
        _store_radius_end(node, 25.0)
        _assert_exact_refuse(
            part, 'face-fit', 'SwapFit', 1, 25, selector, start)


class TestFaceFitAcuteAndConcave:
    """Section 7 test 17."""

    def test_triangle_prism_one_to_nineteen_nine(self):
        height = 20.0 * math.sqrt(3.0) / 2.0
        part = Part(
            name='tri',
            units=UnitSystem('mm', 'degree'),
            material=Material.aluminum(),
            registry=ColorRegistry(),
        )

        @part.sketch(part.XY_plane)
        def outline(sk):
            sk.polyline(
                [(0 * mm, 0 * mm), (20 * mm, 0 * mm),
                 (10 * mm, height * mm)],
                name='p',
            )
            return sk

        part.extrude(outline, depth=20 * mm, name='Tri')
        selector = _vertical_edge_ids(part, 'Tri')[0]
        start = _law_start_text(part, selector)
        node = part.fillet(selector, radius=1 * mm, name='Acute')
        _store_radius_end(node, 19.9)
        _assert_exact_refuse(
            part, 'face-fit', 'Acute', 1, 19.9, selector, start)

    def test_l_prism_concave_one_to_twenty_five(self):
        part = Part(
            name='ell',
            units=UnitSystem('mm', 'degree'),
            material=Material.aluminum(),
            registry=ColorRegistry(),
        )

        @part.sketch(part.XY_plane)
        def outline(sk):
            sk.polyline(
                [(0 * mm, 0 * mm), (30 * mm, 0 * mm),
                 (30 * mm, 10 * mm), (10 * mm, 10 * mm),
                 (10 * mm, 30 * mm), (0 * mm, 30 * mm)],
                name='p',
            )
            return sk

        part.extrude(outline, depth=20 * mm, name='L')
        selector = None
        for ident in _vertical_edge_ids(part, 'L'):
            start, _mid, end = edge_sort_key(_occ_edge(part, ident))
            xs = {start[0], end[0]}
            ys = {start[1], end[1]}
            if xs == {10.0} and ys == {10.0}:
                selector = ident
                break
        if selector is None:
            pytest.fail('concave vertical at (10, 10) not found')
        start = _law_start_text(part, selector)
        node = part.fillet(selector, radius=1 * mm, name='Concave')
        _store_radius_end(node, 25.0)
        _assert_exact_refuse(
            part, 'face-fit', 'Concave', 1, 25, selector, start)

    def _l_bracket(self) -> Part:
        part = Part(
            name='ell',
            units=UnitSystem('mm', 'degree'),
            material=Material.aluminum(),
            registry=ColorRegistry(),
        )

        @part.sketch(part.XY_plane)
        def outline(sk):
            sk.polyline(
                [(0 * mm, 0 * mm), (30 * mm, 0 * mm),
                 (30 * mm, 10 * mm), (10 * mm, 10 * mm),
                 (10 * mm, 30 * mm), (0 * mm, 30 * mm)],
                name='p',
            )
            return sk

        part.extrude(outline, depth=20 * mm, name='L')
        return part

    def _top_edge_between(self, part, face_id, a, b) -> str:
        for named in part.named_face(face_id).edges:
            edge = named.occ_edge()
            if edge is None:
                continue
            start, _mid, end = edge_sort_key(edge)
            if {start, end} == {a, b}:
                return named.identifier
        pytest.fail(f'{face_id} edge {a}–{b} not found')

    def test_l_bracket_inner_top_one_to_twelve(self):
        part = self._l_bracket()
        selector = self._top_edge_between(
            part, 'L.top', (10.0, 10.0, 20.0), (30.0, 10.0, 20.0))
        start = _law_start_text(part, selector)
        node = part.fillet(selector, radius=1 * mm, name='LTop')
        _store_radius_end(node, 12.0)
        _assert_exact_refuse(
            part, 'face-fit', 'LTop', 1, 12, selector, start)

    def test_trapezoid_end_exceeds_local_width(self):
        part = Part(
            name='trap',
            units=UnitSystem('mm', 'degree'),
            material=Material.aluminum(),
            registry=ColorRegistry(),
        )

        @part.sketch(part.XY_plane)
        def outline(sk):
            sk.polyline(
                [(0 * mm, 0 * mm), (20 * mm, 0 * mm),
                 (20 * mm, 5 * mm), (0 * mm, 20 * mm)],
                name='p',
            )
            return sk

        part.extrude(outline, depth=20 * mm, name='Trap')
        selector = self._top_edge_between(
            part, 'Trap.top', (0.0, 0.0, 20.0), (20.0, 0.0, 20.0))
        start = _law_start_text(part, selector)
        node = part.fillet(selector, radius=1 * mm, name='TrapVar')
        _store_radius_end(node, 6.0)
        _assert_exact_refuse(
            part, 'face-fit', 'TrapVar', 1, 6, selector, start)

    def _hook(self) -> Part:
        part = Part(
            name='hook',
            units=UnitSystem('mm', 'degree'),
            material=Material.aluminum(),
            registry=ColorRegistry(),
        )

        @part.sketch(part.XY_plane)
        def outline(sk):
            sk.polyline(
                [(0 * mm, 0 * mm), (20 * mm, 0 * mm),
                 (18 * mm, 2 * mm), (-5 * mm, 2 * mm),
                 (-5 * mm, -15 * mm), (30 * mm, -15 * mm),
                 (30 * mm, -5 * mm), (0 * mm, -5 * mm)],
                name='p',
            )
            return sk

        part.extrude(outline, depth=20 * mm, name='Hook')
        return part

    def _assert_two_radius_refuses(self, part, name, end_mm, selector):
        node = part.fillet(selector, radius=1 * mm, name=name)
        _store_radius_end(node, end_mm)
        try:
            FeatureEvaluator(part).evaluate()
        except FeatureBuildError:
            return
        except Exception as exc:  # pragma: no cover
            pytest.fail(
                f'reached as {type(exc).__name__}, not FeatureBuildError: {exc}')
        pytest.fail('evaluate() returned a solid for a refused two-radius fillet')

    def test_hook_top_edge_five_one_to_three(self):
        part = self._hook()
        self._assert_two_radius_refuses(part, 'HookVar', 3.0, 'Hook.top.edge_5')

    def test_hook_top_edge_five_one_to_four_nine(self):
        part = self._hook()
        self._assert_two_radius_refuses(
            part, 'HookVar', 4.9, 'Hook.top.edge_5')

    def test_l_bracket_inner_top_one_to_nine_builds(self):
        part = self._l_bracket()
        selector = self._top_edge_between(
            part, 'L.top', (10.0, 10.0, 20.0), (30.0, 10.0, 20.0))
        assert selector == 'L.top.edge_4'
        node = part.fillet(selector, radius=1 * mm, name='LNine')
        _store_radius_end(node, 9.0)
        shape, _ = _evaluate(part)
        assert _n_solids(shape) == 1
        assert _is_valid(shape)


class TestFaceFitAcuteCornerBuilds:
    """#2797: local width at an end, not the neighbour's full reach."""

    def test_triangle_prism_top_edge_one_to_three_builds(self):
        part = _triangle_prism()
        selector = _top_edge_between(
            part, 'Tri.top', (0.0, 0.0, 20.0), (20.0, 0.0, 20.0))
        edge = _occ_edge(part, selector)
        shape = _assert_two_radius_builds(part, 'TriTop', 3.0, selector, 6)
        _assert_s_law_sections(part, selector, shape, edge=edge)

    def test_parallelogram_prism_top_edge_one_to_three_builds(self):
        part = _parallelogram_prism()
        selector = _top_edge_between(
            part, 'Para.top', (0.0, 0.0, 20.0), (20.0, 0.0, 20.0))
        edge = _occ_edge(part, selector)
        shape = _assert_two_radius_builds(part, 'ParaTop', 3.0, selector, 7)
        _assert_s_law_sections(part, selector, shape, edge=edge)

    def test_drafted_face_top_edge_one_to_three_builds(self):
        part = Part(
            name='draft',
            units=UnitSystem('mm', 'degree'),
            material=Material.aluminum(),
            registry=ColorRegistry(),
        )

        @part.sketch(part.XY_plane)
        def outline(sk):
            sk.polyline(
                [(0 * mm, 0 * mm), (20 * mm, 0 * mm),
                 (20 * mm, 20 * mm), (0 * mm, 20 * mm)],
                name='p',
            )
            return sk

        part.extrude(outline, depth=20 * mm, name='Box')
        part.draft(
            [f'Box.side_{i}' for i in range(4)],
            5 * degree,
            direction='+Z',
            neutral='Box.bottom',
            name='Taper',
        )
        selector = part.named_face('Box.top').edges[0].identifier
        _assert_two_radius_builds(part, 'DraftTop', 3.0, selector, 7)

    def test_d_profile_straight_top_edge_one_to_three_builds(self):
        part = _d_profile()
        selector = _d_chord_selector(part)
        _assert_two_radius_builds(part, 'DChord', 3.0, selector, 5)


class TestFaceFitLocalBound:
    """#2797 round 1: refusals and either-side pairs of the f = 0.10 bound."""

    def test_triangle_top_one_to_fifteen_is_face_fit(self):
        part = _triangle_prism()
        selector = _top_edge_between(
            part, 'Tri.top', (0.0, 0.0, 20.0), (20.0, 0.0, 20.0))
        start = _law_start_text(part, selector)
        node = part.fillet(selector, radius=1 * mm, name='Tri15')
        _store_radius_end(node, 15.0)
        _assert_exact_refuse(
            part, 'face-fit', 'Tri15', 1, 15, selector, start)

    def test_triangle_top_one_to_nineteen_nine_is_face_fit(self):
        part = _triangle_prism()
        selector = _top_edge_between(
            part, 'Tri.top', (0.0, 0.0, 20.0), (20.0, 0.0, 20.0))
        start = _law_start_text(part, selector)
        node = part.fillet(selector, radius=1 * mm, name='Tri199')
        _store_radius_end(node, 19.9)
        _assert_exact_refuse(
            part, 'face-fit', 'Tri199', 1, 19.9, selector, start)

    def test_d_chord_one_to_nine_five_is_face_fit(self):
        part = _d_profile()
        selector = _d_chord_selector(part)
        start = _law_start_text(part, selector)
        node = part.fillet(selector, radius=1 * mm, name='D95')
        _store_radius_end(node, 9.5)
        _assert_exact_refuse(
            part, 'face-fit', 'D95', 1, 9.5, selector, start)

    def test_d_chord_ninety_degree_end_uses_local_not_full_reach(self):
        """OCC: the 90° D-chord end must not use the arc apex (10 mm)."""
        part = _d_profile()
        selector = _d_chord_selector(part)
        start = _law_start_text(part, selector)
        node = part.fillet(selector, radius=1 * mm, name='D99')
        _store_radius_end(node, 9.9)
        _assert_exact_refuse(
            part, 'face-fit', 'D99', 1, 9.9, selector, start)

    def test_triangle_top_just_inside_bound_builds(self):
        part = _triangle_prism()
        selector = _top_edge_between(
            part, 'Tri.top', (0.0, 0.0, 20.0), (20.0, 0.0, 20.0))
        _assert_two_radius_builds(part, 'TriIn', 3.46, selector, 6)

    def test_triangle_top_just_outside_bound_is_face_fit(self):
        part = _triangle_prism()
        selector = _top_edge_between(
            part, 'Tri.top', (0.0, 0.0, 20.0), (20.0, 0.0, 20.0))
        start = _law_start_text(part, selector)
        node = part.fillet(selector, radius=1 * mm, name='TriOut')
        _store_radius_end(node, 3.47)
        _assert_exact_refuse(
            part, 'face-fit', 'TriOut', 1, 3.47, selector, start)

    def test_d_chord_just_inside_bound_builds(self):
        part = _d_profile()
        selector = _d_chord_selector(part)
        _assert_two_radius_builds(part, 'DIn', 5.99, selector, 5)

    def test_d_chord_just_outside_bound_is_face_fit(self):
        part = _d_profile()
        selector = _d_chord_selector(part)
        start = _law_start_text(part, selector)
        node = part.fillet(selector, radius=1 * mm, name='DOut')
        _store_radius_end(node, 6.01)
        _assert_exact_refuse(
            part, 'face-fit', 'DOut', 1, 6.01, selector, start)

    def test_wide_hook_end_just_inside_bound_builds(self):
        part = _wide_hook()
        selector = _top_edge_between(
            part, 'Hook.top', (0.0, 0.0, 20.0), (20.0, 0.0, 20.0))
        _assert_two_radius_builds(part, 'HookIn', 1.9, selector, 11)

    def test_wide_hook_end_just_outside_bound_is_face_fit(self):
        part = _wide_hook()
        selector = _top_edge_between(
            part, 'Hook.top', (0.0, 0.0, 20.0), (20.0, 0.0, 20.0))
        start = _law_start_text(part, selector)
        node = part.fillet(selector, radius=1 * mm, name='HookOut')
        _store_radius_end(node, 2.1)
        _assert_exact_refuse(
            part, 'face-fit', 'HookOut', 1, 2.1, selector, start)


class TestFaceFitEndHelpers:
    """#2797 round 1: probe-OUT, 0.25·L cap, vertex tolerance, zero length."""

    def test_probe_out_sharp_wedge_one_to_three_is_face_fit(self):
        part = _sharp_wedge()
        selector = _top_edge_between(
            part, 'Wedge.top', (0.0, 0.0, 20.0), (20.0, 0.0, 20.0))
        start = _law_start_text(part, selector)
        node = part.fillet(selector, radius=1 * mm, name='WedgeOut')
        _store_radius_end(node, 3.0)
        _assert_exact_refuse(
            part, 'face-fit', 'WedgeOut', 1, 3, selector, start)

    def test_probe_out_raises_typed_exception_at_small_inset(self):
        from kenforma.export import step as step_mod

        part = _sharp_wedge()
        selector = _top_edge_between(
            part, 'Wedge.top', (0.0, 0.0, 20.0), (20.0, 0.0, 20.0))
        edge = _occ_edge(part, selector)
        face = part.named_face('Wedge.top').occ_face()
        station = edge_sort_key(edge)[0]
        inset = step_mod._end_inset_mm(20.0)
        sample = step_mod._inset_station_along_edge(
            edge, station, inset_mm=inset)
        probe = step_mod._end_probe_mm(inset)
        with pytest.raises(step_mod.InFaceDirectionOutError):
            step_mod._in_face_inward_direction(
                face, edge, sample, probe_mm=probe)

    def test_probe_out_fallback_width_is_two_tan_eight(self):
        """KR-A N1: OUT at the apex resamples at f·L; w = 2·tan(8°) ≈ 0.281."""
        from kenforma.export import step as step_mod

        part = _sharp_wedge()
        selector = _top_edge_between(
            part, 'Wedge.top', (0.0, 0.0, 20.0), (20.0, 0.0, 20.0))
        edge = _occ_edge(part, selector)
        face = part.named_face('Wedge.top').occ_face()
        apex = (0.0, 0.0, 20.0)
        width = step_mod._in_face_extent_from_edge(face, edge, apex)
        assert width == pytest.approx(
            2.0 * math.tan(math.radians(8.0)), abs=1e-3)

    def test_inset_cap_is_quarter_edge_on_a_short_edge(self):
        from kenforma.export import step as step_mod

        # L = 20 mm and 20 m keep the 0.05 / 0.0025·L formula.
        # L < 1 mm is clamped at 0.5·f·L (#2893 item 5).
        assert step_mod._end_inset_mm(0.1) == pytest.approx(0.005)
        assert step_mod._end_inset_mm(20.0) == pytest.approx(0.05)
        assert step_mod._end_inset_mm(20000.0) == pytest.approx(50.0)
        assert step_mod._end_inset_mm(0.02) == pytest.approx(0.001)
        assert step_mod._end_inset_mm(0.2) == pytest.approx(0.01)

    def test_runoff_station_is_clamped_at_quarter_edge(self):
        """Kernel 5897744989: f·L is clamped at 0.25·L."""
        from kenforma.export import step as step_mod

        part = _cube()
        edge = _occ_edge(part, 'Box.top.edge_0')
        station = edge_sort_key(edge)[0]
        other = edge_sort_key(edge)[2]
        length = step_mod._edge_length_mm(edge)
        assert length == pytest.approx(20.0)
        sample = step_mod._inset_station_along_edge(
            edge, station, inset_mm=0.80 * length)
        expected = (
            station[0] + 0.25 * (other[0] - station[0]),
            station[1] + 0.25 * (other[1] - station[1]),
            station[2] + 0.25 * (other[2] - station[2]),
        )
        assert sample == pytest.approx(expected, abs=1e-9)

    def test_end_vertex_uses_occ_tolerance_not_raw_xyz(self):
        from OCC.Core.BRep import BRep_Builder, BRep_Tool
        from OCC.Core.TopAbs import TopAbs_EDGE
        from OCC.Core.TopExp import TopExp_Explorer, topexp
        from OCC.Core.TopoDS import topods

        from kenforma.export import step as step_mod

        part = _cube()
        edge = _occ_edge(part, 'Box.top.edge_0')
        vertex = topexp.FirstVertex(edge)
        BRep_Builder().UpdateVertex(vertex, 1e-3)
        point = BRep_Tool.Pnt(vertex)
        # 5e-5 mm is 50× the old 1e-6 xyz epsilon and inside a 1e-3
        # vertex tolerance (BRep_Tool.Tolerance). A raw xyz match
        # would miss this station and skip the end rule.
        offset = (point.X() + 5e-5, point.Y(), point.Z())
        found = step_mod._end_vertex_at_station(edge, offset)
        assert found is not None
        assert found.IsSame(vertex)
        outside = (point.X() + 2e-3, point.Y(), point.Z())
        assert step_mod._end_vertex_at_station(edge, outside) is None

        face = part.named_face('Box.top').occ_face()
        sharing = 0
        walk = TopExp_Explorer(face, TopAbs_EDGE)
        while walk.More():
            other = topods.Edge(walk.Current())
            if (not other.IsSame(edge)
                    and step_mod._edge_has_vertex(other, vertex)):
                sharing += 1
            walk.Next()
        assert sharing >= 1

    def test_zero_length_edge_is_feature_build_error(self, monkeypatch):
        from kenforma.export import step as step_mod

        monkeypatch.setattr(step_mod, '_edge_length_mm', lambda edge: 0.0)
        part = _cube()
        node = part.fillet('Box.top.edge_0', radius=1 * mm, name='Zero')
        _store_radius_end(node, 3.0)
        with pytest.raises(FeatureBuildError, match='zero length'):
            FeatureEvaluator(part).evaluate()

    def test_edge_length_is_curve_length_not_chord(self):
        from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
        from OCC.Core.GeomAbs import GeomAbs_Circle
        from OCC.Core.TopExp import topexp

        from kenforma.export import step as step_mod

        part = _d_profile()
        arc = None
        for named in part.named_face('D.top').edges:
            edge = named.occ_edge()
            if edge is None:
                continue
            if BRepAdaptor_Curve(edge).GetType() == GeomAbs_Circle:
                arc = edge
                break
        if arc is None:
            pytest.fail('D.top arc edge not found')
        length = step_mod._edge_length_mm(arc)
        first, last = step_mod._edge_end_xyz(arc)
        chord = math.sqrt(
            (last[0] - first[0]) ** 2
            + (last[1] - first[1]) ** 2
            + (last[2] - first[2]) ** 2)
        assert chord == pytest.approx(20.0, abs=1e-6)
        assert length == pytest.approx(math.pi * 10.0, rel=1e-6)
        station = step_mod._vertex_xyz(topexp.FirstVertex(arc))
        sample = step_mod._inset_station_along_edge(
            arc, station, inset_mm=0.10 * length)
        assert sample[0] ** 2 + sample[1] ** 2 == pytest.approx(100.0, abs=1e-4)
        assert abs(sample[1]) > 1.0

    def test_non_positive_probe_is_feature_build_error(self):
        from kenforma.export import step as step_mod

        part = _cube()
        edge = _occ_edge(part, 'Box.top.edge_0')
        face = part.named_face('Box.top').occ_face()
        station = edge_sort_key(edge)[0]
        with pytest.raises(FeatureBuildError, match='probe length'):
            step_mod._in_face_inward_direction(
                face, edge, station, probe_mm=0.0)
        with pytest.raises(FeatureBuildError, match='probe length'):
            step_mod._in_face_inward_direction(
                face, edge, station, probe_mm=-0.01)


class TestNotPlanarRefuse:
    """S1: §2.4 not-planar sentence on a D-profile arc edge."""

    def test_d_profile_arc_edge_is_not_planar(self):
        part = Part(
            name='dee',
            units=UnitSystem('mm', 'degree'),
            material=Material.aluminum(),
            registry=ColorRegistry(),
        )

        @part.sketch(part.XY_plane)
        def outline(sk):
            a = sk.point(-10 * mm, 0 * mm)
            b = sk.point(10 * mm, 0 * mm)
            sk.line(a, b, name='chord')
            sk.arc(
                sk.point(0 * mm, 0 * mm), 10 * mm,
                start_angle=0 * degree, sweep_angle=180 * degree,
                name='round',
            )
            return sk

        part.extrude(outline, depth=20 * mm, name='D')
        selector = None
        from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
        from OCC.Core.GeomAbs import GeomAbs_Circle

        for named in part.named_face('D.top').edges:
            edge = named.occ_edge()
            if edge is None:
                continue
            if BRepAdaptor_Curve(edge).GetType() == GeomAbs_Circle:
                selector = named.identifier
                break
        if selector is None:
            pytest.fail('D.top arc edge not found')
        start = _law_start_text(part, selector)
        node = part.fillet(selector, radius=1 * mm, name='DArc')
        _store_radius_end(node, 3.0)
        _assert_exact_refuse(
            part, 'not-planar', 'DArc', 1, 3, selector, start)


class TestStoredEndRadiusGuard:
    """N1: evaluator refuses a stored end that is zero, negative or non-finite."""

    def _refuse_end(self, end_mm):
        part = _cube()
        selector = 'Box.top.edge_0'
        start = _law_start_text(part, selector)
        node = part.fillet(selector, radius=1 * mm, name='Pinch')
        node.params['radius_end_si'] = float(end_mm) / 1000.0
        try:
            FeatureEvaluator(part).evaluate()
        except FeatureBuildError as exc:
            text = str(exc)
            assert text.startswith(
                "'Pinch': OpenCASCADE could not build the two-radius fillet "
                f"of 1 mm to {end_mm:g} mm on 'Box.top.edge_0' — "
            )
            assert (
                'the stored end radius must be a finite positive length'
                in text
            )
            assert text.endswith(f'Start of the law is {start} mm.')
            return
        except Exception as exc:  # pragma: no cover
            pytest.fail(
                f'reached as {type(exc).__name__}, not FeatureBuildError: {exc}')
        pytest.fail(f'stored end {end_mm} exported a solid')

    def test_zero_end_is_refused(self):
        self._refuse_end(0.0)

    def test_negative_end_is_refused(self):
        self._refuse_end(-1.0)

    def test_nan_end_is_refused(self):
        self._refuse_end(float('nan'))

    def test_inf_end_is_refused(self):
        self._refuse_end(float('inf'))


class TestOneEdgeOnly:
    """OCC: refuse a stored end radius unless the feature has exactly one edge."""

    def test_whole_face_stored_end_is_refused(self):
        part = _cube()
        node = part.fillet('Box.top', radius=1 * mm, name='FaceVar')
        _store_radius_end(node, 3.0)
        try:
            FeatureEvaluator(part).evaluate()
        except FeatureBuildError as exc:
            assert 'a two-radius pair applies to one named edge' in str(exc)
            assert '1 mm to 3 mm' in str(exc)
            return
        except Exception as exc:  # pragma: no cover
            pytest.fail(
                f'reached as {type(exc).__name__}, not FeatureBuildError: {exc}')
        pytest.fail('whole-face stored end exported a two-radius solid')

    def test_two_distinct_edges_stored_end_is_refused(self):
        part = _cube()
        node = part.fillet(
            ['Box.top.edge_0', 'Box.top.edge_1'],
            radius=1 * mm, name='TwoVar',
        )
        _store_radius_end(node, 3.0)
        try:
            FeatureEvaluator(part).evaluate()
        except FeatureBuildError as exc:
            assert 'a two-radius pair applies to one named edge' in str(exc)
            return
        except Exception as exc:  # pragma: no cover
            pytest.fail(
                f'reached as {type(exc).__name__}, not FeatureBuildError: {exc}')
        pytest.fail('multi-edge stored end exported a two-radius solid')


class TestOutwardNormalAngleRaises:
    """OCC: undefined normals raise; they do not fall back to 90 degrees."""

    def test_undefined_normal_raises(self, monkeypatch):
        from kenforma.export import step as step_mod

        monkeypatch.setattr(
            step_mod, '_outward_normal_at_station', lambda *a, **k: None)
        with pytest.raises(RuntimeError, match='undefined'):
            step_mod._outward_normal_angle(
                object(), object(), object(), (0.0, 0.0, 0.0))


class TestSuppressTwoRadius:
    """Section 7 test 14."""

    def test_suppressed_two_radius_is_skipped_then_restored(self):
        part = _cube()
        node = part.fillet(
            'Box.top.edge_0', radius=(1 * mm, 3 * mm), name='Var',
        )
        part.suppress(node)
        shape, warnings = _evaluate(part)
        assert _n_unique_faces(shape) == 6
        assert _volume(shape) == pytest.approx(8000.0, abs=0.01)
        assert warnings == []
        part.unsuppress(node)
        shape, warnings = _evaluate(part)
        assert _is_valid(shape)
        assert _n_unique_faces(shape) == 7
        version = _occ_version()
        if version in PINNED_OCC:
            assert _volume(shape) == pytest.approx(VOLUME_1_TO_3, abs=0.01)
        else:
            assert _volume(shape) == pytest.approx(VOLUME_1_TO_3, rel=1e-5)


class TestShippedExample:
    def test_variable_radius_fillet_example_volume(self):
        # Volume does not pin law direction: 1→3 and 3→1 match.
        from kenforma.runner import KenformaRunner
        from pathlib import Path

        path = Path(__file__).resolve().parent.parent / 'examples' / 'variable_radius_fillet.kenforma'
        result = KenformaRunner().run(str(path))
        assert result.part is not None
        shape, warnings = _evaluate(result.part)
        assert _is_valid(shape)
        assert warnings == []
        version = _occ_version()
        if version in PINNED_OCC:
            assert _volume(shape) == pytest.approx(VOLUME_1_TO_3, abs=0.01)
        else:
            assert _volume(shape) == pytest.approx(VOLUME_1_TO_3, rel=1e-5)


def _angle_wedge(angle_deg: float, side_mm: float = 20.0):
    """Right triangle: in-plane angle ``angle_deg`` at the origin."""
    height = side_mm * math.tan(math.radians(angle_deg))
    part = Part(
        name='wedge',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    side = side_mm * mm

    @part.sketch(part.XY_plane)
    def outline(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (side, 0 * mm),
             (side, height * mm)],
            name='p',
        )
        return sk

    part.extrude(outline, depth=side, name='Wedge')
    return part


def _sawtooth_prism():
    """Non-overlapping C-shape: 20 mm named edge, far wall at y = 6.

    Vertex-sharing hits at (20, 0) are dropped; the far hit is the
    inner wall at y = 6 (#2893 item 9). The old tooth-then-gap
    profile overlapped y = 0 for x ∈ [16, 20].
    """
    part = Part(
        name='saw',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane)
    def outline(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (20 * mm, 0 * mm),
             (16 * mm, 4 * mm), (10 * mm, 4 * mm),
             (10 * mm, 6 * mm), (30 * mm, 6 * mm),
             (30 * mm, 10 * mm), (-5 * mm, 10 * mm),
             (-5 * mm, -5 * mm), (0 * mm, -5 * mm)],
            name='p',
        )
        return sk

    part.extrude(outline, depth=20 * mm, name='Saw')
    return part


def _metre_acute_plate():
    """1 m edge, 10 mm 60° neighbour at the origin, 200 mm body (#2893 item 8).

    f·L = 100 mm on this edge, so the runoff station sits past the
    short neighbour and into the wide body.
    """
    part = Part(
        name='metre',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane)
    def outline(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (1000 * mm, 0 * mm),
             (1000 * mm, 200 * mm), (0 * mm, 200 * mm),
             (5 * mm, 8.660254037844 * mm)],
            name='p',
        )
        return sk

    part.extrude(outline, depth=50 * mm, name='Plate')
    return part


def _scaled_two_radius(part, selector, start_mm, end_mm, name):
    part.fillet(
        selector,
        radius=(start_mm * mm, end_mm * mm),
        name=name,
    )


def _assert_unfilleted_valid(part):
    shape, warnings = _evaluate(part)
    assert _n_solids(shape) == 1
    assert _is_valid(shape)
    assert warnings == []
    return shape


def _raw_prism(xy_points, height_mm):
    """Closed polygonal prism; ``xy_points`` is CCW in mm, +Z extrusion."""
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakePolygon,
    )
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCC.Core.gp import gp_Pnt, gp_Vec

    poly = BRepBuilderAPI_MakePolygon()
    for x, y in xy_points:
        poly.Add(gp_Pnt(float(x), float(y), 0.0))
    poly.Close()
    if not poly.IsDone():
        pytest.fail('step-at-start polygon failed')
    face = BRepBuilderAPI_MakeFace(poly.Wire())
    if not face.IsDone():
        pytest.fail('step-at-start face failed')
    prism = BRepPrimAPI_MakePrism(face.Face(), gp_Vec(0.0, 0.0, height_mm))
    if not prism.IsDone():
        pytest.fail('step-at-start prism failed')
    return prism.Shape()


def _stepped_start_prism(length_mm):
    """KR-A step_end.py: all-small L-cube, low step 0.05·L for x < 0.12·L."""
    L = float(length_mm)
    return _raw_prism(
        [(0.0, 0.0), (L, 0.0), (L, L),
         (0.12 * L, L), (0.12 * L, 0.05 * L), (0.0, 0.05 * L)],
        L,
    )


def _stepped_start_block(length_mm, body_mm=20.0):
    """Same step as ``_stepped_start_prism``, 20 mm body so named edges bind."""
    L = float(length_mm)
    H = float(body_mm)
    part = Part(
        name='step',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane)
    def outline(sk):
        sk.polyline(
            [(0 * mm, 0 * mm), (L * mm, 0 * mm),
             (L * mm, H * mm), (0.12 * L * mm, H * mm),
             (0.12 * L * mm, 0.05 * L * mm), (0 * mm, 0.05 * L * mm)],
            name='p',
        )
        return sk

    part.extrude(outline, depth=H * mm, name='Step')
    return part


def _pts_match(a, b, eps=1e-4) -> bool:
    return all(abs(a[i] - b[i]) <= eps for i in range(3))


def _base_top_edge(solid, length_mm):
    """Top-face edge along y = 0 from (0, 0, L) to (L, 0, L)."""
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    L = float(length_mm)
    a = (0.0, 0.0, L)
    b = (L, 0.0, L)
    walk = TopExp_Explorer(solid, TopAbs_EDGE)
    while walk.More():
        edge = topods.Edge(walk.Current())
        start, _mid, end = edge_sort_key(edge)
        if ((_pts_match(start, a) and _pts_match(end, b))
                or (_pts_match(start, b) and _pts_match(end, a))):
            return edge
        walk.Next()
    pytest.fail(f'step-at-start top edge 0–{L} not found')


def _adjacent_faces(solid, edge):
    from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE
    from OCC.Core.TopExp import topexp
    from OCC.Core.TopTools import TopTools_IndexedDataMapOfShapeListOfShape

    ancestors = TopTools_IndexedDataMapOfShapeListOfShape()
    topexp.MapShapesAndAncestors(solid, TopAbs_EDGE, TopAbs_FACE, ancestors)
    faces = ancestors.FindFromKey(edge)
    if faces.Size() != 2:
        pytest.fail(f'expected two adjacent faces, got {faces.Size()}')
    return faces.First(), faces.Last()


class _Named:
    def __init__(self, name):
        self.name = name


class TestIssue2893EndStationFollowups:
    """#2893 leftover from #2761 / #2880 / #2797."""

    def test_abscissa_walk_failure_is_not_zero_length(self, monkeypatch):
        from OCC.Core.GCPnts import GCPnts_AbscissaPoint as RealAbscissa
        import OCC.Core.GCPnts as gcpnts

        from kenforma.export import step as step_mod

        class _FailWalk:
            Length = staticmethod(RealAbscissa.Length)

            def __init__(self, *args, **kwargs):
                pass

            def IsDone(self):
                return False

            def Parameter(self):
                raise AssertionError('Parameter() on a failed abscissa walk')

        monkeypatch.setattr(gcpnts, 'GCPnts_AbscissaPoint', _FailWalk)
        part = _cube()
        edge = _occ_edge(part, 'Box.top.edge_0')
        station = edge_sort_key(edge)[0]
        with pytest.raises(FeatureBuildError, match='abscissa walk') as caught:
            step_mod._inset_station_along_edge(
                edge, station, inset_mm=0.05)
        assert 'zero length' not in str(caught.value)

    @pytest.mark.parametrize('side_mm', [2.0, 20.0, 1000.0])
    def test_triangle_one_to_three_must_build_at_scale(self, side_mm):
        part = _triangle_prism(side_mm)
        selector = _triangle_base_selector(part)
        scale = side_mm / 20.0
        _scaled_two_radius(
            part, selector, 1.0 * scale, 3.0 * scale, 'TriScale')
        shape, warnings = _evaluate(part)
        assert _n_solids(shape) == 1
        assert _is_valid(shape)
        assert warnings == []
        assert _n_unique_faces(shape) == 6

    @pytest.mark.parametrize('side_mm', [2.0, 20.0, 1000.0])
    def test_triangle_one_to_fifteen_refuses_at_scale(self, side_mm):
        part = _triangle_prism(side_mm)
        selector = _triangle_base_selector(part)
        scale = side_mm / 20.0
        start = _law_start_text(part, selector)
        _scaled_two_radius(
            part, selector, 1.0 * scale, 15.0 * scale, 'TriRefuse')
        _assert_exact_refuse(
            part, 'face-fit', 'TriRefuse',
            1.0 * scale, 15.0 * scale, selector, start)

    def test_point_two_mm_triangle_one_to_three_builds(self):
        """#3461: 0.2 mm triangle, 20 mm extrusion so the named edge binds."""
        unfilleted = _triangle_prism(0.2, height_mm=20.0)
        _assert_unfilleted_valid(unfilleted)
        part = _triangle_prism(0.2, height_mm=20.0)
        selector = _triangle_base_selector(part)
        assert _occ_edge(part, selector) is not None
        scale = 0.2 / 20.0
        _scaled_two_radius(
            part, selector, 1.0 * scale, 3.0 * scale, 'TriSmall')
        shape, warnings = _evaluate(part)
        assert _n_solids(shape) == 1
        assert _is_valid(shape)
        assert warnings == []

    def test_point_two_mm_triangle_one_to_fifteen_is_face_fit(self):
        """#3461: 0.2 mm triangle refuse, same named-edge path as 1→3."""
        unfilleted = _triangle_prism(0.2, height_mm=20.0)
        _assert_unfilleted_valid(unfilleted)
        part = _triangle_prism(0.2, height_mm=20.0)
        selector = _triangle_base_selector(part)
        assert _occ_edge(part, selector) is not None
        scale = 0.2 / 20.0
        start = _law_start_text(part, selector)
        _scaled_two_radius(
            part, selector, 1.0 * scale, 15.0 * scale, 'TriSmallRefuse')
        _assert_exact_refuse(
            part, 'face-fit', 'TriSmallRefuse',
            1.0 * scale, 15.0 * scale, selector, start)

    def test_f_is_conservative_on_d_chord_and_wedges(self, monkeypatch):
        """#2893 item 7: face-fit refuses at or before OCC fails.

        13-point grid (steps=12): d-chord 4–8 pin 6.01 is grid 6.0;
        60° triangle 2.5–4 pin 3.47 is grid 3.5. Face-fit is the
        ``r*tan(alpha/2)`` sentence. OCC is scanned to occ_hi so a
        pinned version cannot skip with ``r_occ is None``, then
        refined at 0.25 mm inside the coarse cell (#3461 / QA2 N2).
        """
        from kenforma.export import step as step_mod

        cases = [
            # label, factory, selector, fit_lo, fit_hi, occ_hi
            ('d-chord', _d_profile, _d_chord_selector, 4.0, 8.0, 50.0),
            ('60° triangle', lambda: _triangle_prism(),
             lambda p: _top_edge_between(
                 p, 'Tri.top', (0.0, 0.0, 20.0), (20.0, 0.0, 20.0)),
             2.5, 4.0, 50.0),
            ('30° wedge', lambda: _angle_wedge(30.0),
             lambda p: _top_edge_between(
                 p, 'Wedge.top', (0.0, 0.0, 20.0), (20.0, 0.0, 20.0)),
             1.0, 20.0, 50.0),
            ('45° wedge', lambda: _angle_wedge(45.0),
             lambda p: _top_edge_between(
                 p, 'Wedge.top', (0.0, 0.0, 20.0), (20.0, 0.0, 20.0)),
             1.0, 20.0, 50.0),
            ('75° wedge', lambda: _angle_wedge(75.0),
             lambda p: _top_edge_between(
                 p, 'Wedge.top', (0.0, 0.0, 20.0), (20.0, 0.0, 20.0)),
             1.0, 20.0, 50.0),
        ]
        measured = []
        pinned = (
            _occ_version() in PINNED_OCC
            or _occ_version().startswith('8.0.1')
            or _occ_version().startswith('7.9.')
        )
        for label, factory, selector_of, lo, fit_hi, occ_hi in cases:
            r_fit = self._first_face_fit_refuse(
                factory, selector_of, lo, fit_hi)
            r_occ = self._first_occ_fail(
                monkeypatch, step_mod, factory, selector_of, lo, occ_hi)
            measured.append((label, r_fit, r_occ))
            assert r_fit is not None, (
                f'{label}: face-fit never refused; recorded '
                f'(r_fit, r_occ)=({r_fit}, {r_occ})'
            )
            if pinned:
                assert r_occ is not None, (
                    f'{label}: OCC never failed in [{lo}, {occ_hi}] '
                    f'on pinned {_occ_version()}; recorded '
                    f'(r_fit, r_occ)=({r_fit}, {r_occ})'
                )
        assert [row[0] for row in measured] == [
            'd-chord', '60° triangle', '30° wedge', '45° wedge', '75° wedge']
        by_label = {label: (r_fit, r_occ) for label, r_fit, r_occ in measured}
        d_fit, d_occ = by_label['d-chord']
        tri_fit, tri_occ = by_label['60° triangle']
        assert d_fit == pytest.approx(6.01, abs=0.05)
        assert tri_fit == pytest.approx(3.47, abs=0.05)
        # Conservative pin is D-chord and the 60° triangle. Wedge
        # r_occ is recorded (a 30° wedge can fail OCC first).
        if d_occ is not None:
            assert d_fit <= d_occ + 1e-9, (
                f'd-chord: face-fit r={d_fit} later than OCC r={d_occ}')
        if tri_occ is not None:
            assert tri_fit <= tri_occ + 1e-9, (
                f'60° triangle: face-fit r={tri_fit} later than OCC r={tri_occ}')

    def _first_face_fit_refuse(self, factory, selector_of, lo, hi, steps=12):
        for i in range(steps + 1):
            r = lo + (hi - lo) * i / steps
            part = factory()
            selector = selector_of(part)
            _scaled_two_radius(part, selector, 1.0, r, 'Probe')
            try:
                FeatureEvaluator(part).evaluate()
            except FeatureBuildError as exc:
                if 'r*tan(alpha/2)' in str(exc):
                    return r
        return None

    def _occ_fails_at(self, factory, selector_of, r):
        part = factory()
        selector = selector_of(part)
        _scaled_two_radius(part, selector, 1.0, r, 'OccProbe')
        try:
            shape, _ = _evaluate(part)
        except FeatureBuildError:
            return True
        return not _is_valid(shape)

    def _first_occ_fail(
            self, monkeypatch, step_mod, factory, selector_of, lo, hi,
            steps=12, refine_mm=0.25):
        original = step_mod._refuse_two_radius_if_unfit
        monkeypatch.setattr(
            step_mod, '_refuse_two_radius_if_unfit', lambda *a, **k: None)
        last = None
        prev = None
        try:
            for i in range(steps + 1):
                r = lo + (hi - lo) * i / steps
                if self._occ_fails_at(factory, selector_of, r):
                    last = r
                    break
                prev = r
            if last is None or prev is None or refine_mm <= 0:
                return last
            n = max(1, int(round((last - prev) / refine_mm)))
            for i in range(1, n + 1):
                r = prev + (last - prev) * i / n
                if self._occ_fails_at(factory, selector_of, r):
                    return r
        finally:
            monkeypatch.setattr(
                step_mod, '_refuse_two_radius_if_unfit', original)
        return last

    def test_metre_edge_with_short_acute_neighbour(self):
        """Item 8. End width is the far hit on (0, 200)–(5, 8.66).

        1→15 setback 15 mm sits inside that width and must build.
        1→250 does not.
        """
        from kenforma.export import step as step_mod

        unfilleted = _metre_acute_plate()
        _assert_unfilleted_valid(unfilleted)
        part = _metre_acute_plate()
        selector = _top_edge_between(
            part, 'Plate.top', (0.0, 0.0, 50.0), (1000.0, 0.0, 50.0))
        edge = _occ_edge(part, selector)
        face = part.named_face('Plate.top').occ_face()
        origin = (0.0, 0.0, 50.0)
        length = step_mod._edge_length_mm(edge)
        assert length == pytest.approx(1000.0)
        inset = step_mod._end_inset_mm(length)
        slant = 200.0 - (200.0 - 8.660254037844) * (inset / 5.0)
        width_end = step_mod._in_face_extent_from_edge(face, edge, origin)
        assert width_end == pytest.approx(slant, abs=1.0)
        width_mid = step_mod._in_face_extent_from_edge(
            face, edge, (500.0, 0.0, 50.0))
        assert width_mid == pytest.approx(200.0, abs=0.5)
        end_vertex = step_mod._end_vertex_at_station(edge, origin)
        width_runoff = step_mod._local_width_at_runoff_fraction(
            face, edge, origin, end_vertex, length,
            step_mod._end_probe_mm(inset))
        assert width_runoff == pytest.approx(200.0, abs=0.5)
        _scaled_two_radius(part, selector, 1.0, 15.0, 'MetreVar')
        shape, warnings = _evaluate(part)
        assert _is_valid(shape)
        assert _n_solids(shape) == 1
        assert warnings == []
        refuse = _metre_acute_plate()
        selector = _top_edge_between(
            refuse, 'Plate.top', (0.0, 0.0, 50.0), (1000.0, 0.0, 50.0))
        start = _law_start_text(refuse, selector)
        _scaled_two_radius(refuse, selector, 1.0, 250.0, 'MetreBig')
        _assert_exact_refuse(
            refuse, 'face-fit', 'MetreBig', 1.0, 250.0, selector, start)

    def test_sawtooth_far_hit_across_the_gap_is_pinned(self):
        from kenforma.export import step as step_mod

        unfilleted = _sawtooth_prism()
        _assert_unfilleted_valid(unfilleted)
        part = _sawtooth_prism()
        selector = _top_edge_between(
            part, 'Saw.top', (0.0, 0.0, 20.0), (20.0, 0.0, 20.0))
        edge = _occ_edge(part, selector)
        face = part.named_face('Saw.top').occ_face()
        end = (20.0, 0.0, 20.0)
        width = step_mod._in_face_extent_from_edge(face, edge, end)
        assert width == pytest.approx(6.0, abs=0.15)
        start = _law_start_text(part, selector)
        _scaled_two_radius(part, selector, 1.0, 12.0, 'SawVar')
        _assert_exact_refuse(
            part, 'face-fit', 'SawVar', 1.0, 12.0, selector, start)

    def test_hook_end_station_alone_decides(self):
        from kenforma.export import step as step_mod

        part = _wide_hook()
        selector = _top_edge_between(
            part, 'Hook.top', (0.0, 0.0, 20.0), (20.0, 0.0, 20.0))
        edge = _occ_edge(part, selector)
        face_top = part.named_face('Hook.top').occ_face()
        start_xyz = edge_sort_key(edge)[0]
        end_xyz = edge_sort_key(edge)[2]
        mid_xyz = (
            0.5 * (start_xyz[0] + end_xyz[0]),
            0.5 * (start_xyz[1] + end_xyz[1]),
            0.5 * (start_xyz[2] + end_xyz[2]),
        )
        w_start = step_mod._in_face_extent_from_edge(
            face_top, edge, start_xyz)
        w_mid = step_mod._in_face_extent_from_edge(face_top, edge, mid_xyz)
        w_end = step_mod._in_face_extent_from_edge(face_top, edge, end_xyz)
        assert w_end == pytest.approx(2.0, abs=0.15)
        assert w_mid > 2.1
        assert w_start > 2.1
        start = _law_start_text(part, selector)
        _scaled_two_radius(part, selector, 1.0, 2.1, 'HookEnd')
        _assert_exact_refuse(
            part, 'face-fit', 'HookEnd', 1, 2.1, selector, start)

    def test_raw_all_small_step_prism_is_face_fit(self):
        """#3461 N1: one all-small L-cube (L = 0.2 mm), raw OCC.

        Named edges do not bind on an all-small prism. Keeps the
        pre-#3461 ``_stepped_start_prism`` path next to the 20 mm
        named-edge pins.
        """
        from OCC.Core.TopExp import topexp
        from OCC.Core.TopoDS import topods

        from kenforma.export import step as step_mod

        L = 0.2
        solid = _stepped_start_prism(L)
        assert _n_solids(solid) == 1
        assert _is_valid(solid)
        edge = _base_top_edge(solid, L)
        start_xyz = min(
            step_mod._vertex_xyz(topexp.FirstVertex(edge)),
            step_mod._vertex_xyz(topexp.LastVertex(edge)),
        )
        face_a, face_b = _adjacent_faces(solid, edge)
        widths = [
            step_mod._in_face_extent_from_edge(
                topods.Face(face), edge, start_xyz)
            for face in (face_a, face_b)
        ]
        width = min(widths)
        assert width == pytest.approx(0.05 * L, rel=0.15, abs=1e-4)
        r0, r1 = 0.08 * L, 0.1 * L
        host = _cube()
        expected = step_mod._two_radius_face_fit_sentence(
            'StepVar', r0, r1, 'raw-step', edge)
        with pytest.raises(FeatureBuildError) as caught:
            FeatureEvaluator(host)._build_two_radius_fillet(
                _Named('StepVar'), 'raw-step', solid, [edge], r0, r1)
        assert str(caught.value) == expected

    @pytest.mark.parametrize('length_mm', [0.02, 0.1, 0.2])
    def test_named_sub_mm_step_on_a_large_body_is_face_fit(self, length_mm):
        """KR-A S1 / #3461: 0.02 / 0.1 / 0.2 mm named edge on a 20 mm body.

        Low step of 0.05·L for x < 0.12·L at the start vertex.
        r_start = 0.08·L, r_end = 0.1·L. Production Part.fillet path;
        no private ``_build_two_radius_fillet``. L = 0.02 mm is the
        #3461 pin below the previous 0.1 / 0.2 mm cases.
        """
        from kenforma.export import step as step_mod

        length = float(length_mm)
        unfilleted = _stepped_start_block(length)
        _assert_unfilleted_valid(unfilleted)
        part = _stepped_start_block(length)
        selector = _top_edge_between(
            part, 'Step.top',
            (0.0, 0.0, 20.0), (length, 0.0, 20.0))
        edge = _occ_edge(part, selector)
        assert edge is not None
        assert step_mod._edge_length_mm(edge) == pytest.approx(length)
        face = part.named_face('Step.top').occ_face()
        width = step_mod._in_face_extent_from_edge(
            face, edge, (0.0, 0.0, 20.0))
        assert width == pytest.approx(0.05 * length, rel=0.15, abs=1e-4)
        start = _law_start_text(part, selector)
        r0, r1 = 0.08 * length, 0.1 * length
        _scaled_two_radius(part, selector, r0, r1, 'StepVar')
        _assert_exact_refuse(
            part, 'face-fit', 'StepVar', r0, r1, selector, start)
