# Self-hosted GitHub Actions runners (the laptop and the cloud GPU)

**Purpose:** run the tests that need NVIDIA CUDA, OpenGL, a Qt display, or
conda `pythonocc-core` on real hardware, reporting results as CI checks on
every PR. GitHub's hosted runners have none of those, which is why 70 tests
currently skip in the cloud.

**Machine:** the Linux laptop with the NVIDIA GPU, `kenforma-801` conda env
(Python 3.12, pythonocc-core 8.0.1.2, `jax[cuda12]`). The runner runs as your
normal user, never root, and checks the repo out into its own work directory
so it never touches `~/kenforma`. `hardware.yml` quick can also run on the
GCP cloud GPU VM `kf-runner-gpu-1` (always-on T4, Andrew 2026-11-28);
`kf-runner-gpu2` is an L4 and is dual-role, gate and quick (Lead 2 GO 2026-09-29 10:46 CT;
the OCC jobs of the three test tiers, section 0.1). Their setup is section 5.
The GCE CPU VM `kf-runner-cpu-1` is the second gate runner and also takes
`hardware.yml` quick and fem (section 0). `kf-runner-gate-3` and
`kf-runner-gate-4` are dual-role GCE runners (gate + quick; `kf-hw-quick`
re-added 2026-11-01 after conda PATH + display libs). `kf-runner-l4-1`
is a new GCP L4 for hardware quick (`cloud-gpu`, `l4`, `gpu-cloud`,
`kf-hw-quick`; never `gpu` or `kf-fem`).

**How it is actually run:** the laptop runner is registered as `aduggleby`
and launched by hand with `./run.sh` in a terminal rather than as a
service. It is online only while that terminal is open; a job that
arrives while it is offline waits as a pending check. Section 1.3 below is
the optional service install if that ever becomes a nuisance. Labels are
edited on the runner's page on GitHub without re-registering (section 5.4).

## 0. Runners and labels

GitHub gives a job to any online runner that carries every label in its
`runs-on`, compared case-insensitively. `tests/test_runner_labels.py`
(`RUNNERS`) pins this table against the workflows; keep the two in step.

| Runner | Machine | Custom labels | Takes |
|---|---|---|---|
| `aduggleby` | the laptop | `gpu`, `kf-laptop` | `hardware.yml` laptop-display and quarantine. Never `kf-hw-full` (that is kf-runner-gpu-1 only). Never `kf-fem` (fem stays on cpu-1). |
| `kf-runner-gpu-1` | always-on T4 (Andrew 2026-11-28; GCP, zone `us-central1-b`, project `neon-partition-509821-r1`; section 5) | `cloud-gpu`, `t4`, `kf-hw-quick`, `kf-hw-full`, `cpu` | `hardware.yml` full and quick, plus `ci.yml` / checkpoint jobs that ask for `cpu`. Full may briefly queue behind a cpu job. `start-t4` starts it when full is queued. fem stays on cpu-1; MOOSE on gpu-1 is a later follow-up. |
| `kf-runner-gpu2` | GCP L4 `g2-standard-16` (section 5), 12 GB swap since 2026-09-28 | `cloud-gpu`, `t4`, `kf-occ-gate`, `kf-hw-quick` (applied by Andrew) | the tier OCC jobs (`pr-tier.yml`, `checkpoint.yml`, `release.yml`), `hardware.yml` quick (Lead 2 GO 2026-09-29 10:46 CT), and `render-benchmark.yml` (workflow_dispatch only), one job at a time; never full or fem (no MOOSE) |
| `kf-runner-l4-1` | GCP L4, added 2026-10-31; bootstrap `ci/bootstrap_gpu_cloud_runner.sh` | `cloud-gpu`, `l4`, `gpu-cloud`, `kf-hw-quick` (**never `gpu` or `kf-fem`**) | `hardware.yml` quick; never full, fem, the gate or ci |
| `kf-runner-cpu-1` | GCE `e2-standard-8` (8 vCPU, 32 GB, no GPU), added 2026-09-28; xvfb, xcb and Mesa installed | `kf-occ-gate`, `kf-hw-quick`, `kf-fem` (registered first as `kf-occ-gate-staging`, see below) | the tier OCC jobs, `hardware.yml` quick (Lead 2, 2026-09-28 14:08 CT) and fem (only `kf-fem` runner, 2026-11-01), one job at a time; never full |
| `kf-runner-gate-3` | GCE VM (spec: e2-standard-8, 32 GB, no GPU, Ubuntu 24.04; Lead 2 GO 2026-09-29 06:43 CT; `kf-hw-quick` re-added 2026-11-01) | `kf-occ-gate`, `kf-hw-quick` | the tier OCC jobs and `hardware.yml` quick, one job at a time; never full, fem or ci |
| `kf-runner-gate-4` | same as `kf-runner-gate-3` | `kf-occ-gate`, `kf-hw-quick` | the tier OCC jobs and `hardware.yml` quick, one job at a time; never full, fem or ci |
| `kf-runner-quick-5` | GCE VM, quick-only (plan: e2-standard-16, 64 GB, no GPU, Ubuntu 24.04; Lead 2 GO 2026-09-29 10:46 CT) | `kf-hw-quick` only (registered first as `kf-hwq-staging`) | `hardware.yml` quick only, one job at a time; never the gate, full, fem or ci |
| `aduggleby-cpu-2` | the laptop, second runner | `cpu` | `ci.yml` |
| `kf-runner-cpu-2` | GCP CPU VM | `cpu`, `kf-hw-quick` | `ci.yml` and `hardware.yml` quick |

Every runner also has the defaults `self-hosted`, `Linux`, `X64`.

`kf-occ-gate` goes on `kf-runner-gpu2`, `kf-runner-cpu-1`,
`kf-runner-gate-3` and `kf-runner-gate-4` only, the gate runners. Each is
one runner registration, so each runs one gate job at a time; as many
PRs' gates can run at once as gate runners are idle, one per runner.
Andrew applied it on gpu2 on 2026-09-27, and only Andrew changes it.
No `ci.yml` or `hardware.yml` job asks for it, and
`bash ci/runner_kind.sh occ-gate` fails on any other runner
(tests/test_runner_labels.py, tests/test_runner_kind.py).
There is no per-PR full-OCC gate any more and no `full-occ` label: the
OCC work is split into the three tiers of section 0.1 (Lead 2,
2026-09-28 20:52 CT; tests/test_occ_gate_workflow.py pins the shared
machinery).

`kf-runner-cpu-1` (2026-09-28) carries `kf-occ-gate` and, since Lead
2's order of 2026-09-28 14:08 CT, `kf-hw-quick`: no `cloud-gpu`, `t4`,
`gpu` or `cpu`, so hardware quick and the gate can reach it, full and
the ci jobs cannot. `ci/runner_kind.sh` maps it by name with the same
DMI check as the GPU VMs (`Google Compute Engine`) and writes
`KF_RUNNER_KIND=cloud-gpu`, so the gate and quick there skip the same
tests as on the GPU VMs. Any other request on it (`laptop`, i.e. full,
or `cloud-gpu`) fails the step with `runner kf-runner-cpu-1 takes only
quick (ci/runner_kind.sh) and the occ gate`. xvfb, xcb and Mesa are
installed there, so quick's probe step fails the job on cpu-1 instead
of warning and skipping the display tier. Quick also needs the
micromamba OCC env at `~/.cache/kf-occ-envs` (the same cache the occ-gate
tier jobs already keep on cpu-1). `ci/preflight_conda.sh` reuses a
finished env or creates one from `ci/occ-gate/occ-8.0.1.2.lock`. No
hand-made `kenforma` conda env.
cpu-1 was provisioned at about 11:45 CT that day (QA block
`/workspace/runner_spec/cpu1_quick_provision.md` on the QA box). Andrew registers it with the temporary label
`kf-occ-gate-staging`, which no workflow asks for, so nothing lands on
it until this table and the pins say it may. After that PR merges,
Andrew swaps `kf-occ-gate-staging` for `kf-occ-gate` on the runner's
page (section 5.4 shows where), and QA dispatches one gate on it as the
smoke test before real work goes there.

`kf-runner-quick-5` (Lead 2 GO 2026-09-29 10:46 CT) is a quick-only GCE VM: the
default labels plus `kf-hw-quick`, nothing else. `ci/runner_kind.sh`
maps it to `cloud-gpu` for quick (no argument) and fails `occ-gate`,
`laptop` and `cloud-gpu` on it with `runner kf-runner-quick-5 takes only
quick`. Andrew registers it with `kf-hwq-staging` (no workflow asks for
it) and swaps that for `kf-hw-quick` once this table and the pins are on
main. Quick self-provisions the micromamba env at `~/.cache/kf-occ-envs`
(same as the occ-gate tier jobs). It needs xvfb/xcb/Mesa. Plan and blocks:
`/workspace/runner_spec/hw-runner-plan.md` on the QA box.

`kf-runner-gate-3` and `kf-runner-gate-4` (Lead 2 GO 2026-09-29 06:43 CT,
`kf-hw-quick` re-added 2026-11-01 after conda PATH + display libs) are
GCE VMs: the default labels plus `kf-occ-gate` and `kf-hw-quick`.
`ci/runner_kind.sh` accepts them for quick (no argument) and `occ-gate`
and writes `KF_RUNNER_KIND=cloud-gpu` (by design on GCE CPU runners);
`laptop` and an explicit `cloud-gpu` fail on them with
`runner kf-runner-gate-N takes only quick ... and the occ gate`.
Like cpu-1, Andrew registers each with `kf-occ-gate-staging` and swaps it
for `kf-occ-gate` once this table and the pins are on main; QA then
dispatches one gate on it as the smoke test. The machine spec and an
idempotent setup script are on the QA box under `/workspace/runner_spec/`.

`kf-runner-gpu2` is dual-role since Lead 2 GO 2026-09-29 10:46 CT: one runner
registration and one service, labels `kf-occ-gate` and `kf-hw-quick`
(pinned in tests/test_runner_labels.py), no full or ci label (`gpu`,
`cpu`). It runs one job at a time, a gate or a quick. With gate-3 and
gate-4 live there are four gate runners for a measured peak of three
concurrent gates (2026-09-29), and gpu2 is the slowest of them, so it
mostly drains quick. It was gate-only from 2026-09-28 (Andrew removed
`kf-hw-quick`) until this change. `ci/runner_kind.sh` already accepts
quick on gpu2; nothing there changed. `kf-runner-cpu-1`
also keeps `kf-hw-quick` (see above). The tier OCC jobs keep their micromamba envs in
`~/.cache/kf-occ-envs` under the runner user (the home comes from the
password database), outside `_work`; the gate creates it and reports
infra if that path lands inside `$RUNNER_WORKSPACE` or `_work`. It
keeps the 2 newest lock envs and refuses to create one when that
path's filesystem has under 20 GB free.

- full asks for `[self-hosted, linux, kf-hw-full]`. That label is on
  `kf-runner-gpu-1` (always-on T4) only. **Never put `kf-hw-full` on
  `aduggleby`.** **Never put `kf-hw-full` on `kf-runner-gpu2`** (it
  also carries `t4`). **Never put `gpu` on `kf-runner-gpu-1` or
  `kf-runner-gpu2`.** `bash ci/runner_kind.sh full` allows only
  `kf-runner-gpu-1`.
- laptop-display asks for `[self-hosted, linux, kf-laptop]`. aduggleby
  only. Manual-only per Andrew 2026-11-21: `workflow_dispatch` when a
  laptop proof is truly needed. continue-on-error: advisory and
  non-gating (Lead 2, 2026-10-02: nothing gates on laptop timing). It
  does not block full.
- quick asks for `[self-hosted, linux, kf-hw-quick]`: the cloud
  pool (`kf-runner-cpu-1`, `kf-runner-gate-3`, `kf-runner-gate-4`,
  `kf-runner-cpu-2`, `kf-runner-l4-1`, `kf-runner-gpu2`,
  `kf-runner-gpu-1`, `kf-runner-quick-5`). Not the laptop. Its first
  step, `bash ci/runner_kind.sh`, sets `KF_RUNNER_KIND=cloud-gpu` from
  the runner name. A Preflight conda step then reuses or creates the
  micromamba env at `~/.cache/kf-occ-envs` (same cache-key as the
  occ-gate tier jobs: `ci/occ_gate.py` ENV_LAYOUT plus
  `ci/occ-gate/occ-8.0.1.2.lock`). No named `kenforma` conda env.
  It fails only if provisioning fails or `OCC.VERSION` is `< 8`.
  Under `cloud-gpu`, `tests/conftest.py` skips tests
  marked `timing` and the `real_display_focus` group, each with a
  reason starting `KF_RUNNER_KIND=cloud-gpu:`. The `gpu` tier skips on
  every cloud-gpu runner except `kf-runner-gpu-1` (T4 full). Reviewed
  skip allowlist: `ci/t4_skip_allowlist.txt`.
- fem asks for `[self-hosted, linux, kf-fem]`. `kf-fem` means
  MOOSE+gmsh are installed. It is on `kf-runner-cpu-1` only
  (2026-11-01). Do not put `kf-fem` on the laptop, `kf-runner-l4-1`,
  `kf-runner-gpu2`, `kf-runner-gpu-1`, `kf-runner-quick-5`,
  `kf-runner-cpu-2`, gate-3 or gate-4 until those machines have
  MOOSE. A preflight step fails the job (it does not skip) if MOOSE
  or gmsh is missing.
- `ci.yml` asks for `[self-hosted, linux, cpu]`. `kf-hw-quick` never goes
  on the laptop's `aduggleby-cpu-2`. Cloud `kf-runner-cpu-2` carries
  both. The always-on T4 `kf-runner-gpu-1` also carries `cpu` (Andrew
  2026-11-28), so idle gpu-1 takes ci.yml/checkpoint jobs; full may
  briefly queue behind a cpu job. gate-3/gate-4 carry the gate and
  quick, not `cpu`. `hardware.yml` `start-t4` also asks for
  `[self-hosted, linux, cpu]` so a queued full can start gpu-1
  (section 5.6).

**Owner:** QA seat maintains this document and the workflows that target the
runner. Andrew does the one-time install below because it needs a browser
login and sudo.

## 0.1 Three test tiers

Andrew's test plan of 2026-09-27 12:10, approved in Lead 2's order of
2026-09-28 20:52 CT, pin raised 2026-10-21. One pythonocc-core version: **8.0.1.2**
(`ci/occ-gate/occ-8.0.1.2.lock`; 7.9.3 is gone). The knobs are in
`ci/tiers.conf`.

What the PR tier compares: base is main's tip when the select job
starts (one sha, recorded). The head side is the PR head merged onto
that same sha inside the job (`ci/occ-gate/merge.sh`), not the raw
head, so a PR that is behind main is not blamed for main's fixes. The
cpu preflight tries the merge first; a conflict is NOT RUN and a gate
runner is never asked. The summary gives the merge sha, its two
parents, its tree and a one-line repro (`git checkout --detach <main>
&& git merge --no-ff --no-edit <head>`, which gives the same tree).

| Tier | Workflow | When | What | Runner |
|---|---|---|---|---|
| PR | `pr-tier.yml` | every ready PR that touches `hardware.yml`'s path list; a push re-runs it | the affected `-m occ` test files, their 1-hop import neighbours and the fixed smoke set, on the PR head merged onto the pinned main; the no-OCC shard | select, no-OCC and report on `cpu`, OCC on `kf-occ-gate` |
| Hardware full | `hardware.yml` `full` | push to `main`, nightly 09:00 UTC (03:00 America/Chicago during CST), `workflow_dispatch`, or the `hw-full` label | gpu-1 L4 tier (pure+occ, serial GPU/display, xvfb, mate benchmark). Timing, latex, real-display focus and the #3458 session-GL nodes are `laptop-display`. | `kf-hw-full` (kf-runner-gpu-1 only) |
| Laptop display | `hardware.yml` `laptop-display` | `workflow_dispatch` only (Andrew 2026-11-21; run when a laptop proof is truly needed) | real X, TeX, timing bounds; continue-on-error; advisory and non-gating (Lead 2, 2026-10-02: nothing gates on laptop timing) | `kf-laptop` (laptop) |
| Quarantine report | `hardware.yml` `quarantine` | `workflow_dispatch` only (Andrew 2026-11-21; run when a laptop proof is truly needed) | `-m quarantine` as real tests (`KENFORMA_QUARANTINE_REPORT=1`); reports, does not block | `gpu` (laptop) |
| Checkpoint | `checkpoint.yml` | main, every `CHECKPOINT_EVERY_MERGES` (5) merges, and nightly at 08:17 UTC if anything landed | full `-m occ` and the full quick suite (hardware quick's markers, whole tree) | `kf-occ-gate` and `kf-hw-quick` |
| Release | `release.yml` | dispatch on the candidate before any tag or public release; a `v*` tag | the FULL suite, every test and every marker (`--run-scale` included), on 8.0.1.2, judged absolutely by `ci/release_judge.py`; a skip is red unless `ci/release_skip_allowlist.txt` lists it | `kf-occ-gate` (occ + pure), the laptop (`gpu`), `cpu` (no-OCC shard, judge) |
| Probe | `probe.yml` | `workflow_dispatch` only (Andrew 2026-11-23; no push/PR/schedule) | serial 6-cell DPI/font pytest (`box`/`dv` × 96/120/144), default `-p no:xdist`, `-n` capped at 4 | `kf-hw-quick` (Google pool; never the laptop) |

Hardware full (`fail` mode) requires `OCC.VERSION` to equal
`ci/tiers.conf` `OCC_VERSION` (8.0.1.2). Rebuild `kenforma-801` on each
runner from `ci/occ-gate/occ-8.0.1.2.lock` (section 5.3). quick only
warns on a mismatch.

**Merge requirement:** terminal green `ci`, `hardware` quick and
`pr-tier` (OCC 8.0.1.2) on the PR head (`ci/check_pr_body_ci.py` checks
the PR body's `## CI` table for all three; `--docs-only` waives
`hardware` and `pr-tier`). `hw-full` is not a per-PR gate: it runs on
push to `main`, nightly at 09:00 UTC (03:00 CST), `workflow_dispatch`, or when
someone adds the `hw-full` label (section 3.2). Stale PR hardware
runs cancel (`hw-<number>`). Main and nightly do not. See
`docs/team-plan.md` (CI / merge bar, 2026-10-31) and
`docs/ci-quarantine.md`.

**PR tier.** The select job (cpu) pins the PR head and main's tip,
checks out that main and merges the head onto it with
`ci/occ-gate/merge.sh` (the occ gate's deterministic merge from #2794:
fixed identity, the head's committer date, so the same parents give the
same sha). A conflict is NOT RUN (a red `pr-tier` check run and a sticky
comment) before a gate runner is asked for. The occ job rebuilds the
same merge on the gate runner and refuses (INFRA) if the sha or tree
differ, so the head side is the head merged onto the pinned main, never
the raw head and never `refs/pull/N/merge` (GitHub rebuilds that
asynchronously). `ci/affected.py` diffs that merge against its
first parent (main) and selects: changed test files; tests importing a changed
module (re-exports through `__init__` followed to the defining module,
so a package `__init__` is not a hub); tests naming a changed file's
basename; tests a `ci/affected_map.txt` rule maps a non-Python file to;
the tests one import hop further out (`PR_TIER_NEIGHBOUR_HOPS`); and
`ci/pr_tier_smoke.txt`. Files without an `occ` test are dropped. The
selection is printed with a reason per file in the job summary and the
sticky comment. Failures are rechecked on main: one that also fails
there is `baseline`, not red. A smoke file with no passed test on the
head is red. The occ job's last step turns the job red on a FAIL or
INFRA verdict (TIMEOUT and a teardown hang are INFRA) or on no summary,
as #2817 does for the occ gate; PASS and incomplete stay green. The
sticky comment and check run are posted first either way.

*No-OCC shard* (Lead 2, 2026-09-29 06:26 CT). Tests that skip wherever
pythonocc-core is installed pin the no-OCC path (a loud refusal, an
empty result, no leaked ImportError); no occ runner can run them.
`ci/no_occ_tests.txt` lists them (15 today) and `ci/no_occ_shard.py run`
runs exactly that list in a Python-only job venv (`ci/fetch_python.sh`,
`pip install -e '.[dev]'`, no conda, no pythonocc; it refuses if `OCC`
imports) on a `cpu` runner, never a gate runner. Every listed test must
PASS: a skip, failure or missing id is red. `ci/no_occ_shard.py find`
is the static definition the list is pinned against
(`tests/test_no_occ_shard.py`): `skipif(<OCC name>)` on the test or its
class, `if <OCC name>: pytest.skip(...)` in its body, or `pytest.skip`
in the `else` of a successful `import OCC...`. The PR tier runs it on
the merge (job `noocc`; a red shard makes the `pr-tier` check red), and
the release tier's judge reads its JUnit as shard `noocc`.

Pins: `tests/test_pr_tier.py`, `tests/test_no_occ_shard.py`.

**Checkpoint.** Each push to main runs a `decide` job that finds the
newest checkpoint run whose OCC job started (Actions API) and counts
`git rev-list --first-parent` merges since its sha. Nothing is stored
on main. On a red checkpoint `ci/checkpoint.py bisect` runs the failing
tests on the merges since the last green checkpoint, names the culprit
PR, and prints the `ci/affected_map.txt` line the PR tier was missing.
Add that line in a follow-up PR. Pins: `tests/test_checkpoint_tier.py`.

**Release.** Dispatch `release.yml` on the commit to be tagged and tag
only once it is green. It needs the laptop online (GPU, latexmk, TeX
Live). Andrew's ruling (Lead 2, 2026-09-29 05:33 CT): release "goldens"
means the FULL Kenforma test suite. Three shards on pythonocc-core
8.0.1.2 (`ci/occ-gate/prep.sh`), all with `--run-scale`, plus the no-OCC
shard without it:

| Shard | Runner | Selection |
|---|---|---|
| occ | `kf-occ-gate` | `-m occ` through `ci/occ-gate/run.sh` (side + gap-fill) |
| pure | same job, after occ, offscreen Qt | `not occ and not (display or gpu or latex or timing or xdist_group)` |
| laptop | the laptop (`gpu`), serial, one xdist worker (as `hardware.yml` full's serial tier) | `display or gpu or latex or timing or xdist_group` |
| noocc | `cpu`, Python-only job venv, no pythonocc | exactly `ci/no_occ_tests.txt` (`ci/no_occ_shard.py run`); each must pass |

Before the occ side, each job installs the `ui` extra and
`ci/release_extras.txt` (pypdfium2, cairosvg, pypdf, osqp, jax 0.10.0;
the laptop adds `jax[cuda12]`) into its job venv, because occ tests need
them too. The occ job also runs `ci/release_tools.sh`: gitleaks 8.28.0
(the tarball and sha256 `ci.yml`'s secret scan pins, checked before
extraction) and the LibreDWG CLI (`dxf2dwg`, `dwg2dxf`, `dwgread`) from
conda-forge `libredwg` 0.11.3876, created from `ci/release-libredwg.lock`
(explicit URLs, each with its md5) in its own env with the micromamba
`prep.sh` installed. A conda lock is reproducible without a compiler on
the runner; a from-source build of a GNU release would need one. After the occ side, the occ job writes a `--collect-only`
manifest of the whole suite. Every marker in `pytest.ini` is either routed by these expressions
or named as non-routing, and every marker combination lands in at least
one shard (`tests/test_release_tier.py`). display goes to the laptop
because a GCE runner (`KF_RUNNER_KIND=cloud-gpu`) skips the tests that
need a real desktop session. The judge job reads every
shard's JUnit and is red on: any failure or error; a skip not on the
allowlist; a stale allowlist entry; a collected test that no shard ran;
a missing or empty shard or manifest. A test collected by two shards
(an `occ and display` test: occ side and laptop) counts as skipped only if every shard that
collected it skipped it. `ci/release_pinned_outputs.txt` (byte and hash
pins) is reported per file as its own subset, by the same rules.

*Skip allowlist* (`ci/release_skip_allowlist.txt`; Lead's rulings of
2026-09-29 06:13 CT). Permanent entries are `nodeid-pattern | category |
reason | owner`: `by-design` (the test skips itself on purpose; each
seeded one was checked against its skip condition) and `occ-8.0.1-gap`,
allowed **only** when the 8.0.1 wrapper provably lacks the API. Its
reason cites the missing `OCC.Core.<module>.<name>` and the judge
refuses one that does not. Waivers, in their own section at the end,
are `nodeid-pattern | category | reason | @handle-or-seat | #issue`:
`red-waiver` (the API exists and our code or test is the gap) and
`lead-waiver` (a skip Lead waived). Each needs an owner and an **open**
issue: the judge job reads the issue state with `GITHUB_TOKEN`
(`permissions: issues: read`) and is red if the issue is closed, if a
waiver has no issue, or if the state cannot be read (an API or network
error is `cannot verify`, never a pass). A missing package or tool
(PyQt6, pypdfium2, cairosvg, pypdf, osqp, jax, gitleaks, LibreDWG) is
never listed: the release env installs it. Nor is a no-OCC-only test:
the no-OCC shard runs it, so it must pass. An entry that matches no collected test, or a
test that no longer skips, is **red** (stale): the allowlist must shrink
as gaps close, so a fixed gap cannot quietly keep its waiver and a
renamed test cannot keep a waiver meant for another. A PR that removes
or adds an entry says why in its body. Pins: `tests/test_release_judge.py`
(the judge, its mutants, and the shipped allowlist's format and counts).

Seed: 33 entries (56 before the no-OCC shard took the 15 no-OCC tests
and #2780 put the micro_turbojet fixture in the tree; 40 before G17
closed the seven CAF-colour red-waivers). `occ-8.0.1-gap` 25, all citing
`OCC.Core.XCAFDoc.XCAFDoc_GeomTolerance` (8.0.1 raises
`ClassNotWrappedError`, no `Set`; every one of the 25 tests gates on
`geom_tolerance_available()`). `by-design` 7: six drawing-view pairs
(each view's other half covers it) and the unbound-face pin (its bracket
fixture always binds, so it never runs; open item). `red-waiver` 0:
G17 (#2856 / #2857) closed the CAF-colour skips — consume asks
`GetColor` per face (ColorTool has no `GetShapes`) and the STEP
byte gate accepts `DRAUGHTING_PRE_DEFINED_COLOUR`. `lead-waiver` 1:
the bladerow compressor BRepCheck (#2858, OCC seat). The
micro_turbojet waiver (#2548) is gone: the test now runs on the
fixture #2780 added.

*Runtime estimate* (from measured runs; the full release has not run
yet). About an hour on a gate runner per release is accepted (Lead,
2026-09-29 06:13 CT); releases run only on dispatch or a `v*` tag. occ shard: about 22 min for 2547 `-m occ` tests at `-n 4` on gpu2
(checkpoint gate 36546048072, 1316 s), about 25-27 min with prep and the
gap-fill. pure shard: hardware quick's pure tier ran 23773 tests in 492 s at
`-n 8` on gpu2 (run 36542721755), so about 16-20 min at `-n 4` with the
scale ladder. The occ job runs both in sequence, about 45-50 min
(timeout 150). Laptop shard, in parallel: the serial GPU/display/latex
tier measured about 22 min (dispatch 36308098077), plus the timing
tests,
plus the 8.0.1 env build on first use; it currently hangs to its 60 min
cancel on the laptop, and the release cannot go green until that is
fixed. No-OCC shard, in parallel on `cpu`: about 2-4 min (venv from the pip
cache; the 15 tests take about 4 s). Judge: under 1 min. Wall clock: about 50-60 min, holding one gate
runner for most of that hour.

Pins: `tests/test_release_tier.py`, `tests/test_release_judge.py`.

---

## 1. One-time install (about 10 minutes)

### 1.1 Get the registration commands from GitHub

1. Open `https://github.com/Kenforma-foundation/kenforma/settings/actions/runners`.
2. Click **New self-hosted runner**, pick **Linux** and **x64**.
3. GitHub shows a block of `curl`, `tar`, `./config.sh`, `./run.sh` commands
   with a registration token baked in. The token is valid for one hour and is
   only usable for registering a runner. It is not a repo access token; it is
   fine to paste into a terminal, and it must not be committed anywhere.

### 1.2 Run them, with two changes

Run the commands GitHub gave you from your home directory, as your normal
user. Make these two changes:

- Give the runner a name and labels on the `config.sh` line so workflows can
  target it. Append `--name aduggleby --labels gpu,kf-fem --unattended`
  (section 0).
- Do **not** run `./run.sh` at the end. That runs the runner in the foreground
  in your terminal; step 1.3 installs it as a service instead.

The result looks like this (version number and token will differ; use the
ones GitHub shows):

```bash
cd ~
mkdir actions-runner && cd actions-runner
curl -o actions-runner-linux-x64-2.3xx.x.tar.gz -L \
  https://github.com/actions/runner/releases/download/v2.3xx.x/actions-runner-linux-x64-2.3xx.x.tar.gz
tar xzf ./actions-runner-linux-x64-2.3xx.x.tar.gz
./config.sh --url https://github.com/Kenforma-foundation/kenforma --token <token from GitHub> \
  --name aduggleby --labels gpu,kf-fem --unattended
```

`--unattended` accepts the defaults for runner group (Default) and work
folder (`_work`).

### 1.3 Install it as a service (optional; currently launched by hand)

```bash
cd ~/actions-runner
sudo ./svc.sh install $USER
sudo ./svc.sh start
sudo ./svc.sh status
```

The runner now starts on boot and restarts if it crashes. Back on the
GitHub runners page it should show **Idle** with a green dot.

### 1.4 Stop the laptop from sleeping on AC

A sleeping laptop is an offline runner. PRs opened while it is asleep show
the hardware check as pending until it wakes; nothing breaks, but it delays
merges. On GNOME: Settings → Power → set **Automatic Suspend** to off when
plugged in. Lid close on AC can stay whatever you prefer; if you want jobs to
run with the lid closed, set `HandleLidSwitchExternalPower=ignore` in
`/etc/systemd/logind.conf`.

### 1.5 Repo setting

On `https://github.com/Kenforma-foundation/kenforma/settings/actions`, under
**Fork pull request workflows**, leave approval required. The repo is
private, so this is belt-and-braces: nobody outside the collaborator list
can run a workflow on your laptop.

---

## 2. What a workflow that uses it looks like

The runner service does not source your `.bashrc`, so conda has to be
activated explicitly in each job. The QA seat will land the real workflow;
this is the shape, and it is enough to smoke-test the install.

```yaml
# .github/workflows/hardware.yml
name: hardware
on:
  pull_request:
  push:
    branches: [main]

jobs:
  laptop:
    runs-on: [self-hosted, linux]
    timeout-minutes: 30
    steps:
      - uses: actions/checkout@v4
      - name: Activate conda env and run the suite
        shell: bash
        env:
          QT_QPA_PLATFORM: offscreen
        run: |
          eval "$(conda shell.bash hook)"
          conda activate kenforma
          python -m pip install -e . -q
          python -c "import jax; print(jax.devices())"
          python -m pytest tests -q --tb=short
```

`conda shell.bash hook` works as long as the `conda` command is on the
runner's PATH, which it is when `run.sh` is launched from a terminal where
conda is initialised. If a job reports `conda: command not found`, replace
that line with `source <conda base>/etc/profile.d/conda.sh`, where
`conda info --base` prints the base path.

**Display note.** `QT_QPA_PLATFORM=offscreen` lets Qt widget tests run
without a window but gives them no NVIDIA OpenGL context. The GL viewport
tests need a real session. Two options, in order of preference:

1. Run those tests with the display of your logged-in desktop session:
   add `DISPLAY: ":0"` (check `echo $DISPLAY` in a terminal on the laptop;
   it may be `:1`) to the step env and drop the offscreen setting for that
   step. Works because the runner service runs as your user.
2. If the desktop is Wayland-only and `:0` does not exist, `xvfb-run`
   provides a display with Mesa software GL, which exercises the shader
   compiler but not the NVIDIA driver.

The QA seat's first hardware task is to split the suite with pytest markers
(`gpu`, `occ`, `display`) so each group runs with the right environment.

---

## 3. Day-to-day

- `sudo ./svc.sh status` from `~/actions-runner` shows whether it is up.
- Logs are in `~/actions-runner/_diag/`.
- The runner updates itself automatically.
- To remove it: `sudo ./svc.sh stop && sudo ./svc.sh uninstall`, then
  `./config.sh remove --token <removal token from the runners page>`.
- The checkout the runner uses lives in `~/actions-runner/_work/kenforma/kenforma`.
  It is separate from `~/kenforma`; you can keep working there while jobs run.
- Jobs run one at a time on this runner. A second PR queues behind the first.
- `ci.yml` (the secret scan and the targeted subset) runs on the cpu
  runners, `aduggleby-cpu-2` (the laptop's second runner),
  `kf-runner-cpu-2`, and `kf-runner-gpu-1` (always-on T4; Andrew
  2026-11-28), never on `aduggleby`. Full may briefly queue behind a
  cpu job on gpu-1. quick can also go to a cloud
  GPU runner, so a PR's quick does not have to wait for main's full on
  the laptop.

---

## 3.1 Pull-request path filter

`hardware.yml` does not collect every PR. `pull_request` uses a `paths`
allowlist of what the suite collects or the job itself reads
(`kenforma/`, `tests/`, `examples/`, `drawings/`, `scripts/`, `skills/`,
`setup.py`, `pytest.ini`, `ruff.toml`, `kenforma.toml`, `ci/`, and the
workflow file). A PR that touches none of those — docs, STATUS,
ROADMAP, LICENSE, `ci.yml` — does not queue the hardware job.

That is the collected path, named as an allowlist rather than an ignore
list, so a markdown file the suite actually pins (`skills/*/SKILL.md`)
still wakes the laptop, and a docs-only change does not start the
hardware job. Pushes to
`main` stay unfiltered: main's hardware result is the record.

`ci.yml` is not filtered, so a docs-only PR still runs gitleaks and the
targeted subset, on the cpu runners, not on `aduggleby`. The
allowlist is pinned by `tests/test_hardware_path_filter.py`; the pin is
the path list, not a suite count. The targeted file list is
`tests/ci_targeted_subset.py`.

---

## 3.2 Full hardware on a PR (`hw-full` label)

Andrew, 2026-10-11. Adding the `hw-full` label to a same-repo PR runs
`hardware.yml` `full` on the PR head sha — the same job and
`[self-hosted, linux, gpu]` runner as `workflow_dispatch`. No laptop
dispatch is required.

- The label is `hw-full`. Create it once with
  `gh label create hw-full --description "Run hardware.yml full on this PR head (same jobs as workflow_dispatch)" --color B60205`
  if it is missing.
- Fork PRs are refused (`head.repo.full_name` must be this repo).
- Drafts are skipped (same draft guard as quick). Undraft, then add
  the label (a label already present does not re-fire).
- The `pull_request` paths allowlist still applies: a docs-only PR
  does not start the workflow. Use `workflow_dispatch` for those.
- Labelling does not cancel the PR's quick/fem run: only the
  `hw-full` label uses `hw-pr-<number>-full`, a different group
  from `hw-pr-<number>`. Any other label is `hw-<run_id>` and
  cannot cancel a running hw-full. `full` still uses its own
  job-level group `hw-full-label-<ref>`.
- `workflow_dispatch` is unchanged. Nightly `full` uses
  `hw-full-nightly` so it does not share the main-push group.
  Workflow-level groups for main, nightly and dispatch are
  `hw-<run_id>` (unique per run).

Pinned by `tests/test_ci_triggers.py` and `tests/test_ci_concurrency.py`.

---

## 3.3 Manual DPI/font probes (`probe.yml`)

Andrew, 2026-11-23 11:14 CST. Heavy multi-cell UI probes (font set ×
`QT_FONT_DPI`) run on the Google `kf-hw-quick` pool, not the shared
dev box and not Andrew's laptop. The workflow is `workflow_dispatch`
only: it never starts on push, pull_request, or a schedule.

Dispatch from a machine with `gh` (the workflow must already be on
the branch you dispatch against, usually `main`):

```bash
gh workflow run probe.yml \
  -f ref=<sha-or-branch> \
  -f pytest_args='tests/test_ui_foo.py -k bar'
```

Optional: `-f cells=box96,dv144` (default
`box96,box120,box144,dv96,dv120,dv144`), `-f label='mutant-12'`,
`-f patch_b64=<base64 unified diff>` applied with `git apply` after
checkout. Cells run **serially** in one job (`ci/probe/run_cells.py`),
with pytest defaulting to `-p no:xdist` and `-n` refused above 4. The
job writes a step-summary table and uploads `probe-<run_id>`. Timeout
60 minutes. `runs-on` is `[self-hosted, linux, kf-hw-quick]`; never
`kf-laptop` / `aduggleby`. Pinned by `tests/test_probe_workflow.py`
and `tests/test_runner_labels.py`.

---

## 4. What not to do

- Do not run the runner as root, and do not put it in the `docker` group. It
  executes whatever a PR's workflow says; keep its blast radius to your user.
- Do not store any token in the repo, in the workflow, or in the runner
  directory. The registration token is consumed at `config.sh` time and is
  gone.
- Do not point workflows at `~/kenforma`. The runner has its own checkout.
- Do not put `gpu` on `kf-runner-gpu-1` or `kf-runner-gpu2`.
- Do not put `kf-fem` on a runner that does not have MOOSE+gmsh
  (section 0). Start with cpu-1, gate-3, gate-4, cpu-2 after
  install, and the laptop `aduggleby`.
- Do not write `/proc/sys/kernel/core_pattern` from a workflow job
  (section 5.2). That is a one-time host setup.

---

## 5. The cloud GPU runners (tier OCC jobs and quick)

Two GCE GPU VMs (Ubuntu 24.04).
`kf-runner-gpu-1` is the always-on T4 (Andrew 2026-11-28) and takes
`hardware.yml` full (`kf-hw-full`) plus `ci.yml` / checkpoint jobs
(`cpu`). Full may briefly queue behind a cpu job. `kf-runner-gpu2` is dual-role
(Lead 2 GO 2026-09-29 10:46 CT): labels `cloud-gpu`, `t4`,
`kf-occ-gate`, `kf-hw-quick` and never `gpu`, so the gate and hardware
quick route to it, full does not. `ci/runner_kind.sh` maps both names
to `cloud-gpu`; any other name fails the job. gpu-1 keeps
`cloud-gpu`, `t4`, `kf-hw-quick`, `kf-hw-full`, `cpu`.

### 5.1 The machine

| | |
|---|---|
| Runner name | `kf-runner-gpu2` (gate + quick) or `kf-runner-gpu-1` (always-on T4, full + cpu). `ci/runner_kind.sh` maps both to `cloud-gpu`; any other name fails the job |
| Labels | `kf-runner-gpu2`: `cloud-gpu`, `t4`, `kf-occ-gate`, `kf-hw-quick` (dual-role; no `gpu` or `cpu`). `kf-runner-gpu-1`: `cloud-gpu`, `t4`, `kf-hw-quick`, `kf-hw-full`, `cpu`. **Never `gpu`.** |
| VM | Both: GCE `g2-standard-16` (16 vCPU / 62 GiB) with one NVIDIA L4, Ubuntu 24.04. gpu-1 previously: `n1-standard-4` with one NVIDIA T4, Spot. |
| Disk | 100 GB |
| Network | external IP. It needs github.com, api.github.com and codeload.github.com (runner, checkout), and pypi.org and files.pythonhosted.org (the job venv). Conda channels only while building the env. |
| Runner | 2.337.0 or newer (`actions/checkout@v5` needs 2.327.1 or newer) |

quick runs `-n 8` on every runner. The L4 quick measurements (the
20-minute cap) were taken on gpu2; quick took 10-11 min there on
2026-09-29 before its label came off, and runs there again now.

`kf-runner-gpu2` is a Standard (on-demand) VM, not Spot (Andrew,
2026-09-27), so it is not preempted. A lost runner (a VM restart or a
shutdown mid-job) still fails that job as lost, which is infra, not a
test result; re-run it. A lost gate job re-runs on whichever
`kf-occ-gate` runner is free; a lost quick job goes to whichever `kf-hw-quick`
runner is online (the laptop, gpu2 or `kf-runner-cpu-1`). GitHub removes a (non-ephemeral) self-hosted runner that has
been offline for 14 days; after that it has to be registered again
with `config.sh` (section 5.3, labels in section 5.4).

### 5.2 What quick needs from it

- **conda on every step's PATH.** `ci/setup_job_venv.sh` runs
  `command -v conda` and each pytest step runs
  `eval "$(conda shell.bash hook)"`. Steps run as
  `bash --noprofile --norc`, so `conda init` (which edits `~/.bashrc`)
  does not reach them. The PATH jobs get is the runner's
  `~/actions-runner/.path` file (section 5.3, step 3).
- **A jax-free `kenforma` conda env.** Python 3.12, pythonocc-core
  8.0.1.2, osqp, nothing else. Prefer `kenforma-801` when listed. The job venv provides PyQt6, pytest and the
  rest from `pip install -e '.[dev,ui]' -c ci/constraints-qt.txt`, the
  same on both runners. On the laptop, jax sits in `~/.local`, which
  `PYTHONNOUSERSITE=1` hides, so the laptop's quick sees no jax. The
  cloud GPU must match: with jax present, four files that importorskip
  jax (`test_assembly_batched_graph`, `test_gpu_xla_memory`,
  `test_jax_compilation_cache`, `test_mate_parallel_tangent`) would run
  only on the cloud GPU, and eight xdist workers would open CUDA
  contexts.
  quick has no jax or CUDA check; the `jax.devices()` check and the
  environment manifest are full-only.
- **Forbidden environment variables.** None of `LD_LIBRARY_PATH`,
  `QT_PLUGIN_PATH`, `QT_QPA_PLATFORM_PLUGIN_PATH` or `KF_BOOTSTRAP_PYTHON`
  may be set in a step: not in the runner's `.env`, not by a conda
  `activate.d` script, not by a CUDA profile snippet.
  `ci/record_qt_pins.py` fails the job on the loader variables, and
  `KF_BOOTSTRAP_PYTHON` makes `ci/setup_job_venv.sh` skip the conda
  env. `KF_RUNNER_KIND` is written only by the job's Runner kind step;
  do not preset it either (the step fails if it disagrees).
- **Qt, xcb and Mesa libraries** for the Record step (imports
  `PyQt6.QtGui`), the offscreen pure-Python tier, and the xvfb display
  tier (llvmpipe). No NVIDIA driver is needed by quick; no TeX.
- **Core dumps for the xvfb display crash (#3579).**
  `hardware.yml` quick sets `ulimit -c unlimited` and harvests files
  named `core` or `core.<pid>` under the checkout and `$RUNNER_TEMP`.
  It must **not** write `/proc/sys/kernel/core_pattern`: that knob is
  host-wide, is never restored, and a job-temp path dies when the job
  ends. If file cores should land next to the crashing pytest, set the
  pattern **once** on the host (CPU `kf-hw-quick` names: cpu-1, cpu-2,
  gate-3, gate-4, quick-5), out of band, as root:

  ```bash
  # Relative core.%p writes next to the process (the job checkout).
  # Do not point this at $RUNNER_TEMP or any other per-job path.
  echo 'core.%p' | sudo tee /proc/sys/kernel/core_pattern
  echo 'kernel.core_pattern=core.%p' | sudo tee /etc/sysctl.d/99-kenforma-cores.conf
  sudo sysctl --system
  ```

  Ubuntu's default is often a systemd-coredump pipe; that does not
  drop a `core` / `core.<pid>` file the harvest can copy. Leave the
  host pattern alone until someone does this setup.

### 5.3 Setup (Ubuntu 24.04, as the runner's user, not root)

1. System packages:

   ```bash
   sudo apt-get update
   sudo apt-get install -y --no-install-recommends \
     git ca-certificates curl xz-utils \
     libgl1 libegl1 libopengl0 libglx-mesa0 libegl-mesa0 libgl1-mesa-dri \
     libfontconfig1 libfreetype6 fonts-dejavu-core libxkbcommon0 libdbus-1-3 libglib2.0-0t64 zlib1g libzstd1 libx11-6 \
     xvfb xauth \
     libxkbcommon-x11-0 libx11-xcb1 libxcb1 libxcb-cursor0 libxcb-icccm4 libxcb-util1 libxcb-image0 \
     libxcb-keysyms1 libxcb-randr0 libxcb-render0 libxcb-render-util0 libxcb-shape0 libxcb-shm0 \
     libxcb-sync1 libxcb-xfixes0 libxcb-xkb1 libxcb-glx0
   # NVIDIA driver: quick does not use it; install it for the card's own sake.
   sudo ubuntu-drivers install --gpgpu nvidia:580-server && sudo apt-get install -y nvidia-utils-580-server
   # Do NOT install a CUDA toolkit profile that exports LD_LIBRARY_PATH. Do NOT install TeX.
   ```

2. Miniconda for the runner's user (for example `~/miniconda3`), then
   the jax-free env:

   ```bash
   # Rebuild from the occ-gate lock (Andrew, on each hardware runner).
   # A stale kenforma-801 still on 8.0.1 makes hardware full red
   # (ci/check_occ_version.sh fail requires OCC.VERSION ==
   # ci/tiers.conf OCC_VERSION). The lock is linux-64 @EXPLICIT; no
   # solve. From a checkout that has the lock:
   conda env remove -y -n kenforma-801
   conda create -y -n kenforma-801 --file ci/occ-gate/occ-8.0.1.2.lock
   conda activate kenforma-801 && python -c "import OCC, osqp; print(OCC.VERSION)"   # 8.0.1.2
   conda list jax                     # must print no package
   env | grep -E '^(LD_LIBRARY_PATH|QT_PLUGIN_PATH|QT_QPA_PLATFORM_PLUGIN_PATH|KF_BOOTSTRAP_PYTHON)=' \
     && echo "BAD: remove that variable"
   # Nothing else is pip-installed into this env.
   ```

3. Put conda on the runner's PATH. Do this **only after `gpu` is off this
   runner** (section 5.4): while it still carries `gpu`, a working conda
   lets it run main's full on the wrong machine.

   ```bash
   cd ~/actions-runner
   cp .path .path.bak
   # condabin holds only the `conda` entry point, so a bare python/pip in
   # a step does not resolve to Miniconda's base interpreter.
   printf '%s:%s\n' "$HOME/miniconda3/condabin" "$(cat .path.bak)" > .path   # adjust if Miniconda is elsewhere
   sudo ./svc.sh stop && sudo ./svc.sh start    # or Ctrl+C and ./run.sh if run by hand
   ```

   Check it the way a step sees it, without running a job:

   ```bash
   env -i HOME="$HOME" PATH="$(cat ~/actions-runner/.path)" bash --noprofile --norc -c '
     set -e
     command -v conda
     eval "$(conda shell.bash hook)"
     conda activate kenforma-801
     python -V
     python -c "import OCC; print(OCC.VERSION)"
     if env | grep -E "^(LD_LIBRARY_PATH|QT_PLUGIN_PATH|QT_QPA_PLATFORM_PLUGIN_PATH|KF_BOOTSTRAP_PYTHON)="; then
       echo "BAD: remove that variable"
     else
       echo "OK: no forbidden variables"
     fi'
   ```

   Expect a conda path, Python 3.12.x, `8.0.1.2`, and
   `OK: no forbidden variables`. Until this is done, every job on this
   runner fails at `ci/setup_job_venv.sh` with
   `conda not on PATH on runner kf-runner-gpu2`.

4. Registering from scratch (only if the runner was removed): the
   `config.sh` block from section 1.2 with
   `--name kf-runner-gpu2 --labels cloud-gpu,t4,kf-occ-gate,kf-hw-quick --unattended`
   (dual-role: the gate and quick). The always-on T4 uses
   `--name kf-runner-gpu-1 --labels cloud-gpu,t4,kf-hw-quick,kf-hw-full,cpu`; that name
   remains mapped. **Never** pass `gpu` in `--labels` here.

### 5.4 Labels (Andrew's steps)

Order matters: **label the runners first, verify, then merge the
workflow change.** Otherwise quick asks for `kf-hw-quick` while no
online runner has it, and PR checks sit pending.

1. **Remove `gpu` from the cloud GPU runner.** Open
   `https://github.com/Kenforma-foundation/kenforma/settings/actions/runners`
   (org Settings > Actions > Runners if the runners are org-level), click
   `kf-runner-gpu2` (or the always-on T4 `kf-runner-gpu-1`),
   click the gear next to **Labels**, untick `gpu`, and click
   outside the menu to save. While there, make sure `cloud-gpu` and
   `t4` are ticked; `kf-hw-quick` goes on `kf-runner-gpu-1` and the
   dual-role `kf-runner-gpu2` (section 0). The defaults
   (`self-hosted`, `Linux`, `X64`) cannot be removed.
2. **Add `kf-hw-quick` to the laptop runner `aduggleby`.** Same page,
   `aduggleby` > Labels gear > type `kf-hw-quick` > "Create new label"
   (or tick it if step 1 created it). Leave `gpu` ticked. Do not touch
   `aduggleby-cpu-2`. This takes effect at once, with no restart.
   - Alternative, only if the UI is unavailable: re-register with
     `config.sh` (Ctrl+C the runner first, no job running):
     `./config.sh remove --token <removal token>`, then
     `./config.sh --url https://github.com/Kenforma-foundation/kenforma --token <registration token> --name aduggleby --labels gpu,kf-hw-quick --unattended`,
     then `./run.sh`. `--replace` with the same name also works.
   - Alternative with an admin token (the QA seat's token gets 403 on the
     runners API):
     `gh api -X POST repos/Kenforma-foundation/kenforma/actions/runners/<id>/labels -f 'labels[]=kf-hw-quick'`,
     and for a cloud GPU runner
     `gh api -X DELETE repos/Kenforma-foundation/kenforma/actions/runners/<id>/labels/gpu`.
3. **Verify.** The runners page shows `aduggleby` with `gpu` and
   `kf-hw-quick`; `kf-runner-gpu2` with `cloud-gpu`, `t4`, `kf-occ-gate`,
   `kf-hw-quick` and **no `gpu`**; `kf-runner-gpu-1` (always-on T4)
   with `cloud-gpu`, `t4`, `kf-hw-quick`, `kf-hw-full`, `cpu` and **no `gpu`**;
   the two dedicated cpu runners with `cpu` only.
   With an admin token:
   `gh api repos/Kenforma-foundation/kenforma/actions/runners --jq '.runners[]|{name,status,labels:[.labels[].name]}'`.
4. **Fix the cloud GPU runner's `.path`** (section 5.3, step 3), now
   that it cannot take full.
5. After the workflow change merges, every job log's "Set up job"
   prints `Runner name: '<name>'`:
   - Cloud GPU stopped, laptop online: a ready PR's quick lands on
     `aduggleby`, and its Runner kind step prints `KF_RUNNER_KIND=laptop`.
   - Laptop's `./run.sh` stopped, `kf-runner-gpu-1` online: quick lands
     on `kf-runner-gpu-1` or `kf-runner-gpu2` and prints
     `KF_RUNNER_KIND=cloud-gpu`. The pytest summary names the
     runner-kind skips.
   - gpu-1 online: a main push's full lands on `kf-runner-gpu-1`.
   - gpu-1 stopped: a main push's full **stays queued** until `start-t4`
     brings it up (section 5.6). gpu2 must never carry `kf-hw-full`.

### 5.5 `kf-fem` (MOOSE+gmsh; 2026-10-31)

`hardware.yml` fem asks for `[self-hosted, linux, kf-fem]`. Add
`kf-fem` only to runners that actually have MOOSE
(`$HOME/projects/moose/modules/solid_mechanics/solid_mechanics-opt`
or `KENFORMA_MOOSE_EXE`) and gmsh (on PATH or importable from the
conda env). The fem job's Preflight step fails fast if either is
missing; it does not skip.

Admin checklist (Settings > Actions > Runners > Labels gear):

1. **`kf-fem` is on `kf-runner-cpu-1` only** (2026-11-01). Leave
   `kf-occ-gate` and `kf-hw-quick` ticked. Do **not** put `kf-fem`
   on the laptop, gate-3, gate-4 or cpu-2 until those machines have
   MOOSE and Lead 2 says so.
2. **Do not add `kf-fem` to `kf-runner-l4-1`, `kf-runner-gpu2`,
   `kf-runner-gpu-1` or `kf-runner-quick-5`.** fem stays on cpu-1.
   MOOSE on gpu-1 is a later follow-up. quick-5 stays quick-only.
3. **`kf-hw-quick` is back on gate-3 and gate-4** (2026-11-01, after
   conda PATH + display libs). They take the gate and quick.
4. **Do not hand-create a `kenforma` conda env** on any runner
   (Andrew, 2026-11-01). `hardware.yml` quick/fem reuse or create
   `~/.cache/kf-occ-envs` the same way the occ-gate tier jobs do.
   gate-4 job 124732174590 failed with `EnvironmentNameNotFound:
   kenforma` because Install still activated that name; Preflight
   conda now provisions the cache instead. First create on a runner
   that has never run a gate needs ~20 GB free and network for
   micromamba + the lock. Repeat runs are a cache hit.
5. Optional: `KF_BOOTSTRAP_CHECK_FEM=1 bash ci/bootstrap_gpu_cloud_runner.sh`
   fails if MOOSE or gmsh is missing. Without the flag the script
   prints a note and still exits 0 (l4-1 is a quick runner).

### 5.6 Spot idle-stop: start `kf-runner-gpu-1` before full queues

`kf-runner-gpu-1` is a RUNNING GCP L4 (`g2-standard-16`, NVIDIA L4,
16 vCPU / 62 GiB). When it is stopped, a `kf-hw-full` job stays
queued (`kf-hw-full` is kf-runner-gpu-1 only). The repo has no
service-account key and no 2026-09-27 starter script survived in
`ci/` or `docs/`. `hardware.yml` `start-t4` is that starter: it runs
on `[self-hosted, linux, cpu]` (`kf-runner-cpu-2`, `aduggleby-cpu-2`
or idle `kf-runner-gpu-1`)
with the same `if` as `full`, then `full` `needs:` it.
`ci/start_kf_runner_gpu_1.sh` calls `gcloud` if the cpu runner
already has ADC; otherwise it prints the command below and exits 0
(`continue-on-error` on the job). After the VM is RUNNING it waits
up to 5 minutes for `Runner.Listener` over `gcloud ssh` (same ADC).
GitHub runner "online" in the Actions UI is not polled (needs an
admin token).

Lead 2 (2026-11-13): the live VM is zone `us-central1-b`, project
`neon-partition-509821-r1`. `INSTALL.md` and `scripts/setup_gcp_t4.sh`
still document creating `kenforma-gpu` in `us-central1-a` (the original
create example, a different instance name).

No SA is in the repo. If `gcloud` on cpu-2 is not logged in, do this
by hand (operator):

```bash
gcloud compute instances start kf-runner-gpu-1 --zone=us-central1-b --project=neon-partition-509821-r1
# INSTALL.md create example used --name kenforma-gpu; if describe fails:
gcloud compute instances start kenforma-gpu --zone=us-central1-b --project=neon-partition-509821-r1
```

Put gcloud ADC on `kf-runner-cpu-2` (the cpu runner that will run
`start-t4`) so queued full jobs start the VM without a person. There
is no workflow secret for this.
