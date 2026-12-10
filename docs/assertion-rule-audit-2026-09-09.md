# Assertion-on-message-text audit, 2026-09-09

Andrew's decision, 2026-09-09: tests assert on an error class or a
stable code, never on message text. This is the measurement QA's
charter asked for, plus the migrations done in the same pass.

## Method

Two patterns, grepped across `tests/`:

1. `pytest.raises(<Type>, match=...)` — 346 sites.
2. `assert <substring> in str(<exc>)` / `str(<exc>.value)` after a
   `pytest.raises` block — 110 sites.

For pattern 1, `<Type>` was checked against Python's builtin
exception names. A **bare builtin** (`ValueError`, `RuntimeError`,
...) has no class to distinguish cases without the message —
flagged **needs a new class**. A **custom kenforma exception**
(`FeatureBuildError`, `UnboundFaceError`, ...) already carries the
distinguishing signal the rule wants — flagged **mechanical**: the
fix is dropping `match=`, no new class needed. Pattern 2's 110 sites
are listed but not run through this same class check — determining
mechanical-vs-not for each needs reading the `pytest.raises` a few
lines above it, which this pass did only for the seats whose sites
were migrated (Q, kernel, OCC).

Owning seat is inferred from filename convention against
`docs/team-plan.md` §2's directory table (`test_ui_*` → seat 5,
`test_drawing_*`/`test_step_*` → seat 3/2, etc.) — a heuristic, not
a directory read, so a misclassified file is possible; check your
own seat's section below rather than trusting the bucket blindly.

## Totals by seat

| Seat | Files | `raises(...match=)` | `str(exc)` | Mechanical (class exists) | Needs a new class |
|---|---|---|---|---|---|
| Seat 3 (drawings and standards) | 29 | 127 | 26 | 30 | 97 |
| Seat 1 (geometry kernel) | 25 | 83 | 20 | 2 | 81 |
| Seat 6 (AI and collaboration) | 12 | 57 | 16 | 48 | 9 |
| Seat 4 (GPU and rendering) | 10 | 44 | 15 | 28 | 16 |
| Seat 2 (B-rep / OpenCASCADE) | 14 | 33 | 8 | 6 | 27 |
| Seat 5 (UI) | 2 | 1 | 16 | 0 | 1 |
| Q (QA / test engineer) | 2 | 1 | 9 | 0 | 1 |

## Migrated this pass

- **Q**: `tests/test_qt_guard.py:135` — `pytest.raises(RuntimeError,
  match='Qt exploded')` → `pytest.raises(RuntimeError)`. The message
  is a synthetic fixture value the test itself constructs to prove
  pass-through (a non-`ImportError` must not be swallowed as a
  skip); which class propagates is the whole assertion, not its text.
- **Q, not migrated — a scoping question, not a fix**:
  `tests/test_qt_guard.py` and `tests/test_latex_guard.py` carry 9
  more `assert <substring> in str(pytest.skip.Exception(...))`
  sites. `pytest.skip.Exception` is pytest's own single class for
  every skip reason, so there is no class to switch to — the skip
  *message* is the public contract these tests exist to pin (what a
  human reads in `-rs` output), not an implementation detail like a
  raised exception's wording. Left as-is pending Andrew/the lead's
  call on whether skip-reason text is in scope for this rule.
- **Seat 1 (kernel)**: `tests/test_geometry_hash.py:516,522` —
  `GeometryHashError`. Small enough for its own PR alongside this one.
- **Seat 2 (OCC)**: `tests/test_drawing_view_orthographic.py:354,369,377`,
  `tests/test_drawing_view_section_occ.py:147`,
  `tests/test_part_fillet_brep_occ.py:208,256` — `UnboundFaceError`,
  `UnknownEndpointError`, `SectionCutError`, `FeatureBuildError`.
  Same treatment, its own small PR.

**Not migrated this pass — the mechanical count is real but too large
for a small PR**: seat 4 (28 mechanical sites across 10 files), seat 6
(48 across 12), seat 3 (30 across 29). Each is listed in full below so
the owning seat can pick it up directly — same fix shape as the two
above, drop `match=` where the class already carries the signal.

## Seat 3 (drawings and standards)

**Mechanical (class already exists) — drop `match=`:**

- `tests/test_drawing_annotation_datum_symbol.py:375` — `AnchorUnresolved`
- `tests/test_drawing_annotation_datum_symbol.py:382` — `AnchorUnresolved`
- `tests/test_drawing_annotation_datum_symbol.py:507` — `AnchorUnresolved`
- `tests/test_drawing_annotation_gdt.py:349` — `AnchorUnresolved`
- `tests/test_drawing_annotation_gdt.py:465` — `AnchorUnresolved`
- `tests/test_drawing_annotation_gdt_anchor.py:336` — `UnboundFaceError`
- `tests/test_drawing_annotation_gdt_anchor.py:587` — `AnchorUnresolved`
- `tests/test_drawing_annotation_gdt_anchor.py:654` — `AnchorUnresolved`
- `tests/test_drawing_annotation_gdt_anchor.py:722` — `AnchorUnresolved`
- `tests/test_drawing_backend_pdf.py:305` — `AnnotationUnsupported`
- `tests/test_drawing_bracket_gdt.py:212` — `AnchorUnresolved`
- `tests/test_drawing_dxf_release_gate.py:265` — `ReleaseRefused`
- `tests/test_drawing_layout_auto.py:155` — `LayoutError`
- `tests/test_drawing_layout_auto.py:517` — `LayoutError`
- `tests/test_drawing_layout_auto.py:528` — `LayoutError`
- `tests/test_drawing_layout_auto.py:534` — `LayoutError`
- `tests/test_drawing_layout_auto.py:548` — `LayoutError`
- `tests/test_drawing_loader.py:235` — `PartHashMismatchError`
- `tests/test_drawing_loader.py:246` — `PartHashMismatchError`
- `tests/test_drawing_loader.py:389` — `PartLoadError`
- `tests/test_drawing_loader.py:396` — `PartLoadError`
- `tests/test_drawing_surface_finish.py:273` — `AnchorUnresolved`
- `tests/test_drawing_suspended_release.py:186` — `ReleaseRefused`
- `tests/test_drawing_suspended_release.py:242` — `ReleaseRefused`
- `tests/test_drawing_weld.py:765` — `AnchorUnresolved`
- `tests/test_geometry_datum.py:234` — `FaceAlreadyDatumError`
- `tests/test_geometry_datum.py:248` — `DatumError`
- `tests/test_geometry_datum.py:420` — `DatumFaceConsumedError`
- `tests/test_geometry_datum.py:570` — `AnchorUnresolved`
- `tests/test_geometry_tolerance.py:177` — `ToleranceError`

**Needs a new class (bare builtin today) — not invented, reported:**

- `tests/test_drawing_annotation_b5.py:124` — `ValueError`, `with pytest.raises(ValueError, match='vertex'):`
- `tests/test_drawing_annotation_b5.py:128` — `ValueError`, `with pytest.raises(ValueError, match='from_'):`
- `tests/test_drawing_annotation_b5.py:132` — `ValueError`, `with pytest.raises(ValueError, match='to_'):`
- `tests/test_drawing_annotation_b5.py:136` — `ValueError`, `with pytest.raises(ValueError, match='precision must be >= 0'):`
- `tests/test_drawing_annotation_b5.py:272` — `ValueError`, `with pytest.raises(ValueError, match='origin'):`
- `tests/test_drawing_annotation_b5.py:276` — `ValueError`, `with pytest.raises(ValueError, match='feature'):`
- `tests/test_drawing_annotation_b5.py:280` — `ValueError`, `with pytest.raises(ValueError, match='axis must be'):`
- `tests/test_drawing_annotation_b5.py:390` — `ValueError`, `with pytest.raises(ValueError, match='level must be >= 0'):`
- `tests/test_drawing_annotation_b5.py:397` — `ValueError`, `with pytest.raises(ValueError, match='axis must be'):`
- `tests/test_drawing_annotation_datum_symbol.py:191` — `ValueError`, `with pytest.raises(ValueError, match='reserved'):`
- `tests/test_drawing_annotation_datum_symbol.py:214` — `ValueError`, `with pytest.raises(ValueError, match='one-based'):`
- `tests/test_drawing_annotation_datum_symbol.py:218` — `ValueError`, `with pytest.raises(ValueError, match='integer'):`
- `tests/test_drawing_annotation_datum_symbol.py:236` — `ValueError`, `with pytest.raises(ValueError, match='Omit it'):`
- `tests/test_drawing_annotation_datum_symbol.py:240` — `ValueError`, `with pytest.raises(ValueError, match='positive'):`
- `tests/test_drawing_annotation_dimension.py:86` — `ValueError`, `with pytest.raises(ValueError, match='from_ and to_'):`
- `tests/test_drawing_annotation_dimension.py:93` — `ValueError`, `with pytest.raises(ValueError, match='from_ and to_'):`
- `tests/test_drawing_annotation_dimension.py:101` — `ValueError`, `with pytest.raises(ValueError, match='precision'):`
- `tests/test_drawing_annotation_gdt.py:101` — `ValueError`, `with pytest.raises(ValueError, match='reserved'):`
- `tests/test_drawing_annotation_gdt.py:108` — `ValueError`, `with pytest.raises(ValueError, match='reserved'):`
- `tests/test_drawing_annotation_gdt.py:113` — `ValueError`, `with pytest.raises(ValueError, match='single letter'):`
- `tests/test_drawing_annotation_gdt.py:117` — `ValueError`, `with pytest.raises(ValueError, match='string'):`
- `tests/test_drawing_annotation_gdt.py:137` — `ValueError`, `with pytest.raises(ValueError, match='Modifier'):`
- `tests/test_drawing_annotation_gdt.py:171` — `ValueError`, `with pytest.raises(ValueError, match='positive'):`
- `tests/test_drawing_annotation_gdt.py:176` — `ValueError`, `with pytest.raises(ValueError, match='number'):`
- `tests/test_drawing_annotation_gdt.py:180` — `ValueError`, `with pytest.raises(ValueError, match='precision'):`
- `tests/test_drawing_annotation_gdt.py:196` — `ValueError`, `with pytest.raises(ValueError, match='form tolerance'):`
- `tests/test_drawing_annotation_gdt.py:215` — `ValueError`, `with pytest.raises(ValueError, match='at most 3'):`
- `tests/test_drawing_annotation_gdt.py:219` — `ValueError`, `with pytest.raises(ValueError, match='distinct'):`
- `tests/test_drawing_annotation_gdt.py:225` — `ValueError`, `with pytest.raises(ValueError, match='distinct'):`
- `tests/test_drawing_annotation_gdt.py:230` — `ValueError`, `with pytest.raises(ValueError, match='DatumReference'):`
- `tests/test_drawing_annotation_gdt.py:248` — `ValueError`, `with pytest.raises(ValueError, match='diametral'):`
- `tests/test_drawing_annotation_gdt.py:253` — `ValueError`, `with pytest.raises(ValueError, match='Characteristic'):`
- `tests/test_drawing_annotation_gdt.py:258` — `ValueError`, `with pytest.raises(ValueError, match='ToleranceZone'):`
- `tests/test_drawing_annotation_gdt.py:418` — `ValueError`, `with pytest.raises(ValueError, match='one characteristic'):`
- `tests/test_drawing_annotation_gdt.py:429` — `ValueError`, `with pytest.raises(ValueError, match='tighter'):`
- `tests/test_drawing_annotation_gdt.py:436` — `ValueError`, `with pytest.raises(ValueError, match='FeatureControlFrame'):`
- `tests/test_drawing_annotation_gdt_anchor.py:209` — `ValueError`, `with pytest.raises(ValueError, match='at least one'):`
- `tests/test_drawing_annotation_gdt_anchor.py:213` — `ValueError`, `with pytest.raises(ValueError, match='source'):`
- `tests/test_drawing_annotation_radial.py:105` — `ValueError`, `with pytest.raises(ValueError, match='requires a circle'):`
- `tests/test_drawing_annotation_radial.py:109` — `ValueError`, `with pytest.raises(ValueError, match='requires a circle'):`
- `tests/test_drawing_annotation_radial.py:113` — `ValueError`, `with pytest.raises(ValueError, match='precision must be >= 0'):`
- `tests/test_drawing_annotation_radial.py:117` — `ValueError`, `with pytest.raises(ValueError, match='precision must be >= 0'):`
- `tests/test_drawing_annotation_radial.py:123` — `ValueError`, `with pytest.raises(ValueError, match='count must be >= 1'):`
- `tests/test_drawing_annotation_radial.py:127` — `ValueError`, `with pytest.raises(ValueError, match='count must be >= 1'):`
- `tests/test_drawing_backend_dxf.py:345` — `ValueError`, `with pytest.raises(ValueError, match='concave'):`
- `tests/test_drawing_backend_latex.py:482` — `ValueError`, `with pytest.raises(ValueError, match='compile=True'):`
- `tests/test_drawing_backend_pdf.py:58` — `ValueError`, `with pytest.raises(ValueError, match='Unknown drawing backend'):`
- `tests/test_drawing_backend_pdf.py:90` — `ValueError`, `with pytest.raises(ValueError, match='Invalid hex color'):`
- `tests/test_drawing_backend_pdf.py:253` — `RuntimeError`, `with pytest.raises(RuntimeError, match='before begin_drawing'):`
- `tests/test_drawing_backend_svg.py:84` — `ValueError`, `with pytest.raises(ValueError, match='Unknown drawing backend'):`
- `tests/test_drawing_backend_svg.py:88` — `ValueError`, `with pytest.raises(ValueError, match='svg'):`
- `tests/test_drawing_backend_svg.py:495` — `ValueError`, `with pytest.raises(ValueError, match='Unknown drawing backend'):`
- `tests/test_drawing_document.py:127` — `TypeError`, `with pytest.raises(TypeError, match='View'):`
- `tests/test_drawing_document.py:129` — `TypeError`, `with pytest.raises(TypeError, match='View'):`
- `tests/test_drawing_document.py:131` — `TypeError`, `with pytest.raises(TypeError, match='View'):`
- `tests/test_drawing_document.py:156` — `TypeError`, `with pytest.raises(TypeError, match='Annotation'):`
- `tests/test_drawing_document.py:158` — `TypeError`, `with pytest.raises(TypeError, match='Annotation'):`
- `tests/test_drawing_document.py:192` — `TypeError`, `with pytest.raises(TypeError, match='PartRef'):`
- `tests/test_drawing_layout_auto.py:282` — `TypeError`, `with pytest.raises(TypeError, match='numeric'):`
- `tests/test_drawing_layout_auto.py:284` — `TypeError`, `with pytest.raises(TypeError, match='numeric'):`
- `tests/test_drawing_loader.py:109` — `FileNotFoundError`, `with pytest.raises(FileNotFoundError, match='not found'):`
- `tests/test_drawing_loader.py:447` — `ValueError`, `with pytest.raises(ValueError, match='Unknown drawing backend'):`
- `tests/test_drawing_radial_on_fillet.py:210` — `ValueError`, `with pytest.raises(ValueError, match='not parallel'):`
- `tests/test_drawing_revision.py:69` — `ValueError`, `with pytest.raises(ValueError, match='Y14.35'):`
- `tests/test_drawing_revision.py:143` — `ValueError`, `with pytest.raises(ValueError, match='description'):`
- `tests/test_drawing_revision.py:177` — `ValueError`, `with pytest.raises(ValueError, match='already recorded'):`
- `tests/test_drawing_revision.py:321` — `ValueError`, `with pytest.raises(ValueError, match='d.revisions'):`
- `tests/test_drawing_sheet.py:107` — `ValueError`, `with pytest.raises(ValueError, match='positive'):`
- `tests/test_drawing_sheet.py:109` — `ValueError`, `with pytest.raises(ValueError, match='positive'):`
- `tests/test_drawing_sheet.py:117` — `ValueError`, `with pytest.raises(ValueError, match='positive'):`
- `tests/test_drawing_sheet.py:121` — `ValueError`, `with pytest.raises(ValueError, match='third_angle|first_angle'):`
- `tests/test_drawing_sheet.py:227` — `ValueError`, `with pytest.raises(ValueError, match='positive'):`
- `tests/test_drawing_sheet.py:229` — `ValueError`, `with pytest.raises(ValueError, match='positive'):`
- `tests/test_drawing_sheet.py:233` — `ValueError`, `with pytest.raises(ValueError, match='positive'):`
- `tests/test_drawing_sheet.py:235` — `ValueError`, `with pytest.raises(ValueError, match='positive'):`
- `tests/test_drawing_sheet.py:237` — `ValueError`, `with pytest.raises(ValueError, match='positive'):`
- `tests/test_drawing_surface_finish.py:162` — `ValueError`, `with pytest.raises(ValueError, match='needs a kind'):`
- `tests/test_drawing_surface_finish.py:166` — `ValueError`, `with pytest.raises(ValueError, match='SurfaceKind'):`
- `tests/test_drawing_tolerance.py:61` — `ValueError`, `with pytest.raises(ValueError, match='plus must be'):`
- `tests/test_drawing_tolerance.py:67` — `ValueError`, `with pytest.raises(ValueError, match='magnitude'):`
- `tests/test_drawing_tolerance.py:101` — `ValueError`, `with pytest.raises(ValueError, match='magnitude'):`
- `tests/test_drawing_tolerance.py:135` — `ValueError`, `with pytest.raises(ValueError, match='exactly one'):`
- `tests/test_drawing_tolerance.py:139` — `ValueError`, `with pytest.raises(ValueError, match='exactly one'):`
- `tests/test_drawing_tolerance.py:143` — `ValueError`, `with pytest.raises(ValueError, match='magnitude'):`
- `tests/test_drawing_tolerance.py:147` — `ValueError`, `with pytest.raises(ValueError, match='magnitude'):`
- `tests/test_drawing_weld.py:163` — `ValueError`, `with pytest.raises(ValueError, match='WeldSide'):`
- `tests/test_drawing_weld.py:167` — `ValueError`, `with pytest.raises(ValueError, match='WeldType'):`
- `tests/test_drawing_weld.py:609` — `ValueError`, `with pytest.raises(ValueError, match='arrow side'):`
- `tests/test_geometry_datum.py:132` — `ValueError`, `with pytest.raises(ValueError, match='reserved'):`
- `tests/test_geometry_datum.py:137` — `ValueError`, `with pytest.raises(ValueError, match='single letter'):`
- `tests/test_geometry_datum.py:141` — `ValueError`, `with pytest.raises(ValueError, match='face_id'):`
- `tests/test_geometry_datum.py:145` — `ValueError`, `with pytest.raises(ValueError, match='kind'):`
- `tests/test_geometry_datum.py:238` — `ValueError`, `with pytest.raises(ValueError, match='reserved'):`
- `tests/test_geometry_tolerance.py:502` — `ValueError`, `with pytest.raises(ValueError, match='form tolerance'):`
- `tests/test_geometry_tolerance.py:508` — `ValueError`, `with pytest.raises(ValueError, match='diametral'):`
- `tests/test_geometry_tolerance.py:523` — `ValueError`, `with pytest.raises(ValueError, match='distinct'):`
- `tests/test_geometry_tolerance.py:561` — `ValueError`, `with pytest.raises(ValueError, match='face_id'):`

**`str(exc)` message-content assertions (class not checked this pass):**

- `tests/test_drawing_assembly_view.py:275` — `assert 'OrthographicView' in str(excinfo.value), (`
- `tests/test_drawing_assembly_view.py:282` — `assert 'sideways' in str(excinfo.value)`
- `tests/test_drawing_backend_latex.py:473` — `assert 'texlive' in str(exc.value)`
- `tests/test_drawing_backend_latex.py:545` — `assert 'Undefined control sequence' in str(exc.value)`
- `tests/test_drawing_bom.py:284` — `assert 'for_instance' in str(excinfo.value), (`
- `tests/test_drawing_bom.py:486` — `assert 'bill_of_materials' in str(excinfo.value)`
- `tests/test_drawing_dxf_release_gate.py:221` — `assert 'polygon approximation' in str(excinfo.value)`
- `tests/test_drawing_fastforward.py:140` — `assert 'sha256:stale' in str(exc.value)`
- `tests/test_drawing_gdt_pdf.py:395` — `assert RELEASE_BACKEND in str(exc.value)`
- `tests/test_drawing_gdt_pdf.py:396` — `assert backend_name in str(exc.value)`
- `tests/test_drawing_gdt_pdf.py:447` — `assert 'export' in str(exc.value)`
- `tests/test_drawing_radial_on_fillet.py:223` — `assert face_id in str(exc.value)`
- `tests/test_drawing_radial_on_fillet.py:224` — `assert 'front' in str(exc.value)`
- `tests/test_geometry_datum.py:229` — `assert 'Boss1.bottom' in str(exc.value)`
- `tests/test_geometry_datum.py:279` — `assert 'Declared: A' in str(exc.value)`
- `tests/test_geometry_datum.py:410` — `assert status.value in str(exc.value)`
- `tests/test_geometry_tolerance.py:368` — `assert status.value in str(exc.value)`
- `tests/test_geometry_tolerance.py:613` — `assert 'declares no geometric tolerance' in str(exc.value)`
- `tests/test_ui_dimension_drag.py:171` — `assert '114.3' in str(refusal)`
- `tests/test_ui_dimension_drag.py:172` — `assert 'hole span' in str(refusal)`
- `tests/test_ui_dimension_drag.py:178` — `assert 'WIDTH' in str(refusal) and 'HEIGHT' in str(refusal)`
- `tests/test_ui_dimension_drag.py:211` — `assert 'parse' in str(refusal)`
- `tests/test_ui_dimension_drag.py:216` — `assert 'width' in str(refusal)`
- `tests/test_ui_dimension_drag.py:235` — `assert 'inside a function' in str(refusal)`
- `tests/test_ui_dimension_drag.py:236` — `assert '6.0 * inch' in str(refusal)`
- `tests/test_ui_dimension_drag.py:332` — `assert 'computed' in str(refusal)`

## Seat 1 (geometry kernel)

**Mechanical (class already exists) — drop `match=`:**

- `tests/test_geometry_hash.py:516` — `GeometryHashError`
- `tests/test_geometry_hash.py:522` — `GeometryHashError`

**Needs a new class (bare builtin today) — not invented, reported:**

- `tests/test_assembly.py:159` — `ValueError`, `with pytest.raises(ValueError, match='4,4'):`
- `tests/test_assembly.py:212` — `ValueError`, `with pytest.raises(ValueError, match="Unknown face"):`
- `tests/test_assembly.py:223` — `ValueError`, `with pytest.raises(ValueError, match="Unknown axis"):`
- `tests/test_assembly.py:397` — `ValueError`, `with pytest.raises(ValueError, match="already exists"):`
- `tests/test_assembly.py:442` — `TypeError`, `with pytest.raises(TypeError, match='length Quantity'):`
- `tests/test_assembly.py:499` — `TypeError`, `with pytest.raises(TypeError, match='length Quantity'):`
- `tests/test_assembly_solve_backend.py:106` — `ValueError`, `with pytest.raises(ValueError, match='Unknown assembly solver backend'):`
- `tests/test_assembly_solve_backend.py:117` — `ValueError`, `with pytest.raises(ValueError, match='Unknown assembly solver backend'):`
- `tests/test_entry_plane_required.py:76` — `TypeError`, `with pytest.raises(TypeError, match='is required'):`
- `tests/test_entry_plane_required.py:103` — `TypeError`, `with pytest.raises(TypeError, match=r'Part\.thread_hole\(plane'):`
- `tests/test_entry_plane_required.py:168` — `ValueError`, `with pytest.raises(ValueError, match='no profile to sweep'):`
- `tests/test_entry_plane_required.py:175` — `ValueError`, `with pytest.raises(ValueError, match='no profile to sweep'):`
- `tests/test_entry_plane_required.py:204` — `ValueError`, `with pytest.raises(ValueError, match='no profile to sweep'):`
- `tests/test_flange.py:91` — `ValueError`, `with pytest.raises(ValueError, match='not in v1 table'):`
- `tests/test_flange.py:95` — `ValueError`, `with pytest.raises(ValueError, match='not in v1 Class'):`
- `tests/test_flange.py:99` — `ValueError`, `with pytest.raises(ValueError, match='RF'):`
- `tests/test_geometry_edge.py:127` — `RuntimeError`, `with pytest.raises(RuntimeError, match='no OCC edge'):`
- `tests/test_geometry_edge.py:132` — `RuntimeError`, `with pytest.raises(RuntimeError, match='no OCC edge'):`
- `tests/test_geometry_edge.py:137` — `RuntimeError`, `with pytest.raises(RuntimeError, match='no OCC edge'):`
- `tests/test_geometry_edge.py:142` — `RuntimeError`, `with pytest.raises(RuntimeError, match='no OCC edge'):`
- `tests/test_geometry_face.py:193` — `ValueError`, `with pytest.raises(ValueError, match='already exists'):`
- `tests/test_geometry_face.py:365` — `RuntimeError`, `with pytest.raises(RuntimeError, match='not attached to a FaceRegistry'):`
- `tests/test_oring.py:40` — `ValueError`, `with pytest.raises(ValueError, match='not in v1 table'):`
- `tests/test_oring.py:44` — `ValueError`, `with pytest.raises(ValueError, match='Cannot parse'):`
- `tests/test_oring.py:113` — `ValueError`, `with pytest.raises(ValueError, match='static_axial'):`
- `tests/test_oring.py:184` — `ValueError`, `with pytest.raises(ValueError, match='extend through the part axis'):`
- `tests/test_oring.py:193` — `NotImplementedError`, `with pytest.raises(NotImplementedError, match='only supports.*at the part axis'):`
- `tests/test_oring.py:283` — `ValueError`, `with pytest.raises(ValueError, match='through the shaft axis'):`
- `tests/test_oring.py:291` — `ValueError`, `with pytest.raises(ValueError, match="must be 'male' or 'female'"):`
- `tests/test_oring.py:299` — `ValueError`, `with pytest.raises(ValueError, match='requires seal_dia'):`
- `tests/test_oring.py:304` — `ValueError`, `with pytest.raises(ValueError, match='requires z_center'):`
- `tests/test_part.py:255` — `ValueError`, `with pytest.raises(ValueError, match='Duplicate sketch name'):`
- `tests/test_part.py:283` — `ValueError`, `with pytest.raises(ValueError, match='Duplicate sketch name'):`
- `tests/test_part.py:903` — `ValueError`, `with pytest.raises(ValueError, match="not found"):`
- `tests/test_part_fillet_chamfer.py:162` — `TypeError`, `with pytest.raises(TypeError, match='not a collection'):`
- `tests/test_part_fillet_chamfer.py:166` — `TypeError`, `with pytest.raises(TypeError, match='once per face'):`
- `tests/test_part_fillet_chamfer.py:170` — `TypeError`, `with pytest.raises(TypeError, match='requires a NamedFace'):`
- `tests/test_part_fillet_chamfer.py:178` — `TypeError`, `with pytest.raises(TypeError, match='length Quantity'):`
- `tests/test_part_fillet_chamfer.py:182` — `TypeError`, `with pytest.raises(TypeError, match='requires radius='):`
- `tests/test_part_fillet_chamfer.py:187` — `TypeError`, `with pytest.raises(TypeError, match='requires distance='):`
- `tests/test_part_fillet_chamfer.py:192` — `ValueError`, `with pytest.raises(ValueError, match='must be positive'):`
- `tests/test_part_metadata.py:99` — `TypeError`, `with pytest.raises(TypeError, match=field):`
- `tests/test_part_metadata.py:109` — `ValueError`, `with pytest.raises(ValueError, match=field):`
- `tests/test_part_named_edge.py:81` — `ValueError`, `with pytest.raises(ValueError, match='Not an edge identifier'):`
- `tests/test_part_named_edge.py:86` — `ValueError`, `with pytest.raises(ValueError, match='Not an edge identifier'):`
- `tests/test_part_named_edge.py:91` — `ValueError`, `with pytest.raises(ValueError, match=r"<face>\.edge_<N>"):`
- `tests/test_part_named_edge.py:139` — `RuntimeError`, `with pytest.raises(RuntimeError, match='OpenCASCADE is not available'):`
- `tests/test_part_named_edge.py:149` — `RuntimeError`, `with pytest.raises(RuntimeError, match='a tier that has it'):`
- `tests/test_part_named_edge.py:156` — `RuntimeError`, `with pytest.raises(RuntimeError, match='OpenCASCADE'):`
- `tests/test_polygon_validation.py:191` — `ValueError`, `with pytest.raises(ValueError, match='at least 3'):`
- `tests/test_profile_must_be_buildable.py:83` — `ValueError`, `with pytest.raises(ValueError, match='boundary is only curve'):`
- `tests/test_profile_must_be_buildable.py:90` — `ValueError`, `with pytest.raises(ValueError, match='boundary is only curve'):`
- `tests/test_profile_must_be_buildable.py:96` — `ValueError`, `with pytest.raises(ValueError, match='boundary is only curve'):`
- `tests/test_profile_must_be_buildable.py:102` — `ValueError`, `with pytest.raises(ValueError, match='boundary is only curve'):`
- `tests/test_profile_must_be_buildable.py:115` — `ValueError`, `with pytest.raises(ValueError, match='boundary is only arc'):`
- `tests/test_profile_must_be_buildable.py:214` — `ValueError`, `with pytest.raises(ValueError, match='no profile to sweep'):`
- `tests/test_profile_must_be_buildable.py:219` — `ValueError`, `with pytest.raises(ValueError, match='no profile to sweep'):`
- `tests/test_rtj.py:60` — `ValueError`, `with pytest.raises(ValueError, match='not available with RTJ'):`
- `tests/test_rtj.py:69` — `ValueError`, `with pytest.raises(ValueError, match='not in v1 table'):`
- `tests/test_sae_port.py:38` — `ValueError`, `with pytest.raises(ValueError, match='not in v1'):`
- `tests/test_sae_port.py:42` — `ValueError`, `with pytest.raises(ValueError, match='Cannot parse'):`
- `tests/test_sketch.py:147` — `TypeError`, `with pytest.raises(TypeError, match="ConstraintExpr"):`
- `tests/test_sketch_curve_units.py:140` — `TypeError`, `with pytest.raises(TypeError, match='length Quantities'):`
- `tests/test_sketch_curve_units.py:144` — `TypeError`, `with pytest.raises(TypeError, match='length Quantities'):`
- `tests/test_sketch_curve_units.py:152` — `TypeError`, `with pytest.raises(TypeError, match='length Quantities'):`
- `tests/test_sketch_curve_units.py:159` — `TypeError`, `with pytest.raises(TypeError, match='curve_parametric'):`
- `tests/test_sketch_curve_units.py:166` — `TypeError`, `with pytest.raises(TypeError, match='sequence of'):`
- `tests/test_sketch_entities_curve.py:117` — `ValueError`, `with pytest.raises(ValueError, match="already exists"):`
- `tests/test_sketch_entities_geom.py:105` — `ValueError`, `with pytest.raises(ValueError, match="already exists"):`
- `tests/test_sketch_entities_geom.py:239` — `ValueError`, `with pytest.raises(ValueError, match="already exists"):`
- `tests/test_sketch_point_arguments.py:78` — `TypeError`, `with pytest.raises(TypeError, match='requires a SketchPoint'):`
- `tests/test_sketch_point_arguments.py:106` — `TypeError`, `with pytest.raises(TypeError, match='requires a SketchPoint'):`
- `tests/test_sketch_point_arguments.py:157` — `TypeError`, `with pytest.raises(TypeError, match='requires a SketchPoint'):`
- `tests/test_thread.py:73` — `ValueError`, `with pytest.raises(ValueError, match='not in ISO 261'):`
- `tests/test_thread.py:77` — `ValueError`, `with pytest.raises(ValueError, match='Cannot parse'):`
- `tests/test_thread.py:81` — `ValueError`, `with pytest.raises(ValueError, match='not standard'):`
- `tests/test_thread.py:85` — `ValueError`, `with pytest.raises(ValueError, match='not standard'):`
- `tests/test_thread.py:197` — `ValueError`, `with pytest.raises(ValueError, match='requires depth'):`
- `tests/test_thread.py:202` — `ValueError`, `with pytest.raises(ValueError, match='Cannot parse'):`
- `tests/test_thread.py:243` — `ValueError`, `with pytest.raises(ValueError, match='cannot exceed'):`
- `tests/test_thread.py:248` — `ValueError`, `with pytest.raises(ValueError, match='Unknown head style'):`

**`str(exc)` message-content assertions (class not checked this pass):**

- `tests/test_bracket_is_not_filletable.py:112` — `assert 'bounding box' in str(caught.value)`
- `tests/test_bracket_is_not_filletable.py:132` — `assert 'side_1' in str(caught.value)`
- `tests/test_entry_plane_required.py:53` — `assert f'Part.{method}(plane=...) is required' in str(excinfo.value)`
- `tests/test_entry_plane_required.py:183` — `assert "'points_only'" in str(excinfo.value)`
- `tests/test_geometry_face.py:221` — `assert 'cut_extrude_1' in str(exc.value)`
- `tests/test_geometry_face.py:222` — `assert 'REMOVED' in str(exc.value)`
- `tests/test_geometry_face.py:404` — `assert 'REMOVED' in str(exc.value)`
- `tests/test_geometry_face.py:405` — `assert 'cut_extrude_1' in str(exc.value)`
- `tests/test_geometry_face.py:413` — `assert 'INTERIOR' in str(exc.value)`
- `tests/test_geometry_face.py:414` — `assert 'boolean_union_2' in str(exc.value)`
- `tests/test_geometry_face.py:424` — `assert 'mounting' in str(exc.value)`
- `tests/test_k1_fillet_ordering_conflict.py:140` — `assert 'reaches within' in str(caught.value)`
- `tests/test_k1_fillet_ordering_conflict.py:141` — `assert 'immediately follow' not in str(caught.value)`
- `tests/test_part_metadata.py:116` — `assert 'None' in str(excinfo.value)`
- `tests/test_pattern_instance_accessor.py:278` — `assert 'skip list' in str(caught.value)`
- `tests/test_pattern_instance_accessor.py:478` — `assert 'Hole.wall' in str(caught.value)`
- `tests/test_pattern_instance_accessor.py:499` — `assert 'Nope' in str(caught.value)`
- `tests/test_pattern_instance_accessor.py:504` — `assert 'extrude' in str(caught.value)`
- `tests/test_sketch_curve_units.py:218` — `assert 'length Quantities' in str(exc), label`
- `tests/test_sketch_point_arguments.py:95` — `assert 'sk.point(' in str(excinfo.value)`

## Seat 6 (AI and collaboration)

**Mechanical (class already exists) — drop `match=`:**

- `tests/test_ai_config.py:244` — `CloudPolicyError`
- `tests/test_ai_provider.py:141` — `UnknownProviderError`
- `tests/test_ai_provider.py:150` — `UnknownProviderError`
- `tests/test_ai_provider.py:290` — `MissingAPIKeyError`
- `tests/test_ai_provider.py:631` — `CloudPolicyError`
- `tests/test_ai_provider.py:657` — `CloudPolicyError`
- `tests/test_ai_provider.py:661` — `CloudPolicyError`
- `tests/test_ai_provider.py:725` — `CloudPolicyError`
- `tests/test_ai_provider.py:729` — `CloudPolicyError`
- `tests/test_ai_provider.py:733` — `CloudPolicyError`
- `tests/test_ai_provider.py:747` — `CloudPolicyError`
- `tests/test_ai_provider.py:752` — `CloudPolicyError`
- `tests/test_ai_provider.py:759` — `CloudPolicyError`
- `tests/test_ai_provider.py:766` — `CloudPolicyError`
- `tests/test_collab_insert.py:252` — `RemotePartSpecError`
- `tests/test_collab_insert.py:261` — `RemotePartUnavailableError`
- `tests/test_collab_insert.py:271` — `PinVerificationError`
- `tests/test_collab_pull.py:180` — `RemotePartSpecError`
- `tests/test_collab_pull.py:184` — `RemotePartSpecError`
- `tests/test_collab_pull.py:188` — `RemotePartSpecError`
- `tests/test_collab_pull.py:196` — `RemotePartSpecError`
- `tests/test_collab_pull.py:200` — `RemotePartSpecError`
- `tests/test_collab_pull.py:205` — `RemotePartSpecError`
- `tests/test_collab_pull.py:210` — `RemotePartSpecError`
- `tests/test_collab_pull.py:258` — `RemotePartSpecError`
- `tests/test_collab_pull.py:264` — `RemotePartSpecError`
- `tests/test_collab_pull.py:268` — `RemotePartSpecError`
- `tests/test_collab_pull.py:273` — `RemotePartSpecError`
- `tests/test_collab_pull.py:277` — `RemotePartSpecError`
- `tests/test_collab_pull.py:335` — `RemotePartSpecError`
- `tests/test_collab_pull.py:340` — `RemotePartSpecError`
- `tests/test_collab_pull.py:413` — `ControlledPullRefusedError`
- `tests/test_collab_pull.py:489` — `GitCommandError`
- `tests/test_collab_pull.py:507` — `GitCommandError`
- `tests/test_collab_pull.py:514` — `GitCommandError`
- `tests/test_collab_pull.py:577` — `RemotePartUnavailableError`
- `tests/test_collab_pull.py:586` — `PinVerificationError`
- `tests/test_collab_pull.py:598` — `PinVerificationError`
- `tests/test_collab_pull.py:740` — `RemotePartUnavailableError`
- `tests/test_collab_pull.py:746` — `RemotePartSpecError`
- `tests/test_collab_pull.py:754` — `PinVerificationError`
- `tests/test_collab_pull.py:768` — `PinVerificationError`
- `tests/test_collab_transitive.py:505` — `TransitivePullError`
- `tests/test_collab_transitive.py:630` — `TransitivePullError`
- `tests/test_drawing_autodim_polish.py:810` — `CloudPolicyError`
- `tests/test_drawing_autodim_polish.py:848` — `CloudPolicyError`
- `tests/test_drawing_autodim_polish.py:897` — `CloudPolicyError`
- `tests/test_drawing_autodim_polish.py:1228` — `FileExistsError`

**Needs a new class (bare builtin today) — not invented, reported:**

- `tests/test_ai_ollama.py:471` — `ValueError`, `with pytest.raises(ValueError, match='not a local Ollama'):`
- `tests/test_ai_ollama_live.py:669` — `ValueError`, `with pytest.raises(ValueError, match='not a local Ollama'):`
- `tests/test_ai_provider.py:377` — `RuntimeError`, `with pytest.raises(RuntimeError, match='network down'):`
- `tests/test_ai_tier.py:301` — `AssertionError`, `with pytest.raises(AssertionError, match='was constructed'):`
- `tests/test_collab_insert.py:234` — `TypeError`, `with pytest.raises(TypeError, match='RemotePart'):`
- `tests/test_drawing_autodim_polish.py:1097` — `ValueError`, `with pytest.raises(ValueError, match='API key'):`
- `tests/test_drawing_autodim_polish.py:1120` — `ImportError`, `with pytest.raises(ImportError, match='pip install anthropic'):`
- `tests/test_drawing_autodim_polish.py:1156` — `FileNotFoundError`, `with pytest.raises(FileNotFoundError, match='Rubric not found'):`
- `tests/test_drawing_autodim_polish.py:1160` — `FileNotFoundError`, `with pytest.raises(FileNotFoundError, match='--init-rubric'):`

**`str(exc)` message-content assertions (class not checked this pass):**

- `tests/test_ai_config.py:225` — `assert 'uncontrolled ones included' in str(excinfo.value)`
- `tests/test_ai_ollama.py:390` — `assert 'ollama pull' in str(excinfo.value)`
- `tests/test_ai_ollama.py:391` — `assert 'not found' in str(excinfo.value)   # the server's own words`
- `tests/test_ai_ollama.py:399` — `assert 'ollama serve' in str(excinfo.value)`
- `tests/test_ai_ollama.py:418` — `assert 'not JSON' in str(excinfo.value)`
- `tests/test_ai_ollama.py:424` — `assert '500' in str(excinfo.value)`
- `tests/test_ai_ollama.py:425` — `assert 'out of memory' in str(excinfo.value)`
- `tests/test_ai_ollama.py:490` — `assert 'leaves this one' in str(excinfo.value)`
- `tests/test_ai_tier.py:204` — `assert 'sends the prompt off this machine' in str(excinfo.value)`
- `tests/test_classification_occ.py:60` — `assert result.part.name in str(excinfo.value)`
- `tests/test_classification_occ.py:61` — `assert 'allow_itar' in str(excinfo.value)`
- `tests/test_collab_boundary.py:187` — `assert 'declares no classification' in str(undeclared.value)`
- `tests/test_collab_boundary.py:188` — `assert 'declares UNCONTROLLED' in str(uncontrolled.value)`
- `tests/test_collab_geometry_pins.py:438` — `assert 'refusing to rewrite' in str(excinfo.value)`
- `tests/test_collab_insert.py:377` — `assert 'parts/nozzle.kenforma' in str(excinfo.value)`
- `tests/test_collab_transitive.py:988` — `assert 'nozzle' in str(excinfo.value)`

## Seat 4 (GPU and rendering)

**Mechanical (class already exists) — drop `match=`:**

- `tests/test_gpu_glsl_eval.py:800` — `GlslFieldError`
- `tests/test_gpu_glsl_eval.py:805` — `GlslFieldError`
- `tests/test_gpu_glsl_eval.py:810` — `GlslFieldError`
- `tests/test_gpu_glsl_eval.py:815` — `GlslFieldError`
- `tests/test_gpu_glsl_eval.py:819` — `GlslFieldError`
- `tests/test_gpu_glsl_eval.py:823` — `GlslFieldError`
- `tests/test_gpu_glsl_eval.py:828` — `GlslFieldError`
- `tests/test_gpu_glsl_eval.py:834` — `GlslFieldError`
- `tests/test_gpu_glsl_eval.py:849` — `GlslFieldError`
- `tests/test_gpu_glsl_eval.py:853` — `GlslFieldError`
- `tests/test_gpu_glsl_eval.py:862` — `GlslFieldError`
- `tests/test_gpu_glsl_eval.py:932` — `GlslFieldError`
- `tests/test_gpu_glsl_eval.py:941` — `GlslFieldError`
- `tests/test_gpu_glsl_eval.py:947` — `GlslFieldError`
- `tests/test_gpu_glsl_eval.py:1012` — `GlslFieldError`
- `tests/test_gpu_glsl_eval.py:1031` — `GlslFieldError`
- `tests/test_gpu_glsl_eval.py:1073` — `GlslFieldError`
- `tests/test_gpu_glsl_eval.py:1079` — `GlslFieldError`
- `tests/test_gpu_glsl_eval.py:1085` — `GlslFieldError`
- `tests/test_gpu_glsl_eval.py:1140` — `GlslFieldError`
- `tests/test_gpu_glsl_eval.py:1197` — `GlslFieldError`
- `tests/test_gpu_glsl_eval.py:1209` — `GlslFieldError`
- `tests/test_sdf_rounding_matches_brep.py:153` — `FeatureBuildError`
- `tests/test_sdf_rounding_matches_brep.py:167` — `FeatureBuildError`
- `tests/test_sdf_rounding_matches_brep.py:174` — `FeatureBuildError`
- `tests/test_sdf_rounding_matches_brep.py:180` — `FeatureBuildError`
- `tests/test_sdf_rounding_matches_brep.py:232` — `FeatureBuildError`
- `tests/test_sdf_rounding_matches_brep.py:263` — `FeatureBuildError`

**Needs a new class (bare builtin today) — not invented, reported:**

- `tests/test_bvh_node_cull.py:90` — `ValueError`, `with pytest.raises(ValueError, match='cull mode'):`
- `tests/test_gpu.py:52` — `RuntimeError`, `with pytest.raises(RuntimeError, match='CUDA GPU is required'):`
- `tests/test_gpu_brick_texture.py:264` — `ValueError`, `with pytest.raises(ValueError, match='exceed'):`
- `tests/test_gpu_brick_texture.py:292` — `ValueError`, `with pytest.raises(ValueError, match='brick_edge'):`
- `tests/test_gpu_bvh_texture.py:164` — `ValueError`, `with pytest.raises(ValueError, match='exceeds'):`
- `tests/test_gpu_bvh_texture.py:291` — `ValueError`, `with pytest.raises(ValueError, match='node table mode'):`
- `tests/test_gpu_bvh_texture.py:331` — `ValueError`, `with pytest.raises(ValueError, match='C1068'):`
- `tests/test_gpu_bvh_texture.py:444` — `ValueError`, `with pytest.raises(ValueError, match='node table mode'):`
- `tests/test_gpu_bvh_texture.py:448` — `ValueError`, `with pytest.raises(ValueError, match='node table mode'):`
- `tests/test_gpu_bvh_texture.py:468` — `ValueError`, `with pytest.raises(ValueError, match='2 000-character'):`
- `tests/test_gpu_face_highlight.py:707` — `ValueError`, `with pytest.raises(ValueError, match='emphasis slot'):`
- `tests/test_gpu_face_highlight.py:854` — `ValueError`, `with pytest.raises(ValueError, match='unknown emphasis colour'):`
- `tests/test_gpu_face_highlight.py:858` — `ValueError`, `with pytest.raises(ValueError, match='three components'):`
- `tests/test_gpu_sparse_mate_solver.py:435` — `ValueError`, `with pytest.raises(ValueError, match='Unknown assembly solver backend'):`
- `tests/test_gpu_sparse_mate_solver.py:444` — `ValueError`, `with pytest.raises(ValueError, match='Unknown assembly solver backend'):`
- `tests/test_gpu_sparse_mate_solver.py:636` — `ValueError`, `with pytest.raises(ValueError, match='topology must be one of'):`

**`str(exc)` message-content assertions (class not checked this pass):**

- `tests/test_gl_render_benchmark.py:88` — `assert 'no_such_part_exists' in str(e.value)`
- `tests/test_gl_render_benchmark.py:1112` — `assert 'Assembly' in str(e.value)`
- `tests/test_gl_render_benchmark.py:1117` — `assert 'no_such_thing' in str(e.value)`
- `tests/test_gl_render_benchmark.py:1444` — `assert '30.0 s' in str(e.value)`
- `tests/test_gl_render_benchmark.py:1445` — `assert '10 s' in str(e.value)`
- `tests/test_gpu_bvh_texture.py:324` — `assert 'C1068' in str(e.value)`
- `tests/test_gpu_bvh_texture.py:325` — `assert '1999' in str(e.value).replace(' ', '')`
- `tests/test_gpu_glsl_eval.py:742` — `assert 'a' in str(e.value)`
- `tests/test_gpu_sparse_mate_solver.py:592` — `assert 'pip install osqp' in str(exc.value)`
- `tests/test_sdf_rounding_matches_brep.py:323` — `assert 'reaches within' in str(caught.value)`
- `tests/test_sdf_rounding_matches_brep.py:324` — `assert 'Cut1' in str(caught.value)`
- `tests/test_shader_template.py:85` — `assert 'BAR' in str(exc.value)`
- `tests/test_shader_template.py:93` — `assert 'TWO' in str(exc.value)`
- `tests/test_shader_template.py:110` — `assert 'STALE_KEY' in str(exc.value)`
- `tests/test_shader_template.py:130` — `assert 'EVIL' in str(exc.value)`

## Seat 2 (B-rep / OpenCASCADE)

**Mechanical (class already exists) — drop `match=`:**

- `tests/test_drawing_view_orthographic.py:354` — `UnboundFaceError`
- `tests/test_drawing_view_orthographic.py:369` — `UnknownEndpointError`
- `tests/test_drawing_view_orthographic.py:377` — `UnknownEndpointError`
- `tests/test_drawing_view_section_occ.py:147` — `SectionCutError`
- `tests/test_part_fillet_brep_occ.py:208` — `FeatureBuildError`
- `tests/test_part_fillet_brep_occ.py:256` — `FeatureBuildError`

**Needs a new class (bare builtin today) — not invented, reported:**

- `tests/test_drawing_annotation_radial_occ.py:141` — `ValueError`, `with pytest.raises(ValueError, match='not cylindrical or conical'):`
- `tests/test_drawing_annotation_radial_occ.py:152` — `ValueError`, `with pytest.raises(ValueError, match='axis is not parallel'):`
- `tests/test_drawing_view_detail.py:64` — `ValueError`, `with pytest.raises(ValueError, match='requires a part'):`
- `tests/test_drawing_view_detail.py:83` — `ValueError`, `with pytest.raises(ValueError, match='radius_3d > 0'):`
- `tests/test_drawing_view_detail.py:88` — `ValueError`, `with pytest.raises(ValueError, match='radius_3d > 0'):`
- `tests/test_drawing_view_detail.py:93` — `ValueError`, `with pytest.raises(ValueError, match='projection must be one of'):`
- `tests/test_drawing_view_detail_occ.py:111` — `ValueError`, `with pytest.raises(ValueError, match='radius_mm must be positive'):`
- `tests/test_drawing_view_detail_occ.py:120` — `ValueError`, `with pytest.raises(ValueError, match='radius_mm must be positive'):`
- `tests/test_drawing_view_detail_occ.py:129` — `ValueError`, `with pytest.raises(ValueError, match='zero-length'):`
- `tests/test_drawing_view_hatching.py:63` — `ValueError`, `with pytest.raises(ValueError, match='spacing_mm must be positive'):`
- `tests/test_drawing_view_hatching.py:67` — `ValueError`, `with pytest.raises(ValueError, match='spacing_mm must be positive'):`
- `tests/test_drawing_view_hatching.py:71` — `ValueError`, `with pytest.raises(ValueError, match='at least 3 vertices'):`
- `tests/test_drawing_view_hatching.py:75` — `ValueError`, `with pytest.raises(ValueError, match='at least 3 vertices'):`
- `tests/test_drawing_view_hatching.py:295` — `ValueError`, `with pytest.raises(ValueError, match='hole 0'):`
- `tests/test_drawing_view_orthographic.py:187` — `ValueError`, `with pytest.raises(ValueError, match='requires a part'):`
- `tests/test_drawing_view_orthographic.py:191` — `ValueError`, `with pytest.raises(ValueError, match='must be one of'):`
- `tests/test_drawing_view_scale.py:144` — `ValueError`, `with pytest.raises(ValueError, match='parts must both be positive'):`
- `tests/test_drawing_view_scale.py:190` — `ValueError`, `with pytest.raises(ValueError, match='positive'):`
- `tests/test_drawing_view_scale.py:243` — `ValueError`, `with pytest.raises(ValueError, match='same view'):`
- `tests/test_drawing_view_section.py:91` — `ValueError`, `with pytest.raises(ValueError, match='requires a part'):`
- `tests/test_drawing_view_section.py:98` — `ValueError`, `with pytest.raises(ValueError, match='hatch_spacing_mm must be positive'):`
- `tests/test_drawing_view_section.py:102` — `ValueError`, `with pytest.raises(ValueError, match='hatch_spacing_mm must be positive'):`
- `tests/test_drawing_view_section.py:106` — `ValueError`, `with pytest.raises(ValueError, match='cutting_plane_normal must be non-zero'):`
- `tests/test_drawing_view_section.py:114` — `ValueError`, `with pytest.raises(ValueError, match='projection must be one of'):`
- `tests/test_part_named_edge_occ.py:109` — `IndexError`, `with pytest.raises(IndexError, match=f'has {len(edges)} edges'):`
- `tests/test_step_ellipse_profiles.py:484` — `ValueError`, `with _pytest.raises(ValueError, match='no profile to sweep'):`
- `tests/test_step_export_axis_parsing.py:101` — `ValueError`, `with pytest.raises(ValueError, match='zero magnitude'):`

**`str(exc)` message-content assertions (class not checked this pass):**

- `tests/test_drawing_annotation_gdt_occ.py:185` — `assert 'Cut1.bottom' in str(exc.value)`
- `tests/test_drawing_annotation_gdt_occ.py:186` — `assert 'NamedEdges' in str(exc.value)`
- `tests/test_drawing_view_scale.py:134` — `assert "'1:2'" in str(exc.value)`
- `tests/test_drawing_view_scale.py:135` — `assert '0.5' in str(exc.value)`
- `tests/test_drawing_view_scale.py:136` — `assert repr(bad) in str(exc.value)`
- `tests/test_drawing_view_scale.py:250` — `assert "'front'" in str(exc.value) and "'top'" in str(exc.value)`
- `tests/test_step_rounded_solids.py:285` — `assert 'ITAR' in str(caught.value)`
- `tests/test_step_rounded_solids.py:286` — `assert 'fillet' not in str(caught.value)`

## Seat 5 (UI)

**Needs a new class (bare builtin today) — not invented, reported:**

- `tests/test_named_face_frame.py:277` — `ValueError`, `with pytest.raises(ValueError, match='carries no'):`

**`str(exc)` message-content assertions (class not checked this pass):**

- `tests/test_named_face_frame.py:253` — `assert 'cylinder' in str(excinfo.value)`
- `tests/test_named_face_frame.py:254` — `assert 'axis(' in str(excinfo.value)`
- `tests/test_named_face_frame.py:259` — `assert 'plane' in str(excinfo.value)`
- `tests/test_named_face_frame.py:260` — `assert 'face(' in str(excinfo.value)`
- `tests/test_ui_feature_drag.py:142` — `assert 'THICK / 2' in str(refusal)`
- `tests/test_ui_feature_drag.py:149` — `assert 'THICK' in str(refusal)`
- `tests/test_ui_feature_drag.py:156` — `assert 'more than one line' in str(refusal)`
- `tests/test_ui_feature_drag.py:162` — `assert 'not assigned' in str(refusal)`
- `tests/test_ui_feature_drag.py:168` — `assert 'depth' in str(refusal)`
- `tests/test_ui_feature_drag.py:173` — `assert 'Cut7' in str(refusal)`
- `tests/test_ui_feature_drag.py:180` — `assert 'more than once' in str(refusal)`
- `tests/test_ui_feature_drag.py:189` — `assert 'module scope' in str(refusal)`
- `tests/test_ui_feature_drag.py:194` — `assert 'parse' in str(refusal)`
- `tests/test_ui_feature_drag.py:199` — `assert 'Boss1' in str(refusal)`
- `tests/test_ui_feature_drag.py:219` — `assert 'HOLE_SPACING' in str(refusal)`
- `tests/test_ui_feature_drag.py:220` — `assert 'N_HOLES' in str(refusal)          # the expression, quoted back`

