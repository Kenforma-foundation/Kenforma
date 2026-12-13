---
name: kenforma-author
description: Author Kenforma .kenforma part and assembly files from a design description, sketch, photo, dimensioned drawing, BOM, or natural-language brief. Use this whenever a user wants Claude to translate a mechanical design into Kenforma source code — examples include "build this in kenforma", "turn this sketch into a kenforma file", "write me a kenforma part for an X", "design a Y as a kenforma assembly", "convert this drawing to kenforma", or any request to produce .kenforma files from a design specification. Do not use for questions about CAD generally, other CAD systems (SolidWorks, Onshape, Fusion 360, NX), STEP/IGES editing, or installing Kenforma itself.
---

# Authoring Kenforma Parts & Assemblies

Kenforma is a text-driven parametric CAD tool. Every part is a Python file with a `.kenforma` extension. The runner parses the file, evaluates the feature tree, and renders an SDF in real-time. This skill captures everything needed to write parts that build cleanly on the first try — including the failure modes that aren't obvious from reading the API.

## When this skill applies

Trigger on requests where the deliverable is one or more `.kenforma` files generated from a design description. The design can come in many forms:

- A natural-language brief: *"a mounting bracket, 6"×4", four 1/4" bolt holes on a 4×2 grid, 1/4" thick aluminum"*
- An attached photo of a sketch or whiteboard
- A dimensioned drawing image
- A parts list / BOM with quantities and material callouts
- An existing kenforma file the user wants modified or extended

The user typically says something like "build this", "make this a kenforma part", "write me a kenforma file for a …", or hands over a design and asks for code.

Do **not** trigger on generic CAD or geometry questions, requests about other CAD systems, or operational questions about kenforma itself (installation, running tests, etc.).

## Units: explicit Quantities, every dimension

Every dimensional value in a `.kenforma` file is a `pint.Quantity` built by multiplying a number by a unit name imported from `kenforma.units`:

```python
from kenforma.units import inch, degree
WIDTH  = 6.0  * inch
HEIGHT = 4.0  * inch
ANGLE  = 30.0 * degree
```

That's the whole rule. There is no ambient-unit magic, no implicit wrapping, no special functions to call. Bare numerics passed to a sketch or feature method raise `TypeError` with a message naming the offending argument.

A few corollaries that make the rule pleasant to live with:

- **Quantity arithmetic propagates units.** `WIDTH - WALL`, `HOLE_DIA / 2`, `(WIDTH - 2 * HOLE_EDGE) / (N_HOLES - 1)` all evaluate to length Quantities without further fuss. Pint does the right thing.
- **Integers stay integers.** `count=4`, `N_HOLES = 4`, `range(n)` — pure counts and indices are bare ints and that's fine. Only *dimensional* quantities need a unit.
- **Zero is `0 * inch` (or `0 * mm`).** It's a length-zero Quantity, addable to other lengths. Plain `0` is *not* accepted in a dimensional argument — `sk.point(0, 0)` raises `SketchPoint(x, y) requires length Quantities (e.g. 0.0 * inch), got int`. Define `ZERO = 0 * inch` once and use it for axis points and origins.
- **`math.pi`, `math.sqrt`, `math.sin`** etc. work as expected — they're real math on Quantities or on dimensionless ratios.
- **Sketch polyline points are tuples of Quantities.** `(WIDTH, 0 * inch)`, `(0 * inch, HEIGHT)`. Don't write `(WIDTH, 0)` — mixing length and bare-zero in a tuple coordinate is rejected. The one shorthand `sk.polyline` accepts is multiplying the whole list by a unit: `sk.polyline([(0, 0), (6, 0), (6, 4)] * inch)`, which is often the most readable form for a profile whose points are all in the same unit.
- **Some kwargs are dimensionless on purpose** and take bare numbers: `color_hue=176.0`, `count=4`, `metallic=0.5`, `roughness=0.3`. These are PBR-style ratios and ID numbers, not dimensions.

### Why every dimension carries a unit

Because the alternative is silent geometric bugs. A bracket designed in inches and accidentally interpreted as millimetres is 25× smaller than the user expects, and nothing flags it until parts don't fit. With explicit Quantities, the user picks the unit at every assignment, and pint refuses to add a length to an angle or a force to a moment. Mistakes surface at parse time, not at the shop.

### Imports

Pull only the units you actually use. The common set:

```python
from kenforma.units import UnitSystem, inch, degree    # imperial parts
from kenforma.units import UnitSystem, mm,   degree    # metric parts
from kenforma.part   import Part, Material
from kenforma.color  import ColorRegistry
```

`UnitSystem('inch', 'degree')` or `UnitSystem('mm', 'degree')` declares the *display* unit system for the file — what shows up in dimension annotations and STEP export headers. It does **not** auto-convert anything; arithmetic uses whatever units you wrote.

Other unit names available when you need them: `cm`, `meter`, `ft`, `yard`, `radian`, `kg`, `g`, `lbm`, `N`, `kN`, `lbf`, `Pa`, `kPa`, `MPa`, `GPa`, `psi`, `bar`, `kelvin`, `celsius`, `fahrenheit`, `second`, `ms`. For exotic combinations, `Q_(value, "unit_string")` builds any Quantity directly.

## What the output is

One or more **complete, self-contained `.kenforma` files**. Each file:

1. Starts with a header comment block: part name, author, description, classification line.
2. Imports `UnitSystem`, the units it uses, `Part`, `Material`, `ColorRegistry`, and `math` (only if needed).
3. Declares a `UnitSystem` and `ColorRegistry`.
4. Names every dimension as a named `Quantity` constant up top (`WIDTH = 6.0 * inch`).
5. Defines sketches as decorated functions and features as direct calls.
6. Has no trailing prose or explanation outside the code itself — the file should run as-is.

The classification line is mandatory:

```python
# Classification: UNCONTROLLED
```

or `# Classification: ITAR CONTROLLED` if the user explicitly says the part is controlled. Default to `UNCONTROLLED` unless told otherwise. The string is read by the runner and shown as a badge in the UI, and it gates STEP export. The embedded AI panel and `kenforma autodim --ai` were removed before the public release (2026-09-26). Getting this header right is therefore an export-control decision, not a comment.

## File template

Copy this and fill in the geometry. It builds and runs as-is:

```python
# ═══════════════════════════════════════════════════════════
# PART:           <name>.kenforma
# Author:         <user or company>
# Description:    <one-line description>
#
# Classification: UNCONTROLLED
# ═══════════════════════════════════════════════════════════

from kenforma.units import UnitSystem, inch, degree
from kenforma.part  import Part, Material
from kenforma.color import ColorRegistry

# ── Unit System ────────────────────────────────────────────
units = UnitSystem('inch', 'degree')   # or ('mm', 'degree')
reg   = ColorRegistry()

# ── Parameters ─────────────────────────────────────────────
WIDTH  = 4.0  * inch
HEIGHT = 2.0  * inch
THICK  = 0.25 * inch

# ── Part ───────────────────────────────────────────────────
part = Part(
    name      = 'my_part',
    units     = units,
    material  = Material.aluminum(),
    registry  = reg,
    color_hue = 200.0,                  # 0–360, dimensionless
)

# ── Sketch + feature ───────────────────────────────────────
@part.sketch(part.XY_plane)
def base_profile(sk):
    sk.polyline([
        (0 * inch, 0 * inch),
        (WIDTH,    0 * inch),
        (WIDTH,    HEIGHT),
        (0 * inch, HEIGHT),
    ], name='outline')
    return sk

Base = part.extrude(base_profile, depth=THICK, name='Base')
```

## API surface

These are the only public entry points. Stick to them; do not invent methods.

### `UnitSystem(length, angle)`

- `length`: `'inch'` or `'mm'`
- `angle`: `'degree'` or `'radian'`

Picks the display unit system for the file. Pick one and stick with it; arithmetic still uses whatever units the user typed at each assignment.

### `Part(name, units, material, registry, color_hue, *, part_number, description)`

- `name`: short identifier, used for the title bar and STEP export
- `units`: a `UnitSystem` instance
- `material`: one of `Material.aluminum()`, `.steel()`, `.titanium()`, `.inconel()`, `.carbon_fiber()`. `aluminum()` accepts `anodize=True`.
- `registry`: a `ColorRegistry()` instance
- `color_hue`: float in 0–360, picks the rendered color
- `part_number`: optional string, the number an assembly BOM quotes (`'VA-10234-01'`). Keyword-only. No format is imposed — organisations number parts differently.
- `description`: optional string, the BOM description line (`'BRACKET, MOUNTING, 6061-T6'`). Keyword-only.

Both default to `None`, meaning the part has none. A blank string is refused rather than stored, so an empty BOM cell always means "none" and never "someone meant to fill this in". Neither is geometry: the part's geometry hash does not move when they change.

### Reference planes

```python
part.XY_plane    # Z = 0,  normal = +Z, sketch axes = (X, Y)
part.XZ_plane    # Y = 0,  normal = +Y, sketch axes = (X, Z)
part.YZ_plane    # X = 0,  normal = +X, sketch axes = (Y, Z)

part.offset_plane(part.YZ_plane, offset=0.5 * inch)
# Returns a new ReferencePlane parallel to YZ, shifted +0.5 inch along X.
# Use this to start an extrude away from the origin.
```

### Sketches

A sketch is a function decorated with `@part.sketch(plane)` that takes one argument (`sk`) and returns it.

```python
@part.sketch(part.XY_plane)
def my_profile(sk):
    O = sk.point(0 * inch, 0 * inch, name='O')
    sk.circle(O, radius=R, name='outer')
    return sk
```

Sketch entity methods (all coordinates and radii are length Quantities; all angles are angle Quantities):

- `sk.point(x, y, name='?')` → `SketchPoint`
- `sk.line(p_start, p_end, name='?')` → `SketchLine`
- `sk.arc(center, radius, start_angle=0*degree, sweep_angle=90*degree, name='?')` → `SketchArc`
- `sk.circle(center, radius, name='?')` → `SketchCircle`
- `sk.ellipse(center, semi_major, semi_minor, angle=0*degree, name='?')` → `SketchEllipse` (rotation of major axis from +X)
- `sk.polyline(list_of_xy_tuples, name='?', closed=True)` → `SketchPolyline`

Constraint helpers (only matter when the sketch is under-defined):

- `sk.fixed_point(p)`, `sk.coincident(a, b)`, `sk.horizontal(line)`, `sk.vertical(line)`, `sk.distance(a, b, value)`
- `sk.constrain(*exprs)` to apply a list of constraints

Sketch transforms (`from kenforma.sketch import move_entities, rotate_entities, scale_entities, stretch_entities`):

- `move_entities(sk, entities, dx, dy, copy=False)` — translate, or copy when `copy=True`
- `rotate_entities(sk, entities, center, angle, copy=False)` — rotate about a point
- `scale_entities(sk, entities, center, factor, copy=False)` — uniform scale; `factor` is a bare number `> 0`
- `stretch_entities(sk, entities, box, dx, dy)` — move points inside `box=((u0, v0), (u1, v1))`
- Copies carry driving length / radius / distance / angle dimensions (scale multiplies length, radius, and distance; rotate-copy shifts a unary `sk.angle(L)` by the rotation, wrapped to `[0, 180°)`; a two-line relative angle is unchanged). In-place scale refuses a driving length, radius, or distance. A `sk.fixed_point` or a point pinned by a driving dimension to unselected geometry is refused unless `copy=True`.

For most parts, polylines and circles defined by direct coordinates are fully constrained on construction. You don't need explicit constraints unless you're building parametric studies.

### Features (additive)

```python
Base = part.extrude(sketch, depth=THICK, name='Base')
# Extrude direction follows the sketch plane normal:
#   XY → +Z
#   XZ → +Y
#   YZ → +X
# offset_plane sketches extrude along the source plane's normal,
# starting at the offset.

Tube = part.revolve(sketch, axis=part.axis.Z, name='Tube')
# Default angle is a full revolution (360°). For partial revolves
# pass an explicit angle Quantity:
#   part.revolve(sk, axis=part.axis.Z, angle=180*degree, name='HalfTube')
# The profile must lie in a plane that contains the axis.
# For the standard "revolve a 2D radial profile around Z" idiom,
# sketch on XZ_plane with the profile in (radial, axial) coords.
#
# The runner checks that all profile vertices lie on one side of
# the rotation axis. A polyline with vertices on both sides
# silently renders reflected (the SDF radial coordinate is
# non-negative), so the check fires a warning. Either keep all
# vertices on one side or split the profile into two sketches.

Body = part.sweep(sk_start, sk_end, length=L, name='Body')
# Frustum/reducer between two cross-section sketches stacked end-to-end.
# Each sketch must contain a single circle or matching cross-section.
# Sweeps stack along +Z by default, with sequential sweeps automatically
# offset to follow each other.
```

### Features (subtractive)

```python
Hole  = part.cut_extrude(sketch, depth=D, name='Hole')
Bore  = part.cut_revolve(sketch, axis=part.axis.Z, name='Bore')
Inner = part.cut_sweep(sk_start, sk_end, length=L, name='Inner')
```

**`cut_extrude` direction.** The cut starts at the sketch plane's offset and extends along the plane's natural normal. The `direction` kwarg picks which way along the normal:

```python
# Sketch at z=0, body extruded +Z above (z=0..THICK):
#   default '-Z' means cut goes downward → MISSES the body
#   '+Z' means cut goes upward through the body
part.cut_extrude(sk, depth=THICK, direction='+Z', name='Hole')

# Sketch on offset_plane(XY_plane, offset=THICK), body below:
#   default '-Z' cuts downward into the body ✓
part.cut_extrude(sk, depth=THICK, name='Hole')   # bracket idiom

# Sketch on offset plane below the body, cutting upward into it:
part.cut_extrude(sk, depth=D, direction='+Z', name='Hole')
```

The default is `'-Z'` because the most common idiom is "sketch on the top face of a body and cut down into it". For the other direction or for sketches placed below or beside the body, pass `direction=` explicitly.

**`cut_extrude` symmetric.** When `symmetric=True`, the cut spans `±depth/2` from the sketch plane in both directions. The natural "punch a hole through this slab centered on the sketch plane" idiom — sketch on the slab's midplane, set depth slightly larger than the slab thickness, and the cut clears it cleanly:

```python
# Slab spans y = -H_HALF_T to +H_HALF_T, sketched on XZ_plane (y=0):
part.cut_extrude(sk, depth=H_THICK + 0.20 * inch, symmetric=True,
                 name='HoleThruSlab')
```

**The cut-overshoot rule.** A cut whose far face lands exactly at the body's surface produces a *closed shell* with no opening (the boolean subtraction is point-coincident on the surface). Always overshoot:

```python
BORE_TOP = HEIGHT + 0.50 * inch   # bore ends 0.5" above the rim
```

The same applies to `cut_extrude` depth — make it slightly longer than the material being pierced.

### Patterns and mirrors

```python
part.pattern_linear(feature, direction='+X', spacing=S, count=N, name='?')
# direction is a string: '+X' '-X' '+Y' '-Y' '+Z' '-Z'

part.pattern_circular(feature, axis=part.axis.Z, count=N, name='?')
# Default angle is a full revolution (360°); pass angle=<Quantity>
# to override (e.g. angle=180*degree for a half-circle pattern).

part.mirror(feature, plane=part.XZ_plane, name='?')
```

**Use patterns for repeated features. Don't loop over `@part.sketch`** — every sketch in a part must have a unique name, and the decorator keys on the inner function's `__name__`. A loop like `for i in range(N): @part.sketch(...) def hole_template(sk): ...` registers `hole_template` N times under the same name, and kenforma raises `ValueError: Duplicate sketch name 'hole_template'` on the second iteration.

For non-uniform repetition (e.g., 12 standard bolts at intercardinals + 4 oversized at cardinals on the same PCD, where one `pattern_circular` won't suffice), give each sketch a unique name:

```python
for idx, (cx, cy) in enumerate(centers):
    @part.sketch(plane, name=f'hole_template_{idx}')   # ← unique name per call
    def hole(sk, cx=cx, cy=cy):
        sk.circle(sk.point(cx, cy), 0.1 * inch)
        return sk
    part.cut_extrude(hole, depth=1.5 * inch, direction='-Z',
                     name=f'Hole{idx}')
```

### Polyline validation

Polylines are validated at sketch time. The validator catches:

- **Explicit closing points** (the last vertex equals the first) — *warning*. The GLSL emitter wraps the last vertex back to the first via `(i+1) % n`, so an explicit close creates a degenerate zero-length edge. Fix by deleting the trailing point.
- **Zero-area polygons** (all vertices on one line) — *hard error*. Refuses to compile.
- **Self-intersecting polygons** (edges that cross) — *warning*. The SDF renders the union of resulting regions, which usually isn't what was intended.
- **Duplicate consecutive vertices** — *warning*. Zero-length edges with no geometric meaning.

When the validator complains, fix the sketch rather than try to suppress. The SDF emitter genuinely needs a simple closed curve.

### Pipe sizing helper

```python
from kenforma.pipe import pipe_size
p = pipe_size(2, 40)   # NPS 2", Schedule 40
p.OD       # 2.375 inches as a length Quantity
p.ID       # 2.067 inches
p.wall     # 0.154 inches
```

The returned values are Quantities, so they slot directly into sketch coords and feature kwargs:

```python
ring = sk.circle(sk.origin, radius=p.OD / 2, name='outer')
```

### Threaded fasteners

Two methods on `Part` add tapped holes and bolts using a built-in spec database. The actual helical threads are **not modelled** — the threaded portion of a bolt is rendered at minor diameter (drawing convention, looks visually thinner than the shank), and a tapped hole is rendered as a tap-drill bore with cosmetic-thread metadata. STEP export tags the relevant faces with the thread spec for downstream cosmetic-thread display in NX/SolidWorks/etc.

**Tapped hole:**

```python
# Tapped hole entering the +Z face of a block extruded from XY_plane:
top_face = part.offset_plane(part.XY_plane, offset=THICK)
part.thread_hole(
    plane      = top_face,                # entry face — REQUIRED, see below
    center     = (cx, cy),                # hole center on that plane
    spec       = 'M8x1.25',               # thread spec (see formats below)
    depth      = 15.0 * mm,               # functional thread depth
    blind      = True,                    # vs. through=True
    chamfer    = True,                    # entry chamfer (metadata only in v1)
    engagement = 75.0,                    # tap-drill calc % (dimensionless)
    hand       = 'right',                 # 'right' | 'left' (or left_handed=True)
    name       = 'M8_Hole',
)
```

**Parametric hole (Hole Wizard–class first slice):** one `part.hole` call carries type / size / thread metadata and composes the existing helpers (`cut_extrude` for simple / counterbore / countersink, `thread_hole` for tapped). A countersink is a real 82°/90° cone in the viewport (`sdf_frustum` from the stamped angle / diameters) and in STEP (`MakeCone` from the same stamps), not a shallow cylinder. Prefer this over a raw circular `cut_extrude` when the hole has a fastener size. The UI path is Features ▸ Hole or right-click a planar face → Place hole…, which writes the call with `plane_from_face`.

```python
top_face = part.offset_plane(part.XY_plane, offset=THICK)
part.hole(
    plane   = top_face,          # entry face — REQUIRED, same rule as thread_hole
    center  = (cx, cy),
    kind    = 'simple',          # 'simple' | 'tapped' | 'counterbore' | 'countersink'
    size    = 'M8',              # or '1/4-20', or a Quantity diameter for simple
    through = True,              # depth= required when through=False
)
```

**Name the entry face, and name the right one.** `hole`, `thread_hole`, `oring_groove` and `sae_port` all cut *inward* from the face you give them, along that plane's negative normal. Passing `part.XY_plane` on a part extruded +Z from the XY plane aims the tool away from the material, and the feature removes nothing — it builds without error and exports as a solid with no hole in it. For a body built up from the XY plane the entry face is `part.offset_plane(part.XY_plane, offset=THICKNESS)`. There is no default: omitting `plane=` raises `TypeError`.

**Bolt** (built as features on the part, head at z=0, tip at z=-length):

```python
part.thread_bolt(
    spec          = 'M8x1.25',
    length        = 30.0 * mm,            # total length under head
    thread_length = 20.0 * mm,            # threaded portion only
    head          = 'hex',                # 'hex' | 'socket_cap' | 'flat' | 'button' | 'none'
    runout        = True,                 # 30° taper at thread/shank junction
    tip_chamfer   = True,                 # 30° × 1 pitch chamfer at tip
    hand          = 'right',              # 'right' | 'left' (or left_handed=True)
    name          = 'M8x30',
)
```

**Spec strings accepted** (mix of UN, ISO, BSP — all standard fastener systems):
- Metric (ISO 261): `'M8'`, `'M8x1.25'`, `'M10X1.5'`, `'M 12 x 1.5'` (M1 through M52, coarse and standard fine pitches)
- UN fractional (ASME B1.1): `'1/4-20'`, `'1/4-28 UNF'`, `'3/8-16 UNC-2A'`, `'1-1/2-12'`
- UN number sizes: `'#6-32'`, `'#10-24'`, `'#12-28'` (#0 through #12, excluding #7/#9/#11)
- BSP parallel (ISO 228): `'G1/2'`, `'G 1/4'`, `'BSP 3/4'` (G1/16 through G6)

NPT taper threads are not in v1.

Thread hand defaults to **right**. Pass `hand='left'` (or `left_handed=True`) on `thread_hole`, `thread_bolt`, or a tapped `hole` to stamp `thread_hand` beside `thread_spec`. The helix is not modelled — LH is authoring / export / callout truth, not a second solid. Invalid hand values are refused.

**v1 limitations to be aware of:**
- The bore in `thread_hole` always renders as a through-cut in the viewport regardless of `blind=True/False` (the cut_extrude SDF emitter auto-pierces). The `blind` flag and `depth` are correctly recorded in metadata for STEP export.
- Entry chamfers are tagged in metadata but not rendered in the viewport.
- Hex heads are rendered as cylinders at the across-corners radius — not faithful hex flats. Looks reasonable from a distance.

**Looking up dimensions directly** (without building geometry):

```python
from kenforma.thread import thread_spec
s = thread_spec('M8x1.25')
s.major_dia   # 0.3150" (8mm)        s.major_mm   # 8.0
s.minor_dia   # 0.2617"               s.minor_mm   # 6.647
s.pitch       # 0.04921"              s.pitch_mm   # 1.25
s.tap_drill   # 0.2677"               s.tap_drill_mm  # 6.8
s.tpi         # None for metric
s.standard    # 'ISO' | 'UN' | 'BSP'
```

### O-ring grooves

Two methods on `Part` cut o-ring grooves using AS568 dash numbers, with groove dimensions pulled from the Parker O-Ring Handbook tables. The actual o-ring is not modelled; only the gland (groove) geometry is cut into the part.

**Face seal (axial compression).** Use `oring_groove()` — cuts a circular trough into a flat face.

```python
# Face seal on the +Z face of a body extruded from XY_plane:
top_face = part.offset_plane(part.XY_plane, offset=THICK)
part.oring_groove(
    plane     = top_face,
    spec      = 'AS568-214',              # 0.139 CS, 0.984 ID
    seal_type = 'static_axial',           # face seal (default)
    bore_dia  = 1.5 * inch,               # optional override; default = ID + CS
    name      = 'TopSeal',
)
```

**Radial seal (radial compression).** Use `oring_groove_radial()` — cuts a circumferential groove into a cylindrical surface (shaft OD or bore ID).

```python
# Male gland — groove on a shaft OD (piston seal):
part.oring_groove_radial(
    spec       = 'AS568-214',
    seal_dia   = 1.0 * inch,              # shaft outer diameter
    z_center   = 0.75 * inch,             # axial position of groove centerline
    gland_type = 'male',                  # 'male' | 'female'
    name       = 'PistonSeal',
)

# Female gland — groove on a bore ID (rod seal):
part.oring_groove_radial(
    spec       = 'AS568-214',
    seal_dia   = 1.5 * inch,              # bore inner diameter
    z_center   = 1.0 * inch,
    gland_type = 'female',
    name       = 'RodSeal',
)
```

For male glands, the groove cuts INWARD from the shaft surface (radius `seal_dia/2 - gland_depth`). For female glands, the groove cuts OUTWARD from the bore surface (radius `seal_dia/2 + gland_depth`). Either way, the user just supplies the sealing diameter and Z position; Parker handbook midpoints (gland depth, groove width, edge radius) come from the spec.

**Spec strings accepted (both methods):** `'AS568-214'`, `'-214'`, `'214'`. Supported series: 004-050 (CS=0.070"), 102-178 (CS=0.103"), 201-284 (CS=0.139"), 309-395 (CS=0.210"), 425-475 (CS=0.275").

**Looking up groove dimensions directly:**

```python
from kenforma.oring import oring_spec, oring_groove_spec

s = oring_spec('AS568-214')
s.cs, s.id, s.od                 # 0.139, 0.984, 1.262 (in)
s.cs_mm, s.id_mm                 # 3.5306, 24.9936 (mm)

g_face = oring_groove_spec('AS568-214', 'static_axial')
g_face.gland_depth               # 0.104 (in) — Parker face-seal midpoint
g_face.groove_width              # 0.182 (in)

g_rad  = oring_groove_spec('AS568-214', 'static_radial')
g_rad.gland_depth                # 0.112 (in) — Parker radial midpoint
g_rad.groove_width               # 0.1895 (in) — Chart 4-2 2xx midpoint of 0.187-0.192
```

**v1 limitations:**
- Both methods revolve around the +Z axis at the part origin. Off-axis grooves (shaft not at X=Y=0) are not yet supported.
- Sharp-cornered rectangular groove in viewport; edge radius from Parker table is recorded in metadata for STEP cosmetic display.
- Only static seals. Dynamic seals (continuous shaft motion) need different gland clearances and are not in v1.

### SAE J1926 hydraulic ports

`Part.sae_port()` cuts a complete SAE J1926-1 (ISO 11926-1) straight-thread o-ring boss port: counterbore at the entry face, threaded section recorded as cosmetic-thread metadata, and tap-drill bore extending below the threads. All dimensions come from the SAE J1926 reference table.

Important conceptual note: **the o-ring belongs to the FITTING, not the port.** The seal happens between the fitting's o-ring face and the flat bottom of the counterbore. The port itself does not have a separate o-ring groove — it just provides the counterbore that the fitting's seal seats against.

```python
# SAE-08 inlet port on the +Z face of a manifold block:
top_face = part.offset_plane(part.XY_plane, offset=BLOCK_HEIGHT)
part.sae_port(
    plane  = top_face,
    center = (1.5 * inch, 1.0 * inch),
    spec   = 'SAE-08',                    # 3/4-16 UNF thread
    name   = 'InletPort',
)
```

**Spec strings accepted:** `'SAE-08'`, `'-08'`, `'08'`, `'8'`, or the bare integer `8`. Supported sizes: 2, 3, 4, 5, 6, 8, 10, 12, 14, 16, 20, 24, 32 (covering tube ODs 1/8" through 2"). Each size maps to a specific UN/UNS thread per the J1926 chart:

| Dash | Tube OD | Thread | Counterbore Ø |
|------|---------|--------|---------------|
| -2   | 1/8"    | 5/16-24 UNF   | 0.438" |
| -4   | 1/4"    | 7/16-20 UNF   | 0.563" |
| -6   | 3/8"    | 9/16-18 UNF   | 0.688" |
| -8   | 1/2"    | 3/4-16 UNF    | 0.875" |
| -10  | 5/8"    | 7/8-14 UNF    | 1.000" |
| -12  | 3/4"    | 1-1/16-12 UN  | 1.250" |
| -16  | 1"      | 1-5/16-12 UN  | 1.500" |
| -24  | 1-1/2"  | 1-7/8-12 UN   | 2.125" |

(Full table in `kenforma/sae_port.py`.)

**Looking up port dimensions directly:**

```python
from kenforma.sae_port import sae_port_spec

p = sae_port_spec('SAE-08')
p.thread_spec       # '3/4-16 UNF' — parseable by kenforma.thread.thread_spec
p.tap_drill_dia     # 0.391 (in) — Ø D in chart
p.thread_depth      # 0.562 (in) — J, full thread depth min
p.counterbore_dia   # 0.875 (in) — Ø O
p.counterbore_depth # 0.100 (in) — K
p.bore_depth        # 0.688 (in) — P, total tap drill depth
p.chamfer_angle_deg # 15.0 — Z, entry chamfer
```

**v1 limitations:**
- Only XY_plane / offset XY-plane entries are supported (port axis must be parallel to Z). Manifolds with ports on side faces require YZ-plane / XZ-plane entries which aren't yet supported.
- The port renders as a through-cut in the viewport regardless of bore depth (cut_extrude limitation). All correct dimensions are recorded in metadata for STEP cosmetic display.
- Entry chamfer angle is recorded but not modelled in the viewport.
- Counterbore corner radius (R0.1-0.2 per SAE) is not modelled.

### ASME B16.5 pipe flanges

`Part.flange()` builds a complete ASME B16.5 slip-on style flange in one call: disc + hub + central bore + bolt-circle pattern + raised face (RF) or flat face (FF). All dimensions come from the B16.5 reference table.

```python
# NPS 4, Class 150, raised face (the most common flange)
part.flange(nps=4, pressure_class=150, face_type='RF', name='InletFlange')

# NPS 8, Class 300, flat face
part.flange(nps=8, pressure_class=300, face_type='FF', name='OutletFlange')

# NPS sizes accept many forms: 4, '4', '4"', 1.5, '1-1/2', '1 1/2'
part.flange(nps='2-1/2', pressure_class=150)
```

The flange is built about the +Z axis at the part origin: disc front face is at `z=0` (gasket-contact side), hub extends in `-Z` direction, raised face (if RF) sits on top of the disc at `+Z`. The bolt holes pierce the disc; they do NOT pierce the raised face.

**Looking up dimensions directly:**

```python
from kenforma.flange import flange_spec

f = flange_spec(nps=4, pressure_class=150)
f.flange_od         # 9.0 (in)
f.bolt_circle       # 7.5 (in)
f.n_bolts           # 8
f.bolt_hole_dia     # 0.75 (in)
f.thickness         # 0.94 (in, includes 1/16" RF for Class 150/300)
f.disc_thickness    # 0.8775 (in, RF height subtracted out)
f.raised_face_dia   # 6.19 (in)
f.bore_dia          # 4.57 (in, slip-on bore B, not pipe OD)

# Metric helpers
f.flange_od_mm      # 228.6 (mm)
f.bolt_circle_mm    # 190.5 (mm)
```

**v1 limitations:**
- Slip-on geometry only. Weld-neck (with tapered hub) deferred.
- Pressure classes 150 and 300 only. Higher classes (400+) deferred.
- NPS 1/2 through 24. Larger sizes (B16.47) deferred.

**RTJ (ring-type joint) face type:**

For high-pressure applications (typical Class 300+), use `face_type='RTJ'`. The flange is built with a circular raised portion (diameter K from B16.20) instead of a regular RF, with a machined groove for the metal ring gasket.

```python
# NPS 4 / Class 300 RTJ — auto-selects R37 ring (P=149.23 mm)
part.flange(nps=4, pressure_class=300, face_type='RTJ', name='HighPressureFlange')
```

The ring number is auto-selected from the NPS+class combination per ASME B16.5 Mandatory Appendix II — you don't pick it. Available rings: R11 through R79 covering all size+class combinations. Class 150 RTJ is supported but rare in practice; Class 150 is missing the smallest sizes (NPS 1/2 and 3/4, which only exist in Class 300+).

**Looking up RTJ ring dimensions directly:**

```python
from kenforma.rtj import rtj_spec

s = rtj_spec(nps=4, pressure_class=300)
s.ring_number       # 'R37'
s.pitch_dia_mm      # 149.23 (groove centerline diameter)
s.groove_depth_mm   # 7.92  (E)
s.groove_width_mm   # 11.91 (F)
s.bottom_radius_mm  # 0.8   (corner radius at groove bottom)
s.raised_dia_mm     # 175.0 (K, OD of raised portion containing the groove)

# Imperial helpers
s.pitch_dia_in      # 5.875
s.raised_dia_in     # 6.890
```

**RTJ-specific limitation:** the standard's 23° groove side-wall slope is rendered as vertical walls. Pitch diameter, depth, width, and bottom radius are dimensionally correct and recorded in metadata for STEP export to use.

## Build order matters between specific features, not globally

Each feature operates on whatever has been built up to that point in the feature list. So a cut operates on the *current* solid — anything added *after* the cut isn't affected by it.

Practically, this matters when an additive feature and a subtractive feature interact in the same volume:

- **A cut should come after the additive features whose material it's meant to remove.** If you cut first and then add a slab into the cavity, the slab fills in part of the cavity space cleanly — that may or may not be what you want.
- **An additive feature can come after cuts elsewhere in the part.** Adding a boss to the back of a part that has a hole in the front doesn't conflict with the hole at all, and the order is free.

There's no global rule that all additives must precede all subtractives. The mug example below happens to be additive-then-subtractive because *that particular geometry* has the cut intersecting the additive material — not because the build order rule is universal.

When in doubt, write down for each cut: "what material am I removing, and which features added it?" Make sure those additive features are listed before the cut.

**The runner catches the common mistake automatically.** If a cut feature's bounding box overlaps an additive feature that appears *later* in the feature list, the runner emits a warning naming both features. Fix by re-ordering: move the additive feature above the cut. The warning has a small geometric-tolerance band, so cuts that *graze* later additive geometry without truly overlapping won't trigger false positives.

## Sketch plane → extrude direction reference

| Sketch plane         | Sketch axes (1st, 2nd) | Extrude direction | Typical use |
|----------------------|-----------------------|-------------------|-------------|
| `part.XY_plane`      | (X, Y)                | +Z                | Plates, flanges, brackets |
| `part.XZ_plane`      | (X, Z)                | +Y                | Profiles for revolution around Z |
| `part.YZ_plane`      | (Y, Z)                | +X                | Side-attachments to a Z-axis body |
| `offset_plane(YZ_plane, x)` | (Y, Z)         | +X (starting at x) | Handles, brackets offset from an axis |

For a revolve, the sketch plane must *contain* the rotation axis. The standard idiom is **XZ_plane sketch revolved around Z** — the profile's first coord (X in the sketch) becomes radial distance from the axis, the second (Z in the sketch) becomes axial position.

## Assemblies

A `.kenforma` file can also be an **assembly** — a collection of parts positioned in a shared coordinate frame, optionally constrained by mates. Assembly files import from `kenforma.assembly` instead of `kenforma.part`, build an `Assembly` object instead of a `Part`, and `insert()` other `.kenforma` files as instances.

```python
from kenforma.assembly import Assembly
from kenforma.units    import UnitSystem, inch, degree

units = UnitSystem('inch', 'degree')

# `base_path=__file__` resolves insert() paths relative to this file's
# directory. Without it, paths resolve from cwd, which is fragile.
assembly = Assembly(name='bracket_stack', units=units, base_path=__file__)

bracket = assembly.insert('bracket.kenforma',     name='bracket_1')
plate   = assembly.insert('mount_plate.kenforma', name='plate_1')

bracket.fixed()                                       # anchor at assembly origin
plate.translate(0 * inch, 0 * inch, -0.375 * inch)   # offset 3/8" below in Z

assembly.mate_concentric(
    bracket.axis('Z'), plate.axis('Z'), name='bolt_align'
)
```

**`Assembly.insert(source, name, parameters=None)`** loads a part from another `.kenforma` file and adds it as a `PartInstance`. The path is resolved relative to the assembly file's directory. Each instance gets a unique name. `parameters` is injected into that part file as the name `parameters`, so the file can read `parameters['side']`. The same file with the same mapping executes once per assembly load; a different mapping is a different part. Each insert still gets its own part object.

```python
# block.kenforma
side = parameters['side']
part.extrude(square, depth=side, name='Block')

# assembly
small = assembly.insert('block.kenforma', name='small', parameters={'side': 10 * mm})
large = assembly.insert('block.kenforma', name='large', parameters={'side': 20 * mm})
```

**Positioning a `PartInstance`** (all coords are length Quantities, all angles are angle Quantities):

```python
inst.fixed()                              # anchor at origin (0, 0, 0), no rotation
inst.translate(x, y, z)                   # move along world axes
inst.rotate_x(angle)                      # rotate around X axis
inst.rotate_y(angle)
inst.rotate_z(angle)
inst.set_pose(tx, ty, tz)                 # set absolute pose; rotations default to zero
inst.set_pose(tx, ty, tz, rz=90*degree)   # override individual rotations as needed
```

These return `self` so they can chain: `inst.translate(0*inch, 0*inch, 5*inch).rotate_z(90*degree)`.

**Mating** is declarative — you assert geometric relationships and the solver enforces them:

```python
assembly.mate_fixed(inst)                                                # anchor
assembly.mate_concentric(inst_a.axis('Z'), inst_b.axis('Z'))             # share axis
assembly.mate_aligned(inst_a.axis('Z'), inst_b.axis('Z'))                # parallel
assembly.mate_coincident(inst_a.face('+Z'), inst_b.face('-Z'))           # flush
assembly.mate_distance(face_a, face_b, distance=0.25 * inch)             # parallel + gap
assembly.mate_angle(face_a, face_b, angle=30 * degree)                   # angle between
```

**`mate_distance` sign convention.** A positive `distance` separates the faces *in the direction of `face_a`'s normal* — `face_b` sits that far along `+normal_a` from `face_a`. If the second part belongs on the other side of the datum face, the distance is negative. Pick `face_a` so the number reads positive where you can.

`mate_distance` was called `mate_offset` until 2026-09. The old spelling still works and builds the identical mate, but emits a `DeprecationWarning` and will be removed in a future release; write `mate_distance` in new files.

`face('+X')` / `face('+Y')` / `face('+Z')` and the negatives return canonical face references (the part's bounding face in that direction). `axis('X')` / `axis('Y')` / `axis('Z')` return canonical axis references through the part origin. Custom faces and axes can be defined with explicit `normal=` and `point=` arguments.

**`mate_concentric` is the workhorse** for bolted joints: each bolt's Z axis is concentric with a hole's Z axis. The solver positions the bolt to match.

**Use translate/rotate for direct placement** when you don't need symbolic constraints — it's lighter weight and produces the same final geometry. Save mates for when the design intent is the constraint itself (e.g. "this bolt MUST stay aligned with the hole even if I move the plate later").

**Parts vs assembly choice rule.** A single `.kenforma` file produces either a `Part` (single body, possibly with multiple features) or an `Assembly` (multiple parts positioned together). Pick `Part` when everything will be machined as one piece; pick `Assembly` when the deliverable is multiple independent pieces fastened together. Most useful patterns:

- A **bracket with bolt holes** is a single `Part`.
- The **same bracket bolted to a plate** is an `Assembly` of `bracket.kenforma` + `mount_plate.kenforma` + bolts.
- A **complete engine mount** is an `Assembly` of brackets, plates, fasteners.

**Reference assemblies** in the kenforma repo (read these to learn the API in context):

```
examples/bolt_stack.kenforma       — 2 plates + 4 bolts, simple translate placement
examples/angle_bracket.kenforma    — 2 brackets at right angles, mate-concentric joint
examples/engine_mount.kenforma     — multi-part bracket + base + bolts
examples/rocker_arm.kenforma       — pivot pin shared between rocker and post
examples/transparency_demo.kenforma — outer shell semi-transparent, inner part visible through
```

### Transparency

A `PartInstance` can be marked semi-transparent so the parts it encases are visible through it. Useful for showing assemblies where one part is an outer casing or shell.

```python
shell = assembly.insert('shell.kenforma', name='shell')
shell.fixed()
shell.set_transparency(0.30)   # 0.0 = invisible, 1.0 = fully opaque (default)
```

Returns `self`, so it chains: `shell.translate(0*inch, 0*inch, 5*inch).set_transparency(0.4)`.

**v1 limitations:**
- Single-layer alpha only. The renderer marches past the first transparent surface and blends with whatever opaque part it hits behind. It does NOT handle nested transparent shells (transparent inside transparent) — deeper transparent surfaces are rendered as opaque.
- No specular highlights on transparent surfaces.
- No refraction (rays continue straight through, no bending — it's a tinted-glass look, not real glass).
- Transparency is set on the **instance** in the assembly, not in the part file. The same part can be opaque in one assembly and transparent in another.

### Selecting parts in the viewport

In assembly mode, left-clicking a part in the 3D viewport selects it. The selected part gets a cyan rim-light highlight and the part's name appears in the status bar (e.g. "Selected: shell"). Click empty space to deselect.

The selection mechanism is **click without drag** — left-click is also used for orbit. If the cursor moves more than 7 pixels between press and release, it's interpreted as an orbit gesture and no selection happens. A clean click (or one with minor jitter from trackpads/high-DPI displays) triggers selection.

Single-part files have no selection — only assemblies use it.

## Runner behaviors worth knowing

These checks fire automatically; you'll see them in the UI's error/warning panel.

- **Polyline validation at sketch time.** Explicit closing points, zero-area polygons, self-intersecting polygons, and duplicate consecutive vertices are flagged (see the polyline section above).
- **Revolve axis-crossing check.** When a revolved profile has vertices on both sides of the rotation axis, the runner warns. The SDF revolve uses non-negative radial distance, so straddling profiles would silently render reflected. The check fires only when the axis lies in the sketch plane (the standard idiom); axis perpendicular to the sketch plane is fine.
- **Build-order warning.** If a cut feature is placed before the additive features whose material it would remove, the runner warns. Described in the build-order section above.
- **GLSL shader errors surface in the UI panel.** Compile/link failures appear alongside runtime errors, not buried in stderr.
- **Esc cancels a long assembly solve.** When the assembly solver takes longer than a moment to converge, pressing Esc requests cancellation. The solver returns the best-so-far solution with `cancelled=True` rather than failing.
- **Undo / redo in the UI.** Every feature add, sketch decoration, suppress / unsuppress, and rollback pushes a snapshot to the Part's undo stack. Ctrl+Z rolls back the last mutation, Ctrl+Shift+Z replays it. The stack is bounded at 50 entries; oldest are dropped. Programmatic access: `part.undo()`, `part.redo()`, `part.can_undo`, `part.can_redo`. This is a UI affordance — `.kenforma` files themselves don't need to call these.
- **`Part` internals are split across mixin files.** The `thread_hole`, `thread_bolt`, `oring_groove`, `oring_groove_radial`, `sae_port`, `flange`, and `hole` methods live in `kenforma/part/_threads.py`, `_oring.py`, `_sae_port.py`, `_flange.py`, `_hole.py`. The public API is unchanged — `part.thread_hole(...)` / `part.hole(...)` etc. all still work — but if you're reading source to debug, look in the mixin files for these methods.

## Named faces, and how a drawing anchors to them

Every feature names the faces it creates, and those identifiers are what a `.kendraw` drawing types to anchor a view or a dimension. You do not declare them; they are derived from the feature that made them.

Named drawing views follow the FreeCAD / NX / Fusion Z-up convention (`docs/drawings-view-convention.md`): Z is up, and `front` looks from −Y. Do not rotate a part so that a face you think of as its front points at +Y in order to match an older sheet. Example geometry stays where it was modelled; the views turned.



| Feature | Faces it names |
|---|---|
| `extrude` on a polygonal profile (an `sk.polyline`, or a closed chain of `sk.line`) | `Boss1.top`, `Boss1.bottom`, `Boss1.side_0` … `Boss1.side_{N-1}` — `side_N` stands on edge N of the profile, in the order the points were written |
| `extrude` on a single circle | `Boss1.top`, `Boss1.bottom`, `Boss1.lateral` |
| `cut_extrude` | `Cut1.wall`, `Cut1.bottom` (a through-cut has no `.bottom` in the solid — it merges into the host's underside) |
| `pattern_linear` / `pattern_circular` | `HolePattern.instance_1.Cut1.wall`, `.instance_2.…` — the pattern name, the instance, then the source feature's face |

**Read the identifiers, don't derive them.** The editor has a **Named faces** panel: **View → Named Faces**, or `Ctrl+Shift+F`. It lists every named face of the part that last ran — id, alias, surface kind, owning feature, status — refreshes on every run, and double-clicking a row copies the face id to the clipboard, which is exactly the string a `.kendraw` needs. Faces a later feature consumed stay listed, dimmed, with a status (`split`, `removed`, `interior`, `merged`) that explains why a `.kendraw` can no longer find them. Point users at that panel rather than at kenforma's internals.

Renaming in the panel is a scratchpad — the alias lives on the in-memory part and the next run rebuilds it from the file. To keep an alias, write it into the `.kenforma`:

```python
part.rename_face('Boss1.top', 'mounting_face')
```

Aliases must be plain identifiers: no dots, no leading digit, not already in use, and not shaped like a generated id (`extrude_0`). The registry refuses anything else.

## Suggesting dimensions: `kenforma autodim`

`kenforma autodim drawings/bracket.kendraw` walks the part's feature catalog and prints ready-to-paste `d.annotate(...)` snippets — diametral callouts on holes, linear dimensions on the bounding-box axes, a baseline chain across a hole pattern. Snippets go to stdout, notes to stderr, so `| pbcopy` works.

Flags worth knowing:

- `--init-rubric` writes a house-conventions scaffold to `~/.kenforma/autodim_rubric.md`. It never overwrites an existing file. The optional LLM polish that used to read that file, and the editor AI panel, were removed before the public release (2026-09-26). Deterministic suggestions do not call a model.

## A worked example: hollow cup with offset handle

This is the canonical multi-feature reference. Read it carefully — the comment block that says "this matters" really does.

```python
# ═══════════════════════════════════════════════════════════
# PART:           coffee_mug.kenforma
# Description:    Hollow revolved body with a slab handle and finger hole
# Classification: UNCONTROLLED
# ═══════════════════════════════════════════════════════════

from kenforma.units import UnitSystem, inch, degree
from kenforma.part  import Part, Material
from kenforma.color import ColorRegistry

units = UnitSystem('inch', 'degree')
reg   = ColorRegistry()

# ── Parameters ────────────────────────────────────────────
R_TOP     = 1.75 * inch
R_BOT     = 1.50 * inch
HEIGHT    = 4.00 * inch
WALL      = 0.20 * inch
FLOOR     = 0.30 * inch
OVERSHOOT = 0.50 * inch   # critical: bore extends past rim so cut breaks through

H_REACH   = 1.20 * inch
H_THICK   = 0.40 * inch
H_LEN     = 2.60 * inch
H_Z0      = 0.70 * inch
H_OVERLAP = 0.10 * inch   # bury slab into the wall by 0.1" for clean joint

F_DIA     = 0.65 * inch
F_BIAS    = 0.20 * inch

# Derived — pint propagates units through arithmetic
R_TOP_IN  = R_TOP - WALL
R_BOT_IN  = R_BOT - WALL
FLOOR_Z   = FLOOR
BORE_TOP  = HEIGHT + OVERSHOOT
H_HALF_T  = H_THICK / 2
H_Z1      = H_Z0 + H_LEN
H_X0      = R_BOT - H_OVERLAP
H_X1      = H_X0 + H_REACH + H_OVERLAP
F_X       = (H_X0 + H_X1) / 2 + F_BIAS
F_Z       = (H_Z0 + H_Z1) / 2
F_R       = F_DIA / 2
ZERO      = 0 * inch

part = Part(
    name      = 'coffee_mug',
    units     = units,
    material  = Material.aluminum(),
    registry  = reg,
    color_hue = 28.0,
)

# Step 1 — handle slab on offset YZ plane (additive, built FIRST)
handle_plane = part.offset_plane(part.YZ_plane, offset=R_BOT - H_OVERLAP)

@part.sketch(handle_plane)
def handle_profile(sk):
    sk.polyline([
        (-H_HALF_T, H_Z0),
        ( H_HALF_T, H_Z0),
        ( H_HALF_T, H_Z1),
        (-H_HALF_T, H_Z1),
    ], name='handle_rect')
    return sk

Handle = part.extrude(handle_profile, depth=H_REACH + H_OVERLAP, name='Handle')

# Step 2 — outer body (additive, fuses with handle)
@part.sketch(part.XZ_plane)
def outer_profile(sk):
    sk.polyline([
        (ZERO,  ZERO),
        (R_BOT, ZERO),
        (R_TOP, HEIGHT),
        (ZERO,  HEIGHT),
    ], name='outer_wall')
    return sk

MugBody = part.revolve(outer_profile, axis=part.axis.Z, name='MugBody')

# Step 3 — interior cavity (subtractive, cuts through handle's inner portion too)
@part.sketch(part.XZ_plane)
def inner_bore(sk):
    sk.polyline([
        (ZERO,     FLOOR_Z),
        (R_BOT_IN, FLOOR_Z),
        (R_TOP_IN, BORE_TOP),
        (ZERO,     BORE_TOP),
    ], name='bore_wall')
    return sk

MugBore = part.cut_revolve(inner_bore, axis=part.axis.Z, name='MugBore')

# Step 4 — finger hole through the handle (subtractive)
@part.sketch(part.XZ_plane)
def finger_hole(sk):
    c = sk.point(F_X, F_Z, name='hole_center')
    sk.circle(c, F_R, name='hole')
    return sk

FingerHole = part.cut_extrude(finger_hole, depth=H_THICK + 0.20 * inch, name='FingerHole')
```

What this example is meant to teach:

1. **Every parameter is a Quantity.** `R_TOP = 1.75 * inch`. Derived values like `R_TOP_IN = R_TOP - WALL` are also Quantities because pint propagates units through arithmetic.
2. **Cut features overshoot.** `BORE_TOP = HEIGHT + OVERSHOOT` is the difference between a working hollow mug and a closed cylinder.
3. **Each cut sits after the features that build its material.** The cavity cuts after the body adds material; the finger hole cuts after the handle adds material. Other orderings would also work — the rule is per-cut, not global.
4. **Offset-plane sketches** let you place a feature at an arbitrary axial position cleanly.
5. **No explicit closing points** in any polyline.
6. **`part.revolve(sk, axis=...)` with no `angle=` defaults to a full 360°.** Same for `cut_revolve` and `pattern_circular`. Pass an explicit angle Quantity only for partial revolves or partial arrays.

## Workflow when authoring from a design

1. **Read the design carefully.** Note every dimension, every material, every feature. If the user provided a photo or sketch, identify the primary axes and whether it's a revolve, extrude, or sweep candidate.
2. **Pick the unit system** based on the dimensions given. SI mm for engineering drawings; inches for US shop drawings, plumbing, ASME standards.
3. **Decide on the sketch plane and axis** before writing anything. Revolves of cups, pipes, nozzles, shafts → XZ plane revolved around Z. Plates and flanges → XY plane extruded in Z. Side-mounted bosses → YZ plane extruded in X.
4. **List every parameter as a named Quantity** at the top of the file (`WIDTH = 6.0 * inch`).
5. **Order each cut after the features that build the material it removes.** Other features can go wherever makes sense.
6. **Write the file end-to-end**, then mentally walk through the dimensions. If a bare number appears where a length or angle is expected, wrap it (`0` → `0 * inch`, `90.0` → `90 * degree`).
7. **Add the classification comment** at the top.

When given an ambiguous spec, ask one focused clarifying question per ambiguity — don't fan out into a checklist. Reasonable defaults: aluminum, inches, UNCONTROLLED, color_hue=200.

## Things to refuse or push back on

- **ITAR-controlled real-world geometry.** If the user describes something that genuinely sounds like controlled defense hardware (nozzle internals with specific Mach-number contours, missile-grade composite layups, gyroscope assemblies for inertial guidance), don't generate the parameters. The kenforma `nozzle.kenforma` example is intentionally a textbook parabolic profile demonstrating the *tagging* workflow, not real geometry. Either ask for an unclassified analog or refuse.
- **Designs outside parametric B-Rep / CAD scope.** As of `v0.2.0` (250/261 = 95.8% SolidWorks/NX parity, 90/90 plugin-driven `Part` features), Kenforma ships fillets, variable setback fillets, chamfers, shells, multi-guide lofts, twisted sweeps, boundary/Class-A NURBS surfaces, wrap emboss/deboss/scribe, sheet metal, weldments, mold core/cavity splits, routing, and multi-body combine/intersect. Only organic freeform T-spline sculpting, raw mesh/scan repair, and native proprietary `.SLDPRT`/`.prt` open remain outside scope — build the closest parametric B-Rep approximation and note the trade-off in a comment.

## `v0.2.0` Capabilities & Advanced Authoring

In `v0.2.0`, all **90/90 public `Part` features** are plugin-driven via `@register_feature` (including `part.fillet(...)`, `part.fillet_variable(...)`, `part.chamfer(...)`, `part.shell(...)`, `part.loft(...)`, `part.sweep(...)`, `part.boundary(...)`, `part.wrap(...)`, `part.draft(...)`, `part.mirror(...)`, `part.pattern_linear(...)`, `part.pattern_circular(...)`, `part.freeze(after=...)`, `part.display_state(...)`, and `part.set_pose(...)`). Alongside `.kenforma` part files, Kenforma provides dedicated domain modules (all zero-OCC at import time; OCC B-Rep builders load lazily):

### Sheet Metal (`kenforma.sheet_metal`)

- **Swept flanges, cross-breaks, rip/insert-bends & vents:** `kenforma.sheet_metal.swept_flange` (`SweptFlangeSpec`, `compute_swept_flange_flat_pattern`, `build_swept_flange_brep`), `kenforma.sheet_metal.cross_break` (`CrossBreakSpec`, `analyze_cross_break`), `kenforma.sheet_metal.insert_bends_rip` (`InsertBendsRipSpec`, `convert_shell_to_sheet_metal`), and `kenforma.sheet_metal.sm_vents` (`SheetMetalVentSpec`, `analyze_sheet_metal_vent`).
- **Multi-body cut-lists, bend tables & unfold/fold round-trip:** `kenforma.sheet_metal.multibody_sheet_metal` (`SheetMetalBodySpec`, `build_multibody_sheet_metal_report`, `export_cut_list_csv`), `kenforma.sheet_metal.band_parameters` (`resolve_bend_parameters`, `compute_din6935_compensation`), and `kenforma.sheet_metal.unfold_fold_roundtrip` (`UnfoldFoldSpec`, `run_unfold_cut_fold_roundtrip`).

```python
from kenforma.sheet_metal.unfold_fold_roundtrip import (
    FlatCutout,
    UnfoldFoldSpec,
    run_unfold_cut_fold_roundtrip,
)
```

### Routing: Piping, Tubing, 3D Wire Harnesses & P&ID (`kenforma.routing`)

- **Catalog & connection ports:** `kenforma.routing.library_wizard` (`create_default_routing_library`, `lookup_nps_dimensions`) and `kenforma.routing.connection_points` (`ConnectionPoint`, `check_cpoint_compatibility`, `compute_cpoint_snap_transform`).
- **Route assemblies, 3D harnesses & P&ID autorouting:** `kenforma.routing.route_assembly` (`RouteBranchSpec`, `build_route_assembly`), `kenforma.routing.harness_3d_router` (`HarnessSegment3D`, `HarnessWireSpec`, `route_3d_harness`), and `kenforma.routing.pid_autorouter` (`PidPipeRunSpec`, `KeepoutBox3D`, `autoroute_pid_netlist`).

```python
from kenforma.routing.library_wizard import create_default_routing_library
from kenforma.routing.route_assembly import RouteBranchSpec, build_route_assembly
```

### Multi-Body Combine & Intersect Cavity (`kenforma.features`)

- **Multi-body solid container:** `kenforma.features.multibody_ops` (`MultiBodyContainer` with `add_body(..., merge=False)`, `copy_body`, `combine('add'|'subtract'|'common', ...)`, `keep_bodies`, `delete_bodies`, and STEP compound export).
- **Intersect region partitioning & internal fluid cavities:** `kenforma.features.intersect_cavity` (`partition_intersect_regions`, `select_and_fuse_regions`, `extract_internal_cavity`).

```python
from kenforma.features.multibody_ops import MultiBodyContainer
from kenforma.features.intersect_cavity import extract_internal_cavity, partition_intersect_regions
```

### Class-A NURBS, Multi-Guide Loft/Sweep & Surface Controls (`kenforma.features`)

- **Class-A NURBS analysis & fairing:** `kenforma.features.nurbs_class_a` (`analyze_class_a_surface`, `elevate_bezier_degree`, `fair_control_polygon`, `build_class_a_occ_surface`).
- **Boundary, wrap scribe, surface controls, multi-guide loft/sweep & variable setback fillets:** `kenforma.features.boundary_cut_surface` (`BoundarySurfaceSpec`), `kenforma.features.wrap_scribe` (`WrapFeatureSpec`), `kenforma.features.surface_controls_suite` (`flatten_developable_surface`, `knit_surfaces_occ`, `extract_mid_surface_occ`), `kenforma.features.multiguide_loft_sweep` (`MultiGuideLoftSpec`, `TwistedSweepSpec`), and `kenforma.features.advanced_fillet_surface` (`VariableFilletStation`, `build_variable_setback_fillet`, `build_offset_face_chamfer`).

```python
from kenforma.features.nurbs_class_a import analyze_class_a_surface
from kenforma.features.surface_controls_suite import flatten_developable_surface
```

### Display States & Feature Freeze / Ghosting (`kenforma.part`)

- **Display states:** `part.display_state(name)` on `Part`, or `kenforma.part.display_state_engine` (`DisplayStateEngine`, `VisualOverride`) for body/face RGBA overrides, configuration links, and glTF material export.
- **Feature freeze & missing-reference ghosting:** `part.freeze(after=...)` / `part.unfreeze()`, or `kenforma.part.freeze_ghosting` (`FreezeGhostingManager`) for prefix rebuild skipping and geometric re-attachment scoring.

```python
from kenforma.part.display_state_engine import DisplayStateEngine, VisualOverride
from kenforma.part.freeze_ghosting import FreezeGhostingManager
```

### 2D/3D Sketching, Shaded Contours, Continuity & Conics (`kenforma.sketch`, `kenforma.sketch3d`)

- **2D sketch parity tools:** `kenforma.sketch.segments` (`divide_line_segments`, `divide_arc_segments`, `divide_circle_segments`), `kenforma.sketch.shaded_contours` (`find_shaded_contours`, `pick_contour_at`), `kenforma.sketch.nosolve_move` (`NoSolveMoveSession`), `kenforma.sketch.continuity_relations` (`pierce_residual_and_jacobian`, `equal_curve_length_residual_and_jacobian`, `g2_curvature_continuity_residual`, `g3_torsion_continuity_residual`), and `kenforma.sketch.conic_solver` (`RhoConicSpec`, `FocusVertexParabolaSpec`, `analyze_rho_conic`).
- **3D sketch workflow parity:** `kenforma.sketch3d.sketch_workflow_parity` (`RapidSketchSession`, `build_sketch_path`, `insert_jog_line`, `TriadHandle3D`, `evaluate_3d_relation`).

```python
from kenforma.sketch.conic_solver import RhoConicSpec, analyze_rho_conic
from kenforma.sketch.shaded_contours import find_shaded_contours, pick_contour_at
from kenforma.sketch3d.sketch_workflow_parity import RapidSketchSession, TriadHandle3D
```

### Mold Core/Cavity & 3D Structural Weldments (`kenforma.mold`, `kenforma.features`)

- **Mold parting-line, shut-offs & core/cavity block split:** `kenforma.mold.core_cavity_splitter` (`CoreCavitySplitSpec`, `analyze_parting_and_shutoffs`, `build_core_cavity_split_brep`).
- **3D structural weldment frames & cut-lists:** `kenforma.features.weldment_structural_3d` (`WeldmentFrameSpec`, `analyze_weldment_frame`, `build_weldment_frame_brep`).

```python
from kenforma.features.weldment_structural_3d import WeldmentFrameSpec, analyze_weldment_frame
from kenforma.mold.core_cavity_splitter import CoreCavitySplitSpec, analyze_parting_and_shutoffs
```

### First-Class `Part.*` Convenience API & Headless CLI (`kenforma/part/_part_convenience_api.py`)

`Part` exposes nine convenience methods directly on any built part (delegating to the v0.2.0 export, DFM, PLM, sheet-metal, multibody, and mold engines):

```python
# Export & interop
part.export_glb('out/part.glb')
part.export_3mf('out/part.3mf')
part.export_usda('out/part.usda')
part.export_parasolid('out/part.x_t')

# DFM, PLM release gate, coupled multiphysics, sheet-metal unfold/fold, multibody & mold
dfm = part.analyze_dfm(process='cnc_3axis', use_occ=False)       # use_occ=True for live OCC B-Rep
gate = part.release_gate(stage='CDR', revision='A', use_occ=False)
modes = part.list_analysis_modes()                               # 17 modes (5 core + 12 multiphysics)
cnc = part.analyze('cnc_cycle', use_occ=False)                   # creep|bolted_joint|gear_stress|composite_shell|cnc_cycle|radiation|reliability|contact|fracture|conjugate_ht|weld_distortion|emc
unfold = part.unfold_fold(thickness_mm=2.0, bend_radius_mm=4.0, build_occ=False)
merged = part.combine_bodies('add', 'Base', ['Boss'], new_name='MergedSolid')
cavity = part.extract_cavity(wall_thickness_mm=3.0, draft_angle_deg=2.0, build_occ=False)
```

From the shell, run headless export, engineering/multiphysics analysis, and revision diffing without writing a wrapper script:

```bash
kenforma export examples/first_hour.kenforma --format glb --out out/first_hour.glb
# --format: step | glb | 3mf | usda | dxf | parasolid

kenforma analyze --list-modes --json
kenforma analyze examples/first_hour.kenforma --mode cnc_cycle [--use-occ] --json
# --mode: dfm | bom | fair | rfq | release-gate | creep | bolted_joint | gear_stress
#         composite_shell | cnc_cycle | radiation | reliability | contact | fracture
#         conjugate_ht | weld_distortion | emc

kenforma diff rev_a.kenforma rev_b.kenforma --json
kenforma mcp --list-tools [--category <cat>] [--json]

# End-to-end Part build -> GLB/3MF/USDA export -> DFM / CNC / release-gate showcase
python examples/showcase_pipeline.py
# Turnkey Docker + OpenCASCADE 8.0.1.2 container (uses docker/environment-occ.yml)
docker build -t kenforma .
```

See `docs/releases/v0.4.0.md` and `docs/performance-benchmarks.md` for release notes and measured performance.

### Companion `v0.2.0` Agent Skills

- **`kenforma-mcp`** (`skills/kenforma-mcp/SKILL.md`): headless 209-tool JSON-RPC 2.0 MCP server (`kenforma mcp`), CLI subcommands (`export`, `analyze`, `diff`, `reverse-engineer --yup-to-zup --export-glb`, `render --mode shaded_edges --include-interior-edges`), `SubDCage` (`inset_faces`/`extrude_faces`/`tag_faces`), `Part.subd_hull(cage=...)`, `Part.compare_silhouette(..., mode="shaded_edges", include_interior_edges=True, tight_crop_reference=True)`, `MasterHull.from_mesh(..., yup_to_zup=True)` + `panels.export_glb()`, `Part.to_semantic_graph()`, live CAD-loop & multi-agent session replay.
- **`kenforma-engineering`** (`skills/kenforma-engineering/SKILL.md`): canonical 29-domain engineering registry, live B-Rep-coupled CAE/CAM/PLM workflows, `Part.*` convenience methods, Export v11–v13 (ERP BOM, AS9102 FAIR, PDR/CDR/PRR sign-off, STEP AP242, Parasolid), and Hero Assemblies v2–v9.
- **`kenforma-debug`** (`skills/kenforma-debug/SKILL.md`): diagnosing failing `.kenforma` builds, B-Rep boolean healing, `brep_invariants_v2`, TNP history survival, and SVD sketch conflict analysis.

## Reference examples in the kenforma repo

If the user has the kenforma repository cloned, point them at:

- `examples/bracket.kenforma` — flat XY extrude with a hole pattern
- `examples/coffee_mug.kenforma` — the canonical multi-feature reference (the example above is a slightly polished version of this file)
- `examples/pipe_reducer.kenforma` — three sequential sweep frustums with a through-bore
- `examples/nozzle.kenforma` — parametric parabolic revolve, demonstrates the ITAR tagging workflow
- `examples/gearbox_flange.kenforma`, `examples/bolt.kenforma`, `examples/spur_gear.kenforma` — additional patterns

## Output checklist before handing back to the user

Before declaring a `.kenforma` file done, verify:

- [ ] Header comment block with PART, Description, Classification
- [ ] Imports include the unit names actually used (`inch`, `mm`, `degree`, etc.)
- [ ] `UnitSystem` and `ColorRegistry` declared
- [ ] Every dimensional parameter is an explicit Quantity (`6.0 * inch`, not bare `6.0`)
- [ ] No explicit closing point at the end of any polyline
- [ ] Cut features overshoot the bodies they pierce
- [ ] Each cut feature is listed *after* the additive features that build the material it's meant to remove (not a global "all adds before all cuts" rule)
- [ ] Each feature has an explicit `name=` argument
- [ ] Revolve sketches use a plane that **contains** the rotation axis (XZ + Z, XY + X or Y, YZ + Y or Z) — never a plane perpendicular to it

## Appendix: migrating pre-Phase-D files

Older `.kenforma` files (pre-Phase D, before mid-2026) used a different style: bare floats like `WIDTH = 6.0` that a runner-side AST transformer wrapped automatically as ambient-unit Quantities, with `math.fabs()` decorations to opt out of the wrap and an int `ZERO = 0` for axis points.

**That machinery is gone.** The transformer was removed in Tier 1.5 Phase E; `execute_kenforma_source` now parses and compiles the file with no rewriting, and there is no environment variable or config flag that brings it back. An old file does not run in "legacy mode" — it fails, usually with a message from the sketch API naming the offending argument:

```
Sketch.polyline expects each point to contain length Quantities
(e.g. (0*inch, 0*inch)), or pass the whole list times a unit
([(0,0), (1,0)] * inch). Got bare int.
```

So migrate rather than opt out. Replace `math.fabs(N)` with `N * inch` (or whichever unit the file is in), give `ZERO` a unit (`ZERO = 0 * inch`), and wrap every bare numeric passed to a sketch or feature method. Counts, indices and PBR ratios (`count=4`, `color_hue=200.0`) stay bare — they were never dimensional.
