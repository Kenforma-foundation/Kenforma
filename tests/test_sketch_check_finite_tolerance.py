"""Sketch.check must refuse a non-finite tolerance before classifying geometry."""

from __future__ import annotations

import json

import pytest

from kenforma.sketch import Sketch, SketchIssue, SketchLine
from kenforma.units import UnitSystem, degree, mm


_FINITE_MESSAGE = 'Sketch.check(tol=...) must be finite.'


def _sketch():
    return Sketch(units=UnitSystem('mm', 'degree'))


def _dump(sketch) -> str:
    return json.dumps(sketch.to_dict(), sort_keys=True, default=str)


def _kinds(issues):
    return [issue.kind for issue in issues]


def _healthy():
    """Separated line, arc, and circle; none is zero-length at the default tol."""
    sk = _sketch()
    origin = sk.point(0.0 * mm, 0.0 * mm, name='O')
    end = sk.point(10.0 * mm, 0.0 * mm, name='A')
    line = sk.line(origin, end, name='L')
    centre = sk.point(20.0 * mm, 20.0 * mm, name='C0')
    sk.arc(centre, 5.0 * mm, 0.0 * degree, 90.0 * degree, name='R')
    hole = sk.point(40.0 * mm, 0.0 * mm, name='Q')
    sk.circle(hole, 3.0 * mm, name='C')
    sk.constrain(sk.horizontal(line))
    return sk


def _snapshot(sketch):
    return (
        _dump(sketch),
        list(sketch.entities),
        list(sketch.constraints),
        [(ent.name, float(ent.x), float(ent.y))
         for ent in sketch.entities if hasattr(ent, 'x') and hasattr(ent, 'y')],
        [(ent.name, float(ent.start.x), float(ent.start.y),
          float(ent.end.x), float(ent.end.y))
         for ent in sketch.entities if hasattr(ent, 'start') and hasattr(ent, 'end')],
    )


@pytest.mark.parametrize('tol', [float('nan'), float('inf'), float('-inf')])
def test_nonfinite_tol_raises_before_classifying_healthy_geometry(tol):
    sk = _healthy()
    before = _snapshot(sk)
    with pytest.raises(ValueError) as exc:
        sk.check(tol=tol)
    assert str(exc.value) == 'Sketch.check(tol=...) must be finite.'
    assert str(exc.value) == _FINITE_MESSAGE
    assert _snapshot(sk) == before
    assert sk.check() == []
    assert _snapshot(sk) == before


@pytest.mark.parametrize('tol', [float('nan'), float('inf'), float('-inf')])
def test_nonfinite_tol_does_not_call_detectors(tol, monkeypatch):
    import kenforma.sketch._repair as repair_mod

    sk = _healthy()
    assert sk.check() == []

    def boom(*_args, **_kwargs):
        raise AssertionError('detection helper must not run for a nonfinite tol')

    monkeypatch.setattr(repair_mod, '_zero_length_issues', boom)
    monkeypatch.setattr(repair_mod, '_duplicate_issues', boom)
    monkeypatch.setattr(repair_mod, '_overlap_issues', boom)
    monkeypatch.setattr(repair_mod, '_gap_issues', boom)
    before = _snapshot(sk)
    with pytest.raises(ValueError) as exc:
        sk.check(tol=tol)
    assert str(exc.value) == 'Sketch.check(tol=...) must be finite.'
    assert _snapshot(sk) == before


def test_nonfinite_refusal_is_not_a_stale_issue_list(monkeypatch):
    import kenforma.sketch._repair as repair_mod

    sk = _sketch()
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(0.0 * mm, 0.0 * mm, name='B')
    sk.line(a, b, name='Z')
    found = sk.check()
    assert _kinds(found) == ['zero_length']
    assert found[0] == SketchIssue(
        kind='zero_length', entities=('Z',), location=(0.0, 0.0),
    )

    def boom(*_args, **_kwargs):
        raise AssertionError('detection helper must not run for a nonfinite tol')

    monkeypatch.setattr(repair_mod, '_zero_length_issues', boom)
    monkeypatch.setattr(repair_mod, '_duplicate_issues', boom)
    monkeypatch.setattr(repair_mod, '_overlap_issues', boom)
    monkeypatch.setattr(repair_mod, '_gap_issues', boom)
    before = _snapshot(sk)
    with pytest.raises(ValueError) as exc:
        sk.check(tol=float('nan'))
    assert str(exc.value) == 'Sketch.check(tol=...) must be finite.'
    assert _snapshot(sk) == before


def test_default_and_explicit_finite_tolerances_match_current_behaviour():
    sk = _healthy()
    assert sk.check() == []
    assert sk.check(tol=1e-5) == []
    assert sk.check(tol=-1e-5) == []
    assert sk.check(tol=0.0) == []


def test_zero_and_negative_finite_tol_keep_zero_length_semantics():
    short = _sketch()
    a = short.point(0.0 * mm, 0.0 * mm, name='A')
    b = short.point(0.001 * mm, 0.0 * mm, name='B')
    line = short.line(a, b, name='Z')
    # 0.001 mm = 1e-6 m, below the 1e-5 m default.
    assert _kinds(short.check()) == ['zero_length']
    assert _kinds(short.check(tol=1e-5)) == ['zero_length']
    assert _kinds(short.check(tol=-1e-5)) == ['zero_length']
    assert short.check(tol=0.0) == []
    assert line in short.entities

    empty = _sketch()
    p = empty.point(0.0 * mm, 0.0 * mm, name='P')
    q = empty.point(0.0 * mm, 0.0 * mm, name='Q')
    zline = empty.line(p, q, name='Z0')
    for tol in (None, 1e-5, -1e-5, 0.0):
        issues = empty.check() if tol is None else empty.check(tol=tol)
        assert _kinds(issues) == ['zero_length']
        assert issues[0].entities == ('Z0',)
    assert zline in empty.entities


def test_numeric_conversion_failures_are_not_swallowed():
    sk = _healthy()
    before = _snapshot(sk)
    with pytest.raises(ValueError, match='could not convert string to float'):
        sk.check(tol='not-a-number')
    with pytest.raises(TypeError):
        sk.check(tol=None)
    with pytest.raises(TypeError):
        sk.check(tol=['1e-5'])
    assert _snapshot(sk) == before
    assert sk.check() == []


def test_duplicate_lines_still_merge_at_negative_finite_tol():
    sk = _sketch()
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(10.0 * mm, 0.0 * mm, name='B')
    keep = sk.line(a, b, name='L1')
    drop = sk.line(a, b, name='L2')
    sk.constrain(sk.horizontal(drop))
    issues = sk.check(tol=-1e-5)
    assert _kinds(issues) == ['duplicate']
    assert issues[0].entities == ('L1', 'L2')
    sk.repair()
    lines = [ent for ent in sk.entities if isinstance(ent, SketchLine)]
    assert lines == [keep]
    assert sk.constraints[0].lhs is keep
    assert sk.check() == []
