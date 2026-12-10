# Format-spec v0.1 — starter STEP / `.kenforma` conformance

**Status:** starter slice (Wave 218 OCC leftover, Decision 4′ 0.1 IN).
**Code:** `kenforma/geometry/format_spec.py`
**Tests:** `tests/test_format_spec_v01.py`

This is an honest catalog of format identity **already on main**. It
does not invent features. Nested Offset-of-other is one depth-agnostic
peel loop in `occ_attrs` (trim before every wrap, summed offsets, no
apex slide on a nested cone). A new per-depth
`offset_<ordinal>_nested_offset_other_attrs` definition stays paused.
DualBrep / CADFS stay parked. Decision 9
(warn-and-write) is superseded: Union / Difference / Intersection
already ship (#1373 / #1375) and leftover identity recognizes them.

---

## What v0.1 pins

### `.kenforma` source

- Suffix is `.kenforma`. The file is Python that builds a `Part` or
  `Assembly`.
- Classification is the `# Classification:` header the runner already
  reads (`UNCONTROLLED` / `ITAR CONTROLLED` / `CLASSIFIED`). A missing
  marker is `UNCONTROLLED` — that default is shipped, not a new rule.
- Every dimensional value is an explicit pint `Quantity`. That rule
  is DESIGN.md §1; this spec does not restate it as a new gate.

### STEP exchange

- Payload is ISO 10303-21 (`ISO-10303-21`).
- Default scheme is AP214 (`StepScheme.AP214`).
- `pmi=True` writes AP242DIS. Geometry-only export stays AP214/AP203.
- Per-face labels use the shipped CAF attribute
  `kenforma/face_name` (`FACE_NAME_ATTRIBUTE`). A face with one
  name is byte-identical to that v0.1 string: alias if set, else
  the identifier. When two bound names share one `TopoDS_Face`,
  CAF `AddSubShape` reuses the label. Role names stay separate
  names on that face. `TDataStd_Name` holds the
  alias-or-identifier pieces, joined with `FACE_NAME_SEPARATOR`
  (`' | '`) after a unique lexicographic sort.
  `TDataStd_Comment` holds one `kenforma/face_name=<identifier>`
  piece per name and is the authoritative identifier list.
  `split_face_names` is the reader. A feature name that contains
  `' | '` refuses at STEP export.
- FILE_NAME carries part name, author, and organisation
  (`kenforma.toml`). Classification rides the `.kenforma` header,
  never the STEP file.

### Shipped feature kinds

These kinds already have STEP / `.kenforma` identity on main:

| Kind | Notes |
| --- | --- |
| `sketch` | Authoring identity; consumed by a later solid |
| `extrude` / `cut_extrude` | Including hole-role countersink |
| `revolve` / `sweep` | `hollow=True` is cut_revolve / cut_sweep |
| `pattern_linear` / `pattern_circular` | |
| `mirror` / `loft` / `shell` / `draft` | |
| `fillet` / `chamfer` | Refuse rather than skip |
| `import_step` | S1 foreign body; compound, never fuse |
| `import_iges` | Foreign IGES body; compound, never fuse. A well-formed lone type-128 imports as an open face. A type-128 the OCC transfer skipped, failed, or produced no shape for raises or warns `N B-spline surfaces could not be transferred by OCC 8.0.1.2` |
| `union` / `difference` / `intersection` | Real solids (#1373). Leftover identity (#1375) |

`smooth_union` stays in `UNBUILT_FEATURE_KINDS` and refuses.
`BOOLEAN_STEP_WARN_KINDS` is empty (Decision 9 revoked).

### Leftover-other remnant identity

An unclassified leftover wall (oblique circle extrusion or
tilted-circle revolution) stays `kind='other'` plus leftover
fields (`leftover`, pull / circle, optional `operation`).
Do **not** invent an analytic kind.

When `operation` is `union` / `difference` / `intersection`,
identity is the shipped `boolean_*_leftover_attrs` helpers
(Wave 209). This slice calls those helpers. It does not
redefine them (F811 — hotfix #1420).

Offset-0 is the authored leftover, not a rebuild (Wave 158
laptop `b0a1ff41` lost `Housing.plane_0`).

---

## What v0.1 refuses

- **Unshipped feature kinds.** `smooth_union`. Unknown kinds stay
  the evaluator's existing skip-with-warning, not a new catalog
  entry.
- **Per-depth Offset wraps.** Nested Offset-of-other is one
  depth-agnostic peel loop. A new
  `def offset_<ordinal>_nested_offset_other_attrs` is paused.
  The loop peels trim before every wrap, sums offsets, and does
  not apex-slide a nested cone. Any finite depth binds, including
  past the old 284-wrap cap. A cycle raises
  `NestedOffsetCycleError`. A walk past
  `_NESTED_OFFSET_DEPTH_LIMIT` (100_000) raises
  `NestedOffsetDepthError`. Neither path returns nothing.
- **DualBrep / CADFS.** Parked indefinitely. Comments may name
  them; a class, import, or call is a conformance fail.
- **Re-stubbing Decision 9.** Conformance recognizes real
  Union / Difference / Intersection. It does not put them back
  on warn-and-write.

Named leftover analytics (canal / pipe / loft / quadrics / dishes)
already exist on main and stay first-class. They are not this
starter's leftover pin.

---

## Checks

`kenforma.geometry.format_spec` is the machine surface:

- `format_spec_identity()` — versioned catalog
- `format_spec_leftover_attrs(basis)` — leftover-other + optional U/D/I
- `kenforma_source_conformance(source, path=)` — header / suffix
- `step_payload_conformance(payload)` — ISO-10303-21 magic
- `check_format_spec_source_pins()` — F811 uniqueness, per-depth Offset
  def (the peel loop is the one shipped path), parked DualBrep/CADFS, U/D/I dispatch, empty warn set

Run `tests/test_format_spec_v01.py`. The checks are pure Python;
OCC live-face classes stay on the leftover paths that already
shipped.
