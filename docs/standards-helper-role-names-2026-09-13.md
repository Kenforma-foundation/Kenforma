# Role names for thread_hole, sae_port, and flange

**Seat 1 (geometry kernel), 2026-09-13.** Continues the decision the
lead returned on `docs/handoffs/seat-kernel-2026-09-09.md` §3: role
names for the standards helpers, **added alongside** the geometric
names and never replacing them.

`oring_groove` shipped first (PR #436). This pass covers three of the
four that remained: `thread_hole`, `sae_port`, and `flange`.
`thread_bolt` is still unbuilt — its shaft is one revolve whose
profile changes with shank / runout / tip options, and D1 did not
name those roles.

---

## What the names are

| helper | role | geometric name it sits on |
|---|---|---|
| `thread_hole` | `<hole>.bore` | `.wall` of the tap-drill cut |
| `sae_port` | `<port>.bore` | `.wall` of the tap-drill cut |
| `sae_port` | `<port>_counterbore.counterbore` | `.wall` of the counterbore |
| `sae_port` | `<port>_counterbore.counterbore_floor` | `.bottom` — the seal face |
| `flange` | `<flange>.raised_face_top` | the highest-z annulus (`lateral_6` on RF and RTJ) |
| `flange` | `<flange>_bore.bore` | `.wall` of the central bore |
| `flange` | `<flange>_bolt_seed.bolt_hole` | `.wall` of the seed hole (pattern copies it) |

A flat-face flange has no raised face, so it gets no
`raised_face_top`. A through-cut's floor gets no role — the
propagator already withholds `.bottom` when it can prove the cut is
through, and a friendlier name for a face that is not on the solid
would be #302's defect in a nicer wrapper.

Recognition is by the params the helpers stamp (`hole_role`,
`port_role`, `flange_role`, `flange_face_type`), not by guessing at a
circular cut or a revolve. `thread_spec` is deliberately not what
decides: SAE ports stamp that too, for STEP.

The same post-registration stamp that hid the o-ring roles hid these.
Each helper rebuilds the registry after stamping.

## What it costs

**Four `EXAMPLE_HASHES` rows move** — `tapped_flange`, `sae_manifold`,
`b165_flange`, `b165_rtj_flange`. Naming-only; the solids are
unchanged. `m8_hex_bolt` does not move (`thread_bolt` is not in this
pass).

**The drawings binder cannot place the new names.** `expected_attrs`
returns `unknown` for a role suffix, so the roles are named but
unbound — the same honest cost as the o-ring glands. Teaching the
binder to place them is the drawings seat's call, and it would have
to answer the competition question first (which of the two names
owns the face, when both predict it exactly).
