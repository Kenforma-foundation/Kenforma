# UI Backlog

Non-blocking UI improvements captured during day-to-day work. Each
entry is small enough to land in a dedicated commit. Priority isn't
encoded — items get pulled when they bother someone or when an
adjacent change makes them cheap.

Items removed once they ship; the git history is the audit trail.

---

## Suggest dimensions — write accepted snippets into the .kendraw

The Suggest dimensions panel (shipped 2026-09-06) inserts snippets at
the editor's cursor, which is where the author is, not necessarily
where the dimension belongs. A `.kendraw` has a natural insertion
point: after the view definitions and before `d.export(...)`. Inserting
there — and grouping repeated inserts into one block rather than
scattering them — would remove the "now go and tidy the file" step.

Needs a light structural read of the `.kendraw` source (find the
`d.export` call, find the last `d.annotate`) rather than a full parse;
`ast` over the editor buffer is enough since the file is Python.

Deferred out of the shipping commit because it changes where the
author's text lands, which is a UX call for Andrew: cursor is
predictable, smart placement is convenient but surprising.

**DONE 2026-09-16 (Wave 129).** `kenforma.ui.suggest_insert` is the
structural read. Accepted rows and **Insert all** write after the last
`d.annotate` (or last `d.view`) and before `d.export`; a second accept
stacks on the first rather than following the caret. Annotation imports
merge into the existing `from kenforma.drawing.annotation import`
instead of landing next to the export. A buffer that does not parse
still falls back to the caret — the only honest place left when we
cannot read the file. The AI panel's cursor paste was removed
before the public release (2026-09-26).

Captured 2026-09-06 while shipping the Suggest dimensions button;
closed 2026-09-16.

---

## Suggest dimensions — re-run automatically after an insert

Inserting a suggestion changes the `.kendraw`, so the remaining
suggestions are stale by one dimension. Today the author clicks
Suggest dimensions again. Auto-re-running after an insert would keep
the list live, but the pipeline takes seconds on a real part, so it
needs the debounce treatment the editor's auto-run already has —
and probably the same opt-in checkbox.

**DONE 2026-09-08**, and the "probably" was right on both counts: a
**Re-run after insert** checkbox, off by default and
remembered, and a 500 ms single-shot debounce — the editor's own
number, so that clicking five rows is one re-run rather than five runs
of a pipeline that takes seconds.

**The part the entry did not see.** `run_autodim` reads the `.kendraw`
**off disk**, and an insert only changes the editor's *buffer*. A panel
that re-ran itself would have autodimmed the file as it was and handed
back the suggestion just inserted — the feature looking broken in the
way that is hardest to notice, because it does produce a list. So the
panel does not re-run itself: it emits `rerun_requested`, and the
window — the only object that owns the document — calls `_autosave()`
and *then* `panel.run()`. `TestTheWindowSavesFirst` asserts the file on
disk carries the insert **at the moment `run()` is called**, not after,
because an order that happened to be right once is not the claim.

A pending re-run is dropped when the box is unticked, when the panel is
cleared, and when the drawing changes. The last one is the one that
would have done damage: a timer surviving a path change would rebuild
suggestions for the drawing just left, and make the window write the
*new* file's buffer to disk to do it.

Captured 2026-09-06 while shipping the Suggest dimensions button;
closed 2026-09-08.

---

## Named faces panel — highlight the selected face in 3D

The Named faces panel (shipped 2026-09-06) lists and copies face ids but
does not show the author *where* a face is. Selecting a row should
highlight the corresponding face in the 3D viewport.

**DONE 2026-09-08.** Both directions work, in both kinds of run:
clicking a face names it and selects its row, and selecting a row lights
that face up in 3D, through the GPU seat's `set_highlight_face` — #230
for an assembly, #250 for a part run.
`NamedFacePanel.selection_changed` is the signal;
`KenformaMainWindow._highlight_index` is the one place the two runs
differ. An assembly converts the pick's instance name to a position in
its own instance list; a part run has one body and no instance table, so
the index is **None**, which is what #250 made the widget's word for
exactly that. The part run is the case this entry was written about, and
it closed a day after the assembly one because it needed that API.

**Two things this cost, worth keeping.** The first is that `None` is now
an *index*, not the absence of one, so the window says "no index" with a
`_NO_INDEX` sentinel instead — a refusal that returned `None` would
silently become a part-run highlight. The second is that neither
`load_part` nor `load_assembly` drops the widget's highlight; they reset
the selection and leave the face resolved against the run it came from.
The window clears it on every run, or the same row selected again is
skipped as "already up" against a scene no longer showing it.

**The originally stated reason was wrong; corrected 2026-09-08.** Mapping
a ``NamedFace`` to the rendered surface does not need OpenCASCADE, and
this entry said it was blocked on a hook that "does not exist yet".
``kenforma.gpu.face_pick.FaceResolver`` already did the harder direction
— a picked point to a name — out of ``drawing.binding.expected``'s
``expected_attrs``, which predicts a face's plane, cylinder or cone from
the feature tree with no OCC anywhere. What was missing was the reverse
direction and something in the shader to draw the answer with, not a way
to place a named face.

Captured 2026-09-06 while shipping the named-face inspector; closed
2026-09-08.

---

## Assembly view — transparency is not remembered across runs

The right-click Transparent toggle (shipped 2026-09-06) sets the alpha
on the live ``PartInstance``. Re-running the assembly (F5) builds fresh
instances, so the toggle is lost — the same scratchpad problem the
Named faces panel has with aliases, and resolved the same way for now:
``inst.set_transparency(0.3)`` in the ``.kenforma`` is what persists.

Persisting it in the UI would mean keying stored alphas by instance
name in QSettings and reapplying them after each run, which is the
feature-tree's suppression trick. Worth doing only if Andrew finds
himself re-toggling; the assembly workflow is not yet heavily used.

Captured 2026-09-06 while shipping the assembly context menu.

---

## 3D viewport — interactive section view through a part

In the 3D viewport, the user should be able to set a cutting plane and
see the part rendered with material on one side of the plane removed.
The cut should be interactive — drag the cutting plane along its
normal, snap to named faces (``Boss1.top`` etc.), or pick from
predefined orthogonal planes (XY at z=0, XZ at y=0, YZ at x=0).

Useful for inspecting internal geometry on parts with deep features
(bolt patterns, bores, cavities). Today the user has to mentally
reconstruct from orthographic views or open the part in an external
viewer.

The drawing module's ``SectionView`` (D3 Thread B2) shares conceptual
machinery — cutting plane defined by a named face plus offset, half-
space intersection via ``BRepAlgoAPI_Common``. The 3D viewport version
is interactive (mouse-drag plane) versus declarative (Python code),
but the underlying OCC operations are the same.

**Andrew's decision, 2026-09-09: view-only.** The cut emits nothing into
the `.kenforma`. That is a deliberate exception to the U1 principle that
every gesture ends as a diff in the text, and the reason is that a
section is a way of *looking* at a part rather than a fact about it —
the same argument that keeps camera position out of the file. So the
plane lives in the viewport and dies with it.

**Shipped 2026-09-09.** The GPU seat landed the clip in #332 —
`set_clip_plane(normal, offset_m)` / `clear_clip_plane()` / `clip_plane`,
`d = max(d, dot(p, n) - w)` in the march — and this seat's half is
`kenforma/ui/section_plane.py` (the plane, pure), the viewport (it holds
the plane and the drag) and a **View ▸ Section** submenu: the three
orthogonal planes, a section through the face the Named faces panel has
selected, flip, drag and clear.

Two decisions worth keeping:

* **A standard plane cuts through the middle of the part, not through
  z = 0.** This entry said "XY at z=0", which is right for a part
  modelled around the origin and useless for one extruded upward from
  it: a z=0 cut through a plate on the build plate removes nothing, and
  the user reads that as a broken feature rather than as a plane that
  missed. The origin is still the fallback when the part's extent is
  unknown.
* **The drag is continuous and clamped to the part's own bounding box**
  (plus 5%, so the plane can park just clear of the material). Unlike
  the feature gizmo, which waits for the release because it rewrites a
  file, this one only changes a picture — a cut that did not move until
  you let go would be a cut you could not aim.

What is deliberately *not* there: no cut through a cylinder (an axis is
not a plane, and the two planes you could build from one are different
sections), and no section on the drawing side — `SectionView` in the
drawing module is the declarative path and stays separate.

Captured 2026-05-17 during Phase D3 Thread A1 work.

---

## STEP export — duplicate warning bug

Each STEP export warning appears twice in the result. Cosmetic. The
evaluator probably runs twice in some code path. One diagnostic pass
to find it. Worth fixing when it bothers someone.

Captured in the Phase D1 handoff, still pending.

---

## ``n_faces: ?`` in StepExportResult

The STEP diagnostic script (``spikes/drawings/diagnose_step_export.py``)
checks for an ``n_faces`` attribute on the result that doesn't exist.
10-line fix.

Captured in the Phase D1 handoff, still pending.

---

## Named-view chrome — View menu, name unification, animated snaps

Out of #2681 (UX Critique nits 3–4). The cube and numpad already snap
Front / Right / Top / Iso. There are no View-menu or palette rows for
those names; Back, Left and Bottom exist only on the cube. One
orientation has three names (Isometric / Iso / Home). The snap is an
instant jump. Leave the menu entries, the name unification, and a
150–250 ms animated snap for a later seat.

Captured 2026-09-27 while folding the UXC report on #2681.
