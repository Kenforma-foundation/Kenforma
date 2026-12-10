# Handoff — seat 3, drawings and standards

**Written:** 2026-09-08, per `docs/team-plan.md` §7. Rolling on token cost, not
on being stuck: nothing is half-built and no PR is open.
**Describes `main` at:** `352cf34` (*Merge pull request #163 from
dugglebya/seat/gl-face-pick-wiring*). History was `git fetch --unshallow`'d
before any hash here was quoted — 787 commits — per §4.2.
**Read first:** your §2 charter, then `docs/phase-d6-dxf-design.md` and
`docs/drawings-view-convention.md`, then this.

---

## 1. Where the work stands

**Everything this seat built is merged. Nothing is half-built.** ~~Sixteen~~
**Eighteen** PRs, all in `main`:

| what | PR |
|---|---|
| NOTES wrap; organisation name from `kenforma.toml` | #93, #101 |
| The view-frame reflection fix, and the convention written down | #112, #115, #131 |
| `starfighter_wing.kendraw`, the first two-view sheet | #126 |
| `AssemblyView`, BOM, balloons, parts list | #130 |
| Assembly geometry hash | #133 |
| Drawing-relevant geometry filter; datum letters as anchors | #134, #135 |
| DXF design section | #137 |
| Revision block (D6 item 5) | #141 |
| **Curve identity through the HLR seam** | #143 |
| **DXF backend (R12)**, and its release gate | #146, #147 |
| REV-cell wording | #152 |
| Surface finish (Y14.36M), weld symbols (AWS A2.4) — **D5.9** | #154, #156 |

**D6 is complete except item 2**, which is blocked on a decision that never
reached the lead — §3.1 states it in full, because it is the single most
important thing in this note.

**OCC-tier baseline on `352cf34`:** `6568 passed, 51 skipped, 0 failed` in
6m18s. `ruff check .` clean. Run it with
`/root/mf/envs/occ/bin/python -m pytest tests/ -q` — that interpreter is the
only one in this container with `pythonocc-core`, `reportlab` **and** `ezdxf`.
The default `python3` has none of them, so a suite run there quietly skips the
half of the drawings tests that matter. `PyQt6` is absent, which is why 51
skip.

---

## 2. What I know that the docs do not

### 2.1 The view convention, and how I got it wrong twice in one day

`docs/drawings-view-convention.md` stated it then: **Z up, Y forward, the
part's front faces +Y.** **Superseded 2026-09-27:** named views follow the
FreeCAD / NX / Fusion convention (front eye at −Y). This section records
how the 2026-09-07 convention was derived, including both wrong guesses.
Read `docs/drawings-view-convention.md` before touching
`PROJECTION_DIRECTIONS`. What the doc cannot convey is how easy it is to
re-derive it wrongly, so here is both failures.

**First**, I wrote a six-row target table for the view frames under the *common
CAD* convention (front at −Y) when `orthographic.py` states the opposite. Four
of six rows were wrong, and the PR merged before I caught it (#98, corrected by
#112).

**Second**, I reported that `right` and `left` were swapped in
`PROJECTION_DIRECTIONS` and was **wrong** — I read the old comment's "X right"
as naming the *part's* right. The drafting definition is the **front-view
observer's** right: that observer stands at +Y looking along −Y with Z up, so
their right hand points along world **−X**, which makes `right = (+1,0,0)`
correct. The map was always right; only the comment was wrong. The lead had
concurred with my error and withdrew it; I checked their reasoning against the
frame before retracting (#115, #131).

**The lesson, which is the whole reason the doc exists:** which axis is the
part's front, and whose right "right" means, are **conventions, not
derivations**. Do not reason them out from a comment. And the underlying
finding is convention-free and worth keeping: `gp_Ax2` is right-handed about
its *main direction* (`X × Y = look`), a screen frame is right-handed about
`−look`, so **all seven canonical views differ from the naive projector by a
reflection**. That is what #112 fixed; a three-argument `gp_Ax2` fixes alignment
and *not* the reflection, which I measured on a spike after the lead's brief
prescribed it.

### 2.2 The HLR curve-identity contract, and what `SectionView` still lacks

`HiddenLineData`'s five lists now hold **`ProjectedPolyline`** — a `list`
subclass whose points are exactly what they were, carrying a `ProjectedCurve`
when HLR handed back an exact one (`kenforma/drawing/view/_hidden_line.py`).

**Why a `list` subclass and not a new type:** every existing consumer keeps
working untouched — indexing, iteration, `len`, slicing, `== [(x, y), …]`. A
slice or copy degrades to a plain `list` and loses `curve`, which is the safe
direction: fall back to the samples, draw the same picture slightly coarser.
Verified by rendering all four shipped sheets to SVG and LaTeX against a
worktree at the old `main` — **byte-identical**. That is pinned durably by
`tests/test_drawing_view_curves.py::TestNoBackendReadsTheCurve`, which renders
each sheet twice, strips every curve from the second, and compares bytes; it
asserts something *was* stripped so it cannot go vacuous.

**`None` is a real answer.** HLR returns a B-spline for a curve it cannot name
and **nothing is fitted to one** — a wrong circle in a DXF is a hole drilled in
the wrong place, worse than the polygon it replaces. `coffee_mug`'s swept handle
is the case that exercises it.

**Angles come from the sampled points, never from the OCC circle's frame.**
`_to_sheet` reflects the projection, so a frame-derived angle needs
un-reflecting by hand — see §2.1 for why that is a trap. Which of the two sweeps
an arc takes is decided by a sample from its middle.

**What is still missing:** `SectionView`'s cut-face outline (`view/section.py`,
`_cut_face_polylines_2d`) is assembled from 3D sample points rather than from
HLR edges, so it carries **no curve identity at all**. A section's hatch
boundary in DXF is still polygonal. Nobody has asked for it; it is the obvious
next extension and it is noted in `docs/phase-d6-dxf-design.md` §4.

### 2.3 The DXF gate is per-sheet, and that is a reading

Andrew's Q3 was "DXF is draft-only until its curves are exact". Q2 landing
changed what that means, so `Drawing.release(backend='dxf')` refuses **while any
curve on that drawing** reached it as sampled points instead of a `CIRCLE` or
`ARC`. `bracket` releases; `coffee_mug` and `starfighter_wing` refuse.

**A flat "no DXF is ever releasable" also satisfies the words.** I chose the
per-sheet reading because it makes the gate do work, and it is one condition
away from the flat one — `Drawing.approximated_curves()` in `document.py`. Both
readings are stated in `docs/phase-d6-dxf-design.md` §5 and in
`tests/test_drawing_dxf_release_gate.py`'s docstring. **If Andrew meant the flat
version, change it; do not assume the code is the decision.**

### 2.4 R12 facts that cost measurement to establish

- **R12 has no lineweight.** Group 370 is R2000+ and ezdxf drops it on write,
  verified in the written file. `POLYLINE` constant width (groups 40/41) is what
  survives, so **every stroked entity is a width-carrying polyline**, including
  ones that would naturally be a `LINE`. `CIRCLE` and `ARC` cannot carry width
  at all and come out at default weight — the price of the entity being a
  circle.
- **Use the AutoCAD control codes, not the Unicode escape.** ⌀ ° ± go out as
  `%%c %%d %%p` (`_dxf_helpers.dxf_text_encode`). The R12 `\U+2300` escape is
  *correct* and `decode_dxf_unicode` recovers it — but ezdxf's own viewer draws
  it as literal text, which is what a naive reader does. No escape survives in
  the file now. This refines Andrew's Q1 rather than contradicting it: the
  Y14.5 characteristics have no control code and still degrade to ASCII.
- **`saveas`, never a text stream.** Writing to a `StringIO` bypasses the byte
  encoder and emits raw UTF-8 under a header declaring ANSI_1252. That trap cost
  me a wrong finding I nearly wrote up.
- **`SOLID` takes three or four points.** `dxf_draw_solid` fans a convex polygon
  and **refuses a concave one** rather than fanning it, because a fan of a
  concave outline fills outside it — a wrong picture that looks right.

### 2.5 Render, then look. It caught eight defects a green suite did not

This is the habit worth inheriting. Every one of these passed the suite:

| what looking caught | where |
|---|---|
| the wing's span dimension drawn straight through the planform | #126 |
| `InstanceEdge` falling through to the *face* branch of the resolver | #130 |
| the front view drawn on its side (the "coffee mug" finding) | #115 |
| the ⌀9.525 hole as a 32-gon, 0.02293 mm sagitta vs a ±0.025 tolerance | #137 |
| straight edges still leaving at 33 vertices after the curve fix | #146 |
| `\U+2300` drawn as literal text | #146 |
| the REV cell overflowing, and the divider strike-through | #152 |
| the lay symbol as a notdef box; a leader across the whole plate | #154 |
| the V-groove and bevel **upside down** | #156 |

**How to look.** SVG: wrap it in an HTML page with
`img{width:3000px;height:auto}` inside an `overflow:hidden` div positioned to
crop, then
`/opt/pw-browsers/chromium-1194/chrome-linux/chrome --headless --no-sandbox
--disable-gpu --hide-scrollbars --screenshot=OUT.png --window-size=W,H
--default-background-color=ffffffff file://…/page.html` and read the PNG. DXF:
`ezdxf.addons.drawing.matplotlib.qsave(doc.modelspace(), 'out.png',
bg='#FFFFFF', fg='#000000')` — **pass `fg` explicitly**, or colour-7 ByLayer
entities render white on white and you get a blank image and think the file is
broken. Where the output is not visual, do the analogous check by hand: for the
relevance filter I dumped what every annotation on a real sheet anchors on,
field by field, and compared it to the filter's answer — that is what found the
datum-letter gap.

**And measure before writing it up.** Twice I nearly reported a defect that was
not one: the bracket note's "missing" leading zero (`4 x ⌀.375` is the author's
text — ASME drops it under an inch), and the circle that looked untangent in a
low-res crop and was tangent to 1e-9. Both took one command to disprove.

### 2.6 Anchoring is shared, and the datum symbols own it

`datum_symbol._resolve_attachment(annotation, drawing, *, default_offset, needs)`
is now used by the datum symbols, `SurfaceFinish` and `WeldSymbol`. They ask the
same question — where does a symbol attached to a *surface* sit — and sharing
the resolution keeps three symbols from disagreeing about what attaching means.
What differs is a parameter: the default offset, and the sentence the refusal
ends with.

> ⚠️ **Corrected 2026-09-08 (drawings seat, §5).** **Four consumers, not
> three.** `Balloon` resolves through it too, via
> `annotation/balloon.py:159`'s `_resolve_attachment_for`, which passes the
> function in as the resolver rather than importing the answer. So the
> agreement this section is about spans balloons as well — worth knowing
> before changing the signature. `_resolve_attachment`'s own docstring names
> only `surface_finish.py` and is the same two consumers short.

**One asymmetry to keep.** A datum symbol *requires* `applies_to`: it asserts
that this face is datum A and is meaningless without one. A surface-finish or
weld symbol accepts a bare `pos` — a general requirement covering every surface
not otherwise marked — and then draws no leader.

**And put the leader through the shared helpers** (`_emit_leader_svg`,
`_pdf_leader`, `_latex_leader`, `_dxf_leader`). The first surface-finish version
drew its own bare line with no arrowhead. One arrowhead implementation, not
four.

### 2.7 Things that are estimates, and are meant to be

`FCF_CHAR_WIDTH_FACTOR = 0.6` is how every backend fits text. **It is
optimistic by about 5%** — the real average advance at 2.5 mm is 1.583 mm
against the 1.500 assumed, so a 52 mm cell holds about **32** average
characters, not the 34 `REVISION_CELL_CHARS` computes. Measured in a browser
(`docs/revision-block-2026-09-07/README.md`). **Do not "fix" the constant**:
being the *same* estimate in four backends is exactly what it is for, and a cell
that fitted by real measurement would fit differently in each. Just do not spend
the last two characters.

### 2.8 Three traps that each cost a debugging session

- **`_build_face_index` matches by attribute in the part's LOCAL frame.** Give
  it a transformed compound and it silently binds *nothing* — in `AssemblyView`
  the hull bound 28 faces and the other twelve instances bound none, with a
  plausible-looking drawing. Build the index on each part's own compound and
  carry it forward through `BRepBuilderAPI_Transform.Modified`.
- **`NamedFace` hashes by identifier.** The starfighter's four wings are one
  part at four poses, so a dict keyed on the face collapses them. Anything
  per-instance keys on `(instance, identifier)`.
- **Y14.5 and Y14.35 letter rules differ.** Datums exclude I, O, Q; revisions
  exclude I, O, Q, **S, X, Z**. `validate_datum_letter` is right there and
  reusing it would silently admit three illegal letters.
  `tests/test_drawing_revision.py` accepts a letter through one validator and
  rejects it through the other, precisely so the difference cannot be tidied
  away.

---

## 3. Open questions

### 3.1 Where fast-forward rule 3 fires — **Andrew's, and it never reached him**

This is D6 item 2 and the only D5/D6 drawings item not done. I stated it in
#134's body and in check-ins; the lead says it did not arrive, so it is here in
full.

**The situation.** `Drawing.load_part` raises `PartGeometryChangedError` on
*any* pinned-`geometry_hash` mismatch (`document.py`). That raise **is** the
conservative fallback `docs/drawings-architecture.md` §"fast-forward rules"
describes: "until then, any geometry-hash mismatch is treated as
drawing-relevant". Rule 3 says a mismatch whose *drawing-relevant* hash still
matches should update the pins and log rather than fail.

**Why it cannot simply be switched on.** At `load_part` time **the drawing has
no annotations yet** — a `.kendraw` loads its part at the top of the file and
builds views and annotations afterwards. So the referenced subset, which is what
`kenforma/drawing/relevance.py` computes, is not knowable at the moment the
check currently fires.

**The decision.** Making rule 3 functional means moving the mismatch decision to
**export/release time**, which changes *when* a stale pin surfaces: today it
fails as soon as the file is run, afterwards it would fail when the sheet is
rendered. That is a contract change, not a refactor. The same answer decides
where `Drawing.relevance_hash()` lives as public API.

**My recommendation.** Move it, with the load-time check kept as a *warning*.
Concretely: `load_part` records the mismatch on the `PartRef` and logs it;
`export` warns and `release` raises. Rationale — the hard error exists to stop a
*released* drawing changing silently, and release is exactly where the
annotations exist and the answer is knowable. Losing the immediate failure costs
little, because nobody ships a `.kendraw` they have not rendered. `relevance.py`
and `Drawing.approximated_curves()` show the shape a `Drawing.relevance_hash()`
would take; put it on `Drawing` beside `current_revision()`.

### 3.2 The REV line is struck through by the title-block divider — **next session's first task**

Measured, not guessed: the template puts the revision field's baseline at
block-local **y=36** and a 2.5 mm body reaches **38.5**, while a horizontal
divider sits at **y=37**. The glyphs are crossed by it on every sheet, in every
backend. It predates the D6 wording change — it was just invisible behind a
string that was also running off the sheet (`title-block-rev-cell-overflow.png`
vs `title-block-rev-cell-fixed.png` in `docs/revision-block-2026-09-07/`).

**Why I did not fix it.** Moving the baseline up clears the divider and closes
on the DRAWING NO. line at y=41, so it is a **title-block layout change across
four backends**, not a constant — and it is not what Andrew asked for when he
picked the wording fix. The numbers to work with are in
`layout/title_block.py` (`TITLE_BLOCK_DIVIDERS`, `TITLE_BLOCK_LABELS`, which now
live there rather than in `backend/latex.py`) and the SVG template.

> ⚠️ **Corrected 2026-09-08 (drawings seat, §5).** **The strike-through is
> SVG-only, and the defect underneath it is bigger than one baseline.**
> `y=36` is the *SVG template's* number —
> `title_block_y14_1.svg.template`'s REV row is `translate(124, 45)` plus
> `y="9"`, so 45 − 9 = 36, and the y=37 divider does cross a 2.5 mm body.
> The other three backends read **37.5** — `TITLE_BLOCK_LABELS`
> (`(124, 37.5, 'revision', …)`) for LaTeX and DXF, the same literal at
> `backend/pdf.py:557` for PDF — which clears the divider by 0.5 mm.
> Rendered and looked at on this tree, `bracket_gdt`: struck through in SVG,
> **not struck** in PDF, and the DXF `TEXT` baseline measures sheet
> y=42.5 against a divider at 42, i.e. block-local 37.5 against 37.
>
> So the four backends do not agree about the title block, on two rows:
> `drawing_number` is **40.5** in the template and **41** everywhere else,
> `revision` **36** against **37.5**. **Nothing compares them.**
> `test_drawing_backend_latex.py` pins PDF against LaTeX, and
> `TestNotesWrapParity` pins all three against `NOTES_LINE_ROWS` — but only
> for the note's three rows, which is exactly why that cell is right and
> this one is not. The SVG template's other rows are compared to nothing.
> The divergence is not the D6 wording change either: `git log -S"124, 37.5"`
> puts 37.5 in `backend/pdf.py` at `22b0d45`, Phase D3, so SVG and PDF have
> disagreed since the second backend existed.
>
> `NOTES_LINE_ROWS`' own docstring states the principle the revision row
> breaks: *"the point of this exercise is text that does not cross a
> border."*
>
> **What the fix therefore is:** move the SVG template's two rows onto
> `TITLE_BLOCK_LABELS`' numbers, give the REV row named clearance over the
> divider in all four, and extend the notes-row parity idea to the whole
> table. Still a layout change across four backends — but the change to
> three of them is headroom, not a strike-through.

### 3.3 Unowned, and explicitly not this seat's

On the **released** `bracket_gdt` sheet, datums A and B both terminate at the
view centre: a back-facing face's NamedEdge-fallback region spans the whole
outline and `DatumFeatureSymbol` takes its centroid. Y14.5 wants the symbol on
the feature's edge. Raised on #115 and in `docs/view-frame-2026-09-07/README.md`
for the planner as a STATUS item. **Do not adopt it without being given it.**

> ⚠️ **Corrected 2026-09-08 (drawings seat, §5).** **Not A and B — A and the
> flatness frame.** Every leader tip on that sheet, from
> `_resolve_attachment` on the live drawing:
>
> | annotation | face | tip, sheet mm |
> |---|---|---|
> | datum **A** | `Boss1.bottom` (back-facing) | **(216.0, 175.0)** — view centre |
> | datum **B** | `Boss1.side_3` | (292.2, 175.0) — right edge |
> | datum **C** | `Boss1.side_0` | (216.0, 225.8) — top edge |
> | ⏥ 0.050 | `Boss1.top` | **(216.0, 175.0)** — view centre |
> | ⌖ ⌀0.100 Ⓜ | the ⌀9.525 dimension, not a face | (110, 110) — that dimension's own `pos` |
>
> B and C land on their edges and are fine. The second tip at the centre is
> the flatness frame, and it is a *different* case: `Boss1.top` faces the
> viewer, so its region legitimately is the whole outline and the centroid
> is the middle of the face — which Y14.5 permits for flatness. So the
> defect is **one** annotation, datum A, and the mechanism is exactly the
> back-facing `NamedEdge` fallback this section names.
>
> `docs/STATUS.md` §4 item 21 carries the same "datums A and B" wording. It
> is the planner's file; flagged to the lead rather than edited here.

### 3.4 Waiting on the kernel seat

`Part.part_number` and `Part.description` (Andrew's assembly-design Q3).
`BOMRow` and `parts_list.py` read them forward via `getattr` and fall back to
the part's name, so nothing changes here when they land — the fallback goes away
on its own.

> ⚠️ **Stale when written; corrected 2026-09-08 (drawings seat, §5).**
> **They landed, and nothing is waiting.** `Part.__init__` takes keyword-only
> `part_number` and `description` (`part/__init__.py:440-441`), added by the
> kernel seat in **PR #124** (`3abeef0`) — which is an ancestor of `352cf34`,
> this note's own base commit, so the section was already out of date on the
> day it was written. `examples/bracket.kenforma` declares `KF-BRK-0001` and
> `examples/starfighter_wing.kenforma` `KF-SF-2001`, so the BOM has live rows.
> `docs/phase-d6-assembly-drawing-design.md` §4 and §7 already carry the
> kernel seat's own correction; this note missed it.
>
> The `getattr` reads at `drawing/bom.py:154-155` and
> `annotation/parts_list.py:199` are still there, so the fallback has *not*
> gone away on its own — it now always finds the attribute and never fires.
> Collapsing the three to plain attribute reads is a real, small cleanup and
> is the one thing left in this section. A part **revision** is still not on
> `Part`, and nothing has asked for one.

---

## 4. First three things I would do next

1. **Put §3.1 to Andrew through the lead, before writing any code for it.** It
   is one question with one recommendation and it has been stalled a full round
   because it never got asked. Everything else in D6 is done.
2. **Fix the REV divider strike-through (§3.2).** It is small, it is measured,
   it is on every sheet in every backend, and it is the only known *defect* in
   shipped output. Crop the title block at 3× before and after; the before image
   is already committed. *(⚠️ 2026-09-08: on every sheet, in **SVG** — see
   §3.2's correction. The other three backends clear the divider by 0.5 mm and
   disagree with the template by 1.5 mm, which is the same bug seen from the
   other side and makes the fix a four-backend parity job rather than four
   copies of one move.)*
3. **Write the D7 outline** — MBD and ASME Y14.41, per
   `docs/drawings-architecture.md`. On the D6 pattern: one page, the questions
   Andrew has to settle, then the design doc. The two that will decide its size:
   **does a 3D-annotated model need a viewer, or is it STEP AP242 semantic PMI
   written and never displayed?** and **do the D5 annotation objects become the
   PMI carriers, or does PMI get its own model?** The second is the expensive
   one — reusing `FeatureControlFrame` sounds free and is not, because a PMI
   frame is attached to geometry in 3D rather than to a projected face on a
   sheet, which is the anchor layer §2.6 is about, one dimension up.

Smaller things, if the lead wants filler rather than a phase: more A2.4 weld
types (a branch in `_weld_shape` each), the remaining Y14.36M fields, or a
**weldment example sheet** — the four shipped drawings are a machined plate, the
same in two views, a ceramic mug and a carbon-fibre wing, and **none is welded**,
so `WeldSymbol` is deliberately absent from the sweep rather than put on a sheet
where it would be a false instruction.

Three stale branches of mine are still on the remote from merged PRs —
`seat/drawings-assembly-view`, `seat/drawings-relevance`,
`seat/drawings-view-frame`. Safe to delete; I did not, because nobody asked.

> ✅ **Confirmed 2026-09-08 (drawings seat, §5).** `git cherry origin/main
> origin/<branch>` marks each one's single commit `-`, i.e. its patch is
> already upstream, and `seat/drawings` itself is level with `main`. Nothing
> unmerged on any of the four.

---

## 5. Verified against the tree — 2026-09-08, by the next session

**Who and why.** Written by the seat that inherited this note, as its first
task, per `docs/team-plan.md` §7 step 2 — *"the lead checks the note against the
tree before archiving anything… a handoff that cannot be checked is a handoff
that will mislead."* That step has paid for itself twice already, both times on
notes written in good faith by the seat that knew the area best, which is the
argument for doing it rather than against.

**Base.** `main` at `c827dfb`, 795 commits, `git fetch --unshallow` run first
(the sandbox clone arrives at 351 commits and `git log` bottoms out on a
boundary commit that looks like a root — `team-plan.md` §4.2's trap).
`352cf34`, this note's own base, is 787 commits, and the eight commits between
the two are **four docs-only PRs** (#164–#167): `git diff --stat 352cf34..c827dfb` touches
`ROADMAP.md`, `docs/STATUS.md` and three handoff notes and no code at all. So
every code claim below was checked against the same tree the note describes.

**Method — the note's own, from §2.5.** Read each claim out of the tree rather
than out of the note; measure rather than repeat; render and look. The
`_resolve_attachment` and `approximated_curves` numbers come from running them
on the live drawings, the DXF facts from the written bytes, and the
strike-through from a 20 px/mm crop of `bracket_gdt` in SVG and in PDF.

### 5.1 What was checked

| § | Claim | Verdict |
|---|---|---|
| head | `352cf34`, 787 commits, unshallowed | ✅ both exact |
| 1 | the PR table — all 18 numbers merged to `main` | ✅ all present; #93 is `0379d85`, merged with a non-standard message |
| 1 | "Sixteen PRs" | ❌ **eighteen**; corrected |
| 1 | nothing half-built | ✅ `git cherry` clean on all three stale branches |
| 1 | `/root/mf/envs/occ/bin/python` is the only interpreter with OCC + reportlab + ezdxf | ✅ and stronger — see 5.3 |
| 2.1 | `PROJECTION_DIRECTIONS['right'] == (+1, 0, 0)` | ✅ unchanged |
| 2.2 | `ProjectedPolyline(list)`; `TestNoBackendReadsTheCurve` asserts something *was* stripped | ✅ both, verbatim |
| 2.2 | `SectionView._cut_face_polylines_2d` carries no curve identity; noted in the DXF doc §4 | ✅ still true, still §4 |
| 2.3 | the gate is per-sheet; `bracket` releases, `coffee_mug` and `starfighter_wing` refuse | ✅ measured: `approximated_curves()` = 0, 0, 14, 20 |
| 2.4 | R12 drops group 370; every stroked entity is a width-carrying polyline | ✅ in the written file: `AC1009`, **0** group-370 records, **0** `LINE`, 26 `POLYLINE` at widths 0.25 / 0.3 / 0.5 |
| 2.4 | `%%c %%d %%p`, no `\U+2300`, `ANSI_1252` | ✅ 2 × `%%c`, 1 × `%%p`, 0 escapes, 0 raw UTF-8 |
| 2.4 | `dxf_draw_solid` refuses a concave polygon | ✅ `_is_convex` guard present |
| 2.5 | the chromium recipe | ✅ used it for every crop here |
| 2.6 | `_resolve_attachment` shared by three symbols | ❌ **four** — balloons too; corrected |
| 2.6 | the bare-`pos` asymmetry; the four leader helpers | ✅ both, verbatim |
| 2.7 | `FCF_CHAR_WIDTH_FACTOR = 0.6`; 52 mm ÷ 1.5 → `REVISION_CELL_CHARS = 34` | ✅ exact |
| 2.8 | `NamedFace.__hash__` is `hash(self.identifier)`; `RESERVED_REVISION_LETTERS = frozenset('IOQSXZ')` against Y14.5's I/O/Q | ✅ both |
| 3.1 | `load_part` raises on *any* geometry-hash mismatch; `relevance.py` computes the subset | ✅ `document.py:514`, unconditional; `drawing_relevance_hash` and `is_relevant` exist |
| 3.2 | baseline 36, divider 37, **every backend** | ❌ **SVG only**; corrected, with the larger defect it uncovered |
| 3.2 | (added) does anything compare the backends' title-block rows? | ⚠️ only the note's three, via `TestNotesWrapParity`; the rest, nothing |
| 3.3 | datums **A and B** at the view centre | ❌ **A and the flatness frame**; corrected, with the measured tips |
| 3.4 | waiting on the kernel seat | ❌ **stale when written** — PR #124 predates `352cf34`; corrected |
| 4 | three stale remote branches, safe to delete | ✅ `git cherry origin/main` marks all three `-`, i.e. already upstream |

**Re-measured, `c827dfb`, `/root/mf/envs/occ/bin/python -m pytest tests -q`:**
`6559 passed, 60 skipped, 0 failed` in 6m33s. `ruff check .` clean as its own
command. That is the **same 6,619 collected** as §1's `6568 / 51` — the nine
tests that moved from passed to skipped are the whole `latex` tier, which wants
a TeX toolchain this container has not got and the predecessor's evidently had.
Cloud tier on the same interpreter
(`-m "not occ and not gpu and not display and not latex"`): **5611 passed,
33 skipped, 975 deselected** in 98s.

### 5.2 Two things for the lead, in other seats' files

Both are the same shape as 3.3 and 3.4 — a claim that was true when written and
is not now. Neither is edited here.

- **`docs/STATUS.md` §4 item 21** repeats "datums A and B both terminate at the
  view centre". The measured tips are in 3.3's correction: B lands on its edge.
- **`docs/STATUS.md` §2 and §4, and `ROADMAP.md` §"Phase D6", all say Phase D6
  is closed.** `docs/phase-d6-outline.md` §1 lists six items and **item 2 —
  "fast-forward rule (3) becomes functional" — is not built**: `load_part` still
  raises on any mismatch, which the architecture doc names as the *conservative
  fallback* rather than the rule. Item 1 shipped (`relevance.py`), which is what
  makes item 2 possible; §3.1 is the decision it waits on. What closed in round
  eleven is the **assembly-drawing design doc's §8 table**, which does not
  contain item 2. Five of six is the accurate claim.

### 5.3 The environment, since it has to be rebuilt every session

The OCC environment is not committed and this container starts without it.
`$HOME` is `/root`, so the note's absolute path is right once it exists:

```
bash Miniforge3-Linux-x86_64.sh -b -p ~/mf
~/mf/bin/conda create -y -n occ -c conda-forge python=3.12 pythonocc-core
~/mf/envs/occ/bin/pip install -e '/home/user/kenforma[dev]'
~/mf/bin/conda clean -a -y
```

**Stronger than §1 says: the default `python3` cannot run the suite at all any
more.** It is 3.11, and `setup.py` has required `>=3.12` since PR #129, so
`pip install -e .` there fails outright with *"Package 'kenforma' requires a
different Python"* — it does not merely skip the OCC tests. The conda env is the
only interpreter in this container, not just the best one. Add `pypdfium2` to it
if you want to rasterise a PDF: there is no `pdftoppm`, no `pdflatex` and no
`convert` here, so the `latex` tier stays laptop-only and a PDF is looked at
through `pypdfium2` or the harness's own PDF reader.
