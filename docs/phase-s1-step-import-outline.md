# Phase S1 — STEP import: an outline

**Status:** First slice shipped (#637). View-only tessellation and
drawings HLR identity shipped after that (#653). Round-trip suite
ships (#660): export then import the STEP Round 1 eight; geometry / hash /
naming held within STEP/OCC tolerances; S1 names and file-digest
hashes do not launder the native tree. Native-op slices: a
fillet, chamfer, cut, shell, draft, cut_revolve, or cut_sweep of a named
imported face; remnant ``Imported.*`` names survive by surface
identity (a re-sort of the edited solid would rename them). A
draft matches the predicted tilted plane, or the predicted cone
when an imported cylinder is drafted along its axis. An extruded-ellipse
lateral (vane / impeller) matches the infinite extrusion, not
the remnant area; an extruded-circle lateral (right circular
``SurfaceOfExtrusion``) matches the infinite cylinder; a
revolved-ellipse lateral (dished head)
matches the infinite revolution (centre may rotate around the
axis, not slide along it); a revolved-circle lateral (sphere /
torus leftover ``SurfaceOfRevolution``) matches the infinite
sphere or torus; a revolved-line lateral (cylinder / cone
leftover ``SurfaceOfRevolution``) matches the infinite
cylinder or cone; non-analytic ``other`` remnants (STEP
BSpline) compare sampled untrimmed-surface points. D7 PMI on the file
(dimensions / tolerances / plus-minus / presentation) and
named-face XCAF colour are consumed onto those S1 names when
the CAF wrappers exist. When ColorTool already holds a
per-face colour, export→import reconstructs ``NamedFace.color``
(re-export writes the same ``COLOUR_RGB``). When
``XCAFDoc_GeomTolerance.Get`` exists and CAF still holds the
labels, export→import reconstructs ``Part.tolerances`` on
those S1 names (characteristic + value; diametral / modifier /
datum letters when those getters exist). When
``XCAFDoc_Datum.Get`` exists and CAF still holds the labels,
export→import reconstructs ``Part.datums`` on those S1 names.
``ClassNotWrappedError`` skips; it does not refuse
``import_step``. Geometry-only STEP still no-ops.

Written by seat 2 (B-rep / OpenCASCADE) on the lead's request, for
Andrew. Both open questions are answered (§4): view-only; reference-only
narrowed to the ops this slice does not name.

**Scope:** bringing a foreign B-rep into a kenforma part — what it can be, what
it cannot be, and what each existing subsystem needs from it.

---

## 1. The design question

Kenforma is text-driven and git-native: a part *is* its feature tree, and every
face name, geometry hash and drawing anchor derives from that tree. **An
imported B-rep has no tree.** It is a finished solid whose construction history
the STEP file does not carry.

So an import cannot be a feature in the ordinary sense. It is a **foreign body**:
a feature node whose parameters are a *reference* rather than a construction, and
whose geometry is read rather than built.

```python
part.import_step('vendor/gearbox_housing.step', name='Housing')
```

The node's params are the path, a `sha256:` content hash of the file — the
same digest shape `collab/_remote.py::source_file_hash` already writes for
`RemotePart` pins — and optional `s1_naming`. `import_step(..., s1_naming=None)`
is v1. Documents re-run the call on open, so the default must not stamp v2
(Kernel 5897807584). New-import writers (`kenforma.ui.import_emit`) emit
`s1_naming=2` (`S1_NAMING_CURRENT`) in the generated source.
`feature_geometry_hash` folds the content hash and skips `s1_naming`, so the
part hash moves when the imported file changes, not when the naming version
is stamped. Face identifiers (`Imported.plane_0`, …) are still in the part
hash. No new hashing machinery is needed.

Geometry comes from `STEPControl_Reader`. Note the recorded gotcha: STEP files
are routinely multi-root, so the reader must iterate `TransferRoot`/`Shape` and
combine into a compound rather than taking root one.

## 2. Names, and the ordering rule

Imported faces must enter the named-face registry or nothing downstream —
dimensions, drawings, GD&T datums — can reference them. The rule has to be
stated, not inferred, exactly as `docs/face-binding-status.md` §4a states the
`.lateral_N` rule.

**Rule: faces are named by surface kind and sorted by a versioned geometric
key, never by traversal order.**

```
Housing.plane_0 … plane_{n-1},  Housing.cylinder_0 … ,  Housing.cone_0 … 
```

The import node carries `s1_naming`. **Unstamped files, and
`import_step` with `s1_naming` omitted, are v1** and keep the
old exact `(area, centroid_x, centroid_y, centroid_z)` sort — the same
`Imported.*` refs as main. **New-import writers emit `s1_naming=2`.**
Unknown versions raise. The version is not in the part hash
(`GEOMETRY_HASH_VERSION` stays 1; no pin move). A v1 file is not
silently restamped on load or round-trip.

**v2 sort** (within each kind): single-linkage cluster ranks, then
those ranks, then the exact measured floats — no explorer index, no
`min(members)` tie-break. Only bit-identical faces still tie.

1. Area rank, band rel `1e-6`. Same-file OCC reader noise on the NIST
   fixtures is last-bit (~1e-15–1e-12 relative). A Kenforma hop's pairing
   budget is already rel `1e-6` / `1e-3` mm; the naming band is sized to
   that hop residual, not to same-file ULPs. `1e-9` (OCC note) would sit
   under hop residuals that pairing still accepts.
2. Per-axis centroid ranks, band `1e-6 ×` the imported shape's bbox
   diagonal (about `1e-3` mm on a 1 m part — the hop centroid budget).
   Each axis is ranked independently so the order is a total order.
   `_cmp_xyz`'s "within tol = equal" is not transitive
   (`A=(0,0), B=(0.6t,−5), C=(1.2t,−10)` cycles) and is not used.
3. Cluster-ranked tie-break: oriented plane normal or largest-component
   sense-canonical axis, bbox min corner, and a convex/concave sign for
   coaxial cylinders / pin-hole pairs. Components are ranked, not compared
   as exact floats. A ~45° axis has two near-equal magnitudes; those sit
   in one peak cluster and X-then-Y-then-Z breaks the tie so a last-bit
   swap cannot negate the vector.
4. Exact measured floats `(area, cx, cy, cz, nx, ny, nz, xmin, ymin,
   zmin, convex)` so two faces that share every rank do not fall back
   to explorer order. Only bit-identical faces still tie.

**Single-linkage band edge.** Adjacent values within the band join, so a
chain `A~B~C` is one cluster even when `A` is not close to `C`. Just inside
the band merges; just outside splits.

- **Why not `TopExp_Explorer` order.** It is deterministic for one file and one
  OCC build, and it is not a contract: an OCC upgrade or a re-export by the
  sending CAD system can reorder entities without changing the geometry. Names
  that move under an OCC upgrade would be the worst possible failure — silent,
  and only visible on a drawing. v2 drops every input-order fallback. Axis
  clusters span every face of a kind, so any face can bridge a chain
  between two others — the same single-linkage band-edge residual.
- **Why cluster, not round, not exact floats.** Re-reading identical bytes is
  bit-identical, but a Kenforma re-export moves last-bit area/centroid enough
  to swap two near-equal faces under an exact compare. Rounding flips the same
  pair across a quantum boundary. Cluster ranks stay put.
- **Why kind-prefixed.** Adding a cylinder then does not renumber the planes.
  A single flat index would shift every name after the insertion point.
- **20×10×5 slab.** Opposite faces *share* an area cluster (three area
  pairs). They stay distinct by centroid and opposite normals, not because
  the area clusters themselves are distinct.

**When the file changes.** The content hash no longer matches, and face names may
legitimately move. Recommendation: **build, and warn loudly**, naming the old and
new digest — a hard refusal blocks a legitimate vendor update, and the drawing
layer already has revision pinning to catch staleness on its own terms. A stored
name → geometry-key map that survives small edits is the obvious later upgrade,
and should not be attempted in S1.

## 3. What each subsystem needs

**Renderer.** `ui/gl/viewport.py` is a sphere tracer and nothing else; there is
no triangle path. Three options: a mesh-derived SDF, a bounding-box proxy, or
B-rep view-only.

**There is no tessellation in the tree.** `export/` holds `step.py` and nothing
else; `stl` is listed under *"Planned (Round 2)"* in `export/__init__.py` and was
never written. So both real options start from the same missing piece —
`BRepMesh_IncrementalMesh` plus triangle extraction, which is a standard OCC call
and small, but is work that does not exist yet rather than work to be reused.
Only the bounding proxy avoids it, and the proxy is the option worth avoiding.

**Recommendation: view-only first** — tessellate the imported body, draw it, and
leave the ray-marcher alone. A bounding proxy is actively misleading, drawing a
box where the part is; a mesh SDF needs reliable inside/outside from imported
geometry that may have gaps, which is a research problem rather than a sprint.
Adding a triangle path to the viewport is the real cost here and is the largest
single item in the phase.

**Booleans.** OCC cuts a native solid against an imported one without complaint.
The hard part is not the boolean, it is that a cut splits imported faces and the
geometric sort then renumbers them. **S1 native-op slices:** a fillet, chamfer,
cut, shell, draft, cut_revolve, or cut_sweep of a named imported face is allowed. Remnant names survive by
*surface identity* (kind + plane equation / cylinder axis /
extruded-ellipse pull / extruded-circle cylinder /
revolved-ellipse axis / revolved-circle sphere-or-torus /
revolved-line cylinder-or-cone, or a sampled
untrimmed surface for ``other``), not by re-running
the area/centroid sort on the edited solid. A draft replaces the plane
equation, or a cylinder's with the predicted cone when pull is
parallel to the axis; remnant naming still uses surface identity of
that prediction. Split remnants of one imported surface keep the original name
(D1: one name may own several OCC faces). New fillet rails, chamfer bands,
cut walls, revolving-cut walls, swept-cut walls, and shell inners are a different surface and stay unclaimed. A
shell opening is marked ``REMOVED``. Decision 9 boolean-build is unchanged (warn-and-write; the
evaluator still compounds the import onto the native accumulator and does
not fuse).

**Classification and the export gate.** A STEP file's header carries no
kenforma Classification. **The importing `.kenforma` file's header governs**, and
an import can never lower it. `export/step.py` already reads
`Part.classification` and refuses ITAR/CLASSIFIED without `allow_itar`, so the
gate needs no new logic — but it needs a test that re-export **does not launder**:
geometry that entered an ITAR part must leave under the ITAR gate, whatever the
source file was marked. The C1 controlled-location rule should also extend to the
referenced STEP file itself, which is a second copy of the geometry on disk.

**Units.** A STEP file declares its own unit in its header and the reader honours
it, so an inch-authored file must not be assumed to be mm. The strict-units rule
(`docs/decisions.md`, 2026-05-14) governs the *authoring API*: `import_step`
takes a path, which is not a dimensional argument, but any placement transform
alongside it takes explicit `Quantity` values like every other kenforma method.

**Drawings.** HLR runs on any `TopoDS_Shape`, so views come free. Binding is the
interesting half, and it gets *easier*: `expected_attrs` predicts from a feature
tree, and an imported face has none — but it does not need one, because the
"prediction" for an imported face is the face's own measured attributes. Predicted
and actual come from the same source, so the match is an identity rather than a
scored guess. **This must be counted separately in the audit.** Folding identity
matches into the binding percentage would inflate a number the project has spent
nine rounds measuring honestly.

## 4. Questions for Andrew — both answered, 2026-09-07

1. **Renderer: mesh SDF, or B-rep view-only first?** → **View-only**, as
   recommended. It is honest about what it is showing and does not stake the
   phase on getting a signed distance field out of possibly-imperfect imported
   geometry.
2. **Reference-only, or editable by native cuts?** → **Reference-only**, as
   recommended, then **narrowed**: a fillet, chamfer, cut, shell, draft,
   cut_revolve, or cut_sweep of a named imported face is allowed. Editing is not
   hard in OCC; it is hard in *naming*. Those slices ship the survival
   rule (surface identity, not a re-sort; a draft matches the predicted
  tilted plane; an extruded-ellipse lateral matches the infinite
  extrusion; an extruded-circle lateral matches the infinite
  cylinder; a revolved-ellipse lateral matches the infinite
  revolution; a revolved-circle lateral matches the infinite
  sphere or torus; a revolved-line lateral matches the infinite
  cylinder or cone).

Both originally deferred the same thing — what a name means once imported
geometry is modified. Fillet, chamfer, cut, cut_revolve, cut_sweep, and shell answer
it for shrink-the-face / open-the-face; draft answers it for a replaced
plane equation; extruded-ellipse / extruded-circle /
revolved-ellipse / revolved-circle / revolved-line / ``other`` remnants keep the imported name
after a fillet shrinks the face.

## 5. Size

Reference-only, view-only, on the recommendations above:

| | |
|---|---:|
| Reader, foreign-body node, content hash | 2–3 days |
| The naming rule, registry entry, stability tests | 2–3 days |
| Classification, units, export-gate tests | 1 day |
| Drawings: HLR, the identity binding path, audit separation | 1–2 days |
| Viewport: tessellation + triangle path | 4–6 days |
| **Total** | **~2.2 to 3 weeks** |

Excluding the viewport (leaving imported bodies out of the 3D view for now)
takes it to **~1.2 to 1.8 weeks**, and that exclusion now looks more attractive
than it did before checking: it is the only option that needs no tessellator. Native booleans against an imported body are
not in either figure; they are a follow-on phase whose cost is dominated by
deciding what happens to a name when a cut splits the face under it.
