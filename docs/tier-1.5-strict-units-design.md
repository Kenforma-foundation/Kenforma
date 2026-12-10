# Tier 1.5 Design: Strict Explicit-Units API + Migration Tool

**Status:** Design complete. No code changes yet.
**Sponsor:** Audit finding 3.7 (CS) and Andrew's stated preference to drop the AST transformer.
**Effort estimate:** 2 sessions to land safely.

## Goal

Eliminate the AST transformer that wraps bare floats as ambient-unit Quantities. After Tier 1.5, every dimensional argument to a kenforma method must be passed as an explicit pint `Quantity` (e.g. `6.0 * inch` rather than just `6.0`). Bare floats become a clear type error, not a silent unit assumption.

## Why this matters

Three real bugs caught in the last 12 sessions trace directly to the implicit-unit policy:

1. **`set_transparency` Cannot-compare error** (this session). The new method took a bare-float alpha; the AST transformer wrapped it; the `0.0 <= alpha <= 1.0` check tried to compare a `PlainQuantity` with a float and raised. Fixed with manual `.magnitude` unwrapping. Strict mode would have surfaced this at API design time.
2. **The `_to_si_length` discipline** burns mental cycles in every new method. Authors must remember "is the param wrapped or not?" and `_to_si_length` must handle both cases. After strict, `_to_si_length` simplifies to "validate Quantity, return SI float."
3. **Latent bug class:** `sk.length(L) == 6.0` silently evaluates to False (pint's behavior) because `Quantity == float` returns False without raising. Constraint silently never satisfies. The migration tool will catch and rewrite all such comparisons.

The audit's CS finding 3.7 is the broader problem: the unit-wrapping contract has 90+ methods that must implicitly understand it, and it isn't documented or enforced anywhere central.

## Pint behavior (verified)

- `(2.0, 0.0) * inch` → `Quantity[(2,)]` with units inch
- `[(2.0, 0.0), (4.0, 1.5)] * inch` → `Quantity[(2,2)]`; iteration yields `Quantity[(2,)]`; indexing yields scalar Quantity
- `Quantity == float` → returns `False` silently. **Dangerous.** No exception.
- `Quantity / 2.0` → Quantity (math with bare floats is fine for ratios)
- `Quantity > 0` → comparison with bare numeric magnitude succeeds, but with units it raises

## API after migration

```python
from kenforma.units import UnitSystem, inch, degree

units = UnitSystem('inch', 'degree')
part = Part(name='bracket', units=units, ...)

WIDTH    = 6.0 * inch
HEIGHT   = 4.0 * inch
THICK    = 0.25 * inch
HOLE_DIA = 0.375 * inch
N_HOLES  = 4              # count, dimensionless

@part.sketch(part.XY_plane)
def flange_profile(sk):
    sk.polyline([(0.0, 0.0), (6.0, 0.0), (6.0, 4.0), (0.0, 4.0)] * inch)
    return sk

# Or equivalently with named variables:
@part.sketch(part.XY_plane)
def flange_profile(sk):
    A = sk.point(0.0 * inch, 0.0 * inch)
    B = sk.point(WIDTH, 0.0 * inch)
    sk.constrain(sk.length(L1) == WIDTH)   # Quantity == Quantity, works
    return sk

Boss1 = part.extrude(flange_profile, depth=THICK)
holes = part.cut_extrude(hole_profile, depth=THICK)
patt  = part.pattern_linear(holes, direction='+X',
                             spacing=1.5 * inch, count=N_HOLES)

bolt_plane = part.offset_plane(part.XY_plane, offset=THICK)
rev = part.revolve(profile, axis=part.axis.Z, angle=360 * degree)
```

Notes:
- `count=N_HOLES` stays a plain int (dimensionless)
- `direction='+X'` stays a string (dimensionless)
- `axis=part.axis.Z` stays a ReferenceAxis (not a length)
- `name='Boss1'` stays a string
- `360 * degree` for angles — explicit, no ambiguity about radians

## Argument classification

**Corrected, 2026-09-08 (PR #276 found the drift):** this design proposed a
centralized registry, `kenforma/_units_contract.py`; no such file was ever
built. What shipped instead is per-call-site validation — each accessor
(e.g. `units/__init__.py`'s `fixed`/`free`) checks
`isinstance(value, pint.Quantity)` directly and raises `TypeError` on a
bare float, rather than consulting one central table. The classification
below is historical intent, not a description of the current mechanism.

```python
# Each entry: (full_method_path, parameter_name) → dimension
DIMENSIONAL_ARGS = {
    # Sketch primitives
    ('Sketch.point',        'x'):              'length',
    ('Sketch.point',        'y'):              'length',
    ('Sketch.line',         'start'):          None,        # Point reference
    ('Sketch.arc',          'radius'):         'length',
    ('Sketch.arc',          'start_angle'):    'angle',
    ('Sketch.arc',          'sweep_angle'):    'angle',
    ('Sketch.circle',       'radius'):         'length',
    ('Sketch.ellipse',      'semi_major'):     'length',
    ('Sketch.ellipse',      'semi_minor'):     'length',
    ('Sketch.ellipse',      'angle'):          'angle',
    ('Sketch.polyline',     'points'):         'length_list',  # list of (x,y) Quantities
    ('Sketch.curve_points', 'points'):         'length_list',  # same two spellings

    # Part feature methods
    ('Part.extrude',        'depth'):          'length',
    ('Part.extrude',        'depth_1'):        'length',
    ('Part.extrude',        'depth_2'):        'length',
    ('Part.extrude',        'thickness'):      'length',
    ('Part.cut_extrude',    'depth'):          'length',
    ('Part.smooth_union',   'blend_radius'):   'length',
    ('Part.sweep',          'length'):         'length',
    ('Part.sweep',          'start_offset'):   'length',
    ('Part.cut_sweep',      'length'):         'length',
    ('Part.cut_sweep',      'z_offset'):       'length',
    ('Part.revolve',        'angle'):          'angle',
    ('Part.cut_revolve',    'angle'):          'angle',
    ('Part.pattern_linear', 'spacing'):        'length',
    ('Part.pattern_linear', 'spacing_2'):      'length',
    ('Part.pattern_circular','angle'):         'angle',
    ('Part.offset_plane',   'offset'):         'length',
    ('Part.thread_hole',    'depth'):          'length',
    ('Part.thread_hole',    'engagement'):     'length',
    ('Part.thread_bolt',    'length'):         'length',
    ('Part.thread_bolt',    'thread_length'):  'length',
    ('Part.thread_bolt',    'runout'):         'length',
    ('Part.oring_groove',   'bore_dia'):       'length',
    ('Part.oring_groove_radial', 'seal_dia'):  'length',
    ('Part.oring_groove_radial', 'z_center'):  'length',
    ('Part.flange',         'bolt_clearance'): 'length',

    # PartInstance
    ('PartInstance.translate', 'x'):           'length',
    ('PartInstance.translate', 'y'):           'length',
    ('PartInstance.translate', 'z'):           'length',
    ('PartInstance.rotate_x', 'angle'):        'angle',
    ('PartInstance.rotate_y', 'angle'):        'angle',
    ('PartInstance.rotate_z', 'angle'):        'angle',
    ('PartInstance.set_pose', 'tx'):           'length',
    ('PartInstance.set_pose', 'ty'):           'length',
    ('PartInstance.set_pose', 'tz'):           'length',
    ('PartInstance.set_pose', 'rx'):           'angle',
    ('PartInstance.set_pose', 'ry'):           'angle',
    ('PartInstance.set_pose', 'rz'):           'angle',
    ('Part.set_pose', 'tx'):                   'length',
    ('Part.set_pose', 'ty'):                   'length',
    ('Part.set_pose', 'tz'):                   'length',
    ('Part.set_pose', 'rx'):                   'angle',
    ('Part.set_pose', 'ry'):                   'angle',
    ('Part.set_pose', 'rz'):                   'angle',

    # Assembly
    ('Assembly.mate_offset',  'offset'):       'length',
    ('Assembly.mate_angle',   'angle'):        'angle',
    ('Assembly.solve',        'tol'):          'length',
}

# Dimensionless arguments — typed but NOT length/angle
DIMENSIONLESS_ARGS = {
    'count', 'count_2', 'n_holes', 'n', 'idx', 'index',
    'symmetric', 'blind', 'through', 'merge', 'closed', 'thin',
    'name', 'direction', 'axis', 'spec', 'face_type', 'seal_type',
    'pressure_class', 'nps',
    'color_hue', 'metallic', 'roughness', 'clearcoat', 'ior',
    'alpha', 'transparency',  # 0-1 fractions
}
```

### Exemption: the callable curve forms

`Sketch.curve_parametric`, `Sketch.curve_explicit` and
`Sketch.curve_implicit` are **exempt from strict units**, and are the only
exemption. Their geometry arrives as a Python function —
`curve_parametric`'s `x(t)` and `y(t)`, `curve_explicit`'s `f(x)`,
`curve_implicit`'s `f(x, y)` — which returns a plain float. A function
cannot carry a unit, so there is nowhere for the caller to write one down;
requiring it would mean rejecting every lambda in the tree with no legal
spelling to offer instead. Their outputs are read as ambient units, and
their range tuples (`t`, `x`) stay bare to match: making
`curve_explicit`'s domain strict while its function stayed bare would pair
a united input against a unitless output, which is less coherent than
either end alone.

`Sketch.curve_points` is **not** exempt. It takes data rather than a
function, so a unit can be written down and therefore must be — the same
two spellings `Sketch.polyline` accepts:

```python
sk.curve_points(np.array([[0.0, 0.0], [1.0, 0.0]]) * inch)
sk.curve_points([(0.0 * inch, 0.0 * inch), (1.0 * inch, 0.0 * inch)])
```

The split is therefore drawn where the language forces it, not by curve
form. Before this, `curve_points` read bare numbers as ambient units while
`polyline` refused them, so the unit of a profile point depended on which
constructor took it; the divergence is recorded in
`tests/test_sketch_curve_units.py`, which pins both halves.

## Implementation plan

### Phase A — Soft-strict mode (1 session)

Add a `KENFORMA_STRICT_UNITS` flag (default False initially).

When True:
- AST transformer becomes a no-op
- `_to_si_length` raises `TypeError` if it receives a non-Quantity, with a message naming the calling method and which argument
- `_to_si_angle` similarly
- Polyline/point/arc methods validate Quantities at entry
- Any `Quantity == bare_float` is detected by a wrapper around `Quantity.__eq__` with a strict-mode check

When False (default initially):
- Existing behavior, AST transforms still wrap floats
- All existing tests and examples continue to work

This phase ships safely. Default-off means no breaking change.

Tests:
- `test_strict_mode.py` exercises every method with bare-float inputs and asserts each one raises with a helpful message
- A second test file confirms that under strict mode, every example file (post-migration) still runs

### Phase B — Migration tool (1 session)

Build `kenforma/tools/migrate_units.py`. It takes a `.kenforma` (or `.py` test file) source and rewrites it to be strict-compatible.

Workflow:
1. Parse to AST
2. Detect the file's unit system (find `units = UnitSystem('<length_unit>', '<angle_unit>')`)
3. Walk the AST. For each `ast.Call`:
   - Determine the qualified method name from the call site (best effort — needs hints when receiver is a variable)
   - For each positional/keyword argument, look up the contract
   - If contract says 'length' and the argument is a numeric Constant or a Name resolving to a top-level numeric assignment, wrap with `* <length_unit>`
   - If contract says 'angle' similarly with `<angle_unit>`
4. For each top-level assignment whose RHS is a numeric literal AND whose name is referenced in dimensional positions, wrap the RHS
5. For each `Compare` node where one side is a `sk.length(...)` / `sk.distance(...)` / `sk.radius(...)` call and the other side is a numeric, wrap the numeric
6. Emit modified source via `ast.unparse` (Python 3.9+) or `astor`
7. Write back, ideally with a backup

Edge cases the tool handles explicitly:
- Imports: ensures `from kenforma.units import inch, degree` (or appropriate unit names) are imported
- Variables in arithmetic with `np.*` / `math.*` calls: skipped (these stay as bare floats)
- `count=4`, `n_holes=4`, etc.: skipped per the dimensionless list
- Tuples-in-points: rewrites `sk.polyline([(a,b), (c,d)])` to `sk.polyline([(a,b), (c,d)] * inch)` — most ergonomic form
- Already-strict files: tool is idempotent — running twice changes nothing

Edge cases the tool flags but doesn't auto-fix:
- A function defined in the file (not inline lambda) called with bare floats — tool prints a warning, asks user to rewrite manually
- A bare float passed to an unknown method — tool prints a warning

### Phase C — Migrate the codebase (within Phase B's session)

Run `migrate_units.py` on:
- All `examples/*.kenforma` (about 20 files)
- All `tests/test_*.py` files that exercise the API
- Andrew's downstream private repo (out of band — Andrew runs the tool there)

Verify:
- All 842 tests pass after migration
- Every example file runs successfully
- A spot-check on 2-3 examples confirms the migration produced readable, correct code

### Phase D — Flip the default (next session)

Once downstream private + examples + tests are migrated:
- Set `KENFORMA_STRICT_UNITS = True` by default
- Remove the `_ambient` AST transformer code entirely (move to a `legacy/` submodule for archive)
- Update skills: `kenforma-author` documents explicit units as the only path
- The `from kenforma.units import inch, degree, ...` becomes a required import for any `.kenforma` file

### Phase E — Long-tail cleanup (post-flip)

- The 38 `INCH_TO_METER` literals in `kenforma/part/__init__.py` (Tier 1.3) are inside spec-table conversion sites. After strict mode, those sites should accept Quantities directly from the spec table and the conversions disappear.
- `_to_si_length` simplifies dramatically. Was: 4-branch try-except detecting Quantity vs scalar. Becomes: 1 line `return value.to('meter').magnitude`.
- AST transformer code (~150 lines) deleted.

## Risks and mitigations

**Risk 1: Migration tool produces incorrect code on a corner case we missed.**
*Mitigation:* Phase A makes the strict-mode runtime checks loud and specific. After migration, run every example and every test. Any case the tool got wrong surfaces as a clear error pointing at file:line.

**Risk 2: Andrew's downstream private repo is out of sync; running the tool there fails.**
*Mitigation:* The tool is a standalone Python script. Andrew runs it on his machine. Phase D ships the tool plus a README. Phase D doesn't flip the default until Andrew confirms his repo is migrated.

**Risk 3: The strict-mode error messages aren't helpful enough.**
*Mitigation:* `_to_si_length` raises `TypeError` with the format: `"Part.extrude(depth=...) requires a length Quantity (e.g. 1.0*inch), got int. See migration guide: <url>"`. The format is uniform and grep-able.

**Risk 4: Some users have ad-hoc `.kenforma` files outside Andrew's main repos that won't get migrated.**
*Mitigation:* Phase D includes a one-version grace period where the AST transformer can be re-enabled with `import kenforma.legacy.implicit_units` as an explicit opt-in. After 2-3 sessions / weeks, that submodule is removed.

## Migration tool concrete example

**Before (`bracket.kenforma`, current):**
```python
from kenforma.units import UnitSystem
from kenforma.part  import Part, Material

units = UnitSystem('inch', 'degree')
WIDTH    = 6.0
HEIGHT   = 4.0
THICK    = 0.25
HOLE_DIA = 0.375
N_HOLES  = 4

@part.sketch(part.XY_plane)
def flange_profile(sk):
    A = sk.point(0.0, 0.0)
    B = sk.point(WIDTH, 0.0)
    sk.constrain(sk.length(L1) == WIDTH)
    return sk

Boss1 = part.extrude(flange_profile, depth=THICK)
HolePattern = part.pattern_linear(Cut1, direction='+X',
                                   spacing=HOLE_SPACING, count=N_HOLES)
```

**After running `migrate_units.py bracket.kenforma`:**
```python
from kenforma.units import UnitSystem, inch, degree
from kenforma.part  import Part, Material

units = UnitSystem('inch', 'degree')
WIDTH    = 6.0 * inch
HEIGHT   = 4.0 * inch
THICK    = 0.25 * inch
HOLE_DIA = 0.375 * inch
N_HOLES  = 4

@part.sketch(part.XY_plane)
def flange_profile(sk):
    A = sk.point(0.0 * inch, 0.0 * inch)
    B = sk.point(WIDTH, 0.0 * inch)
    sk.constrain(sk.length(L1) == WIDTH)   # already Quantity == Quantity
    return sk

Boss1 = part.extrude(flange_profile, depth=THICK)
HolePattern = part.pattern_linear(Cut1, direction='+X',
                                   spacing=HOLE_SPACING, count=N_HOLES)
```

Differences:
- `from kenforma.units import inch, degree` added
- Top-level dimensional variables wrapped (`WIDTH = 6.0 * inch`)
- Bare float arguments to dimensional positions wrapped (`sk.point(0.0 * inch, ...)`)
- Already-Quantity args left alone (`depth=THICK` — THICK is already a Quantity after migration)
- Already-comparing-Quantity args left alone (`sk.length(L1) == WIDTH`)
- Counts/strings/booleans unchanged

## Acceptance criteria

Tier 1.5 ships when:
- [ ] `KENFORMA_STRICT_UNITS = True` is the default
- [ ] All 20 `examples/*.kenforma` files run successfully under strict mode
- [ ] All test files run under strict mode (842 passing)
- [ ] `_ambient` AST transformer code is deleted (or moved to `kenforma/legacy/`)
- [ ] Migration tool documented in `tools/migrate_units.py` and a one-page README
- [ ] `kenforma-author.md` skill updated to teach explicit units as the only path
- [ ] Downstream private repo migrated by Andrew (out of band)

## Sequencing decision: when to start coding

Phase A (soft-strict mode) can ship in 1 session.
Phase B (migration tool + run on examples + tests) can ship in 1 session.
Phase D (flip default) is a 1-commit change once Phase B has stabilized.

Total: 2 focused sessions, plus Andrew's downstream private migration. Recommend starting Phase A in the next session unless the standards roadmap (Class 600+ flanges) or the pattern_circular bug or the polygon-validation Tier 2 work is more urgent.

## Phase B results (2025-XX migration tool implementation)

The migration tool `kenforma/tools/migrate_units.py` was implemented and run
on all 26 example files. Strict-mode pass rate after migration: **19/26**.

### What the tool handles automatically
- Top-level `WIDTH = 6.0` — wraps to `WIDTH = 6.0 * inch` if used dimensionally
- `math.fabs(N)` legacy idiom — unwraps to `N * inch`
- Positional args (`sk.point(0.0, 0.0)`) via the POSITIONAL_PARAMS map
- Polyline list-of-tuples — wraps whole list with `* unit` when all-numeric;
  wraps individual bare numerics when mixed with Quantities
- Negative literals (`-10`) via `_is_bare_numeric` (handles `UnaryOp(USub, ...)`)
- BinOp expressions (`HOLE_DIA / 2.0`) — propagates dimensionality back to
  leaf operands without wrapping the derived expression itself
- Loop-local variable propagation — `for (cx, cy): part.thread_hole(center=(cx, cy))`
  walks back through `cx = (PCD/2) * cos(...)` and marks PCD as dimensional
- Method receiver detection by suffix matching with disambiguation
- Integer counts (`N_HOLES = 4`) preserved as bare integers; integer 0
  treated as a coordinate origin and wrapped if used dimensionally

### Manual-fix patterns the tool can NOT handle

These 7/26 examples require manual cleanup. The patterns are listed here
so users encountering them know what to do.

#### 1. Loop variables from lists of bare tuples (`bolt_stack`)

**Pattern:**
```python
bolt_positions = [(0.75, 0.75), (5.25, 0.75), ...]   # bare floats
for (bx, by) in bolt_positions:
    inst.translate(bx, by, 0)
```

**Manual fix — wrap the source list:**
```python
bolt_positions = [(0.75, 0.75), (5.25, 0.75), ...] * inch
```

The migration tool can't know `bolt_positions` is dimensional because the
data structure isn't passed directly to a dimensional API call — it's
iterated over.

#### 2. Top-level list concatenation (`nozzle`)

**Pattern:**
```python
full_profile = outer_pts + [(x, y)] + list(reversed(inner_pts)) + [(0, 0)]
sk.polyline(full_profile)
```

**Manual fix — build with explicit Quantities, or wrap the final list:**
```python
full_profile = outer_pts + [(x, y)] + ...   # ensure all entries are Quantities
# OR rewrite to:
full_profile = [(...)] * inch
```

The tool can't recognize Python list-builder expressions as polyline source.

#### 3. Custom dataclass returning bare floats (`pipe_reducer`)

**Pattern:**
```python
LARGE = pipe_size(2, 40)      # custom factory returning {OD, ID, wall}
sk.circle(O, radius=LARGE.OD / 2)
```

**Manual fix — have factories return Quantities:**
```python
def pipe_size(nps, schedule):
    return {'OD': lookup(nps, schedule) * inch, 'ID': ..., 'wall': ...}
```

The tool would need cross-function type analysis to detect this.

#### 4. `//` floor-div with Quantities (`spur_gear`, `turbopump_impeller`, `volute_casing`)

**Pattern:**
```python
RP = M * N // 2          # M is Quantity; N is int
radius = BORE // 2       # BORE is Quantity
```

**Manual fix — replace `//` with `/`:**
```python
RP = M * N / 2
radius = BORE / 2
```

This is a pint design constraint — `Quantity // int` raises
`DimensionalityError` because floor-div is meant to produce an integer,
which can't carry units. The migration tool deliberately doesn't rewrite
operators since the change might affect non-dimensional contexts.

#### 5. Pre-existing bugs (`rocker_arm`)

`rocker_arm.kenforma` calls `Assembly.mate_distance` which doesn't exist.
This is a pre-existing bug unrelated to units migration. Skip the file or
fix the API call (likely intended `mate_offset`).

### Internal kenforma changes for strict mode

The migration tool's user-facing rewrites required matching changes to
several internal `kenforma/part/__init__.py` methods so that the library's
own internal calls pass Quantities through to the strict-mode validators:

- `Part.flange.bolt_clearance` default: `0.0625` → `None`, resolved internally
- `Part.thread_hole.center` / `Part.oring_groove.center` / `Part.sae_port.center`
  defaults: `(0.0, 0.0)` → `None`, resolved in `_extract_center` to `(0.0, 0.0)`
- All internal `cut_revolve(angle=360.0)` → `Q_(360.0, u.angle)` (6 sites)
- All internal `sk.polyline([(x, z), ...])` calls in `oring_groove`,
  `oring_groove_radial`, flange RTJ groove, flange body, thread_bolt head
  and shaft — each wrapped with `[(Q_(x, u.length), Q_(z, u.length)) for ...]`
- All internal `sk.point(cx, cy)` / `sk.circle(...)` calls in `thread_hole`,
  `sae_port`, flange bore, flange bolt-seed — wrapped with `Q_(x, u.length)`
- Internal `_to_si_length(seal_dia_amb)` etc. (where the value is already an
  ambient float) → direct `Q_(x, u.length).to('meter').magnitude`

These changes are backward-compatible: in non-strict mode, the runtime
type-check just passes a Quantity into the legacy code path unchanged.

### Recommendation

Ship the migration tool as best-effort with clear warnings on the 6
manual-fix patterns above. Users running it on their own files will get
informative warnings pointing to this section of the design doc.

Phase D (flip default) can proceed once:
1. Andrew runs the tool on the downstream private repo and reports findings
2. Manual-fix patterns above are addressed where they appear in downstream private
3. Tests files are migrated (Phase C) — separate session
