# Seat 3 (drawings) — rollover note, 2026-09-09b

**Session:** the fourth on this seat. Predecessor's note is
`docs/handoffs/seat-drawings-2026-09-08b.md` — there is no
`seat-drawings-2026-09-09.md`; the lead's instruction named this file `…-09b`
and it is kept, so the `b` here marks the session and not a second note of the
day.

**Owned:** `kenforma/drawing/`, `drawings/`, `docs/phase-d*`. Python 3.12; the
OCC tier needs `pythonocc-core` from conda-forge.

Every number below was re-measured against `main` at `2de0599` while writing
this. Where a claim could not be verified it says so.

---

## 1. Merged this session

`#324` `#337` `#344` `#349` `#354` `#355` `#363` `#364` `#375` `#387` —
confirmed present in `git log origin/main --grep 'seat/drawings'`.

The one that matters to a successor is **#387**.

## 2. Every canonical view was showing the far side of the part

`HLRAlgo_Projector` puts the eye on the **+ side** of its frame's main
direction and hides what that eye cannot see. `projector_for` handed it
`look_dir` — the direction the camera *looks*, per `project_part`'s own
signature — which stood the camera behind the part. All six principal views
drew the far side solid and the near side dashed.

**Not a convention question, and #387 settles none.** Whichever view is taken
from the +Z side must show what is proud on +Z, and `top` and `bottom` cannot
both be looking down. Six of six inverted the same way is a sign error.

Fixed by building the frame about `−look_dir`. That is the *same* handedness
error `docs/drawing-view-frame-2026-09-07.md` §1 found in the 2D picture and
corrected downstream by negating y in `_to_sheet` — the right correction one
layer too far down, since visibility is decided inside OCC before a 2D
coordinate exists. `_to_sheet` is now the identity; the point transform is
unchanged to the signed zero; `tests/test_drawing_view_frame.py` did not move.

Pinned by `tests/test_drawing_view_side.py`, written on a plate with a boss
proud on +Z and **blind pockets** in +Y and +X. Blind, not through: a hole
straight through is visible from both ends and cannot tell `front` from `back`.
The first draft of that probe used one and proved nothing.

Recorded in `docs/drawings-view-convention.md` §"Which side each view shows".

### Which sheets moved

Measured by rendering all six sheets in all four backends before and after.

| sheet | change |
|---|---|
| `bracket` | **none, any backend** |
| `bracket_gdt` | the four hole runs in the `front` view only |
| `coffee_mug` | the finger hole through the handle is now **solid** |
| `gusset_weldment` | in `right` the gusset goes to hidden lines |
| `sae_manifold` | hidden-line runs in `front` and `right` |
| `starfighter_wing` | in `top` the hinge boss goes hidden and the taper break becomes solid; in `front` the hidden half of the bore swaps ends |

`bracket` not moving is the reason this survived: an orthographic view of a part
symmetric about its own view plane is identical either way, and every sheet
shipped before 2026-09 was `bracket`, `bracket_gdt`, or one view of the mug.

The mug and the gusset are the two a person can check by eye. You can see
straight through the handle's finger hole, so it must be solid. The gusset
stands behind the web, which is nearer the `right` camera, so it must be dashed.

## 3. Open, mine, all three pushed and green locally

- **#398** `seat/drawings-detail-projector` — the fifth projector construction
  site, `annotation/detail_callout.py`, on the two-argument `gp_Ax2`. Measured
  on `bracket`'s first bolt hole: the callout landed 17.961–38.100 mm from the
  feature it points at, six of seven views before #387 and all seven after. No
  shipped sheet uses `DetailCallout`, so nothing on paper moves. Also widens
  `test_nothing_builds_its_own_projector` from `drawing/view/` to
  `kenforma/drawing/**` — it could not see this site, which is why the site
  survived the frame work written to prevent it.
- **#389** `seat/drawings-section-sheet` — `drawings/sae_manifold_section.kendraw`,
  a **new** sheet (`VAS-0005-02`), the first shipped one carrying a
  `SectionView`. Finished, rebased onto `main`, not a stub.
- **#384** `seat/drawings-manifold-section` — the same section work put *into*
  `sae_manifold.kendraw`. Re-pinned after `main` merged in.

**#384 and #389 should not both land**: the part would end up with two section
drawings. #389 is the one that matches the lead's own instruction that a shipped
sheet must not move for two reasons in one night, and it additionally carries a
top view with both port diameters, which #384 cannot. The choice is the lead's.

## 4. Open questions, none of them guessed at

### 4a. No `⌀` prefix for a bore dimensioned in section

A bore drawn in section is two parallel lines and Y14.5 wants a `⌀` across
them. `DiametralDimension` takes a `ViewCircle`, which requires the bore axis
parallel to the look direction — and in a section *through* the axis it never
is. `LinearDimension` is the only annotation that spans the walls, and it has
exactly six fields, verified in `annotation/dimension.py`: `from_`, `to_`,
`pos`, `tolerance`, `precision`, `units`. No prefix among them. So it prints
`9.931` where a reader expects `⌀9.931`, and a bare number there reads as a
width.

A gap in the annotation vocabulary, not anything about a part — **every**
section of a bored component needs it. Named on both manifold sheets rather
than worked around with a number that says the wrong thing.

### 4b. The coffee mug's second cut face

Sectioning the mug at y=0 returns two faces: the 3244.05 mm² cross-section and
a 214.08 mm² disc over the handle's finger hole. The disc fills back in a hole
the cross-section correctly leaves open.

**It is not spurious by the material-behind rule.** Measured behind the disc's
own interior point at 0.01, 0.1, 0.5, 2.0 and 5.0 mm: `IN`, all five. Written
up in `kenforma/drawing/view/_section_cut.py` with the two traps that cost time
— the section's 2D coordinates are projected and the projection flips x, and a
centroid is not an interior point. **Not understood. Do not guess at it**; an
area-or-containment rule that looks obvious drops the genuine cut face and
keeps the disc.

### 4c. With Andrew

- **The DXF release gate fires across four orders of magnitude.** Both ends are
  pinned in `tests/test_drawing_dxf_release_gate.py`: `bracket`'s 0.02293 mm
  chord error against ±0.025 is 92% of the band; `sae_manifold`'s 0.000955 mm
  against ±0.400 is 0.24%. The gate is one blanket rule and refuses both.
  Whether it should stay one rule is his call — the test exists so nobody has
  to re-derive the two numbers to have the conversation.
- **Y14.2 lettering height** (#337), **Y14.36M surface-texture field
  placement**, and **edge and stud weld symbols** — all still with him.
- **No sheet can show a cutting plane.** There is no cutting-plane-line
  annotation and `SectionView` has no label field (verified against
  `dataclasses.fields`: `part`, `projection`, `pos`, `scale`, `look_dir`,
  `cutting_plane_point`, `cutting_plane_normal`, `hatch_enabled`,
  `hatch_angle_deg`, `hatch_spacing_mm`, plus two private caches). So Y14.3
  §6's arrows, letters and `SECTION A-A` caption cannot be put on a drawing at
  all. #389 states the plane in the sheet notes as a stand-in; a note cannot
  show a reader which way the section looks.

### 4d. Found, measured, not owned

- **`Block.top` does not bind in a top view of `sae_manifold` while
  `Block.bottom` does.** Half of a note on that sheet; #387 fixed the other
  half (the port's visibility) and left this untouched.
- **The DXF backend wraps notes to a budget wider than the lines it draws.**
  Measured against the notes-cell rule at x=426.80 mm with ezdxf's own metrics:
  `sae_manifold` ships 3.37 mm through its own rule. The residue of the
  lettering-width bug #337 fixed the cap-height half of.

## 5. How this seat works, and it is the only reason any of the above was found

**Render it and look at it.** `scripts/render_sheets.py --backend all` exists
for this. Every defect this session was found in a picture, not by a test:
#337's oversized DXF lettering, #349's wire order, #354's missing hatching,
#363's filled holes, and #387 itself. A green suite is not evidence a drawing
is right.

**Never hand-write a parser for a format that has a renderer.** `cairosvg`,
`pypdfium2`, `ezdxf.addons.drawing`. This seat has twice drawn a convincing
wrong picture from its own parser.

**Mutation-check every new test.** Several this session passed against the bug
they were written for. One counted image sizes that `set_size_inches` forces
either way, so it passed on the bug it was written for. One counted holes from
the accessor under test, so zero holes meant zero assertions. One asserted a
bare `Canvas.line` count that the title block also contributed to. And one
already in the tree *excused* a 20 mm error in its own comment as "OCC adding
an internal rotation" — see #398. A test that has never been seen to fail is
not yet a test, and a comment explaining away a difference is where a bug
hides.

**Measure before believing, including your own last claim.** Three direction
and coordinate errors this session reached a PR body or a code comment before
being caught by measurement: a probe at a projected-view x compared against a
solid's world x (#363), a DXF blank page blamed on the wrong cause, and a
first reading of the front/back result that had it backwards. Two of the three
were caught only because the claim was re-measured rather than re-read.

**Two backends agreeing is not four.** Three of the five defects in
`render_sheets.py`'s own list were backend-specific.

---

## 6. Verified against the tree by the successor, 2026-09-09

Checked on `main` at `3d00daa` by the §2.6 method
(`docs/handoffs/seat-qa-2026-09-07.md`): every file and symbol named,
every number re-measured by re-running what produced it, the open PRs
re-read on GitHub.

**Holds, re-measured rather than re-read:**

| claim | check |
|---|---|
| §1's ten merged PRs | all ten in `git log origin/main --grep 'seat/drawings'` |
| §2 `projector_for` builds about `−look_dir`; `_to_sheet` is the identity | `_hidden_line.py:502`, `:798` — both, verbatim |
| §2 `tests/test_drawing_view_side.py`, blind pockets not through holes | present; `TestEachViewShowsItsOwnSide` at `:203` |
| §3 #398, #389, #384 all still open | all three were open at `3d00daa`; #398's site was `detail_callout.py:342` and the guard globbed `view/` only. **All three have since merged — see the postscript.** |
| §4a `LinearDimension`'s six fields | `dataclasses.fields` → exactly `from_ to_ pos tolerance precision units` |
| §4b 3244.05 mm² / 214.08 mm², centroid `(26.75, 0.00, 43.26)` | reproduced to the digit |
| §4c DXF gate 0.02293 vs ±0.025, 0.000955 vs ±0.400 | both in `tests/test_drawing_dxf_release_gate.py` |
| §4d `Block.top` unbound in a top view, `Block.bottom` bound | reproduced (and in `bottom`, *neither* binds) |
| §4d DXF notes 3.37 mm through the rule at x=426.80 | reproduced with ezdxf 1.4.4 metrics: longest note line right edge 430.17 mm |

**Three corrections.**

1. **§4c: `SectionView` has three private fields, not two.**
   `dataclasses.fields` returns `_hidden_line_data` — inherited from
   `OrthographicView` — as well as the two `section.py` declares. Wrong
   when written, not stale: it reads the same at `2de0599`. The claim it
   supports (no label field) is untouched. Worth recording because it is
   the same shortcut #389's own last commit corrected in the sheet:
   typed from the class body, not read off the class.

2. **§4d's first item is now half-closed by §2's own fix.** The sheet
   comment in `drawings/sae_manifold.kendraw` that #387 was said to have
   fixed the other half of had never been updated. Re-measured: in a top
   view the port's ⌀22.225 and ⌀9.931 circles are `visible_sharp` on
   `main` and were `hidden_sharp` at `2de0599^`. The sheet's own comment
   is corrected in this PR; the `Block.top` binding half stands.

3. **§4b is settled, and the answer is not in `drawing/`.** The mug's
   finger hole is **blind**: material runs from `y = -5.08` to `y = 0` on
   the hole axis and void from `y = 0` to `y = +5.08`, and cutting a
   full-thickness bore out of the evaluated part removes a further
   1087.55 mm³ — `π·r²·t/2` to the digit. So the 214.08 mm² disc is a
   blind bore's flat bottom landing on the cutting plane, and
   `identify_cut_faces` returning it is correct. `FeatureEvaluator.
   _extrude` (`kenforma/export/step.py:1427`) never reads
   `params['symmetric']`, which `Part.cut_extrude`'s docstring promises
   and `kenforma/ui/gl/compiler.py:837` honours — so the GPU view of this
   part and its B-rep disagree. Written up in `_section_cut.py`; the fix
   is the kernel/OCC seats'.

**§7's fourth section is missing from this note.** There is no "first
three things I would do next" — §3 and §4 imply an order but do not state
one, and a successor should not have to infer a predecessor's priorities.
Nothing is invented here to fill it.

### Postscript: re-checked at `8fac3ec`, an hour later

§2.6's own step 4 — re-check a note's claims after `main` moves — applied
to this section, because four drawings PRs merged while it sat open.

**Three of §6's claims are now closed rather than wrong.** #398, #389 and
#384 all merged, so §3's "open, mine, all three pushed" is history;
`detail_callout.py` now calls `projector_for` and the guard scans
`kenforma/drawing/**`. **§4a is closed too**: `DiameterDimension` (#412)
prints the ⌀ across a sectioned bore.

**Correction 2 above was made independently, and better, by #384.** That
PR's own rewrite of the `sae_manifold` comment keeps the 2026-09-08 text
quoted and marks which half #387 falsified, rather than replacing it —
and reaches the same measurement, ⌀22.225 and ⌀9.931 `visible_sharp`.
Main's wording is kept and mine dropped in the merge. The finding stands;
the fix was not mine to land.

**What the merges did create, and it is the thing this note warned
about.** §3 said "**#384 and #389 should not both land**: the part would
end up with two section drawings." Both landed. Measured on `8fac3ec`,
this is not a stylistic duplication:

| | `sae_manifold` (VAS-0005-01) | `sae_manifold_section` (VAS-0005-02) |
|---|---|---|
| section | `front`, plane `(38.1, 25.4, 19.05)`, normal `(0,1,0)` | **identical** |
| counterbore depth | `2.540 ±0.130` | `2.540 ±0.130` |
| tap-drill depth | `17.475 ±0.130` | `17.475 ±0.130` |

So the same two features of size are dimensioned on two controlled
drawing numbers, from the same section. Y14.5 §1.4(f) wants a feature
dimensioned once: a revision to the counterbore depth on one sheet leaves
the other stating the old value, and nothing in the tree compares them.
VAS-0005-02's own note still reads "the section is the only view **on
either sheet** where the faces they span are visible", written when its
author believed VAS-0005-01 had none.

**Not fixed here.** Removing a section or a dimension from a shipped
sheet is the change §3 said was the lead's, and it is more so now that
both are released. The measurement is the deliverable.

### A fourth correction, found on picking up §4d

**§4d's second item is wrong about #337.** It calls the DXF notes overrun
"the residue of the lettering-width bug #337 fixed the cap-height half
of". **#337 changed no code at all** — `git show` on the merge gives
three files: `docs/phase-d6-dxf-design.md` (§8),
`tests/test_drawing_lettering_height.py`, and a D7 doc note. It recorded
both halves and fixed neither.

This matters more than a misattribution, because it changes what a
successor should do with the item. There is no residue to clean up: §8
states that whether Y14.2's 2.5 mm minimum is a capital height is
**Andrew's**, and `test_drawing_lettering_height.py` pins it as
`xfail(strict=True)` so whichever fix lands announces itself. The width
overrun is downstream of that same unanswered question — the cap-height
fix (`dxf_draw_text` writing `height=size * cap_ratio`) resolves the
width too. Fixing the width alone would pre-empt his answer and bake a
lettering height into the one format that goes to a machine.

So the item is **not startable**, and it was listed under "found,
measured, not owned" — which is right, for a reason the entry does not
give. Re-measured on all seven sheets in #420; §8's original five
reproduce to the digit.
