# Kenforma FEM stack — MOOSE on libMesh; VisIt for results

**Decided by:** Andrew, via the lead, 2026-09-19.
**Status:** Active. Recorded so later FEM seats start from the
choice, not from a stack debate.
**Logged in:** `docs/decisions.md` (2026-09-19 FEM stack entry).

Lean pointer, not a design novel. STATUS / ROADMAP left to Planner.

---

## Stack

Product FEM path:

- **MOOSE** — application / coupling layer.
- **libMesh** — finite-element kernel.
- **Exodus → VisIt** — results path. VisIt is the viewer.

That is the product kernel and the viz path. Later seats target
this stack, not a second FE library.

## Physics phases

1. **Linear static** first.
2. **Heat + thermal stress** soon after.
3. **Nonlinear stress** later.

Do not start a later phase as the first spike.

## Non-goals

- **CalculiX** may be a disposable demo spike only. It is not the
  product kernel. Do not productize it without superseding the
  2026-09-19 decision.
- **deal.II** is not the chosen stack. Same rule.
- **In-app fringe plots** stay deferred while VisIt is enough.

A later seat that wants a different kernel or an in-app plot
writes a new decision entry. It does not silently widen this one.

## First spike outline

Keep the first slice a straight line:

1. **Study contract** — what the run is asked, units, BCs, and
   what "done" means for a linear-static case.
2. **Mesh** — a mesh the study can consume; not a mesher product.
3. **MOOSE linear elastic** — one linear-static solve on libMesh
   through MOOSE.
4. **Exodus** — write the result in the format VisIt already
   reads.
5. **VisIt** — open that Exodus file and look at it.

That is the spike. Coupling, heat, nonlinear stress, and in-app
fringe plots are later work, not this outline.

Consequence: a future FEM seat or spike aims at MOOSE / libMesh
and Exodus→VisIt. CalculiX and deal.II stay off the product path
until a newer entry says otherwise.
