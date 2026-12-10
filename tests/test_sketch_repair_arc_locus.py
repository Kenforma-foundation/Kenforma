"""Repair Sketch must distinguish complementary arc loci.

Two circular arcs can share centre, radius, and endpoints while covering
different loci (a minor arc and its complementary major arc, or the two
semicircles between a diameter). ``Sketch.check`` / ``Sketch.repair``
must not treat those as duplicates. The same locus traversed in reverse
remains a duplicate under existing geometry semantics.
"""

from __future__ import annotations

import json
import math

from kenforma.sketch import Sketch, SketchArc, SketchCircle, SketchIssue, SketchLine
from kenforma.units import UnitSystem, degree, mm


_R_MM = 10.0
_R_M = 0.010
_DEFAULT_TOL = 1e-5  # metres; Sketch.check default


def _sketch():
    return Sketch(units=UnitSystem('mm', 'degree'))


def _dump(sketch) -> str:
    return json.dumps(sketch.to_dict(), sort_keys=True, default=str)


def _kinds(issues):
    return [issue.kind for issue in issues]


def _duplicate_pairs(issues):
    return [issue.entities for issue in issues if issue.kind == 'duplicate']


def _arcs(sketch):
    return [ent for ent in sketch.entities if isinstance(ent, SketchArc)]


def _authored_xy(cx, cy, radius_m, start_deg, sweep_deg, t):
    """Interior sample from the authored centre/radius/angles, not from repair."""
    angle = math.radians(start_deg + t * sweep_deg)
    return (cx + radius_m * math.cos(angle), cy + radius_m * math.sin(angle))


def _xy_of(point) -> tuple[float, float]:
    return (float(point.x), float(point.y))


def _arc(sk, name, start_deg, sweep_deg, cx=0.0, cy=0.0, radius_mm=_R_MM):
    centre = sk.get_entity('O')
    if centre is None:
        centre = sk.point(cx * mm, cy * mm, name='O')
    return sk.arc(
        centre, radius_mm * mm, start_deg * degree, sweep_deg * degree, name=name,
    )


def test_complementary_quarter_and_major_arcs_are_not_duplicates():
    sk = _sketch()
    minor = _arc(sk, 'minor', 0.0, 90.0)
    major = _arc(sk, 'major', 0.0, -270.0)
    assert minor is sk.get_entity('minor')
    assert major is sk.get_entity('major')
    assert len(_arcs(sk)) == 2

    minor_mid = _authored_xy(0.0, 0.0, _R_M, 0.0, 90.0, 0.5)
    major_mid = _authored_xy(0.0, 0.0, _R_M, 0.0, -270.0, 0.5)
    assert math.hypot(minor_mid[0] - major_mid[0], minor_mid[1] - major_mid[1]) > _R_M
    got_minor = _xy_of(minor.point_at(0.5))
    got_major = _xy_of(major.point_at(0.5))
    assert math.hypot(got_minor[0] - minor_mid[0], got_minor[1] - minor_mid[1]) < 1e-12
    assert math.hypot(got_major[0] - major_mid[0], got_major[1] - major_mid[1]) < 1e-12
    assert math.hypot(got_minor[0] - got_major[0], got_minor[1] - got_major[1]) > _R_M

    issues = sk.check()
    assert 'duplicate' not in _kinds(issues)
    assert _duplicate_pairs(issues) == []

    before_ids = (id(minor), id(major))
    before_count = len(_arcs(sk))
    sk.repair()
    assert sk.get_entity('minor') is minor
    assert sk.get_entity('major') is major
    assert minor in sk.entities
    assert major in sk.entities
    assert len(_arcs(sk)) == before_count == 2
    assert (id(minor), id(major)) == before_ids
    assert 'duplicate' not in _kinds(sk.check())


def test_upper_and_lower_semicircles_sharing_endpoints_remain_distinct():
    sk = _sketch()
    upper = _arc(sk, 'upper', 0.0, 180.0)
    lower = _arc(sk, 'lower', 0.0, -180.0)
    upper_mid = _xy_of(upper.point_at(0.5))
    lower_mid = _xy_of(lower.point_at(0.5))
    assert math.hypot(upper_mid[0] - lower_mid[0], upper_mid[1] - lower_mid[1]) > _R_M
    assert abs(upper_mid[1] - _R_M) < 1e-12
    assert abs(lower_mid[1] + _R_M) < 1e-12

    issues = sk.check()
    assert 'duplicate' not in _kinds(issues)
    sk.repair()
    assert sk.get_entity('upper') is upper
    assert sk.get_entity('lower') is lower
    assert len(_arcs(sk)) == 2


def test_reversed_quarter_arc_is_the_same_locus_and_is_repaired():
    sk = _sketch()
    keep = _arc(sk, 'keep', 0.0, 90.0)
    drop = _arc(sk, 'drop', 90.0, -90.0)
    sk.constrain(sk.radius(drop) == _R_MM * mm)
    keep_mid = _xy_of(keep.point_at(0.5))
    drop_mid = _xy_of(drop.point_at(0.5))
    assert math.hypot(keep_mid[0] - drop_mid[0], keep_mid[1] - drop_mid[1]) < 1e-12

    issues = sk.check()
    assert _kinds(issues) == ['duplicate']
    assert issues[0] == SketchIssue(
        kind='duplicate', entities=('keep', 'drop'), location=(0.0, 0.0),
    )
    sk.repair()
    assert keep in sk.entities
    assert drop not in sk.entities
    assert sk.get_entity('drop') is keep
    assert len(_arcs(sk)) == 1
    expr = sk.constraints[0]
    assert expr.kind == 'radius'
    assert expr.lhs is keep
    assert sk.check() == []


def test_start_angle_wrap_is_the_same_locus():
    sk = _sketch()
    base = _arc(sk, 'base', 0.0, 90.0)
    wrapped = _arc(sk, 'wrapped', 360.0, 90.0)
    negative = _arc(sk, 'negative', -360.0, 90.0)
    base_mid = _xy_of(base.point_at(0.5))
    assert math.hypot(
        base_mid[0] - _xy_of(wrapped.point_at(0.5))[0],
        base_mid[1] - _xy_of(wrapped.point_at(0.5))[1],
    ) < 1e-12
    assert math.hypot(
        base_mid[0] - _xy_of(negative.point_at(0.5))[0],
        base_mid[1] - _xy_of(negative.point_at(0.5))[1],
    ) < 1e-12

    pairs = set(_duplicate_pairs(sk.check()))
    assert ('base', 'wrapped') in pairs
    assert ('base', 'negative') in pairs
    sk.repair()
    remaining = _arcs(sk)
    assert len(remaining) == 1
    assert remaining[0] is base
    assert wrapped not in sk.entities
    assert negative not in sk.entities
    assert sk.get_entity('wrapped') is base
    assert sk.get_entity('negative') is base
    assert sk.check() == []


def test_wrapped_complementary_major_arc_is_still_distinct():
    sk = _sketch()
    minor = _arc(sk, 'minor', 0.0, 90.0)
    wrapped_major = _arc(sk, 'wrapped_major', 360.0, -270.0)
    assert math.hypot(
        _xy_of(minor.point_at(0.5))[0] - _xy_of(wrapped_major.point_at(0.5))[0],
        _xy_of(minor.point_at(0.5))[1] - _xy_of(wrapped_major.point_at(0.5))[1],
    ) > _R_M
    assert 'duplicate' not in _kinds(sk.check())
    sk.repair()
    assert sk.get_entity('minor') is minor
    assert sk.get_entity('wrapped_major') is wrapped_major
    assert len(_arcs(sk)) == 2


def test_translated_and_scaled_complementary_arcs_are_not_duplicates():
    sk = _sketch()
    cx, cy, radius_mm = 250.0, 180.0, 40.0
    centre = sk.point(cx * mm, cy * mm, name='O')
    minor = sk.arc(centre, radius_mm * mm, 0.0 * degree, 90.0 * degree, name='minor')
    major = sk.arc(centre, radius_mm * mm, 0.0 * degree, -270.0 * degree, name='major')
    radius_m = radius_mm * 0.001
    assert math.hypot(
        _xy_of(minor.point_at(0.5))[0] - _xy_of(major.point_at(0.5))[0],
        _xy_of(minor.point_at(0.5))[1] - _xy_of(major.point_at(0.5))[1],
    ) > radius_m
    assert 'duplicate' not in _kinds(sk.check())
    sk.repair()
    assert len(_arcs(sk)) == 2
    assert sk.get_entity('minor') is minor
    assert sk.get_entity('major') is major


def test_near_tolerance_radius_mismatch_is_not_a_duplicate():
    sk = _sketch()
    centre = sk.point(0.0 * mm, 0.0 * mm, name='O')
    keep = sk.arc(centre, _R_MM * mm, 0.0 * degree, 90.0 * degree, name='keep')
    other = sk.arc(
        centre, (_R_MM + 0.02) * mm, 0.0 * degree, 90.0 * degree, name='other',
    )
    # 0.02 mm = 2e-5 m, just above the 1e-5 m default tolerance.
    assert abs(float(other.radius) - float(keep.radius)) > _DEFAULT_TOL
    assert 'duplicate' not in _kinds(sk.check())
    sk.repair()
    assert sk.get_entity('keep') is keep
    assert sk.get_entity('other') is other
    assert len(_arcs(sk)) == 2


def test_identical_arcs_still_merge_and_retarget_a_radius():
    sk = _sketch()
    keep = _arc(sk, 'keep', 0.0, 90.0)
    drop = _arc(sk, 'drop', 0.0, 90.0)
    sk.constrain(sk.radius(drop) == _R_MM * mm)
    issues = sk.check()
    assert _kinds(issues) == ['duplicate']
    assert issues[0].entities == ('keep', 'drop')
    sk.repair()
    assert drop not in sk.entities
    assert sk.constraints[0].lhs is keep
    assert sk.check() == []


def test_duplicate_circles_still_merge():
    sk = _sketch()
    centre = sk.point(0.0 * mm, 0.0 * mm, name='O')
    keep = sk.circle(centre, _R_MM * mm, name='C1')
    drop = sk.circle(centre, _R_MM * mm, name='C2')
    sk.constrain(sk.radius(drop) == _R_MM * mm)
    issues = sk.check()
    assert _kinds(issues) == ['duplicate']
    assert issues[0] == SketchIssue(
        kind='duplicate', entities=('C1', 'C2'), location=(0.0, 0.0),
    )
    sk.repair()
    circles = [ent for ent in sk.entities if isinstance(ent, SketchCircle)]
    assert circles == [keep]
    assert drop not in sk.entities
    assert sk.constraints[0].lhs is keep
    assert sk.check() == []


def test_duplicate_lines_are_unchanged_by_the_arc_locus_rule():
    sk = _sketch()
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(10.0 * mm, 0.0 * mm, name='B')
    keep = sk.line(a, b, name='L1')
    drop = sk.line(a, b, name='L2')
    sk.constrain(sk.horizontal(drop))
    issues = sk.check()
    assert _kinds(issues) == ['duplicate']
    assert issues[0].entities == ('L1', 'L2')
    sk.repair()
    lines = [ent for ent in sk.entities if isinstance(ent, SketchLine)]
    assert lines == [keep]
    assert sk.constraints[0].lhs is keep
    assert sk.check() == []


def test_full_circle_opposite_sweeps_remain_the_same_locus():
    sk = _sketch()
    ccw = _arc(sk, 'ccw', 0.0, 360.0)
    cw = _arc(sk, 'cw', 0.0, -360.0)
    assert math.hypot(
        _xy_of(ccw.point_at(0.5))[0] - _xy_of(cw.point_at(0.5))[0],
        _xy_of(ccw.point_at(0.5))[1] - _xy_of(cw.point_at(0.5))[1],
    ) < 1e-12
    issues = sk.check()
    assert _kinds(issues) == ['duplicate']
    assert issues[0].entities == ('ccw', 'cw')
    sk.repair()
    assert sk.get_entity('ccw') is ccw
    assert cw not in sk.entities
    assert sk.get_entity('cw') is ccw
    assert len(_arcs(sk)) == 1
    assert sk.check() == []


def test_zero_length_arc_is_zero_length_not_a_duplicate_of_a_full_circle():
    sk = _sketch()
    full = _arc(sk, 'full', 0.0, 360.0)
    empty = _arc(sk, 'empty', 0.0, 0.0)
    issues = sk.check()
    assert _kinds(issues) == ['zero_length']
    assert issues[0] == SketchIssue(
        kind='zero_length', entities=('empty',), location=(0.0, 0.0),
    )
    assert 'duplicate' not in _kinds(issues)
    sk.repair()
    assert empty not in sk.entities
    assert sk.get_entity('full') is full
    assert len(_arcs(sk)) == 1
    assert sk.check() == []


def test_gap_and_overlap_records_stay_independent_of_arc_locus():
    sk = _sketch()
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(10.0 * mm, 0.0 * mm, name='B')
    c = sk.point(10.0 * mm, 10.0 * mm, name='C')
    d = sk.point(0.0 * mm, 10.0 * mm, name='D')
    e = sk.point(0.0 * mm, 0.005 * mm, name='E')
    sk.line(a, b, name='bottom')
    sk.line(b, c, name='right')
    sk.line(c, d, name='top')
    sk.line(d, e, name='left')
    issues = sk.check()
    assert _kinds(issues) == ['gap']
    assert issues[0].entities == ('A', 'E') or issues[0].entities == ('E', 'A')

    ov = _sketch()
    p = ov.point(0.0 * mm, 0.0 * mm, name='P')
    q = ov.point(10.0 * mm, 0.0 * mm, name='Q')
    r = ov.point(5.0 * mm, 0.0 * mm, name='R')
    s = ov.point(15.0 * mm, 0.0 * mm, name='S')
    ov.line(p, q, name='L1')
    ov.line(r, s, name='L2')
    overlap = ov.check()
    assert _kinds(overlap) == ['overlap']
    assert overlap[0].entities == ('L1', 'L2')
    ov.repair()
    assert ov.check() == []


def test_repair_of_reverse_locus_is_idempotent():
    sk = _sketch()
    _arc(sk, 'keep', 0.0, 90.0)
    _arc(sk, 'drop', 90.0, -90.0)
    before = _dump(sk)
    first = sk.repair()
    assert _kinds(first) == ['duplicate']
    after = _dump(sk)
    assert after != before
    assert sk.repair() == []
    assert _dump(sk) == after
    assert sk.check() == []
