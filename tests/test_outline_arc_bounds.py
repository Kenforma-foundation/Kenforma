"""
tests/test_outline_arc_bounds.py
================================
#3316 round-1 fold. Arc true extent lives only in ``_outline_bounds``.
``_outline_points`` still returns ``None`` for any outline that
contains an ``sk.arc``, so cap / boolean / rim / edge predictors
keep refusing rather than guessing.

Pins (each named in the PR body):
- QA2 A2: parametrized extent vs dense sampling
- QA2 U1 / U2: false INTERIOR and a disc in a notch void
- KR-A B1 / B2 / B3 / B4: disc+slot, negative r, notch host, edge None
- KR-A follow-ups: mixed entities, CW/seam, hole inside the bulge
"""

from __future__ import annotations

import math

import pytest

from kenforma.color import ColorRegistry
from kenforma.geometry._propagation import (
    _arc_extent_points,
    _cut_reaches_through,
    _disc_inside_polygon,
    _extrude_cap_profile,
    _outline_bounds,
    _outline_points,
    _profile_contained,
)
from kenforma.geometry.face import FaceStatus
from kenforma.geometry import rounding_select as rs
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, inch, mm


# ── Fake arc (SI metres, radians) ─────────────────────────────────────────────


class _P:
    def __init__(self, x, y):
        self.x = self._x_si = float(x)
        self.y = self._y_si = float(y)


class _FakeArc:
    def __init__(self, cx, cy, radius, start, sweep):
        self.center = _P(cx, cy)
        self.radius = float(radius)
        self.start_angle = float(start)
        self.sweep_angle = float(sweep)
        self.start = _P(*self._at(start))
        self.end = _P(*self._at(start + sweep))

    def _at(self, angle):
        return (self.center.x + self.radius * math.cos(angle),
                self.center.y + self.radius * math.sin(angle))


def _aabb(points):
    us = [p[0] for p in points]
    vs = [p[1] for p in points]
    return min(us), max(us), min(vs), max(vs)


def _oracle_on_sweep(angle, start, sweep, tol=1e-12) -> bool:
    """Independent of `_angle_on_arc_sweep` (same rule, own copy)."""
    two_pi = 2.0 * math.pi
    if abs(sweep) < tol:
        return abs(((angle - start + math.pi) % two_pi) - math.pi) <= tol
    if abs(sweep) >= two_pi - tol:
        return True
    if sweep > 0.0:
        return -tol <= (angle - start) % two_pi <= sweep + tol
    return -tol <= (start - angle) % two_pi <= -sweep + tol


def _oracle_aabb(cx, cy, radius, start, sweep, n=20001):
    xs, ys = [], []
    for i in range(n):
        angle = start + sweep * (i / (n - 1))
        xs.append(cx + radius * math.cos(angle))
        ys.append(cy + radius * math.sin(angle))
    # Exact 0/90/180/270 stations the dense grid can miss.
    for k in range(4):
        angle = k * math.pi / 2.0
        if _oracle_on_sweep(angle, start, sweep):
            xs.append(cx + radius * math.cos(angle))
            ys.append(cy + radius * math.sin(angle))
    return min(xs), max(xs), min(ys), max(ys)


def _extent_aabb(cx, cy, radius, start, sweep):
    return _aabb(_arc_extent_points(_FakeArc(cx, cy, radius, start, sweep)))


# ── QA2 A2: dense-sampling extent ─────────────────────────────────────────────


# (id, cx, cy, r, start_deg, sweep_deg) — stations that must decide the box
_A2_CASES = [
    ('ccw_180_includes_180', 0.0, 0.0, 1.0, 90.0, 180.0),
    ('interior_0', 0.0, 0.0, 1.0, -20.0, 40.0),
    ('interior_90', 0.0, 0.0, 1.0, 70.0, 40.0),
    ('interior_270', 0.0, 0.0, 1.0, 250.0, 40.0),
    ('cw_180', 0.0, 1.5, 1.5, 90.0, -180.0),
    ('sweep_300_ccw', 0.0, 0.0, 2.0, 20.0, 300.0),
    ('sweep_300_cw', 0.0, 0.0, 2.0, 20.0, -300.0),
    ('seam_crossing_ccw', 0.0, 0.0, 1.0, 350.0, 40.0),
    ('seam_crossing_cw', 0.0, 0.0, 1.0, 10.0, -40.0),
    ('start_outside_0_2pi', 0.0, 0.0, 1.0, 370.0, 80.0),
    ('start_negative', 0.0, 0.0, 1.0, -350.0, 40.0),
    ('full_circle_ccw', 1.0, 2.0, 3.0, 15.0, 360.0),
    ('full_circle_cw', 1.0, 2.0, 3.0, 15.0, -360.0),
    ('negative_r_d_crown', 0.0, 0.0375, -0.0375, 270.0, 180.0),
    ('reversed_cw_vs_ccw_pair', 0.0, 0.0, 1.0, 0.0, -90.0),
]


@pytest.mark.parametrize('case_id,cx,cy,radius,start_deg,sweep_deg',
                         _A2_CASES, ids=[c[0] for c in _A2_CASES])
def test_a2_extent_matches_dense_sampling(
        case_id, cx, cy, radius, start_deg, sweep_deg):
    start = math.radians(start_deg)
    sweep = math.radians(sweep_deg)
    got = _extent_aabb(cx, cy, radius, start, sweep)
    want = _oracle_aabb(cx, cy, radius, start, sweep)
    assert got == pytest.approx(want, abs=1e-9)


def test_a2_full_circle_is_the_2r_box_not_the_coincident_ends():
    """A mutant that skips the |sweep|≥2π branch keeps only the
    endpoints, which coincide, and the box collapses."""
    start = math.radians(15.0)
    sweep = 2.0 * math.pi
    u_lo, u_hi, v_lo, v_hi = _extent_aabb(0.0, 0.0, 2.0, start, sweep)
    assert u_hi - u_lo == pytest.approx(4.0, abs=1e-12)
    assert v_hi - v_lo == pytest.approx(4.0, abs=1e-12)


def test_a2_order_does_not_change_the_box():
    """AABB must not depend on t-sort. Reversing the point list is
    the same box; a ring-order mutant is out of scope after A1."""
    arc = _FakeArc(0.0, 0.0, 1.0, math.radians(20.0), math.radians(300.0))
    pts = _arc_extent_points(arc)
    assert _aabb(pts) == _aabb(list(reversed(pts)))


def test_a2_cw_and_ccw_from_the_same_start_are_different_quarters():
    """Ignore-reversal mutant: treating every sweep as CCW."""
    ccw = _extent_aabb(0.0, 0.0, 1.0, 0.0, math.pi / 2.0)
    cw = _extent_aabb(0.0, 0.0, 1.0, 0.0, -math.pi / 2.0)
    assert ccw != cw
    assert ccw[3] == pytest.approx(1.0, abs=1e-12)   # +Y
    assert cw[2] == pytest.approx(-1.0, abs=1e-12)    # −Y


# ── Shared builders ───────────────────────────────────────────────────────────


def _steel(name):
    return Part(name=name, units=UnitSystem('mm', 'degree'),
                material=Material.steel(), registry=ColorRegistry())


def _status(part, ident):
    for face in part._face_registry.all_faces():
        if face.identifier == ident:
            return face.status
    return None


def _bottoms(part):
    return sorted(f.identifier for f in part._face_registry.all_faces()
                  if f.identifier.endswith('.bottom'))


# ── QA2 U1: quarter-round boss past a chamfer ────────────────────────────────


def _u1_chamfer_boss():
    """Host chamfer (0,0)-(40,0)-(40,10)-(10,40)-(0,40). Boss is a
    quarter-disk, centre (10,10), R25, 0→90°. The real arc pokes
    3.787 mm past the chamfer; the inscribed ring does not."""
    part = _steel('u1')

    @part.sketch(part.XY_plane)
    def host(sk):
        z = 0 * mm
        sk.polyline([(z, z), (40 * mm, z), (40 * mm, 10 * mm),
                     (10 * mm, 40 * mm), (z, 40 * mm)])
        return sk

    part.extrude(host, depth=10 * mm, name='Pad')
    top = part.offset_plane(part.XY_plane, offset=10 * mm)

    @part.sketch(top)
    def boss(sk):
        o = sk.point(10 * mm, 10 * mm)
        a = sk.point(35 * mm, 10 * mm)
        b = sk.point(10 * mm, 35 * mm)
        sk.line(o, a)
        sk.arc(o, 25 * mm, 0 * degree, 90 * degree, name='crown')
        sk.line(b, o)
        return sk

    part.extrude(boss, depth=2 * mm, name='Boss')
    return part


class TestU1BossBottomStaysActiveWhenTheArcPokesPastTheChamfer:
    """Fails on b910120d: the sampled ring is contained, Boss.bottom
    is INTERIOR, and 3.787 mm of face sits on the boundary."""

    def test_boss_bottom_stays_active(self):
        part = _u1_chamfer_boss()
        assert _status(part, 'Boss.bottom') is FaceStatus.ACTIVE

    def test_the_boss_cap_is_not_a_polygon(self):
        part = _u1_chamfer_boss()
        assert _extrude_cap_profile(part._feature_index['Boss'], part) is None
        assert _outline_points(part._feature_index['Boss'], part) is None


# ── QA2 U2: disc in a notch void ──────────────────────────────────────────────


def _u2_notched_plate():
    """40×30 plate, concave notch centre (20,0) R10, 180→0 CW."""
    part = _steel('u2')

    @part.sketch(part.XY_plane)
    def outline(sk):
        a = sk.point(0 * mm, 0 * mm)
        b = sk.point(10 * mm, 0 * mm)
        c = sk.point(30 * mm, 0 * mm)
        d = sk.point(40 * mm, 0 * mm)
        e = sk.point(40 * mm, 30 * mm)
        f = sk.point(0 * mm, 30 * mm)
        sk.line(a, b)
        sk.arc(sk.point(20 * mm, 0 * mm), 10 * mm,
               180 * degree, -180 * degree, name='notch')
        sk.line(c, d)
        sk.line(d, e)
        sk.line(e, f)
        sk.line(f, a)
        return sk

    part.extrude(outline, depth=5 * mm, name='Plate')
    return part


class TestU2DiscInTheNotchVoidIsNotContained:
    """Fails on b910120d: the chord ring fills the notch, so a disc
    at (26, 6) R0.5 that sits in the void passes containment."""

    def test_outline_points_is_none(self):
        part = _u2_notched_plate()
        assert _outline_points(part._feature_index['Plate'], part) is None

    def test_the_chord_ring_would_have_contained_the_void_disc(self):
        """Control: the bug is real if someone reintroduces the ring."""
        chord = ((0.010, 0.0), (0.020, 0.010), (0.030, 0.0),
                 (0.040, 0.0), (0.040, 0.030), (0.0, 0.030), (0.0, 0.0))
        assert _disc_inside_polygon(0.026, 0.006, 0.0005, chord) is True

    def test_host_cap_is_not_a_polygon(self):
        part = _u2_notched_plate()
        assert _extrude_cap_profile(part._feature_index['Plate'], part) is None


# ── KR-A B1: disc + slot must not drop Blind.bottom ──────────────────────────


def _r1_disc_slot():
    part = _steel('r1')

    @part.sketch(part.XY_plane)
    def disc(sk):
        sk.circle(sk.point(0 * mm, 0 * mm), 50 * mm, name='rim')
        a = sk.point(-10 * mm, -5 * mm)
        b = sk.point(10 * mm, -5 * mm)
        c = sk.point(10 * mm, 5 * mm)
        d = sk.point(-10 * mm, 5 * mm)
        sk.line(a, b)
        sk.arc(sk.point(10 * mm, 0 * mm), 5 * mm,
               -90 * degree, 180 * degree, name='r')
        sk.line(c, d)
        sk.arc(sk.point(-10 * mm, 0 * mm), 5 * mm,
               90 * degree, 180 * degree, name='l')
        return sk

    part.extrude(disc, depth=10 * mm, name='Disc')
    top = part.offset_plane(part.XY_plane, offset=10 * mm)

    @part.sketch(top)
    def pad(sk):
        sk.polyline([(25 * mm, -10 * mm), (45 * mm, -10 * mm),
                     (45 * mm, 10 * mm), (25 * mm, 10 * mm)])
        return sk

    part.extrude(pad, depth=2 * mm, name='Pad')
    ptop = part.offset_plane(part.XY_plane, offset=12 * mm)

    @part.sketch(ptop)
    def hole(sk):
        sk.circle(sk.point(35 * mm, 0 * mm), 3 * mm, name='h')
        return sk

    part.cut_extrude(hole, depth=6 * mm, direction='-Z', name='Blind')
    return part


class TestB1DiscSlotKeepsTheBlindFloor:
    """Fails on b910120d: the arc branch boxed only the slot, the
    disc circle was dropped, and Blind.bottom vanished."""

    def test_blind_bottom_is_named(self):
        part = _r1_disc_slot()
        assert 'Blind.bottom' in _bottoms(part)
        assert _cut_reaches_through(
            part._feature_index['Blind'], part) is False

    def test_disc_box_includes_the_circle(self):
        part = _r1_disc_slot()
        bounds = _outline_bounds(part._feature_index['Disc'], part)
        assert bounds is not None
        assert bounds[0] == pytest.approx(-0.050, abs=1e-12)
        assert bounds[1] == pytest.approx(0.050, abs=1e-12)


# ── KR-A B2: negative radius ──────────────────────────────────────────────────


def _r2_negative_radius():
    part = _steel('r2')

    @part.sketch(part.XY_plane)
    def outline(sk):
        a = sk.point(0 * mm, 0 * mm)
        b = sk.point(100 * mm, 0 * mm)
        c = sk.point(100 * mm, 75 * mm)
        d = sk.point(0 * mm, 75 * mm)
        sk.line(a, b)
        sk.line(b, c)
        sk.line(c, d)
        sk.arc(sk.point(0 * mm, 37.5 * mm), -37.5 * mm,
               270 * degree, 180 * degree, name='crown')
        return sk

    part.extrude(outline, depth=10 * mm, name='Plate')
    top = part.offset_plane(part.XY_plane, offset=10 * mm)

    @part.sketch(top)
    def pad(sk):
        sk.polyline([(-30 * mm, 30 * mm), (-10 * mm, 30 * mm),
                     (-10 * mm, 45 * mm), (-30 * mm, 45 * mm)])
        return sk

    part.extrude(pad, depth=2 * mm, name='Pad')
    ptop = part.offset_plane(part.XY_plane, offset=12 * mm)

    @part.sketch(ptop)
    def hole(sk):
        sk.circle(sk.point(-20 * mm, 37.5 * mm), 3 * mm, name='h')
        return sk

    part.cut_extrude(hole, depth=6 * mm, direction='-Z', name='Blind')
    return part


class TestB2NegativeRadiusKeepsTheBlindFloor:
    """Fails on b910120d: abs(r) with stored angles boxed the
    opposite half; OCC bulges to x=−37.5 and Blind.bottom dropped."""

    def test_blind_bottom_is_named(self):
        part = _r2_negative_radius()
        assert 'Blind.bottom' in _bottoms(part)
        assert _cut_reaches_through(
            part._feature_index['Blind'], part) is False

    def test_the_box_is_on_the_negative_x_side(self):
        part = _r2_negative_radius()
        bounds = _outline_bounds(part._feature_index['Plate'], part)
        assert bounds[0] == pytest.approx(-0.0375, abs=1e-9)
        assert bounds[1] == pytest.approx(0.100, abs=1e-9)


# ── KR-A B3: concave notch must not grow the host ─────────────────────────────


def _r3_notch_boss():
    part = _steel('r3')

    @part.sketch(part.XY_plane)
    def host(sk):
        a = sk.point(0 * mm, 0 * mm)
        b = sk.point(100 * mm, 0 * mm)
        c = sk.point(100 * mm, 100 * mm)
        d = sk.point(0 * mm, 100 * mm)
        sk.line(a, b)
        sk.line(b, c)
        sk.line(c, sk.point(70 * mm, 100 * mm))
        sk.arc(sk.point(50 * mm, 100 * mm), 20 * mm,
               0 * degree, -180 * degree, name='notch')
        sk.line(sk.point(30 * mm, 100 * mm), d)
        sk.line(d, a)
        return sk

    part.extrude(host, depth=10 * mm, name='Host')
    top = part.offset_plane(part.XY_plane, offset=10 * mm)

    @part.sketch(top)
    def boss(sk):
        sk.polyline([(59 * mm, 76 * mm), (70 * mm, 76 * mm),
                     (70 * mm, 87 * mm), (59 * mm, 87 * mm)])
        return sk

    part.extrude(boss, depth=2 * mm, name='Boss')
    return part


class TestB3NotchDoesNotMarkBossBottomInterior:
    """Fails on b910120d: the chord polygon fills the notch, the
    host grows, and a real Boss.bottom goes ACTIVE → INTERIOR."""

    def test_boss_bottom_stays_active(self):
        part = _r3_notch_boss()
        assert _status(part, 'Boss.bottom') is FaceStatus.ACTIVE
        assert _outline_points(part._feature_index['Host'], part) is None

    def test_the_host_is_not_a_grown_polygon(self):
        part = _r3_notch_boss()
        host = _extrude_cap_profile(part._feature_index['Host'], part)
        child = _extrude_cap_profile(part._feature_index['Boss'], part)
        assert host is None
        # Boss is a polyline, so it still has a polygon tag — the
        # host refuse is what stops the false contained.
        assert child is not None
        assert _profile_contained(child, host) is False


# ── KR-A B4: edge predictors return None for arcs ─────────────────────────────


def _dplate_no_holes():
    part = Part(name='d', material=Material.steel(),
                units=UnitSystem(length=inch, angle=degree),
                registry=ColorRegistry())
    zero = 0 * inch

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        a = sk.point(zero, zero)
        b = sk.point(4 * inch, zero)
        c = sk.point(4 * inch, 3 * inch)
        d = sk.point(zero, 3 * inch)
        sk.line(a, b)
        sk.line(b, c)
        sk.line(c, d)
        sk.arc(sk.point(zero, 1.5 * inch), 1.5 * inch,
               90 * degree, 180 * degree, name='crown')
        return sk

    part.extrude(outline, depth=0.5 * inch, name='Plate')
    return part


class TestB4EdgePredictorsReturnNoneForArcs:
    """Fails on b910120d: 5 guessed cap edges, side_3/side_4 that
    do not exist. #3235 — never guess names."""

    def test_cap_edge_keys_are_none(self):
        part = _dplate_no_holes()
        assert rs.predicted_cap_edge_keys(part, 'Plate.top') is None

    def test_edge_to_side_is_none(self):
        part = _dplate_no_holes()
        assert [rs.edge_index_to_side(part, 'Plate.top', i)
                for i in range(6)] == [None] * 6

    def test_fillet_neighbours_are_none(self):
        part = _dplate_no_holes()
        assert [rs.predicted_fillet_edge_faces(part, f'Plate.top.edge_{i}')
                for i in range(6)] == [None] * 6

    def test_lateral_cap_edge_is_none(self):
        part = _dplate_no_holes()
        assert [rs.lateral_cap_edge(part, f'Plate.side_{s}', 0)
                for s in range(6)] == [None] * 6

    def test_registry_has_lateral_not_side_n(self):
        part = _dplate_no_holes()
        names = {f.identifier for f in part._face_registry.all_faces()
                 if f.identifier.startswith('Plate')}
        assert 'Plate.lateral' in names
        assert not any(n.startswith('Plate.side_') for n in names)


# ── KR-A follow-ups ───────────────────────────────────────────────────────────


class TestFollowUpHoleInsideTheBulge:
    """A through-cut whose disc sits only in the arc bulge. A
    chord-only box misses it and `_cut_reaches_through` returns
    None (phantom floor)."""

    def test_through_cut_in_the_crown_names_no_floor(self):
        part = Part(name='bulge', material=Material.steel(),
                    units=UnitSystem(length=inch, angle=degree),
                    registry=ColorRegistry())
        zero = 0 * inch

        @part.sketch(part.XY_plane)
        def outline(sk):
            a = sk.point(zero, zero)
            b = sk.point(4 * inch, zero)
            c = sk.point(4 * inch, 3 * inch)
            d = sk.point(zero, 3 * inch)
            sk.line(a, b)
            sk.line(b, c)
            sk.line(c, d)
            sk.arc(sk.point(zero, 1.5 * inch), 1.5 * inch,
                   90 * degree, 180 * degree, name='crown')
            return sk

        part.extrude(outline, depth=0.5 * inch, name='Plate')
        top = part.offset_plane(part.XY_plane, offset=0.5 * inch)

        @part.sketch(top)
        def hole(sk):
            sk.circle(sk.point(-0.75 * inch, 1.5 * inch),
                      0.2 * inch, name='h')
            return sk

        part.cut_extrude(hole, depth=0.5 * inch, name='Through')
        assert _cut_reaches_through(
            part._feature_index['Through'], part) is True
        assert 'Through.bottom' not in _bottoms(part)


class TestFollowUpCwSeamCrossingBounds:
    def test_cw_crown_still_reaches_u_negative(self):
        part = _steel('cw')

        @part.sketch(part.XY_plane)
        def outline(sk):
            a = sk.point(0 * mm, 0 * mm)
            b = sk.point(100 * mm, 0 * mm)
            c = sk.point(100 * mm, 75 * mm)
            d = sk.point(0 * mm, 75 * mm)
            sk.line(a, b)
            sk.line(b, c)
            sk.line(c, d)
            # CW semicircle through −X (same bulge as the +r D-plate).
            sk.arc(sk.point(0 * mm, 37.5 * mm), 37.5 * mm,
                   270 * degree, -180 * degree, name='crown')
            return sk

        part.extrude(outline, depth=10 * mm, name='Plate')
        bounds = _outline_bounds(part._feature_index['Plate'], part)
        assert bounds[0] == pytest.approx(-0.0375, abs=1e-9)
        assert _outline_points(part._feature_index['Plate'], part) is None
