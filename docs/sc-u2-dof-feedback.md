# U2 — sketch DOF feedback (phase 1 spec)

Branch `cursor/sc-u2-dof-feedback`. Seats: Kernel (`entity_dof()` and backlog 9d) and UI (chip, per-entity colour, jump, conflict list; backlog 9b/9c). No behaviour change in this commit.

UI review 5326086712 accepts the chip copy (`N DOF left`, `Fully constrained`, `Over-constrained`, count on the `{N} conflicting` header). UI review 5326108945 approves the UI half at `d54914aa`. UI review 5327208680, at `c8a9bf36`, is REQUEST CHANGES on the UI half and is folded here: auto diagnosis at or under `DOF_AUTO_DIAGNOSIS_MAX_ENTITIES`, the 200 ms stop only on automatic requests, and Decision 5 literal pins. Kernel comment 5846875319 is REQUEST CHANGES on the kernel half and is folded here, including the tests it names. Kernel review 5847013193, at `96484512`, is folded here too. Kernel comment 5847110224, at `22d9e942`, is folded here as well. Kernel comment 5849600739, at `bb3999c1`, is REQUEST CHANGES and is folded here: `DOF_AUTO_DIAGNOSIS_MAX_ENTITIES` is 24, every sketch-changing event bumps the generation, and the kernel stop hook is `entity_dof(sketch, *, should_stop=None)`. Main has no stop hook. UI review 5327248061 approved the UI half at `bb3999c1` with the constant at 48. That N=48 approval does not carry. Option B stands. Option A is rejected. Source edits call `KenformaEditor.replace_spans(edits, *, label, source_undo=None)`. Full diagnosis does not run from `solve` or `__repr__`. The rectangle benchmark is 48, 100, and 200 lines. Diagnosis cost is a blocker.

Matrix rows this spec closes, once the seat approves it and phase 2 lands:

- Under/over-constrained DOF feedback (Model, must-have)
- Constraints DOF / status feedback (Feel like CAD, must-have)

SolidWorks, NX, and Fusion all ship the rows (matrix cells are `Yes`). Kenforma today is Partial on both.

## What already ships

Kernel, from #2511 (`kenforma/solver/solver.py`, `kenforma/solver/config.py`, `tests/test_entity_dof.py`):

- `ConstraintSystemStatus.entity_dof(sketch)` delegates to `kenforma.solver.entity_dof`.
- One SVD of the residual Jacobian at the authored positions. `total_dof` is `n_free − rank`, the same nullity `diagnose_sketch` uses. No numeric solve, and the stored `_system_status` is left alone.
- A free line is 4 DOF; horizontal leaves 3; both endpoints fixed leaves 0. A redundant constraint marks the touched entities `OVERCONSTRAINED` while their free DOF stays. Conflicting distances do the same. Redundant and conflicting are not split (the `EntityDof` docstring says so, until 9d).
- Arcs whose centre and radius are fixed stay `UNKNOWN` because start angle and sweep are not solver columns. Curves and polylines with no columns are `UNKNOWN`. Singular authored geometry keeps `diagnose_sketch` parity (documented false under/over readings).

UI chrome, from #649 / #655 (`kenforma/ui/sketch_status.py`, `kenforma/ui/sketch_overlay.py`, `tests/test_ui_sketch_status.py`):

- One status per sketch, from a stored solve status or `diagnose_sketch`. The whole sketch is one stroke colour. The chip is `drawText(12, 16, label)` and is not a widget.
- Chip strings today: `underconstrained`, `well constrained`, `overconstrained`. `UNKNOWN` draws nothing.
- Palette already on the dark viewport (`_SKETCH_RGBA` in `sketch_overlay.py`): under teal `(137, 220, 235, 200)`, well paper `(205, 214, 244, 220)`, over red `(243, 139, 168, 220)`. `sketch_status.py` already calls that the SolidWorks blue / black / red mapping on this theme.
- Selected overlay entities are peach `(249, 226, 175)` and thicker. Unselected points are not drawn. In-progress strokes are dashed teal and are not in the file yet.
- A finished stroke (`mainwindow._on_sketch_drawn`) and a finished constraint (`_write_sketch_constraint`) write `sk.line` / `sk.constrain(...)` into the editor and call `_run_now()`. `_run` is on the UI thread. `_check_sketch` calls `ConstraintSolver.solve`. `load_part` then calls `refresh_constraint_status`, which calls `diagnose_sketch` synchronously. `paintEvent` does not diagnose.
- `Sketch.degrees_of_freedom()` is still the count estimate (`2` per point, `1` per circle, `2` per arc, minus one per constraint). It does not call `entity_dof`. `tests/test_sketch.py` and `tests/test_sketch_trim.py` pin that estimate. The runner records "may be overconstrained" as a sketch error, copied onto the run result so `kenforma check` exits 2, only when that estimate is negative (`kenforma/runner.py`). An underconstrained sketch stays a warning and exits 1.

Gaps against the two rows and against backlog 9b–9d:

- The chip does not say how many DOF remain.
- Strokes are not coloured from `entity_dof()`.
- The chip cannot be clicked, and nothing jumps to a free entity.
- An over-constrained sketch does not list the conflicting constraints, and nothing deletes one from the source.
- Redundant and conflicting residuals are the same `OVERCONSTRAINED` flag.
- Diagnosis runs on the UI thread inside `load_part`. An unconstrained 200-line `entity_dof` does not exercise the SVD. A constrained sketch of that size has not been timed in this spec's tests.

## Row closes when

Chip copy. The unit brief names the three strings. Backlog 9b and the matrix cell say `Fully defined` and `Over-defined: N conflicting`. This spec uses the brief's chip strings. The count of conflicting constraints is the list header, so that number is still on screen. Approving this spec accepts that copy.

1. Under-constrained chip. A sketch whose `entity_dof` status is `UNDERCONSTRAINED` shows the chip text `{N} DOF left`, where `N` is `report.total_dof` (the Jacobian nullity, not the sum of per-entity DOF, and not `Sketch.degrees_of_freedom`'s old estimate). `N` is rendered as a decimal integer, including `1 DOF left`. Test: a free line (total 4) produces `4 DOF left`; the same line plus `horizontal` produces `3 DOF left`.

2. Fully constrained chip. Status `WELL_CONSTRAINED` and `total_dof == 0` shows `Fully constrained`. Test: both endpoints of a line fixed produces that string and no conflict list.

3. Over-constrained chip. Status `OVERCONSTRAINED` shows `Over-constrained`, including when `total_dof > 0` (a duplicate horizontal leaves nullity 3). Test: horizontal twice produces `Over-constrained`, not `3 DOF left`.

4. Silent when unknown. No sketch, or a completed report that is only `UNKNOWN`, leaves the chip blank, as today. Before a request, when the sketch has more than `DOF_AUTO_DIAGNOSIS_MAX_ENTITIES` drawn entities, and when a between-phase check stops an automatic request, the chip reads `DOF pending` (item 8), not `Fully constrained` and not a blank that could be read as finished. Test: an empty origin-only sketch, once diagnosed, stays `WELL_CONSTRAINED` / `Fully constrained` (origin is fixed, `total_dof == 0`). A completed report whose Jacobian cannot be ranked stays silent.

5. Per-entity colour, from `entity_dof().state`, using the existing theme keys. SolidWorks blue / black / red, mapped onto the dark viewport the way `sketch_status.py` already documents:

   | State | SW meaning | Palette key | RGBA |
   |---|---|---|---|
   | `UNDERCONSTRAINED` | blue | `underconstrained` | `(137, 220, 235, 200)` teal |
   | `WELL_CONSTRAINED` | black | `well_constrained` | `(205, 214, 244, 220)` paper |
   | `OVERCONSTRAINED` | red | `overconstrained` | `(243, 139, 168, 220)` the +X / YZ red |

   Paper is the fully-constrained ink. Literal black would disappear on this viewport. `UNKNOWN` (curves, polylines, arcs with unmodelled angles) keeps the `active` teal and is not painted as fully constrained. Drawn strokes are lines, circles, arcs, and ellipses. Each uses its own entity state. A point is not given a new glyph. The in-progress dashed stroke stays active teal. Suppressed sketches stay `inactive`. Test: one horizontal line beside a free line — the constrained line's endpoints that the duplicate does not touch stay under teal, and a redundant horizontal paints that line and its endpoints red while a line that only shares an endpoint stays teal (the case `test_redundant_horizontal_does_not_paint_a_line_that_shares_a_point` already states for the kernel).

6. Jump. Clicking the chip highlights the next under-constrained entity and does not write the file. Order is sketch entity registration order, state `UNDERCONSTRAINED` only, origin skipped, wrapping. The highlight is the existing selected treatment: peach `(249, 226, 175)`, 2.5 px, and the peach square for a point. Other entities keep their DOF colour. The status bar reads the exact line `{name}: {dof} DOF left` (for example `L1: 3 DOF left`). A second click advances. On `Fully constrained` or when nothing is under-constrained, the click does nothing. Esc clears the highlight and writes nothing. An in-progress stroke or constraint session still consumes Esc first, and that path still writes nothing. Test: `next_underconstrained(report, current_id)` returns the next id; the status line is asserted as that exact string; a source-edit test proves the click path does not change the buffer.

   Tab does not arrive as `keyPressEvent`. `KenformaViewport` is `StrongFocus` (`kenforma/ui/viewport.py`), and so is the GL child (`setFocusPolicy(StrongFocus)` in `_watch_for_context_menu`). Qt runs focus traversal in `focusNextPrevChild` before a key handler sees Tab. The editor is a different widget: Tab there still indents, because neither hook below runs while the editor has focus.

   - While the viewport's cached report is the current generation and that report has at least one `UNDERCONSTRAINED` entity, `KenformaViewport.focusNextPrevChild` consumes the key. `next=True` (Tab) calls the same cycle as the chip click. `next=False` (Shift+Tab) cycles to the previous under-constrained entity. It returns True and does not move focus.
   - The GL child is GPU-owned (`kenforma/ui/gl/`). UI does not edit that file. The viewport already installs itself as that child's event filter. The filter accepts `Key_Tab` and `Key_Backtab` under the same condition and runs the same cycle. Otherwise it returns False and Qt traverses focus as it does today.
   - When the report is missing, stale, or has no under-constrained entity, both hooks leave Tab and Shift+Tab on focus traversal.
   - Test: a Qt-free predicate `tab_cycles(report, generation, current_generation)` is true only for a current report that has an under-constrained entity. The cycle function covers both directions.

7. Conflicting list and remove. When the chip's sketch has one or more findings with code `conflicting`, a list under the chip is titled the exact string `{N} conflicting` (for example `1 conflicting`). Each row is the stable label plus Remove. Esc closes the list and writes nothing. A sketch that is over-constrained only by redundant constraints shows `Over-constrained`, red entities, and no list. Tests assert those exact strings, alongside the three chip strings.

   Kernel ruling: option B. Option A is rejected. Matching counts can still pair the wrong call across `if` / `else` branches, so Remove never counts `sk.constrain` arguments.

   `Sketch.constrain` records a source origin on each constraint as it is registered. Start and end come from `inspect.getframeinfo(sys._getframe(1)).positions` (`lineno`, `end_lineno`, `col_offset`, `end_col_offset`). That is not a parse of the file at run time. Columns are UTF-8 byte offsets, not Python character indexes.

   | Field | Meaning |
   |---|---|
   | file | Compile filename, below |
   | line | 1-based start line |
   | column | 0-based UTF-8 byte offset of the call start on that line |
   | call index | Left-to-right index of `sk.constrain` on that start line, derived from the byte column |
   | end line | 1-based end line |
   | end column | 0-based UTF-8 byte offset of the call end |
   | span digest | SHA-256 hex of the UTF-8 bytes of the executed call span. Not a model hash |

   `execute_kenforma_source` (`kenforma/units/__init__.py`) compiles the string it was given and does not register it with `linecache`. `linecache` has no text for `'<unsaved>'` and returns disk text for a saved file, which is not the buffer the runner compiled. The digest is taken from that executed string. The source map is a `contextvars.ContextVar`, not a module dict. `execute_kenforma_source` sets it with a token and calls `reset(token)` in `finally`. A nested exec, including a nested `insert` under the same compile filename, sets its own token, and the reset restores the outer text. A map that removed the key on return would leave the outer run's later constraints with no source. The `finally` also clears the variable when the exec raises, so a failed run leaves nothing for the next run or another tab. `constrain` hashes the text that variable holds. If it does not hold this filename, `origin` stays unset.

   Character indexes, for the editor only. `KenformaEditor.replace_spans` takes Python `str` indexes and converts those to QScintilla bytes itself. U2 converts the origin's byte columns to `str` indexes before building an edit, and does not pass byte offsets to `replace_spans`. On one line, the character column is `len(line.encode('utf-8')[:byte_col].decode('utf-8'))`. Start and end convert independently, so a multi-byte character inside the call does not shift the end. The buffer index adds the character length of the preceding lines, keeping line endings. The digest stays on the UTF-8 bytes of the executed span, `source.encode('utf-8')[byte_start:byte_end]`, not on a re-encoded character slice and not on `linecache`.

   A recorded byte column that lands in the middle of a character, or past the end of the buffer, is the changed-line refusal. The conversion does not raise `UnicodeDecodeError` or `IndexError`. `test_stale_byte_column_refuses` covers both, and the buffer is unchanged.

   The open document is the filename the runner compiled the editor buffer under, compared as a string. It is not a resolved path and not the default `'<kenforma>'` of `execute_kenforma_source`.

   - Unsaved buffer (`_file_path is None`): `_run` calls `runner.run_source(source)`, whose `file_path` default is `'<unsaved>'`. `execute_kenforma_source` compiles with `filename='<unsaved>'`. `origin.file` for this document is `'<unsaved>'`.
   - Saved buffer: `_run` calls `runner.run(str(self._file_path), source=source)`. The compile filename is that same string. `origin.file` for this document is `str(self._file_path)`.

   Test: an unsaved buffer whose constraint was recorded under `'<unsaved>'` is this document, and Remove does not refuse it as another file.

   The same `(file, line, column, call index)` on two constraints means one shared call site. A loop or a comprehension repeats one site. One `sk.constrain(e1, e2)` is also one site. The end position and the digest do not split a shared site. The loop sentence is only for a loop or a comprehension. A multi-argument call uses `Can't remove this constraint: that call registers several constraints. Nothing was changed.`

   `ConstraintExpr` gains `origin = field(default=None, compare=False, repr=False)`. It is not an input to `part_geometry_hash`, the sketch `to_dict` cache payload, or the solver warm-start key. `copy.copy`, `copy.deepcopy`, and `pickle` round-trip keep it. `Part.undo()` deep-copies features, so an undo after a later feature restores constraints with equal origins. Every rebuild passes the origin on: `ConstraintExpr.__eq__`, `_trim._substitute`, and U7's `_extend` / `_split` when those exist. Registering the same `ConstraintExpr` object twice stores a copy on the second registration, so the two origins do not overwrite each other. An unset origin refuses with `ORIGIN_UNSET`: `Can't remove this constraint: its source was not recorded. Nothing was changed.`

   Remove finds the call in the editor buffer by the character indexes of `(line, byte column)` and `(end line, end byte column)`. The span runs through the call's end.

   - When that call is its own expression statement, Remove deletes the whole statement. A statement that occupies its lines alone takes its trailing newline with it, so no blank line is left. A statement that shares its line takes the adjacent `;` separator with it, and the neighbouring statement stays. `sk.constrain(a); sk.constrain(b)` loses one call and one semicolon.
   - Anything else refuses, including `c = sk.constrain(...)`. The sentence is `Can't remove this constraint: the call is not its own statement. Nothing was changed.` The buffer is unchanged.
   - No `ast.Call` at that point refuses with the changed-line sentence. Remove does not search the buffer for a matching line.

   Test: a call that spans several lines, and is its own statement, is deleted through its end position. The lines around it join with no blank line left.

   Remove refuses, writes nothing, and says why:

   - Shared call site, a loop or a comprehension: `Can't remove this constraint: several constraints share this call, from a loop or a comprehension. Nothing was changed.`
   - Multi-argument call: `Can't remove this constraint: that call registers several constraints. Nothing was changed.`
   - Helper or another file: `origin.file` is not the compile filename above, or the line is outside the sitting sketch function. `Can't remove this constraint: the call is in a helper or another file. Nothing was changed.`
   - Call moved: no `ast.Call` at the character index of `(line, byte column)`, including a line pushed down by an insert above, a byte column that splits a character, or a column past the end of the buffer. `Can't remove this constraint: that line has changed since the sketch was run. Nothing was changed.` Remove does not search the buffer for a matching line. Those two column cases do not raise.
   - Span digest mismatch, including an edit on a later line of a multi-line call. The named message is `CALL_SPAN_CHANGED`: `Can't remove this constraint: the call changed since the sketch was run. Nothing was changed.`
   - Origin unset: `ORIGIN_UNSET`, `Can't remove this constraint: its source was not recorded. Nothing was changed.`

   Decision 5. `tests/test_ui_sketch_dof.py` pins each of these with `==` on the quoted literal. The assert does not compare against an imported constant. `{N} conflicting` and `{name}: {dof} DOF left` stay exact asserts beside the three chip strings. The pins added here are the pending text, the stop line, and the six Remove refusals:

   - `chip == 'DOF pending'`
   - `status == 'DOF check stopped after 200 ms. Click the chip to finish it.'`
   - `refusal == "Can't remove this constraint: several constraints share this call, from a loop or a comprehension. Nothing was changed."`
   - `refusal == "Can't remove this constraint: that call registers several constraints. Nothing was changed."`
   - `refusal == "Can't remove this constraint: the call is in a helper or another file. Nothing was changed."`
   - `refusal == "Can't remove this constraint: that line has changed since the sketch was run. Nothing was changed."`
   - `refusal == "Can't remove this constraint: the call changed since the sketch was run. Nothing was changed."`
   - `refusal == "Can't remove this constraint: its source was not recorded. Nothing was changed."`

   Before `replace_spans`, Remove hashes the UTF-8 bytes of the editor slice between the character indexes of the recorded start and end, and compares that hex to the digest taken from the executed string. A mismatch returns `CALL_SPAN_CHANGED` and does not call the writer. The buffer stays byte-identical. This is what catches an interior edit of a multi-line call, where the start line still holds `sk.constrain`. Test: a call written on more than one line, with a character changed inside the span and not on the first line, refuses with `CALL_SPAN_CHANGED` and does not write. A one-line call uses the same digest.

   When the origin is unique, the file is the compile filename, the line is inside the sitting sketch, the call is its own statement, and the span digest matches, Remove deletes that statement. A second `sk.constrain` on the same line, with the next call index, stays. The 12 mm distance on its own line is the statement that goes. The reparsed sketch is no longer `OVERCONSTRAINED` from that pair. The write is one edit passed to `replace_spans`, below. Then `_run_now()`, which solves inside `_check_sketch` and does not diagnose. Remove and that `_run_now` → `load_part` are one request on the new sketch, as item 8. It is never a first request on the old sketch. When the sketch has at most `DOF_AUTO_DIAGNOSIS_MAX_ENTITIES` drawn entities, that request runs to completion, the same as a chip click. Above the constant, Remove does not request one, and it still bumps the generation. There is no row downdate.

   Named tests from Kernel comment 5846875319. `tests/test_sketch_origin.py` holds the kernel cases. `tests/test_ui_sketch_dof.py` holds the Remove cases.

   1. `test_loop_shared_site_refuses`. A loop, and a comprehension. The loop sentence. The buffer is unchanged.
   2. `test_helper_refuses`. A same-file helper, and an imported module. The helper sentence. The buffer is unchanged.
   3. `test_if_branch_counts_match_mapping_would_be_wrong`. Two branches with equal `sk.constrain` counts. Remove deletes the call that ran. Counting arguments would have deleted the other branch. The surviving call is byte-identical.
   4. `test_stale_file_refuses`. A line inserted above uses the changed-line sentence. A character changed off the first line of a multi-line call uses `CALL_SPAN_CHANGED`. The buffer is unchanged in both.
   5. `test_remove_happy_path_untouched_lines_byte_identical`. Every byte outside the removed statement is unchanged.
   6. `test_remove_multiline_call_happy_path`. The digest matches, the whole span is deleted, and the rest is byte-identical.
   7. `test_origin_survives_copy_deepcopy_pickle_undo`. `copy`, `deepcopy`, and `pickle` keep the origin. `Part.undo()` after a later feature restores a sketch whose constraints carry equal origins.
   8. `test_origin_not_in_hashes`. The same sketch with origins stripped, or shifted, has the same `part_geometry_hash` and the same `to_dict`.
   9. `test_non_ascii_before_call`. A `'°'` (U+00B0, one character, two UTF-8 bytes) stands before the call. It remains. The call is deleted. The edit passed to `replace_spans` uses Python `str` indexes. The same test puts a `'°'` inside an argument of the call. Start and end columns convert independently, the digest matches the executed span, and Remove deletes that call. `test_stale_byte_column_refuses` is the mid-character and past-the-end case above.

8. Diagnosis is on demand, and a small sketch still refreshes. Full DOF diagnosis is `entity_dof` plus the conflicting / redundant split. It does not run inside `ConstraintSolver.solve`, `Sketch.degrees_of_freedom`, `Sketch.summary`, `Sketch.__repr__`, or `paintEvent`. `solve`, `summary`, and `__repr__` keep the count estimate. A committed stroke, a committed constraint, `load_part`, and Remove do not call `entity_dof` on their own stack. A `QThread` does not remove the cost: building the Jacobian holds the GIL while a row is compiled. The entity gate below is what keeps a large sketch off the UI thread until the user asks. The worker is only a way to deliver a finished report.

   `DOF_AUTO_DIAGNOSIS_MAX_ENTITIES = 24`. The count is drawn entities on the sitting sketch: lines, circles, arcs, and ellipses. Points, the origin, and constraints are not in the count. Item 9's diagnosis budget is a cold first diagnosis inside 200 ms. Cold means a fresh process, with no earlier diagnosis in that process, and with sympy's cache cleared. The budget is judged at p95. The largest rectangle sketch inside that budget is 24 lines (6 rectangles). Kernel's truly cold per-row `lambdify` measurement of that sketch is 134 ms median / 185 ms p95. A 48-line rectangle sketch is 48 drawn entities and is over the budget: cold 240 ms median / 264 ms p95, a rebuilt sketch after a stroke 225 ms median / 277 ms p95, and warm 86 ms median / 94 ms p95. The old 0.17–0.19 s figure for those 48 lines is a WARM measurement, taken after a 24-line run in the same process. It does not set the constant. A 48-line coincident chain is about 338 ms cold. Warm timings depend on sympy's default 1000-entry cache. 100 lines is 0.220 s warm, so it is over the budget. A 24-line rectangle sketch is 24 of these drawn entities, so the constant is 24. Phase 2 may raise N only on measured evidence, with the `entity_dof` rewrite and the per-kind compiled cache, on a cold run and ideally on a slower machine. Main's dense `entity_dof` takes about 80 s at 48 chain lines, so phase 2 needs the rewrite regardless.

   Selects a sketch, in sketch mode. Sketch mode means the overlay is sitting on a plane: `KenformaViewport.sketch_plane` is set. Selecting a sketch is placing that overlay, from View ▸ Sketch on Plane: a reference plane (XY, XZ, or YZ), Pick a Face, or On Selected Face. The sketch is the last `@part.sketch` on that plane or named face, the one `overlay_entities` reads. A click on a line, point, circle, arc, or ellipse selects that entity for a constraint or a trim. It does not select the sketch, and it does not request a diagnosis. A feature-tree row click does not select a sketch either. It only marks the feature the gizmo would drag.

   At or under `DOF_AUTO_DIAGNOSIS_MAX_ENTITIES`, selecting that sketch requests a full diagnosis, and so does a `load_part` that is not the tail of a stroke, a constraint, or Remove (F5 and auto-run). A committed stroke, a committed constraint, or Remove, plus its own debounced rerun, is one request on the new sketch. The rerun is `_run_now` → `load_part`. The request is issued after that rerun. It is never a first request on the old sketch, and it is never two requests. Select, a standalone `load_part`, and the post-rerun request for a stroke or a constraint are the automatic requests. They run under the 200 ms between-phase stop and under the generation drop. The one request for Remove runs to completion, as a chip click does. Above the constant, none of those start a diagnosis. The chip stays `DOF pending` until the user clicks it. There is no incremental update. An SVD has no cheap row downdate, and with the numeric Jacobian a full diagnosis is what the tests pin.

   A chip click, including on a sketch above the constant, runs the diagnosis to completion. The 200 ms stop does not apply to a click or to Remove. The generation drop still applies to both: a newer request drops an older report.

   The clock is checked between rows and between phases of an automatic request only. A started SVD finishes. One LAPACK call cannot be cut off. A chip click and Remove do not consult that clock. Main's `entity_dof(sketch)` takes no deadline and no cancel argument. Main has no stop hook. This fold names the hook `entity_dof(sketch, *, should_stop=None)` and checks it between Jacobian rows and between findings constraints. A stop returns a partial report (`complete` false, `constraints_processed` set) and does not raise to the caller. A clock check between rows was measured to stop within 0.3–6.6 ms of the deadline. The residual build `_labeled_residuals` has no check inside it. The 52 ms residual build at 48 chain lines has no check inside. Diagnosis and the benchmark pin BLAS to one thread with `threadpoolctl`. Kernel's saved rerun, one thread, is 0.35 ms at 48², 5.64 ms at 200², and 26.5 ms at 400². The same 48×48 SVD with the default thread count took 49.1 ms. Those four figures are the saved SVD timing.

   When a between-phase check on an automatic request finds the 200 ms already spent:
   - The chip reads `DOF pending`. It does not read `Fully constrained`.
   - Strokes keep the colours of the last completed report. With no completed report, they stay active teal.
   - The status bar reads `DOF check stopped after 200 ms. Click the chip to finish it.`
   - The conflict list stays closed.

   A sketch above the constant that has not been clicked leaves that status line as it was. A chip click after a stop runs to completion and then shows the real chip text.

   Every sketch-changing event bumps a generation integer, whether or not it starts a request. The events are selecting the sketch, a committed stroke, a committed constraint, Remove, and every `load_part` (F5, auto-run, and `_run_now`). The bump is made above the constant too, where no request starts, so a stale report can never look current. `paintEvent` colours and `tab_cycles(report, generation, current_generation)` read a report only when the generation it carries is the current one. A request carries the generation it started under. An older generation is dropped and does not change the chip, the colours, or the list. The stroke, the constraint, or Remove bumps the generation, and its own `load_part` bumps it again. Those two bumps still produce one request. That request carries the generation after the `load_part` bump, and it diagnoses the new sketch.

   Tests:
   - `test_auto_diagnosis_at_or_under_max_entities`. A sketch with `DOF_AUTO_DIAGNOSIS_MAX_ENTITIES` drawn entities, and one with fewer. Selecting the sketch and a standalone `load_part` each finish with real chip text, not `DOF pending`. A committed stroke, a committed constraint, and Remove each do the same, as one request issued after their own debounced rerun, on the new sketch.
   - `test_above_max_entities_stays_pending_until_click`. One drawn entity more than the constant. Selecting the sketch, a committed stroke, a committed constraint, `load_part`, and Remove each leave the chip `DOF pending` and do not call `entity_dof`. Each of those events still bumps the generation. The chip click then runs to completion.
   - `test_automatic_stop_at_200ms_click_completes`. The fake clock is past 200 ms. An automatic request stops. The status bar is `DOF check stopped after 200 ms. Click the chip to finish it.` and the chip is `DOF pending`. A chip click then runs to completion, and the chip shows the real text.
   - `test_select_bumps_generation_above_limit`. Above the constant, selecting the sketch bumps the generation and starts no request. A report from the previous generation is not current.
   - `test_stroke_bumps_generation_above_limit`. The same for a committed stroke.
   - `test_constraint_bumps_generation_above_limit`. The same for a committed constraint.
   - `test_remove_bumps_generation_above_limit`. The same for Remove.
   - `test_load_part_bumps_generation_above_limit`. The same for `load_part`.
   - `test_stroke_and_rerun_is_one_request_on_the_new_sketch`. A stroke plus its own debounced `_run_now` → `load_part` issues one request, after the rerun, on the new sketch. Nothing diagnoses the old sketch.
   - `test_constraint_and_rerun_is_one_request_on_the_new_sketch`. The same for a committed constraint.
   - `test_remove_and_rerun_is_one_request_on_the_new_sketch`. The same for Remove. That one request runs to completion.
   - A Qt-free test feeds an older generation and asserts the cached report is unchanged. A second Qt-free test holds a report in flight, then applies a `load_part` above the constant: the generation has moved, the in-flight report is dropped, and it does not become the current report. `solve`, `summary`, and `__repr__` do not call `entity_dof`.

9. Benchmark. The measurement is a constrained sketch. An unconstrained 200-line sketch builds a Jacobian with no rows. `hierarchical.py` skips the SVD when `m == 0`. That run is about 0.02 s, and it is not this benchmark.

   The algorithm is per-row gradients over each row's own symbols, compiled with `lambdify`. Each row touches at most 4 to 8 symbols. It replaces `constraint_jacobian`'s dense path, which calls `sp.diff` and `subs` for every row against every free column (96×96 at 48 lines). One `lambdify` per row, with no per-kind cache, fed into main's `_entity_dof_report`, matches main at 24 and 48 lines: `by_id`, `total_dof`, and `status` are equal.

   The second hotspot is `residual_is_inactive` (`hierarchical.py`). It calls `expr.subs` on the full substitution dict and, for every satisfied row, builds a fresh `constraint_jacobian([expr])` row. Alone that measured 3.17 s at 48 lines, 26.0 s at 100 lines, and 201.4 s at 200 lines. The fix is the same compiled gradient, inside `constraint_jacobian`, so both callers get it. `residual_is_inactive` evaluates the residual with that compiled function instead of `expr.subs` on the full dict, and it does not differentiate a row the diagnosis already compiled.

   A compiled cache keyed by constraint kind, not by row, is a follow-up. It is not this unit. Without it, Kernel's prototype on a loaded box, one BLAS thread, median of three, is:

   | Sketch | Main `entity_dof` | Per-row `lambdify` |
   |---|---|---|
   | 24 lines (6 rectangles) | 1.97 s | 0.046 s |
   | 48 lines (12 rectangles) | 14.29 s | 0.096 s |
   | 100 lines (25 rectangles) | 174.4 s | 0.220 s |
   | 200 lines (50 rectangles) | about 25 min | 0.842 s |
   | 50-line chain, 149 constraints | 129.8 s | 0.237 s |

   The per-row column depends on sympy's default 1000-entry cache. Those figures are not a cold first diagnosis, and they do not set N.

   The rectangle benchmark is 48, 100, and 200 lines. The 48-line sketch is 12 fully constrained rectangles. The 100-line sketch is 25. The 200-line sketch is 50. There is no padded 50-line rectangle. The 50-line chain in the table above is a different sketch (149 constraints) and is not the N fixture. The N fixture is 24 lines (6 rectangles). Each rectangle size times `entity_dof` and `ConstraintSolver.solve` with `time.perf_counter`. The median of three is reported. N is not that median. BLAS is pinned to 1 thread with `threadpoolctl` for every timing and for diagnosis itself.

   N is the largest rectangle sketch whose cold first diagnosis finishes within 200 ms on the box. Cold means a fresh process, with no earlier diagnosis in that process, and with sympy's cache cleared, judged at p95. A warm median can admit a sketch whose first diagnosis runs over. Warm timings depend on sympy's default 1000-entry cache. On Kernel's box the truly cold 48-line per-row `lambdify` run is 240 ms median / 264 ms p95, so 48 lines is over the budget. A rebuilt sketch after a stroke is 225 ms median / 277 ms p95. Warm is 86 ms median / 94 ms p95. The old 0.17–0.19 s figure is a WARM measurement, taken after a 24-line run in the same process. It does not set N. The 24-line rectangle sketch is inside the budget (cold 134 ms median / 185 ms p95), so N is 24 lines. A 48-line coincident chain is about 338 ms cold. 100 lines is 0.220 s warm, so it is above N. That 24 is `DOF_AUTO_DIAGNOSIS_MAX_ENTITIES` in item 8. The constant counts drawn entities, and each line of this rectangle benchmark is one. 48 lines stays a benchmark size and the hang-guard size. It is not the constant. Phase 2 may raise N only on measured evidence, with the `entity_dof` rewrite and the per-kind compiled cache, on a cold run and ideally on a slower machine. Main's dense `entity_dof` takes about 80 s at 48 chain lines, so phase 2 needs the rewrite regardless. Above N the chip stays `DOF pending` until a click, as item 8.

   Hang guard, and it fails on main's dense Jacobian:
   - A constrained 48-line sketch must finish `entity_dof` in under 2 s. The prototype is 0.096 s. Main is 14.3 s on the rectangle fixture. Main's dense `entity_dof` takes about 80 s at 48 chain lines, so phase 2 needs the rewrite regardless. The 48-line hang guard is not `DOF_AUTO_DIAGNOSIS_MAX_ENTITIES`.
   - Doubling the line count multiplies that time by at most 5, checked at 24 lines against 48. The prototype is 2.1×. Main is 7.3×.
   - The guard aborts at 30 s and fails. It does not start a 100-line or 200-line SVD on the dense path.

   The 48, 100, and 200 line timings, and the cold measurement of N at 24 lines, run on the per-row path and only after the 48-line hang guard passes. Until then the plain tier does not collect them, and phase 2 does not launch the dense 200-line SVD. The plain tier is `pytest tests -n 4 -m "not occ and not gpu and not display and not latex"`. The long sizes carry a mark that expression excludes. A chip path that runs a full diagnosis from `solve` or `__repr__` does not meet this item.

10. Kernel split (9d). Findings carry a code, `conflicting` or `redundant`, and tests assert the code. One finding per constraint. A coincident constraint is two residual rows and one finding.

    The literal rule (Δ in metres)² / (2 · target), compared with `1e-6` m, is false. Under that reading `1 * inch` against `1.001 * inch` is 1.27e-8 m and `10 * mm` against `10.01 * mm` is 5e-9 m, so both read `redundant`.

    Let r_i be the row value and D the diagonal of scale factors. A constraint set is `conflicting` when the scaled residual, projected onto the left nullspace of the scaled Jacobian, exceeds τ:

    ‖Ũ₀ᵀ (D r)‖ > τ

    Ũ₀ is the left nullspace of D·J from that one SVD. τ = max(1e-9 m, 1e-9 × the sketch's bounding-box diagonal), with the diagonal in metres. The dependence cut stays the 1e-9 left-nullspace weight. It is not τ. A satisfied inequality hinge dropped by `residual_is_inactive` is not a row of D·J.

    Both the projection and the scaling are required. Without the projection, the per-row metre residual is non-zero for every unsatisfied row, so a duplicate reads as a conflict: duplicate `10 * mm` authored at 11 mm is 1.05e-3 m, and a duplicate `equal` is 2.07e-2 m. With the nullspace of the unscaled J applied to the scaled residuals, a genuine redundancy reads as a conflict: `length` 40, `length` 40, and `equal` on a skewed rectangle projects to 1.72e-6 m. The nullspace of D·J projects that case to 1.98e-19 m.

    t_i is the target length when the row has one, otherwise the current geometry length, and 1 m when that length is about 0. Squared-form rows are divided by 2·t_i. Rows already in metres are left alone.

    | Rows | Scale |
    |---|---|
    | coincident, horizontal, vertical, radius, equal of two radii, fixed_point, midpoint, concentric, horizontally_symmetric, vertically_symmetric, length_difference, centered, above, left_of, taller when the hinge is already a length, one-line `sk.angle(L) == θ` (`dy·cos θ − dx·sin θ`, metres), inside's linear hinge `ra + clearance − rb`, on_curve parametric and explicit rows (`px − x(t)`, `py − y(t)`) | 1 |
    | length, distance, circle–circle tangent, the squared row of inside | 1 / (2 · target). The circle–circle target is r1 + r2. The inside target is the outer radius minus the inner radius minus the clearance. |
    | equal of two lines, length_ratio, circle–line tangent, on_curve of a circle, taller of two lines at zero delta | 1 / (2 · t_i) |
    | two-line angle, parallel, perpendicular, symmetric, on_curve of a line | 1 / (2 · t_i). The row is a length². |
    | equal_point_line_distance | 1 / (t_a · t_b). The row is degree 3. A factor about 0 is replaced by 1 m. |
    | equal_angle | 1 / (t_a · t_b · t_c). The row is degree 4. A factor about 0 is replaced by 1 m. |

    The implicit `on_curve` row, `g(px/s, py/s)`, is in the curve's ambient units. This unit does not assign it a scale, and no code test asserts a conflicting or redundant finding for it.

    Kernel's projections, τ = 1e-9 m at an 11 mm bounding box. Tests pin these authored positions. `1 * inch` against `1.001 * inch` drawn at 25.4 mm solves `CONVERGED` (rms 9.13e-7); authored at 11 mm it does not. The solve-status lines below are for the 11 mm geometry.

    | Pair | ‖Ũ₀ᵀ (D r)‖ | Code |
    |---|---|---|
    | 10 mm / 12 mm | 1.41e-3 | conflicting. Solve does not converge. |
    | 1 mm / 1.2 mm | 1.41e-4 | conflicting. Solve does not converge. |
    | 1 in / 1.001 in | 1.80e-5 | conflicting. Solve does not converge at 11 mm. |
    | 10 mm / 10.01 mm | 7.07e-6 | conflicting. Solve on main reports converged. The chip follows `entity_dof`. The runner warning follows `system_status`. |
    | 10 / 12 / 12 | 1.68e-3 | both 12 mm constraints conflicting. |
    | 10 mm / 10.0005 mm | 3.54e-7 | conflicting. A flat 1e-6 m would miss it. |
    | 5 m / 5.000001 m | 7.07e-7 | conflicting. τ at a 5 m diagonal is 5e-9 m, so this still exceeds τ. A flat 1e-6 m would miss it. The projection is the same at 5.0 m and at 5.1 m. |

    Every genuine redundancy Kernel built is at or below 4e-17 m: duplicate distance at 10 mm, at 1 in, and a duplicate 5 m distance authored at 5.1 m (4e-17 m, not exactly on target, where the residual would be 0); duplicate `equal`; length / length / equal (1.98e-19 m); a duplicate with 1e-12 m of authored noise (1.1e-28 m). Those stay `redundant`. A duplicate `equal` still converges. The distance projections do not depend on where the pair is drawn. Pinning a position matters for the solve-status assertion: `1 * inch` / `1.001 * inch` converges when drawn at 25.4 mm and does not at 11 mm.

    A constraint is later when the rank of its rows, added to the rows of every constraint registered before it, grows by less than its row count. Rank uses the 1e-9 cut. Registration order is `sketch.constraints` order. The code is the projection above, of that constraint against the independent rows registered before it. This is not a smallest suffix. A suffix of the dependent set flags constraints that depend on nothing earlier, and a left-nullspace basis is not unique, so "dependency group" is not a rule.

    The over-constrained fixture is exactly `L = sk.line(a, b)`; `horizontal(L)`; `horizontal(L)` again; `vertical(L)`; `coincident(a, b)` joining L's own endpoints; no fixed point. Points stay named `a` and `b`. The test pins `a = (0, 0)` and `b = (0.3, 0.2) mm`. The greedy rule flags the second horizontal and the coincident as `redundant`, and does not flag the vertical. At that pin the projections are 1.33e-20 m and 1.19e-19 m, both at or below 2e-18 m. At `b = (11, 0.5) mm` they are 3.73e-20 m and 2.17e-18 m, still `redundant`. The status is `Over-constrained`. There is no conflict list. Horizontal and vertical on one line already force a zero-length line, so this is a rank demo, not a realistic sketch. A different coincident flags only the second horizontal: `coincident(L.end, M.start)` onto another line, `coincident(L.start, sk.origin)`, or `coincident(c, L)` (a point on the line builds no rows). `10 * mm`, then `12 * mm`, then `12 * mm` again flags both 12 mm constraints as `conflicting` and does not flag the 10 mm constraint. One finding per constraint. Coincident is two rows and one finding.

    Labels look like `distance(A,B) == 12 mm` and `horizontal(L1)`, built from kind, entity names, and the value when two findings would otherwise share a label. Tests do not match prose sentences.

    `Sketch.degrees_of_freedom()` stays the count estimate. `solve`, `summary`, and `__repr__` call that estimate and do not call `entity_dof`. The estimate may be negative. `entity_dof` may return `total_dof == -1` when the Jacobian cannot be ranked. The chip stays blank in that case. The runner does not read `-1`, and does not read a negative estimate, as the over-constrained signal.

    The runner warning reads `SolveResult.system_status`. For `10 * mm` against `12 * mm`, `SolveResult.status` is `UNDERCONSTRAINED` and `system_status` is `OVERCONSTRAINED`. The warning fires on `system_status`.

    When the numeric solve returns finite positions, `entity_dof` runs there. `provisional` is true when `SolveResult.converged` is false. A non-finite solve falls back to the authored positions and is provisional. The chip, the colours, and the conflict list follow that report. The runner warning follows `system_status`. They may disagree. Horizontal on L1, vertical on L2, and perpendicular, on lines that are already skewed, converges, so the diagnosis is at the solved positions: `OVERCONSTRAINED`, `total_dof` 6, and `perpendicular(L1,L2)` is `redundant`. Solve's `system_status` is `OVERCONSTRAINED`. Neither side overwrites the other.

    A free curve's `{name}_t` column counts in `total_dof`. The chip can read `1 DOF left` while every entity is `UNKNOWN`, so the jump set is empty and a click does nothing.

    A rectangle of four lines sharing corners, both directions horizontal or vertical, one corner fixed, height constrained, width not constrained, has `entity_dof().total_dof == 1`. That assertion is on `entity_dof`, not on `degrees_of_freedom()`. A free line has `entity_dof().total_dof == 4`. `tests/test_sketch.py` keeps origin-only `degrees_of_freedom() == 2`. `tests/test_sketch_trim.py` keeps the estimate deltas.

Out of scope: AIDL consume, new constraint kinds, arc angle columns, the singular-geometry false readings, a camera animation, a new command or palette row, and rescoring the matrix.

## Implementation plan

Kernel, `sketch/`, `solver/`, and the executed-source map in `units/` (seat 1):

- `kenforma/units/__init__.py` — `execute_kenforma_source` publishes the string it compiles in a `contextvars.ContextVar`. It sets the variable with a token and calls `reset(token)` in `finally`, including after a raise and after a nested `insert` under the same filename. The reset restores the outer text. This is not a `linecache` write and not a module dict. A missing value leaves `origin` unset.
- `kenforma/solver/config.py` — a frozen finding type: `code` (`conflicting` | `redundant`), `label`, and the constraint's origin (file, line, column, call index, end line, end column, span digest). Hang the list on `EntityDofReport`. No count-matching field. The digest is not a hash input.
- `kenforma/solver/solver.py` — in `_entity_dof_report`, split rows with the greedy rank test from item 10. A constraint whose rows add less rank than their row count, given everything registered earlier, is later. Its code is ‖Ũ₀ᵀ (D r)‖ against τ = max(1e-9 m, 1e-9 × the bounding-box diagonal), using the left nullspace of D·J. `solve` does not call `entity_dof`. Entity `OVERCONSTRAINED` painting is unchanged for both codes. There is no incremental factor update. This fold adds the stop hook `entity_dof(sketch, *, should_stop=None)`, checked between Jacobian rows and between findings constraints. A stop returns a partial report (`complete` false, `constraints_processed` set) and does not raise to the caller. Main's `entity_dof(sketch)` has no deadline and no cancel argument. Main has no stop hook. `_labeled_residuals` has no check inside it. The 52 ms residual build at 48 chain lines has no check inside.
- `kenforma/solver/hierarchical.py` — `constraint_jacobian` takes each row's gradient over that row's own symbols and compiles it with `lambdify`, one function per row. `residual_is_inactive` uses that compiled value instead of `expr.subs` on the full dict, and it does not build a second Jacobian row. The clock is checked between rows and between phases. A clock check between rows was measured to stop within 0.3–6.6 ms of the deadline. A started SVD finishes. BLAS is pinned to 1 thread with `threadpoolctl`. A compiled cache keyed by constraint kind is a follow-up, not this change. The consistency helper sits next to `_redundant_row_indices` if it belongs there.
- `kenforma/sketch/_sketch.py` — `constrain` reads start and end from `inspect.getframeinfo(sys._getframe(1)).positions` and hashes the executed span from the `ContextVar`. `degrees_of_freedom` stays the count estimate. `summary` and `__repr__` do not diagnose.
- `kenforma/sketch/_base.py` — `origin = field(default=None, compare=False, repr=False)` on `ConstraintExpr`. `__eq__` passes it through. Copy, pickle, and undo keep the end position and the digest. Hash inputs and `to_dict` leave both out. A second registration of the same object stores a copy.
- `kenforma/sketch/_trim.py` — `_substitute` passes `origin` on. U7's `_extend` / `_split` do the same when those exist.
- Tests: `tests/test_entity_dof.py` pins the small-sketch pairs at 11 mm (`1 mm` / `1.2 mm`, `1 in` / `1.001 in`, `10 mm` / `10.01 mm`, `10 mm` / `10.0005 mm`). `5 m` / `5.000001 m` is the conflicting pair. The redundant 5 m duplicate is authored at 5.1 m, so its residual is 4e-17 m rather than 0. Both 12 mm constraints on a 10/12/12 triple are `conflicting`. The over-constrained fixture in that file is exactly `L = sk.line(a, b)`; `horizontal(L)`; `horizontal(L)` again; `vertical(L)`; `coincident(a, b)` joining L's own endpoints; no fixed point. It pins `a = (0, 0)`, `b = (0.3, 0.2) mm`, flags the second horizontal and the coincident as `redundant` (projections at or below 2e-18 m), does not flag the vertical, has no conflict list, and the status is `Over-constrained`. No test asserts a code for an implicit `on_curve`. Genuine redundancies stay at or below 4e-17 m. Also the rectangle `total_dof == 1`, the free-curve column, and the skewed H/V/perpendicular disagreement. `tests/test_sketch_origin.py` holds the kernel side of the nine named tests in item 7, plus `test_stale_byte_column_refuses`. The 48-line hang guard lives with the kernel tests, pins BLAS to 1 thread, and aborts at 30 s. `tests/test_sketch.py` keeps origin-only `degrees_of_freedom() == 2`. `tests/test_sketch_trim.py` keeps the estimate deltas.

UI, `ui/` except `ui/gl/` (seat 5):

- `kenforma/ui/sketch_status.py` — chip text from a report, including `DOF pending`. Per-entity colour key from `EntityDof.state`. Drop the old three words.
- `kenforma/ui/sketch_dof.py` — new, no Qt. `DOF_AUTO_DIAGNOSIS_MAX_ENTITIES = 24` lives here. `next_underconstrained` in both directions, `tab_cycles`, conflict-list rows, `CALL_SPAN_CHANGED`, `ORIGIN_UNSET`, the byte-column to `str` index conversion, and `remove_constraint` returning one `replace_spans` edit or a `Refusal`. A byte column that splits a character, or runs past the buffer, returns the changed-line `Refusal` and does not raise. The span is the statement whose `ast.Call` sits at the character index of `(line, byte column)`, through the character index of the end. A shared site, a multi-argument call, a helper, another file, a missing call, an unset origin, a digest mismatch, or a call that is not its own statement returns a `Refusal` and leaves the source byte-identical. The open-document check uses `'<unsaved>'` or `str(self._file_path)`, as item 7. No argument counting.
- `kenforma/ui/sketch_overlay.py` — per-entity pens in `_draw_sketch_entities`; chip text; list painted under the chip; hit rectangles for the chip and each Remove. `paintEvent` only reads a cached report whose generation is current. It does not diagnose.
- `kenforma/ui/viewport.py` — chip click and Remove hit-testing. A click on `DOF pending` requests a full diagnosis and runs it to completion, including a sketch above `DOF_AUTO_DIAGNOSIS_MAX_ENTITIES`. A click on `{N} DOF left` jumps. Selecting a sketch above the constant does not diagnose. `focusNextPrevChild` and the existing GL-child event filter take Tab and Shift+Tab only while `tab_cycles` is true. `ui/gl/` stays untouched. The generation counter lives here, and so does the between-phase stop, which applies only to automatic requests. Every sketch-changing event bumps the generation, including above the constant, where no request starts: selecting the sketch, a stroke, a constraint, Remove, and every `load_part`. A stroke, a constraint, or Remove plus its own debounced rerun is one request on the new sketch, issued after `_run_now` → `load_part`, never a first request on the old sketch.
- `kenforma/ui/mainwindow.py` — Remove calls `KenformaEditor.replace_spans` with one edit, then `_run_now()`. It does not call `setText`. Esc clears highlight and list before the existing stroke cancel. `_run_now` solves and does not diagnose. At or under `DOF_AUTO_DIAGNOSIS_MAX_ENTITIES`, selecting a sketch and a standalone `load_part` request a full diagnosis. A committed stroke, a committed constraint, or Remove, plus its own `_run_now` → `load_part`, is one request on the new sketch, never a first request on the old sketch. Select, a standalone `load_part`, and the post-rerun request for a stroke or a constraint are automatic and can stop at 200 ms. A chip click and the one Remove request run to completion. Above the constant those events leave the chip `DOF pending` until a click, and each still bumps the generation. There is no incremental update.
- `kenforma/runner.py` — the over-constrained warning is gated on `SolveResult.system_status`, as item 10. It does not gate on `SolveResult.status`, `degrees_of_freedom`, or `entity_dof`. The printed count (#2713 wording) reads `degrees_of_freedom` for display only: `Sketch may be overconstrained (estimated N redundant constraint(s))` when the static estimate is negative, else just `Sketch may be overconstrained`. No other runner change.
- Tests: rewrite `tests/test_ui_sketch_status.py` labels. `tests/test_ui_sketch_dof.py` holds the Remove side of the nine named tests, including the `'°'` inside the call in `test_non_ascii_before_call` and `test_stale_byte_column_refuses`, the three chip strings, `test_auto_diagnosis_at_or_under_max_entities`, `test_above_max_entities_stays_pending_until_click`, `test_automatic_stop_at_200ms_click_completes`, `test_select_bumps_generation_above_limit`, `test_stroke_bumps_generation_above_limit`, `test_constraint_bumps_generation_above_limit`, `test_remove_bumps_generation_above_limit`, `test_load_part_bumps_generation_above_limit`, `test_stroke_and_rerun_is_one_request_on_the_new_sketch`, `test_constraint_and_rerun_is_one_request_on_the_new_sketch`, `test_remove_and_rerun_is_one_request_on_the_new_sketch`, the exact `{N} conflicting` header, the exact `{name}: {dof} DOF left` status line, the Decision 5 `==` pins (`DOF pending`, `DOF check stopped after 200 ms. Click the chip to finish it.`, and the six Remove refusals, each compared to the quoted literal and not to an imported constant), colour keys, both cycle directions, `tab_cycles`, a dropped older-generation report, a report in flight dropped by `load_part` above the constant, an unsaved buffer compiled as `'<unsaved>'`, and an assignment that refuses. The 48, 100, and 200 line timings are the marked benchmark from item 9, with BLAS pinned to 1 thread, and they are not part of the plain tier until the 48-line hang guard passes. `DOF_AUTO_DIAGNOSIS_MAX_ENTITIES` is 24, from the cold first diagnosis of the 24-line rectangle sketch (p95 inside 200 ms).

### Undoable span replace (U6 #2635)

Source edits call `KenformaEditor.replace_spans` (class `KenformaEditor` in `kenforma/ui/editor.py`, the writer U6 #2635 specifies):

```python
def replace_spans(
    self,
    edits: list[tuple[int, int, str, str]],
    *,
    label: str,
    source_undo=None,
) -> str | None:
    """Each edit is ``(start, end, expected, text)``."""
```

`start` and `end` index `editor.text()` as a Python string. `KenformaEditor.replace_spans` converts those indexes to QScintilla bytes itself. U2 converts the origin's byte columns to `str` indexes before the call, as item 7, and does not hand the writer a byte offset. `text[start:end]` must equal `expected`. Remove passes one edit: the statement span, `expected` equal to that slice, replacement `''`, and `label` `Remove {stable label}`. `source_undo` is the window's `SourceUndoStack` when that stack exists, otherwise `None`. One call is one undo step. A single-edit call works. `setText` is the loader and is not this path. The digest check runs first. A mismatch does not call `replace_spans`.

`#2602`'s `SourceUndoStack` records a whole buffer and does not write the editor. `_replace_editor_text` on that branch replaces the entire buffer. Neither is the Remove write. There is no U7 helper.

Dependency: the Remove write waits on that method from #2635. Chip text, colours, the jump, and Tab do not. `undo_scope.py` gains no new kind. The gesture is an ordinary editor undo.

Shared registry: none planned. No command spec, palette row, toolbar table, `TARGETED_SUBSET` entry, or schema version. The new tests do not read `docs/`, `README`, or `ci.yml`.

UI entry point: the sketch status chip at the top-left of the sketch overlay, visible while a sketch is loaded. Remove is a row on the list that chip opens when the sketch is over-constrained by a conflicting constraint.

Phase 2 checks, after approval: plain tier `pytest tests -n 4 -m "not occ and not gpu and not display and not latex"` head vs base, `tests/test_helper_call_arity.py`, `-m occ` counts on any touched occ files (none planned), ruff 0.15.8. There are no hosted jobs. The final push may omit `[skip ci]`. Do not wait on runs. Report the box proofs. Screenshots of the chip, the three colours, the jump highlight, and the conflict list go on the PR then. Merge only by Lead.

