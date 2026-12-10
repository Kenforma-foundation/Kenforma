# Coverage re-baseline — 2026-09-06, after round six

**Owner:** QA seat (docs/team-plan.md §2, seat Q).
**Predecessor:** `docs/coverage-2026-09-06.md` — the round-six planning
baseline. Same calendar day: the repo moves faster than the date does.
Between the two measurements main gained **1,907 statements**, which is
why the percentages below are read alongside covered-line counts rather
than on their own.

Regenerate any line below with:

```bash
python scripts/coverage_report.py --tier cloud    # pure Python
python scripts/coverage_report.py --tier all      # + PyQt6, offscreen
python scripts/coverage_report.py --tier occ      # + pythonocc-core
```

---

## 0. A correction to the baseline document

The 2026-09-06 baseline labelled its `occ` row *"conda 3.12 +
pythonocc-core 7.9.3 (OCCT 7.9.0), **no Qt**"*. That label was wrong: the
Miniforge env used for it had PyQt6 installed. The baseline's own body
proves it — its per-module table gives `ui/viewport.py` an occ figure of
30.5% and `ui/sketch_preview.py` 34.6%, and neither module can be
imported at all without PyQt6. Its `occ` row was in fact **occ + Qt**,
which is also why its combined best-tier total (12218/15703) equalled its
occ row exactly.

This matters for the delta. Compared like-for-like the occ tier is up
4.2 points; compared against the mislabelled row it would look like a
7.7-point collapse. Nothing regressed. To close the question this round
the occ tier was also measured **with PyQt6 genuinely hidden**, which is
the `occ (no Qt)` row below and a number this repo has never had before.

---

## 1. Overall, per tier

| tier | environment | suite | line coverage | vs baseline |
|---|---|---|---|---|
| **cloud** | 3.11, no PyQt6 / OCC / CUDA | 3528 passed, 26 skipped, 94 deselected | **64.5%** (11355/17610) | +1.9 |
| **cloud + Qt** | 3.11 + PyQt6 + QScintilla, `QT_QPA_PLATFORM=offscreen` | 3789 passed, 113 skipped | **76.3%** (13440/17610) | +4.4 |
| **occ + Qt** | conda 3.12 + pythonocc-core 7.9.3 + PyQt6, offscreen | 4047 passed, 5 skipped, 280 deselected | **82.0%** (14444/17610) | +4.2 |
| **occ (no Qt)** | the same env with PyQt6 hidden | 4047 passed, 14 skipped, 17 deselected | **70.1%** (12347/17610) | new row |

All four runs green.

The last two rows are the useful pair. Hiding Qt costs 2,097 covered
lines, so **roughly one covered line in seven in the strongest tier comes
from Qt being importable**, not from OpenCASCADE. The corollary is that
the cloud CI number remains the least representative of the four and
still should not be read as a quality signal.

The OCC tier's own contribution has shrunk in a good way. It used to add
2,387 lines over the cloud tier; it now adds 992, because the cloud tier
caught up — pure-Python tests now reach code that only OCC-marked tests
used to touch. What remains occ-only is concentrated where it should be:

| module | cloud | occ | occ-only gain |
|---|---|---|---|
| `export/step.py` | 183 | 522 | +339 |
| `drawing/view/_hidden_line.py` | 57 | 223 | +166 |
| `drawing/view/_section_cut.py` | 10 | 88 | +78 |
| `drawing/binding/occ_attrs.py` | 3 | 44 | +41 |

Still no single environment has Qt *and* OCC *and* CUDA at once. Only
Andrew's laptop does.

### Per seat, and the delta since the baseline

Best tier per module, so hardware-only code is credited where it is
actually exercised — the same rule the baseline used.

| owner | 2026-09-06 | now | Δ pts | Δ covered | Δ statements |
|---|---|---|---|---|---|
| seat 5 (UI) | 51.0% (1651/3237) | **66.2%** (2433/3677) | **+15.2** | +782 | +440 |
| seat 4 (GPU) | 65.3% (1146/1755) | **72.0%** (1542/2142) | **+6.7** | +396 | +387 |
| seat 5 (UI/CLI, `runner.py`) | 71.4% (310/434) | 70.9% (315/444) | −0.5 | +5 | +10 |
| seat 6 (AI) | 74.9% (517/690) | 75.6% (532/704) | +0.6 | +15 | +14 |
| seat 2 (OCC) | 86.8% (1386/1596) | 87.2% (1512/1733) | +0.4 | +126 | +137 |
| seat 1 (kernel) | 87.1% (3654/4195) | 87.8% (3777/4302) | +0.7 | +123 | +107 |
| unassigned | 90.4% (339/375) | 92.5% (769/831) | +2.1 | +430 | +456 |
| seat 3 (drawings) | 94.0% (3215/3421) | 94.5% (3569/3777) | +0.5 | +354 | +356 |
| **combined** | 77.8% (12218/15703) | **82.0%** (14449/17610) | **+4.2** | +2231 | +1907 |

Two seats moved, six held. Holding is the correct result for a seat that
shipped a lot of new code — five of the six added statements at very
close to their existing coverage rate, which is what "tests land with the
feature" looks like in a table.

Only one figure went down, seat 5's `runner.py` at −0.5 points, and it is
arithmetic rather than a regression: 10 new statements, 5 of them
covered, against an existing 71.4%.

---

## 2. What round six actually closed

The baseline's §4 named four items. Three of them moved:

| baseline item | then | now |
|---|---|---|
| `ui/gl/camera.py` (seat 4, "cheapest real gap") | 32.3% | **100.0%** (31/31) |
| `color/oklch.py` (seat 4, "cheap") | 37.5% | **100.0%** (35/35) |
| `ui/feature_tree.py` (seat 5, 0% real gap) | 0.0% | **75.9%** (208/274) |
| `ui/sketch_overlay.py` (seat 5, 0% real gap) | 0.0% | **72.1%** (150/208) |
| `ui/app.py` (seat 5, 0% real gap) | 0.0% | 34.6% (54/156) |
| `DISPLAY=:0` on the hardware job (Andrew) | not done | still not done — see §4 |

The two "cheapest gaps" the baseline picked out are now fully covered,
and the two largest 0% widgets are three-quarters covered. That is the
whole of seat 4's +6.7 and most of seat 5's +15.2.

`ui/_icon_data.py`, listed as noise at 0%, is now 100% — one statement,
reached incidentally. Noise remains noise.

---

## 3. The fourteen least-covered modules now

Ranked by best coverage across tiers.

| # | module | best | stmts | cloud | qt | occ | owner | verdict |
|---|---|---|---|---|---|---|---|---|
| 1 | `ui/__main__.py` | 0.0% | 2 | 0 | 0 | 0 | seat 5 | **noise** — `python -m kenforma.ui`. Unchanged, still not worth a test. |
| 2 | `ui/gl/viewport.py` | 7.7% | 378 | 7.7 | 7.7 | 7.7 | seat 4 | **unchanged and still the largest single blocked module.** Needs a real GL context. See §4. |
| 3 | `ui/__init__.py` | 10.0% | 10 | 10 | 10 | 10 | seat 5 | **noise** — package init behind a guarded import. |
| 4 | `ui/app.py` | 34.6% | 156 | 0 | 34.6 | 34.6 | seat 5 | real gap, moved off 0%. Entry point and icon install; offscreen Qt reaches it. |
| 5 | `ui/sketch_preview.py` | 34.6% | 254 | 0 | 34.6 | 34.6 | seat 5 | real gap, unchanged since the baseline. |
| 6 | `ui/gl/shaders.py` | 41.8% | 55 | 41.8 | 41.8 | 41.8 | seat 4 | mixed — GLSL source and the palette are checkable as text; the compile path is not. |
| 7 | `ui/statusbar.py` | 42.2% | 64 | 0 | 42.2 | 42.2 | seat 5 | real gap, offscreen-reachable. |
| 8 | `ui/mainwindow.py` | 42.6% | 761 | 0 | 42.6 | 42.6 | seat 5 | **the biggest reachable gap in the repo** — 437 uncovered statements, all of them offscreen-reachable. |
| 9 | `ui/error_panel.py` | 45.0% | 171 | 0 | 45.0 | 45.0 | seat 5 | real gap, offscreen-reachable. |
| 10 | `solver/variational.py` | 51.0% | 143 | 51.0 | 51.0 | 51.0 | seat 1 | **new to this list** — pure Python, no hardware, 70 uncovered statements. |
| 11 | `pipe.py` | 52.3% | 44 | 52.3 | 52.3 | 52.3 | unassigned | **new to this list, and cheap** — 21 uncovered statements of pure catalogue arithmetic. Ownership unclear; see §5. |
| 12 | `ui/viewport.py` | 53.2% | 252 | 0 | 53.2 | 53.2 | seat 5 | real gap, up from 30.5%. |
| 13 | `ui/ai_panel.py` | 56.2% | 370 | 0 | 56.2 | 56.2 | seat 6 | real gap, offscreen-reachable. |
| 14 | `gpu/utils.py` | 57.4% | 61 | 57.4 | 57.4 | 57.4 | seat 4 | real gap, pure Python. |

**No dead code found, same as last time.** Every module on this list is
live.

The shape of the list has changed in one way worth naming: the baseline's
bottom fourteen were twelve UI modules and two GL ones. This one has
three entries — `solver/variational.py`, `pipe.py`, `gpu/utils.py` — that
are ordinary pure-Python modules with no hardware excuse at all. They did
not get worse; everything that used to sit below them got better.

---

## 4. The one finding that is still not a number

Unchanged from the baseline, and now the only item on its list not
actioned: `kenforma/ui/gl/viewport.py`, 378 statements, 7.7%, is the
largest hardware-gated module and **the hardware job still cannot reach
it**. `.github/workflows/hardware.yml` runs under
`QT_QPA_PLATFORM=offscreen`, which gives Qt a surface but no NVIDIA GL
context.

A drafted workflow that runs one extra job with `DISPLAY=:0` is on main
at `docs/draft-workflows/hardware-display.yml`, from the round-six
hardware runner audit. It has not been applied. This is deliberately
Andrew's call rather than a QA commit: it drives the GPU on his laptop's
live desktop session, and no seat can push under `.github/workflows/`
anyway.

Everything else round six drafted for that file **has** been applied —
main's `hardware.yml` now carries the per-commit push concurrency group,
`actions/checkout@v5`, `pip install -e '.[dev]'` and the mate solver
benchmark step.

---

## 5. `kenforma/collab/` has no owner in the coverage map

The new `collab` package — 456 of this round's 1,907 new statements —
lands in the `unassigned` bucket because `SEAT_BY_PREFIX` in
`scripts/coverage_report.py` has no entry for it. It is well covered
(92.5% for the bucket; `_cache.py`, `_errors.py` and the package init at
100%), so this is a bookkeeping gap rather than a testing one, but the
next re-baseline will keep attributing it to nobody until someone says
whose it is.

This seat is not guessing an owner. **Coordinator: name the seat that
owns `kenforma/collab/` and the mapping is a one-line change.** The same
question applies to the older top-level catalogue modules
(`flange.py`, `oring.py`, `pipe.py`, `rtj.py`, `sae_port.py`,
`thread.py`), which have been unassigned since the map was written.

---

## 6. What this suggests next

Ordered by value per unit of effort:

1. **`ui/mainwindow.py`** (seat 5). 437 uncovered statements, offscreen-
   reachable today, and the single largest reachable gap left. Nothing
   else on the list is close in size.
2. **`solver/variational.py` and `gpu/utils.py`** (seats 1 and 4). 96
   uncovered statements between them, pure Python, no hardware. The same
   shape as `camera.py` and `oklch.py` were last round, and those two
   went to 100% in one PR.
3. **`DISPLAY=:0` on the hardware job** (Andrew). Still worth 378
   statements nothing else can reach.
4. **An owner for `kenforma/collab/`** (coordinator). Bookkeeping, one
   line, but it decides whose column the next delta lands in.

Coverage is still not a target and this document still does not propose
one. `--fail-under` still defaults to 0. With the combined figure now at
82.0% a floor is finally arguable — but it should be set once, against a
tier that is actually run in CI, and the tier CI runs is the 64.5% one.
Setting a floor against a number no hosted runner can reproduce would be
worse than having none.

---

## 7. Method, and what to distrust

- `pytest-cov`, line coverage, `--cov=kenforma`. Branch coverage is still
  not measured; these numbers are optimistic wherever a branch is
  half-taken.
- Four runs on two interpreters (3.11 for cloud and cloud+Qt, 3.12 for
  both occ rows). Per-tier figures for one module are comparable to each
  other; the tiers are not perfectly matched environments.
- The `occ (no Qt)` row was produced by putting a `PyQt6.py` on
  `PYTHONPATH` that raises `ModuleNotFoundError`, rather than by
  uninstalling PyQt6. Import-time behaviour is identical to absence;
  anything that probed `importlib.util.find_spec('PyQt6')` would see a
  difference, and nothing in `kenforma/` or `tests/` does.
- The per-seat table takes each module's **best** tier. A module covered
  only under Qt is credited in full even though cloud CI never runs it.
  That is the same rule the baseline used, so the deltas are honest, but
  the absolute figures are the best case rather than the CI case.
- CUDA and a real GL context were unavailable in all four runs. Anything
  marked `gpu`, and the GL viewport draw path, is **unmeasured rather
  than uncovered** — unchanged from the baseline.
- The `latex` tier added this round is not a coverage row: no test
  carries the marker yet. It will first appear in these numbers once the
  drawings seat lands D5.6.
