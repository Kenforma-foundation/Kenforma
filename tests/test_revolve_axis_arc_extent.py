"""
tests/test_revolve_axis_arc_extent.py
=====================================
#4224 follow-ups (Kernel K5, Drawings FU1): pure-Python pins for how the
deprecated ``.lateral`` alias of a line-and-arc revolve ranks an arc
when the revolve axis is not the sketch's x = 0 line.

``_chain_axis_radius_extent`` gives each segment a ``(max_r, min_r)``
key measured from the real revolve axis. For an arc it also samples the
in-sweep extrema of the radius, and the min half of the key breaks ties
between segments that reach the same outer radius. Both behaviours were
only reachable through axis-Z or line-only profiles before, so dropping
either one for arcs passed every test.

Profiles are drawn on the XZ plane and revolved about X, so the radius
from the axis is the sketch's second coordinate, not its |x|. No OCC is
needed: the pins read ``expected_attrs`` only.

Mutants (each must fail at least one test here):
  K5  skip the in-sweep arc extrema (``for extreme in ():``)
  M1a arc branch returns ``(max, 0.0)`` (drops the arc's tie-break)
"""

from __future__ import annotations

from kenforma.drawing.binding import expected as _expected
from kenforma.part import Part
from kenforma.units import UnitSystem, degree, mm


def _attrs(part, ident):
    return _expected.expected_attrs(part.named_face(ident), part)


def _bulge_part():
    """Outermost segment is an arc that bulges past both its endpoints.

    About X the arc's ends sit at r = 30 mm but its sweep reaches
    r = 50 mm; the straight rim L2 stays at r = 40 mm. Sampling only the
    arc's ends would rank the rim first.
    """
    part = Part(name='bulge', units=UnitSystem('mm', 'degree'))

    @part.sketch(part.XZ_plane, name='bulge_profile')
    def bulge_profile(sk):
        p0 = sk.point(0 * mm, -10 * mm, name='P0')
        p1 = sk.point(60 * mm, -10 * mm, name='P1')
        p2 = sk.point(60 * mm, -40 * mm, name='P2')
        p3 = sk.point(40 * mm, -40 * mm, name='P3')
        p4 = sk.point(40 * mm, -30 * mm, name='P4')
        p5 = sk.point(0 * mm, -30 * mm, name='P5')
        c = sk.point(20 * mm, -30 * mm, name='C')
        sk.line(p0, p1, name='L0')
        sk.line(p1, p2, name='L1')
        sk.line(p2, p3, name='L2')
        sk.line(p3, p4, name='L3')
        sk.arc(c, 20 * mm, 180 * degree, 180 * degree, name='A')
        sk.line(p5, p0, name='L5')
        return sk
    part.revolve(bulge_profile, axis='X', angle=360 * degree, name='Hub')
    return part


def _tie_part():
    """An arc and a radial line both reach r = 50 mm about X.

    The arc never comes closer than r = 30 mm; the line L1 starts at
    r = 10 mm. The (max, min) key ranks the arc first on its min half.
    """
    part = Part(name='tie', units=UnitSystem('mm', 'degree'))

    @part.sketch(part.XZ_plane, name='tie_profile')
    def tie_profile(sk):
        p0 = sk.point(0 * mm, -10 * mm, name='P0')
        p1 = sk.point(60 * mm, -10 * mm, name='P1')
        p2 = sk.point(60 * mm, -50 * mm, name='P2')
        p3 = sk.point(40 * mm, -30 * mm, name='P3')
        p4 = sk.point(0 * mm, -30 * mm, name='P4')
        c = sk.point(60 * mm, -30 * mm, name='C')
        sk.line(p0, p1, name='L0')
        sk.line(p1, p2, name='L1')
        sk.arc(c, 20 * mm, 180 * degree, 90 * degree, name='A')
        sk.line(p3, p4, name='L3')
        sk.line(p4, p0, name='L4')
        return sk
    part.revolve(tie_profile, axis='X', angle=360 * degree, name='Hub')
    return part


def _lateral_twin(part):
    alias = _attrs(part, 'Hub.lateral')
    names = sorted(n.identifier for n in part.named_faces()
                   if n.identifier.startswith('Hub.lateral_'))
    return alias, [n for n in names if _attrs(part, n) == alias]


class TestArcBulgeAboutX:
    def test_alias_is_the_bulging_arc_torus(self):
        alias, twins = _lateral_twin(_bulge_part())
        assert alias['kind'] == 'torus', alias
        assert twins == ['Hub.lateral_4'], twins

    def test_rim_cylinder_is_not_the_alias(self):
        part = _bulge_part()
        rim = _attrs(part, 'Hub.lateral_2')
        assert rim['kind'] == 'cylinder', rim
        assert _attrs(part, 'Hub.lateral') != rim


class TestArcTieBreakAboutX:
    def test_alias_is_the_arc_not_the_radial_line(self):
        alias, twins = _lateral_twin(_tie_part())
        assert alias['kind'] == 'torus', alias
        assert twins == ['Hub.lateral_2'], twins

    def test_radial_line_reaches_the_same_radius(self):
        part = _tie_part()
        line = _attrs(part, 'Hub.lateral_1')
        assert line['kind'] != 'torus', line
        assert _attrs(part, 'Hub.lateral') != line
