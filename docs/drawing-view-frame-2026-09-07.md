# Every canonical view is drawn as a mirror image

**Found by:** drawings seat (seat 3), 2026-09-07, against `main` at `a23192c`.
**Status:** **Fixed**, both halves, on Andrew's instruction of 2026-09-07 —
reflection and alignment. §4 has the fix and the measured cost.
**Pinned by:** `tests/test_drawing_view_frame.py`.
**Superseded in its mechanism, not its finding, 2026-09-09** — §4a's
y-flip was the right correction one layer too far downstream. The same
handedness error also had OCC hiding the wrong side of the part, which
no 2D fix could reach. The frame is now built about `−look` at the
source; the picture this note fixed is unchanged and its test did not
move, and `_to_sheet` is the identity. See
`docs/drawings-view-convention.md` §"Which side each view shows".
**Found while:** laying out `drawings/starfighter_wing.kendraw`, which wants a
planform view and a chord-wise view on one sheet and cannot have them.

**This note was rewritten twice before it was right, and both earlier versions
are wrong in ways worth knowing about — §5.**

---

## 1. The reflection

`_run_hlr` built its projector as

```python
gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(*look_dir))
```

`gp_Ax2` is a right-handed frame about its **main direction**: its X and Y
directions satisfy `X × Y = look`. A **screen** frame is right-handed about the
vector pointing out of the screen at the viewer, which is `−look` — hold your
right hand with the fingers going from screen-right to screen-up and the thumb
points back at you, not away.

Those two differ by a **reflection**. Measured, for all seven entries in
`PROJECTION_DIRECTIONS`:

| view | look | `X × Y` | viewer side (`−look`) | |
|---|---|---|---|---|
| `front` | (0,−1,0) | (0,−1,0) | (0,+1,0) | reflected |
| `back` | (0,+1,0) | (0,+1,0) | (0,−1,0) | reflected |
| `top` | (0,0,−1) | (0,0,−1) | (0,0,+1) | reflected |
| `bottom` | (0,0,+1) | (0,0,+1) | (0,0,−1) | reflected |
| `right` | (+1,0,0) | (+1,0,0) | (−1,0,0) | reflected |
| `left` | (−1,0,0) | (−1,0,0) | (+1,0,0) | reflected |
| `iso` | (0.58,−0.58,−0.58) | *(not axis-aligned; see below)* | | reflected |

**Every view, by construction.** Nothing about which world axis is the part's
front enters this, which is what makes it a statement worth trusting — see §5.
`iso`'s frame is not axis-aligned, so its row carries no integer triple: the
handedness argument is general and covers it, and rounding a
(0.577, −0.577, −0.577) unit vector componentwise produces something that is
not a direction at all — which an earlier draft of this table did.

The same thing on projected geometry rather than on a constructor: three points
on a part's top face taken counter-clockwise as seen from above come back
clockwise on the sheet.

## 2. Why it matters

**A mirrored drawing is a drawing of the mirror-image part**, and it is the
failure a reader cannot catch. A reflection is not a rotation: no amount of
turning the paper round corrects it. The outline of a symmetric plate looks
identical either way while the datum letters and the dimensions sit against the
wrong edges.

**All three shipped drawings are affected** — `bracket.kendraw:63` and
`bracket_gdt.kendraw:88` through `top`, `coffee_mug.kendraw:39` through
`front` — and `bracket`'s projected outline is measurably *not*
mirror-symmetric, so this is visible on the sheet rather than merely formal.

On `bracket_gdt`, which is the released one: datums **B** (`Boss1.side_3`) and
**C** (`Boss1.side_0`) are opposite faces of the plate. A reflection swaps which
edge of the sheet each is drawn against, so a reader measures the position
tolerance from the wrong datum feature and the part is built wrong in a way the
sheet cannot be read to reveal. This is the failure mode design doc §7 gives as
the reason auto-dim emits no GD&T — "a wrong feature control frame is invisible
and gets built to".

## 3. The second finding: the views were not mutually aligned

Convention-free too, because it compares the views to each other rather than to
a standard. Y14.3 places the top view directly above the front view *because
they share a horizontal axis*: a feature's left-right position is the same in
both, so the reader's eye carries it up the sheet. `front`'s horizontal is world
−Z and `top`'s is world −X. They share nothing, and neither do `front` and
`right`, which have to share a vertical.

**No multi-view sheet can be laid out**, at any position, at any scale. Every
drawing shipped so far is single-view, which is why this has not come up. It
comes up now because an assembly drawing is multi-view by nature
(`docs/phase-d6-assembly-drawing-design.md`), and because
`drawings/starfighter_wing.kendraw` wants the planform and the chord-wise view
where the hinge bore projects as a circle and its position tolerance lives.

## 4. The fix

### 4a. The reflection — `_to_sheet`, and it needs no convention

One function, applied at the only two places 2D coordinates are born:

```python
def _to_sheet(x, y):
    return (x, -y)
```

`_project_point`, for face bboxes, NamedEdges and circle centres; and
`_sample_edge`, for the projected polylines. Applying it at one and not the other
would put the annotations and the outline they annotate on opposite sides of the
sheet, which is the same class of bug as the four projector construction sites.

Negating y turns `X × Y = look` into a frame whose `right × up = −look`, which is
the sheet frame. **No table, no per-view rule, and no answer needed about which
axis is the part's front** — handedness says the same thing for all seven
projections and for any `look_dir` a user passes.

`gp_Ax2`'s three-argument form is *not* the fix, which is worth saying because it
looks like it should be: it fixes the X direction and still gives
`X × Y = Direction`, so the handedness is unchanged. It is the fix for §3, not
for this.

**Measured blast radius.** One test in 5618 fails, and it is the one in this
note's own test file that asserts the reflection exists. Nothing else in the
suite depends on it. All three shipped sheets still render with no skipped
annotation, nothing off the sheet and nothing over the title block.

**The three shipped `.kendraw` files need their annotation positions moved**, and
that is the real cost. Each view mirrors vertically about its own centre, so
every anchor moves and the labels have to follow. Mirroring each `pos` about the
same axis restores the author's intent exactly — measured as the distance from
each label to the feature it points at:

| sheet | before | flip, positions untouched | flip, positions moved |
|---|---|---|---|
| `bracket` | 89.0, 151.1, 192.1 | 143.6, 181.6, 178.3 | **76.1**, 151.1, 192.1 |
| `bracket_gdt` | 118.8, 79.6, 29.2, 189.7, 137.8 | 118.8, 79.6, 130.8, 166.5, 137.8 | 118.8, 79.6, 29.2, 189.7, 137.8 |
| `coffee_mug` | 37.8 | 135.6 | 37.8 |

Every distance restored exactly except `bracket`'s first, which is 13 mm closer
than the author had it: its mirror image would have landed at y = 280 on a
279.4 mm sheet, so it sits at 262 instead.

**The sheets were then looked at**, which the first draft of this section said
nobody had done. Chromium is available in the seat's environment, so all three
were rasterised and read. Two things came of that:

- `coffee_mug` is the visible proof. Its `front` view had world Z on the
  horizontal, so the mug was drawn lying on its side; it now stands upright with
  the handle to the left, its bore and finger hole as hidden lines, and the
  66.040 handle-length dimension vertical beside it.
- A **separate, pre-existing defect** on `bracket_gdt`, the released sheet, which
  the frame work neither caused nor fixed: datums **A** and **B** both terminate
  at the same point in the middle of the plate, leaders crossing the view
  diagonally and crossing each other. `Boss1.bottom` is back-facing in a top
  view, so it resolves through the D5.3 NamedEdge fallback; its region spans the
  whole outline and `DatumFeatureSymbol` takes the centroid. Y14.5 wants the
  symbol on the feature's edge. A leader to the centre of a part points at
  nothing. Raised on PR #115, not owned yet.

### 4b. The alignment — `screen_right` and `VIEW_UP`

**Superseded for the live table, 2026-09-27.** This section records the
alignment that was measured and shipped on 2026-09-07 (the part's front
faces +Y). Named views now follow the FreeCAD / NX / Fusion Z-up
convention — the same frames rotated 180° about world Z. Read
`docs/drawings-view-convention.md` for the current table. The
measurements below are left as they were taken.

`gp_Ax2`'s three-argument form, given a screen-right of `d × u`. **This is the
half that is a convention**, and the convention is not invented here — it is
`PROJECTION_DIRECTIONS`' own note, "front (looking in −Y, from in front of the
part)", so the part's front faces **+Y** and `examples/bracket.kenforma`
confirms Z is up.

Two rows carry the whole thing. Looking along Z there is no +Z left to be up, so
the part's front takes over: from above it points **down** the page, because
Y14.3 puts the top view above the front view with the part's front edge nearest
it; from below, up the page. Getting those two backwards is exactly what makes a
top view mirror, and §5 records getting them backwards twice.

Measured through the real projector, after both halves:

| view | +X on the sheet | +Y | +Z |
|---|---|---|---|
| `front` | left | — | up |
| `top` | left | down | — |
| `bottom` | left | up | — |
| `right` | — | left | up |
| `left` | — | right | up |
| `back` | right | — | up |

`front` and `top` share their horizontal, `front` and `right` their vertical.
**A multi-view sheet can be laid out**, which unblocks
`drawings/starfighter_wing.kendraw` and D6's assembly view.

### 4c. One projector, merged separately in #112

The projector was constructed in **four** places: HLR,
`OrthographicView._resolve_edge_point`'s NamedEdge fallback, `_resolve_circle`,
and `SectionView`'s hatching. Two carried a comment saying they matched HLR's,
which was the intent and not something the code enforced. They agreed only
because all four called the same constructor with the same argument.

Measured on the spike that pinned the frame: it moved HLR's and left three
behind, putting a back-facing face's fallback region 90° from the same face's
polyline region and hatching a section view at a different angle to its own
outline. `_hidden_line.py:projector_for` is now the one place, with no behaviour
change.

**There were five, not four**, and the fifth was live for two days after this
was written: `annotation/detail_callout.py`, on the two-argument `gp_Ax2`. It is
not under `drawing/view/`, and neither was the guard test's scan — so
`test_nothing_builds_its_own_projector` reported clean throughout the frame
work it was written for. Measured on `bracket`'s first bolt hole at
(19.05, 19.05, 6.35), the callout circle landed **17.961 to 38.100 mm** from the
feature it points at, on a part 152.4 mm across: six of seven views before #387,
all seven after, because that PR moved `projector_for` and this site stayed.

Two things kept it invisible. The guard looked in one directory for a rule that
holds across the package. And the behavioural test that should have caught it — in
`TestDetailCalloutProjection`, then named for the front view alone — asserted
only that the result was "a finite point in the tens of mm range", with a
comment excusing the gap as OCC adding "an internal rotation". A 20 mm error
passes that comfortably. Both are fixed: the scan is `kenforma/drawing/**`, and
that test is replaced by
`TestDetailCalloutProjection::test_the_centre_lands_where_the_parent_view_puts_it`,
which asserts the callout's centre **equals** the parent view's own projection
of the same 3D point, in all seven projections. The lesson is the
one this note keeps arriving at: *near* is not an assertion.

## 5. What this note got wrong twice, and why it is recorded

**First version.** Claimed the `top` view was mirrored *left-to-right* and gave
a per-view table of the frames Y14.3 requires. Both needed an answer to "which
world axis is the part's front", and the table was written against the common
CAD convention (front at −Y) rather than this project's, which
`drawing/view/orthographic.py` states as the opposite. Four of six rows were
wrong.

**Second version.** Derived the target frames from the project's convention
instead of transcribing them, which fixed the four rows — and still rested on
that convention, and still named an axis. It also asserted that no pair of
principal views shares a screen axis, which is false: opposite views look at the
same plane from the other side and legitimately share one.

**A third, after the code was fixed.** The seat reported that `right` and `left`
were swapped in `PROJECTION_DIRECTIONS`, reading the old comment's phrase "X
right" as naming the *part's* right. **Withdrawn: the map was correct and the
comment's phrase was wrong.** The right view is the one the front view's
observer gets by walking to their own right, and that observer's right is world
−X — so `right` looking along +X is exactly right. Settled and written down once
in `docs/drawings-view-convention.md`.

**This version** claims only what handedness gives, which needs no convention at
all, and it is a stronger claim than either of the first two: not one view, all
seven. The
lesson, for whoever fixes this: **the question "is this view rotated or
reflected" is answerable and the question "is this axis the right one" is not,
until Andrew settles the front-face convention.** Answer the first and leave the
second alone.

## 6. What was checked, and what was not

**Checked, measured:** the handedness of all seven frames, read from `gp_Ax2`;
that the frames are orthonormal, so the defect is orientation and not
arithmetic; that a counter-clockwise triangle projects clockwise through the
real projector; that `front`/`top` and `front`/`right` share no axis; that
`bracket`'s top-view outline is not mirror-symmetric; which projection each
shipped drawing uses; that consolidating the four projector sites projects a
probe point identically to what each site built before.

**Not checked:** whether negating the projector's direction would have worked as
an alternative to `_to_sheet` — it is what HLR also uses to decide which edges
are hidden, so it risks swapping visible and hidden, and `_to_sheet` avoids the
question; whether `iso` needs a frame anyone would call correct, since it is not
a principal view (it gets the general rule and comes out unmirrored, which is
all that was asked of it).
