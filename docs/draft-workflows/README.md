# Drafted GitHub Actions workflows

## `hardware.yml` — `--max-worker-restart=0` on `full`'s `-n 8` step, drafted 2026-09-08, not applied. QA's call, Andrew's to apply.

The UI seat (#295) reproduced the `test_ui_shortcuts.py` worker crash
(`docs/flake-register.md`) with a native stack — a use-after-free of a
`QAction` from `findChildren`, ~1 run in 3 under a wide `display`+cloud
`-n 8` mix — and found something more important than the crash itself:
**`pytest-xdist` reruns a dead worker's tests on a surviving worker by
default**, so a run with two workers killed mid-suite still printed
`1256 passed`. The only trace was a `[gwN] node down` line in the log,
easy to miss and never gated on. That is why this crash went unnoticed
for as long as it did, and it is not specific to this one crash — *any*
native-code death on a laptop worker (Qt, Mesa, OCC) currently hides the
same way.

`--max-worker-restart=0` turns that off: a dead worker fails the run
instead of quietly losing its coverage to a rerun elsewhere. Added to
`full`'s "Pure-Python and occ tiers" step only — the one `-n 8` step in
either job; `quick` is untouched per the lead's ask, and the serial
`gpu`/`display`/`latex` step has no `-n` to restart workers on.

**The trade-off, stated plainly, so Andrew can choose with eyes open:**
this makes the flake *visible* rather than fixing it. #295 measured the
crash at roughly 1 run in 3 under the wider mix its reproduction used
(narrower than `full`'s own `not display` selection, so `full` itself
may see it less often — untested on the laptop). At whatever rate it
occurs, **`full` on `main` goes from silently under-reporting to
red at that same rate**, until the root cause (still open — a native
`QAction` lifetime bug, not software GL, not memory) is fixed. A red
`main` push is disruptive; an invisible coverage gap is worse, since
this run's whole job is being the record of what the tree is worth
merging. QA's read: ship it — a loud, intermittent red is a bug the team
can now see and prioritize, where the silent version could not even be
diagnosed until #295's own crash-reproduction effort found it by hand.

## `hardware.yml` — `JAX_PLATFORMS=cpu` on the two `-n 8` steps, drafted 2026-09-08, not applied. QA's call to make, Andrew's to apply.

`-n 8` already found one real bug: `test_gpu_sparse_mate_solver.py`'s two
`backend='dense'` methods JIT-compile through JAX, and eight worker
processes each grabbing a CUDA context at once OOMs the card
(`CUDA_ERROR_OUT_OF_MEMORY`, confirmed 2026-09-07, fixed by marking those
two `gpu`). `test_assembly_solve_backend.py` has the identical shape —
several `backend='dense'` tests, unmarked — and was simply lucky not to
collide yet. Marking tests one at a time as the collisions are found is
chasing symptoms; forcing every worker onto the CPU backend for the two
parallel steps (`quick`'s pure-Python tier and `full`'s pure-Python-and-occ
tier) fixes the whole class at once, for any JAX-touching test whether or
not anyone remembered to mark it `gpu`.

Two lines added, in the existing `env:` block next to `QT_QPA_PLATFORM:
offscreen` on both `-n 8` steps — nothing else in either file changes, and
the serial `gpu`/`display`/`latex` step and the mate-solver benchmark are
untouched, since forcing CPU there would defeat the point of running them
serially on the real card.

**What could not be measured off the laptop, and why it still matters.**
This was drafted in a cloud sandbox with no GPU at all, so `jax.devices()`
already returns `[CpuDevice(id=0)]` by default there — forcing
`JAX_PLATFORMS=cpu` changes nothing observable in that sandbox, which is
exactly why it cannot answer the predecessor note's own condition for
shipping this ("measure whether forcing CPU meaningfully slows those tests
before committing to it, since dense-backend JIT compiles are not free on
CPU either"). What the sandbox *could* confirm: the flag breaks nothing —
`test_assembly_solve_backend.py` under `-n 8` (20 passed, ~6-7s either way)
and the full cloud tier under `-n 8` (5,465 passed, 45 skipped, ~70s either
way) are identical with and without it. **Before applying, run both
`test_assembly_solve_backend.py`'s dense tests and the mate-solver
benchmark on the laptop with and without the flag** — the real question is
how much slower CPU JIT-compilation is than the RTX PRO 2000's, not
whether the flag itself is safe.


Everything in this directory is a **workflow file that is not active**.
GitHub only reads `.github/workflows/`, and no seat can push there: the
credential these sessions hold has no `workflow` scope, so the push is
refused outright and the contents API returns 404. A workflow change
therefore arrives in two steps — a seat drafts the file here and Andrew
copies it into place.

```bash
git pull
cp docs/draft-workflows/<file>.yml .github/workflows/<file>.yml
git commit -am "<file>.yml: <what changed>"
git push
```

**Each file here is byte-for-byte what the live file should contain.**
Nothing is added, no banner, no marker — copy it and it is correct. That
rule is the point of this README, and it is here because it was broken
once: the first drafted `ci.yml` carried its explanation as a comment
block at the top of the YAML, Andrew copied the file as instructed, and
the live `.github/workflows/ci.yml` has read *"DRAFT — NOT ACTIVE …
GitHub does not see this copy"* ever since. Harmless — they are comments
— but a live workflow that announces it is inactive is exactly the kind
of thing somebody believes at 2am. The explanation belongs in this file
or in the PR body; never inside the YAML.

---

## `ci.yml` and `hardware.yml` — drafted 2026-09-07, not yet applied. Quota-driven.

The account's hosted-runner minutes for the month ran out mid-round:
`ci.yml` runs #294 and #295 failed in 3 and 39 seconds each, which is
the quota refusing to start a job, not a code failure (confirmed against
the Actions API — every run from #269 on, 2026-09-07T14:38:44Z onward,
fails or cancels within seconds). Andrew raised the account's cap once
already, then decided the layout below: move everything but gitleaks
onto the laptop, under `pytest-xdist`, rather than pay for more hosted
minutes next month too.

**`ci.yml`** keeps one job: `secrets` (gitleaks), on `pull_request` and
`push` to `main`, with the same `concurrency` block as before. Nothing
else runs hosted any more — no lint, no pure-Python tier, no `occ`.
**Python 3.11 is dropped project-wide**, not merely unhosted — a second,
same-day decision from Andrew: the laptop is now the only test machine
and it has one 3.12 conda env, so `setup.py`'s `python_requires` is
`>=3.12` and every 3.11 claim in the tree is corrected in this PR.

**`hardware.yml`** gains a second job, split by event, both pinned at
`-n 8` (Andrew's laptop has 14 cores and works on it at the same time —
never `-n auto`):

- **`quick`**, `pull_request` only: `ruff check .`, then the pure-Python
  tier (`not occ and not gpu and not display and not latex`) under
  `-n 8`. What `ci.yml`'s `python` job used to do.
- **`full`**, `push` to `main` only: the environment manifest check,
  `ruff`, then the pure-Python **and** `occ` tiers together under `-n 8`
  (`occ` needs no GPU, so it shares CPU workers fine), then the
  `gpu`/`display`/`latex` tiers **serially** — a GL widget test or a
  CUDA test does not get to share the one card across eight worker
  processes — then the assembly mate-solver benchmark, unchanged.

Both keep the existing per-commit `concurrency` group and the
`paths-ignore` list (`docs/**`, `**/*.md`, `LICENSE`, `.gitignore`,
`.gitleaksignore`).

**Prerequisites landed in the same PR**: `pytest-xdist` added to the
`dev` extra in `setup.py` (this repo has no `pyproject.toml` — the task
that specified this named the wrong file) and to
`tests/hardware_manifest.py::LAPTOP` as an enforced package, so a
missing `xdist` fails the job loudly instead of silently falling back to
several-times-slower serial.

**Measured, from today's runs and a local `-n 8` check** (this sandbox
has 4 cores, not 8, so it oversubscribes rather than matches Andrew's
machine — see the PR body for the full numbers): collected counts of
4,759 (`quick`), 4,863 (`full`'s parallel invocation) and 27 (`full`'s
serial invocation) out of 4,890 total; identical pass counts between a
serial and a `-n 8` run of the pure-Python tier, so nothing here is
order- or fixture-sharing-dependent; roughly 2x wall-clock even
oversubscribed on 4 cores.

**The trade-off, stated plainly:** a PR's own CI no longer runs on
GitHub's hosted runners at all except gitleaks. Every gate that used to
be a hosted guarantee is now a claim about one machine that is
frequently offline or queued (`docs/hardware-runner-audit-2026-09-06.md`).
Applying both:

```bash
cp docs/draft-workflows/ci.yml .github/workflows/ci.yml
cp docs/draft-workflows/hardware.yml .github/workflows/hardware.yml
pip install -e '.[dev]'   # picks up pytest-xdist
```

**Known follow-up, not done here:** `tests/test_coverage_ownership_map.py
::TestTheTiersAreWhatTheDocumentsClaim::test_the_cloud_tier_matches_the_workflow`
and `scripts/coverage_report.py`'s `TIER_MARKERS['cloud']` still read the
selection string out of `.github/workflows/ci.yml`'s (now-removed)
`python` job. They still pass today because the live file is untouched,
but the moment these two drafts are applied, that test goes red and
`--tier cloud` stops mirroring anything real — both need to point at
`hardware.yml`'s `quick` job instead, in the same round these are
applied.

## `hardware-display.yml` — drafted, not applied. Andrew's decision.

A separate, manually triggered job that runs the `display`-marked tests
against Andrew's **logged-in desktop session** rather than under
`QT_QPA_PLATFORM=offscreen`.

Why it exists: `kenforma/ui/gl/viewport.py` is 378 statements at 7.7%,
the largest hardware-gated module in the tree, and the existing hardware
job cannot reach it. Offscreen Qt gives a surface but no NVIDIA GL
context, so the viewport's draw path stays unexecuted on the one machine
that could execute it.

Why it is still a draft: the round-six decision was that the existing
hardware job **stays** offscreen, and this job drives the GPU on a live
desktop. That is Andrew's call, not a QA commit. Before activating it:

1. **`workflow_dispatch` only**, deliberately — no `push` or
   `pull_request` trigger. It should run when a human asks, not on
   every merge.
2. **`DISPLAY` must match the real session.** `:0` is the common case;
   `docs/self-hosted-runner.md` §2 says to check `echo $DISPLAY` in a
   terminal on the laptop first, because it may be `:1`. A wrong value
   makes every test skip again, quietly — which is the failure mode this
   job exists to remove, so the verify step turns it into a loud one.
3. **Wayland.** If the desktop is Wayland-only, `:0` may not exist. The
   fallback is `xvfb-run`, which gives Mesa software GL — that exercises
   the shader compiler but not the NVIDIA driver, which is most of the
   point. Prefer the real session.
4. **It will open windows on Andrew's desktop while it runs.**

Marker note: `-m display` selects the tests that need a Qt/GL stack, but
some of them skip further on `_GL_AVAILABLE`, a PyOpenGL + PyQt6 probe.
A green run does not by itself prove the GL path executed, so the verify
step prints the probe's answer before the suite runs and the log says
which of the two happened.
