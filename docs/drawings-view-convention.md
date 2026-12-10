# The view convention, settled

**Settled by Andrew, 2026-09-27 (confirmed 15:05 CT).** One page, in
one place. This ruling supersedes the 2026-09-07 convention (front
faces +Y). The switch and why it is a 180° turn about Z are in
[The 2026-09-27 switch](#the-2026-09-27-switch) below.
**§"Which side each view shows" was added 2026-09-09** and is not a
convention: it is a measurement of a sign error under the convention
that was then in force.

## The convention

**Z is up. Front looks from −Y, +X right, +Z up**, the FreeCAD / NX /
Fusion convention. A part is still modelled with Z up —
`examples/bracket.kenforma` sketches in XY and extrudes its thickness in
Z. Named views look at that solid the way those systems do.

`PROJECTION_DIRECTIONS` in `kenforma/drawing/view/orthographic.py` is
the look table. Each vector points *from the viewer toward the part*.
Screen-right is `normalize(look × sheet-up)` and screen-up is
`normalize(screen-right × look)`. The numbers are pinned as literals in
`tests/test_drawing_named_view_convention.py`.

| view | eye | look | screen-right | screen-up |
|---|---|---|---|---|
| `front` | −Y | (0, +1, 0) | (+1, 0, 0) | (0, 0, +1) |
| `back` | +Y | (0, −1, 0) | (−1, 0, 0) | (0, 0, +1) |
| `right` | +X | (−1, 0, 0) | (0, +1, 0) | (0, 0, +1) |
| `left` | −X | (+1, 0, 0) | (0, −1, 0) | (0, 0, +1) |
| `top` | +Z | (0, 0, −1) | (+1, 0, 0) | (0, +1, 0) |
| `bottom` | −Z | (0, 0, +1) | (+1, 0, 0) | (0, −1, 0) |
| `iso` | (+1, −1, +1) | (−1, +1, −1)/√3 | (1, 1, 0)/√2 | (−1, 1, 2)/√6 |

`iso`'s stored look is the 4-d.p. rounding (−0.5774, +0.5774, −0.5774).

## Why `right` is at +X

The right-side view is the one **the front view's observer** would get
by walking to their own right. That observer stands at −Y looking along
+Y with Z up, so their right hand points along world **+X**. The part's
right side is therefore its +X side, seen from +X, looking along −X.

Equivalently: **for the front-view observer, +X is on their right.**

## What the screen frame is, given that

`screen_right(look)` in `_hidden_line.py` derives each view's horizontal
as `d × u` from the look direction and `VIEW_UP`. World up is +Z, except
looking along Z where there is no +Z to use and the part's front stands
in — pointing **down** the page from above, because Y14.3 puts the top
view above the front view with the part's front edge nearest it. The
part's front is now −Y, and top's screen-up is +Y, so −Y still points
down the page.

Measured through the real projector:

| view | +X on the sheet | +Y | +Z |
|---|---|---|---|
| `front` | right | — | up |
| `top` | right | up | — |
| `bottom` | right | down | — |
| `right` | — | right | up |
| `left` | — | left | up |
| `back` | left | — | up |

`front` and `top` share their horizontal; `front` and `right` share
their vertical. That is what makes a multi-view sheet possible, and
`tests/test_drawing_view_frame.py` asserts it.

A raw `look_dir=` keeps its world meaning. The ±Z screen fallback
uses the same up as the table (top +Y, bottom −Y), including a look
that is only nearly along Z.

The section camera always stands on the removed side.

## The 2026-09-27 switch

Andrew's ruling: named views follow the FreeCAD / NX / Fusion Z-up
convention before public release. The new table is the 2026-09-07 table
rotated 180° about world Z, `(x, y, z) → (−x, −y, z)`. Z stays up and
handedness is kept. Placement stays third-angle. Layout sizes taken
from bbox extents do not change under that turn.

The repository is pre-public, so there is no migration and no version
field on `.kendraw` files. The ten in-repo sheets were converted in
place: each view keeps its name, and every hand-placed annotation was
moved so it still attaches to the same physical feature. Example
geometry was not rotated.

`docs/drawing-view-frame-2026-09-07.md` §4b records the previous
alignment and is superseded for the live table. The two wrong guesses
below stay as history.

## Which side each view shows — measured 2026-09-09, and it was wrong

Everything above is about the *frame* a view is drawn in. This section
is about which half of the part a view draws **solid**, and until
2026-09-09 every one of the six principal views drew the wrong one.

`HLRAlgo_Projector` puts the eye on the **+ side** of its frame's main
direction. `projector_for` handed it `look_dir` — the direction the
camera *looks*, per `project_part`'s own signature and the table above —
which stands the camera behind the part and hides the near side. A boss
proud on +Z came out as a hidden line in the `top` view and a solid one
in `bottom`.

**Nothing on this page had to be decided to find that.** It is not a
convention question: whichever view is taken from the +Z side must show
what is proud on +Z, and `top` and `bottom` cannot both be looking down.
Six of six views inverted, all the same way, is a sign error and not a
table entered wrong — which is the difference between this and the two
guesses recorded below.

Measured on a plate carrying a boss proud on +Z, a blind pocket in +Y
and a blind pocket in +X, so each view has exactly one right answer:

These camera stations are the **2026-09-07** convention. The 2026-09-27
switch turned them 180° about Z. `top` and `bottom` did not move (their
look is along Z). `front` is now at −Y, `back` at +Y, `right` at +X,
`left` at −X, so a pocket proud on +Y is solid in `back` and dashed in
`front`. The sign-error finding itself — the near side was hidden — is
unchanged.

| view | camera at (2026-09-09) | shows then | before 2026-09-09 |
|---|---|---|---|
| `top` | +Z | boss on +Z, solid | dashed |
| `bottom` | −Z | boss on +Z, dashed | solid |
| `front` | +Y | pocket in +Y, solid | dashed |
| `back` | −Y | pocket in +Y, dashed | solid |
| `left` | +X | pocket in +X, solid | dashed |
| `right` | −X | pocket in +X, dashed | solid |

**Pinned by `tests/test_drawing_view_side.py`**, class
`TestEachViewShowsItsOwnSide`. The one assertion in it that needs no
convention at all is
`test_top_and_bottom_disagree_about_the_boss`.

*(The mug row said "a hole you can see straight through" until
2026-09-09. Corrected, because it is not one: the finger hole is cut
only through the +Y half of the handle — `cut_extrude(symmetric=True)`
is a no-op in the OCC evaluator, measured in
`kenforma/drawing/view/_section_cut.py`. What #387 changed on that sheet
is unaffected — a blind hole's near rim faces the camera and is solid
for the same reason — but the sentence gave a reason that is false of
the part, which is the kind of claim this page exists to stop.)*

The fix is one sign in `projector_for`: the frame's main direction is
`−look_dir`. That is the *same* handedness error
`docs/drawing-view-frame-2026-09-07.md` §1 found in the 2D picture,
where it was corrected one layer downstream by negating y in
`_to_sheet`. Keep the two distinct: §1's finding and its measured blast
radius on annotation positions stand exactly as written, and the picture
it fixed has not moved — `tests/test_drawing_view_frame.py` pins the
frame and did not change. What §1 could not reach is visibility, which
OCC decides before any 2D coordinate exists. With the frame now built
about `−look`, `_to_sheet` is the identity.

### Which sheets moved

Measured by rendering every shipped sheet in all four backends before
and after. **`bracket` does not move by one pixel** — an orthographic
view of a part symmetric about its own view plane is identical either
way, which is why this survived so long: every sheet shipped before
2026-09 was `bracket`, `bracket_gdt`, or a single view of the mug.

| sheet | change |
|---|---|
| `bracket` | none, any backend |
| `bracket_gdt` | the four hole runs in the `front` view only |
| `coffee_mug` | the finger hole in the handle is now **solid** — it was dashed, which claimed you could not see a rim that faces the camera |
| `gusset_weldment` | in the `right` view the gusset is now dashed: it stands behind the web, which is nearer the camera |
| `sae_manifold` | hidden-line runs in `front` and `right` |
| `starfighter_wing` | loudest. In `top` the hinge boss goes to hidden lines and the panel's taper break becomes solid; in `front` the hidden half of the bore swaps ends |

## The two wrong guesses, recorded

Neither is a live problem. They are here because the same mistake twice
is a sign the convention was not written down, and this page is the fix
for that. **Guess 1's conclusion was the ruling until 2026-09-27.**
Andrew then adopted the FreeCAD / NX / Fusion front (eye at −Y). The
record of the guess stays; the live table is the one at the top of
this page.

1. **"The common CAD convention."** Most CAD systems put the front face
   at −Y. From 2026-09-07 until 2026-09-27 this project did not, and
   `orthographic.py` said so — but a per-view table of target frames
   was written against the other convention anyway, and four of its six
   rows came out wrong. Caught before it reached behaviour, in PR #112.
   The 2026-09-27 ruling is that adoption, done as one named-view
   switch with the sheets converted in place, not as a silent re-read
   of this guess.

2. **"`right` and `left` are swapped."** The drawings seat read the old
   comment's phrase "X right" as naming the *part's* right, derived that
   `right` should therefore be at +X looking along −X, and reported the
   map as inconsistent with its own comment. The map was right; the
   comment's phrase was wrong. Withdrawn — see
   `docs/drawing-view-frame-2026-09-07.md` §5 and PR #115's thread.

The lesson both times: **which axis is the part's front, and whose right
"right" means, are conventions rather than derivations.** Read them from
here. Do not re-derive them from a comment, and do not assume the
industry default.
