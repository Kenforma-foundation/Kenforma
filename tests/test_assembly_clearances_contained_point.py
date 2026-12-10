"""_contained_point_mm: candidate search order and fallback order.

#4546 QA2 N1 (MED, test-only): the "point inside both" pins could not
tell the documented search from returning either extrema point. Here the
solids, classifier, shell points and extrema are fakes, so each
candidate's in/out state is chosen per test. Plain tier, no display mark.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

pytest.importorskip('OCC.Core.TopAbs')

from OCC.Core.TopAbs import TopAbs_IN, TopAbs_OUT  # noqa: E402

import kenforma.assembly.clearances as cl  # noqa: E402

A, B = 'solid_a', 'solid_b'
VA, VB = (1.0, 0.0, 0.0), (2.0, 0.0, 0.0)
SA, SB = (3.0, 0.0, 0.0), (4.0, 0.0, 0.0)
EA, EB = (5.0, 0.0, 0.0), (6.0, 0.0, 0.0)


class _Pnt:
    def __init__(self, xyz):
        self._xyz = xyz

    def X(self):  # noqa: N802
        return self._xyz[0]

    def Y(self):  # noqa: N802
        return self._xyz[1]

    def Z(self):  # noqa: N802
        return self._xyz[2]


def _run(monkeypatch, inside, *, vertices=(VA, VB), shells=((SA,), (SB,))):
    """``inside`` maps a solid to the points that classify in it."""
    monkeypatch.setattr(
        cl, '_first_vertex_mm', {A: vertices[0], B: vertices[1]}.get)
    seen = []

    def classify(cache, solid, point, tol):
        seen.append((solid, point))
        return TopAbs_IN if point in inside.get(solid, ()) else TopAbs_OUT

    clash = SimpleNamespace(_classify_state=classify, _DEGENERATE_MM=1e-6)
    cache = SimpleNamespace(shell_points={A: shells[0], B: shells[1]}.get)
    extrema = SimpleNamespace(PointOnShape1=lambda i: _Pnt(EA),
                              PointOnShape2=lambda i: _Pnt(EB))
    return cl._contained_point_mm(A, B, cache, clash, extrema), seen


def test_first_vertex_inside_both_wins(monkeypatch):
    point, _ = _run(monkeypatch, {A: {VA, VB, EA}, B: {VA, VB, EA}})
    assert point == VA


def test_second_vertex_when_the_first_is_out(monkeypatch):
    point, _ = _run(monkeypatch, {A: {VA, VB, SA}, B: {VB, SA}})
    assert point == VB


def test_shell_point_before_extrema(monkeypatch):
    point, _ = _run(monkeypatch, {A: {SB, EA, EB}, B: {SB, EA, EB}})
    assert point == SB


def test_shell_points_of_a_before_b(monkeypatch):
    point, _ = _run(monkeypatch, {A: {SA, SB}, B: {SA, SB}})
    assert point == SA


def test_extrema_b_when_only_it_is_inside_both(monkeypatch):
    point, _ = _run(monkeypatch, {A: {EA, EB}, B: {EB}})
    assert point == EB


def test_vertices_are_candidates(monkeypatch):
    point, _ = _run(monkeypatch, {A: {VB}, B: {VB}}, shells=((), ()))
    assert point == VB


def test_fallback_a_vertex_in_b_gives_extrema_a(monkeypatch):
    point, _ = _run(monkeypatch, {A: {VB}, B: {VA}})
    assert point == EA


def test_fallback_b_vertex_in_a_gives_extrema_b(monkeypatch):
    point, _ = _run(monkeypatch, {A: {VB}, B: set()})
    assert point == EB


def test_fallback_neither_gives_extrema_a(monkeypatch):
    point, _ = _run(monkeypatch, {A: set(), B: set()})
    assert point == EA


def test_no_vertices_still_searches_shells(monkeypatch):
    point, seen = _run(monkeypatch, {A: {SB}, B: {SB}}, vertices=(None, None))
    assert point == SB
    assert all(p not in (VA, VB) for _, p in seen)


def test_extrema_a_before_extrema_b(monkeypatch):
    point, _ = _run(monkeypatch, {A: {EA, EB}, B: {EA, EB}})
    assert point == EA


# #4592 QA2 FU1 (LOW, test-only): an ON (touching) classification counts
# as inside, so ``!= TopAbs_OUT`` cannot narrow to ``== TopAbs_IN``.

def _run_on(monkeypatch, on, inside):
    """Like ``_run``; ``on`` maps a solid to points that classify ON."""
    from OCC.Core.TopAbs import TopAbs_ON

    monkeypatch.setattr(cl, '_first_vertex_mm', {A: VA, B: VB}.get)

    def classify(cache, solid, point, tol):
        if point in on.get(solid, ()):
            return TopAbs_ON
        return TopAbs_IN if point in inside.get(solid, ()) else TopAbs_OUT

    clash = SimpleNamespace(_classify_state=classify, _DEGENERATE_MM=1e-6)
    cache = SimpleNamespace(shell_points={A: (SA,), B: (SB,)}.get)
    extrema = SimpleNamespace(PointOnShape1=lambda i: _Pnt(EA),
                              PointOnShape2=lambda i: _Pnt(EB))
    return cl._contained_point_mm(A, B, cache, clash, extrema)


def test_on_in_both_counts_as_inside_both(monkeypatch):
    assert _run_on(monkeypatch, {A: {VA}, B: {VA}}, {}) == VA


def test_on_in_one_and_in_in_the_other_counts(monkeypatch):
    assert _run_on(monkeypatch, {B: {SA}}, {A: {SA}}) == SA


def test_on_vertex_drives_the_fallback(monkeypatch):
    # Nothing is inside both; vertex b touches a, so b is the inner solid.
    assert _run_on(monkeypatch, {A: {VB}}, {}) == EB
