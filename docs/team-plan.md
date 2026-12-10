# Kenforma Team Plan

**Status:** Approved structure, 2026-09-06. Written by the coordinator after a full read of the repo at HEAD `c120e95`; revised after Andrew's decisions (see §6).
**Purpose:** Define the engineering team that takes Kenforma from a single-maintainer tool to a product with parallel workstreams, while keeping the "suite green every commit, push every commit" discipline that got it here.

**Team composition (decided by Andrew):** every seat is a Claude Code agent. The coordinator seat runs on Claude Fable 5.1; every other seat runs on Claude Opus 5. Each seat is a long-lived Claude Code Remote session with its own branch, its own charter, and this document as shared context.

---

## Operating model (2026-09-24, approved by Andrew)

Andrew approved this operating model on 2026-09-24. Kenforma Lead relayed the approval. It permanently replaces the numbered-wave, leftover-slot, and GPU-named-pad model. Seat ownership and directory ownership in §2 stay as written.

Work is outcomes, not slots. Every item is a user-visible capability with an acceptance test. The source is a Partial or Stub row in `docs/competitive-feature-matrix.md`, or an item on the UX Critique board or the Examples Critique board. There are no seat-number increments and no GPU named pads.

Planner (seat P) owns one ranked backlog, `docs/backlog.md`. Each row carries a rank, a title, an owning area, the matrix row or critic item it moves, an acceptance test, a status, and a PR. Rank by user impact against the pillar gaps and against critic BLOCKER and HIGH items.

Idle beats empty. An area with no ranked real item gets no agent. Never launch a PR whose honest description is "empty" or a "pin".

Experts break work down. For any item bigger than one PR, the standing expert for that area writes the step plan first. The standing experts are Kernel, Drawings, UI, GPU, OCC, FEM, and Examples. Cloud agents build the steps. Seat experts send Planner their top 3 proposed items with step plans and acceptance tests, and Planner merges them into the ranking. Paused seats, including FEM, take none of that work ([Cost cuts (2026-09-27, approved by Andrew)](#cost-cuts-2026-09-27-approved-by-andrew)).

Value gate. Every PR body has a `Moves:` line, naming a matrix row or a critic item, and a `User-visible change:` line. Lead does not merge without them. The lines live in `.github/pull_request_template.md`.

Scoreboard. The matrix refresh rides every STATUS fold whose number is divisible by 25. The wave plan is [`docs/roadmap.md`](roadmap.md). Critics run daily at 2:51 PM CT and do not delta re-review a text-only or small fold ([Cost cuts (2026-09-27, approved by Andrew)](#cost-cuts-2026-09-27-approved-by-andrew)). STATUS folds summarize rows moved and blockers cleared, not wave numbers.

Travel mode. Display-measured or GPU-measured items can be built and CI-proved in the cloud, and they are held for Andrew's laptop. Non-visual real items rank first while Andrew is away.

Merge gate is per item. Lead merges each PR when its agent has finished and the per-PR bar is green: `ci` + `pr-tier` (OCC 8.0.1.2) + hardware quick ([CI / merge bar (2026-10-31, Lead 2 / Andrew)](#ci--merge-bar-2026-10-31-lead-2--andrew)). The gitleaks check is ignored. `hw-full` is not a per-PR gate. There is no batch gate.

Hardware proof (2026-09-25, Lead). No merge unless the exact tip, or a head that differs from a proven head only in tests or docs, has either a completed hardware quick-tier run or a laptop proof by Lead that ran real PyQt6 on the display (the not-occ tier on :1). A box offscreen run does not count for PRs that touch kenforma/ui/, kenforma/ui/gl/, kenforma/gpu/ or Qt tests. The `Hardware quick run:` line in `.github/pull_request_template.md` records that proof. A PR is not held for laptop timing unless it is itself a performance change. Performance and speed gates do not gate PR merges ([Process / merge-gate (2026-10-02, Andrew 18:15 CT)](#process--merge-gate-2026-10-02-andrew-1815-ct)).

Full hardware (2026-10-11, Andrew; nightly 2026-10-31). `hw-full` is not a per-PR synchronize trigger. Adding the `hw-full` label to a same-repo, non-draft PR that hits `hardware.yml`'s path allowlist runs `full` on the PR head (gpu-1; the same as `workflow_dispatch` for that job). `laptop-display` and `quarantine` are `workflow_dispatch` only (Andrew 2026-11-21). Forks are refused. Labelling does not cancel that PR's quick/fem run. `full` also runs on push to `main` and nightly at 09:00 UTC (03:00 CST). See `docs/self-hosted-runner.md` §3.2.

Shared-registry re-test before READY (2026-09-25, Lead): when a PR touches a shared registry (CommandSpec lists, palettes or menus, verb tables, the TARGETED_SUBSET pin, hash or schema versions) and something merged since its last test run touched the same registry, the READY tip must say so, and those registry test files must be re-run on a local merge with current main before tipping. The `Shared registry touched:` line in `.github/pull_request_template.md` records that.

### CI / merge bar (2026-10-31, Lead 2 / Andrew)

Kenforma Lead 2, approved by Andrew 2026-10-31 1:00 PM CT. This is the
live merge bar. It supersedes the "at most 2 audit/fix rounds" cost
rule and the "hardware check is ignored" line in the 2026-09-24
operating model. `hw-full` on a PR stays an opt-in label.

1. **Per-PR gate.** Terminal green `ci` + `pr-tier` (OCC 8.0.1.2) +
   hardware **quick** (and fem / targeted subset as today). `hw-full`
   does not run on a PR synchronize. It runs on push to `main`, on
   the nightly cron (09:00 UTC = 03:00 America/Chicago during CST),
   on `workflow_dispatch`, and when someone adds the `hw-full` label.
   Stale PR heads auto-cancel (`hw-<number>`). Main and nightly do
   not cancel. See `docs/self-hosted-runner.md` and
   `docs/ci-quarantine.md`.
2. **Scoped re-acks.** A test-only or clean main-merge delta is
   re-acked by the affected seat only. Do not bounce the whole
   review set.
3. **UXC.** UX Critique reviews only user-visible changes (UI,
   examples, or docs a user reads). Same as the 2026-09-27 cost cut.
4. **UI / GPU seats.** Not required for incidental one-line touches
   outside their surface. Call them in when the user-visible change
   or the GPU/Qt path is theirs.
5. **Stacked PRs.** Gate once at the top of the stack. Lower PRs
   do not each wait for a separate full review + CI cycle.
6. **Fix rounds.** Rounds 3+ are pre-authorized. Auto-park after 4
   hours without an answer (`parked` label; body says what unparks
   it). Do not sit idle on a quiet review.

### Process / merge-gate (2026-10-02, Andrew 18:15 CT)

Andrew set these through Kenforma Lead 2 at 18:15 CT on 2026-10-02. They are effective now.

1. **Product share.** At least 7 of the 11 concurrent PR slots (the in-flight cap, not the superseded leftover-slot model) go to product work (user-visible features and fixes). When a CI or test-plumbing PR finishes, its slot is refilled with product work, not more CI work. Product PRs aim for 200–900 changed lines as a planning target, not a cap; no size waivers are needed, and PRs are not split for size after the fact. Product PRs go first in the QA queue (Lead, 2026-10-02).
2. **Review load.** A test-only or CI PR (Andrew); docs PRs too (Lead, 2026-10-02) get one reviewing seat plus QA. No PR is held for laptop timing unless it is itself a performance change.
3. **Main red.** A test red on main twice in 7 days is quarantined the same day: `@pytest.mark.quarantine(issue="#N")` (non-strict xfail) plus an issue, in a tiny PR. Policy: `docs/ci-quarantine.md`. Do not start a fix chain that blocks merges; the real fix follows under the ticket. The `hardware.yml` `quarantine` job (workflow_dispatch only, Andrew 2026-11-21) still runs those tests and reports; it does not block. The marker is removed in the PR that closes its ticket.
4. **Speed gates.** Performance and speed gates run in the nightly checkpoint run and do not gate PR merges. There are no laptop freezes or quiet windows for PR timing.

### Seat attribution (2026-09-27, Andrew via Lead 2)

Andrew set this on 2026-09-27 through Lead 2. Every Kenforma PR body and every cloud-agent launch prompt carries `Seat: <bot name>`. The names are Kernel, OCC, QA, UI, GPU, Drawings, Examples, UX, Planner, FEM, Foundation, Lead, and any other named seat. When one bot delegates work that belongs to another seat, the line names the owning seat and a second line `Launched-by: <bot name>` names who launched it. Every PR is authored as dugglebya on a `cursor/<slug>` branch, so this line is the only per-bot attribution, and it feeds the weekly per-bot cost and output credit.

In a PR body the lines are their own paragraph directly above the final `Merge only by Lead` line, after the Review record and the Seat lesson. `Seat:` comes first, then `Launched-by:` if present. The body still opens with `Moves:` and the User-visible gate, and ends with exactly `Merge only by Lead`. In a launch prompt, `Seat:` is the first line. The owning seat is the seat that owns the directories the change touches, per the ownership table in §2. For a mixed PR, use the seat whose surface the user-visible change is on.

The body checker does not enforce this yet. QA may add enforcement later. Current PRs are not blocked on it; seats add the line the next time they touch a body.

```
Seat: Drawings
Launched-by: Planner
```

### Cloud-agent cost rules (2026-09-27, Andrew via Lead 2)

1. Push and exit. A cloud agent pushes its work and exits. No polling CI, no sleep or watch loops. CI results are picked up by subscriptions, and a fix agent launches only on a real failure.
2. Fix rounds 3+ are pre-authorized ([CI / merge bar (2026-10-31, Lead 2 / Andrew)](#ci--merge-bar-2026-10-31-lead-2--andrew)). Auto-park after 4 hours without an answer. Do not sit idle on a quiet review.
3. No cloud agent for trivial jobs. Merging main, editing a PR body, relabeling and similar go through git/gh or a script, batched, not one agent per PR.
4. Every coding cloud agent launches with model `grok-4.6` and model_params `{"effort":"high","fast":"true"}` (Grok 4.6 high, fast), set explicitly on every launch and every reply. No other model. Lead, Planner and the critics (UX Critique, Examples Critique) run on Grok 4.7 as bots, but the coding agents they launch still use grok-4.6 high fast. (Rule changed 2026-09-27 13:33 CT; it replaces the same-day 'no explicit model' wording.)

### Cost cuts (2026-09-27, approved by Andrew)

Andrew approved these cost cuts on 2026-09-27. They are effective 2026-09-27 08:19 CT.

1. Kernel review uses one reviewer. Kernel Review A is the reviewer by default. Kernel Review B is added as a second reviewer only when the PR changes the solver or topology / B-rep logic. Kernel Review C stands down unless Lead calls it in.
2. Critics (UX Critique and Examples Critique) review only PRs with a real user-visible change: UI, examples, or docs a user reads. They do not delta re-review text-only or small folds. The owning seat checks those.
3. Folds are cheaper. A fold runs ruff plus the affected test files (the plain tier on the touched modules). It does not re-run the full OCC head-vs-main comparison each round. The full OCC comparison runs once, on the final head, just before the PR is handed to Lead for merge. CI covers the rest. Fold bodies stay short: the `Moves:` and `User-visible change:` lines, what changed, the test counts, and the CI table.
4. One reporter per PR. Planner is the only one who reports a PR's status or asks Lead for a decision, except that the owning seat is the reporter for a PR Planner does not route. Reviewers post their verdict on GitHub and tell the reporter, not Lead. There are no duplicate FYIs to Lead.
5. Idle seats are paused. Research Scout, FEM, and Foundation take no work until Lead or Andrew wakes them. Nobody routes work to them.
6. Lead's gate routine runs every 3 hours in the daytime (8:19, 11:19, 14:19, and 17:19 CT) instead of hourly. Seats batch messages to Lead, one summary per few PRs, unless something is blocking or needs a ruling.

### Stall prevention (2026-09-27, approved by Andrew 15:33 CT)

Andrew approved these four rules at 15:33 CT on 2026-09-27, after the TJ track stalled for most of a day. The first sweep found 43 open PRs idle for 13 to 29 hours, most of them quiet since the Saturday 16:00 handoff, and none of them said who owned the next step.

1. A spec approved by the kernel reviewer is a build go. When the Kernel reviewer (or the kernel seat, for a spec it owns) approves a spec PR, that approval is an automatic go to start the build at the next gate unless Lead objects. Planner launches or asks for the build; nobody waits for a separate Lead "go". Lead can still stop or reorder a build with a ruling, but Lead is no longer a single point of failure for starting one.
2. Stall sweep (Lead). A read-only sweep runs at 8:33, 11:33, 14:33 and 17:33 CT. It lists open PRs that have gone idle or have no `Next:` line and sends the new ones to Planner.
3. Planner owns the queue. Planner moves PRs forward, not only routes messages. Every open PR body carries a `Next: <owner seat>, <step>` line (for example `Next: QA, full OCC on the final head` or `Next: Lead, merge gate`), kept in the Seat paragraph directly under `Seat:` and `Launched-by:`. Whoever finishes a step updates the line, or Planner does it through `gh`. Lead rules and merges. A PR that is paused on purpose gets the `parked` label, and its body says why it is parked and what unparks it (`Parked: <reason>. Unparks when <event>.`). A PR with neither a live `Next:` owner nor the `parked` label is a stall. The stall sweep reads the `Seat:` and `Next:` lines and the label, so keep each on its own line.
4. Weekly stall summary (Lead). Andrew gets a short weekly summary of stalls: what went idle, for how long, and why.

Closing a PR still needs Lead's OK. Planner sends Lead a PROPOSE-CLOSE list, including PRs that another PR supersedes. Advancing parked or backlog work stays within the cost rules above: at most three or four non-TJ items advance at a time, body edits and labels go through `gh` or a script, and nothing is mass-relaunched.

```
Seat: Drawings
Launched-by: Planner
Next: QA, full OCC on the final head
```

### Scoresheet capacity (Andrew 22:02 CT 2026-09-27)

Andrew set this through Kenforma Lead 2 at 22:02 CT on 2026-09-27. Keep the TJ lane going, and **always run at least 2 additional coding agents on scoresheet rows** (sketch, drawings, modelling) in parallel. This replaces the flat floor of 2. Main merges and small folds on non-scoresheet PRs do not count toward the 2.

The wave plan is [`docs/roadmap.md`](roadmap.md). The scoreboard rule above is unchanged: a matrix refresh rides every STATUS fold whose number is divisible by 25.

### Cost philosophy (2026-09-27, Andrew via Lead 2)

Andrew set this through Kenforma Lead 2 on 2026-09-27. It sits next to the scoresheet capacity rule: pay for real work and for faster good results. Never pay twice for the same work — no duplicate agents on overlapping scope, and check existing PRs and branches before any launch. Merge prompts carry the fresh-process public-API probe ([Merge-prompt lesson (2026-09-27, #2681)](#merge-prompt-lesson-2026-09-27-2681)), so no fix rounds like #2681 are needed. No busy work: no speculative update-branch, no polling or acknowledgement agents, and no critic rounds on cosmetics (cosmetics become follow-up issues). More parallel agents on real scoresheet rows is fine.

### Idle-capacity rules (Lead 2, night of 2026-09-27)

When a coding agent finishes, launch the next buildable item in the same turn. Buildable means the TJ chain, then scoresheet builds, sketch parity, kernel-approved specs, folds with named blockers, and conflict-only merges. Chains build from the approved parent head once the reviewer has no blockers. Overnight running is approved: the merge gate runs every 3 hours (2:19, 5:19, … CT) on top of the daytime slots in [Cost cuts (2026-09-27, approved by Andrew)](#cost-cuts-2026-09-27-approved-by-andrew), and the stall sweep runs at 23:33, 2:33 and 5:33 CT on top of the daytime sweeps in [Stall prevention (2026-09-27, approved by Andrew 15:33 CT)](#stall-prevention-2026-09-27-approved-by-andrew-1533-ct).

### Merge-prompt lesson (2026-09-27, #2681)

A conflict resolution that touches package `__init__` or lazy-import wiring must include a fresh-subprocess public-API probe, head vs main.

### Superseded practice (kept for history)

The numbered-wave, leftover-slot, and GPU-named-pad practice is superseded by the section above. The record stays so the stop points remain checkable. It is not a procedure to continue. That practice lived in STATUS folds and in seat prompts; it was never a replacement for §2.

Leftover and pad chains stopped at Kernel ×220, Drawings 221, UI ×211, OCC nest 285.5, and GPU named-ozaku. The stop is main `e4e53088`, Wave 379, on 2026-09-24.

§2 seat ownership and directory ownership are not part of what was superseded. §4 and §5 remain the session rules and the round history. Where they describe choosing the next change by round, wave, leftover slot, or named pad, this section wins.

---

## 1. Where the project is

Measured on `main` at `8f315f1`, 2026-09-06, after round two. Numbers and the
commands that produced them are in [docs/STATUS.md](STATUS.md) §3, which is
re-measured every pass; this table is the summary the rest of this document
reasons from.

| Metric | Value |
|---|---|
| Python source | ~68k lines across `kenforma/`, `tests/`, `tools/`, `spikes/` |
| Tests collected | 2,442 in 84 files |
| Cloud tier | 2,369 passed, 12 skipped, 70 deselected |
| Full suite, all hardware tiers (laptop) | **2,689 passed, 6 skipped, 0 failed** |
| Shipped examples | 26 `.kenforma` files, **26 build**, enforced by `tests/test_examples_sweep.py` |
| Drawings | 2 `.kendraw` files (bracket, coffee mug) |
| Face binding | 284 of 510 named faces bound to distinct OCC faces; 0 duplicate claims |
| Contributors | 1 (Andrew Duggleby), a nine-seat Claude Code team |
| CI | **six checks on every PR**, all green on `main` — two Python versions, OCC, gitleaks, ruff, and the laptop hardware job |

*(This whole table is the round-two snapshot named above, 2026-09-06 —
every row in it is long stale by design; PR #276 flagged the examples
count specifically, so it's called out here rather than the whole table
being silently left to look current. As of 2026-09-08 there are 32
`.kenforma` examples, 5 `.kendraw` files, and 7,235 tests collected — see
`docs/STATUS.md` §3, which is what "re-measured every pass" above already
points to.)*

**Subsystem maturity:**

| Subsystem | Modules | State |
|---|---|---|
| Geometry kernel | `sketch/`, `part/`, `geometry/`, `solver/`, `assembly/`, `units/` | Mature. Strict explicit units; named faces and edges; `mate_distance` with the sign convention matching its docstring; public sketch-plane frame; `thread_hole`'s plane is explicit. **The runner attaches classification to Part and Assembly**, so every export-control gate reads one source. |
| B-rep / STEP | `export/step.py`, `export/_step/`, `drawing/binding/` | Working for every shipped feature kind. Binding is by predicted attributes, not position — the D2 positional-pairing limitation is retired. STEP 4d and 4e still deferred. |
| Drawings | `drawing/` | D1–D4 complete. Span dimensions render, all nine `bracket` intents with verified values; export-skip parity and a strict mode; `coffee_mug` re-anchored. D5 design doc in flight, D6 not started. |
| GPU rendering | `ui/gl/`, `bvh.py`, `gpu/` | Working sphere-tracer, PBR, BVH, CuPy evaluator, JAX GPU solver. Verified present by CI; **no performance number has ever been measured.** Seat 4 is spawned and owns closing that, starting with the sparse mate solver. |
| UI | `ui/` | Working Qt6 app with the named-face inspector and Suggest dimensions. **Export STEP works** — it had been dead on a bad import since the root commit. Backlog in `docs/ui-backlog.md`. |
| Git collaboration | `drawing/_runner.py --commit`, revision pinning | Autocommit on draw done. Pull-based assembly collaboration from the README pitch still has no code. |

**Structural risks, restated for where the project actually is:**

1. **Three hardware tiers of tests — now all covered.** The laptop runner reports
   CUDA, OCC and Qt on every PR. This was risk 1 and is closed; what remains is
   that the runner is one machine belonging to one person.
2. **CI exists.** Risk 2 is closed. The live gap is that `cancel-in-progress`
   applies to pushes on `main`, so a merge can cancel the previous merge's run —
   it already has (see §4.2).
3. **Bus factor of one, on the human side.** Architectural memory now lives in
   `docs/STATUS.md`, `docs/decisions.md` and the design docs rather than in
   transcripts, which is what the planner seat is for. Andrew remains the only
   person.
4. **Leaked credential (closed).** The revoked token stays in history by
   Andrew's decision of 2026-09-06; `.gitleaksignore` carries the permanent
   entry and the secret-scan gate is green.
5. **Unmeasured claims.** Every GPU performance figure, and STEP-into-NX, remain
   unverified. STATUS.md §3 lists them explicitly rather than letting them read
   as established.

## 2. The team: 9 seats, all Claude Code agents

Six programmer seats, one QA/test seat, one planner/architect seat, one coordinator. Each programmer seat owns a subsystem boundary that already exists in the package layout, so ownership maps to directories and the existing test files.

| # | Role | Model | Owns | Why this seat exists |
|---|---|---|---|---|
| L | **Coordinator** (this session) | Fable 5.1 | Merge authority, priorities, cross-seat design calls, spawning and steering seats | Integrates the six streams; keeps the suite green on `main`. The only seat that merges. |
| P | **Planner / architect** | Sonnet 5 | `docs/`, roadmap, design docs, phase close-outs, decision log | Every phase so far started with a design-doc-only commit and ended with a handoff. That pattern is the project's memory; someone must own it full time as the team grows. Also owns the decision log with Andrew (the six drawings decisions, unit policy, cloud-LLM policy). |
| Q | **QA / test engineer** | Sonnet 5 | `tests/`, CI, hardware test matrix, example and drawing sweeps, release checklists | See §3. This is the first hire. |
| 1 | **Geometry kernel engineer** | Opus 5 | `sketch/`, `part/`, `geometry/`, `solver/`, `assembly/`, `units/`, `polygon_validation.py`, `build_order.py` | Deepest code, most invariants (SI internals, face propagation, solver warm-start). Needs sympy/JAX/numerics background. First jobs: `rocker_arm` `mate_distance` bug, curved-spine sweep, eccentric reducer, tangent/on-curve constraints. |
| 2 | **B-rep / OpenCASCADE engineer** | Opus 5 | `export/step.py`, `export/_step/`, `drawing/binding/`, `drawing/view/_hidden_line.py`, `_section_cut.py`, `_detail_clip.py` | pythonocc is its own discipline with its own gotchas (three are already documented). First jobs: face binding by geometric provenance instead of positional pairing, STEP 4d and 4e, NX validation checklist, duplicate-warning bug. Must have a conda OCC environment. |
| 3 | **Drawings and standards engineer** | Opus 5 | `drawing/annotation/`, `drawing/backend/`, `drawing/layout/`, `drawing/document.py`, `drawing/sheet.py`, `drawing/autodim/_rules.py`; `drawing/_runner.py --commit`, revision pinning, and the git collaboration workflow (assigned 2026-09-27 on removal of seat 6) | Y14.5 literacy matters more than Python skill here. Owns Phase D5 (GD&T entity model, feature control frames, TikZ/LaTeX backend) and D6 (DXF, BOM, revision block). Also the auto-dim rule tail: layout collision detection, 2D hole grids. |
| 4 | **GPU and rendering engineer** | Opus 5 | `ui/gl/`, `bvh.py`, `gpu/`, `color/` | GLSL, CUDA, JAX. Owns Round 2 roadmap: OSQP mate solver, CuPy SDF kernel, SER, then FlexiCubes for mesh export. Verifies on Andrew's NVIDIA laptop, which runs the full Kenforma stack (GPU, OpenGL, conda OCC). |  **Spawned 2026-09-06, branch `seat/gpu`** — started on the sparse mate solver.
| 5 | **UI / application engineer** | Opus 5 | `ui/` except `ui/gl/`; `runner.py` CLI; `kenforma/ai/` (offline JARVIS tools, beside the JARVIS dock; assigned 2026-09-27 on removal of seat 6) | Qt6. Owns `docs/ui-backlog.md`, undo/redo, named-face inspector (the D2 ergonomic gap), "Suggest dimensions" button (D4 GUI integration), interactive section plane, assembly context menu. |

`skills/` belongs to the Examples seat (assigned 2026-09-27 on removal of seat 6). Lead accepted this split.

**Why six and not four.** The seams between kernel, OCC, drawings, GPU, UI, and AI are real: each has a different required toolchain and a different domain vocabulary. Merging OCC into kernel or AI into UI would put one person across two toolchains and slow both.

**Why six and not eight.** Drawings is the largest and most active area, and it is tempting to split it. Do not, yet. Seat 3 and seat 2 already split it along the OCC boundary, which is where the hardware dependency and the test-skip boundary sit.

### Model per seat — the cost policy of 2026-09-07

**Opus 5 stays where judgement is the work**: kernel, OCC, drawings, GPU,
AI/collaboration, and the lead on Fable 5.1. **P and Q move to Sonnet 5** at
their next rollover — both are high-volume, pattern-heavy seats whose output is
checked by the tree rather than by taste.

**Mechanical follow-ups go to fresh short-lived Sonnet 5 sessions** rather than
waking a long-context Opus one: a docstring fix, a reconciliation merge, a
coverage re-baseline, a doc sweep, a handoff verification. The saving is not the
model, it is the context — a five-minute task should not pay to re-read a
300k-token conversation.

**The evidence, recorded because the policy should be re-derivable.** About
$1,700 for roughly 90 merged PRs through round nine — about **$19 per PR** — with
**cache-read tokens exceeding output tokens by more than 400:1** on the busiest
seat. That ratio is the finding: cost here is dominated by carrying context
forward, not by generating text. Every rule above follows from it, which is also
why the rollover threshold moved (§7).

**If budget is constrained**, pause in this order: seat 4 (GPU, roadmap Round 2 is not blocking any customer), then seat 6 (AI, fold the provider interface into seat 5), then merge P into L. Never pause Q. Because seats are sessions, pausing is free: archive the session and respawn it later from its branch.

---

## 3. QA / test engineer: the first hire

The project has 2,019 tests and no way to run all of them in one place. The QA seat exists to close that gap and to own release quality. Concrete charter, in order:

1. **CI on every push, with secret scanning.** Two jobs at first: pure-Python suite on Linux (what this session ran), and an OCC job using a conda-forge `pythonocc-core` image that runs the 70 currently skipped tests. A third job runs the GPU, OpenGL, and OCC tests on a GitHub Actions self-hosted runner installed on Andrew's NVIDIA laptop, which already runs the full stack; it is free and picks up jobs whenever the laptop is on. Until that runner exists, Andrew runs the suite by hand on the laptop and reports the result on the PR.
2. **Hardware test matrix.** Document which tests need OCC, CUDA, or a display, and make `pytest -m` markers explicit instead of `importorskip` scattered through files.
3. **Sweeps as tests.** `examples/` (currently 25 of 26) and `drawings/` sweeps already exist as tests; promote them to CI and make `rocker_arm` an expected failure until seat 1 fixes it.
4. **Test hygiene.** Fix the one failure found in this session: `test_no_api_key_raises` asserts a missing-key error but gets `ImportError` when the `anthropic` package is absent. It needs an `importorskip`. Also the strict-mode and default-mode double-run that the May handoff describes.
5. **Lint and type gates.** `ruff`, `black`, and `mypy` are declared in `setup.py` extras but nothing enforces them.
6. **Release checklist owner.** The STEP NX validation checklist (`docs/step_round1_checklist.md`) and future drawing release checks.

QA does not write feature tests for the programmers. Each seat writes its own tests, as the commit history already does. QA owns the harness, the matrix, and the gate.

---

## 4. How the agent team operates

### 4.1 Seats are sessions

- Each seat is one Claude Code Remote session created by the coordinator, on the `Default` environment, model `claude-opus-5`, checked out from `main`, with `outcome_branch` set to that seat's branch (`seat/kernel`, `seat/occ`, `seat/drawings`, `seat/gpu`, `seat/ui`, `seat/ai`, `seat/qa`, `seat/planner`).
- The seat's charter (its row in §2 plus its §5 work list) goes in as the session's appended system prompt, together with the working agreements below. The seat reads `docs/team-plan.md` and the relevant `docs/phase-*.md` before writing code.
- A seat is long-lived. The coordinator sends follow-up tasks into the same session so its context survives. A seat is only recreated when its context is exhausted or its branch has merged and the next task is unrelated.
- Sessions run under the same permission mode as the coordinator, never more permissive. No seat is spawned in plan mode, since nobody is watching to approve a plan.

### 4.2 Branch and merge flow

1. Seat works on its branch, commits with the existing message shape (what, why, tests, suite numbers, next pointer), pushes after every commit.
2. When a unit of work is done and the suite is green, the seat opens a PR to `main`. Who reports it to Lead is the one reporter in [Cost cuts (2026-09-27, approved by Andrew)](#cost-cuts-2026-09-27-approved-by-andrew).
2a. **Branches auto-delete on merge.** A seat's branch does not survive its PR, so the next task starts from `main`, not from the old branch: `git fetch origin && git checkout -B seat/<name> origin/main`. A merged PR is finished and never carries follow-up work.

2b. **Per-task branches, from round nine.** A seat may use `seat/<name>-<task>` rather than only `seat/<name>` (the lead's call, `docs/decisions.md`). This exists because round eight produced the case it fixes: a second unit of work arriving while the first PR was still open had to either stack on it — widening a PR that was already reviewable — or wait. One branch per unit of work keeps each PR one thing again.

**Two lessons round one and two paid for:**

- **Sandbox clones are shallow.** `git log` in a seat's checkout bottoms out at a
  boundary commit that merely *contains* whatever you are looking at, and that
  commit looks like a root commit. It has misled three seats now — PR #3's
  gitleaks fingerprint, PR #5's copy of it, and PR #6's body calling `d4617bc`
  "the repository's root commit — a squashed import" when it is a spike commit.
  **Run `git fetch --unshallow` before trusting any hash you quote from
  history**, and say in the PR body that you did.
- **Merges to `main` should be spaced.** `concurrency: cancel-in-progress` is
  right for a PR branch and wrong for `main`: six round-two merges landed within
  20 seconds and the `ci` run for `8ed7c48` was cancelled mid-flight by the next
  one, so that commit has no CI result and never will. Andrew decided
  2026-09-06 to limit `cancel-in-progress` to pull requests and edits the
  workflows by hand — seats cannot push `.github/workflows/`. Until that lands,
  the coordinator spaces merges.
3. The coordinator subscribes to the PR, reads the diff, runs the suite, and merges. Nothing else merges. A PR with a red suite is sent back to the seat with the failure, not fixed by the coordinator.

   **Superseded in part on 2026-09-24** by [Operating model (2026-09-24, approved by Andrew)](#operating-model-2026-09-24-approved-by-andrew). Lead merges each finished PR on its own when CI is green. The hardware check and the gitleaks check do not block that merge. There is no batch gate. A red result on a check that does count still goes back to the seat. Choosing the next change by numbered wave, leftover slot, or GPU named pad is the same superseded practice; the stop points are in that section. Seat ownership and the directory rules in §2 are unchanged.

3a. **Running the suite under `-n 8`/`-n 4` for a multi-PR integration check: pass `--max-worker-restart=0`.** `pytest-xdist` reruns a dead worker's tests on a surviving one by default, so a native-code crash (Qt, Mesa, OCC) on one worker can leave the run reporting a clean pass count with only a `[gwN] node down` line to notice — which is how `tests/test_ui_shortcuts.py`'s worker crash (`docs/flake-register.md`) went unseen for several rounds (#295). The flag trades a hidden coverage gap for a loud, attributable failure; use it whenever a run's purpose is to be the record of what several PRs together are worth merging, not only on a seat's own local validation.

3b. **The coordinator runs `scripts/classify_worker_crash.py` on every integration log** (`docs/flake-register.md` §3) — `CLEAN`/`KNOWN_CRASH` don't block a merge on their own, `REGRESSION` goes back to the seat per point 3.
4. Cross-directory changes get a second read from the owning seat before merge. The coordinator asks that seat directly.
5. After every merge, every seat with an open branch merges `main` into its branch on its next task.

### 4.3 Communication

- Seat to coordinator: the one reporter in [Cost cuts (2026-09-27, approved by Andrew)](#cost-cuts-2026-09-27-approved-by-andrew) sends the PR link plus a short status. Reviewers post their verdict on GitHub and tell that reporter, not Lead. Blocked or ambiguous means the reporter says so in its final message and stops, rather than guessing at a decision that belongs to Andrew.
- Coordinator to seat: task messages into the session. One task at a time per seat; the next task waits for the PR.
- Seat to seat: never directly, except a reviewer telling the reporter a verdict as [Cost cuts (2026-09-27, approved by Andrew)](#cost-cuts-2026-09-27-approved-by-andrew) requires. Other questions route through the coordinator so ownership stays clear and Andrew has one place to look.
- Coordinator to Andrew: a batched status in this session, plus the decision log P maintains. Questions for Andrew are collected by P and asked together.

### 4.4 Rules every seat follows

- **Suite green on every push**, and on every PR in CI once Q has it running. Both the pure-Python job and the OCC job.
- **Design doc before code for any phase.** Same pattern as D1 through D4: a `docs/phase-*.md` commit reviewed by P and L, then code.
- **Ownership is directory-based.** A seat does not edit outside its directories without saying so in the PR.
- **`docs/STATUS.md` and `ROADMAP.md` are the planner's files; no other seat edits them, 2026-09-09** (`docs/decisions.md`). A seat states its status change in the PR body instead, and P carries it forward into both documents on the next reconciliation pass. This exists because QA's PR #391 conflicted on `STATUS.md` against a planner reconciliation batch three times in three hours — every seat editing the same two running documents in parallel with the seat whose job is to reconcile them guarantees exactly that.
- **No secrets anywhere.** No token in a URL, script, doc, or commit. Push via the environment's remote.
- **Never skip, disable, or quarantine a test** to get green, except the main-red quarantine in [Process / merge-gate (2026-10-02, Andrew 18:15 CT)](#process--merge-gate-2026-10-02-andrew-1815-ct) rule 3 and [docs/ci-quarantine.md](ci-quarantine.md) (twice red on main in 7 days: `@pytest.mark.quarantine(issue="#N")`, non-strict xfail, plus an issue and a flake-register entry). Fix it or report it.
- **Never rewrite history** on a shared branch. Merge, do not rebase, once a branch has a PR.
- **Andrew stays the decision-maker** on standards (Y14.5 vs ISO), ITAR policy, UX, and anything that spends money (GPU runners, API calls).
- **Tests assert on an error class or a stable code, never on message text** (Andrew, 2026-09-09). A message is prose for a human; it can be reworded for clarity without the underlying failure changing at all, and a test pinned to its wording breaks on that rewording instead of on a regression. Good: `with pytest.raises(FeatureBuildError):` — the class is the contract, and it survives a copyedit of whatever string the code raises with. Bad: `with pytest.raises(RuntimeError, match='could not build the requested radius'):` — a bare builtin distinguished only by matching prose, which is exactly what `docs/assertion-rule-audit-2026-09-09.md` measures and migrates.

**Two cost rules, from round ten.** Both exist because review capacity and the
one self-hosted machine are the team's scarce resources, not because either
practice was wrong:

- **PR bodies are at most 400 words**, plus tables. A body long enough to need
  skimming is a body whose important line gets skimmed past.
- **The full OCC comparison follows [Cost cuts (2026-09-27, approved by Andrew)](#cost-cuts-2026-09-27-approved-by-andrew):** once, on the final head, not on every fold. When it is due, run the OCC-tier suite once before pushing. A red OCC job costs a full
  laptop-queue cycle to discover, and that queue is now measured in hours
  (`docs/STATUS.md` §4 item 1). **You do not need the laptop for this**
  (found 2026-09-09, `docs/gpu-edge-pick-route2-2026-09-09.md`, confirmed
  independently in a second sandbox): `micro.mamba.pm` is blocked by this
  environment's egress proxy, but `conda.anaconda.org` is not, and that is
  the only obstacle.
  ```bash
  curl -Ls -o mm.tar.bz2 \
    https://conda.anaconda.org/conda-forge/linux-64/micromamba-2.0.5-0.tar.bz2
  tar -xjf mm.tar.bz2 bin/micromamba
  MAMBA_ROOT_PREFIX=/tmp/mamba ./bin/micromamba create -y -p /tmp/occ \
    -c conda-forge python=3.12 pythonocc-core=8.0.1.2
  /tmp/occ/bin/pip install -e . && /tmp/occ/bin/pip install pytest pytest-xdist
  QT_QPA_PLATFORM=offscreen /tmp/occ/bin/python -m pytest -m occ
  ```
  A few minutes to solve the env, once per sandbox lifetime. The laptop
  queue exists for GPU and real-display work that genuinely has no cloud
  substitute — OCC alone was never one of those, it was just never tried.
- **Verify with `pip install -e .`, not a bare `pip install <deps>` list.**
  `ezdxf` became a base `install_requires` in PR #146 (the DXF backend), not
  an extra, and a sandbox that installs its own hand-picked dependency list
  instead of the package's own will fail all 12 `dxf`-parametrized tests
  with `ModuleNotFoundError` — indistinguishable from a real backend
  regression until you check `setup.py`. Two seats hit this independently
  the same round. `pip install -e .[ui,export]` (or whichever extras the
  task needs) picks up new base dependencies automatically; a stale
  hand-written list does not.

**Hosted CI minutes are a third scarce resource, discovered round ten.**
GitHub's hosted-runner quota (2,000 minutes/month) ran out on 2026-09-07, from
the volume of parallel seats each running all six checks on every push; Andrew
raised it to 3,000 the same day, and it ran out again the same day. Every
cloud `ci.yml` job fails within seconds while a quota is exhausted — no
runner is allocated, not a test failure. **Andrew's response: `ci.yml` is
disabled entirely** (`docs/decisions.md`) until QA's all-laptop draft (PR #129)
is applied — gitleaks stays hosted, everything else (pure-Python and OCC
tiers alike) moves to the laptop self-hosted runner under `-n 8`, for both PRs
and `main`. **Until that lands, no cloud check runs on anything, and each
seat's own local validation — `ruff check .`, the pure-Python suite, the OCC
tier once before pushing — is the only gate a PR gets before the lead merges
it.** A red or missing check during this window is nobody's PR-specific
failure; verify with a couple of recent workflow runs across the repo before
spending time on it. A second self-hosted runner remains the longer-term
structural fix and is Andrew's decision, the same as the first laptop runner
was.

### 4.5 Order of activation

Seats are spawned in this order, because each step makes the next safe:

1. **Q** first, alone, to land CI and the token-free workflow. Until CI exists the coordinator is the only gate, and eight parallel branches would overwhelm one gate.
2. **P** next, to consolidate the stale status docs so every later seat reads one current truth.
3. **1, 2, 3, 5, 6** once CI is green on `main`. Their two-week lists in §5 do not overlap on files.
4. **4** last, once the self-hosted runner on Andrew's laptop is reporting GPU results on PRs, since its work cannot be tested in the default cloud environment. **Done: spawned 2026-09-06** — the runner has reported the GPU tier since round one, and seat 4 was held back four rounds after that only to keep the merge queue manageable.

## 5. Status: nine rounds closed, round ten in flight

Rounds one through nine closed on 2026-09-07. All nine seats are live. **Phase C1
closed in round seven; Phase D5 closed in round nine and, with §11.6 confirmed on
2026-09-07, closes with nothing outstanding.** Seat 6 is idle for round ten.

| Seat | Through round nine | Next |
|---|---|---|
| Q | CI and the laptop job; markers; sweeps; six ruff rules; coverage baselines; the hardware-runner audit; the NX pre-flight; **the `pdf.py` characterisation, whose strict xfail forced its own removal when the fix landed**; the handoff checks that found real defects | The laptop queue; an environment manifest; F821, `black`, `mypy` |
| P | `docs/STATUS.md` and the decision log; roadmap, README, DESIGN, archived handoffs; ten passes of recorded state; the rollover procedure; the D6 outline; the independence sweep | Round ten candidates; the D6 design doc when Andrew answers §11.6 and the D1 reconciliation |
| 1 | Nine rounds of kernel work through C1.d; REMOVED marking; **the full-part geometry hash**, which found five stale claims in the D1 design doc | The D1 doc reconciliation, once Andrew decides its disposition |
| 2 | The face-binding audit and nine rounds of prediction work — **71 → 642 of 714**, with `turbopump_impeller` and `nozzle` complete and the by-gate table 145 → 64. **Rolled at the end of round eight** | Through-cut floors; the remaining 64 |
| 3 | Layout collision detection; `autodim_for_kendraw`; the D5 design doc; **all nine D5 commits, closing the phase**. **Rolled at the end of round eight**, at the D5.5/D5.6 seam | Phase D6 — the assembly drawing type first |
| 4 | The sparse mate solver; concentric mates made coaxial; `OrbitCamera.fit`; **JAX no longer initialises XLA at import**, and the render benchmark is GPU-timed | Andrew's benchmark re-run; BVH scaling |
| 5 | The named-face inspector; Export STEP fixed; the preview pane; main-window tests that found two bugs | Undo/redo; interactive section plane |
| 6 | The provider interface and ITAR gate; C1.a–C1.e; `Provider.complete`; **per-classification git mirrors** | The probe-in-temp-dir residual; a second provider |

Per-item detail is in [ROADMAP.md](../ROADMAP.md); verified numbers are in
[docs/STATUS.md](STATUS.md) §3.

**Both rollovers worked, and the check is why.** Seats 2 and 3 rolled at the end
of round eight; both replacements shipped substantive work in round nine — the
new OCC session took binding to 642 and the new drawings session closed Phase D5.
QA's independent check of the OCC note found real defects (PR #66), and the
replacement's own first task found the note's hotspot expectation wrong. Two
notes, written in good faith by the seats that knew those areas best, both
carrying errors. §7 step 2 is the load-bearing step.

**What nine rounds proved, restated.** The highest-value finds keep coming from
auditing the *mechanism* rather than the results. Round nine's clearest case:
**every PDF arrowhead the project has ever drawn was mirrored**, on every drawing,
since D3 — found only when someone rasterised a released sheet and looked at it.
The tests all passed, because nothing compared an arrowhead against its intended
direction. Green means nothing asserted is failing; it never means everything
intended is right.

## 6. Decisions and remaining questions

**Decided by Andrew, 2026-09-06:**

- All seats are Claude Code agents. The coordinator runs on Fable 5.1; every other seat runs on Opus 5.
- All GitHub tokens have been deleted. Sessions use the environment's configured GitHub access.

- GPU, OpenGL, and OCC verification runs on Andrew's NVIDIA laptop, which runs the full Kenforma stack. QA installs a GitHub Actions self-hosted runner there so those tests report on PRs automatically; manual runs by Andrew are the fallback until then. No cloud GPU spend.
- Claude is the embedded AI agent for testing and use now. Other AIs will be linked as need and cost arise, so the AI seat builds a provider interface first rather than an Ollama-only path.

**Still open:**

1. Should seats be spawned now, starting with Q? The coordinator is ready to do so on request.
---

## 7. Session rollover

A session that exhausts its window mid-round does not fail loudly; it degrades —
the seat starts re-deriving things it decided an hour ago. This procedure exists
so a rollover is a routine handoff rather than a recovery.

**The threshold is about 300k tokens** (2026-09-07), down from about 70% of the
context window. The reason is cost, not degradation: per-turn cost is dominated
by cache reads of the whole context, so a long session gets steadily more
expensive per unit of work regardless of how well it is still reasoning. On the
busiest seat, cache-read tokens exceeded output tokens by more than 400:1 (§2).
**Nothing else in this procedure changes** — the threshold moved, the handoff did
not.

### The rule

**A seat rolls at the end of a round, never inside one.** A seat with an open PR
is not rolled until that PR is merged or closed. The point of rolling early is
that the seat still has the context to write a good handoff; a seat that waits
until it is stuck writes a bad one.

### The procedure

1. **The seat writes a handoff note** as its last act in the old session, at
   `docs/handoffs/seat-<name>-<date>.md`, and opens it as **its own PR on its own
   branch** — not folded into the seat's last work PR (the lead's call, on QA's
   wording, `docs/decisions.md`). The note is what the lead checks against the
   tree before archiving, so it has to be reviewable on its own; a note buried in
   a code PR gets read as commentary rather than as a claim needing verification.
   Four sections, none of them long:
   - **Where the work stands** — what merged this round, what is half-built and
     where, what is designed but not started.
   - **What I know that the docs do not.** The important one. Dead ends tried and
     rejected, why a piece is shaped the way it is, which test is load-bearing and
     why. This is the content that dies with the session.
   - **Open questions**, and who owns each.
   - **First three things I would do next**, in order.
2. **The lead checks the note against the tree** before archiving anything — the
   commits it cites exist, the files it names are there, the "half-built" claims
   match the diff. A handoff that cannot be checked is a handoff that will
   mislead. **This step has now paid for itself twice**: QA's independent check of
   the OCC note found real defects (PR #66), and the replacement session's first
   task then found the note's hotspot expectation wrong. Both notes were written
   in good faith by seats that knew the area best — which is the argument for
   checking, not against it.
3. **The lead spawns the replacement** from `main`, with the same seat branch
   name and the same session tags, and the seat's §2 charter plus its handoff note
   as the appended system prompt.
4. **The new session's first task is to read and confirm** — its charter, the
   handoff, `docs/STATUS.md`, and the design doc for whatever it is picking up.
   Its first PR should be small enough to prove the pickup worked.
5. **Only then does the lead archive the old session.** Archiving is reversible
   (`unarchive_session`), but the transcript is easier to consult before it is
   filed away.

### What makes this cheap

The reason a rollover is a handoff rather than a rebuild is that the project's
memory is already outside the sessions: `docs/STATUS.md` for state,
`docs/decisions.md` for why, the `docs/phase-*.md` docs for design, and PR bodies
for the reasoning behind each change. That was the planner seat's whole job for
six rounds, and this is the payoff. **A seat whose knowledge is only in its
transcript is the one that is expensive to roll** — which is also the argument
for the handoff note's second section.

### Roll order

**Adopted by the lead, 2026-09-07** (`docs/decisions.md`), including the
two-per-round limit. The first two rollovers — seats 2 and 3 — are scheduled for
the **end of round eight**, with seat Q verifying both notes against the tree
before either session is archived.

Ranked by *what breaks if the session degrades*, not by context used:

1. **Seat 2 (OCC).** Six rounds of accumulated judgement about a matcher whose
   correctness is hard to re-derive — scoring bands, tie-breakers, the cases where
   a global optimum was rejected. `docs/face-binding-status.md` captures the
   *state* well, but the reasoning behind the tuning is thinner than it looks.
2. **Seat 3 (drawings).** Mid-phase on D5, the largest single body of work in the
   plan, and holding four sub-commits at once this round. Rolling between D5.5 and
   D5.6 is the natural seam — D5.6 validates against the spike rather than the
   Python model, so it needs the least inherited context.
3. **Seat 1 (kernel).** Broad surface, but the work is well covered by tests and
   decisions; a fresh session picks it up from the docs more easily than most.
4. **Seat Q.** The harness is self-documenting and `ruff.toml` carries its own
   process notes. Low risk.
5. **Seat 5 (UI), seat 6 (AI), seat 4 (GPU).** Seat 4 is newest and least
   pressured; 5 and 6 are mid-surface with good PR bodies.
6. **The planner seat (P) and the lead (L) roll last**, and not together. Between
   them they hold the cross-seat picture, and rolling both at once is the one
   configuration where nobody can check the other's handoff.

**Do not roll more than two seats in one round.** The lead's review capacity is
the constraint that has governed every activation decision so far, and a
replacement seat's first PR needs closer reading than a settled one's.
