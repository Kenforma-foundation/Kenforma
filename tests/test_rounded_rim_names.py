"""
tests/test_rounded_rim_names.py
===============================
Whole-face rounding names the hole rims it rounds, as well as the sides.

**The gap this closes.** Whole-face rounding takes every edge of the
named face. A hole that opens onto that face brings its rim, and OCC
rounds a rim into a **torus** — which `<face>.side_<i>.<kind>` has no
name for, because `side_<i>` is derived from the host's *profile* and a
rim is not on the profile. Measured before the fix, on the shipped
bracket: **8 rounding faces built, 4 named** on either cap; on
`sae_manifold`'s `Block.top`, 5 built and 4 named.

That gap is why `examples/bracket.kenforma` carries no fillet and why
`sae_manifold`'s went on `Block.bottom` — the cap with no port through
it. `tests/test_example_sae_manifold_fillet.py` states the rule:
*"shipping an example that reintroduces it would be worse than shipping
no example"*, with `test_built_and_named_agree` asserting
`rounded == len(named)`. This file makes that assertion hold on the caps
it could not hold on before.

The spelling, and what is *not* changing
---------------------------------------
A rim's face belongs to two features at once — the cap it lies in and
the hole that pierced it — so the identifier says both, cap first::

    Boss1.top.Cut1.rim.fillet                        # the seed hole
    Boss1.top.HolePattern.instance_2.Cut1.rim.fillet
    Block.top.InletPort_counterbore.rim.fillet       # not patterned

Cap first because the rounding created the face and
`<face>.side_<i>.<kind>` already reads that way. The hole's own
identifier then follows **unchanged** — including a pattern's
`instance_<i>` and the bare form its seed already uses — so anybody who
can spell the hole can spell its rim by appending `.rim.<kind>`.

**Added alongside, never replacing.** Every `side_<i>` name is the name
it was; no existing identifier changes spelling, moves, or disappears.
That is deliberate: Andrew's replace-or-add-alongside question about
role names is still open, and nothing here prejudges it.

What it refuses
---------------
The kernel tier has no OpenCASCADE, so every rim has to be *proved* from
the feature tree. A hole whose profile is not a single circle, one on a
plane not parallel to the host's, one that stops short of the cap, one
that falls off the face, a pattern this cannot place — each names
nothing and leaves the gap that was there before. Sound rather than
complete, the same discipline `_mark_consumed_sides_removed` states: a
missed rim is a gap, a false one is a name for a face that is not on the
solid, which is the #302/#322/#374 failure this whole family is about.

Binder follow-up (OCC seat, Wave 137 / 138)
-------------------------------------------
`expected_attrs` now predicts a torus for ``.rim.fillet`` from the
fillet's ``radius_si`` and the hole's cylinder wall, and a 45° cone
for ``.rim.chamfer`` from the chamfer's ``distance_si``. Those binds
are asserted in ``test_drawing_binding_expected.py`` /
``test_drawing_binding_match.py`` / ``test_drawing_binding_occ.py``,
not here. This file still only names the rims.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.part import Material, Part
from kenforma.runner import KenformaRunner
from kenforma.units import UnitSystem, degree, inch

EXAMPLES = Path(__file__).parent.parent / 'examples'
BRACKET = EXAMPLES / 'bracket.kenforma'
SAE = EXAMPLES / 'sae_manifold.kenforma'


def _rounded(source_path, cap, radius_in, *, strip_from=None, tmp_path):
    """A shipped example plus a whole-face rounding on ``cap``."""
    source = Path(source_path).read_text(encoding='utf-8')
    if strip_from is not None:
        source = source[:source.index(strip_from)]
    source += (f"\npart.fillet(part.named_face({cap!r}), "
               f"radius={radius_in} * inch, name='RimProbe')\n")
    path = tmp_path / 'probe.kenforma'
    path.write_text(source, encoding='utf-8')
    result = KenformaRunner().run(str(path))
    assert result.success, result.errors
    return result.part


def rounding_names(part, kind='fillet'):
    return sorted(f.identifier for f in part._face_registry.all_faces()
                  if f.identifier.endswith('.' + kind))


def rim_names(part):
    return [n for n in rounding_names(part) if '.rim.' in n]


def plate(*, holes='circular', count=6, skip=None, blind=False,
          cap='Plate.top', radius_in=0.05, off_the_face=False):
    """A square plate with a ring of holes, rounded on one cap.

    The fixture the shipped examples cannot provide: a circular pattern,
    a `skip` list, a blind hole, and a hole placed off the plate — none
    of which any `.kenforma` in `examples/` exercises against a rounding.
    """
    part = Part(units=UnitSystem(length=inch, angle=degree),
                name='rim_plate', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline([(-3 * inch, -3 * inch), (3 * inch, -3 * inch),
                     (3 * inch, 3 * inch), (-3 * inch, 3 * inch)])
        return sk

    part.extrude(outline, depth=0.5 * inch, name='Plate')
    top = part.offset_plane(part.XY_plane, offset=0.5 * inch)
    centre_x = 20.0 if off_the_face else 2.0

    @part.sketch(top, name='hole_sk')
    def hole_sk(sk):
        if holes == 'slot':
            sk.polyline([(1.5 * inch, -0.2 * inch), (2.5 * inch, -0.2 * inch),
                         (2.5 * inch, 0.2 * inch), (1.5 * inch, 0.2 * inch)])
        else:
            sk.circle(sk.point(centre_x * inch, 0.0 * inch),
                      radius=0.2 * inch)
        return sk

    hole = part.cut_extrude(hole_sk, depth=(0.25 if blind else 0.5) * inch,
                            direction='-Z', name='Hole')
    if holes == 'circular':
        part.pattern_circular(hole, axis='Z', count=count,
                              angle=360 * degree, skip=skip or [],
                              name='Ring')
    part.fillet(part.named_face(cap), radius=radius_in * inch, name='EB')
    return part


# ── The spelling, index by index ─────────────────────────────────────────────


class TestTheShippedBracketsCaps:
    """A linear pattern of through holes, on the flagship example."""

    @pytest.mark.parametrize('cap', ['Boss1.top', 'Boss1.bottom'])
    def test_the_eight_names_exactly(self, cap, tmp_path):
        """Index by index, not as a set: a rim named for the wrong
        instance is a callout on the wrong hole, and a set comparison
        would not see it."""
        part = _rounded(BRACKET, cap, 0.0625, tmp_path=tmp_path)
        assert rounding_names(part) == sorted(
            [f'{cap}.Cut1.rim.fillet']
            + [f'{cap}.HolePattern.instance_{i}.Cut1.rim.fillet'
               for i in (1, 2, 3)]
            + [f'{cap}.side_{i}.fillet' for i in range(4)])

    def test_the_seed_uses_the_bare_hole_name(self, tmp_path):
        """Instance 0 carries no pattern prefix anywhere else in
        kenforma — `Cut1.wall`, not `HolePattern.instance_0.Cut1.wall` —
        and a rim follows the hole's own spelling rather than inventing
        a second convention."""
        part = _rounded(BRACKET, 'Boss1.top', 0.0625, tmp_path=tmp_path)
        assert 'Boss1.top.Cut1.rim.fillet' in rim_names(part)
        assert not any('instance_0' in n for n in rim_names(part))

    def test_the_side_names_are_untouched(self, tmp_path):
        """Added alongside. Nothing about `side_<i>` changes, which is
        what keeps this clear of Andrew's open replace-or-add decision."""
        part = _rounded(BRACKET, 'Boss1.top', 0.0625, tmp_path=tmp_path)
        assert [n for n in rounding_names(part) if '.side_' in n] == [
            f'Boss1.top.side_{i}.fillet' for i in range(4)]

    def test_a_chamfer_says_chamfer(self, tmp_path):
        """The suffix is the feature's kind, as `side_<i>`'s is."""
        source = BRACKET.read_text(encoding='utf-8') + (
            "\npart.chamfer(part.named_face('Boss1.top'), "
            "distance=0.0625 * inch, name='RimProbe')\n")
        path = tmp_path / 'chamfered.kenforma'
        path.write_text(source, encoding='utf-8')
        part = KenformaRunner().run(str(path)).part
        assert 'Boss1.top.Cut1.rim.chamfer' in rounding_names(part, 'chamfer')


class TestTheShippedManifold:

    def test_the_port_rims_the_top_and_not_the_bottom(self, tmp_path):
        """`InletPort_counterbore` spans [35.56, 38.1] mm in a block
        spanning [0, 38.1], so it opens on the top cap and nowhere near
        the bottom. `InletPort` itself spans [20.625, 35.56] and opens
        on neither — it is inside the counterbore."""
        top = _rounded(SAE, 'Block.top', 0.03,
                       strip_from='EDGE_BREAK = ', tmp_path=tmp_path)
        assert rim_names(top) == ['Block.top.InletPort_counterbore.rim.fillet']

        bottom = _rounded(SAE, 'Block.bottom', 0.125,
                          strip_from='EDGE_BREAK = ', tmp_path=tmp_path)
        assert rim_names(bottom) == []

    def test_the_shipped_example_gains_nothing(self):
        """`sae_manifold` ships a fillet on `Block.bottom`, the cap with
        no port through it, so this change must leave it exactly as it
        was — four names, no rim. It is also why no `EXAMPLE_HASHES` row
        moves."""
        part = KenformaRunner().run(str(SAE)).part
        assert rounding_names(part) == [
            f'Block.bottom.side_{i}.fillet' for i in range(4)]


# ── What it refuses, and why each refusal is the safe answer ─────────────────


class TestItNamesNothingItCannotProve:

    def test_a_blind_hole_does_not_rim_the_far_cap(self):
        """The hole enters the top and stops halfway. A rim on the
        bottom would name a torus that is not on the solid."""
        assert rim_names(plate(blind=True, cap='Plate.bottom')) == []

    def test_but_it_does_rim_the_cap_it_enters(self):
        """The other half, so the test above is not passing because
        blind holes are refused outright."""
        assert len(rim_names(plate(blind=True, cap='Plate.top'))) == 6

    def test_a_non_circular_hole_names_no_rim(self):
        """A slot's rim is not a torus and `_circular_cut_disc` refuses
        it. The gap stays visible rather than being guessed at."""
        assert rim_names(plate(holes='slot')) == []

    def test_a_hole_off_the_face_names_no_rim(self):
        """Placed 20 inches out on a 6-inch plate: it cuts nothing, so
        it rounds nothing. The same reason a pattern instance that walks
        off a plate is not named a wall."""
        assert rim_names(plate(off_the_face=True)) == []

    def test_a_skipped_instance_is_not_rimmed(self):
        """`circular_pattern_skips` is the shared definition, so this
        cannot drift from what the evaluator cuts — and `skip` does not
        renumber, so the survivors keep their own indices."""
        names = rim_names(plate(skip=[1, 3]))
        assert names == sorted([
            'Plate.top.Hole.rim.fillet',
            'Plate.top.Ring.instance_2.Hole.rim.fillet',
            'Plate.top.Ring.instance_4.Hole.rim.fillet',
            'Plate.top.Ring.instance_5.Hole.rim.fillet',
        ])


# ── Against the solid OpenCASCADE actually builds ───────────────────────────


@pytest.mark.occ
class TestBuiltAndNamedAgree:
    """The assertion the whole change exists to make true.

    Counting names against a literal would pass if the evaluator's
    rounding changed underneath it. What is counted is the rounding
    faces **on the B-rep** — cylinders past the host's own, plus every
    torus — against the names in the registry.
    """

    def _rounding_faces(self, part, plain_cylinders):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
        from OCC.Core.GeomAbs import GeomAbs_Cylinder, GeomAbs_Torus
        from OCC.Core.TopAbs import TopAbs_FACE
        from OCC.Core.TopExp import TopExp_Explorer
        from OCC.Core.TopoDS import topods
        from OCC.Core.TopTools import TopTools_IndexedMapOfShape

        from kenforma.export.step import FeatureEvaluator

        evaluator = FeatureEvaluator(part)
        solid = evaluator.evaluate()[1][0]
        assert evaluator.warnings == [], evaluator.warnings

        seen, walk = TopTools_IndexedMapOfShape(), \
            TopExp_Explorer(solid, TopAbs_FACE)
        while walk.More():
            seen.Add(walk.Current())
            walk.Next()
        cylinders = toruses = 0
        for i in range(1, seen.Size() + 1):
            kind = BRepAdaptor_Surface(topods.Face(seen.FindKey(i))).GetType()
            cylinders += kind == GeomAbs_Cylinder
            toruses += kind == GeomAbs_Torus
        return (cylinders - plain_cylinders) + toruses

    @pytest.mark.parametrize('cap', ['Boss1.top', 'Boss1.bottom'])
    def test_the_bracket(self, cap, tmp_path):
        """Was 8 built against 4 named, on either cap. The four bolt
        holes are the plate's only cylinders before rounding."""
        part = _rounded(BRACKET, cap, 0.0625, tmp_path=tmp_path)
        assert self._rounding_faces(part, 4) == len(rounding_names(part)) == 8

    def test_the_manifolds_top(self, tmp_path):
        """Was 5 built against 4 named. The block's two port bores are
        its cylinders before rounding."""
        part = _rounded(SAE, 'Block.top', 0.03,
                        strip_from='EDGE_BREAK = ', tmp_path=tmp_path)
        assert self._rounding_faces(part, 2) == len(rounding_names(part)) == 5

    def test_the_manifolds_bottom_is_what_it_always_was(self, tmp_path):
        """The shipped case, unchanged: no rim, four for four."""
        part = _rounded(SAE, 'Block.bottom', 0.125,
                        strip_from='EDGE_BREAK = ', tmp_path=tmp_path)
        assert self._rounding_faces(part, 2) == len(rounding_names(part)) == 4

    @pytest.mark.parametrize('skip,expected', [(None, 10), ([1, 3], 8)])
    def test_a_circular_pattern(self, skip, expected, tmp_path):
        """No shipped example rounds a cap a circular pattern passes
        through, so this is the only place the rotation is checked
        against a solid rather than argued for.

        Six holes and four sides is ten; `skip=[1, 3]` cuts two holes
        and takes two rims with them.
        """
        part = plate(skip=skip)
        built = self._rounding_faces(part, 6 - len(skip or []))
        assert built == len(rounding_names(part)) == expected

    def test_a_blind_pattern_on_the_far_cap(self, tmp_path):
        """Four for four: the holes never reach this cap."""
        part = plate(blind=True, cap='Plate.bottom')
        assert self._rounding_faces(part, 6) == len(rounding_names(part)) == 4


# ── Hashes ──────────────────────────────────────────────────────────────────


class TestWhatThisDoesToGeometryHashes:

    def test_no_shipped_example_gains_a_rim_name(self):
        """Shipped examples stay rim-free. The bolted pad eye fillets
        each crown cheek before the hoist bore, so the bore does not
        mint a ``.rim.`` name. `sae_manifold` is still the fillet that
        has no rim. `tests/test_geometry_hash.py` is the enforcement;
        this says the face set stays empty."""
        found = {}
        for path in sorted(EXAMPLES.glob('*.kenforma')):
            result = KenformaRunner().run(str(path))
            for part in ([result.part] if result.part is not None
                         else [i.part for i in result.assembly.instances]):
                rims = rim_names(part)
                if rims:
                    found[path.stem] = rims
        assert found == {}

    def test_a_part_that_does_gain_one_hashes_differently(self):
        """Stated rather than implied, because it is a real consequence:
        `part_geometry_hash` composes face *identifiers* as well as
        feature hashes, so a part that gains rim names does hash
        differently. That is by design — the face set is part of what
        the hash answers "which drawings does this change affect" with —
        and it is why the claim above is about shipped examples rather
        than about naming being hash-neutral in general.
        """
        from kenforma.geometry import _propagation
        from kenforma.geometry.hashing import part_geometry_hash

        with_rims = part_geometry_hash(plate())

        real = _propagation._rim_suffixes
        try:
            _propagation._rim_suffixes = lambda *a, **k: []
            without = part_geometry_hash(plate())
        finally:
            _propagation._rim_suffixes = real

        assert with_rims != without
