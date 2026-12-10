"""
tests/test_sketch_transform_edit.py
===================================
Move, copy, rotate, scale, and stretch of sketch entities (A6).
"""

from __future__ import annotations

import math

import pytest

from kenforma.color import ColorRegistry
from kenforma.runner import KenformaRunner
from kenforma.sketch import (
    Sketch,
    SketchArc,
    SketchPlane,
    move_entities,
    rotate_entities,
    scale_entities,
    stretch_entities,
)
from kenforma.sketch._entities_curve import SketchEllipse
from kenforma.sketch.transform import SketchTransformError
from kenforma.solver import ConstraintSolver, ConstraintSystemStatus
from kenforma.ui.sketch_status import stored_system_status
from kenforma.units import Q_, UnitSystem, degree, meter


def _sketch():
    return Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem('meter', 'degree'),
        registry=ColorRegistry(),
    )


def _authored_arc(sk, center, start, end, name, sweep):
    """Register an authored-end arc so it appears in ``sk.entities``."""
    radius = math.hypot(start.x - center.x, start.y - center.y)
    arc = SketchArc(
        center, Q_(radius, meter), 0.0 * degree, sweep,
        name=name, registry=sk._registry, units=sk._units,
        start=start, end=end,
    )
    sk._arcs[name] = arc
    sk._entities.append(arc)
    return arc


def test_move_entities_in_place_translates_free_points():
    sk = _sketch()
    a = sk.point(0.0 * meter, 0.0 * meter, name='A')
    b = sk.point(1.0 * meter, 0.0 * meter, name='B')
    line = sk.line(a, b, name='L')
    returned = move_entities(sk, [line], 2.0 * meter, 3.0 * meter)
    assert returned == [line]
    assert a.x == pytest.approx(2.0)
    assert a.y == pytest.approx(3.0)
    assert b.x == pytest.approx(3.0)
    assert b.y == pytest.approx(3.0)


def test_move_drags_shared_endpoint_of_unselected_line():
    sk = _sketch()
    a = sk.point(0.0 * meter, 0.0 * meter, name='A')
    b = sk.point(1.0 * meter, 0.0 * meter, name='B')
    c = sk.point(1.0 * meter, 1.0 * meter, name='C')
    selected = sk.line(a, b, name='L1')
    unselected = sk.line(b, c, name='L2')
    move_entities(sk, [selected], 1.0 * meter, 0.0 * meter)
    assert a.x == pytest.approx(1.0)
    assert a.y == pytest.approx(0.0)
    assert b.x == pytest.approx(2.0)
    assert b.y == pytest.approx(0.0)
    assert c.x == pytest.approx(1.0)
    assert c.y == pytest.approx(1.0)
    assert unselected.start is b
    assert unselected.end is c


def test_move_fixed_point_refuses():
    sk = _sketch()
    p3 = sk.point(1.0 * meter, 2.0 * meter, name='P3')
    sk.constrain(sk.fixed_point(p3))
    before = (p3.x, p3.y, sk.n_entities, sk.n_constraints)
    with pytest.raises(SketchTransformError) as exc:
        move_entities(sk, [p3], 1.0 * meter, 0.0 * meter)
    assert str(exc.value) == (
        'move_entities cannot move a fixed point: P3. '
        'Remove sk.fixed_point(P3) or pass copy=True.'
    )
    assert exc.value.code == 'fixed_point'
    assert (p3.x, p3.y, sk.n_entities, sk.n_constraints) == before


def test_copy_move_returns_new_entities_no_relations():
    sk = _sketch()
    a = sk.point(0.0 * meter, 0.0 * meter, name='A')
    b = sk.point(1.0 * meter, 0.0 * meter, name='B')
    line = sk.line(a, b, name='L')
    n_before = (sk.n_entities, sk.n_constraints)
    created = move_entities(
        sk, [line], 2.0 * meter, 0.0 * meter, copy=True,
    )
    assert len(created) == 1
    copy = created[0]
    assert copy is not line
    assert copy.start is not a
    assert copy.end is not b
    assert copy.start.x == pytest.approx(2.0)
    assert copy.start.y == pytest.approx(0.0)
    assert copy.end.x == pytest.approx(3.0)
    assert copy.end.y == pytest.approx(0.0)
    assert a.x == pytest.approx(0.0)
    assert b.x == pytest.approx(1.0)
    assert sk.n_constraints == n_before[1]
    assert sk.n_entities == n_before[0] + 3


def test_rotate_entities_90deg_about_origin():
    sk = _sketch()
    origin = sk.point(0.0 * meter, 0.0 * meter, name='O')
    point = sk.point(1.0 * meter, 0.0 * meter, name='P')
    rotate_entities(sk, [point], origin, 90.0 * degree)
    assert point.x == pytest.approx(0.0, abs=1e-12)
    assert point.y == pytest.approx(1.0, abs=1e-12)
    assert origin.x == pytest.approx(0.0)
    assert origin.y == pytest.approx(0.0)


def test_rotate_copy_preserves_arc_sweep():
    sk = _sketch()
    origin = sk.point(0.0 * meter, 0.0 * meter, name='O')
    center = sk.point(2.0 * meter, 0.0 * meter, name='C')
    arc = sk.arc(
        center, 1.0 * meter,
        start_angle=0.0 * degree, sweep_angle=90.0 * degree,
        name='A',
    )
    sweep = arc.sweep_angle
    created = rotate_entities(
        sk, [arc], origin, 90.0 * degree, copy=True,
    )
    assert len(created) == 1
    copied = created[0]
    assert isinstance(copied, SketchArc)
    assert copied is not arc
    assert copied.sweep_angle == pytest.approx(sweep)
    assert copied.sweep_angle == pytest.approx(math.radians(90.0))
    assert arc.sweep_angle == pytest.approx(sweep)
    assert copied.center.x == pytest.approx(0.0, abs=1e-12)
    assert copied.center.y == pytest.approx(2.0, abs=1e-12)
    assert copied.start_angle == pytest.approx(math.radians(90.0))


def test_scale_entities_copy_scales_radius_dimension():
    sk = _sketch()
    center = sk.point(0.0 * meter, 0.0 * meter, name='C')
    circle = sk.circle(center, 1.0 * meter, name='seed')
    sk.constrain(sk.radius(circle) == 1.0 * meter)
    created = scale_entities(sk, [circle], center, 2.0, copy=True)
    assert len(created) == 1
    copy = created[0]
    assert copy is not circle
    assert copy.radius == pytest.approx(2.0)
    assert circle.radius == pytest.approx(1.0)
    copied = [
        expr for expr in sk.constraints
        if expr.kind == 'radius' and expr.lhs is copy
    ]
    assert len(copied) == 1
    assert float(copied[0].value.to(meter).magnitude) == pytest.approx(2.0)
    seeds = [
        expr for expr in sk.constraints
        if expr.kind == 'radius' and expr.lhs is circle
    ]
    assert len(seeds) == 1
    assert float(seeds[0].value.to(meter).magnitude) == pytest.approx(1.0)


def test_scale_zero_refuses():
    sk = _sketch()
    origin = sk.point(0.0 * meter, 0.0 * meter, name='O')
    point = sk.point(1.0 * meter, 0.0 * meter, name='P')
    before = (point.x, point.y, sk.n_entities)
    with pytest.raises(SketchTransformError) as exc:
        scale_entities(sk, [point], origin, 0)
    assert str(exc.value) == 'scale_entities needs a factor > 0, got 0.'
    assert exc.value.code == 'scale_factor'
    assert (point.x, point.y, sk.n_entities) == before


def test_scale_dimensioned_in_place_refuses():
    sk = _sketch()
    center = sk.point(0.0 * meter, 0.0 * meter, name='C')
    circle = sk.circle(center, 1.0 * meter, name='C1')
    sk.constrain(sk.radius(circle) == 1.0 * meter)
    before = (circle.radius, sk.n_entities, sk.n_constraints)
    with pytest.raises(SketchTransformError) as exc:
        scale_entities(sk, [circle], center, 2.0)
    assert str(exc.value) == (
        'scale_entities cannot scale a dimensioned entity: C1. '
        'Make the dimension driven, or pass copy=True.'
    )
    assert exc.value.code == 'dimensioned'
    assert (circle.radius, sk.n_entities, sk.n_constraints) == before


def test_stretch_moves_inside_box_only():
    sk = _sketch()
    inside = sk.point(0.2 * meter, 0.2 * meter, name='IN')
    outside = sk.point(2.0 * meter, 0.2 * meter, name='OUT')
    line = sk.line(inside, outside, name='L')
    stretch_entities(
        sk, [line],
        box=((0.0 * meter, 0.0 * meter), (1.0 * meter, 1.0 * meter)),
        dx=0.5 * meter,
        dy=0.25 * meter,
    )
    assert inside.x == pytest.approx(0.7)
    assert inside.y == pytest.approx(0.45)
    assert outside.x == pytest.approx(2.0)
    assert outside.y == pytest.approx(0.2)


def test_stretch_arc_across_box_refuses():
    sk = _sketch()
    center = sk.point(0.0 * meter, 0.0 * meter, name='C')
    arc = sk.arc(
        center, 1.0 * meter,
        start_angle=0.0 * degree, sweep_angle=90.0 * degree,
        name='A1',
    )
    before = (
        arc.center.x, arc.center.y, arc.radius,
        arc.start_angle, arc.sweep_angle, sk.n_entities,
    )
    with pytest.raises(SketchTransformError) as exc:
        stretch_entities(
            sk, [arc],
            box=((0.5 * meter, -0.5 * meter), (1.5 * meter, 0.5 * meter)),
            dx=1.0 * meter,
            dy=0.0 * meter,
        )
    assert str(exc.value) == (
        'stretch_entities cannot stretch arc A1 across the box edge.'
    )
    assert exc.value.code == 'stretch_arc'
    assert (
        arc.center.x, arc.center.y, arc.radius,
        arc.start_angle, arc.sweep_angle, sk.n_entities,
    ) == before


def test_editor_completions_name_transform_functions():
    from pathlib import Path
    source = (
        Path(__file__).resolve().parents[1] / 'kenforma' / 'ui' / 'editor.py'
    ).read_text(encoding='utf-8')
    for name in (
        'move_entities(',
        'rotate_entities(',
        'scale_entities(',
        'stretch_entities(',
    ):
        assert name in source


def test_transform_exports_in_sketch_all():
    import kenforma.sketch as sketch_pkg
    from kenforma.sketch import (
        move_entities as exported_move,
        rotate_entities as exported_rotate,
        scale_entities as exported_scale,
        stretch_entities as exported_stretch,
    )

    assert exported_move is move_entities
    assert exported_rotate is rotate_entities
    assert exported_scale is scale_entities
    assert exported_stretch is stretch_entities
    for name in (
        'move_entities',
        'rotate_entities',
        'scale_entities',
        'stretch_entities',
    ):
        assert name in sketch_pkg.__all__


def test_old_build_import_message(tmp_path, monkeypatch):
    import kenforma.sketch
    monkeypatch.delattr(kenforma.sketch, 'move_entities')
    src = tmp_path / 'older.kenforma'
    src.write_text(
        "from kenforma.sketch import move_entities\n",
        encoding='utf-8',
    )
    result = KenformaRunner().run(str(src))
    assert result.success is False
    assert result.errors
    err = result.errors[0]
    assert err.split(' (')[0] == (
        "Execution error: cannot import name 'move_entities' "
        "from 'kenforma.sketch'"
    )
    assert err[len(err.split(' (')[0]):].startswith(' (')


def test_inplace_rotate_horizontal_line_is_not_stale_solved():
    sk = _sketch()
    a = sk.point(0.0 * meter, 0.0 * meter, name='A')
    b = sk.point(1.0 * meter, 0.0 * meter, name='B')
    line = sk.line(a, b, name='L')
    sk.constrain(sk.horizontal(line))
    solved = ConstraintSolver().solve(sk)
    assert solved.converged
    before_status = stored_system_status(sk)
    assert before_status is not ConstraintSystemStatus.UNKNOWN
    origin = sk.point(0.0 * meter, 0.0 * meter, name='O')
    rotate_entities(sk, [line], origin, 90.0 * degree)
    assert a.x == pytest.approx(0.0, abs=1e-12)
    assert a.y == pytest.approx(0.0, abs=1e-12)
    assert b.x == pytest.approx(0.0, abs=1e-12)
    assert b.y == pytest.approx(1.0, abs=1e-12)
    status = stored_system_status(sk)
    assert status is ConstraintSystemStatus.UNKNOWN
    rotated = (a.x, a.y, b.x, b.y)
    ConstraintSolver().solve(sk)
    assert (a.x, a.y, b.x, b.y) == pytest.approx(rotated, abs=1e-12)


def test_rotate_arc_in_place():
    sk = _sketch()
    origin = sk.point(0.0 * meter, 0.0 * meter, name='O')
    center = sk.point(2.0 * meter, 0.0 * meter, name='C')
    arc = sk.arc(
        center, 1.0 * meter,
        start_angle=0.0 * degree, sweep_angle=90.0 * degree,
        name='A',
    )
    rotate_entities(sk, [arc], origin, 90.0 * degree)
    assert center.x == pytest.approx(0.0, abs=1e-12)
    assert center.y == pytest.approx(2.0, abs=1e-12)
    assert arc.radius == pytest.approx(1.0)
    assert arc.start_angle == pytest.approx(math.radians(90.0))
    assert arc.sweep_angle == pytest.approx(math.radians(90.0))


def test_rotate_authored_end_arc_in_place():
    sk = _sketch()
    origin = sk.point(0.0 * meter, 0.0 * meter, name='O')
    center = sk.point(0.0 * meter, 0.0 * meter, name='C')
    start = sk.point(1.0 * meter, 0.0 * meter, name='S')
    end = sk.point(0.0 * meter, 1.0 * meter, name='E')
    arc = _authored_arc(sk, center, start, end, 'A', 90.0 * degree)
    assert arc.ends_authored
    rotate_entities(sk, [arc], origin, 90.0 * degree)
    assert start.x == pytest.approx(0.0, abs=1e-12)
    assert start.y == pytest.approx(1.0, abs=1e-12)
    assert end.x == pytest.approx(-1.0, abs=1e-12)
    assert end.y == pytest.approx(0.0, abs=1e-12)
    assert arc.start_angle == pytest.approx(math.radians(90.0))
    assert arc.sweep_angle == pytest.approx(math.radians(90.0))


def test_rotate_negative_sweep_arc_in_place():
    sk = _sketch()
    origin = sk.point(0.0 * meter, 0.0 * meter, name='O')
    center = sk.point(1.0 * meter, 0.0 * meter, name='C')
    arc = sk.arc(
        center, 0.5 * meter,
        start_angle=0.0 * degree, sweep_angle=-90.0 * degree,
        name='A',
    )
    rotate_entities(sk, [arc], origin, 90.0 * degree)
    assert center.x == pytest.approx(0.0, abs=1e-12)
    assert center.y == pytest.approx(1.0, abs=1e-12)
    assert arc.sweep_angle == pytest.approx(-math.radians(90.0))
    assert arc.start_angle == pytest.approx(math.radians(90.0))


def test_scale_arc_in_place():
    sk = _sketch()
    center = sk.point(0.0 * meter, 0.0 * meter, name='C')
    arc = sk.arc(
        center, 1.0 * meter,
        start_angle=0.0 * degree, sweep_angle=90.0 * degree,
        name='A',
    )
    scale_entities(sk, [arc], center, 2.0)
    assert arc.radius == pytest.approx(2.0)
    assert arc.sweep_angle == pytest.approx(math.radians(90.0))
    assert center.x == pytest.approx(0.0)
    assert center.y == pytest.approx(0.0)


def test_ellipse_in_place_rotate_and_scale():
    sk = _sketch()
    center = sk.point(1.0 * meter, 0.0 * meter, name='C')
    ellipse = sk.ellipse(
        center, 0.4 * meter, 0.2 * meter, 0.0, name='E',
    )
    assert hasattr(ellipse, '_semi_major')
    assert hasattr(ellipse, '_semi_minor')
    assert hasattr(ellipse, '_angle_rad')
    origin = sk.point(0.0 * meter, 0.0 * meter, name='O')
    rotate_entities(sk, [ellipse], origin, 90.0 * degree)
    assert isinstance(ellipse, SketchEllipse)
    assert center.x == pytest.approx(0.0, abs=1e-12)
    assert center.y == pytest.approx(1.0, abs=1e-12)
    assert ellipse.semi_major == pytest.approx(0.4)
    assert ellipse.semi_minor == pytest.approx(0.2)
    assert ellipse.angle_rad == pytest.approx(math.radians(90.0))
    scale_entities(sk, [ellipse], center, 2.0)
    assert ellipse.semi_major == pytest.approx(0.8)
    assert ellipse.semi_minor == pytest.approx(0.4)
    assert ellipse._semi_major == pytest.approx(0.8)
    assert ellipse._semi_minor == pytest.approx(0.4)


def test_stretch_arc_fully_inside_box():
    sk = _sketch()
    center = sk.point(0.5 * meter, 0.5 * meter, name='C')
    arc = sk.arc(
        center, 0.2 * meter,
        start_angle=0.0 * degree, sweep_angle=90.0 * degree,
        name='A',
    )
    stretch_entities(
        sk, [arc],
        box=((0.0 * meter, 0.0 * meter), (1.0 * meter, 1.0 * meter)),
        dx=0.5 * meter,
        dy=0.25 * meter,
    )
    assert center.x == pytest.approx(1.0)
    assert center.y == pytest.approx(0.75)
    assert arc.radius == pytest.approx(0.2)
    assert arc.sweep_angle == pytest.approx(math.radians(90.0))


def test_move_dimension_pinned_point_refuses():
    sk = _sketch()
    p = sk.point(0.0 * meter, 0.0 * meter, name='P')
    q = sk.point(1.0 * meter, 0.0 * meter, name='Q')
    sk.constrain(sk.distance(p, q) == 1.0 * meter)
    before = (p.x, p.y, q.x, q.y, sk.n_entities, sk.n_constraints)
    with pytest.raises(SketchTransformError) as exc:
        move_entities(sk, [p], 1.0 * meter, 0.0 * meter)
    assert str(exc.value) == (
        'move_entities cannot move P: it is pinned by a '
        'driving distance dimension. Make the dimension '
        'driven, or pass copy=True.'
    )
    assert exc.value.code == 'dimension_pinned'
    assert 'fixed_point' not in str(exc.value)
    assert (p.x, p.y, q.x, q.y, sk.n_entities, sk.n_constraints) == before


def test_rotate_angle_dimension_pinned_refuses():
    sk = _sketch()
    a = sk.point(0.0 * meter, 0.0 * meter, name='A')
    b = sk.point(1.0 * meter, 0.0 * meter, name='B')
    c = sk.point(0.0 * meter, 1.0 * meter, name='C')
    selected = sk.line(a, b, name='L1')
    other = sk.line(a, c, name='L2')
    sk.constrain(sk.angle(selected, other) == 90.0 * degree)
    origin = sk.point(0.0 * meter, 0.0 * meter, name='O')
    before = (b.x, b.y, c.x, c.y, sk.n_constraints)
    with pytest.raises(SketchTransformError) as exc:
        rotate_entities(sk, [selected], origin, 45.0 * degree)
    assert exc.value.code == 'dimension_pinned'
    assert 'driving angle dimension' in str(exc.value)
    assert 'fixed_point' not in str(exc.value)
    assert (b.x, b.y, c.x, c.y, sk.n_constraints) == before
    assert other.end is c


def test_move_radius_dimension_pinned_center_refuses():
    sk = _sketch()
    center = sk.point(0.0 * meter, 0.0 * meter, name='C')
    start = sk.point(1.0 * meter, 0.0 * meter, name='S')
    end = sk.point(0.0 * meter, 1.0 * meter, name='E')
    arc = _authored_arc(sk, center, start, end, 'A1', 90.0 * degree)
    sk.constrain(sk.radius(arc) == 1.0 * meter)
    before = (center.x, center.y, start.x, start.y, sk.n_constraints)
    with pytest.raises(SketchTransformError) as exc:
        move_entities(sk, [center], 1.0 * meter, 0.0 * meter)
    assert exc.value.code == 'dimension_pinned'
    assert 'driving radius dimension' in str(exc.value)
    assert (center.x, center.y, start.x, start.y, sk.n_constraints) == before


def test_move_shared_authored_arc_end_refuses():
    sk = _sketch()
    a = sk.point(-1.0 * meter, 0.0 * meter, name='A')
    b = sk.point(1.0 * meter, 0.0 * meter, name='B')
    c = sk.point(0.0 * meter, 0.0 * meter, name='C')
    e = sk.point(0.0 * meter, 1.0 * meter, name='E')
    line = sk.line(a, b, name='L')
    arc = _authored_arc(sk, c, b, e, 'A1', 90.0 * degree)
    before = (
        a.x, a.y, b.x, b.y, arc.center.x, arc.start_angle, sk.n_entities,
    )
    with pytest.raises(SketchTransformError) as exc:
        move_entities(sk, [line], 0.5 * meter, 0.0 * meter)
    assert str(exc.value) == (
        'move_entities cannot move B: it is an authored '
        'start of unselected arc A1. Select the arc '
        'or pass copy=True.'
    )
    assert exc.value.code == 'shared_arc_end'
    assert (
        a.x, a.y, b.x, b.y, arc.center.x, arc.start_angle, sk.n_entities,
    ) == before


def test_mid_op_refusal_rolls_back(monkeypatch):
    import kenforma.sketch.transform as transform_mod

    sk = _sketch()
    a = sk.point(0.0 * meter, 0.0 * meter, name='A')
    b = sk.point(1.0 * meter, 0.0 * meter, name='B')
    line = sk.line(a, b, name='L')
    before = (a.x, a.y, b.x, b.y, sk.n_entities, sk.n_constraints)

    def boom(entities, xform):
        raise SketchTransformError('mid-op', code='non_finite')

    monkeypatch.setattr(transform_mod, '_apply_size_and_angles', boom)
    with pytest.raises(SketchTransformError) as exc:
        move_entities(sk, [line], 2.0 * meter, 3.0 * meter)
    assert exc.value.code == 'non_finite'
    assert (a.x, a.y, b.x, b.y, sk.n_entities, sk.n_constraints) == before


def test_copy_dimension_failure_rolls_back(monkeypatch):
    import kenforma.sketch.transform as transform_mod

    sk = _sketch()
    center = sk.point(0.0 * meter, 0.0 * meter, name='C')
    circle = sk.circle(center, 1.0 * meter, name='seed')
    sk.constrain(sk.radius(circle) == 1.0 * meter)
    before = (sk.n_entities, sk.n_constraints, circle.radius, center.x)

    def boom(*_args, **_kwargs):
        raise SketchTransformError('mid-copy', code='dimensioned')

    monkeypatch.setattr(transform_mod, '_copy_driving_dimensions', boom)
    with pytest.raises(SketchTransformError) as exc:
        scale_entities(sk, [circle], center, 2.0, copy=True)
    assert exc.value.code == 'dimensioned'
    assert (sk.n_entities, sk.n_constraints, circle.radius, center.x) == before


def test_move_copy_carries_length_dimension():
    sk = _sketch()
    a = sk.point(0.0 * meter, 0.0 * meter, name='A')
    b = sk.point(1.0 * meter, 0.0 * meter, name='B')
    line = sk.line(a, b, name='L')
    sk.constrain(sk.length(line) == 1.0 * meter)
    created = move_entities(
        sk, [line], 2.0 * meter, 0.0 * meter, copy=True,
    )
    copy = created[0]
    copied = [
        expr for expr in sk.constraints
        if expr.kind == 'length' and expr.lhs is copy
    ]
    assert len(copied) == 1
    assert float(copied[0].value.to(meter).magnitude) == pytest.approx(1.0)
    seeds = [
        expr for expr in sk.constraints
        if expr.kind == 'length' and expr.lhs is line
    ]
    assert len(seeds) == 1


def test_rotate_copy_carries_radius_dimension():
    sk = _sketch()
    origin = sk.point(0.0 * meter, 0.0 * meter, name='O')
    center = sk.point(2.0 * meter, 0.0 * meter, name='C')
    circle = sk.circle(center, 1.0 * meter, name='seed')
    sk.constrain(sk.radius(circle) == 1.0 * meter)
    created = rotate_entities(
        sk, [circle], origin, 90.0 * degree, copy=True,
    )
    copy = created[0]
    copied = [
        expr for expr in sk.constraints
        if expr.kind == 'radius' and expr.lhs is copy
    ]
    assert len(copied) == 1
    assert float(copied[0].value.to(meter).magnitude) == pytest.approx(1.0)


def test_scale_copy_leaves_angle_dimension_unscaled():
    sk = _sketch()
    a = sk.point(0.0 * meter, 0.0 * meter, name='A')
    b = sk.point(1.0 * meter, 0.0 * meter, name='B')
    line = sk.line(a, b, name='L')
    sk.constrain(sk.angle(line) == 0.0 * degree)
    created = scale_entities(sk, [line], a, 2.0, copy=True)
    copy = created[0]
    copied = [
        expr for expr in sk.constraints
        if expr.kind == 'angle' and expr.lhs is copy
    ]
    assert len(copied) == 1
    assert float(copied[0].value.to(degree).magnitude) == pytest.approx(0.0)


def test_copy_skips_distance_to_unselected_point():
    sk = _sketch()
    p = sk.point(0.0 * meter, 0.0 * meter, name='P')
    q = sk.point(1.0 * meter, 0.0 * meter, name='Q')
    sk.constrain(sk.distance(p, q) == 1.0 * meter)
    n_before = sk.n_constraints
    created = move_entities(
        sk, [p], 2.0 * meter, 0.0 * meter, copy=True,
    )
    assert len(created) == 1
    assert sk.n_constraints == n_before
    assert all(
        expr.lhs is p or expr.rhs is p or expr.lhs is q or expr.rhs is q
        for expr in sk.constraints if expr.kind == 'distance'
    )


def test_rotate_copy_shifts_absolute_angle_dimension():
    sk = _sketch()
    a = sk.point(1.0 * meter, 0.0 * meter, name='A')
    b = sk.point(2.0 * meter, 0.0 * meter, name='B')
    line = sk.line(a, b, name='L')
    sk.constrain(sk.angle(line) == 0.0 * degree)
    origin = sk.point(0.0 * meter, 0.0 * meter, name='O')
    created = rotate_entities(
        sk, [line], origin, 90.0 * degree, copy=True,
    )
    copy = created[0]
    copied = [
        expr for expr in sk.constraints
        if expr.kind == 'angle' and expr.lhs is copy
    ]
    assert len(copied) == 1
    assert float(copied[0].value.to(degree).magnitude) == pytest.approx(90.0)
    assert copy.start.x == pytest.approx(0.0, abs=1e-12)
    assert copy.start.y == pytest.approx(1.0, abs=1e-12)
    assert copy.end.x == pytest.approx(0.0, abs=1e-12)
    assert copy.end.y == pytest.approx(2.0, abs=1e-12)
    result = ConstraintSolver().solve(sk)
    assert result.converged
    sx, sy = result.positions[copy.start.name]
    ex, ey = result.positions[copy.end.name]
    dx, dy = ex - sx, ey - sy
    length = math.hypot(dx, dy)
    assert length > 1e-9
    assert dx / length == pytest.approx(0.0, abs=1e-6)


def test_rotate_copy_wraps_absolute_angle_dimension():
    sk = _sketch()
    a = sk.point(1.0 * meter, 0.0 * meter, name='A')
    b = sk.point(2.0 * meter, 0.0 * meter, name='B')
    line = sk.line(a, b, name='L')
    sk.constrain(sk.angle(line) == 0.0 * degree)
    origin = sk.point(0.0 * meter, 0.0 * meter, name='O')
    created = rotate_entities(
        sk, [line], origin, 270.0 * degree, copy=True,
    )
    copy = created[0]
    copied = [
        expr for expr in sk.constraints
        if expr.kind == 'angle' and expr.lhs is copy
    ]
    assert len(copied) == 1
    assert float(copied[0].value.to(degree).magnitude) == pytest.approx(90.0)


def test_rotate_copy_keeps_relative_angle_dimension():
    sk = _sketch()
    a = sk.point(1.0 * meter, 0.0 * meter, name='A')
    b = sk.point(2.0 * meter, 0.0 * meter, name='B')
    c = sk.point(1.0 * meter, 1.0 * meter, name='C')
    first = sk.line(a, b, name='L1')
    second = sk.line(a, c, name='L2')
    sk.constrain(sk.angle(first, second) == 90.0 * degree)
    origin = sk.point(0.0 * meter, 0.0 * meter, name='O')
    created = rotate_entities(
        sk, [first, second], origin, 90.0 * degree, copy=True,
    )
    copies = {id(entity): entity for entity in created}
    copied = [
        expr for expr in sk.constraints
        if expr.kind == 'angle'
        and id(expr.lhs) in copies
        and id(getattr(expr, 'rhs', None)) in copies
    ]
    assert len(copied) == 1
    assert float(copied[0].value.to(degree).magnitude) == pytest.approx(90.0)
    result = ConstraintSolver().solve(sk)
    assert result.converged
    lhs, rhs = copied[0].lhs, copied[0].rhs
    ax, ay = result.positions[lhs.start.name]
    bx, by = result.positions[lhs.end.name]
    cx, cy = result.positions[rhs.start.name]
    dx, dy = result.positions[rhs.end.name]
    dax, day = bx - ax, by - ay
    dbx, dby = dx - cx, dy - cy
    dot = dax * dbx + day * dby
    assert abs(dot) == pytest.approx(0.0, abs=1e-5)


def test_scale_nan_and_inf_factor_refused():
    sk = _sketch()
    origin = sk.point(0.0 * meter, 0.0 * meter, name='O')
    point = sk.point(1.0 * meter, 0.0 * meter, name='P')
    before = (point.x, point.y, sk.n_entities)
    for bad in (float('nan'), float('inf'), float('-inf')):
        with pytest.raises(SketchTransformError) as exc:
            scale_entities(sk, [point], origin, bad)
        assert exc.value.code == 'non_finite'
        assert 'factor > 0' in str(exc.value)
        assert (point.x, point.y, sk.n_entities) == before


def test_scale_copy_multiplies_length_dimension():
    sk = _sketch()
    a = sk.point(0.0 * meter, 0.0 * meter, name='A')
    b = sk.point(1.0 * meter, 0.0 * meter, name='B')
    line = sk.line(a, b, name='L')
    sk.constrain(sk.length(line) == 1.0 * meter)
    created = scale_entities(sk, [line], a, 2.0, copy=True)
    copy = created[0]
    copied = [
        expr for expr in sk.constraints
        if expr.kind == 'length' and expr.lhs is copy
    ]
    assert len(copied) == 1
    assert float(copied[0].value.to(meter).magnitude) == pytest.approx(2.0)
    assert math.hypot(
        copy.end.x - copy.start.x, copy.end.y - copy.start.y,
    ) == pytest.approx(2.0)
    seeds = [
        expr for expr in sk.constraints
        if expr.kind == 'length' and expr.lhs is line
    ]
    assert len(seeds) == 1
    assert float(seeds[0].value.to(meter).magnitude) == pytest.approx(1.0)


def test_copy_names_are_deterministic():
    def names():
        sk = _sketch()
        a = sk.point(0.0 * meter, 0.0 * meter, name='A')
        b = sk.point(1.0 * meter, 0.0 * meter, name='B')
        line = sk.line(a, b, name='L')
        created = move_entities(
            sk, [line], 2.0 * meter, 0.0 * meter, copy=True,
        )
        copy = created[0]
        return (copy.name, copy.start.name, copy.end.name)

    assert names() == names()
