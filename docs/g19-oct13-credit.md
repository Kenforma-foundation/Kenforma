# G19 Oct 13 credit plan (seat review)

Seat: UI. Launched-by: Planner (Lead 2 / Andrew ruling 2026-09-30 5:21 PM CT).
This file is the plan the UI seat reviews for scope drift. Product code follows in this PR.

## What G19 needs for credit

Matrix row **Manipulators (triad / drag handles)** (`docs/competitive-feature-matrix.md` L213, Feel, must-have). Cell today still starts `Partial — … not a 3-axis triad`. Gap-summary item 6 still says "No 3-axis triad". A row scores only when the Kenforma cell starts with `shipped`.

Already on main:

- #2635 — nine-handle assembly triad (translate arrows, rotate rings, plane squares; type; snap; Enter/Esc; one `replace_spans` undo).
- #2772 — spec; `Part.set_pose` is a method, not a `FeatureNode` (Lead 2 2026-09-27; Andrew public API 2026-09-29).
- #2881 — `Part.set_pose`, body session on the same triad, `commit_body_move` writes `part.set_pose(...)`, GPU compose `T_instance @ T_part_pose`, OCC posed evaluate.

Remaining for Oct 13 credit (this PR):

1. A UI test that **drives the drag** (press / move on a handle, not a poked `translate_mm`) and asserts the written source plus one undo.
2. Keep the kernel proofs (`tests/test_part_set_pose.py` plain; `tests/test_part_set_pose_occ.py` when OCC builds B-rep). No second pose API.
3. A **display-tier paint** test that constructs `KenformaGLViewport()` so hardware-quick xvfb runs it (`tests/gl_viewport_files.py`).
4. Flip L213 and gap-summary item 6 to `shipped` citing #2635 + #2881 + this PR.

## Manipulator

Same nine handles as U6. Drag or type a number; Shift unsnaps. Enter commits. Esc and Ctrl+Z-while-up cancel (`Move cancelled.`). Sitting sketch and rollback refuse (pinned sentences). Body origin is the posed part origin.

## Source form

The write is `part.set_pose(tx * mm, ty * mm, tz * mm, rx * degree, ry * degree, rz * degree)` — six arguments, `format_magnitude`, `"-0.0"` → `"0.0"`, identity keeps the zero call. One `replace_spans` (`label='Move'`). Not a tree feature. Copy-body is out of scope (multi-body is later).

## Paint

`kenforma/ui/gl/triad_draw.py` `draw_triad_gl` from `KenformaGLViewport.paintGL`. Not the Qt `viewport_overlay` (ViewCube / corner axis widget). Drag preview uploads `inv(T_pending)` (part-document uniform / texture row). No per-frame shader compile.

## Files this PR will touch

- `docs/competitive-feature-matrix.md` L213 + gap 6
- `docs/roadmap.md` G19 state (credit note only)
- `tests/test_ui_triad.py` — drag-to-source + undo
- `tests/test_ui_triad_paint.py` (new) + `tests/gl_viewport_files.py`
- Product code only if the drag or paint path is broken

## Tests

- UI: press the X arrow, drag, Enter → `part.set_pose(...)` in the buffer; one Ctrl+Z restores bytes.
- Kernel: existing `test_part_set_pose.py` / `test_part_set_pose_occ.py` stay green.
- Display / xvfb: `KenformaGLViewport()` with an active body session; `draw_triad_gl` runs; program compiled.

## Out of scope

- Copy body / multi-body / a `Move` `FeatureNode`
- #1877, #1826, #1475, #1656
- #2572 mate overlay; backlog 10c
- Toolbar button, seventh radial slot, a Move chord
- `EXAMPLE_HASHES` / `GEOMETRY_HASH_VERSION`
- Hardware full (never dispatch)

## Laptop proof

1. Open a part (e.g. `examples/filleted_block.kenforma`). Ctrl+K Move. Nine handles on the body.
2. Drag X ~12 mm (snap). Enter. Buffer gains one `part.set_pose(...)`. Status `Moved.`
3. Ctrl+Z restores the file. Redo restores the line. Esc before Enter writes nothing.
4. `QT_QPA_PLATFORM=offscreen python3 -m pytest tests/test_ui_triad.py tests/test_triad_body_commit.py tests/test_part_set_pose.py -q --tb=line`
5. Display: `xvfb-run -a env QT_QPA_PLATFORM=xcb python3 -m pytest tests/test_ui_triad_paint.py -m 'display and not occ and not gpu' -q --tb=line`
