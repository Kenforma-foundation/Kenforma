"""Write solved linked-property positions back onto sketch geometry.

``set_prop`` already re-solves linked sketches. These tests require
the solved SI coordinates to land on the sketch entities that profile
extraction and rebuild read — a changed property table alone is not
enough.
"""

from __future__ import annotations

import inspect
import math

import pytest

from kenforma.part import FeatureStatus, Material, Part, PART_READER_VERSION
from kenforma.part._properties import (
    PROPERTY_FORMAT,
    PROPERTY_UNIT_MISMATCH_LENGTH,
    PropertyMixin,
    PropertyRef,
    _ORIGIN_NAMES,
)
from kenforma.part.rib import _sketch_profile_uv
from kenforma.solver import ConstraintSolver, ConstraintSystemStatus, SolveStatus
from kenforma.solver.config import SolveResult
from kenforma.units import UnitSystem, degree, inch, mm


def _part(name='block'):
    return Part(
        units=UnitSystem(length=mm, angle=degree),
        name=name,
        material=Material.aluminum(),
    )


def _point_xy(sketch):
    return {
        name: (float(pt.x), float(pt.y))
        for name, pt in sketch._points.items()
        if name not in _ORIGIN_NAMES
    }


def _converged_result(positions):
    return SolveResult(
        status=SolveStatus.CONVERGED,
        converged=True,
        residual=0.0,
        iterations=0,
        solve_time=0.0,
        dof_before=0,
        dof_after=0,
        n_constraints=1,
        n_reduced=0,
        positions=positions,
        system_status=ConstraintSystemStatus.WELL_CONSTRAINED,
    )


#: 60 mm × 40 mm rectangle in SI. Distinct from the 40 mm seed.
_MOVED_RECT = {
    'A': (0.0, 0.0),
    'B': (0.060, 0.0),
    'C': (0.060, 0.040),
    'D': (0.0, 0.040),
}


def _width_si(sketch, left='A', right='B'):
    ax, _ay = sketch._points[left].x, sketch._points[left].y
    bx, _by = sketch._points[right].x, sketch._points[right].y
    return math.hypot(bx - ax, _by - _ay)


def _profile_bbox_si(sketch):
    pts = _sketch_profile_uv(sketch)
    assert pts, 'profile extraction returned no vertices'
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return (min(xs), min(ys), max(xs), max(ys))


def _linked_rectangle(part, width=40.0 * mm, height=40.0 * mm, name='profile'):
    part.set_prop('Width', width)
    zero = 0.0 * mm
    seed_w = width
    seed_h = height

    @part.sketch(part.XY_plane, name=name)
    def profile(sk, zero=zero, seed_w=seed_w, seed_h=seed_h):
        a = sk.point(zero, zero, name='A')
        b = sk.point(seed_w, zero, name='B')
        c = sk.point(seed_w, seed_h, name='C')
        d = sk.point(zero, seed_h, name='D')
        ab = sk.line(a, b, name='AB')
        bc = sk.line(b, c, name='BC')
        cd = sk.line(c, d, name='CD')
        da = sk.line(d, a, name='DA')
        sk.constrain(
            sk.coincident(a, sk.origin),
            sk.horizontal(ab),
            sk.horizontal(cd),
            sk.vertical(bc),
            sk.vertical(da),
            sk.length(ab) == part.prop('Width'),
            sk.length(da) == seed_h,
        )
        return sk

    return profile()


def _unrelated_square(part, side=10.0 * mm, name='unrelated'):
    zero = 0.0 * mm

    @part.sketch(part.XY_plane, name=name)
    def unrelated(sk, zero=zero, side=side):
        sk.polyline(
            [(zero, zero), (side, zero), (side, side), (zero, side)],
            name='outline',
        )
        return sk

    return unrelated()


def test_set_prop_writes_solved_rectangle_positions_and_profile():
    part = _part()
    sketch = _linked_rectangle(part, width=40.0 * mm, height=40.0 * mm)
    part.extrude(sketch, depth=10.0 * mm, name='Pad')
    before = _point_xy(sketch)
    assert _width_si(sketch) == pytest.approx(0.040, abs=1e-9)
    bbox_before = _profile_bbox_si(sketch)
    assert bbox_before[2] - bbox_before[0] == pytest.approx(0.040, abs=1e-9)
    solid_before = part.bbox_si()

    part.set_prop('Width', 60.0 * mm)

    after = _point_xy(sketch)
    assert after != before
    assert _width_si(sketch) == pytest.approx(0.060, abs=1e-9)
    assert sketch._points['B'].x == pytest.approx(0.060, abs=1e-9)
    assert sketch._points['C'].x == pytest.approx(0.060, abs=1e-9)
    assert sketch._points['A'].x == pytest.approx(0.0, abs=1e-9)
    bbox = _profile_bbox_si(sketch)
    assert bbox[2] - bbox[0] == pytest.approx(0.060, abs=1e-9)
    assert bbox[3] - bbox[1] == pytest.approx(0.040, abs=1e-9)
    solid = part.bbox_si()
    assert solid != solid_before
    assert solid[1][0] - solid[0][0] == pytest.approx(0.060, abs=1e-9)
    assert part.prop('Width').to(mm).magnitude == pytest.approx(60.0)


def test_two_linked_sketches_update_once_unrelated_stays():
    part = _part()
    first = _linked_rectangle(part, width=40.0 * mm, name='first')
    second = _linked_rectangle(part, width=40.0 * mm, height=25.0 * mm, name='second')
    unrelated = _unrelated_square(part)
    unrelated_before = _point_xy(unrelated)
    first_before = _point_xy(first)
    second_before = _point_xy(second)

    part.set_prop('Width', 60.0 * mm)
    assert _width_si(first) == pytest.approx(0.060, abs=1e-9)
    assert _width_si(second) == pytest.approx(0.060, abs=1e-9)
    assert _point_xy(first) != first_before
    assert _point_xy(second) != second_before
    assert _point_xy(unrelated) == unrelated_before

    part.set_prop('Width', 60.0 * mm)
    assert _width_si(first) == pytest.approx(0.060, abs=1e-9)
    assert _width_si(second) == pytest.approx(0.060, abs=1e-9)
    assert _point_xy(unrelated) == unrelated_before

    part.set_prop('Width', 80.0 * mm)
    assert _width_si(first) == pytest.approx(0.080, abs=1e-9)
    assert _width_si(second) == pytest.approx(0.080, abs=1e-9)
    part.set_prop('Width', 100.0 * mm)
    assert _width_si(first) == pytest.approx(0.100, abs=1e-9)
    assert _width_si(second) == pytest.approx(0.100, abs=1e-9)
    assert _point_xy(unrelated) == unrelated_before
    bbox = _profile_bbox_si(first)
    assert bbox[2] - bbox[0] == pytest.approx(0.100, abs=1e-9)


def test_length_and_angle_links_write_si_geometry():
    part = _part()
    part.set_prop('Span', 1.0 * inch)
    zero = 0.0 * mm

    @part.sketch(part.XY_plane, name='length_link')
    def length_link(sk):
        a = sk.point(zero, zero, name='A')
        b = sk.point(10.0 * mm, zero, name='B')
        line = sk.line(a, b, name='AB')
        sk.constrain(
            sk.fixed_point(a),
            sk.horizontal(line),
            sk.length(line) == part.prop('Span'),
        )
        return sk

    length_sketch = length_link()
    part.set_prop('Span', 2.0 * inch)
    assert _width_si(length_sketch) == pytest.approx(0.0508, abs=1e-9)

    part.set_prop('Tilt', 90.0 * degree)

    @part.sketch(part.XY_plane, name='angle_link')
    def angle_link(sk):
        o = sk.point(zero, zero, name='O')
        a = sk.point(10.0 * mm, zero, name='A')
        b = sk.point(zero, 10.0 * mm, name='B')
        la = sk.line(o, a, name='OA')
        lb = sk.line(o, b, name='OB')
        sk.constrain(
            sk.fixed_point(o),
            sk.horizontal(la),
            sk.length(la) == 10.0 * mm,
            sk.length(lb) == 10.0 * mm,
            sk.angle(la, lb) == part.prop('Tilt'),
        )
        return sk

    angle_sketch = angle_link()
    assert math.hypot(
        angle_sketch._points['B'].x, angle_sketch._points['B'].y - 0.010,
    ) <= 1e-7
    part.set_prop('Tilt', 45.0 * degree)
    bx, by = angle_sketch._points['B'].x, angle_sketch._points['B'].y
    half = 0.010 / math.sqrt(2.0)
    assert math.hypot(bx - half, by - half) <= 1e-7


def test_incompatible_unit_refusal_leaves_table_and_points():
    part = _part()
    sketch = _linked_rectangle(part, width=40.0 * mm)
    before = _point_xy(sketch)
    with pytest.raises(TypeError) as excinfo:
        part.set_prop('Width', 45.0 * degree)
    assert str(excinfo.value) == (
        "Property 'Width' is an angle; a length dimension requires a "
        "length Quantity (e.g. 20 * mm)."
    )
    assert str(excinfo.value) == PROPERTY_UNIT_MISMATCH_LENGTH.format(
        name='Width')
    assert part.prop('Width').to(mm).magnitude == pytest.approx(40.0)
    assert _point_xy(sketch) == before
    assert _width_si(sketch) == pytest.approx(0.040, abs=1e-9)


def test_failed_solve_updates_property_but_keeps_geometry(monkeypatch):
    part = _part()
    sketch = _linked_rectangle(part, width=40.0 * mm)
    before = _point_xy(sketch)

    def _failed_solve(_self, _sketch):
        return SolveResult(
            status=SolveStatus.OVERCONSTRAINED,
            converged=False,
            residual=1.0,
            iterations=0,
            solve_time=0.0,
            dof_before=0,
            dof_after=0,
            n_constraints=1,
            n_reduced=0,
            positions=_MOVED_RECT,
            system_status=ConstraintSystemStatus.OVERCONSTRAINED,
        )

    monkeypatch.setattr(
        'kenforma.solver.ConstraintSolver.solve', _failed_solve)
    part.set_prop('Width', 60.0 * mm)
    assert part.prop('Width').to(mm).magnitude == pytest.approx(60.0)
    assert _point_xy(sketch) == before
    assert _width_si(sketch) == pytest.approx(0.040, abs=1e-9)


def test_overconstrained_solve_does_not_move_points():
    part = _part()
    sketch = _linked_rectangle(part, width=40.0 * mm)
    b = sketch._points['B']
    sketch.constrain(sketch.fixed_point(b))
    before = _point_xy(sketch)
    part.set_prop('Width', 60.0 * mm)
    assert part.prop('Width').to(mm).magnitude == pytest.approx(60.0)
    assert _point_xy(sketch) == before
    assert _width_si(sketch) == pytest.approx(0.040, abs=1e-9)
    result = ConstraintSolver().solve(sketch)
    assert not result.converged or (
        result.system_status is ConstraintSystemStatus.OVERCONSTRAINED)


def test_converged_missing_point_writes_nothing(monkeypatch):
    part = _part()
    sketch = _linked_rectangle(part, width=40.0 * mm)
    before = _point_xy(sketch)
    moved = dict(_MOVED_RECT)
    del moved['C']

    monkeypatch.setattr(
        'kenforma.solver.ConstraintSolver.solve',
        lambda _self, _sketch: _converged_result(moved),
    )
    part.set_prop('Width', 60.0 * mm)
    assert part.prop('Width').to(mm).magnitude == pytest.approx(60.0)
    assert _point_xy(sketch) == before
    assert _width_si(sketch) == pytest.approx(0.040, abs=1e-9)


def test_converged_malformed_point_writes_nothing(monkeypatch):
    part = _part()
    sketch = _linked_rectangle(part, width=40.0 * mm)
    before = _point_xy(sketch)
    moved = dict(_MOVED_RECT)
    moved['C'] = (0.060,)

    monkeypatch.setattr(
        'kenforma.solver.ConstraintSolver.solve',
        lambda _self, _sketch: _converged_result(moved),
    )
    part.set_prop('Width', 60.0 * mm)
    assert _point_xy(sketch) == before
    assert sketch._points['B'].x == pytest.approx(0.040, abs=1e-12)


def test_non_finite_solve_positions_are_not_published(monkeypatch):
    part = _part()
    sketch = _linked_rectangle(part, width=40.0 * mm)
    before = _point_xy(sketch)
    moved = dict(_MOVED_RECT)
    moved['C'] = (float('nan'), 0.040)

    monkeypatch.setattr(
        'kenforma.solver.ConstraintSolver.solve',
        lambda _self, _sketch: _converged_result(moved),
    )
    part.set_prop('Width', 60.0 * mm)
    assert _point_xy(sketch) == before
    assert sketch._points['B'].x == pytest.approx(0.040, abs=1e-12)
    assert sketch._points['D'].y == pytest.approx(0.040, abs=1e-12)


def test_mid_write_raise_rolls_back_earlier_points(monkeypatch):
    part = _part()
    sketch = _linked_rectangle(part, width=40.0 * mm)
    before = _point_xy(sketch)
    real_c = sketch._points['C']

    class _BoomPoint:
        def __init__(self, inner):
            object.__setattr__(self, 'name', inner.name)
            object.__setattr__(self, '_x_si', inner._x_si)
            object.__setattr__(self, '_y_si', inner._y_si)

        def __setattr__(self, key, value):
            if key == '_y_si':
                raise RuntimeError('blocked')
            object.__setattr__(self, key, value)

    sketch._points['C'] = _BoomPoint(real_c)
    monkeypatch.setattr(
        'kenforma.solver.ConstraintSolver.solve',
        lambda _self, _sketch: _converged_result(dict(_MOVED_RECT)),
    )
    with pytest.raises(RuntimeError, match='blocked'):
        part.set_prop('Width', 60.0 * mm)
    assert sketch._points['B']._x_si == pytest.approx(before['B'][0], abs=1e-12)
    assert sketch._points['A']._x_si == pytest.approx(before['A'][0], abs=1e-12)
    assert sketch._points['D']._x_si == pytest.approx(before['D'][0], abs=1e-12)
    assert sketch._points['C']._x_si == pytest.approx(before['C'][0], abs=1e-12)


def test_reference_dimension_and_dof_status_unchanged():
    part = _part()
    sketch = _linked_rectangle(part, width=40.0 * mm)
    da = sketch._lines['DA']
    ref = sketch.length(da, reference=True) == 40.0 * mm
    sketch.constrain(ref)
    assert ref.is_reference is True
    dof_before = sketch.degrees_of_freedom()
    result = ConstraintSolver().solve(sketch)
    assert result.converged
    assert result.system_status is ConstraintSystemStatus.WELL_CONSTRAINED
    status_before = result.system_status

    part.set_prop('Width', 60.0 * mm)
    assert ref.is_reference is True
    assert sketch.degrees_of_freedom() == dof_before
    again = ConstraintSolver().solve(sketch)
    assert again.converged
    assert again.system_status is status_before
    assert _width_si(sketch) == pytest.approx(0.060, abs=1e-9)
    measured = ref.measured_value()
    assert measured is not None
    assert float(measured.to(mm).magnitude) == pytest.approx(40.0, abs=1e-6)


def test_successful_writeback_sets_system_status_and_marks_sketch_dirty():
    part = _part()
    sketch = _linked_rectangle(part, width=40.0 * mm)
    node = next(
        n for n in part._features
        if (getattr(n, 'params', None) or {}).get('sketch') is sketch
    )
    assert node.status is not FeatureStatus.DIRTY
    part.set_prop('Width', 60.0 * mm)
    assert _width_si(sketch) == pytest.approx(0.060, abs=1e-9)
    assert node.status is FeatureStatus.DIRTY
    assert getattr(sketch, '_system_status') is (
        ConstraintSystemStatus.WELL_CONSTRAINED)


def test_public_set_prop_signature_and_save_format_unchanged():
    sig = inspect.signature(PropertyMixin.set_prop)
    assert list(sig.parameters) == ['self', 'name', 'value']
    part = _part()
    sketch = _linked_rectangle(part, width=40.0 * mm)
    returned = part.set_prop('Width', 50.0 * mm)
    assert isinstance(returned, PropertyRef)
    assert returned.name == 'Width'
    dumped = part.to_dict()
    assert dumped['property_format'] == PROPERTY_FORMAT
    assert PROPERTY_FORMAT == 1
    assert PART_READER_VERSION == 8
    sketch_dump = sketch.to_dict()
    assert sketch_dump['property_format'] == PROPERTY_FORMAT
    assert 'property_links' in sketch_dump


@pytest.mark.occ
def test_set_prop_rebuilds_occ_volume_and_bbox():
    pytest.importorskip(
        'OCC.Core', reason='pythonocc-core required for the B-rep')
    from kenforma.export.step import FeatureEvaluator

    part = _part(name='occ_block')
    sketch = _linked_rectangle(part, width=40.0 * mm, height=40.0 * mm)
    part.extrude(sketch, depth=10.0 * mm, name='Pad')

    def _volume_mm3():
        _compound, shapes = FeatureEvaluator(part).evaluate()
        assert shapes
        return FeatureEvaluator._solid_volume(shapes[0])

    before = _volume_mm3()
    assert before == pytest.approx(16000.0, rel=1e-6)
    part.set_prop('Width', 60.0 * mm)
    after = _volume_mm3()
    assert after == pytest.approx(24000.0, rel=1e-6)
    lo, hi = part.bbox_si()
    assert hi[0] - lo[0] == pytest.approx(0.060, abs=1e-9)
    assert hi[1] - lo[1] == pytest.approx(0.040, abs=1e-9)
    assert hi[2] - lo[2] == pytest.approx(0.010, abs=1e-9)
