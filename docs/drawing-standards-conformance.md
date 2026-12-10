# Drawing standards conformance

What this repository claims about ASME Y14.1, Y14.5-2018, Y14.2 and
Y14.100, and what it does not. The ASME texts are paywalled. A clause
or figure number below is cited only when it is a **section or figure
title** in a public table of contents, or a citation this repository
already carried. Everything else is marked **per common practice; not
verified against the standard text**.

Public table of contents used for Y14.1 section titles:
[ASME Y14.1-2020 table of contents](https://www.asme.org/getmedia/02bb25fa-760c-43db-8438-9859a1a69c85/y14-1-table-of-contents.pdf)
(decimal-inch). That PDF lists titles only. It is not the standard.

The checker is `tests/test_drawing_conformance.py`. It runs on every
`.kendraw` under `drawings/` and `examples/` with the ordinary pytest
suite (`pytest -m "not occ and not gpu and not display and not latex"`).
`coffee_mug` is not allowlisted. The other shipped sheets' collision
counts live in `tests/fixtures/sheet_collision_baseline.json` and may
only go down. [Issue #2619](https://github.com/Kenforma-foundation/kenforma/issues/2619)
(Drawings, HIGH) drives those counts to 0, including ellipsized titles.
`tests/test_drawing_sheet_collisions.py` is that ratchet. It includes
the border, zones, revision block, tolerance block, notes, sign-off
and title block, and, when pythonocc is present, extension and
dimension lines against section hatch.

## Claimed

| Rule | Source | Code | Test |
| --- | --- | --- | --- |
| Decimal-inch sheet sizes A–E (and A4–A0) | Y14.1-2020 TOC §4 “Drawing Sheet Sizes”, Fig. 4-1 “Flat Sheet Size Formats, A Through F Sizes”. The millimetre values are `n × 25.4`. | `kenforma/drawing/sheet.py` `Sheet.A`–`Sheet.E` | `tests/test_drawing_conformance.py::test_zone_counts_follow_the_inch_edge` (sizes); existing sheet-size tests |
| Format is data: border, zone counts, block flags, column widths, note height, tolerance table | Per common practice; a company sheet format is a file, not code. Not a Y14 clause. | `kenforma/drawing/layout/sheet_format.py` `SheetFormat`; `Sheet.sheet_format` | `test_a_custom_template_replaces_the_default` |
| Border inset 0.50 in, zone pitch 4.25 in or 5.50 in when the edge divides evenly. Letters up the sides from A at the bottom, numbers left to right from 1. | **Per common practice; not verified against the standard text.** Taken from a public transcription of a Y14.1 zone table, not from the purchased body. Y14.1-2020 TOC §5 is titled “Formats” and does not give the pitches. | `DEFAULT_MARGIN_MM`, `zone_grid` | `test_zone_counts_follow_the_inch_edge` |
| Centring marks at the mid-point of each edge, crossing the border | **Per common practice; not verified against the standard text.** | `sheet_format_geometry` when `draw_centering_marks` | collision gate (the marks are ink); `test_every_sheet_meets_the_measurable_rules` |
| Revision history block, upper right, columns REV / DESCRIPTION / DATE / BY. One empty row when the drawing has no history. The heading is BY so the word APPROVED appears once, on the signature row. | Y14.1-2020 TOC §7 “Revision History Block”, Fig. 7-1. Column names and the empty row are **per common practice; not verified against the figure**. The BY heading is **Lead ruling 2026-09-26** (each fact once). | `revision_block_for`, `kenforma/drawing/annotation/revision_block.py` | `test_every_sheet_meets_the_measurable_rules` (headers present) |
| General tolerance block | **Lead ruling 2026-09-26.** Metric sheets cite ISO 2768-m and the linear unit, once. Inch sheets say “UNLESS OTHERWISE SPECIFIED” and leave the tolerance fields blank; `check()` records that as info. A note on the format or the metadata replaces the block. Zone letters skip I and O, then AA, BB, …. One full section through a revolve axis has no cutting-plane line and no caption. | `_tolerance_lines`, `zone_letters`, `SectionView.caption` | `test_every_sheet_meets_the_measurable_rules`, `tests/test_drawing_quality_rulings.py` |
| Third-angle projection symbol: truncated cone, circles on the right, radii 4.0 and 2.0. First angle moves only the circles to the left. The cone is not mirrored. The figure fills the PROJECTION band and is at least the identifying lettering floor (and the 3 mm caption height). The cell has the symbol and no THIRD ANGLE or FIRST ANGLE words. The symbol is the one the view layout uses: a top view above the front is third angle, a top view below is first angle. `check()` reports a mismatch. | **Lead ruling 2026-09-26.** Proportions are the usual figure, not a trace of a published figure. The layout check is the same ruling, restated when the cell was empty. The floor is the lettering table, not a smaller magic scale. | `_projection_symbol`, `projection_symbol_placement`, `layout_projection`, `projection_symbol_findings` | `test_a_third_angle_layout_draws_the_third_angle_symbol`, `test_a_first_angle_layout_draws_the_first_angle_symbol`, `test_a_symbol_that_disagrees_with_the_layout_is_a_finding`, `test_the_symbol_meets_the_lettering_floor` |
| Standard notes: BREAK SHARP EDGES, MATERIAL from the part, and FINISH only when the field has a name. One edge note. Empty metadata notes print in the NOTES cell, once. A blank signature cell is empty. | **Per common practice; not verified against the standard text.** FINISH, CHECKED and APPROVED read `getattr` because `DrawingMetadata` has no those fields. A missing finish is omitted (`FINISH: —` is not printed). | `notes_for_title_block`, `_finish_name`, signature rows | `test_every_sheet_meets_the_measurable_rules` |
| DRAWN once, in the title block. CHECKED and APPROVED once, in the signature stack. | **Lead ruling 2026-09-26** (each fact once). DRAWN and its date come from `metadata.author` and `metadata.date`. | signature rows in `sheet_format_geometry` | `test_every_sheet_meets_the_measurable_rules` |
| Drawing number repeated in the lower-right margin | Y14.1-2020 TOC §11 “Additional Drawing Number Blocks”, Fig. 11-1 “Margin Drawing Number Block”. The exact corner in that figure was **not verified against the figure**. | `draw_margin_number` | drawing number appears at least twice |
| Note and zone lettering at least 3 mm capital at 1:1 | **project rule, standard citation pending** | `LETTERING_TABLE.zone_mm` (`NOTE_CAPITAL_MM`) | note `data-role` text, capital ≥ 3 mm |
| Dimension lettering 3.0 mm on small sheets, 3.5 mm on B and larger, both ≥ 3 mm | This repository’s 2026-09-09 sheet-size decision. | `DIM_TEXT_HEIGHT`, `DIM_TEXT_HEIGHT_SMALL_SHEET`, `dim_text_height_for` | `test_lettering_and_line_classes` |
| Title-block lettering table: captions are black and 3 mm; values ≥ 2.5 mm on A/B and ≥ 3 mm on C/D/E, and never smaller than the caption; drawing number and title ≥ 5 mm on A/B/C and ≥ 6 mm on D/E. Auto-shrink stops at the floor. | **Lead ruling 2026-09-26** for the 3 mm caption. The identifying floors are a project rule, standard citation pending. | `CAPTION_HEIGHT_MM`, `LETTERING_TABLE` | `tests/test_drawing_quality_rulings.py`; `tests/test_drawing_lead_rulings.py` |
| Title-block padding: values ≥ 1.0 mm from every rule; labels ≥ 0.75 mm from the top and left rules; ≥ 0.5 mm from label to value. A value that cannot fit at the floor clips with a visible ellipsis. `check()` records it and `export()` warns. `release()` does not refuse. | **project rule, standard citation pending** | `TITLE_BLOCK_PADDING` | rendered `coffee_mug` padding test; clip-warning test |
| Revolved axis: chain line (long and short dashes) in side and section views; centre marks on end-on circles. Both extend 3 mm past the outline in sheet mm. Centre-mark gap 1.5 mm. | **project rule, standard citation pending** | `CENTRELINE_RULES` | overshoot test at two view scales |
| Two line weights only. Visible and outline 0.6 mm. Thin (centre, dimension, extension, hatch, hidden, tangent) 0.3 mm. | **Lead ruling 2026-09-26** for the tangent weight. The two weights are a project rule, standard citation pending. | `CENTRELINE_RULES.visible_width_mm`, `CENTRELINE_RULES.thin_width_mm`, `LINE_WIDTH_VISIBLE_SMOOTH` | `test_exactly_two_and_tangent_edges_are_thin` |
| `SHEET n OF m` is capitals, at least 3 mm | Existing 2026-09-24 sheet-field decision in this package. `docs/phase-d6-assembly-drawing-design.md` §4 is balloons and the BOM; it does not state a lettering floor. | `SHEET_FIELD_CAPITAL_MM` | `test_sheet_letters_at_three_millimetre_capitals` |
| Dimension margins in sheet millimetres, after the scale is chosen: first line 10 mm from the object, 6 mm between stacked lines, extension gap 1.5 mm, extension overshoot 3 mm, text clearance 1.5 mm, tolerance 0.1 mm. Arrowhead length 3 mm, half-width 0.8 mm. | **Lead ruling 2026-09-26** for the margins. The ~30° included angle is `atan(0.8/3)` as already commented in `_styles.py`. | `DIMENSION_MARGINS` | `test_the_margins_are_the_ruling` |
| No text on a rule and no text on text, including the new blocks. Extension and dimension lines do not cross section hatch. | **Per common practice; not verified against the standard text.** `coffee_mug` is at 0. The other shipped sheets are a shrink-only baseline under issue #2619. | collision gate in `tests/test_drawing_sheet_collisions.py` | that test |
| Auto-scale uses the ISO 5455 preferred list, reductions and 1:1 only. Inch sheets may also use 1:4 and 1:8. The title block prints that ratio, and a drawn span equals the model size times it. | **Lead ruling 2026-09-26.** | `scale_choices`, `scale_string_for_ratio` | `test_auto_scale_uses_the_preferred_list`, `test_an_unlisted_ratio_keeps_its_own_label`, `test_a_known_span_draws_at_the_scale_cell` |
| One full section through a revolve axis has no cutting-plane line and no caption. Any other section draws the line on the parent view, through the projected plane and 3 mm past the outline, with arrows in the viewing direction and letters that match the caption. Metric sheets use ISO 128: thin 0.3 long-dash-dot, thickened to 0.6 at each end. Inch sheets use ASME Y14.2: thick 0.6 phantom (long-short-short) for the whole line. The line and a lettered caption appear together or not at all. A parent that is not on the sheet is a `check()` error, not a floating line. | **Lead ruling 2026-09-26.** | `SectionView.caption`, `cutting_plane_geometry`, `cutting_plane_style_for`, `section_caption_findings` | `test_axis_detection_omits_a_single_full_section`, `test_an_offset_section_brings_back_the_line_and_the_caption`, `test_a_metric_sheet_draws_the_iso_128_chain`, `test_an_inch_sheet_draws_the_asme_y14_2_chain`, `test_a_mismatch_is_a_finding` |
| PDF page is the sheet in points, `mm × 72/25.4`, with no fit-to-page scale. B is 17×72 by 11×72 pt. | Not a Y14 clause. It is what makes a 3 mm capital 3 mm on paper at 100% print. | `PDFBackend.begin_drawing` `MM_TO_PT` | `test_b_sheet_pdf_mediabox_is_exactly_11_by_17` |

Y14.5 placement rules this repository already cites inside the
dimension code (uniform spacing, decimal places, arrow form) are that
code’s existing reading. This change does not re-verify them against
the purchased Y14.5-2018 text, and the checker does not measure
projected dimension geometry: this CI tier has no pythonocc, so views
and dimensions are not on the SVG the checker reads. The lettering
height those emitters request is what the checker locks.

## Not yet

| Gap | Why it is not claimed |
| --- | --- |
| Y14.1-2020 TOC §8 “Revision Status of Sheets Block” | No block. |
| Y14.1-2020 TOC §9 “Associated Lists” and §10 “Additional Data Blocks” | Not drawn. The parts list is a separate annotation, not a format block. |
| Fig. 5-5 “Microfilm Arrowheads”, Fig. 5-6 “Microfilm Identification Block” | Not drawn. |
| Fig. 5-2 title block for D, E, F (a different block than A–C) | One 180 mm block is used on every size, including D. |
| Zone masks through the title block, binding margin, protective margin | Not drawn. On A portrait the sheet centre falls inside the title block; the bottom centring mark crosses that frame. No shipped sheet is size A. |
| Revision-table ZONE column | SolidWorks’ standard revision block has one. Ours does not. |
| CHECKED / APPROVED as real metadata | `DrawingMetadata` was not given those fields. A blank signature cell is empty until a drawing sets `checked` / `approved` by attribute. |
| “INTERPRET PER ASME Y14.5” note | Not printed. |
| Angle-symbol and projection-symbol proportions certified against a figure | The cone is drawn, not traced. |
| Full Y14.5 placement audit of projected geometry | The no-OCC tier does not project views. With pythonocc, the collision gate checks extension and dimension lines against hatch and visible geometry, and text against ink. Sheets other than `coffee_mug` are baselined under issue #2619 rather than cleaned here. |
| Y14.100 release, custody and revision-practice requirements beyond this repository’s existing `release()` path | Not extended here. |
| Company logo, application block | Not drawn. |
| First-angle view arrangement | The symbol moves the circles. View placement stays third-angle unless the sheet says otherwise. The revolved default is third-angle. |
| Title text that still ellipsizes | A title that cannot fit at the identifying floor (5 mm on A/B/C, 6 mm on D/E) is clipped with a visible ellipsis. Real DejaVu bold at that floor does not fit Bracket, the hole plate, the gusset or the starfighter wing in the 85 mm title cell. The field is non-empty; it is not the full string. `check()` and `export()` report the clip. Issue #2619 drives those titles, and the other sheets' collision counts, to 0. |

## SolidWorks default B sheet

No SolidWorks screenshot is included. A redraw would not be their
template, and a shipped template file is not redistributable here.
Element by element, against public SolidWorks documentation:

| Element | SolidWorks default, from public docs | This sheet |
| --- | --- | --- |
| Border | The sheet format file holds the border and title block ([SolidPractices, Getting Started With SOLIDWORKS](https://3dswym.3dexperience.3ds.com/wiki/solidworks-news-info/getting-started-with-solidworks-solidpractices_hpRskhCwS7KFwn3fPD05hw)). Automatic Border edits margins, border line width and zones ([Automatic Border PropertyManager](https://my.solidworks.com/reader/onlinehelp/2021%252Fenglish%252Fswconnected%252Fswdotworks%252Fr_automatic_border.htm/automatic-border-propertymanager), [GoEngineer](https://www.goengineer.com/blog/solidworks-drawings-automatic-border-tool)). Margins are whatever the format was saved with. | One rectangle, 0.50 in inset, 0.6 mm stroke. That inset is the secondary ASME table, not a measured SolidWorks default. The stroke is the project visible weight. |
| Zones | Column and row labels, zone dividers, and a centre zone divider with an inner and outer length (same Automatic Border pages). Distribution is “50 mm from center” or even rows and columns. | Letters on the vertical edges, numbers on the horizontal, from the 4.25 / 5.50 in pitch table. Centring marks are short ticks at each edge mid-point. Not the same control as SolidWorks’ centre zone divider. |
| Title block fields | Predefined notes linked to custom properties (SDC sample, *Engineering Design with SOLIDWORKS*, B ANSI landscape). Typical fields include name, number, revision, scale, sheet, projection, material, drawn / checked / approved. | CUSTOMER, CAGE CODE, DRAWING NO., REV, TITLE, SCALE, PROJECTION, DRAWN, DATE, SHEET SIZE, NOTES. Checked and approved are a separate three-row block and are empty unless the drawing carries the attributes. |
| Revision block | The installed template `standard revision block.sldrevtbt` creates ZONE, REV., DESCRIPTION, DATE and APPROVED ([Revision Table PropertyManager](https://help.solidworks.com/2018/english/SolidWorks/sldworks/hidd_dve_revision_table_properties.htm)). | REV, DESCRIPTION, DATE, BY, upper right, inside the border. No ZONE column. APPROVED is the signature row. |
| Tolerance block | SDC: the tolerance block sits in the title block; a specific tolerance overrides it. | A block beside the sign-off rows. Metric sheets cite GENERAL TOLERANCES ISO 2768-m and the linear unit, once. |
| Projection symbol | Sheet Properties “Third Angle” on a B (ANSI) landscape sheet (SDC). The symbol itself is inserted from the symbol library. | Truncated-cone polygons in the PROJECTION cell. Third angle puts the circles on the right. No words beside the symbol. |
| Notes | SDC sample notes start “UNLESS OTHERWISE SPECIFIED”, then interpretation, units, material, and break-edges. | BREAK SHARP EDGES, MATERIAL from `part.material`, and FINISH only when the field has a name, in the NOTES cell when the author left notes empty. The unit is in the tolerance block, not repeated in the notes. |
