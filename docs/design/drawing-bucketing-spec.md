# Kenforma drawing context — command bucketing spec

Seat: Kenforma UX (design research). Status: proposal, read-only audit. Pinned to `main` @ `05dd2781` (05dd278103be633125195bca740f92794942a42c, "Stop untitled unsaved_*.kenforma files…", #2546). All file:line citations are at that commit; paths are under `kenforma/ui/` unless another package is named. Written 2026-09-25.

## 1. Summary

Andrew's "10,000 options" is really about **520 places a command shows up** (plus about 35 key chords). Those places cover **207 command objects, or 202 distinct commands** once you merge entries that share a handler. The count assumes a fresh install with a `.kendraw` open and the Drawing tab active; recent files can add up to 11 more rows.

Only **14 of the 202 are drawing-native**. The rest leak in from other contexts:
- 85 part-face PMI declarations filed under the "Drawing" menu;
- about 50 part-modelling and sketch commands;
- about 30 3D-view commands;
- 4 assembly commands.

Nothing changes when a drawing is open: the menu bar and toolbar are identical, and the 3D context menus stay live on the 3D tab of the drawing document.

What makes it feel like 10,000:
- an 86-row flat Drawing menu;
- a 102-row flat right-click menu on any face;
- a 177-row "All commands…" palette, which harvests every menu leaf and keeps near-duplicate titles;
- 5 of the 11 toolbar buttons being part or assembly verbs;
- 3D chrome (Home, Fit, box filter, a "SOLID" mode chip) sitting above the sheet.

**After** the proposal, a drawing shows 5 app-toolbar buttons plus **9 primary verbs** spread over three live groups:
- **Layout**: 4
- **Annotate**: 3
- **Check & Export**: 2
- **Tables** and **Sheet**: 0 each. These two groups are specified but stay hidden until the Drawings seat ships verbs for them.

The rest of the 207 is tiered as follows:
- 4 overflow verbs, plus 2 options that stay in the Suggest panel;
- 12 app menu-bar items (File/Edit/Git/Help);
- 13 Ctrl+K-only commands;
- 11 context-menu-only commands;
- **151 hidden** in drawing context.

"All commands…" drops from 177 rows to about 42. The blank Ctrl+K palette stays at 8 rows, but it becomes mode-scoped and made of drawing verbs only.

## 2. Before audit

### 2.1 How the count was done
- **Source:** GitHub connector, read-only, on `Kenforma-foundation/kenforma` at 05dd2781. I fetched the recursive tree (2829 blobs), then either fetched each file or used a local copy whose git blob SHA matched 05dd exactly. Nothing was cloned.
- **Menus:** walked `_setup_menu` (mainwindow.py:9353–9624) and its submenu builders.
- **Palette:** simulated `bind_catalog` (command_palette.py:294) and `harvest_menu_commands` (command_palette.py:357) over that menu tree.
- **Context menus:** ran the Qt-free menu models (`context_menu.entries_for`, `viewport_ring`, `drawing_preview_controller.sheet_menu_entries`) under a stub to get exact entry lists.
- **Not done:** nothing was run in a live Qt GUI.

**Scope.** "Drawing context" here means a `.kendraw` document is open. `_palette_mode` (mainwindow.py:397) detects that by file suffix, and `_update_drawing_target` (mainwindow.py:9195) enables only Suggest, Export SVG and Export PDF for it. `runner._extract_part` (runner.py:894) returns the part the drawing references, and that part loads into the 3D tab (mainwindow.py:10494–10497). So every 3D menu is live inside a drawing document; a drawing is really a sheet tab sitting next to a live part. The menu bar is the same object in every mode, and no code hides or disables part commands when a drawing is open.

### 2.2 Per-surface counts (with the Drawing tab active)

| Surface | Code | Entries | Notes |
|---|---|---|---|
| Menu bar | `_setup_menu` mainwindow.py:9353–9624 | **173 leaves**: 172 fixed + 1 recent placeholder | File 9 + Open Recent ▸ (placeholder, or ≤10 files + Clear), Edit 3, Git 3, Run 2, Export 3, View 17 + Section ▸ 7 (menu 3405) + Sketch on Plane ▸ 26 (menu 3542) + Box-select ▸ 3 (menu 8344), Features 10, **Drawing 86** (9490–9613), Help 3 |
| └ Drawing menu | mainwindow.py:9490–9613 | 86 | Suggest dimensions… plus 85 part-face declarations: Mark as datum, Declare tolerance, Declare dimension, Place PMI here, and 81 "Mark as …" modifiers. All 85 need a face picked on the 3D tab and write `part.named_face(…)` source (e.g. `_place_datum_on_face` 3898). |
| Primary toolbar | `PRIMARY_TOOLBAR` primary_chrome.py:238–295, populated mainwindow.py:318–337 | 11 buttons + "Auto" checkbox (307) | new, open, save, run, **sketch, extrude, mate, hole, fillet**, draw (= Suggest), search. The five in bold are part/assembly verbs. |
| Viewport header | viewport.py:322–358 | 5 buttons + mode chip + tab bar | Home 693, Fit 704 (both act on the 3D camera), box-filter Auto/Instances/Faces 354. The chip at 562 reads **SOLID**. Tabs at 361: 3D, one tab per sketch, and Drawing (3004). |
| Drawing tab | drawing_preview.py:450–456 | 3 | Fit, 1:1, Edit sheet |
| Suggest dimensions dock | suggest_dimensions_panel.py; dock at mainwindow.py:9151–9176 | 5 controls + 2 row actions | Suggest dimensions 249, AI polish 254, Re-run after insert 267, Copy all 290, Insert all 294; row menu: Insert before export 620, Copy this block 622 |
| Command palette, blank query | `empty_query_commands` primary_chrome.py:558, `_MODE_PROMOTED` 541–549 (#2524) | 8 + "All commands…" | Drawing defaults: draw, export_svg, export_pdf, declare_dimension, declare_tolerance, new, open, save. Recents come first and are **not mode-scoped**. |
| Command palette, "All commands…" | `PALETTE_COMMANDS` primary_chrome.py:323–423 (45) + harvest | **177** | 45 catalog + 132 harvested menu leaves. 41 menu leaves are dropped because their titles match, and dedupe is by exact title only (command_palette.py:316). |
| Right-click on the sheet (radial ring) | `DrawingView.contextMenuEvent` drawing_preview.py:265 → `sheet_menu_entries` drawing_preview_controller.py:209–220 | 3 | Edit sheet, Fit, Actual size. Same ring everywhere on the sheet; nothing is specific to views, dimensions or tables. |
| Right-click on a face (3D tab) | `context_menu.entries_for` (labels from 1101/1170 on), QMenu mainwindow.py:1945–1983 | **102** flat + 5-button strip (TOOLBAR_MAX context_menu.py:1110) | 17 general rows + the same 85 PMI rows as the Drawing menu |
| Right-click on an edge (3D) | context_menu.py:3876–3890 + common tail | 9 | Copy/Insert edge id, Fillet/Chamfer this edge, Properties, Fit, Home, Mate, Named faces |
| Right-click on empty space (3D) | context_menu.py:3923–3962 | 7 | Fit to view, Home view, Mate two faces, Named faces, Sketch on plane, Drag dimension, Drag depth |
| Right-hold ring (3D) | viewport_ring.py:102–116 | 6 | Mate, Named faces, Drag dimension, Drag depth, Transparent, Open this part |
| Feature tree (left pane) | feature_tree.py:1309–1362; chrome 345–357 | 5 + 3 chrome buttons | Edit, Move up, Move down, Rebuild from, Rebuild all; ◀ ▶ ▶all |
| Key chords | `HELP_CHORDS` primary_chrome.py:181–218; viewport shortcuts mainwindow.py:353–377; viewport_keys.py:29 | 29 help rows; S/Home/F/I; Hold-M + numpad 1/3/7/0; Ctrl+1..9 for recents | Only **one** Drawing chord exists (Ctrl+Shift+D, line 216). F, Home and I are WidgetWithChildren shortcuts on the viewport, and the Drawing panel is a child of it, so **F on the Drawing tab fits the hidden 3D camera, not the sheet.** |

Adding up the non-chord surfaces gives about 520 exposure points: 173 + 12 + 7 + 3 + 7 + 177 + 3 + 107 + 9 + 7 + 6 + 8. Under them sit 207 command objects (§4) and about 202 distinct handlers.

By class (§4 "Class" column):
- 85 part-PMI declarations;
- 49 part modelling / sketch / tree;
- 29 3D-view;
- 20 app-global;
- **14 drawing-native**;
- 4 assembly;
- 2 dev;
- 2 samples;
- 1 stub;
- 1 drawing-adjacent (PMI inspector).

### 2.3 Duplicates
1. **One action, two palette titles:**
   - "Command" and "Command palette": the palette lists itself twice.
   - "Named faces" and "Named Faces".
   - "PMI inspector" and "PMI".

   Cause: catalog rows carry `action_attr`, harvested rows don't, and the fallback dedupe compares exact titles (command_palette.py:313–317).
2. **One handler, two labels:**
   - "Extrude" (toolbar primary_chrome.py, action mainwindow.py) is Extruded Boss/Base: it writes `part.extrude` from one selected sketch. Edit Feature… stays on `_edit_selected_feature`.
   - Toolbar "Draw" is Suggest dimensions….
   - Toolbar "Sketch" opens Sketch on Plane.
3. **One label, two different actions:**
   - "Hour path" is both the Help tour (9618) and the View dock toggle (9459). The palette silently drops the dock toggle.
   - "Fit" and "Home" appear twice on the Drawing tab: the header buttons move the 3D camera, while the panel's Fit fits the sheet.
4. **The same command in 3 to 9 places:**
   - Each of the 85 PMI rows appears in the Drawing menu, the face menu and the palette, which is 255 exposures.
   - Mate Two Faces appears in View, the toolbar, the face/edge/empty menus, the hold ring, the palette, Ctrl+M and Hold-M.
   - Hole, Fillet and Chamfer each appear in Features, the toolbar (Hole, Fillet), the face and edge menus, and the palette.
   - Box-select appears in the View menu, the header bar and the palette.
   - Suggest dimensions appears in the Drawing menu, toolbar, dock button, palette, Ctrl+Shift+D and blank palette. That one is fine, because it is the everyday verb.
5. **Near-duplicates:**
   - Section ▸ Through Selected Face vs "Section through this face".
   - Sketch on Plane ▸ On Selected Face vs "Sketch on this face".
   - "Rename face…" (Named Faces alias) vs "Name this face…" (`part.rename_face`).
   - "Insert face id" (hovered face, key I) vs "Insert face id at cursor" (picked face).

### 2.4 Leaks and defects in drawing context
- **Part and assembly commands stay live:**
  - Features menu, Section ▸, Sketch on Plane ▸, Box-select ▸.
  - Feature DAG, Interference, Presentation PMI, Mate distances.
  - Toolbar Sketch, Extrude, Mate, Hole, Fillet.
  - Chords Ctrl+M, Ctrl+Shift+H/E/I/3/4, Hold-M + numpad.
  - The whole face/edge/empty context menu and the hold ring on the 3D tab.
  - The feature tree and its rollback chrome.
- **The "Drawing" menu isn't a drawing menu.** 85 of its 86 rows are part MBD authoring. They need a face selected on the 3D tab and they edit the part script. The sheet reads the results through `Drawing.declared_dimensions` (drawing/document.py:928) and `sheet_declared_dimensions` (963). I did not verify what these slots do when the editor buffer is the `.kendraw` itself; see Q1.
- **A stub row is harvested:** the disabled "(no recent files)" row (mainwindow.py:10908). `harvest_menu_commands` only skips separators (command_palette.py:372), not disabled actions.
- **The mode chip reads "SOLID" on the Drawing tab** (viewport.py:562, mate_chrome.py:42). No DRAWING indicator exists.
- **F, Home and the header Home/Fit act on the invisible 3D camera** while the sheet is showing. `_on_tab_changed` (viewport.py:3086) only swaps the stack page and leaves the header chrome as it was.
- **File → New always makes a Part** (new_document.py). There is no way to start a drawing from the UI.
- **The blank palette in drawing mode** promotes `declare_dimension` and `declare_tolerance` (primary_chrome.py:546–547). Both refuse to run without a 3D face selection. Recents aren't filtered by mode, so a part recent such as Hole shows up in a drawing.
- **The Drawing API exists but has no UI verbs.** Nothing in the UI reaches views, sections, details, standard layout, sheets, revise/release, parts lists, BOMs, revision blocks, balloons, GD&T, datum symbols, surface finish, welds, hole or detail callouts, DXF/DWG, or coverage checks. The code for them: drawing/document.py `Drawing.view` 545, `annotate` 556, `add_sheet` 564, `revise` 614, `standard_layout` 1310, `release` 1540, `export` 1873, `stale_part_refs` 770, `unshown_tolerances` 891, `unshown_dimensions` 995, `uncovered_declarations` 1152; plus drawing/section.py, detail.py, assembly.py, bom.py, layout/title_block.py, sheet.py, the annotation modules, backend/dxf.py and dwg.py. This is why the Tables and Sheet groups are empty today.

## 3. Proposed buckets

**Model.**
- SolidWorks' drawing CommandManager has tabs View Layout, Annotation, Sketch and Evaluate, and Sheet Format is a separate toolbar (Edit Sheet Format, Title Block Fields, Automatic Border).
- NX Drafting's Home tab has View, Dimension, Annotation and Table groups plus Sheet, and Drafting Tools has a Drawing Format group.
- Fusion's Drawing tab has Create, Modify, Geometry, Dimensions, Text, Symbols, Insert, Tables and Export.

Sources: help.solidworks.com (CommandManager / Sheet Format toolbar), Siemens NX Drafting documentation, help.autodesk.com Fusion "Drawing tab" reference. Confirmed by web search on 2026-09-25.

**Kenforma uses five groups:** Layout, Annotate, Tables, Sheet, Check & Export.
- There is no Sketch group, because Kenforma has no drawing-sketch API.
- SW's Evaluate and Fusion's Export merge into one end-of-flow group, because together they hold 3 live verbs today.
- A group is **rendered only if it has at least one live verb**. That means Tables and Sheet are hidden today rather than shown as empty placeholder tabs; this follows the house rule that stubs don't ship.

**Rules:**
- **Chrome:** labels first, following in-repo U2. Icons are a proposal only; see Q5.
- **Size:** at most 8 primary verbs per group. Everything else goes in "More…" or Ctrl+K.
- **Placement:** the strip replaces the Drawing tab's current Fit / 1:1 / Edit sheet button row (drawing_preview.py:450–456). It is one group-tab row plus the verbs of the active group, the way SolidWorks' CommandManager works.
- **App toolbar in drawing context:** New · Open · Save | Run (F5 = re-render) · Auto | Search. That is 5 buttons, down from 11. Draw moves into Annotate, and Sketch, Extrude, Mate, Hole and Fillet are hidden.
- **At most 9 buttons visible at once today** (5 + 4), which fits the ≤12 house limit.

### 3.1 Layout (SW View Layout / NX View / Fusion Create)
Primary, in order:
1. Edit sheet (drag views / resize dims)
2. Fit sheet (F, Home)
3. 1:1
4. Sheet | 3D (tab toggle)

More…:
- Named faces panel
- Toggle viewport (Ctrl+\\)

Proposed new verbs, not counted (need Drawings API): Base view, Section view, Detail view, Standard layout, Assembly view. When those land, the primary row becomes: Base view · Section · Detail · Standard layout · Edit sheet · Fit · 1:1 · Sheet|3D. That is 8.

### 3.2 Annotate (SW Annotation / NX Dimension + Annotation / Fusion Dimensions, Text, Symbols)
Primary, in order:
1. Suggest dimensions (Ctrl+Shift+D)
2. Insert all
3. Copy all

More…:
- Suggest panel (toggle)

The panel's own options (AI polish, Re-run after insert) and its row menu stay where they are.

Ctrl+K-only, with a "(part)" suffix: Declare dimension…, Declare tolerance…, Mark as datum…, Place PMI here….

Hidden: the 81 "Mark as …" modifier rows. They are replaced by one proposed **Modifiers…** item on right-click of a dimension (§6.3).

Proposed new verbs, not counted: Dimension, Note, GD&T frame, Datum symbol, Surface finish, Balloon, Hole callout, Weld symbol, Detail callout. When those land, Insert all and Copy all go back into the Suggest panel and the primary row becomes: Suggest · Dimension · Note · GD&T · Datum · Surface finish · Balloon · Hole callout. Weld and Detail callout go to More….

### 3.3 Tables (NX Table / Fusion Tables). Hidden: 0 live verbs
Proposed: Parts list (annotation `parts_list`), BOM (drawing/bom.py), Revision table (annotation `revision_block`).

### 3.4 Sheet (SW Sheet Format / NX Sheet, Drawing Format). Hidden: 0 live verbs
Proposed: Add sheet (`Drawing.add_sheet` 564), Sheet size & scale (sheet.py `Sheet`), Title block (layout/title_block.py), Revise (614), Release (1540). Also consider "New drawing", which is missing from File → New today (see Q3).

### 3.5 Check & Export (SW Evaluate / Fusion Export)
Primary, in order:
1. Export PDF…
2. Export SVG…

More…:
- PMI inspector (Ctrl+Shift+T)

Ctrl+K-only: Export STEP… (it exports the part, not the sheet).

Proposed new verbs, not counted:
- Check coverage, built on `unshown_dimensions`, `uncovered_declarations` and `unshown_tolerances`;
- Stale part references (`stale_part_refs`);
- Export DXF, Export DWG (backend/dxf.py, dwg.py).

When those land, the primary row becomes: Check · PDF · SVG · DXF · DWG.

### 3.6 Menu bar in drawing context
**File, Edit, Git, Run, Export, Drawing, Help.**
- **File:** unchanged, minus the two sample loaders, which become Ctrl+K-only.
- **Run:** Run only. Run with Solve is hidden.
- **Export:** PDF and SVG only. STEP becomes Ctrl+K-only.
- **Drawing:** rebuilt as a flat 11-row menu with group headings, mirroring the strip's primary + More… verbs. Menu and strip must stay in step.
- **Help:** tour and Keyboard Shortcuts.
- **Removed in drawing context:** View and Features. View's surviving items (Toggle viewport, Named faces, PMI) move into Drawing.

### 3.7 AFTER counts

| Tier | Count |
|---|---|
| Primary visible, drawing strip | **9**: Layout 4, Annotate 3, Tables 0, Sheet 0, Check & Export 2 |
| App toolbar (+ menu) | 5 |
| Overflow ("More…") | 4 (+2 panel options kept in the Suggest panel) |
| App menu bar only | 12 |
| Ctrl+K-only | 13 |
| Context-menu-only | 11 |
| Hide in drawing context | **151** |
| Total | 207 |
| "All commands…" palette rows | 177 → about 42 |
| Blank Ctrl+K | 8 → 8, but mode-scoped and drawing-only |
| Largest context menu in a drawing doc | 102 → 8 |

## 4. Full mapping table

Tier legend:
- **Primary**: visible on the drawing strip.
- **Overflow**: "More…" on the strip plus the Drawing menu.
- **Overflow (panel option)**: stays inside the Suggest panel.
- **App menu bar / Toolbar+menu**: global chrome, unchanged.
- **Ctrl+K-only**: searchable, not in any chrome.
- **Context-menu-only**: right-click only.
- **Hide**: absent from menus, toolbar, palette and chords while a `.kendraw` is active. It stays exactly as today in part and assembly contexts.

"palette" in the Where column means the row is in "All commands…", either as a catalog row (primary_chrome.py:323–423) or harvested (command_palette.py:357).

| # | Command id (code) | Current label | Where today (file:line @05dd) | Class | Bucket | Tier | Rationale |
|---|---|---|---|---|---|---|---|
| 1 | `_new_action` | New (Ctrl+N) | mainwindow.py:243 spec; menu File 9366; toolbar primary_chrome.py:238; palette primary_chrome.py:323-423 | app | App | Toolbar+menu | Global; stays. Note: always makes a Part (new_document.py) — see Q3. |
| 2 | `_open_action` | Open (Ctrl+O) | mainwindow.py:245; File 9367; toolbar primary_chrome.py:243; palette | app | App | Toolbar+menu | Global; opens .kendraw too. |
| 3 | `_save_action` | Save (Ctrl+S) | mainwindow.py:249; File 9378; toolbar primary_chrome.py:248; palette | app | App | Toolbar+menu | Global. |
| 4 | `_run_action` | Run (F5) | mainwindow.py:251; Run 9432; toolbar primary_chrome.py:254; palette | app | App | Toolbar+menu | Re-renders the sheet; the drawing "rebuild". |
| 5 | `_search_action` | Command palette (Ctrl+K) | mainwindow.py:278; Edit 9400; toolbar primary_chrome.py:291; palette row "Command" + harvested "Command palette" | app | App | Toolbar+menu | Global; palette lists itself twice today (dup). |
| 6 | `_close_action` | Close (Ctrl+W) | mainwindow.py:247; File 9376; palette | app | App | App menu bar | Global. |
| 7 | `save_document_as` | Save As (Ctrl+Shift+S) | File 9379; palette | app | App | App menu bar | Global. |
| 8 | `set_projects_dir` | Set Projects Directory… | File 9382; palette (harvested) | app | App | App menu bar | Preference; menu only. |
| 9 | `close` | Exit (Ctrl+Q) | File 9384; palette | app | App | App menu bar | Global. |
| 10 | `_recent_menu` | Open Recent ▸ (≤10 files, Ctrl+1..9, Clear Recent) | File 9373; built mainwindow.py:10902-10922 | app | App | App menu bar | Global. Should record .kendraw per mode. |
| 11 | `recent_placeholder` | (no recent files) | mainwindow.py:10908 (disabled row); harvested into palette | stub | — | Hide | Disabled placeholder; harvest_menu_commands copies it into Ctrl+K as a do-nothing row. |
| 12 | `_undo_action` | Undo (Ctrl+Z) | Edit 9397; key 9404; palette | app | App | App menu bar | Global (editor undo). |
| 13 | `_redo_action` | Redo (Ctrl+Y / Ctrl+Shift+Z) | Edit 9398; keys 9408-9419; palette | app | App | App menu bar | Global. |
| 14 | `_commit_action` | Commit… (Ctrl+Shift+G) | mainwindow.py:253; Git 9423; palette | app | App | App menu bar | Global VCS. |
| 15 | `_commit_and_push` | Commit Push… | Git 9426; palette | app | App | App menu bar | Global VCS. |
| 16 | `_show_git_log` | Log | Git 9428; palette | app | App | App menu bar | Global VCS. |
| 17 | `start_hour_path_tour` | Hour path (tour) | Help 9618; palette catalog "Hour path" | app | App | App menu bar | Onboarding; Help only. |
| 18 | `_show_shortcuts` | Keyboard Shortcuts (Ctrl+?) | Help 9619; palette | app | App | App menu bar | Global. Its HELP_CHORDS table (primary_chrome.py:181-218) needs a Drawing section. |
| 19 | `_show_gl_diagnostics` | OpenGL Diagnostics | Help 9621; palette (harvested) | dev | App | Ctrl+K-only | Support/debug; keep out of menus in drawing context, reachable by search. |
| 20 | `open_hour_path_sample` | Open hour-path sample | File 9368; palette | sample | App | Ctrl+K-only | Sample loader; not an everyday verb. |
| 21 | `open_sample_bracket` | Open sample bracket | File 9370; palette | sample | App | Ctrl+K-only | Sample loader. |
| 22 | `_auto_run_cb` | Auto-run (checkbox "Auto") | mainwindow.py:307 (toolbar checkbox); palette catalog "Auto-run" | app | App | Ctrl+K-only | Toggle; keep the checkbox beside Run, palette row stays. |
| 23 | `_run_solve` | Run with Solve | Run 9433; palette | part | — | Hide | Runs the assembly/sketch constraint solver; nothing to solve on a sheet. |
| 24 | `_export_pdf_action` | Export PDF… | mainwindow.py:9441; Export 9444; palette; drawing blank-palette default | drawing | Check & Export | Primary | Everyday drawing deliverable. |
| 25 | `_export_svg_action` | Export SVG… | mainwindow.py:9439; Export 9443; palette; drawing blank-palette default | drawing | Check & Export | Primary | Everyday drawing deliverable. |
| 26 | `_export_step` | Export STEP… | Export 9437; palette | part | Check & Export | Ctrl+K-only | Exports the referenced part solid, not the sheet; rare from a drawing. |
| 27 | `_toggle_viewport` | Toggle Viewport (Ctrl+\) | View 9449; palette (harvested) | app | Layout | Overflow | Hides/shows the whole right pane; useful when editing .kendraw source. |
| 28 | `_home_action` | Home | mainwindow.py:697; View 9451; header viewport.py:693; key Home mainwindow.py:360; face/edge/empty menus context_menu.py:3928; palette | 3d | Layout | Context-menu-only | Acts on the 3D camera only. On the Drawing tab hide the header button and bind Home to Fit sheet. |
| 29 | `_fit_action` | Fit | mainwindow.py:702; View 9452; header viewport.py:704; key F mainwindow.py:365; context_menu.py:3923; palette | 3d | Layout | Context-menu-only | Fits the 3D camera, not the sheet — a second "Fit" beside the sheet Fit. Retarget to sheet on Drawing tab. |
| 30 | `_insert_face_action` | Insert face id (I) | mainwindow.py:711; View 9453; key I mainwindow.py:373; palette | 3d | Layout | Context-menu-only | Useful on the 3D tab for writing face bindings; keep there (key I + context menu), not on the strip. |
| 31 | `_mate_action` | Mate Two Faces (Ctrl+M) | mainwindow.py:675; View 9455; toolbar primary_chrome.py:270; empty/edge/face menus context_menu.py:3933; hold ring viewport_ring.py; palette | assembly | — | Hide | Assembly-only; leaks into drawing. |
| 32 | `_named_faces_action` | Named Faces (Ctrl+Shift+F) dock | mainwindow.py:8615; View 9456; context_menu.py:3940; hold ring; palette "Named faces" + harvested "Named Faces" | 3d | Layout | Overflow | Reference for binding views/dims to faces. Palette has two rows differing only by case. |
| 33 | `_feature_dag_action` | Feature DAG (Ctrl+Shift+E) dock | mainwindow.py:8665; View 9457; palette | part | — | Hide | Part feature graph; not a sheet concept. |
| 34 | `_jarvis_action` | JARVIS (Ctrl+Shift+J) dock | mainwindow.py:8716; View 9458; palette | dev | — | Hide | Dev/fixture harness dock; not a drawing verb. |
| 35 | `_hour_path_action` | Hour path dock toggle | mainwindow.py:8775; View 9459 (palette drops it as a title-dup of the tour) | app | App | Ctrl+K-only | Same label as Help ▸ Hour path (tour) but a different action; rename "Hour path panel". |
| 36 | `_interference_action` | Interference (Ctrl+Shift+I) dock | mainwindow.py:8815; View 9460; palette | assembly | — | Hide | Assembly clash check. |
| 37 | `_pmi_action` | PMI inspector (Ctrl+Shift+T) dock | mainwindow.py:8859; View 9461 "PMI"; palette "PMI inspector" + harvested "PMI" | drawing-adj | Check & Export | Overflow | Lists part declarations the sheet reads; a check tool. Two palette titles for one action. |
| 38 | `_presentation_action` | Presentation PMI (Ctrl+Shift+3) | mainwindow.py:8904; View 9462; palette (harvested) | 3d | — | Hide | 3D PMI presentation in the GL view; the sheet is the drawing presentation. |
| 39 | `_mate_distance_action` | Mate distances (Ctrl+Shift+4) | mainwindow.py:8958; View 9463; palette (harvested) | assembly | — | Hide | Assembly-only overlay. |
| 40 | `_suggest_view_action` | Suggest Dimensions Panel (dock toggle) | mainwindow.py:9178; View 9464; palette (harvested) | drawing | Annotate | Overflow | Panel toggle; Suggest itself opens it. |
| 41 | `_pick_selection_tint` | Selection Tint… | View 9466; palette (harvested) | 3d | App | Ctrl+K-only | 3D colour preference. |
| 42 | `_pick_highlight_tint` | Highlight Tint… | View 9467; palette (harvested) | 3d | App | Ctrl+K-only | 3D colour preference. |
| 43 | `_pick_part_tint` | Part Tint… | View 9468; palette (harvested) | 3d | App | Ctrl+K-only | 3D colour preference. |
| 44 | `section:XY plane (look down Z)` | View ▸ Section ▸ XY plane (look down Z) | section_plane.py:112 via mainwindow.py:3369; menu 3405; palette (harvested) | 3d | — | Hide | 3D clipping plane on the GL view, not a drawing section view. Real section views = proposed Layout ▸ Section. |
| 45 | `section:XZ plane (look down Y)` | View ▸ Section ▸ XZ plane (look down Y) | section_plane.py:113 via mainwindow.py:3369; menu 3405; palette (harvested) | 3d | — | Hide | 3D clipping plane on the GL view, not a drawing section view. Real section views = proposed Layout ▸ Section. |
| 46 | `section:YZ plane (look down X)` | View ▸ Section ▸ YZ plane (look down X) | section_plane.py:114 via mainwindow.py:3369; menu 3405; palette (harvested) | 3d | — | Hide | 3D clipping plane on the GL view, not a drawing section view. Real section views = proposed Layout ▸ Section. |
| 47 | `section:Through Selected Face` | View ▸ Section ▸ Through Selected Face | mainwindow.py:3377; menu 3405; palette (harvested) | 3d | — | Hide | 3D clipping plane on the GL view, not a drawing section view. Real section views = proposed Layout ▸ Section. |
| 48 | `section:Drag the Cut` | View ▸ Section ▸ Drag the Cut | mainwindow.py:3382; menu 3405; palette (harvested) | 3d | — | Hide | 3D clipping plane on the GL view, not a drawing section view. Real section views = proposed Layout ▸ Section. |
| 49 | `section:Flip the Cut` | View ▸ Section ▸ Flip the Cut | mainwindow.py:3389; menu 3405; palette (harvested) | 3d | — | Hide | 3D clipping plane on the GL view, not a drawing section view. Real section views = proposed Layout ▸ Section. |
| 50 | `section:Clear the Cut` | View ▸ Section ▸ Clear the Cut | mainwindow.py:3394; menu 3405; palette (harvested) | 3d | — | Hide | 3D clipping plane on the GL view, not a drawing section view. Real section views = proposed Layout ▸ Section. |
| 51 | `sketch:Pick a Face` | View ▸ Sketch on Plane ▸ Pick a Face | mainwindow.py:3431; menu 3542; palette (harvested; "Pick a Face" also a catalog row); toolbar "Sketch" primary_chrome.py:260 opens this | part | — | Hide | Part sketching. Drawing sketch geometry (SW "Sketch" tab) has no API yet. |
| 52 | `sketch:XY plane` | View ▸ Sketch on Plane ▸ XY plane | sketch_on_plane.py:109 via 3440; menu 3542; palette (harvested; "Pick a Face" also a catalog row); toolbar "Sketch" primary_chrome.py:260 opens this | part | — | Hide | Part sketching. Drawing sketch geometry (SW "Sketch" tab) has no API yet. |
| 53 | `sketch:XZ plane` | View ▸ Sketch on Plane ▸ XZ plane | sketch_on_plane.py:110 via 3440; menu 3542; palette (harvested; "Pick a Face" also a catalog row); toolbar "Sketch" primary_chrome.py:260 opens this | part | — | Hide | Part sketching. Drawing sketch geometry (SW "Sketch" tab) has no API yet. |
| 54 | `sketch:YZ plane` | View ▸ Sketch on Plane ▸ YZ plane | sketch_on_plane.py:111 via 3440; menu 3542; palette (harvested; "Pick a Face" also a catalog row); toolbar "Sketch" primary_chrome.py:260 opens this | part | — | Hide | Part sketching. Drawing sketch geometry (SW "Sketch" tab) has no API yet. |
| 55 | `sketch:On Selected Face` | View ▸ Sketch on Plane ▸ On Selected Face | mainwindow.py:3448; menu 3542; palette (harvested; "Pick a Face" also a catalog row); toolbar "Sketch" primary_chrome.py:260 opens this | part | — | Hide | Part sketching. Drawing sketch geometry (SW "Sketch" tab) has no API yet. |
| 56 | `sketch:Draw Line / Circle` | View ▸ Sketch on Plane ▸ Draw Line / Circle | mainwindow.py:3459; menu 3542; palette (harvested; "Pick a Face" also a catalog row); toolbar "Sketch" primary_chrome.py:260 opens this | part | — | Hide | Part sketching. Drawing sketch geometry (SW "Sketch" tab) has no API yet. |
| 57 | `sketch:Draw Arc` | View ▸ Sketch on Plane ▸ Draw Arc | mainwindow.py:3461; menu 3542; palette (harvested; "Pick a Face" also a catalog row); toolbar "Sketch" primary_chrome.py:260 opens this | part | — | Hide | Part sketching. Drawing sketch geometry (SW "Sketch" tab) has no API yet. |
| 58 | `sketch:Draw Rectangle` | View ▸ Sketch on Plane ▸ Draw Rectangle | mainwindow.py:3463; menu 3542; palette (harvested; "Pick a Face" also a catalog row); toolbar "Sketch" primary_chrome.py:260 opens this | part | — | Hide | Part sketching. Drawing sketch geometry (SW "Sketch" tab) has no API yet. |
| 59 | `sketch:Draw Polygon` | View ▸ Sketch on Plane ▸ Draw Polygon | mainwindow.py:3465; menu 3542; palette (harvested; "Pick a Face" also a catalog row); toolbar "Sketch" primary_chrome.py:260 opens this | part | — | Hide | Part sketching. Drawing sketch geometry (SW "Sketch" tab) has no API yet. |
| 60 | `sketch:Draw Slot` | View ▸ Sketch on Plane ▸ Draw Slot | mainwindow.py:3467; menu 3542; palette (harvested; "Pick a Face" also a catalog row); toolbar "Sketch" primary_chrome.py:260 opens this | part | — | Hide | Part sketching. Drawing sketch geometry (SW "Sketch" tab) has no API yet. |
| 61 | `sketch:Draw Spline` | View ▸ Sketch on Plane ▸ Draw Spline | mainwindow.py:3469; menu 3542; palette (harvested; "Pick a Face" also a catalog row); toolbar "Sketch" primary_chrome.py:260 opens this | part | — | Hide | Part sketching. Drawing sketch geometry (SW "Sketch" tab) has no API yet. |
| 62 | `sketch:Draw Ellipse` | View ▸ Sketch on Plane ▸ Draw Ellipse | mainwindow.py:3471; menu 3542; palette (harvested; "Pick a Face" also a catalog row); toolbar "Sketch" primary_chrome.py:260 opens this | part | — | Hide | Part sketching. Drawing sketch geometry (SW "Sketch" tab) has no API yet. |
| 63 | `sketch:Horizontal` | View ▸ Sketch on Plane ▸ Horizontal | mainwindow.py:3484-3505; menu 3542; palette (harvested; "Pick a Face" also a catalog row); toolbar "Sketch" primary_chrome.py:260 opens this | part | — | Hide | Part sketching. Drawing sketch geometry (SW "Sketch" tab) has no API yet. |
| 64 | `sketch:Vertical` | View ▸ Sketch on Plane ▸ Vertical | mainwindow.py:3484-3505; menu 3542; palette (harvested; "Pick a Face" also a catalog row); toolbar "Sketch" primary_chrome.py:260 opens this | part | — | Hide | Part sketching. Drawing sketch geometry (SW "Sketch" tab) has no API yet. |
| 65 | `sketch:Equal` | View ▸ Sketch on Plane ▸ Equal | mainwindow.py:3484-3505; menu 3542; palette (harvested; "Pick a Face" also a catalog row); toolbar "Sketch" primary_chrome.py:260 opens this | part | — | Hide | Part sketching. Drawing sketch geometry (SW "Sketch" tab) has no API yet. |
| 66 | `sketch:Parallel` | View ▸ Sketch on Plane ▸ Parallel | mainwindow.py:3484-3505; menu 3542; palette (harvested; "Pick a Face" also a catalog row); toolbar "Sketch" primary_chrome.py:260 opens this | part | — | Hide | Part sketching. Drawing sketch geometry (SW "Sketch" tab) has no API yet. |
| 67 | `sketch:Perpendicular` | View ▸ Sketch on Plane ▸ Perpendicular | mainwindow.py:3484-3505; menu 3542; palette (harvested; "Pick a Face" also a catalog row); toolbar "Sketch" primary_chrome.py:260 opens this | part | — | Hide | Part sketching. Drawing sketch geometry (SW "Sketch" tab) has no API yet. |
| 68 | `sketch:Midpoint` | View ▸ Sketch on Plane ▸ Midpoint | mainwindow.py:3484-3505; menu 3542; palette (harvested; "Pick a Face" also a catalog row); toolbar "Sketch" primary_chrome.py:260 opens this | part | — | Hide | Part sketching. Drawing sketch geometry (SW "Sketch" tab) has no API yet. |
| 69 | `sketch:Coincident` | View ▸ Sketch on Plane ▸ Coincident | mainwindow.py:3484-3505; menu 3542; palette (harvested; "Pick a Face" also a catalog row); toolbar "Sketch" primary_chrome.py:260 opens this | part | — | Hide | Part sketching. Drawing sketch geometry (SW "Sketch" tab) has no API yet. |
| 70 | `sketch:Concentric` | View ▸ Sketch on Plane ▸ Concentric | mainwindow.py:3484-3505; menu 3542; palette (harvested; "Pick a Face" also a catalog row); toolbar "Sketch" primary_chrome.py:260 opens this | part | — | Hide | Part sketching. Drawing sketch geometry (SW "Sketch" tab) has no API yet. |
| 71 | `sketch:Symmetric` | View ▸ Sketch on Plane ▸ Symmetric | mainwindow.py:3484-3505; menu 3542; palette (harvested; "Pick a Face" also a catalog row); toolbar "Sketch" primary_chrome.py:260 opens this | part | — | Hide | Part sketching. Drawing sketch geometry (SW "Sketch" tab) has no API yet. |
| 72 | `sketch:Distance` | View ▸ Sketch on Plane ▸ Distance | mainwindow.py:3484-3505; menu 3542; palette (harvested; "Pick a Face" also a catalog row); toolbar "Sketch" primary_chrome.py:260 opens this | part | — | Hide | Part sketching. Drawing sketch geometry (SW "Sketch" tab) has no API yet. |
| 73 | `sketch:Trim Line` | View ▸ Sketch on Plane ▸ Trim Line | mainwindow.py:3519-3529; menu 3542; palette (harvested; "Pick a Face" also a catalog row); toolbar "Sketch" primary_chrome.py:260 opens this | part | — | Hide | Part sketching. Drawing sketch geometry (SW "Sketch" tab) has no API yet. |
| 74 | `sketch:Extend Line` | View ▸ Sketch on Plane ▸ Extend Line | mainwindow.py:3519-3529; menu 3542; palette (harvested; "Pick a Face" also a catalog row); toolbar "Sketch" primary_chrome.py:260 opens this | part | — | Hide | Part sketching. Drawing sketch geometry (SW "Sketch" tab) has no API yet. |
| 75 | `sketch:Split Line` | View ▸ Sketch on Plane ▸ Split Line | mainwindow.py:3519-3529; menu 3542; palette (harvested; "Pick a Face" also a catalog row); toolbar "Sketch" primary_chrome.py:260 opens this | part | — | Hide | Part sketching. Drawing sketch geometry (SW "Sketch" tab) has no API yet. |
| 76 | `sketch:Clear the Overlay` | View ▸ Sketch on Plane ▸ Clear the Overlay | mainwindow.py:3454; menu 3542; palette (harvested; "Pick a Face" also a catalog row); toolbar "Sketch" primary_chrome.py:260 opens this | part | — | Hide | Part sketching. Drawing sketch geometry (SW "Sketch" tab) has no API yet. |
| 77 | `box:Auto` | View ▸ Box-select ▸ Auto | mainwindow.py:8320; menu 8344; header bar viewport.py:354 (box_filter.py _BUTTONS); palette (harvested) | 3d | — | Hide | 3D box-select filter; shown twice (menu + header) and meaningless on the sheet. |
| 78 | `box:Instances` | View ▸ Box-select ▸ Instances | mainwindow.py:8324; menu 8344; header bar viewport.py:354 (box_filter.py _BUTTONS); palette (harvested) | 3d | — | Hide | 3D box-select filter; shown twice (menu + header) and meaningless on the sheet. |
| 79 | `box:Faces` | View ▸ Box-select ▸ Faces | mainwindow.py:8327; menu 8344; header bar viewport.py:354 (box_filter.py _BUTTONS); palette (harvested) | 3d | — | Hide | 3D box-select filter; shown twice (menu + header) and meaningless on the sheet. |
| 80 | `_hole_action` | Hole… (Ctrl+Shift+H) | mainwindow.py:264; Features 9476; toolbar primary_chrome.py:275; face menu "Place hole…" context_menu.py:1195; palette | part | — | Hide | Part modelling; edits the part script. Leaks into drawing via the unchanged menu bar and face menu. |
| 81 | `_fillet_action` | Fillet… | mainwindow.py:269; Features 9477; toolbar primary_chrome.py:280; face/edge menu context_menu.py:1207/3887; palette | part | — | Hide | Part modelling; edits the part script. Leaks into drawing via the unchanged menu bar and face menu. |
| 82 | `_place_chamfer_from_menu` | Chamfer… | Features 9478; face/edge menu context_menu.py:1210/3890; palette | part | — | Hide | Part modelling; edits the part script. Leaks into drawing via the unchanged menu bar and face menu. |
| 83 | `_place_draft_from_menu` | Draft… | Features 9479; face menu context_menu.py:1219; palette | part | — | Hide | Part modelling; edits the part script. Leaks into drawing via the unchanged menu bar and face menu. |
| 84 | `_place_shell_from_menu` | Shell… | Features 9480; face menu context_menu.py:1222; palette | part | — | Hide | Part modelling; edits the part script. Leaks into drawing via the unchanged menu bar and face menu. |
| 85 | `_place_color_from_menu` | Paint this face… | Features 9481; face menu context_menu.py:1253; palette | part | — | Hide | Part modelling; edits the part script. Leaks into drawing via the unchanged menu bar and face menu. |
| 86 | `_place_alias_from_menu` | Name this face… | Features 9482; face menu context_menu.py:1271; palette | part | — | Hide | Part modelling; edits the part script. Leaks into drawing via the unchanged menu bar and face menu. |
| 87 | `_edit_selected_feature` | Edit Feature… | Features 9483; feature tree menu feature_tree.py:1321; palette | part | — | Hide | Part modelling; edits the part script. Leaks into drawing via the unchanged menu bar and face menu. |
| 88 | `_move_selected_feature_up` | Move Up | Features 9485; feature tree feature_tree.py:1322; palette (harvested) | part | — | Hide | Part modelling; edits the part script. Leaks into drawing via the unchanged menu bar and face menu. |
| 89 | `_move_selected_feature_down` | Move Down | Features 9486; feature tree feature_tree.py:1323; palette (harvested) | part | — | Hide | Part modelling; edits the part script. Leaks into drawing via the unchanged menu bar and face menu. |
| 90 | `_extrude_action` | Extrude | mainwindow.py; toolbar primary_chrome.py; palette catalog | part | — | Hide | Part modelling. Extruded Boss/Base from one selected sketch (`part.extrude`). |
| 91 | `_suggest_action` | Suggest dimensions… (Ctrl+Shift+D) | mainwindow.py:9181; Drawing 9490; toolbar "Draw" primary_chrome.py:286; Suggest panel button suggest_dimensions_panel.py:249; palette; drawing blank default | drawing | Annotate | Primary | The one drawing-native authoring verb today; first button of Annotate. |
| 92 | `_place_datum_from_menu` | Mark as datum… | mainwindow.py:9491 (Drawing menu; slot def 3893); face menu context_menu.py:1229 key mark_datum; palette | part-pmi | Annotate | Ctrl+K-only | Part MBD declaration: needs a face picked on the 3D tab and writes part source. Keep searchable, tag "(part)"; not a sheet button. |
| 93 | `_place_tolerance_from_menu` | Declare tolerance… | mainwindow.py:9492 (Drawing menu; slot def 3942); face menu context_menu.py:1237 key declare_tolerance; palette | part-pmi | Annotate | Ctrl+K-only | Part MBD declaration: needs a face picked on the 3D tab and writes part source. Keep searchable, tag "(part)"; not a sheet button. |
| 94 | `_place_dimension_from_menu` | Declare dimension… | mainwindow.py:9493 (Drawing menu; slot def 3989); face menu context_menu.py:1245 key declare_dimension; palette | part-pmi | Annotate | Ctrl+K-only | Part MBD declaration: needs a face picked on the 3D tab and writes part source. Keep searchable, tag "(part)"; not a sheet button. |
| 95 | `_place_present_from_menu` | Place PMI here… | mainwindow.py:9494 (Drawing menu; slot def 4090); face menu context_menu.py:1262 key place_pmi; palette | part-pmi | Annotate | Ctrl+K-only | Part MBD declaration: needs a face picked on the 3D tab and writes part source. Keep searchable, tag "(part)"; not a sheet button. |
| 96 | `_place_nts_from_menu` | Mark as not to scale… | mainwindow.py:9495 (Drawing menu; slot def 4182); face menu context_menu.py:1280 key mark_not_to_scale; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 97 | `_place_sl_from_menu` | Mark as MAX / MIN… | mainwindow.py:9496 (Drawing menu; slot def 4225); face menu context_menu.py:1291 key mark_single_limit; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 98 | `_place_nx_from_menu` | Mark as nX… | mainwindow.py:9497 (Drawing menu; slot def 4268); face menu context_menu.py:1302 key mark_nx; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 99 | `_place_st_from_menu` | Mark as ST… | mainwindow.py:9498 (Drawing menu; slot def 4311); face menu context_menu.py:1314 key mark_statistical; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 100 | `_place_al_from_menu` | Mark as arc length… | mainwindow.py:9499 (Drawing menu; slot def 4354); face menu context_menu.py:1327 key mark_arc_length; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 101 | `_place_sph_from_menu` | Mark as spherical… | mainwindow.py:9500 (Drawing menu; slot def 4397); face menu context_menu.py:1340 key mark_spherical; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 102 | `_place_cr_from_menu` | Mark as CR… | mainwindow.py:9501 (Drawing menu; slot def 4440); face menu context_menu.py:1353 key mark_controlled_radius; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 103 | `_place_sq_from_menu` | Mark as square… | mainwindow.py:9502 (Drawing menu; slot def 4483); face menu context_menu.py:1367 key mark_square; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 104 | `_place_dp_from_menu` | Mark as deep… | mainwindow.py:9503 (Drawing menu; slot def 4526); face menu context_menu.py:1380 key mark_deep; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 105 | `_place_cb_from_menu` | Mark as counterbore… | mainwindow.py:9504 (Drawing menu; slot def 4569); face menu context_menu.py:1394 key mark_counterbore; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 106 | `_place_cs_from_menu` | Mark as countersink… | mainwindow.py:9505 (Drawing menu; slot def 4612); face menu context_menu.py:1408 key mark_countersink; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 107 | `_place_sf_from_menu` | Mark as spotface… | mainwindow.py:9506 (Drawing menu; slot def 4655); face menu context_menu.py:1423 key mark_spotface; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 108 | `_place_tp_from_menu` | Mark as taper… | mainwindow.py:9507 (Drawing menu; slot def 4698); face menu context_menu.py:1438 key mark_taper; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 109 | `_place_slo_from_menu` | Mark as slope… | mainwindow.py:9508 (Drawing menu; slot def 4741); face menu context_menu.py:1454 key mark_slope; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 110 | `_place_chf_from_menu` | Mark as chamfer… | mainwindow.py:9509 (Drawing menu; slot def 4784); face menu context_menu.py:1470 key mark_chamfer; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 111 | `_place_thr_from_menu` | Mark as thru… | mainwindow.py:9510 (Drawing menu; slot def 4827); face menu context_menu.py:1487 key mark_thru; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 112 | `_place_typ_from_menu` | Mark as TYP… | mainwindow.py:9511 (Drawing menu; slot def 4870); face menu context_menu.py:1502 key mark_typical; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 113 | `_place_eqsp_from_menu` | Mark as EQ SP… | mainwindow.py:9512 (Drawing menu; slot def 4913); face menu context_menu.py:1517 key mark_equally_spaced; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 114 | `_place_cf_from_menu` | Mark as CF… | mainwindow.py:9513 (Drawing menu; slot def 4956); face menu context_menu.py:1535 key mark_continuous_feature; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 115 | `_place_btw_from_menu` | Mark as between… | mainwindow.py:9514 (Drawing menu; slot def 4999); face menu context_menu.py:1553 key mark_between; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 116 | `_place_aa_from_menu` | Mark as all around… | mainwindow.py:9515 (Drawing menu; slot def 5042); face menu context_menu.py:1574 key mark_all_around; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 117 | `_place_ao_from_menu` | Mark as all over… | mainwindow.py:9516 (Drawing menu; slot def 5085); face menu context_menu.py:1594 key mark_all_over; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 118 | `_place_le_from_menu` | Mark as leader-elbow… | mainwindow.py:9517 (Drawing menu; slot def 5128); face menu context_menu.py:1617 key mark_leader_elbow; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 119 | `_place_dc_from_menu` | Mark as double-circle… | mainwindow.py:9518 (Drawing menu; slot def 5171); face menu context_menu.py:1642 key mark_double_circle; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 120 | `_place_cfh_from_menu` | Mark as CF hexagon… | mainwindow.py:9519 (Drawing menu; slot def 5214); face menu context_menu.py:1669 key mark_continuous_feature_hexagon; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 121 | `_place_btwe_from_menu` | Mark as between A/B… | mainwindow.py:9520 (Drawing menu; slot def 5257); face menu context_menu.py:1697 key mark_between_extremities; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 122 | `_place_dtt_from_menu` | Mark as datum target… | mainwindow.py:9521 (Drawing menu; slot def 5300); face menu context_menu.py:1721 key mark_datum_target; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 123 | `_place_cfc_from_menu` | Mark as composite FCF… | mainwindow.py:9522 (Drawing menu; slot def 5346); face menu context_menu.py:1746 key mark_composite_fcf; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 124 | `_place_mdt_from_menu` | Mark as movable datum target… | mainwindow.py:9523 (Drawing menu; slot def 5397); face menu context_menu.py:1775 key mark_movable_datum_target; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 125 | `_place_env_from_menu` | Mark as envelope… | mainwindow.py:9525 (Drawing menu; slot def 5445); face menu context_menu.py:1808 key mark_envelope; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 126 | `_place_fs_from_menu` | Mark as free state… | mainwindow.py:9526 (Drawing menu; slot def 5489); face menu context_menu.py:1842 key mark_free_state; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 127 | `_place_prj_from_menu` | Mark as projected… | mainwindow.py:9527 (Drawing menu; slot def 5533); face menu context_menu.py:1878 key mark_projected; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 128 | `_place_ind_from_menu` | Mark as independency… | mainwindow.py:9528 (Drawing menu; slot def 5577); face menu context_menu.py:1916 key mark_independency; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 129 | `_place_tpl_from_menu` | Mark as tangent plane… | mainwindow.py:9529 (Drawing menu; slot def 5621); face menu context_menu.py:1960 key mark_tangent_plane; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 130 | `_place_udp_from_menu` | Mark as unequally disposed… | mainwindow.py:9530 (Drawing menu; slot def 5665); face menu context_menu.py:1999 key mark_unequally_disposed; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 131 | `_place_trl_from_menu` | Mark as translation… | mainwindow.py:9532 (Drawing menu; slot def 5709); face menu context_menu.py:2040 key mark_translation; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 132 | `_place_ftl_from_menu` | Mark as FCF translation… | mainwindow.py:9533 (Drawing menu; slot def 5753); face menu context_menu.py:2069 key mark_fcf_translation; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 133 | `_place_fud_from_menu` | Mark as FCF unequally disposed… | mainwindow.py:9534 (Drawing menu; slot def 5797); face menu context_menu.py:2102 key mark_fcf_unequally_disposed; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 134 | `_place_fudo_from_menu` | Mark as FCF unequally disposed offset… | mainwindow.py:9536 (Drawing menu; slot def 5842); face menu context_menu.py:2131 key mark_fcf_unequally_disposed_offset; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 135 | `_place_ftp_from_menu` | Mark as FCF tangent plane… | mainwindow.py:9538 (Drawing menu; slot def 5887); face menu context_menu.py:2168 key mark_fcf_tangent_plane; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 136 | `_place_fdv_from_menu` | Mark as FCF derived… | mainwindow.py:9540 (Drawing menu; slot def 5932); face menu context_menu.py:2205 key mark_fcf_derived; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 137 | `_place_fub_from_menu` | Mark as FCF unit-basis… | mainwindow.py:9542 (Drawing menu; slot def 5977); face menu context_menu.py:2241 key mark_fcf_unit_basis; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 138 | `_place_fav_from_menu` | Mark as FCF average… | mainwindow.py:9544 (Drawing menu; slot def 6022); face menu context_menu.py:2279 key mark_fcf_average; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 139 | `_place_frf_from_menu` | Mark as FCF reference… | mainwindow.py:9546 (Drawing menu; slot def 6067); face menu context_menu.py:2316 key mark_fcf_reference; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 140 | `_place_fba_from_menu` | Mark as FCF basic… | mainwindow.py:9548 (Drawing menu; slot def 6112); face menu context_menu.py:2353 key mark_fcf_basic; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 141 | `_place_ref_from_menu` | Mark as reference… | mainwindow.py:9550 (Drawing menu; slot def 6157); face menu context_menu.py:2397 key mark_reference; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 142 | `_place_bas_from_menu` | Mark as basic… | mainwindow.py:9551 (Drawing menu; slot def 6201); face menu context_menu.py:2440 key mark_basic; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 143 | `_place_drv_from_menu` | Mark as derived… | mainwindow.py:9552 (Drawing menu; slot def 6245); face menu context_menu.py:2484 key mark_derived; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 144 | `_place_ub_from_menu` | Mark as unit-basis… | mainwindow.py:9553 (Drawing menu; slot def 6289); face menu context_menu.py:2526 key mark_unit_basis; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 145 | `_place_avg_from_menu` | Mark as average… | mainwindow.py:9554 (Drawing menu; slot def 6333); face menu context_menu.py:2567 key mark_average; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 146 | `_place_mmc_from_menu` | Mark as MMC / LMC… | mainwindow.py:9555 (Drawing menu; slot def 6377); face menu context_menu.py:2601 key mark_mmc; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 147 | `_place_dia_from_menu` | Mark as diametral… | mainwindow.py:9556 (Drawing menu; slot def 6421); face menu context_menu.py:2636 key mark_diametral; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 148 | `_place_dmmc_from_menu` | Mark as datum MMC / LMC… | mainwindow.py:9557 (Drawing menu; slot def 6464); face menu context_menu.py:2675 key mark_datum_mmc; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 149 | `_place_aro_from_menu` | Mark as arrows outside… | mainwindow.py:9559 (Drawing menu; slot def 6509); face menu context_menu.py:2709 key mark_arrows_outside; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 150 | `_place_lim_from_menu` | Mark as limit… | mainwindow.py:9561 (Drawing menu; slot def 6554); face menu context_menu.py:2747 key mark_limit; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 151 | `_place_udo_from_menu` | Mark as unequally disposed offset… | mainwindow.py:9562 (Drawing menu; slot def 6597); face menu context_menu.py:2771 key mark_unequally_disposed_offset; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 152 | `_place_pm_from_menu` | Mark as plus-minus… | mainwindow.py:9564 (Drawing menu; slot def 6642); face menu context_menu.py:2795 key mark_plus_minus; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 153 | `_place_apm_from_menu` | Mark as asymmetric plus/minus… | mainwindow.py:9566 (Drawing menu; slot def 6686); face menu context_menu.py:2817 key mark_asymmetric_plus_minus; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 154 | `_place_dsz_from_menu` | Mark as diametral size… | mainwindow.py:9568 (Drawing menu; slot def 6731); face menu context_menu.py:2842 key mark_diametral_size; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 155 | `_place_msz_from_menu` | Mark as MMC / LMC size… | mainwindow.py:9570 (Drawing menu; slot def 6776); face menu context_menu.py:2870 key mark_mmc_lmc_size; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 156 | `_place_sth_from_menu` | Mark as ST hexagon… | mainwindow.py:9572 (Drawing menu; slot def 6821); face menu context_menu.py:2903 key mark_statistical_hexagon; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 157 | `_place_ori_from_menu` | Mark as origin circle… | mainwindow.py:9574 (Drawing menu; slot def 6866); face menu context_menu.py:2929 key mark_origin_circle; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 158 | `_place_chn_from_menu` | Mark as chain form… | mainwindow.py:9576 (Drawing menu; slot def 6911); face menu context_menu.py:2959 key mark_chain_form; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 159 | `_place_bsl_from_menu` | Mark as baseline form… | mainwindow.py:9578 (Drawing menu; slot def 6956); face menu context_menu.py:2990 key mark_baseline_form; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 160 | `_place_odn_from_menu` | Mark as ordinate form… | mainwindow.py:9580 (Drawing menu; slot def 7001); face menu context_menu.py:3023 key mark_ordinate_form; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 161 | `_place_tld_from_menu` | Mark as through-line diameter… | mainwindow.py:9582 (Drawing menu; slot def 7046); face menu context_menu.py:3059 key mark_through_line_diameter; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 162 | `_place_hcs_from_menu` | Mark as hole callout… | mainwindow.py:9584 (Drawing menu; slot def 7091); face menu context_menu.py:3103 key mark_hole_callout; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 163 | `_place_aar_from_menu` | Mark as angular arc… | mainwindow.py:9586 (Drawing menu; slot def 7136); face menu context_menu.py:3142 key mark_angular_arc; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 164 | `_place_rad_from_menu` | Mark as radial… | mainwindow.py:9588 (Drawing menu; slot def 7181); face menu context_menu.py:3183 key mark_radial; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 165 | `_place_dlf_from_menu` | Mark as diametral form… | mainwindow.py:9590 (Drawing menu; slot def 7226); face menu context_menu.py:3226 key mark_diametral_form; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 166 | `_place_lnf_from_menu` | Mark as linear form… | mainwindow.py:9592 (Drawing menu; slot def 7271); face menu context_menu.py:3269 key mark_linear_form; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 167 | `_place_ofs_from_menu` | Mark as offset span… | mainwindow.py:9594 (Drawing menu; slot def 7316); face menu context_menu.py:3308 key mark_offset_span; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 168 | `_place_dln_from_menu` | Mark as dimension line… | mainwindow.py:9596 (Drawing menu; slot def 7361); face menu context_menu.py:3349 key mark_dimension_line; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 169 | `_place_ars_from_menu` | Mark as arrowed span… | mainwindow.py:9598 (Drawing menu; slot def 7406); face menu context_menu.py:3394 key mark_arrowed_span; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 170 | `_place_rml_from_menu` | Mark as rim leader… | mainwindow.py:9600 (Drawing menu; slot def 7451); face menu context_menu.py:3441 key mark_rim_leader; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 171 | `_place_crl_from_menu` | Mark as circular leader… | mainwindow.py:9602 (Drawing menu; slot def 7496); face menu context_menu.py:3491 key mark_circular_leader; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 172 | `_place_lsp_from_menu` | Mark as linear span… | mainwindow.py:9604 (Drawing menu; slot def 7541); face menu context_menu.py:3549 key mark_linear_span; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 173 | `_place_oah_from_menu` | Mark as origin arrowhead… | mainwindow.py:9606 (Drawing menu; slot def 7586); face menu context_menu.py:3594 key mark_origin_arrowhead; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 174 | `_place_afl_from_menu` | Mark as adjacent-feature line… | mainwindow.py:9608 (Drawing menu; slot def 7631); face menu context_menu.py:3643 key mark_adjacent_feature_line; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 175 | `_place_sos_from_menu` | Mark as shared-origin stack… | mainwindow.py:9610 (Drawing menu; slot def 7676); face menu context_menu.py:3697 key mark_shared_origin_stack; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 176 | `_place_ors_from_menu` | Mark as opposite-rim span… | mainwindow.py:9612 (Drawing menu; slot def 7721); face menu context_menu.py:3750 key mark_opposite_rim_span; palette | part-pmi | — | Hide | Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension). |
| 177 | `toolbar:sketch` | Sketch (toolbar) | primary_chrome.py:260; mainwindow.py:318-337 | part | — | Hide | Opens Sketch on Plane (part sketching). |
| 178 | `viewport:mode_chip` | Mode chip "SOLID" | viewport.py:562 (mate_chrome.py:42) | 3d | Layout | Chrome (not a verb) | Reads SOLID on the Drawing tab. Should read DRAWING (loud mode chrome). |
| 179 | `viewport:tabs` | Tab switch 3D \| [sketch tabs] \| Drawing | viewport.py:361; Drawing tab added 3004; 3D tab 2752/2913 | drawing | Layout | Primary | The 3D reference and sheet are siblings; make it an explicit Sheet \| 3D toggle. |
| 180 | `drawing_preview:move` | Edit sheet (drag views / resize dims) | drawing_preview.py:456; ring drawing_preview_controller.py:209 | drawing | Layout | Primary | Only sheet-editing mode today. |
| 181 | `drawing_preview:fit` | Fit (sheet) | drawing_preview.py:450; ring drawing_preview_controller.py:218 | drawing | Layout | Primary | Everyday; should own F/Home on the Drawing tab. |
| 182 | `drawing_preview:1to1` | 1:1 / Actual size | drawing_preview.py:453; ring drawing_preview_controller.py:220 | drawing | Layout | Primary | Everyday zoom. |
| 183 | `suggest:insert_all` | Insert all | suggest_dimensions_panel.py:294 | drawing | Annotate | Primary | Commits suggestions into the .kendraw; everyday after Suggest. |
| 184 | `suggest:copy_all` | Copy all | suggest_dimensions_panel.py:290 | drawing | Annotate | Primary | Everyday alternative to Insert all. |
| 185 | `suggest:ai` | AI polish (checkbox) | suggest_dimensions_panel.py:254 | drawing | Annotate | Overflow (panel option) | Option, not a verb; stays in the panel. |
| 186 | `suggest:rerun` | Re-run after insert (checkbox) | suggest_dimensions_panel.py:267 | drawing | Annotate | Overflow (panel option) | Option; stays in the panel. |
| 187 | `suggest:row_insert` | Insert before export (row) | suggest_dimensions_panel.py:620 | drawing | Annotate | Context-menu-only | Per-suggestion; right-click row. |
| 188 | `suggest:row_copy` | Copy this block (row) | suggest_dimensions_panel.py:622 | drawing | Annotate | Context-menu-only | Per-suggestion; right-click row. |
| 189 | `ctx:copy_face_id` | Copy face id | context_menu.py:1170 (face menu, QMenu mainwindow.py:1945-1983) | 3d | Layout | Context-menu-only | Keep on 3D tab of a drawing doc (reference lookup). |
| 190 | `ctx:insert_face_id` | Insert face id at cursor | context_menu.py:1172 | 3d | Layout | Context-menu-only | Keep on 3D tab; overlaps key I (same intent, picked vs hovered face). |
| 191 | `ctx:rename_face` | Rename face… | context_menu.py:1174 | part | — | Hide | Edits the Named Faces alias of the part; near-duplicate of Name this face…. |
| 192 | `ctx:section_face` | Section through this face | context_menu.py:1178 | 3d | — | Hide | 3D clipping cut; its Clear lives in the hidden Section submenu, so it would strand the user. Same op as Section ▸ Through Selected Face. |
| 193 | `ctx:sketch_on_face` | Sketch on this face | context_menu.py:1189 | part | — | Hide | Part sketching. |
| 194 | `ctx:properties` | Properties… | context_menu.py:1101 | 3d | Layout | Context-menu-only | Keep; read-only info. |
| 195 | `ctx:copy_edge_id` | Copy edge id | context_menu.py:3876 (edge menu) | 3d | Layout | Context-menu-only | Keep on 3D tab. |
| 196 | `ctx:insert_edge_id` | Insert edge id at cursor | context_menu.py:3878 | 3d | Layout | Context-menu-only | Keep on 3D tab. |
| 197 | `ctx:drag_dimension` | Drag dimension (empty-space menu, hold ring) | context_menu.py:3955; viewport_ring.py | part | — | Hide | Drags a sketch dimension of the part. |
| 198 | `ctx:drag_depth` | Drag depth (empty-space menu, hold ring) | context_menu.py:3962; viewport_ring.py:102 | part | — | Hide | Drags a feature depth of the part. |
| 199 | `ctx:transparent` | Transparent (hold ring) | context_menu.py:3907; viewport_ring.py:111 | 3d | — | Hide | 3D display toggle; ring is removed in drawing context. |
| 200 | `ctx:open_part` | Open this part (hold ring) | context_menu.py:3905; viewport_ring.py:116 | assembly | Layout | Context-menu-only | Replace with "Open part to edit" on the 3D-tab menu of a drawing doc. |
| 201 | `tree:rollback` | ⏸ Rebuild from "<feature>" | feature_tree.py:1324 | part | — | Hide | Part rollback; the feature tree itself should collapse in drawing context. |
| 202 | `tree:rebuild_all` | ▶ Rebuild all (menu + chrome button) | feature_tree.py:1326; chrome 357 | part | — | Hide | Part rollback. |
| 203 | `tree:step_back` | ◀ step back (chrome) | feature_tree.py:345 | part | — | Hide | Part rollback chrome. |
| 204 | `tree:step_fwd` | ▶ step forward (chrome) | feature_tree.py:351 | part | — | Hide | Part rollback chrome. |
| 205 | `numpad:1 Front` | Hold-M + numpad 1 Front | viewport_keys.py:29 NUMPAD_VIEWS (+ is_plain_m) | 3d | — | Hide | 3D view snaps; inert on the sheet. Disable while the Drawing tab is active. |
| 206 | `numpad:3 Right` | Hold-M + numpad 3 Right | viewport_keys.py:29 NUMPAD_VIEWS (+ is_plain_m) | 3d | — | Hide | 3D view snaps; inert on the sheet. Disable while the Drawing tab is active. |
| 207 | `numpad:7 Top` | Hold-M + numpad 7 Top | viewport_keys.py:29 NUMPAD_VIEWS (+ is_plain_m) | 3d | — | Hide | 3D view snaps; inert on the sheet. Disable while the Drawing tab is active. |
| 208 | `numpad:0 Iso` | Hold-M + numpad 0 Iso | viewport_keys.py:29 NUMPAD_VIEWS (+ is_plain_m) | 3d | — | Hide | 3D view snaps; inert on the sheet. Disable while the Drawing tab is active. |

## 5. Hide list (drawing context only) — 151 commands

"Hide" means the command doesn't appear on the strip, toolbar, menu bar or palette, and its chords do nothing, while a `.kendraw` document is active. Part and assembly contexts are unchanged. The exceptions are called out in Q4.

**Debug/dev and stubs — 2**

- `recent_placeholder` — (no recent files). Disabled placeholder; harvest_menu_commands copies it into Ctrl+K as a do-nothing row.
- `_jarvis_action` — JARVIS (Ctrl+Shift+J) dock. Dev/fixture harness dock; not a drawing verb.

**Part modelling — 16**

- `_run_solve` — Run with Solve. Runs the assembly/sketch constraint solver; nothing to solve on a sheet.
- `_feature_dag_action` — Feature DAG (Ctrl+Shift+E) dock. Part feature graph; not a sheet concept.
- `_hole_action` — Hole… (Ctrl+Shift+H). Part modelling; edits the part script. Leaks into drawing via the unchanged menu bar and face menu.
- `_fillet_action` — Fillet…. Part modelling; edits the part script. Leaks into drawing via the unchanged menu bar and face menu.
- `_place_chamfer_from_menu` — Chamfer…. Part modelling; edits the part script. Leaks into drawing via the unchanged menu bar and face menu.
- `_place_draft_from_menu` — Draft…. Part modelling; edits the part script. Leaks into drawing via the unchanged menu bar and face menu.
- `_place_shell_from_menu` — Shell…. Part modelling; edits the part script. Leaks into drawing via the unchanged menu bar and face menu.
- `_place_color_from_menu` — Paint this face…. Part modelling; edits the part script. Leaks into drawing via the unchanged menu bar and face menu.
- `_place_alias_from_menu` — Name this face…. Part modelling; edits the part script. Leaks into drawing via the unchanged menu bar and face menu.
- `_edit_selected_feature` — Edit Feature…. Part modelling; edits the part script. Leaks into drawing via the unchanged menu bar and face menu.
- `_move_selected_feature_up` — Move Up. Part modelling; edits the part script. Leaks into drawing via the unchanged menu bar and face menu.
- `_move_selected_feature_down` — Move Down. Part modelling; edits the part script. Leaks into drawing via the unchanged menu bar and face menu.
- `_extrude_action` — Extrude. Part modelling. Extruded Boss/Base from one selected sketch.
- `ctx:rename_face` — Rename face…. Edits the Named Faces alias of the part; near-duplicate of Name this face….
- `ctx:drag_dimension` — Drag dimension (empty-space menu, hold ring). Drags a sketch dimension of the part.
- `ctx:drag_depth` — Drag depth (empty-space menu, hold ring). Drags a feature depth of the part.

**Assembly-only — 3**

- `_mate_action` — Mate Two Faces (Ctrl+M). Assembly-only; leaks into drawing.
- `_interference_action` — Interference (Ctrl+Shift+I) dock. Assembly clash check.
- `_mate_distance_action` — Mate distances (Ctrl+Shift+4). Assembly-only overlay.

**3D-view display — 3**

- `_presentation_action` — Presentation PMI (Ctrl+Shift+3). 3D PMI presentation in the GL view; the sheet is the drawing presentation.
- `ctx:section_face` — Section through this face. 3D clipping cut; its Clear lives in the hidden Section submenu, so it would strand the user. Same op as Section ▸ Through Selected Face.
- `ctx:transparent` — Transparent (hold ring). 3D display toggle; ring is removed in drawing context.

**3D section-plane submenu — 7**

- `section:XY plane (look down Z)` — View ▸ Section ▸ XY plane (look down Z). 3D clipping plane on the GL view, not a drawing section view. Real section views = proposed Layout ▸ Section.
- `section:XZ plane (look down Y)` — View ▸ Section ▸ XZ plane (look down Y). 3D clipping plane on the GL view, not a drawing section view. Real section views = proposed Layout ▸ Section.
- `section:YZ plane (look down X)` — View ▸ Section ▸ YZ plane (look down X). 3D clipping plane on the GL view, not a drawing section view. Real section views = proposed Layout ▸ Section.
- `section:Through Selected Face` — View ▸ Section ▸ Through Selected Face. 3D clipping plane on the GL view, not a drawing section view. Real section views = proposed Layout ▸ Section.
- `section:Drag the Cut` — View ▸ Section ▸ Drag the Cut. 3D clipping plane on the GL view, not a drawing section view. Real section views = proposed Layout ▸ Section.
- `section:Flip the Cut` — View ▸ Section ▸ Flip the Cut. 3D clipping plane on the GL view, not a drawing section view. Real section views = proposed Layout ▸ Section.
- `section:Clear the Cut` — View ▸ Section ▸ Clear the Cut. 3D clipping plane on the GL view, not a drawing section view. Real section views = proposed Layout ▸ Section.

**Part sketching — 28**

`sketch:Pick a Face` (View ▸ Sketch on Plane ▸ Pick a Face); `sketch:XY plane` (View ▸ Sketch on Plane ▸ XY plane); `sketch:XZ plane` (View ▸ Sketch on Plane ▸ XZ plane); `sketch:YZ plane` (View ▸ Sketch on Plane ▸ YZ plane); `sketch:On Selected Face` (View ▸ Sketch on Plane ▸ On Selected Face); `sketch:Draw Line / Circle` (View ▸ Sketch on Plane ▸ Draw Line / Circle); `sketch:Draw Arc` (View ▸ Sketch on Plane ▸ Draw Arc); `sketch:Draw Rectangle` (View ▸ Sketch on Plane ▸ Draw Rectangle); `sketch:Draw Polygon` (View ▸ Sketch on Plane ▸ Draw Polygon); `sketch:Draw Slot` (View ▸ Sketch on Plane ▸ Draw Slot); `sketch:Draw Spline` (View ▸ Sketch on Plane ▸ Draw Spline); `sketch:Draw Ellipse` (View ▸ Sketch on Plane ▸ Draw Ellipse); `sketch:Horizontal` (View ▸ Sketch on Plane ▸ Horizontal); `sketch:Vertical` (View ▸ Sketch on Plane ▸ Vertical); `sketch:Equal` (View ▸ Sketch on Plane ▸ Equal); `sketch:Parallel` (View ▸ Sketch on Plane ▸ Parallel); `sketch:Perpendicular` (View ▸ Sketch on Plane ▸ Perpendicular); `sketch:Midpoint` (View ▸ Sketch on Plane ▸ Midpoint); `sketch:Coincident` (View ▸ Sketch on Plane ▸ Coincident); `sketch:Concentric` (View ▸ Sketch on Plane ▸ Concentric); `sketch:Symmetric` (View ▸ Sketch on Plane ▸ Symmetric); `sketch:Distance` (View ▸ Sketch on Plane ▸ Distance); `sketch:Trim Line` (View ▸ Sketch on Plane ▸ Trim Line); `sketch:Extend Line` (View ▸ Sketch on Plane ▸ Extend Line); `sketch:Split Line` (View ▸ Sketch on Plane ▸ Split Line); `sketch:Clear the Overlay` (View ▸ Sketch on Plane ▸ Clear the Overlay); `toolbar:sketch` (Sketch (toolbar)); `ctx:sketch_on_face` (Sketch on this face)

Reason: these sketch the part (part-script edits via Sketch on Plane). Kenforma has no drawing-sketch API yet, so there is no drawing equivalent to keep (the SW "Sketch" tab has no counterpart here).

**3D box-select filter (menu + header bar) — 3**

- `box:Auto` — View ▸ Box-select ▸ Auto. 3D box-select filter; shown twice (menu + header) and meaningless on the sheet.
- `box:Instances` — View ▸ Box-select ▸ Instances. 3D box-select filter; shown twice (menu + header) and meaningless on the sheet.
- `box:Faces` — View ▸ Box-select ▸ Faces. 3D box-select filter; shown twice (menu + header) and meaningless on the sheet.

**Part-face PMI modifiers (the 81 "Mark as …" rows) — 81**

`_place_nts_from_menu` (Mark as not to scale…); `_place_sl_from_menu` (Mark as MAX / MIN…); `_place_nx_from_menu` (Mark as nX…); `_place_st_from_menu` (Mark as ST…); `_place_al_from_menu` (Mark as arc length…); `_place_sph_from_menu` (Mark as spherical…); `_place_cr_from_menu` (Mark as CR…); `_place_sq_from_menu` (Mark as square…); `_place_dp_from_menu` (Mark as deep…); `_place_cb_from_menu` (Mark as counterbore…); `_place_cs_from_menu` (Mark as countersink…); `_place_sf_from_menu` (Mark as spotface…); `_place_tp_from_menu` (Mark as taper…); `_place_slo_from_menu` (Mark as slope…); `_place_chf_from_menu` (Mark as chamfer…); `_place_thr_from_menu` (Mark as thru…); `_place_typ_from_menu` (Mark as TYP…); `_place_eqsp_from_menu` (Mark as EQ SP…); `_place_cf_from_menu` (Mark as CF…); `_place_btw_from_menu` (Mark as between…); `_place_aa_from_menu` (Mark as all around…); `_place_ao_from_menu` (Mark as all over…); `_place_le_from_menu` (Mark as leader-elbow…); `_place_dc_from_menu` (Mark as double-circle…); `_place_cfh_from_menu` (Mark as CF hexagon…); `_place_btwe_from_menu` (Mark as between A/B…); `_place_dtt_from_menu` (Mark as datum target…); `_place_cfc_from_menu` (Mark as composite FCF…); `_place_mdt_from_menu` (Mark as movable datum target…); `_place_env_from_menu` (Mark as envelope…); `_place_fs_from_menu` (Mark as free state…); `_place_prj_from_menu` (Mark as projected…); `_place_ind_from_menu` (Mark as independency…); `_place_tpl_from_menu` (Mark as tangent plane…); `_place_udp_from_menu` (Mark as unequally disposed…); `_place_trl_from_menu` (Mark as translation…); `_place_ftl_from_menu` (Mark as FCF translation…); `_place_fud_from_menu` (Mark as FCF unequally disposed…); `_place_fudo_from_menu` (Mark as FCF unequally disposed offset…); `_place_ftp_from_menu` (Mark as FCF tangent plane…); `_place_fdv_from_menu` (Mark as FCF derived…); `_place_fub_from_menu` (Mark as FCF unit-basis…); `_place_fav_from_menu` (Mark as FCF average…); `_place_frf_from_menu` (Mark as FCF reference…); `_place_fba_from_menu` (Mark as FCF basic…); `_place_ref_from_menu` (Mark as reference…); `_place_bas_from_menu` (Mark as basic…); `_place_drv_from_menu` (Mark as derived…); `_place_ub_from_menu` (Mark as unit-basis…); `_place_avg_from_menu` (Mark as average…); `_place_mmc_from_menu` (Mark as MMC / LMC…); `_place_dia_from_menu` (Mark as diametral…); `_place_dmmc_from_menu` (Mark as datum MMC / LMC…); `_place_aro_from_menu` (Mark as arrows outside…); `_place_lim_from_menu` (Mark as limit…); `_place_udo_from_menu` (Mark as unequally disposed offset…); `_place_pm_from_menu` (Mark as plus-minus…); `_place_apm_from_menu` (Mark as asymmetric plus/minus…); `_place_dsz_from_menu` (Mark as diametral size…); `_place_msz_from_menu` (Mark as MMC / LMC size…); `_place_sth_from_menu` (Mark as ST hexagon…); `_place_ori_from_menu` (Mark as origin circle…); `_place_chn_from_menu` (Mark as chain form…); `_place_bsl_from_menu` (Mark as baseline form…); `_place_odn_from_menu` (Mark as ordinate form…); `_place_tld_from_menu` (Mark as through-line diameter…); `_place_hcs_from_menu` (Mark as hole callout…); `_place_aar_from_menu` (Mark as angular arc…); `_place_rad_from_menu` (Mark as radial…); `_place_dlf_from_menu` (Mark as diametral form…); `_place_lnf_from_menu` (Mark as linear form…); `_place_ofs_from_menu` (Mark as offset span…); `_place_dln_from_menu` (Mark as dimension line…); `_place_ars_from_menu` (Mark as arrowed span…); `_place_rml_from_menu` (Mark as rim leader…); `_place_crl_from_menu` (Mark as circular leader…); `_place_lsp_from_menu` (Mark as linear span…); `_place_oah_from_menu` (Mark as origin arrowhead…); `_place_afl_from_menu` (Mark as adjacent-feature line…); `_place_sos_from_menu` (Mark as shared-origin stack…); `_place_ors_from_menu` (Mark as opposite-rim span…)

Reason: Part-face PMI modifier; needs a 3D face pick and edits the part script. One of 81 flat rows; fold into proposed Dimension ▸ Modifiers… (right-click on a dimension).

**Feature-tree rollback — 4**

- `tree:rollback` — ⏸ Rebuild from "<feature>". Part rollback; the feature tree itself should collapse in drawing context.
- `tree:rebuild_all` — ▶ Rebuild all (menu + chrome button). Part rollback.
- `tree:step_back` — ◀ step back (chrome). Part rollback chrome.
- `tree:step_fwd` — ▶ step forward (chrome). Part rollback chrome.

**3D view-snap chords — 4**

- `numpad:1 Front` — Hold-M + numpad 1 Front. 3D view snaps; inert on the sheet. Disable while the Drawing tab is active.
- `numpad:3 Right` — Hold-M + numpad 3 Right. 3D view snaps; inert on the sheet. Disable while the Drawing tab is active.
- `numpad:7 Top` — Hold-M + numpad 7 Top. 3D view snaps; inert on the sheet. Disable while the Drawing tab is active.
- `numpad:0 Iso` — Hold-M + numpad 0 Iso. 3D view snaps; inert on the sheet. Disable while the Drawing tab is active.


Two further removals are chrome rather than commands, so they aren't counted in the 151:
- the viewport header's Home/Fit buttons and box-filter bar while the Drawing tab is showing;
- the feature tree's rollback chrome.

The 3D tab of a drawing document keeps a reduced, read-only menu (§6.5).

## 6. Context menus (≤ 8 items each)

In drawing context the drawing surface keeps the radial ring (`KENFORMA_RADIAL_MENU`, radial_menu.py:97). The ring becomes target-aware, and the hit-tests already exist: `view_drag.view_at` and `dimension_drag.dimension_at`. **Existing** marks a command that's already wired; **New (UI)** needs only UI work; **Proposed (API)** needs the Drawings seat first. Before shipping, check that the radial ring renders 8 items well; today it only ever shows 3 on the sheet.

### 6.1 Sheet background (today: Edit sheet, Fit, Actual size)
1. Edit sheet (Existing)
2. Fit sheet (Existing)
3. Actual size (Existing)
4. Suggest dimensions (Existing)
5. Export PDF… (Existing)
6. Export SVG… (Existing)
7. Re-render, F5 (Existing: Run)
8. Show 3D reference (New UI: switches to the 3D tab)

Later, once Sheet ships, swap in "Sheet properties…" (Proposed API).

### 6.2 On a drawing view (today: same ring as background)
1. Move view (Existing: enters Edit sheet with the view grabbed)
2. Zoom to this view (New UI)
3. Show part in 3D (New UI: 3D tab, framed)
4. Go to source line (New UI: needs a view→source span from the Drawings seat)
5. Suggest dimensions for this view (New UI, calling a view-scoped Suggest from the Drawings seat)
6. Section view from here… (Proposed API, section.py)
7. Detail view from here… (Proposed API, detail.py)
8. Delete view (Proposed API)

### 6.3 On a dimension or annotation (today: same ring as background)
1. Drag to reposition (Existing, via Edit sheet)
2. Go to source line (New UI; source span from the Drawings seat)
3. Copy snippet (New UI; same pattern as the Suggest row's "Copy this block")
4. **Modifiers…** (New): one picker that replaces the 81 flat "Mark as …" rows. Proposed categories, based on the 81 labels:
   - Dimension form: chain, baseline, ordinate, linear, radial, diametral, angular arc, arc length, spans, dimension line;
   - Tolerance and limits: plus-minus, asymmetric, limit, MAX/MIN, MMC/LMC, envelope, free state;
   - Feature callouts: counterbore, countersink, spotface, deep, thru, hole callout, taper, slope, chamfer, square, spherical, CR;
   - GD&T/FCF modifiers: composite, projected, tangent plane, unequally disposed, translation, independency, CF, between, all around/over, derived, unit-basis, average;
   - Datum: datum target, movable target, datum MMC/LMC;
   - Qualifiers: reference, basic, NTS, TYP, nX, EQ SP, ST;
   - Leaders and arrows.

   The picker writes through the existing `_place_*_from_menu` emitters.
5. Declare on part… (Existing `_place_dimension_from_menu` / `_place_tolerance_from_menu`, routed to the owning part face on the 3D tab)
6. Hide on this sheet (Proposed API, e.g. an entry in `sheet_only_dimensions` / `unshown_dimensions`)
7. Delete (Proposed API)

### 6.4 On a table
There is no table UI yet, so this is reserved. When Tables ships: Edit cells, Add row, Columns…, Export CSV, Go to source line, Delete. That's 6.

### 6.5 3D tab inside a drawing document (today: 102 face rows, 9 edge, 7 empty, 6 hold-ring)
The menu becomes a read-only reference menu.

**Face:**
1. Copy face id
2. Insert face id at cursor
3. Properties…
4. Fit to view
5. Home view
6. Named faces
7. Open part to edit (New UI; replaces "Open this part")

**Edge:** Copy edge id, Insert edge id at cursor, Properties…, Fit to view, Home view.

**Empty space:** Fit to view, Home view, Named faces.

**Right-hold ring:** off.

**Face strip:** the 5-button toolbar strip is dropped.

### 6.6 Suggest panel row
Unchanged: Insert before export, Copy this block.

## 7. Empty Ctrl+K in drawing context

#2524 (merged 2026-09-24, 7:45 PM local) already caps the blank palette at 8 rows plus "All commands…". Three gaps remain, and this spec closes them:
1. **Scope MRU to the mode.** A recent command is shown only if its `contexts` include `drawing`. Today a part recent like Hole or Mate sits at the top of a drawing's palette.
2. **Change the defaults.** Replace `_MODE_PROMOTED[PALETTE_MODE_DRAWING]` (primary_chrome.py:541–549) with: `draw` (Suggest dimensions), `insert_all`, `edit_sheet`, `fit_sheet`, `export_pdf`, `export_svg`, `save`, `run`.
   - `declare_dimension` and `declare_tolerance` are dropped, because they need a 3D face and refuse on a sheet.
   - `new` and `open` are dropped, because they're on the toolbar and bound to Ctrl+N/O.
   - `insert_all`, `edit_sheet` and `fit_sheet` need new `CommandSpec` rows; today they're panel-only widgets.
   - Fill order is unchanged: MRU first, then defaults, at most 8, no duplicates.
3. **Filter "All commands…" to the drawing context.** That's about 42 rows instead of 177. No `(no recent files)`, no case-duplicates, no part verbs. A typed query also searches only drawing-legal rows, and the four part declarations show as "Declare dimension… (part)" and so on.

Hick's-law target: 8 choices blank and about 42 in the full list, compared with 177 today.

## 8. Implementation split and acceptance tests

### 8.1 Kenforma UI (seat 5; `kenforma/ui/` except `ui/gl`)
- **Registry: tag, don't fork.** Add three fields to `CommandSpec` and `ToolbarItem` in primary_chrome.py:
  - `contexts: frozenset[str]` (`{'part','assembly','drawing'}`; default all, for app-global commands);
  - `drawing_bucket: str | None` (`layout|annotate|tables|sheet|check_export`);
  - `drawing_tier: str` (`primary|overflow|palette|context|hide`).

  Menu-built `QAction`s carry the same tags via `setProperty('kenforma_contexts', …)` / `setProperty('kenforma_drawing', (bucket, tier))`. The mapping in §4 lives in one Qt-free table (suggested `kenforma/ui/drawing_buckets.py`), so tests can pin it (Decision 5).
- **Palette** (command_palette.py):
  - `harvest_menu_commands` (357) skips disabled actions and actions whose contexts exclude the current mode.
  - `bind_catalog` (294–319) dedupes by action identity (the trigger target) and by casefolded title, not exact title. That collapses Command / Command palette and the other case-duplicates.
  - Pass the mode in, so the full list is context-filtered.
  - Update `_MODE_PROMOTED` (primary_chrome.py:541) and `empty_query_commands` (558) as in §7.
- **Context switch** (mainwindow.py):
  - Generalise `_palette_mode` (397) into one `_ui_context()`.
  - Extend `_update_drawing_target` (9195) so it applies tags: `setVisible(False)` on the Features and View menus, the Section, Sketch on Plane and Box-select submenus, and every Hide-tier action; disable part chords (Ctrl+M, Ctrl+Shift+H/E/I/3/4; the Hold-M filter in viewport_keys).
  - Filter the toolbar in the populate loop (318–337) by context.
  - In drawing context, rebuild the Drawing menu (9490–9613) as the flat 11-row menu in §3.6. In part context it's unchanged unless Q4 says otherwise.
- **Viewport chrome** (viewport.py):
  - In `_on_tab_changed` (3086), hide header Home/Fit (693/704) and the box-filter bar (354) when the Drawing tab is active.
  - Add `INDICATOR_DRAWING` to mate_chrome.py and set the chip (562) to it.
  - Retarget the viewport QShortcuts F and Home (mainwindow.py:360/365) to the drawing panel's fit when the Drawing tab is current, or scope them to the GL widget and give the panel its own F.
- **Drawing tab** (drawing_preview.py, drawing_preview_controller.py; both in `kenforma/ui`):
  - Replace the Fit / 1:1 / Edit sheet row (450–456) with the group strip, rendering only non-empty groups.
  - Make `sheet_menu_entries` target-aware (background / view / dimension) using `view_at` and `dimension_at`.
  - Add a Sheet | 3D toggle.
- **3D context menus** (context_menu.py): add `drawing_doc: bool` to `MenuState`. `entries_for` then returns the reduced set from §6.5 when it's set, and `viewport_ring` returns nothing.
- **Help:** add a Drawing section to `HELP_CHORDS` (primary_chrome.py:181–218): F fit sheet, Ctrl+Shift+D suggest, Ctrl+K palette.

### 8.2 Kenforma Drawings (seat 3; `kenforma/drawing/…`)
- **Qt-free verb descriptors.** Suggested home: `kenforma/drawing/commands.py`, returning `DrawingVerb(id, label, bucket, tier, emit)`. `emit` returns a `.kendraw` source edit, the way `suggest_insert.apply_snippet` does. Cover:
  - views: `Drawing.view` 545, section.py, detail.py, `standard_layout` 1310, assembly.py;
  - annotations: note, gdt, datum_symbol, surface_finish, balloon, hole_callout, weld, detail_callout;
  - tables: parts_list, bom.py, revision_block;
  - sheet: `add_sheet` 564, sheet.py, layout/title_block.py, `revise` 614, `release` 1540.

  UI renders whatever descriptors exist, so Tables and Sheet appear automatically once they have verbs.
- **Coverage check:** one entry point, `check(drawing) -> list[Finding]`, wrapping `unshown_dimensions` 995, `uncovered_declarations` 1152, `unshown_tolerances` 891 and `stale_part_refs` 770. This feeds a "Check" verb in Check & Export.
- **Source spans for sheet items:** map a hit-tested view or dimension to its `.kendraw` source span. This powers "Go to source line" and "Copy snippet".
- **Modifier routing:** `modifiers_for(dimension) -> list[ModifierSpec]` groups the 81 existing emitters into the categories in §6.3 and resolves the owning part face, so "Modifiers…" and "Declare on part…" can reach the part from the sheet.
- **Export:** entry points for DXF and DWG (backend/dxf.py, dwg.py) with the same signature as the SVG/PDF export.

### 8.3 Acceptance tests (pin per Decision 5)
- `test_drawing_group_primary_le_8`: for each bucket in `drawing_buckets.py`, primary ≤ 8 and overflow ≤ 8.
- `test_empty_drawing_groups_not_rendered`: with today's registry, the strip shows exactly Layout, Annotate and Check & Export.
- `test_drawing_toolbar`: `PRIMARY_TOOLBAR` filtered for drawing is `[new, open, save, run, search]` and ≤ 12.
- `test_no_part_only_action_visible_in_drawing`: open a fixture `.kendraw` and walk the menu bar **recursively**, plus the toolbar and the bound palette catalog. Assert that no visible or enabled item lacks `'drawing'` in its contexts. Sentinels: Hole…, Fillet…, Extrude, Mate Two Faces, Sketch, Feature DAG, Interference, Mate distances, every Section ▸ and Box-select ▸ row, and "Mark as nX…".
- `test_part_chords_inert_in_drawing`: Ctrl+M, Ctrl+Shift+H and Hold-M + numpad 1 don't change state when the Drawing tab is active.
- `test_every_menu_action_is_tagged`: no untagged `QAction` in the menu bar. This guards against new leaks.
- `test_blank_palette_drawing`: ≤ 8 rows, all drawing-legal, defaults in the pinned order, and a seeded part MRU (`hole`) excluded.
- `test_palette_no_duplicates`: no two rows share a trigger, and no two titles are casefold-equal.
- `test_palette_skips_disabled_rows`: "(no recent files)" isn't in the catalog.
- `test_all_commands_drawing_count`: pin the drawing "All commands…" size (about 42).
- `test_drawing_context_menus_le_8`: sheet, view, dimension and 3D-tab face/edge/empty menus in drawing context each have ≤ 8 items.
- `test_f_fits_sheet_on_drawing_tab` and `test_mode_chip_reads_drawing`.
- **Pin churn:** at least 85 test files assert Mark-as rows via the flat top-level Drawing menu's `menu.actions()` (e.g. tests/test_ui_avg_wiring.py:154–166, `test_drawing_menu_carries_the_row`). Add a shared recursive `walk_menu()` helper and parametrise those tests by context: rows present in part context, absent (or under Modifiers…) in drawing context. Also affected: test_ui_context_menu.py, test_ui_viewport_ring.py, test_ui_primary_chrome.py, test_primary_chrome.py (pins the drawing blank-palette order), test_ui_menu_imports.py.

## 9. Open questions for Andrew and Lead
1. **Part declarations from a drawing document.** Should Declare dimension, Declare tolerance, Mark as datum and Place PMI be reachable at all? This spec keeps them Ctrl+K-only with a "(part)" tag, plus "Declare on part…" on dimension right-click. I didn't verify what these slots do when the editor buffer is the `.kendraw`.
2. **Tables and Sheet.** Keep both groups hidden until the Drawings seat ships verbs, as proposed? Or show them greyed out, which would break the no-stubs rule?
3. **New drawing.** File → New always makes a Part (new_document.py). Is a "New drawing" entry in scope, in the New dialog or the Sheet group?
4. **The 81 "Mark as" rows in part context.** Should the Modifiers… consolidation also replace them there? That would cut the part face menu from 102 rows to about 20. Is churning at least 85 pin tests acceptable?
5. **Icons.** Are icons for the group tabs and verbs approved as a proposal, given U2 is label-first?
6. **How the ≤12 limit counts.** Does it cover app toolbar + active strip group together? Today that's 5 + 4 = 9, but it reaches 13 once groups fill to 8. This spec proposes toolbar ≤ 12 and strip ≤ 8 per group, counted separately.

## Lead decisions (§9), 2026-09-25

1. Q1: Part markup is reachable from a drawing only through Ctrl+K, tagged "(part)". It is hidden from every drawing menu and context menu. Modifiers… is not added in unit A; the Drawings seat provides modifiers_for.
2. Q2: Empty groups are hidden. No greyed-out dead buttons and no stubs.
3. Q3: No "New drawing" entry. Later unit.
4. Q4: Part context is unchanged in this unit. The part-mode Modifiers… merge and the Mark-as test rework are a later unit C.
5. Q5: Labels are always shown. Icons may accompany labels; no icon-only buttons.
6. Q6: The at-most-12 limit counts the toolbar and the active group's visible verbs together. Each group shows at most 8 verbs. When toolbar plus strip would exceed 12, the least-used verbs of that group move to More…. Least-used follows a pinned default order, optionally adjusted by MRU.
