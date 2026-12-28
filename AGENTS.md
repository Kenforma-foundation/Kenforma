# Kenforma

Kenforma is GPU-native, text-driven parametric CAD: a part is a Python file with a `.kenforma` suffix. The runner executes that file into a feature tree of sketches and solids, and that same tree is what `kenforma check`, `kenforma run`, STEP export, and drawing export read.

The repository is <https://github.com/Kenforma-foundation/kenforma>. Python is 3.12 or newer (`python_requires` in [setup.py](setup.py)). The console script is the entry point `kenforma=kenforma.runner:main`.

## First five minutes

```text
git clone https://github.com/Kenforma-foundation/kenforma
cd kenforma
python3 -m venv .venv && . .venv/bin/activate
python -m pip install -e '.[dev]'
kenforma check examples/first_hour.kenforma
kenforma run examples/first_hour.kenforma
kenforma draw docs/first-hour/first_hour.kendraw --list-faces
```

Windows PowerShell: `py -3.12 -m venv .venv`; `.\.venv\Scripts\Activate.ps1`; then the same pip and kenforma lines. Pin a release with `git checkout v0.1.0` (latest tag; v0.1.1 is not tagged yet).

On Debian or Ubuntu, `python3 -m venv` needs the apt package `python3.12-venv` (`apt install python3.12-venv`). `pip install -e .` puts `kenforma` on PATH; `[dev]` adds pytest and pytest-xdist for the test commands below. Nothing above needs OpenCASCADE. Drawing a part's views (not only a blank sheet) needs `conda install -c conda-forge pythonocc-core=8.0.1.2`; see "Headless check, build, and export".

## The `.kenforma` file

A `.kenforma` file is ordinary Python. `kenforma.units.execute_kenforma_source` compiles a source string and returns the namespace. `kenforma.runner.KenformaRunner.run` does that for a path and returns a result whose `.part` is the `kenforma.part.Part` when the file built one. `kenforma.runner.kenforma_check` is what `kenforma check` calls.

Lengths and angles are pint quantities from `kenforma.units` (`mm`, `inch`, `degree`, and the other names that module exports). A bare number in a dimensional argument raises `TypeError`. Counts such as `count=4` stay bare integers. `kenforma.units.UnitSystem`, for example `UnitSystem('mm', 'degree')`, is the display system and does not rewrite the quantities in the file.

A part is `kenforma.part.Part`, with `kenforma.part.Material` and `kenforma.color.ColorRegistry`. Constructors include `Material.default()` (aluminum 6061-T6), `Material.aluminum()` (optional `anodize=True`), `Material.steel()`, `Material.titanium()`, `Material.inconel()`, and `Material.carbon_fiber()`. Put `# Classification: UNCONTROLLED` in the header; the runner reads that comment. Omitting it is also UNCONTROLLED.

Sketches are functions decorated with `@part.sketch(plane)` that take the sketch and return it. Built-in planes are `part.XY_plane`, `part.XZ_plane`, and `part.YZ_plane`. `part.offset_plane` shifts one of those. A sketch on an existing planar face uses `part.plane_from_face('Pad.top')`.

Public Part methods that register a feature: `sketch`, `sketch_3d`, `extrude`, `cut_extrude`, `rib`, `revolve`, `cut_revolve`, `sweep`, `cut_sweep`, `helix`, `polyline_path`, `loft`, `cut_loft`, `boundary`, `mounting_boss`, `vent`, `fillet`, `fillet_variable`, `chamfer`, `fillet_full_round`, `fillet_faces`, `chamfer_vertex`, `shell`, `draft`, `thicken`, `offset_face`, `delete_face`, `move_face`, `rotate_face`, `wrap`, `move_body`, `delete_body`, `split`, `intersect`, `derived`, `surface_extrude`, `surface_revolve`, `surface_offset`, `planar_surface`, `surface_trim`, `surface_extend`, `knit`, `replace_face`, `snap_hook`, `lip_groove`, `mirror`, `pattern_linear`, `pattern_circular`, `pattern_curve`, `pattern_sketch`, `pattern_fill`, `union`, `difference`, `intersection`, `smooth_union`, `import_step`, `import_iges`, `hole`, `thread`, `thread_hole`, `thread_bolt`, `sae_port`, `oring_groove`, `oring_groove_radial`, `flange`, `reference_axis`, `reference_point`, `coordinate_system`, `flex`, `derived_sketch`, `insert_library_feature`, `scale`, `dome`, `filled_surface`, `indent`, `mid_surface`, `radiate_surface`, `fillet_setback`, `surface_sweep`, `pattern_table`, `insert_part`, `center_of_mass`, `split_part`, `mirror_part`, `projected_curve`, `split_line`, `variable_helix`, `deform`, `stud`, `snap_hook_groove`, `axial_blade_row`, `centrifugal_impeller`. `Part.freeze(after=)` and `Part.unfreeze()` are not features: they park a freeze bar so features up to and including that name skip rebuild and refuse edits. `Part.display_state(name)` is not a feature: named visibility/color maps persisted in the file (data model only). Datums are `named_face(...).as_datum(letter)`, not a feature method. `smooth_union` with the default `blend_radius=0.1` (a bare float) raises `TypeError` before a feature exists; pass `blend_radius=1 * mm`, and STEP export then raises `FeatureBuildError`. `Part.sweep` may omit `sketch_end` for a constant-section general sweep (non-circle profile, extras, `spine=`, or `path_feature=`); the legacy circle cone still needs both ends. A `sketch_3d` `path_feature` is the sweep spine; a `spline3d` is swept as a polyline through its control points, not as an OCC spline edge. `twist_rad` / `twist_law` need a one-edge path. `Part.set_pose(tx, ty, tz, rx=None, ry=None, rz=None)` is a public method that is **not** a feature: one rigid placement of the finished solid (translation + rotation `R = Rx·Ry·Rz`), applied after build. Face ids and geometry hashes stay pre-placement. A 4×4 SI matrix may be passed as `tx`; scale or shear raises `FeatureBuildError`. `Part.param(name, default, *, bounds=None, description='')` and `Part.design_params()` are public non-feature methods for declaring and inspecting sweepable design parameters that can be overridden via `KenformaRunner.run(..., params=...)` or repeatable `--param KEY=VAL` on `kenforma run`, `kenforma check`, and `kenforma export`.
## Side effects

These write outside a temporary directory, or they use the network. Do not run one unless the user asked.

- `kenforma autodim --init-rubric` writes `~/.kenforma/autodim_rubric.md`.
- `kenforma draw` writes `<stem>.<ext>` next to the `.kendraw` when no output path is given, and running the file writes wherever the script calls `d.export`. `--list-faces` lists faces and does not write the sheet.
- `kenforma draw --no-update-pins` is the opt-out. Without it, a mismatched `file_hash` pin is rewritten inside the `.kendraw`.
- `kenforma draw --compile` runs latexmk and writes the PDF beside the `.tex`.
- `kenforma draw --commit` makes a git commit of the `.kendraw`.
- `kenforma pull` fetches other git repositories into the local part cache.
- `kenforma pull --update` rewrites pins in the assembly file.
- `kenforma pull --record-geometry` runs the assembly and writes `geometry_hash` pins.
- `kenforma pull --rerecord` overwrites a geometry hash that is already recorded.
- `kenforma pull --purge-controlled` deletes the controlled-part cache.
- `kenforma pull --yes` is required before that purge when stdin is not a terminal.
- `kenforma cache` deletes `${XDG_CACHE_HOME:-~/.cache}/kenforma/brep` (`clear`).

`kenforma check`, `kenforma run`, and `kenforma tour` do not write the part file and do not use the network. `kenforma pull --status` reports the cache and fetches nothing. `kenforma cache stats` reports the on-disk B-rep cache and writes nothing. `kenforma mcp` runs a headless stdio JSON-RPC 2.0 MCP server jailed to `--workspace <dir>` (`--allow-occ` enables OCC tools; `allow_itar=False` is enforced). `kenforma export` writes a part artifact (`step`, `glb`, `3mf`, `usda`, `dxf`, or `parasolid`) to `--out`. `kenforma analyze` and `kenforma diff` print engineering reports or Part IR structural diffs to stdout without modifying part files. `kenforma reverse-engineer` splits and fits a mesh hull into manufacturable sheet-metal panels and DXF/JSON artifacts under `--out`, and `kenforma render` produces headless multi-view silhouette renders and optional `--overlay` diff PNG/JSON metrics. `kenforma init-blender` writes a starter `<stem>.kenblend.toml` lookdev sidecar next to a `.kenforma` file (or `--out`), and `kenforma blender` exports `.kenforma_cache/<stem>.glb` and launches Blender with live sync or headless `--render` output under `--out`.

## Headless check, build, and export

Checking a file is `kenforma check`. Building it and printing the feature tree is `kenforma run`. `kenforma/export/__init__.py` lists an STL writer as planned; the solid export that exists is `kenforma.export.export_step`.

`kenforma check` exits 0 when the file is clean, 1 when it only warns, and 2 when the file is missing, the run raised, or `RunResult.errors` is set. A sketch error (such as over-constraint) is reported under the sketch. The exit code is 2; treat any reported sketch error as a failure. Pass the `.kenforma` path itself. If check reports `kenforma check: no .kenforma files found under <path>; nothing was checked.`, nothing was checked and the exit code is 2. A `.kendraw` is rendered with `kenforma draw`, not checked. `kenforma run` exits 1 when the file does not build; warnings do not change it. The one-line `check` output counts errors without printing them. For a sketch error, use `kenforma check -v`. `kenforma check --json` shows `"errors": ["Sketch may be overconstrained (estimated N redundant constraint(s))"]` on an overconstrained sketch (health RED). When the static estimate sees no surplus the entry is just `"Sketch may be overconstrained"`, and the solver may add `"Sketch may be overconstrained — conflicting constraints detected."`; the conflict is in that list. On the `-v` counts line, `fully constrained` means `fully_defined` (every DOF held, including arc angles). The conflict is printed underneath. `kenforma check -v` prints per-sketch entity and constraint counts, DOF, warnings, and errors. It shows no geometry, and a polyline sketch reports 0 entities. `kenforma draw` exits 0 when the file was written complete, 1 on an error or when an annotation was skipped (stdout then says `Wrote <path> (incomplete)`), and 2 on a bad flag. `kenforma check examples/first_hour.kenforma` prints `5 features`. `kenforma check --json examples/filleted_block.kenforma` prints `"n_features": 3` and `"errors"`. `kenforma run examples/open_box.kenforma` prints `Features:       4`. `kenforma tour` prints `Hour path — Decision 4′ 0.1`. `kenforma draw docs/first-hour/first_hour.kendraw --list-faces` prints `11 named faces`.

```bash
kenforma check examples/first_hour.kenforma
```

```bash
kenforma check --json examples/filleted_block.kenforma
```

```bash
kenforma run examples/open_box.kenforma
```

```bash
kenforma tour
```

`kenforma tour` rebuilds [examples/first_hour.kenforma](examples/first_hour.kenforma) and prints the sketch face (`Pad.top`), the boolean (`union`), and the drawing face names. Exit 0 is `report.ok`: `plane_from_face` is used, a real boolean exists (`union`, `difference`, or `intersection`), the solid changed, the drawing contains `Pad.top`, and the source has no `part.smooth_union`. A sample that builds but fails any of those exits 1.

`kenforma draw` renders a `.kendraw` file. `--backend` is `svg` (the default), `pdf` (writes a PDF), `latex` (writes `.tex`; `--compile` runs latexmk), `dxf` (R12, no `$INSUNITS`), `dxf2013` (R2013), or `kf1dwg` (Kenforma's `KF1DWG` wrapper around the DXF R12 stream, not AutoCAD binary DWG; give a CAD user the `dxf`). `--out` sets the output path. `--list-faces` prints `part.named_faces()` for every part the drawing loads and does not project the view.

```bash
kenforma draw docs/first-hour/first_hour.kendraw --list-faces
```

A sheet with no view writes SVG and PDF without OpenCASCADE. Hidden-line projection of a view does not.

```bash
mkdir -p out
cat > out/sheet.kendraw << 'EOF'
from kenforma.drawing import Drawing, Sheet, DrawingMetadata
d = Drawing(
    sheet=Sheet.A(scale='1:1'),
    metadata=DrawingMetadata(title='Blank sheet'),
)
EOF
kenforma draw out/sheet.kendraw --backend svg --out out/sheet.svg
kenforma draw out/sheet.kendraw --backend pdf --out out/sheet.pdf
```

`kenforma autodim <file>.kendraw` prints dimension snippets for that drawing to stdout (the GUI's Suggest dimensions…). It needs `pythonocc-core`. Without OpenCASCADE, `kenforma autodim` currently prints a traceback; that is an environment refusal, so do not retry the same call.

A shipped view, such as [drawings/bracket.kendraw](drawings/bracket.kendraw), needs `pythonocc-core` (the `occ` marker below). STEP export is the function `kenforma.export.export_step`. `kenforma.export.StepExporter` is the class around it.

<!-- requires: occ -->
```bash
mkdir -p out
kenforma draw drawings/bracket.kendraw --backend svg --out out/bracket.svg
```

<!-- requires: occ -->
```bash
mkdir -p out
python3 - << 'PY'
from kenforma.export import export_step
from kenforma.runner import KenformaRunner
result = KenformaRunner().run('examples/filleted_block.kenforma')
if not result.success or result.part is None:
    raise SystemExit('filleted_block did not build')
written = export_step(result.part, 'out/filleted_block.step')
if not written.success:
    raise SystemExit('\n'.join(written.errors) or 'export_step failed')
PY
```

## Tests

Without PyQt6, 4 Qt tests fail; install PyQt6 or ignore them. The `gpu` marker is red on a CPU-only machine; exclude it with `not gpu`, or install CUDA or a JAX/CuPy GPU build.

Markers are declared in [pytest.ini](pytest.ini). Tests with no marker are the plain tier. `occ` needs OpenCASCADE via `pythonocc-core` from conda-forge (it is not on PyPI). `gpu` needs CUDA or a JAX/CuPy GPU build. `display` needs Qt6 / OpenGL. `latex` needs a LaTeX toolchain (latexmk). `timeout` is the per-test limit pytest-timeout applies to `occ` tests. `scale` is the opt-in open-scale ladder; [tests/conftest.py](tests/conftest.py) drops it unless `-m` selects `scale` or `--run-scale` is passed. `xdist_group` names tests that must share one xdist worker (`real_display_focus` is the keyboard and focus group).

Install `pythonocc-core=8.0.1.2` from conda-forge: `conda install -c conda-forge pythonocc-core=8.0.1.2`. `OCC.VERSION` prints `8.0.1.2` (wrapper patch `.2` on OCCT 8.0.1; it is not the `occt` package version). Confirm with `python -c "import OCC; print(OCC.VERSION)"`. On native Windows, install `pythonocc-core` and `numpy` / `scipy` / `PyQt6` from conda-forge in the same conda env (pip wheels conflict with the OCC DLLs); set the per-app GPU preference to High performance on the base `Python312\python.exe`, not the venv launcher (`QT_OPENGL` does not change it). See [INSTALL.md](INSTALL.md).

The first command is the plain tier, four workers. Without PyQt6, 4 Qt tests fail on that command; install PyQt6 or ignore them. The second is the selection [pytest.ini](pytest.ini) states, without a worker cap. The third is OCC only. The hardware workflow's quick job runs that plain selection with `-n 8`. Its full job, on a push to `main`, runs the fourth command (`-n 8`, plain and occ together) and then the fifth, serially, with no xdist. One marker on its own is the sixth, and the same form with `latex`. The last line is the display selection in [pytest.ini](pytest.ini).

```text
QT_QPA_PLATFORM=offscreen python3 -m pytest tests -n 4 -m "not occ and not gpu and not display and not latex" -q --tb=line -p no:cacheprovider
python -m pytest tests -m "not occ and not gpu and not display and not latex"
python -m pytest tests -m occ
python -m pytest tests -q --tb=short -n 8 -m "not gpu and not display and not latex" -p no:cacheprovider
python -m pytest tests -q --tb=short -rs -m "gpu or display or latex" -p no:cacheprovider
python -m pytest tests -m gpu
python -m pytest tests -n auto --dist loadgroup -m "display and not occ and not gpu"
```

Windows PowerShell: `$env:PYTHONUTF8=1` before pytest (598 failures at the default encoding). `$env:QT_QPA_PLATFORM='offscreen'` replaces the first line's env prefix; the pytest argv is the same.

## Idioms

Named faces. An extrude named `Pad` grows `Pad.top`, `Pad.bottom`, and `Pad.side_0` onward, one side per profile edge. `part.named_face` returns the face. `part.plane_from_face` is the sketch plane on a planar one. This snippet is reduced from `examples/first_hour.kenforma`.

```python
# example: examples/first_hour.kenforma
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='pad',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 40.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane)
def pad_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='pad_outline',
    )
    return sk

part.extrude(pad_profile, depth=8.0 * mm, name='Pad')
assert part.named_face('Pad.top').identifier == 'Pad.top'
assert part.plane_from_face('Pad.top').source_face == 'Pad.top'
```

An open polyline (`sk.polyline(..., closed=False)`) of three or more points is no longer treated as a closed section. `Part.rib` accepts it as a path. Extrude, revolve, and sweep still close the profile wire; they do not refuse `closed=False`.

Selectors. `part.fillet` and `part.chamfer` store a selector, not an OCC edge. A face means every edge of that face. A list of edge identifiers such as `Box.bottom.edge_0` is the other form, in [examples/open_box.kenforma](examples/open_box.kenforma). This snippet is reduced from `examples/filleted_block.kenforma`.

```python
# example: examples/filleted_block.kenforma
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='block',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
size = 40.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane)
def block_profile(sk):
    sk.polyline(
        [(zero, zero), (size, zero), (size, size), (zero, size)],
        name='outline',
    )
    return sk

part.extrude(block_profile, depth=size, name='Block')
fillet = part.fillet(
    part.named_face('Block.top'),
    radius=3.0 * mm,
    name='TopRound',
)
assert fillet.params['selector'] == 'Block.top'
assert fillet.params['selector_kind'] == 'face'
```

Sketch constraints. `sk.constrain` takes expressions from `sk.coincident`, `sk.horizontal`, `sk.vertical`, `sk.length`, and the other factories on `kenforma.sketch.Sketch` (`distance`, `fixed_point`, `parallel`, `perpendicular`, `equal`). A polyline of quantity points is already fully defined, so these matter when the sketch is built from points and lines. This is the flange sketch, reduced from `examples/bracket.kenforma`.

```python
# example: examples/bracket.kenforma
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, inch

part = Part(
    name='flange',
    units=UnitSystem('inch', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
width = 6.0 * inch
height = 4.0 * inch

@part.sketch(part.XY_plane)
def flange_profile(sk):
    a = sk.point(0.0 * inch, 0.0 * inch)
    b = sk.point(width, 0.0 * inch)
    c = sk.point(width, height)
    d = sk.point(0.0 * inch, height)
    l1 = sk.line(a, b)
    l2 = sk.line(b, c)
    l3 = sk.line(c, d)
    l4 = sk.line(d, a)
    sk.constrain(
        sk.coincident(a, sk.origin),
        sk.horizontal(l1), sk.horizontal(l3),
        sk.vertical(l2), sk.vertical(l4),
        sk.length(l1) == width,
        sk.length(l2) == height,
    )
    return sk

boss = part.extrude(flange_profile, depth=0.25 * inch, name='Boss1')
assert part.get_feature('Boss1') is boss
assert part.named_face('Boss1.bottom').identifier == 'Boss1.bottom'
```

Sketch transforms. `move_entities`, `rotate_entities`, `scale_entities`, and `stretch_entities` (re-exported from `kenforma.sketch`) translate, rotate, uniform-scale, or box-stretch; `copy=True` on move, rotate, and scale adds copies. `linear_pattern_entities(..., skip=(2, 5))` omits those instance indices (seed is 0 and cannot be skipped; copies are 1..count-1).
## Refusals and errors

The strings below are copied from the source. Placeholders are the f-string fields. Each quote is tagged with what `kenforma check` does, or with `(exception)` when the string is raised rather than returned as a check diagnostic.

`Sketch may be overconstrained — conflicting constraints detected.` in [kenforma/solver/solver.py](kenforma/solver/solver.py) (sketch error). It is reported under the sketch. Treat any reported sketch error as a failure. Delete the extra constraint.

`{int(dof)} degree(s) of freedom remaining — sketch is underconstrained` in [kenforma/runner.py](kenforma/runner.py) (warning: check exits 1). The sketch can still move. Add a constraint (`sk.coincident` to `sk.origin`, `sk.horizontal` / `sk.vertical`, or `sk.length(...) == ...`) or replace the point-and-line profile with `sk.polyline`, which the checker treats as fully defined.

`'{node.name}': {node.kind} produced no solid volume ({volume:.6f} mm3). The operands do not overlap, or the operation is empty. This refuses rather than exporting an empty part.` in [kenforma/export/_step/evaluator.py](kenforma/export/_step/evaluator.py) (exception). A disjoint `union` does not raise (the volume is the sum), and neither does a disjoint `difference`. `difference` raises only when the tool consumes the whole base. A disjoint `intersection` raises. On an imported base the empty Difference is `BooleanBuildError` instead of this text.

`'{name}': {op} of imported operands ({operands}) failed ({reason}). {hint}` in [kenforma/export/_step/errors.py](kenforma/export/_step/errors.py) (exception). A boolean with an imported (S1) operand failed: BOPAlgo error, BRepCheck-invalid result, or no solid. The exception is `BooleanBuildError` (`op`, `operands`, `reason` of `tangent` / `coplanar` / `invalid_result` / `empty_result`), a subclass of `FeatureBuildError`. `tangent` / `coplanar` are a bounded-contact heuristic applied only when the Build is empty; an operand that fails BRepCheck stays `invalid_result`. Export writes no STEP. Offset one body, or change the profile so the faces are not tangent or coplanar. Native booleans still raise `FeatureBuildError`. Import it with `from kenforma import BooleanBuildError` or `from kenforma.export import BooleanBuildError`. There is no `kenforma.part.BooleanBuildError`.

`Feature {node.name!r} (kind={node.kind}) removed no material: the solid's volume is unchanged at {volume_after:.3f} mm3. Its cut tool does not reach the body — check the sketch plane, the cut direction and the depth.` in [kenforma/export/_step/evaluator.py](kenforma/export/_step/evaluator.py) (export warning; `check` does not see it). `kenforma check` exits 0. `export_step` warns, and the export still succeeds (`success=True`). It comes only from `cut_extrude`, a hollow `revolve`, and an import-only hollow `sweep`. It does not come from `part.difference`.

`Face {face.display_name!r} is not ACTIVE; was REMOVED by feature {by_feature!r}.` and `Face {face.display_name!r} is not ACTIVE; became INTERIOR (welded inside the solid) via feature {by_feature!r}.` in [kenforma/geometry/registry.py](kenforma/geometry/registry.py) (exception). The name is real, and a later feature consumed it or welded it inside. Dimension or fillet a face that is still on the outside, or move that feature above the one named in the message.

`Feature name {key!r} was not found. Names that resolve: {shown}.` in [kenforma/part/feature_names.py](kenforma/part/feature_names.py) (exception). The lookup name is not in the tree. Use one of the names in the message. A repeated name needs its `Name.occ_N` stem.

`SketchPoint(x, y) requires length Quantities (e.g. 0.0 * inch), got {type(val).__name__}.` in [kenforma/sketch/_entities_geom.py](kenforma/sketch/_entities_geom.py) (exception). A coordinate was a bare `0` or `float`. Write `0 * mm` or `0.0 * inch`.

`pythonocc-core is required for HLR projection.` in [kenforma/drawing/view/_hidden_line.py](kenforma/drawing/view/_hidden_line.py) (exception), and `pythonocc-core is required for STEP export.` in [kenforma/export/step.py](kenforma/export/step.py) (exception). A view or `export_step` ran without OpenCASCADE. Install `pythonocc-core` from conda-forge. `--list-faces` and a sheet with no view do not need it.

`Part.{op}: body {body!r} was not found. Bodies that resolve: {shown}.` and `Part.delete_body cannot delete the only body {body!r}; the part would have no solid.` in [kenforma/part/multibody.py](kenforma/part/multibody.py) (exception). `move_body` / `delete_body` / `split` / `intersect` named a body that is not live, or `delete_body` would leave no solid. Use a name from `part.named_bodies()`, or split or copy first. `'{name}': split plane does not intersect body {body!r}.` and `'{name}': intersect of {bodies} is empty. The bodies do not overlap.` in [kenforma/part/multibody.py](kenforma/part/multibody.py) (exception). Offset the plane through the body, or move a body so they overlap.
`Part.union needs at least two solid bodies.` in [kenforma/features/union.py](kenforma/features/union.py) (exception). `part.union` was called with fewer than two features. Pass both bodies. `merge=False` is a separate refusal in the same function: this slice builds one fused solid.
`Part.set_pose refuses a non-rigid transform (scale or shear). The linear block must satisfy ‖RᵀR − I‖∞ ≤ 1e-9 and det R > 0.` in [kenforma/part/__init__.py](kenforma/part/__init__.py) (exception). `Part.set_pose` was given a 4×4 that scales or shears. Pass a rigid transform (translation plus rotation), or use the six-Quantity form.

`{op_name} cannot move a fixed point: {name}. Remove sk.fixed_point({name}) or pass copy=True.` in [kenforma/sketch/transform.py](kenforma/sketch/transform.py) (exception). An in-place move, rotate, scale, or stretch named a point that is `sk.fixed_point`. Remove that constraint or pass `copy=True`.
`{op_name} cannot move {name}: it is pinned by a driving {expr.kind} dimension. Make the dimension driven, or pass copy=True.` in [kenforma/sketch/transform.py](kenforma/sketch/transform.py) (exception). A driving length, distance, radius, angle, length_ratio, or length_difference holds the point to unselected geometry. Make the dimension driven or pass `copy=True`.
`{op_name} cannot move {point.name}: it is an authored {role} of unselected arc {geom.name}. Select the arc or pass copy=True.` in [kenforma/sketch/transform.py](kenforma/sketch/transform.py) (exception). The moved point is an authored end of an arc that was not in the selection. Select the arc or pass `copy=True`.

## Examples

Teaching order. In the app, Run (F5) is `kenforma run`, Hour path is `kenforma tour`, Suggest dimensions… is `kenforma autodim`, and Export STEP… is `kenforma.export.export_step` (there is no STEP subcommand).

1. [examples/filleted_block.kenforma](examples/filleted_block.kenforma) — one extrude and a whole-face fillet.
2. [examples/chamfered_block.kenforma](examples/chamfered_block.kenforma) — the same shape of selector, as a 45° chamfer.
3. [examples/cut_plate.kenforma](examples/cut_plate.kenforma) — one through `cut_extrude`.
4. [examples/open_box.kenforma](examples/open_box.kenforma) — `part.shell` with the top open, then a fillet of two named edges.
5. [examples/first_hour.kenforma](examples/first_hour.kenforma) — a sketch on `Pad.top` via `plane_from_face`, then `part.union`.
6. [examples/gdt_pad.kenforma](examples/gdt_pad.kenforma) — datum letters on named faces.
7. [examples/bracket.kenforma](examples/bracket.kenforma) — constrained sketch, a through cut_extrude (Cut1) patterned with pattern_linear, datums A/B/C.
8. [drawings/bracket.kendraw](drawings/bracket.kendraw) — the sheet for that bracket. `kenforma draw` of this file needs OpenCASCADE.
## Known follow-ups

Left for their owners: the `kenforma draw` `--help` text still describes an early placeholder sheet, and the product wording those owners already track. This guide does not change the product.
