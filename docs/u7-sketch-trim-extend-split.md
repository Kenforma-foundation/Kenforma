# U7 — Sketch trim / extend / split (spec only)

Phase 1 note for matrix row **Sketch trim / extend / split** (pillar 1 Model, must-have, Partial). No behavior change in this commit.

Base: `main` `52521a08cb968fd7ba30966bd5b909aadceb5b7d`. Seats: Kernel (`sketch/`, backlog 19b) then UI (overlay tool, 19c).

UI approved 19c in review 5326086906 on #2630. Kernel's re-review at `9784b479` (issuecomment-5847065446) is folded here. (b) and (c) checked out against the solver. (a) keeps `total_dof` 1 and is `UNDERCONSTRAINED`. (d) refuses a closed loop of two or more arcs beside other profile geometry, and the message starts with the real caller. This commit is still spec only. Phase 2 does not start until Kernel approves 19b.

Phase 2 checks: there are no hosted CI jobs. The final push may omit `[skip ci]`. Do not wait on runs. Report box proofs. Merge only by Lead.

## What already ships

- `Sketch.trim` / `plan_trim` (#2514) in `kenforma/sketch/_trim.py`, wired from `Sketch.trim` in `kenforma/sketch/_sketch.py`. A line, an arc, or a circle, including a middle span and a circle that becomes one arc. Constraint re-anchor is documented in that module. Tests: `tests/test_sketch_trim.py` (middle span leaves the two outer pieces; a circle of radius 10 between lines at x = ±3, picked on the right-hand cap, becomes an arc of sweep `2π − 2·acos(0.3)`).
- Overlay trim and extend (#621, #3519): `kenforma/ui/sketch_trim.py` calls `plan_trim` / `plan_extend` and writes via `KenformaEditor.replace_spans`. A middle-segment click removes that span. A circle with two crossings is written as one `sk.arc`. Tests: `tests/test_ui_sketch_trim.py` (`TWO_CUTS`, `ARC_TWO_CUTS`), `tests/test_ui_sketch_extend.py`.
- Overlay split (#620, #3519): `kenforma/ui/sketch_split.py` calls `plan_split` and writes two `sk.line` or `sk.arc` calls. A line splits at the click's projection (no second cutter). An arc splits at an interior angle. A circle waits for a second click. Tests: `tests/test_ui_sketch_split.py`.
- Reachable today: View ▸ Sketch on Plane ▸ Trim Line, Extend Line, Split Line (`kenforma/ui/mainwindow.py`, kinds `trim` / `extend` / `split`). Hidden palette ids `sketch:Trim Line`, `sketch:Extend Line`, `sketch:Split Line` in `kenforma/ui/drawing_buckets.py` have empty action attrs. The primary toolbar has no Trim / Extend / Split stem. The right-click menu on this base has Sketch on this face / Sketch on plane, not the three edit tools.
- `KenformaEditor.setText` (`kenforma/ui/editor.py`; there is no `CodeEditor` class) clears the QScintilla undo stack and clears the modified flag. A trim written that way is not one Ctrl+Z step. Editor Ctrl+Z is `apply_editor_undo` in `kenforma/ui/undo_scope.py`. It is not `Part.undo`.

`Sketch.extend` / `plan_extend` and `Sketch.split` / `plan_split` shipped in 19b (#3515) in `kenforma/sketch/_extend.py` and `kenforma/sketch/_split.py`.

## Row closes when

SolidWorks, NX, and Fusion cells are Yes. The Kenforma cell closes when every item below is true. Kernel tests assert stable error codes and geometry. UI tests assert the code and the exact status sentence (`refusal.message == "..."` and `refusal.error_code == "..."`).

1. **Extend (kernel, 19b).** `plan_extend(sketch, target, pick)` does not modify the sketch. `Sketch.extend` applies it and restores the sketch if apply raises. `target` is a line or an arc. A circle, ellipse, polyline, or free curve as the target raises `ExtendError` code `no_end` or `unsupported_kind`. Ellipses, polylines, and free curves are not boundaries. Line boundaries are the **infinite** supporting line, which is what the overlay already does (`kenforma/ui/sketch_trim.py`). That is not trim's finite-cutter test: a finite line that does not reach the target is still a boundary when its infinite line does. Arc boundaries are the finite arc. Circle boundaries are the whole circle. Parallel lines raise `parallel`. No hit raises `no_intersection`. The sketch is unchanged on any of those. Tests: `tests/test_sketch_extend.py`, and the matrix in **Kernel test matrix**.
   - The end that grows is the start when the pick's parameter `t_pick < 0.5`, and the end otherwise. For a line, `t` is the fraction along the segment. For an arc, `t` is the fraction along the sweep (`0` at `start`, `1` at `start + sweep`), including a negative sweep.
   - Nearest is the smallest extension in the growth direction: metres along the line, or radians along the arc. A tangent touch is one hit. The other intersection, if any, is farther and is not used.
   - `already_meeting` means the chosen end is within `POINT_MATCH_M` (`1e-9` m) of a boundary. That boundary is not a candidate, and the next hit is not taken. The call raises `already_meeting` and writes nothing. For a line, the boundary that counts is the finite segment: the end lies on that segment, not merely on its infinite supporting line. A collinear segment the extension does not reach is not `already_meeting`. The hit itself is still the infinite line. A segment that actually contains the end, including a collinear continuation, still raises `already_meeting`. Lead's ruling on S2: an end that lies inside an overlapping collinear segment — between that segment's endpoints, not only on a shared endpoint — is refused with that same code and the sentence `That end already meets the other curve.` The file is byte-for-byte unchanged. Trimming or extending through that overlap is backlog, not this change.
   - Growth direction. A positive sweep grows forward by increasing the angle from `start + sweep`, and backward by decreasing the angle from `start`. A negative (clockwise) sweep grows forward in the sweep's sign from `start + sweep`, and backward from `start`. `sk.arc(c, r, 1.5708, -1.5708)` is a legal clockwise arc.
   - A grown arc whose absolute sweep would be at least `2π − 1e-3` rad raises `full_circle` and writes nothing. `1e-3` is the overlay's `MIN_SWEEP_RAD`. The kernel names the same number `_FULL_CIRCLE_MARGIN_RAD` and does not import the UI module.
   - A line from x = 0 to x = 0.5 inch, pick nearer x = 0.5, vertical line at x = 1 inch: the end moves to x = 1 inch. The far end does not move. The same end against a circle centred at (3 inch, 0) with radius 1 inch moves to the near crossing (2 inch, 0), not the far crossing at (4 inch, 0). A finite arc that contains (2 inch, 0) is a hit; one that does not is not. A finite vertical segment that stops short of the target still extends the line, because the boundary is the infinite line.
   - A co-circular arc is an extend stop. Centres within `max(1e-9 m, 1e-6 m)` and a radius gap of at most `max(1e-9 m, 1e-9·r, 1e-6 m)` are one circle, so a `1e-8` m centre offset or radius gap still stops growth. Growth stops at that arc's nearer end angle and does not run across it. With no other boundary, an arc from 0 to π/2 beside a co-circular arc from π to 3π/2 extends to sweep π. A line that crosses the circle farther along, at 5π/4, does not win. Trim does not use a co-circular sibling as a cutter (`no_intersection`); that is the behaviour on main and this row does not change it.

2. **Split at a point (kernel, 19b).** `plan_split` does not modify the sketch. `Sketch.split` applies it and restores on failure. `POINT_MATCH_M` and `_MIN_PIECE_M` are both `1e-9` m. Interior means the projection is more than `1e-9` m from either end, measured along the curve. The kernel does not raise that floor, and the overlay does not snap a pick onto an end. A pick 1 µm from an end is interior and leaves a 1 µm piece. A piece shorter than `1e-9` m is `no_length`.
   - Line: `Sketch.split(line, point)` breaks the line at the projection onto the segment. The two lines share the new point. The original endpoints stay the same point objects. The first piece, in parameter order, keeps the name and is a **new object with a new id**. Further names come from `_peek_free` with that piece's own prefix (`L` for a line, `A` for an arc or for a circle split into arcs), starting at the sketch counter. The counter is committed with the edit, so a later `sk.line()` or `sk.arc()` does not reuse a name the split just wrote. The UI must not key on ids. `name_collision` still refuses before any write when the inherited name is already used by another entity, and the sketch is unchanged.
   - Split and extend leave the name-keeping piece at its original index in `_lines` or `_arcs`. `_walk_closed_line_chain` starts at the first line, and element N of that walk is `side_N`. Splitting the first side of a square keeps `side_0` on that side; the new piece is the next side and later `side_N` values shift by one. Trim on main (#2514) still re-appends the shortened line. That store order is a follow-up, not this row.
   - Arc: two arcs share the original centre point object. Sweeps sum to the original sweep, each piece's sweep carries the original sign, and `1e-9 < |piece sweep| < |original sweep|`. A clockwise arc stays clockwise. A pick outside the sweep is `not_on_curve`. An endpoint pick is `not_interior`.
   - How the arc ends are tied. Arcs store `(centre, radius, start, sweep)` and have no endpoint points, and the solver has no arc-angle variables (`kenforma/sketch/_trim.py`). Split does not mint endpoint points. Both pieces share the centre object. `radius`, `concentric`, arc-radius `equal`, `taller`, `inside`, and `centered` that named the original are re-anchored onto the **name-keeping piece only**. The operation adds `equal` between the two pieces, so the second `{name}_r` follows the first. Putting `radius` or `concentric` on both pieces as well is `OVERCONSTRAINED` (the rows are duplicates of the shared centre plus `equal`) and is not this rule. A circle with its centre fixed and `radius == 10 mm`, split that way, has `entity_dof().total_dof == 0` and status `WELL_CONSTRAINED`. The meeting angle is the same literal on both sweeps. Extend of an arc is still one piece: radius and concentric re-anchor onto that arc, the new sweep is a literal, and no end point is minted.
   - Circle: `Sketch.split(circle, point)` raises `needs_second_point` and writes nothing. `Sketch.split(circle, point_a, point_b)` replaces the circle with two arcs, same centre object, sweeps sum to `2π`, each sweep in `(1e-9, 2π − 1e-9)`. Angles are wrapped into `[0, 2π)` with `_wrap_2pi`. The first piece is the CCW arc (positive sweep) that starts at the smaller wrapped angle; its sweep is the forward difference to the other angle. Swapping the two points does not change which piece is first. A circle split at 170° and −170° (−170° wraps to 190°) starts the first arc at 170° with sweep 20°. The circle leaves `_circles`, the arcs enter `_arcs`, the circle colour-registry entry is dropped, and the arc entries are registered. The same name/id rule as a line applies. The radius tie in the arc bullet applies, including the added `equal`.
   - A closed arc loop is profile geometry, not a refusal. `Part._BUILDABLE_COLLECTIONS` includes `_arcs`, and `kenforma/export/sketch_loops.py` `closed_profile_loops` reads a closed chain of lines and arcs. `_require_profile` returns that sketch. The earlier refusal assumed the solid would drop the loop; that is false after the loop builder. An arc wrapped by `SketchConstruction` is still not a profile edge: two construction semicircles beside a square do not change the square, which extrudes to 16000.0 mm³ (40 mm square, 10 mm deep). Rejoining co-circular split arcs into one circle stays backlog. Occ tests in `tests/test_sketch_arc_profile.py`: `test_square_control_extrudes_16000` is 16000.0 mm³; `test_square_plus_split_arcs_extrudes`, `test_arcs_only_extrudes`, and `test_an_arc_loop_is_accepted_by_each_profile_caller` assert the feature is created. No test asserts a hole volume.
   - Ellipse, polyline, and free curve are `unsupported_kind`.
   - Tests: `tests/test_sketch_split.py`. A line from (0, 0) to (6, 0) split at (2, 0) yields spans (0, 0)–(2, 0) and (2, 0)–(6, 0). A CCW arc of sweep π split at mid-angle yields two sweeps of π/2. A CW arc of sweep −π yields two sweeps of −π/2. A circle split at 0 and π/2 yields sweeps π/2 and 3π/2, and the swapped arguments yield the same first arc.

3. **Trim between crossings (overlay, 19c).** The overlay calls `plan_trim` and writes the plan. It does not return `_between_refusal`.
   - `tests/test_ui_sketch_trim.py`: the `TWO_CUTS` click at (1.5 inch, 0) on `L1` writes two lines, (0, 0)–(1 inch, 0) and (2 inch, 0)–(3 inch, 0). The span (1 inch, 0)–(2 inch, 0) is gone. `L2` and `L3` stay. Dangling-end clicks at 0.5 inch and 2.5 inch still trim that end only.
   - `ARC_TWO_CUTS` click at 90° on `A1` removes that middle span and leaves the two outer arcs. Clicks at 20° and 160° still trim the nearer end.
   - A circle the kernel can trim (two crossings) is written as one `sk.arc` with the sweep `plan_trim` returns. `test_a_circle_is_refused` changes to that write when two cutters cross the circle, and stays a refusal with code `one_crossing` or `no_intersection` when they do not.
   - Ellipses and splines stay refused.
   - A shared corner stays refused (existing test).

4. **Extend and split on the overlay, lines, arcs, and circles.** The same source writer serves the three tools.
   - Extend of a line or an arc to a line, a finite arc, or a circle matches the kernel plan and the existing line-line and arc-line tests in `tests/test_ui_sketch_trim.py` (those expectations stay).
   - Extend of a circle is a refusal with code `no_end`. The file is unchanged.
   - Split of a line at a click on the segment, with no second cutter, writes two `sk.line` calls that share a point at the click's projection. The two-crossing snap in `resolve_split` is no longer required.
   - Split of an arc at an interior angle writes two `sk.arc` calls.
   - Split of a circle waits for a second click on that circle, then writes two `sk.arc` calls. The first click does not change the file. Both clicks are one undo record (item 7). While the first click is waiting, the status line is exactly `Click a second point on the circle to split it.`
   - Esc, switching tools, or leaving the sketch clears that pending first click and writes nothing. The buffer is byte-identical to the text before the first click.
   - Tests: `tests/test_ui_sketch_extend.py`, `tests/test_ui_sketch_split.py` (updated), new circle cases in `tests/test_ui_sketch_power_trim.py`.

5. **Power trim drag.** A press-drag-release while Trim is armed collects the sketch-UV samples. Screen distance uses the same window as sketch draw: `CLICK_PX` is 7 (`kenforma/ui/sketch_draw.py`, compared as a squared distance). A release at most 7 px from the press is a click, including a two-pixel jitter: trim the one span under the press, the same write a click at that press would make. Only a longer move is a power-trim stroke. On a stroke, every line, arc, or circle the path crosses is trimmed on the span the stroke hits, using `plan_trim`. A graze at a shared corner does not trim that entity. One stroke is one source write. If any crossed entity cannot be planned, the file is unchanged and the refusal carries that entity's name and the kernel code. Tests live in `tests/test_ui_sketch_power_trim.py`: a release 2 px from the press trims like the click; a stroke across the two dangling ends of `TWO_CUTS` shortens both outer ends and leaves the middle span, in one `SourceEdit`.

6. **Constraints.** The table below is the whole rule. It covers every kind in `kenforma/solver/constraints.py` (the 27-key dispatch). There is no `fix` kind; `fixed_point` names a point. A kind that is not in the table refuses the whole operation with `unreported_constraint`, writes nothing, and names that kind. Construction wrappers follow every piece they wrap, by the same row as the underlying entity. The first piece keeps the wrapper name. Each further piece gets a new construction name from `_peek_free('CL', ...)`. A construction line or circle stays construction on both pieces. The overlay writer calls `plan_split` on the sketch the file builds, and the parallel, distance, and equal calls it adds follow that plan. The line, arc, and circle writers plan from the window's last successful run of this exact buffer. The click does not execute the file again and does not call the sketch function. After a successful exec, the editor window's run (`KenformaMainWindow._run` via `kenforma.ui.runner.run_editor_buffer`) builds each uncalled `@part.sketch` once onto `RunResult.idle_sketches`, keyed by function and plane, after the sketch checks. A default `KenformaRunner` does not. The build calls the sketch body on a fresh `Sketch` with its own colour registry. It does not call the wrapper, so the sketch is not registered in `part._features`, the face registry, or the build, it is not passed to `_extract_sketches` or the sketch checks, and the part's geometry hash does not move. `_sketch_for_sitting` uses a feature that run registered for the sitting function and the plane of the click when there is one, and otherwise that map. It is not the first matching segment in the part. An idle build that raises is the same miss. When there is no successful run of this buffer, the idle build raised, or the curve is not on that sketch, the writer refuses with `needs_run` and the sentence `Split needs the file to run first. Run it (F5), then split again.`, and the file is byte for byte unchanged. F5 is that same run, so the sentence is true for a sketch the editor just drew and did not call. A successful sketch write already re-runs on that path (`KenformaMainWindow._after_sketch_write` calls `_run_now`), so the stored source matches the new buffer and a second Split does not need a separate F5. There is no source-table serializer. Added calls are inserted in the sitting function, before its `return`, never before the first `return sk` in some other function. A curve that has no assignment target — a bare call or a `name=` keyword — is bound to a fresh variable (`L4 = sk.line(..., name='L1')`), and every written call uses that variable, not the `name=` string. A kernel refusal writes nothing. `tests/test_sketch_trim.py::TestMiddleSegment` stays green (length dropped, `fixed_point` and the unrelated horizontal kept). The new tests are one case per kind, plus the DOF case below.
   - Extend's moved end. The old endpoint object is not moved. If a constraint or another entity still names it, it stays in the sketch. Those constraints do not follow the line: `fixed_point`, `coincident`, `distance`, `midpoint`, and `on_curve` on that point are `kept_on_old_end`. The line's grown end is a new point, or the boundary's existing point within `POINT_MATCH_M`. That new end is tied with `on_curve(new_end, boundary)` unless the point is already an endpoint or the centre of the boundary, the same skip as `_tie_new_line_ends`. An unreferenced old end is deleted, as trim deletes an orphan. This is not code `end_in_use`; the fate is the report.
   - Split of a line keeps it straight and keeps its length. `horizontal`, `vertical`, `parallel`, `perpendicular`, `angle`, `equal_angle`, and `equal_point_line_distance` re-anchor onto the **name-keeping piece only** (the piece that keeps the name). The operation always adds `parallel(first, second)`, which with the shared point keeps the pieces collinear. `parallel(first, second)` is also satisfied by antiparallel pieces. With both ends fixed, the split point can slide past the far end and fold back, and the pieces stay collinear. The added parallel does not by itself keep the split point between the ends. `length` is dropped and carried over as `added` `distance(original start, original end) == L`. Line-length `equal`, `length_ratio`, and `length_difference` stay dropped. A line with one endpoint `fixed_point`, `horizontal`, and `length == 60 mm` has `entity_dof().total_dof == 0` and status `WELL_CONSTRAINED`. After this split it has `total_dof == 1` (the split point slides; the far end does not), status `UNDERCONSTRAINED`, per-entity DOF 1 on the split point and 0 on the far end. Test: `tests/test_sketch_split.py::test_split_length_carry_is_underconstrained`. Horizontal on both pieces plus the added parallel is `OVERCONSTRAINED` and is not produced. A line with both ends `fixed_point` and no orientation kind, split without the added parallel, leaves the split point at 2 DOF and status `UNDERCONSTRAINED`, so the pieces can kink; with `parallel(first, second)` that point has 1 DOF, status `UNDERCONSTRAINED`, and the pieces stay collinear. Both of those failure modes are tests.
   - `constraint_report` starts as `()` on every `Sketch`. `plan_extend` and `plan_split` set `fates` without writing. Apply of those two sets `sketch.constraint_report` to that tuple, and the snapshot restores it when apply raises. `plan_trim` has no fates; trim does not set the report. `Sketch.trim` / `extend` / `split` still return the new entities, so existing trim tests keep their return value. An arc-only loop is not a fate and not a warning. The profile build accepts it, as item 2 says.

7. **Readable code, one undo step.** Item 7 applies only where item 6 leaves a constraint unchanged. A kept call, and a call reanchored onto the name-keeping piece, stays the ordinary call already in the file. Where they differ, item 6 wins: a dropped call is removed, and the `parallel`, `distance`, and `equal` calls item 6 adds are written. The overlay line, arc, and circle split writers call `plan_split` on the sketch from the last successful run, the same lookup as item 6, so those fates are the ones that reach the file. A missing plan is `needs_run` and writes nothing; the source table is not a serializer. A kernel refusal writes nothing. The rest of the buffer stays ordinary sketch calls: `sk.point`, `sk.line`, `sk.arc`, `sk.circle`, construction, and those constraint calls. `ast.parse` succeeds. The sitting function does not gain `sk.trim`, `sk.extend`, or `sk.split`. Names: the first piece keeps the target name and is a new id; further pieces use `_peek_free`. Units stay the file's units. One click (including a release within 7 px), one circle-split second click, or one power-trim drag is one editor undo step. The write calls `KenformaEditor.replace_spans(edits, *, label, source_undo=None)`. One span may call the wrapper `replace_span(start, end, expected, replacement, *, label, source_undo=None)`. Several spans in one gesture are one `replace_spans` call. Neither call is `setText`. Those methods are already on `KenformaEditor` (`kenforma/ui/editor.py`), landed via #2638. U7 does not add them and does not add a helper module. Ctrl+Z restores the previous buffer byte for byte. This is not `Part.undo` and not chrome undo. U7's test is that the writer calls `replace_spans` once per gesture and never calls `setText`. The helper's own test stays `tests/test_editor_replace_span.py` on U6.

8. **Where a person invokes them.** View ▸ Sketch on Plane ▸ Trim Line, Extend Line, and Split Line stay the commands on this base (kinds `trim`, `extend`, `split`). They perform items 3–7. #2602 is adding the sketch toolbar and the in-sketch right-click that dispatch those same kinds (`sketch_op_trim`, `sketch_op_extend`, `sketch_op_split` in `sketch_menu_entries`, and `MainWindow._setup_sketch_toolbar`). This change does not add a second toolbar or a second menu. When that branch has merged, those rows and buttons call this behavior with no extra command id. Until then, the View menu is the user-reachable command, which is enough for the row's "a person can reach it" check on this base. The three tools cover lines, arcs, and circles as items 3–4 state, including a circle extend that reports `no_end`.

9. **Refusal text.** The status line is a plain sentence. The kernel code stays on `Refusal.error_code` for tests. Each sentence below is asserted as a whole string, not a substring. `fix` may add a second sentence; `message` is the pin.

   | `error_code` | When | `message` |
   |---|---|---|
   | `no_intersection` | extend a line | `That line doesn't reach anything to extend to.` |
   | `no_intersection` | extend an arc | `That arc doesn't reach anything to extend to.` |
   | `parallel` | extend | `Those lines are parallel, so this one can't extend to the other.` |
   | `already_meeting` | extend | `That end already meets the other curve.` |
   | `full_circle` | extend would wrap the arc | `That extend would close the arc into a circle.` |
   | `no_end` | extend a circle | `A circle has no end to extend.` |
   | `unsupported_kind` | extend an ellipse, polyline, or spline | `That curve can't be extended.` |
   | `no_intersection` | trim a line | `That line doesn't cross anything to trim to.` |
   | `no_intersection` | trim an arc | `That arc doesn't cross anything to trim to.` |
   | `no_intersection` | trim a circle | `That circle doesn't cross anything to trim to.` |
   | `one_crossing` | trim a circle | `That circle is only crossed once. Trimming it needs two crossings.` |
   | `on_crossing` | trim | `That click is on a crossing, not on a piece to remove.` |
   | `not_on_curve` | trim or split | `That click isn't on the curve.` |
   | `not_interior` | split on an endpoint | `That click is on an end, not a point to split at.` |
   | `needs_second_point` | split a circle with one point | `A circle needs two points to split.` |
   | `unsupported_kind` | trim or split an ellipse or a spline | `That curve can't be trimmed or split.` |
   | `no_length` | the edit would leave nothing | `That edit would leave a curve with no length.` |
   | `unreported_constraint` | a constraint kind the rule does not classify | `That constraint can't be kept or moved, so nothing was changed.` |
   | `name_collision` | the inherited name is already used | `That name is already used, so nothing was changed.` |
   | `needs_run` | split has no successful run of this buffer, the idle sketch build raised, or the curve is not on that sketch | `Split needs the file to run first. Run it (F5), then split again.` |

   The waiting line for a circle's first split click is not a refusal. It is exactly `Click a second point on the circle to split it.`

## Undo writer

`KenformaEditor.replace_spans` and `replace_span` are on `kenforma/ui/editor.py` (landed via #2638):

```python
def replace_spans(
    self,
    edits: list[tuple[int, int, str, str]],
    *,
    label: str,
    source_undo=None,
) -> str | None: ...

def replace_span(
    self,
    start: int,
    end: int,
    expected: str,
    replacement: str,
    *,
    label: str,
    source_undo=None,
) -> str | None: ...
```

`replace_span` is the one-edit wrapper around `replace_spans`. U7 calls those methods and never `KenformaEditor.setText`. U7 does not edit `editor.py` and does not add a helper module. One gesture is one call. #2602's `SourceUndoStack` is not given a second copy of the same edit; `source_undo` is passed through only when the window already owns that stack.

## Constraint fates

```python
@dataclass(frozen=True)
class ConstraintFate:
    kind: str
    action: str   # kept | reanchored | dropped
                  # | kept_on_old_end | added | followed
    source: object
    results: tuple
```

An arc-only loop is not a `ConstraintFate`. The profile build accepts it, as item 2 says. There is no `ProfileWarning` type.

`action` meanings: `kept` is the same object; `reanchored` rewrites the reference onto the one replacement, or onto the name-keeping piece when a split has two; `dropped` removes it; `kept_on_old_end` leaves a point constraint on the unmoved old endpoint; `added` is a constraint the operation writes that was not on the original (`parallel(first, second)` on every line split, `distance(original start, original end) == L` when a line had `length`, `equal` between the two pieces of a split arc or circle, or `on_curve` on an extended line end); `followed` is `on_curve` moving to the piece that contains the point. On a split, both pieces contain the split point, and `on_curve` follows the name-keeping piece.

Cells: **shorten** is trim to one piece, **gap** is trim that deletes a middle span, **extend** is one grown piece, **split** is two pieces whose union is the original. A point-only kind that does not name the edited curve or its endpoints is `kept`.

| Kind | shorten | gap | extend | split |
|---|---|---|---|---|
| `coincident` | kept if the point survives, else dropped | kept | `kept_on_old_end` if it names the moved end, else kept | kept |
| `horizontal` | reanchored | dropped | reanchored | reanchored onto the name-keeping piece |
| `vertical` | reanchored | dropped | reanchored | reanchored onto the name-keeping piece |
| `length` | dropped | dropped | dropped | dropped, and `added` `distance(original start, original end) == L` |
| `distance` | dropped if it names the curve; kept if it names only a surviving point | dropped if it names the curve, else kept | `kept_on_old_end` if it names the moved end; dropped if it names the curve | kept if it names only surviving points, else dropped |
| `angle` | reanchored | dropped | reanchored | reanchored onto the name-keeping piece |
| `radius` | reanchored | dropped | reanchored | reanchored onto the name-keeping piece |
| `parallel` | reanchored | dropped | reanchored | reanchored onto the name-keeping piece when it named this line; always `added` `parallel(first, second)` |
| `perpendicular` | reanchored | dropped | reanchored | reanchored onto the name-keeping piece |
| `equal` (line length) | dropped | dropped | dropped | dropped |
| `equal` (arc or circle radius) | reanchored | dropped | reanchored | reanchored onto the name-keeping piece, and `added` equal between the pieces |
| `equal_angle` | dropped | dropped | reanchored | reanchored onto the name-keeping piece |
| `equal_point_line_distance` | dropped | dropped | reanchored | reanchored onto the name-keeping piece |
| `length_ratio` | dropped | dropped | dropped | dropped |
| `length_difference` | dropped | dropped | dropped | dropped |
| `fixed_point` | kept if the point survives, else dropped | kept | `kept_on_old_end` if it names the moved end, else kept | kept |
| `midpoint` | dropped | dropped | dropped if it names the line; `kept_on_old_end` if it names the moved end | dropped if it names a line; kept if a line's endpoint is the point operand (`midpoint(endpoint, other_line)`); reanchored when it names an arc or circle |
| `concentric` | reanchored | dropped | reanchored | reanchored onto the name-keeping piece |
| `symmetric` | reanchored when the edited line is `about`; point operands use the point row | dropped when `about` is the gapped line | reanchored when `about` is the line | reanchored onto the name-keeping piece |
| `horizontally_symmetric` | kept if both points survive | kept | `kept_on_old_end` if either point is the moved end | kept |
| `vertically_symmetric` | kept if both points survive | kept | `kept_on_old_end` if either point is the moved end | kept |
| `tangent` | reanchored | dropped | reanchored | reanchored onto the name-keeping piece |
| `on_curve` | followed | followed | followed; `kept_on_old_end` when the point is the moved end | followed |
| `above` | kept if both points survive | kept | `kept_on_old_end` if either point is the moved end | kept |
| `left_of` | kept if both points survive | kept | `kept_on_old_end` if either point is the moved end | kept |
| `taller` | dropped | dropped | reanchored for an arc or circle; dropped for a line | reanchored onto the name-keeping piece for an arc or circle; dropped for a line |
| `inside` | dropped | dropped | reanchored | reanchored onto the name-keeping piece |
| `centered` | dropped | dropped | reanchored for an arc or circle; dropped for a line | reanchored onto the name-keeping piece for an arc or circle; dropped for a line |

## Kernel test matrix

`tests/test_sketch_extend.py` and `tests/test_sketch_split.py` cover every row. One assertion per case.

- Extend a line, a CCW arc, and a CW arc (`sweep < 0`) each to a line, a finite arc, and a circle. CW backward growth, from the start of a negative sweep, is one of those cases.
- Two hits: the nearer length (or the smaller angle) wins. The line-circle case lands on (2 inch, 0), not (4 inch, 0).
- Parallel lines: `parallel`, sketch unchanged.
- End within `1e-9` m of a boundary: `already_meeting`, and the farther hit is not used. For a line, the end has to lie on the finite segment. A collinear segment farther along the same infinite line does not block the extend. An arc end already on a boundary is the same code.
- A co-circular arc stops an extend at its nearer end. Centres within `max(1e-9 m, 1e-6 m)` and a radius gap of at most `max(1e-9 m, 1e-9·r, 1e-6 m)` are one circle (a `1e-8` m centre offset, in x or on the diagonal, or a `1e-8` m radius gap, stops the extend). A wider gap is concentric and is not a stop. Trim of one half against its co-circular sibling stays `no_intersection`.
- A circle split uses the pick's angle about the centre. A pick off the stroke is still that angle, except a pick on the centre or a circle with no radius (`not_on_curve`). Line and arc parameters are the projection and the sweep fraction. The overlay's `HIT_M` is the UI gate; the kernel entry does not apply it.
- Arc membership and the extend growth step are lengths: a point is on an arc when it is within `1e-9` m of the stroke, and a growth shorter than `1e-9` m is not a hit. Near-parallel extend (`_PARALLEL_SINE = 1e-12`) has no length cap.
- Grown `|sweep| ≥ 2π − 1e-3`: `full_circle`, sketch unchanged.
- A finite line that does not reach the target still extends, because the boundary is infinite.
- Split a line in the interior; on an endpoint (`not_interior`); an arc pick outside the sweep (`not_on_curve`).
- Circle arguments swapped: the same first arc. 170° and −170°: first sweep is 20°.
- Each of the 27 kinds, one case, matching the fate table, for a line split, an arc split, a circle split, a line extend, and an arc extend. The applied `constraint_report` results are what the sketch holds afterwards, not only `plan.fates`.
- Construction wrapper names follow both pieces of a split line, both pieces of a split arc, and both arcs of a split circle. A constraint that names the wrapper follows or drops with it: `horizontal(CL)` on an extended construction line is reanchored onto the new wrapper, and `distance(CL, P)` on an extended or split construction line is dropped. After apply, no constraint names an entity outside `_entities`.
- The name-keeping piece has a new id. The next name is what `_peek_free` would mint, with the piece's own prefix, and the counter advances. `name_collision` writes nothing: a circle `C` beside an arc `C` leaves the sketch unchanged.
- Splitting the first side of a closed square leaves that side as `side_0`. Extend leaves the grown line at its original index.
- DOF, `tests/test_sketch_split.py::test_split_length_carry_is_underconstrained`: a 60 mm line, one end `fixed_point`, `horizontal`, `length == 60 mm`. Before the split, `total_dof` is 0 and status is `WELL_CONSTRAINED`. After, `total_dof == 1`, status `UNDERCONSTRAINED`, per-entity DOF 1 on the split point and 0 on the far end. `length` is dropped. The report includes `added` `distance(original start, original end) == 60 mm`. The split point slides; the far end does not.
- Horizontal on both pieces plus `parallel(first, second)` is `OVERCONSTRAINED` and is not what split writes.
- Both ends `fixed_point`, no orientation kind: without `parallel(first, second)` the split point has 2 DOF and status `UNDERCONSTRAINED`, so the pieces can kink. With that parallel the split point has 1 DOF, status `UNDERCONSTRAINED`, and the pieces stay collinear. Split writes the parallel. That parallel also allows an antiparallel fold-back.
- Circle, centre fixed, `radius == 10 mm`: `radius` on the name-keeping piece plus `equal` between the pieces is `total_dof` 0 and `WELL_CONSTRAINED`. The same radius on both pieces plus `equal` is `OVERCONSTRAINED` and is not what split writes. `concentric` to a third circle has the same shape: on the name-keeping piece only, plus the added `equal`.
- Occ, `tests/test_sketch_arc_profile.py`. `test_square_control_extrudes_16000`: a 40 mm square alone, extruded 10 mm, is 16000.0 mm³. `test_square_plus_split_arcs_extrudes`, `test_arcs_only_extrudes`, and `test_an_arc_loop_is_accepted_by_each_profile_caller` assert the feature is created. No assertion of a hole volume.

## Implementation plan

Kernel, then UI. New modules first so the overlap with #2602 stays a call-through. UI 19c is approved. This revision folds Kernel's text fixes at `9784b479`. Phase 2 waits until Kernel records approval of 19b. This commit does not start it. `kenforma/part/__init__.py` is Kernel-owned. `kenforma/export/step.py` is not this row.

| Piece | Files | Seat |
|---|---|---|
| Extend plan and apply | new `kenforma/sketch/_extend.py`; `Sketch.extend` in `kenforma/sketch/_sketch.py`; export from `kenforma/sketch/__init__.py` | Kernel |
| Split plan and apply | new `kenforma/sketch/_split.py`; `Sketch.split` beside `trim` | Kernel |
| Profile guard | `kenforma/part/__init__.py` `_require_profile` | Kernel |
| Overlay calls the plans | `kenforma/ui/sketch_trim.py` (delete the between-crossings refusal; circles follow `plan_trim`); `kenforma/ui/sketch_split.py` (split at the projected point; arcs and circles) | UI |
| Drag, source write, constraint report, refusal sentences | new `kenforma/ui/sketch_power_trim.py` | UI |
| One undo step | call `KenformaEditor.replace_spans` / `replace_span` (on `KenformaEditor` via #2638). U7 does not add them. | UI |
| Tests | `tests/test_sketch_extend.py`, `tests/test_sketch_split.py`, `tests/test_sketch_arc_profile.py` (`-m occ`), `tests/test_ui_sketch_power_trim.py`; update `tests/test_ui_sketch_trim.py` and `tests/test_ui_sketch_split.py`. The editor helper test stays on U6. | Kernel then UI |

Intersection maths already in `kenforma/sketch/_trim.py` is reused, not copied into a third geometry stack. Ellipses, polylines, and free curves stay out of scope.

## Out of scope

Rejoining co-circular split arcs into one circle is a backlog follow-up. The profile build accepts the arc loop, because the loop builder reads it. This row does not reconstruct the circle.

A closed loop of a line and one or more arcs (a line closing an arc, which a circle trim can leave) is a chain `closed_profile_loops` reads. This row does not special-case it.

The circle-before-line-loop drop in `kenforma/export/_step/evaluator.py` `_sketch_to_face` is an existing OCC-owned bug. On main a square plus a circle extrudes as the circle alone. That bug is routed separately. U7 does not fix it and does not assert that volume, and it does not assert a hole volume.

The trim, extend, and split writers call `KenformaEditor.replace_spans`. They do not call `setText`. Extend does not reuse trim's finite-line intersection; a line boundary is the infinite line. Viewport drag samples live in `sketch_power_trim.py`. A move of at most `CLICK_PX` (7) is classified as a click before any trim is planned. `kenforma/ui/viewport.py` `_sketch_trim_event` records the press and the release and passes that distance in. That is the viewport overlap. Esc, a tool change, and leaving the sketch drop a pending circle-split point in that same module; the window already routes Esc to `cancel_constraint_mode`.

## Overlap with #2602

PR #2602, branch `cursor/sketch-after-new-8442`, moves **Sketch on plane / planar face** (already shipped). It is not this row. At survey time its tip edits, among others:

- `kenforma/ui/mainwindow.py` (sketch toolbar `_setup_sketch_toolbar`, right-click dispatch `_act_on_sketch_menu`, private `_replace_editor_text`, source-undo keyboard path)
- `kenforma/ui/viewport.py`
- `kenforma/ui/context_menu.py` (`sketch_menu_entries`, keys `sketch_op_trim` / `sketch_op_extend` / `sketch_op_split`)
- `kenforma/ui/primary_chrome.py` (toolbar cap 12 → 14, Undo and Redo stems)
- `kenforma/ui/source_undo.py` (snapshot stack only; no undoable replace)
- `tests/test_ui_context_menu.py`, `tests/test_primary_chrome.py`, `tests/test_ui_mainwindow.py`, `tests/test_drawing_buckets.py`

This row does not edit `source_undo.py`, `primary_chrome.py`, `context_menu.py`, or those four test files. It does not add toolbar buttons or menu rows those files are growing. Shared behavior stays in `sketch/_extend.py`, `sketch/_split.py`, `sketch_trim.py`, `sketch_split.py`, and `sketch_power_trim.py`, which #2602 does not touch. `editor.py` is U6's file for the span replace; U7 only calls it. The call-through hunks, if still required after a merge, are `Sketch.extend` / `Sketch.split` on `_sketch.py` (not on #2602), the trim writer in `mainwindow.py` calling `KenformaEditor.replace_spans`, and the drag-versus-click buffer in `viewport.py`.

## Shared registry (planned)

- Command ids stay `sketch:Trim Line`, `sketch:Extend Line`, `sketch:Split Line`. No `drawing_buckets.py` edit planned, so the palette table and `tests/test_drawing_buckets.py` stay #2602's.
- No `PRIMARY_TOOLBAR` / `CommandSpec` edit. #2602 is changing the 12-stem cap.
- No `TARGETED_SUBSET` edit. New tests do not read outside the hardware allowlist.
- No schema version change.

`Shared registry touched:` none planned. Re-test the registry files only if a phase-2 hook has to touch one after #2602 merges.
