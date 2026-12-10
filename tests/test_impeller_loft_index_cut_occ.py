"""#3275: 10-station impeller loft + index-hole cut is one valid solid.

Fails on main (reasoned, not run — #3274 comment 6016726542, local
OCC 8.0.1.1): native ``_cut`` of the index hole after the cc6009fe
C1 stack is volume-inconsistent or BRepCheck-invalid. Head heals a
copy of the ThruSections solid and retries the native boolean at
1e-6 mm fuzzy. Recovery warnings name ``recovery=heal-only``,
``recovery=fuzzy``, or ``recovery=C0``. The impeller tree is built
once (module fixture).

OCC 8.0.1 may be absent in the agent VM; pr-tier CI is the seat.
"""

from __future__ import annotations

import pytest

pytestmark = [pytest.mark.occ, pytest.mark.timeout(600)]

pytest.importorskip('OCC.Core', reason='pythonocc-core required')

from tests.impeller_ten_station import (
    INDEX_HOLE_MM3,
    ten_station_impeller_part,
)
from tests.test_boolean_imported_operand import _invalid_box_solid

# Hub-plus-blades is ~16e3 mm³ on the 5-station fuse. The 10-station
# tree with 0.4 mm bury and a disk station stays in this tighter
# band; a dropped blade or an empty cut does not.
VOLUME_MIN_MM3 = 14500.0
VOLUME_MAX_MM3 = 18500.0
_MAX_TOL_MM = 1e-3
_RECOVERY_TOKENS = ('recovery=heal-only', 'recovery=fuzzy', 'recovery=C0')


def _evaluate(part):
    from kenforma.export.step import FeatureEvaluator

    evaluator = FeatureEvaluator(part)
    compound, shapes = evaluator.evaluate()
    return evaluator, compound, shapes


def _volume(shape):
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return float(props.Mass())


def _solid_count(shape):
    from OCC.Core.TopAbs import TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer

    found = 0
    explorer = TopExp_Explorer(shape, TopAbs_SOLID)
    while explorer.More():
        found += 1
        explorer.Next()
    return found


def _is_valid(shape):
    from OCC.Core.BRepCheck import BRepCheck_Analyzer

    return bool(BRepCheck_Analyzer(shape).IsValid())


def _max_tolerances(shape):
    """Largest edge and vertex tolerances, millimetres."""
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_VERTEX
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    max_edge = 0.0
    max_vertex = 0.0
    edges = TopExp_Explorer(shape, TopAbs_EDGE)
    while edges.More():
        edge = topods.Edge(edges.Current())
        edges.Next()
        try:
            max_edge = max(max_edge, float(BRep_Tool.Tolerance(edge)))
        except Exception:
            continue
    verts = TopExp_Explorer(shape, TopAbs_VERTEX)
    while verts.More():
        vertex = topods.Vertex(verts.Current())
        verts.Next()
        try:
            max_vertex = max(max_vertex, float(BRep_Tool.Tolerance(vertex)))
        except Exception:
            continue
    return max_edge, max_vertex


def _invalid_face_count(shape):
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer

    analyzer = BRepCheck_Analyzer(shape)
    if analyzer.IsValid():
        return 0
    found = 0
    faces = TopExp_Explorer(shape, TopAbs_FACE)
    while faces.More():
        face = faces.Current()
        faces.Next()
        try:
            if not analyzer.IsValid(face):
                found += 1
        except Exception:
            found += 1
    return found


def _named_recoveries(warnings):
    return [token for token in _RECOVERY_TOKENS if any(token in w for w in warnings)]


def _require_named_recovery(warnings):
    """A7: a recovery warning must name heal-only, fuzzy, or C0."""
    recovery_lines = [w for w in warnings if 'recovery=' in w]
    for line in recovery_lines:
        assert any(token in line for token in _RECOVERY_TOKENS), line
    return _named_recoveries(warnings)


def _evaluator():
    from kenforma.export.step import FeatureEvaluator
    from kenforma.part import Material, Part
    from kenforma.units import UnitSystem

    part = Part(
        name='occ_pin',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )
    return FeatureEvaluator(part)


@pytest.fixture(scope='module')
def impeller_build():
    """One evaluate of the 10-station tree. Capture hub / pre-Index volumes."""
    pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
    from kenforma.export.step import FeatureEvaluator

    part = ten_station_impeller_part()
    captured = {}
    original = FeatureEvaluator._apply_feature

    def wrapped(self, node, current_solid):
        if node.name == 'Index' and current_solid is not None:
            captured['before_index'] = _volume(current_solid)
        result = original(self, node, current_solid)
        if node.name == 'Hub' and result is not None:
            captured['hub'] = _volume(result)
        return result

    FeatureEvaluator._apply_feature = wrapped
    try:
        evaluator, compound, shapes = _evaluate(part)
    finally:
        FeatureEvaluator._apply_feature = original
    return evaluator, compound, shapes, part, captured


@pytest.mark.occ
def test_ten_station_impeller_index_cut_is_one_valid_solid(impeller_build):
    """#3275 pin: 10-station loft + index cut. Fails on main."""
    evaluator, _compound, shapes, part, captured = impeller_build
    assert len(shapes) == 1
    solid = shapes[0]
    n_solids = _solid_count(solid)
    volume = _volume(solid)
    valid = _is_valid(solid)
    max_edge, max_vertex = _max_tolerances(solid)
    invalid_faces = _invalid_face_count(solid)
    recoveries = _require_named_recovery(evaluator.warnings)
    report = (
        f'valid={valid} solids={n_solids} volume={volume:.6f} mm3 '
        f'max_edge_tol={max_edge:.6g} mm max_vertex_tol={max_vertex:.6g} mm '
        f'invalid_faces={invalid_faces} recoveries={recoveries} '
        f'warnings={list(evaluator.warnings)}'
    )
    assert n_solids == 1, report
    assert valid, report
    assert invalid_faces == 0, report
    assert VOLUME_MIN_MM3 < volume < VOLUME_MAX_MM3, report
    assert max_edge <= _MAX_TOL_MM, report
    assert max_vertex <= _MAX_TOL_MM, report
    # 8.0.1 builds the tree on the exact path (no heal / fuzzy / C0).
    # Recovery= is still named when a warning is present.
    assert part.get_feature('Blade').params.get('continuity') == 'C1', report
    hub = captured.get('hub')
    before = captured.get('before_index')
    assert hub is not None, report
    assert before is not None, report
    assert volume > hub, f'{report} hub={hub:.6f}'
    removed = before - volume
    assert 1.0 < removed < 15.0, (
        f'{report} before={before:.6f} removed={removed:.6f} '
        f'hole={INDEX_HOLE_MM3:.3f}'
    )
    assert abs(removed - INDEX_HOLE_MM3) < 2.0, (
        f'{report} removed={removed:.6f} hole={INDEX_HOLE_MM3:.3f}'
    )


@pytest.mark.occ
def test_impeller_recovery_warnings_name_which_path_fired(impeller_build):
    """A7: when a recovery fires it names heal-only / fuzzy / C0."""
    evaluator, _compound, _shapes, part, _captured = impeller_build
    _require_named_recovery(evaluator.warnings)
    loft_lines = [w for w in evaluator.warnings if 'loft recovered via' in w]
    boolean_lines = [w for w in evaluator.warnings if 'boolean ' in w and 'recovery=' in w]
    for line in loft_lines:
        assert 'recovery=heal-only' in line or 'recovery=C0' in line, line
    for line in boolean_lines:
        assert 'recovery=heal-only' in line or 'recovery=fuzzy' in line, line
    assert part.get_feature('Blade').params.get('continuity') == 'C1'


@pytest.mark.occ
def test_healed_boolean_does_not_mutate_operand_seed_or_pattern_copy():
    """KR-A B1: seed / operand / copy=False sibling keep their tolerances."""
    pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt, gp_Trsf, gp_Vec
    from kenforma.export.step import FeatureEvaluator

    ev = _evaluator()
    seed = BRepPrimAPI_MakeBox(10.0, 10.0, 10.0).Shape()
    trsf = gp_Trsf()
    trsf.SetTranslation(gp_Vec(30.0, 0.0, 0.0))
    pattern_copy = BRepBuilderAPI_Transform(seed, trsf, False).Shape()
    operand = BRepPrimAPI_MakeBox(gp_Pnt(5.0, 0.0, 0.0), 10.0, 10.0, 10.0).Shape()
    before = (
        _max_tolerances(seed),
        _max_tolerances(operand),
        _max_tolerances(pattern_copy),
    )
    real_valid = FeatureEvaluator._shape_is_valid
    seen = {'n': 0}

    def forced(shape):
        seen['n'] += 1
        if seen['n'] == 1:
            return False
        return real_valid(shape)

    ev._shape_is_valid = forced
    result = ev._native_boolean('fuse', seed, operand)
    assert _is_valid(result)
    assert any('recovery=heal-only' in w for w in ev.warnings)
    assert (
        _max_tolerances(seed),
        _max_tolerances(operand),
        _max_tolerances(pattern_copy),
    ) == before


@pytest.mark.occ
def test_heal_then_valid_on_real_invalid_operand():
    """KR-A S4: real OCC invalid solid → ShapeFix on a copy."""
    pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from kenforma.export.step import FeatureBuildError

    ev = _evaluator()
    invalid = _invalid_box_solid()
    assert not _is_valid(invalid)
    before_i = _max_tolerances(invalid)
    healed = ev._heal_brep_solid(invalid)
    assert _max_tolerances(invalid) == before_i
    if _is_valid(healed):
        return
    valid = BRepPrimAPI_MakeBox(20.0, 10.0, 5.0).Shape()
    before_v = _max_tolerances(valid)
    try:
        ev._native_boolean('fuse', valid, invalid)
    except FeatureBuildError:
        pass
    assert _max_tolerances(invalid) == before_i
    assert _max_tolerances(valid) == before_v


@pytest.mark.occ
def test_degenerate_cut_tool_still_refuses_after_heal_or_fuzzy():
    """A8 / KR-A S6: empty or null tool refuses before the op."""
    pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.TopoDS import TopoDS_Compound, TopoDS_Solid
    from kenforma.export.step import FeatureBuildError

    ev = _evaluator()
    base = BRepPrimAPI_MakeBox(10.0, 10.0, 10.0).Shape()
    missing = TopoDS_Solid()
    with pytest.raises(FeatureBuildError, match='no tool|empty or null'):
        ev._cut(base, missing)
    builder = BRep_Builder()
    empty = TopoDS_Compound()
    builder.MakeCompound(empty)
    with pytest.raises(FeatureBuildError, match='no tool|empty or null'):
        ev._cut(base, empty)


@pytest.mark.occ
def test_recovered_cut_that_removes_nothing_refuses_on_real_occ():
    """QA2 A8: a recovered miss still refuses after heal or fuzzy."""
    pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt
    from kenforma.export.step import FeatureBuildError, FeatureEvaluator

    ev = _evaluator()
    base = BRepPrimAPI_MakeBox(10.0, 10.0, 10.0).Shape()
    tool = BRepPrimAPI_MakeBox(gp_Pnt(50.0, 0.0, 0.0), 5.0, 5.0, 5.0).Shape()
    real_valid = FeatureEvaluator._shape_is_valid
    seen = {'n': 0}

    def forced(shape):
        seen['n'] += 1
        if seen['n'] == 1:
            return False
        return real_valid(shape)

    ev._shape_is_valid = forced
    with pytest.raises(FeatureBuildError, match='removed no material after retry') as caught:
        ev._cut(base, tool)
    text = str(caught.value)
    assert 'Exact op:' in text
    assert text.split('Exact op:', 1)[1].strip()


@pytest.mark.occ
def test_valid_two_box_union_is_exact_no_heal_no_warning():
    """N5: green union is fuzzy=None, no heal, no recovery warning."""
    pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
    from tests.test_boolean_builds import _UNION_MM3, two_boxes

    evaluator, _compound, shapes = _evaluate(two_boxes(kind='union'))
    assert len(shapes) == 1
    assert _is_valid(shapes[0])
    assert _volume(shapes[0]) == pytest.approx(_UNION_MM3, rel=1e-5)
    assert _require_named_recovery(evaluator.warnings) == []
    assert not any('recovery=' in w for w in evaluator.warnings)


@pytest.mark.occ
def test_valid_duct_loft_is_exact_no_heal_no_warning():
    """Existing duct pin: 50526.781 mm³, 6 faces, no loft recovery."""
    pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopTools import TopTools_IndexedMapOfShape
    from tests.test_loft_builds import duct

    evaluator, _compound, shapes = _evaluate(duct(lofted=True))
    assert len(shapes) == 1
    solid = shapes[0]
    assert _is_valid(solid)
    assert _volume(solid) == pytest.approx(50526.781, rel=1e-6)
    seen = TopTools_IndexedMapOfShape()
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        seen.Add(walk.Current())
        walk.Next()
    assert seen.Size() == 6
    assert _require_named_recovery(evaluator.warnings) == []
    assert not any('loft' in w.lower() for w in evaluator.warnings)
