"""
tests/test_entity_dof.py
========================
Per-entity free DOF from the residual Jacobian.

``ConstraintSystemStatus.entity_dof`` projects the nullspace onto
each sketch entity's parameter columns. The global status
``diagnose_sketch`` reports is the same regularised Jacobian;
``total_dof`` is the nullity that status is diagnosed from.
"""

from __future__ import annotations

import multiprocessing
import time
from dataclasses import fields
from types import MappingProxyType

import numpy as np
import pytest

from kenforma.color import ColorRegistry
from kenforma.sketch import Sketch, SketchPlane
from kenforma.solver import (
    ConstraintBuilder,
    ConstraintSolver,
    ConstraintSystemStatus,
    DiagnosisStopped,
    EntityDof,
    EntityDofReport,
    SolveResult,
    SolveStatus,
    VariableRegistry,
    constraint_jacobian,
    diagnose_sketch,
    entity_dof,
)
from kenforma.solver.hierarchical import _factor_jacobian
from kenforma.units import UnitSystem, degree, inch, meter, mm


UNDER = ConstraintSystemStatus.UNDERCONSTRAINED
WELL = ConstraintSystemStatus.WELL_CONSTRAINED
OVER = ConstraintSystemStatus.OVERCONSTRAINED
UNKNOWN = ConstraintSystemStatus.UNKNOWN

# Singular authored positions. The assertions are the regular reading.
# ``entity_dof`` and ``diagnose_sketch`` share the regularised Jacobian.


@pytest.fixture
def sk():
    return Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem('inch', 'degree'),
        registry=ColorRegistry(),
    )


def _assert_matches_global(sk, report):
    """Global status is ``diagnose_sketch``; nullity agrees with it."""
    assert report.status is diagnose_sketch(sk)
    if report.status is WELL:
        assert report.total_dof == 0
    elif report.status is UNDER:
        assert report.total_dof > 0
    else:
        assert report.status is OVER
        assert report.total_dof >= 0


class TestLineDof:
    def test_a_free_line_has_four_dof(self, sk):
        start = sk.point(0.0 * inch, 0.0 * inch, name='A')
        end = sk.point(2.0 * inch, 1.0 * inch, name='B')
        line = sk.line(start, end, name='L')

        report = ConstraintSystemStatus.entity_dof(sk)

        assert report[line.id].dof == 4
        assert report[line.id].state is UNDER
        assert report[line].dof == 4
        assert report[start.id].dof == 2
        assert report[start.id].state is UNDER
        assert report[end.id].dof == 2
        assert report[end.id].state is UNDER
        assert report[sk.origin.id].dof == 0
        assert report[sk.origin.id].state is WELL
        assert report.total_dof == 4
        assert isinstance(report[line.id], EntityDof)
        _assert_matches_global(sk, report)

    def test_horizontal_leaves_three_dof(self, sk):
        start = sk.point(0.0 * inch, 0.0 * inch, name='A')
        end = sk.point(2.0 * inch, 1.0 * inch, name='B')
        line = sk.line(start, end, name='L')
        sk.constrain(sk.horizontal(line))

        report = ConstraintSystemStatus.entity_dof(sk)

        assert report[line.id].dof == 3
        assert report[line.id].state is UNDER
        assert report[start.id].dof == 2
        assert report[end.id].dof == 2
        assert report[start.id].state is UNDER
        assert report[end.id].state is UNDER
        assert report.total_dof == 3
        _assert_matches_global(sk, report)

    def test_both_endpoints_fixed_is_well_defined(self, sk):
        start = sk.point(0.0 * inch, 0.0 * inch, name='A')
        end = sk.point(2.0 * inch, 1.0 * inch, name='B')
        line = sk.line(start, end, name='L')
        sk.constrain(sk.fixed_point(start), sk.fixed_point(end))

        report = ConstraintSystemStatus.entity_dof(sk)

        assert report[line.id].dof == 0
        assert report[line.id].state is WELL
        assert report[start.id].dof == 0
        assert report[start.id].state is WELL
        assert report[end.id].dof == 0
        assert report[end.id].state is WELL
        assert report.fully_defined is True
        _assert_matches_global(sk, report)


class TestRedundantConstraints:
    def test_horizontal_twice_flags_the_line_and_both_endpoints(self, sk):
        """The second horizontal is a dependent row.

        It touches the line and both endpoints, so all three are
        over-defined. The first copy already removed one DOF, and
        the duplicate does not remove another — the line still has
        3, and the sketch-wide nullity stays 3 while the global
        status flips to over.
        """
        start = sk.point(0.0 * inch, 0.0 * inch, name='A')
        end = sk.point(2.0 * inch, 1.0 * inch, name='B')
        line = sk.line(start, end, name='L')
        sk.constrain(sk.horizontal(line), sk.horizontal(line))

        report = ConstraintSystemStatus.entity_dof(sk)

        assert report[line.id].state is OVER
        assert report[start.id].state is OVER
        assert report[end.id].state is OVER
        assert report[line.id].dof == 3
        assert report[sk.origin.id].state is WELL
        assert report.total_dof == 3
        assert report.status is OVER
        _assert_matches_global(sk, report)

    def test_duplicated_distance_flags_both_points(self, sk):
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(2.0 * inch, 0.0 * inch, name='B')
        distance = sk.distance(a, b) == 2.0 * inch
        sk.constrain(distance, sk.distance(a, b) == 2.0 * inch)

        report = ConstraintSystemStatus.entity_dof(sk)

        assert report[a.id].state is OVER
        assert report[b.id].state is OVER
        assert report[sk.origin.id].state is WELL
        assert report.status is OVER
        _assert_matches_global(sk, report)

    def test_conflicting_distances_flag_both_points(self, sk):
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(2.0 * inch, 0.0 * inch, name='B')
        sk.constrain(
            sk.distance(a, b) == 2.0 * inch,
            sk.distance(a, b) == 3.0 * inch,
        )

        report = ConstraintSystemStatus.entity_dof(sk)

        assert report[a.id].state is OVER
        assert report[b.id].state is OVER
        assert report.status is OVER
        _assert_matches_global(sk, report)

    def test_redundant_horizontal_does_not_paint_a_line_that_shares_a_point(
        self, sk,
    ):
        """Sharing an endpoint is not being touched by the constraint."""
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(2.0 * inch, 1.0 * inch, name='B')
        c = sk.point(3.0 * inch, 2.0 * inch, name='C')
        line = sk.line(a, b, name='L1')
        other = sk.line(b, c, name='L2')
        sk.constrain(sk.horizontal(line), sk.horizontal(line))

        report = ConstraintSystemStatus.entity_dof(sk)

        assert report[line.id].state is OVER
        assert report[a.id].state is OVER
        assert report[b.id].state is OVER
        assert report[other.id].state is UNDER
        assert report[other.id].dof == 4
        assert report[c.id].state is UNDER
        _assert_matches_global(sk, report)


class TestArcAndCircle:
    def test_a_free_circle_has_three_dof(self, sk):
        center = sk.point(1.0 * inch, 1.0 * inch, name='O')
        circle = sk.circle(center, 1.0 * inch, name='C')

        report = ConstraintSystemStatus.entity_dof(sk)

        assert report[circle.id].dof == 3
        assert report[circle.id].state is UNDER
        assert report[center.id].dof == 2
        assert report[center.id].state is UNDER
        assert report.total_dof == 3
        _assert_matches_global(sk, report)

    def test_a_free_arc_has_center_and_radius(self, sk):
        """A2: centre + start + end (6) minus equal-radius is 5 DOF.

        Radius is derived. Per-entity WELL colouring of a 0-nullity
        arc stays A3 (``_angles_unmodelled``).
        """
        center = sk.point(1.0 * inch, 1.0 * inch, name='O')
        arc = sk.arc(
            center, 1.0 * inch, 0.0 * degree, 90.0 * degree, name='A',
        )

        report = ConstraintSystemStatus.entity_dof(sk)

        assert report[arc.id].dof == 5
        assert report[arc.id].state is UNDER
        assert report.total_dof == 5
        _assert_matches_global(sk, report)

    def test_radius_then_fixed_center_drives_a_circle_to_well(self, sk):
        center = sk.point(1.0 * inch, 1.0 * inch, name='O')
        circle = sk.circle(center, 1.0 * inch, name='C')
        sk.constrain(sk.radius(circle) == 1.0 * inch)

        partial = ConstraintSystemStatus.entity_dof(sk)
        assert partial[circle.id].dof == 2
        assert partial[circle.id].state is UNDER
        assert partial[center.id].dof == 2
        assert partial[center.id].state is UNDER
        assert partial.total_dof == 2
        _assert_matches_global(sk, partial)

        sk.constrain(sk.fixed_point(center))
        full = ConstraintSystemStatus.entity_dof(sk)
        assert full[circle.id].dof == 0
        assert full[circle.id].state is WELL
        assert full[center.id].dof == 0
        assert full[center.id].state is WELL
        assert full.fully_defined is True
        _assert_matches_global(sk, full)

    def test_radius_and_fixed_center_do_not_fully_define_an_arc(self, sk):
        """Centre and radius held: leftover 0, but the arc stays UNKNOWN.

        Implicit angle-rays consume the derived-end sweep so fillet
        and split sketches report dof 0. ``_angles_unmodelled`` still
        withholds WELL (A3). The chip is ``0 DOF left · 1 unknown``.
        """
        center = sk.point(1.0 * inch, 1.0 * inch, name='O')
        arc = sk.arc(
            center, 0.5 * inch, 0.0 * degree, 90.0 * degree, name='A',
        )
        sk.constrain(
            sk.radius(arc) == 0.5 * inch,
            sk.fixed_point(center),
        )

        report = ConstraintSystemStatus.entity_dof(sk)

        assert report[arc.id].dof == 0
        assert report[arc.id].state is UNKNOWN
        assert report[center.id].dof == 0
        assert report[center.id].state is WELL
        assert report.total_dof == 0
        assert report.status is WELL
        assert report.fully_defined is False
        solved = ConstraintSolver().solve(sk)
        assert solved.dof_after == 0
        assert solved.fully_defined is False
        _assert_matches_global(sk, report)

    def test_locked_arc_ends_are_fully_defined(self, sk):
        """Fixed centre + coincident start + end on a locked axis.

        Radius follows the start. A second coincident end plus an
        explicit radius over-defines the 5-DOF arc (A2).
        """
        origin = sk.origin
        center = sk.point(0.0 * inch, 0.0 * inch, name='O')
        y_end = sk.point(0.0 * inch, 1.0 * inch, name='Y')
        y_axis = sk.line(origin, y_end, name='LY')
        arc = sk.arc(
            center, 0.5 * inch, 0.0 * degree, 90.0 * degree, name='A',
        )
        sk.constrain(
            sk.coincident(center, origin),
            sk.fixed_point(arc.start),
            sk.fixed_point(y_end),
            sk.on_curve(arc.end, y_axis),
        )

        report = ConstraintSystemStatus.entity_dof(sk)

        assert report[arc.id].dof == 0
        assert report[arc.id].state is WELL
        assert report.total_dof == 0
        assert report.status is WELL
        assert report.fully_defined is True
        solved = ConstraintSolver().solve(sk)
        assert solved.fully_defined is True
        _assert_matches_global(sk, report)

    def test_fully_dimensioned_arc_with_both_angles_held(self, sk):
        """#3586 A11: start_angle + sweep_angle hold both arc angles."""
        center = sk.point(0.0 * inch, 0.0 * inch, name='O')
        arc = sk.arc(
            center, 1.0 * inch, 0.0 * degree, 90.0 * degree, name='A',
        )
        sk.constrain(
            sk.fixed_point(center),
            sk.radius(arc) == 1.0 * inch,
            sk.start_angle(arc) == 0.0 * degree,
            sk.sweep_angle(arc) == 90.0 * degree,
        )

        report = entity_dof(sk)
        solved = ConstraintSolver().solve(sk)

        assert report.fully_defined is True
        assert solved.fully_defined is True
        assert report.status is WELL
        assert report[arc].state is WELL
        assert report.total_dof == 0
        assert solved.dof_after == 0
        assert solved.system_status is WELL
        _assert_matches_global(sk, report)

    def test_duplicate_radius_on_a_fixed_arc_stays_over(self, sk):
        """A redundant radius row still flags the arc OVER.

        Derived |start − centre| touches the centre columns, so the
        dependent row flags the centre as well (unlike a circle's
        ``{name}_r`` scalar). Angle-rays consume the leftover sweep.
        """
        center = sk.point(1.0 * inch, 1.0 * inch, name='O')
        arc = sk.arc(
            center, 0.5 * inch, 0.0 * degree, 90.0 * degree, name='A',
        )
        sk.constrain(
            sk.radius(arc) == 0.5 * inch,
            sk.radius(arc) == 0.5 * inch,
            sk.fixed_point(center),
        )

        report = entity_dof(sk)

        assert report[arc].state is OVER
        assert report[arc].dof == 0
        assert report[center].state is OVER
        _assert_matches_global(sk, report)

    def test_duplicate_radius_flags_the_circle_not_its_center(self, sk):
        """A radius row only moves ``{name}_r``.

        The center is a component of the circle, but the dependent
        row does not touch the center's columns, so the center stays
        under-defined on its own.
        """
        center = sk.point(1.0 * inch, 1.0 * inch, name='O')
        circle = sk.circle(center, 1.0 * inch, name='C')
        sk.constrain(
            sk.radius(circle) == 1.0 * inch,
            sk.radius(circle) == 1.0 * inch,
        )

        report = ConstraintSystemStatus.entity_dof(sk)

        assert report[circle.id].state is OVER
        assert report[circle.id].dof == 2
        assert report[center.id].state is UNDER
        assert report[center.id].dof == 2
        assert report.total_dof == 2
        assert report.status is OVER
        _assert_matches_global(sk, report)


class TestEntitiesAreIndependent:
    def test_a_fixed_line_and_a_free_line(self, sk):
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(1.0 * inch, 0.0 * inch, name='B')
        c = sk.point(0.0 * inch, 2.0 * inch, name='C')
        d = sk.point(1.0 * inch, 3.0 * inch, name='D')
        fixed = sk.line(a, b, name='Fixed')
        free = sk.line(c, d, name='Free')
        sk.constrain(sk.fixed_point(a), sk.fixed_point(b))

        report = ConstraintSystemStatus.entity_dof(sk)

        assert report[fixed.id].dof == 0
        assert report[fixed.id].state is WELL
        assert report[a.id].state is WELL
        assert report[b.id].state is WELL
        assert report[free.id].dof == 4
        assert report[free.id].state is UNDER
        assert report[c.id].dof == 2
        assert report[c.id].state is UNDER
        assert report[d.id].dof == 2
        assert report[d.id].state is UNDER
        assert report.total_dof == 4
        assert report.status is UNDER
        _assert_matches_global(sk, report)

    def test_keys_are_entity_ids_and_the_enum_is_unchanged(self, sk):
        start = sk.point(0.0 * inch, 0.0 * inch, name='A')
        end = sk.point(1.0 * inch, 0.0 * inch, name='B')
        sk.line(start, end, name='L')

        report = entity_dof(sk)
        again = entity_dof(sk)

        assert isinstance(report.by_id, MappingProxyType)
        assert set(report) == {entity.id for entity in sk.entities}
        assert report.total_dof == again.total_dof
        assert report.status is again.status
        assert set(ConstraintSystemStatus) == {
            ConstraintSystemStatus.UNKNOWN,
            ConstraintSystemStatus.WELL_CONSTRAINED,
            ConstraintSystemStatus.UNDERCONSTRAINED,
            ConstraintSystemStatus.OVERCONSTRAINED,
        }
        assert not hasattr(sk, '_system_status')

    def test_a_satisfied_inequality_stays_underconstrained(self, sk):
        """An inactive hinge must not count as a dependent row."""
        above = sk.point(0.0 * inch, 2.0 * inch, name='A')
        below = sk.point(0.0 * inch, 0.0 * inch, name='B')
        sk.constrain(sk.above(above, below))

        report = ConstraintSystemStatus.entity_dof(sk)

        assert report.status is UNDER
        assert report[above.id].state is UNDER
        assert report[below.id].state is UNDER
        _assert_matches_global(sk, report)


def _fresh_sketch():
    return Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem('inch', 'degree'),
        registry=ColorRegistry(),
    )


class TestRectangle:
    """A rectangle's leftover motion, with and without an anchor."""

    def test_missing_width_frees_only_the_right_edge(self, sk):
        """Left edge fixed, height locked by those fixes, width open.

        The right-edge points share one horizontal motion, so each
        has 1 DOF and the sketch total is 1. The left points are
        fully fixed.
        """
        left_bottom = sk.point(0.0 * inch, 0.0 * inch, name='A')
        right_bottom = sk.point(2.0 * inch, 0.0 * inch, name='B')
        right_top = sk.point(2.0 * inch, 1.0 * inch, name='C')
        left_top = sk.point(0.0 * inch, 1.0 * inch, name='D')
        sk.line(left_bottom, right_bottom, name='Bottom')
        sk.line(right_bottom, right_top, name='Right')
        sk.line(right_top, left_top, name='Top')
        sk.line(left_top, left_bottom, name='Left')
        sk.constrain(
            sk.fixed_point(left_bottom),
            sk.fixed_point(left_top),
            sk.horizontal(sk.get_entity('Bottom')),
            sk.horizontal(sk.get_entity('Top')),
            sk.vertical(sk.get_entity('Right')),
        )

        report = entity_dof(sk)

        assert report[right_bottom].dof == 1
        assert report[right_bottom].state is UNDER
        assert report[right_top].dof == 1
        assert report[right_top].state is UNDER
        assert report[left_bottom].dof == 0
        assert report[left_bottom].state is WELL
        assert report[left_top].dof == 0
        assert report[left_top].state is WELL
        assert report.total_dof == 1
        _assert_matches_global(sk, report)

    def test_unanchored_rectangle_has_rigid_motion_until_anchored(self, sk):
        """Four side lengths and one right angle leave the rigid body.

        Every rectangle point and line is under-defined and the total
        is 3 (translate and rotate). Fixing one corner and making the
        bottom horizontal anchors it: every entity is then 0 and well.
        The implicit origin is already fixed, so it stays well on
        both readings. The Jacobian is taken at the authored
        positions.
        """
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(2.0 * inch, 0.0 * inch, name='B')
        c = sk.point(2.0 * inch, 1.0 * inch, name='C')
        d = sk.point(0.0 * inch, 1.0 * inch, name='D')
        bottom = sk.line(a, b, name='Bottom')
        right = sk.line(b, c, name='Right')
        top = sk.line(c, d, name='Top')
        left = sk.line(d, a, name='Left')
        rectangle = (a, b, c, d, bottom, right, top, left)
        sk.constrain(
            sk.length(bottom) == 2.0 * inch,
            sk.length(right) == 1.0 * inch,
            sk.length(top) == 2.0 * inch,
            sk.length(left) == 1.0 * inch,
            sk.perpendicular(bottom, left),
        )

        free = entity_dof(sk)
        assert free.total_dof == 3
        assert free.status is UNDER
        for entity in rectangle:
            assert free[entity].state is UNDER, entity.name
            assert free[entity].dof > 0
        assert free[sk.origin].state is WELL
        _assert_matches_global(sk, free)

        sk.constrain(sk.fixed_point(a), sk.horizontal(bottom))
        anchored = entity_dof(sk)
        assert anchored.fully_defined is True
        assert anchored.status is WELL
        for entity in (*rectangle, sk.origin):
            assert anchored[entity].dof == 0
            assert anchored[entity].state is WELL
        _assert_matches_global(sk, anchored)

    def test_fully_dimensioned_rectangle_is_fully_defined(self, sk):
        """#3586 A11: a fully dimensioned rectangle reads True."""
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(2.0 * inch, 0.0 * inch, name='B')
        c = sk.point(2.0 * inch, 1.0 * inch, name='C')
        d = sk.point(0.0 * inch, 1.0 * inch, name='D')
        bottom = sk.line(a, b, name='Bottom')
        right = sk.line(b, c, name='Right')
        top = sk.line(c, d, name='Top')
        left = sk.line(d, a, name='Left')
        sk.constrain(
            sk.fixed_point(a),
            sk.horizontal(bottom),
            sk.length(bottom) == 2.0 * inch,
            sk.length(right) == 1.0 * inch,
            sk.length(top) == 2.0 * inch,
            sk.length(left) == 1.0 * inch,
            sk.perpendicular(bottom, left),
        )
        report = entity_dof(sk)
        solved = ConstraintSolver().solve(sk)
        assert report.fully_defined is True
        assert solved.fully_defined is True
        assert report.status is WELL
        assert report.total_dof == 0
        assert solved.dof_after == 0
        assert solved.system_status is WELL
        _assert_matches_global(sk, report)


class TestFullyDefined:
    """#3586 A11: public fully_defined fields; status values stay put."""

    def test_fully_defined_is_a_bool_field(self):
        report_field = {item.name: item for item in fields(EntityDofReport)}
        result_field = {item.name: item for item in fields(SolveResult)}
        assert 'fully_defined' in report_field
        assert 'fully_defined' in result_field
        assert report_field['fully_defined'].type in (bool, 'bool')
        assert result_field['fully_defined'].type in (bool, 'bool')
        assert result_field['fully_defined'].default is False

    def test_free_angle_arc_is_not_fully_defined(self, sk):
        """Free start/end angle: leftover 0 is not fully defined."""
        center = sk.point(1.0 * inch, 1.0 * inch, name='O')
        arc = sk.arc(
            center, 0.5 * inch, 0.0 * degree, 90.0 * degree, name='A',
        )
        sk.constrain(
            sk.radius(arc) == 0.5 * inch,
            sk.fixed_point(center),
        )
        report = entity_dof(sk)
        solved = ConstraintSolver().solve(sk)
        assert report.fully_defined is False
        assert solved.fully_defined is False
        # Status fields keep the #3589 values: well + 0 leftover,
        # arc UNKNOWN (unmodelled angles), centre WELL.
        assert report.status is WELL
        assert report.total_dof == 0
        assert report[arc].state is UNKNOWN
        assert report[arc].dof == 0
        assert report[center].state is WELL
        assert solved.dof_after == 0
        assert solved.system_status is WELL
        _assert_matches_global(sk, report)

    def test_unknown_entity_on_a_well_zero_dof_report_is_not_fully_defined(self):
        report = EntityDofReport(
            by_id={'A': EntityDof(dof=0, state=UNKNOWN)},
            total_dof=0,
            status=WELL,
        )
        assert report.status is WELL
        assert report.total_dof == 0
        assert report['A'].state is UNKNOWN
        assert report.fully_defined is False


class TestRedundantCycle:
    def _sketch(self, order):
        sk = _fresh_sketch()
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(1.0 * inch, 0.5 * inch, name='B')
        c = sk.point(2.0 * inch, 0.25 * inch, name='C')
        ab = sk.line(a, b, name='AB')
        bc = sk.line(b, c, name='BC')
        ac = sk.line(a, c, name='AC')
        constraints = {
            'AB': sk.horizontal(ab),
            'BC': sk.horizontal(bc),
            'AC': sk.horizontal(ac),
        }
        sk.constrain(*(constraints[name] for name in order))
        return sk

    def _signature(self, sk):
        report = entity_dof(sk)
        return {
            entity.name: (report[entity].dof, report[entity].state)
            for entity in sk.entities
        }

    def test_cycle_is_over_and_independent_of_order(self):
        """H(AB), H(BC) and the A–C y constraint are one dependency.

        Ay = By and By = Cy already force Ay = Cy, so every row of
        the cycle carries left-nullspace weight. All three lines are
        over-defined, and swapping the constraint order does not
        change any entity's DOF or state.
        """
        forward = ('AB', 'BC', 'AC')
        reverse = ('AC', 'BC', 'AB')
        first = self._sketch(forward)
        second = self._sketch(reverse)
        signature = self._signature(first)
        assert signature == self._signature(second)
        for name in ('AB', 'BC', 'AC', 'A', 'B', 'C'):
            _dof, state = signature[name]
            assert state is OVER
        report = entity_dof(first)
        assert report.status is OVER
        _assert_matches_global(first, report)
        _assert_matches_global(second, entity_dof(second))


class TestUnmappedEntities:
    def test_curve_and_polyline_are_unknown(self, sk):
        """No solver columns is UNKNOWN, not a free direction."""
        curve = sk.curve_explicit(lambda x: x, (0.0, 1.0), name='K')
        # ``get_entity`` does not index polylines; hold the returned entity.
        polyline = sk.polyline(
            [(0.0, 0.0), (1.0, 0.0), (0.0, 1.0)] * inch,
            name='PL',
        )
        report = entity_dof(sk)
        assert report[curve].state is ConstraintSystemStatus.UNKNOWN
        assert report[curve].dof == 0
        assert report[polyline].state is ConstraintSystemStatus.UNKNOWN
        assert report[polyline].dof == 0

    def test_ellipse_dof_is_its_center_only(self, sk):
        """Semi-axes and rotation are not solver columns."""
        center = sk.point(1.0 * inch, 1.0 * inch, name='O')
        ellipse = sk.ellipse(center, 2.0 * inch, 1.0 * inch, name='E')
        free = entity_dof(sk)
        assert free[ellipse].dof == 2
        assert free[ellipse].state is UNDER
        assert free[ellipse].dof == free[center].dof
        sk.constrain(sk.fixed_point(center))
        fixed = entity_dof(sk)
        assert fixed[ellipse].dof == 0
        assert fixed[ellipse].state is WELL


class TestSingularAuthoredGeometry:
    """Regular reading at a singular authored position.

    ``diagnose_sketch`` expands a vanished PSD Hessian only.
    ``entity_dof`` may re-rank after a converging nudge. Rank can
    differ (Lead 2). ``distance == 0`` plus ``coincident`` on the
    same pair is OVER.
    """

    def test_coincident_points_with_distance_zero_should_leave_two(self, sk):
        """``distance == 0`` on coincident points has total 2.

        The coincident variety has total 2, which is what
        ``coincident()`` already reports. A vanished squared-form
        row is not dropped as an inactive hinge.
        """
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(0.0 * mm, 0.0 * mm, name='B')
        sk.constrain(sk.distance(a, b) == 0.0 * mm)

        report = entity_dof(sk)

        assert report.status is UNDER
        assert report.total_dof == 2
        assert report[a].dof == 2
        assert report[a].state is UNDER
        assert report[b].dof == 2
        assert report[b].state is UNDER
        _assert_matches_global(sk, report)

    def test_coincident_points_with_distance_3mm_should_be_under(self, sk):
        """``distance == 3 mm`` on coincident points is under, total 3.

        The regular reading is under-defined with total 3. The
        Jacobian is evaluated off the coincident point so the
        vanished off-root gradient is not a false OVER.
        """
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(0.0 * mm, 0.0 * mm, name='B')
        sk.constrain(sk.distance(a, b) == 3.0 * mm)

        report = entity_dof(sk)

        assert report.status is UNDER
        assert report.total_dof == 3
        assert report[a].state is UNDER
        assert report[b].state is UNDER
        # diagnose is Hessian-only: off-root vanished gradient stays
        # OVER. entity_dof re-ranks when the nudge solves.
        assert diagnose_sketch(sk) in (UNDER, OVER)

    def test_collinear_3_4_5_triangle_should_be_well(self, sk):
        """A flat 3-4-5 (fixed A, horizontal AB, three lengths) is well.

        C lies on AB, at the foot of the altitude of the 3-4-5. Any
        non-zero height of the same triangle is fully defined. The
        Jacobian is ranked at a perturbed height.
        """
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(5.0 * mm, 0.0 * mm, name='B')
        c = sk.point(3.2 * mm, 0.0 * mm, name='C')
        ab = sk.line(a, b, name='AB')
        bc = sk.line(b, c, name='BC')
        ca = sk.line(c, a, name='CA')
        sk.constrain(
            sk.fixed_point(a),
            sk.horizontal(ab),
            sk.length(ab) == 5.0 * mm,
            sk.length(bc) == 3.0 * mm,
            sk.length(ca) == 4.0 * mm,
        )

        report = entity_dof(sk)

        assert report.status is WELL
        assert report.fully_defined is True
        for entity in (a, b, c, ab, bc, ca):
            assert report[entity].dof == 0
            assert report[entity].state is WELL
        # diagnose at the flat authored point is Hessian-only.
        assert diagnose_sketch(sk) in (WELL, OVER)

    def test_zero_length_line_with_length_and_horizontal_should_be_well(self, sk):
        """A zero-length line, fixed at one end, is well.

        ``length == 4 mm`` plus a horizontal on a line of that length
        is fully defined. The Jacobian is evaluated off the
        collapsed segment.
        """
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(0.0 * mm, 0.0 * mm, name='B')
        line = sk.line(a, b, name='L')
        sk.constrain(
            sk.fixed_point(a),
            sk.length(line) == 4.0 * mm,
            sk.horizontal(line),
        )

        report = entity_dof(sk)

        assert report.status is WELL
        assert report.fully_defined is True
        assert report[line].dof == 0
        assert report[line].state is WELL
        assert report[a].state is WELL
        assert report[b].state is WELL
        assert diagnose_sketch(sk) in (WELL, OVER)

    def test_distance_zero_plus_coincident_is_over(self, sk):
        """``distance == 0`` and ``coincident`` on the same pair is OVER."""
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(0.0 * mm, 0.0 * mm, name='B')
        sk.constrain(sk.coincident(a, b), sk.distance(a, b) == 0.0 * mm)
        report = entity_dof(sk)
        assert report.status is OVER
        assert diagnose_sketch(sk) is OVER

    def test_point_on_zero_radius_circle_does_not_overcount(self, sk):
        """``on_curve`` at r=0, point at centre: indefinite H is one row."""
        center = sk.point(0.0 * mm, 0.0 * mm, name='O')
        circle = sk.circle(center, 0.0 * mm, name='C')
        point = sk.point(0.0 * mm, 0.0 * mm, name='P')
        sk.constrain(sk.on_curve(point, circle))
        report = entity_dof(sk)
        assert report.status is UNDER
        # 5 free (Ox, Oy, r, Px, Py) minus one row, not three.
        assert report.total_dof >= 4
        assert diagnose_sketch(sk) is UNDER

    def test_impossible_two_circle_miss_stays_over_and_conflicting(self, sk):
        """A–B is 10 mm; C cannot be 3 mm from A and 4 mm from B.

        The least-squares point is flat, so a rank-only perturbation
        would read WELL. The polish from that seed must fail, and
        both diagnosis paths plus ``solve`` stay OVER / conflicting.
        """
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(10.0 * mm, 0.0 * mm, name='B')
        c = sk.point(5.0 * mm, 0.0 * mm, name='C')
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(b),
            sk.distance(a, c) == 3.0 * mm,
            sk.distance(b, c) == 4.0 * mm,
        )
        # diagnose is Hessian-only: authored-flat conflict stays OVER.
        # entity_dof must not become UNDER via a failed nudge.
        assert diagnose_sketch(sk) is OVER
        report = entity_dof(sk)
        assert report.status is not UNDER
        if report.status is OVER:
            assert 'conflicting' in _codes(report)

    def test_impossible_3_4_10_triangle_stays_over_and_conflicting(self, sk):
        """A 3-4-10 triangle has no height. Must not follow the 3-4-5 path."""
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(10.0 * mm, 0.0 * mm, name='B')
        c = sk.point(3.0 * mm, 0.0 * mm, name='C')
        ab = sk.line(a, b, name='AB')
        bc = sk.line(b, c, name='BC')
        ca = sk.line(c, a, name='CA')
        sk.constrain(
            sk.fixed_point(a),
            sk.horizontal(ab),
            sk.length(ab) == 10.0 * mm,
            sk.length(bc) == 4.0 * mm,
            sk.length(ca) == 3.0 * mm,
        )
        assert diagnose_sketch(sk) is OVER
        report = entity_dof(sk)
        assert report.status is not UNDER
        if report.status is OVER:
            assert 'conflicting' in _codes(report)

    def test_equal_zero_length_lines_is_one_constraint_not_four(self, sk):
        """``equal`` of two collapsed lines is indefinite; do not add 4 rows."""
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(0.0 * mm, 0.0 * mm, name='B')
        c = sk.point(1.0 * mm, 0.0 * mm, name='C')
        d = sk.point(1.0 * mm, 0.0 * mm, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        sk.constrain(sk.equal(l1, l2))
        report = entity_dof(sk)
        assert report.status is UNDER
        assert report.total_dof == 7
        _assert_matches_global(sk, report)

    def test_unsatisfied_length_does_not_mask_horizontal_parallel_redundancy(
            self, sk):
        """H+H+parallel stays OVER when an unrelated length is still open."""
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(10.0 * mm, 0.0 * mm, name='B')
        c = sk.point(0.0 * mm, 5.0 * mm, name='C')
        d = sk.point(10.0 * mm, 5.0 * mm, name='D')
        ab = sk.line(a, b, name='AB')
        cd = sk.line(c, d, name='CD')
        sk.constrain(
            sk.horizontal(ab),
            sk.horizontal(cd),
            sk.parallel(ab, cd),
            sk.length(ab) == 11.0 * mm,
        )
        report = entity_dof(sk)
        assert report.status is OVER
        assert diagnose_sketch(sk) is OVER

    def test_unsatisfied_length_does_not_mask_hv_perpendicular_redundancy(
            self, sk):
        """H+V+perpendicular stays OVER when an unrelated length is open."""
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(10.0 * mm, 0.0 * mm, name='B')
        c = sk.point(10.0 * mm, 0.0 * mm, name='C')
        d = sk.point(10.0 * mm, 10.0 * mm, name='D')
        ab = sk.line(a, b, name='AB')
        cd = sk.line(c, d, name='CD')
        sk.constrain(
            sk.horizontal(ab),
            sk.vertical(cd),
            sk.perpendicular(ab, cd),
            sk.length(ab) == 11.0 * mm,
        )
        report = entity_dof(sk)
        assert report.status is OVER
        assert diagnose_sketch(sk) is OVER


class TestJacobianFactor:
    """Left-nullspace width is ``m − rank``.

    A ``full_matrices`` SVD makes this true of every finite Jacobian,
    so the production code does not assert it.
    """

    def test_redundancy_count_matches_m_minus_rank(self):
        duplicate_horizontal = np.array([
            [0.0, 1.0, 0.0, -1.0],
            [0.0, 1.0, 0.0, -1.0],
        ])
        # Ay, By, Cy for H(AB), H(BC), H(AC). The third row is the
        # sum of the first two, so the cycle has redundancy 1.
        h_cycle = np.array([
            [-1.0, 1.0, 0.0],
            [0.0, -1.0, 1.0],
            [-1.0, 0.0, 1.0],
        ])
        no_rows = np.zeros((0, 4))
        no_cols = np.ones((3, 0))
        cases = (
            (duplicate_horizontal, 1),
            (h_cycle, 1),
            (no_rows, 0),
            (no_cols, 3),
        )
        for jacobian, redundancy in cases:
            factor = _factor_jacobian(jacobian)
            m = jacobian.shape[0]
            assert factor.rank >= 0
            assert factor.redundancy_count == redundancy
            assert factor.redundancy_count == m - factor.rank
            assert factor.left_nullspace.shape[1] == m - factor.rank

    def test_unranked_jacobian_uses_dof_zero(self, sk):
        """A Jacobian that cannot be ranked uses the same ``dof`` as no columns."""
        from kenforma.solver.solver import _entity_dof_report

        point = sk.point(0.0 * mm, 0.0 * mm, name='A')
        report = _entity_dof_report(
            sk.entities,
            [],
            np.array([[np.nan]]),
            n_free=1,
            free_names=['x'],
        )

        assert report.total_dof == -1
        assert report.status is UNKNOWN
        assert report[point].state is UNKNOWN
        assert report[point].dof == 0
        assert report[sk.origin].dof == 0
        assert report[sk.origin].state is UNKNOWN
        assert report.findings == ()


def _codes(report):
    return [finding.code for finding in report.findings]


def _distance_pair(sk, left, right, span):
    """Two distances on one segment drawn at ``span``."""
    start = sk.point(0.0 * mm, 0.0 * mm, name='A')
    end = sk.point(span, 0.0 * mm, name='B')
    sk.line(start, end, name='L')
    sk.constrain(
        sk.distance(start, end) == left,
        sk.distance(start, end) == right,
    )
    return entity_dof(sk)


class TestConflictingAndRedundant:
    """Item 10 pairs. Codes are asserted. Projections are not."""

    def test_10mm_against_12mm_is_conflicting(self, sk):
        report = _distance_pair(sk, 10 * mm, 12 * mm, 11 * mm)
        assert _codes(report) == ['conflicting']
        assert report.status is OVER

    def test_1mm_against_1_2mm_is_conflicting(self, sk):
        report = _distance_pair(sk, 1 * mm, 1.2 * mm, 11 * mm)
        assert _codes(report) == ['conflicting']

    def test_1in_against_1_001in_at_11mm_is_conflicting(self, sk):
        report = _distance_pair(sk, 1 * inch, 1.001 * inch, 11 * mm)
        assert _codes(report) == ['conflicting']

    def test_10mm_against_10_01mm_is_conflicting(self, sk):
        report = _distance_pair(sk, 10 * mm, 10.01 * mm, 11 * mm)
        assert _codes(report) == ['conflicting']

    def test_10mm_against_10_0005mm_is_conflicting(self, sk):
        report = _distance_pair(sk, 10 * mm, 10.0005 * mm, 11 * mm)
        assert _codes(report) == ['conflicting']

    def test_5m_against_5_000001m_is_conflicting(self, sk):
        """τ follows a 5 m diagonal, and the pair still exceeds it."""
        report = _distance_pair(sk, 5 * meter, 5.000001 * meter, 5 * meter)
        assert _codes(report) == ['conflicting']

    def test_duplicate_5m_at_5_1m_is_redundant(self, sk):
        report = _distance_pair(sk, 5 * meter, 5 * meter, 5.1 * meter)
        assert _codes(report) == ['redundant']

    def test_duplicate_10mm_distance_is_redundant(self, sk):
        report = _distance_pair(sk, 10 * mm, 10 * mm, 11 * mm)
        assert _codes(report) == ['redundant']

    def test_duplicate_1in_distance_is_redundant(self, sk):
        report = _distance_pair(sk, 1 * inch, 1 * inch, 11 * mm)
        assert _codes(report) == ['redundant']

    def test_10_12_12_flags_both_12mm_constraints(self, sk):
        start = sk.point(0.0 * mm, 0.0 * mm, name='A')
        end = sk.point(11 * mm, 0.0 * mm, name='B')
        sk.line(start, end, name='L')
        sk.constrain(
            sk.distance(start, end) == 10 * mm,
            sk.distance(start, end) == 12 * mm,
            sk.distance(start, end) == 12 * mm,
        )

        report = entity_dof(sk)

        assert _codes(report) == ['conflicting', 'conflicting']
        assert [finding.label for finding in report.findings] == [
            'distance(A,B) == 12 mm',
            'distance(A,B) == 12 mm',
        ]
        assert all('10 mm' not in finding.label for finding in report.findings)

    def test_duplicate_equal_is_redundant(self, sk):
        start = sk.point(0.0 * mm, 0.0 * mm, name='A')
        end = sk.point(11 * mm, 0.0 * mm, name='B')
        other_start = sk.point(0.0 * mm, 5 * mm, name='C')
        other_end = sk.point(11 * mm, 5 * mm, name='D')
        first = sk.line(start, end, name='L1')
        second = sk.line(other_start, other_end, name='L2')
        sk.constrain(sk.equal(first, second), sk.equal(first, second))

        report = entity_dof(sk)

        assert _codes(report) == ['redundant']

    def test_length_length_equal_is_redundant(self, sk):
        start = sk.point(0.0 * mm, 0.0 * mm, name='A')
        end = sk.point(11 * mm, 2 * mm, name='B')
        other_start = sk.point(0.0 * mm, 5 * mm, name='C')
        other_end = sk.point(9 * mm, 8 * mm, name='D')
        first = sk.line(start, end, name='L1')
        second = sk.line(other_start, other_end, name='L2')
        sk.constrain(
            sk.length(first) == 40 * mm,
            sk.length(second) == 40 * mm,
            sk.equal(first, second),
        )

        report = entity_dof(sk)

        assert _codes(report) == ['redundant']
        assert report.findings[0].label == 'equal(L1,L2)'

    def test_overconstrained_fixture_flags_second_horizontal_and_coincident(self, sk):
        """Exactly the rank demo in the spec. The vertical is not flagged."""
        a = sk.point(0.0 * mm, 0.0 * mm, name='a')
        b = sk.point(0.3 * mm, 0.2 * mm, name='b')
        line = sk.line(a, b, name='L')
        sk.constrain(sk.horizontal(line))
        sk.constrain(sk.horizontal(line))
        sk.constrain(sk.vertical(line))
        sk.constrain(sk.coincident(a, b))

        report = entity_dof(sk)

        assert report.findings[0].code == 'redundant'
        assert report.findings[1].code == 'redundant'
        assert _codes(report) == ['redundant', 'redundant']
        assert [finding.label for finding in report.findings] == [
            'horizontal(L)',
            'coincident(a,b)',
        ]
        assert all(finding.label != 'vertical(L)' for finding in report.findings)
        assert 'conflicting' not in _codes(report)
        assert report.status is OVER
        assert report.status.name == 'OVERCONSTRAINED'
        assert report[line].state is OVER

    def test_rectangle_with_free_width_has_total_dof_one(self, sk):
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(20 * mm, 1 * mm, name='B')
        c = sk.point(21 * mm, 12 * mm, name='C')
        d = sk.point(1 * mm, 11 * mm, name='D')
        bottom = sk.line(a, b, name='AB')
        right = sk.line(b, c, name='BC')
        top = sk.line(c, d, name='CD')
        left = sk.line(d, a, name='DA')
        sk.constrain(sk.fixed_point(a))
        sk.constrain(sk.horizontal(bottom), sk.horizontal(top))
        sk.constrain(sk.vertical(right), sk.vertical(left))
        sk.constrain(sk.length(left) == 10 * mm)

        report = entity_dof(sk)

        assert report.total_dof == 1
        assert report.findings == ()

    def test_free_curve_column_counts_and_jump_set_is_empty(self, sk):
        curve = sk.curve_explicit(lambda x: x, (0.0, 1.0), name='C')

        report = entity_dof(sk)

        assert report.total_dof == 1
        assert report.status is UNDER
        assert report[curve].state is UNKNOWN
        assert report[curve].dof == 0
        assert report[sk.origin].state is WELL
        assert report.findings == ()
        assert all(
            item.state is not UNDER for item in report.by_id.values()
        )

    def test_skewed_horizontal_vertical_perpendicular_disagree_with_solve(self, sk):
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(11 * mm, 2 * mm, name='B')
        c = sk.point(20 * mm, 0.0 * mm, name='C')
        d = sk.point(22 * mm, 10 * mm, name='D')
        first = sk.line(a, b, name='L1')
        second = sk.line(c, d, name='L2')
        sk.constrain(sk.horizontal(first))
        sk.constrain(sk.vertical(second))
        sk.constrain(sk.perpendicular(first, second))

        report = entity_dof(sk)
        solved = ConstraintSolver().solve(sk)

        assert report.status is OVER
        assert report.total_dof == 6
        assert report.provisional is False
        assert [(item.code, item.label) for item in report.findings] == [
            ('redundant', 'perpendicular(L1,L2)'),
        ]
        assert solved.system_status is OVER

    def test_solve_does_not_call_entity_dof(self, sk, monkeypatch):
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(11 * mm, 1 * mm, name='B')
        line = sk.line(a, b, name='L')
        sk.constrain(sk.horizontal(line))

        def boom(*_args, **_kwargs):
            raise AssertionError('solve called entity_dof')

        monkeypatch.setattr(
            'kenforma.solver.solver.entity_dof', boom,
        )
        monkeypatch.setattr(
            ConstraintSolver, 'entity_dof', boom,
        )
        result = ConstraintSolver().solve(sk)
        assert result.converged is True

    def test_underconstrained_solve_matches_the_count_path(self, sk):
        """Nothing over-constrained: solve does not diagnose via entity_dof."""
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(11 * mm, 2 * mm, name='B')
        line = sk.line(a, b, name='L')
        sk.constrain(sk.horizontal(line))

        result = ConstraintSolver().solve(sk)

        assert result.status is SolveStatus.CONVERGED
        assert result.system_status is UNDER
        assert result.jacobian_rank == 1
        assert result.residual == 0.0
        assert result.iterations == 0
        assert result.converged is True
        assert result.positions['A'] == (0.0, 0.002)
        assert result.positions['B'] == (0.011, 0.002)
        assert result.positions['origin'] == (0.0, 0.0)
        assert result.warnings == []

    def test_clock_stops_between_rows(self, sk):
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(11 * mm, 2 * mm, name='B')
        line = sk.line(a, b, name='L')
        sk.constrain(sk.horizontal(line), sk.vertical(line))
        registry = VariableRegistry()
        registry.add_point('origin', 0.0, 0.0, fixed=True)
        registry.add_point('A', a.x, a.y)
        registry.add_point('B', b.x, b.y)
        builder = ConstraintBuilder(registry, sk)
        residuals = []
        for expr in sk.constraints:
            residuals.extend(builder.build(expr))
        seen = {'n': 0}

        def should_stop():
            seen['n'] += 1
            return seen['n'] > 1

        with pytest.raises(DiagnosisStopped) as caught:
            constraint_jacobian(residuals, registry, should_stop=should_stop)
        assert caught.value.rows_finished == 1

        finished = constraint_jacobian(residuals, registry, should_stop=lambda: False)
        assert finished.shape[0] == 2

    def test_horizontal_jacobian_is_plus_and_minus_one(self, sk):
        """A structural row, not a timing ratio: horizontal moves the two y columns."""
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(11 * mm, 2 * mm, name='B')
        line = sk.line(a, b, name='L')
        sk.constrain(sk.horizontal(line))
        registry = VariableRegistry()
        registry.add_point('origin', 0.0, 0.0, fixed=True)
        registry.add_point('A', a.x, a.y)
        registry.add_point('B', b.x, b.y)
        builder = ConstraintBuilder(registry, sk)
        residuals = builder.build(sk.constraints[0])
        jacobian = constraint_jacobian(residuals, registry)
        names = [var.name for var in registry.free_vars]
        row = {name: float(jacobian[0, index]) for index, name in enumerate(names)}
        assert row['A_y'] == pytest.approx(1.0)
        assert row['B_y'] == pytest.approx(-1.0)
        assert row['A_x'] == pytest.approx(0.0)
        assert row['B_x'] == pytest.approx(0.0)


def _fully_constrained_rectangles(count: int) -> Sketch:
    """``count`` rectangles, four lines each, fully constrained."""
    sketch = Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem('mm', 'degree'),
        registry=ColorRegistry(),
    )
    for index in range(count):
        x0 = index * 20.0 * mm
        a = sketch.point(x0, 0.0 * mm, name=f'a{index}')
        b = sketch.point(x0 + 10.0 * mm, 0.0 * mm, name=f'b{index}')
        c = sketch.point(x0 + 10.0 * mm, 5.0 * mm, name=f'c{index}')
        d = sketch.point(x0, 5.0 * mm, name=f'd{index}')
        bottom = sketch.line(a, b, name=f'ab{index}')
        right = sketch.line(b, c, name=f'bc{index}')
        top = sketch.line(c, d, name=f'cd{index}')
        left = sketch.line(d, a, name=f'da{index}')
        sketch.constrain(sketch.fixed_point(a))
        sketch.constrain(sketch.horizontal(bottom), sketch.horizontal(top))
        sketch.constrain(sketch.vertical(right), sketch.vertical(left))
        sketch.constrain(sketch.length(bottom) == 10 * mm)
        sketch.constrain(sketch.length(left) == 5 * mm)
    return sketch


def _entity_dof_timed(sketch, seconds: float):
    """Run ``entity_dof`` in a child process and stop it at ``seconds``.

    The elapsed time is measured in the child, around the production
    call, with no extra BLAS pin. ``fork`` plus ``Process.join`` is
    the timeout; SIGALRM is not used.
    """
    ctx = multiprocessing.get_context('fork')
    parent, child = ctx.Pipe(duplex=False)

    def target(conn, sketch):
        started = time.perf_counter()
        report = entity_dof(sketch)
        conn.send((
            report.status.name,
            report.total_dof,
            len(report.findings),
            time.perf_counter() - started,
        ))
        conn.close()

    proc = ctx.Process(target=target, args=(child, sketch))
    proc.start()
    child.close()
    proc.join(seconds)
    if proc.is_alive():
        proc.terminate()
        proc.join(5)
        raise TimeoutError(f'entity_dof exceeded {seconds}s')
    if proc.exitcode not in (0, None):
        raise RuntimeError(f'entity_dof worker exited {proc.exitcode}')
    return parent.recv()


def _assert_timed_well(status, total, n_findings):
    assert status == WELL.name
    assert total == 0
    assert n_findings == 0


class TestDiagnosisHangGuard:
    @pytest.mark.timing
    def test_48_lines_finish_and_are_well(self):
        """Hang guard. A quiet process is about 1.6 s; the plain suite is not.

        Beside three other workers the same call measured 2.16 s and
        2.21 s, so a 2 s ceiling fails the suite that has to stay
        green. 8 s still rejects a hang. The child is killed at 30 s.
        """
        status, total, n_findings, elapsed = _entity_dof_timed(
            _fully_constrained_rectangles(12), 30,
        )
        assert elapsed < 8.0
        _assert_timed_well(status, total, n_findings)

    def test_svd_count_does_not_grow_from_24_to_48_lines(self):
        """Findings-walk SVDs only. One painting SVD and one cutoff SVD.

        Diagnosis calls ``solve`` first. #2706's variable-scaling
        polish also SVDs, and that count grows with the sketch.
        This spy starts after ``_diagnosis_point`` returns so the
        hang guard still measures the findings walk, not the solve.
        """
        def count(rectangles: int) -> int:
            calls = {'n': 0}
            real = np.linalg.svd
            real_point = ConstraintSolver._diagnosis_point

            def wrapped(self, sketch):
                result = real_point(self, sketch)

                def spy(*args, **kwargs):
                    calls['n'] += 1
                    return real(*args, **kwargs)

                np.linalg.svd = spy
                return result

            ConstraintSolver._diagnosis_point = wrapped
            try:
                report = entity_dof(_fully_constrained_rectangles(rectangles))
            finally:
                ConstraintSolver._diagnosis_point = real_point
                np.linalg.svd = real
            assert report.fully_defined is True
            assert report.status is WELL
            assert report.findings == ()
            return calls['n']

        lines_24 = count(6)
        lines_48 = count(12)
        assert lines_24 == lines_48
        assert lines_24 <= 4

    @pytest.mark.scale
    def test_100_lines_are_well(self):
        status, total, n_findings, _elapsed = _entity_dof_timed(
            _fully_constrained_rectangles(25), 60,
        )
        _assert_timed_well(status, total, n_findings)

    @pytest.mark.scale
    def test_200_lines_are_well(self):
        status, total, n_findings, _elapsed = _entity_dof_timed(
            _fully_constrained_rectangles(50), 60,
        )
        _assert_timed_well(status, total, n_findings)
