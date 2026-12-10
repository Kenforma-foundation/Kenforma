# Where a leader lands on a face — STATUS §4 item 21

**Measured 2026-09-08** on `main` at `762c2f6`, before and after the fix. The
crops are `drawings/bracket_gdt.kendraw` and `drawings/bracket.kendraw` rendered
through the SVG backend at 4 px/mm.

---

## What was wrong

`ViewFace.attach_point()` returned the projected region's **centroid**, so a
leader stopped in the middle of the face. Every leader tip on the released
`bracket_gdt` sheet, read off the live drawing:

| annotation | face | region | tip, sheet mm |
|---|---|---|---|
| datum **A** | `Boss1.bottom`, back-facing | 8 points, the whole plate | **(216.0, 175.0)** |
| datum B | `Boss1.side_3` | 2 points, a line | (292.2, 175.0) |
| datum C | `Boss1.side_0` | 2 points, a line | (216.0, 225.8) |
| ⏥ 0.050 | `Boss1.top`, front-facing | 128 points, the whole plate | **(216.0, 175.0)** |

**Datum A and the flatness frame resolved to the same point** — and that is the
defect stated exactly. The two faces are opposite sides of a plate, so they
project to one outline; an attachment at that outline's centre cannot tell them
apart, and A's leader crossed the whole part to reach it.

**B and C were right by accident.** Their faces are edge-on, so their regions are
*lines* — and a line's bbox centre lies on the line. Nothing about the rule was
working; the geometry was degenerate in a way that hid it.

## The rule

Cast a ray from the centroid toward the symbol and land where it leaves the
region's convex hull. **An edge-on region is returned unchanged**, because its
centroid is already on the feature — which is why B and C do not move.

| annotation | before | after |
|---|---|---|
| datum A | (216.0, 175.0) | **(146.3, 225.8)** — top edge, toward its box |
| datum B | (292.2, 175.0) | (292.2, 175.0) — unchanged |
| datum C | (216.0, 225.8) | (216.0, 225.8) — unchanged |
| ⏥ 0.050 | (216.0, 175.0) | **(292.2, 138.1)** — right edge, toward its box |

The two no longer coincide, and neither leader crosses the part.

## `bracket_gdt`, before and after

![before](bracket-gdt-before.png)

![after](bracket-gdt-after.png)

## `bracket`, the same rule on a surface-finish symbol

The Y14.36M symbol had no explicit `pos`, so it offset from the *centroid* and
ended up sitting inside the plate pointing at its middle. It now offsets from the
attachment, which is on the outline — so the symbol sits outside the part and its
leader touches the surface, which is what the standard asks for.

![before](bracket-finish-before.png)

![after](bracket-finish-after.png)

## What this does not fix

A datum on a **back-facing** face is still identified in a view that cannot show
it. Landing on the outline stops the leader crossing the part and stops two faces
sharing one point, but no leader into a top view can distinguish a plate's top
face from its bottom face — for that, `bracket_gdt` would need a front view, or
datum A would move to a face the view shows. That is an authoring change to the
`.kendraw`, not a resolver change, and it is not in this fix.
