# Lifting-eye mesh

Consumed from `examples/lifting_eye.kenforma` (bolted pad
eye; aliases still the #1390 contract).
`generate_lifting_eye_mesh.py` reads that file's millimetre
parameters and `rename_face` aliases, then writes a coarse
hex of the envelope: the plate as one block of height
`FLANGE_T + PLATFORM_T` (`PLATFORM_T` is 0 — no raised pad),
the lug as a rectangle, plus the 2×2 bolt holes and the
hoist bore. Crown and root quarter-rounds are CAD-only.
The four bolts are plain M8 clearance holes (Ø 9 mm).

`lifting_eye.msh` — Gmsh 2.2 ASCII; MOOSE
`FileMeshGenerator` already reads this.

```bash
python fem/lifting_eye/mesh/generate_lifting_eye_mesh.py
```

Sidesets are the CAD aliases. Generated ids stay valid;
the aliases are what the MOOSE deck quotes.

| CAD identifier | Alias | Role |
|---|---|---|
| `Flange.bottom` | `mount_face` | Base fixity |
| `Bolt1.wall` | `bolt_1` | Bolt-pattern fixity (front-left M8) |
| `Bolt2.wall` | `bolt_2` | Bolt-pattern fixity (front-right) |
| `Bolt3.wall` | `bolt_3` | Bolt-pattern fixity (back-left) |
| `Bolt4.wall` | `bolt_4` | Bolt-pattern fixity (back-right) |
| `HoistBore.wall` | `hoist_bore` | Hoist load |

`bolt_1`..`bolt_4` moved off the #1390 nested-pattern walls
(`BoltHole` / `BoltRow` / `BoltPattern`) onto four `Part.hole`
bores so the viewport actually cuts all four. Aliases unchanged.

The volume block is one isotropic steel body (`steel`).
Do not turn this directory into a mesher product. One
named study mesh is the whole job.
