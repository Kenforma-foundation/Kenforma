# Governance

Kenforma is an open-source, code-first CAD project, stewarded by the Kenforma Foundation effort.

## Licensing

The license map is [LICENSE](LICENSE).

Apache 2.0 ([LICENSE.desktop](LICENSE.desktop)) covers the format specification, the parser, the CLI, the conformance suite, and the desktop application:

- File format and specification: the `.kenforma` and `.kendraw` formats, with the catalog in `kenforma/geometry/format_spec.py`.
- Parser: `execute_kenforma_source` in `kenforma/units`, which loads a `.kenforma` file.
- CLI: `kenforma/runner.py` (the `kenforma` command).
- Conformance suite: `tests/test_format_spec_v01.py`, the tests for the format surface in `kenforma/geometry/format_spec.py`.
- Desktop application: `kenforma/ui`.
- P&ID drawing-set format and example: `kenforma/pid/drawing_set.py`, `kenforma/pid/sheetset.py`, and `examples/pid/utility_skid` (Andrew, 2026-11-30).

AGPL 3.0 ([LICENSE.kernel](LICENSE.kernel)) covers the geometry kernel, the renderer, and the drawings engine:

- Geometry kernel: `kenforma/geometry`.
- Renderer: `kenforma/gpu` (the SDF renderer).
- Drawings engine: `kenforma/drawing`.
- P&ID drawing-set engine: `kenforma/pid/emit`, `kenforma/pid/layoutopt`, and `kenforma/pid/build_set.py` (Andrew, 2026-11-30).

Where a file named in the Apache 2.0 list sits inside a directory listed under AGPL 3.0 (for example kenforma/geometry/format_spec.py), that file is Apache 2.0.

## Contributions

Contributions are under the [Developer Certificate of Origin](DCO.txt) (version 1.1). Every commit carries a `Signed-off-by` line (`git commit -s`). There is no contributor license agreement.

## Decision making

Andrew Duggleby is the BDFL. A later move to a technical steering committee or a board is planned.

Release tags are cut by the BDFL.

## Fiscal hosting

The planned path is Open Collective first, then the Software Freedom Conservancy, then the Linux Foundation.

## Contact

hello@kenforma.org
