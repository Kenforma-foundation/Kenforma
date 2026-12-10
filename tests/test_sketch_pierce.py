"""
tests/test_sketch_pierce.py
===========================
``sk.pierce(point, curve3d_or_edge)`` — SolidWorks Pierce.

A sketch point is constrained to where a 3D curve or model edge
crosses the sketch plane. The point loses 2 DOF. Multiple crossings
pick the hit nearest the point's current UV; ties break toward the
smaller curve parameter.

Refusals (exact strings):
- ``sk.pierce: curve is parallel to the sketch plane``
- ``sk.pierce: curve does not cross the sketch plane``
- ``sk.pierce: edge reference {ident!r} cannot be resolved``
"""

from __future__ import annotations

import copy
import pickle
from types import SimpleNamespace

import pytest

from kenforma.color import ColorRegistry
from kenforma.geometry.model_curve import (
    MSG_NO_CROSS,
    MSG_PARALLEL,
    ModelCurve,
    PierceError,
)
from kenforma.part import Material, Part
from kenforma.sketch import ConstraintExpr, Sketch, SketchPlane
from kenforma.solver import (
    ConstraintBuilder,
    ConstraintSolver,
    ConstraintSystemStatus,
    diagnose_sketch,
    entity_dof,
    layer_of,
)
from kenforma.units import UnitSystem, execute_kenforma_source, mm


WELL = ConstraintSystemStatus.WELL_CONSTRAINED


@pytest.fixture
def solver():
    return ConstraintSolver()


def _sketch(plane=SketchPlane.XY):
    return Sketch(
        plane=plane,
        units=UnitSystem('mm', 'degree'),
        registry=ColorRegistry(),
    )


def _z_line(z0, z1, xy=(0.0, 0.0), ident='z'):
    x, y = xy
    return ModelCurve(
        kind='line', identifier=ident,
        start=(x, y, z0), end=(x, y, z1),
    )


def _build_rows(sketch, expr):
    var_reg = ConstraintSolver()._build_variable_registry(sketch)
    return ConstraintBuilder(var_reg, sketch).build(expr)


def _part_with_pierceable_edge(ident='Box.top.edge_0'):
    """A Part whose ``named_edge`` would succeed if pierce consulted it."""
    part = Part(
        name='box',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    frame = SimpleNamespace(kind='line')
    edge = SimpleNamespace(
        identifier=ident,
        start=(0.0, 0.0, -10.0),
        end=(0.0, 0.0, 10.0),
        frame=lambda: frame,
    )
    part.named_edge = lambda name, _edge=edge: _edge
    return part, ident


class TestPierceLandsOnTheCrossing:
    def test_point_lands_on_the_pierce_location(self, solver):
        sk = _sketch()
        p = sk.point(8.0 * mm, 6.0 * mm, name='P')
        curve = _z_line(-0.01, 0.01)
        expr = sk.pierce(p, curve)
        assert isinstance(expr, ConstraintExpr)
        assert expr.kind == 'pierce'
        assert len(_build_rows(sk, expr)) == 2
        sk.constrain(expr)

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(0.0, abs=1e-9)
        assert py == pytest.approx(0.0, abs=1e-9)

    def test_offset_crossing_uses_the_uv_of_the_hit(self, solver):
        sk = _sketch()
        p = sk.point(0.0 * mm, 0.0 * mm, name='P')
        curve = _z_line(-0.01, 0.01, xy=(0.02, -0.005), ident='offset')
        sk.constrain(sk.pierce(p, curve))
        result = solver.solve(sk)
        assert result.converged, result.summary()
        px, py = result.positions['P']
        assert px == pytest.approx(0.02, abs=1e-9)
        assert py == pytest.approx(-0.005, abs=1e-9)


class TestPierceDof:
    def test_pierce_consumes_two_dof_and_is_fully_defined(self, solver):
        sk = _sketch()
        p = sk.point(4.0 * mm, 3.0 * mm, name='P')
        before = sk.degrees_of_freedom()
        sk.constrain(sk.pierce(p, _z_line(-0.01, 0.01)))
        assert sk.degrees_of_freedom() == before - 2

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert result.dof_after == 0
        assert diagnose_sketch(sk) is WELL
        report = entity_dof(sk)
        assert report.total_dof == 0
        assert report.fully_defined
        assert report[p].state is WELL
        assert report[p].dof == 0

    def test_layer_is_with_coincident(self):
        assert layer_of('pierce') == layer_of('coincident')
        assert layer_of('pierce') == layer_of('fixed_point')


class TestPierceRefusals:
    def test_parallel_curve_is_refused(self):
        sk = _sketch()
        p = sk.point(0.0 * mm, 0.0 * mm, name='P')
        curve = ModelCurve(
            kind='line', identifier='parallel',
            start=(0.0, 0.0, 0.01), end=(0.02, 0.0, 0.01),
        )
        with pytest.raises(PierceError, match=MSG_PARALLEL) as exc:
            sk.pierce(p, curve)
        assert exc.value.code == 'parallel'
        assert str(exc.value) == MSG_PARALLEL

    def test_a_segment_that_misses_the_plane_is_refused(self):
        sk = _sketch()
        p = sk.point(0.0 * mm, 0.0 * mm, name='P')
        curve = ModelCurve(
            kind='line', identifier='short',
            start=(0.0, 0.0, 0.01), end=(0.0, 0.0, 0.02),
        )
        with pytest.raises(PierceError, match=MSG_NO_CROSS) as exc:
            sk.pierce(p, curve)
        assert exc.value.code == 'no_cross'
        assert str(exc.value) == MSG_NO_CROSS

    def test_an_in_plane_line_does_not_cross(self):
        sk = _sketch()
        p = sk.point(0.0 * mm, 0.0 * mm, name='P')
        curve = ModelCurve(
            kind='line', identifier='in-plane',
            start=(0.0, 0.0, 0.0), end=(0.02, 0.0, 0.0),
        )
        with pytest.raises(PierceError) as exc:
            sk.pierce(p, curve)
        assert exc.value.code == 'parallel'
        assert str(exc.value) == MSG_PARALLEL

    def test_unresolvable_edge_reference_is_refused(self):
        sk = _sketch()
        p = sk.point(0.0 * mm, 0.0 * mm, name='P')
        with pytest.raises(PierceError) as exc:
            sk.pierce(p, 'NoSuch.edge_0')
        assert exc.value.code == 'unresolved'
        assert str(exc.value) == (
            "sk.pierce: edge reference 'NoSuch.edge_0' cannot be resolved"
        )

    def test_a_bare_tuple_point_is_refused(self):
        sk = _sketch()
        tup = (0.0 * mm, 0.0 * mm)
        with pytest.raises(TypeError, match='requires a SketchPoint'):
            sk.pierce(tup, _z_line(-0.01, 0.01))

    def test_post_callback_string_id_pierce_is_refused(self):
        """After ``@part.sketch`` pops ``_part``, a string id must not
        resolve through ``owning_part`` / ``_part_ref`` (no history bound).
        """
        part, ident = _part_with_pierceable_edge()
        captured = {}

        @part.sketch(part.XY_plane, name='hole')
        def hole(sk):
            p = sk.point(0.0 * mm, 0.0 * mm, name='P')
            captured['during'] = sk.pierce(p, ident)
            captured['sk'] = sk
            captured['p'] = p
            return sk

        hole()
        sk = captured['sk']
        assert captured['during'].kind == 'pierce'
        assert '_part' not in sk.__dict__
        assert sk.owning_part is part
        assert sk._part_ref is not None

        with pytest.raises(PierceError) as exc:
            sk.pierce(captured['p'], ident)
        assert exc.value.code == 'unresolved'
        assert str(exc.value) == (
            f"sk.pierce: edge reference {ident!r} cannot be resolved"
        )

    def test_shallow_copy_does_not_resolve_pierce_through_original_part(self):
        part, ident = _part_with_pierceable_edge()
        captured = {}

        @part.sketch(part.XY_plane, name='hole')
        def hole(sk):
            p = sk.point(0.0 * mm, 0.0 * mm, name='P')
            captured['during'] = sk.pierce(p, ident)
            captured['clone'] = copy.copy(sk)
            captured['p'] = p
            return sk

        hole()
        clone = captured['clone']
        assert captured['during'].kind == 'pierce'
        assert '_part' not in clone.__dict__

        with pytest.raises(PierceError) as exc:
            clone.pierce(captured['p'], ident)
        assert exc.value.code == 'unresolved'
        assert str(exc.value) == (
            f"sk.pierce: edge reference {ident!r} cannot be resolved"
        )


class TestPierceNearestOfTwo:
    def test_two_circle_hits_pick_the_nearest(self, solver):
        """A circle in XZ cuts XY at (±R, 0). The nearer seed wins."""
        sk = _sketch()
        p = sk.point(8.0 * mm, 1.0 * mm, name='P')
        curve = ModelCurve(
            kind='circle', identifier='xz-circle',
            center=(0.0, 0.0, 0.0),
            axis=(0.0, 1.0, 0.0),
            radius=0.01,
            closed=True,
        )
        sk.constrain(sk.pierce(p, curve))
        result = solver.solve(sk)
        assert result.converged, result.summary()
        px, py = result.positions['P']
        assert px == pytest.approx(0.01, abs=1e-9)
        assert py == pytest.approx(0.0, abs=1e-9)

    def test_the_other_seed_picks_the_other_hit(self, solver):
        sk = _sketch()
        p = sk.point(-8.0 * mm, 1.0 * mm, name='P')
        curve = ModelCurve(
            kind='circle', identifier='xz-circle',
            center=(0.0, 0.0, 0.0),
            axis=(0.0, 1.0, 0.0),
            radius=0.01,
            closed=True,
        )
        sk.constrain(sk.pierce(p, curve))
        result = solver.solve(sk)
        assert result.converged, result.summary()
        px, py = result.positions['P']
        assert px == pytest.approx(-0.01, abs=1e-9)
        assert py == pytest.approx(0.0, abs=1e-9)


class TestPierceSaveLoad:
    def test_constraint_expr_pickle_round_trip(self):
        sk = _sketch()
        p = sk.point(4.0 * mm, 2.0 * mm, name='P')
        expr = sk.pierce(p, _z_line(-0.01, 0.01, ident='z-axis'))
        sk.constrain(expr)
        restored = pickle.loads(pickle.dumps(sk.constraints[0]))
        assert restored.kind == 'pierce'
        assert restored.params['u'] == pytest.approx(0.0)
        assert restored.params['v'] == pytest.approx(0.0)
        assert restored.params['identifier'] == 'z-axis'
        assert restored.rhs == 'z-axis'
        sk._part = object()
        loaded = pickle.loads(pickle.dumps(sk))
        assert not hasattr(loaded, '_part')
        expr = next(item for item in loaded.constraints if item.kind == 'pierce')
        assert expr.params['u'] == pytest.approx(0.0)

    def test_source_reload_rebuilds_the_same_pierce(self):
        source = """
from kenforma.color import ColorRegistry
from kenforma.geometry.model_curve import ModelCurve
from kenforma.sketch import Sketch, SketchPlane
from kenforma.units import UnitSystem, mm

sk = Sketch(
    plane=SketchPlane.XY,
    units=UnitSystem('mm', 'degree'),
    registry=ColorRegistry(),
)
p = sk.point(8.0 * mm, 6.0 * mm, name='P')
curve = ModelCurve(
    kind='line', identifier='z',
    start=(0.0, 0.0, -0.01), end=(0.0, 0.0, 0.01),
)
sk.constrain(sk.pierce(p, curve))
"""
        first = execute_kenforma_source(source)
        second = execute_kenforma_source(source)
        sk1 = first['sk']
        sk2 = second['sk']
        expr1 = next(item for item in sk1.constraints if item.kind == 'pierce')
        expr2 = next(item for item in sk2.constraints if item.kind == 'pierce')
        assert expr1.params['u'] == pytest.approx(expr2.params['u'])
        assert expr1.params['v'] == pytest.approx(expr2.params['v'])
        result = ConstraintSolver().solve(sk2)
        assert result.converged
        assert result.positions['P'] == pytest.approx((0.0, 0.0), abs=1e-9)


#: ConstraintBuilder.dispatch keys that already shipped. Adding
#: pierce must not rename or drop any of these — geometry hashes
#: of existing files key off the kind string.
_SHIPPED_DISPATCH_KINDS = frozenset({
    'coincident', 'horizontal', 'vertical', 'length', 'distance',
    'angle', 'radius', 'start_angle', 'sweep_angle',
    'arc_equal_radius', 'arc_end_angle', 'parallel', 'collinear',
    'perpendicular', 'equal', 'equal_angle',
    'equal_point_line_distance', 'length_ratio', 'length_difference',
    'fixed_point', 'midpoint', 'concentric', 'symmetric',
    'horizontally_symmetric', 'vertically_symmetric', 'tangent',
    'on_curve', 'above', 'left_of', 'taller', 'inside', 'centered',
})


class TestExistingKindsUnchanged:
    def test_dispatch_keeps_every_shipped_kind(self):
        import ast
        from pathlib import Path

        from kenforma.solver import constraints as constraints_mod

        tree = ast.parse(
            Path(constraints_mod.__file__).read_text(encoding='utf-8'))
        kinds = set()
        for node in ast.walk(tree):
            if not isinstance(node, ast.Dict):
                continue
            for key in node.keys:
                if isinstance(key, ast.Constant) and key.value in (
                        _SHIPPED_DISPATCH_KINDS | {'pierce'}):
                    kinds.add(key.value)
        assert _SHIPPED_DISPATCH_KINDS <= kinds
        assert 'pierce' in kinds
        assert 'pierce' not in _SHIPPED_DISPATCH_KINDS


def _box_part(width_mm: float):
    from kenforma.part import Material, Part

    source = f"""
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

W = {width_mm} * mm
part = Part(
    name='box',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)

@part.sketch(part.XY_plane)
def profile(sk):
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(W, 0.0 * mm, name='B')
    c = sk.point(W, 10.0 * mm, name='C')
    d = sk.point(0.0 * mm, 10.0 * mm, name='D')
    sk.line(a, b)
    sk.line(b, c)
    sk.line(c, d)
    sk.line(d, a)
    return sk

part.extrude(profile, depth=5.0 * mm, name='Box')
"""
    return execute_kenforma_source(source)['part']


def _vertical_edge_at_x(part, x_m, *, tol=1e-6):
    found = []
    for face in part.named_faces():
        try:
            edges = list(face.edges)
        except Exception:
            continue
        for edge in edges:
            frame = edge.frame()
            if frame is None or not frame.is_line:
                continue
            start = tuple(v * 1e-3 for v in edge.start)
            end = tuple(v * 1e-3 for v in edge.end)
            dx = end[0] - start[0]
            dy = end[1] - start[1]
            dz = end[2] - start[2]
            if abs(dx) > tol or abs(dy) > tol:
                continue
            if abs(dz) < tol:
                continue
            if abs(start[0] - x_m) < tol:
                found.append((start[1], edge))
    if not found:
        raise AssertionError(f'no vertical edge at x={x_m}')
    found.sort(key=lambda item: item[0])
    return found[0][1]


@pytest.mark.occ
class TestPierceNamedEdge:
    def test_named_edge_pierce_and_update_when_the_edge_moves(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for named edges')

        def _pierce_at_width(width_mm):
            part = _box_part(width_mm)
            edge = _vertical_edge_at_x(part, width_mm * 1e-3)

            @part.sketch(
                part.offset_plane(part.XY_plane, 2.5 * mm), name='hole')
            def hole(sk):
                p = sk.point(0.0 * mm, 0.0 * mm, name='P')
                sk.constrain(sk.pierce(p, edge))
                return sk

            hole()
            sketch = part.get_feature('hole').params['sketch']
            result = ConstraintSolver().solve(sketch)
            assert result.converged, result.summary()
            return result.positions['P'], entity_dof(sketch)

        pos20, report20 = _pierce_at_width(20.0)
        assert pos20 == pytest.approx((0.02, 0.0), abs=1e-6)
        assert report20.fully_defined
        pos30, report30 = _pierce_at_width(30.0)
        assert pos30 == pytest.approx((0.03, 0.0), abs=1e-6)
        assert report30.fully_defined

    def test_unresolvable_named_edge_is_refused(self):
        pytest.importorskip(
            'OCC.Core', reason='pythonocc-core required for named edges')
        part = _box_part(20.0)
        sk = _sketch()
        sk._part = part
        p = sk.point(0.0 * mm, 0.0 * mm, name='P')
        with pytest.raises(PierceError) as exc:
            sk.pierce(p, 'Box.top.edge_99')
        assert exc.value.code == 'unresolved'
        assert 'Box.top.edge_99' in str(exc.value)
