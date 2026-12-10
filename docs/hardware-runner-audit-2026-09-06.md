# Hardware runner audit — 2026-09-06

**Owner:** QA seat (docs/team-plan.md §2, seat Q).
**Scope:** every `hardware.yml` run on Andrew's laptop in the workflow's
recorded history — runs #54 to #83, spanning 17:36 to 20:31 UTC, which is
the whole life of the workflow to date.

Written as a note rather than an edit to `docs/STATUS.md`: the planner
seat has that file live this round, and a numbers dump from QA would
collide with it. Fold whichever lines are worth keeping into STATUS.md
when this merges.

---

## 1. The headline

The full suite does run on the laptop, it takes about a minute and a
half, and it has never failed.

**But 7 of the 12 push-to-main runs never executed a single test.**

That is not the `cancel-in-progress` bug that was already fixed. It is a
second, quieter one with the same symptom, and it is still live.

---

## 2. Does the full suite run there?

Yes. 22 of the 30 recorded runs executed the suite to completion; all
were green.

| | runs | executed the suite | never started |
|---|---|---|---|
| `pull_request` | 18 | 17 | 0 (one still in progress at audit time) |
| `push` to main | 12 | **5** | **7** |

Wall clock, from `run_started_at` to `updated_at`:

| trigger | min | median | max |
|---|---|---|---|
| `pull_request` | 85 s | **90 s** | 174 s |
| `push` to main | 89 s | 106 s | 174 s |

Ninety seconds is the number to plan around. The 174 s outliers are runs
that waited behind another job — the runner takes one at a time, which
is expected and documented.

For scale, the same suite on the same commit takes ~35 s in the cloud
`python` job and ~2 min in a local conda OCC environment. The laptop is
not the slow part of CI.

---

## 3. The 7 runs that never ran

```
#60   4s  Merge PR #26: E401 graduated, repr coverage file renamed
#61   5s  Merge PR #28: record round three and round-four decisions
#62   3s  Merge PR #29: drawing export skip parity, strict mode, coffee_mug
#73   3s  Merge PR #35: coverage report, test-side ruff fixes, classification
#74   4s  Merge PR #30: record round four and round-five dispatch
#75   3s  Merge PR #31: Phase D5 GD&T and TikZ backend design
#76   4s  Merge PR #32: drawing preview pane and SVG/PDF export
```

Spot-checked two of them through the API — #73 and #76 — and both report
`"conclusion": "cancelled"` with a three-second lifetime. The rest match
on duration; three seconds is not a checkout, let alone a test run.

### Why, given cancel-in-progress is now PR-only

The fix that landed is real and it works:

```yaml
concurrency:
  group: hardware-${{ github.ref }}
  cancel-in-progress: ${{ github.event_name == 'pull_request' }}
```

An in-progress push run is no longer killed by the next push. But
`cancel-in-progress` is only half of how a concurrency group behaves.
The other half: **a group holds at most one *pending* run.** When a
third run arrives, the one already waiting is cancelled to make room.

Every push to `main` shares the group `hardware-refs/heads/main`. So when
seven PRs merge inside twelve seconds:

- the first run starts and is protected — `cancel-in-progress` is false
  for push,
- runs two through six queue and each is discarded by the next arrival,
- the last one to arrive is still pending when the first finishes, and
  it runs.

Two runs out of seven. The evidence is exactly that shape: at 19:41,
runs #72 (93 s) and #77 (174 s) ran; #73, #74, #75 and #76 were cancelled
in three or four seconds each. Same story at 18:12 with #59 through #63.

**What it costs.** The merge commits in the middle are never
hardware-tested. `main` is only known-green on hardware at the first and
last commit of each merge burst. A GPU, OCC or Qt regression introduced
by an intermediate merge would not be caught until the next push, and
would then be attributed to that push.

It is not a large risk today — every PR gets its own hardware run before
merge, so the code has been tested; what goes untested is the *merge
result*. It becomes a real risk the first time two PRs conflict
semantically rather than textually.

### The fix, which is a workflow edit and therefore not mine

Give push runs a per-commit group, so they queue instead of superseding
each other:

```yaml
concurrency:
  group: hardware-${{ github.event_name == 'pull_request'
                      && github.ref
                      || github.sha }}
  cancel-in-progress: ${{ github.event_name == 'pull_request' }}
```

PRs keep the current behaviour: one group per branch, a new push cancels
the old run. Pushes to main get one group per commit, so nothing is ever
waiting in the same group as anything else and no run is discarded.

The cost is honest and worth stating: seven merges in a burst then means
seven sequential 90-second runs on one runner, about eleven minutes of
queue. Against that, `main` is hardware-green at every commit rather than
at two of seven. If eleven minutes is too long, the alternative is to
accept the gap and say so in STATUS.md, which is a legitimate choice —
but it should be a choice, not an accident of how concurrency groups
work.

---

## 4. Which tests skip on the laptop, and why

**Answered, from the laptop itself.** `addopts = -rs` landed in
`pytest.ini` in this PR, and the first hardware run with it reported:

```
SKIPPED tests/test_assembly_properties.py:54  could not import 'hypothesis'
SKIPPED tests/test_sdf_properties.py:43       could not import 'hypothesis'
SKIPPED tests/test_gpu.py:51                  GPU available — not testing CPU fallback
SKIPPED tests/test_gpu_new.py:296             CuPy not installed
SKIPPED tests/test_gpu_new.py:306             CuPy not installed
SKIPPED tests/test_gpu_new.py:341             CuPy not installed
3487 passed, 6 skipped in 94.30s
```

Three causes, and two of them are worth knowing:

**1. `hypothesis` is not installed on the laptop (2 skips, 2 whole
modules).** `tests/test_assembly_properties.py` and
`tests/test_sdf_properties.py` are property-based suites over assembly
transforms and SDF geometry, and they do not run on the one machine that
has CUDA, OCC and Qt together. They are not uncovered — the cloud
`python` jobs pip-install `hypothesis` and run them every time — but
"the laptop runs the full suite" is not quite true, and it is the kind of
thing everyone assumes until someone looks.

The cause is in the workflow: `hardware.yml` runs `pip install -e .`,
which installs the runtime dependencies only. `hypothesis` lives in
setup.py's `dev` extra. Adding `hypothesis` to that step would close it —
a workflow edit, so not a QA commit, and small enough to fold into the
concurrency-group change in §3 whenever that happens.

**2. `test_gpu.py:51` skips *because there is a GPU*.** "GPU available —
not testing CPU fallback" is an inverse skip: the test exists to check
the no-GPU path, so the machine with a GPU is the one place it cannot
run. Correct behaviour, and a useful confirmation that CUDA is live on
that runner.

**3. `cupy-cuda12x` is not installed (3 skips).** `jax[cuda12]` is —
all nine `test_jax_autodiff` tests and the JAX half of `test_gpu_new`
run. CuPy is the other half of setup.py's `gpu` extra and was never
installed. Whether it should be is seat 4's call: the CuPy SDF evaluator
is real code with real tests that nothing currently exercises.

Everything else the near-laptop environment skips — the three `anthropic`
tests and the three Qt6-OpenGL ones — **runs on the laptop.** Its
`kenforma` env has the `ai` extra and PyOpenGL.

### A note on this section's previous contents

Before `-rs`, this section reconstructed the six by elimination and
concluded they were "most likely the three CuPy tests plus the three
anthropic ones, or the three CuPy plus the three OpenGL". **That was
wrong** — it missed `hypothesis` entirely, and both of its candidate
pairs were wrong about the second group. The reasoning was careful and
the answer was still incorrect within the hour, which is the argument for
the flag rather than for better inference.

## 5. The real-display job

Decision taken this round: the hardware job **stays on the offscreen Qt
platform**. A separate, manually triggered job for real-display coverage
is a later item.

Drafted at `docs/draft-workflows/hardware-display.yml` — under `docs/`,
so GitHub does not see it and nothing runs until somebody with a
`workflow`-scoped credential copies it into `.github/workflows/`.

Shape: `workflow_dispatch` only, with the X display as an input
defaulting to `:0`; the `kenforma` conda env; `-m display`; the same
concurrency group as `hardware.yml` so two jobs never drive the GPU at
once. Its first step probes `kenforma.ui.gl._GL_AVAILABLE` and **fails**
if there is no context — because the failure mode this job exists to
remove is a green run where every display test quietly skipped.

What it would buy, from `docs/coverage-2026-09-06.md` §3:
`kenforma/ui/gl/viewport.py`, 378 statements at 7.7%, the largest
hardware-gated module in the tree and the only significant one no
environment currently reaches.

---

## 6. Summary for STATUS.md

- Hardware suite: **~90 s median**, 22 recorded runs, **zero failures**.
- **7 of 12 push-to-main runs were cancelled before running**, because a
  concurrency group holds one pending run. Fix is a one-line group
  change, §3. Needs a `workflow`-scoped push.
- 6 tests skip on the laptop, now named by `-rs` (§4): 2 because
  **`hypothesis` is not installed there**, so two property-test modules
  never run on the full-stack machine; 3 because `cupy-cuda12x` is not
  installed; 1 because the machine **has** a GPU and that test covers the
  CPU fallback. Adding `hypothesis` to `hardware.yml`'s pip step closes
  the first — same workflow edit as the concurrency fix.
- Real-display job drafted at `docs/draft-workflows/hardware-display.yml`,
  inactive by design.
