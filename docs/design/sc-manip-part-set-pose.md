# Part.set_pose — part-body Move on the triad (phase 1 spec)

Seat: UI (+Kernel). Launched-by: Planner, for Kenforma Lead 2. Branch:
`seat/kernel-set-pose-g19` (G19 implementation). Spec origin:
`cursor/sc-manip-part-set-pose` / #2772. Open questions in this
doc are closed; each decision is recorded in
[docs/decisions.md](../decisions.md) (2026-09-29 and 2026-09-27
entries). Citations are `file:line` on the spec-era main.
Fold r1 of UI review 5333676355 and fold r1 of Kernel review
5862967179 are in this text (resolution tables at the end).

### Closed questions (G19)

| Question | Decision | Recorded |
|---|---|---|
| Method vs pose feature | Method, not a `FeatureNode`; applied after build; pose-blind hash | `docs/decisions.md` 2026-09-29 |
| Part-document drawings posed or unposed? (L2-a) | Unposed (`FeatureEvaluator(..., posed=False)`) | `docs/decisions.md` 2026-09-27 |
| In-context host frame posed or unposed? (L2-b) | Posed, via `pose_frame` | same |
| Identity after move-back: keep zero call or delete? (L2-c) | Keep the six-argument zero call | same |
| World composition | `T_instance @ T_part_pose`, once | `docs/decisions.md` 2026-09-29 |
| Non-rigid matrix input | `FeatureBuildError` (`‖RᵀR − I‖∞ > 1e-9` or `det R ≤ 0`) | same |

Matrix row, exact: **Manipulators (triad / drag handles)**
([docs/competitive-feature-matrix.md](../competitive-feature-matrix.md)
L213, Feel like CAD, must-have, 1 point). Kenforma cell today:
`Partial — distance-mate drag (#658) + tangent pick-to-mate (#757);
not a 3-axis triad`. #2635 merged the assembly triad; the cell stays
Partial because a part solid still cannot move.

`gh api repos/Kenforma-foundation/kenforma/issues/2763` returned HTTP
403 for this token (Issues REST is blocked; GraphQL could not resolve
the number). The brief is the Planner launch for #2763 plus the U6
deferral in [docs/u6-manipulator-triad.md](../u6-manipulator-triad.md).

## Overlap check (do not build twice)

Searched open PRs on 2026-09-28 (`gh api search/issues`, repo
`Kenforma-foundation/kenforma`, `is:pr is:open`) for `triad`,
`transform`, `move`, `pose`, `set_pose`, `Part.set_pose`, `part-body`,
`sc-manip`, `2763`, `replace_spans`, `triad_commit`, `manipulator`.

| Query | Open hits that matter | Already this unit? |
|---|---|---|
| `triad` | 6: #2572 mate-distance overlay, #2681 Z-up camera, #2663 sketch-on-plane, #2654 GPU loops, #2634 U3 chamfer, #2630 sketch trim | No |
| `set_pose` / `Part.set_pose` / `sc-manip` / `triad_commit` / `#2763` | 0 | — |
| `pose` | camera / rollback / solver / loft / hole PRs; none name `Part.set_pose` | No |
| `move` | 56, mostly "Moves:" / rollback bar / camera still; none a part-body triad | No |
| `manipulator` | #2634 chamfer (false positive) | No |
| `replace_spans` | U1 / U3 / U12 / sketch-on-plane / TJ specs reuse the writer | No |

#2635 (`U6: assembly Move triad`) is **merged**
(`mergedAt` 2026-09-27T08:56:03Z). #2572 still owns the mate-distance
overlay and is left untouched, same as U6. No open PR builds
`Part.set_pose` or a part-body Move on the triad. This spec proceeds.

## What already ships

| Piece | Where on `012ff5cb` | What it is |
|---|---|---|
| Assembly triad | `kenforma/ui/triad_session.py`, `triad_math.py`, `triad_input.py`, `triad_commit.py`; GPU draw `kenforma/ui/gl/triad_draw.py` | Nine handles. One pending pose. Enter commits. Esc writes nothing. |
| Instance placement | `PartInstance.translate` / `rotate_*` / `set_pose` in `kenforma/assembly/__init__.py:674` | The readable placement an assembly file already runs. |
| Source writer | `KenformaEditor.replace_spans` `kenforma/ui/editor.py:313` | One undo action. Move already calls it (`triad_input.py:90`, label `Move`). |
| Window undo / redo | `source_undo_step` `kenforma/ui/editor.py:442`; `KenformaMainWindow._undo_from_keyboard` `mainwindow.py:12824` | Consumes `SourceUndoStack` then `editor.undo()` / `editor.redo()`. Not `setText`. |
| Part solid | `Part` `kenforma/part/__init__.py:524` | One solid. No `Part.set_pose`. `independent_copy` says the share mark is not a pose and placement stays on `PartInstance` (`:2697`). |
| Body refusal | `PART_REFUSAL` `kenforma/ui/triad_commit.py:23`; `begin_move` `triad_input.py:22` | Any call with `assembly is None` shows no triad and writes nothing. |
| Menu / palette | `test_triad_command.py:42`; `CommandSpec('move')` `primary_chrome.py:413` | Context-menu `Move` is on an instance only. The palette key `move` already lists contexts `part` and `assembly`. |
| Geometry hash | `part_geometry_hash` `kenforma/geometry/hashing.py:567`; `GEOMETRY_HASH_VERSION = 1` at `:129` | Walks the feature tree and named faces. A placement is not geometry (`tests/test_geometry_hash.py:600`). |
| B-rep | `FeatureEvaluator.evaluate` `kenforma/export/_step/evaluator.py` | Walks `active_feature_nodes`, returns `(compound, shapes)`. No pose. |
| SDF viewport | `GlslSdfCompiler.compile` `kenforma/ui/gl/compiler.py:2370` | Emits the feature tree. **No transform slot** on a part document. Assembly instance transforms are a separate texture (`compile_assembly` `:3918`; `kenforma/gpu/transform_texture.py`). |
| U6 spec | [docs/u6-manipulator-triad.md](../u6-manipulator-triad.md) `:136` item 12, `:257` | Assembly-only does not close the row. Body move waits for `Part.set_pose`: one rigid placement, one call, applied after build, face ids and hashes computed pre-placement, full 3D rotation. |

## API shape: `Part.set_pose`, not a pose feature

Phase 2 adds **`Part.set_pose`**, mirroring
`PartInstance.set_pose` (`kenforma/assembly/__init__.py:674-717`).
It is **not** a `FeatureNode` and **not** a row in the feature tree.

```python
def set_pose(self, tx, ty=None, tz=None, rx=None, ry=None, rz=None) -> 'Part':
    """One rigid placement of the finished solid, in part space.

    tx, ty, tz — length Quantity (same contract as PartInstance.set_pose).
    rx, ry, rz — angle Quantity, optional, default zero.
    Rotation is R = Rx·Ry·Rz (column vectors: Z first, then Y, then
    X, about fixed axes), same as PartInstance.set_pose:709
    ("applied Z→Y→X, extrinsic").
    A second call replaces the first. Returns self.

    A single 4×4 SI ndarray may be passed as tx (ty…rz omitted).
    Scale or shear raises FeatureBuildError (G19):
    "Part.set_pose refuses a non-rigid transform (scale or shear). …"
    """
```

**Why a method, not a feature.**

1. U6 already named the Kernel API: one call, applied after build,
   face ids and hashes computed pre-placement
   ([docs/u6-manipulator-triad.md](../u6-manipulator-triad.md) `:139`).
2. `FeatureNode` (`kenforma/part/__init__.py:237`) is a modelling
   operation. `_PUBLIC_PART_METHODS` (`:298`) is the stamp set
   `_register_feature` (`:1241`) reads. A pose is not an extrude.
3. `_feature_digest` (`kenforma/geometry/hashing.py:391-415`) hashes
   `kind`, `name`, `params`, and `suppressed`. A pose feature would
   either enter that digest (posed hash ≠ unposed hash, which this
   issue forbids) or need a special-case hole in the hasher.
4. An unknown parameter type already raises `GeometryHashError`
   (`hashing.py:138`). The "Refusing rather than guessing"
   paragraph at `hashing.py:105-109` is the module docstring, not
   the class. Teaching a dummy feature that must not hash is worse
   than not creating the node.
5. Suppress, rollback, and the tree chrome walk `_features`. A pose
   that is not a feature cannot be suppressed and does not consume a
   rollback slot. The file is the model: deleting or editing the
   `part.set_pose(...)` line is the suppress.

**Stored state.** `Part` grows `_pose`, a 4×4 SI matrix, default
`I`. Construction-time fields (`name`, `part_number`) stay as they
are. `_pose` is mutable after build, like a later feature, so
`_snapshot_state` (`kenforma/part/__init__.py:1746`) and
`_restore_state` (`:1857`) must carry it — the same reason datums
are in the snapshot (`:1768`). `independent_copy` (`:2680`)
deep-copies the instance today, so a copied `_pose` comes along;
the share-B-rep mark at `:2697` stays "not a pose".

**Applied after build.** Features, sketches, fillets, and face
propagation always run in unposed part space.
`_register_feature` → `_rebuild_face_registry` (`:1263`) still
assigns identifiers before any placement.

`FeatureEvaluator.evaluate` applies `_pose` as its last step, after
`_encode_g1_on_tangent_edges` and before the return at
`step.py:913`: `current_solid =
BRepBuilderAPI_Transform(current_solid, trsf, True).Shape()`. Here
`trsf` is `_pose` with its translation × 1000, because the
evaluator is millimetres (same conversion as `clash._transform_mm`).
When `np.array_equal(_pose, np.eye(4))` the call is skipped, so
today's compound is returned unchanged. `brep_cache.install()`
wraps all of `evaluate`, and `clash._placed_solid` memoises
`evaluate()` under `brep_reuse_key`. So the cached solid **is
posed**, and `brep_reuse_key` appends `|pose=` +
`_pose_reuse_token(part._pose)` (`repr(round(x, 12))` SI)
**after** `|ghv=`. It goes
after `|ghv=` so `_step_digests_in_key`, which splits the `|step=`
field on `|ghv=`, is unchanged. The suffix is omitted when `_pose`
is identity, so every existing key string is unchanged. It is also
omitted for an unposed request (`FeatureEvaluator(part, posed=False)`,
see Relevance / drawings). Pose is never applied in the cache wrapper.

Named-face predictions (`named_face_frame`,
`drawing.binding.expected_attrs`) stay in unposed feature space.
Any consumer that pairs them with the posed B-rep, or composes them
into a world frame, first maps them by `_pose` through one helper,
`pose_frame(part, frame)`: point ← `T_pose·p` in SI; normal and
axis ← `R_pose·n`. Phase-2 callers:
- `export/step._bind_active_faces` (`step.py:16122-16165`; STEP
  labels and PMI);
- `PartInstance.face()` and `axis()` (named-face branch;
  `assembly/__init__.py:721-794`);
- the assembly-view face index `_index_faces(part, compound)`
  (`drawing/view/assembly.py:282`, `_hidden_line.py:468`);
- the #2771 in-context resolve (K4).

`drawing/autodim/_catalog` and the other part-document drawing
matchers are **not** callers: part drawings use the unposed
evaluator (L2-a, Relevance / drawings).

Explicit `normal=`/`point=` are already in the posed part frame
and are not mapped. Canonical faces read the posed `bbox_si`.

`bbox_si` (`kenforma/part/__init__.py:872`) currently unions feature
extents and would not see the pose. Phase 2 transforms that AABB by
`_pose` so Fit frames the posed body. Under rotation the result is
the loose 8-corner AABB; canonical `face('+Z')` mates read it via
`_bounding_face_point` (`assembly/__init__.py:894-919`).

**Units.** Same as `PartInstance.set_pose`: each translation is a
length `Quantity`; each rotation is an angle `Quantity` or omitted.
Phase 2 adds the six slots to `tools/migrate_units.py` next to the
existing `PartInstance.set_pose` rows
(`tools/migrate_units.py:95-100`) and to the table in
[docs/tier-1.5-strict-units-design.md](../tier-1.5-strict-units-design.md)
`:133`.

Messages are pinned `==`:
- A non-Quantity translation raises
  `TypeError: Part.set_pose(tx=...) requires a length Quantity (e.g. 1.0 * mm), got float.`
- A Quantity that is not a length raises
  `TypeError: Part.set_pose(tx=...) requires a length Quantity (e.g. 1.0 * mm); got a Quantity with non-length dimensionality.`
- Angles use the shared `_to_radians` wording with
  `_method='Part.set_pose(rx)'`. Lift it to a helper both classes
  call (it's on `PartInstance` today, `assembly/__init__.py:969-990`).
- A non-finite value raises
  `ValueError: Part.set_pose(tx=...) must be finite, got nan mm.`
  The same applies to each slot, and it is checked before `_pose`
  is touched, so a refused call leaves the previous pose.

`_pose` is stored in SI metres. Rotation is built only from the
three angles, so it is orthonormal by construction. There is no
`Part.set_transform`. G19 accepts a 4×4 SI ndarray as `tx`
(other slots omitted) and refuses scale or shear with
`FeatureBuildError` when `‖RᵀR − I‖∞ > 1e-9` or `det R ≤ 0`
(pinned sentence `RIGID_POSE_REFUSAL`). A NaN or inf in the matrix
refuses with `POSE_FINITE_REFUSAL` (`Part.set_pose transform must
be finite.`), not the orthonormality sentence. `FeatureEvaluator`
applies the same guard before `BRepBuilderAPI_Transform`.

**Not in the name.** `Part.name` (`:791`) is the constructor
identifier. The pose is not appended to the name and is not a
feature name. Face identifiers (`Boss1.top`) stay pre-placement
strings.

### Composition with assembly instance transforms

World point:

```
p_world = T_instance @ T_part_pose @ p_feature
```

`Assembly.insert` (`kenforma/assembly/__init__.py:1355`) runs the
part file, so a `part.set_pose` in that file is already on the
resolved `Part`. U6 Move still writes only the instance placement
(`triad_commit.commit_move`, `:187`). Body Move writes only
`part.set_pose`. They do not edit each other's calls.

`PartInstance.transform` never includes `T_part_pose`. `solve()`,
`instance_dof` (`assembly/dof.py`, #2635) and the triad's free
twists stay on `T_instance` alone. Their residuals see the pose
through the posed `FaceRef` locals (K2), so DOF counts are
unchanged. Consumers that read the posed `evaluate()` or the posed
`bbox_si` apply `T_instance` only:
- `clash._placed_solid` (`clash.py:799-852`);
- `drawing/view/assembly`;
- canonical-face mates.

`geometry/measure.mass_properties` is part-local (Lead 2 ruling);
it evaluates `posed=False`.

Consumers that don't read the B-rep compose
`T_instance @ T_part_pose`, once:
- `assembly_hashing._instance_line` (the multiply is skipped when
  `_pose` is identity);
- `compile_assembly` / `transform_texture`;
- the part-document SDF with `T_instance = I`;
- the imported-STEP overlay (`geometry/step_tessellate.py`), whose
  meshes are unposed (D2 below).

An instance Move keeps its pivot at the instance origin, not at
the posed body.

`assembly_geometry_hash` (`kenforma/geometry/assembly_hashing.py:66`)
already hashes `part_geometry_hash` plus the instance 3×4
(`_instance_line` `:98-117`). A part-body pose that is absent from
both would be invisible to an assembly drawing pin. Phase 2
**composes** `T_instance @ T_part_pose` into that existing pose
slot of `_instance_line` (not into `PartInstance.transform`).
Identity `_pose` is byte-identical to today's line, so
`ASSEMBLY_HASH_VERSION` (`:63`) stays 1 and no current assembly pin
moves. A non-identity part pose must move that hash; that is the
job the module states at `:37`.

An in-context `ContextHandle` resolves in the host's **posed**
part frame (Lead 2 ruling 2026-09-27):
`pose_frame(host, named_face_frame(host, id))`. That posed frame
(1e-9) is what #2771 K2 folds into the child's digest. So a host
`set_pose` moves the child's `part_geometry_hash` and misses
`brep_reuse_key`, while the host's own hash stays pose-blind. The
#2771 child's copied placement is the host's `T_instance` only
(`host.transform`), because the host body pose already enters
through `pose_frame`. The world frame is then
`T_instance_host @ T_pose_host @ p`, applied exactly once.

SDF: `GlslSdfCompiler.compile` (`compiler.py:2370`) emits unposed
feature-tree GLSL. There is no transform slot on a part document
today. `compile_assembly` (`:3918`) already multiplies by the
instance inverse via `kenforma/gpu/transform_texture.py` (RGBA32F
rows; `_upload_transform_texture` at
`kenforma/ui/gl/viewport.py:4543` re-uploads without compiling).
Phase 2 composes `T_part_pose` into that same world-to-local
(part document: instance = `I`). GPU owns `kenforma/ui/gl/` per
[docs/team-plan.md](../team-plan.md) §2; UI calls it. Without
that multiply the rebuilt OCC body would move and the viewport
would not.

**Drag preview (GPU acceptance).** While a body session is
dragging, the pending pose is shown at drag rate **without a
shader recompile per frame**. The instance path already stores
pose as a texture-row write (`kenforma/gpu/transform_texture.py`;
`_upload_transform_texture` at `kenforma/ui/gl/viewport.py:4543`),
not a `compile` / `glCompileShader`. Body preview uses that
same slot. After compose lands, the shader already multiplies
by a world-to-local. Each drag frame uploads the pending
`inv(T_pending)` — a `mat4` uniform on a part document, or the
single-part / instance texture row the instance path already
packs (module-head layout in `transform_texture.py`). `compile`
and `compile_assembly` stay frozen for the session. A per-frame
shader compile is a GPU fail.

## Sitting sketch and rollback bar

#2724 / [docs/ux/sketch-canvas-context-menu.md](../ux/sketch-canvas-context-menu.md)
says sitting-sketch menus carry only sketch rows, and Esc never
exits the sketch. The triad also owns Esc and Enter. Phase 2
does not start a body session in either of these states.

**Sketch sitting.** `MenuState.sketch_active` (`context_menu.py:1070-1072`)
is true. Move is absent from the canvas menu (empty space is
`sketch_canvas_entries` at `:4041`; `FACE_IN_PART` also omits
`KEY_MOVE_TRIAD`). The part-tree Move row is absent. Ctrl+K
`move` refuses, shows no triad, writes nothing. Status is
exactly `Exit Sketch first, then choose Move. Nothing was moved.`

**Rollback bar down.** `Part.rollback_index` is not `None`
(`kenforma/part/__init__.py:2744-2746`; the hash already writes
`rollback|<index>` only while the bar is down,
`hashing.py:89-94`, `:561-564`). Move is absent from the canvas
menu, the `FACE_IN_PART` menu, and the part-tree row. Ctrl+K
`move` refuses, shows no triad, writes nothing. Status is
exactly `Clear the rollback bar first, then choose Move. Nothing was moved.`
The pose is not applied to the rolled-back body. A parked bar
is history, not a placement.

Tests: `tests/test_ui_triad.py` for both Ctrl+K refusals (file
unchanged, no triad, `==` on the sentence). `tests/test_triad_command.py`
for the `FACE_IN_PART` menu (Move in when the part is idle; absent
while a sketch is sitting and while the bar is down) and for
empty part canvas (Move in when idle; absent in those two
states).

## Source-writing path through `replace_spans`

The gesture is the U6 triad. Enter still goes
`commit_active` → `editor.replace_spans(..., label='Move')`
(`triad_input.py:69-97`). `setText` stays the loader
(`editor.py:339`). One call is one undo entry (`:359-370`).

Phase 2 adds `commit_body_move` beside `commit_move` in
`kenforma/ui/triad_commit.py`. Same `TriadCommit` dataclass
(`:41`). Same literal rule (`<number> * unit`), same expression
refusal sentences, same new-call units (mm and degree).

**Find the part.** One top-level `Assign` whose value is `Part(...)`.
Two assignments of that name refuse with the U6 sentence
(`triad_commit.py:268-308`), naming the part. A `set_pose` inside
any compound statement (function, class, `if`, `for`, `while`,
`with`, `try`, `match`) is refused with the widened
`NESTED_PLACEMENT` sentence (K5). No `Part()` assignment: exactly
`No Part() assignment to place set_pose after. Nothing was moved.`
(Decision 5, `==`).

**Edit or insert.**

- Existing module-scope placement on that part: collapse every
  placement statement into one `set_pose`, one span per statement,
  matching U6 `_commit_set_pose` (`triad_commit.py:416-426`). The
  first statement becomes the new call; each later one is replaced
  with empty. The file ends with exactly one `part.set_pose(...)`
  line. A mixed translate/rotate session is the same promotion as
  U6 item 11 and `commit_move` (`triad_commit.py:187-257`). Several
  `set_pose` calls are not "rewrite the last and leave earlier
  ones" — that is not what U6 does.
- No `set_pose` yet: insert
  `name.set_pose(tx * mm, ty * mm, tz * mm, rx * degree, ry * degree, rz * degree)`
  immediately after the last top-level **modelling** statement that
  names that part, and **before** the first top-level statement that
  reads or exports it. Modelling is the `Part()` assign, a
  `@part.sketch` on that part, a `_PUBLIC_PART_METHODS` call
  (`kenforma/part/__init__.py:298-305`) on that part, or a datum on
  that part (`offset_plane`, a plane / axis / csys factory). Read
  or export is `part.export_step`, `part.export_stl`, `show(part)`,
  `print(part.volume)` (and `print` of any other part attribute),
  and any other statement that names the part and is not modelling.
  A trailing `part.export_step(...)` that merely names the part is
  not an insert point — the pose would land after the output and
  the export would be unposed. Test: `tests/test_triad_body_commit.py`
  — a file that ends in `part.export_step(...)` gets `set_pose` on
  the line above the export.
- **Written text.** Numbers are written with
  `dimension_drag.format_magnitude` (4 decimals, trailing zeros
  stripped, at least one decimal), and `"-0.0"` is normalised to
  `"0.0"`. The call is always the full six-argument form, even
  when the existing call omits rotations or uses keywords. A
  session that ends at identity keeps
  `part.set_pose(0.0 * mm, 0.0 * mm, 0.0 * mm, 0.0 * degree, 0.0 * degree, 0.0 * degree)`
  and does not delete the line (Lead 2 ruling 2026-09-27).
  Move-then-reverse restores the pose within 1e-4 mm and 1e-4°,
  not byte for byte; Ctrl+Z is the byte-exact path. A placement
  of the part inside any compound statement is refused, and
  nothing is written:
  `Placement of {name} is inside {a function|a class|an if block|a for loop|a while loop|a with block|a try block|a match block} on line {n}. Nothing was moved.`
  Only `set_pose` is collected on a `Part`, because `Part` has no
  `translate` / `rotate_*`. `_nested_placement`
  (`triad_commit.py:293-307`) today scans only `FunctionDef`,
  `AsyncFunctionDef` and `ClassDef`, and `_find_chain` collects
  only top-level statements, so a `set_pose` under a module-scope
  `if` would silently undo the Move unless that scan is widened.
  The triad writes `Part.set_pose` with `format_magnitude` (4
  decimals); #2771's copied child placement uses `repr` (exact
  round-trip). These are different writers, on purpose.
- **Units import in the same batch.** The new call writes `* mm`
  and `* degree`. U6 `_commit_set_pose` (`triad_commit.py:405-441`)
  never adds an import. `commit_body_move` must. If the file
  already has a module-scope `from kenforma.units import ...`, add
  the missing names to that line (same pattern as
  `sketch_emit._ensure_angle_unit` at `kenforma/ui/sketch_emit.py:385-405`).
  If it has none, insert `from kenforma.units import mm, degree`
  after the last import (or at the top). That import edit is a
  **second span in the same** `replace_spans` call as the pose
  write (`editor.py:314-376`), so `beginUndoAction` / `endUndoAction`
  (`:359-370`) keeps one undo step. Tests in
  `tests/test_triad_body_commit.py` and `tests/test_ui_triad.py`: a
  file that imports only `mm` gains `degree`, the written file
  `exec`s, and one Ctrl+Z removes both spans.

Mate calls, comments, and inserts between statements stay. The
commit does not edit `sk.point` or `offset_plane`.

### Round-trip example

Before (a part file, no pose):

```python
from kenforma.units import UnitSystem, mm, degree
from kenforma.part import Part

units = UnitSystem('mm', 'degree')
part = Part(name='block', units=units)

@part.sketch(part.XY_plane)
def profile(sk):
    sk.rect(20 * mm, 10 * mm, name='outline')
    return sk

Boss = part.extrude(profile, depth=5 * mm)
```

User starts Move on the solid, drags X by 12.0 mm (snap on), Enter.
`commit_body_move` returns one insert span (this file already
imports `mm` and `degree`). `replace_spans` writes:

```python
Boss = part.extrude(profile, depth=5 * mm)
part.set_pose(12.0 * mm, 0.0 * mm, 0.0 * mm, 0.0 * degree, 0.0 * degree, 0.0 * degree)
```

A second Move that rotates 15° about Z and translates nothing
replaces that call (mixed or second-axis sessions become one
`set_pose`, same as U6 `:247`):

```python
part.set_pose(12.0 * mm, 0.0 * mm, 0.0 * mm, 0.0 * degree, 0.0 * degree, 15.0 * degree)
```

Re-run. `Part._pose` equals the written 6-vector. The OCC compound
and the SDF query see `T_part_pose`. `part.geometry_hash` equals
the hash of the same file with the `set_pose` line deleted. The
instance transform of an assembly that `insert`s this file is
unchanged; world = `T_instance @ T_part_pose`.

`replace_spans` contract, reused as-is (`editor.py:313-376`):

- Each tuple is `(start, end, expected, text)` in Python `str`
  indices.
- Overlap raises `ValueError` (`Span edits overlap.`).
- Mismatch returns exactly `The code at that span changed. Nothing
  was written.`
- Auto on: do not call `_run_now` (the 500 ms timer already will).
  Auto off: `_run_now()` once (`triad_input.py:94`).

## Undo and redo

No new `undo_scope` kind. The write is an ordinary editor undo.

1. Enter → one `replace_spans` with `label='Move'` and
   `source_undo=self._source_undo` (`mainwindow.py:3441-3446`).
2. That method `beginUndoAction` / `endUndoAction` and, on a real
   change, `source_undo.push('Move', before, after)` (`editor.py:359-375`).
3. Ctrl+Z: `_undo_from_keyboard` (`mainwindow.py:12824`) →
   `source_undo_step` (`editor.py:442`). When `editor.text()` equals
   the command `after`, consume the command and `editor.undo()`
   once. The buffer is byte-identical to the pre-Move source.
4. Ctrl+Y / Ctrl+Shift+Z: the same in reverse (`:12846`) —
   consume only when the buffer equals `before`, then
   `editor.redo()` once.
5. Typing after the write, then window Undo, removes only the
   typing and leaves the stack command (already pinned in
   `tests/test_editor_replace_span.py`).
6. Esc before commit: `cancel_move` (`triad_input.py:61`). No
   `replace_spans`. Buffer unchanged. Status is exactly
   `Move cancelled.` (`MOVE_CANCELLED`, `triad_commit.py:34`).
7. Ctrl+Z **while the triad is up** (before Enter): the same as
   Esc. Call `cancel_move`. Do not call `source_undo_step`
   (`editor.py:442`) and do not pop the previous source edit.
   Buffer unchanged. Status is exactly `Move cancelled.` This is
   any active session (`kind` `'instance'` or `'body'`). The
   window intercepts at `_undo_from_keyboard`
   (`mainwindow.py:12824`) before the editor stack. Test:
   `tests/test_ui_triad.py`.
8. Ctrl+Z **after** a body commit, Auto on: `source_undo_step`
   restores the pre-Move buffer. The 500 ms timer re-runs. After
   that re-run, `_last_part._pose` is identity and the next Move's
   triad origin is `(0, 0, 0)` m. Test: `tests/test_ui_triad.py`.

Kernel `Part.undo()` is not the Move gesture. It exists for
in-process feature edits. After a file re-run, the pose lives in
source; editor undo is what the user sees. Snapshot/restore of
`_pose` is only so an in-process `part.set_pose` inside
`undo_group` is not lost.

## How the triad switches instance Move vs part-body Move

Same nine handles, same snap, same readout, same Esc/Enter. The
session grows a `kind` of `'instance'` or `'body'`.

| | Instance (ships, #2635) | Body (this unit) |
|---|---|---|
| When | `viewport._assembly` is set and a `PartInstance` is selected or right-clicked | Part run (`_last_part` set, `_assembly is None`) and the user chose Move. Not while a sketch is sitting and not while the rollback bar is down. |
| Start | `begin_move(host, assembly=asm, instance=inst)` (`triad_input.py:22`) | `begin_move` with `assembly=None` and `part=part` (new kwarg), **only after GPU composes `T_part_pose` on main**. Until that compose lands, today's `assembly is None` path that returns `PART_REFUSAL` (`triad_input.py:29-32`, sentence at `triad_commit.py:23-26`) **stays**. |
| Origin / pivot | Instance origin (`transform` translation) (`triad_input.py:38-44`) | Image of the part origin under `_pose` (identity → `(0,0,0)`). A second session after a committed `(12 mm, 0, 0)` and a re-run starts at `(12, 0, 0)` mm. |
| Status on start | `MOVE_START` or the mate-pull warning | `MOVE_START` (`triad_commit.py:30-32`). No mate warning (no mates). |
| Commit | `commit_move` → instance `translate` / `rotate_*` / `set_pose` | `commit_body_move` → `part.set_pose`. Enter status is exactly `Moved.` |
| Empty selection in an assembly | `SELECT_COMPONENT` (`:28`) — unchanged | n/a |
| Empty selection in a part | n/a | Move still starts: there is one body. |
| Context menu | `KEY_MOVE_TRIAD` on `FACE_IN_ASSEMBLY` / `INSTANCE` (`context_menu.py:1155-1156`, `:4022`) | Same key on `FACE_IN_PART`, on empty part canvas (`EMPTY` + `has_part` + not assembly; `_view_wide` at `context_menu.py:4142` is empty-space today and has no Move), and on the part-tree solid row. Still absent on empty space in an assembly, on a feature row that is not the solid, on a drawing, while a sketch is sitting (`sketch_active`, `context_menu.py:1070-1072`; sitting-sketch menus are sketch rows only, [docs/ux/sketch-canvas-context-menu.md](../ux/sketch-canvas-context-menu.md)), and while the rollback bar is down. Not a seventh radial-ring slot (`RING_ORDER` stays 6). |
| Palette | `CommandSpec('move')` already has `contexts=frozenset(('part', 'assembly'))` (`primary_chrome.py:413-416`) | Keep that. `_start_triad_from_palette` (`mainwindow.py:3384`) branches on assembly vs part instead of always refusing a part, after GPU compose. Sitting sketch and rollback refuse (pinned sentences below). |
| Assembly + part face | Still an instance Move of that component | Opening the component's `.kenforma` is how you body-move it (`KEY_OPEN`). Optional status hint on an instance Move, `Open the part to move its body`, is out of this fold (UI N2). |

`PART_REFUSAL` stays until GPU's compose of `T_part_pose` is on
main. The UI PR that deletes it and starts body sessions is the
last land, after Kernel, GPU, and OCC (see Implementation plan).
The pins at `tests/test_triad_commit.py:61` and
`tests/test_ui_triad.py:267` stay until that UI PR, then invert:
the triad is shown, the file is written, the hash of the unposed
twin is unchanged.

## Hash policy

**The geometry hash of the unposed body is unchanged.** Pose is not
in the name and not in the digest.

`part_geometry_hash` (`kenforma/geometry/hashing.py:567-600`)
emits:

```
kenforma-geometry-hash|v{GEOMETRY_HASH_VERSION}
[rollback|<index>    — only while a bar is down]
feature|<name>|<digest>   — one line per FeatureNode, build order
face|<id>|<digest>        — every named face
```

`_hash_components` (`:512`) walks `_features` and the face
registry. `_feature_digest` (`:391`) reads `kind`, `name`,
`params`, `suppressed`. `_pose` is none of those. `Part.name` /
`part_number` / `description` are already documented as not
geometry (`kenforma/part/__init__.py:603`; pinned in
`tests/test_part_metadata.py:130`).

The same policy is already on disk for *instance* placement:
`tests/test_geometry_hash.py:389-395` and
`test_a_placement_is_not_geometry` (`:600-607`) pin `bracket`,
`angle_bracket:bracket_horiz`, and `angle_bracket:bracket_vert` to
one literal because "a pose is not geometry". A part-body pose is
the same fact one level down.

**`GEOMETRY_HASH_VERSION` stays 1** (`hashing.py:129`). Bump only
when an already-stored unique-name hash would change (`:119-128`,
`:66-69`). This unit adds no feature line and no header field.
`tests/test_geometry_hash_v1_pins.py:76-80` stays green without
editing the pins (`EXAMPLE_HASHES['bracket']`, the wing, length
67, `_sweep() == EXAMPLE_HASHES`).

**No `EXAMPLE_HASHES` row moves.** No shipped example calls
`Part.set_pose`. The hasher does not read `_pose`, so even a
hypothetical example that did would keep its row — and phase 2
does not add that call to any example. Regeneration is forbidden
unless a later PR changes real feature geometry and says so.

**`brep_cache`.** The cache key is `part_geometry_hash + activity +
step files + |ghv=` (`kenforma/geometry/brep_cache.py:340-358`).
`brep_cache.install()` wraps all of `evaluate`, and
`clash._placed_solid` memoises `evaluate()` under
`brep_reuse_key`, so the cached solid **is posed**. Phase 2
appends `|pose=` + `_pose_reuse_token(part._pose)`
(`brep_cache.py`, `repr(round(x, POSE_REUSE_DECIMALS))` with
`POSE_REUSE_DECIMALS = 12`) **after** `|ghv=`. It goes after
`|ghv=` so `_step_digests_in_key` (`brep_cache.py:371-385`), which
splits the `|step=` field on `|ghv=`, is unchanged. The suffix is
omitted when `_pose` is identity, so every existing key string is
unchanged. Pose is never applied in the cache wrapper. **Not** a
`GEOMETRY_HASH_VERSION` or `EXAMPLE_HASHES` move.

**Assembly hash.** Compose into the existing instance pose slot
(see Composition). `ASSEMBLY_HASH_VERSION` stays 1. No current
row of an assembly pin table moves.

**Relevance / drawings.** Face identifiers and
`feature_geometry_hash` are pre-placement. A sheet that names
`Boss1.top` stays bound. Part-document drawings project the
**unposed** body (Lead 2 ruling 2026-09-27: "a pose is not
geometry", matching how an instance placement does not change a
part drawing). STEP export, clash, the viewport
and assembly drawings stay posed. The drawing relevance digest
therefore does not need the pose.

Mechanism (Kernel 5863061778 D1, Lead 2 ruling 2026-09-27):
`FeatureEvaluator.__init__(self, part, *, posed=True)`
(`step.py:800`). With `posed=False` the last step skips `_pose`.
The `brep_cache` wrapper (`brep_cache.py:439`) passes
`self._posed` to `brep_reuse_key(part, posed=...)`, which omits
`|pose=` when `posed=False`, so an unposed request shares today's
identity key. Part-document drawings construct
`FeatureEvaluator(part, posed=False)` at
`drawing/view/_hidden_line.py:308`, `drawing/view/section.py:672`,
`drawing/view/detail.py:208` and `drawing/autodim/_catalog.py:300`.
Their `expected_attrs` matching is **not** mapped through
`pose_frame`. `drawing/view/assembly.py:252` keeps the posed
default. Its `_index_faces(part, compound)` (`:282`,
`_hidden_line.py:468`) maps the predictions through `pose_frame`
before matching, then carries the faces through `T_instance` via
`.Modified` as today; without that map nothing binds, silently
(the `:265-281` comment). `pose_frame` callers are therefore
`export/step._bind_active_faces`, `PartInstance.face()`/`axis()`,
the assembly-view `_index_faces` and the #2771 resolve.
`autodim/_catalog` is not one. `autodim/_catalog.py:296-302` caches the
evaluated compound on `part._registry._cached_compound`; those
are snapshot semantics, and they are fine because `set_pose`
runs in the file before any catalog.

## Interaction with mates and constraints

- **Sketch constraints.** Unchanged. They live on the sketch in
  unposed part space.
- **Part document.** There are no mates. `mate_pull_warning`
  (`triad_commit.py:55`) is not called for a body session.
- **Assembly instance Move.** Unchanged: `instance_dof`, the
  "Mates on {name} will pull it back on the next solve." warning,
  commit still writes placement, mate calls are not edited
  (U6 item 13).
- **Body move of a part that assemblies insert.** The next
  assembly run sees the posed solid. Named-face ids are the same
  (`FaceRef` / `instance.face('Boss.top')`). Named-face
  predictions stay in unposed feature space; `PartInstance.face()`
  / `axis()` map them through `pose_frame` into the posed part
  frame (K2). The solver still multiplies those locals by
  `T_instance` only (`solver.py:369-398`, `:553-558`). Explicit
  `normal=` / `point=` are already posed and are not mapped;
  canonical faces read the posed `bbox_si`. A distance mate that
  was satisfied on the unposed body may now pull the *instance*
  on the next solve. That is correct and is not a body-Move
  warning. Body Move does not rewrite `mate_distance` /
  `mate_offset` (backlog 10c stays out).
- **#2572 overlay.** Not edited.
- **Fixed / grounded instance.** Still an instance-Move warning.
  Body Move in the part file is allowed except while a sketch is
  sitting or the rollback bar is down (see Sitting sketch and
  rollback bar).

## Exact test list

Phase 2 adds or inverts these files. Names are exact.

| File | Tier | What it proves |
|---|---|---|
| `tests/test_part_set_pose.py` | **new**, plain | `Part.set_pose` stores the 6-vector; a second call replaces; omitted rotations are zero; fluent `self`; `_snapshot_state` / `undo` restores `_pose`; `independent_copy` copies `_pose` and does not share mutation. `part.geometry_hash` of a posed block equals the unposed twin (`==`). `Part.name` is unchanged. Pins all four Units sentences (`==`): non-Quantity translation, non-length Quantity, `_to_radians` angle wording with `_method='Part.set_pose(rx)'`, non-finite `ValueError`. A refused call leaves `_pose` unchanged. |
| `tests/test_part_set_pose_occ.py` | **new**, `occ` | `FeatureEvaluator.evaluate` of the posed block: bbox / centroid / a known vertex moved by the translation (1e-9 m). Face identifiers `==` the unposed run. Identity pose: compound matches the unposed evaluate (explorer order). Two Parts with the same features, one posed, both `_kenforma_share_brep=True`: the second evaluate is not a hit and its centroid differs by the pose. `clash._placed_solid` on the two gives different solids. With `KENFORMA_INSERT_MEMO=0` the posed evaluate is still posed. An identity-pose key string `==` main's. A STEP export of a posed block labels the same identifier set as its unposed twin, with the same PMI count. An assembly inserting a posed part: `clash._placed_solid` centroid `== T_inst @ T_pose @ c0` (1e-9 mm) and `FaceRef.point_world` agrees. `inst.face('Boss1.top').point_local == T_pose @` the unposed point (1e-12). A distance mate on a posed part solves to the posed face. D1: the front view and autodim catalog of a posed block equal those of the unposed twin (edge count, bbox to 1e-9). D1: an assembly drawing of a posed part binds the same `InstanceFace` set as with the pose folded into the instance. D2: a posed part with an `import_step` body has its overlay mesh bbox moved by the pose (1e-9 mm). |
| `tests/test_geometry_hash.py` | extend | `test_part_pose_is_not_geometry`: posed vs unposed twin, `==`. Existing `test_a_placement_is_not_geometry` (`:600`) stays. `EXAMPLE_HASHES` literals and `test_no_example_hash_drifted` stay; this PR does not regenerate the table. |
| `tests/test_geometry_hash_v1_pins.py` | no edit | Stays green: `GEOMETRY_HASH_VERSION == 1`, 67 rows, bracket and wing literals. |
| `tests/test_assembly_geometry_hash.py` | extend | Identity part pose: assembly hash `==` today's. Non-identity `part.set_pose` moves `assembly_geometry_hash`. `ASSEMBLY_HASH_VERSION` stays 1. Instance `set_pose` still moves it (already pinned). |
| `tests/test_triad_body_commit.py` | **new**, plain | `commit_body_move`: insert after last **modelling** statement and **above** a trailing `export_step` / `show` / `print(part.volume)`; edit an existing `set_pose`; several `set_pose` calls collapse to exactly one line (one span per statement, `triad_commit.py:416-426`); mixed session is one call; expression / two-assign / nested-function refusals; units already in the file stay; a file that imports only `mm` gains `degree` in the same `replace_spans` batch and the result `exec`s; new call is mm and degree; preview matrix matches a re-`exec` of the written source within 1e-9. Composed rotation: a prior `rx = 30°`, then a drag of 15° about Z, goes through `_apply_pending` (`triad_commit.py:444`) and `_euler_deg` (`:471`); adding the angle to `rz` is wrong. Also cover the `\|ry\| ≈ 90°` branch (`:476-480`). `"-0.0"` is normalised to `"0.0"`. An identity result keeps the zero six-argument call. `if FLIP: part.set_pose(...)` is refused, asserted with `==`. A keyword or three-argument existing call is rewritten to six arguments. |
| `tests/test_insert_context.py` | extend (#2771) | With a posed host, the child's sketch plane origin `==` the posed host face (1e-9), and a change to the host's `set_pose` moves the child's `part_geometry_hash`. |
| `tests/test_triad_commit.py` | invert / keep | Drop `test_part_refusal_sentence` (`:61`) **in the UI PR after GPU compose**, not before. Assembly cases stay. |
| `tests/test_triad_command.py` | invert / add | `KEY_MOVE_TRIAD` **in** the `FACE_IN_PART` menu and **in** empty part canvas (`EMPTY` + `has_part` + not assembly) when the part is idle. Absent on empty assembly space, on a drawing, while a sketch is sitting, while the rollback bar is down, and not in `RING_ORDER`. Palette key `move`, title `Move`, no chord, not on the toolbar. |
| `tests/test_ui_triad.py` | invert / add | Invert `test_ctrl_k_move_on_a_part_refuses` (`:267`) **in the UI PR after GPU compose**: triad shown, `MOVE_START`, file unchanged until Enter. Add: Enter writes `part.set_pose` and status `Moved.`; one Ctrl+Z (Auto on) restores the buffer byte for byte, the re-run leaves `_last_part` at identity, and the next triad origin is `(0,0,0)`; redo restores the `set_pose` line; Esc writes nothing, status `Move cancelled.`; Ctrl+Z while the triad is up cancels like Esc and does not pop the previous source edit. After a first commit of `(12 mm, 0, 0)` and a re-run, the next Move's triad origin is `(12, 0, 0)` mm. Sitting sketch: Ctrl+K refuses with `Exit Sketch first, then choose Move. Nothing was moved.` Rollback bar down: Ctrl+K refuses with `Clear the rollback bar first, then choose Move. Nothing was moved.` Both: no triad, file unchanged, `==`. Assembly tests stay. |
| `tests/test_ui_feature_tree.py` | extend | Part-tree `Move` row is present in a part document and absent in an assembly, a drawing, and while a sketch is sitting. Also absent while the rollback bar is down. |
| `tests/test_editor_replace_span.py` | no edit | Writer already proven. |
| `tests/test_triad_drag.py` / `tests/test_triad_draw.py` | no edit | Same nine handles, same snap. |
| `tests/test_skill_docs.py` | only if Examples adds the API to a skill in the same wave | Do not mention `Part.set_pose` in `skills/*/SKILL.md` until the method exists. This spec does not edit skills. |

`TARGETED_SUBSET` is not touched. No schema version changes.

## Files and functions phase 2 will touch

Owners follow [docs/team-plan.md](../team-plan.md) §2. The launch
split is: **Kernel owns `kenforma/part`**, **UI owns `kenforma/ui`**
except `ui/gl`. Consult seats are listed where the tree already
splits them.

### Kernel — `kenforma/part` (this unit)

| File | Functions |
|---|---|
| `kenforma/part/__init__.py` | `Part.set_pose`, `Part.pose` / `_pose`; include `_pose` in `_snapshot_state` (`:1746`), `_restore_state` (`:1857`), `_prepare_restored_state`; transform `bbox_si` (`:872`) as the loose 8-corner AABB. Do not add a `FeatureNode` or a `_PUBLIC_PART_METHODS` entry. No matrix-form `Part.set_transform`. |

### Kernel — same seat, directories it already owns

| File | Functions |
|---|---|
| `kenforma/geometry/hashing.py` | **No digest change.** Do not read `_pose` in `_feature_digest` or `part_geometry_hash`. `GEOMETRY_HASH_VERSION` stays 1. `GeometryHashError` is at `:138` (the `:105-109` paragraph is the module docstring). |
| `kenforma/geometry/brep_cache.py` | Cached solid **is posed**. Append identity-omitted `\|pose=` + `_pose_reuse_token` (`repr(round(x, 12))` SI) after `\|ghv=`. Pose is never applied in the cache wrapper. |
| `kenforma/geometry/assembly_hashing.py` | `_instance_line` (`:98`): compose `T_instance @ T_part_pose` into `_pose` (skip the multiply when `_pose` is identity). `ASSEMBLY_HASH_VERSION` stays 1. |
| `kenforma/geometry/face_frame.py` | `pose_frame(part, frame)` beside `named_face_frame` (`:108`): point ← `T_pose·p` in SI; normal and axis ← `R_pose·n`. The one helper K2 callers use. |
| `kenforma/assembly/__init__.py` | `PartInstance.face()` / `axis()` named-face branch (`:721-794`) maps through `pose_frame`. Explicit `normal=` / `point=` are not mapped. Canonical faces read posed `bbox_si` via `_bounding_face_point` (`:894-919`). Lift `_to_radians` (`:969-990`) to a helper both `Part` and `PartInstance` call. `insert` (`:1355`) already runs the part file. `PartInstance.transform` never includes `T_part_pose`. |
| `kenforma/assembly/clash.py` | `_placed_solid` (`:799-852`) already memoises `evaluate()` under `brep_reuse_key` and then applies `T_instance` only. |
| `kenforma/assembly/dof.py` | `instance_dof` stays on `T_instance` alone (#2635). Residuals see the pose through posed `FaceRef` locals. |
| `kenforma/geometry/measure.py` | Measure is part-local (Lead 2 ruling). `_built_solid` calls `FeatureEvaluator(part, posed=False)`. |
| `kenforma/geometry/step_tessellate.py` | (`:114`, `:146-183`) meshes imported bodies from the file or from `evaluator._imported_shapes`. Both are unposed (the K1 pose step transforms only `current_solid`). The imported-body overlay composes `T_instance @ T_part_pose` (translation × 1000 mm) onto those meshes once; the part document uses `T_instance = I`. |
| `tools/migrate_units.py` | Six `Part.set_pose` slots next to `PartInstance.set_pose` (`:95`). |

### UI — `kenforma/ui` except `ui/gl`

| File | Functions |
|---|---|
| `kenforma/ui/triad_commit.py` | `commit_body_move` (import span + pose span in one batch; collapse every placement call, `:416-426`). Write six arguments with `format_magnitude` (4 decimals); normalise `"-0.0"` to `"0.0"`; keep the zero call at identity. Widen `_nested_placement` (`:293-307`) to every compound statement. Only `set_pose` is collected on a `Part`. Delete `PART_REFUSAL` / `part_move_refusal` **only in the UI PR after GPU compose**. Keep `commit_move` for instances. Add Decision 5 constants below. |
| `kenforma/ui/triad_input.py` | `begin_move(..., part=None)` starts a body session after GPU compose; sitting-sketch and rollback refusals; `commit_active` dispatches on session kind. |
| `kenforma/ui/triad_session.py` | `kind: 'instance' \| 'body'`. Same pending pose. |
| `kenforma/ui/mainwindow.py` | `_start_triad_from_palette` (`:3384`), `_begin_triad` (`:3407`), `_begin_triad_for_selection` (`:3402`) accept a part solid after GPU compose. `_undo_from_keyboard` (`:12824`) cancels an active triad before `source_undo_step`. |
| `kenforma/ui/context_menu.py` | Offer `KEY_MOVE_TRIAD` on `FACE_IN_PART` (`entries_for` `:1121`) and on empty part canvas (`_view_wide` `:4142`, `EMPTY` + `has_part` + not assembly). Omit it while `sketch_active` or the rollback bar is down. |
| `kenforma/ui/assembly_actions.py` | Unchanged (instance tree already has Move). |
| `kenforma/ui/feature_tree.py` | Part-tree context row `Move` when a part is loaded, no assembly, no sitting sketch, and the rollback bar is up. |
| `kenforma/ui/primary_chrome.py` | No new `CommandSpec`. Optionally add `part` / `body` to the `move` search stems (`:414`). |
| `kenforma/ui/editor.py` | No writer change. |

### GPU — `kenforma/ui/gl/` and `kenforma/gpu/` (team-plan seat 4; UI launches the review)

| File | Functions |
|---|---|
| `kenforma/ui/gl/compiler.py` | `compile` (`:2370`) and `compile_assembly` (`:3918`): compose `T_part_pose` into the world-to-local used for `sdf_partdef`. Inactive triad draw stays as U6 GPU item 1. Drag preview reads a uniform or texture row; `compile` is not called per frame. |
| `kenforma/gpu/transform_texture.py` | Rows pack the composed inverse, not instance-only. A body-session drag rewrites the pending row (or the part-document uniform) without a recompile. |
| `kenforma/ui/gl/viewport.py` | `_upload_transform_texture` (`:4543`), or a part-document `mat4` uniform, is the per-frame preview path. |
| `kenforma/ui/gl/triad_draw.py` | No new handle. Origin is the posed part origin for a body session. |

### OCC — `kenforma/export/_step/evaluator.py` (team-plan seat 2; Kernel names the pose, OCC applies it)

| File | Functions |
|---|---|
| `kenforma/export/_step/evaluator.py` | `FeatureEvaluator.evaluate`: after `_encode_g1_on_tangent_edges`, apply `_pose` (translation × 1000 mm) via `BRepBuilderAPI_Transform`; skip when identity. `_bind_active_faces` (`kenforma/export/_step/pmi.py`) maps named-face predictions through `pose_frame` before matching `occ_face_attrs` (STEP labels and PMI). Face identifier strings stay pre-placement. |
| `kenforma/drawing/binding/` | Part-document matchers are **not** mapped through `pose_frame`; they pair with the unposed evaluator. |
| `kenforma/drawing/view/_hidden_line.py`, `kenforma/drawing/view/section.py`, `kenforma/drawing/view/detail.py` | Construct `FeatureEvaluator(part, posed=False)` (`_hidden_line.py:308`, `section.py:672`, `detail.py:208`). |
| `kenforma/drawing/autodim/_catalog.py` | `FeatureEvaluator(part, posed=False)` at `:300`; the `expected_attrs` ↔ `occ_face_attrs` match (`:296-324`) is not mapped. Cache on `part._registry._cached_compound` (`:296-302`) is a snapshot; `set_pose` runs before any catalog. |
| `kenforma/drawing/view/assembly.py` | Keeps the posed default at `:252`. `_index_faces(part, compound)` (`:282`, `_hidden_line.py:468`) maps predictions through `pose_frame` before matching, then carries faces through `T_instance` via `.Modified`. |

### Out of scope for phase 2

- Flipping the matrix cell in *this* spec PR.
- `skills/kenforma-author/SKILL.md` (Examples, after the method exists).
- #2572 mate overlay; backlog 10c `mate_distance` rewrite.
- Sketch-literal / `offset_plane` fakes.
- A pose feature in the tree.
- `EXAMPLE_HASHES` regeneration; `GEOMETRY_HASH_VERSION` bump.
- Toolbar button; seventh radial slot; a Move chord.
- Editing #2771's spec in this fold (K4 is mirrored there by that PR).

Phase 2 **does** update [docs/u6-manipulator-triad.md](../u6-manipulator-triad.md)
`:30` ("No `Part.set_pose`") and `:506` when the method lands.

## What moves the matrix cell to `shipped`

This spec PR does **not**. U6 said assembly-only must not retitle
the cell ([docs/u6-manipulator-triad.md](../u6-manipulator-triad.md)
`:257-274`). Phase 2 may retitle
[docs/competitive-feature-matrix.md](../competitive-feature-matrix.md)
L213 from `Partial — …` to `shipped` when **all** of the following
are true on the merge tip:

1. A part document, Move (Ctrl+K or the face / tree row), nine-handle
   triad, Enter writes `part.set_pose` through `replace_spans`.
2. One Ctrl+Z restores the previous source byte for byte; redo
   restores the write. Esc writes nothing.
3. The rebuilt OCC body (and the SDF picture) is at the written
   pose. Face identifiers equal the unposed run.
4. `part.geometry_hash` of the posed body equals the unposed twin
   (`==`). `EXAMPLE_HASHES` and `GEOMETRY_HASH_VERSION` did not
   move. `tests/test_geometry_hash_v1_pins.py` is green.
5. An assembly component Move still works (#2635). Instance
   transform and part pose compose. Mates are not rewritten.
6. The tests in the table above pass on that tip (plain + the
   named `occ` file + the offscreen `tests/test_ui_triad.py`),
   including items 10–13 (insert above export, units import,
   sitting-sketch / rollback refusals, no per-frame recompile).

Then the cell is `shipped` (cite #2635 and the phase-2 PR), the
must-have point is counted, and gap-summary item 6
([docs/competitive-feature-matrix.md](../competitive-feature-matrix.md)
L279, still "No 3-axis triad" on this main) is updated in the same
phase-2 fold. Scoring stays binary: Partial until that fold.

## Row closes when (phase-2 acceptance)

Each line is a user-visible behaviour and the test that proves it.

1. **`Part.set_pose` exists and is not a feature.** One rigid
   placement, replace-on-second-call, Quantity units, not in
   `_features`. Test: `tests/test_part_set_pose.py`.
2. **The rebuilt body moves.** Evaluate after `set_pose(12*mm,0,0)`:
   centroid.x increased by 0.012 m ± 1e-9. Test:
   `tests/test_part_set_pose_occ.py`.
3. **Unposed hash unchanged.** Posed twin `geometry_hash ==`
   unposed. Test: `tests/test_part_set_pose.py` and
   `tests/test_geometry_hash.py::test_part_pose_is_not_geometry`.
4. **No hash-table move.** `EXAMPLE_HASHES` and
   `GEOMETRY_HASH_VERSION` stay. Test:
   `tests/test_geometry_hash_v1_pins.py`.
5. **Move is offered on a part solid.** Context-menu and Ctrl+K.
   Test: `tests/test_triad_command.py`, `tests/test_ui_triad.py`.
6. **Enter writes `set_pose` through `replace_spans`.** Round-trip
   of the example above. Test: `tests/test_triad_body_commit.py`,
   `tests/test_ui_triad.py`.
7. **One undo, one redo.** Ctrl+Z after commit (Auto on) re-runs
   to identity. Ctrl+Z while the triad is up cancels like Esc.
   Test: `tests/test_ui_triad.py`.
8. **Instance Move still ships.** Test: existing
   `tests/test_triad_commit.py` / `tests/test_ui_triad.py` assembly
   cases.
9. **Mates unchanged.** Body commit does not edit mate calls.
   Test: `tests/test_triad_body_commit.py`.
10. **Insert is above a trailing export.** A file that ends in
    `part.export_step(...)` gets `set_pose` on the line above it.
    Test: `tests/test_triad_body_commit.py`.
11. **Missing `mm` / `degree` is imported in the same undo step.**
    Test: `tests/test_triad_body_commit.py`, `tests/test_ui_triad.py`.
12. **Sitting sketch and rollback refuse.** Pinned sentences.
    Test: `tests/test_ui_triad.py`, `tests/test_triad_command.py`.
13. **Drag preview does not recompile.** Pending pose is a uniform
    or texture-row upload. GPU acceptance line.

## Implementation plan (phase 2)

The order is **Kernel, then GPU and OCC, then UI**. Not "same
fold or a stacked PR".

1. **Kernel** lands `Part.set_pose`, the snapshot field, posed
   evaluate (OCC applies `_pose` after `_encode_g1_on_tangent_edges`
   at `step.py:913`; millimetres), the posed `brep_cache` with
   identity-omitted `|pose=` after `|ghv=`, `pose_frame`, and the
   hash-invariance tests. Pose is not in the name (`Part.name` at
   `kenforma/part/__init__.py:791`) and not in the digest
   (`_feature_digest` at `kenforma/geometry/hashing.py:391-415`
   reads `kind`, `name`, `params`, `suppressed`;
   `part_geometry_hash` at `:567-600` walks `_features` and
   faces). `GEOMETRY_HASH_VERSION` stays 1 (`hashing.py:129`).
   `EXAMPLE_HASHES` stays
   (`tests/test_geometry_hash_v1_pins.py:76-80`). Phase 2 also
   updates [docs/u6-manipulator-triad.md](../u6-manipulator-triad.md)
   `:30` and `:506` when the method lands.
2. **GPU and OCC** land next. GPU composes `T_part_pose` into
   `compile` / `compile_assembly` and ships the drag-preview
   uniform / texture-row path (no per-frame recompile). OCC
   review is on the `FeatureEvaluator` hunk only. Until GPU
   compose is on main, the viewport cannot follow the triad.
3. **UI** rebases the triad switch and `commit_body_move` on that
   API **after** GPU compose is on main. The UI PR keeps
   `PART_REFUSAL` (`triad_commit.py:23-26`) until then. Deleting
   it earlier would drag a triad the picture does not follow.

Lead merges. The matrix cell moves only in the fold that has
items 1–13 green.

## Decision 5 — user-facing strings, asserted verbatim

Every new user-visible string is a literal `==` pin, not a
substring. Tests compare the sentence, not an imported constant
alone (`docs/sc-u5-suppress.md` Decision 5; `kenforma/ui/mate_chrome.py:69`).

| Constant (phase 2) | Exact sentence | When |
|---|---|---|
| (already on main) `PART_REFUSAL` `triad_commit.py:23-26` | `Move works on assembly components. Moving a part body isn't supported yet. Nothing was moved.` | Stays until GPU compose is on main. Then deleted. |
| (already on main) `MOVE_START` `:30-32` | `Move. Drag a handle or type a number. Enter commits. Esc cancels.` | Body session start. |
| (already on main) `MOVE_CANCELLED` `:34` | `Move cancelled.` | Esc, and Ctrl+Z while the triad is up. |
| `NO_PART_ASSIGN` | `No Part() assignment to place set_pose after. Nothing was moved.` | No top-level `Part()` assign. |
| `BODY_MOVED` | `Moved.` | Enter on a body session that wrote. |
| `SKETCH_SITTING_REFUSAL` | `Exit Sketch first, then choose Move. Nothing was moved.` | Ctrl+K `move` while a sketch is sitting. |
| `ROLLBACK_REFUSAL` | `Clear the rollback bar first, then choose Move. Nothing was moved.` | Ctrl+K `move` while the rollback bar is down. |
| `NESTED_PLACEMENT` | `Placement of {name} is inside {a function\|a class\|an if block\|a for loop\|a while loop\|a with block\|a try block\|a match block} on line {n}. Nothing was moved.` | A `set_pose` (or other collected placement) of that part sits inside any compound statement. Nothing is written. |

U6 expression / two-assign refusals stay the U6 sentences
(`triad_commit.py:268-308`). Nested placement widens
`_nested_placement` (`:293-307`) from `FunctionDef` /
`AsyncFunctionDef` / `ClassDef` to every compound statement
above. Span mismatch stays
`The code at that span changed. Nothing was written.`
(`editor.py:343`).

## Fold r1 (UI 5333676355)

UI review of #2772 at `4a39f305`. API (`Part.set_pose` after
build, not a feature), hash policy, and `replace_spans` undo are
accepted as written. Kernel review 5862967179 at `1880cfb8`
verified those hash claims on main and folded the six blockers
below.

| Item | Resolution | Where |
|---|---|---|
| B1. Insert can land after an export | Insert after the last modelling call, before the first read/export. Trailing `export_step` / `show` / `print` is not an insert point. Test: file ending in export gets `set_pose` above it. | Source-writing; test list `test_triad_body_commit.py`; acceptance 10 |
| B2. Units import missing | Add missing `mm` / `degree` to the existing `from kenforma.units import ...` (or insert that line) as a **second span in the same** `replace_spans`. U6 `_commit_set_pose` (`triad_commit.py:405-441`) does not do this today. One Ctrl+Z removes both. | Source-writing; acceptance 11 |
| B3. Merge order and drag preview | Order is Kernel, then GPU and OCC, then UI. `PART_REFUSAL` stays until GPU composes `T_part_pose`. Preview is a uniform or texture-row upload of `inv(T_pending)` at drag rate, same as the instance path (`transform_texture.py`, `_upload_transform_texture` `viewport.py:4543`). No shader recompile per frame. | Implementation plan; Composition / SDF; GPU files; acceptance 13 |
| B4. Sketch sitting / rollback bar | Move absent from canvas, `FACE_IN_PART`, and part-tree while a sketch sits or the bar is down. Ctrl+K refuses with the pinned sentences. Pose is not applied to a rolled-back body. | Sitting sketch and rollback bar; `test_ui_triad.py`; `test_triad_command.py` |
| S1. Decision 5 pins | Every new sentence is an `==` pin, including `NO_PART_ASSIGN`, the two refusals, `Moved.`, and `Move cancelled.` | Decision 5 table |
| S2. Re-anchor + composed rotation | After `(12 mm, 0, 0)` and a re-run, next origin is `(12, 0, 0)` mm. Prior `rx = 30°` then 15° about Z goes through `_apply_pending` (`:444`) and `_euler_deg` (`:471`), including the `\|ry\| ≈ 90°` branch (`:476-480`). | Switch table Origin; `test_ui_triad.py`; `test_triad_body_commit.py` |
| S3. Undo re-runs; Ctrl+Z while triad is up | Auto-on Ctrl+Z after commit re-runs to identity origin `(0,0,0)`. Ctrl+Z while the triad is up cancels like Esc and never pops the previous source edit. Pin `Move cancelled.` | Undo items 7–8 |
| S4. Several `set_pose` calls | Match U6 `:416-426`: one span per statement, file ends with exactly one pose line. Not "rewrite the last and leave earlier ones". | Source-writing Edit or insert |
| S5. Feature-tree row | Present in a part document; absent in an assembly, a drawing, and while a sketch is sitting (and while the bar is down). | `feature_tree.py` files row; `tests/test_ui_feature_tree.py` |
| N1. Empty part canvas | Offer `KEY_MOVE_TRIAD` on empty part canvas, same as empty-selection palette Move. | Switch table Context menu; `test_triad_command.py` |
| N2. Instance-Move hint | Optional. Out of this fold. | Switch table Assembly + part face |

Hash claims Kernel re-read on main `338572d0` and kept:

- Pose is not in the name: `Part.name` is the constructor
  identifier at `kenforma/part/__init__.py:791`. Face ids stay
  pre-placement.
- Pose is not in the digest: `_feature_digest`
  (`kenforma/geometry/hashing.py:391-415`) hashes `kind`, `name`,
  `params`, `suppressed`. `_hash_components` (`:512`) walks
  `_features` and faces. `_pose` is none of those.
- `GEOMETRY_HASH_VERSION` stays 1 (`hashing.py:129`).
- No `EXAMPLE_HASHES` row moves
  (`tests/test_geometry_hash_v1_pins.py:76-80`: bracket, wing,
  length 67, `_sweep() == EXAMPLE_HASHES`).

## Fold r1 (Kernel 5862967179)

Kernel review of #2772 at `1880cfb8`. Verdict was REQUEST CHANGES
(spec text only). The core design stays: `set_pose` is a method,
not a `FeatureNode`; the pose is applied after build; it is not
in the name, `_feature_digest` or `part_geometry_hash`;
`GEOMETRY_HASH_VERSION` stays 1; `EXAMPLE_HASHES` are untouched.
Lead 2 calls below are Lead 2 ruling 2026-09-27 (accepted).

| Item | Resolution | Where |
|---|---|---|
| K1. Cached solid is posed; `\|pose=` after `\|ghv=` | Replace the L108-112 evaluate paragraph, the `brep_cache` hash-policy paragraph, and the `brep_cache.py` files row. `evaluate` applies `_pose` last (mm, skip identity). `install()` wraps all of `evaluate`; `clash._placed_solid` memoises it. Cached solid **is posed**. Key appends `\|pose=` + `_pose_reuse_token` (`repr(round(x, 12))` SI) after `\|ghv=` so `_step_digests_in_key` is unchanged. Suffix omitted on identity. Pose is never applied in the cache wrapper. Tests in `test_part_set_pose_occ.py`. | Applied after build; Hash policy `brep_cache`; Kernel `brep_cache.py` row; test list |
| K2. Named-face predictions vs posed B-rep | Predictions stay unposed. One helper `pose_frame` maps point by `T_pose` and normal/axis by `R_pose`. Callers: `_bind_active_faces`, `PartInstance.face()` / `axis()`, the assembly-view `_index_faces`, the #2771 resolve (not `autodim/_catalog`; see D1). Explicit `normal=` / `point=` are not mapped; canonical faces read posed `bbox_si`. L474-476 rewritten: residuals see posed `FaceRef` locals; solver still multiplies by `T_instance` only. | Applied after build; Mates; Kernel + OCC tables; test list |
| K3. One application per consumer | `PartInstance.transform` never includes `T_part_pose`. B-rep consumers apply `T_instance` only. Non-B-rep consumers compose `T_instance @ T_part_pose` once (identity skip on `_instance_line`). Instance Move pivot stays at the instance origin. | Composition; Kernel clash / dof / measure / `step_tessellate` rows; test list |
| K4. In-context host frame | `ContextHandle` resolves in the host's **posed** part frame via `pose_frame`. Host `set_pose` moves the child's hash and misses `brep_reuse_key`; host hash stays pose-blind. Child's copied placement is `host.transform` only, so the world frame is applied exactly once. Mirror in #2771. Test in `test_insert_context.py`. | Composition; test list |
| K5. Written text, `-0.0`, identity, nested | `format_magnitude` (4 decimals), `"-0.0"` → `"0.0"`, always six arguments, keep the zero call at identity, refuse compound-statement placements with the pinned sentence, collect only `set_pose` on a `Part`. Move-then-reverse is 1e-4, not byte-exact. | Edit or insert; Decision 5 `NESTED_PLACEMENT`; `test_triad_body_commit.py` |
| K6. Validation sentences | Four pinned `==` messages (non-Quantity, non-length Quantity, shared `_to_radians`, non-finite). Check before `_pose` is touched. SI metres; no `Part.set_transform`; later matrix form would refuse `‖RᵀR − I‖∞ > 1e-9` or `det R ≤ 0`. | Units; `test_part_set_pose.py` |
| N1. `GeometryHashError` line | `:105-109` is the module docstring; the class is at `:138`. | Why a method #4; hashing.py files row |
| N2. Rotation order | Write `R = Rx·Ry·Rz` (column vectors: Z first, then Y, then X, about fixed axes). | API shape docstring |
| N3. Rotated `bbox_si` | Loose 8-corner AABB; canonical `face('+Z')` reads it via `_bounding_face_point`. | Applied after build; `bbox_si` files row |
| N4. autodim compound cache | `_catalog.py:296-302` caches on `part._registry._cached_compound`. Snapshot semantics; fine because `set_pose` runs before any catalog. | Relevance / drawings; OCC `_catalog.py` row |
| N5. U6 doc when the method lands | Phase 2 updates `docs/u6-manipulator-triad.md:30` and `:506`. | Implementation plan step 1; phase-2 files note |
| L2-a. Part-document drawings | Lead 2 ruling 2026-09-27: project the **unposed** body ("a pose is not geometry"). STEP, STL, clash, viewport, and assembly drawings stay posed. Mass properties are part-local (Lead ruling). Drawing relevance digest does not need the pose. | Relevance / drawings; OCC `drawing/view/assembly.py` row |
| L2-b. In-context host frame | Lead 2 ruling 2026-09-27: use the host's **posed** frame (K4). | Composition |
| D1. L2-a mechanism (Kernel 5863061778) | `FeatureEvaluator(part, *, posed=True)`; `posed=False` skips `_pose` and omits `\|pose=`. Part drawings (`_hidden_line:308`, `section:672`, `detail:208`, `_catalog:300`) use it, unmapped. `assembly.py:282` `_index_faces` maps through `pose_frame`. Lead 2 ruling 2026-09-27. | Applied after build; K2 callers; Relevance / drawings; OCC drawing rows; test list |
| D2. `step_tessellate` (Kernel 5863061778) | Imported-body meshes are unposed; the overlay composes `T_instance @ T_part_pose` once (moved from the `T_instance`-only list to the compose-once list). Lead 2 ruling 2026-09-27. | Composition; Kernel `step_tessellate.py` row; test list |
| L2-c. Identity after move-back | Lead 2 ruling 2026-09-27: keep the zero six-argument line. The triad writes `format_magnitude` (4 decimals); #2771's copied child placement uses `repr`. Different writers, on purpose. | Edit or insert |

## Out of scope for this spec commit

Product code, tests, the matrix cell, `STATUS.md`, `ROADMAP.md`,
skills, and examples. Spec only.
