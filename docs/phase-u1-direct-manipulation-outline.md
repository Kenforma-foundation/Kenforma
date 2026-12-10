# Phase U1 — Direct manipulation: outline

Status: outline only, nothing implemented. Sizes are rough.
Author: seat 5 (UI), 2026-09-07, at Andrew's request.

## The principle

**The viewport is an editor for the file, never a second model.**

Every gesture ends as a diff in the `.kenforma` or `.kendraw` text. There
is no in-memory edit that the file later catches up with, no "unsaved
viewport state", and no round-trip that could disagree. A gesture that
cannot be expressed as a text edit is refused with a message saying why,
rather than half-applied. Undo is git and the editor's own undo, because
the file is the only thing that changed.

That constraint is what makes this Kenforma rather than another CAD, and
it is also what makes each item below finite: the design question is
always *what text does this gesture write*, and the failure question is
always *when can we not write it*.

---

## 1. Pick two faces, get a mate — the one Andrew wants most

Typing identifiers is hardest exactly here: a mate names geometry on two
different instances, and neither name is visible while you type it.

**Gesture.** In the assembly view, click a face on instance A, click a
face on instance B, choose the kind from a small palette (coincident,
concentric, aligned, distance, angle). A live preview shows the solved
position before anything is written; accept writes the call.

**Emits**, in the shipped API's spelling:

```python
STACK_GAP = 0.0 * inch          # ← named constant, top of file

assembly.mate_coincident(
    plate_bottom.face('+Z'),
    plate_top.face('-Z'),
    name='plate_interface',
)
```

Distance and angle mates take their parameter as a named constant at the
top of the file, never a literal at the call site — so the next edit is a
number in one place, which is the whole point of the text being source.

**Two gaps make this bigger than it looks.** Both are other seats':

- **Picking resolves to an instance, not a face.** `partSelected` emits
  an instance *name*, from an instance-index colour buffer
  (`ui/gl/viewport.py`). Face-level picking needs a second ID channel or
  a separate pass — GPU seat, and it is the long pole.
- **`PartInstance.face()` does not take a named face.** It takes a
  canonical direction (`'+Z'`) or an explicit normal and point. Mating to
  `Boss1.bottom` needs something that turns a `NamedFace` into a normal
  and a point in local coordinates. `drawing/binding/expected.py`'s
  `expected_attrs` already predicts exactly that from the feature tree,
  without OCC — kernel seat, and worth reusing rather than rewriting.

**Refuses.** A picked face with no name: say which feature to name and
how (`part.rename_face('Boss1.bottom', 'seat')`), rather than emitting a
positional reference that will not survive a rebuild. Two faces on the
same instance. A pick that lands on a face whose status is not ACTIVE.

**Builds on.** The assembly view and its right-click menu, the named-face
panel, the mate solver's `assembly_solve_result` for the preview, the
editor's insert-at-cursor path.

**Questions for Andrew.** Where does the mate text go — end of the file,
or beside the other mates? Does the palette offer all six kinds or the
three that are used? Should the preview solve the whole assembly (slow,
honest) or just the two instances (fast, occasionally wrong)?

**Size.** Large. The UI is a week; the two upstream gaps are each
comparable and neither is mine.

---

## 2. Click a face or edge, get its identifier

**Shipped 2026-09-08**, except the row→3D highlight —
`kenforma/ui/face_inspect.py`, with the click handled in
`KenformaMainWindow._report_face_identifier` and the panel's half in
`NamedFacePanel.select_identifier` / `insert_identifier`.

**Gesture.** Click a face in the viewport with mate mode off. The
identifier is named in the status bar and its row is selected in the
Named faces panel.

**Emits.** `'Boss1.top'` as text — but **not from the click.** A click
reports; it writes nothing, to no clipboard and no cursor. The panel's
own **Copy face id** and **Insert at cursor** are how the identifier is
taken.

That is the answer to this section's open question, "insert at cursor or
copy — or both, on different clicks?": *neither, on the click*. A stray
click while rotating the view must not be able to clobber a clipboard or
an edit position, and the panel is one keystroke away.
**Answered 2026-09-09: no.** A click reports and nothing else; Copy and
Insert stay on the panel. So the paragraph above is the shipped
behaviour rather than a proposal, and the reason it gives — a stray
click while rotating must not be able to clobber a clipboard or an edit
position — is the decision.

**Refuses.** An unnamed face, with item 1's `rename_face` instruction —
one function, `picking.as_face_pick`, now produces it for both, since
two ideas of what a pick is are exactly what cost this feature a day at
item 1. A face the run on screen does not have. A click that missed the
model says *nothing*, rather than an error per frame of rotation.

**Reports rather than refuses** a face whose status is not ACTIVE, unlike
item 1. A mate to a removed face would be wrong; being told the face you
just clicked is REMOVED is the most useful thing an inspector can say,
and refusing it withholds the one fact the user is missing.

**The assembly case is the one that needed work.** The Named faces panel
is cleared on an assembly result — an assembly has no single `Part` whose
registry it could list — so it was empty exactly where face picking
lives, and "picking in 3D selects the row" would have selected a row in
an empty list. A click names its instance, so the panel is pointed at
that instance's part first.

**Row→3D shipped 2026-09-08**, once the GPU seat's
`set_highlight_face` landed (#230). Selecting a row lights that face up
in the viewport, and a mate pick does the same for the face it just
resolved. **One face at a time**: `set_highlight_face` selects the
instance before it sets the face and selecting one clears any highlight,
so a second pick necessarily drops the first — the latest is kept, being
the one just aimed at.

**A part run works too, from 2026-09-08**, once #250 made `None` an
instance index meaning "one body, no instance table". It shipped an
assembly-only day earlier because the widget had no way to place a face
without an instance to place it against. Which of the two runs is on
screen is the *only* difference, and it lives in one method
(`KenformaMainWindow._highlight_index`): an assembly converts the pick's
instance name to a position in its own list, a part run has no name to
convert and answers `None`. The Named faces panel is the case this was
always about — it is filled from a part run and cleared by an assembly
one — so this is where a row→3D actually gets used.

**Size.** Medium, as estimated. The picking work it was to share with
item 1 had already landed, so what remained was the reporting rule and
the panel.

---

## 3. Drag a dimension, change the parameter

**Shipped 2026-09-08, both halves** — the drawing sheet in
`kenforma/ui/dimension_drag.py` (**Edit sheet** mode, beside the
dragged view), and the sketch preview in
`kenforma/ui/sketch_dimension.py` (**Drag dimension** on the viewport's
wheel menu). What landed is below the outline; the outline is left as
written above it.

**Gesture.** Drag a dimension on the sketch preview or the drawing
preview; the source constant that produced it changes.

**Emits.** An edit to one assignment: `WIDTH = 6.0 * inch` → `6.25`.

**Refuses.** Anything without a single obvious parameter. The rule:
the value must trace to exactly one *named constant* at module scope. A
literal at the call site, an expression (`WIDTH / 2`), or two constants
combined — refuse, and say which of them it could not choose between.
Guessing here silently rewrites the author's intent.

**Builds on.** The runner's `RunResult`, the sketch preview, the drawing
preview's render pipeline.

**Questions.** Snap increments? Does a drag commit on release, or live
with F5 debounce?

**Size.** Medium — the tracing rule is the work, not the drag.

---

**Gesture, as it landed.** Drag a dimension *along itself* on the
drawing preview, with **Edit sheet** on. Across it does nothing: moving
the label is a different gesture. The drag commits on release, like item
6's, and the ghost is the dimension's own line rather than a box —
what changes is a length, and a rectangle would say it changes a region.
A press picks the dimension before the view it lies across, because a
dimension is the tighter aim and trying the view first would make every
dimension drawn over its own geometry unreachable.

**The rule, read backwards.** Item 6 writes a position *out* to a named
constant. Item 3 reads one *back in*: a dimension's value is not written
in the source at all — it is measured off geometry the source produced —
so the question is which constant it came from. Every
`<number> * <length unit>` in the part is evaluated to millimetres and
compared against what the dimension prints. **Exactly one match is the
parameter.** None means the value is computed rather than stated — a
span between two holes, an inset off an edge — and two is a coincidence
this must not resolve by guessing, so it names every line it could not
choose between. A module-scope call-site literal is **promoted** into a
named constant on the first drag, exactly as a view's `pos` is; a
literal inside a sketch body is refused with the lift to make first.
Units are the author's: a part written in inches is rewritten in inches,
and `u.inch` stays `u.inch`.

**The part is not the file in the editor.** A dimension lives in the
`.kendraw`; the number it prints is a property of the part, which is
another file. So the window traces through `Drawing.part_refs` to that
file and applies the rule to it — and then does one of two things.

When the part *is* the open file, the buffer is rewritten and the file
re-run, exactly as a dragged view is: the author is looking at the text
that changes, so nothing is asked.

When it is not — the normal case for a `.kendraw` — **the drag writes
that file, after the author confirms it.** Andrew's decision of
2026-09-09; the question was open at #270, which shipped this half as
show-only, because a drag on one document silently rewriting a second
one is not something a seat decides on its own. The confirmation is the
whole of the safeguard, so it says the three things needed to answer
it — which file, which line, what the line becomes — and its default
button is No: a mis-grab that rewrote a part would be found later, by
its consequences.

The hash pin looks after itself. The `.kendraw` records the part's
SHA-256 and writing the part invalidates it, but `load_part` rewrites
the pin on the next run and warns while it does — the mechanism the
drawings seat built for exactly this — and the re-run that redraws the
sheet is that run.

**Two numbers.** `MATCH_TOLERANCE_MM = 1e-4` is how close a literal has
to be to the printed value to be called the same number — exact
equality refuses `6.0 * inch` against its own 152.39999999999998 mm.
`VALUE_RESOLUTION_MM = 0.01` is what the drag is rounded to before it is
converted back into the author's unit, so a mouse that landed on
158.7503 mm writes `6.25` rather than the mouse's own noise.

**The sketch half has no such question, and closes it.** A sketch
belongs to the part **in the editor**, so the constant it traces to is
in the buffer the author is looking at and the edit lands where a
dragged view's does. `sketch_dimension.dimension_boxes` produces the
same `DimensionBox` the sheet half does — so `dimension_at` and
`resized_to` are shared rather than written twice — and the drop goes
through the same `apply_resize`. Three coordinate spaces meet in the
sketch preview (SI metres in the sketch, millimetres in a dimension,
pixels on screen); the conversions are one constant each, and the grab
pad is quoted in **pixels**, because a dimension is aimed at with a
pointer and what matters is how close it *looks*.

**Which sketch constraints are dimensions:** `length` and `radius`, and
that is a list rather than "anything with a value". `distance` and
`angle` are excluded because of a defect, not a preference —
`ConstraintExpr.__eq__` replaces `rhs` with the value, so
`sk.distance(a, b) == 5 * inch` loses the second entity. There is then
nothing to draw the dimension between, and nothing for the solver
either: `ConstraintBuilder._distance` needs `rhs` to be a `SketchPoint`
*and* `value` to be set, and the operation that sets one clears the
other, so a dimensioned distance constraint **can never produce an
equation**. `_angle`'s two-line branch is unreachable the same way and
silently degrades to "angle from +X". Both are the kernel seat's and are
reported; `tests/test_ui_sketch_dimension.py` pins them from this side
so a fix is visible rather than silent.

**Size.** Medium, as estimated, and the tracing rule was indeed the
work: 57 of the tests are on the two rules and on what a drag measures,
none of them needing a display.

---

## 4. Draw a sketch on a plane

**Gesture.** Choose a plane, draw; lines, circles and arcs appear as
calls with named points, snapping to existing geometry and named faces.

**Emits.** `sk.line(A, B)`, `sk.circle(C, R)` inside a
`@part.sketch(...)` block, with points named `A`, `B`, … and dimensions
as constants.

**Refuses.** Drawing on a face that has no name (no plane to anchor to);
self-intersecting profiles the solver will reject anyway.

**Builds on.** The sketch overlay's projection maths, `Sketch`'s API.

**Questions.** Do we emit constraints too, or geometry only and let the
author constrain? Auto-name points, or prompt?

**Size.** Large, and the least urgent — this is where typing is already
tolerable.

**Trim / extend / split, shipped as a narrow overlay trio.** View ▸
Sketch on Plane ▸ Trim Line / Extend Line / Split Line. A click on
a sketch **line** rewrites that `sk.line` (and mints a point at
the meeting when one is not already there). Trim removes the
clicked dangling end back to a finite crossing with another line;
extend grows the clicked end to the nearest supporting-line
intersection; split breaks one `sk.line` into two that share a
minted or reused point, at the nearest finite crossing in the
span between the first and last crossing. Circles, arcs, ellipses
and splines are not cutters. A shared corner is connectivity, not
a cut, and a shared endpoint is not rewritten in place.

---

## 5. A feature gizmo

**Gesture.** Drag an extrude depth or a cut position in 3D.

**Emits.** The same single-named-constant edit as item 3, so it inherits
that rule and its refusals exactly.

**Builds on.** Item 3's tracing, the feature tree's selection.

**Size.** Small *after* item 3; meaningless before it.

---

**Shipped 2026-09-08** — `kenforma/ui/feature_drag.py`, with the gesture
in a **Drag depth** mode on the viewport's wheel menu.

**Gesture, as it landed.** Select a feature in the tree, turn the mode
on, and drag up and down on the 3D view. Up is longer. Orbiting is off
while the mode is on — a mode rather than a modifier, because a chord
that rewrites a file is a chord somebody discovers by accident. The
entry is offered on a part run only: an assembly has no feature tree, so
that direction could never become live, and a direction that is always
dead teaches the hand nothing.

**The rule, reached by name.** Item 3 inherits the writing —
`dimension_drag.rewrite_length` is literally the shared half — and item 5
finds the literal a stronger way. A dragged *dimension* has only a number
to go on and has to search the part for a length that equals it, refusing
when two do. A dragged *feature names its own parameter*:
`Boss1`'s depth is whatever `part.extrude(..., depth=THICK, name='Boss1')`
was handed, so there is nothing to search and nothing to disambiguate —
a second constant that happens to be equal is simply not this one. What
is left is the shape of the parameter: a name is rewritten where it
stands, a call-site literal is promoted, and `THICK / 2` is refused with
the expression quoted back. `HOLE_SPACING` in the shipped bracket is a
real example of the last — it is derived from `WIDTH`, `HOLE_EDGE` and
`N_HOLES`, and the refusal says to give the pattern its own constant.

**`LENGTH_PARAMETER` is the whole list of what can be dragged**:
`extrude` and `cut_extrude` (depth), `fillet` (radius), `chamfer`
(distance), `pattern_linear` (spacing). A `revolve` takes an angle, a
`sweep` takes a path, a boolean takes two solids; none of them has a
single length a drag could mean. Adding a kind is one line, and the test
that lists the excluded ones is the reminder to think about it.

**Two things this side of the gesture owns.** The drag is measured in
**pixels** and converted with the camera —
`2 · distance · tan(fov/2) / height`, the standard perspective
conversion, in the plane the camera is looking at, which is where the
part is because the camera was fitted to it. That reads `_camera` off
the GL widget, and **that attribute is private to `ui/gl/`**: it is read
in one place, `KenformaViewport.mm_per_pixel`, and a view that cannot
answer refuses rather than inventing a scale, because the number it
would invent goes straight into somebody's source. And the drag reaches
this seat's code through the **event filter** the right-click ring
already uses, so `ui/gl/viewport.py` needed no change at all.

**The delta is added to what the run built**, not to what the source
says: the file says `THICK` and the run says 6.35 mm, and it is the run
the user is looking at. A parameter that is a bare float with no unit is
refused — guessing millimetres is how a part grows by 25.4×.

**Where item 3's open question does not arise.** A part run has the part
**in the editor**, so this edits the buffer and re-runs, with no second
file involved.

**Size.** Small after item 3, as estimated.

---

## 6. Drag a view on a drawing sheet

**Shipped 2026-09-08** — `kenforma/ui/view_drag.py`, with the gesture in
`DrawingPreviewPanel`'s **Move views** toggle. What actually landed is
below the outline; the outline is left as written above it.

**Gesture.** Drag a view on the drawing preview; its position is
rewritten in the `.kendraw`.

**Emits.** The view's `pos=` argument, in sheet mm — *the keyword is
`pos`, not `position`; this outline had it wrong and the API never did
(`kenforma/drawing/_abc.py`)* — **as a named constant at module scope**,
not as a literal at the call site:

```python
TOP_POS = (216.0, 180.0)        # ← written here, edited here after

top = d.view(OrthographicView(part=part, projection='top', pos=TOP_POS))
```

That is item 3's rule and item 1's, applied here: the number the author
edits next lives in one named place. It also means the **first** drag on
any of the four shipped `.kendraw` files promotes their call-site
literal — one line of the author's own text moves — and every drag after
it changes one number. The status bar says so when it promotes.

**Refuses.** A view whose position is computed rather than literal
(`(MARGIN + 40, 180)`, `centre_of(sheet)`); a name assigned more than
once, or assigned something that is not a pair of numbers; a view with
no `pos=` at all, with the exact two lines to paste; and — the one that
matters most in practice — **a sheet whose views the file does not make
one by one**. `standard_layout('three_view')` makes three views out of
one call, so no view on screen can be matched to a call in the text; the
count of module-scope `d.view(...)` calls against the count of views on
the sheet is the check.

**Builds on.** The drawing preview pane, and `RunResult.drawing`, which
now rides on `DrawingRenderResult` so the panel can ask where the views
are without executing anything.

**This answers the question `docs/phase-d2-drawings-design.md` left
open** — "when the GUI lets the user drag a view, does the new position
get rewritten back into the `.kendraw` source?" — **yes, as a named
constant.** That doc's own open-questions list is the drawings seat's
and has not been edited here.

**Size.** Small, as estimated, and it stayed small. The Qt half is a
press, a ghost rectangle and a release; everything that can be wrong is
in the pure module and tested on the cloud tier.

---

## Sequencing

Items 1 and 2 share the face-picking gap and should be scoped together.
Item 6 is independent and could ship first as a proof of the principle.
Items 3 and 5 share a rule; 4 is last.

*(As it went: 6, then 2, then 1, then 3 — and 3 before 5, as written.
Only item 4 is unstarted.)*

---

## Mate triad first slice — one distance handle

Shipped after U2. **Not item 1 again, and not a FreeCAD timeline.**
Pick-to-mate already writes a new call. This slice **updates** an
existing ``mate_distance`` by dragging, through the same editor
write path the feature gizmo uses (``setText`` → QScintilla undo →
re-run).

**Gesture.** In an assembly run, click a distance mate in the assembly
list (or have exactly one), turn **Drag mate** on from empty-space
right-click, drag up and down on the 3D view. Up increases the signed
gap. Orbiting is off while the mode is on.

**Emits.** An edit to one assignment in the **open assembly file**:
``GAP = 0.25 * inch`` → ``0.5``, or a call-site literal promoted
into a named constant. ``rewrite_length`` is shared with items 3 and
5. Signed values including zero are legal (flush). A name assigned
in another file is refused — current-document write-back only; no
Andrew gate for a second file.

**Refuses.** Computed expressions, a mate made in a loop, two calls
with the same name, a kind that is not OFFSET. Coincident / concentric
/ angle / a 3-axis triad are later.

**Undo.** Editor stack, not ``Part._undo_stack`` and not
``ChromeUndoStack``. Selecting a mate row is chrome without a history
push, same as clicking a feature-tree row. The ring stays six
directions; the new row is menu-only.

**Out of scope, on purpose.** DualBrep / CADFS. Decision 9 booleans.
Cross-file write-back. A mate history / timeline UI.

---

# U1 item 1 — the two interfaces the other seats build to

Added 2026-09-07, after Andrew's answers. **Andrew's decisions:** the
mate text goes beside the existing mates, not at the end of the file;
the palette offers all six kinds; the preview solves the whole assembly,
with a busy indicator.

This section fixes the two shapes the UI needs so the GPU and kernel
seats can build to them before the UI exists. Both are proposals from
the consumer's side — say so if either is wrong for the producer.

## A. Picking: what the viewport emits

`kenforma/ui/picking.py` (this seat, no Qt import, so it is testable on
the cloud tier) will define the payloads. The GL widget imports them and
adds one signal beside `partSelected`:

```python
faceSelected = pyqtSignal(object)     # FacePick | SurfacePick | None
```

`None` means the click missed. Two payloads, because which one the GPU
seat can produce cheaply is their call:

```python
@dataclass(frozen=True)
class FacePick:                 # preferred: the widget knows the name
    instance_name: str          # matches PartInstance.name
    face_identifier: str        # 'Boss1.bottom', a NamedFace identifier

@dataclass(frozen=True)
class SurfacePick:              # acceptable: the widget knows geometry
    instance_name: str
    point_world:  tuple         # SI metres
    normal_world: tuple         # unit
```

**If `SurfacePick` is cheaper, send that.** The UI can resolve it to a
named face through interface B by nearest match, and it must anyway: a
`FacePick` still has to be checked against the part, since a face
identifier the UI cannot resolve is a refusal either way. The resolution
rule, stated so it is not invented twice: nearest face whose plane
contains the point within 0.1 mm and whose normal agrees within 5°; two
candidates inside that window is a refusal, not a coin toss.

*(Verified 2026-09-08: 0.1 mm is what both resolvers use and no longer
disagrees with anything. `kenforma/gpu/face_pick.py` shipped at 0.2 mm
in PR #120's first commit and its next commit in the same PR —
"Conform face picking to the UI seat's published interface A" — took
this number instead, citing this paragraph. `PLANE_TOLERANCE_M` in
`kenforma/ui/picking.py` and `DEFAULT_TOLERANCE_M` there are both
1.0e-4 m. The lead's ruling that the doc should say what the code says
is therefore satisfied by leaving this line alone; the 0.2 mm in the
seat 5 handoff note predates PR #120 landing.)*

`partSelected` stays as it is. Nothing existing changes shape.

## B. Kernel: a NamedFace's frame

```python
def named_face_frame(part: Part, identifier: str) -> Optional[FaceFrame]

@dataclass(frozen=True)
class FaceFrame:
    kind:   str              # 'plane' | 'cylinder'
    normal: tuple            # unit, local coords; plane only
    point:  tuple            # SI METRES, local coords
    axis:   Optional[tuple]  # unit; cylinder only
    radius: Optional[float]  # SI metres; cylinder only
```

`None` when the face cannot be predicted or does not exist, so the UI
can say *why* it refuses rather than "no".

**Units are the trap here.** `expected_attrs` returns millimetres
(`radius_si * 1000.0`, `_profile_center_mm`), while `FaceRef.point_local`
is documented as SI metres. A helper that forwards the dict unchanged
produces a mate wrong by 1000×, and a mate wrong by 1000× still solves —
it just puts the part somewhere absurd. `FaceFrame` is metres; the
conversion belongs in the helper, once.

Then the two overloads the mate calls need:

```python
instance.face('Boss1.bottom')      # -> FaceRef, for coincident/distance/offset
instance.axis('Hole1.wall')        # -> AxisRef, for aligned/concentric
```

**Name collision rule:** the six canonical names (`'+X'`…`'-Z'`) keep
their present meaning and are checked first; anything else is looked up
as a named face; neither is an error that names both possibilities. A
cylindrical face given to `face()`, or a planar one given to `axis()`,
is an error rather than a guess.

## C. What the UI does with no picker yet

The state machine, palette, emission and refusals are built against a
stub picker that emits the payloads above, so all of it is testable
offscreen before either interface lands. The stub is test-only; there is
no production path that fabricates a pick.
