"""Sketch.check / Sketch.repair — gaps, duplicates, overlaps, zero-length."""

from __future__ import annotations

import json

import pytest

from kenforma.sketch import Sketch, SketchIssue
from kenforma.sketch._corner import closed_profile
from kenforma.sketch._entities_geom import SketchLine
from kenforma.sketch._replace import ReplaceError
from kenforma.units import UnitSystem, mm


def _sketch():
    return Sketch(units=UnitSystem('mm', 'degree'))


def _dump(sketch) -> str:
    return json.dumps(sketch.to_dict(), sort_keys=True, default=str)


def _kinds(issues):
    return [issue.kind for issue in issues]


def test_open_corner_reports_one_gap_and_repair_closes_the_profile():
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
    assert isinstance(issues[0], SketchIssue)
    assert issues[0].kind == 'gap'
    x, y = issues[0].location
    assert abs(x - 0.0) < 1e-12
    assert abs(y - 2.5e-6) < 1e-12
    fixed = sk.repair()
    assert _kinds(fixed) == ['gap']
    assert closed_profile(sk) is not None


def test_duplicate_lines_retarget_a_horizontal_on_the_removed_copy():
    sk = _sketch()
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(10.0 * mm, 0.0 * mm, name='B')
    keep = sk.line(a, b, name='L1')
    drop = sk.line(a, b, name='L2')
    sk.constrain(sk.horizontal(drop))
    issues = sk.check()
    assert _kinds(issues) == ['duplicate']
    assert issues[0] == SketchIssue(
        kind='duplicate', entities=('L1', 'L2'), location=(0.005, 0.0),
    )
    sk.repair()
    lines = [ent for ent in sk.entities if isinstance(ent, SketchLine)]
    assert len(lines) == 1
    assert lines[0] is keep
    assert drop not in sk.entities
    expr = sk.constraints[0]
    assert expr.kind == 'horizontal'
    assert expr.lhs is keep


def test_overlap_replace_error_leaves_sketch_unchanged():
    sk = _sketch()
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(10.0 * mm, 0.0 * mm, name='B')
    c = sk.point(5.0 * mm, 0.0 * mm, name='C')
    d = sk.point(15.0 * mm, 0.0 * mm, name='D')
    keep = sk.line(a, b, name='L1')
    drop = sk.line(c, d, name='L2')
    sk.constrain(sk.horizontal(keep))
    before = _dump(sk)
    before_entities = list(sk.entities)
    before_constraints = list(sk.constraints)
    before_ends = (keep.start, keep.end, drop.start, drop.end)

    def boom(old, new):
        raise ReplaceError('forced')

    sk.replace_entity = boom
    issues = sk.check()
    assert _kinds(issues) == ['overlap']
    with pytest.raises(ReplaceError, match='forced'):
        sk.repair(issues)
    assert _dump(sk) == before
    assert list(sk.entities) == before_entities
    assert list(sk.constraints) == before_constraints
    assert (keep.start, keep.end, drop.start, drop.end) == before_ends
    assert keep in sk.entities
    assert drop in sk.entities


def test_collinear_overlap_merges_into_the_union_span():
    sk = _sketch()
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(10.0 * mm, 0.0 * mm, name='B')
    c = sk.point(5.0 * mm, 0.0 * mm, name='C')
    d = sk.point(15.0 * mm, 0.0 * mm, name='D')
    sk.line(a, b, name='L1')
    sk.line(c, d, name='L2')
    issues = sk.check()
    assert _kinds(issues) == ['overlap']
    assert issues[0].kind == 'overlap'
    assert issues[0].entities == ('L1', 'L2')
    sk.repair()
    lines = [ent for ent in sk.entities if isinstance(ent, SketchLine)]
    assert len(lines) == 1
    xs = sorted((lines[0].start.x, lines[0].end.x))
    assert abs(xs[0] - 0.0) < 1e-12
    assert abs(xs[1] - 0.015) < 1e-12


def test_zero_length_line_is_removed():
    sk = _sketch()
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(0.0 * mm, 0.0 * mm, name='B')
    line = sk.line(a, b, name='Z')
    issues = sk.check()
    assert _kinds(issues) == ['zero_length']
    assert issues[0] == SketchIssue(
        kind='zero_length', entities=('Z',), location=(0.0, 0.0),
    )
    sk.repair()
    assert line not in sk.entities
    assert sk.get_entity('Z') is None


def test_clean_sketch_check_is_empty_and_repair_is_a_noop():
    sk = _sketch()
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(10.0 * mm, 0.0 * mm, name='B')
    c = sk.point(10.0 * mm, 10.0 * mm, name='C')
    d = sk.point(0.0 * mm, 10.0 * mm, name='D')
    sk.line(a, b, name='bottom')
    sk.line(b, c, name='right')
    sk.line(c, d, name='top')
    sk.line(d, a, name='left')
    before = _dump(sk)
    assert sk.check() == []
    assert sk.repair() == []
    assert _dump(sk) == before


def test_sketch_issue_is_frozen_and_exported():
    import kenforma.sketch as sketch_pkg

    issue = SketchIssue(kind='gap', entities=('A', 'B'), location=(0.0, 0.0))
    assert issue == SketchIssue(kind='gap', entities=('A', 'B'), location=(0.0, 0.0))
    assert issue.kind == 'gap'
    try:
        issue.kind = 'overlap'
    except Exception as exc:
        assert type(exc).__name__ in ('FrozenInstanceError', 'AttributeError')
    else:
        raise AssertionError('SketchIssue must be frozen')
    assert 'SketchIssue' in sketch_pkg.__all__
    assert sketch_pkg.SketchIssue is SketchIssue
