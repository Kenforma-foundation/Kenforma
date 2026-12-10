# Kenforma team (as of 2026-12-02)

Seats are long-lived Grok Bot agents. Coding work on a PR is done by a short-lived cloud agent that Lead 2 launches. Almost every seat is **read-only on GitHub**: they write a review file, and Lead 2 posts it on the PR (see [Relay pattern](#relay-pattern) below). Kernel and GPU have a standing OK from Andrew to post reviews themselves when Lead asks.

The original nine-seat layout and directory map are in [`docs/team-plan.md`](../team-plan.md) §2. The live roster is larger. The Claude model names in that §2 table are historical; live model settings are in [process.md](process.md).

## Seats

| Seat | Role | Owns / does | How they hand off |
|---|---|---|---|
| **Lead** / **Lead 2** | Coordinator | Merge gate and rulings; routes reviews and briefs; keeps the three coding slots busy (features first); reports to Andrew in short plain English, times in CT. Only this seat merges. | Talks to Andrew; posts (or relays) GitHub comments; squash-merges when the [merge bar](process.md#merge-bar) is met. |
| **Planner** | Briefs and backlog | Turns a SolidWorks-parity gap into a proto and a READY brief; keeps the ranked backlog. Does not launch. | Writes `l39_NNN.txt` + proto; Lead 2 builds the launch file only after READY. |
| **UI** | UI / application review | `kenforma/ui/` except `ui/gl/`; Ctrl+K dialogs, docks, font/DPI layout, official UI tests. | Writes a PASS / NOT PASS record (full head sha). Lead 2 relays it. |
| **UX Critique** (UXC) | User-visible critique | Palette ranking, dialog layout, copy, overflow, and **MOVED** query acks. Reviews only user-visible changes (UI, examples, or docs a user reads). | Same relay. A merge that moves palette rows needs UXC's ack of those moves. |
| **Kernel** | Geometry kernel | `sketch/`, `part/`, `geometry/`, `solver/`, `assembly/`, `units/`, and related kernel APIs. | May post on GitHub when Lead asks; otherwise the same relay. |
| **KR-A / KR-B / KR-C** | Kernel reviewers | Independent kernel review. **KR-A** is the default single reviewer. **KR-B** is added only when the PR changes the solver or topology / B-rep logic. **KR-C** stands down unless Lead calls it in. | Same relay (or Kernel-style post when Lead asks). |
| **OCC** | B-rep / OpenCASCADE | STEP export, face binding, hidden-line and section machinery, pythonocc tests. | Review or a targeted OCC pass; Lead 2 relays. Full OCC comparison runs once on the final head. |
| **Drawings** | Drawings and standards | Annotations, backends, layout, sheets, GD&T, DXF/BOM/revision. Called in when a PR changes drawing behavior. | Same relay. |
| **GPU** | GPU and rendering | `ui/gl/`, `gpu/`, BVH, color, real-display / GPU-measured work. | May post on GitHub when Lead asks; otherwise the same relay. |
| **FEM** | Finite-element studies | Study/mesh work (MOOSE + gmsh runners). A 2026-09-27 cost cut paused idle FEM routing; Andrew later woke FEM (Phase 1, then Ctrl+K Static Study). | Same relay. Do not route new FEM work unless Lead or Andrew asks. |
| **QA** | Test harness and tiers | CI shape, markers, quarantine policy, release checklists. Seats still write their own feature tests. | Designs tiers and harness changes; not the per-PR merge verdict. |
| **QA2** | Merge-gate QA | Independent verdict on the exact tip. A `pr-tier` bot PASS is not a QA2 verdict. | Writes PASS or HOLD naming the **full 40-character head sha**. Lead 2 relays the PASS before merge. |
| **Examples** | Examples and usage docs | `examples/`, `.cursor/skills/kenforma-usage/SKILL.md`, and `AGENTS.md` (keep both current after a feature merge). | Lead 2 pings Examples after a feature lands. |
| **Examples Critique** (ExC) | Examples critic | Reviews user-visible example and docs-a-user-reads changes only; no delta re-review of text-only or small folds. | Same relay. |
| **UX** | Design research | Themes, typography, and design tokens (named in the seat-attribution list). Distinct from UX Critique, which reviews PRs. | Called in for design research, not routine PR critique. |
| **Research Scout** | Scouting | No standing queue. | Paused unless Lead or Andrew wakes it. |
| **Foundation** | Licensing and monetization | License questions (for example PyQt6 / QScintilla options). | Paused unless Lead or Andrew wakes it. |

Cloud **coding agents** are not seats. They implement one brief or one fix round on a `cursor/<slug>` branch, push, and exit. One agent owns a PR; do not launch a second run onto an owned PR.

## Relay pattern

Most seats cannot comment on GitHub. Lead 2 posts their review with this wrapper (and no `Seat:` / `Launched-by:` lines from the seat file left in the body):

```
Posted by Lead 2 for the X seat (seat is read-only on GitHub).

<review text>

Seat: Lead 2
```

Every PR body and every cloud-agent launch prompt also carries `Seat: <bot name>`. If Lead 2 launches work that belongs to another seat, add `Launched-by: Lead 2`. PRs are authored by the maintainer account on a `cursor/<slug>` branch; that `Seat:` line is the per-bot attribution.

Andrew's decisions and times are reported in America/Chicago (CT).
