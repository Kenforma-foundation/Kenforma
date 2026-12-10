# U5 — Suppress / unsuppress feature (spec only)

Matrix row: **Suppress / unsuppress feature** (Model). Competitor cells: SolidWorks Yes, NX Yes, Fusion Yes. Kenforma today: `Partial (chrome tree_suppress)`.

This note is the phase-1 acceptance spec. No product code lands with it. Seats: UI (tree action) and Kernel (rebuild). Branch: `cursor/sc-u5-suppress`.

Andrew accepted both recommendations. They are settled below, not open. UI approves the UI half at `97edb4e3` (review 5326109028). Kernel posted REQUEST CHANGES on `4554f34d` (issuecomment-5846863643), on `f93890c4` (issuecomment-5846994169), on `95fb32ab` (issuecomment-5847064486), and on `cd3aa734` (issuecomment-5847219307). This revision folds the last of those, which is the `plane_source_face` contract. The suppress line stays immediately after the definition. Kernel has confirmed (a), (c), (d)'s pins, (e), and item 12. B1 amends the no-bar sentence so a suppressed sketch is named. Phase 2 lands after #2608 (`seat/kernel-feature-names`) has merged. Main has no `feature_names.py`.

Phase 2 CI, revised: there are no hosted jobs. The final push may omit `[skip ci]`. Do not wait on runs. Report box proofs. Merge only by Lead.

## What already ships

The program API rebuilds without the feature. `Part.suppress` / `Part.unsuppress` (`kenforma/part/__init__.py`) set `FeatureNode.suppressed`, push `Part._undo_stack`, and rebuild the face registry. `kenforma/part/active.py` leaves a suppressed feature out of `Part.active_features`. The OCC evaluator and the viewport compiler both call that list. `tests/test_active_feature_brep.py::test_suppressing_the_seed_drops_the_pattern_too` (marked occ) shows the solid volume of the plate, not the holed bracket. Pattern and mirror dependents of an inactive source are skipped with the reason `its source '<name>' is suppressed`. Their own `suppressed` flag stays false. A boolean whose operand is inactive is not in that walk; the evaluator still raises `FeatureBuildError` (`active.py` calls that a follow-up).

The feature tree does not call that API. `FeatureTreePanel._toggle_suppress` (`kenforma/ui/feature_tree.py`) writes `feature.suppressed` and `_suppressed_names`, records chrome kind `tree_suppress`, and emits `rebuild_requested`. `load_part` paints those names back onto the new `Part` after F5 of the same document. `docs/decad-edit-debug-2026-09-13.md` decided this on purpose: the ✓/✗ is a view filter, and routing it through `Part.suppress` would make viewport Ctrl+Z rewind the hide. `tests/test_ui_feature_tree.py::test_chrome_undo_of_tree_suppress_does_not_call_part_suppress` pins that. The context menu (`_context_actions`) has Edit, Rename, Move up, Move down, and Rollback. It has no Suppress item. No shortcut suppresses a feature. `Ctrl+Shift+B` is free on main: it is not in `primary_chrome.py`, `mainwindow.py`, or `context_menu.py`, and QScintilla's default map does not use it. U9 is asked to reserve `Ctrl+Shift+B` for this command.

That scratchpad is not the file. `_suppressed_names` is process memory. Save writes the editor buffer, and nothing in the buffer sets the flag. A new process that opens the saved `.kenforma` builds the feature. The backlog row "Suppress and unsuppress rebuild the solid" says this needs Andrew before an agent is launched (`docs/backlog.md`).

`KenformaEditor.setText` (`kenforma/ui/editor.py`) replaces the buffer, empties the QScintilla undo stack, and calls `setModified(False)`. Move up / Move down (`KenformaMainWindow._reorder_feature`) uses that call. A Suppress written the same way cannot be undone with editor Ctrl+Z, and the buffer reads unmodified. This row does not call `setText`. The class on main is `KenformaEditor`.

The one undoable source write is U6 (#2635, `cursor/sc-u6-triad`): `KenformaEditor.replace_spans(edits, *, label, source_undo=None)` in `kenforma/ui/editor.py`. `replace_span` is the one-edit wrapper around that method. UI review 5326091941 ruled that this is the writer U2, U5, U7, U12, and the dialogs reuse. `setText` stays the loader. `replace_spans` takes a list of non-overlapping edits and applies them inside one `beginUndoAction` / `endUndoAction`. U5 calls `replace_spans` once per command and does not add a writer of its own. If the list form has not landed, this row waits rather than calling `setText` or one `replace_span` per edit.

On main, a suppress line immediately after the definition makes a later face reference fail at registration. A box, then `suppress(A)`, then `fillet('A.top')` raises `KeyError: 'A.top'` inside `fillet` (`named_face`, `kenforma/part/__init__.py`). The run dies, so the fillet is never skipped and greyed. The line stays where Andrew put it. Registration is what changes. `named_face` resolves against a registry built over every feature, suppressed or skipped, and records the owning node. Face ids the part publishes still come from the active walk only. The rebuild then skips the dependent. A fillet on a skipped pattern face uses that same registry, which is what makes unsuppress hash back to the original bytes.

On main, `Part._auto_name` is a counter (`Boss1`, then `Boss2`). A bare `part.extrude(...)` shown as `Boss2` has no `name=` literal. Writing `suppress("Boss2")` against that counter names a different feature as soon as an earlier bare extrude is added. #2608 (`seat/kernel-feature-names`, not merged) is the matching rule for that: `kenforma.part.feature_names.predict_auto_names` and the rename walk in `kenforma/ui/feature_rename.py` (`_later_auto_pins`, `_cannot_tell`). A literal `name=` does not consume the counter. Later bare calls on that same counter whose number would change are pinned in the same edit. A call the walk cannot line up (a loop, an `if`, a helper) is a refusal, not a guess. `predict_auto_names` treats a later literal as taken from that call onward, not before.

The AI tool `suppress_feature` calls `Part.suppress(node)` and does not write the file. It does not close this row.

PMI is settled and stays: suppressing a feature suspends its datums and tolerances; unsuppress brings them back (Andrew, 2026-09-08, `docs/decisions.md`). `feature_geometry_hash` already appends `suppressed|true`. `GEOMETRY_HASH_VERSION` stays 1.

## Row closes when

1. **A user can reach it.** On a part, the feature-tree context menu offers `Suppress "<name>"` when the file does not suppress that feature, and `Unsuppress "<name>"` when it does. `Ctrl+Shift+B` is one window-level shortcut for the same command, enabled under the same rule as that menu item: a feature row is selected in a part. U9 reserves the chord. This row binds it once, on the window, and does not add a second binding. The command palette lists `Suppress feature` under Features. On an assembly the command refuses, the status line is the assembly sentence in the literal table, and the buffer is unchanged. No selected feature uses the select sentence in that table, and the buffer is unchanged. Test: the menu row list, the palette catalog, the shortcut sequence, and the refuse helper. Not a pin of menu CSS.

2. **The suppressed row is grey.** A feature the file suppresses uses the dim name colour the tree already uses for rows past the rollback bar. Its tooltip is the file-suppress sentence in the literal table, asserted with `==`. The ✓/✗ column stays the scratchpad. Clicking it does not clear a file suppress; the status line is the file-click sentence in the literal table, asserted with `==`. A scratchpad-only hide stays the red ✗, still does not call `Part.suppress`, and chrome-focus Ctrl+Z still restores it. The existing chrome test above stays green.

3. **The part rebuilds without the feature.** After the command, `active_features` omits that feature. Running the edited source in a fresh `KenformaRunner` (no tree scratchpad) omits it too. The occ volume check that already exists for `Part.suppress` on the bracket stays. Item 10 adds one occ volume test per boolean row, in the occ-marked class that already owns that volume.

4. **The file remembers it.** Settled: suppression is recorded as a module-scope `part.suppress("Name")` line in the source. The receiver is the part variable on the defining call, so the line is `part.suppress("Boss2")` when that variable is `part`, and `p.suppress("Boss2")` when the call is `p.extrude(...)`. It is not a hard-coded `part` on a file whose variable is something else. A sketch uses the name on `@part.sketch`. The line is inserted immediately after the statement that defines the feature. Kernel's other placement, after the last feature of the part, is not used. Unsuppress deletes every module-scope `<receiver>.suppress(<literal>)` for that feature name, wherever it sits, quote style included, in one edit. A suppress of that name inside a function, a loop, or an `if` refuses, and the buffer is unchanged. A receiver that is not a plain name refuses with the receiver sentence in the literal table. A second run of the saved source, in a new process, still omits the feature. A definition the #2608 walk cannot line up is refused and the buffer is unchanged. The string form, while the file is running, does not push an undo entry. `Part.suppress(node)` goes through `Part.undo_group` (item 12).

5. **An auto-named feature is pinned, not left on the counter.** When the defining call has no literal `name=`, the same edit inserts `name=<name!r>` on that call, using #2608's matcher (`predict_auto_names` and the rename walk on `seat/kernel-feature-names`). Later bare calls on that same counter whose auto-name would change are pinned in that same edit, which is `_later_auto_pins`. When the walk cannot line the call up, the command refuses with the can't-tell sentence in the literal table and writes nothing. Test: suppress the bare extrude the tree shows as `Boss2`, then insert an earlier bare extrude and run again. The call that now carries `name='Boss2'` is the one left out of `active_features`. The geometry that was suppressed stays suppressed. A later bare sibling that was `Boss3` still runs as `Boss3`.

6. **Dependents are handled and shown.** Settled: dependents of a suppressed feature are skipped and greyed, with a reason shown. That state is derived at rebuild time and not persisted. The command does not write `suppress` for a dependent, and the dependent's `suppressed` flag stays false.

Two views of the faces. `named_face`, at registration, resolves against a registry built over every feature, ignoring suppression and skip, and records the owning node. Face ids the part publishes (`propagate_all`, drawings, the viewport) come from the active walk only. A skipped feature still has faces in the registration registry. `Fillet1` on a `Pat1` face, registered after the suppress line while `Pat1` is skipped, does not raise `KeyError`. Unsuppress needs that registry: the part hash returns to the bytes of the part that never called suppress. Test: suppress `Boss1`, register `Fillet1` on a skipped `Pat1` face, unsuppress, and the hash equals that original.

`kenforma.part.active.feature_sources` is new U5 Kernel code. It is on neither main nor #2608. #2608's `active.py` adds only `_copy_source`. `feature_sources` calls that helper for a pattern or a mirror and does not write a second copy lookup. It returns source nodes by identity. Selectors resolve with #2608's `split_selector` and `feature_for_stem`, so `Rib.occ_2.top` is the second Rib. That soft stem lookup is for selectors only. The suppress string form does not use it (item 9).

The key list is every reference the evaluator reads, not only `feature` / `sketch` / `bodies`. It reuses `boolean_operand_names` for `union`, `difference`, and `intersection`. It includes the keys already named (`base` / `tool`, `a` / `b`, `sketch_start` / `sketch_end`, loft `guides`, a mirror `plane` that is a face) and these six, each with its own test:

| Kind | Key | Probe value |
|---|---|---|
| sketch | `plane_obj.source_face` from `plane_from_face` | `Boss.top` |
| extrude / cut | `up_to` | `Boss.top` |
| fillet / chamfer | `selectors` (edges), not only `selector` | `Boss.top.edge_0` |
| draft | `faces` and `neutral` | `Boss.side_0`, `Boss.bottom` |
| shell | `openings` | `Boss.top` |
| loft | `sketches`, not only `guides` | the profile sketches |
| sweep / cut_sweep | `params['spine']` | the sketch name `'path'` |

`sweep` and `cut_sweep` store `params['spine']` as a sketch name (`{'sketch_start': 'c0', 'sketch_end': 'c0', 'spine': 'path'}`). A suppressed spine sketch skips the sweep. Test `test_suppressed_spine_skips_sweep_and_cut_sweep`.

A mirror about `plane_from_face('Boss.top')` is a dependency. On main, `mirror` stores the face only inside `params['plane']` as `ReferencePlane('Plane1', XY, face='Boss.top')`, plus `plane_kind` and `plane_offset_si`. `split_selector` cannot read that text, and the introspective test does not see it. `params['plane']` stays that `ReferencePlane` text.

`plane_source_face` is a declared field on `FeatureNode` in `kenforma/part/__init__.py`: `plane_source_face: Optional[str] = None`, next to #2608's `method: str = ''`. #2608 declares `method` as a dataclass field, not a dynamic `setattr`. A probe on main shows why the field has to be declared: an attribute set outside `params` keeps `feature_geometry_hash` and `part_geometry_hash` identical and survives copy, deepcopy, pickle, and the undo snapshot, but an undeclared attribute reads `None` only through `getattr`. Plain access on a node that never had it raises `AttributeError`, because `hasattr` is false. A declared field with default `None` is what an old node reads.

The value is the face handle string, `plane.source_face`, for example `'Boss.top'` or `'Rib.occ_2.top'`. It is not the owning feature. `ReferencePlane.source_face` already holds that string on main (`part/__init__.py`). `Part.mirror` sets the field when the plane is a `ReferencePlane` whose `source_face` is set. A datum plane leaves it `None`. `feature_sources` reads the string and resolves the owner with `split_selector` and `feature_for_stem`, the same way it reads a sketch's `plane_obj.source_face`. The mirror's sources are the copied feature (`_copy_source`) and that owner. Suppressing `Boss` skips the mirror while `Rib` stays active. The reason is `Feature 'Mir1' skipped: its source 'Boss' is suppressed`.

The field survives `copy.copy`, `copy.deepcopy`, `pickle`, `Part.undo` / `redo` (the `_snapshot_state` deep copy of `_features`), and `Part.independent_copy` (a `copy.deepcopy`), the same as the #2608 `method` stamp. It stays out of `params`, `to_dict`, `feature_geometry_hash`, `part_geometry_hash`, and STEP (`export/step.py` does not read it). The feature hash reads kind, name, params, and `suppressed`, and nothing outside those, so a mirror that carries the field hashes byte-identical to one that does not. Tests: `test_mirror_about_boss_top_skips_when_boss_is_suppressed`, `test_mirror_plane_source_face_leaves_the_hash_unchanged`, and `test_mirror_plane_source_face_survives_copy_pickle_and_undo`. That last test also asserts a node constructed without the field reads `None`.

Boolean operands come from `node.children` when names are duplicated. `union`, `difference`, and `intersection` set `children` (`part/__init__.py` near 2080, 2104, 2125). `boolean_operand_names` returns names and is used only for role and order. Test `test_boolean_operands_use_children_when_names_repeat`: two features named `Rib`, the difference's tool is the second via `children`, and suppressing the first `Rib` does not consume the tool.

The sketch row is the chain's own link. A sketch on an inactive face is skipped and greyed. `Cut1` then names that sketch as its direct source, not `Boss1` and not `nothing to cut`. A second case leaves `Boss0` standing and suppresses `Boss1`: `Cut1` on `Boss1.top` is skipped because its sketch is skipped, and the warning is not `nothing to cut`. With `Boss0` still there, a missing `source_face` key would leave the sketch and the cut active on a plane that no longer exists.

One further test is introspective, not a per-kind name check. It builds each evaluator kind with every reference argument and fails if any param value resolves to a feature, or to a `source_face`, that `feature_sources` does not return. A list of kinds still passes while `up_to` or `selectors` is missing. The tree tooltip and `RunResult.warnings` equal each skip sentence, asserted with `==`, and the list holds each sentence once. A difference or intersection that consumes the other operand has two sentences. A STEP export that later appends the same sentence does not make a second copy. Unsuppress deletes only the source feature's suppress line; the next rebuild derives the dependents as active again.

7. **Unsuppress restores.** The menu item, the shortcut, and the palette are the restore. The ✓ glyph is not. The delete rule is item 4.

8. **Undo works, and the buffer is modified.** The command does not call `setText`. It calls `KenformaEditor.replace_spans(edits, *, label, source_undo=None)` once (`kenforma/ui/editor.py`; the class on main is `KenformaEditor`). `replace_span` is the one-edit wrapper around that method. `edits` is the list of non-overlapping edits: each name pin, each later-sibling pin, and the inserted suppress line, or every suppress line an unsuppress deletes, including lines far apart. U6 applies that list inside one `beginUndoAction` / `endUndoAction`, so the command is one undo step. One Ctrl+Z restores the previous buffer byte for byte. That test covers a suppress that pins a later sibling, and an unsuppress that deletes lines that do not sit next to each other. Editor redo restores the written buffer. After the command, `editor.is_modified()` is true. The command does not push `Part._undo_stack` and does not push `ChromeUndoStack`. Feature-tree Ctrl+Z still undoes only chrome and leaves the line in the file. Edit ▸ Undo stays `Part.undo`.

9. **Names resolve through #2608's strict lookup, or the call refuses.** The string form calls #2608's `Part.get_feature`. `Rib.occ_2` resolves there. It does not call `feature_for_stem`, and it does not call the soft `_feature_index.get`. `feature_for_stem` never raises: it returns the first ranked match, or `None`, so `suppress("Rib")` through it would suppress the first Rib and an unknown name would be a silent miss.

`FeatureNameError` does not exist on main or on #2608. U5 defines it. It is a `ValueError` in `kenforma/part/feature_names.py`, next to `AmbiguousFeatureName`. That file is Kernel's. U5 does not reuse `AmbiguousFeatureName` as the suppress error: an unknown name and a suppress-before-definition are not ambiguity. A duplicate raises `FeatureNameError` from the `AmbiguousFeatureName` that `get_feature` already raises. `str` of that `FeatureNameError` is exactly #2608's `ambiguous_name_message`. For two extrudes named Rib the `==` text is `Feature name 'Rib' is ambiguous. Name the occurrence: 'Rib' (extrude), 'Rib.occ_2' (extrude).` The short form `Feature name 'Rib' is ambiguous.` does not match. `part.suppress("Rib.occ_2")` suppresses that occurrence. A sketch that shares a name with an extrude is not a duplicate: `get_feature('Base')` returns the extrude, and `part.suppress("Base")` suppresses that extrude. The sketch is `lookup_sketch`. Test `test_suppress_shared_name_suppresses_the_extrude`.

An unknown name and a suppress that runs before the definition are the same miss at the moment the line runs: the feature is not in the index yet, so `get_feature` returns `None` for both. They are told apart by a pending miss, not by a second lookup. The line records the name as pending, changes no flag, and pushes no undo entry. The error points at that suppress line. A later registration that takes the pending name raises `Suppress 'Boss1' after the feature is defined.`

When the file finishes with a name still pending, the runner raises `No feature is named 'Nope'.` That code is `kenforma/runner.py` (UI). The error points at the suppress line. Test `test_runner_raises_for_a_name_still_pending`. The program API and the AI tool have no file end. `Part.suppress("Nope")` and `Part.unsuppress("Nope")` raise `No feature is named 'Nope'.` at the call and do not record a pending miss. Test `test_program_suppress_of_an_unknown_name_raises_at_the_call`. The AI tool `suppress_feature` passes a node, so it never uses the string form and cannot leave a pending name. One test for the duplicate, one for the pending name that a later feature claims, and the two tests just named. Each leaves the flag and the undo stack untouched. Phase 2 does not call `get_feature` until #2608 has merged.

10. **Booleans follow the table.** One occ volume test per row. The volume is the number in the row, with the derivation in a comment next to the assert. `smooth_union` stays a `FeatureBuildError` and is not a row.

Today, suppressing a difference's base raises `FeatureBuildError: 'Diff1': operand 'Base' (kind=extrude) builds no solid…`. It does not leave the tool standing as 785.398 mm³. 785.398 mm³ is what a skip would publish if `Tool` stayed active (a Ø10×10 cylinder, `pi*5*5*10`). This table does not do that. A suppressed base drops the tool from `active_features` too.

Chosen for intersection: both operands are consumed, the same rule as a difference whose base is suppressed. The other operand does not stand. `A ∩ ∅` is empty.

| Op | Suppressed | What stands | Warnings, each once |
|---|---|---|---|
| difference | tool | `Diff1` skipped. Volume is the base, 8000 mm³. `# Base is 40*20*10 = 8000.` | `Feature 'Diff1' skipped: its tool 'Tool' is suppressed` |
| difference | base | `Tool` leaves `active_features`, publishes no face ids, and is greyed. Its dependents skip. Base and tool alone: empty, `has_active_solid` is false, `NoActiveSolid` is `no active solid: 'Base' is suppressed`. `Keep` is a 10×10×10 box clear of both, and it is the last feature, after `Diff1`. The volume is 1000 mm³. `# Keep is 10*10*10 = 1000. Not 8000, not pi*5*5*10, and not 8000 - pi*5*5*10.` | `Feature 'Diff1' skipped: its base 'Base' is suppressed, so 'Tool' is consumed with it` and `Feature 'Tool' skipped: consumed by 'Diff1', whose base 'Base' is suppressed` |
| union | one body, at least two remain | stays active and fuses the survivors. `A` and `B` are 10×10×10 boxes touching at a face, `C` is a third clear of both. Suppress `C`. Volume is 2000 mm³. `# 10*10*10 + 10*10*10 = 2000.` | `Feature 'Union1' omits body 'C': it is suppressed` |
| union | one body, fewer than two remain | the union is skipped. The sole survivor stands. Volume is that body, 1000 mm³. `# 10*10*10 = 1000.` | `Feature 'Union1' skipped: its body 'C' is suppressed` |
| intersection | either operand | both operands leave `active_features` and publish no face ids. The other is greyed, and its dependents skip. `A` and `B` alone: empty, `has_active_solid` is false, `NoActiveSolid` names the suppressed operand. `Keep` (10×10×10, clear of both) is the last feature, after `Inter1`. The volume is 1000 mm³. The fixture is non-coincident: the overlap equals neither operand, so 1000 is not 4000 and not 6000. `# A is 30*20*10 = 6000 at the origin. B is 30*20*10 = 6000, shifted +10 in x. Overlap is 20*20*10 = 4000, equal to neither. Keep is 10*10*10 = 1000.` | `Feature 'Inter1' skipped: its operand 'A' is suppressed, so 'B' is consumed with it` and `Feature 'B' skipped: consumed by 'Inter1', whose operand 'A' is suppressed` |

`Keep` comes after the boolean in both fixtures. A `Keep` before an active boolean is dropped: `_apply_boolean` replaces the accumulator. On main, `Keep` first and nothing suppressed is 4000 mm³ for the intersection, not 5000, and 7214.602 mm³ for the difference, not 8214.602. With `Keep` last and nothing suppressed the baselines are 5000 mm³ (`4000 + 1000`) and 8214.602 mm³ (`7214.602 + 1000`). The unsuppress round-trip uses those baselines. Test `test_keep_after_the_boolean_is_the_baseline`.

11. **Suppressed and skipped features publish no face ids.** `propagate_all` uses the same walk as `active_features`, not "skip only `suppressed`". A skipped dependent's `suppressed` flag stays false. Its own `feature_geometry_hash` is unchanged, because the skip is derived and the hash does not gain `suppressed|true` for it. Surviving features keep their face ids and their `feature_geometry_hash`. The part hash of a part with nothing suppressed is byte-identical to that part with no suppress call. Suppress then unsuppress is byte-identical, including the case where a fillet was registered on a skipped feature's face (item 6). The string form and the node form hash to the same bytes. `GEOMETRY_HASH_VERSION` stays 1.

12. **Program undo is `Part.undo_group`.** Dependency: Kernel PR #2639 (`seat/kernel-undo-group`, head `5eb615a2`), which adds `Part.undo_group(label: str)` in `kenforma/part/`. #2628 depends on #2639. U5 does not touch `Part._undo_stack`. The string form, while the file is running, pushes nothing. `suppress(node)` and `unsuppress(node)` run inside `undo_group`. A call inside a group folds into that one entry. A failed suppress (item 9) pushes nothing and does not change the flag. Test `test_undo_group_restores_two_suppresses`, once that PR has landed: `with part.undo_group("x"):` suppress two nodes, then one `part.undo()` restores both. Until that PR lands, U5 does not ship a private stack.

13. **A chain, and a part with no solid, are warned.** Chain, in tree order: `Boss1`, `Profile` sketched on `Boss1.top` (`plane_from_face`, so the link is `source_face`), `Cut1` of `Profile`, `Pat1` a linear pattern of `Cut1`, `Fillet1` on a `Pat1` face. Suppress `Boss1`. `Fillet1` registers with no `KeyError` because the registration registry still holds the skipped pattern (item 6). Each dependent is skipped, each reason names its direct source, and `RunResult.warnings` holds each sentence once, in tree order: `Feature 'Profile' skipped: its source 'Boss1' is suppressed`, `Feature 'Cut1' skipped: its source 'Profile' is skipped`, `Feature 'Pat1' skipped: its source 'Cut1' is skipped`, `Feature 'Fillet1' skipped: its source 'Pat1' is skipped`. `Cut1`'s direct source is the sketch, so this chain does not use `nothing to cut`. The standing-body case is the same chain plus `Boss0`: `Cut1` is still skipped by its source, `has_active_solid` stays true, and the warning is not `nothing to cut`. Unsuppress restores every dependent and the byte-identical part hash.

Whole part, a different fixture: the sketch sits on a datum, not on `Boss1.top`, and `Boss1` is the only solid. `Cut1` is skipped with `nothing to cut: 'Boss1' is suppressed`. `has_active_solid` is false. The rebuild is not a silent empty part. On the bracket today, suppressing only `Boss1` reports `has_active_solid` true, 0 shapes, and no warning. That test flips: `has_active_solid` is false, and the evaluator result the user sees has `error_kind == 'NoActiveSolid'` and `errors == ["NoActiveSolid: no active solid: 'Boss1' is suppressed"]`, the same shape as `tests/test_active_feature_brep.py:897-899`.

The no-bar sentence of `no_active_solid_error` changes on purpose. It names the suppressed features that left the part with no solid, in tree order, of any kind, including sketches. A skipped feature whose own flag is false is not in the list; the suppressed feature that caused the skip is. Lowercase, no period, the same casing as the rollback-bar sentence, which is unchanged. UI does not map this text yet. The docstring says: UI pins this text in `tests/test_ui_selected_feature.py`. Plain-words mapping is a UI follow-up and is not part of this row. It no longer says "UI maps the text."

Join rule. One name: `no active solid: 'Boss1' is suppressed`. Two names, comma, no "and": `no active solid: 'A', 'B' are suppressed`. Three names: `no active solid: 'A', 'B', 'C' are suppressed`. More than three: the first three, then `and N more`, as in `no active solid: 'A', 'B', 'C' and 2 more are suppressed`. Nothing suppressed and no bar (an empty part): `no active solid: the part has no features`. That path does not build an empty name list.

The bracket with only `flange_profile` suppressed skips `Boss1` and everything after it. No solid has `suppressed` set. The sentence is `no active solid: 'flange_profile' is suppressed`. Test `test_bracket_with_only_flange_profile_suppressed`, asserted with `==`. The consumed-tool difference, base and tool alone, stays `no active solid: 'Base' is suppressed`. The bracket with every node suppressed is five features (`flange_profile`, `Boss1`, `hole_profile`, `Cut1`, `HolePattern`), so the cap applies: `no active solid: 'flange_profile', 'Boss1', 'hole_profile' and 2 more are suppressed`. These pins update to that sentence:

- `tests/test_active_feature_brep.py:351-352`
- `tests/test_active_feature_brep.py:917`
- `tests/test_ui_selected_feature.py:36` (`_NO_ACTIVE_SOLID_NO_BAR`)

The export assert at `:914-918` also updates, and it keeps `error_kind == 'NoActiveSolid'` and `errors == [f'NoActiveSolid: {blank_err}']`. `test_no_active_solid_message_is_the_4c01bc7b_text` is renamed to `test_no_active_solid_message_names_suppressed_features`. Its docstring, and the file docstring, stop saying the no-bar sentence is the `4c01bc7b` text. The rollback sentence in that test stays the `4c01bc7b` text. `assert 'bar' not in ...` stays.

Further `==` tests: `test_two_suppressed_names_join_with_a_comma`, `test_no_active_solid_caps_at_three_names`, `test_empty_part_with_no_bar`.

Chrome ✓/✗, the AI tool's in-memory suppress, the rollback bar, and PMI suspension are unchanged. No toolbar button.

### Decision 5 — user-facing strings, asserted verbatim

Tests use `==` on these sentences. Names in the examples are the feature's name. The implementation fills `{name}` and `{source}` and does not paraphrase.

| Where | Literal |
|---|---|
| Menu, not suppressed | `Suppress "Boss1"` |
| Menu, suppressed in the file | `Unsuppress "Boss1"` |
| Palette title | `Suppress feature` |
| Help sheet, Model | `Suppress or unsuppress the selected feature` |
| Tooltip, file-suppressed row | `Boss1 is suppressed.` |
| Status, ✓/✗ clicked on a file suppress | `Boss1 is suppressed in the file. Use Unsuppress.` |
| Status, no feature selected | `Select a feature in the feature tree first.` |
| Status, assembly | `Suppress a feature in its part file, not in the assembly.` |
| Status, receiver is not a plain name | `Kenforma can't tell which part variable makes Boss1.` |
| Status, call cannot be lined up | `Kenforma can't tell which call makes Boss1.` |
| Hint on that refusal | `It is made in a loop, an if, or a helper. Suppress it in the source.` |
| Status, nested suppress blocks unsuppress | `Kenforma can't remove the suppress of Boss1.` |
| Hint on that refusal | `One of those lines is inside a block (a function, loop, if, try, with, or match). Move it out, then unsuppress.` |
| Tooltip on a skipped dependent, and one `RunResult.warnings` entry | `Feature 'HolePattern' skipped: its source 'Cut1' is suppressed` |
| Unknown name | `No feature is named 'Nope'.` |
| Duplicate bare name, two extrudes | `Feature name 'Rib' is ambiguous. Name the occurrence: 'Rib' (extrude), 'Rib.occ_2' (extrude).` |
| Suppress before the definition | `Suppress 'Boss1' after the feature is defined.` |
| Difference, tool suppressed | `Feature 'Diff1' skipped: its tool 'Tool' is suppressed` |
| Difference, base suppressed | `Feature 'Diff1' skipped: its base 'Base' is suppressed, so 'Tool' is consumed with it` |
| Difference, tool consumed | `Feature 'Tool' skipped: consumed by 'Diff1', whose base 'Base' is suppressed` |
| Union, survivors remain | `Feature 'Union1' omits body 'C': it is suppressed` |
| Union, fewer than two bodies remain | `Feature 'Union1' skipped: its body 'C' is suppressed` |
| Intersection, an operand suppressed | `Feature 'Inter1' skipped: its operand 'A' is suppressed, so 'B' is consumed with it` |
| Intersection, other operand consumed | `Feature 'B' skipped: consumed by 'Inter1', whose operand 'A' is suppressed` |
| Chain, sketch on the face | `Feature 'Profile' skipped: its source 'Boss1' is suppressed` |
| Chain, cut | `Feature 'Cut1' skipped: its source 'Profile' is skipped` |
| Chain, pattern | `Feature 'Pat1' skipped: its source 'Cut1' is skipped` |
| Chain, fillet | `Feature 'Fillet1' skipped: its source 'Pat1' is skipped` |
| Cut whose sketch is still active | `Feature 'Cut1' skipped: nothing to cut: 'Boss1' is suppressed` |
| Whole part, one suppressed solid | `no active solid: 'Boss1' is suppressed` |
| Whole part, the bracket, every node suppressed | `no active solid: 'flange_profile', 'Boss1', 'hole_profile' and 2 more are suppressed` |
| Bracket, only the sketch suppressed | `no active solid: 'flange_profile' is suppressed` |
| Two suppressed features | `no active solid: 'A', 'B' are suppressed` |
| More than three suppressed features | `no active solid: 'A', 'B', 'C' and 2 more are suppressed` |
| Empty part, no bar, nothing suppressed | `no active solid: the part has no features` |
| Difference, base and tool alone | `no active solid: 'Base' is suppressed` |

Each of those sentences is asserted with `==`. A warning list holds each sentence once. The duplicate sentence is #2608's `ambiguous_name_message` for two extrudes, not the short form. The dependent clause `its source 'Cut1' is suppressed` is the one `skipped_dependents` already returns when the direct source is suppressed. A skipped source uses `is skipped`. A cut whose sketch is still active, and whose body is gone, uses `nothing to cut: 'Boss1' is suppressed`. A cut whose sketch was on the suppressed face names the sketch. The boolean sentences are item 10. `part.suppress("Rib.occ_2")` is accepted and is not the duplicate sentence. The no-bar `NoActiveSolid` sentences replace `no active solid: 3 solid features suppressed, 0 skipped`. The list is the suppressed features that left no solid, sketches included, capped at three names and then `and N more`. The rollback-bar sentence does not change. `get_feature` on a shared sketch and extrude name returns the extrude.

## Plan

UI (`ui/` except `ui/gl/` and `ai_panel.py`; `runner.py` is this seat):

- New `kenforma/ui/feature_suppress.py`, no Qt. Parse module scope, insert or delete the suppress statement, pin `name=` when the call is bare, return `SourceEdit` or `Refusal`. The receiver comes from the defining call.
- `kenforma/ui/feature_tree.py`: menu rows, dim label, the two tooltips, and a ✓/✗ click that refuses a file suppress.
- `kenforma/ui/mainwindow.py`: the slot and the one window-level `Ctrl+Shift+B`. The slot calls `KenformaEditor.replace_spans(edits, *, label, source_undo=None)` once with the whole edit list, then `_run_now`. It does not call `setText`, and it does not call `replace_span` once per edit. Assembly and empty selection use the sentences above.
- `kenforma/ui/primary_chrome.py`: one `PALETTE_COMMANDS` row and one `HELP_CHORDS` row for the reserved chord.
- `kenforma/ui/drawing_buckets.py`: the Features command row so the palette and the menu read one table.
- `kenforma/runner.py`: append each skip sentence to `RunResult.warnings` once. After the file finishes, a name still pending raises `No feature is named 'Nope'.` (item 9). The tree does not wait for the STEP exporter (`kenforma/export/step.py`, OCC seat). If that exporter later adds the same sentence to the same list, the runner drops the duplicate.

Kernel (`part/`). The OCC evaluator follows the boolean table. `export/step.py` stays the OCC seat.

- Registration: `named_face` resolves against a registry of every feature, ignoring suppression and skip, and records the owning node. A fillet on a skipped pattern face, registered after the suppress line, does not raise `KeyError`. Published face ids still come from the active walk.
- `kenforma/part/feature_names.py`: define `FeatureNameError(ValueError)` next to `AmbiguousFeatureName`. The string form calls `Part.get_feature`, never `feature_for_stem` and never the soft `.get`. A duplicate is `FeatureNameError` raised from `AmbiguousFeatureName`, with `ambiguous_name_message` as its text (item 9).
- `kenforma/part/__init__.py`: `FeatureNode.plane_source_face: Optional[str] = None`, next to #2608's `method: str = ''`, and `Part.mirror` sets it to the face handle string (item 6). It stays out of `params`, `to_dict`, the feature hash, and STEP.
- `kenforma/part/active.py`: `feature_sources` is new in this row. It calls #2608's `_copy_source` for copies, reads `plane_source_face`, reads `params['spine']`, and takes boolean operands from `node.children` when names repeat. The active walk skips those dependents. Booleans follow item 10. A suppressed difference base drops the tool from `active_features`. `no_active_solid_error`'s no-bar sentence changes as item 13 says, including sketches, with the three-name cap. The docstring names the pin in `tests/test_ui_selected_feature.py` and says plain-words mapping is a UI follow-up. The rollback-bar sentence stays.
- `propagate_all` uses that same walk. Suppressed and skipped features publish no face ids. Survivors' face ids and `feature_geometry_hash` stay unchanged (item 11).
- `Part.suppress(node)` and `Part.unsuppress(node)` go through `Part.undo_group`. U5 does not touch `Part._undo_stack`.

**Dependency — `Part.undo_group`.** Kernel's `Part.undo_group(label: str)` is a context manager on `Part`, added by Kernel PR #2639 (`seat/kernel-undo-group`, head `5eb615a2`) in `kenforma/part/`. #2628 (`cursor/sc-u11-jarvis-live`, item 7b) depends on #2639. U5 names the same dependency and does not implement a stand-in. Contract, owned by #2639:

- Every mutation inside the block becomes one undo entry with that label.
- Nested groups fold into the outermost one.
- An empty group pushes nothing.
- If an exception escapes, the part is restored to its state at entry, nothing is pushed, and the exception re-raises.
- Redo is cleared only when the group commits.

`suppress(node)` and `unsuppress(node)` run inside `undo_group`. A failed suppress (item 9) pushes nothing and does not change the flag. Test, once that PR has landed: `with part.undo_group("x"):` suppress two nodes, then one `part.undo()` restores both. Until it lands, U5 does not ship a private stack. Editor undo owns the file.

**Dependency — one undoable source write, owned by U6.** U6 (#2635) adds `KenformaEditor.replace_spans(edits, *, label, source_undo=None)` in `kenforma/ui/editor.py`. `replace_span` is the one-edit wrapper. UI review 5326091941 ruled that this is the one writer U2, U5, U7, U12, and the dialogs call. `replace_spans` takes a list of non-overlapping edits and applies them inside one `beginUndoAction` / `endUndoAction`. U5 calls `replace_spans` once per suppress and once per unsuppress. Two separate calls would be two undo steps, so a name pin and the new suppress line are not two calls, and distant deleted lines are not two calls. U5 never calls `KenformaEditor.setText`, which empties the QScintilla undo stack and calls `setModified(False)`. U5 does not add a second replace, and it does not add a stack. After `replace_spans` returns, `is_modified()` is true. One Ctrl+Z restores the previous buffer byte for byte. If U6 has not landed the list form when this row is built, this row waits for it rather than writing through `setText` or through one `replace_span` per edit.

Name pin depends on #2608 (`seat/kernel-feature-names`): `predict_auto_names` and the rename walk. U5 does not invent a second counter. If that branch has not merged, the command refuses a bare call with the can't-tell sentence rather than writing a `suppress` line against a drifting counter.

Tests, behaviour rather than source pins:

- New `tests/test_ui_feature_suppress.py` (plain tier): the rewrite with the part's real variable; unsuppress deletes a moved line; a nested suppress refuses; a runner reload with no scratchpad; menu labels; the Decision 5 literals with `==`; one Ctrl+Z after a suppress that pins a later sibling restores the previous buffer byte for byte, and one Ctrl+Z after an unsuppress that deletes lines far apart does the same; `is_modified()` is true after the command; the ✓/✗ click leaves a file suppress in place; suppressing bare `Boss2` then inserting an earlier bare extrude leaves that same body suppressed, and a later bare `Boss3` stays `Boss3`.
- Registration: `Fillet1` on a skipped `Pat1` face, whose call sits after the suppress line, does not raise `KeyError`. Unsuppress makes the part hash byte-identical to the part that never suppressed.
- Names: `part.suppress("Rib")` equals `Feature name 'Rib' is ambiguous. Name the occurrence: 'Rib' (extrude), 'Rib.occ_2' (extrude).` `part.suppress("Rib.occ_2")` is accepted. A pending name that a later feature claims equals `Suppress 'Boss1' after the feature is defined.` A name still pending at the end equals `No feature is named 'Nope'.` Each leaves the flag and the undo stack untouched.
- `feature_sources`: one test for each of the six keys in item 6, plus the introspective build that fails when any reference argument is missing. `Boss0` still stands, and `Cut1` on `Boss1.top` is skipped by its sketch, not by `nothing to cut`.
- Booleans: one occ volume test per row of item 10. The difference whose base is suppressed asserts 1000 mm³ with `Keep`, and an empty part with `NoActiveSolid` when `Keep` is absent. The intersection asserts 1000 mm³ on the non-coincident fixture, with the `30*20*10` derivation in a comment. The assert is not "volume is not the tool's".
- Faces and hashes: suppressed and skipped features publish no face ids. A skipped dependent's `feature_geometry_hash` is unchanged and its `suppressed` flag stays false. Survivors' face ids and hashes are unchanged. The part hash with nothing suppressed is byte-identical to no suppress call. Suppress then unsuppress is byte-identical. The string form and the node form hash to the same bytes.
- Chain: `Boss1`, `Profile` on `Boss1.top`, `Cut1`, `Pat1`, `Fillet1`. Suppress `Boss1`. Four skip sentences, each naming its direct source, once each, tree order (item 13). `Cut1` names `Profile`. Unsuppress restores all four and the byte-identical part hash.
- Whole part: datum sketch, only `Boss1` suppressed. The cut is skipped with `nothing to cut: 'Boss1' is suppressed`. `has_active_solid` is false. The user-visible result is `error_kind == 'NoActiveSolid'` and `errors == ["NoActiveSolid: no active solid: 'Boss1' is suppressed"]`. The bracket with every node suppressed updates the three pins in item 13 to `no active solid: 'flange_profile', 'Boss1', 'hole_profile' and 2 more are suppressed`.
- `test_suppressed_spine_skips_sweep_and_cut_sweep`: a suppressed `params['spine']` sketch skips `sweep` and `cut_sweep`.
- `test_mirror_about_boss_top_skips_when_boss_is_suppressed`: `mirror` about `plane_from_face('Boss.top')` is skipped when `Boss` is suppressed, and `Rib` stays active.
- `test_mirror_plane_source_face_leaves_the_hash_unchanged`: `plane_source_face` outside `params` does not change `feature_geometry_hash`. The hash reads kind, name, params, and `suppressed`.
- `test_mirror_plane_source_face_survives_copy_pickle_and_undo`: the field survives `copy.copy`, `copy.deepcopy`, `pickle`, and undo, and a node constructed without it reads `None`.
- `test_boolean_operands_use_children_when_names_repeat`.
- `test_keep_after_the_boolean_is_the_baseline`: `Keep` last, nothing suppressed, intersection 5000 mm³ and difference 8214.602 mm³.
- `test_suppress_shared_name_suppresses_the_extrude`.
- `test_runner_raises_for_a_name_still_pending` and `test_program_suppress_of_an_unknown_name_raises_at_the_call`.
- `test_bracket_with_only_flange_profile_suppressed`, `test_two_suppressed_names_join_with_a_comma`, `test_no_active_solid_caps_at_three_names`, `test_empty_part_with_no_bar`, each with `==`.
- `test_no_active_solid_message_is_the_4c01bc7b_text` renamed to `test_no_active_solid_message_names_suppressed_features`.
- `Part.undo_group`, once that Kernel PR has landed: suppress two nodes inside `with part.undo_group("x"):`, then one `part.undo()` restores both. Until then the test is not run from a private stack.
- `tests/test_active_feature_brep.py` keeps the existing bracket volume. New occ volume rows live in that occ-marked file.

Shared registry, planned: `PALETTE_COMMANDS`, `HELP_CHORDS` (`Ctrl+Shift+B`, reserved by U9), the drawing-buckets command row. Not planned: `PRIMARY_TOOLBAR`, `TARGETED_SUBSET`, `GEOMETRY_HASH_VERSION`, `undo_scope` chrome kinds (`tree_suppress` stays).

Hardware quick run: pending. The change touches `kenforma/ui/`. Phase 2 reports a box proof. It does not wait on a hosted run. This spec commit does not run tests.

## Settled with Andrew

Both recommendations are accepted. They are not open questions.

1. **Persisted syntax.** Suppression is recorded as a module-scope `part.suppress("Name")` line in the source. The receiver is the part variable on the defining call. Deleting every such module-scope line is unsuppress. The string form, while the file is running, sets the flag and pushes no undo entry. `Part.suppress(node)` stays the program API and records one undo entry through `Part.undo_group` (item 12). U5 does not touch `Part._undo_stack`. It is not a `suppressed=True` keyword, and it is not a comment.

2. **Dependents.** Dependents of a suppressed feature are skipped and greyed, with a reason shown. That state is derived at rebuild time and not persisted. The suppress line stays immediately after the definition. Registration resolves face selectors against every feature, suppressed or skipped, and records the owning feature, so a later reference reaches the skip instead of dying at registration. Sources come from the build graph, `feature_sources`, which this row adds, over every reference key, keyed by node identity. Unsuppress of the source restores them on the next rebuild, with no second line in the file. Item 10 says what a union, a difference, and an intersection do when a body, the base, or the tool is suppressed. A suppressed difference base drops the tool as well.

## UI review 5326086810

| Item | How the spec addresses it |
|---|---|
| Blocker: `setText` empties the QScintilla undo stack and calls `setModified(False)`, so editor Ctrl+Z cannot undo a Suppress and the buffer reads unmodified | Item 8. One call to U6 #2635's `KenformaEditor.replace_spans(edits, *, label, source_undo=None)`, with the list of non-overlapping edits inside one `beginUndoAction` / `endUndoAction`. `replace_span` is the one-edit wrapper. Not `setText`. One Ctrl+Z restores the buffer byte for byte, including a suppress that pins a later sibling and an unsuppress of lines far apart. `is_modified()` is true afterwards. |
| Blocker: suppressing an auto-named feature (`Boss2`) writes a name that drifts when an earlier bare call is added | Item 5. Pin `name=` with #2608's `predict_auto_names` and `_later_auto_pins`, in the same edit. If the walk cannot line the call up, refuse with `Kenforma can't tell which call makes Boss1.` The test inserts an earlier bare extrude and checks the pinned body stays suppressed. |
| Use the part's real variable, not a hard-coded `part` | Item 4. The statement is `<receiver>.suppress(...)`. |
| Unsuppress deletes the line wherever it sits | Item 4. Every module-scope suppress of that name is deleted. A copy inside a function, loop, or `if` refuses, and the buffer stays. |
| Decision 5 literal asserts | The table above. Tests assert each sentence with `==`, including the file-suppress tooltip and the one skip sentence in the tree tooltip and in `RunResult.warnings`. |
| `Ctrl+Shift+B` is free; U9 reserves it | Item 1. One window-level shortcut, same enable rule as the menu item. U9 reserves the chord. |
| STEP must not double the skip warning | Item 6. `RunResult.warnings` holds the skip sentence once. |

## UI approval 5326109028

UI approves the UI half at `97edb4e3`. Two notes from that review are folded here.

| Note | How the spec addresses it |
|---|---|
| Name pins plus the new suppress line, or an unsuppress that deletes lines far apart, must still be one undo step | Item 8. One call to `KenformaEditor.replace_spans(edits, *, label, source_undo=None)` with the list of non-overlapping edits, applied inside one `beginUndoAction` / `endUndoAction`. `replace_span` is the one-edit wrapper. The test is one Ctrl+Z restoring the buffer byte for byte. |
| Drop the stale `Ctrl+B` is box select clause | Removed. The chord that matters is `Ctrl+Shift+B`, which is free, reserved by U9, and bound once. |

## Kernel review 5846863643

REQUEST CHANGES on `4554f34d`. Andrew's line placement stays: the suppress line is inserted immediately after the definition. Option (b), inserting it after the last feature, is not used. Option (a) is the fix. The re-review below replaces the name, key-list, boolean, and whole-part rows of this table.

| Item | How the spec addresses it |
|---|---|
| Blocker: a suppress line immediately after the definition makes `fillet('A.top')` raise `KeyError` at registration, so the dependent never reaches skipped and greyed | Items 4 and 6. The line stays where Andrew put it. The registry covers suppressed and skipped features. The rebuild skips and greys the dependent. |
| Names resolve through #2608, with a named refusal for an unknown name, a duplicate, and a suppress before its definition | Item 9, as corrected by the re-review. `get_feature`, not `feature_for_stem`. |
| Dependents come from the build graph over every reference key | Item 6, as corrected by the re-review. `feature_sources` is new, and the six missing keys each have a test. |
| Boolean rules | Item 10, as corrected by the re-review. A suppressed base drops the tool. Today that case raises `FeatureBuildError`. |
| Suppressed or skipped features publish no face ids; survivors' hashes stay unchanged | Item 11. `propagate_all` uses the active walk. A skipped dependent's flag stays false, so its `feature_geometry_hash` does not gain `suppressed\|true`. Part hash with nothing suppressed, suppress then unsuppress, and string form versus node form are each byte-identical. |
| Program undo is Kernel's `Part.undo_group` | Item 12. Kernel PR #2639 (`seat/kernel-undo-group`). U5 does not touch `Part._undo_stack`. |
| Tests for a chain of dependents, and for suppressing the whole part | Item 13, as corrected by the re-review below. |

## Kernel re-review 5846994169

REQUEST CHANGES on `f93890c4`. Five fixes, all in this text. Kernel had already accepted the registration blocker, the face-id and hash rules, and `Part.undo_group`. Those stay. The registration registry now also covers skipped features, which that acceptance needs for the byte-identical unsuppress.

| Item | Section |
|---|---|
| (a) Refusals use `get_feature`, which raises `AmbiguousFeatureName`. `feature_for_stem` never raises. `FeatureNameError` is defined next to it. The duplicate literal is `ambiguous_name_message`. A pending miss tells "before the definition" from "unknown". | Item 9. Decision 5, the duplicate row. Plan, the `feature_names.py` bullet. |
| (b) `feature_sources` is new U5 code. The six missing keys each have a test: sketch `source_face`, extrude/cut `up_to`, fillet/chamfer `selectors`, draft `faces`/`neutral`, shell `openings`, loft `sketches`. | Item 6, the key table. Tests, the `feature_sources` bullet. |
| (c) A suppressed difference base drops the tool and yields `NoActiveSolid` when nothing else stands. Today that case raises `FeatureBuildError`; it does not leave 785.398 mm³. Intersection consumes both operands and asserts 1000 mm³ on a non-coincident fixture, derivation in a comment. | Item 10. |
| (d) The new no-bar sentence is deliberate. The pins at `tests/test_active_feature_brep.py:351-352`, `:917`, and `tests/test_ui_selected_feature.py:36` update. UI review 5326202406 B1 amends who is named. | Item 13. |
| (e) The registration registry includes skipped features, so unsuppress hashes back to the original. | Item 6, the two-views paragraph. Item 11. The registration test. |

## Kernel re-review 5847064486 and UI 5326202406

Kernel confirms (a), (c), (d)'s pins, (e), and item 12. One required gap, plus nits. UI B1 is the sketch-shaped empty sentence. Phase 2 waits for #2608.

| Item | Test |
|---|---|
| `sweep` / `cut_sweep` `params['spine']` | `test_suppressed_spine_skips_sweep_and_cut_sweep` |
| Mirror about `plane_from_face` is a dependency. `FeatureNode.plane_source_face: Optional[str] = None` holds the face handle string and survives copy, deepcopy, pickle, and undo. | `test_mirror_about_boss_top_skips_when_boss_is_suppressed`, `test_mirror_plane_source_face_leaves_the_hash_unchanged`, `test_mirror_plane_source_face_survives_copy_pickle_and_undo` |
| `Keep` is after the boolean | `test_keep_after_the_boolean_is_the_baseline` |
| Boolean operands from `node.children` when names repeat | `test_boolean_operands_use_children_when_names_repeat` |
| U5's build lands after #2608 | none; the build does not start before that merge |
| Runner raises a still-pending name; the program API raises at the call | `test_runner_raises_for_a_name_still_pending`, `test_program_suppress_of_an_unknown_name_raises_at_the_call` |
| Item 12. Kernel PR #2639 (`seat/kernel-undo-group`, head `5eb615a2`) | `test_undo_group_restores_two_suppresses` |
| A sketch/extrude name collision returns the extrude | `test_suppress_shared_name_suppresses_the_extrude` |
| B1. Suppressed sketch: `no active solid: 'flange_profile' is suppressed` | `test_bracket_with_only_flange_profile_suppressed` |
| Empty part, no bar: `no active solid: the part has no features` | `test_empty_part_with_no_bar` |
| Two names, comma, no "and" | `test_two_suppressed_names_join_with_a_comma` |
| Cap at three, then `and N more` | `test_no_active_solid_caps_at_three_names` |
| Docstring pins the text; rename the `4c01bc7b` test | `test_no_active_solid_message_names_suppressed_features` |

## Kernel re-review 5847219307

REQUEST CHANGES on `cd3aa734`, text only. The spine key and the mirror-dependency decision hold. This revision writes the `plane_source_face` contract.

| Item | Where |
|---|---|
| `FeatureNode.plane_source_face: Optional[str] = None`, next to `method: str = ''`. The value is the face handle string. It survives copy, deepcopy, pickle, and undo. An old node reads `None`. It stays out of `params`, the feature hash, `to_dict`, and STEP. | Item 6. Plan, `kenforma/part/__init__.py`. Test `test_mirror_plane_source_face_survives_copy_pickle_and_undo`. |
| Item 12 cites #2639 | Item 12, the dependency paragraph, and the fold table above. |
| The feature hash reads kind, name, params, and `suppressed` | Item 6. |
