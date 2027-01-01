"""
tests/test_through_cut_floor_baseline.py
========================================
What `expected_attrs` says about every `.bottom` on every shipped
example, and whether it binds.

**This pins a baseline, not a target.** 62 of these predictions are
phantoms — a plane confidently reported at a position where the solid
has no face — and the number is here so the next attempt at the
through-cut test is measured against the tree instead of against a
paragraph.

The defect, stated correctly
----------------------------
PR #402 flagged this as *"the through-cut `.bottom` named regardless of
span"*, which puts it in the wrong place. A face identifier persisting
for geometry that has left the boundary is **deliberate** — `FaceStatus`'
docstring: *"Faces stay in the registry even after they vanish … so a
user reference can get a precise diagnostic rather than a confusing
'face not found.'"*

The defect is one level down. `_cut_extrude_attrs` decides through-cut
by *"depth equals any prior extrude's depth"*, and its own comment says
what that misses: a cut authored to over-pierce, and a host built by
revolve. Those *"predict a floor that isn't there"*. `tapped_flange`'s
four M6 holes were the over-pierce group and are no longer named.
The eighteen B16.5 flange bolt-hole and bore floors were the revolve
group: the binder now evaluates the revolved profile at the cut's
radius, so they classify ``nonexistent`` rather than as a phantom
plane.

Why the obvious fix is not here
-------------------------------
Axial-span containment against the union of prior extrudes was built and
measured: bound 66 → 61, phantoms 62 → 77. It fixes `tapped_flange`'s
four and recovers one pre-existing false positive, and it destroys five
correct `starfighter` bindings and creates seventeen new phantoms,
because a span union ignores the XY footprint — it drops bodies on other
sketch planes and drags in bodies nowhere near the hole.
`docs/through-cut-floor-2026-09-09.md` has the full diff and what a
sound test needs instead.

One thing that measurement taught, worth more than the numbers:
`assign_matches_multi` is a **global** assignment, so changing one
face's prediction reshuffles which face wins another. A per-face check
would have missed a `Disk.bottom` that went from bound to phantom
without its own branch being touched. Any binder change has to be
diffed whole-part, which is what `_classify` below does.
"""

from __future__ import annotations

from pathlib import Path

import pytest

EXAMPLES = Path(__file__).parent.parent / 'examples'

#: Measured on `main` at `8fac3ec`, 2026-09-09. A change that moves
#: these is not necessarily wrong — but it has to be deliberate, and the
#: PR that moves them says which way and why.
#:
#: **Re-measured after #410 landed**, and the move is a worked example of
#: why this file exists. The first draft was taken at `3d00daa` and read
#: 86 / 66 / 62 / 5-unknown. #410 taught the nested-pattern machinery to
#: name `BoltPattern.instance_1.Cut1.bottom` and to *decompose*
#: `BoltPattern.instance_1.RowPattern.instance_1.Cut1.bottom`, so on each
#: of the five nested-pattern plates one `.bottom` appeared and one
#: stopped being `unknown`. Both land on `nonexistent`, correctly: they
#: are through-cuts in a 2 × 2 bolt grid. Ten rows, `unknown` to zero,
#: and **the two numbers a fix is judged on did not move at all**.
#:
#: **The five `unknown` were all one identifier shape** —
#: `BoltPattern.instance_1.RowPattern.instance_1.Cut1.bottom`, one per
#: plate. `_decompose_identifier` peeled a single `instance_` prefix and
#: handed `RowPattern` to a per-kind derivation that has none, so the
#: face came back *"no derivation for feature kind 'pattern_linear'"*.
#: #410's chain-peeling resolved them. The bucket **left** the counts;
#: it did not arrive — a failure report reading `Right contains 1 more
#: item: {'unknown': 5}` is pytest naming the stale *expectation*, not a
#: new group in the tree.
#: **Moved once**, by the footprint through test
#: (`tests/test_through_cut_names_no_floor.py`). 55 `.bottom` names are
#: no longer minted at all — a cut proven to go clean through has no
#: floor — so they leave this population rather than moving between its
#: buckets: 51 of them the binder was already refusing as `nonexistent`,
#: and 4 were the `tapped_flange` phantoms below.
#:
#: **`plane-bound` did not move**, and that is the row that matters.
#: #415's span-union attempt took it 66 → 61; this spelling leaves all
#: 66 standing.
#:
#: **Moved again** by the revolve-at-radius through test in
#: ``expected._cut_covers_revolve_hosts``. The 18 B16.5 flange bolt
#: holes and bores were plane-phantoms because the host is a revolve,
#: and they are now ``nonexistent``: the profile at each cut's own
#: radius is fully covered. ``plane-bound`` still holds at 66 — the
#: five ``HingeBore`` floors the same-plane span union destroyed are
#: still bound.
#:
#: **Moved again** by the symmetric-extrude through test in
#: ``expected._symmetric_cut_covers_extrude_hosts``. Of the 40
#: remaining plane-phantoms, exactly one was a cut floor —
#: ``coffee_mug``'s ``FingerHole``, a symmetric punch through the
#: handle slab. It is now ``nonexistent``. The other 39 are
#: fusion-consumed extrude bottoms, a different class.
#: ``plane-bound`` still holds at 66.
#:
#: **Moved again** by INTERIOR-at-fusion
#: (``_mark_fused_extrude_caps_interior``). The eighteen
#: ``turbine_vane`` vane bottoms leave the active set — they are
#: still named, FaceStatus keeps vanished faces for a diagnostic,
#: but ``named_faces()`` no longer offers them to the binder. They
#: leave this population rather than moving to ``nonexistent``.
#: ``plane-bound`` still holds at 66 — ``HingeBore`` and the SAE
#: port floors are cut floors, and this rule never visits a cut.
#:
#: **Moved again** by INTERIOR for an extrude cap buried in a
#: revolve (``_mark_extrude_cap_buried_in_revolve``). Nine names
#: leave the active set: ``coffee_mug`` ``Handle.bottom``, and
#: ``RootPad.bottom`` four times on ``starfighter_fuselage`` plus
#: the same four on the assembly hull. They were plane-phantoms
#: (the fusion-interior note named them). ``plane-bound`` still
#: holds at 66. The remaining 12 were Strake / Boss / revolve vanes.
#:
#: **Moved again** by INTERIOR for a polygon cap on a non-convex
#: extrude host (even-odd + no proper crossing in
#: ``_profile_contained``). Five ``Strake.bottom`` names leave the
#: active set: the standalone wing and the four assembly copies.
#: They sit on ``Panel.top``; the planform is concave at the
#: leading-edge kink, which is why the convex reader refused them.
#: ``plane-bound`` still holds at 66. The remaining 7 are held:
#: Boss (end cap on the boundary) and the revolve vanes (not
#: contained). Measured again after #563 — no remaining ACTIVE
#: extrude cap is opposing+contained or fully inside a revolve.
#: ``tests/test_propagation_held_false_interior.py`` pins the
#: refusals. Claiming any of them would be a false INTERIOR.
#:
#: **Moved again** by plane-cap remnant grouping
#: (``match._with_plane_cap_remnants``). The five ``Boss.bottom``
#: names — standalone wing + four assembly copies — were one
#: circular cap the panel split into two proud remnants. The
#: predicted centre sat in the gap, both pieces scored 7.485, and
#: the gap gate refused them. They now bind as one surface (two
#: faces each). Not INTERIOR: the end cap is on the boundary and
#: a drawing can dimension it. ``plane-bound`` 66 → **72**,
#: ``plane-phantom`` 7 → **3**. Two of that +6 / −4 against the
#: #592 row are a re-measure on this tree (``pipe_reducer``
#: ``FullBore.bottom`` is a new outbid plane-phantom; one extra
#: bound ``.bottom`` arrived with later examples). The five Boss
#: names are this slice.
#:
#: **Moved again** by the residual-3 close. ``FullBore.bottom`` is
#: a hollow sweep whose start cap sits in air (``nonexistent``);
#: ``InletEye.bottom`` is a circular cap a later bore swallows
#: (REMOVED, leaves the population); ``ScrollBody.bottom`` shares
#: ``FrontRing.bottom``'s fused underside (same-side merge, not
#: INTERIOR). ``plane-bound`` 72 → **73**, ``plane-phantom`` 3 →
#: **0**, ``nonexistent`` 64 → **65**.
#:
#: **Re-measured on pythonocc-core 7.9.0**, 2026-09-26, against
#: the tree after ``3930d64d`` (the residual-3 close). The 73 / 0
#: / 65 cohort is still there. Ten examples landed after that
#: pin, and their ``.bottom`` names are the whole move:
#:
#: * ``castle_dice_tower`` — 116 ``plane-bound`` and 53
#:   ``plane-phantom``. The phantoms are the polygon joint,
#:   baffle, and exit cuts. Depth-equality, revolve-at-radius,
#:   and the symmetric-extrude rules do not see a polygonal
#:   cut through the round tower, and the solid probe still
#:   finds material behind 52 of the 53, so they stay predicted
#:   planes that no face wins.
#: * ``chamfered_block``, ``cut_plate``, ``filleted_block``,
#:   ``gdt_pad``, ``patterned_plate``, ``shelled_block`` — one
#:   ``plane-bound`` each.
#: * ``lifting_eye`` — two ``plane-bound``.
#: * ``first_hour`` — ``Pad.bottom`` is ``plane-bound``.
#:   ``Boss.bottom`` is INTERIOR: the union welds the contained
#:   start cap. The fused solid has no −Z face at the boss
#:   sketch plane, so it is not a held false INTERIOR. It
#:   leaves this census.
#: * ``pipe_expansion_loop`` — ``Loop.bottom`` and
#:   ``Bore.bottom`` are ``unknown``. The spine is a line+arc
#:   chain, which the predictor does not name.
#:
#: ``nonexistent`` did not move. ``plane-bound`` 73 → **199**
#: (73 + 126). ``plane-phantom`` 0 → **53**. ``unknown`` → **2**.
#:
#: **Moved again** by ``drilled_block`` (Examples backlog E1).
#: ``drilled_block|Block.bottom`` is one real floor. ``plane-bound``
#: 199 → **200**.
#:
#: **Moved again** by honest union INTERIOR on first_hour
#: ``Boss.bottom``. ``plane-bound`` 200 → **199**. ``HELD_BOSS``
#: 6 → **5** (starfighter_wing + 4 assembly copies). The comment
#: that called the first-hour boss a held false INTERIOR end cap
#: is contradicted by the solid.
#:
#: **Moved again** by ``variable_radius_fillet`` (G3/G8), 2026-10-01.
#: ``variable_radius_fillet|Box.bottom`` is one real floor. ``plane-bound``
#: 199 → **200**.
#:
#: **Moved again** by #3316. ``lifting_eye``'s Lug is a true
#: ``sk.arc`` crown (#3293). ``_outline_points`` refusing that
#: outline made ``_cut_reaches_through`` blind, so Bolt1–4 and
#: HoistBore predicted phantom ``.bottom`` floors. The five extras
#: were the arc outline, not RootFillet. ``_outline_bounds`` now
#: reads each arc's true extent (endpoints plus swept 0/90/180/270°
#: stations). ``plane-phantom`` 58 → **53**.
BASELINE = {
    'nonexistent':   65,   # unchanged since the residual-3 close
    'plane-bound':   201,  # + ai_design_loop_suspension_bracket|BaseFlange.bottom
    'plane-phantom': 53,   # castle_dice_tower polygon cuts; lifting_eye arc phantoms gone
    'unknown':       2,    # pipe_expansion_loop line+arc spine
}

#: The two groups worth naming, because they are the ones a fix targets.
#: The over-piercing group is **fixed** and is now zero: those four are
#: not named. The revolve-hosted group is **fixed** too: the binder
#: evaluates the revolved profile at the cut's radius, so the 18
#: flange floors are ``nonexistent`` rather than plane-phantoms.
OVER_PIERCING = 0          # was 4: tapped_flange's M6 holes, now unnamed
REVOLVE_HOSTED = 0         # was 18: both B16.5 flanges' bolt holes and bores
SYMMETRIC_EXTRUDE = 0      # was 1: coffee_mug FingerHole, now nonexistent
FUSION_CONTAINED = 0       # was 18: turbine_vane vane bottoms, now INTERIOR
BURIED_IN_REVOLVE = 0      # was 9: Handle + RootPad×4 + assembly RootPad×4
NONCONVEX_HOST = 0         # was 5: Strake × standalone + 4 assembly wings
#: Still in the population. Held as false INTERIOR — the end cap
#: / vane start is on the boundary, not a weld. The five wing
#: Boss names now *bind* (remnant grouping); they stay in this
#: census as ``plane-bound`` rather than leaving it. first_hour
#: ``Boss.bottom`` left: it is an honest INTERIOR weld.
HELD_BOSS = 5              # starfighter_wing + 4 assembly copies; now bound
HELD_IMPELLER_VANES = 6    # Vane1 seed + 5 clones; 0/17 in the inlet
HELD_TRANSPARENCY_VANES = 8  # inner + demo:inner; 1/9 on the hub OD
HOLLOW_SWEEP_OVERSHOOT = 0  # was 1: pipe_reducer FullBore.bottom
CONSUMED_CAP = 0            # was 1: volute InletEye.bottom, now REMOVED
SAME_SIDE_SHARE = 1         # volute ScrollBody.bottom, now plane-bound


def _classify():
    """``{part|identifier: verdict}`` for every `.bottom` in `examples/`.

    Whole-part, and deliberately so: the assignment is global, so a
    per-face probe cannot see a prediction change pushing some *other*
    face off its match.
    """
    pytest.importorskip('OCC.Core', reason='needs the built solids')
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    from kenforma.drawing.binding import assign_matches_multi, expected_attrs
    from kenforma.drawing.binding.occ_attrs import (
        occ_face_attrs, seam_split_groups,
    )
    from kenforma.export.step import FeatureEvaluator
    from kenforma.runner import KenformaRunner

    out = {}
    for path in sorted(EXAMPLES.glob('*.kenforma')):
        result = KenformaRunner().run(str(path))
        if result.errors:
            continue
        parts = ([(path.stem, result.part)] if result.part is not None
                 else [(f'{path.stem}:{i.name}', i.part)
                       for i in result.assembly.instances])
        for label, part in parts:
            try:
                shape, _ = FeatureEvaluator(part).evaluate()
            except Exception:                       # pragma: no cover
                continue
            faces, walk = [], TopExp_Explorer(shape, TopAbs_FACE)
            while walk.More():
                faces.append(topods.Face(walk.Current()))
                walk.Next()
            named = part.named_faces()
            predicted = {nf: expected_attrs(nf, part) for nf in named}
            matched = assign_matches_multi(
                list(predicted.items()),
                [(f, occ_face_attrs(f)) for f in faces],
                groups=seam_split_groups(faces))
            for nf in named:
                if not nf.identifier.endswith('.bottom'):
                    continue
                kind = predicted[nf].get('kind')
                if kind == 'plane':
                    kind = ('plane-bound' if nf in matched
                            else 'plane-phantom')
                out[f'{label}|{nf.identifier}'] = kind
    return out


@pytest.fixture(scope='module')
def verdicts():
    return _classify()


# Module fixture `verdicts` runs `_classify()` over every example (~115s+).
# The 300s occ default is too tight on a slow runner (#3679).
@pytest.mark.occ
@pytest.mark.timeout(900)
class TestTheBaseline:

    def test_the_counts_are_what_was_measured(self, verdicts):
        """If this fails, a change moved the through-cut answer. Say
        which way in the PR body and update the numbers deliberately —
        the point of the row is that it cannot move silently."""
        from collections import Counter

        assert dict(Counter(verdicts.values())) == BASELINE

    def test_the_over_piercing_group_is_fixed(self, verdicts):
        """`tapped_flange`'s four M6 holes cut clean through and used to
        predict a floor 12.7 mm below the part, in mid-air. Depth
        equality could not see it — 20.7 mm against an 8 mm disc — and
        this file said so, with *"fails when somebody fixes it, which is
        the good failure"*. It did, and this is the same assertion the
        other way up: the four are not in the population because they
        are no longer named."""
        m6 = {k: v for k, v in verdicts.items()
              if k.startswith('tapped_flange|M6_hole')}
        assert len(m6) == OVER_PIERCING

    def test_the_revolve_hosted_group_is_fixed(self, verdicts):
        """A bolt hole through a revolved flange: the profile at the
        cut's radius is the disc, not the hub, and the cut covers it.
        The 18 are still named — FaceStatus keeps vanished faces for
        a precise diagnostic — but they are ``nonexistent``, not
        plane-phantoms."""
        flange = {k: v for k, v in verdicts.items()
                  if k.startswith(('b165_flange|', 'b165_rtj_flange|'))}
        phantoms = [k for k, v in flange.items() if v == 'plane-phantom']
        gone = [k for k, v in flange.items() if v == 'nonexistent']
        assert len(phantoms) == REVOLVE_HOSTED, sorted(flange)
        assert len(gone) == 18, sorted(flange)
        assert all(k.endswith('.bottom') for k in gone)

    def test_the_symmetric_extrude_group_is_fixed(self, verdicts):
        """``FingerHole`` is a symmetric punch through the handle
        slab. The tree now proves the through-cut from the host's
        Y-width under the hole, so the floor is ``nonexistent``
        rather than a phantom plane."""
        mug = {k: v for k, v in verdicts.items()
               if k.startswith('coffee_mug|')}
        assert mug.get('coffee_mug|FingerHole.bottom') == 'nonexistent'
        phantoms = [k for k, v in mug.items()
                    if v == 'plane-phantom' and 'FingerHole' in k]
        assert len(phantoms) == SYMMETRIC_EXTRUDE

    def test_the_fusion_contained_group_left_the_population(self, verdicts):
        """``Vane1.bottom`` is still named — FaceStatus keeps it — but
        it is INTERIOR, so ``named_faces()`` no longer offers the
        binder a plane that is not on the solid. The eighteen leave
        this population rather than classifying ``nonexistent``."""
        vanes = [k for k in verdicts if k.endswith('Vane1.bottom')
                 and k.startswith('turbine_vane|')]
        assert len(vanes) == FUSION_CONTAINED, sorted(vanes)

    def test_the_buried_in_revolve_group_left_the_population(self, verdicts):
        """``Handle.bottom`` and the four ``RootPad.bottom`` names
        (seed + clones, and again on the assembly hull) are still
        named — FaceStatus keeps them — but they are INTERIOR, so
        they leave this population rather than classifying
        ``nonexistent``. Nine names; they were the documented
        phantoms of the revolve-host cluster."""
        handle = [k for k in verdicts if k.endswith('Handle.bottom')
                  and k.startswith('coffee_mug|')]
        pads = [k for k in verdicts if k.endswith('RootPad.bottom')]
        assert len(handle) + len(pads) == BURIED_IN_REVOLVE, (
            sorted(handle + pads))

    def test_the_nonconvex_host_group_left_the_population(self, verdicts):
        """``Strake.bottom`` is still named — FaceStatus keeps it —
        but it is INTERIOR, so it leaves this population rather
        than classifying ``nonexistent``. Five names (standalone
        wing + four assembly copies); they were the documented
        phantoms of the non-convex-host cluster."""
        strakes = [k for k in verdicts if k.endswith('Strake.bottom')]
        assert len(strakes) == NONCONVEX_HOST, sorted(strakes)

    def test_the_held_boss_group_stays_in_the_population(self, verdicts):
        """``Boss.bottom`` is still named and still a predicted plane.
        The hinge-boss end cap is on the boundary; retiring it would
        be a false INTERIOR. Five names (standalone + four assembly
        wings). Which of them bind is OCC's; this only pins that
        they have not left the census."""
        bosses = [k for k in verdicts if k.endswith('|Boss.bottom')]
        assert len(bosses) == HELD_BOSS, sorted(bosses)
        assert all(verdicts[k] in ('plane-bound', 'plane-phantom')
                   for k in bosses)

    def test_the_held_boss_group_now_binds(self, verdicts):
        """The panel splits each start cap into two proud remnants.
        Remnant grouping binds both pieces to the one name. Five
        phantoms → five floors; not a false INTERIOR."""
        bosses = [k for k in verdicts if k.endswith('|Boss.bottom')]
        assert len(bosses) == HELD_BOSS, sorted(bosses)
        assert all(verdicts[k] == 'plane-bound' for k in bosses)

    def test_the_held_impeller_vanes_stay_in_the_population(self, verdicts):
        """Ellipse at z = 0 sits outside the inlet annulus. Six
        names; 0 of 17 over-approx samples fall in the body. They
        stay ACTIVE and stay in this population."""
        vanes = [k for k in verdicts
                 if k.startswith('turbopump_impeller|')
                 and k.endswith('Vane1.bottom')]
        assert len(vanes) == HELD_IMPELLER_VANES, sorted(vanes)
        assert all(verdicts[k] in ('plane-bound', 'plane-phantom')
                   for k in vanes)

    def test_the_held_transparency_vanes_stay_in_the_population(self, verdicts):
        """Rectangle rooted 2 mm inside the hub OD. Eight names (part +
        assembly copy). 3 of 9 samples are the inner edge.
        Partial overlap; they stay in the population."""
        vanes = [k for k in verdicts if k.endswith('Vane0.bottom')]
        assert len(vanes) == HELD_TRANSPARENCY_VANES, sorted(vanes)
        assert all(verdicts[k] in ('plane-bound', 'plane-phantom')
                   for k in vanes)

    def test_the_hollow_sweep_overshoot_is_nonexistent(self, verdicts):
        """``FullBore`` starts 0.05\" before the large stub. The start
        cap is in air; predicting a plane there was the outbid
        phantom."""
        key = 'pipe_reducer|FullBore.bottom'
        assert verdicts.get(key) == 'nonexistent'
        phantoms = [k for k, v in verdicts.items()
                    if v == 'plane-phantom' and 'FullBore' in k]
        assert len(phantoms) == HOLLOW_SWEEP_OVERSHOOT

    def test_the_consumed_cap_left_the_population(self, verdicts):
        """``InletEye.bottom`` is still named — FaceStatus keeps it —
        but it is REMOVED, so it leaves this population. The 28 mm
        disc sits inside ImpellerBore."""
        eyes = [k for k in verdicts if k.endswith('|InletEye.bottom')]
        assert len(eyes) == CONSUMED_CAP, sorted(eyes)

    def test_the_same_side_underside_now_binds(self, verdicts):
        """``ScrollBody.bottom`` shares FrontRing's fused z = 0
        underside. Same-side merge, not INTERIOR."""
        key = 'volute_casing|ScrollBody.bottom'
        assert verdicts.get(key) == 'plane-bound'
        shared = [k for k, v in verdicts.items()
                  if v == 'plane-bound' and k.endswith('|ScrollBody.bottom')]
        assert len(shared) == SAME_SIDE_SHARE

    def test_the_real_floors_still_bind(self, verdicts):
        """The other side of the ledger, and the one a hasty fix breaks:
        200 `.bottom` names are floors that exist and are found. The
        span-union attempt cost five of them
        (`docs/through-cut-floor-2026-09-09.md`). first_hour
        ``Boss.bottom`` left this row when union marked it INTERIOR."""
        bound = [k for k, v in verdicts.items() if v == 'plane-bound']
        assert len(bound) == BASELINE['plane-bound']
        assert any(k.startswith('starfighter') and 'HingeBore' in k
                   for k in bound), 'the five the span union destroyed'
        assert any(k.startswith('sae_manifold|') and 'Port' in k
                   and k.endswith('.bottom') for k in bound), (
            'SAE port cut floors must stay bound')
