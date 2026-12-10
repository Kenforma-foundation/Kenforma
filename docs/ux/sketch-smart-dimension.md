# Smart Dimension: interaction spec (Sketch Parity S2)

Owner: Kenforma UX. Status: v2, 2026-09-26. Decisions D1 to D4 were ruled by Kenforma Lead (section 12), and the S2a/S2b/S2c slicing is approved.
Proposed path: `docs/ux/sketch-smart-dimension.md`.
Audience: the Kenforma UI seat (seat 5), Kernel (seat 1), Planner, Lead.

This spec covers one tool. It infers the dimension kind from what you pick and where you put the cursor, draws the result live, takes a value on screen, re-solves as you type, and writes exactly one `sk.constrain(...)` line when you press Enter. It is written against `main` as of today. The code it builds on is `kenforma/ui/sketch_constraint.py`, `sketch_dimension.py`, `dimension_drag.py`, `sketch_overlay.py`, `kenforma/sketch/_sketch.py`, and `kenforma/solver/constraints.py` and `solver.py`.

---

## 0. What main can and cannot do today (read this first)

The tool needs things the kernel does not have yet. Each item below blocks part of S2 and is listed again in section 11 with a proposed owner.

| Need | Today on main | Gap |
|---|---|---|
| Line length | `sk.length(L) == v`. Solved, and drawn by `sketch_dimension.dimension_boxes`. | Nothing. |
| Point-to-point distance | `sk.distance(P, Q) == v`. Solved (`_distance`) for **point–point only**. It is not drawn: `DIMENSIONED_KINDS` is `('length', 'radius')`. | UI must draw it. |
| Point-to-line distance, and distance between parallel lines | No residual. `_distance` returns `[]` unless both sides are points, so the solver would silently report "no residuals". | **K1**: a point–line distance residual. |
| Horizontal or vertical distance | No factory. | **K2**: an axis-projected distance, e.g. `sk.distance(P, Q, along='x')`. |
| Angle between two lines | `sk.angle(L1, L2) == v`. Solved, signed from L1 to L2. It is not drawn. | UI must draw the arc. |
| Angle of a line from the sketch X axis | `sk.angle(L) == v`. Solved. | UI only. |
| Radius | `sk.radius(C) == v`. Solved and drawn. | Nothing. |
| Diameter | No kind. | **K3**: `sk.diameter(C) == v` (residual `r − v/2`), so the file says what the user typed. |
| Reference (driven) dimension | No concept. Every dimension drives. | **K4**: a non-driving measured form, e.g. `sk.reference(sk.length(L1))`. |
| Where the label sits | Sketch dimensions have no stored position. They are auto-stacked (`LABEL_OFFSET_MM`). | **K5**: an optional placement keyword (decision D1). |
| Which constraints are redundant | `entity_dof` findings split `redundant` from `conflicting` (9d). `_redundant_row_indices` stays private. | **K6**: a public call that returns the redundant extra constraint(s) for the §7.2 redundant-extra chip. A contradiction is not named. The §7.1 over-define default runs on the diagnose rank check, not K6. Per-constraint highlight of a conflict is **K6b** (post-release). |

The pick rules in section 2 mark each row that depends on K1–K3. The UI seat can ship the rows that need nothing first: length, point–point aligned distance, two-line angle, line-to-axis angle, and radius.

---

## 1. Principles

1. **One tool, no kind menu.** The selection says what is measured. The cursor position picks the variant (aligned, horizontal or vertical, the angle quadrant, the side the label sits on). This is how the SolidWorks Smart Dimension tool and NX Rapid Dimension work, and it is the bar.
2. **Feedforward before every click.** The preview and a cursor badge always show what a click will produce *before* you click (Vermeulen et al., "Crossing the Bridge over Norman's Gulf of Execution: Revealing Feedforward's True Identity", CHI 2013). No click should surprise.
3. **The file is the model.** The viewport edits the file. Placing a dimension writes one line, and one Ctrl+Z removes it. Previews and live re-solves are in memory and are never written until Enter.
4. **No modal dialogs.** The value box sits on the canvas. `DimensionDialog` (the PMI Declare-dimension form) is not reused here.
5. **Never by colour alone.** Every state that uses colour (reference, over-defined, pending) also has a shape or text cue: parentheses, a badge, or a dashed stroke (WCAG 2.2 SC 1.4.1, Use of Color).
6. **Screen-space targets.** Hit radii are in pixels, not model millimetres, so picking feels the same at every zoom (Fitts's law: effective target width is what the pointer sees). Today's `HIT_M = 0.003` (3 mm in the model) should become pixel radii for this tool.

---

## 2. Pick rules and precedence

### 2.1 What can be picked

Points (endpoints, centres, standalone points, the sketch origin), lines (including construction lines), circles, arcs, and the two sketch axes drawn by `_draw_active_frame`.

Ellipses, splines (`curve_points`), polylines, and equation curves are **not pickable** by this tool in S2. They have no solver columns (see `_parameter_names`). On hover they show the no-go cursor, and a tooltip says "Can't dimension a spline yet". They never highlight.

### 2.2 Hover precedence (what lights up under the cursor)

1. A **point** within 8 px wins over any curve. Endpoints and centres are what people aim at. Both SW and NX give vertices priority over the curves they sit on.
2. Otherwise, the nearest **curve** within 5 px.
3. On a tie within 1 px, the order is point, then line, then arc, then circle, then axis. This matches the existing `_type_rank` idea.
4. The hovered entity takes the hover highlight (the overlay's `selected` peach at 60% alpha, 1 px thicker). A committed pick uses full peach.

A circle's or arc's **centre** is pickable as a point only while the circle or arc is hovered or already picked. Otherwise the centres of a dense bolt circle would crowd out the curves.

### 2.3 The pick table

"Default" is what you get with the cursor in a neutral spot. "Cursor variants" is how moving the cursor changes it. "Writes" is the line that goes into the sketch body.

| Picks | Default | Cursor variants | Writes | Needs |
|---|---|---|---|---|
| 1 line | Length, aligned | Move the cursor past either end, outside the band perpendicular to the line: horizontal or vertical projection. A line that is already horizontal or vertical offers aligned only. | `sk.length(L1) == v`. The projected variants write `sk.distance(L1.start, L1.end, along='x') == v`. | Projected variants need K2 |
| 1 circle | **Diameter** | None | `sk.diameter(C1) == v` | K3 (until then, radius with a note) |
| 1 arc | **Radius** | None | `sk.radius(A1) == v` | none |
| 2 points | Aligned distance | Horizontal or vertical by cursor quadrant, as SW does | `sk.distance(P1, P2) == v`, or `along='x'` / `'y'` | K2 for H and V |
| Point + line | Perpendicular distance | None | `sk.distance(P1, L1) == v` | **K1** |
| Line + line, parallel within 0.5° | Distance between them | None | `sk.distance(L2.start, L1) == v` | **K1** |
| Line + line, not parallel | **Angle** | Four quadrants by cursor, see 3.3 | `sk.angle(L1, L2) == v` | none |
| Line + sketch X or Y axis | Angle from that axis | Quadrant by cursor | `sk.angle(L1) == v`, from +X. The Y axis is written as `90° − v` by the emitter. | none |
| Circle or arc + point | Centre-to-point distance | H and V as for 2 points | `sk.distance(C1.center, P1) == v` | K2 for H and V |
| Circle or arc + line | Centre-to-line distance | None | `sk.distance(C1.center, L1) == v` | **K1** |
| 2 circles or arcs | Centre-to-centre distance | H and V as for 2 points | `sk.distance(C1.center, C2.center) == v` | K2 for H and V |

Refused pairs name their reason at the cursor and write nothing. Examples:

- A point and the line it is an endpoint of: "That point is on the line. Pick another point, or click the line alone for its length."
- The same entity twice: the second click is ignored.
- Two coincident points: "Those points are in the same place."

**Deferred, with keys reserved:**

- Shift while picking circles gives the minimum or maximum (tangent) distance. This is SW's convention.
- Arc length (arc plus both endpoints, as in SW).
- Three-point angle (vertex first).
- Ellipse axes.

### 2.4 How the picks sequence works

- **Pre-selection counts.** If one or two valid entities are already selected when the tool starts, they become the picks and the preview appears immediately.
- **After one pick that already makes a dimension** (a line, circle, or arc), the preview follows the cursor. A click on another hovered entity that forms a valid pair **adds it** as the second pick. For example, line then point gives the point–line distance. A click on empty canvas, or on geometry that cannot pair, **places** the dimension. This is SW's behaviour, and it is why the hover highlight has to be unambiguous.
- **After a point**, which cannot make a dimension alone, nothing previews until the second pick.
- **After two picks**, the next click always places, even over geometry.
- **Right-click during placement locks** the current variant and orientation, so you can move the label anywhere without it flipping from aligned to horizontal. SW does the same. Right-click again unlocks.

---

## 3. Preview and placement

### 3.1 States

```
Idle, then Hover, then Picked 1, then (Picked 2), then Placing (preview follows the cursor)
  then Click, which opens the Value box, then Enter, which is Committed (one line written, one undo step)
Esc steps back one state at any point (see section 7).
```

### 3.2 How the five kinds look in the preview

All of them are drawn by the overlay in screen space. The text is a constant **11 px cap height** on screen and never scales with zoom. Arrows are filled, 9 px long, with a 3:1 length-to-width ratio (the same proportion as the drawing-sheet dimensions, so a sketch reads like a drawing). The pending preview draws in peach. After commit it draws in the dimension colour.

| Kind | Geometry | Text |
|---|---|---|
| Aligned linear | Two extension lines perpendicular to the measured segment, starting 2 px off the geometry and running 3 px past the dimension line. The dimension line sits parallel to the segment, through the cursor. | `12.50` in the file's unit, no unit suffix. The suffix appears only when the value was typed in a different unit, e.g. `0.5 in` in an mm file. |
| Horizontal or vertical | Same, but the extension lines are vertical (for horizontal) or horizontal (for vertical). | Same |
| Radius | A leader from the centre through the cursor direction to the arc, arrowhead on the arc, text past the arc on the cursor side. | `R6.00` |
| Diameter | A through-line across the circle along the cursor direction with two arrowheads. Once the cursor leaves the circle, it becomes a leader with one arrowhead. | `⌀12.00` |
| Angle | An arc centred on the lines' intersection (virtual if they don't meet), with radius equal to the cursor distance. Extension lines run from line ends to the arc when the arc falls past a line's end. | `45.0°` |

Text is horizontal on screen for all kinds. It is not aligned with the dimension line. That is the reading direction for on-screen sketch dimensions in SW and NX, and aligned text is hard to read on a rotating 3D view.

### 3.3 Which angle quadrant

Two non-parallel lines make four angle regions: θ, 180° − θ, and their two opposites. The cursor's region picks the one measured, exactly as in SW. The emitter converts the shown value to the kernel's signed convention from L1 to L2. The shown value is always in (0°, 180°), and the author never sees a sign.

### 3.4 Where it lands

The placement click fixes the label position. Until **K5 / D1** is decided, sketch dimensions are auto-stacked (`LABEL_OFFSET_MM`) after the next run. That breaks SW parity, because a dimension you placed jumps somewhere else. So K5 is not optional for S2's final acceptance.

---

## 4. The value box

It opens at the placement click, anchored with its left edge on the dimension text. This matches SW's Modify box, NX's on-screen input box, and Fusion's inline box.

**Layout (icon-first).** One text field about 12 characters wide, then three icon buttons each with a tooltip:

- ✓ Accept (Enter)
- ✕ Cancel (Esc)
- A driving/reference toggle: a padlock glyph for driving, `( )` for reference (Alt+R)

It has no title and no labels. The field is pre-filled with the current measured value in the file's unit, **fully selected**, so typing replaces it.

### 4.1 What you can type

| Input | Meaning | Written as |
|---|---|---|
| `12.5` | The file's length unit (or degrees for an angle) | `12.5 * mm` (the unit name the file already imports, via `_ensure_length_unit`) |
| `0.5 in`, `0.5in`, `0.5"`, `12.7 mm`, `1.2 cm`, `2 ft`, `2'` | That unit | Kept as typed: `0.5 * inch`. This is the same rule as `dimension_drag`: the literal keeps the author's unit. |
| `1/4 in`, `3 + 1/2` | Arithmetic | `1 / 4 * inch` |
| `WIDTH / 2`, `2*T + 1 mm` | Expression over **module-scope constants** | Verbatim as Python: `WIDTH / 2`, `2 * T + 1 * mm` |
| `=WIDTH/2` | SW habit. A leading `=` is accepted and dropped. | `WIDTH / 2` |
| `30`, `30 deg`, `30°`, `0.5 rad` | Angle | `30 * degree` / `0.5 * radian` |

- **Name completion.** After you type a letter, a small list shows the module constants of compatible dimension (lengths for a length, angles for an angle), with their current values. Tab or Enter on a list item inserts it. Names inside a function body are not offered, which is the same scope rule as `dimension_drag`.
- **Validation happens live as you type.** An invalid entry gives a red outline, an ⚠ icon, and one short reason under the field. The preview holds the last valid value. The reasons:
  - "Not a number or a known name"
  - "`WIDTH` is a length; this is an angle"
  - "A length must be more than 0"
  - "An angle must be between 0° and 180°". For exactly 0° or 180° the reason adds "use Parallel".
- **Wheel over the field** steps the value by 1 file unit (or 1°). Shift steps ×10 and Ctrl steps ÷10. This is SW's spin box without the arrows.

### 4.2 Live re-solve

Every valid edit re-solves the sketch **in memory**. It clones the sketch with the candidate constraint and runs `ConstraintSolver.solve` with the warm-start cache, then redraws the preview geometry. Nothing is written.

- Budget: re-solve on each keystroke when the last solve took ≤ 30 ms. Otherwise re-solve 150 ms after typing stops. The sketch never freezes while you type.
- If the solve does not converge, geometry stays at the last good state. The field gets an amber ⚠ and the message "Can't reach this value with the other constraints". Enter is still allowed, because the author may be mid-change and the file is theirs. The sketch status chip then shows the failure.
- Nothing else moves during the re-solve except what the solver moves. The camera, selection, and editor scroll stay put.

### 4.3 Committing and cancelling

- **Enter** or **✓**: writes one line and makes one undo step. The tool **stays active** for the next dimension (sticky, as in SW and Fusion).
- **Clicking elsewhere on the canvas** also commits, so a typed value is never lost. It then starts a new pick if the click landed on geometry.
- **Esc** or **✕**: closes the box and drops the pending dimension. **Nothing is written.** This deliberately matches Kenforma's existing sketch rule ("Esc cancels the in-progress entity and writes nothing", `sketch_draw`). SW is understood to keep a new dimension at its measured value when you cancel Modify (**unverified**, section 13). Kenforma deliberately differs (Lead ruling D2), because a line nobody asked for in someone's file is worse than one they have to re-place.
- **Enter on the untouched pre-filled value**: writes the measured value, rounded to display precision. This locks the current size, the common SW move.

---

## 5. Editing an existing dimension

- **Double-click the dimension text**, with or without the tool active, to open the same value box in place. It is pre-filled with the **source text** (`WIDTH / 2`, not `12.5`) and fully selected. Enter rewrites that constraint's value in place, the same one-line edit as `rewrite_length`. Live re-solve works the same way.
- **If the value is a bare named constant** (`== WIDTH`) and you type a number, a hint under the field says "Replaces WIDTH here only". **Alt+Enter** says "Change WIDTH everywhere" and edits the constant instead. This is Kenforma's version of SW's "This configuration / All configurations" choice, and it is code-native.
- **Dragging the text** moves the label (needs K5). **Dragging an arrowhead or extension line** resizes the value, which is the existing U1 item 3 behaviour. The two grab zones must not overlap: the text box wins, and arrowheads get a 6 px grab radius.
- **Delete** with a dimension selected removes its line. That is one undo step.
- **Reference dimensions** open read-only. The field is greyed and shows the measured value, and only the driving/reference toggle is live.

---

## 6. Driving and reference dimensions

- **A driving dimension** writes `sk.constrain(<expr> == v)`. The solver enforces it.
- **A reference dimension** writes `sk.constrain(sk.reference(<expr>))` (**K4**; the spelling is the Kernel seat's call). It is measured at render time, displayed, and never solved. This is SW's "Driven" dimension and NX's "Reference" dimension.

**How a reference dimension looks:**

- The value is **in parentheses**, `(12.50)`. This is the reference-dimension convention in ASME Y14.5 and ISO 129-1, so engineers already read it as "not controlling". It is also the non-colour cue.
- It is drawn in a lower-contrast grey: the overlay's `inactive` family at 60% alpha. It must still clear 3:1 against the viewport background (WCAG 2.2 SC 1.4.11, Non-text Contrast). UI seat, please measure this on the real background colour.
- It has no drag handles, and its value updates live as geometry moves.

**How to toggle between them:**

- The padlock / `( )` button in the value box, or Alt+R while the box is open.
- Right-click a dimension and choose "Make reference" or "Make driving".
- Making a reference dimension driving runs the over-constraint check in section 7 first.

---

## 7. Over-constraint feedback

### 7.1 Predict before you commit

When a pick set is complete, the tool runs a **rank check** (`ConstraintSolver.diagnose`) with the candidate constraint appended, before the placement click. It costs no numeric solve.

If the candidate would over-define the sketch:

1. The preview draws **as a reference dimension** (parentheses, grey), with a small ⚠ badge by the text.
2. The value box opens in reference mode, with one line under it: "Already set by the other dimensions. Added as reference."
3. Enter writes the reference form. Nothing breaks.
4. After the commit, a **non-modal notice** appears in the viewport's notice area (never a dialog, never stealing focus): "Over-defines the sketch: added as reference", with one button, **Make driving**. The notice fades after 6 s or on the next edit, and stays while hovered. Pressing **Make driving** switches the dimension to driving and shows the conflict exactly as in "Forcing driving anyway" below. Both the reference commit and the switch to driving are each one undo step, so Ctrl+Z walks back through them (Lead ruling D3).

This replaces SW's "Make this dimension driven?" modal with a safe default and a one-click way out. Fusion is understood to offer a driven dimension in the same situation. Both product claims are **unverified** (section 13).

**Forcing driving anyway** (Alt+R, or the padlock button) shows a generic **Over-defined** state before commit. The sketch chip turns to its over-defined colour with a ⚠ badge and reads **Over-defined**. The value box shows "Over-defines the sketch. Enter writes it; Ctrl+Z removes it." There is no per-constraint highlight in the viewport or the editor gutter, and the chip does not select individual constraints. A contradiction returns no named extras from K6 (`kenforma.solver.redundant_constraints` is redundant-only). Participant highlighting of a conflict is a post-release follow-up: **K6b: conflict-participant query**.

### 7.2 After a commit

The existing sketch chrome already turns the sketch red when it is over-defined (`CONSTRAINT_STATUS_COLOR_KEYS`). After a commit the over-defined state is generic: the chip turns red and reads **Over-defined** with a ⚠ badge, with no per-constraint red or selection (that is K6b). One Ctrl+Z always returns to the last good state.

When K6 names a redundant extra, that dimension draws with a ⚠ badge, and the chip reads "N redundant" (Lead, #3005; duplicate-horizontal pin #3018) and selects it on click.

### 7.3 Wording while the kernel is imprecise

9d splits redundant from conflicting, but the UI names only redundant extras (K6). A contradiction keeps the neutral wording "would over-define the sketch", never "conflicts with". `entity_dof` also documents false results on singular geometry (coincident points with a distance, a collinear 3-4-5 triangle). The UI must not stop a commit because of the rank check. It predicts and defaults. It never refuses.

---

## 8. Keyboard

| Key | Where | Action |
|---|---|---|
| **D** | While sketching | Start Smart Dimension. This is the same letter Fusion 360 and Onshape use, and I proposed reserving it in #2602 (L2). It joins the sketch-letter row: `L / R / C / A / D`, "Line, Rectangle, Circle, Arc, Dimension, while sketching". That keeps the help sheet at 38 of 40 rows. |
| **Tab** | Placing (before the click) | Cycle the variants for the current picks: aligned, horizontal, vertical; or the four angle quadrants; or radius and diameter. This is the keyboard path for anyone who can't or won't aim the cursor. Kenforma's own addition. |
| Right-click | Placing | Lock or unlock the current variant (SW). |
| **Enter** | Value box | Commit |
| **Alt+Enter** | Value box on a named constant | Change the constant everywhere |
| **Alt+R** | Value box | Toggle driving and reference |
| Wheel, Shift+Wheel, Ctrl+Wheel | Value box | Step by 1, ×10, ÷10 |
| **Esc** | Value box open | Drop the pending dimension. Nothing is written. |
| **Esc** | Picks made, no box | Clear the picks |
| **Esc** | Tool idle | Leave the tool and return to select |
| Delete | A dimension selected | Remove its line |
| Ctrl+Z | After a commit | Remove the dimension (one step) |

Shift during circle picks stays reserved for min/max distance.

The shortcut-conflict test (`tests/test_shortcut_conflicts.py`) should pin D as a sketch letter, and Alt+R and Alt+Enter as value-box-local keys, so the editor never takes them.

---

## 9. Icons and cursor badges (the IKEA brief)

- **Tool icon.** A horizontal dimension line with two filled arrowheads between two short extension ticks. This is the glyph SW, NX and Fusion all use, so engineers read it without a label. The tooltip reads "Dimension (D)".
- **Cursor badge.** A 12 px glyph at the lower right of the pointer that shows the kind a click will make: `↔` aligned, `⟷` with ticks for horizontal, `↕` vertical, `R` radius, `⌀` diameter, `∠` angle, `( )` reference, `⊘` can't pick. This is the feedforward from principle 2, and it works in any language.
- **Where words are still needed:** the refusal reasons, the validation messages, the over-define line, and the tooltips. Each is one short sentence. This list goes into the living "where language is still required" note.

---

## 10. Acceptance checks for the UI slices

These are headless first, in the same no-Qt pure-module pattern as `sketch_constraint.py`.

1. **Pick table.** For every row in 2.3: given the picks and a cursor position, the inferred kind and variant, and the exact emitted line. For every refused pair: the refusal text, and no edit.
2. **Precedence.** A point within 8 px beats a line at 2 px. The tie order holds. A centre is pickable only while its circle is hovered or picked.
3. **Value parsing.** Every input row in 4.1 maps to the written text shown. Every invalid case maps to its reason.
4. **Esc ladder.** From each state, Esc writes nothing and lands in the state listed.
5. **One undo.** Commit, Ctrl+Z, and the source is byte-identical to before.
6. **Live re-solve.** It never writes the file. A non-converging value keeps the last good geometry and still allows Enter.
7. **Over-define prediction.** With a fully defined rectangle, a fifth dimension previews as reference and commits the reference form. After the commit, the non-modal notice appears with a **Make driving** action, takes no focus, and opens no dialog. Pressing it produces the driving form. A contradiction shows a generic **Over-defined** state with no per-constraint highlight (K6 is redundant-only; **K6b** is the conflict-participant follow-up). Two Ctrl+Z presses restore the source byte-for-byte.
8. **Display tests** (`-m display`, Lead's laptop): the five kinds drawn at three zoom levels with the same text size in pixels, and the reference style meeting 3:1 on the real background.

---

## 11. Dependencies and proposed owners

| Id | What | Proposed owner | Blocks |
|---|---|---|---|
| K1 | Point–line distance residual (also covers parallel lines, and circle centre to line) | Kernel | 3 pick rows |
| K2 | Axis-projected distance (`along='x'` / `'y'`) | Kernel | H and V variants |
| K3 | `sk.diameter` kind | Kernel | Circle default |
| K4 | Reference (non-driving) measured form | Kernel | Section 6, and 7.1's safe default |
| K5 | Stored label placement (decision D1) | Kernel for the factory keyword, UI for emit | Placement persistence |
| K6 | Public redundant-constraint query (not conflict participants) | Kernel (solver) | §7.2 redundant-extra chip (not the 7.1 rank-check default) |
| K6b | Conflict-participant query (post-release follow-up) | Kernel (solver) | Per-constraint highlight of a contradiction |
| U1 | Draw `distance` and `angle` in `sketch_dimension.py` (lift `DIMENSIONED_KINDS`) | UI | Preview after commit |
| U2 | Pixel hit radii for this tool | UI | Section 2.2 |

Slicing (approved by Lead, 2026-09-26; S2a starts now):

- **S2a:** length, point–point aligned distance, two-line angle, line-to-axis angle, radius, the value box, live re-solve, and Esc/undo. This needs no kernel work.
- **S2b:** K1 to K3 rows.
- **S2c:** K4 to K6, covering reference dimensions, over-define prediction, and placement persistence.

## 12. Decisions (ruled by Kenforma Lead, 2026-09-26)

- **D1: YES.** The label position lives in the file as an optional keyword on the factory, e.g. `sk.length(L1, at=(4 * mm, 6 * mm))`, an offset from the measured geometry's midpoint in the file's unit. It is omitted until the author places or moves the label. There is no sidecar file, because that would make the viewport a second model.
- **D2: YES.** Esc discards a new dimension and writes nothing, matching Kenforma's Esc-writes-nothing rule. This deliberately differs from SW (section 4.3).
- **D3: YES.** An over-defining dimension is added as reference by default, with no modal. A visible non-modal notice ("Over-defines the sketch: added as reference") offers one-click **Make driving**, which then shows the conflict. Every step is undoable (section 7.1).
- **D4: YES.** Circles default to diameter and arcs to radius. Until K3 lands, a circle writes radius and the value box shows `R`, so nothing is mislabelled.

## 13. Evidence and what still needs a live check

**Evidence used:**

- Vermeulen et al., CHI 2013, on feedforward.
- Fitts's law and effective target width, for pixel hit radii.
- WCAG 2.2 SC 1.4.1 and 1.4.11, for colour and contrast.
- ASME Y14.5 and ISO 129-1, for parentheses on reference dimensions.
- Shneiderman's direct-manipulation principles (1983), for "visible object, rapid reversible actions".

**Product behaviour I am relying on (all UNVERIFIED).** These come from product knowledge and were not re-checked in a live session. Kenforma has no licensed SW or Fusion seat, so per Lead they do not block this spec. Andrew's hands-on session is the check.

- SW Smart Dimension infers the kind from selection and cursor. It has the four-quadrant angle, the horizontal/vertical/aligned choice by cursor, right-click to lock the orientation, and Shift for min/max on circles. Circles default to diameter and arcs to radius. The Modify box accepts `=` equations and unit conversion. SW offers "Make this dimension driven?" when a dimension over-defines. Driven dimensions are grey.
- NX Rapid Dimension infers the kind from selection and cursor, uses an on-screen input box, and has reference (non-driving) dimensions.
- Fusion 360 uses D for Sketch Dimension, has an inline value box, and offers a driven dimension on over-constraint. Onshape also uses D.

**What the hands-on check should confirm first,** because decisions lean on it: SW's cancel-keeps-dimension behaviour (context for D2), the defaults in SW's and Fusion's over-define prompts (context for D3), and SW's right-click orientation lock (section 2.4). If any turns out wrong, only the comparison text changes. Kenforma's own behaviour was ruled on its merits.
