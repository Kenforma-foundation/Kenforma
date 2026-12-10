# G3 / G8 staffing plan — Kernel

Seat: Kernel. Launched-by: Planner (Lead 2 / Andrew ruling
2026-09-30 5:21 PM CT). Oct 13 release. This file is the STEP 1
plan. Seat reviews it for scope drift before the build is judged.

Refs: [docs/roadmap.md](../roadmap.md) G3 / G8,
[docs/competitive-feature-matrix.md](../competitive-feature-matrix.md)
L60 / L91, [docs/backlog.md](../backlog.md),
[docs/design/fillet-variable-setback.md](fillet-variable-setback.md)
(#2769 spec; #2789 phase 1 on main).

---

## Rows and credit

| Row | Matrix line | Credit |
|---|---|---|
| **G3** | Fillet (edge / face) (L60) | `or` reading (Lead 2 + Kernel): cell starts with `shipped`; setback is the Later row (L235) |
| **G8** | Fillet: CADFS cross-check (L91) | same; moves with G3 |

The later row **Variable / face fillet setbacks** does **not**
move. Stated 84/102 is unchanged until a rescore.

## Public API (match main + spec §1)

```python
part.fillet('Box.top.edge_0', radius=2.0 * mm)              # unchanged
part.fillet('Box.top.edge_0', radius=(1.0 * mm, 3.0 * mm))  # S-shaped two-radius
part.fillet('Box.top', radius=2.0 * mm)                     # unchanged whole-face
```

`radius=(r0, r1)` is OCC's `Add(R1, R2, E)` S-shaped law on **one
named edge**. Equal ends collapse at 12 significant digits (no
`radius_end_si`). No per-vertex law, no `(u, r)` array.

`setback=` stays the #2789 `TypeError`. The sentence now names the
Later row **Variable/face fillet setbacks** (roadmap L235). Replacing
that refusal with a working vertex setback is **not** this PR: OCC
8.0.1 has no setback-distance API (spec §2.1 / L2). The TypeError
**is** the public setback surface.

## Files

- `kenforma/part/__init__.py` — public 2-tuple, collapse, §1.4
  refusals; `setback=` TypeError names the Later row
- `kenforma/ui/gl/compiler.py` — two-radius omit (host sharp; §4
  sentence) via `_note_rounding_undrawn` / `_append_undrawn`
- `docs/competitive-feature-matrix.md` — L60 and L91 cells
- `docs/roadmap.md`, `docs/backlog.md` — G3/G8 state
- `examples/variable_radius_fillet.kenforma` — shipped evidence
- Tests listed below

`export/step.py` two-radius builder, `expected.py`, seam
`max(r_start, r_end)` stay. No `GEOMETRY_HASH_VERSION` bump.

## Tests

- Plain: §1.4 authoring table (test 3, 16), hash freeze (test 4),
  setback TypeError (test 9), undo (test 15)
- OCC 8.0.1 only: public 2-tuple drives `FeatureEvaluator`;
  BRepCheck valid; volume pin **7981.04747** mm³; existing §2
  refusal sentences (tests 1, 2, 8, 10–12, 14, 17)
- CADFS check for G3 and G8 (`tests/test_cadfs_fillet.py`)
- Example + matrix cells start with `shipped` and name the two-radius limits

## Out of scope

- Working vertex setback / `NamedVertex` / `SetBack` / `setback_si`
- Multi-station `(u, r)` law; `Law_Linear`
- Chamfer `distance2=` / #2634 U3
- UI dialog / JARVIS `_fillet` (UI dialog follow-up is #2989;
  computed-radius edit is scope-only:
  [fillet-computed-radius-edit.md](fillet-computed-radius-edit.md))
- #1877, #1826, #1475, #1656 code paths
- GPU variable-radius SDF; DualBrep
