"""
tests/test_solver_redundant.py
==============================
K6: public redundant-constraint query.

Spec: ``docs/ux/sketch-smart-dimension.md`` §7.1 and S2c. The query
returns the extra constraint(s) that are redundant — the later
finding ``entity_dof`` codes ``redundant`` — and not a
well-constrained row. It does not reimplement the left-nullspace
indices or the 9d split; a ``conflicting`` finding is not
redundant. A reference dimension adds no residual and is never
named. An incomplete ``should_stop`` walk raises
``DiagnosisStopped``.
"""

from __future__ import annotations

import pytest

from kenforma.color import ColorRegistry
from kenforma.sketch import ConstraintOrigin, Sketch, SketchPlane
from kenforma.solver import (
    ConstraintSolver,
    ConstraintSystemStatus,
    DiagnosisStopped,
    EntityDofFinding,
    entity_dof,
    redundant_constraints,
)
from kenforma.solver.solver import _SKETCH_CACHE, _tau
from kenforma.units import UnitSystem, meter, mm


OVER = ConstraintSystemStatus.OVERCONSTRAINED
WELL = ConstraintSystemStatus.WELL_CONSTRAINED
um = 1.0e-6 * meter


@pytest.fixture
def sk():
    return Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem('mm', 'degree'),
        registry=ColorRegistry(),
    )


def _labels(named):
    return [finding.label for finding in named]


def _codes(named):
    return [finding.code for finding in named]


def _stamp(expr, tag):
    """Attach a distinguishable origin the findings walk will copy."""
    expr.origin = ConstraintOrigin(
        file=f'{tag}.py',
        line=1,
        column=0,
        call_index=0,
        end_line=1,
        end_column=10,
        span_digest=tag,
    )
    return expr


def test_redundant_names_the_extra_constraint(sk):
    """K6 returns the extra constraint and not a well-constrained row.

    A second horizontal on an already-horizontal line is the extra.
    Origins, not the shared ``horizontal(L)`` label, identify which
    one was named.
    """
    start = sk.point(0.0 * mm, 0.0 * mm, name='A')
    end = sk.point(10.0 * mm, 2.0 * mm, name='B')
    line = sk.line(start, end, name='L')
    first = _stamp(sk.horizontal(line), 'first-horizontal')
    second = _stamp(sk.horizontal(line), 'second-horizontal')
    sk.constrain(first, second)

    report = entity_dof(sk)
    named = redundant_constraints(sk)

    assert report.status is OVER
    assert _codes(report.findings) == ['redundant']
    assert _labels(report.findings) == ['horizontal(L)']
    assert named == report.findings
    assert len(named) == 1
    assert named[0].code == 'redundant'
    assert named[0].label == 'horizontal(L)'
    assert isinstance(named[0], EntityDofFinding)
    assert named[0].origin == second.origin
    assert named[0].origin != first.origin
    assert all(finding.origin != first.origin for finding in named)


def test_later_constraint_of_different_kinds_is_named_in_both_orders(sk):
    """S1: distinguishable kinds, both orders — the later one is named."""
    start = sk.point(0.0 * mm, 0.0 * mm, name='A')
    end = sk.point(10.0 * mm, 0.0 * mm, name='B')
    line = sk.line(start, end, name='L')
    length = _stamp(sk.length(line) == 10.0 * mm, 'length-first')
    distance = _stamp(sk.distance(start, end) == 10.0 * mm, 'distance-later')
    sk.constrain(length, distance)

    named = redundant_constraints(sk)
    assert _labels(named) == ['distance(A,B)']
    assert _codes(named) == ['redundant']
    assert named[0].origin == distance.origin
    assert all(finding.origin != length.origin for finding in named)

    other = Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem('mm', 'degree'),
        registry=ColorRegistry(),
    )
    a = other.point(0.0 * mm, 0.0 * mm, name='A')
    b = other.point(10.0 * mm, 0.0 * mm, name='B')
    other_line = other.line(a, b, name='L')
    distance_first = _stamp(
        other.distance(a, b) == 10.0 * mm, 'distance-first',
    )
    length_later = _stamp(other.length(other_line) == 10.0 * mm, 'length-later')
    other.constrain(distance_first, length_later)

    flipped = redundant_constraints(other)
    assert _labels(flipped) == ['length(L)']
    assert _codes(flipped) == ['redundant']
    assert flipped[0].origin == length_later.origin
    assert all(finding.origin != distance_first.origin for finding in flipped)


def test_incomplete_diagnosis_raises(sk):
    """B1: a stopped walk is not a clean empty result."""
    start = sk.point(0.0 * mm, 0.0 * mm, name='A')
    end = sk.point(10.0 * mm, 2.0 * mm, name='B')
    line = sk.line(start, end, name='L')
    sk.constrain(sk.horizontal(line), sk.horizontal(line))

    with pytest.raises(DiagnosisStopped) as caught:
        redundant_constraints(sk, should_stop=lambda: True)

    assert caught.value.constraints_processed == 0
    assert caught.value.findings == ()
    assert 'constraint' in str(caught.value)
    assert 'row' not in str(caught.value)
    assert entity_dof(sk, should_stop=lambda: True).complete is False
    assert redundant_constraints(sk) != ()


def test_well_constrained_sketch_is_empty(sk):
    """A well-constrained sketch has no redundant extra."""
    start = sk.point(0.0 * mm, 0.0 * mm, name='A')
    end = sk.point(10.0 * mm, 0.0 * mm, name='B')
    line = sk.line(start, end, name='L')
    sk.constrain(
        sk.fixed_point(start),
        sk.horizontal(line),
        sk.length(line) == 10.0 * mm,
    )

    report = entity_dof(sk)
    assert report.status is WELL
    assert report.findings == ()
    assert redundant_constraints(sk) == ()


def test_conflicting_is_not_reported_as_redundant(sk):
    """A conflicting-but-not-redundant constraint is not K6."""
    start = sk.point(0.0 * mm, 0.0 * mm, name='A')
    end = sk.point(11.0 * mm, 0.0 * mm, name='B')
    sk.line(start, end, name='L')
    sk.constrain(
        sk.distance(start, end) == 10.0 * mm,
        sk.distance(start, end) == 12.0 * mm,
    )

    report = entity_dof(sk)
    named = redundant_constraints(sk)

    assert report.status is OVER
    assert _codes(report.findings) == ['conflicting']
    assert named == ()
    assert all(finding.code != 'redundant' for finding in report.findings)


def test_reference_dimension_is_never_named(sk):
    """A reference dimension adds no residual, so K6 never names it.

    A reference copy of a driving length must not appear, even as
    an extra on a well-constrained sketch. An extra horizontal
    next to a reference length still names only the horizontal.
    """
    start = sk.point(0.0 * mm, 0.0 * mm, name='A')
    end = sk.point(10.0 * mm, 0.0 * mm, name='B')
    line = sk.line(start, end, name='L')
    driving = sk.length(line) == 10.0 * mm
    reference = sk.length(line, reference=True) == 10.0 * mm
    sk.constrain(
        sk.fixed_point(start),
        sk.horizontal(line),
        driving,
        reference,
    )

    assert reference.is_reference is True
    assert driving.is_reference is False
    assert entity_dof(sk).status is WELL
    assert redundant_constraints(sk) == ()

    extra = Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem('mm', 'degree'),
        registry=ColorRegistry(),
    )
    a = extra.point(0.0 * mm, 0.0 * mm, name='A')
    b = extra.point(10.0 * mm, 2.0 * mm, name='B')
    other = extra.line(a, b, name='L')
    extra.constrain(
        extra.horizontal(other),
        extra.horizontal(other),
        extra.length(other, reference=True) == 10.0 * mm,
    )

    named = redundant_constraints(extra)
    assert _labels(named) == ['horizontal(L)']
    assert _codes(named) == ['redundant']
    assert all('length' not in finding.label for finding in named)


def test_empty_sketch_is_empty(sk):
    """S2: no entities or constraints — ``()``, no raise."""
    assert list(sk.constraints) == []
    assert redundant_constraints(sk) == ()


def test_horizontal_vertical_perpendicular_names_the_cycle_extra(sk):
    """S2: H + V + perp names exactly the later perpendicular."""
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(11.0 * mm, 2.0 * mm, name='B')
    c = sk.point(20.0 * mm, 0.0 * mm, name='C')
    d = sk.point(22.0 * mm, 10.0 * mm, name='D')
    first = sk.line(a, b, name='L1')
    second = sk.line(c, d, name='L2')
    sk.constrain(
        sk.horizontal(first),
        sk.vertical(second),
        sk.perpendicular(first, second),
    )

    named = redundant_constraints(sk)
    assert _codes(named) == ['redundant']
    assert _labels(named) == ['perpendicular(L1,L2)']


def test_coincident_plus_zero_distance_names_the_later_row(sk):
    """S2: coincident + ``distance == 0`` (squared-form Hessian path)."""
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(0.0 * mm, 0.0 * mm, name='B')
    sk.constrain(sk.coincident(a, b), sk.distance(a, b) == 0.0 * mm)

    named = redundant_constraints(sk)
    assert _codes(named) == ['redundant']
    assert _labels(named) == ['distance(A,B)']


def test_duplicate_length_is_redundant_at_um_mm_and_m(sk):
    """S2: the same extra length is redundant at three scales."""
    results = []
    for span in (10.0 * um, 10.0 * mm, 10.0 * meter):
        sketch = Sketch(
            plane=SketchPlane.XY,
            units=UnitSystem('mm', 'degree'),
            registry=ColorRegistry(),
        )
        start = sketch.point(0.0 * mm, 0.0 * mm, name='A')
        end = sketch.point(span, 0.0 * mm, name='B')
        line = sketch.line(start, end, name='L')
        sketch.constrain(sketch.length(line) == span, sketch.length(line) == span)
        named = redundant_constraints(sketch)
        results.append((_codes(named), _labels(named)))

    assert results[0] == results[1] == results[2]
    assert results[0] == (['redundant'], ['length(L)'])


def test_near_tau_mismatch_is_conflicting_and_not_named(sk):
    """S2: a 0.5 µm gap is about 500τ, so this is conflicting, not ~2τ.

    The pair is 10 mm vs 10.0005 mm. τ is 1e-9 m. The residual
    gap is 5e-7 m ≈ 500τ. This is not an edge-of-τ case.
    """
    start = sk.point(0.0 * mm, 0.0 * mm, name='A')
    end = sk.point(11.0 * mm, 0.0 * mm, name='B')
    sk.constrain(
        sk.distance(start, end) == 10.0 * mm,
        sk.distance(start, end) == 10.0005 * mm,
    )

    assert _tau(sk) == pytest.approx(1e-9)
    report = entity_dof(sk)
    assert _codes(report.findings) == ['conflicting']
    assert redundant_constraints(sk) == ()


def test_conflicting_pair_next_to_redundant_pair_returns_only_redundant(sk):
    """S2: only the redundant extra of the mixed pair is named."""
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(11.0 * mm, 0.0 * mm, name='B')
    sk.line(a, b, name='L1')
    c = sk.point(0.0 * mm, 5.0 * mm, name='C')
    d = sk.point(10.0 * mm, 7.0 * mm, name='D')
    other = sk.line(c, d, name='L2')
    sk.constrain(
        sk.distance(a, b) == 10.0 * mm,
        sk.distance(a, b) == 12.0 * mm,
        sk.horizontal(other),
        sk.horizontal(other),
    )

    report = entity_dof(sk)
    named = redundant_constraints(sk)
    assert _codes(report.findings) == ['conflicting', 'redundant']
    assert _codes(named) == ['redundant']
    assert _labels(named) == ['horizontal(L2)']
    assert all(finding.code != 'conflicting' for finding in named)


def test_query_does_not_mutate_positions_status_or_cache(sk):
    """S3: singular OVER (Hessian path) leaves geometry and cache alone."""
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(0.0 * mm, 0.0 * mm, name='B')
    sk.constrain(sk.coincident(a, b), sk.distance(a, b) == 0.0 * mm)

    coords = {
        name: (point._x_si, point._y_si)
        for name, point in sk._points.items()
    }
    status = getattr(sk, '_system_status', None)
    cache_before = {
        key: value.copy()
        for key, value in _SKETCH_CACHE._cache.items()
        if _SKETCH_CACHE.belongs(key, sk)
    }

    named = redundant_constraints(sk)

    assert _labels(named) == ['distance(A,B)']
    assert {
        name: (point._x_si, point._y_si)
        for name, point in sk._points.items()
    } == coords
    assert getattr(sk, '_system_status', None) is status
    cache_after = {
        key: value
        for key, value in _SKETCH_CACHE._cache.items()
        if _SKETCH_CACHE.belongs(key, sk)
    }
    assert cache_after.keys() == cache_before.keys()
    for key in cache_before:
        assert (cache_after[key] == cache_before[key]).all()


def test_query_keeps_entity_dof_codes_without_a_second_walk(sk):
    """K6 filters ``entity_dof`` findings. It does not recode them.

    The call count is not pinned: each public entry runs one
    diagnosis, and a UI that already has the report should filter
    ``findings`` itself.
    """
    start = sk.point(0.0 * mm, 0.0 * mm, name='A')
    end = sk.point(10.0 * mm, 2.0 * mm, name='B')
    line = sk.line(start, end, name='L')
    sk.constrain(sk.horizontal(line), sk.horizontal(line))

    report = entity_dof(sk)
    expected = tuple(
        finding for finding in report.findings
        if finding.code == 'redundant'
    )
    named = redundant_constraints(sk)
    again = ConstraintSolver().redundant_constraints(sk)

    assert named == expected == again
    assert _codes(named) == ['redundant']
    assert _labels(named) == ['horizontal(L)']
