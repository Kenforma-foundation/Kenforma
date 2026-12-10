# Hardware tier, 2026-09-07 — osqp confirmed, and the mate solver re-measured

**Owner:** QA seat (docs/team-plan.md §2, seat Q).
**Source:** the `laptop (CUDA + OCC + Qt)` job of hardware run **157**, on
`main` at `3f7c654`. Job 101589019676, runner `aduggleby`, completed
2026-09-07T02:17:47Z. Everything below is read out of that job's log; no
number here was produced anywhere else.

Round eight asked for two confirmations on the next hardware run. Both
are answered.

---

## 1. `osqp` executes on the laptop now

STATUS.md §4 item 1 — *"`osqp` is not installed on the laptop runner, so
the two sparse-mate-solver tests skip on the only machine that can run
them"* — **is closed.** Three independent signs in the same log:

1. **The two tests appear in the warnings summary**, which only happens
   if their bodies ran:

   ```
   tests/test_gpu_sparse_mate_solver.py::TestOSQPBackend::test_osqp_solves_the_mixed_assembly
   tests/test_gpu_sparse_mate_solver.py::TestOSQPBackend::test_osqp_and_lm_agree
     .../envs/kenforma/lib/python3.12/site-packages/osqp/interface.py:405:
     PendingDeprecationWarning: The default value of raise_error will change to True
   ```

   The warning comes out of `osqp`'s own source inside the `kenforma`
   conda env, so the package is installed *and* the solver was called.

2. **The two skips are gone.** `test_gpu_sparse_mate_solver.py:520` and
   `:528`, both `osqp not installed`, do not appear.

3. **An inverse skip took their place**: `:539` — `osqp is installed
   here`. That is the no-osqp fallback path declining to run, the same
   shape as `test_gpu.py:51`. A tier that reports *why it did not run
   the other branch* is the behaviour `addopts = -rs` was added for.

### The laptop's skip list, in full

**5041 passed, 6 skipped, 1 xfailed** in 298.95 s.

| # | skip | kind |
|---|---|---|
| 1 | `test_gpu.py:51` — GPU available, not testing CPU fallback | inverse |
| 2 | `test_gpu_new.py:296` — CuPy not installed | missing package |
| 3 | `test_gpu_new.py:306` — CuPy not installed | missing package |
| 4 | `test_gpu_new.py:341` — CuPy not installed | missing package |
| 5 | `test_gpu_new.py:399` — CuPy not installed | missing package |
| 6 | `test_gpu_sparse_mate_solver.py:539` — osqp is installed here | inverse |

Two changes since the round-six audit
(`docs/hardware-runner-audit-2026-09-06.md` §4), which recorded six
skips as *2 hypothesis + 3 CuPy + 1 inverse*:

- The two `hypothesis` skips went with the `dev` extra, and the two
  `osqp` skips have now gone with the package. **Every remaining
  missing-package skip on this machine is CuPy**, and CuPy is the one
  gap left in the runner's environment.
- **CuPy-gated tests went 3 → 4**: `test_gpu_new.py:399` is new. Nobody
  did anything wrong — a test landed behind an existing guard — but it
  is worth naming, because the audit's value was in reading the
  environment rather than the totals, and a skip count that stays at six
  while its composition changes twice is exactly what that argument was
  about.

The `1 xfailed` is the PDF skip-marker characterisation from PR #62. It
xfails rather than XPASSes on the hardware tier too, so the strict xfail
handed to the drawings seat behaves the same on all three tiers.

---

## 2. The assembly mate solver benchmark, before and after the concentric fix

The benchmark step ran (it is in `hardware.yml` as of `9b439ed`). Against
the round-seven run on `dbd2f47` — job 101575302767, the same command on
the same machine:

| topology | N | mates | rows | solve ms | iters | RMS residual |
|---|---:|---|---|---|---|---|
| grouped | 10 | 28 → **19** | 54 → **63** | 5.3 → **2.7** | 6 → **2** | 1.387e-12 → 9.191e-11 |
| grouped | 100 | 307 → **208** | 621 → **720** | 33.8 → **15.3** | 14 → **3** | 1.424e-12 → 9.264e-13 |
| grouped | 1000 | 3097 → **2098** | 6291 → **7290** | 203.7 → **127.3** | 11 → **3** | 8.498e-12 → 1.166e-12 |
| chain | 10 | 28 → **19** | 54 → **63** | 5.3 → **2.5** | 6 → **2** | 1.387e-12 → 9.191e-11 |
| chain | 100 | 307 → **208** | 621 → **720** | 26.5 → **14.9** | 12 → **3** | 8.131e-12 → 6.092e-12 |
| chain | 1000 | 3097 → **2098** | 6291 → **7290** | 251.9 → **152.4** | 17 → **6** | 1.923e-11 → 2.805e-12 |

All twelve rows converged, both runs, `sparse-lm` backend.

### The caveat that matters more than the timings

**This is not a like-for-like measurement of solver speed, because the
model changed underneath it.** Both halves of that are visible in the
table: mates fell by 999 at N=1000 while rows *rose* by 999.

- `MateType.CONCENTRIC` went from **one residual row to three**
  (`6b08ea9`: `residuals.append(float(np.cross(pb-pa, da)[0]))` became
  `residuals.extend(np.cross(pb-pa, da).tolist())`). A concentric mate
  now constrains the offset rather than one component of it.
- The benchmark's synthetic assembly **dropped its third mate per
  junction** — a `COINCIDENT` ±X register that existed only to stop a
  stack of the old concentric mates sliding sideways. `run_benchmark.py`
  explains this in its own header, including that with both in place the
  N=100 model had 819 rows against 594 DOF and no solution at all.

So the honest reading is *a better-posed problem solved in fewer
iterations*, not *the same problem solved faster*. The iteration counts
are the clearer signal: 11 → 3 and 17 → 6 at N=1000. Iterations are a
property of the conditioning, and they fell by roughly two thirds.

The N=10 residual going **up** — 1.387e-12 to 9.191e-11 — is not a
regression either, and it is the one number in the table that looks like
one. The solve converges in 2 iterations instead of 6, so it stops as
soon as it is inside tolerance rather than grinding further. Every
residual in both runs is at or below 1e-10.

**A benchmark whose model changes between runs cannot be trended.** If
these numbers are going to be compared round on round, the row that
should be pinned is `mates` and `rows` alongside `solve ms`, so a change
of problem is visible rather than being read as a change of speed. That
is a suggestion for whoever owns the benchmark, not a QA commit.

---

## 3. The runner was offline for two hours, and the queue held

Between roughly 00:12 and 02:01 the self-hosted runner accepted no jobs,
and eight `hardware` runs queued behind it — five pushes to `main` and
three pull requests. It then worked through all of them; runs 153 to 160
completed between 01:28 and 02:17, every one green.

**That backlog is the round-seven concurrency change working.** Before
it, a group held at most one *pending* run, so a burst of merges
discarded every intermediate commit's hardware run
(`docs/hardware-runner-audit-2026-09-06.md` §3). Five merges landed
within twelve seconds of each other at 00:54 and all five have their own
hardware result. This is the first time the fix has been exercised by a
real burst.

The cost is now visible too: a laptop that comes back after two hours
has about half an hour of queued work before it reaches current
commits, and each PR's result arrives that much later. That is the
trade the change made deliberately — a late result beats a missing one —
but it is worth knowing before anyone reads a queued job as a failure.

---

## 4. For the planner seat

`docs/STATUS.md` §4 item 1 can move to resolved: `osqp` is in the
runner's `kenforma` conda env and the two tests execute, evidenced
above. This note is deliberately separate rather than an edit to
STATUS.md, which is that seat's file.

The one remaining environment gap on the laptop is **CuPy**, now four
skipped tests rather than three. Whether it is worth installing is
seat 4's call, not this seat's — `cupy-cuda12x` is in the `gpu` extra
and installing that extra in CI would pull `jax[cuda12]` with it.

---

## 5. Three readings, and why solve times from this runner cannot be trended

Hardware run **158** — `main` at `4873bb9`, job 101589026123, completed
02:28:20Z — is the next run on `main` after the one above. It is worth
recording because it is the same code path on the same machine twenty
minutes later, which is the only way to find out how much of a benchmark
difference is real.

`osqp` reads the same: the two `TestOSQPBackend` tests in the warnings
summary, the same six skips, `5041 passed, 6 skipped, 1 xfailed` in
303.96 s against 298.95 s. The confirmation in §1 is therefore not a
one-run artifact.

The benchmark, same command, same machine, twenty minutes apart:

| topology | N | mates | rows | iters | residual | solve ms (157 → 158) |
|---|---:|---|---|---|---|---|
| grouped | 10 | 19 | 63 | 2 | 9.191e-11 | 2.7 → 2.7 |
| grouped | 100 | 208 | 720 | 3 | 9.264e-13 | 15.3 → **14.7** |
| grouped | 1000 | 2098 | 7290 | 3 | 1.166e-12 | 127.3 → **122.1** |
| chain | 10 | 19 | 63 | 2 | 9.191e-11 | 2.5 → 2.5 |
| chain | 100 | 208 | 720 | 3 | 6.092e-12 | 14.9 → **14.3** |
| chain | 1000 | 2098 | 7290 | 6 | 2.805e-12 | 152.4 → **146.3** |

Every structural column is identical — mates, rows, free DOF, iterations
and residuals to the digit — and only the timings move.

**A third reading corrects what two readings suggested.** Run **161**
(PR #67's own laptop job, job 101604402802, completed 02:59:51Z, on a
merge of `seat/qa` into `main` at `9d71a38`) ran the same command again:

| topology | N | 157 | 158 | 161 | spread over the fastest |
|---|---:|---|---|---|---|
| grouped | 10 | 2.7 | 2.7 | 2.9 | +7% |
| grouped | 100 | 15.3 | 14.7 | 16.8 | +14% |
| grouped | 1000 | 127.3 | 122.1 | 143.4 | **+17%** |
| chain | 10 | 2.5 | 2.5 | 2.6 | +4% |
| chain | 100 | 14.9 | 14.3 | 20.8 | **+45%** |
| chain | 1000 | 152.4 | 146.3 | 177.3 | **+21%** |

Two samples suggested a 3–4% band. Three show up to **45%**. The first
figure was wrong, and it was wrong in the direction that flatters the
measurement — which is the direction to distrust. Run 161 executed while
the laptop was working through a merge backlog, and a machine that is
also compiling somebody else's OCC tier is not a quiet benchmark host.

**Across all three runs every structural column is bit-identical:** the
same 208 and 2098 mates, 720 and 7290 rows, 5994 free DOF, the same 2, 3
and 6 iteration counts, and residuals matching to every printed digit.

So the rule to carry forward is stronger than a noise band:
**milliseconds from this runner are not comparable between runs at all,
and the deterministic columns are exactly reproducible.** Trend
iterations and residuals; treat a solve time as an order-of-magnitude
sanity check and nothing finer, unless somebody runs it repeatedly on a
quiet machine and reports a median.

That is also why §2 leads with iterations rather than with the halving.
`14 → 3` and `17 → 6` are outside anything this spread can explain; the
`33.8 → 15.3` beside them is real in direction but should not be quoted
as "2.2× faster".

---

## 6. Why a package question needs a log line, not an inference

Round nine asked which display-marked tests newly execute now that
PyOpenGL is installed on the laptop. §7 gives what the runs can say. What
they **cannot** say is whether PyOpenGL is the cause, and the reason is
worth fixing rather than working around:

**The `Environment report` step does not report the environment that
matters.** It prints `python -V`, `jax.devices()` and `OCC.VERSION` — and
nothing about PyQt6, PyOpenGL, CuPy, `osqp`, `hypothesis` or `latexmk`,
which between them gate every skip in §1. So the only available evidence
that a package arrived is a skip line that stopped appearing, and when
the tier was already fully running there is no such line either way.

Reasoning backwards from a skip count is exactly how this seat got the
laptop's skip list wrong in round six
(`docs/hardware-runner-audit-2026-09-06.md` §4, kept in that document as
the argument for `-rs`), and the same shape of error was available again
here.

`docs/draft-workflows/hardware.yml` therefore carries an extended
`Environment report`: one line per optional package, present with its
version or **absent with the import error**, plus `latexmk`'s path.
Seats cannot push under `.github/workflows/`, so applying it is a copy
(`docs/draft-workflows/README.md` has the command). Run under the step's
own `bash -e -o pipefail`, in this sandbox, it prints:

```
PyQt6              present
PyQt6-QScintilla   present
PyOpenGL           ABSENT  (ModuleNotFoundError: No module named 'OpenGL')
CuPy               ABSENT  (ModuleNotFoundError: No module named 'cupy')
osqp               ABSENT  (ModuleNotFoundError: No module named 'osqp')
hypothesis         present 6.167.1
numpy              present 2.4.6
latexmk            ABSENT (not on PATH)
```

and exits 0 — an absent package must not fail the step, which is why the
probe catches its own import errors rather than relying on `python -c`.

Once that is applied, "is PyOpenGL installed on the runner" is a line in
the log rather than an inference, and the same question about CuPy,
TeX Live or anything added later answers itself.


---

## 7. The PyOpenGL question, answered

Run **161** is the first laptop run that contains PR #65's
`tests/test_gl_render_benchmark.py`. It reports:

```
5242 passed, 6 skipped, 1 xfailed in 361.13s
SKIPPED [1] tests/test_gpu.py:51: GPU available — not testing CPU fallback
SKIPPED [1] tests/test_gpu_new.py:296: CuPy not installed
SKIPPED [1] tests/test_gpu_new.py:306: CuPy not installed
SKIPPED [1] tests/test_gpu_new.py:341: CuPy not installed
SKIPPED [1] tests/test_gpu_new.py:399: CuPy not installed
SKIPPED [1] tests/test_gpu_sparse_mate_solver.py:539: osqp is installed here
```

**5041 → 5242 passed, and the skip list did not move.** So, precisely:

- **No display-marked test skips on the laptop, and none fails.** PR
  #65's 44 new tests execute there along with everything else; the +201
  passes are #65, #66, #57 and this branch's own additions.
- **Whether PyOpenGL is what makes that true is still not established**,
  and this run cannot establish it — the display tier was already fully
  running at `4873bb9`, before the install, so there is no set of tests
  that changed state. The honest answer to "which display-marked tests
  newly execute" is **none that this evidence can name**, not "none".

The distinction matters, because the two answers differ if PyOpenGL was
already present. §6's drafted `Environment report` is what converts this
from an argument into a log line, and it is one `cp` away.

The six skips are unchanged for a fourth consecutive run: one inverse GPU
skip, one inverse `osqp` skip, four CuPy. **CuPy is the only package gap
left on that machine.**
