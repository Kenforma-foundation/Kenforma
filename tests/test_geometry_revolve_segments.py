"""
tests/test_geometry_revolve_segments.py
=======================================
``kenforma.geometry.revolve_segments`` — the ``.lateral_N`` ordering.

The rule is stated twice on purpose: in the function's docstring, for
whoever calls it, and in ``docs/face-binding-status.md`` §4a, for whoever
writes a ``.kendraw``. Two statements of one rule drift unless something
checks them against the code, which is what this file is for.

Why it is public at all: the propagator emits the names from this order
and the drawings binder asks the same function which segment
``lateral_N`` refers to. Index N has to mean one thing on both sides, so
the order cannot be re-derived independently — the same argument that
made ``annular_profile`` public.

The examples pinned below are the ones §4a names, so a change in either
place shows up here.

Run with:
    pytest tests/test_geometry_revolve_segments.py -v
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.color import ColorRegistry
from kenforma.geometry import revolve_segments
from kenforma.part import Material, Part
from kenforma.runner import KenformaRunner
from kenforma.units import UnitSystem, degree, mm


EXAMPLES = Path(__file__).parent.parent / 'examples'


def _revolve_node(part, name: str = None):
    for node in part._features:
        if node.kind in ('revolve', 'cut_revolve'):
            if name is None or node.name == name:
                return node
    raise AssertionError('no revolve feature in this part')


def _example(stem: str):
    result = KenformaRunner().run(str(EXAMPLES / f'{stem}.kenforma'))
    assert result.errors == [], result.errors
    return result.part


def _revolved(points, *, name: str = 'Body'):
    """A part with one revolve over the given (r, z) millimetre points."""
    part = Part(name='rev', units=UnitSystem(length=mm, angle=degree),
                material=Material.aluminum(), registry=ColorRegistry())

    @part.sketch(part.XZ_plane, name='profile')
    def profile(sk):
        sk.polyline([(r * mm, z * mm) for r, z in points], name='p')
        return sk

    part.revolve(profile, axis=part.axis.Z, angle=360 * degree, name=name)
    return part, _revolve_node(part, name)


# ── It is reachable where the docs say it is ─────────────────────────────────

class TestItIsPublic:

    def test_importable_from_the_package(self):
        from kenforma.geometry import revolve_segments as f
        assert callable(f)

    def test_it_is_in_dunder_all(self):
        import kenforma.geometry as g
        assert 'revolve_segments' in g.__all__

    def test_the_private_name_still_works(self):
        """Promotion does not break a caller that had reached through."""
        from kenforma.geometry._propagation import _revolve_segments
        part = _example('nozzle')
        node = _revolve_node(part)
        assert _revolve_segments(node, part) == revolve_segments(node, part)

    def test_the_binder_asks_the_public_one(self):
        """The reason it was promoted. Reading the module rather than
        the behaviour, because the behaviour is identical either way."""
        source = (Path(__file__).parent.parent / 'kenforma' / 'drawing'
                  / 'binding' / 'expected.py').read_text(encoding='utf-8')
        assert 'from kenforma.geometry import revolve_segments' in source
        assert '_propagation import _revolve_segments' not in source


# ── The numbering rule, against docs/face-binding-status.md §4a ──────────────

class TestTheNumberingRule:
    """Each test is one sentence of §4a."""

    def test_a_plain_profile_numbers_every_segment(self):
        # A closed 4-point box clear of the axis: 4 segments, 4 faces.
        part, node = _revolved([(10, 0), (20, 0), (20, 10), (10, 10)])
        assert len(revolve_segments(node, part)) == 4

    def test_a_segment_on_the_axis_is_skipped(self):
        """'a segment lying on the axis — both endpoints at radius zero
        — is the profile's return leg'."""
        part, node = _revolved([(0, 0), (10, 0), (10, 10), (0, 10)])
        assert len(revolve_segments(node, part)) == 3

    def test_a_zero_length_segment_is_skipped(self):
        """'a zero-length segment, two identical consecutive points'."""
        part, node = _revolved([(10, 0), (20, 0), (20, 0), (20, 10),
                                (10, 10)])
        assert len(revolve_segments(node, part)) == 4

    def test_the_numbering_is_dense(self):
        """'lateral_0 through lateral_{M-1} with no gaps'. The names the
        propagator emits are exactly 0..M-1, whatever was skipped."""
        part, node = _revolved([(0, 0), (10, 0), (10, 0), (10, 10),
                                (0, 10)], name='Dense')
        m = len(revolve_segments(node, part))
        laterals = sorted(f.identifier
                          for f in part._face_registry.all_faces()
                          if f.identifier.startswith('Dense.lateral_'))
        assert laterals == sorted(f'Dense.lateral_{i}' for i in range(m))

    def test_the_position_is_not_the_polyline_index(self):
        """The trap the docstring calls out: the tuple's first element
        is the index into the polyline, which runs ahead of the position
        wherever a segment was skipped."""
        part, node = _revolved([(0, 0), (10, 0), (10, 10), (0, 10)])
        segments = revolve_segments(node, part)
        # The on-axis return leg is polyline segment 3, so positions
        # 0,1,2 carry polyline indices 0,1,2 — and a profile that skips
        # early shows the divergence:
        part2, node2 = _revolved([(0, 0), (0, 5), (10, 5), (10, 10)])
        skipped = revolve_segments(node2, part2)
        assert [i for i, _ in segments] == [0, 1, 2]
        assert [i for i, _ in skipped][0] == 1     # position 0, index 1

    @staticmethod
    def _endpoints(part, node, position):
        """The (r, z) pair position N actually sweeps, in SI metres."""
        segments = revolve_segments(node, part)
        index = segments[position][0]
        sketch = part._feature_index[node.params['sketch']].params['sketch']
        polyline = next(iter(sketch._polylines.values()))
        pts = (getattr(polyline, 'points_si', None)
               or getattr(polyline, '_points_si'))
        return tuple(pts[index][:2]), tuple(pts[(index + 1) % len(pts)][:2])

    def test_walk_order_is_the_authoring_order(self):
        """'Reversing a profile therefore renumbers its faces.'

        Compared by the endpoints position 0 sweeps, not by the returned
        tuple: on a symmetric box both orders put polyline index 0 at
        position 0 with the same outer radius, so the tuples match while
        the faces do not. A .kendraw naming lateral_0 is pinned to the
        profile as authored, and this is the assertion that shows it.
        """
        points = [(10, 0), (30, 0), (30, 10), (10, 10)]
        fwd_part, forward = _revolved(points, name='Fwd')
        rev_part, reverse = _revolved(list(reversed(points)), name='Fwd')

        assert (self._endpoints(fwd_part, forward, 0)
                != self._endpoints(rev_part, reverse, 0))

    def test_the_same_profile_gives_the_same_answer_twice(self):
        """The control for the test above: the difference is the
        reversal, not run-to-run instability."""
        points = [(10, 0), (30, 0), (30, 10), (10, 10)]
        a_part, a = _revolved(points, name='Same')
        b_part, b = _revolved(points, name='Same')
        assert (self._endpoints(a_part, a, 0)
                == self._endpoints(b_part, b, 0))

    def test_the_second_element_is_the_segments_outer_radius(self):
        part, node = _revolved([(10, 0), (30, 0), (30, 10), (10, 10)])
        radii = [r for _, r in revolve_segments(node, part)]
        # SI metres: the profile reaches 30 mm.
        assert max(radii) == pytest.approx(0.030, rel=1e-9)

    def test_an_unreadable_profile_returns_none(self):
        """'Returns None when the profile is not a single closed
        polyline this can read' — and the propagator then falls back to
        the single unindexed .lateral."""
        part = Part(name='circ', units=UnitSystem(length=mm, angle=degree),
                    material=Material.aluminum(), registry=ColorRegistry())

        @part.sketch(part.XZ_plane, name='disc')
        def disc(sk):
            sk.circle(sk.point(20 * mm, 0 * mm, name='O'), 5 * mm, name='c')
            return sk

        part.revolve(disc, axis=part.axis.Z, angle=360 * degree, name='Ring')
        node = _revolve_node(part, 'Ring')
        assert revolve_segments(node, part) is None
        names = {f.identifier for f in part._face_registry.all_faces()}
        assert 'Ring.lateral' in names
        assert 'Ring.lateral_0' not in names


# ── The counts §4a quotes, against the shipped examples ──────────────────────

class TestTheExamplesTheDocsQuote:
    """§4a names three parts and their numbers. If an example's profile
    is re-authored, these fail here rather than making the document
    quietly wrong."""

    def test_nozzle_has_130_face_producing_segments(self):
        part = _example('nozzle')
        assert len(revolve_segments(_revolve_node(part), part)) == 130

    def test_and_its_last_name_is_lateral_129(self):
        part = _example('nozzle')
        laterals = [f.identifier for f in part._face_registry.all_faces()
                    if f.identifier.startswith('NozzleBody.lateral_')]
        indices = sorted(int(i.rsplit('_', 1)[1]) for i in laterals)
        assert indices[-1] == 129
        assert indices == list(range(130))

    def test_nozzles_profile_has_two_zero_length_segments(self):
        """132 points, 130 faces, and the difference is two zero-length
        segments — the sentence §4a uses to explain the gap."""
        part = _example('nozzle')
        node = _revolve_node(part)
        segments = revolve_segments(node, part)
        sketch = part._feature_index[node.params['sketch']].params['sketch']
        polyline = next(iter(sketch._polylines.values()))
        points = (getattr(polyline, 'points_si', None)
                  or getattr(polyline, '_points_si'))
        assert len(points) == 132
        assert len(points) - len(segments) == 2

    def test_coffee_mug_has_three(self):
        """'coffee_mug's 4-point profile has one axis segment, so it has
        three'."""
        part = _example('coffee_mug')
        node = _revolve_node(part)
        assert len(revolve_segments(node, part)) == 3

    def test_the_last_index_is_always_one_less_than_the_count(self):
        for stem in ('nozzle', 'coffee_mug'):
            part = _example(stem)
            node = _revolve_node(part)
            m = len(revolve_segments(node, part))
            prefix = f'{node.name}.lateral_'
            indices = sorted(int(f.identifier[len(prefix):])
                             for f in part._face_registry.all_faces()
                             if f.identifier.startswith(prefix))
            assert indices == list(range(m)), stem


# ── The deprecated alias ─────────────────────────────────────────────────────

class TestTheUnindexedAlias:

    def test_lateral_names_the_outermost_segment(self):
        """'.lateral (no index) remains as an alias for the outermost
        segment — the largest-radius one.'"""
        part = _example('nozzle')
        node = _revolve_node(part)
        segments = revolve_segments(node, part)
        widest = max(range(len(segments)), key=lambda i: segments[i][1])
        names = {f.identifier for f in part._face_registry.all_faces()}
        assert f'{node.name}.lateral' in names
        assert f'{node.name}.lateral_{widest}' in names


# ── Line-and-arc profiles (#4217) ────────────────────────────────────────────

def _line_arc_hub():
    import math

    part = Part(name='h', units=UnitSystem(length=mm, angle=degree),
                material=Material.aluminum(), registry=ColorRegistry())
    rc = 58.25
    cz = -32.0 + rc

    @part.sketch(part.XZ_plane, name='hub_profile')
    def hub_profile(sk):
        cx = 70.0
        a0 = math.degrees(math.atan2(0.0 - cz, 18.0 - cx)) % 360.0
        p0 = sk.point(10 * mm, 0 * mm, name='P0')
        p1 = sk.point(18 * mm, 0 * mm, name='P1')
        p2 = sk.point(70 * mm, -32 * mm, name='P2')
        p3 = sk.point(70 * mm, -40 * mm, name='P3')
        p4 = sk.point(10 * mm, -40 * mm, name='P4')
        c = sk.point(cx * mm, cz * mm, name='C')
        sk.line(p0, p1, name='L0')
        sk.arc(c, rc * mm, a0 * degree, (270.0 - a0) * degree, name='A')
        sk.line(p2, p3, name='L2')
        sk.line(p3, p4, name='L3')
        sk.line(p4, p0, name='L4')
        return sk
    part.revolve(hub_profile, axis=part.axis.Z, angle=360 * degree,
                 name='Hub')
    return part, _revolve_node(part, 'Hub')


class TestLineAndArcProfiles:
    """§4a line-and-arc numbering. Polyline profiles stay on the
    tests above; these are the closed line+arc chain."""

    def test_one_name_per_face_producing_segment(self):
        part, node = _line_arc_hub()
        segs = revolve_segments(node, part)
        assert segs is not None
        assert [i for i, _r in segs] == [0, 1, 2, 3, 4]
        names = {f.identifier for f in part._face_registry.all_faces()}
        assert {f'Hub.lateral_{i}' for i in range(5)} <= names
        assert 'Hub.lateral' in names

    def test_the_unindexed_alias_is_the_segment_that_stays_outermost(self):
        """Same (max, min) key as a polyline: the rim at r = 70 mm
        beats the arc that only *reaches* 70 mm."""
        part, node = _line_arc_hub()
        from kenforma.drawing.binding.expected import expected_attrs

        assert node is not None
        alias = expected_attrs(part.named_face('Hub.lateral'), part)
        rim = expected_attrs(part.named_face('Hub.lateral_2'), part)
        assert alias['kind'] == rim['kind'] == 'cylinder'
        assert alias['radius'] == pytest.approx(70.0, abs=1e-6)
        assert rim['radius'] == pytest.approx(70.0, abs=1e-6)

    def test_a_bulging_arc_reports_its_interior_extreme(self):
        part = Part(name='b', units=UnitSystem(length=mm, angle=degree),
                    material=Material.aluminum(), registry=ColorRegistry())

        @part.sketch(part.XZ_plane, name='bulge')
        def bulge(sk):
            a = sk.point(10 * mm, -10 * mm, name='A')
            b = sk.point(20 * mm, -10 * mm, name='B')
            c = sk.point(20 * mm, 0 * mm, name='C')
            d = sk.point(20 * mm, 10 * mm, name='D')
            e = sk.point(10 * mm, 10 * mm, name='E')
            sk.line(a, b, name='L0')
            sk.arc(c, 10 * mm, -90 * degree, 180 * degree, name='Arc')
            sk.line(d, e, name='L1')
            sk.line(e, a, name='L2')
            return sk
        part.revolve(bulge, axis=part.axis.Z, angle=360 * degree, name='B')
        segs = revolve_segments(_revolve_node(part, 'B'), part)
        assert segs is not None
        assert max(r for _i, r in segs) == pytest.approx(30.0e-3, abs=1e-6)
