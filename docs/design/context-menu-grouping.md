# Nested right-click menu — grouping spec (#2917)

Seat: UI. Launched-by: Kenforma Planner. Status: **approved grouping
(review 5364970040) + implementation**. Base: `main` @ `8c44b4c2`.
Citations in §2–§3 are `file:line` on that commit.

This is the grouping for issue **#2917**. Andrew has asked twice to
stop offering a flat list of dozens of right-click rows. UX approved
the inventory and the nest, with the grouping in §4.

`gh issue view 2917` / GraphQL could not resolve the number from this
token (Issues REST returned HTTP 403). The brief is the Planner launch
for #2917 plus the live menu model on this main.

Matrix row, exact: **Context menu / right-hold**
([docs/competitive-feature-matrix.md](../competitive-feature-matrix.md)
L222, Feel like CAD). Kenforma cell today: `Partial (RIGHT_HOLD_MS 250
deferred)`. This spec does not change the hold-ring or that deferral.

## 1. What is in scope

The **3D viewport right-click list** built by
`kenforma.ui.context_menu.entries_for` (`context_menu.py:1124`) and
shown by `KenformaMainWindow._fill_context_menu`
(`mainwindow.py:2234`). That fill is a flat `QMenu.addAction` loop.
`menu_groups` (`context_menu.py:4099`) only splits sketch rows on
`separator_before`; it does not nest.

The blocker is a **part-face** click: **103 flat rows**, one unique key
each, plus a five-button strip from `toolbar_entries`
(`context_menu.py:1186`). Andrew's "about 50" is the same list; the
count on this main is 103.

Out of scope (already short; do not nest in this unit):

- Right-hold ring (`viewport_ring.RING_ORDER`, six directions)
- Feature-tree menu (`feature_tree._context_actions`)
- Assembly-tree menu (`assembly_actions.actions_for`)
- Drawing-sheet preview menu (`sheet_menu_entries`)
- Menu bar, toolbar, Ctrl+K

Those surfaces are inventoried in §3 so a later seat does not treat
them as missing from the 3D list.

No new public API. Grouping stays inside `context_menu.py` and the
window's QMenu fill. `RadialItem.key` remains the dispatch key.

## 2. How the menu is built today

1. The viewport classifies the pick (`classify`, `context_menu.py:1084`)
   as one of: `face_in_part`, `face_in_assembly`, `edge_in_part`,
   `edge_in_assembly`, `instance`, `empty`, `sketch_entity`,
   `sketch_dimension`.
2. `entries_for` picks a builder. A `.kendraw` (`MenuState.drawing_doc`)
   replaces the part-modelling list with `_drawing_doc_entries`
   (`context_menu.py:1215`, at most eight rows). A sitting sketch
   replaces empty space with `sketch_canvas_entries`.
3. A part face is `_face_entries` + optional `Move` + `Properties…` +
   `_view_wide(..., on_a_target=True)`.
4. `_choose_from_menu` (`mainwindow.py:2197`) puts `toolbar_entries`
   (first five **enabled** rows) in a button strip, then lists every
   remaining `RadialItem` in order.
5. Dispatch is `_act_on_viewport_entry` (`mainwindow.py:3130`), by
   `key`, never by label.

## 3. Current inventory

Visibility rule used in the tables:

- **Shown** — the row is in `entries_for` for that target.
- **Hidden** — the builder omits the row (a different run or a
  different document would be required).
- **Disabled** — the row stays, grey, with a tooltip that says what
  to do. `toolbar_entries` then drops it; the list keeps it.

Action is the window method that `key` reaches.

### 3.1 Part face (`face_in_part`, `has_part=True`) — 103 rows

This is the release-blocker list. Order is today's menu order.
`has_part=False` hides every part-modelling and PMI row (keys from
`sketch_on_face` through `mark_opposite_rim_span`) and also hides
`move_triad`. A cylinder sets `face_is_sectionable=False` and
`face_is_sketchable=False`: **Section through this face**, **Sketch on
this face**, and **Hole Wizard…** stay and disable. Fillet / chamfer /
draft / shell / every PMI row stay enabled on a cylinder.

| # | Key | Label | Action | Shown when | Enable |
|---|---|---|---|---|---|
| 1 | `copy_id` | Copy face id | `_named_face_panel.copy_identifier` | face or edge | always |
| 2 | `insert_id` | Insert face id at cursor | `_insert_face_identifier` | face or edge | always |
| 3 | `rename_face` | Rename face… | `_named_face_panel.begin_rename` | face | always (error in status if no panel row) |
| 4 | `section_face` | Section through this face | `_section_by_face` | face | disabled if not `face_is_sectionable` |
| 5 | `sketch_on_face` | Sketch on this face | `_sketch_on_face` | part face, `has_part`, not assembly | disabled if not `face_is_sketchable` |
| 6 | `place_hole` | Hole Wizard… | `_place_hole_on_face` | same | same as sketch-on-face |
| 7 | `fillet_edge` | Fillet this face… | `_place_fillet_on_edge` | same | always |
| 8 | `chamfer_edge` | Chamfer this face… | `_place_chamfer_on_edge` | same | always |
| 9 | `draft_face` | Draft this face… | `_place_draft_on_face` | same | always |
| 10 | `shell_face` | Shell this face… | `_place_shell_on_face` | same | always |
| 11 | `mark_datum` | Mark as datum… | `_place_datum_on_face` | same | always |
| 12 | `declare_tolerance` | Declare tolerance… | `_place_tolerance_on_face` | same | always |
| 13 | `declare_dimension` | Declare dimension… | `_place_dimension_on_face` | same | always |
| 14 | `paint_face` | Paint this face… | `_place_color_on_face` | same | always |
| 15 | `place_pmi` | Place PMI here… | `_place_present_on_face` | same | always |
| 16 | `name_face` | Name this face… | `_place_alias_on_face` | same | always |
| 17 | `mark_not_to_scale` | Mark as not to scale… | `_place_nts_on_face` | same | always |
| 18 | `mark_single_limit` | Mark as MAX / MIN… | `_place_sl_on_face` | same | always |
| 19 | `mark_nx` | Mark as nX… | `_place_nx_on_face` | same | always |
| 20 | `mark_statistical` | Mark as ST… | `_place_st_on_face` | same | always |
| 21 | `mark_arc_length` | Mark as arc length… | `_place_al_on_face` | same | always |
| 22 | `mark_spherical` | Mark as spherical… | `_place_sph_on_face` | same | always |
| 23 | `mark_controlled_radius` | Mark as CR… | `_place_cr_on_face` | same | always |
| 24 | `mark_square` | Mark as square… | `_place_sq_on_face` | same | always |
| 25 | `mark_deep` | Mark as deep… | `_place_dp_on_face` | same | always |
| 26 | `mark_counterbore` | Mark as counterbore… | `_place_cb_on_face` | same | always |
| 27 | `mark_countersink` | Mark as countersink… | `_place_cs_on_face` | same | always |
| 28 | `mark_spotface` | Mark as spotface… | `_place_sf_on_face` | same | always |
| 29 | `mark_taper` | Mark as taper… | `_place_tp_on_face` | same | always |
| 30 | `mark_slope` | Mark as slope… | `_place_slo_on_face` | same | always |
| 31 | `mark_chamfer` | Mark as chamfer… | `_place_chf_on_face` | same | always |
| 32 | `mark_thru` | Mark as thru… | `_place_thr_on_face` | same | always |
| 33 | `mark_typical` | Mark as TYP… | `_place_typ_on_face` | same | always |
| 34 | `mark_equally_spaced` | Mark as EQ SP… | `_place_eqsp_on_face` | same | always |
| 35 | `mark_continuous_feature` | Mark as CF… | `_place_cf_on_face` | same | always |
| 36 | `mark_between` | Mark as between… | `_place_btw_on_face` | same | always |
| 37 | `mark_all_around` | Mark as all around… | `_place_aa_on_face` | same | always |
| 38 | `mark_all_over` | Mark as all over… | `_place_ao_on_face` | same | always |
| 39 | `mark_leader_elbow` | Mark as leader-elbow… | `_place_le_on_face` | same | always |
| 40 | `mark_double_circle` | Mark as double-circle… | `_place_dc_on_face` | same | always |
| 41 | `mark_continuous_feature_hexagon` | Mark as CF hexagon… | `_place_cfh_on_face` | same | always |
| 42 | `mark_between_extremities` | Mark as between A/B… | `_place_btwe_on_face` | same | always |
| 43 | `mark_datum_target` | Mark as datum target… | `_place_dtt_on_face` | same | always |
| 44 | `mark_composite_fcf` | Mark as composite FCF… | `_place_cfc_on_face` | same | always |
| 45 | `mark_movable_datum_target` | Mark as movable datum target… | `_place_mdt_on_face` | same | always |
| 46 | `mark_envelope` | Mark as envelope… | `_place_env_on_face` | same | always |
| 47 | `mark_free_state` | Mark as free state… | `_place_fs_on_face` | same | always |
| 48 | `mark_projected` | Mark as projected… | `_place_prj_on_face` | same | always |
| 49 | `mark_independency` | Mark as independency… | `_place_ind_on_face` | same | always |
| 50 | `mark_tangent_plane` | Mark as tangent plane… | `_place_tpl_on_face` | same | always |
| 51 | `mark_unequally_disposed` | Mark as unequally disposed… | `_place_udp_on_face` | same | always |
| 52 | `mark_translation` | Mark as translation… | `_place_trl_on_face` | same | always |
| 53 | `mark_fcf_translation` | Mark as FCF translation… | `_place_ftl_on_face` | same | always |
| 54 | `mark_fcf_unequally_disposed` | Mark as FCF unequally disposed… | `_place_fud_on_face` | same | always |
| 55 | `mark_fcf_unequally_disposed_offset` | Mark as FCF unequally disposed offset… | `_place_fudo_on_face` | same | always |
| 56 | `mark_fcf_tangent_plane` | Mark as FCF tangent plane… | `_place_ftp_on_face` | same | always |
| 57 | `mark_fcf_derived` | Mark as FCF derived… | `_place_fdv_on_face` | same | always |
| 58 | `mark_fcf_unit_basis` | Mark as FCF unit-basis… | `_place_fub_on_face` | same | always |
| 59 | `mark_fcf_average` | Mark as FCF average… | `_place_fav_on_face` | same | always |
| 60 | `mark_fcf_reference` | Mark as FCF reference… | `_place_frf_on_face` | same | always |
| 61 | `mark_fcf_basic` | Mark as FCF basic… | `_place_fba_on_face` | same | always |
| 62 | `mark_reference` | Mark as reference… | `_place_ref_on_face` | same | always |
| 63 | `mark_basic` | Mark as basic… | `_place_bas_on_face` | same | always |
| 64 | `mark_derived` | Mark as derived… | `_place_drv_on_face` | same | always |
| 65 | `mark_unit_basis` | Mark as unit-basis… | `_place_ub_on_face` | same | always |
| 66 | `mark_average` | Mark as average… | `_place_avg_on_face` | same | always |
| 67 | `mark_mmc` | Mark as MMC / LMC… | `_place_mmc_on_face` | same | always |
| 68 | `mark_diametral` | Mark as diametral… | `_place_dia_on_face` | same | always |
| 69 | `mark_datum_mmc` | Mark as datum MMC / LMC… | `_place_dmmc_on_face` | same | always |
| 70 | `mark_arrows_outside` | Mark as arrows outside… | `_place_aro_on_face` | same | always |
| 71 | `mark_limit` | Mark as limit… | `_place_lim_on_face` | same | always |
| 72 | `mark_unequally_disposed_offset` | Mark as unequally disposed offset… | `_place_udo_on_face` | same | always |
| 73 | `mark_plus_minus` | Mark as plus-minus… | `_place_pm_on_face` | same | always |
| 74 | `mark_asymmetric_plus_minus` | Mark as asymmetric plus/minus… | `_place_apm_on_face` | same | always |
| 75 | `mark_diametral_size` | Mark as diametral size… | `_place_dsz_on_face` | same | always |
| 76 | `mark_mmc_lmc_size` | Mark as MMC / LMC size… | `_place_msz_on_face` | same | always |
| 77 | `mark_statistical_hexagon` | Mark as ST hexagon… | `_place_sth_on_face` | same | always |
| 78 | `mark_origin_circle` | Mark as origin circle… | `_place_ori_on_face` | same | always |
| 79 | `mark_chain_form` | Mark as chain form… | `_place_chn_on_face` | same | always |
| 80 | `mark_baseline_form` | Mark as baseline form… | `_place_bsl_on_face` | same | always |
| 81 | `mark_ordinate_form` | Mark as ordinate form… | `_place_odn_on_face` | same | always |
| 82 | `mark_through_line_diameter` | Mark as through-line diameter… | `_place_tld_on_face` | same | always |
| 83 | `mark_hole_callout` | Mark as hole callout… | `_place_hcs_on_face` | same | always |
| 84 | `mark_angular_arc` | Mark as angular arc… | `_place_aar_on_face` | same | always |
| 85 | `mark_radial` | Mark as radial… | `_place_rad_on_face` | same | always |
| 86 | `mark_diametral_form` | Mark as diametral form… | `_place_dlf_on_face` | same | always |
| 87 | `mark_linear_form` | Mark as linear form… | `_place_lnf_on_face` | same | always |
| 88 | `mark_offset_span` | Mark as offset span… | `_place_ofs_on_face` | same | always |
| 89 | `mark_dimension_line` | Mark as dimension line… | `_place_dln_on_face` | same | always |
| 90 | `mark_arrowed_span` | Mark as arrowed span… | `_place_ars_on_face` | same | always |
| 91 | `mark_rim_leader` | Mark as rim leader… | `_place_rml_on_face` | same | always |
| 92 | `mark_circular_leader` | Mark as circular leader… | `_place_crl_on_face` | same | always |
| 93 | `mark_linear_span` | Mark as linear span… | `_place_lsp_on_face` | same | always |
| 94 | `mark_origin_arrowhead` | Mark as origin arrowhead… | `_place_oah_on_face` | same | always |
| 95 | `mark_adjacent_feature_line` | Mark as adjacent-feature line… | `_place_afl_on_face` | same | always |
| 96 | `mark_shared_origin_stack` | Mark as shared-origin stack… | `_place_sos_on_face` | same | always |
| 97 | `mark_opposite_rim_span` | Mark as opposite-rim span… | `_place_ors_on_face` | same | always |
| 98 | `move_triad` | Move | `_begin_triad` | part face, `has_part`, not assembly, not sketch, not rollback | always when shown |
| 99 | `properties` | Properties… | `_show_properties` | any non-empty / non-sketch-canvas target | always |
| 100 | `fit` | Fit to view | `_fit_to_view` | every 3D list | disabled if not `can_fit` |
| 101 | `home` | Home view | `_go_home` | every 3D list | disabled if not `can_home` |
| 102 | `mate_mode` | Mate two faces | `_toggle_mate_mode` | every 3D list except drawing-doc empty | disabled if not `in_assembly` |
| 103 | `named_faces` | Named faces | toggle named-face dock | face / empty / instance (not drawing-doc edge) | always; checked if dock open |

Toolbar strip on this target (enabled head, max 5): Copy face id,
Insert face id at cursor, Rename face…, Section through this face,
Sketch on this face.

### 3.2 Assembly face (`face_in_assembly`) — 12 rows

Modelling and all 81 Mark-as rows are **hidden** (an assembly run has
no `@part.sketch` / `part.fillet` to write). Instance rows are
**shown**.

| Key | Label | Action | Enable |
|---|---|---|---|
| `copy_id` | Copy face id | same | always |
| `insert_id` | Insert face id at cursor | same | always |
| `rename_face` | Rename face… | same | always |
| `section_face` | Section through this face | same | `face_is_sectionable` |
| `move_triad` | Move | `_begin_triad` on the instance | always |
| `open` | Open this part | `_apply_instance_action` | always on this menu (tree menu may disable if the file is missing) |
| `toggle_transparency` | Transparent | `_apply_instance_action` | always |
| `properties` | Properties… | `_show_properties` | always |
| `fit` | Fit to view | `_fit_to_view` | `can_fit` |
| `home` | Home view | `_go_home` | `can_home` |
| `mate_mode` | Mate two faces | `_toggle_mate_mode` | enabled; checked if mate mode is on |
| `named_faces` | Named faces | dock toggle | always |

### 3.3 Part edge (`edge_in_part`, `has_part=True`) — 9 rows

| Key | Label | Action | Shown when | Enable |
|---|---|---|---|---|
| `copy_id` | Copy edge id | clipboard of `<face>.edge_N` | edge | always |
| `insert_id` | Insert edge id at cursor | insert that id | edge | always |
| `fillet_edge` | Fillet this edge… | `_place_fillet_on_edge` | part edge, `has_part` | always |
| `chamfer_edge` | Chamfer this edge… | `_place_chamfer_on_edge` | same | always |
| `properties` | Properties… | `_show_properties` | edge | always |
| `fit` | Fit to view | `_fit_to_view` | | `can_fit` |
| `home` | Home view | `_go_home` | | `can_home` |
| `mate_mode` | Mate two faces | `_toggle_mate_mode` | | `in_assembly` |
| `named_faces` | Named faces | dock toggle | | always |

`has_part=False` hides Fillet / Chamfer.

### 3.4 Assembly edge — 10 rows

Copy / Insert edge id, then Move / Open this part / Transparent, then
Properties / Fit / Home / Mate / Named faces. No fillet or chamfer.

### 3.5 Instance (hit the body, no named face) — 8 rows

Move, Open this part, Transparent, Properties, Fit, Home, Mate, Named
faces.

### 3.6 Empty space, part run — 8 rows

| Key | Label | Action | Enable |
|---|---|---|---|
| `fit` | Fit to view | `_fit_to_view` | `can_fit` |
| `home` | Home view | `_go_home` | `can_home` |
| `mate_mode` | Mate two faces | `_toggle_mate_mode` | disabled; tip `Run an assembly first (F5)` |
| `named_faces` | Named faces | dock toggle | always |
| `move_triad` | Move | triad on the solid | hidden if no part, sketch sitting, or rollback |
| `sketch_on_plane` | Sketch on plane | `_start_sketch_on_plane` | hidden in assembly; checked if the mode is on |
| `drag_sketch_dimension` | Drag dimension | `_toggle_sketch_dimension_mode` | disabled until a sketch tab has a length/radius |
| `drag_feature` | Drag *parameter* or Drag depth | `_toggle_feature_gizmo` | disabled until a length feature is selected |

### 3.7 Empty space, assembly run — 5 rows

Fit, Home, Mate (enabled), Named faces, Drag mate (`drag_mate`). Drag
mate disables until a distance mate is selected. Part-only Move /
Sketch on plane / Drag dimension / Drag depth are **hidden**.

### 3.8 Drawing document, 3D tab — at most 8 rows

`_drawing_doc_entries` (`context_menu.py:1215`). Part modelling, the
81 Mark-as rows, and the toolbar strip are **hidden**.

| Target | Rows |
|---|---|
| Face | Copy face id, Insert face id at cursor, Properties…, Fit, Home, Named faces, Open part to edit |
| Edge | Copy edge id, Insert edge id at cursor, Properties…, Fit, Home |
| Empty | Fit, Home, Named faces |
| Other | Properties…, Fit, Home, Named faces |

Fit / Home disable with `No 3D view to frame` / `No saved view to
restore` when the flags are off.

### 3.9 Sketch canvas (empty, sketch sitting)

Andrew's S2r hard requirement
([docs/ux/sketch-canvas-context-menu.md](../ux/sketch-canvas-context-menu.md)):
every sketch tool stays on the first level. **Do not nest this menu.**

| Key | Label | Action | Enable | Shortcut painted |
|---|---|---|---|---|
| `sketch_end_chain` | End chain | canvas starter | hidden unless `sketch_chaining` | — |
| `sketch_line` | Line | canvas starter | always | L |
| `sketch_rectangle` | Rectangle | canvas starter | always | R |
| `sketch_circle` | Circle | canvas starter | always | C |
| `sketch_arc` | Arc | canvas starter | always | A |
| `sketch_centerline` | Centerline/construction | none | disabled; not in this build | — |
| `sketch_point` | Point | none | disabled; not in this build | — |
| `sketch_smart_dimension` | Smart Dimension | canvas starter | always | D |
| `sketch_trim` | Trim | canvas starter | always | — |
| `sketch_exit` | Exit Sketch | canvas starter | always | — |

Separators today: End chain (when present) | tools | Smart Dimension +
Trim | Exit Sketch.

### 3.10 Sketch entity — 3 rows

| Key | Label | Enable |
|---|---|---|
| `sketch_relation` | Add relation | disabled; not in this build |
| `sketch_toggle_construction` | Toggle construction | disabled; not in this build |
| `sketch_delete` | Delete | always |

### 3.11 Sketch dimension — 3 rows

| Key | Label | Enable |
|---|---|---|
| `sketch_edit_value` | Edit value | disabled if more than one dimension is selected |
| `sketch_delete` | Delete | always |
| `sketch_driving` | Driving/Reference | disabled; not in this build |

### 3.12 Other right-click surfaces (not this unit)

**Feature tree** (`feature_tree.py:1682`): Edit *(kind-specific
label)*, Rename, Move up, Move down, Suppress / Unsuppress, Rebuild
from, Rebuild all (only while rolled back). The part-tree solid offers
Move when `solid_move_available`.

**Assembly tree** (`assembly_actions.py:135`): Move, Transparent, Open
*<instance>*. Open disables when the source path is missing.

**Drawing sheet** (`drawing_preview_controller.py:207`): sheet — Edit
sheet, Fit sheet, Actual size, Suggest dimensions, Export PDF…, Export
SVG…, Re-render, Show 3D reference (8). View — Move view, Zoom to this
view, Show part in 3D (3). Dimension — Drag to reposition, Copy
snippet (2).

**Right-hold ring** (`viewport_ring.py:64`): Mate, Named faces, Drag
dimension, Drag depth, Transparent, Open this part. Sketch ring:
Line, Rectangle, Circle, Arc, Smart Dimension, Trim, Exit, inert NW.

## 4. Approved grouping (part face)

UX review 5364970040 on #2919 at `60cd9e5e`: **APPROVED WITH CHANGES**.
The inventory, one-level nest, hidden vs disabled (§6), accelerators
(§7) and the toolbar strip (§4.8) stand. The grouping below replaces
the draft in that review. No second spec round.

At most **one** submenu level. **Seven** named groups. No Undo/Redo.

### 4.1 First-level frequent items

Ordinary rows, above the groups, in this order. No Undo/Redo.

1. **Copy face id** (`copy_id`)
2. **Insert face id at cursor** (`insert_id`)
3. **Sketch on this face** (`sketch_on_face`)
4. **Move** (`move_triad`) — first-level; not inside Modify
5. **Properties…** (`properties`)

**Delete** is not a face command; it stays first-level on sketch
entity and sketch dimension only.

Do not also list these five inside a group.

### 4.2 The seven groups, in this order

| Group | First-level label | Members |
|---|---|---|
| Modify | **Modify** | 8: `place_hole`, `fillet_edge`, `chamfer_edge`, `draft_face`, `shell_face`, separator, `paint_face`, `rename_face`, `name_face` |
| View | **View** | 4: `section_face`, `fit`, `home`, `named_faces` |
| Size notes | **Size notes** | 20: creators, separator, then Mark-as A–Z — §4.3 |
| Hole & shape notes | **Hole & shape notes** | 19: Mark-as A–Z — §4.4 |
| Dimension style | **Dimension style** | 15: Mark-as A–Z — §4.5 |
| Tolerances | **Tolerances** | 31: creators, separator, then the other 29 A–Z — §4.6 |
| Assemble | **Assemble** | 1: `mate_mode` |

A group that would be empty is omitted, not shown dead. The
**Assemble** title is **always enabled**. Mate inside stays disabled
in a part run with `Run an assembly first (F5)`. A disabled QMenu
title cannot be opened, so the reason would never be seen.

Count: 5 + 8 + 4 + 20 + 19 + 15 + 31 + 1 = 103.

### 4.3 Size notes (20) — values, limits, counts

Creators first: `declare_dimension`, `place_pmi`. Then a separator.
Then these Mark-as keys, **sorted A–Z by visible label**:
`mark_not_to_scale`, `mark_single_limit`, `mark_statistical`,
`mark_statistical_hexagon`, `mark_reference`, `mark_basic`,
`mark_plus_minus`, `mark_asymmetric_plus_minus`, `mark_limit`,
`mark_mmc_lmc_size`, `mark_arrows_outside`, `mark_between`,
`mark_between_extremities`, `mark_continuous_feature`,
`mark_continuous_feature_hexagon`, `mark_equally_spaced`,
`mark_typical`, `mark_nx`.

### 4.4 Hole & shape notes (19)

All Mark-as, **sorted A–Z by visible label**: `mark_thru`,
`mark_deep`, `mark_counterbore`, `mark_countersink`, `mark_spotface`,
`mark_hole_callout`, `mark_taper`, `mark_slope`, `mark_chamfer`,
`mark_arc_length`, `mark_spherical`, `mark_controlled_radius`,
`mark_square`, `mark_diametral`, `mark_diametral_size`,
`mark_diametral_form`, `mark_radial`, `mark_through_line_diameter`,
`mark_angular_arc`.

### 4.5 Dimension style (15)

All Mark-as, **sorted A–Z by visible label**: `mark_origin_circle`,
`mark_chain_form`, `mark_baseline_form`, `mark_ordinate_form`,
`mark_linear_form`, `mark_offset_span`, `mark_dimension_line`,
`mark_arrowed_span`, `mark_rim_leader`, `mark_circular_leader`,
`mark_linear_span`, `mark_origin_arrowhead`,
`mark_adjacent_feature_line`, `mark_shared_origin_stack`,
`mark_opposite_rim_span`.

### 4.6 Tolerances (31)

Creators first: `mark_datum`, `declare_tolerance`. Then a separator.
Then the other 29, **sorted A–Z by visible label**:
`mark_all_around`, `mark_all_over`, `mark_leader_elbow`,
`mark_double_circle`, `mark_datum_target`,
`mark_movable_datum_target`, `mark_composite_fcf`, `mark_envelope`,
`mark_free_state`, `mark_projected`, `mark_independency`,
`mark_tangent_plane`, `mark_unequally_disposed`,
`mark_unequally_disposed_offset`, `mark_translation`,
`mark_fcf_translation`, `mark_fcf_unequally_disposed`,
`mark_fcf_unequally_disposed_offset`, `mark_fcf_tangent_plane`,
`mark_fcf_derived`, `mark_fcf_unit_basis`, `mark_fcf_average`,
`mark_fcf_reference`, `mark_fcf_basic`, `mark_derived`,
`mark_unit_basis`, `mark_average`, `mark_mmc`, `mark_datum_mmc`.

Alphabetical order puts the `FCF …` rows next to each other.

### 4.7 What the user sees on a part face

```
Copy face id
Insert face id at cursor
Sketch on this face
Move
Properties…
────────
Modify              >
View                >
Size notes          >
Hole & shape notes  >
Dimension style     >
Tolerances          >
Assemble            >
```

First level is **5 rows + 7 groups**. One nest only.

**Rename** / **Name** labels (N1): word them from the two handlers so
they are not twins — panel cell vs `part.rename_face` in the file.
Keys stay `rename_face` and `name_face`.

### 4.8 Other targets after grouping

| Target | Nest? | Shape |
|---|---|---|
| Assembly face / edge / instance | **No** | Stay flat (8–12 rows). No Assemble wrapping. |
| Part edge | No | 9 rows stay flat. Fillet / Chamfer stay first-level. |
| Empty part / assembly | No | 5–8 rows stay flat. |
| Drawing 3D tab | No | Already ≤8. |
| Sketch canvas / entity / dimension | No | S2r: tools stay first-level. Delete stays first-level. |

### 4.9 Toolbar strip

`toolbar_entries` stays the first five **enabled** commands from
today's head: Copy, Insert, Rename, Section, Sketch on this face.
Grouping must not feed group titles into that strip and must not
reorder those five. Rename and Section live in **Modify** and
**View** on the list; they remain on the strip.

## 5. Ordering rationale

1. **Identify, then change, then look, then annotate.** Copy / Insert
   answer "what is this called". Sketch on this face and Move are the
   two common face/body verbs (G19). Properties inspects without
   writing.
2. **Modify** folds the old two-row "This face" group (rename / name)
   after paint, so a slot opens for **Hole & shape notes**.
3. **View** is the camera and the section cut. Named faces is a dock.
4. **Size notes → Hole & shape notes → Dimension style → Tolerances**
   is how a drafter works: a number, a hole/shape mark, how it is
   drawn, then a frame.
5. **Assemble last.** Showing or hiding it never shifts the other
   groups. The title stays enabled so a part-run user can open it and
   read the F5 tip on Mate.
6. Inside the four note groups: **creators first**, then Mark-as
   **A–Z by visible label**. Today's code order was just the order
   the rows were written. Modify and View keep the order in §4.2.
7. Empty-space, assembly, and sketch menus stay flat.

## 6. Hidden vs disabled

Keep the rule the module already documents
(`context_menu.py:1176–1203`, `_view_wide` at `4151`):

**Hide** when the command cannot become live without a different
document or a different run:

- Part-only writers (sketch on face, hole, fillet, chamfer, draft,
  shell, paint, every Mark-as, name face, declare *, place PMI, part
  Move, sketch on plane, drag depth, drag dimension) in an assembly.
- Assembly-only writers (Open this part, Transparent, instance Move,
  drag mate) in a part run.
- The whole part-modelling list on a drawing document.
- End chain when nothing is chaining.
- Rebuild all on the feature tree when the bar is not parked.
- A group whose every member would be hidden.

A **group title is never disabled**. Assemble stays openable in a
part run; only Mate inside is grey.

**Disable** (keep the row, grey, tooltip says what to do) when the
same session can make it live:

- Fit / Home when the viewport cannot frame or restore.
- Mate two faces in a part run (`Run an assembly first (F5)`).
- Section / Sketch on this face / Hole Wizard on a non-planar face.
- Drag dimension / Drag depth / Drag mate when the matching
  selection is missing.
- Sketch stubs that are not in this build (Centerline, Point, Add
  relation, Toggle construction, Driving/Reference).
- Edit value when more than one dimension is selected.

The toolbar strip still **drops** disabled rows. A grey button with
no reason is worse than a shorter strip.

Do not start hiding Mark-as rows that lack a dimension on the face.
Today they stay enabled and the writer refuses. Changing that is a
different product call (the drawing-bucketing spec's Hide tier is
for a `.kendraw`, not this part-face menu).

## 7. Keyboard accelerators

Most 3D context rows paint no chord today. Sketch rows already paint
`RadialItem.shortcut` and do **not** register a `QAction` shortcut
(`mainwindow.py:2237`: that would fight the viewport's L / R / C / A
/ D). Keep that rule.

Paint the existing global chord on the matching row. Do not bind a
second `QAction`. Do not invent new chords.

| Menu row | Chord already shipped | Where it is bound |
|---|---|---|
| Insert face / edge id | I | viewport `QShortcut` (`CHORD_INSERT`) |
| Hole Wizard… | Ctrl+Shift+H | Features / `CHORD_HOLE` |
| Fit to view | F | viewport; Drawing tab fits the sheet |
| Home view | Home | viewport; Drawing tab fits the sheet |
| Named faces | Ctrl+Shift+F | `CHORD_NAMED_FACES` |
| Mate two faces | Ctrl+M | `CHORD_MATE` (not Hold M) |
| Sketch Line / Rectangle / Circle / Arc / Smart Dimension | L / R / C / A / D | painted on the sketch menu; armed only while sketching |
| Delete (sketch entity / dimension) | none painted today | leave unpainted; Delete key is not a context-menu binding |

Undo / Redo stay on Edit (`Ctrl+Z` / `Ctrl+Y` / `Ctrl+Shift+Z`). They
are not context-menu rows.

Copy face id has no chord (I is Insert). Section, Rename, Move, and
the Mark-as rows have none. Do not add any in this unit.

Ctrl+? (`HELP_CHORDS`) is unchanged. This spec does not grow the
shortcut sheet.

## 8. Nothing lost, nothing duplicated

Part-face keys on this main: **103**. Approved homes:

| Home | Count | Keys |
|---|---|---|
| First-level frequent | 5 | `copy_id`, `insert_id`, `sketch_on_face`, `move_triad`, `properties` |
| Modify | 8 | `place_hole`, `fillet_edge`, `chamfer_edge`, `draft_face`, `shell_face`, `paint_face`, `rename_face`, `name_face` |
| View | 4 | `section_face`, `fit`, `home`, `named_faces` |
| Size notes | 20 | §4.3 |
| Hole & shape notes | 19 | §4.4 |
| Dimension style | 15 | §4.5 |
| Tolerances | 31 | §4.6 |
| Assemble | 1 | `mate_mode` |
| **Total** | **103** | |

5 + 8 + 4 + 20 + 19 + 15 + 31 + 1 = 103.

Every key in §3.1 appears in exactly one home. No key is listed in two
groups. Undo/Redo are not added.

Other targets keep the same keys they have today. The ring, feature
tree, assembly tree, and sheet menus are not re-homed.

## 9. Implementation

- `entries_for` returns first-level `RadialItem`s and one-level
  `MenuGroup`s on a part face. No public `submenu_spec` / `group=` on
  `RadialItem`.
- `_fill_context_menu` uses `QMenu.addMenu` for a group. The group
  title is always enabled. One nest only.
- Dispatch stays `_act_on_viewport_entry` by `key`.
- `toolbar_entries` keeps the five enabled heads in §4.9.
- Tests pin group titles in C1 order, A–Z after the separator in the
  four note groups, the 103-key set, and submenu dispatch by key.
- Do not change `RING_ORDER` or S2r sketch order.

## 10. UX review (closed)

Review 5364970040 answered the five asks: no Undo/Redo; Assemble last
and always openable; Size notes split (20 + 19); assembly targets
stay flat; titles in §4.2 are final. This text is that review.
)
