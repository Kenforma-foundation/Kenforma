# Top-down + bottom-up — Insert part + Insert new part

Phase-1 spec only. No product code in this commit.

Matrix row, exact: **Top-down + bottom-up**
([`docs/competitive-feature-matrix.md`](../competitive-feature-matrix.md) L111,
Assemble without fear / Insert / structure, must-have, 1 point).
Kenforma cell today: `Partial (Python/API-first; UI hybrid incomplete)`.
Baselines: SolidWorks Yes, NX Yes, Fusion Yes.

Issue **#2762** (body **unverified**: `gh api` 403, GraphQL unresolved,
public URL 404). Brief is the launch prompt plus backlog L90
([`docs/backlog.md`](../backlog.md)): the assembly UI cannot insert
an existing part or create one in context; that is Python-only today.

Seat: UI. Branch: `cursor/sc-topdown-insert-part`. Base: `012ff5cb`.
L110 **Insert part / subassembly** stays `shipped`. L112 **In-context
/ edit in place** stays later. No edit-in-place chrome here.

Overlap on this fetch: open PRs matching `insert`, `"in context"`,
`assembly insert`, `top-down`, plus remote heads matching
`insert` / `topdown` / `in-context` / `new-part` — none build this
UI. Neighbours: U6 triad (#2635), C1 `RemotePart` insert, File → New.

## What already ships

| Piece | Where | What it is |
|---|---|---|
| `Assembly.insert` | `kenforma/assembly/__init__.py:1355` | Path or `RemotePart` → `PartInstance`. Name defaults to `{stem}_{n}` (`:1432–1436`). Identity pose (`PartInstance.transform` is `np.eye(4)` at `:478`). |
| Placement | `PartInstance.translate` / `rotate_*` / `set_pose` | Readable placement the triad already commits ([`docs/u6-manipulator-triad.md`](../u6-manipulator-triad.md) item 11). |
| Mates | `Assembly.mate_*`, `PartInstance.face` / `axis` (`:721`, `:841`) | Declarative. UI writes them through `kenforma/ui/mate_emit.py`. |
| Parameters | `insert(..., parameters=)` (`:1360`), runner injects the name (`kenforma/runner.py:602–606`) | Memo key is path + source sha256 + frozen mapping + runner fingerprint (`:1778–1809`, `insert_memo.freeze_parameters` `:97`). |
| Span writer | `KenformaEditor.replace_spans` (`kenforma/ui/editor.py:313`) | One undo action. `setText` is the loader. |
| File → New | `kenforma/ui/new_document.py:57–76` | Blank **Part** only (`mainwindow.py:11620`). |
| Recents | `mainwindow._recent_files` (`:12892`), `_MAX_RECENT = 10` (`:12885`) | Open Recent. Not a part picker. |
| Assembly tree menu | `assembly_actions.context_menu_entries` (`:117`) | Move / Transparent / Open on an instance. Empty space returns `[]` (`:120–124`). |
| Registries | `primary_chrome.py` | `PRIMARY_TOOLBAR` 11 items, cap 12 (`:64–65`, `:280–339`). `HELP_CHORDS` 38 rows, cap 40 (`:207–257`). `PALETTE_COMMANDS` (`:369`). `VISIBLE_TOGETHER_LIMIT = 12` (`drawing_buckets.py:98`). |
| Face / edge hit | `pick_face_at` / `pick_edge_at` (`kenforma/ui/gl/viewport.py:2821`, `:2918`) | Same path Sketch on Plane and fillet already take. `faceSelected` carries `FacePick.instance_name` + `face_identifier` (`kenforma/ui/picking.py:74–83`). |
| FaceRef frame | `FaceRef.normal_local` / `point_local` (`assembly/__init__.py:185–193`) | Host part local, SI metres. In-context resolve uses `pose_frame(host, named_face_frame(host, id))` (K1; identity until #2772). `normal_world` / `point_world` apply `PartInstance.transform` after the fact. |
| Part hash | `part_geometry_hash` (`kenforma/geometry/hashing.py:567`) | Feature params, not the solid. A `ReferencePlane` hashes as `plane:XY@offset` (`_value` `:283–286`) — no in-plane origin or axes. |
| B-rep cache | `brep_reuse_key` (`kenforma/geometry/brep_cache.py:323`) | Base is `part_geometry_hash` (`:9`, `:341–342`). LRU 32 (`BREP_CACHE_LIMIT` `:109`). |
| `source_face` | `ReferencePlane.source_face` (`part/__init__.py:194`); `feature_sources` (`part/active.py:203–208`, `:275–277`) | Same-part walk: `Boss1.top` is resolved among **this** part's features. |
| Sketch on Plane | `kenforma/ui/sketch_on_plane.py` | Places an overlay on a planar face or `XY` / `XZ` / `YZ`. Part document only (`NOT_A_PART` `:83–84`). Accept writes `@part.sketch(part.XY_plane)` or `part.plane_from_face(...)` (`sketch_emit.py:14–18`). |
| Status copy family | `sketch_delete._summary` (`:211–220`) | `Deleted L1.` / `Deleted L1 and L2.` / `Deleted L1, L2, and L3.` |
| Open an instance | `assembly_actions.ACTION_OPEN` | `_load_file` (`mainwindow.py:11826`) replaces the one open document. No document tab bar. |
| Glyphs | `kenforma/ui/primary_icons.py` | 20×20 Catppuccin strokes. `icon_for(key)`. No insert keys yet. Assembly tree instance rows are name-only (`assembly_view._decorate_instance_item` `:672`). |

## Row closes when (`shipped`)

The matrix scores `shipped` when the Kenforma cell **starts with**
`shipped` ([`docs/competitive-feature-matrix.md`](../competitive-feature-matrix.md) L7).
This row moves when a user, from an **open saved assembly**, can:

1. **Insert part…** — pick an existing local `.kenforma` part (file
   picker or a recent part), insert one or more instances, see them
   in the tree and the viewport after one run, and walk the U6 triad
   across every new instance.
2. **Insert new part…** — create a new part file next to the
   assembly, insert it, and bind host faces / planes by
   **stable name** (not a copied brep). After OK the new file is the
   active document with Sketch on Plane already placed. A later host
   edit rebuilds the child against the live names.

Both writes go through `replace_spans`. One Ctrl+Z restores the
assembly buffer. The Python API stays; the UI writes the same source
it already runs. L110 does not move. L112 does not move.

## Insert part…

Dialog title `Insert part…`. Assembly-only. Hidden in a drawing
(`contexts=frozenset(('assembly',))`, same tagging as
`drawing_buckets.py:19–24`). On a part document the File / palette
rows stay visible and disabled:
`Open an assembly first, then insert a part.`
Unsaved assembly (`_file_path` is None):
`Save the assembly first, then insert a part.`
Relative `insert()` paths resolve from `Assembly._base`
(`:1296–1309`).

This dialog has no viewport pick, so it may `exec()` as a modal
`QDialog`. Esc and Cancel write nothing.

Contents:

- **File picker.** `QFileDialog`, `*.kenforma`. Path stored relative
  to the assembly file's directory (the same string `insert` already
  takes). A RemotePart / `https` / `ssh` pin is out of scope; that
  stays the C1 Python API ([`docs/phase-c1-collaboration-design.md`](../phase-c1-collaboration-design.md)).
- **Recent parts.** The same `recentFiles` list (`:12892`), capped at
  10, filtered to files that are not this assembly and that assign
  `Part(` at module scope without constructing `Assembly(`. A recent
  assembly is omitted. Choosing a row fills the picker; it does not
  insert until OK.
- **Multiple instances.** Integer 1–99, default 1. One OK writes N
  `insert` lines with the existing name rule (`stem_1`, `stem_2`, …),
  skipping names already bound in the file. One dialog is one undo.

Cancel writes nothing.

## Placement on insert

**Insert part…** (existing file) stays identity: **no**
`translate` / `rotate_*` / `set_pose` line. That matches a bare
`insert()` (`:1445–1456`). **Insert new part…** with a bound host
slot copies the host's solved world transform (R1, below).

After a successful write and `_run_now()`, start the U6 triad on the
**first** new instance (palette key `move`,
`assembly_actions.ACTION_MOVE`). Committing that Move (U6 item 10–11,
`kenforma/ui/triad_commit.py`) starts the triad on the **next** new
instance, and so on through all N. Each Move is its own undo step.
Count 1 is the same chain of length 1.

N instances therefore do not sit stacked at the origin with only the
first one movable. The chain walks every new name in insert order
(`bracket_1`, then `bracket_2`, then `bracket_3`).

**Esc at each step**

| Step | Esc does |
|---|---|
| Insert part… dialog | Cancel. Writes nothing. |
| Insert new part… panel | Cancel. Writes nothing. No new file on disk. |
| Host pick mode (below) | Leaves pick mode. Restores the panel. Slot unchanged. No insert. |
| Triad on instance *k* of N, before that Move commits | Ends the chain. The current Move writes nothing (U6 item 9). Already committed Moves stay (each is its own undo). Instances *k…N* stay at the origin. Status: `Placed {k-1} of {N}. {rest} are at the origin.` — UX example after committing `bracket_1` then Esc: `Placed 1 of 3. bracket_2 and bracket_3 are at the origin.` After Esc on the first triad with no Move yet: `Placed 0 of 3. bracket_1, bracket_2, and bracket_3 are at the origin.` One leftover uses `is`; two use `and`; three or more use commas and `and`, same family as `Deleted L1, L2, and L3.` (`kenforma/ui/sketch_delete.py:211–220`). |
| Last Move commits | Chain ends. No further triad. No `Placed` line. |
| Mate mode after the chain | Existing mate-mode Esc (`kenforma/ui/mate_mode.py:25`, `:177`). Insert and every committed Move stay. |

The insert itself is already one undo step. Esc never deletes the
new instances.

**Optional mates.** Checkbox `Mate after insert`, default off. When
on, latch the existing Ctrl+M mate mode (`_mate_action`) **after the
triad chain ends** (last Move commit or Esc), with the first new
instance selected. No mate call is written in the insert batch. A
later two-face pick is its own `mate_emit` undo.

## Insert new part

Panel title `Insert new part…`. Same assembly-only / saved-file
gates. Fields: part name (default `Part`, then `Part_2` if that stem
exists beside the assembly), save path (default
`{assembly_dir}/{slug}.kenforma`), and **Start sketch on (optional)**.

A modal `QDialog.exec()` cannot take a viewport pick. This command
is a **non-modal** panel (`Qt.WindowModality.NonModal`, never
`exec()`). The viewport stays live.

### Start sketch on — preselection and live pick

The slot field label is exactly `Start sketch on (optional)`. The
value shown is `housing_1 › Boss1.top`, never the slot key
`sketch_plane`. A datum plane shows `housing_1 › XY`. Empty means
zero slots (bottom-up new part). A `<face>.edge_N`, `occ_N`, or
canonical `+Z` pick does not fill the field (K3).

**(a) Preselection.** When the command starts, if the current
selection is a **named** planar face or a datum plane on a
**local** instance already in the file, that selection fills the
field. Source: `mainwindow._selected_instance_name` (`:610`) plus
`_selected_face_identifier` (`:614`). A RemotePart host, a face
that is not yet inserted, a cylinder, a vertex, a canonical
`+Z` / `-Z` / `+X` / …, a `<face>.edge_N`, and an `occ_N` do not
fill the field — they post the K3 refusal.

**(b) Live pick.** The field has a pick button. Clicking it **hides
the panel**, arms one-click pick mode, and posts
`Click a named planar face or datum plane. Esc returns to Insert new part.`
The click goes through the existing `pick_face_at` /
`pick_edge_at` path and `faceSelected`. A valid named-face or
datum pick stores `(instance_name, stable_id, kind)` with `kind`
in `{'face', 'plane'}`, fills the field, and restores the panel.
A refusal (unnamed, cylinder, RemotePart, instance not yet in
`_instances`, `+Z`, any edge, `occ_N`, a second host) stays in
pick mode and posts the refusal; Esc or a valid pick leaves it.
Esc during pick restores the panel and leaves the field as it
was. An edge posts `Edges cannot be bound yet: every edge id is a list index.`

A clear control empties the optional slot. Typical bound slot is
`sketch_plane` from a planar face or datum plane.

The new file is `BLANK_PART_SOURCE` (`new_document.py:57–76`) with
`Part(name=…)` set to the chosen name and
`# Classification: UNCONTROLLED` kept. Creating the file is a disk
write, not `replace_spans`. Undo does **not** delete that file.
The file is written on OK, not while the panel is open.

### After OK — what opens, what is selected

Edit in place (L112) is out of scope. The flow does not end on an
empty `cover_1` in the assembly tree with nothing to do.

After a successful write and `_run_now()` of the assembly:

1. Write the assembly to its existing path (the command already
   required a saved file; the buffer is dirty from `replace_spans`).
   Opening the child must not discard the insert
   (`_confirm_discard` / `_load_file` `:11826–11840`).
2. Open `cover.kenforma` as the **active document**, the same path
   as the tree **Open** row (`ACTION_OPEN` /
   `open_instance_requested`). The window is one document; this
   slice does not add a document tab bar. The 3D tab shows the
   empty child.
3. Arm Sketch on Plane **already placed** (the checkable action is
   on; the user is not asked to pick a plane).
   - `sketch_plane` bound to a face: overlay frame is the host
     face just resolved on the assembly run (display only — not a
     copied brep in the file). Status:
     `cover_1 is empty. Sketch on Boss1.top to give it a shape.`
     The first accepted sketch writes
     `@part.sketch(part.plane_from_face(context['sketch_plane'], name='sketch_plane'))`
     on the **child** buffer, as in the round-trip below.
     `name=` is the slot key so the child's `Plane` auto-name
     counter is not consumed (`plane_from_face` `:4164`).
   - `sketch_plane` bound to a host datum (`XY_plane` / `XZ_plane` /
     `YZ_plane`): under K1 that datum is the child's own same-named
     plane, so the first accepted sketch writes
     `@part.sketch(part.XY_plane)` (or `XZ_plane` / `YZ_plane`).
     Status: `cover_1 is empty. Sketch on XY to give it a shape.`
     It does **not** write `plane_from_face` without `name=`.
   - Zero slots: overlay on the child's default XY plane
     (`STANDARD_PLANES` `xy`, `sketch_on_plane.py:108–112`).
     Status: `cover_1 is empty. Sketch on XY to give it a shape.`
     The first accepted sketch writes `@part.sketch(part.XY_plane)`
     (`sketch_emit.py:14–16`).
4. **What is selected:** the new part is the active document; no
   feature-tree row is selected (the part has no features yet);
   Sketch on Plane is active and already placed; the overlay is
   the working selection.

The standalone-run refusal is raised because the runner injects
`context` only when `insert` passes one (`runner.py:602–606`).
Opening the child file alone does not pass `context`, so the name
is unbound. A hidden or transparent host still resolves: hide and
transparency are draw-state (`PartInstance._hidden`,
`_transparency` `:485–549`), not inputs to `insert()`. The overlay
frame used while sketching is a display capture from the assembly
run that just finished.

Insert new part does not start the U6 triad (the child is empty).
`Mate after insert` is not offered on this panel.

### Placement (Insert new part)

**Placement (Insert new part).** The child instance's placement is a **copy** of the host instance's current world transform: the host's solved `transform` from the assembly run that just finished. It is a value, not a live link. The writer emits it as `cover_1.set_pose(tx, ty, tz, rx, ry, rz)` directly after the child's `insert(...)`, in the **same `replace_spans` batch** (one undo). Literals use the assembly's length and angle units, printed with `repr(float)` — option (a) — so the copy reproduces the transform to 1e-9. That is **not** the triad's readable `format_magnitude` 4-decimal form (`ui/dimension_drag.py:413–419`, `VALUE_DECIMALS = 4` at `:112`; U6 `_pose_arguments` in `ui/triad_commit.py` `:465–468`). The triad rounds for a short diff; this line must round-trip exactly, so it writes `repr(float)` and the 1e-9 test stands. The writer uses `set_pose`, not `set_transform`, because `set_transform` skips `_initial_transform`. No `pose=` keyword is added to `insert`. The line is omitted when the host transform is identity. All `context=` slots of one child name the same host instance; a second host refuses: `cover_1 binds housing_1 and base_1. Bind one host per new part.`

**Read** the host's **solved** placement, which is `host.transform` on the assembly returned by the run that just finished. `solve_assembly` writes it in place (solver.py:1180-1182), and the runner always solves (runner.py:720-745). Never read `_initial_transform` or the authored `set_pose` / `translate` / `rotate_*` literals. A mated host is placed where the solver put it. Refuse and write nothing in these cases:
- `Run the assembly first, then insert a new part on housing_1.` (buffer changed since the last run)
- `housing_1 is not solved (the mate solver did not converge). Fix the mates, then insert a new part on it.` (not converged, cancelled, or solver error; the runner only warns on non-convergence, runner.py:733-745, and transform is then the best iterate or the identity fallback, solver.py:711/944/950)

**No associativity in this slice.** A later Move, mate change or instance `set_pose` on the host does not carry the child. The child keeps its copied placement. The reference itself still re-resolves in the host's **posed** part frame on every rebuild (K1/K2), so the child's *shape* follows host edits (including a later host `Part.set_pose`) and its *placement* does not. The child's `part_geometry_hash` does not include its placement, the same as every instance today: placement is in the assembly hash only (`_instance_line`, `assembly_hashing.py:98-117`).

**Cross-spec dependency with #2772 (`Part.set_pose`).** Lead 2 ruling 2026-09-27. #2772 K3 is composition-once; #2772 K4 is the posed host frame. The child's copied placement is the host's `T_instance` only (`host.transform`, solved). It is **never** the instance composed with the body pose, because the host body pose already enters through `pose_frame`. The world frame is `T_instance_host @ T_pose_host @ p`, applied exactly once. Copying `T_instance @ T_pose` onto the child would apply the body pose twice. While `Part.set_pose` is not on main, `pose_frame` is the identity map and this reduces to today's `T_instance @ p`.

On main, `Assembly.insert(self, source, name=None, *, parameters=None)` has no `pose=` keyword (`:1355–1361`). `PartInstance` starts at identity (`:478`), and `insert` never touches `transform` (`:1445–1456`). `set_pose` is at `:674–717` (absolute, `R = Rx·Ry·Rz`, sets `_initial_transform`). `set_transform` is at `:666–672` (4×4 SI, does not set `_initial_transform`). There is no relative rigid mate (`mate_fixed` anchors to the origin, `:1851–1864`).

Test (`tests/test_insert_context.py`):

1. Place the host at a **non-round** pose — a mated host solved by the solver, or an arbitrary pose such as `tx=0.0123456789` m and `rz=37.123456789` deg — not just 20 mm and 90 deg.
2. Insert a new part in context on its top face.
3. The child's world sketch plane (origin, normal, x-axis) equals the host face in world coordinates to 1e-9.
4. The written `set_pose` line uses `repr(float)` for each component, not `format_magnitude`.
5. Move the host again; the child's placement is unchanged (the same `set_pose` literals, and transform equal to 1e-12).

The second-host refusal is in the same file, asserted with `==`.

Gated on #2772 (applies once that PR lands; skip while
`Part.set_pose` is not on main): with a posed host, the child's
world sketch plane equals the posed host face in world
coordinates to 1e-9, and changing the host's `Part.set_pose`
moves the child's `part_geometry_hash` (and misses
`brep_reuse_key`). The host's own hash stays pose-blind.

Each of these refusals is also in that file (`==`, nothing written):

- `Run the assembly first, then insert a new part on housing_1.`
- `housing_1 is not solved (the mate solver did not converge). Fix the mates, then insert a new part on it.`

This mechanism is **Kernel-owned**. UI only writes the two spans.

### Allowed host references

The child may bind geometry that already exists on **local** instances
already in this `Assembly`'s `_instances` when `insert()` runs
(N6). **Only a named face or a named / datum plane.** Edges are
out of this slice (N3). Unstable names are refused (K3).

| Kind | Stable name | Child use |
|---|---|---|
| Planar named face or user alias | `Boss1.top`, `lid` | Sketch plane via `part.plane_from_face` (`kenforma/part/__init__.py:4097`) |
| Profile-segment side face (L1) | `Boss1.side_N` | Sketch plane, **allowed this slice** (Lead 2 ruling 2026-09-27). `side_N` is a profile-segment index. It rebinds silently if a segment is inserted before it — the same class as `edge_N`. Stable side naming is a follow-up. |
| Datum plane on the host | `XY_plane` / `XZ_plane` / `YZ_plane` | Sketch plane. The child's first sketch writes `@part.sketch(part.XY_plane)` (N5), not `plane_from_face` without `name=`. |

**Refused, exact text** (`==` in `tests/test_insert_context.py`):

- Edge of any form (N3; main `named_edge` accepts only `<face>.edge_N`, `:1480–1491`): `Edges cannot be bound yet: every edge id is a list index.`
- Occurrence index (#2608): `Boss1.occ_2 is an occurrence index. It renumbers when the host changes. Bind a named face, not occ_N.`
- Ambiguous repeated stem (N4; two `Rib` features, `OccurrenceFeatureIndex.is_ambiguous` at `feature_names.py:450`): `Rib names more than one feature on housing_1. It rebinds if another Rib is added before it. Bind a named face, not a repeated name.`
- Canonical bounding-box face: `+Z is the bounding-box face. Bind a named face (Boss1.top), not a canonical direction.` Same sentence for `-Z`, `+X`, `-X`, `+Y`, `-Y` with that token in the first word.
- Cylinder / non-planar (existing raises at `plane_from_face` `:4145–4155`), prefixed with the assembly instance and part: `housing_1 (Housing): Boss1.side is a cylinder, not a plane. A sketch has to sit on a planar face — a cylinder has an axis, not a plane.`
- Vertex, face not yet inserted, `RemotePart` host, guessing a plane from an axis.
- Second host on the same child (R1): `cover_1 binds housing_1 and base_1. Bind one host per new part.`
- Buffer changed since the last run (R1): `Run the assembly first, then insert a new part on housing_1.`
- Host not solved — not converged, cancelled, or solver error (R1): `housing_1 is not solved (the mate solver did not converge). Fix the mates, then insert a new part on it.`

`plane_from_face` on a `ContextHandle` **requires** `name=` (the
slot key). Omitting it refuses rather than calling
`_auto_name('Plane')` (`:4164`). The child's `Plane`, `Plane2`, …
counter is not consumed.

The panel may collect zero or more slots. Zero slots is a
bottom-up new part (file + `insert` only). One typical slot is
`sketch_plane` from a named planar face or datum plane. Every
bound slot of one child names the same host instance.

### Storage (names, not copies)

The assembly file stores a `context=` mapping on `insert`, next to
the existing `parameters=` kwarg (`:1360`). Each value is a
three-tuple of strings: `(instance_name, stable_id, kind)` with
`kind` in `{'face', 'plane'}`. There is no `'edge'` kind this
slice (N3).

```python
cover_1 = assembly.insert(
    'cover.kenforma',
    name='cover_1',
    context={'sketch_plane': ('housing_1', 'Boss1.top', 'face')},
)
```

`insert` injects the name `context` into the child run the same way
it injects `parameters` (`runner.py:602–606` — the injection site,
not the docstring at `:513–518`). Values are `ContextHandle`
objects (instance + id + kind). They are not OCC shapes and not
dumped planes. `plane_from_face` accepts a handle and resolves it
against the **live** host `Part` on that assembly. `named_edge`
stays same-part only.

Standalone run of the child: the runner injects `context` only
when `insert` passes one. Opening the child file alone does not,
so the name is unbound. The refusal is exactly `This part was
authored in an assembly. Open the assembly to rebuild it.` A
hidden or transparent host still resolves (N8).

### Reference frame (K1)

An in-context `ContextHandle` resolves in the host's **posed** part frame: `pose_frame(host, named_face_frame(host, id))` (the helper #2772 adds; it is the identity map while `Part.set_pose` is not on main). That posed frame (1e-9) is what K2 folds into the child's digest. So a host `Part.set_pose` moves the child's `part_geometry_hash` and misses `brep_reuse_key`, while the host's own hash stays pose-blind.

`insert()` does **not** apply `PartInstance.transform`, does **not**
call `solve()`, and does **not** read mates. The child's **shape**
is the posed host face `pose_frame` maps. The child's **instance
pose** is R1: a copy of the host's solved `T_instance`
(`host.transform`) at insert time, then independent — never
`T_instance @ T_pose` (Lead 2 ruling 2026-09-27; #2772 K3
composition-once). A later instance Move or mate of the host does
not rebuild the child and does not carry its placement. A later
host `Part.set_pose` does rebuild the child's shape (K2). Cycles
through mates cannot occur: mates are not an input to `insert()`.

### Cycle rule

**The host insert must precede the child.** That is the cycle
rule. `context=` may name only an instance already in this
`Assembly`'s `_instances` when `insert()` runs (execution order,
N6). A self-bind, a bind to an instance not yet appended, and a
bind to a name that is not in `_instances` are the same refusal.

Exact text (`==`):

- Named host not yet in `_instances`:
  `cover_1 cannot bind housing_1: housing_1 is not inserted above cover_1. The host insert must precede the child.`
- Self-bind:
  `cover_1 cannot bind itself. The host insert must precede the child.`

A chain `gasket_1 → cover_1 → housing_1` is legal when each
host is already in `_instances` when the child's `insert()`
runs. `cover_1 → gasket_1` when `gasket_1` is not yet in
`_instances` is the first sentence with those names.

### Source kind (K4)

`plane_from_face('Boss1.top')` on the **same** part still stores
`ReferencePlane.source_face = 'Boss1.top'` (`:4181`).
`feature_sources` / `_resolve_value` (`part/active.py:203–208`,
`:275–277`) resolve that string among **this** part's features.
A host `Boss1.top` must not be tied to the child's own `Boss1`.

A cross-part bind uses its **own source kind** that carries the
host instance. `ReferencePlane` (and the sketch / feature node)
gains a host ref, not a same-part `source_face`:

- `source_kind = 'host'`
- `source_instance = 'housing_1'`
- `source_id = 'Boss1.top'`
- `source_face` is left `None` on that plane

`feature_sources` ignores a `'host'` kind when walking the
child's features. Suppressing the child's `Boss1` does not skip
the sketch that sits on `housing_1 › Boss1.top`. Existing
same-part planes hash and walk as they do today.

### When the host changes

Resolution is by current **named** id on the live host `Part`,
in the host's posed part frame (K1). Nothing silently keeps an
old brep.

- Name still present, right kind, host not suppressed → child
  rebuilds. The child's `part_geometry_hash` and `brep_reuse_key`
  move when the resolved frame moves (K2).
- Name gone, never published, or consumed → broken reference.
  Exact text names the **assembly instance, the part, and the
  face**: `housing_1 (Housing) has no face Boss1.top.`
- Host feature suppressed, skipped, or past the host's rollback bar, or the face became REMOVED / INTERIOR → broken reference. Cross-part resolution reads only the host's published registry and requires the face's owning feature to be in `active_feature_nodes(host)`. It never falls back to `_registration_registry`; that fallback stays same-part only. Exact text: `housing_1 (Housing): Face 'Boss1.top' is not on the solid; feature 'Boss1' is suppressed.` (`is skipped` / `is past the rollback bar` for the other causes). REMOVED / INTERIOR keep the `FaceNotActiveError` diagnostic with the prefix.
  On main, `named_face` falls back to `_registration_registry`
  (`part/__init__.py:1397–1401`), `plane_from_face` does so
  deliberately (`:4136–4143`), and the published registry ignores
  the rollback bar (`part/active.py` docstring). Cross-part must
  not. The existing `FaceNotActiveError` example with prefix:
  `housing_1 (Housing): Face 'Boss1.top' is not ACTIVE; was REMOVED by feature 'Cut1'.`
- Host instance deleted (its `insert` removed) → cycle-rule
  sentence: not inserted above the child.
- Kind changed (plane became a cylinder) → the non-planar
  refusal `plane_from_face` already raises (`:4145–4155`),
  prefixed with instance and part as above.

No brep snapshot is stored in either file.

### Hash and cache (K2)

`part_geometry_hash` covers feature params, not the solid
(`hashing.py:567–586`). A face-derived `ReferencePlane` hashes as
`plane:XY@offset` (`_value` `:283–286`) without its in-plane
origin or axes. `brep_reuse_key` is keyed on that hash
(`brep_cache.py:9`, `:323–342`, LRU 32 at `:109`). A host face
that translates in-plane can therefore serve the child's stale
solid, and two children on different hosts can share one cache
entry.

**Spec fix.** When a child feature was built from a host
`ContextHandle`, fold the **resolved reference** into that
feature's digest (and therefore into `part_geometry_hash` and
`brep_reuse_key`). Append this exact line to the **sketch**
feature's digest only when `source_kind == 'host'` (N2):

`host|{slot}|{instance}|{id}|{kind}|o=(x,y,z)|n=(…)|x=(…)`

Origin, normal, and x-axis are in the host's **posed** part
frame (K1) — `pose_frame(...)`, identity while `Part.set_pose`
is not on main.
Each component is `_num(round(v, 9))` (N1): round half-even to
1e-9, then `hashing._num` (12 significant digits,
`_SIGNIFICANT_DIGITS` `:135`; `-0.0` becomes `0.0`; NaN and inf
refused as `GeometryHashError`). Downstream features fold that
line via `_REFERENCE_KEYS` (`hashing.py:316–319`).

Do **not** change `_value()` for an ordinary `ReferencePlane`.
A part with no host source kind hashes **byte-identical** to
today. **No existing part's hash moves. `GEOMETRY_HASH_VERSION`
stays 1. `EXAMPLE_HASHES` stays 67 rows, no row edited.**

`brep_reuse_key` needs no second scheme: its base is
`part_geometry_hash`, so the extra digest line moves the cache
key. Two children on different host frames no longer share a
solid. If the host's `part_geometry_hash` raises
`GeometryHashError`, the child is uncacheable (`brep_reuse_key`
returns `None`), the same as a raise on the child's own hash
today (`brep_cache.py:340–344`) (N7).

**Per-run insert memo** (`_resolve_part` `:1778–1809`). Today's
key is path + source sha256 + frozen `parameters=` + runner
fingerprint. Grow it so a hit is the same child solid. The key
uses the host's **resolved identity**, not the instance-name
string:

- frozen `context=` tuples
- each host's resolved path, source sha256, and frozen
  `parameters=` (a host inserted with `parameters=` is a
  different host)
- each host those hosts bind, walked (chained in-context:
  `gasket_1` on `cover_1` on `housing_1` includes housing)
- each host's `part_geometry_hash` after its run, and the
  resolved frame(s) canonicalised as `_num(round(v, 9))`

The same instance name in two assemblies does not collide:
`housing_1` in assembly A and `housing_1` in assembly B share a
memo entry only when those hosts are the same path + sha +
parameters + context chain + resolved frames. The name string
alone is not a key.

Phase 2 implements the extra digest line in
`kenforma/geometry/hashing.py`. Memo-key growth is not a hash
version bump.

## Source written (`replace_spans`)

Writer: `KenformaEditor.replace_spans(edits, *, label, source_undo=None)`
(`editor.py:313–376`). One call per OK. `setText` is forbidden.
`replace_span` is the one-edit wrapper (`:378`).

Place the new `insert` lines after the last module-scope
`assembly.insert(...)` on that assembly variable, or after the
`Assembly(...)` call when there is none — the mate-emit "beside the
existing ones" rule (`mate_emit.py:15–18`). The receiver is the
author's assembly name, not a hard-coded `assembly`. Paths are the
POSIX relative string. Units already in the file stay; insert writes
none.

Label: `Insert part` or `Insert new part`.

### Round-trip — insert two existing parts

Before (assembly buffer):

```python
housing_1 = assembly.insert('housing.kenforma', name='housing_1')
```

After Insert part… of `bracket.kenforma`, count 2:

```python
housing_1 = assembly.insert('housing.kenforma', name='housing_1')
bracket_1 = assembly.insert('bracket.kenforma', name='bracket_1')
bracket_2 = assembly.insert('bracket.kenforma', name='bracket_2')
```

Re-run equals two typed inserts. `housing_1` is unchanged.

### Round-trip — insert new part

Disk, new file `cover.kenforma` (template, `name='cover'`).

Assembly after, with a host face picked and the host still at
identity — insert only:

```python
housing_1 = assembly.insert('housing.kenforma', name='housing_1')
cover_1 = assembly.insert(
    'cover.kenforma',
    name='cover_1',
    context={'sketch_plane': ('housing_1', 'Boss1.top', 'face')},
)
```

Same bind after the host was placed at a non-round pose; second
span of the same `replace_spans` (R1). Each number is
`repr(float)` in the assembly's units, not `format_magnitude`
(`12.3457` / `37.1235` would be the triad's 4-decimal form and
would fail 1e-9):

```python
housing_1 = assembly.insert('housing.kenforma', name='housing_1')
housing_1.set_pose(12.3456789 * mm, 0.0 * mm, 0.0 * mm, 0.0 * degree, 0.0 * degree, 37.123456789 * degree)
cover_1 = assembly.insert(
    'cover.kenforma',
    name='cover_1',
    context={'sketch_plane': ('housing_1', 'Boss1.top', 'face')},
)
cover_1.set_pose(12.3456789 * mm, 0.0 * mm, 0.0 * mm, 0.0 * degree, 0.0 * degree, 37.123456789 * degree)
```

Child, once the user accepts a first sketch on that slot (same
`replace_spans` on the **child** buffer; creation itself does not
invent a sketch):

```python
@part.sketch(part.plane_from_face(context['sketch_plane'], name='sketch_plane'))
def Sketch1(sk):
    pass
```

A datum-bound `sketch_plane` writes `@part.sketch(part.XY_plane)`
(N5), not `plane_from_face` without `name=`.

A creation with no pick writes the one-line `insert` and no
`context=`.

Refusals write nothing: source does not parse; no `Assembly` in the
file; the chosen path is this assembly; the stem is already bound
and the panel cannot mint a free `{stem}_{n}`; `context=` names an
instance that is not already in `_instances` (cycle-rule sentence);
`context=` names `+Z`, `occ_N`, an edge, or an ambiguous stem
(K3 / N3 / N4 sentences); `context=` names a second host (R1);
the buffer changed since the last run (R1); the host is not
solved (R1).

## Undo

One OK → one `replace_spans` → one Ctrl+Z restores the previous
assembly buffer byte for byte. `editor.is_modified()` is true after
the write. The command does not push `Part._undo_stack` and does not
push `ChromeUndoStack`. Redo restores the written buffer.

The new part file is not removed on undo. A second Insert new part
that would overwrite a non-template file refuses:
`cover.kenforma already exists. Pick another name.`

## Hash and name policy

**No existing `EXAMPLE_HASHES` row moves. `GEOMETRY_HASH_VERSION`
stays 1** (`kenforma/geometry/hashing.py:129`;
`tests/test_geometry_hash_v1_pins.py:79` pins 67 rows).
**`ASSEMBLY_HASH_VERSION` stays 1**
(`kenforma/geometry/assembly_hashing.py:63`). A new instance changes
that assembly's hash because the instance list changed — not a form
bump.

A part with no host source kind hashes byte-identical to today.
`_value()` for an ordinary `ReferencePlane` stays
`plane:XY@offset` (`:283–286`). Only a sketch feature built from
a host `ContextHandle` (`source_kind == 'host'`) gains the extra
digest line `host|{slot}|{instance}|{id}|{kind}|o=(x,y,z)|n=(…)|x=(…)`,
each component `_num(round(v, 9))`. Downstream features fold it
via `_REFERENCE_KEYS`. That line is what moves the child's
`part_geometry_hash` and `brep_reuse_key` when the host face
moves sideways. The child's `part_geometry_hash` does not include
its placement (R1); placement is in the assembly hash only
(`_instance_line` at
`kenforma/geometry/assembly_hashing.py:98–117`, composed in
`assembly_geometry_hash` `:66–81`), so a moved child moves the
assembly hash without an `ASSEMBLY_HASH_VERSION` bump.

The `context=` tuples in the assembly file stay names. They are
not a copied brep. The resolved frame lives in the child's hash
and cache key, not in either file.

Names: `{file_stem}_{n}` among matching stems (`:1432–1436`). No
second counter. `Part(name=)` is the user's name; the file stem is
its slug. Slot keys `[A-Za-z_][A-Za-z0-9_]*`. Canonical `+Z` etc.
remain mate-only (`PartInstance.face`); they are not legal
`context=` ids.

## Menu and toolbar (verb cap)

Do **not** add a twelfth primary button. `PRIMARY_TOOLBAR` stays 11 /
12 (`primary_chrome.py:64–65`, `:280–339`). U6 already spent the
"not a toolbar button" slot on Move (`:411–416`).
`VISIBLE_TOGETHER_LIMIT` stays 12 (`drawing_buckets.py:98`).

Do **not** add a `HELP_CHORDS` row (38 / 40). No new chord.

Add:

| Surface | Keys / titles |
|---|---|
| `PALETTE_COMMANDS` | `insert_part` → `Insert part…`; `new_part_in_context` → `Insert new part…`. Keywords: `insert`, `component`, `assembly`, `in context`, `top-down`, `new component`. Palette key `new_part_in_context` stays. `contexts=frozenset(('assembly',))`. |
| `drawing_buckets.BUCKETS` | Matching rows, assembly-only, not a toolbar_key. |
| File menu | After Open Recent (`mainwindow.py:11009`): `Insert part…`, `Insert new part…`. Acceptable this slice — the verb picks a file, and the menubar is File, Edit, Git, Run, Export, View, Features, Drawing, Help (`:11001–11146`). |
| Assembly tree empty space | Today `[]` (`assembly_actions.py:120–124`). Offer the same two rows when the click is not on an instance. Instance menu is unchanged (Move / Transparent / Open). |

**Glyphs (icon-first).** Both commands carry a glyph on the palette
row, the File menu `QAction`, and the empty-tree menu row. Draw them
in `primary_icons.py` (same 20×20 Catppuccin family as New / Open /
Mate). `insert_part` is a part box with an inbound arrow.
`insert_new_part` is the same part box with a plus. The box is the
instance mark the assembly tree should show on a part row; if the
tree is still name-only (`_decorate_instance_item` `:672`), the two
commands still get these glyphs. `icon_for('insert_part')` /
`icon_for('insert_new_part')` on the File and tree actions; the
palette harvests those icons. No twelfth toolbar button.

File → New stays a blank Part. **No File → New Assembly** in this
slice.

## Status copy

Same family as delete (`sketch_delete.py:211–220`):

- One existing part: `Inserted bracket_1.`
- Two: `Inserted bracket_1 and bracket_2.`
- Three or more: `Inserted bracket_1, bracket_2, and bracket_3.`
- Insert new part with `Start sketch on` bound:
  `Inserted cover_1 on housing_1 › Boss1.top.`
- Insert new part, zero slots: `Inserted cover_1.`

The insert line posts after OK, before the triad chain or the child
document opens. Esc mid-chain replaces it with the `Placed k of N.`
line above.

## Tests (exact files)

Plain unless marked. No new `examples/*.kenforma`. No `EXAMPLE_HASHES` edit.

- `tests/test_ui_insert_part.py` — picker, recents filter, count 1–99,
  relative path, name minting, N inserts one batch, saved-file and
  part-document refusals, RemotePart omitted, File / palette keys
  and titles `Insert part…` / `Insert new part…`, palette key
  `new_part_in_context`, keywords include `in context` / `top-down` /
  `component` / `new component`, empty-tree rows, instance menu
  unchanged, glyphs `insert_part` / `insert_new_part` on palette /
  File / empty-tree, no `PRIMARY_TOOLBAR` / `HELP_CHORDS` growth.
- `tests/test_ui_insert_part_source.py` — both round-trips; insert
  after the last `insert`; author's assembly name; existing names
  skipped; unparsed file refuses; non-template overwrite refuses;
  one `replace_spans`, labels `Insert part` / `Insert new part`;
  not `setText`; one Ctrl+Z restores the assembly buffer;
  `is_modified()` true; new file left on undo; datum-bound first
  sketch writes `@part.sketch(part.XY_plane)` (N5).
- `tests/test_insert_context.py` — Kernel. `context=` injects handles;
  `plane_from_face(context['sketch_plane'], name='sketch_plane')` on
  the live host, posed host frame (K1;
  `pose_frame(host, named_face_frame(host, id))`, identity while
  `Part.set_pose` is not on main), `name=` required; memo
  misses when the host sha256 changes, when the host
  `parameters=` change, when a chained host changes, and when the
  same instance name in a second assembly is a different host;
  memo hits when only an unrelated instance changes; missing name
  raises `housing_1 (Housing) has no face Boss1.top.`; standalone
  refusal with `==` (runner injects `context` only when `insert`
  passes one, `:602–606`); cylinder refused with instance + part
  prefix; host not yet in `_instances` refused with the
  cycle-rule sentence; self-bind refused; `+Z`, `occ_N` refused
  with the K3 sentences; any edge refused with
  `Edges cannot be bound yet: every edge id is a list index.`;
  two `Rib` features refuse the stem via
  `OccurrenceFeatureIndex.is_ambiguous` with
  `Rib names more than one feature on housing_1. It rebinds if another Rib is added before it. Bind a named face, not a repeated name.`;
  `Boss1.side_N` is allowed (L1); a hidden or transparent host
  still resolves; `parameters=` still works beside `context=`; a
  host face that moves sideways (same `plane:XY@offset`, new
  origin) changes the child's `part_geometry_hash` and misses
  `brep_reuse_key`; two children on different host frames do not
  share a cache entry; host `GeometryHashError` makes the child
  uncacheable (`brep_reuse_key` is `None`); `EXAMPLE_HASHES`
  parity — 67 rows, no row moves, a part with no host context
  hashes as on `012ff5cb`; R1: host at a non-round pose
  (`tx=0.0123456789` m and `rz=37.123456789` deg, or a mated
  host the solver placed — not 20 mm and 90 deg), insert a new
  part in context on its top face, the child's world sketch
  plane (origin, normal, x-axis) equals the host face in world
  coordinates to 1e-9, and the written `set_pose` uses
  `repr(float)` not `format_magnitude`; move the host again, the
  child's `set_pose` literals are unchanged and `transform`
  equals to 1e-12; second host refuses
  `cover_1 binds housing_1 and base_1. Bind one host per new part.`;
  dirty buffer since last run refuses
  `Run the assembly first, then insert a new part on housing_1.`
  (`==`, nothing written); unsolved host refuses
  `housing_1 is not solved (the mate solver did not converge). Fix the mates, then insert a new part on it.`
  (`==`, nothing written); gated on #2772: posed host, child's
  world sketch plane equals the posed host face in world to 1e-9,
  and changing the host's `Part.set_pose` moves the child's
  `part_geometry_hash` (host hash stays pose-blind);
  R2: host with Boss1 suppressed refuses
  `housing_1 (Housing): Face 'Boss1.top' is not on the solid; feature 'Boss1' is suppressed.`
  (`==`); host rolled back to before Boss1 refuses the same
  sentence with `is past the rollback bar` (`==`).
- `tests/test_ui_insert_part_display.py` — `pytest.mark.display`.
  Dialog OK inserts; triad starts on the first new instance and
  chains to the next on Move commit; Esc on the triad ends the
  chain, keeps the inserts, posts `Placed k of N.`; `Mate after
  insert` latches mate mode only after the chain ends; Cancel
  writes nothing.   Insert new part: preselection fills
  `Start sketch on` for a named face and refuses `+Z` /
  an edge / `occ_N` with the K3 / N3 sentences; pick button
  hides the panel, one viewport click fills
  `housing_1 › Boss1.top`, panel restores; after OK
  the child file is the active document, Sketch on Plane is
  placed, status is
  `cover_1 is empty. Sketch on Boss1.top to give it a shape.`
  (or the XY line when there is no slot). Status after insert:
  `Inserted bracket_1 and bracket_2.` /
  `Inserted cover_1 on housing_1 › Boss1.top.`

## Phase-2 file and function list (by seat)

**UI.** New, no Qt: `kenforma/ui/insert_part.py` —
`recent_parts`, `mint_instance_name`, `insert_edits`,
`new_part_edits`, `SourceEdit` / `Refusal`, insert status phrases,
`Placed k of N` phrases. New:
`kenforma/ui/insert_part_dialog.py` (Insert part modal dialog;
Insert new part non-modal panel + pick mode).
`assembly_actions.py` — empty-space rows, `ACTION_INSERT_PART`,
`ACTION_NEW_PART`, optional glyph on `MenuEntry`.
`assembly_view.py` — `_on_context_menu` (`:608`).
`mainwindow.py` — File actions, slots, triad chain / mate handoff,
save-then-open child, Sketch on Plane placement, `_run_now`.
`primary_chrome.py` — two `CommandSpec`s, no toolbar item, no
`HelpChord`. `drawing_buckets.py` — two assembly-only `Bucket`s.
`new_document.py` — `blank_part_source(name: str)`
reusing `BLANK_PART_SOURCE`.
`primary_icons.py` — `_draw` keys `insert_part` and
`insert_new_part`.

**Kernel.** `assembly/__init__.py` — `insert(..., context=)`,
no `pose=` keyword (`:1355–1361`). `ContextHandle`, posed-host
resolve (K1): `pose_frame(host, named_face_frame(host, id))`
(identity while `Part.set_pose` is not on main). Cycle rule
(already in `_instances` when `insert()` runs), memo key (host
identity, `parameters=`, chained hosts, not the instance-name
string). **R1 (Kernel-owned):** child placement is a copy of
the host's **solved** `T_instance` (`host.transform`) on the
assembly the last run returned (`solve_assembly` writes it in
place, `solver.py:1180–1182`; the runner always solves,
`runner.py:720–745`). Never `_initial_transform`, authored
literals, or `T_instance @ T_pose` (Lead 2 ruling 2026-09-27;
#2772 K3 composition-once, #2772 K4 posed host frame). Written as `cover_1.set_pose(...)` after `insert(...)`
in the same `replace_spans` batch; each component is
`repr(float)`, not `format_magnitude` (`:413–419`). `set_pose`
(`:674–717`) not `set_transform` (`:666–672`); omitted when
the host is identity; one host per child; no associativity.
Dirty buffer and unsolved host refuse and write nothing.
`insert_memo.py` — freeze `context` like `parameters` (tuples
already work, `:131–132`). `runner.py` — inject `context` at
`:602–606` only when `insert` passes one.
`part/__init__.py` — `plane_from_face` accepts a `ContextHandle`;
cross-part resolve reads only the published registry and
requires the owning feature in `active_feature_nodes(host)`
(R2); never `_registration_registry` (same-part only, `:1397–1401`,
`:4136–4143`); host source kind (K4); `name=` required on a
handle so `_auto_name('Plane')` is not called (`:4164`); no
cross-part `named_edge`.
`part/active.py` — `feature_sources` does not resolve a `'host'`
kind among the child's features; `active_feature_nodes` (`:489`)
gates the host feature.
`kenforma/geometry/hashing.py` — extra digest line
`host|{slot}|{instance}|{id}|{kind}|o=(x,y,z)|n=(…)|x=(…)` on
the sketch feature only when `source_kind == 'host'`; each
component `_num(round(v, 9))`; downstream via `_REFERENCE_KEYS`;
ordinary `ReferencePlane` `_value()` unchanged;
`GEOMETRY_HASH_VERSION` stays 1. Host `GeometryHashError` →
child `brep_reuse_key` is `None`.

**Not this build:** `ui/gl/`, `gpu/`, `export/`, `drawing/`,
`examples/`, `GEOMETRY_HASH_VERSION`, `EXAMPLE_HASHES`,
`HELP_CHORDS`, `PRIMARY_TOOLBAR`.

## Out of scope

File → New Assembly. Edit in place (L112). Remote / controlled
cross-repo insert from the dialog. Writing mates inside the insert
undo. A new chord or a twelfth toolbar button. Moving L110.
A document tab bar. Recent-part thumbnails. Drag-and-drop of a
`.kenforma` from the OS onto the viewport or tree. Insert a
subassembly from the dialog (the label would then become
`Insert part or assembly…`). The same two rows on the
empty-viewport right-click. Binding an edge (no stable edge
name on main; `named_edge` is `<face>.edge_N` only, `:1480–1491`).
Stable side naming (`Boss1.side_N` is a profile-segment index
this slice, L1).

**Future Assembly menu.** File after Open Recent is the home for
these two verbs in this slice. Once there are more than two
assembly verbs, they belong in a context-shown **Assembly** menu
(visible when the open document is an assembly), the way
**Drawing** is the home for sheet verbs
(`mainwindow.py:11146`, `drawing_buckets.py`). That menu is not
added here.

## Fold r1 (UX 5333669503)

UX review body at `b0fafb3b`. Inline comments: none
(`review_comments` 0). Kernel reviewed that same head (blocker
candidates relayed by Planner). This fold covers both. Kernel
has not reviewed this head.

| Item | Resolution |
|---|---|
| B1 host pick vs modal | Insert new part is a non-modal panel, never `exec()`. (a) Preselection of a named planar face or datum plane on a local instance fills `Start sketch on (optional)`. (b) Pick button hides the panel, takes one `pick_face_at` / `pick_edge_at` click, restores. Field shows `housing_1 › Boss1.top`, never `sketch_plane`. `+Z`, `occ_N`, `<face>.edge_N` refuse (K3). Esc in pick mode returns to the panel. |
| B2 nothing on screen after create | After OK: save the assembly, open the new file as the active document (existing Open path), Sketch on Plane already placed on `context['sketch_plane']` or on XY when there is no slot. Status `cover_1 is empty. Sketch on Boss1.top to give it a shape.` (or the XY line). Selected: child document, no feature row, overlay active. L112 stays out. First sketch passes `name='sketch_plane'`. |
| B3 naming | Titles `Insert part…` / `Insert new part…`. Palette key stays `new_part_in_context`. Keywords keep `in context`, `top-down`, `component`, `new component`. Undo label `Insert new part`. |
| B4 N instances + Esc | Triad chains through all N names. Each Move is its own undo. Esc ends the chain, keeps inserts, posts `Placed k of N. … are at the origin.` Esc at the dialog, the panel, pick mode, the triad, and mate mode is in the table under Placement on insert. |
| S1 glyphs | `insert_part` = part box + inbound arrow; `insert_new_part` = part box + plus. Same `primary_icons` family. Palette, File, empty-tree. |
| S2 status copy | `Inserted bracket_1 and bracket_2.` / `Inserted cover_1 on housing_1 › Boss1.top.` Delete-family conjunctions. |
| S3 menu home | File after Open Recent stays for this slice. Out of scope notes a future context-shown Assembly menu, like Drawing, once there are more than two assembly verbs. |
| K1 frame | Resolve in the host part's local frame (`FaceRef.normal_local` / `point_local` `:185–193`). `insert()` does not apply instance pose, does not solve mates, and does not read mates. Cycles through mates cannot occur. |
| K2 upstream invalidation | Host name + resolved origin, normal, x-axis at 1e-9 fold into the child's feature digest, hence `part_geometry_hash` and `brep_reuse_key`. Ordinary `ReferencePlane` `_value()` unchanged. No existing part hash moves. `GEOMETRY_HASH_VERSION` stays 1. Memo key is host identity (`parameters=`, chained hosts, not the instance-name string). `hashing.py` is a Kernel phase-2 file. |
| K3 unstable names | Only named faces, named edges, or datum planes. Refuse `<face>.edge_N`, `occ_N`, and canonical `+Z` with the exact sentences under Allowed host references. `plane_from_face` on a handle requires `name=`. |
| K4 source kind | Host binds use `source_kind='host'` plus instance + id. `source_face` stays `None` so `feature_sources` does not resolve the host name among the child's features. |
| KN nits | Cycle rule is "host insert must precede the child" with exact text. Suppressed / deleted host specified. Broken-reference errors name instance, part, and face. Tests: sideways host move, broken-ref text, cycle, `EXAMPLE_HASHES` parity. `plane_from_face` raises cited at `:4145–4155`. |

## Fold r1b (UX C1 5333733380)

UX CONFORMS on `3fef03a8` with one condition. Inline comments: none.

Fold r2 R1 supersedes the C1 wording below (R1 wins where they differ).

| Item | Resolution |
|---|---|
| C1 child lands on the picked face | When a slot is bound and the host pose is not identity, the insert batch writes `cover_1.set_pose(...)` immediately after the child's `insert(...)` — same insert-after-assign span as U6 (`triad_commit.py:427–429`). Read `PartInstance.transform` (`:478`); write `PartInstance.set_pose` (`:674`). One `replace_spans`, one undo. A later host Move does not carry the child (no parent link; shape still updates, placement does not). Test: host `(20 mm, 0, 0)` + 90° about Z, child's world sketch plane coincides with F within 1e-9; second host Move leaves the child where it is. Kernel-owned. Superseded by Fold r2 R1. |

## Fold r2 (Kernel 5862925186)

Kernel REQUEST CHANGES on `3fef03a8` (comment 5862925186), posted
before C1. Applied on `55c96b5e`. Where R1 differs from C1, R1
wins. Planner addendum: R1 reads the solved `host.transform`
(never `_initial_transform` or authored literals); dirty-buffer
and unsolved-host refusals; `repr(float)` not `format_magnitude`;
placement test uses a non-round pose. Addendum 2: #2772 review
5862967179 K4 (posed host frame) with Lead 2 ruling 2026-09-27
on L1 and L2-b — `pose_frame`, composition-once, child's copy is
`T_instance` only. Inline comments: none on this fetch.

| Item | Resolution |
|---|---|
| R1 placement | Child placement is a **copy** of the host's solved `T_instance` (`host.transform`, value, not a live link) — never `T_instance @ T_pose`. Writer emits `cover_1.set_pose(tx, ty, tz, rx, ry, rz)` after `insert(...)` in the same `replace_spans` batch. Literals use assembly length/angle units, `repr(float)` (option a), reproduce to 1e-9 — **not** the triad's `format_magnitude` 4-decimal form (`dimension_drag.py:413–419`, `VALUE_DECIMALS = 4`). `set_pose` not `set_transform` (`set_transform` skips `_initial_transform`, `:666–672`). No `pose=` on `insert` (`:1355–1361`). Omit when host is identity. One host per child; second host refuses `cover_1 binds housing_1 and base_1. Bind one host per new part.` No associativity: later instance Move / mate / `set_pose` on the host does not carry the child. Shape still follows (K1/K2); placement does not. Child `part_geometry_hash` excludes placement; placement is assembly hash only (`_instance_line`, `assembly_hashing.py:98-117`). Test: non-round host pose (`tx=0.0123456789` m, `rz=37.123456789` deg, or a solved mate), insert on top face, child world origin/normal/x-axis equals host face in world to 1e-9; move host again, same `set_pose` literals and transform equal 1e-12. Second-host, dirty-buffer, and unsolved-host refusals in the same file. |
| L2-b posed host frame (#2772 K3/K4) | Lead 2 ruling 2026-09-27. An in-context `ContextHandle` resolves in the host's **posed** part frame: `pose_frame(host, named_face_frame(host, id))` (#2772 helper; identity while `Part.set_pose` is not on main). That posed frame (1e-9) is what K2 folds into the child's digest. Host `Part.set_pose` moves the child's hash and misses `brep_reuse_key`; the host's own hash stays pose-blind. Child copy is `T_instance` only so the world frame `T_instance_host @ T_pose_host @ p` is applied exactly once (#2772 K3 composition-once, #2772 K4 posed host frame). Test gated on #2772: posed host, child world sketch plane == posed host face in world (1e-9); changing the host's `set_pose` moves the child's hash. |
| R1 read source | **Read** `host.transform` on the assembly the last run returned. `solve_assembly` writes it in place (`solver.py:1180–1182`); the runner always solves (`runner.py:720–745`). Never `_initial_transform` or the authored `set_pose` / `translate` / `rotate_*` literals. A mated host is where the solver put it. Dirty buffer refuses `Run the assembly first, then insert a new part on housing_1.` Unsolved (not converged / cancelled / solver error) refuses `housing_1 is not solved (the mate solver did not converge). Fix the mates, then insert a new part on it.` Runner only warns on non-convergence (`:733–745`); transform is then the best iterate or the identity fallback (`solver.py:711/944/950`). Each refusal `==`, nothing written. |
| R1 literal precision | Option (a): each `set_pose` value is `repr(float)`, not `format_magnitude`. The triad's readable form would break the 1e-9 test on a non-round pose. |
| R2 suppressed / rolled-back host | Host feature suppressed, skipped, or past the rollback bar, or face REMOVED / INTERIOR → broken reference. Cross-part reads only the published registry and requires the owning feature in `active_feature_nodes(host)`. Never `_registration_registry` (same-part only; `named_face` `:1397–1401`, `plane_from_face` `:4136–4143`; published registry ignores the bar, `part/active.py`). Exact: `housing_1 (Housing): Face 'Boss1.top' is not on the solid; feature 'Boss1' is suppressed.` (`is skipped` / `is past the rollback bar`). REMOVED / INTERIOR keep `FaceNotActiveError` plus prefix. Tests: Boss1 suppressed, and host rolled back to before Boss1, each `==`. |
| N1 canonical scalars | Each component is `_num(round(v, 9))`: round half-even to 1e-9, then `hashing._num` (12 significant digits, `-0.0` → `0.0`, NaN and inf refused). |
| N2 digest line | Exact line `host|{slot}|{instance}|{id}|{kind}|o=(x,y,z)|n=(…)|x=(…)`, appended to the sketch feature's digest only when `source_kind == 'host'`. Downstream features fold it via `_REFERENCE_KEYS`. |
| N3 no edge kind | Main has no stable edge name (`named_edge` is `<face>.edge_N` only, `:1480–1491`). Drop `'edge'` from this slice's kinds. Refuse `Edges cannot be bound yet: every edge id is a list index.` |
| N4 ambiguous stems | Two `Rib` features: refuse via `OccurrenceFeatureIndex.is_ambiguous` (`feature_names.py:450`) with: `Rib names more than one feature on housing_1. It rebinds if another Rib is added before it. Bind a named face, not a repeated name.` |
| N5 datum-bound sketch | Host `XY_plane` is the child's own `XY_plane` (K1). First sketch writes `@part.sketch(part.XY_plane)`, not `plane_from_face` without `name=`. |
| N6 cycle = execution order | Host must already be in this `Assembly`'s `_instances` when `insert()` runs. Same sentences as r1. |
| N7 host hash error | If the host's `part_geometry_hash` raises `GeometryHashError`, the child is uncacheable (`brep_reuse_key` is `None`), as in `brep_cache.py:340–344`. |
| N8 hidden / transparent host | A hidden or transparent host still resolves. Standalone refusal is raised because the runner injects `context` only when `insert` passes one (`:602–606`). |
| N9 runner cite | Injection is `runner.py:602–606`, not the docstring at `:513–518`. |
| L1 `side_N` | Lead 2 ruling 2026-09-27. ALLOW `Boss1.side_N` this slice. It is a profile-segment index that rebinds silently if a segment is inserted before it, the same class as `edge_N`. Stable side naming is a follow-up. |

## Unverified

Issue #2762 body (403 / 404). Draft PRs opened after this fetch.
QFileDialog options by platform (phase 2 follows File → Open).
