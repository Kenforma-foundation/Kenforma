"""Tests for No-Solve Move & temporary dimension override session."""

from __future__ import annotations

import json

import pytest

from kenforma.sketch import Sketch
from kenforma.sketch.nosolve_move import NoSolveMoveSession
from kenforma.units import mm


def _make_constrained_line_sketch() -> tuple[Sketch, object, object]:
    sk = Sketch("drag_test")
    p0 = sk.point(0.0 * mm, 0.0 * mm)
    p1 = sk.point(50.0 * mm, 0.0 * mm)
    line = sk.line(p0, p1)
    sk.constrain(sk.coincident(p0, sk.origin), sk.horizontal(line), sk.length(line) == 50.0 * mm)
    return sk, p1, line


def test_nosolve_move_commit_and_temporary_suppress() -> None:
    sk, p1, line = _make_constrained_line_sketch()
    orig_count = len(sk.constraints)

    sess = NoSolveMoveSession(sk)
    moved = sess.move_entity(line, dx_mm=10.0, dy_mm=5.0, suppress_conflicting=True)
    assert moved == 2
    assert float(p1.x) * 1000.0 == pytest.approx(60.0)
    assert float(p1.y) * 1000.0 == pytest.approx(5.0)
    assert len(sk.constraints) < orig_count

    rep = sess.commit(restore_suppressed=True)
    assert rep.action == "committed"
    assert rep.points_moved == 2
    assert len(sk.constraints) == orig_count
    assert float(p1.x) * 1000.0 == pytest.approx(60.0)
    assert '"action": "committed"' in json.dumps(rep.to_dict())


def test_nosolve_move_rollback_restores_exact_positions_and_dims() -> None:
    sk, p1, line = _make_constrained_line_sketch()
    with pytest.raises(RuntimeError):
        with NoSolveMoveSession(sk) as sess:
            sess.override_dimension_temp(2, 80.0 * mm)
            assert sk.constraints[2].rhs == 80.0 * mm
            sess.move_entity(line, dx_mm=25.0, dy_mm=-15.0, suppress_conflicting=True)
            assert float(p1.x) * 1000.0 == pytest.approx(75.0)
            raise RuntimeError("abort drag")

    assert float(p1.x) * 1000.0 == pytest.approx(50.0)
    assert float(p1.y) * 1000.0 == pytest.approx(0.0)
    assert len(sk.constraints) == 3
    assert sk.constraints[2].rhs == 50.0 * mm


def test_closed_session_raises() -> None:
    sk, p1, _ = _make_constrained_line_sketch()
    sess = NoSolveMoveSession(sk)
    sess.rollback()
    with pytest.raises(RuntimeError):
        sess.move_entity(p1, dx_mm=1.0, dy_mm=0.0)
