"""
tests/test_geometry_split_face_edges.py
=======================================
``NamedFace.edges`` over a surface a boolean left in pieces.

A keyway splits a bore into two OCC faces at the cylinder's seam, and
both pieces are the bore. ``assign_matches`` answers with one face, so
``NamedFace.edges`` was reading half a surface — that is what the B-rep
seat flagged when #54 shipped ``assign_matches_multi``, whose docstring
names this caller: *"binding projected polylines to a name, or
enumerating a face's edges"*.

Measured, it was worse than half. Without the grouping the two pieces
compete as separate candidates, the confidence gate finds them
ambiguous and rejects both, so ``.edges`` returned **nothing** at all.
Every one of the 27 split surfaces in the shipped set went from 0 to
its full edge count: the two bores 0 → 6, `volute_casing`'s discharge
pipe 0 → 19, and the 24 tooth-gap walls 0 → 7 each.

The half this file guards hardest is the other one: a cylinder's wire
traverses its seam edge **twice**, forward and reversed, and both
traversals belong to that face. An earlier draft deduplicated within a
face as well as across pieces and took every unsplit cylinder in the
shipped set from four edges to three — 288 edges quietly gone. Only
what two *different* pieces hold in common is one edge counted twice.

Requires pythonocc-core: there is no split to enumerate without a real
boolean.

Run with:
    pytest tests/test_geometry_split_face_edges.py -v
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest


pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required for edges')


from kenforma.runner import KenformaRunner

from tests.split_face_edges_sweep import (
    ExampleBuildCache,
    example_params,
    moved_for,
)


EXAMPLES = Path(__file__).parent.parent / 'examples'

#: One ``KenformaRunner().run`` per stem in this worker (#3262).
_CACHE = ExampleBuildCache(KenformaRunner().run)


def _part(stem: str):
    result = _CACHE.result(EXAMPLES / f'{stem}.kenforma')
    assert result.errors == [], result.errors
    return result.part


def _face(stem: str, identifier: str):
    return _part(stem)._face_registry.get(identifier)


def _edge_key(edge):
    """Start / midpoint / end, the way the resolver keys them."""
    return (tuple(round(c, 3) for c in edge.start),
            tuple(round(c, 3) for c in edge.midpoint),
            tuple(round(c, 3) for c in edge.end))


#: The split surfaces in the shipped set, with the group size and the
#: edge count the union produces. All three returned nothing before.
SPLIT_FACES = [
    ('gearbox_flange', 'FlangeBody.lateral_inner', 2, 6),
    ('spur_gear',      'BoreCut.wall',             2, 6),
    ('spur_gear',      'GapCut.wall',              2, 7),
    ('volute_casing',  'DischargePipe.lateral',    3, 23),
]


# ── The surfaces a boolean split ─────────────────────────────────────────────

class TestASplitSurfaceYieldsAllItsEdges:

    @pytest.mark.parametrize('stem,identifier,pieces,n_edges', SPLIT_FACES,
                             ids=[f'{s}:{i}' for s, i, _, _ in SPLIT_FACES])
    def test_the_group_has_the_pieces_we_think(self, stem, identifier,
                                               pieces, n_edges):
        face = _face(stem, identifier)
        assert len(face._matched_occ_faces()) == pieces

    @pytest.mark.parametrize('stem,identifier,pieces,n_edges', SPLIT_FACES,
                             ids=[f'{s}:{i}' for s, i, _, _ in SPLIT_FACES])
    def test_the_edges_span_the_whole_surface(self, stem, identifier,
                                              pieces, n_edges):
        assert len(_face(stem, identifier).edges) == n_edges

    @pytest.mark.parametrize('stem,identifier,pieces,n_edges', SPLIT_FACES,
                             ids=[f'{s}:{i}' for s, i, _, _ in SPLIT_FACES])
    def test_it_is_more_than_one_piece_could_give(self, stem, identifier,
                                                  pieces, n_edges):
        """Whatever one piece has on its own, the union has more — or the
        grouping is doing nothing and the count is a coincidence."""
        from OCC.Core.TopAbs import TopAbs_EDGE
        from OCC.Core.TopExp import TopExp_Explorer

        face = _face(stem, identifier)
        for piece in face._matched_occ_faces():
            count = 0
            explorer = TopExp_Explorer(piece, TopAbs_EDGE)
            while explorer.More():
                count += 1
                explorer.Next()
            assert count < n_edges

    @pytest.mark.parametrize('stem,identifier,pieces,n_edges', SPLIT_FACES,
                             ids=[f'{s}:{i}' for s, i, _, _ in SPLIT_FACES])
    def test_the_identifiers_are_dense(self, stem, identifier, pieces,
                                       n_edges):
        edges = _face(stem, identifier).edges
        suffixes = [e.identifier[len(identifier) + 1:] for e in edges]
        assert suffixes == [f'edge_{i}' for i in range(n_edges)]

    @pytest.mark.parametrize('stem,identifier,pieces,n_edges', SPLIT_FACES,
                             ids=[f'{s}:{i}' for s, i, _, _ in SPLIT_FACES])
    def test_the_pieces_come_back_as_one_sorted_run(self, stem, identifier,
                                                    pieces, n_edges):
        """Gathering from several pieces must not leave the union in
        per-piece traversal order — the whole surface is sorted as one.

        Checked against `edge_sort_key` itself rather than against a
        restatement of it. This asserted `starts == sorted(starts)`
        until the sort rule changed: the start point alone tied on four
        shipped faces in five, so `edge_<N>` fell through to
        `TopExp_Explorer` order (#433). The property this test is for
        is unchanged — one sorted run, not several — and it is the rule
        underneath that moved.
        """
        from kenforma.geometry.face import edge_sort_key

        edges = _face(stem, identifier).edges
        keys = [edge_sort_key(e._occ_edge) for e in edges]
        assert keys == sorted(keys)


# ── What must NOT be merged ──────────────────────────────────────────────────

class TestASeamTraversedTwiceIsNotADuplicate:
    """The regression this change nearly shipped.

    A cylindrical face's wire runs along its seam edge in both
    directions. The two traversals have identical start, midpoint and
    end, so any within-face deduplication collapses them — and takes
    every plain cylinder in the shipped set from four edges to three.
    """

    @pytest.mark.parametrize('stem,identifier', [
        ('bracket',        'Cut1.wall'),
        ('tapped_flange',  'Disc.lateral'),
        ('pipe_reducer',   'LargeStub.lateral'),
        ('oring_housing',  'HousingBody.lateral'),
    ])
    def test_an_unsplit_cylinder_keeps_four_edges(self, stem, identifier):
        assert len(_face(stem, identifier).edges) == 4

    def test_and_two_of_them_are_the_same_curve(self, stem='bracket',
                                                identifier='Cut1.wall'):
        """Names the reason the count is four rather than three, so a
        later reader does not 'fix' it."""
        keys = [_edge_key(e) for e in _face(stem, identifier).edges]
        assert len(keys) == 4
        assert len(set(keys)) == 3

    def test_an_unsplit_face_binds_to_exactly_one_piece(self):
        face = _face('bracket', 'Cut1.wall')
        assert len(face._matched_occ_faces()) == 1


# ── The representative is unchanged ──────────────────────────────────────────

class TestTheRepresentativeStillMeansWhatItMeant:
    """D5.1 derives a datum's kind from ``_matched_occ_face``. That has
    to keep returning the piece that best stands for the surface."""

    @pytest.mark.parametrize('stem,identifier,pieces,n_edges', SPLIT_FACES,
                             ids=[f'{s}:{i}' for s, i, _, _ in SPLIT_FACES])
    def test_it_is_the_groups_first_entry(self, stem, identifier, pieces,
                                          n_edges):
        # Compared with IsSame: pythonocc hands back a fresh wrapper per
        # call, so `is` says nothing about the underlying shape.
        face = _face(stem, identifier)
        group = face._matched_occ_faces()
        assert face._matched_occ_face().IsSame(group[0])
        assert not face._matched_occ_face().IsSame(group[1])

    def test_an_unmatched_face_still_gives_none(self):
        face = _face('coffee_mug', 'Handle.bottom')
        assert face._matched_occ_faces() == ()
        assert face._matched_occ_face() is None


# ── Nothing in the shipped set lost an edge ──────────────────────────────────

#: ``example:identifier`` → edge count, for every face bound to more
#: than one OCC face. All 27 returned **nothing** before this change.
#:
#: The 24 gap walls arrived with the OCC seat's re-authored tooth gaps:
#: each gap breaks through the tip circle, so its wall is two pieces.
#: Written as a comprehension rather than 24 pasted lines — the point
#: is that every instance behaves identically, and a list would hide a
#: single odd one among two dozen near-identical strings.
MOVED = {
    'gearbox_flange:FlangeBody.lateral_inner': 6,
    'spur_gear:BoreCut.wall': 6,
    'spur_gear:GapCut.wall': 7,
    # Added when the binder learned to tell volute_casing's two rings
    # apart (docs/face-binding-status.md §3.9). BackRing and FrontRing
    # share both radii and differ only in station, so this name did not
    # bind at all before; it now takes the r = 120 mm cylinder at
    # z = 42..50, which a boolean had split in two, and enumerates the
    # edges of both pieces. A gain rather than a move — nothing that
    # used to enumerate edges stopped.
    'volute_casing:BackRing.lateral_outer': 7,
    # Three remnants of the same r = 38 nozzle after the scroll
    # boolean — the long predicted extent owns all three, and no
    # tighter ACTIVE cylinder sits on that axis (#2818).
    'volute_casing:DischargePipe.lateral': 23,
}
MOVED.update({
    f'spur_gear:ToothPattern.instance_{i}.GapCut.wall': 7
    for i in range(1, 24)
})
# These were already multi-face before the memo (same map on
# 6af154c4). A boolean cuts one semantic face into coplanar
# pieces. Skin.inner is five faces by design
# (shell_inner_segments). No face is shared between names, and
# the sweep still finds no face that lost its edges. Edge counts
# are OCC's measurement on the tip (review 5315731598).
MOVED.update({
    'castle_dice_tower:Groove_0.lateral_0': 130,  # 32 faces
    'castle_dice_tower:Groove_1.lateral_0': 130,
    'castle_dice_tower:Groove_2.lateral_0': 130,
    'castle_dice_tower:Groove_5.lateral_0': 130,
    'castle_dice_tower:Groove_0.lateral_2': 66,   # 16 faces
    'castle_dice_tower:Groove_1.lateral_2': 66,
    'castle_dice_tower:Groove_2.lateral_2': 66,
    'castle_dice_tower:Groove_5.lateral_2': 66,
    'castle_dice_tower:Groove_3.lateral_0': 194,  # 40 faces
    'castle_dice_tower:Groove_4.lateral_0': 194,
    'castle_dice_tower:Groove_3.lateral_2': 130,  # 24 faces
    'castle_dice_tower:Groove_4.lateral_2': 130,
    'castle_dice_tower:Tower.top': 64,            # 16 faces
    'open_box:Skin.inner': 12,                    # 5 faces
    'shelled_block:Skin.inner': 12,               # 5 faces
    'starfighter_wing:Boss.bottom': 8,            # 2 faces
    'starfighter_wing:Boss.top': 6,               # 2 faces
    # Same-surface remnants the extent / polygon grouper now
    # owns as one name. Each is one predicted face split by a
    # boolean, not a foreign neighbour (#2818 / KR-B B1).
    'castle_dice_tower:Bore.wall': 145,           # 3 faces
    'castle_dice_tower:Tower.lateral': 650,       # 95 faces
    'castle_dice_tower:Tray.bottom': 5,           # 2 faces
    # Tray.top no longer groups: a no-region peer sits inside
    # its polygon, so the host fails closed (Kernel RC 5884986739).
    'starfighter_wing:Boss.lateral': 12,          # 2 coaxial bands
    'spur_gear:GearBlank.lateral': 96,            # 24 tooth gaps
    'oring_piston:PistonBody.lateral': 12,        # 2 faces
    'oring_piston:PistonBody.lateral_1': 12,      # 2 faces
})

#: Castle split-face pin (#3264). ``(pieces, edges)`` as measured
#: before the match prune. Edge keys are the resolver triples;
#: a prune that drops a remnant changes the group or the keys.
#: ``CASTLE_SPLIT_KEY_SHA256`` is sha256 of ``{ident: keys}`` JSON
#: (sorted identifiers, each key a start/mid/end triple).
CASTLE_SPLIT_KEY_SHA256 = (
    'c8e48c96b532a78e3b30dbc4e221f5572606c74357ba5f463dd3b1db8930c016'
)
CASTLE_SPLIT_PIN = {
    'Groove_0.lateral_0': (32, 130),
    'Groove_1.lateral_0': (32, 130),
    'Groove_2.lateral_0': (32, 130),
    'Groove_5.lateral_0': (32, 130),
    'Groove_0.lateral_2': (16, 66),
    'Groove_1.lateral_2': (16, 66),
    'Groove_2.lateral_2': (16, 66),
    'Groove_5.lateral_2': (16, 66),
    'Groove_3.lateral_0': (40, 194),
    'Groove_4.lateral_0': (40, 194),
    'Groove_3.lateral_2': (24, 130),
    'Groove_4.lateral_2': (24, 130),
    'Tower.top': (16, 64),
    'Bore.wall': (3, 145),
    'Tower.lateral': (95, 650),
    'Tray.bottom': (2, 5),
}


# First case pays the castle build (~115s on a slow runner); 300s is too tight (#3679).
@pytest.mark.timeout(900)
class TestCastleSplitPin:
    """Identical groups and edge keys for every castle split name."""

    @pytest.mark.parametrize(
        'identifier,pieces,n_edges',
        [(ident, n, e) for ident, (n, e) in CASTLE_SPLIT_PIN.items()],
        ids=list(CASTLE_SPLIT_PIN),
    )
    def test_pieces_edges_and_keys(self, identifier, pieces, n_edges):
        face = _face('castle_dice_tower', identifier)
        group = face._matched_occ_faces()
        edges = face.edges
        keys = [_edge_key(e) for e in edges]
        assert len(group) == pieces
        assert len(edges) == n_edges
        assert len(keys) == n_edges
        assert keys == [_edge_key(e) for e in face.edges]

    def test_castle_edge_keys_hash(self):
        """One digest for every castle split name's resolver keys."""
        payload = {}
        for ident in CASTLE_SPLIT_PIN:
            face = _face('castle_dice_tower', ident)
            payload[ident] = [_edge_key(e) for e in face.edges]
        blob = json.dumps(payload, sort_keys=True)
        digest = hashlib.sha256(blob.encode()).hexdigest()
        assert digest == CASTLE_SPLIT_KEY_SHA256


class TestNoExampleLosesEdges:
    """A change to a shared resolver earns a sweep.

    ``MOVED`` is every shipped name bound to more than one OCC
    face. Past the original split walls, the extra names are one
    semantic face cut into coplanar pieces, or a shell inner that
    is five faces by design. No edges are lost.

    Parametrized per example so no single test carries the old
    ~135 s module fixture (#3262). Both checks still run for every
    shipped file; the assertions are the per-stem slice of ``MOVED``
    and ``empty == []``.
    """

    @pytest.mark.parametrize('path', example_params())
    def test_only_the_split_faces_moved(self, path):
        moved, _ = _CACHE.sweep(path)
        assert moved == moved_for(MOVED, path.stem)

    @pytest.mark.parametrize('path', example_params())
    def test_every_face_that_bound_still_has_edges(self, path):
        """The direction that would be a regression: a face that used to
        enumerate edges returning none."""
        _, empty = _CACHE.sweep(path)
        assert empty == []
