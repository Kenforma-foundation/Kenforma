"""
tests/test_geometry_edge.py
============================
Pure-Python tests for ``kenforma.geometry.edge.NamedEdge``.

OCC-gated tests (actual edge enumeration on a real Part) live in
``tests/test_geometry_edge_occ.py`` and skip if pythonocc isn't
installed.

These tests verify the pure-Python contract:
  - Construction with explicit identifier + parent_face + index
  - Hashability via identifier (same pattern as NamedFace)
  - Equality based on identifier alone
  - Geometric properties raise RuntimeError when no OCC edge is attached
  - The properties are independently cached
  - NamedFace.edges returns empty list when registry has no part
"""

from __future__ import annotations

import pytest

from kenforma.geometry.edge import EdgeFrame, NamedEdge
from kenforma.geometry.face import NamedFace, FaceStatus


def _named_face(identifier='Boss1.top') -> NamedFace:
    return NamedFace(
        identifier=identifier,
        status=FaceStatus.ACTIVE,
        created_by='Boss1',
    )


# ── Construction ──────────────────────────────────────────────────────────────

class TestConstruction:
    def test_basic_construction(self):
        nf = _named_face()
        ne = NamedEdge(
            identifier='Boss1.top.edge_0',
            parent_face=nf,
            index=0,
        )
        assert ne.identifier == 'Boss1.top.edge_0'
        assert ne.parent_face is nf
        assert ne.index == 0

    def test_constructed_without_occ_edge_by_default(self):
        ne = NamedEdge(
            identifier='Boss1.top.edge_0',
            parent_face=_named_face(),
            index=0,
        )
        assert ne._occ_edge is None
        assert ne.occ_edge() is None
        assert ne.frame() is None

    def test_construction_accepts_occ_edge(self):
        # Construction with a sentinel non-None value should work;
        # geometric properties only error if it's None.
        sentinel = object()
        ne = NamedEdge(
            identifier='Boss1.top.edge_0',
            parent_face=_named_face(),
            index=0,
            _occ_edge=sentinel,
        )
        assert ne._occ_edge is sentinel


# ── Identity (mirrors NamedFace) ─────────────────────────────────────────────

class TestIdentity:
    def test_equality_by_identifier(self):
        nf = _named_face()
        ne1 = NamedEdge('Boss1.top.edge_0', nf, 0)
        ne2 = NamedEdge('Boss1.top.edge_0', nf, 0)
        assert ne1 == ne2

    def test_inequality_with_different_identifier(self):
        nf = _named_face()
        ne1 = NamedEdge('Boss1.top.edge_0', nf, 0)
        ne2 = NamedEdge('Boss1.top.edge_1', nf, 1)
        assert ne1 != ne2

    def test_equality_ignores_index_field(self):
        # If two edges share an identifier but disagree on index
        # (shouldn't happen in practice but tests the equality contract),
        # they are still equal because equality is identifier-only.
        nf = _named_face()
        ne1 = NamedEdge('Boss1.top.edge_0', nf, 0)
        ne2 = NamedEdge('Boss1.top.edge_0', nf, 99)
        assert ne1 == ne2

    def test_hashable(self):
        nf = _named_face()
        ne = NamedEdge('Boss1.top.edge_0', nf, 0)
        # Should be usable as a dict key
        d = {ne: 'value'}
        assert d[ne] == 'value'

    def test_hash_consistency_with_equality(self):
        nf = _named_face()
        ne1 = NamedEdge('Boss1.top.edge_0', nf, 0)
        ne2 = NamedEdge('Boss1.top.edge_0', nf, 0)
        assert hash(ne1) == hash(ne2)

    def test_not_equal_to_non_namededge(self):
        nf = _named_face()
        ne = NamedEdge('Boss1.top.edge_0', nf, 0)
        assert ne != 'Boss1.top.edge_0'
        assert ne != nf
        assert ne != 42


# ── Geometric properties without OCC ─────────────────────────────────────────

class TestPropertiesWithoutOCC:
    """When the NamedEdge has no OCC edge attached, geometric
    properties must raise RuntimeError with a clear message — not
    crash with AttributeError or similar."""

    def _bare_edge(self) -> NamedEdge:
        return NamedEdge('Boss1.top.edge_0', _named_face(), 0)

    def test_start_raises(self):
        ne = self._bare_edge()
        with pytest.raises(RuntimeError, match='no OCC edge'):
            _ = ne.start

    def test_end_raises(self):
        ne = self._bare_edge()
        with pytest.raises(RuntimeError, match='no OCC edge'):
            _ = ne.end

    def test_midpoint_raises(self):
        ne = self._bare_edge()
        with pytest.raises(RuntimeError, match='no OCC edge'):
            _ = ne.midpoint

    def test_length_raises(self):
        ne = self._bare_edge()
        with pytest.raises(RuntimeError, match='no OCC edge'):
            _ = ne.length

    def test_occ_edge_returns_none_instead_of_raising(self):
        """The public B-rep name degrades, the way ``NamedFace.occ_face``
        does. ``start`` still raises — a fillet must not build empty."""
        assert self._bare_edge().occ_edge() is None

    def test_frame_returns_none_instead_of_raising(self):
        assert self._bare_edge().frame() is None


# ── Caching behavior ─────────────────────────────────────────────────────────

class TestCaching:
    """Each property caches independently. We verify by setting the
    cache directly and confirming the property reads from it without
    invoking _resolve_endpoint."""

    def test_start_cache_hit(self):
        ne = NamedEdge('Boss1.top.edge_0', _named_face(), 0)
        ne._cached_start = (1.0, 2.0, 3.0)
        assert ne.start == (1.0, 2.0, 3.0)
        # _resolve_endpoint never called → no RuntimeError about missing OCC

    def test_end_cache_hit(self):
        ne = NamedEdge('Boss1.top.edge_0', _named_face(), 0)
        ne._cached_end = (4.0, 5.0, 6.0)
        assert ne.end == (4.0, 5.0, 6.0)

    def test_midpoint_cache_hit(self):
        ne = NamedEdge('Boss1.top.edge_0', _named_face(), 0)
        ne._cached_midpoint = (2.5, 3.5, 4.5)
        assert ne.midpoint == (2.5, 3.5, 4.5)

    def test_length_cache_hit(self):
        ne = NamedEdge('Boss1.top.edge_0', _named_face(), 0)
        ne._cached_length = 42.0
        assert ne.length == 42.0

    def test_caches_are_independent(self):
        # Setting start doesn't affect end's cache
        ne = NamedEdge('Boss1.top.edge_0', _named_face(), 0)
        ne._cached_start = (1.0, 2.0, 3.0)
        # end's cache is still None — should attempt resolution and fail
        with pytest.raises(RuntimeError):
            _ = ne.end


# ── NamedFace.edges in non-OCC contexts ──────────────────────────────────────

class TestNamedFaceEdges:
    """When OCC isn't available or the registry has no part back-ref,
    NamedFace.edges returns an empty list rather than crashing."""

    def test_edges_with_no_registry(self):
        nf = NamedFace(identifier='Boss1.top', status=FaceStatus.ACTIVE,
                        created_by='Boss1')
        # _registry is None by default
        assert nf.edges == []

    def test_edges_with_registry_but_no_part(self):
        from kenforma.geometry.registry import FaceRegistry
        reg = FaceRegistry()
        nf = NamedFace(identifier='Boss1.top', status=FaceStatus.ACTIVE,
                        created_by='Boss1')
        reg.add(nf)
        # reg._part is None (no Part has claimed it)
        assert nf.edges == []

    def test_edges_property_is_cached(self):
        # Two consecutive calls should return the same list contents.
        # Even if it's empty, the cache hit avoids re-resolving.
        nf = NamedFace(identifier='Boss1.top', status=FaceStatus.ACTIVE,
                        created_by='Boss1')
        result1 = nf.edges
        result2 = nf.edges
        assert result1 == result2
        # _cached_edges should now hold an empty list, not None
        assert nf._cached_edges is not None

    def test_edges_returns_independent_lists(self):
        # Cache returns a copy so callers can mutate the result without
        # corrupting the cache.
        nf = NamedFace(identifier='Boss1.top', status=FaceStatus.ACTIVE,
                        created_by='Boss1')
        result1 = nf.edges
        result1.append('sentinel')
        result2 = nf.edges
        assert 'sentinel' not in result2


# ── EdgeFrame (pure construction; OCC derivation is the OCC file) ────────────

class TestEdgeFrame:
    def test_a_line_frame_has_no_radius(self):
        frame = EdgeFrame(kind='line', point=(0.0, 0.0, 0.0),
                          direction=(1.0, 0.0, 0.0))
        assert frame.is_line
        assert not frame.is_circle
        assert frame.radius is None
        assert frame.axis is None

    def test_a_circle_frame_has_no_direction(self):
        frame = EdgeFrame(kind='circle', point=(0.0, 0.0, 0.0),
                          axis=(0.0, 0.0, 1.0), radius=0.01)
        assert frame.is_circle
        assert not frame.is_line
        assert frame.direction is None
        assert frame.radius == 0.01

    def test_frozen(self):
        frame = EdgeFrame(kind='line', point=(0.0, 0.0, 0.0),
                          direction=(1.0, 0.0, 0.0))
        with pytest.raises(AttributeError):
            frame.kind = 'circle'


# ── Identifier convention ────────────────────────────────────────────────────

class TestIdentifierConvention:
    def test_identifier_follows_face_dot_edge_n_pattern(self):
        """The identifier should follow ``<face_id>.edge_<N>`` so that
        downstream tooling can decompose it consistently with NamedFace
        identifiers (which use the same dot-separated convention).
        """
        nf = _named_face('Boss1.top')
        for i in range(4):
            ne = NamedEdge(
                identifier=f'{nf.identifier}.edge_{i}',
                parent_face=nf,
                index=i,
            )
            assert ne.identifier.startswith(nf.identifier + '.edge_')
            assert ne.identifier.endswith(f'_{i}')

    def test_identifier_works_for_pattern_instance_face(self):
        """Pattern instance NamedFaces have multi-segment identifiers;
        their edges follow the same convention."""
        nf = NamedFace(
            identifier='HolePattern.instance_2.Cut1.wall',
            status=FaceStatus.ACTIVE,
            created_by='Cut1',
        )
        ne = NamedEdge(
            identifier='HolePattern.instance_2.Cut1.wall.edge_0',
            parent_face=nf,
            index=0,
        )
        assert ne.identifier == 'HolePattern.instance_2.Cut1.wall.edge_0'


# ── Sorting (sandbox can verify identifier sort) ─────────────────────────────

class TestSorting:
    """The OCC-side ``NamedFace._resolve_edges`` sorts by 3D start
    point. Pure-Python tests verify the NamedEdge dataclass is
    sortable by identifier (the typical fallback) and that the result
    is stable."""

    def test_sortable_by_identifier(self):
        nf = _named_face()
        edges = [
            NamedEdge(f'Boss1.top.edge_{i}', nf, i)
            for i in [2, 0, 3, 1]
        ]
        sorted_by_id = sorted(edges, key=lambda e: e.identifier)
        assert [e.index for e in sorted_by_id] == [0, 1, 2, 3]


# ── Set / dict membership ─────────────────────────────────────────────────────

class TestSetAndDictMembership:
    def test_can_be_in_set(self):
        nf = _named_face()
        ne1 = NamedEdge('Boss1.top.edge_0', nf, 0)
        ne2 = NamedEdge('Boss1.top.edge_0', nf, 0)
        ne3 = NamedEdge('Boss1.top.edge_1', nf, 1)
        s = {ne1, ne2, ne3}
        # ne1 == ne2 so only 2 distinct edges in the set
        assert len(s) == 2

    def test_can_be_dict_key(self):
        nf = _named_face()
        ne_a = NamedEdge('Boss1.top.edge_0', nf, 0)
        ne_b = NamedEdge('Boss1.top.edge_1', nf, 1)
        d = {ne_a: 'A', ne_b: 'B'}
        assert d[ne_a] == 'A'
        assert d[ne_b] == 'B'
        # Same identifier → same key
        ne_a_again = NamedEdge('Boss1.top.edge_0', nf, 0)
        assert d[ne_a_again] == 'A'
