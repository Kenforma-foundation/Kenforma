"""A8 3D sketch: points, lines, spline, constraints, DOF, save/load."""

from __future__ import annotations

import json
import pickle

import pytest

from kenforma.color import ColorRegistry
from kenforma.export.step import FeatureBuildError
from kenforma.geometry.hashing import GEOMETRY_HASH_VERSION, part_geometry_hash
from kenforma.geometry.reference import ReferenceGeometryError
from kenforma.part import (
    PART_READER_SKETCH3D,
    Material,
    Part,
    require_min_reader,
)
from kenforma.sketch import Sketch, SketchPlane
from kenforma.sketch3d import (
    PATH_BRANCHING,
    PATH_DISCONNECTED,
    PATH_NOT_CONVERGED,
    SUPPORTED_CONSTRAINTS,
    UNSUPPORTED_CONSTRAINT,
    ZERO_LENGTH_LINE,
    Sketch3D,
)
from kenforma.solver import ConstraintSolver, ConstraintSystemStatus
from kenforma.solver.solver3d import entity_dof_3d, solve_sketch3d
from kenforma.units import UnitSystem, degree, inch, mm


def _part(name: str = 'sk3') -> Part:
    return Part(
        name=name,
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )


def _hold_arc_angles(sk3, center, *, name: str = 'HeldArc'):
    """Lock start and sweep so the 2D fully_defined rule can read True."""
    arc = sk3.arc(center, 5 * mm, 0 * degree, 90 * degree, name=name)
    sk3.constrain(
        sk3.start_angle(arc) == 0 * degree,
        sk3.sweep_angle(arc) == 90 * degree,
    )
    return arc


def test_point_line_api():
    part = _part()
    sk3 = part.sketch_3d(name='Path3D')
    assert isinstance(sk3, Sketch3D)
    assert part.features[-1].kind == 'sketch_3d'
    p0 = sk3.point((0 * mm, 0 * mm, 0 * mm), name='A')
    p1 = sk3.point((10 * mm, 0 * mm, 0 * mm), name='B')
    line = sk3.line(start=p0, end=p1, name='L0')
    assert line.start is p0
    assert line.end is p1
    assert line.length_si == pytest.approx(0.010)
    start = (0 * mm, 0 * mm, 0 * mm)
    end = (0 * mm, 0 * mm, 20 * mm)
    triple = sk3.line(start=start, end=end, name='Up')
    assert triple.length_si == pytest.approx(0.020)


def test_zero_length_line_refused():
    sk3 = _part().sketch_3d()
    with pytest.raises(ValueError, match=r"^sk3\.line 'L0' is a zero-length line\.$"):
        a = sk3.point((0 * mm, 0 * mm, 0 * mm), name='A')
        b = sk3.point((0 * mm, 0 * mm, 0 * mm), name='B')
        sk3.line(start=a, end=b, name='L0')
    assert ZERO_LENGTH_LINE.format(name='L0') == "sk3.line 'L0' is a zero-length line."
    assert sk3.get_entity('L0') is None
    assert sk3.n_entities == 2


def test_zero_length_tuple_line_leaves_state_unchanged():
    sk3 = _part().sketch_3d()
    with pytest.raises(ValueError, match=r"^sk3\.line 'L0' is a zero-length line\.$"):
        start = (0 * mm, 0 * mm, 0 * mm)
        end = (0 * mm, 0 * mm, 0 * mm)
        sk3.line(start=start, end=end, name='L0')
    assert sk3.n_entities == 0
    assert sk3.n_constraints == 0
    assert sk3._counters['P'] == 0
    assert sk3._counters['L'] == 0


def test_unsupported_constraint_refused():
    sk3 = _part().sketch_3d()
    p = sk3.point((0 * mm, 0 * mm, 0 * mm), name='A')
    from kenforma.sketch._base import ConstraintExpr
    expr = ConstraintExpr(kind='horizontal', lhs=p)
    with pytest.raises(ValueError) as caught:
        sk3.constrain(sk3.fixed(p), expr)
    assert str(caught.value) == UNSUPPORTED_CONSTRAINT.format(kind='horizontal')
    assert 'horizontal' not in SUPPORTED_CONSTRAINTS
    assert sk3.n_constraints == 0


def test_bare_number_refused():
    sk3 = _part().sketch_3d()
    with pytest.raises(TypeError, match='length Quantities'):
        sk3.point((0, 0, 0))


def test_solve_fixed_length_axis():
    sk3 = _part().sketch_3d()
    a = sk3.point((0 * mm, 0 * mm, 0 * mm), name='A')
    b = sk3.point((8 * mm, 1 * mm, 2 * mm), name='B')
    line = sk3.line(start=a, end=b, name='L')
    sk3.constrain(
        sk3.fixed(a),
        sk3.length(line) == 10 * mm,
        sk3.parallel_to_axis(line, 'X'),
    )
    _hold_arc_angles(sk3, a)
    result = sk3.solve()
    assert result.converged
    assert result.dof_before == 6
    assert result.dof_after == 0
    assert result.fully_defined is True
    assert result.system_status is ConstraintSystemStatus.WELL_CONSTRAINED
    assert a.xyz == pytest.approx((0.0, 0.0, 0.0), abs=1e-9)
    assert b.x == pytest.approx(0.010, abs=1e-7)
    assert b.y == pytest.approx(0.0, abs=1e-7)
    assert b.z == pytest.approx(0.0, abs=1e-7)


def test_free_angle_3d_arc_not_fully_defined_when_well_constrained():
    """A 3D arc with free angles is not fully defined (same rule as 2D)."""
    sk3 = _part().sketch_3d()
    a = sk3.point((0 * mm, 0 * mm, 0 * mm), name='A')
    b = sk3.point((10 * mm, 0 * mm, 0 * mm), name='B')
    sk3.line(start=a, end=b, name='L')
    sk3.constrain(
        sk3.fixed(a),
        sk3.fixed(b),
    )
    sk3.arc(a, 5 * mm, 0 * degree, 90 * degree, name='Arc')
    result = sk3.solve()
    assert result.converged
    assert result.dof_after == 0
    assert result.system_status is ConstraintSystemStatus.WELL_CONSTRAINED
    assert result.fully_defined is False
    report = sk3.entity_dof()
    assert report.total_dof == 0
    assert report.status is ConstraintSystemStatus.WELL_CONSTRAINED
    assert report.fully_defined is False


def test_dof_underconstrained():
    sk3 = _part().sketch_3d()
    a = sk3.point((0 * mm, 0 * mm, 0 * mm), name='A')
    b = sk3.point((10 * mm, 0 * mm, 0 * mm), name='B')
    sk3.line(start=a, end=b, name='L')
    result = sk3.solve()
    assert result.dof_after == 6
    assert result.fully_defined is False
    assert result.system_status is ConstraintSystemStatus.UNDERCONSTRAINED
    report = sk3.entity_dof()
    assert report.total_dof == 6
    assert report.fully_defined is False
    assert report[a].dof == 3
    assert report[b].dof == 3


def test_entity_dof_fully_defined():
    sk3 = _part().sketch_3d()
    a = sk3.point((0 * mm, 0 * mm, 0 * mm), name='A')
    b = sk3.point((10 * mm, 0 * mm, 0 * mm), name='B')
    line = sk3.line(start=a, end=b, name='L')
    sk3.constrain(
        sk3.fixed(a),
        sk3.fixed(b),
    )
    _hold_arc_angles(sk3, a)
    result = solve_sketch3d(sk3)
    assert result.fully_defined is True
    report = entity_dof_3d(sk3)
    assert report.total_dof == 0
    assert report.fully_defined is True
    assert report[a].state is ConstraintSystemStatus.WELL_CONSTRAINED
    assert report[line].state is ConstraintSystemStatus.WELL_CONSTRAINED


def test_coincident_and_distance():
    sk3 = _part().sketch_3d()
    a = sk3.point((0 * mm, 0 * mm, 0 * mm), name='A')
    b = sk3.point((1 * mm, 1 * mm, 1 * mm), name='B')
    c = sk3.point((4 * mm, 0 * mm, 0 * mm), name='C')
    sk3.constrain(
        sk3.fixed(a),
        sk3.coincident(b, a),
        sk3.distance(a, c) == 5 * mm,
        sk3.parallel_to_axis(sk3.line(start=a, end=c, name='L'), 'X'),
    )
    _hold_arc_angles(sk3, a)
    result = sk3.solve()
    assert result.converged
    assert result.dof_after == 0
    assert result.fully_defined is True
    assert b.xyz == pytest.approx(a.xyz, abs=1e-9)
    assert c.x == pytest.approx(0.005, abs=1e-7)


def test_spline_through_points():
    sk3 = _part().sketch_3d()
    pts = [
        (0 * mm, 0 * mm, 0 * mm),
        (10 * mm, 5 * mm, 0 * mm),
        (20 * mm, 0 * mm, 10 * mm),
    ]
    spline = sk3.spline(pts, name='S0')
    assert len(spline.points) == 3
    start = spline.evaluate_at(0.0)
    end = spline.evaluate_at(1.0)
    assert start == pytest.approx((0.0, 0.0, 0.0), abs=1e-12)
    assert end[0] == pytest.approx(0.020, abs=1e-12)
    samples = spline.sample_si(9)
    assert len(samples) == 9
    assert samples[0] == pytest.approx(start, abs=1e-12)


def test_save_load_dict_and_pickle():
    part = _part('save')
    sk3 = part.sketch_3d(name='Rail')
    a = sk3.point((0 * mm, 0 * mm, 0 * mm), name='A')
    b = sk3.point((10 * mm, 0 * mm, 0 * mm), name='B')
    line = sk3.line(start=a, end=b, name='L')
    sk3.constrain(
        sk3.fixed(a),
        sk3.length(line) == 10 * mm,
        sk3.parallel_to_axis(line, 'X'),
    )
    sk3.solve()
    payload = sk3.to_dict()
    restored = Sketch3D.from_dict(payload, units=part._units)
    assert restored.name == 'Rail'
    assert restored.get_entity('A').xyz == pytest.approx((0.0, 0.0, 0.0))
    assert restored.get_entity('L').length_si == pytest.approx(0.010)
    assert len(restored.constraints) == 3
    _hold_arc_angles(restored, restored.get_entity('A'))
    again = solve_sketch3d(restored)
    assert again.fully_defined is True

    loaded = pickle.loads(pickle.dumps(part))
    node = next(f for f in loaded.features if f.kind == 'sketch_3d')
    sk_loaded = node.params['sketch']
    assert sk_loaded.get_entity('B').x == pytest.approx(0.010)
    assert pickle.loads(pickle.dumps(sk3)).get_entity('A').name == 'A'


def test_old_save_without_sketch3d_loads():
    part = _part('legacy')

    @part.sketch(part.XY_plane, name='box')
    def box(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (10 * mm, 0 * mm),
            (10 * mm, 10 * mm), (0 * mm, 10 * mm),
        ], name='o')
        return sk

    part.extrude(box, depth=5 * mm, name='Block')
    blob = pickle.dumps(part)
    loaded = pickle.loads(blob)
    assert loaded.n_features == 2
    assert all(f.kind != 'sketch_3d' for f in loaded.features)
    assert GEOMETRY_HASH_VERSION == 1
    assert part_geometry_hash(part) == part_geometry_hash(loaded)


def test_existing_example_hash_unchanged():
    from kenforma.runner import KenformaRunner
    result = KenformaRunner().run('examples/filleted_block.kenforma')
    assert result.success
    digest = part_geometry_hash(result.part)
    assert digest == (
        'sha256:13add38db0dd1e9705be4ea89378816b1cda5730c748d081d87b0eb3472945a1'
    )
    assert GEOMETRY_HASH_VERSION == 1


def test_sketch3d_hash_only_when_present():
    empty = _part('plain')

    @empty.sketch(empty.XY_plane, name='box')
    def box(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (8 * mm, 0 * mm),
            (8 * mm, 8 * mm), (0 * mm, 8 * mm),
        ], name='o')
        return sk

    empty.extrude(box, depth=4 * mm, name='Block')
    plain_hash = part_geometry_hash(empty)

    with_3d = _part('with3d')

    @with_3d.sketch(with_3d.XY_plane, name='box')
    def box2(sk):
        sk.polyline([
            (0 * mm, 0 * mm), (8 * mm, 0 * mm),
            (8 * mm, 8 * mm), (0 * mm, 8 * mm),
        ], name='o')
        return sk

    with_3d.extrude(box2, depth=4 * mm, name='Block')
    sk3 = with_3d.sketch_3d(name='Path3D')
    sk3.line(
        start=sk3.point((0 * mm, 0 * mm, 0 * mm), name='A'),
        end=sk3.point((10 * mm, 0 * mm, 0 * mm), name='B'),
    )
    digest = part_geometry_hash(with_3d)
    assert digest != plain_hash
    assert digest.startswith('sha256:')


def test_2d_solver_not_imported_by_sketch3d():
    import kenforma.solver.solver3d as s3
    from pathlib import Path
    src = Path(s3.__file__).read_text(encoding='utf-8')
    assert 'from kenforma.solver.solver' not in src
    assert 'import kenforma.solver.solver' not in src
    assert 'from kenforma.solver.constraints' not in src
    assert 'import kenforma.solver.constraints' not in src


def test_sweep_path_points_from_line():
    sk3 = _part().sketch_3d(name='Rail')
    sk3.line(
        start=sk3.point((0 * mm, 0 * mm, 0 * mm), name='A'),
        end=sk3.point((0 * mm, 0 * mm, 30 * mm), name='B'),
        name='L',
    )
    points = sk3.path_points_si()
    assert len(points) == 2
    assert points[0] == pytest.approx((0.0, 0.0, 0.0))
    assert points[1] == pytest.approx((0.0, 0.0, 0.030))


def test_duplicate_name_refused():
    part = _part()
    part.sketch_3d(name='Path3D')
    with pytest.raises(ValueError, match="Duplicate 3D sketch name 'Path3D'"):
        part.sketch_3d(name='Path3D')


def test_parallel_to_axis_refusal():
    sk3 = _part().sketch_3d()
    line = sk3.line(
        start=sk3.point((0 * mm, 0 * mm, 0 * mm), name='A'),
        end=sk3.point((1 * mm, 0 * mm, 0 * mm), name='B'),
    )
    with pytest.raises(ValueError, match="must be 'X', 'Y', or 'Z'"):
        sk3.parallel_to_axis(line, 'W')


def test_part_to_dict_sketch3d_is_json_and_old_reader_refuses(monkeypatch):
    part = _part('save')
    sk3 = part.sketch_3d(name='Rail')
    a = sk3.point((0 * mm, 0 * mm, 0 * mm), name='A')
    b = sk3.point((10 * mm, 0 * mm, 0 * mm), name='B')
    line = sk3.line(start=a, end=b, name='L')
    sk3.constrain(
        sk3.fixed(a),
        sk3.length(line) == 10 * mm,
        sk3.parallel_to_axis(line, 'X'),
    )
    payload = part.to_dict()
    text = json.dumps(payload)
    loaded = json.loads(text)
    assert loaded['min_reader'] == PART_READER_SKETCH3D
    node = next(row for row in loaded['features'] if row['kind'] == 'sketch_3d')
    sketch = node['params']['sketch']
    assert isinstance(sketch, dict)
    assert sketch['kind'] == 'sketch_3d'
    assert sketch['name'] == 'Rail'
    types = {item['type'] for item in sketch['entities']}
    assert types == {'point3d', 'line3d'}
    kinds = {item['kind'] for item in sketch['constraints']}
    assert kinds == {'fixed', 'length', 'parallel_to_axis'}
    require_min_reader(payload)
    restored = Sketch3D.from_dict(sketch, units=part._units)
    assert restored.get_entity('L').length_si == pytest.approx(0.010)
    import kenforma.part as part_mod
    monkeypatch.setattr(part_mod, 'PART_READER_VERSION', 1)
    with pytest.raises(ReferenceGeometryError) as caught:
        require_min_reader(payload)
    assert caught.value.code == 'min_reader'


def test_constraint_value_changes_geometry_hash():
    def _make(length):
        part = _part('hash')
        sk3 = part.sketch_3d(name='Path3D')
        a = sk3.point((0 * mm, 0 * mm, 0 * mm), name='A')
        b = sk3.point((10 * mm, 0 * mm, 0 * mm), name='B')
        line = sk3.line(start=a, end=b, name='L')
        sk3.constrain(
            sk3.fixed(a),
            sk3.length(line) == length,
            sk3.parallel_to_axis(line, 'X'),
        )
        return part

    ten = part_geometry_hash(_make(10 * mm))
    twenty = part_geometry_hash(_make(20 * mm))
    assert ten != twenty
    assert ten.startswith('sha256:')
    assert twenty.startswith('sha256:')


def test_path_points_si_does_not_mutate_and_is_deterministic():
    sk3 = _part().sketch_3d(name='Rail')
    a = sk3.point((0 * mm, 0 * mm, 0 * mm), name='A')
    b = sk3.point((8 * mm, 1 * mm, 2 * mm), name='B')
    line = sk3.line(start=a, end=b, name='L')
    sk3.constrain(
        sk3.fixed(a),
        sk3.length(line) == 10 * mm,
        sk3.parallel_to_axis(line, 'X'),
    )
    before = (a.xyz, b.xyz)
    points = sk3.path_points_si()
    assert a.xyz == before[0]
    assert b.xyz == before[1]
    assert points[0] == pytest.approx((0.0, 0.0, 0.0), abs=1e-9)
    assert points[1][0] == pytest.approx(0.010, abs=1e-7)
    assert points[1][1] == pytest.approx(0.0, abs=1e-7)
    assert points[1][2] == pytest.approx(0.0, abs=1e-7)
    again = sk3.path_points_si()
    assert again == points
    assert a.xyz == before[0]
    assert b.xyz == before[1]


def test_path_points_si_raises_when_not_converged():
    sk3 = _part().sketch_3d(name='Rail')
    a = sk3.point((0 * mm, 0 * mm, 0 * mm), name='A')
    b = sk3.point((10 * mm, 0 * mm, 0 * mm), name='B')
    line = sk3.line(start=a, end=b, name='L')
    sk3.constrain(
        sk3.fixed(a),
        sk3.length(line) == 10 * mm,
        sk3.length(line) == 20 * mm,
    )
    before = (a.xyz, b.xyz, sk3.n_entities, sk3.n_constraints)
    with pytest.raises(FeatureBuildError, match='has not converged') as caught:
        sk3.path_points_si()
    assert str(caught.value) == PATH_NOT_CONVERGED.format(
        name='Rail', status=ConstraintSystemStatus.OVERCONSTRAINED)
    assert a.xyz == before[0]
    assert b.xyz == before[1]
    assert sk3.n_entities == before[2]
    assert sk3.n_constraints == before[3]


def test_disconnected_path_raises():
    sk3 = _part().sketch_3d(name='Rail')
    a = sk3.point((0 * mm, 0 * mm, 0 * mm), name='A')
    b = sk3.point((10 * mm, 0 * mm, 0 * mm), name='B')
    c = sk3.point((0 * mm, 10 * mm, 0 * mm), name='C')
    d = sk3.point((10 * mm, 10 * mm, 0 * mm), name='D')
    sk3.line(start=a, end=b, name='L0')
    sk3.line(start=c, end=d, name='L1')
    sk3.constrain(
        sk3.fixed(a), sk3.fixed(b), sk3.fixed(c), sk3.fixed(d),
    )
    with pytest.raises(FeatureBuildError, match='disconnected') as caught:
        sk3.path_points_si()
    assert str(caught.value) == PATH_DISCONNECTED.format(name='Rail', line='L1')


def test_branching_path_raises():
    sk3 = _part().sketch_3d(name='Rail')
    origin = sk3.point((0 * mm, 0 * mm, 0 * mm), name='O')
    a = sk3.point((10 * mm, 0 * mm, 0 * mm), name='A')
    b = sk3.point((0 * mm, 10 * mm, 0 * mm), name='B')
    c = sk3.point((0 * mm, 0 * mm, 10 * mm), name='C')
    sk3.line(start=origin, end=a, name='L0')
    sk3.line(start=origin, end=b, name='L1')
    sk3.line(start=origin, end=c, name='L2')
    sk3.constrain(
        sk3.fixed(origin), sk3.fixed(a), sk3.fixed(b), sk3.fixed(c),
    )
    with pytest.raises(FeatureBuildError, match='branches') as caught:
        sk3.path_points_si()
    assert str(caught.value) == PATH_BRANCHING.format(name='Rail', point='O')


def test_2d_solver_a5bc21a3_matches_main_fully_defined():
    """Pin apply_fully_defined against main DOF / status / unknown counts."""
    well = ConstraintSystemStatus.WELL_CONSTRAINED
    over = ConstraintSystemStatus.OVERCONSTRAINED

    def _free_angle_arc():
        sk = Sketch(
            plane=SketchPlane.XY,
            units=UnitSystem('inch', 'degree'),
            registry=ColorRegistry(),
        )
        center = sk.point(1.0 * inch, 1.0 * inch, name='O')
        arc = sk.arc(
            center, 0.5 * inch, 0.0 * degree, 90.0 * degree, name='A',
        )
        sk.constrain(
            sk.radius(arc) == 0.5 * inch,
            sk.fixed_point(center),
        )
        return sk

    def _zero_length_collinear():
        sk = Sketch(
            plane=SketchPlane.XY,
            units=UnitSystem('mm', 'degree'),
            registry=ColorRegistry(),
        )
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(0.0 * mm, 0.0 * mm, name='B')
        c = sk.point(10.0 * mm, 8.0 * mm, name='C')
        d = sk.point(30.0 * mm, 20.0 * mm, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        sk.constrain(sk.collinear(l1, l2))
        return sk

    cases = (
        ('free_angle_arc', _free_angle_arc, False, 0, well, 1, True),
        ('zero_length_collinear', _zero_length_collinear, False, None, over, 0, False),
    )
    for name, factory, fully, dof, status, unknown, has_unknown in cases:
        for publish in (True, False):
            sk = factory()
            if publish:
                result = ConstraintSolver().solve(sk)
            else:
                result, _ = ConstraintSolver()._solve_to_registry(
                    sk, publish=False, use_cache=False, write_cache=False,
                )
            assert result.system_status is status, (name, publish)
            assert result.fully_defined is fully, (name, publish)
            if dof is not None:
                assert result.dof_after == dof, (name, publish)
            assert getattr(result, '_unknown_entities') == unknown, (
                name, publish)
            assert getattr(result, '_has_unknown_entities') is has_unknown, (
                name, publish)
