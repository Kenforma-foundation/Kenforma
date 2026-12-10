# Pipe expansion-loop meshes

Consumed from `examples/pipe_expansion_loop.kenforma`.
The CAD host is an in-plane rectangular expansion loop
(inlet stub → 4 × 90° LR elbows → outlet stub).
`generate_pipe_expansion_loop_meshes.py` reads that file's
inch parameters (`pipe_size(2, 40)`, `BEND_R`, `STUB`,
`OUT`, `CROSS`, `MID_R`, `WALL`) and `rename_face` aliases,
then writes both committed meshes of the rectangular loop.

```bash
python fem/pipe_expansion_loop/mesh/generate_pipe_expansion_loop_meshes.py
```

| File | Path | Elements |
|---|---|---|
| `pipe_expansion_loop_shell.msh` | A — mid-surface | QUAD4, thickness is a section property |
| `pipe_expansion_loop_solid.msh` | B — annular wall | HEX8, two elements through the wall |

Gmsh 2.2 ASCII; MOOSE `FileMeshGenerator` already reads this.
The Path B mid-radial node layer is the Path A mid-surface —
same centreline, same \((s, \varphi)\) grid.

Sidesets are the CAD aliases. Generated ids stay valid;
the aliases are what the MOOSE decks quote.

| CAD identifier | Alias | Path A | Path B |
|---|---|---|---|
| `Loop.bottom` | `anchor_inlet` | End-circle lines (fixity) | Annular end (fixity) |
| `Loop.top` | `anchor_outlet` | End-circle lines (fixity) | Annular end (fixity) |
| `Bore.lateral` | `inner_bore` | Shell-plane pressure (kernel on block `steel`) | ID quads (pressure + fluid \(T\)) |
| `Loop.lateral` | `outer_od` | Unused | OD quads (convection) |

The volume / surface block is one isotropic steel body
(`steel`). Do not turn this directory into a mesher
product. Two named study meshes of one part is the whole
job.
