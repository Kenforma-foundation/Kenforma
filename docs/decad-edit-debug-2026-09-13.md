# DeCAD-style edit debugging for Kenforma

Seat 5 (UI), 2026-09-13. Start of Feel-like-CAD / undo DoD work, not
the close of it.

Inspired by Hähnlein, Bernstein, and Schulz, *Understanding and
Supporting Debugging Workflows in CAD* (UIST ’24) — DeCAD
<https://obikate.github.io/papers/decad.pdf>. Read against the tree on
`origin/main` the day this note was written, not against memory.

## Why this is a Kenforma problem

DeCAD’s claim is that parametric CAD is a program, and a bad edit is a
broken program. The kernel often **succeeds**. The first red feature is
usually a downstream symptom. The reference that actually went wrong
is earlier, silent, and only visible if you can compare *before* and
*after* along the feature tree.

Kenforma already has the two ingredients DeCAD had to scrape out of
Onshape:

* a linear feature tree (`Part.features`, the left-hand
  `FeatureTreePanel`)
* a deterministic per-feature geometry hash
  (`kenforma.geometry.hashing.geometry_hash_components`) that moves
  when and only when evaluated inputs move, with no OpenCASCADE

What it does not have is a debugger. Ctrl+Z on the Part is recovery,
not diagnosis. A rebuild that still “succeeds” can hide a hole that
moved, a cut that grabbed the wrong sketch, or a suppress that took a
datum with it. Feel-like-CAD’s undo DoD is not “the stack exists” —
it is “an author can find silent breakage after an edit, and undo
does not also rewind the camera.”

## DeCAD’s features, mapped

DeCAD shipped three things, from three design goals. Kenforma’s
equivalents are different because the file is the model
(`docs/phase-u1-direct-manipulation-outline.md`) and because CI’s
cloud tier has no B-rep kernel.

| DeCAD | Kenforma seat | This PR | Later |
|---|---|---|---|
| Volume-difference chart (scalar boolean volume at each operation, before vs after) | UI, using kernel hash + `Part.feature_bbox_si` | **Shipped:** prefix bbox-volume + hash report | True boolean volume (OCC seat; Parasolid-class) |
| Two-dimensional comic-strip (before/after rows × feature columns, shared camera) | UI + GPU | Not this PR | Viewport ring or a dock of frozen snapshots |
| Boolean overlay + reference arrows | GPU / OCC | Not this PR | Overlay of before-body vs after-body; arrows from a feature to the faces it referenced |

### 1. Volume-difference chart → prefix bbox + hash

DeCAD asks, at each operation *i*:

> *V*(after(*i*) − before(*i*))

That is a boolean difference of two solids, then a volume. Kenforma
cannot do that on the cloud tier. Two cheaper signals already live
on `Part` and answer the same *search* question — “which feature is
worth opening?”

* **`feature_geometry_hash`** — exact change detection on evaluated
  inputs, including transitive sketch references. A hole whose
  radius moved will light up here even when the part’s AABB does
  not.
* **Prefix AABB volume** — union of `feature_bbox_si(...,
  include_subtractive=False)` from the start of the tree through *i*,
  then *dx·dy·dz*. The same approximation `bbox_si()` already uses
  for camera framing. Subtractive features do not shrink it, so a
  cut that only rearranges interior material is *invisible* to this
  number and *visible* to the hash. That pair is the silent-breakage
  signal.

`kenforma.ui.edit_debug` is the chart, without the chart widget.
`snapshot_tree(part)` walks the tree once. `diff_trees(before, after)`
walks two snapshots and returns, in tree order:

* per-feature hash changed / bbox changed / prefix-volume delta
* the **first divergence** (DeCAD’s “start looking here”)
* rows whose volume delta *increased* vs the previous row (DeCAD’s
  larger circle)
* **silent interior** rows: hash moved, prefix AABB did not

The window calls `compare_rebuild` after a successful part run and
puts a one-line notice on the status bar. A first open, or a
new / close / load of a different file, has no “before” and stays
quiet. Assemblies are out of scope — one part, one tree.

This is not a volume. The design note will keep saying so until an
OCC boolean exists. It is the high-level summary DeCAD’s chart was
for, available everywhere the suite already runs.

### 2. Before / after panels → later

DeCAD unrolls selected operations into a comic strip so the author
does not have to undo the edit to see the previous solid. Kenforma’s
viewport shows one model state. Rollback (`Part.rollback_to`, the
yellow bar in the feature tree) is the horizontal axis of DeCAD’s
2D search. Program undo is the vertical axis — but only for
in-memory mutations, and only if chrome has not been mixed in.

A comic strip needs either (a) two compiled SDF programs and a
shared camera, or (b) two frozen GPU snapshots. (a) is closer to
what we have: `ui/gl/compiler.py` already compiles a feature tree.
Not this PR. The report’s first-divergence name is the thing a
later strip would open on.

### 3. Boolean overlay and reference arrows → later

Overlay and boolean difference need two bodies in one scene. The
GPU seat has no visibility bit (U2 still asks for Hide). OCC can
subtract two compounds; the cloud tier cannot. Reference arrows
need a stable “this feature read that face” record. D1 names
faces and hashing folds `Preferred` references, but the UI has no
leader-line vocabulary yet.

DeCAD’s study also found that *all* reference arrows, on by
default, hid the ones that mattered. Any later Kenforma version
starts filtered: only the first-divergence feature, and only
inputs whose hash moved.

## Program undo vs chrome undo

DeCAD §3.1: Onshape’s undo mixes program edits with hide, camera,
and rollback-bar exploration, so “undo the edit” is often many
steps, some of which throw away the view the author just set up.

Kenforma already has three different histories. They must not
become one stack.

| Scope | What it is | Stack | Ctrl+Z when |
|---|---|---|---|
| **Program** | Feature-tree mutations on the live `Part`: add, `suppress` / `unsuppress`, `rollback_to` / `clear_rollback` | `Part._undo_stack` (50 deep, snapshot). `part.undo()` / `part.redo()` | Viewport focused; Edit ▸ Undo |
| **Editor** | The `.kenforma` / `.kendraw` buffer | QScintilla’s own undo | The editor focused |
| **Chrome** | Camera, dock visibility, sketch/plane eyes, feature-tree ✓/✗ (scratchpad suppress), selection, section plane, emphasis tints | `ChromeUndoStack` for visibility / tree_toggle / tree_suppress. Camera and the rest still have no history. | Feature tree (or another chrome dock) focused. Must not push `Part._undo_stack`. |

`kenforma.ui.undo_scope` is the contract. `apply_program_undo(part)`
is the only function the window’s Edit ▸ Undo may call. Chrome
kinds are a frozenset so a later gesture can be classified in a
test rather than by comment.

Two current facts the next session should not “fix” into a single
stack:

1. **The feature-tree ✓/✗ does not call `Part.suppress`.**
   `FeatureTreePanel._toggle_suppress` writes `feature.suppressed`
   and remembers the name in `_suppressed_names` (scratchpad).
   That is chrome: a view filter, not a program edit. `Part.suppress`
   *does* push a snapshot and stays the program API. Do not route
   the tree click through it — Ctrl+Z would then rewind the hide.
   A ⏸ marker (and the tree context menu) places the rollback bar
   through `Part.rollback_to(..., record=False)` and records
   `tree_rollback` on `ChromeUndoStack`, so exploring the bar does
   not steal viewport Ctrl+Z. `Part.rollback_to()` with the default
   `record=True` stays the program API. A hide is undone from
   `ChromeUndoStack` when chrome has focus; viewport Ctrl+Z stays
   on the last program edit.
2. **U1 says the file is the model.** Viewport gestures that cannot
   be expressed as a text edit are refused. Program undo on `Part`
   is for the in-memory tree the UI mutates *before* (or instead
   of) rewriting the buffer — suppress, rollback, a future gizmo
   that has not flushed yet. Editor undo is for the buffer. Git
   is the durable history. Three layers, three jobs.

The window’s Edit ▸ Undo / Redo actions stay bound to the Part.
They must not grow a camera or a dock toggle. The keyboard
shortcut is dispatched by focus: editor → QScintilla, feature
tree / chrome dock → `ChromeUndoStack`, viewport → Part.

## Challenges DeCAD named, and where they land here

1. **Geometric complexity** — Kenforma’s SDF view is one body. The
   hash/bbox report is the “look here” index; the comic strip is
   how you would then *see* it.
2. **Program complexity** — the feature tree is already a list.
   Annotating a row with a delta (colour, a small bar) is the
   integrated version of DeCAD’s separate chart. Shipped on the
   follow-up: first-divergence / silent-interior marks, click jumps
   to the feature.
3. **Multiple states** — rollback + program undo are the two axes.
   They only work if chrome is not on the program stack (above).
4. **Reference dependencies** — hashing already substitutes
   referenced feature hashes (`_REFERENCE_KEYS`). A sketch edit
   moves every downstream feature hash. The report’s first
   divergence is often the *edit*, not the silent failure; the
   first *silent interior* row after it is the better suspect.
5. **Verification** (the study’s extra challenge) — “no error
   message” is not “the model is still the model.” Re-running the
   report after a supposed fix, and seeing only the intended
   prefix move, is the confidence DeCAD’s chart accidentally
   gave. That is why the notice is on the success path.

## What this PR ships

* This note.
* `kenforma/ui/edit_debug.py` — snapshot, diff, notice. No Qt.
* `kenforma/ui/undo_scope.py` — Program / Editor / Chrome, and
  `apply_program_undo`. No Qt.
* The window, after a successful **part** run, diffs against the
  previous snapshot and puts `notice(...)` on the status bar.
  New / close / open clear the snapshot so two files are not
  compared.
* Tests: `tests/test_ui_edit_debug.py`, `tests/test_ui_undo_scope.py`.
  Cloud tier, no display.

## Still open (DeCAD features this PR does not ship)

1. **True volume difference** — boolean `after(i) − before(i)` in
   mm³, OCC seat, gated `@pytest.mark.occ`. Replace or sit beside
   the AABB proxy; do not pretend the proxy is a volume.
2. **Comic-strip viewport** — before/after rows, feature columns,
   one shared camera. GPU seat for a second compiled program or a
   frozen snapshot; UI seat for the dock.
3. **Boolean overlay** in the main viewport (green added / red
   removed). Same OCC (or a future SDF CSG difference) dependency.
4. **Reference arrows** — leaders from a feature to the faces it
   consumed, filtered to first-divergence + hash-moved inputs.
5. **Feature-tree decoration** — shipped: first-divergence and
   first-silent-interior rows get a mark; a click on the mark or
   the status-bar notice jumps to that feature. Not a comic strip.
6. **Customizable comparison** — DeCAD’s own follow-up: AABB and
   hash are two functions; an author may want “faces added/removed”
   or “named-face status changes” as the chart’s scalar.
7. **Keyboard undo dispatch by focus** — wired: Edit ▸ Undo stays
   Program; Ctrl+Z in the editor is QScintilla; Ctrl+Z in the
   viewport is the Part; Ctrl+Z on the feature tree is
   `ChromeUndoStack` (visibility / tree_toggle / tree_suppress).
   Camera still has no history.
8. **Tree-toggle suppress** — decided: view filter / chrome. The
   ✓/✗ writes the flag and must not push `Part._undo_stack`.
   `Part.suppress` remains the program API. Chrome-focus Ctrl+Z
   restores the flag from `ChromeUndoStack`.
9. **Assemblies** — prefix report per instance, named like the
   unbuilt notice (`arm.Sweep`).
10. **Failed-feature highlighting** — Kenforma’s run errors already
    go to `ErrorPanel`. Linking the first error’s feature to the
    first silent-interior row is the DeCAD “symptom vs cause” jump.

## What this is not

Not a STATUS or ROADMAP edit. Feel-like-CAD’s undo line stays open
until the comic strip or a real volume chart exists; this PR is the
diagnostic primitive and the undo-scope contract those will sit on.

Not a second model. The snapshot is derived from the Part the runner
just built. It is discarded when the document is. It does not write
the `.kenforma`.
