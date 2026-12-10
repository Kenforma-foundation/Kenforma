"""OCC geometry for ``Part.fillet_variable``.

A two-station ``[(0, 1 mm), (1, 3 mm)]`` is the same
``TColgp_Array1OfPnt2d`` law the two-radius path measured as
``Add(Array1OfPnt2d{(0,1),(1,3)}, E)`` — volume **7981.04747 mm³**.
A three-station 2–4–2 law builds a valid 7-face solid whose volume
sits between the constant-4 mm and constant-2 mm cubes.

B1: ``u=0`` is the lex-min endpoint, mapped onto
``TopExp.FirstVertex(edge, True)``. Asymmetric-law tests measure the
rail width at each end on a plain edge and on ``edge.Reversed()``.
"""

from __future__ import annotations

import os
import pickle
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest


pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required')

from kenforma.color import ColorRegistry
from kenforma.export.step import FeatureEvaluator
from kenforma.geometry.face import edge_sort_key
from kenforma.part import FeatureNode, Material, Part
from kenforma.part._fillet_variable import (
    CLOSED_EDGE, PREFIX, RADIUS_TOO_LARGE, STALE_EDGE_HINT, TANGENT_CHAIN,
    stale_edge_message,
)
from kenforma.units import UnitSystem, mm

_STALE_AUTHORING = (
    "Part.fillet_variable cannot use 'Box.top.edge_0': "
    "it is not an edge on the solid now. "
    "Fillet a different edge, or apply this variable-radius fillet "
    "before any other fillet or chamfer on the same edge."
)
_STALE_EVALUATE = (
    "'Var': Part.fillet_variable cannot use 'Box.top.edge_0': "
    "it is not an edge on the solid now. "
    "Fillet a different edge, or apply this variable-radius fillet "
    "before any other fillet or chamfer on the same edge."
)
_STALE_STEP = f'Feature evaluation failed: {_STALE_EVALUATE}'


PINNED_OCC = {'7.9.0', '8.0.1', '8.0.1.2'}
VOLUME_1_TO_3 = 7981.04747
VOLUME_CONSTANT_2 = 7982.831853
VOLUME_CONSTANT_4 = 7931.327412
ASYM = [(0.0, 1 * mm), (0.3, 3 * mm), (1.0, 1.5 * mm)]
ASYM_SI = [[0.0, 0.001], [0.3, 0.003], [1.0, 0.0015]]


def _occ_version() -> str:
    import OCC
    return OCC.VERSION


def _cube():
    part = Part(
        name='block',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane)
    def outline(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (20 * mm, 0 * mm),
            (20 * mm, 20 * mm), (0 * mm, 20 * mm),
        ], name='p')
        return sk

    part.extrude(outline, depth=20 * mm, name='Box')
    return part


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


def _bbox(shape):
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib

    box = Bnd_Box()
    brepbndlib.Add(shape, box)
    return box.Get()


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


def _assert_s_law_volume(volume: float) -> None:
    if _occ_version() in PINNED_OCC:
        assert volume == pytest.approx(VOLUME_1_TO_3, abs=0.01)
        return
    assert volume == pytest.approx(VOLUME_1_TO_3, rel=1e-5)


def _occ_edge(part, identifier: str):
    face_id, _, index_text = identifier.rpartition('.edge_')
    edges = part.named_face(face_id).edges
    return edges[int(index_text)].occ_edge()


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


def _end_widths_mm(shape, edge, inset: float = 0.02):
    """Local fillet radius near the lex-min and lex-max ends."""
    rail = _rail_face(shape)
    start, _middle, end = edge_sort_key(edge)
    direction = (end[0] - start[0], end[1] - start[1], end[2] - start[2])
    near_min = (
        start[0] + inset * (end[0] - start[0]),
        start[1] + inset * (end[1] - start[1]),
        start[2] + inset * (end[2] - start[2]),
    )
    near_max = (
        end[0] - inset * (end[0] - start[0]),
        end[1] - inset * (end[1] - start[1]),
        end[2] - inset * (end[2] - start[2]),
    )
    return (
        _section_radius_mm(rail, near_min, direction),
        _section_radius_mm(rail, near_max, direction),
    )


def _snapshot(part):
    from kenforma.geometry import part_geometry_hash

    part._ensure_face_registry()
    store = part._face_registry
    aliases = ()
    if store is not None and hasattr(store, 'aliases'):
        aliases = tuple(sorted(store.aliases().items()))
    return {
        'n_features': part.n_features,
        'names': [node.name for node in part.features],
        'counters': dict(part._counters),
        'bodies': [(node.name, node.kind) for node in part.features],
        'name_map': tuple(sorted(
            f.identifier for f in part.named_faces())),
        'propagation': tuple(sorted(
            f.identifier for f in part.all_named_faces())),
        'aliases': aliases,
        'hash': part_geometry_hash(part),
    }


class TestFilletVariableGeometry:
    def test_two_station_one_to_three_matches_the_s_law_volume(self):
        part = _cube()
        part.fillet_variable(
            'Box.top.edge_0',
            radii=[(0.0, 1 * mm), (1.0, 3 * mm)],
            name='VarRail',
        )
        shape, warnings = _evaluate(part)
        assert warnings == []
        assert _n_solids(shape) == 1
        assert _n_unique_faces(shape) == 7
        assert _is_valid(shape)
        _assert_s_law_volume(_volume(shape))

    def test_three_station_two_four_two_builds(self):
        part = _cube()
        part.fillet_variable(
            'Box.top.edge_0',
            radii=[(0.0, 2 * mm), (0.5, 4 * mm), (1.0, 2 * mm)],
            name='VarRail',
        )
        shape, warnings = _evaluate(part)
        assert warnings == []
        assert _n_solids(shape) == 1
        assert _n_unique_faces(shape) == 7
        assert _is_valid(shape)
        volume = _volume(shape)
        assert VOLUME_CONSTANT_4 < volume < VOLUME_CONSTANT_2

    def test_step_export_writes_the_solid(self, tmp_path):
        from kenforma.export import export_step

        part = _cube()
        part.fillet_variable(
            'Box.top.edge_0',
            radii=[(0.0, 2 * mm), (0.5, 4 * mm), (1.0, 2 * mm)],
            name='VarRail',
        )
        written = export_step(part, tmp_path / 'var.step')
        assert written.success
        assert written.errors == []
        assert (tmp_path / 'var.step').is_file()


class TestAsymmetricEndWidths:
    """B1: local size at each end, not volume. Plain edge and Reversed."""

    def test_plain_edge_puts_u0_at_the_lex_min_end(self):
        part = _cube()
        selector = 'Box.top.edge_0'
        edge = _occ_edge(part, selector)
        part.fillet_variable(selector, radii=ASYM, name='Asym')
        shape, warnings = _evaluate(part)
        assert warnings == []
        r_min, r_max = _end_widths_mm(shape, edge)
        assert r_min == pytest.approx(1.0, abs=0.15)
        assert r_max == pytest.approx(1.5, abs=0.15)
        assert r_min < r_max

    def test_reversed_edge_keeps_the_same_physical_law(self):
        from kenforma.export._step.fillet_variable import (
            align_stations_to_first_vertex, build_variable_radius_fillet,
        )

        part = _cube()
        selector = 'Box.top.edge_0'
        evaluator = FeatureEvaluator(part)
        solid, _ = evaluator.evaluate()
        named = part.named_face('Box.top')
        node = FeatureNode(
            name='Asym',
            kind='fillet_variable',
            params={'radii': ASYM_SI},
        )
        occ_faces = evaluator._matched_faces_on(
            solid, named, node, 'fillet_variable')
        edge = evaluator._edges_for_named_selectors(
            node, 'fillet_variable', occ_faces, [selector])[0]
        reversed_edge = edge.Reversed()
        stations = [(0.0, 1.0), (0.3, 3.0), (1.0, 1.5)]
        plain = align_stations_to_first_vertex(edge, stations)
        flipped = align_stations_to_first_vertex(reversed_edge, stations)
        assert plain != flipped

        a = build_variable_radius_fillet(
            node, selector, solid, [edge], node.params, occ_faces=occ_faces)
        b = build_variable_radius_fillet(
            node, selector, solid, [reversed_edge], node.params,
            occ_faces=occ_faces)
        r_min_a, r_max_a = _end_widths_mm(a, edge)
        r_min_b, r_max_b = _end_widths_mm(b, edge)
        assert r_min_a == pytest.approx(1.0, abs=0.15)
        assert r_max_a == pytest.approx(1.5, abs=0.15)
        assert r_min_b == pytest.approx(r_min_a, abs=0.05)
        assert r_max_b == pytest.approx(r_max_a, abs=0.05)
        assert _volume(a) == pytest.approx(_volume(b), abs=0.05)

    def test_first_vertex_at_lex_max_still_puts_u0_at_lex_min(self):
        from kenforma.geometry.face import EDGE_KEY_PLACES
        from OCC.Core.BRep import BRep_Tool
        from OCC.Core.TopExp import topexp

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
        selector = None
        edge = None
        for face in part.named_faces():
            if face.identifier.endswith('.fillet'):
                continue
            for named in face.edges:
                cand = named.occ_edge()
                if cand is None:
                    continue
                lex_start = edge_sort_key(cand)[0]
                first = BRep_Tool.Pnt(topexp.FirstVertex(cand, True))
                first_xyz = (
                    round(first.X(), EDGE_KEY_PLACES),
                    round(first.Y(), EDGE_KEY_PLACES),
                    round(first.Z(), EDGE_KEY_PLACES),
                )
                if first_xyz != lex_start:
                    selector = named.identifier
                    edge = cand
                    break
            if selector is not None:
                break
        if selector is None:
            pytest.fail('no edge with FirstVertex(True) at the lex-larger end')
        part.fillet_variable(selector, radii=ASYM, name='Swap')
        shape, warnings = _evaluate(part)
        assert warnings == []
        r_min, r_max = _end_widths_mm(shape, edge)
        assert r_min == pytest.approx(1.0, abs=0.15)
        assert r_max == pytest.approx(1.5, abs=0.15)


class TestCallTimeGeometryRefusals:
    def test_too_large_a_station_is_refused_at_call_time(self):
        part = _cube()
        before = _snapshot(part)
        with pytest.raises(ValueError) as caught:
            part.fillet_variable(
                'Box.top.edge_0',
                radii=[(0.0, 1 * mm), (1.0, 500 * mm)],
                name='Huge',
            )
        assert str(caught.value) == RADIUS_TOO_LARGE
        assert _snapshot(part) == before
        later = part.fillet_variable(
            'Box.top.edge_0',
            radii=[(0.0, 1 * mm), (1.0, 3 * mm)],
        )
        assert later.name == f'{PREFIX}1'

    def test_closed_edge_is_refused_at_call_time(self):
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
        before = _snapshot(part)
        with pytest.raises(ValueError) as caught:
            part.fillet_variable(
                'Cyl.top.edge_0',
                radii=[(0.0, 1 * mm), (1.0, 2 * mm)],
                name='RimVar',
            )
        assert str(caught.value) == CLOSED_EDGE
        assert _snapshot(part) == before

    def test_tangent_chain_is_refused_at_call_time(self):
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
        before = _snapshot(part)
        with pytest.raises(ValueError) as caught:
            part.fillet_variable(
                'Stad.top.edge_0',
                radii=[(0.0, 1 * mm), (1.0, 3 * mm)],
                name='StadVar',
            )
        assert str(caught.value) == TANGENT_CHAIN
        assert _snapshot(part) == before

    def test_out_of_range_edge_index_is_refused_at_call_time(self):
        part = _cube()
        before = _snapshot(part)
        with pytest.raises(ValueError) as caught:
            part.fillet_variable(
                'Box.top.edge_99',
                radii=[(0.0, 2 * mm), (1.0, 3 * mm)],
            )
        assert 'out of range' in str(caught.value)
        assert _snapshot(part) == before
        later = part.fillet_variable(
            'Box.top.edge_0',
            radii=[(0.0, 2 * mm), (1.0, 3 * mm)],
        )
        assert later.name == f'{PREFIX}1'


class TestKindOnlyDispatch:
    def test_a_fillet_node_with_radii_is_not_a_variable_fillet(self):
        part = _cube()
        node = part.fillet('Box.top.edge_0', radius=2 * mm, name='Plain')
        node.params['radii'] = [[0.0, 0.001], [1.0, 0.003]]
        shape, warnings = _evaluate(part)
        assert warnings == []
        assert _volume(shape) == pytest.approx(VOLUME_CONSTANT_2, abs=0.05)


class TestRebuildAndCompare:
    def test_pickle_rebuild_matches_volume_bbox_faces_and_hash(self):
        from kenforma.geometry import part_geometry_hash
        from kenforma.units import execute_kenforma_source

        part = _cube()
        part.fillet_variable(
            'Box.top.edge_0',
            radii=[(0.0, 2 * mm), (0.5, 4 * mm), (1.0, 2 * mm)],
            name='VarRail',
        )
        shape, warnings = _evaluate(part)
        assert warnings == []
        volume = _volume(shape)
        bbox = _bbox(shape)
        faces = tuple(sorted(f.identifier for f in part.named_faces()))
        digest = part_geometry_hash(part)

        loaded = pickle.loads(pickle.dumps(part))
        loaded_shape, loaded_warnings = _evaluate(loaded)
        assert loaded_warnings == []
        assert _volume(loaded_shape) == pytest.approx(volume, abs=0.01)
        assert _bbox(loaded_shape) == pytest.approx(bbox, abs=1e-6)
        assert tuple(sorted(
            f.identifier for f in loaded.named_faces())) == faces
        assert part_geometry_hash(loaded) == digest

        source = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='block',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane)
def outline(sk):
    sk.polyline([
        (0 * mm, 0 * mm), (20 * mm, 0 * mm),
        (20 * mm, 20 * mm), (0 * mm, 20 * mm),
    ], name='p')
    return sk

part.extrude(outline, depth=20 * mm, name='Box')
part.fillet_variable(
    'Box.top.edge_0',
    radii=[(0.0, 2*mm), (0.5, 4*mm), (1.0, 2*mm)],
    name='VarRail',
)
"""
        again = execute_kenforma_source(source)['part']
        again_shape, again_warnings = _evaluate(again)
        assert again_warnings == []
        assert _volume(again_shape) == pytest.approx(volume, abs=0.01)
        assert _bbox(again_shape) == pytest.approx(bbox, abs=1e-6)
        assert tuple(sorted(
            f.identifier for f in again.named_faces())) == faces
        assert part_geometry_hash(again) == digest


REPO_ROOT = Path(__file__).resolve().parent.parent

_STALE_EDGE_SCRIPT = textwrap.dedent('''
from kenforma.color import ColorRegistry
from kenforma.export.step import FeatureEvaluator
from kenforma.part import FeatureNode, Material, Part
from kenforma.units import UnitSystem, mm

def _cube():
    part = Part(
        name='block',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane)
    def outline(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (20 * mm, 0 * mm),
            (20 * mm, 20 * mm), (0 * mm, 20 * mm),
        ], name='p')
        return sk

    part.extrude(outline, depth=20 * mm, name='Box')
    return part

radii = [(0.0, 2 * mm), (0.5, 4 * mm), (1.0, 2 * mm)]

# Call-time: plain fillet then variable on the same edge.
part = _cube()
part.fillet('Box.top.edge_0', radius=3 * mm)
try:
    part.fillet_variable('Box.top.edge_0', radii=radii)
    print('CALL OK registered')
except Exception as exc:
    print('CALL ERROR %s: %s' % (type(exc).__name__, exc))

# Evaluate-time: inject the node so refuse_live_geometry is skipped.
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
    },
))
try:
    FeatureEvaluator(part).evaluate(use_cache=False)
    print('EVAL OK built')
except Exception as exc:
    print('EVAL ERROR %s: %s' % (type(exc).__name__, exc))

# STEP: same injected tree as evaluate-time.
from kenforma.export import export_step
from pathlib import Path
import tempfile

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
    },
))
written = export_step(part, Path(tempfile.mkdtemp()) / 'stale.step')
if written.success:
    print('STEP OK wrote')
else:
    print('STEP ERROR %s' % written.errors[0])
''')


class TestStaleEdgeAfterPlainFillet:
    """X-1: a consumed edge is a typed refusal, not SIGSEGV."""

    def test_plain_then_variable_same_edge_is_a_typed_refusal(self):
        env = dict(os.environ)
        env['PYTHONPATH'] = os.pathsep.join(p for p in sys.path if p)
        proc = subprocess.run(
            [sys.executable, '-c', _STALE_EDGE_SCRIPT],
            cwd=str(REPO_ROOT), env=env, capture_output=True, text=True,
            timeout=180)
        assert proc.returncode == 0, (
            proc.returncode, proc.stdout[-2000:], proc.stderr[-2000:])
        assert proc.returncode != 139
        lines = [line for line in proc.stdout.splitlines()
                 if line.startswith(('CALL ', 'EVAL ', 'STEP '))]
        assert any(line.startswith('CALL ERROR') for line in lines), (
            proc.stdout[-2000:])
        assert any(line.startswith('EVAL ERROR') for line in lines), (
            proc.stdout[-2000:])
        assert any(line.startswith('STEP ERROR') for line in lines), (
            proc.stdout[-2000:])
        call = next(line for line in lines if line.startswith('CALL '))
        eval_line = next(line for line in lines if line.startswith('EVAL '))
        step_line = next(line for line in lines if line.startswith('STEP '))
        assert call == f'CALL ERROR ValueError: {_STALE_AUTHORING}', call
        assert eval_line == (
            f'EVAL ERROR FeatureBuildError: {_STALE_EVALUATE}'), eval_line
        assert step_line == f'STEP ERROR {_STALE_STEP}', step_line
        assert STALE_EDGE_HINT in call
        assert 'Start of the law' not in call
        assert 'Start of the law' not in eval_line
        assert 'Start of the law' not in step_line
        assert 'prior fillet' not in call
        assert 'consumed' not in call
        assert 'a prior fillet already consumed it' not in proc.stdout
        assert 'Fatal Python error' not in proc.stderr, proc.stderr[-2000:]

    def test_matcher_miss_uses_the_neutral_sentence(self, monkeypatch):
        from kenforma.part import _fillet_variable as fv

        monkeypatch.setattr(fv, '_matching_edge_in_solid', lambda *a, **k: None)
        part = _cube()
        before = _snapshot(part)
        with pytest.raises(ValueError) as caught:
            part.fillet_variable(
                'Box.top.edge_0',
                radii=[(0.0, 2 * mm), (0.5, 4 * mm), (1.0, 2 * mm)],
                name='Var',
            )
        text = str(caught.value)
        assert text == _STALE_AUTHORING
        assert text == stale_edge_message('Box.top.edge_0')
        assert 'prior fillet' not in text
        assert 'consumed' not in text
        assert 'a prior fillet already consumed it' not in text
        assert 'Start of the law' not in text
        assert _snapshot(part) == before

    def test_variable_then_plain_still_builds(self):
        part = _cube()
        part.fillet_variable(
            'Box.top.edge_0',
            radii=[(0.0, 2 * mm), (0.5, 4 * mm), (1.0, 2 * mm)],
            name='Var',
        )
        part.fillet('Box.bottom.edge_0', radius=1 * mm, name='Plain')
        shape, warnings = _evaluate(part)
        assert warnings == []
        assert _volume(shape) > 0.0

    def test_different_edge_still_builds(self):
        part = _cube()
        part.fillet('Box.top.edge_0', radius=3 * mm, name='Plain')
        part.fillet_variable(
            'Box.bottom.edge_0',
            radii=[(0.0, 2 * mm), (0.5, 4 * mm), (1.0, 2 * mm)],
            name='Var',
        )
        shape, warnings = _evaluate(part)
        assert warnings == []
        assert _volume(shape) > 0.0
