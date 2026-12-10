"""
tests/test_edge_numbering_is_derivable.py
=========================================
`<face>.edge_<N>` is decided by the geometry, not by OCC's traversal.

**The defect**, measured by the GPU seat in #433
(`docs/gpu-edge-pick-route2-2026-09-09.md` §1) while pricing a CPU-only
edge predictor. `NamedFace.edges` sorted on the **3D start point rounded
to 1 µm**, and every edge meeting another at a vertex shares that key
with it — 621 of 788 shipped faces tied, including every one of 142
cylinders and every one of 192 cones. Python's sort is stable, so a tie
fell through to `TopExp_Explorer` order. **On four faces in five the
index came from OCC's traversal**, which nothing outside OCC reproduces
— so the docstring's promise of a stable lexicographic order was not
true of most faces, and no predictor could ever hand out the number.

**The fix**, theirs: sort on the `(start, midpoint, end)` triple the
same function already computes for de-duplication, with the endpoints
ordered so the direction OCC happened to traverse the edge in drops out.
Ordering them is not cosmetic — measured over `examples/`, it changes
the order on **551 of the 1,134** faces that carry edges.

**What this file pins** is the property that makes the number usable:
that the key decides it and nothing else. A sort is stable, so a tie is
broken by the order the edges arrived in — so the discriminating test
is not "does one build equal another" but **"would a different arrival
order have given a different answer"**. Measured by permuting each
face's edge list and re-sorting. The two-builds and two-feature-orders
tests are kept as the user-visible promise, but they passed under the
old rule too and are labelled as such.

`tests/test_gpu_edge_numbering_occ.py` (the GPU seat's) measures the tie
rates on the shipped set and is the file that fails if the sort rule
regresses. This one is about the consequence.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, inch

pytestmark = pytest.mark.occ

#: The marker and the guard do two different jobs and both are needed.
#: `@pytest.mark.occ` **selects a tier** — it is what `-m "not occ"`
#: deselects on the pure run — and it does not skip anything on its own.
#: A seat running the whole suite on a machine without pythonocc-core
#: passes no marker filter, so these are collected and *executed*, and
#: every one of them reaches OCC: `edge_sort_key` imports
#: `BRepAdaptor_Curve`, and `NamedFace.edges` returns `[]` without a
#: built solid, so an index into it raises. Thirteen of the sixteen
#: failed that way before this line existed. `importorskip` is what
#: turns that into a skip. Same defect as #320, same fix.
pytest.importorskip('OCC.Core',
                    reason='pythonocc-core required to enumerate edges')

REPO_ROOT = Path(__file__).resolve().parent.parent


def _part() -> Part:
    return Part(name='edge_probe', material=Material.steel(),
                units=UnitSystem(length=inch, angle=degree),
                registry=ColorRegistry())


def plate(*, hole_first: bool) -> Part:
    """A plate with a round hole and a square pocket, cut in either
    order.

    The two cuts do not touch, so the solid is the same either way —
    which makes the feature order a pure relabelling, and any change in
    the numbering a change that came from the build rather than from the
    geometry.
    """
    part = _part()
    zero = 0 * inch

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline([(zero, zero), (6 * inch, zero),
                     (6 * inch, 4 * inch), (zero, 4 * inch)])
        return sk

    part.extrude(outline, depth=0.5 * inch, name='Plate')
    top = part.offset_plane(part.XY_plane, offset=0.5 * inch)

    @part.sketch(top, name='hole_sk')
    def hole_sk(sk):
        sk.circle(sk.point(1.5 * inch, 2 * inch), 0.5 * inch, name='h')
        return sk

    @part.sketch(top, name='pocket_sk')
    def pocket_sk(sk):
        sk.polyline([(4 * inch, 1 * inch), (5 * inch, 1 * inch),
                     (5 * inch, 3 * inch), (4 * inch, 3 * inch)])
        return sk

    def cut_hole():
        part.cut_extrude(hole_sk, depth=0.5 * inch, name='Hole')

    def cut_pocket():
        part.cut_extrude(pocket_sk, depth=0.25 * inch, name='Pocket')

    for step in ((cut_hole, cut_pocket) if hole_first
                 else (cut_pocket, cut_hole)):
        step()
    return part


def numbering(part: Part) -> dict:
    """``{edge identifier: rounded 3D midpoint}`` for the whole part.

    Keyed by identifier and valued by geometry, so a mismatch says
    *which* edge moved and where it went, rather than only that a list
    differs.
    """
    out = {}
    for face in part.named_faces():
        for edge in face.edges:
            out[edge.identifier] = tuple(round(float(c), 6)
                                         for c in edge.midpoint)
    return out


# ── The property the number has to have ──────────────────────────────────────


class TestTheNumberIsDecidedByTheKeyAndNothingElse:
    """The property that actually changed, and the only one here that
    tells the two rules apart.

    A sort is stable, so whenever two edges share a key the answer is
    decided by *the order they arrived in* — which is
    ``TopExp_Explorer``'s. So the discriminating question is not "does
    one build equal another" (it did before too, one process and one
    traversal) but **"would a different arrival order have given a
    different answer"**. Under the old key, on four faces in five, yes.
    """

    def _sorted_geometry(self, edges, order):
        from kenforma.geometry.face import edge_geom_key, edge_sort_key

        shuffled = [edges[i]._occ_edge for i in order]
        return [edge_geom_key(e) for e in sorted(shuffled, key=edge_sort_key)]

    def test_permuting_the_edges_does_not_change_the_numbering(self):
        """Every face of the fixture, under every rotation of its edge
        list.

        Compared by **geometry**, not by edge identity, which is what
        makes the remaining ties acceptable: a cylinder's seam appears
        twice as the same curve, so swapping the two copies is a
        difference nothing can see. A tie between two *different*
        curves would show here immediately.
        """
        part = plate(hole_first=True)
        faces_checked, disagreed = 0, []
        for face in part.named_faces():
            edges = face.edges
            if len(edges) < 2:
                continue
            faces_checked += 1
            n = len(edges)
            reference = self._sorted_geometry(edges, list(range(n)))
            for shift in range(1, n):
                order = [(i + shift) % n for i in range(n)]
                if self._sorted_geometry(edges, order) != reference:
                    disagreed.append((face.identifier, shift))
                    break
        assert faces_checked > 5, faces_checked
        assert disagreed == []

    def test_orienting_the_edge_is_not_what_the_ordering_is_for(self):
        """A fact worth writing down, because it makes the obvious test
        of the endpoint ordering a test of nothing.

        `TopoDS_Edge.Reversed()` flips the edge's *orientation*, and
        `BRepAdaptor_Curve` reads the underlying curve, which the
        orientation does not touch. So an edge and its reverse already
        key alike with or without the ordering, and a test built on
        `Reversed()` passes however `edge_sort_key` is written. What the
        ordering is for is the next test: two **different** edges that
        are one curve walked opposite ways.
        """
        from kenforma.geometry.face import edge_geom_key

        part = plate(hole_first=True)
        differed = [edge.identifier
                    for face in part.named_faces()
                    for edge in face.edges
                    if edge_geom_key(edge._occ_edge)
                    != edge_geom_key(edge._occ_edge.Reversed())]
        assert differed == []

    def test_the_endpoint_ordering_changes_the_answer_on_the_shipped_set(self):
        """The measurement that justifies ordering the endpoints at all.

        Written as a band rather than an exact count, so that adding an
        example moves it without breaking the file: on 2026-09-09,
        ordering the endpoints changed the sorted order on **551 of the
        1,134** faces in `examples/` that carry edges. Drop the
        ordering and this fails, which is the point — it is the half of
        the key that no other test in the tree exercises.
        """
        from kenforma.geometry.face import edge_geom_key, edge_sort_key
        from kenforma.runner import KenformaRunner

        faces = changed = 0
        for path in sorted((REPO_ROOT / 'examples').glob('*.kenforma')):
            result = KenformaRunner().run(str(path))
            parts = ([result.part] if result.part is not None
                     else [i.part for i in result.assembly.instances])
            for part in parts:
                if part is None:
                    continue
                for face in part.named_faces():
                    occ = [e._occ_edge for e in face.edges]
                    if not occ:
                        continue
                    faces += 1
                    if (sorted(occ, key=edge_sort_key)
                            != sorted(occ, key=edge_geom_key)):
                        changed += 1

        assert faces > 900, faces
        fraction = changed / faces
        assert fraction > 0.3, (
            f'ordering the endpoints changed only {changed} of {faces} '
            f'faces ({fraction:.1%}). If it has fallen to nothing the '
            f'ordering has been dropped from `edge_sort_key`; measured '
            f'at 551 of 1,134 (48.6%) on 2026-09-09.')


class TestTheSameGeometryGetsTheSameNumber:
    """The user-visible promise. Both of these passed under the old
    rule too — one process gives one traversal, so nothing here forces
    a tie to be broken differently — and they are kept because they are
    the promise the docstring makes, not because they catch the defect.
    `TestTheNumberIsDecidedByTheKeyAndNothingElse` is what catches it.
    """

    def test_two_builds_of_one_part_number_alike(self):
        first, second = numbering(plate(hole_first=True)), \
            numbering(plate(hole_first=True))
        assert first == second
        assert first, 'the fixture bound no edges at all'

    def test_and_so_do_two_feature_orders_of_one_solid(self):
        """Cutting the pocket before the hole hands OCC a different
        history for the same solid. Every edge is compared by
        identifier *and* by where it is in space, so a permutation
        shows up as a mismatch rather than as an equal count."""
        assert numbering(plate(hole_first=True)) \
            == numbering(plate(hole_first=False))

    def test_the_two_orders_really_do_build_the_same_solid(self):
        """Otherwise the test above is comparing two different parts and
        would be free to pass for the wrong reason."""
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps

        from kenforma.export.step import FeatureEvaluator

        def volume(part):
            props = GProp_GProps()
            brepgprop.VolumeProperties(
                FeatureEvaluator(part).evaluate()[1][0], props)
            return round(props.Mass(), 6)

        assert volume(plate(hole_first=True)) \
            == volume(plate(hole_first=False))


# ── The shipped drawings that name an index ──────────────────────────────────


class TestTheShippedDrawingsStillNameTheSameEdges:
    """The cost the write-up missed, and the reason it is a test.

    #433 reported that nothing in `examples/` or `drawings/` names an
    `edge_<N>` and put the cost at 52 test references. That is true of
    the *string*: what shipped `.kendraw` files name is the same
    number spelled `.edges[N]` — `sae_manifold` and `starfighter_wing`.
    `coffee_mug` left this list when its sheet stopped indexing edges.
    A renumbering
    does not break them, which is worse than breaking them: the
    dimension still resolves, to a different edge.

    Four of the twelve moved, all in `starfighter_wing`, and its
    indices were updated in the same change. The literals below are the
    3D midpoints those dimensions attached to **before** the sort
    changed, so this fails if the update was wrong or if a later change
    moves them again.
    """

    CASES = [
        ('sae_manifold', 'Block.side_0', 0, (0.0, 0.0, 20.6375)),
        ('sae_manifold', 'Block.side_1', 0, (76.2, 0.0, 20.6375)),
        ('sae_manifold', 'Block.side_2', 0, (0.0, 50.8, 20.6375)),
        ('sae_manifold', 'Block.side_3', 0, (0.0, 0.0, 20.6375)),
        ('starfighter_wing', 'WingRoot', 1, (0.0, 6.985, -71.12)),
        ('starfighter_wing', 'WingRoot', 2, (0.0, 6.985, 71.12)),
        ('starfighter_wing', 'WingTip', 1, (406.4, 6.985, 23.876)),
        ('starfighter_wing', 'WingTip', 2, (406.4, 6.985, 87.884)),
    ]

    @pytest.mark.parametrize('example,identifier,index,midpoint', CASES,
                             ids=[f'{c[0]}:{c[1]}[{c[2]}]' for c in CASES])
    def test_the_index_a_drawing_names_is_the_edge_it_meant(
            self, example, identifier, index, midpoint):
        from kenforma.runner import KenformaRunner

        part = KenformaRunner().run(
            str(REPO_ROOT / 'examples' / f'{example}.kenforma')).part
        got = tuple(round(float(c), 6)
                    for c in part.named_face(identifier).edges[index].midpoint)
        assert got == midpoint

    def test_no_other_shipped_drawing_names_an_index(self):
        """If a fourth one starts to, it needs a row above — otherwise
        the next renumbering moves it silently."""
        named = sorted(
            p.name for p in (REPO_ROOT / 'drawings').glob('*.kendraw')
            if not p.name.startswith('.')
            and '.edges[' in p.read_text(encoding='utf-8'))
        assert named == ['sae_manifold.kendraw',
                         'starfighter_wing.kendraw']
