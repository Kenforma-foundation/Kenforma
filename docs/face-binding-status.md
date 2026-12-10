# Face binding: measured status

**Status:** current as of the segment-placement round, 2026-09-07.
Supersedes the earlier rounds (PR #9, #11, #18, #24, #33, #42, #54).
Measured on conda-forge `pythonocc-core` (OCC 7.9.0) against the shipped
`examples/`. Written by seat 2 (B-rep / OpenCASCADE) for the planner
seat, which owns `docs/drawings-architecture.md`.

**Scope:** what fraction of each part's `NamedFace`s bind to a real
`TopoDS_Face`, which ones don't, and why. Numbers are reproducible with
`spikes/drawings/audit_face_binding.py`.

---

## 1. Is the D2 "positional pairing" limitation still real?

**No. It is stale, and has been since Phase D4.2.a.**

`docs/drawings-architecture.md` §"Known limitations carried into D3"
says face binding pairs OCC's `TopExp_Explorer(FACE)` order with the D1
registry's `active_faces()` order positionally, and that patterned parts
drift. There is no positional pairing left in production:
`kenforma/drawing/view/_hidden_line.py::_build_face_index` collects the
OCC faces, asks `binding.expected.expected_attrs` what each `NamedFace`
should look like, extracts each OCC face's real surface with
`binding.occ_attrs.occ_face_attrs`, and hands both to
`binding.match.assign_matches`. Order is never used.

The specific symptom the doc names is also gone: bracket's four
`HolePattern` instances each bind to their own cylinder (asserted by
`tests/test_drawing_binding_occ.py::test_bracket_still_binds_its_four_hole_walls`),
and b165_flange's eight bolt-hole walls bind to eight distinct
cylinders.

The stale wording had spread into `_hidden_line.py`'s own module
docstring, which is corrected in the same change as this file. **The
architecture doc's limitation can be retired** — the paragraph should be
replaced by the real limitations in §3 below.

---

## 2. Per-part numbers

Counted as *distinct OCC faces bound*, which is the number that matters:
before this audit several `NamedFace`s could be awarded the same OCC
face, which looks like a binding but anchors a dimension to the wrong
feature. "Before" is `main` at the start of this work; "after" is
`seat/occ` at the end of it.

"Audit" is the state before any of this work; "frame" is after the
sketch-frame and curve-sketch round (PR #9); "swept" is after sweep and
revolve prediction (PR #11); "rings" is after annular laterals and
polygonal cut walls.

| Part | Named faces | OCC faces | Audit | Frame | Swept | Rings | Bores | Vanes | Cuts | Laterals | Seam | Ellipse | Anchor | Segments |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| bracket | 14 | 10 | 10 | 10 | 10 | 10 | 10 | 10 | 10 | 10 | 10 | 10 | 10 | **10** |
| coffee_mug | 16 | 12 | 2 | 6 | 8 | 8 | 8 | 8 | 8 | 11 | 11 | 11 | 11 | **11** |
| pipe_reducer | 8 | 6 | 0 | 0 | 6 | 6 | 6 | 6 | 6 | 6 | 6 | 6 | 6 | **6** |
| b165_flange | 26 | 16 | 10 | 11 | 12 | 12 | 12 | 12 | 12 | 16 | 16 | 16 | 16 | **16** |
| tapped_flange | 11 | 7 | 1 | 3 | 3 | 7 | 7 | 7 | 7 | 7 | 7 | 7 | 7 | **7** |
| gearbox_flange (keyway) | 29 | 20 | 1 | 2 | 2 | 3 | 4 | 4 | 14 | 14 | 18 | 18 | 18 | **18** |
| spur_gear (gaps) | 58 | 81 | — | — | — | — | — | 2 | 3 | 3 | 7 | 55 | 55 | **55** |
| turbine_vane (vanes) | 94 | 76 | 20 | 20 | 20 | 21 | 22 | 40 | 40 | 40 | 40 | 40 | 58 | **58** |
| volute_casing (annular) | 161 | 167 | 2 | 149 | 151 | 151 | 152 | 152 | 150 | 150 | 151 | 151 | 151 | **151** |
| turbopump_impeller (vanes) | 79 | 78 | 0 | 0 | 0 | 0 | 0 | 6 | 6 | 45 | 45 | 45 | 57 | **78** |
| nozzle (revolve) | 131 | 130 | — | — | — | — | — | 1 | 1 | 130 | 130 | 130 | 130 | **130** |

"Segments" is the state now, after the segment-placement terms (§3.8)
took turbopump_impeller 57 → **78, every face its solid has**. "Anchor"
was the state after the elliptical-profile anchor fix (§3.6), which took
turbine_vane 40 → 58 and turbopump_impeller 45 → 57.
"Ellipse" was the state after the seam rule reached swept ellipses and
spur_gear's gap floors were classified (§4c). From the "Seam"
column on, these count **faces**, which is no longer the same as
counting names: a name whose surface a boolean split owns every piece
of it, so spur_gear's 55 faces are 30 names and volute_casing's 151
are 150.

The "Named faces" and "OCC faces" columns are re-measured each round
rather than frozen — the kernel's PR #36 naming, its cut fixes and now
the keyways all moved both, so the figures that stood next to an
earlier column are not the ones that stand next to this one.

nozzle's early columns are dashes rather than numbers because the part
named exactly one face until PR #36 gave each revolve segment its own
name. There was nothing per-round to count.

Across all 21 shipped examples that build: **71 → 265 → 284 → 290 →
293 → 317 → 326 → 527 → 536 → 584 → 614 → 642 → 711** of 844 named
faces, and duplicate claims **30 → 0**. The denominators moved as well
as the number: the starfighter examples landed in round ten, taking the
shipped set from 21 building parts to 25, and 714 OCC faces to 783. The last step is the elliptical-profile
anchor fix (§3.6): `turbine_vane` 40 → 58 and `turbopump_impeller`
45 → 57, and nothing else moves, because those are the only two parts
that extrude an ellipse. (766, where earlier revisions of this file said 769
in three places. 766 is what the audit sums today, part by part. Which
of the two explanations applies — a mis-sum then, or three names a
later kernel change removed — is not something this round established,
and the honest statement is the measured one rather than a
reconstruction of how the other arose.) The largest movers were `volute_casing` 2 → 151,
`transparency_inner` 0 → 25, `sae_manifold` 4 → 10 (all of them),
`pipe_reducer` 0 → 6 (all six faces its solid has) and, in the last
round, `nozzle` 1 → 130. tapped_flange's jump from 3 to 7 and
gearbox_flange's 4 → 14 are the kernel seat's fixes to the examples,
not binding work.

326 and 527 are the two halves of round six, and they were measured
apart before they were measured together. The kernel's cut round read
**326**; this seat's indexed revolve laterals read **518**; with both
in the tree it is **527**. The arithmetic closes exactly:
gearbox_flange +10 and spur_gear +1 from the cuts, volute_casing −2
from the bore, against the laterals' 518.

**527 → 536** is the seam rule and the two keyways it unblocked, and
its arithmetic closes too: gearbox_flange 14 → 18, spur_gear 3 → 7,
volute_casing 150 → 151. **536 → 584** is that same rule reaching swept
ellipses: spur_gear 7 → 55, and nothing else moves, because no other
shipped part has an elliptical face a boolean split. gearbox_flange and spur_gear move because
their keyways now cut at all — the slot walls and floors are new faces
and bind — and the +1 in each is the second piece of the split bore.
volute_casing gains nothing new; its `DischargePipe.lateral` was
already split in two by a boolean and the rule simply lets the name
own both.

**One part has bound fewer than the round before: `volute_casing`, 152
→ 150.** That sentence used to read "no part ever has", and the Cuts
round is the exception it was written to make visible. Three faces it
counted stopped existing: `ImpellerBore` now cuts the casing, and the
scroll wall's last three segments lie inside the bore radius, so the
boolean consumes them. Nothing regressed in the matcher — see
`TestNoRegressionAgainstTheAuditBaseline` in
`tests/test_drawing_binding_occ.py`, which names the three and proves
it from the profile.

> **The naming changed under these numbers**, and the binder has now
> caught up with it. The kernel's revolve-segment naming, INTERIOR
> marking and empty-sketch guard (PR #36) took named faces across the
> examples from **514 → 769**; predicting `.lateral_N` took bound faces
> from **317 → 518**, and **527** once the kernel's cut round was in the
> same tree. The per-part "named" and "OCC" figures in the table above
> are as of now; the per-round columns are as-measured at the time.

**Read the "Rings" column with §3.5 in mind.** That round closed a
prediction gap of 12 named faces and moved the bound count by 2, because
ten of those twelve named geometry the solids did not contain. The
"Bores" column is the other half of that story: fixing the evaluator so
an annular profile builds a ring added three OCC faces and bound all
three. When the predictor is already right, the way to move the number
is to fix the geometry, not to predict harder.

### bracket — 10 of 14

Fully bound. The four unbound faces are `Cut1.bottom` and its three
pattern instances, all correctly classified `nonexistent`: the bolt
holes are through-cuts, so their floor merges into the host's underside
and is not a separate OCC face. Nothing to fix.

### coffee_mug — 8 of 10 (was 2)

Both of the two faces that bound before were bound *wrongly*:
`Handle.top` and `Handle.bottom` were predicted along world +z and
matched against the mug's bottom disc. The handle is a YZ-plane extrude
and runs along world +x. Fixed by the sketch-frame work; `Handle.top`
now binds to the handle's actual far end at x = 68.58, and all four
`Handle.side_N` and `FingerHole.wall` bind.

`MugBody.lateral` and `MugBore.lateral` now bind too, to their own
cones — the outer wall's apex 609.6 mm below the base, the bore's
547.1 mm below it. They are coaxial and only 0.003 rad apart in taper,
so apex position is what separates them.

Still unbound, both correctly — one by fusion, one by a through-cut
the tree now names as such:

- `Handle.bottom` — where the handle meets the mug body there is no
  separate OCC face; the union absorbed it. Reported as an unconfident
  match rather than as `nonexistent`.
- `FingerHole.bottom` — the finger hole is cut symmetrically all the way
  through, so its floor doesn't exist. Reported `nonexistent` from the
  feature tree: the symmetric span covers the handle under the hole,
  and the mug body does not meet the footprint. §3.2.

### pipe_reducer — 6 of 12, which is every face its solid has

Was 0. `_sweep_attrs` used to return `{'kind': 'plane'}` and
`{'kind': 'revolution_surface'}` with **no geometry at all** — no point,
no normal, no axis, no radius — so every candidate scored exactly 0.0
and the ambiguity gate rejected all of them. A contentless prediction
cannot bind, by construction.

A kenforma `sweep` is a frustum, not a general sweep: the evaluator
builds it from a start radius, an end radius, a length and a z-offset,
always about world +Z. So all three of its faces are exact — the caps
are discs, the lateral a cylinder when the radii match and a cone when
they don't, on the same equal-radius test the evaluator uses to choose
between `MakeCylinder` and `MakeCone`.

All six OCC faces are now claimed, one name each: both stub cylinders,
both cones (the taper's apex at z = 469.9, the bore's at 642.1), and the
two real end caps. The six names left over — `LargeStub.top` /
`TaperBody.bottom`, `TaperBody.top` / `SmallStub.bottom`, and the bore's
two caps — are interior faces the fusions and the cut consumed. Twelve
names over a six-face solid is the §3.6 problem, not a binding gap.

### b165_flange — 12 of 16 OCC faces, 19 named (was 10 distinct)

The eight bolt-hole walls and the flange's planar faces bind. Before
this work, seven of the eight bolt-hole `.bottom` faces were awarded
the *same* OCC face — the flange's underside — so the part reported 17
bindings covering only 10 distinct faces.

`Flange.lateral` now binds to the rim, the r = 114.3 mm cylinder. The
profile reaches that radius twice — the disc face running out to the
rim, and the rim itself — and the tie goes to the segment that stays
there, which is the outer skin.

Unbound now, and correctly:

- All eight `Flange_bolt_seed.bottom`, plus `Flange_bore.bottom` — nine
  floors of cuts that break out of their material. The depth heuristic
  missed every one of them (over-pierced by 2.54 mm, into a revolved
  host). They now report `nonexistent` from the feature tree: the
  revolved profile evaluated at each cut's radius is fully covered,
  so the solid probe is no longer what decides them. §3.2.

An earlier revision of this section said one of the eight "still wins
the flange underside and is a **false positive**". Re-measured: none of
them bind, and none did at the time the sentence was checked. The
exclusivity pass was already keeping them off the underside — the
sentence described the failure the pass exists to prevent, as though it
were still happening.

### tapped_flange — 7 of 7, which is every face its solid has (was 1)

The curve-sketch part. `Disc` is a single 60 mm circle extruded 8 mm;
its `.lateral` binds to the r = 30 mm cylinder, along with both caps.

**The rest of this section was stale and is rewritten.** It said the
four `M6_hole_N` cuts "never touch the material" and that the solid has
"a single cylinder and no bores", and handed the problem to the kernel
seat. Measured now: the solid has **seven** faces — the disc's cylinder
and two caps, and **four r = 2.625 mm bores spanning the disc's full
z = 0…8**. The holes are there and all four walls bind. The kernel's
entry-face work (`thread_hole` loses its plane default, 2026-09-06)
closed it, and nothing here noticed.

The four `M6_hole_N.bottom` remain unbound, and that is now a measured
answer rather than a consequence of the holes being absent: the tree's
cut is **15 mm through an 8 mm disc**, so the bores go clean through and
their floors are not faces. (The 6 mm in the example is `thread_hole`'s
*functional thread depth*, which is metadata; the modelled bore is the
15 mm one, as `Part.thread_hole`'s docstring says.) The solid probe
classifies all four `nonexistent` — §3.2.

Eleven names over a seven-face solid is the §3.5 problem, not a binding
gap.

---

## 3. What is still unbound, ranked

### A correction to the previous ranking

The last revision ranked "non-circular cut profiles — 55 faces" first
and called them polyline-profile cuts. Both halves were wrong, and the
error was ranking by named-face count without checking whether the faces
exist. Broken down:

- 48 of the 55 are `spur_gear`'s `GapCut`, patterned 24 times. Its
  profile is an **ellipse**, not a polyline. `spur_gear`'s whole solid
  has 4 OCC faces, so none of those 48 exist to bind to.
- 2 more are `spur_gear`'s `KeyCut`, whose sketch is **empty** — no
  entities at all.
- 4 are `gearbox_flange`'s `KeyCut`, a genuine four-line cut profile.
  This is the only part of that 55 which was a real prediction gap, and
  it is closed below. Its walls still don't bind, because the evaluator
  doesn't build them either.
- 1 is `volute_casing`'s `ImpellerBore`, a circular cut already handled.

So the actionable yield was 4 named faces and 0 bound, against a
headline of 55. Rankings below are by *faces the solid actually has*
where that is knowable, with the named-face count in parentheses.

### 3.0 Which gate rejected what — measured, not estimated

Added this round, and it changes where the next round should look.

A `NamedFace` leaves the binder by one of three routes: it binds, its
prediction is `unknown`/`nonexistent` so it never reaches the matcher,
or it names a real surface and one of the matcher's gates rejects it.
The third route used to be a single line in the audit —
*"104 predicted plane, but no confident match"* — which says where the
mass is and nothing about what to do with it.
`kenforma/drawing/binding/diagnose.py` now names the gate, and
`spikes/drawings/audit_face_binding.py` prints the table:

| Gate | plane | cylinder | cone | total |
|---|---:|---:|---:|---:|
| `no_candidate` — nothing of that kind in the solid | 0 | 0 | 0 | **0** |
| `best_of_bad` — best score past `ABS_THRESHOLD` | 31 | 0 | 0 | **31** |
| `ambiguous` — runner-up inside `GAP_THRESHOLD` | 32 | 28 | 0 | **60** |
| `outbid` — cleared both gates, lost the face in pass two | 41 | 10 | 3 | **54** |
| | 104 | 38 | 3 | **145** |

That table is the state the ranking was **chosen from**, and it is kept
because which reading of a gap sent the round somewhere is worth being
able to see afterwards. Two changes then moved it, and this is where it
finished:

| Gate | plane | cylinder | cone | total |
|---|---:|---:|---:|---:|
| `no_candidate` | 0 | 0 | 0 | **0** |
| `best_of_bad` | 2 | 0 | 0 | **2** |
| `ambiguous` | 26 | 28 | 0 | **54** |
| `outbid` | 23 | 10 | 3 | **36** |
| | 51 | 38 | 3 | **92** |

| Gate | plane | cylinder | cone | total |
|---|---:|---:|---:|---:|
| `no_candidate` | 0 | 0 | 0 | **0** |
| `best_of_bad` | 2 | 0 | 0 | **2** |
| `ambiguous` | 11 | 13 | 0 | **24** |
| `outbid` | 24 | 11 | 3 | **38** |
| | 37 | 24 | 3 | **64** |

**145 → 92 → 64.** §3.2 removed 23 phantom cut floors, which left the
table entirely rather than moving within it; §3.6 bound 30 faces the
`best_of_bad` and `outbid` rows had been holding; §3.8 bound 28 more out
of `ambiguous`, which fell 54 → 24. The accounting still closes: 615
names bound + 87 never predicted + 64 rejected by a gate = 766.

`outbid` rose 36 → 38 while `ambiguous` fell, which is the expected
shape rather than a regression: a name that can finally pick a winner
enters pass two, and a few then lose there. Every part's bound count
went up or stayed level; none fell.

with a further **64** names never reaching the matcher: 62 correctly
classified `nonexistent` through-cut floors, and 2 `pattern_linear`
derivations that are a genuine gap. The three routes account for the
registry exactly — 557 bound + 64 never predicted + 145 rejected by a
gate = 766 names. (557 *names*, covering the 584 distinct faces §2
counts; the two differ wherever a boolean split a surface.) And
`TestEveryUnboundNameIsAccountedFor` asserts that per part, so a name
cannot fall through both tables and out of this ranking.

Three things in that table were not what the previous round expected:

1. **`no_candidate` is empty.** Every prediction in every shipped part
   asks for a surface kind the solid has at least one of. There is no
   part of the remaining 145 that is "the predictor asking for geometry
   that isn't there" in the crude sense — that whole class now arrives
   as an explicit `nonexistent`, or as one of the three gates below.
2. **The mass is not `volute_casing`.** The expectation on record was
   that most unbound planes are its scroll sides. It has **six**. The
   real concentrations are `turbine_vane` (18 `best_of_bad` + 18
   `outbid`), `turbopump_impeller` (16 `ambiguous` + 6 `best_of_bad`),
   and the two B16.5 flanges (18 `outbid` planes between them).
3. **`ambiguous` is the largest single category** at 60, and it is not
   a tuning problem. Its gaps are mostly exactly 0.000: the candidates
   are identical to the digit, which is the same phenomenon the seam
   rule was written for. Lowering `GAP_THRESHOLD` would bind them by
   coin flip; the question each one poses is whether the faces are two
   surfaces or one.

**`turbine_vane`'s 18 `.top` faces all score 35.06** — the same number
eighteen times, which is a prediction wrong in one place rather than
eighteen. `turbopump_impeller`'s six score 23.50, likewise. That is the
best-value lead in this section and it is not the one the ranking had
at the top.

**It was worth 30 faces, and §3.6 is what it turned out to be.** The
identical scores were the tell: one anchor, computed once and rotated
onto itself by a circular pattern. Reading a table by *which gate* and
not only *how many* is what surfaced it, which is the argument for
keeping this section.

#### The two-pass scheme: measured, and kept

`assign_matches_multi` does not re-match a name that loses its face in
pass two. Whether a global (Hungarian) assignment would do better has
been an open question with an explicit "measure this first": *of the
names that lose a face in pass two, how many have a next-best candidate
that is correct?*

Measured, and the answer is **1 of 54**. Exactly one pass-two loser —
`transparency_shell`'s `BottomCap.lateral_1`, at a score of 1.0 with no
runner-up — has an unclaimed surface that would clear both gates. And
that 1 is an **upper bound**, not a count of correct answers: a name
that lost pass two already preferred a face that was not its own, so a
free candidate passing the gates is not thereby the right face.

One binding out of 584 does not pay for a global assignment. **The
question is closed: the two-pass scheme stays**, and
`TestTheTwoPassSchemeIsStillTheRightCall` in
`tests/test_drawing_binding_diagnose_occ.py` is where it reopens if
the number grows.

### 3.1 ~~The evaluator builds an annulus as a solid disc~~ — fixed

`FeatureEvaluator._sketch_to_face` took `circles[0]` and ignored the
rest, so gearbox_flange's `FlangeBody`, turbine_vane's `Disk` and
volute_casing's two rings all extruded to solid cylinders with no bore.
It now builds an outer wire with the inner one as a hole, and the four
`.lateral_inner` faces bind. Kept here as the worked example of §4: the
prediction had been correct for a round before the geometry caught up.

### 3.2 ~~Through-cut floors that the heuristic misses~~ — fixed

**Was ranked at 14. Measured at 23, and all 23 are now classified
`nonexistent`.** The count was never verified before this round; 23 is
what the tree holds, part by part.

`_cut_extrude_attrs` calls a cut a through-cut when its depth *equals*
some prior extrude's depth, **or** when a prior additive revolve's
profile at the cut's own radius is fully covered by the cut, **or**
when a symmetric cut covers every extrude host under its footprint.
A fully embedded symmetric blind cut has two floor discs; only the far
one is named `.bottom`, and the start cap stays unnamed.
Depth equality cannot see a cut authored to over-pierce, nor a host
built by `revolve` rather than `extrude`; the radius-local test is
the second half, and it is what takes the B16.5 flanges' 18 bolt-hole
and bore floors to `nonexistent` without a solid. The third half is
`coffee_mug`'s `FingerHole`: a midplane punch whose host thickness
is the slab's width across the cut, not an extrude depth. A global
reach test still fails the way the paragraph below records — a bolt
hole at r = 95 mm sees 22.3 mm of disc, not the 39.7 mm hub.

`kenforma/drawing/binding/solid_probe.py` completes it for any caller
holding the built solid. It steps a micron past the predicted floor and
asks `BRepClass3d_SolidClassifier` whether there is material there; no
material anywhere across the floor's footprint means no floor face. The
render path (`_hidden_line._build_face_index`) and the audit both apply
it, so the numbers in this file are the ones production sees.

The 23, each checked against its part's source rather than merely
observed:

| Part | Floors | Why the heuristic missed them | Now |
|---|---:|---|---|
| `b165_flange` | 9 | 8 bolt holes cut `disc_thickness + 2.54 mm` into a `revolve`d disc, plus the central bore | tree: profile at the cut's radius |
| `b165_rtj_flange` | 9 | the same flange builder | tree: same |
| `tapped_flange` | 4 | `thread_hole` bores through an 8 mm disc. Was 15 mm — 6 mm of thread plus a 9 mm blind allowance that could never fit — and the example is tapped *through* since round ten, so the cut is 20.7 mm | unnamed (PR #461 footprint test) |
| `coffee_mug` | 1 | `FingerHole` is cut symmetrically clean through | tree: symmetric span covers the handle under the hole |

The 23 were the over-pierce / revolve-host / symmetric-cut set.
The flanges and `tapped_flange` closed first; `FingerHole` is the
symmetric-extrude remainder and now classifies from the tree as well.

**Two floors survive the probe and must**, both `sae_manifold`'s, and
both bind. `InletPort_counterbore.bottom` is why the probe samples a
ring across the footprint rather than the anchor alone: a counterbore
floor is an annular shoulder with the port bored down the middle of it,
so its anchor has air behind it while the floor is right there. Probing
the anchor only cost that part a real binding, which is the failure
mode this whole section is about — in the other direction.

**Bindings do not move: 584 before, 584 after.** The 23 were phantoms
that lost, not phantoms that won; what changes is that they stop
competing. §3.0's by-gate table drops from 145 unbound predictions to
**122** — `outbid` planes 41 → 23, `best_of_bad` planes 31 → 26 — and
the ranking below is now over faces that might actually exist.

A global reach test was tried in an earlier round and rejected: a bolt
hole at r = 95 mm passes through a 23.9 mm disc while the part as a
whole is 39.7 mm deep along the same axis, so a part-level comparison
calls a blind cut a through cut. That finding stands, and the
footprint-local probe is what it pointed at.

### 3.3 ~~Ellipse profiles~~ — fixed

`_sketch_to_face` now builds an ellipse profile, `occ_face_attrs`
reports the resulting `GeomAbs_SurfaceOfExtrusion` as an
`extruded_ellipse` with its centre, semi-axes and major direction, and
`expected.py` predicts it. turbine_vane's 18 vanes and
turbopump_impeller's 6 all bind.

**The 24 that were left are closed too.** They were spur_gear's gap
cuts, whose tools sat entirely below the blank and removed nothing. The
kernel re-authored them onto the entry face, which put 48 elliptical
faces in the solid, and §4c binds all 48: each gap breaks through the
tip circle, exposing the swept ellipse's seam, so one `GapCut.wall`
name owns two faces. Its 24 floors are `nonexistent` rather than
unpredictable — the cut goes clean through.

**Every ellipse profile in the shipped examples now builds and binds.**

### 3.4 Faces that exist but nothing names — 21 (was 24)

Closed for the two parts this section was written about. The kernel's
revolve-segment naming gave `nozzle` 131 names against its 130 faces
and `turbopump_impeller` 79 against 78, where they had 1 and 19; both
predict and bind now (130 of 130, 45 of 78).

What is left is the kernel's re-authored cuts creating faces nothing
names: `spur_gear` 58 names against 76 faces and `volute_casing` 164
against 167. Still naming, not prediction.

### 3.5 Named faces the solid never had — the real ceiling

766 names are declared across the examples against 714 OCC faces, badly
distributed: `turbine_vane` names 94 on a 76-face solid, `gearbox_flange`
29 on 20, `b165_rtj_flange` 31 on 20, `pipe_reducer` 8 on 6, while
`spur_gear` names 58 against 81. Some of that gap is not a gap at all
now that a name can own several faces — it is what §4b and §4c
account for. D1's propagators name what each feature
*would* create in isolation; booleans consume much of it, and
`export.step` silently skips features whose sketches it can't build.

**711 of 783 OCC faces claimed is the honest denominator**, not 711 of
844 names — 90.8% of the faces the shipped examples actually have. The
denominator keeps moving as cuts start reaching their material: 661 →
704 when the kernel re-authored four of them, then 704 → 714 when the
two keyways followed. Closing the remaining prediction gaps cannot move
the first number much; what would is making the registry and the
evaluator agree about which faces exist — §4 breaks that down case by
case, with the side that has to move for each.

### 3.6 ~~The elliptical-profile anchor~~ — fixed, 30 faces

The largest single movement since the indexed revolve laterals, and it
was one entity kind missing from one helper.

`_profile_center_mm` anchors an extrude's `.top` and `.bottom` on the
profile's own centre, because the scorer asks whether the predicted
point is on this particular *face* and not merely on its plane. It read
polylines, lines and circles. It did not read `_ellipses`, and its
fallback for a sketch it cannot read is the sketch origin — silent by
design, because `expected_attrs` answers for every named face of every
part and must not raise.

So every vane's cap was predicted on the disk's axis. `turbine_vane`
40 → 58, `turbopump_impeller` 45 → 57.

**The shape of the mistake is the part worth keeping.** The vanes sit
on a *circular pattern about the disk's own axis*, and rotating the
sketch origin about that axis leaves it exactly where it was. So all 18
instances were predicted at the same wrong point and scored an
identical **35.06** — which reads like one systematic effect and is in
fact eighteen anchors in the same wrong place. A pattern whose
transform happens to fix the very point a bug puts the anchor on will
hide that bug behind a suspiciously tidy number. The tidiness was the
tell, and it was only visible once §3.0 sorted rejections by gate
instead of by predicted kind.

No shipped sketch uses `_arcs` or `_curves`, so whether those need the
same treatment is **unmeasured and deliberately not guessed at** — the
helper's docstring now says every entity kind has to be listed, and
`TestProfileCentreReadsEveryEntityKindAProfileCanBe` is one test per
kind so the next one added to `Sketch` fails there instead of costing a
part eight rounds.

### 3.7 What is actually left, ranked

Re-ranked from the post-round table in §3.0, by faces that exist. Item 1
was worked in the same round it was written and is now §3.8; what
remains of it is below.

1. **`ambiguous`, 54 → 24.** The gaps are exactly 0.000: the candidates
   are identical to the digit, so lowering `GAP_THRESHOLD` would bind
   them by coin flip. **The seam rule is not the answer either** — §3.8
   measured what these actually are, and 30 of the 54 were different
   surfaces that the prediction could not name, not one surface split.
   The 24 left are `volute_casing` 10, `oring_piston` 4, `oring_endcap`
   2, `oring_housing` 2, `spur_gear` 2, `transparency_shell` 2,
   `b165_rtj_flange` 1, `gearbox_flange` 1 — no longer one class, and
   `volute_casing`'s ten are its rings, whose `.top`/`.bottom` and
   `.lateral_inner`/`.lateral_outer` come from an *extrude*, not a
   revolve, so they carry no segment placement to disambiguate them.
   That is the next thread, and it is small.
2. **`outbid` planes, 23 — and 18 are one thing.** Every
   `turbine_vane` vane names a `.bottom`, and a vane's bottom is where
   it meets the disk: the fusion absorbs it, so it is not a face. Each
   one claims the disk's top at a score of 0.000 and loses it to
   `Disk.top`, which is the right outcome reached by luck rather than
   by knowing the face is absent. `coffee_mug`'s `Handle.bottom` is the
   same phenomenon and §2 already documents it as such.

   These are **not** re-matching candidates — §3.0 measured that a
   global assignment recovers at most 1 binding in 614. They are names
   for faces the solid does not have, and the honest fix is to predict
   `nonexistent` for a face a fusion consumes, which is a
   registry-versus-evaluator question (§4) rather than a matcher one.
   The through-cut probe does not transfer: a consumed interface has
   material on *both* sides, so there is nothing for a probe past it to
   find. Naming the mechanism here rather than guessing at a test for
   it — the remaining 5 are spread one and two at a time across seven
   parts and are not worth a mechanism at all.
3. **`best_of_bad`, 2** — both `coffee_mug`'s, and both documented as
   correct refusals in §2 above.
4. **2 `pattern_linear` derivations**, which have no predictor at all.
   The only prediction gap left that is purely this seat's, and it is
   two faces.

The honest summary is that **the matcher's remaining work is small and
the registry's is not**. §4 is the ceiling, and it has been since the
round that measured it.

### 3.8 ~~The ambiguous revolve segments~~ — fixed, 28 faces

**614 → 642 of 714**, and `turbopump_impeller` binds **every face its
solid has** — the second part after `nozzle` to be complete.

§3.7 ranked `ambiguous` first and asked whether the seam rule could
reach it. **It cannot, and it must not.** Measured first, as §2.9 says
to: of the 54, the dominant class was 40 revolve `.lateral_N` segments,
and their competing candidates were *different surfaces* — coplanar
annuli of different radii, coaxial bands at different stations — not
pieces of one surface a boolean split. Widening the seam rule to merge
them is precisely the "widen past periodic surfaces and you start
merging coplanar faces" failure §4b warns against. It would have bound
them by destroying the distinction that makes them separate features.

The real diagnosis is a third answer neither the ranking nor the lead's
framing anticipated: **the information to tell them apart already exists
in the prediction and was being thrown away.**
`_revolved_segment_surface` hands `_frustum_lateral` a segment's exact
endpoints `(r0, t0) → (r1, t1)`, and `_frustum_lateral` reduced them to
a point on a plane or a radius about an axis. For a profile that steps
in and out — which is what a hub, a seal groove or a ring groove *is* —
several segments then produced identical predictions.

So the two ends are kept:

- an annulus carries **`outer_radius`**, how far the ring reaches from
  the axis;
- a cylinder carries **`axial_center`**, where along the axis the band
  sits.

A cone carries neither: its apex already places it uniquely, and §2.4
measured that term as the better one. Adding a redundant term would only
give a trimmed cone something else to lose on.

**Both are capped in the scorer**, at `SEGMENT_PLACEMENT_CAP = 1.0`, and
that is the load-bearing part. A boolean can trim a segment, leaving the
face shorter or narrower than the profile said and *still the right
face*. Uncapped, this is exactly the mistake that cost turbine_vane all
18 of its correctly-matched cooling-hole walls (§2.1): the cap sits
above `GAP_THRESHOLD`, so a wrong candidate that saturates still loses
by a clear margin, and far below `ABS_THRESHOLD`, so it can never veto a
match that is right on everything else. Unlike `extent` these are not
*tool* lengths — a segment's placement is exact where a tool's reach is
not — but they are trimmed by the same booleans, so they take the same
treatment.

The terms engage only on a prediction that carries them, and only
`_frustum_lateral` emits them, so every extrude, cut and pattern
derivation is untouched. Measured rather than assumed: **four parts up,
none down.**

| Part | Before | After | What its profile does |
|---|---:|---:|---|
| `turbopump_impeller` | 57 | **78** | a hub of nine equal-radius bands, a back face of seven coplanar rings |
| `b165_rtj_flange` | 16 | **19** | the RTJ ring groove doubles back on itself |
| `oring_piston` | 6 | **9** | two identical seal grooves at different stations |
| `transparency_shell` | 4 | **5** | the wall returns to its own radius |

`oring_piston` is the case worth keeping in mind: `SealGroove1` and
`SealGroove2` are the same groove cut twice, so every face of one has an
exact twin in the other. Binding by radius alone would not merely fail —
it would silently cross-wire two features, which is the failure mode the
ambiguity gate exists to prevent and the reason the fix had to add
information rather than relax a threshold.

### 3.9 ~~The extrude rings~~ — fixed, 9 faces

§3.8 gave revolve segments their placement and predicted where the same
gap would appear next: *"`volute_casing`'s ten are its rings, whose
`.top`/`.bottom` and `.lateral_inner`/`.lateral_outer` come from an
**extrude**, not a revolve, so they carry no segment placement to
disambiguate them — the same shape of gap, one derivation over."*

It was. `BackRing` and `FrontRing` share both radii and differ only in
station; their caps are coplanar rings differing only in how far they
reach out. Identical on every other term the scorer has, so both scored
0.0 and the gate refused them — exactly the revolve stacks, reached by
a different derivation.

So the two terms now come from `_annular_wall_attrs` and from an
extrude's caps as well as from `_frustum_lateral`:

- an annular wall carries **`axial_center`**, its prism's mid-height;
- a **circular or annular** cap carries **`outer_radius`**.

**Only circular or annular.** `outer_radius` is compared against half a
face's lateral bounding-box span, and for a disc or a ring those are the
same number. For a polygon they are not — a square's furthest vertex is
a factor of √2 out from half its box — so a polygon cap emits nothing
rather than a number that would charge a correct match for the
scorer's own mismatch. `TestAnExtrudeCarriesItsPlacementToo` holds that
down.

Measured on the tree as it now stands, with the starfighter examples in
it: **702 → 711 of 783**, two parts up and none down —
`volute_casing` 151 → **159**, `oring_endcap` 5 → **6**. Ambiguous
plane rejections 13 → 9.

The remaining `volute_casing` names in that category are `ScrollBody`'s,
whose profile is a polyline: a scroll is not a ring, and the honest
answer for it is the one above — nothing to emit, because nothing about
a polygon's cap is captured by a radius.

## 4. Where the registry and the evaluator disagree

Not a binding gap, and the ceiling on every number above: 766 named
faces are declared against 714 OCC faces, but they are not the same
faces. Some parts name far more than they build, others far fewer. The
fix is not one change — each case moves a different side — so this
section says which, for the coordinator to schedule with the kernel
seat.

**The evaluator should move (the solid is missing faces it should have):**

| Case | Parts | What is missing | Fix |
|---|---|---|---|
| Ellipse profiles aren't built | spur_gear (24 gap cuts), turbine_vane (18 vanes), turbopump_impeller (6) | `_sketch_to_face` supported polyline and circle only, so every ellipse-profile feature was silently skipped and its named faces had nothing to bind to | **Done** (PR #33). `_sketch_to_face` builds a single ellipse through `gp_Elips`, normalising major ≥ minor, and `occ_attrs`/`expected`/`match` carry an `extruded_ellipse` kind. The vanes are in the solids and bind; spur_gear's gap cuts build their tools but the keyway row below is what still holds them back. |
| Cut tools that miss the material | gearbox_flange (`KeyCut`), spur_gear (`KeyCut`) | The cut is authored from a plane the tool never reaches through, so the boolean leaves an imprint and no wall | **Mostly done.** The evaluator reports any cut that leaves the solid's volume unchanged, and four of the six it found are re-authored onto the face the tool enters: gearbox_flange `BoltCut` (+10 bindings), spur_gear `GapCut` and `BoreCut`, volute_casing `ImpellerBore`. The two keyways are the row below. |
| A keyway splits the bore it cuts | gearbox_flange (`FlangeBody.lateral_inner`), spur_gear (`BoreCut.wall`) | Cutting either keyway removes material — and splits the bore's cylindrical face in two at the cylinder's seam, so one registry name had two candidate faces whose attributes agree to the last digit, and the 1:1 matcher took neither | **Done.** The name binds the whole surface: co-surface faces sharing a generatrix are scored once as one candidate and the winner owns every piece (§4b). Neither side had to move — the registry was right that there is one bore, and the evaluator was right that OCC splits it. Both keyways are cut now. |

**The registry should move (names describe geometry that cannot exist):**

| Case | Parts | Why the face isn't there | Fix |
|---|---|---|---|
| Interior faces of fused features | pipe_reducer (6 of 12), coffee_mug's `Handle.bottom` | Where two features fuse, the touching caps stop being faces. The propagators name what each feature would create *in isolation* | Mark absorbed faces `INTERIOR` during propagation the way splits are already marked, so they leave the active set instead of failing to bind. Kernel seat, `_propagation.py`. |
| Through-cut floors | both B16.5 flanges (14) | Covered in §3.2 — the cut exits the material, so its floor merges into the far face | Same mechanism as above; the hard part is deciding it, which is §3.2's `BRepClass3d_SolidClassifier` question. |
| Empty sketches | spur_gear's `KeyCut` (2) | The sketch has no entities at all, so the feature builds nothing and names two faces | **Done.** `Part._require_profile` refuses a feature whose sketch has no boundary entity, at feature creation. |
| Faces a later cut consumes | volute_casing's `ScrollBody.side_142..144` | The scroll polyline's last four points sit at radius 57.0-59.3 mm and `ImpellerBore` removes everything inside 60 mm, so those three side faces are gone from the solid once the bore actually cuts | **Done.** `_mark_consumed_sides_removed` in `_propagation.py` marks them `REMOVED`. Pure-Python containment: a prior extrude's polyline segment with *both* endpoints inside a single-circle cut profile, where the cut's axial span contains the prism's. Sound rather than complete — one endpoint inside is *split*, not consumed, and stays ACTIVE. volute_casing's named count goes 164 → 161; the bound set is byte-for-byte the same, since none of the three had ever bound. |

**Neither, yet — the solid has faces nothing names:**
`nozzle` builds 130 faces against 1 name and `turbopump_impeller` 60
against 19, both from revolves whose profiles have many segments. A
revolve currently names one `.lateral` however many faces it sweeps;
naming them per segment is the same 1-to-many decision the annular
`.lateral_outer` / `.lateral_inner` split settled for circles, and wants
the same kind of agreement about a naming convention before code.

**Order.** Interior-face marking is worth the most and is the smallest:
it converts unbindable names into correctly-retired ones on three parts
and would make the binding percentage mean something. Ellipse profiles
are the largest by count but touch the most geometry. The revolve
segment naming is a design question, not a defect.

## 4a. How `.lateral_N` is numbered

A revolve sweeps one face per profile segment, and the registry names
them `lateral_0 … lateral_{M-1}`. Users need to know which index is
which, so the rule is stated here rather than left to be inferred:

**The index counts the segments that actually sweep a face, in the
profile's own walk order, starting at zero.**

A closed profile of N points has N segments, but two kinds sweep
nothing and are skipped rather than numbered:

- a segment **lying on the axis** — both endpoints at radius zero — is
  the profile's return leg;
- a **zero-length** segment, two identical consecutive points.

So the index is dense: `lateral_0` through `lateral_{M-1}` with no gaps,
and M equals the number of faces the revolve builds. nozzle's 132-point
profile has two zero-length segments, so its last name is `lateral_129`
for 130 faces. coffee_mug's 4-point profile has one axis segment, so it
has three.

Walk order is the order the points were written in the sketch's
`polyline`, wrapping from the last point back to the first. Reversing a
profile therefore renumbers its faces — a `.kendraw` file that names
`lateral_7` is pinned to the profile as authored, the same way
`side_3` is.

`.lateral` (no index) remains as an alias for the **outermost** segment
— the largest-radius one — for one release, and is deprecated. Where
several segments reach that radius, as on a flange whose disc face runs
out to the rim, it means the one that *stays* there: the axial segment,
not the radial one that merely touches it. Because a face is awarded to
one name only, the alias and its own index compete for the same face
and exactly one of them binds; that is why `b165_flange` binds
`Flange.lateral` and not `Flange.lateral_3`.

This numbering is the kernel's `kenforma.geometry.revolve_segments`,
which is what the propagator counts when it emits the names. The binder
asks that same function rather than re-deriving the order, so index N
cannot come to mean different things on the two sides. It was private
and is now public alongside `annular_profile` and `sketch_plane_frame`,
with the rule above restated in its docstring so the two cannot drift.

One trap its callers have to know: **`lateral_N` is the N-th entry of
the returned list, not the segment whose polyline index is N.** Each
entry is `(polyline_index, max_radius)`, and the polyline index runs
ahead of the position wherever a segment was skipped — nozzle's last
face is position 129 and polyline index 130.

**Line-and-arc profiles (#4217).** A revolve whose sketch is a closed
chain of `line`s and `arc`s, with no polyline, circle, ellipse, spline
or conic, is numbered by the same rule. The walk starts at the first
line (the first arc if there is no line) and steps away from its start
point, joining segments by coordinate because an arc's ends are derived
points. A line sweeps a plane, cylinder or cone as before; an arc sweeps
a torus (major radius = the arc centre's distance from the axis, minor
radius = the arc's), or a sphere when its centre is on the axis. An
arc's radius for the outermost-segment test includes an extreme inside
its sweep, so a bulging arc can be the outermost segment even when its
ends are not. Before this, such a profile kept a single `.lateral`, so
an arc-profiled impeller hub had no name for its flank and a root fillet
to it could not be selected. Polyline profiles are unchanged.

### 4b. One name, several faces — the seam rule

A cylinder is **one** OCC face with a seam edge at u = 0 ≡ 2π. Cut a
keyway into it and the seam stops being interior: OCC hands back **two**
faces on the same infinite cylinder, and their attributes agree to the
last digit — same radius, same axis, same anchor point. The registry has
one name for the bore.

The matcher used to reject both, and it was right to on its own terms:
its gap test says "I cannot choose between these two", and it could not.
The error was in the question. There is nothing to choose. **The name
means the whole bore, and it binds every piece of it.**

> **The rule.** Two OCC faces are one surface in two pieces when all
> three hold:
>
> 1. their attributes describe the **same underlying surface** — same
>    kind, same axis, same radius (or apex and half-angle); **and**
> 2. they **share a topologically identical edge** — OCC's `IsSame`,
>    not a coincident copy; **and**
> 3. that shared edge is a **straight line parallel to the axis** — a
>    generatrix, which is what a circumferential split leaves behind.
>
> Such a set is scored **once**, as the one surface it is, and the name
> that wins it owns every face in it.

All three conditions are load-bearing, and each was chosen against a
real part that the rule without it gets wrong:

| Dropping | breaks | because |
|---|---|---|
| condition 2 | `spur_gear`'s 24 tooth-gap arcs | One cylinder, one axial band, 24 arcs differing only in u — condition 1 alone calls them one surface. Tooth material separates them, so no two touch. |
| condition 3 | `oring_piston`'s 3 lands | An *axial* split: three coaxial bands of one radius with grooves between. Where two bands meet it is along a **circle**, not a generatrix — three features with three names. |
| restricting to periodic surfaces | nothing yet, and that is the point | A seam belongs to a periodic surface. Two coplanar faces a boolean left sharing an edge are a different phenomenon, and are left alone rather than folded in on the strength of an analogy. |

**Three periodic kinds qualify: cylinder, cone and extruded ellipse.**
An ellipse swept along a line closes on itself exactly as a circle
does, so it carries a seam a boolean can expose — see §4c.

Detection is `occ_attrs.seam_split_groups(faces)`, which returns groups
of indices; the matcher takes them through `assign_matches(...,
groups=...)`. Two return shapes, because two kinds of caller want
different things:

- **`assign_matches`** is unchanged — `{name: face}` — and returns the
  group's **representative**, the piece with the largest bounding-box
  diagonal. A caller that wants one face gets the one that best stands
  for the surface, not the quarter-arc left beside a keyway.
- **`assign_matches_multi`** returns `{name: (face, ...)}`,
  representative first, so an unsplit face is a 1-tuple. This is the
  form to use when the *whole* surface matters — binding projected
  polylines to a name, or enumerating a face's edges. `_hidden_line.py`
  uses it: taking only the representative would leave the second piece
  of a bore anonymous, and a dimension or a frame anchored on that face
  would lose half its outline.

**Two call sites still read the 1:1 form and should move**, neither of
them this seat's: `geometry/face.py::NamedFace.edges`, which enumerates
edges on the matched face and so returns one piece's edges for a split
bore (kernel seat), and `autodim/_catalog.py`, which reads the
representative's attrs — correct as it stands, since the pieces share
their surface parameters, but it would be reading the group by intent
rather than by luck (drawings seat).

Both keyways are cut now. `gearbox_flange`'s `KeyCut` and `spur_gear`'s
`KeyCut` were the last no-op cuts in the examples: **every shipped cut
reaches its material.**

### 4c. Non-circular cut profiles — closed

`spur_gear`'s 24 tooth gaps were the last large block of named faces
that existed in the solid and bound to nothing: **48 elliptical faces,
0 bound**, plus 24 floors reported as unpredictable. Both halves turned
out to be the same two mistakes made about a shape that is not a
circle.

**The walls were a seam split, on a surface kind §4b had excluded.**
Each gap cut breaks through the tip circle, which exposes the swept
ellipse's seam, so one `GapCut.wall` name had two candidates with
identical attributes — the bore problem exactly, one surface kind
over. Measured: the 48 faces bucket into **24 groups of 2, and 24 of
24 share a generatrix.** Adding `extruded_ellipse` to the identity key
is the whole change; conditions 2 and 3 do the discriminating unaltered.

This is not a widening of the rule. §4b's third restriction is to
*periodic* surfaces, and a swept ellipse is one. What would widen it is
grouping coplanar faces, which is still refused.

**The floors were never unpredictable — they do not exist.** The gap
cut goes clean through the blank, so its floor merges with the blank's
far face, which is what `nonexistent` means. `_cut_extrude_attrs`
reported `unknown` because it asked for a readable profile *before* it
asked whether the cut went through, and an ellipse profile was not
readable for an anchor point. Both are fixed: the through-cut test runs
first, since its answer never depended on the profile, and an ellipse
now yields its centre like a circle does.

Ordering is the interesting half. The anchor is only needed once the
floor is known to exist; asking for it first let an unreadable profile
hide a correct answer behind a diagnostic. The lesson generalises past
this one function — **derive the cheapest answer that settles the
question before the one that needs more of the input.**

`_sole_ellipse_in_sketch` now checks that an entry in `_ellipses` is
actually shaped like an ellipse before returning it. `expected_attrs`
is called over every named face of every part and answers `unknown`
rather than raising, so a malformed entity has to fail where the answer
is "no readable ellipse" rather than as an `AttributeError` three
frames down.

Measured, distinct OCC faces bound: **536 → 584** of 714, spur_gear
**7 → 55**. The remaining 26 of spur_gear's 81 faces are the 24 gap
floors that correctly do not exist, plus its two blank faces.

### 4d. Curve-section lofts (#4217)

A loft between two closed `curve_points` sections, each the only entity
in its sketch (an airfoil vane drawn smooth), builds one B-spline face
named `.lateral`. It has no analytic kind, so `_loft_curve_lateral`
predicts kind `loft` with one disc per section: centred on the mean of
the section's sampled points, on the section plane's normal, radius the
farthest sampled point. The matcher scores a `loft` prediction only
against `loft`, `other` and `bspline_surface` faces. A `pattern_linear`,
`pattern_circular` or `mirror` instance maps those discs and axes
(`_map_loft_sections`), so each patterned vane binds its own face rather
than the seed's. Before this the face had no prediction and could not be
named, so a root fillet between a smooth vane and its hub could not
select the vane. Any other non-circular loft section keeps `.lateral`
`unknown`.

## 5. Reproducing

```
python spikes/drawings/audit_face_binding.py                # every example
python spikes/drawings/audit_face_binding.py bracket        # one part
python spikes/drawings/audit_face_binding.py --verbose bracket
```

Needs pythonocc-core. Prints per-part named/OCC/bound counts, distinct
targets, and every unbound face with the predictor's reason.
