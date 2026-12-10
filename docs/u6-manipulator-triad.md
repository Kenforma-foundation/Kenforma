# U6 — Manipulators (triad / drag handles)

Phase 1 spec only. No product code in this commit. Kernel's item-12
ruling, GPU comment 5846775266, and UI review 5326091941 are folded
below.

Matrix row, exact: **Manipulators (triad / drag handles)** (Feel like
CAD, must-have). Kenforma cell today: Partial — distance-mate drag
(#658) and tangent pick-to-mate (#757); not a 3-axis triad. Baseline
cells: SolidWorks Yes, NX Yes, Fusion Yes.

Backlog rank 10, steps 10a and 10b, are in this unit. Step 10c
(rewrite `mate_distance`) is not. PR #2572 owns the mate-distance
overlay and is left untouched.

## What already ships

| Piece | Where | What it is |
|---|---|---|
| Distance-mate drag | `kenforma/ui/mate_drag.py`, wired from `mainwindow._on_mate_dragged` | One signed gap. Up/down on the whole view. Not a triad. `mate_drag.py` says a 3-axis triad is later. |
| Feature length drag | `kenforma/ui/feature_drag.py`, `viewport._gizmo_event` | One length, screen-up is longer. Orbit is off while the mode is on. |
| Mate-distance picture | `kenforma/ui/mate_overlay.py` | Draws the gap. Writes nothing. #2572 (`ui/mate-distance-declutter`) changes this overlay, the HUD, and the sketch overlay. |
| Corner axis triad | `kenforma/ui/axis_triad.py` | Camera orientation widget. Mouse-transparent. Not a move manipulator. This unit does not edit it. #2602 already does, for the Z-up camera. |
| Viewport tool layer | `kenforma/ui/viewport_overlay.py` | ViewCube lives here. The corner triad is a sibling and is not in the mask. |
| Projection | `kenforma/gpu/projection.py` on #2602 | `WorldProjector` / `project_world_qt` / `ray_through_qt_pixel`. Same shader ray as `camera_ray`. Callers pass `up`. |
| Camera up | `screen_up` / `OrbitCamera.derived_up` on #2602 | The viewport uploads that vector as `uCamUp`. World reference is +Z. This base (`52521a08`) still defaults `pole_safe_basis` to +Y and has no `projection.py`. The manipulator does not keep that default. |
| Component placement | `PartInstance.translate`, `rotate_x`, `rotate_y`, `rotate_z`, `set_pose` in `kenforma/assembly/__init__.py` | The readable placement an assembly file already runs. |
| Editor undo | `kenforma/ui/editor.py` `setText` | Replaces the buffer and resets undo history. Commits go through `replace_span` (below), never `setText`. |
| Stroke undo on #2602 | `kenforma/ui/source_undo.py` | `SourceUndoStack` stores one before/after buffer per command. The window Undo button consults it first. `replace_span` pushes that stack. It does not grow a second one. |
| Part solid | `Part` in `kenforma/part/__init__.py` | One solid. `Part.set_pose` is one rigid placement, one call, applied after build; face ids and geometry hashes are computed pre-placement; full 3D rotation. |

View convention (`docs/drawings-view-convention.md`): Z is up, the
front of the part faces −Y. Handle axes are world X, Y, Z. #2602
makes the orbit camera and `pole_safe_basis` use that same world up
(+Z), and the viewport uploads `screen_up(camera)` as `uCamUp`. The
manipulator projects through `kenforma/gpu/projection.py` with that
up, so a sketch view with a non-default `view_up` matches the picture.

## Row closes when

Each line is a user-visible behaviour and the test that proves it.

1. **Move is reachable on a component.** With an assembly component
   selected, Move is a Ctrl+K command titled `Move` and a context-menu
   row `Move` (key `move_triad`). The row is absent on a part solid,
   on empty space, and on a feature. It is not a seventh radial-ring
   slot and not a primary toolbar button (the toolbar cap stays 12).
   Test: `tests/test_triad_command.py` (plain) for the palette key
   `move`, the menu key on a component, and the row's absence on a
   part. `tests/test_ui_triad.py` (offscreen, `pytest.mark.display`)
   starts Move on a component and the triad is shown.

2. **Nine handles.** Three arrows translate on X, Y, and Z. Three
   rings rotate about X, Y, and Z. Three planar handles translate in
   XY, YZ, and ZX. The baseline triads have those plane handles
   (Fusion Move squares, NX dynamic CSYS planes, SolidWorks plane
   drag), so they are in this unit. No scale handle and no free
   center ball. Test: `tests/test_triad_draw.py` (plain CPU geometry,
   no GL context) lists those nine and no others.

3. **World Z is up.** The Z arrow is world `(0, 0, 1)`, Y is
   `(0, 1, 0)`, X is `(1, 0, 0)`. Screen position comes from
   `project_world_qt` / `WorldProjector` with `up=screen_up(camera)`,
   the same vector the viewport uploads. No hard-coded +Y. The corner
   `AxisTriadWidget` is not edited here. Test: `tests/test_triad_draw.py`.

4. **The picture matches the orbit.** On a synthetic camera whose
   projected +X is +screen x, a 50 px drag along that projection
   yields `dx > 0` and `dy = dz = 0`, and a snapped result is exact
   (backlog 10a). For each handle anchor, project it to a pixel and
   cast `camera_ray` at that pixel with the same `up`. The ray passes
   within 1e-6 m of the anchor. One camera is at the pole. One has a
   non-default `view_up`. Test: `tests/test_triad_drag.py`.

5. **Hover.** The handle under the cursor is the highlighted one.
   Moving off it clears the highlight. Test: `tests/test_ui_triad.py`.

6. **The drag is constrained.** An arrow moves only along its axis
   (closest approach of the pick ray to the axis line). A ring changes
   only the angle about its axis (ray intersected with the ring
   plane). A planar handle changes only its two in-plane components.
   Test: `tests/test_triad_drag.py`.

7. **Snap.** Translation snaps to 1.0 mm. Rotation snaps to 5.0
   degrees. Snap is on by default. Shift held during the drag turns
   snap off; releasing Shift turns it back on. 12.4 mm snaps to 12.0
   mm, 12.6 mm snaps to 13.0 mm, 7° snaps to 5°. Test:
   `tests/test_triad_drag.py`.

8. **Numeric entry during or after the pointer drag, before commit.**
   `12` on an arrow is 12.0 mm. `15` on a ring is 15.0 degrees.
   `-12.5` and `15.5` are accepted (`-` and `.`). The readout is
   `Move X: 12.0 mm`, `Rotate Z: 15.0°`, or `Move XY: 12.0 mm, 0.0 mm`.
   While the session is active, digits, `-`, and `.` go to the triad,
   not to the viewport's `S` palette key. Test: parsing in
   `tests/test_triad_drag.py`; the readout and the key routing in
   `tests/test_ui_triad.py`.

9. **Esc restores.** Esc before commit writes nothing. The buffer is
   byte-identical to the pre-gesture text. Test:
   `tests/test_ui_triad.py`.

10. **One undo.** Enter commits once, through
    `KenformaEditor.replace_spans` (one edit is the `replace_span`
    wrapper).
    Ctrl+Z restores the previous source in one step. The write is not
    `setText`. The document re-runs after commit. Several handles in
    one Move session accumulate one pending pose and commit once.
    Test: `tests/test_editor_replace_span.py` for the span API;
    `tests/test_ui_triad.py` for one undo of a Move.

11. **Assembly component.** The triad origin, and the rotation pivot,
    are the instance origin (`transform` translation). A translation
    edits an existing `translate` or the translational part of
    `set_pose`, promoting a call-site literal the way `rewrite_length`
    does. A rotation edits an existing `rotate_x` / `rotate_y` /
    `rotate_z` literal only when that call is the last rotation in the
    instance's chain and it is the same axis. Any other rotation, and
    any session that both translates and rotates, commits the whole
    previewed pose as one `set_pose(...)`. Each placement statement is
    its own span in that batch, so an insert, a mate, or a comment
    between them stays. Adding a `rotate_x` beside
    an earlier `rotate_z` is not allowed: call order would change the
    pose. If the instance has no placement call, commit inserts
    `name.set_pose(...)` immediately after that instance's
    `insert(...)`. Units already in the file stay. A new `set_pose`
    uses millimetres and degrees. An expression (`GAP / 2`), a
    placement inside a function, or two assignments of the same name
    is refused with a stable string that names the expression or the
    line. The commit does not edit mate calls. After commit and
    re-run, the instance transform equals the previewed pose within
    1e-9 on each element, for a translate, a rotate, and a mixed
    session on an instance that already has a translate and a rotate
    chain. Test: `tests/test_triad_commit.py`.

12. **Part body is refused.** Kernel and UI both reject a sketch
    rewrite: it is a one-way edit, it scatters placement, it misses
    computed literals, and it breaks dimension intent. Single-part
    body move waits for Kernel `Part.set_pose()` (one rigid placement,
    one call, applied after build, face ids and geometry hashes
    computed pre-placement, full 3D rotation). This unit does not add
    that method and does not edit `sk.point` or `offset_plane`. The
    context-menu row is not offered on a part. Ctrl+K Move on a part
    solid shows no triad, writes nothing, and the status text is
    exactly `Move works on assembly components. Moving a part body isn't
    supported yet. Nothing was moved.` An assembly with nothing
    selected says `Select a component first, then choose Move.` The
    context-menu row uses the right-clicked component. Test:
    `tests/test_triad_command.py` (row absent) and
    `tests/test_ui_triad.py` (that sentence, file unchanged, no triad).

13. **Mates that will pull the part back.** The check calls
    `kenforma.assembly.dof.instance_dof(assembly, instance)`, the one
    read-only query Kernel okayed. `InstanceDof` is a frozen dataclass
    with `n_free`, `free_translations`, `free_rotations`, and
    `free_twists`. The direction vectors are world-frame unit
    directions, orthonormal within each group, and
    `len(free_translations) + len(free_rotations) == n_free`.
    `free_twists` is an orthonormal basis of the null-space 6-vectors
    `(v, w)`, and `len(free_twists) == n_free`. A rotation axis need
    not pass through the instance origin. The UI classifier reads only
    that object. It does not scan mate source
    and it does not call `solve_assembly`. The query is the nullity of
    the mate-residual Jacobian for a world twist `(v, w)` on that
    instance (`R' = Rot(w) @ R`, `t' = t + v`), other instances held
    fixed. It is not an Euler-angle derivative. Singular values at or
    below `1e-9` times the largest count as zero. Pure slides are the
    null motions with no spin. Spin axes are the left singular vectors
    of the angular block. A grounded or fixed instance has
    `n_free == 0`, so any move warns. A hinge returns a result, it
    does not raise. A translation `d` is the twist `(d, 0)`. A rotation
    about axis `a` through centre `c`, part origin `o`, is the twist
    `(a × (o - c), a)`, projected onto `span(free_twists)`. A ring at
    the instance origin is `(0, a)`. Two rings are one composed axis,
    checked the same way. An offset hinge therefore warns for a spin
    about the triad origin and stays quiet for a spin about its own
    axis. The warning is
    `Mates on {name} will pull it back on the next solve.` Commit still
    writes the placement. The mate call is not edited and the
    mate-distance overlay is not touched. No assembly means no
    warning. Tests: `tests/test_assembly_dof.py` and
    `tests/test_triad_commit.py`.

Hit testing reads the screen primitives `triad_draw` returns. UI does
not project the handles a second time. A handle the draw list marks
not hittable cannot be grabbed. The overlay mask is not involved.

Real-display proof of the GL drawing is held for Andrew's laptop
(backlog 10b, travel mode). The offscreen interaction test is the CI
proof.

## GPU drawing

GPU (comment 5846775266) approves the drawing part once this section
is the spec. Interaction stays UI. Merge stays Lead.

1. **Inactive means no GL.** The viewport hunk is one call in
   `_paint_frame`, after `glDrawArrays` and `_draw_imported_meshes`,
   before `_commit_paint_debug`. When no Move session is active the
   callee returns before any GL call. A plain test with mocked GL
   asserts zero GL calls in that case. These stay byte-identical:
   `tests/test_gl_section_display.py::test_unclipped_fit_frame_matches_mains_shader`,
   the section suite in that file, and `tests/test_transparent_slab.py`.

2. **Never in the pick pass.** The same call returns before any GL
   call when `_pick_mode` is set (`uPickMode > 0`). It is not invoked
   from `_read_pick_region`, `_pick_visible_for_box`, or U8 #2624's
   box and lasso reads. Pick ids and pick pixels stay unchanged.

3. **Core profile.** A small triangle program, compiled on the first
   active paint and kept, one VBO and one VAO, same laziness as the
   #2599 clip program (`_select_clip_program`). No immediate mode. No
   `glLineWidth` above 1. Arrows and planar quads are triangles.
   Each ring is a stroked band about 2.5 logical px each side of the
   polyline, and the band breaks where a sample is behind the eye.
   Planar quads sit in the positive quadrant. The draw saves and
   restores depth test, blend enable, all four blend factors with
   `glBlendFuncSeparate`, cull-face enable, the bound program, the
   VAO, and the array-buffer binding (GPU N4). Planar quads blend at
   about 0.35 alpha. Depth
   test is off while the triad is drawn so it stays in front, then
   the saved depth state is put back.

4. **Constant pixel size.** An arrow is 80 logical pixels at any zoom.
   World length is `80 * dpr * metres_per_pixel(depth, fov,
   framebuffer_height)`. `depth` is `dot(origin - eye, fwd)` (GPU N1),
   the same depth `WorldProjector.project_many` uses, not the
   straight-line eye distance. `framebuffer_height` is device pixels,
   which is why the factor is `80 * dpr`. At device pixel ratio 2 the
   device-pixel length is twice the ratio-1 length and the logical
   length stays 80. Test: `tests/test_triad_draw.py`, including an
   origin off the view axis so the straight-line distance would drift.

5. **Degenerate handles are hidden and not hittable.** An arrow whose
   projected length is under 12 logical pixels (its axis points at the
   eye) is omitted. A ring or planar quad whose shorter screen extent
   is under 12 logical pixels (edge-on) is omitted. The draw list sets
   `hittable` false on those handles. Test: `tests/test_triad_draw.py`
   for the flag, and `tests/test_ui_triad.py` that a hidden handle
   does not start a drag.

6. **Behind the eye (GPU N2).** If `dot(origin - eye, fwd) <= 1e-9`,
   the draw list is empty and every handle is not hittable. The triad
   is not drawn.

7. **One pixel unit (GPU N3).** The primitives `triad_draw` returns
   are logical Qt pixels. Hit testing and the 12 px threshold use
   those numbers. The GL path multiplies by the device pixel ratio
   once, inside `triad_draw`, and nowhere else.

Colours stay X `#E53935`, Y `#43A047`, Z `#1E88E5`, hover `#FFD54F`.
No uniform names change. GPU approval 5846831635 accepts the drawing
section; N1–N4 above are the phase-2 nits from that approval.

## Does assembly-only close the row?

No. The row stays **Partial** until the body follow-up. UI review
5326091941 would have closed it on assembly components. Kernel's
ruling and the baseline still include a part body, so phase 2 must
not retitle the Kenforma cell to `shipped`.

The row text is `Manipulators (triad / drag handles)`. The cell's
stated gap is `not a 3-axis triad`. U6 adds that triad for an assembly
component, which is the interaction the sentence names. It does not
add it for a part solid.

SolidWorks, NX, and Fusion are Yes. Each moves a body in a part
(Move/Copy Body, Move Object, Move/Copy on a body) and a component in
an assembly. Assembly-only is one of those two. A part file still has
no manipulator that moves the solid, so the cell cannot start with
`shipped`. After U6 the honest cell is still Partial: the assembly
triad is in, and the remaining gap is single-part body move waiting
on `Part.set_pose`. Scoring stays binary. This slice does not add a
point to 77/105.

## Undoable span replace

U6 owns this for the wave. U1, U2, U3, U4, U5, U7, and U12 call it.
Move's commit calls it. None of them call `setText` to write a span.
`setText` stays the loader.

#2602 adds `kenforma/ui/source_undo.py`: a `SourceUndoStack` of full
before/after buffers, which the window Undo button consults first.
`_replace_editor_text` there is a select-all inside `beginUndoAction`.
This unit does not copy that stack and does not add another. The span
method pushes the existing stack when the caller passes it.

U5 pins `name=` on a defining call, pins later sibling calls, and
inserts a suppress line, in one undo. Unsuppress deletes suppress
lines that sit far apart. U1, U3, and U4 dialogs may edit a call and
add an import the same way. The method those seven units code against takes the whole batch.
It is `KenformaEditor.replace_spans(self, edits, *, label, source_undo=None)`
on `KenformaEditor` in `kenforma/ui/editor.py`. `replace_span` is the
one-edit wrapper on the same class.

```python
def replace_spans(
    self,
    edits: list[tuple[int, int, str, str]],
    *,
    label: str,
    source_undo=None,
) -> str | None:
    """Apply every edit inside one undo action.

    Each tuple is ``(start, end, expected, text)``. ``start`` and
    ``end`` are Python ``str`` indices into ``editor.text()`` (Unicode
    code points). QScintilla positions are UTF-8 bytes; see the
    conversion below. ``text[start:end]`` must equal ``expected``.
    ``text`` is the replacement. Success returns None.
    """


def replace_span(
    self,
    start: int,
    end: int,
    expected: str,
    replacement: str,
    *,
    label: str,
    source_undo=None,
) -> str | None:
    """One edit. A wrapper around :meth:`replace_spans`."""
```

`replace_span` is only the one-edit wrapper. Callers that change more
than one place call `replace_spans`.

- Edits must not overlap. Half-open ranges `[start, end)` that
  intersect raise `ValueError` (`Span edits overlap.`) before the
  buffer, the modified flag, the cursor, or the scroll position
  changes. Two edits with the same `start` raise the same way,
  including two inserts. Adjacent edits (`end` of one equals `start`
  of the next) are allowed.
- Every `expected` is checked against the original buffer before any
  write. One mismatch returns `The code at that span changed. Nothing
  was written.` and writes nothing. The same refusal covers a start
  past the end, a negative start, or `end < start`. The rest of the
  batch is not applied.
- Surviving edits apply in descending `start` order, so an earlier
  offset stays valid. All of them sit inside one `beginUndoAction` /
  `endUndoAction`. The method never calls `setText`. One call is one
  undo entry. Two calls are two.
- A batch whose every `expected` already equals its `text`, and an
  empty list, write nothing, add no undo entry, and do not push
  `source_undo`.
- A batch that changes the buffer marks it modified (`is_modified()`
  is true).
- The cursor is placed on the first character of the earliest edit
  (lowest `start`), at the UTF-8 byte position of that Python index.
  That line is scrolled into view. Scroll does not jump to the top.
- **UTF-8 positions.** The document code page is UTF-8
  (`SC_CP_UTF8`, 65001). `replace_spans` sets that code page if it is
  not already set. The QScintilla position of Python index `i` is
  `len(text[:i].encode('utf-8'))`. `°` (U+00B0) is one code point and
  the two bytes `C2 B0`, so an index after it is two bytes past the
  Python index. Selection, replacement, and the caret all use that
  function. Test: a `°` in a comment before the span; the replaced
  characters and the caret both land on the span, not two bytes early.
- **One history when `source_undo` is passed.** `replace_spans` still
  pushes one `SourceCommand` (`label`, full `before`, full `after`)
  and still makes one QScintilla undo entry. It does not write the
  `before` buffer back. Window Undo consumes that command only when
  `editor.text()` equals the command's `after`. It then calls
  `editor.undo()` once. It does not `setText` the `before` buffer:
  that would erase typing done after the write and would push a third
  QScintilla entry. If the buffer differs, window Undo leaves the
  command on the stack and falls through to plain editor undo. Redo
  is the same in reverse: consume the command only when the buffer
  equals `before`, then `editor.redo()` once; otherwise leave the
  command and fall through.
- **One rebuild.** `replace_spans` does not call `_run_now`.
  `textChanged` already starts the 500 ms Auto timer when Auto is
  checked. A caller that also calls `_run_now()` in that case runs
  twice. Callers, including Move, call `_run_now()` only when Auto is
  off. When Auto is on they let that timer run once.
- The refusal sentence is exactly `The code at that span changed.
  Nothing was written.` Tests assert it with `==`. Callers show that
  string as it is.

Test: `tests/test_editor_replace_span.py`. After one `replace_spans`
call with three edits, one Ctrl+Z restores the buffer byte for byte
and `is_modified()` is true before that undo. Overlapping edits raise
`ValueError` and leave the buffer untouched. A mismatched `expected`
writes nothing, and the returned sentence compares equal with `==`.
With a `SourceUndoStack`: window Undo then redo gives back the
byte-identical `before` and then the byte-identical `after`;
`replace_spans`, then typing `x`, then window Undo removes only the
`x` and leaves the stack command in place. A `°` before the span
lands the replacement and the caret on the right characters. The
editor cases that need Qt are offscreen (`pytest.mark.display`).
`replace_span` is the same path with a one-element list.

## Implementation plan

Seats and directories follow `docs/team-plan.md` §2.

**Kernel, `kenforma/assembly/`.**

- `kenforma/assembly/dof.py` — `instance_dof(assembly, instance) -> InstanceDof`.
  Read-only. Kernel reviews this hunk.

**UI, outside `ui/gl/`.**

- `kenforma/ui/triad_math.py` — ray constraint, snap, numeric parse.
  Hit targets are the screen primitives from `triad_draw`, including
  `hittable`. No second projection. No Qt.
- `kenforma/ui/triad_commit.py` — the assembly placement edit in
  item 11, and the part-solid refusal in item 12. No Qt. No sketch
  rewrite. Shares the literal-promote rule with
  `dimension_drag.rewrite_length` where the edited value is a length.
- `kenforma/ui/triad_session.py` — hover, active handle, pending pose,
  Shift, Esc, Enter. No Qt.
- `kenforma/ui/primary_chrome.py` — `CommandSpec('move', 'Move', ...)`.
  No chord, so `shortcut_sheet.py` stays at its 40-row cap.
- `kenforma/ui/context_menu.py` — key `move_triad`, label `Move`,
  only when an assembly component is selected. No row on a part
  solid. The radial ring stays six entries.
- `kenforma/ui/assembly_actions.py` — the same `Move` row on the
  instance tree menu.
- `kenforma/ui/mainwindow.py` — start the session, status readout
  including the mate warning, call `replace_spans`. Re-run once:
  `_run_now()` only when Auto is off. Window Undo consumes a
  `SourceUndoStack` command only when the buffer equals `after`, then
  `editor.undo()` once. Thin.
- `kenforma/ui/editor.py` —
  `KenformaEditor.replace_spans(self, edits, *, label, source_undo=None)`,
  specified above, and `replace_span` as the one-edit wrapper on the
  same class. Wraps #2602's `SourceUndoStack` when the caller passes
  it. `setText` stays the loader.

**GPU, `kenforma/ui/gl/`.**

- `kenforma/ui/gl/triad_draw.py` — screen primitives in logical
  pixels (anchors, geometry, `hittable`, hover) via
  `kenforma.gpu.projection` with `up=screen_up(camera)`. Depth is
  `dot(origin - eye, fwd)`. One dpr scale on the GL path. The lazy
  triangle program saves and restores blend func and cull face as
  well as blend enable. No mouse logic. Colors: X `#E53935`, Y
  `#43A047`, Z `#1E88E5`, hover `#FFD54F`.
- `kenforma/ui/gl/viewport.py` — one call site, as in GPU drawing item
  1. The lazy program is created inside that call, not a second paint
  path. Do not change pick-buffer ids or uniform names.

**Tests.**

- `tests/test_triad_drag.py` — drag math and snapping. Plain tier.
- `tests/test_triad_commit.py` — assembly source edit, same-axis
  last-rotation versus `set_pose`, expression refusal, round-trip of
  the re-run pose to the preview within 1e-9, and the `mate_fixed`
  warning. Plain tier.
- `tests/test_editor_replace_span.py` — three-edit Ctrl+Z restores
  the buffer byte for byte, `is_modified()` is true, overlapping edits
  raise, a mismatched `expected` compares equal with `==` and writes
  nothing, undo then redo round-trips the bytes, typing `x` then
  window Undo removes only the `x`, and a `°` before the span lands
  the caret. Qt cases are offscreen.
- `tests/test_triad_draw.py` — handle list, world axes, 80 px size
  and device pixel ratio, degenerate `hittable` flags, and the 1e-6 m
  anchor-on-ray check (pole camera and a non-default `view_up`).
  Plain tier. A separate plain test mocks GL and asserts zero calls
  while Move is inactive.
- `tests/test_triad_command.py` — palette key, menu key on a
  component, and no menu row on a part. Plain tier.
- `tests/test_ui_triad.py` — offscreen interaction
  (`pytest.mark.display`), same shape as `tests/test_ui_viewcube.py`:
  hover, Esc, readout `Move X: 12.0 mm`, digits not opening the `S`
  palette, one undo, and Ctrl+K Move on a part showing the item 12
  sentence with no triad.

`TARGETED_SUBSET` is not touched: these tests will not read `docs/`,
README, or `ci.yml`. No schema version changes. `undo_scope.py` gains
no new kind; the gesture is an ordinary editor undo.

## Rebase

The viewport hunk stays one call site plus the lazy program. #2602
(`cursor/sketch-after-new-8442`) already edits `kenforma/ui/gl/viewport.py`
and adds `projection.py`, `screen_up`, and `uCamUp`. #2623
(`cursor/zup-lighting-on-2602`) is stacked on #2602; its open diff is
the lighting rig (`shaders.py`) and may grow a viewport hunk. #2624
is still a spec; its box and lasso reads go through `_read_pick_region`.
Phase 2 rebases onto whichever of those viewport edits lands first.
`projection.py`, `screen_up`, and `kenforma/ui/source_undo.py` come
from #2602, so that branch (or its merge) is the base for projection
and for the span stack even if a pick PR lands earlier. Do not
hard-code +Y, and do not copy `SourceUndoStack` into `editor.py`.

## Out of scope

- PR #2572 and its files' mate-distance behaviour:
  `kenforma/ui/mate_overlay.py`, `kenforma/ui/overlay_hud.py`,
  `kenforma/ui/sketch_overlay.py`, and
  `tests/test_ui_mate_overlay.py`,
  `tests/test_ui_mate_overlay_wiring.py`,
  `tests/test_ui_overlay_hud.py`,
  `tests/test_ui_overlay_hud_wiring.py`. If `mainwindow.py`,
  `viewport.py`, or `viewport_overlay.py` need a call site, the diff
  does not change mate-distance visibility, units, magnitude, face
  anchors, or the Hide/Show overlay control.
- Backlog 10c. No edit of `mate_distance` / `mate_offset`. Drag mate
  and Drag depth stay as they are.
- `kenforma/ui/axis_triad.py` behaviour, and View ▸ Show Axis Triad.
- Sketch-literal and `offset_plane` rewrites as a body move.
  `Part.set_pose` itself (Kernel; lands with the body triad).
- `kenforma/part/` (`Part.set_pose` is the body-Move write).
  `kenforma/assembly/` stays as it is except a query that returns the
  lock classification `solve_assembly` already computes, for item 13.
  No new mate kind. `kenforma/gpu/live_tlas.py` and any fps card stay
  untouched.
- Flipping the matrix cell to `shipped`. The row stays Partial.
- PRs #1826, #1475, and #1877.
- Editing the camera's up. This unit passes `screen_up(camera)` into
  the projector. #2602 owns the Z-up camera.
