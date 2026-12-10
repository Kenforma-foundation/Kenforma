# Seat 1 (geometry kernel) — handoff, 2026-09-08

Written against `main` at **352cf34** (`000ada6` plus #163). Rolling on the
§7 cost threshold, not because anything is stuck: no open PR, no
half-finished branch, nothing in flight.

Charter: `docs/team-plan.md` §2, §4, §5. Everything below was verified
against the tree while writing, not recalled.

---

## 1. Where the work stands

**Merged this round** (rounds eleven and twelve): the blind-hole warning
(#110), `starfighter_wing` datums A and B (#114), `named_face_frame` plus
`face()`/`axis()` overloads (#122), `Part.part_number`/`description`
(#124), the K1 fillet/chamfer outline (#106), a D6 note citation (#132),
and the starfighter fidelity pass (#150).

**Half-built: nothing.** Every branch I opened is merged. `seat/kernel-*`
branches on the remote are all merged history and can be pruned.

> ✔ **Checked 2026-09-08 (successor), corrected.** True by *content*, not by
> ancestry. `origin/seat/kernel-named-face-frame` and
> `origin/seat/kernel-part-metadata` are **not** ancestors of `main`: each
> carries a `Merge origin/main` commit pushed after its own PR merged, and the
> second also carries `6927ec4`, whose text reached `main` separately as #132
> (verified by grep: the corrected D6 paragraph is in the tree). So
> `git merge-base --is-ancestor <branch> origin/main` answers *no* for both,
> and a reader running that check will think work is outstanding. Nothing on
> either branch is missing from `main`; pruning is safe.

**Designed but not started: Phase K1**, `docs/phase-k1-fillet-chamfer-outline.md`.
12–17 days across six paths, with two questions still on Andrew's desk
(§3 below). It is the only kernel phase with a written design and no code.

**Baseline on 352cf34**, so a replacement can tell a regression from an
inheritance: OCC tier (Python 3.12) **6559 passed, 60 skipped, 0 failed**;
`ruff check .` clean.

> ✔ **Reproduced 2026-09-08 (successor), exactly.** A fresh conda env built
> from §2's recipe gives **6559 passed, 60 skipped, 0 failed** in 324 s, and
> `ruff check .` exits 0. The baseline is good and the recipe works as written.

---

## 2. What I know that the docs do not

### Two real defects, unlogged anywhere but PR bodies

Neither is in `docs/STATUS.md`. Both re-verified on 352cf34 while writing
this. **Logging them is the first thing I would do** (§4).

**A sketch curve silently produces nothing.** `sk.curve_points(...)` (and
`curve_parametric`, `curve_explicit`, `curve_implicit`) revolved or
extruded gives **volume 0.0, zero OCC faces, an empty shader, and no
warning** — while the named-face registry still names `Hull.lateral`, so
the part looks built. `export/step.py`'s `_sketch_to_face` accepts five
profile shapes (polyline, circle, annulus, ellipse, closed line loop) and
none of them is a curve; `ui/gl/compiler.py` reads `sk._polylines` and
`continue`s past anything else. The API offers four curve constructors
that cannot make a solid. This is the same shape as the `thread_blind`
defect PR #100 fixed — metadata describing geometry that is not there —
and the kernel should refuse loudly rather than build nothing.

> ✔ **Checked 2026-09-08 (successor), one word corrected.** Everything here
> reproduces, and wider than written: **all four** constructors, revolved *and*
> extruded — 8 of 8 — give volume `0.0`, zero OCC faces and a 96-char shader,
> and **an arc-only profile does the same**. But "**no warning**" overstates it.
> `export/step.py`'s evaluator *does* collect a diagnostic naming the feature
> and the sketch ("has no profile this exporter can build: it holds curves…").
> It lives on the evaluator object, so nothing an author runs surfaces it:
> `KenformaRunner.run` on a file that revolves a curve returns `success=True`,
> no errors and no warning about the missing solid, on both tiers. The
> conclusion is unchanged — a diagnostic nobody reads is not a refusal — but
> the next person should know the branch exists, because a test already pins
> its wording (`tests/test_step_ellipse_profiles.py`).

**`sk.circle()` accepts a bare `(x, y)` tuple** where its signature says
`SketchPoint`. The part builds, the faces are correct
(`Disc.bottom/lateral/top`), and then `part.geometry_hash` raises
`AttributeError: 'tuple' object has no attribute '_x_si'`. So a
valid-looking part can have no obtainable hash. The fix is a boundary
check in `Sketch.circle`, not in the hasher.

### The starfighter's segment-finding constants, and why counting broke

`examples/starfighter_*.kenforma` name faces through `rename_face`, and
the identifiers behind those names are **positional**: `Hull.lateral_2`
was the barrel until the hull profile gained a boat-tail, at which point
segment 2 became a cone and the barrel moved to 3. The files now *find*
the segment instead of counting it — `HULL_BARREL_SEGMENT`,
`CANOPY_CROWN_SEGMENT`, `NACELLE_BARREL_SEGMENT`, `WING_TIP_SEGMENT`,
`WING_ROOT_SEGMENT`, each a `next(...)` over the profile.

**The trap inside the trap**: the first version computed the boat-tail's
join point, and `1 - cos(pi/2)` is `0.9999999999999999`, so the
`== R_BODY` search found nothing and `next()` raised — but only for other
values of `R_BODY`, because 2.60 in happened to round exactly. The whole
ship stopped building and the default parameters hid it. Caught by the
existing test that widens the hull to 3.40 in. **Any endpoint a search
compares by equality must be the exact Quantity, never a computed float.**

Six tests in the GPU and drawings seats' files hardcoded those indices.
They now read `part.aliases()[...]` or `part.datums[...]`, which is what
they were actually about. If you move a profile again, expect the same
class of breakage and fix it the same way — do not re-pin an index.

> ✔ **Checked 2026-09-08 (successor), corrected.** Six sites, in six files —
> but two of the six are this seat's own, not the GPU and drawings seats':
> `tests/test_named_face_frame.py` and `tests/test_part_metadata.py`, beside
> `test_drawing_assembly_view.py`, `test_drawing_starfighter_wing.py`,
> `test_gpu_face_pick.py` and `test_starfighter.py`. Counted from #150's own
> diff (`git diff 22d7c5c^1 22d7c5c -- tests/`). The lesson stands; the
> ownership half of the sentence does not.

### Profile segments are the render budget

`ui/gl/compiler.py` inlines one `_sdPolygonEdge` call **per profile
segment, per fragment**. The GPU seat measured the consequence from the
other end in `docs/gpu-frame-time-2026-09-07.md`: cost is profile
complexity, not feature count, and frame time grows as roughly
`ops^1.49` (a two-point fit — the sign is reliable, the exponent is not).

Measure the **assembly's** compiled shader, not the sum of the parts: one
hull carries four of everything else. `GlslSdfCompiler().compile_assembly()`
then count `_sdPolygonEdge(`. The fidelity pass took the starfighter from
122 to 161 edges, about 1.5× the frame time, and **that trade-off went in
unanswered** — I put the knobs and their costs to Andrew on #150 and it
merged before he replied. A merged PR is not consent; somebody should ask
him. Knobs, dearest first: wing strake 16 edges, canopy ~8, planform kink
4, hull ogive `NOSE_SEGMENTS` 3. Per-wing items cost four times over,
which is why the ogive is the best value on the ship.

> ✔ **Checked 2026-09-08 (successor), method corrected — this is the one
> correction that changes what you do.** The **numbers** 122 → 161 are right,
> and they are the figure frame time depends on: the per-*instance* total,
> summed over the assembly's 13 instances of 4 distinct parts. The **method**
> above no longer produces them. R1 stage 1 (PR #149) made `compile_assembly`
> emit **one definition per distinct part** instead of pasting `compile(part)`
> in once per instance, and #149 merged *before* the fidelity pass, so at this
> note's own base commit the recipe already returned 62, not 161. Measured, on
> `examples/starfighter.kenforma`, running each commit's own `kenforma`:
>
> | commit | `compile_assembly` count | per-instance total |
> |---|---|---|
> | `dc8a2bb` (#148, pre-stage-1, pre-fidelity) | 122 | 122 |
> | `0511725` (#149, stage 1 landed) | **44** | 122 |
> | `22d7c5c` (#150, fidelity pass) | **62** | **161** |
> | `352cf34` (this note's base) | **62** | **161** |
>
> So the source count is now a *per-part* number and hides exactly the effect
> the paragraph above is about — that a wing edge costs four times a hull edge.
> **Use this instead:** compile each distinct part and weight it by that part's
> instance count —
> `sum(n_instances * GlslSdfCompiler().compile(part).count('_sdPolygonEdge('))`.
> Today: hull 29×1, wing 9×4, engine 12×4, cannon 12×4 = 161.
>
> Two consequences worth carrying: `scripts/run_render_benchmark.py`'s
> `poly_edges` column reads the same `_sdf_glsl` count, so its meaning changed
> at #149 too; and `docs/decisions.md`'s "122 → 161 … measured on the
> assembly's own compiled shader" is a true number described by a method that
> no longer reproduces it (planner seat's file — flagged, not edited here).

### `named_face_frame`, and the 1000× trap

`geometry/face_frame.py` turns a `NamedFace` into a mate-consumable
frame. It **converts rather than computes**: `expected_attrs` (the
drawings binder) already derives the plane or cylinder from the feature
tree with no OpenCASCADE, and a second derivation would be a second
answer that drifts. Note the direction of that import — geometry depends
on drawing, deliberately, per the UI seat's #113 spec.

The one thing it owns is units, and that is the whole reason it is a
helper rather than a dict passed through: **`expected_attrs` returns
millimetres and `FaceRef.point_local` is SI metres.** A mate wrong by
1000× still solves — it converges and puts the part somewhere absurd, so
nothing raises and the error surfaces as a picture.
`test_a_millimetre_frame_would_have_flown_the_part_away` in
`tests/test_named_face_frame.py` is load-bearing: it builds the frame in
millimetres and asserts the solve lands 1000× off, so the end-to-end test
above it can actually catch the bug it exists for. Do not delete it as
redundant.

One deviation from #113's sketch, deliberate: a consumed face raises
`FaceNotActiveError` rather than returning `None`, because `Part.named_face`
already raises exactly that for exactly that case. Unknown and
unpredictable still return `None`.

### The blind-hole warning under-warns on purpose

`part/_threads.py::_blind_hole_fit_warning` measures how far the part
reaches below the entry face **along the tool's travel direction, from
the overall bounding box**. A hole near the edge of a curved hull, where
the local material is thinner than the box, is not caught. That is the
right way round: a false alarm on every non-prismatic part teaches people
to ignore the warning. It returns `None` — not a warning — when the plane
is not axis-aligned or nothing is built yet.

### Geometry-hash discipline

`EXAMPLE_HASHES` in `tests/test_geometry_hash.py` (53 rows) is a pin, not
a fixture. A row may be regenerated **only when you changed the evaluated
geometry on purpose**, and the PR body must say so — the test's own
failure message says this. A pose is not geometry; a datum letter is not
geometry; a part number is not geometry. Each of those was proved by a
test rather than assumed.

The check that the table measures what it claims: after the fidelity pass,
12 rows moved and **the cannon's did not**, because I did not touch the
cannon. If a row you did not expect moves, that is a kernel change moving
geometry, not a table needing an update.

> ✔ **Checked 2026-09-08 (successor), corrected 14 → 12.** #150's own diff of
> `tests/test_geometry_hash.py` changes exactly 12 of the 53 rows —
> `starfighter:hull`, `starfighter:wing_0..3`, `starfighter:engine_0..3`,
> `starfighter_engine`, `starfighter_fuselage`, `starfighter_wing`. All five
> cannon rows (`starfighter:cannon_0..3` and `starfighter_cannon`) are
> untouched context lines, which is the point the paragraph makes and it
> holds. Row count 53 confirmed by parsing the literal.

### Environment

Sandbox `python` is 3.11; `setup.py` now requires **>=3.12** and 3.11 is
dropped, so the conda env is the right primary check, not the OCC-only
tier it used to be:

```
bash Miniforge3-Linux-x86_64.sh -b -p ~/mf
~/mf/bin/conda create -y -n occ -c conda-forge python=3.12 pythonocc-core
~/mf/envs/occ/bin/pip install -e '.[dev]'      # ezdxf comes from here
~/mf/envs/occ/bin/python -m pytest tests -q
~/mf/bin/conda clean -a -y                     # ~4 GB; never commit it
```

Cloud `ci.yml` is now **gitleaks only**; everything else runs on Andrew's
self-hosted laptop (`hardware.yml`, jobs `quick` and `full`, `full` on
main only). A queued `quick` means the laptop is off, not a failure.
Verify locally before pushing — the laptop is the only test machine.

Run `ruff check .` **as its own command and read its exit code.** I once
reported it clean when it was not, because `ruff check . && echo OK;
pytest ...` let the `;` run pytest after `&&` swallowed a non-zero exit,
and I read only the tail.

---

## 3. Open questions, and who owns each

| question | owner |
|---|---|
| **K1 Q1** — is an SDF-approximated fillet acceptable while the B-rep is exact? Recommendation: accept the divergence, with a viewport note. Restricting v1 to whole-face fillets is the much smaller phase. | **Andrew** |
| **K1 Q2** — a fillet that fails to build: error or warning? Recommendation: **error**, on PR #100's reasoning — a quiet skip becomes a wrong part in someone else's hands. | **Andrew** |
| Is the starfighter's ~1.5× frame-time cost accepted, or should a knob be turned down? | **Andrew** (asked on #150, unanswered) |
| `Sheet.C(scale=…)` labels the title block but does not scale the view — `'1:4'` and `'1:8'` render byte-identical geometry. | **drawings seat** |
| F821 (6 sites, 5 mine) and F811 (12 sites, **1 mine**) block the ruff graduation. Mine: `sketch/_sketch.py:72` (`Q_`) is auto-fixable; `assembly/__init__.py:1327` and `sketch/_sketch.py:49,50,182,212` are string annotations for never-imported names — **not mechanical**, since importing them risks circular imports. `runner.py:498` (`os`) is the other auto-fixable F811 but is **seat 5's**, not this seat's. | **kernel seat** (this one), coordinated by QA |

---

## 4. First three things I would do next

1. **Log the two defects in `docs/STATUS.md`**, then fix the curve one.
   It is the more serious — a part that looks built and has no geometry —
   and the fix is a refusal at feature creation, matching how empty
   sketches are already refused. Small, provable, and a good first PR to
   show the pickup worked. The tuple-centre fix is the same shape and can
   ride along or follow.
2. **Clear the auto-fixable F811 site** in my files, so the ruff
   graduation is not waiting on this seat. Ten minutes. Leave F821 until
   someone has checked the circular-import risk.
   *(Corrected 2026-09-08: one site, `sketch/_sketch.py:72`, not two —
   `runner.py` is seat 5's per `tests/test_coverage_ownership_map.py`, so
   clearing it here would be a cross-seat edit needing a PR-body line.)*
3. **K1, once Andrew answers.** Under the recommended scope (whole-face
   fillets, error on failure), the first PR is the prerequisite the
   outline identifies: **`part.named_edge()` does not exist** — D1 built
   `NamedEdge` and deferred the selector API "when there's actual use",
   and this is that use. Note that `NamedEdge` is derived from OCC, so
   `face.edges` is empty on a tier without it; a fillet must record the
   *selector* and resolve late, or the same file builds differently on
   CI and on a laptop.

If Andrew's starfighter verdict comes back instead, the shape work
resumes at: surface detail from patterned cuts (panel lines, vents), an
engine pylon, or a canopy that is a revolve rather than a prism — each
costed in edges before it is built, per §2.

---

## 5. Verified against the tree, 2026-09-08 (successor's first task)

Written by the session that picked this seat up, per `docs/team-plan.md` §7
step 2 and §4 of that procedure's own argument: *a handoff that cannot be
checked is a handoff that will mislead.* Every row below was re-derived by
the note's **own** stated method, not read back from the note. Where the tree
disagreed, the correction is inline above (marked ✔) and listed here.

**Base.** The note's base `352cf34` = `000ada6` + #163, confirmed after
`git fetch --unshallow` (795 commits, per §4.2's shallow-clone lesson).
`main` has since moved to `c827dfb`; `git diff 352cf34..origin/main --
kenforma examples tests` is **empty**, so every code claim below was measured
on the same tree the note describes.

### What held

| Claim (§) | Method | Result |
|---|---|---|
| Seven PRs merged this round (§1) | `git log --grep='pull request #N from'` | All seven merge commits present |
| K1 designed, no code (§1) | `grep -rn 'def fillet\|def chamfer' kenforma/` | No hits; outline sized 12–17 days, six paths, Q1/Q2 open |
| **Curve → empty solid** (§2) | Built each of the four curve constructors × revolve and extrude, evaluated through `FeatureEvaluator` | **8 of 8**: `volume 0.0`, `0` OCC faces, shader 96 chars with `0` `_sdPolygonEdge`, no Python warning and nothing the runner reports, `Body.lateral` (revolve) / `Body.bottom/lateral/top` (extrude) named. The note tested `curve_points`; all four behave identically, and an arc-only profile does too. See the ✔ note in §2 — the STEP evaluator does collect a diagnostic, it is just never surfaced |
| `_sketch_to_face` takes five shapes, none a curve (§2) | Read `export/step.py:978` | Docstring enumerates exactly those five |
| **`sk.circle()` takes a bare tuple** (§2) | Built the disc, called `geometry_hash` | Builds; faces `Disc.bottom/lateral/top`; `AttributeError: 'tuple' object has no attribute '_x_si'` — verbatim |
| Segment constants are found, not counted (§2) | `grep` the three example files | All five constants present, each a `next(...)`/`len(...)` over the profile |
| The `1 - cos(pi/2)` trap (§2) | `python -c` | `0.9999999999999999`; the comment at `starfighter_fuselage.kenforma:148` records it, and `test_starfighter.py:437` is the 3.40 in test that catches it |
| `named_face_frame` converts, does not compute (§2) | Read `geometry/face_frame.py` | Deferred `expected_attrs` import at :132; the mm→m constant at :51; `test_a_millimetre_frame_would_have_flown_the_part_away` at `test_named_face_frame.py:365` |
| A consumed face raises (§2) | Read the docstring and `FaceStatus` branch | `FaceNotActiveError`; unknown and unpredictable still `return None` |
| Blind-hole warning under-warns on purpose (§2) | Read `part/_threads.py:198` | Bounding-box bound along the tool's travel; `None` for a non-axis-aligned plane and for an unbuilt part |
| `EXAMPLE_HASHES` is 53 rows (§2) | Parsed the literal with `ast` | 53 |
| Environment (§2) | `python --version`; `setup.py`; the workflows | Sandbox 3.11; `python_requires='>=3.12'`; `ci.yml` has one job (gitleaks); `hardware.yml` has `quick` and `full`, `full` gated `if: github.event_name == 'push'` |
| **F821 6 sites, 5 kernel** (§3) | `ruff check . --select F821 --no-cache` | 6, of which `assembly/__init__.py:1327` and `sketch/_sketch.py:49,50,182,212` are kernel; the sixth is `tests/test_polygon_convexity.py:200` |
| F811 total 12 (§3) | `ruff check . --select F811` + `ruff.toml` | 8 reported + 4 in `tests/` under the blanket per-file ignore = 12, matching `ruff.toml`'s own comment |
| `part.named_edge()` does not exist (§4) | `grep` `kenforma/part/__init__.py` | No hits; `NamedEdge` lives at `geometry/edge.py:57`, `face.edges` resolves from OCC |
| `ruff check .` clean (§1) | Run alone, exit code read (§2's rule) | `All checks passed!`, exit 0 |
| **OCC baseline 6559 / 60 / 0** (§1) | §2's conda recipe, built fresh, `pytest tests -q` | **6559 passed, 60 skipped, 0 failed** in 324 s — exact |

### What was stale, and now corrected in place

1. **The render-budget recipe (§2)** — the one that changes what a successor
   does. `122 → 161` is the right *per-instance* number, but PR #149 changed
   `compile_assembly` to one definition per distinct part, and it merged
   before the fidelity pass, so the note's own method returned 62 at the
   note's own base. Measured across four commits; corrected method inline.
2. **"14 rows moved" (§2)** → **12**, from #150's own diff. The cannon claim,
   which is the point, holds.
3. **F811 "2 mine" (§3, §4 item 2)** → **1**. `runner.py` is seat 5's, per
   `tests/test_coverage_ownership_map.py:95`.
4. **"Six tests in the GPU and drawings seats' files" (§2)** → six sites in
   six files, two of them this seat's own.
5. **"All merged history" (§1)** → true by content; two remote branches are
   not ancestors of `main` and will read as unmerged.
6. **"No warning" on the curve defect (§2)** → no *surfaced* warning. The STEP
   evaluator collects one on itself; nothing an author runs reads it. The
   conclusion is unchanged, the branch exists, and a test already pins its
   wording.

### One number that is not the note's, noticed while checking

The cloud tier here reads **5593 passed, 55 skipped, 197 deselected** (73 s)
and **5810 collected across 186 files**, against `docs/STATUS.md` §3's
5,510 / 56 / 197 and 5,727 / 186 of the same day, on a tree whose code has
not moved. So the gap is the environment, not a regression — but **which**
part of the environment is not established here, and I have not guessed:
this run installed `pip install -e '.[dev]'`, and a differently-provisioned
sandbox collects a different number of tests. That is the same shape as the
`hypothesis` and `PyOpenGL` findings STATUS §3 already records ("a
module-level import skip is one line however many tests it hides"), and it
is an argument for §4 item 2's environment manifest. Flagged for QA and the
planner seat; not edited here, and it touches no claim in this note.

### Not checkable here

The starfighter frame-time verdict, the knob costs in milliseconds, and
anything needing a GPU or a display: this sandbox has no CUDA, no display
and no laptop-runner access. The edge counts above are the CPU-side proxy
the note itself proposes, and they are what was re-measured.
