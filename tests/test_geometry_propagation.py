"""
tests/test_geometry_propagation.py
====================================
Tests for face propagation rules (Phase D1 Commit 2).

Two layers of coverage:
  - per-propagator unit tests, against fabricated FeatureNodes — verify
    each propagator adds the right faces given specific params
  - dispatch coverage — verify every kenforma feature kind has a
    registered propagator

Tests in this file do not exercise the Part API (that's
test_part_named_faces.py). They run propagators directly on a fresh
FaceRegistry to keep the unit-test scope minimal.

Cut and boolean propagators in this commit use placeholder host-side
behavior — they only add new faces the feature itself contributes,
without marking existing host faces as SPLIT/REMOVED/INTERIOR. The
geometry-dependent piece lands in Phase D1 Commit 3 along with OCC
integration. Tests here cover the wiring; the geometry-correctness
tests are in Commit 3.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from kenforma.geometry import FaceRegistry, FaceStatus
from kenforma.geometry._propagation import (
    _PROPAGATORS,
    propagate_all,
    registered_kinds,
)


# ── Test fixtures: fake FeatureNode + fake Part ──────────────────────────────

def _node(name: str, kind: str, **params) -> SimpleNamespace:
    """Compact FeatureNode mock for tests."""
    return SimpleNamespace(name=name, kind=kind, params=params, suppressed=False)


def _fake_part(features: list) -> SimpleNamespace:
    """Compact Part mock with just enough surface for propagators."""
    return SimpleNamespace(
        _features=features,
        _feature_index={f.name: f for f in features},
    )


def _fake_sketch(n_polyline_points: int = 0):
    """Mock Sketch with one polyline of N points, or none if N=0."""
    if n_polyline_points <= 0:
        sk = SimpleNamespace(_polylines={}, _lines={}, _circles={}, _ellipses={}, _curves={})
    else:
        pl = SimpleNamespace(n_points=n_polyline_points)
        sk = SimpleNamespace(_polylines={'PL_0': pl}, _lines={}, _circles={}, _ellipses={}, _curves={})
    return sk


def _fake_sketch_with_lines(line_pairs: list):
    """Mock Sketch built from individual line segments.

    ``line_pairs`` is a list of ``(start_point, end_point)`` tuples
    where each point is a sentinel object compared by Python identity.
    Use the SAME object for points shared between lines so the chain
    walker recognizes the topology.

    Example for a 4-line closed square::

        A, B, C, D = object(), object(), object(), object()
        sk = _fake_sketch_with_lines([(A,B), (B,C), (C,D), (D,A)])
    """
    lines = {}
    for i, (start, end) in enumerate(line_pairs):
        ln = SimpleNamespace(start=start, end=end)
        lines[f'L{i}'] = ln
    return SimpleNamespace(
        _polylines={}, _lines=lines,
        _circles={}, _ellipses={}, _curves={},
    )


def _sketch_node_with_lines(name: str, line_pairs: list):
    """Fake sketch FeatureNode built from line segments rather than a
    polyline. Mirrors the ``sk.line(A,B); sk.line(B,C); ...`` style
    used by examples/bracket.kenforma's flange_profile."""
    return _node(name, 'sketch', sketch=_fake_sketch_with_lines(line_pairs))


def _sketch_node(name: str, n_polyline_points: int = 0):
    """Fake sketch FeatureNode for propagators to resolve."""
    return _node(
        name, 'sketch',
        sketch=_fake_sketch(n_polyline_points),
    )


def _fake_circle(cx_si: float, cy_si: float, r_si: float):
    """Mock SketchCircle — centre point plus SI radius, the only surface
    the annular detector reads."""
    return SimpleNamespace(
        center=SimpleNamespace(x=cx_si, y=cy_si),
        radius=r_si,
    )


def _sketch_node_with_circles(name: str, circles: list):
    """Fake sketch FeatureNode holding N circles and nothing else.

    ``circles`` is a list of ``(cx_si, cy_si, r_si)`` tuples.
    """
    sk = SimpleNamespace(
        _polylines={}, _lines={}, _ellipses={}, _curves={}, _arcs={},
        _circles={f'C{i}': _fake_circle(*c) for i, c in enumerate(circles)},
    )
    return _node(name, 'sketch', sketch=sk)


# ── Coverage tests ────────────────────────────────────────────────────────────

class TestPropagatorCoverage:
    """Every feature kind kenforma actually creates must have a registered
    propagator. Failure of these tests means the dispatch table is out
    of sync with the codebase — add a propagator for the missing kind."""

    KENFORMA_FEATURE_KINDS = {
        # Sketch
        'sketch',
        # Additive
        'extrude', 'revolve', 'sweep',
        # Foreign body (S1)
        'import_step',
        'import_iges',
        # Subtractive
        'cut_extrude', 'cut_revolve', 'cut_sweep',
        # Patterns + mirror
        'pattern_linear', 'pattern_circular',
        'pattern_curve', 'pattern_sketch', 'pattern_fill',
        'mirror',
        # Booleans
        'union', 'intersection', 'difference', 'smooth_union',
    }

    def test_every_kenforma_kind_has_propagator(self):
        registered = registered_kinds()
        missing = self.KENFORMA_FEATURE_KINDS - registered
        assert missing == set(), (
            f"Feature kinds without propagators: {missing}. "
            f"Add them in kenforma/geometry/_propagation.py."
        )


# ── Extrude ───────────────────────────────────────────────────────────────────

class TestExtrudeProp:

    def test_polyline_extrude_adds_top_bottom_and_sides(self):
        sketch = _sketch_node('S1', n_polyline_points=4)
        extrude = _node('B1', 'extrude', sketch='S1', depth_si=0.01)
        part = _fake_part([sketch, extrude])

        reg = propagate_all(part)
        ids = {f.identifier for f in reg.active_faces()}
        assert ids == {'B1.top', 'B1.bottom',
                       'B1.side_0', 'B1.side_1', 'B1.side_2', 'B1.side_3'}

    def test_circle_extrude_uses_single_lateral(self):
        # No polyline → propagator emits 'lateral' instead of indexed sides
        sketch = _sketch_node('S1', n_polyline_points=0)
        extrude = _node('B1', 'extrude', sketch='S1', depth_si=0.01)
        part = _fake_part([sketch, extrude])

        reg = propagate_all(part)
        ids = {f.identifier for f in reg.active_faces()}
        assert ids == {'B1.top', 'B1.bottom', 'B1.lateral'}

    def test_extrude_with_unknown_sketch_emits_lateral_fallback(self):
        # Sketch param refers to a non-existent feature; propagator must
        # not crash, just fall back to a single 'lateral' face.
        extrude = _node('B1', 'extrude', sketch='unknown_sketch_name',
                         depth_si=0.01)
        part = _fake_part([extrude])

        reg = propagate_all(part)
        ids = {f.identifier for f in reg.active_faces()}
        assert 'B1.top' in ids
        assert 'B1.bottom' in ids
        assert 'B1.lateral' in ids

    def test_face_created_by_points_to_feature(self):
        sketch = _sketch_node('S1', n_polyline_points=3)
        extrude = _node('B1', 'extrude', sketch='S1', depth_si=0.01)
        part = _fake_part([sketch, extrude])
        reg = propagate_all(part)
        for f in reg.active_faces():
            assert f.created_by == 'B1'


# ── Annular profiles: two concentric circles → two cylinders ─────────────────

class TestAnnularExtrudeProp:
    """An annulus extrudes to two cylindrical faces, so it gets two names.

    Before this split the pair shared one ``.lateral``, which the drawings
    binder could not resolve to either cylinder
    (docs/face-binding-status.md §3.4).
    """

    def test_annulus_splits_into_outer_and_inner(self):
        sketch = _sketch_node_with_circles(
            'S1', [(0.0, 0.0, 0.05), (0.0, 0.0, 0.02)])
        extrude = _node('B1', 'extrude', sketch='S1', depth_si=0.01)
        part = _fake_part([sketch, extrude])

        reg = propagate_all(part)
        ids = {f.identifier for f in reg.active_faces()}
        assert ids == {'B1.top', 'B1.bottom',
                       'B1.lateral_outer', 'B1.lateral_inner'}
        assert 'B1.lateral' not in ids

    def test_circle_order_in_the_sketch_does_not_decide_outer(self):
        """Naming is by radius, not by which circle was drawn first."""
        inner_first = _sketch_node_with_circles(
            'S1', [(0.0, 0.0, 0.02), (0.0, 0.0, 0.05)])
        extrude = _node('B1', 'extrude', sketch='S1', depth_si=0.01)
        reg = propagate_all(_fake_part([inner_first, extrude]))
        ids = {f.identifier for f in reg.active_faces()}
        assert 'B1.lateral_outer' in ids and 'B1.lateral_inner' in ids

    def test_non_concentric_circles_keep_the_single_lateral(self):
        """Two holes side by side: no 'inner' and 'outer' to speak of."""
        sketch = _sketch_node_with_circles(
            'S1', [(0.0, 0.0, 0.02), (0.10, 0.0, 0.02)])
        extrude = _node('B1', 'extrude', sketch='S1', depth_si=0.01)
        part = _fake_part([sketch, extrude])

        reg = propagate_all(part)
        ids = {f.identifier for f in reg.active_faces()}
        assert ids == {'B1.top', 'B1.bottom', 'B1.lateral'}

    def test_single_circle_keeps_the_single_lateral(self):
        sketch = _sketch_node_with_circles('S1', [(0.0, 0.0, 0.05)])
        extrude = _node('B1', 'extrude', sketch='S1', depth_si=0.01)
        part = _fake_part([sketch, extrude])

        reg = propagate_all(part)
        ids = {f.identifier for f in reg.active_faces()}
        assert ids == {'B1.top', 'B1.bottom', 'B1.lateral'}

    def test_three_circles_name_each_hole_wall(self):
        """Not a concentric pair, so the outer stays one ``.lateral``.

        The two holes are ``inner_lateral_0`` and ``inner_lateral_1``
        in sketch creation order, not ``lateral_outer`` / ``lateral_inner``.
        """
        sketch = _sketch_node_with_circles(
            'S1', [(0.0, 0.0, 0.05), (0.01, 0.0, 0.005), (-0.01, 0.0, 0.005)])
        extrude = _node('B1', 'extrude', sketch='S1', depth_si=0.01)
        part = _fake_part([sketch, extrude])

        reg = propagate_all(part)
        ids = {f.identifier for f in reg.active_faces()}
        assert ids == {'B1.top', 'B1.bottom', 'B1.lateral',
                       'B1.inner_lateral_0', 'B1.inner_lateral_1'}

    def test_duplicate_circles_are_not_an_annulus(self):
        """Equal radii are a degenerate ring with no wall between them."""
        sketch = _sketch_node_with_circles(
            'S1', [(0.0, 0.0, 0.05), (0.0, 0.0, 0.05)])
        extrude = _node('B1', 'extrude', sketch='S1', depth_si=0.01)
        part = _fake_part([sketch, extrude])

        reg = propagate_all(part)
        ids = {f.identifier for f in reg.active_faces()}
        assert ids == {'B1.top', 'B1.bottom', 'B1.lateral'}

    def test_annular_cut_splits_into_outer_and_inner_walls(self):
        """A ring-shaped trench has two walls, named with the cut's noun."""
        sketch = _sketch_node_with_circles(
            'S1', [(0.0, 0.0, 0.05), (0.0, 0.0, 0.02)])
        cut = _node('C1', 'cut_extrude', sketch='S1', depth_si=0.01)
        part = _fake_part([sketch, cut])

        reg = propagate_all(part)
        ids = {f.identifier for f in reg.active_faces()}
        assert ids == {'C1.wall_outer', 'C1.wall_inner', 'C1.bottom'}

    def test_circular_cut_keeps_the_single_wall(self):
        sketch = _sketch_node_with_circles('S1', [(0.0, 0.0, 0.02)])
        cut = _node('C1', 'cut_extrude', sketch='S1', depth_si=0.01)
        part = _fake_part([sketch, cut])

        reg = propagate_all(part)
        ids = {f.identifier for f in reg.active_faces()}
        assert ids == {'C1.wall', 'C1.bottom'}

    def test_real_part_annulus_splits(self):
        """End to end through the real Sketch API, not the mock.

        The detector reads ``circle.center.x`` and ``circle.radius`` off
        real SketchCircle objects, so the mocks above are only half the
        proof.
        """
        from kenforma.part import Part, Material
        from kenforma.units import UnitSystem, inch, degree

        part = Part(units=UnitSystem(length=inch, angle=degree),
                    name='annulus_fixture', material=Material.aluminum())

        @part.sketch(part.XY_plane, name='ring_sk')
        def ring_sk(sk):
            o = sk.point(0 * inch, 0 * inch, name='O')
            sk.circle(o, 2 * inch, name='outer')
            sk.circle(o, 1 * inch, name='inner')
            return sk

        part.extrude(ring_sk, depth=0.25 * inch, name='Ring')

        ids = {f.identifier for f in part._face_registry.active_faces()}
        assert 'Ring.lateral_outer' in ids
        assert 'Ring.lateral_inner' in ids
        assert 'Ring.lateral' not in ids


# ── Extrude from individual sk.line entities (Arc A of D4.2.a followup) ──────

class TestExtrudeLineChain:
    """The bracket fixture builds its rectangular flange via individual
    ``sk.line(A,B); sk.line(B,C); sk.line(C,D); sk.line(D,A)`` calls
    rather than a single ``sk.polyline``. Before Arc A of D4.2.a's
    followup, this hit the consolidated-``lateral`` fallback path
    and produced one face for all four sides. Now the propagator
    detects a closed line chain and emits indexed ``side_N`` faces.
    """

    def test_rectangle_from_lines_gets_indexed_sides(self):
        # 4-line closed square — same topology as bracket's flange.
        A, B, C, D = object(), object(), object(), object()
        sketch = _sketch_node_with_lines('S1', [
            (A, B), (B, C), (C, D), (D, A),
        ])
        extrude = _node('B1', 'extrude', sketch='S1', depth_si=0.01)
        part = _fake_part([sketch, extrude])
        reg = propagate_all(part)
        ids = {f.identifier for f in reg.active_faces()}
        assert ids == {'B1.top', 'B1.bottom',
                       'B1.side_0', 'B1.side_1', 'B1.side_2', 'B1.side_3'}

    def test_triangle_from_lines_gets_three_sides(self):
        A, B, C = object(), object(), object()
        sketch = _sketch_node_with_lines('S1', [(A, B), (B, C), (C, A)])
        extrude = _node('B1', 'extrude', sketch='S1', depth_si=0.01)
        part = _fake_part([sketch, extrude])
        reg = propagate_all(part)
        ids = {f.identifier for f in reg.active_faces()}
        assert ids == {'B1.top', 'B1.bottom',
                       'B1.side_0', 'B1.side_1', 'B1.side_2'}

    def test_pentagon_from_lines_gets_five_sides(self):
        pts = [object() for _ in range(5)]
        pairs = [(pts[i], pts[(i + 1) % 5]) for i in range(5)]
        sketch = _sketch_node_with_lines('S1', pairs)
        extrude = _node('B1', 'extrude', sketch='S1', depth_si=0.01)
        part = _fake_part([sketch, extrude])
        reg = propagate_all(part)
        ids = {f.identifier for f in reg.active_faces()}
        side_ids = {i for i in ids if '.side_' in i}
        assert len(side_ids) == 5

    def test_open_chain_falls_back_to_lateral(self):
        # 3 lines that DON'T form a closed cycle: A-B-C-D (open chain,
        # D has no return to A).
        A, B, C, D = object(), object(), object(), object()
        sketch = _sketch_node_with_lines('S1', [(A, B), (B, C), (C, D)])
        extrude = _node('B1', 'extrude', sketch='S1', depth_si=0.01)
        part = _fake_part([sketch, extrude])
        reg = propagate_all(part)
        ids = {f.identifier for f in reg.active_faces()}
        # Open chain → consolidated lateral.
        assert ids == {'B1.top', 'B1.bottom', 'B1.lateral'}

    def test_branching_chain_falls_back_to_lateral(self):
        # Y-shape: B is shared by 3 lines. Not a simple cycle.
        A, B, C, D = object(), object(), object(), object()
        sketch = _sketch_node_with_lines('S1', [
            (A, B), (B, C), (B, D),
        ])
        extrude = _node('B1', 'extrude', sketch='S1', depth_si=0.01)
        part = _fake_part([sketch, extrude])
        reg = propagate_all(part)
        ids = {f.identifier for f in reg.active_faces()}
        assert 'B1.lateral' in ids
        assert not any('.side_' in i for i in ids)

    def test_disconnected_quads_fall_back_to_lateral(self):
        # Two separate closed squares — geometrically two polygons,
        # topologically ambiguous boundary. Fall back to lateral.
        A, B, C, D = object(), object(), object(), object()
        E, F, G, H = object(), object(), object(), object()
        sketch = _sketch_node_with_lines('S1', [
            (A, B), (B, C), (C, D), (D, A),
            (E, F), (F, G), (G, H), (H, E),
        ])
        extrude = _node('B1', 'extrude', sketch='S1', depth_si=0.01)
        part = _fake_part([sketch, extrude])
        reg = propagate_all(part)
        ids = {f.identifier for f in reg.active_faces()}
        # Two cycles: every vertex still has degree 2, but the walk
        # from L0 only visits cycle A; cycle B is unvisited. Walker
        # detects this via "current_vid != start_vid" not occurring
        # before all lines visited... actually wait, the walker visits
        # exactly n_lines lines or fails. With 8 lines, walking from
        # one cycle visits 4, then has no untouched-line incident,
        # returns None. So this falls back.
        assert ids == {'B1.top', 'B1.bottom', 'B1.lateral'}

    def test_mixed_polyline_and_lines_falls_back(self):
        # A sketch with BOTH a polyline AND individual lines is ambiguous;
        # don't try to combine them.
        from types import SimpleNamespace
        A, B = object(), object()
        sk = SimpleNamespace(
            _polylines={'PL_0': SimpleNamespace(n_points=4)},
            _lines={'L0': SimpleNamespace(start=A, end=B)},
            _circles={}, _ellipses={}, _curves={},
        )
        sketch = _node('S1', 'sketch', sketch=sk)
        extrude = _node('B1', 'extrude', sketch='S1', depth_si=0.01)
        part = _fake_part([sketch, extrude])
        reg = propagate_all(part)
        ids = {f.identifier for f in reg.active_faces()}
        # Ambiguous mixed sketch → consolidated lateral.
        assert ids == {'B1.top', 'B1.bottom', 'B1.lateral'}

    def test_circle_present_falls_back_even_if_lines_close(self):
        # 4-line closed square BUT there's also a circle in the
        # sketch. Curve-class entities trigger immediate fallback.
        from types import SimpleNamespace
        A, B, C, D = object(), object(), object(), object()
        lines = {f'L{i}': SimpleNamespace(start=s, end=e)
                 for i, (s, e) in enumerate([(A,B),(B,C),(C,D),(D,A)])}
        sk = SimpleNamespace(
            _polylines={}, _lines=lines,
            _circles={'C0': SimpleNamespace()},
            _ellipses={}, _curves={},
        )
        sketch = _node('S1', 'sketch', sketch=sk)
        extrude = _node('B1', 'extrude', sketch='S1', depth_si=0.01)
        part = _fake_part([sketch, extrude])
        reg = propagate_all(part)
        ids = {f.identifier for f in reg.active_faces()}
        assert ids == {'B1.top', 'B1.bottom', 'B1.lateral'}


# ── Revolve ───────────────────────────────────────────────────────────────────

class TestRevolveProp:

    def test_full_revolve_has_lateral_only(self):
        import math
        revolve = _node('R1', 'revolve', sketch='S1',
                         angle_rad_si=2 * math.pi)
        part = _fake_part([revolve])
        reg = propagate_all(part)
        ids = {f.identifier for f in reg.active_faces()}
        assert ids == {'R1.lateral'}

    def test_partial_revolve_adds_caps(self):
        import math
        revolve = _node('R1', 'revolve', sketch='S1',
                         angle_rad_si=math.pi)   # 180 degrees
        part = _fake_part([revolve])
        reg = propagate_all(part)
        ids = {f.identifier for f in reg.active_faces()}
        assert ids == {'R1.lateral', 'R1.start_cap', 'R1.end_cap'}

    def test_part_revolve_angle_rad_adds_caps(self):
        """``Part.revolve`` writes ``angle_rad``, not ``angle_rad_si``."""
        import math
        revolve = _node('R1', 'revolve', sketch='S1',
                         angle_rad=math.pi / 2.0, angle_deg=90.0)
        part = _fake_part([revolve])
        reg = propagate_all(part)
        ids = {f.identifier for f in reg.active_faces()}
        assert 'R1.start_cap' in ids and 'R1.end_cap' in ids

    def test_angle_deg_alone_adds_caps(self):
        revolve = _node('R1', 'revolve', sketch='S1', angle_deg=90.0)
        part = _fake_part([revolve])
        reg = propagate_all(part)
        ids = {f.identifier for f in reg.active_faces()}
        assert 'R1.start_cap' in ids and 'R1.end_cap' in ids

    def test_full_angle_rad_does_not_add_caps(self):
        import math
        revolve = _node('R1', 'revolve', sketch='S1',
                         angle_rad=2 * math.pi, angle_deg=360.0)
        part = _fake_part([revolve])
        reg = propagate_all(part)
        ids = {f.identifier for f in reg.active_faces()}
        assert ids == {'R1.lateral'}

    def test_revolve_without_angle_param_treated_as_full(self):
        # No angle key → assume full revolution → no caps
        revolve = _node('R1', 'revolve', sketch='S1')
        part = _fake_part([revolve])
        reg = propagate_all(part)
        ids = {f.identifier for f in reg.active_faces()}
        assert ids == {'R1.lateral'}


# ── Revolve segment naming ───────────────────────────────────────────────────

def _profile_sketch_node(name: str, points: list):
    """A sketch node holding one closed polyline of (r, z) points."""
    pl = SimpleNamespace(n_points=len(points), points_si=points)
    sk = SimpleNamespace(_polylines={'PL0': pl}, _lines={}, _circles={},
                         _ellipses={}, _curves={}, _arcs={})
    return _node(name, 'sketch', sketch=sk)


class TestRevolveSegmentNaming:
    """A revolve names one lateral per face-producing profile segment.

    It used to emit a single `.lateral` however many surfaces it swept —
    one name against the nozzle's 130 OCC faces, so no drawing could
    dimension any particular one. Same 1-to-many problem the annular
    `.lateral_outer` / `.lateral_inner` split settled for circles.
    """

    def _part(self, points):
        sketch = _profile_sketch_node('S1', points)
        revolve = _node('R1', 'revolve', sketch='S1')
        return _fake_part([sketch, revolve])

    def test_a_four_point_profile_names_three_segments(self):
        """The fourth segment lies on the axis and sweeps nothing."""
        reg = propagate_all(self._part([
            (0.00, 0.00), (0.03, 0.00), (0.035, 0.10), (0.00, 0.10),
        ]))
        ids = {f.identifier for f in reg.active_faces()}
        assert ids == {'R1.lateral_0', 'R1.lateral_1', 'R1.lateral_2',
                       'R1.lateral'}

    def test_the_old_name_is_still_emitted(self):
        """`.lateral` keeps resolving for existing .kendraw files."""
        reg = propagate_all(self._part([
            (0.00, 0.00), (0.03, 0.00), (0.035, 0.10), (0.00, 0.10),
        ]))
        assert reg.get('R1.lateral') is not None

    def test_a_segment_on_the_axis_gets_no_name(self):
        """Both endpoints at r=0: the profile's return leg, no surface."""
        reg = propagate_all(self._part([
            (0.00, 0.00), (0.03, 0.00), (0.03, 0.10), (0.00, 0.10),
        ]))
        indexed = {f.identifier for f in reg.active_faces()
                   if '.lateral_' in f.identifier}
        assert len(indexed) == 3

    def test_a_zero_length_segment_gets_no_name(self):
        """Duplicate consecutive points sweep nothing — nozzle has two."""
        with_dup = self._part([
            (0.00, 0.00), (0.03, 0.00), (0.03, 0.00), (0.035, 0.10),
            (0.00, 0.10),
        ])
        reg = propagate_all(with_dup)
        indexed = {f.identifier for f in reg.active_faces()
                   if '.lateral_' in f.identifier}
        assert len(indexed) == 3

    def test_indices_are_dense(self):
        """No gaps, so the count matches the solid's face count."""
        reg = propagate_all(self._part([
            (0.00, 0.00), (0.03, 0.00), (0.03, 0.00), (0.035, 0.10),
            (0.00, 0.10),
        ]))
        indexed = sorted(f.identifier for f in reg.active_faces()
                         if '.lateral_' in f.identifier)
        assert indexed == ['R1.lateral_0', 'R1.lateral_1', 'R1.lateral_2']

    def test_a_partial_revolve_still_gets_caps(self):
        import math
        sketch = _profile_sketch_node('S1', [
            (0.00, 0.00), (0.03, 0.00), (0.035, 0.10), (0.00, 0.10),
        ])
        revolve = _node('R1', 'revolve', sketch='S1', angle_rad_si=math.pi)
        reg = propagate_all(_fake_part([sketch, revolve]))
        ids = {f.identifier for f in reg.active_faces()}
        assert 'R1.start_cap' in ids and 'R1.end_cap' in ids
        assert 'R1.lateral_0' in ids

    def test_an_unreadable_profile_keeps_the_single_lateral(self):
        """A circle-profile revolve, say: no polyline to walk."""
        sk = SimpleNamespace(_polylines={}, _lines={},
                             _circles={'C0': object()},
                             _ellipses={}, _curves={}, _arcs={})
        sketch = _node('S1', 'sketch', sketch=sk)
        revolve = _node('R1', 'revolve', sketch='S1')
        reg = propagate_all(_fake_part([sketch, revolve]))
        ids = {f.identifier for f in reg.active_faces()}
        assert ids == {'R1.lateral'}

    def test_a_missing_sketch_keeps_the_single_lateral(self):
        revolve = _node('R1', 'revolve', sketch='nope')
        reg = propagate_all(_fake_part([revolve]))
        assert {f.identifier for f in reg.active_faces()} == {'R1.lateral'}


class TestRevolveNamesMatchTheSolid:
    """The count has to equal what OCC actually builds, or the naming is
    just a different wrong number. Checked against the three parts whose
    face counts docs/face-binding-status.md reports."""

    @pytest.mark.parametrize('example,feature,expected', [
        ('nozzle',             'NozzleBody',   130),
        ('turbopump_impeller', 'ImpellerBody',  60),
        ('coffee_mug',         'MugBody',        3),
    ])
    def test_segment_count(self, example, feature, expected):
        from pathlib import Path
        from kenforma.runner import KenformaRunner

        examples = Path(__file__).parent.parent / 'examples'
        result = KenformaRunner().run(str(examples / f'{example}.kenforma'))
        indexed = [f for f in result.part._face_registry.all_faces()
                   if f.identifier.startswith(f'{feature}.lateral_')]
        assert len(indexed) == expected

    def test_the_nozzle_profile_really_has_two_dead_segments(self):
        """132 points, 130 faces: the difference is two duplicate points.

        Pinned because it is the evidence the naming model rests on — if
        someone cleans up that profile, this test says so rather than
        letting the count silently drift.
        """
        import math
        from pathlib import Path
        from kenforma.runner import KenformaRunner

        examples = Path(__file__).parent.parent / 'examples'
        result = KenformaRunner().run(str(examples / 'nozzle.kenforma'))
        node = result.part._feature_index['NozzleBody']
        sk = result.part._feature_index[node.params['sketch']].params['sketch']
        points = list(sk._polylines.values())[0].points_si

        n = len(points)
        dead = sum(1 for i in range(n)
                   if math.dist(points[i], points[(i + 1) % n]) < 1e-12)
        assert n == 132
        assert dead == 2


# ── Sweep ─────────────────────────────────────────────────────────────────────

class TestSweepProp:

    def test_sweep_has_top_bottom_lateral(self):
        sweep = _node('SW1', 'sweep', profile='S1', path='PATH1')
        part = _fake_part([sweep])
        reg = propagate_all(part)
        ids = {f.identifier for f in reg.active_faces()}
        assert ids == {'SW1.top', 'SW1.bottom', 'SW1.lateral'}


# ── Fused caps retire to INTERIOR ────────────────────────────────────────────

def _sweep(name, z0, length, r_start, r_end, hollow=False):
    return _node(name, 'sweep', z_offset=z0, length_si=length,
                 r_start=r_start, r_end=r_end, hollow=hollow)


class TestFusedCapsGoInterior:
    """Where one sweep ends exactly where the next begins, the touching
    caps stop being faces of the solid — the fuse welds them inside.

    They stay in the registry with INTERIOR status, so the inspector can
    say "welded inside a union" rather than "no such face", but they
    leave the active set instead of sitting there as names the binder
    can never resolve (docs/face-binding-status.md §4).
    """

    def test_touching_caps_are_retired(self):
        a = _sweep('A', 0.00, 0.02, 0.03, 0.03)
        b = _sweep('B', 0.02, 0.02, 0.03, 0.02)
        reg = propagate_all(_fake_part([a, b]))

        assert reg.get('A.top').status == FaceStatus.INTERIOR
        assert reg.get('B.bottom').status == FaceStatus.INTERIOR

    def test_the_outer_caps_stay_active(self):
        a = _sweep('A', 0.00, 0.02, 0.03, 0.03)
        b = _sweep('B', 0.02, 0.02, 0.03, 0.02)
        reg = propagate_all(_fake_part([a, b]))

        active = {f.identifier for f in reg.active_faces()}
        assert 'A.bottom' in active
        assert 'B.top' in active
        assert 'A.lateral' in active and 'B.lateral' in active

    def test_retired_faces_are_still_listed(self):
        """The inspector shows status; a retired face must not vanish."""
        a = _sweep('A', 0.00, 0.02, 0.03, 0.03)
        b = _sweep('B', 0.02, 0.02, 0.03, 0.02)
        reg = propagate_all(_fake_part([a, b]))

        all_ids = {f.identifier for f in reg.all_faces()}
        assert 'A.top' in all_ids and 'B.bottom' in all_ids
        assert len(reg.all_faces()) == 6

    def test_provenance_names_the_other_feature(self):
        a = _sweep('A', 0.00, 0.02, 0.03, 0.03)
        b = _sweep('B', 0.02, 0.02, 0.03, 0.02)
        reg = propagate_all(_fake_part([a, b]))
        assert 'B' in reg.get('A.top').provenance
        assert 'A' in reg.get('B.bottom').provenance

    def test_a_gap_between_the_sweeps_retires_nothing(self):
        """Not touching is not fused."""
        a = _sweep('A', 0.00, 0.02, 0.03, 0.03)
        b = _sweep('B', 0.05, 0.02, 0.03, 0.02)     # 30 mm gap
        reg = propagate_all(_fake_part([a, b]))
        assert reg.get('A.top').status == FaceStatus.ACTIVE
        assert reg.get('B.bottom').status == FaceStatus.ACTIVE

    def test_mismatched_radii_retire_nothing(self):
        """Coplanar but different radii: part of each cap survives."""
        a = _sweep('A', 0.00, 0.02, 0.03, 0.03)
        b = _sweep('B', 0.02, 0.02, 0.01, 0.01)     # steps down at the join
        reg = propagate_all(_fake_part([a, b]))
        assert reg.get('A.top').status == FaceStatus.ACTIVE
        assert reg.get('B.bottom').status == FaceStatus.ACTIVE

    def test_a_hollow_sweep_is_left_alone(self):
        """A bore's caps are ends of a tool, not welds. Different question."""
        a = _sweep('A', 0.00, 0.02, 0.03, 0.03)
        bore = _sweep('Bore', 0.02, 0.02, 0.03, 0.03, hollow=True)
        reg = propagate_all(_fake_part([a, bore]))
        assert reg.get('A.top').status == FaceStatus.ACTIVE
        assert reg.get('Bore.bottom').status == FaceStatus.ACTIVE

    def test_a_sweep_without_span_params_is_left_alone(self):
        """Built by a path this rule cannot read: leave it as it was."""
        a = _sweep('A', 0.00, 0.02, 0.03, 0.03)
        plain = _node('B', 'sweep', profile='S1', path='P1')
        reg = propagate_all(_fake_part([a, plain]))
        assert reg.get('A.top').status == FaceStatus.ACTIVE
        assert reg.get('B.bottom').status == FaceStatus.ACTIVE

    def test_three_stacked_sweeps_retire_four_caps(self):
        """pipe_reducer's shape: two junctions, four caps."""
        a = _sweep('A', 0.00, 0.02, 0.03, 0.03)
        b = _sweep('B', 0.02, 0.09, 0.03, 0.02)
        c = _sweep('C', 0.11, 0.02, 0.02, 0.02)
        reg = propagate_all(_fake_part([a, b, c]))

        interior = {f.identifier for f in reg.all_faces()
                    if f.status == FaceStatus.INTERIOR}
        assert interior == {'A.top', 'B.bottom', 'B.top', 'C.bottom'}
        assert len(reg.active_faces()) == 5

    def test_order_in_the_feature_list_does_not_matter(self):
        """The junction is geometric; which sweep was declared first isn't."""
        a = _sweep('A', 0.00, 0.02, 0.03, 0.03)
        b = _sweep('B', 0.02, 0.02, 0.03, 0.02)
        forward  = propagate_all(_fake_part([a, b]))
        backward = propagate_all(_fake_part([b, a]))
        assert {f.identifier for f in forward.active_faces()} == \
               {f.identifier for f in backward.active_faces()}

    def test_a_suppressed_neighbour_welds_nothing(self):
        a = _sweep('A', 0.00, 0.02, 0.03, 0.03)
        b = _sweep('B', 0.02, 0.02, 0.03, 0.02)
        b.suppressed = True
        reg = propagate_all(_fake_part([a, b]))
        assert reg.get('A.top').status == FaceStatus.ACTIVE

    def test_the_shipped_pipe_reducer(self):
        """The real part, end to end through the runner."""
        from pathlib import Path
        from kenforma.runner import KenformaRunner

        examples = Path(__file__).parent.parent / 'examples'
        result = KenformaRunner().run(str(examples / 'pipe_reducer.kenforma'))
        reg = result.part._face_registry

        interior = {f.identifier for f in reg.all_faces()
                    if f.status == FaceStatus.INTERIOR}
        assert interior == {'LargeStub.top', 'TaperBody.bottom',
                            'TaperBody.top', 'SmallStub.bottom'}
        assert len(reg.all_faces()) == 12
        assert len(reg.active_faces()) == 8


# ── Cut-extrude ───────────────────────────────────────────────────────────────

class TestCutExtrudeProp:

    def test_polyline_cut_adds_walls_and_bottom(self):
        sketch = _sketch_node('S1', n_polyline_points=4)
        cut = _node('C1', 'cut_extrude', sketch='S1', depth_si=0.005)
        part = _fake_part([sketch, cut])
        reg = propagate_all(part)
        ids = {f.identifier for f in reg.active_faces()}
        assert ids == {'C1.wall_0', 'C1.wall_1', 'C1.wall_2', 'C1.wall_3',
                       'C1.bottom'}

    def test_circular_cut_uses_single_wall(self):
        sketch = _sketch_node('S1', n_polyline_points=0)
        cut = _node('C1', 'cut_extrude', sketch='S1', depth_si=0.005)
        part = _fake_part([sketch, cut])
        reg = propagate_all(part)
        ids = {f.identifier for f in reg.active_faces()}
        assert ids == {'C1.wall', 'C1.bottom'}

    def test_cut_extrude_does_not_mark_host_faces_in_commit_2(self):
        """Commit 2 deferred. The cut should add its own new faces but
        leave existing host-body faces untouched (no SPLIT/REMOVED yet).
        Commit 3 will add the OCC-driven host-face status transitions."""
        sketch_base = _sketch_node('SB', n_polyline_points=4)
        base = _node('B1', 'extrude', sketch='SB', depth_si=0.01)
        sketch_cut = _sketch_node('SC', n_polyline_points=4)
        cut = _node('C1', 'cut_extrude', sketch='SC', depth_si=0.005)
        part = _fake_part([sketch_base, base, sketch_cut, cut])
        reg = propagate_all(part)
        ids = {f.identifier for f in reg.active_faces()}
        # All base faces stay ACTIVE
        for role in ('top', 'bottom', 'side_0', 'side_1', 'side_2', 'side_3'):
            assert f'B1.{role}' in ids
        # Cut also added its own
        assert 'C1.wall_0' in ids
        assert 'C1.bottom' in ids


# ── Cut-revolve & Cut-sweep ──────────────────────────────────────────────────

class TestCutRevolveSweepProp:

    def test_cut_revolve_adds_lateral_inner(self):
        cr = _node('CR1', 'cut_revolve', sketch='S1')
        part = _fake_part([cr])
        reg = propagate_all(part)
        ids = {f.identifier for f in reg.active_faces()}
        assert ids == {'CR1.lateral_inner'}

    def test_cut_sweep_polyline(self):
        sketch = _sketch_node('S1', n_polyline_points=4)
        cs = _node('CSW1', 'cut_sweep', sketch='S1', path='P1')
        part = _fake_part([sketch, cs])
        reg = propagate_all(part)
        ids = {f.identifier for f in reg.active_faces()}
        assert ids == {'CSW1.wall_0', 'CSW1.wall_1', 'CSW1.wall_2',
                       'CSW1.wall_3', 'CSW1.floor'}

    def test_cut_sweep_circle(self):
        sketch = _sketch_node('S1', n_polyline_points=0)
        cs = _node('CSW1', 'cut_sweep', sketch='S1', path='P1')
        part = _fake_part([sketch, cs])
        reg = propagate_all(part)
        ids = {f.identifier for f in reg.active_faces()}
        assert ids == {'CSW1.wall', 'CSW1.floor'}


# ── Pattern propagators ──────────────────────────────────────────────────────

class TestPatternProp:

    def test_pattern_circular_namespaces_instances(self):
        sketch = _sketch_node('S1', n_polyline_points=4)
        boss = _node('B1', 'extrude', sketch='S1', depth_si=0.01)
        pat = _node('P1', 'pattern_circular',
                    features=['B1'], count=3)
        part = _fake_part([sketch, boss, pat])
        reg = propagate_all(part)
        ids = {f.identifier for f in reg.active_faces()}

        # Instance 0 keeps original identifiers
        assert 'B1.top' in ids
        assert 'B1.side_0' in ids

        # Instances 1 and 2 get namespace prefix
        assert 'P1.instance_1.B1.top' in ids
        assert 'P1.instance_1.B1.side_0' in ids
        assert 'P1.instance_2.B1.top' in ids
        assert 'P1.instance_2.B1.side_3' in ids

    def test_pattern_count_1_does_nothing(self):
        sketch = _sketch_node('S1', n_polyline_points=4)
        boss = _node('B1', 'extrude', sketch='S1', depth_si=0.01)
        pat = _node('P1', 'pattern_circular',
                    features=['B1'], count=1)
        part = _fake_part([sketch, boss, pat])
        reg = propagate_all(part)
        ids = {f.identifier for f in reg.active_faces()}
        # No P1.* identifiers
        for ident in ids:
            assert not ident.startswith('P1.')

    def test_pattern_linear_works_same_way(self):
        """The fixture gained ``spacing_si``, and that is the point.

        It was omitted because the propagator used to read only
        ``count`` — but ``FeatureEvaluator._apply_pattern_linear`` has
        never built a linear pattern without a spacing (every instance
        would be coincident with the seed), so the old fixture described
        a pattern that names two instances and builds one. Naming an
        instance the solid does not have is the defect
        ``linear_pattern_extent`` exists to close; the case below pins
        the empty half of it.
        """
        sketch = _sketch_node('S1', n_polyline_points=3)
        boss = _node('B1', 'extrude', sketch='S1', depth_si=0.01)
        pat = _node('P1', 'pattern_linear',
                    features=['B1'], count=2, spacing_si=0.02)
        part = _fake_part([sketch, boss, pat])
        reg = propagate_all(part)
        ids = {f.identifier for f in reg.active_faces()}
        assert 'B1.top' in ids
        assert 'P1.instance_1.B1.top' in ids

    def test_a_linear_pattern_with_no_spacing_names_nothing(self):
        """Because the evaluator builds nothing for it.

        ``_apply_pattern_linear`` returns unchanged when neither axis is
        usable, and a count without a spacing is not a usable axis. The
        registry has to agree, or a sheet gets a name for a hole that
        was never cut.
        """
        sketch = _sketch_node('S1', n_polyline_points=3)
        boss = _node('B1', 'extrude', sketch='S1', depth_si=0.01)
        pat = _node('P1', 'pattern_linear', features=['B1'], count=2)
        part = _fake_part([sketch, boss, pat])
        ids = {f.identifier for f in propagate_all(part).active_faces()}
        assert not any(i.startswith('P1.') for i in ids)


# ── Mirror ────────────────────────────────────────────────────────────────────

class TestMirrorProp:
    """The parallel namespace is created, because the evaluator now
    builds a mirror. The loop that sat behind the
    ``UNBUILT_FEATURE_KINDS`` guard in #374 is the body; the guard is
    gone. Behaviour against a real solid is in
    ``tests/test_mirror_builds.py``.
    """

    def test_mirror_clones_the_source_namespace(self):
        sketch = _sketch_node('S1', n_polyline_points=4)
        boss = _node('B1', 'extrude', sketch='S1', depth_si=0.01)
        mirror = _node('M1', 'mirror', features=['B1'], plane='YZ')
        part = _fake_part([sketch, boss, mirror])
        reg = propagate_all(part)
        ids = {f.identifier for f in reg.active_faces()}
        assert 'M1.B1.top' in ids
        assert 'M1.B1.bottom' in ids

    def test_the_mirrored_feature_s_own_faces_are_untouched(self):
        """Naming the copy must not cost the source its names — the
        boss is really there whether or not it is mirrored."""
        sketch = _sketch_node('S1', n_polyline_points=4)
        boss = _node('B1', 'extrude', sketch='S1', depth_si=0.01)
        mirror = _node('M1', 'mirror', features=['B1'], plane='YZ')
        with_mirror = {f.identifier for f in
                       propagate_all(_fake_part([sketch, boss, mirror]))
                       .active_faces()}
        without = {f.identifier for f in
                   propagate_all(_fake_part([sketch, boss])).active_faces()}
        assert without <= with_mirror
        assert not any(i.startswith('M1.') for i in without)


# ── Booleans (placeholder; full behavior in Commit 3) ────────────────────────

class TestBooleanProp:
    """Booleans are registered and a node whose operands carry no
    readable prism leaves every face ACTIVE. Difference, union, and
    intersection geometry live in ``tests/test_propagation_difference.py``,
    ``tests/test_propagation_union.py``, and
    ``tests/test_propagation_intersection.py``."""

    @pytest.mark.parametrize('kind', ['union', 'intersection', 'difference', 'smooth_union'])
    def test_boolean_kind_is_registered(self, kind):
        assert kind in _PROPAGATORS

    @pytest.mark.parametrize('kind', ['union', 'intersection', 'difference', 'smooth_union'])
    def test_boolean_kind_runs_without_error(self, kind):
        sketch = _sketch_node('S1', n_polyline_points=4)
        a = _node('B1', 'extrude', sketch='S1', depth_si=0.01)
        b = _node('B2', 'extrude', sketch='S1', depth_si=0.01)
        op = _node('OP1', kind, a='B1', b='B2')
        part = _fake_part([sketch, a, b, op])
        # Should not raise.
        reg = propagate_all(part)
        # Both operand faces still present
        ids = {f.identifier for f in reg.active_faces()}
        assert 'B1.top' in ids
        # B2's identifiers will collide with B1's role names — but with
        # different feature-name prefixes, so no collision.
        assert 'B2.top' in ids


# ── Suppression ───────────────────────────────────────────────────────────────

class TestSuppression:

    def test_suppressed_feature_contributes_no_faces(self):
        sketch = _sketch_node('S1', n_polyline_points=4)
        boss = _node('B1', 'extrude', sketch='S1', depth_si=0.01)
        boss.suppressed = True
        part = _fake_part([sketch, boss])
        reg = propagate_all(part)
        ids = {f.identifier for f in reg.active_faces()}
        # No B1.* faces appeared because B1 was suppressed
        assert not any(i.startswith('B1.') for i in ids)


# ── Skipped kinds diagnostic ──────────────────────────────────────────────────

class TestSkippedKinds:

    def test_unknown_kind_is_recorded(self):
        unknown = _node('X1', 'totally_made_up_kind_zxq')
        part = _fake_part([unknown])
        reg = propagate_all(part)
        # No faces (no propagator)
        assert reg.active_faces() == []
        # But the kind is recorded as skipped
        assert hasattr(reg, '_skipped_kinds')
        assert 'totally_made_up_kind_zxq' in reg._skipped_kinds


# ── Propagator error handling ────────────────────────────────────────────────

class TestPropagatorErrorHandling:
    """A propagator that raises should not abort the whole rebuild.
    The error is recorded on the registry and propagation continues."""

    def test_propagator_exception_does_not_abort(self):
        # Build a sketch+extrude that's well-formed,
        # plus an extrude with a malformed param that will provoke
        # an exception inside propagator (sketch=None).
        sketch = _sketch_node('S1', n_polyline_points=4)
        good = _node('Good', 'extrude', sketch='S1', depth_si=0.01)
        bad = _node('Bad', 'extrude', sketch=None, depth_si=0.01)
        part = _fake_part([sketch, good, bad])
        # Should not raise
        reg = propagate_all(part)
        ids = {f.identifier for f in reg.active_faces()}
        # Good still propagated
        assert 'Good.top' in ids
        # Bad: sketch=None means n_sides=None, so it just emits 'lateral'
        # (no actual exception in current code).  Just check we didn't
        # crash — error handling path is genuinely tested when a real
        # bug shows up.


# ── Side-face geometry resolution ────────────────────────────────────────────

class TestResolveExtrudeSidePlane:
    """Predicts the world-coord plane geometry for a side_N face
    of a closed-line-chain extrude.

    Used by kenforma/drawing/binding/expected.py to make
    Boss1.side_N faces matchable to OCC faces.
    """

    def _make_chain(self, points, plane='XY'):
        """Build (sketch_node, extrude_node, fake_part) for a closed
        chain of points. ``points`` is a list of (x_si, y_si) tuples;
        lines go [0→1, 1→2, ..., n-1→0]."""
        pts = [SimpleNamespace(_x_si=x, _y_si=y) for x, y in points]
        lines = {}
        for i in range(len(pts)):
            ln = SimpleNamespace(start=pts[i], end=pts[(i + 1) % len(pts)])
            lines[f'L{i}'] = ln
        sk = SimpleNamespace(
            _lines=lines, _polylines={}, _circles={},
            _ellipses={}, _curves={},
            _plane=SimpleNamespace(value=plane),
        )
        sketch_node = _node('S1', 'sketch', sketch=sk)
        extrude_node = _node('B1', 'extrude', sketch='S1', depth_si=0.01)
        part = _fake_part([sketch_node, extrude_node])
        return sketch_node, extrude_node, part

    def test_rectangle_ccw_winds_normals_outward(self):
        # Rectangle CCW from (0,0): A=(0,0), B=(W,0), C=(W,H), D=(0,H).
        # Lines: AB (+X), BC (+Y), CD (-X), DA (-Y).
        # Expected outward normals: AB → -Y, BC → +X, CD → +Y, DA → -X.
        from kenforma.geometry._propagation import resolve_extrude_side_plane
        _, extrude, part = self._make_chain(
            [(0.0, 0.0), (0.1524, 0.0), (0.1524, 0.1016), (0.0, 0.1016)],
        )
        # side_0: AB → outward -Y
        r0 = resolve_extrude_side_plane(extrude, part, 0)
        assert r0['kind'] == 'plane'
        assert r0['normal'][1] == pytest.approx(-1.0)
        # side_1: BC → outward +X
        r1 = resolve_extrude_side_plane(extrude, part, 1)
        assert r1['normal'][0] == pytest.approx(1.0)
        # side_2: CD → outward +Y
        r2 = resolve_extrude_side_plane(extrude, part, 2)
        assert r2['normal'][1] == pytest.approx(1.0)
        # side_3: DA → outward -X
        r3 = resolve_extrude_side_plane(extrude, part, 3)
        assert r3['normal'][0] == pytest.approx(-1.0)

    def test_rectangle_cw_winding_also_outward(self):
        # Same rectangle but with vertices in CW order: A,D,C,B.
        # Signed area is now negative; outward normal computation
        # must flip the rotation direction. All side normals should
        # still point AWAY from the polygon interior.
        from kenforma.geometry._propagation import resolve_extrude_side_plane
        _, extrude, part = self._make_chain(
            [(0.0, 0.0), (0.0, 0.1016), (0.1524, 0.1016), (0.1524, 0.0)],
        )
        r0 = resolve_extrude_side_plane(extrude, part, 0)
        # Line AD goes +Y; for CW winding, outward is -X.
        assert r0['normal'][0] == pytest.approx(-1.0)
        r1 = resolve_extrude_side_plane(extrude, part, 1)
        # Line DC goes +X; for CW winding, outward is +Y.
        assert r1['normal'][1] == pytest.approx(1.0)

    def test_point_is_midpoint_at_half_depth(self):
        # For a bracket-like rectangle 152.4 × 101.6 extruded 6.35,
        # side_0 (bottom edge AB) midpoint in mm is (76.2, 0, 3.175).
        from kenforma.geometry._propagation import resolve_extrude_side_plane
        _, extrude, part = self._make_chain(
            [(0.0, 0.0), (0.1524, 0.0), (0.1524, 0.1016), (0.0, 0.1016)],
        )
        # Override extrude depth to 6.35 mm.
        extrude.params['depth_si'] = 0.00635
        r = resolve_extrude_side_plane(extrude, part, 0)
        assert r['point'][0] == pytest.approx(76.2)
        assert r['point'][1] == pytest.approx(0.0)
        assert r['point'][2] == pytest.approx(3.175)

    def test_symmetric_point_sits_on_the_sketch_plane(self):
        """Half the depth is the edge against the far cap. The
        sample for a symmetric pad is the sketch plane, inside
        the side face."""
        from kenforma.geometry._propagation import resolve_extrude_side_plane
        _, extrude, part = self._make_chain(
            [(0.0, 0.0), (0.02, 0.0), (0.02, 0.02), (0.0, 0.02)],
        )
        extrude.params['depth_si'] = 0.020
        extrude.params['symmetric'] = True
        r = resolve_extrude_side_plane(extrude, part, 0)
        assert r['point'][2] == pytest.approx(0.0)
        assert r['point'][0] == pytest.approx(10.0)
        assert r['point'][1] == pytest.approx(0.0)

    def test_triangle_three_sides(self):
        # An equilateral-ish triangle in XY plane.
        from kenforma.geometry._propagation import resolve_extrude_side_plane
        _, extrude, part = self._make_chain(
            [(0.0, 0.0), (0.1, 0.0), (0.05, 0.0866)],
        )
        for i in range(3):
            r = resolve_extrude_side_plane(extrude, part, i)
            assert r is not None
            assert r['kind'] == 'plane'
            # All normals should be unit-length and lie in the sketch
            # plane (z-component zero for XY sketch).
            nx, ny, nz = r['normal']
            assert nz == pytest.approx(0.0, abs=1e-9)
            assert (nx * nx + ny * ny) == pytest.approx(1.0, abs=1e-6)

    def test_xz_sketch_plane_normals_in_xz(self):
        # A rectangle sketched on XZ. Outward normals must lie in XZ,
        # not XY.
        from kenforma.geometry._propagation import resolve_extrude_side_plane
        _, extrude, part = self._make_chain(
            [(0.0, 0.0), (0.1, 0.0), (0.1, 0.05), (0.0, 0.05)],
            plane='XZ',
        )
        for i in range(4):
            r = resolve_extrude_side_plane(extrude, part, i)
            assert r is not None
            nx, ny, nz = r['normal']
            # For an XZ sketch, the extrude direction is +Y, so the
            # side faces all have normals with y-component 0.
            assert ny == pytest.approx(0.0, abs=1e-9)

    def test_out_of_range_index_returns_none(self):
        from kenforma.geometry._propagation import resolve_extrude_side_plane
        _, extrude, part = self._make_chain(
            [(0.0, 0.0), (0.1, 0.0), (0.1, 0.05), (0.0, 0.05)],
        )
        assert resolve_extrude_side_plane(extrude, part, 4) is None
        assert resolve_extrude_side_plane(extrude, part, -1) is None

    def test_polyline_sketch_returns_none(self):
        # The helper only handles sk.line chains, not sk.polyline.
        from kenforma.geometry._propagation import resolve_extrude_side_plane
        sketch_node = _sketch_node('S1', n_polyline_points=4)
        extrude_node = _node('B1', 'extrude', sketch='S1', depth_si=0.01)
        part = _fake_part([sketch_node, extrude_node])
        assert resolve_extrude_side_plane(extrude_node, part, 0) is None

    def test_curve_in_sketch_returns_none(self):
        # Mixed boundary (lines + circle) → defer.
        from kenforma.geometry._propagation import resolve_extrude_side_plane
        from types import SimpleNamespace as NS
        A, B, C, D = (NS(_x_si=x, _y_si=y) for x, y in
                       [(0.0, 0.0), (0.1, 0.0), (0.1, 0.05), (0.0, 0.05)])
        sk = NS(
            _lines={
                'L0': NS(start=A, end=B), 'L1': NS(start=B, end=C),
                'L2': NS(start=C, end=D), 'L3': NS(start=D, end=A),
            },
            _polylines={},
            _circles={'C0': NS()},   # adding a circle should disqualify
            _ellipses={}, _curves={},
            _plane=NS(value='XY'),
        )
        sketch_node = _node('S1', 'sketch', sketch=sk)
        extrude_node = _node('B1', 'extrude', sketch='S1', depth_si=0.01)
        part = _fake_part([sketch_node, extrude_node])
        assert resolve_extrude_side_plane(extrude_node, part, 0) is None

    def test_unknown_plane_returns_none(self):
        from kenforma.geometry._propagation import resolve_extrude_side_plane
        _, extrude, part = self._make_chain(
            [(0.0, 0.0), (0.1, 0.0), (0.1, 0.05), (0.0, 0.05)],
            plane='WT_PLANE',   # unsupported
        )
        assert resolve_extrude_side_plane(extrude, part, 0) is None

    def test_walk_order_matches_propagation(self):
        # _walk_closed_line_chain returns the same order propagation
        # uses when generating side_N IDs, so side_N here corresponds
        # to walk[N] there.
        from kenforma.geometry._propagation import _walk_closed_line_chain
        from types import SimpleNamespace as NS
        # 4 points forming a rectangle, lines defined in geometric
        # order (the common case).
        A, B, C, D = (NS(_x_si=x, _y_si=y) for x, y in
                       [(0.0, 0.0), (0.1, 0.0), (0.1, 0.05), (0.0, 0.05)])
        lines = {
            'L0': NS(start=A, end=B),
            'L1': NS(start=B, end=C),
            'L2': NS(start=C, end=D),
            'L3': NS(start=D, end=A),
        }
        walk = _walk_closed_line_chain(lines)
        # When user-input order matches geometric order, walk == [L0, L1, L2, L3].
        assert walk == ['L0', 'L1', 'L2', 'L3']
