"""#3671 option B: 3D arc angle locks that cannot hold are reported.

The 3D solver has no rows for arc angles. A start or sweep lock that
differs from the drawn arc, or two locks of one kind that differ, used
to read fully defined while the arc stayed put. Andrew (2026-11-30
12:28 CT, "Yes all recs"): warn and stop counting them as fully
defined; no geometry moves and nothing new raises. A lock that is not
an angle (5*mm, a string) is the same: warn, not fully defined, never
raise (#4651 A3).
"""
from __future__ import annotations

import math

from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.solver import ConstraintSystemStatus
from kenforma.solver.solver3d import (
    ARC_LOCK_CONFLICT, ARC_LOCK_MISMATCH, ARC_LOCK_UNREADABLE,
    arc_lock_problems, entity_dof_3d,
)
from kenforma.units import UnitSystem, degree, mm, radian


def _sketch():
    part = Part(
        name='p', units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(), registry=ColorRegistry())
    sk3 = part.sketch_3d(name='Path3D')
    c = sk3.point((0 * mm, 0 * mm, 0 * mm), name='C')
    sk3.constrain(sk3.fixed(c))
    arc = sk3.arc(c, 5 * mm, 0 * degree, 90 * degree, name='Arc')
    return sk3, arc


def _path_sketch():
    """Line path plus an arc, so path_points_si returns on main."""
    sk3, arc = _sketch()
    b = sk3.point((10 * mm, 0 * mm, 0 * mm), name='B')
    sk3.line(start=sk3.get_entity('C'), end=b, name='L')
    sk3.constrain(sk3.fixed(b))
    return sk3, arc


def _xy(arc):
    return (round(float(arc.start.x), 12), round(float(arc.start.y), 12),
            round(float(arc.end.x), 12), round(float(arc.end.y), 12))


def _coords(sk3, arc):
    points = tuple((name, pt.xyz) for name, pt in sk3._points.items())
    return points, (
        float(arc.start.x), float(arc.start.y),
        float(arc.end.x), float(arc.end.y),
    )


def test_matching_locks_stay_fully_defined():
    sk3, arc = _sketch()
    sk3.constrain(sk3.start_angle(arc) == 0 * degree,
                  sk3.sweep_angle(arc) == 90 * degree)
    result = sk3.solve()
    assert result.fully_defined is True
    assert result.warnings == []
    assert arc_lock_problems(sk3) == []


def test_start_lock_one_turn_away_still_matches():
    sk3, arc = _sketch()
    sk3.constrain(sk3.start_angle(arc) == 360 * degree,
                  sk3.sweep_angle(arc) == 90 * degree)
    assert sk3.solve().fully_defined is True


def test_mismatched_start_lock_warns_and_is_not_fully_defined():
    sk3, arc = _sketch()
    sk3.constrain(sk3.start_angle(arc) == 45 * degree,
                  sk3.sweep_angle(arc) == 90 * degree)
    before = _xy(arc)
    result = sk3.solve()
    assert result.converged is True
    assert result.fully_defined is False
    assert result.warnings == [ARC_LOCK_MISMATCH.format(
        arc='Arc', kind='start angle', lock=45.0, drawn=0.0)]
    assert _xy(arc) == before
    report = entity_dof_3d(sk3)
    assert report.by_id[arc.id].state is ConstraintSystemStatus.UNKNOWN


def test_mismatched_sweep_lock_warns():
    sk3, arc = _sketch()
    sk3.constrain(sk3.start_angle(arc) == 0 * degree,
                  sk3.sweep_angle(arc) == 120 * degree)
    result = sk3.solve()
    assert result.fully_defined is False
    assert result.warnings == [ARC_LOCK_MISMATCH.format(
        arc='Arc', kind='sweep', lock=120.0, drawn=90.0)]


def test_conflicting_locks_warn_and_are_not_fully_defined():
    sk3, arc = _sketch()
    sk3.constrain(sk3.start_angle(arc) == 0 * degree,
                  sk3.start_angle(arc) == 10 * degree,
                  sk3.sweep_angle(arc) == 90 * degree)
    result = sk3.solve()
    assert result.converged is True
    assert result.fully_defined is False
    assert result.warnings == [ARC_LOCK_CONFLICT.format(
        arc='Arc', kind='start angle', values='0 deg, 10 deg', drawn=0.0)]


def test_message_literals():
    assert ARC_LOCK_MISMATCH.format(
        arc='A1', kind='start angle', lock=45.0, drawn=0.0) == (
        "3D arc 'A1': the start angle lock is 45 deg but the arc is drawn "
        "at 0 deg. The 3D solver does not move arcs yet, so the arc stays "
        "as drawn and the sketch is not fully defined. Pass an angle "
        "Quantity (e.g. 45 * degree) that matches the drawn arc, or drop "
        "the lock.")
    assert ARC_LOCK_CONFLICT.format(
        arc='A1', kind='sweep', values='90 deg, 80 deg', drawn=90.0) == (
        "3D arc 'A1': sweep has conflicting locks (90 deg, 80 deg). The arc "
        "stays as drawn at 90 deg and the sketch is not fully defined. "
        "Pass an angle Quantity (e.g. 45 * degree) that matches the drawn "
        "arc, or drop the lock.")
    assert ARC_LOCK_UNREADABLE.format(arc='A1', kind='start angle') == (
        "3D arc 'A1': the start angle lock is not an angle. The 3D solver "
        "does not move arcs yet, so the arc stays as drawn and the sketch "
        "is not fully defined. Pass an angle Quantity (e.g. 45 * degree) "
        "that matches the drawn arc, or drop the lock.")


def test_reference_angle_is_measured_not_a_lock():
    from kenforma.sketch._base import ConstraintExpr
    sk3, arc = _sketch()
    sk3.constrain(sk3.start_angle(arc) == 0 * degree,
                  sk3.sweep_angle(arc) == 90 * degree)
    driven = sk3.start_angle(arc) == 45 * degree
    sk3._constraints.append(ConstraintExpr(
        kind=driven.kind, lhs=driven.lhs, rhs=driven.rhs, value=driven.value,
        params={**dict(driven.params or {}), 'reference': True}))
    assert sk3._constraints[-1].is_reference is True
    assert arc_lock_problems(sk3) == []
    assert sk3.solve().warnings == []


def _unreadable_lock_pins(sk3, arc, add_lock, warning):
    """solve / entity_dof / path_points_si return; geometry matches main."""
    sk3.constrain(sk3.sweep_angle(arc) == 90 * degree)
    before = _coords(sk3, arc)
    baseline = sk3.path_points_si()
    add_lock()
    result = sk3.solve()
    report = sk3.entity_dof()
    points = sk3.path_points_si()
    assert result.converged is True
    assert result.fully_defined is False
    assert result.warnings == [warning]
    assert report.by_id[arc.id].state is ConstraintSystemStatus.UNKNOWN
    assert points == baseline
    assert _coords(sk3, arc) == before


def test_length_lock_warns_and_does_not_raise():
    sk3, arc = _path_sketch()
    _unreadable_lock_pins(
        sk3, arc,
        lambda: sk3.constrain(sk3.start_angle(arc) == 5 * mm),
        ARC_LOCK_UNREADABLE.format(arc='Arc', kind='start angle'))


def test_string_lock_warns_and_does_not_raise():
    sk3, arc = _path_sketch()
    _unreadable_lock_pins(
        sk3, arc,
        lambda: sk3.constrain(sk3.start_angle(arc) == 'not-an-angle'),
        ARC_LOCK_UNREADABLE.format(arc='Arc', kind='start angle'))


def test_start_lock_at_tolerance_still_matches():
    sk3, arc = _sketch()
    # 5e-10 rad is inside 1e-9 after the start-angle wrap; 1e-9 itself
    # is not, because (δ + π) % 2π − π inflates a 1e-9 gap past the cut.
    sk3.constrain(sk3.start_angle(arc) == 5e-10 * radian,
                  sk3.sweep_angle(arc) == 90 * degree)
    result = sk3.solve()
    assert result.fully_defined is True
    assert result.warnings == []


def test_start_lock_just_over_tolerance_warns():
    sk3, arc = _sketch()
    sk3.constrain(sk3.start_angle(arc) == 2e-9 * radian,
                  sk3.sweep_angle(arc) == 90 * degree)
    result = sk3.solve()
    assert result.fully_defined is False
    assert result.warnings == [ARC_LOCK_MISMATCH.format(
        arc='Arc', kind='start angle', lock=float(math.degrees(2e-9)),
        drawn=0.0)]


def test_full_turn_sweep_lock_matches():
    part = Part(
        name='p', units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(), registry=ColorRegistry())
    sk3 = part.sketch_3d(name='Path3D')
    c = sk3.point((0 * mm, 0 * mm, 0 * mm), name='C')
    sk3.constrain(sk3.fixed(c))
    arc = sk3.arc(c, 5 * mm, 0 * degree, 360 * degree, name='Arc')
    sk3.constrain(sk3.start_angle(arc) == 0 * degree,
                  sk3.sweep_angle(arc) == 360 * degree)
    result = sk3.solve()
    assert result.fully_defined is True
    assert result.warnings == []


def test_zero_sweep_lock_does_not_match_full_turn():
    part = Part(
        name='p', units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(), registry=ColorRegistry())
    sk3 = part.sketch_3d(name='Path3D')
    c = sk3.point((0 * mm, 0 * mm, 0 * mm), name='C')
    sk3.constrain(sk3.fixed(c))
    arc = sk3.arc(c, 5 * mm, 0 * degree, 360 * degree, name='Arc')
    sk3.constrain(sk3.start_angle(arc) == 0 * degree,
                  sk3.sweep_angle(arc) == 0 * degree)
    result = sk3.solve()
    assert result.fully_defined is False
    assert result.warnings == [ARC_LOCK_MISMATCH.format(
        arc='Arc', kind='sweep', lock=0.0, drawn=360.0)]


def test_two_arcs_mismatch_is_per_arc():
    sk3, arc = _sketch()
    other = sk3.arc(
        sk3.get_entity('C'), 5 * mm, 0 * degree, 90 * degree, name='Other')
    sk3.constrain(
        sk3.start_angle(arc) == 0 * degree,
        sk3.sweep_angle(arc) == 90 * degree,
        sk3.start_angle(other) == 45 * degree,
        sk3.sweep_angle(other) == 90 * degree,
    )
    result = sk3.solve()
    assert result.fully_defined is False
    assert result.warnings == [ARC_LOCK_MISMATCH.format(
        arc='Other', kind='start angle', lock=45.0, drawn=0.0)]
    report = entity_dof_3d(sk3)
    assert arc.id not in report.by_id
    assert report.by_id[other.id].state is ConstraintSystemStatus.UNKNOWN
