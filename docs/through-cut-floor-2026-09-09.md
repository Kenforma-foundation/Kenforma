# The through-cut floor: what my #402 flag actually was, and why the obvious fix is worse

**Measured by seat 1 (geometry kernel), 2026-09-09**, on `main` at
`3d00daa`, in a `micromamba` OCC environment (`docs/STATUS.md` §4's
recipe, pythonocc-core 7.9.3).

Recorded by the lead from PR #402's closing flag: *"the through-cut
`.bottom` named regardless of span"*. I built the fix, measured it, and
**it is a net regression**. This is that measurement, so the next
attempt starts from it rather than repeating it.

---

## First, my #402 wording was wrong

#402 said the propagator *names* `.bottom` whether or not the cut goes
clean through, and implied the name is the defect. It is not. A face
identifier persisting for geometry that is no longer on the boundary is
the **deliberate** design — `FaceStatus`' own docstring: *"Faces stay in
the registry even after they vanish from the B-rep boundary, so a user
reference can get a precise diagnostic rather than a confusing 'face not
found.'"*

The real defect is one level down, in the **binder**, and
`_cut_extrude_attrs` already states it in a comment:

> *"For Y-min we approximate 'through-cut' as 'depth equals any prior
> extrude's depth' … It does not cover a cut authored to over-pierce,
> nor a host built by revolve rather than extrude … Those cuts predict a
> floor that isn't there."*

So the question is not whether to name the face. It is whether
`expected_attrs` answers `nonexistent` (correct for a through cut) or
confidently predicts a **plane that is not on the solid**.

## The baseline, measured

Every `.bottom` on every shipped example, classified by what
`expected_attrs` says and whether it then binds to an OCC face:

| | count |
|---|---|
| `nonexistent` — correctly refused | 96 |
| plane, **bound** to a real face | 66 |
| plane, **unbound — a phantom** | 62 |

*(Re-measured at `8fac3ec` after #410 landed. The first pass, at
`3d00daa`, read 86 / 66 / 62 with five `unknown`: #410 taught the nested
patterns to name `BoltPattern.instance_1.Cut1.bottom` and to decompose
the doubly-nested one, so ten rows resolved to `nonexistent` — correctly,
they are through-cuts in a 2 × 2 grid — and `unknown` went to zero.
**Neither number a fix is judged on moved.** The comparison table below
was taken at `3d00daa` and its deltas are unaffected by this.)*

**62 phantoms** is the number worth improving. Eighteen of them are the
B16.5 flanges' bolt holes and bores (revolve host) — nine on each of the
two flanges, a count I first wrote as twenty from memory and the
baseline test corrected; four are `tapped_flange`'s M6
holes, which span −12.7…8.0 mm through an 8 mm disc — a 20.7 mm cut
authored to over-pierce, so depth equality (20.7 ≠ 8.0) never fires.

## The obvious fix, and its measured cost

Replace depth-equality with **axial-span containment**: a cut is through
when its span covers the union of the prior extrudes' spans on the same
sketch plane. It is sound-looking, uses `_extrude_axial_span`, which is
already there, and it does fix what it was aimed at.

| | before | after |
|---|---|---|
| bound | 66 | **61** |
| phantom | 62 | **77** |
| nonexistent | 86 | 76 |

**Worse on both numbers that matter.** What moved:

| change | count | verdict |
|---|---|---|
| `tapped_flange` M6 floors: phantom → nonexistent | 4 | ✅ the target |
| `turbine_vane` `CoolCut.bottom`: nonexistent → bound | 1 | ✅ a *pre-existing* false positive, recovered |
| `starfighter` `HingeBore.bottom`: **bound → nonexistent** | 5 | ❌ correct bindings destroyed |
| `turbine_vane` `CoolPattern.*`: nonexistent → phantom | 17 | ❌ |
| `volute_casing` `ImpellerBore.bottom`: nonexistent → phantom | 1 | ❌ |
| `turbine_vane` `Disk.bottom`: bound → phantom | 1 | ❌ collateral, see below |

### Why it fails, precisely

**The span union ignores the XY footprint, and that cuts both ways.**

- `starfighter`'s `HingeBore` spans −52.07…52.07 on XY. The only XY-plane
  body is `Boss` (−45.72…45.72), so the union test says "through" — but
  the bore actually terminates inside `Panel` and `Strake`, which are
  **XZ**-plane bodies the same-plane filter discards. Material is
  material whichever sketch plane made it; filtering by plane is wrong.
  Five real, *binding* floors destroyed.
- `volute_casing`'s `ImpellerBore` spans 0…50 and really does cut through
  the 50 mm casing, but the union drags in `DischargePipe` (25…125) and
  `InletEye` (0…100), which are nowhere near the bore's footprint, so the
  test under-fires and a correct `nonexistent` becomes a phantom.

**One change was collateral and worth knowing about:** `Disk.bottom` is
an *extrude* bottom that this branch never touches, and it still moved
from bound to phantom. `assign_matches_multi` is a **global** assignment,
so changing one face's prediction can reshuffle which face wins another.
Any measurement of a binder change has to be a whole-part diff; a
per-face check would have missed this entirely.

## What a real fix needs

The comment in `_cut_extrude_attrs` had it right all along: *"a sound
test needs the material's thickness **under the cut's own footprint**
rather than the part's overall extent."* Both failures above are that
sentence. Concretely:

1. the cut's footprint in the sketch plane — `_circular_cut_disc` and
   `_profile_points` already give it;
2. for each prior additive feature, whether its own footprint **overlaps**
   that one, on any sketch plane rather than only the cut's;
3. the union of the axial spans of just those overlapping bodies.

Step 2 is the work, and for a revolve host it means evaluating the
revolve's profile at the cut's radius — the 18 flange phantoms are
exactly that case, and they are the largest single group. `_revolve_
segments` is the starting point.

**Not attempted here.** The measurement says a partial fix is worse than
none, and the sound version is a piece of face-binding work rather than a
tidy-up — the OCC seat's area, with `docs/face-binding-status.md` as its
scoreboard. Recorded rather than started so whoever takes it knows the
baseline (66 / 62 / 96), the two failure modes, and that the global
assignment makes whole-part diffs mandatory.

`tests/test_through_cut_floor_baseline.py` pins the three counts, so the
next attempt is measured against a number in the tree rather than one in
this document.

---

## Follow-up, same day: the footprint version, built and shipped

The section above ends *"not attempted here"*. It has now been
attempted, along the line the last paragraph specified, and it works.

**The prescription that came back** was the one measured above — check
the span with `_extrude_axial_span` and drop `.bottom` when the cut goes
through — but aimed at the **propagator** rather than the binder. That
is a different change from the one this document measured, and a worse
one to get wrong: mispredicting a face leaves the name resolvable, while
not minting it makes `named_face` raise. Measured before building:

| | names dropped | of those, floors that **bind a real face** |
|---|---|---|
| same-plane span union (§ above, aimed at naming) | 86 | **5** |
| footprint overlap (shipped) | 55 | **0** |

The five are `HingeBore.bottom` on `starfighter_wing` and on the four
wings of `starfighter`, for exactly the reason § "Why it fails,
precisely" gives: the bore terminates inside XZ-plane bodies that a
same-plane filter discards.

**What shipped.** `_cut_reaches_through` takes every additive body whose
world box meets the cut's box *across* the cut — any sketch plane — and
asks whether the cut's extent along its own axis covers the union of
theirs. Boxes over-approximate, and that is the safe direction: a body
whose box meets the cut when the body does not can only make the answer
"not through", which keeps a name. `None` — keep the name — is the
answer for every case it cannot prove: a non-circular cut, a body it
cannot place, a cut that meets nothing.

**One thing the earlier measurement did not predict.** Reading the
profile through `_profile_points` left `bracket.kenforma` undecidable,
because its outline is four constrained `sk.line` calls rather than one
`sk.polyline` — the same two spellings the rim naming ran into in #400.
Through `_outline_points`, which reads both, the drop went 15 → 55 and
picked up the bracket, `angle_bracket`, `bolt_stack`, `engine_mount`,
`mount_plate` and `rocker_arm`.

### The ledger

| | before | after |
|---|---|---|
| `plane-bound` — a real floor, found | 66 | **66** |
| `plane-phantom` | 62 | **58** |
| `nonexistent` — refused | 96 | 45 |
| named `.bottom` in the population | 224 | 169 |

51 of the 55 were already being refused as `nonexistent`, so the binder
numbers move by only 4. That is not the point of the change: those 51
were names for faces the solid never had, which is #302's family, and
`named_face('Cut1.bottom')` on a through hole now raises instead of
answering with a face that is not there.

**Thirteen `EXAMPLE_HASHES` rows move**, all of them parts with a
through hole. The repeated values stayed repeated — the four
bracket-shaped parts still share one hash and the five plate-shaped ones
another — which is the pose-is-not-geometry property holding across the
change.

**Then attempted:** the 18 revolve-hosted phantoms. `_feature_world_box`
handles extrudes only; the binder half evaluates the revolve's profile
at the cut's radius instead. Measured on the two B16.5 flanges before
the change, then pinned.

| cut | station from axis | material at that radius | cut span | through? |
|---|---:|---|---|---|
| `Flange_bolt_seed` | 95.25 mm | disc only, z = 0…22.288 | −2.540…22.288 | yes |
| `Flange_bore` | 57.15 mm (the bore's own radius; centre is on the axis) | hub+RF, z = −15.811…23.876 | −15.844…23.876 | yes |
| `RTJFlange_bolt_seed` | 100.08 mm | disc only, z = 0…31.750 | −2.540…31.750 | yes |
| `RTJFlange_bore` | 57.15 mm | hub+raised, z = −16.002…39.670 | −16.034…39.670 | yes |

The hub that makes `b165_flange` 39.7 mm deep sits at r = 78.6 mm and
is not under the bolt hole. A part-level reach test still fails that
the way §2.9 of the OCC handoff recorded. The profile-at-radius test
does not, and it never looks at an extrude's span — mixed hosts
(`HingeBore`) stay a predicted floor.

One clip the first measurement did not show: a Class 150 RTJ bolt
hole's inner edge is 0.6 mm inside the raised portion. That material
sits *above* the disc the cut starts from. Unioning it into the host
span without clipping to the cut direction keeps a phantom. The
shipped `b165_rtj_flange` is Class 300 and does not nick; the clip is
pinned on a Class 150 build in
`tests/test_drawing_binding_expected.py`.

| | before | after |
|---|---:|---:|
| `plane-bound` | 66 | **66** |
| `plane-phantom` | 58 | **40** |
| `nonexistent` | 45 | **63** |
| `REVOLVE_HOSTED` | 18 | **0** |

The 18 stay named. FaceStatus keeps vanished faces so a user reference
gets a diagnostic; they now classify `nonexistent` instead of offering
the matcher a plane that is not on the solid. `coffee_mug`'s
`FingerHole` is still a phantom: it is a symmetric cut, which this
test refuses.

---

## Follow-up: the symmetric-extrude class, built and shipped

The section above ends with `FingerHole` still a phantom. Re-measured
on `main` after #468, every `.bottom` in `examples/`:

| | count |
|---|---:|
| `plane-bound` | 66 |
| `plane-phantom` | 40 |
| `nonexistent` | 63 |

Of those 40 phantoms, **exactly one is a cut floor**:
`coffee_mug|FingerHole.bottom`. The other 39 are fusion-consumed
extrude bottoms (`Handle.bottom`, vane `.bottom`s, `RootPad`,
`Boss`/`Strake`, …) — material on both sides of a fused interface,
which the through-cut probe cannot see and this work does not touch.

`FingerHole` is a circular cut, `symmetric=True`, sketched on XZ so
it runs along Y through the handle slab. The handle is a YZ extrude
whose *thickness under the hole* is the profile's Y-width (10.16 mm),
not the extrude depth (33 mm along X). Depth equality cannot see it
(15.24 ≠ 33). The revolve-at-radius test refuses twice: there is a
prior extrude, and the cut is across the mug's Z axis rather than
along it. The mug body itself does not meet the hole — the footprint
sits 4.4 mm outside the rim.

What shipped. `_symmetric_cut_covers_extrude_hosts` boxes the
symmetric prism (`±depth/2` from the sketch plane) and every prior
one-directional extrude, and asks whether the cut's span along its
own axis covers every extrude whose box overlaps in the two axes
across the cut. A prior revolve whose box misses is not a host; a
prior revolve whose box meets is mixed and is refused. Same-plane
span union is still the test this is not.

| | before | after |
|---|---:|---:|
| `plane-bound` | 66 | **66** |
| `plane-phantom` | 40 | **39** |
| `nonexistent` | 63 | **64** |
| `SYMMETRIC_EXTRUDE` | 1 | **0** |

`HingeBore` is not symmetric, so the branch never runs. The five
floors the same-plane span union destroyed stay bound.

What remains of the 39: fusion-consumed extrude/sweep bottoms, a
registry-versus-evaluator question (`docs/face-binding-status.md`
§3.7 item 2), not a through-cut one.

---

## Follow-up: INTERIOR at fusion, first slice

The section above ends on the 39. The first vertical slice of that
work has shipped. `_mark_fused_extrude_caps_interior` retires an
extrude cap when a neighbour's opposing cap is coplanar and the
contained profile is proven from the tree. Eighteen
`turbine_vane` vane bottoms leave the active set.
`plane-phantom` 39 → **21**; `plane-bound` holds at 66;
`nonexistent` holds at 64. Cuts are not visited, so `HingeBore`
and the SAE port floors stay bound.

The design, the refusals (Handle, RootPad, Strake, revolve-hosted
vanes), and the next slices are
`docs/fusion-interior-2026-09-13.md`. Not another through-cut
test.
