# Kenforma process (as of 2026-12-02)

## Pipeline

1. **Brief.** Planner picks a SolidWorks-parity gap (usually UI over an already-shipped public API), writes a proto, and marks the brief READY. Lead 2 does not launch before READY.
2. **Launch.** Lead 2 prepends its notes, launches one cloud coding agent (model below), and logs a LAUNCHED line. At most **three** coding agents at a time.
3. **PR.** The agent opens a PR against `main` from a `cursor/<slug>` branch, pushes, and exits. No CI polling, no watch loops.
4. **Review.** Lead 2 routes UI and, for user-visible changes, UX Critique (palette moves need an ack). Area experts (Drawings, Kernel / KR-A, OCC, GPU, FEM) are called in when the change is theirs.
5. **Fix rounds.** Lead 2 may send **two** fix rounds, combining outstanding findings into one brief each time. **Round 3 or later needs Andrew.** Do not merge known-broken behavior just to save a round.
6. **QA2.** After the product findings are down to medium or low, QA2 reviews the exact head and writes PASS or HOLD naming the full sha.
7. **CI table.** When `ci`, `pr-tier`, and hardware quick are terminal on that head, the PR body gets a `## CI` table that names the **full 40-character** head sha. The body checker must print PASS. Short sha mentions anywhere in the body also fail the checker.
8. **Merge.** Lead 2 squash-merges with:

   `gh pr merge N --repo Kenforma-foundation/kenforma --squash --match-head-commit SHA`

   A test-only or clean main-merge delta is re-acked only by the affected seat, not the whole review set.

## Merge bar

All of the following must be true:

- Only MED / LOW findings remain (no HIGH or BLOCKER).
- The owning seat's approval, naming the full head sha, has been relayed.
- UX Critique has acked any palette MOVED rows.
- `ci`, hardware quick, and `pr-tier` (OCC 8.0.1.2) are green on that head. `hw-full` is not a per-PR gate (it runs on `main`, nightly, `workflow_dispatch`, or the `hw-full` label). The gitleaks check is ignored.
- The CI table names the head and the checker prints PASS.
- QA2's PASS, naming the full head sha, has been relayed. A pr-tier bot PASS is not a QA2 verdict.

When the only leftover findings are medium or test-only, Lead 2 merges under the usual bar and files the leftovers as follow-ups (Andrew, 2026-11-16, "Do all") instead of burning a fix round. If a test-only fix still needs a push after two rounds (it would turn CI red), that push is a round 3 and still needs Andrew — as with `#4682` today.

`docs/team-plan.md` still says fix rounds 3+ were pre-authorized on 2026-10-31. **Later standing practice overrides that:** round 3 or later needs Andrew. The older 11-slot "product share" cap in that file is also superseded by the three-slot rule below.

## Feature-first slots

Andrew, 2026-11-30: at least **2 of 3** coding slots hold a real SolidWorks-parity **feature** at all times. Cleanup and follow-up work only rides along. Lead 2's refill asks request features first, never only the cleanup queue. Until 2026-12-01 the order was "UI for shipped APIs first, sheet metal and weldments later"; that deferral has been lifted, and those areas are in active work alongside other parity features.

## What only Andrew decides

- A new public API.
- A save-format, geometry, or shipped-value change.
- A success-to-error or refusal-to-success change on shipped behavior.
- A never-touch exception.
- Fix round 3 or later.
- Closing or deleting a PR or file (merged/closed PR checkout folders on the box are the routine exception).
- A brief outside the plan.
- Runner or admin changes.

An agent's say-so is never Andrew's approval.

## Never-touch files

These files are not edited without Andrew's explicit exception:

`mainwindow.py`, `command_palette.py`, `tests/_ui_window.py`, `feature_edit.py`, `drawing_context.py`, `app.py`, `tests/conftest.py`, `tests/_qt.py`, `primary_chrome.py`, `_hidden_line.py`.

## Grey-row palette rule

Hide a command that cannot run; do not leave it grey in the Ctrl+K list (`#4684` and later). Pin the MOVED queries in the disabled states and check them live against main.

## Efficiency rules (not a dollar cap)

Andrew has never set a dollar cost cap. He does not want to pay twice for the same work, or for busy work; more agents on real work is fine. Do not call these a "cost cap."

- **One owner per PR.** Never launch another run onto a PR that already has an agent.
- **Push and exit.** The coding agent pushes and stops. No polling CI, no sleep or watch loops.
- **No babysitting.** When CI is green and only review remains, end the run; pick reviews up on a wake.
- **No cloud agent for trivial jobs.** Merging main, editing a PR body, or relabeling goes through `git` / `gh`, batched.
- **Check for an existing branch or in-flight fix** before launching, including a fix the original agent may already have pushed.

## Coding-agent model

Every coding launch and every fix-round reply uses model `grok-4.6` with `model_params` `{"effort":"high","fast":"true"}`. No other model for those agents. Seat bots (Lead, Planner, critics) are separate; they still launch coding agents with the settings above.

## Test tiers (Andrew, 2026-09-27)

| Tier | What it runs | When |
|---|---|---|
| **PR (`pr-tier`)** | Affected tests, import neighbors, and a small fixed smoke set (file open, sketch, extrude, drawing export and render) | Every PR, with `ci` and hardware quick |
| **Checkpoint** | Full quick suite | On main every 5 merges, and at least nightly; bisect on failure |
| **Release** | Full OCC, hardware-full, and goldens | Before a tag or anything going public |

Speed and performance gates run in the nightly checkpoint; they do not block a PR merge. A test that goes red on main twice in 7 days is quarantined the same day (`docs/ci-quarantine.md`); the real fix follows under the ticket.

**FONTCONFIG / DPI cells.** Every relaunch and DPI-144 UI cell must set `FONTCONFIG_FILE` to the absolute path of the sans-only DejaVu conf the hardware runner ships (`ci/probe/dejavu-only.conf`). On 2026-12-01, `#4667`, `#4668`, and `#4669` went green on agent VMs and red under that conf. Typical review cells include box fonts and DejaVu at 96 and 144 DPI, and narrow/tall layouts (including 533-wide / 26px).

The full OCC comparison runs **once**, on the final head, not on every fix fold.

## Runners (as of 2026-12-01)

- **`kf-hw-full`** runs only on `kf-runner-gpu-1` (always-on GCP T4; prefer it before the laptop). `libxcursor1` was added 2026-11-17, `libxft2` on 2026-11-28; Andrew added a `cpu` label on 2026-11-29.
- Andrew's laptop `aduggleby` has `kf-laptop` + `gpu` for **real-screen** work only (it lost the `kf-fem` label on 2026-11-17).
- **`kf-fem`** (MOOSE + gmsh) ran only on `kf-runner-cpu-1` since `#3565` (2026-11-01). On 2026-11-29 Andrew finished MOOSE on `kf-runner-cpu-2` and began adding the `kf-fem` label there so FEM jobs can run on that machine too.

Hardware proof for a UI/GPU/Qt PR needs a completed hardware quick run on the exact tip (or a tip that differs only in tests or docs). An offscreen box run does not count for those paths. Details: `docs/self-hosted-runner.md`.

## Other standing rules

- P&ID engineering-design-tool PRs from Andrew's other team (for example `kenforma/pid`) do not touch main Kenforma and need no QA2 verdict; he merges them himself. Lead still checks shared-file touches and CI.
- Closing a PR still needs Lead's (and, for a delete/close decision, Andrew's) OK.
- Commit with a Developer Certificate of Origin (`git commit -s`).
- PR bodies carry `Moves:` and `User-visible change:` lines.
- Tests assert on an error class or a stable code, not on message text.
- Use only the default environment GitHub token; never print it or swap in another token.
