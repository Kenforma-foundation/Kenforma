# `migrate_units.py` — strict-mode migration tool

Rewrites a `.kenforma` (or `.py`) file to use explicit pint Quantities
instead of relying on the AST-based ambient-units transformer.

## Usage

```bash
# Migrate one file in-place
python -m kenforma.tools.migrate_units bracket.kenforma --in-place

# Migrate to a copy (creates bracket.kenforma.migrated)
python -m kenforma.tools.migrate_units bracket.kenforma

# Dry-run (preview without writing)
python -m kenforma.tools.migrate_units bracket.kenforma --dry-run

# Bulk migrate
python -m kenforma.tools.migrate_units examples/*.kenforma --in-place
```

## What it does

1. Parses the file's Python AST
2. Detects the unit system from `units = UnitSystem('inch', 'degree')`
3. Walks every dimensional API call (e.g. `Part.extrude(depth=...)`,
   `Sketch.point(x, y)`, `PartInstance.translate(...)`) and:
   - Wraps bare-float arguments: `0.5` → `0.5 * inch`
   - Marks variable references for top-level wrapping
   - Wraps tuple/list-of-tuples for `center=` and `polyline(points=)` args
   - Unwraps the legacy `math.fabs(N)` idiom to `N * inch`
4. Propagates dimensionality through dependency graphs (top-level and
   loop-local) so that `R_TOP_IN = R_TOP - WALL` correctly marks both
   `R_TOP` and `WALL` as dimensional
5. Adds the unit imports to the `from kenforma.units import ...` line
6. Outputs the rewritten source preserving comments, blank lines, and
   formatting (rewrite is at character positions in the original source,
   not via `ast.unparse`)

## Coverage

On the 26-file `examples/` directory, **19/26 files migrate cleanly**
and run successfully under `KENFORMA_STRICT_UNITS=1`. The remaining 6
require manual fixes for one of these patterns:

- Loop variables from bare-tuple lists (`bolt_stack`)
- Top-level list concatenation (`nozzle`)
- Custom dataclasses returning bare floats (`pipe_reducer`)
- `//` floor-div with Quantities (`spur_gear`, `turbopump_impeller`,
  `volute_casing`) — replace with `/`

Plus 1 file with a pre-existing bug unrelated to units (`rocker_arm`).

See `docs/tier-1.5-strict-units-design.md` § "Manual-fix patterns" for
detailed explanations and remediation snippets.

## Warnings

The tool prints warnings (to stderr) when it detects:
- Bare numerics in unmapped positional positions
- Pure-numeric expressions with no variable reference
- Non-toplevel name references at dimensional positions

Warnings don't stop the migration; the tool always emits its best-effort
rewrite and lets you review the result.

## Limitations

- Only recognizes call patterns matching the receiver-name heuristic
  (`part.*`, `sk.*`, `inst.*`, `assembly.*`, or single-class disambiguation
  via method name). Arbitrarily-named receivers (`bracket_v.set_pose`)
  work via fallback, but might pick the wrong class if multiple classes
  share a method name.
- Cannot trace through function calls. If `LARGE = pipe_size(2, 40)`,
  the tool can't know `LARGE.OD` is dimensional.
- Does not modify operator usage (`//` stays `//`).
- Does not modify list comprehensions or other complex Python builders.

For files that don't migrate cleanly, the warnings + this README should
let you spot-fix manually in a few minutes.
