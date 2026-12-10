<!-- SPDX-License-Identifier: Apache-2.0 -->
# Demo utility and transfer skid (multi-sheet P&ID example)

A made-up skid used to exercise the multi-sheet P&ID drawing set: an
overview plus three detail sheets on ANSI D, with off-sheet flag pairs,
automatic label placement, layout checks and a completeness check. Every
size, rating and model is labelled TBD, ASSUMED or ENGINEERING ESTIMATE.
There are no vendor part numbers.

Source of truth is the YAML under `passes/pass-01/source/`. It uses the
same files as `examples/pid/demo_loop` plus `sheets.yaml` and `flags.yaml`.
See `docs/pid-multisheet-interfaces.md` for the format additions.

| Sheet | Title | Home area |
| --- | --- | --- |
| 1 | Feed and filtration | 1xxx |
| 2 | Mix tank and transfer | 2xxx |
| 3 | Cooling water and instrument air | 3xxx |
| OV | Overview (last in the set) | all |

77 tags (70 items plus 7 terminals: six `BL-` battery-limit connections and one
atmospheric intake), 81 connections, 4 interlocks.

Expected flag pairs (letters pinned in `flags.yaml`):

| Letter | Line | From sheet | To sheet |
| --- | --- | --- | --- |
| A | `2"-FW-1111` filtered water | 1 | 2 |
| B | `1-1/2"-CWS-3105` cooling-water supply | 3 | 2 |
| C | `1-1/2"-CWR-3106` cooling-water return | 2 | 3 |
| D | `1/2"-IA-3110` instrument air | 3 | 2 |

Tags with `sheet: auto` (FE-1101, FT-1101, XV-2101, V-3104, V-3105, V-3107)
are placed by the partitioner; a correct partition gives exactly these four pairs.

Build the drawing set (needs `pip install -e '.[pid]'`):

```bash
cd examples/pid/utility_skid
python -m kenforma.pid build-set passes/pass-01
```

`generated/` holds the four sheet SVGs, `drawing_set.pdf`, the Lists, the
flags and the gate report; see `docs/pid-workflow.md`. Every detail sheet
passes C17 = C24 = 0 and L1-L9 = 0 at 8 pt or more, the overview passes
C17 = C24 = 0 at 4 pt or more, completeness is ok, and the partitioner gives
exactly flags A-D. `tests/test_pid_multisheet_build.py` rebuilds it and
compares the checksums (the PDF bytes depend on the cairo version, so the PDF
is not compared).

The single-sheet `python -m kenforma.pid check` draws the whole skid on one
17 x 11 page, so it reports drawing hits (touching lines); use `build-set`
for this example.
