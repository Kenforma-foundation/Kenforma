# Role names for the o-ring glands

**Seat 1 (geometry kernel), 2026-09-09.** Implements the decision the
lead returned on `docs/handoffs/seat-kernel-2026-09-09.md` §3: role
names for the standards helpers, **added alongside** the geometric
names and never replacing them.

The note recorded two decisions as blocking, not feasibility, and
`docs/decisions.md`'s role-names entry answers both: additive, and
spelled the way it spells a standards helper's role — `bore` /
`groove_floor` / `raised_face_top`. So the floor is
`groove_floor`, and the two sides follow it rather than being
shortened. `oring_groove` is one of the five helpers that entry's
backlog names (`thread_hole`, `thread_bolt`, `oring_groove`,
`sae_port`, `flange`); it went first because the handoff note had
already established which params identify a gland.

---

## What the names are

| role | face | why the index is not enough |
|---|---|---|
| `<groove>.groove_floor` | the bottom of the cut | `lateral_2` on a face seal, `lateral_1` on a female radial gland, `lateral_3` on a male one |
| `<groove>.groove_flank_0` | one side | inner on a face seal, lower on a radial gland |
| `<groove>.groove_flank_1` | the other | outer on a face seal, upper on a radial gland |

Both helpers draw the gland as the same rectangle in `(r, z)` —
`[(r_in, z_top), (r_out, z_top), (r_out, z_bot), (r_in, z_bot)]` — and
hand it to `cut_revolve`, so `lateral_<i>` comes out in profile-walk
order and *which index is the floor depends on which way the cut goes*.
Three gland types, three different answers. That is a lookup table a
user should not be keeping in their head to dimension a groove depth,
and it is the whole argument for the role name.

**Both short spellings were already taken**, which is what the
prefix is for. `wall_<i>` is a polygonal cut's numbered side and
`wall_inner` / `wall_outer` an annular cut's: the first draft of this
change used `wall_0` / `wall_1` and
`test_side_plane_implementations_agree` failed eight times, because it
collects every `.wall_<i>` on the shipped examples and hands it to a
side-plane predictor written for extrusions, which cannot place a
revolve's faces. A bare `.floor` would have collided too —
`propagate_cut_sweep` emits one. The first collision was found by
running the suite; the second by reading the file the decision's
spelling had already stepped around.

## The mouth gets no name

The rectangle has four sides; the trough has **three** faces. The
fourth lies in the sealing surface, and OpenCASCADE does not build it —
it splits that surface in two around the groove instead. Measured on
the B-rep for all three gland types: the annulus (or cylinder) that
would be the mouth is present at the floor's end of the cut and absent
at the mouth's, and the groove adds **four** faces to the solid — three
of its own plus the split — where a built mouth would make five.

`propagate_revolve` still names four laterals. That is an older gap and
not this change's to close, but minting a *friendlier* name for the one
face provably not on the solid would be #302's defect in a nicer
wrapper. Three roles for four laterals is the honest count.

## The bug this had to fix first

Both helpers stamp their params **after** `cut_revolve` has registered
the feature — and registration is what propagates names. So at the
moment the groove's faces were named, not one of the keys a recogniser
reads existed yet.

It did not fail uniformly, which is what made it worth a test. A groove
got its roles if and only if some *later* feature happened to trigger a
rebuild. On `oring_piston` that meant the first of two identical
grooves was named and the second was not. Fixed by rebuilding the
registry after stamping; pinned by
`TestTheParamsAreVisibleWhenTheFacesAreNamed`.

## What it costs, measured

**Three `EXAMPLE_HASHES` rows move** — `oring_endcap`, `oring_housing`
and `oring_piston`, and no others out of 54. `part_geometry_hash`
composes face identifiers, so a part that gains a name is a part whose
hash moves even though not one surface of it changed. The lead's brief
said no row would move for a pure naming addition; that held for the
rim naming in #400 because no shipped example had a rounded rim, and it
does not hold here because four shipped grooves do gain names. The
#400 test that says the manifold gains nothing is untouched and still
passes.

**Twelve names the drawings binder cannot place.** `expected_attrs`
returns `unknown` for a role suffix, so the role names are named but
unbound.

**And nothing else moves.** `assign_matches_multi` is a global
assignment, so a name added anywhere can move a binding somewhere else
— a role predicting the same surface as its own `lateral_<i>` would put
the two in competition for one OCC face, and a drawing dimensioning
`FaceGroove.lateral_2` could quietly stop resolving. Diffed whole-part
on all three shipped examples, with the roles and with them withheld
from the assignment:

| example | names | bound, with roles | bound, without |
|---|---|---|---|
| `oring_endcap` | 8 → 11 | 6 | 6 |
| `oring_housing` | 10 → 13 | 6 | 6 |
| `oring_piston` | 14 → 20 | 9 | 9 |

Identical name for name. Teaching the binder to place a role is the
drawings binder's call rather than this change's, and it would have to
answer the competition question first — which of the two names owns the
face, when both predict it exactly.

## What it refuses

`_groove_roles` returns `None`, and no roles are emitted, for: a
revolve with none of the groove params; a gland type it cannot place; a
profile that is not the four-point rectangle the helpers draw; and a
**square** section, where width and depth are within 1% of each other
and the two sides are no longer separable by length. AS568 glands are
never square — Parker makes the groove wider than the o-ring's
cross-section and shallower than it — so the last costs nothing real
and buys a refusal instead of a wrong `groove_floor`.

`oring_seal_type` is deliberately not what decides. `oring_groove`
accepts `seal_type='static_radial'` and still cuts the *axial* profile
(it warns, and `part/_oring.py` says v1 renders only the axial gland),
so a recogniser reading that string would put such a part's floor on a
flank. Roles follow the geometry that was built, and
`test_the_seal_type_string_is_not_what_decides` pins it.
