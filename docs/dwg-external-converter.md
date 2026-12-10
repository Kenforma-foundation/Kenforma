# DWG import/export (via external converter)

Kenforma writes R2013 DXF, then runs an optional converter the user
installed. Import of a vendor DWG is the converter to DXF, then the
sketch import. No linking, no FFI, no Python bindings, and no DWG
bytes parsed in-process.

## Tools

The converter is the GNU LibreDWG CLI (`dxf2dwg` for export,
`dwg2dxf` for import). Download:
[https://www.gnu.org/software/libredwg/](https://www.gnu.org/software/libredwg/).

Detection is `PATH`, then the `KENFORMA_DWG_CONVERTER` user path that
names that LibreDWG executable, not a second converter. A path whose
basename is not `dxf2dwg` / `dwg2dxf` (or the `.exe` forms) is refused:
`<path> is not LibreDWG dxf2dwg`.

The CLI is not in the wheel, the sdist, an installer, or a Docker
image. Kenforma does not auto-download it.

## No converter

If LibreDWG's ``dxf2dwg`` is not on PATH, the dialog names LibreDWG
(and ``KENFORMA_DWG_CONVERTER`` for a converter off PATH) and offers
Export DXF (R2013).

## KF1DWG

The first-slice wrapper is `backend='kf1dwg'` and uses the `.kf1dwg`
suffix. It is not AutoCAD binary DWG. `backend='dwg'` raises and names
`kf1dwg` and the external converter.
