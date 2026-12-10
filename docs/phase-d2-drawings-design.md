# Phase D2 — Drawings — Design

**Status:** Design proposal. No code yet. This document is the design-first commit, mirroring Phase D1 Commit 0 (`e8f45fb`).
**Sponsor:** Parts need to ship to vendors as engineering drawings. Phase D2 produces the first end-to-end pipeline (`.kendraw` → `.svg`) for single-part orthographic views with linear dimensions. GD&T, multi-view layout, section/detail views, and PDF release output land in D3+.
**Effort estimate:** ~3 weeks across 9 reviewable commits (this design doc + 6 main code commits + Commits 3.5 and 3.6 face-binding follow-on).
**Prerequisites:** Phase D1 (named faces) ✅ done. Spikes 1 (TikZ), 2 (OCC HLR), 3 (named-face propagation) all ✅ done.

## What Phase D2 delivers

A new `kenforma.drawing` package with:

- **`Drawing`** — top-level container. One per `.kendraw` file. Holds the sheet, views, annotations, and (eventually) release info.
- **`Sheet`** — paper size, scale, projection convention, title-block template. Inch and metric size factories.
- **`OrthographicView`** — front / top / right / left / bottom / back / iso projection of a Part. Wraps the `HLRBRep_Algo` pipeline validated by Spike 2.
- **`LinearDimension`** — point-to-point dimension between two view-projected points, with explicit or default tolerance.
- **SVG backend** — the only backend in D2. Native, no external deps, fast. PDF / DXF / LaTeX land in D3+.
- **`.kendraw` file convention** — Python source, sibling to `.kenforma`, importing the part by relative path. Hash pinning is **draft mode only** in D2 (warn-and-update on mismatch); released mode lands in D6 when revision blocks and DXF do.

After Phase D2:

```python
# drawings/bracket.kendraw
from kenforma.drawing import Drawing, Sheet
from kenforma.drawing.view       import OrthographicView
from kenforma.drawing.annotation import LinearDimension
from kenforma.drawing.annotation.tolerance import LimitTol

d = Drawing(sheet=Sheet.B(scale='1:1', projection='third_angle'))

part = d.load_part(__file__, '../examples/bracket.kenforma')

top = d.view(OrthographicView(part, projection='top', pos=(50, 100)))

d.annotate(LinearDimension(
    from_     = top.endpoint(part.named_face('Boss1.side_0'), at='start'),
    to_       = top.endpoint(part.named_face('Boss1.side_0'), at='end'),
    tolerance = LimitTol(plus=0.005, minus=0.005),
    pos       = (50, 80),
))

d.export('bracket.svg')
```

```bash
$ kenforma draw drawings/bracket.kendraw
Wrote drawings/bracket.svg
```

What Phase D2 explicitly does **not** deliver:

- GD&T (D5)
- LaTeX/TikZ output (D5)
- Section / detail / auxiliary views (D3)
- Radial / diametral / angular / ordinate / baseline dimensions (D3)
- Hidden-line treatment in SVG output beyond what Spike 2 already does (D3 refines)
- Auto-dimensioning (D4)
- PDF release output (D3 via reportlab)
- DXF export (D6)
- Released-mode hash pinning + revision blocks (D6)
- The drawing-relevant geometry hash (D6)
- Auto-layout of views or annotations (always-explicit `pos=...` in D2)
- A native GUI for drawing authoring (the kenforma GUI gets a drawing preview panel
  in a follow-on; D2 is file-driven)

## Where this fits in the bigger picture

Phase D2 is the smallest end-to-end deliverable that proves the architecture. After D2:

- The `.kendraw` file format is in production use.
- The `Drawing` object model is shaken out against real parts.
- The SVG backend is the always-available preview path.
- The view ↔ named-face binding works for real annotations.

D3 adds the other view types and dimension flavors. D4 adds AI-assisted dimensioning. D5 adds GD&T and LaTeX. D6 adds DXF, release controls, and BOMs. None of those phases redesigns D2's data model; they extend it.

## Design decisions resolved here

### A. Sibling `.kendraw` files (locked)

A drawing lives in a separate file from its part. `drawings/bracket.kendraw` is the sibling of `examples/bracket.kenforma`.

Rationale recapped from the architecture doc:

1. Drawings have a different lifecycle than the model. A drawing gets released with a revision letter; a model is edited day-to-day. Mixing them conflates two change-control regimes.
2. Drawings are signed off by people who don't touch the model. Manufacturing reviews drawings; design reviews models. The artifacts need separate addressability.
3. A part may have multiple drawings — detail, assembly, fabrication — used in different contexts.
4. The three-hash pinning mechanism wants a separate file. You can't pin "the version of yourself you reference" from inside the same file.

Reconsidered after named faces shipped: named faces make references stable across part edits, which weakens one *implicit* argument for separation (drawings won't break on every edit). But the explicit arguments above are about engineering controls, not reference stability. They survive intact. Sibling is correct.

### B. SVG backend only in D2 (locked)

The architecture doc specifies two backends — SVG for authoring, LaTeX/TikZ for release. D2 ships only SVG. Reasons:

1. SVG is the always-available preview path. LaTeX needs TeX Live as a runtime dependency; SVG needs nothing. Authoring should work on a fresh kenforma install.
2. Spike 2 already produces SVG. The pipeline is validated.
3. Putting LaTeX behind SVG forces the internal `Drawing` model to be backend-agnostic from day one — and we can defer the entire TikZ Y14.5 library work to D5 where it belongs.

PDF arrives in D3 via reportlab (no LaTeX dependency). LaTeX/TikZ arrives in D5 as the release path.

### C. Always-explicit view and annotation positions (locked)

Every view has a `pos=(x_mm, y_mm)`. Every annotation has a `pos=...` or is anchored to a view+geometry pair that computes its own position. No auto-layout in D2.

Auto-layout is famously hard. Commercial CAD struggles with it. Starting explicit means we ship a working drawing pipeline in 3 weeks; auto-layout can land later as an opt-in `Sheet.auto_layout_views()` once we know what good layout looks like for real parts.

### D. Hash pinning is warn-and-update in D2 (locked)

The full three-hash protocol (architecture doc §"Revision pinning") needs:
- Geometry hash → canonical-form serialization → its own design doc.
- Drawing-relevant geometry hash → walking the annotation graph → D6.
- Released vs draft mode → release blocks → D6.

None of that is required to produce SVG previews. D2 implements only:

- The `git_ref`, `file_hash`, `geometry_hash` keyword arguments on `Drawing.load_part` are accepted but only `file_hash` is checked.
- A mismatch on `file_hash` logs a warning and updates the pin in-place (writes the new value back into the `.kendraw` file). Same behavior as draft mode in the full design.
- `git_ref` and `geometry_hash` are stored verbatim, not validated.

This is sufficient for "Andrew updates a part, re-runs the drawing, the drawing re-renders against the new part and the pin moves." The chain-of-custody enforcement is D6 work.

### E. Drawing storage location (locked, from architecture doc)

The architecture doc commits to `drawings/` sibling to `examples/`. Each `.kenforma` has a matching `.kendraw` of the same stem when one exists:

```
examples/bracket.kenforma
drawings/bracket.kendraw
```

`Drawing.load_part` resolves the part path **relative to the .kendraw file's directory** by default. Absolute paths and (eventually) `git+https://...` URLs are escape hatches for cross-repo work.

### F. Sheet sizes (locked, from architecture doc)

Both Y14.1 inch (`Sheet.A()` through `Sheet.E()`) and Y14.1M metric (`Sheet.A4()` through `Sheet.A0()`). `Sheet.custom(width, height)` for anything else. Default size is **B** (11" × 17") — large enough for typical small parts, small enough to print on common office printers.

Internal coordinates: **millimeters** regardless of sheet size. Inch sheets convert at construction. Mixing coordinate systems on every dimension is a footgun; the data model picks one and uses it consistently.

### G. Projection convention (locked)

`third_angle` (US/ASME default) and `first_angle` (ISO/European). Default `third_angle`. Affects:

1. Where standard views sit on the sheet by convention (top above front in third-angle; below in first-angle). D2 ignores this — positions are explicit.
2. The projection symbol drawn in the title block.

In D2, projection convention only sets the title-block symbol. D3 considers it for auto-layout.

### H. Tolerance handling (locked, from architecture doc)

Every `LinearDimension` accepts a `tolerance=` argument. Where omitted, `Drawing.default_tolerance` applies (default: `LimitTol(plus=0.005, minus=0.005)`).

D2 ships three tolerance types — `LimitTol(plus, minus)`, `BilateralTol(value)` (shortcut for ±value), `UnilateralTol(plus_only=...)` or `UnilateralTol(minus_only=...)`. Phase D3 adds more rendering nuance; D5 ties them into GD&T.

A warning at export time lists every dimension that used the default tolerance. This is what the architecture doc calls out as "warning-emitting fallback" — surfaces the implicit choices before they ship.

Y14.5's "decimal-places-imply-precision" rule is **not** enforced. Formatting is independent of tolerance. The user states tolerance explicitly.

### I. Tangent / smooth edges (deferred)

Spike 2 found that smooth tangent edges (cylinder ↔ cone transitions in pipe_reducer) classify as `_sharp` rather than `_smooth` in HLR output. The fix is `GeomAbs_G1` continuity hints set during STEP export, which is D1 Commit 4e — deferred. D2 inherits the current behavior: tangent edges render as visible-sharp (solid lines) rather than the visible-smooth (thin) treatment Y14.2 specifies.

This is a styling refinement, not a correctness issue. Closing 4e in parallel with D2 work would fix it; not blocking otherwise.

### J. Title block (in D2, minimal)

A literal SVG template with named slots for fields. Phase D2 ships one template, Y14.1-flavored:

- Sheet size / scale / projection convention
- Part name, drawing number, revision letter (None / blank in D2 — D6 wires revisions)
- Author, date
- Customer (a configurable default; per-Drawing override)
- Material, classification (read from the Part)

The template is one file at `kenforma/drawing/layout/title_block_y14_1.svg.template` with `{{slot_name}}` Mustache-style placeholders. A custom template can be passed via `Sheet(title_block=Path('custom.svg.template'))`. Adding a second built-in template (ISO style) is D5 work.

## Where D2 sits relative to the architecture doc's module layout

The architecture doc proposes:

```
kenforma/drawing/
  document.py        ← Drawing
  sheet.py           ← Sheet
  release.py         ← ReleaseInfo, hash checking          [D6]
  view/
    orthographic.py  ← top/front/right/iso projection
    section.py       ← section view through cutting plane  [D3]
    detail.py        ← zoomed detail with source-region    [D3]
    auxiliary.py     ← perpendicular-to-face projection    [D3]
    _hidden_line.py  ← HLRBRep_Algo wrapper
  annotation/
    dimension.py     ← Linear (D2), others                 [Linear in D2; rest D3]
    tolerance.py     ← LimitTol, BilateralTol, UnilateralTol
    gdt.py           ← FeatureControlFrame, datums         [D5]
    note.py          ← Notes, surface finish, weld symbols [D3+]
  autodim/                                                  [D4]
  layout/
    _placement.py    ← view placement                       [D2: explicit only]
    _leader.py       ← leader routing                       [D3]
    title_block.py   ← template engine
  backend/
    svg.py           ← SVG (D2)
    latex.py         ← TikZ                                 [D5]
    dxf.py           ← DXF via ezdxf                        [D6]
    _backend_base.py ← BackendBase ABC
```

D2 lands:

```
kenforma/drawing/
  __init__.py
  document.py
  sheet.py
  view/
    __init__.py
    orthographic.py
    _hidden_line.py
  annotation/
    __init__.py
    dimension.py
    tolerance.py
  layout/
    __init__.py
    title_block.py
    title_block_y14_1.svg.template
  backend/
    __init__.py
    _backend_base.py
    svg.py
```

The empty subpackages for `autodim`, `release.py`, `annotation/gdt.py`, etc. are **not** created in D2 — they arrive when their phase ships. Stubbing them invites premature commitment.

## Data model

The internal representation that both the SVG backend and (eventually) the LaTeX/TikZ backend consume.

### Drawing

```python
@dataclass
class Drawing:
    sheet: Sheet
    views: list[View]                        # OrthographicView in D2
    annotations: list[Annotation]            # LinearDimension in D2
    part_refs: list[PartRef]                 # parts referenced, with pins
    default_tolerance: Tolerance = LimitTol(plus=0.005, minus=0.005)
    metadata: DrawingMetadata                # author, date, customer, notes
    release_info: Optional[ReleaseInfo] = None    # always None in D2

    def view(self, v: View) -> View: ...
    def annotate(self, a: Annotation) -> None: ...
    def export(self, path: str | Path, *, backend: str = 'svg') -> None: ...
```

### Sheet

```python
@dataclass(frozen=True)
class Sheet:
    width_mm: float
    height_mm: float
    scale: str = '1:1'                       # display scale
    projection: str = 'third_angle'          # or 'first_angle'
    title_block: Path = DEFAULT_Y14_1_TEMPLATE
    title_block_slot_overrides: dict[str, str] = field(default_factory=dict)

    # Factories — inch
    @staticmethod
    def A() -> Sheet: ...   # 8.5 × 11
    @staticmethod
    def B() -> Sheet: ...   # 11 × 17
    @staticmethod
    def C() -> Sheet: ...   # 17 × 22
    @staticmethod
    def D() -> Sheet: ...   # 22 × 34
    @staticmethod
    def E() -> Sheet: ...   # 34 × 44

    # Factories — metric (Y14.1M)
    @staticmethod
    def A4() -> Sheet: ...  # 210 × 297
    @staticmethod
    def A3() -> Sheet: ...  # 297 × 420
    @staticmethod
    def A2() -> Sheet: ...  # 420 × 594
    @staticmethod
    def A1() -> Sheet: ...  # 594 × 841
    @staticmethod
    def A0() -> Sheet: ...  # 841 × 1189

    @staticmethod
    def custom(width_mm: float, height_mm: float) -> Sheet: ...
```

Scale is a string `'1:1'`, `'1:2'`, `'2:1'`, etc. Parsed at render time. Numeric ratios accepted as a fallback (`scale=0.5`).

### View

```python
class View(ABC):
    part: Part
    pos: tuple[float, float]    # sheet-relative mm from lower-left
    scale: Optional[float]      # overrides Drawing.sheet.scale if set

    @abstractmethod
    def render(self, backend: Backend) -> None: ...

    @abstractmethod
    def endpoint(self, geom_ref, at: str = 'center') -> ViewPoint:
        """Project a 3D geometric reference (NamedFace / NamedEdge) into
        this view's 2D coordinate system. ``at`` selects which point on
        the geometry: 'start' / 'end' / 'center' for edges, 'centroid' /
        'corner_<i>' for faces."""
```

```python
@dataclass
class OrthographicView(View):
    projection: str    # 'front' / 'top' / 'right' / 'left' / 'bottom' / 'back' / 'iso'
    look_dir: tuple[float, float, float] = None  # computed from projection if None

    # Cached HLR results (populated lazily on first render or first endpoint() call)
    _hidden_line_data: Optional[HiddenLineData] = None

    # Standard view → camera direction map (third-angle defaults).
    # All directions are unit vectors pointing toward the part from the
    # viewer; HLR projects along this direction.
    # Live table as of 2026-09-27 (FreeCAD/NX/Fusion Z-up). The
    # 2026-09-07 sketch had the opposite horizontal looks. See
    # docs/drawings-view-convention.md.
    PROJECTION_DIRECTIONS = {
        'front':  (0, +1,  0),
        'back':   (0, -1,  0),
        'top':    (0,  0, -1),
        'bottom': (0,  0, +1),
        'right':  (-1, 0,  0),
        'left':   (+1, 0,  0),
        'iso':    (-0.5774, +0.5774, -0.5774),   # (-1,+1,-1) / √3
    }
```

### HiddenLineData

The output of running `HLRBRep_Algo`. Defined verbatim as Spike 2 produces it, just lifted out of the spike script into production code:

```python
@dataclass
class HiddenLineData:
    visible_sharp:  list[Polyline]
    visible_smooth: list[Polyline]
    visible_outline: list[Polyline]
    hidden_sharp:   list[Polyline]
    hidden_smooth:  list[Polyline]

    # Bookkeeping so endpoint() can resolve named-face refs into 2D points
    face_to_polylines: dict[NamedFace, list[Polyline]]
    edge_endpoints:    dict[NamedEdge, tuple[Point2D, Point2D]]
```

`Polyline = list[Point2D]`. `Point2D = tuple[float, float]` (sheet mm).

The `face_to_polylines` and `edge_endpoints` maps are the **new** work beyond Spike 2 — they're what makes `view.endpoint(part.named_face('mounting'))` work. Spike 2 just rendered the categories; D2's `_hidden_line.py` also threads named-face metadata through the HLR output so the projection retains its symbolic identity.

This is the named-face-to-projected-geometry binding the architecture doc keeps mentioning. It's the technical core of D2.

### Annotation

```python
class Annotation(ABC):
    @abstractmethod
    def render(self, backend: Backend, drawing: Drawing) -> None: ...

@dataclass
class LinearDimension(Annotation):
    from_: ViewPoint                # output of view.endpoint(...)
    to_:   ViewPoint
    pos:   tuple[float, float]      # where the dimension text sits, sheet mm
    tolerance: Optional[Tolerance] = None  # defaults to Drawing.default_tolerance
    precision: int = 3                     # decimal places in the displayed value
    units: str = 'inherit'                 # 'inherit' / 'inch' / 'mm'
```

`ViewPoint` is a frozen dataclass `(view, geom_ref, at)` so the dimension's geometric meaning is preserved separately from its rendered position. Drawing-relevant hashing (D6) walks these refs.

### Tolerance

```python
class Tolerance(ABC):
    @abstractmethod
    def render_suffix(self, value: float) -> str: ...

@dataclass(frozen=True)
class LimitTol(Tolerance):
    plus:  float
    minus: float   # positive number; the rendered text uses '-minus'

@dataclass(frozen=True)
class BilateralTol(Tolerance):
    value: float   # ±value

@dataclass(frozen=True)
class UnilateralTol(Tolerance):
    plus_only:  Optional[float] = None
    minus_only: Optional[float] = None
```

### PartRef

```python
@dataclass
class PartRef:
    path:          Path             # relative to .kendraw file
    git_ref:       Optional[str] = None
    file_hash:     Optional[str] = None
    geometry_hash: Optional[str] = None
    part:          Part = None      # populated by load_part()
```

In D2, only `file_hash` is checked; `git_ref` and `geometry_hash` are stored verbatim.

## Author-facing API

The `.kendraw` file is Python. The runner imports it, runs the module, expects a top-level `__drawing__` (or `d`) symbol exposing a `Drawing` object.

```python
# drawings/bracket.kendraw
from kenforma.drawing import Drawing, Sheet
from kenforma.drawing.view       import OrthographicView
from kenforma.drawing.annotation import LinearDimension
from kenforma.drawing.annotation.tolerance import LimitTol

d = Drawing(sheet=Sheet.B(scale='1:1'))

part = d.load_part(__file__, '../examples/bracket.kenforma')

top   = d.view(OrthographicView(part, projection='top',   pos=( 50, 200)))
front = d.view(OrthographicView(part, projection='front', pos=( 50, 100)))
right = d.view(OrthographicView(part, projection='right', pos=(200, 100)))

# Linear dimension between two named-face endpoints on the top view
d.annotate(LinearDimension(
    from_     = top.endpoint(part.named_face('Boss1.side_3'), at='center'),
    to_       = top.endpoint(part.named_face('Boss1.side_1'), at='center'),
    tolerance = LimitTol(plus=0.005, minus=0.005),
    pos       = (130, 180),
))

# A second dimension on the front view
d.annotate(LinearDimension(
    from_     = front.endpoint(part.named_face('Boss1.top'),    at='center'),
    to_       = front.endpoint(part.named_face('Boss1.bottom'), at='center'),
    tolerance = LimitTol(plus=0.005, minus=0.005),
    pos       = (40, 130),
))

d.export('bracket.svg')
```

Running it:

```
$ kenforma draw drawings/bracket.kendraw
Wrote drawings/bracket.svg
Warning: 0 dimensions used Drawing.default_tolerance
```

The runner lives at `kenforma/drawing/_runner.py` and registers a `draw` subcommand on the existing `kenforma` CLI parser in `kenforma/runner.py`. Mirrors how `check` and `run` work.

### Open API question: how does the user pick a face on a view?

Three forms work and may all want to exist:

1. **By projected geometry** — `top.endpoint(part.named_face('Boss1.side_3'), at='center')`. Symbolic, stable. The primary form.
2. **By view-local edge name** — `top.edge('bottom_left')`. Convenient for "the leftmost vertical edge in this view." Requires D2 to derive view-local names from the projected geometry. Possible but adds surface area.
3. **By raw projected point** — `top.point((10.0, 20.5))`. An escape hatch. Always available; not the primary form.

D2 ships form 1 only. Form 2 is D3 work once we know which view-local names are common enough to standardize. Form 3 is one line on `View` and lands in D2 for the cases where 1 isn't expressive enough yet.

### Loader semantics

```python
def Drawing.load_part(
    self,
    caller_file:   str,           # always __file__ from the .kendraw
    path:          str | Path,    # path to the .kenforma, relative to caller_file
    *,
    git_ref:       Optional[str] = None,
    file_hash:     Optional[str] = None,
    geometry_hash: Optional[str] = None,
) -> Part:
```

The loader:

1. Resolves `path` relative to `Path(caller_file).parent`. Absolute `path` values bypass the resolution.
2. Reads the `.kenforma` source.
3. Computes SHA-256 of the source. If `file_hash` was passed and doesn't match, logs a warning and rewrites `caller_file` in place to update the hash. A trailing comment is added on the rewritten line ("# auto-updated YYYY-MM-DD").
4. Executes the `.kenforma` source. Same machinery as the existing `kenforma run` (`kenforma.units.execute_kenforma_source`).
5. Registers a `PartRef` on the Drawing (`self.part_refs.append(...)`).
6. Returns the resulting `Part`.

`git_ref` and `geometry_hash` are accepted but only stored, not validated. The full validation lands in D6.

**Why instance method rather than `@staticmethod`:** the loader needs to register a `PartRef` on the calling Drawing so the export pipeline can audit which parts the drawing references and what their pins say. A staticmethod returning `(Part, PartRef)` is the obvious alternative, but the call site reads `part, ref = Drawing.load_part(...)` which leaks the PartRef bookkeeping into user code. Instance form keeps the user's call clean — they get the Part; the Drawing remembers the rest.

**Why explicit `caller_file` rather than `sys._getframe` magic:** the magic form is prettier at the call site but fails silently if the user wraps `load_part` in a helper — the frame ends up pointing at the helper, not the `.kendraw`. The explicit form costs one token at the call site (`__file__`) in exchange for a function whose behavior doesn't depend on its caller's stack shape. Decision worth its own line: honest over pretty when the failure mode is structural.

### CLI entrypoint

```
kenforma draw drawings/bracket.kendraw
  [--out drawings/bracket.svg]      # defaults to <stem>.svg next to .kendraw
  [--backend svg]                   # only svg in D2
  [--no-update-pins]                # treat file-hash mismatches as errors
```

The `draw` subcommand sits alongside the existing `check` and `run` subcommands on the single `kenforma` binary. This wasn't the original plan in the design doc (which proposed a separate `kenforma-draw` binary), but reading `kenforma/runner.py` shows the existing convention is one binary with subcommands. Adding a third subcommand is a smaller diff and a smaller surface than registering a second binary.

## Implementation order

Nine commits total (this design doc + 6 main code commits + Commits 3.5 and 3.6 face-binding follow-on), ~one per session except 3 and 5 which are larger. Each leaves the suite green. The suite grows by ~150-200 tests across the code commits.

### Commit 0 — Design doc

This file. No code. Push the design; let it settle for half a beat; then move on. Same pattern as D1 Commit 0 (`e8f45fb`).

### Commit 1 — Sheet, Drawing, PartRef, tolerance, data-model scaffolding

Pure data types. No projection, no rendering yet.

- `kenforma/drawing/__init__.py` — public exports
- `kenforma/drawing/document.py` — `Drawing`, `DrawingMetadata`, `PartRef`
- `kenforma/drawing/sheet.py` — `Sheet` + factories (A-E inch, A0-A4 metric, custom)
- `kenforma/drawing/annotation/tolerance.py` — `Tolerance`, `LimitTol`, `BilateralTol`, `UnilateralTol`
- `tests/test_drawing_sheet.py` — sheet sizes, scale parsing, projection options
- `tests/test_drawing_tolerance.py` — tolerance arithmetic, suffix formatting
- `tests/test_drawing_document.py` — Drawing construction, view/annotation list management (no projection yet — registers a mock View)

~300 lines code + ~250 lines tests. Pure Python, no OCC, no SVG output.

### Commit 2 — `load_part` loader + `.kendraw` runner skeleton

The author-facing entry point lands before there's anything to render. This lets us validate the file format and the loader semantics in isolation.

- `kenforma/drawing/document.py` — `Drawing.load_part` (resolution, hash check, source rewrite on mismatch)
- `kenforma/drawing/_runner.py` — runs a `.kendraw` file, expects `__drawing__` or `d` at module top level
- `kenforma/runner.py` — adds a `draw` subcommand to the existing `kenforma` CLI parser (alongside `check` and `run`)
- `tests/test_drawing_loader.py` — relative path resolution, hash match/mismatch with file rewrite, missing file errors

A trivial drawing that uses only `d = Drawing(sheet=Sheet.B())` and `d.export('foo.svg')` (no views) runs end-to-end. `.svg` output is just the sheet outline + title block at this point.

~200 lines code + ~200 lines tests.

### Commit 3 — Hidden-line projection production code

Spike 2 lifted into production. The largest commit. **Lands with R1 partial — see Commit 3.5.**

- `kenforma/drawing/view/_hidden_line.py` — wraps `HLRBRep_Algo`, returns `HiddenLineData` with the named-face binding maps. Lazy OCC import; pure-Python tests for the data structures use synthetic `HiddenLineData` objects.
- `kenforma/drawing/view/__init__.py`
- `kenforma/drawing/view/orthographic.py` — `OrthographicView`, `View.endpoint`, `ViewPoint`
- `tests/test_drawing_view_orthographic.py` — view construction, projection direction logic, endpoint resolution on synthetic data
- `tests/test_drawing_view_occ.py` — end-to-end against shipped STEP exports; OCC-gated via `pytest.importorskip`

The `face_to_polylines` and `edge_endpoints` maps are the new technical work. The strategy:

1. STEP export already attaches face-name metadata (Phase D1 + the 4e migration when it lands; for now, the binding is via OCC's internal face indexing matched against `Part._face_registry`).
2. `HLRBRep_Algo` reports per-edge provenance — it knows which input face(s) each projected edge came from.
3. We walk that provenance, look up the names from the input shape, and tag each output polyline with its named face / edge.

Open question: until 4e (STEPCAFControl_Writer) lands, do we read from the OCC `TopoDS_Shape` directly (skipping STEP roundtrip)? That's cleaner — we have the `Part` object in memory, so we can ask its STEP exporter for the shape without serializing to disk. Yes — `view.endpoint` operates on the in-memory `TopoDS_Shape` returned by the STEP-export machinery, not on a re-read `.step` file. STEP reading stays in the spike. Production reads from the live OCC shape.

~500 lines code + ~400 lines tests.

### Commit 3.5 — Face-binding pass (first attempt, per-source overloads)

The face-binding work split from Commit 3 so it could be implemented and validated independently against pythonocc 7.9.3 rather than blocking the rest of D2.

**Approach (turned out not to work):** `HLRBRep_HLRToShape` documents per-source-shape overloads (`VCompound(S)`, etc.) that should return only the projected edges produced by a given source shape `S`. Implemented the binding using these overloads. On Andrew's local pythonocc 7.9.3 run, every shipped part returned empty `face_to_polylines` despite producing visible polylines correctly.

- `kenforma/drawing/view/_hidden_line.py` — `_extract_and_bind` rewritten to make per-face `*Compound(face)` calls, tagging each polyline with its NamedFace. Final no-filter sweep picks up anything missed; polyline-key dedup prevents double-counting.
- `tests/test_drawing_view_occ.py` — strengthened tests asserting non-empty face binding.

~100 lines. Set up the test bed; did not actually populate face_to_polylines on Andrew's pythonocc 7.9.3.

### Commit 3.6 — Face-binding via 2D coordinate matching (the working strategy)

Triaged the 3.5 failure with `spikes/drawings/diagnose_face_binding.py`: per-source HLR overloads are wrapped in pythonocc 7.9.3 but no-op (50 successful calls, zero edges returned). Replaced the strategy with 2D coordinate matching.

- `kenforma/drawing/view/_hidden_line.py`:
  - `_run_hlr` now returns `(hlr_to_shape, projector)` so the binder can reuse the projector
  - `_project_face_bboxes` — projects each input face's 3D bbox corners through the projector to get a 2D bbox, returning (named_face, xmin, ymin, xmax, ymax, cx, cy) tuples
  - `_project_point` — three-fallback OCC API path for projecting a `gp_Pnt`
  - `_bin_polyline_to_face` — for each polyline midpoint, finds containing face bboxes, picks smallest-area first then closest-center
  - `_extract_and_bind` — pull no-arg category methods, then bin each polyline

The smaller-area tiebreaker is important: nested geometry (a hole face inside a plate face) has overlapping bboxes, and we want the more specific match.

~150 lines new code, replacing the failed Commit 3.5 implementation (which used the broken per-source overloads). Tests from 3.5 unchanged — same assertions, just now they pass.

### Commit 4 — SVG backend + title block

- `kenforma/drawing/backend/_backend_base.py` — `Backend` ABC with `begin_drawing`, `render_sheet`, `render_view`, `render_annotation`, `finalize`
- `kenforma/drawing/backend/svg.py` — concrete SVG implementation. Hand-written SVG strings; same approach as Spike 2's `emit_svg`. Line styling per Y14.2 (visible thick, hidden thin dashed, outline heavy).
- `kenforma/drawing/layout/title_block.py` — template engine. Simple `{{slot}}` substitution. Strips unfilled slots silently.
- `kenforma/drawing/layout/title_block_y14_1.svg.template` — the default template
- `kenforma/drawing/layout/__init__.py`
- `tests/test_drawing_backend_svg.py` — visual regression against known-good SVG strings for a hand-built `Drawing`
- `tests/test_drawing_title_block.py` — slot filling, missing-slot handling, custom-template loading

The Y14.2 line weights from Spike 2's polish commit (`c436d26`): ~1.4 px visible, 1.0 px hidden, dash `'6 3'` for hidden. Codify in `kenforma/drawing/backend/_styles.py`.

~400 lines code + ~300 lines tests.

### Commit 5 — Linear dimension rendering

- `kenforma/drawing/annotation/__init__.py`
- `kenforma/drawing/annotation/dimension.py` — `LinearDimension`, value computation, leader-line geometry
- SVG backend additions for arrowheads, extension lines, dimension lines per Y14.2
- `tests/test_drawing_annotation_dimension.py` — value computation (correct distance, correct units), tolerance suffix formatting, default-tolerance warning surfacing
- `tests/test_drawing_dimension_render.py` — visual regression on SVG output

This is where Y14.2 dimensioning starts to bite. The pieces of a linear dimension per Y14.2:

```
       ←─────── 6.250 ±0.005 ──────→
     │                              │
     │   ← extension line gap       │
     │   ┌──────────────────┐       │
     │   │                  │       │   ← actual feature
     │   └──────────────────┘       │
     │                              │
     ●                              ●   ← endpoints in view coords
```

D2 lays this out deterministically given the two endpoints + the dimension's `pos`. The `pos` is the midpoint of the dimension line; the leaders connect to the endpoints with a small gap. The arrowheads are 3 mm at 30°. Magic numbers go in `_styles.py`.

Tolerance rendering: limit (`6.250 +0.005 / -0.005`), bilateral (`6.250 ±0.005`), unilateral (`6.250 +0.005 / -0`). Standard Y14.5 forms.

~400 lines code + ~250 lines tests.

### Commit 6 — End-to-end integration + first real `.kendraw`

- `drawings/bracket.kendraw` — the first real drawing. Top + front view, four linear dimensions referencing named faces.
- `drawings/coffee_mug.kendraw` — second target, exercises the same pipeline on a different part.
- `tests/test_drawing_examples.py` — re-runs every `.kendraw` in `drawings/`, verifies SVG output is non-empty and well-formed, asserts the file-hash pin is up to date.
- Update `docs/drawings-architecture.md` Phase D2 status to ✅ Done.
- Update `skills/kenforma-author/SKILL.md` (or its drawing-counterpart) to mention `.kendraw` files.

~150 lines code (mostly example `.kendraw` files) + ~100 lines tests.

### Total

~1950 lines code + ~1500 lines tests across 6 commits. Roughly the same size as D1.

## Test strategy

D1's pattern carries forward:

- **Per-class unit tests** in `tests/test_drawing_*.py`. Pure-Python, no OCC.
- **OCC integration tests** in `tests/test_drawing_view_occ.py`, skipping when pythonocc isn't installed (`pytest.importorskip('OCC')`).
- **SVG visual regression** in `tests/test_drawing_backend_svg.py`. Hand-crafted reference SVGs checked into `tests/fixtures/drawings/`. Comparison is on a canonicalized form (strip whitespace, normalize float precision to 4 decimal places).
- **End-to-end** in `tests/test_drawing_examples.py`. Runs every `.kendraw` in `drawings/`, asserts SVG output exists and parses as valid XML.

The existing 1113 tests stay green. D2 grows the suite by ~150-200 tests across the six commits.

Visual regression deserves a note. Pixel-diffing SVG is brittle (font hinting, subpixel rendering). We compare the **SVG source as text**, not as rendered raster. Floating-point coordinates are rounded to 4 decimal places before comparison; that's tight enough to catch real changes and loose enough to ignore numerical jitter from OCC.

## Risk register

**R1. Named-face → projected-edge binding is harder than Spike 2 makes it look.** *Resolved (Commits 3.5 + 3.6).*

Spike 2 just rendered the categories from the HLR output. It didn't preserve face provenance through the projection. The production code needs to know which input face each projected polyline came from.

**Commit 3.5 attempt (didn't work):** OCCT documents per-source-shape overloads of `HLRBRep_HLRToShape`'s category methods (`VCompound(S)` etc.) that should return only the projected edges from source-3D-shape `S`. I implemented the binding using these overloads. On Andrew's local pythonocc 7.9.3 run, the OCC tests reported empty `face_to_polylines` on every shipped part — visible polylines were present, bboxes were sensible, but binding was empty.

**Triage via `spikes/drawings/diagnose_face_binding.py`:** the per-source overloads are wrapped in pythonocc 7.9.3 but functionally **no-op** — 50 successful calls (one per face × category) across the bracket, all returning zero edges. The overload exists; the implementation doesn't filter. The no-arg form works fine (it's how we get the visible polylines in the first place).

**Commit 3.6 resolution: 2D coordinate matching.** For each input face, project its 3D bounding box corners through the same `HLRAlgo_Projector` used during HLR to get a 2D projected bbox. For each output polyline, compute its 2D midpoint and bin it into the face whose 2D bbox contains the midpoint. Ties (overlapping bboxes, common for nested geometry) break by smaller area first (more specific containment, e.g. a hole face inside a plate face wins), then by closest bbox center.

Robust, fast (no HLR re-run; just bbox arithmetic), uses only stable OCC API. Edges that don't bind end up in the category lists without a face ref — drawing stays complete.

Implementation in `kenforma/drawing/view/_hidden_line.py`: `_project_face_bboxes`, `_project_point` (with three OCC API-path fallbacks for `HLRAlgo_Projector`), `_bin_polyline_to_face`. The no-arg category methods feed `_extract_and_bind`, which calls the binder.

Andrew validates via the same `test_drawing_view_occ.py` tests that motivated the rework: `TestOrthographicViewEndToEnd::test_face_binding_works_on_every_shipped_part` (parametrized over bracket, coffee_mug, pipe_reducer, b165_flange).

**R2. `Drawing.load_part` caller-file detection.** *Resolved: explicit `__file__` argument.*

Considered two options at the API surface:
1. Magic: `Drawing.load_part('../examples/bracket.kenforma')` with `sys._getframe(1).f_code.co_filename` to recover the caller's file. Pretty, but silently breaks if a user wraps `load_part` in a helper — the frame points at the helper, not the `.kendraw`.
2. Explicit: `Drawing.load_part(__file__, '../examples/bracket.kenforma')`. Adds one token at the call site, but has no caller-stack dependency.

Decision: option 2. The structural failure mode of option 1 — silent breakage on wrapping — isn't worth saving one token. Documented in "Loader semantics" above.

**R3. View-pos coordinate origin convention is contentious.**

Engineering drawing convention puts (0,0) at the lower-left. SVG puts (0,0) at the upper-left with Y growing down. D2 uses **engineering convention** internally (lower-left origin, Y up) and the SVG backend flips at render time. This is the right convention because every Y14.x reference document uses it; flipping at the backend boundary is one line of code.

**R4. Backwards compatibility of file-hash autorewrite.**

Drawing.load_part rewriting the `.kendraw` source to update a stale hash is convenient but surprising. Mitigation: log a clear `WARNING` line with both the old and new hash, and write a comment in the rewritten line ("# auto-updated 2026-05-15"). The `--no-update-pins` CLI flag is the escape hatch for users who want strict mode.

**R5. Spike 2's smooth-edge classification gap.**

Tangent edges classify as `_sharp` not `_smooth` in current HLR output (the `vsm=0` finding from Spike 2). Production drawings will render tangent edges as solid lines. The fix is D1 Commit 4e (`GeomAbs_G1` continuity hints during STEP export). Mitigation: not blocking, just slightly wrong styling on pipe_reducer and similar parts. Address by closing 4e in parallel with D2 work if time allows.

**R6. Console-script convention.** *Resolved: `draw` subcommand on the existing `kenforma` binary.*

Original plan was `kenforma-draw` as a second console script. Reading `kenforma/runner.py` revealed the existing convention is one binary (`kenforma`) with subcommands (`check`, `run`). Adding `draw` as a third subcommand matches that convention exactly. No `setup.py` change needed since the binary is already registered; only the parser in `runner.py` grows.

## What "Phase D2 done" looks like

Six code commits landed on `main` (plus this design doc, 7 total). Suite at ~1250-1350 passing (up from 1113). Examples sweep still 25/26 (rocker_arm pre-existing). The shipped `.kendraw` files:

- `drawings/bracket.kendraw` produces a recognizable orthographic drawing of the bracket with top + front + right views and 3-4 linear dimensions referencing named faces.
- `drawings/coffee_mug.kendraw` similarly.

CLI works: `kenforma draw drawings/bracket.kendraw` produces `drawings/bracket.svg` in <1 second.

The `Drawing` data model is stable enough that D3 (more view types, more dimension types, PDF output) just adds classes without redesigning the core. The `Backend` ABC is stable enough that D5 (LaTeX/TikZ) just adds a new backend without redesigning the data model.

Phase D3 (multi-view layout + all dimension types + PDF output) can begin.

## Open questions deferred to subsequent design docs

- **Canonical-form serialization for the geometry hash.** Solver-determinism rules + face-registry canonicalization + B-rep topology summary. Own design doc; prerequisite for D6.
- **Drawing-as-data query API.** "List all GD&T tolerances tighter than 0.005 across the parts library." Emerges naturally once `.kendraw` files exist; design lands when the corpus is large enough that manual tracking hurts. Probably D6 or D7.
- ~~**`.kendraw` file persistence of view layout edits.** When the GUI lets the user drag a view, does the new position get rewritten back into the `.kendraw` source? Same mechanism as file-hash autorewrite. Decision waits on the GUI work.~~

  **Answered 2026-09-08 by the GUI work it was waiting on** — U1 item 6, PR #220, in `kenforma/ui/view_drag.py`. **Yes, it is written back**, and the file is the model rather than a second copy of it: a drop changes exactly one expression in the source and nothing in memory, and the sheet the user then sees is the re-run of the edited file. A drag that cannot be expressed as that one edit is refused with the reason rather than half-applied — a computed `pos`, a constant the file assigns twice, a sheet whose views did not each come from one `<drawing>.view(...)` call at module scope (`standard_layout('three_view')` makes three views from one call, so a view on screen cannot be matched to a call in the text).

  **Two corrections this answer makes to the paragraph above it.** "Same mechanism as file-hash autorewrite" is not what shipped: `_rewrite_hash_in_kendraw` (`drawing/document.py:987`) is a first-occurrence literal string replace, safe because a 64-char SHA is unique in a small file. A position is not, so the drag edit is an **AST splice** — `ast.parse`, locate the `pos` keyword or the module-scope constant it names, replace that node's source span — reusing `ui/mate_emit.py`'s constant-placement helpers rather than the drawing package's rewrite. And the question as written asked only *whether*; what shipped also decides *in what form*, which is the part still open.

  **And the form is answered too** — Andrew, 2026-09-08, recorded in `docs/decisions.md` and reaching this doc a few hours after the paragraph above was written, which had it as still open. The position is a **named constant at module scope** — `TOP_POS = (216.0, 180.0)` with `pos = TOP_POS` at the call site — **confirmed as shipped**, matching what U1 item 1 does for a distance mate and item 3 for a dragged dimension. All four shipped `.kendraw` drawings carry the literal at the call site today, so the first drag on each *promotes* it, and that promotion is the intended behaviour rather than a provisional one. So this entry has nothing left open in either half.

  **Nothing under `kenforma/drawing/` changed for it**, and no hook was needed: `view_drag.py` reads a `Drawing` for its view boxes and edits the text itself.
- **Multi-part drawings (assembly drawings).** A single drawing referencing several parts. Out of scope for D2; needs separate design once the single-part path is solid.
