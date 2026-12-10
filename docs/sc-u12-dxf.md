# U12 — DXF / DWG (phase 1 spec, review round)

**Status:** spec only. No product code. Drawings re-reviews this text before any code.
**Branch:** `cursor/sc-u12-dxf`
**Base:** `main` `52521a08cb968fd7ba30966bd5b909aadceb5b7d`
**Moves:** DXF / DWG
**Review folded in:** PR comment 5846775926 (Drawings REQUEST_CHANGES, Lead rulings, Foundation licence ruling). UI review 5326091851 (REQUEST_CHANGES) and 5326128024 (APPROVE). OCC review 5326095927 (APPROVE WITH CHANGES, ezdxf 1.4.4) and 5326133136 (APPROVE WITH NITS). Drawings re-review issuecomment-5846887571, then D1–D3. D3 replaces the earlier ISO-quote note: Lead ruled the dot is a zero-length element. Lead ruling on import size (2026-09-26): over the cap the import refuses and does not truncate; a path reference is backlog, not an open question.

Phase 2 starts after #2591 has merged, because both edit `_VERBS` in `kenforma/drawing/commands.py`. The import's source write also waits for the undoable span replace U6 #2635 adds on `kenforma/ui/editor.py`. Drawings re-reviews this spec before that code. UI has requested the source-write change below.

The external-converter path is **phase 2 of this PR**, together with the R2013 DXF work and the KF1DWG rename. It is not a follow-up. The matrix cell starts with `shipped` only when the DXF checks and the converter checks below both pass. A landing that finishes the DXF and leaves the converter or the rename undone keeps the cell starting with `Partial`. This spec does not edit `docs/competitive-feature-matrix.md`.

`linear_unit`, `Centerline`, and `cutting_plane_style_for` are the names on #2606 (`kenforma/drawing/layout/sheet_format.py`, `kenforma/drawing/annotation/centerline.py`, `kenforma/drawing/layout/lead_rulings.py`). Phase 2 calls those functions. It does not add a second unit switch, a second centreline class, or a second cutting-plane dash table. If those names are still only on #2606 when phase 2 starts, the tests import them and the implementation waits for that merge rather than copying the tables.

## What already ships

Matrix cell (pillar 3, must-have):

> Partial — DXF R12 shipped; KF1DWG first-slice writer (#685; not AutoCAD binary / no ODA round-trip vendor import)

SolidWorks, NX, and Fusion are `Yes`.

| Path | Today | Where |
|---|---|---|
| DXF R12 | `backend='dxf'` writes ASCII `$ACADVER` `AC1009`. One layer `KENFORMA`. Hidden edges use linetype `HIDDEN` from `DASH_HIDDEN`. Circles and arcs stay `CIRCLE` and `ARC`. Other strokes are width-carrying `POLYLINE`. | `kenforma/drawing/backend/dxf.py` |
| Dimensions | Exploded lines and `TEXT` via `render_dxf`. No `DIMENSION`, no `DIMSTYLE`. | `dimension.py`, `radial.py`, `angular.py`, `ordinate.py` |
| Hatches / text | Section hatch is line segments. Text is R12 `TEXT` on `Standard`. `%%c` `%%d` `%%p` for ⌀ ° ±. | `dxf.py`, `_dxf_helpers.py` |
| Centre / phantom | Style table is visible and hidden only. `DXF_LINETYPE_CENTER` is unused. | `_styles.py` |
| Menus | Export is STEP, SVG, PDF. File has no Import. Sketch context has no DXF import. Drawing verbs `export_dxf` and `export_dwg` exist. | `mainwindow.py`, `feature_tree.py`, `commands.py` |
| KF1DWG | `backend='dwg'` wraps the R12 stream. Magic `KF1DWG\n`. Files use the `.dwg` suffix and the verb says "Export DWG". `import_dwg` refuses vendor `AC10xx` and reconstruction. | `drawing/dwg.py`, `backend/dwg.py` |
| ezdxf | `ezdxf>=1.1` in `install_requires`. MIT. Approved by the Foundation ruling below. Phase 2 pins `ezdxf>=1.1,<2`. OCC measured 1.4.4. | `setup.py` |
| Sketch targets | `line`, `arc`, `circle`, closed `polyline`, `ellipse`. No spline. | `sketch/_sketch.py` |

R12 tests that stay behaviour-green: `tests/test_drawing_backend_dxf.py`, `tests/test_drawing_dxf_linetypes.py`, `tests/test_drawing_dxf_release_gate.py`. KF1DWG tests keep the wrapper behaviour (magic, CRC, circle radius, refusals) through the rename in check 26.

Backlog rank 14 is updated in this commit (Lead ruling 3). True `DIMENSION` entities are in scope for R2013 only. The later-table row is folded into rank 14. R12 stays exploded.

## Row closes when

### Modern DXF export

1. **A user can export it.** With a drawing open, Export → Export DXF (R2013)… writes the file. The drawing check/export verb "Export DXF (R2013)" calls the same writer. `Drawing.export(..., backend='dxf2013')` is that writer. A two-sheet drawing writes `name-sh1.dxf` and `name-sh2.dxf`.
   **Test:** `tests/test_drawing_dxf_r2013.py` reads `$ACADVER` `AC1027`. A menu test enables the action and the verb on a `.kendraw` and disables them otherwise, the same gate SVG and PDF use.

2. **The file is R2013 ASCII and opens cleanly.** `ezdxf.readfile` opens it. `doc.audit()` reports `has_errors` false.
   **Test:** `readfile` then `audit()` on the written file.

3. **Layers.** The layer table has `VISIBLE` (Continuous), `HIDDEN` (HIDDEN), `CENTER` (CENTER), `PHANTOM` (PHANTOM), `CUTTING-PLANE` (the cutting-plane linetype from check 10), `DIMENSIONS` (Continuous), `HATCH` (Continuous), `TEXT`, and `TITLEBLOCK`. Every entity linetype name exists in the LTYPE table. A hidden projected edge is on `HIDDEN`. A `Centerline` and a centre mark are on `CENTER`. A phantom stroke is on `PHANTOM`. `HIDDEN` keeps `DASH_HIDDEN`.
   **Test:** one hidden edge, one `Centerline`, one centre mark (`centre_mark_segments`), and one phantom stroke land on those layers.

4. **View scale, and the measurement is the model value in the sheet's linear unit.** Defpoints are in sheet millimetres, so a 1:2 view's defpoint distance is half the model length. Each view gets a dimstyle override:
   - `MM`: `DIMLFAC = 1 / view.effective_scale`. A 1:1 view uses `DIMLFAC` 1. A recomputing reader shows the model length in millimetres.
   - `IN`: `DIMLFAC = 1 / (view.effective_scale * 25.4)`. A 1:1 view uses `DIMLFAC` 1/25.4. A recomputing reader shows the model length in inches. `DIMLFAC = 1 / effective_scale` on an `IN` sheet would show millimetres, which contradicts the inch `DIMZIN` in check 6 and the inch text override.
   On an `MM` sheet the 1e-4 comparison is model millimetres. On an `IN` sheet it is model inches. The test also records the sheet distance between defpoints.
   **Test:** an `MM` view at scale 1:2 dimensions a 10 mm model edge. Defpoints are 5 mm apart. `DIMLFAC` is 2. The measurement is 10 mm within 1e-4 mm. An `IN` view at 1:1 dimensions a 25.4 mm edge. `DIMLFAC` is 1/25.4. The measurement is 1.000 within 1e-4. An `IN` view at 1:2 of that same edge has defpoints 12.7 mm apart, `DIMLFAC` 1/12.7, and the measurement is 1.000 within 1e-4. The bracket ⌀9.525 hole, on a 1:1 `MM` sheet, is a diameter `DIMENSION` entity (or a dimension block) measuring 9.525 mm. A `CIRCLE` of that diameter is not enough.

5. **Text override matches SVG.** Each `DIMENSION` carries a text override (DXF group 1) equal to the string the SVG backend prints for that annotation, so a reader that does not recompute still shows Kenforma's text. The override covers tolerance and limit text, reference parentheses, the basic-dimension text, the nX prefix, and the same decimal precision as SVG. The basic frame itself is geometry in the rendered block; the override is the text inside it.
   **Test:** four dimensions — one toleranced, one reference, one basic, one count-prefixed — and each override equals that dimension's SVG text.

6. **Rendered block and dimstyle from Kenforma constants.** Each `DIMENSION` is passed through ezdxf `render()` so the anonymous block is stored on the entity. The dimstyle sets arrow size from `DIM_ARROWHEAD_LENGTH` (3.0 mm), text height from `dim_text_height_for(sheet)` (capital height), witness gap from `DIM_EXTENSION_GAP` (1.5 mm), and witness overshoot from `DIM_EXTENSION_OVERSHOOT` (3.0 mm). `DIMZIN`, `DIMDEC`, and `DIMDSEP` follow `format_for(sheet).linear_unit`:
   - `MM`: `DIMZIN` 8 (keep the leading zero, suppress trailing zeros). `DIMDEC` is the dimension's decimal places. `DIMDSEP` is the decimal mark in the SVG string.
   - `IN`: `DIMZIN` 4 (suppress the leading zero, keep trailing zeros out to that precision). `DIMDEC` and `DIMDSEP` as above.
   The classes are `LinearDimension` and `DiameterDimension` (linear/aligned), `RadialDimension` (radius), `DiametralDimension` and `ThroughLineDimension` (diameter), `AngularDimension` (angular), `OrdinateDimension` (ordinate), and `BaselineDimension` (one linear `DIMENSION` per baseline level). GD&T, welds, balloons, hole callouts, and notes still appear as text or geometry.
   **Test:** the block has entities after `render()`. Dimstyle fields equal the constants. One metric sheet and one inch sheet (`linear_unit` `MM` and `IN`) produce the two `DIMZIN` values, and a metric `0.500` prints with a leading zero and without extra trailing zeros, while an inch value below 1 prints without a leading zero and with trailing zeros to its precision.

7. **Real lineweights.** R2013 geometry uses group 370, in hundredths of a millimetre, read at runtime from `CENTRELINE_RULES` in `kenforma/drawing/layout/lead_rulings.py`. There are no copied 50/35/25 constants. Visible sharp and outline use `visible_width_mm` (0.6 mm → 60). Hidden, centre, dimension, extension and hatch use `thin_width_mm` (0.3 mm → 30). `$LWDISPLAY` is 1. Width-carrying polylines stay on the R12 backend. Cutting-plane strokes keep `cutting_plane_style_for` widths (0.3 / 0.6 mm → 30 / 60).
   **Test:** a visible edge's group 370 is greater than a hidden edge's, the two values equal `round(CENTRELINE_RULES.visible_width_mm * 100)` and `round(CENTRELINE_RULES.thin_width_mm * 100)`, and `$LWDISPLAY` is 1. Patching `CENTRELINE_RULES` changes the written weights.

8. **Header units and sheet space.** `$INSUNITS` is 4 (millimetres). `$MEASUREMENT` is 1 (metric). `ezdxf.new('R2013')` defaults to `$INSUNITS` 6 (metres), so the writer sets 4 explicitly. Model space is the sheet in millimetres at 1:1. View scale lives in `DIMLFAC` (check 4), not in a scale of the sheet. One file per sheet.
   **Test:** those two header variables, and the sheet corner at `(width_mm, height_mm)`.

9. **Centre and phantom patterns.** `CENTER` is the signed `CENTRELINE_RULES.chain_dash` (Lead ruling; `'8 1.2 1.5 1.2'`), the same dash SVG/PDF `Centerline` draws. Both `MM` and `IN` sheets use that ruling. There is no second CENTER table. `PHANTOM` still switches on `linear_unit`:
   - Metric (`MM`). Linetype `PHANTOM` is ISO 128-2:2022 line type **05.1**. Line width `d` = `LINE_WIDTH_DIMENSION`. No dot length is pinned, because nobody has the ISO 128-2 text. Every dot in `PHANTOM` is a zero-length DXF dash element, drawn as a pen-width point. The long dash stays 24d and the gaps stay 3d. Dashes are positive and gaps are negative. `PHANTOM` is 24d, −3d, 0, −3d, 0, −3d. The constant's comment cites the ISO 128-2 05.1 row and says the Table 4 dot value is not verified against the text, so the dot is encoded as length 0. The comment does not quote the row.
   - Inch (`IN`). `PHANTOM` element lengths are transcribed from ASME Y14.2 into named constants. Dashes in that tuple are positive and gaps are negative. The comment cites the clause that prints the lengths. The test asserts the DXF pattern equals that transcribed tuple. This spec does not print an inch dash string, because a number that is not copied from that clause would be a guess.
   **Test:** `tests/test_drawing_dxf_linetype_standards.py` on an `MM` sheet: `CENTER` equals the signed `CENTRELINE_RULES.chain_dash`, and `PHANTOM` equals `(24d, -3d, 0, -3d, 0, -3d)`. The PHANTOM comment cites ISO 128-2 05.1 and says the Table 4 dot value is not verified. On an `IN` sheet `CENTER` is still that signed chain, and `PHANTOM` equals the transcribed tuple, with dashes positive and gaps negative, and the comment contains `ASME Y14.2` plus the clause. Patching `CENTRELINE_RULES.chain_dash` changes the written `CENTER` pattern.

10. **Cutting-plane lines, arrows, and labels.** The chain goes on layer `CUTTING-PLANE`. The linetype is `cutting_plane_style_for(sheet)`: the same unit switch SVG uses (metric ISO 128, inch ASME Y14.2, chosen by `linear_unit`, not by paper size). The chain is one entity. The thick ends are separate entities at `end_width_mm`, on the same layer. The viewing-direction arrows are separate entities on `CUTTING-PLANE` too. They are not a linetype effect. Section labels, the letters at the arrows and the `SECTION A-A` caption, go on layer `TEXT`.
    **Test:** one metric sheet and one inch sheet. The chain's pattern equals `cutting_plane_style_for(sheet).dash`. Two end entities use the end width. The chain entity is a different entity from either end. The arrows are further entities on `CUTTING-PLANE`, distinct from the chain and from the ends. The arrow letters and the `SECTION A-A` caption are on `TEXT`.

11. **Hatch islands.** An annular cut region (outer loop plus a hole loop) is one `HATCH` with an outer path and a hole path. The outer path is flagged external and outermost (DXF group 92 bits 0 and 4). The hole path is the default (neither bit). The pattern is user-defined, at `hatch_spacing_mm` (default `DEFAULT_HATCH_SPACING_MM`, 2.0 mm). The pattern name is not `ANSI31`. Angle matches `hatch_angle_deg`.
    **Test:** path count 2, one flagged external+outermost and one default, spacing 2.0 mm between adjacent pattern lines, pattern type user-defined.

12. **Symbols do not depend on a missing glyph.** ⌀ ° ± stay the R12 control codes `%%c` `%%d` `%%p`, which a reader draws with its own font. The Y14.5 hole-callout marks that have no DXF control code — counterbore ⌴ (U+2334), countersink ⌵ (U+2335), and depth ↧ (U+21A7) — map to the ASME Y14.5 lettered abbreviations `CBORE`, `CSK`, and `DP`. They are not written as raw Unicode and not as `\U+` escapes. Other Y14.5 frame symbols stay geometry, the way R12 frames already do. The times glyph `×` (U+00D7) and the title-block em dash stay on the R12 path so the pinned fixture bytes do not move; R2013 maps them to `X` and `-`. The `KENFORMA` text style stores the font file basename readers resolve by, after `_register_default_font()`. When DejaVu registered, the STYLE record stores `DejaVuSans.ttf`. The Helvetica fallback has no font file, so that record stores `Helvetica`. Neither value is a directory path.
    **Test:** a drawing with a counterbore `HoleCallout` and a countersink `HoleCallout` exports, `ezdxf.readfile` opens it, and the audit is clean. Every `TEXT` and `MTEXT` string is ASCII and contains no `\U+` escape. The counterbore value contains `CBORE` and the countersink value contains `CSK`. The style font is `DejaVuSans.ttf` when DejaVu registered and `Helvetica` otherwise, and it contains no `/`.

13. **R12 bytes stay.** `backend='dxf'` still writes `AC1009` with exploded dimensions and polyline widths. `tests/test_drawing_dxf_r12_bytes.py` exports two fixtures and compares each file's bytes to the OCC-verified pins from `537b8a91` on OCCT 7.9.0 and 8.0.1 (twice each, deterministic): bracket `fdb72417d0dad5c206baac7650191bed1620cacf3fe68d84bfa1a61f89cb6cbc`, `sae_manifold_section` `b1a875987da79d7ec4c053975b00e13eeb59eea593265de38cc5e2d26cb4de16`. A later change that would move those bytes must stop and report rather than re-pin. Rank 14 in `docs/backlog.md` records that true `DIMENSION` entities are R2013-only and that the R12 BLOCK-plus-INSERT plan is withdrawn.

14. **Sequencing.** The `_VERBS` edit in `commands.py` lands after #2591. Until that merge, phase 2 does not start.

### DXF import into a sketch

15. **A user can start it.** File → Import → DXF… opens a dialog: file, layers (default all), and units. When `$INSUNITS` is 1, 2, 4, 5, or 6 the dialog shows that unit, and an explicit millimetres or inches pick overrides it. The summary names the file code and the unit used. Otherwise the user must choose millimetres or inches, and the prompt has no default. The feature-tree context menu on a sketch feature, and the Sketch on Plane menu while a sketch plane is active, both offer Import DXF… with that sketch selected. With no part, or no target sketch, all three entry points show the same sentence and create nothing: `Import DXF needs a sketch.` After a successful import the dialog shows the skip summary from check 20. Each non-zero `skipped` key is in that summary.
    **Test:** `tests/test_ui_dxf_import_menu.py` reaches both entry points and asserts the sentence `Import DXF needs a sketch.` byte for byte. A file with one spline asserts that the summary contains `SPLINE` and `1`.

16. **Geometry, bulges, and OCS.** The importer reads modelspace only. Paper space is not read and is not counted. The headless importer maps `LINE` → `sk.line`, `ARC` → `sk.arc`, and `CIRCLE` → `sk.circle`.
    A closed `LWPOLYLINE` or 2D `POLYLINE` whose bulges are all zero becomes one `sk.polyline`. An open polyline whose bulges are all zero becomes one `sk.line` per segment, because `Sketch.polyline` is closed-only. A polyline with any nonzero bulge, open or closed, becomes a chain of `sk.line` and `sk.arc`, one arc per bulge segment. Width, start-width, and end-width are ignored. A positive bulge is counter-clockwise and a negative bulge is clockwise, from vertex *i* to vertex *i+1*. `sk.arc` starts at vertex *i*. `start_angle` is the angle of vertex *i* about the centre. `sweep_angle = 4·atan(bulge)`, negative for clockwise, written in the sketch file's angle unit. ezdxf `bulge_to_arc` and `virtual_entities()` always return a CCW arc and swap the endpoints of a negative bulge, so the importer does not copy that swapped order. Floats in the call list use `repr()` (shortest round-trip). A closed square `(0,0, bulge=1), (10,0), (10,10), (0,10)` is one arc, centre `(5,0)`, radius 5, from 180° to 0° counter-clockwise, sweep +180°, through `(5,-5)`, outside the square, plus three lines.
    `ARC`, `CIRCLE`, `LWPOLYLINE`, and 2D `POLYLINE` coordinates are OCS. Map them to WCS with the entity's `ocs()` before the sketch sees them. `LINE` and a 3D `POLYLINE` are already WCS and are not passed through `ocs()`. `ELLIPSE` centre and major axis are already WCS and are not passed through `ocs()`. A −Z extrusion on an ellipse only reverses the parameter direction, which does not matter for a full ellipse. Passing that ellipse through `ocs()` would mirror a centre at `(10,0)` to `(-10,0)`. Extrusion `(0,0,-1)` on an arc mirrors X and reverses arc direction. The import keeps the WCS start and end. "±Z" means the extrusion, after normalising, is within 1e-12 of `(0,0,1)` or `(0,0,-1)`. Anything else increments `skipped[(dxftype, 'not_in_plane')]` and adds nothing. `dxftype` is the string ezdxf `dxftype()` returns.
    **Nonzero Z, one policy.** An entity whose points share one WCS Z, including a uniform `elevation` after `ocs()`, imports in the sketch plane. `flattened_z` reports that world Z after `ocs()` and unit scaling, as `(dxftype, count, z_mm)`. It is not the raw `elevation`. An `LWPOLYLINE` with `elevation` 3 and extrusion `(0,0,-1)`, in a millimetre file, sits at `z_mm = -3`. Mixed Z within one entity, a nonzero `thickness`, and `3DFACE`, `3DSOLID`, and `MESH` increment `skipped[(dxftype, '3d')]`. A polyface mesh and a 3D polyline both report `dxftype()` `POLYLINE`, so those skips are `skipped[('POLYLINE', '3d')]`.
    **Endpoints, after scaling to millimetres.** A segment of length ≤ 1e-6 mm is dropped and increments `skipped[(dxftype, 'degenerate')]`. An open polyline whose first and last points are within 1e-6 mm is closed, and the duplicated last vertex is not emitted. A closed polyline whose last vertex repeats its first is de-duplicated. Separate `LINE` and `ARC` entities are not joined into profiles.
    Those calls are what check 22 writes. A successful app import is that source write. An in-memory sketch with no matching calls in the buffer is not a successful import. Coordinates and radii match within absolute 1e-6 mm after unit conversion, for coordinates up to 1e4 mm. Arc angles match within `max(1e-9 rad, 1e-9 mm / r)`. Arc start and end points also match within 1e-6 mm. The comparison is absolute, not relative.
    **Test:** `tests/test_dxf_sketch_import.py` (ezdxf fixture, no OCC) checks the call list. The bulged square yields that outside arc and three lines. A bulge of −1 from `(0,0)` to `(10,0)` starts at `(0,0)` with sweep −180°. The arc with centre `(10,0)`, radius 5, 0° to 90°, extrusion `(0,0,-1)` has WCS start `(-15,0)` and WCS end `(-10,5)`. An ellipse at `(10,0)` with extrusion `(0,0,-1)` stays at `(10,0)`. The app path is check 22, and that fresh-runner comparison uses these same tolerances.

17. **Layer filter.** A layer list imports only those layers. The match is case-insensitive, so `Cut` and `CUT` are the same layer and do not raise. An unknown name raises `DxfLayerMissing` and adds no entities.
    **Test:** a two-layer file, filter to one, the other line is absent. Filtering to `Cut` imports a line on `CUT`.

18. **Units.** Conversion uses this table and these exact factors. It does not call `ezdxf.units.conversion_factor` (inches come back as 25.4000000001, and code 0 raises `TypeError`).

    | `$INSUNITS` | Unit | Millimetres per file unit |
    |---|---|---|
    | 1 | inch | 25.4 |
    | 2 | foot | 304.8 |
    | 4 | millimetre | 1 |
    | 5 | centimetre | 10 |
    | 6 | metre | 1000 |

    By default a present code in that table wins. `ezdxf.new('R2013')` writes code 6, so a file that never sets units is a metre file and comes in at 1000 mm per file unit. An explicit choice of millimetres or inches wins over that code. The choice is the import dialog, or `units=` on the API. The import then reports the file's `$INSUNITS` code next to the unit it used. Code 0, a missing `$INSUNITS`, and every other code raise `DxfUnitsRequired` unless the caller passes millimetres or inches. R12 does not export `$INSUNITS`, so every R12 file, including today's `backend='dxf'` and the KF1DWG payload, needs that user-chosen unit. For a unitless file the prompt has no default selection, so Enter does not confirm a guessed unit. The file stays unimported until the user chooses millimetres or inches.
    **Test:** a 2 inch line is 50.8 mm. A 1 foot line is 304.8 mm. A 2 metre line is 2000 mm. Code 0, a missing header, and code 3 raise `DxfUnitsRequired`. Passing millimetres imports the code-0 file. With no `units=`, a code-1 file stays inches. A millimetre drawing saved with code 6 imports at 1000 mm per file unit with no override, and imports correctly with `units='mm'` (a 10-unit line is 10 mm, not 10000 mm). That result reports code 6 and millimetres. An R12 file with no caller unit raises. The unitless dialog has no current selection, and accepting it with no selection leaves the buffer unchanged.

19. **Splines and ellipses.** A `SPLINE` increments `skipped[('SPLINE', '')]` and adds no entity and no approximating polyline. A full `ELLIPSE` (parameter span 2π within 1e-9 rad), at any in-plane rotation, becomes `Sketch.ellipse`: `angle` is `atan2(major_axis.y, major_axis.x)` written in the sketch file's angle unit (the constructor takes that unit; the docstring's default is degrees), and `semi_minor = ratio * abs(major_axis)`. A partial ellipse increments `skipped[('ELLIPSE', 'ellipse_unsupported')]`, because the sketch has no elliptical arc. An ellipse whose extrusion is not within 1e-12 of ±Z increments `skipped[('ELLIPSE', 'not_in_plane')]`. Its centre and major axis are not passed through `ocs()`.
    **Test:** one spline leaves `skipped[('SPLINE', '')] == 1` and adds no entity. One full ellipse rotated 30° becomes `Sketch.ellipse` with that angle and the minor axis. One partial ellipse increments `skipped[('ELLIPSE', 'ellipse_unsupported')]` and adds nothing.

20. **INSERT is skipped, not exploded. One skip counter.** This is the chosen block policy. An `INSERT` is not exploded through `virtual_entities()`. ezdxf reports a MINSERT as `dxftype()` `INSERT` (with `mcount` greater than 1), so that skip is `skipped[('INSERT', '')]`, not a `MINSERT` key. The entities inside the block stay in the block. Exploding would turn a `DIMENSION`'s rendered block into sketch lines, which check 21 forbids. A file that is only blocks imports no geometry and shows the skip count.
    `skipped` is one `Counter` keyed by `(dxftype, reason)`. `dxftype` is the string ezdxf `dxftype()` returns. `reason` is `''` when the type is not imported, or `ellipse_unsupported`, `not_in_plane`, `3d`, or `degenerate` when a policy on an otherwise-imported entity skips it. There is no `skipped_splines` field and no `skipped_inserts` field. Every entity type not mapped by checks 16 or 19 (`DIMENSION`, `HATCH`, `TEXT`, `MTEXT`, `POINT`, `SOLID`, `LEADER`, `MLEADER`, `IMAGE`, `XLINE`, `RAY`, and the rest) increments `skipped[(dxftype, '')]` and adds nothing.
    **Test:** one `INSERT` of a two-line block yields `skipped[('INSERT', '')] == 1` and no new lines. One MINSERT yields the same key. One `TEXT` yields `skipped[('TEXT', '')] == 1`. A polyface yields `skipped[('POLYLINE', '3d')]`.

21. **Round trip.** `write_sketch_dxf` writes R2013 with `doc.units = 4` (`$INSUNITS` 4) and `$MEASUREMENT` 1, then the headless importer matches lines, arcs, circles, and one closed polyline. The match is absolute 1e-6 mm on coordinates, radii, and arc endpoints, and arc angles within `max(1e-9 rad, 1e-9 mm / r)`, for coordinates up to 1e4 mm. The written calls use `repr()`. A drawing exported with `backend='dxf2013'` opens, audits clean, and satisfies the `DIMENSION`, `HATCH`, and layer checks. Importing that drawing takes the mapped curves only. Each `DIMENSION`, `HATCH`, `TEXT`, and `INSERT` is `skipped[(dxftype, '')]`. An R12 drawing import without a caller unit raises `DxfUnitsRequired`. The app round trip is check 22: a fresh runner executes the buffer the span replace wrote. The import tests are measured on ezdxf 1.4.4. `setup.py` pins `ezdxf>=1.1,<2`. Phase 2 checks `virtual_entities` and `bulge_to_arc` at 1.1 against the 1.4.4 results; if they differ, the floor becomes `ezdxf>=1.4.4,<2` before those tests land.
    **Test:** `tests/test_dxf_sketch_import.py` asserts the absolute tolerances and that `write_sketch_dxf` set `$INSUNITS` 4.

22. **The file is the model (UI review 5326128024; Lead ruling on size).** The `.kenforma` source is the model. Entities added only on a live sketch object disappear on the next Run, and Save does not contain them. Import writes `sk.line`, `sk.arc`, `sk.circle`, `sk.polyline`, and `sk.ellipse` calls into the target sketch function, in the file's length units, as one undoable edit. The edit is `KenformaEditor.replace_spans(edits, *, label, source_undo=None)` on `kenforma/ui/editor.py` (U6 #2635). The class is `KenformaEditor`. The import does not call `KenformaEditor.setText`. `setText` clears the undo stack and the modified flag. Floats in the written calls use `repr()`. The fresh runner compares with check 16's tolerances: absolute 1e-6 mm on coordinates, radii, and arc endpoints, and arc angles within `max(1e-9 rad, 1e-9 mm / r)`. The calls are inserted immediately before that sketch function's final `return`, at the function body's indentation. A trailing comment that already sits above that `return` stays above the new calls. The rest of the buffer stays byte-identical. One Ctrl+Z restores the previous buffer byte for byte. After `replace_spans` the document runs once. When Auto is off, the import calls `_run_now()`. When Auto is on, it does not call `_run_now()`; the Auto timer from the edit runs once. The import dialog is not a viewport-picking dialog. The shared pick session for Hole Wizard, Fillet, and Shell belongs to those units. U12's only source write is this span replace.

`DXF_IMPORT_ENTITY_LIMIT` is 400 sketch calls, counted after bulge expansion, after degenerate drops, and after skips. The count is not the raw DXF entity count. An open polyline with zero bulges counts one `sk.line` per segment. A closed polyline with zero bulges counts as one `sk.polyline`. A bulge segment counts as one `sk.line` or one `sk.arc`. A full ellipse counts as one `sk.ellipse`. Skipped entities are not in the count. When the call count is above 400, the import refuses. It writes nothing, returns no partial call list, pushes no undo step, and does not keep the first 400. The sentence, tested literally, is `This DXF would add {count} sketch entities. The limit is 400.` Referencing the file by path is not this PR. It is the later-table row in `docs/backlog.md`.

**Test:** `tests/test_ui_dxf_import_source.py`. A small two-layer DXF imports into a sketch. A fresh runner executes that buffer and finds the entities. Ctrl+Z restores the pre-import buffer byte for byte. A sketch function that ends with a comment and then `return` receives the calls at the body indent, with the comment still above them and the `return` still last. A fixture of 401 calls leaves the buffer byte-identical, adds no undo step, and shows `This DXF would add 401 sketch entities. The limit is 400.` byte for byte. The same sentence is asserted in `tests/test_dxf_sketch_import.py`. With Auto off, the import calls `_run_now()` once. With Auto on, it does not. The import call site uses `KenformaEditor.replace_spans(edits, *, label, source_undo=None)`.

### DWG via an external converter (phase 2 of this PR)

23. **Subprocess only.** DWG import and export run an optional converter the user installed. Kenforma writes the R2013 DXF, runs the converter, and reads the output back. Export of a drawing to DWG is that DXF followed by the converter. Import of a vendor DWG is the converter to DXF, then the sketch import above. No linking, no FFI, no Python bindings, no DWG bytes parsed in-process.
    The default backend is the GNU LibreDWG CLI (`dxf2dwg` for export, `dwg2dxf` for import). The second backend is the ODA File Converter executable. Detection is `PATH`, then a user path setting that names the executable. The feature label, in the menu and in the docs, is `DWG import/export (via external converter)`.
    LibreDWG is invoked as `dxf2dwg -y -o <out> <in>` (and the same shape for `dwg2dxf`). The ODA File Converter uses the documented order `<in_dir> <out_dir> <out_version> <out_type> <recurse> <audit> [filter]` with version token `ACAD2013`. Both calls have a subprocess timeout. Neither tool is installed here; the argv lists are checked against the tools' documented usage and remain unverified against a live binary.
    **Test:** with LibreDWG on `PATH`, a line round-trips DXF → DWG → DXF and the line's endpoints match within 1e-4 mm. The test skips when the CLI is absent. CI may install the distro LibreDWG package for that test. Unit tests assert the built argv lists with no real binaries. ODA is not installed and not invoked in CI.

> *superseded: LibreDWG-only (Andrew 9/30)*

24. **No converter.** The dialog says neither LibreDWG nor the ODA File Converter was found, and it offers to write the DXF instead. It does not download either tool.
    **Test:** with both executables absent and the user path empty, the message names both tools and the DXF offer, and no `.dwg` file is written.

25. **Licence text the user sees.** Docs and the DWG dialog say that ODA's free terms bar commercial use for non-members, and that the user is responsible for their own converter licence. Docs link to the LibreDWG download page (`https://www.gnu.org/software/libredwg/`) and the ODA File Converter download page (`https://www.opendesign.com/guestfiles/oda_file_converter`). Neither binary is in the wheel, the sdist, an installer, or a Docker image, and nothing auto-downloads them.
    **Test:** the dialog string contains the commercial-use sentence. A packaging test asserts the tree contains no LibreDWG or ODA binary.

> *superseded: LibreDWG-only (Andrew 9/30)*

26. **KF1DWG rename.** The first-slice wrapper keeps its behaviour: magic `KF1DWG\n`, version byte, CRC, the R12 payload, the circle radius on the bracket hole, and the refusal classes (`DWGFormatError`, `DWGRoundTripRefused`). The file suffix becomes `.kf1dwg`. The backend key becomes `kf1dwg`. The verb, the example, and the docs stop calling that file DWG and stop using the `.dwg` suffix. The strings `TrustedDWG`, `RealDWG`, and `Autodesk` do not appear on this path. `backend='dwg'` raises a clear error. The message names `kf1dwg` and the external converter, and no file is written. An existing `.dwg` file whose magic is `KF1DWG\n` still opens through the renamed reader. The magic check decides. A vendor file without that magic does not open as KF1DWG.
    **Test:** the existing behavioural assertions in `tests/test_drawing_backend_dwg.py` pass against `.kf1dwg` / `backend='kf1dwg'`. A scan of the new user-facing strings finds none of those three names and does not label the wrapper DWG. `backend='dwg'` raises, and the message contains `kf1dwg` and `external converter`. A `.dwg` file with magic `KF1DWG\n` still reads.

27. **Not approved.** Linking LibreDWG, linking libdxfrw, the ODA SDK, and RealDWG are out. Phase 2 does not add them.

28. **What `shipped` means.** The cell starts with `shipped` when checks 1–28 pass, including the missing-converter message, the KF1DWG rename, and the source write in check 22. The converter path is in this PR's phase 2. Shipping the DXF checks alone leaves the cell `Partial`.

## Implementation plan (after Drawings re-review, after #2591, and after #2635 for the import write)

| Piece | Files | Seat |
|---|---|---|
| R2013 backend, `'dxf2013'` in `_BACKENDS` | `kenforma/drawing/backend/dxf_r2013.py`, `backend/__init__.py` | Drawings |
| `DIMENSION` + `render()`, dimstyle, text override, `DIMLFAC` | `kenforma/drawing/annotation/_dxf2013_helpers.py` | Drawings |
| Lineweights, `$LWDISPLAY`, `$INSUNITS`, `$MEASUREMENT` | same backend | Drawings |
| Lineweights and `CENTER` from `CENTRELINE_RULES` at runtime; PHANTOM still ISO 128-2:2022 05.1 / ASME Y14.2 | `kenforma/drawing/backend/_styles.py`, `layout/lead_rulings.py` | Drawings |
| `Centerline` / centre marks on `CENTER`; cutting plane via `cutting_plane_style_for` on `CUTTING-PLANE` | R2013 backend, calling #2606 | Drawings |
| User-defined hatch with hole paths | R2013 backend | Drawings |
| Symbol geometry for ⌴ ⌵ ↧; style font name from `_FONT_NAME` | R2013 backend, `_pdf_helpers` | Drawings |
| Verb "Export DXF (R2013)", after #2591 | `kenforma/drawing/commands.py` `_VERBS` | Drawings |
| Sketch import: bulges, OCS to WCS, `$INSUNITS` table, `skipped` Counter, modelspace only, `write_sketch_dxf` (`$INSUNITS` 4), `DXF_IMPORT_ENTITY_LIMIT` | `kenforma/export/dxf_import.py` | OCC |
| Pin `ezdxf>=1.1,<2` | `setup.py` | OCC |
| Write the `sk.*` calls with `KenformaEditor.replace_spans(edits, *, label, source_undo=None)`, immediately before the sketch function's final `return`. Call `_run_now()` only when Auto is off. Never `setText`. | Call site in `kenforma/ui/mainwindow.py`. The method is on `kenforma/ui/editor.py` (U6 #2635). U12 does not add a second write path. | UI. Waits on #2635. |
| Converter subprocess, path setting, missing-converter dialog, licence sentence | `kenforma/export/dwg_converter.py`, `kenforma/ui/mainwindow.py` | OCC + UI |
| KF1DWG suffix `.kf1dwg`, backend key `kf1dwg`, labels | `kenforma/drawing/dwg.py`, `backend/dwg.py`, `examples/dwg_first_slice.py`, tests | Drawings |
| Menus, sketch context, palette rows `import_dxf`, `export_dxf_r2013`, converter entry labelled `DWG import/export (via external converter)` | `mainwindow.py`, `feature_tree.py`, `primary_chrome.py` | UI |
| Tests named on each check | `tests/test_drawing_dxf_r2013.py`, `tests/test_drawing_dxf_linetype_standards.py`, `tests/test_drawing_dxf_r12_bytes.py`, `tests/test_dxf_sketch_import.py`, `tests/test_ui_dxf_import_menu.py`, `tests/test_ui_dxf_import_source.py`, `tests/test_dwg_external_converter.py` | with those seats |

`kenforma/sketch/` stays unchanged. No schema version bump.

**Shared registry touched (planned):** `PALETTE_COMMANDS`; drawing `_VERBS` (after #2591); `_BACKENDS` (`dxf2013` added, `dwg` renamed to `kf1dwg`); `setup.py` pin `ezdxf>=1.1,<2`. `TARGETED_SUBSET` unchanged unless a new test reads outside the allowlist. No hash or schema version. `docs/backlog.md` later table records the path-reference item in this spec commit.

**Hardware quick run:** pending. Phase 2 touches `kenforma/ui/`.

**CI:** there are no hosted jobs. The phase 2 final push may omit `[skip ci]`. Do not wait on runs. Report box proofs. The LibreDWG round-trip is a box proof when the distro package is installed, and the test skips when it is absent. ODA stays out of CI.

**User-visible change (planned):** File → Import → DXF…, Import DXF… on a sketch, Export → Export DXF (R2013)…, and `DWG import/export (via external converter)`. Above 400 sketch calls the import refuses with `This DXF would add {count} sketch entities. The limit is 400.` The R12 export stays. The first-slice wrapper is labelled KF1DWG and uses `.kf1dwg`. `backend='dwg'` names `kf1dwg` and the external converter.

## Foundation licence ruling

This replaces the candidate table. Licence questions go to the Foundation. Decision 2 was locked DIY on 2026-09-20.

- **ezdxf (MIT)** is approved. It is already in `install_requires` as `ezdxf>=1.1`. Phase 2 pins `ezdxf>=1.1,<2`. OCC measured 1.4.4. The R2013 audit uses it.
- **DWG** goes through an optional user-installed external converter, run as a subprocess: write DXF, run the converter, read the output back. No linking, no FFI, no bindings. Backends: GNU LibreDWG CLI (default) and ODA File Converter (second), on `PATH` or a user path setting.
- Never bundle either tool in the wheel, the sdist, installers, or Docker. Never auto-download. Docs link to their download pages.
- Docs and UI say that ODA's free terms bar commercial use for non-members, and that users are responsible for their own converter licence.
- CI may install distro LibreDWG for a round-trip test. ODA stays out of CI.

> *superseded: LibreDWG-only (Andrew 9/30)*
- No converter: a clear message, and offer DXF.
- **Not approved:** linking LibreDWG, linking libdxfrw, the ODA SDK, RealDWG.
- **KF1DWG** must not use the `.dwg` extension or be labelled DWG. The rename is check 26. No TrustedDWG, RealDWG, or Autodesk claims. The feature label is `DWG import/export (via external converter)`.
