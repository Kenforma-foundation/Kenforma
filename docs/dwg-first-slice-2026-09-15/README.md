# DWG first slice — KF1DWG writer path

**Status:** first slice, not AutoCAD parity.
**Seat:** 3 (Drawings).
**STATUS.md:** left for Planner.

## What shipped

`Drawing.export(..., backend='kf1dwg')` writes a **KF1DWG** file: the
same R12 entity stream the DXF backend already emits, wrapped so
write→read is measurable without a converter. The suffix is `.kf1dwg`.
Vendor DWG goes through the optional external converter — see
`docs/dwg-external-converter.md`. ODA's free terms bar commercial use
for non-members, and the user is responsible for their own converter
licence.

> *superseded: LibreDWG-only (Andrew 9/30)*

The acceptance number is the DXF one. `bracket.kendraw`'s ⌀9.525 hole
is a `CIRCLE` at r = 4.762500, not a 32-gon. That number has to
survive `backend='kf1dwg'` and `read_first_slice_dwg`. Measured in
`tests/test_drawing_backend_dwg.py`.

A sheet-only example that needs no part and no OCC:

```
python examples/dwg_first_slice.py /tmp/slice.kf1dwg
```

## What this is not

This is **not** AutoCAD binary DWG. Vendor files begin `AC10xx`. KF1DWG
begins `KF1DWG\n`. The two cannot be confused, and a reader that
expects Teigha/ODA will refuse our file — which is correct. Real
`AC10xx` write via ODA or LibreDWG is a later slice.

> *superseded: LibreDWG-only (Andrew 9/30)*

This slice also does not:

* import vendor DWG
* reconstruct a `Drawing` or a Part feature tree (`import_dwg` refuses,
  including of a KF1DWG it could unwrap — entity census is not import)
* add a second primitive vocabulary (`render_dwg`); annotations still
  call `render_dxf`
* touch DualBrep or CADFS (parked)
* change Decision 9 boolean STEP warn-and-write

## Refusals

| Input | Who refuses | Why |
|---|---|---|
| vendor `AC10xx` DWG | `read_first_slice_dwg`, `import_dwg` | not a KF1DWG; ODA is later |
| a DXF renamed `.dwg` | `read_first_slice_dwg` | that file is a DXF |
| corrupt CRC / truncated header | `read_first_slice_dwg` | wrapper is load-bearing |
| any DWG → Drawing / Part | `import_dwg` | export is one-way |
| approximated curves, `release(backend='kf1dwg')` | `Drawing.release` | D6 Q3, same as DXF |
| GD&T, `release(backend='kf1dwg')` | `Drawing.release` | still LaTeX only |

> *superseded: LibreDWG-only (Andrew 9/30)*

`export` never refuses for format reasons. A draft is the thing you
look at while deciding.

## Where it plugs in

`DWGBackend` subclasses `DXFBackend`. The six render hooks are
inherited. Only `finalize` differs: it wraps the in-memory ezdxf
document instead of calling `saveas` on a `.dxf`.

`kf1dwg` is a `_BACKENDS` entry. The registry guard requires the
QA sweep literals to list it; they do. `backend='dwg'` raises.

The exact-curve release set is `{dxf, dxf2013, kf1dwg}`. The original
`DRAFT_ONLY_UNTIL_EXACT_BACKEND == 'dxf'` pin is unchanged.
