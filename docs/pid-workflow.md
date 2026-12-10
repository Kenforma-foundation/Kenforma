# P&ID workflow (code-generated, topology-first)

This is often upstream of CAD design, and uses existing tools.

```text
P&ID WORKFLOW (code-generated, topology-first)

GOAL
Produce a P&ID, its tag/line/valve/instrument Lists, and an equipment list/BOM
that are always consistent, traceable, and rebuildable from source.

1. SOURCE OF TRUTH
- Tag register (code/data file): every tag with type, service, size (imperial
  first, SI in parentheses), rating, model/part number, status (PROPOSED/ADOPTED/
  RETIRED), and source citation.
- Connection model: every line and signal as an explicit edge
  (from tag/port -> to tag/port, service, size, rating, line number).
- Interlock definitions: each interlock's inputs (causes) and actions (effects).
- Sheets, Lists, BOM, and the cause-and-effect matrix are GENERATED from these.
  Never hand-edit an output.

2. TAGGING RULES
- Follow one written tag convention (prefix by function, loop number).
- Tags are stable. Retired tags move to a RETIRED TAGS list; their numbers are
  never reused.
- Every tag named in a note must be drawn on the sheet.

3. DATA INTEGRITY
- Never invent numbers or part numbers. Cite a file@checksum, a commit, or a
  vendor page actually opened; otherwise label TBD, ASSUMED, or ENGINEERING
  ESTIMATE.
- History is append-only: never rewrite past changelog rows or adopted text,
  even for spelling. Record supersessions as new notes.
- Report contradictions between sources; never resolve them silently.
- Decisions and their history live in the changelog and Lists, not on the
  drawing.

4. DRAWING RULES
- Plain-English labels; units imperial first, SI in parentheses.
- Line hops at crossings; no touching lines; no label overlaps.
- Manual valves on horizontal runs; straight run after each bend.
- Off-sheet connector flags only for lines that leave the sheet.
- Every vent or relief outlet gets a vent symbol.

5. PASS (REVISION) CYCLE
a. Intake: collect the ruling or engineering input; check every number
   against its cited source.
b. Patch: write the change as a script applied to the previous accepted pass,
   in a new pass folder (never overwrite; never use out/ build/ dist/ target/).
c. Build: generate sheets (PDF), Lists, BOM, a CHANGES file, and an MD5SUMS
   checksum file.
d. Automated checks (all must pass):
   - Graph: no dead-ended lines; every relief/vent path ends at a vent;
     no live connection to a retired tag; every interlock input/output exists.
   - Drawing: no touching lines or overlaps; every note tag drawn; flags only
     on off-sheet lines.
   - Consistency: Lists match sheets; units present; citations present.
e. Visual review: inspect the changed areas in 2x crops.
f. Hand-off: send the pass folder and checksums to the reviewer with
   open questions and contradictions listed.

6. REVIEW AND VERSION CONTROL
- The reviewer re-verifies checksums and pushes each pass to its own branch
  (rev/<owner>-<pack>-<gen>) with a PROPOSED pull request.
- Nothing merges to main without the project owner's approval.
- Exclude spreadsheets, backups, and controlled vendor documents from the
  repo and checksums.
- Freeze a pass only when the reviewer says so: write a frozen manifest and
  copy the PDF, checksums, and spreadsheets to a frozen-outputs folder.

7. TOOLCHAIN
- Python for the tag register, connection model, generators, and checks.
- networkx (graph checks), Graphviz or ELK (first-pass orthogonal layout,
  then hand-tuned), pyDEXPI (DEXPI/ISO 15926 export for plant-design tools).
- A generated interlock cause-and-effect matrix.
- A visual per-pass diff overlay for branch review.
- When migrating to a new toolchain, run it in parallel and cut over only when
  its Lists match the current ones and all checks pass.

8. ROLES
- P&ID owner: tags, lines, drawing rules, content.
- Programmer: toolchain code, on its own branch.
- Reviewer: verification, branching, publishing.
- Project owner: rulings and merge approval.
- Drafts only: no external messages or vendor contact without owner approval.
```

## Multi-sheet drawing sets (`build-set`)

A pass whose `project.yaml` has `drawing_set: true` and a `sheets.yaml` can be
built as a drawing set: detail (process) sheets, an overview listed last,
off-sheet flag pairs, automatic label placement and layout checks. Needs the
`pid` extra (`pip install -e '.[pid]'`: shapely, fontTools, cairosvg).

```bash
cd examples/pid/utility_skid
python -m kenforma.pid build-set passes/pass-01
```

The build runs, deterministically:

1. Load the model, `sheets.yaml` and the optional pinned flag letters in `flags.yaml`.
2. Emit the whole system once (the unsplit source drawing).
3. Partition: assign every `sheet: auto` tag to a process sheet (pins honoured,
   locality cost toward the pinned items it sits beside) and issue one flag per
   cut line and sheet pair. Pinned letters first, then the next free letter
   (A-Z without I and O); a letter is never reused.
4. Emit each process sheet and the overview from the same assignment.
5. Move label text and leaders only, until text overlaps stop falling.
6. Gate every sheet: text crossing lines or other text (C17), items painted
   over (C24) and layout rules L1-L9; text-size floors (`max(min_pt, 8)` pt on
   detail sheets, `overview_min_pt` on the overview); completeness (every live
   tag on its sheet and on the overview, no extra tag-like text, every flag paired).
7. Write Lists with a `sheet` column, BOM, cause-and-effect, DEXPI (skipped
   with `DEXPI_SKIPPED.txt` without pyDEXPI), `drawing_set.pdf` and `MD5SUMS`.

Outputs in `passes/<pass-id>/generated/`:

| Path | Content |
| --- | --- |
| `sheets/<stem>_sheet<ID>.svg` | One SVG per sheet; `<stem>` is the project `sheet` number |
| `<stem>_source.svg` | Unsplit source drawing |
| `drawing_set.pdf` | All sheets in `sheets.yaml` order; the PDF title is the project title |
| `assignment.json`, `offsheet_flags.yaml`, `partition_stats.json` | Partition result |
| `labels/placements_<ID>.csv` | Label moves per sheet |
| `layout_report.json`, `build_report.txt` | Gate and completeness results |
| `line_list`, `valve_list`, `instrument_list`, `equipment_list`, `bom`, `cause_and_effect` (`.csv`/`.md`) | Lists |
| `MD5SUMS` | Checksums; two builds give identical files |

The command exits 0 only when every gate passes. Never hand-edit `generated/`;
change the source YAML and rebuild. The formats and the SVG attribute contract
are in `docs/pid-multisheet-interfaces.md`.

Current limits: no notes box or interlock boxes on the sheets yet; one flag
per letter per sheet (a second cut edge of the same line and sheet pair is
reported, not drawn); no coarse-to-fine re-layout pass.
