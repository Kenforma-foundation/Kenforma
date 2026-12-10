# Role names for thread_bolt

**Seat 1 (geometry kernel), 2026-09-13.** Finishes the decision the
lead returned on `docs/handoffs/seat-kernel-2026-09-09.md` §3: role
names for the standards helpers, **added alongside** the geometric
names and never replacing them.

`oring_groove` shipped first (PR #436). `thread_hole`, `sae_port` and
`flange` followed (PR #467). This pass is `thread_bolt`, which #467
left open: one revolve whose profile changes with shank / runout /
tip, and D1 did not name those roles as segments of that revolve.

---

## What the names are

| helper | role | geometric name it sits on | origin |
|---|---|---|---|
| `thread_bolt` head | `<bolt>_head.head_top` | highest-z annulus (`lateral_2` on hex / socket / button; `lateral_0` on a flat head) | D1 |
| `thread_bolt` head | `<bolt>_head.head_side` | the cylinder (or the countersink cone) | D1 |
| `thread_bolt` shaft | `<bolt>_shaft.shank` | the major-diameter cylinder | D1 `shank_lateral`, `_lateral` dropped |
| `thread_bolt` shaft | `<bolt>_shaft.runout` | the taper from major to minor | **invented** — D1 had no name |
| `thread_bolt` shaft | `<bolt>_shaft.thread` | the minor-diameter cylinder | D1 `thread_lateral`, `_lateral` dropped |
| `thread_bolt` shaft | `<bolt>_shaft.tip` | the chamfer cone, or the flat end disc when `tip_chamfer=False` | D1 |

D1's original §C2 row (the table the 2026-09-07 correction replaced)
promised `head_top`, `head_side`, `shank_lateral`, `thread_lateral`,
`tip`. The `_lateral` suffix is dropped the same way #467 dropped it
from D1's `bore_lateral` / `counterbore_lateral`: a role sits
*alongside* `.lateral_<i>`, so repeating the geometric word is noise.
That is the other helpers' vocabulary (`bore`, `bolt_hole`,
`raised_face_top`), not a new scheme.

**`runout` is newly coined.** D1 named shank, thread and tip as if
they were separate features. It did not name the taper
`thread_bolt(runout=True)` draws between them. The helper's own
parameter is `runout`, so the role is `runout`.

## What is deliberately unnamed

The shaft's z=0 disc (`lateral_0`) and the head's matching underhead
get no role. After the fuse the disc is interior, and a friendlier
name for a face that is not on the solid would be #302's defect in a
nicer wrapper. D1 did not name either face.

The sharp shoulder left when `runout=False` (a radial step from
major to minor) is likewise unnamed. It is not the runout, and D1
did not name it.

A fully-threaded bolt has no shank cylinder, so it gets no `shank`.
A bolt with `runout=False` has no taper, so it gets no `runout`.
Roles follow the geometry that was built.

## Recognition

By `fastener_role` (`head` / `shaft`), which only `thread_bolt`
stamps, plus the stamped `thread_major_si` / `thread_minor_si` that
identify which cylinder is the shank and which is the thread.
`thread_spec` is deliberately not what decides — SAE ports stamp
that too, for STEP.

The same post-registration stamp that hid the other helpers' roles
hid these. `thread_bolt` rebuilds the registry after stamping.

## What it costs

**One `EXAMPLE_HASHES` row moves** — `m8_hex_bolt`. Naming-only; the
solid is unchanged. No other shipped example calls `thread_bolt`.

**The drawings binder cannot place the new names.** `expected_attrs`
returns `unknown` for a role suffix, so the roles are named but
unbound — the same honest cost as the other four helpers. Teaching
the binder to place them is the drawings seat's call, and it would
have to answer the competition question first (which of the two
names owns the face, when both predict it exactly).
