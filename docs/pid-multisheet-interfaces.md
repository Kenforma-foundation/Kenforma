<!-- SPDX-License-Identifier: Apache-2.0 -->
# P&ID drawing sets: frozen interfaces

Status: PROPOSED (branch `pid-multisheet`). This page fixes the names, types
and file contracts that four parallel tickets code against. A change to
anything marked frozen needs the Lead's approval before it lands. Bodies may
change freely.

The ownership map is `docs/pid-multisheet-ownership.yaml`. Every path has
exactly one owner (KP-1..KP-4), and
`tests/test_pid_multisheet_example.py` checks that.

## Licences

The split follows `GOVERNANCE.md` (Andrew, 2026-11-30):

| Part | Licence | Paths |
| --- | --- | --- |
| Drawing-set format and example | Apache-2.0 | `kenforma/pid/drawing_set.py`, `kenforma/pid/sheetset.py`, `examples/pid/utility_skid/`, this page |
| Drawing-set engine | AGPL-3.0 | `kenforma/pid/emit/`, `kenforma/pid/layoutopt/`, `kenforma/pid/build_set.py` |

New files carry one `SPDX-License-Identifier` line that matches this table.
Existing `kenforma/pid` files are not relabelled.

## Pipeline

```text
source/*.yaml --load_drawing_set--> DrawingSet
  --emit_source--> SourceDrawing (whole system, unsplit)
  --partition--> PartitionResult (tag -> sheet, flags)
  --emit_sheet x N, emit_overview--> sheet SVGs (generated/sheets/)
  --labels.place--> sheet SVGs (labels moved)
  --lrules.run + gates.run_gates--> layout report
  --completeness--> completeness report
  --write_set_pdf + Lists/BOM/C&E--> drawing_set.pdf, MD5SUMS
```

`build_set.build_set(pass_dir)` runs it (`python -m kenforma.pid build-set <pass dir>`). The overview is drawn from the partition's assignment, the same map the detail sheets use. The PDF `/Title` is the project title, never the file name.

Every stage is deterministic. That means no wall clock in outputs, fixed seeds, sorted iteration, and byte-identical reruns.

## Source format additions (Apache-2.0, KP-1)

All additions are optional. A pass without them loads and builds as before,
and `kenforma.pid.model` is unchanged.

| File | Addition |
| --- | --- |
| `project.yaml` | `drawing_set: true`, `sheets_file: sheets.yaml` |
| `tags.yaml` | `sheet` is a pin: a process sheet id, or `auto` for the partitioner. Optional `area` is a locality hint. New `type` values: `filter`, `mixer`, `receiver`, `cooler`, `actuated_valve`, `pressure_regulator`, `level_transmitter`, `level_switch`, `pressure_switch`, `differential_pressure_transmitter`, `flow_controller`. |
| `connections.yaml` | Optional `id` (default `C-%04d` by file order) and `class` ∈ `process, tap, direct, signal, relief_inlet, vent, utility` (derived when absent). |
| `sheets.yaml` | Sheet set: paper, orientation, `min_pt`, `overview_min_pt`, `numbering`, `title_block`, `sheets[{id, role: process/overview/lists, size, title, emit, scale}]`, `partition{weights, capacity, pins, groups, seed}`. The overview is listed last. |
| `flags.yaml` | Optional pinned flag letters `[{line, letter}]`. A letter, once issued, is never reused. |
| `generated/offsheet_flags.yaml` | Written by the partitioner: `flags[{letter, line, phrase, edges: 'C-0001; C-0002', a: {sheet}, b: {sheet}}]`. |

The model has no junction tags. Tees are port fan-out: when one `(tag, port)`
is an endpoint of several connections on the same line, that is a header
branch, and the emitter draws a junction dot there. Battery-limit terminals
(`type: off_sheet`, prefix `BL` in the example) leave the drawing set.
Off-sheet flags between sheets are generated, never written in the source.

### Frozen Python types

`kenforma.pid.sheetset`:
- `Box(x, y, w, h)`: page pt, y down; `x1`, `y1`, `bounds()`.
- `SheetSpec(id, role, size, title, emit, scale)`.
- `TitleBlock(company, project, drawn_by, checked_by, approved_by, date, revision)`: all `'TBD'` by default.
- `PartitionConfig(weights, capacity, pins, groups, seed)`.
- `SheetSet(paper, paper_in, orientation, min_pt, overview_min_pt, numbering, title_block, sheets, partition)`. Members: `paper_pt`, `spec(id)`, `ids()` (process sheets), `overview_ids()`, `all_ids()`, `count()`, `number(id)`, `title(id)`, `label(id)` → `'SHEET 2 OF 4'`.
- `load(path) -> SheetSet`.

`kenforma.pid.drawing_set`:
- `Flag(letter, line, phrase, edges, a, b)`, with `to_dict()` / `from_dict()` in the `offsheet_flags.yaml` row shape.
- `ConnectionInfo(index, id, cls)`.
- `TagInfo(tag, pin, area)`: `pin is None` means auto.
- `DrawingSet(project, sheets, connections, tags, flag_pins, source_dir)`, with `connection_id(i)` and `pinned()`.
- `load_drawing_set(pass_dir) -> DrawingSet`, `load_offsheet_flags(path)`, `write_offsheet_flags(path, flags)`, `derive_class(project, i)`.
- Constants: `AUTO`, `CONNECTION_CLASSES`, `NEW_*_TYPES`, `FLAG_LETTERS` (A–Z without I and O).

`kenforma.pid.layoutopt.context` (AGPL, KP-1):
- `Context(gen_dir, stem, edges, retired_edges, retired_tags, rows, by_letter, assignment, process_sheets, overview_sheets, text_sheets, register_tags, equipment_tags, page, frame, title_block, keepouts, ref_gen)`.
- Members: `sheet_of_tag(tag)`, `sheet_svg(id)` → `gen_dir/sheets/{stem}_sheet{id}.svg`, `is_process(id)`, `Context.build(ds, assignment, flags, gen_dir, stem)`.
- Edge dict keys are `EDGE_KEYS`; flag row keys are `FLAG_ROW_KEYS`.
- ANSI D geometry: `PAGE_D` 2448×1584, `FRAME_D` (36 pt margin), `TITLE_BLOCK_D` 576×144 at the frame's bottom right.
- `Context.build` semantics (bodies, not frozen):
  - Retired tags are the `retired_tags.yaml` entries plus any register tag whose status is not live. A connection touching a retired tag (or whose line number is one) goes to `retired_edges` with `sheet` and `flag` empty.
  - Terminals (`off_sheet`, `atmosphere`) may be left out of `assignment`; they then take their source pin. `Context.assignment` is the completed map.
  - A live connection's `sheet` is the shared sheet, or `'a>b'` (from-tag sheet > to-tag sheet) when cut. `flag` is the letter of the flag listing that connection id, else the flag on the same line joining the same two sheets, else `''`.
  - `rows` are sorted by `FLAG_LETTERS` order. For other paper sizes `page`/`frame`/`title_block` keep the 36 pt margin and the 576×144 block at the frame's bottom right.
  - `ValueError` lists every problem at once: an unassigned live non-terminal tag, an assigned tag that is not live, a value that is not a process sheet, or a value that contradicts a pin.
- `load_offsheet_flags` returns `[]` for a missing file; it and `write_offsheet_flags` raise `PidError` on a repeated letter.
- DEXPI (`kenforma.pid.dexpi.NEW_TYPE_CLASSES`): new equipment types map to Equipment subclasses, `actuated_valve`/`pressure_regulator` to operated valves, and the new instruments to `ProcessInstrumentationFunction`. Existing mappings are unchanged.

## Emitter (AGPL, KP-2): `kenforma.pid.emit`

```python
emit_source(ds: DrawingSet, style: EmitStyle | None = None) -> SourceDrawing
emit_sheet(ds, sheet_id: str, assignment: dict[str, str], flags: list[Flag], source: SourceDrawing) -> str
emit_overview(ds, sheet_id: str, source: SourceDrawing, flags: list[Flag], assignment: dict[str, str] | None = None) -> str
write_set_pdf(svgs: list[tuple[str, str]], path: Path, title: str | None = None) -> None
sheet_filename(stem: str, sheet_id: str) -> str          # f'{stem}_sheet{sheet_id}.svg'
```

- `SourceDrawing(svg, width, height, positions, footprints, routes, style)`. `positions` maps tag → centre (pt), `footprints` maps tag → `Box`, and `routes` maps connection id → polyline.
- `EmitStyle` holds the font family (bundled DejaVu Sans), text sizes, stroke widths, hop radius, junction radius, minimum straight run and grid.

### SVG contract (frozen; constants in `kenforma.pid.emit.p0`)

- **Root:** `viewBox="0 0 W H"` from `SheetSet.paper_pt`. 1 unit = 1 pt on detail sheets, y down.
- **Views:** each detail sheet has one process view `<g data-view="<sheet id>" clip-path=...>`. The overview puts the scaled source in one view group.
- **`data-role`:** every drawn element carries one of `p0.ROLES`.
- **Pipes, impulse lines and signals** carry `data-line` (line number) and `data-edge` (connection id), plus `data-kind` (connection class).
- **Symbol parts** carry `data-tag` and `data-kind` (model type). Large outlines use role `box`.
- **Text:**
  - Tag texts carry `data-role="tag" data-tag="<tag>"`.
  - Labels and tag-parts carry `data-owner` (a tag or line number).
  - Leaders carry `data-owner` and `data-target`.
- **Flags:** the flag polygon carries `data-flag`, `data-end` (a/b), `data-mate` (the other sheet), `data-flag-role` (src/dst) and `data-line`/`data-edge`. The letter and captions carry `data-flag`.
- **Hops and junctions:** crossings get `hop` arcs; tees get `junction` dots with `data-tag` unset.
- **Text size:** never converted to paths. At least `max(SheetSet.min_pt, p0.DETAIL_MIN_PT)` on detail sheets, and at least `overview_min_pt` on the overview.
- **Placement rules:** the title block is a group with role `title-block` inside `Context.title_block`. Nothing else is drawn in the keep-outs.
- **Drawing conventions:** manual valves sit on horizontal runs; a straight run of at least `EmitStyle.min_straight` follows each bend before a symbol; every relief or vent outlet ends at a vent symbol.

## Partition (AGPL, KP-4): `kenforma.pid.layoutopt.partition`

```python
partition(ds: DrawingSet, source: SourceDrawing) -> PartitionResult
graph_from_drawing_set(ds, source) -> partopt graph
PartitionResult(assignment: dict[str, str], flags: list[Flag], stats: dict)
```

- Every live tag is assigned to a process sheet, and pins are honoured.
- Flag letters come from `ds.flag_pins` first. Lines without a pinned letter, ordered by lowest connection id, get the next free `FLAG_LETTERS` entry.
- Results are deterministic (`PartitionConfig.seed`).

## Labels (AGPL, KP-4): `kenforma.pid.layoutopt.labels`

```python
place(svg: str, sheet_id: str, ctx: Context, out_dir: Path | None = None) -> str
Placement(sheet, owner, text, dx, dy, leader, cost)
```

- Only label text, its own leaders and halo copies move.
- The element count is unchanged, and `gates.c17_count` never rises.
- `kenforma.pid.layoutopt.svgedit.index/apply` edit start tags by `(element name, nth)`.

## Checks (AGPL, KP-3)

```python
layoutopt.scene.Scene(svg_text, sheet='', measure=None)
layoutopt.lrules.run(ctx, sheets=None, rules=RULES) -> list[Hit]
layoutopt.lrules.Hit(rule, sheet, kind, bbox, label, dist=None, why='', other='')   # .key
layoutopt.gates.c17_count(svg, sheet_id='') -> tuple[int | None, dict]
layoutopt.gates.c24_inspect(svg, sheet_id='') -> list[dict]
layoutopt.gates.run_gates(svg_path, sheet_id, ctx) -> GateResult(sheet, c17, c24, rules, hits)  # .clean
layoutopt.completeness.completeness(ds, ctx) -> CompletenessReport(missing, extra, wrong_sheet, lines_missing, flags_unpaired)  # .ok
```

The rules:

| Rule | Checks |
| --- | --- |
| L1 | Text clearance |
| L2 | Flags on their own line, paired across sheets |
| L3 | Line ends terminate |
| L4 | Every cut connection has a flag pair, checked against `ctx.assignment` |
| L5 | No symbol or label straddles a view edge; no orphans |
| L6 | Paint-order visibility |
| L7 | Leaders join their own label to their own symbol |
| L8 | Glyph padding inside symbols |
| L9 | Banned text outside the title block |

C17 is text crossing a line, box or other text. C24 is an item painted over by a later opaque shape.

## Acceptance targets for the example

| Area | Target |
| --- | --- |
| Detail sheets 1–3 | C17 = 0, C24 = 0, L1–L9 = 0 hits, all text ≥ 8 pt |
| Overview | L2–L5 = 0 hits, all text ≥ 4 pt (C17 and L1 report only) |
| Completeness | `ok` |
| Partition | Exactly the four flag pairs A–D in `examples/pid/utility_skid/README.md` |
| Determinism | Two clean builds give identical `MD5SUMS` |
| `examples/pid/demo_loop` | Still builds byte-identical to `main` |
