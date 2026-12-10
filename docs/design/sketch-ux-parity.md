<!-- Source: https://github.com/Kenforma-foundation/kenforma/issues/2921#issuecomment-5909599715 (Kenforma UX) -->
# Sketch UX parity: SolidWorks gap list

Seat: UX
Launched-by: Kenforma UX
Status: draft for Lead 2

Base commit: `main` 8c44b4c21d1b28689f020520becf6e1dfd1045b5. Every "Kenforma today" cell refers to that commit.

Sources:
- Kenforma code at the base commit.
- Issues #2920, #2921, #2922, and the UX spec comments on #2920 (5909478568) and #2921 (5909481923).
- `docs/ux/sketch-canvas-context-menu.md` and `docs/ux/sketch-smart-dimension.md`.
- SOLIDWORKS Help, listed under Sources below.

A note on the SW sources: help.solidworks.com draws its pages with JavaScript, and the fetch tool gets only an empty shell back. So the same 2021 pages were read through SOLIDWORKS' own online-help copy on my.solidworks.com. Each source lists the help.solidworks.com URL where search found one, plus the copy that was actually read. Anything that couldn't be read is in "Not verified".

Effort: S is one seat, about a day or two. M is one seat for a slice, or two seats that are light. L needs Kernel plus UI, or several slices.

## Ranked gaps

| Rank | Gap | What SW does (with doc link) | Kenforma today (file:line) | Effort | Issue | Release-1? |
|---|---|---|---|---|---|---|
| 1 | Normal To on sketch entry, hide other planes, restore on exit | An option rotates the view normal to the sketch plane when you create or edit a sketch. [S6] The Standard Views toolbar has a Normal To command. [S16] | No camera change on sketch entry. Placement only builds a frame and a status line: `kenforma/ui/sketch_on_plane.py:77` and `:80`. No Normal To view command under `kenforma/ui`. Faces reuse a canonical plane's axes, including XZ's left-handed convention: `sketch_on_plane.py:68-73`. | M | #2920 | Yes |
| 2 | Smart Dimension does nothing in the viewport | One tool. The type comes from what you pick and, for some cases, where you place it. The dimension snaps to the nearest orientation. Esc undoes the last pick. A circle gives a diameter; an arc gives a radius. [S10] | The session exists but isn't wired up (#2922): `kenforma/ui/sketch_smart_dimension.py:154`, with its scope at `:1-25`. The menu shows Smart Dimension enabled with shortcut D: `tests/test_ui_sketch_canvas_menu.py:60-71`, `:126-139`. | M | #2922 | Yes |
| 3 | Endpoint, midpoint and centre dots; hover highlight; cursor badge | Hovering highlights the entity, shows its snaps, and adds inference info to the pointer. [S1][S3] Endpoints can be drawn as filled circles coloured by status. [S6] | Hover and hit-testing exist only inside the Dimension tool: `sketch_smart_dimension.py:43-51`. No always-on dots found (the overlay code wasn't read). `Point2D.midpoint` is an accessor, not a relation: `kenforma/sketch/_base.py:50`. | M | #2921 A | Yes |
| 4 | Per-entity right-click menu | With entities selected, a right-click shows a relations toolbar that stays open. [S9] Quick Snaps from the right-click menu. [S4] | Live entity menu: Dimension, Modify (mirror/offset/fillet/chamfer/trim), Delete, Construction Geometry, Properties, Add relation submenu (`tests/test_ui_sketch_canvas_menu.py`). | S | #2921 A §3 | Yes |
| 5 | Snaps that write coincident or midpoint relations, plus a toggle | Sketch Snaps: endpoints, centres, midpoints, quadrants, intersections, tangent, perpendicular, parallel, H/V and more, all on by default except grid. [S3] Clicking while a cue shows adds that relation. Ctrl suppresses automatic relations. [S1][S2] | No snapping. Raw UV points, and the only threshold is the 7 px click-vs-drag window: `kenforma/ui/sketch_draw.py:82`. The kernel knows `coincident` and `midpoint`: `kenforma/sketch/_fates.py:25-33`. UI writers exist for selected entities: `sketch_on_plane.py:26-30`. | L | #2921 B | Yes |
| 6 | Construction toggle | Construction Geometry on the Sketch toolbar, or "For construction" in the PropertyManager. [S14][S7] | `sk.construction(...)` exists (`tests/test_ui_sketch_canvas_menu.py:48`). The UI row is a disabled stub: `:160`. | S | #2921 §3 | Yes |
| 7 | Automatic H/V relations and inference lines while drawing | Dotted inference lines. Clicking while one shows adds the relation. Turned on under Tools > Sketch Settings > Automatic Relations. [S1][S2] | Not found. Drawing records raw points: `sketch_draw.py:23-25`, `:93-106`. The kernel knows `horizontal` and `vertical`: `_fates.py:25-33`. | M | #2921 C | Yes |
| 8 | Add Relations UI | The Add Relations PropertyManager lists the selected entities, their existing relations and their status, and adds relations from a list. [S7] | Add relation is a live submenu of kinds on a selected entity (`tests/test_ui_sketch_canvas_menu.py`). Writers: `kenforma/ui/sketch_constraint.py`. | M | #2921 §3 | Yes |
| 9 | Relation glyphs on the canvas, and Display/Delete Relations | View > Hide/Show > Sketch Relations shows icons. [S1] Display/Delete Relations has filters (All, Dangling, Over Defining and more), highlights on selection, and offers Delete, Delete All, Suppress and Replace. [S8] | Glyphs + View ▸ Sketch Relations (`sketchRelationsVisible`, default ON) in #3157. Chip select + Delete (one undo) in #3218. Relations dock in #3448 (Selected/All + shipped-kind filter, select/hover sync, panel Delete one undo). Delete all / Over-defining / Delete key in #3449. Per-argument Over-defining in #3476. #3464: stale findings say press F5, Delete all shows a count and confirms a filtered multi-row delete, viewport Delete uses `panel.selected_rows()` only while the dock is visible, Deleted status hold expires after 3 s. | M | #2924 | Yes |
| 10 | Point and Centerline tools | The Line tool has "For construction", with its own line style. [S14] | Both rows are disabled: `tests/test_ui_sketch_canvas_menu.py:66-67`. Not in the tool list: `sketch_draw.py:93-106`. | S | New: "Enable Point and Centerline tools" | Yes |
| 11 | Status colours, dangling state, and clickable status | Blue under defined, black fully defined, yellow conflicts, red unsolvable, brown dangling, grey driven. [S5] Clicking "Over Defined" opens SketchXpert. [S15] | Three states: teal, paper and red (`kenforma/ui/sketch_status.py:16-23`). No dangling state (`:25-30`). Chip text at `:62`. | M | New: "Status parity: dangling + chip opens conflicts" | No |
| 12 | Smart Dimension S2b/S2c | Point-to-line, parallel distance, arc length, and a circle shown as diameter or linear depending on placement. [S10] Over-define handling is set by options. [S6] | Refused with a reason today: `sketch_smart_dimension.py:21-25`. Needs K1–K6 (`docs/ux/sketch-smart-dimension.md` §0 and §11). | L | #2922 follow-on | No |
| 13 | Trim parity | Power Trim by dragging, plus Corner, Inside, Outside and Trim to Closest, with options. [S11] | A click trims or extends a dangling end: `sketch_on_plane.py:31-34`. Kernel: `_trim.py`, `_extend.py`. | M | New: "Power Trim + Trim to Closest" | No |
| 14 | Offset Entities | Offset with a relation back to the original, so the copy updates. [S12] | Kernel `kenforma/sketch/offset.py` exists. No menu row. | M | New: "Offset Entities in sketch" | No |
| 15 | Mirror Entities | Mirror about a line, with symmetric relations for each pair. [S13] | Not in the UI. The kernel knows `symmetric`: `_fates.py:25-33`. | M | New: "Mirror Entities" | No |
| 16 | Line by click-click | Both click-drag and click-click. [S4] | Shipped. Click-drag is one segment; click-click chains from the last end. Double-click / End chain is `end_chain()`: `kenforma/ui/sketch_draw.py:852`, `_release_line_chain` at `:1123`. #3215 typed length builds on that chain. | — | Shipped | Shipped |
| 17 | Typing sizes on screen while drawing | On-screen numeric input while creating entities. [S6] | Not found. | M | New: "On-screen numeric input" | No |

## Per-gap notes
1. **#2920 exit vs SW.** SW keeps the normal view when you exit and keep changes, and restores the old view only when you discard. [S6] Kenforma restores on both Enter and Esc **because Andrew's #2920 acceptance says so**. It's a deliberate difference, backed by his words. SW hides nothing on entry by default; hiding planes is Kenforma's own addition, also from Andrew.
2. **#2922 is wiring, not logic.** The session (`sketch_smart_dimension.py:154`) already has picks, variants, the value box, commit and undo. Start with the repro test.
3. **#2921 phase B.** The UI already writes coincident and midpoint for selected entities (`sketch_on_plane.py:26-30`). Snapping reuses them inside the draw's single `replace_spans`. Kernel only needs to confirm refusal on over-define.
4. **Construction** is the cheapest high-value row: the kernel exists, and only the UI toggle is missing.
5. **Smart Dimension spec §13.** Circle diameter-or-linear by placement is now confirmed [S10]. Over-define is set by options, not one fixed modal [S6]. Still unverified: the orientation lock, Shift for min/max, and cancel keeping the dimension.
6. **Status colours.** Teal and paper suit the dark viewport, so no change of hue is proposed. The real gaps are the dangling state and a status indicator that jumps to the conflicts.

## Not verified
- **SW Help:**
  - the full right-click menu on a sketch entity
  - Ctrl+8, and whether pressing Normal To twice flips the view (only a blog says so)
  - what the status bar shows beyond clicking "Over Defined"
  - the Offset options, the Extend Entities page and the Point tool page
  - Smart Dimension's orientation lock, Shift for min/max, and cancel behaviour
  - the current help.solidworks.com text (pages are JavaScript-only; the 2021 copies were used)
- **Kenforma code:**
  - `context_menu.py` was too large to fetch, so rows are cited from the test that pins them
  - `sketch_overlay.py` and `sketch_constraint.py` weren't read
  - the exact wiring gap behind #2922

## Sources
- [S1] Inferencing: https://my.solidworks.com/reader/onlinehelp/2021%252Fenglish%252Fsolidworks%252Fsldworks%252Fc_inferencing.htm/inferencing
- [S2] Using Automatic Relations: https://my.solidworks.com/reader/onlinehelp/2021%252Fenglish%252Fsolidworks%252Fsldworks%252Ft_using_automatic_relations.htm/using-automatic-relations
- [S3] Sketch Snaps: https://help.solidworks.com/2024/english/SolidWorks/sldworks/c_Sketch_Snaps.htm
- [S4] Quick Snaps: https://help.solidworks.com/2025/english/SolidWorks/sldworks/c_Quick_Snaps.htm
- [S5] Sketch Geometry Status: https://help.solidworks.com/2018/english/SolidWorks/sldworks/c_Sketch_Geometry_Status.htm
- [S6] Sketch Options: https://my.solidworks.com/reader/onlinehelp/2021%252Fenglish%252Fsolidworks%252Fsldworks%252Fhidd_options_sketch.htm/sketch
- [S7] Add Relations: https://help.solidworks.com/2021/english/SolidWorks/sldworks/hidd_dve_sketch_default.htm
- [S8] Display/Delete Relations: https://help.solidworks.com/2018/english/SolidWorks/Sldworks/HIDD_DVE_SK_EDIT_RELATIONS.htm
- [S9] Sketch Relations Overview: https://my.solidworks.com/reader/onlinehelp/2021%252Fenglish%252Fswconnected%252Fswdotworks%252Fc_sketch_relations_overview.htm/sketch-relations-overview
- [S10] Dimensioning a 2D Sketch: https://my.solidworks.com/reader/onlinehelp/2021%252Fenglish%252Fsolidworks%252Fsldworks%252Ft_dimensioning_a_2d_sketch.htm/dimensioning-a-2d-sketch
- [S11] Trim: https://help.solidworks.com/2022/english/SolidWorks/sldworks/HIDD_TRIM_CHOICES.htm
- [S12] Offset Entities: https://my.solidworks.com/reader/onlinehelp/2021%252Fenglish%252Fsolidworks%252Fsldworks%252Ft_using_offset_entities.htm/using-offset-entities
- [S13] Mirror Entities: https://help.solidworks.com/2020/english/SolidWorks/sldworks/c_mirror_entities.htm
- [S14] Construction geometry: https://my.solidworks.com/reader/onlinehelp/2021%252Fenglish%252Fsolidworks%252Fsldworks%252Fc_conversion_sketch_lines.htm/conversion-of-sketch-lines-to-construction-geometry
- [S15] SketchXpert: https://help.solidworks.com/2018/english/solidworks/sldworks/c_SketchXpert.htm
- [S16] Standard Views toolbar: https://help.solidworks.com/2025/English/SWConnected/swdotworks/r_standard_views_toolbar.htm
