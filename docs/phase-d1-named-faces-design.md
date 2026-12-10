# Phase D1 — Named Faces — Design

**Status:** ✅ Done (May 2026). Commits 1-4c shipped; 4d shipped (#504); 4e per-face CAF labels + PMI writer path shipped 2026-09-14 (see §C3). **Commit 5 was never built until 2026-09-08**, when the pattern accessor it specified shipped — see the correction under "Pattern instance addressing".
**Corrected in place, 2026-09-07 (round ten, Andrew's decision).** This
doc described a design; parts of it then stopped matching what shipped,
and a design doc that disagrees with the tree is worse than no doc. Five
claims are corrected below, each marked **⚠️ Corrected** with the date
and the PR that established the fact. Nothing is deleted: where the doc
promised something still worth building, the promise moved to
`ROADMAP.md` as a candidate and the correction says so.
**Sponsor:** Drawings module prerequisite. Drawings reference geometry by symbolic name (`bracket.named_face('mounting_face')`), not by floating-point coordinates, so the part needs a face-naming layer before any drawing work can land.
**Effort estimate:** Originally ~2 weeks across 4–5 reviewable commits. Actual: 7 commits over ~3 sessions (1, 2, 4a, 4b, 4c, plus the seven small follow-up commits for STEP exporter gaps surfaced by Spike 2).
**Prerequisites:** Spikes 1 (TikZ), 3 (named-face propagation) ✅ done. Spike 2 (OCC HLR) ✅ now also done — validated end-to-end against all four shipped parts.

## What Phase D1 delivers

A new `kenforma.geometry` package with three concrete types and one mechanism:

- **`NamedFace`** — identifier + status + provenance. Persists in the registry even after the face is gone from the B-rep, so stale references get precise diagnostics.
- **`FaceRegistry`** — per-Part container tracking all faces, indexed by identifier and by user alias. Lookup APIs for active faces, descendants, provenance trees.
- **`NamedEdge`** — derived from named-face intersections. Edges aren't created directly; they emerge from face pairs. Phase D1 implements the intersection mechanism but defers the full edge naming API to Phase D2 when drawings actually consume them.
- **Face propagation** — wired into every feature mutator on `Part` such that adding, cutting, patterning, or mirroring a feature correctly updates the registry. The algorithm is the Spike 3 algorithm, hardened for production (proper OCC integration where needed, real type signatures, proper testing).

After Phase D1:

```python
part = some_kenforma_part()
print(part.named_faces())                       # list active faces
print(part.named_face('Body.top'))              # look up by identifier
part.named_face('Body.top').rename('mounting')  # alias
print(part.named_face('mounting'))              # look up by alias

# A cut that divides a surface leaves it ONE name owning several faces:
part.cut_extrude(sk, depth=...)
print(part.named_face('mounting').status)       # still ACTIVE
print(len(part.named_face('mounting').edges))   # every edge of every piece

# STEP export carries the geometry and the face names on CAF labels:
part.export_step('foo.step')                    # kenforma/face_name per face
```

> **⚠️ Corrected 2026-09-07 (PR #76 established it; PRs #54 and #57 built
> the model that replaced it).** This block used to show `extrude_0.top`
> identifiers, a `status=SPLIT` after a cut, and `children()` returning
> `split_0, split_1`. None of that is what runs.
>
> **Identifiers** are feature-name based (`Body.top`), not `kind_<N>` —
> already recorded in the closing note, now fixed here too.
>
> **`FaceStatus.SPLIT` and `MERGED` are never assigned.** Grepped in PR
> #76: only `ACTIVE`, `INTERIOR` and `REMOVED` are ever written; SPLIT
> and MERGED are only ever read. Measured over all shipped examples,
> zero faces reach either. So `NamedFace.children()` and
> `descendants()` return empty in practice, `needs_alias` is always
> False, and `DatumFaceSplitError` is unreachable.
>
> **What happens instead is better, and is the shipped model.** When a
> boolean divides a surface, the surface keeps *one* name and that name
> owns *several* OCC faces: `assign_matches_multi` (PR #54) groups the
> pieces and `NamedFace.edges` (PR #57) enumerates across the group. A
> drawing that dimensioned `mounting` before the cut still dimensions
> `mounting` after it, which a parent-plus-children split would have
> broken. The `SPLIT`/`MERGED` enum members and the `children()` /
> `descendants()` / `needs_alias` accessors were the vestige of the
> design this replaced.
>
> **Retired 2026-09-09.** `FaceStatus` has three members —
> `ACTIVE`, `INTERIOR`, `REMOVED` — and the accessors are gone, along
> with `ancestors()` and the `parent_id` field they read (never set by
> any caller), and `DatumFaceSplitError` / `ToleranceFaceSplitError`,
> which guarded a status nothing assigned. Measured across all 888
> faces of every shipped example before removing them: zero with a
> parent, zero children, zero descendants, zero needing an alias. A
> face a later feature consumes still refuses a datum or a tolerance,
> through the consumed error, which is reachable.

> **⚠️ Corrected 2026-09-07 (PR #76 established it).** This block used to
> say "STEP export preserves face names as OCC face attributes — named
> faces survive". It did not, then. `kenforma/export/step.py` used the
> plain `STEPControl_Writer` and said so at the call site. 4d (#504)
> switched the writer to `STEPCAFControl_Writer`. **4e (2026-09-14)
> attaches `kenforma/face_name` on each bound face label** — alias if
> set, else the identifier, as §C3 specified. A single-name face is
> byte-identical to that string; shared faces join unique names with
> `FACE_NAME_SEPARATOR` (`' | '`) after a lexicographic sort.
> `export_step(..., pmi=True)`
> is the GeomTolerance path; default export stays AP214 geometry plus
> the labels. S1 import is still deferred.

What Phase D1 explicitly does **not** deliver:

- Drawings (D2+).
- Auto-dimensioning (D4).
- The rename UI (a small UI follow-up in D2 when the user actually wants to interact with names visually).
- Cross-part face references (no `part_a.face('X')` referenceable from `part_b` — out of scope).

## Design decisions resolved here

### A. Spike 3's three open issues

The three open issues Spike 3 flagged for Phase D1 production work:

**A1. Split counts come from OCC geometry, not from the propagation rule.**

The spike assumed "a cut splits a face into 2 pieces." Reality: an annular cut leaves a single ring-shaped face (1 piece), a cut that loops back can produce 3+ pieces, and a cut that exits the side might split into 2 connected components that the algorithm has to detect.

**Resolution:** The propagation engine asks OCC after each cut: "how many pieces did face X become?" The OCC call sequence is:

1. Apply the boolean (e.g. `BRepAlgoAPI_Cut`).
2. Walk the result's `TopExp_Explorer(shape, TopAbs_FACE)`.
3. For each old face, run `Builder.Modified(old_face)` to get the list of new faces it became.
4. The list's length tells the propagator how many split pieces to create. Length 0 → REMOVED. Length 1 → either continues (same face survived) or became a single new piece; the algorithm distinguishes by comparing the new face's geometry to the old one (same `GP_Pln` or `GP_Cyl` ⇒ continues; different ⇒ single split piece).

This is the only OCC-dependent piece of the propagation logic. Everything else (which feature names a face, how aliases work, status transitions) is pure data and runs identically in unit tests without OCC.

**A2. Merged faces need a GUI affordance, but the GUI is out of D1 scope.**

A `MERGED` face has an identifier like `boolean_union_5.merged(extrude_4.bottom,extrude_0.top.split_1)` — intentionally ugly to prompt renaming. Spike 3 verified this works as intended.

**Resolution for D1:** Mark `MERGED` faces in the registry with an `urgent_rename` flag, queryable as `face.needs_alias`. The kenforma UI displays a small badge next to such faces in the named-faces panel; clicking opens a rename dialog. The UI piece is small (a single QListWidgetItem decoration) and slots into D2's named-face panel work. The D1 deliverable is the `needs_alias` property and the criterion that drives it.

> **⚠️ Retired 2026-09-09; the fact it rests on was measured in PR #76.**
> `needs_alias` shipped and the UI badge with
> it, but no face was ever MERGED, so the badge could not appear. Both
> are gone. The problem it solved — an identifier too ugly to cite —
> does not arise under the shipped model, where a merged surface keeps
> the name it already had.

**A3. Child-vs-descendant lookup needs distinct APIs.**

Spike 3's recommendation: expose `part.face('X').children()` (direct children, one level: `split_0`, `split_1`) vs `part.face('X').descendants()` (all transitive: `split_0`, `split_0.split_0`, etc.).

**Resolution:** Both APIs ship in D1. Plus a third for completeness: `face.ancestors()` (the chain back to the originating feature). All three are computed on demand from the provenance chain stored on each `NamedFace` — no separate graph structure needed. See the API section below.

### B. Decisions baked in from Spike 3

Carrying these forward unchanged. They were validated in the spike; D1 just implements them in production form:

**B1. Three-level naming.**

- **Feature-relative identifier** (the truth): `extrude_0.top`, `cut_extrude_3.wall_0`, `pattern_circular_5.instance_2.top.split_0`. Stable across feature edits.
- **User alias** (the convenience): `mounting_face`, `gasket_seat`, `bolt_bore`. Stored as a one-line `aliases: dict[str, str]` on the Part. Aliases survive as long as their target identifier survives; if the underlying face goes REMOVED, the alias still works for diagnostics but raises if used for a live operation.
- **Computed display name** (the affordance): when listing faces in the UI or in error messages, prefer the alias if present, else the identifier. Implementations of `__repr__` use this.

**B2. Five-state face status.**

`ACTIVE` (on current B-rep boundary), `SPLIT` (was cut into pieces), `REMOVED` (cut clean away), `INTERIOR` (welded inside a union — exists in the B-rep as an internal face but not on the boundary), `MERGED` (combined with another face into one). The registry is append-only on identifiers; status transitions are mutations in place.

> **⚠️ Three states as of 2026-09-09 (the grep is PR #76's).**
> `SPLIT` and `MERGED` were
> retired: nothing ever assigned them, because D1 itself replaced the
> design they belonged to with one name owning several OCC faces.

A stale reference (status ≠ ACTIVE) raises a precise diagnostic: "Face 'mounting' was SPLIT by feature 'cut_extrude_3' into ['cut_extrude_3.split_0', 'cut_extrude_3.split_1']. Use part.named_face('mounting').children() to access them."

**B3. Split faces inherit their original creator.**

Bug caught in the spike: a face split by feature X still has `created_by = original_feature`, not X. This is crucial for pattern_circular — the patterned faces are the ones X actually CREATED, not faces X happens to have touched. The provenance chain (list of features that have touched this face) is separate from the originator.

**B4. Pattern instances get their own namespace.**

For a circular pattern of N instances, instance 0 keeps the original face identifiers (`extrude_3.top`); instances 1..N-1 get `pattern_circular_5.instance_1.extrude_3.top`. The user-facing API papers over the asymmetry: `part.pattern('pattern_circular_5').instance(N).face('top')` does the right thing for all N.

### C. New decisions needed for production

These are decisions Spike 3 didn't address because they didn't matter for simulation. They matter for production.

**C1. Reserved name patterns.**

Identifiers `extrude_N.{role}`, `cut_extrude_N.{role}`, etc. are computed by the propagator. Users must not be allowed to create aliases that look like them — `part.face('mounting').rename('extrude_5.top')` should raise. The reserved pattern is anything matching `r'^[a-z_]+_\d+(\.[a-zA-Z_0-9]+)*$'`. Aliases must be human-readable names: `r'^[a-zA-Z][a-zA-Z0-9_]*$'`, no dots, no leading digits.

**C2. Face naming for every feature type.**

Each feature kind contributes the following named faces. This is the spec — every feature in kenforma needs to be hooked.

> **⚠️ Corrected 2026-09-07 (PR #76 established the drift).** The table
> below is now what the propagators in `kenforma/geometry/_propagation.py`
> actually emit, read off `_PROPAGATORS` and measured against every
> shipped example. The version it replaces promised role names for five
> feature kinds that have no propagator at all, and got three of the
> kinds that do have one wrong. What changed, and why:
>
> - **`extrude` gained the circular and annular cases.** A single circle
>   gives `lateral`; two concentric circles give `lateral_outer` and
>   `lateral_inner` (PR #15). The old table listed only the polygon case.
> - **`revolve` names one lateral per profile segment**, `lateral_<i>` in
>   walk order (PR #36), plus an unnumbered `lateral` kept for the
>   single-segment case. A partial revolve (`angle_rad` < 2π, the
>   key `Part.revolve` writes) also emits `start_cap` / `end_cap`
>   — the sketch-plane meridian and that plane rotated by the
>   authored angle. A full revolution has no caps.
> - **`cut_extrude` emits `wall` for a circular profile** and `wall_<i>`
>   per side for a polygonal one. The old table gave only `wall_<i>`, so
>   every hole in the shipped set was misdocumented.
> - **`cut_revolve` emits `lateral_inner` only.** Its `cap_<i>` were
>   deferred to Commit 3 by the propagator's own docstring; Commit 3
>   shipped without them.
> - **`mirror` prefixes with the mirror feature's *name***, not
>   `mirror_M.` — the same rename the closing note records for
>   identifiers generally.
> - **`thread_hole`, `thread_bolt`, `oring_groove`, `sae_port` and
>   `flange` have no propagators.** They are not primitives: each
>   composes from `extrude` / `cut_extrude` / `revolve`, and its faces
>   are named after the primitives it built (`Flange_bolt_seed.wall`).
>   None of the role names those five rows promised exists anywhere in
>   the tree. Giving them first-class role names would be real work and
>   a real improvement — it is a ROADMAP candidate ("Role names for the
>   standards helpers").

| Feature | Faces it creates |
|---|---|
| `extrude` | polygonal profile: `top`, `bottom`, `side_<i>` per polygon edge. Single circle: `top`, `bottom`, `lateral`. Two concentric circles: `top`, `bottom`, `lateral_outer`, `lateral_inner` |
| `revolve` | `lateral_<i>`, one per profile segment that sweeps a face, in walk order; plus `lateral` for the single-segment case. Numbering rule in `revolve_segments` and `docs/face-binding-status.md` §4a |
| `sweep` | `top`, `bottom`, `lateral`. Binding: a +Z frustum is the two end discs plus a cylinder or cone; a `spine=` line is the same along that line; a constant-radius `spine=` arc is a torus (major = spine radius). An open line-chain spine binds the two path-end discs and the several laterals of `.lateral` — cylinders when the section radius is constant, cones when it tapers (radius interpolated by path length); an open polyline spine (`sk.polyline` of three or more stations) is that same chain; a taper along an arc binds `.lateral` as a canal (linear-radius pipe, not a torus) |
| `loft` | `start`, `end` (first and last section, not world-Z top/bottom). Same polygon vertex count on every section: `side_<i>`. Otherwise `lateral` (circle, ellipse, mixed counts). Binding predicts the section planes; a coaxial two-circle `.lateral` is the frustum; an eccentric circle loft stays unbound on `.lateral`; coplanar polygon sides bind as planes. No fusion-interior pass yet — a loft welded onto an existing cap keeps both names |
| `boundary` | `start`, `end` (first and last direction-1 profile). Same polygon vertex count on every dir-1 section: `side_<i>`. Otherwise `lateral` (circle, ellipse, mixed counts). Direction-2 guides do not add names |
| `shell` | `inner`, `outer` (the new cavity and the shell feature's name for the outer skin). Existing host faces keep their names where they survive — a shell does not replace `Boss.top` with `Skin.outer`. Faces listed in `params['openings']` are marked `REMOVED` so the cavity opens through them |
| `draft` | Nothing new. Host faces keep their names; a draft tilts those faces rather than replacing them. Binding: predicted attrs follow `Part.draft` keys (`faces` / `angle_si` / `direction` / `neutral`) — a plane tilts about the hinge; a cylinder whose axis is parallel to the pull becomes the cone. Registered so the kind reads as handled |
| `thread` | Nothing new. Host faces keep their names; the helical cut or fuse replaces the cylinder locally. Registered so the kind reads as handled rather than unknown |
| `rib` | `top`, `bottom`, and one `side_<i>` per open-profile segment. The open sketch is thickened and filled to the existing body; the new faces belong to the rib. Host faces keep their names where they survive the fuse |
| `mounting_boss` | `top`, `lateral`, `bore`. The free cap, the outer cylinder, and the inner hole. There is no `bottom`: that cap is welded to the host face. Fins mint no identifiers |
| `vent` | `wall`. The grille opening walls. There is no `bottom`: a through grille has no floor, and a blind cut would invent a phantom |
| `thicken` | `top`, `bottom`, and `side_<i>` (or `lateral`) on the new slab, the same spelling as an extrude. A named-face thicken marks the host face `INTERIOR` (welded inside the fuse). A sketch thicken is a new body |
| `offset_face` | Nothing new. Host faces keep their names; the plane moved. Registered so the kind reads as handled |
| `move_face` | Nothing new. Host faces keep their names; the plane moved. Registered so the kind reads as handled |
| `rotate_face` | Nothing new. Host faces keep their names; the plane tilted about an in-plane axis. Registered so the kind reads as handled |
| `wrap` | Nothing new. Host faces keep their names; emboss and deboss raise or cut a patch on the cylindrical face. Registered so the kind reads as handled |
| `flex` | Nothing new. Host faces are marked `REMOVED` — v1 rebuilds a faceted triangle mesh (deflection stored on the feature; default 0.5 % of the AABB diagonal), so names do not survive. Fillet, chamfer, shell, draft, and `named_face` after `bend` or `twist` refuse with `FeatureBuildError`. Registered so the kind reads as handled |
| `snap_hook` | Nothing new. Host faces keep their names; the hook walls are unnamed this slice. Registered so the kind reads as handled |
| `lip_groove` | Nothing new. Host faces keep their names; the lip and groove walls are unnamed this slice. Registered so the kind reads as handled |
| `delete_face` | Faces listed in `params['faces']` are marked `REMOVED`. Healing extends neighbours and does not add names |
| `move_body` | Nothing new. Host faces keep their names; the solid moved (or a copy was placed). Registered so the kind reads as handled |
| `delete_body` | Nothing new on surviving bodies. Faces of the deleted body leave the published set. Registered so the kind reads as handled |
| `split` | One `<half>.body` stem per named half in `params['result_names']` |
| `intersect` | Keep-common remnant; same marks as `intersection`. Registered so the kind reads as handled |
| `derived` | One `<stem>.body` for the derived / mirror part |
| `surface_extrude` | `side_<i>` per profile segment (an open two-point line is `side_0`). No caps: the sketch is swept as a wire. An unreadable profile is one `face`. The result is a surface body, not a solid |
| `surface_revolve` | `side_<i>` per face actually built (on-axis segments mint no name and later indices compact, so `side_k` is the k-th face-producing segment; a closed `sk.line` chain matches a polyline; an open two-point line off the axis is `side_0`). No caps: the sketch is revolved as a wire about a world axis. An unreadable profile is one `face`. The result is a surface body, not a solid |
| `surface_offset` | One `face`. Planar only. The offset is a new surface body; the host keeps its names |
| `planar_surface` | One `face`. One outer boundary; inner loops are holes. Two disjoint outer loops are refused at build. No thickness: the result is a surface body, not a solid |
| `surface_trim` | `side_<i>` per kept face (centre x, then y, then z). The target's names are `REMOVED`; the tool keeps its names. Authored without OCC (no `n_faces`) the trim is one `face`. The result is a surface body, not a solid |
| `surface_extend` | `side_<i>` per grown face (the host's own face order). The target's names are `REMOVED`. `n_faces` is the call-time count. Planar only. Authored without OCC (no `n_faces`) the extend is one `face`. The result is a surface body, not a solid |
| `knit` | Nothing new. Sews existing surface faces (`BRepBuilderAPI_Sewing`). Registered so the kind reads as handled |
| `replace_face` | The host face in `params['face']` is marked `REMOVED`. The replacement surface is consumed and does not add names |
| `import_step` | `<kind>_<i>` per OCC face, grouped by surface kind (`plane_0`, `cylinder_0`, `cone_0`, …). Within each kind the order is the exact tuple `(area, centroid_x, centroid_y, centroid_z)` — no rounding, never `TopExp_Explorer` order. A fillet, chamfer, cut, shell, draft, cut_revolve, or cut_sweep of a named imported face keeps those names on remnant faces by surface identity (a split does not re-sort; a draft matches the predicted tilted plane, or the predicted cone when an imported cylinder is drafted along its axis; an extruded-ellipse lateral matches the infinite extrusion; an extruded-circle lateral matches the infinite cylinder; a revolved-ellipse lateral matches the infinite revolution; a revolved-circle lateral matches the infinite sphere or torus; a revolved-line lateral matches the infinite cylinder or cone). A shell opening is marked `REMOVED` |
| `import_iges` | Same S1 identifiers as `import_step`. XCAF colours are attached when `IGESCAFControl_Reader` gives them; IGESCAF 8.0.1.2 typically drops face names (S1 `plane_*`). Solids and open surfaces both transfer, including a well-formed lone type-128 (`nurbs_face_20x10.igs`, U/V ranges present). B-spline loss is the OCC transfer result: skipped or failed roots, or type-128 DEs whose transfer produced no shape. Those raise or warn `N B-spline surfaces could not be transferred by OCC 8.0.1.2`. |
| `helix` / `polyline_path` | Nothing. A sweep path, not a solid. Registered so the kind reads as handled rather than unknown |
| `sketch_3d` | Nothing. A free 3D sketch used as a sweep path, not a solid. Registered so the kind reads as handled rather than unknown |
| `derived_sketch` | Nothing. A live-linked copy of a 2-D sketch on another plane or planar face (rebuild re-copies `derived_from`; missing source refuses), not a solid. Registered so the kind reads as handled rather than unknown |
| `projected_curve` | Nothing. 3-D curve projected onto a face or bi-projected from two sketches; not a solid |
| `split_line` | `<stem>.split_0`, `<stem>.split_1` — child face IDs for a face split by a projected sketch or datum plane |
| `variable_helix` | Nothing. Multi-segment variable-pitch 3-D helix or flat Archimedean spiral sweep curve; not a solid |
| `reference_axis` | Nothing. A user datum, not a solid. Registered so the kind reads as handled rather than unknown |
| `reference_point` | Nothing. A user datum, not a solid. Registered so the kind reads as handled rather than unknown |
| `coordinate_system` | Nothing. A user datum, not a solid. Registered so the kind reads as handled rather than unknown |
| `scale` | Existing ACTIVE host faces survive unchanged (uniform or non-uniform scaling transform of the solid) |
| `dome` | `cap` (the spherical or elliptical dome cap); the target planar host face is marked `REMOVED` |
| `filled_surface` | `surface` (the N-sided filled surface patch built by `BRepOffsetAPI_MakeFilling`) |
| `indent` | `inner` (the tool-side cavity wall) plus `outer` (the raised wall when `cut=False`) |
| `mid_surface` | `sheet` (extracted thin-wall mid-surface sheet between two opposing faces); host solid faces stay `ACTIVE` |
| `radiate_surface` | `sheet` (parting-line radiated surface sheet along the pull direction); host solid faces stay `ACTIVE` |
| `fillet_setback` | `blend` (setback corner fillet blend); host solid faces stay `ACTIVE` |
| `surface_sweep` | `sheet` (open swept surface along a 2D/3D path via `BRepOffsetAPI_MakePipe`); host solid faces stay `ACTIVE` |
| `pattern_table` | `instance_<i>` per coordinate-table row placing copies of a feature or body at Pint `(x, y[, z])` offsets |
| `insert_part` | `body` (derived solid inserted from another `Part` or `.kenforma` file, fused or multi-body compound) |
| `center_of_mass` | Nothing. Reference mass-properties feature (centroid, volume, surface area, mass, principal inertia tensor); not a solid |
| `split_part` | `<stem>.body_0` (and `<stem>.body_1` when `keep='both'`) — child body anchors from splitting the active solid along a plane |
| `mirror_part` | Existing ACTIVE host faces survive (mirrors active solid across a plane with `merge=True` fuse or `merge=False` compound) |
| `deform` | `bump` (localized point-push/pull freeform deformation cap on a planar face); host faces stay `ACTIVE` |
| `stud` | `shaft` and `tip` (mounting stud boss with optional root undercut groove and tip chamfer); host faces stay `ACTIVE` |
| `snap_hook_groove` | `floor` and `wall` (mating snap-hook receiver groove pocket cut); host faces stay `ACTIVE` |
| `cut_extrude` | `bottom` (the new floor inside the cut) plus `wall` for a circular profile or `wall_<i>` per side for a polygonal one. Binding: `Part.hole(kind='countersink')` `.wall` is the #656 cone (`hole_role='countersink'` plus the same keys STEP `MakeCone` already reads; incomplete stamps stay `unknown`); the bore sibling stays a cylinder. The cut may also consume faces on the host body — that is separate propagation, not naming, and it marks them `INTERIOR` or `REMOVED` |
| `cut_revolve` | `lateral_inner` |
| `cut_sweep` | `wall` or `wall_<i>` as for `cut_extrude`, plus `floor` |
| `pattern_linear` / `pattern_circular` / `pattern_curve` / `pattern_sketch` / `pattern_fill` | Per-instance namespacing as in B4. Instance 0 keeps the source identifiers; 1..N-1 get `<pattern>.instance_<i>.` prefixes |
| `mirror` | The mirrored copy of each named face on the source feature, prefixed with the mirror feature's name |
| `union` / `intersection` / `difference` / `smooth_union` | Nothing. Registered as no-ops; their face effects were deferred to Commit 3 and Commit 3 shipped without them |
| `fillet` / `chamfer` | `<face>.side_<i>.fillet` / `.chamfer`, one per edge of the rounded face, where `i` indexes the `side_<i>` on the far side of that edge — Andrew's decision, 2026-09-08. The neighbours keep their names unchanged: rounding shrinks the two faces either side of an edge rather than replacing them, so there is no `SPLIT` to record. `i` comes from the profile (`_resolve_sketch_n_sides`), the same source `side_<i>` itself comes from, and **not** from the outline §2 proposal `<face>.edge_<N>.fillet`: `NamedEdge`'s `edge_<N>` is ordered lexicographically by 3D start point, an OCC walk, so on a tier with no OpenCASCADE those names would mean different faces than on a laptop. Emitted only where the edge set is derivable (the top or bottom of a polygonal extrude); a rounded `lateral` gets none rather than guesses |
| `fillet_variable` | Same as `fillet`: `<face>.side_<i>.fillet`, one per edge of the rounded face. The neighbours keep their names. Registered so the kind reads as handled rather than unknown |
| `thread_hole`, `thread_bolt`, `oring_groove`, `sae_port`, `flange`, `hole` | No propagator — they compose from the primitives above and their faces carry the primitives' names |

Two notes on the role names:

- **They're the same regardless of how the user oriented the feature.** A sketch on `XY_plane` extruded `+Z` has `top` and `bottom`; a sketch on `XZ_plane` extruded `+Y` also has `top` and `bottom`. The role name describes the face's **purpose relative to the feature**, not its absolute world orientation. This is what makes the names stable.
- **`side_<i>` indices** follow the polyline's vertex order. A 4-sided rectangle has `side_0` through `side_3`, where `side_0` is the edge from vertex 0 to vertex 1. Stable across part edits as long as the polyline's vertex sequence is unchanged.

**C3. STEP face annotation.**

The named face is preserved as an OCC `TDF_Label` attribute on each `TopoDS_Face` in the export. The existing STEP exporter (`kenforma/export/step.py`) already attaches metadata to faces for cosmetic-thread display; named-face annotations use the same mechanism. The attribute key is `kenforma/face_name` and its value is the alias if set, else the identifier.

A face with one name is byte-identical to that string. When two bound names share one `TopoDS_Face`, CAF `AddSubShape` reuses the label. Role names stay separate names on that face (decision 2026-09-09). `TDataStd_Name` holds the alias-or-identifier pieces, joined with `FACE_NAME_SEPARATOR` (`' | '`) after a unique lexicographic sort. `TDataStd_Comment` holds one `kenforma/face_name=<identifier>` piece per name and is the authoritative identifier list. `split_face_names` is the reader. A feature name containing `' | '` is refused at STEP export.

Downstream CAD systems that read OCC attributes (NX, SolidWorks, Inventor at recent versions) will display the names in their feature tree. Systems that ignore the attribute lose nothing — the geometry is intact, only the labels are missing.

> **⚠️ Not built — corrected 2026-09-07 (PR #76).** Everything in C3 was
> specification when this correction landed. 4d (#504) switched the
> writer. **4e (2026-09-14) attaches `kenforma/face_name` on each CAF
> subshape label** — alias if set, else the identifier. Geometric
> tolerances go on those labels only when `export_step(..., pmi=True)`
> and `XCAFDoc_GeomTolerance` can carry an object; otherwise that flag
> raises `PMIUnavailable` rather than writing a partial MBD dataset.

> **⚠️ Clarified 2026-09-28 (PR #2815).** A single-name face stays
> alias-if-set-else-identifier and is byte-identical to the 4e write.
> Shared faces keep every bound name on that one CAF label, joined
> with `FACE_NAME_SEPARATOR` (`' | '`) after a unique lexicographic
> sort. Role names stay separate names on the face. `split_face_names`
> reads the list back. A feature name containing `' | '` is refused
> at STEP export.

**C4. Serialization for the canonical-form hash.**

The architecture doc mentions a "drawing-relevant geometry hash" computed over the faces a drawing references. The hash needs a stable serialization. The canonical form given here was:

```
identifier|alias|status|created_by|provenance:[f1,f2,...]
```

One line per face, sorted by identifier, joined with `\n`, SHA-256.

**✅ Built in round 9, 2026-09-07 (PR #76) — and this section was wrong twice.**

*It said D1 produced the full-part hash. D1 did not.* Nothing computed it: every `hashlib` call in the tree hashed source text, a URL or a colour seed, and `geometry_hash` was carried as a field in three modules — `collab/_remote.py`, `collab/_pins.py`, `drawing/document.py` — without any of them ever filling it in. The planner found the gap (`docs/phase-d6-outline.md`); it is `kenforma/geometry/hashing.py` now.

*And the canonical form above cannot do the job it was specified for.* Every field in that line is a name, a status or a provenance chain, and none of them moves when a dimension does: a 10 mm extrude and a 25 mm extrude give identical identifiers, statuses and provenance, so they give an identical hash. Measured, and pinned as the first test in `tests/test_geometry_hash.py`. Neither change detection nor drawing relevance survives that.

**What was built instead.** The line above is kept — the naming *is* part of the contract, and a rename is a change worth seeing — and geometry is added to it:

- **per feature**: kind, name, and every evaluated SI parameter, including the sketch's entity geometry. A parameter naming another feature (a cut's `sketch`, a pattern's `feature`) folds in *that* feature's hash, so changing a sketch moves everything downstream of it;
- **per named face**: §C4's line plus the hash of the feature that created it;
- **whole part**: the feature hashes in build order and the face hashes sorted by identifier, under a version marker.

Andrew's decision that the hash serves **both** change detection and drawing relevance is why the components are public and not just the total: comparing the per-face map between two builds gives exactly the referenced faces whose geometry moved, so D6 needs no second scheme. D6's remaining work is the *filter* — which faces a given drawing references — not the hashing.

### D. Decisions deliberately deferred

These are real decisions, but not Phase D1 work:

- **Renaming across feature edits.** If the user renames `mounting_face` → `mating_pad` and then re-runs the file (which is the normal kenforma flow), the new alias should persist. This requires either a `.kenforma.lock` file or aliases-in-the-source. Phase D1 implements aliases as a runtime concept; persistence is a small Phase D2 feature.
- **Cross-part face references.** Useful for assemblies (e.g. `assembly.mate(part_a.face('top'), part_b.face('bottom'))`). Out of scope; existing mate API uses face directions (`'+Z'`) which is sufficient.
- **Auto-detection of "primary mating face" for the auto-dim rubric.** Phase D4 work; needs the named-face infrastructure but not its initial spec.
- **Edge-by-edge naming.** Phase D2 will need edges (dimensions reference edge endpoints) but the edge naming derives from face pairs (edge between `top` and `side_0`). The mechanism is implemented in D1 (`NamedEdge` exists with a deterministic name like `extrude_0.top__extrude_0.side_0`), but the user-facing API for selecting edges (`part.named_edge('bottom_left')`) waits for D2 when there's actual use.

## API specification

### Public methods on `Part`

```python
# Listing
part.named_faces() -> list[NamedFace]
    # All ACTIVE faces in the current B-rep. Sorted by identifier.

part.all_named_faces() -> list[NamedFace]
    # Every face the registry has ever known about, all statuses.
    # Used for debugging propagation; users rarely need this.

# Lookup
part.named_face(name_or_alias: str) -> NamedFace
    # Find a face by identifier or by alias. Raises KeyError if not found,
    # FaceNotActiveError if found but status != ACTIVE.

part.has_named_face(name_or_alias: str) -> bool
    # True if a face with this identifier or alias exists in the registry,
    # regardless of status. False if not found.

# Aliases
part.rename_face(identifier: str, alias: str) -> None
    # Set or change the alias for the face with the given identifier.
    # Raises ValueError if alias matches a reserved pattern, or if another
    # face already uses this alias.

part.clear_alias(identifier_or_alias: str) -> None
    # Remove the alias.

part.aliases() -> dict[str, str]
    # alias → identifier mapping. Useful for serialization.
```

### Public methods on `NamedFace`

```python
face.identifier: str            # the feature-relative truth
face.alias: Optional[str]       # the user-friendly name, if set
face.display_name: str          # alias if set, else identifier
face.status: FaceStatus         # ACTIVE / REMOVED / INTERIOR (SPLIT and
                                #   MERGED retired 2026-09-09)
face.created_by: str            # name of the feature that created this face
face.provenance: list[str]      # chain of features that have touched it
face.needs_alias: bool          # True if MERGED-status; prompts rename UI

# Lookup
face.children() -> list[NamedFace]
    # Direct children only (one level): split_0, split_1, etc.
    # Empty list if face is not SPLIT.

face.descendants() -> list[NamedFace]
    # All transitive descendants (recursive).

face.ancestors() -> list[NamedFace]
    # The chain back to the originating face (i.e. the face whose identifier
    # this face's identifier is a suffix of).

face.rename(alias: str) -> None
    # Shortcut for part.rename_face(self.identifier, alias).
```

### Pattern instance addressing

> **⚠️ Not built — corrected 2026-09-07 (PR #76). Shipped 2026-09-08.**
> For fifteen months `part.pattern()`, `PatternRef` and `InstanceRef`
> did not exist. This was Commit 5, which the implementation order below
> still lists and which the status line at the top of this doc never
> mentioned dropping.
>
> What existed throughout was the addressing itself: the propagators
> emit the identifiers, so an instance face has always been reachable as
> a string — `part.named_face('ToothPattern.instance_1.GapCut.wall')`
> resolves, and `spur_gear` has 23 of them (23 namespaced plus instance
> 0, for 24 teeth). Only the typed accessor was missing, and its value
> is that it spares a caller from building that string by hand.
>
> **It is now `kenforma/geometry/pattern_ref.py`**, pinned by
> `tests/test_pattern_instance_accessor.py`. One thing is worth knowing
> beyond the spec below: `.face(role)` resolves through
> `Part.named_face`, so aliases and the not-ACTIVE diagnostics behave
> identically whether a caller arrives by string or by accessor — this
> is addressing, not a second lookup path.
>
> Building it turned up a **circular-pattern defect**, fixed the same
> day: `_pattern_propagate` read `count` and never looked at `skip`,
> while the evaluator's loop honoured it, so
> `Ring.instance_1.Hole.wall` was a name for a hole that was never cut —
> four cut and six named on a 6-hole ring with `skip=[1, 3]`.
> `circular_pattern_skips` is now the single definition the propagator
> and the accessor share, the same shape `linear_pattern_extent` took
> after #302. Skipping is by index and does not renumber.

The API this section specified:

```python
part.pattern(pattern_name: str) -> PatternRef
pattern_ref.instance(i: int) -> InstanceRef
instance_ref.face(role: str) -> NamedFace
    # Returns the face for this role on this pattern instance. The role
    # is the original (pre-pattern) role name like 'top'; the pattern
    # namespacing is handled internally.

# Example:
part.pattern('ToothPattern').instance(2).face('wall')
    # would resolve to 'ToothPattern.instance_2.GapCut.wall'
```

What works instead, today:

```python
part.named_face('ToothPattern.instance_2.GapCut.wall')
```

### Internal types

These exist but users don't call them directly:

```python
class FaceStatus(Enum): ACTIVE | SPLIT | REMOVED | INTERIOR | MERGED

@dataclass
class NamedFace:
    identifier: str
    status:     FaceStatus
    created_by: str
    alias:      Optional[str]
    provenance: list[str]
    parent_id:  Optional[str]    # for split children; points to the original

class FaceRegistry:
    # Owned by Part, manipulated by feature propagation rules. Not public API.

class NamedEdge:
    # Implemented but not surfaced in the public API in D1.
    # Phase D2 exposes part.named_edge('X').
```

## Propagation algorithm

The algorithm is Spike 3's algorithm, hardened. Each feature kind has a propagator function that takes `(registry, feature_name, feature_params)` and mutates the registry. The dispatch happens inside `Part._register_feature`, right after the FeatureNode is appended.

### Order of operations in `_register_feature`

```
1. Push undo snapshot (already there, from Tier 5)
2. Append FeatureNode to self._features
3. Update self._feature_index
4. Call propagate(self._face_registry, node)   ← NEW for Phase D1
5. Return node
```

Step 4 is the integration point. The `propagate` function dispatches on `node.kind` and runs the appropriate propagator. New feature kinds added in future work need a matching propagator function.

### Per-feature propagators

For each feature kind in C2, there's a function in `kenforma/geometry/_propagation.py`:

```python
def propagate_extrude(reg, node):
    """Adds top, bottom, side_<i> faces. Doesn't touch existing faces
    unless the extrude is positioned to merge with an existing solid
    (which is a boolean operation, handled in propagate_boolean)."""

def propagate_cut_extrude(reg, node):
    """Adds wall_<i> and bottom faces. Walks the existing ACTIVE faces;
    for each face the cut passes through, asks OCC for the split count
    and creates the corresponding split children. Marks parent SPLIT."""

# etc. — one per feature kind
```

The propagators are pure data manipulation except where C1's OCC integration is required (cut_*, mirror, boolean_*). The pure-data ones run identically in unit tests without OCC, which is most of the test coverage.

### OCC integration boundary

A thin wrapper layer in `kenforma/geometry/_occ_query.py` exposes exactly the OCC queries the propagators need:

```python
def face_split_count(shape_before, shape_after, face_id) -> int
def face_was_removed(shape_before, shape_after, face_id) -> bool
def face_became_interior(shape_before, shape_after, face_id) -> bool
```

These are called only by propagators that need them (the cut-and-boolean family). The wrapper imports `OCC.Core.*` lazily — propagators that don't need OCC don't trigger any OCC imports.

This is the boundary where the spike's pure-Python simulation transitions to production. Spike 3 verified the algorithm; Phase D1 connects the algorithm to OCC's actual geometric answers via this wrapper.

## Edge cases worth flagging explicitly

These are scenarios that the propagator needs to handle correctly. They mostly fall out of the design but are easy to miss.

**Sketch-only features.** Sketches go through `_register_feature` too (as `kind='sketch'` nodes) but don't produce faces. The propagator's dispatch table has a no-op entry for `kind='sketch'`.

**Reference geometry.** `XY_plane`, `XZ_plane`, `YZ_plane`, `offset_plane(...)` exist as datums but aren't faces on the B-rep. They're addressed separately via `part.XY_plane` etc.; the named-face registry doesn't track them.

**Failed features.** If a feature raises during execution (e.g. a sweep with degenerate inputs), `_register_feature` is never called and the registry is untouched. The Part's state is consistent.

**Undo.** Undo restores a snapshot of the Part's state. The face registry needs to be part of that snapshot — extend `_snapshot_state` and `_restore_state` to deep-copy the registry alongside `_features`. The registry's API supports this (it's a single dict; `copy.deepcopy` works).

**Suppress / unsuppress.** A suppressed feature is excluded from rebuild but its FeatureNode is still in `self._features`. Faces from a suppressed feature should be marked `INTERIOR` (effectively, the rebuild skipped them). Unsuppress restores them to whatever status the registry had pre-suppress. This works cleanly because face status is a per-feature consequence — re-running propagation on the active feature list rebuilds the registry deterministically.

The cleanest implementation: instead of incrementally mutating the registry, **rebuild the registry from scratch from the active feature list on every rebuild**. The cost is O(F·avg_propagator) where F = number of features; for typical parts (10s of features) this is negligible. The benefit is that suppress/unsuppress/undo all just trigger a rebuild and the registry comes out right.

This shifts D1 from incremental propagation to from-scratch rebuild. It's a simpler design and easier to test. Adopting it.

## Implementation order

Five reviewable commits, ~one per session:

### Commit 1: Data types only

- `kenforma/geometry/face.py` — `FaceStatus` enum, `NamedFace` dataclass.
- `kenforma/geometry/registry.py` — `FaceRegistry` class with all lookup methods (`active_faces`, `by_alias`, `get`, `children`, `descendants`, `ancestors`, etc.).
- `tests/test_geometry_face.py` — unit tests for the data types in isolation, no Part involvement.

Reviewable in isolation: no changes to Part, no propagation logic, no OCC. ~200 lines code + 250 lines tests.

### Commit 2: Propagators (no OCC), Part integration, from-scratch rebuild

- `kenforma/geometry/_propagation.py` — propagator functions for every feature kind. The cut/boolean propagators use placeholder split-counts (always 2 for cuts, deterministic INTERIOR for booleans). This is wrong but lets all the non-OCC tests pass and exercises the wiring.
- `kenforma/part/__init__.py` — extend `Part.__init__` with `self._face_registry`; extend `_register_feature` to call `propagate(registry, node)`; extend `_snapshot_state` / `_restore_state` for undo integration; add the public methods (`named_faces`, `named_face`, `has_named_face`, `rename_face`, `clear_alias`, `aliases`, `pattern`).
- `tests/test_geometry_propagation.py` — unit tests for propagators against placeholder split-counts.
- `tests/test_part_named_faces.py` — integration tests on the public Part API.

After this commit, named faces work end-to-end for any geometry where the OCC split count happens to be 2 — which covers most real parts in the shipped examples. ~600 lines code + 400 lines tests.

### Commit 3: OCC integration

- `kenforma/geometry/_occ_query.py` — the three OCC query functions (`face_split_count`, `face_was_removed`, `face_became_interior`). Lazy import; degrades cleanly if pythonocc-core isn't installed.
- `kenforma/geometry/_propagation.py` — update cut/boolean propagators to use the OCC queries instead of the placeholder count.
- `tests/test_geometry_occ_integration.py` — integration tests against the shipped STEP examples (uses pythonocc when available; skips with reason otherwise).

After this commit, the propagator gives correct results for all geometry kinds. ~300 lines code + 200 lines tests.

### Commit 4: STEP exporter completion (split into 4a–4e)

Spike 2's first run revealed that the existing STEP exporter
(``kenforma/export/step.py``) skips most feature kinds:
``pattern_linear``, ``pattern_circular``, ``mirror``, ``union``,
``difference``, ``intersection``, ``smooth_union``, ``sweep``,
``fillet``, ``chamfer``, ``shell``, ``loft``. It also only
recognizes sketches built via ``sk.polyline([...])`` or
``sk.circle(...)`` — sketches built from individual ``sk.line(...)``
calls (still a closed polygon, just constructed entity-by-entity)
silently produce empty extrudes. The bracket and pipe_reducer
parts came out empty as a result; the flange came out without
its bolt pattern.

These gaps block both Spike 2 (the OCC HLR validation needs real
geometry to project) and Phase D2 onwards (drawings need
populated STEP exports). Originally Commit 4 was scoped just to
"STEP face annotation via STEPCAFControl_Writer." Expanded to
cover the exporter gaps that are now visible:

**4a — Closed-loop-of-lines detection.** ``sk.line(A,B); sk.line(B,C);
...; sk.line(D,A)`` is the bracket-flange pattern. Extend
``_resolve_sketch`` (or add a new helper) to detect a closed
loop of lines/arcs and treat it as an implicit polyline. ~50
lines code + ~30 lines tests. Unblocks bracket's Boss1 extrude.

**4b — Pattern propagation.** Implement ``_apply_pattern_linear`` and
``_apply_pattern_circular`` in the FeatureEvaluator. Use
``BRepBuilderAPI_Transform`` for the per-instance translation/
rotation, then ``BRepAlgoAPI_Fuse`` to union each instance back
into the accumulator. ~60 lines each + ~30 lines tests. Unblocks
bracket's HolePattern and flange's bolt pattern.

**4c — Sweep support.** Implement ``_sweep`` using
``BRepOffsetAPI_MakePipeShell`` (or the simpler
``BRepOffsetAPI_MakePipe`` for single-section sweeps).
~80 lines code + ~40 lines tests. Unblocks pipe_reducer.

**4d — Boolean primitives + mirror.** Add ``union`` /
``difference`` / ``intersection`` dispatch entries reusing the
existing ``_fuse`` / ``_cut`` helpers plus a new ``_intersect``.
``smooth_union`` treated as plain union for now (fillet-on-union
is its own feature, deferred). Mirror via ``BRepBuilderAPI_Transform``
with a mirror ``gp_Trsf``. ~50 lines code + ~30 lines tests.

**4e — STEPCAFControl_Writer migration + named-face annotation.**
The original Commit 4 scope: switch from ``STEPControl_Writer``
to ``STEPCAFControl_Writer`` driven by an OCAF document. Attach
the named-face identifier as a TDF_Label attribute on each
TopoDS_Face. While we're touching the exporter, also set
``GeomAbs_G1`` continuity on tangent edges so HLR can classify
smooth edges (fixes the ``vsm=0`` finding from Spike 2's first
run). ~200 lines code + ~150 lines tests.

After all five sub-commits: Spike 2 can be rerun with all four
parts producing valid SVGs. The OCC HLR pipeline is end-to-end
validated; Phase D2 can begin.

Estimated total: ~600 lines code + ~280 lines tests across
~5 sessions.

### Commit 5: Pattern instance addressing + edges + cleanup

> **⚠️ Never built — corrected 2026-09-07 (PR #76). Landed 2026-09-08.**
> Of the five items below, only `kenforma/geometry/edge.py` shipped at
> the time. `part.pattern(...)`, `PatternRef` and `InstanceRef` now
> exist in `kenforma/geometry/pattern_ref.py` rather than in
> `kenforma/part/__init__.py` — `Part.pattern` is the entry point and
> the two ref types live with the rest of the geometry naming — and the
> tests are `tests/test_pattern_instance_accessor.py` rather than the
> `tests/test_part_pattern_addressing.py` named below. See the
> correction under "Pattern instance addressing".

- `kenforma/part/__init__.py` — implement `part.pattern(...)` and the `PatternRef` / `InstanceRef` helper types.
- `kenforma/geometry/edge.py` — `NamedEdge` data type. No public API in D1; just the type and the deterministic naming.
- `tests/test_part_pattern_addressing.py` — tests for the pattern API.
- Update `skills/kenforma-author/SKILL.md` to mention named faces and the pattern instance API.
- Update `docs/drawings-architecture.md` Phase D1 status to ✅ Done.

~250 lines code + 250 lines tests + skill update.

### Total

~1500 lines code + ~1250 lines tests, across 5 commits. Each commit independently reviewable; each leaves the suite green; the suite grows by ~30-50 tests at each step.

## Test strategy

Spike 3's evaluation framework is the template:

- **Per-propagator unit tests** in `tests/test_geometry_propagation.py`. Each propagator gets a small handful of tests covering its base case + one or two edge cases.
- **Cross-part integration tests** in `tests/test_part_named_faces.py`. Each shipped example part gets a smoke test confirming the named-face registry is populated and queryable.
- **Stress test** mirroring the spike's 20-feature stress test: a manufactured Part with many features, asserting the registry stays correct (no identifier collisions, all expected faces present and ACTIVE).
- **OCC integration tests** in `tests/test_geometry_occ_integration.py`, skipping when pythonocc isn't installed (`pytest.importorskip('OCC')`).

The intent is that the existing 935 tests stay green (Phase D1 doesn't change any existing semantics — it adds a new layer), and the suite grows by ~150–200 tests across the five commits.

## Risk register

Issues that might delay Phase D1 or require redesign:

**R1. OCC's `Builder.Modified()` doesn't give us what we expect.** The OCC API for "given an old face, what new faces did it become" is `BRepBuilderAPI_MakeShape.Modified()` for boolean operations and `BRepBuilderAPI_MakeShape.Generated()` for additive ones. Both are well-documented but have edge cases. Mitigation: write a small probe at the start of Commit 3 that exercises `Modified` against a known-good cut and verifies the result count matches expectation. If the API is unreliable, fall back to face-centroid matching (compare each new face's centroid to the old faces' centroids; small distance = continuation of the old face).

**R2. Performance with many features.** The from-scratch rebuild on every mutation is O(F × propagator-cost). For a 50-feature part with cut/boolean propagators averaging 10ms (real OCC calls), that's 500ms per mutation. Acceptable for the UI but visible. Mitigation: cache the registry per-feature-list-prefix so rebuilding after a single new feature only runs one new propagator. Implemented if needed; not done up front.

**R3. STEP face name attributes lost on round-trip through some CAD systems.** OCC writes TDF_Label attributes per AP242, but some readers ignore unknown attributes. Mitigation: name attributes are decorative — if they're lost, the geometry is still correct, the user just loses the labels. Document this explicitly in the STEP export docs.

**R4. The user creates aliases that look like identifiers.** Caught by the reserved-name regex from C1. Test coverage required.

**R5. Pattern instance count is variable (the user picks N at part-construction time).** Propagator handles this — it loops over `node.params['count']` to generate instance namespaces. No design issue, just a thing to remember when writing tests.

## What "Phase D1 done" looks like

Five commits landed on `main`. Suite at ~1100+ passed (up from 935). Examples sweep still 25/26 (rocker_arm pre-existing). The shipped examples all have populated face registries: `examples/bracket.kenforma` has `extrude_0.top`, `extrude_0.bottom`, `extrude_0.side_0..3`, with the hole pattern generating `cut_extrude_1.wall_*` × 4. STEP exports carry the names. The kenforma-author skill mentions named faces in its API reference.

> **⚠️ Corrected 2026-09-07 (PR #76); half of it closed 2026-09-08.**
> Two of those were not what happened. **Four commits landed, not
> five** — Commit 5's pattern accessor was not built until 2026-09-08,
> fifteen months after this section declared it done. And **STEP exports
> now carry the names on CAF face labels** (4e, 2026-09-14); 4d had
> already switched the writer. The bracket's registry is real, and its
> identifiers read `Body.top`, `Body.side_0..3` and `Cut1.wall`, per the
> identifier-format note below.

Phase D2 (Drawing, Sheet, OrthographicView) can begin. The first drawing will reference faces by name, and they'll resolve correctly.

## Closing note (May 2026)

Phase D1 declared done at Commits 1-4c with 4d and 4e deferred. Differences from the original plan:

**Identifier format.** The design doc shows identifiers like `extrude_0.top`. Production uses the *feature name* rather than `kind_<N>` — so a feature named `B1` produces `B1.top`. Cleaner because feature names are already user-meaningful, and the user often picks them deliberately (`mounting_boss.top` is more useful than `extrude_3.top`).

**Reserved-identifier check uses a whitelist, not a regex.** The original `[a-z_]+_\d+` pattern would have rejected reasonable user aliases like `bolt_bore_1` and `gasket_seat_3`. Switched to a frozenset of known feature kinds. Adding a new feature kind requires updating the whitelist — correct behavior, since the new kind introduces new reserved names.

**STEP exporter completion expanded Commit 4 substantially.** Spike 2 surfaced that the exporter was silently skipping `pattern_linear`, `pattern_circular`, `mirror`, `union`, `difference`, `intersection`, `smooth_union`, `sweep`, plus rejecting sketches built from individual `sk.line()` calls. Each gap blocked one or more shipped parts from producing geometrically complete STEP output. Commit 4 split into:

- **4a — Closed-loop-of-lines detection.** Pure-Python helper that walks a sketch's individual `SketchLine` entities, builds an adjacency graph by SketchPoint identity, and detects a single closed loop. Unblocks bracket.
- **4b — Pattern propagation.** Per-feature seed-shape cache + `BRepBuilderAPI_Transform` per instance + `BRepAlgoAPI_Fuse`/`Cut` based on additive flag. Handles 1D and 2D linear patterns and full/partial circular patterns. Unblocks bracket's hole pattern and the flange's bolt pattern.
- **4c — Sweep.** Frustum via `BRepPrimAPI_MakeCone` (or `MakeCylinder` for equal-radii sections). Discovered kenforma's `sweep` is a specialized concentric-frustum constructor, not a generic profile-along-path sweep, so the OCC implementation is much simpler than `BRepOffsetAPI_MakePipeShell` would have been. Unblocks pipe_reducer. Also discovered the `BRepPrimAPI_MakeOneAxis.IsDone()` quirk — the inherited IsDone doesn't reliably report success right after construction; canonical pythonocc pattern is to call `.Shape()` directly and let it raise.

**Commits 4d and 4e deferred.** Neither blocks Phase D2:

- **4d (booleans + mirror)** — `union`/`difference`/`intersection`/`smooth_union`/`mirror`. The `_fuse` and `_cut` helpers already exist; just need dispatch entries and a new `_intersect` via `BRepAlgoAPI_Common`. None of the four shipped Spike 2 parts uses these directly. Wire it up when a real part needs it.
- **4e (STEPCAFControl_Writer + named-face TDF_Label attributes + GeomAbs_G1 continuity hints)** — G1 shipped with 4d (#504). Per-face `kenforma/face_name` labels and the `pmi=True` GeomTolerance writer path shipped 2026-09-14. Default export stays AP214 geometry plus the labels. A single-name face is byte-identical to that 4e string; shared faces join unique names with `FACE_NAME_SEPARATOR` (`' | '`) after a lexicographic sort (`split_face_names` reads them). A feature name containing `' | '` is refused at STEP export. S1 import is still deferred.

**Spike 2 validated end-to-end** on all four shipped parts:

| Part | Faces | Edges | HLR output |
|---|---|---|---|
| bracket | 10 | 32 | 12 edges projected (rectangle + 4 holes) |
| coffee_mug | 12 | 48 | 27 edges projected (silhouette + handle + finger hole) |
| pipe_reducer | 6 | 20 | 30 edges projected (3 sections + bore through them) |
| b165_flange | 16 | 36 | 15 edges projected (OD + 8 bolt holes + raised face) |

Visual readability fixed in a follow-up to the spike (`c436d26`): line weights bumped from sub-pixel drafting standards to ~1.4 px visible / 1.0 px hidden with `'6 3'` dash pattern. SVGs are now clearly readable at default zoom.

**Commit log for Phase D1:**

| Hash | Scope |
|---|---|
| `e8f45fb` | Design doc |
| `1afeeac` | Commit 1: data types |
| `504352f` | Commit 2: propagators + Part integration |
| `ba099c2` | STEP export: drop broken SetNameMode call |
| `ce2da99` | STEP export: fail on empty compound; add diagnostic |
| `a174e08` | Diagnostic script import fix |
| `575b8b6` | Spike 2: multi-root STEP read + describe_shape |
| `1395765` | Commit 4a: closed-loop-of-lines |
| `301e24b` | Commit 4b: pattern_linear + pattern_circular |
| `4b76f8d` | Commit 4c: sweep |
| `f1693a4` | 4c follow-up: drop IsDone gate |
| `5180c78`, `49d3580`, `1ce7f16`, `c436d26` | Spike 2: expand HLR categories, diagnostics, readability |

Suite at end of Phase D1: **1113 passed, 25 skipped, 0 failing**. Examples: 25/26 (rocker_arm pre-existing).
