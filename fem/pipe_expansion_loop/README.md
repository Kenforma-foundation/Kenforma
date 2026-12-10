# Process pipe expansion loop

**Phase-2 contract:**
`docs/fem-pipe-expansion-loop-phase2-2026-09-20.md`

One CAD source (`examples/pipe_expansion_loop.kenforma`),
two studies on that same rectangular expansion loop.

- **Path A** — `path_a_shell_linear_static.i` — 2D shell /
  thin-wall linear stress. Mid-surface at
  `MID_R / 2 = (OD + ID) / 4`, thickness `WALL`. Pressure
  only. No heat modules.
- **Path B** — `path_b_solid_thermal.i` — 3D wall:
  conduction, inner pressure, outer convection, thermal
  eigenstrain.

Meshes: `mesh/pipe_expansion_loop_shell.msh` and
`mesh/pipe_expansion_loop_solid.msh`. Same centreline and
\((s, \varphi)\) grid. Laptop commands: `fem/README.md`.
