"""
tests/test_part_named_edge_occ.py
=================================
``Part.named_edge`` against real enumerated edges.

The pure-Python half in ``tests/test_part_named_edge.py`` asserts that
the selector refuses clearly when edges cannot be enumerated. This half
asserts the other side: where OpenCASCADE *is* installed, the selector
returns the edge it names, and returns it by the same route
``face.edges[N]`` does.

That equivalence is the whole contract. ``named_edge`` exists to spell
an identifier the user already has instead of making them index a list,
so if the two ever disagreed the identifier would be a lie — and it is
the identifier a fillet will record and resolve late, per the outline's
§1 decision.

Requires pythonocc-core: there are no edges to enumerate without it.

Run with:
    pytest tests/test_part_named_edge_occ.py -v
"""

from __future__ import annotations

from pathlib import Path

import pytest


pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required for edges')


from kenforma.runner import KenformaRunner


EXAMPLES = Path(__file__).parent.parent / 'examples'


@pytest.fixture(scope='module')
def bracket():
    result = KenformaRunner().run(str(EXAMPLES / 'bracket.kenforma'))
    assert result.errors == [], result.errors
    return result.part


def _first_face_with_edges(part):
    """An ACTIVE face that really does bind to edges, and its edges.

    Chosen by measurement rather than named literally, so the file does
    not go stale the first time a shipped example is re-authored.
    """
    for face in part.named_faces():
        edges = face.edges
        if edges:
            return face, edges
    pytest.skip('no face in this part enumerates edges')


class TestTheSelectorAgreesWithTheList:
    """``named_edge(f'{face}.edge_{n}')`` is ``face.edges[n]``."""

    def test_every_edge_of_a_face_round_trips(self, bracket):
        face, edges = _first_face_with_edges(bracket)
        for index, edge in enumerate(edges):
            selected = bracket.named_edge(f'{face.identifier}.edge_{index}')
            assert selected == edge, index
            assert selected.identifier == edge.identifier, index

    def test_the_identifier_it_returns_is_the_one_asked_for(self, bracket):
        face, edges = _first_face_with_edges(bracket)
        identifier = f'{face.identifier}.edge_0'
        assert bracket.named_edge(identifier).identifier == identifier

    def test_the_edge_carries_its_parent_face(self, bracket):
        face, _ = _first_face_with_edges(bracket)
        selected = bracket.named_edge(f'{face.identifier}.edge_0')
        assert selected.parent_face.identifier == face.identifier
        assert selected.index == 0

    def test_the_geometry_is_readable(self, bracket):
        """A selector that returned a detached NamedEdge would satisfy
        every identifier assertion above and still be useless to a
        fillet, which needs the edge's geometry."""
        face, _ = _first_face_with_edges(bracket)
        selected = bracket.named_edge(f'{face.identifier}.edge_0')
        assert len(selected.start) == 3
        assert len(selected.end) == 3
        assert selected.length > 0.0


class TestOutOfRangeIsAboutTheIndex:
    """With edges enumerated, ``IndexError`` means what it says.

    This is the case the ``RuntimeError`` in the pure-Python half exists
    to stay distinct from: here the model really is being asked for an
    edge it does not have, and the message should point at the index.
    """

    def test_one_past_the_end_raises_index_error(self, bracket):
        face, edges = _first_face_with_edges(bracket)
        with pytest.raises(IndexError):
            bracket.named_edge(f'{face.identifier}.edge_{len(edges)}')

    def test_the_message_says_how_many_edges_there_are(self, bracket):
        face, edges = _first_face_with_edges(bracket)
        with pytest.raises(IndexError, match=f'has {len(edges)} edges'):
            bracket.named_edge(f'{face.identifier}.edge_{len(edges)}')

    def test_it_is_not_a_runtime_error(self, bracket):
        """The two failures must not be conflated in either direction."""
        face, edges = _first_face_with_edges(bracket)
        with pytest.raises(IndexError):
            bracket.named_edge(f'{face.identifier}.edge_{len(edges) + 10}')


class TestAnAliasReachesTheSameEdge:
    """The face half accepts anything ``named_face`` accepts.

    And the edge that comes back is identified canonically, so an edge
    reached by alias and the same edge reached by identifier compare
    equal — which they must, because ``NamedEdge`` equality is by
    identifier and a fillet will store one of these strings.
    """

    def test_alias_and_identifier_give_equal_edges(self, bracket):
        face, _ = _first_face_with_edges(bracket)
        bracket.rename_face(face.identifier, 'AliasedFace')
        try:
            by_alias = bracket.named_edge('AliasedFace.edge_0')
            by_identifier = bracket.named_edge(f'{face.identifier}.edge_0')
            assert by_alias == by_identifier
            assert by_alias.identifier == by_identifier.identifier
        finally:
            bracket.clear_alias('AliasedFace')

    def test_the_returned_identifier_uses_the_canonical_face_name(
            self, bracket):
        face, _ = _first_face_with_edges(bracket)
        bracket.rename_face(face.identifier, 'AliasedFace')
        try:
            selected = bracket.named_edge('AliasedFace.edge_0')
            assert selected.identifier.startswith(face.identifier)
            assert 'AliasedFace' not in selected.identifier
        finally:
            bracket.clear_alias('AliasedFace')


class TestTheReasonIsNoneWhenEdgesResolve:
    """``edges_unavailable_reason`` must not cry wolf on a healthy face."""

    def test_a_face_with_edges_reports_no_reason(self, bracket):
        face, _ = _first_face_with_edges(bracket)
        assert face.edges_unavailable_reason() is None

    def test_an_unbound_face_reports_the_binder_not_opencascade(self, bracket):
        """A face the binder cannot match is a different failure from a
        missing library, and on this tier only the first is possible.

        Skipped rather than asserted-empty if every face in the part
        binds, so the test never passes vacuously.
        """
        unbound = [f for f in bracket.named_faces() if not f.edges]
        if not unbound:
            pytest.skip('every face in this part binds to edges')
        reason = unbound[0].edges_unavailable_reason()
        assert reason is not None
        assert 'OpenCASCADE' not in reason
