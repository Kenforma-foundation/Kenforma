# Kenforma Design Reference

**Ken 剣 + Forma — "The blade that shapes"**  
GPU-native text-driven parametric CAD

---

---

## Table of Contents

1. [Architecture overview](#1-architecture-overview)
2. [The unit system](#2-the-unit-system)
3. [Explicit units — rules and pitfalls](#3-explicit-units--rules-and-pitfalls)
4. [Writing `.kenforma` files correctly](#4-writing-kenforma-files-correctly)
5. [Sketch submodule map](#5-sketch-submodule-map)
6. [SI internals convention](#6-si-internals-convention)
7. [Round 2 roadmap — superseded](#7-round-2-roadmap--superseded)

---

## 1. Architecture overview

```
.kenforma source
      │
      ▼
execute_kenforma_source()       ← compile() + exec() with the Kenforma
      │                            namespace. No AST rewriting.
      ├─► Part / Sketch / Constraints   (geometry kernel)
      ├─► ConstraintSolver (scipy CPU / JAX autodiff)
      ├─► StepExporter (pythonocc-core)
      └─► Drawing (kenforma.drawing → SVG / PDF)
```

Stack: Python DSL · Pint units · NumPy · SciPy and JAX (solver) ·
Qt6+QScintilla (UI) · OpenCASCADE/pythonocc-core (STEP and drawings) ·
CuPy (SDF evaluation) · reportlab (PDF).

---

## 2. The unit system

Every dimensional value in a `.kenforma` file is an explicit pint `Quantity`,
built by multiplying a number by a unit imported from `kenforma.units`:

```python
from kenforma.units import UnitSystem, inch, degree

units  = UnitSystem('inch', 'degree')   # length unit, angle unit
WIDTH  = 6.0  * inch
THICK  = 0.25 * inch
ANGLE  = 30.0 * degree
N      = 4                              # a count — an int, not a length
```

That is the whole rule. There is no implicit wrapping and nothing to remember
about which literals are special.

Length units: `mm`, `cm`, `meter`, `inch`, `ft`, `yard`.
Angle units: `degree`, `radian`.
Also available: `kg`, `g`, `lbm` · `N`, `kN`, `lbf` · `Pa`, `kPa`, `MPa`,
`GPa`, `psi`, `bar` · `kelvin`, `celsius`, `fahrenheit` · `second`, `ms`. For
anything else, `Q_(value, "unit_string")` builds a Quantity directly.

### What `UnitSystem` is for

`UnitSystem` declares the file's **display** units — what dimension
annotations and STEP headers show, via `UnitSystem.display()`. It does not
convert anything on its own and it does not make bare numbers legal.
Arithmetic uses whatever units were written at each assignment; pint converts
between them where it must. A file can declare `UnitSystem('inch', 'degree')`
and still write `25.0 * mm`, and both reach the kernel as the same SI metres.

All values are normalised to SI (metres, radians) at the DSL boundary before
the solver or geometry kernel sees them — see §6.

---

## 3. Explicit units — rules and pitfalls

### 3.1 A bare number is a `TypeError`

Every method that takes a dimensional argument validates it. Passing a bare
`int` or `float` raises immediately, naming the argument and showing the fix:

```python
sk.point(0, 0)
# TypeError: SketchPoint(x, y) requires length Quantities
#            (e.g. 0.0 * inch), got int.

part.extrude(profile, depth=0.25)
# TypeError: Part.extrude(depth=...) requires a length Quantity
#            (e.g. 1.0 * inch), got float.
```

**Zero is not exempt.** `sk.point(0, 0)` raises exactly like `sk.point(0.5,
0.5)` does — write `sk.point(0 * inch, 0 * inch)`. This is the one place
people expect a promotion and do not get one.

Passing a Quantity of the wrong dimension raises too, from pint rather than
from kenforma: `part.extrude(profile, depth=30.0 * degree)` is a
`DimensionalityError`.

### 3.2 Integers are for counts, not lengths

| Written as | Meaning | Use for |
|---|---|---|
| `4` | a bare `int`, never a length | pattern counts, indices, loop bounds, `range()` |
| `4.0 * inch` | a length `Quantity` | lengths, radii, coordinates, depths |
| `4.0` | **an error** at the first API that receives it | nothing |

The distinction is no longer subtle: a count stays an int because nothing asks
it to be a length, and a length carries its unit because the API demands one.

### 3.3 Arithmetic propagates units

Pint does the work, so expressions read normally:

```python
HOLE_SPACING = (WIDTH - 2 * HOLE_EDGE) / (N_HOLES - 1)
#               └── length ──────────┘   └─ int ──┘      → length
RADIUS       = HOLE_DIA / 2                              # → length
```

Multiplying or dividing a Quantity by a bare number is fine — that is a ratio,
not a dimension. Only *dimensional* values need units.

### 3.4 Dimensionless ratios need no ceremony

A ratio is a bare number and stays one:

```python
EXPANSION = 8.0                          # just a float — it is not a length
R_EXIT    = R_THROAT * math.sqrt(EXPANSION)
```

`dimensionless(x)` still exists and returns `Q_(x, '')` for cases where an
explicitly dimensionless Quantity is wanted, but under explicit units a plain
float already means what it says. The `.magnitude` dance the old ambient system
required is gone.

### 3.5 Curve t-parameters

`sk.curve_parametric` takes a dimensionless `t` range, so integer bounds are
right and need no annotation:

```python
sk.curve_parametric(x=inner_x, y=inner_z, t=(0, 1), n=256)
```

The functions passed as `x` and `y` receive a bare `float` `t` and return
Quantities, since they compute coordinates:

```python
def inner_x(t):                       # t is a bare float in [0, 1]
    return R_THROAT + (R_EXIT - R_THROAT) * t ** 2     # Quantity · float
```

### 3.6 Comparisons

`Quantity == float` returns `False` silently — pint does not raise. Under the
old ambient system this made `sk.length(L) == 6.0` a constraint that could
never be satisfied, which is one of the bugs that motivated the change. Compare
Quantity to Quantity:

```python
sk.constrain(sk.length(L1) == WIDTH)      # both Quantities ✓
```

---

## 4. Writing `.kenforma` files correctly

### Quick reference

```python
from kenforma.units import UnitSystem, inch, degree

units = UnitSystem('inch', 'degree')

# ── LENGTHS — a number times a unit ───────────────────────────────────────
WIDTH       = 6.0   * inch
HOLE_DIA    = 0.375 * inch
HOLE_EDGE   = 0.75  * inch
THICK       = 0.25  * inch

# ── ANGLES ────────────────────────────────────────────────────────────────
DRAFT       = 3.0 * degree

# ── COUNTS / INDICES — plain ints ─────────────────────────────────────────
N_HOLES     = 4

# ── RATIOS — plain floats, no unit and no wrapper ─────────────────────────
EXPANSION   = 8.0
R_EXIT      = R_THROAT * math.sqrt(EXPANSION)

# ── DERIVED LENGTHS — pint propagates ─────────────────────────────────────
HOLE_SPACING = (WIDTH - 2 * HOLE_EDGE) / (N_HOLES - 1)
RADIUS       = HOLE_DIA / 2

# ── SKETCH COORDINATES — every component carries a unit, zero included ────
sk.point(0 * inch, 0 * inch)
sk.circle(centre, radius=HOLE_DIA / 2)

# ── POLYLINES — tuples of Quantities, or one list times a unit ────────────
sk.polyline([(0 * inch, 0 * inch), (WIDTH, 0 * inch), (WIDTH, HEIGHT)])
sk.polyline([(0, 0), (6, 0), (6, 4)] * inch)     # equivalent, often tidier

# ── CURVE T-PARAMETERS — dimensionless, integer bounds ────────────────────
sk.curve_parametric(x=profile_x, y=profile_y, t=(0, 1))
```

Mixing the two polyline forms in one call is the common mistake:
`[(WIDTH, 0), ...]` is rejected, because the `0` is bare while `WIDTH` is a
Quantity. Either give every component a unit or multiply the whole
all-numeric list by one.

### Pattern: parametric curve inside a sketch

```python
@part.sketch(part.XZ_plane)
def nozzle_profile(sk):
    # R_THROAT, R_EXIT, LENGTH are Quantities from module scope.
    # t arrives as a bare float; the return value is a Quantity.

    def inner_x(t):
        return R_THROAT + (R_EXIT - R_THROAT) * t ** 2

    def inner_z(t):
        return t * LENGTH                  # float · Quantity → Quantity

    sk.curve_parametric(x=inner_x, y=inner_z, t=(0, 1), n=256)
    return sk
```

### Pattern: fixed-size hole pattern

```python
N_HOLES      = 4                                        # int
HOLE_SPACING = (WIDTH - 2 * HOLE_EDGE) / (N_HOLES - 1)  # Quantity

HolePattern = part.pattern_linear(Cut1, direction='+X',
                                  spacing=HOLE_SPACING, count=N_HOLES)
```

### Migrating an old file

Files written before Tier 1.5 do not run. `tools/migrate_units.py` rewrites
most of them; six patterns need hand-fixing and are listed in
`docs/tier-1.5-strict-units-design.md`. The failure mode is loud — a
`TypeError` naming the argument and the file line — so migration is a matter of
working through the errors, not hunting for silent misbehaviour.

---

## 5. Sketch submodule map

```
kenforma/sketch/
├── __init__.py          thin re-export shim
├── _base.py             SketchPlane, Point2D, ConstraintExpr, SketchEntity
├── _entities.py         re-export shim for all concrete entities
├── _entities_geom.py    SketchPoint, SketchLine, SketchArc
├── _entities_curve.py   SketchCircle, SketchConstruction, SketchCurve
└── _sketch.py           Sketch (the main user-facing class)
```

All public names are re-exported from `kenforma.sketch` so existing import
patterns (`from kenforma.sketch import Sketch, SketchPlane`) continue to work.

The split was done to keep all files under ~21 KB base64, which fits within the
Google Drive MCP upload limit.  The logical split also matches the Round 2
refactor: `_entities_geom.py` is the CPU baseline; `_entities_curve.py` will
grow CUDA SDF evaluation in Round 2.

---

## 6. SI internals convention

All geometry and solver internals use SI throughout:

| Quantity | SI unit | Pint unit |
|---|---|---|
| Length / coordinate | metre | `meter` |
| Angle | radian | `radian` |
| Mass | kilogram | `kg` |
| Force | newton | `N` |
| Pressure | pascal | `Pa` |
| Time | second | `second` |

Conversion to/from SI happens at the boundary between user-facing DSL and
internal geometry.  The `_to_si_length()` and `_to_si_angle()` methods on
every `SketchEntity` subclass are the sole conversion point.

Display values (for the UI status bar and `repr()`) are converted back to
ambient units via `UnitSystem.display()`.

---

## 7. Round 2 roadmap — superseded

Roadmap tracking has moved to [ROADMAP.md](ROADMAP.md), which is grouped by the
seats in [docs/team-plan.md](docs/team-plan.md) and kept current against the
tree. Verified state is in [docs/STATUS.md](docs/STATUS.md). This section is no
longer maintained; it is kept only to record what became of the targets it
listed.

Of the Round 2 targets named here (checked against the tree on 2026-09-06):

**Shipped**

- `solver/` — moved off scipy-only to a variational solver with regularized PCG
  plus a JAX autodiff path via `sp.lambdify(jnp)`, with warm-start.
- `gpu/solver.py` — JAX GPU solver backend, past the availability probe.
- `gpu/sdf_cupy.py` — CuPy-backed batch SDF evaluator, replacing the numpy CPU
  fallback where CuPy is installed.
- `export/step.py` — no longer a stub. ~1,250 lines of real OpenCASCADE B-rep
  construction covering every feature kind the shipped parts use, with the
  `allow_itar=False` guard.
- Sphere-tracing at interactive rates — shipped, but through `ui/gl/` (a
  `QOpenGLWidget` GLSL raymarcher), not through `gpu/raymarcher.py`.

**Not shipped**

- The hand-written CUDA kernel. `kenforma/gpu/kernels/sdf_eval.cu` does not
  exist; the CuPy path is vectorized numpy-API code, not a `RawKernel`, and the
  fp16-residual / tensor-core batching design was never built. Neither was the
  `~500M evals/sec` figure ever measured.
- CUDA–OpenGL interop (zero-copy) between the evaluator and the viewport.
- cuSPARSE specifically — the GPU solver path is JAX, without a cuSPARSE PCG.
- ~~The `BRepFilletAPI_MakeFillet` half of the STEP target; there is no fillet
  feature in the kernel to export.~~ **Shipped, Phase K1, 2026-09-08.**
  `part.fillet(face, radius=…)` and `part.chamfer(face, distance=…)` are
  whole-face features in the kernel, `FeatureEvaluator` builds them with
  `BRepFilletAPI_MakeFillet` / `MakeChamfer`, and the writer needed nothing
  new — the round is in the solid before it sees it. Measured on a
  2″ × 2″ × 1″ box: a 3 mm whole-face fillet exports as four
  `CYLINDRICAL_SURFACE` entities, reads back at 10 faces and 65 166.146 mm³
  against the plain box's 6 and 65 548.256, and passes the NX pre-flight's
  closed-solid checks (`tests/test_step_rounded_solids.py`). A rounding that
  cannot build writes no file at all.

Everything still open from this list is carried in [ROADMAP.md](ROADMAP.md)
under seat 4 (GPU and rendering) and seat 2 (B-rep / OpenCASCADE).

---

*Sections 2–4 rewritten 2026-09-06 for the strict explicit-units API
(Tier 1.5 Phases D and E). Current project state: [docs/STATUS.md](docs/STATUS.md).*
