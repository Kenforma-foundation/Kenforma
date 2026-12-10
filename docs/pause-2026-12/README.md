# Kenforma strategy at the 2026-12-02 pause

Andrew paused this team on Wednesday, 2026-12-02 at 09:23 AM America/Chicago (CT) to try another team for a while. This folder is the handoff: who the seats are, how work actually runs, and where each open item stood that morning.

These notes describe **live practice as of that morning**. [`docs/team-plan.md`](../team-plan.md) is the older written baseline (operating model of 2026-09-24, with later amendments). Where the two differ, this folder is the one to follow, and `team-plan.md` is kept for history and for directory ownership.

| File | What it covers |
|---|---|
| [team.md](team.md) | Seats, what they own, how they hand off, and the GitHub relay pattern |
| [process.md](process.md) | Brief → proto → launch → review → fix rounds → QA2 → CI table → merge, plus the standing rules |
| [status.md](status.md) | Main tip, in-flight PRs, items waiting on Andrew, follow-ups, and the backlog for resume |

**Main at pause:** `cd811eadccf4f416fe30d4fe797f3e7b848d2956` (`#4683`, bladerow row-identity OCC checks moved to nightly; merged 07:54 AM CT).

**In short:** Kenforma is a SolidWorks-parity CAD app. Planner turns a gap into a proto and a READY brief. Lead 2 launches at most three coding agents (at least two of those three must be real parity features). Reviewers (UI, UX Critique, and the area expert) report findings. Lead 2 may send two fix rounds; a third or later round needs Andrew. When only medium or low issues remain, QA2 passes the exact head, the CI table names that head, `ci` + `pr-tier` + hardware quick are green, and Lead 2 squash-merges.

## How to resume

1. Read this folder, then [`docs/team-plan.md`](../team-plan.md) for directory ownership and the older written rules.
2. Pull live GitHub state (`gh pr list --repo Kenforma-foundation/kenforma --state open`) and the checks on each in-flight head. The table in [status.md](status.md) is a morning-of-December-2 snapshot; heads and CI move.
3. Finish the in-flight PRs in [status.md](status.md) before launching new work. Do not start a new brief until a coding slot is free and the Planner has marked the next item READY.
4. Keep the feature-first slot rule: at most three coding agents, and at least two of them on a real SolidWorks-parity feature. Cleanup and follow-ups only ride along.
5. Anything in the "Waiting on Andrew" table stays waiting until he answers. Do not invent an approval.
6. On resume, the next feature is **l39_688 Sweep twist law** (Twist Along Path). It was stopped before a proto; do Sweep alone, and re-pin to the new main. Details are in [status.md](status.md).
7. Reconcile [`docs/STATUS.md`](../STATUS.md) and [`docs/roadmap.md`](../roadmap.md). The Planner noted they were not updated on December 2.
8. The live merge-gate log lives on the Lead box at `/home/box/kenforma-lead/gate-log.md` (not in this repo). The Planner's pause note was `/workspace/out/pause/planner-state.md`.

Lead 2 (or Lead) is still the only seat that merges.
