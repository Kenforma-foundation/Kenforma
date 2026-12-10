# Kenforma status (morning of 2026-12-02, America/Chicago)

Snapshot taken around 09:35 AM CT, with `#4682` round 3 included at 09:34 AM CT. Confirm live heads and checks before acting; this is not a live dashboard.

**Main:** `cd811eadccf4f416fe30d4fe797f3e7b848d2956`  
Merged `#4683` (bladerow row-identity OCC checks run nightly only) at 07:54 AM CT.

Andrew paused the team at 09:23 AM CT. New launches stopped. In-flight PRs were to be finished and merged only. Lead 2's 08:50 AM request for the next READY brief was cancelled.

Open PRs at this snapshot: **131**. **15** were updated in December and are the in-flight set below. **116** were last updated in November and are not in today's merge queue (see [Other open PRs](#other-open-prs)).

CI conclusions are not copied here. Many of these heads still had `ci`, hardware, or `pr-tier` queued or in progress this morning; the GitHub token used for this snapshot could not list check runs. Confirm checks on the tip before merge.

## In-flight PRs

| PR | What | Head (full sha) | State this morning | What it still needs |
|---|---|---|---|---|
| [#4690](https://github.com/Kenforma-foundation/kenforma/pull/4690) | l39_687 Circular Pattern… (Instances to Skip), cmd_108 | `6d8987e9c43726593f485960123105545a6583f2` | Opened 09:19 AM CT; tree matched the proto. Routed to UI (held) and UXC. Own tests passed in the six font/DPI setups; full OCC not yet run. Symmetric was refused (evaluator ignores it). | UI + UXC review, any fix rounds, OCC once on the final head, QA2, CI table, merge. |
| [#4689](https://github.com/Kenforma-foundation/kenforma/pull/4689) | l39_686 Advanced Hole…, cmd_107 | `9d1c23e0377bf13f4a023f5fe423cc405420fda1` | Opened 09:13 AM CT; tree matched the proto. UXC r1 NOT PASS (HIGH: refusal note sits in the body scroller and is invisible at 144 DPI; MED: stale offer after an edit without re-run). Round-1 fix sent at 09:31 AM CT without waiting for UI r1. | r1 push, UI (including the new head), UXC delta, QA2, CI table, merge. Land-order note: this PR and `#4682` both take palette query `ed h`. If `#4689` merges first, `#4682` adds `cmd_107_` to SIBLINGS in its Hem tests. |
| [#4688](https://github.com/Kenforma-foundation/kenforma/pull/4688) | l39_684 Mirror Components… (Andrew approved the API 05:43 AM CT) | `385376263bd4d309074621e23ebf564083b509c1` | Round-1 fix pushed 08:31 AM CT (refuse mates on a mirrored copy; fail closed when local symmetry cannot be verified; other pins). Kernel and KR-A delta PASS at this head. UI r1 was still outstanding on the new head. | UI r1 (then a second fix round only if UI finds something), full OCC once, QA2, CI table, merge. |
| [#4687](https://github.com/Kenforma-foundation/kenforma/pull/4687) | l39_685 Check Drawing release rows | `3e1882e44929b82d31effcb3fcc4ac4cfaadcd9a` | Round 2 (last) at this head. Drawings delta PASS and UXC delta PASS relayed; QA2 asked. Two tests fail at 120 DPI on this head **and** on main `cd811ead` (base-red, not caused by this PR). | UI delta on this head, QA2 PASS, green CI, CI table, merge. |
| [#4686](https://github.com/Kenforma-foundation/kenforma/pull/4686) | l39_683 Wrap onto Cylinder / Cone… | `4d63cd5fb04e2550a4981d25e30b6bd6dfebb700` | UXC r1 NOT PASS is on file and still needed a GitHub relay with the combined round-1 fix. UI r1 was in flight earlier this morning. | Finish or collect UI r1, relay UXC, combined r1 fix if still needed, then QA2, CI table, merge. |
| [#4685](https://github.com/Kenforma-foundation/kenforma/pull/4685) | l39_682 Relief… (bend relief), cmd_103 | `3377471502a4a9319547dc1868fd969323f694d0` | Round 2 (last), rebased onto current main. UI and UXC delta PASS already name this full sha. QA2 HOLD at 09:31 AM CT: product is PASS-ready; HOLD is process-only (CI not terminal; no `## CI` table). | Terminal green CI, CI table (body-only is enough if the sha is unchanged), QA2 flip to PASS, merge. |
| [#4684](https://github.com/Kenforma-foundation/kenforma/pull/4684) | l39_680 Explode Block…, cmd_101 | `cc4d76147307a39dbe77df8f7ed965eab6c23680` | Round-2 fix at this head. UXC and UI delta PASS relayed. QA2 was asked. | QA2 PASS, green CI, CI table, merge. Prefer to merge this before `#4689` if both are ready, only if land-order still matters for palette tests. |
| [#4682](https://github.com/Kenforma-foundation/kenforma/pull/4682) | l39_681 Hem…, cmd_102 | `8118b52db70ac455a036a761b5e8ed8355e3f8ca` | Product at the previous head was clean. QA2 HOLD at `7bb5fb6f…` was a test-only parity table (27 Flat Pattern MOVED rows). Andrew approved round 3 for that re-pin only (2026-12-02 09:22 AM CT). Round 3 pushed at 09:34 AM CT; UXC/UI carry and QA2 were asked. | UXC/UI carry on `8118b52d…`, QA2 PASS, green CI, CI table, merge. See land-order note under `#4689`. |
| [#4681](https://github.com/Kenforma-foundation/kenforma/pull/4681) | l39_679 Zebra Stripes… | `0320072bb5e044decd45191f2a6df21d62f41d33` | UI r2 NOT PASS at this head (preview squash; honesty +2 px suite red). Last fix round sent at 08:58 AM CT (those highs, plus a layout pin and hide-when-disabled). The r2 push may still have been in flight at the pause. | r2 head, UI / UXC delta, QA2, CI table, merge. |
| [#4680](https://github.com/Kenforma-foundation/kenforma/pull/4680) | l39_678 Length of Path… | `869c483420b8851ea15b7f5299585484c8aac6c1` | In the QA2 / CI / merge queue (reviews already in). | Green CI, CI table, QA2 PASS (or flip), merge. |
| [#4677](https://github.com/Kenforma-foundation/kenforma/pull/4677) | l39_675 Swept Boss Along 3D Sketch… | `c99efc1b29cbe32e1d55c0e304c716d30d505f7f` | Same queue. | Green CI, CI table, QA2 PASS (or flip), merge. |
| [#4670](https://github.com/Kenforma-foundation/kenforma/pull/4670) | l39_671 Weldments / structural member | `028c2ac6275adc7df94ed27d91f7eef0045d7bfd` | Rebased onto `cd811ead` (merge-only) after `#4683` moved the bladerow OCC checks to nightly, so this PR can merge. Fresh CI was started at 07:54 AM CT. | Green CI, CI table, QA2 flip (merge-only delta), merge. |

cmd_106 was unused. The next free command slot is **cmd_109** (for l39_688 on resume).

## Waiting on Andrew

| PR | Task | Head | What is asked | Brief |
|---|---|---|---|---|
| [#4673](https://github.com/Kenforma-foundation/kenforma/pull/4673) | l39_673 Static Study… (KL-41) | `4dca832f70d86476b2361e6aefc6092156e81568` | **Round 5** | `fix4673_r5.txt` |
| [#4676](https://github.com/Kenforma-foundation/kenforma/pull/4676) | l39_674 Equation Driven Curve… (KL-43) | `64cfcdf7572d8205c862208e2273e599b75692af` | **Round 3** | `fix4676_r3.txt` |
| [#4668](https://github.com/Kenforma-foundation/kenforma/pull/4668) | l39_669 Display States… (KL-37) | `e87daabfdd1bd8f995b1e6adf95b25c38b49b4a2` | **Round 3** (live width under the DejaVu conf; UXC +3 px, UI 534 vs 531) | `fix4668_r3.txt` |

`#4682` round 3 was asked this morning and **already approved** (see the in-flight table). Do not re-ask it.

## Known follow-ups

Logged by reviewers this morning; some may not yet be filed as tickets. A later head can close one of these.

| PR | Level | Item |
|---|---|---|
| `#4687` | LOW | `_mm_sig3` prints values under `5e-7` mm as `0` (needs a sub-micron band). Drawings and UXC both noted this. |
| `#4687` | NIT | When only one view is over the 20-view cap, the row still says "fix these" (should be "fix it"). |
| `#4682` | MED | The `ensureWidgetVisible` pin is vacuous (a mutant survives). QA2 FU-1 at `7bb5fb6f…`. |
| `#4682` | LOW | Haystack unpinned (FU-2); undeclared query `e te` takes a grey Text… row that is not a live row (FU-3). |
| `#4685` | MED | The 13→26→13 restore pin is green but has a pin gap (mutants it does not kill). UI and QA2. |
| `#4685` | LOW | `DEPTH_INSIDE` copy. |
| `#4684` | LOW | Queries `od` / `ode` are not live. |
| `#4681` | MED | Follow-ups MED-3, MED-4, and MED-6 from the UI r2 review (r2 itself was aimed at HIGH-A, HIGH-B, MED-1, and MED-5). |
| `#4689` | LOW | `NOT_CUT` was not verified (no pythonocc on the UXC box). Queries `adv hole`, `cbore`, `tapped hole`, and `hole stack` return nothing; `counterbore` / `countersink` find only "Mark as" rows. The row is live in sketch (parity with Hole Wizard on main). Size 3 shows M8 while Element 3 is None. |
| `#4688` | LOW | Kernel N1: `NO_SOLID` `plain_copy` — left for UI r1. |

## Backlog / next features

From the Planner's pause note (`/workspace/out/pause/planner-state.md`, ~09:35 AM CT). All of today's launched briefs (l39_680–687) had Planner rulings 1–10 accepted; none were NEEDS-ANDREW at launch.

1. **l39_688 Sweep twist law** (Twist Along Path…, planned cmd_109). Stopped before proto, brief, or a gate-log line. Scratch was on the Planner box under `/tmp/r1548p_*`. On resume: re-pin to the new main, **do Sweep alone**. A circle profile is unchanged by a twist law, so refuse that case. Loft continuity options are weak (ignored unless smooth or `max_degree < N-1`; `max_degree` 1 builds the same as 2; a 2-section loft ignores them) — do not bundle Loft into this brief.
2. Loft continuity options, only for 3+ sections where the evaluator honours them. Small; could be bundled later.
3. Gaps that need a **new kernel API**, so they need Andrew: Dome, Indent, Deform, Freeform, Split Line, Scale, Curve Through XYZ, Emboss, Composite Curve (kernel work is still in open `#3642`).
4. Parked or Andrew-gated: hole table, filled/ruled surfaces, assembly features, Convert Entities from Component (parked until `#3979`).
5. Later slices: opposite-hand parts and saved mirror links (Mirror Components slice 2+, needs Andrew); Circular Pattern Symmetric (evaluator ignores it; needs a kernel slice); datum/edge axes for Circular Pattern; a kernel fix for Advanced Hole's side-face no-cut quirk (a KR-A brief).

`#3935` Lip / Groove UI is held on Andrew's call.

Gap write-ups from today (on the Lead/Planner box, not in this repo): `/workspace/out/sw_parity_gaps_2026-12-02.md` and `/workspace/out/sw_parity_gaps_2026-12-02b.md`. Brief index: `/workspace/out/briefs/l39_index.md`.

## Other open PRs

116 open PRs were last updated in November 2026 and were not in this morning's merge queue. This snapshot does not invent a verdict for each of them. Notable ones that already appear in the plan:

| PR | Note |
|---|---|
| [#3935](https://github.com/Kenforma-foundation/kenforma/pull/3935) | Lip / Groove UI; held on Andrew's call. |
| [#3642](https://github.com/Kenforma-foundation/kenforma/pull/3642) | Kernel: helix / project_curve / composite_curve; still open, tied to the Composite Curve gap. |
| [#3629](https://github.com/Kenforma-foundation/kenforma/pull/3629) | Kernel: dome / scale / indent. |
| [#3666](https://github.com/Kenforma-foundation/kenforma/pull/3666) | Kernel: split line. |
| [#3709](https://github.com/Kenforma-foundation/kenforma/pull/3709) | OCC: Part.deform. |

Several late-November PRs (`#4650`, `#4643`, `#4641`, `#4628`, and a cluster of follow-up / CI pins around `#4609`–`#4602`) were last touched 2026-11-29 or 2026-11-30; treat them as stalled or parked until someone re-reads each one.

P&ID work from Andrew's other team is out of this merge gate; he merges those himself.
