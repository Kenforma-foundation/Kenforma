Draft by seat P from the owner ruling; UX owns the wording and must conform or edit before undraft.

# Sketch canvas context menu (S2r)

Status: DRAFT. Do not treat this file as undrafted until UX conforms or edits the wording.

Slice: S2r, canvas right-click sketch tools. Owner of the slice: UI seat 5. Owner of this wording: UX. Ranked directly after S2a and ahead of S2b and of all of S3 and S4. It does not wait on S2b. It is a UI slice starting now. It does not change `docs/ux/sketch-smart-dimension.md`.

UX (seat 6) requested wording-only changes on this file at `b308d04c`. This copy folds W1–W6 and N1–N2.

## Owner ruling

Andrew, 2026-09-27 at 09:38 CT, via Lead 2. This is a hard requirement. Every sketch tool must be reachable from a right-click on the canvas, the way SolidWorks and NX do it, with no trip to the menu bar or toolbar. Without that, the sketcher is dead on arrival.

## Today on main `5a741698`

`kenforma/ui/context_menu.py` offers only two sketch rows: `Sketch on this face` (`kenforma/ui/context_menu.py:1246`) and `Sketch on plane` (`kenforma/ui/context_menu.py:4009`). `kenforma/ui/viewport_ring.py` returns the same six `RING_ORDER` entries whenever it returns a ring (`kenforma/ui/viewport_ring.py:60-67`, returned at `kenforma/ui/viewport_ring.py:124`): Mate two faces, Named faces, Drag dimension, Drag depth, Transparent, Open this part. A drawing document is the only other branch, and it returns an empty list (`kenforma/ui/viewport_ring.py:84-85`). Neither file lists Line, Rectangle, Circle, Arc, Centerline/construction, Point, Smart Dimension, Trim, or Exit Sketch while a sketch is active. `MenuState` (`kenforma/ui/context_menu.py:991`) has no sketch-active flag.

## 1. Empty canvas while a sketch is active

While a sketch is sitting, a hit on the host body counts as canvas: right-click opens the canvas menu, and the face rows are not reachable by right-click.

While a sketch is active, a right-click on empty canvas opens the sketch-tool menu. Separators run top to bottom:

1. `End chain`, mid-chain only, with its own separator. It is absent when no chain is in progress.
2. The draw tools, in this order: Line, Rectangle, Circle, Arc, Centerline/construction, Point.
3. Smart Dimension and Trim.
4. Exit Sketch.

Each menu row is an icon, a label, and a right-aligned shortcut. The shortcut cell is empty when that tool has no binding yet. The icon is the same glyph the toolbar uses for that tool.

A tool that is not built yet stays in its slot, disabled. The menu never hides it and never reflows. Its tooltip is user text with no slice code: `Trim isn't in this build yet`, and the same pattern for every unbuilt tool (`Line isn't in this build yet`, and so on). The slice code goes only in a code comment and the test id. Where a command has a real prerequisite, the tooltip names that prerequisite in plain words, for example `Add relation: select two entities`.

A disabled row keeps its icon at a reduced contrast of at least 3:1 against the menu surface.

## Right-click versus right-hold

The same button does three things, split exactly as outside a sketch (`kenforma/ui/viewport.py:2407-2409`). A release before `RIGHT_HOLD_MS` (250 ms) with travel under `RIGHT_DEAD_ZONE_PX` (4 px) opens the menu. Travel past `RIGHT_DEAD_ZONE_PX` before `RIGHT_HOLD_MS` pans, the same as everywhere else. Holding still for `RIGHT_HOLD_MS` opens the ring. After that, moving past the inner radius selects the slot under the pointer and release commits it. Direction counts from the moment the hold completes, even before the ring has painted, so an experienced user can press, pause briefly and flick without waiting for it.

A flick or a release on a disabled slot does nothing else: it shows that slot's reason for about 1.5 s, keeps the current tool, and never falls through to a neighbouring slot. A flick onto the dead NW wedge does nothing, silently. A release in the centre dead zone cancels the gesture. A flick commits only past the inner radius (`INNER_RADIUS_PX` in `kenforma/ui/radial_menu_model.py:59`; the centre dead zone is `DEAD_ZONE_PX` at `kenforma/ui/radial_menu_model.py:55`).

## 2. Right-click on a sketch entity

While a sketch is active, a right-click on a sketch entity that is not a dimension gives that entity's actions, in this order: Add relation, Toggle construction, Delete.

A right-click on a dimension gives Edit value and Delete, plus Driving/Reference. Driving/Reference stays disabled until the reference form exists, with the user-facing reason `Driving and reference aren't in this build yet`. A dimension row has no Toggle construction. The slice that enables Driving/Reference is named only in a code comment and the test id.

Add relation stays disabled, with a reason, until the relation UI exists. The user-facing reason is `Add relation isn't in this build yet`. Once that command exists, and fewer than two entities are selected, the reason is `Add relation: select two entities`. No slice code appears in either string.

If the clicked entity is already in the current selection, the actions apply to the whole selection. Otherwise the selection is replaced by that entity first, and the actions apply to that entity.

Each of these rows is an icon, a label, and a right-aligned shortcut, with the same disabled-icon contrast as the tool menu.

## 3. Right-hold ring while a sketch is active

While a sketch is active, the right-hold ring switches to fixed sketch directions: Line, Rectangle, Circle, Arc, Smart Dimension, Trim, Exit. The directions are the same every time. Selection, which tools are built, and what the last pick was do not move them. A tool that is not built yet keeps its fixed slot and position and is disabled, with the same user-facing reason as the menu (`Trim isn't in this build yet`). The ring never hides that slot and never reflows.

Each ring slot is the icon, with a short label under it, using the same glyph as the toolbar. A disabled slot keeps that icon at a reduced contrast of at least 3:1.

The ring in `kenforma/ui/radial_menu_model.py` centres item 0 on straight up and walks clockwise (`layout`, `kenforma/ui/radial_menu_model.py:154`). Eight slots are 45° apart, which is the compass. `MAX_ITEMS` is 8 (`kenforma/ui/radial_menu_model.py:66`). Seven items would be about 51° apart and would miss these compass points, so the eighth slot stays and the seven tools do not slide.

| Slot | Compass | Direction |
|---|---|---|
| 1 | N | Line |
| 2 | NE | Rectangle |
| 3 | E | Circle |
| 4 | SE | Arc |
| 5 | S | Smart Dimension |
| 6 | SW | Trim |
| 7 | W | Exit |
| 8 | NW | dead wedge |

Cardinal points are the fast slots (Kurtenbach and Buxton marking-menu studies): Line at N, Circle at E, Smart Dimension at S, Exit at W. Exit at W must invoke the same exit path as the confirm corner. NW is drawn as a visibly dead wedge, not a placeholder: no icon, no hover, and a flatter fill than a disabled slot.

Outside a sketch, the ring stays the six `RING_ORDER` entries. This spec does not move those six.

## 4. Chained picks and Esc

A chosen tool stays active for chained picks. Choosing Line, Rectangle, Circle, Arc, Centerline/construction, Point, Smart Dimension, or Trim from the menu or from the ring arms that tool. Later clicks on the canvas repeat it, without a return to the menu bar or the toolbar.

Esc is a ladder of states, not of press counts. Each Esc drops exactly one rung:

1. Something is in progress (a segment, a rectangle corner, or a pending Smart Dimension): cancel it, write nothing (D2), and keep the tool.
2. The tool is armed and idle: return to Select.
3. Select, with a selection: clear the selection.
4. Select, with nothing selected: do nothing.

Esc never exits the sketch at any rung. The only exits are Exit Sketch, ring W, and the confirm corner.

Exiting by any of those three paths mid-chain drops the incomplete entity and keeps the completed ones, the same as the confirm corner.

## Right-drag while a sketch is active

Right-drag pans in sketch state exactly as it does outside a sketch. The ring does not take right-drag. It opens only on a still hold (see Right-click versus right-hold).

`camera_drag_for` returns `'pan'` for the right button (`kenforma/ui/gl/viewport.py:222-223`). The viewport filter turns a right-button move past `RIGHT_DEAD_ZONE_PX` into panning: `RIGHT_HOLD_MS` is 250 (`kenforma/ui/viewport.py:56`), `RIGHT_DEAD_ZONE_PX` is 4 (`kenforma/ui/viewport.py:62`), the three-way split is menu, radial, or pan (`kenforma/ui/viewport.py:2407-2409`), and the move sets the phase to `'panning'` and hands the press to the GL widget (`kenforma/ui/viewport.py:2497-2498`). The safe-navigation help says right-drag pans (`kenforma/ui/safe_camera.py:71`).

The sketch preview's right button fits the sketch (`kenforma/ui/sketch_preview.py:600-604`). That is a click, not a drag, and it is not this navigation binding.

## Non-sketch state

When no sketch is active, the right-click menu and the right-hold ring are unchanged: the menu still offers `Sketch on plane` and `Sketch on this face` where it does today, and the ring is still the six entries in `RING_ORDER`. Right-drag pan stays as it is today.

## Acceptance

A pure test asserts the menu entries and the ring order in sketch state, and asserts that non-sketch state is unchanged: `tests/test_ui_sketch_canvas_menu.py::test_sketch_state_menu_and_ring_order`. The empty-canvas menu groups are End chain (mid-chain only, its own separator), then Line, Rectangle, Circle, Arc, Centerline/construction, Point, then Smart Dimension and Trim, then Exit Sketch. Unbuilt tools stay present and disabled in those positions, and their user-facing tooltip matches `Trim isn't in this build yet` with no slice code. A geometry entity's menu is Add relation, Toggle construction, Delete. A dimension's menu is Edit value, Delete, and Driving/Reference, with no Toggle construction. The ring order is Line, Rectangle, Circle, Arc, Smart Dimension, Trim, Exit, with NW a dead wedge that has no icon. Non-sketch `entries_for` and `ring_entries` match today.

The same pure test pins `End chain` at the top of the menu mid-chain, above the tool list; the dead NW slot; the Esc ladder, including that armed-and-idle plus one Esc gives Select and that Esc never leaves sketch mode; a flick or release on a disabled slot, which does nothing, shows the reason, keeps the tool, and does not fall through; and a flick onto dead NW, which does nothing silently; in sketch state, right-button travel past `RIGHT_DEAD_ZONE_PX` before `RIGHT_HOLD_MS` gives `'panning'`, not the ring.

A display run or laptop screenshots show a rectangle, a circle and one dimension drawn and the sketch exited, with no menu-bar or toolbar trip. Passing the pure test alone does not meet this acceptance.
