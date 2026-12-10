# U10 — Background / associative rebuild (spec)

Phase 2 implements this spec. Seat: Drawings.

Matrix row (exact): **Background / associative rebuild**. Pillar 3 Document. Kenforma cell today: `Partial (pinned hash / release gates)`. SolidWorks, NX, and Fusion cells: `Yes`. Backlog rank 13, "Drawing rebuild report".

View convention is unchanged: Z up, part front faces +Y (`docs/drawings-view-convention.md`). Report rows name views with the projection the sheet already uses (`front`, `top`, `right`, and the same set for section and detail).

## What already ships

A drawing pins the part it loaded and refuses a release when the drawing-relevant geometry moved.

- `PartRef.geometry_hash` / `pinned_geometry_hash` and `PartRef.geometry_changed` are recorded in `Drawing.load_part` (`kenforma/drawing/document.py`).
- `Drawing.relevance_hash()` and `Drawing.pinned_relevance_hash` are the sheet-level pin (`kenforma/drawing/relevance.py`).
- `Drawing.stale_part_refs()` lists refs whose geometry pin moved. `Drawing.export` logs a warning and still writes the file. `Drawing.release` calls `_adjudicate_stale_pins`: a non-relevant change fast-forwards the pin; a relevant change raises `PartGeometryChangedError`.
- The Drawing menu command **Stale part references** (`stale_part_refs` in `kenforma/drawing/commands.py`) shows those refs. It does not say which view or annotation moved.
- Annotations that cannot be placed become `SkippedAnnotation` rows (`AnchorUnresolved`, `UnboundFaceError`, `UnknownEndpointError` in `kenforma/drawing/backend/_backend_base.py`). The preview header counts skips and the error panel lists reasons. That list is "could not draw", not "what changed since the last rebuild".
- The on-screen sheet is already rendered off the GUI thread. `KenformaMainWindow._render_drawing_preview` starts `_DrawingRenderWorker` (`kenforma/ui/drawing_preview.py`). The status bar says `Rendering <file>…`. If that worker is still running, a later Run returns without starting another one.
- A confirmed edit of a part that is not the file in the editor (`_write_part_edit`) writes the part and Runs the open `.kendraw`, which reloads the part and re-renders the sheet. Run of a `.kenforma` part updates the 3D view only. There is no list of other open drawings of that part, because the window has one active document.
- PDF already prints an on-sheet notice when annotations were skipped (`SKIP_NOTICE_HEADING` in `kenforma/drawing/backend/pdf.py`). That notice is not a rebuild draft notice.

## Gaps against the row

- After a part edit and Run, the open drawing's views are not marked stale while they update.
- Nothing lists which views and annotations changed or broke, with the dangling-reference reason.
- The in-flight sheet render cannot be cancelled, and a second edit does not replace the first. The second Run is dropped while the worker runs.
- There is no `rebuild_report` and no `repin_after_review`.
- Export does not print a rebuild report, and a PDF of a sheet whose model moved does not carry a rebuild draft notice.
- UI responsiveness during a multi-view rebuild is not measured.

Open PR **#2591** (`drawing/release-refuses-rollback`) is adjacent: release refuses a part whose rollback bar is set. Its files are `kenforma/drawing/commands.py`, `kenforma/drawing/document.py`, and `tests/test_drawing_release_rollback.py`. This unit does not edit those files. `repin_after_review` updates pins after the author accepts a report. It does not call `release` and does not change the rollback refusal.

## Row closes when

Definitions used by the tests below.

**Annotation identity.** A row's identity survives a value change. It is `(view id, kind, anchor refs, ordinal)`. It is never the displayed string, and it is never resolved sheet geometry (no point, radius, or edge polyline).

- `kind` is the annotation class (`DiametralDimension`, `LinearDimension`, and the other classes the sheet already has).
- `anchor refs` are the feature/face names the anchors already store. A `NamedFace.identifier` is the #2608 name: `Rib.top` on the first feature of that name, `Rib.occ_2.top` when a later feature repeats it. Two endpoints are the ordered pair of those names. A circle is the cylindrical face's name.
- `ordinal` is the 0-based index of this annotation among annotations with the same `(kind, anchor refs)` on that view, in sheet order. It is not the index among every annotation of that kind.

**Displayed text.** Changed rows compare the full string the sheet prints, and they show that string as old and new. The string includes the value, the tolerance, the ⌀ or R prefix, the nX count, reference parentheses, and the basic frame. `⌀10` against `⌀12` is a change. `4X ⌀10` against `6X ⌀10` is a change. A tolerance-only change, a prefix-only change, `(10)` against `10`, and a basic frame against a plain value are changes. The comparison key is that whole string.

**Dimensions only, one sheet.** Changed rows cover dimensions that lay out through `_layout(backend, drawing)` or `_resolve(backend, drawing)` (the linear family and the circular family). Hole callouts, notes, feature control frames, and balloons have neither, so they snapshot as `''` and never make a row. Hole callouts are the first follow-up (U1 makes them follow the part). The report covers one sheet. The render record is keyed per face and the last face wins. `take_snapshot` reads `drawing.views`. Multi-sheet is a follow-up.

**Not in this unit.** The witness-gap scan belongs to #2606 (unmerged). This unit does not replace that branch's `_in_gap_scan` attribute with a context variable, and it does not make `test_two_renders_of_the_same_dimensions_agree` compare gap spans. Both are a follow-up after #2606 merges.

**Changed views.** Each view has a projected-edge hash: a digest of that view's projected edges (category and polyline) after coordinates are rounded to 0.01 mm, the tolerance `FaceRegion` already uses. Annotation text is not an input. A view is changed when it projected both before and after and the two hashes differ. A matching hash is an unchanged view. A view that projected before and is skipped after is a broken view, with that exception's message, and it is not also a changed view. A view that was already skipped before stays out.

**Added annotations.** An identity present only on the after snapshot is an added row. It carries the new displayed string and no old string. It is not a changed row and not a broken row. An identity present only before, because the annotation is gone from the sheet rather than skipped, is out of scope: this row has no removed class.

**Jobs.** At most one worker is running, and at most one generation is pending. A Run while a job is running sets that job's cancel event and stores the new work as the single pending generation. A further Run before the worker stops replaces that pending generation. A second worker is not started. The worker checks the cancel event between views, or between projection steps, and returns. It is not killed. When the running job ends, a pending generation becomes the running job. Closing the window sets the cancel event, clears the pending generation, and returns without waiting for the projection.

**GUI thread.** The worker never touches widgets. It delivers a result through a queued Qt signal. The slot runs on the GUI thread, and it applies the result only when the result's generation is still the current generation.

**Status text.** While a rebuild is in flight the preview header is the exact string `Updating views`. After Cancel the panel status is the exact string `Rebuild cancelled`.

1. **Background update.** With a `.kendraw` on screen, the user edits the referenced part and Runs. Each open view of that part updates on its own. The projection, the annotation rebind, and the report run on a worker thread. The Run handler returns after scheduling that work. The sheet that is already on screen stays visible until the accepted result arrives.
   - Test: a scheduler test starts a multi-view job whose projection sleeps. The caller thread is not the worker thread. A flag the caller sets while the worker is inside the sleep is observed before the job joins. The GUI-thread Run path (`_render_drawing_preview`) starts the worker and returns while the job is still running.

2. **Stale mark.** From the moment that job is scheduled until the accepted generation is applied, the drawing preview header is the exact string `Updating views`. That header is the mark. Dimming the view geometry is the backlog item `dim stale drawing views` and is not painted. The header clears when that generation's sheet is shown.
   - Test: after `schedule` and before the result is applied, the preview header equals `Updating views`. After the accepted result is applied, the header is no longer `Updating views`.

3. **Rebuild report, one changed row.** A hole dimension whose displayed text goes from `⌀10` to `⌀12`, with the same kind, the same face name, and the same ordinal, produces one changed row. The row's identity is that tuple. Old and new are the displayed strings `⌀10` and `⌀12`. The report has no broken row and no added row for that identity.
   - Test: `tests/test_drawing_rebuild_report.py` builds the before and after readings and asserts that single changed row, and asserts the broken list and the added list do not contain that identity. A count change `4X ⌀10` to `6X ⌀10` on an otherwise identical identity is also one changed row, old and new equal to those full strings. Adding a second `LinearDimension` ahead of an existing one on that view leaves the existing dimension out of changed, broken, and added: its ordinal is taken among annotations with the same kind and the same anchor refs, so the earlier dimension does not renumber it. The plain-tier test uses the resolved-circle seam `tests/test_drawing_diameter_dimension.py` already uses. The same `⌀10` to `⌀12` case on a real `Part.hole` whose printed value needs HLR is an `occ` test. An identity present only after the edit is one added row and is absent from changed and broken.

4. **Broken means placed, then skipped.** An annotation that was placed before the edit and skipped after is a broken row. The reason is the message of the exception that was raised: `AnchorUnresolved`, `UnboundFaceError`, or `UnknownEndpointError`. An annotation that was already skipped before the edit stays out of the broken rows, including when it is still skipped after.
   - Test: one annotation placed before and skipped after with each of those three exceptions is one broken row whose reason equals that exception's message. A second annotation that was skipped before and is skipped after contributes no broken row.

5. **Changed views, and no change since the accepted baseline.** A hole-size edit that changes the front view's projected edges and leaves a second view's projected edges identical lists the front view and does not list the second view. The baseline is the first accepted snapshot in the process, or the snapshot at the last `repin_after_review`. Only that accept moves it. A rebuild with no change since the accepted baseline is empty. A second rebuild after a change still shows that change. The worker returns the report and writes nothing shared. The GUI thread stores the report after `accept`. A cancelled or superseded job stores nothing.
   - Test: two views, one hash differs, the report's changed-view rows name only that view. Two snapshots of the same drawing compare equal and the report is empty. A view that projected before and is skipped after is a broken view and is absent from changed views.

6. **Cancel.** The preview shows a Cancel control while a rebuild is running. The click flips the UI at once: the header leaves `Updating views`, the panel status is `Rebuild cancelled`, the status bar is `Rebuild cancelled` (it replaces `Rendering …`), the previous sheet is back, and the pins are unchanged. `begin` clears the panel status. The worker stops on its own when it next checks the cancel event. A result that arrives later is discarded on the GUI thread because its generation is no longer current.
   - Test: schedule a sleeping job, call `cancel`, and assert the panel status equals `Rebuild cancelled` before that job returns. The job's result is not stored as the accepted report, and `pinned_relevance_hash` is unchanged. A display test schedules a real job, clicks `_cancel_btn`, and reads `Rebuild cancelled` on the status bar with `==` before the worker finishes. The late result does not replace the sheet.

7. **Supersede.** A second part edit and Run while the first rebuild is still running cancels that job and becomes the one pending generation. A third Run replaces the pending generation and does not start another worker. The sheet and the report that land are the latest pending generation. A late result from an older generation is discarded by the generation check on the GUI thread.
   - Test: generation 1 sleeps, generation 2 is scheduled, generation 3 replaces generation 2 while generation 1 is still asleep, and the running-worker count stays 1. Generation 1's later result is discarded. The accepted report is generation 3's displayed text (`⌀12`). Closing the window during generation 1's sleep returns without joining the worker.

8. **Export prints the report and a PDF draft notice.** Exporting a drawing that has a non-empty in-memory rebuild report includes that report in the export warnings. The PDF draws `REBUILD_DRAFT_NOTICE`, the fixed string `DRAFT — REBUILT FROM A CHANGED PART`, with the same mechanism as `SKIP_NOTICE_HEADING`: the white boxed notice in `kenforma/drawing/backend/pdf.py`, inset by `SKIP_NOTICE_MARGIN_MM` from the top-left, width `SKIP_NOTICE_WIDTH_MM`. That region is outside the view frames and outside the title block. When both notices exist, the skip notice keeps the corner and the rebuild notice sits below it, separated by `SKIP_NOTICE_MARGIN_MM`, and the two boxes do not overlap. An empty report adds neither the warning nor the notice.
   - Test: export warnings contain the changed row's old and new displayed strings. The PDF text contains `REBUILD_DRAFT_NOTICE`. A sheet that also skipped an annotation contains `SKIP_NOTICE_HEADING` and `REBUILD_DRAFT_NOTICE`, the two boxes are disjoint, and neither box intersects the title block or a view frame. An empty report exports with neither notice.

9. **`repin_after_review`.** The rebuild panel has an **Accept changes** button. It calls `repin_after_review`, which writes `pinned_relevance_hash` and each reviewed part's `pinned_geometry_hash` only when the report's relevance hash is still `drawing.relevance_hash()`. That call is what moves the baseline. A report built before a later edit raises `StaleRebuildReport` and leaves both pins as they were; the panel status is that exception's message. On success the in-memory report is cleared, the panel no longer lists the rows, and the next export in that process has no rebuild warning and no PDF rebuild notice. The report is memory only: it is not written into the `.kendraw`. A fresh load, and a CLI export of the file on disk, have no rebuild report. Those paths keep the existing `stale_part_refs` warning when a pin does not match.
   - Test: accept a current report and read the new pin; the following export warnings omit the rebuild report and the PDF omits `REBUILD_DRAFT_NOTICE`. Mutate the part, call `repin_after_review` with the old report, and assert `StaleRebuildReport` plus unchanged pins. A drawing loaded fresh from the `.kendraw`, with a stale pin and no in-memory report, exports with the `stale_part_refs` warning and without `REBUILD_DRAFT_NOTICE`.

10. **The command is on screen.** Drawing → Check & Export → Rebuild report, and the same words in Ctrl+K, open the stored report. The command does not start a rebuild. The command is an overflow menu row so the existing primary-strip counts stay as they are. The panel lists the rows under the headings `Changed`, `Broken`, `Added`, `Views changed`, and `Views broken`, in plain words. A missing report reads `No rebuild report yet. Run the drawing after a part edit.` An empty report reads `No view or annotation changed.`
    - Test: the Drawing menu and the command palette list "Rebuild report". Invoking it on a drawing whose displayed text went from `⌀10` to `⌀12` opens the panel on that one changed row. This UI test is marked `display`. The report assertions in items 3–5 and 9 run in the plain tier.

11. **Responsiveness, reported as local.** During a rebuild of a sheet with more than one view, the GUI thread keeps handling events. The number recorded is the longest gap between a scheduled GUI tick and its delivery while that rebuild runs. That number is a local measurement. Hosted CI does not assert a millisecond budget.
    - Test (plain): the synthetic multi-view job in item 1, with a tick posted to the caller during the sleep. Test (local, not CI): the same tick on a real multi-view sheet, with the max gap written up as the hardware note.

`Drawing.rebuild_report()` and `Drawing.repin_after_review(report)` are the names backlog rank 13 uses. Binding them onto `Drawing` from `kenforma/drawing/__init__.py` is a stopgap while #2591 has `document.py`. Follow-up, after #2591 merges: move both methods onto `Drawing` in `document.py` and drop the bind in `__init__.py`.

## Follow-ups

- After #2591 merges: move both methods into `document.py` and drop the bind.
- Hole callouts are the first annotation follow-up (U1 makes them follow the part). Multi-sheet is a follow-up.
- After #2606 merges: replace `_in_gap_scan` with a context variable and extend `test_two_renders_of_the_same_dimensions_agree` to compare gap spans.
- U12 phase 2: any new DXF R2013 true-DIMENSION emitter that calls `_layout` must also call `remember_laid`. Otherwise that export lays the dimension out a second time.

## Implementation plan

Drawings seat, new module `kenforma/drawing/rebuild_report.py`:

- Snapshot of one sheet (`drawing.views`; the render record is per face and the last face wins). View id, projected-edge hash, annotation identity `(view id, kind, anchor name refs, ordinal)`, and the full displayed string. Changed rows are dimensions that lay out through `_layout` or `_resolve`. Hole callouts, notes, feature control frames, and balloons are omitted. Hole callouts are the first follow-up (U1). Multi-sheet is a follow-up.
- The witness-gap scan stays on #2606. After that PR merges, a follow-up replaces `_in_gap_scan` with a context variable and extends `test_two_renders_of_the_same_dimensions_agree` to compare gap spans. This unit does not do that.
- Diff into changed, broken, added, and changed-view rows. Broken is placed-then-skipped. An identity that was already skipped stays out.
- `RebuildScheduler`: one running job and one pending generation, cancel event checked between views, discard of a finished generation that is no longer current. No Qt. The worker does not touch widgets.
- `repin_after_review` and `StaleRebuildReport`. Success clears the in-memory report.
- The latest report sits on the drawing object in memory. It is not written into the `.kendraw`.

Drawings seat, small edits outside #2591's files:

- `kenforma/drawing/__init__.py` binds the two methods. Stopgap until #2591 merges; the follow-up moves them into `document.py`.
- `kenforma/drawing/backend/_backend_base.py` appends a non-empty in-memory report to the export warnings. `_render_face` publishes the per-thread render record and does not write `drawing.last_rebuild_placed`. The emitter stores the `(geometry, text)` it already computed, and the snapshot reads that pair, so an export lays each dimension out once.
- `kenforma/drawing/backend/pdf.py` draws `REBUILD_DRAFT_NOTICE` with the skip-notice box, stacked under `SKIP_NOTICE_HEADING` when both exist. An empty or cleared report leaves the sheet as it is today.

UI seat, named cross-directory (second read). These files are not in #2591:

- New `kenforma/ui/drawing_rebuild_panel.py`: changed, broken, added, and changed-view rows. Cancel sets the status to `Rebuild cancelled` on the click. UI approved the panel, the stale mark, Cancel, the overflow row, and the `_render_drawing_preview` generation hook (review 5326091763).
- `kenforma/ui/drawing_preview.py`: header `Updating views`, per-view stale mark, Cancel. A queued signal delivers the worker result onto the GUI thread, which applies it only when the generation still matches. Window close cancels and does not wait for the projection.
- `kenforma/ui/drawing_buckets.py`: overflow command `rebuild_report`, label "Rebuild report", Ctrl+K words.
- `kenforma/ui/drawing_context.py`: dispatch for that command, beside the existing preview keys, so `commands.py` is not edited.
- `kenforma/ui/mainwindow.py`: `_render_drawing_preview` schedules a new generation instead of returning while a worker is running. The part kernel Run stays the Run that already exists. This unit moves the view update off the UI thread.

Tests:

- New `tests/test_drawing_rebuild_report.py` (plain tier): items 1, 3 (one changed row, `4X` to `6X`, added, a second `LinearDimension` inserted ahead leaves the existing one unchanged), 4 (three exceptions, already-skipped stays out), 5 (projected-edge hash), 6 (status equals `Rebuild cancelled` before the sleeper returns), 7 (one running job, pending replaced, close does not join), 8 (warning text, both notices, disjoint boxes), 9 (stale refusal, cleared report, fresh load).
- New or extended display test for the menu, the stale mark, and Cancel (items 2, 6, 10).
- One `occ` test for a real hole's printed 10 → 12 when HLR is what produces the value.

Not edited: `kenforma/drawing/commands.py`, `kenforma/drawing/document.py`, `tests/test_drawing_release_rollback.py`. Not edited: `drawing/binding/`, `drawing/view/_hidden_line.py`, `_section_cut.py`, `_detail_clip.py` (OCC seat). No `.kendraw` schema version. No `TARGETED_SUBSET` entry, because the new tests do not read `docs/`, `README`, or `ci.yml`.

Shared registry touched (planned): the Drawing menu / palette row `rebuild_report` in `kenforma/ui/drawing_buckets.py`, and its dispatch in `kenforma/ui/drawing_context.py`.

Hardware quick run: pending. The responsiveness number in item 11 is local.
